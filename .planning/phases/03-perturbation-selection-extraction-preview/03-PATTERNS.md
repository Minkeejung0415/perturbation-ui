# Phase 3: Perturbation Selection, Extraction & Preview - Pattern Map

**Mapped:** 2026-10-01
**Files analyzed:** 18 (6 new source, 5 modified source, 7 test files: 4 new, 3 modified)
**Analogs found:** 16 / 18 (the pyqtgraph plot widgets and the pure range/format helpers have no in-repo analog; use 03-RESEARCH Patterns 4-7)

Line numbers refer to the files as of this mapping (HEAD f9a898f). `.cursor/rules/` was not consulted (CLAUDE.md rules are carried in the context: Qt-free `backend/`, no concrete backend in `widgets/`, `(variable, profile)` identity, no hardcoded profile letters/variable counts).

## File Classification

| New/Modified File | Role | Data Flow | Closest Analog | Match Quality |
|-------------------|------|-----------|----------------|---------------|
| `src/perturbation_ui/backend/interface.py` (add `get_waveform`) | Protocol | request-response | same file (extend; lines 59-69) | exact |
| `src/perturbation_ui/backend/mock_backend.py` (add `get_waveform`) | service | request-response | same file (`get_library_metadata`, lines 125-129) | exact |
| `src/perturbation_ui/backend/selection.py` (NEW `SelectionModel`) | model (Qt-free state) | transform / in-memory state | `backend/library/models.py` (DTO style) + `MockBackend._library` state handling | role-match |
| `src/perturbation_ui/backend/preview.py` (NEW `compute_y_range`, `waveform_stats`, format helpers) | utility (pure) | transform | `setup_tab.py::format_profile_ids` (lines 100-115, pure module-level formatter) | role-match |
| `src/perturbation_ui/widgets/tabs/perturbations_tab.py` (REWRITE) | component | event-driven + request-response | `widgets/tabs/setup_tab.py` | role-match (best available) |
| `src/perturbation_ui/widgets/tabs/perturbations_parts.py` (NEW, optional `VariableRow`, `MiniPlot`, `DetailPanel`) | component | event-driven | `setup_tab.py` builders (`_build_invalid_panel`, `_caption`, `_group`) | role-match |
| `src/perturbation_ui/widgets/tabs/setup_tab.py` (add `library_changed = Signal(str)` + emits) | component | event-driven (pub-sub) | same file (`_on_load_clicked`, `_on_replace_clicked`, lines 411-479) | exact |
| `src/perturbation_ui/main_window.py` (`_build_tabs` wiring) | controller | event-driven wiring | same file (lines 216-220) | exact |
| `tests/conftest.py` (StubBackend `get_waveform`, `waveforms`, sample fixtures) | test fixture | request-response | same file (`StubBackend`, lines 73-147) | exact |
| `tests/test_selection_model.py` (NEW) | test (pure) | transform | `tests/test_backend_library.py` / `tests/test_library_manifest.py` | role-match |
| `tests/test_preview_helpers.py` (NEW) | test (pure) | transform | `tests/test_backend_library.py` (pure style) | role-match |
| `tests/test_backend_waveforms.py` (NEW) | test | request-response | `tests/test_backend_library.py` | exact |
| `tests/test_perturbations_tab.py` (NEW) | test (pytest-qt) | event-driven | `tests/test_setup_tab.py` | exact |
| `tests/test_tabs.py` (MODIFY) | test | request-response | same file (lines 68-93) | exact |
| `tests/test_setup_tab.py` (MODIFY, add `library_changed` assertions) | test (pytest-qt) | event-driven | same file (lines 80-110 helpers) | exact |
| `tests/test_architecture.py` (no change; must stay green) | test (AST guard) | - | same file | exact |
| mini/detail `pg.PlotWidget`, `pg.InfiniteLine` limit lines, `QStackedLayout` None pages | component | streaming/visual | none | none |
| `compute_y_range` flat/limits algorithm | utility | transform | none (RESEARCH Pattern 6) | none |

## Pattern Assignments

### `src/perturbation_ui/backend/interface.py` (Protocol, request-response)

**Analog:** same file. Extend the `@runtime_checkable` Protocol; keep one-line docstring + `...` body.

