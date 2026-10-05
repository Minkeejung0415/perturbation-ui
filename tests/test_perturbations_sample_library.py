"""Automated evidence for the 03-VALIDATION manual checks over the real sample library.

Covers PERT-01..05, D-03 (per-variable profile subsets), D-07 (declared limit
lines), D-09 (reset on library change), D-13/D-14 (profile A flat trace vs None).
The sample folder is zipped into tmp_path (no committed archives), loaded through
the real MainWindow + MockBackend, and every preview is compared with the CSV
column parsed independently with the csv module.
"""

from __future__ import annotations

import csv
import zipfile
from pathlib import Path

import numpy as np
import pytest
import yaml
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog, QLabel, QPushButton

from perturbation_ui.backend.mock_backend import MockBackend
from perturbation_ui.main_window import MainWindow
from perturbation_ui.widgets.tabs.perturbations_tab import PerturbationsTab
from perturbation_ui.widgets.tabs.setup_tab import SetupTab

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "examples" / "sample_library"
MANIFEST = yaml.safe_load((SAMPLE_DIR / "manifest.yaml").read_text(encoding="utf-8"))
TOP_PROFILES = list(MANIFEST["profiles"])


def _zip_sample(dest: Path, prefix: str = "") -> Path:
    files = sorted(p for p in SAMPLE_DIR.iterdir() if p.is_file())
    assert files, f"no sample library files found in {SAMPLE_DIR}"
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in files:
            zf.write(path, arcname=prefix + path.name)
    return dest


def _csv_column(file_name: str, profile: str) -> np.ndarray:
    with (SAMPLE_DIR / file_name).open(newline="", encoding="utf-8") as fh:
        return np.array([float(r[profile]) for r in csv.DictReader(fh)])


def _variable_profiles(var: dict) -> list[str]:
    return list(var.get("profiles", TOP_PROFILES))


def _child(widget, cls, name):
    found = widget.findChild(cls, name)
    assert found is not None, f"missing {cls.__name__} #{name}"
    return found


def _activate(row, profile):
    row.combo.setCurrentIndex(row.combo.findData(profile))
    row.combo.activated.emit(row.combo.currentIndex())


@pytest.fixture
def loaded(qtbot, monkeypatch, tmp_path):
    archive = _zip_sample(tmp_path / "sample_library.zip")
    monkeypatch.setattr(
        QFileDialog, "getOpenFileName", lambda *a, **k: (str(archive), "Perturbation library (*.zip)")
    )
    window = MainWindow(MockBackend())
    qtbot.addWidget(window)
    window.show()
    setup = window.findChild(SetupTab)
    tab = window.findChild(PerturbationsTab)
    _child(setup, QPushButton, "openLibraryButton").click()
    load_button = _child(setup, QPushButton, "loadValidateButton")
    load_button.click()
    assert tab.selection_model is not None, "sample library failed to load"
    return window, setup, tab, load_button


def test_every_offered_pair_matches_csv_exactly(loaded):
    _, _, tab, _ = loaded
    for var in MANIFEST["variables"]:
        row = tab.row(var["name"])
        for profile in _variable_profiles(var):
            _activate(row, profile)
            expected = _csv_column(var["file"], profile)
            assert np.array_equal(row.mini_waveform(), expected), (var["name"], profile)
            assert tab.detail_panel.displayed_waveform() is not None
            assert np.array_equal(tab.detail_panel.displayed_waveform(), expected), (
                var["name"],
                profile,
            )


def test_combo_offers_manifest_profiles_per_variable(loaded):
    _, _, tab, _ = loaded
    for var in MANIFEST["variables"]:
        combo = tab.row(var["name"]).combo
        texts = [combo.itemText(i) for i in range(combo.count())]
        assert texts == ["None", *_variable_profiles(var)], var["name"]
    elbow = tab.row("elbow_torque").combo
    assert [elbow.itemText(i) for i in range(elbow.count())] == ["None", "A", "C", "D"]


def test_limit_lines_follow_declared_limits(qtbot, loaded):
    _, _, tab, _ = loaded
    expected = {"force_y": (), "force_x": (-20.0, 20.0), "elbow_torque": (-15.0, 15.0)}
    for name, limits in expected.items():
        _activate(tab.row(name), "A")
        qtbot.mouseClick(tab.row(name), Qt.MouseButton.LeftButton)
        assert tab.focused_variable() == name
        lines = tab.detail_panel.limit_lines()
        assert tuple(sorted(float(l.value()) for l in lines)) == limits, name


def test_header_metadata_for_force_x_profile_c(loaded):
    _, _, tab, _ = loaded
    _activate(tab.row("force_x"), "C")
    assert (
        tab.detail_panel.header_text()
        == "force_x · profile C · N · 100 Hz · 2.0 s · 200 samples"
    )


def test_profile_a_flat_trace_distinct_from_none(loaded):
    _, _, tab, _ = loaded
    _activate(tab.row("force_y"), "A")
    stats = _child(tab.detail_panel, QLabel, "detailStats")
    assert stats.text() == "min 0.00 N · max 0.00 N · |peak| 0.00 N"
    shown = tab.detail_panel.displayed_waveform()
    assert shown is not None and not shown.any() and shown.shape == (200,)

    _activate(tab.row("force_y"), None)
    assert tab.detail_panel.displayed_waveform() is None
    assert tab.row("force_y").mini_waveform() is None
    none_label = _child(tab.row("force_y"), QLabel, "miniNoPerturbation")
    assert none_label.text() == "No perturbation"
    assert none_label.isVisibleTo(tab.row("force_y"))


def test_reload_resets_selections_and_focus(loaded):
    _, _, tab, load_button = loaded
    _activate(tab.row("force_x"), "C")
    _activate(tab.row("elbow_torque"), "D")

    load_button.click()  # Reload / Validate Again

    assert tab.selection_model is not None
    for var in MANIFEST["variables"]:
        assert tab.selection_model.get(var["name"]) is None
        assert tab.row(var["name"]).combo.currentText() == "None"
    assert tab.focused_variable() == "force_x"
