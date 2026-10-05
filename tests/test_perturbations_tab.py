"""Perturbations tab behavior and end-to-end tests for Plan 03-06.

Covers PERT-01 (independent per-variable selection), PERT-02/03/04 (exact
waveform in row mini and detail), PERT-05 (detail header metadata and limits),
D-02 (start at None), D-05 (first variable focused), D-07 (limits only when
declared), D-09 (reset on every library change), D-10 (empty state),
D-11 (no stale rows once the library is not VALID), D-13 (None clears the
previews) and U-03 (responsive splitter). Row and detail internals (D-01,
D-03, D-06, D-08, D-12, D-14) are covered by test_variable_row.py and
test_detail_panel.py.
"""

from __future__ import annotations

import pathlib

import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QLabel,
    QPushButton,
    QSplitter,
    QStackedLayout,
    QWidget,
)

import perturbation_ui.widgets.tabs.setup_tab as setup_tab_module
from perturbation_ui.backend.library.models import LibraryLoadResult
from perturbation_ui.backend.mock_backend import MockBackend
from perturbation_ui.main_window import MainWindow
from perturbation_ui.widgets.tabs.perturbations_tab import PerturbationsTab
from perturbation_ui.widgets.tabs.setup_tab import SetupTab

SOURCE_PATH = (
    pathlib.Path(__file__).parent.parent
    / "src"
    / "perturbation_ui"
    / "widgets"
    / "tabs"
    / "perturbations_tab.py"
)

EMPTY_BODY = "Load a valid perturbation library in the Setup tab to browse and preview its perturbations."


# --- helpers -----------------------------------------------------------------


def _make_tab(qtbot, backend):
    tab = PerturbationsTab(backend)
    qtbot.addWidget(tab)
    return tab


def _activate(row, profile):
    row.combo.setCurrentIndex(row.combo.findData(profile))
    row.combo.activated.emit(row.combo.currentIndex())


def _child(widget, cls, name):
    found = widget.findChild(cls, name)
    assert found is not None, f"missing {cls.__name__} #{name}"
    return found


def _heading(tab) -> str:
    return _child(tab, QLabel, "perturbationsEmptyHeading").text()


def _empty_visible(tab) -> bool:
    return _child(tab, QLabel, "perturbationsEmptyHeading").isVisibleTo(tab)


def _content_visible(tab) -> bool:
    return _child(tab, QSplitter, "perturbationsContent").isVisibleTo(tab)


def _focused_rows(tab):
    return [r for r in tab.rows() if r.property("focused") is True]


def _patch_dialog(monkeypatch, result):
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: result)


def _window(qtbot, backend):
    window = MainWindow(backend)
    qtbot.addWidget(window)
    return window, window.findChild(SetupTab), window.findChild(PerturbationsTab)


# --- empty -------------------------------------------------------------------


def test_empty_state_without_library(qtbot, stub_backend):
    tab = _make_tab(qtbot, stub_backend)
    tab.show()

    assert tab.isEnabled()
    assert _heading(tab) == "No library loaded"
    assert _child(tab, QLabel, "perturbationsEmptyBody").text() == EMPTY_BODY
    assert _empty_visible(tab)
    assert not _content_visible(tab)
    assert tab.rows() == ()
    assert tab.selection_model is None
    assert tab.focused_variable() is None
    assert tab.findChildren(QComboBox) == []


@pytest.mark.parametrize("size", [(1280, 800), (700, 500)])
def test_empty_state_labels_are_not_clipped(qtbot, stub_backend, size):
    tab = _make_tab(qtbot, stub_backend)
    tab.resize(*size)
    tab.show()
    qtbot.waitExposed(tab)

    body = _child(tab, QLabel, "perturbationsEmptyBody")
    heading = _child(tab, QLabel, "perturbationsEmptyHeading")
    assert body.geometry().width() > 100
    assert body.geometry().height() >= body.heightForWidth(body.geometry().width())
    assert heading.geometry().height() >= heading.sizeHint().height()


