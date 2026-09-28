# Phase 2: Setup Tab — Library Loading & Validation - Research

**Researched:** 2026-09-25
**Revised:** 2026-09-28 — library input is now a single `.zip` (manifest + per-variable CSVs, profile-only columns, no time column). Folder-input, `QFileDialog.getExistingDirectory`, directory fixtures, `Path.resolve` containment and all time-column checks (`TIME_SPACING_ABS_TOL`) are removed. ZIP safety (zip-slip, zip-bomb, symlink, duplicate, encrypted entries), manifest location, derived time axis, and in-memory waveform storage are added.
**Domain:** PySide6 Setup-tab UX + stdlib `zipfile`/`csv` + PyYAML library load/validation behind `BackendInterface`
**Confidence:** HIGH (behaviors verified empirically on the target Windows Python 3.12.10 in this session)

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions

#### Session configuration
- **D-01:** Phase 2 session fields are minimal: **Session ID** (required), **Researcher/operator name** (optional), **Notes** (optional). No participant demographics or other experiment-specific fields.
- **D-02:** If a participant identifier is needed later, add a generic **Participant/Subject ID** — not personal information. Out of scope for Phase 2.
- **D-03:** The perturbation library path is **not** session metadata; it is selected in a separate library section below the session fields.

#### Library pick & load UX
- **D-04 (revised):** Controls: **Open Library ZIP…** button (file dialog filtered to `*.zip`), **read-only** path field showing the selected `.zip` file, explicit **Load & Validate** button. No folder input.
- **D-05 (revised):** Do **not** auto-load when a file is selected. Flow: Open Library ZIP… → see path → Load & Validate → backend extracts, parses, validates → success or errors.
- **D-06:** Do **not** implement "remember last path" in Phase 2 unless it is essentially free; treat as a later convenience feature.
- **D-07 (revised):** After a successful load, provide **Replace Library** (choose a different ZIP). Provide **Reload / Validate Again** if useful for re-running validation on the same ZIP.

#### Library package format (added 2026-09-28)
- **D-17:** A library is a single `.zip` file. ZIP is the **only** accepted input in Phase 2.
- **D-18:** The ZIP must contain `manifest.yaml` plus one CSV per variable. The manifest is **required** — it supplies `library_version`, `sample_rate_hz`, `duration_s`, `profiles`, and per-variable `name` / `file` / `unit` / optional `min_value` / `max_value`. `manifest.yaml` may sit at the archive root or inside exactly one top-level folder (the common result of zipping a folder); CSV `file` paths resolve relative to the manifest.
- **D-19:** Each CSV has a header row of profile IDs and **only** profile columns — e.g. `A,B,C,D,E,F`. There is **no time column**. Each column is one complete waveform, one row per sample.
- **D-20:** The time axis is **derived**, never read: `t[i] = i / sample_rate_hz` for `i = 0 … N-1`, with `N = round(sample_rate_hz × duration_s)`. Every CSV must have exactly `N` data rows. The former LIB-04 time-column checks (numeric/monotonic time, spacing tolerance) no longer apply.
- **D-21:** Profile IDs are letter symbols declared in the manifest and must match CSV headers exactly. The UI displays them as letters (e.g. `A–F`, or `A, C, D` when not contiguous). Profile count and names are never hardcoded.
- **D-22:** ZIP handling lives entirely in the Qt-free backend library service (never the UI): reject entries with absolute paths, `..` segments, or drive letters (zip-slip); cap total uncompressed size and entry count (zip-bomb guard); after parsing, waveforms are held in memory and any temporary extraction directory is removed.
- **D-23:** A non-ZIP or corrupt file is reported **inline** as a validation issue (e.g. `library.zip: not a readable ZIP archive`) — not as a modal (consistent with D-08/D-11).

#### Error presentation
- **D-08:** Normal validation failures use an **inline validation panel** on the Setup tab — not a modal.
- **D-09:** Show overall **INVALID** status and the **full list** of violations (not first-only), with file / variable / profile context whenever available. Example shape: `force_y.csv / profile D: NaN found at sample 428`.
- **D-10:** Never silently repair invalid libraries (aligns with LIB-08).
- **D-11:** Use modal dialogs **only** for unexpected application-level failures that the inline validation UI cannot represent.

#### Success display
- **D-12:** On successful validation, show a **compact summary** then a **variable table** (prefer table over tree).
- **D-13:** Summary fields: Library: Valid; Variables count; Profiles (discovered set, e.g. A–F); Sample Rate; Duration; Sample Count.
- **D-14:** Table columns: Variable | Unit | Profiles | Samples | Source File. Display profiles actually discovered from metadata — **do not hardcode** that every variable has A–F.

#### Connection vs library status (SETUP-02 interpretation)
- **D-15:** Do **not** duplicate persistent hardware/backend connection status inside Setup. The Phase 1 status strip remains the single source of truth for connection state. **SETUP-02** is satisfied by that strip remaining visible while the Setup tab is active.
- **D-16:** Setup has its own **Library Status** section with states: **NOT LOADED** | **VALIDATING** | **VALID** | **INVALID** — separate from backend/hardware connection status.

### Claude's Discretion
- Exact layout/spacing of session fields vs library section vs status/summary/table within the Setup tab.
- Whether Reload / Validate Again is a separate control or combined with Load & Validate after first success.
- Exact styling of the inline violation list and summary chips (as long as D-08–D-14 hold).
- How `BackendInterface` is extended for library load/validate (method names, return types for validation results) — must preserve Protocol injection and architecture guard; concrete I/O stays in MockBackend / library service behind the interface.
- Whether `SetupTab` receives `BackendInterface` via constructor (matching StatusBanner) — preferred pattern from Phase 1.
- Whether the ZIP is read in memory via `zipfile` or extracted to a temporary directory, provided D-22 holds (safety checks run before any file is written or parsed; temp data cleaned up).
- Exact zip-bomb limits (total uncompressed size, entry count) — pick conservative defaults well above realistic lab libraries and name them as constants.
- Handling of files in the ZIP that the manifest does not reference: recommended default is to ignore OS metadata (`__MACOSX/`, `.DS_Store`, dotfiles) and report any other unreferenced `.csv` as a validation issue (strict, no silent acceptance).
- Whether profiles may be overridden per variable in the manifest (optional per-variable `profiles`, defaulting to the top-level list) — allowed, as long as D-14/D-21 hold.

### Deferred Ideas (OUT OF SCOPE)
- Remember last library path (convenience; add later unless essentially free in Phase 2)
- Generic Participant/Subject ID field in a later phase if needed (not PII/demographics)
- Loading an already-extracted library folder (Phase 2 is ZIP-only per D-17)
- Perturbation selection / preview (Phase 3), prepared buffer (Phase 4), experiment state machine & ABORT wiring (Phase 5)
</user_constraints>

<phase_requirements>
## Phase Requirements

| ID | Description | Research Support |
|----|-------------|------------------|
| SETUP-01 | Setup tab lets the researcher configure an experiment/session | Session fields D-01; UI-local session state; `QLineEdit`/`QTextEdit` layout per UI-SPEC |
| SETUP-02 | Setup tab shows current backend connection status | Satisfied by Phase 1 status strip visibility (D-15); no duplicate chips on Setup |
| LIB-01 | Load a `.zip` package (`manifest.yaml` + one CSV per variable); app extracts and parses it | `load_library(path)` on `BackendInterface`; in-memory `zipfile` read in Qt-free library service; `QFileDialog.getOpenFileName` filtered to `*.zip` (Patterns 3–5) |
| LIB-02 | Structure — readable ZIP, manifest present/well-formed, required fields, referenced CSVs exist in archive | `zipfile.BadZipFile` → inline issue; manifest located at root or single top-level folder; strict YAML loader rejects duplicate keys; schema type checks (Pattern 6, Pitfalls 4–6) |
| LIB-03 | Consistency — row count = N, every manifest profile column in CSV, equal column lengths, unique names/profile IDs, no duplicate CSV columns | Header must equal declared profile set exactly; ragged rows rejected; `N = round(fs × duration)` (Pattern 7) |
| LIB-04 | Values — non-numeric/non-finite rejected; `sample_rate_hz > 0`, `duration_s > 0`; no time column (derived `i / fs`) | `float()` + `math.isfinite`; bool-is-int and YAML `1e3`-is-string traps (Pitfall 5); derived time axis, no time checks |
| LIB-05 | Declared safety limits only; never inferred from unit; separate check | Optional `min_value`/`max_value`; run as its own pass on already-finite data; skip when absent |
| LIB-06 | Reject archive entries / manifest `file` refs that escape the root (absolute, `..`, drive letters); reject archives over size/entry caps | Entry-name validator run on **every** `ZipInfo` before any read; declared `file_size` sum + entry count caps; symlink/encrypted/duplicate entries rejected (Pattern 4) |
| LIB-07 | Variables and profiles discovered from manifest at runtime — never hardcoded | Metadata-driven summary/table; profile display formatter (`A–F` / `A, C, D`) computed from data |
| LIB-08 | Reject outright; never silently repair | Never use `extract()`/`extractall()` (they silently strip `..`/drive letters — verified); no normalization of names, headers, or values; invalid → `metadata=None`, nothing retained |
</phase_requirements>

