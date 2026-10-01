# Phase 3: Perturbation Selection, Extraction & Preview - Research

**Researched:** 2026-10-01
**Domain:** PySide6 + pyqtgraph per-variable selection/preview UI over a Qt-free backend Protocol
**Confidence:** HIGH (stack already installed and probed headless in this session; design decisions are codebase-derived)

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions
- **D-01:** Each variable row picks its profile with a **dropdown (combo box)**.
- **D-02:** When a library becomes VALID, **every variable starts at None**.
- **D-03:** A row's dropdown lists **only that variable's profiles**, plus None. Profile lists come only from `VariableInfo.profiles`, never hardcoded.
- **D-04:** Row contents: variable name · unit · profile dropdown · mini-plot. Clicking a row focuses it for the detail preview.
- **D-05:** The detail preview shows the **focused row**. Clicking a row, or changing its dropdown, focuses it. First variable focused when a library loads.
- **D-06:** Detail plot supports mouse zoom/pan with a "reset view" (auto-range) control. Mini-plots are static.
- **D-07:** Detail plot draws declared `min_value`/`max_value` as dashed horizontal lines, only when declared. Never inferred from unit.
- **D-08:** Each mini-plot auto-ranges its own y-axis.
- **D-09:** Any library change resets every selection to None and refocuses the first variable (Replace, Reload/Validate Again, clear).
- **D-10:** Before any library is VALID, the tab stays clickable and shows a centered message pointing to Setup. Not disabled, no empty table.
- **D-11:** If the library stops being VALID while the tab is showing, switch to the empty state immediately and discard selections.
- **D-12:** Detail header shows variable, selected profile, unit, sample rate, duration, sample count. Rows show unit only.
- **D-13:** For None, mini and detail plots are cleared with muted "No perturbation" text. Never draw a flat zero line.
- **D-14:** Detail panel shows min, max and |peak| with unit.
- UI-SPEC user-confirmed U-01..U-04 (accent for focus bar + traces; amber `#b26a00` dashed limit lines with auto-range/Reset View INCLUDING declared limits; horizontal splitter ~45/55 stacking vertically below ~900px; empty-state copy as written, no "Go to Setup" button).

### Claude's Discretion
- Row order (manifest order recommended); layout details; how `BackendInterface` exposes waveforms (e.g. `get_waveform(variable, profile) -> read-only np.ndarray`, keep Protocol injection + architecture guard, UI never touches `LoadedLibrary`); where selection state lives (small Qt-free model preferred); how the tab learns of library changes (Qt signal vs shared notifier); number formatting, plot colours, empty-state wording (pinned by UI-SPEC).

### Deferred Ideas (OUT OF SCOPE)
- Bulk "Reset all"/"set all" actions; custom keyboard row navigation; worker-thread library parsing (WR-04); prepared buffer / snapshot (PERT-06, Phase 4); state machine / lock-while-RUNNING (Phase 5); any ROS 2 / hardware.
</user_constraints>

<phase_requirements>
## Phase Requirements

| ID | Description | Research Support |
|----|-------------|------------------|
| PERT-01 | Independent per-variable A–F/None selection | Qt-free `SelectionModel` keyed by variable name; per-row combo built from `VariableInfo.profiles` |
| PERT-02 | Exact `(variable, profile)` waveform extraction | `BackendInterface.get_waveform(variable, profile)` returning the stored read-only float64 array; tests compare to CSV values with `np.array_equal` |
| PERT-03 | Small per-row preview | One static `pg.PlotWidget` per row (probed: 30 minis x 20k samples constructs in ~0.57 s) |
| PERT-04 | Larger detail preview synced to focus | Single detail `PlotWidget` driven by one `_refresh_detail()` path |
| PERT-05 | Preview shows unit, sample rate, duration | Header label from `LibraryMetadata` + `VariableInfo` per UI-SPEC copy |
</phase_requirements>

## Summary

Phase 3 is a vertical slice with four seams: (1) a read-only waveform accessor on `BackendInterface`, `MockBackend`, and the test `StubBackend`; (2) a Qt-free `SelectionModel` that holds per-variable choices and is the single source of truth Phase 4 will read; (3) a library-change notification from `SetupTab` to `PerturbationsTab`; (4) the tab UI (stacked empty/content pages, row cards with `QComboBox` + static mini `PlotWidget`, a detail `PlotWidget` with limit lines, stats, Reset View).

