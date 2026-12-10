from dataclasses import replace

import pytest
from fakes_riser import FakeProcessPort, FakeRosPort
from perturbation_ui.backend.riser.service import RiserService
from perturbation_ui.backend.riser.settings import BackendKind, RiserSettings
from perturbation_ui.backend.robot_session import SessionStep as Step


class ReconfigurableProcessPort(FakeProcessPort):
    def __init__(self):
        super().__init__()
        self.reconfigured = []

    def reconfigure(self, settings):
        self.reconfigured.append(settings)


def make(tmp_path, *, proc=None, dev=False, settings=None):
    r = FakeRosPort()
    proc = proc or ReconfigurableProcessPort()
    path = tmp_path / "parameters.yaml"
    path.write_text("x: 1\n")
    service = RiserService(settings or RiserSettings(), r, proc, parameters_path=path,
                           session_dir=tmp_path / "session", clock=r.sim, sleep=r.sim.sleep,
                           stamp=lambda: "stamp", dev=dev)
    return service, proc


@pytest.fixture
def svc(tmp_path):
    service, proc = make(tmp_path)
    yield service, proc
    service.shutdown()


def test_reconfigure_applies_new_settings(svc):
    service, proc = svc
    old_observer = service._observer
    new = replace(service.settings, backend_kind=BackendKind.REAL, ros_domain_id=63)
    transfer = object()
    assert service.reconfigure(new, transfer) is True
    assert service.settings is new
    assert service._file_transfer is transfer
    assert "launch" not in service.snapshot().allowed
    assert service._observer is not old_observer


def test_reconfigure_calls_port_reconfigure(svc):
    service, proc = svc
    new = replace(service.settings, backend_kind=BackendKind.REAL)
    service.reconfigure(new, None)
    assert proc.reconfigured == [new]


def test_reconfigure_tolerates_port_without_method(tmp_path):
    service, _ = make(tmp_path, proc=FakeProcessPort())
    assert service.reconfigure(replace(service.settings, backend_kind=BackendKind.REAL), None) is True
    service.shutdown()


def test_refused_when_not_disconnected(svc):
    service, proc = svc
    service._set(step=Step.ENGAGED)
    assert service.reconfigure(replace(service.settings, backend_kind=BackendKind.REAL), None) is False
    assert service.settings.backend_kind == BackendKind.GAZEBO
    assert proc.reconfigured == []


def test_refused_when_busy(svc):
    service, _ = svc
    service._set(busy=True)
    assert service.reconfigure(replace(service.settings, backend_kind=BackendKind.REAL), None) is False


def test_refused_when_closed(tmp_path):
    service, _ = make(tmp_path)
    service.shutdown()
    assert service.reconfigure(replace(service.settings, backend_kind=BackendKind.REAL), None) is False


def test_shutdown_leaves_idle_remote_attachment_without_motion_commands(tmp_path, monkeypatch):
    from perturbation_ui.backend.riser import service as riser_service

    session, _ = make(tmp_path, dev=True, settings=RiserSettings(backend_kind=BackendKind.REAL))
    session.ros.connect({})
    session._set(step=Step.CONNECTED, attached=True)
    calls = []
    monkeypatch.setattr(riser_service.abort, "abort_to_vertical",
                        lambda *args, **kwargs: calls.append("abort") or ())
    session.shutdown()
    assert calls == []
    assert not session.ros.is_connected()


def test_refused_with_trial_context(svc):
    service, _ = svc
    service._trial = {"x": 1}
    assert service.reconfigure(replace(service.settings, backend_kind=BackendKind.REAL), None) is False
    service._trial = None


def test_run_lock_blocks_reconfigure(svc):
    service, _ = svc
    assert service.run_locked is False
    service.set_run_locked(True)
    assert service.run_locked is True
    assert service.reconfigure(replace(service.settings, backend_kind=BackendKind.REAL), None) is False
    service.set_run_locked(False)
    assert service.run_locked is False
    assert service.reconfigure(replace(service.settings, backend_kind=BackendKind.REAL), None) is True


def test_researcher_choices_survive(svc):
    service, _ = svc
    service._set(ap_variable="force_y", bag_root="/tmp/bags")
    service.reconfigure(replace(service.settings, backend_kind=BackendKind.REAL), None)
    snap = service.snapshot()
    assert snap.ap_variable == "force_y" and snap.bag_root == "/tmp/bags"


def test_kind_round_trip_keeps_dev_consistent(svc):
    service, _ = svc
    base = service.settings
    assert service._dev is False
    service.reconfigure(replace(base, backend_kind=BackendKind.MOCK_BENCH), None)
    assert service._dev is True
    service.reconfigure(base, None)
    assert service._dev is False


def test_forced_dev_survives_round_trip(tmp_path):
    service, _ = make(tmp_path, dev=True)
    service.reconfigure(replace(service.settings, backend_kind=BackendKind.REAL), None)
    service.reconfigure(replace(service.settings, backend_kind=BackendKind.GAZEBO), None)
    assert service._dev is True
    service.shutdown()
