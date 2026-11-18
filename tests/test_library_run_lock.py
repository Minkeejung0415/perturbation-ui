"""Library lock while a trial is armed or running (STATE-03, STATE-05, D-02, D-24).

MainWindow runs on a MockBackend with an injected FakeClock. While ARMED or
RUNNING neither the Setup tab nor the Generator tab may change the library:
the controls are disabled with an explanation, the handlers return early and
MainWindow never calls a backend library mutator. Emptying the library from the
Generator (New Library, or deleting the last variable) is a real library change
that resets the session (D-24 clarification); any other draft publish keeps the
session and, while COMPLETE, keeps COMPLETE (D-08).
"""

from __future__ import annotations

import dataclasses

import pytest
from PySide6.QtWidgets import QFileDialog, QLabel, QLineEdit, QMessageBox, QPushButton, QWidget

from perturbation_ui.backend.experiment.state import ExperimentState
from perturbation_ui.backend.mock_backend import MockBackend
from perturbation_ui.main_window import MainWindow
from perturbation_ui.widgets.tabs.setup_tab import STATUS_NOT_LOADED, STATUS_VALID

LOCK_TOOLTIP = "The library cannot be changed while a trial is armed or running."

SETUP_LOCKED = ("openLibraryButton", "loadValidateButton", "replaceLibraryButton")
GENERATOR_LOCKED = (
    "newLibraryButton",
    "openExtendButton",
    "sampleRateEdit",
    "durationEdit",
    "variableNameEdit",
    "variableUnitEdit",
    "variableMinEdit",
    "variableMaxEdit",
    "addVariableButton",
    "deleteVariableButton",
    "deleteProfileButton",
    "generateButton",
    "saveLoadButton",
)
GENERATOR_HANDLERS = (
    "_on_settings_committed",
    "_on_new_library_clicked",
    "_on_open_extend_clicked",
    "_on_delete_variable_clicked",
    "_on_delete_profile_clicked",
    "_on_add_variable_clicked",
    "_on_generate_clicked",
    "_on_save_load_clicked",
)


# --- helpers -----------------------------------------------------------------------


def _child(widget, cls, name):
    found = widget.findChild(cls, name)
    assert found is not None, f"missing {cls.__name__} #{name}"
    return found


def _widget(widget, name) -> QWidget:
    return _child(widget, QWidget, name)


class LibraryCalls:
    """Counts every backend library mutator call made through the window."""

    def __init__(self, backend, monkeypatch) -> None:
        self.load = 0
        self.clear = 0
        self.set_working = 0
        load, clear, set_working = backend.load_library, backend.clear_library, backend.set_working_library

        def counted_load(path):
            self.load += 1
            return load(path)

        def counted_clear():
            self.clear += 1
            return clear()

        def counted_set_working(draft):
            self.set_working += 1
            return set_working(draft)

        monkeypatch.setattr(backend, "load_library", counted_load)
        monkeypatch.setattr(backend, "clear_library", counted_clear)
        monkeypatch.setattr(backend, "set_working_library", counted_set_working)

    @property
    def total(self) -> int:
        return self.load + self.clear + self.set_working


@pytest.fixture(autouse=True)
def no_blocking_dialogs(monkeypatch):
    """Any modal dialog a test did not expect fails the test instead of blocking it."""

    def refuse(*args, **kwargs):
        raise AssertionError(f"unexpected modal dialog: {args!r}")

    monkeypatch.setattr("perturbation_ui.widgets.tabs.setup_tab.show_unexpected_error", refuse)
    monkeypatch.setattr(QMessageBox, "exec", refuse)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", refuse)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", refuse)


@pytest.fixture
def window(qtbot, fake_clock):
    win = MainWindow(MockBackend(clock=fake_clock))
    qtbot.addWidget(win)
    win.show()
    qtbot.waitExposed(win)
    return win


