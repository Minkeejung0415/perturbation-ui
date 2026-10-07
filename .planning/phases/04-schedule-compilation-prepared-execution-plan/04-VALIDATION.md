---
phase: 4
slug: schedule-compilation-prepared-execution-plan
status: draft
nyquist_compliant: false
wave_0_complete: false
created: 2026-10-07
---

# Phase 4 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest >=8 (compiler tests need no Qt) |
| **Config file** | `pyproject.toml` `[tool.pytest.ini_options]` |
| **Quick run command** | `python -m pytest tests/test_compiler.py tests/test_compiler_sample_library.py tests/test_architecture.py -q` |
| **Full suite command** | `python -m pytest -q` |
| **Estimated runtime** | quick ~5 s, full ~20 s |

---

## Sampling Rate

- **After every task commit:** Run the quick command
- **After every plan wave:** Run the full suite
- **Before `/gsd:verify-work`:** Full suite must be green
- **Max feedback latency:** 20 seconds

---

## Per-Task Verification Map

Filled in by the planner/executor per task. Requirement and decision coverage targets (from 04-RESEARCH.md § Validation Architecture):

| Req / Decision | Behavior | Test Type | Automated Command | File Exists | Status |
|----------------|----------|-----------|-------------------|-------------|--------|
| PERT-06 SC1 | each step contributes exactly `duration × rate` samples per variable; one array per variable; common time axis `t[i] = i/rate` | unit | `python -m pytest tests/test_compiler.py -k "counts or time_axis" -q` | ❌ W0 | ⬜ pending |
| PERT-06 SC2 | play once from 0; zero-pad when longer; truncate when shorter; None = zeros, never omitted | unit | `-k "pad or truncate or none"` | ❌ W0 | ⬜ pending |
| PERT-06 SC3 | `[start, end)` boundaries, per-step `(variable, profile)` metadata, immutability, recompile = new object, no I/O | unit | `-k "boundaries or metadata or immutable or recompile"` | ❌ W0 | ⬜ pending |
| D-01/D-02 | one TrialPlan per trial in order; any invalid trial → no plan, all issues returned | unit | `-k "all_or_nothing or trial_order"` | ❌ W0 | ⬜ pending |
| D-03 | rest never in samples; `rest_s` metadata | unit | `-k rest` | ❌ W0 | ⬜ pending |
| D-04 | manifest variable order, same across trials | unit | `-k manifest_order` | ❌ W0 | ⬜ pending |
| D-05 | float edge cases (0.1@1000, 1.1@100, 0.29@100); non-integral rejected, never rounded | unit | `-k "float or non_integral"` | ❌ W0 | ⬜ pending |
| D-06 | float64, C-contiguous, read-only, no shared memory with library | unit | `-k "readonly or aliasing"` | ❌ W0 | ⬜ pending |
| D-08 | `validate_schedule` issues pass through unchanged | unit | `-k validate_passthrough` | ❌ W0 | ⬜ pending |
| D-09 | zero from None/padding outside declared limits rejected with trial/step/variable; truncated/exact-fit OK; limit 0.0 OK | unit | `-k limits` | ❌ W0 | ⬜ pending |
| D-10 | plan records source schedule and metadata | unit | `-k provenance` | ❌ W0 | ⬜ pending |
| D-11/D-12 | compiler is Qt-free, ROS-free, no file I/O | architecture | `python -m pytest tests/test_architecture.py -q` | ✅ | ⬜ pending |
| D-13 | `BackendInterface` unchanged | unit | existing interface tests | ✅ | ⬜ pending |
| Size cap | oversized plan rejected before allocation | unit | `-k too_large` | ❌ W0 | ⬜ pending |
| Sample library e2e | 600-sample example from 04-CONTEXT specifics | integration | `python -m pytest tests/test_compiler_sample_library.py -q` | ❌ W0 | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

- [ ] `tests/test_compiler.py` — PERT-06 and D-01..D-10 with a hand-built `LoadedLibrary` helper
- [ ] `tests/test_compiler_sample_library.py` — end-to-end over `examples/sample_library` via `load_library_zip`

No framework install needed.

---

## Manual-Only Verifications

All phase behaviors have automated verification (backend-only phase, no UI).

---

## Validation Sign-Off

- [ ] All tasks have `<automated>` verify or Wave 0 dependencies
- [ ] Sampling continuity: no 3 consecutive tasks without automated verify
- [ ] Wave 0 covers all MISSING references
- [ ] No watch-mode flags
- [ ] Feedback latency < 20s
- [ ] `nyquist_compliant: true` set in frontmatter

**Approval:** pending
