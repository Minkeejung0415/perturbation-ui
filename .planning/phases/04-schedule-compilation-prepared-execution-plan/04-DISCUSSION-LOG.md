# Phase 4: Schedule Compilation → Prepared Execution Plan - Discussion Log

> **Audit trail only.** Do not use as input to planning, research, or execution agents.
> Decisions are captured in CONTEXT.md — this log preserves the alternatives considered.

**Date:** 2026-10-07
**Phase:** 04-schedule-compilation-prepared-execution-plan
**Areas discussed:** Trial shape of the plan, Rest time in the plan, Zero vs declared limits, Visibility & staleness

---

The user asked whether a scheduler already existed. Claude explained that Phase 3.1 built the schedule editor/model and that Phase 4 compiles it into sample arrays. The user then delegated every area: "you do it corresponding to the current structure". Claude chose the options below to match the existing code and prior decisions.

## Trial shape of the plan

| Option | Description | Selected |
|--------|-------------|----------|
| One ExecutionPlan of per-trial TrialPlans, compiled up front | Matches `schedule.py` ("Phase 4 compiles each trial's steps on its own") and per-trial arming/recording | ✓ |
| One flat plan across the whole schedule | Contradicts per-trial arming and recording (3.1 D-25) | |
| Compile each trial lazily at arm time | Errors in later trials would surface mid-session | |

**Choice (delegated):** Per-trial TrialPlans in one ExecutionPlan, compiled all or nothing.

## Rest time in the plan

| Option | Description | Selected |
|--------|-------------|----------|
| Metadata only (`rest_s`); executor counts down | Already stated in `schedule.py` / 3.1 D-25 | ✓ |
| Zero samples before each trial | Contradicts D-25 (rest runs after arming, before the trial) | |

**Choice (delegated):** Metadata only.

## Zero vs declared limits

| Option | Description | Selected |
|--------|-------------|----------|
| Reject at compile with a specific issue | Consistent with reject-never-repair (LIB-08, 3.1 D-13) | ✓ |
| Allow zeros regardless of limits | Would emit out-of-range values toward hardware later | |
| Clamp/offset to the nearest limit | Silent repair; banned | |

**Choice (delegated):** Reject.

## Visibility & staleness

| Option | Description | Selected |
|--------|-------------|----------|
| Backend-only; plan records its source schedule + library metadata; Phase 5 decides when to recompile | No UI or scope growth; `LoadedLibrary` stays backend-private | ✓ |
| Add a compiled-plan summary to the Schedule tab | New UI capability, not in the Phase 4 criteria | |

**Choice (delegated):** Backend-only.

## Claude's Discretion

- Type and module names, result-vs-exception style (follow the `LibraryLoadResult` pattern), an optional named sample-count cap, test layout.

## Deferred Ideas

- When to recompile and how to detect staleness: Phase 5.
- Compiled-plan summary in the UI: revisit if Phase 5 needs it.
- Step-boundary ramps (3.1 D-17); ABORT across the remaining trials (Phase 5).
