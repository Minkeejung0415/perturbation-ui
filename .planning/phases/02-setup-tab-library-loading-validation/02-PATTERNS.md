# Phase 2: Setup Tab — Library Loading & Validation - Pattern Map

**Mapped:** 2026-09-25
**Files analyzed:** 16
**Analogs found:** 12 / 16

## File Classification

| New/Modified File | Role | Data Flow | Closest Analog | Match Quality |
|-------------------|------|-----------|----------------|---------------|
| `src/perturbation_ui/backend/library/models.py` | model | transform | `tests/conftest.py` (`StubBackend` dataclass) | role-match |
| `src/perturbation_ui/backend/library/validate.py` | service | transform / file-I/O | — | none |
| `src/perturbation_ui/backend/library/loader.py` | service | file-I/O | — | none |
| `src/perturbation_ui/backend/library/__init__.py` | config | — | `src/perturbation_ui/backend/__init__.py` | role-match |
| `src/perturbation_ui/backend/interface.py` | middleware (Protocol) | request-response | same file (extend in place) | exact |
| `src/perturbation_ui/backend/mock_backend.py` | service | request-response + file-I/O | same file (extend in place) | exact |
| `src/perturbation_ui/widgets/tabs/setup_tab.py` | component | event-driven + request-response | `src/perturbation_ui/widgets/status_banner.py` | role-match |
| `src/perturbation_ui/main_window.py` | controller | request-response | same file (`_build_tabs`) | exact |
| `pyproject.toml` | config | — | same file (`dependencies`) | exact |
| `tests/conftest.py` | test | request-response | same file (`StubBackend`) | exact |
| `tests/fixtures/libraries/**` | config (fixtures) | file-I/O | — (tmpdir pattern in RESEARCH) | none |
| `tests/test_library_validate.py` | test | transform | `tests/test_architecture.py` (pure, no Qt) | partial |
| `tests/test_library_loader.py` | test | file-I/O | `tests/test_architecture.py` | partial |
| `tests/test_backend_library.py` | test | request-response | `tests/test_status_banner.py` (MockBackend + StubBackend) | role-match |
| `tests/test_setup_tab.py` | test | event-driven | `tests/test_status_banner.py` | role-match |
| `tests/test_tabs.py` | test | request-response | same file (must relax Setup placeholder assert) | exact |

## Pattern Assignments

### `src/perturbation_ui/backend/library/models.py` (model, transform)

**Analog:** `tests/conftest.py` (`StubBackend` dataclass) — closest existing DTO style in the repo. Prefer `@dataclass(frozen=True)` for `ValidationIssue` / `LibraryLoadResult` / `LibraryMetadata` / `VariableInfo` (RESEARCH Pattern 2); StubBackend stays mutable for test mutation.

**Imports / dataclass pattern** (lines 14–51):
```python
from dataclasses import dataclass

@dataclass
class StubBackend:
    """A BackendInterface implementation with mutable fields for testing."""

    hardware_state: str
    controller_state: str
    recording_state: str
    experiment_state: str
    trial_number: int | None
    connected: bool

    def get_hardware_state(self) -> str:
        return self.hardware_state
    # ... getters mirror Protocol methods ...
```

**Copy for Phase 2 models:**
- Place DTOs under `backend/library/` (Qt-free) — never under `widgets/` (Pitfall 6).
- Use `from __future__ import annotations` like every Phase 1 module.
- `LibraryLoadResult(ok, issues, metadata)` — accumulate issues; do not raise-first-only.

**Also mirror:** Protocol docstring style in `interface.py` (lines 1–16) for documenting Phase 3 handoff of metadata.

---

### `src/perturbation_ui/backend/library/validate.py` (service, transform / file-I/O)

**Analog:** none in codebase — first pure validation domain module.

