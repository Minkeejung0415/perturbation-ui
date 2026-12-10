"""Pure rendering of the remote (riserms) bringup scripts. Qt-free; nothing here runs a process.

Every remote action is one script fed on stdin to ``bash -s``. Values are whitelisted by
``validate_spec`` and additionally passed through ``shlex.quote``. This module is the only
place allowed to build the ``commissioning_disabled:=`` launch argument (D-01); it derives
it from a real ``bool`` and the default spec renders ``1`` (motion inhibited).
"""
from __future__ import annotations

import json
import math
import re
import shlex

from .connection_ports import (
    STATE_BUSY,
    STATE_EXITED,
    STATE_FOREIGN,
    STATE_RUNNING,
    STATE_SPAWNER_LOCK_HELD,
    STATE_STARTED,
    STATE_STOPPED,
    STATE_STUCK,
    STATE_WORKSPACE_MISSING,
    BringupSpec,
    RemoteStatus,
)
from .ports import RiserError
from .settings import BackendKind

REAL_AXES = ("bottom", "hip", "torso")
STATE_DIR_EXPR = "${XDG_STATE_HOME:-$HOME/.local/state}/expmaster-ui"
_PENDULUM_MODES = ("footplate", "ml")
_DISCOVERY_RANGES = ("SUBNET", "LOCALHOST")
_KNOWN_STATES = frozenset({
    STATE_RUNNING, STATE_STOPPED, STATE_FOREIGN, STATE_STUCK, STATE_BUSY,
    STATE_WORKSPACE_MISSING, STATE_STARTED, STATE_EXITED, STATE_SPAWNER_LOCK_HELD,
})
_SPAWNER_LOCK = '"$STATE/ros_home/locks/ros2-control-controller-spawner.lock"'
_PATH_RE = re.compile(r"/[A-Za-z0-9_./-]+")
_NAME_RE = re.compile(r"[a-z][a-z0-9_]{0,31}")


def _q(value: str) -> str:
    return shlex.quote(value)


def _safe_path(caption: str, value: object) -> str:
    if (not isinstance(value, str) or not _PATH_RE.fullmatch(value)
            or ".." in value.split("/") or "//" in value):
        raise RiserError(f"{caption}: must be an absolute path of letters, digits and _ . / - without '..'")
    return value


def validate_spec(spec: BringupSpec) -> BringupSpec:
    if type(spec.commissioning_disabled) is not bool:
        raise RiserError("Commissioning inhibit: must be a boolean")
    if type(spec.force_plates) is not bool:
        raise RiserError("Force plates connected: must be a boolean")
    domain = spec.ros_domain_id
    if type(domain) is not int or not 0 <= domain <= 232:
        raise RiserError("ROS domain ID: must be an integer from 0 to 232")
    axes = spec.enabled_axes
    if (not isinstance(axes, tuple) or not axes or len(set(axes)) != len(axes)
            or not all(isinstance(a, str) for a in axes) or not set(axes) <= set(REAL_AXES)):
        raise RiserError("Enabled axes: select unique axes from bottom, hip, torso")
    mode = spec.pendulum_mode
    if mode not in _PENDULUM_MODES:
        raise RiserError("Pendulum mode: must be footplate or ml on the real robot")
    if mode == "footplate" and "bottom" not in axes:
        raise RiserError("footplate mode needs the bottom axis enabled")
    if mode == "ml":
        if not {"hip", "torso"} <= set(axes):
            raise RiserError("ml mode needs the hip and torso axes enabled")
        if not spec.force_plates:
            raise RiserError("ml mode needs force plates connected")
    _safe_path("ROS setup file", spec.ros_setup)
    _safe_path("Workspace setup file", spec.workspace_setup)
    return spec


class EthercatRecipe:
    name = "ethercat"
    session_kind = BackendKind.REAL
    discovery_range = "SUBNET"
    require_force_plates = True

    def launch_argv(self, spec: BringupSpec) -> list[str]:
        validate_spec(spec)
        if self.require_force_plates and not spec.force_plates:
            raise RiserError("Force plates connected must be checked for the real robot")
        inhibit = "commissioning_disabled:=" + ("1" if spec.commissioning_disabled else "0")
        return [
            "ros2", "launch", "riser_bringup", "control.launch.py", "backend:=ethercat",
            inhibit, "calibrate:=true", "enabled_axes:=" + ",".join(spec.enabled_axes),
            "force_plates:=" + ("true" if spec.force_plates else "false"),
            "pendulum_mode:=" + spec.pendulum_mode,
        ]


