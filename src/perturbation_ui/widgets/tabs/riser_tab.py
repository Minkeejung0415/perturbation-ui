"""Researcher workflow presentation over the Qt-free RobotSession contract."""
from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QGridLayout, QLabel, QPushButton,
    QCheckBox, QComboBox, QLineEdit, QPlainTextEdit, QFrame, QScrollArea, QFileDialog, QMessageBox,
    QAbstractItemView, QTableWidget, QTableWidgetItem)
from perturbation_ui.backend.robot_session import RobotSession, ACTION_ABORT_MOTION, PendulumState
from perturbation_ui.backend.robot_connection import BackendChoice, MotionState
from perturbation_ui.widgets.tabs.riser_connection_panel import RiserConnectionPanel

# Display names match riser-control a6e1541 pendulum states and logs.
PENDULUM_DISPLAY = {PendulumState.VERTICAL: "HOLDING", PendulumState.RETURN_TO_VERTICAL: "RETURN_TO_HOME"}

ACTION_BUTTONS = (
    ("launch", "riserLaunchButton"), ("attach", "riserAttachButton"),
    ("tare_empty", "riserTareEmptyButton"), ("spawn_participant", "riserSpawnButton"),
    ("weigh", "riserWeighButton"), ("engage", "riserEngageButton"),
    ("open_live_plot", "riserOpenPlotButton"), ("abort_motion", "riserAbortMotionButton"),
    ("return_home", "riserReturnHomeButton"), ("stop", "riserStopButton"),
    ("calibrate", "riserCalibrateButton"), ("confirm_motion_enable", "riserConfirmMotionButton"),
    ("apply_pendulum_parameters", "riserApplyPendulumButton"),
)
BUTTON_TEXT = ("Launch RISER", "Attach to running RISER", "Tare empty platform", "Spawn participant",
    "Weigh subject", "Engage pendulum", "Open live plot", "Abort RISER motion", "Return to home", "Stop RISER",
    "Calibrate", "Confirm real-robot motion", "Apply pendulum parameters")


def _label(text, name):
    label = QLabel(text)
    label.setObjectName(name)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label


