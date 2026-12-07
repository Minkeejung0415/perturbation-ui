from dataclasses import replace
from pathlib import Path
import pytest
import yaml
from fakes_riser import FakeRosPort, FakeProcessPort
from perturbation_ui.backend.riser.service import RiserService, ALLOWED_ACTIONS
from perturbation_ui.backend.riser.settings import RiserSettings, LAUNCH_READY_CONTROLLERS, PENDULUM, CALIBRATION
from perturbation_ui.backend.riser.ports import CallResult
from perturbation_ui.backend.robot_session import SessionStep as Step
from perturbation_ui.backend.riser.paths import windows_to_wsl


class InlineWorker:
    def __init__(self):
        self.calls = []
        self.aborted = False
    def submit(self, name, fn, *, after_abort=False):
        self.calls.append(("normal", name))
        if self.aborted and not after_abort:
            return False
        self.aborted = False
        fn()
        return True
    def submit_abort(self, name, fn):
        self.calls.append(("abort", name))
        self.aborted = True
        fn()
        return True
    def abort_requested(self):
        return self.aborted
    def clear_abort(self):
        self.aborted = False
    def busy_name(self):
        return None
    def shutdown(self, timeout_s=5):
        pass


@pytest.fixture
def setup_service(tmp_path, monkeypatch):
    from perturbation_ui.backend.riser import bringup, participant
    r, p, worker = FakeRosPort(), FakeProcessPort(), InlineWorker()
    path = tmp_path / "parameters.yaml"
    path.write_text("ankle_wrench:\n  ros__parameters:\n    perturbation:\n      multisine_peak_nm: 3.0\n")
    original_start, original_run = p.start, p.run
    def start(name, argv, env):
        handle = original_start(name, argv, env)
        if name == "riser_launch":
            r.controllers = {c: "active" for c in LAUNCH_READY_CONTROLLERS}
        if name == "rosbag_trial":
            handle.ready_patterns.add("Listening for topics")
        return handle
    def run(argv, env, timeout_s):
        p.ran.append(tuple(argv))
        if argv[:4] == ["ros2", "pkg", "prefix", "--share"]:
            if argv[-1] == "plotjuggler" and not p.executables.get("plotjuggler"):
                return 1, "not installed"
            return 0, "/share/" + argv[-1]
        if "spawner" in argv:
            r.controllers[PENDULUM] = "inactive"
        return 0, ""
    p.start, p.run = start, run
    fixtures = Path(__file__).parent / "fixtures/riser"
    def read(path):
        name = Path(path).name
        if (fixtures / name).exists():
            return (fixtures / name).read_text()
        return Path(path).read_text()
    monkeypatch.setattr(bringup, "wait_homed", lambda *a, **kw: None)
    monkeypatch.setattr(participant, "wait_contact_settled", lambda *a, **kw: None)
    monkeypatch.setattr(participant, "settled_pitch", lambda *a, **kw: .001)
    r.params["ankle_wrench"] = {"subject_mass_kg": 71.3}
    service = RiserService(RiserSettings(), r, p, parameters_path=path, session_dir=tmp_path / "session",
        worker=worker, clock=r.sim, sleep=r.sim.sleep, read_text=read, stamp=lambda: "stamp")
    yield service, r, p, worker, path
    service.shutdown()


def weighed(setup):
    s = setup[0]
    assert s.launch() and s.tare_empty() and s.spawn_participant() and s.weigh()
    return s


def test_allowed_table():
    assert ALLOWED_ACTIONS[Step.DISCONNECTED] == frozenset({"launch", "attach"})
    assert ALLOWED_ACTIONS[Step.TRIAL_ACTIVE] == frozenset({"abort_motion", "open_live_plot"})
    assert "return_home" not in ALLOWED_ACTIONS[Step.ENGAGED]


def test_disallowed_queues_nothing(setup_service):
    s, _, _, w, _ = setup_service
    assert not s.weigh() and not w.calls


def test_launch_merged_config(setup_service):
    s, r, p, _, _ = setup_service
    assert s.launch() and s.snapshot().step == Step.HOMED
    path = Path(s.session_dir) / "controllers.merged.yaml"
    merged = yaml.load(path.read_text(), Loader=yaml.SafeLoader)
    assert merged["controller_manager"]["ros__parameters"]["update_rate"] == 1000
    assert merged["ankle_wrench"]["ros__parameters"]["perturbation"]["multisine_peak_nm"] == 3
    assert f"controllers_file:={windows_to_wsl(path.resolve().as_posix())}" in p.started[0].argv


def test_missing_parameters_stock_only(setup_service):
    s, _, _, _, path = setup_service
    path.unlink()
    s.launch()
    assert s.snapshot().step == Step.HOMED


def test_invalid_parameters_error(setup_service):
    s, _, _, _, path = setup_service
    path.write_text("invalid: [")
    s.launch()
    assert s.snapshot().step == Step.ERROR
    assert str(path) in s.snapshot().errors[-1]


def test_launch_failure_stops_owned_handle(setup_service, monkeypatch):
    from perturbation_ui.backend.riser import bringup
    from perturbation_ui.backend.riser.ports import RiserError
    s, _, p, _, _ = setup_service
    def fail(*a, **kw):
        raise RiserError("launch timeout")
    monkeypatch.setattr(bringup, "wait_launch_ready", fail)
    s.launch()
    assert s.snapshot().step == Step.ERROR and p.stopped == p.started


def test_full_sequence(setup_service):
    s = weighed(setup_service)
    assert s.snapshot().step == Step.WEIGHED
    assert s.snapshot().subject_mass_kg == 71.3 and s.snapshot().mass_source == "measured"
    assert s.engage() and s.snapshot().step == Step.ENGAGED
    assert s.hardware_status() == ("RISER Gazebo: ENGAGED", True)


