# Phase 2: Setup Tab — Library Loading & Validation - Pattern Map

**Mapped:** 2026-09-25
**Revised:** 2026-09-28 — library is a `.zip` (`manifest.yaml` + one profile-only CSV per variable, no time column), read in memory with zip-slip / zip-bomb guards; UI uses **Open Library ZIP…** (`QFileDialog.getOpenFileName`). Removed: folder input, `getExistingDirectory`, `browseFolderButton`, `tests/fixtures/libraries/**` directory trees, `copy_library_fixture`, `Path.resolve()` containment, time-column / `TIME_SPACING_ABS_TOL` checks, lowercase `a,b` fixture profiles, single `validate.py`.
**Files analyzed:** 21
**Analogs found:** 17 / 21 (the 4 new library service modules have no in-repo analog — use RESEARCH patterns)

## File Classification

| New/Modified File | Role | Data Flow | Closest Analog | Match Quality |
|-------------------|------|-----------|----------------|---------------|
| `pyproject.toml` | config | — | same file (`dependencies`, lines 9-12) | exact |
| `src/perturbation_ui/backend/library/__init__.py` | config (package) | — | `src/perturbation_ui/backend/__init__.py` | exact |
| `src/perturbation_ui/backend/library/models.py` | model (frozen DTOs) | transform | `tests/conftest.py` `StubBackend` dataclass (lines 19-51) | role-match |
| `src/perturbation_ui/backend/library/limits.py` | config (named constants) | — | `status_banner.py` module constants (lines 14-26) | partial |
| `src/perturbation_ui/backend/library/archive.py` | service (untrusted-input boundary) | file-I/O (in-memory ZIP) | — | none |
| `src/perturbation_ui/backend/library/manifest.py` | service (parser + schema) | transform | — | none |
| `src/perturbation_ui/backend/library/waveforms.py` | service (CSV parse + checks) | transform | — | none |
| `src/perturbation_ui/backend/library/loader.py` | service (orchestrator) | batch (stage-gated pipeline) | — | none |
| `src/perturbation_ui/backend/interface.py` | Protocol | request-response | same file (extend in place) | exact |
| `src/perturbation_ui/backend/mock_backend.py` | service | request-response + state | same file (extend in place) | exact |
| `src/perturbation_ui/widgets/tabs/setup_tab.py` | component | event-driven + request-response | `src/perturbation_ui/widgets/status_banner.py` | role-match |
| `src/perturbation_ui/main_window.py` | controller | request-response | same file (`_build_tabs`, lines 65-68) | exact |
| `tests/conftest.py` | test fixtures | — | same file (`StubBackend`, `stub_backend`) | exact |
| `tests/test_library_archive.py` | test (pure) | file-I/O | `tests/test_architecture.py` (Qt-free test module) | partial |
| `tests/test_library_manifest.py` | test (pure) | transform | `tests/test_architecture.py` | partial |
| `tests/test_library_waveforms.py` | test (pure) | transform | `tests/test_architecture.py` | partial |
| `tests/test_library_loader.py` | test (pure, end-to-end) | batch | `tests/test_architecture.py` | partial |
| `tests/test_backend_library.py` | test | request-response | `tests/test_status_banner.py` (MockBackend + StubBackend round-trips) | role-match |
| `tests/test_setup_tab.py` | test (pytest-qt) | event-driven | `tests/test_status_banner.py` | role-match |
| `tests/test_tabs.py` | test | request-response | same file (relax Setup placeholder asserts) | exact |
| `tests/test_architecture.py` (optional extend) | test (AST guard) | — | same file (`_iter_python_files` + `ast.walk`) | exact |

No `tests/fixtures/` directory is created. Library ZIPs are built per test in `tmp_path` by a `make_library_zip` factory fixture in `tests/conftest.py` (RESEARCH "Test ZIP factory").

---

## Pattern Assignments

### `pyproject.toml` (config)

**Analog:** same file.

**Current dependencies block** (lines 9-18):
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

**Phase 2 change (Wave 0):** add `"PyYAML>=6.0.2"` and `"numpy>=1.26"` to `dependencies` (both installed but undeclared; `backend/library/` imports them directly). No new dev deps. Keep `[tool.pytest.ini_options]` (lines 26-30: `testpaths=["tests"]`, `pythonpath=["src"]`, `qt_api="pyside6"`) unchanged.

---

### `src/perturbation_ui/backend/library/__init__.py` (package)

**Analog:** `src/perturbation_ui/backend/__init__.py` (lines 1-3):
```python
"""Abstract backend contract and mock implementation for the ExpMaster UI."""

__all__: list[str] = []
```

**Copy:** one-line module docstring stating the package is Qt-free and is reached only via `MockBackend`. Re-export the DTOs and `load_library_zip` with an explicit `__all__` if `MockBackend` / `interface.py` import from the package; otherwise leave `__all__: list[str] = []` and import from submodules directly (`from perturbation_ui.backend.library.models import ...`). Either way, **no PySide6** (auto-covered by `test_backend_package_is_qt_free`, `tests/test_architecture.py` lines 139-146, which globs `backend/` recursively).