@pytest.fixture
def accept_dialogs(monkeypatch, sample_library_zip, tmp_path):
    module = "perturbation_ui.widgets.tabs.generator_tab"
    for name in ("confirm_discard_draft", "confirm_delete_variable", "confirm_delete_profile", "confirm_overwrite"):
        monkeypatch.setattr(f"{module}.{name}", lambda *a: True)
    monkeypatch.setattr("perturbation_ui.widgets.tabs.setup_tab.confirm_replace_library", lambda *a: True)
    monkeypatch.setattr("perturbation_ui.widgets.tabs.setup_tab.confirm_replace_generated", lambda *a: True)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(sample_library_zip), ""))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(tmp_path / "saved.zip"), ""))


def _state(window) -> ExperimentState:
    return window.backend.get_experiment_state()


def _load(window, sample_library_zip):
    window._setup_tab.load_path(str(sample_library_zip))
    assert _state(window) is ExperimentState.READY


def _add_two_trials(window):
    tab = window._schedule_tab
    for _ in range(2):
        _child(tab, QPushButton, "addTrialButton").click()
        _child(tab, QPushButton, "addStepButton").click()
    assert tab.is_valid()


def _arm(window):
    button = _child(window._schedule_tab.run_strip, QPushButton, "runArmButton")
    assert button.isEnabled()
    button.click()
    assert _state(window) is ExperimentState.ARMED


def _run(window):
    window.backend._clock.advance(3.0)
    window.run_controller.tick()
    assert _state(window) is ExperimentState.RUNNING


def _complete(window, fake_clock):
    for _ in range(2):
        window.run_controller.tick()
        fake_clock.advance(2.0)
        window.run_controller.tick()
    assert _state(window) is ExperimentState.COMPLETE


def _ready_with_schedule(window, sample_library_zip):
    _load(window, sample_library_zip)
    _add_two_trials(window)


def _to_running(window, sample_library_zip):
    _ready_with_schedule(window, sample_library_zip)
    _arm(window)
    _run(window)


def _to_complete(window, sample_library_zip, fake_clock):
    _to_running(window, sample_library_zip)
    _complete(window, fake_clock)
    assert len(window.backend.get_session_records()) == 2


def _enablement(widget, names) -> dict[str, bool]:
    return {name: _widget(widget, name).isEnabled() for name in names}


def _tooltips(widget, names) -> dict[str, str]:
    return {name: _widget(widget, name).toolTip() for name in names}


def _set_sine(tab, frequency, amplitude):
    for edit in tab.findChildren(QLineEdit, "paramEdit"):
        if edit.property("signalType") == "sine":
            if edit.property("param") == "frequency":
                edit.setText(frequency)
            elif edit.property("param") == "amplitude":
                edit.setText(amplitude)


# --- Setup tab -----------------------------------------------------------------------


def test_setup_controls_locked_while_armed_and_running(window, sample_library_zip):
    setup = window._setup_tab
    window.tabs.setCurrentWidget(setup)
    _ready_with_schedule(window, sample_library_zip)
    note = _child(setup, QLabel, "setupRunLockedNote")
    assert not note.isVisible()

    _arm(window)
    for phase in ("armed", "running"):
        if phase == "running":
            _run(window)
        for name in SETUP_LOCKED:
            button = _widget(setup, name)
            assert not button.isEnabled(), f"{name} enabled while {phase}"
            assert button.toolTip() == LOCK_TOOLTIP
        assert note.isVisible()
        assert note.text()


def test_setup_controls_restore_after_complete(window, sample_library_zip, fake_clock):
    setup = window._setup_tab
    window.tabs.setCurrentWidget(setup)
    _ready_with_schedule(window, sample_library_zip)
    before = _enablement(setup, SETUP_LOCKED)
    tips = _tooltips(setup, SETUP_LOCKED)
    assert before["loadValidateButton"] and before["replaceLibraryButton"]
    assert not before["openLibraryButton"]  # Open stays disabled while VALID

    _arm(window)
    _run(window)
    _complete(window, fake_clock)

    assert _enablement(setup, SETUP_LOCKED) == before
    assert _tooltips(setup, SETUP_LOCKED) == tips
    assert not _child(setup, QLabel, "setupRunLockedNote").isVisible()


