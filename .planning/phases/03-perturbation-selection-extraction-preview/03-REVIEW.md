---
phase: 03-perturbation-selection-extraction-preview
reviewed: 2026-10-02T00:00:00Z
depth: standard
files_reviewed: 9
files_reviewed_list:
  - src/perturbation_ui/backend/interface.py
  - src/perturbation_ui/backend/mock_backend.py
  - src/perturbation_ui/backend/preview.py
  - src/perturbation_ui/backend/selection.py
  - src/perturbation_ui/main_window.py
  - src/perturbation_ui/widgets/tabs/detail_panel.py
  - src/perturbation_ui/widgets/tabs/perturbations_tab.py
  - src/perturbation_ui/widgets/tabs/setup_tab.py
  - src/perturbation_ui/widgets/tabs/variable_row.py
findings:
  critical: 0
  warning: 3
  info: 3
  total: 6
status: issues_found
---

# Phase 3: Code Review Report

**Depth:** standard. The reviewer read the 6 new source modules in full and the `c53cb08..HEAD` diffs of `setup_tab.py`, `main_window.py` and `interface.py`.

**Scope note:** 19 files were assigned, but the 10 test files were *not* read. That is why `files_reviewed` is 9.

## Summary

- **Clean:**
  - The Qt-free layering holds: `preview.py`, `selection.py` and the backend have no Qt imports.
  - Variables and profiles come only from metadata, and selections are keyed by variable.
  - Labels are PlainText and the pyqtgraph axis label is HTML-escaped.
  - The model is rebuilt on every library change.
  - No security issues and no hardcoded counts.
- **Warnings:** focus handling resets the user's zoom, exception ordering in the profile-activated slot, and Replace-cancel clearing the library.

## Warnings

### WR-01: Re-focusing the already-focused row resets the user's zoom/pan
**File:** `src/perturbation_ui/widgets/tabs/perturbations_tab.py:189-193` (also `variable_row.py:207-213`, `detail_panel.py:197`)

**Issue:** `_set_focus` always calls `_refresh_detail`, which calls `show_selection`, which calls `reset_view()`. The row emits `focus_requested` on every combo `MouseButtonPress`/`FocusIn`, on a row press and on a mini-plot click. Clicking the combo or mini-plot of the variable already shown in the detail view therefore discards the researcher's zoom/pan.

**Fix:** Early-return in `_set_focus` when the variable is already focused. `_on_profile_activated` should refresh the detail explicitly, since a profile change should reset the view. Set `_focused = None` before the initial focus in the valid branch of the refresh.

**Orchestrator check (2026-10-02):** confirmed in the code. The `_set_focus` body unconditionally calls `self._refresh_detail()`.

### WR-02: A backend failure in `_on_profile_activated` leaves the model and UI inconsistent
**File:** `src/perturbation_ui/widgets/tabs/perturbations_tab.py:183-187`

**Issue:** `self._model.select(...)` runs before `self.backend.get_waveform(...)`. If `get_waveform` raises `KeyError` (documented by the interface), the model holds the new profile, but the row and detail panel keep the old data, and the exception escapes a Qt slot. The slot also assumes `self._model` is not None.

**Fix:** Fetch first, then select. On failure, revert the combo to the model's selection.

**Orchestrator check:** confirmed ordering. Low likelihood in practice, because the combos list only metadata profiles for which waveforms exist, but this protects the core value: the displayed waveform equals the selection.

### WR-03: Replace clears the library before the file dialog, so cancelling empties the tab
**File:** `src/perturbation_ui/widgets/tabs/setup_tab.py:486-489`

**Issue:** `_on_replace_clicked` clears the library and emits `library_changed(NOT LOADED)` before the dialog opens. Cancelling leaves no library, and the Perturbations selections are wiped.

**Fix (if undesired):** Choose the path first, then clear, emit and load.

**Orchestrator check: BY DESIGN.**
- Phase 2's Replace flow ("Replace library?" confirmation, then clear, then reopen the dialog) was human-approved in 02-07, step 8.
- This exact behavior was step 11 of the Phase 3 checklist ("Replace Library → Replace Library → cancel the file dialog: Perturbations shows 'No library loaded' immediately", D-11), and the user approved it on 2026-10-02.
- No change recommended unless the user wants to revisit it.

## Info

### IN-01: Empty unit renders as "name ()" on the plot axis
**File:** `src/perturbation_ui/widgets/tabs/detail_panel.py:166-169`

**Fix:** `left = f"{safe_name} ({safe_unit})" if variable.unit else safe_name`.

### IN-02: `format_header_parts` joins an empty unit with a separator
**File:** `src/perturbation_ui/backend/preview.py:85-92`

**Fix:** Filter out empty parts before joining.

### IN-03: Duplicated constant, untyped Qt event handlers, redundant metadata fetch
**File:** `variable_row.py:32`, `detail_panel.py:35`

**Issue:** `NO_PERTURBATION_TEXT` is defined twice; the `resizeEvent`/`mousePressEvent`/`wheelEvent` signatures lack event types; `_refresh_detail` re-fetches metadata.

---

_Reviewed: 2026-10-02_
_Reviewer: Claude (gsd-code-reviewer); orchestrator checks added_
_Depth: standard_