**Existing imports / shell** (lines 24-33):
```python
from __future__ import annotations

from typing import Protocol, runtime_checkable

from perturbation_ui.backend.library.models import LibraryLoadResult, LibraryMetadata


@runtime_checkable
class BackendInterface(Protocol):
    """Contract for anything that can supply live experiment/hardware state."""
```

**Existing library methods to sit beside** (lines 59-69):
```python
    def load_library(self, path: str) -> LibraryLoadResult:
        """Load and strictly validate the library ZIP at `path`."""
        ...

    def get_library_metadata(self) -> LibraryMetadata | None:
        """Return the currently loaded VALID library's metadata, or None."""
        ...

    def clear_library(self) -> None:
        """Drop any currently loaded library."""
        ...
```

**Add** (numpy under `TYPE_CHECKING`, exactly as `models.py` lines 14-19 does, because `from __future__ import annotations` is already present):
```python
if TYPE_CHECKING:
    import numpy as np

    def get_waveform(self, variable: str, profile: str) -> np.ndarray:
        """Return the read-only float64 waveform for (variable, profile); KeyError if absent."""
        ...
```
(the method goes inside the class; only the `import numpy as np` sits under `TYPE_CHECKING`).

**Docstring edit:** lines 18-21 end with "Waveform arrays are deliberately not exposed until Phase 3." Replace with a sentence saying `get_waveform` now returns read-only arrays. Identity is always `(variable, profile)`.

---

### `src/perturbation_ui/backend/mock_backend.py` (service, request-response)

**Analog:** same file.

**Pattern to copy** (lines 125-129):
```python
    def get_library_metadata(self) -> LibraryMetadata | None:
        return self._library.metadata if self._library is not None else None

    def clear_library(self) -> None:
        self._library = None
```

**Add** (RESEARCH Pattern 1; arrays already `writeable=False` per `waveforms.py:253`, so return the stored array, zero copy):
```python
    def get_waveform(self, variable: str, profile: str) -> np.ndarray:
        if self._library is None:
            raise KeyError((variable, profile))
        return self._library.waveforms[(variable, profile)]
```
`np` only needed under `TYPE_CHECKING` here as well. Note `load_library` (lines 117-123) sets `self._library = None` before parsing, so after an INVALID reload `get_waveform` raises KeyError and `get_library_metadata()` is None; this is what D-11 relies on. Do not touch the six status getters (asserted byte-for-byte by `test_status_banner.py` / `test_shell_smoke.py`). `MockBackend` stays zero-arg and is still imported only by `main.py`.

---

### `src/perturbation_ui/backend/selection.py` (NEW: model, Qt-free in-memory state)

**Analog:** `backend/library/models.py` for header/docstring/typing style, and the `LibraryMetadata`/`VariableInfo` DTOs it consumes.

**Header pattern** (`models.py` lines 1-19):
```python
"""Frozen data-transfer objects for library loading and validation results.
...
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping
```

**Copy / adapt:**
- Docstring citing PERT-01, D-02, D-09; `from __future__ import annotations`; import `LibraryMetadata` from `perturbation_ui.backend.library.models` (Qt-free).
- Build state from metadata only: `{v.name: v.profiles for v in metadata.variables}`, `_order = tuple(v.name ...)` (manifest order), `_sel = dict.fromkeys(_order)` (all None, D-02). Skeleton in 03-RESEARCH Pattern 2 (`select` raising `ValueError` for a profile the variable lacks, `KeyError` for an unknown variable, `get`, `selections()` returning `tuple[tuple[str, str | None], ...]` for Phase 4, `reset`).
- Identity is `(variable, profile)`; never key by profile alone. No literal `"A"`..`"F"` and no fixed variable count anywhere.
- Place directly in `backend/` (NOT in `backend/library/`): `test_backend_package_is_qt_free` (`tests/test_architecture.py` lines 139-146) auto-covers it, and the `backend/library` guard (lines 149-190: needs >= 6 modules; bans names `extract`, `extractall`, `load_all`, `safe_load`, ...) is not affected. Also avoid the identifier `extract` anywhere in `backend/library/`.
- The tab creates a NEW `SelectionModel` per library change (D-09 true by construction, also on reload of an identical library; RESEARCH Pitfall 9).

---

### `src/perturbation_ui/backend/preview.py` (NEW: utility, pure transform)