## Summary

Phase 2 fills the real Setup tab with session fields and an explicit **Open Library ZIP… → Load & Validate** flow that calls an extended `BackendInterface`. All archive, YAML, and CSV handling lives in a new Qt-free library service under `backend/library/`, reached only through `MockBackend`. The UI renders Library Status (NOT LOADED | VALIDATING | VALID | INVALID), a full inline violation list on failure (including archive-level problems like a corrupt ZIP), and a compact summary plus `QTableWidget` on success. SETUP-02 remains satisfied by the persistent Phase 1 status strip.

The format change moves the hard part of this phase from "validate a folder" to "safely open an untrusted archive." Read the ZIP **entirely in memory** with stdlib `zipfile` — no temporary directory, so D-22's cleanup requirement is met trivially and there is no Windows file-lock or leftover-temp risk. Every `ZipInfo` is checked (name safety, symlink, encryption, duplicates, declared sizes, entry count) **before any member is read**. Do not use `ZipFile.extract()`/`extractall()`: this session verified they silently rewrite `../evil.csv`, `/abs.csv`, and `C:/drive.csv` into safe names, which would be a silent repair (LIB-08 violation) rather than a rejection. CSVs have no time column; the time axis is derived (`t[i] = i / fs`, `N = round(fs × duration_s)`), so the old monotonic/spacing checks and `TIME_SPACING_ABS_TOL` are gone.

Parse CSVs with stdlib `csv` + `float()` + `math.isfinite` (gives exact per-cell `file / profile / sample` context for D-09), then store each validated column as a **read-only `numpy.float64` array** held by the library service. numpy is already installed as a pyqtgraph dependency; declare it directly. A 1 kHz × 60 s × 6-profile CSV parsed and converted in ~0.17 s here, so a synchronous load on the UI thread stays acceptable. The six 2026-09-25 plans (02-01..02-06), `02-VALIDATION.md`, and `02-PATTERNS.md` assume folders, directory fixtures, lowercase `a,b` profiles, and a time column; the planner must regenerate them against this research.

**Primary recommendation:** TDD the Qt-free library service in this order — `archive` (open + entry safety + caps + manifest location) → `manifest` (strict YAML + schema) → `waveforms` (CSV parse + consistency + values + limits) → `loader` (orchestration, collect-all, in-memory result) — using ZIPs built programmatically in `tmp_path`. Then extend `BackendInterface`/`MockBackend`/`StubBackend`, then replace the `SetupTab` placeholder with the constructor-injected Open ZIP / Load & Validate UI.

## Architectural Responsibility Map

| Capability | Primary Tier | Secondary Tier | Rationale |
|------------|-------------|----------------|-----------|
| Session ID / name / notes capture | Desktop UI (SetupTab) | — | UI-local until later phases need session in backend; not library metadata (D-03) |
| `.zip` file pick + read-only path display | Desktop UI (SetupTab) | OS native dialog | `QFileDialog.getOpenFileName` only; path is UI selection state until Load |
| Library load orchestration | Backend (`BackendInterface` → `MockBackend`) | Library service | UI calls the Protocol; never opens files |
| ZIP open, entry safety, zip-bomb caps, manifest location | Library service (`backend/library/archive.py`) | — | Qt-free; untrusted-input boundary (D-22) |
| Manifest YAML parse + schema | Library service (`manifest.py`) | — | Pure functions over bytes; unit-testable without Qt |
| CSV parse, consistency, values, declared limits | Library service (`waveforms.py`) | — | Pure functions; produces issues + read-only arrays |
| In-memory waveform storage | Library service / `MockBackend` | Phase 3 consumer | Held after VALID; no Protocol accessor until Phase 3 |
| Library Status UI state | Desktop UI (SetupTab) | Backend result | NOT LOADED/VALIDATING/VALID/INVALID driven by load outcomes (D-16) |
| Connection / hardware status | Desktop UI (StatusBanner) | Backend getters | SETUP-02 via existing strip (D-15) |
| Discovered variable/profile metadata | Backend → UI | Phase 3 consumer | Structured metadata from successful load is the Phase 3 contract |

## Project Constraints (from .cursor/rules/)

No `.cursor/rules/` directory present (verified). Binding constraints come from `CLAUDE.md` / `AGENTS.md` / CONTEXT.md:

- UI must never be the real-time control loop; no CSV/filesystem I/O inside future ros2_control update loops (load/validate now, prepare later).
- Reject invalid libraries; never silently repair.
- Variable/profile counts and names discovered from metadata — never hardcoded.
- UI imports `BackendInterface` only; composition root (`main.py`) is the sole `MockBackend` importer.
- `backend/` package stays Qt-free (enforced by `test_backend_package_is_qt_free`); numpy/PyYAML/stdlib are allowed there.
- Permanent AST architecture guard (`tests/test_architecture.py`) must stay green.
- No physical hardware; mock data only.
- Do not expand phase beyond approved scope (no selection/preview/prepared buffer/state machine).
- No additional frameworks without concrete need (no pandas, no ZIP/CSV third-party libraries).

## Standard Stack

### Core

| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| Python | ≥3.10 (env: 3.12.10) | Runtime | Locked by project |
| stdlib `zipfile` | 3.12 | Open archive in memory, enumerate `ZipInfo`, bounded member reads | Standard, no dependency; CRC check on read; `BadZipFile` for corrupt input `[VERIFIED: docs.python.org/3/library/zipfile.html + local probe]` |
| stdlib `csv` | 3.12 | Parse profile-only CSVs with per-row context | Exact row/column context for D-09 messages; handles quoting/CRLF |
| PySide6 | ≥6.7 (installed 6.11.2) | Setup UI, `QFileDialog`, `QTableWidget` | Locked stack |
| PyYAML | 6.0.3 | Parse `manifest.yaml` via a `SafeLoader` subclass | De-facto Python YAML; safe loader only `[VERIFIED: PyPI + pyyaml.org docs]` |
| pytest | ≥8 (installed 9.1.1) | Unit/integration tests | Existing harness |
| pytest-qt | ≥4.4 (installed 4.5.0) | Headless widget tests | Existing `qt_api=pyside6` |

### Supporting

| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| numpy | 2.x (installed 2.5.3; already a pyqtgraph dependency — `pip show pyqtgraph` → `Requires: colorama, numpy`) | Read-only `float64` arrays for validated waveforms | Declare as direct dependency (`numpy>=1.26`) because `backend/library/` imports it directly |
| stdlib `math` | — | `math.isfinite` per cell during parse | During CSV validation (keeps exact sample index) |
| stdlib `io` | — | `io.StringIO(text, newline="")` for `csv.reader` over decoded bytes | Always — no filesystem writes |
| stdlib `posixpath` / `re` | — | Join manifest dir + `file`, drive-letter detection | Archive name validation |
| stdlib `stat` | — | `stat.S_ISLNK(info.external_attr >> 16)` symlink detection | Entry safety pass |
| stdlib `dataclasses` | — | Frozen DTOs (`ValidationIssue`, `LibraryMetadata`, …) | Matches existing `StubBackend` style |

### Alternatives Considered

| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| In-memory `zipfile` read | Extract to `tempfile.TemporaryDirectory` | Adds cleanup, Windows file locks, and the temptation to use `extractall` (silent repair). No benefit for libraries this size. **Rejected.** |
| stdlib `csv` + `float` | `numpy.loadtxt` / `genfromtxt` | Faster but stops at first bad cell or silently parses `nan`; loses per-cell context. Use numpy only for storage after validation. |
| stdlib `csv` | pandas | Heavy new framework; violates "no new frameworks without need" |
| PyYAML `SafeLoader` subclass | ruamel.yaml | Detects duplicate keys natively but adds a dependency; 15-line subclass suffices |
| numpy arrays | `tuple[float, ...]` | No explicit dependency, but ~4× memory and worse Phase 3 pyqtgraph / Phase 4 buffer handoff |

**Installation (pyproject.toml change the planner must include in Wave 0):**

```toml
dependencies = [
    "PySide6>=6.7",
    "pyqtgraph>=0.13",
    "PyYAML>=6.0.2",
    "numpy>=1.26",
]
```

```powershell
pip install -e ".[dev]"
```

**Version verification (2026-09-28):**
- PyYAML 6.0.3 — `pip index versions PyYAML` → `PyYAML (6.0.3)`; installed locally but **not yet declared** in `pyproject.toml` `[VERIFIED: pip + pyproject.toml read]`
- numpy 2.5.3 — `pip index versions numpy` → `numpy (2.5.3)`; installed as pyqtgraph 0.14.0 dependency `[VERIFIED: pip show]`
- PySide6 6.11.2, pytest 9.1.1, pytest-qt 4.5.0 — imported and printed locally `[VERIFIED: local import]`

