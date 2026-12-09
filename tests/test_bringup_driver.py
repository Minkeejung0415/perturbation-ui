"""SshBringupDriver: pure tests (all platforms) and real-process lifecycle tests (Linux)."""

from __future__ import annotations

import os

import pytest
from fakes_connection import FakeRemoteHost

from perturbation_ui.backend.riser.bringup_driver import SshBringupDriver
from perturbation_ui.backend.riser.connection_ports import (
    BringupSpec,
    RemoteCommandFailed,
    RemoteResult,
)
from perturbation_ui.backend.riser.ports import RiserError
from perturbation_ui.backend.riser.remote_bringup import (
    EthercatRecipe,
    parse_status,
    render_start_script,
)

# ---------------------------------------------------------------- pure tests


def test_start_sends_exact_script_and_parses_status() -> None:
    spec, recipe = BringupSpec(), EthercatRecipe()
    host = FakeRemoteHost({"": RemoteResult(0, "STATE=started\nPID=42\n")})
    status = SshBringupDriver(host).start(spec, recipe)
    assert host.scripts == [render_start_script(spec, recipe)]
    assert status == parse_status("STATE=started\nPID=42\n")
    assert status.pid == 42


def test_default_spec_reaches_host_inhibited() -> None:
    host = FakeRemoteHost({"": RemoteResult(0, "STATE=started\nPID=1\n")})
    SshBringupDriver(host).start(BringupSpec(), EthercatRecipe())
    assert "commissioning_disabled:=1" in host.scripts[0]
    assert "commissioning_disabled:=0" not in host.scripts[0]


def test_invalid_spec_raises_before_host_run() -> None:
    host = FakeRemoteHost()
    with pytest.raises(RiserError):
        SshBringupDriver(host).start(BringupSpec(enabled_axes=()), EthercatRecipe())
    assert host.scripts == []


def test_nonzero_exit_raises_with_last_20_lines() -> None:
    out = "\n".join(f"line{i}" for i in range(40))
    host = FakeRemoteHost({"": RemoteResult(3, out, "boom")})
    with pytest.raises(RemoteCommandFailed) as err:
        SshBringupDriver(host).status()
    text = str(err.value)
    assert "line39" in text and "boom" in text and "line5\n" not in text


def test_unparsable_stdout_raises_remote_command_failed() -> None:
    host = FakeRemoteHost({"": RemoteResult(0, "garbage\n")})
    with pytest.raises(RemoteCommandFailed):
        SshBringupDriver(host).status()


def test_tail_returns_tuple_of_lines() -> None:
    host = FakeRemoteHost({"": RemoteResult(0, "a\nb\nc\n")})
    assert SshBringupDriver(host).tail(200) == ("a", "b", "c")


def test_stop_script_timeout_covers_int_term_and_margin() -> None:
    host = FakeRemoteHost({"": RemoteResult(0, "STATE=stopped\n")})
    SshBringupDriver(host, int_timeout_s=5, term_timeout_s=3).stop()
    assert host.calls[0] == ("run", 5 + 3 + 15)


def test_no_shell_true_in_driver() -> None:
    import perturbation_ui.backend.riser.bringup_driver as mod

    assert "shell=True" not in open(mod.__file__, encoding="utf-8").read()


linux_only = pytest.mark.skipif(not os.sys.platform.startswith("linux"), reason="needs Linux bash/setsid//proc")