def test_setup_handlers_do_not_change_library_while_locked(window, sample_library_zip, accept_dialogs, monkeypatch):
    setup = window._setup_tab
    _to_running(window, sample_library_zip)
    calls = LibraryCalls(window.backend, monkeypatch)
    path_before = setup._path_edit.text()

    setup._on_open_clicked()
    setup._on_load_clicked()
    setup._on_replace_clicked()
    assert setup.load_path_replacing(str(sample_library_zip)) is False
    setup.load_path(str(sample_library_zip))

    assert calls.total == 0
    assert setup._path_edit.text() == path_before
    assert setup.status == STATUS_VALID
    assert _state(window) is ExperimentState.RUNNING


# --- Generator tab -------------------------------------------------------------------


def test_generator_controls_locked_while_running(window, sample_library_zip):
    generator = window._generator_tab
    window.tabs.setCurrentWidget(generator)
    _ready_with_schedule(window, sample_library_zip)
    note = _child(generator, QLabel, "generatorRunLockedNote")
    assert not note.isVisible()

    _arm(window)
    _run(window)
    for name in GENERATOR_LOCKED:
        widget = _widget(generator, name)
        assert not widget.isEnabled(), f"{name} enabled while running"
        assert widget.toolTip() == LOCK_TOOLTIP, name
    assert note.isVisible()
    assert note.text()


def test_generator_selection_change_does_not_unlock(window, sample_library_zip):
    generator = window._generator_tab
    _to_running(window, sample_library_zip)
    generator._variable_table.selectRow(1)
    generator._profile_list.setCurrentRow(1)
    for name in GENERATOR_LOCKED:
        assert not _widget(generator, name).isEnabled(), name
        assert _widget(generator, name).toolTip() == LOCK_TOOLTIP, name


def test_generator_controls_restore_after_complete(window, sample_library_zip, fake_clock):
    generator = window._generator_tab
    window.tabs.setCurrentWidget(generator)
    _ready_with_schedule(window, sample_library_zip)
    before = _enablement(generator, GENERATOR_LOCKED)
    tips = _tooltips(generator, GENERATOR_LOCKED)
    assert all(before.values())

    _arm(window)
    _run(window)
    _complete(window, fake_clock)

    assert _enablement(generator, GENERATOR_LOCKED) == before
    assert _tooltips(generator, GENERATOR_LOCKED) == tips
    assert not _child(generator, QLabel, "generatorRunLockedNote").isVisible()


@pytest.mark.parametrize("handler", GENERATOR_HANDLERS)
def test_generator_handlers_do_not_publish_while_locked(window, sample_library_zip, accept_dialogs, monkeypatch, handler):
    generator = window._generator_tab
    _to_running(window, sample_library_zip)
    calls = LibraryCalls(window.backend, monkeypatch)
    emitted = []
    generator.working_library_changed.connect(lambda *a: emitted.append(("working", a)))
    generator.library_saved.connect(lambda *a: emitted.append(("saved", a)))
    draft_before = generator.draft
    variables_before = generator.draft.variables

    # Inputs that would publish if the handler were not locked.
    generator._name_edit.setText("new_var")
    generator._unit_edit.setText("N")
    _set_sine(generator, "1", "1")
    args = ()
    if handler == "_on_settings_committed":
        # The sample draft's timing is fixed by its profiles; open it so only the lock can stop the commit.
        monkeypatch.setattr(generator, "_settings_locked", lambda: False)
        generator._rate_edit.setText("500")
        args = ("sample_rate",)
    getattr(generator, handler)(*args)

    assert emitted == []
    assert calls.total == 0
    assert generator.draft is draft_before
    assert generator.draft.variables == variables_before
    assert _state(window) is ExperimentState.RUNNING


