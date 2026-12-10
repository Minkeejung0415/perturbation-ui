"""RISER Connection card: backend pick, SSH connect, bringup start/stop, motion enable.

Binds only to the Qt-free RobotConnection contract. Widgets never decide legality:
enablement comes from snapshot.allowed, with a widget-level run lock on top (D-01).
"""
from __future__ import annotations

import dataclasses

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QSpinBox, QToolButton, QVBoxLayout, QWidget)

from perturbation_ui.backend.robot_connection import (ACTION_CONNECT, ACTION_DISCONNECT,
    ACTION_EDIT_SETTINGS, ACTION_ENABLE_MOTION, ACTION_INHIBIT_MOTION, ACTION_SETUP_KEY,
    ACTION_START_ROBOT, ACTION_STOP_ROBOT, BackendChoice, BringupState, ConnectionFields,
    ConnectionStep, HostKeyPrompt, MotionState, PasswordPrompt, RobotConnection)
from perturbation_ui.widgets import riser_connection_dialogs as dialogs
from perturbation_ui.widgets.riser_connection_format import (button_tooltip, connect_label,
    format_conn_status, pill_states)

INTRO_REAL = "Choose a backend, connect to the robot computer, and start the robot from here. No terminal needed."
INTRO_SIM = "Simulation runs on this computer."
REMEMBERED = "These settings are remembered. Your password is never saved."
NO_LOG = "No robot output yet."
RUN_LOCK_TIP = "Not available while a trial is armed or running."
FIELDS_LOCKED_TIP = "Stop the robot to change this setting."
ENV_TIP = "Set by environment variable {name}"
LOCKING_STATES = ("ARMED", "RUNNING")

BACKEND_ENTRIES = (("Gazebo simulation", BackendChoice.GAZEBO), ("Mock G5 bench", BackendChoice.MOCK_BENCH),
                   ("Real robot (riserms)", BackendChoice.REAL))
AXES = (("bottom", "Bottom", "riserAxisBottomCheck"), ("hip", "Hip", "riserAxisHipCheck"),
        ("torso", "Torso", "riserAxisTorsoCheck"))

# Module indirection so tests and recorded runs can replace the blocking confirmations.
confirm_stop_robot = dialogs.confirm_stop_robot
confirm_inhibit_motion = dialogs.confirm_inhibit_motion
build_enable_motion_dialog = dialogs.build_enable_motion_dialog

PANEL_STYLE = """
QFrame#riserConnectionCard { background: #ffffff; border: 1px solid #c8c8c8; border-radius: 3px; }
QLabel#riserConnTitle { font-size: 14px; font-weight: 600; color: #1a1a1a; }
QLabel#riserConnIntro, QLabel#riserConnRemembered { color: #5c5c5c; }
QFrame#riserConnectionCard QPushButton { min-height: 32px; padding: 4px 12px; font-size: 12px; font-weight: 600; }
QPushButton#riserConnectButton, QPushButton#riserDisconnectButton { min-width: 120px; }
QPushButton#riserStartRobotButton, QPushButton#riserStopRobotButton { min-width: 140px; }
QPushButton#riserMotionToggleButton { min-width: 160px; }
QPushButton#riserConnectButton[primary="true"], QPushButton#riserStartRobotButton[primary="true"] { background: #2f6fed; color: #ffffff; border: 1px solid #2f6fed; }
QFrame#riserConnectionCard QPushButton:disabled { background: #e8e8e8; color: #8a8a8a; border: 1px solid #c8c8c8; }
QLineEdit#riserHostEdit, QLineEdit#riserUserEdit, QLineEdit#riserWorkspaceEdit, QLineEdit#riserRemoteCsvEdit { min-height: 32px; padding: 4px 8px; border: 1px solid #c8c8c8; border-radius: 3px; background: #ffffff; }
QLabel#riserConnState, QLabel#riserBringupState, QLabel#riserMotionState { min-height: 24px; padding: 4px 8px; border-radius: 3px; font-size: 12px; font-weight: 600; }
QLabel#riserConnState[tone="neutral"], QLabel#riserBringupState[tone="neutral"], QLabel#riserMotionState[tone="neutral"] { background: #e8e8e8; color: #333333; }
QLabel#riserConnState[tone="wait"], QLabel#riserBringupState[tone="wait"], QLabel#riserMotionState[tone="wait"] { background: #fbeccb; color: #5c3d00; }
QLabel#riserConnState[tone="ok"], QLabel#riserBringupState[tone="ok"] { background: #d8f0d8; color: #0d5c0d; }
QLabel#riserConnState[tone="alert"], QLabel#riserBringupState[tone="alert"] { background: #f5d6d6; color: #8b1a1a; }
QLabel#riserMotionState[tone="enabled"] { background: #1a1a1a; color: #ffffff; border: 1px solid #b23a3a; }
QFrame#riserConnStatus { padding: 8px 16px; }
QFrame#riserConnStatus[tone="neutral"] { background: transparent; border: 0; }
QFrame#riserConnStatus[tone="ok"] { background: #d8f0d8; border: 0; border-radius: 3px; }
QFrame#riserConnStatus[tone="alert"] { background: #f5d6d6; border: 1px solid #b23a3a; border-radius: 3px; }
QLabel#riserConnStatusHeading { font-size: 14px; font-weight: 600; color: #1a1a1a; }
QFrame#riserConnStatus[tone="ok"] QLabel { color: #0d5c0d; }
QFrame#riserConnStatus[tone="alert"] QLabel { color: #8b1a1a; }
"""


