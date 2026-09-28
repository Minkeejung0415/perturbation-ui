---
phase: 02-setup-tab-library-loading-validation
plan: 01
subsystem: backend-library
tags: [zipfile, pyyaml, numpy, csv, validation, tdd]

# Dependency graph
requires:
  - phase: 01-desktop-shell-persistent-status-bar
    provides: Qt-free backend package, AST architecture guard, pytest/pytest-qt harness
provides:
  - Qt-free backend/library package (models, limits, archive, manifest, waveforms, loader)
  - Frozen inter-module contracts for Wave 2 (DTOs, ArchiveListing, ManifestSpec/VariableSpec, function signatures, limits constants)
  - load_library_zip walking slice: valid ZIP -> LibraryMetadata + read-only float64 arrays; unreadable input -> inline issues
  - make_library_zip / valid_library_files fixtures (ZIPs built in tmp_path)
affects: [02-02 backend/UI, 02-03 archive safety, 02-04 manifest schema, 02-05 CSV validation, phase-03 selection/preview]

# Tech tracking
tech-stack:
  added: [PyYAML>=6.0.2 (declared), numpy>=1.26 (declared)]
  patterns:
    - "Stage-gated loader (A fatal, B fatal only without spec, C collect-all)"
    - "Result DTO with full ValidationIssue tuple; never raise for validation failures"
    - "limits.X read at call time for monkeypatchable caps"
    - "Delimited placeholder sections marking where 02-03/02-04/02-05 add rules"

key-files:
  created:
    - src/perturbation_ui/backend/library/__init__.py
    - src/perturbation_ui/backend/library/models.py
    - src/perturbation_ui/backend/library/limits.py
    - src/perturbation_ui/backend/library/archive.py
    - src/perturbation_ui/backend/library/manifest.py
    - src/perturbation_ui/backend/library/waveforms.py
    - src/perturbation_ui/backend/library/loader.py
    - tests/test_library_archive.py
    - tests/test_library_loader.py
  modified:
    - pyproject.toml
    - tests/conftest.py

key-decisions:
  - "Walking-slice parsers guard every malformed input (non-finite fs/duration, non-str variable fields, short CSV rows, csv.Error, bad UTF-8) as inline issues so no library input can raise; precise messages remain for 02-04/02-05"
  - "LoadedLibrary.waveforms is a MappingProxyType over read-only float64 arrays"
  - "is_ignored_metadata never classifies '.'/'..' segments as dotfiles, so traversal names are not mistaken for OS metadata"

patterns-established:
  - "Library modules are pure functions over bytes; only archive.py opens the ZIP, always in a with-block closed before parsing"
  - "Issue file context: archive source name for Stage A, listing.manifest_name for Stage B, manifest `file` value for Stage C"

requirements-completed: [LIB-01, LIB-02, LIB-07]

# Metrics
duration: 3min
completed: 2026-09-28
---

# Phase 2 Plan 01: Library Service Walking Slice Summary

**Qt-free `load_library_zip` that opens a library ZIP in memory (root or single-folder manifest), parses the manifest with a duplicate-key-rejecting SafeLoader, and returns discovered variables/profiles plus read-only float64 waveforms — or inline issues for missing/non-ZIP/manifest-less/malformed-YAML input.**

## Performance

- **Duration:** ~3 min (wall clock per session timestamps)
- **Started:** 2026-09-28T11:39:00-07:00
- **Completed:** 2026-09-28T11:42:06-07:00
- **Tasks:** 3
- **Files modified:** 11

## Accomplishments

- Froze the Wave 2 contracts exactly as specified in the plan `<interfaces>`: `ValidationIssue`/`VariableInfo`/`LibraryMetadata`/`LibraryLoadResult`/`LoadedLibrary`, `ArchiveListing`, `ManifestSpec`/`VariableSpec`, `inspect_archive`, `read_members`, `entry_name_problem`, `is_ignored_metadata`, `parse_manifest`, `parse_variable_csv`, `load_library_zip`, and the `limits.py` constants.
- Stage A: entry-name containment check (NUL, backslash, absolute, drive letter, `..`, empty/`.` segments), OS-metadata filter, manifest location at root or in one top-level folder, bounded in-memory member reads with the handle closed before parsing. No extraction, no temp files.
- Stage B/C: `StrictSafeLoader` (duplicate keys and `!!python/*` tags rejected), manifest-driven variables/profiles (including `A, C, D` and per-variable overrides), N = round(fs × duration_s), CSV columns matched by header name and converted to read-only float64 arrays.
- `LibraryLoadResult` carries only `ok`/`issues`/`metadata`; arrays stay in the backend-private `LoadedLibrary`.

