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


def test_edit_fields_with_ssh_key_environment_override(tmp_path):
    rig = Rig(tmp_path, environ={"EXPMASTER_RISER_SSH_KEY": "/home/user/.ssh/phase-key"})
    try:
        updated = dataclasses.replace(rig.svc.snapshot().fields, host="127.0.0.1")
        assert rig.svc.update_fields(updated) == ()
        rig.svc.save_settings()
        assert rig.store.load()[0].host == "127.0.0.1"
    finally:
        rig.svc.shutdown()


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


def test_real_selection_refused_while_simulation_is_connected(rig):
    assert rig.svc.select_backend(BackendChoice.GAZEBO)
    rig.session.state = dataclasses.replace(rig.session.state, step=SessionStep.CONNECTED)
    assert not rig.svc.select_backend(BackendChoice.REAL)
    assert rig.svc.snapshot().fields.backend == BackendChoice.GAZEBO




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


# ---------------------------------------------------------------- Task 2
def test_select_backend_refused_while_connected(rig):
    rig.connect()
    assert rig.svc.snapshot().step == ConnectionStep.CONNECTED
    assert rig.svc.select_backend(BackendChoice.GAZEBO) is False


def test_allowed_connected_stopped_and_running(rig):
    rig.connect()
    assert rig.svc.snapshot().allowed == frozenset({"disconnect", "start_robot", "edit_settings"})
    rig.svc._set(bringup=BringupState.RUNNING_ATTACHED, motion=MotionState.INHIBITED)
    assert rig.svc.snapshot().allowed == frozenset({"disconnect", "stop_robot", "enable_motion"})
    rig.svc._set(motion=MotionState.ENABLED)
    assert rig.svc.snapshot().allowed == frozenset({"disconnect", "stop_robot", "inhibit_motion"})
    rig.svc._set(bringup=BringupState.FOREIGN)
    assert rig.svc.snapshot().allowed == frozenset({"disconnect"})


def test_run_locked_removes_mutating_actions(rig):
    rig.connect()
    rig.svc.set_run_locked(True)
    assert rig.session.run_locked is True
    assert rig.svc.snapshot().run_locked is True
    assert rig.svc.snapshot().allowed == frozenset({"disconnect"})
    rig.svc._set(bringup=BringupState.RUNNING_ATTACHED)
    assert rig.svc.snapshot().allowed == frozenset({"disconnect"})
    rig.svc.set_run_locked(False)
    assert rig.session.run_locked is False


def test_known_host_with_key_connects_without_prompt(rig):
    snap = rig.connect()
    assert snap.step == ConnectionStep.CONNECTED
    assert snap.prompt is None and snap.key_installed is True
    assert snap.host_label == "riserms"
    assert rig.trust.pinned == []
    assert len(rig.saves) == 1
    assert rig.connector.host.dirs == [snap.fields.remote_csv_dir]
    assert [t.hostname for t in rig.transfer_calls] == ["riserms"]
    settings = rig.session.reconfigured[-1][0]
    assert settings.backend_kind == rs.BackendKind.REAL and settings.robot_host == "riserms"
    assert settings.ros_domain_id == snap.fields.ros_domain_id
    assert snap.bringup == BringupState.STOPPED
    assert "start_robot" in snap.allowed


def test_connect_not_allowed_for_non_real(rig):
    rig.svc.select_backend(BackendChoice.GAZEBO)
    assert rig.svc.connect() is False


def test_unknown_host_prompts_and_pins_only_after_accept(tmp_path):
    r = Rig(tmp_path, known=False)
    try:
        assert r.svc.connect()
        assert wait_for(lambda: r.svc.snapshot().prompt is not None)
        snap = r.svc.snapshot()
        assert snap.step == ConnectionStep.AWAITING_TRUST
        assert snap.prompt == HostKeyPrompt("riserms", "SHA256:abcdef", "ssh-ed25519")
        assert not any(c[0] == "connect" for c in r.connector.calls)
        assert r.trust.pinned == []
        r.svc.answer_host_key(True)
        final = r.settle()
        assert final.step == ConnectionStep.CONNECTED
        assert len(r.trust.pinned) == 1
        assert [c for c in r.trust.calls if c[0] == "pin"] == [("pin", "riserms")]
    finally:
        r.close()


def test_host_key_refusal_pins_nothing(tmp_path):
    r = Rig(tmp_path, known=False)
    try:
        assert r.svc.connect()
        assert wait_for(lambda: r.svc.snapshot().prompt is not None)
        r.svc.answer_host_key(False)
        final = r.settle()
        assert final.step == ConnectionStep.FAILED
        assert final.issue == ConnectionIssue.HOST_KEY_REFUSED
        assert r.trust.pinned == [] and r.trust.known == {}
        assert not any(c[0] == "connect" for c in r.connector.calls)
    finally:
        r.close()