**Analog:** `format_profile_ids` in `setup_tab.py` (lines 100-115), the repo's only pure formatter:
```python
def format_profile_ids(ids: tuple[str, ...]) -> str:
    """Render discovered profile IDs as a range (e.g. first–last) or a comma list.
    ...
    """
    consecutive = (
        len(ids) >= 3
        and all(len(pid) == 1 for pid in ids)
        and all(ord(b) - ord(a) == 1 for a, b in zip(ids, ids[1:]))
    )
    if consecutive:
        return f"{ids[0]}–{ids[-1]}"
    return ", ".join(ids)
```

**Copy / adapt:** module-level pure functions with type hints and a short docstring each; unit-testable with no Qt. Functions (RESEARCH Patterns 6 and "Number formatting helpers"):
- `compute_y_range(values, lo=None, hi=None, pad_frac=0.08, min_half_span=1.0) -> tuple[float, float]` (flat waveform -> centre +/- 1 unit; limits widen the range for the detail plot only; minis pass no limits per D-08).
- `waveform_stats(values) -> tuple[float, float, float]` returning `(min, max, |peak|)` with `|peak| = max(abs(min), abs(max))` (D-14).
- `format_stat(v) -> str`: `.2f`, U+2212 for minus, normalise `-0.00` / `0` to `0.00`.
- `format_duration(s) -> str`: `.10g` then append `.0` if no `.`/`e` (Phase 3 shows `2.0 s`; Setup uses `:g` -> `2 s` and must stay as is).
- `format_header(...)` producing `force_x · profile C · N · 100 Hz · 2.0 s · 200 samples` (separator is `"·"`, as `SUMMARY_SEPARATOR = " · "` in `setup_tab.py` line 68).
Keep outside `backend/library/` (RESEARCH Open Question 3). numpy is allowed in `backend/` (already used by `waveforms.py`). No PySide6.

---

### `src/perturbation_ui/widgets/tabs/perturbations_tab.py` (REWRITE; component, event-driven + request-response)

**Analog:** `src/perturbation_ui/widgets/tabs/setup_tab.py` (constructor-injected backend, module-level copy constants, objectName hooks, stylesheet constants, pure helpers, `_show_region`-style mutually exclusive regions, plain-text labels).

**Current file to replace** (all 15 lines, including `apply_placeholder` import and the zero-arg `__init__(self, parent=None)`):
```python
from PySide6.QtWidgets import QWidget
from perturbation_ui.widgets.tabs.placeholder import apply_placeholder

class PerturbationsTab(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        apply_placeholder(self, "Perturbations — per-variable profile selection and waveform preview (planned)")
```
Do NOT delete `placeholder.py` (other tabs use it).

**Imports + constructor injection** (`setup_tab.py` lines 14-42, 232-239):
```python
from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QFrame, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget, ...)

from perturbation_ui.backend.interface import BackendInterface

if TYPE_CHECKING:
    from perturbation_ui.backend.library.models import LibraryLoadResult, LibraryMetadata
...
class SetupTab(QScrollArea):
    def __init__(self, backend: BackendInterface, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("setupTab")
        self.backend = backend
```
For Perturbations: `class PerturbationsTab(QWidget)`, `self.setObjectName("perturbationsTab")`, `self.backend = backend`. Add `import pyqtgraph as pg` and `from PySide6.QtCore import Signal` as needed. Never import `mock_backend`, `LoadedLibrary`, `zipfile`/`csv`/`yaml` (AST guard `tests/test_architecture.py` lines 99-136).

**Copy constants + stylesheet-constant approach** (`setup_tab.py` lines 44-98): module-level `UPPER_CASE` strings for every copy item (empty heading/body, "Reset View", "No perturbation", "None"), the `STATUS_*` constants are IMPORTED from `setup_tab` (do not redefine): 
```python
STATUS_NOT_LOADED = "NOT LOADED"
STATUS_VALIDATING = "VALIDATING"
STATUS_VALID = "VALID"
STATUS_INVALID = "INVALID"
...
_CONTENT_STYLESHEET = (
    "QGroupBox { font-size: 14px; font-weight: 600; }"
    "QLabel#sessionIdHint, QLabel#libraryEmptyLabel { color: #5c5c5c; }"
    ...
)
```
Phase 3 stylesheet text is already written in `03-UI-SPEC.md` "Stylesheet approach" (lines ~231-240); copy it verbatim as `_TAB_STYLESHEET` and apply with `self.setStyleSheet(...)`. Accent `#2f6fed` (focus bar, traces), amber `#b26a00` for limit lines, muted `#5c5c5c`.

