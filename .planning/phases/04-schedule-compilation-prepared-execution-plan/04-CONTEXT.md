# Phase 4: Schedule Compilation → Prepared Execution Plan - Context

**Gathered:** 2026-10-07
**Status:** Ready for planning
**Source:** User delegated all gray areas ("you do it corresponding to the current structure"). Every decision below follows the existing code and the Phase 3.1/3.2 decisions.

<domain>
## Phase Boundary

A Qt-free backend compiler turns a valid `ExperimentSchedule` and the loaded library's in-memory waveforms into one immutable execution plan. This plan is the "prepared perturbation buffer" from the CLAUDE.md architecture: the last object before the real-time boundary. Phase 5's state machine and Schedule Executor arm it and run it.

In scope: the compiler, the plan data types, compile-time issues, and tests (including the sample library end to end).
Out of scope: arming, the rest countdown, running, recording, ABORT, any UI change, ROS 2 (all Phase 5 or later).

</domain>

<decisions>
## Implementation Decisions

### Plan shape follows the Trial structure
- **D-01:** The compile unit is the **Trial**, as `backend/schedule.py` already states. Each trial compiles to its own `TrialPlan`: a time axis starting at 0, one concatenated sample array per variable, step boundaries, and per-step `(variable, profile)` metadata. The `ExecutionPlan` is an ordered tuple of `TrialPlan`s, one per schedule trial, in schedule order. This matches 3.1 D-25: arm before every trial, one recording per trial.
- **D-02:** The **whole schedule compiles up front, all or nothing.** If any trial fails, no plan is produced and every issue is returned. A researcher never finds out mid-session that trial 4 cannot run. ROADMAP's "one immutable plan" is the `ExecutionPlan`; PERT-06's criteria apply to each `TrialPlan`.
- **D-03:** **Rest is never compiled into samples** (3.1 D-25, `schedule.py`). `TrialPlan` carries the trial's `rest_s` as metadata only; Phase 5's executor counts it down after arming.

### Sample arrays and time axis
- **D-04:** Variable order is **manifest order** (`LibraryMetadata.variables`), the same in every trial. Variables are discovered from metadata, never hard-coded.
- **D-05:** Each step contributes exactly `duration_s × sample_rate_hz` samples per variable. The count is derived with the same whole-sample rule as `_is_whole_samples` (shared tolerance `limits.SAMPLE_COUNT_REL_TOL`), never by rounding an invalid value. Within a step (3.1 D-16), a profile plays once from sample 0, zero-padded if the step is longer and truncated if shorter. None gives all zeros and is never omitted. Step boundaries are not ramped or blended (3.1 D-17).
- **D-06:** Arrays are contiguous `float64`, owned by the plan (copies, never views of library arrays) and **read-only** (`writeable=False`), the same convention as `LoadedLibrary.waveforms`. Replacing or clearing the library cannot change a compiled plan. The time axis is `arange(n) / sample_rate_hz`, also read-only.
- **D-07:** Step boundaries are recorded as `[start, end)` sample indices within the trial, with each step's duration and its `(variable → profile | None)` mapping.

### Validity and limits — reject, never repair
- **D-08:** The compiler **re-runs `validate_schedule`** against the library it compiles from and refuses to compile if any issue exists. It returns those same `ScheduleIssue`s, never a partial plan.
- **D-09:** **Zero vs declared limits:** None and zero-padding emit 0.0. If a variable declares `min_value > 0` or `max_value < 0` and the compiled array would contain a 0 from None or padding, compilation is **rejected** with a specific issue (trial, step, variable, reason). Nothing is clamped or offset. Waveform samples themselves are already limit-checked at load (Phase 2), and truncation only removes samples.

### Provenance and immutability
- **D-10:** The plan records what it came from: the `ExperimentSchedule` object and the `LibraryMetadata` (source name, version, sample rate). Frozen dataclasses throughout. Recompiling always builds a new object. Deciding *when* a plan is stale or must be recompiled (e.g. at arm) is Phase 5's job; Phase 4 only makes this possible.
- **D-11:** **No I/O**: the compiler takes the already-loaded waveforms and never touches files, the archive or CSV parsing (3.1 D-18).

### Placement and visibility
- **D-12:** **Backend-only.** The new Qt-free module goes under `src/perturbation_ui/backend/` (e.g. `compiler.py`) and takes the schedule plus the backend-private `LoadedLibrary`. The architecture guard (`tests/test_architecture.py`) must cover it (no Qt, no ROS 2).
- **D-13:** **No UI changes and no new array-returning `BackendInterface` method** in Phase 4. `LoadedLibrary` stays backend-private, and Phase 5 wires compile and arm through the backend. The Schedule tab keeps showing validation as it does now.

