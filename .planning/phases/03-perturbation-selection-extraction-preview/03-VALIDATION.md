---
phase: 3
slug: perturbation-selection-extraction-preview
status: draft
nyquist_compliant: false
wave_0_complete: false
created: 2026-10-01
---

# Phase 3 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.
> Source: `03-RESEARCH.md` § Validation Architecture.

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest 9.1.1 + pytest-qt 4.5.0 (qt_api=pyside6) |
| **Config file** | `pyproject.toml` `[tool.pytest.ini_options]` (testpaths=tests, pythonpath=src) |
| **Quick run command** | `python -m pytest tests/test_selection_model.py tests/test_preview_helpers.py tests/test_backend_waveforms.py tests/test_variable_row.py tests/test_detail_panel.py tests/test_perturbations_tab.py -x` |
| **Full suite command** | `python -m pytest` |
| **Estimated runtime** | ~5 seconds (full suite was 302 tests in about 3.3 s at Phase 2 close) |

---

## Sampling Rate

- **After every task commit:** Run the quick run command (TDD mode: a RED commit, then a GREEN commit)
- **After every plan wave:** Run `python -m pytest`
- **Before `/gsd:verify-work`:** The full suite must be green, plus a manual check with `examples/sample_library`:
  - elbow_torque combo shows None, A, C, D;
  - force_y has no limit lines;
  - profile A is a flat trace, visually distinct from None.
- **Max feedback latency:** 10 seconds

---

## Per-Task Verification Map

| Task ID | Plan | Wave | Requirement | Threat Ref | Secure Behavior | Test Type | Automated Command | File Exists | Status |
|---------|------|------|-------------|------------|-----------------|-----------|-------------------|-------------|--------|
| 03-01-T1/T2 | 03-01 | 1 | PERT-01, PERT-02 | T-03-01..03 | `get_waveform` returns the exact read-only array; KeyError for a missing pair / after clear / after INVALID reload; selections independent, None default, per-variable profiles only | unit | `python -m pytest tests/test_backend_waveforms.py tests/test_selection_model.py -x` | ❌ W1 (created in T1) | ⬜ pending |
| 03-02-T1/T2 | 03-02 | 1 | PERT-04, PERT-05 | T-03-04..06 | Range includes declared limits only when passed; flat → ±1; header/stats copy exact, U+2212, no "-0.00" | unit | `python -m pytest tests/test_preview_helpers.py -x` | ❌ W1 (created in T1) | ⬜ pending |
| 03-03-T1/T2 | 03-03 | 1 | PERT-01, PERT-04 (D-09..D-11) | T-03-07..08 | `library_changed` emitted on every load/replace path, before modals; never during VALIDATING | widget | `python -m pytest tests/test_setup_tab.py -k library_changed -x` | ✅ (file exists; tests added in T1) | ⬜ pending |
| 03-04-T1/T2 | 03-04 | 2 | PERT-01, PERT-03 | T-03-09..12 | Combos list only that variable's metadata profiles + None; mini shows exact array or "No perturbation"; labels plain text | widget | `python -m pytest tests/test_variable_row.py -x` | ❌ W2 (created in T1) | ⬜ pending |
| 03-05-T1/T2 | 03-05 | 2 | PERT-04, PERT-05 | T-03-13..17 | Limit lines only when declared; range/Reset View include limits; header plain text; axis labels escaped; None never draws zero | widget | `python -m pytest tests/test_detail_panel.py -x` | ❌ W2 (created in T1) | ⬜ pending |
| 03-06-T1..T3 | 03-06 | 3 | PERT-01..PERT-05 (D-02, D-05, D-09..D-11, U-03) | T-03-18..21 | Any library change resets to None; no stale data; detail mirrors focus; e2e exact waveform via MainWindow | widget + integration | `python -m pytest tests/test_perturbations_tab.py tests/test_tabs.py -x` | ❌ W3 (created in T1) | ⬜ pending |
| 03-07-T1 | 03-07 | 4 | PERT-01..PERT-05 | T-03-22..23 | Every sample-library pair equals its CSV column; elbow_torque None/A/C/D; force_y no limits; A ≠ None | integration | `python -m pytest tests/test_perturbations_sample_library.py -x` | ❌ W4 (created in T1) | ⬜ pending |
| 03-07-T2 | 03-07 | 4 | PERT-01..PERT-05 | T-03-24 | Manual visual check vs 03-UI-SPEC (checkpoint) | manual | `python -m pytest -q` (gate before asking) | n/a | ⬜ pending |
| Guard | all | all | — | T-03-20 | Backend stays Qt-free; widgets don't import mock/ROS/LoadedLibrary | existing | `python -m pytest tests/test_architecture.py` | ✅ | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

- [ ] `tests/test_selection_model.py`, `tests/test_backend_waveforms.py` (03-01 T1), `tests/test_preview_helpers.py` (03-02 T1), `tests/test_variable_row.py` (03-04 T1), `tests/test_detail_panel.py` (03-05 T1), `tests/test_perturbations_tab.py` (03-06 T1): each created by the RED task of its owning plan before any implementation
- [ ] `tests/conftest.py` (03-01 T1): `StubBackend.get_waveform` + `waveforms` field; `sample_metadata` / `sample_waveforms` fixture (3 variables, one with a profile subset, one without limits)
- [ ] `tests/test_tabs.py` (03-06 T1): placeholder loops updated to skip the Perturbations tab
- [ ] No framework install required

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| Visual match to 03-UI-SPEC (accent bar, amber limit lines, splitter stacking under 900px, focus with no layout shift) | PERT-03, PERT-04 | Styling and pixel layout are not asserted by widget tests | Load `examples/sample_library` (zipped), select profiles, resize the window across 900px, compare against 03-UI-SPEC |
| Profile A (all-zero) draws as a visible flat trace, distinct from None | PERT-03, D-13 | Perceptual distinction | Set force_x to A, then to None, and compare |

---

## Validation Sign-Off

- [ ] All tasks have `<automated>` verify or Wave 0 dependencies
- [ ] Sampling continuity: no 3 consecutive tasks without automated verify
- [ ] Wave 0 covers all MISSING references
- [ ] No watch-mode flags
- [ ] Feedback latency < 10s
- [ ] `nyquist_compliant: true` set in frontmatter

**Approval:** pending
