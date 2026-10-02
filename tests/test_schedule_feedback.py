"""Schedule feedback widgets and copy helpers.

Covers SCHED-04 display, D-02 terminology, D-13 complete issue list, D-14
kept-steps copy, D-15 locked chip, D-16 semantics note and UI-SPEC copy.
"""

from __future__ import annotations

import ast
import dataclasses
import inspect

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QWidget

import perturbation_ui.widgets.tabs.schedule_feedback as fb
from perturbation_ui.backend.schedule import (
    ISSUE_BAD_DURATION,
    ISSUE_UNKNOWN_PROFILE,
    ScheduleIssue,
)
from perturbation_ui.widgets.tabs.schedule_feedback import (
    DURATION_HINT,
    ISSUE_NEXT,
    SEMANTICS_NOTE,
    ScheduleFooter,
    ScheduleIssuePanel,
    ScheduleLockedChip,
    ScheduleValidationChip,
    format_issue_count,
    format_kept_steps,
    format_summary,
    format_timing_note,
)


def _issues(n=3):
    out = [
        ScheduleIssue(ISSUE_UNKNOWN_PROFILE, "profile D is not in the loaded library", 2, "elbow_torque"),
        ScheduleIssue(ISSUE_BAD_DURATION, "duration must be greater than 0 s", 3),
        ScheduleIssue("no_steps", "add at least one step"),
    ]
    return out[:n] if n <= 3 else [ScheduleIssue(ISSUE_BAD_DURATION, f"bad {i}", i) for i in range(n)]


def _panel(qtbot):
    parent = QWidget()
    qtbot.addWidget(parent)
    panel = ScheduleIssuePanel(parent)
    parent.show()
    return parent, panel


def test_copy_issue_count_and_summary():
    assert format_issue_count(1) == "1 issue found:"
    assert format_issue_count(3) == "3 issues found:"
    assert format_summary(1, 2.0) == "1 step · Total duration 2.0 s"
    assert format_summary(0, 0.0) == "0 steps · Total duration 0.0 s"
    assert format_summary(4, 12.0) == "4 steps · Total duration 12.0 s"


def test_copy_kept_steps():
    assert format_kept_steps(1) == (
        "Your 1 step is kept and will be checked against the next library you load."
    )
    assert format_kept_steps(3) == (
        "Your 3 steps are kept and will be checked against the next library you load."
    )


def test_copy_timing_note_and_semantics(sample_metadata):
    assert format_timing_note(sample_metadata) == (
        "Waveforms in this library are 2.0 s long at 100 Hz. "
        "Step durations must be a multiple of 0.01 s."
    )
    fast = dataclasses.replace(sample_metadata, sample_rate_hz=200.0)
    assert "multiple of 0.005 s." in format_timing_note(fast)
    assert SEMANTICS_NOTE == (
        "Each selected profile plays once from its start. If a step is longer than the profile, "
        "the remainder is zero; if it is shorter, the profile is cut off. "
        "A variable set to None stays at zero."
    )


def test_issue_panel_lists_in_order(qtbot):
    parent, panel = _panel(qtbot)
    issues = _issues(3)
    panel.set_issues(issues)
    assert panel.findChild(QLabel, "scheduleIssueHeading").text() == "Schedule Invalid"
    assert panel.findChild(QLabel, "scheduleIssueCount").text() == "3 issues found:"
    assert panel.issue_text() == "\n".join("✕ " + i.format_line() for i in issues)
    assert panel.findChild(QLabel, "scheduleIssueNext").text() == ISSUE_NEXT
    assert panel.isVisibleTo(parent)
    panel.set_issues(())
    assert not panel.isVisibleTo(parent)


def test_all_issues_shown_and_bounded_scroll(qtbot):
    _, panel = _panel(qtbot)
    panel.set_issues(_issues(25))
    assert len(panel.issue_text().split("\n")) == 25
    scroll = panel.findChild(QWidget, "scheduleIssueScroll")
    assert scroll.maximumHeight() == 160
    assert scroll.minimumHeight() == 72


def test_plain_text_everywhere(qtbot):
    parent, panel = _panel(qtbot)
    panel.set_issues([ScheduleIssue("unknown_variable", "bad", 1, "<b>x</b>")])
    assert "<b>x</b>" in panel.issue_text()
    chip = ScheduleValidationChip(parent)
    locked = ScheduleLockedChip(parent)
    footer = ScheduleFooter(parent)
    for root in (panel, chip, locked, footer):
        labels = root.findChildren(QLabel)
        if isinstance(root, QLabel):
            labels.append(root)
        assert labels
        for label in labels:
            assert label.textFormat() == Qt.TextFormat.PlainText
    lst = panel.findChild(QLabel, "scheduleIssueList")
    assert lst.wordWrap() is True
    assert lst.textInteractionFlags() & Qt.TextInteractionFlag.TextSelectableByMouse


def test_chip_states(qtbot):
    chip = ScheduleValidationChip()
    qtbot.addWidget(chip)
    assert chip.objectName() == "scheduleValidationChip"
    chip.set_valid(True)
    assert chip.text() == "VALID"
    assert chip.property("state") == "valid"
    assert chip.accessibleName() == "Schedule validation: VALID"
    chip.set_valid(False)
    assert chip.text() == "INVALID"
    assert chip.property("state") == "invalid"
    assert chip.accessibleName() == "Schedule validation: INVALID"


def test_locked_chip_hidden_by_default(qtbot):
    parent = QWidget()
    qtbot.addWidget(parent)
    chip = ScheduleLockedChip(parent)
    parent.show()
    assert chip.text() == "LOCKED"
    assert chip.objectName() == "scheduleLockedChip"
    assert not chip.isVisibleTo(parent)


def test_footer_summary_and_hint(qtbot):
    parent = QWidget()
    qtbot.addWidget(parent)
    footer = ScheduleFooter(parent)
    parent.show()
    assert footer.hint_visible() is False
    footer.set_summary(2, 4.0)
    assert footer.findChild(QLabel, "scheduleSummary").text() == "2 steps · Total duration 4.0 s"
    footer.show_hint()
    hint = footer.findChild(QLabel, "scheduleHint")
    assert footer.hint_visible() is True
    assert hint.text() == DURATION_HINT
    footer.clear_hint()
    assert footer.hint_visible() is False


def test_terminology_no_forbidden_words():
    tree = ast.parse(inspect.getsource(fb))
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            low = node.value.lower()
            for word in ("quick test", "trial", "run list", "protocol"):
                assert word not in low, (word, node.value)
