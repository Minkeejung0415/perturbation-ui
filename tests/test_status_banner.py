"""Field-by-field contract tests for StatusBanner (Plan 01-03).

Covers all five backend-driven fields (hardware, controller, recording,
experiment, trial). ABORT control contract tests are appended by Task 2.
"""

from __future__ import annotations

import pathlib

from perturbation_ui.backend.mock_backend import MockBackend
from perturbation_ui.widgets.status_banner import StatusBanner

SOURCE_PATH = pathlib.Path(__file__).parent.parent / "src" / "perturbation_ui" / "widgets" / "status_banner.py"

FIELD_CAPTIONS = {
    "hardware": "Hardware:",
    "controller": "Controller:",
    "recording": "Recording:",
    "experiment": "Experiment:",
    "trial": "Trial:",
}


def test_all_five_captions_present(qtbot):
    from PySide6.QtWidgets import QLabel

    banner = StatusBanner(MockBackend())
    qtbot.addWidget(banner)

    for key, caption_text in FIELD_CAPTIONS.items():
        label = banner.findChild(QLabel, f"{key}Caption")
        assert label is not None, f"missing caption label for {key}"
        assert label.text() == caption_text


def test_mock_backend_values_rendered(qtbot):
    banner = StatusBanner(MockBackend())
    qtbot.addWidget(banner)

    assert banner._value_labels["hardware"].text() == "N/A (mock)"
    assert banner._value_labels["controller"].text() == "N/A (mock)"
    assert banner._value_labels["recording"].text() == "NOT RECORDING"
    assert banner._value_labels["experiment"].text() == "IDLE"
    assert banner._value_labels["trial"].text() == "—"


def test_stub_backend_values_rendered(qtbot, stub_backend):
    banner = StatusBanner(stub_backend)
    qtbot.addWidget(banner)

    assert banner._value_labels["hardware"].text() == "CONNECTED"
    assert banner._value_labels["controller"].text() == "ACTIVE"
    assert banner._value_labels["recording"].text() == "RECORDING"
    assert banner._value_labels["experiment"].text() == "RUNNING"
    assert banner._value_labels["trial"].text() == "7"


def test_refresh_picks_up_backend_changes(qtbot, stub_backend):
    banner = StatusBanner(stub_backend)
    qtbot.addWidget(banner)

    stub_backend.experiment_state = "ABORTED"
    stub_backend.trial_number = 12
    banner.refresh_from_backend()

    assert banner._value_labels["experiment"].text() == "ABORTED"
    assert banner._value_labels["trial"].text() == "12"


def test_trial_zero_is_rendered_as_zero(qtbot, stub_backend):
    stub_backend.trial_number = 0
    banner = StatusBanner(stub_backend)
    qtbot.addWidget(banner)

    assert banner._value_labels["trial"].text() == "0"


def test_no_literal_state_strings_in_widget_source():
    source = SOURCE_PATH.read_text()
    forbidden = ["IDLE", "RUNNING", "N/A (mock)", "NOT RECORDING"]
    found = [token for token in forbidden if token in source]
    assert not found, f"status_banner.py must not hardcode backend state strings: {found}"


def test_abort_button_contract(qtbot):
    banner = StatusBanner(MockBackend())
    qtbot.addWidget(banner)

    assert banner.abort_button.objectName() == "abortButton"
    assert banner.abort_button.text() == "ABORT"
    assert banner.abort_button.isEnabled() is False
    tooltip = banner.abort_button.toolTip()
    assert tooltip
    assert "inactive" in tooltip.lower()


def test_abort_label_is_not_estop(qtbot):
    banner = StatusBanner(MockBackend())
    qtbot.addWidget(banner)

    combined = f"{banner.abort_button.text()} {banner.abort_button.toolTip()}".lower()
    assert "e-stop" not in combined
    assert "estop" not in combined
    assert "emergency" not in combined


def test_abort_is_rightmost_and_prominent(qtbot):
    banner = StatusBanner(MockBackend())
    qtbot.addWidget(banner)

    layout = banner.layout()
    last_item = layout.itemAt(layout.count() - 1)
    assert last_item.widget() is banner.abort_button
    assert banner.abort_button.minimumWidth() >= 120


def test_enabling_abort_does_not_move_layout(qtbot):
    banner = StatusBanner(MockBackend())
    qtbot.addWidget(banner)
    banner.show()
    qtbot.waitExposed(banner)

    captured = {"abort": banner.abort_button.geometry()}
    for key, label in banner._value_labels.items():
        captured[key] = label.geometry()

    banner.abort_button.setEnabled(True)
    banner.layout().activate()

    assert banner.abort_button.geometry() == captured["abort"]
    for key, label in banner._value_labels.items():
        assert label.geometry() == captured[key]


