# Phase 2: Setup Tab — Library Loading & Validation - Research

**Researched:** 2026-09-25
**Domain:** PySide6 Setup-tab UX + YAML/CSV library load/validation behind BackendInterface
**Confidence:** HIGH

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions

#### Session configuration
- **D-01:** Phase 2 session fields are minimal: **Session ID** (required), **Researcher/operator name** (optional), **Notes** (optional). No participant demographics or other experiment-specific fields.
- **D-02:** If a participant identifier is needed later, add a generic **Participant/Subject ID** — not personal information. Out of scope for Phase 2.
- **D-03:** The perturbation library path is **not** session metadata; it is selected in a separate library section below the session fields.

#### Library pick & load UX
- **D-04:** Controls: **Browse Folder** button, **read-only** path field showing the selected directory, explicit **Load & Validate** button.
- **D-05:** Do **not** auto-load when a folder is selected. Flow: Browse → see path → Load & Validate → backend validates → success or errors.
- **D-06:** Do **not** implement "remember last path" in Phase 2 unless it is essentially free; treat as a later convenience feature.
- **D-07:** After a successful load, provide **Replace Library**. Provide **Reload / Validate Again** if useful for re-running validation on the same path.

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

### Deferred Ideas (OUT OF SCOPE)
- Remember last library path (convenience; add later unless essentially free in Phase 2)
- Generic Participant/Subject ID field in a later phase if needed (not PII/demographics)
- Zip library package format (loader must generalize later without rewriting the rest of the app — not Phase 2 UI)
- Perturbation selection / preview (Phase 3), prepared buffer (Phase 4), experiment state machine & ABORT wiring (Phase 5)
</user_constraints>

<phase_requirements>
## Phase Requirements

| ID | Description | Research Support |
|----|-------------|------------------|
| SETUP-01 | Setup tab lets the researcher configure an experiment/session | Session fields D-01; UI-local session state; QLineEdit/QTextEdit layout recommendations |
| SETUP-02 | Setup tab shows current backend connection status | Satisfied by Phase 1 status strip visibility (D-15); no duplicate chips on Setup |
| LIB-01 | Load library package (directory with `manifest.yaml` + per-variable CSVs) | `load_library(path)` on BackendInterface; MockBackend + library service; QFileDialog folder pick |
| LIB-02 | Structural validation — well-formed manifest, required fields, referenced CSVs exist | Collect-all `ValidationIssue` list; reject don't repair |
| LIB-03 | Consistency — row count vs rate×duration, profile columns, equal lengths, unique names, no duplicate columns | Dedicated consistency pass after structural; multi-issue reporting |
| LIB-04 | Values — non-finite reject, rate/duration > 0, time numeric/finite/strictly increasing, spacing vs sample rate | numpy/`math.isfinite` + spacing tolerance (flagged assumption) |
| LIB-05 | Declared safety limits only — separate check; never infer from unit | Optional `min_value`/`max_value` per variable; skip when absent |
| LIB-06 | Reject files resolving outside library directory | `Path.resolve()` + `is_relative_to()` containment |
| LIB-07 | Dynamic discovery of variables/profiles from manifest — never hardcode counts/letters | Metadata-driven summary/table; no A–F literals in UI |
| LIB-08 | Reject outright; never silently repair | No autofix paths; INVALID panel shows full list |
</phase_requirements>

## Summary

Phase 2 fills the real Setup tab with session fields and an explicit Browse → Load & Validate flow that calls an extended `BackendInterface`. All filesystem YAML/CSV I/O and validation live behind the Protocol (MockBackend + a Qt-free library service). The UI shows Library Status (NOT LOADED | VALIDATING | VALID | INVALID), an inline full violation list on failure, and a compact summary plus `QTableWidget` of discovered variables on success. SETUP-02 is already met by the persistent Phase 1 status strip — Setup must not duplicate connection chips.

Validation is multi-issue, reject-don't-repair, and covers structural, consistency, value, declared-limits, and path-containment rules from PROJECT.md. Architecture guard (`tests/test_architecture.py`) remains permanent: widgets import only `BackendInterface`; `main.py` alone imports `MockBackend`.

**Primary recommendation:** TDD the pure library domain (models → validator → loader) first with fixture libraries for every LIB rule, then extend `BackendInterface`/`MockBackend`/`StubBackend`, then replace `SetupTab` placeholder with constructor-injected UI wired to `load_library` — minimal `_build_tabs` injection only; no `TAB_SPECS` label/order changes.

