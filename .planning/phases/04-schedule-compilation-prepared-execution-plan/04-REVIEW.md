---
phase: 04-schedule-compilation-prepared-execution-plan
reviewed: 2026-10-07T00:00:00Z
depth: standard
files_reviewed: 6
files_reviewed_list:
  - src/perturbation_ui/backend/compiler.py
  - src/perturbation_ui/backend/library/limits.py
  - tests/test_architecture.py
  - tests/test_compiler.py
  - tests/test_compiler_rejections.py
  - tests/test_compiler_sample_library.py
findings:
  critical: 0
  warning: 5
  info: 5
  total: 10
status: issues_found
---

# Phase 4: Code Review Report

**Reviewed:** 2026-10-07
**Depth:** standard
**Files Reviewed:** 6
**Status:** issues_found

## Narrative Findings (AI reviewer)

## Summary

The compiler matches the CONTEXT decisions for the main path. Counts use the same `round(d * rate)` rule as `_is_whole_samples`. Padding and truncation are correct. Arrays are float64 copies owned by the plan, and the trial and step indices are 1-based. The D-09 checks for None and for padding are correct, including the boundary case where min or max is 0. I traced the call chains into `schedule.py`, `library/models.py`, `library/loader.py` and `generator/working.py`. Both code paths that build a `LoadedLibrary` validate the waveforms first, so I found no blocker.

The weaknesses are in the guarantees the compiler claims to give:
- Issues are collected in stages, and each stage stops compilation, so the list of issues is not complete (D-02).
- The "read-only" arrays can be made writable again.
- A malformed library either raises an exception or compiles NaN into the plan.
- The provenance stored in the plan cannot tell apart two libraries that have different waveforms.
- The tests that guard against I/O cover only `open()`.

I checked these claims at runtime. `plan.trials[0].samples["alpha"].setflags(write=True)` followed by `a[0] = 999` succeeds. A string-dtype waveform makes `compile_schedule` raise `ValueError`. An all-NaN waveform compiles with `ok=True`.

## Warnings

### WR-01: Each stage stops compilation, so the issue list is incomplete (violates D-02 "every issue is returned")

**File:** `src/perturbation_ui/backend/compiler.py:203-221`
**Issue:** `compile_schedule` returns after the first stage that reports anything: validation, then library consistency, then plan size, then zero limits. Some combinations therefore hide issues:
- A schedule with a missing waveform in trial 1 and a `None` below a declared minimum in trial 2 reports only the first issue.
- A schedule that is too large hides every D-09 issue.

The researcher has to fix one issue, recompile, and only then find the next. D-02 says the researcher should never find out late that a trial cannot run. Stopping after `validate_schedule` is needed only for steps whose durations are invalid, because counts cannot be computed for them. The zero-limit and consistency checks are cheap and need only the profile mapping.
**Fix:** Run the consistency, zero-limit and size checks on every check whose inputs are valid, and combine the results. Do not return early. For example:
```python
issues = list(validate_schedule(schedule, metadata))
if metadata is None or not schedule.trials:
    return CompileResult(False, tuple(issues), None)
issues += _consistency_issues(schedule, library, names)   # only needs valid profile keys
counts_by_trial = ...  # only if no duration issues
if counts_by_trial is not None:
    issues += _plan_size_issues(counts_by_trial, len(names))
    issues += _zero_limit_issues(schedule, metadata, counts_by_trial)
if issues:
    return CompileResult(False, tuple(issues), None)
```
Each helper must skip steps whose duration or profile was already reported as invalid. Add a test that has one issue from each stage and asserts that all of them are returned.

### WR-02: The plan arrays are "read-only" only by default, and anyone can make them writable again (D-06)

**File:** `src/perturbation_ui/backend/compiler.py:115-118`
**Issue:** `np.zeros` allocates each buffer, so the plan owns its memory. NumPy lets the owner of an array call `setflags(write=True)` again. I verified it: `plan.trials[0].samples["alpha"].setflags(write=True); a[0] = 999` changes the compiled plan. This plan is the last object before the real-time boundary, and the project's core value is that the researcher can trust the exact waveform. Any later consumer, such as the Phase 5 executor or a future rclpy adapter, can change the plan without anything stopping it. `test_readonly_contiguous_float64` checks only `arr[0] = ...` and never checks that the flag cannot be reset. The library loader uses the same convention (`waveforms.py:253`), but D-06 says the plan arrays are read-only.
**Fix:** Put the final data in memory that cannot be written, so the flag cannot be set back:
```python
def _freeze(buf: np.ndarray) -> np.ndarray:
    frozen = np.frombuffer(buf.tobytes(), dtype=np.float64)  # backed by immutable bytes
    assert not frozen.flags.writeable
    return frozen
```
Add a test that `arr.setflags(write=True)` raises `ValueError`.

### WR-03: The library consistency check looks only at array shape, so a malformed library raises an exception or compiles NaN

**File:** `src/perturbation_ui/backend/compiler.py:122-149, 102-104`
**Issue:** `_consistency_issues` exists to check the library defensively, but it checks only `ndim` and length. I verified two failures:
- With a string or object dtype, the assignment `buffers[name][...] = src[:m]` raises `ValueError` from inside `compile_schedule`. This breaks the result-plus-issues contract.
- An all-NaN array compiles with `ok=True`, so NaN reaches the prepared buffer.

