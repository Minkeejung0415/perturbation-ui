---
phase: 2
slug: setup-tab-library-loading-validation
status: draft
nyquist_compliant: false
wave_0_complete: false
created: 2026-09-25
---

# Phase 2 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.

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

## Per-Task Verification Map

| Task ID | Plan | Wave | Requirement | Threat Ref | Secure Behavior | Test Type | Automated Command | File Exists | Status |
|---------|------|------|-------------|------------|-----------------|-----------|-------------------|-------------|--------|
| 02-W0 | 01 | 0 | LIB-* fixtures | — | N/A | fixtures | Wave 0 stub files | ❌ W0 | ⬜ pending |
| SETUP-01 | UI | 3 | SETUP-01 | — | Session fields only | ui | `python -m pytest tests/test_setup_tab.py -k session -q` | ❌ W0 | ⬜ pending |
| SETUP-02 | UI | 3 | SETUP-02 | — | No duplicate connection chips | ui | `python -m pytest tests/test_banner_persistence.py tests/test_setup_tab.py -k connection -q` | ⚠️ partial | ⬜ pending |
| LIB-01 | domain | 1–2 | LIB-01 | T-02-01 | Load via backend only | unit | `python -m pytest tests/test_library_loader.py tests/test_backend_library.py -q` | ❌ W0 | ⬜ pending |
| LIB-02 | domain | 1 | LIB-02 | T-02-01 | Reject structural errors | unit | `python -m pytest tests/test_library_validate.py -k structural -q` | ❌ W0 | ⬜ pending |
| LIB-03 | domain | 1 | LIB-03 | T-02-01 | Reject consistency errors | unit | `python -m pytest tests/test_library_validate.py -k consistency -q` | ❌ W0 | ⬜ pending |
| LIB-04 | domain | 1 | LIB-04 | T-02-01 | Reject value errors | unit | `python -m pytest tests/test_library_validate.py -k values -q` | ❌ W0 | ⬜ pending |
| LIB-05 | domain | 1 | LIB-05 | T-02-01 | Declared limits only | unit | `python -m pytest tests/test_library_validate.py -k limits -q` | ❌ W0 | ⬜ pending |
| LIB-06 | domain | 1 | LIB-06 | T-02-02 | Path containment | unit | `python -m pytest tests/test_library_validate.py -k containment -q` | ❌ W0 | ⬜ pending |
| LIB-07 | domain/UI | 1–3 | LIB-07 | — | Discover from metadata | unit/ui | `python -m pytest tests/test_library_loader.py tests/test_setup_tab.py -k discover -q` | ❌ W0 | ⬜ pending |
| LIB-08 | domain | 1 | LIB-08 | T-02-03 | Never repair on disk | unit | `python -m pytest tests/test_library_validate.py -k no_repair -q` | ❌ W0 | ⬜ pending |
| UISH-03 | all | * | UISH-03 | — | No MockBackend/ROS in UI | architecture | `python -m pytest tests/test_architecture.py -q` | ✅ | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

*Planner must refine Task IDs to match actual PLAN.md task numbers when plans are written.*

---

## Wave 0 Requirements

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
| Browse Folder native dialog | SETUP-01 / D-04 | OS file dialog hard to automate fully | Launch app, click Browse Folder, select a library directory, confirm path field updates |
| Inline INVALID panel readability | LIB-02..08 / D-08 | Visual layout | Load an invalid fixture library; confirm full violation list with file/variable/profile context |
| Success summary + table scan | LIB-01/07 / D-12 | Visual layout | Load valid library; confirm summary fields and table columns match CONTEXT examples |

---

## Validation Sign-Off

- [ ] All tasks have `<automated>` verify or Wave 0 dependencies
- [ ] Sampling continuity: no 3 consecutive tasks without automated verify
- [ ] Wave 0 covers all MISSING references
- [ ] No watch-mode flags
- [ ] Feedback latency < 30s
- [ ] `nyquist_compliant: true` set in frontmatter

**Approval:** pending
