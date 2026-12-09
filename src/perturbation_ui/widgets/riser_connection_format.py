"""Pure copy formatters for the RISER Connection panel (GUI-free, snapshot enums only)."""

from __future__ import annotations

from perturbation_ui.backend.robot_connection import (
    ACTION_CONNECT,
    ACTION_DISCONNECT,
    ACTION_ENABLE_MOTION,
    ACTION_INHIBIT_MOTION,
    ACTION_SETUP_KEY,
    ACTION_START_ROBOT,
    ACTION_STOP_ROBOT,
    BringupState,
    ConnectionIssue,
    ConnectionStep,
    MotionState,
    RobotConnectionSnapshot,
)

TONE_NEUTRAL = "neutral"
TONE_OK = "ok"
TONE_ALERT = "alert"

RANGE_CHANGE_COPY = "Close and reopen ExpMaster to change the ROS domain ID."

ISSUE_COPY: dict[ConnectionIssue, str] = {
    ConnectionIssue.UNREACHABLE: "Could not reach {host}. Check that the robot computer is on, you are on the lab network, and the Host is right.",
    ConnectionIssue.HOST_KEY_MISMATCH: "The identity of {host} has changed, so the connection was refused. Do not continue. Ask the lab administrator to verify the robot computer.",
    ConnectionIssue.HOST_KEY_REFUSED: "The robot computer's identity was not confirmed, so nothing was sent to it.",
    ConnectionIssue.PASSWORD_REJECTED: "The password was not accepted. Try again, or check the User name.",
    ConnectionIssue.KEY_INSTALL_FAILED: "Could not set up secure access. Check the password and try again.",
    ConnectionIssue.KEY_AUTH_FAILED: "Secure access is set up but the robot computer did not accept it. Use Set up SSH key… again.",
    ConnectionIssue.WORKSPACE_MISSING: "The robot software was not found at {path}. Open Advanced and check Workspace.",
    ConnectionIssue.BRINGUP_EXITED: "The robot software stopped right after starting. Open the log below for the reason.",
    ConnectionIssue.START_TIMEOUT: "The robot did not become ready in {n} seconds. It was left as is. Open the log, or press Stop robot.",
    ConnectionIssue.INVALID_FIELD: "{detail}",
    ConnectionIssue.ROS_NOT_VISIBLE: "Connected, but this app cannot see the robot's data yet. Check the ROS domain ID matches the robot.",
    ConnectionIssue.STOP_NOT_CONFIRMED: "Stop not confirmed. Check the robot before restarting.",
    ConnectionIssue.FOREIGN_BRINGUP: "Robot software started outside this app is running. You can use it, but Stop robot is only available for software this app started.",
    ConnectionIssue.RUN_LOCKED: "Not available while a trial is armed or running.",
    ConnectionIssue.CONNECTION_LOST: "The robot may still be running on {host}. Reconnect to take control, or use the robot's own stop.",
    ConnectionIssue.SPAWNER_LOCK_HELD: "Another ROS launch holds the controller spawner lock ({path}). Stop that launch or wait for it to finish, then try again.",
}

_RUNNING = (BringupState.RUNNING_ATTACHED, BringupState.RUNNING_NOT_ATTACHED, BringupState.FOREIGN)
_RUN_LOCK_TIP = "Not available while a trial is armed or running."


def _host(snapshot: RobotConnectionSnapshot) -> str:
    return snapshot.host_label or snapshot.fields.host


def format_issue(snapshot: RobotConnectionSnapshot) -> str:
    issue = snapshot.issue
    if issue is None:
        return ""
    template = ISSUE_COPY[issue]
    detail = snapshot.issue_detail
    path = detail or (snapshot.fields.remote_workspace if issue is ConnectionIssue.WORKSPACE_MISSING else "")
    if issue is ConnectionIssue.INVALID_FIELD:
        return detail or "Invalid setting."
    return template.format(host=_host(snapshot), path=path, n=int(snapshot.start_budget_s), detail=detail)


def format_start_progress(elapsed_s: float, budget_s: float) -> str:
    return (f"This can take up to {int(budget_s)} seconds. Do not step on the platform yet. "
            f"({int(elapsed_s)} s)")


def _motion_word(snapshot: RobotConnectionSnapshot) -> str:
    if snapshot.motion is MotionState.ENABLED:
        return "ENABLED"
    if snapshot.motion is MotionState.INHIBITED:
        return "inhibited"
    return "unknown"


