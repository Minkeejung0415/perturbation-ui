from dataclasses import replace

import pytest
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFrame, QLabel, QLineEdit, QPushButton, QSpinBox,
                               QToolButton)
from PySide6.QtCore import Qt

from fakes_connection import FakeRobotConnection
from perturbation_ui.backend.robot_connection import (
    ACTION_CONNECT, ACTION_DISCONNECT, ACTION_EDIT_SETTINGS, ACTION_ENABLE_MOTION, ACTION_INHIBIT_MOTION,
    ACTION_SELECT_BACKEND, ACTION_START_ROBOT, ACTION_STOP_ROBOT, BackendChoice, BringupState,
    ConnectionFields, ConnectionStep, MotionState, RobotConnectionSnapshot)
from perturbation_ui.widgets.tabs import riser_connection_panel as module

REAL = ConnectionFields(backend=BackendChoice.REAL)

NAMES = {
    QFrame: ("riserConnStatus",),
    QLabel: ("riserConnTitle", "riserConnIntro", "riserConnRemembered", "riserConnState", "riserBringupState",
             "riserMotionState", "riserConnStatusHeading", "riserConnStatusDetail"),
    QComboBox: ("riserBackendCombo", "riserPendulumModeCombo"),
    QLineEdit: ("riserHostEdit", "riserUserEdit", "riserRemoteCsvEdit", "riserWorkspaceEdit"),
    QSpinBox: ("riserDomainSpin", "riserPortSpin"),
    QCheckBox: ("riserAxisBottomCheck", "riserAxisHipCheck", "riserAxisTorsoCheck", "riserForcePlatesCheck"),
    QToolButton: ("riserAdvancedToggle",),
    QPushButton: ("riserConnectButton", "riserDisconnectButton", "riserStartRobotButton",
                  "riserStopRobotButton", "riserMotionToggleButton", "riserSetupKeyButton"),
}


def snap(**kw):
    kw.setdefault("fields", REAL)
    kw.setdefault("allowed", frozenset({ACTION_CONNECT, ACTION_SELECT_BACKEND, ACTION_EDIT_SETTINGS}))
    return RobotConnectionSnapshot(**kw)


@pytest.fixture
def env(qtbot):
    fake = FakeRobotConnection(snap())
    panel = module.RiserConnectionPanel(fake)
    qtbot.addWidget(panel)
    panel.show()
    yield panel, fake
    panel.shutdown()


def child(panel, kind, name):
    widget = panel.findChild(kind, name)
    assert widget is not None, name
    return widget


def set_state(env, **kw):
    panel, fake = env
    fake.state = snap(**kw)
    panel.refresh()


def test_all_object_names_exist(env):
    panel, _ = env
    for kind, names in NAMES.items():
        for name in names:
            child(panel, kind, name)
    assert panel.objectName() == "riserConnectionCard"


def test_labels_plain_text_and_ranges(env):
    panel, _ = env
    for label in panel.findChildren(QLabel):
        assert label.textFormat() == Qt.TextFormat.PlainText
    domain = child(panel, QSpinBox, "riserDomainSpin")
    assert (domain.minimum(), domain.maximum()) == (0, 232)
    port = child(panel, QSpinBox, "riserPortSpin")
    assert (port.minimum(), port.maximum(), port.value()) == (1, 65535, 22)


def test_timer_interval(env):
    panel, _ = env
    assert panel._timer.interval() == 200


def test_sim_backend_hides_remote_controls(env):
    set_state(env, fields=ConnectionFields(backend=BackendChoice.GAZEBO))
    panel, _ = env
    for kind, name in ((QLineEdit, "riserHostEdit"), (QLineEdit, "riserUserEdit"),
                       (QPushButton, "riserConnectButton"), (QPushButton, "riserStartRobotButton"),
                       (QPushButton, "riserMotionToggleButton"), (QLabel, "riserMotionState")):
        assert child(panel, kind, name).isHidden(), name
    assert child(panel, QLabel, "riserConnIntro").text() == "Simulation runs on this computer."


