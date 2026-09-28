# Phase 2: Setup Tab — Library Loading & Validation - Context

**Gathered:** 2026-09-25
**Revised:** 2026-09-28 — library input changed from a folder to a `.zip` package; CSVs have no time column (D-04, D-05, D-07 revised; D-17..D-23 added)
**Status:** Ready for planning

<domain>
## Phase Boundary

Inside the real Setup tab from Phase 1, a researcher configures a minimal session, opens a perturbation library `.zip`, and the app extracts, parses, and strictly validates it through the abstract backend — listing the variables to perturb and the lettered perturbation profiles (A, B, C…) available for each, all discovered from the manifest, never hardcoded. Invalid libraries are rejected with a full inline violation list and never silently repaired. No perturbation selection, waveform preview, prepared buffer, or experiment state-machine wiring beyond whatever library-load implies for later phases — those are Phases 3–5.

</domain>

<decisions>
## Implementation Decisions

### Session configuration
- **D-01:** Phase 2 session fields are minimal: **Session ID** (required), **Researcher/operator name** (optional), **Notes** (optional). No participant demographics or other experiment-specific fields.
- **D-02:** If a participant identifier is needed later, add a generic **Participant/Subject ID** — not personal information. Out of scope for Phase 2.
- **D-03:** The perturbation library path is **not** session metadata; it is selected in a separate library section below the session fields.

### Library pick & load UX
- **D-04 (revised):** Controls: **Open Library ZIP…** button (file dialog filtered to `*.zip`), **read-only** path field showing the selected `.zip` file, explicit **Load & Validate** button. No folder input.
- **D-05 (revised):** Do **not** auto-load when a file is selected. Flow: Open Library ZIP… → see path → Load & Validate → backend extracts, parses, validates → success or errors.
- **D-06:** Do **not** implement "remember last path" in Phase 2 unless it is essentially free; treat as a later convenience feature.
- **D-07 (revised):** After a successful load, provide **Replace Library** (choose a different ZIP). Provide **Reload / Validate Again** if useful for re-running validation on the same ZIP.

### Library package format (added 2026-09-28)
- **D-17:** A library is a single `.zip` file. ZIP is the **only** accepted input in Phase 2.
- **D-18:** The ZIP must contain `manifest.yaml` plus one CSV per variable. The manifest is **required** — it supplies `library_version`, `sample_rate_hz`, `duration_s`, `profiles`, and per-variable `name` / `file` / `unit` / optional `min_value` / `max_value`. `manifest.yaml` may sit at the archive root or inside exactly one top-level folder (the common result of zipping a folder); CSV `file` paths resolve relative to the manifest.
- **D-19:** Each CSV has a header row of profile IDs and **only** profile columns — e.g. `A,B,C,D,E,F`. There is **no time column**. Each column is one complete waveform, one row per sample.
- **D-20:** The time axis is **derived**, never read: `t[i] = i / sample_rate_hz` for `i = 0 … N-1`, with `N = round(sample_rate_hz × duration_s)`. Every CSV must have exactly `N` data rows. The former LIB-04 time-column checks (numeric/monotonic time, spacing tolerance) no longer apply.
- **D-20a (2026-09-28):** sample_rate_hz × duration_s must be integral within SAMPLE_COUNT_REL_TOL; non-integral products are rejected with an actionable issue (reject, never round silently).
- **D-21:** Profile IDs are letter symbols declared in the manifest and must match CSV headers exactly. The UI displays them as letters (e.g. `A–F`, or `A, C, D` when not contiguous). Profile count and names are never hardcoded.
- **D-22:** ZIP handling lives entirely in the Qt-free backend library service (never the UI): reject entries with absolute paths, `..` segments, or drive letters (zip-slip); cap total uncompressed size and entry count (zip-bomb guard); after parsing, waveforms are held in memory and any temporary extraction directory is removed.
- **D-23:** A non-ZIP or corrupt file is reported **inline** as a validation issue (e.g. `library.zip: not a readable ZIP archive`) — not as a modal (consistent with D-08/D-11).

### Error presentation
- **D-08:** Normal validation failures use an **inline validation panel** on the Setup tab — not a modal.
- **D-09:** Show overall **INVALID** status and the **full list** of violations (not first-only), with file / variable / profile context whenever available. Example shape: `force_y.csv / profile D: NaN found at sample 428`.
- **D-10:** Never silently repair invalid libraries (aligns with LIB-08).
- **D-11:** Use modal dialogs **only** for unexpected application-level failures that the inline validation UI cannot represent.

### Success display
- **D-12:** On successful validation, show a **compact summary** then a **variable table** (prefer table over tree).
- **D-13:** Summary fields: Library: Valid; Variables count; Profiles (discovered set, e.g. A–F); Sample Rate; Duration; Sample Count.
- **D-14:** Table columns: Variable | Unit | Profiles | Samples | Source File. Display profiles actually discovered from metadata — **do not hardcode** that every variable has A–F.

### Connection vs library status (SETUP-02 interpretation)
- **D-15:** Do **not** duplicate persistent hardware/backend connection status inside Setup. The Phase 1 status strip remains the single source of truth for connection state. **SETUP-02** is satisfied by that strip remaining visible while the Setup tab is active.
- **D-16:** Setup has its own **Library Status** section with states: **NOT LOADED** | **VALIDATING** | **VALID** | **INVALID** — separate from backend/hardware connection status.