**Mutually exclusive regions pattern** (`setup_tab.py` lines 365-371), adapt to `QStackedLayout` pages (`perturbationsEmptyPage` / `perturbationsContent`):
```python
def _show_region(self, region: QWidget | None) -> None:
    """Show exactly one result region (or none); regions are mutually exclusive."""
    self._empty_label.setVisible(region is self._empty_label)
    self._invalid_panel.setVisible(region is self._invalid_panel)
```

**Plain-text rendering of archive-controlled text** (`setup_tab.py` lines 330-337, 289-293; security note in RESEARCH): every label showing variable name / unit / header:
```python
self._violation_list.setTextFormat(Qt.TextFormat.PlainText)
```
Use two plain `QLabel`s for the detail header (heading segment + muted rest) instead of rich text.

**Re-read-from-backend pattern** (`status_banner.py::refresh_from_backend`, referenced in 02-PATTERNS): the tab does not trust a signal payload for data; it calls `self.backend.get_library_metadata()` and rebuilds. Entry point recommended by RESEARCH Pattern 3: `on_library_changed(self, status: str = STATUS_NOT_LOADED)` and `refresh_from_backend(status)`; metadata None -> empty page (heading "No library loaded" for NOT LOADED, "Library Invalid" for INVALID per UI-SPEC), metadata present -> new `SelectionModel`, rebuild rows, focus first variable (D-05/D-09/D-10/D-11).

**Chip/colour recipe** (setup_tab lines 351-363) is the model for objectName-scoped stylesheets set via `setStyleSheet(f"QLabel#...")`; here use the dynamic-property recipe for row focus (UI-SPEC lines ~231-233): `row.setProperty("focused", True)` then `row.style().unpolish(row); row.style().polish(row)`.

**Single detail writer:** one `_refresh_detail()` method is the only writer of the detail panel (PERT-04 sync). Combo user changes use `QComboBox.activated(int)` (not `currentIndexChanged`) so building/reset never mutates the model or focus (RESEARCH Pitfall 3).

**Pyqtgraph pieces have no in-repo analog**: follow RESEARCH Patterns 4-7 and 9 (static mini `PlotWidget(background="#ffffff")`, `setMouseEnabled(False, False)`, per-widget background not `pg.setConfigOption`, curve created once then `setData`; detail plot with two reusable `pg.InfiniteLine(angle=0, ...)` added with `ignoreBounds=True`; explicit `setYRange` via `compute_y_range`; `QStackedLayout` plot-page / "No perturbation" label page; `QSplitter` orientation switch in `resizeEvent`; expose `displayed_waveform()` returning `curve.yData` for tests, RESEARCH Pitfall 6).

**Objectnames (UI-SPEC Component Inventory):** `perturbationsTab`, `perturbationsStack`, `perturbationsEmptyPage`, `perturbationsEmptyHeading`, `perturbationsEmptyBody`, `perturbationsContent`, `variableRowScroll`, `variableRow` (+ properties `variable`, `focused`), `variableRowName`, `variableRowUnit`, `profileCombo`, `miniPlot`, `miniNoPerturbation`, `detailPanel`, `detailHeader`, `detailPlot`, `detailNoPerturbation`, `detailStats`, `resetViewButton`.

**Combo contents** (D-03; metadata-only, mirrors `format_profile_ids` rule of no literal sets):
```python
combo.addItem("None", None)
for pid in variable_info.profiles:      # VariableInfo.profiles, never a literal "A".."F"
    combo.addItem(pid, pid)
```

---

### `src/perturbation_ui/widgets/tabs/perturbations_parts.py` (NEW, optional: `VariableRow`, `MiniPlot`, `DetailPanel`)

