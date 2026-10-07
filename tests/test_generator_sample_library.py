"""Phase 03.2 end to end evidence through MainWindow, Setup, and Schedule."""

from pathlib import Path
import zipfile

import numpy as np
from PySide6.QtWidgets import QComboBox, QFileDialog, QLabel, QLineEdit, QPushButton

import perturbation_ui.widgets.tabs.setup_tab as setup_tab_module
from perturbation_ui.backend.generator import signals
from perturbation_ui.backend.generator.provenance import parse_sidecar
from perturbation_ui.backend.library.loader import load_library_zip
from perturbation_ui.backend.mock_backend import MockBackend
from perturbation_ui.main_window import MainWindow
from perturbation_ui.widgets.tabs.generator_tab import GeneratorTab
from perturbation_ui.widgets.tabs.perturbations_tab import PerturbationsTab
from perturbation_ui.widgets.tabs.schedule_tab import ScheduleTab
from perturbation_ui.widgets.tabs.schedule_table import DURATION_COLUMN
from perturbation_ui.widgets.tabs.setup_tab import STATUS_VALID, SetupTab


SAMPLE = Path(__file__).parent.parent / "examples" / "sample_library"


def _child(parent, cls, name):
    widget = parent.findChild(cls, name)
    assert widget is not None
    return widget


def _window(qtbot):
    window = MainWindow(MockBackend())
    qtbot.addWidget(window)
    tab = window.findChild(GeneratorTab)
    assert tab is not None
    return window, tab, window.findChild(SetupTab)


def _add(tab, name, unit="", lower="", upper=""):
    for field, text in (("variableNameEdit", name), ("variableUnitEdit", unit), ("variableMinEdit", lower), ("variableMaxEdit", upper)):
        _child(tab, QLineEdit, field).setText(text)
    _child(tab, QPushButton, "addVariableButton").click()


def _generate(tab, kind, **params):
    tab._form.set_current_kind(kind)
    for name, value in params.items():
        tab._form.edit(name).setText(str(value))
    before = tab.draft.profile_count
    _child(tab, QPushButton, "generateButton").click()
    assert tab.draft.profile_count == before + 1, _child(tab, QLabel, "generatorIssueList").text()


def _sample_zip(tmp_path):
    path = tmp_path / "sample_library.zip"
    with zipfile.ZipFile(path, "w") as archive:
        for member in SAMPLE.iterdir():
            archive.write(member, member.name)
    return path


def test_five_types_save_load_and_downstream_choices(qtbot, monkeypatch, tmp_path):
    window, tab, setup = _window(qtbot)
    duration = _child(tab, QLineEdit, "durationEdit")
    duration.setText("10.0")
    tab._on_settings_committed("duration")
    _add(tab, "force_x", "N", "-20", "20")
    _generate(tab, "sine", frequency=2, amplitude=5)
    _generate(tab, "svs", f_low=0, f_high=20, amplitude=1.5, seed=11, candidates=10)
    _generate(tab, "square", frequency=1, duty=25, amplitude=2, offset=0.5)
    _add(tab, "angle", "deg")
    _generate(tab, "mvs", frequencies="0.5, 1.0, 2.0", amplitude=3, seed=4, candidates=20)
    _generate(tab, "syncms", sync_dur=2, amplitude=1, seed=9)
    draft = tab.draft
    path = tmp_path / "five_types.zip"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(path), ""))
    _child(tab, QPushButton, "saveLoadButton").click()
    assert setup.status == STATUS_VALID
    result, loaded = load_library_zip(path)
    assert result.ok and loaded is not None
    for variable in draft.variables:
        for profile in variable.profiles:
            assert np.array_equal(profile.values, loaded.waveforms[(variable.name, profile.letter)])
    with zipfile.ZipFile(path) as archive:
        assert len(parse_sidecar(archive.read("generator.yaml"))) == 5
    perturbations = window.findChild(PerturbationsTab)
    assert [perturbations.row("force_x").combo.itemData(i) for i in range(4)] == [None, "A", "B", "C"]
    assert [perturbations.row("angle").combo.itemData(i) for i in range(3)] == [None, "A", "B"]
    schedule = window.findChild(ScheduleTab)
    assert schedule.table_model.metadata is not None
    _child(schedule, QPushButton, "addTrialButton").click()
    _child(schedule, QPushButton, "addStepButton").click()
    duration_edit = schedule.table_view.editor_at(0, DURATION_COLUMN)
    duration_edit.setText("1.0")
    duration_edit.editingFinished.emit()
    for variable, letter in (("force_x", "C"), ("angle", "A")):
        column = next(c for c in range(schedule.table_model.columnCount()) if schedule.table_model.variable_for_column(c) == variable)
        combo = schedule.table_view.editor_at(0, column)
        assert isinstance(combo, QComboBox)
        index = combo.findData(letter)
        assert index >= 0
        combo.setCurrentIndex(index)
        combo.activated.emit(index)
    assert schedule.is_valid()