def test_host_key_prompt_timeout_refuses(tmp_path):
    r = Rig(tmp_path, known=False, prompt_timeout_s=0.2)
    try:
        assert r.svc.connect()
        assert wait_for(lambda: r.svc.snapshot().step == ConnectionStep.FAILED)
        assert r.svc.snapshot().issue == ConnectionIssue.HOST_KEY_REFUSED
        assert r.trust.pinned == []
    finally:
        r.close()


def test_host_key_mismatch_refused_without_prompt(tmp_path):
    r = Rig(tmp_path, known=False)
    r.trust.known["riserms"] = "ssh-ed25519 AAAAOTHER"
    try:
        snap = r.connect()
        assert snap.step == ConnectionStep.FAILED
        assert snap.issue == ConnectionIssue.HOST_KEY_MISMATCH
        assert snap.prompt is None
        assert r.trust.pinned == []
        assert not any(c[0] == "connect" for c in r.connector.calls)
    finally:
        r.close()


def test_unreachable_host(rig):
    rig.connector.unreachable = True
    snap = rig.connect()
    assert snap.step == ConnectionStep.FAILED
    assert snap.issue == ConnectionIssue.UNREACHABLE
    assert snap.issue_detail == "riserms"
    assert "connect" in snap.allowed  # can retry


def _await_password_prompt(r):
    assert wait_for(lambda: isinstance(r.svc.snapshot().prompt, PasswordPrompt))
    return r.svc.snapshot()


def test_key_install_with_one_time_password(tmp_path):
    r = Rig(tmp_path, key_installed=False)
    try:
        assert r.svc.connect()
        snap = _await_password_prompt(r)
        assert snap.step == ConnectionStep.KEY_SETUP
        assert snap.prompt == PasswordPrompt("smplab", "riserms")
        r.svc.provide_password("wrong")
        assert wait_for(lambda: getattr(r.svc.snapshot().prompt, "retry", False))
        snap = r.svc.snapshot()
        assert snap.prompt == PasswordPrompt("smplab", "riserms", retry=True)
        assert snap.issue == ConnectionIssue.PASSWORD_REJECTED
        r.svc.provide_password(SENTINEL)
        final = r.settle()
        assert final.step == ConnectionStep.CONNECTED and final.key_installed is True
        assert final.issue is None
        assert [c[0] for c in r.connector.calls].count("install_key") == 2
        assert r.connector.key_installed is True
    finally:
        r.close()


def test_password_cancel_fails_without_installing(tmp_path):
    r = Rig(tmp_path, key_installed=False)
    try:
        assert r.svc.connect()
        _await_password_prompt(r)
        r.svc.provide_password(None)
        final = r.settle()
        assert final.step == ConnectionStep.FAILED
        assert final.issue == ConnectionIssue.KEY_INSTALL_FAILED
        assert r.connector.key_installed is False
        assert not any(c[0] == "install_key" for c in r.connector.calls)
    finally:
        r.close()


def test_install_ok_but_reconnect_rejected(tmp_path):
    r = Rig(tmp_path, key_installed=False)
    original = r.connector.install_key

    def install_without_effect(target, password, timeout_s):
        original(target, password, timeout_s)
        r.connector.key_installed = False  # server still refuses the key

    r.connector.install_key = install_without_effect
    try:
        assert r.svc.connect()
        _await_password_prompt(r)
        r.svc.provide_password(SENTINEL)
        final = r.settle()
        assert final.step == ConnectionStep.FAILED
        assert final.issue == ConnectionIssue.KEY_AUTH_FAILED
        assert "setup_key" in final.allowed
        # setup_key re-runs the password flow; this time the server accepts
        r.connector.install_key = original
        assert r.svc.setup_key()
        _await_password_prompt(r)
        r.svc.provide_password(SENTINEL)
        assert r.settle().step == ConnectionStep.CONNECTED
    finally:
        r.close()


def _deep_repr(obj, seen=None, depth=0):
    seen = seen if seen is not None else set()
    if id(obj) in seen or depth > 6:
        return ""
    seen.add(id(obj))
    out = [repr(obj)]
    if isinstance(obj, dict):
        for k, v in obj.items():
            out += [_deep_repr(k, seen, depth + 1), _deep_repr(v, seen, depth + 1)]
    elif isinstance(obj, (list, tuple, set, frozenset)):
        out += [_deep_repr(v, seen, depth + 1) for v in obj]
    elif dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        out += [_deep_repr(getattr(obj, f.name), seen, depth + 1) for f in dataclasses.fields(obj)]
    return "\n".join(out)