## Package Legitimacy Audit

| Package | Registry | Age | Downloads | Source Repo | slopcheck | Disposition |
|---------|----------|-----|-----------|-------------|-----------|-------------|
| PyYAML | PyPI | long-lived (v3→6 lineage) | ecosystem standard | https://github.com/yaml/pyyaml | [OK] | Approved — add `PyYAML>=6.0.2` to `pyproject.toml` |
| numpy | PyPI | long-lived | ecosystem standard | https://github.com/numpy/numpy | [OK] | Approved — add `numpy>=1.26` as direct dep (already transitive via pyqtgraph) |
| PySide6 | PyPI | established | high | Qt Company | N/A (existing dep) | Already approved Phase 1 |
| pytest / pytest-qt | PyPI | established | high | pytest-dev | N/A (existing dev deps) | Already approved |

**Packages removed due to slopcheck [SLOP] verdict:** none
**Packages flagged as suspicious [SUS]:** none

*slopcheck 0.6.1 ran this session: `slopcheck install -e pypi PyYAML numpy` → `numpy [OK]`, `PyYAML [OK]` (both already installed; pip reported "Requirement already satisfied"). No human legitimacy checkpoint required.*

## Architecture Patterns

### System Architecture Diagram

```
Researcher (Setup tab)
    │
    ├─ Session fields (UI-local: session_id, researcher, notes)
    │
    ├─ Open Library ZIP… ──► QFileDialog.getOpenFileName(filter="*.zip")
    │                         └─► read-only path QLineEdit (no load yet — D-05)
    │
    └─ Load & Validate ──► BackendInterface.load_library(path)
                              │
                              ▼
                         MockBackend ──► library service (Qt-free)
                              │
     ┌────────────────────────┴───────────────────────────────────────┐
     │ STAGE A — archive (fatal: stop after this stage if any issue)  │
     │  path exists / is a file? ── no ──► issue "<name>: file not found"
     │  ZipFile(path) ── BadZipFile/OSError ──► "<name>.zip: not a readable ZIP archive"
     │  for EVERY ZipInfo (before reading any bytes):                  │
     │    unsafe name (abs, .., drive, \, empty/. segment, NUL) ─► issue
     │    symlink / encrypted / duplicate name ─────────────────► issue
     │    entry count > MAX_ARCHIVE_ENTRIES ────────────────────► issue
     │    Σ file_size > MAX_TOTAL_UNCOMPRESSED_BYTES ───────────► issue
     │  locate manifest.yaml: root, else single top-level folder ─► else issue
     │  read referenced members (bounded) into dict[name, bytes]; close ZIP
     └────────────────────────┬───────────────────────────────────────┘
                              ▼
     ┌────────────────────────────────────────────────────────────────┐
     │ STAGE B — manifest (fatal if unparseable / not a mapping)      │
     │  decode utf-8-sig → StrictSafeLoader (rejects dup keys, tags)  │
     │  schema: library_version, sample_rate_hz>0, duration_s>0,      │
     │          profiles (unique letters), variables[name,file,unit,  │
     │          min_value?, max_value?, profiles?]                    │
     │  N = round(fs × duration_s); N ≥ 1                             │
     │  file refs: safe relative path → join to manifest dir → in archive?
     │  unreferenced *.csv (not ignored metadata) ─────────► issue    │
     └────────────────────────┬───────────────────────────────────────┘
                              ▼
     ┌────────────────────────────────────────────────────────────────┐
     │ STAGE C — per variable CSV (collect-all across variables)      │
     │  decode utf-8-sig → csv.reader                                 │
     │  header == declared profile set (missing / extra / duplicate)  │
     │  rows: ragged? blank interior? count == N?                     │
     │  cells: float() ok? math.isfinite? (aggregate per column)      │
     │  STAGE D — declared limits (only if min/max present; separate) │
     │  → read-only np.float64 array per (variable, profile)          │
     └────────────────────────┬───────────────────────────────────────┘
                              ▼
              ┌───────────────┴───────────────┐
              ▼                               ▼
     LibraryLoadResult(ok=False,       LibraryLoadResult(ok=True,
       issues=ALL, metadata=None)        issues=(), metadata=…)
     nothing retained                  waveforms kept in MockBackend
              │                               │
              ▼                               ▼
     Library Status=INVALID          Library Status=VALID
     inline violation panel          summary + QTableWidget
```

Status strip (Phase 1) stays a sibling of the tabs — SETUP-02 is satisfied without Setup-local connection UI.

### Recommended Project Structure

```
src/perturbation_ui/
├── main.py                          # composition root (unchanged role)
├── main_window.py                   # minimal: inject backend into SetupTab
├── backend/
│   ├── interface.py                 # + load_library / get_library_metadata / clear_library
│   ├── mock_backend.py              # delegates to library service; holds LoadedLibrary
│   └── library/                     # NEW — Qt-free
│       ├── __init__.py              # re-export DTOs + load_library_zip
│       ├── models.py                # ValidationIssue, VariableInfo, LibraryMetadata, LibraryLoadResult, LoadedLibrary
│       ├── limits.py                # MAX_ARCHIVE_ENTRIES, MAX_TOTAL_UNCOMPRESSED_BYTES, MAX_MANIFEST_BYTES, PROFILE_ID_PATTERN, …
│       ├── archive.py               # open ZIP, entry safety, caps, manifest location, bounded reads
│       ├── manifest.py              # StrictSafeLoader + schema validation
│       ├── waveforms.py             # CSV parse, consistency, values, declared limits → arrays
│       └── loader.py                # load_library_zip(path) -> LoadedLibrary | issues (stage gating)
├── widgets/
│   ├── status_banner.py             # unchanged SoT for connection
│   └── tabs/
│       └── setup_tab.py             # real Setup UI
tests/
├── conftest.py                      # StubBackend library methods; make_library_zip factory fixture
├── test_architecture.py             # keep; must stay green
├── test_library_archive.py          # LIB-02 (zip-level), LIB-06 (slip/bomb/symlink/dup/encrypted)
├── test_library_manifest.py         # LIB-02 (schema), LIB-03 (unique), LIB-07 (discovery)
├── test_library_waveforms.py        # LIB-03 (header/rows), LIB-04 (values), LIB-05 (limits)
├── test_library_loader.py           # LIB-01 end-to-end, LIB-07, LIB-08 (no repair / no residue)
├── test_backend_library.py          # Protocol + MockBackend
└── test_setup_tab.py                # UI flow with qtbot + monkeypatched getOpenFileName
```

No committed binary fixtures under `tests/fixtures/` — ZIPs are built per test in `tmp_path` (see Code Examples). The module split is a recommendation; the planner may merge `manifest.py`/`waveforms.py` into one `validate.py` as long as the stage order and `-k` test tokens hold.

### Pattern 1: Constructor-injected BackendInterface (Phase 1 pattern)

**What:** Widgets take `BackendInterface` in `__init__`; never import `mock_backend`.
**When to use:** SetupTab, matching StatusBanner.

```python
# Source: existing src/perturbation_ui/widgets/status_banner.py
class StatusBanner(QWidget):
    def __init__(self, backend: BackendInterface, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.backend = backend
```

### Pattern 2: Result object with full issue list (never raise-first-only)

**What:** `load_library` returns a DTO with `ok`, `issues: tuple[ValidationIssue, ...]`, and `metadata`. Exceptions are not the multi-error channel; only truly unexpected failures (bugs) propagate to the UI's D-11 modal.

```python
# models.py — Qt-free
from dataclasses import dataclass

@dataclass(frozen=True)
class ValidationIssue:
    message: str
    file: str | None = None          # archive-relative name, "manifest.yaml", or "<archive>.zip"
    variable: str | None = None
    profile: str | None = None
    sample_index: int | None = None  # 0-based, matches t[i] = i / fs

    def format_line(self) -> str:
        # "force_y.csv / profile D: NaN found at sample 428"
        where = self.file or ""
        if self.profile is not None:
            where = f"{where} / profile {self.profile}"
        return f"{where}: {self.message}" if where else self.message

@dataclass(frozen=True)
class VariableInfo:
    name: str
    unit: str
    file: str                          # CSV name as referenced in manifest (shown in Source File column)
    profiles: tuple[str, ...]          # manifest order
    sample_count: int
    min_value: float | None = None
    max_value: float | None = None

@dataclass(frozen=True)
class LibraryMetadata:
    source_name: str                   # e.g. "library.zip"
    library_version: str
    sample_rate_hz: float
    duration_s: float
    sample_count: int                  # N
    profiles: tuple[str, ...]          # top-level manifest order
    variables: tuple[VariableInfo, ...]  # manifest order

@dataclass(frozen=True)
class LibraryLoadResult:
    ok: bool
    issues: tuple[ValidationIssue, ...]
    metadata: LibraryMetadata | None
```

