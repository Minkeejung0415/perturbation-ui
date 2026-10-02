---
phase: 03-perturbation-selection-extraction-preview
fixed_at: 2026-10-02T00:00:00Z
review_path: .planning/phases/03-perturbation-selection-extraction-preview/03-REVIEW.md
iteration: 1
findings_in_scope: 3
fixed: 2
skipped: 1
status: partial
---

# Phase 3: Code Review Fix Report

**Fixed at:** 2026-10-02
**Source review:** .planning/phases/03-perturbation-selection-extraction-preview/03-REVIEW.md
**Iteration:** 1

**Summary:**
- Findings in scope: 3 (user narrowed scope to WR-01 and WR-02; WR-03 recorded as skipped; IN-* out of scope)
- Fixed: 2
- Skipped: 1

## Fixed Issues

### WR-02: A backend failure in `_on_profile_activated` leaves the model and UI inconsistent

**Files modified:** `src/perturbation_ui/widgets/tabs/perturbations_tab.py`, `tests/test_perturbations_tab.py`
**Commit:** 7e96b61
**Applied fix:** The waveform is fetched before `model.select`. On `KeyError` the row is restored to the model's current selection and nothing escapes the slot. The slot also returns early if there is no model. Two regression tests were added (failure from a prior profile, failure from None). They failed before the fix.

### WR-01: Re-focusing the already-focused row resets the user's zoom/pan

**Files modified:** `src/perturbation_ui/widgets/tabs/perturbations_tab.py`, `tests/test_perturbations_tab.py`
**Commit:** bd742d3
**Applied fix:**
- `_set_focus` returns early when the variable is already focused.
- `_on_profile_activated` explicitly calls `_refresh_detail` when the row was already focused, so a profile change still resets the view.
- `refresh_from_backend` sets `_focused = None` before the initial focus (D-05) so new rows are styled.
- `_refresh_detail` remains the single writer (`self._detail.show_selection(` appears once).
- Tests added: zoom preserved on combo/row/mini-plot focus, a profile change still resets the view, and focusing another row still refreshes the detail.

## Skipped Issues

### WR-03: Replace clears the library before the file dialog, so cancelling empties the tab

**File:** `src/perturbation_ui/widgets/tabs/setup_tab.py:486-489`
**Reason:** by design — user-approved (Replace then cancel behavior, D-11, Phase 3 checklist step 11).
**Original issue:** `_on_replace_clicked` clears the library and emits `library_changed(NOT LOADED)` before the dialog opens, so cancelling leaves no library.

---

_Fixed: 2026-10-02_
_Fixer: Claude (gsd-code-fixer)_
_Iteration: 1_
