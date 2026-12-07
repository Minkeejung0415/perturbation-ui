from dataclasses import replace
from types import SimpleNamespace
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QPushButton, QLabel, QCheckBox, QComboBox, QLineEdit, QPlainTextEdit, QFrame
from fakes_riser import FakeRobotSession
from perturbation_ui.backend.robot_session import RobotSessionSnapshot, SessionStep
from perturbation_ui.widgets.tabs import riser_tab as module


@pytest.fixture
def tab(qtbot):
    session = FakeRobotSession()
    widget = module.RiserTab(session, lambda: SimpleNamespace(variables=[SimpleNamespace(name="torque"), SimpleNamespace(name="force_y")]))
    qtbot.addWidget(widget)
    widget.show()
    yield widget, session
    widget.shutdown()


def child(tab, kind, name):
    return tab[0].findChild(kind, name)


def test_header(tab):
    assert any(l.text() == "RISER (Gazebo simulation)" for l in tab[0].findChildren(QLabel))


def test_plain_labels(tab):
    assert all(l.textFormat() == Qt.TextFormat.PlainText for l in tab[0].findChildren(QLabel))


def test_launch_headless(tab):
    child(tab, QCheckBox, "riserHeadlessCheck").setChecked(True)
    child(tab, QPushButton, "riserLaunchButton").click()
    assert tab[1].requested == ["launch"]


def test_actions_and_busy(tab, monkeypatch):
    monkeypatch.setattr(module, "confirm_return_home", lambda parent: True)
    for action, name in module.ACTION_BUTTONS:
        if action in {"calibrate", "confirm_motion_enable"}:
            continue
        tab[1].state = replace(tab[1].state, allowed=frozenset({action}))
        tab[0].refresh()
        button = child(tab, QPushButton, name)
        assert button.isEnabled()
        button.click()
        assert tab[1].requested[-1] == action
    tab[1].state = replace(tab[1].state, busy=True, allowed=frozenset({"abort_motion", "stop"}))
    tab[0].refresh()
    assert child(tab, QPushButton, "riserAbortMotionButton").isEnabled()
    assert not child(tab, QPushButton, "riserStopButton").isEnabled()


def test_return_home_decline(tab, monkeypatch):
    monkeypatch.setattr(module, "confirm_return_home", lambda parent: False)
    tab[1].state = replace(tab[1].state, allowed=frozenset({"return_home"}))
    tab[0].refresh()
    child(tab, QPushButton, "riserReturnHomeButton").click()
    assert not tab[1].requested


@pytest.mark.parametrize("source, text", [("measured", "measured"), ("carried", "carried from first weighing"), ("override", "Parameters override")])
def test_mass(tab, source, text):
    tab[1].state = replace(tab[1].state, subject_mass_kg=71.3, mass_source=source)
    tab[0].refresh()
    assert child(tab, QLabel, "riserMassLabel").text() == f"Subject mass: 71.3 kg ({text})"


def test_status_logs_controllers(tab):
    tab[1].state = replace(tab[1].state, step=SessionStep.HOMING, busy_text="waiting", log_tail=("<hello>",),
        controllers=(("test", "active"),), plot_status="open")
    tab[0].refresh()
    assert "HOMING" in child(tab, QLabel, "riserStepLabel").text()
    assert "waiting" in child(tab, QLabel, "riserStepLabel").text()
    assert child(tab, QPlainTextEdit, "riserLogTail").toPlainText() == "<hello>"
    assert child(tab, QPlainTextEdit, "riserLogTail").isReadOnly()
    assert "test: active" in child(tab, QLabel, "riserControllers").text()


def test_mapping_and_none(tab):
    combo = child(tab, QComboBox, "riserApVariableCombo")
    assert [combo.itemText(i) for i in range(combo.count())] == ["(none)", "torque", "force_y"]
    combo.setCurrentIndex(2)
    assert tab[1].state.ap_variable == "force_y"
    combo.setCurrentIndex(0)
    assert tab[1].state.ap_variable is None


def test_roles_and_library_refresh(tab):
    tab[1].state = replace(tab[1].state, ap_variable="torque")
    tab[0].on_library_changed("VALID")
    assert child(tab, QComboBox, "riserApVariableCombo").currentText() == "torque"
    assert "preview only" in child(tab, QLabel, "riserChannelRoles").text()


def test_bag_choice(tab, monkeypatch):
    monkeypatch.setattr(module, "choose_directory", lambda parent, start: "/mnt/c/bags")
    child(tab, QPushButton, "riserBagRootButton").click()
    assert tab[1].bag_root == "/mnt/c/bags"
    assert child(tab, QLineEdit, "riserBagRootEdit").text() == "/mnt/c/bags"
    assert child(tab, QLabel, "riserBagRootWarning").isVisible()


def test_error_panel_verbatim(tab):
    tab[1].state = replace(tab[1].state, errors=("<b>refused</b>",))
    tab[0].refresh()
    panel = child(tab, QFrame, "riserErrorPanel")
    assert panel.isVisible()
    assert any(label.text() == "<b>refused</b>" for label in panel.findChildren(QLabel))
    child(tab, QPushButton, "riserClearErrorsButton").click()
    assert not panel.isVisible()


def test_local_issues(tab):
    tab[1].ap_issues = ("wrong units",)
    child(tab, QComboBox, "riserApVariableCombo").setCurrentIndex(1)
    assert any(l.text() == "wrong units" for l in tab[0].findChildren(QLabel))


def test_run_lock(tab):
    for state in ("ARMED", "RUNNING", "READY"):
        tab[0].on_run_state_changed(state)
        assert child(tab, QComboBox, "riserApVariableCombo").isEnabled() == (state == "READY")
        assert child(tab, QPushButton, "riserBagRootButton").isEnabled() == (state == "READY")


def test_last_recording(tab):
    tab[1].state = replace(tab[1].state, last_bag_dir="/bags/one")
    tab[0].refresh()
    assert child(tab, QLabel, "riserLastBagLabel").text() == "Last recording: /bags/one"

def test_real_calibration_confirmation_and_state(tab, monkeypatch):
    from PySide6.QtWidgets import QLabel, QTableWidget
    from perturbation_ui.backend.robot_session import DriveRow, PendulumState

    view, session = tab
    session.state = replace(session.state, backend_kind="real", commissioning_inhibited=True,
                            pendulum_state=PendulumState.VERTICAL, drives=(DriveRow("bottom_motor"),),
                            gate_reasons=("motion inhibited",), allowed=frozenset({"calibrate"}))
    view.refresh()
    button = child(tab, QPushButton, "riserCalibrateButton")
    monkeypatch.setattr(module, "confirm_real_calibration", lambda _: False)
    button.click()
    assert not session.requested
    monkeypatch.setattr(module, "confirm_real_calibration", lambda _: True)
    button.click()
    assert session.requested == [("calibrate", True)]
    assert "VERTICAL" in child(tab, QLabel, "riserPendulumState").text()
    assert "motion inhibited" in child(tab, QLabel, "riserGateReasons").text()
    assert child(tab, QTableWidget, "riserHardwareTable").rowCount() == 1
    view.on_run_state_changed("RUNNING")
    assert not button.isEnabled()
