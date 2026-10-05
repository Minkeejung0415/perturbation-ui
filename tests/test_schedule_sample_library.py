"""Automated evidence for the 03.1-VALIDATION manual checks over the real sample library.

Covers SCHED-01..06, PERT-07, UISH-01, D-01 (a quick check is a one-step
schedule), D-07/D-08 (columns and per-variable choices from the manifest), D-12
(typed durations stored exactly, never rounded), D-14 and S-03 (a library
replacement re-validates the kept schedule and never resets it). The sample
folder and an incompatible variant are zipped into tmp_path (no committed
archives) and loaded through the real Setup tab in MainWindow + MockBackend.
SCHED-08 (D-21, D-24): every schedule is built as one trial of steps.
Multi-trial evidence (SCHED-08, D-21, D-22, D-24, D-26): a three-trial schedule over
the sample library, the incompatible variant, rest-time flags and a cleared library.
"""

from __future__ import annotations

import csv
import shutil
import zipfile
from pathlib import Path

import pytest
import yaml
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QFileDialog, QLabel, QLineEdit, QPushButton

import perturbation_ui.widgets.tabs.setup_tab as setup_tab_module
from perturbation_ui.backend.mock_backend import MockBackend
from perturbation_ui.main_window import MainWindow
from perturbation_ui.widgets.tabs.schedule_tab import ScheduleTab
from perturbation_ui.widgets.tabs.setup_tab import SetupTab
from perturbation_ui.widgets.tabs.schedule_table import (
    CHOICES_ROLE,
    DURATION_COLUMN,
    FIRST_VARIABLE_COLUMN,
)

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "examples" / "sample_library"
MANIFEST = yaml.safe_load((SAMPLE_DIR / "manifest.yaml").read_text(encoding="utf-8"))
TOP_PROFILES = list(MANIFEST["profiles"])
VARIABLE_NAMES = [v["name"] for v in MANIFEST["variables"]]
DIALOG_FILTER = "Perturbation library (*.zip)"


# --- helpers -----------------------------------------------------------------


def _zip_dir(source: Path, dest: Path) -> Path:
    files = sorted(p for p in source.iterdir() if p.is_file())
    assert files, f"no library files found in {source}"
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in files:
            zf.write(path, arcname=path.name)
    return dest


def _zip_incompatible_variant(tmp_path: Path) -> Path:
    """Sample copy without elbow_torque profile D and with force_y renamed force_z."""
    folder = tmp_path / "variant_library"
    shutil.copytree(SAMPLE_DIR, folder)

    manifest = folder / "manifest.yaml"
    text = manifest.read_text(encoding="utf-8")
    assert "profiles: [A, C, D]" in text and "name: force_y" in text
    text = text.replace("profiles: [A, C, D]", "profiles: [A, C]")
    text = text.replace("name: force_y", "name: force_z")
    manifest.write_text(text, encoding="utf-8")

    elbow = folder / "elbow_torque.csv"
    with elbow.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        kept = [name for name in reader.fieldnames if name != "D"]
        rows = [{name: row[name] for name in kept} for row in reader]
    with elbow.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=kept)
        writer.writeheader()
        writer.writerows(rows)

    return _zip_dir(folder, tmp_path / "variant_library.zip")


def _variable_profiles(var: dict) -> list[str]:
    return list(var.get("profiles", TOP_PROFILES))


def _child(widget, cls, name):
    found = widget.findChild(cls, name)
    assert found is not None, f"missing {cls.__name__} #{name}"
    return found


def _column(schedule, variable) -> int:
    model = schedule.table_model
    for column in range(model.columnCount()):
        if model.variable_for_column(column) == variable:
            return column
    raise AssertionError(f"no column for {variable}")


def _type_duration(schedule, row, text):
    edit = schedule.table_view.editor_at(row, DURATION_COLUMN)
    assert isinstance(edit, QLineEdit)
    edit.setText(text)
    edit.editingFinished.emit()


def _choose(schedule, row, variable, profile):
    combo = schedule.table_view.editor_at(row, _column(schedule, variable))
    assert isinstance(combo, QComboBox)
    index = combo.findData(profile)
    assert index >= 0, (variable, profile)
    combo.setCurrentIndex(index)
    combo.activated.emit(index)