def test_empty_state_invalid_heading(qtbot, stub_backend):
    tab = _make_tab(qtbot, stub_backend)

    tab.on_library_changed("INVALID")

    assert _heading(tab) == "Library Invalid"
    assert _child(tab, QLabel, "perturbationsEmptyBody").text() == EMPTY_BODY


def test_browser_only_no_preview_note_and_no_schedule_bridge(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)
    tab.on_library_changed("VALID")

    assert tab.findChild(QWidget, "perturbationsPreviewNote") is None
    assert not [b for b in tab.findChildren(QPushButton) if "step" in b.text().lower()]


def test_browser_copy_never_says_choose_to_run(qtbot, stub_backend, loaded_stub_backend):
    banned = ("choose perturbations", "will run", "will be applied")
    empty_tab = _make_tab(qtbot, stub_backend)
    full_tab = _make_tab(qtbot, loaded_stub_backend)
    full_tab.on_library_changed("VALID")
    for tab in (empty_tab, full_tab):
        texts = [lbl.text() for lbl in tab.findChildren(QLabel)]
        texts += [w.toolTip() for w in tab.findChildren(QWidget)]
        for text in texts:
            assert not any(b in text.lower() for b in banned), text


# --- library_change ----------------------------------------------------------


def test_library_change_valid_builds_rows_at_none_and_focuses_first(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)
    tab.show()

    tab.on_library_changed("VALID")

    assert [r.variable_name for r in tab.rows()] == ["force_x", "force_y", "elbow_torque"]
    assert all(r.selected_profile() is None for r in tab.rows())
    assert all(p is None for _, p in tab.selection_model.selections())
    assert tab.focused_variable() == "force_x"
    assert len(_focused_rows(tab)) == 1
    assert tab.detail_panel.header_text() == "force_x · None"
    assert _content_visible(tab)
    assert not _empty_visible(tab)


def test_library_change_resets_selection_model_on_identical_reload(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)
    tab.on_library_changed("VALID")
    _activate(tab.row("force_y"), "B")
    first_model = tab.selection_model

    tab.on_library_changed("VALID")

    assert tab.selection_model is not first_model
    assert all(p is None for _, p in tab.selection_model.selections())
    assert all(r.selected_profile() is None for r in tab.rows())
    assert tab.focused_variable() == "force_x"


def test_library_change_invalid_drops_rows_immediately(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)
    tab.show()
    tab.on_library_changed("VALID")
    _activate(tab.row("force_x"), "C")

    loaded_stub_backend.metadata = None
    tab.on_library_changed("INVALID")

    assert _heading(tab) == "Library Invalid"
    assert tab.rows() == ()
    assert tab.selection_model is None
    assert not _content_visible(tab)

    tab.on_library_changed("VALID")  # metadata gone -> still empty
    loaded_stub_backend.metadata = None
    tab.on_library_changed("NOT LOADED")
    assert _heading(tab) == "No library loaded"
    assert tab.rows() == ()


def test_library_change_defensive_metadata_with_invalid_status(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)
    tab.on_library_changed("VALID")

    tab.on_library_changed("INVALID")  # backend still holds metadata

    assert tab.rows() == ()
    assert tab.selection_model is None
    assert _heading(tab) == "Library Invalid"


# --- combo / independent / exact --------------------------------------------


def test_combo_lists_only_variable_profiles(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)
    tab.on_library_changed("VALID")

    combo = tab.row("elbow_torque").combo
    assert [combo.itemText(i) for i in range(combo.count())] == ["None", "A", "C", "D"]


def test_independent_selection_does_not_touch_other_variables(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)
    tab.on_library_changed("VALID")

    _activate(tab.row("force_x"), "C")

    assert tab.selection_model.get("force_x") == "C"
    assert tab.selection_model.get("force_y") is None
    assert tab.selection_model.get("elbow_torque") is None
    assert tab.row("force_y").mini_waveform() is None
    assert tab.row("elbow_torque").mini_waveform() is None