Environment is Python 3.12.10, PySide6 6.11.2, pyqtgraph 0.14.0, numpy 2.5.3, pytest 9.1.1, pytest-qt 4.5.0 `[VERIFIED: pip list]`. No new dependencies are needed. I probed the key pyqtgraph behaviours headless (offscreen) in this session `[VERIFIED: local probe]`: 30 minis at 20,000 samples build in ~0.57 s; `PlotDataItem.getData()` and raw `xData/yData` are available; `InfiniteLine` with `label=` works; `TextItem` can be added to a plot; `setYRange` pads as expected. The important finding: `PlotWidget.addItem(line, ignoreBounds=True)` (needed so limit lines do not distort auto-range) means **auto-range will NOT include limit lines**, so U-02 (range includes declared limits) must be implemented by computing the range explicitly and calling `setXRange/setYRange`, not by `enableAutoRange`. Same approach gives the ±1-unit minimum span for flat waveforms.

**Primary recommendation:** Compute view ranges explicitly in a pure, Qt-free helper (`compute_y_range(values, lo, hi) -> (ymin, ymax)`), apply them with `setYRange(..., padding=0)`; notify library changes with a `SetupTab.library_changed = Signal()` emitted after every load/clear path and wired in `MainWindow._build_tabs` to `PerturbationsTab.refresh_from_backend()`; keep all selection/extraction logic in Qt-free modules under `backend/` (so the existing `test_backend_package_is_qt_free` guard covers it).

## Architectural Responsibility Map

| Capability | Primary Tier | Secondary Tier | Rationale |
|------------|-------------|----------------|-----------|
| Waveform storage / `(variable, profile)` lookup | Backend (Qt-free service) | — | Arrays live in `LoadedLibrary`; UI gets read-only views via Protocol |
| Selection state (variable -> profile/None) | Qt-free model in `backend/` | UI reads/writes via methods | Unit-testable independence and reset; Phase 4 reads it |
| Combo contents | UI (from metadata) | — | Dynamic from `VariableInfo.profiles` |
| Library-change notification | UI (Qt Signal SetupTab -> tab) | Backend remains source of truth via `get_library_metadata()` | Backend Protocol has no events; avoid growing it |
| Range computation, stats, number formatting | Pure Qt-free helpers | UI applies results | Deterministic, testable without Qt |
| Plot rendering | UI (pyqtgraph) | — | Display only; never real-time loop |
| Real-time buffer | Out of scope (Phase 4+) | — | PERT-06 |

## Standard Stack

### Core
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| PySide6 | 6.11.2 installed (pyproject `>=6.7`) | Widgets, signals | Project mandate `[VERIFIED: pip list]` |
| pyqtgraph | 0.14.0 installed (pyproject `>=0.13`) | Mini and detail plots | Project mandate; `PlotWidget`, `InfiniteLine`, `TextItem` `[VERIFIED: local probe]` |
| numpy | 2.5.3 installed | Waveform arrays | Already used by library service |

### Supporting
| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| pytest / pytest-qt | 9.1.1 / 4.5.0 | TDD, `qtbot`, `qtbot.waitSignal` | All tests; offscreen set in `tests/conftest.py` |

### Alternatives Considered
| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| N `PlotWidget` minis | One `GraphicsLayoutWidget` with N plots | Awkward inside a QScrollArea of row cards with per-row layout; rejected. Per-row `PlotWidget` is simplest and measured fine |
| QPainter custom sparkline | pyqtgraph mini | More code, loses `getData()` testability |
| Backend event API | Qt Signal from SetupTab | Backend Protocol stays minimal; chosen |

**Installation:** none. Add nothing to `pyproject.toml` (CLAUDE.md: no new frameworks without need).

## Package Legitimacy Audit

No new external packages are installed in this phase; all libraries are existing project dependencies already present in the environment. slopcheck not run (nothing to check).

**Packages removed:** none. **Packages flagged [SUS]:** none.

## Architecture Patterns

### System Architecture Diagram

```
SetupTab ──load_library()/clear_library()──► BackendInterface ──► LoadedLibrary (waveforms, read-only)
   │  (emit library_changed AFTER every path: valid / invalid / exception / replace-clear)
   ▼
MainWindow wiring ──► PerturbationsTab.refresh_from_backend()
                          │ metadata = backend.get_library_metadata()
                          ├─ None ──► empty page (heading by status: NOT LOADED vs INVALID)
                          └─ metadata ──► SelectionModel(metadata) [all None] ; rebuild rows ; focus row 0
                                              │
   combo.activated(index) ─► model.select(var, profile|None) ─► row.update_mini(backend.get_waveform)
   row click / combo change ─► set_focus(var) ─► _refresh_detail()
                                              ▼
              detail header + stats + curve + limit lines + explicit view range / "No perturbation"
```

