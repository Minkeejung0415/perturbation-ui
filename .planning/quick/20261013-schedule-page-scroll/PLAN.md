---
type: quick
slug: schedule-page-scroll
created: 2026-10-13
---

# Make the run strip part of the scrolling Schedule page

Researcher report: the trial run strip (picker, Arm/Disarm/Acknowledge, status)
stays fixed above the schedule and eats vertical space; it should scroll with
the page like the trials and the issue list.

## Tasks

1. Put the run strip, trial toolbar, locked note, semantics note and the
   "No trials yet" message in a header inside `ScheduleTrialList`, so the whole
   page is one scroll area; only the summary footer stays pinned.
2. Keep D-23 (strip reachable without a library, e.g. to acknowledge a latched
   abort): move the strip to the top of the empty page when no valid library is loaded.
3. Hide the issue panel while the schedule has no trials (the no-trials message
   already says to add one).
4. Update layout tests.
