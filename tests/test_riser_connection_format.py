from dataclasses import replace

import pytest

from perturbation_ui.backend import robot_connection as rc
from perturbation_ui.backend.robot_connection import (
    BringupState as B,
    ConnectionFields,
    ConnectionIssue as I,
    ConnectionStep as S,
    MotionState as M,
    RobotConnectionSnapshot,
)
from perturbation_ui.widgets import riser_connection_format as fmt


def snap(**kw):
    kw.setdefault("host_label", "riserms")
    return RobotConnectionSnapshot(**kw)


STATUS_CASES = [
    (dict(), ("Not connected", "Press Connect to reach riserms.", "neutral")),
    (dict(step=S.CONNECTING), ("Connecting to riserms…", "", "neutral")),
    (dict(step=S.AWAITING_TRUST), ("Check this computer",
        "Compare the fingerprint with the one posted on the robot computer, then confirm.", "neutral")),
    (dict(step=S.KEY_SETUP), ("Setting up secure access…",
        "Installing this laptop's key. This happens once.", "neutral")),
    (dict(step=S.CONNECTED, bringup=B.STOPPED), ("Connected to riserms",
        "The robot software is not running. Press Start robot.", "ok")),
    (dict(step=S.CONNECTED, bringup=B.RUNNING_ATTACHED, motion=M.INHIBITED),
        ("Robot running", "Motion is inhibited. Telemetry is live.", "ok")),
    (dict(step=S.CONNECTED, bringup=B.RUNNING_ATTACHED, motion=M.ENABLED),
        ("Robot running", "Motion is ENABLED. Telemetry is live.", "ok")),
    (dict(step=S.CONNECTED, bringup=B.RUNNING_ATTACHED, reattached=True),
        ("Robot already running", "Reconnected to the robot started earlier. Nothing was restarted.", "ok")),
    (dict(step=S.LOST, bringup=B.RUNNING_ATTACHED),
        ("Connection lost", "The robot may still be running on riserms. Reconnect to take control, or use the robot's own stop.", "alert")),
    (dict(step=S.CONNECTED, bringup=B.STARTING, start_elapsed_s=12.0, start_budget_s=180.0),
        ("Starting the robot…", "This can take up to 180 seconds. Do not step on the platform yet. (12 s)", "neutral")),
    (dict(step=S.CONNECTED, bringup=B.STOPPING), ("Stopping the robot…", "", "neutral")),
    (dict(step=S.DISCONNECTED, bringup=B.RUNNING_ATTACHED),
        ("Disconnected", "The robot keeps running on riserms.", "neutral")),
]


@pytest.mark.parametrize("kw,expected", STATUS_CASES)
def test_status_table(kw, expected):
    assert fmt.format_conn_status(snap(**kw)) == expected


def test_ready_status():
    s = snap(step=S.CONNECTED, bringup=B.RUNNING_ATTACHED)
    assert fmt.format_conn_status(s, ready=True) == ("Robot ready", "Calibrated. Force plates reporting.", "ok")


ISSUE_CASES = [
    (I.UNREACHABLE, "", "Could not reach riserms. Check that the robot computer is on, you are on the lab network, and the Host is right."),
    (I.HOST_KEY_MISMATCH, "", "The identity of riserms has changed, so the connection was refused. Do not continue. Ask the lab administrator to verify the robot computer."),
    (I.PASSWORD_REJECTED, "", "The password was not accepted. Try again, or check the User name."),
    (I.KEY_INSTALL_FAILED, "", "Could not set up secure access. Check the password and try again."),
    (I.KEY_AUTH_FAILED, "", "Secure access is set up but the robot computer did not accept it. Use Set up SSH key… again."),
    (I.WORKSPACE_MISSING, "/ws/setup.bash", "The robot software was not found at /ws/setup.bash. Open Advanced and check Workspace."),
    (I.BRINGUP_EXITED, "", "The robot software stopped right after starting. Open the log below for the reason."),
    (I.START_TIMEOUT, "", "The robot did not become ready in 180 seconds. It was left as is. Open the log, or press Stop robot."),
    (I.INVALID_FIELD, "Robot CSV folder: use a full path starting with /", "Robot CSV folder: use a full path starting with /"),
    (I.INVALID_FIELD, fmt.RANGE_CHANGE_COPY, fmt.RANGE_CHANGE_COPY),
    (I.ROS_NOT_VISIBLE, "", "Connected, but this app cannot see the robot's data yet. Check the ROS domain ID matches the robot."),
    (I.STOP_NOT_CONFIRMED, "", "Stop not confirmed. Check the robot before restarting."),
    (I.HOST_KEY_REFUSED, "", "The robot computer's identity was not confirmed, so nothing was sent to it."),
    (I.FOREIGN_BRINGUP, "", "Robot software started outside this app is running. You can use it, but Stop robot is only available for software this app started."),
    (I.RUN_LOCKED, "", "Not available while a trial is armed or running."),
    (I.CONNECTION_LOST, "", "The robot may still be running on riserms. Reconnect to take control, or use the robot's own stop."),
    (I.SPAWNER_LOCK_HELD, "/tmp/spawner.lock", "Another ROS launch holds the controller spawner lock (/tmp/spawner.lock). Stop that launch or wait for it to finish, then try again."),
]


@pytest.mark.parametrize("issue,detail,expected", ISSUE_CASES)
def test_issue_copy(issue, detail, expected):
    heading, text, tone = fmt.format_conn_status(snap(issue=issue, issue_detail=detail))
    assert (heading, text, tone) == ("Problem", expected, "alert")


def test_every_issue_has_copy():
    assert set(fmt.ISSUE_COPY) == set(I)


