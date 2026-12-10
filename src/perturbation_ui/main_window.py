"""The ExpMaster main window: persistent status strip above a tabbed workspace.

D-01: the status banner is a sibling of the tab widget in the central layout,
never a child of it, so navigation can never hide the ABORT control.
"""

from __future__ import annotations

import time

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QComboBox, QFrame, QLabel, QMainWindow, QTabWidget, QVBoxLayout, QWidget

from perturbation_ui.backend.interface import BackendInterface
from perturbation_ui.backend.robot_connection import ACTION_STOP_ROBOT, BringupState, RobotConnection
from perturbation_ui.backend.robot_session import RobotSession, SessionStep
from perturbation_ui.backend.generator.draft import new_draft
from perturbation_ui.backend.generator.writer import open_for_extend
from perturbation_ui.widgets.run_controller import RunController
from perturbation_ui.widgets import riser_connection_dialogs
from perturbation_ui.widgets.status_banner import StatusBanner
from perturbation_ui.widgets.tabs.generator_tab import (
    LOAD_OUTCOME_FAILED,
    LOAD_OUTCOME_LOADED,
    GeneratorTab,
)
from perturbation_ui.widgets.tabs.live_monitor_tab import LiveMonitorTab
from perturbation_ui.widgets.tabs.parameters_tab import DIRTY_TAB_LABEL, TAB_LABEL, ParametersTab
from perturbation_ui.widgets.tabs.models_tab import ModelsTab
from perturbation_ui.widgets.tabs.results_tab import ResultsTab
from perturbation_ui.widgets.tabs.safety_tab import SafetyTab
from perturbation_ui.widgets.tabs.synchronization_tab import SynchronizationTab
from perturbation_ui.widgets.tabs.schedule_tab import ScheduleTab
from perturbation_ui.widgets.tabs.riser_tab import RiserTab
from perturbation_ui.widgets.tabs.setup_tab import STATUS_VALID, STATUS_NOT_LOADED, SetupTab

# Module-level ordered tab registry. Parameters is first and active by default
# (quick task 261127-f3r placement decision; supersedes D-07 Setup-first).
TAB_SPECS: list[tuple[type[QWidget], str]] = [
    (ParametersTab, "Parameters"),
    (GeneratorTab, "Generator"),
    (SynchronizationTab, "Synchronization"),
    (ModelsTab, "Models"),
    (ScheduleTab, "Schedule"),
    (LiveMonitorTab, "Live Monitor"),
    (SafetyTab, "Safety"),
    (ResultsTab, "Results"),
]