@pytest.mark.parametrize("outcome", ["success", "cancel", "wrong_then_cancel"])
def test_password_never_retained(tmp_path, caplog, outcome):
    caplog.set_level("DEBUG")
    r = Rig(tmp_path, key_installed=False)
    try:
        assert r.svc.connect()
        _await_password_prompt(r)
        if outcome == "success":
            r.svc.provide_password(SENTINEL)
        elif outcome == "cancel":
            r.svc.provide_password(None)
        else:
            r.svc.provide_password(SENTINEL + "-x")
            assert wait_for(lambda: getattr(r.svc.snapshot().prompt, "retry", False))
            r.svc.provide_password(None)
        final = r.settle()
        text = [repr(final), caplog.text, *final.errors]
        text += [_deep_repr(v) for v in vars(r.svc).values()]
        assert not any(SENTINEL in chunk for chunk in text)
        assert r.svc._answers.empty()
    finally:
        r.close()


def test_running_bringup_is_reattached_without_restart(rig):
    rig.driver.running, rig.driver.pid, rig.driver.commissioning_disabled = True, 7, True
    rig.session.attach_succeeds = True
    snap = rig.connect()
    assert snap.step == ConnectionStep.CONNECTED
    assert snap.reattached is True
    assert snap.motion == MotionState.INHIBITED
    assert "attach" in rig.session.requested
    assert snap.bringup == BringupState.RUNNING_ATTACHED
    assert rig.driver.starts == [] and rig.driver.stops == 0


def test_running_bringup_waits_for_session_to_attach(rig):
    rig.driver.running, rig.driver.commissioning_disabled = True, False
    snap = rig.connect()
    assert snap.bringup == BringupState.RUNNING_NOT_ATTACHED
    assert snap.motion == MotionState.ENABLED and snap.reattached is True
    rig.session.state = dataclasses.replace(rig.session.state, step=SessionStep.CONNECTED, attached=True)
    rig.svc.poll()
    assert rig.svc.snapshot().bringup == BringupState.RUNNING_ATTACHED
    assert rig.driver.starts == [] and rig.driver.stops == 0


def test_unknown_commissioning_state_is_unknown_motion(rig):
    rig.driver.running, rig.driver.commissioning_disabled = True, None
    assert rig.connect().motion == MotionState.UNKNOWN


def test_session_attach_failure_reports_ros_not_visible(rig):
    rig.driver.running = True
    rig.connect()
    rig.session.state = dataclasses.replace(rig.session.state, errors=("no ROS graph",))
    rig.svc.poll()
    snap = rig.svc.snapshot()
    assert snap.issue == ConnectionIssue.ROS_NOT_VISIBLE
    assert snap.bringup == BringupState.RUNNING_NOT_ATTACHED


def test_foreign_bringup(rig):
    rig.driver.foreign_count = 1
    snap = rig.connect()
    assert snap.bringup == BringupState.FOREIGN
    assert "attach" in rig.session.requested
    assert "start_robot" not in snap.allowed and "stop_robot" not in snap.allowed
    assert rig.driver.starts == [] and rig.driver.stops == 0


def test_stopped_bringup_allows_start(rig):
    snap = rig.connect()
    assert snap.bringup == BringupState.STOPPED and "start_robot" in snap.allowed
    assert "attach" not in rig.session.requested


def test_disconnect_closes_ssh_only(rig):
    rig.driver.running = True
    rig.session.attach_succeeds = True
    rig.connect()
    host = rig.connector.host
    assert rig.svc.disconnect()
    assert wait_for(lambda: rig.svc.snapshot().step == ConnectionStep.DISCONNECTED)
    snap = rig.svc.snapshot()
    assert host.closed and rig.driver.stops == 0
    assert snap.bringup == BringupState.RUNNING_NOT_ATTACHED
    assert snap.motion == MotionState.UNKNOWN
    assert "stop" in rig.session.requested


def test_disconnect_when_run_locked_keeps_session_attached(rig):
    rig.driver.running = True
    rig.session.attach_succeeds = True
    rig.connect()
    rig.svc.set_run_locked(True)
    assert rig.svc.disconnect()
    assert wait_for(lambda: rig.svc.snapshot().step == ConnectionStep.DISCONNECTED)
    assert "stop" not in rig.session.requested
    assert rig.driver.stops == 0
    assert rig.svc.snapshot().bringup == BringupState.RUNNING_ATTACHED


