---
phase: 2
slug: setup-tab-library-loading-validation
status: draft
nyquist_compliant: false
wave_0_complete: false
created: 2026-09-25
updated: 2026-09-25
---

# Phase 2 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.
> Task map aligned to PLAN.md IDs after planning (2026-09-25).

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest 9.x + pytest-qt 4.x (`qt_api = pyside6`) |
| **Config file** | `pyproject.toml` → `[tool.pytest.ini_options]` |
| **Quick run command** | `python -m pytest tests/test_library_validate.py tests/test_architecture.py -q` |
| **Full suite command** | `python -m pytest -q` |
| **Estimated runtime** | ~15 seconds |

---

## Sampling Rate

- **After every task commit:** Run focused task tests or `python -m pytest tests/test_architecture.py tests/test_library_validate.py -q`
- **After every plan wave:** Run `python -m pytest -q`
- **Before `/gsd-verify-work`:** Full suite must be green
- **Max feedback latency:** 30 seconds

---

## Locked Plan-Time Constants

| Constant | Value |
|----------|-------|
| Expected CSV row count | `round(sample_rate_hz * duration_s)` (header excluded) |
| Time spacing abs tolerance | `0.5 / sample_rate_hz` (half-sample) |
| Session ID gates Load | **false** — empty Session ID does not disable Load & Validate |
| Manifest schema | `library_version`, `sample_rate_hz`, `duration_s`, `profiles`, `variables[{name,file,unit,min_value?,max_value?}]` |

---

## Per-Task Verification Map

| Task ID | Plan | Wave | Requirement | Threat Ref | Secure Behavior | Test Type | Automated Command | File Exists | Status |
|---------|------|------|-------------|------------|-----------------|-----------|-------------------|-------------|--------|
| 02-01-T1 | 02-01 | 1 | LIB fixtures + PyYAML | T-02-SC | Declared dep only | fixtures | `python -c "import yaml; ..."` | ❌ W0 | ⬜ pending |
| 02-01-T2 | 02-01 | 1 | LIB-* / SETUP-* RED | — | RED stubs | unit/ui | `python -m pytest tests/test_library_*.py tests/test_backend_library.py tests/test_setup_tab.py -q` (expect fail) | ❌ W0 | ⬜ pending |
| 02-02-T1 | 02-02 | 2 | LIB-02..08 RED | T-02-01..03 | Failing validate suite | unit | `python -m pytest tests/test_library_validate.py -q` (expect fail) | ❌ W0 | ⬜ pending |
| 02-02-T2 | 02-02 | 2 | LIB-02,03,04,05,06,08 | T-02-01..03 | safe_load + containment + no repair | unit | `python -m pytest tests/test_library_validate.py tests/test_architecture.py -q` | ❌ W0 | ⬜ pending |
| 02-03-T1 | 02-03 | 3 | LIB-01,07 RED | — | Failing loader suite | unit | `python -m pytest tests/test_library_loader.py -q` (expect fail) | ❌ W0 | ⬜ pending |
| 02-03-T2 | 02-03 | 3 | LIB-01,07 | T-02-02 | Discover from manifest | unit | `python -m pytest tests/test_library_loader.py tests/test_library_validate.py -q` | ❌ W0 | ⬜ pending |
| 02-04-T1 | 02-04 | 4 | LIB-01,07,08 | T-02-01..03 | Protocol load path | unit | `python -m pytest tests/test_backend_library.py tests/test_architecture.py -q` | ❌ W0 | ⬜ pending |
| 02-04-T2 | 02-04 | 4 | LIB-07,08 | T-02-03 | no_repair + discover at backend | unit | `python -m pytest tests/test_backend_library.py -k "no_repair or discover or clear or load" -q` | ❌ W0 | ⬜ pending |
| 02-05-T1 | 02-05 | 5 | SETUP-01,02 / LIB RED | — | Failing Setup UI tests | ui | `python -m pytest tests/test_setup_tab.py -q` (expect fail) | ❌ W0 | ⬜ pending |
| 02-05-T2 | 02-05 | 5 | SETUP-01,02, LIB-01,07,08 | T-02-01..03 | UI via BackendInterface only | ui | `python -m pytest tests/test_setup_tab.py tests/test_tabs.py tests/test_architecture.py tests/test_banner_persistence.py -q` | ❌ W0 | ⬜ pending |
| 02-06-T1 | 02-06 | 6 | SETUP-01, LIB-01,08 | T-02-03 | Replace/Reload | ui | `python -m pytest tests/test_setup_tab.py -q` then `python -m pytest -q` | ❌ W0 | ⬜ pending |
| 02-06-T2 | 02-06 | 6 | Phase success criteria | — | Human UX check | manual+auto | `python -m pytest -q` + human steps | — | ⬜ pending |
| UISH-03 | all | * | UISH-03 | — | No MockBackend/ROS in UI | architecture | `python -m pytest tests/test_architecture.py -q` | ✅ | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

Covered by **02-01-PLAN.md**:

- [ ] `tests/fixtures/libraries/valid/` — golden valid package (LIB-01/07)
- [ ] `tests/fixtures/libraries/invalid_missing_csv/` — LIB-02
- [ ] `tests/fixtures/libraries/invalid_row_count/` — LIB-03
- [ ] `tests/fixtures/libraries/invalid_nan/` — LIB-04
- [ ] `tests/fixtures/libraries/invalid_limits/` — LIB-05
- [ ] `tests/fixtures/libraries/invalid_path_escape/` — LIB-06
- [ ] `tests/conftest.py` — extend `StubBackend` with `load_library` / `clear_library`; fixture copy helpers
- [ ] `tests/test_library_validate.py` — LIB-02..08 stubs
- [ ] `tests/test_library_loader.py` — LIB-01/07 stubs
- [ ] `tests/test_backend_library.py` — Protocol / MockBackend stubs
- [ ] `tests/test_setup_tab.py` — SETUP-01, D-04..D-16 UI stubs
- [ ] Add `PyYAML>=6.0.2` to `pyproject.toml` dependencies

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| Browse Folder native dialog | SETUP-01 / D-04 | OS file dialog | Plan 02-06 checkpoint steps 1–3 |
| Inline INVALID panel readability | LIB-02..08 / D-08 | Visual layout | Plan 02-06 checkpoint step 6–7 |
| Success summary + table scan | LIB-01/07 / D-12 | Visual layout | Plan 02-06 checkpoint step 4 |

---

## Validation Sign-Off

- [ ] All tasks have `<automated>` verify or Wave 0 dependencies
- [ ] Sampling continuity: no 3 consecutive tasks without automated verify
- [ ] Wave 0 covers all MISSING references
- [ ] No watch-mode flags
- [ ] Feedback latency < 30s
- [ ] `nyquist_compliant: true` set in frontmatter after Wave 0 executes

**Approval:** pending planner/executor after Wave 0