def test_seeded_types_regenerate_exactly():
    cases = (
        ("svs", {"f_low": "0", "f_high": "20", "order": "4", "amplitude": "1", "seed": "11", "candidates": "5"}),
        ("mvs", {"frequencies": "0.5, 1.0", "amplitude": "1", "seed": "4", "candidates": "5"}),
        ("syncms", {"sync_dur": "2", "amplitude": "1", "seed": "9"}),
    )
    for kind, fields in cases:
        spec, issues = signals.build_spec(kind, fields, "peak")
        assert not issues and spec is not None
        first, issues = signals.generate(spec, 100, 10, variable="v")
        second, repeat_issues = signals.generate(spec, 100, 10, variable="v")
        assert not issues and not repeat_issues
        assert np.array_equal(first.values, second.values)


def test_limit_rejection_adds_no_profile(qtbot):
    _window_widget, tab, _setup = _window(qtbot)
    _add(tab, "force_x", "N", "-20", "20")
    tab._form.edit("amplitude", "sine").setText("30")
    _child(tab, QPushButton, "generateButton").click()
    assert tab.draft.profile_count == 0
    assert "exceeds max_value" in _child(tab, QLabel, "generatorIssueList").text()


def test_off_bin_rejection_adds_no_profile(qtbot):
    _window_widget, tab, _setup = _window(qtbot)
    _add(tab, "angle", "deg")
    tab._form.set_current_kind("mvs")
    tab._form.edit("frequencies").setText("0.55")
    tab._form.edit("candidates").setText("2")
    _child(tab, QPushButton, "generateButton").click()
    assert tab.draft.profile_count == 0
    assert "not a multiple" in _child(tab, QLabel, "generatorIssueList").text()


def test_sample_extend_save_over_original(qtbot, monkeypatch, tmp_path):
    window, tab, setup = _window(qtbot)
    path = _sample_zip(tmp_path)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(path), ""))
    _child(setup, QPushButton, "openLibraryButton").click()
    _child(setup, QPushButton, "loadValidateButton").click()
    assert setup.status == STATUS_VALID
    result, before = load_library_zip(path)
    assert result.ok and before is not None
    _child(tab, QPushButton, "openExtendButton").click()
    names = [v.name for v in tab.draft.variables]
    tab._variable_table.setCurrentCell(names.index("elbow_torque"), 0)
    _generate(tab, "mvs", frequencies="0.5, 1.0", amplitude=1, seed=7, candidates=5)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(path), ""))
    monkeypatch.setattr(setup_tab_module, "confirm_replace_generated", lambda *args: True)
    _child(tab, QPushButton, "saveLoadButton").click()
    assert setup.status == STATUS_VALID
    result, after = load_library_zip(path)
    assert result.ok and after is not None
    assert ("elbow_torque", "B") in after.waveforms
    for letter in ("A", "C", "D"):
        assert np.array_equal(before.waveforms[("elbow_torque", letter)], after.waveforms[("elbow_torque", letter)])


def test_empty_generator_does_not_change_loaded_library(qtbot, monkeypatch, tmp_path):
    _window_widget, tab, setup = _window(qtbot)
    path = _sample_zip(tmp_path)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(path), ""))
    _child(setup, QPushButton, "openLibraryButton").click()
    _child(setup, QPushButton, "loadValidateButton").click()
    assert setup.status == STATUS_VALID
    _child(tab, QPushButton, "openExtendButton").click()
    assert setup.status == STATUS_VALID
    assert tab.draft.timing_locked