def test_connection_loss_never_reports_stopped(tmp_path):
    r = Rig(tmp_path, tail_interval_s=0.0)
    try:
        r.driver.running = True
        r.session.attach_succeeds = True
        r.connect()
        before = r.svc.snapshot().bringup
        r.connector.host.active = False
        assert r.svc.poll()
        assert wait_for(lambda: r.svc.snapshot().step == ConnectionStep.LOST)
        snap = r.svc.snapshot()
        assert snap.issue == ConnectionIssue.CONNECTION_LOST
        assert snap.bringup == before and snap.bringup != BringupState.STOPPED
        assert "stop" not in r.session.requested and r.driver.stops == 0
        assert "connect" in snap.allowed
    finally:
        r.close()


def _lost_rig(tmp_path):
    r = Rig(tmp_path, tail_interval_s=0.0)
    r.connector.new_host_each_connect = True
    r.driver.running = True
    r.session.attach_succeeds = True
    r.connect()
    r.connector.host.active = False
    assert r.svc.poll()
    assert wait_for(lambda: r.svc.snapshot().step == ConnectionStep.LOST)
    return r


def test_reconnect_after_loss_with_attached_session_skips_reconfigure(tmp_path):
    r = _lost_rig(tmp_path)
    try:
        reconfigured, attaches = len(r.session.reconfigured), r.session.requested.count("attach")
        snap = r.connect()
        assert snap.step == ConnectionStep.CONNECTED
        assert len(r.session.reconfigured) == reconfigured
        assert r.session.requested.count("attach") == attaches
        assert snap.bringup == BringupState.RUNNING_ATTACHED and snap.reattached is True
        assert r.driver.starts == [] and r.driver.stops == 0
        assert snap.issue is None
    finally:
        r.close()


def test_reconnect_with_changed_settings_leaves_session_alone(tmp_path):
    r = _lost_rig(tmp_path)
    try:
        changed = dataclasses.replace(r.svc.snapshot().fields, ros_domain_id=11)
        assert r.svc.update_fields(changed) == ()
        reconfigured, attaches = len(r.session.reconfigured), r.session.requested.count("attach")
        snap = r.connect()
        assert snap.step == ConnectionStep.CONNECTED
        assert snap.bringup == BringupState.RUNNING_NOT_ATTACHED
        assert snap.issue == ConnectionIssue.INVALID_FIELD
        assert snap.issue_detail == (
            "Settings changed while the robot session is attached. "
            "Disconnect the robot session (Stop RISER) before applying them."
        )
        assert len(r.session.reconfigured) == reconfigured
        assert r.session.requested.count("attach") == attaches
        assert "stop" not in r.session.requested
    finally:
        r.close()


def test_reconnect_after_run_locked_disconnect_behaves_like_unchanged(tmp_path):
    r = Rig(tmp_path)
    try:
        r.connector.new_host_each_connect = True
        r.driver.running = True
        r.session.attach_succeeds = True
        r.connect()
        r.svc.set_run_locked(True)
        assert r.svc.disconnect()
        assert wait_for(lambda: r.svc.snapshot().step == ConnectionStep.DISCONNECTED)
        reconfigured = len(r.session.reconfigured)
        snap = r.connect()
        assert snap.step == ConnectionStep.CONNECTED
        assert len(r.session.reconfigured) == reconfigured
        assert snap.bringup == BringupState.RUNNING_ATTACHED and snap.reattached is True
        assert r.driver.starts == [] and r.driver.stops == 0
    finally:
        r.close()


def test_tail_fills_only_while_connected(tmp_path):
    r = Rig(tmp_path, tail_interval_s=0.0)
    try:
        assert r.svc.poll() is False  # not connected
        r.connect()
        assert r.svc.poll()
        assert wait_for(lambda: r.svc.snapshot().log_tail == ("line 1", "line 2"))
        assert r.svc.disconnect()
        assert wait_for(lambda: r.svc.snapshot().step == ConnectionStep.DISCONNECTED)
        assert r.svc.snapshot().log_tail == ()
        assert r.svc.poll() is False
    finally:
        r.close()


def test_poll_enqueues_at_most_one_job_per_interval(tmp_path):
    now = [100.0]
    r = Rig(tmp_path, tail_interval_s=2.0, clock=lambda: now[0])
    try:
        r.connect()
        assert r.svc.poll()
        assert wait_for(lambda: not r.svc._poll_pending)
        assert r.svc.poll() is False  # same instant, interval not elapsed
        now[0] += 2.5
        assert r.svc.poll()
    finally:
        r.close()


def test_shutdown_closes_host_and_never_stops_robot(tmp_path):
    r = Rig(tmp_path)
    r.driver.running = True
    r.connect()
    host = r.connector.host
    r.svc.shutdown()
    assert host.closed and r.driver.stops == 0


