"""UI-side status poll, never a real-time loop; RISER plays the prepared CSV."""
import logging
import math
from perturbation_ui.backend.experiment.executor import ExecutorAbort, ScheduleExecutor, TickEvent, samples_elapsed
from .ports import RiserError


class RiserExecutor(ScheduleExecutor):
    def __init__(self, clock, get_metadata, driver, *, completion_margin_sim_s=.25, stall_timeout_s=10):
        super().__init__(clock)
        self._metadata, self._driver = get_metadata, driver
        self._margin, self._stall_timeout = completion_margin_sim_s, stall_timeout_s
        self._fault = None
        self._done = self._requested = self._finish_requested = False
        self._playback_sim = None
        self._last_sim = self._sim = None
        self._last_change = 0

    def arm(self, plan, *, startup_delay_s=0):
        super().arm(plan, startup_delay_s=startup_delay_s)
        self._fault = None
        self._done = self._requested = self._finish_requested = False
        self._playback_sim = None
        try:
            metadata = self._metadata()
            if metadata is None:
                raise RiserError("no library is loaded")
            sim = self._driver.sim_time_s()
            if sim is None or not math.isfinite(sim):
                raise RiserError("RISER session clock unavailable")
            self._sim = self._last_sim = sim
            self._last_change = self._clock()
            self._startup_deadline = sim + startup_delay_s
            self._deadline = self._startup_deadline + plan.rest_s
            self._driver.begin_trial(plan, metadata)
        except Exception as exc:
            self._fault = str(exc)

    def tick(self):
        if self._fault:
            raise RuntimeError(self._fault)
        if self.plan is None:
            return TickEvent.NONE
        try:
            status = self._driver.trial_status()
            if status.phase == "backend_abort":
                raise ExecutorAbort(status.abort_reason or status.error or "")
            if status.phase == "failed":
                raise RiserError(status.error or "RISER trial failed")
            sim = self._driver.sim_time_s()
            if sim is None or not math.isfinite(sim):
                raise RiserError("RISER session clock unavailable")
            if self._last_sim is not None and sim < self._last_sim:
                raise RiserError("RISER session clock moved backwards")
            if sim != self._last_sim:
                self._last_sim, self._last_change = sim, self._clock()
            elif self._clock() - self._last_change > self._stall_timeout:
                raise RiserError("RISER session clock stalled")
            self._sim = sim
            if self.started_at is None:
                if status.phase == "prepared" and sim >= self._deadline and not self._requested:
                    self._driver.start_playback()
                    self._requested = True
                if status.phase == "playing":
                    if status.playback_started_sim_s is None:
                        raise RiserError("playback acknowledgement has no simulation timestamp")
                    self._playback_sim = status.playback_started_sim_s
                    self._started_at = self._clock()
                    return TickEvent.STARTED
            else:
                duration = (self.plan.sample_count - 1) / self.plan.sample_rate_hz
                if not self._finish_requested and sim - self._playback_sim >= duration + self._margin:
                    finish = getattr(self._driver, "finish_playback", None)
                    if finish is None:  # Phase 6 driver completes at the playback boundary.
                        self._done = True
                        return TickEvent.COMPLETED
                    finish()
                    self._finish_requested = True
                if self._finish_requested and status.phase == "finished":
                    self._done = True
                    return TickEvent.COMPLETED
            return TickEvent.NONE
        except ExecutorAbort:
            raise
        except Exception as exc:
            self._fault = str(exc)
            raise RuntimeError(self._fault) from exc

    def rest_remaining_s(self):
        if self.plan is None or self.started_at is not None:
            return None
        sim = self._driver.sim_time_s()
        return min(self.plan.rest_s, max(0, self._deadline - sim)) if sim is not None else self.plan.rest_s

    def startup_remaining_s(self):
        if self.plan is None or self.started_at is not None:
            return 0
        sim = self._driver.sim_time_s()
        return max(0, self._startup_deadline - sim) if sim is not None else 0

    def samples_played(self):
        if self.plan is None or self._playback_sim is None:
            return 0
        if self._done:
            return self.plan.sample_count
        sim = self._driver.sim_time_s()
        return samples_elapsed(max(0, (sim if sim is not None else self._sim) - self._playback_sim),
            self.plan.sample_rate_hz, self.plan.sample_count)

    def stop(self):
        played = self.samples_played()
        if self.plan is not None:
            try:
                self._driver.end_trial(completed=self._done)
            except RiserError:
                logging.getLogger(__name__).exception("could not finalize RISER trial")
        super().stop()
        self._fault = self._playback_sim = None
        self._done = self._requested = self._finish_requested = False
        return played

    def synchronization_output(self):
        return 0.0