# --- Phase 5: live ABORT (D-12, STATE-06) and experiment-state tint (D-19) ----------

ABORT_ENABLED_TOOLTIP = (
    "Stop the current trial now. The output is set to zero and the other trials are kept."
)
ABORT_DISABLED_TOOLTIP = "ABORT is inactive: no trial is armed or running"


def _controls(state):
    from perturbation_ui.backend.experiment.dto import compute_run_controls

    return compute_run_controls(state, library_present=True, has_attempts=False)


def _shown(qtbot, backend):
    banner = StatusBanner(backend)
    qtbot.addWidget(banner)
    banner.show()
    qtbot.waitExposed(banner)
    return banner


def test_abort_enabled_follows_run_controls(qtbot, stub_backend):
    from perturbation_ui.backend.experiment.state import ExperimentState

    stub_backend.run_controls = _controls(ExperimentState.RUNNING)
    banner = StatusBanner(stub_backend)
    qtbot.addWidget(banner)
    assert banner.abort_button.isEnabled()
    assert banner.abort_button.toolTip() == ABORT_ENABLED_TOOLTIP

    stub_backend.run_controls = _controls(ExperimentState.COMPLETE)
    banner.refresh_from_backend()
    assert not banner.abort_button.isEnabled()
    assert banner.abort_button.toolTip() == ABORT_DISABLED_TOOLTIP


def test_abort_click_calls_backend_and_refreshes(qtbot, stub_backend):
    from PySide6.QtCore import Qt

    from perturbation_ui.backend.experiment.state import ExperimentState

    stub_backend.run_controls = _controls(ExperimentState.RUNNING)
    original_abort = stub_backend.abort

    def abort():
        stub_backend.experiment_state = "ABORTED"
        stub_backend.run_controls = _controls(ExperimentState.ABORTED)
        return original_abort()

    stub_backend.abort = abort
    banner = _shown(qtbot, stub_backend)
    qtbot.mouseClick(banner.abort_button, Qt.MouseButton.LeftButton)

    assert stub_backend.abort_calls == 1
    assert banner._value_labels["experiment"].text() == "ABORTED"
    assert banner._value_labels["experiment"].property("state") == "aborted"
    assert not banner.abort_button.isEnabled()


def test_abort_click_with_mock_backend(qtbot, fake_clock, sample_library_zip, schedule_factory):
    from PySide6.QtCore import Qt

    backend = MockBackend(clock=fake_clock)
    assert backend.load_library(str(sample_library_zip)).ok
    names = [v.name for v in backend.get_library_metadata().variables]
    assert backend.arm_trial(schedule_factory(names, rest_s=1.0), 1).ok
    banner = _shown(qtbot, backend)
    assert banner._value_labels["experiment"].text() == "ARMED"
    assert banner.abort_button.isEnabled()

    qtbot.mouseClick(banner.abort_button, Qt.MouseButton.LeftButton)

    assert banner._value_labels["experiment"].text() == "ABORTED"
    assert not banner.abort_button.isEnabled()
    assert banner.abort_button.toolTip() == ABORT_DISABLED_TOOLTIP


def test_experiment_value_state_property(qtbot, stub_backend):
    idle = StatusBanner(MockBackend())
    qtbot.addWidget(idle)
    assert idle._value_labels["experiment"].property("state") == "idle"

    running = StatusBanner(stub_backend)
    qtbot.addWidget(running)
    assert running._value_labels["experiment"].property("state") == "running"


def test_experiment_value_has_state_tints(qtbot):
    banner = StatusBanner(MockBackend())
    qtbot.addWidget(banner)
    sheet = banner._value_labels["experiment"].styleSheet()
    for state in ("idle", "ready", "armed", "running", "complete", "aborted", "error"):
        assert f'QLabel#experimentValue[state="{state}"]' in sheet
    for key in ("hardware", "controller", "recording", "trial"):
        assert "[state=" not in banner._value_labels[key].styleSheet()


def test_abort_size_unchanged_when_enabled(qtbot, stub_backend):
    from perturbation_ui.backend.experiment.state import ExperimentState

    stub_backend.run_controls = _controls(ExperimentState.READY)
    banner = _shown(qtbot, stub_backend)
    disabled = (banner.abort_button.sizeHint(), banner.abort_button.size())
    geometry = banner.abort_button.geometry()

    stub_backend.run_controls = _controls(ExperimentState.RUNNING)
    banner.refresh_from_backend()
    banner.layout().activate()

    assert banner.abort_button.isEnabled()
    assert (banner.abort_button.sizeHint(), banner.abort_button.size()) == disabled
    assert banner.abort_button.geometry() == geometry
