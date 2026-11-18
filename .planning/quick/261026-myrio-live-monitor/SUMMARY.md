# Verification

Implemented abstract TelemetrySource with simulated and bounded SSH adapters, validated CSV capture worker, and Live Monitor plot/recording controls. Existing main-window edits preserved. Hardware not executed or deployed.

Tests: python -m pytest tests/test_telemetry.py tests/test_tabs.py tests/test_experiment_ui_flow.py tests/test_abort_flow.py -q ? 35 passed. Covers 200-row simulation/plot, no overwrite, malformed data, partial connection failure, SSH authentication failure propagation, cancellation, experiment/capture exclusion and existing abort flow.

Remaining user verification: integrated SSH capture on RIO Wi-Fi, using verified host key/noninteractive authentication. No new remote binary. No claim that Wi-Fi reset root cause is resolved. No changes to milestone completion status.


## Password authentication follow-up
User requested UI password entry. Added masked Password/SSH key selection, in-memory Paramiko password authentication with keyboard-interactive fallback and existing known-host validation. New dependency justified by noninteractive OpenSSH lacking direct in-memory password entry. No credentials stored in files or command lines. Tests for successful/failed authentication, secret cleanup/redacted errors, and masked/cleared input. 38 targeted tests passed. Actual myRIO authentication still requires user verification; no hardware command executed by agent.


## Adjustable duration / continuous follow-up
Added duration seconds and Continuous controls. Both SSH adapters send heartbeat P / Stop S over stdin and wait for remote exit. Remote C++ adds validated --duration / --continuous / --control-stdin, five-second heartbeat timeout, EOF/signal handling, and nonblocking stdout in control mode. All normal stop paths close FPGA. CaptureSession drains until acknowledgment. Plot retains bounded history.

Verification: 41 UI/regression tests passed before adding an extra stop-ack test; telemetry suite then 19 passed (42 combined targeted cases). Native Windows C++ mock executable ran: .25-second capture, valid close, invalid argument rejection. Updated ARM executable built successfully. Linux-specific stdin/heartbeat handling compiled for ARM but has not been executed on the device; user upload and stop/connection-loss validation remain. No remote execution/deployment performed.
