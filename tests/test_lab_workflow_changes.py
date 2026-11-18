"""Regression evidence for the 2026-10-14 lab workflow requirements."""
from dataclasses import replace

import numpy as np
import pytest
from PySide6.QtWidgets import QPushButton

from perturbation_ui.backend.experiment.state import ExperimentState as S
from perturbation_ui.backend.generator.draft import add_profile, add_variable, new_draft, update_variable
from perturbation_ui.backend.generator.signals import SyncMsSpec
from perturbation_ui.backend.mock_backend import MockBackend
from perturbation_ui.widgets.tabs.generator_tab import GeneratorTab
from perturbation_ui.widgets.tabs.generator_form import SignalForm
from perturbation_ui.widgets.tabs.schedule_run_strip import ScheduleRunStrip, build_arm_confirmation
from perturbation_ui.widgets.tabs.synchronization_tab import SynchronizationTab


@pytest.fixture
def backend(fake_clock, sample_library_zip):
    b = MockBackend(fake_clock)
    assert b.load_library(str(sample_library_zip)).ok
    return b


def schedule_for(b, factory, **kwargs):
    return factory([v.name for v in b.get_library_metadata().variables], **kwargs)


def test_one_arm_counts_down_and_runs_all_trials_locked(backend, fake_clock, schedule_factory):
    schedule = schedule_for(backend, schedule_factory, trials=3, rest_s=1, step_s=.5, profile="B")
    assert backend.arm_schedule(schedule).ok
    assert backend.get_run_progress().startup_remaining_s == 3
    fake_clock.advance(2.9)
    backend.advance()
    assert backend.get_experiment_state() == S.ARMED
    assert all(v == 0 for v in backend.commanded_output().values())
    fake_clock.advance(1.1)
    backend.advance()
    assert backend.get_experiment_state() == S.RUNNING
    for trial in (1, 2, 3):
        assert backend.get_trial_number() == trial
        assert not backend.get_run_controls().can_change_library
        assert backend.get_run_controls().can_abort
        fake_clock.advance(.5)
        backend.advance()
        assert len(backend.get_session_records()) == trial
        if trial < 3:
            assert backend.get_experiment_state() == S.RUNNING
            assert backend.get_run_progress().rest_remaining_s == 1
            assert all(v == 0 for v in backend.commanded_output().values())
            fake_clock.advance(1)
            backend.advance()
    assert backend.get_experiment_state() == S.COMPLETE
    assert [r.trial_index for r in backend.get_session_records()] == [1, 2, 3]


@pytest.mark.parametrize("stop", ["abort", "inject_fault"])
def test_stop_between_trials_cancels_remaining_sequence(backend, fake_clock, schedule_factory, stop):
    schedule = schedule_for(backend, schedule_factory, trials=3, step_s=.5)
    assert backend.arm_schedule(schedule).ok
    fake_clock.advance(3)
    backend.advance()
    fake_clock.advance(.5)
    backend.advance()
    assert backend.get_trial_number() == 2
    assert getattr(backend, stop)()
    fake_clock.advance(100)
    backend.advance()
    assert len(backend.get_session_records()) == 2
    assert backend.get_session_records()[-1].samples_played == 0
    assert backend.acknowledge()
    backend.advance()
    assert backend.get_experiment_state() == S.READY
    assert all(v == 0 for v in backend.commanded_output().values())


def test_disarm_during_three_seconds_prevents_run(backend, fake_clock, schedule_factory):
    assert backend.arm_schedule(schedule_for(backend, schedule_factory, trials=2)).ok
    assert backend.disarm()
    fake_clock.advance(100)
    backend.advance()
    assert backend.get_experiment_state() == S.READY
    assert not backend.get_session_records()


def test_sync_is_separate_and_zero_on_abort(backend, fake_clock, schedule_factory):
    backend.set_synchronization(SyncMsSpec(.1, 1, seed=7))
    schedule = schedule_for(backend, schedule_factory, trials=2, step_s=1)
    assert backend.arm_schedule(schedule).ok
    assert backend.synchronization_output() == 0
    fake_clock.advance(3)
    backend.advance()
    assert backend.synchronization_output() != 0
    assert "SyncMs" not in backend.commanded_output()
    assert backend.abort()
    assert backend.synchronization_output() == 0
    plan = backend.get_session_records()[0].plan
    assert plan.synchronization is not None
    assert not plan.synchronization.flags.writeable
    assert "SyncMs" not in plan.samples


def test_invalid_sync_trial_refuses_whole_schedule(backend, schedule_factory):
    backend.set_synchronization(SyncMsSpec(1, 1, seed=7))
    result = backend.arm_schedule(schedule_for(backend, schedule_factory, trials=2, step_s=.5))
    assert not result.ok
    assert {i.trial for i in result.issues} == {1, 2}
    assert backend.get_experiment_state() == S.READY


def test_sync_not_in_perturbation_form(qtbot):
    form = SignalForm()
    qtbot.addWidget(form)
    with pytest.raises(ValueError):
        form.set_current_kind("syncms")