```python
# interface.py — Protocol extension (Phase 2)
class BackendInterface(Protocol):
    ...
    def load_library(self, path: str) -> LibraryLoadResult: ...
    def get_library_metadata(self) -> LibraryMetadata | None: ...
    def clear_library(self) -> None: ...
```

`interface.py` imports the DTOs from `perturbation_ui.backend.library.models` (Qt-free, so widgets importing them through `interface` is allowed by the architecture guard). Waveforms are **not** exposed on the Protocol in Phase 2; `MockBackend` keeps a private `LoadedLibrary(metadata, waveforms: Mapping[tuple[str, str], np.ndarray])`. Phase 3 adds a `get_waveform(variable, profile)` accessor — adding it now would expand scope.

### Pattern 3: ZIP file pick without auto-load

**What:** Static `QFileDialog.getOpenFileName` returns a **tuple** `(fileName, selectedFilter)`; `fileName == ""` on cancel. Write the path only; Load & Validate stays a separate action.

```python
# Source: https://doc.qt.io/qtforpython-6/PySide6/QtWidgets/QFileDialog.html
# (return type documented as "(fileName, selectedFilter)")
from PySide6.QtWidgets import QFileDialog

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

The dialog filter is a convenience, not a security control: the backend decides by content (`zipfile`), so a renamed non-ZIP or an "All files" selection still yields the inline `not a readable ZIP archive` issue (D-23).

### Pattern 4: Archive entry safety before any read (LIB-06, D-22)

**What:** Validate every `ZipInfo` in `infolist()` — including entries the manifest never references and OS metadata that will be ignored — before calling `read()`/`open()` on anything. Collect all entry issues, then stop (Stage A is fatal).

```python
# archive.py — sketch
import re, stat, zipfile

_DRIVE_RE = re.compile(r"^[A-Za-z]:")

def entry_name_problem(name: str) -> str | None:
    if "\x00" in name:
        return "contains a NUL character"
    if "\\" in name:
        return "uses backslash separators"          # reject, never rewrite
    if name.startswith("/"):
        return "is an absolute path"
    if _DRIVE_RE.match(name):
        return "starts with a drive letter"
    parts = name.rstrip("/").split("/")             # directory entries end with "/"
    if any(p == ".." for p in parts):
        return "contains a '..' segment"
    if any(p in ("", ".") for p in parts):
        return "contains an empty or '.' path segment"
    return None

def entry_flag_problem(info: zipfile.ZipInfo) -> str | None:
    if info.flag_bits & 0x1:
        return "is encrypted (password-protected entries are not supported)"
    if stat.S_ISLNK(info.external_attr >> 16):
        return "is a symbolic link"
    return None
```

Also in Stage A: duplicate names (`len(set(names)) != len(names)`, report each duplicate), `len(infolist()) > MAX_ARCHIVE_ENTRIES`, `sum(i.file_size for i in infolist()) > MAX_TOTAL_UNCOMPRESSED_BYTES`, manifest `file_size > MAX_MANIFEST_BYTES`. Message shape per UI-SPEC: `library.zip: entry ../evil.csv escapes the library root`.

Manifest `file` values go through the **same** `entry_name_problem` check (as a relative reference), then `posixpath.join(manifest_dir, file)` and an exact membership test against the archive name set. Because nothing is written to disk, containment is a pure name check; `Path.resolve()`/`is_relative_to` (the folder-era approach) no longer applies.

### Pattern 5: In-memory, bounded member reads

**What:** Read only the manifest and manifest-referenced CSVs, inside a `with zipfile.ZipFile(path) as zf:` block, then close the handle before parsing. Declared `file_size` is a hard upper bound on returned bytes — this session verified that a central directory declaring a smaller `file_size` than the real data raises `BadZipFile: Bad CRC-32` instead of returning extra bytes — so the Stage A size cap is trustworthy.

```python
def read_members(path, names) -> tuple[dict[str, bytes], list[ValidationIssue]]:
    data, issues = {}, []
    with zipfile.ZipFile(path) as zf:                   # closes handle (Windows lock) on exit
        for name in names:
            try:
                data[name] = zf.read(name)
            except (zipfile.BadZipFile, NotImplementedError, RuntimeError, OSError, EOFError) as exc:
                # Bad CRC / unsupported compression (e.g. Deflate64) / encrypted / truncated
                issues.append(ValidationIssue(f"cannot be read from the archive ({exc})", file=name))
    return data, issues
