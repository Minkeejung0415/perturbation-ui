---
phase: 03-perturbation-selection-extraction-preview
verified: 2026-10-02T00:00:00Z
status: passed
score: 12/12 must-haves verified
overrides_applied: 0
re_verification: true
fix_commits: [7e96b61, bd742d3]
re_verification: false
---

# Phase 3: Perturbation Selection, Extraction and Preview Verification Report

**Phase Goal:** Inside the real Perturbations tab, a researcher independently chooses a profile (A-F or None) for every variable discovered in Phase 2 and sees the exact corresponding waveform previewed, small per-row and in a larger detail view, with metadata.
**Verified:** 2026-10-02
**Status:** passed
**Re-verification:** No, initial verification

## Goal Achievement

### Observable Truths (5 ROADMAP criteria + 7 plan-level themes)

| # | Truth | Status | Evidence |
|---|-------|--------|----------|
| 1 | Each variable has its own independent A-F/None selector; changing one never changes another (SC1, PERT-01) | VERIFIED | `SelectionModel` (`backend/selection.py`) keys a dict by variable and validates against that variable's own `profiles`; `VariableRow` builds its own combo from `variable.profiles` + None; `PerturbationsTab._on_profile_activated` writes only the chosen variable. Covered by `test_selection_model.py`, `test_perturbations_tab.py`. |
| 2 | Waveform extracted for (variable, profile) matches that variable's CSV column exactly (SC2, PERT-02) | VERIFIED | `MockBackend.get_waveform` returns `library.waveforms[(variable, profile)]`. `test_perturbations_sample_library.py::test_every_offered_pair_matches_csv_exactly` compares mini and detail arrays with `np.array_equal` against an independent `csv.DictReader` parse for every offered pair. |
| 3 | Small per-row preview and larger detail preview both render and stay in sync with the selection (SC3, PERT-03, PERT-04) | VERIFIED | `VariableRow.set_selection` feeds `MiniPlot`. `DetailPanel.show_selection` is written only from `PerturbationsTab._refresh_detail`, called on every focus or selection change (single refresh path). Level 4: data flows from backend through the tab into both plots, with no hardcoded empties. |
| 4 | Preview displays unit, sample rate, duration (SC4, PERT-05) | VERIFIED | `preview.format_header_parts` produces `force_x · profile C · N · 100 Hz · 2.0 s · 200 samples`. `DetailPanel` renders it (plus stats line, D-14). Library-wide values come from `LibraryMetadata`. `test_preview_helpers.py`, `test_detail_panel.py`. |
| 5 | Selecting None clears waveform/preview (SC5, PERT-05 plan scope) | VERIFIED | `VariableRow.set_selection(None, None)` clears the curve and shows "No perturbation". `DetailPanel` clears the curve, hides stats, shows the hint, disables Reset View, hides limit lines (D-13). Never draws a zero line. |
| 6 | Qt-free selection and preview helper layers (03-01, 03-02) | VERIFIED | `selection.py` and `preview.py` import only numpy and typing. `test_architecture.py` guards against ROS imports. |
| 7 | Row widget content and behavior (03-03, 03-04) | VERIFIED | `variable_row.py`: name, unit, combo (D-01/D-03), static mini (D-06), click-to-focus, `eventFilter` focus on combo. |
| 8 | Detail panel with zoom/pan, reset view, limits, stats (03-05) | VERIFIED | `detail_panel.py`: mouse enabled, Reset View includes limits in the range (U-02), dashed amber `#b26a00` lines only when declared, stats line. |
| 9 | Tab integration, empty state, library-change reset (03-06) | VERIFIED | `perturbations_tab.py`: stacked empty/content pages; `refresh_from_backend` always builds a new `SelectionModel` (D-09) and focuses the first variable (D-05). `main_window.py` line 80 connects `SetupTab.library_changed` to `on_library_changed`. |
| 10 | Real-shell wiring and sample library proof (03-06, 03-07) | VERIFIED | `main_window.py` constructs `PerturbationsTab` with the backend. Six end-to-end tests in `test_perturbations_sample_library.py` run through the real MainWindow plus MockBackend. |
| 11 | Human checkpoint complete (03-07) | VERIFIED | 12-step checkpoint approved 2026-10-02; empty-state clipping defect fixed (9f97ea5 -> 602311c) and re-checked. Recorded in 03-07-SUMMARY.md; accepted per orchestrator instruction. |
| 12 | Architecture boundary maintained | VERIFIED | The tab uses only `BackendInterface` (`get_library_metadata`, `get_waveform`). No ROS/rclpy imports; no CSV/filesystem access in widgets. |

