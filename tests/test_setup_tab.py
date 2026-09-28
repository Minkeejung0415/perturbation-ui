"""Setup tab behavior contract tests for Plan 02-02.

Covers session fields (D-01), Open Library ZIP… without auto-load (D-04..D-06),
Load & Validate through `BackendInterface.load_library`, the VALID summary and
variable table (D-13/D-14), the inline INVALID list (D-08/D-09/D-23), the
unexpected-error modal contract (D-11), profile display from metadata (D-21),
and no connection chips inside Setup (D-15 / SETUP-02).

Widgets are located by objectName, never by private attributes. Real modals
are never exec'd: the file dialog and `show_unexpected_error` are monkeypatched.
"""

from __future__ import annotations

import pathlib

from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTextEdit,
    QWidget,
)

import perturbation_ui.widgets.tabs.setup_tab as setup_tab_module
from perturbation_ui.backend.library.models import (
    LibraryLoadResult,
    LibraryMetadata,
    ValidationIssue,
    VariableInfo,
)
from perturbation_ui.backend.mock_backend import MockBackend
from perturbation_ui.main_window import MainWindow

SOURCE_PATH = (
    pathlib.Path(__file__).parent.parent / "src" / "perturbation_ui" / "widgets" / "tabs" / "setup_tab.py"
)

DIALOG_TITLE = "Open perturbation library (.zip)"
DIALOG_FILTER = "Perturbation library (*.zip)"
NEVER_REPAIRS = (
    "Fix the library ZIP and click Load & Validate again. "
    "The app never repairs libraries automatically."
)
UNEXPECTED_BODY = "Check the library file and try again. If the problem continues, report this error."


# --- helpers -----------------------------------------------------------------


def _metadata(force_y_profiles: tuple[str, ...] = ("A", "B")) -> LibraryMetadata:
    return LibraryMetadata(
        source_name="library.zip",
        library_version="1.0",
        sample_rate_hz=1000.0,
        duration_s=0.004,
        sample_count=4,
        profiles=("A", "B"),
        variables=(
            VariableInfo("force_x", "N", "force_x.csv", ("A", "B"), 4),
            VariableInfo("force_y", "Nm", "force_y.csv", force_y_profiles, 4),
        ),
    )


def _valid_result(metadata: LibraryMetadata | None = None) -> LibraryLoadResult:
    return LibraryLoadResult(ok=True, issues=(), metadata=metadata or _metadata())


THREE_ISSUES = (
    ValidationIssue("NaN found at sample 428", file="force_y.csv", profile="D"),
    ValidationIssue("expected 2000 samples, found 1998", file="torque_z.csv"),
    ValidationIssue("references position_x.csv, which is not in the archive", file="manifest.yaml"),
)


def _make_tab(qtbot, backend):
    tab = setup_tab_module.SetupTab(backend)
    qtbot.addWidget(tab)
    return tab


def _child(tab, cls, name):
    widget = tab.findChild(cls, name)
    assert widget is not None, f"missing {cls.__name__} #{name}"
    return widget


def _patch_dialog(monkeypatch, result):
    calls: list[tuple] = []

    def fake(*args, **kwargs):
        calls.append(args + tuple(kwargs.values()))
        return result

    monkeypatch.setattr(QFileDialog, "getOpenFileName", fake)
    return calls


def _choose_file(monkeypatch, tab, path):
    calls = _patch_dialog(monkeypatch, (str(path), DIALOG_FILTER))
    _child(tab, QPushButton, "openLibraryButton").click()
    return calls


def _record_unexpected(monkeypatch):
    calls: list[tuple] = []
    monkeypatch.setattr(setup_tab_module, "show_unexpected_error", lambda *args: calls.append(args))
    return calls


def _chip_text(tab) -> str:
    return _child(tab, QLabel, "libraryStatusChip").text()


def _load(tab):
    _child(tab, QPushButton, "loadValidateButton").click()


def _invalid_panel_texts(tab) -> list[str]:
    panel = _child(tab, QWidget, "libraryInvalidPanel")
    return [label.text() for label in panel.findChildren(QLabel)]


# --- session -----------------------------------------------------------------


def test_session_fields_and_placeholders(qtbot, stub_backend):
    tab = _make_tab(qtbot, stub_backend)

    assert _child(tab, QLineEdit, "sessionIdEdit").placeholderText() == "Required"
    assert _child(tab, QLineEdit, "researcherEdit").placeholderText() == "Optional"
    notes = _child(tab, QTextEdit, "notesEdit")
    assert notes.placeholderText() == "Optional"


