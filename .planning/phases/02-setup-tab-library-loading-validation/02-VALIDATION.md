---
phase: 2
slug: setup-tab-library-loading-validation
status: draft
nyquist_compliant: false
wave_0_complete: false
created: 2026-09-25
updated: 2026-09-28
---

# Phase 2 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.
> Replanned 2026-09-28 for the ZIP library format (manifest.yaml + profile-only CSVs, no time column). Task map aligned to 02-01..02-07 PLAN.md IDs.

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest 9.x + pytest-qt 4.x (`qt_api = pyside6`) |
| **Config file** | `pyproject.toml` → `[tool.pytest.ini_options]` (`testpaths=["tests"]`, `pythonpath=["src"]`) |
| **Quick run command** | `python -m pytest tests/test_library_archive.py tests/test_library_manifest.py tests/test_library_waveforms.py tests/test_library_loader.py tests/test_architecture.py -q` |
| **Full suite command** | `python -m pytest -q` |
| **Estimated runtime** | ~20 seconds |
| **Test data** | ZIPs built per test in `tmp_path` by the `make_library_zip` fixture — no committed binary `.zip` fixtures; zip-bomb caps tested by monkeypatching `limits`, never by real bombs |

---

## Sampling Rate

- **After every task commit:** the task's `<automated>` command (focused test file + `tests/test_architecture.py`)
- **After every plan wave:** `python -m pytest -q`
- **Before `/gsd-verify-work`:** Full suite must be green
- **Max feedback latency:** 30 seconds

---

## Locked Plan-Time Constants

| Constant | Value |
|----------|-------|
| Library input | Single `.zip` only; `manifest.yaml` at archive root or inside exactly one top-level folder |
| Archive reading | In memory via stdlib `zipfile`; never `extract`/`extractall`/temp dirs |
| `MAX_ARCHIVE_ENTRIES` | `1_000` |
| `MAX_TOTAL_UNCOMPRESSED_BYTES` | `256 * 1024 * 1024` (declared `file_size` sum) |
| `MAX_MANIFEST_BYTES` | `1 * 1024 * 1024` |
| `PROFILE_ID_PATTERN` | `^[A-Z]$` — discovered from manifest, never hardcoded; "None" is not a column |
| Sample count N | `round(sample_rate_hz × duration_s)`; product must be integral within `SAMPLE_COUNT_REL_TOL = 1e-9`; N ≥ 1 |
| CSV rows | Exactly N data rows; header = exactly the declared profile set (any order); no time column; `t[i] = i / sample_rate_hz` derived |
| Waveform storage | Read-only `numpy.float64` arrays per `(variable, profile)`, held privately by `MockBackend` |
| Session ID gates Load | **false** |
| New dependencies | `PyYAML>=6.0.2`, `numpy>=1.26` (slopcheck [OK]) |

---

## Per-Task Verification Map

