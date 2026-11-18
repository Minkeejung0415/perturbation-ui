# MVS frequency presets

User-approved extension of Phase 03.2's deferred frequency presets.

1. Add a Qt-free helper for linear/logarithmic lists, snapped explicitly to duration bins; reject invalid ranges, Nyquist violations and duplicate bins.
2. Add preset controls (default Linear, 0.5–20 Hz, 6 frequencies) and an explicit Use frequencies button. Retain the editable custom list as the source of truth.
3. Verify numerical spacing, invalid inputs, form application and existing generator tests. Preserve unrelated ongoing changes; do not commit pre-existing edits.

Acceptance: researchers can apply either preset, inspect/edit the actual frequencies, and generate through existing validation and safety gates.
