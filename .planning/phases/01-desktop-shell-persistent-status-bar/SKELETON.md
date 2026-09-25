# Walking Skeleton — ExpMaster (Perturbation Experiment Control Platform)

**Phase:** 1
**Generated:** 2026-09-24

> Desktop-application adaptation of the GSD skeleton template: "routing" means tab
> navigation, "database round-trip" means a real call through the abstract backend
> interface, and "deployment" means a documented local launch command.

## Capability Proven End-to-End

A researcher runs one documented command, the ExpMaster window opens on the Setup tab, and
the persistent status strip above the tabs displays experiment state, hardware state,
controller state, recording state and trial number that were fetched at runtime through the
abstract backend interface — with a visible, greyed-out ABORT control.

## Architectural Decisions

> This table is a contract. Phases 2-5 build on it and must not renegotiate it. If reality
> diverges during execution, stop and surface the divergence rather than editing the table.

| Decision | Choice | Rationale |
|---|---|---|
| Language / runtime | Python >= 3.10 | Locked by CLAUDE.md tech direction; matches the future rclpy adapter's runtime. |
| GUI framework | PySide6 (Qt 6), `QMainWindow` shell | Locked by CLAUDE.md. Official Qt for Python bindings, LGPL, same API surface the lab's future ROS 2 tooling can use. |
| Charting layer | pyqtgraph (declared in `pyproject.toml`, unused until the waveform preview slice) | Locked by CLAUDE.md. Declaring it now fixes the stack; it adds no runtime cost while unused. |
| Shell structure | `QMainWindow` -> central `QWidget` (objectName `centralWidget`) with a `QVBoxLayout` holding `[StatusBanner, bannerSeparator, QTabWidget]` | D-01: the status strip must be a sibling of the tab widget, never a child, so it is structurally impossible for navigation to hide the ABORT control. Native `QStatusBar` was rejected — insufficient prominence for a safety control. |
| Tab registry | Module-level ordered `TAB_SPECS: list[tuple[type[QWidget], str]]` in `main_window.py`, consumed by `MainWindow._build_tabs()` | Adding or filling a tab is a one-line registry change plus a self-contained module; shell code never changes again. |
| Tab modules | One `QWidget` subclass per file under `widgets/tabs/`, even for placeholders | Phases 2-5 edit only the tab module they own; no merge contention on shell files. |
| UI/backend boundary | `BackendInterface` as a `@runtime_checkable` `typing.Protocol` in `backend/interface.py`; backends are **constructor-injected**, never imported by widgets | UISH-03. A Protocol keeps the future rclpy adapter free of inheritance coupling, and injection keeps `widgets/` importable without any backend at all. |
| Composition root | `main.py` is the ONLY module permitted to import a concrete backend (`MockBackend`) | Single, auditable place where the mock -> rclpy swap happens in v2. Enforced by `tests/test_architecture.py`. |
| Backend package purity | Nothing under `backend/` may import PySide6 | Keeps the contract usable from a future non-GUI / real-time-adjacent adapter. Enforced by the AST guard. |
| Experiment state representation | `get_experiment_state() -> str` in v1 | Phase 5 may narrow this to a `str`-based `Enum`, which remains display-compatible with the status strip — no UI change required. |
| Directory layout | `src/` layout: `src/perturbation_ui/{main,main_window}.py`, `backend/`, `widgets/`, `widgets/tabs/`; tests in top-level `tests/` | Standard PySide6 community layout; `src/` prevents accidental imports of an uninstalled package. |
| Build backend | hatchling, `pyproject.toml` only | Minimal, no `setup.py`, no extra config files. |
| Test stack | pytest + pytest-qt (`qt_api = "pyside6"`), `pythonpath = ["src"]`, `QT_QPA_PLATFORM=offscreen` defaulted in `tests/conftest.py` | pytest-qt is the maintained standard for PySide6; offscreen keeps the whole suite headless and CI-safe. |
| Launch command ("deployment") | `pip install -e ".[dev]"` then `python -m perturbation_ui` (console script `expmaster` also declared) | Lab workstations run the app locally; there is no server deployment target in this project. |
| Status values in v1 | Honest stub text: `N/A (mock)`, `NOT RECORDING`, `IDLE`, `Trial: —` | D-03/D-04. Safety-relevant UI must never display invented copy that could be mistaken for live hardware state. |
| ABORT control in v1 | Present, prominent, right-anchored, `setEnabled(False)`, tooltip-explained, fixed size policy, no `clicked` connection | D-02. Phase 5 enables it with `setEnabled(True)` and zero layout change. Never labelled "E-STOP"/"EMERGENCY". |

## Stack Touched in Phase 1

