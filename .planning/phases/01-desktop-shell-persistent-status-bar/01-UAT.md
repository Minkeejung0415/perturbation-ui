---
status: complete
phase: 01-desktop-shell-persistent-status-bar
source: 01-01-SUMMARY.md, 01-02-SUMMARY.md, 01-03-SUMMARY.md
started: 2026-09-25T18:00:00Z
updated: 2026-09-25T18:07:00Z
---

## Current Test

[testing complete]

## Tests

### 1. Cold Start Smoke Test
expected: From a clean shell: install with `pip install -e ".[dev]"` if needed, then run `python -m perturbation_ui`. The ExpMaster window opens without errors or stack traces. Window title is "ExpMaster". Close the app with the window chrome (X) and it exits cleanly.
result: pass

### 2. Window size and resizability
expected: The window opens at a usable desktop size (about 1280×800). You can resize it; it will not shrink below roughly 1024×640.
result: pass

### 3. Status strip layout and five fields
expected: Above the tab area, a persistent status strip shows five labeled fields left-to-right — Hardware, Controller, Recording, Experiment, Trial — plus a bold ABORT button on the right. A horizontal separator sits between the strip and the tabs.
result: pass

### 4. Mock backend status values
expected: With the default mock backend, the strip shows Hardware: N/A (mock), Controller: N/A (mock), Recording: NOT RECORDING, Experiment: IDLE, and Trial: — (em dash). Values look like honest stubs, not invented friendly copy.
result: pass

### 5. ABORT control is disabled and explained
expected: ABORT is visible, visually distinct (bold, colored), and disabled — you cannot click it to abort. Hovering shows a tooltip like "ABORT is inactive until a backend is connected".
result: pass

### 6. Five tabs with Setup active and placeholders
expected: Tabs appear in order: Setup, Perturbations, Live Monitor, Safety, Results. Setup is selected on launch. Each tab shows centered placeholder copy naming its purpose and ending in "(planned)" (e.g. Setup — session configuration and perturbation library loading (planned)).
result: pass

### 7. Status strip persists across all tabs
expected: Click through every tab. The status strip stays visible and unchanged (same field values, same ABORT) on every tab — it never disappears or resets when you navigate.
result: pass

## Summary

total: 7
passed: 7
issues: 0
pending: 0
skipped: 0
blocked: 0

## Gaps

[none yet]