def test_exact_waveform_in_mini_and_detail(qtbot, loaded_stub_backend, sample_waveforms):
    tab = _make_tab(qtbot, loaded_stub_backend)
    tab.on_library_changed("VALID")

    _activate(tab.row("force_x"), "C")

    expected = sample_waveforms[("force_x", "C")]
    assert np.array_equal(tab.row("force_x").mini_waveform(), expected)
    assert np.array_equal(tab.detail_panel.displayed_waveform(), expected)


# --- detail ------------------------------------------------------------------


def test_detail_follows_focus_and_header_and_limits(qtbot, loaded_stub_backend, sample_waveforms):
    tab = _make_tab(qtbot, loaded_stub_backend)
    tab.show()
    tab.on_library_changed("VALID")

    _activate(tab.row("force_x"), "C")
    assert tab.focused_variable() == "force_x"
    assert tab.detail_panel.header_text() == "force_x · profile C · N · 100 Hz · 2.0 s · 200 samples"
    assert len(tab.detail_panel.limit_lines()) == 2

    _activate(tab.row("force_y"), "B")
    qtbot.mouseClick(tab.row("elbow_torque"), Qt.MouseButton.LeftButton)

    assert tab.focused_variable() == "elbow_torque"
    assert len(_focused_rows(tab)) == 1
    assert tab.selection_model.get("force_x") == "C"
    assert tab.selection_model.get("force_y") == "B"
    assert tab.selection_model.get("elbow_torque") is None
    assert tab.detail_panel.header_text() == "elbow_torque · None"

    qtbot.mouseClick(tab.row("force_y"), Qt.MouseButton.LeftButton)
    assert np.array_equal(
        tab.detail_panel.displayed_waveform(), sample_waveforms[("force_y", "B")]
    )
    assert len(tab.detail_panel.limit_lines()) == 0


def test_mini_none_clears_previews(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)
    tab.on_library_changed("VALID")
    _activate(tab.row("force_x"), "C")

    _activate(tab.row("force_x"), None)

    assert tab.row("force_x").mini_waveform() is None
    assert tab.detail_panel.displayed_waveform() is None
    assert tab.detail_panel.header_text() == "force_x · None"
    assert tab.selection_model.get("force_x") is None


# --- splitter ----------------------------------------------------------------


def test_splitter_orientation_follows_width(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)
    tab.on_library_changed("VALID")
    splitter = _child(tab, QSplitter, "perturbationsContent")

    tab.resize(800, 600)
    tab.show()
    qtbot.waitExposed(tab)
    assert splitter.orientation() == Qt.Orientation.Vertical

    tab.resize(1200, 800)
    assert splitter.orientation() == Qt.Orientation.Horizontal


# --- integration -------------------------------------------------------------


def test_integration_load_select_replace_end_to_end(qtbot, monkeypatch, make_library_zip):
    window, setup, tab = _window(qtbot, MockBackend())
    path = make_library_zip()
    _patch_dialog(monkeypatch, (str(path), "Perturbation library (*.zip)"))
    _child(setup, QPushButton, "openLibraryButton").click()
    _child(setup, QPushButton, "loadValidateButton").click()

    assert tab.selection_model is not None
    assert [r.variable_name for r in tab.rows()] == ["force_x", "force_y"]

    _activate(tab.row("force_y"), "B")

    expected = np.array([-1.0, -1.5, -2.0, -2.5])
    assert np.array_equal(tab.row("force_y").mini_waveform(), expected)
    assert np.array_equal(tab.detail_panel.displayed_waveform(), expected)
    assert tab.selection_model.get("force_x") is None

    monkeypatch.setattr(setup_tab_module, "confirm_replace_library", lambda *a: True)
    _patch_dialog(monkeypatch, ("", ""))
    _child(setup, QPushButton, "replaceLibraryButton").click()

    assert _heading(tab) == "No library loaded"
    assert tab.selection_model is None
    assert tab.rows() == ()


