---
phase: 02-setup-tab-library-loading-validation
plan: 05
subsystem: backend-library
tags: [csv, numpy, validation, safety-limits, tdd]

# Dependency graph
requires:
  - phase: 02-setup-tab-library-loading-validation
    provides: "02-01 frozen parse_variable_csv signature, VariableSpec, ValidationIssue; 02-04 well-formed VariableSpecs (safe member_name, manifest profiles, sane limits)"
provides:
  - Strict Stage C CSV structure checks (exact header set, row shape, row count N)
  - Strict cell values (numeric and finite) aggregated per (file, profile, reason)
  - Separate Stage D declared-limits pass `check_declared_limits`
  - Read-only float64 arrays only for fully valid variables
  - LIB-03/04/05/08 CSV test matrix (tests/test_library_waveforms.py)
affects: [02-06 Setup tab issue display, phase-03 selection/preview, phase-04 prepared buffer]

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "Issues aggregate per (file, profile, reason): first 0-based sample + CSV line + ' (and k more samples)'"
    - "Declared limits are a separate pass over only fully finite columns, only for bounds that are declared"
    - "Researcher-supplied text in messages is repr-quoted and bounded to 60 characters"

key-files:
  created:
    - tests/test_library_waveforms.py
  modified:
    - src/perturbation_ui/backend/library/waveforms.py

key-decisions:
  - "Cells containing '_' or any non-ASCII character are non-numeric (float() would silently accept '1_000' and Arabic-Indic digits)"
  - "Ragged rows are not cell-checked; the column still gets its limit check with a NaN placeholder at that index, which never trips a bound and never escapes because the ragged-row issue already rejects the variable"
  - "Duplicated declared columns are not value-checked (ambiguous); the duplicate issue already rejects the variable"
  - "Trailing rows that are blank or all-empty (e.g. a final ',' line) are dropped, as the plan specifies; interior ',,' rows are data rows with empty (non-numeric) cells"

patterns-established:
  - "CSV issues use file=variable.file, variable=variable.name, profile for column-specific issues, sample_index 0-based; 'CSV line' is csv.reader line_num"

requirements-completed: [LIB-03, LIB-04, LIB-05, LIB-08]

# Metrics
duration: 4min
completed: 2026-09-28
---

# Phase 2 Plan 05: CSV Waveform Structure, Values, and Declared Limits Summary

**`parse_variable_csv` now accepts a variable only when its CSV header is exactly the declared profile IDs, every row has one field per column, there are exactly N rows, and every cell is a finite number within any declared `min_value`/`max_value` — reporting e.g. `force_y.csv / profile D: NaN found at sample 428 (CSV line 430) (and 12 more samples)` and returning read-only arrays of the exact parsed values otherwise.**

## Performance

- **Duration:** ~4 min
- **Started:** 2026-09-28T11:57:00-07:00
- **Completed:** 2026-09-28T12:01:00-07:00
- **Tasks:** 2
- **Files modified:** 2

## Accomplishments

- Replaced the 02-01 walking-slice body with the full Stage C rules: empty/duplicate/missing/unexpected header names (never re-cased or stripped; a `time` column is unexpected), a `;` comma-separated hint, interior blank lines and ragged rows (each aggregated per file with CSV line numbers), and the row-count check (message unchanged: `expected 4 samples, found 3`).
- Cell rules: non-numeric (including `''`, `1_000`, non-ASCII digits), NaN, and ±Infinity, one issue per (file, profile, reason) with the first sample index, CSV line, and further-occurrence count; a 10 000-row all-NaN column yields exactly one issue.
- Added `check_declared_limits(variable, arrays, lines)` as a separate pass over only fully finite columns, checking only declared bounds (no unit-based inference); a NaN column is reported for the NaN only while other columns are still range-checked.
- Accepted columns become `np.float64` arrays with `flags.writeable = False`; any issue means `arrays is None`. Signature of `parse_variable_csv` unchanged; `loader.py` untouched.

## Task Commits

1. **Task 1: RED — failing CSV structure, value, and limit tests** - `c22531f` (test)
2. **Task 2: GREEN — strict CSV parsing and separate limits pass** - `564db79` (feat)

No separate refactor commit.

## Files Created/Modified

- `src/perturbation_ui/backend/library/waveforms.py` - full Stage C/D in `parse_variable_csv`, new `check_declared_limits`, helpers `_parse_cell`, `_shown`, `_more`
- `tests/test_library_waveforms.py` - 42 tests (load, consistency, values, limits, no_repair), including one end-to-end `load_library_zip` NaN case

## Decisions Made

See `key-decisions` in frontmatter.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing critical functionality] Non-ASCII numerals silently accepted by float()**
- **Found during:** Task 2
- **Issue:** `float("١٢")` returns 12.0, a silent reinterpretation like the `1_000` case the plan calls out.
- **Fix:** cells with any non-ASCII character are non-numeric. Verified by ad-hoc probe.
- **Files modified:** waveforms.py
- **Commit:** 564db79

**2. [Rule 2 - Missing critical functionality] Hostile inputs in messages and leading blank line**
- **Issue:** a very long cell would be echoed in full; a CSV whose first line is blank would be treated as an empty header.
- **Fix:** quoted cell/column text is bounded to 60 characters; a blank first line gives `CSV line 1 is blank (the header row must come first)`. `csv.Error` (e.g. field over the csv field-size limit) reports the CSV line.
- **Files modified:** waveforms.py
- **Commit:** 564db79

**3. [Rule 1 - Bug] RED fixture value exceeded the declared max**
- **Found during:** Task 2
- **Issue:** `test_no_repair_accepted_values_are_exact` used 123.456789012345 with `max_value 5.0`, so the correct implementation rejected it.
- **Fix:** changed the fixture to 3.456789012345 (folded into the GREEN commit).
- **Files modified:** tests/test_library_waveforms.py
- **Commit:** 564db79

**Total deviations:** 3 auto-fixed. **Impact:** No contract changes; scope limited to this plan's two files.

## TDD Gate Compliance

RED `test(02-05)` `c22531f`: 27 of 42 tests failed on assertions, plus one expected `ImportError` inside `test_limits_check_declared_limits_is_a_separate_pass` (the function did not exist yet; imported inside the test so other tests still ran). Tests passing during RED are positive-path cases the walking slice already satisfied (valid load, BOM, swapped header, missing column, row counts, empty file, invalid UTF-8, spaces around a number, undeclared limits). GREEN `feat(02-05)` `564db79` follows.

## Known Stubs

None.

## Issues Encountered

The first GREEN test run reported the RED failures unchanged even though the new source was on disk; an immediate re-run picked up the new files. Treated as a transient file-sync delay, not a code problem.

## Verification

- `python -m pytest tests/test_library_waveforms.py tests/test_library_loader.py tests/test_architecture.py -q -W error` → green
- `python -m pytest -q` → 253 passed (211 before + 42 new)
- waveforms.py: `check_declared_limits(` and `writeable = False` present; no `np.nan_to_num`, `np.clip`, `csv.Sniffer`, `.upper()`, `.lower()`, or PySide6
- Ad-hoc probe: CRLF endings, quoted multi-line cell, 200 000-char field, NUL byte, 400-char cell, Arabic-Indic digits, leading blank line → all rejected with a single inline issue, none raised

## Next Phase Readiness

Every array a later phase can obtain from `LoadedLibrary.waveforms` is a read-only float64 array of exactly N finite values, within declared limits where declared, taken verbatim from the CSV.

## Self-Check: PASSED
