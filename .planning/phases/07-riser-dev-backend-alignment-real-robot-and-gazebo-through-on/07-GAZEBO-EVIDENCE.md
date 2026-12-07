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

## Sign-off

Pending. The live Gazebo failure blocks simulation verification and the attended real-robot plan. The operator prerequisites and physical session cannot be inferred from mock evidence.