def _label(text: str, name: str, bold: bool = False) -> QLabel:
    label = QLabel(text)
    label.setObjectName(name)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    if bold:
        label.setStyleSheet("font-weight: 600;")
    return label


def _caption(text: str) -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setStyleSheet("font-size: 12px; font-weight: 600;")
    return label


def _repolish(widget: QWidget, **props: str) -> None:
    changed = False
    for key, value in props.items():
        if widget.property(key) != value:
            widget.setProperty(key, value)
            changed = True
    if changed:
        widget.style().unpolish(widget)
        widget.style().polish(widget)


class RiserConnectionPanel(QFrame):
    def __init__(self, connection: RobotConnection, parent: QWidget | None = None):
        super().__init__(parent)
        self._connection = connection
        self._run_locked = False
        self._ready = False
        self._syncing = False
        self._last_fields: ConnectionFields | None = None
        self._field_issues: tuple[str, ...] = ()
        self._last_status_key = None
        self._prompt = None
        self._dialog: QDialog | None = None
        self._dialog_token = 0
        self._log_lines: tuple[str, ...] = ()
        self.setObjectName("riserConnectionCard")
        self.setStyleSheet(PANEL_STYLE)
        self._build()
        self._timer = QTimer(self)
        self._timer.setInterval(200)
        self._timer.timeout.connect(self.refresh)
        self._timer.start()
        self.refresh()

    # ------------------------------------------------------------------ build
    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(8)
        layout.addWidget(_label("Robot connection", "riserConnTitle"))
        self._intro = _label(INTRO_REAL, "riserConnIntro")
        layout.addWidget(self._intro)

        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        self._backend = QComboBox()
        self._backend.setObjectName("riserBackendCombo")
        for text, choice in BACKEND_ENTRIES:
            self._backend.addItem(text, choice)
        self._backend.currentIndexChanged.connect(self._on_backend)
        self._host = self._edit("riserHostEdit", "Host", "riserms or IP address")
        self._user = self._edit("riserUserEdit", "User", "")
        self._domain = QSpinBox()
        self._domain.setObjectName("riserDomainSpin")
        self._domain.setRange(0, 232)
        self._domain.setAccessibleName("ROS domain ID")
        self._domain.valueChanged.connect(self._push_fields)
        self._axes = {}
        axes_row = QHBoxLayout()
        for key, text, name in AXES:
            check = QCheckBox(text)
            check.setObjectName(name)
            check.toggled.connect(self._push_fields)
            axes_row.addWidget(check)
            self._axes[key] = check
        axes_box = QWidget()
        axes_box.setLayout(axes_row)
        axes_row.setContentsMargins(0, 0, 0, 0)
        self._mode = QComboBox()
        self._mode.setObjectName("riserPendulumModeCombo")
        self._mode.addItem("Footplate", "footplate")
        self._mode.currentIndexChanged.connect(self._push_fields)
        self._plates = QCheckBox("Force plates connected")
        self._plates.setObjectName("riserForcePlatesCheck")
        self._plates.toggled.connect(self._push_fields)
        self._csv = self._edit("riserRemoteCsvEdit", "Robot CSV folder", "/home/smplab/…")

        self._remote_widgets: list[QWidget] = []
        rows = ((_caption("Backend"), self._backend, None),
                (_caption("Host"), self._host, "remote"), (_caption("User"), self._user, "remote"),
                (_caption("ROS domain ID"), self._domain, "remote"),
                (_caption("Axes"), axes_box, "remote"), (_caption("Pendulum mode"), self._mode, "remote"),
                (_caption("Robot CSV folder"), self._csv, "remote"))
        row = 0
        for cap, field, kind in rows:
            grid.addWidget(cap, row, 0)
            grid.addWidget(field, row, 1)
            if kind:
                self._remote_widgets += [cap, field]
            row += 1
        grid.addWidget(self._plates, row, 1)
        self._remote_widgets.append(self._plates)
        grid.setColumnStretch(1, 1)
        layout.addLayout(grid)

        self._advanced_toggle = QToolButton()
        self._advanced_toggle.setObjectName("riserAdvancedToggle")
        self._advanced_toggle.setText("Advanced")
        self._advanced_toggle.setCheckable(True)
        self._advanced_toggle.setArrowType(Qt.ArrowType.RightArrow)
        self._advanced_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self._advanced_toggle.toggled.connect(self._toggle_advanced)
        layout.addWidget(self._advanced_toggle)
        self._advanced = QWidget()
        adv = QGridLayout(self._advanced)
        adv.setContentsMargins(0, 0, 0, 0)
        self._workspace = self._edit("riserWorkspaceEdit", "Workspace", "")
        self._port = QSpinBox()
        self._port.setObjectName("riserPortSpin")
        self._port.setRange(1, 65535)
        self._port.setValue(22)
        self._port.setAccessibleName("SSH port")
        self._port.valueChanged.connect(self._push_fields)
        adv.addWidget(_caption("Workspace"), 0, 0)
        adv.addWidget(self._workspace, 0, 1)
        adv.addWidget(_caption("Port"), 1, 0)
        adv.addWidget(self._port, 1, 1)
        adv.setColumnStretch(1, 1)
        self._advanced.setVisible(False)
        layout.addWidget(self._advanced)
        self._remember = _label(REMEMBERED, "riserConnRemembered")
        layout.addWidget(self._remember)

        pills = QHBoxLayout()
        self._pills = []
        for name, accessible in (("riserConnState", "Connection state"), ("riserBringupState", "Robot state"),
                                 ("riserMotionState", "Motion state")):
            pill = _label("", name)
            pill.setWordWrap(False)
            pill.setAccessibleName(accessible)
            pills.addWidget(pill)
            self._pills.append(pill)
        pills.addStretch(1)
        layout.addLayout(pills)

        buttons = QHBoxLayout()
        self._buttons: dict[str, QPushButton] = {}
        for action, name, text, handler in (
                (ACTION_CONNECT, "riserConnectButton", "Connect", self._on_connect),
                (ACTION_DISCONNECT, "riserDisconnectButton", "Disconnect", self._on_disconnect),
                (ACTION_START_ROBOT, "riserStartRobotButton", "Start robot", self._on_start),
                (ACTION_STOP_ROBOT, "riserStopRobotButton", "Stop robot", self._on_stop),
                (ACTION_ENABLE_MOTION, "riserMotionToggleButton", "Enable motion", self._on_motion),
                (ACTION_SETUP_KEY, "riserSetupKeyButton", "Set up SSH key…", self._on_setup_key)):
            button = QPushButton(text)
            button.setObjectName(name)
            button.setAutoDefault(False)
            button.setDefault(False)
            button.clicked.connect(lambda checked=False, h=handler: h())
            buttons.addWidget(button)
            self._buttons[action] = button
        buttons.addStretch(1)
        layout.addLayout(buttons)

        self._status = QFrame()
        self._status.setObjectName("riserConnStatus")
        self._status.setAccessibleName("Robot connection status")
        status_layout = QVBoxLayout(self._status)
        self._heading = _label("", "riserConnStatusHeading")
        self._detail = _label("", "riserConnStatusDetail")
        status_layout.addWidget(self._heading)
        status_layout.addWidget(self._detail)
        layout.addWidget(self._status)

    def _edit(self, name: str, accessible: str, placeholder: str) -> QLineEdit:
        edit = QLineEdit()
        edit.setObjectName(name)
        edit.setAccessibleName(accessible)
        edit.setPlaceholderText(placeholder)
        edit.editingFinished.connect(self._push_fields)
        return edit

    # ------------------------------------------------------------- public API
    def on_run_state_changed(self, state_text: str) -> None:
        locked = state_text in LOCKING_STATES
        self._run_locked = locked
        self._connection.set_run_locked(locked)
        self.refresh()

    def set_ready(self, ready: bool) -> None:
        self._ready = bool(ready)

    def log_lines(self) -> list[str]:
        return list(self._log_lines) or [NO_LOG]

    def shutdown(self) -> None:
        self._timer.stop()
        self._close_dialog()

    # ----------------------------------------------------------------- inputs
    def _on_backend(self, _index: int = 0) -> None:
        if self._syncing:
            return
        self._connection.select_backend(self._backend.currentData())

    def _gather(self) -> ConnectionFields:
        base = self._connection.snapshot().fields
        axes = tuple(key for key, _t, _n in AXES if self._axes[key].isChecked())
        return dataclasses.replace(
            base, host=self._host.text().strip(), user=self._user.text().strip(),
            port=self._port.value(), ros_domain_id=self._domain.value(), enabled_axes=axes,
            pendulum_mode=str(self._mode.currentData()), force_plates=self._plates.isChecked(),
            remote_csv_dir=self._csv.text().strip(), remote_workspace=self._workspace.text().strip())

    def _push_fields(self, *_args) -> None:
        if self._syncing:
            return
        self._field_issues = tuple(self._connection.update_fields(self._gather()))
        self.refresh()

    def _toggle_advanced(self, checked: bool) -> None:
        self._advanced.setVisible(checked)
        self._advanced_toggle.setArrowType(Qt.ArrowType.DownArrow if checked else Qt.ArrowType.RightArrow)

    def _on_connect(self) -> None:
        self._connection.connect()

    def _on_disconnect(self) -> None:
        self._connection.disconnect()

    def _on_start(self) -> None:
        self._connection.start_robot()

    def _on_setup_key(self) -> None:
        self._connection.setup_key()

    def _host_text(self) -> str:
        snap = self._connection.snapshot()
        return snap.host_label or snap.fields.host

    def _on_stop(self) -> None:
        if confirm_stop_robot(self, self._host_text()):
            self._connection.stop_robot(True)

    def _on_motion(self) -> None:
        snap = self._connection.snapshot()
        if snap.motion is MotionState.ENABLED:
            if confirm_inhibit_motion(self):
                self._connection.inhibit_motion(True)
            return
        dialog = build_enable_motion_dialog(self)
        self._open_dialog(dialog, lambda result: self._connection.enable_motion(True)
                          if result == QDialog.DialogCode.Accepted else None)

    # ---------------------------------------------------------------- dialogs
    def _open_dialog(self, dialog: QDialog, on_finished) -> None:
        self._close_dialog()
        self._dialog_token += 1
        token = self._dialog_token
        self._dialog = dialog

        def finished(result: int) -> None:
            if token != self._dialog_token:
                return
            self._dialog = None
            on_finished(result)
            dialog.deleteLater()

        dialog.finished.connect(finished)
        dialog.open()

    def _close_dialog(self) -> None:
        dialog = self._dialog
        if dialog is None:
            return
        self._dialog_token += 1  # ignore the finished signal of a dialog we close ourselves
        self._dialog = None
        dialog.close()
        dialog.deleteLater()

    def _sync_prompt(self, prompt) -> None:
        if prompt is None:
            self._prompt = None
            if self._dialog is not None and self._dialog.objectName() in ("riserHostKeyDialog", "riserKeySetupDialog"):
                self._close_dialog()
            return
        if prompt == self._prompt:
            return
        self._prompt = prompt
        if isinstance(prompt, HostKeyPrompt):
            dialog = dialogs.build_host_key_dialog(self, prompt.host, prompt.fingerprint)
            self._open_dialog(dialog, lambda result: self._connection.answer_host_key(
                result == QDialog.DialogCode.Accepted))
        elif isinstance(prompt, PasswordPrompt):
            dialog = dialogs.build_key_setup_dialog(self, prompt.user, prompt.host, prompt.retry)

            def answer(_result, dialog=dialog):
                self._connection.provide_password(dialogs.take_password(dialog))

            self._open_dialog(dialog, answer)

    # ---------------------------------------------------------------- refresh
    def refresh(self) -> None:
        self._connection.poll()
        snap = self._connection.snapshot()
        self._sync_fields(snap)
        real = snap.fields.backend is BackendChoice.REAL
        self._intro.setText(INTRO_REAL if real else INTRO_SIM)
        for widget in self._remote_widgets:
            widget.setVisible(real)
        self._advanced_toggle.setVisible(real)
        self._advanced.setVisible(real and self._advanced_toggle.isChecked())
        self._remember.setVisible(real)
        self._status.setVisible(real)
        self._refresh_pills(snap, real)
        self._refresh_buttons(snap, real)
        self._refresh_status(snap)
        self._log_lines = tuple(snap.log_tail)
        self._sync_prompt(snap.prompt)

    def _sync_fields(self, snap) -> None:
        fields = snap.fields
        overridden = dict(snap.overridden)
        editable = (ACTION_EDIT_SETTINGS in snap.allowed and not snap.busy and not self._run_locked
                    and not snap.run_locked)
        self._syncing = True
        try:
            if fields != self._last_fields:
                self._last_fields = fields
                index = self._backend.findData(fields.backend)
                if index >= 0:
                    self._backend.setCurrentIndex(index)
                self._set_text(self._host, fields.host)
                self._set_text(self._user, fields.user)
                self._set_text(self._csv, fields.remote_csv_dir)
                self._set_text(self._workspace, fields.remote_workspace)
                self._domain.setValue(fields.ros_domain_id)
                self._port.setValue(fields.port)
                for key, check in self._axes.items():
                    check.setChecked(key in fields.enabled_axes)
                if self._mode.findData(fields.pendulum_mode) < 0:
                    self._mode.addItem(fields.pendulum_mode.replace("_", " ").capitalize(), fields.pendulum_mode)
                self._mode.setCurrentIndex(self._mode.findData(fields.pendulum_mode))
                self._plates.setChecked(fields.force_plates)
        finally:
            self._syncing = False
        running = snap.bringup in (BringupState.RUNNING_ATTACHED, BringupState.RUNNING_NOT_ATTACHED,
                                   BringupState.FOREIGN, BringupState.STARTING)
        pinned = running and snap.step is ConnectionStep.CONNECTED
        widgets = {"backend": self._backend, "host": self._host, "user": self._user, "port": self._port,
                   "ros_domain_id": self._domain, "pendulum_mode": self._mode,
                   "force_plates": self._plates, "remote_csv_dir": self._csv,
                   "remote_workspace": self._workspace}
        for key, check in self._axes.items():
            widgets[f"axis_{key}"] = check
        for name, widget in widgets.items():
            env = overridden.get(name) or (overridden.get("enabled_axes") if name.startswith("axis_") else None)
            if env:
                widget.setEnabled(False)
                if isinstance(widget, (QLineEdit, QSpinBox)):
                    widget.setReadOnly(True)
                widget.setToolTip(ENV_TIP.format(name=env))
            else:
                if isinstance(widget, (QLineEdit, QSpinBox)):
                    widget.setReadOnly(False)
                widget.setEnabled(editable)
                widget.setToolTip(FIELDS_LOCKED_TIP if (pinned and not editable) else "")

    @staticmethod
    def _set_text(edit: QLineEdit, text: str) -> None:
        if edit.text() != text:
            edit.setText(text)

    def _refresh_pills(self, snap, real: bool) -> None:
        for pill, (text, tone) in zip(self._pills, pill_states(snap)):
            pill.setText(text)
            _repolish(pill, tone=tone)
        for pill in self._pills:
            pill.setVisible(real)

    def _refresh_buttons(self, snap, real: bool) -> None:
        locked = self._run_locked or snap.run_locked
        view = dataclasses.replace(snap, run_locked=True) if locked else snap
        motion_action = ACTION_INHIBIT_MOTION if snap.motion is MotionState.ENABLED else ACTION_ENABLE_MOTION
        buttons = self._buttons
        buttons[ACTION_CONNECT].setText(connect_label(snap))
        buttons[ACTION_ENABLE_MOTION].setText("Inhibit motion" if motion_action == ACTION_INHIBIT_MOTION
                                              else "Enable motion")
        enabled = {
            ACTION_CONNECT: ACTION_CONNECT in snap.allowed and not snap.busy,
            ACTION_DISCONNECT: ACTION_DISCONNECT in snap.allowed and not snap.busy,
            ACTION_START_ROBOT: ACTION_START_ROBOT in snap.allowed and not locked,
            ACTION_STOP_ROBOT: ACTION_STOP_ROBOT in snap.allowed and not locked,
            ACTION_ENABLE_MOTION: motion_action in snap.allowed and not locked,
            ACTION_SETUP_KEY: ACTION_SETUP_KEY in snap.allowed and not snap.busy,
        }
        tips = {ACTION_CONNECT: button_tooltip(ACTION_CONNECT, snap),
                ACTION_DISCONNECT: button_tooltip(ACTION_DISCONNECT, snap),
                ACTION_START_ROBOT: button_tooltip(ACTION_START_ROBOT, view),
                ACTION_STOP_ROBOT: button_tooltip(ACTION_STOP_ROBOT, view),
                ACTION_ENABLE_MOTION: button_tooltip(motion_action, view),
                ACTION_SETUP_KEY: ""}
        if locked:  # the formatter treats an allowed action as enabled; the lock wins (D-01)
            for action in (ACTION_START_ROBOT, ACTION_STOP_ROBOT, ACTION_ENABLE_MOTION):
                tips[action] = RUN_LOCK_TIP + (" Use ABORT first." if action == ACTION_STOP_ROBOT else "")
        for action, button in buttons.items():
            button.setEnabled(enabled[action])
            button.setToolTip(tips[action])
        for action, button in buttons.items():
            button.setVisible(real)
        buttons[ACTION_SETUP_KEY].setVisible(real and snap.key_installed is False)
        start_primary = real and enabled[ACTION_START_ROBOT]
        connect_primary = real and not start_primary and enabled[ACTION_CONNECT]
        _repolish(buttons[ACTION_START_ROBOT], primary="true" if start_primary else "false")
        _repolish(buttons[ACTION_CONNECT], primary="true" if connect_primary else "false")

    def _refresh_status(self, snap) -> None:
        if self._field_issues:
            heading, detail, tone = "Problem", "\n".join(self._field_issues), "alert"
        else:
            heading, detail, tone = format_conn_status(snap, self._ready)
        self._heading.setText(heading)
        self._detail.setText(detail)
        self._detail.setVisible(bool(detail))
        _repolish(self._status, tone=tone)
        key = (heading, tone)
        if key != self._last_status_key:
            self._last_status_key = key
            self._status.setAccessibleDescription(f"{heading}. {detail}".strip())