---

### `src/perturbation_ui/backend/library/models.py` (model, transform)

**Analog:** `tests/conftest.py` `StubBackend` — the only dataclass in the repo.

**Dataclass + docstring pattern** (lines 8-33):
```python
from __future__ import annotations
...
from dataclasses import dataclass
...

@dataclass
class StubBackend:
    """A BackendInterface implementation with mutable fields for testing.
    ...
    """

    hardware_state: str
    controller_state: str
    recording_state: str
    experiment_state: str
    trial_number: int | None
    connected: bool
```

**Copy / adapt:**
- Same `from __future__ import annotations` + `from dataclasses import dataclass` header, PEP 604 unions (`int | None`), class docstrings.
- Use `@dataclass(frozen=True)` (StubBackend is mutable only because tests mutate it).
- DTO shapes are locked by RESEARCH Pattern 2: `ValidationIssue(message, file, variable, profile, sample_index)` with `format_line()` producing `force_y.csv / profile D: NaN found at sample 428`; `VariableInfo(name, unit, file, profiles, sample_count, min_value, max_value)`; `LibraryMetadata(source_name, library_version, sample_rate_hz, duration_s, sample_count, profiles, variables)`; `LibraryLoadResult(ok, issues, metadata)`; private-to-backend `LoadedLibrary(metadata, waveforms: Mapping[tuple[str, str], np.ndarray])`.
- Use `tuple[...]` (not `list`) for every collection field so frozen DTOs are genuinely immutable.
- Keep all DTOs here (Qt-free) — **never** in `widgets/` (RESEARCH Pitfall 13). `interface.py` imports them so widgets can type against them through the Protocol module.
- No time field / no time array on DTOs — the axis is derived (`t[i] = i / sample_rate_hz`) by consumers in Phase 3/4.

---

### `src/perturbation_ui/backend/library/limits.py` (config constants)

**Analog (partial):** module-level named constants with an explanatory comment in `src/perturbation_ui/widgets/status_banner.py` (lines 14-26):
```python
# Trial number placeholder shown while no trial is active (D-04). This em
# dash and the field captions below are the only display literals permitted
# in this module — every state *value* must come from the backend.
_TRIAL_PLACEHOLDER = "—"

# Ordered (key, caption) pairs for the five status fields, left to right.
_FIELD_SPECS: list[tuple[str, str]] = [
    ("hardware", "Hardware:"),
    ...
]
```

**Copy / adapt:** public (no leading underscore) UPPER_CASE constants, each preceded by a comment giving the reason/decision ID. Values locked by RESEARCH Open Questions 2-5:
- `MAX_ARCHIVE_ENTRIES = 1_000`
- `MAX_TOTAL_UNCOMPRESSED_BYTES = 256 * 1024 * 1024`
- `MAX_MANIFEST_BYTES = 1 * 1024 * 1024`
- `PROFILE_ID_PATTERN = r"^[A-Z]$"` (recommended default — planner locks)
- `SAMPLE_COUNT_REL_TOL = 1e-9` (only if the non-integral `fs × duration_s` rejection is adopted)
- Ignored-metadata rules (`__MACOSX/`, dot-segments, `Thumbs.db`, `desktop.ini`) may live here as a frozenset.

**Critical:** consumers must read constants as `limits.MAX_TOTAL_UNCOMPRESSED_BYTES` at **call time** (`from perturbation_ui.backend.library import limits`), not `from ...limits import MAX_...`, so tests can `monkeypatch.setattr(limits, "MAX_TOTAL_UNCOMPRESSED_BYTES", 100)` instead of building real zip bombs. No `TIME_SPACING_ABS_TOL` (removed by D-20).

---

### `src/perturbation_ui/backend/library/archive.py` (service, in-memory file-I/O)

**Analog:** none — first untrusted-input module. Use RESEARCH Patterns 4, 5, 6 and Pitfalls 1-3, 10.

**Repo conventions to apply:**
- Module docstring in the Phase 1 style (purpose + decision IDs: D-17, D-22, D-23, LIB-02, LIB-06), then `from __future__ import annotations`.
- Stdlib only: `zipfile`, `stat`, `re`, `posixpath`, `pathlib`. No PySide6, no numpy needed.

