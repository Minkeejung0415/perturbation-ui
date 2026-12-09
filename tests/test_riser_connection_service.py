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
