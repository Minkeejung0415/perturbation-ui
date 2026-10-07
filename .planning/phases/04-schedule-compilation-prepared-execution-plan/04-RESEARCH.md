# Phase 4: Schedule Compilation -> Prepared Execution Plan - Research

**Researched:** 2026-10-07
**Domain:** Pure-Python/numpy backend compiler (Qt-free, no I/O)
**Confidence:** HIGH (codebase-driven; numpy 2.5.3 installed locally, pyproject requires numpy>=1.26)

## User Constraints (from CONTEXT.md)

### Locked Decisions
- **D-01:** Compile unit is the Trial. Each trial -> `TrialPlan` (time axis from 0, one concatenated array per variable, step boundaries, per-step `(variable, profile)` metadata). `ExecutionPlan` = ordered tuple of `TrialPlan`s in schedule order.
- **D-02:** Whole schedule compiles up front, all or nothing. Any failing trial -> no plan, every issue returned.
- **D-03:** Rest is never compiled into samples. `TrialPlan` carries `rest_s` as metadata only.
- **D-04:** Variable order is manifest order (`LibraryMetadata.variables`), same in every trial; never hard-coded.
- **D-05:** Each step contributes exactly `duration_s x sample_rate_hz` samples per variable, derived with the same whole-sample rule as `_is_whole_samples` (shared `limits.SAMPLE_COUNT_REL_TOL`), never by rounding an invalid value. Profile plays once from sample 0, zero-padded if step longer, truncated if shorter. None = zeros, never omitted. No ramps/blending.
- **D-06:** Arrays contiguous `float64`, owned by the plan (copies), read-only (`writeable=False`). Time axis = `arange(n) / sample_rate_hz`, also read-only.
- **D-07:** Step boundaries recorded as `[start, end)` sample indices within the trial, plus each step's duration and `(variable -> profile | None)` mapping.
- **D-08:** Compiler re-runs `validate_schedule` against the library; refuses to compile if any issue; returns those same `ScheduleIssue`s, never a partial plan.
- **D-09:** None/zero-padding emit 0.0. If a variable declares `min_value > 0` or `max_value < 0` and the compiled array would contain a 0 from None or padding, compilation is rejected with a specific issue (trial, step, variable, reason). Nothing clamped/offset. Waveform samples are already limit-checked at load; truncation only removes samples.
- **D-10:** Plan records provenance: the `ExperimentSchedule` and the `LibraryMetadata`. Frozen dataclasses. Recompiling always builds a new object. Staleness detection is Phase 5.
- **D-11:** No I/O: compiler takes already-loaded waveforms.
- **D-12:** Backend-only, new Qt-free module under `src/perturbation_ui/backend/` (e.g. `compiler.py`), takes schedule + backend-private `LoadedLibrary`. Architecture guard must cover it.
- **D-13:** No UI changes, no new array-returning `BackendInterface` method. `LoadedLibrary` stays backend-private.

### Claude's Discretion
- Exact type/module names; match the `LibraryLoadResult` / `ScheduleIssue` result-plus-issues pattern.
- Whether to add a named memory/sample-count cap in `limits.py` (if added: reject with specific issue, never truncate).
- Internal helpers, test layout, whether D-09 gets a new `ISSUE_*` kind.

### Deferred Ideas (OUT OF SCOPE)
- When to (re)compile / stale detection: Phase 5.
- Compiled-plan summary/preview in the Schedule tab.
- Step-boundary ramps/blending.
- ABORT behaviour across remaining trials.

<phase_requirements>
## Phase Requirements

| ID | Description | Research Support |
|----|-------------|------------------|
| PERT-06 | A valid schedule compiles to an immutable prepared plan (common time axis, per-variable concatenated arrays in manifest order, step boundaries, per-step metadata) from memory only | Compiler design below; `validate_schedule` precondition; numpy build recipe; Validation Architecture maps each criterion to tests |
</phase_requirements>

## Summary

This is a small, pure backend phase. Everything the compiler needs already exists: `validate_schedule(schedule, metadata)` (collects every issue, 1-based trial/step numbers, never repairs), `LoadedLibrary.waveforms` (read-only float64 arrays keyed by `(variable, profile)`, length `metadata.sample_count`), `LibraryMetadata.variables` (manifest order, `min_value`/`max_value` optional), and the shared tolerance `limits.SAMPLE_COUNT_REL_TOL`. No new dependencies; numpy is already required. [VERIFIED: codebase read of schedule.py, models.py, limits.py, pyproject.toml]

