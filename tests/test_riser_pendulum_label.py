import pytest
from perturbation_ui.backend.robot_session import PendulumState
from perturbation_ui.widgets.tabs.riser_tab import PENDULUM_DISPLAY


@pytest.mark.parametrize("state,shown", [
    (PendulumState.VERTICAL, "HOLDING"),
    (PendulumState.RETURN_TO_VERTICAL, "RETURN_TO_HOME"),
    (PendulumState.PENDULUM_ACTIVE, "PENDULUM_ACTIVE"),
    (PendulumState.INACTIVE, "INACTIVE"),
])
def test_pendulum_label_uses_a6e1541_names(state, shown):
    assert PENDULUM_DISPLAY.get(state, state.value) == shown