**Analog:** helper builders in `setup_tab.py` (lines 215-229) for small module-level constructors:
```python
def _caption(text: str) -> QLabel:
    label = QLabel(text)
    label.setProperty("fieldCaption", True)
    return label

def _group(title: str, object_name: str) -> QGroupBox:
    group = QGroupBox(title)
    group.setObjectName(object_name)
    return group
```
Copy: private builder functions that set `objectName` at creation. `MiniPlot(pg.PlotWidget)` subclass emits a `clicked = Signal()` from `mousePressEvent` and the row forwards it to focus (RESEARCH Pitfall 4; assumption A2: verify with `qtbot.mouseClick`). Name labels get `WA_TransparentForMouseEvents` so clicks reach the row frame. Keep widgets importing only `BackendInterface`/DTOs; split from `perturbations_tab.py` only to keep file size manageable.

---

### `src/perturbation_ui/widgets/tabs/setup_tab.py` (MODIFY; add library-change signal, event-driven pub-sub)

**Analog:** same file. Existing load/clear paths where the emit must be added:

**Load flow** (lines 411-441):
```python
def _on_load_clicked(self) -> None:
    path = self._path_edit.text()
    if not path or self._validating:
        return
    self._validating = True
    self._set_status(STATUS_VALIDATING)
    ...
    try:
        result = self.backend.load_library(path)
    except Exception as exc:
        self._variable_table.setRowCount(0)
        self._set_status(STATUS_INVALID)
        self._show_region(None)
        self._finish_validating()
        show_unexpected_error(self, exc)
        return

    if result.ok and result.metadata is not None:
        self._render_valid(result.metadata)
    else:
        self._render_invalid(result)
    self._finish_validating()
```
**Replace flow** (lines 443-458):
```python
    self.backend.clear_library()
    self._path_edit.clear()
    self._variable_table.setRowCount(0)
    self._summary_strip.clear()
    self._set_status(STATUS_NOT_LOADED)
    self._show_region(self._empty_label)
    self._update_controls()
    self._on_open_clicked()
```

**Change (RESEARCH Pattern 3):**
- Add class attribute `library_changed = Signal(str)` (import `Signal` from `PySide6.QtCore`; line 18 currently imports only `Qt`).
- Emit `self.library_changed.emit(self._status)` exactly once at the end of each of the four paths: VALID render, INVALID render, unexpected-exception path (emit BEFORE `show_unexpected_error` so the Perturbations tab is consistent while the modal is open; status there is `STATUS_INVALID`), and Replace-clear (status `STATUS_NOT_LOADED`; emit after `_set_status(STATUS_NOT_LOADED)` and before `self._on_open_clicked()` since that opens a modal dialog).
- Do not change copy constants, objectNames, or the existing `show_unexpected_error` / `confirm_replace_library` monkeypatch surface used by `tests/test_setup_tab.py` (`setup_tab_module.show_unexpected_error`).
- Never emit during VALIDATING (old rows remain until the post-load emit; accepted in RESEARCH Pattern 3).

---

### `src/perturbation_ui/main_window.py` (MODIFY; controller, wiring)

**Analog:** same file. Current construction (lines 216-220):
```python
def _build_tabs(self) -> None:
    """Populate `self.tabs` from the module-level `TAB_SPECS` registry."""
    for tab_class, label in TAB_SPECS:
        widget = SetupTab(self.backend) if tab_class is SetupTab else tab_class()
        self.tabs.addTab(widget, label)
```
`TAB_SPECS` (lines 171-177) must keep its shape/order/labels (tests import classes and labels).

**Change:** construct backend-aware tabs explicitly and connect the signal:
```python
def _build_tabs(self) -> None:
    built: dict[type[QWidget], QWidget] = {}
    for tab_class, label in TAB_SPECS:
        if tab_class in (SetupTab, PerturbationsTab):
            widget = tab_class(self.backend)
        else:
            widget = tab_class()
        built[tab_class] = widget
        self.tabs.addTab(widget, label)
    built[SetupTab].library_changed.connect(built[PerturbationsTab].on_library_changed)
```
Keep `self.backend = backend` (line 186), the StatusBanner sibling layout (D-01), and window chrome untouched. `PerturbationsTab` import already exists (line 165).

---

### `tests/conftest.py` (MODIFY; test fixtures)

