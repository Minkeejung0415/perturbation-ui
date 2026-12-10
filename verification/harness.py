"""UI-driving helpers: real clicks and typing against the real Qt app (QTest + QCursor).

Lessons from the Gazebo reference run: accept confirm dialogs one-shot (a repeating timer
double-clicks), never block on exec(), and tolerate an expected backend-exit error at the end.
Needs a display (Xvfb under capture.sh); imports Qt lazily so the module loads anywhere.
"""
from __future__ import annotations

import time
from pathlib import Path


def say(message: str) -> None:
    print(time.strftime("%H:%M:%S"), message, flush=True)


def _qt():
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtGui import QCursor
    from PySide6.QtTest import QTest
    from PySide6 import QtWidgets
    return Qt, QTimer, QCursor, QTest, QtWidgets


def tab(window, name: str) -> None:
    Qt, _, QCursor, QTest, _w = _qt()
    for i in range(window.tabs.count()):
        if window.tabs.tabText(i).replace("&", "") == name:
            bar = window.tabs.tabBar()
            point = bar.tabRect(i).center()
            QCursor.setPos(bar.mapToGlobal(point))
            QTest.mouseClick(bar, Qt.LeftButton, pos=point)
            QTest.qWait(650)
            return
    raise RuntimeError(f"tab {name} not found")


def click(widget) -> None:
    Qt, _, QCursor, QTest, w = _qt()
    parent = widget.parentWidget()
    while parent is not None:
        if isinstance(parent, w.QScrollArea):
            parent.ensureWidgetVisible(widget, 20, 90)
        parent = parent.parentWidget()
    QTest.qWait(250)
    assert widget.isVisible() and widget.isEnabled(), widget.objectName()
    point = widget.rect().center()
    if isinstance(widget, w.QCheckBox):
        point.setX(8)
    QCursor.setPos(widget.mapToGlobal(point))
    QTest.mouseClick(widget, Qt.LeftButton, pos=point)


def button(window, name: str) -> None:
    _, _, _, QTest, w = _qt()
    widget = window.findChild(w.QPushButton, name)
    assert widget is not None, f"button {name} not found"
    say(f"Click {widget.text()}")
    click(widget)
    QTest.qWait(500)


def step(window_or_session, predicate, seconds: float, describe: str = "step") -> None:
    wait_until(predicate, seconds, describe)


def type_into(window, name: str, text: str) -> None:
    Qt, _, _, QTest, w = _qt()
    edit = window.findChild(w.QLineEdit, name)
    assert edit is not None, f"line edit {name} not found"
    click(edit)
    edit.selectAll()
    QTest.keyClicks(edit, text)
    QTest.qWait(200)


def select_combo(window, name: str, text: str) -> None:
    _, _, _, QTest, w = _qt()
    combo = window.findChild(w.QComboBox, name)
    assert combo is not None, f"combo {name} not found"
    index = combo.findText(text)
    assert index >= 0, f"{text!r} not in combo {name}"
    click(combo)
    combo.hidePopup()
    combo.setCurrentIndex(index)
    QTest.qWait(300)


def wait_until(predicate, seconds: float, describe: str = "condition", snapshot=None) -> None:
    _, _, _, QTest, _w = _qt()
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if predicate():
            say(f"Observed: {describe}")
            return
        QTest.qWait(100)
    last = snapshot() if callable(snapshot) else None
    raise RuntimeError(f"timeout waiting for {describe}; last snapshot: {last!r}")


def find_dialog(object_name: str):
    _, _, _, _, w = _qt()
    for top in w.QApplication.topLevelWidgets():
        if top.objectName() == object_name and top.isVisible():
            return top
    return None


def accept_message_box_later(button_text: str, delay_ms: int = 1400) -> None:
    """Schedule ONE click on the visible QMessageBox button whose text matches; call before the trigger."""
    _, QTimer, QCursor, QTest, w = _qt()
    Qt = _qt()[0]

    def accept() -> None:
        for top in w.QApplication.topLevelWidgets():
            if isinstance(top, w.QMessageBox) and top.isVisible():
                for b in top.buttons():
                    if b.text().replace("&", "") == button_text:
                        QCursor.setPos(b.mapToGlobal(b.rect().center()))
                        QTest.mouseClick(b, Qt.LeftButton)
                        return
        say(f"accept_message_box_later: no dialog with button {button_text!r}")

    QTimer.singleShot(delay_ms, accept)


def screenshot(path) -> None:
    _, _, _, QTest, w = _qt()
    # Let the status timers render their terminal state and keep it in the recording.
    QTest.qWait(2300)
    screen = w.QApplication.primaryScreen()
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    screen.grabWindow(0).save(str(path))


def assert_no_errors(snapshot, allow: tuple[str, ...] = ()) -> None:
    errors = [e for e in (getattr(snapshot, "errors", None) or ()) if not any(a in str(e) for a in allow)]
    if errors:
        raise RuntimeError(errors)
