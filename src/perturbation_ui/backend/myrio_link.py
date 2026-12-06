"""Bridge between the experiment (any thread) and the myRIO SSH session thread.

The live monitor's SshIcmSource owns the SSH connection and runs the device
program with --playback. While it runs it publishes one PlaybackLink here; the
DeviceExecutor submits trials to it. All SSH operations (upload, command lines)
happen on the session thread inside `service()`; other threads only queue work
and read job state under the lock. No Qt, no blocking calls from the caller.

Protocol (device/myrio/icm20948_stream/playback.h): upload file -> LOAD <path>
-> wait for "[PLAY] LOADED ... crc=<hex>" matching this file -> ARM <delay_ms>
<trial> -> ARMED / START / END or ABORTED / ERROR lines.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import re
import threading
import time

from perturbation_ui.backend.myrio_playback import OutputMapping, PlaybackFile

ABORT_REASONS = {1: "ABORT command", 2: "watchdog (PC silent)", 3: "PC link lost", 4: "device program stopping"}
_PLAY = re.compile(r"\[PLAY\] (\w+)\s*(.*)")
_FIELD = re.compile(r"(\w+)=(\S+)")


@dataclass
class PlaybackJob:
    file: PlaybackFile
    trial: int
    delay_ms: int
    state: str = "queued"   # queued, loading, loaded, arming, armed, playing, done, aborted, failed
    error: str | None = None
    started_mono: float | None = None
    played: int = 0
    abort_reason: int | None = None

    @property
    def finished(self) -> bool:
        return self.state in ("done", "aborted", "failed")


class PlaybackLink:
    HEARTBEAT_S = 0.5

    def __init__(self, output: OutputMapping, ai_hz: float, remote_dir: str = "/tmp") -> None:
        self.output, self.ai_hz, self.remote_dir = output, ai_hz, remote_dir
        self._lock = threading.Lock()
        self._jobs: deque[PlaybackJob] = deque()
        self._abort = False
        self._last_ping = float("-inf")  # first service() pings immediately
        self.connected = True
        self.closed_reason: str | None = None

    # ---- experiment side (any thread) ----
    def submit(self, file: PlaybackFile, trial: int, delay_ms: int) -> PlaybackJob:
        job = PlaybackJob(file, trial, max(0, int(delay_ms)))
        with self._lock:
            if not self.connected:
                job.state, job.error = "failed", f"myRIO link closed: {self.closed_reason}"
            else:
                self._jobs.append(job)
        return job

    def request_abort(self) -> None:
        with self._lock:
            self._abort = True

    def snapshot(self, job: PlaybackJob) -> PlaybackJob:
        with self._lock:
            return PlaybackJob(job.file, job.trial, job.delay_ms, job.state, job.error, job.started_mono,
                               job.played, job.abort_reason)

    # ---- session side (the SSH thread only) ----
    def service(self, upload, send, now: float | None = None) -> None:
        """upload(remote_path, data) and send(line) are SSH operations on this thread."""
        now = time.monotonic() if now is None else now
        with self._lock:
            abort, self._abort = self._abort, False
            work = [j for j in self._jobs if j.state in ("queued", "loaded")]
        if abort:
            send("ABORT")
        if now - self._last_ping >= self.HEARTBEAT_S:
            send("PING"); self._last_ping = now
        for job in work:
            if job.state == "queued":
                remote = f"{self.remote_dir}/expmaster_trial{job.trial}_{job.file.crc:08x}.pbk"
                try:
                    upload(remote, job.file.data)
                except Exception as exc:  # report, never raise into the capture loop
                    self._update(job, state="failed", error=f"upload failed: {exc}")
                    continue
                self._update(job, state="loading")
                send(f"LOAD {remote}")
            elif job.state == "loaded":
                self._update(job, state="arming")
                send(f"ARM {job.delay_ms} {job.trial}")

    def on_line(self, line: str) -> None:
        m = _PLAY.search(line)
        if not m:
            return
        kind, rest = m.group(1), m.group(2)
        f = dict(_FIELD.findall(rest))
        with self._lock:
            jobs = [j for j in self._jobs if not j.finished]
            if kind == "LOADED":
                for j in jobs:
                    if j.state == "loading" and f.get("crc", "").lower() == f"{j.file.crc:08x}":
                        j.state = "loaded"
            elif kind == "ERROR":
                for j in jobs:
                    if j.state in ("loading", "arming", "loaded"):
                        j.state, j.error = "failed", f"myRIO refused: {rest}"
                        break
            elif kind in ("ARMED", "START", "END", "ABORTED"):
                trial = int(f.get("trial", "0") or 0)
                for j in jobs:
                    if j.trial != trial or j.state not in ("arming", "armed", "playing"):
                        continue
                    if kind == "ARMED":
                        j.state = "armed"
                    elif kind == "START":
                        j.state, j.started_mono = "playing", time.monotonic()
                    elif kind == "END":
                        j.state, j.played = "done", int(f.get("played", "0"))
                    else:
                        reason = int(f.get("reason", "0"))
                        j.state, j.abort_reason, j.played = "aborted", reason, int(f.get("played", "0"))
                        j.error = f"myRIO stopped the output ({ABORT_REASONS.get(reason, reason)})"
                    break
            elif kind == "LINK_LOST":
                self._close_locked("myRIO reports the PC link was lost")

    def close(self, reason: str) -> None:
        with self._lock:
            self._close_locked(reason)

    def _close_locked(self, reason: str) -> None:
        self.connected = False
        self.closed_reason = reason
        for j in self._jobs:
            if not j.finished:
                j.state, j.error = "failed", f"myRIO link closed: {reason}"

    def _update(self, job: PlaybackJob, **fields) -> None:
        with self._lock:
            for k, v in fields.items():
                setattr(job, k, v)


_active: PlaybackLink | None = None
_active_lock = threading.Lock()


def set_active(link: PlaybackLink | None) -> None:
    global _active
    with _active_lock:
        _active = link


def clear_active(link: PlaybackLink) -> None:
    global _active
    with _active_lock:
        if _active is link:
            _active = None


def get_active() -> PlaybackLink | None:
    with _active_lock:
        return _active


def hardware_status() -> tuple[str, bool]:
    """(banner text, connected) for the experiment's hardware field."""
    link = get_active()
    if link is None or not link.connected:
        return "myRIO: not connected (start the capture with playback in the sensor monitor)", False
    out = link.output
    return f"myRIO playback on AO{out.channel} (pin {2 + 2 * out.channel}), safe {out.safe_v:g} V", True