**Planner guidance (from RESEARCH, not live code):**
- Collect-all `list[ValidationIssue]` → return `LibraryLoadResult(ok=False, ...)` when non-empty; never mutate files (LIB-08).
- Path containment: `Path.resolve()` + `is_relative_to(root)` — never `str.startswith`.
- YAML: `yaml.safe_load` only.
- Keep module Qt-free so `tests/test_architecture.py::test_backend_package_is_qt_free` stays green.

**Architecture constraint to preserve** (`tests/test_architecture.py` lines 139–146):
```python
def test_backend_package_is_qt_free():
    offenders: list[str] = []
    for file_path in _iter_python_files(PACKAGE_ROOT / "backend"):
        imported = _resolved_import_names(file_path)
        if any(_top_level(name) == "PySide6" for name in imported):
            offenders.append(...)
    assert not offenders, "backend/ package must stay Qt-free:\n" + "\n".join(offenders)
```
New `backend/library/*.py` are automatically covered by this glob — do not import PySide6 there.

---

### `src/perturbation_ui/backend/library/loader.py` (service, file-I/O)

**Analog:** none — first filesystem loader.

**Planner guidance:**
- Entrypoint accepts library root `Path` (directory today; zip-ready seam later — do not implement zip).
- Orchestrate: contain paths → load manifest → validate → on success build metadata (+ optional cached waveforms).
- Called only from `MockBackend`, never from widgets.

**Composition-root import rule** (`tests/test_architecture.py` lines 126–136) — widgets must not import loader/MockBackend:
```python
def test_mock_backend_imported_only_by_composition_root():
    ...
    assert importers == {"src/perturbation_ui/main.py"}, (
        f"mock_backend must be imported only by the composition root, found: {sorted(importers)}"
    )
```

---

### `src/perturbation_ui/backend/library/__init__.py` (config)

**Analog:** `src/perturbation_ui/backend/__init__.py`

**Pattern** (lines 1–3):
```python
"""Abstract backend contract and mock implementation for the ExpMaster UI."""

__all__: list[str] = []
```

Re-export public DTOs / `load_library_package` if useful for `MockBackend` imports; keep `__all__` intentional.

---

### `src/perturbation_ui/backend/interface.py` (Protocol, request-response)

**Analog:** same file — extend existing `@runtime_checkable` Protocol.

**Imports / Protocol shell** (lines 19–50):
```python
from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class BackendInterface(Protocol):
    """Contract for anything that can supply live experiment/hardware state."""

    def get_hardware_state(self) -> str:
        ...
    def is_connected(self) -> bool:
        ...
```