**Analog:** same file. Existing `StubBackend` (lines 73-135) is the pattern: dataclass with defaulted mutable fields added AFTER the six required ones so `stub_backend()` (lines 138-147, six kwargs) keeps working:
```python
    load_result: LibraryLoadResult | None = None
    load_exception: Exception | None = None
    load_calls: list[str] = field(default_factory=list)
    clear_calls: int = 0
    metadata: LibraryMetadata | None = None
    ...
    def get_library_metadata(self) -> LibraryMetadata | None:
        return self.metadata
```
**Add:** `waveforms: dict = field(default_factory=dict)` and
```python
    def get_waveform(self, variable: str, profile: str):
        return self.waveforms[(variable, profile)]    # KeyError if absent, like MockBackend
```
`@runtime_checkable` only checks method presence, so omitting this breaks `test_protocol_stub_backend_conforms` (`tests/test_backend_library.py` line 38-39). Also make `StubBackend.load_library` / `clear_library` clear `waveforms` consistently if tests need it.

**New fixtures** (same style as `valid_library_files` / `make_library_zip`, lines 46-70): a `sample_metadata`/`sample_waveforms` pair (3 variables; one with a per-variable profile subset e.g. `("A","C","D")`, one without declared limits, one with all-zero profile) built by hand from `LibraryMetadata`/`VariableInfo`, with read-only float64 arrays (`arr.flags.writeable = False`). Keep the `os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")` guard first (line 15).

---

### `tests/test_backend_waveforms.py` (NEW; test, request-response)

**Analog:** `tests/test_backend_library.py` (module docstring naming requirement IDs, helper `_metadata()`, direct `MockBackend` import allowed in tests).

**Imports/helper** (lines 11-37):
```python
from __future__ import annotations

import pytest

from perturbation_ui.backend.interface import BackendInterface
from perturbation_ui.backend.library.models import (LibraryLoadResult, LibraryMetadata, ValidationIssue, VariableInfo)
from perturbation_ui.backend.mock_backend import MockBackend
```
**Cover (PERT-02):** `isinstance(MockBackend(), BackendInterface)` / stub still conforms; after `load_library(str(make_library_zip()))`, `get_waveform("force_x","A")` equals CSV values via `np.array_equal` against independently parsed numbers (from `VALID_FILES`), `arr.flags.writeable is False`, length `== metadata.sample_count`; `KeyError` for an unknown pair, for a profile the variable lacks, before any load, after `clear_library()`, and after an INVALID reload (LIB-08). Also run against `examples/sample_library` zipped (see `tests/test_sample_library.py::_zip_sample`, lines 21-27) to assert `elbow_torque` has only A,C,D and profile A of force_x is all zeros.

---

### `tests/test_selection_model.py` and `tests/test_preview_helpers.py` (NEW; pure tests)

**Analog:** `tests/test_backend_library.py` style (no qtbot; plain `def test_...():`; `pytest.raises`). No PySide6 import allowed in these (also reinforces Qt-free design). Test bodies are drafted in 03-RESEARCH "Test: independence" (`select("force_x","C")` leaves others None; `pytest.raises(ValueError)` for `select("elbow_torque","B")`; reset; manifest-order `selections()`). Preview helpers: flat/all-zero -> `(-1.0, 1.0)`, limits widen range, `-0.00` -> `0.00`, U+2212 minus, `2.0 s`, `|peak|`. Use tokens from RESEARCH Validation map in test names (`independent`, `combo`, `exact`, `mini`, `detail`, `range`, `limit`, `header`, `stats`).

---

### `tests/test_perturbations_tab.py` (NEW; test, pytest-qt event-driven)

**Analog:** `tests/test_setup_tab.py`. Copy its module docstring convention, imports, and helper style.

**Header + imports** (lines 1-40): docstring listing decisions covered (D-01..D-14, PERT-01..05); `import perturbation_ui.widgets.tabs.setup_tab as setup_tab_module` when needed; DTOs from `perturbation_ui.backend.library.models`; `MockBackend` and `MainWindow` imported directly (allowed in tests).

**Construct-and-find helpers** (lines 80-90, copy verbatim shape):
```python
def _make_tab(qtbot, backend):
    tab = setup_tab_module.SetupTab(backend)
    qtbot.addWidget(tab)
    return tab

def _child(tab, cls, name):
    widget = tab.findChild(cls, name)
    assert widget is not None, f"missing {cls.__name__} #{name}"
    return widget
```
Adapt to `PerturbationsTab(stub_backend)`; locate rows with `findChildren(QFrame, "variableRow")` filtered by `row.property("variable")`; combos by `QComboBox` / `profileCombo`.

