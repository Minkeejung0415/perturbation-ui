"""Run the real connection UI against an isolated local SSH server and mock drives."""
from __future__ import annotations

import fcntl
import json
import os
import secrets
import sys
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QLabel, QLineEdit, QPlainTextEdit,
    QPushButton, QSpinBox, QToolButton,
)

from support.ssh_standin import StandInSshServer
from support.local_bash_host import LocalBashRemoteHost
from perturbation_ui.backend.experiment.state import ExperimentState
from perturbation_ui.backend.mock_backend import MockBackend
from perturbation_ui.backend.riser.bringup_driver import SshBringupDriver
from perturbation_ui.backend.robot_connection import BringupState, ConnectionStep
from perturbation_ui.main_window import MainWindow
from perturbation_ui.riser_composition import make_riser_composition
from verification.harness import accept_message_box_later, button, click, find_dialog, screenshot, select_combo, tab, type_into, wait_until
from verification.oracles import (
    authorized_keys_state, bringup_json, fingerprint_of, known_hosts_lines, process_env,
    ros_processes, sha256_file, write_oracles,
)
from verification.standin_recipe import StandInMockRecipe


def check_dialog(name, button_name):
    wait_until(lambda: find_dialog(name) is not None, 25, name)
    dialog = find_dialog(name)
    click(dialog.findChild(QPushButton, button_name))
    return dialog


def label(window, name):
    return window.findChild(QLabel, name).text()


def connect_wait(window, connection):
    button(window, "riserConnectButton")
    wait_until(lambda: connection.snapshot().step == ConnectionStep.CONNECTED
               and not connection.snapshot().busy, 30, "connected", connection.snapshot)


def fill(window, port, home):
    select_combo(window, "riserBackendCombo", "Real robot (riserms)")
    for name, value in (("riserHostEdit", "127.0.0.1"), ("riserUserEdit", "smplab"),
                        ("riserRemoteCsvEdit", str(home / "expmaster-csv"))):
        type_into(window, name, value)
        QTest.keyClick(window.findChild(QLineEdit, name), Qt.Key_Tab)
    for name in ("riserAxisHipCheck", "riserAxisTorsoCheck"):
        check = window.findChild(QCheckBox, name)
        if check.isChecked():
            click(check)
    click(window.findChild(QToolButton, "riserAdvancedToggle"))
    spin = window.findChild(QSpinBox, "riserPortSpin")
    spin.setValue(port)
    workspace = os.environ.get("EXPMASTER_RISER_WS", str(Path.home() / "riser-control/install/setup.bash"))
    type_into(window, "riserWorkspaceEdit", workspace)
    QTest.keyClick(window.findChild(QLineEdit, "riserWorkspaceEdit"), Qt.Key_Tab)


def setup_key(window, connection, server, known_hosts, *, refuse_first=False):
    button(window, "riserConnectButton")
    name = "riserHostKeyDialog"
    wait_until(lambda: find_dialog(name) is not None, 25, "host fingerprint prompt")
    prompt = find_dialog(name)
    assert prompt.findChild(QPlainTextEdit, "riserFingerprintBox").toPlainText().strip() == fingerprint_of(
        server.host_key_pub_path)
    if refuse_first:
        button(prompt, "riserHostKeyRefuseButton")
        wait_until(lambda: not connection.snapshot().busy, 15, "host refusal", connection.snapshot)
        assert not known_hosts.exists()
        assert "trust" in label(window, "riserConnStatusDetail").lower() or connection.snapshot().issue is not None
        button(window, "riserConnectButton")
    check_dialog(name, "riserHostKeyTrustButton")
    wait_until(known_hosts.is_file, 10, "verified host key persisted")
    assert known_hosts_lines(known_hosts)[0] == 1
    if refuse_first:
        enter_password("rejected-" + secrets.token_hex(8))
        wait_until(lambda: (dialog := find_dialog("riserKeySetupDialog")) is not None
                   and dialog.findChild(QLabel, "riserKeySetupRetry") is not None,
                   25, "password retry")
        assert not (server.home / ".ssh/authorized_keys").exists()
    field = enter_password(server.password)
    wait_until(lambda: connection.snapshot().step == ConnectionStep.CONNECTED
               and not connection.snapshot().busy, 30, "key-only connection after setup", connection.snapshot)
    try:
        assert field.text() == ""
    except RuntimeError:
        pass  # The panel already destroyed the completed dialog.
    keys, directory_mode, file_mode = authorized_keys_state(server.home)
    assert (len(keys), directory_mode, file_mode) == (1, "0700", "0600")
    assert server.auth_log[-1][0] == "publickey"


