"""Smoke tests for the Phase 5 manual-check launcher (scripts/human_check_phase5.py, D-18).

The script lives outside src/ and is loaded with ``runpy.run_path`` under a
non-``__main__`` name, so its ``main()`` (which would start a Qt event loop)
never runs here.
"""

from __future__ import annotations

import runpy
from pathlib import Path

from perturbation_ui.backend.experiment.state import ExperimentState
from perturbation_ui.backend.mock_backend import MockBackend
from perturbation_ui.main_window import MainWindow

S = ExperimentState
SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "human_check_phase5.py"
FAULT_REASON = "simulated fault (human check)"
REST_S = 0.5


def _load_script() -> dict:
    assert SCRIPT.is_file(), f"manual-check launcher missing: {SCRIPT}"
    return runpy.run_path(str(SCRIPT), run_name="human_check_phase5")


def _launch(qtbot, script, clock):
    window, backend = script["build_window"](clock=clock)
    qtbot.addWidget(window)
    return window, backend


def test_build_window_preloads_sample_library(qtbot, fake_clock):
    window, backend = _launch(qtbot, _load_script(), fake_clock)
    assert isinstance(window, MainWindow)
    assert isinstance(backend, MockBackend)
    assert backend.get_experiment_state() is S.READY
    assert window._setup_tab.status == "VALID"


def test_fault_helper_only_acts_when_running(qtbot, schedule_factory, fake_clock):
    script = _load_script()
    _, backend = _launch(qtbot, script, fake_clock)
    maybe_inject_fault = script["maybe_inject_fault"]
    names = [v.name for v in backend.get_library_metadata().variables]
    schedule = schedule_factory(names, steps=1, step_s=2.0, rest_s=REST_S, profile="B")

    assert maybe_inject_fault(backend, after_s=1.0) is False
    assert backend.get_experiment_state() is S.READY

    assert backend.arm_trial(schedule).ok
    assert maybe_inject_fault(backend, after_s=1.0) is False
    assert backend.get_experiment_state() is S.ARMED

    fake_clock.advance(REST_S)
    backend.advance()
    assert backend.get_experiment_state() is S.RUNNING
    fake_clock.advance(0.4)
    backend.advance()
    assert backend.get_run_progress().elapsed_s < 1.0
    assert maybe_inject_fault(backend, after_s=1.0) is False
    assert backend.get_experiment_state() is S.RUNNING

    fake_clock.advance(0.7)
    backend.advance()
    assert backend.get_run_progress().elapsed_s >= 1.0
    assert maybe_inject_fault(backend, after_s=1.0) is True
    assert backend.get_experiment_state() is S.ERROR
    assert backend.get_session_records()[-1].error_reason == FAULT_REASON

    assert maybe_inject_fault(backend, after_s=1.0) is False
    assert backend.get_experiment_state() is S.ERROR


def test_parse_args():
    parse_args = _load_script()["parse_args"]
    assert parse_args([]).fault_after is None
    assert parse_args(["--fault-after", "1.5"]).fault_after == 1.5
