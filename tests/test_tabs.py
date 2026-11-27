"""Tab-shell contract tests for Plan 01-02, extended by Plan 03.1-06.

Defines the observable contract for the full seven-tab shell: exact tab
labels and order (D-06, UISH-01), Setup active by default (D-07), every tab
switchable, and every placeholder tab showing a descriptive, roadmap-free
placeholder message (D-05, D-06).
"""

from __future__ import annotations

from PySide6.QtWidgets import QLabel

from perturbation_ui.backend.mock_backend import MockBackend
from perturbation_ui.main_window import MainWindow
from perturbation_ui.widgets.tabs.generator_tab import GeneratorTab
from perturbation_ui.widgets.tabs.live_monitor_tab import LiveMonitorTab
from perturbation_ui.widgets.tabs.parameters_tab import ParametersTab
from perturbation_ui.widgets.tabs.perturbations_tab import PerturbationsTab
from perturbation_ui.widgets.tabs.results_tab import ResultsTab
from perturbation_ui.widgets.tabs.safety_tab import SafetyTab
from perturbation_ui.widgets.tabs.schedule_tab import ScheduleTab
from perturbation_ui.widgets.tabs.setup_tab import SetupTab
from perturbation_ui.widgets.tabs.synchronization_tab import SynchronizationTab

EXPECTED_LABELS = [
    "Parameters",
    "Setup",
    "Generator",
    "Synchronization",
    "Perturbations",
    "Schedule",
    "Live Monitor",
    "Safety",
    "Results",
]
EXPECTED_CLASSES = [
    ParametersTab,
    SetupTab,
    GeneratorTab,
    SynchronizationTab,
    PerturbationsTab,
    ScheduleTab,
    LiveMonitorTab,
    SafetyTab,
    ResultsTab,
]

BANNED_SUBSTRINGS = ["phase", "v1", "v2", "milestone", "todo", "tbd"]


def test_nine_tabs_present(qtbot):
    window = MainWindow(MockBackend())
    qtbot.addWidget(window)

    assert window.tabs.count() == 9


def test_tab_labels_and_order(qtbot):
    window = MainWindow(MockBackend())
    qtbot.addWidget(window)

    labels = [window.tabs.tabText(i) for i in range(window.tabs.count())]
    assert labels == EXPECTED_LABELS


def test_tab_widget_classes(qtbot):
    window = MainWindow(MockBackend())
    qtbot.addWidget(window)

    for i, expected_class in enumerate(EXPECTED_CLASSES):
        assert isinstance(window.tabs.widget(i), expected_class)


def test_parameters_is_default_tab(qtbot):
    window = MainWindow(MockBackend())
    qtbot.addWidget(window)

    assert window.tabs.currentIndex() == 0
    assert isinstance(window.tabs.currentWidget(), ParametersTab)


def test_every_tab_is_switchable(qtbot):
    window = MainWindow(MockBackend())
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)

    for i in range(window.tabs.count()):
        window.tabs.setCurrentIndex(i)
        assert window.tabs.currentIndex() == i
        assert window.tabs.currentWidget().isVisible() is True


def test_every_tab_has_descriptive_placeholder(qtbot):
    window = MainWindow(MockBackend())
    qtbot.addWidget(window)

    # Parameters and Setup are real interactive tabs and have no placeholder.
    assert window.tabs.widget(0).findChild(QLabel, "placeholderMessage") is None
    assert window.tabs.widget(1).findChild(QLabel, "placeholderMessage") is None
    # The Generator tab is real since Phase 3.2 and has no placeholder either.
    assert window.tabs.widget(2).findChild(QLabel, "placeholderMessage") is None
    # The Perturbations tab is real since Phase 3 and has no placeholder either.
    assert window.tabs.widget(3).findChild(QLabel, "placeholderMessage") is None
    # The Schedule tab is real since Phase 3.1 and has no placeholder either.
    assert window.tabs.widget(4).findChild(QLabel, "placeholderMessage") is None

    for i in range(7, window.tabs.count()):
        expected_label = EXPECTED_LABELS[i]
        tab_widget = window.tabs.widget(i)
        label = tab_widget.findChild(QLabel, "placeholderMessage")
        assert label is not None
        assert label.text() != ""
        assert expected_label in label.text()


def test_placeholder_copy_has_no_roadmap_references(qtbot):
    window = MainWindow(MockBackend())
    qtbot.addWidget(window)

    for i in range(7, window.tabs.count()):
        tab_widget = window.tabs.widget(i)
        label = tab_widget.findChild(QLabel, "placeholderMessage")
        lowered = label.text().lower()
        for banned in BANNED_SUBSTRINGS:
            assert banned not in lowered
