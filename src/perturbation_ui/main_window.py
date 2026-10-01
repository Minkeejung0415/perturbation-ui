"""The ExpMaster main window: persistent status strip above a tabbed workspace.

D-01: the status banner is a sibling of the tab widget in the central layout,
never a child of it, so navigation can never hide the ABORT control.
"""

from __future__ import annotations

from PySide6.QtWidgets import QFrame, QMainWindow, QTabWidget, QVBoxLayout, QWidget

from perturbation_ui.backend.interface import BackendInterface
from perturbation_ui.widgets.status_banner import StatusBanner
from perturbation_ui.widgets.tabs.live_monitor_tab import LiveMonitorTab
from perturbation_ui.widgets.tabs.perturbations_tab import PerturbationsTab
from perturbation_ui.widgets.tabs.results_tab import ResultsTab
from perturbation_ui.widgets.tabs.safety_tab import SafetyTab
from perturbation_ui.widgets.tabs.setup_tab import SetupTab

# Module-level ordered tab registry. Setup is active by default (D-07).
TAB_SPECS: list[tuple[type[QWidget], str]] = [
    (SetupTab, "Setup"),
    (PerturbationsTab, "Perturbations"),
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

        Setup and Perturbations take the backend; Setup's `library_changed`
        drives the Perturbations tab so every library change resets its
        selections (D-09) and a non-VALID library shows the empty state (D-11).
        """
        built: dict[type[QWidget], QWidget] = {}
        for tab_class, label in TAB_SPECS:
            if tab_class in (SetupTab, PerturbationsTab):
                widget = tab_class(self.backend)
            else:
                widget = tab_class()
            built[tab_class] = widget
            self.tabs.addTab(widget, label)
        built[SetupTab].library_changed.connect(built[PerturbationsTab].on_library_changed)
