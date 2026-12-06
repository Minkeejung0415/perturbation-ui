"""Qt/ROS-free contract for optional robot telemetry."""
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class RobotSnapshot:
    status: str = "Disconnected"
    controllers: tuple[tuple[str, str], ...] = ()
    positions: tuple[tuple[str, float], ...] = ()
    wrench: tuple[float, ...] = ()


class RobotMonitor(Protocol):
    def start(self) -> None: ...
    def stop(self) -> None: ...
    def snapshot(self) -> RobotSnapshot: ...
