"""Opt-in target test. Run only after the Phase 06-17 human prerequisites."""
import importlib.util
import os
from pathlib import Path
import sys
import time
import numpy as np
import pytest

from perturbation_ui.backend.compiler import TrialPlan
from perturbation_ui.backend.library.models import LibraryMetadata, VariableInfo
from perturbation_ui.backend.robot_session import SessionStep
from perturbation_ui.backend.riser.settings import RiserSettings
from perturbation_ui.backend.riser.service import RiserService
from perturbation_ui.backend.riser.process_port import SubprocessProcessPort
from perturbation_ui.backend.riser.ros_port import RclpyRosPort
from perturbation_ui.backend.riser.executor import RiserExecutor
from perturbation_ui.backend.experiment.executor import TickEvent

pytestmark = [pytest.mark.gazebo, pytest.mark.ros,
    pytest.mark.skipif(sys.platform != "linux" or importlib.util.find_spec("rclpy") is None or not os.getenv("RISER_WS"),
        reason="opt-in target run requires Linux, sourced rclpy and RISER_WS")]


def wait_step(service, step, timeout_s=360):
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        snapshot = service.snapshot()
        assert snapshot.step != SessionStep.ERROR, snapshot.errors
        if snapshot.step == step and not snapshot.busy:
            return snapshot
        if snapshot.errors:
            pytest.fail("; ".join(snapshot.errors))
        time.sleep(.05)
    pytest.fail(f"timed out waiting for {step}: {service.snapshot()}")


def test_full_lab_sequence(tmp_path):
    bag_root = tmp_path / "bags"
    bag_root.mkdir()
    settings = RiserSettings(workspace_setup=os.environ["RISER_WS"] + "/install/setup.bash",
        headless=True, bag_root=str(bag_root))
    parameters = tmp_path / "parameters.yaml"
    parameters.write_text("inverted_pendulum:\n  ros__parameters:\n    mass: 0.0\n", encoding="utf-8")
    service = RiserService(settings, RclpyRosPort(), SubprocessProcessPort(settings),
        parameters_path=parameters, session_dir=tmp_path / "session")
    try:
        assert service.launch(headless=True)
        wait_step(service, SessionStep.HOMED)
        assert service.tare_empty()
        wait_step(service, SessionStep.EMPTY_TARED)
        assert service.spawn_participant()
        wait_step(service, SessionStep.PARTICIPANT_SPAWNED)
        assert service.weigh()
        assert 60 < wait_step(service, SessionStep.WEIGHED).subject_mass_kg < 80
        assert service.engage()
        wait_step(service, SessionStep.ENGAGED)
        rate, count = 1000., 2001
        times = np.arange(count) / rate
        torque = 5 * np.sin(np.pi * times / times[-1])
        torque[0] = torque[-1] = 0
        plan = TrialPlan(index=1, sample_rate_hz=rate, rest_s=1., sample_count=count,
            time_s=times, samples={"ap_torque": torque}, steps=())
        info = VariableInfo("ap_torque", "N m", "ap.csv", ("A",), count)
        metadata = LibraryMetadata("gazebo-e2e", "1", rate, 2., count, ("A",), (info,))
        assert not service.set_ap_variable("ap_torque")
        assert not service.set_bag_root(str(bag_root))
        executor = RiserExecutor(time.monotonic, lambda: metadata, service)
        executor.arm(plan)
        deadline = time.monotonic() + 120
        saw_start = False
        while time.monotonic() < deadline:
            event = executor.tick()
            saw_start |= event == TickEvent.STARTED
            if event == TickEvent.COMPLETED:
                break
            time.sleep(.02)
        else:
            pytest.fail(f"trial timeout: {service.trial_status()}")
        assert saw_start
        executor.stop()
        snapshot = wait_step(service, SessionStep.ENGAGED)
        assert snapshot.last_bag_dir and (Path(snapshot.last_bag_dir) / "metadata.yaml").exists()
        assert service.abort_motion()
        snapshot = wait_step(service, SessionStep.HOLDING)
        assert dict(snapshot.controllers)["inverted_pendulum"] == "inactive"
        assert service.stop()
        wait_step(service, SessionStep.DISCONNECTED)
    finally:
        service.shutdown()
    assert service._launch_handle is None and service._plot_handle is None