### Recommended Project Structure
```
src/perturbation_ui/
├── backend/
│   ├── interface.py            # + get_waveform
│   ├── mock_backend.py         # + get_waveform
│   ├── selection.py            # NEW Qt-free SelectionModel
│   └── library/preview.py      # NEW Qt-free: waveform_stats, compute_y_range, format helpers
└── widgets/tabs/
    ├── perturbations_tab.py    # REWRITE: stack + splitter + refresh_from_backend
    └── perturbations_parts.py  # NEW (optional): VariableRow, DetailPanel (split for file size)
tests/
├── test_selection_model.py, test_preview_helpers.py, test_backend_waveforms.py,
└── test_perturbations_tab.py
```
Put Qt-free helpers inside `backend/` so `test_backend_package_is_qt_free` automatically enforces Qt-freeness. Note `test_library_service_never_extracts...` asserts >= 6 modules under `backend/library` and bans names like `extract`/`load_all` there: avoid identifiers named `extract` in `backend/library/` (call it `get_waveform`, not `extract_waveform`).

### Pattern 1: Read-only waveform accessor
```python
# interface.py (numpy under TYPE_CHECKING, as models.py does)
def get_waveform(self, variable: str, profile: str) -> np.ndarray:
    """Read-only float64 array of length sample_count for (variable, profile).
    Raises KeyError if no library is loaded or the pair does not exist."""
    ...

# mock_backend.py
def get_waveform(self, variable, profile):
    if self._library is None:
        raise KeyError((variable, profile))
    return self._library.waveforms[(variable, profile)]   # already writeable=False (waveforms.py:253)
```
Arrays are already `flags.writeable = False` `[VERIFIED: waveforms.py:253]`, so returning the stored array is safe and zero-copy. Missing pair raises (UI-SPEC: a missing waveform is a programming error and must raise, not render). `runtime_checkable` Protocol checks only method presence, so `StubBackend` in `tests/conftest.py` must gain `get_waveform` (give it a `waveforms: dict = field(default_factory=dict)` field) or `isinstance` checks/existing tests break.

### Pattern 2: Qt-free SelectionModel
```python
class SelectionModel:
    def __init__(self, metadata: LibraryMetadata) -> None:
        self._profiles = {v.name: v.profiles for v in metadata.variables}
        self._order = tuple(v.name for v in metadata.variables)
        self._sel: dict[str, str | None] = dict.fromkeys(self._order)   # D-02
    def select(self, variable: str, profile: str | None) -> None:
        if profile is not None and profile not in self._profiles[variable]:
            raise ValueError(...)            # KeyError for unknown variable
        self._sel[variable] = profile
    def get(self, variable) -> str | None: ...
    def selections(self) -> tuple[tuple[str, str | None], ...]:   # manifest order; Phase 4 input
        return tuple((n, self._sel[n]) for n in self._order)
    def reset(self) -> None: self._sel = dict.fromkeys(self._order)
```
The tab creates a **new** model on every library change (discarding the old), which makes D-09 true by construction (including Reload of an identical library). Identity is `(variable, profile)`; never key by profile alone (CLAUDE.md).

### Pattern 3: Library-change notification
`SetupTab` gains `library_changed = Signal()`. Emit exactly once at the end of: valid render, invalid render, unexpected-exception path (after `_finish_validating`, before/after modal; before the modal is better so the tab is already consistent), and replace-clear. The tab does NOT trust the signal payload: it re-reads `backend.get_library_metadata()`. The tab needs the status to choose the empty heading (`No library loaded` vs `Library Invalid`): either pass a payload `Signal(str)` carrying the status string (STATUS_* constants live in setup_tab) or have the tab treat "metadata None after a failed load" as INVALID. Recommended: `library_changed = Signal(str)` carrying the `STATUS_*` value; `PerturbationsTab.refresh_from_backend(status: str | None = None)`; with no argument it uses metadata only (NOT LOADED). `MainWindow._build_tabs` must stop using `tab_class()` blindly: construct SetupTab and PerturbationsTab explicitly with backend, then `setup.library_changed.connect(perturb.on_library_changed)`. Keep `TAB_SPECS` shape (tests rely on classes/labels). Note MockBackend sets `_library=None` before parsing, so after an INVALID reload the metadata is already None (LIB-08) — consistent with D-11.

Caveat: `SetupTab._on_load_clicked` runs synchronously with `processEvents()`; during VALIDATING the old rows remain until the signal fires. Acceptable (single-threaded, user cannot click the other tab mid-parse).

