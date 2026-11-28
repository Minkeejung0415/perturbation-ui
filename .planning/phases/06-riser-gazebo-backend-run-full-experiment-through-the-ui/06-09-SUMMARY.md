---
phase: 06-riser-gazebo-backend-run-full-experiment-through-the-ui
plan: 09
status: complete
requirements-completed: [RISER-13, RISER-05, RISER-08, RISER-11, RISER-09]
---
# Plan 06-09: RISER workflow UI

Created a scrollable protocol-only workflow tab, gated actions, explicit return-home confirmation, live status/log/error presentation, AP mapping/preview roles, recording folder selection and run-state locks. Labels use plain text. Existing robot_tab.py and live_monitor_tab.py are untouched.

RED aa9df30 failed on missing module; GREEN tab implementation. UI/architecture verification: **32 passed**. Task 1 and Task 2 cases were written together before implementation and delivered together because they share one tab layout; behavior remains as planned. The action table uses dynamic objectName assignment rather than repeating literal setObjectName calls. No ROS launches/hardware or STATE/ROADMAP changes. Full-suite verification follows remaining implementation.