def test_shutdown_unblocks_pending_prompt(tmp_path):
    r = Rig(tmp_path, known=False)
    assert r.svc.connect()
    assert wait_for(lambda: r.svc.snapshot().prompt is not None)
    r.svc.shutdown()  # must not hang for prompt_timeout_s
    assert r.trust.pinned == []


def test_settings_saved_on_successful_connect_only(tmp_path):
    r = Rig(tmp_path)
    try:
        r.connector.unreachable = True
        r.connect()
        assert r.saves == []
        r.connector.unreachable = False
        r.connect()
        assert len(r.saves) == 1
        stored, _ = ConnectionSettingsStore(tmp_path / "conn.json").load()
        assert stored.backend == "real"
    finally:
        r.close()


# ------------------------------------------------- 07.1-12 Task 1: start / stop
from perturbation_ui.backend.riser.connection import STOP_BOUND_S  # noqa: E402
from perturbation_ui.backend.riser.connection_ports import BringupSpec  # noqa: E402


class FakeClock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def sleep(self, seconds):
        self.t += seconds


def make_rig(tmp_path, **kw):
    clock = FakeClock()
    r = Rig(tmp_path, clock=clock, sleep=clock.sleep, **kw)
    r.clock = clock
    return r


def started(tmp_path, **kw):
    """Connected rig with an app-started inhibited bringup attached."""
    r = make_rig(tmp_path, **kw)
    r.connect()
    r.session.attach_succeeds = True
    assert r.svc.start_robot()
    snap = r.settle()
    assert snap.bringup == BringupState.RUNNING_ATTACHED
    return r


def log_calls(r):
    log: list = []
    start, stop = r.driver.start, r.driver.stop
    r.driver.start = lambda spec, recipe: (log.append(("driver.start", spec.commissioning_disabled)),
                                           start(spec, recipe))[1]
    r.driver.stop = lambda: (log.append(("driver.stop",)), stop())[1]
    s_stop, s_attach = r.session.stop, r.session.attach
    r.session.stop = lambda: (log.append(("session.stop",)), s_stop())[1]
    r.session.attach = lambda: (log.append(("session.attach",)), s_attach())[1]
    return log


def test_start_robot_builds_inhibited_spec_and_attaches(tmp_path):
    r = make_rig(tmp_path)
    try:
        r.connect()
        r.session.attach_succeeds = True
        assert r.svc.start_robot()
        snap = r.settle()
        f = snap.fields
        assert r.driver.starts == [BringupSpec(
            commissioning_disabled=True, enabled_axes=f.enabled_axes, force_plates=f.force_plates,
            pendulum_mode=f.pendulum_mode, ros_domain_id=f.ros_domain_id,
            ros_setup="/opt/ros/jazzy/setup.bash", workspace_setup=f.remote_workspace)]
        assert snap.bringup == BringupState.RUNNING_ATTACHED
        assert snap.motion == MotionState.INHIBITED
        assert snap.issue is None and snap.start_elapsed_s is None
        assert r.session.reconfigured
    finally:
        r.close()


def test_start_robot_progress_increases_while_attaching(tmp_path):
    r = make_rig(tmp_path)
    seen: list = []
    try:
        r.connect()
        orig = r.session.snapshot

        def snap():
            seen.append(r.svc._state.start_elapsed_s)
            if r.clock.t > 1.0:
                r.session.state = dataclasses.replace(r.session.state, step=SessionStep.CONNECTED)
            return orig()

        r.session.snapshot = snap
        assert r.svc.start_robot()
        assert r.settle().bringup == BringupState.RUNNING_ATTACHED
        values = [v for v in seen if v is not None]
        assert values and values == sorted(values) and values[-1] > values[0]
    finally:
        r.close()


def test_start_refused_when_not_connected(tmp_path):
    r = make_rig(tmp_path)
    try:
        assert r.svc.start_robot() is False and r.driver.starts == []
    finally:
        r.close()


@pytest.mark.parametrize("setup", ["running", "foreign", "run_locked"])
def test_start_refused_states(tmp_path, setup):
    r = make_rig(tmp_path)
    try:
        if setup == "running":
            r.driver.running = True
        if setup == "foreign":
            r.driver.foreign_count = 1
        r.connect()
        if setup == "run_locked":
            r.svc.set_run_locked(True)
        assert r.svc.start_robot() is False
        assert r.driver.starts == []
    finally:
        r.close()


def test_start_refused_with_invalid_field(tmp_path):
    r = make_rig(tmp_path)
    try:
        r.connect()
        bad = dataclasses.replace(r.svc.snapshot().fields, ros_domain_id=999)
        r.svc._set(fields=bad)
        assert r.svc.start_robot() is False
        snap = r.svc.snapshot()
        assert snap.issue == ConnectionIssue.INVALID_FIELD and snap.issue_detail
        assert r.driver.starts == []
    finally:
        r.close()