## Architectural Responsibility Map

| Capability | Primary Tier | Secondary Tier | Rationale |
|------------|-------------|----------------|-----------|
| Session ID / name / notes capture | Desktop UI (SetupTab) | — | UI-local until later phases need session in backend; not library metadata (D-03) |
| Folder browse + path display | Desktop UI (SetupTab) | OS native dialog | QFileDialog only; path is UI selection state until Load |
| Library load orchestration | API / Backend (`BackendInterface`) | Library service | UI calls Protocol; never opens files itself |
| YAML/CSV filesystem I/O | Library service (behind MockBackend) | — | Qt-free; keeps backend package pure |
| Structural / consistency / value / limit validation | Library service | — | Pure functions; unit-testable without Qt |
| Path containment (LIB-06) | Library service | — | Resolve + `is_relative_to` before read |
| Library Status UI state | Desktop UI (SetupTab) | Backend result | NOT LOADED/VALIDATING/VALID/INVALID driven by load outcomes (D-16) |
| Connection / hardware status | Desktop UI (StatusBanner) | Backend getters | SETUP-02 via existing strip (D-15) |
| Discovered variable/profile metadata | Backend → UI | Phase 3 consumer | Structured metadata from successful load is Phase 3 contract |

## Project Constraints (from .cursor/rules/)

No `.cursor/rules/` directory present. Binding constraints come from `CLAUDE.md` / `AGENTS.md` / CONTEXT.md:

- UI must never be the real-time control loop; no CSV/filesystem I/O inside future ros2_control update loops (load/validate now, prepare later).
- Reject invalid libraries; never silently repair.
- Variable/profile counts and names discovered from metadata — never hardcoded.
- UI imports `BackendInterface` only; composition root (`main.py`) sole `MockBackend` importer.
- Permanent AST architecture guard must stay green.
- No physical hardware; mock data only.
- Do not expand phase beyond approved scope (no selection/preview/state machine).

## Standard Stack

### Core

| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| Python | ≥3.10 (env: 3.12.10) | Runtime | Locked by project; pathlib `is_relative_to` available |
| PySide6 | ≥6.7 (installed 6.11.2) | Setup UI, QFileDialog, QTableWidget | Locked stack; official Qt for Python |
| PyYAML | 6.0.3 | Parse `manifest.yaml` | De-facto Python YAML; use `yaml.safe_load` only |
| pytest | ≥8 (installed 9.1.1) | Unit/integration tests | Existing harness |
| pytest-qt | ≥4.4 (installed 4.5.0) | Headless widget tests | Existing `qt_api=pyside6` |

### Supporting

| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| numpy | 2.x (transitive via pyqtgraph 0.14.0; installed 2.5.3) | Finite checks, arrays for cached waveforms | Prefer declaring as direct dep if Phase 2 stores waveform columns |
| stdlib `csv` | — | Alternate CSV parse | Acceptable if avoiding direct numpy; less ideal for Phase 3 handoff |
| stdlib `pathlib` | — | Path resolve + containment | Required for LIB-06 |
| stdlib `dataclasses` | — | `ValidationIssue`, metadata DTOs | Match StubBackend pattern |

### Alternatives Considered

| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| PyYAML | ruamel.yaml | Stronger round-trip; unnecessary for read-only load; extra dep |
| numpy arrays | lists + `math.isfinite` | Fewer deps; worse Phase 3 preview/buffer handoff |
| QFileDialog static | Instantiated `QFileDialog` + signals | Better for non-blocking UX; overkill for Phase 2 sync Load |
| QTableWidget | QTreeWidget / QListWidget | Tree rejected by D-12; list cannot show multi-column metadata |

**Installation:**

```bash
pip install -e ".[dev]"
# After pyproject.toml update:
#   dependencies += "PyYAML>=6.0.2"
#   optionally "numpy>=1.26" as direct dep if waveforms cached as ndarray
```

**Version verification (2026-09-25):**
- PyYAML 6.0.3 — `pip index versions PyYAML` + PyPI JSON (`https://pypi.org/pypi/PyYAML/json`); homepage https://pyyaml.org/; source https://github.com/yaml/pyyaml `[VERIFIED: PyPI + official docs]`
- PySide6 6.11.2 installed; constraint `>=6.7` in pyproject.toml `[VERIFIED: local pip show]`
- numpy 2.5.3 present as pyqtgraph dependency `[VERIFIED: local pip show]`

## Package Legitimacy Audit

