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