- [x] Project scaffold — `pyproject.toml` (hatchling, deps, `[tool.pytest.ini_options]`), `src/` package, `tests/` with pytest + pytest-qt
  - Evidence: `python -m pytest -v` (2026-09-25) collects 35 items from `tests/` via `configfile: pyproject.toml`, `testpaths: tests`, and exits `35 passed in 0.14s`, proving the hatchling `src/` scaffold and pytest/pytest-qt harness are installed and wired correctly.
- [x] Navigation ("routing") — `QTabWidget` with all five tabs present, labelled and switchable: Setup, Perturbations, Live Monitor, Safety, Results
  - Evidence: `tests/test_tabs.py` (7 tests, part of the 35/35 green run) plus the Plan 01-04 headless launch check against the real `MainWindow` + `MockBackend` code path, which printed `TAB_LABELS: ['Setup', 'Perturbations', 'Live Monitor', 'Safety', 'Results']`.
- [x] Backend round-trip ("database read/write") — `StatusBanner.refresh_from_backend()` calls all six `BackendInterface` getters on the injected backend; proven non-hardcoded by rendering two different backends (`MockBackend` and `StubBackend`) to different displayed values
  - Evidence: `tests/test_status_banner.py` (10 tests) and `tests/test_shell_smoke.py` (7 tests) assert `MockBackend` and `StubBackend` (`tests/conftest.py`) render distinct field text through the same `StatusBanner`; the Plan 01-04 headless check independently confirmed `MockBackend` values (`STATUS_VALUES: {'hardware': 'N/A (mock)', 'controller': 'N/A (mock)', 'recording': 'NOT RECORDING', 'experiment': 'IDLE', 'trial': '—'}`).
- [x] UI wired to the interface — the status strip and the ABORT control reflect backend-interface state, not literals in the widget (enforced by a source-level assertion plus the AST guard)
  - Evidence: `tests/test_status_banner.py::test_no_hardcoded_state_strings_in_source` (source-level assertion) plus `tests/test_architecture.py` (5 AST-guard tests, part of the 35/35 green run) enforcing no ROS 2 imports in UI code and no direct concrete-backend imports outside `main.py`.
- [x] Launch ("deployment") — `python -m perturbation_ui` documented in README and exercised headlessly in Plan 01-04
  - Evidence: `README.md` "## Running" section documents `pip install -e ".[dev]"` then `python -m perturbation_ui`; Plan 01-04 exercised the equivalent code path headlessly with `QT_QPA_PLATFORM=offscreen`, constructing `MainWindow(MockBackend())` directly and confirming `WINDOW_TITLE: ExpMaster`, `ABORT_ENABLED: False`.

## Out of Scope (Deferred to Later Slices)

Explicitly NOT in the skeleton. Later phases must not treat any of these as Phase 1 debt:

- Library loading, manifest parsing, CSV reading, or any filesystem access (Phase 2)
- Any validation logic whatsoever (Phase 2)
- Variable/profile discovery and per-variable selectors (Phases 2-3)
- Waveform extraction, pyqtgraph previews, unit/rate/duration metadata display (Phase 3)
- The immutable experiment snapshot / prepared buffer (Phase 4)
- The experiment state machine, state transitions, arming, running, aborting — the ABORT
  button stays inert and the status strip stays static in Phase 1 (Phase 5)
- Any real Setup-tab session configuration or connection-status UI (Phase 2)
- ROS 2 / rclpy adapter, ros2_control C++ controller, real or simulated hardware (v2)
- Live Monitor graphs, Safety-tab live limits/watchdog, Results browsing/export (v2)
- Colour semantics for status chips — Phase 1 ships neutral chips with objectName-scoped
  styling hooks so Phase 5 can colour-code by state without touching layout code
- Persistence of window geometry, themes, user preferences (not requested)

## Subsequent Slice Plan

Each later phase adds one vertical slice on top of this skeleton without altering the
architectural decisions above:

- **Phase 2:** A researcher points the Setup tab at a mock library directory and the app
  loads and strictly validates it, listing the dynamically discovered variables and profiles
  (extends `BackendInterface` with library-loading methods; no shell changes).
- **Phase 3:** A researcher independently picks A-F/None per variable in the Perturbations
  tab and sees the exact matching waveform previewed, small per row and large in detail
  (first use of pyqtgraph; fills `perturbations_tab.py` only).
- **Phase 4:** Selections are assembled into an immutable experiment snapshot with a common
  time axis and deterministic variable ordering.
- **Phase 5:** The full experiment state machine runs against a mock runner; the Phase 1
  status strip's `refresh_from_backend()` becomes live and the ABORT button is enabled with
  no layout change.

---
*Walking Skeleton contract established during Phase 1 planning: 2026-09-24*
