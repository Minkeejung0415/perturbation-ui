import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QCheckBox, QDialog, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton

from perturbation_ui.widgets import riser_connection_dialogs as dlg

FP = "SHA256:abcdEFGH0123456789abcdEFGH0123456789abcdEFG"


def button(dialog, text):
    return next(b for b in dialog.findChildren(QPushButton) if b.text() == text)


def test_host_key_dialog_shape(qtbot):
    d = dlg.build_host_key_dialog(None, "riserms", FP)
    qtbot.addWidget(d)
    assert not d.isVisible()
    assert d.objectName() == "riserHostKeyDialog"
    assert d.windowTitle() == "Verify robot computer"
    assert d.minimumWidth() >= 420
    box = d.findChild(QPlainTextEdit, "riserFingerprintBox")
    assert box.isReadOnly() and box.toPlainText() == FP
    assert any("first connection to riserms" in l.text() for l in d.findChildren(QLabel))
    assert button(d, "Don't connect").isDefault()
    assert not button(d, "Trust and continue").isDefault()


def test_host_key_escape_refuses(qtbot):
    d = dlg.build_host_key_dialog(None, "riserms", FP)
    qtbot.addWidget(d)
    d.show()
    QTest.keyClick(d, Qt.Key_Escape)
    assert d.result() == QDialog.DialogCode.Rejected


def test_host_key_dismiss_and_trust(qtbot):
    d = dlg.build_host_key_dialog(None, "riserms", FP)
    qtbot.addWidget(d)
    button(d, "Don't connect").click()
    assert d.result() == QDialog.DialogCode.Rejected
    d2 = dlg.build_host_key_dialog(None, "riserms", FP)
    qtbot.addWidget(d2)
    button(d2, "Trust and continue").click()
    assert d2.result() == QDialog.DialogCode.Accepted


def test_host_key_default_button_not_trust_on_enter(qtbot):
    d = dlg.build_host_key_dialog(None, "riserms", FP)
    qtbot.addWidget(d)
    d.show()
    QTest.keyClick(d, Qt.Key_Return)
    assert d.result() == QDialog.DialogCode.Rejected


def test_key_setup_dialog_masked(qtbot):
    d = dlg.build_key_setup_dialog(None, "smplab", "riserms")
    qtbot.addWidget(d)
    assert not d.isVisible()
    field = d.findChild(QLineEdit, "riserKeySetupPassword")
    assert field.echoMode() == QLineEdit.EchoMode.Password
    assert field.placeholderText() == "Password (not saved)"
    assert field.accessibleName() == "SSH password"
    texts = [l.text() for l in d.findChildren(QLabel)]
    assert any("smplab@riserms" in t and "never saved" in t for t in texts)
    assert not any("not accepted" in t for t in texts)
    assert {b.text() for b in d.findChildren(QPushButton)} == {"Set up", "Cancel"}


def test_key_setup_take_password_clears(qtbot):
    d = dlg.build_key_setup_dialog(None, "smplab", "riserms")
    qtbot.addWidget(d)
    field = d.findChild(QLineEdit, "riserKeySetupPassword")
    field.setText("hunter2")
    button(d, "Set up").click()
    assert dlg.take_password(d) == "hunter2"
    assert field.text() == ""
    assert dlg.take_password(d) is None


def test_key_setup_cancel_clears(qtbot):
    d = dlg.build_key_setup_dialog(None, "smplab", "riserms")
    qtbot.addWidget(d)
    field = d.findChild(QLineEdit, "riserKeySetupPassword")
    field.setText("hunter2")
    button(d, "Cancel").click()
    assert field.text() == ""
    assert dlg.take_password(d) is None


def test_key_setup_retry_copy(qtbot):
    d = dlg.build_key_setup_dialog(None, "smplab", "riserms", retry=True)
    qtbot.addWidget(d)
    assert any(l.text() == "The password was not accepted. Try again, or check the User name."
               for l in d.findChildren(QLabel))


def test_enable_dialog_gates_confirm(qtbot):
    d = dlg.build_enable_motion_dialog(None)
    qtbot.addWidget(d)
    assert not d.isVisible()
    assert d.objectName() == "riserEnableMotionDialog"
    assert d.windowTitle() == "Enable robot motion?"
    checks = [d.findChild(QCheckBox, f"riserEnableConfirm{i}") for i in (1, 2, 3)]
    assert [c.text() for c in checks] == list(dlg.ENABLE_CONFIRM_TEXTS)
    assert not any(c.isChecked() for c in checks)
    confirm = button(d, "Restart with motion enabled")
    assert not confirm.isEnabled()
    for c in checks:
        c.setChecked(True)
    assert confirm.isEnabled()
    checks[1].setChecked(False)
    assert not confirm.isEnabled()
    assert any("Calibration will run again after the restart." in l.text() for l in d.findChildren(QLabel))


