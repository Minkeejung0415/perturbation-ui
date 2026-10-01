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
| **Quick run command** | `python -m pytest tests/test_selection_model.py tests/test_preview_helpers.py tests/test_backend_waveforms.py tests/test_perturbations_tab.py -x` |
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
| (filled by planner) | | | PERT-01 | | Combos list only that variable's metadata profiles + None; no hardcoded A–F | unit + widget | `python -m pytest tests/test_selection_model.py tests/test_perturbations_tab.py -k "independent or combo" -x` | ❌ W0 | ⬜ pending |
| (filled by planner) | | | PERT-02 | | `get_waveform` returns the exact read-only array; KeyError for a missing pair | unit + widget | `python -m pytest tests/test_backend_waveforms.py tests/test_perturbations_tab.py -k exact -x` | ❌ W0 | ⬜ pending |
| (filled by planner) | | | PERT-03 | | None shows "No perturbation" and no curve data | widget | `python -m pytest tests/test_perturbations_tab.py -k mini -x` | ❌ W0 | ⬜ pending |
| (filled by planner) | | | PERT-04 | | Limit lines only when declared (never inferred) | widget + unit | `python -m pytest tests/test_perturbations_tab.py tests/test_preview_helpers.py -k "detail or range or limit" -x` | ❌ W0 | ⬜ pending |
| (filled by planner) | | | PERT-05 | | Header rendered as plain text (archive-controlled names) | unit + widget | `python -m pytest tests/test_preview_helpers.py tests/test_perturbations_tab.py -k "header or stats" -x` | ❌ W0 | ⬜ pending |
| (filled by planner) | | | D-09..D-11 | | Any library change resets to None; no stale data shown | widget | `python -m pytest tests/test_perturbations_tab.py -k "library_change or empty" -x` | ❌ W0 | ⬜ pending |
| (filled by planner) | | | Guard | | Backend stays Qt-free; widgets don't import mock/ROS | existing | `python -m pytest tests/test_architecture.py` | ✅ | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

- [ ] `tests/test_selection_model.py`, `tests/test_preview_helpers.py`, `tests/test_backend_waveforms.py`, `tests/test_perturbations_tab.py`: stubs for PERT-01..05 and D-09..D-11
- [ ] `tests/conftest.py`: `StubBackend.get_waveform` + `waveforms` field; `sample_metadata` / `sample_waveforms` fixture (3 variables, one with a profile subset, one without limits)
- [ ] `tests/test_tabs.py`: placeholder loops updated to skip the Perturbations tab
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