### Pattern 4: Mini plot (static sparkline)
```python
w = pg.PlotWidget(background="#ffffff")
w.setFixedSize(160, 56)
w.setMouseEnabled(False, False); w.setMenuEnabled(False); w.hideButtons()
w.hideAxis("left"); w.hideAxis("bottom")
w.setAntialiasing(True)
curve = w.plot(y, pen=pg.mkPen("#2f6fed", width=1))     # pen cosmetic by default for width 1
curve.setClipToView(True); curve.setDownsampling(auto=True, method="peak")
w.getViewBox().setYRange(ymin, ymax, padding=0)         # explicit, see Pattern 6
```
Use `x = np.arange(n) / fs` (D-20: `t[i] = i / sample_rate_hz`); pass `x` explicitly. Create the curve once per row and use `curve.setData(...)` / `curve.clear()` for updates rather than recreating items. Use `method="peak"` so downsampling keeps spikes. Also `w.setInteractive`-style hardening: `vb.setMouseEnabled(False, False)` and `vb.setMenuEnabled(False)`; to be safe also disable wheel by `w.setAttribute(Qt.WA_TransparentForMouseEvents)` is NOT recommended because row click must still focus — instead install row click handling by an event filter on the row frame or override `mousePressEvent` on a subclass `MiniPlot(pg.PlotWidget)` that forwards to the row (a `PlotWidget` swallows presses in its scene). Recommended: `MiniPlot.mousePressEvent` emits a `clicked` Signal; row connects to focus.

Performance `[VERIFIED: local probe]`: 30 mini `PlotWidget`s with 20,000-sample curves constructed in ~0.57 s total offscreen. Fine for the target 3–30 variables x 200–20,000 samples. Rows are rebuilt only on library change.

### Pattern 5: "None" state
Keep the curve but call `curve.clear()`/`setData([], [])` and show a `pg.TextItem("No perturbation", color="#5c5c5c", anchor=(0.5, 0.5))`, with the view range fixed to e.g. `(0,1)x(0,1)` and the text positioned at (0.5, 0.5), so it is centered. Alternative for minis (lower risk): overlay a `QLabel` (`miniNoPerturbation`) on top of the plot via a child widget layout; UI-SPEC allows either. TextItems inside a ViewBox scale oddly if the view range changes — pin the range, or use `pg.TextItem` with `ignoreTransform`-free anchoring; a child `QLabel` centered with `setAlignment(Qt.AlignCenter)` over a `QStackedLayout` (plot page vs label page) is the most robust and easiest to assert in tests (`isVisible()`, `.text()`). **Recommendation: use a `QStackedLayout` per mini (page 0 PlotWidget, page 1 QLabel), and for the detail plot the same (plot page / None page with two labels).** This also guarantees no flat-zero line can exist for None, since the plot page is hidden and the curve is cleared.

### Pattern 6: Explicit range including limits (U-02, flat waveforms)
```python
def compute_y_range(values, lo=None, hi=None, pad_frac=0.08, min_half_span=1.0):
    vmin, vmax = float(np.min(values)), float(np.max(values))
    if lo is not None: vmin = min(vmin, lo)       # detail only; minis pass lo=hi=None
    if hi is not None: vmax = max(vmax, hi)
    if vmax - vmin < 2 * min_half_span * 1e-12 or vmax == vmin:
        c = vmin; return (c - min_half_span, c + min_half_span)   # flat -> +/-1 unit (UI-SPEC)
    pad = (vmax - vmin) * pad_frac
    return (vmin - pad, vmax + pad)
```
Apply: `vb.setYRange(y0, y1, padding=0)`, `vb.setXRange(0, (n-1)/fs, padding=0.02)` (or `0..duration`). Disable auto-range on the detail ViewBox (`vb.disableAutoRange()`) so a later zoom/pan is not fought by auto-range, and **Reset View simply re-runs `_apply_detail_range()`** (same call used on focus change). `ViewBox.autoRange()` would exclude the `ignoreBounds=True` limit lines `[VERIFIED: local probe: addItem(line, ignoreBounds=True)]`, so do not use it for U-02. "Flat" check: use `vmax - vmin == 0` or a tiny tolerance; a constant non-zero waveform also gets ±1 unit around it.

Minis: pass no limits (D-08 says auto-range own y), pad 8%, same min span.

### Pattern 7: Detail plot
```python
d = pg.PlotWidget(background="#ffffff")
d.setMouseEnabled(True, True); d.setMenuEnabled(False)
d.showGrid(x=True, y=True, alpha=0.5)
d.setLabel("bottom", "Time", units="s")
d.setLabel("left", variable_name, units=unit)         # re-set per focus
limit = pg.InfiniteLine(pos=hi, angle=0, movable=False,
        pen=pg.mkPen("#b26a00", width=1, style=Qt.PenStyle.DashLine),
        label=f"max {fmt(hi)} {unit}",
        labelOpts={"position": 0.95, "color": "#b26a00", "anchors": [(1, 1), (1, 1)]})
d.addItem(limit, ignoreBounds=True)
```
Keep two reusable `InfiniteLine`s (min and max) and toggle `setVisible`/`setValue`/label text per focus rather than adding/removing items (`label.setText(...)` via `line.label.setFormat`/`line.label.setText`; simplest: remove and re-add when the focus changes, tracked in a list `self._limit_lines`; tests assert `len(self._limit_lines)` and `line.value()`). Left-axis label with `units=` triggers SI prefix scaling (e.g. `N` is fine, but values like 0.002 can show as "mN"); to keep ticks literal, call `d.getAxis("left").enableAutoSIPrefix(False)` and `setLabel(text, units=unit)` `[ASSUMED: AxisItem.enableAutoSIPrefix exists in 0.13/0.14; verify at implementation]`.

