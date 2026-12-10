"""Pure tests for remote bringup validation and script rendering (no shell executes a launch)."""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import replace

import pytest

from perturbation_ui.backend.riser.connection_ports import BringupSpec, RemoteStatus
from perturbation_ui.backend.riser.ports import RiserError
from perturbation_ui.backend.riser.remote_bringup import (
    REAL_AXES,
    STATE_DIR_EXPR,
    EthercatRecipe,
    parse_status,
    render_start_script,
    render_status_script,
    render_stop_script,
    render_tail_script,
    validate_spec,
)
from perturbation_ui.backend.riser.settings import BackendKind

DEFAULT_ARGV = [
    "ros2", "launch", "riser_bringup", "control.launch.py", "backend:=ethercat",
    "commissioning_disabled:=1", "calibrate:=true", "enabled_axes:=bottom,hip,torso",
    "force_plates:=true", "pendulum_mode:=footplate",
]
linux_only = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="needs Linux bash")


def all_scripts(spec: BringupSpec | None = None) -> list[str]:
    spec = spec or BringupSpec()
    return [
        render_start_script(spec, EthercatRecipe()),
        render_status_script(),
        render_stop_script(),
        render_tail_script(),
    ]


def test_real_axes_exclude_top():
    assert REAL_AXES == ("bottom", "hip", "torso")


def test_default_argv_is_inhibited():
    assert EthercatRecipe().launch_argv(BringupSpec()) == DEFAULT_ARGV


def test_enabled_renders_zero():
    argv = EthercatRecipe().launch_argv(replace(BringupSpec(), commissioning_disabled=False))
    assert "commissioning_disabled:=0" in argv and "commissioning_disabled:=1" not in argv


@pytest.mark.parametrize("value", ["0", "1", 0, 1, None, "true"])
def test_commissioning_flag_must_be_bool(value):
    with pytest.raises(RiserError):
        EthercatRecipe().launch_argv(replace(BringupSpec(), commissioning_disabled=value))


@pytest.mark.parametrize("axes", [("top",), ("hip", "hip"), (), ("bottom", "top"), ("wrist",)])
def test_bad_axes_rejected(axes):
    with pytest.raises(RiserError):
        validate_spec(replace(BringupSpec(), enabled_axes=axes))


def test_footplate_needs_bottom():
    with pytest.raises(RiserError, match="footplate mode needs the bottom axis enabled"):
        validate_spec(replace(BringupSpec(), enabled_axes=("hip", "torso")))


@pytest.mark.parametrize("axes,plates", [(("hip",), True), (("torso",), True), (("hip", "torso"), False)])
def test_ml_rules(axes, plates):
    with pytest.raises(RiserError):
        validate_spec(replace(BringupSpec(), pendulum_mode="ml", enabled_axes=axes, force_plates=plates))


def test_ml_valid():
    spec = replace(BringupSpec(), pendulum_mode="ml", enabled_axes=("hip", "torso"))
    assert "pendulum_mode:=ml" in EthercatRecipe().launch_argv(spec)


@pytest.mark.parametrize("mode", ["backboard", "other", ""])
def test_unavailable_modes_rejected(mode):
    with pytest.raises(RiserError):
        validate_spec(replace(BringupSpec(), pendulum_mode=mode))


def test_recipe_refuses_missing_force_plates():
    with pytest.raises(RiserError, match="Force plates connected must be checked for the real robot"):
        EthercatRecipe().launch_argv(replace(BringupSpec(), force_plates=False))


@pytest.mark.parametrize("domain", [True, False, -1, 233, "63", 1.5, None])
def test_bad_domain(domain):
    with pytest.raises(RiserError):
        validate_spec(replace(BringupSpec(), ros_domain_id=domain))


@pytest.mark.parametrize("domain", [0, 63, 232])
def test_good_domain(domain):
    assert validate_spec(replace(BringupSpec(), ros_domain_id=domain)).ros_domain_id == domain


