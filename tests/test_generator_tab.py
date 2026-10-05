"""Generator tab tests (pytest-qt): GEN-01, GEN-04, GEN-05, GEN-06, UISH-01.

Decisions covered: D-01, D-04, D-05, D-06, D-07, D-08, D-21, D-22, D-23, D-27.
"""

from __future__ import annotations

import pathlib

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QTableWidget,
    QWidget,
)

from perturbation_ui.backend.generator.draft import (
    add_profile,
    add_variable,
    new_draft,
    set_timing,
)
from perturbation_ui.widgets.tabs.detail_panel import DetailPanel
from perturbation_ui.widgets.tabs.generator_form import SignalForm
from perturbation_ui.widgets.tabs.generator_tab import (
    GeneratorIssuePanel,
    GeneratorTab,
    format_duration_setting,
    format_rate_setting,
)

SRC_TABS = pathlib.Path(__file__).parent.parent / "src" / "perturbation_ui" / "widgets" / "tabs"


# --- helpers -----------------------------------------------------------------


def _child(tab, cls, name):
    found = tab.findChild(cls, name)
    assert found is not None, f"missing {cls.__name__} #{name}"
    return found


def _tab(qtbot) -> GeneratorTab:
    tab = GeneratorTab()
    qtbot.addWidget(tab)
    tab.resize(1200, 800)
    return tab


def _add_variable(tab, name, unit, min_text="", max_text=""):
    _child(tab, QLineEdit, "variableNameEdit").setText(name)
    _child(tab, QLineEdit, "variableUnitEdit").setText(unit)
    _child(tab, QLineEdit, "variableMinEdit").setText(min_text)
    _child(tab, QLineEdit, "variableMaxEdit").setText(max_text)
    _child(tab, QPushButton, "addVariableButton").click()


def _param(tab, kind, param) -> QLineEdit:
    for edit in tab.findChildren(QLineEdit, "paramEdit"):
        if edit.property("signalType") == kind and edit.property("param") == param:
            return edit
    raise AssertionError(f"no param edit {kind}/{param}")


def _set_sine(tab, frequency, amplitude):
    _param(tab, "sine", "frequency").setText(frequency)
    _param(tab, "sine", "amplitude").setText(amplitude)


def _generate(tab):
    _child(tab, QPushButton, "generateButton").click()


def _visible(tab, cls, name) -> bool:
    return _child(tab, cls, name).isVisibleTo(tab)


def _issue_lines(tab) -> list[str]:
    return _child(tab, QLabel, "generatorIssueList").text().splitlines()


def _profile_items(tab) -> list[str]:
    lst = _child(tab, QListWidget, "generatorProfileList")
    return [lst.item(i).text() for i in range(lst.count())]


# --- initial state -----------------------------------------------------------


def test_initial_state(qtbot):
    tab = _tab(qtbot)
    generate = _child(tab, QPushButton, "generateButton")
    assert not generate.isEnabled()
    assert generate.toolTip() == "Add or select a variable first"
    assert _child(tab, QLabel, "generatorTargetLabel").text() == (
        "Target: none — add or select a variable"
    )
    assert _visible(tab, QWidget, "generatorNoVariablesPage")
    assert _visible(tab, QWidget, "generatorPreviewEmptyPage")
    assert _child(tab, QLabel, "generatorSummaryLabel").text() == (
        "0 variables · 0 profiles · 1000 Hz · 2.0 s"
    )
    assert _child(tab, QLabel, "generatorSourceLabel").text() == "New library (not saved yet)"
    assert _child(tab, QLineEdit, "sampleRateEdit").text() == "1000"
    assert _child(tab, QLineEdit, "durationEdit").text() == "2.0"
    assert not _visible(tab, GeneratorIssuePanel, "generatorIssuePanel")
    assert tab.draft.sample_rate_hz == 1000.0


# --- add variable ------------------------------------------------------------


def test_add_variable_selects_row_and_enables_generate(qtbot):
    tab = _tab(qtbot)
    _add_variable(tab, "force_x", "N", "-20", "20")
    table = _child(tab, QTableWidget, "generatorVariableTable")
    assert table.rowCount() == 1
    assert table.currentRow() == 0
    assert table.item(0, 0).text() == "force_x"
    assert _child(tab, QLabel, "generatorTargetLabel").text() == (
        "Target: force_x (N) · next profile A"
    )
    assert _child(tab, QPushButton, "generateButton").isEnabled()
    for name in ("variableNameEdit", "variableUnitEdit", "variableMinEdit", "variableMaxEdit"):
        assert _child(tab, QLineEdit, name).text() == ""
    assert _visible(tab, QTableWidget, "generatorVariableTable")
    assert not _visible(tab, QWidget, "generatorNoVariablesPage")