def test_sync_tab_preview_and_lock(qtbot, backend, schedule_factory):
    tab = SynchronizationTab(backend)
    qtbot.addWidget(tab)
    tab.form.edit("sync_dur").setText("0.1")
    tab.duration.setText("1")
    tab.apply()
    assert backend.get_synchronization() is not None
    assert len(tab.curve.yData) == 100
    assert backend.arm_schedule(schedule_for(backend, schedule_factory, step_s=1)).ok
    tab.refresh()
    assert not tab.apply_button.isEnabled()
    tab.disable()
    assert backend.get_synchronization() is not None


def test_sync_preview_cleared_when_library_unloaded(qtbot, backend):
    tab = SynchronizationTab(backend)
    qtbot.addWidget(tab)
    tab.form.edit("sync_dur").setText("0.1")
    tab.duration.setText("1")
    tab.apply()
    assert len(tab.curve.yData) == 100
    backend.clear_library()
    tab.refresh()
    assert tab.curve.yData is None or len(tab.curve.yData) == 0
    assert not tab.apply_button.isEnabled()


def test_update_limits_preserves_samples_and_rejects_violations():
    draft = add_variable(new_draft(), "force", "N")
    draft, _ = add_profile(draft, "force", np.array([-1, 0, 1]), "test")
    updated = update_variable(draft, "force", "mN", -2, 2)
    assert updated.variable("force").profiles[0] is draft.variable("force").profiles[0]
    assert updated.variable("force").min_value == -2
    for low, high in [(0, 2), (-2, .5), (2, 1), (float("nan"), 2)]:
        with pytest.raises(ValueError):
            update_variable(draft, "force", "N", low, high)
    assert draft.variable("force").min_value is None


def test_update_variable_ui_populates_and_locks(qtbot):
    tab = GeneratorTab()
    qtbot.addWidget(tab)
    draft = add_variable(new_draft(), "force", "N", -2, 2)
    tab.adopt_library(draft)
    assert tab._unit_edit.text() == "N"
    assert float(tab._min_edit.text()) == -2
    tab._max_edit.setText("3")
    tab._on_update_variable_clicked()
    assert tab.draft.variable("force").max_value == 3
    tab.set_library_locked(True)
    tab._max_edit.setText("4")
    tab._on_update_variable_clicked()
    assert tab.draft.variable("force").max_value == 3


def test_arm_confirmation_cancel_and_accept(qtbot, monkeypatch, backend, schedule_factory):
    import perturbation_ui.widgets.tabs.schedule_run_strip as module
    schedule = schedule_for(backend, schedule_factory, trials=2)
    strip = ScheduleRunStrip(backend, lambda: schedule)
    qtbot.addWidget(strip)
    box, _, cancel = build_arm_confirmation(strip, 2)
    assert box.defaultButton() is cancel
    assert box.escapeButton() is cancel
    assert "3-second" in box.text()
    monkeypatch.setattr(module, "confirm_arm_schedule", lambda *_: False)
    strip._on_arm()
    assert backend.get_experiment_state() == S.READY
    monkeypatch.setattr(module, "confirm_arm_schedule", lambda *_: True)
    strip._on_arm()
    assert backend.get_experiment_state() == S.ARMED
    assert backend.get_run_progress().startup_remaining_s == 3


def test_legacy_sync_profile_library_is_rejected(make_library_zip, valid_library_files):
    from perturbation_ui.backend.library.loader import load_library_zip
    valid_library_files["generator.yaml"] = "generator_version: 1\nprofiles:\n  - {variable: force_x, profile: A, type: syncms}\n"
    result, loaded = load_library_zip(make_library_zip(valid_library_files))
    assert not result.ok and loaded is None
    assert any("synchronization only" in i.message for i in result.issues)


def test_sync_cannot_be_added_to_perturbation_draft():
    draft = add_variable(new_draft(), "force", "N")
    with pytest.raises(ValueError, match="synchronization only"):
        add_profile(draft, "force", np.ones(2000), "sync", {"type": "syncms"})


def test_variable_edits_round_trip_and_revalidate(qtbot, tmp_path, sample_library_zip):
    from perturbation_ui.backend.generator.writer import open_for_extend, write_library_zip
    from perturbation_ui.backend.library.loader import load_library_zip
    draft, issues = open_for_extend(sample_library_zip)
    assert not issues
    tab = GeneratorTab()
    qtbot.addWidget(tab)
    tab.adopt_library(draft)
    tab._min_edit.setText("-25")
    tab._max_edit.setText("25")
    tab._on_update_variable_clicked()
    output = tmp_path / "edited.zip"
    write_library_zip(tab.draft, output)
    result, loaded = load_library_zip(output)
    assert result.ok
    assert loaded.metadata.variables[0].min_value == -25
    assert loaded.metadata.variables[0].max_value == 25
    for profile in draft.variables[0].profiles:
        np.testing.assert_array_equal(profile.values, loaded.waveforms[(draft.variables[0].name, profile.letter)])