**Extend with (RESEARCH Pattern 2 — Claude's Discretion on names):**
```python
def load_library(self, path: str | Path) -> LibraryLoadResult: ...
def get_library_metadata(self) -> LibraryMetadata | None: ...
def clear_library(self) -> None: ...
```

**Rules:**
- Import DTOs from `backend.library.models` (or define in interface module and re-export) — keep Protocol importable from widgets without Qt.
- Do not add connection/status methods for library; Library Status is UI-local (D-16).
- Preserve existing getters unchanged (StatusBanner depends on them).

---

### `src/perturbation_ui/backend/mock_backend.py` (service, request-response + file-I/O)

**Analog:** same file — static stub methods today; Phase 2 adds mutable library state + delegate to library service.

**Current pattern** (lines 8–33):
```python
from __future__ import annotations


class MockBackend:
    """A `BackendInterface`-satisfying backend that returns static stub values.

    Only `perturbation_ui.main` (the composition root) may import this class.
    """

    def get_hardware_state(self) -> str:
        return "N/A (mock)"
    # ... static getters ...
    def is_connected(self) -> bool:
        return False
```

**Copy:**
- Keep existing status getters unchanged (honest stub text, D-03).
- Add instance fields for loaded metadata / waveforms / issues.
- `load_library` → call `library.loader`; return full `LibraryLoadResult`.
- `clear_library` → drop retained metadata (Replace Library).
- Still imported only by `main.py`.

---

### `src/perturbation_ui/widgets/tabs/setup_tab.py` (component, event-driven + request-response)

**Analog:** `src/perturbation_ui/widgets/status_banner.py` — constructor-injected `BackendInterface`, `objectName` hooks, chip stylesheet recipe.

**Replace:** current placeholder-only `SetupTab` (`setup_tab.py` lines 14–22 + `apply_placeholder`). Do **not** keep `apply_placeholder` on Setup after Phase 2.

**Imports / constructor injection** (`status_banner.py` lines 8–40):
```python
from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSizePolicy, QWidget

from perturbation_ui.backend.interface import BackendInterface


class StatusBanner(QWidget):
    def __init__(self, backend: BackendInterface, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("statusBanner")

        self.backend = backend
        # ...
```

**Chip stylesheet recipe** (lines 92–98) — reuse for Library Status chip shell; apply Phase 2 semantic fills from UI-SPEC:
```python
value_label.setStyleSheet(
    f"QLabel#{key}Value {{"
    " background-color: palette(alternate-base);"
    " border: 1px solid palette(mid);"
    " border-radius: 3px;"
    " padding: 1px 6px;"
    "}"
)
```

**ABORT accent padding reference** (lines 61–68) — UI-SPEC maps primary button padding similarly; Setup accent is `#2f6fed` for Load & Validate only (not ABORT red):
```python
self.abort_button.setStyleSheet(
    "QPushButton#abortButton {"
    " background-color: #b23a3a; color: white; padding: 4px 12px;"
    " border-radius: 3px;"
    "}"
    ...
)
```

**Setup-specific (no live analog — follow RESEARCH + UI-SPEC):**
- `QFileDialog.getExistingDirectory` for Browse; no auto-load (D-05).
- Call `self.backend.load_library(path)` only from Load / Reload.
- Inline INVALID panel (not modal); `QMessageBox` only for unexpected exceptions (D-11).
- Import only `BackendInterface` (+ library models if needed for typing/display). Never `mock_backend`.

**Placeholder pattern being replaced** (`placeholder.py` lines 14–27) — keep for other tabs; Setup stops using it:
```python
def apply_placeholder(widget: QWidget, message: str) -> QVBoxLayout:
    layout = QVBoxLayout(widget)
    label = QLabel(message)
    label.setObjectName("placeholderMessage")
    ...
```

---

### `src/perturbation_ui/main_window.py` (controller, request-response)

**Analog:** same file — minimal change to `_build_tabs` only.

**Current zero-arg construction** (lines 65–68):
```python
def _build_tabs(self) -> None:
    """Populate `self.tabs` from the module-level `TAB_SPECS` registry."""
    for tab_class, label in TAB_SPECS:
        self.tabs.addTab(tab_class(), label)
```

**Target pattern (RESEARCH):**
```python
def _build_tabs(self) -> None:
    for tab_class, label in TAB_SPECS:
        if tab_class is SetupTab:
            widget = SetupTab(self.backend)
        else:
            widget = tab_class()
        self.tabs.addTab(widget, label)
```

**Do not change:** `TAB_SPECS` order/labels (lines 20–26), StatusBanner wiring (lines 47–48), window chrome.

**Existing constructor injection for MainWindow** (lines 32–35) — already holds `self.backend`:
```python
def __init__(self, backend: BackendInterface) -> None:
    super().__init__()
    self.backend = backend
```

---

### `pyproject.toml` (config)

**Analog:** same file dependencies block.

**Pattern** (lines 9–18):
```toml
dependencies = [
    "PySide6>=6.7",
    "pyqtgraph>=0.13",
]

[project.optional-dependencies]
dev = [
    "pytest>=8",
    "pytest-qt>=4.4",
]
```

**Phase 2:** add `"PyYAML>=6.0.2"` to `dependencies`. Optionally promote `numpy` to direct dep only if waveforms are cached as ndarray.

---

### `tests/conftest.py` (test fixture)

**Analog:** same file — extend `StubBackend`.

**Fixture pattern** (lines 19–63):
```python
@dataclass
class StubBackend:
    hardware_state: str
    # ...
    connected: bool

    def get_hardware_state(self) -> str:
        return self.hardware_state
    # ...

@pytest.fixture
def stub_backend() -> StubBackend:
    return StubBackend(
        hardware_state="CONNECTED",
        ...
        connected=True,
    )
```

**Phase 2 extensions:**
- Add `load_library` / `clear_library` / `get_library_metadata` with distinctive stub behavior (e.g. record last path; return configurable `LibraryLoadResult`).
- Optional helpers to copy `tests/fixtures/libraries/*` into `tmp_path`.
- Keep `QT_QPA_PLATFORM=offscreen` before PySide6 imports (lines 12–12).

---

### `tests/test_setup_tab.py` (test, event-driven)

**Analog:** `tests/test_status_banner.py` — qtbot + stub_backend + objectName finds.

**Construction / assertion pattern** (lines 48–56):
```python
def test_stub_backend_values_rendered(qtbot, stub_backend):
    banner = StatusBanner(stub_backend)
    qtbot.addWidget(banner)

    assert banner._value_labels["hardware"].text() == "CONNECTED"
```

**Monkeypatch dialog pattern (RESEARCH — adopt in new file):**
```python
monkeypatch.setattr(
    QFileDialog,
    "getExistingDirectory",
    lambda *args, **kwargs: str(tmp_path),
)
tab = SetupTab(stub_backend)
qtbot.addWidget(tab)
qtbot.mouseClick(tab.browse_button, Qt.MouseButton.LeftButton)
assert tab.path_edit.text() == str(tmp_path)
# D-05: status still NOT LOADED
```

**Note:** Prefer `findChild(..., objectName)` per UI-SPEC suggested names (`browseFolderButton`, `libraryStatusChip`, etc.) over private attrs when asserting from outside — StatusBanner mixes both; Setup should favor public `objectName`s from UI-SPEC Component Inventory.

---

### `tests/test_backend_library.py` (test, request-response)

**Analog:** `tests/test_status_banner.py` MockBackend vs StubBackend round-trips; plus architecture boundary awareness.

**Pattern — exercise concrete backend in tests (allowed outside widgets/):**
```python
from perturbation_ui.backend.mock_backend import MockBackend
# tests may import MockBackend; widgets must not
```

Assert `load_library(valid_dir).ok`, `get_library_metadata()` populated, `clear_library()` clears, invalid dirs return full issue lists without mutating disk.

---

### `tests/test_library_validate.py` / `tests/test_library_loader.py` (test, transform / file-I/O)

**Analog:** `tests/test_architecture.py` — pure Python, no Qt, pathlib-relative roots.

**Path resolution pattern** (lines 17–19):
```python
SRC_ROOT = pathlib.Path(__file__).parent.parent / "src"
PACKAGE_ROOT = SRC_ROOT / "perturbation_ui"
```

Use fixture dirs under `tests/fixtures/libraries/` or `tmp_path` builders. Cover LIB-02..08 with `-k structural|consistency|values|limits|containment|no_repair` naming for Nyquist map.

---

### `tests/test_tabs.py` (test, request-response) — **must update**

**Analog:** same file — currently requires every tab including Setup to have `placeholderMessage`.

**Breaking assert** (lines 68–77):
```python
def test_every_tab_has_descriptive_placeholder(qtbot):
    window = MainWindow(MockBackend())
    qtbot.addWidget(window)

    for i, expected_label in enumerate(EXPECTED_LABELS):
        tab_widget = window.tabs.widget(i)
        label = tab_widget.findChild(QLabel, "placeholderMessage")
        assert label is not None
        ...
```

**Phase 2 change:** Skip Setup (index 0) for placeholder asserts; keep labels/order/class asserts (lines 20–46, 49–53). Setup becomes interactive — assert `isinstance(..., SetupTab)` still holds; do not require `placeholderMessage` on Setup.

---

### `tests/fixtures/libraries/**` (fixtures, file-I/O)

**Analog:** none on disk — RESEARCH Wave 0 layout is the template.

Create golden trees:
- `valid/` — LIB-01/07
- `invalid_missing_csv/` — LIB-02
- `invalid_row_count/` — LIB-03
- `invalid_nan/` — LIB-04
- `invalid_limits/` — LIB-05
- `invalid_path_escape/` — LIB-06

Fixture profile IDs may be `a,b,...`; UI must display discovered sets only (LIB-07) — never hardcode A–F in production UI.

---

## Shared Patterns

### BackendInterface constructor injection
**Source:** `src/perturbation_ui/widgets/status_banner.py` lines 36–40; `main_window.py` lines 32–35
**Apply to:** `SetupTab`, any future interactive tabs
```python
def __init__(self, backend: BackendInterface, parent: QWidget | None = None) -> None:
    super().__init__(parent)
    self.backend = backend
```

### Composition root owns MockBackend
**Source:** `src/perturbation_ui/main.py` lines 13–22
**Apply to:** unchanged — only `main.py` imports `MockBackend`
```python
from perturbation_ui.backend.mock_backend import MockBackend
from perturbation_ui.main_window import MainWindow

def main() -> int:
    app = QApplication(sys.argv)
    backend = MockBackend()
    window = MainWindow(backend)
```

### AST architecture guard (permanent)
**Source:** `tests/test_architecture.py`
**Apply to:** all new `widgets/` and `backend/` modules
- Widgets: no `mock_backend`, no ROS 2
- Backend package (including `library/`): no PySide6
- MockBackend importers: only `main.py`

### StubBackend test double
**Source:** `tests/conftest.py`
**Apply to:** UI and Protocol tests; extend with library methods rather than inventing a second stub type unless needed

### objectName + findChild testing
**Source:** `tests/test_status_banner.py`, `tests/test_shell_smoke.py`
**Apply to:** Setup controls — use UI-SPEC names (`sessionIdEdit`, `browseFolderButton`, `libraryStatusChip`, `variableTable`, …)

### Chip visual language
**Source:** `status_banner.py` value-label stylesheet + UI-SPEC semantic fills
**Apply to:** Library Status chip only — do not reimplement Hardware/Controller/… chips on Setup (D-15)

### Reject-don't-repair / collect-all issues
**Source:** RESEARCH Pattern 2 (no live code yet)
**Apply to:** `validate.py`, `loader.py`, `MockBackend.load_library`, Setup INVALID panel
```python
issues: list[ValidationIssue] = []
# append every violation ...
if issues:
    return LibraryLoadResult(ok=False, issues=tuple(issues), metadata=None)
```

### from __future__ import annotations
**Source:** every Phase 1 module
**Apply to:** all new Python modules

## No Analog Found

| File | Role | Data Flow | Reason |
|------|------|-----------|--------|
| `backend/library/validate.py` | service | transform / file-I/O | No validation/domain service exists yet — use RESEARCH Pattern 2/4 + PROJECT.md rules |
| `backend/library/loader.py` | service | file-I/O | No filesystem package loader yet — use RESEARCH zip-ready seam + safe_load examples |
| `tests/fixtures/libraries/**` | fixtures | file-I/O | No library fixtures on disk; RESEARCH Wave 0 + tmp_path examples are the template |
| Library Status UI states / QTableWidget success panel | component | event-driven | StatusBanner chips are connection-state only; Setup Library Status + table are new — follow 02-UI-SPEC layout/copy |

## Metadata

**Analog search scope:** `src/perturbation_ui/**`, `tests/**`, `pyproject.toml`; phase docs `02-CONTEXT.md`, `02-RESEARCH.md`, `02-UI-SPEC.md`
**Files scanned:** 16 source + 6 test modules + pyproject
**Pattern extraction date:** 2026-09-25
**Strong analogs used (≤5):** `status_banner.py`, `interface.py`/`mock_backend.py`, `main_window.py`, `conftest.py`/`test_architecture.py`, `test_status_banner.py`/`test_tabs.py`