```

`zlib.error` can also surface from corrupt deflate streams; include it in the caught tuple.

### Pattern 6: Manifest location

**What:** Consider only "content" entries — not directories, not ignored metadata (`__MACOSX/…`, any segment starting with `.`, `Thumbs.db`, `desktop.ini`).
1. If `manifest.yaml` exists at root → manifest dir = `""`.
2. Else if every content entry shares one top-level folder `F/` and `F/manifest.yaml` exists → manifest dir = `"F/"`.
3. Else → `library.zip: no manifest.yaml found at the archive root or in a single top-level folder`.

Exact, case-sensitive name `manifest.yaml`. If a `manifest.yml` or `Manifest.yaml` is present, add a hint to the message ("found Manifest.yaml — the file must be named manifest.yaml") but still reject.

### Pattern 7: Derived time axis and row count

```python
# waveforms.py / manifest.py
expected_samples = round(sample_rate_hz * duration_s)      # D-20
# reject when expected_samples < 1 (e.g. fs=1, duration=0.1)
# time axis (Phase 3/4 use; not validated): t = np.arange(N) / sample_rate_hz
```

No time column exists, so there is nothing to check for monotonicity or spacing. See Pitfall 7 for the `round()` half-to-even edge case.

### Anti-Patterns to Avoid

- **`ZipFile.extract()` / `extractall()`:** silently strips `..`, leading `/`, and drive letters (verified: `../evil.csv → evil.csv`, `C:/drive.csv → drive.csv`). That is a repair, not a rejection (LIB-08). Never call them.
- **`zipfile.Path` for traversal checks:** docs state it does not sanitize names; it is not a safety mechanism.
- **Checking names only for manifest-referenced files:** LIB-06 covers *archive entries*; an unreferenced `../evil.txt` must still reject the archive.
- **Rewriting names/headers/values** (backslash → slash, lowercasing profile IDs, stripping BOM-less junk, filling NaN, clipping to limits): silent repair.
- **Hardcoded A–F or variable names in production code:** violates LIB-07 / D-14 / D-21. Fixtures may use `A,B`.
- **Auto-load on file select:** violates D-05.
- **Modal for corrupt ZIP / INVALID library:** violates D-08 / D-23.
- **Importing MockBackend from widgets or opening files in SetupTab:** breaks the architecture guard.
- **Duplicating connection status on Setup:** violates D-15.
- **Changing TAB_SPECS labels/order or moving StatusBanner:** out of scope; only inject backend into SetupTab construction.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| ZIP container parsing | Manual central-directory parsing | stdlib `zipfile` | CRC checks, ZIP64, compression methods, `BadZipFile` on corruption |
| YAML parsing | Custom line parser | `yaml.load(text, Loader=StrictSafeLoader)` (a `yaml.SafeLoader` subclass) | Tags, nesting, errors with line marks; unsafe `yaml.load` is an RCE footgun |
| CSV splitting | `line.split(",")` | `csv.reader(io.StringIO(text, newline=""))` | Quoted fields, CRLF, embedded commas |
| Finite float checks | String search for `"nan"` | `float()` + `math.isfinite` | Catches `NaN`, `nan`, `inf`, `-Infinity` variants |
| File picker | Custom browser widget | `QFileDialog.getOpenFileName` | Native UX; filter support |
| Multi-column variable list | Hand-built grid | `QTableWidget` | D-12/D-14 |
| Collecting errors | Free-form string list | Structured `ValidationIssue` | Actionable D-09 formatting; testable fields |

**Key insight:** The only custom safety code needed is the **entry-name / flag validator** (Pattern 4) and a **strict duplicate-key YAML loader** — both are small and exist precisely because the stdlib/PyYAML defaults choose *silent repair or silent last-wins* over rejection.

## Runtime State Inventory

Not a rename/migration phase in the code sense, but the format change supersedes existing planning artifacts:

| Category | Items Found | Action Required |
|----------|-------------|------------------|
| Stored data | None — no code or fixtures from the folder-era plans have been executed (`tests/` contains only Phase 1 files; no `tests/fixtures/`, no `backend/library/`) | None |
| Live service config | None | None |
| OS-registered state | None | None |
| Secrets/env vars | None | None |
| Build artifacts | PyYAML 6.0.3 installed in the dev environment but not declared in `pyproject.toml` | Declare `PyYAML>=6.0.2` and `numpy>=1.26` in Wave 0 |
| Planning artifacts | `02-01..02-06-PLAN.md` (directory fixtures, `copy_library_fixture`, lowercase `a,b` profiles, `TIME_SPACING_ABS_TOL`, `Browse Folder`), `02-VALIDATION.md` (folder-era task map), `02-PATTERNS.md` (`browseFolderButton`, `getExistingDirectory`) | Planner regenerates all six plans and refreshes `02-VALIDATION.md`; PATTERNS object names must follow UI-SPEC (`openLibraryButton`) |

## Common Pitfalls

### Pitfall 1: Using `extractall` "because it's safe"
**What goes wrong:** Traversal entries are silently renamed and extracted; the library is accepted.
**Why it happens:** Python docs say extract "attempts to prevent" traversal — by stripping, not rejecting.
**How to avoid:** In-memory reads only; explicit `entry_name_problem` rejection (Pattern 4). Test that `../evil.csv`, `/abs.csv`, `C:/drive.csv` each produce an issue.
**Warning signs:** Any `extract`/`extractall`/`TemporaryDirectory` in `backend/library/`.

### Pitfall 2: Backslash names look different on Windows vs Linux
**What goes wrong:** A test passes on Windows but the check is bypassable (or vice versa).
**Why it happens:** Verified this session: on Windows, `zipfile` converts `os.sep` (`\`) to `/` when constructing `ZipInfo`, **including when reading** — an entry stored as `..\back.csv` is listed as `../back.csv`. On Linux it stays `..\back.csv`.
**How to avoid:** Reject `\` outright **and** reject `..` segments after splitting on `/`. Both paths then fail closed on both OSes. To create a raw backslash name in a test, set `info.filename = "..\\back.csv"` after constructing `ZipInfo` (the constructor normalizes on Windows).
**Warning signs:** Tests that only pass on one OS; assertions on exact namelist text containing `\`.

### Pitfall 3: Duplicate entry names (ambiguous archive)
**What goes wrong:** Two `force_x.csv` entries; the validator reads one, another tool (Excel, Explorer, a future rclpy loader) reads the other.
**Why it happens:** `zipfile` writes duplicates with only a `UserWarning` and `read(name)` returns the **last** one (verified).
**How to avoid:** Stage A rejects any duplicate name. Test via `writestr` twice under `warnings.catch_warnings()`.

### Pitfall 4: PyYAML silently accepts duplicate keys
**What goes wrong:** `sample_rate_hz: 1000` then `sample_rate_hz: 500` → 500 used, no error (verified: `a: 1\na: 2 → {'a': 2}`).
**How to avoid:** `StrictSafeLoader` (Code Examples) raises `ConstructorError` with a line mark on duplicate keys; map it to `manifest.yaml: duplicate key 'sample_rate_hz' (line 3)`. It still refuses `!!python/...` tags (verified).

### Pitfall 5: YAML/Python type traps in manifest numbers and profile IDs
**What goes wrong (all verified this session):**
- `sample_rate_hz: 1e3` → **string** `'1e3'` (PyYAML's YAML 1.1 float needs a dot and a signed exponent: `1.0e+3` → `1000.0`).
- `sample_rate_hz: true` → `True`, and `bool` is an `int` subclass, so `isinstance(v, (int, float))` passes.
- `.nan` / `.inf` → float NaN/Inf; `nan > 0` is False but `inf > 0` is True.
- Profile list `[No, On, Off]` → `[False, True, False]`; `null` → `None`. (`Y`, `N`, `None` stay strings in PyYAML 6.)
- `library_version: 1.10` → float `1.1`.
**How to avoid:** Numbers: `isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v > 0`; message for strings hints `write 1000 or 1.0e+3`. Profile IDs: require `str` matching `PROFILE_ID_PATTERN` (Open Question 2). `library_version`: require `str` with hint "quote it, e.g. '1.10'".

### Pitfall 6: CSV encoding and Excel artefacts
**What goes wrong:** Excel "CSV UTF-8" adds a BOM → first header becomes `\ufeffA` and "profile A missing" appears. Excel in comma-decimal locales writes `A;B;C` / `0,12` → one column named `A;B;C`.
**How to avoid:** Decode with `utf-8-sig` (verified BOM stripped); `UnicodeDecodeError` → `force_x.csv: not valid UTF-8 text`. When the header has one cell containing `;`, add a hint: "columns must be comma-separated". Do **not** auto-detect delimiters (that would be repair).

### Pitfall 7: `round()` half-to-even and float products
**What goes wrong:** `round(2.5) == 2`, `round(1000 * 0.0015) == 2` (product is `1.5`); `0.1*3*10 == 3.0000000000000004` (rounds to 3, fine).
**How to avoid:** Use `round()` exactly as locked in D-20 and reject `N < 1`. Whether to additionally reject non-integral products (e.g. `1.5` samples) is Open Question 3 (recommended default: reject). Fixtures use exact products (`fs=1000, duration_s=0.004 → 4`).

### Pitfall 8: Issue flood from a bad column
**What goes wrong:** A 60 000-row column of `NaN` produces 60 000 issues; the QLabel/QListWidget freezes and the list is useless.
**How to avoid:** Aggregate per `(file, profile, reason)`: report first sample index + count — `force_y.csv / profile D: NaN found at sample 428 (and 1 203 more samples)`. Every violating column and rule still appears, so D-09 "full list" holds. Also cap ragged/blank-row issues per file the same way (Open Question 6).

### Pitfall 9: Sample index vs spreadsheet row confusion
**What goes wrong:** Researcher opens Excel at "row 428" and sees the wrong value (Excel row = sample + 2 because of 1-based rows and the header).
**How to avoid:** Report 0-based `sample` (matches `t[i]`) plus the CSV line: `NaN found at sample 428 (CSV line 430)`.

### Pitfall 10: Windows file lock after load
**What goes wrong:** Researcher edits/replaces the ZIP after a failed validation and Windows says the file is in use.
**How to avoid:** Always `with zipfile.ZipFile(...)`; close before parsing. Test: after `load_library`, `os.replace`/`unlink` of the ZIP succeeds (fails on Windows if a handle leaked).

### Pitfall 11: Case-sensitive references on a case-insensitive OS
**What goes wrong:** Manifest says `Force_X.csv`, archive has `force_x.csv`; researcher sees both as "the same file" in Explorer.
**How to avoid:** Keep exact matching (no repair) but add a hint when a case-insensitive match exists: `manifest.yaml: references Force_X.csv, which is not in the archive (did you mean force_x.csv? names are case-sensitive)`.

### Pitfall 12: Breaking TAB_SPECS / SetupTab zero-arg construction
**What goes wrong:** `test_tabs.py` / shell smoke fail when SetupTab requires `backend` (`_build_tabs` calls `tab_class()` today).
**How to avoid:** Inject backend for SetupTab only in `_build_tabs`; update tests that construct SetupTab/MainWindow. Do not change tab labels or count.

### Pitfall 13: Library DTOs defined in widgets
**What goes wrong:** Backend cannot return typed metadata without importing Qt.
**How to avoid:** DTOs in `backend/library/models.py` (Qt-free); UI only formats.

### Pitfall 14: Validating on the UI thread
**What goes wrong:** UI freezes on Load & Validate.
**Why it's acceptable now:** Measured 0.089 s (csv+float) + 0.076 s (to read-only ndarray) for a 3.4 MB, 60 000 × 6 CSV. Keep sync load; set VALIDATING and call `QApplication.processEvents()` once before the call so the chip repaints. Revisit with a worker thread only if real libraries exceed a few seconds. `[VERIFIED: local timing]`

## Code Examples

### Strict YAML loader (duplicate keys rejected, safe tags only)

```python
# manifest.py — verified locally with PyYAML 6.0.3
import yaml
from yaml.constructor import ConstructorError

class StrictSafeLoader(yaml.SafeLoader):
    """SafeLoader that rejects duplicate mapping keys instead of keeping the last one."""

def _construct_mapping(loader, node, deep=False):
    loader.flatten_mapping(node)
    seen = set()
    for key_node, _ in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in seen:
            raise ConstructorError(None, None, f"duplicate key {key!r}", key_node.start_mark)
        seen.add(key)
    return loader.construct_mapping(node, deep=deep)

StrictSafeLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_mapping
)

def parse_manifest(raw: bytes):
    text = raw.decode("utf-8-sig")                 # UnicodeDecodeError -> issue
    return yaml.load(text, Loader=StrictSafeLoader)  # yaml.YAMLError -> issue with problem_mark.line + 1
```

### CSV column parse with aggregated value issues

```python
# waveforms.py — sketch
import csv, io, math
import numpy as np

def parse_profile_csv(name, raw, declared_profiles, expected_samples):
    issues = []
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None, [ValidationIssue("not valid UTF-8 text", file=name)]
    rows = list(csv.reader(io.StringIO(text, newline="")))
    while rows and rows[-1] == []:                 # trailing blank lines only (Open Question 5)
        rows.pop()
    if not rows:
        return None, [ValidationIssue("is empty (no header row)", file=name)]
    header, data = rows[0], rows[1:]
    # header checks: duplicates, missing declared, extra undeclared -> issues
    # row checks: blank interior rows, len(row) != len(header) -> issues
    if len(data) != expected_samples:
        issues.append(ValidationIssue(
            f"expected {expected_samples} samples, found {len(data)}", file=name))
    # per column: float() / math.isfinite with (first_index, count) aggregation
    # on success: arr = np.asarray(values, dtype=np.float64); arr.flags.writeable = False
    ...