def test_workspace_missing_falls_back_to_field():
    s = snap(issue=I.WORKSPACE_MISSING)
    assert s.fields.remote_workspace in fmt.format_conn_status(s)[1]


@pytest.mark.parametrize("step,pill", [
    (S.DISCONNECTED, ("Not connected", "neutral")),
    (S.CONNECTING, ("Connecting…", "wait")),
    (S.AWAITING_TRUST, ("Verifying host key…", "wait")),
    (S.KEY_SETUP, ("Setting up key…", "wait")),
    (S.CONNECTED, ("Connected", "ok")),
    (S.LOST, ("Connection lost", "alert")),
    (S.FAILED, ("Connection failed", "alert")),
])
def test_connection_pill(step, pill):
    assert fmt.pill_states(snap(step=step))[0] == pill


@pytest.mark.parametrize("state,pill", [
    (B.STOPPED, ("Robot stopped", "neutral")),
    (B.STARTING, ("Starting…", "wait")),
    (B.STOPPING, ("Stopping…", "wait")),
    (B.RUNNING_ATTACHED, ("Robot running", "ok")),
    (B.RUNNING_NOT_ATTACHED, ("Robot running (not attached)", "wait")),
    (B.FAILED, ("Bringup failed", "alert")),
])
def test_bringup_pill(state, pill):
    assert fmt.pill_states(snap(bringup=state))[1] == pill


@pytest.mark.parametrize("state,pill", [
    (M.INHIBITED, ("Motion inhibited", "neutral")),
    (M.ENABLED, ("MOTION ENABLED", "enabled")),
    (M.UNKNOWN, ("Motion unknown", "wait")),
])
def test_motion_pill(state, pill):
    assert fmt.pill_states(snap(motion=state))[2] == pill


def test_all_enum_members_have_pills():
    for step in S:
        fmt.pill_states(snap(step=step))
    for state in B:
        fmt.pill_states(snap(bringup=state))


def test_connect_label():
    assert fmt.connect_label(snap(step=S.LOST)) == "Reconnect"
    assert fmt.connect_label(snap()) == "Connect"


def test_start_progress():
    assert fmt.format_start_progress(7.4, 180.0) == (
        "This can take up to 180 seconds. Do not step on the platform yet. (7 s)")


def allowed(*names):
    return frozenset(names)


TIP_CASES = [
    (rc.ACTION_CONNECT, dict(allowed=allowed(rc.ACTION_CONNECT)), ""),
    (rc.ACTION_CONNECT, dict(allowed=allowed()), "Fill in Host and User first."),
    (rc.ACTION_CONNECT, dict(step=S.CONNECTING, busy=True, allowed=allowed()), "Connecting…"),
    (rc.ACTION_DISCONNECT, dict(step=S.CONNECTED), "Disconnect this app. The robot keeps running."),
    (rc.ACTION_START_ROBOT, dict(step=S.CONNECTED, allowed=allowed(rc.ACTION_START_ROBOT)),
        "Start the robot software on riserms. It starts with motion inhibited."),
    (rc.ACTION_START_ROBOT, dict(allowed=allowed()), "Connect to the robot computer first."),
    (rc.ACTION_START_ROBOT, dict(step=S.CONNECTED, bringup=B.RUNNING_ATTACHED, allowed=allowed()),
        "The robot is already running."),
    (rc.ACTION_START_ROBOT, dict(step=S.CONNECTED, bringup=B.STOPPED, allowed=allowed(),
        fields=ConnectionFields(enabled_axes=())), "Choose at least one axis."),
    (rc.ACTION_START_ROBOT, dict(step=S.CONNECTED, allowed=allowed(), run_locked=True),
        "Not available while a trial is armed or running."),
    (rc.ACTION_STOP_ROBOT, dict(allowed=allowed(rc.ACTION_STOP_ROBOT)), "Stop the robot software on riserms."),
    (rc.ACTION_STOP_ROBOT, dict(allowed=allowed()), "The robot is not running."),
    (rc.ACTION_STOP_ROBOT, dict(allowed=allowed(), run_locked=True),
        "Not available while a trial is armed or running. Use ABORT first."),
    (rc.ACTION_ENABLE_MOTION, dict(allowed=allowed(rc.ACTION_ENABLE_MOTION)),
        "Restart the robot with motion allowed. You will be asked to confirm."),
    (rc.ACTION_ENABLE_MOTION, dict(allowed=allowed(), bringup=B.STOPPED), "Start the robot first."),
    (rc.ACTION_ENABLE_MOTION, dict(allowed=allowed(), bringup=B.RUNNING_NOT_ATTACHED), "Wait until the robot is ready."),
    (rc.ACTION_ENABLE_MOTION, dict(allowed=allowed(), bringup=B.RUNNING_ATTACHED, run_locked=True),
        "Not available while a trial is armed or running."),
    (rc.ACTION_INHIBIT_MOTION, dict(allowed=allowed(rc.ACTION_INHIBIT_MOTION)), "Restart the robot with motion blocked."),
    (rc.ACTION_INHIBIT_MOTION, dict(allowed=allowed(), bringup=B.STOPPED), "Start the robot first."),
]


@pytest.mark.parametrize("name,kw,expected", TIP_CASES)
def test_button_tooltip(name, kw, expected):
    assert fmt.button_tooltip(name, snap(**kw)) == expected


def test_module_is_qt_and_riser_free():
    import inspect
    source = inspect.getsource(fmt)
    assert "PySide6" not in source and "backend.riser" not in source
    assert replace(snap(), step=S.CONNECTED).step is S.CONNECTED
