# ExpMaster — Perturbation Experiment Control Platform

ExpMaster is a desktop app for researchers (Python, PySide6 and pyqtgraph). It replaces the lab's LabVIEW workflow. In it you:

- load a perturbation library
- pick a profile (A–F or None) for each experimental variable
- preview each waveform before it reaches hardware
- schedule, arm, run, abort and review experiments

It drives three kinds of target:

| Target | What it is | How it connects |
|---|---|---|
| **Mock** | Simulated hardware with no devices. This is the default. | Runs inside the app |
| **myRIO** | NI myRIO for live sensor capture and per-trial playback | SSH from the **Live Monitor** tab |
| **RISER** | The RISER balance robot, in the Gazebo simulator or the real robot (`riserms`) | ROS 2 Jazzy and ros2_control. The real robot is reached over SSH from the **Robot connection** panel |

Researchers and operators don't need ROS commands or a terminal for day-to-day use. A terminal is only needed for the one-time install on each PC.

---

## Ground rules (read before changing code)

These are enforced by tests (`tests/test_architecture.py`) and spelled out in [CLAUDE.md](CLAUDE.md).

- **The UI is never the real-time loop.** Waveforms are loaded, validated and prepared before a run. The ros2_control controller only streams a prepared buffer. It must never parse CSV files, touch the filesystem, do blocking I/O or allocate memory inside its update loop.
- **A perturbation is identified by `(variable, profile)`.** `C` on `force_x` is not the same waveform as `C` on `force_y`. Variables and profiles always come from the library metadata, never hard-coded.
- **Experiments follow an explicit state machine:** IDLE → READY → ARMED → RUNNING → COMPLETE / ABORTED / ERROR.
  - START is impossible before ARMED.
  - The configuration is locked while RUNNING.
  - ABORT is always available.
  - Invalid libraries never reach READY. They are rejected with a specific message, never silently repaired.
- **Hardware safety:**
  - Test new behaviour against mock or Gazebo before any hardware.
  - Never bypass a safety limit to make a test pass.
  - The real robot always starts with **motion inhibited** (`commissioning_disabled:=1`). Enabling motion needs an explicit confirmation in the UI and an operator present.

---

## Install

### A. Windows (development, mock and myRIO)

Requires Python 3.10 or newer.

```powershell
pip install -e ".[dev]"
python -m perturbation_ui          # launch ExpMaster (mock backend)
python -m perturbation_ui --myrio  # mock backend, trials also played on the myRIO
```

### B. WSL Ubuntu 24.04 (RISER: Gazebo and real robot)

Do this once per PC. It is the only part that needs a terminal.

1. **Install WSL Ubuntu 24.04, ROS 2 Jazzy and Gazebo Harmonic.** Also install `ros-jazzy-ros2controlcli`, which is used only for diagnostics.
2. **Turn on WSL mirrored networking.** ROS discovery doesn't work through NAT. Put this in `%UserProfile%\.wslconfig`:
   ```ini
   [wsl2]
   networkingMode=mirrored
   ```
   Then run `wsl --shutdown` and reopen WSL.
3. **Allow the robot's ROS traffic through the Windows firewall.** WSL blocks inbound traffic by default. In an admin PowerShell (ask the lab manager for the robot's current IP, which is a DHCP lease and can change):
   ```powershell
   New-NetFirewallHyperVRule -Name ROS2-riserms -DisplayName "ROS2 from riserms" -Direction Inbound -VMCreatorId '{40E0AC32-46A5-438A-A0B2-2B479E8F2E90}' -Protocol UDP -RemoteAddresses <robot-ip> -Action Allow
   # if the robot's IP changes later:
   Set-NetFirewallHyperVRule -Name ROS2-riserms -RemoteAddresses <new-ip>
   ```
4. **Build the RISER backend workspace.** The backend repository is riser-control, branch `development`. Build it in WSL at `~/riser-control`; see [docs/riser-gazebo.md](docs/riser-gazebo.md):
   ```bash
   source /opt/ros/jazzy/setup.bash
   cd ~/riser-control && colcon build --cmake-args -DCMAKE_BUILD_TYPE=Release
   ```
