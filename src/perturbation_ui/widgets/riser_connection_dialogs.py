"""Dialog builders for the RISER Connection panel.

Builders never show anything (build/exec split), so tests and recorded runs can
reach every dialog by objectName. Every safety-relevant default is the safe one:
refuse the host key, keep motion inhibited, leave the robot running.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

FINGERPRINT_STYLE = (
    'QPlainTextEdit#riserFingerprintBox { font-family: Consolas, "Courier New", monospace; '
    "background: #e8e8e8; border: 1px solid #c8c8c8; min-height: 48px; }"
)

ENABLE_CONFIRM_TEXTS = (
    "Operator present and e-stop in reach",
    "Platform clear of people and objects",
    "No trial is armed or running",
)

CLOSE_CANNOT_STOP_TEXT = ("The robot software on {host} may still be running, and this app cannot stop it right now. "
                          "Leave it running and close?")


def _label(text: str, name: str = "") -> QLabel:
    label = QLabel(text)
    if name:
        label.setObjectName(name)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label


def _button(text: str, name: str, default: bool = False) -> QPushButton:
    button = QPushButton(text)
    button.setObjectName(name)
    button.setAutoDefault(default)
    button.setDefault(default)
    return button


def _button_row(*buttons: QPushButton) -> QHBoxLayout:
    row = QHBoxLayout()
    row.addStretch(1)
    for button in buttons:
        row.addWidget(button)
    return row


def build_host_key_dialog(parent, host: str, fingerprint: str) -> QDialog:
    dialog = QDialog(parent)
    dialog.setObjectName("riserHostKeyDialog")
    dialog.setWindowTitle("Verify robot computer")
    dialog.setMinimumWidth(420)
    layout = QVBoxLayout(dialog)
    layout.addWidget(_label(f"This is the first connection to {host}. Its identity fingerprint is:"))
    box = QPlainTextEdit(fingerprint)
    box.setObjectName("riserFingerprintBox")
    box.setReadOnly(True)
    box.setAccessibleName("Host fingerprint")
    box.setStyleSheet(FINGERPRINT_STYLE)
    box.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse
                                | Qt.TextInteractionFlag.TextSelectableByKeyboard)
    layout.addWidget(box)
    layout.addWidget(_label("Confirm it matches the fingerprint posted on the robot computer. "
                            "Only continue if it does."))
    trust = _button("Trust and continue", "riserHostKeyTrustButton")
    refuse = _button("Don't connect", "riserHostKeyRefuseButton", default=True)
    trust.clicked.connect(dialog.accept)
    refuse.clicked.connect(dialog.reject)
    layout.addLayout(_button_row(trust, refuse))
    refuse.setFocus()
    return dialog


def build_key_setup_dialog(parent, user: str, host: str, retry: bool = False) -> QDialog:
    dialog = QDialog(parent)
    dialog.setObjectName("riserKeySetupDialog")
    dialog.setWindowTitle("Set up secure access")
    dialog.setMinimumWidth(420)
    layout = QVBoxLayout(dialog)
    layout.addWidget(_label(f"Enter the password for {user}@{host}. It is used once to install this "
                            "laptop's key and is never saved."))
    if retry:
        layout.addWidget(_label("The password was not accepted. Try again, or check the User name.",
                                "riserKeySetupRetry"))
    field = QLineEdit()
    field.setObjectName("riserKeySetupPassword")
    field.setEchoMode(QLineEdit.EchoMode.Password)
    field.setPlaceholderText("Password (not saved)")
    field.setAccessibleName("SSH password")
    layout.addWidget(field)
    ok = _button("Set up", "riserKeySetupOk", default=True)
    cancel = _button("Cancel", "riserKeySetupCancel")
    ok.clicked.connect(dialog.accept)
    cancel.clicked.connect(dialog.reject)
    layout.addLayout(_button_row(ok, cancel))
    dialog.rejected.connect(field.clear)
    return dialog


def take_password(dialog: QDialog) -> str | None:
    """Return the entered password (None when cancelled or empty) and clear the field."""
    field = dialog.findChild(QLineEdit, "riserKeySetupPassword")
    if field is None:
        return None
    text = field.text()
    field.clear()
    if dialog.result() != QDialog.DialogCode.Accepted or not text:
        return None
    return text


def build_enable_motion_dialog(parent) -> QDialog:
    dialog = QDialog(parent)
    dialog.setObjectName("riserEnableMotionDialog")
    dialog.setWindowTitle("Enable robot motion?")
    dialog.setMinimumWidth(420)
    layout = QVBoxLayout(dialog)
    layout.addWidget(_label("The robot will restart with motion ENABLED. Confirm all of these:"))
    checks = []
    for index, text in enumerate(ENABLE_CONFIRM_TEXTS, start=1):
        check = QCheckBox(text)
        check.setObjectName(f"riserEnableConfirm{index}")
        check.setChecked(False)
        layout.addWidget(check)
        checks.append(check)
    layout.addWidget(_label("Calibration will run again after the restart."))
    confirm = _button("Restart with motion enabled", "riserEnableMotionConfirm")
    keep = _button("Keep motion inhibited", "riserEnableMotionKeep", default=True)
    confirm.setEnabled(False)
    confirm.clicked.connect(dialog.accept)
    keep.clicked.connect(dialog.reject)

    def refresh(_state=None):
        confirm.setEnabled(all(check.isChecked() for check in checks))

    for check in checks:
        check.toggled.connect(refresh)
    layout.addLayout(_button_row(confirm, keep))
    keep.setFocus()
    return dialog


def _message_box(parent, title: str, text: str, confirm_text: str, safe_text: str,
                 confirm_role=QMessageBox.ButtonRole.AcceptRole) -> QMessageBox:
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Question)
    box.setWindowTitle(title)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setText(text)
    confirm = box.addButton(confirm_text, confirm_role)
    safe = box.addButton(safe_text, QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(safe)
    box.setEscapeButton(safe)
    box.confirm_button, box.safe_button = confirm, safe
    return box


def build_inhibit_motion_box(parent) -> QMessageBox:
    box = _message_box(parent, "Inhibit robot motion?",
                       "The robot will restart with motion blocked. Calibration will run again.",
                       "Restart inhibited", "Cancel")
    box.setObjectName("riserInhibitMotionBox")
    return box


def build_stop_robot_box(parent, host: str) -> QMessageBox:
    box = _message_box(parent, "Stop the robot?",
                       f"This stops the robot software on {host}. Make sure the participant is off the platform.",
                       "Stop robot", "Keep running")
    box.setObjectName("riserStopRobotBox")
    return box


def build_close_while_running_box(parent, host: str, can_stop: bool = True) -> QMessageBox:
    box = QMessageBox(parent)
    box.setObjectName("riserCloseWhileRunningBox")
    box.setIcon(QMessageBox.Icon.Question)
    box.setWindowTitle("Robot is still running")
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.stop_button = None
    if can_stop:
        box.setText(f"The robot software on {host} is still running. What do you want to do?")
        box.leave_button = box.addButton("Leave robot running", QMessageBox.ButtonRole.AcceptRole)
        box.stop_button = box.addButton("Stop robot and close", QMessageBox.ButtonRole.DestructiveRole)
    else:
        box.setText(CLOSE_CANNOT_STOP_TEXT.format(host=host))
        box.leave_button = box.addButton("Leave robot running", QMessageBox.ButtonRole.AcceptRole)
    box.cancel_button = box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(box.leave_button)
    box.setEscapeButton(box.cancel_button)
    return box


def confirm_inhibit_motion(parent) -> bool:
    box = build_inhibit_motion_box(parent)
    box.exec()
    return box.clickedButton() is box.confirm_button


def confirm_stop_robot(parent, host: str) -> bool:
    box = build_stop_robot_box(parent, host)
    box.exec()
    return box.clickedButton() is box.confirm_button


def ask_close_while_running(parent, host: str, can_stop: bool) -> str:
    """Return "leave", "stop" or "cancel". "stop" is impossible when can_stop is False."""
    box = build_close_while_running_box(parent, host, can_stop)
    box.exec()
    clicked = box.clickedButton()
    if clicked is box.leave_button:
        return "leave"
    if can_stop and box.stop_button is not None and clicked is box.stop_button:
        return "stop"
    return "cancel"