| Task ID | Plan | Wave | Requirement | Threat Ref | Secure Behavior | Test Type | Automated Command | File Exists | Status |
|---------|------|------|-------------|------------|-----------------|-----------|-------------------|-------------|--------|
| 02-01-T1 | 02-01 | 1 | LIB-01, LIB-02, LIB-07 (RED) | T-02-SC | Declared deps only; RED walking-slice tests | unit | `python -m pytest tests/test_library_archive.py tests/test_library_loader.py -q` (expect fail) | ❌ W0 | ⬜ pending |
| 02-01-T2 | 02-01 | 1 | LIB-02, LIB-06 (name check) | T-02-01, T-02-09, T-02-11 | entry_name_problem; in-memory Stage A; handles closed | unit | `python -m pytest tests/test_library_archive.py tests/test_architecture.py -q` | ❌ W0 | ⬜ pending |
| 02-01-T3 | 02-01 | 1 | LIB-01, LIB-07 | T-02-06, T-02-07 | StrictSafeLoader; read-only arrays; stage gating | unit | `python -m pytest tests/test_library_archive.py tests/test_library_loader.py tests/test_architecture.py -q` | ❌ W0 | ⬜ pending |
| 02-02-T1 | 02-02 | 2 | LIB-01, LIB-08 | T-02-09 | Protocol load path; INVALID clears prior library | unit | `python -m pytest tests/test_backend_library.py tests/test_status_banner.py tests/test_shell_smoke.py tests/test_architecture.py -q` | ❌ W0 | ⬜ pending |
| 02-02-T2 | 02-02 | 2 | SETUP-01, SETUP-02, LIB-07 (RED) | T-02-12 | RED Setup UI contract | ui | `python -m pytest tests/test_setup_tab.py -q` (expect fail) | ❌ W0 | ⬜ pending |
| 02-02-T3 | 02-02 | 2 | SETUP-01, SETUP-02, LIB-01, LIB-07, LIB-08 | T-02-12, T-02-15, T-02-17 | UI via BackendInterface only; plain-text issues; D-11 modal only for exceptions (`show_unexpected_error`, single "Dismiss" button) | ui | `python -m pytest tests/test_setup_tab.py tests/test_tabs.py tests/test_banner_persistence.py tests/test_shell_smoke.py tests/test_architecture.py -q` | ❌ W0 | ⬜ pending |
| 02-03-T1 | 02-03 | 2 | LIB-06 (RED) | T-02-01..05 | RED zip-slip/bomb/symlink/dup/encrypted matrix | unit | `python -m pytest tests/test_library_archive.py -q` (expect fail) | ✅ after 02-01 | ⬜ pending |
| 02-03-T2 | 02-03 | 2 | LIB-02, LIB-06, LIB-08 | T-02-01..05, T-02-10 | Reject every unsafe entry before any read; caps via `limits.X` | unit | `python -m pytest tests/test_library_archive.py tests/test_library_loader.py tests/test_architecture.py -q` | ✅ after 02-01 | ⬜ pending |
| 02-04-T1 | 02-04 | 2 | LIB-02, LIB-03, LIB-04, LIB-06, LIB-07 (RED) | T-02-06, T-02-07 | RED manifest schema matrix | unit | `python -m pytest tests/test_library_manifest.py -q` (expect fail) | ❌ W0 | ⬜ pending |
| 02-04-T2 | 02-04 | 2 | LIB-02, LIB-03, LIB-04, LIB-05, LIB-06, LIB-07 | T-02-01, T-02-06, T-02-07, T-02-18 | Strict types; safe/present file refs; no re-casing | unit | `python -m pytest tests/test_library_manifest.py tests/test_library_loader.py tests/test_architecture.py -q` | ❌ W0 | ⬜ pending |
| 02-05-T1 | 02-05 | 2 | LIB-03, LIB-04, LIB-05 (RED) | T-02-08 | RED CSV/value/limit matrix | unit | `python -m pytest tests/test_library_waveforms.py -q` (expect fail) | ❌ W0 | ⬜ pending |
| 02-05-T2 | 02-05 | 2 | LIB-03, LIB-04, LIB-05, LIB-08 | T-02-08, T-02-10, T-02-19, T-02-20 | Aggregated issues; separate limits pass; read-only arrays; no fill/clip | unit | `python -m pytest tests/test_library_waveforms.py tests/test_library_loader.py tests/test_architecture.py -q` | ❌ W0 | ⬜ pending |
| 02-06-T1 | 02-06 | 3 | SETUP-01, LIB-01 | T-02-21, T-02-22 | Replace confirm → clear; Open disabled while VALID | ui | `python -m pytest tests/test_setup_tab.py tests/test_tabs.py tests/test_architecture.py -q` | ✅ after 02-02 | ⬜ pending |
| 02-06-T2 | 02-06 | 3 | LIB-08 | T-02-09, T-02-11 | Hash unchanged, no files/temp dirs, handle released; AST guard | unit / architecture | `python -m pytest tests/test_library_loader.py tests/test_architecture.py -q` then `python -m pytest -q` | ✅ after 02-01 | ⬜ pending |
| 02-07-T1 | 02-07 | 4 | LIB-01, LIB-07 | T-02-23, T-02-24 | Sample library VALID in root + folder layouts; no committed .zip | integration | `python -m pytest tests/test_sample_library.py -q` then `python -m pytest -q` | ❌ W0 | ⬜ pending |
| 02-07-T2 | 02-07 | 4 | SETUP-01, SETUP-02, LIB-01, LIB-02, LIB-04, LIB-07, LIB-08 | — | Human UX check with Explorer-made ZIPs | manual + auto | `python -m pytest -q` + human steps 1–12 | — | ⬜ pending |
| UISH-03 | all | * | UISH-03 | T-02-12 | No MockBackend/ROS in UI; backend (incl. library/) Qt-free | architecture | `python -m pytest tests/test_architecture.py -q` | ✅ | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

### Requirement → Test Coverage