**Responsibilities (Stage A — fatal):**
1. Path missing / not a file → `ValidationIssue("file not found", file=<name>)`.
2. `zipfile.ZipFile(path)` raising `BadZipFile` / `OSError` → `ValidationIssue("not a readable ZIP archive", file="library.zip")` (D-23; inline, never modal).
3. For **every** `ZipInfo` in `infolist()` (including ignored metadata and unreferenced entries), before any `read()`: `entry_name_problem(name)` (NUL, backslash, leading `/`, drive letter, `..` segment, empty/`.` segment) and `entry_flag_problem(info)` (encrypted `flag_bits & 0x1`, symlink `stat.S_ISLNK(info.external_attr >> 16)`); duplicate names; entry count vs `limits.MAX_ARCHIVE_ENTRIES`; `sum(file_size)` vs `limits.MAX_TOTAL_UNCOMPRESSED_BYTES`; manifest `file_size` vs `limits.MAX_MANIFEST_BYTES`. Message shape: `library.zip: entry ../evil.csv escapes the library root`.
4. Locate `manifest.yaml`: root → `""`; else single top-level folder `F/manifest.yaml` → `"F/"`; else issue, with case hint for `Manifest.yaml` / `manifest.yml`.
5. `read_members(path, names)` inside `with zipfile.ZipFile(path) as zf:` — catch `(BadZipFile, NotImplementedError, RuntimeError, OSError, EOFError, zlib.error)` per member → issue. Handle closed before parsing (Windows lock, Pitfall 10).

**Forbidden:** `extract`, `extractall`, `tempfile.TemporaryDirectory`, `zipfile.Path` as a safety check, rewriting names (backslash→slash, case-folding). These are silent repairs (LIB-08).

**Reuse `entry_name_problem` from `manifest.py`** for manifest `file` references (RESEARCH Pattern 4, last paragraph) — expose it as a public function here.

---

### `src/perturbation_ui/backend/library/manifest.py` (service, transform)

**Analog:** none. Use RESEARCH "Strict YAML loader" code example + Pitfalls 4, 5, 7, 11 + Open Questions 1-3.

**Responsibilities (Stage B):**
- `raw.decode("utf-8-sig")` → `UnicodeDecodeError` issue; `yaml.load(text, Loader=StrictSafeLoader)` (a `yaml.SafeLoader` subclass rejecting duplicate keys) → `yaml.YAMLError` issue with `problem_mark.line + 1`. Never `yaml.load` without a Loader, never `yaml.safe_load` (it keeps last-wins duplicate keys).
- Parse failure or non-mapping root is fatal; schema issues are **collected**.
- Schema: `library_version` (str; hint "quote it, e.g. '1.10'"), `sample_rate_hz` / `duration_s` (`isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v > 0`; string `1e3` hint "write 1000 or 1.0e+3"), `profiles` (non-empty, unique, each `str` matching `limits.PROFILE_ID_PATTERN`), `variables` (non-empty list of maps: unique `name`, unique safe `file`, `unit` str, optional finite `min_value`/`max_value` with `min <= max`, optional per-variable `profiles` ⊆ top-level). Unknown keys ignored.
- `N = round(sample_rate_hz * duration_s)`; `N < 1` → issue (D-20); optional non-integral rejection with `limits.SAMPLE_COUNT_REL_TOL`.
- File refs: `archive.entry_name_problem(file)` → `posixpath.join(manifest_dir, file)` → exact membership in archive names; missing → `manifest.yaml: references position_x.csv, which is not in the archive` (+ case-insensitive "did you mean" hint). Unreferenced non-ignored `*.csv` → `library.zip: force_z.csv is not referenced by manifest.yaml`.
- **No time column fields** in the schema.

---

### `src/perturbation_ui/backend/library/waveforms.py` (service, transform)

**Analog:** none. Use RESEARCH "CSV column parse with aggregated value issues" + Pitfalls 6, 8, 9 + Open Questions 5, 6, 10.

**Responsibilities (Stages C + D, collect-all across variables):**
- `raw.decode("utf-8-sig")` (BOM accepted) → `csv.reader(io.StringIO(text, newline=""))`; drop trailing fully-blank rows only.
- Header must equal the variable's declared profile set exactly (missing / extra / duplicate), matched by name, order-independent. **Every column is a profile** — there is no time column to skip or validate. Single cell containing `;` → "columns must be comma-separated" hint (no delimiter sniffing).
- Rows: interior blank row and ragged rows → issues; `len(data) != N` → `torque_z.csv: expected 2000 samples, found 1998`.
- Cells: `float()` + `math.isfinite`; aggregate per `(file, profile, reason)` → `force_y.csv / profile D: NaN found at sample 428 (CSV line 430) (and 1 203 more samples)`. `sample_index` is 0-based (matches `t[i]`).
- Stage D (declared limits, LIB-05): separate pass on finite data, only when `min_value`/`max_value` present; never inferred from unit.
- On success: `arr = np.asarray(values, dtype=np.float64); arr.flags.writeable = False` per `(variable, profile)`.
- Never fill NaN, clip, re-order, or re-case headers (LIB-08).

---

### `src/perturbation_ui/backend/library/loader.py` (service, stage-gated orchestrator)

**Analog:** none. Use RESEARCH System Architecture Diagram + Open Question 11 (stage gating).

