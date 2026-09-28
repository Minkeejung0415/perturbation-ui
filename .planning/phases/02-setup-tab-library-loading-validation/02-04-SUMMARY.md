---
phase: 02-setup-tab-library-loading-validation
plan: 04
subsystem: backend-library
tags: [pyyaml, manifest, schema, validation, tdd]

# Dependency graph
requires:
  - phase: 02-setup-tab-library-loading-validation
    provides: "02-01 frozen manifest contracts (StrictSafeLoader, VariableSpec, ManifestSpec, parse_manifest), archive helpers, limits"
provides:
  - Full strict Stage B schema in parse_manifest (collect-all, per-variable exclusion)
  - Safe + present file-reference checks with case-sensitive did-you-mean hint
  - Unreferenced-CSV rejection (archive-level issue)
  - LIB-02/03/04/05/06/07 manifest test matrix (tests/test_library_manifest.py)
affects: [02-05 CSV validation, 02-06 Setup tab issue display, phase-03 selection]

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "A variable reaches ManifestSpec.variables only if it has no issues of its own; spec is None only when timing/profiles/variables are unusable"
    - "Hostile manifest values are shown via bounded repr (60 chars)"

key-files:
  created:
    - tests/test_library_manifest.py
  modified:
    - src/perturbation_ui/backend/library/manifest.py

key-decisions:
  - "Variables involved in a duplicate name or duplicate file reference are all excluded from spec.variables (the uniqueness issue already fails the load)"
  - "A case-mismatched file reference also counts its near-miss member as declared, so the did-you-mean issue is not duplicated by an unreferenced-CSV issue"
  - "Non-integral sample-count message formats the product with .15g (not :g) so 1000.0001 is not shown as 1000"
  - "An invalid library_version is non-fatal; the spec carries '' in that case, which is safe because the issue already makes the load fail"

patterns-established:
  - "Manifest issues use file=manifest_name and variable=name when the name is valid; unreferenced CSVs use file=source_name"

requirements-completed: [LIB-02, LIB-03, LIB-04, LIB-05, LIB-06, LIB-07]

# Metrics
duration: 12min
completed: 2026-09-28
---

# Phase 2 Plan 04: Strict Manifest Schema Summary

**`parse_manifest` now enforces the full manifest schema — finite positive timing with a whole sample count, manifest-declared single-uppercase-letter profile IDs, unique variables and files, safe and present file references with a case-sensitive hint, sane declared limits, and no unreferenced CSVs — reporting every problem while still passing well-formed variables on to CSV checks.**

## Performance

- **Duration:** ~12 min
- **Started:** 2026-09-28T11:52:00-07:00
- **Completed:** 2026-09-28T12:04:00-07:00
- **Tasks:** 2
- **Files modified:** 2

## Accomplishments

- Replaced the 02-01 walking-slice guards with the RESEARCH OQ1 schema; messages match the plan's `<behavior>` verbatim (e.g. `manifest.yaml: duplicate key 'sample_rate_hz' (line 3)`, `manifest.yaml: references Force_X.csv, which is not in the archive (did you mean force_x.csv? names are case-sensitive)`, `library.zip: force_z.csv is not referenced by manifest.yaml`).
- Collect-all: timing, profile, and variable problems are all reported in one pass; a missing or unsafe file excludes only that variable, so `load_library_zip` reports the manifest issue and the other variable's CSV issue together, and never re-reports a missing file from `read_members`.
- Profile IDs checked with `re.fullmatch(limits.PROFILE_ID_PATTERN, …)` only for `str` values; nothing is re-cased, stripped, coerced, or defaulted.
- Frozen contracts (StrictSafeLoader name, dataclass fields, `parse_manifest` signature) unchanged; `loader.py` untouched.

## Task Commits

1. **Task 1: RED — failing manifest schema tests** - `1afa260` (test)
2. **Task 2: GREEN — strict manifest schema** - `e3464a1` (feat)

No separate refactor commit (a small simplification removing a redundant `fatal` flag was folded into the GREEN commit before it was made).

## Files Created/Modified

- `src/perturbation_ui/backend/library/manifest.py` - full schema in `parse_manifest` + `_parse_variables`, `_profile_ids`, `_sample_count`, `_timing_problem`, `_yaml_error_message`
- `tests/test_library_manifest.py` - 81 tests (structural, containment, values, consistency, limits, discover, no_repair), including two end-to-end `load_library_zip` cases

## Decisions Made

See `key-decisions` in frontmatter.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Unhashable YAML key crashed StrictSafeLoader**
- **Found during:** Task 1 (RED)
- **Issue:** `? [a, b]\n: 1` made the duplicate-key check raise `TypeError: unhashable type: 'list'`.
- **Fix:** `_construct_mapping` maps the `TypeError` to `ConstructorError("found an unhashable key")`, which becomes a manifest issue with a line number.
- **Files modified:** manifest.py
- **Commit:** e3464a1

**2. [Rule 2 - Missing critical functionality] Other malformed YAML could raise**
- **Found during:** Task 2
- **Issue:** `sample_rate_hz × duration_s` overflowing to inf made `round()` raise `OverflowError`; SafeLoader raises plain `ValueError` for out-of-range timestamps (`2020-13-45`); deeply nested flow collections raise `RecursionError`; integers beyond float range make `math.isfinite` raise.
- **Fix:** each becomes a manifest issue ("… is too large to give a sample count", "contains an invalid YAML value (…)", "is nested too deeply to parse", "… must be a finite number"). Reprs of hostile values are bounded to 60 characters.
- **Files modified:** manifest.py, tests/test_library_manifest.py (overflow test in RED; hostile-YAML regression tests added with GREEN)
- **Commit:** e3464a1

**3. [Rule 3 - Blocking] Test module could not import `VALID_MANIFEST` from conftest**
- **Issue:** No test imports from `conftest`; `tests` is not a package.
- **Fix:** module-local `VALID_TEXT` constant identical to `conftest.VALID_MANIFEST`; end-to-end tests use the `valid_library_files` fixture.
- **Commit:** 1afa260

**Total deviations:** 3 auto-fixed. **Impact:** No contract changes; scope limited to manifest.py and its test file.

## TDD Gate Compliance

RED `test(02-04)` `1afa260`: 59 of 78 new tests failed — on assertions, plus two genuine crash bugs (unhashable key `TypeError`, overflow `OverflowError`) that the tests exposed. Tests that passed during RED (valid manifest, BOM, nested listing, unknown keys, metadata ignored, discover order, subset accepted) are positive-path coverage that the walking slice already satisfied. GREEN `feat(02-04)` `e3464a1` follows.

## Known Stubs

None in this plan's files. (The 02-05 placeholder in waveforms.py is owned by 02-05.)

## Issues Encountered

None.

## Verification

- `python -m pytest tests/test_library_manifest.py tests/test_library_loader.py tests/test_architecture.py -q` → green
- `python -m pytest -q` → 211 passed
- manifest.py: `limits.PROFILE_ID_PATTERN` ×1, `limits.SAMPLE_COUNT_REL_TOL` ×1, `entry_name_problem(` ×1, `is_ignored_metadata(` ×1; no `safe_load(`, no PySide6, no hardcoded profile letters
- Ad-hoc probe: bad timestamp, 5000-deep nesting, 400-digit integers, recursive alias → all returned `spec=None` with a single inline issue, none raised

## Next Phase Readiness

02-05 can rely on every `VariableSpec` having a safe, present `member_name`, a non-empty unique profile tuple drawn from the manifest, and finite `min_value ≤ max_value` when both are declared.

## Self-Check: PASSED