def _steps(schedule):
    """The expanded trial's steps."""
    return schedule.schedule_editor.schedule.trials[schedule.expanded_trial()].steps


def _add(schedule, n=1):
    if schedule.expanded_trial() is None:
        _child(schedule, QPushButton, "addTrialButton").click()
    button = _child(schedule, QPushButton, "addStepButton")
    for _ in range(n):
        button.click()


def _chip(schedule) -> str:
    return _child(schedule, QLabel, "scheduleValidationChip").text()


def _summary(schedule) -> str:
    return _child(schedule, QLabel, "scheduleSummary").text()


def _issue_text(schedule) -> str:
    return _child(schedule, QLabel, "scheduleIssueList").text()


def _build_steps(schedule, steps):
    """steps: sequence of (duration text, {variable: profile})."""
    _add(schedule, len(steps))
    for row, (duration, choices) in enumerate(steps):
        _type_duration(schedule, row, duration)
        for variable, profile in choices.items():
            _choose(schedule, row, variable, profile)


FOUR_STEPS = (
    ("5.0", {}),
    ("2.0", {"force_x": "C", "elbow_torque": "A"}),
    ("3.0", {}),
    ("2.0", {"force_x": "F", "force_y": "B", "elbow_torque": "D"}),
)


class _Session:
    def __init__(self, window, monkeypatch):
        self.window = window
        self.monkeypatch = monkeypatch
        self.setup = window.findChild(SetupTab)
        self.schedule = window.findChild(ScheduleTab)

    def replace_with(self, archive: Path) -> None:
        """Setup's Replace Library flow (confirmation accepted), then Load & Validate."""
        self.monkeypatch.setattr(setup_tab_module, "confirm_replace_library", lambda *_: True)
        self.monkeypatch.setattr(
            QFileDialog, "getOpenFileName", lambda *a, **k: (str(archive), DIALOG_FILTER)
        )
        _child(self.setup, QPushButton, "replaceLibraryButton").click()
        _child(self.setup, QPushButton, "loadValidateButton").click()


@pytest.fixture
def session(qtbot, monkeypatch, tmp_path):
    archive = _zip_dir(SAMPLE_DIR, tmp_path / "sample_library.zip")
    monkeypatch.setattr(
        QFileDialog, "getOpenFileName", lambda *a, **k: (str(archive), DIALOG_FILTER)
    )
    window = MainWindow(MockBackend())
    qtbot.addWidget(window)
    window.resize(1280, 800)
    window.show()
    qtbot.waitExposed(window)
    s = _Session(window, monkeypatch)
    _child(s.setup, QPushButton, "openLibraryButton").click()
    _child(s.setup, QPushButton, "loadValidateButton").click()
    assert s.schedule.table_model.metadata is not None, "sample library failed to load"
    window.tabs.setCurrentWidget(s.schedule)
    s.archive = archive
    return s


# --- tests -------------------------------------------------------------------


def test_columns_and_choices_follow_manifest(session):
    schedule = session.schedule
    model = schedule.table_model
    _add(schedule)

    headers = [
        model.headerData(c, Qt.Orientation.Horizontal) for c in range(model.columnCount())
    ]
    assert headers == ["Step", "Duration (s)", *VARIABLE_NAMES]

    for offset, var in enumerate(MANIFEST["variables"]):
        index = model.index(0, FIRST_VARIABLE_COLUMN + offset)
        assert index.data(CHOICES_ROLE) == (None, *_variable_profiles(var)), var["name"]
        combo = schedule.table_view.editor_at(0, FIRST_VARIABLE_COLUMN + offset)
        texts = [combo.itemText(i) for i in range(combo.count())]
        assert texts == ["None", *_variable_profiles(var)], var["name"]

    elbow = schedule.table_view.editor_at(0, _column(schedule, "elbow_torque"))
    assert [elbow.itemText(i) for i in range(elbow.count())] == ["None", "A", "C", "D"]