**Pattern — collect-all result, never raise-first-only** (RESEARCH Pattern 2):
```python
issues: list[ValidationIssue] = []
# Stage A (archive): if issues -> return immediately (fatal)
# Stage B (manifest): parse failure / non-mapping fatal; schema issues collected
# Stage C/D (waveforms): run for every variable whose own manifest entry is well-formed
if issues:
    return LibraryLoadResult(ok=False, issues=tuple(issues), metadata=None), None
return LibraryLoadResult(ok=True, issues=(), metadata=metadata), LoadedLibrary(metadata, waveforms)
```

- Entry point: `load_library_zip(path: str | Path)` returning the public `LibraryLoadResult` plus (on success) the private `LoadedLibrary`. Exact return shape is planner discretion; the Protocol-facing result must not carry arrays.
- Pure Python; called only from `MockBackend`, never from `widgets/`.
- Only truly unexpected exceptions propagate (to the UI's D-11 modal); all validation failures become `ValidationIssue`s.

---

### `src/perturbation_ui/backend/interface.py` (Protocol, request-response)

**Analog:** same file — extend the existing `@runtime_checkable` Protocol.

**Header + Protocol shell** (lines 19-31):
```python
from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class BackendInterface(Protocol):
    """Contract for anything that can supply live experiment/hardware state."""

    def get_hardware_state(self) -> str:
        """Return the current hardware connection/state as display text."""
        ...
```

**Extend with** (RESEARCH Pattern 2 — one-line docstring + `...` body, matching lines 28-50):
```python
def load_library(self, path: str) -> LibraryLoadResult:
    """Open, parse and strictly validate a library .zip; return every issue found."""
    ...

def get_library_metadata(self) -> LibraryMetadata | None:
    """Return metadata of the currently loaded VALID library, or None."""
    ...

def clear_library(self) -> None:
    """Drop any loaded library (Replace Library)."""
    ...
```

**Rules:**
- Import DTOs from `perturbation_ui.backend.library.models` (Qt-free) — widgets import them transitively through `interface`, which the architecture guard allows.
- Update the module docstring (lines 1-17) with a short Phase 2 paragraph: library loading is behind the Protocol; waveforms are **not** exposed until Phase 3 (`get_waveform(variable, profile)` is out of scope now).
- Leave the six existing getters untouched (StatusBanner depends on them). No library "connection" methods — Library Status is UI-local (D-16).

---

### `src/perturbation_ui/backend/mock_backend.py` (service, request-response + state)

**Analog:** same file (lines 1-33).

**Current shape** (lines 8-18):
```python
from __future__ import annotations


class MockBackend:
    """A `BackendInterface`-satisfying backend that returns static stub values.

    Only `perturbation_ui.main` (the composition root) may import this class.
    """

    def get_hardware_state(self) -> str:
        return "N/A (mock)"
```

**Copy / adapt:**
- Keep all six status getters and their honest stub values byte-for-byte (`test_status_banner.py` lines 38-45 and `test_shell_smoke.py` lines 51-55 assert them).
- Add `__init__` setting `self._library: LoadedLibrary | None = None` (class currently has no `__init__`; `MockBackend()` must stay zero-arg because `main.py` line 21 and every shell test construct it that way).
- `load_library(path)` → delegate to `loader.load_library_zip(path)`; on VALID store `LoadedLibrary`; on INVALID set `self._library = None` (prior valid library cleared — LIB-08 test) and return the full result.
- `get_library_metadata()` → `self._library.metadata if self._library else None`.
- `clear_library()` → `self._library = None`.
- Still imported only by `main.py` (`test_mock_backend_imported_only_by_composition_root`, `tests/test_architecture.py` lines 126-136). Importing `backend.library.*` from here is fine.

---

### `src/perturbation_ui/widgets/tabs/setup_tab.py` (component, event-driven + request-response)

**Analog:** `src/perturbation_ui/widgets/status_banner.py` — constructor-injected `BackendInterface`, `objectName` hooks, chip stylesheet, accent-button stylesheet.

**Replace:** the entire current placeholder body (`setup_tab.py` lines 7-22, including the `apply_placeholder` import). Keep the class name `SetupTab` and module path (registered in `TAB_SPECS`, `main_window.py` line 21).

**Imports + constructor injection** (`status_banner.py` lines 8-12, 36-41):
```python
from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSizePolicy, QWidget

from perturbation_ui.backend.interface import BackendInterface
...
    def __init__(self, backend: BackendInterface, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("statusBanner")

        self.backend = backend
```
For Setup: `self.setObjectName("setupTab")`; widget imports expand to `QFileDialog, QFormLayout, QGroupBox, QLineEdit, QMessageBox, QPushButton, QScrollArea, QTableWidget, QTableWidgetItem, QTextEdit, QVBoxLayout, QLabel, QWidget, QAbstractItemView, QHeaderView, QApplication`. DTO types (`LibraryLoadResult`, `LibraryMetadata`) come from `perturbation_ui.backend.interface` or `perturbation_ui.backend.library.models` — **never** `mock_backend`, never `zipfile`/`csv`/`yaml` (UI never opens the file).

**Chip stylesheet recipe** (`status_banner.py` lines 92-99) — base for `libraryStatusChip`; swap in UI-SPEC semantic fills per state (NOT LOADED `#e8e8e8`/`#333333`, VALIDATING `#fff4ce`/`#5c4b00`, VALID `#d8f0d8`/`#0d5c0d`, INVALID `#f5d6d6`/`#8b1a1a`) and padding `4px 8px`, Display 16px bold:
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

**Primary-button stylesheet recipe** (`status_banner.py` lines 61-69, ABORT) — copy the objectName-scoped selector + `:disabled` rule for `loadValidateButton`, replacing `#b23a3a` with accent `#2f6fed` (never red on Setup):
```python
self.abort_button.setStyleSheet(
    "QPushButton#abortButton {"
    " background-color: #b23a3a; color: white; padding: 4px 12px;"
    " border-radius: 3px;"
    "}"
    "QPushButton#abortButton:disabled {"
    " background-color: #7a7a7a; color: #dddddd;"
    "}"
)
```

**Module-level display constants** (`status_banner.py` lines 14-26 pattern): keep copy strings (`"Load & Validate"`, `"Reload / Validate Again"`, `"Open Library ZIP…"`, dialog title/filter, empty/invalid copy) as module constants. Profile display must come from metadata via a pure formatter (e.g. module-level `format_profile_ids(ids: tuple[str, ...]) -> str` → `A–F` for ≥3 consecutive letters, else `A, C, D`) — **no literal `"A–F"` or `["A", ..., "F"]` in this module**.

**File pick (RESEARCH Pattern 3) — replaces the old `getExistingDirectory`:**
```python
file_name, _selected_filter = QFileDialog.getOpenFileName(
    self,
    "Open perturbation library (.zip)",
    "",                                  # D-06: no persisted last path
    "Perturbation library (*.zip)",
)
if file_name:
    self.path_edit.setText(file_name)
# no load here (D-05)
```

**Load flow:** set VALIDATING chip + disable Open/Load/Replace → `QApplication.processEvents()` once → `result = self.backend.load_library(path)` inside `try` → VALID: summary strip + `QTableWidget` (Variable | Unit | Profiles | Samples | Source File, read-only, row-select, stretch last column) / INVALID: `libraryInvalidPanel` with `{n} issues found:` and `✕ ` + `issue.format_line()` per issue. `except Exception` → module-level `show_unexpected_error(self, exc)` (critical `QMessageBox` titled `Unexpected error` with a single `Dismiss` button; D-11 only). A corrupt/non-ZIP file arrives as a normal INVALID result (D-23) — never a modal.

**objectNames (UI-SPEC Component Inventory):** `setupTab`, `setupContent`, `sessionGroup`, `sessionIdEdit`, `researcherEdit`, `notesEdit`, `libraryGroup`, `libraryPathEdit`, `openLibraryButton`, `loadValidateButton`, `replaceLibraryButton`, `libraryStatusGroup`, `libraryStatusChip`, `libraryEmptyLabel`, `libraryInvalidPanel`, `violationList`, `librarySummaryStrip`, `variableTable`.

**Placeholder helper stays for other tabs** (`placeholder.py` lines 14-27) — Setup simply stops calling it; do not delete `placeholder.py`.

---

### `src/perturbation_ui/main_window.py` (controller, request-response)

**Analog:** same file — change `_build_tabs` only.

**Current zero-arg construction** (lines 65-68):
```python
def _build_tabs(self) -> None:
    """Populate `self.tabs` from the module-level `TAB_SPECS` registry."""
    for tab_class, label in TAB_SPECS:
        self.tabs.addTab(tab_class(), label)
```

**Target** (RESEARCH "MainWindow injection"):
```python
def _build_tabs(self) -> None:
    """Populate `self.tabs` from the module-level `TAB_SPECS` registry."""
    for tab_class, label in TAB_SPECS:
        widget = SetupTab(self.backend) if tab_class is SetupTab else tab_class()
        self.tabs.addTab(widget, label)
```

**Already in place:** `self.backend = backend` (line 35), `SetupTab` import (line 17). **Do not change:** `TAB_SPECS` (lines 20-26), StatusBanner sibling wiring (lines 47-53), window chrome (lines 37-39).

---

### `tests/conftest.py` (test fixtures)

**Analog:** same file.

**Headless guard — must stay first** (lines 10-12):
```python
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
```

**StubBackend + fixture pattern** (lines 19-63): `@dataclass` with mutable fields, getters mirroring the Protocol, and a `stub_backend` fixture returning distinctive non-mock values.

**Phase 2 extensions:**
1. `StubBackend` gains library methods with recording + configurable result (dataclass `field(default_factory=...)` so the existing six-arg `stub_backend()` constructor call, lines 56-63, still works):
   ```python
   load_result: LibraryLoadResult | None = None
   load_calls: list[str] = field(default_factory=list)
   clear_calls: int = 0

   def load_library(self, path: str) -> LibraryLoadResult:
       self.load_calls.append(path)
       ...
   ```
   `test_setup_tab.py` asserts `stub_backend.load_calls == []` after Open Library ZIP… (D-05).
2. `VALID_MANIFEST` / `VALID_FILES` module constants and a `make_library_zip(files=None, *, name="library.zip", prefix="", raw_entries=())` factory fixture writing into `tmp_path` — copy verbatim from RESEARCH "Test ZIP factory". Uppercase profiles `A,B`; `fs=1000`, `duration_s=0.004` → `N=4`; CSVs are **profile columns only** (`"A,B\n0.0,1.0\n..."`), no `time` column.
3. Plain helper functions (called by tests, not fixtures) for special archives: `raw_zipinfo(name)` (backslash case sets `info.filename` after construction — Pitfall 2), symlink `ZipInfo` (`create_system = 3`, `external_attr = (stat.S_IFLNK | 0o777) << 16`), byte-patch helpers for encrypted (flag bit 0) and Deflate64 (method 9) entries, `write_bytes(b"not a zip")` / empty / truncated corrupt files. Zip-bomb caps via `monkeypatch.setattr(limits, ...)` — never real bombs.

Keep helpers in `conftest.py`. If it grows too large, a sibling `tests/library_zips.py` is importable from test modules under pytest's default `prepend` import mode (tests/ has no `__init__.py`), but prefer fixtures to keep a single source.

---

### `tests/test_library_archive.py`, `tests/test_library_manifest.py`, `tests/test_library_waveforms.py`, `tests/test_library_loader.py` (pure Qt-free tests)

**Analog:** `tests/test_architecture.py` — the repo's Qt-free test module.

**Module header + path-relative roots** (lines 1-19):
```python
"""Architecture guard: UI code may only reach the backend through `BackendInterface`.
...
"""

from __future__ import annotations

import ast
import pathlib

# Resolved relative to this test file, not the pytest invocation cwd (works
# regardless of where pytest is run from).
SRC_ROOT = pathlib.Path(__file__).parent.parent / "src"
PACKAGE_ROOT = SRC_ROOT / "perturbation_ui"
```

**Test style** (lines 116-123): plain `def test_...():`, build an `offenders`/`issues` list, single `assert` with a descriptive message.

**Copy / adapt:**
- Docstring naming the requirement IDs covered; `from __future__ import annotations`; import only `perturbation_ui.backend.library.*` (no PySide6, no qtbot).
- Name tests with the Nyquist `-k` tokens from RESEARCH Validation Architecture: `structural`, `consistency`, `values`, `limits`, `containment`, `no_repair`, `discover`, `load`.
- Archive: every zip-slip form (`../evil.csv`, `/abs.csv`, `C:/drive.csv`, backslash), symlink, duplicate, encrypted, Deflate64, corrupt/empty/truncated, caps — each **unreferenced** too; manifest at root and under `prefix="my_library/"`; two top-level folders → no manifest.
- Manifest: duplicate YAML key with line, `1e3` string, bool, `.nan`/`.inf`, `N < 1`, unique names/files/profiles, per-variable profiles subset, `file: ../x.csv`, case hint.
- Waveforms: header missing/extra/duplicate, ragged/blank interior rows, row count ≠ N, NaN/Inf/non-numeric aggregation with sample + CSV line, BOM accepted, non-UTF-8 rejected, limits only when declared.
- Loader: end-to-end VALID (arrays read-only, `metadata.profiles` from manifest e.g. `("A", "C", "D")`), ZIP bytes hash unchanged, no new files in `tmp_path`, ZIP deletable immediately after load (handle closed).

---

### `tests/test_backend_library.py` (test, request-response)

**Analog:** `tests/test_status_banner.py` — imports `MockBackend` directly (allowed in tests) and exercises it alongside `stub_backend`.

**Imports** (lines 7-12):
```python
from __future__ import annotations

import pathlib

from perturbation_ui.backend.mock_backend import MockBackend
from perturbation_ui.widgets.status_banner import StatusBanner
```

**Round-trip style** (lines 37-45 / 59-68): construct, act, assert concrete values; mutate and re-assert.

**Cover:** `isinstance(MockBackend(), BackendInterface)` and `isinstance(stub_backend, BackendInterface)` (Protocol is `@runtime_checkable`); `load_library(str(make_library_zip()))` → `ok`, `get_library_metadata()` populated; INVALID load after VALID → `get_library_metadata() is None`; `clear_library()` clears; existing status getters unchanged.

---

### `tests/test_setup_tab.py` (test, pytest-qt event-driven)

**Analog:** `tests/test_status_banner.py`.

**Construct + findChild pattern** (lines 25-35):
```python
def test_all_five_captions_present(qtbot):
    from PySide6.QtWidgets import QLabel

    banner = StatusBanner(MockBackend())
    qtbot.addWidget(banner)

    for key, caption_text in FIELD_CAPTIONS.items():
        label = banner.findChild(QLabel, f"{key}Caption")
        assert label is not None, f"missing caption label for {key}"
        assert label.text() == caption_text
```

**Source-scan guard pattern** (lines 14, 79-83) — reuse to assert `setup_tab.py` hardcodes no profile set and no concrete-backend/file-parsing imports:
```python
SOURCE_PATH = pathlib.Path(__file__).parent.parent / "src" / "perturbation_ui" / "widgets" / "status_banner.py"
...
def test_no_literal_state_strings_in_widget_source():
    source = SOURCE_PATH.read_text()
    forbidden = ["IDLE", "RUNNING", "N/A (mock)", "NOT RECORDING"]
    found = [token for token in forbidden if token in source]
    assert not found, f"status_banner.py must not hardcode backend state strings: {found}"
```
For Setup: forbid e.g. `"A–F"`, `"A-F"`, `getExistingDirectory`, `zipfile`, `import csv`, `yaml`.

**Dialog monkeypatch — tuple return (RESEARCH "Monkeypatch the ZIP dialog"):**
```python
monkeypatch.setattr(
    QFileDialog, "getOpenFileName",
    lambda *args, **kwargs: (str(zip_path), "Perturbation library (*.zip)"),  # tuple!
)
tab = SetupTab(stub_backend)
qtbot.addWidget(tab)
qtbot.mouseClick(tab.findChild(QPushButton, "openLibraryButton"), Qt.MouseButton.LeftButton)
assert tab.findChild(QLineEdit, "libraryPathEdit").text() == str(zip_path)
assert stub_backend.load_calls == []            # D-05: no auto-load
```
Cancel: return `("", "")`, path unchanged. Replace Library: also monkeypatch `QMessageBox` confirmation. Prefer public `objectName`s over private attributes.

**Cover (tokens):** `session` (fields, hint, empty Session ID does not block Load), `connection` (no Hardware/Controller chips inside Setup), `open_zip`, `load` (VALIDATING → VALID summary + table rows from `stub_backend.load_result`), `invalid` (INVALID chip, `{n} issues found:`, `✕ library.zip: not a readable ZIP archive`, no `QMessageBox` for INVALID), `discover` (Profiles column shows `A, C, D` / `A–F` from metadata), Replace/Reload enablement per UI-SPEC table.

---

### `tests/test_tabs.py` (test) — **must update**

**Analog:** same file.

**Breaking asserts** — both iterate every tab and require `placeholderMessage`, which Setup no longer has:
- `test_every_tab_has_descriptive_placeholder` (lines 68-77)
- `test_placeholder_copy_has_no_roadmap_references` (lines 80-89) — would raise `AttributeError` on `label.text()` when `label is None`

```python
def test_every_tab_has_descriptive_placeholder(qtbot):
    window = MainWindow(MockBackend())
    qtbot.addWidget(window)

    for i, expected_label in enumerate(EXPECTED_LABELS):
        tab_widget = window.tabs.widget(i)
        label = tab_widget.findChild(QLabel, "placeholderMessage")
        assert label is not None
```

**Change:** skip Setup (index 0) in both (e.g. iterate `EXPECTED_LABELS[1:]` / `range(1, count)`), optionally add `assert window.tabs.widget(0).findChild(QLabel, "placeholderMessage") is None`. Keep label/order/class/default/switchable tests (lines 26-65) unchanged — `isinstance(widget(0), SetupTab)` still holds. `test_shell_smoke.py` and `test_banner_persistence.py` construct `MainWindow(MockBackend())` only and need no change.

---

### `tests/test_architecture.py` (optional extend — LIB-08 static guard)

**Analog:** same file — `_iter_python_files` (lines 36-37) + `ast.parse`/`ast.walk` (lines 59-67).

RESEARCH suggests an AST attribute-name walk asserting no `extract(`, `extractall(`, or `TemporaryDirectory` call under `src/perturbation_ui/backend/library/`:
```python
def test_library_service_never_extracts_to_disk():
    banned = {"extract", "extractall", "TemporaryDirectory"}
    offenders: list[str] = []
    for file_path in _iter_python_files(PACKAGE_ROOT / "backend" / "library"):
        tree = ast.parse(file_path.read_text(encoding="utf-8"), filename=str(file_path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and node.attr in banned:
                offenders.append(f"{file_path.relative_to(SRC_ROOT.parent)} uses {node.attr}")
    assert not offenders, "library service must never extract archives:\n" + "\n".join(offenders)
```
May live here or in `test_library_loader.py` (`-k no_repair`). Existing guards (lines 99-154) must stay green unchanged; `backend/library/` is automatically covered by `test_backend_package_is_qt_free`.

---

## Shared Patterns

### Module header
**Source:** every Phase 1 module (e.g. `mock_backend.py` lines 1-8, `status_banner.py` lines 1-8)
**Apply to:** all new `.py` files
```python
"""One-line purpose.

Short paragraph citing the decision/requirement IDs this module enforces.
"""

from __future__ import annotations
```

### BackendInterface constructor injection
**Source:** `status_banner.py` lines 36-40; `main_window.py` lines 32-35
**Apply to:** `SetupTab`
```python
def __init__(self, backend: BackendInterface, parent: QWidget | None = None) -> None:
    super().__init__(parent)
    self.backend = backend
```

### Composition root owns MockBackend
**Source:** `src/perturbation_ui/main.py` lines 13-22 — unchanged; only `main.py` imports `MockBackend`.
```python
from perturbation_ui.backend.mock_backend import MockBackend
from perturbation_ui.main_window import MainWindow
...
    backend = MockBackend()
    window = MainWindow(backend)
```

### Layering (enforced by AST guard)
**Source:** `tests/test_architecture.py` lines 99-146
**Apply to:** every new module
- `widgets/` → `backend.interface` (+ `backend.library.models` DTOs) only; never `mock_backend`, `zipfile`, `csv`, `yaml`, ROS 2.
- `backend/` (incl. `library/`) → stdlib, PyYAML, numpy; never PySide6.
- `library/` modules are pure functions over `bytes`/`str`; only `archive.py` touches the filesystem (read-only, one `ZipFile` handle, closed before parsing).

### Reject-don't-repair / collect-all issues
**Source:** RESEARCH Pattern 2 (no live code yet)
**Apply to:** `archive.py`, `manifest.py`, `waveforms.py`, `loader.py`, `MockBackend.load_library`, Setup INVALID panel
```python
issues: list[ValidationIssue] = []
# append every violation with file / variable / profile / sample_index context
if issues:
    return LibraryLoadResult(ok=False, issues=tuple(issues), metadata=None)
```
Never `extract`/`extractall`, never rewrite names/headers/values, never fill/clip data. Aggregate repeated cell failures per `(file, profile, reason)`.

### Metadata-driven display (no hardcoded variables/profiles)
**Source:** `status_banner.py` lines 105-121 (`refresh_from_backend` renders only backend-supplied values) + `test_status_banner.py` lines 79-83 (source-scan guard)
**Apply to:** Setup summary strip, variable table, profile formatter; test with a non-A–F fixture (`A, C, D`) and a source scan forbidding literal profile sets.

### objectName + findChild testing
**Source:** `tests/test_status_banner.py` lines 25-35; `tests/test_shell_smoke.py` lines 63-72
**Apply to:** all Setup assertions — use UI-SPEC names (`openLibraryButton`, `libraryPathEdit`, `loadValidateButton`, `libraryStatusChip`, `violationList`, `variableTable`, …).

### Chip visual language
**Source:** `status_banner.py` lines 92-99 + UI-SPEC semantic fills
**Apply to:** `libraryStatusChip` only — never re-implement Hardware/Controller/Recording/Experiment/Trial chips on Setup (D-15).

### Test-constant monkeypatching
**Source:** RESEARCH "Zip-bomb caps" row
**Apply to:** `limits.py` consumers and archive tests — read `limits.X` at call time; tests use `monkeypatch.setattr(limits, "MAX_...", small)`.

---

## No Analog Found

| File | Role | Data Flow | Reason / Use Instead |
|------|------|-----------|----------------------|
| `backend/library/archive.py` | service | in-memory file-I/O | No archive/untrusted-input code exists — RESEARCH Patterns 4-6, Pitfalls 1-3, 10 |
| `backend/library/manifest.py` | service | transform | No YAML/schema code — RESEARCH "Strict YAML loader", Pitfalls 4, 5, 7, 11, Open Questions 1-3 |
| `backend/library/waveforms.py` | service | transform | No CSV/numpy code — RESEARCH "CSV column parse", Pitfalls 6, 8, 9, Open Questions 5, 6, 10 |
| `backend/library/loader.py` | service | batch | No multi-stage pipeline — RESEARCH System Architecture Diagram, Open Question 11 |
| `make_library_zip` + special-archive helpers in `tests/conftest.py` | test fixture | file-I/O | No file fixtures exist — RESEARCH "Test ZIP factory" + special-fixture table |
| Setup Library Status states / INVALID panel / `QTableWidget` | component | event-driven | StatusBanner is connection-only; follow 02-UI-SPEC layout, copy, enablement tables |

## Metadata

**Analog search scope:** `src/perturbation_ui/**` (17 modules), `tests/**` (6 modules), `pyproject.toml`; phase docs `02-CONTEXT.md` (rev. 2026-09-28), `02-RESEARCH.md` (rev. 2026-09-28), `02-UI-SPEC.md` (rev. 2026-09-28). No `.cursor/rules/` present.
**Files scanned:** 24
**Pattern extraction date:** 2026-09-28
**Strong analogs used:** `status_banner.py`, `interface.py` / `mock_backend.py`, `main_window.py`, `conftest.py` / `test_architecture.py`, `test_status_banner.py` / `test_tabs.py`
