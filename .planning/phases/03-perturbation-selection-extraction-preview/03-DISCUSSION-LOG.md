# Phase 3: Perturbation Selection, Extraction & Preview - Discussion Log

> **Audit trail only.** Do not use as input to planning, research, or execution agents.
> Decisions are captured in CONTEXT.md. This log preserves the alternatives that were considered.

**Date:** 2026-10-01
**Phase:** 03-perturbation-selection-extraction-preview
**Areas discussed:** Selector & row layout, Detail preview behavior, Library change & empty state, Metadata & 'None' display

**Lead-in decision:** When `/gsd:plan-phase 3` found no CONTEXT.md, the user chose **"Run discuss-phase first"**. The other options were "Continue without context" and "Continue, skip context + UI". The UI-SPEC (`/gsd:ui-phase 3`) comes before planning.

---

## Selector & row layout

**Profile picker control per variable row**

| Option | Description | Selected |
|--------|-------------|----------|
| Button strip (Recommended) | Exclusive toggle buttons per row: [None] [A] … [F]; all options visible at a glance, one click to change | |
| Dropdown (combo box) | Compact QComboBox per row; smallest footprint, scales to many profiles, less scannable, two clicks | ✓ |
| You decide | Claude picks | |

**Initial selection when a library becomes VALID**

| Option | Description | Selected |
|--------|-------------|----------|
| None for all (Recommended) | Nothing perturbed until a deliberate choice; safest default | ✓ |
| First profile (A) | Pre-select the first available profile per variable | |

**Presenting profiles a variable lacks (e.g. elbow_torque = A, C, D)**

| Option | Description | Selected |
|--------|-------------|----------|
| Show only its profiles (Recommended) | Row offers only None, A, C, D | ✓ |
| Full set, unavailable greyed | Every row shows None and A–F, with missing ones disabled | |

**Row contents**

| Option | Description | Selected |
|--------|-------------|----------|
| Name · unit · selector · mini-plot (Recommended) | Compact row; click the row to drive the detail plot | ✓ |
| Add limits column | Also show declared min/max per row | |
| You decide | Claude chooses in the UI-SPEC | |

**User's choice:** Dropdown; None for all; only the variable's own profiles; name · unit · selector · mini-plot.
**Notes:** The user deliberately chose the dropdown over the recommended button strip.

---

## Detail preview behavior

**Which variable drives the large detail preview**

| Option | Description | Selected |
|--------|-------------|----------|
| Focused row (Recommended) | Clicking a row or changing its dropdown focuses it; first variable focused on load | ✓ |
| Always last-changed | Detail follows the most recently changed dropdown | |
| Overlay all selected | Overlay every non-None variable on one axis | |

**Detail plot interactivity**

| Option | Description | Selected |
|--------|-------------|----------|
| Zoom/pan + reset (Recommended) | pyqtgraph zoom/pan with reset view; mini-plots static | ✓ |
| Static | No interaction, always auto-ranged | |
| Static + hover readout | Crosshair shows t and value | |

**Show declared min/max limits on the detail plot**

| Option | Description | Selected |
|--------|-------------|----------|
| Yes, as dashed lines (Recommended) | Only when declared; never inferred | ✓ |
| No | Waveform only | |

**Mini-plot y-axis scaling**

| Option | Description | Selected |
|--------|-------------|----------|
| Per-row auto-range (Recommended) | Each sparkline fills its own box | ✓ |
| Shared per unit | Same-unit rows share a y-range | |
| Declared limits when present | Scale to min/max, else auto-range | |

**User's choice:** All recommended options.

---

## Library change & empty state

**Selections when Setup replaces, reloads, or clears the library**

| Option | Description | Selected |
|--------|-------------|----------|
| Reset all to None (Recommended) | Any library change resets selections and refocuses the first variable | ✓ |
| Keep where still valid | Keep (variable, profile) choices that still exist | |
| Keep on Reload only | Reload keeps, Replace/Clear resets | |

**Perturbations tab before any library is VALID**

| Option | Description | Selected |
|--------|-------------|----------|
| Message + Setup hint (Recommended) | Clickable tab with a centered "load a valid library in Setup" message | ✓ |
| Disable the tab | Greyed out until VALID | |
| Empty table + banner | Table skeleton with an explanatory banner | |

**Library goes from VALID to INVALID or NOT LOADED while the tab is open**

| Option | Description | Selected |
|--------|-------------|----------|
| Switch to empty state (Recommended) | Remove the table and plots at once and discard selections | ✓ |
| Keep showing, mark stale | Grey out the last table with a banner | |

**User's choice:** All recommended options.

---

## Metadata & 'None' display

**Where unit, sample rate and duration appear**

| Option | Description | Selected |
|--------|-------------|----------|
| Detail header + unit per row (Recommended) | Full metadata in the detail header; rows show the unit | ✓ |
| Detail header only | Rows show name, selector and mini-plot only | |
| Everywhere | Every row repeats unit, rate and duration | |

**Preview for None**

| Option | Description | Selected |
|--------|-------------|----------|
| Empty plot + 'No perturbation' (Recommended) | Cleared plots with muted text; distinct from a real all-zero profile | ✓ |
| Flat zero line | Draw 0, matching the future buffer representation | |

**Summary stats in the detail panel**

| Option | Description | Selected |
|--------|-------------|----------|
| Min / max / peak-abs (Recommended) | Three numbers with the unit | ✓ |
| No stats | Plot and metadata only | |
| Min/max + limit headroom | Also distance to the declared limits | |

**User's choice:** All recommended options.

---

## Claude's Discretion

- Row order (manifest order recommended), table vs. stacked-row layout, splitter, scrolling for many variables. These get fixed in the UI-SPEC.
- The `BackendInterface` waveform accessor's name and signature; where selection state lives (Qt-free model preferred); the library-change notification mechanism.
- Number formatting, plot colors, and the wording of the empty-state message.

## Deferred Ideas

- Bulk actions ("Reset all to None", "set all to X"), not discussed.
- Keyboard navigation between rows, not discussed.
- Worker-thread library loading, carried from Phase 2 WR-04.
