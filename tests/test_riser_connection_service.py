"""RobotConnectionService (connect lifecycle) proven with the in-memory fakes only."""

from __future__ import annotations

import dataclasses
import time

import pytest

from fakes_connection import (
    FakeBringupDriver,
    FakeBringupRecipe,
    FakeConnectableSession,
    FakeSshConnector,
    FakeTrustStore,
)
from perturbation_ui.backend.riser import settings as rs
from perturbation_ui.backend.riser.connection import (
    RobotConnectionService,
    fields_from_settings,
    settings_from_fields,
)
from perturbation_ui.backend.riser.connection_ports import HostKeyInfo, SshTarget
from perturbation_ui.backend.riser.connection_settings import (
    ConnectionSettings,
    ConnectionSettingsStore,
)
from perturbation_ui.backend.robot_connection import (
    BackendChoice,
    BringupState,
    ConnectionFields,
    ConnectionIssue,
    ConnectionStep,
    HostKeyPrompt,
    MotionState,
    PasswordPrompt,
)
from perturbation_ui.backend.robot_session import RobotSessionSnapshot, SessionStep

HOST_KEY = HostKeyInfo("riserms", "ssh-ed25519", "SHA256:abcdef", "ssh-ed25519 AAAAHOSTKEY")
SENTINEL = "S3ntinel-pw"


def wait_for(predicate, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.005)
    return False


class Rig:
    def __init__(self, tmp_path, *, known=True, key_installed=True, environ=None, password=SENTINEL, **kw):
        self.connector = FakeSshConnector(HOST_KEY, key_installed=key_installed, password=password)
        self.trust = FakeTrustStore({"riserms": HOST_KEY.public_line} if known else {})
        self.driver = FakeBringupDriver()
        self.recipe = FakeBringupRecipe()
        self.session = FakeConnectableSession(settings=rs.RiserSettings())
        self.store = ConnectionSettingsStore(tmp_path / "conn.json")
        self.transfer_calls: list = []
        self.saves: list = []
        real_save = self.store.save
        self.store.save = lambda s: (self.saves.append(s), real_save(s))[1]
        self.svc = RobotConnectionService(
            rs.RiserSettings(),
            self.session,
            connector=self.connector,
            trust=self.trust,
            driver_factory=lambda host: self.driver,
            recipe=self.recipe,
            store=self.store,
            environ=environ or {},
            resolve_target=self.resolve_target,
            transfer_factory=self.transfer_factory,
            **kw,
        )
        self.svc.select_backend(BackendChoice.REAL)

    @staticmethod
    def resolve_target(fields):
        return SshTarget(fields.host, fields.port, fields.user, "~/.ssh/k", "kh", fields.host)

    def transfer_factory(self, target, fields):
        self.transfer_calls.append(target)
        return ("transfer", target)

    def settle(self):
        assert wait_for(lambda: not self.svc.snapshot().busy and self.svc.snapshot().prompt is None
                        and self.svc.snapshot().step not in (ConnectionStep.CONNECTING,))
        return self.svc.snapshot()

    def connect(self):
        assert self.svc.connect()
        return self.settle()

    def close(self):
        self.svc.shutdown()


@pytest.fixture
def rig(tmp_path):
    r = Rig(tmp_path)
    yield r
    r.close()


# ---------------------------------------------------------------- Task 1
def test_fields_round_trip_defaults_and_non_default():
    cs = ConnectionSettings()
    assert settings_from_fields(fields_from_settings(cs), cs) == cs
    custom = dataclasses.replace(
        cs, backend="real", host="10.0.0.5", user="lab", port=2222, ros_domain_id=7,
        enabled_axes=("hip",), pendulum_mode="ml", force_plates=False,
        remote_csv_dir="/data/csv", remote_workspace="/ws/setup.bash",
        remote_ros_setup="/opt/x/setup.bash", identity_file="~/.ssh/other",
    )
    assert settings_from_fields(fields_from_settings(custom), custom) == custom


def test_initial_snapshot_gazebo_allowed(tmp_path):
    r = Rig.__new__(Rig)
    svc = RobotConnectionService(
        rs.RiserSettings(), FakeConnectableSession(), connector=None, trust=None,
        driver_factory=None, recipe=FakeBringupRecipe(), store=ConnectionSettingsStore(tmp_path / "c.json"),
        environ={}, resolve_target=None, transfer_factory=None,
    )
    try:
        snap = svc.snapshot()
        assert snap.step == ConnectionStep.DISCONNECTED
        assert snap.allowed == frozenset({"select_backend", "edit_settings"})
    finally:
        svc.shutdown()


def test_real_selected_allows_connect(rig):
    snap = rig.svc.snapshot()
    assert snap.fields.backend == BackendChoice.REAL
    assert snap.allowed == frozenset({"connect", "select_backend", "edit_settings"})
    assert rig.session.reconfigured == []  # REAL only stores the choice


