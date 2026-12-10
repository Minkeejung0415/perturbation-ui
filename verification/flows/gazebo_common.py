"""Drive ExpMaster against a local, isolated Gazebo instance."""
from __future__ import annotations

import fcntl
import math
import os
import sys
import zipfile
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QCheckBox, QFileDialog, QLabel, QLineEdit, QWidget

from perturbation_ui.backend.mock_backend import MockBackend
from perturbation_ui.backend.robot_session import PendulumState, SessionStep
from perturbation_ui.main_window import MainWindow
from perturbation_ui.riser_composition import make_riser_composition
from verification.harness import (
    accept_message_box_later, button, click, screenshot, select_combo, tab, type_into, wait_until,
)
from verification.oracles import log_has_spawner_wait, process_env, ros_processes, spawner_lock_state, write_oracles


def build_app():
    work = Path(os.environ["EXPMASTER_VERIFY_WORKDIR"])
    app = QApplication.instance() or QApplication([])
    env = {key: value for key, value in os.environ.items() if key != "EXPMASTER_RISER_KIND"}
    composition = make_riser_composition(
        MockBackend, env, store_path=work / "riser_connection.json",
        known_hosts_path=work / "known_hosts", ssh_config_path=work / "ssh_config",
    )
    window = MainWindow(composition.backend, composition.session, composition.connection)
    window.setGeometry(0, 0, 1400, 1200)
    window.show()
    return app, composition, window


def select_gazebo(window):
    tab(window, "RISER")
    select_combo(window, "riserBackendCombo", "Gazebo simulation")
    for name in ("riserHostEdit", "riserConnectButton", "riserStartRobotButton", "riserMotionState"):
        assert not window.findChild(QWidget, name).isVisible(), name
    headless = window.findChild(QCheckBox, "riserHeadlessCheck")
    if not headless.isChecked():
        click(headless)


def wait_step(session, state, seconds):
    def ready():
        snapshot = session.snapshot()
        if snapshot.step == SessionStep.ERROR:
            raise AssertionError(snapshot.errors)
        return snapshot.step == state and not snapshot.busy

    wait_until(ready, seconds, state.value, session.snapshot)


def launch_calibrated(window, session):
    button(window, "riserLaunchButton")
    wait_step(session, SessionStep.CONNECTED, 180)
    button(window, "riserCalibrateButton")
    wait_step(session, SessionStep.HOMED, 650)


def prepare(window, session):
    tab(window, "Parameters")
    changes = {"mass": 72.0, "height": 1.75, "viscosity": 220.0, "gravity": 9.7,
               "max_rate_rad_s": 0.08, "lower_pendulum_angle_rad": -0.025,
               "upper_pendulum_angle_rad": 0.025}
    for name, value in changes.items():
        type_into(window, "param_inverted_pendulum." + name, str(value))
    for name in ("param_use_measured_mass", "param_inverted_pendulum.is_male"):
        check = window.findChild(QCheckBox, name)
        if check.isChecked():
            click(check)
    changes["is_male"] = False
    button(window, "parametersUpdateButton")
    tab(window, "RISER")
    button(window, "riserApplyPendulumButton")
    wait_step(session, SessionStep.HOMED, 40)
    observed = session.ros.get_parameters("inverted_pendulum", tuple(changes), 10)
    assert all(observed[key] == value for key, value in changes.items()), observed
    for action, state, budget in (
        ("TareEmpty", SessionStep.EMPTY_TARED, 35),
        ("Spawn", SessionStep.PARTICIPANT_SPAWNED, 320),
        ("Weigh", SessionStep.WEIGHED, 45),
    ):
        button(window, f"riser{action}Button")
        wait_step(session, state, budget)


def run_schedule(app, window, composition, out, trials):
    library = out / "demo-library.zip"
    with zipfile.ZipFile(library, "w") as archive:
        archive.writestr("manifest.yaml", """library_version: '1.0'
sample_rate_hz: 100
duration_s: 12.0
profiles: [A]
variables:
  - {name: ap_torque, file: ap.csv, unit: 'N m'}
""")
        values = [2 * math.sin(2 * math.pi * i / 400) * math.sin(math.pi * i / 1199)**2
                  for i in range(1200)]
        values[-1] = 0.0
        archive.writestr("ap.csv", "A\n" + "\n".join(map(str, values)) + "\n")
    window._setup_tab.load_path(str(library))
    tab(window, "RISER")
    select_combo(window, "riserApVariableCombo", "ap_torque")
    bags = Path(os.environ["EXPMASTER_VERIFY_WORKDIR"]) / "bags"
    bags.mkdir()

    def choose():
        for dialog in app.topLevelWidgets():
            if isinstance(dialog, QFileDialog) and dialog.isVisible():
                dialog.setDirectory(str(bags.parent))
                dialog.findChild(QLineEdit, "fileNameEdit").setText(bags.name)
                dialog.accept()

    QTimer.singleShot(1400, choose)
    button(window, "riserBagRootButton")
    assert composition.session.snapshot().bag_root == str(bags), composition.session.snapshot().bag_root
    (out / "bags-location.txt").write_text(str(bags) + "\n", encoding="utf-8")
    tab(window, "Schedule")
    schedule = window._schedule_tab
    editor = schedule.schedule_editor
    metadata = composition.backend.get_library_metadata()
    for _ in range(trials):
        index = editor.add_trial()
        editor.add_step(index, metadata)
        editor.set_duration(index, 0, 12.0)
        editor.set_profile(index, 0, "ap_torque", "A")
        editor.set_rest(index, 3.0)
    schedule._model.revalidate()
    schedule._sync_feedback(reveal=True)
    schedule.run_strip.refresh()
    accept_message_box_later("Arm All Trials")
    button(window, "runArmButton")
    return bags