Detail needs `ViewBox.setLimits` NOT required. Reset View button: `clicked -> self._apply_detail_range()`; disabled for None.

### Pattern 8: Focus and row card
Row = `QFrame#variableRow` with `focused` dynamic property; on change do `style().unpolish(row); style().polish(row)`. `DetailPanel` renders from `(variable_info, profile, array | None)`. A single method `PerturbationsTab._refresh_detail()` is the only writer of the detail panel, which is what guarantees PERT-04 "stay in sync". Row clicks: override `mousePressEvent` on the row frame (name/unit labels pass clicks through to the parent by default for QLabel); `MiniPlot` forwards clicks; the combo emits `activated` when the user selects (do **not** use `currentIndexChanged` for programmatic resets — use `activated(int)` for user changes, so building rows/reset does not fire handlers; alternatively block signals while building). Combo item userData: `None` for None, profile id string otherwise (`addItem("None", None)`, `addItem(pid, pid)`; read via `currentData()`). Clicking the combo itself focuses the row: install an event filter on the combo for `MouseButtonPress`/`FocusIn` returning False, calling `focus(variable)`.

Tooltip / accessibility (UI-SPEC): `combo.setToolTip(f"Perturbation profile for {name}")`, `combo.setAccessibleName(f"{name} profile")`, row `setAccessibleName(f"{name}, {unit}, {sel or 'None'}")` updated on change (recommend updating on each change; test it).

### Pattern 9: Responsive splitter (U-03)
`QSplitter(Qt.Horizontal)`, `setChildrenCollapsible(False)`, `setHandleWidth(8)`, `setSizes([450, 550])`. Switch orientation in the tab's `resizeEvent`: `splitter.setOrientation(Qt.Vertical if self.width() < 900 else Qt.Horizontal)` (guard to only call when it would change). The row list minimum width (520) would otherwise force horizontal overflow, so the orientation switch must also relax the minimum width in vertical mode (set min widths only when horizontal). The 24px outer margins count toward the width; compare `self.width()`. MainWindow minimum is 1024, so the stacked layout is reachable only when a tab is narrower than window (it is not today) — still implement and test via `tab.resize(800, 600)` + `tab.show()`, asserting `splitter.orientation()`.

### Number formatting helpers (Qt-free, unit-tested)
- stats: `f"{v:.2f}"` with `-` replaced by U+2212; avoid `-0.00`: normalize `v == 0 -> 0.0` before format and map a result of `"-0.00"` to `"0.00"` (rounding of tiny negatives gives `-0.00`).
- sample rate: `f"{hz:g} Hz"`; duration: `f"{s:g}"` loses `.0` (2.0 -> "2"), so UI-SPEC format needs a helper: `text = f"{s:.10g}"; if "." not in text and "e" not in text: text += ".0"`. Header: `f"{name} · profile {pid} · {unit} · {hz:g} Hz · {dur} s · {n} samples"`. Note Setup tab uses `:g` for duration (`2 s`); Phase 3 intentionally differs (`2.0 s`) per UI-SPEC.
- |peak| = `max(abs(min), abs(max))`.

### Anti-Patterns to Avoid
- Calling `ViewBox.autoRange()`/`enableAutoRange` on the detail plot expecting limit lines in range (they are `ignoreBounds`).
- Setting `pg.setConfigOption(...)` globally (UI-SPEC and test isolation) — pass `background=` to each widget.
- Drawing a zero line / `plot([0]*n)` for None (D-13); None must hide the plot page.
- Keying selection by profile letter alone; hard-coding A–F anywhere in widgets.
- Importing `LoadedLibrary` or `mock_backend` in `widgets/` (architecture guard), or importing PySide6 in `backend/`.
- Giving `PerturbationsTab` a `QMessageBox` or file access; reading CSVs in the UI.
- Mutating arrays returned by the backend (read-only; `setData` copies are not needed, pyqtgraph does not write to them).

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Downsampling long waveforms | Custom decimation | `PlotDataItem.setDownsampling(auto=True, method="peak")` + `setClipToView(True)` | Built in, peak-preserving |
| Zoom/pan with mouse | Custom event handlers | pyqtgraph `ViewBox` default PanMode | Standard |
| Dashed labelled limit lines | Custom QGraphicsItem | `pg.InfiniteLine(angle=0, label=...)` | Built in |
| Tab stack empty/content | Show/hide juggling | `QStackedLayout` | Mutually exclusive pages |
| Scrolling many rows | Custom scroller | `QScrollArea` (widgetResizable) | Per UI-SPEC |