def test_quick_check_is_a_one_step_schedule(session):
    schedule = session.schedule
    _build_steps(schedule, (("1.0", {"elbow_torque": "C"}),))

    steps = _steps(schedule)
    assert len(steps) == 1
    assert steps[0].duration_s == 1.0
    assert steps[0].perturbations == {"force_x": None, "force_y": None, "elbow_torque": "C"}
    assert schedule.is_valid()
    assert _chip(schedule) == "VALID"
    assert _summary(schedule) == "1 trial · 1 step · Total duration 1.0 s · Total rest 0.0 s"


def test_four_step_example_is_valid(session):
    schedule = session.schedule
    _build_steps(schedule, FOUR_STEPS)

    steps = _steps(schedule)
    assert [s.duration_s for s in steps] == [5.0, 2.0, 3.0, 2.0]
    assert steps[1].perturbations == {"force_x": "C", "force_y": None, "elbow_torque": "A"}
    assert steps[3].perturbations == {"force_x": "F", "force_y": "B", "elbow_torque": "D"}
    assert all(v is None for v in steps[0].perturbations.values())
    assert all(v is None for v in steps[2].perturbations.values())
    assert schedule.is_valid()
    assert _chip(schedule) == "VALID"
    assert _summary(schedule) == "1 trial · 4 steps · Total duration 12.0 s · Total rest 0.0 s"


def test_invalid_duration_flagged_not_rounded(session):
    schedule = session.schedule
    _build_steps(schedule, FOUR_STEPS)
    _type_duration(schedule, 2, "0.105")

    assert _steps(schedule)[2].duration_s == 0.105
    assert schedule.table_view.editor_at(2, DURATION_COLUMN).text() == "0.105"
    assert not schedule.is_valid()
    assert _chip(schedule) == "INVALID"
    assert "✕ Trial 1 / Step 3: 0.105 s is not a whole number of samples at 100 Hz" in _issue_text(
        schedule
    ).splitlines()


def test_replace_with_incompatible_library_keeps_steps(session, tmp_path):
    schedule = session.schedule
    _build_steps(schedule, FOUR_STEPS)
    assert schedule.is_valid()
    editor = schedule.schedule_editor
    before = [(s.duration_s, dict(s.perturbations)) for s in _steps(schedule)]

    session.replace_with(_zip_incompatible_variant(tmp_path))

    metadata = schedule.table_model.metadata
    assert metadata is not None, "variant library failed to load"
    assert [v.name for v in metadata.variables] == ["force_x", "force_z", "elbow_torque"]
    assert schedule.schedule_editor is editor
    after = [(s.duration_s, dict(s.perturbations)) for s in _steps(schedule)]
    assert after == before
    assert _steps(schedule)[3].perturbations["elbow_torque"] == "D"

    assert not schedule.is_valid()
    assert _chip(schedule) == "INVALID"
    issues = _issue_text(schedule)
    assert "profile D is not in the loaded library" in issues
    assert "force_z: choose None or a profile" in issues
    assert "force_y: variable is not in the loaded library" in issues


def test_reload_compatible_library_restores_valid(session, tmp_path):
    schedule = session.schedule
    _build_steps(schedule, FOUR_STEPS)
    editor = schedule.schedule_editor
    before = [(s.duration_s, dict(s.perturbations)) for s in _steps(schedule)]

    session.replace_with(_zip_incompatible_variant(tmp_path))
    assert not schedule.is_valid()

    session.replace_with(session.archive)

    assert schedule.schedule_editor is editor
    assert [(s.duration_s, dict(s.perturbations)) for s in _steps(schedule)] == before
    assert schedule.is_valid()
    assert _chip(schedule) == "VALID"
    assert _summary(schedule) == "1 trial · 4 steps · Total duration 12.0 s · Total rest 0.0 s"


# --- multi-trial evidence (SCHED-08, D-21, D-22, D-24, D-26) -------------------

QUICK_CHECK = (("1.0", {"elbow_torque": "C"}),)
MULTI_STEPS = FOUR_STEPS[:3]
THREE_TRIALS = ((QUICK_CHECK, "0.0"), (MULTI_STEPS, "5.0"), (FOUR_STEPS, "5.0"))
FOOTER_3 = "3 trials · 8 steps · Total duration 23.0 s · Total rest 10.0 s"


def _section(schedule, trial):
    return schedule.trial_list.sections()[trial]


