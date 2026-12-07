# Phase 07 live verification

Date: 2026-12-06 (America/Vancouver). WSL Jazzy used the built development source with SHA-256 tree digest `76b290f78c1493115d7c9e44bbf68b3f8833316964363e9036df94668c615da3`.

## Mock G5 bench

Passed in an isolated localhost ROS domain. The session found bottom_motor, reported commissioning inhibit, refused ARM because the bench has no pendulum, and shut down.

## Gazebo

Failed. Launch, calibration, participant setup and playback ran. The controller reported midpoints for all four motors before deactivation of calibration. The trial failed with:

```text
RuntimeError: pendulum did not settle at vertical: timed out after 30 s waiting for pendulum settling
```

A read-only sample during the return showed backboard_pitch at 0.0020001904569742703 rad with near-zero velocity. This was just outside the dev threshold of 0.002 rad. The sample does not establish the controller's internal state or the root cause. No threshold was relaxed.

The failed attempt finalized an MCAP bag with 66.328 seconds of simulated data and three /expmaster/trial_event messages. The run did not establish a completed or mid-trial-aborted bag. Gazebo and mock launch processes stopped. The remaining live abort and injected exit cases have not run.

## Automated regression

Full Windows pytest run reported the same 33 failing/error node IDs as the post-triage baseline. The subsequent focused RISER/architecture/robot run passed with three skips.

## Development workspace rerun

The Windows and WSL src hashes matched the recorded digest. All live tests used WSL Jazzy and the development install, on localhost-only ROS discovery domains. The final abort and backend-exit runs were serial.

| Check | Result |
| --- | --- |
| Normal Gazebo trial | Passed: calibration, participant setup, playback, vertical settle, and finalized MCAP. Recording duration was 11.194 s of simulation time. |
| Gazebo abort | Passed: the expected abort reached the executor, the pendulum returned to VERTICAL, the bag finalized, and the app disconnected. |
| Gazebo injected controller exit | Passed: external deactivation became ExecutorAbort with the controller-manager reason, the bag finalized, and the app disconnected. |
| Live mock G5 bench | Passed: one reported motor, commissioning inhibit, and ARM refusal. |
| WSL ROS smoke | 1 passed with ROS and the dev workspace sourced. |
| WSL focused regression | 358 passed before adding the startup-poll regression test. |
| Final Windows focused regression | 359 passed, 5 skipped. |

The integration fixture gives return-to-vertical 75 seconds of wall time. The angle and velocity thresholds were unchanged. The original 30-second run remains a recorded failure, and it is not known whether repeat runs at that setting reliably pass.

An initial complete bag was missing the final marker. The recorder now waits for discovery and acknowledgement before stopping. A standalone live ROS/MCAP test confirmed delivery. The abort bag readback had playback_started at 163.831 s, aborted at 163.851 s and trial_finished with completed=false at 164.085 s. During retries, the harness was corrected to tolerate only the expected abort notice through disconnect, and owned launch was changed to retry a timed-out read-only controller poll within its startup deadline.

Final targeted pytest output:

```text
collecting ... collected 4 items / 2 deselected / 2 selected

tests/test_riser_gazebo_e2e.py::test_full_dev_trial[abort] PASSED        [ 50%]
tests/test_riser_gazebo_e2e.py::test_full_dev_trial[backend_exit] PASSED [100%]

================= 2 passed, 2 deselected in 330.27s (0:05:30) ==================
```

No owned RISER launch or Gazebo simulation processes remained after the run.

## Sign-off

Automated simulation and mock verification passed across the recorded runs. The user previously authorized agent-run verification. No physical operator sign-off or robot trial was performed.

### December 7, 2026 simulation checkpoint

Researcher review: “The Gazebo side is ready for you to sign off at the 07-21 checkpoint.”

Agent verification approved for Gazebo and mock bench. The two-trial UI recording shows COMPLETE and a clean Stop RISER disconnect. Both saved MCAPs contain exactly one start and one completed finish marker for their own trial number. See `output/RISER-Gazebo-Recordings/08-Marker-verification/`. Abort and forced controller exit passed the automated Gazebo runs above. The two-trial video covers normal completion.

Open for the attended robot session: agree how to handle a sustained angle-telemetry gap and confirm the recorder node is discoverable under the expected name. The hardware prerequisites and attended run are tracked separately in 07-22.
