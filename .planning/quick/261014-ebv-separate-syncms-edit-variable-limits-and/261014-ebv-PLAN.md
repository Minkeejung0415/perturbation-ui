---
status: in-progress
created: 2026-10-14
---

# Lab workflow changes

Authorized by the user: separate SyncMs from perturbations; edit existing variables including min/max; run all trials with one arm after intention confirmation and a three-second countdown. Recording/export changes are excluded.

1. Remove SyncMs from perturbation generation and provide separate synchronization controls and preview. Keep synchronization out of variable/profile selections and perturbation command buffers.
2. Add an explicit Update Variable action, populate existing metadata, validate edited limits against every existing profile, and preserve samples. Enforce the armed/running edit lock.
3. Add schedule-wide arming to the backend interface and controller. Compile once before arming, confirm intent in the UI, count down three seconds, preserve trial rest periods, advance automatically, and latch abort/error without continuing. Keep one record per trial.
4. Verify with deterministic mock-clock and Qt tests, run the regression suite, and document evidence.

Execution is inline following the skill's Codex fallback. Existing unrelated untracked files are preserved.