**Score:** 12/12 truths verified

### Required Artifacts

| Artifact | Expected | Status | Details |
|----------|----------|--------|---------|
| `src/perturbation_ui/backend/selection.py` | SelectionModel | VERIFIED | 47 lines, substantive, wired from the tab |
| `src/perturbation_ui/backend/preview.py` | range/stats/format helpers | VERIFIED | 131 lines, used by row and detail panel |
| `src/perturbation_ui/widgets/tabs/variable_row.py` | row + mini-plot | VERIFIED | 213 lines, wired |
| `src/perturbation_ui/widgets/tabs/detail_panel.py` | detail preview | VERIFIED | 231 lines, wired |
| `src/perturbation_ui/widgets/tabs/perturbations_tab.py` | real tab | VERIFIED | 216 lines, registered in `main_window.py` |
| `tests/test_selection_model.py`, `test_preview_helpers.py`, `test_variable_row.py`, `test_detail_panel.py`, `test_perturbations_tab.py`, `test_perturbations_sample_library.py` | automated evidence | VERIFIED | all present, all pass |

### Key Link Verification

| From | To | Via | Status |
|------|----|-----|--------|
| SetupTab.library_changed | PerturbationsTab.on_library_changed | `main_window.py:80` | WIRED |
| PerturbationsTab | MockBackend.get_waveform / get_library_metadata | BackendInterface calls | WIRED |
| VariableRow.profile_activated / focus_requested | tab model + `_refresh_detail` | signals | WIRED |
| `_refresh_detail` | DetailPanel.show_selection | sole writer | WIRED |

### Data-Flow Trace (Level 4)

| Artifact | Data Variable | Source | Real Data | Status |
|----------|---------------|--------|-----------|--------|
| VariableRow mini-plot | values | `backend.get_waveform` (parsed library CSV) | Yes | FLOWING |
| DetailPanel plot/header/stats | values, metadata | `backend.get_waveform`, `get_library_metadata` | Yes | FLOWING |

### Behavioral Spot-Checks

| Behavior | Command | Result | Status |
|----------|---------|--------|--------|
| Full suite | `python -m pytest` | 397 passed in 8.16s | PASS |

### Probe Execution

SKIPPED (no probes declared).

### Requirements Coverage

| Requirement | Source Plans | Description | Status | Evidence |
|-------------|--------------|-------------|--------|----------|
| PERT-01 | 03-01, 03-03, 03-04, 03-06, 03-07 | Independent profile selection per variable | SATISFIED | Truth 1 |
| PERT-02 | 03-01, 03-06, 03-07 | Correct waveform per (variable, profile) | SATISFIED | Truth 2 |
| PERT-03 | 03-04, 03-06, 03-07 | Small per-row preview | SATISFIED | Truths 3, 7 |
| PERT-04 | 03-02, 03-03, 03-05, 03-06, 03-07 | Larger detail preview | SATISFIED | Truths 3, 8 |
| PERT-05 | 03-02, 03-05, 03-06, 03-07 | Preview metadata (unit, rate, duration) | SATISFIED | Truth 4 |

All five IDs appear in plan frontmatter and in REQUIREMENTS.md (still marked Pending in the traceability table; a bookkeeping update only). PERT-06 is mapped to Phase 4, so it is not orphaned for this phase.

### CONTEXT / UI-SPEC Decisions