```

### Test ZIP factory (conftest.py)

```python
# tests/conftest.py — build libraries in tmp_path; no committed binaries
import zipfile
import pytest

VALID_MANIFEST = (
    "library_version: '1.0'\n"
    "sample_rate_hz: 1000\n"
    "duration_s: 0.004\n"
    "profiles: [A, B]\n"
    "variables:\n"
    "  - {name: force_x, file: force_x.csv, unit: N}\n"
    "  - {name: force_y, file: force_y.csv, unit: N, min_value: -5.0, max_value: 5.0}\n"
)
VALID_FILES = {
    "manifest.yaml": VALID_MANIFEST,
    "force_x.csv": "A,B\n0.0,1.0\n0.1,1.1\n0.2,1.2\n0.3,1.3\n",
    "force_y.csv": "A,B\n0.0,-1.0\n0.5,-1.5\n1.0,-2.0\n1.5,-2.5\n",
}

@pytest.fixture
def make_library_zip(tmp_path):
    def _make(files=None, *, name="library.zip", prefix="", raw_entries=()):
        path = tmp_path / name
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
            for arcname, content in (VALID_FILES if files is None else files).items():
                zf.writestr(prefix + arcname, content)
            for info, content in raw_entries:      # pre-built ZipInfo for slip/symlink cases
                zf.writestr(info, content)
        return path
    return _make
```

Special fixtures (all verified to be constructible with stdlib this session):

| Case | How to build |
|------|--------------|
| Nested manifest | `make_library_zip(prefix="my_library/")` |
| Zip-slip `..` / absolute / drive | `raw_entries=[(zipfile.ZipInfo("../evil.csv"), "A\n1\n")]`, `"/abs.csv"`, `"C:/drive.csv"` |
| Backslash name | `zi = zipfile.ZipInfo("x"); zi.filename = "..\\back.csv"` |
| Symlink | `zi.create_system = 3; zi.external_attr = (stat.S_IFLNK \| 0o777) << 16` |
| Duplicate entry | `writestr("force_x.csv", …)` twice inside `warnings.catch_warnings()` |
| Encrypted | `writestr` resets `flag_bits`, so byte-patch: set bit 0 at local header offset +6 and central directory offset +8 (`raw[raw.find(b"PK\x03\x04") + 6] \|= 1`, `raw[raw.find(b"PK\x01\x02") + 8] \|= 1`) |
| Unsupported compression | Patch method field to 9 (Deflate64) at local +8 / central +10 → `NotImplementedError` on read |
| Corrupt / not a ZIP | `path.write_bytes(b"not a zip")`, empty file, or valid ZIP bytes truncated by 30 bytes (all → `BadZipFile`) |
| Zip-bomb caps | `monkeypatch.setattr(limits, "MAX_TOTAL_UNCOMPRESSED_BYTES", 100)` and write >100 bytes; same for `MAX_ARCHIVE_ENTRIES` — never build real bombs in tests. Modules must read the constant via `limits.X` at call time for monkeypatching to take effect. |

### Monkeypatch the ZIP dialog in UI tests

```python
def test_open_zip_sets_path_without_loading(qtbot, monkeypatch, stub_backend, tmp_path):
    zip_path = tmp_path / "library.zip"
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

Cancel case: return `("", "")` and assert the path field is unchanged.

### MainWindow injection (minimal shell wiring)

```python
def _build_tabs(self) -> None:
    for tab_class, label in TAB_SPECS:
        widget = SetupTab(self.backend) if tab_class is SetupTab else tab_class()
        self.tabs.addTab(widget, label)
```

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| Library as a folder + `Path.resolve` containment | Single `.zip`, in-memory read, name-level containment | 2026-09-28 (D-17..D-22) | No filesystem writes; zip-slip/bomb now in scope |
| CSV with `time` column + spacing tolerance | Profile-only columns; `t[i] = i / fs` derived | 2026-09-28 (D-19/D-20) | `TIME_SPACING_ABS_TOL` and monotonic checks deleted |
| Lowercase fixture profiles `a,b` | Letter symbols as declared (fixtures `A,B`) | 2026-09-28 (D-21) | UI shows `A–F`/`A, C, D` from data |
| `yaml.load` default | `SafeLoader` (+ duplicate-key rejection) | PyYAML 5.1+ guidance | Prevents object construction; no last-wins keys |
| `extractall` for archives | Inspect every `ZipInfo`, reject, read in memory | Python docs "never extract untrusted archives without prior inspection" | Rejection instead of silent sanitizing |

**Deprecated/outdated:**
- `QFileDialog.getExistingDirectory` / Browse Folder / `browseFolderButton` — replaced by `getOpenFileName` / Open Library ZIP… / `openLibraryButton`.
- `tests/fixtures/libraries/*` directory trees and `copy_library_fixture` — replaced by `make_library_zip`.
- `TIME_SPACING_ABS_TOL`, time-column numeric/monotonic checks — removed by D-20.
- `yaml.load(stream)` without a safe Loader — unsafe `[CITED: pyyaml.org/wiki/PyYAMLDocumentation]`.

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | Profile IDs are single uppercase ASCII letters (`PROFILE_ID_PATTERN = r"^[A-Z]$"`) | Open Question 2 | A lab library using lowercase or multi-letter IDs is rejected (actionable message, but needs re-export) |
| A2 | Non-integral `fs × duration_s` (beyond `1e-9` relative) should be rejected rather than rounded | Open Question 3 | Stricter than a literal reading of D-20; could reject a library the lab considers valid |
| A3 | Zip-bomb caps (1 000 entries, 256 MiB total uncompressed, 1 MiB manifest) are well above real lab libraries (estimate: 12 variables × 1 kHz × 60 s × 6 profiles ≈ 52 MB CSV text) | Open Question 4 | Very long or high-rate libraries hit the cap; constants are named and easy to raise |
| A4 | Libraries are produced with standard tools (Windows "Compress to ZIP", 7-Zip, Python) using Deflate/Stored and forward-slash names | Pitfalls 2, Pattern 5 | Deflate64 or backslash-named archives are rejected with actionable messages |
| A5 | Researchers can supply UTF-8 (with or without BOM), comma-delimited, dot-decimal CSVs | Pitfall 6 | Locale-specific Excel exports rejected; message hints the fix |
| A6 | Sync load on the UI thread is acceptable for Phase 2 | Pitfall 14 | Need a worker thread earlier than planned (measured 0.17 s for 3.4 MB) |
| A7 | Session ID empty does not block Load (carried from 2026-09-25 lock) | Open Question 9 | Planner ambiguity only |

## Open Questions (RESOLVED)

1. **Manifest schema field names and types** — **RESOLVED**
   - **Locked:** Top-level required: `library_version` (str; non-str → issue "quote it"), `sample_rate_hz` (int/float, not bool, finite, > 0), `duration_s` (same), `profiles` (non-empty list of unique profile IDs), `variables` (non-empty list of maps). Per variable required: `name` (non-empty str, unique), `file` (str, safe relative archive path, unique across variables), `unit` (str; empty allowed). Optional: `min_value`/`max_value` (finite numbers; if both present `min_value <= max_value`, else manifest issue), `profiles` (per-variable override — non-empty, unique, subset of top-level `profiles`; defaults to the top-level list). Unknown keys are ignored (not an error, not repaired). Duplicate YAML keys → issue (StrictSafeLoader). Manifest must decode as UTF-8 and be ≤ `MAX_MANIFEST_BYTES`.
   - Fixture convention changes from lowercase `a,b` to uppercase `A,B` (D-21).

2. **Profile ID format** — **Recommended default (planner locks; user may override):** `PROFILE_ID_PATTERN = r"^[A-Z]$"` — each profile ID is one uppercase ASCII letter, matched case-sensitively against CSV headers. This makes D-21's "letter symbols" and the `A–F` / `A, C, D` display well-defined, and automatically excludes `None` (which Phase 3 uses as the "no perturbation" option). No count or specific letters are hardcoded. Display formatter: sort by manifest order; if the IDs are consecutive letters and there are ≥ 3, show `first–last`, else comma-join.

3. **Row count N** — **RESOLVED with one recommended default**
   - **Locked (D-20):** `N = round(sample_rate_hz * duration_s)`; every CSV must have exactly `N` data rows (header excluded, trailing fully-blank lines excluded). `N < 1` → manifest issue.
   - **Recommended default:** also reject when `abs(fs*duration_s - N) > 1e-9 * max(1.0, fs*duration_s)` with `manifest.yaml: sample_rate_hz × duration_s = 1.5 is not a whole number of samples`. This avoids half-to-even surprises (`round(2.5) == 2`). If the user prefers the literal D-20 reading, drop this check — only one test changes. Name the constant `SAMPLE_COUNT_REL_TOL = 1e-9`.