### Claude's Discretion
- Exact type and module names (`ExecutionPlan`, `TrialPlan`, `CompiledStep`, compile result vs. exception style). Match the existing `LibraryLoadResult` / `ScheduleIssue` result-plus-issues pattern.
- Whether to add a named memory or sample-count cap in `backend/library/limits.py`. If added, it rejects with a specific issue and never truncates.
- Internal helpers, test layout, and whether the issue for D-09 gets a new `ISSUE_*` kind.

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Requirements and roadmap
- `.planning/REQUIREMENTS.md`: PERT-06 (this phase); SCHED-07, SCHED-09, STATE-02..06 (Phase 5 consumers of the plan)
- `.planning/ROADMAP.md`: Phase 4 goal and success criteria 1–3
- `CLAUDE.md`: architecture boundary (prepared perturbation buffer before the real-time boundary) and real-time rules

### Prior decisions
- `.planning/phases/03.1-experiment-schedule-schedule-tab/03.1-CONTEXT.md`: D-12 (whole samples, reject never round), D-13 (no auto-repair), D-16 (play once, pad/truncate, None = zeros), D-17 (no ramps), D-18 (no file I/O in execution), D-21..D-25 (Trial level; rest not compiled; arm per trial)
- `.planning/phases/02-setup-tab-library-loading-validation/02-CONTEXT.md`: D-20a (non-integral sample counts rejected); declared min/max enforcement

### Code
- `src/perturbation_ui/backend/schedule.py`: `ExperimentSchedule`, `Trial`, `ScheduleStep`, `validate_schedule`, `_is_whole_samples`, `ScheduleIssue`
- `src/perturbation_ui/backend/library/models.py`: `LoadedLibrary` (read-only float64 waveforms keyed by `(variable, profile)`), `LibraryMetadata`, `VariableInfo`
- `src/perturbation_ui/backend/library/limits.py`: `SAMPLE_COUNT_REL_TOL` and named caps
- `src/perturbation_ui/backend/mock_backend.py`: holds `_library`, which Phase 5 will compile from
- `tests/test_architecture.py`: AST guard the new module must pass

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- `validate_schedule` / `validate_trial`: the compile precondition (D-08); issue formatting already gives trial, step and variable.
- `_is_whole_samples` with `SAMPLE_COUNT_REL_TOL`: the exact sample-count rule to reuse (D-05).
- `LoadedLibrary.waveforms`: in-memory source arrays of length `metadata.sample_count`.
- `examples/sample_library/` (100 Hz, 2.0 s): the end-to-end fixture. A 5.0 s step on C means C once, then 3 s of zeros; a 1.0 s step means the first half of C.

### Established Patterns
- Frozen dataclasses, `MappingProxyType` mappings, and tuples for immutability; edit helpers return new objects.
- Result objects carry `ok` + `issues`, and nothing is repaired (LIB-08, 3.1 D-13).
- Read-only numpy arrays for anything shared out of the backend.

### Integration Points
- Phase 5's Schedule Executor (in the backend) consumes the `ExecutionPlan`; MockBackend is where `_library` and the schedule meet.
- The architecture guard extends automatically to new backend modules.

</code_context>

<specifics>
## Specific Ideas

- Sample library check: one trial with steps [5.0 s force_x=C, 1.0 s force_x=C] gives 600 samples for force_x: samples 0–199 equal C, 200–499 are 0, 500–599 equal C[0:100]. Step boundaries are [0, 500) and [500, 600). Every variable left at None is 600 zeros.
- A 1-step quick check and a 50-step protocol go through the same compiler (SCHED-07).

</specifics>

<deferred>
## Deferred Ideas

- When to (re)compile and how a plan is detected as stale relative to the current schedule or library: Phase 5 (arming).
- A visible "compiled plan" summary or preview in the Schedule tab: not in this phase's scope; revisit if Phase 5 needs it.
- Step-boundary ramps or blending (3.1 D-17): still deferred until user feedback.
- ABORT behaviour across the remaining trials: Phase 5 discussion (3.1 D-25).

</deferred>

---

*Phase: 04-schedule-compilation-prepared-execution-plan*
*Context gathered: 2026-10-07 (decisions delegated to Claude)*