def test_real_backend_shows_remote_controls(env):
    panel, _ = env
    for kind, name in ((QLineEdit, "riserHostEdit"), (QPushButton, "riserConnectButton"),
                       (QLabel, "riserMotionState")):
        assert not child(panel, kind, name).isHidden(), name


def test_backend_combo_calls_select_backend_and_never_connects(env):
    panel, fake = env
    combo = child(panel, QComboBox, "riserBackendCombo")
    combo.setCurrentIndex(combo.findData(BackendChoice.MOCK_BENCH))
    assert ("select_backend", BackendChoice.MOCK_BENCH) in fake.requested
    assert not any(r[0] == "connect" for r in fake.requested)


def test_field_edit_calls_update_fields(env):
    panel, fake = env
    host = child(panel, QLineEdit, "riserHostEdit")
    host.setText("10.0.0.5")
    host.editingFinished.emit()
    child(panel, QCheckBox, "riserAxisHipCheck").setChecked(False)
    updates = [r[1] for r in fake.requested if r[0] == "update_fields"]
    assert updates[0].host == "10.0.0.5"
    assert updates[-1].enabled_axes == ("bottom", "torso")


def test_field_issues_shown_inline(env):
    panel, fake = env
    fake.field_issues = ("host: must not be empty",)
    host = child(panel, QLineEdit, "riserHostEdit")
    host.editingFinished.emit()
    assert child(panel, QLabel, "riserConnStatusDetail").text() == "host: must not be empty"
    assert child(panel, QFrame, "riserConnStatus").property("tone") == "alert"
    fake.field_issues = ()
    host.editingFinished.emit()
    assert child(panel, QFrame, "riserConnStatus").property("tone") == "neutral"


def test_env_overridden_fields_read_only(env):
    set_state(env, overridden=(("host", "RISER_HOST"), ("ros_domain_id", "ROS_DOMAIN_ID")))
    panel, _ = env
    host = child(panel, QLineEdit, "riserHostEdit")
    assert host.isReadOnly() and not host.isEnabled()
    assert host.toolTip() == "Set by environment variable RISER_HOST"
    assert child(panel, QSpinBox, "riserDomainSpin").toolTip() == "Set by environment variable ROS_DOMAIN_ID"
    assert child(panel, QLineEdit, "riserUserEdit").isEnabled()


def test_pills_follow_snapshot(env):
    set_state(env, step=ConnectionStep.CONNECTED, bringup=BringupState.RUNNING_ATTACHED,
              motion=MotionState.ENABLED, allowed=frozenset({ACTION_DISCONNECT, ACTION_STOP_ROBOT,
                                                             ACTION_INHIBIT_MOTION}))
    panel, _ = env
    assert child(panel, QLabel, "riserConnState").text() == "Connected"
    assert child(panel, QLabel, "riserBringupState").text() == "Robot running"
    motion = child(panel, QLabel, "riserMotionState")
    assert motion.text() == "MOTION ENABLED" and motion.property("tone") == "enabled"
    assert child(panel, QPushButton, "riserMotionToggleButton").text() == "Inhibit motion"


def test_status_block_uses_formatter(env):
    panel, _ = env
    assert child(panel, QLabel, "riserConnStatusHeading").text() == "Not connected"
    assert child(panel, QLabel, "riserConnStatusDetail").text() == "Press Connect to reach riserms."


def primaries(panel):
    return [b.objectName() for b in panel.findChildren(QPushButton) if b.property("primary") == "true"]


def test_single_accent_button(env):
    panel, _ = env
    assert primaries(panel) == ["riserConnectButton"]
    set_state(env, step=ConnectionStep.CONNECTED, bringup=BringupState.STOPPED,
              allowed=frozenset({ACTION_DISCONNECT, ACTION_START_ROBOT}))
    assert primaries(panel) == ["riserStartRobotButton"]
    set_state(env, step=ConnectionStep.CONNECTED, bringup=BringupState.RUNNING_ATTACHED,
              allowed=frozenset({ACTION_DISCONNECT, ACTION_STOP_ROBOT}))
    assert primaries(panel) == []