def test_start_refused_without_force_plates_in_ml_mode(tmp_path):
    r = make_rig(tmp_path)
    try:
        r.connect()
        bad = dataclasses.replace(
            r.svc.snapshot().fields, pendulum_mode="ml", force_plates=False,
            enabled_axes=("bottom", "hip", "torso"))
        r.svc._set(fields=bad)
        assert r.svc.start_robot() is False
        snap = r.svc.snapshot()
        assert snap.issue == ConnectionIssue.INVALID_FIELD
        assert "force plates" in snap.issue_detail.lower()
        assert r.driver.starts == []
    finally:
        r.close()


def test_start_workspace_missing(tmp_path):
    r = make_rig(tmp_path)
    try:
        r.connect()
        r.driver.workspace_missing = True
        assert r.svc.start_robot()
        snap = r.settle()
        assert snap.bringup == BringupState.FAILED
        assert snap.issue == ConnectionIssue.WORKSPACE_MISSING
        assert snap.issue_detail == snap.fields.remote_workspace
    finally:
        r.close()


def test_start_bringup_exited(tmp_path):
    r = make_rig(tmp_path)
    try:
        r.connect()
        r.driver.exit_after_start = True
        assert r.svc.start_robot()
        snap = r.settle()
        assert snap.bringup == BringupState.FAILED and snap.issue == ConnectionIssue.BRINGUP_EXITED
    finally:
        r.close()


def test_start_spawner_lock_held_surfaces_issue(tmp_path):
    r = make_rig(tmp_path)
    try:
        r.connect()
        r.driver.spawner_lock_held = True
        orig = r.driver.start

        def start(spec, recipe):
            return dataclasses.replace(orig(spec, recipe), detail="/tmp/spawner.lock")

        r.driver.start = start
        assert r.svc.start_robot()
        snap = r.settle()
        assert snap.issue == ConnectionIssue.SPAWNER_LOCK_HELD
        assert snap.issue_detail == "/tmp/spawner.lock"
        assert r.driver.starts == []
        assert "start_robot" in snap.allowed
        r.driver.spawner_lock_held = False
        r.session.attach_succeeds = True
        assert r.svc.start_robot()
        assert r.settle().bringup == BringupState.RUNNING_ATTACHED
    finally:
        r.close()


def test_start_timeout_leaves_bringup_running(tmp_path):
    r = make_rig(tmp_path, start_budget_s=5.0)
    try:
        r.connect()  # session never attaches
        assert r.svc.start_robot()
        snap = r.settle()
        assert snap.issue == ConnectionIssue.START_TIMEOUT
        assert snap.bringup == BringupState.RUNNING_NOT_ATTACHED
        assert r.driver.running and r.driver.stops == 0
        assert snap.start_elapsed_s is None
    finally:
        r.close()


def test_start_ros_not_visible_when_session_errors(tmp_path):
    r = make_rig(tmp_path)
    try:
        r.connect()

        def sleep(d):
            r.session.state = dataclasses.replace(r.session.state, errors=("no ROS graph",))
            r.clock.sleep(d)

        r.svc._sleep = sleep
        assert r.svc.start_robot()
        snap = r.settle()
        assert snap.issue == ConnectionIssue.ROS_NOT_VISIBLE
        assert snap.bringup == BringupState.RUNNING_NOT_ATTACHED
        assert r.driver.stops == 0
    finally:
        r.close()


def test_stop_robot_requires_confirmation(tmp_path):
    r = started(tmp_path)
    try:
        assert r.svc.stop_robot(False) is False
        assert r.driver.stops == 0
    finally:
        r.close()


def test_stop_robot_stops_session_then_bringup(tmp_path):
    r = started(tmp_path)
    try:
        log = log_calls(r)
        assert r.svc.stop_robot(True)
        snap = r.settle()
        assert [c[0] for c in log] == ["session.stop", "driver.stop"]
        assert snap.bringup == BringupState.STOPPED and snap.motion == MotionState.UNKNOWN
    finally:
        r.close()


def test_stop_robot_stuck_reports_stop_not_confirmed(tmp_path):
    r = started(tmp_path)
    try:
        r.driver.stuck = True
        assert r.svc.stop_robot(True)
        snap = r.settle()
        assert snap.bringup == BringupState.STUCK
        assert snap.issue == ConnectionIssue.STOP_NOT_CONFIRMED
    finally:
        r.close()


