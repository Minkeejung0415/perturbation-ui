from dataclasses import replace

import pytest
from PySide6.QtWidgets import QLabel, QPushButton

from fakes_connection import FakeRobotConnection
from fakes_riser import FakeRobotSession
from perturbation_ui.backend.robot_connection import (
    ACTION_STOP_ROBOT, BringupState, MotionState, RobotConnectionSnapshot,
)
from perturbation_ui.main_window import MainWindow
from perturbation_ui.widgets import riser_connection_dialogs


def make_window(qtbot, backend, bringup=BringupState.RUNNING_ATTACHED):
    allowed = frozenset({ACTION_STOP_ROBOT}) if bringup == BringupState.RUNNING_ATTACHED else frozenset()
    connection = FakeRobotConnection(RobotConnectionSnapshot(bringup=bringup, allowed=allowed))
    connection.running = bringup != BringupState.STOPPED
    session = FakeRobotSession()
    window = MainWindow(backend, session, connection)
    qtbot.addWidget(window)
    window.show()
    return window, connection


@pytest.mark.parametrize("choice", ["leave", "cancel", "no_robot"])
def test_close_policy(qtbot, stub_backend, monkeypatch, choice):
    bringup = BringupState.STOPPED if choice == "no_robot" else BringupState.FOREIGN
    window, connection = make_window(qtbot, stub_backend, bringup)
    prompts = []
    monkeypatch.setattr(riser_connection_dialogs, "ask_close_while_running",
                        lambda parent, host, can_stop: prompts.append(can_stop) or choice)
    assert window.close() is (choice != "cancel")
    assert prompts == ([] if choice == "no_robot" else [False])
    if choice == "cancel":
        assert window.isVisible()
        assert ("save_settings",) not in connection.requested
        connection.running = False
        window.close()
    assert connection.requested[-2:] == [("save_settings",), ("shutdown", False)]


@pytest.mark.parametrize("terminal", [BringupState.STOPPED, BringupState.STUCK, None])
def test_close_with_stop(qtbot, stub_backend, monkeypatch, terminal):
    window, connection = make_window(qtbot, stub_backend)
    monkeypatch.setattr(riser_connection_dialogs, "ask_close_while_running",
                        lambda parent, host, can_stop: "stop" if can_stop else "cancel")
    clock = [0.0]
    window._close_clock = lambda: clock[0]
    assert not window.close()
    assert connection.requested[-1] == ("stop_robot", True)
    assert not window.isEnabled()
    if terminal is None:
        clock[0] = 61.0
    else:
        connection.state = replace(connection.state, bringup=terminal)
    if terminal == BringupState.STOPPED:
        qtbot.waitUntil(lambda: not window.isVisible(), timeout=8000)
    else:
        qtbot.waitUntil(window.isEnabled, timeout=8000)
    if terminal == BringupState.STOPPED:
        assert not window.isVisible()
        assert connection.requested[-2:] == [("save_settings",), ("shutdown", False)]
    else:
        assert window.isVisible()
        assert "Stop not confirmed" in window.statusBar().currentMessage()
        connection.running = False
        window.close()


def test_panel_and_run_lock(qtbot, stub_backend, monkeypatch):
    session = FakeRobotSession()
    session.state = replace(session.snapshot(), backend_kind="real")
    connection = FakeRobotConnection(RobotConnectionSnapshot(motion=MotionState.ENABLED))
    window = MainWindow(stub_backend, session, connection)
    qtbot.addWidget(window)
    tab = window._riser_tab
    assert tab._header.parentWidget().layout().itemAt(0).widget().objectName() == "riserConnectionCard"
    assert tab.findChild(QLabel, "riserRealBanner").text() == "REAL ROBOT — MOTION ENABLED"
    assert tab.findChild(QPushButton, "riserLaunchButton").isHidden()
    assert tab.findChild(QPushButton, "riserAttachButton").isHidden()
    polled = []
    monkeypatch.setattr(connection, "poll", lambda: polled.append(True) or False)
    tab._connection_panel.refresh()
    assert polled == [True]
    tab.on_run_state_changed("ARMED")
    assert connection.run_locked
    window.close()