def owned_pids(ros_home):
    result = set()
    for pid, _ in ros_processes():
        try:
            if process_env(pid).get("ROS_HOME") == str(ros_home):
                result.add(pid)
        except OSError:
            continue
    return result


def ros_home_matches(ros_home):
    candidates = []
    for pid, argv in ros_processes():
        try:
            env = process_env(pid)
        except OSError:
            continue
        if env.get("GZ_PARTITION") == os.environ["GZ_PARTITION"]:
            candidates.append((argv, env.get("ROS_HOME")))
    return (
        any("ros2 launch" in argv for argv, _ in candidates)
        and any("gz sim" in argv for argv, _ in candidates)
        and all(home == str(ros_home) for _, home in candidates)
    )


def stop(window, session):
    tab(window, "RISER")
    button(window, "riserStopButton")
    wait_step(session, SessionStep.DISCONNECTED, 65)


def main(scenario):
    out = Path(sys.argv[1])
    ros_home = out / "ros_home"
    results = {}
    app, composition, window = build_app()
    session = composition.session
    try:
        select_gazebo(window)
        if scenario == "lock_held":
            lock = ros_home / "locks/ros2-control-controller-spawner.lock"
            lock.parent.mkdir(parents=True, exist_ok=True)
            with lock.open("a") as handle:
                fcntl.flock(handle, fcntl.LOCK_EX)
                button(window, "riserLaunchButton")
                wait_until(lambda: any("controller spawner lock" in label.text().lower()
                                       for label in window._riser_tab.findChildren(QLabel)),
                           15, "controller spawner lock error", session.snapshot)
                results["lock_error_visible"] = True
                stop(window, session)
                results["clean_after_lock_failure"] = not owned_pids(ros_home)
            button(window, "riserLaunchButton")
            wait_step(session, SessionStep.CONNECTED, 180)
            results["launch_after_unlock"] = True
        else:
            launch_calibrated(window, session)
            # Gazebo hosts ros2_control inside its simulation process on this build.
            results["private_ros_home"] = ros_home_matches(ros_home)
            prepare(window, session)
            bags = run_schedule(app, window, composition, out, 2 if scenario == "complete" else 1)
            state = lambda: composition.backend.get_experiment_state().value
            if scenario == "complete":
                wait_until(lambda: state() in ("COMPLETE", "ERROR", "ABORTED"), 300, "schedule ended")
                results["complete"] = state() == "COMPLETE"
            else:
                wait_until(lambda: state() == "RUNNING" and
                           session.snapshot().pendulum_state == PendulumState.PENDULUM_ACTIVE,
                           90, "pendulum active", session.snapshot)
                if scenario == "abort":
                    button(window, "abortButton")
                    wait_until(lambda: state() == "ABORTED", 20, "schedule aborted")
                    tab(window, "RISER")
                    wait_until(lambda: session.snapshot().pendulum_state == PendulumState.VERTICAL,
                               session.settings.return_settle_s + 10, "returned home", session.snapshot)
                    results["holding_label"] = window.findChild(
                        QLabel, "riserPendulumState").text() == "Pendulum: HOLDING"
                else:
                    code, output = session.proc.run(
                        ["ros2", "control", "switch_controllers", "--deactivate", "inverted_pendulum"],
                        session.proc.ros_env(), 15,
                    )
                    assert code == 0, output
                    wait_until(lambda: state() in ("ERROR", "ABORTED"), 30, "backend exit detected")
                    wait_until(lambda: any("inverted_pendulum became inactive" in label.text()
                                           for label in window.findChildren(QLabel)),
                               10, "backend exit visible")
                    results["backend_exit_visible"] = True
            count = 2 if scenario == "complete" else 1
            wait_until(lambda: len(list(bags.glob("*/metadata.yaml"))) == count, 60, "bags finalized")
            results["bags_finalized"] = True
            results["no_spawner_wait"] = not log_has_spawner_wait("\n".join(session.snapshot().log_tail))
        stop(window, session)
        results["no_leaked_processes"] = not owned_pids(ros_home)
        results["lock_free"] = spawner_lock_state(ros_home) in ("free", "absent")
    except Exception:
        results["scenario_completed"] = False
        raise
    finally:
        screenshot(out / "scenario.png")
        passed = write_oracles(out, results)
        window.close()
    if not passed:
        raise SystemExit(1)