def test_integration_exception_after_valid_load_shows_empty_page(
    qtbot, monkeypatch, stub_backend, sample_metadata, sample_waveforms
):
    stub_backend.load_result = LibraryLoadResult(ok=True, issues=(), metadata=sample_metadata)
    stub_backend.waveforms = sample_waveforms
    window, setup, tab = _window(qtbot, stub_backend)
    _patch_dialog(monkeypatch, ("lib.zip", "Perturbation library (*.zip)"))
    _child(setup, QPushButton, "openLibraryButton").click()
    _child(setup, QPushButton, "loadValidateButton").click()
    assert len(tab.rows()) == 3

    seen: list[tuple] = []

    def record(*args):
        seen.append((len(tab.rows()), tab.selection_model))

    monkeypatch.setattr(setup_tab_module, "show_unexpected_error", record)
    stub_backend.load_exception = RuntimeError("boom")
    _child(setup, QPushButton, "loadValidateButton").click()

    assert seen == [(0, None)]
    assert _heading(tab) == "Library Invalid"


# --- review fixes (WR-01, WR-02) ---------------------------------------------


def _zoom(tab):
    vb = tab.detail_panel._vb
    vb.setXRange(0.5, 0.9, padding=0)
    vb.setYRange(-1.0, 1.0, padding=0)
    return tuple(tuple(r) for r in vb.viewRange())


def test_refocusing_focused_row_preserves_zoom(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)
    _activate(tab.row("force_x"), "B")
    zoomed = _zoom(tab)
    row = tab.row("force_x")

    row._emit_focus()  # combo press / focus-in / row press
    row._mini.clicked.emit()  # mini-plot click

    assert tab.focused_variable() == "force_x"
    assert tuple(tuple(r) for r in tab.detail_panel._vb.viewRange()) == zoomed


def test_profile_change_on_focused_row_still_resets_view(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)
    _activate(tab.row("force_x"), "B")
    zoomed = _zoom(tab)

    _activate(tab.row("force_x"), "C")

    assert tuple(tuple(r) for r in tab.detail_panel._vb.viewRange()) != zoomed
    assert tab.detail_panel.displayed_waveform() is not None
    np.testing.assert_array_equal(
        tab.detail_panel.displayed_waveform(), loaded_stub_backend.waveforms[("force_x", "C")]
    )


def test_focusing_other_row_still_refreshes_detail(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)
    _activate(tab.row("force_x"), "B")
    _activate(tab.row("force_y"), "A")
    tab.row("force_x")._emit_focus()
    _zoom(tab)

    tab.row("force_y")._emit_focus()

    assert tab.focused_variable() == "force_y"
    assert tab.detail_panel.current_variable() == "force_y"
    np.testing.assert_array_equal(
        tab.detail_panel.displayed_waveform(), loaded_stub_backend.waveforms[("force_y", "A")]
    )


def test_waveform_failure_keeps_previous_selection(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)
    _activate(tab.row("force_x"), "B")
    del loaded_stub_backend.waveforms[("force_x", "C")]

    _activate(tab.row("force_x"), "C")  # must not raise

    assert tab.selection_model.get("force_x") == "B"
    row = tab.row("force_x")
    assert row.selected_profile() == "B"
    np.testing.assert_array_equal(
        row.mini_waveform(), loaded_stub_backend.waveforms[("force_x", "B")]
    )
    np.testing.assert_array_equal(
        tab.detail_panel.displayed_waveform(), loaded_stub_backend.waveforms[("force_x", "B")]
    )


def test_waveform_failure_from_none_stays_none(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)
    del loaded_stub_backend.waveforms[("force_x", "C")]

    _activate(tab.row("force_x"), "C")

    assert tab.selection_model.get("force_x") is None
    assert tab.row("force_x").selected_profile() is None
    assert tab.row("force_x").mini_waveform() is None
    assert tab.detail_panel.displayed_waveform() is None


# --- guard -------------------------------------------------------------------


def test_guard_source_has_no_backend_internals_or_hardcoded_profiles():
    lines = [
        line
        for line in SOURCE_PATH.read_text(encoding="utf-8").splitlines()
        if not line.lstrip().startswith("#")
    ]
    source = "\n".join(lines)
    for banned in ("mock_backend", "LoadedLibrary", "setConfigOption", '"A", "B"', "A–F", "A-F"):
        assert banned not in source, banned