def test_enable_dialog_defaults_safe(qtbot):
    d = dlg.build_enable_motion_dialog(None)
    qtbot.addWidget(d)
    d.show()
    assert button(d, "Keep motion inhibited").isDefault()
    assert not button(d, "Restart with motion enabled").isDefault()
    QTest.keyClick(d, Qt.Key_Escape)
    assert d.result() == QDialog.DialogCode.Rejected


def test_enable_dialog_enter_keeps_inhibited(qtbot):
    d = dlg.build_enable_motion_dialog(None)
    qtbot.addWidget(d)
    d.show()
    QTest.keyClick(d, Qt.Key_Return)
    assert d.result() == QDialog.DialogCode.Rejected


def test_enable_dialog_accepts_when_confirmed(qtbot):
    d = dlg.build_enable_motion_dialog(None)
    qtbot.addWidget(d)
    for i in (1, 2, 3):
        d.findChild(QCheckBox, f"riserEnableConfirm{i}").setChecked(True)
    button(d, "Restart with motion enabled").click()
    assert d.result() == QDialog.DialogCode.Accepted


@pytest.mark.parametrize("builder,args,title,safe,confirm", [
    (dlg.build_inhibit_motion_box, (), "Inhibit robot motion?", "Cancel", "Restart inhibited"),
    (dlg.build_stop_robot_box, ("riserms",), "Stop the robot?", "Keep running", "Stop robot"),
])
def test_confirm_boxes_default_safe(qtbot, builder, args, title, safe, confirm):
    box = builder(None, *args)
    qtbot.addWidget(box)
    assert not box.isVisible()
    assert box.windowTitle() == title
    assert box.defaultButton().text() == safe
    assert box.escapeButton().text() == safe
    assert {b.text() for b in box.buttons()} == {safe, confirm}


def test_stop_box_text_names_host(qtbot):
    box = dlg.build_stop_robot_box(None, "riserms")
    qtbot.addWidget(box)
    assert box.text() == "This stops the robot software on riserms. Make sure the participant is off the platform."


def test_close_box_can_stop(qtbot):
    box = dlg.build_close_while_running_box(None, "riserms", can_stop=True)
    qtbot.addWidget(box)
    assert box.windowTitle() == "Robot is still running"
    assert box.text() == "The robot software on riserms is still running. What do you want to do?"
    assert {b.text() for b in box.buttons()} == {"Leave robot running", "Stop robot and close", "Cancel"}
    assert box.defaultButton().text() == "Leave robot running"
    assert box.escapeButton().text() == "Cancel"


def test_close_box_cannot_stop(qtbot):
    box = dlg.build_close_while_running_box(None, "riserms", can_stop=False)
    qtbot.addWidget(box)
    assert box.text() == ("The robot software on riserms may still be running, and this app cannot stop it "
                          "right now. Leave it running and close?")
    assert {b.text() for b in box.buttons()} == {"Leave robot running", "Cancel"}
    assert box.defaultButton().text() == "Leave robot running"
    assert box.escapeButton().text() == "Cancel"


def _click_after_build(monkeypatch, name, attr):
    original = getattr(dlg, name)

    def build(*args, **kwargs):
        box = original(*args, **kwargs)
        QTimer.singleShot(0, lambda: getattr(box, attr).click())
        return box

    monkeypatch.setattr(dlg, name, build)


@pytest.mark.parametrize("attr,expected", [("confirm_button", True), ("safe_button", False)])
def test_confirm_stop_robot_exec(qtbot, monkeypatch, attr, expected):
    _click_after_build(monkeypatch, "build_stop_robot_box", attr)
    assert dlg.confirm_stop_robot(None, "riserms") is expected


@pytest.mark.parametrize("attr,expected", [("confirm_button", True), ("safe_button", False)])
def test_confirm_inhibit_exec(qtbot, monkeypatch, attr, expected):
    _click_after_build(monkeypatch, "build_inhibit_motion_box", attr)
    assert dlg.confirm_inhibit_motion(None) is expected


@pytest.mark.parametrize("attr,expected", [("leave_button", "leave"), ("stop_button", "stop"), ("cancel_button", "cancel")])
def test_ask_close_exec(qtbot, monkeypatch, attr, expected):
    _click_after_build(monkeypatch, "build_close_while_running_box", attr)
    assert dlg.ask_close_while_running(None, "riserms", True) == expected


@pytest.mark.parametrize("attr,expected", [("leave_button", "leave"), ("cancel_button", "cancel")])
def test_ask_close_cannot_stop_never_returns_stop(qtbot, monkeypatch, attr, expected):
    _click_after_build(monkeypatch, "build_close_while_running_box", attr)
    assert dlg.ask_close_while_running(None, "riserms", False) == expected
    box = dlg.build_close_while_running_box(None, "riserms", False)
    assert box.stop_button is None


def test_dialog_module_never_imports_riser_backend():
    import inspect
    assert "perturbation_ui.backend.riser" not in inspect.getsource(dlg)
