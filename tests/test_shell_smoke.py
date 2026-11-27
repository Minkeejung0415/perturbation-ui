"""End-to-end shell smoke tests for the ExpMaster walking skeleton.

These tests define the observable contract of Plan 01-01: a runnable window
with a persistent status strip above a tab area, whose experiment-state field
is sourced from BackendInterface (not a literal), with the Setup tab active
and a disabled ABORT control present from day one.
"""

from __future__ import annotations

from PySide6.QtWidgets import QLabel, QPushButton

from perturbation_ui.backend.mock_backend import MockBackend
from perturbation_ui.main_window import MainWindow


def test_window_title_and_default_size(qtbot):
    window = MainWindow(MockBackend())
    qtbot.addWidget(window)

    assert window.windowTitle() == "ExpMaster"
    assert window.width() == 1280
    assert window.height() == 800


def test_window_is_resizable(qtbot):
    window = MainWindow(MockBackend())
    qtbot.addWidget(window)

    assert window.maximumSize() != window.minimumSize()


def test_parameters_tab_is_initial_tab(qtbot):
    window = MainWindow(MockBackend())
    qtbot.addWidget(window)

    assert window.tabs.count() >= 1
    assert window.tabs.tabText(window.tabs.currentIndex()) == "Parameters"


def test_status_banner_is_above_tabs(qtbot):
    window = MainWindow(MockBackend())
    qtbot.addWidget(window)

    central = window.centralWidget()
    layout = central.layout()
    assert layout.itemAt(0).widget() is window.status_banner
    assert window.tabs.isAncestorOf(window.status_banner) is False


def test_experiment_state_comes_from_backend(qtbot, stub_backend):
    mock_window = MainWindow(MockBackend())
    qtbot.addWidget(mock_window)
    mock_label = mock_window.findChild(QLabel, "experimentValue")
    assert mock_label.text() == "IDLE"

    stub_window = MainWindow(stub_backend)
    qtbot.addWidget(stub_window)
    stub_label = stub_window.findChild(QLabel, "experimentValue")
    assert stub_label.text() == "RUNNING"


def test_abort_button_present_and_disabled(qtbot):
    window = MainWindow(MockBackend())
    qtbot.addWidget(window)

    abort_button = window.findChild(QPushButton, "abortButton")
    assert abort_button is not None
    assert abort_button.text() == "ABORT"
    assert abort_button.isEnabled() is False
    assert abort_button.toolTip() != ""
    assert "inactive" in abort_button.toolTip()


def test_main_entrypoint_is_callable():
    from perturbation_ui.main import main

    assert callable(main)