Arrays outside the declared min/max are also accepted. Today both builders (`loader.py`, `generator/working.py`) validate the waveforms first. The compiler, however, accepts any `LoadedLibrary`, and it is the last gate before the real-time boundary. A future builder, such as a ROS adapter or a test double, would silently skip those checks.
**Fix:** In `_consistency_issues`, add an issue (not an exception) for each of these cases:
```python
elif arr.dtype.kind not in "fiu":
    problem = f"profile {profile} waveform has non-numeric dtype {arr.dtype}"
elif not np.isfinite(arr).all():
    problem = f"profile {profile} waveform contains non-finite samples"
elif (var.min_value is not None and arr.min() < var.min_value) or (
    var.max_value is not None and arr.max() > var.max_value):
    problem = f"profile {profile} waveform exceeds declared limits"
```
D-09 says the samples are checked at load. Checking them again here is cheap and repairs nothing.

### WR-04: The stored provenance cannot tell apart libraries with different waveforms, so Phase 5 cannot reliably detect a stale plan

**File:** `src/perturbation_ui/backend/compiler.py:65-73, 228`
**Issue:** `ExecutionPlan` records `schedule` and `LibraryMetadata` (D-10). `LibraryMetadata` holds names, rate, counts, profile letters and limits, but nothing derived from the waveform data. For example:
- `generator/working.py:34` names every unsaved working library `"Unsaved library"`. If you edit a waveform in the generator, the metadata stays exactly the same.
- Reloading an edited archive that keeps the same name and version also gives equal metadata.

D-10 makes "this plan can be detected as stale" a Phase 4 enabler. The provenance here is not enough for that: Phase 5 could arm a plan compiled from old waveforms.
**Fix:** Record a content fingerprint when compiling, for example a SHA-256 over the sorted keys and `arr.tobytes()` of each waveform that is used, or the identity of the `LoadedLibrary`. Expose it on `ExecutionPlan` (`library_digest: str`) and test that a different waveform with the same metadata gives a different digest.

### WR-05: The I/O-free guards check only `open()`, so D-11 is not actually enforced

**File:** `tests/test_architecture.py:291-320`, `tests/test_compiler.py:269-278`
**Issue:**
- `test_compiler_is_io_free` flags only a bare `open(...)` `ast.Name` call. It does not catch `np.load`, `np.fromfile`, `np.save`, `builtins.open(...)`, `Path(...).read_bytes()` from a re-export, or `os` I/O reached through modules it imports. It also checks only the compiler's direct imports. `compiler -> schedule -> preview` and any future helper modules are never scanned.
- `test_no_file_io` patches only `builtins.open` and `io.open`. `np.load`, `np.fromfile` and `os.open` would bypass it.

`numpy` is an allowed import and has its own file I/O, so the gate gives false confidence.
**Fix:** Also ban these attribute calls in the AST scan: `np.load`, `np.loadtxt`, `np.genfromtxt`, `np.fromfile`, `np.save*`, `np.memmap`, and any `*.open`. Apply the same scan to the modules the compiler imports from `perturbation_ui`, transitively. In `test_no_file_io`, also patch `os.open`, `numpy.load` and `numpy.fromfile`.

## Info

### IN-01: `assert` is used for a runtime invariant

**File:** `src/perturbation_ui/backend/compiler.py:206`
**Issue:** `python -O` removes the `assert`. It can't fail today, because `validate_schedule` returns `no_library` when `metadata` is None, but the invariant then lives only in an assert.
**Fix:** Use `if library is None: return CompileResult(False, (ScheduleIssue(ISSUE_NO_LIBRARY, ...),), None)` or `raise RuntimeError(...)`.

### IN-02: The plan dataclasses do not enforce their own invariants

**File:** `src/perturbation_ui/backend/compiler.py:48-82`
**Issue:**
- `ExecutionPlan` does not convert `trials` or `variables` to tuples, unlike `TrialPlan`.
- `TrialPlan.__post_init__` wraps `samples` but accepts writable arrays or arrays that alias other data, and never checks `time_s`.
- `CompileResult` does not enforce "ok iff no issues and the plan is set", even though its docstring says so.

Any constructor outside `compile_schedule` can break D-06.
**Fix:** In `__post_init__`, convert to tuples and check `not arr.flags.writeable`, `len(arr) == sample_count` and `ok == (not issues and plan is not None)`.

### IN-03: The time-axis formula is duplicated

**File:** `src/perturbation_ui/backend/compiler.py:117`
**Issue:** It repeats `preview.time_axis` (`np.arange(n, dtype=float64) / rate`). If the two copies drift apart, the preview and the executed time axes will disagree.
**Fix:** Call `preview.time_axis(total, rate)`.

### IN-04: The plan-size estimate hard-codes 8 bytes per sample

**File:** `src/perturbation_ui/backend/compiler.py:156`
**Issue:** The literal `8` is the float64 item size. The same constant is repeated in `tests/test_compiler_rejections.py:457`.
**Fix:** Use `np.dtype(np.float64).itemsize`, or a named constant in `limits`.

### IN-05: The test helper `_make_library` ignores its `rate` and `duration` parameters for the data

**File:** `tests/test_compiler.py:30-43`
**Issue:** The waveform data always has 10 samples. Any non-default `rate * duration` produces a library that fails the consistency check with `library_inconsistent`, so a future test that passes these arguments would fail for a reason it does not intend.
**Fix:** Build the data from `n`, for example `np.arange(1, n + 1)` with offsets, or remove the unused parameters.

---

_Reviewed: 2026-10-07_
_Reviewer: Claude (gsd-code-reviewer)_
_Depth: standard_