# Shared shell prelude: state dir plus "ours and alive" check (pid + /proc starttime + cmdline).
# starttime is field 22 of /proc/<pid>/stat; stripping through the last ") " first makes it
# field 20 even when comm contains spaces.
_PRELUDE = f"""set -u
STATE="{STATE_DIR_EXPR}"
umask 077
mkdir -p "$STATE"
PID=""
ours_alive() {{
  PID=""
  [ -f "$STATE/bringup.pid" ] || return 1
  read -r P ST < "$STATE/bringup.pid" || return 1
  case "$P" in ''|*[!0123456789]*) return 1;; esac
  [ -r "/proc/$P/stat" ] || return 1
  CUR=$(sed 's/.*) //' "/proc/$P/stat" 2>/dev/null | cut -d' ' -f20)
  [ -n "$CUR" ] && [ "$CUR" = "$ST" ] || return 1
  CMD=$(tr '\\0' ' ' < "/proc/$P/cmdline" 2>/dev/null)
  case "$CMD" in *ros2*launch*) ;; *) return 1;; esac
  PID="$P"
  return 0
}}"""

_CHILD = ('st=$(sed "s/.*) //" /proc/$$/stat | cut -d" " -f20); '
          'echo "$$ $st" > "$1"; shift; exec 9>&-; exec "$@"')


def render_start_script(spec: BringupSpec, recipe) -> str:
    argv = recipe.launch_argv(spec)  # validates the spec
    if recipe.discovery_range not in _DISCOVERY_RANGES:
        raise RiserError("Discovery range: must be SUBNET or LOCALHOST")
    if not _NAME_RE.fullmatch(recipe.name):
        raise RiserError("Recipe name: invalid")
    flag = 1 if spec.commissioning_disabled else 0
    meta = json.dumps({
        "commissioning_disabled": flag, "axes": ",".join(spec.enabled_axes),
        "domain": spec.ros_domain_id, "workspace": spec.workspace_setup,
        "started_utc": "%s", "recipe": recipe.name,
    })
    ros_setup, workspace = _q(spec.ros_setup), _q(spec.workspace_setup)
    lines = [
        _PRELUDE,
        'exec 9>"$STATE/start.lock"',
        f'flock -n 9 || {{ echo "STATE={STATE_BUSY}"; exit 0; }}',
        f'if ours_alive; then echo "STATE={STATE_RUNNING}"; echo "PID=$PID"; exit 0; fi',
        'rm -f "$STATE/bringup.pid"',
        'export ROS_HOME="$STATE/ros_home"',
        'mkdir -p "$ROS_HOME/locks"',
        'chmod 700 "$ROS_HOME"',
        f"LOCK={_SPAWNER_LOCK}",
        'touch "$LOCK"',
        'exec 8<"$LOCK"',
        f'flock -n 8 || {{ echo "STATE={STATE_SPAWNER_LOCK_HELD}"; echo "DETAIL=$LOCK"; exit 0; }}',
        "exec 8<&-",
        "FOREIGN=$(pgrep -f ros2_control_node 2>/dev/null | wc -l)",
        f'if [ "$FOREIGN" -gt 0 ]; then echo "STATE={STATE_FOREIGN}"; echo "FOREIGN=$FOREIGN"; exit 0; fi',
        f'[ -f {ros_setup} ] || {{ echo "STATE={STATE_WORKSPACE_MISSING}"; echo "DETAIL="{ros_setup}; exit 0; }}',
        f'[ -f {workspace} ] || {{ echo "STATE={STATE_WORKSPACE_MISSING}"; echo "DETAIL="{workspace}; exit 0; }}',
        "set +u",
        f'source {ros_setup} || {{ echo "STATE={STATE_WORKSPACE_MISSING}"; echo "DETAIL="{ros_setup}; exit 0; }}',
        f'source {workspace} || {{ echo "STATE={STATE_WORKSPACE_MISSING}"; echo "DETAIL="{workspace}; exit 0; }}',
        "set -u",
        f"export ROS_DOMAIN_ID={spec.ros_domain_id} ROS_AUTOMATIC_DISCOVERY_RANGE={_q(recipe.discovery_range)}"
        " MALLOC_ARENA_MAX=2 PYTHONUNBUFFERED=1 RCUTILS_COLORIZED_OUTPUT=0",
        '[ -f "$STATE/bringup.log" ] && mv -f "$STATE/bringup.log" "$STATE/bringup.log.1"',
        f'printf {_q(meta + chr(10))} "$(date -u +%FT%TZ)" > "$STATE/bringup.json"',
        # Job control on so the async child does not inherit SIGINT=SIG_IGN (a non-interactive
        # shell ignores SIGINT for `&` jobs, which would make the stop's SIGINT a no-op).
        "set -m",
        f'setsid bash -c {_q(_CHILD)} _ "$STATE/bringup.pid" ' + " ".join(_q(a) for a in argv)
        + ' </dev/null >"$STATE/bringup.log" 2>&1 &',
        "set +m",
        "sleep 2",
        f'if ours_alive; then echo "STATE={STATE_STARTED}"; echo "PID=$PID"; else echo "STATE={STATE_EXITED}"; fi',
    ]
    return "\n".join(lines) + "\n"