def format_conn_status(snapshot: RobotConnectionSnapshot, ready: bool = False) -> tuple[str, str, str]:
    """Return (heading, detail, tone) for the status block."""
    if snapshot.issue is not None:
        return "Problem", format_issue(snapshot), TONE_ALERT
    host = _host(snapshot)
    step, bringup = snapshot.step, snapshot.bringup
    if step is ConnectionStep.CONNECTING:
        return f"Connecting to {host}…", "", TONE_NEUTRAL
    if step is ConnectionStep.AWAITING_TRUST:
        return ("Check this computer",
                "Compare the fingerprint with the one posted on the robot computer, then confirm.", TONE_NEUTRAL)
    if step is ConnectionStep.KEY_SETUP:
        return "Setting up secure access…", "Installing this laptop's key. This happens once.", TONE_NEUTRAL
    if step is ConnectionStep.LOST:
        return ("Connection lost", ISSUE_COPY[ConnectionIssue.CONNECTION_LOST].format(host=host), TONE_ALERT)
    if step is ConnectionStep.FAILED:
        return "Connection failed", "Press Connect to try again.", TONE_ALERT
    if step is ConnectionStep.DISCONNECTED:
        if bringup in (BringupState.RUNNING_ATTACHED, BringupState.RUNNING_NOT_ATTACHED):
            return "Disconnected", f"The robot keeps running on {host}.", TONE_NEUTRAL
        return "Not connected", f"Press Connect to reach {host}.", TONE_NEUTRAL
    # CONNECTED
    if bringup is BringupState.STARTING:
        elapsed = snapshot.start_elapsed_s or 0.0
        return "Starting the robot…", format_start_progress(elapsed, snapshot.start_budget_s), TONE_NEUTRAL
    if bringup is BringupState.STOPPING:
        return "Stopping the robot…", "", TONE_NEUTRAL
    if bringup is BringupState.RUNNING_ATTACHED:
        if ready:
            return "Robot ready", "Calibrated. Force plates reporting.", TONE_OK
        if snapshot.reattached:
            return ("Robot already running",
                    "Reconnected to the robot started earlier. Nothing was restarted.", TONE_OK)
        return "Robot running", f"Motion is {_motion_word(snapshot)}. Telemetry is live.", TONE_OK
    if bringup in (BringupState.RUNNING_NOT_ATTACHED, BringupState.FOREIGN):
        heading = "Robot already running" if snapshot.reattached else "Robot running"
        return heading, f"Motion is {_motion_word(snapshot)}. Waiting for telemetry.", TONE_NEUTRAL
    return f"Connected to {host}", "The robot software is not running. Press Start robot.", TONE_OK


def pill_states(snapshot: RobotConnectionSnapshot) -> tuple[tuple[str, str], tuple[str, str], tuple[str, str]]:
    """Return ((text, tone) for connection, bringup, motion)."""
    conn = {
        ConnectionStep.DISCONNECTED: ("Not connected", "neutral"),
        ConnectionStep.CONNECTING: ("Connecting…", "wait"),
        ConnectionStep.AWAITING_TRUST: ("Verifying host key…", "wait"),
        ConnectionStep.KEY_SETUP: ("Setting up key…", "wait"),
        ConnectionStep.CONNECTED: ("Connected", "ok"),
        ConnectionStep.LOST: ("Connection lost", "alert"),
        ConnectionStep.FAILED: ("Connection failed", "alert"),
    }[snapshot.step]
    bring = {
        BringupState.UNKNOWN: ("Robot state unknown", "neutral"),
        BringupState.STOPPED: ("Robot stopped", "neutral"),
        BringupState.STARTING: ("Starting…", "wait"),
        BringupState.STOPPING: ("Stopping…", "wait"),
        BringupState.RUNNING_ATTACHED: ("Robot running", "ok"),
        BringupState.RUNNING_NOT_ATTACHED: ("Robot running (not attached)", "wait"),
        BringupState.FAILED: ("Bringup failed", "alert"),
        BringupState.STUCK: ("Stop not confirmed", "alert"),
        BringupState.FOREIGN: ("Robot running (external)", "wait"),
    }[snapshot.bringup]
    motion = {
        MotionState.INHIBITED: ("Motion inhibited", "neutral"),
        MotionState.ENABLED: ("MOTION ENABLED", "enabled"),
        MotionState.UNKNOWN: ("Motion unknown", "wait"),
    }[snapshot.motion]
    return conn, bring, motion


def connect_label(snapshot: RobotConnectionSnapshot) -> str:
    return "Reconnect" if snapshot.step is ConnectionStep.LOST else "Connect"


def button_tooltip(name: str, snapshot: RobotConnectionSnapshot) -> str:
    """UI-SPEC tooltip for an action button, covering enabled and every disabled reason."""
    host = _host(snapshot)
    enabled = name in snapshot.allowed
    connected = snapshot.step is ConnectionStep.CONNECTED
    if name == ACTION_CONNECT:
        if snapshot.step is ConnectionStep.CONNECTING or snapshot.busy:
            return "Connecting…"
        if not enabled:
            return "Fill in Host and User first."
        return ""
    if name == ACTION_DISCONNECT:
        return "Disconnect this app. The robot keeps running."
    if name == ACTION_SETUP_KEY:
        return ""
    if name == ACTION_START_ROBOT:
        if enabled:
            return f"Start the robot software on {host}. It starts with motion inhibited."
        if not connected:
            return "Connect to the robot computer first."
        if snapshot.run_locked:
            return _RUN_LOCK_TIP
        if not snapshot.fields.enabled_axes:
            return "Choose at least one axis."
        return "The robot is already running."
    if name == ACTION_STOP_ROBOT:
        if enabled:
            return f"Stop the robot software on {host}."
        if snapshot.run_locked:
            return _RUN_LOCK_TIP + " Use ABORT first."
        return "The robot is not running."
    if name in (ACTION_ENABLE_MOTION, ACTION_INHIBIT_MOTION):
        if enabled:
            if name == ACTION_ENABLE_MOTION:
                return "Restart the robot with motion allowed. You will be asked to confirm."
            return "Restart the robot with motion blocked."
        if snapshot.run_locked:
            return _RUN_LOCK_TIP
        if snapshot.bringup not in _RUNNING:
            return "Start the robot first."
        return "Wait until the robot is ready."
    return ""
