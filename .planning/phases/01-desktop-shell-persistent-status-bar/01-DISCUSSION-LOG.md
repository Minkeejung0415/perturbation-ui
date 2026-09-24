# Phase 1: Desktop Shell & Persistent Status Bar - Discussion Log

> **Audit trail only.** Do not use as input to planning, research, or execution agents.
> Decisions are captured in CONTEXT.md — this log preserves the alternatives considered.

**Date:** 2026-09-24
**Phase:** 1-Desktop Shell & Persistent Status Bar
**Areas discussed:** Status bar layout & ABORT, Placeholder tab content, Default/initial tab, Window identity

---

## Status Bar Layout & ABORT

| Option | Description | Selected |
|--------|-------------|----------|
| Top banner | Custom widget above the tab bar, always visible; room for state chips + prominent ABORT | ✓ |
| Bottom native status bar | Qt's built-in QMainWindow status bar; simpler but thinner/less prominent | |
| You decide | Claude picks based on PySide6 lab-control idioms | |

**User's choice:** Top banner (Recommended)
**Notes:** Grounded by a web search on lab-instrument-control Qt/PySide6 UI patterns — professional lab-safety software keeps a persistent status/navigation strip separate from the tabbed workspace and avoids alarming/ambiguous labels for software-only controls (e.g. never "E-STOP" for a non-physical abort).

| Option | Description | Selected |
|--------|-------------|----------|
| Visible but disabled | ABORT always present, greyed out until Phase 5 | ✓ |
| Hidden until Phase 5 | No ABORT shown until real state machine exists | |

**User's choice:** Visible but disabled (Recommended)

| Option | Description | Selected |
|--------|-------------|----------|
| Plain enum text | e.g. "Hardware: N/A (mock)", "Experiment: IDLE" — honest, no invented copy | ✓ |
| Friendlier labels | Human phrases like "No hardware connected" | |

**User's choice:** Plain enum text (Recommended)

| Option | Description | Selected |
|--------|-------------|----------|
| Blank/dash placeholder | "Trial: —" until Phase 5 | ✓ |
| Static "Trial 0" | Placeholder count of 0 | |

**User's choice:** Blank/dash placeholder (Recommended)

---

## Placeholder Tab Content

| Option | Description | Selected |
|--------|-------------|----------|
| "Coming in a later phase" message | Centered text naming the tab's eventual purpose | ✓ |
| Empty skeleton layout | Lay out future structure with no data | |
| You decide | Claude picks a consistent pattern | |

**User's choice:** "Coming in a later phase" message (Recommended)

| Option | Description | Selected |
|--------|-------------|----------|
| Just descriptive | No timing/version references, avoids staleness | ✓ |
| Reference the phase/version | More informative now, risks going stale | |

**User's choice:** Just descriptive (Recommended)

---

## Default/Initial Tab

| Option | Description | Selected |
|--------|-------------|----------|
| Setup | Nothing else usable until a library is loaded | ✓ |
| Perturbations | Starts where researchers spend most time, but unusable first | |

**User's choice:** Setup (Recommended)

---

## Window Identity

| Option | Description | Selected |
|--------|-------------|----------|
| Full name | "Perturbation Experiment Control Platform" | |
| Short working name | User specifies exact wording | ✓ |

**User's choice:** "ExpMaster" (custom, via free text)

| Option | Description | Selected |
|--------|-------------|----------|
| Resizable, sensible default | ~1280x800 default, freely resizable/maximizable | ✓ |
| Fixed size | Locked dimensions | |

**User's choice:** Resizable, sensible default (Recommended)

---

## Claude's Discretion

- Exact visual styling of the status banner (colors, spacing, chip layout) beyond "top banner, prominent ABORT, plain enum text."
- Exact wording of the three placeholder tab messages, as long as each is descriptive and names the tab's eventual purpose.

## Deferred Ideas

None — discussion stayed within phase scope.
