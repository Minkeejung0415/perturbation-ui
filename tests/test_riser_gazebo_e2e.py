"""Opt-in isolated Gazebo test against the Phase 07 development workspace."""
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
from perturbation_ui.backend.experiment.executor import ExecutorAbort, TickEvent

pytestmark = [pytest.mark.gazebo, pytest.mark.ros,
    pytest.mark.skipif(sys.platform != "linux" or importlib.util.find_spec("rclpy") is None or not os.getenv("RISER_WS"),
        reason="opt-in target run requires Linux, sourced rclpy and RISER_WS")]


def wait_step(service, step, timeout_s=360, *, expected_errors=()):
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        snapshot = service.snapshot()
        assert snapshot.step != SessionStep.ERROR, snapshot.errors
        if snapshot.step == step and not snapshot.busy:
            return snapshot
        unexpected = tuple(error for error in snapshot.errors if error not in expected_errors)
        if unexpected:
            pytest.fail("; ".join(unexpected))
        time.sleep(.05)
    pytest.fail(f"timed out waiting for {step}: {service.snapshot()}")


@pytest.mark.parametrize("scenario", ["complete", "abort", "backend_exit"])
def test_full_dev_trial(tmp_path, scenario):
    bag_root = tmp_path / "bags"
    bag_root.mkdir()
    settings = RiserSettings(workspace_setup=os.environ["RISER_WS"] + "/install/setup.bash",
        headless=True, bag_root=str(bag_root), return_settle_s=75)
    parameters = tmp_path / "parameters.yaml"
    parameters.write_text("inverted_pendulum:\n  ros__parameters:\n    mass: 75.0\n", encoding="utf-8")
    service = RiserService(settings, RclpyRosPort(), SubprocessProcessPort(settings),
        parameters_path=parameters, session_dir=tmp_path / "session", dev=True)
    try:
        assert service.launch(headless=True)
        wait_step(service, SessionStep.CONNECTED)
        assert service.calibrate()
        wait_step(service, SessionStep.HOMED, timeout_s=settings.calibration_s + 30)
        assert service.tare_empty()
        wait_step(service, SessionStep.EMPTY_TARED)
        assert service.spawn_participant()
        wait_step(service, SessionStep.PARTICIPANT_SPAWNED)
        assert service.weigh()
        assert 60 < wait_step(service, SessionStep.WEIGHED).subject_mass_kg < 80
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
        deadline = time.monotonic() + 160
        saw_return = False
        while time.monotonic() < deadline:
            event = executor.tick()
            status = service.trial_status()
            saw_return |= status.phase == "returning"
            if event == TickEvent.COMPLETED:
                assert scenario == "complete" and saw_return
                executor.stop()
                break
            if event == TickEvent.STARTED and scenario != "complete":
                assert service.snapshot().pendulum_state.value == "PENDULUM_ACTIVE"
                if scenario == "backend_exit":
                    code, output = service.proc.run(
                        ["ros2", "control", "switch_controllers", "--deactivate", "inverted_pendulum"],
                        service.proc.ros_env(), 15,
                    )
                    assert code == 0, output
                    exit_deadline = time.monotonic() + 10
                    with pytest.raises(ExecutorAbort, match="became inactive"):
                        while time.monotonic() < exit_deadline:
                            executor.tick()
                            time.sleep(.05)
                else:
                    assert service.abort_motion()
                    with pytest.raises(ExecutorAbort, match="aborted from the RISER tab"):
                        executor.tick()
                executor.stop()
                break
            time.sleep(.02)
        else:
            pytest.fail(f"trial timeout: {service.trial_status()}")
        expected_errors = {
            "complete": (),
            "abort": ("RISER motion aborted from the RISER tab",),
            "backend_exit": ("inverted_pendulum became inactive (controller_manager)",),
        }[scenario]
        snapshot = wait_step(service, SessionStep.HOMED if scenario == "backend_exit" else SessionStep.ENGAGED,
                             expected_errors=expected_errors)
        assert set(snapshot.errors) <= set(expected_errors)
        assert snapshot.last_bag_dir and (Path(snapshot.last_bag_dir) / "metadata.yaml").exists()
        assert snapshot.pendulum_state.value == ("INACTIVE" if scenario == "backend_exit" else "VERTICAL")
        assert service.stop()
        wait_step(service, SessionStep.DISCONNECTED, expected_errors=expected_errors)
    finally:
        service.shutdown()
    assert service._launch_handle is None and service._plot_handle is None

def test_mock_bench_hardware_and_refusals(tmp_path):
    from perturbation_ui.backend.riser.ports import RiserError
    from perturbation_ui.backend.riser.settings import BackendKind

    settings = RiserSettings(
        workspace_setup=os.environ["RISER_WS"] + "/install/setup.bash",
        backend_kind=BackendKind.MOCK_BENCH, enabled_axes=("bottom",),
    )
    service = RiserService(settings, RclpyRosPort(), SubprocessProcessPort(settings),
                           parameters_path=tmp_path / "parameters.yaml", session_dir=tmp_path / "session")
    try:
        assert service.launch()
        wait_step(service, SessionStep.CONNECTED, timeout_s=60)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            snapshot = service.snapshot()
            if snapshot.drives and snapshot.commissioning_inhibited is True:
                break
            time.sleep(.1)
        assert [r.name for r in snapshot.drives] == ["bottom_motor"]
        assert snapshot.commissioning_inhibited is True
        with pytest.raises(RiserError, match="no pendulum"):
            service.begin_trial(None, None)
    finally:
        service.shutdown()