def test_enablement_follows_allowed_and_tooltips(env):
    panel, _ = env
    connect = child(panel, QPushButton, "riserConnectButton")
    start = child(panel, QPushButton, "riserStartRobotButton")
    assert connect.isEnabled() and not start.isEnabled()
    assert start.toolTip() == "Connect to the robot computer first."
    set_state(env, step=ConnectionStep.LOST, allowed=frozenset({ACTION_CONNECT}))
    assert connect.text() == "Reconnect"


def test_buttons_no_autodefault_and_enter_does_not_connect(env, qtbot):
    panel, fake = env
    for button in panel.findChildren(QPushButton):
        assert not button.autoDefault()
    host = child(panel, QLineEdit, "riserHostEdit")
    qtbot.keyClick(host, Qt.Key.Key_Return)
    assert not any(r[0] == "connect" for r in fake.requested)


def test_log_lines(env):
    panel, _ = env
    assert panel.log_lines() == ["No robot output yet."]
    set_state(env, log_tail=("a", "b"))
    assert panel.log_lines() == ["a", "b"]


def test_advanced_toggle_reveals_workspace_and_port(env):
    panel, _ = env
    workspace = child(panel, QLineEdit, "riserWorkspaceEdit")
    assert not workspace.isVisible()
    child(panel, QToolButton, "riserAdvancedToggle").setChecked(True)
    assert workspace.isVisible() and child(panel, QSpinBox, "riserPortSpin").isVisible()


# ---------------------------------------------------------------- Task 2
from PySide6.QtWidgets import QDialog

from perturbation_ui.backend.robot_connection import HostKeyPrompt, PasswordPrompt


def dialogs_named(panel, name):
    return [d for d in panel.findChildren(QDialog, name) if d.isVisible()]


def test_host_key_prompt_opens_one_nonblocking_dialog_and_accept(env):
    panel, fake = env
    prompt = HostKeyPrompt("riserms", "SHA256:abc", "ssh-ed25519")
    set_state(env, step=ConnectionStep.AWAITING_TRUST, prompt=prompt)
    set_state(env, step=ConnectionStep.AWAITING_TRUST, prompt=prompt)
    panel.refresh()
    found = dialogs_named(panel, "riserHostKeyDialog")
    assert len(found) == 1
    child(found[0], QPushButton, "riserHostKeyTrustButton").click()
    assert ("answer_host_key", True) in fake.requested


def test_host_key_refuse_and_close_refuse(env):
    panel, fake = env
    set_state(env, prompt=HostKeyPrompt("riserms", "SHA256:abc", "ssh-ed25519"))
    dialogs_named(panel, "riserHostKeyDialog")[0].reject()
    assert fake.requested.count(("answer_host_key", False)) == 1
    assert ("answer_host_key", True) not in fake.requested


def test_prompt_cleared_closes_dialog_without_answer(env):
    panel, fake = env
    set_state(env, prompt=HostKeyPrompt("riserms", "SHA256:abc", "ssh-ed25519"))
    assert dialogs_named(panel, "riserHostKeyDialog")
    set_state(env, prompt=None)
    assert not dialogs_named(panel, "riserHostKeyDialog")
    assert not any(r[0] == "answer_host_key" for r in fake.requested)


def test_password_prompt_accept_clears_field_and_never_logs_password(env):
    panel, fake = env
    set_state(env, step=ConnectionStep.KEY_SETUP, prompt=PasswordPrompt("smplab", "riserms"))
    dialog = dialogs_named(panel, "riserKeySetupDialog")[0]
    field = child(dialog, QLineEdit, "riserKeySetupPassword")
    field.setText("hunter2")
    child(dialog, QPushButton, "riserKeySetupOk").click()
    assert ("provide_password", True) in fake.requested
    assert field.text() == ""
    assert "hunter2" not in repr(fake.requested)


def test_password_cancel_and_retry_text(env):
    panel, fake = env
    set_state(env, prompt=PasswordPrompt("smplab", "riserms", retry=True))
    dialog = dialogs_named(panel, "riserKeySetupDialog")[0]
    assert child(dialog, QLabel, "riserKeySetupRetry")
    child(dialog, QPushButton, "riserKeySetupCancel").click()
    assert ("provide_password", False) in fake.requested


