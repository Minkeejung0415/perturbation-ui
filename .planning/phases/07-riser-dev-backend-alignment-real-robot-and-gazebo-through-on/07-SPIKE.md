# Phase 07 dev workspace spike (incomplete)

## Source hash

2026-12-05. Both hashes calculated over sorted src file paths using find -print0, sort -z, xargs -0 sha256sum, sha256sum.

- Windows source: `76b290f78c1493115d7c9e44bbf68b3f8833316964363e9036df94668c615da3`
- WSL source: `76b290f78c1493115d7c9e44bbf68b3f8833316964363e9036df94668c615da3`
- No rsync required.
- Windows dev tree was unchanged before/after: all 158 file sizes and mtime_ns values match.

## Build

WSL home: `/home/justinjung`.

Command: `source /opt/ros/jazzy/setup.bash && cd /home/justinjung/riser-control-development && timeout 600 colcon build --cmake-args -DCMAKE_BUILD_TYPE=Release`

Result: exit 0, 10 packages built, 83.7 seconds. RISER_WITH_IGH left OFF (default).

Install: `/home/justinjung/riser-control-development/install/setup.bash`; file existence verified.

## Gazebo graph

Launched on isolated ROS_DOMAIN_ID=84:

```bash
ros2 launch riser_bringup control.launch.py backend:=gazebo human:=true pendulum_mode:=backboard enabled_axes:=top,torso,hip,bottom headless:=true plot:=false plot_telemetry:=true wrench_input:=false
```

Startup logs showed ankle_wrench and motion controllers loading/configuring. Readiness evidence and graph capture are incomplete because the required CLI extension is missing:

```text
ros2 control list_controllers
ros2: error: ... invalid choice: 'control'
```

`dpkg-query -W ros-jazzy-ros2controlcli` found no installed package. The research environment table's controller_manager availability did not establish ros2controlcli availability.

The observation helper was interrupted after confirming the dependency blocker; its finally block sent SIGINT to the owned launch process group and waited for clean exit (launch exit 0). Subsequent process check found no ros2 launch riser_bringup, gz sim, ros_gz_sim, robot_state_publisher, or ros2_control_node processes.

## Mock bench graph

Not launched: blocked on the same missing CLI package.

## Assumption verdicts

A3: UNVERIFIED; no live activity/QoS evidence collected.
A4: UNVERIFIED; no live dynamic joint-state evidence collected.

## Plan deltas

1. Install `ros-jazzy-ros2controlcli` in WSL Ubuntu-24.04 before resuming Task 2. Per plan, agent does not run sudo. No implementation inference may replace the pending A3/A4 evidence.
2. Use an isolated ROS domain for the spike and matching CLI queries. The one-shot activity and robot-description queries should request transient_local durability explicitly.

## Checkpoint and resume

Task 1 complete; Task 2 incomplete. User runs inside Ubuntu-24.04:

```bash
sudo apt install ros-jazzy-ros2controlcli
```

Verify `source /opt/ros/jazzy/setup.bash && ros2 control --help`, then repeat the read-only Gazebo and mock-bench observations. Do not mark 07-02 or Wave 1 complete until graph evidence and A3/A4 verdicts exist. No motion services were called, no controller switches requested, no commissioning_disabled argument passed, and no real hardware connected.
