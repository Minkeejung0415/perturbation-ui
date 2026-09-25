"""Cross-tab persistence contract tests for the status strip (Plan 01-02).

Proves the status banner is a single, genuinely persistent widget instance —
never a child of the tab widget, unchanged in identity and displayed text no
matter which of the five tabs is active (D-01, UISH-02).

Deliberately does not assert on specific status-field strings or on the
number of labels inside the banner: Plan 01-03 runs concurrently and adds
more fields to StatusBanner using the same `_add_field` helper. Only the
banner's *current* text (whatever it is) must remain unchanged across tab
switches.
"""

from __future__ import annotations

from PySide6.QtWidgets import QLabel

from perturbation_ui.backend.mock_backend import MockBackend
from perturbation_ui.main_window import MainWindow
from perturbation_ui.widgets.status_banner import StatusBanner


def _make_shown_window(qtbot):
    window = MainWindow(MockBackend())
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)
    return window


def test_single_banner_instance(qtbot):
    window = _make_shown_window(qtbot)

    assert len(window.findChildren(StatusBanner)) == 1


def test_banner_is_sibling_of_tabs(qtbot):
    window = _make_shown_window(qtbot)

    assert window.tabs.isAncestorOf(window.status_banner) is False
    assert window.status_banner.parent().objectName() == "centralWidget"


def test_banner_above_tabs_in_layout(qtbot):
    window = _make_shown_window(qtbot)

    central = window.centralWidget()
    layout = central.layout()

    assert layout.itemAt(0).widget() is window.status_banner

    tabs_index = None
    for i in range(layout.count()):
        if layout.itemAt(i).widget() is window.tabs:
            tabs_index = i
            break

    assert tabs_index is not None
    assert tabs_index > 0


def test_banner_identity_survives_tab_switches(qtbot):
    window = _make_shown_window(qtbot)

    banner_id = id(window.status_banner)

    for i in range(window.tabs.count()):
        window.tabs.setCurrentIndex(i)
        assert id(window.status_banner) == banner_id


def test_banner_text_identical_on_every_tab(qtbot):
    window = _make_shown_window(qtbot)

    def captured_texts():
        return [label.text() for label in window.status_banner.findChildren(QLabel)]

    window.tabs.setCurrentIndex(0)
    baseline = captured_texts()

    for i in range(window.tabs.count()):
        window.tabs.setCurrentIndex(i)
        assert captured_texts() == baseline


def test_banner_visible_on_every_tab(qtbot):
    window = _make_shown_window(qtbot)

    for i in range(window.tabs.count()):
        window.tabs.setCurrentIndex(i)
        assert window.status_banner.isVisible() is True