@pytest.mark.parametrize("path", [
    "relative/setup.bash", "/a/../b/setup.bash", "/a//setup.bash", "/tmp/x;rm -rf ~/setup.bash",
    "/tmp/$(id)/setup.bash", "", "/a b/setup.bash", "/a\nb/setup.bash",
])
@pytest.mark.parametrize("field", ["ros_setup", "workspace_setup"])
def test_bad_paths(field, path):
    with pytest.raises(RiserError):
        validate_spec(replace(BringupSpec(), **{field: path}))


def test_default_spec_validates_unchanged():
    spec = BringupSpec()
    assert validate_spec(spec) is spec


def test_recipe_identity():
    recipe = EthercatRecipe()
    assert recipe.session_kind == BackendKind.REAL
    assert recipe.discovery_range == "SUBNET"
    assert recipe.name == "ethercat"


def test_start_script_structure():
    script = render_start_script(BringupSpec(), EthercatRecipe())
    assert "\r" not in script
    for token in ("setsid", "flock -n 9", "exec 9>&-", "</dev/null", "export ROS_DOMAIN_ID=63",
                  "ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET", "MALLOC_ARENA_MAX=2", "PYTHONUNBUFFERED=1",
                  'ROS_HOME="$STATE/ros_home"', "STATE=workspace_missing", "STATE=foreign",
                  "STATE=running", "STATE=started", "STATE=exited", "STATE=busy", STATE_DIR_EXPR):
        assert token in script, token
    for element in DEFAULT_ARGV:
        assert shlex.quote(element) in script
    assert '"commissioning_disabled": 1' in script


def test_start_script_json_follows_bool():
    script = render_start_script(replace(BringupSpec(), commissioning_disabled=False), EthercatRecipe())
    assert '"commissioning_disabled": 0' in script and "commissioning_disabled:=0" in script


def test_spawner_lock_probe_precedes_launch():
    script = render_start_script(BringupSpec(), EthercatRecipe())
    lock = '"$STATE/ros_home/locks/ros2-control-controller-spawner.lock"'
    assert lock in script
    assert "STATE=spawner_lock_held" in script
    assert script.index("STATE=spawner_lock_held") < script.index("setsid")
    assert "chmod 700" in script or "mkdir -m 700" in script


def test_start_uses_recipe_discovery_range():
    class Local(EthercatRecipe):
        discovery_range = "LOCALHOST"

    assert "ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST" in render_start_script(BringupSpec(), Local())


def test_stop_script_never_kills_hard():
    script = render_stop_script()
    assert "kill -INT -- -" in script and "kill -TERM -- -" in script
    for banned in ("-KILL", "-9", "pkill", "killall", "SIGKILL"):
        assert banned not in script, banned
    assert "STATE=stuck" in script and "STATE=stopped" in script
    assert "ros2" in script and "launch" in script and "/proc/" in script


def test_stop_timeouts_rendered():
    script = render_stop_script(int_timeout_s=12, term_timeout_s=3)
    assert "12" in script and "3" in script
    for bad in (0, -1, float("nan"), True, 10_000):
        with pytest.raises(RiserError):
            render_stop_script(int_timeout_s=bad)


def test_no_script_has_hard_kill_or_name_signalling():
    for script in all_scripts():
        for banned in ("pkill", "killall", "kill -9", "-KILL", "\r"):
            assert banned not in script


def test_status_script_parses_starttime_safely():
    script = render_status_script()
    assert "sed 's/.*) //'" in script and "cut -d' ' -f20" in script
    assert "rm -f" in script and "bringup.pid" in script
    for key in ("STATE=", "PID=", "COMMISSIONING_DISABLED=", "FOREIGN="):
        assert key in script


def test_tail_script():
    assert "tail -n 200" in render_tail_script(200)
    assert "tail -n 5 " in render_tail_script(5)
    for bad in (0, -1, 2001, True, "5", 1.5, None):
        with pytest.raises(RiserError):
            render_tail_script(bad)


def test_parse_status_running():
    out = "STATE=running\nPID=4242\nCOMMISSIONING_DISABLED=1\nFOREIGN=0\n"
    assert parse_status(out) == RemoteStatus("running", 4242, True, 0, "")