class MainWindow(QMainWindow):
    """QMainWindow whose central widget holds [StatusBanner, QTabWidget]."""

    def __init__(self, backend: BackendInterface, robot_session: RobotSession | None = None,
                 robot_connection: RobotConnection | None = None) -> None:
        super().__init__()

        self.backend = backend
        self._robot_session = robot_session
        self._robot_connection = robot_connection
        self._close_clock = time.monotonic
        self._close_deadline = None
        self._close_after_stop = False
        self._close_timer = QTimer(self, interval=200)
        self._close_timer.timeout.connect(self._poll_robot_close)

        self.setWindowTitle("ExpMaster")
        self.resize(1280, 800)
        self.setMinimumSize(1024, 640)

        central = QWidget()
        central.setObjectName("centralWidget")
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.status_banner = StatusBanner(backend)
        layout.addWidget(self.status_banner)

        banner_separator = QFrame()
        banner_separator.setObjectName("bannerSeparator")
        banner_separator.setFrameShape(QFrame.Shape.HLine)
        layout.addWidget(banner_separator)

        self.tabs = QTabWidget()
        self.tabs.setObjectName("mainTabs")
        self.tabs.setDocumentMode(True)
        layout.addWidget(self.tabs, 1)

        self._mode = QComboBox()
        self._mode.setObjectName("experimentMode")
        self._mode.addItems(("Simulation", "Real"))
        self._mode_note = QLabel()
        self._mode_note.setWordWrap(True)
        self._parameters_sidebar = QWidget()
        sidebar = QVBoxLayout(self._parameters_sidebar)
        mode_label = QLabel("&Mode")
        mode_label.setBuddy(self._mode)
        sidebar.addWidget(mode_label)
        sidebar.addWidget(self._mode)
        sidebar.addWidget(self._mode_note)
        self._build_tabs()
        self._riser_tab = None
        if robot_session is not None:
            self._riser_tab = RiserTab(robot_session, backend.get_library_metadata, robot_connection)
            self.tabs.insertTab(self.tabs.indexOf(self._schedule_tab) + 1, self._riser_tab, "RISER")
        self.tabs.setCurrentIndex(0)

        self.setCentralWidget(central)

        self.run_controller = RunController(self.backend, parent=self)
        self.run_controller.state_changed.connect(self._on_run_state_changed)
        self.run_controller.ticked.connect(self._on_run_ticked)
        self._mode.currentIndexChanged.connect(self._refresh_mode)
        self._on_run_state_changed()

    def _on_run_state_changed(self) -> None:
        controls = self.backend.get_run_controls()
        self._setup_tab.set_library_locked(not controls.can_change_library)
        self._generator_tab.set_library_locked(not controls.can_change_library)
        self._synchronization_tab.refresh()
        self.status_banner.refresh_from_backend()
        self._schedule_tab.refresh_run_state()
        state = self.backend.get_experiment_state()
        state_text = str(getattr(state, "value", state))
        self._live_monitor_tab.set_capture_allowed(state_text not in ("ARMED", "RUNNING"))
        self._parameters_tab.on_run_state_changed(state_text)
        if self._riser_tab is not None:
            self._riser_tab.on_run_state_changed(state_text)
        self._mode.setEnabled(state_text not in ("ARMED", "RUNNING"))
        self._refresh_mode()

    def _refresh_mode(self) -> None:
        real = self._mode.currentText() == "Real"
        if real and self._robot_session is not None:
            if self._robot_session.snapshot().step != SessionStep.DISCONNECTED:
                self._mode.blockSignals(True)
                self._mode.setCurrentIndex(0)
                self._mode.blockSignals(False)
                self._mode_note.setText("Stop RISER before switching to Real mode.")
                return
        self._mode_note.setText(
            "Connect a hardware backend with homing support to run in Real mode." if real else ""
        )
        self._schedule_tab.run_strip.set_arm_block(
            "Physical RISER homing is unavailable." if real else ""
        )
        if self._riser_tab is not None:
            self.tabs.setTabVisible(self.tabs.indexOf(self._riser_tab), not real)


    def _on_parameters_dirty_changed(self, dirty: bool) -> None:
        index = self.tabs.indexOf(self._parameters_tab)
        self.tabs.setTabText(index, DIRTY_TAB_LABEL if dirty else TAB_LABEL)

    def _library_change_allowed(self) -> bool:
        return self.backend.get_run_controls().can_change_library

    def _on_run_ticked(self) -> None:
        self.status_banner.refresh_from_backend()
        self._schedule_tab.refresh_run_progress()

    def _build_tabs(self) -> None:
        built: dict[type[QWidget], QWidget] = {}
        for tab_class, label in TAB_SPECS:
            if tab_class in (ParametersTab, ScheduleTab, SynchronizationTab):
                widget = tab_class(self.backend)
            else:
                widget = tab_class()
            built[tab_class] = widget
            self.tabs.addTab(widget, label)
        self._setup_tab = SetupTab(self.backend, parent=self)
        self._setup_tab.library_changed.connect(built[ScheduleTab].on_library_changed)
        self._parameters_tab = built[ParametersTab]
        self._parameters_tab.dirty_changed.connect(self._on_parameters_dirty_changed)
        self._generator_tab = built[GeneratorTab]
        session_group = self._setup_tab.findChild(QWidget, "sessionGroup")
        self._parameters_sidebar.layout().addWidget(session_group)
        self._parameters_sidebar.layout().addStretch()
        self._parameters_tab.set_sidebar(self._parameters_sidebar)
        self._generator_tab.widget().layout().insertWidget(0, self._setup_tab.takeWidget())
        self._setup_tab.hide()
        self._synchronization_tab = built[SynchronizationTab]
        self._schedule_tab = built[ScheduleTab]
        self._live_monitor_tab = built[LiveMonitorTab]
        self._live_monitor_tab.capture_changed.connect(self._on_capture_changed)
        self._setup_tab.library_changed.connect(self._on_setup_library_changed)
        self._generator_tab.working_library_changed.connect(self._on_working_library_changed)
        built[GeneratorTab].library_saved.connect(self._on_generated_library_saved)

    def _on_setup_library_changed(self, status: str) -> None:
        self._synchronization_tab.refresh()
        if self._riser_tab is not None:
            self._riser_tab.on_library_changed(status)
        if status == STATUS_VALID:
            draft, issues = open_for_extend(self._setup_tab._path_edit.text())
            if draft is not None:
                self._generator_tab.adopt_library(draft)
        else:
            self._generator_tab.adopt_library(new_draft())

    def _on_working_library_changed(self, draft, dirty: bool) -> None:
        if not self._library_change_allowed():
            return
        if not draft.variables:
            self.backend.clear_library()
            self._setup_tab.show_empty_library()
            self._schedule_tab.on_library_changed(STATUS_NOT_LOADED)
            if self._riser_tab is not None:
                self._riser_tab.on_library_changed(STATUS_NOT_LOADED)
            return
        result = self.backend.set_working_library(draft)
        self._synchronization_tab.refresh()
        self._setup_tab.show_working_library(result.metadata, draft.source_path, dirty)
        if self._riser_tab is not None:
            self._riser_tab.on_library_changed(STATUS_VALID)
        if dirty:
            self._schedule_tab.on_working_library_changed()
        else:
            self._schedule_tab.on_library_changed(STATUS_VALID)

    def _on_generated_library_saved(self, path: str) -> None:
        """Load a Generator-saved library through Setup and report the outcome back.

        Saving persists the already shared library; no second replacement
        confirmation is needed.
        """
        if not self._library_change_allowed():
            return
        self._setup_tab.load_path(path)
        if self._setup_tab.status == STATUS_VALID:
            outcome = LOAD_OUTCOME_LOADED
        else:
            outcome = LOAD_OUTCOME_FAILED
        self._generator_tab.show_load_outcome(path, outcome)
        if outcome == LOAD_OUTCOME_LOADED:
            self._generator_tab.mark_saved(path)

    def _on_capture_changed(self, active: bool) -> None:
        # A diagnostic FPGA session must not overlap an experiment started in this UI.
        self._schedule_tab.setEnabled(not active)

    def closeEvent(self, event) -> None:
        connection = self._robot_connection
        if connection is not None:
            if self._close_deadline is not None:
                event.ignore()
                return
            if not self._close_after_stop and connection.robot_running():
                snapshot = connection.snapshot()
                can_stop = ACTION_STOP_ROBOT in snapshot.allowed
                choice = riser_connection_dialogs.ask_close_while_running(
                    self, snapshot.fields.host, can_stop,
                )
                if choice != "leave":
                    event.ignore()
                    if choice == "stop" and can_stop:
                        if connection.stop_robot(True):
                            self._close_deadline = self._close_clock() + 60
                            self.statusBar().showMessage("Stopping the robot…")
                            self.setEnabled(False)
                            self._close_timer.start()
                        else:
                            self.statusBar().showMessage("Stop not confirmed. Check the robot before restarting.")
                    return
            connection.save_settings()
            connection.shutdown(stop_robot=False)
        self._live_monitor_tab.shutdown()
        if self._riser_tab is not None:
            self._riser_tab.shutdown()
        super().closeEvent(event)

    def _poll_robot_close(self) -> None:
        bringup = self._robot_connection.snapshot().bringup
        stopped = bringup == BringupState.STOPPED
        if not stopped and bringup != BringupState.STUCK and self._close_clock() < self._close_deadline:
            return
        self._close_timer.stop()
        self._close_deadline = None
        self.setEnabled(True)
        if stopped:
            self._close_after_stop = True
            self.close()
        else:
            self.statusBar().showMessage("Stop not confirmed. Check the robot before restarting.")