def enter_password(password):
    wait_until(lambda: find_dialog("riserKeySetupDialog") is not None, 25, "key setup prompt")
    dialog = find_dialog("riserKeySetupDialog")
    field = dialog.findChild(QLineEdit, "riserKeySetupPassword")
    field.setText(password)
    button(dialog, "riserKeySetupOk")
    return field


def wait_bringup(connection, state, seconds=300):
    wait_until(lambda: connection.snapshot().bringup == state and not connection.snapshot().busy,
               seconds, state.value, connection.snapshot)


def owned_pids(home):
    found = []
    for pid, _ in ros_processes():
        try:
            if process_env(pid).get("HOME") == str(home):
                found.append(pid)
        except OSError:
            continue
    return found


def bringup_pid(home):
    # The second field is the process start tick used to detect PID reuse.
    pid, _start_tick = (home / ".local/state/expmaster-ui/bringup.pid").read_text().split()
    return int(pid)


def clean_failed_standin(home):
    """Stop only the mock launch that belongs to this attempt, even after SSH loss."""
    record = home / ".local/state/expmaster-ui/bringup.pid"
    if not record.exists():
        return
    pid = bringup_pid(home)
    try:
        args = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
        local_mock = b"drive_backend:=mock" in args and process_env(pid).get("HOME") == str(home)
    except OSError:
        return
    if local_mock:
        SshBringupDriver(LocalBashRemoteHost(str(home), "/usr/bin")).stop()


