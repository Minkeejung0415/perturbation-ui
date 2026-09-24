# Phase 1: Desktop Shell & Persistent Status Bar - Research

**Gathered:** 2026-09-24
**Method:** Light inline research (no gsd-phase-researcher agent installed) — web search + PySide6/Qt documentation knowledge, scoped to what's needed to plan this phase well.

## Question

What do I need to know to plan Phase 1 (desktop shell + persistent status bar) well?

## Project Structure

Standard PySide6 desktop app layout (confirmed against current community convention):

```
src/
  perturbation_ui/
    main.py                 # entry point — creates QApplication, MainWindow, calls exec()
    main_window.py           # QMainWindow subclass: builds tab widget + status banner
    backend/
      __init__.py
      interface.py            # abstract backend interface (ABC/Protocol) — Phase 1 scope
      mock_backend.py          # mock implementation behind the interface
    widgets/
      status_banner.py         # persistent top status widget (state chips + ABORT)
      tabs/
        setup_tab.py
        perturbations_tab.py
        live_monitor_tab.py     # placeholder in v1
        safety_tab.py           # placeholder in v1
        results_tab.py          # placeholder in v1
tests/
  test_main_window.py
  test_status_banner.py
  test_backend_interface.py
pyproject.toml
requirements.txt (or pyproject deps)
```

This matches CLAUDE.md's instruction to separate model/data/backend logic from Qt widgets, and to build the UI against an abstract backend interface from day one.

## Testing Approach

`pytest-qt` is the standard, actively maintained plugin for testing PySide6/PyQt apps with pytest (works with PySide6, PyQt6, PySide2, PyQt5). Key points relevant to this phase:

- Provides a `qtbot` fixture that instantiates `QApplication`/event loop and drives widget interaction (clicks, tab switches) without rendering to screen — safe for CI / headless environments.
- `qtbot.addWidget(widget)` registers a widget for automatic cleanup.
- Use `qtbot.waitSignal` for signal/slot-driven assertions (e.g. asserting a tab-changed signal fires).
- Recommended for this phase: functional tests that (a) instantiate `MainWindow`, assert all 5 tabs exist with correct labels, (b) assert the status banner is the same widget instance regardless of active tab (persistent, not per-tab), (c) assert ABORT is disabled by default, (d) assert Setup is the initially active tab.

Sources: [pytest-qt (GitHub)](https://github.com/pytest-dev/pytest-qt), [pytest-qt docs](https://pytest-qt.readthedocs.io/en/latest/intro.html), [Headless Testing of PySide/PyQt GUI Applications with pytest-qt](https://ilmanzo.github.io/post/testing_pyside_gui_applications/)

## Persistent Status Bar Pattern (from discuss-phase research)

Already captured in `01-CONTEXT.md` D-01: implement as a custom widget placed above a `QTabWidget` inside the `QMainWindow`'s central widget (e.g. a `QVBoxLayout` containing `[status_banner, tab_widget]`), NOT Qt's native `QMainWindow.statusBar()`. This keeps it visually prominent and gives full control over layout (state chips + large ABORT button), matching conventions seen in lab-instrument-control Qt applications. Source: prior web search in discuss-phase (lab-control Qt/PySide6 UI patterns), cited in `01-DISCUSSION-LOG.md`.

## Abstract Backend Interface — Shape Needed for Phase 1

Phase 1 only needs the interface to expose what the status banner and shell display in a stubbed state — it does not yet need library-loading methods (that's Phase 2). Minimal Phase 1 surface:

- A `BackendInterface` (Python `Protocol` or `ABC`) exposing at least:
  - `get_hardware_state() -> str`
  - `get_controller_state() -> str`
  - `get_recording_state() -> str`
  - `get_experiment_state() -> str` (returns one of the 7 state-machine enum values — Phase 5 wires real transitions, Phase 1 just needs `IDLE` as the stub return)
  - `get_trial_number() -> int | None`
  - `is_connected() -> bool` (for Setup tab's connection status, per SETUP-02 — though full Setup tab behavior belongs to Phase 2, the interface method belongs here since it's part of the interface Phase 1 establishes)
- A `MockBackend` implementing the interface, returning stub/placeholder values (state strings, `None` trial number, `is_connected() = False` or similar).
- No ROS 2 / rclpy import anywhere in `widgets/` — Qt widgets only ever call through `BackendInterface`.

This keeps Phase 2 free to extend the interface (add library loading methods) without Phase 1's shell code needing changes.

## Recommendations for Planner

1. Use `QMainWindow` + `QVBoxLayout` central widget containing `[StatusBanner, QTabWidget]` — not native `statusBar()`.
2. Define `BackendInterface` as a `typing.Protocol` (lighter weight than ABC, still type-checkable) unless the project prefers `abc.ABC` for explicit runtime enforcement — either is acceptable; Protocol keeps mock/future-ROS2 swap simplest.
3. Each of the 5 tabs is its own `QWidget` subclass/module even where it's a placeholder — keeps Phase 2/3 additions localized to `setup_tab.py` / `perturbations_tab.py` without touching shell code.
4. Use `pytest-qt` for all Phase 1 tests; no manual `QApplication` bootstrapping needed in tests (fixture handles it).
5. `type: execute` (not `type: tdd`) is appropriate for nearly all Phase 1 tasks — this phase is UI/shell/glue code (widget structure, layout, wiring), not business logic with defined input/output contracts. TDD heuristic per project config explicitly excludes "UI, config, glue code" from TDD treatment.

---
*Research method: inline (no gsd-phase-researcher agent installed)*
*Gathered: 2026-09-24*
