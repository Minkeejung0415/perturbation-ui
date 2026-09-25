# Phase 2: Setup Tab — Library Loading & Validation - Context

**Gathered:** 2026-09-25
**Status:** Ready for planning

<domain>
## Phase Boundary

Inside the real Setup tab from Phase 1, a researcher configures a minimal session, points at a mock perturbation library directory, and loads/strictly validates it through the abstract backend — with variables and profiles dynamically discovered from the manifest, never hardcoded. Invalid libraries are rejected with a full inline violation list and never silently repaired. No perturbation selection, waveform preview, prepared buffer, or experiment state-machine wiring beyond whatever library-load implies for later phases — those are Phases 3–5.

</domain>

<decisions>
## Implementation Decisions

### Session configuration
- **D-01:** Phase 2 session fields are minimal: **Session ID** (required), **Researcher/operator name** (optional), **Notes** (optional). No participant demographics or other experiment-specific fields.
- **D-02:** If a participant identifier is needed later, add a generic **Participant/Subject ID** — not personal information. Out of scope for Phase 2.
- **D-03:** The perturbation library path is **not** session metadata; it is selected in a separate library section below the session fields.

### Library pick & load UX
- **D-04:** Controls: **Browse Folder** button, **read-only** path field showing the selected directory, explicit **Load & Validate** button.
- **D-05:** Do **not** auto-load when a folder is selected. Flow: Browse → see path → Load & Validate → backend validates → success or errors.
- **D-06:** Do **not** implement "remember last path" in Phase 2 unless it is essentially free; treat as a later convenience feature.
- **D-07:** After a successful load, provide **Replace Library**. Provide **Reload / Validate Again** if useful for re-running validation on the same path.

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

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Project-level
- `.planning/PROJECT.md` — mock library package format (`manifest.yaml` + per-variable CSVs), full validation rules (structural / consistency / values / declared limits only / path containment), reject-don't-repair, zip-later generalization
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
  ✕ manifest.yaml: references missing file position_x.csv
  ```
- Success table example columns: Variable | Unit | Profiles | Samples | Source File (e.g. Force X | N | A–F | 2000 | force_x.csv) — profiles shown are discovered, not assumed.
- Explicit Load & Validate after Browse avoids accidental loading.

</specifics>

<deferred>
## Deferred Ideas

- Remember last library path (convenience; add later unless essentially free in Phase 2)
- Generic Participant/Subject ID field in a later phase if needed (not PII/demographics)
- Zip library package format (loader must generalize later without rewriting the rest of the app — not Phase 2 UI)
- Perturbation selection / preview (Phase 3), prepared buffer (Phase 4), experiment state machine & ABORT wiring (Phase 5)

</deferred>

---

*Phase: 2-Setup Tab — Library Loading & Validation*
*Context gathered: 2026-09-25*