**Key insight:** the only genuinely custom logic is range computation, number formatting and the selection model; keep these pure and Qt-free so they are exhaustively unit-testable.

## Runtime State Inventory

Not applicable (greenfield feature phase; no rename/refactor/migration).

## Common Pitfalls

### Pitfall 1: Limit lines not in view after Reset
**What goes wrong:** Amber lines off-screen when waveform is small relative to limits. **Why:** `ignoreBounds=True` excludes them from auto-range. **Avoid:** explicit `compute_y_range` including limits; Reset View re-applies it. **Warning sign:** test with force_x profile whose peak < 20 and assert `viewRange()[1]` contains -20 and 20.

### Pitfall 2: Flat-waveform degenerate range
**What goes wrong:** All-zero profile A gives a zero-height range (pyqtgraph pads oddly / jumps). **Avoid:** ±1 min half-span in `compute_y_range`; assert range is `(-1, 1)` for zeros.

### Pitfall 3: Signal feedback on programmatic combo changes
**What goes wrong:** Resetting/building rows fires `currentIndexChanged` and mutates the new model or focus. **Avoid:** use `activated` (user-only), or `blockSignals` while building; build rows from the model state after model creation.

### Pitfall 4: Row focus lost to child widgets
**What goes wrong:** Clicking the mini-plot (scene swallows presses) or name label does not focus. **Avoid:** `MiniPlot` subclass with click Signal; labels set `WA_TransparentForMouseEvents`; test by `qtbot.mouseClick` on each child.

### Pitfall 5: Stale unpolished focus style
**What goes wrong:** Dynamic property changes do not restyle. **Avoid:** `unpolish/polish` after `setProperty("focused", ...)`; tests read the property (not pixels).

### Pitfall 6: `getData()` returns processed (downsampled/clipped) data
**What goes wrong:** Equality test against CSV fails when downsampling/clipToView is active (data may be reduced to view width). **Avoid:** in tests assert on raw `curve.xData/yData` (`PlotDataItem.yData`), or `curve.getData()` with downsampling disabled for the test; in probe, 20,000 samples came back un-reduced offscreen with no visible window, but do not rely on that `[VERIFIED: local probe, behaviour may differ when shown]`. Recommend a thin accessor on the row/detail widget (`displayed_waveform() -> np.ndarray | None`) that returns `curve.yData`, and have tests use it for the PERT-02/03/04 exactness assertions (`np.array_equal` against `backend.get_waveform`, and against the CSV values parsed independently in the test).

### Pitfall 7: Existing tests assume a placeholder in the Perturbations tab
`tests/test_tabs.py::test_every_tab_has_descriptive_placeholder` and `test_placeholder_copy_has_no_roadmap_references` loop over tabs 1..4 and require a `placeholderMessage` label containing the tab name. The new tab has no placeholder, so these tests must be updated in the same plan (loop from tab index 2; leave Perturbations to its own tests). `test_every_tab_is_switchable` requires the tab `isVisible()` after show: fine.

### Pitfall 8: Architecture guard collisions
`widgets/` may not import `mock_backend`; `backend/` may not import PySide6; `backend/library/` may not use identifiers `extract`, `load_all`, etc. `test_mock_backend_imported_only_by_composition_root`: tests may import MockBackend (tests are not under `src/`), widgets must not.

### Pitfall 9: Reload of an identical library must still reset
Do not diff old/new metadata to skip rebuilds; always rebuild and reset on every `library_changed` (D-09).

### Pitfall 10: Hidden-widget size in offscreen tests
Un-shown widgets report default sizes; `isVisible()` is False for children of a hidden parent. In tests use `tab.show(); qtbot.waitExposed(tab)` for visibility and splitter-orientation assertions, and `isHidden()`/`isVisibleTo(tab)` otherwise.

## Code Examples

### Qt Signal wiring in MainWindow
```python
def _build_tabs(self) -> None:
    setup = SetupTab(self.backend)
    perturbations = PerturbationsTab(self.backend)
    setup.library_changed.connect(perturbations.on_library_changed)
    # keep TAB_SPECS order/labels; construct via a factory dict or explicit adds
```
Keep `TAB_SPECS` (tests import classes/labels); a small `_make_tab(tab_class)` mapping with the two backend-aware classes is fine.

### Test: independence (PERT-01) and reset (D-09), Qt-free
```python
def test_selection_independent(metadata):
    m = SelectionModel(metadata)
    m.select("force_x", "C")
    assert m.get("force_y") is None and m.get("elbow_torque") is None
def test_rejects_profile_variable_lacks(metadata):
    with pytest.raises(ValueError): SelectionModel(metadata).select("elbow_torque", "B")
```

