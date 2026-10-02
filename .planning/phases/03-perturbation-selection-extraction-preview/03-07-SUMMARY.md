---
phase: 03-perturbation-selection-extraction-preview
plan: 07
subsystem: perturbations-ui
tags: [sample-library, human-verification, tdd, empty-state, pyside6]

# Dependency graph
requires:
  - phase: 03-perturbation-selection-extraction-preview
    provides: "03-06 PerturbationsTab wired into MainWindow; 03-01..03-05 backend contracts, rows, detail panel"
provides:
  - tests/test_perturbations_sample_library.py proving every offered (variable, profile) preview matches the CSV column, parsed independently with the csv module
  - Empty-state label clipping fix (word-wrapped body label no longer sized by a layout alignment flag) + regression test
  - Human sign-off of the Perturbations tab against 03-UI-SPEC
affects: [phase-04 prepared buffer (reads SelectionModel selections)]

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "Center word-wrapped QLabels with an HBox + stretches, never addWidget(label, 0, AlignHCenter); alignment flags make QBoxLayout ignore heightForWidth"

key-files:
  created:
    - tests/test_perturbations_sample_library.py
  modified:
    - src/perturbation_ui/widgets/tabs/perturbations_tab.py
    - tests/test_perturbations_tab.py

key-decisions:
  - "Step-2 defect fixed inside 03-07 (user chose 'Fix it now') instead of a gap-closure cycle"
  - "Reset View unchanged: it restores the default range only after zoom/pan and is disabled for None (verified programmatically)"

patterns-established:
  - "Layout regression tests assert label geometry height >= heightForWidth(width) at multiple window sizes"

requirements-completed: [PERT-01, PERT-02, PERT-03, PERT-04, PERT-05]

# Metrics
completed: 2026-10-02
---

# Phase 3 Plan 07: Sample-Library Proof + Human Verification Summary

**Every (variable, profile) waveform that the Perturbations tab offers for `examples/sample_library` is proven identical to its CSV column, parsed independently. A human checked the tab against 03-UI-SPEC. One empty-state clipping defect was found and fixed with a regression test.**

## Tasks

| # | Task | Commits |
|---|------|---------|
| 1 | Sample-library end-to-end evidence test + full regression | `bb34b39` test(03-07) |
| 2 | Human verification (checkpoint:human-verify) | defect fix: `9f97ea5` test(03-07) RED → `602311c` fix(03-07) GREEN; approved |

## Verification Evidence

- `tests/test_perturbations_sample_library.py`: 6 tests, green. They cover:
  - every offered pair against the csv-module parse;
  - elbow_torque combo = None, A, C, D;
  - limit lines only when declared;
  - the force_x C header;
  - profile A flat trace vs None;
  - reset on Reload.
- `python -m pytest -q`: **397 passed** (orchestrator re-run 2026-10-02).
- `git ls-files "*.zip"`: empty. The user's Explorer-made `examples/sample_library.zip` is left untracked and not committed.
- Empty-state probe at 1280×800: body label went from 168×12 (clipped) to 420×40, matching heightForWidth.

## Human Verification

The orchestrator presented the 12-step how-to-verify from the plan.

User response 1 (verbatim): **"for number2, the words are cutted out like the top and bottom bits, the reset view does not do anything what is it supposed to do?"**

- **Step 2:** confirmed defect. The empty-state body QLabel was added with `AlignHCenter`, so the QBoxLayout gave it its minimumSizeHint height (12 px) instead of its wrapped height.
- **Reset View:** explained, not changed. It restores the full x range plus the declared-limit y range only after zoom/pan, and is disabled for None. Verified programmatically: [1.296, 1.694]×[−1.64, 7.64] → Reset → [0, 1.99]×[−23.2, 23.2].
- **Follow-up answers:** step 2 → "Fix it now"; steps 3–12 → "Yes, all fine".

After the fix, the user was asked to re-check step 2 only.

User response 2 (verbatim): **"approved"**

## Deviations from Plan

**1. [Rule 1 – Bug] Empty-state text clipped (found in human verification)**
- **Found during:** Task 2, step 2.
- **Fix:** Center the word-wrapped body label with a QHBoxLayout and stretches, not an alignment flag. Max width 420, centered text and UI-SPEC copy are all unchanged.
- **Regression test:** `test_empty_state_labels_are_not_clipped` at 1280×800 and 700×500. It failed before the fix (heights 12 and 26 vs heightForWidth 82) and passes after.
- **Commits:** `9f97ea5`, `602311c`.

## Issues Encountered

None remaining.

## Self-Check: PASSED

- tests/test_perturbations_sample_library.py — exists
- src/perturbation_ui/widgets/tabs/perturbations_tab.py — fix present
- Commits bb34b39, 9f97ea5, 602311c — present on branch
