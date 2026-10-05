"""The ExpMaster main window: persistent status strip above a tabbed workspace.

D-01: the status banner is a sibling of the tab widget in the central layout,
never a child of it, so navigation can never hide the ABORT control.
"""

from __future__ import annotations

from PySide6.QtWidgets import QFrame, QMainWindow, QTabWidget, QVBoxLayout, QWidget

from perturbation_ui.backend.interface import BackendInterface
from perturbation_ui.widgets.status_banner import StatusBanner
from perturbation_ui.widgets.tabs.generator_tab import (
    LOAD_OUTCOME_DECLINED,
    LOAD_OUTCOME_FAILED,
    LOAD_OUTCOME_LOADED,
    GeneratorTab,
)
from perturbation_ui.widgets.tabs.live_monitor_tab import LiveMonitorTab
from perturbation_ui.widgets.tabs.perturbations_tab import PerturbationsTab
from perturbation_ui.widgets.tabs.results_tab import ResultsTab
from perturbation_ui.widgets.tabs.safety_tab import SafetyTab
from perturbation_ui.widgets.tabs.schedule_tab import ScheduleTab
from perturbation_ui.widgets.tabs.setup_tab import STATUS_VALID, SetupTab

# Module-level ordered tab registry. Setup is active by default (D-07).
TAB_SPECS: list[tuple[type[QWidget], str]] = [
    (SetupTab, "Setup"),
    (GeneratorTab, "Generator"),
    (PerturbationsTab, "Perturbations"),
    (ScheduleTab, "Schedule"),
    (LiveMonitorTab, "Live Monitor"),
    (SafetyTab, "Safety"),
    (ResultsTab, "Results"),
]


class MainWindow(QMainWindow):
    """QMainWindow whose central widget holds [StatusBanner, QTabWidget]."""

    def __init__(self, backend: BackendInterface) -> None:
        super().__init__()

        self.backend = backend

        self.setWindowTitle("ExpMaster")
        self.resize(1280, 800)
        self.setMinimumSize(1024, 640)

        central = QWidget()
        central.setObjectName("centralWidget")
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.status_banner = StatusBanner(backend)
        layout.addWidget(self.status_banner)

        banner_separator = QFrame()
        banner_separator.setObjectName("bannerSeparator")
        banner_separator.setFrameShape(QFrame.Shape.HLine)
        layout.addWidget(banner_separator)

        self.tabs = QTabWidget()
        self.tabs.setObjectName("mainTabs")
        self.tabs.setDocumentMode(True)
        layout.addWidget(self.tabs, 1)

        self._build_tabs()
        self.tabs.setCurrentIndex(0)

        self.setCentralWidget(central)

    def _build_tabs(self) -> None:
        """Populate `self.tabs` from the module-level `TAB_SPECS` registry.

        Setup, Perturbations and Schedule take the backend; the Generator tab
        takes none (it never touches the loaded library, D-01). Setup's
        `library_changed` drives both: the Perturbations tab resets its
        selections on every library change (D-09) and shows the empty state
        for a non-VALID library (D-11), while the Schedule tab re-validates its
        kept steps against the new library and never resets them (D-14).
        """
        built: dict[type[QWidget], QWidget] = {}
        for tab_class, label in TAB_SPECS:
            if tab_class in (SetupTab, PerturbationsTab, ScheduleTab):
                widget = tab_class(self.backend)
            else:
                widget = tab_class()
            built[tab_class] = widget
            self.tabs.addTab(widget, label)
        built[SetupTab].library_changed.connect(built[PerturbationsTab].on_library_changed)
        built[SetupTab].library_changed.connect(built[ScheduleTab].on_library_changed)
        self._setup_tab = built[SetupTab]
        self._generator_tab = built[GeneratorTab]
        built[GeneratorTab].library_saved.connect(self._on_generated_library_saved)

    def _on_generated_library_saved(self, path: str) -> None:
        """Load a Generator-saved library through Setup and report the outcome back.

        A Qt slot's return value is discarded, so the outcome flows back by this
        explicit call. Setup asks before replacing a VALID library (D-27).
        """
        if not self._setup_tab.load_path_replacing(path):
            outcome = LOAD_OUTCOME_DECLINED
        elif self._setup_tab.status == STATUS_VALID:
            outcome = LOAD_OUTCOME_LOADED
        else:
            outcome = LOAD_OUTCOME_FAILED
        self._generator_tab.show_load_outcome(path, outcome)
