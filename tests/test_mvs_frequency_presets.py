import numpy as np
import pytest
from PySide6.QtWidgets import QComboBox, QLineEdit, QPushButton, QLabel

from perturbation_ui.backend.generator.frequency_presets import frequency_preset
from perturbation_ui.backend.generator.validation import validate_mvs
from perturbation_ui.widgets.tabs.generator_form import SignalForm


def test_linear_and_log_spacing():
    assert frequency_preset("linear", "1", "9", "5", 100, 2) == (1, 3, 5, 7, 9)
    assert frequency_preset("log", "0.5", "8", "5", 100, 2) == (0.5, 1, 2, 4, 8)


def test_approximate_log_uses_valid_bins():
    values = frequency_preset("log", "1", "20", "8", 100, 3)
    assert len(values) == 8
    assert not validate_mvs(values, 1, 100, 3)
    ideal = np.geomspace(1, 20, 8)
    assert np.max(np.abs(np.array(values) - ideal)) <= 1 / 6


@pytest.mark.parametrize("spacing", ["linear", "log"])
def test_default_presets(spacing):
    values = frequency_preset(spacing, "0.5", "20", "6", 1000, 2)
    assert len(values) == 6
    assert not validate_mvs(values, 1, 1000, 2)


@pytest.mark.parametrize("start,stop,count,rate,duration", [
    ("0", "20", "10", 100, 2), ("10", "1", "10", 100, 2),
    ("nan", "20", "10", 100, 2), ("1", "inf", "10", 100, 2),
    ("1", "20", "2.5", 100, 2), ("1", "20", "10001", 100, 2),
    ("1", "50", "10", 100, 2), ("1", "20", "10", None, 2),
    ("1", "20", "10", 100, 0), ("1", "2", "10", 100, 1),
    ("0.01", "2", "2", 100, 1), ("1", "49.9", "2", 100, 1),
])
def test_invalid_presets(start, stop, count, rate, duration):
    with pytest.raises(ValueError):
        frequency_preset("log", start, stop, count, rate, duration)


def test_apply_presets_and_keep_custom_list(qtbot):
    form = SignalForm()
    qtbot.addWidget(form)
    form.set_current_kind("mvs")
    form.set_context("N", 100, 2)
    combo = form.findChild(QComboBox, "mvsSpacingCombo")
    assert combo.currentData() == "linear"
    for name, value in (("Start", "0.5"), ("Stop", "8"), ("Count", "5")):
        form.findChild(QLineEdit, "mvsPreset" + name).setText(value)
    combo.setCurrentIndex(combo.findData("log"))
    form.findChild(QPushButton, "mvsApplyPreset").click()
    spec, issues = form.build_spec()
    assert not issues
    assert spec.frequencies_hz == (0.5, 1, 2, 4, 8)
    form.edit("frequencies").setText("1, 3, 7")
    assert form.build_spec()[0].frequencies_hz == (1, 3, 7)
    form.findChild(QLineEdit, "mvsPresetCount").setText("100")
    form.findChild(QPushButton, "mvsApplyPreset").click()
    assert form.edit("frequencies").text() == "1, 3, 7"
    assert "same duration bin" in form.findChild(QLabel, "mvsPresetStatus").text()


def test_duration_change_requires_revalidation(qtbot):
    form = SignalForm()
    qtbot.addWidget(form)
    form.set_current_kind("mvs")
    form.set_context("N", 100, 2)
    form.findChild(QPushButton, "mvsApplyPreset").click()
    values = form.build_spec()[0].frequencies_hz
    form.set_context("N", 100, 1)
    assert form.build_spec()[0].frequencies_hz == values
    assert validate_mvs(values, 1, 100, 1)