### Test: exact waveform in a mini and detail (PERT-02/03/04)
```python
def test_selection_renders_exact_column(qtbot, loaded_tab):          # tab built over MockBackend + sample ZIP
    tab, backend = loaded_tab
    row = tab.row("force_x"); row.combo.setCurrentIndex(row.combo.findData("C")); row.combo.activated.emit(row.combo.currentIndex())
    expected = backend.get_waveform("force_x", "C")
    assert np.array_equal(row.mini_waveform(), expected)
    assert np.array_equal(tab.detail_waveform(), expected)
```
Prefer `qtbot` interactions that fire `activated` (e.g. `combo.activated.emit(i)` after `setCurrentIndex(i)`), since `QTest.keyClick` on offscreen combos is flaky.

### Test: library change
```python
with qtbot.waitSignal(setup.library_changed): setup._on_load_clicked()
```
Or drive `tab.on_library_changed(STATUS_VALID)` directly with a `StubBackend` whose `metadata` and `waveforms` are set; no ZIP needed for most tab tests (build `LibraryMetadata`/`VariableInfo` by hand in a fixture).

## State of the Art

| Old Approach | Current Approach | Impact |
|--------------|------------------|--------|
| `pg.setConfigOption` global styling | Per-widget `PlotWidget(background=...)` | Test isolation (UI-SPEC) |
| pyqtgraph 0.13 | 0.14.0 installed | API used here is stable across both; `PlotDataItem.setDownsampling/setClipToView`, `InfiniteLine` `[VERIFIED: local probe on 0.14.0]` |

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | `AxisItem.enableAutoSIPrefix(False)` exists and prevents "mN"-style rescaling | Pattern 7 | Tick labels rescaled; cosmetic; verify when implementing |
| A2 | `QPlotWidget` child presses are swallowed by the graphics scene so a subclass override is needed for row focus | Pattern 4/Pitfall 4 | Extra code unnecessary; test with `qtbot.mouseClick` decides |
| A3 | `getData()` may return downsampled data when shown | Pitfall 6 | Tests would use raw `yData` anyway; low risk |

## Open Questions (RESOLVED)

1. **Status payload for the empty heading**
   - Known: UI-SPEC wants `No library loaded` for NOT LOADED and `Library Invalid` for INVALID.
   - Unclear: backend exposes only metadata-or-None.
   - Recommendation: `library_changed = Signal(str)` carrying the `STATUS_*` string (decided above); default (no status) = NOT LOADED.
   - RESOLVED: adopted by plan 03-03 (`SetupTab.library_changed = Signal(str)` carrying `STATUS_*`).
2. **Amber `#b26a00` contrast (4.2:1 at 12px)** — locked by U-02; leave unless the user changes it.
   - RESOLVED: U-02 (user-confirmed 2026-10-01) keeps `#b26a00`; the contrast note is recorded in 03-UI-SPEC.md.
3. **Where `compute_y_range`/format helpers live** — recommended `backend/library/preview.py`? Better outside `library/` (its guard tests scan it): use `backend/preview.py` to avoid the `>= 6 modules` and banned-name checks being affected.
   - RESOLVED: plans 03-02 and 03-06 use `backend/preview.py`.

## Environment Availability

| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| Python | all | yes | 3.12.10 | — |
| PySide6 | UI | yes | 6.11.2 | — |
| pyqtgraph | plots | yes | 0.14.0 | — |
| numpy | arrays | yes | 2.5.3 | — |
| pytest / pytest-qt | tests | yes | 9.1.1 / 4.5.0 | — |
| Display server | tests | not needed | `QT_QPA_PLATFORM=offscreen` set in conftest | — |

No missing dependencies.

## Validation Architecture

### Test Framework
| Property | Value |
|----------|-------|
| Framework | pytest 9.1.1 + pytest-qt 4.5.0 (qt_api=pyside6) |
| Config file | `pyproject.toml` `[tool.pytest.ini_options]` (testpaths=tests, pythonpath=src) |
| Quick run command | `python -m pytest tests/test_selection_model.py tests/test_preview_helpers.py tests/test_perturbations_tab.py -x` |
| Full suite command | `python -m pytest` |