The design is: `compile_schedule(schedule, library) -> CompileResult(ok, issues, plan)`. Order of work: (1) `validate_schedule`; any issue -> return them, no plan (D-08). (2) Library self-consistency check (waveform present and of length `sample_count` for every declared `(variable, profile)` the schedule uses) -> new issue kind. (3) Optional size cap check before allocation. (4) D-09 zero-vs-limits scan collecting all issues. (5) Build: per trial, per variable, `np.zeros(total)` then slice-assign each step's waveform prefix; set `writeable=False`. Because (1) guarantees every step duration is a whole number of samples, `n = round(duration_s * sample_rate_hz)` is exact and safe to use after validation; no rounding of invalid values ever occurs.

**Primary recommendation:** One new module `backend/compiler.py` with frozen, `eq=False` dataclasses (`CompiledStep`, `TrialPlan`, `ExecutionPlan`, `CompileResult`), reusing `ScheduleIssue` with new `ISSUE_*` kinds, deriving sample counts only after `validate_schedule` passes, and building arrays by zero-allocate + slice copy.

## Architectural Responsibility Map

| Capability | Primary Tier | Secondary Tier | Rationale |
|------------|-------------|----------------|-----------|
| Schedule validation (precondition) | Backend (schedule.py) | - | Already exists; compiler re-runs it |
| Compile to prepared buffer | Backend (new compiler.py) | - | Pre-real-time-boundary preparation, Qt-free |
| Waveform source data | Backend (LoadedLibrary) | - | In-memory, private to backend |
| Arming / running the plan | Backend, Phase 5 | - | Out of scope |
| Plan display | None this phase | UI later | D-13 forbids UI/Interface change |

## Standard Stack

### Core
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| numpy | installed 2.5.3; project requires >=1.26 | contiguous float64 arrays, slice copy, arange | Already the project's array library [VERIFIED: pyproject.toml, `python -c import numpy`] |
| dataclasses / types.MappingProxyType | stdlib | immutability | Existing project pattern [VERIFIED: schedule.py] |
| pytest | >=8 | tests | Project standard [VERIFIED: pyproject.toml] |

No new packages: the Package Legitimacy Audit is not applicable (nothing to install).

### Alternatives Considered
| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| zeros + slice assign | `np.concatenate` of per-step pieces | Concatenate makes per-step temporaries and an extra copy; preallocation is simpler and gives exactly one owned buffer |
| One `(n_vars, n)` 2-D array | dict of 1-D arrays | CONTEXT requires "one concatenated array per variable"; 1-D per variable is contiguous per variable (a 2-D row is also contiguous, but the dict maps naturally to the spec). Use dict. |

## Architecture Patterns

### Data flow
```
ExperimentSchedule + LoadedLibrary
   -> validate_schedule(schedule, library.metadata)   -- issues? -> CompileResult(ok=False, issues, None)
   -> library consistency check (waveform keys / lengths) -- issues? -> reject
   -> size cap check (optional)                        -- issue?  -> reject
   -> D-09 scan (None/padding vs min>0 or max<0)       -- issues? -> reject (all collected)
   -> for each trial: counts per step -> offsets -> per-variable np.zeros(total) -> slice copy -> read-only
   -> time axis arange(total)/rate (read-only)
   -> ExecutionPlan(trials=tuple(TrialPlan), schedule, metadata)  -> CompileResult(ok=True, (), plan)
```

### Recommended structure
```
src/perturbation_ui/backend/compiler.py   # new, Qt-free, no I/O imports
tests/test_compiler.py                    # unit tests (synthetic LoadedLibrary)
tests/test_compiler_sample_library.py     # end to end via load_library_zip on examples/sample_library
```
Existing helper `load_library_zip(path)` returns `(result, LoadedLibrary)` [VERIFIED: mock_backend.py line 57]; tests zip `examples/sample_library` into tmp_path as `test_schedule_sample_library.py` does (no committed archives). Alternative: build `LoadedLibrary` + `LibraryMetadata` by hand in a tiny helper for unit tests (fast, no zip).