**Dialog/modal monkeypatch pattern** (lines 93-114) for the integration test (`MainWindow(MockBackend())`, `monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(zip_path), DIALOG_FILTER))`, click `openLibraryButton`, then `loadValidateButton`; assert the Perturbations tab content page is current). Reuse `_record_unexpected(monkeypatch)` style for the exception path.

**Drive the tab directly with a `StubBackend`** (no ZIP): set `stub_backend.metadata` and `stub_backend.waveforms`, call `tab.on_library_changed("VALID")`. Combo changes in tests: `combo.setCurrentIndex(i); combo.activated.emit(i)` (RESEARCH: key events are flaky offscreen).

**Visibility in offscreen tests:** use `tab.show(); qtbot.waitExposed(tab)` before `isVisible()`/splitter-orientation asserts (RESEARCH Pitfall 10; same idiom in `tests/test_tabs.py` lines 56-65).

**Source-scan guard** (reuse `tests/test_setup_tab.py`/`test_status_banner.py` lines 14, 79-83 pattern with `SOURCE_PATH`): forbid literal `"A–F"`, `"A-F"`, `["A", "B"` style lists, `mock_backend`, `LoadedLibrary`, `setConfigOption` in `perturbations_tab.py`/`perturbations_parts.py`:
```python
SOURCE_PATH = pathlib.Path(__file__).parent.parent / "src" / "perturbation_ui" / "widgets" / "tabs" / "setup_tab.py"
...
source = SOURCE_PATH.read_text()
```
**Signal test:** `with qtbot.waitSignal(setup.library_changed): setup._on_load_clicked()` or via `_load(tab)` click helper.

---

### `tests/test_tabs.py` (MODIFY)

**Analog:** same file. Lines 68-93 already skip Setup (loop `range(1, ...)`) and assert `widget(0)` has no `placeholderMessage`. Phase 3 change: start the placeholder loops at index 2 (Live Monitor) and add `assert window.tabs.widget(1).findChild(QLabel, "placeholderMessage") is None`. `test_every_tab_is_switchable` (lines 56-65) and class/label tests (`EXPECTED_CLASSES`, lines 18-19) stay unchanged; `isinstance(widget(1), PerturbationsTab)` still holds.

---

### `tests/test_setup_tab.py` (MODIFY; additive)

**Analog:** same file. Add a few tests that `library_changed` fires once per load (VALID, INVALID, exception) and on Replace with payloads `"VALID"`, `"INVALID"`, `"INVALID"`, `"NOT LOADED"`, using `qtbot.waitSignal` / a recording slot, with the existing `_choose_file`, `_load`, `_record_unexpected`, `_patch_dialog` helpers (lines 93-118). Existing assertions must not change.

---

### `tests/test_architecture.py` (no edit expected)

Guards that apply to every new module (must stay green):
- `test_widgets_never_import_a_concrete_backend` (lines 116-123): no `mock_backend` import under `widgets/`.
- `test_mock_backend_imported_only_by_composition_root` (lines 126-136): only `src/perturbation_ui/main.py` imports it.
- `test_backend_package_is_qt_free` (lines 139-146): `selection.py`, `preview.py` must not import PySide6.
- `test_no_ros2_imports_anywhere_in_ui` (lines 99-113).
- `test_library_service_never_extracts_or_loads_unsafe_yaml` (lines 163-190): keep new helper names out of `backend/library/` and avoid banned identifiers there.

## Shared Patterns

### Module header
**Source:** `setup_tab.py` lines 1-14, `mock_backend.py` lines 1-8
**Apply to:** all new `.py` files
```python
"""One-line purpose.

Short paragraph citing the decision/requirement IDs this module enforces.
"""

from __future__ import annotations
```

### BackendInterface constructor injection
**Source:** `setup_tab.py` lines 232-239; `main_window.py` lines 183-186
**Apply to:** `PerturbationsTab` and any parts needing the backend (prefer passing already-fetched metadata/arrays into row/detail widgets so only the tab touches the backend)
```python
def __init__(self, backend: BackendInterface, parent: QWidget | None = None) -> None:
    super().__init__(parent)
    self.backend = backend
```

