from pathlib import Path
import zipfile

import numpy as np
import pytest
from PySide6.QtWidgets import QFileDialog, QLineEdit, QPushButton

from perturbation_ui.backend.mock_backend import MockBackend
from perturbation_ui.backend.generator import draft as model
from perturbation_ui.main_window import MainWindow
from perturbation_ui.widgets.tabs.perturbations_tab import PerturbationsTab


@pytest.mark.parametrize("origin", ["setup", "generator"])
def test_shared_library_updates_without_writing(qtbot, tmp_path, monkeypatch, origin):
    path = tmp_path / "library.zip"
    sample = Path(__file__).parents[1] / "examples" / "sample_library"
    with zipfile.ZipFile(path, "w") as archive:
        for member in sample.iterdir():
            archive.write(member, member.name)
    original = path.read_bytes()
    backend = MockBackend()
    window = MainWindow(backend)
    qtbot.addWidget(window)
    generator = window._generator_tab
    setup = window._setup_tab
    if origin == "setup":
        setup.load_path(str(path))
    else:
        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: (str(path), ""))
        generator.findChild(QPushButton, "openExtendButton").click()
    assert generator.draft.source_path == str(path)
    assert setup._path_edit.text() == str(path)
    old = backend.get_waveform("force_x", "A").copy()
    perturbations = window.findChild(PerturbationsTab)
    perturbations._on_profile_activated("force_x", "A")
    generator.findChild(QLineEdit, "variableNameEdit").setText("new_force")
    generator.findChild(QLineEdit, "variableUnitEdit").setText("N")
    generator.findChild(QPushButton, "addVariableButton").click()
    perturbations = window.findChild(PerturbationsTab)
    assert perturbations.row("new_force").combo.count() == 1
    assert perturbations.row("force_x").combo.currentData() == "A"
    assert "new_force" in [v.name for v in backend.get_library_metadata().variables]
    assert "Unsaved changes" in setup._summary_strip.text()
    values = np.zeros(backend.get_library_metadata().sample_count)
    updated, letter = model.add_profile(generator.draft, "new_force", values, "test")
    generator._apply_draft(updated, select_variable="new_force")
    generator._mark_dirty()
    assert perturbations.row("new_force").combo.findData(letter) >= 0
    np.testing.assert_array_equal(backend.get_waveform("new_force", letter), values)
    np.testing.assert_array_equal(backend.get_waveform("force_x", "A"), old)
    assert path.read_bytes() == original
    monkeypatch.setattr("perturbation_ui.widgets.tabs.generator_tab.confirm_discard_draft", lambda *a: True)
    generator.findChild(QPushButton, "newLibraryButton").click()
    assert backend.get_library_metadata() is None
    assert not perturbations.rows()
    assert setup._path_edit.text() == ""


def test_invalid_snapshot_does_not_replace_library():
    backend = MockBackend()
    draft = model.add_variable(model.new_draft(), "force", "N", -1, 1)
    backend.set_working_library(draft)
    previous = backend.get_library_metadata()
    invalid, _ = model.add_profile(draft, "force", np.full(2000, 2.0), "unsafe")
    with pytest.raises(ValueError, match="maximum"):
        backend.set_working_library(invalid)
    assert backend.get_library_metadata() is previous


def test_running_rejects_working_library(monkeypatch):
    backend = MockBackend()
    monkeypatch.setattr(backend, "get_experiment_state", lambda: "RUNNING")
    with pytest.raises(ValueError, match="running"):
        backend.set_working_library(model.new_draft())
