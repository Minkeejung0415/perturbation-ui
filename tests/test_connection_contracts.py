"""Contract tests for the robot-connection interfaces and their fakes."""

from __future__ import annotations

import ast
import pathlib

import pytest
from fakes_connection import (
    FakeBringupDriver,
    FakeBringupRecipe,
    FakeConnectableSession,
    FakeRemoteHost,
    FakeRobotConnection,
    FakeSshConnector,
    FakeTrustStore,
)

from perturbation_ui.backend.riser import connection_ports as cp
from perturbation_ui.backend.riser.settings import BackendKind
from perturbation_ui.backend.robot_connection import (
    ACTION_CONNECT,
    ACTION_EDIT_SETTINGS,
    ACTION_SELECT_BACKEND,
    BackendChoice,
    BringupState,
    ConnectionStep,
    HostKeyPrompt,
    MotionState,
    PasswordPrompt,
    RobotConnection,
    RobotConnectionSnapshot,
)

SRC = pathlib.Path(__file__).parent.parent / "src" / "perturbation_ui" / "backend"
HOST_KEY = cp.HostKeyInfo("riserms", "ssh-ed25519", "SHA256:abc", "ssh-ed25519 AAAA")


def test_default_snapshot():
    snap = RobotConnectionSnapshot()
    assert snap.step is ConnectionStep.DISCONNECTED
    assert snap.bringup is BringupState.UNKNOWN
    assert snap.motion is MotionState.UNKNOWN
    assert snap.prompt is None
    assert snap.allowed == frozenset({ACTION_CONNECT, ACTION_SELECT_BACKEND, ACTION_EDIT_SETTINGS})
    assert snap.run_locked is False
    hash(snap.fields)  # frozen dataclasses are hashable
    with pytest.raises(Exception):
        snap.busy = True  # type: ignore[misc]


def test_backend_choice_matches_backend_kind():
    for choice in BackendChoice:
        assert BackendKind(choice.value).value == choice.value
    assert {c.value for c in BackendChoice} == {k.value for k in BackendKind}


def test_bringup_spec_defaults_to_inhibited():
    assert cp.BringupSpec().commissioning_disabled is True


def test_prompts_hold_no_password():
    prompt = PasswordPrompt("smplab", "riserms")
    assert not any("password" in f for f in prompt.__dataclass_fields__)
    assert "password" not in repr(prompt).replace("PasswordPrompt", "").lower()
    key = HostKeyPrompt("riserms", "SHA256:abc", "ssh-ed25519")
    assert set(key.__dataclass_fields__) == {"host", "fingerprint", "key_type"}


@pytest.mark.parametrize(
    "name",
    [
        "HostUnreachable",
        "HostKeyMismatch",
        "HostKeyUnknown",
        "KeyAuthRejected",
        "PasswordRejected",
        "KeyInstallFailed",
        "PromptCancelled",
        "RemoteCommandFailed",
    ],
)
def test_errors_are_riser_errors(name):
    from perturbation_ui.backend.riser.ports import RiserError

    assert issubclass(getattr(cp, name), RiserError)


def test_widget_contract_imports_are_clean():
    tree = ast.parse((SRC / "robot_connection.py").read_text(encoding="utf-8"))
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            names.append(("." * node.level) + (node.module or ""))
    for name in names:
        assert not name.startswith("PySide6")
        assert not name.startswith("rclpy")
        assert "riser" not in name


def test_fakes_satisfy_protocols():
    assert isinstance(FakeRobotConnection(), RobotConnection)
    assert isinstance(FakeBringupDriver(), cp.BringupDriver)
    assert isinstance(FakeRemoteHost(), cp.RemoteHost)
    assert isinstance(FakeSshConnector(HOST_KEY), cp.SshConnector)
    assert isinstance(FakeTrustStore(), cp.TrustStore)
    assert isinstance(FakeBringupRecipe(), cp.BringupRecipe)
    assert isinstance(FakeConnectableSession(), cp.ConnectableSession)


def test_fake_connection_never_records_password():
    fake = FakeRobotConnection()
    fake.provide_password("hunter2")
    assert "hunter2" not in repr(fake.requested)
    assert fake.requested == [("provide_password", True)]


def test_fake_motion_requires_confirmation():
    fake = FakeRobotConnection()
    assert fake.enable_motion(False) is False
    assert fake.inhibit_motion(False) is False


def test_fake_trust_store_decisions():
    store = FakeTrustStore()
    assert store.check(HOST_KEY) is cp.TrustDecision.UNKNOWN
    store.pin(HOST_KEY)
    assert store.check(HOST_KEY) is cp.TrustDecision.MATCH
    other = cp.HostKeyInfo("riserms", "ssh-ed25519", "SHA256:zzz", "ssh-ed25519 BBBB")
    assert store.check(other) is cp.TrustDecision.MISMATCH


def test_fake_ssh_connector_flow():
    conn = FakeSshConnector(HOST_KEY)
    target = cp.SshTarget("riserms", 22, "smplab", "id", "kh", "riserms")
    with pytest.raises(cp.KeyAuthRejected):
        conn.connect(target, 5.0)
    with pytest.raises(cp.PasswordRejected):
        conn.install_key(target, "wrong", 5.0)
    conn.install_key(target, "secret", 5.0)
    assert conn.connect(target, 5.0) is conn.host
    assert all("secret" not in repr(c) for c in conn.calls)


def test_fake_bringup_driver_lifecycle():
    driver = FakeBringupDriver()
    recipe = FakeBringupRecipe()
    assert driver.status().state == cp.STATE_STOPPED
    assert driver.start(cp.BringupSpec(), recipe).state == cp.STATE_RUNNING
    assert driver.commissioning_disabled is True
    driver.stuck = True
    assert driver.stop().state == cp.STATE_STUCK
    driver.spawner_lock_held = True
    assert driver.start(cp.BringupSpec(), recipe).state == cp.STATE_SPAWNER_LOCK_HELD


def test_fake_connectable_session_reconfigure_only_when_disconnected():
    session = FakeConnectableSession()
    assert session.reconfigure(session.settings, None) is True
    session.attach_succeeds = True
    session.attach()
    assert session.reconfigure(session.settings, None) is False
    session.stop()
    assert session.reconfigure(session.settings, None) is True