5. **Create the app's Python environment.** It must see the ROS system packages (`rclpy`):
   ```bash
   python3 -m venv --system-site-packages ~/expmaster-venv
   ~/expmaster-venv/bin/pip install -e "/mnt/c/<path-to>/perturbation-ui[dev]"
   ```
6. **Add the desktop shortcut.** In Windows PowerShell, from this repository:
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\install-desktop-shortcut.ps1
   ```
   This creates **ExpMaster (RISER)** on the Desktop. It runs `scripts/expmaster-launch.sh` in WSL, which sources ROS and the workspace and starts the app. The launch log is `~/.local/state/expmaster/launch.log` in WSL.

---

## Running

### Mock and the research workflow

Launch with `python -m perturbation_ui`. Everything runs simulated.

- **Generator:** select an existing variable to fill in its unit and limits, edit them, then click **Update Variable**. Profiles that fall outside new limits are rejected. Typing a new name creates a new variable.
- **Synchronization:** configures the SyncMs pulse separately from the perturbation profiles. Click **Apply & Preview SyncMs**. Every trial must be longer than twice the pulse, or arming is refused. **Disable SyncMs** removes it.
- **Schedule:**
  - **Arm All Trials** asks for confirmation, then counts down 3 s and runs every trial in order with its rest period.
  - **Disarm** cancels the countdown, and **ABORT** stops the whole sequence.
  - Everything stays locked while the schedule runs.

Older libraries that declare SyncMs as a perturbation are rejected with a message pointing to Synchronization.

### myRIO

Open the **Live Monitor** tab. See [docs/myrio-live-monitor.md](docs/myrio-live-monitor.md) and [docs/myrio-icm-stream.md](docs/myrio-icm-stream.md). The device-side code lives in [device/myrio/](device/myrio/).

### RISER in Gazebo

Open **ExpMaster (RISER)**, go to the **RISER** tab and choose **Gazebo** in **Robot connection**. Then:

1. Launch, calibrate and tare.
2. Weigh the subject.
3. Load a library and arm a trial.

The full procedure is in [docs/riser-gazebo.md](docs/riser-gazebo.md). **Mock G5 bench** runs the mock drive backend locally, so you can rehearse the status and inhibit checks without hardware.

### RISER real robot (`riserms`), from the UI

The whole flow is in the **Robot connection** panel on the **RISER** tab:

1. **Choose the target and fill in the fields.** Select **Real robot (riserms)**, then enter the host, user, ROS domain ID, enabled axes and the robot's CSV folder. **Advanced** has the port and the robot's workspace path. Settings are saved on Connect and on close.
2. **Click Connect.** This works in one of two ways:
   - **First time on a PC:** the app shows the robot's SSH fingerprint. Click **Trust and continue** only if it matches the fingerprint the lab administrator reads on the robot. The app then asks once for the robot account's password, creates its own key and installs it. Later connections use the key and ask for nothing.
   - **Existing SSH setup in WSL:** if `~/.ssh/config` already has a `Host` entry for the robot with an approved key, and `~/.ssh/known_hosts` holds the robot's host key, type that host alias. The app reuses both and won't prompt.
3. **Click Start robot.** This launches the robot's ROS bringup remotely with motion inhibited, then attaches. Check the motion badge, the drive feedback and the robot log.
4. **Enable motion** only under the attended procedure, with the operator present. It needs three confirmations and restarts the bringup with motion allowed. **Inhibit motion** goes back.
5. **Disconnect** leaves the robot running. When closing the app, **Leave robot running** is the default. **Stop robot and close** stops the bringup that the app started.

On the robot, the app keeps its state in `~/.local/state/expmaster-ui/`: the pid, the launch settings, the logs and a private `ros_home/`.

The full operator guide, the error messages and a manual terminal fallback for diagnosis are in [docs/riser-real-robot.md](docs/riser-real-robot.md).

If the app connects but shows no telemetry from the robot, run `ROS_DOMAIN_ID=<domain> ros2 daemon start` in WSL and reattach. A two-process ROS setup in WSL sometimes needs another participant before discovery works. Also check that the firewall rule from install step 3 has the robot's current IP.

---

## Project status (December 2026)

| Area | Status |
|---|---|
| Library loading and validation, generator, scheduling, previews, mock runs | Done |
| myRIO live capture and trial playback | Done |
| RISER in Gazebo (complete, abort and backend-exit trials, with bag recording) | Done and verified through the UI with recordings |
| RISER real robot, UI-driven connection (Phase 07.1) | Verified end to end against a local SSH stand-in robot. **On the real `riserms`, it has been tested up to connecting and attaching to the robot's ROS backend.** |
| RISER real robot, motion-enabled trials | **Not yet done.** This needs the attended session with the operator (plan 07.1-19 / 07-22). |

Known backend facts (riser-control `development` at a6e1541 or later):

- Joint states and the ankle wrench are published and recorded at **25 Hz**. The 1 kHz ankle-wrench broadcaster was removed upstream.
- ABORT requests `return_to_home` and stops multisine. The backend has no CSV cancel, so a CSV that has already started may finish.

---

## Testing

```powershell
python -m pytest tests -q                      # Windows: full suite
```
```bash
# WSL: includes the Linux-only SSH stand-in and process tests
~/expmaster-venv/bin/python -m pytest tests -q -m "not gazebo"
```

The test suite runs Qt offscreen by default (`tests/conftest.py`). A small set of known failures is recorded in `.planning/phases/07.1-*/07.1-BASELINE.md`. A change must not add any new ones.

**Recorded UI verification** (WSL, Xvfb and ffmpeg). [verification/](verification/) drives the real app through scripted scenarios: four in Gazebo and three against an in-process SSH stand-in robot running the mock bench. Each run produces a video, a log and machine-checked pass/fail results:

```bash
bash verification/run_loop.sh 01-gazebo-complete verification/flows/gazebo_complete.py 81 121
```

Evidence goes to `output/RISER-Connection-Recordings/`, which is not committed. These runs never touch the real robot.

---

## Repository layout

| Path | Contents |
|---|---|
| `src/perturbation_ui/backend/library/`, `generator/`, `schedule.py` | Library format and validation, waveform generator, trial scheduler |
| `src/perturbation_ui/backend/experiment/` | Experiment state machine and run control |
| `src/perturbation_ui/backend/riser/` | RISER adapter: ROS session, Gazebo and bench launch, SSH connection, remote bringup, CSV transfer |
| `src/perturbation_ui/backend/myrio_*`, `icm_*`, `telemetry.py` | myRIO playback and live capture |
| `src/perturbation_ui/widgets/` | Qt UI. Widgets talk only to backend interfaces, never to ROS directly. |
| `src/perturbation_ui/riser_composition.py`, `main.py` | Wires the app together |
| `tests/` | pytest suite, with fakes and the SSH stand-in in `tests/support/` |
| `verification/` | Recorded UI scenario harness |
| `scripts/` | WSL launcher and desktop-shortcut installer |
| `device/myrio/` | myRIO-side programs |
| `examples/` | Sample perturbation libraries |
| `docs/` | Operator and setup guides |
| `.planning/` | Project planning: roadmap, phase plans, summaries, decisions |

---

## How work is organised

This project uses **GSD** (`.planning/`) for planning and execution. Each feature is a phase in `.planning/ROADMAP.md`. Each phase has a context file, plans, summaries and verification evidence. Decisions are recorded in each phase's CONTEXT and DISCUSSION-LOG files and in `.planning/PROJECT.md`. Current position: `.planning/STATE.md`.

When you contribute:

- Keep the architecture boundary.
- Add tests with every change.
- Prove behaviour on mock or Gazebo before hardware.
- Record decisions where the next person will find them.
