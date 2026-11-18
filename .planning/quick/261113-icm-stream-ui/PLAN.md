# ICM-20948 stream integration

User-authorized scope: correct stream diagnostics/cleanup in myRIO-EVS and connect its telemetry to Live Monitor.

The current milestone is complete; this is a separate bounded follow-up. Receive-only UDP telemetry does not change experiment state, sensor configuration, ROS control, or real-time execution. Existing SSH internal-accelerometer workflow remains available.

Acceptance: ICMU v1 packets validated/scaled in backend worker; all nine axes plotted in three unit groups; PC CSV never overwrites and is created only on sensor data; loss/timeout reported; bounded UI event queue; cancellation closes receiver; existing experiment safety gating retained. Synthetic tests before any hardware use. Device binary log remains authoritative. Stop receiver does not stop remote recording.

## Authorized SSH extension
User requested the ICM capture be launched through the program using SSH credentials. Bind UDP first, verify host keys, launch the configured executable through a dedicated PTY, detect the local IP, and stop using Ctrl+C with exit confirmation. Preserve experiment gating and test with mocked SSH before hardware use.