| Req ID | Test files (`-k` tokens) |
|--------|--------------------------|
| SETUP-01 | `test_setup_tab.py` (`session`, `open_zip`, `load`, `reload`, `replace`) |
| SETUP-02 | `test_setup_tab.py` (`connection`), `test_banner_persistence.py` |
| LIB-01 | `test_library_loader.py` (`load`), `test_backend_library.py` (`load`), `test_setup_tab.py` (`load`), `test_sample_library.py` |
| LIB-02 | `test_library_archive.py` (`structural`), `test_library_manifest.py` (`structural`), `test_library_loader.py` (`load`) |
| LIB-03 | `test_library_manifest.py` (`consistency`), `test_library_waveforms.py` (`consistency`) |
| LIB-04 | `test_library_manifest.py` (`values`), `test_library_waveforms.py` (`values`) |
| LIB-05 | `test_library_manifest.py` (`limits`), `test_library_waveforms.py` (`limits`) |
| LIB-06 | `test_library_archive.py` (`containment`), `test_library_manifest.py` (`containment`) |
| LIB-07 | `test_library_loader.py` (`discover`), `test_library_manifest.py` (`discover`), `test_setup_tab.py` (`discover`), `test_sample_library.py` |
| LIB-08 | `test_library_loader.py` (`no_repair`), `test_backend_library.py` (`no_repair`), `test_library_archive.py` / `test_library_manifest.py` / `test_library_waveforms.py` (`no_repair`), `test_architecture.py::test_library_service_never_extracts_or_loads_unsafe_yaml` |

---

## Wave 0 Requirements

Created by the RED task of the plan that owns each file (TDD — tests before implementation):

- [ ] `pyproject.toml` — add `PyYAML>=6.0.2`, `numpy>=1.26` (02-01-T1)
- [ ] `tests/conftest.py` — `make_library_zip` + `valid_library_files` fixtures, uppercase `A,B`, `fs=1000`, `duration_s=0.004` → N=4 (02-01-T1); StubBackend `load_library` / `get_library_metadata` / `clear_library` with `load_calls`, `load_result`, `load_exception`, `clear_calls` (02-02-T1)
- [ ] `tests/test_library_archive.py` — entry names, ignored metadata, manifest location (02-01-T1); zip-slip/bomb/symlink/duplicate/encrypted/unreadable helpers + matrix (02-03-T1)
- [ ] `tests/test_library_loader.py` — LIB-01/02/07 walking slice (02-01-T1); LIB-08 `no_repair` guards (02-06-T2)
- [ ] `tests/test_backend_library.py` — Protocol conformance + MockBackend retention/clear (02-02-T1)
- [ ] `tests/test_setup_tab.py` — SETUP-01/02, D-04..D-16, D-23 (02-02-T2); Replace/Reload (02-06-T1)
- [ ] `tests/test_library_manifest.py` — LIB-02/03/04/06/07 schema (02-04-T1)
- [ ] `tests/test_library_waveforms.py` — LIB-03/04/05/08 CSV (02-05-T1)
- [ ] `tests/test_sample_library.py` + `examples/sample_library/` (02-07-T1)
- [ ] `tests/test_tabs.py` — exempt Setup (index 0) from placeholder assertions (02-02-T3)
- [ ] `tests/test_architecture.py` — library no-extract / strict-YAML AST guard (02-06-T2)

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| Native Open Library ZIP… dialog (title, `*.zip` filter) | SETUP-01 / D-04 | OS file dialog | Plan 02-07 checkpoint step 5 |
| Explorer-made ZIPs (folder layout and root layout) load VALID | LIB-01 / A4 | Real-world ZIP producer | Plan 02-07 checkpoint steps 2, 6, 8 |
| Success summary + table scan | LIB-07 / D-12..D-14 | Visual layout | Plan 02-07 checkpoint step 6 |
| Inline INVALID panel readability (NaN, non-ZIP) | LIB-02/04/08 / D-08, D-23 | Visual layout | Plan 02-07 checkpoint steps 9–10 |
| ZIP not locked after load | LIB-08 / D-22 | Explorer file lock | Plan 02-07 checkpoint step 11 |

---

## Validation Sign-Off

- [x] All tasks have `<automated>` verify or Wave 0 dependencies
- [x] Sampling continuity: no 3 consecutive tasks without automated verify
- [x] Wave 0 covers all MISSING references
- [x] No watch-mode flags
- [x] Feedback latency < 30s
- [ ] `nyquist_compliant: true` set in frontmatter after Wave 0 executes

**Approval:** pending executor after Wave 0
