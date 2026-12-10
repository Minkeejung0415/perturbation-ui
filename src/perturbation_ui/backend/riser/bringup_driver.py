"""SshBringupDriver: the detached riserms bringup lifecycle over any RemoteHost (Qt-free)."""
from __future__ import annotations

from .connection_ports import (
    BringupRecipe,
    BringupSpec,
    RemoteCommandFailed,
    RemoteHost,
    RemoteResult,
    RemoteStatus,
)
from .ports import RiserError
from .remote_bringup import (
    parse_status,
    render_start_script,
    render_status_script,
    render_stop_script,
    render_tail_script,
    validate_spec,
)


def _last_lines(result: RemoteResult, count: int = 20) -> str:
    text = "\n".join(part for part in (result.stdout, result.stderr) if part)
    return "\n".join(text.splitlines()[-count:])


class SshBringupDriver:
    def __init__(self, host: RemoteHost, *, int_timeout_s: float = 30.0,
                 term_timeout_s: float = 10.0, script_timeout_s: float = 60.0) -> None:
        self._host = host
        self._int = int_timeout_s
        self._term = term_timeout_s
        self._script_timeout = script_timeout_s

    def _run(self, script: str, timeout_s: float, what: str) -> RemoteStatus:
        result = self._host.run(script, timeout_s=timeout_s)
        if result.exit_status != 0:
            raise RemoteCommandFailed(f"{what} failed (exit {result.exit_status}):\n{_last_lines(result)}")
        try:
            return parse_status(result.stdout)
        except RiserError as exc:
            raise RemoteCommandFailed(f"{what}: {exc}\n{_last_lines(result)}") from exc

    def status(self) -> RemoteStatus:
        return self._run(render_status_script(), self._script_timeout, "Robot status check")

    def start(self, spec: BringupSpec, recipe: BringupRecipe) -> RemoteStatus:
        validate_spec(spec)
        script = render_start_script(spec, recipe)
        return self._run(script, self._script_timeout, "Robot bringup start")

    def stop(self) -> RemoteStatus:
        script = render_stop_script(self._int, self._term)
        return self._run(script, self._int + self._term + 15.0, "Robot bringup stop")

    def tail(self, lines: int = 200) -> tuple[str, ...]:
        result = self._host.run(render_tail_script(lines), timeout_s=self._script_timeout)
        if result.exit_status != 0:
            raise RemoteCommandFailed(f"Robot log read failed (exit {result.exit_status}):\n{_last_lines(result)}")
        return tuple(result.stdout.splitlines())