4. **In-memory vs temp extraction; zip-bomb limits** — **RESOLVED**
   - **Locked:** In-memory only (no temp dir, no `extract`/`extractall`). Constants in `backend/library/limits.py`: `MAX_ARCHIVE_ENTRIES = 1_000`, `MAX_TOTAL_UNCOMPRESSED_BYTES = 256 * 1024 * 1024`, `MAX_MANIFEST_BYTES = 1 * 1024 * 1024`. Caps are computed from declared `ZipInfo.file_size` before any read (trustworthy because reads never exceed the declared size — CRC error otherwise). No compression-ratio cap: flat/all-zero waveform columns legitimately compress > 100:1.

5. **Unreferenced / metadata entries and blank lines** — **RESOLVED**
   - **Locked:** Ignore directory entries, anything under `__MACOSX/`, any path segment starting with `.` (e.g. `.DS_Store`), `Thumbs.db`, `desktop.ini`. Any other `.csv` (extension matched case-insensitively) not referenced by the manifest → issue `library.zip: force_z.csv is not referenced by manifest.yaml`. Other unreferenced files (e.g. `README.txt`) are ignored. **All** entries, ignored or not, still go through name safety, symlink/encryption/duplicate checks and count toward caps.
   - CSV: fully blank lines at end of file are not data; a blank line between data rows → issue with sample index; a row with the wrong number of fields → issue.

6. **Issue volume** — **RESOLVED**
   - **Locked:** Aggregate per `(file, profile, reason)` as first sample + count of further occurrences; per-file row-shape issues aggregated the same way. Every violated rule for every column is still listed (D-09).

7. **Backslash separators in entry names** — **RESOLVED**
   - **Locked:** Reject (`uses backslash separators`). Never rewrite to `/`. On Windows, `zipfile` already presents them as `/`, so `..\x` is caught by the `..` rule there and by the backslash rule on Linux.

8. **Waveform storage and exposure** — **RESOLVED**
   - **Locked:** After a VALID load, each `(variable, profile)` column is a read-only `np.float64` array (`arr.flags.writeable = False`) inside a private `LoadedLibrary` held by `MockBackend`; replaced on reload, dropped by `clear_library()` or any INVALID load. No waveform accessor on `BackendInterface` in Phase 2 (Phase 3 adds it). `numpy>=1.26` becomes a direct dependency.

9. **Session ID vs Load enablement** — **RESOLVED** (unchanged from 2026-09-25)
   - **Locked:** Empty Session ID does not disable Load & Validate; muted hint `Session ID is required before running an experiment (later).` Load enablement depends only on a non-empty path and not VALIDATING.

10. **Header column order** — **RESOLVED**
    - **Locked:** The CSV header must contain exactly the variable's declared profile set — no missing, no extra, no duplicate columns. Column order may differ from the manifest (columns are matched by name). Metadata and display use manifest order.

11. **Stage gating** — **RESOLVED**
    - **Locked:** Stage A (file/archive/entries/manifest location) issues are fatal — return them without reading members. Stage B manifest parse failure or non-mapping root is fatal; schema issues are collected, and CSV checks still run for every variable whose own entry is well-formed (so one bad variable does not hide others). Stages C/D collect across all variables.

12. **Existing Phase 2 plans** — **RESOLVED**
    - **Locked:** `02-01..02-06-PLAN.md`, `02-VALIDATION.md`, and the folder-specific parts of `02-PATTERNS.md` are superseded (see DISCUSSION-LOG 2026-09-28); regenerate them from this research. No code from those plans has been executed.

## Environment Availability

| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| Python | Runtime | ✓ | 3.12.10 | — |
| stdlib `zipfile` / `csv` / `io` / `stat` | Archive + CSV handling | ✓ | 3.12 stdlib | — |
| PySide6 | Setup UI / dialogs | ✓ | 6.11.2 | — |
| pytest + pytest-qt | Tests | ✓ | 9.1.1 / 4.5.0 | — |
| PyYAML | Manifest parse | ✓ installed, ✗ not declared | 6.0.3 | Declare `PyYAML>=6.0.2` in Wave 0 |
| numpy | Read-only waveform arrays | ✓ transitive, ✗ not declared | 2.5.3 | Declare `numpy>=1.26` in Wave 0 |
| slopcheck | Package legitimacy | ✓ | 0.6.1 | — |
| ctx7 CLI | Doc lookup | ✗ | — | Official Python / Qt / PyYAML docs + local probes used |
| Knowledge graph | Cross-doc intel | ✗ | — | `graphify.enabled: false`; skipped |

**Missing dependencies with no fallback:** none.
**Missing dependencies with fallback:** PyYAML and numpy are present but must be declared in `pyproject.toml` before execution relies on them.

## Validation Architecture

> Nyquist validation enabled (`workflow.nyquist_validation: true`). `workflow.tdd_mode: true` — RED tests first for the library service; UI glue follows once the domain is green. MVP mode: after the first archive + manifest + CSV green path exists, land the vertical "valid ZIP appears in the Setup table via the backend" slice before polishing every edge case.

### Test Framework

| Property | Value |
|----------|-------|
| Framework | pytest 9.x + pytest-qt 4.x (`qt_api = pyside6`) |
| Config file | `pyproject.toml` → `[tool.pytest.ini_options]` (`testpaths=["tests"]`, `pythonpath=["src"]`) |
| Quick run command | `python -m pytest tests/test_library_archive.py tests/test_library_manifest.py tests/test_library_waveforms.py tests/test_architecture.py -q` |
| Full suite command | `python -m pytest -q` |

### Phase Requirements → Test Map

| Req ID | Behavior | Test Type | Automated Command | File Exists? |
|--------|----------|-----------|-------------------|-------------|
| SETUP-01 | Session ID / Researcher / Notes fields; Session ID hint; empty Session ID does not block Load | ui | `python -m pytest tests/test_setup_tab.py -k session -q` | ❌ Wave 0 |
| SETUP-02 | Status strip visible with Setup active; no connection chips inside Setup | ui / regression | `python -m pytest tests/test_banner_persistence.py tests/test_setup_tab.py -k connection -q` | ✅ persistence / ❌ setup assert |
| LIB-01 | Valid ZIP (root manifest **and** single-top-folder manifest) loads via library service and `MockBackend`; Open ZIP sets path without loading; cancel leaves path | unit / integration / ui | `python -m pytest tests/test_library_loader.py tests/test_backend_library.py tests/test_setup_tab.py -k "load or open_zip" -q` | ❌ Wave 0 |
| LIB-02 | Not a ZIP / empty / truncated → inline issue; no manifest; manifest in two folders; malformed YAML (line reported); duplicate YAML key; missing/wrong-type fields; referenced CSV absent (with case hint); unreferenced CSV | unit | `python -m pytest tests/test_library_archive.py tests/test_library_manifest.py -k structural -q` | ❌ Wave 0 |
| LIB-03 | Row count ≠ N; missing / extra / duplicate header columns; ragged rows; interior blank row; duplicate variable names / profile IDs / file refs; per-variable profiles not a subset | unit | `python -m pytest tests/test_library_manifest.py tests/test_library_waveforms.py -k consistency -q` | ❌ Wave 0 |
| LIB-04 | Non-numeric cell, NaN, ±Inf (aggregated first sample + count, CSV line); `sample_rate_hz`/`duration_s` ≤ 0, bool, string `1e3`, `.nan`/`.inf`; N < 1; BOM CSV accepted; non-UTF-8 rejected | unit | `python -m pytest tests/test_library_manifest.py tests/test_library_waveforms.py -k values -q` | ❌ Wave 0 |
| LIB-05 | Declared min/max violations reported per profile; variable without limits gets no range check; `min_value > max_value` → manifest issue | unit | `python -m pytest tests/test_library_waveforms.py -k limits -q` | ❌ Wave 0 |
| LIB-06 | Entries `../evil.csv`, `/abs.csv`, `C:/drive.csv`, backslash name, symlink, duplicate name, encrypted flag, unsupported compression → rejected (even when unreferenced); manifest `file: ../x.csv` rejected; entry-count and total-size caps (monkeypatched) rejected | unit | `python -m pytest tests/test_library_archive.py tests/test_library_manifest.py -k containment -q` | ❌ Wave 0 |
| LIB-07 | Metadata variables/profiles equal manifest (e.g. 3 variables with profiles `A, C, D`); table rows and Profiles column come from metadata; display formatter `A–F` vs `A, C, D` | unit / ui | `python -m pytest tests/test_library_loader.py tests/test_setup_tab.py -k discover -q` | ❌ Wave 0 |
| LIB-08 | ZIP bytes unchanged after load (hash); no new files in `tmp_path` or temp dir; invalid → `metadata is None` and prior valid library cleared; ZIP can be deleted immediately after load (handle closed); no code path calls `extract`/`extractall` | unit | `python -m pytest tests/test_library_loader.py tests/test_backend_library.py -k no_repair -q` | ❌ Wave 0 |
| D-23 / D-08 | Corrupt ZIP shows INVALID chip + inline line `library.zip: not a readable ZIP archive`; no `QMessageBox` | ui | `python -m pytest tests/test_setup_tab.py -k invalid -q` | ❌ Wave 0 |
| UISH-03 | UI never imports MockBackend/ROS 2; backend (incl. `backend/library/`) Qt-free | architecture | `python -m pytest tests/test_architecture.py -q` | ✅ |