### Claude's Discretion
- Exact layout/spacing of session fields vs library section vs status/summary/table within the Setup tab.
- Whether Reload / Validate Again is a separate control or combined with Load & Validate after first success.
- Exact styling of the inline violation list and summary chips (as long as D-08–D-14 hold).
- How `BackendInterface` is extended for library load/validate (method names, return types for validation results) — must preserve Protocol injection and architecture guard; concrete I/O stays in MockBackend / library service behind the interface.
- Whether `SetupTab` receives `BackendInterface` via constructor (matching StatusBanner) — preferred pattern from Phase 1.
- Whether the ZIP is read in memory via `zipfile` or extracted to a temporary directory, provided D-22 holds (safety checks run before any file is written or parsed; temp data cleaned up).
- Exact zip-bomb limits (total uncompressed size, entry count) — pick conservative defaults well above realistic lab libraries and name them as constants.
- Handling of files in the ZIP that the manifest does not reference: recommended default is to ignore OS metadata (`__MACOSX/`, `.DS_Store`, dotfiles) and report any other unreferenced `.csv` as a validation issue (strict, no silent acceptance).
- Whether profiles may be overridden per variable in the manifest (optional per-variable `profiles`, defaulting to the top-level list) — allowed, as long as D-14/D-21 hold.

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Project-level
- `.planning/PROJECT.md` — library package format (`.zip` with `manifest.yaml` + per-variable CSVs, lettered profile columns, no time column), full validation rules (structural / consistency / values / declared limits only / archive path containment), reject-don't-repair
- `.planning/REQUIREMENTS.md` — SETUP-01, SETUP-02, LIB-01 through LIB-08
- `.planning/ROADMAP.md` — Phase 2 goal, Mode: mvp, success criteria
- `CLAUDE.md` — architecture boundary (UI → Experiment Manager → Library/Validation → prepared buffer → real-time boundary); UI must never be the real-time loop

### Prior phase (shell contracts to preserve)
- `.planning/phases/01-desktop-shell-persistent-status-bar/01-CONTEXT.md` — D-01 status strip above tabs; D-07 Setup active on launch; BackendInterface-only UI
- `.planning/phases/01-desktop-shell-persistent-status-bar/SKELETON.md` — Phase 2 extends BackendInterface with library-loading methods; no shell/TAB_SPECS changes
- `src/perturbation_ui/backend/interface.py` — current Protocol (status getters only; Phase 2 extends)
- `src/perturbation_ui/widgets/tabs/setup_tab.py` — placeholder to replace with real Setup UI
- `tests/test_architecture.py` — permanent AST guard; new UI modules must not import MockBackend or ROS 2

No external specs/ADRs — library format and validation rules are fully captured in PROJECT.md and decisions above.

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- `BackendInterface` + `MockBackend` + `main.py` composition root — extend Protocol for library load; only `main.py` imports concrete backend.
- `StatusBanner` / status strip — remains SoT for connection; Setup must not re-implement connection chips.
- `SetupTab` placeholder + `apply_placeholder()` — replace SetupTab body; keep module registered in `TAB_SPECS` as `(SetupTab, "Setup")`.
- `StubBackend` fixture in `tests/conftest.py` — extend for library-load tests with distinctive stub behavior.

### Established Patterns
- Constructor-inject `BackendInterface` into widgets; never import `mock_backend` from `widgets/`.
- AST architecture tests enforce UI↔backend boundary — any new Setup modules must pass them.
- Placeholder tabs use centered labels; Setup becomes the first real interactive tab.

### Integration Points
- Replace `SetupTab` contents; likely pass `backend` from `MainWindow` (today SetupTab takes no backend — MainWindow already holds `self.backend`).
- Extend `BackendInterface` with library load/validate APIs; `MockBackend` implements filesystem load + validation for v1.
- Library Status (NOT LOADED / VALIDATING / VALID / INVALID) is Setup-local UI state driven by load results — distinct from `get_*_state()` / `is_connected()` on the status strip.
- Discovered variables/profiles become the input contract for Phase 3 selection UI — expose structured metadata from a successful load, not hardcoded A–F.

</code_context>

<specifics>
## Specific Ideas

- Inline invalid example the researcher should recognize:
  ```
  Library Invalid
  3 issues found:
  ✕ force_y.csv / profile D: NaN found at sample 428
  ✕ torque_z.csv: expected 2000 samples, found 1998
  ✕ manifest.yaml: references position_x.csv, which is not in the archive
  ```
- Success table example columns: Variable | Unit | Profiles | Samples | Source File (e.g. Force X | N | A–F | 2000 | force_x.csv) — profiles shown are discovered, not assumed; Source File is the CSV's name inside the ZIP.
- Example CSV (`force_x.csv`, no time column):
  ```
  A,B,C,D,E,F
  0.00,0.00,0.00,0.00,0.00,0.00
  0.12,0.05,0.30,-0.10,0.00,0.02
  ...
  ```
- Explicit Load & Validate after choosing the ZIP avoids accidental loading.

</specifics>

<deferred>
## Deferred Ideas

- Remember last library path (convenience; add later unless essentially free in Phase 2)
- Generic Participant/Subject ID field in a later phase if needed (not PII/demographics)
- Loading an already-extracted library folder (Phase 2 is ZIP-only per D-17)
- Perturbation selection / preview (Phase 3), prepared buffer (Phase 4), experiment state machine & ABORT wiring (Phase 5)

</deferred>

---

*Phase: 2-Setup Tab — Library Loading & Validation*
*Context gathered: 2026-09-25*