def test_main_window_ignores_publish_while_locked(window, sample_library_zip, monkeypatch, tmp_path):
    from perturbation_ui.backend.generator.draft import new_draft

    generator = window._generator_tab
    _to_running(window, sample_library_zip)
    calls = LibraryCalls(window.backend, monkeypatch)

    generator.working_library_changed.emit(generator.draft, True)
    generator.working_library_changed.emit(new_draft(), False)
    generator.library_saved.emit(str(sample_library_zip))

    assert calls.total == 0
    assert _state(window) is ExperimentState.RUNNING


# --- D-24 clarification and D-08 -----------------------------------------------------


def test_generator_new_library_resets_session(window, sample_library_zip, fake_clock, accept_dialogs, monkeypatch):
    _to_complete(window, sample_library_zip, fake_clock)
    calls = LibraryCalls(window.backend, monkeypatch)

    _child(window._generator_tab, QPushButton, "newLibraryButton").click()

    assert calls.clear == 1
    assert _state(window) is ExperimentState.IDLE
    assert window.backend.get_session_records() == ()
    assert window.backend.get_run_progress().library_reset_notice is True
    assert window._setup_tab.status == STATUS_NOT_LOADED


def test_generator_delete_last_variable_resets_session(window, sample_library_zip, fake_clock, accept_dialogs, monkeypatch):
    generator = window._generator_tab
    _to_complete(window, sample_library_zip, fake_clock)
    assert len(generator.draft.variables) == 3
    calls = LibraryCalls(window.backend, monkeypatch)
    delete = _child(generator, QPushButton, "deleteVariableButton")

    for expected in (1, 2):
        assert delete.isEnabled()
        delete.click()
        assert calls.set_working == expected
        assert calls.clear == 0
        assert _state(window) is ExperimentState.COMPLETE
        records = window.backend.get_session_records()
        assert len(records) == 2 and str(records[0].outcome) == "COMPLETE"

    delete.click()
    assert not generator.draft.variables
    assert calls.clear == 1
    assert _state(window) is ExperimentState.IDLE
    assert window.backend.get_session_records() == ()
    assert window.backend.get_run_progress().library_reset_notice is True


def test_draft_publish_while_complete_keeps_complete_in_window(window, sample_library_zip, fake_clock, monkeypatch):
    generator = window._generator_tab
    _to_complete(window, sample_library_zip, fake_clock)
    heading = _child(window._schedule_tab.run_strip, QLabel, "runStatusHeading")
    assert heading.text() == "All trials complete"
    records = window.backend.get_session_records()
    calls = LibraryCalls(window.backend, monkeypatch)

    generator._variable_table.selectRow(0)
    profiles_before = len(generator.draft.variables[0].profiles)
    _set_sine(generator, "1", "1")
    _child(generator, QPushButton, "generateButton").click()

    assert len(generator.draft.variables[0].profiles) == profiles_before + 1
    assert calls.set_working == 1 and calls.clear == 0
    assert _state(window) is ExperimentState.COMPLETE
    assert heading.text() == "All trials complete"
    assert window.backend.get_session_records() == records


# --- the lock comes from RunControls ---------------------------------------------------


def test_lock_follows_run_controls_not_state_strings(qtbot, stub_backend):
    stub_backend.experiment_state = "READY"
    stub_backend.trial_number = None
    unlocked = stub_backend.get_run_controls()
    stub_backend.run_controls = dataclasses.replace(unlocked, can_change_library=False)
    win = MainWindow(stub_backend)
    qtbot.addWidget(win)

    setup, generator = win._setup_tab, win._generator_tab
    assert setup._library_locked and generator._library_locked
    assert not _child(setup, QLabel, "setupRunLockedNote").isHidden()
    assert not _child(generator, QLabel, "generatorRunLockedNote").isHidden()
    assert not _widget(generator, "newLibraryButton").isEnabled()

    stub_backend.run_controls = unlocked
    stub_backend.notify()
    assert not setup._library_locked and not generator._library_locked
    assert _child(setup, QLabel, "setupRunLockedNote").isHidden()
    assert _widget(generator, "newLibraryButton").isEnabled()
