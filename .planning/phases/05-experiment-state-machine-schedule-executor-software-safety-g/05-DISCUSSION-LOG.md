# Phase 5: Experiment State Machine, Schedule Executor & Software Safety Gating - Discussion Log

> **Audit trail only.** Do not use as input to planning, research, or execution agents.
> Decisions are captured in CONTEXT.md — this log preserves the alternatives considered.

**Date:** 2026-10-09
**Phase:** 05-experiment-state-machine-schedule-executor-software-safety-g
**Areas discussed:** Arm / run controls, Trial sequencing, ABORT & ERROR, Mock run & recording

The user selected all four areas. They answered the Arm / run controls questions one at a time. When the Trial sequencing questions came up, they asked to clarify, then said: "auto run the discuss phase as the recommandation for all the choices". The remaining areas were resolved with the recommended option, and each one is marked `[auto]` below.

---

## Arm / run controls

| Option | Description | Selected |
|--------|-------------|----------|
| Schedule tab run bar | Run strip on the Schedule tab; the banner keeps state + trial # + ABORT | ✓ |
| Status banner | ARM next to ABORT in the banner | |
| Both | Schedule tab plus a compact banner ARM | |

| Option | Description | Selected |
|--------|-------------|----------|
| Disarm returns to READY | Cancels the countdown; nothing is recorded | ✓ |
| Only ABORT | Once armed, ABORT is the only way out | |

| Option | Description | Selected |
|--------|-------------|----------|
| Text + progress bar | Trial/step/time text, progress bar, countdown, row highlight | ✓ |
| Minimal | Banner + countdown only | |
| Live waveform cursor | Overlaps the deferred Live Monitor | |

| Option | Description | Selected |
|--------|-------------|----------|
| Compile at every ARM | Recompile per arm; a stale plan can't happen | ✓ |
| Compile once at session start | Freeze one plan; lock for the whole session | |
| You decide | | |

**User's choice:** the recommended option for all four.

---

## Trial sequencing `[auto]`

- [auto] Q: "After a trial finishes, what does the state machine do?" → Selected: "COMPLETE, then 'Ready for next'" (alternatives: straight back to READY; COMPLETE only at the end)
- [auto] Q: "Which trial does 'Arm' arm?" → Selected: "Next in order, can redo" (alternatives: strictly in order; any trial freely)
- [auto] Q: "Can the schedule be edited between trials?" → Selected: "Yes, locked only ARMED/RUNNING" (alternative: locked for the whole session)
- [auto] Q: "What does 'session' mean / how do you start over?" → Selected: "Reset Session button" (alternative: no explicit session)

## ABORT & ERROR `[auto]`

- [auto] Q: "ABORT scope?" → Selected: "Current trial only; session continues" (alternative: end the whole session)
- [auto] Q: "ABORT during the rest countdown?" → Selected: "Allowed (ARMED + RUNNING); Disarm is the gentle cancel" (alternative: RUNNING only)
- [auto] Q: "Confirm ABORT?" → Selected: "Instant, no confirmation; output zeroed" (alternative: confirmation dialog)
- [auto] Q: "Leaving ABORTED/ERROR?" → Selected: "Latched; Acknowledge → READY (or IDLE without a valid library)" (alternative: auto-return to READY)
- [auto] Q: "What triggers ERROR?" → Selected: "Run-time faults only; invalid library = IDLE, compile failure = arm refused" (alternative: library or compile problems also → ERROR)

## Mock run & recording `[auto]`

- [auto] Q: "Simulated timing?" → Selected: "Real time in the app, injectable clock for fast tests" (alternatives: accelerated; configurable speed)
- [auto] Q: "How is ERROR reached in the mock?" → Selected: "Test/dev fault-injection hook only, never in the researcher UI" (alternative: a visible 'simulate fault' button)
- [auto] Q: "What is a recording in v1?" → Selected: "In-memory TrialRecord per attempt; no files" (alternative: write a file per trial)

## Claude's Discretion

- Names and modules for the state machine, executor, session and records, plus the new BackendInterface methods
- How state changes reach the UI (signal, callback or tick refresh)
- Run strip layout and copy (through UI-SPEC)
- Tick interval and the time-to-sample mapping

## Deferred Ideas

- Recordings written to disk and export (RES-01/02)
- Live playhead or plots (MON-01..04)
- Pause/resume, and skipping the rest countdown
- Step-boundary ramps (3.1 D-17); threaded library loading (WR-04)