def confirm_return_home(parent):
    return QMessageBox.question(parent, "Return to home",
        "Return to home re-runs RISER calibration (about 12+ simulated seconds of robot motion). The participant stays on the platform. Continue?",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes


def _confirm(parent, title, text):
    return QMessageBox.question(parent, title, text,
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes


def confirm_real_calibration(parent):
    return _confirm(parent, "Calibrate REAL robot",
        "Calibration drives every enabled axis to its limit switches. Confirm the participant is off "
        "the platform, the workspace is clear and the emergency stop is within reach.")


def confirm_motion_enable_dialog(parent):
    return _confirm(parent, "Confirm real-robot motion",
        "Allow this UI to command motion on the REAL robot for this session. "
        "Motion is allowed only for this session after the confirmed restart with motion enabled.")


def confirm_real_weigh(parent):
    return _confirm(parent, "Weigh subject", "The participant must stand still on both force plates. Continue?")


def choose_directory(parent, start):
    return QFileDialog.getExistingDirectory(parent, "Choose recording folder", start or "") or None


class RiserTab(QWidget):
    def __init__(self, session: RobotSession, get_library_metadata, connection=None):
        super().__init__()
        self._session, self._metadata = session, get_library_metadata
        self._issues = ()
        self._locked = False
        self._last_errors = None
        outer = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll)
        content = QWidget()
        scroll.setWidget(content)
        layout = QVBoxLayout(content)
        self._connection = connection
        self._connection_panel = None
        if connection is not None:
            self._connection_panel = RiserConnectionPanel(connection)
            layout.addWidget(self._connection_panel)
        self._header = _label("", "riserHeader")
        self._simulation_note = _label("Simulation only (Gazebo).", "riserSimulationNote")
        self._real_banner = _label("", "riserRealBanner")
        self._real_banner.setStyleSheet("QLabel#riserRealBanner { color: #b83333; font-weight: bold; }")
        for label in (self._header, self._simulation_note, self._real_banner):
            layout.addWidget(label)
        self._step = _label("", "riserStepLabel")
        layout.addWidget(self._step)
        self._state_labels = {
            "pendulum": _label("", "riserPendulumState"),
            "calibration": _label("", "riserCalibrationStatus"),
            "wrench": _label("", "riserWrenchStatus"),
            "telemetry": _label("", "riserTelemetryAge"),
            "gates": _label("", "riserGateReasons"),
        }
        for label in self._state_labels.values():
            layout.addWidget(label)
        self._drives = QTableWidget(0, 6)
        self._drives.setObjectName("riserHardwareTable")
        self._drives.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._drives.setHorizontalHeaderLabels(("Drive", "Ready", "Feedback valid", "Host fault", "Drive fault", "Position"))
        self._last_drives = None
        layout.addWidget(self._drives)
        self._headless = QCheckBox("Headless Gazebo")
        self._headless.setObjectName("riserHeadlessCheck")
        layout.addWidget(self._headless)
        grid = QGridLayout()
        self._buttons = {}
        for i, ((action, name), text) in enumerate(zip(ACTION_BUTTONS, BUTTON_TEXT)):
            button = QPushButton(text)
            button.setObjectName(name)
            button.clicked.connect(lambda checked=False, action=action: self._action(action))
            grid.addWidget(button, i // 2, i % 2)
            self._buttons[action] = button
        layout.addLayout(grid)
        self._mass = _label("", "riserMassLabel")
        layout.addWidget(self._mass)
        layout.addWidget(_label("AP-torque channel (sent to RISER ankle_wrench torque.x)", "riserMappingLabel"))
        self._combo = QComboBox()
        self._combo.setObjectName("riserApVariableCombo")
        self._combo.currentIndexChanged.connect(self._mapping)
        layout.addWidget(self._combo)
        self._roles = _label("", "riserChannelRoles")
        layout.addWidget(self._roles)
        layout.addWidget(_label("Only one channel exists: other variables are previewed but not sent.", "riserChannelHint"))
        self._bag_button = QPushButton("Choose recording folder...")
        self._bag_button.setObjectName("riserBagRootButton")
        self._bag_button.clicked.connect(self._choose_bag)
        layout.addWidget(self._bag_button)
        self._bag = QLineEdit()
        self._bag.setObjectName("riserBagRootEdit")
        self._bag.setReadOnly(True)
        layout.addWidget(self._bag)
        self._warning = _label("Recording to a Windows drive is slow; prefer a WSL folder such as ~/expmaster-bags", "riserBagRootWarning")
        layout.addWidget(self._warning)
        self._last_bag = _label("", "riserLastBagLabel")
        self._plot = _label("", "riserPlotStatus")
        self._controllers = _label("", "riserControllers")
        for label in (self._last_bag, self._plot, self._controllers):
            layout.addWidget(label)
        self._errors = QFrame()
        self._errors.setObjectName("riserErrorPanel")
        self._error_layout = QVBoxLayout(self._errors)
        self._clear = QPushButton("Clear errors")
        self._clear.setObjectName("riserClearErrorsButton")
        self._clear.clicked.connect(self._clear_errors)
        layout.addWidget(self._errors)
        layout.addWidget(self._clear)
        self._logs = QPlainTextEdit()
        self._logs.setObjectName("riserLogTail")
        self._logs.setReadOnly(True)
        self._logs.setMaximumBlockCount(2000)
        layout.addWidget(self._logs)
        self._timer = QTimer(self)
        self._timer.setInterval(200)
        self._timer.timeout.connect(self.refresh)
        self.on_library_changed("")
        self._timer.start()

    def _action(self, action):
        if action == "return_home" and not confirm_return_home(self):
            return
        real = self._session.snapshot().backend_kind == "real"
        if action == "calibrate":
            if not real or confirm_real_calibration(self):
                self._session.calibrate(confirmed=real)
            self.refresh()
            return
        if action == "confirm_motion_enable" and (not real or not confirm_motion_enable_dialog(self)):
            return
        if action == "weigh" and real and not confirm_real_weigh(self):
            return
        if action == "launch":
            self._session.launch(headless=self._headless.isChecked())
        else:
            getattr(self._session, action)()
        self.refresh()

    def _mapping(self, index):
        if not self._locked:
            self._issues = self._session.set_ap_variable(self._combo.currentData())
            self.refresh()

    def _choose_bag(self):
        if self._locked:
            return
        path = choose_directory(self, self._session.snapshot().bag_root)
        if path:
            self._issues = self._session.set_bag_root(path)
            self.refresh()

    def _clear_errors(self):
        self._issues = ()
        self._session.clear_errors()
        self.refresh()

    def refresh(self):
        snapshot = self._session.snapshot()
        connection = self._connection.snapshot() if self._connection is not None else None
        selected_real = connection is not None and connection.fields.backend == BackendChoice.REAL
        real = snapshot.backend_kind == "real" or selected_real
        gazebo = snapshot.backend_kind == "gazebo" and not real
        self._header.setText("RISER (" + {"gazebo": "Gazebo simulation", "mock_bench": "mock G5 bench",
                                        "real": "REAL ROBOT"}.get("real" if real else snapshot.backend_kind,
                                                                   snapshot.backend_kind) + ")")
        self._simulation_note.setVisible(gazebo)
        inhibited = {True: "inhibited", False: "enabled", None: "unknown"}[snapshot.commissioning_inhibited]
        self._real_banner.setText(f"REAL ROBOT | Commissioning: {inhibited} | ROS domain: {snapshot.ros_domain_id or 'default'}")
        if real and connection is not None:
            motion = connection.motion
            if motion == MotionState.ENABLED:
                self._real_banner.setText("REAL ROBOT — MOTION ENABLED")
            elif motion == MotionState.INHIBITED:
                self._real_banner.setText("REAL ROBOT — motion inhibited")
        self._real_banner.setVisible(real)
        self._headless.setVisible(gazebo)
        if self._connection_panel is not None:
            self._connection_panel.set_ready(snapshot.attached and not snapshot.busy)
        for action, button in self._buttons.items():
            if action in {"launch", "attach"} and self._connection_panel is not None:
                button.setVisible(not real)
            elif action in {"calibrate", "apply_pendulum_parameters", "confirm_motion_enable"}:
                button.setVisible(action in snapshot.allowed or real)
            elif action in {"engage", "return_home"}:
                button.setVisible(gazebo and (snapshot.pendulum_mode is None or action in snapshot.allowed))
            button.setEnabled(
                action in snapshot.allowed and (not snapshot.busy or action == ACTION_ABORT_MOTION)
                and (not self._locked or action not in {"calibrate", "apply_pendulum_parameters"})
            )
        self._render_robot_state(snapshot)
        self._step.setText(snapshot.step.value + (": " + snapshot.busy_text if snapshot.busy_text else ""))
        sources = {"measured": "measured", "carried": "carried from first weighing", "override": "Parameters override"}
        self._mass.setText("Subject mass: not measured" if snapshot.subject_mass_kg is None else
            f"Subject mass: {snapshot.subject_mass_kg:.1f} kg ({sources.get(snapshot.mass_source, snapshot.mass_source)})")
        self._bag.setText(snapshot.bag_root or "")
        self._warning.setVisible(bool(snapshot.bag_root and snapshot.bag_root.startswith("/mnt/")))
        self._last_bag.setText("Last recording: " + (snapshot.last_bag_dir or "none"))
        self._plot.setText(snapshot.plot_status)
        self._controllers.setText("\n".join(f"{name}: {state}" for name, state in snapshot.controllers))
        logs = "\n".join(self._connection_panel.log_lines()
                         if real and self._connection_panel is not None else snapshot.log_tail)
        if self._logs.toPlainText() != logs:
            self._logs.setPlainText(logs)
        roles = self._session.channel_roles(self._metadata())
        self._roles.setText("\n".join(f"{name}: {role}" for name, role in roles) or "No library loaded")
        errors = snapshot.errors + tuple(self._issues)
        if errors != self._last_errors:
            while self._error_layout.count():
                self._error_layout.takeAt(0).widget().deleteLater()
            for i, error in enumerate(errors):
                self._error_layout.addWidget(_label(error, f"riserError{i}"))
            self._last_errors = errors
        self._errors.setVisible(bool(errors))
        self._clear.setVisible(bool(errors))

    def _render_robot_state(self, snapshot):
        status = {True: "valid", False: "invalid", None: "unknown"}
        self._state_labels["pendulum"].setText("Pendulum: " + PENDULUM_DISPLAY.get(snapshot.pendulum_state, snapshot.pendulum_state.value))
        self._state_labels["calibration"].setText(f"Calibration: {status[snapshot.calibrated]}")
        self._state_labels["wrench"].setText(f"Force plates: {status[snapshot.wrench_valid]}")
        age = snapshot.telemetry_age_s
        self._state_labels["telemetry"].setText("Telemetry age: unknown" if age is None else f"Telemetry age: {age:.2f} s")
        self._state_labels["gates"].setText("\n".join(snapshot.gate_reasons))
        if snapshot.drives == self._last_drives:
            return
        self._last_drives = snapshot.drives
        self._drives.setRowCount(len(snapshot.drives))
        for row, drive in enumerate(snapshot.drives):
            values = (drive.name, drive.ready, drive.feedback_valid,
                      drive.host_fault_text or drive.host_fault, drive.fault_code, drive.position)
            for col, value in enumerate(values):
                self._drives.setItem(row, col, QTableWidgetItem("Unknown" if value is None else str(value)))

    def on_library_changed(self, status):
        metadata = self._metadata()
        selected = self._session.snapshot().ap_variable
        self._combo.blockSignals(True)
        self._combo.clear()
        self._combo.addItem("(none)", None)
        for variable in metadata.variables if metadata is not None else ():
            self._combo.addItem(variable.name, variable.name)
        self._combo.setCurrentIndex(max(0, self._combo.findData(selected)))
        self._combo.blockSignals(False)
        self.refresh()

    def on_run_state_changed(self, state_text):
        self._locked = state_text in ("ARMED", "RUNNING")
        if self._connection_panel is not None:
            self._connection_panel.on_run_state_changed(state_text)
        self._combo.setEnabled(not self._locked)
        self._bag_button.setEnabled(not self._locked)
        self.refresh()

    def shutdown(self):
        self._timer.stop()
        if self._connection_panel is not None:
            self._connection_panel.shutdown()
        self._session.shutdown()
