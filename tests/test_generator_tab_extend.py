"""GEN-01/06: opening a valid library as a locked draft and preserving file profiles."""

from pathlib import Path
import zipfile

import numpy as np
from PySide6.QtWidgets import QFileDialog, QLabel, QLineEdit, QPushButton

import perturbation_ui.widgets.tabs.generator_tab as module
from perturbation_ui.backend.generator import draft as model
from perturbation_ui.backend.generator.writer import write_library_zip
from perturbation_ui.backend.library.loader import load_library_zip
from perturbation_ui.widgets.tabs.generator_tab import GeneratorTab


SAMPLE = Path(__file__).parent.parent / "examples" / "sample_library"


def _sample_zip(tmp_path):
    path = tmp_path / "sample_library.zip"
    with zipfile.ZipFile(path, "w") as archive:
        for member in SAMPLE.iterdir():
            archive.write(member, member.name)
    return path


def _tab(qtbot):
    tab = GeneratorTab()
    qtbot.addWidget(tab)
    return tab


def _child(tab, cls, name):
    widget = tab.findChild(cls, name)
    assert widget is not None
    return widget


def _open(tab, monkeypatch, path):
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(path), ""))
    _child(tab, QPushButton, "openExtendButton").click()


def test_open_sample_inherits_timing_and_profiles(qtbot, tmp_path, monkeypatch):
    tab = _tab(qtbot)
    _open(tab, monkeypatch, _sample_zip(tmp_path))
    assert tab.draft.timing_locked
    assert _child(tab, QLineEdit, "sampleRateEdit").text() == "100"
    assert _child(tab, QLineEdit, "durationEdit").text() == "2.0"
    assert _child(tab, QLineEdit, "durationEdit").isReadOnly()
    assert "Inherited from sample_library.zip" in _child(tab, QLabel, "generatorSettingsNote").text()
    assert tab.draft.variable("elbow_torque").letters == ("A", "C", "D")


def test_open_cancel_keeps_draft(qtbot, monkeypatch):
    tab = _tab(qtbot)
    before = tab.draft
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: ("", ""))
    _child(tab, QPushButton, "openExtendButton").click()
    assert tab.draft is before


def test_invalid_archive_keeps_draft(qtbot, tmp_path, monkeypatch):
    tab = _tab(qtbot)
    path = tmp_path / "bad.zip"
    path.write_bytes(b"bad")
    before = tab.draft
    _open(tab, monkeypatch, path)
    assert tab.draft is before
    assert _child(tab, QLabel, "generatorIssueHeading").text() == "Library Not Opened"


def test_dirty_decline_skips_dialog(qtbot, tmp_path, monkeypatch):
    tab = _tab(qtbot)
    _child(tab, QLineEdit, "variableNameEdit").setText("force_x")
    _child(tab, QPushButton, "addVariableButton").click()
    monkeypatch.setattr(module, "confirm_discard_draft", lambda *args: False)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (_ for _ in ()).throw(AssertionError("dialog opened")))
    _child(tab, QPushButton, "openExtendButton").click()
    assert tab.draft.variable("force_x")


def test_next_free_letter_in_extended_draft(qtbot, tmp_path, monkeypatch):
    tab = _tab(qtbot)
    _open(tab, monkeypatch, _sample_zip(tmp_path))
    names = [v.name for v in tab.draft.variables]
    tab._variable_table.setCurrentCell(names.index("elbow_torque"), 0)
    _child(tab, QPushButton, "generateButton").click()
    assert tab.draft.variable("elbow_torque").letters == ("A", "B", "C", "D")


def test_lossless_timing_extend(qtbot, tmp_path, monkeypatch):
    draft = model.set_timing(model.new_draft(), 1024, 1.953125)
    draft = model.add_variable(draft, "force_x", "N", -20, 20)
    draft, _ = model.add_profile(draft, "force_x", np.zeros(2000), "original")
    path = write_library_zip(draft, tmp_path / "exact.zip")
    tab = _tab(qtbot)
    _open(tab, monkeypatch, path)
    assert _child(tab, QLineEdit, "durationEdit").text() == "1.953125"
    form = tab._form
    form.edit("frequency", "sine").setText("0.512")
    _child(tab, QPushButton, "generateButton").click()
    assert len(tab.draft.variable("force_x").profile("B").values) == 2000


def test_file_profile_confirmation_mentions_original(qtbot, tmp_path, monkeypatch):
    tab = _tab(qtbot)
    _open(tab, monkeypatch, _sample_zip(tmp_path))
    first = tab._selected_variable()
    assert first is not None
    profile = first.profiles[0]
    box, _, _ = module.build_delete_profile_confirmation(tab, profile.letter, first.name, profile.description, True)
    assert "original file is not changed" in box.text()


def test_save_extended_over_original_preserves_file_values(qtbot, tmp_path, monkeypatch):
    path = _sample_zip(tmp_path)
    before_result, before = load_library_zip(path)
    assert before_result.ok and before is not None
    tab = _tab(qtbot)
    _open(tab, monkeypatch, path)
    names = [v.name for v in tab.draft.variables]
    tab._variable_table.setCurrentCell(names.index("elbow_torque"), 0)
    _child(tab, QPushButton, "generateButton").click()
    suggested = []

    def save_dialog(_parent, _title, initial, _filter):
        suggested.append(initial)
        return str(path), ""

    monkeypatch.setattr(QFileDialog, "getSaveFileName", save_dialog)
    _child(tab, QPushButton, "saveLoadButton").click()
    assert suggested == [str(path)]
    result, after = load_library_zip(path)
    assert result.ok and after is not None
    for letter in ("A", "C", "D"):
        assert np.array_equal(before.waveforms[("elbow_torque", letter)], after.waveforms[("elbow_torque", letter)])
    assert ("elbow_torque", "B") in after.waveforms


def test_save_extended_elsewhere_preserves_original_archive(qtbot, tmp_path, monkeypatch):
    original = _sample_zip(tmp_path)
    old_bytes = original.read_bytes()
    tab = _tab(qtbot)
    _open(tab, monkeypatch, original)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(tmp_path / "copy.zip"), ""))
    _child(tab, QPushButton, "saveLoadButton").click()
    assert original.read_bytes() == old_bytes
    assert (tmp_path / "copy.zip").exists()


def test_new_library_after_extend_unlocks_timing(qtbot, tmp_path, monkeypatch):
    tab = _tab(qtbot)
    _open(tab, monkeypatch, _sample_zip(tmp_path))
    _child(tab, QPushButton, "newLibraryButton").click()
    assert not _child(tab, QLineEdit, "sampleRateEdit").isReadOnly()
    assert _child(tab, QLineEdit, "sampleRateEdit").text() == "1000"