A static guard for LIB-08 is cheap: an AST or text test asserting no `extract(`/`extractall(`/`TemporaryDirectory` call appears under `src/perturbation_ui/backend/library/` (AST attribute-name walk, consistent with `test_architecture.py`).

### Sampling Rate

- **Per task commit:** the task's focused test file + `tests/test_architecture.py`
- **Per wave merge:** `python -m pytest -q`
- **Phase gate:** Full suite green before `/gsd-verify-work`

### Wave 0 Gaps

- [ ] `pyproject.toml` — add `PyYAML>=6.0.2`, `numpy>=1.26`
- [ ] `tests/conftest.py` — `make_library_zip` factory fixture + `VALID_FILES` (uppercase `A,B`, `fs=1000`, `duration_s=0.004` → N=4); helpers for raw `ZipInfo` entries and byte-patched encrypted/Deflate64 archives; StubBackend `load_library` / `get_library_metadata` / `clear_library` with call recording (`load_calls`) and configurable result
- [ ] `tests/test_library_archive.py` — LIB-02 (zip-level), LIB-06
- [ ] `tests/test_library_manifest.py` — LIB-02 (schema), LIB-03 (uniqueness), LIB-04 (manifest numbers), LIB-06 (`file` refs)
- [ ] `tests/test_library_waveforms.py` — LIB-03 (header/rows), LIB-04 (cells), LIB-05
- [ ] `tests/test_library_loader.py` — LIB-01, LIB-07, LIB-08 end-to-end
- [ ] `tests/test_backend_library.py` — Protocol conformance + `MockBackend` retention/clear semantics
- [ ] `tests/test_setup_tab.py` — SETUP-01/02, D-04..D-16, D-23 (monkeypatched `getOpenFileName` returning a tuple)
- [ ] Update `tests/test_tabs.py` / `tests/test_shell_smoke.py` expectations for SetupTab taking `backend`

### TDD / MVP Slice Ordering (for planner)

1. **Wave 0:** dependencies + `make_library_zip` + failing tests (red).
2. **Wave 1 (domain, TDD):** `models` + `limits` → `archive` (open, entry safety, caps, manifest location) → `manifest` (strict loader + schema) → `waveforms` (CSV + values + limits) → `loader` (stage gating, collect-all, read-only arrays). No Qt.
3. **Wave 2 (backend vertical):** extend `BackendInterface`, `MockBackend` (holds `LoadedLibrary`), `StubBackend`; architecture tests green.
4. **Wave 3 (UI vertical):** SetupTab session + Open Library ZIP… + Load & Validate + INVALID/VALID panels; `MainWindow` injects backend.
5. **Wave 4:** Replace / Reload behaviors, human checkpoint with a real Windows-Explorer-made ZIP (root and folder-zipped variants) + full regression.

## Security Domain

### Applicable ASVS Categories

| ASVS Category | Applies | Standard Control |
|---------------|---------|-----------------|
| V2 Authentication | no | Local lab desktop; no accounts |
| V3 Session Management | no | Session ID is experiment metadata, not an auth session |
| V4 Access Control | no | Single-user workstation app |
| V5 Input Validation | yes | Untrusted ZIP: entry-name/flag validation, size/count caps, strict YAML schema, strict CSV parsing; collect actionable issues; reject |
| V6 Cryptography | no | Encrypted ZIP entries are rejected, not decrypted |
| V12 Files and Resources | yes | No extraction to disk; bounded in-memory reads; archive-name containment; file handle closed after read |

### Known Threat Patterns for this stack

| Pattern | STRIDE | Standard Mitigation |
|---------|--------|---------------------|
| Zip-slip (absolute, `..`, drive letter, backslash names) | Tampering | Reject every unsafe `ZipInfo` name before reading; never `extract`/`extractall` (they silently sanitize) — **in scope now** (LIB-06, D-22) |
| Zip bomb (huge uncompressed size / many entries) | Denial of Service | Declared `file_size` sum ≤ `MAX_TOTAL_UNCOMPRESSED_BYTES`, entries ≤ `MAX_ARCHIVE_ENTRIES`, manifest ≤ `MAX_MANIFEST_BYTES`, checked before any read; reads cannot exceed declared size (CRC error) — **in scope now** |
| Symlink entries | Tampering / Info disclosure | Reject `S_ISLNK(external_attr >> 16)` entries |
| Duplicate entry names (parser-differential) | Tampering | Reject any repeated name |
| Encrypted / unsupported-compression entries | Denial of Service (confusing failure) | Reject via `flag_bits & 1`; catch `NotImplementedError`/`RuntimeError` on read → inline issue |
| YAML deserialization RCE | Tampering / Elevation | `yaml.SafeLoader` subclass only; `!!python/*` tags raise `ConstructorError` (verified) |
| YAML duplicate keys (hidden override) | Tampering | `StrictSafeLoader` duplicate-key rejection |
| YAML alias expansion ("billion laughs") | Denial of Service | Low risk: 1 MiB manifest cap; PyYAML shares aliased objects rather than copying; schema only walks expected keys `[ASSUMED — not load-tested]` |
| Issue-list flooding | Denial of Service (UI) | Aggregate per `(file, profile, reason)` |
| Silent repair masking bad data | Repudiation / Tampering | LIB-08 — no normalization of names, headers, or values; invalid → no metadata retained |
| UI trusting unsanitized paths | Tampering | UI passes the path string to the backend; backend validates |

## Sources

### Primary (HIGH confidence)

- Codebase: `backend/interface.py`, `backend/mock_backend.py`, `tests/conftest.py`, `tests/test_architecture.py`, `pyproject.toml`, `tests/` listing
- `.planning/phases/02-setup-tab-library-loading-validation/02-CONTEXT.md` (revised 2026-09-28), `02-UI-SPEC.md` (revised), `.planning/PROJECT.md`, `.planning/REQUIREMENTS.md`, `.planning/ROADMAP.md`
- [Python `zipfile` docs](https://docs.python.org/3/library/zipfile.html) — `extract()` sanitization behavior, "never extract archives from untrusted sources without prior inspection", `zipfile.Path` does not sanitize, `NotImplementedError` for unsupported compression, `metadata_encoding`, decompression pitfalls
- [Qt for Python `QFileDialog`](https://doc.qt.io/qtforpython-6/PySide6/QtWidgets/QFileDialog.html) — `getOpenFileName` returns `(fileName, selectedFilter)`
- [PyYAML documentation](https://pyyaml.org/wiki/PyYAMLDocumentation) — `SafeLoader` / `safe_load`
- Local probes on Python 3.12.10 / Windows (this session): `extract` stripping, backslash→slash conversion on read, duplicate-name last-wins, lying `file_size` → `Bad CRC-32`, `BadZipFile` for garbage/empty/truncated, encrypted → `RuntimeError`, Deflate64 → `NotImplementedError`, symlink detection via `external_attr`, PyYAML `1e3`/bool/`.nan`/duplicate-key behavior, `StrictSafeLoader`, `float()` quirks, `utf-8-sig` BOM handling, `round()` half-to-even, CSV parse timing (0.17 s for 60 000 × 6)
- `pip index versions` (PyYAML 6.0.3, numpy 2.5.3), `pip show pyqtgraph` (`Requires: colorama, numpy`), slopcheck 0.6.1 `[OK]` for both

### Secondary (MEDIUM confidence)

- Phase 1 pytest-qt usage patterns already proven in-repo

### Tertiary (LOW confidence)

- Realistic lab library sizes used to size the zip-bomb caps (A3)
- Which ZIP tools lab members will use (A4) — to be confirmed at the human checkpoint with a real Explorer-made ZIP

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH — stdlib + PyYAML + numpy verified on PyPI, locally, and by slopcheck
- Architecture: HIGH — locked CONTEXT + existing Protocol/AST guard; in-memory design verified against zipfile behavior
- Pitfalls: HIGH for zipfile/YAML/CSV behaviors (empirically verified); MEDIUM for cap sizing and profile-ID pattern (recommended defaults)

**Research date:** 2026-09-25 (revised 2026-09-28)
**Valid until:** 2026-10-28 (stable stdlib/desktop stack; re-check if PyYAML/PySide6 majors bump)
