"""Stand-in launch recipe: maps the real ethercat bringup onto the mock drive backend.

Lives here (not in src/) and is injected by the flow script only.
"""
from __future__ import annotations

from perturbation_ui.backend.riser.connection_ports import BringupSpec
from perturbation_ui.backend.riser.remote_bringup import validate_spec
from perturbation_ui.backend.riser.settings import BackendKind


class StandInMockRecipe:
    name = "ethercat"
    session_kind = BackendKind.MOCK_BENCH
    discovery_range = "LOCALHOST"
    require_force_plates = False

    def launch_argv(self, spec: BringupSpec) -> list[str]:
        validate_spec(spec)
        inhibit = "commissioning_disabled:=" + ("1" if spec.commissioning_disabled else "0")
        return [
            "ros2", "launch", "riser_bringup", "ethercat.launch.py", "drive_backend:=mock",
            "enabled_axes:=" + ",".join(spec.enabled_axes), inhibit,
            "load_motion_inactive:=true",
        ]