| Package | Registry | Age | Downloads | Source Repo | slopcheck | Disposition |
|---------|----------|-----|-----------|-------------|-----------|-------------|
| PyYAML | PyPI | long-lived (v3→6 lineage) | high (ecosystem standard) | https://github.com/yaml/pyyaml | [OK] | Approved — add to `pyproject.toml` |
| PySide6 | PyPI | established | high | Qt Company | N/A (already project dep) | Already approved Phase 1 |
| numpy | PyPI | established | high | numpy/numpy | N/A (transitive today) | Approve as direct dep only if Phase 2 caches arrays |
| pytest / pytest-qt | PyPI | established | high | pytest-dev | N/A (already project dep) | Already approved |

**Packages removed due to slopcheck [SLOP] verdict:** none
**Packages flagged as suspicious [SUS]:** none

*slopcheck 0.6.1 ran successfully: `slopcheck install PyYAML` → `[OK]`. Official docs require `yaml.safe_load` for untrusted manifests `[CITED: pyyaml.org/wiki/PyYAMLDocumentation]`.*

## Architecture Patterns

### System Architecture Diagram

```
Researcher (Setup tab)
    │
    ├─ Session fields (UI-local: session_id, name, notes)
    │
    ├─ Browse Folder ──► QFileDialog.getExistingDirectory()
    │                      └─► read-only path QLineEdit (no load yet)
    │
    └─ Load & Validate ──► BackendInterface.load_library(path)
                              │
                              ▼
                         MockBackend
                              │
                              ▼
                    Library service (Qt-free)
                    ├─ resolve + contain paths (LIB-06)
                    ├─ yaml.safe_load(manifest.yaml)
                    ├─ structural checks (LIB-02)
                    ├─ open CSVs + consistency (LIB-03)
                    ├─ value / time / spacing (LIB-04)
                    ├─ declared limits only (LIB-05)
                    └─ collect ALL ValidationIssue (LIB-08)
                              │
              ┌───────────────┴───────────────┐
              ▼                               ▼
     LibraryLoadResult.ok=False      LibraryLoadResult.ok=True
     issues: full list               metadata + cached waveforms
              │                               │
              ▼                               ▼
     Library Status=INVALID          Library Status=VALID
     inline violation panel          summary + QTableWidget
```

Status strip (Phase 1) stays sibling of tabs — SETUP-02 satisfied without Setup-local connection UI.

### Recommended Project Structure

```
src/perturbation_ui/
├── main.py                          # composition root (unchanged role)
├── main_window.py                   # minimal: inject backend into SetupTab
├── backend/
│   ├── interface.py                 # + load_library / clear_library + DTOs or imports
│   ├── mock_backend.py              # delegates to library service
│   └── library/                     # NEW — Qt-free
│       ├── __init__.py
│       ├── models.py                # ValidationIssue, LibraryMetadata, VariableInfo, LibraryLoadResult
│       ├── loader.py                # directory package load (zip-ready seam later)
│       └── validate.py              # structural/consistency/values/limits/paths
├── widgets/
│   ├── status_banner.py             # unchanged SoT for connection
│   └── tabs/
│       └── setup_tab.py             # real Setup UI
tests/
├── conftest.py                      # extend StubBackend; library fixtures
├── fixtures/
│   └── libraries/                   # valid/ + invalid_* dirs
├── test_architecture.py             # keep; must stay green
├── test_library_validate.py         # LIB-02..08 unit tests
├── test_library_loader.py           # LIB-01 / path / discovery
├── test_backend_library.py          # Protocol + MockBackend
└── test_setup_tab.py                # UI flow with qtbot + monkeypatched dialog
```

### Pattern 1: Constructor-injected BackendInterface (Phase 1 pattern)

**What:** Widgets take `BackendInterface` in `__init__`; never import `mock_backend`.
**When to use:** SetupTab (preferred per CONTEXT discretion), matching StatusBanner.
**Example:**

```python
# Source: existing src/perturbation_ui/widgets/status_banner.py
class StatusBanner(QWidget):
    def __init__(self, backend: BackendInterface, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.backend = backend
```

### Pattern 2: Result object with full issue list (never raise-first-only)

**What:** `load_library` returns a result DTO with `ok`, `issues: tuple[ValidationIssue, ...]`, and optional `metadata`.
**When to use:** All validation paths — accumulate issues across files/profiles.
**Example:**