def exercise_bringup(build, window, composition, server, work):
    home = server.home
    connection, session = composition.connection, composition.session
    button(window, "riserStartRobotButton")
    wait_bringup(connection, BringupState.RUNNING_ATTACHED)
    initial = bringup_json(home)
    assert int(initial["commissioning_disabled"]) == 1
    pid = bringup_pid(home)
    ros_home = home / ".local/state/expmaster-ui/ros_home"
    env = process_env(pid)
    argv = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
    assert b"commissioning_disabled:=1" in argv and env["ROS_HOME"] == str(ros_home)
    wait_until(lambda: "[controller_manager]" in
               window.findChild(QPlainTextEdit, "riserLogTail").toPlainText(), 30, "remote log")
    assert "inhibited" in label(window, "riserMotionState").lower()
    assert not window.findChild(QPushButton, "riserStartRobotButton").isEnabled()

    original_state = composition.backend.get_experiment_state
    try:
        composition.backend.get_experiment_state = lambda: ExperimentState.ARMED
        window.run_controller.state_changed.emit()
        QTest.qWait(350)
        for name in ("riserStopRobotButton", "riserMotionToggleButton"):
            control = window.findChild(QPushButton, name)
            assert not control.isEnabled() and control.toolTip()
    finally:
        composition.backend.get_experiment_state = original_state
        window.run_controller.state_changed.emit()

    button(window, "riserMotionToggleButton")
    dialog = find_dialog("riserEnableMotionDialog")
    confirm = dialog.findChild(QPushButton, "riserEnableMotionConfirm")
    assert not confirm.isEnabled()
    button(dialog, "riserEnableMotionKeep")
    assert bringup_pid(home) == pid
    button(window, "riserMotionToggleButton")
    dialog = find_dialog("riserEnableMotionDialog")
    for index in range(1, 4):
        click(dialog.findChild(QCheckBox, f"riserEnableConfirm{index}"))
    button(dialog, "riserEnableMotionConfirm")
    wait_bringup(connection, BringupState.RUNNING_ATTACHED)
    enabled = bringup_json(home)
    enabled_pid = bringup_pid(home)
    assert enabled_pid != pid and int(enabled["commissioning_disabled"]) == 0
    assert label(window, "riserRealBanner") == "REAL ROBOT — MOTION ENABLED"
    assert not session.snapshot().motion_confirmed
    accept_message_box_later("Restart inhibited")
    button(window, "riserMotionToggleButton")
    wait_bringup(connection, BringupState.RUNNING_ATTACHED)
    current = bringup_json(home)
    pid = bringup_pid(home)
    assert pid != enabled_pid and int(current["commissioning_disabled"]) == 1

    csv = work / "sample.csv"
    csv.write_text("0\n1\n0\n")
    remote = home / "expmaster-csv"
    session._file_transfer.upload(csv, str(remote), "sample.csv", 15)
    assert sha256_file(csv) == sha256_file(remote / "sample.csv")
    assert list(remote.iterdir()) == [remote / "sample.csv"]
    assert remote.stat().st_mode & 0o777 == 0o700

    button(window, "riserDisconnectButton")
    wait_until(lambda: connection.snapshot().step == ConnectionStep.DISCONNECTED, 15, "disconnected")
    assert Path(f"/proc/{pid}").exists()
    connect_wait(window, connection)
    wait_bringup(connection, BringupState.RUNNING_ATTACHED)
    assert bringup_pid(home) == pid
    # The mock drive bench cannot run a perturbation. Drive the application's
    # run-state signal to test the real ABORT control during the SSH loss.
    original_controls = composition.backend.get_run_controls
    try:
        composition.backend.get_experiment_state = lambda: ExperimentState.RUNNING
        composition.backend.get_run_controls = lambda: replace(original_controls(), can_abort=True)
        window.run_controller.state_changed.emit()
        assert window.status_banner.abort_button.isEnabled()
        server.drop_connections()
        wait_until(lambda: connection.snapshot().step == ConnectionStep.LOST, 20, "connection lost")
        assert Path(f"/proc/{pid}").exists() and session.snapshot().attached
        assert window.status_banner.abort_button.isEnabled()
    finally:
        composition.backend.get_experiment_state = original_state
        composition.backend.get_run_controls = original_controls
        window.run_controller.state_changed.emit()
    connect_wait(window, connection)
    wait_bringup(connection, BringupState.RUNNING_ATTACHED)

    accept_message_box_later("Stop robot")
    button(window, "riserStopRobotButton")
    wait_bringup(connection, BringupState.STOPPED, 65)
    spawner = ros_home / "locks/ros2-control-controller-spawner.lock"
    spawner.parent.mkdir(parents=True, exist_ok=True)
    with spawner.open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        button(window, "riserStartRobotButton")
        wait_until(lambda: "spawner lock" in label(window, "riserConnStatusDetail").lower()
                   or "spawner lock" in label(window, "riserConnStatusHeading").lower(),
                   15, "spawner lock reported", connection.snapshot)
        assert not owned_pids(home)

    button(window, "riserStartRobotButton")
    wait_bringup(connection, BringupState.RUNNING_ATTACHED)
    pid = bringup_pid(home)
    accept_message_box_later("Leave robot running")
    assert window.close() and Path(f"/proc/{pid}").exists()
    window, composition = build()
    connect_wait(window, composition.connection)
    wait_bringup(composition.connection, BringupState.RUNNING_ATTACHED)
    assert bringup_pid(home) == pid
    accept_message_box_later("Stop robot")
    button(window, "riserStopRobotButton")
    wait_bringup(composition.connection, BringupState.STOPPED, 65)
    assert not owned_pids(home)
    return window


