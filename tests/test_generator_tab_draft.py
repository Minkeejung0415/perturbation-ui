"""GEN-01/05: Generator settings and delete-only draft management."""

import numpy as np
from PySide6.QtWidgets import QLabel, QLineEdit, QPushButton

import perturbation_ui.widgets.tabs.generator_tab as module
from perturbation_ui.backend.generator import draft as model
from perturbation_ui.widgets.tabs.generator_tab import GeneratorTab


def _tab(qtbot):
    tab = GeneratorTab()
    qtbot.addWidget(tab)
    return tab


def _child(tab, cls, name):
    widget = tab.findChild(cls, name)
    assert widget is not None
    return widget


def _variable(tab, name="force_x"):
    _child(tab, QLineEdit, "variableNameEdit").setText(name)
    _child(tab, QPushButton, "addVariableButton").click()


def _commit(tab, name, text):
    edit = _child(tab, QLineEdit, name)
    edit.setText(text)
    tab._on_settings_committed("sample_rate" if name == "sampleRateEdit" else "duration")
    return edit


def test_settings_valid_commit(qtbot):
    tab = _tab(qtbot)
    _commit(tab, "sampleRateEdit", "100")
    assert tab.draft.sample_rate_hz == 100
    assert _child(tab, QLabel, "sampleCountLabel").text() == "= 200 samples"


def test_settings_fractional_count(qtbot):
    tab = _tab(qtbot)
    edit = _commit(tab, "durationEdit", "2.0005")
    assert edit.text() == "2.0005"
    assert edit.property("invalid") is True
    assert "2000.5 samples" in _child(tab, QLabel, "generatorSettingsIssues").text()
    assert _child(tab, QLabel, "sampleCountLabel").text().endswith("samples")
    assert tab.draft.duration_s == 2.0


def test_unparsable_settings_restore(qtbot):
    tab = _tab(qtbot)
    edit = _commit(tab, "sampleRateEdit", "abc")
    assert edit.text() == "1000"
    assert "number of hertz" in _child(tab, QLabel, "generatorSettingsHint").text()


def test_profile_locks_and_delete_unlocks(qtbot, monkeypatch):
    tab = _tab(qtbot)
    _variable(tab)
    _child(tab, QPushButton, "generateButton").click()
    assert _child(tab, QLineEdit, "sampleRateEdit").isReadOnly()
    monkeypatch.setattr(module, "confirm_delete_profile", lambda *args: True)
    _child(tab, QPushButton, "deleteProfileButton").click()
    assert not _child(tab, QLineEdit, "sampleRateEdit").isReadOnly()
    assert tab.draft.profile_count == 0


def test_delete_reuses_letter(qtbot, monkeypatch):
    tab = _tab(qtbot)
    _variable(tab)
    generate = _child(tab, QPushButton, "generateButton")
    generate.click()
    generate.click()
    monkeypatch.setattr(module, "confirm_delete_profile", lambda *args: True)
    tab._profile_list.setCurrentRow(0)
    _child(tab, QPushButton, "deleteProfileButton").click()
    generate.click()
    assert tab.draft.variable("force_x").letters == ("A", "B")


def test_new_library_discard_decline(qtbot, monkeypatch):
    tab = _tab(qtbot)
    _variable(tab)
    monkeypatch.setattr(module, "confirm_discard_draft", lambda *args: False)
    _child(tab, QPushButton, "newLibraryButton").click()
    assert len(tab.draft.variables) == 1


def test_new_library_resets(qtbot, monkeypatch):
    tab = _tab(qtbot)
    _variable(tab)
    monkeypatch.setattr(module, "confirm_discard_draft", lambda *args: True)
    _child(tab, QPushButton, "newLibraryButton").click()
    assert tab.draft == model.new_draft()
    assert _child(tab, QLineEdit, "durationEdit").text() == "2.0"


def test_delete_empty_variable_immediate(qtbot):
    tab = _tab(qtbot)
    _variable(tab)
    _child(tab, QPushButton, "deleteVariableButton").click()
    assert not tab.draft.variables


def test_delete_profile_confirmation_defaults_keep(qtbot):
    box, _delete, keep = module.build_delete_profile_confirmation(_tab(qtbot), "A", "force_x", "Sine", False)
    assert box.defaultButton() is keep
    assert box.escapeButton() is keep


def test_capacity_target(qtbot):
    tab = _tab(qtbot)
    draft = model.add_variable(model.new_draft(), "force_x", "")
    for letter in model.PROFILE_LETTERS:
        draft, added = model.add_profile(draft, "force_x", np.ones(2000), "test")
        assert added == letter
    tab._apply_draft(draft)
    assert "all 26 letters used" in _child(tab, QLabel, "generatorTargetLabel").text()