def test_session_id_hint_visible_only_while_empty(qtbot, stub_backend):
    tab = _make_tab(qtbot, stub_backend)
    hint = _child(tab, QLabel, "sessionIdHint")
    session_id = _child(tab, QLineEdit, "sessionIdEdit")

    assert hint.text() == "Session ID is required before running an experiment (later)."
    assert hint.isVisibleTo(tab)

    session_id.setText("S-001")
    assert not hint.isVisibleTo(tab)

    session_id.setText("")
    assert hint.isVisibleTo(tab)


def test_session_id_empty_does_not_block_load(qtbot, stub_backend, monkeypatch, tmp_path):
    tab = _make_tab(qtbot, stub_backend)
    _choose_file(monkeypatch, tab, tmp_path / "library.zip")

    assert _child(tab, QLineEdit, "sessionIdEdit").text() == ""
    assert _child(tab, QPushButton, "loadValidateButton").isEnabled()


# --- connection (D-15 / SETUP-02) ------------------------------------------------


def test_connection_chips_absent_from_setup(qtbot, stub_backend):
    tab = _make_tab(qtbot, stub_backend)

    for name in ("hardwareValue", "controllerValue", "recordingValue", "experimentValue", "trialValue"):
        assert tab.findChild(QWidget, name) is None, f"Setup must not contain {name}"


def test_connection_status_strip_visible_with_setup_active(qtbot):
    window = MainWindow(MockBackend())
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)

    assert window.tabs.currentIndex() == 0
    assert isinstance(window.tabs.currentWidget(), setup_tab_module.SetupTab)
    assert window.findChild(QWidget, "statusBanner").isVisible()


# --- open_zip (D-04, D-05, D-06) ------------------------------------------------


def test_open_zip_sets_path_without_loading(qtbot, stub_backend, monkeypatch, tmp_path):
    tab = _make_tab(qtbot, stub_backend)
    path_edit = _child(tab, QLineEdit, "libraryPathEdit")
    assert path_edit.isReadOnly()
    assert path_edit.placeholderText() == "No library file selected"
    assert _child(tab, QPushButton, "openLibraryButton").text() == "Open Library ZIP\u2026"

    zip_path = tmp_path / "library.zip"
    calls = _choose_file(monkeypatch, tab, zip_path)

    assert path_edit.text() == str(zip_path)
    assert len(calls) == 1
    assert DIALOG_TITLE in calls[0]
    assert DIALOG_FILTER in calls[0]
    assert stub_backend.load_calls == []
    assert _chip_text(tab) == "NOT LOADED"


def test_open_zip_cancel_leaves_path_unchanged(qtbot, stub_backend, monkeypatch, tmp_path):
    tab = _make_tab(qtbot, stub_backend)
    zip_path = tmp_path / "library.zip"
    _choose_file(monkeypatch, tab, zip_path)

    _patch_dialog(monkeypatch, ("", ""))
    _child(tab, QPushButton, "openLibraryButton").click()

    assert _child(tab, QLineEdit, "libraryPathEdit").text() == str(zip_path)
    assert stub_backend.load_calls == []


# --- load ----------------------------------------------------------------------


def test_load_button_disabled_until_path_set(qtbot, stub_backend):
    tab = _make_tab(qtbot, stub_backend)
    button = _child(tab, QPushButton, "loadValidateButton")

    # "&&" is Qt's escape for a literal, displayed "&" (a single "&" is a mnemonic).
    assert button.text().replace("&&", "&") == "Load & Validate"
    assert button.text().count("&&") == 1
    assert not button.isEnabled()
    assert _chip_text(tab) == "NOT LOADED"


def test_load_valid_shows_summary_and_table(qtbot, stub_backend, monkeypatch, tmp_path):
    stub_backend.load_result = _valid_result()
    tab = _make_tab(qtbot, stub_backend)
    zip_path = tmp_path / "library.zip"
    _choose_file(monkeypatch, tab, zip_path)

    _load(tab)

    assert stub_backend.load_calls == [str(zip_path)]
    assert _chip_text(tab) == "VALID"

    summary = _child(tab, QLabel, "librarySummaryStrip")
    assert summary.isVisibleTo(tab)
    for fragment in (
        "Library: Valid",
        "Variables: 2",
        "Profiles: A, B",
        "Sample rate: 1000 Hz",
        "Duration: 0.004 s",
        "Samples: 4",
    ):
        assert fragment in summary.text()

    table = _child(tab, QTableWidget, "variableTable")
    assert table.isVisibleTo(tab)
    headers = [table.horizontalHeaderItem(i).text() for i in range(table.columnCount())]
    assert headers == ["Variable", "Unit", "Profiles", "Samples", "Source File"]
    assert table.rowCount() == 2
    rows = [[table.item(r, c).text() for c in range(5)] for r in range(2)]
    assert rows == [
        ["force_x", "N", "A, B", "4", "force_x.csv"],
        ["force_y", "Nm", "A, B", "4", "force_y.csv"],
    ]
    assert table.editTriggers() == QAbstractItemView.EditTrigger.NoEditTriggers

    assert not _child(tab, QWidget, "libraryInvalidPanel").isVisibleTo(tab)
    assert not _child(tab, QLabel, "libraryEmptyLabel").isVisibleTo(tab)