def test_parse_status_enabled_and_foreign():
    out = "STATE=foreign\nCOMMISSIONING_DISABLED=0\nFOREIGN=2\r\n"
    assert parse_status(out) == RemoteStatus("foreign", None, False, 2, "")


def test_parse_status_detail_and_lock():
    out = "STATE=spawner_lock_held\nDETAIL=/x/locks/ros2-control-controller-spawner.lock\n"
    assert parse_status(out) == RemoteStatus(
        "spawner_lock_held", detail="/x/locks/ros2-control-controller-spawner.lock")


@pytest.mark.parametrize("out", ["STATE=bogus\n", "PID=4\n", "", "garbage", "STATE=running\nPID=x\n"])
def test_parse_status_rejects(out):
    with pytest.raises(RiserError):
        parse_status(out)


HOSTILE = [";", "$(id)", "`id`", "\n", "&&", "'; id; '", "a b"]


@pytest.mark.parametrize("hostile", HOSTILE)
def test_hostile_values_never_reach_a_script(hostile):
    for field in ("pendulum_mode", "ros_setup", "workspace_setup"):
        spec = replace(BringupSpec(), **{field: hostile})
        with pytest.raises(RiserError):
            render_start_script(spec, EthercatRecipe())
    with pytest.raises(RiserError):
        render_start_script(replace(BringupSpec(), enabled_axes=("bottom", hostile)), EthercatRecipe())


@linux_only
@pytest.mark.parametrize("index", range(4))
def test_bash_syntax_check(index):
    result = subprocess.run(["bash", "-n"], input=all_scripts()[index], text=True, capture_output=True)
    assert result.returncode == 0, result.stderr


@linux_only
@pytest.mark.standin
def test_held_spawner_lock_is_reported(tmp_path):
    import fcntl

    lock_dir = tmp_path / ".local/state/expmaster-ui/ros_home/locks"
    lock_dir.mkdir(parents=True)
    lock_file = lock_dir / "ros2-control-controller-spawner.lock"
    lock_file.write_text("")
    held = open(lock_file, "r+")
    fcntl.flock(held, fcntl.LOCK_EX)
    try:
        env = {"HOME": str(tmp_path), "PATH": "/usr/bin:/bin"}
        started = time.monotonic()
        result = subprocess.run(
            ["bash", "-s"], input=render_start_script(BringupSpec(), EthercatRecipe()),
            text=True, capture_output=True, env=env, timeout=5,
        )
        assert time.monotonic() - started < 5
        status = parse_status(result.stdout)
        assert status.state == "spawner_lock_held"
        assert status.detail.endswith("ros2-control-controller-spawner.lock")
    finally:
        held.close()


@linux_only
@pytest.mark.standin
def test_missing_workspace_is_reported(tmp_path):
    spec = replace(BringupSpec(), ros_setup=str(tmp_path / "nope.bash"))
    if not str(tmp_path).startswith("/"):
        pytest.skip("needs absolute posix tmp path")
    env = {"HOME": str(tmp_path), "PATH": "/usr/bin:/bin"}
    result = subprocess.run(["bash", "-s"], input=render_start_script(spec, EthercatRecipe()),
                            text=True, capture_output=True, env=env, timeout=10)
    if "STATE=foreign" in result.stdout:
        pytest.skip("a foreign ros2_control_node exists on this host")
    assert parse_status(result.stdout).state == "workspace_missing"


@linux_only
@pytest.mark.standin
def test_status_and_stop_with_no_bringup(tmp_path):
    env = {"HOME": str(tmp_path), "PATH": "/usr/bin:/bin"}
    for script, expected in ((render_status_script(), {"stopped", "foreign"}), (render_stop_script(), {"stopped"})):
        result = subprocess.run(["bash", "-s"], input=script, text=True, capture_output=True, env=env, timeout=10)
        assert parse_status(result.stdout).state in expected
    assert shutil.which("bash")
    assert threading.active_count() >= 1 and os.name == "posix"


def test_start_script_enables_job_control_so_child_keeps_sigint() -> None:
    script = render_start_script(BringupSpec(), EthercatRecipe())
    assert script.index("set -m") < script.index("setsid bash -c") < script.index("set +m")