### Pattern: types
```python
@dataclass(frozen=True, eq=False)       # eq=False: numpy arrays make generated __eq__ ambiguous
class CompiledStep:
    index: int                            # 1-based to match ScheduleIssue numbering? (choose and document)
    duration_s: float
    start: int                            # inclusive sample index within trial
    end: int                              # exclusive
    profiles: Mapping[str, str | None]    # MappingProxyType, manifest order

@dataclass(frozen=True, eq=False)
class TrialPlan:
    index: int
    sample_rate_hz: float
    rest_s: float                         # metadata only (D-03)
    sample_count: int
    time_s: np.ndarray                    # read-only float64
    samples: Mapping[str, np.ndarray]     # MappingProxyType, manifest order, read-only float64
    steps: tuple[CompiledStep, ...]

@dataclass(frozen=True, eq=False)
class ExecutionPlan:
    trials: tuple[TrialPlan, ...]
    variables: tuple[str, ...]            # manifest order
    schedule: ExperimentSchedule          # provenance (D-10)
    metadata: LibraryMetadata

@dataclass(frozen=True)
class CompileResult:
    ok: bool
    issues: tuple[ScheduleIssue, ...]
    plan: ExecutionPlan | None
```
Frozen dataclass arrays: `frozen=True` stops attribute rebinding only; the arrays are protected by `writeable=False`. Wrap per-trial `samples` in `MappingProxyType(dict)` (same trick as `ScheduleStep.__post_init__`). [VERIFIED: schedule.py pattern]