### Phase Requirements -> Test Map
| Req ID | Behavior | Test Type | Automated Command | File Exists? |
|--------|----------|-----------|-------------------|-------------|
| PERT-01 | Independent per-variable select; combos contain only that variable's profiles + None, first = None; no hardcoded A–F | unit + widget | `pytest tests/test_selection_model.py tests/test_perturbations_tab.py -k "independent or combo" -x` | Wave 0 |
| PERT-02 | `get_waveform` returns exact read-only CSV column; KeyError for missing; Stub/Mock parity; displayed data equals backend array | unit + widget | `pytest tests/test_backend_waveforms.py tests/test_perturbations_tab.py -k exact -x` | Wave 0 |
| PERT-03 | Mini plot shows selected waveform; None shows "No perturbation" and no curve data | widget | `pytest tests/test_perturbations_tab.py -k mini -x` | Wave 0 |
| PERT-04 | Detail follows focus (click row / change combo); limit lines only when declared; Reset View range includes limits; flat -> ±1 | widget + unit | `pytest tests/test_perturbations_tab.py tests/test_preview_helpers.py -k "detail or range or limit" -x` | Wave 0 |
| PERT-05 | Header text `force_x · profile C · N · 100 Hz · 2.0 s · 200 samples`; stats format (U+2212, 2dp, `0.00` for zeros); None header/ stats hidden | unit + widget | `pytest tests/test_preview_helpers.py tests/test_perturbations_tab.py -k "header or stats" -x` | Wave 0 |
| D-09..D-11 | Library change/reload/clear resets to None, refocuses first, empty page by status | widget | `pytest tests/test_perturbations_tab.py -k "library_change or empty" -x` | Wave 0 |
| Guard | Backend Qt-free, widgets don't import mock/ROS | existing | `pytest tests/test_architecture.py` | exists |
| Shell | MainWindow wiring: load valid ZIP in Setup -> Perturbations content page | integration | `pytest tests/test_perturbations_tab.py -k integration -x` | Wave 0 |

### Sampling Rate
- **Per task commit:** the quick run command (RED then GREEN commits per TDD mode)
- **Per wave merge:** `python -m pytest`
- **Phase gate:** full suite green plus a manual check with `examples/sample_library` (elbow_torque combo = None, A, C, D; force_y no limit lines; force_y profile A flat trace distinct from None)

### Wave 0 Gaps
- [ ] `tests/test_selection_model.py`, `tests/test_preview_helpers.py`, `tests/test_backend_waveforms.py`, `tests/test_perturbations_tab.py`
- [ ] `tests/conftest.py`: `StubBackend.get_waveform` + `waveforms` field; a `sample_metadata`/`sample_waveforms` fixture (3 variables, one with profile subset, one without limits)
- [ ] Update `tests/test_tabs.py` placeholder loops to skip the Perturbations tab
- [ ] No framework install required

## Security Domain

Local desktop app, no network/auth. Applicable ASVS: V5 Input Validation only, and it is already handled upstream (library validation in Phase 2; unchanged). Phase 3 consumes only validated data.

| Pattern | STRIDE | Mitigation |
|---------|--------|------------|
| Archive-controlled variable names/units rendered in labels (rich-text injection) | Tampering | `setTextFormat(Qt.PlainText)` on every label that shows variable name/unit/header (Phase 2 precedent); if the header uses two styles via rich text, escape with `html.escape` |
| UI mutating shared waveform arrays | Tampering | Arrays are read-only (`writeable=False`); never call in-place ops on them |
| Hardware | — | None touched; mock only |

Note on the header: UI-SPEC asks for a Heading first segment + muted rest. Prefer two `QLabel`s (plain text) over rich text to avoid injection from names/units.

## Sources

### Primary (HIGH confidence)
- Local probe of pyqtgraph 0.14.0 / PySide6 6.11.2 offscreen (this session): mini construction timing, `getData`, `InfiniteLine` label, `addItem(ignoreBounds=True)`, `setYRange` padding.
- Codebase: `interface.py`, `mock_backend.py`, `models.py`, `waveforms.py:253`, `setup_tab.py`, `main_window.py`, `tests/conftest.py`, `tests/test_architecture.py`, `tests/test_tabs.py`.
- 03-CONTEXT.md, 03-UI-SPEC.md.

### Secondary / Tertiary
- Training knowledge of pyqtgraph API details marked `[ASSUMED]` above (A1–A3). Context7/web lookups were not run; the local probe on the installed version served as verification.

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH — no new packages; versions verified locally.
- Architecture: HIGH — derived from existing code and guard tests.
- Pitfalls: MEDIUM-HIGH — range/ignoreBounds probed; click-swallowing and SI-prefix items flagged ASSUMED.

**Research date:** 2026-10-01
**Valid until:** 2026-10-31

## Project Constraints (from CLAUDE.md)
- UI never the real-time loop; no CSV parsing/filesystem/blocking I/O in UI beyond display; waveforms prepared before RT (nothing here touches RT).
- `(variable, perturbation_id)` identity; never hard-code variable count or profile letters; controls generated from metadata.
- UI depends only on `BackendInterface` (constructor-injected); no ROS 2 imports in UI; no new frameworks.
- Invalid libraries cannot reach READY/this tab's content; never repair.
- pytest for Python; every phase needs automated tests and verification evidence; do not expand scope (no PERT-06, no state machine).
- No hardware interaction; mock only. GSD workflow for all edits.