def test_stop_robot_refused_for_foreign(tmp_path):
    r = make_rig(tmp_path)
    try:
        r.driver.foreign_count = 1
        r.connect()
        assert r.svc.stop_robot(True) is False
        assert r.driver.stops == 0
    finally:
        r.close()


def test_stop_robot_refused_when_run_locked(tmp_path):
    r = started(tmp_path)
    try:
        r.svc.set_run_locked(True)
        assert r.svc.stop_robot(True) is False
        assert r.driver.stops == 0
    finally:
        r.close()


# ------------------------------------------------- 07.1-12 Task 2: enable / inhibit
def _assert_no_relaunch(r, fn):
    n_start, n_stop = len(r.driver.starts), r.driver.stops
    assert fn() is False
    assert len(r.driver.starts) == n_start and r.driver.stops == n_stop


def test_enable_motion_requires_confirmation(tmp_path):
    r = started(tmp_path)
    try:
        _assert_no_relaunch(r, lambda: r.svc.enable_motion(False))
    finally:
        r.close()


def test_enable_motion_relaunch_sequence(tmp_path):
    r = started(tmp_path)
    try:
        r.session.state = dataclasses.replace(r.session.state, motion_confirmed=True)
        log = log_calls(r)
        states: list = []
        orig = r.svc._set

        def spy(**ch):
            if "bringup" in ch:
                states.append(ch["bringup"])
            orig(**ch)

        r.svc._set = spy
        assert r.svc.enable_motion(True)
        snap = r.settle()
        assert [c[0] for c in log] == [
            "session.stop", "driver.stop", "driver.start", "session.attach"]
        assert log[2] == ("driver.start", False)
        assert r.driver.starts[-1].commissioning_disabled is False
        assert states == [BringupState.STOPPING, BringupState.STOPPED, BringupState.STARTING,
                          BringupState.RUNNING_NOT_ATTACHED, BringupState.RUNNING_ATTACHED]
        assert snap.bringup == BringupState.RUNNING_ATTACHED
        assert snap.motion == MotionState.ENABLED
        assert r.session.snapshot().motion_confirmed is False
        assert "inhibit_motion" in snap.allowed
    finally:
        r.close()


def test_inhibit_motion_relaunches_inhibited(tmp_path):
    r = started(tmp_path)
    try:
        assert r.svc.enable_motion(True)
        r.settle()
        assert r.svc.inhibit_motion(True)
        snap = r.settle()
        assert r.driver.starts[-1].commissioning_disabled is True
        assert snap.motion == MotionState.INHIBITED and snap.bringup == BringupState.RUNNING_ATTACHED
    finally:
        r.close()


def test_enable_motion_refusals(tmp_path):
    r = started(tmp_path)
    try:
        r.svc.set_run_locked(True)
        _assert_no_relaunch(r, lambda: r.svc.enable_motion(True))
        r.svc.set_run_locked(False)
        r.session.state = dataclasses.replace(r.session.state, step=SessionStep.TRIAL_ACTIVE)
        _assert_no_relaunch(r, lambda: r.svc.enable_motion(True))
        r.session.state = dataclasses.replace(r.session.state, step=SessionStep.CONNECTED)
        r.svc._set(busy=True)
        _assert_no_relaunch(r, lambda: r.svc.enable_motion(True))
        r.svc._set(busy=False)
        _assert_no_relaunch(r, lambda: r.svc.inhibit_motion(True))  # already INHIBITED
    finally:
        r.close()


def test_enable_motion_refused_when_not_connected(tmp_path):
    r = make_rig(tmp_path)
    try:
        _assert_no_relaunch(r, lambda: r.svc.enable_motion(True))
    finally:
        r.close()


def test_enable_motion_refused_when_foreign(tmp_path):
    r = make_rig(tmp_path)
    try:
        r.driver.foreign_count = 1
        r.connect()
        _assert_no_relaunch(r, lambda: r.svc.enable_motion(True))
    finally:
        r.close()


def test_enable_motion_refused_when_bringup_stopped(tmp_path):
    r = make_rig(tmp_path)
    try:
        r.connect()
        _assert_no_relaunch(r, lambda: r.svc.enable_motion(True))
    finally:
        r.close()


def test_enable_motion_refused_when_already_enabled(tmp_path):
    r = started(tmp_path)
    try:
        assert r.svc.enable_motion(True)
        r.settle()
        _assert_no_relaunch(r, lambda: r.svc.enable_motion(True))
    finally:
        r.close()