```python
# Recommended shape (Claude's discretion — Protocol extension)
from dataclasses import dataclass
from pathlib import Path

@dataclass(frozen=True)
class ValidationIssue:
    message: str
    file: str | None = None
    variable: str | None = None
    profile: str | None = None
    sample_index: int | None = None

    def format_line(self) -> str:
        # e.g. "force_y.csv / profile D: NaN found at sample 428"
        ...

@dataclass(frozen=True)
class LibraryLoadResult:
    ok: bool
    issues: tuple[ValidationIssue, ...]
    metadata: "LibraryMetadata | None"

class BackendInterface(Protocol):
    def load_library(self, path: str | Path) -> LibraryLoadResult: ...
    def get_library_metadata(self) -> "LibraryMetadata | None": ...
    def clear_library(self) -> None: ...  # Replace Library
```

Do **not** use exceptions as the primary multi-error channel (exceptions OK only for unexpected I/O that maps to D-11 modal).

### Pattern 3: Folder pick without auto-load

**What:** Static `QFileDialog.getExistingDirectory`; empty string on cancel; write path to read-only field only.
**When to use:** Browse Folder (D-04, D-05).
**Example:**

```python
# Source: https://doc.qt.io/qtforpython-6/PySide6/QtWidgets/QFileDialog.html
from PySide6.QtWidgets import QFileDialog

directory = QFileDialog.getExistingDirectory(
    self,
    "Select perturbation library folder",
    "",  # start dir; D-06: do not persist last path
    QFileDialog.Option.ShowDirsOnly,
)
if directory:
    self.path_edit.setText(directory)
# Load & Validate remains a separate explicit action
```

### Pattern 4: Path containment before open

**What:** Resolve library root and each referenced file; reject if not under root.
**When to use:** Every manifest `file:` entry (LIB-06).
**Example:**

```python
# Source: https://docs.python.org/3/library/pathlib.html
root = Path(library_dir).resolve()
candidate = (root / relative_file).resolve()
if not candidate.is_relative_to(root):
    issues.append(ValidationIssue(
        message="referenced file resolves outside library directory",
        file=relative_file,
    ))
```

Never use `str.startswith` for containment `[CITED: docs.python.org/3/library/pathlib.html; Snyk safe-path guidance]`.

### Pattern 5: Zip-ready loader seam (no zip in Phase 2)

**What:** Internal API accepts an abstract “library root” (directory Path today). Zip becomes another root provider later without changing UI or validator signatures.
**When to use:** `loader.py` entrypoint design only — do not implement zip now (deferred).

### Anti-Patterns to Avoid

- **Hardcoded A–F or variable names in UI/tests as production assumptions:** Violates LIB-07 / D-14. Fixture libraries may use A–F, but UI must render discovered sets only.
- **Auto-load on directory select:** Violates D-05.
- **First-error-wins validation:** Violates D-09 / LIB multi-issue expectations.
- **Silent repair** (rename columns, fill NaN, clip limits): Violates LIB-08 / D-10.
- **Inferring min/max from unit:** Violates LIB-05 / PROJECT.md.
- **Importing MockBackend from widgets or opening files in SetupTab:** Breaks architecture guard / UISH-03.
- **Duplicating connection status on Setup:** Violates D-15.
- **Changing TAB_SPECS labels/order or moving StatusBanner:** Out of scope; only inject backend into SetupTab construction.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| YAML parse | Custom line parser | `yaml.safe_load` | Tags, nesting, errors; unsafe `load` is a security footgun |
| Folder picker | Custom filesystem browser | `QFileDialog.getExistingDirectory` | Native UX; tested Qt API |
| Multi-column variable list | Nested QWidget grid by hand | `QTableWidget` | Matches D-12; less layout bugs |
| Path traversal checks | `startswith` on joined strings | `resolve` + `is_relative_to` | Classic bypass with `..` / symlinks |
| Finite float checks | String search for `"nan"` | `math.isfinite` / `numpy.isfinite` | Misses Inf, case variants, float payloads |
| Collecting validation errors | Ad-hoc string list only | Structured `ValidationIssue` | Phase 3+ and actionable D-09 formatting |

**Key insight:** Validation complexity is combinatorial (file × profile × sample). Structured issues + collect-all beats both “raise first” and free-form strings.

## Common Pitfalls

### Pitfall 1: Validating on the UI thread with huge CSVs
**What goes wrong:** UI freezes during Load & Validate.
**Why it happens:** Sync filesystem + parse in slot handler.
**How to avoid:** Phase 2 MVP keeps sync loads (mock libs are small); keep VALIDATING state set before/after call. Defer QThread to later if needed — do not invent async framework now.
**Warning signs:** Multi-second click lag in human verification.

