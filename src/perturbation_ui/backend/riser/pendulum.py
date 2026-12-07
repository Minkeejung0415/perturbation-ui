"""Infer pendulum state until the backend publishes it directly."""

import math
import threading

from perturbation_ui.backend.robot_session import PendulumState as State
from .ports import DevRosPort
from .settings import PENDULUM, SETTLE_ANGLE_RAD, SETTLE_RATE_RAD_S


class PendulumObserver:
    def __init__(self, *, settle_angle_rad=SETTLE_ANGLE_RAD,
                 settle_rate_rad_s=SETTLE_RATE_RAD_S, settle_samples=5, stale_s=1.0):
        self._lock = threading.RLock()
        self._angle_limit = settle_angle_rad
        self._rate_limit = settle_rate_rad_s
        self._samples = settle_samples
        self._stale = stale_s
        self.reset()

    def reset(self):
        with self._lock:
            self._state = State.UNKNOWN
            self._lifecycle_stamp = -math.inf
            self._sample_stamp = -math.inf
            self._return_stamp = -math.inf
            self._angle = None
            self._count = 0
            self._exit = None

    def on_lifecycle(self, state, stamp):
        with self._lock:
            if stamp < self._lifecycle_stamp:
                return
            self._lifecycle_stamp = stamp
            if state == "active":
                if self._state in (State.UNKNOWN, State.INACTIVE):
                    self._state = State.VERTICAL
                return
            if self._state == State.PENDULUM_ACTIVE:
                self._exit = f"{PENDULUM} became {state} (controller_manager)"
            self._state = State.INACTIVE

    def on_request_result(self, name, success, stamp):
        if name not in ("activate_pendulum", "return_to_vertical"):
            raise ValueError(f"Unknown pendulum request: {name}")
        with self._lock:
            if not success or stamp < self._lifecycle_stamp:
                return self._state
            if name == "activate_pendulum" and self._state == State.VERTICAL:
                self._state = State.PENDULUM_ACTIVE
            elif name == "return_to_vertical" and self._state in (
                State.VERTICAL, State.PENDULUM_ACTIVE
            ):
                self._start_return(stamp)
            self._lifecycle_stamp = stamp
            return self._state

    def _start_return(self, stamp):
        self._state = State.RETURN_TO_VERTICAL
        self._return_stamp = stamp
        self._count = 0

    def on_separation_limit(self, active, stamp):
        with self._lock:
            if active and stamp >= self._lifecycle_stamp and self._state == State.PENDULUM_ACTIVE:
                self._start_return(stamp)
                self._exit = "ML separation limit forced return to vertical"

    def on_angle(self, position, velocity, stamp):
        with self._lock:
            if stamp <= self._sample_stamp:
                return
            if stamp - self._sample_stamp > self._stale:
                self._count = 0
            self._angle = (position, velocity)
            self._sample_stamp = stamp
            if self._state == State.RETURN_TO_VERTICAL and stamp >= self._return_stamp:
                self._count = self._count + 1 if self.at_zero() else 0
                if self._count >= self._samples:
                    self._state = State.VERTICAL

    def state(self, now):
        with self._lock:
            if self._state != State.INACTIVE and not 0 <= now - self._sample_stamp <= self._stale:
                return State.UNKNOWN
            return self._state

    def angle(self):
        with self._lock:
            return self._angle

    def at_zero(self):
        with self._lock:
            if self._angle is None:
                return False
            position, velocity = self._angle
            return abs(position) <= self._angle_limit and abs(velocity) <= self._rate_limit

    def settled(self, now):
        with self._lock:
            return self.state(now) == State.VERTICAL and self.at_zero()

    def take_backend_exit(self):
        with self._lock:
            reason, self._exit = self._exit, None
            return reason


def feed_from_port(observer: PendulumObserver, port: DevRosPort, *, angle_joint: str, now: float):
    for event in port.drain_activity():
        if event.name == PENDULUM:
            observer.on_lifecycle(event.state, event.received_s)
    poll = port.cached_controllers()
    if poll is not None:
        controllers, stamp = poll
        lifecycle = next((c.state for c in controllers if c.name == PENDULUM), "unloaded")
        observer.on_lifecycle(lifecycle, stamp)
    frame = port.telemetry()
    if frame is not None:
        observer.on_separation_limit(frame.value("ml_angle", "separation_limit") == 1, frame.received_s)
        position = frame.value(angle_joint, "position")
        velocity = frame.value(angle_joint, "velocity")
        if position is not None and velocity is not None:
            observer.on_angle(position, velocity, frame.received_s)
    return observer.state(now)