## Task Commits

1. **Task 1: RED — dependencies, ZIP factory fixture, failing walking-slice tests** - `2eab524` (test)
2. **Task 2: GREEN — models, limits, archive Stage A** - `edfc5a5` (feat), follow-up `8c17439` (refactor: docstring wording)
3. **Task 3: GREEN — strict manifest parse, CSV arrays, stage-gated loader** - `e20ff56` (feat)

## Files Created/Modified

- `pyproject.toml` - declares `PyYAML>=6.0.2`, `numpy>=1.26`
- `tests/conftest.py` - `VALID_MANIFEST`/`VALID_FILES`, `valid_library_files`, `make_library_zip` (headless guard and StubBackend unchanged)
- `src/perturbation_ui/backend/library/models.py` - frozen DTOs + `format_line()`
- `src/perturbation_ui/backend/library/limits.py` - caps, profile-ID pattern, manifest name, ignored metadata
- `src/perturbation_ui/backend/library/archive.py` - Stage A
- `src/perturbation_ui/backend/library/manifest.py` - Stage B
- `src/perturbation_ui/backend/library/waveforms.py` - Stage C
- `src/perturbation_ui/backend/library/loader.py` - orchestrator
- `tests/test_library_archive.py` - 31 containment/structural tests
- `tests/test_library_loader.py` - 9 load/discover tests

## Decisions Made

See `key-decisions` in frontmatter.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing critical functionality] No malformed input may raise**
- **Found during:** Task 3
- **Issue:** `round(nan|inf)` raises; `posixpath.join` on a non-str `file` raises; short CSV rows would `IndexError`; `csv.Error` and non-UTF-8 CSV bytes were unhandled; a ZIP vanishing between `inspect_archive` and `read_members` would raise on open.
- **Fix:** `sample_rate_hz`/`duration_s` must also be finite; variable `name`/`file`/`unit` must be `str` and per-variable `profiles` a list (generic "has an invalid value" issues); CSV decode/`csv.Error`/empty file/short rows become issues; `read_members` maps an open failure to "not a readable ZIP archive". Verified with an ad-hoc probe (list root, `.nan`, `.inf`, non-str file, ragged CSV, duplicate key, `!!python` tag, bad UTF-8, `../` reference) — all returned `ok=False` with inline issues.
- **Files modified:** manifest.py, waveforms.py, archive.py
- **Commit:** e20ff56, edfc5a5

**2. [Rule 1 - Bug] Traversal segments treated as dotfiles**
- **Found during:** Task 2
- **Issue:** The "segment starts with '.'" rule would classify `../evil.csv` as ignored OS metadata.
- **Fix:** `.` and `..` segments are excluded from the dotfile rule.
- **Commit:** edfc5a5

**3. [Rule 3 - Blocking] Docstring edit missed the Task 2 commit**
- **Issue:** The docstring reword (removing literal `extract()`/`extractall()` text so the "no extract call" acceptance check passes) was written after staging.
- **Fix:** Committed separately as `8c17439`.

**Total deviations:** 3 auto-fixed. **Impact:** No contract changes; all within plan scope.

## TDD Gate Compliance

RED `test(02-01)` commit `2eab524` (both files failed on `ModuleNotFoundError: perturbation_ui.backend.library`) precedes GREEN `feat(02-01)` commits `edfc5a5` and `e20ff56`.

## Known Stubs

Intentional, delimited placeholder sections (no behaviour yet; owned by Wave 2 plans):
- `archive.py` `inspect_archive` — "Per-entry safety and zip-bomb cap checks (plan 02-03)"
- `manifest.py` `parse_manifest` — "Full schema validation (plan 02-04)"
- `waveforms.py` `parse_variable_csv` — "Header / row-shape / finite-value / declared-limit rules (plan 02-05)"

These do not block this plan's goal (walking slice); the listed plans implement them.

## Issues Encountered

None.

## Verification

- `python -m pytest tests/test_library_archive.py tests/test_library_loader.py tests/test_architecture.py -q` → 45 passed
- `python -m pytest -q` → 75 passed
- `limits` probe prints `1000 268435456 1048576 ^[A-Z]$`
- No `safe_load(`/`extract(`/`extractall(`/`tempfile`/PySide6 under `backend/library/`

## Next Phase Readiness

Wave 2 plans (02-02..02-05) can build on the frozen contracts in parallel without touching each other's files.

## Self-Check: PASSED
