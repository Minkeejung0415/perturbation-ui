"""ParametersTab: staging, Update/Revert, error panel, locks, custom rows."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtWidgets import QCheckBox, QComboBox, QFrame, QLabel, QLineEdit, QPushButton

from perturbation_ui.backend.mock_backend import MockBackend
from perturbation_ui.backend import parameters
from perturbation_ui.main_window import MainWindow
from perturbation_ui.widgets.tabs import parameters_tab as pt
from perturbation_ui.widgets.tabs.parameters_tab import ParametersTab


@pytest.fixture
def tab(qtbot, stub_backend):
    stub_backend.experiment_state = "READY"
    widget = ParametersTab(stub_backend)
    qtbot.addWidget(widget)
    widget.show()
    return widget


def _edit(tab, key):
    return tab.findChild(QLineEdit, f"param_{key}")


def _type(tab, key, text):
    edit = _edit(tab, key)
    edit.setText(text)
    edit.textEdited.emit(text)


def _banner(tab):
    return tab.findChild(QLabel, "parametersUnappliedBanner")


def _panel(tab):
    return tab.findChild(QFrame, "parametersErrorPanel")


def _click(tab, name):
    tab.findChild(QPushButton, name).click()


def test_main_window_first_tab_and_label(qtbot):
    window = MainWindow(MockBackend())
    qtbot.addWidget(window)
    assert window.tabs.tabText(0) == "Parameters"
    assert isinstance(window.tabs.widget(0), ParametersTab)
    assert window.tabs.currentIndex() == 0
    assert window.tabs.count() == 8


def test_main_window_tab_label_marks_dirty_and_clears(qtbot):
    window = MainWindow(MockBackend())
    qtbot.addWidget(window)
    tab = window.tabs.widget(0)
    _type(tab, "leg_length", "0.7")
    assert window.tabs.tabText(0) == pt.DIRTY_TAB_LABEL == "Parameters *"
    _click(tab, "parametersRevertButton")
    assert window.tabs.tabText(0) == "Parameters"


@pytest.mark.parametrize("direction", ["lower", "upper"])
def test_soft_angle_tooltip_describes_gravity_and_motion(qtbot, stub_backend, tmp_path, monkeypatch, direction):
    monkeypatch.setattr(
        parameters, "SCHEMA_PATH", Path(parameters.__file__).with_name("parameter_schema.yaml"))
    stub_backend.parameter_store = parameters.ParameterStore(tmp_path / "parameters.yaml")
    stub_backend.experiment_state = "READY"
    tab = ParametersTab(stub_backend)
    qtbot.addWidget(tab)
    editor = _edit(tab, f"inverted_pendulum.{direction}_pendulum_angle_rad")
    caption = next(label for label in tab.findChildren(QLabel)
                   if label.text() == f"Soft {direction} angle")
    note = caption.toolTip()
    assert "gravity calculation" in note
    assert "backboard can move beyond" in note
    assert editor.toolTip() == note
    stub_backend.experiment_state = "RUNNING"
    tab.refresh_locks()
    assert editor.toolTip().startswith(note)
    assert "locked" in editor.toolTip()


def test_edit_is_staged_and_revert_restores(tab, stub_backend):
    assert not _banner(tab).isVisible()
    _type(tab, "leg_length", "0.7")
    assert stub_backend.parameter_update_calls == []
    assert _banner(tab).isVisible() and _banner(tab).text() == pt.UNAPPLIED_TEXT
    assert tab.has_unapplied_changes()
    _click(tab, "parametersRevertButton")
    assert _edit(tab, "leg_length").text() == "0.819"
    assert not _banner(tab).isVisible() and not tab.has_unapplied_changes()


def test_editing_back_to_applied_value_clears_staging(tab):
    _type(tab, "leg_length", "0.7")
    _type(tab, "leg_length", "0.819")
    assert not tab.has_unapplied_changes()


def test_update_applies_once_and_clears(tab, stub_backend):
    _type(tab, "leg_length", "0.7")
    _click(tab, "parametersUpdateButton")
    assert len(stub_backend.parameter_update_calls) == 1
    assert not _banner(tab).isVisible() and not _panel(tab).isVisible()
    assert _edit(tab, "leg_length").text() == "0.7"
    assert not tab.has_unapplied_changes()


def test_update_rejected_shows_error_panel_and_keeps_staging(tab):
    _type(tab, "leg_length", "abc")
    _click(tab, "parametersUpdateButton")
    assert _panel(tab).isVisible()
    assert tab.findChild(QLabel, "parametersErrorHeading").text() == "Parameter Update Rejected"
    assert tab.findChild(QLabel, "parametersIssueCount").text() == "1 issue found:"
    lines = tab.findChild(QLabel, "violationList").text().splitlines()
    assert len(lines) == 1 and lines[0].startswith("✕ ") and "leg_length" in lines[0]
    assert tab.has_unapplied_changes() and _banner(tab).isVisible()
    _type(tab, "leg_length", "0.7")
    _click(tab, "parametersUpdateButton")
    assert not _panel(tab).isVisible()


def test_multiple_issue_count(tab):
    _type(tab, "leg_length", "abc")
    _type(tab, "trunk_length", "xyz")
    _click(tab, "parametersUpdateButton")
    assert tab.findChild(QLabel, "parametersIssueCount").text() == "2 issues found:"


def test_load_issues_shown_on_construction(qtbot, stub_backend, tmp_path):
    from perturbation_ui.backend.parameters import ParameterStore

    bad = tmp_path / "bad.yaml"
    bad.write_text("a: [", encoding="utf-8")
    stub_backend.parameter_store = ParameterStore(bad)
    widget = ParametersTab(stub_backend)
    qtbot.addWidget(widget)
    widget.show()
    assert _panel(widget).isVisible()
    assert widget.findChild(QLabel, "parametersErrorHeading").text() == "Parameters File Invalid"
    assert widget.findChild(QLabel, "violationList").text().startswith("✕ ")


def test_unsupported_marker_and_mapping_caption(tab):
    for key in ("leg_length", "torque_addition"):
        label = tab.findChild(QLabel, f"unsupported_{key}")
        assert label is not None and label.text() == "not yet supported by controller"
    assert tab.findChild(QLabel, "unsupported_inverted_pendulum.viscosity") is None
    assert tab.findChild(QLabel, "mapping_inverted_pendulum.viscosity").text() == "inverted_pendulum / viscosity"
    assert isinstance(tab.findChild(QCheckBox, "param_inverted_pendulum.is_male"), QCheckBox)


def test_read_only_limits_have_no_editor(tab):
    assert tab.findChild(QLineEdit, "param_ap_upper_limit") is None
    assert tab.findChild(QLabel, "param_ap_upper_limit").text() == "6.0"


def _fill_add(tab, **kw):
    vals = dict(key="my_param", label="My param", unit="x", value="1", min="0", max="10")
    vals.update(kw)
    for field, name in (("key", "addKey"), ("label", "addLabel"), ("unit", "addUnit"),
                        ("value", "addValue"), ("min", "addMin"), ("max", "addMax")):
        tab.findChild(QLineEdit, name).setText(vals[field])
    tab.findChild(QPushButton, "addParameterButton").click()


def test_add_custom_parameter_and_remove(tab):
    combo = tab.findChild(QComboBox, "addCategory")
    assert [combo.itemText(i) for i in range(combo.count())] == ["Fixed", "Before"]
    _fill_add(tab)
    assert tab.has_unapplied_changes()
    _click(tab, "parametersUpdateButton")
    assert not _panel(tab).isVisible()
    assert _edit(tab, "my_param").text() == "1.0"
    assert tab.findChild(QLabel, "unsupported_my_param") is not None
    assert tab.findChild(QPushButton, "remove_my_param") is not None
    assert tab.findChild(QPushButton, "remove_leg_length") is None
    tab.findChild(QPushButton, "remove_my_param").click()
    assert tab.has_unapplied_changes()
    _click(tab, "parametersUpdateButton")
    assert _edit(tab, "my_param") is None


def test_bad_custom_parameter_reported(tab):
    _fill_add(tab, key="Bad Key")
    _click(tab, "parametersUpdateButton")
    assert _panel(tab).isVisible()
    assert "Bad Key" in tab.findChild(QLabel, "violationList").text()


@pytest.mark.parametrize("state,enabled", [("READY", True), ("IDLE", True), ("RUNNING", False), ("ARMED", False)])
def test_lock_display(qtbot, stub_backend, state, enabled):
    stub_backend.experiment_state = state
    widget = ParametersTab(stub_backend)
    qtbot.addWidget(widget)
    assert _edit(widget, "leg_length").isEnabled() is enabled
    assert _edit(widget, "torque_addition").isEnabled() is enabled
    assert widget.findChild(QCheckBox, "param_inverted_pendulum.is_male").isEnabled() is enabled


def test_refresh_locks_rereads_backend(tab, stub_backend):
    assert _edit(tab, "torque_addition").isEnabled()
    stub_backend.experiment_state = "RUNNING"
    tab.refresh_locks()
    assert not _edit(tab, "torque_addition").isEnabled()
    stub_backend.parameter_store.lock_fixed()
    stub_backend.experiment_state = "READY"
    tab.refresh_locks()
    assert not _edit(tab, "leg_length").isEnabled()
    assert _edit(tab, "torque_addition").isEnabled()


def test_armed_with_staged_edits_escalates_and_never_applies(tab, stub_backend):
    _type(tab, "torque_addition", "2")
    stub_backend.experiment_state = "ARMED"
    tab.on_run_state_changed("ARMED")
    assert _banner(tab).isVisible() and _banner(tab).text() == pt.ARMED_UNAPPLIED_TEXT
    assert stub_backend.parameter_update_calls == []
    assert tab.has_unapplied_changes()
    stub_backend.experiment_state = "READY"
    tab.on_run_state_changed("READY")
    assert _banner(tab).text() == pt.UNAPPLIED_TEXT
