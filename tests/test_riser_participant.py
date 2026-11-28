from dataclasses import replace
import pytest
from fakes_riser import FakeRosPort, FakeProcessPort
from perturbation_ui.backend.riser.participant import settled_pitch, spawn_participant, wait_contact_settled, weigh, standing_tare, first_engage
from perturbation_ui.backend.riser.ports import RiserError, JointSample, CallResult
from perturbation_ui.backend.riser.settings import RiserSettings, PENDULUM, CALIBRATION

S = replace(RiserSettings(), homing_s=4)


def ros():
    r = FakeRosPort(launched=True)
    r.joints = {n: JointSample(.001, 0, 0) for n in ("foot_plate_pitch", "backboard_pitch")}
    return r


def test_missing_sample():
    r = FakeRosPort()
    with pytest.raises(RiserError, match="no /riser/physical_joint_states sample"):
        settled_pitch(r, clock=r.sim, sleep=r.sim.sleep)


def test_flat_gate():
    r = ros()
    assert settled_pitch(r) == .001
    r.joints["foot_plate_pitch"] = JointSample(.02, 0, 0)
    with pytest.raises(RiserError, match=r"foot plate not flat \(0.0200 rad\)"):
        settled_pitch(r)


def test_stale_feedback():
    r = ros()
    r.sim.advance(6)
    with pytest.raises(RiserError, match="no /riser/physical_joint_states sample"):
        settled_pitch(r, clock=r.sim, sleep=r.sim.sleep)


def test_spawn_at_pitch():
    r, p = ros(), FakeProcessPort()
    spawn_participant(r, p, {}, "<sdf/>", settings=S)
    assert p.ran[0][-3:] == ("0.001000", "-string", "<sdf/>")


@pytest.mark.parametrize("message, expected", [("already exists", "relaunch RISER to spawn again"), ("failed", "exit code 1")])
def test_spawn_refusal(message, expected):
    p = FakeProcessPort()
    p.run_results["ros2 run ros_gz_sim create"] = (1, message)
    with pytest.raises(RiserError, match=expected):
        spawn_participant(ros(), p, {}, "<sdf/>", settings=S)


def test_contact_hold():
    r = ros()
    def sleep(dt):
        r.sim.sleep(dt)
        r.joints = {n: JointSample(0, 0, r.sim()) for n in r.joints}
    wait_contact_settled(r, settings=S, clock=r.sim, sleep=sleep)
    assert r.sim() >= 2


def test_weigh():
    r = ros()
    r.params["ankle_wrench"] = {"subject_mass_kg": 71.3}
    assert weigh(r, settings=S) == 71.3
    assert r.calls[-2][0:2] == ("call_trigger", "/ankle_wrench/measure_mass")


@pytest.mark.parametrize("mass", [None, 0, -1, float("nan")])
def test_bad_mass(mass):
    r = ros()
    r.params["ankle_wrench"] = {"subject_mass_kg": mass}
    with pytest.raises(RiserError, match="measured subject mass is invalid"):
        weigh(r, settings=S)


def test_weigh_and_tare_refusals():
    r = ros()
    r.responses["/ankle_wrench/measure_mass"] = CallResult(False, "needs empty tare")
    with pytest.raises(RiserError, match="weighing refused: needs empty tare"):
        weigh(r, settings=S)
    standing_tare(r, settings=S)
    assert r.calls[-1][1:3] == ("/ankle_wrench/tare", False)
    r.responses["/ankle_wrench/tare"] = CallResult(False, "bad feedback")
    with pytest.raises(RiserError, match="standing tare refused: bad feedback"):
        standing_tare(r, settings=S)


def test_first_engage_spawns_then_single_switch():
    r, p = ros(), FakeProcessPort()
    original = p.run
    def run(argv, env, timeout):
        result = original(argv, env, timeout)
        r.controllers[PENDULUM] = "inactive"
        return result
    p.run = run
    first_engage(r, p, {}, "/merged.yaml", settings=S)
    assert len(p.ran) == 1 and "--inactive" in p.ran[0]
    switches = [c for c in r.calls if c[0] == "switch_controllers"]
    assert [c[1:3] for c in switches] == [((PENDULUM,), (CALIBRATION,))]


def test_loaded_no_spawn_and_switch_refusal():
    r, p = ros(), FakeProcessPort()
    r.controllers[PENDULUM] = "inactive"
    r.responses["switch_controllers"] = CallResult(False, "cannot claim")
    with pytest.raises(RiserError, match="pendulum engage refused: cannot claim"):
        first_engage(r, p, {}, "/merged.yaml", settings=S)
    assert not p.ran


def test_calibration_required_and_spawner_failure():
    r, p = ros(), FakeProcessPort()
    r.controllers[CALIBRATION] = "inactive"
    with pytest.raises(RiserError, match="calibration_controller must be active"):
        first_engage(r, p, {}, "/merged.yaml", settings=S)
    r.controllers[CALIBRATION] = "active"
    p.run_results["ros2 run controller_manager spawner"] = (1, "bad parameters")
    with pytest.raises(RiserError, match="bad parameters"):
        first_engage(r, p, {}, "/merged.yaml", settings=S)
