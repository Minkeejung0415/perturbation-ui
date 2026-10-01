---
phase: 02-setup-tab-library-loading-validation
fixed_at: 2026-10-01T00:00:00Z
review_path: .planning/phases/02-setup-tab-library-loading-validation/02-REVIEW.md
iteration: 1
findings_in_scope: 6
fixed: 6
skipped: 0
status: all_fixed
---

# Phase 02: Code Review Fix Report

**Fixed at:** 2026-10-01
**Source review:** .planning/phases/02-setup-tab-library-loading-validation/02-REVIEW.md
**Iteration:** 1

**Summary:**
- Findings in scope: 6
- Fixed: 6
- Skipped: 0
- Full suite after last fix: 302 passed (285 before)

## Fixed Issues

### CR-01: YAML alias expansion causes a hang in `_shown()`

**Files modified:** `src/perturbation_ui/backend/library/manifest.py`, `tests/test_library_manifest.py`
**Commit:** 642a00a
**Applied fix:** `_shown()` only repr's scalars; containers are described as "a list" / "a dict". Regression tests use a 12-level, fan-out-9 alias bomb in scalar, profiles and per-variable fields and assert return in under 5 s (the unfixed code timed out at 60 s). Alias rejection / node-count cap in the loader was not added; the `repr` fix removes the exponential path.

### WR-01: Misspelled safety limit silently ignored

**Files modified:** `src/perturbation_ui/backend/library/manifest.py`, `tests/test_library_manifest.py`
**Commit:** 98e5b36
**Applied fix:** Unknown top-level and per-variable keys produce one issue each, with a "did you mean" hint and the allowed-field list. Requires human verification of one deliberate decision: the existing test `test_structural_unknown_keys_ignored` asserted the opposite behavior and was reversed (renamed `test_structural_unknown_keys_rejected`). `examples/sample_library/manifest.yaml` and all other fixtures use only known keys and still validate.

### WR-02: MockBackend keeps previous library if loader raises

**Files modified:** `src/perturbation_ui/backend/mock_backend.py`, `tests/test_backend_library.py`
**Commit:** 5d64ce7
**Applied fix:** `self._library = None` before calling the loader. Test fails without the fix (verified).

### WR-03: Trailing all-empty CSV rows silently dropped

**Files modified:** `src/perturbation_ui/backend/library/waveforms.py`, `tests/test_library_waveforms.py`
**Commit:** efbfc2c
**Applied fix:** Only rows with no fields (blank lines) are popped; `,,` rows reach the numeric check.

### WR-04: Loose size limits

**Files modified:** `src/perturbation_ui/backend/library/limits.py`, `archive.py`, `waveforms.py`, `tests/test_library_archive.py`, `tests/test_library_waveforms.py`
**Commit:** c61bd8f
**Applied fix:** New `MAX_ENTRY_UNCOMPRESSED_BYTES` (64 MiB) per-entry cap in `inspect_archive`; CSV reader stops after N+1 sample rows and reports "has more than N samples" (replacing "expected N samples, found M" for the over-long case; two existing assertions updated); blank lines are capped at max(N, 1000)+1. The worker-thread part of the finding is deferred (Qt threading was explicitly out of scope for this pass); the load still runs on the GUI thread.

### WR-05: Whitespace inside numeric cell accepted

**Files modified:** `src/perturbation_ui/backend/library/waveforms.py`, `tests/test_library_waveforms.py`
**Commit:** 40efdf1
**Applied fix:** Cells with `cell != cell.strip()` are reported as non-numeric. Existing test `test_values_surrounding_spaces_accepted` asserted the opposite and was reversed (renamed `..._rejected`).

## Skipped Issues

None. Info findings (IN-01..IN-03) were out of scope (fix_scope: critical_warning).

---

_Fixed: 2026-10-01_
_Fixer: Claude (gsd-code-fixer)_
_Iteration: 1_