def test_invalid_variable_lists_every_problem_and_adds_nothing(qtbot):
    tab = _tab(qtbot)
    _add_variable(tab, "force x", "N", "abc", "")
    assert _visible(tab, GeneratorIssuePanel, "generatorIssuePanel")
    assert _child(tab, QLabel, "generatorIssueHeading").text() == "Variable Not Added"
    assert _child(tab, QLabel, "generatorIssueCount").text() == "2 issues found:"
    lines = _issue_lines(tab)
    assert (
        '✕ Name: "force x" may use only letters, digits and _, '
        "and must not start with a digit"
    ) in lines
    assert "✕ Min: must be a finite number" in lines
    assert _child(tab, QLineEdit, "variableNameEdit").property("invalid") is True
    assert _child(tab, QLineEdit, "variableMinEdit").property("invalid") is True
    assert _child(tab, QTableWidget, "generatorVariableTable").rowCount() == 0


# --- generate ----------------------------------------------------------------


def test_generate_sine_adds_profile_a_and_previews_it(qtbot):
    tab = _tab(qtbot)
    _add_variable(tab, "force_x", "N", "-20", "20")
    _set_sine(tab, "2", "5")
    _generate(tab)
    lst = _child(tab, QListWidget, "generatorProfileList")
    assert _profile_items(tab) == ["A · Sine 2 Hz · peak 5 N"]
    assert lst.currentItem().data(Qt.ItemDataRole.UserRole) == "A"
    assert lst.item(0).toolTip() == "Sine"
    panel = _child(tab, DetailPanel, "detailPanel")
    assert panel.isVisibleTo(tab)
    stored = tab.draft.variable("force_x").profile("A").values
    assert np.array_equal(panel.displayed_waveform(), stored)
    assert panel.header_text() == (
        "force_x · profile A · N · 1000 Hz · 2.0 s · 2000 samples"
    )
    assert _child(tab, QLabel, "generatorStatusLabel").text() == (
        "Added force_x profile A · Sine 2 Hz · peak 5 N"
    )
    assert not _visible(tab, GeneratorIssuePanel, "generatorIssuePanel")
    table = _child(tab, QTableWidget, "generatorVariableTable")
    assert table.item(0, 4).text() == "A"
    assert _child(tab, QLabel, "generatorSummaryLabel").text() == (
        "1 variable · 1 profile · 1000 Hz · 2.0 s"
    )


def test_invalid_frequency_is_rejected_then_cleared(qtbot):
    tab = _tab(qtbot)
    _add_variable(tab, "force_x", "N", "-20", "20")
    _set_sine(tab, "600", "5")
    _generate(tab)
    assert _child(tab, QLabel, "generatorIssueHeading").text() == "Signal Not Generated"
    assert (
        "✕ Frequency: 600 Hz is not below the Nyquist frequency 500 Hz"
    ) in _issue_lines(tab)
    assert _param(tab, "sine", "frequency").property("invalid") is True
    assert _profile_items(tab) == []
    _set_sine(tab, "2", "5")
    _generate(tab)
    assert _param(tab, "sine", "frequency").property("invalid") is False
    assert not _visible(tab, GeneratorIssuePanel, "generatorIssuePanel")
    assert len(_profile_items(tab)) == 1


def test_limit_exceedance_is_rejected(qtbot):
    tab = _tab(qtbot)
    _add_variable(tab, "force_x", "N", "-20", "20")
    _set_sine(tab, "2", "30")
    _generate(tab)
    assert (
        "✕ force_x: generated maximum 30.00 N exceeds max_value 20.00 N by 10.00 N"
    ) in _issue_lines(tab)
    assert _profile_items(tab) == []


def test_non_integral_sample_count_is_rejected_never_rounded(qtbot):
    tab = _tab(qtbot)
    _add_variable(tab, "force_x", "N")
    _child(tab, QLineEdit, "durationEdit").setText("2.0005")
    _generate(tab)
    assert (
        "✕ Library: 1000 Hz × 2.0005 s = 2000.5 samples; "
        "the sample count must be a whole number"
    ) in _issue_lines(tab)
    assert _profile_items(tab) == []
    assert tab.draft.duration_s == 2.0