### Build recipe (verified semantics)
```python
def _build_trial(trial, number, library, names) -> TrialPlan:
    rate = library.metadata.sample_rate_hz
    counts = [round(step.duration_s * rate) for step in trial.steps]   # safe: validate_schedule passed
    total = sum(counts)
    buffers = {name: np.zeros(total, dtype=np.float64) for name in names}   # contiguous, owned
    start = 0
    for step, n in zip(trial.steps, counts):
        for name in names:
            profile = step.perturbations[name]
            if profile is not None:
                src = library.waveforms[(name, profile)]
                m = min(n, src.shape[0])
                buffers[name][start:start + m] = src[:m]     # copy into owned buffer; truncation = min()
        start += n
    for arr in buffers.values():
        arr.setflags(write=False)
    time_s = np.arange(total, dtype=np.float64) / rate
    time_s.setflags(write=False)
```
Notes: `np.zeros` is already C-contiguous float64; slice assignment copies values, so the plan never aliases library arrays (D-06). `arange(total)/rate` is exact-as-possible and equals `i / sample_rate_hz` (the project's documented convention, models.py D-20), unlike `arange(0, T, 1/rate)` or `linspace`, which accumulate float error / risk off-by-one lengths. [CITED: numpy docs recommend integer arange then scale for fractional steps]

Plan for padding: zeros come free from `np.zeros`; `None` also free. Do not skip `None` variables in the dict (never omitted).

### Anti-Patterns to Avoid
- `int(duration_s * rate)` or `round()` BEFORE validation: 0.1 s x 1000 Hz = 100.00000000000001 truncates fine but e.g. 0.29 x 100 = 28.999999999999996 would truncate to 28 with `int()`. Always validate first, then `round`.
- `np.arange(0, T, 1/rate)` for the time axis (length can be off by one).
- Keeping a view of `library.waveforms[...]` in the plan (aliasing; library arrays are shared with the UI preview).
- `dataclass(frozen=True)` with default eq on numpy fields: `==` raises "truth value of an array is ambiguous" (use `eq=False`).
- Silently clamping/offsetting for D-09.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Schedule validity | A second validator in the compiler | `validate_schedule` (D-08) | Single source of truth for kinds/messages; no drift |
| Whole-sample rule | New tolerance math | Run `validate_schedule` first, then `round()`; tolerance stays inside `_is_whole_samples` | Never recompute a count the validator rejected |
| Immutability | Custom freeze classes | frozen dataclass + `MappingProxyType` + `setflags(write=False)` | Existing project convention |
| Zero padding/concatenation | Python loops per sample | Preallocated `np.zeros` + slice assign | Fast and exact |

**Shared-tolerance question (private helper):** importing `_is_whole_samples` across modules is unnecessary if the compiler calls `validate_schedule` first (which uses it with `SAMPLE_COUNT_REL_TOL`). If the planner wants a defensive internal assertion, use a post-hoc check `abs(duration_s*rate - n) <= limits.SAMPLE_COUNT_REL_TOL * max(1.0, product)` via `limits.SAMPLE_COUNT_REL_TOL` (public) rather than importing the underscore name. Recommended: no re-check; validation is the guard. [ASSUMED design recommendation]

## Compile-time issue kinds (new)

Define next to the compiler (or append to `schedule.py` kinds list); reuse `ScheduleIssue(kind, message, step, variable, profile, trial)`:
- `ISSUE_ZERO_OUTSIDE_LIMITS = "zero_outside_limits"` (D-09): trial, step, variable set; message e.g. "None contributes 0, but force_x declares a minimum of 2.0" / "zero padding (step is 5 s, profile C is 2 s) would be 0 but ... maximum of -1.0". Triggered when `min_value is not None and min_value > 0` or `max_value is not None and max_value < 0` AND (profile is None OR step samples n > waveform length). A fully-covered profile step (n <= len) never triggers, even with such limits.
- `ISSUE_LIBRARY_INCONSISTENT = "library_inconsistent"`: a `(variable, profile)` the schedule uses has no waveform in `library.waveforms`, or its array is not 1-D of length `metadata.sample_count`. Defensive: `prepare_working_library` and the loader should guarantee this, but a KeyError at compile time would be an unreported crash; reject with an issue instead. Also check all waveform arrays finite? Not needed (Phase 2 validated); skip.
- `ISSUE_PLAN_TOO_LARGE = "plan_too_large"` (optional cap, see Pitfall 4).

Non-finite or zero limits: `min_value`/`max_value` of `0.0` (`min_value == 0` or `max_value == 0`) do NOT make 0.0 invalid (0 is within [0, x] and [x, 0]); the condition is strict `> 0` / `< 0`. Non-finite limits (inf) cannot exclude 0 in the relevant direction except `min=+inf`/`max=-inf`, which the loader should have rejected; if encountered the strict comparison would reject compilation, which is the safe outcome. NaN limits: comparisons are False -> treated as "no restriction"; the loader rejects NaN limits (verify in Phase 2 manifest tests if the planner wants certainty). [ASSUMED: loader rejects non-finite limits - planner should grep `test_library_manifest.py`]

Collect ALL D-09 issues across all trials/steps/variables (consistent with "collect every issue"), then return; do not stop at the first.

## Common Pitfalls

### Pitfall 1: Float sample-count edge cases
**What goes wrong:** `0.1 * 1000 = 100.00000000000001`, `1.1 * 100 = 110.00000000000001`.
**How to avoid:** validation (tolerance 1e-9 relative) decides acceptance; afterwards `round(d*rate)` gives the exact intended integer. Test with durations 0.1@1000, 0.29@100, 1.1@100, 2.675@1000 and assert `sample_count == expected` and boundaries contiguous.

### Pitfall 2: Rejecting vs. rounding an invalid duration
A step of 0.0123 s at 100 Hz is rejected by `validate_schedule` (non_integral_duration); compiler must return that issue and no plan. Test asserts `plan is None` and kind equality.

### Pitfall 3: Aliasing and mutability
Plan arrays must not share memory with `library.waveforms` (`np.shares_memory` False) and must be unwritable (`arr[0] = 1` raises `ValueError: assignment destination is read-only`). Mutating the library array afterwards (copy first in the test if read-only) must not change the plan. Recompile returns a distinct object (`is not`).

### Pitfall 4: Memory for large schedules
Per trial: `variables x samples x 8 B`. Documented library scale (12 variables x 1 kHz x 60 s) = 5.8 MB per trial per full-length trial; a 50-trial protocol of 60 s trials = ~290 MB, plus 50 time axes (~0.5 MB each = 24 MB). Time axis per trial is `8 B x samples`. This is large but plausible; a cap protects against typos (e.g. a 1e6 s step). Duration is only validated finite & >0, so `duration_s=1e9` at 1 kHz would try to allocate 8 TB per variable. **Recommend adding `limits.MAX_PLAN_SAMPLES_BYTES` (name e.g. `MAX_PLAN_BYTES = 1024 * 1024 * 1024`)**, computed before any allocation as `bytes = 8 * (n_variables + 1) * total_samples_over_all_trials`, rejected with `ISSUE_PLAN_TOO_LARGE` stating computed MB and the cap; read as `limits.MAX_PLAN_BYTES` at call time so tests can monkeypatch it (existing convention, limits.py header). Sizing the check must use the validated counts, so run it after `validate_schedule`. The 1 GiB value is [ASSUMED]; discretion area per CONTEXT.
Trial sharing optimisation (duplicate_trial reuses the same frozen Trial): out of scope; keep one TrialPlan per trial.

### Pitfall 5: Variables in step.perturbations vs metadata
`validate_schedule` guarantees every metadata variable is present, none unknown. Iterate `metadata.variables` (manifest order), not `step.perturbations` (dict order = edit order).

### Pitfall 6: Working-library arrays
`prepare_working_library` stores `profile.values` directly without forcing float64 or read-only. Compiler must not assume dtype: slice assignment into the float64 buffer converts, and copying keeps the plan independent. Do not rely on `src.flags`.

### Pitfall 7: Numbering convention
`ScheduleIssue` trial/step are 1-based. Use 1-based `index` in `TrialPlan`/`CompiledStep` for consistency with issue numbering, or 0-based with docs; pick one and test it. Recommend 1-based to match the UI and issue text (Phase 5 will show "Trial 3").

### Pitfall 8: Empty schedule / zero variables
`validate_schedule` rejects no trials / no steps. A library with zero variables (working library "Empty variables are allowed") yields `samples == {}` and a time axis only; compile should still succeed (no division by zero). Add a test.

## Environment Availability

Step 2.6: SKIPPED beyond note: only Python + numpy 2.5.3 (present) and pytest are required; no external tools. [VERIFIED]

## Validation Architecture

### Test Framework
| Property | Value |
|----------|-------|
| Framework | pytest >=8 (+ pytest-qt for UI tests; compiler tests need no Qt) |
| Config file | `pyproject.toml` `[tool.pytest.ini_options]` |
| Quick run command | `python -m pytest tests/test_compiler.py tests/test_compiler_sample_library.py tests/test_architecture.py -q` |
| Full suite command | `python -m pytest -q` |

### Phase Requirements -> Test Map
| Req / Decision | Behavior | Test Type | Automated Command | File Exists? |
|----------------|----------|-----------|-------------------|-------------|
| PERT-06 SC1 | each step contributes exactly `round(d*rate)` samples per variable; one array per variable; common time axis `t[i]=i/rate`, same length as arrays | unit | `python -m pytest tests/test_compiler.py -k "counts or time_axis" -q` | Wave 0 |
| PERT-06 SC2 | profile plays once from 0; zero-pad when longer; truncate when shorter; None = zeros, key present | unit | `-k "pad or truncate or none"` | Wave 0 |
| PERT-06 SC3 | start/end indices contiguous `[start,end)`, per-step `(variable, profile)` metadata; immutability; recompile = new object; no I/O | unit | `-k "boundaries or metadata or immutable or recompile"` | Wave 0 |
| D-01/D-02 | one TrialPlan per trial in order; trial 4 invalid -> `plan is None`, issues for all failing trials | unit | `-k "all_or_nothing or trial_order"` | Wave 0 |
| D-03 | rest never in samples; `rest_s` carried as metadata | unit | `-k rest` | Wave 0 |
| D-04 | variable order = manifest order, identical across trials, independent of step dict order | unit | `-k manifest_order` | Wave 0 |
| D-05 | float edge cases (0.1@1000, 1.1@100, 0.29@100); invalid non-whole duration rejected, not rounded | unit | `-k "float or non_integral"` | Wave 0 |
| D-06 | float64, C-contiguous, `writeable False`, `not np.shares_memory` with library, library mutation does not leak | unit | `-k "readonly or aliasing"` | Wave 0 |
| D-08 | each `validate_schedule` issue kind passes through unchanged (no_library n/a: library required; no_trials, no_steps, bad/non_integral duration, unknown profile/variable, missing variable) | unit | `-k validate_passthrough` | Wave 0 |
| D-09 | None with `min>0` rejected; padding with `max<0` rejected; truncated/exact-fit with such limits OK; limit 0.0 OK; issue carries trial/step/variable; all collected | unit | `-k limits` | Wave 0 |
| D-10 | plan.schedule is the schedule object, plan.metadata is the metadata | unit | `-k provenance` | Wave 0 |
| D-11/D-12 | compiler.py has no Qt/ROS/file-I/O imports; covered by backend Qt-free guard | architecture | `python -m pytest tests/test_architecture.py -q` | Exists (test_backend_package_is_qt_free auto-covers new module) |
| D-13 | `BackendInterface` unchanged (no new method) | unit | existing interface tests + `grep` check | Exists |
| Cap (if added) | oversized plan rejected before allocation (monkeypatch `limits.MAX_PLAN_BYTES`) | unit | `-k too_large` | Wave 0 |
| Sample library e2e | 100 Hz, 2.0 s; steps [5.0 s force_x=C, 1.0 s force_x=C] -> 600 samples; `[0,200)==C`, `[200,500)==0`, `[500,600)==C[:100]`; boundaries [0,500),[500,600); other variables 600 zeros; elbow_torque (min -15, max 15) fine | integration | `python -m pytest tests/test_compiler_sample_library.py -q` | Wave 0 |

SCHED-07 equivalence: a 1-step quick check and a 50-step protocol use the same function (parametrized test).

### Sampling Rate
- **Per task commit:** quick command above (< 5 s, no Qt).
- **Per wave merge / phase gate:** `python -m pytest -q` green.

### Wave 0 Gaps
- [ ] `tests/test_compiler.py` - new, covers PERT-06 and D-01..D-10 with a hand-built `LoadedLibrary` helper (small rate e.g. 10 Hz).
- [ ] `tests/test_compiler_sample_library.py` - new, end-to-end over `examples/sample_library` via `load_library_zip` (zip into tmp_path).
- [ ] Optional addition to `tests/test_architecture.py`: AST check that `backend/compiler.py` imports none of `open/pathlib/zipfile/csv/yaml/perturbation_ui.widgets/mock_backend/selection` (extends the existing guard style; the Qt-free test already covers it automatically). Beware the existing `test_mock_backend_imported_only_by_composition_root` and `test_selection_model_imported_only_by_perturbations_tab`: the compiler must not import either.
No framework install needed.

## Security Domain

Security enforcement applies minimally: no network, auth, or untrusted parsing in this phase.

| ASVS Category | Applies | Standard Control |
|---------------|---------|-----------------|
| V5 Input Validation | yes | `validate_schedule` + library-consistency + size cap before allocation (resource exhaustion from huge durations) |
| V2/V3/V4/V6 | no | - |

| Pattern | STRIDE | Mitigation |
|---------|--------|------------|
| Huge duration -> memory exhaustion | Denial of service | `MAX_PLAN_BYTES` check before `np.zeros` |
| Plan mutated after arming | Tampering | read-only arrays, frozen dataclasses, copies |
| Silent limit violation via padding | Safety | D-09 rejection (hardware-safety rule: never bypass limits) |

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | 1 GiB is a reasonable `MAX_PLAN_BYTES` default | Pitfall 4 | Cap too low blocks legitimate long protocols, or too high allows heavy allocations; easy to tune |
| A2 | Loader rejects non-finite/NaN min/max limits | D-09 section | A NaN limit would silently disable the D-09 check; planner should grep Phase 2 manifest tests |
| A3 | No re-check of the whole-sample rule is needed after `validate_schedule` | Don't Hand-Roll | If validate_schedule's rule changes, `round()` could mask a bad count; mitigated by tests on edge cases |
| A4 | 1-based plan indices to match issue numbering | Pitfall 7 | Cosmetic; Phase 5 consumers must know the convention |

## Open Questions (RESOLVED)

1. **Where do the new `ISSUE_*` kinds live?** Recommendation: in `compiler.py` (keeps `schedule.py` unchanged); `ScheduleIssue` imported from `schedule`. RESOLVED: adopted in 04-02 (kinds defined in `compiler.py`).
2. **Library consistency check scope:** recommend checking only the `(variable, profile)` pairs the schedule actually uses plus `sample_count` match, to avoid O(all waveforms) cost; cheap either way. RESOLVED: adopted in 04-02 (only the used pairs plus `sample_count` are checked).

## Sources

### Primary (HIGH confidence)
- Codebase: `src/perturbation_ui/backend/schedule.py`, `library/models.py`, `library/limits.py`, `mock_backend.py`, `generator/working.py`, `tests/test_architecture.py`, `tests/test_schedule_sample_library.py`, `examples/sample_library/manifest.yaml`, `pyproject.toml`, `.planning/config.json`
- Local runtime: numpy 2.5.3

### Secondary (MEDIUM)
- numpy semantics for `zeros`/`setflags`/slice assignment/`arange` (training knowledge, consistent with project's existing read-only array usage) - [ASSUMED, low-risk; verify with the aliasing/readonly tests]

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH (no new dependencies)
- Architecture: HIGH (follows locked decisions and existing patterns)
- Pitfalls: HIGH for float/aliasing; MEDIUM for cap default and loader-limit assumption

**Research date:** 2026-10-07
**Valid until:** 2026-11-07
