# Phase 3: Perturbation Selection, Extraction & Preview - Context

**Gathered:** 2026-10-01
**Status:** Ready for planning (a UI-SPEC is still needed: run `/gsd:ui-phase 3` before `/gsd:plan-phase 3`)

<domain>
## Phase Boundary

This phase replaces the Perturbations tab placeholder with the real tab:
- one row per variable discovered in Phase 2, each with its own profile selector (that variable's lettered profiles, plus None);
- the exact `(variable, profile)` waveform extracted through the abstract backend;
- a small per-row preview and a larger detail preview, kept in sync with the selections, with unit, sample rate and duration shown.

Requirements: PERT-01, PERT-02, PERT-03, PERT-04, PERT-05.

**Not in this phase:**
- assembling the prepared buffer / experiment snapshot (PERT-06, Phase 4);
- the experiment state machine, arming, or locking selections while RUNNING (Phase 5);
- any ROS 2 or hardware work.

</domain>

<decisions>
## Implementation Decisions

### Selector & row layout
- **D-01:** Each variable row picks its profile with a **dropdown (combo box)**. The user chose this over the recommended button strip. It must be clear at a glance what each variable is set to.
- **D-02:** When a library becomes VALID, **every variable starts at None**. Nothing is perturbed until the researcher deliberately picks a profile.
- **D-03:** A row's dropdown lists **only that variable's profiles**, plus None. For example, elbow_torque offers None, A, C, D. Profiles the variable lacks are not shown as disabled entries. Profile lists come only from library metadata (`VariableInfo.profiles`) and are never hardcoded (carries forward Phase 2 D-21).
- **D-04:** Row contents: **variable name · unit · profile dropdown · mini-plot** of the selected waveform (PERT-03). Clicking a row focuses it for the detail preview (see D-05).

### Detail preview behavior
- **D-05:** The large detail preview (PERT-04) shows the **focused row**: the variable's current selection. Clicking a row, or changing its dropdown, focuses it. The first variable is focused when a library loads.
- **D-06:** The detail plot supports **mouse zoom/pan with a "reset view" (auto-range) control**. Mini-plots are static, with no interaction.
- **D-07:** The detail plot draws the variable's declared `min_value` / `max_value` as **dashed horizontal lines, only when they are declared**. Limits are never inferred from the unit (project rule).
- **D-08:** Each mini-plot **auto-ranges its own y-axis**, so a waveform's shape is always readable. Magnitude is read from the detail plot.

### Library change & empty state
- **D-09:** **Any library change resets every selection to None** and refocuses the first variable. This covers Replace, Reload / Validate Again, and clear. A letter can mean a different waveform in a new library, so selections are never carried over.
- **D-10:** Before any library is VALID (NOT LOADED or INVALID), the Perturbations tab **stays clickable** and shows a **centered message** telling the researcher to load a valid library in the Setup tab. The tab is not disabled and no empty table is shown.
- **D-11:** If the library stops being VALID while the tab is showing, the tab **switches to the empty state immediately** and discards the selections. Stale data is never shown.

### Metadata & "None" display
- **D-12:** The **detail panel header** shows the metadata: variable, selected profile, unit, sample rate, duration and sample count (PERT-05). Rows show the unit only, since sample rate and duration are library-wide.
- **D-13:** For **None**, the mini-plot and the detail plot are cleared and show muted **"No perturbation"** text. A flat zero line is never drawn, so None stays distinct from a real all-zero profile such as the sample library's profile A. Representing None as zeros in the prepared buffer belongs to Phase 4 (PERT-06), not the preview.
- **D-14:** The detail panel shows **min, max and |peak|** of the selected waveform, with the unit.

### Claude's Discretion
- Row order: manifest order is recommended, since it is deterministic and matches the Setup table.
- Layout: table vs. stacked rows, splitter between the row list and the detail panel, scrolling when there are many variables. The exact styling and copy are pinned down in the UI-SPEC (`/gsd:ui-phase 3`).
- How `BackendInterface` exposes waveforms, for example `get_waveform(variable, profile) -> read-only np.ndarray`. It must keep the Protocol injection and the architecture guard, and the UI never reaches into `LoadedLibrary` directly.
- Where selection state lives. A small Qt-free selection model is preferred, so independence (PERT-01) and the reset rules (D-09) are unit-testable and Phase 4 can read the selections.
- How the Perturbations tab learns about library changes: a Qt signal from the Setup tab or the backend, or a shared library-state notifier.
- Number formatting for the stats and metadata, plot colors, and the wording of the empty-state message.

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Scope & requirements
- `.planning/ROADMAP.md` § "Phase 3: Perturbation Selection, Extraction & Preview": goal and the 5 success criteria
- `.planning/REQUIREMENTS.md`: PERT-01 to PERT-05 (this phase) and PERT-06 (Phase 4, which must not be pulled in)
- `.planning/PROJECT.md` § Key Decisions and § Constraints: data-model extensibility, declared-limits-only, real-time boundary
- `./CLAUDE.md`: project rules ((variable, profile) identity, no hardcoded counts, UI never the real-time loop)

### Prior phase decisions
- `.planning/phases/02-setup-tab-library-loading-validation/02-CONTEXT.md`: D-14/D-21 (profiles from metadata only), D-16 (Library Status states), D-18 to D-20 (manifest, profile-only CSVs, derived time axis `t[i] = i / sample_rate_hz`)
- `.planning/phases/02-setup-tab-library-loading-validation/02-UI-SPEC.md`: established visual language (accent use, chips, typography) to stay consistent with
- `.planning/phases/01-desktop-shell-persistent-status-bar/01-CONTEXT.md`: D-01 (status banner outside the tabs), D-05/D-06 (placeholder conventions being replaced here)

### Example data
- `examples/sample_library/manifest.yaml` (+ `force_x.csv`, `force_y.csv`, `elbow_torque.csv`): a real library to preview. It includes a per-variable profile subset (elbow_torque = A, C, D), declared limits on force_x/elbow_torque and none on force_y, and an all-zero profile A.

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- `src/perturbation_ui/backend/library/models.py`: `LoadedLibrary.waveforms` maps `(variable, profile)` to a read-only float64 array of length `metadata.sample_count`. Today it is backend-private ("Never returned through BackendInterface"), so Phase 3 needs an interface method that hands out read-only arrays.
- `models.py` `VariableInfo` (name, unit, file, profiles, sample_count, min_value, max_value) and `LibraryMetadata` (sample_rate_hz, duration_s, sample_count, profiles, variables) hold everything needed for rows, the detail header and the limit lines.
- `src/perturbation_ui/backend/interface.py` `BackendInterface` currently has `load_library` / `get_library_metadata` / `clear_library` and no waveform accessor. `MockBackend` and the `StubBackend` used in tests both need the new method.
- pyqtgraph >= 0.13 is already a dependency in `pyproject.toml`; numpy is too.

### Established Patterns
- Widgets receive `BackendInterface` through their constructor (`StatusBanner(backend)`, `SetupTab(backend)`). Today `PerturbationsTab` takes no backend, so `MainWindow`'s tab construction must change.
- The library service is Qt-free and guarded by `tests/test_architecture.py` (AST guard). New selection or extraction logic should follow the same rule.
- Tests use pytest + pytest-qt with a `make_library_zip` fixture in `tests/conftest.py`. TDD mode is on (RED → GREEN commits).

### Integration Points
- `src/perturbation_ui/widgets/tabs/perturbations_tab.py`: the placeholder to replace.
- `src/perturbation_ui/main_window.py`: the tab list `(PerturbationsTab, "Perturbations")` is built without a backend argument today.
- `src/perturbation_ui/widgets/tabs/setup_tab.py`: calls `backend.load_library` and `backend.clear_library` but emits no Qt signal on library change. Phase 3 needs some change notification so D-09 to D-11 hold.

</code_context>

<specifics>
## Specific Ideas

- Detail header example: `force_x · profile C · N · 100 Hz · 2.0 s · 200 samples`.
- Stats example: `min −10.00 N · max 10.00 N · |peak| 10.00 N`.
- The sample library is the natural manual-test fixture. Its elbow_torque row should offer only None, A, C, D. force_y shows no limit lines. Choosing profile A shows a real flat-zero waveform, which must look different from None (D-13).

</specifics>

<deferred>
## Deferred Ideas

- Bulk actions such as "Reset all to None" or "set all to X" were not discussed and are not in this phase. Candidates for a later phase if needed.
- Keyboard navigation between rows was not discussed. Standard Qt focus behavior is enough for now.
- Running library parsing on a worker thread was deferred from the Phase 2 review (WR-04). It is not part of Phase 3.

</deferred>

---

*Phase: 03-perturbation-selection-extraction-preview*
*Context gathered: 2026-10-01*