def main(scenario):
    out = Path(sys.argv[1])
    work = Path(os.environ["EXPMASTER_VERIFY_WORKDIR"])
    home = work / "standin-home"
    known_hosts = work / "known_hosts"
    ssh_config = work / "ssh_config"
    ssh_config.touch()
    store = work / "riser_connection.json"
    password = secrets.token_urlsafe(12)
    app = QApplication([])
    windows = []
    domain = os.environ["ROS_DOMAIN_ID"]

    def build(overrides=None):
        env = {k: v for k, v in os.environ.items() if k != "EXPMASTER_RISER_KIND"}
        env["EXPMASTER_RISER_SSH_KEY"] = str(work / "client_key")
        if overrides:
            env.update(overrides)
        composition = make_riser_composition(
            MockBackend, env, store_path=store, bringup_recipe=StandInMockRecipe(),
            known_hosts_path=known_hosts, ssh_config_path=ssh_config,
        )
        window = MainWindow(composition.backend, composition.session, composition.connection)
        window.setGeometry(0, 0, 1400, 1200)
        window.show()
        tab(window, "RISER")
        windows.append((window, composition))
        return window, composition

    results = {}
    server = StandInSshServer(home, password=password, exec_timeout_s=60).start()
    try:
        window, composition = build()
        if scenario == "settings":
            select_combo(window, "riserBackendCombo", "Mock G5 bench")
            assert window.close()
            window, composition = build()
            assert window.findChild(QComboBox, "riserBackendCombo").currentText() == "Mock G5 bench"
            results["close_without_connect_persists_backend"] = True
        fill(window, server.port, home)
        spin = window.findChild(QSpinBox, "riserDomainSpin")
        spin.setValue(int(domain))
        setup_key(window, composition.connection, server, known_hosts, refuse_first=scenario == "connect")
        results["pinned_key_and_secure_modes"] = True
        if scenario == "connect":
            connection = composition.connection
            button(window, "riserDisconnectButton")
            wait_until(lambda: connection.snapshot().step == ConnectionStep.DISCONNECTED, 15)
            connect_wait(window, connection)
            assert server.auth_log[-1][0] == "publickey" and find_dialog("riserKeySetupDialog") is None
            button(window, "riserDisconnectButton")
            wait_until(lambda: connection.snapshot().step == ConnectionStep.DISCONNECTED, 15)
            port = server.port
            original = known_hosts_lines(known_hosts)
            server.stop()
            server = StandInSshServer(home, password=password, port=port).start()
            button(window, "riserConnectButton")
            wait_until(lambda: connection.snapshot().step == ConnectionStep.FAILED, 25, "host key changed")
            assert "mismatch" in str(connection.snapshot().issue).lower() or "changed" in label(window, "riserConnStatusHeading").lower()
            assert find_dialog("riserHostKeyDialog") is None and known_hosts_lines(known_hosts) == original
            results["changed_host_key_refused"] = True
        elif scenario == "bringup":
            window = exercise_bringup(build, window, composition, server, work)
            results["bringup_motion_reconnect_csv_and_stop"] = True
        else:
            assert window.close()
            window, composition = build()
            fields = composition.connection.snapshot().fields
            assert (fields.host, fields.user, fields.port, fields.ros_domain_id) == (
                "127.0.0.1", "smplab", server.port, int(domain))
            assert not any("password" in key for key in json.loads(store.read_text()))
            assert window.close()
            window, _ = build({"EXPMASTER_RISER_ROS_DOMAIN_ID": "77"})
            spin = window.findChild(QSpinBox, "riserDomainSpin")
            assert spin.value() == 77 and spin.isReadOnly()
            assert "EXPMASTER_RISER_ROS_DOMAIN_ID" in spin.toolTip()
            results["restored_settings_and_override"] = True
    except Exception:
        results["scenario_completed"] = False
        raise
    finally:
        screenshot(out / "scenario.png")
        try:
            for window, composition in reversed(windows):
                if window.isVisible():
                    composition.connection.shutdown(stop_robot=True)
                    composition.session.shutdown()
                    window.hide()
        finally:
            server.stop()
            results["no_leaked_processes"] = not owned_pids(home)
            if not results["no_leaked_processes"]:
                clean_failed_standin(home)
            passed = write_oracles(out, results)
    if not passed:
        raise SystemExit(1)