def test_load_shows_validating_state_during_call(qtbot, stub_backend, monkeypatch, tmp_path):
    tab = _make_tab(qtbot, stub_backend)
    _choose_file(monkeypatch, tab, tmp_path / "library.zip")
    seen: dict[str, object] = {}

    def recording_load(path):
        seen["chip"] = _chip_text(tab)
        seen["open"] = _child(tab, QPushButton, "openLibraryButton").isEnabled()
        seen["load"] = _child(tab, QPushButton, "loadValidateButton").isEnabled()
        seen["helper"] = _child(tab, QLabel, "libraryValidatingLabel").isVisibleTo(tab)
        return _valid_result()

    monkeypatch.setattr(stub_backend, "load_library", recording_load)
    _load(tab)

    assert seen == {"chip": "VALIDATING", "open": False, "load": False, "helper": True}
    assert _child(tab, QLabel, "libraryValidatingLabel").text() == "Extracting and validating library\u2026"
    assert not _child(tab, QLabel, "libraryValidatingLabel").isVisibleTo(tab)
    assert _child(tab, QPushButton, "loadValidateButton").isEnabled()


def test_load_empty_state_before_any_load(qtbot, stub_backend):
    tab = _make_tab(qtbot, stub_backend)
    empty = _child(tab, QLabel, "libraryEmptyLabel")

    assert empty.isVisibleTo(tab)
    assert "No library loaded" in empty.text()
    assert not _child(tab, QWidget, "libraryInvalidPanel").isVisibleTo(tab)
    assert not _child(tab, QTableWidget, "variableTable").isVisibleTo(tab)
    assert not _child(tab, QLabel, "librarySummaryStrip").isVisibleTo(tab)


def test_load_end_to_end_with_mock_backend(qtbot, monkeypatch, make_library_zip):
    tab = _make_tab(qtbot, MockBackend())
    _choose_file(monkeypatch, tab, make_library_zip())

    _load(tab)

    assert _chip_text(tab) == "VALID"
    table = _child(tab, QTableWidget, "variableTable")
    assert table.rowCount() == 2
    assert [table.item(r, 0).text() for r in range(2)] == ["force_x", "force_y"]
    assert [table.item(r, 4).text() for r in range(2)] == ["force_x.csv", "force_y.csv"]


def test_load_replace_button_created_hidden_and_disabled(qtbot, stub_backend):
    tab = _make_tab(qtbot, stub_backend)
    replace = _child(tab, QPushButton, "replaceLibraryButton")

    assert replace.text() == "Replace Library"
    assert not replace.isVisibleTo(tab)
    assert not replace.isEnabled()


# --- invalid (D-08, D-09, D-23) -------------------------------------------------


def test_invalid_shows_full_inline_list_without_modal(qtbot, stub_backend, monkeypatch, tmp_path):
    stub_backend.load_result = LibraryLoadResult(ok=False, issues=THREE_ISSUES, metadata=None)
    unexpected = _record_unexpected(monkeypatch)
    tab = _make_tab(qtbot, stub_backend)
    _choose_file(monkeypatch, tab, tmp_path / "library.zip")

    _load(tab)

    assert _chip_text(tab) == "INVALID"
    panel = _child(tab, QWidget, "libraryInvalidPanel")
    assert panel.isVisibleTo(tab)
    texts = _invalid_panel_texts(tab)
    assert "Library Invalid" in texts
    assert "3 issues found:" in texts
    assert NEVER_REPAIRS in texts

    violations = _child(tab, QLabel, "violationList").text()
    assert violations.splitlines() == ["\u2715 " + issue.format_line() for issue in THREE_ISSUES]
    assert violations.splitlines()[0] == "\u2715 force_y.csv / profile D: NaN found at sample 428"

    table = _child(tab, QTableWidget, "variableTable")
    assert not table.isVisibleTo(tab) or table.rowCount() == 0
    assert not _child(tab, QLabel, "librarySummaryStrip").isVisibleTo(tab)
    assert unexpected == []


