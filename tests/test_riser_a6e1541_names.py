"""Pin controller and topic names to riser-control development @ a6e1541.

Evidence (read-only riser-control, ``git show a6e1541:<path>``):
- src/riser_bringup/launch/control.launch.py lines 266-274:
  ``names = ["g5_plot"] if motion or plot or plot_telemetry or not sim else []``,
  ``names.append("ankle_wrench")`` under sim, and
  ``names.append("ankle_wrench_plot_broadcaster")`` if plot or plot_telemetry.
  The adapter passes ``plot_telemetry:=true``, so Gazebo spawns exactly
  {g5_plot, ankle_wrench, ankle_wrench_plot_broadcaster} active.
- src/riser_bringup/launch/ethercat.launch.py line 426:
  ``active = ["g5_plot"] if backend == "mock" and feedback else []``.
- config/controllers.yaml: joint_state_broadcaster was renamed g5_plot and
  ankle_wrench_state_broadcaster was removed.
"""

from fakes_riser import FakeRosPort
from perturbation_ui.backend.riser import commands, movement, trial
from perturbation_ui.backend.riser import settings as rs
from perturbation_ui.backend.riser.ports import ControllerInfo

A6E1541_GAZEBO_SPAWNED = frozenset({"g5_plot", "ankle_wrench", "ankle_wrench_plot_broadcaster"})
REMOVED = ("joint_state_broadcaster", "ankle_wrench_state_broadcaster")


def _all_bag_topics():
    yield from rs.DEFAULT_BAG_TOPICS
    for profile in rs.KIND_PROFILES.values():
        yield from profile.bag_topics


def test_gazebo_ready_set_matches_a6e1541_spawned_set():
    assert rs.KIND_PROFILES[rs.BackendKind.GAZEBO].active_at_ready == A6E1541_GAZEBO_SPAWNED
    assert "plot_telemetry:=true" in commands.launch_argv("/abs/merged.yaml")


def test_mock_bench_and_real_ready_sets():
    profiles = rs.KIND_PROFILES
    assert profiles[rs.BackendKind.MOCK_BENCH].active_at_ready == frozenset({"g5_plot"})
    assert profiles[rs.BackendKind.REAL].active_at_ready == frozenset({"ankle_wrench"})
    loaded = frozenset({"calibration_controller", "inverted_pendulum"})
    assert profiles[rs.BackendKind.GAZEBO].loaded_at_ready == loaded
    assert profiles[rs.BackendKind.REAL].loaded_at_ready == loaded
    assert profiles[rs.BackendKind.MOCK_BENCH].loaded_at_ready == frozenset()


def test_removed_controller_names_are_gone():
    assert not hasattr(rs, "JSB")
    assert not hasattr(rs, "WRENCH_STATE_BCAST")
    for name in REMOVED:
        for profile in rs.KIND_PROFILES.values():
            assert name not in profile.active_at_ready
            assert name not in profile.loaded_at_ready
        assert name not in rs.LAUNCH_READY_CONTROLLERS
        assert name not in rs.ANKLE_CONSUMERS
        assert name not in trial.DEACTIVATE_ORDER


def test_bag_topics_follow_a6e1541():
    topics = list(_all_bag_topics())
    assert "/joint_states" not in topics
    assert not any(t.startswith("/ankle_wrench_state_broadcaster") for t in topics)
    assert "/g5_plot/joint_states" in rs.DEFAULT_BAG_TOPICS
    assert "/g5_plot/dynamic_joint_states" in rs.DEFAULT_BAG_TOPICS
    gz = rs.KIND_PROFILES[rs.BackendKind.GAZEBO].bag_topics
    assert len(gz) == len(set(gz))
    for profile in rs.KIND_PROFILES.values():
        commands.bag_record_argv("/abs/out", profile.bag_topics)


def test_ankle_consumers_deactivated_before_ankle_wrench():
    assert rs.ANKLE_CONSUMERS == (rs.G5_PLOT, rs.WRENCH_PLOT_BCAST)
    assert trial.DEACTIVATE_ORDER == (rs.PENDULUM, rs.WRENCH_PLOT_BCAST, rs.G5_PLOT, rs.ANKLE_WRENCH)
    wrench_index = trial.DEACTIVATE_ORDER.index(rs.ANKLE_WRENCH)
    for consumer in rs.ANKLE_CONSUMERS:
        assert trial.DEACTIVATE_ORDER.index(consumer) < wrench_index
    live = [ControllerInfo(name, "active") for name in sorted(A6E1541_GAZEBO_SPAWNED)]
    live += [ControllerInfo("calibration_controller", "inactive"),
             ControllerInfo("inverted_pendulum", "inactive")]
    assert movement.ankle_consumers(live) == ("ankle_wrench_plot_broadcaster", "g5_plot")


def test_fakes_mirror_a6e1541():
    fake = FakeRosPort.ready_for(rs.BackendKind.GAZEBO)
    active = {name for name, state in fake.controllers.items() if state == "active"}
    assert active == A6E1541_GAZEBO_SPAWNED
    launched = FakeRosPort(launched=True).controllers
    for name in REMOVED:
        assert name not in launched
