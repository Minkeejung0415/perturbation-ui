"""Detect the ros2_control spawner lock (Qt-free).

controller_manager's spawner takes an flock on
``$ROS_HOME/locks/ros2-control-controller-spawner.lock`` regardless of
ROS_DOMAIN_ID, so a second launch for the same ROS_HOME stalls for ~2 minutes.
"""
from __future__ import annotations

import os
import posixpath

from .ports import RiserError

try:  # pragma: no cover - platform dependent
    import fcntl
except ImportError:  # Windows: no flock, held-ness cannot be probed
    fcntl = None  # type: ignore[assignment]

SPAWNER_LOCK_RELATIVE = "locks/ros2-control-controller-spawner.lock"
SPAWNER_WAIT_MARKERS = ("Waiting for the spawner lock", "Failed to acquire lock")


def spawner_lock_path(ros_home: str) -> str:
    return posixpath.join(ros_home, SPAWNER_LOCK_RELATIVE)


def spawner_lock_message(path: str) -> str:
    return (f"Another ROS launch holds the controller spawner lock ({path}). "
            "Stop that launch or wait for it to finish, then try again.")


class SpawnerLockError(RiserError):
    pass


def spawner_lock_held(ros_home: str) -> bool:
    """Non-blocking probe. Always False on non-Linux (no fcntl) or a missing file."""
    if fcntl is None:
        return False
    try:
        fd = os.open(spawner_lock_path(ros_home), os.O_RDONLY)
    except OSError:
        return False
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        except OSError:
            return False
        fcntl.flock(fd, fcntl.LOCK_UN)
        return False
    finally:
        os.close(fd)


def check_spawner_lock_free(env, lock_held=spawner_lock_held) -> None:
    ros_home = env.get("ROS_HOME")
    if ros_home and lock_held(ros_home):
        raise SpawnerLockError(spawner_lock_message(spawner_lock_path(ros_home)))


def check_spawner_wait_markers(handle, env=None) -> None:
    if handle is None:
        return
    tail = "\n".join(handle.output_tail())
    if any(marker in tail for marker in SPAWNER_WAIT_MARKERS):
        ros_home = (env or {}).get("ROS_HOME")
        path = spawner_lock_path(ros_home) if ros_home else "$ROS_HOME/" + SPAWNER_LOCK_RELATIVE
        raise SpawnerLockError(spawner_lock_message(path))
