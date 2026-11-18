# Verification

- Targeted UI regression: 61 passed (new ICM tests, existing telemetry, architecture, tabs and shell smoke).
- Command: `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest -p pytestqt.plugin tests/test_icm_stream.py tests/test_telemetry.py tests/test_architecture.py tests/test_tabs.py tests/test_shell_smoke.py` (PowerShell uses `$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'`). Unrelated auto-loaded plugins caused the initial runner to stall; isolated run completed.
- Native C++ mock sender -> real localhost UDP -> UI backend -> PC CSV: 621 sensor rows; STOP received; zero packet gaps, sender drops, malformed packets or display drops.
- Receiver validates/scales nine axes, handles packet gaps/duplicates, defers file creation until samples, protects existing files, preserves CSV when display queue fills, closes UDP on cancellation, and times out when no data arrives.
- Existing shell stub exposed string-vs-enum handling in capture gating; gate now accepts both and the regression passes.
- No board execution or deployment. myRIO ARM compilation succeeded before a final mock-only fault hook; link blocked by Windows Application Control on NI ld.exe. A new deployable ARM v3 binary is not available. Existing v2 device executable uses the same supported UDP wire format.
- Remaining limitations: UDP is lossy and lacks a session ID; timestamps remain estimates; magnetic records still use XYZ-change filtering, now labeled honestly. Hardware freshness/timing validation remains outstanding.

- Final native stream integration suite: ALL PASS, including injected thread-start failures, acquisition failure preserving partial data, and final fsync failure retaining .part. Python compile and edited UI whitespace checks also passed.

## SSH-managed ICM extension
- Regression: 66 tests passed across SSH, ICM UDP, legacy telemetry, architecture, tabs, and shell.
- Final SSH-specific suite: 6 passed, including the added unconfirmed-stop test (67 distinct tests covered overall).
- Verified password visibility/clearing, password and key modes, strict host-key policy, bind-before-launch, authentication failure without CSV creation, per-session Ctrl+C and remote exit confirmation, remote nonzero exit and unconfirmed stop errors.
- No board run or deployment. Device executable defaults to existing /home/admin/icm20948_stream_v2; UI detects PC IP via SSH and preserves UDP data transport.

- SPI follow-up: added validated 10..4000 kHz SSH launch option and UI control defaulting to 100 kHz after observed stage 3b failure. 41 SSH/ICM/legacy telemetry tests passed. Physical cause and slower-speed hardware result remain unverified.
