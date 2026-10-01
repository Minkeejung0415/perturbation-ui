---
phase: 02-setup-tab-library-loading-validation
reviewed: 2026-10-01T00:00:00Z
depth: standard
files_reviewed: 25
files_reviewed_list:
  - examples/sample_library/manifest.yaml
  - examples/sample_library/force_x.csv
  - examples/sample_library/force_y.csv
  - examples/sample_library/elbow_torque.csv
  - src/perturbation_ui/backend/interface.py
  - src/perturbation_ui/backend/library/__init__.py
  - src/perturbation_ui/backend/library/archive.py
  - src/perturbation_ui/backend/library/limits.py
  - src/perturbation_ui/backend/library/loader.py
  - src/perturbation_ui/backend/library/manifest.py
  - src/perturbation_ui/backend/library/models.py
  - src/perturbation_ui/backend/library/waveforms.py
  - src/perturbation_ui/backend/mock_backend.py
  - src/perturbation_ui/main_window.py
  - src/perturbation_ui/widgets/tabs/setup_tab.py
  - tests/conftest.py
  - tests/test_architecture.py
  - tests/test_backend_library.py
  - tests/test_library_archive.py
  - tests/test_library_loader.py
  - tests/test_library_manifest.py
  - tests/test_library_waveforms.py
  - tests/test_sample_library.py
  - tests/test_setup_tab.py
  - tests/test_tabs.py
findings:
  critical: 1
  warning: 5
  info: 3
  total: 9
status: issues_found
---

# Phase 02: Code Review Report

No structural (fallow) findings were provided.

## Summary

The strict-validation design is mostly solid. Archives are read in memory, names are rejected rather than rewritten, YAML uses a strict safe loader, and issues are collected per variable.

The review found:
- one denial-of-service hole that defeats the stated YAML-alias guard (CR-01, confirmed with a reproduction);
- several places where the "never silently repair / invalid never retained" rules are not fully upheld.

`main_window.py` and `models.py` had no defects. `__init__.py`, `conftest.py` and most tests were only skimmed. `test_sample_library.py` and `test_architecture.py` were read in full.

## Critical Issues

### CR-01: YAML alias expansion causes a hang or memory exhaustion in `_shown()`

**File:** `src/perturbation_ui/backend/library/manifest.py:98-103` (callers at 118, 154, 157)

**Issue:**
- `_shown()` calls `repr(value)` on arbitrary manifest values and only truncates the result afterwards.
- PyYAML aliases share objects, so a tiny manifest can describe a "billion laughs" nested list. Pointing `sample_rate_hz` (or a `profiles` entry, etc.) at the top alias makes `repr()` try to build an exponentially large string. The GUI thread hangs or runs out of memory on an untrusted ZIP.
- `limits.py` documents the 1 MB size cap as the "YAML-alias guard (D-22)", but a size cap does not prevent this.

**Reproduced (orchestrator, 2026-10-01):** A manifest of 12 alias levels with fan-out 9 (about 15 short lines) plus `sample_rate_hz: *l11` made `load_library_zip` run past a 20 s timeout (`timeout 20` → exit 124).

**Fix:** Never `repr` a container. Only show scalars and describe anything else by type.
```python
def _shown(value: object) -> str:
    if isinstance(value, (str, int, float, bool)) or value is None:
        text = repr(value)
        return text if len(text) <= _MAX_SHOWN_CHARS else text[:_MAX_SHOWN_CHARS - 3] + "..."
    return f"a {type(value).__name__}"
```
Also reject alias-bearing manifests, or cap the node count, in `StrictSafeLoader`. Add a regression test with a nested-alias manifest.

## Warnings

### WR-01: A misspelled safety limit is silently ignored

**File:** `src/perturbation_ui/backend/library/manifest.py:210-216, 282-356`

**Issue:**
- Unknown top-level and per-variable keys are never rejected.
- A typo such as `min_vlaue: -50` passes validation and silently drops a declared safety bound (LIB-05).

**Fix:**
- Check `root.keys()` against the allowed top-level fields.
- Check `entry.keys()` against `{name, file, unit, profiles, min_value, max_value}`.
- Report one issue per unknown key, with a "did you mean" hint where a close match exists.

### WR-02: `MockBackend.load_library` keeps the previous library if the loader raises

**File:** `src/perturbation_ui/backend/mock_backend.py:48-52`

**Issue:**
- `self._library` is only reassigned after `load_library_zip` returns. If it raises, the old library stays current.
- The Setup tab then shows INVALID plus the "Unexpected error" modal, while `get_library_metadata()` still returns the old library. This violates "an INVALID load must never leave a previous library current".

**Fix:** Set `self._library = None` before calling the loader.

### WR-03: A trailing run of all-empty CSV rows is silently dropped

**File:** `src/perturbation_ui/backend/library/waveforms.py:130-131`

**Issue:**
- `while rows and all(cell == "" for cell in rows[-1][1]): rows.pop()` also removes rows like `,,`.
- So N+1 rows where the last row has only empty cells loads cleanly as N rows. That is a silent repair.

**Fix:** Pop only genuinely blank lines. Let `,,` rows fall through to the non-numeric-value check.

### WR-04: Per-entry and decompressed size limits are too loose, and parsing runs on the GUI thread

**File:** `src/perturbation_ui/backend/library/limits.py:16`, `loader.py:49-61`, `setup_tab.py:441-467`

**Issue:**
- A single CSV may be up to 256 MB, and it is fully materialized as Python lists, which is several GB of RAM.
- There is no row cap, even though the expected sample count N is known up front.
- The load runs synchronously on the Qt thread.

**Fix:**
- Add a per-entry cap or lower the total cap.
- Stop collecting rows after `sample_count + 1` and report "more than N samples".
- Consider a worker thread later.

### WR-05: Whitespace inside a numeric cell is accepted

**File:** `src/perturbation_ui/backend/library/waveforms.py:47-60`

**Issue:** `float(" 1.5 ")` succeeds, so padded cells are normalized instead of rejected. Headers are matched exactly, so the two are inconsistent.

**Fix:** Reject cells where `cell != cell.strip()`.

## Info

### IN-01: `_render_invalid` can show "0 issues found"

**File:** `src/perturbation_ui/widgets/tabs/setup_tab.py:463-466`

A backend result of `ok=False` with no issues, or `ok=True` with `metadata=None`, renders "0 issues found:" with an empty list. Add a fallback message.

### IN-02: The archive is opened twice, once to inspect and once to read

**File:** `src/perturbation_ui/backend/library/loader.py:37-49`, `archive.py:143-241`

There is a theoretical gap: the file could be swapped between `inspect_archive` and `read_members`. Read the bytes once and use `zipfile.ZipFile(io.BytesIO(...))` for both stages.

### IN-03: Variable names are interpolated into messages unescaped and unbounded

**File:** `src/perturbation_ui/backend/library/manifest.py:297, 360`

Raw names can be very long or contain control characters. Pass them through a bounded, escaping formatter. This affects readability only.

---

_Reviewed: 2026-10-01_
_Reviewer: Claude (gsd-code-reviewer); CR-01 reproduction by orchestrator_
_Depth: standard_
