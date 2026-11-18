"""GEN-02..04: all five typed signal pages and strict backend field feedback."""

from PySide6.QtWidgets import QComboBox, QLabel, QLineEdit, QPushButton

from perturbation_ui.widgets.tabs.generator_form import SignalForm
from perturbation_ui.widgets.tabs.generator_tab import GeneratorTab


def test_signal_order(qtbot):
    form = SignalForm()
    qtbot.addWidget(form)
    combo = form.findChild(QComboBox, "signalTypeCombo")
    assert [combo.itemData(i) for i in range(combo.count())] == ["sine", "svs", "mvs", "square"]


def test_svs_defaults(qtbot):
    form = SignalForm()
    qtbot.addWidget(form)
    assert form.edit("f_low", "svs").text() == "0"
    assert form.edit("f_high", "svs").text() == "20.0"
    assert form.edit("order", "svs").text() == "4"
    assert form.edit("candidates", "svs").text() == "100"


def test_mvs_defaults_and_hint(qtbot):
    form = SignalForm()
    qtbot.addWidget(form)
    form.set_context("N", 1000, 2)
    form.set_current_kind("mvs")
    assert form.edit("frequencies").text() == "0.5, 1.0, 2.0"
    assert form.edit("candidates").text() == "1000"
    assert "multiple of 0.5 Hz" in form.findChild(QLabel, "signalHint").text()
    form.set_context("N", 100, 4)
    assert "multiple of 0.25 Hz" in form.findChild(QLabel, "signalHint").text()


def test_square_defaults(qtbot):
    form = SignalForm()
    qtbot.addWidget(form)
    assert form.edit("duty", "square").text() == "50"
    assert form.edit("offset", "square").text() == "0.0"
    form.set_current_kind("square")
    assert form.amplitude_mode() is None


def test_syncms_defaults(qtbot):
    form = SignalForm(synchronization=True)
    qtbot.addWidget(form)
    form.set_current_kind("syncms")
    assert form.edit("sync_dur").text() == "2.0"
    assert "duration must be longer" in form.findChild(QLabel, "signalHint").text()


def test_form_preserves_typed_values_across_pages(qtbot):
    form = SignalForm()
    qtbot.addWidget(form)
    form.edit("frequency", "sine").setText("7.5")
    form.set_current_kind("svs")
    form.set_current_kind("sine")
    assert form.edit("frequency").text() == "7.5"


def test_mvs_invalid_frequency_marks_edit(qtbot):
    tab = GeneratorTab()
    qtbot.addWidget(tab)
    tab.findChild(QLineEdit, "variableNameEdit").setText("force_x")
    tab.findChild(QPushButton, "addVariableButton").click()
    tab._form.set_current_kind("mvs")
    tab._form.edit("frequencies").setText("3.3")
    tab._form.edit("candidates").setText("2")
    tab.findChild(QPushButton, "generateButton").click()
    assert tab._form.edit("frequencies").property("invalid") is True
    assert "not a multiple" in tab.findChild(QLabel, "generatorIssueList").text()


def _tab_with_variable(qtbot):
    tab = GeneratorTab()
    qtbot.addWidget(tab)
    tab.findChild(QLineEdit, "variableNameEdit").setText("force_x")
    tab.findChild(QLineEdit, "variableUnitEdit").setText("N")
    tab.findChild(QPushButton, "addVariableButton").click()
    return tab


def test_seed_placeholder_and_tooltip(qtbot):
    form = SignalForm()
    qtbot.addWidget(form)
    for kind in ("svs", "mvs"):
        seed = form.edit("seed", kind)
        assert seed.placeholderText() == "Random"
        assert "recorded" in seed.toolTip()


def test_svs_candidate_tooltip(qtbot):
    form = SignalForm()
    qtbot.addWidget(form)
    assert "highest RMS" in form.edit("candidates", "svs").toolTip()


def test_mvs_candidate_tooltip(qtbot):
    form = SignalForm()
    qtbot.addWidget(form)
    assert "lowest crest factor" in form.edit("candidates", "mvs").toolTip()


def test_square_has_no_amplitude_mode(qtbot):
    form = SignalForm()
    qtbot.addWidget(form)
    form.set_current_kind("square")
    assert form.amplitude_mode() is None


def test_svs_invalid_low_cutoff_marks_only_low(qtbot):
    tab = _tab_with_variable(qtbot)
    tab._form.set_current_kind("svs")
    tab._form.edit("f_low").setText("30")
    tab._form.edit("candidates").setText("2")
    tab.findChild(QPushButton, "generateButton").click()
    assert tab._form.edit("f_low").property("invalid") is True
    assert tab._form.edit("f_high").property("invalid") is False


def test_square_invalid_duty_marks_edit(qtbot):
    tab = _tab_with_variable(qtbot)
    tab._form.set_current_kind("square")
    tab._form.edit("duty").setText("100")
    tab.findChild(QPushButton, "generateButton").click()
    assert tab._form.edit("duty").property("invalid") is True
    assert "less than 100" in tab.findChild(QLabel, "generatorIssueList").text()


def test_syncms_default_requires_longer_duration(qtbot, loaded_stub_backend):
    from perturbation_ui.widgets.tabs.synchronization_tab import SynchronizationTab
    from perturbation_ui.backend.experiment.dto import compute_run_controls
    from perturbation_ui.backend.experiment.state import ExperimentState
    loaded_stub_backend.run_controls = compute_run_controls(ExperimentState.READY, library_present=True, has_attempts=False)
    tab = SynchronizationTab(loaded_stub_backend)
    qtbot.addWidget(tab)
    tab.duration.setText("2")
    tab.apply()
    assert loaded_stub_backend.get_synchronization() is None
    assert "must be longer" in tab.status.text()


def test_syncms_generates_without_perturbation_profiles(qtbot, loaded_stub_backend):
    from perturbation_ui.widgets.tabs.synchronization_tab import SynchronizationTab
    from perturbation_ui.backend.experiment.dto import compute_run_controls
    from perturbation_ui.backend.experiment.state import ExperimentState
    loaded_stub_backend.run_controls = compute_run_controls(ExperimentState.READY, library_present=True, has_attempts=False)
    tab = SynchronizationTab(loaded_stub_backend)
    qtbot.addWidget(tab)
    tab.form.edit("seed").setText("7")
    before = loaded_stub_backend.get_library_metadata()
    tab.apply()
    assert loaded_stub_backend.get_synchronization() is not None
    assert loaded_stub_backend.get_library_metadata() is before
