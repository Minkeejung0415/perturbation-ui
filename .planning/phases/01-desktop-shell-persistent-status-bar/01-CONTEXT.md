# Phase 1: Desktop Shell & Persistent Status Bar - Context

**Gathered:** 2026-09-24
**Status:** Ready for planning

<domain>
## Phase Boundary

The real 5-tab desktop shell exists — Setup, Perturbations, Live Monitor, Safety, Results — with a persistent status area visible across all tabs, and everything is built against the abstract backend interface from the very first widget. Later phases fill this shell in; nothing built here gets thrown away or replaced with a "real" version. No library loading, no perturbation logic, no state machine wiring in this phase — those are Phases 2–5.

</domain>

<decisions>
## Implementation Decisions

### Status Bar Layout & ABORT
- **D-01:** Persistent status area is a custom top banner widget, positioned above the tab bar (not Qt's native bottom `QStatusBar`) — outside the `QTabWidget` so it stays visible and unchanged regardless of active tab. Chosen for visual prominence of a safety-relevant control, matching the pattern seen in lab-control Qt apps (navigation/status strip separate from workspace content).
- **D-02:** ABORT button is present and visibly placed in the status banner from Phase 1, but disabled/greyed out — it does not become functional until Phase 5 wires the real state machine. Layout must not need to change when Phase 5 enables it.
- **D-03:** State fields (hardware, controller, recording, experiment) use plain, honest enum-style text in v1's stub state — e.g. `Hardware: N/A (mock)`, `Experiment: IDLE` — no invented friendly copy. Per research: lab-safety software should avoid alarming or ambiguous labels for software-only controls (e.g. never label a software abort as "E-STOP").
- **D-04:** Trial number field shows a blank/dash placeholder (`Trial: —`) in v1, since no trials can run until Phase 5 exists.

### Placeholder Tab Content
- **D-05:** Live Monitor, Safety, and Results tabs each show a centered "coming in a later phase" message naming what the tab will eventually do (e.g. "Live Monitor — real-time signal graphs (planned)"). No skeleton/mockup layouts in v1 — just enough to signal the tab is intentional, not broken.
- **D-06:** Placeholder copy is purely descriptive — it does not reference specific phase numbers or "v2", to avoid the message going stale if the roadmap shifts.

### Default/Initial Tab
- **D-07:** App launches with the **Setup** tab active — nothing else is usable until a library is loaded there (Phase 2).

### Window Identity
- **D-08:** Window title is **"ExpMaster"** (user-specified).
- **D-09:** Window is resizable with a sensible default size (~1280×800) — not fixed-size — so it works across different lab workstation monitors.

### Claude's Discretion
- Exact visual styling (colors, spacing, exact chip layout within the status banner) beyond "top banner, prominent ABORT, plain enum text" is left to implementation.
- Exact wording of the three placeholder tab messages, as long as each is descriptive and names the tab's eventual purpose.

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Project-level
- `.planning/PROJECT.md` — architecture boundary, abstract backend interface requirement, real-time rules
- `.planning/REQUIREMENTS.md` — UISH-01, UISH-02, UISH-03 (this phase's requirements)
- `.planning/ROADMAP.md` — Phase 1 goal and success criteria
- `CLAUDE.md` (project root) — architecture boundary diagram, real-time rules, tech direction (Python + PySide6 + pyqtgraph, abstract interface first)

No external specs/ADRs — requirements fully captured in decisions above.

</canonical_refs>

<code_context>
## Existing Code Insights

Greenfield project — no source code exists yet (repo contains only planning docs, `CLAUDE.md`, `AGENTS.md`, `README.md`). No reusable assets, established patterns, or integration points to note. This phase establishes the first patterns (shell structure, abstract backend interface shape) that later phases will follow.

</code_context>

<specifics>
## Specific Ideas

- Status banner should read as a genuine safety-relevant strip (prominent ABORT, color-coded-capable state chips), not a decorative header — modeled loosely on lab-instrument-control Qt app conventions (navigation/status strip kept separate from the tabbed workspace).
- Window title: "ExpMaster".

</specifics>

<deferred>
## Deferred Ideas

None — discussion stayed within phase scope.

</deferred>

---

*Phase: 1-Desktop Shell & Persistent Status Bar*
*Context gathered: 2026-09-24*
