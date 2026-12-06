"""Executor that plays each compiled trial on the myRIO analog output (hardware adapter).

Lives outside backend/experiment on purpose: that package is the clock-injected,
I/O-free engine; this module talks to the myRIO link.

Same interface as the mock ScheduleExecutor, so ExperimentController is unchanged.
The difference is where time comes from: the myRIO plays the samples (and counts
down the rest) on its own real-time clock, the same clock that stamps the IMU and
analog input. This class only reports what the device says. PC-clock values here
(rest remaining, samples played) are for display; the device log is authoritative.

Any problem (not connected, unsafe scaling, upload refused, device abort by
watchdog or link loss) is raised from tick(), which the controller turns into a
latched ERROR with the output stopped. The device itself returns the output to
the safe voltage in every one of those cases, independent of this PC.
"""
from __future__ import annotations

import bisect
from collections.abc import Callable, Mapping

from perturbation_ui.backend.compiler import TrialPlan
from perturbation_ui.backend.experiment.executor import TickEvent, samples_elapsed
from perturbation_ui.backend.library.models import LibraryMetadata
from perturbation_ui.backend import myrio_link
from perturbation_ui.backend.myrio_playback import PlaybackExportError, export_trial

Clock = Callable[[], float]
NOT_CONNECTED = ("myRIO playback is not connected: start the capture in the myRIO sensor monitor "
                 "with 'Perturbation playback' enabled, then arm again")


class DeviceExecutor:
    def __init__(self, clock: Clock, get_metadata: Callable[[], LibraryMetadata | None],
                 get_link: Callable[[], myrio_link.PlaybackLink | None] = myrio_link.get_active) -> None:
        self._clock, self._get_metadata, self._get_link = clock, get_metadata, get_link
        self._reset()

    def _reset(self) -> None:
        self._plan: TrialPlan | None = None
        self._armed_at: float | None = None
        self._started_at: float | None = None
        self._deadline = self._startup_deadline = 0.0
        self._step_ends: tuple[int, ...] = ()
        self._variables: tuple[str, ...] = ()
        self._link: myrio_link.PlaybackLink | None = None
        self._job: myrio_link.PlaybackJob | None = None
        self._fault: str | None = None
        self._done = False
        self.last_file = None  # PlaybackFile of the armed trial (tests / status display)

    # ---- ScheduleExecutor interface ----
    def arm(self, plan: TrialPlan, *, startup_delay_s: float = 0.0) -> None:
        self._reset()
        now = self._clock()
        self._plan, self._armed_at = plan, now
        self._startup_deadline = now + startup_delay_s
        self._deadline = self._startup_deadline + plan.rest_s
        self._step_ends = tuple(step.end for step in plan.steps)
        self._variables = tuple(plan.samples)
        try:
            link = self._get_link()
            if link is None or not link.connected:
                raise PlaybackExportError(NOT_CONNECTED)
            metadata = self._get_metadata()
            if metadata is None:
                raise PlaybackExportError("no library is loaded")
            file = export_trial(plan, metadata, link.output)
            if file.sample_rate_hz > link.ai_hz:
                raise PlaybackExportError(f"library sample rate {file.sample_rate_hz:g} Hz is above the myRIO analog "
                                          f"rate {link.ai_hz:g} Hz; raise the analog rate in the sensor monitor")
            self.last_file = file
            self._link = link
            self._job = link.submit(file, plan.index, round((startup_delay_s + plan.rest_s) * 1000))
        except Exception as exc:  # reported through tick() as a latched controller ERROR
            self._fault = str(exc)

    def tick(self) -> TickEvent:
        if self._plan is None:
            return TickEvent.NONE
        if self._fault:
            raise RuntimeError(self._fault)
        job = self._link.snapshot(self._job)
        if job.state in ("failed", "aborted"):
            raise RuntimeError(job.error or f"myRIO playback {job.state}")
        if self._started_at is None:
            if job.state in ("playing", "done"):
                self._started_at = self._clock()
                return TickEvent.STARTED
            return TickEvent.NONE
        if job.state == "done":
            self._done = True
            return TickEvent.COMPLETED
        return TickEvent.NONE

    @property
    def plan(self) -> TrialPlan | None:
        return self._plan

    @property
    def armed_at(self) -> float | None:
        return self._armed_at

    @property
    def started_at(self) -> float | None:
        return self._started_at

    @property
    def is_running(self) -> bool:
        return self._started_at is not None

    def rest_remaining_s(self) -> float | None:
        if self._plan is None or self._started_at is not None:
            return None
        return min(self._plan.rest_s, max(0.0, self._deadline - self._clock()))

    def startup_remaining_s(self) -> float:
        if self._plan is None or self._started_at is not None:
            return 0.0
        return max(0.0, self._startup_deadline - self._clock())

    def samples_played(self) -> int:
        plan = self._plan
        if plan is None or self._started_at is None:
            return 0
        if self._done:
            return plan.sample_count
        return samples_elapsed(self._clock() - self._started_at, plan.sample_rate_hz, plan.sample_count)

    def step_index(self) -> int | None:
        if self._plan is None or self._started_at is None or not self._step_ends:
            return None
        position = bisect.bisect_right(self._step_ends, self.samples_played())
        return min(position, len(self._step_ends) - 1) + 1

    def elapsed_s(self) -> float:
        return self.samples_played() / self._plan.sample_rate_hz if self._plan is not None else 0.0

    def completion_time(self) -> float | None:
        if self._plan is None or self._started_at is None:
            return None
        return self._started_at + self._plan.sample_count / self._plan.sample_rate_hz

    def commanded_output(self) -> Mapping[str, float]:
        """Planned values (display). Only the mapped variable is driven on the myRIO."""
        plan = self._plan
        if plan is None or self._started_at is None or plan.sample_count == 0:
            return dict.fromkeys(self._variables, 0.0)
        index = min(self.samples_played(), plan.sample_count - 1)
        return {name: float(plan.samples[name][index]) for name in self._variables}

    def stop(self) -> int:
        """Disarm. An unfinished device trial is aborted: the myRIO goes to the safe voltage."""
        played = self.samples_played()
        if self._link is not None and self._job is not None and not self._link.snapshot(self._job).finished:
            self._link.request_abort()
        self._reset()
        return played

    def synchronization_output(self) -> float:
        return 0.0  # the SyncMs channel is not output by the myRIO