### Pitfall 2: Case / profile ID mismatch “fixed” by lowercasing
**What goes wrong:** Silent repair of column names.
**Why it happens:** CSV example uses `a,b,c…` while UI shows A–F.
**How to avoid:** Match profile IDs **exactly** as declared in manifest; display discovered IDs verbatim (D-14). Document fixture convention (recommend lowercase columns matching manifest list).
**Warning signs:** Tests that pass only after `.lower()` in loader.

### Pitfall 3: Row-count formula floating-point drift
**What goes wrong:** Valid libs rejected when `sample_rate_hz * duration_s` is non-integral in float math.
**Why it happens:** Naive `int(fs * duration)` truncation.
**How to avoid:** Define expected samples as `round(sample_rate_hz * duration_s)` and require exact integer equality with CSV data rows (excluding header). Document in validator docstring. `[ASSUMED — confirm in plan if lab data uses exact integers only]`
**Warning signs:** Off-by-one failures on `1000 * 0.001`-style fixtures.

### Pitfall 4: Sample-rate spacing tolerance too tight/loose
**What goes wrong:** False INVALID or accepting bad time axes.
**Why it happens:** No locked epsilon in PROJECT.md.
**How to avoid:** Use absolute tolerance `abs_tol = 0.5 / sample_rate_hz` (half-sample) **or** `math.isclose(dt, 1/fs, rel_tol=0, abs_tol=1e-9)` — pick one constant, test both valid monotonic series and deliberately skewed series. `[ASSUMED]`
**Warning signs:** Flaky LIB-04 tests across OS float differences.

### Pitfall 5: Breaking TAB_SPECS / SetupTab zero-arg construction
**What goes wrong:** `test_tabs.py` / shell smoke fail when SetupTab requires `backend`.
**Why it happens:** `_build_tabs` currently calls `tab_class()` with no args.
**How to avoid:** Update `_build_tabs` to inject backend for SetupTab only (or a small factory); update tests that construct SetupTab / MainWindow accordingly. Do not change tab labels or count.
**Warning signs:** `TypeError: __init__() missing 1 required positional argument: 'backend'`.

### Pitfall 6: Putting library DTOs only in widgets
**What goes wrong:** Backend cannot return typed metadata without importing Qt or duplicating models.
**Why it happens:** UI-first modeling.
**How to avoid:** Define `ValidationIssue` / `LibraryMetadata` in `backend/library/models.py` (Qt-free); UI formats for display only.
**Warning signs:** Architecture test failure on PySide6 import under `backend/`.

### Pitfall 7: Modal dialogs for normal INVALID libraries
**What goes wrong:** Blocks researcher scanning multiple issues.
**Why it happens:** Habit of `QMessageBox.warning` on any failure.
**How to avoid:** Inline panel only (D-08); reserve `QMessageBox` for unexpected exceptions (D-11).
**Warning signs:** Tests asserting message boxes for NaN fixtures.

## Code Examples

### Safe YAML load

```python
# Source: https://pyyaml.org/wiki/PyYAMLDocumentation
import yaml
from pathlib import Path

def load_manifest(path: Path) -> object:
    with path.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)  # NEVER yaml.load without SafeLoader
```

### Accumulate issues (reject, don't repair)

```python
issues: list[ValidationIssue] = []
# ... append every violation found ...
if issues:
    return LibraryLoadResult(ok=False, issues=tuple(issues), metadata=None)
# only construct metadata / retain waveforms when issues is empty
```

### pytest library fixtures (tmpdir)

```python
# Recommended fixture layout for Wave 0
@pytest.fixture
def valid_library_dir(tmp_path: Path) -> Path:
    root = tmp_path / "lib"
    root.mkdir()
    (root / "manifest.yaml").write_text(
        "library_version: '1.0'\n"
        "sample_rate_hz: 1000\n"
        "duration_s: 0.002\n"
        "profiles: [a, b]\n"
        "variables:\n"
        "  - name: force_x\n"
        "    file: force_x.csv\n"
        "    unit: N\n",
        encoding="utf-8",
    )
    (root / "force_x.csv").write_text(
        "time,a,b\n0.000,0.0,1.0\n0.001,0.1,1.1\n",
        encoding="utf-8",
    )
    return root
```

### Monkeypatch folder dialog in UI tests