def test_weigh_refusal_keeps_step(setup_service):
    s, r, _, _, _ = setup_service
    s.launch(); s.tare_empty(); s.spawn_participant()
    r.responses["/ankle_wrench/measure_mass"] = CallResult(False, "needs empty tare")
    s.weigh()
    assert s.snapshot().step == Step.PARTICIPANT_SPAWNED
    assert "weighing refused: needs empty tare" in s.snapshot().errors


def test_attach_never_stops_launch(setup_service):
    s, r, p, _, _ = setup_service
    r.controllers = {c: "active" for c in LAUNCH_READY_CONTROLLERS}
    r.controllers[PENDULUM] = "active"
    s.attach()
    assert s.snapshot().attached and s.snapshot().step == Step.ENGAGED
    s.stop()
    assert not p.started and not p.stopped


def test_abort_restore_and_carried_reengage(setup_service):
    s = weighed(setup_service)
    s.engage(); s.abort_motion()
    assert s.snapshot().step == Step.HOLDING
    assert setup_service[3].calls[-1][0] == "abort"
    assert setup_service[1].params[PENDULUM]["mass"] == 0
    s.engage()
    assert s.snapshot().step == Step.ENGAGED and s.snapshot().mass_source == "carried"
    assert setup_service[1].params[PENDULUM]["mass"] == 71.3


def test_override_reengage(setup_service):
    s = weighed(setup_service)
    s.engage(); s.abort_motion()
    setup_service[4].write_text("inverted_pendulum:\n  ros__parameters:\n    mass: 80.0\n")
    s.engage()
    assert s.snapshot().mass_source == "override"
    assert setup_service[1].params[PENDULUM]["mass"] == 80


def test_return_home(setup_service):
    s = weighed(setup_service)
    s.engage(); s.abort_motion(); s.return_home()
    assert s.snapshot().step == Step.WEIGHED


def test_missing_plot_message(setup_service):
    s = weighed(setup_service)
    s.open_live_plot()
    assert any("sudo apt install" in e for e in s.snapshot().errors)


def test_plot_owned_once(setup_service):
    s = weighed(setup_service)
    setup_service[2].executables["plotjuggler"] = "/bin/plotjuggler"
    s.open_live_plot(); s.open_live_plot()
    assert len([h for h in setup_service[2].started if h.name == "plotjuggler"]) == 1
    assert "Start Streaming?" in s.snapshot().plot_status


def test_settings_and_hardware_status(setup_service):
    s = setup_service[0]
    assert s.hardware_status() == ("RISER Gazebo: DISCONNECTED", False)
    assert not s.set_bag_root(r"C:\Users\owner\bags")
    assert s.snapshot().bag_root == "/mnt/c/Users/owner/bags"
    assert s.set_bag_root("rel")


def test_errors_capped_and_cleared(setup_service):
    s = setup_service[0]
    for n in range(55):
        s.set_bag_root(f"relative{n}")
    assert len(s.snapshot().errors) == 50
    s.clear_errors()
    assert s.snapshot().errors == ()

def test_gazebo_dev_settle_accepts_observed_roundoff_only(setup_service):
    from perturbation_ui.backend.riser.pendulum import PendulumObserver

    service = setup_service[0]
    settings = service.settings
    gazebo = type(service)(settings, service.ros, service.proc, parameters_path=service.parameters_path,
                           session_dir=service.session_dir, dev=True)
    try:
        for observer in (gazebo._observer, PendulumObserver()):
            observer.on_lifecycle("active", 0)
            observer.on_request_result("return_to_vertical", True, 0)
            for i in range(1, 6):
                observer.on_angle(-0.0020000635, 0., i / 10)
        assert gazebo._observer.settled(.5)
        gazebo._observer.on_angle(-0.00202, 0., .6)
        assert not gazebo._observer.settled(.6)
        assert not observer.settled(.5)
    finally:
        gazebo.shutdown()

def test_owned_simulation_shutdown_stops_launch_without_second_settle_wait(setup_service):
    from fakes_riser import FakeHandle

    legacy, ros, proc, worker, path = setup_service
    session = RiserService(legacy.settings, ros, proc, parameters_path=path,
                           session_dir=legacy.session_dir, worker=worker, dev=True)
    handle = FakeHandle("riser_launch", [])
    session._launch_handle = handle
    ros.calls.clear()

    session.shutdown()

    assert handle in proc.stopped
    assert session.snapshot().step is Step.DISCONNECTED
    assert not any(call[0] in {"call_trigger", "call_set_bool"} for call in ros.calls)

def test_owned_simulation_close_cancels_pending_abort_settle(setup_service, monkeypatch):
    from threading import Event
    from fakes_riser import FakeHandle
    from perturbation_ui.backend.riser import abort

    legacy, ros, proc, _, path = setup_service
    session = RiserService(legacy.settings, ros, proc, parameters_path=path,
                           session_dir=legacy.session_dir, dev=True)
    session._launch_handle = FakeHandle("riser_launch", [])
    session._set(step=Step.ENGAGED)
    entered = Event()
    resumed = Event()

    def abort_call(*args, cancel_settle, **kwargs):
        from time import monotonic, sleep

        entered.set()
        deadline = monotonic() + 2
        while monotonic() < deadline:
            if cancel_settle():
                resumed.set()
                return ()
            sleep(.005)
        raise AssertionError("shutdown did not cancel the owned simulation settle wait")

    monkeypatch.setattr(abort, "abort_to_vertical", abort_call)
    try:
        assert session.abort_motion()
        assert entered.wait(1)
    finally:
        session.shutdown()
    assert resumed.is_set()
    assert session.snapshot().step is Step.DISCONNECTED
    assert not session.snapshot().errors
