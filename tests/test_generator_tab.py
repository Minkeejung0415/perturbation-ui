"""Generator tab tests (pytest-qt): GEN-01, GEN-04, GEN-05, GEN-06, UISH-01.

Decisions covered: D-01, D-04, D-05, D-06, D-07, D-08, D-21, D-22, D-23, D-27.
"""

from __future__ import annotations

import pathlib
import zipfile

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QWidget,
)

import perturbation_ui.widgets.tabs.generator_tab as generator_tab_module
import perturbation_ui.widgets.tabs.setup_tab as setup_tab_module
from perturbation_ui.backend.generator.draft import (
    add_profile,
    add_variable,
    new_draft,
    set_timing,
)
from perturbation_ui.backend.generator.writer import LibraryWriteError
from perturbation_ui.backend.mock_backend import MockBackend
from perturbation_ui.main_window import MainWindow
from perturbation_ui.widgets.tabs.detail_panel import DetailPanel
from perturbation_ui.widgets.tabs.generator_form import SignalForm
from perturbation_ui.widgets.tabs.perturbations_tab import PerturbationsTab
from perturbation_ui.widgets.tabs.setup_tab import STATUS_VALID, SetupTab
from perturbation_ui.widgets.tabs.generator_tab import (
    LOAD_OUTCOME_DECLINED,
    LOAD_OUTCOME_FAILED,
    LOAD_OUTCOME_LOADED,
    GeneratorIssuePanel,
    GeneratorTab,
    build_overwrite_confirmation,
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
    assert _child(tab, QLineEdit, "variableNameEdit").text() == "force_x"
    assert _child(tab, QLineEdit, "variableUnitEdit").text() == "N"
    assert float(_child(tab, QLineEdit, "variableMinEdit").text()) == -20
    assert float(_child(tab, QLineEdit, "variableMaxEdit").text()) == 20
    assert _visible(tab, QTableWidget, "generatorVariableTable")
    assert not _visible(tab, QWidget, "generatorNoVariablesPage")


def test_editing_selected_name_starts_new_variable(qtbot):
    tab = _tab(qtbot)
    _add_variable(tab, "force_x", "N")
    _add_variable(tab, "force_y", "N")
    table = _child(tab, QTableWidget, "generatorVariableTable")
    table.selectRow(0)
    name = _child(tab, QLineEdit, "variableNameEdit")
    assert name.text() == "force_x"
    name.setCursorPosition(len(name.text()))
    qtbot.keyClicks(name, "_new")
    assert name.text() == "force_x_new"
    assert table.currentRow() == -1
    assert not table.selectedItems()
    assert tab._selected_variable() is None
    assert not _child(tab, QPushButton, "generateButton").isEnabled()
    assert "New variable" in _child(tab, QLabel, "generatorStatusLabel").text()
    before = tab.draft
    tab._on_generate_clicked()
    assert tab.draft is before
    tab._refresh_views()
    assert tab._selected_variable() is None
    assert name.text() == "force_x_new"
    _child(tab, QLineEdit, "variableUnitEdit").setText("N")
    _child(tab, QPushButton, "addVariableButton").click()
    assert tab._selected_variable().name == "force_x_new"
    assert name.text() == "force_x_new"
    assert _child(tab, QPushButton, "generateButton").isEnabled()
    table.selectRow(1)
    assert name.text() == "force_y"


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


# --- Save & Load -------------------------------------------------------------

SAMPLE_DIR = pathlib.Path(__file__).resolve().parent.parent / "examples" / "sample_library"
DIALOG_FILTER = "Perturbation library (*.zip)"


def _patch_save_dialog(monkeypatch, result):
    calls: list[tuple] = []

    def fake(*args, **kwargs):
        calls.append(args)
        return result

    monkeypatch.setattr(QFileDialog, "getSaveFileName", fake)
    return calls


def _click_save(tab):
    _child(tab, QPushButton, "saveLoadButton").click()


def _recorder(tab):
    saved: list[str] = []
    tab.library_saved.connect(saved.append)
    return saved


def _zip_sample(dest: pathlib.Path) -> pathlib.Path:
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(p for p in SAMPLE_DIR.iterdir() if p.is_file()):
            zf.write(path, arcname=path.name)
    return dest


def _window(qtbot):
    window = MainWindow(MockBackend())
    qtbot.addWidget(window)
    window.resize(1280, 800)
    return window, window.findChild(GeneratorTab), window.findChild(SetupTab)


def _build_force_x(tab):
    _add_variable(tab, "force_x", "N", "-20", "20")
    _set_sine(tab, "2", "5")
    _generate(tab)


def _load_sample(monkeypatch, setup, tmp_path):
    sample = _zip_sample(tmp_path / "sample_library.zip")
    monkeypatch.setattr(
        QFileDialog, "getOpenFileName", lambda *a, **k: (str(sample), DIALOG_FILTER)
    )
    _child(setup, QPushButton, "openLibraryButton").click()
    _child(setup, QPushButton, "loadValidateButton").click()
    assert setup.status == STATUS_VALID


def test_save_on_empty_draft_lists_problem_and_opens_no_dialog(qtbot, monkeypatch):
    tab = _tab(qtbot)
    calls = _patch_save_dialog(monkeypatch, ("", ""))
    _click_save(tab)
    assert _child(tab, QLabel, "generatorIssueHeading").text() == "Library Not Saved"
    assert "✕ Library: add at least one variable" in _issue_lines(tab)
    assert _child(tab, QLabel, "generatorIssueNext").text() == (
        "Fix the listed problems and click Save & Load again."
    )
    assert calls == []


def test_save_lists_variable_without_profile(qtbot, monkeypatch):
    tab = _tab(qtbot)
    calls = _patch_save_dialog(monkeypatch, ("", ""))
    _build_force_x(tab)
    _add_variable(tab, "force_y", "N")
    _click_save(tab)
    assert "✕ force_y: generate at least one profile" in _issue_lines(tab)
    assert calls == []


def test_cancelled_dialog_writes_nothing_and_keeps_status(qtbot, monkeypatch):
    tab = _tab(qtbot)
    _build_force_x(tab)
    before = _child(tab, QLabel, "generatorStatusLabel").text()
    saved = _recorder(tab)
    calls = _patch_save_dialog(monkeypatch, ("", ""))
    _click_save(tab)
    assert len(calls) == 1
    assert saved == []
    assert _child(tab, QLabel, "generatorStatusLabel").text() == before


def test_end_to_end_save_and_load_without_library(qtbot, monkeypatch, tmp_path):
    window, tab, setup = _window(qtbot)
    emitted: list[str] = []
    setup.library_changed.connect(emitted.append)
    window.tabs.setCurrentWidget(tab)
    _build_force_x(tab)
    chosen = tmp_path / "generated_library"
    _patch_save_dialog(monkeypatch, (str(chosen), DIALOG_FILTER))
    _click_save(tab)
    final = tmp_path / "generated_library.zip"
    assert final.exists()
    assert setup.status == STATUS_VALID
    assert emitted == [STATUS_VALID]
    assert _child(tab, QLabel, "generatorStatusLabel").text() == f"Saved to {final} and loaded"
    assert _child(tab, QLabel, "generatorSourceLabel").text() == "Saved as generated_library.zip"
    row = window.findChild(PerturbationsTab).row("force_x")
    assert [row.combo.itemData(i) for i in range(row.combo.count())] == [None, "A"]
    assert window.tabs.currentWidget() is tab


def test_save_shared_library_needs_no_replace_confirmation(qtbot, monkeypatch, tmp_path):
    window, tab, setup = _window(qtbot)
    _load_sample(monkeypatch, setup, tmp_path)
    _build_force_x(tab)
    final = tmp_path / "mine.zip"
    _patch_save_dialog(monkeypatch, (str(final), DIALOG_FILTER))
    monkeypatch.setattr(setup_tab_module, "confirm_replace_generated", lambda *_: False)
    _click_save(tab)
    assert final.exists()
    status = _child(tab, QLabel, "generatorStatusLabel").text()
    assert status == f"Saved to {final} and loaded"
    assert setup.status == STATUS_VALID
    names = [row.variable_name for row in window.findChild(PerturbationsTab).rows()]
    assert len(names) > 1  # the multi-variable sample library is still loaded


def test_accepted_replace_loads_new_library(qtbot, monkeypatch, tmp_path):
    window, tab, setup = _window(qtbot)
    _load_sample(monkeypatch, setup, tmp_path)
    _build_force_x(tab)
    final = tmp_path / "mine.zip"
    _patch_save_dialog(monkeypatch, (str(final), DIALOG_FILTER))
    monkeypatch.setattr(setup_tab_module, "confirm_replace_generated", lambda *_: True)
    _click_save(tab)
    assert _child(tab, QLabel, "generatorStatusLabel").text() == f"Saved to {final} and loaded"
    names = [row.variable_name for row in window.findChild(PerturbationsTab).rows()]
    assert names == ["force_x", "force_y", "elbow_torque"]


def test_appended_suffix_onto_existing_file_asks_to_overwrite(qtbot, monkeypatch, tmp_path):
    tab = _tab(qtbot)
    _build_force_x(tab)
    existing = tmp_path / "taken.zip"
    existing.write_bytes(b"keep me")
    _patch_save_dialog(monkeypatch, (str(tmp_path / "taken"), DIALOG_FILTER))
    asked: list[str] = []

    def decline(_parent, name):
        asked.append(name)
        return False

    monkeypatch.setattr(generator_tab_module, "confirm_overwrite", decline)
    saved = _recorder(tab)
    _click_save(tab)
    assert asked == ["taken.zip"]
    assert existing.read_bytes() == b"keep me"
    assert saved == []


def test_overwrite_confirmation_copy_and_safe_default(qtbot):
    parent = QWidget()
    qtbot.addWidget(parent)
    box, affirm, dismiss = build_overwrite_confirmation(parent, "taken.zip")
    assert box.windowTitle() == "Overwrite file?"
    assert box.text() == "taken.zip already exists. Overwrite it?"
    assert affirm.text() == "Overwrite"
    assert dismiss.text() == "Cancel"
    assert box.defaultButton() is dismiss
    assert box.escapeButton() is dismiss
    assert box.textFormat() == Qt.TextFormat.PlainText
    assert box.icon() == QMessageBox.Icon.Question


def test_write_error_is_listed_and_not_emitted(qtbot, monkeypatch, tmp_path):
    tab = _tab(qtbot)
    _build_force_x(tab)
    line = (
        "X: could not be written (file is in use). "
        "Close any program using the file and try again."
    )

    def boom(draft, path):
        raise LibraryWriteError([line])

    monkeypatch.setattr(generator_tab_module, "write_library_zip", boom)
    _patch_save_dialog(monkeypatch, (str(tmp_path / "x.zip"), DIALOG_FILTER))
    saved = _recorder(tab)
    _click_save(tab)
    assert _child(tab, QLabel, "generatorIssueHeading").text() == "Library Not Saved"
    assert "✕ " + line in _issue_lines(tab)
    assert saved == []


def test_second_save_suggests_previous_path(qtbot, monkeypatch, tmp_path):
    tab = _tab(qtbot)
    assert tab._suggested_save_path().endswith("generated_library.zip")
    _build_force_x(tab)
    calls = _patch_save_dialog(monkeypatch, (str(tmp_path / "one.zip"), DIALOG_FILTER))
    _click_save(tab)
    _click_save(tab)
    assert calls[0][2].endswith("generated_library.zip")
    assert calls[1][2] == str(tmp_path / "one.zip")


def test_show_load_outcome_texts(qtbot):
    tab = _tab(qtbot)
    status = _child(tab, QLabel, "generatorStatusLabel")
    tab.show_load_outcome("p.zip", LOAD_OUTCOME_LOADED)
    assert status.text() == "Saved to p.zip and loaded"
    tab.show_load_outcome("p.zip", LOAD_OUTCOME_DECLINED)
    assert status.text() == "Saved to p.zip (not loaded)"
    tab.show_load_outcome("p.zip", LOAD_OUTCOME_FAILED)
    assert status.text() == "Saved to p.zip, but loading failed. See the Setup tab."


def test_source_has_no_forced_overwrite_option():
    text = (SRC_TABS / "generator_tab.py").read_text(encoding="utf-8")
    assert "DontConfirmOverwrite" not in text