def test_invalid_single_issue_count_line(qtbot, stub_backend, monkeypatch, tmp_path):
    stub_backend.load_result = LibraryLoadResult(ok=False, issues=THREE_ISSUES[:1], metadata=None)
    tab = _make_tab(qtbot, stub_backend)
    _choose_file(monkeypatch, tab, tmp_path / "library.zip")

    _load(tab)

    assert "1 issue found:" in _invalid_panel_texts(tab)


def test_invalid_after_valid_hides_previous_table(qtbot, stub_backend, monkeypatch, tmp_path):
    stub_backend.load_result = _valid_result()
    tab = _make_tab(qtbot, stub_backend)
    _choose_file(monkeypatch, tab, tmp_path / "library.zip")
    _load(tab)
    assert _chip_text(tab) == "VALID"

    stub_backend.load_result = LibraryLoadResult(ok=False, issues=THREE_ISSUES, metadata=None)
    _load(tab)

    assert _chip_text(tab) == "INVALID"
    assert not _child(tab, QTableWidget, "variableTable").isVisibleTo(tab)
    assert not _child(tab, QLabel, "librarySummaryStrip").isVisibleTo(tab)


def test_invalid_corrupt_zip_end_to_end(qtbot, monkeypatch, tmp_path):
    corrupt = tmp_path / "library.zip"
    corrupt.write_bytes(b"not a zip")
    tab = _make_tab(qtbot, MockBackend())
    _choose_file(monkeypatch, tab, corrupt)

    _load(tab)

    assert _chip_text(tab) == "INVALID"
    assert "\u2715 library.zip: not a readable ZIP archive" in _child(tab, QLabel, "violationList").text()


# --- unexpected (D-11) -------------------------------------------------------------


def test_unexpected_exception_shows_modal_once(qtbot, stub_backend, monkeypatch, tmp_path):
    error = RuntimeError("boom")
    stub_backend.load_exception = error
    unexpected = _record_unexpected(monkeypatch)
    tab = _make_tab(qtbot, stub_backend)
    _choose_file(monkeypatch, tab, tmp_path / "library.zip")

    _load(tab)

    assert unexpected == [(tab, error)]
    assert _chip_text(tab) != "VALID"
    assert _child(tab, QPushButton, "loadValidateButton").isEnabled()
    assert _child(tab, QPushButton, "openLibraryButton").isEnabled()


def test_unexpected_error_box_contract(qtbot, stub_backend):
    tab = _make_tab(qtbot, stub_backend)

    box, button = setup_tab_module.build_unexpected_error_box(tab, RuntimeError("boom"))

    assert box.windowTitle() == "Unexpected error"
    assert box.icon() == QMessageBox.Icon.Critical
    assert "boom" in box.text()
    assert UNEXPECTED_BODY in box.text()
    assert [b.text() for b in box.buttons()] == ["Dismiss"]
    assert button.text() == "Dismiss"
    assert box.buttonRole(button) == QMessageBox.ButtonRole.AcceptRole


# --- discover (D-21, LIB-07) ----------------------------------------------------------


def test_discover_format_profile_ids():
    fmt = setup_tab_module.format_profile_ids
    assert fmt(("A", "B", "C", "D", "E", "F")) == "A\u2013F"
    assert fmt(("A", "C", "D")) == "A, C, D"
    assert fmt(("A", "B")) == "A, B"
    assert fmt(("C", "D", "E")) == "C\u2013E"


def test_discover_non_contiguous_profiles_in_table(qtbot, stub_backend, monkeypatch, tmp_path):
    stub_backend.load_result = _valid_result(_metadata(force_y_profiles=("A", "C", "D")))
    tab = _make_tab(qtbot, stub_backend)
    _choose_file(monkeypatch, tab, tmp_path / "library.zip")

    _load(tab)

    table = _child(tab, QTableWidget, "variableTable")
    assert table.item(1, 2).text() == "A, C, D"


def test_discover_source_has_no_hardcoded_profiles_or_file_parsing():
    source = SOURCE_PATH.read_text(encoding="utf-8")

    for banned in (
        "A\u2013F",
        "A-F",
        "getExistingDirectory",
        "zipfile",
        "import csv",
        "yaml",
        "mock_backend",
        "load_library_zip",
    ):
        assert banned not in source, f"setup_tab.py must not contain {banned!r}"