def _rest(schedule, trial, text):
    edit = _section(schedule, trial).rest_edit
    edit.setFocus(Qt.FocusReason.OtherFocusReason)
    edit.setText(text)
    edit.editingFinished.emit()


def _build_trial(schedule, steps, rest):
    _child(schedule, QPushButton, "addTrialButton").click()
    _build_steps(schedule, steps)
    trial = schedule.expanded_trial()
    _rest(schedule, trial, rest)


def _build_three(schedule):
    for steps, rest in THREE_TRIALS:
        _build_trial(schedule, steps, rest)


def _trials(schedule):
    return schedule.schedule_editor.schedule.trials


def _snapshot(schedule):
    return [
        (t.rest_s, [(s.duration_s, dict(s.perturbations)) for s in t.steps])
        for t in _trials(schedule)
    ]


def _chips(schedule):
    return [s.chip.text() for s in schedule.trial_list.sections()]


def test_multi_trial_schedule_is_valid(session):
    schedule = session.schedule
    _build_three(schedule)

    assert [s.summary.text() for s in schedule.trial_list.sections()] == [
        "· 1 step · 1.0 s",
        "· 3 steps · 10.0 s",
        "· 4 steps · 12.0 s",
    ]
    assert _chips(schedule) == ["VALID"] * 3
    assert schedule.is_valid()
    assert _chip(schedule) == "VALID"
    assert _summary(schedule) == FOOTER_3


def test_multi_trial_incompatible_library_keeps_everything(session, tmp_path):
    schedule = session.schedule
    _build_three(schedule)
    before = _snapshot(schedule)
    expanded = schedule.expanded_trial()
    assert [rest for rest, _ in before] == [0.0, 5.0, 5.0]

    session.replace_with(_zip_incompatible_variant(tmp_path))

    assert schedule.table_model.metadata is not None
    assert _snapshot(schedule) == before
    assert [len(t.steps) for t in _trials(schedule)] == [1, 3, 4]
    assert _trials(schedule)[2].steps[3].perturbations["elbow_torque"] == "D"
    assert schedule.expanded_trial() == expanded
    assert not schedule.is_valid()
    assert _chip(schedule) == "INVALID"
    assert _chips(schedule) == ["INVALID"] * 3
    lines = _issue_text(schedule).splitlines()
    assert "✕ Trial 3 / Step 4 / elbow_torque: profile D is not in the loaded library" in lines
    assert "✕ Trial 1 / Step 1 / force_z: choose None or a profile" in lines
    assert "✕ Trial 1 / Step 1 / force_y: variable is not in the loaded library" in lines


def test_multi_trial_reload_restores_valid(session, tmp_path):
    schedule = session.schedule
    _build_three(schedule)
    before = _snapshot(schedule)

    session.replace_with(_zip_incompatible_variant(tmp_path))
    assert not schedule.is_valid()
    session.replace_with(session.archive)

    assert _snapshot(schedule) == before
    assert schedule.is_valid()
    assert _chips(schedule) == ["VALID"] * 3
    assert _summary(schedule) == FOOTER_3


def test_rest_time_off_the_sample_grid_is_flagged(session):
    schedule = session.schedule
    _build_three(schedule)

    _rest(schedule, 1, "1.505")

    assert _trials(schedule)[1].rest_s == 1.505
    assert not schedule.is_valid()
    assert _chip(schedule) == "INVALID"
    assert (
        "✕ Trial 2: rest time 1.505 s is not a whole number of samples at 100 Hz"
        in _issue_text(schedule).splitlines()
    )

    _rest(schedule, 1, "5.0")
    assert schedule.is_valid()
    assert _chip(schedule) == "VALID"


def test_clearing_library_keeps_the_trials(session, monkeypatch):
    schedule = session.schedule
    _build_three(schedule)
    before = _snapshot(schedule)

    monkeypatch.setattr(setup_tab_module, "confirm_replace_library", lambda *_: True)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: ("", ""))
    _child(session.setup, QPushButton, "replaceLibraryButton").click()

    assert _child(schedule, QLabel, "scheduleEmptyHeading").text() == "No library loaded"
    assert (
        _child(schedule, QLabel, "scheduleEmptyKeptSteps").text()
        == "Your 3 trials are kept and will be checked against the next library you load."
    )
    assert _snapshot(schedule) == before