def _timeout(caption: str, value: object) -> int:
    if (type(value) not in (int, float) or not math.isfinite(value) or value <= 0 or value > 300):
        raise RiserError(f"{caption}: must be between 0 and 300 seconds")
    return max(1, math.ceil(value))


def render_stop_script(int_timeout_s: float = 30, term_timeout_s: float = 10) -> str:
    int_wait = _timeout("Interrupt timeout", int_timeout_s)
    term_wait = _timeout("Terminate timeout", term_timeout_s)
    lines = [
        _PRELUDE,
        f'if ! ours_alive; then rm -f "$STATE/bringup.pid"; echo "STATE={STATE_STOPPED}"; exit 0; fi',
        "gone() {",
        "  i=0",
        '  while [ "$i" -lt "$(( $1 * 2 ))" ]; do',
        '    kill -0 "$PID" 2>/dev/null || return 0',
        "    sleep 0.5",
        "    i=$(( i + 1 ))",
        "  done",
        '  kill -0 "$PID" 2>/dev/null && return 1',
        "  return 0",
        "}",
        'kill -INT -- -"$PID" 2>/dev/null',
        f"if ! gone {int_wait}; then",
        '  kill -TERM -- -"$PID" 2>/dev/null',
        f"  gone {term_wait} || {{ echo \"STATE={STATE_STUCK}\"; echo \"PID=$PID\"; exit 0; }}",
        "fi",
        f'rm -f "$STATE/bringup.pid"; echo "STATE={STATE_STOPPED}"',
    ]
    return "\n".join(lines) + "\n"


def render_status_script() -> str:
    lines = [
        _PRELUDE,
        "if ours_alive; then",
        f'  echo "STATE={STATE_RUNNING}"; echo "PID=$PID"',
        "  CD=$(grep -o '\"commissioning_disabled\": *[01]' \"$STATE/bringup.json\" 2>/dev/null | grep -o '[01]$')",
        '  echo "COMMISSIONING_DISABLED=$CD"; echo "FOREIGN=0"; exit 0',
        "fi",
        'rm -f "$STATE/bringup.pid"',
        "FOREIGN=$(pgrep -f ros2_control_node 2>/dev/null | wc -l)",
        'if [ "$FOREIGN" -gt 0 ]; then',
        f'  echo "STATE={STATE_FOREIGN}"',
        "else",
        f'  echo "STATE={STATE_STOPPED}"',
        "fi",
        'echo "FOREIGN=$FOREIGN"',
    ]
    return "\n".join(lines) + "\n"


def render_tail_script(lines: int = 200) -> str:
    if type(lines) is not int or not 1 <= lines <= 2000:
        raise RiserError("Log lines: must be an integer from 1 to 2000")
    return (f'STATE="{STATE_DIR_EXPR}"\n'
            f'tail -n {lines} "$STATE/bringup.log" 2>/dev/null || true\n')


def parse_status(stdout: str) -> RemoteStatus:
    values: dict[str, str] = {}
    for raw in stdout.replace("\r", "").split("\n"):
        key, sep, value = raw.partition("=")
        if sep and key in ("STATE", "PID", "COMMISSIONING_DISABLED", "FOREIGN", "DETAIL"):
            values[key] = value
    state = values.get("STATE")
    if state is None:
        raise RiserError("Robot status reply had no STATE line")
    if state not in _KNOWN_STATES:
        raise RiserError(f"Robot status reply has unknown state {state!r}")
    try:
        pid = int(values["PID"]) if values.get("PID") else None
        foreign = int(values.get("FOREIGN") or 0)
    except ValueError as exc:
        raise RiserError("Robot status reply has a non-numeric value") from exc
    flag = values.get("COMMISSIONING_DISABLED")
    inhibited = {"1": True, "0": False}.get(flag) if flag else None
    return RemoteStatus(state, pid, inhibited, foreign, values.get("DETAIL", ""))
