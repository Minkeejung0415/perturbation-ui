---
status: complete
---

# MVS linear and logarithmic presets

Added Linear / Logarithmic preset selection, start/end frequencies, count and an explicit Use frequencies button. Defaults are 0.5–20 Hz with 6 points; the existing editable list stays authoritative. The Qt-free helper maps requested points to nearest duration bins, validates Nyquist/positive frequencies, and rejects collisions without silently dropping points. UI explains approximate spacing and reapplication after timing changes. No hardware or real-time code changed.

Verification: focused generator, MVS, library integration, run-lock and architecture tests passed (91 tests before the additional two default-preset cases). Final preset/form rerun: 33 passed. Git diff whitespace check passed. UI verified through headless Qt tests; no manual visual review performed.

Workflow executed inline. No commit created: form and state already contain substantial unrelated work, preserved in place. This summary does not declare any milestone or phase newly complete.