| Decision | Status | Evidence |
|----------|--------|----------|
| D-01 dropdown | Implemented | `QComboBox` in `variable_row.py` |
| D-02 start at None | Implemented | `dict.fromkeys(order)`; combo index 0 is None |
| D-03 only the variable's profiles | Implemented | combo built from `variable.profiles` |
| D-04 row contents, click focuses | Implemented | name, unit, combo, mini; `mousePressEvent` / `eventFilter` / `MiniPlot.clicked` |
| D-05 first focused, dropdown focuses | Implemented | `refresh_from_backend`, `_on_profile_activated` |
| D-06 detail zoom/pan + reset; minis static | Implemented | `setMouseEnabled(True)` vs `(False, False)` |
| D-07 limit lines only if declared | Implemented | `declared and profile is not None` |
| D-08 mini auto y-range, no limits | Implemented | `compute_y_range(values)` |
| D-09 library change resets | Implemented | new `SelectionModel` on every refresh |
| D-10 clickable tab with empty state | Implemented | stacked empty page |
| D-11 immediate empty state when not VALID | Implemented | `status not in (None, VALID)` branch |
| D-12 header metadata | Implemented | `format_header_parts` |
| D-13 None shows "No perturbation", no zero line | Implemented | mini and detail |
| D-14 min/max/peak | Implemented | `format_stats` |
| U-01 accent `#2f6fed` bar and traces | Implemented | stylesheet, pens |
| U-02 amber `#b26a00` limits; auto-range includes limits | Implemented | `LIMIT_COLOR`, `reset_view` |
| U-03 splitter 45/55, stacks under 900px | Implemented | `STACK_BREAKPOINT_PX = 900`, `resizeEvent` |
| U-04 empty copy, no Go to Setup button | Implemented | constants in `perturbations_tab.py` |

### Anti-Patterns Found

None blocking. No TBD/FIXME/XXX/TODO in `src` or `tests`.

Info only: limit labels render as `max 20.00 N` (two decimals, via `format_value`) where U-02's example copy reads `max 20 N`. This is covered by the tests, is cosmetic, and was accepted at the human checkpoint.

### Human Verification Required

None outstanding. The 12-step checkpoint in 03-07 was completed and approved by the user on 2026-10-02 (see 03-07-SUMMARY.md).

### Gaps Summary

No gaps. All five ROADMAP success criteria and the plan-level must-haves are implemented, wired to real data, and covered by passing automated tests (397 passed). Minor bookkeeping: REQUIREMENTS.md traceability still shows PERT-01..05 as Pending/unchecked, to be flipped by the orchestrator.

---

_Verified: 2026-10-02_
_Verifier: Claude (gsd-verifier)_


## Re-verification After Code-Review Fixes (2026-10-02)

Performed by the orchestrator after the user chose "Fix WR-01 + WR-02 first".

| Fix | Commit | Evidence |
|-----|--------|----------|
| WR-02: fetch the waveform before `model.select`; on KeyError, revert the combo/row to the model selection | `7e96b61` | 2 regression tests (failure from a prior profile, failure from None) |
| WR-01: `_set_focus` early-returns for the already-focused row; a profile change still refreshes and resets the view explicitly; initial load still focuses the first row (D-05) | `bd742d3` | 3 regression tests (zoom survives combo/row/mini-plot focus; profile change still resets; focusing another row refreshes) |
| WR-03 | none | Skipped: by design, approved by the user at the 03-07 checkpoint, step 11 (D-11) |

- `python -m pytest -q`: **402 passed** (397 + 5 new).
- The new tests run against the pre-fix code (`23642bb`) in a temporary worktree **fail**: 3 failed, 2 errors. This confirms they exercise the defects.
- `self._detail.show_selection(` still appears exactly once in `perturbations_tab.py`, so the single-writer invariant holds.
- The change is confined to `_on_profile_activated` / `_set_focus` / `refresh_from_backend` in `perturbations_tab.py` plus tests. No must-have, requirement (PERT-01..05) or decision (D-01..D-14, U-01..U-04) is affected.

**Status remains: passed (12/12).**
