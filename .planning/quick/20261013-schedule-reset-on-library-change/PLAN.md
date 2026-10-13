---
type: quick
slug: schedule-reset-on-library-change
created: 2026-10-13
---

# Reset the schedule on library change; scroll the issue panel with the trials

Researcher report: after loading a different library, the Schedule tab keeps the old
trials and immediately shows "choose None or a profile" errors for the new
variables. The issue panel sits outside the trial scroll area, so a long issue
list permanently shrinks the space for trials.

## Tasks

1. A loaded, replaced or cleared library starts an empty schedule (supersedes
   D-14 "never reset"). Generator (session) edits keep the schedule unless the
   set of variable names changes. A locked (running) schedule is never cleared.
2. Move `ScheduleIssuePanel` into `ScheduleTrialList`'s scrolled content, below
   the last trial, so it scrolls with the trials.
3. Remove the now-unreachable "Your N trials are kept" empty-state copy.
4. Update the tests that locked in the keep behavior; add tests for reset,
   lock guard, Generator-edit rule and issue-panel placement.
