"""Trial header, section and list widgets (SCHED-08).

Covers D-22 (one shared step body under the expanded trial), D-23 (trial
header copy), D-24 (rest text emitted raw), D-15 (locked rest edits) and the
UI-SPEC trial addendum assumptions T-01, T-02, T-04, T-08 and T-10.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QFrame, QLabel, QLineEdit, QToolButton, QVBoxLayout, QWidget

from perturbation_ui.widgets.tabs.schedule_table import LOCKED_TOOLTIP
from perturbation_ui.widgets.tabs.schedule_trials import (
    REST_TOOLTIP,
    TRIAL_STYLESHEET,
    ScheduleTrialList,
    ScheduleTrialSection,
    TrialView,
    format_trial_description,
    format_trial_summary,
)


def _view(k=1, d=2.0, rest="0.0", valid=True, lines=()):
    return TrialView(k, d, rest, valid, tuple(lines))


def _section(qtbot, index=1, view=None, expanded=False):
    host = QWidget()
    layout = QVBoxLayout(host)
    section = ScheduleTrialSection(index)
    layout.addWidget(section)
    layout.addStretch(1)
    qtbot.addWidget(host)
    host.resize(800, 200)
    host.show()
    qtbot.waitExposed(host)
    section._test_host = host  # keep the parent alive
    section.set_view(view or _view(3, 7.105, "5.0", False), expanded)
    return section


def _list(qtbot, size=(800, 400)):
    lst = ScheduleTrialList()
    qtbot.addWidget(lst)
    lst.resize(*size)
    lst.show()
    qtbot.waitExposed(lst)
    return lst


def _body():
    body = QWidget()
    body.setObjectName("scheduleTrialBody")
    layout = QVBoxLayout(body)
    layout.addWidget(QLineEdit())
    return body


def test_copy_formatters():
    assert format_trial_summary(1, 2.0) == "· 1 step · 2.0 s"
    assert format_trial_summary(3, 7.105) == "· 3 steps · 7.105 s"
    assert format_trial_summary(0, 0.0) == "· 0 steps · 0.0 s"
    assert (
        format_trial_description(1, 2.0, "5.0", True, False)
        == "1 step, 2.0 seconds, rest 5.0 seconds, VALID, collapsed"
    )
    assert (
        format_trial_description(3, 10.0, "0.0", False, True)
        == "3 steps, 10.0 seconds, rest 0.0 seconds, INVALID, expanded"
    )


def test_header_collapsed_and_expanded(qtbot):
    s = _section(qtbot)
    assert s.toggle.text() == "▶ Trial 2"
    assert s.toggle.toolTip() == "Show the steps of trial 2"
    assert s.toggle.accessibleName() == "Trial 2"
    assert s.toggle.accessibleDescription() == format_trial_description(3, 7.105, "5.0", False, False)
    assert s.summary.text() == "· 3 steps · 7.105 s"
    assert s.rest_label.text() == "Rest (s)"
    assert s.rest_label.buddy() is s.rest_edit
    assert s.rest_edit.text() == "5.0"
    assert s.rest_edit.width() == 96
    assert s.rest_edit.toolTip() == REST_TOOLTIP.format(t=2)
    assert s.rest_edit.accessibleName() == "Trial 2 rest time"
    assert s.chip.text() == "INVALID"
    assert s.chip.property("state") == "invalid"
    assert s.chip.accessibleName() == "Trial 2 validation: INVALID"
    assert s.header.property("expanded") is False
    s.set_view(_view(3, 7.105, "5.0", False), True)
    assert s.toggle.text() == "▼ Trial 2"
    assert s.toggle.toolTip() == "Hide the steps of trial 2"
    assert s.header.property("expanded") is True


def test_names_and_properties(qtbot):
    s = _section(qtbot)
    assert s.objectName() == "scheduleTrialSection"
    assert isinstance(s.header, QFrame) and s.header.objectName() == "scheduleTrialHeader"
    assert isinstance(s.toggle, QToolButton) and s.toggle.objectName() == "scheduleTrialToggle"
    assert s.summary.objectName() == "scheduleTrialSummary"
    assert s.rest_label.objectName() == "scheduleTrialRestLabel"
    assert s.rest_edit.objectName() == "scheduleTrialRestEdit"
    assert s.chip.objectName() == "scheduleTrialChip"
    parts = (s, s.header, s.toggle, s.summary, s.rest_label, s.rest_edit, s.chip)
    assert all(p.property("trial") == 1 for p in parts)
    s.set_index(4)
    assert all(p.property("trial") == 4 for p in parts)
    assert s.toggle.text() == "▶ Trial 5"
    assert s.chip.accessibleName() == "Trial 5 validation: INVALID"
    assert s.rest_edit.accessibleName() == "Trial 5 rest time"


def test_clicking_toggle_summary_and_empty_space(qtbot):
    s = _section(qtbot)
    spy = QSignalSpy(s.toggle_requested)
    QTest.mouseClick(s.toggle, Qt.MouseButton.LeftButton)
    assert spy.count() == 1 and spy.at(0) == [1]
    QTest.mouseClick(s.summary, Qt.MouseButton.LeftButton)
    assert spy.count() == 2
    gap = (s.summary.geometry().right() + s.rest_label.geometry().left()) // 2
    QTest.mouseClick(
        s.header, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
        QPoint(gap, s.header.height() // 2),
    )
    assert spy.count() == 3


def test_clicks_in_rest_edit_and_label_do_not_toggle(qtbot):
    s = _section(qtbot)
    spy = QSignalSpy(s.toggle_requested)
    QTest.mouseClick(s.rest_edit, Qt.MouseButton.LeftButton)
    QTest.mouseClick(s.rest_label, Qt.MouseButton.LeftButton)
    assert spy.count() == 0


@pytest.mark.parametrize("key", [Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter])
def test_keys_on_toggle(qtbot, key):
    s = _section(qtbot)
    s.toggle.setFocus()
    qtbot.waitUntil(s.toggle.hasFocus)
    spy = QSignalSpy(s.toggle_requested)
    QTest.keyClick(s.toggle, key)
    assert spy.count() == 1 and spy.at(0) == [1]


def test_rest_commit_is_raw(qtbot):
    s = _section(qtbot)
    spy = QSignalSpy(s.rest_committed)
    s.rest_edit.setText("1.505")
    s.rest_edit.editingFinished.emit()
    s.rest_edit.setText("abc")
    s.rest_edit.editingFinished.emit()
    assert spy.at(0) == [1, "1.505"]
    assert spy.at(1) == [1, "abc"]


def test_rest_focus_preserved(qtbot):
    s = _section(qtbot)
    s.rest_edit.setFocus()
    qtbot.waitUntil(s.rest_edit.hasFocus)
    s.rest_edit.setText("5.00")
    s.set_view(_view(rest="5.0"), False)
    assert s.rest_edit.text() == "5.00"
    s.rest_edit.clearFocus()
    qtbot.waitUntil(lambda: not s.rest_edit.hasFocus())
    s.set_view(_view(rest="5.0"), False)
    assert s.rest_edit.text() == "5.0"


def test_rest_invalid_tooltip(qtbot):
    line = "Trial 2: rest time 1.505 s is not a whole number of samples at 100 Hz"
    s = _section(qtbot, view=_view(lines=(line,)))
    assert s.rest_edit.property("invalid") is True
    tip = s.rest_edit.toolTip()
    assert tip.startswith("<qt>") and tip.endswith("</qt>")
    assert REST_TOOLTIP.format(t=2) in tip
    assert line in tip
    assert "✕" not in tip
    s.set_view(_view(), False)
    assert s.rest_edit.property("invalid") is False
    assert s.rest_edit.toolTip() == REST_TOOLTIP.format(t=2)


def test_locked(qtbot):
    line = "Trial 2: rest time must be 0 s or more"
    s = _section(qtbot, view=_view(lines=(line,)))
    s.set_locked(True)
    assert s.rest_edit.isReadOnly()
    assert s.rest_edit.toolTip() == LOCKED_TOOLTIP
    assert s.toggle.isEnabled()
    spy = QSignalSpy(s.toggle_requested)
    QTest.mouseClick(s.toggle, Qt.MouseButton.LeftButton)
    assert spy.count() == 1
    s.set_locked(False)
    assert not s.rest_edit.isReadOnly()
    assert line in s.rest_edit.toolTip()
    s.set_view(_view(), False)
    assert s.rest_edit.toolTip() == REST_TOOLTIP.format(t=2)


def test_list_sync_and_body_hosting(qtbot):
    lst = _list(qtbot)
    assert lst.objectName() == "scheduleTrialScroll"
    assert lst.widget().objectName() == "scheduleTrialList"
    assert lst.widgetResizable()
    assert lst.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    body = _body()
    lst.set_body(body)
    views = [_view(), _view(2), _view(3)]
    lst.set_trials(views, 1)
    secs = lst.sections()
    assert [s.index for s in secs] == [0, 1, 2]
    p = body.parentWidget()
    while p is not None and p is not secs[1]:
        p = p.parentWidget()
    assert p is secs[1]
    assert body.isVisible()

    lst.set_trials(views, None)
    assert body.isHidden()
    assert body.findChild(QLineEdit) is not None
    for bad in (7, -1):
        lst.set_trials(views, bad)
        assert body.isHidden()
    lst.set_trials([], 0)
    assert body.isHidden() and len(lst.sections()) == 0

    lst.set_trials(views, 2)
    first = lst.sections()[0]
    lst.set_trials(views[:1], 0)
    assert lst.sections()[0] is first
    assert len(lst.sections()) == 1
    assert body.isVisible()
    lst.set_trials(views, 2)
    assert len(lst.sections()) == 3
    assert body.isVisible()
    lst.set_trials(views[:1], None)
    lst.set_trials(views, 0)
    assert [s.toggle.text() for s in lst.sections()] == [
        "▼ Trial 1", "▶ Trial 2", "▶ Trial 3",
    ]
    assert [s.property("trial") for s in lst.sections()] == [0, 1, 2]


def test_body_survives_shrinking_below_host(qtbot):
    lst = _list(qtbot)
    body = _body()
    lst.set_body(body)
    views = [_view(), _view(), _view()]
    lst.set_trials(views, 2)
    lst.set_trials(views[:1], None)
    qtbot.wait(10)
    inner = body.findChild(QLineEdit)
    assert inner is not None
    inner.text()  # raises RuntimeError if the C++ object was destroyed
    lst.set_trials(views, 1)
    assert body.isVisible()


def test_body_hosting_is_idempotent(qtbot):
    lst = _list(qtbot)
    body = _body()
    lst.set_body(body)
    views = [_view(), _view(), _view()]
    lst.set_trials(views, 1)
    edit = body.findChild(QLineEdit)
    edit.setFocus()
    qtbot.waitUntil(edit.hasFocus)
    section = lst.sections()[1]
    parent = body.parentWidget()
    count = section.layout().count()
    lst.set_trials(views, 1)
    assert body.isVisible() and body.parentWidget() is parent
    assert section.layout().count() == count
    assert edit.hasFocus()
    section.set_body(body)
    assert body.isVisible() and body.parentWidget() is parent
    assert section.layout().count() == count
    assert edit.hasFocus()


def test_list_signals(qtbot):
    lst = _list(qtbot)
    lst.set_body(_body())
    views = [_view(), _view(), _view()]
    lst.set_trials(views, None)
    toggles = QSignalSpy(lst.toggle_requested)
    rests = QSignalSpy(lst.rest_committed)
    QTest.mouseClick(lst.sections()[2].toggle, Qt.MouseButton.LeftButton)
    assert toggles.at(0) == [2]
    sec0 = lst.sections()[0]
    sec0.rest_edit.setText("3.0")
    sec0.rest_edit.editingFinished.emit()
    assert rests.at(0) == [0, "3.0"]
    lst.set_trials(views[:1], None)
    lst.set_trials(views, None)
    QTest.mouseClick(lst.sections()[1].toggle, Qt.MouseButton.LeftButton)
    assert toggles.at(1) == [1]


def test_list_locked_applies_to_new_sections(qtbot):
    lst = _list(qtbot)
    lst.set_body(_body())
    lst.set_trials([_view()], None)
    lst.set_locked(True)
    lst.set_trials([_view(), _view(), _view()], None)
    assert all(s.rest_edit.isReadOnly() for s in lst.sections())
    lst.set_locked(False)
    assert not any(s.rest_edit.isReadOnly() for s in lst.sections())


def test_ensure_expanded_visible(qtbot):
    lst = _list(qtbot, (800, 400))
    lst.set_body(_body())
    lst.set_trials([_view() for _ in range(20)], 19)
    qtbot.wait(50)
    lst.ensure_expanded_visible()
    header = lst.sections()[19].header
    top = header.mapTo(lst.viewport(), QPoint(0, 0)).y()
    assert top >= 0
    assert top + header.height() <= lst.viewport().height()


def test_labels_are_plain_text(qtbot):
    lst = _list(qtbot)
    lst.set_body(_body())
    lst.set_trials([_view(lines=("x",)), _view()], 0)
    labels = [
        lb for s in lst.sections() for lb in s.findChildren(QLabel)
        if lb.objectName().startswith("scheduleTrial")
    ]
    assert labels
    assert all(lb.textFormat() == Qt.TextFormat.PlainText for lb in labels)


def test_stylesheet_tokens():
    assert 'QFrame#scheduleTrialHeader[expanded="true"]' in TRIAL_STYLESHEET
    assert "border-left: 3px solid #1a1a1a" in TRIAL_STYLESHEET
    assert 'QLineEdit#scheduleTrialRestEdit[invalid="true"]' in TRIAL_STYLESHEET
    assert 'QLabel#scheduleTrialChip[state="valid"]' in TRIAL_STYLESHEET
    assert "#2f6fed" not in TRIAL_STYLESHEET