def test_second_generate_gets_letter_b_and_selecting_a_reshows_it(qtbot):
    tab = _tab(qtbot)
    _add_variable(tab, "force_x", "N", "-20", "20")
    _set_sine(tab, "2", "5")
    _generate(tab)
    _set_sine(tab, "3", "4")
    _generate(tab)
    items = _profile_items(tab)
    assert [i[0] for i in items] == ["A", "B"]
    lst = _child(tab, QListWidget, "generatorProfileList")
    assert lst.currentItem().data(Qt.ItemDataRole.UserRole) == "B"
    lst.setCurrentRow(0)
    panel = _child(tab, DetailPanel, "detailPanel")
    assert np.array_equal(
        panel.displayed_waveform(), tab.draft.variable("force_x").profile("A").values
    )
    assert panel.header_text().startswith("force_x · profile A")


# --- lossless settings text --------------------------------------------------


def test_lossless_setting_formatters():
    cases_rate = [(1024.0, "1024"), (1000.0, "1000"), (1234.5678, "1234.5678")]
    for value, text in cases_rate:
        assert format_rate_setting(value) == text
        assert float(text) == value
    cases_duration = [(2.0, "2.0"), (1.953125, "1.953125"), (1.2345678, "1.2345678")]
    for value, text in cases_duration:
        assert format_duration_setting(value) == text
        assert float(text) == value


def test_generate_uses_draft_timing_not_lossy_edit_text(qtbot):
    tab = _tab(qtbot)
    draft = set_timing(new_draft(), 1024.0, 1.953125)
    draft = add_variable(draft, "force_x", "N", -20.0, 20.0)
    draft, _ = add_profile(draft, "force_x", np.zeros(2000), "zeros")
    tab._apply_draft(draft, select_variable="force_x")
    duration_edit = _child(tab, QLineEdit, "durationEdit")
    assert duration_edit.text() == "1.953125"
    duration_edit.setText("1.95312")
    _set_sine(tab, "0.512", "5")
    _generate(tab)
    assert not _visible(tab, GeneratorIssuePanel, "generatorIssuePanel")
    var = tab.draft.variable("force_x")
    assert var.letters == ("A", "B")
    assert len(var.profile("B").values) == 2000
    assert tab.draft.sample_rate_hz == 1024.0
    assert tab.draft.duration_s == 1.953125


# --- rendering safety / keyboard / architecture ------------------------------


def _in_detail(label) -> bool:
    parent = label.parent()
    while parent is not None:
        if isinstance(parent, DetailPanel):
            return True
        parent = parent.parent()
    return False


def test_labels_are_plain_text(qtbot):
    tab = _tab(qtbot)
    _add_variable(tab, "force_x", "<b>N</b>")
    for label in tab.findChildren(QLabel):
        if _in_detail(label):
            continue
        assert label.textFormat() == Qt.TextFormat.PlainText, label.objectName()
    assert "<b>N</b>" in _child(tab, QLabel, "generatorTargetLabel").text()


def test_no_default_buttons(qtbot):
    tab = _tab(qtbot)
    for button in tab.findChildren(QPushButton):
        assert not button.autoDefault()
        assert not button.isDefault()


def test_form_registers_sine_page_with_combo(qtbot):
    tab = _tab(qtbot)
    form = _child(tab, SignalForm, "generatorSignalForm")
    assert form.current_kind() == "sine"
    combo = _child(tab, QComboBox, "signalTypeCombo")
    assert combo.itemData(0) == "sine"
    mode = _child(tab, QComboBox, "amplitudeModeCombo")
    assert [mode.itemData(i) for i in range(mode.count())] == ["peak", "rms"]


def test_generator_sources_avoid_forbidden_names():
    forbidden = (
        "mock_backend",
        "load_library",
        "scipy",
        "zipfile",
        "yaml",
        "quicktest",
        "quick_test",
        "Add to Schedule",
    )
    for name in ("generator_tab.py", "generator_form.py"):
        lines = (SRC_TABS / name).read_text(encoding="utf-8").splitlines()
        code = "\n".join(line for line in lines if not line.lstrip().startswith("#"))
        lowered = code.lower()
        for word in forbidden:
            assert word.lower() not in lowered, f"{name} mentions {word}"
