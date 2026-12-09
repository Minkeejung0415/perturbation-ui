"""Linux process ownership and bounded output capture; never signal by name."""
from collections import deque
import os
import posixpath
import shutil
import signal
import subprocess
import threading
import time

from .commands import ros_env_probe_argv, parse_env0, apply_ros_env_overrides
from .ports import RiserError
from .paths import require_safe_abs_path
from .settings import effective_discovery_range, effective_ros_home


class PopenHandle:
    def __init__(self, name, argv, process, pgid, owner):
        self.name, self.argv, self.pid = name, tuple(argv), process.pid
        self.pgid, self._process, self._owner = pgid, process, owner
        self._lines = deque(maxlen=2000)
        self._swept = False
        self._condition = threading.Condition()
        self._reader = threading.Thread(target=self._drain, name=f"riser-output-{name}", daemon=True)
        self._reader.start()

    def _drain(self):
        try:
            for line in self._process.stdout:
                with self._condition:
                    self._lines.append(line.rstrip("\r\n"))
                    self._condition.notify_all()
        finally:
            self._process.stdout.close()
            with self._condition:
                self._condition.notify_all()

    def poll(self):
        return self._process.poll()

    def output_tail(self, n=50):
        with self._condition:
            return tuple(self._lines)[-n:] if n > 0 else ()

    def wait_for_output(self, pattern, timeout_s):
        deadline = time.monotonic() + timeout_s
        with self._condition:
            while True:
                if any(pattern in line for line in self._lines):
                    return True
                remaining = deadline - time.monotonic()
                if remaining <= 0 or self.poll() is not None:
                    return False
                self._condition.wait(min(remaining, .05))


class SubprocessProcessPort:
    def __init__(self, settings, *, popen=subprocess.Popen, killpg=getattr(os, "killpg", None),
                 getpgid=getattr(os, "getpgid", None), signals=None, run=subprocess.run):
        self.settings = settings
        self._popen, self._killpg, self._getpgid, self._run = popen, killpg, getpgid, run
        self._signals = signals or (signal.SIGINT, signal.SIGTERM, getattr(signal, "SIGKILL", 9))
        self._owner = object()
        self._env = None

    def start(self, name, argv, env):
        if self._killpg is None:
            raise RiserError("RISER process control needs Linux (run the UI inside WSL)")
        try:
            process = self._popen(list(argv), env=dict(env), stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True, bufsize=1, start_new_session=True)
        except OSError as exc:
            raise RiserError(f"could not start {name}: {exc}") from exc
        # start_new_session makes the child's PID its process-group ID, including
        # when the child exits before getpgid could query it.
        return PopenHandle(name, argv, process, process.pid, self._owner)

    def stop(self, handle, *, sigint_grace_s=20.0, sigterm_grace_s=10.0):
        if not isinstance(handle, PopenHandle) or handle._owner is not self._owner:
            raise RiserError("refusing to signal a process this UI did not start")
        if handle.poll() is not None:
            self._sweep_group(handle)
            handle._reader.join(timeout=1)
            return handle.poll()
        for sig, grace in zip(self._signals, (sigint_grace_s, sigterm_grace_s, 5.0)):
            try:
                self._killpg(handle.pgid, sig)
            except ProcessLookupError:
                break
            except OSError as exc:
                raise RiserError(f"could not stop {handle.name}: {exc}") from exc
            try:
                handle._process.wait(timeout=grace)
                break
            except subprocess.TimeoutExpired:
                continue
        if handle.poll() is not None:
            handle._reader.join(timeout=1)
        return handle.poll()

    def _sweep_group(self, handle, *, grace_s=2.0):
        # The leader can exit on its own (ros2 launch shuts down when a required
        # spawner dies) while children such as `gz sim` survive in its process
        # group and would hijack the next launch. A PGID is not reused while the
        # group still has members, so signalling it once after the leader exits
        # reaches only processes this UI started; an empty group raises
        # ProcessLookupError.
        if handle._swept:
            return
        handle._swept = True
        for sig in self._signals[1:]:
            try:
                self._killpg(handle.pgid, sig)
            except ProcessLookupError:
                return
            except OSError as exc:
                raise RiserError(f"could not stop {handle.name} leftovers: {exc}") from exc
            time.sleep(grace_s)

    def run(self, argv, env, timeout_s):
        try:
            result = self._run(list(argv), env=dict(env), stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True, timeout=timeout_s, check=False)
            return result.returncode, result.stdout
        except (subprocess.TimeoutExpired, OSError) as exc:
            raise RiserError(f"{' '.join(argv[:4])}: {exc}") from exc

    def which(self, executable, env):
        return shutil.which(executable, path=env.get("PATH", ""))

    def ros_env(self):
        if self._env is None:
            env = dict(os.environ)
            workspace = posixpath.dirname(require_safe_abs_path(self.settings.workspace_setup))
            if env.get("ROS_DISTRO") == "jazzy" and self.which("ros2", env):
                # AMENT searches prefixes in order. Validate the package that
                # would actually be selected, including merged installs.
                for prefix in env.get("AMENT_PREFIX_PATH", "").split(os.pathsep):
                    if not prefix or not os.path.isfile(posixpath.join(
                        prefix, "share/ament_index/resource_index/packages/riser_bringup"
                    )):
                        continue
                    if posixpath.normpath(prefix) in (
                        workspace, posixpath.join(workspace, "riser_bringup")
                    ):
                        self._env = self._overrides(env)
                        return dict(self._env)
                    break
            try:
                result = self._run(ros_env_probe_argv(self.settings), stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE, timeout=self.settings.ros_setup_timeout_s, check=False)
            except (subprocess.TimeoutExpired, OSError) as exc:
                raise RiserError(f"could not source ROS environment: {exc}") from exc
            if result.returncode:
                output = result.stdout + (getattr(result, "stderr", None) or b"")
                raise RiserError("ROS environment probe failed: " + output.decode(errors="replace")[-3000:])
            self._env = self._overrides(parse_env0(result.stdout))
        return dict(self._env)

    def _overrides(self, env):
        ros_home = effective_ros_home(self.settings)
        result = apply_ros_env_overrides(
            env, self.settings.ros_domain_id, effective_discovery_range(self.settings), ros_home)
        try:
            os.makedirs(posixpath.join(ros_home, "locks"), mode=0o700, exist_ok=True)
        except OSError as exc:
            raise RiserError(f"could not create app ROS_HOME {ros_home}: {exc}") from exc
        return result

    def reconfigure(self, settings):
        """Re-point at new settings; only valid while nothing is running."""
        self.settings = settings
        self._env = None