```python
def test_browse_sets_path_without_loading(qtbot, monkeypatch, stub_backend, tmp_path):
    monkeypatch.setattr(
        QFileDialog,
        "getExistingDirectory",
        lambda *args, **kwargs: str(tmp_path),
    )
    tab = SetupTab(stub_backend)
    qtbot.addWidget(tab)
    qtbot.mouseClick(tab.browse_button, Qt.MouseButton.LeftButton)
    assert tab.path_edit.text() == str(tmp_path)
    assert tab.library_status_text() == "NOT LOADED"  # D-05
```

### MainWindow injection (minimal shell wiring)

```python
def _build_tabs(self) -> None:
    for tab_class, label in TAB_SPECS:
        if tab_class is SetupTab:
            widget = SetupTab(self.backend)
        else:
            widget = tab_class()
        self.tabs.addTab(widget, label)
```

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| LabVIEW library workflows | Directory package + strict Python validator | Project init 2026-09 | Explicit reject-don't-repair |
| `yaml.load` default | `yaml.safe_load` / SafeLoader | PyYAML 5.1+ guidance | Prevents arbitrary object construction |
| Lexical path `startswith` | `Path.resolve` + `is_relative_to` | pathlib modern API | Correct containment |

**Deprecated/outdated:**
- `yaml.load(stream)` without Loader — unsafe; do not use `[CITED: PyYAML docs]`
- Inferring safety limits from units — explicitly rejected by PROJECT.md

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | Expected CSV row count = `round(sample_rate_hz * duration_s)` (header excluded) | Pitfalls / LIB-03 | Off-by-one rejects valid lab libraries |
| A2 | Time-spacing absolute tolerance defaults to half-sample (`0.5/fs`) or `1e-9` — needs one locked constant | Pitfalls / LIB-04 | Flaky or overly strict LIB-04 |
| A3 | Manifest schema uses top-level `profiles` list + `variables: [{name,file,unit, min_value?, max_value?}]` | Architecture / LIB-02 | Loader mismatches real lab manifests |
| A4 | Profile/column IDs are case-sensitive exact matches to manifest | Pitfalls | False INVALID on case-only drift |
| A5 | Session ID required for “session configured” UX but Load & Validate may run without it | SETUP-01 | Planner ambiguity on button enable rules |
| A6 | Caching full waveform columns in MockBackend after VALID is desired Phase 3 contract | Architecture | Re-read files in Phase 3 if not cached |
| A7 | Sync (blocking) load on UI thread is acceptable for Phase 2 mock libraries | Pitfalls | Need thread work earlier than expected |

## Open Questions (RESOLVED)

1. **Exact manifest YAML schema field names** — **RESOLVED**
   - What we know: PROJECT.md lists `library_version`, `sample_rate_hz`, `duration_s`, per-variable `file`/`unit`, list of `profiles`; optional declared limits.
   - **Locked (02-01 / 02-02 `<plan_constants>`):** Top-level required keys `library_version`, `sample_rate_hz`, `duration_s`, `profiles` (list of str), `variables` (list of maps). Each variable map requires `name`, `file`, `unit`; optional `min_value` / `max_value`. Profiles are top-level only (not per-variable). Extra unknown keys are ignored (not repaired). Profile/column IDs match exactly (case-sensitive); fixture convention lowercase `a,b,...`.
   - Also locks A1: `expected_samples = round(sample_rate_hz * duration_s)` (header excluded).

2. **Session ID vs Load enablement** — **RESOLVED** (A5)
   - What we know: Session ID is required UX (D-01); library path is separate (D-03).
   - **Locked (02-01 `<plan_constants>` / 02-UI-SPEC):** Empty Session ID does **not** disable Load & Validate. Show muted hint that Session ID is required before running an experiment (later). Load enablement depends only on non-empty path and not VALIDATING.

3. **Sample-rate spacing epsilon** — **RESOLVED** (A2)
   - What we know: PROJECT requires consistency within a small floating-point tolerance.
   - **Locked (02-01 / 02-02 `<plan_constants>`):** `TIME_SPACING_ABS_TOL = 0.5 / sample_rate_hz` (half-sample absolute tolerance). Consecutive time deltas must satisfy `abs(dt - 1/fs) <= 0.5/fs`. Encode as a named constant in `validate.py` + tests.

## Environment Availability

| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| Python | Runtime | ✓ | 3.12.10 | — |
| PySide6 | Setup UI / dialogs | ✓ | 6.11.2 | — |
| pytest + pytest-qt | Tests | ✓ | 9.1.1 / 4.5.0 | — |
| PyYAML | Manifest parse | ✓ (installed during research) | 6.0.3 | Must add to `pyproject.toml` before CI/peers install |
| numpy | Waveform finite checks / cache | ✓ (transitive) | 2.5.3 | stdlib float checks if not declared direct |
| ctx7 CLI | Doc lookup | ✗ | — | Official Qt/PyYAML URLs used instead |
| Knowledge graph | Cross-doc intel | ✗ | — | `graphify.enabled: false`; skipped |

**Missing dependencies with no fallback:**
- None for implementation if PyYAML is added to project dependencies before execute.

**Missing dependencies with fallback:**
- ctx7 / graphify — researched via official docs + PyPI + codebase.

## Validation Architecture

> Nyquist validation enabled (`workflow.nyquist_validation: true`). `workflow.tdd_mode: true` — prefer TDD for library validation domain; UI glue may follow after domain is green.

### Test Framework

| Property | Value |
|----------|-------|
| Framework | pytest 9.x + pytest-qt 4.x (`qt_api = pyside6`) |
| Config file | `pyproject.toml` → `[tool.pytest.ini_options]` |
| Quick run command | `python -m pytest tests/test_library_validate.py tests/test_architecture.py -q` |
| Full suite command | `python -m pytest -q` |

### Phase Requirements → Test Map

| Req ID | Behavior | Test Type | Automated Command | File Exists? |
|--------|----------|-----------|-------------------|-------------|
| SETUP-01 | Session ID / name / notes fields present; Session ID required UX | ui | `python -m pytest tests/test_setup_tab.py -k session -q` | ❌ Wave 0 |
| SETUP-02 | Status strip visible with Setup active; no duplicate connection chips on Setup | ui / regression | `python -m pytest tests/test_banner_persistence.py tests/test_setup_tab.py -k connection -q` | ✅ persistence / ❌ setup assert |
| LIB-01 | Valid directory package loads via backend | unit / integration | `python -m pytest tests/test_library_loader.py tests/test_backend_library.py -q` | ❌ Wave 0 |
| LIB-02 | Malformed/missing manifest fields / missing CSV → issues | unit | `python -m pytest tests/test_library_validate.py -k structural -q` | ❌ Wave 0 |
| LIB-03 | Row count / missing columns / duplicates / non-unique names | unit | `python -m pytest tests/test_library_validate.py -k consistency -q` | ❌ Wave 0 |
| LIB-04 | NaN/Inf, non-positive rate/duration, time monotonicity/spacing | unit | `python -m pytest tests/test_library_validate.py -k values -q` | ❌ Wave 0 |
| LIB-05 | Declared min/max enforced; absent limits skip range check | unit | `python -m pytest tests/test_library_validate.py -k limits -q` | ❌ Wave 0 |
| LIB-06 | Outside-directory / `..` path rejected | unit | `python -m pytest tests/test_library_validate.py -k containment -q` | ❌ Wave 0 |
| LIB-07 | Metadata/UI reflect discovered variables/profiles only | unit / ui | `python -m pytest tests/test_library_loader.py tests/test_setup_tab.py -k discover -q` | ❌ Wave 0 |
| LIB-08 | No mutation of on-disk files; invalid → no metadata retained | unit | `python -m pytest tests/test_library_validate.py -k no_repair -q` | ❌ Wave 0 |
| UISH-03 | UI never imports MockBackend/ROS2; backend Qt-free | architecture | `python -m pytest tests/test_architecture.py -q` | ✅ |

### Sampling Rate

- **Per task commit:** `python -m pytest tests/test_architecture.py tests/test_library_validate.py -q` (or the task’s focused file)
- **Per wave merge:** `python -m pytest -q`
- **Phase gate:** Full suite green before `/gsd-verify-work`

### Wave 0 Gaps

- [ ] `tests/fixtures/libraries/valid/` — golden valid package (LIB-01/07)
- [ ] `tests/fixtures/libraries/invalid_missing_csv/` — LIB-02
- [ ] `tests/fixtures/libraries/invalid_row_count/` — LIB-03
- [ ] `tests/fixtures/libraries/invalid_nan/` — LIB-04
- [ ] `tests/fixtures/libraries/invalid_limits/` — LIB-05
- [ ] `tests/fixtures/libraries/invalid_path_escape/` — LIB-06
- [ ] `tests/conftest.py` — extend `StubBackend` with `load_library` / `clear_library` stubs; helpers to copy fixture trees into `tmp_path`
- [ ] `tests/test_library_validate.py` — covers LIB-02..08
- [ ] `tests/test_library_loader.py` — covers LIB-01/07
- [ ] `tests/test_backend_library.py` — Protocol / MockBackend
- [ ] `tests/test_setup_tab.py` — SETUP-01, D-04..D-16 UI behaviors
- [ ] Add `PyYAML>=6.0.2` to `pyproject.toml` dependencies

