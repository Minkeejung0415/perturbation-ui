"""RemoteHost running scripts in a local ``bash -s`` with a temp HOME (tests only, Linux)."""

from __future__ import annotations

import os
import subprocess

from perturbation_ui.backend.riser.connection_ports import RemoteResult


class LocalBashRemoteHost:
    def __init__(self, home: str, path_prefix: str, extra_env: dict[str, str] | None = None) -> None:
        self.home = home
        self.path_prefix = path_prefix
        self.extra_env = dict(extra_env or {})

    def _env(self) -> dict[str, str]:
        env = {
            "HOME": self.home,
            "PATH": f"{self.path_prefix}:{os.environ['PATH']}",
            "FAKE_ROS2_ARGS": os.path.join(self.home, "ros2_args.txt"),
        }
        env.update(self.extra_env)
        return env

    def run(self, script: str, *, timeout_s: float) -> RemoteResult:
        done = subprocess.run(
            ["bash", "-s"], input=script, env=self._env(), capture_output=True,
            text=True, timeout=timeout_s,
        )
        return RemoteResult(done.returncode, done.stdout, done.stderr)

    def ensure_private_dir(self, path: str) -> None:
        os.makedirs(path, mode=0o700, exist_ok=True)

    def is_active(self) -> bool:
        return True

    def close(self) -> None:
        return None