### Layering (enforced by AST guard)
**Source:** `tests/test_architecture.py` lines 99-190
**Apply to:** every new module. `widgets/` -> `backend.interface` (+ `backend.library.models` DTOs, `backend.selection`/`backend.preview` pure helpers) only; `backend/` -> stdlib, numpy, PyYAML, never PySide6; UI never reaches into `LoadedLibrary`.

### Metadata-driven display (no hardcoded variables/profiles)
**Source:** `setup_tab.py::format_profile_ids` (lines 100-115) and `_render_valid` (lines 380-400), which iterates `metadata.variables` and `var.profiles`
**Apply to:** row creation, combo contents, `SelectionModel`. Tests use a non-A-F subset (`A, C, D`) and a source scan forbidding literal profile sets.

### Plain-text labels for archive-controlled strings
**Source:** `setup_tab.py` lines 289-293, 330-337 (`setTextFormat(Qt.TextFormat.PlainText)`)
**Apply to:** `variableRowName`, `variableRowUnit`, `detailHeader`, `detailStats`, empty-page labels, tooltips (no rich text).

### Module-level copy constants + objectName-scoped stylesheet
**Source:** `setup_tab.py` lines 44-98 (`_CONTENT_STYLESHEET`, `_LOAD_BUTTON_STYLESHEET`, `_CHIP_COLORS`)
**Apply to:** `perturbations_tab.py`. Copy strings and the UI-SPEC stylesheet become module constants; widgets found by `findChild(cls, "objectName")` in tests, not private attributes.

### Test constant/fixture factory style
**Source:** `tests/conftest.py` lines 28-70 (`VALID_FILES`, `make_library_zip`), `tests/test_setup_tab.py` helpers lines 53-90
**Apply to:** all Phase 3 tests: build data per test (ZIP via `make_library_zip`, or hand-built `LibraryMetadata` + arrays on `StubBackend`), no committed binaries.

## No Analog Found

| File / Concern | Role | Data Flow | Reason / Use Instead |
|----------------|------|-----------|----------------------|
| pyqtgraph `PlotWidget` mini and detail plots, `InfiniteLine` limit lines | component | visual/streaming | No plotting code exists yet (pyqtgraph only declared in `pyproject.toml`); use 03-RESEARCH Patterns 4, 5, 7 (probed against pyqtgraph 0.14.0) |
| `QStackedLayout` empty/content and plot/"No perturbation" pages | component | event-driven | No stacked layouts in repo; use RESEARCH Pattern 5 and the `_show_region` idea from `setup_tab.py` |
| Responsive `QSplitter` orientation switch in `resizeEvent` | component | event-driven | No splitters/`resizeEvent` in repo; RESEARCH Pattern 9 |
| `compute_y_range` explicit range including limits (not `autoRange`, because limit lines are `ignoreBounds`) | utility | transform | RESEARCH Pattern 6 and Pitfall 1/2 |
| `QComboBox` per-row selectors | component | event-driven | No combo boxes in repo; RESEARCH Pattern 8 (`activated`, userData `None`/profile id) |
| Row click-to-focus through child widgets (`MiniPlot` click signal, event filter on combo) | component | event-driven | RESEARCH Pitfall 4 (assumption A2, verify with `qtbot.mouseClick`) |

## Metadata

**Analog search scope:** `src/perturbation_ui/**` (backend, backend/library, widgets, widgets/tabs, main_window), `tests/**`, `examples/sample_library/`, phase docs 03-CONTEXT, 03-RESEARCH, 03-UI-SPEC, prior 02-PATTERNS.
**Files scanned:** ~22 (setup_tab.py, interface.py, mock_backend.py, perturbations_tab.py, placeholder.py, main_window.py, models.py, conftest.py, test_architecture.py, test_setup_tab.py (head), test_tabs.py, test_backend_library.py, test_sample_library.py, sample manifest/CSVs, phase docs).
**Strong analogs used:** `setup_tab.py` (widget + constants + signals), `interface.py`/`mock_backend.py` (Protocol extension), `models.py` (Qt-free model style), `conftest.py::StubBackend`, `test_setup_tab.py`, `test_backend_library.py`, `test_tabs.py`, `test_architecture.py`.
**Pattern extraction date:** 2026-10-01