### TDD / MVP Slice Ordering (for planner)

1. **Wave 0:** Fixtures + failing tests + PyYAML dependency (red).
2. **Wave 1 (domain TDD):** `models` → `validate` → `loader` until LIB-01..08 unit green (no Qt).
3. **Wave 2 (backend vertical):** Extend `BackendInterface` + `MockBackend` + `StubBackend`; architecture tests still green.
4. **Wave 3 (UI vertical):** SetupTab session + browse + load + INVALID/VALID panels; MainWindow injects backend; monkeypatched dialog tests.
5. **Wave 4:** Replace/Reload behaviors + regression across full suite.

Prefer vertical “valid library appears in Setup table via backend” as the first end-to-end green slice after Wave 1 core validator exists — not “all UI chrome before any validation.”

## Security Domain

### Applicable ASVS Categories

| ASVS Category | Applies | Standard Control |
|---------------|---------|-----------------|
| V2 Authentication | no | Local lab desktop; no accounts (PROJECT out of scope) |
| V3 Session Management | no | Session ID is experiment metadata, not auth session |
| V4 Access Control | no | Single-user workstation app |
| V5 Input Validation | yes | Schema validation of manifest/CSV; collect actionable issues; reject |
| V6 Cryptography | no | No secrets/crypto in Phase 2 |

### Known Threat Patterns for this stack

| Pattern | STRIDE | Standard Mitigation |
|---------|--------|---------------------|
| YAML deserialization RCE | Tampering / Elevation | `yaml.safe_load` only; pin PyYAML ≥6 |
| Path traversal via manifest `file:` | Tampering / Info disclosure | `resolve` + `is_relative_to(library_root)` before open (LIB-06) |
| Zip-slip (future) | Tampering | Out of scope now; loader seam must apply same containment later |
| UI trusting unsanitized paths | Tampering | UI passes path string to backend; backend validates |
| Silent repair masking bad data | Repudiation / Tampering | LIB-08 — never rewrite files or coerce values |

## Sources

### Primary (HIGH confidence)

- Codebase: `interface.py`, `mock_backend.py`, `setup_tab.py`, `main_window.py`, `status_banner.py`, `tests/test_architecture.py`, `tests/conftest.py`
- `.planning/phases/02-setup-tab-library-loading-validation/02-CONTEXT.md` — locked UX/architecture decisions
- `.planning/PROJECT.md` — library format + validation rules
- `.planning/REQUIREMENTS.md` — SETUP-01/02, LIB-01..08
- `.planning/phases/01-desktop-shell-persistent-status-bar/SKELETON.md` — Phase 2 extends BackendInterface; no shell redesign
- [Qt for Python QFileDialog](https://doc.qt.io/qtforpython-6/PySide6/QtWidgets/QFileDialog.html) — `getExistingDirectory`
- [PyYAML Documentation](https://pyyaml.org/wiki/PyYAMLDocumentation) — `safe_load`
- [Python pathlib](https://docs.python.org/3/library/pathlib.html) — `resolve`, `relative_to` / `is_relative_to`
- PyPI PyYAML 6.0.3 metadata + slopcheck `[OK]`

### Secondary (MEDIUM confidence)

- PyYAML load deprecation / SafeLoader guidance (yaml/pyyaml wiki)
- Snyk safe path handling article (startswith anti-pattern) — cross-checked with pathlib docs
- Phase 1 inline research / pytest-qt usage already proven in-repo (35 tests pattern)

### Tertiary (LOW confidence)

- Exact numeric spacing epsilon and `round(fs*duration)` row-count rule — marked `[ASSUMED]` pending plan lock
- Whether Session ID should hard-disable Load — recommendation only

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH — packages verified on PyPI/local; PyYAML official docs + slopcheck OK
- Architecture: HIGH — locked CONTEXT + existing Protocol/AST guard + SKELETON contract
- Pitfalls: MEDIUM — validation edge cases (epsilon, row-count) need plan-time constants

**Research date:** 2026-09-25
**Valid until:** 2026-10-25 (stable desktop stack; re-check if PyYAML/PySide6 majors bump)
