# RISER marker delivery verification

Commit `0bcfeb7` gates playback on recorder discovery and surfaces a finish-marker delivery failure in the RISER panel when the bag finalizes. Missing bag metadata still fails the trial.

- Focused Windows pytest run: 370 passed, 6 skipped, 1502 deselected.
- Live ROS regression: 1 passed. Consecutive MCAP recordings contained only their own start and finish markers.
- Development Gazebo UI run: calibration took 3 minutes. ROS read back eight edited parameters. Two 12-second trials ran in order, both returned to vertical, and the UI displayed COMPLETE. Stop RISER disconnected and the capture process exited with code 0.
- MCAP payload verification: Trial 1 had 118,957 messages. Trial 2 had 98,629. Each had exactly one start and one finish marker for its own trial number. Both finish payloads had `completed: true`.
- The recording, completion frame, run log, parameter YAML, bags and marker readback are in `output/RISER-Gazebo-Recordings/08-Marker-verification/`. The completion frame is visible at about 6:27 in the 6:35 recording.
- Coverage is limited to Gazebo. The filmed run covered normal completion and Stop RISER.