def test_select_gazebo_and_mock_bench_reconfigure_session(rig):
    assert rig.svc.select_backend(BackendChoice.MOCK_BENCH)
    assert rig.session.reconfigured[-1][0].backend_kind == rs.BackendKind.MOCK_BENCH
    assert rig.svc.snapshot().fields.backend == BackendChoice.MOCK_BENCH
    assert "connect" not in rig.svc.snapshot().allowed
    assert rig.svc.select_backend(BackendChoice.GAZEBO)
    assert rig.session.reconfigured[-1][0].backend_kind == rs.BackendKind.GAZEBO


def test_select_backend_refused_when_session_refuses(rig):
    rig.session.state = dataclasses.replace(rig.session.state, step=SessionStep.CONNECTED)
    assert rig.svc.select_backend(BackendChoice.GAZEBO) is False
    assert rig.svc.snapshot().fields.backend == BackendChoice.REAL




def test_update_fields_applies_valid_and_rejects_invalid(rig):
    good = dataclasses.replace(rig.svc.snapshot().fields, host="10.1.2.3", ros_domain_id=12)
    assert rig.svc.update_fields(good) == ()
    assert rig.svc.snapshot().fields.host == "10.1.2.3"
    bad = dataclasses.replace(good, ros_domain_id=999, host="10.9.9.9")
    issues = rig.svc.update_fields(bad)
    assert issues and issues[0].startswith("ROS domain ID:")
    snap = rig.svc.snapshot().fields
    assert snap.host == "10.1.2.3" and snap.ros_domain_id == 12  # nothing applied, nothing repaired


def test_env_overridden_field_kept_and_reported(tmp_path):
    r = Rig(tmp_path, environ={"EXPMASTER_RISER_ROBOT_HOST": "10.5.5.5"})
    try:
        assert r.svc.snapshot().fields.host == "10.5.5.5"
        attempt = dataclasses.replace(r.svc.snapshot().fields, host="other", user="lab")
        issues = r.svc.update_fields(attempt)
        assert issues == ("Host: set by environment variable EXPMASTER_RISER_ROBOT_HOST",)
        assert r.svc.snapshot().fields.host == "10.5.5.5"
    finally:
        r.close()


def test_save_settings_keeps_stored_value_for_overridden_field(tmp_path):
    r = Rig(tmp_path, environ={"EXPMASTER_RISER_ROBOT_HOST": "10.5.5.5"})
    try:
        assert r.svc.update_fields(dataclasses.replace(r.svc.snapshot().fields, user="lab")) == ()
        r.svc.save_settings()
        stored, _ = ConnectionSettingsStore(tmp_path / "conn.json").load()
        assert stored.user == "lab"
        assert stored.host == "riserms"  # env value is never persisted
    finally:
        r.close()


def test_session_settings_mapping_for_real(rig):
    fields = dataclasses.replace(
        rig.svc.snapshot().fields, ros_domain_id=21, enabled_axes=("hip", "torso"),
        pendulum_mode="ml", host="10.4.4.4", remote_csv_dir="/data/x",
    )
    s = rig.svc._session_settings(fields)
    assert s.backend_kind == rs.BackendKind.REAL
    assert s.ros_domain_id == 21
    assert s.ros_discovery_range == "SUBNET"
    assert s.enabled_axes == ("hip", "torso")
    assert s.pendulum_mode == "ml"
    assert s.robot_host == "10.4.4.4"
    assert s.remote_csv_dir == "/data/x"




def test_allowed_busy_and_transient_steps_are_empty(rig):
    for step in (ConnectionStep.CONNECTING, ConnectionStep.AWAITING_TRUST, ConnectionStep.KEY_SETUP):
        rig.svc._set(step=step, busy=True)
        assert rig.svc.snapshot().allowed == frozenset()
    rig.svc._set(step=ConnectionStep.CONNECTED, busy=True)
    assert rig.svc.snapshot().allowed == frozenset()


def test_allowed_lost(rig):
    rig.svc._set(step=ConnectionStep.LOST)
    assert rig.svc.snapshot().allowed == frozenset({"connect", "edit_settings"})




def test_load_notices_reach_errors_once(tmp_path):
    (tmp_path / "conn.json").write_text("not json", encoding="utf-8")
    r = Rig(tmp_path)
    try:
        errors = r.svc.snapshot().errors
        assert len(errors) == 1 and "not valid JSON" in errors[0]
    finally:
        r.close()


def test_clear_errors(tmp_path):
    (tmp_path / "conn.json").write_text("not json", encoding="utf-8")
    r = Rig(tmp_path)
    try:
        r.svc.clear_errors()
        assert r.svc.snapshot().errors == ()
    finally:
        r.close()