def test_plain_actions_have_no_dialog(env):
    panel, fake = env
    set_state(env, step=ConnectionStep.CONNECTED, bringup=BringupState.STOPPED,
              allowed=frozenset({ACTION_CONNECT, ACTION_DISCONNECT, ACTION_START_ROBOT}))
    for name in ("riserConnectButton", "riserDisconnectButton", "riserStartRobotButton"):
        child(panel, QPushButton, name).click()
    names = [r[0] for r in fake.requested if r[0] in ("connect", "disconnect", "start_robot")]
    assert names == ["connect", "disconnect", "start_robot"]


RUNNING = dict(step=ConnectionStep.CONNECTED, bringup=BringupState.RUNNING_ATTACHED,
               motion=MotionState.INHIBITED,
               allowed=frozenset({ACTION_DISCONNECT, ACTION_STOP_ROBOT, ACTION_ENABLE_MOTION}))


def test_stop_robot_confirmation(env, monkeypatch):
    panel, fake = env
    set_state(env, **RUNNING)
    stop = child(panel, QPushButton, "riserStopRobotButton")
    monkeypatch.setattr(module, "confirm_stop_robot", lambda parent, host: False)
    stop.click()
    assert not any(r[0] == "stop_robot" for r in fake.requested)
    monkeypatch.setattr(module, "confirm_stop_robot", lambda parent, host: True)
    stop.click()
    assert ("stop_robot", True) in fake.requested


def test_enable_motion_dialog_confirm(env):
    panel, fake = env
    set_state(env, **RUNNING)
    child(panel, QPushButton, "riserMotionToggleButton").click()
    dialog = dialogs_named(panel, "riserEnableMotionDialog")[0]
    confirm = child(dialog, QPushButton, "riserEnableMotionConfirm")
    assert not confirm.isEnabled()
    for i in (1, 2, 3):
        child(dialog, QCheckBox, f"riserEnableConfirm{i}").setChecked(True)
    confirm.click()
    assert ("enable_motion", True) in fake.requested


def test_enable_motion_keep_inhibited(env):
    panel, fake = env
    set_state(env, **RUNNING)
    child(panel, QPushButton, "riserMotionToggleButton").click()
    child(dialogs_named(panel, "riserEnableMotionDialog")[0], QPushButton, "riserEnableMotionKeep").click()
    assert not any(r[0] == "enable_motion" for r in fake.requested)


def test_inhibit_motion_confirmation(env, monkeypatch):
    panel, fake = env
    set_state(env, **{**RUNNING, "motion": MotionState.ENABLED,
                      "allowed": frozenset({ACTION_DISCONNECT, ACTION_STOP_ROBOT, ACTION_INHIBIT_MOTION})})
    monkeypatch.setattr(module, "confirm_inhibit_motion", lambda parent: True)
    child(panel, QPushButton, "riserMotionToggleButton").click()
    assert ("inhibit_motion", True) in fake.requested


@pytest.mark.parametrize("state", ["ARMED", "RUNNING"])
def test_run_lock_disables_and_forwards(env, state):
    panel, fake = env
    set_state(env, **RUNNING)
    panel.on_run_state_changed(state)
    assert fake.run_locked is True
    for name in ("riserStartRobotButton", "riserStopRobotButton", "riserMotionToggleButton"):
        assert not child(panel, QPushButton, name).isEnabled(), name
    assert child(panel, QPushButton, "riserMotionToggleButton").toolTip() == \
        "Not available while a trial is armed or running."
    panel.on_run_state_changed("IDLE")
    assert fake.run_locked is False
    assert child(panel, QPushButton, "riserStopRobotButton").isEnabled()


def test_disconnect_needs_no_confirmation(env, monkeypatch):
    panel, fake = env
    set_state(env, **RUNNING)
    monkeypatch.setattr(module, "confirm_stop_robot", lambda *a: pytest.fail("no confirmation expected"))
    child(panel, QPushButton, "riserDisconnectButton").click()
    assert ("disconnect",) in fake.requested
