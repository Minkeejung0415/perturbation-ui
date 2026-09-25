# Phase 2: Setup Tab — Library Loading & Validation - Discussion Log

> **Audit trail only.** Do not use as input to planning, research, or execution agents.
> Decisions are captured in CONTEXT.md — this log preserves the alternatives considered.

**Date:** 2026-09-25
**Phase:** 2-Setup Tab — Library Loading & Validation
**Areas discussed:** Session fields, Library pick & load UX, Error presentation, Success display, Connection status on Setup

---

## Session fields

| Option | Description | Selected |
|--------|-------------|----------|
| Minimal session fields | Session ID required; name/notes optional; no demographics | ✓ |
| Rich demographics | Participant demographics and experiment-specific fields now | |
| You decide | Leave field set to implementer | |

**User's choice:** Minimal — Session ID (required), Researcher/operator name (optional), Notes (optional). Library path is not session metadata. Future participant ID = generic Subject ID, not PII.
**Notes:** Keep Phase 2 configuration minimal; defer demographics.

---

## Library pick & load UX

| Option | Description | Selected |
|--------|-------------|----------|
| Browse + Load button | Browse Folder, read-only path, explicit Load & Validate | ✓ |
| Auto-load on select | Load immediately when folder chosen | |
| Editable path only | Manual path typing without browse | |

**User's choice:** Browse Folder → read-only path → Load & Validate (no auto-load). Replace Library after success; Reload/Validate Again if useful. Remember-last-path deferred unless free.
**Notes:** Makes loading explicit and avoids accidental loads.

---

## Error presentation

| Option | Description | Selected |
|--------|-------------|----------|
| Inline panel full list | INVALID + all violations with file/variable/profile context | ✓ |
| Modal first error | Modal showing only the first failure | |
| You decide | Leave presentation to implementer | |

**User's choice:** Inline validation panel; full violation list; never silently repair. Modal only for unexpected app-level failures.
**Notes:** Provided concrete example layout with ✕ per issue.

---

## Success display

| Option | Description | Selected |
|--------|-------------|----------|
| Summary + table | Compact summary then Variable/Unit/Profiles/Samples/File table | ✓ |
| Tree | Hierarchical tree of variables/profiles | |
| Summary only | Counts without per-variable table | |

**User's choice:** Summary (Valid, variable/profile counts, rate, duration, sample count) + scan-friendly table. Profiles from metadata — do not hardcode A–F.
**Notes:** Prefer table over tree because data is regular.

---

## Connection status on Setup

| Option | Description | Selected |
|--------|-------------|----------|
| Strip only + Library Status | No duplicate connection UI; Library Status NOT LOADED/VALIDATING/VALID/INVALID | ✓ |
| Duplicate connection on Setup | Mirror hardware/backend connection chips in Setup | |
| You decide | Leave to implementer | |

**User's choice:** Persistent status strip remains SoT for connection. Setup focuses on Library Status. SETUP-02 interpreted as strip visibility on Setup tab.
**Notes:** Phase 2 focuses on library/session config, not duplicating global system status.

---

## Claude's Discretion

- Exact Setup tab layout/spacing
- Reload control shape (separate vs combined with Load)
- Violation list / summary visual styling
- BackendInterface extension shape for load/validate (must keep Protocol + architecture guard)
- Injecting backend into SetupTab via MainWindow (Phase 1 pattern)

## Deferred Ideas

- Remember last library path
- Generic Participant/Subject ID later
- Zip package format (later loader generalization)
- Phases 3–5 selection, buffer, state machine
