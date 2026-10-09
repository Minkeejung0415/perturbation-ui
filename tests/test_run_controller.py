"""RunController: the one QTimer adapter between the backend and the widgets (D-16, D-19).

The controller re-emits backend state listeners as ``state_changed`` and runs a
parented timer only while the backend says a trial is armed or running
(``RunControls.timer_needed``). Tests drive time with ``FakeClock`` and call
``tick()`` directly, never sleeping.
"""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import QCoreApplication, QEvent

from perturbation_ui.backend.experiment.state import ExperimentState
from perturbation_ui.backend.mock_backend import MockBackend
from perturbation_ui.widgets.run_controller import RunController


def _names(backend):
    return [v.name for v in backend.get_library_metadata().variables]


def _loaded(fake_clock, sample_library_zip):
    backend = MockBackend(clock=fake_clock)
    backend.load_library(str(sample_library_zip))
    assert backend.get_experiment_state() is ExperimentState.READY
    return backend


def test_state_changed_on_library_load(qtbot, fake_clock, sample_library_zip):
    backend = MockBackend(clock=fake_clock)
    controller = RunController(backend)
    with qtbot.waitSignal(controller.state_changed, timeout=1000):
        backend.load_library(str(sample_library_zip))
    assert backend.get_experiment_state() is ExperimentState.READY


def test_timer_runs_only_while_armed_or_running(
    qtbot, fake_clock, sample_library_zip, schedule_factory
):
    backend = MockBackend(clock=fake_clock)
    controller = RunController(backend)
    assert not controller.is_ticking  # IDLE
    backend.load_library(str(sample_library_zip))
    assert not controller.is_ticking  # READY

    schedule = schedule_factory(_names(backend), step_s=0.5, rest_s=1.0)
    assert backend.arm_trial(schedule, 1).ok
    assert backend.get_experiment_state() is ExperimentState.ARMED
    assert controller.is_ticking

    fake_clock.advance(1.0)
    controller.tick()
    assert backend.get_experiment_state() is ExperimentState.RUNNING
    assert controller.is_ticking

    fake_clock.advance(0.5)
    controller.tick()
    assert backend.get_experiment_state() is ExperimentState.COMPLETE
    assert not controller.is_ticking


def test_tick_advances_backend_and_emits_ticked(qtbot, stub_backend):
    controller = RunController(stub_backend)
    with qtbot.waitSignal(controller.ticked, timeout=1000):
        controller.tick()
    assert stub_backend.advance_calls == 1
    controller.tick()
    assert stub_backend.advance_calls == 2


def test_listener_emits_state_changed(qtbot, stub_backend):
    controller = RunController(stub_backend)
    assert len(stub_backend.listeners) == 1
    with qtbot.waitSignal(controller.state_changed, timeout=1000):
        stub_backend.notify()


def test_interval_default_50ms(qtbot, stub_backend):
    controller = RunController(stub_backend)
    assert controller.interval_ms == 50
    assert RunController(stub_backend, interval_ms=80).interval_ms == 80


def test_timer_is_parented_to_controller(qtbot, stub_backend):
    from PySide6.QtCore import QTimer

    controller = RunController(stub_backend)
    timers = controller.findChildren(QTimer)
    assert len(timers) == 1
    assert timers[0].parent() is controller
    assert timers[0].interval() == 50


def test_timer_follows_stub_controls(qtbot, stub_backend):
    controller = RunController(stub_backend)
    assert not controller.is_ticking
    stub_backend.run_controls = replace(stub_backend.get_run_controls(), timer_needed=True)
    stub_backend.notify()
    assert controller.is_ticking
    stub_backend.run_controls = replace(stub_backend.run_controls, timer_needed=False)
    stub_backend.notify()
    assert not controller.is_ticking


def test_unsubscribes_on_destroy(qtbot, stub_backend):
    controller = RunController(stub_backend)
    emitted = []
    controller.state_changed.connect(lambda: emitted.append(1))
    assert len(stub_backend.listeners) == 1
    controller.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    QCoreApplication.processEvents()
    assert stub_backend.listeners == []
    stub_backend.notify()  # must not raise
    assert emitted == []


def test_construct_while_already_armed_starts_timer(
    qtbot, fake_clock, sample_library_zip, schedule_factory
):
    backend = _loaded(fake_clock, sample_library_zip)
    schedule = schedule_factory(_names(backend), step_s=0.5, rest_s=1.0)
    assert backend.arm_trial(schedule, 1).ok
    controller = RunController(backend)
    assert controller.is_ticking


def test_parent_owns_controller(qtbot, stub_backend):
    from PySide6.QtCore import QObject

    owner = QObject()
    controller = RunController(stub_backend, parent=owner)
    assert controller.parent() is owner