def test_relaunch_guards_recheck_inside_job(tmp_path):
    r = started(tmp_path)
    try:
        r.svc._set(busy=True)
        r.svc.set_run_locked(True)
        r.svc._relaunch_job(r.svc._spec(False), r.svc.snapshot().fields)
        assert r.driver.stops == 0 and len(r.driver.starts) == 1
        assert r.svc.snapshot().issue == ConnectionIssue.RUN_LOCKED
        assert r.svc.snapshot().busy is False
    finally:
        r.close()


def test_relaunch_stuck_stop_aborts_without_start(tmp_path):
    r = started(tmp_path)
    try:
        r.driver.stuck = True
        assert r.svc.enable_motion(True)
        snap = r.settle()
        assert snap.issue == ConnectionIssue.STOP_NOT_CONFIRMED
        assert snap.motion == MotionState.UNKNOWN and snap.bringup == BringupState.STUCK
        assert len(r.driver.starts) == 1
    finally:
        r.close()


@pytest.mark.parametrize("knob,issue", [
    ("workspace_missing", ConnectionIssue.WORKSPACE_MISSING),
    ("exit_after_start", ConnectionIssue.BRINGUP_EXITED),
    ("spawner_lock_held", ConnectionIssue.SPAWNER_LOCK_HELD),
])
def test_relaunch_start_failure_leaves_motion_unknown(tmp_path, knob, issue):
    r = started(tmp_path)
    try:
        setattr(r.driver, knob, True)
        assert r.svc.enable_motion(True)
        snap = r.settle()
        assert snap.issue == issue and snap.motion == MotionState.UNKNOWN
        # No retry (and never with another flag): at most the single enabling attempt was made.
        assert [s.commissioning_disabled for s in r.driver.starts] in ([True], [True, False])
    finally:
        r.close()


def test_motion_is_never_enabled_implicitly(tmp_path):
    r = make_rig(tmp_path)
    try:
        r.connect()
        r.session.attach_succeeds = True
        r.svc.start_robot()
        r.settle()
        r.svc.poll()
        r.svc.stop_robot(False)
        r.svc.inhibit_motion(True)
        r.svc.enable_motion(False)
        r.svc.stop_robot(True)
        r.settle()
        r.svc.disconnect()
        r.settle()
        r.connect()
        r.svc.start_robot()
        r.settle()
        r.svc.disconnect()
        r.settle()
        r.driver.running, r.driver.commissioning_disabled = True, True
        r.connect()  # re-attach
        r.svc.set_run_locked(True)
        r.svc.start_robot()
        r.svc.set_run_locked(False)
        assert r.driver.starts and all(s.commissioning_disabled is True for s in r.driver.starts)
    finally:
        r.close()


def test_only_one_enabling_literal_in_service_source():
    import inspect

    import perturbation_ui.backend.riser.connection as mod

    assert inspect.getsource(mod).count("commissioning_disabled=False") == 1


def test_robot_running_reflects_bringup_state(tmp_path):
    r = make_rig(tmp_path)
    try:
        assert r.svc.robot_running() is False
        for state, expected in [
            (BringupState.RUNNING_ATTACHED, True), (BringupState.RUNNING_NOT_ATTACHED, True),
            (BringupState.STARTING, True), (BringupState.STUCK, True), (BringupState.FOREIGN, True),
            (BringupState.STOPPED, False), (BringupState.UNKNOWN, False), (BringupState.FAILED, False),
        ]:
            r.svc._set(bringup=state)
            assert r.svc.robot_running() is expected, state
    finally:
        r.close()


def test_shutdown_default_leaves_bringup_running(tmp_path):
    r = started(tmp_path)
    r.svc.shutdown()
    assert r.driver.stops == 0 and r.driver.running


def test_shutdown_stop_robot_stops_session_then_bringup_then_closes(tmp_path):
    r = started(tmp_path)
    log = log_calls(r)
    host = r.connector.host
    r.svc.shutdown(stop_robot=True)
    assert [c[0] for c in log] == ["session.stop", "driver.stop"]
    assert host.closed and not r.driver.running


def test_shutdown_stop_robot_leaves_foreign_alone(tmp_path):
    r = make_rig(tmp_path)
    r.driver.foreign_count = 1
    r.connect()
    r.svc.shutdown(stop_robot=True)
    assert r.driver.stops == 0


def test_shutdown_stop_bound_documented_and_session_wait_within_it(tmp_path):
    assert STOP_BOUND_S == 30 + 10 + 15
    r = started(tmp_path)
    r.session.stop = lambda: True  # session never reaches DISCONNECTED
    r.session.state = dataclasses.replace(r.session.state, step=SessionStep.CONNECTED)
    t0 = r.clock.t
    r.svc.shutdown(stop_robot=True)
    assert r.clock.t - t0 <= 15  # session wait fits the 15 s slack of the 55 s bound
    assert r.driver.stops == 1
