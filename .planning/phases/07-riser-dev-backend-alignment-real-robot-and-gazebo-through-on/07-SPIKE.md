# Phase 07 dev workspace spike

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

Launch: `ros2 launch riser_bringup control.launch.py backend:=gazebo human:=true pendulum_mode:=backboard enabled_axes:=top,torso,hip,bottom headless:=true plot:=false plot_telemetry:=true wrench_input:=false`

Readiness query exit: 0. Launch shutdown exit: 0.

`ros2 control list_controllers -v` (exit 0)

```text
[INFO] [1796604597.136946308] [_ros2cli_15159]: waiting for service /controller_manager/list_controllers to become available...
ml_position_profile            riser_motion/MotionController                         inactive
	update_rate: 1000 Hz
	is_async: False
	claimed interfaces:
	required command interfaces:
		ml_angle/position
	required state interfaces:
		ml_angle/position
		ml_angle/velocity
		ml_angle/valid
		ml_angle/reverse_limit
		ml_angle/forward_limit
		RiserSystem/read_time
	chained to interfaces:
	exported reference interfaces:
	exported state interfaces:
backboard_profile              riser_motion/MotionController                         inactive
	update_rate: 1000 Hz
	is_async: False
	claimed interfaces:
	required command interfaces:
		backboard_pitch/velocity
	required state interfaces:
		backboard_pitch/position
		backboard_pitch/velocity
		backboard_pitch/valid
		backboard_pitch/reverse_limit
		backboard_pitch/forward_limit
		RiserSystem/read_time
	chained to interfaces:
	exported reference interfaces:
	exported state interfaces:
angle_position_profile         riser_motion/MotionController                         inactive
	update_rate: 1000 Hz
	is_async: False
	claimed interfaces:
	required command interfaces:
		foot_plate_pitch/position
	required state interfaces:
		foot_plate_pitch/position
		foot_plate_pitch/velocity
		foot_plate_pitch/valid
		foot_plate_pitch/reverse_limit
		foot_plate_pitch/forward_limit
		RiserSystem/read_time
	chained to interfaces:
	exported reference interfaces:
	exported state interfaces:
angle_profile                  riser_motion/MotionController                         inactive
	update_rate: 1000 Hz
	is_async: False
	claimed interfaces:
	required command interfaces:
		foot_plate_pitch/velocity
	required state interfaces:
		foot_plate_pitch/position
		foot_plate_pitch/velocity
		foot_plate_pitch/valid
		foot_plate_pitch/reverse_limit
		foot_plate_pitch/forward_limit
		RiserSystem/read_time
	chained to interfaces:
	exported reference interfaces:
	exported state interfaces:
ankle_wrench                   riser_wrench_aggregation/WrenchAggregationController  active  
	update_rate: 1000 Hz
	is_async: False
	claimed interfaces:
	required command interfaces:
	required state interfaces:
		left_force_plate/force.x
		left_force_plate/force.y
		left_force_plate/force.z
		left_force_plate/torque.x
		left_force_plate/torque.y
		left_force_plate/torque.z
		left_force_plate/valid
		right_force_plate/force.x
		right_force_plate/force.y
		right_force_plate/force.z
		right_force_plate/torque.x
		right_force_plate/torque.y
		right_force_plate/torque.z
		right_force_plate/valid
		RiserSystem/read_time
		foot_plate_pitch/position
	chained to interfaces:
	exported reference interfaces:
	exported state interfaces:
		force.x
		force.y
		force.z
		torque.x
		torque.y
		torque.z
		sample_time
		valid
		subject_mass_kg
		torque.x_before_perturbation
inverted_pendulum              riser_inverted_pendulum/InvertedPendulumController    inactive
	update_rate: 1000 Hz
	is_async: False
	claimed interfaces:
	required command interfaces:
		backboard_pitch/velocity
	required state interfaces:
		backboard_pitch/position
		backboard_pitch/velocity
		backboard_pitch/valid
		backboard_pitch/reverse_limit
		backboard_pitch/forward_limit
		ankle_wrench/torque.x
		ankle_wrench/sample_time
		ankle_wrench/valid
		ankle_wrench/subject_mass_kg
		RiserSystem/read_time
	chained to interfaces:
	exported reference interfaces:
	exported state interfaces:
ankle_wrench_state_broadcaster joint_state_broadcaster/JointStateBroadcaster         active  
	update_rate: 1000 Hz
	is_async: False
	claimed interfaces:
	required command interfaces:
	required state interfaces:
		ankle_wrench/force.x
		ankle_wrench/force.y
		ankle_wrench/force.z
		ankle_wrench/torque.x
		ankle_wrench/torque.y
		ankle_wrench/torque.z
		ankle_wrench/sample_time
		ankle_wrench/valid
	chained to interfaces:
	exported reference interfaces:
	exported state interfaces:
g5_plot                        joint_state_broadcaster/JointStateBroadcaster         active  
	update_rate: 25 Hz
	is_async: False
	claimed interfaces:
	required command interfaces:
	required state interfaces:
		backboard_pitch/position
		backboard_pitch/velocity
		backboard_pitch/effort
		backboard_pitch/reverse_limit
		backboard_pitch/forward_limit
		backboard_pitch/valid
		foot_plate_pitch/position
		foot_plate_pitch/velocity
		foot_plate_pitch/effort
		foot_plate_pitch/reverse_limit
		foot_plate_pitch/forward_limit
		foot_plate_pitch/valid
		ml_angle/position
		ml_angle/velocity
		ml_angle/effort
		ml_angle/reverse_limit
		ml_angle/forward_limit
		ml_angle/valid
		ml_angle/separation_limit
		top_motor/position
		top_motor/velocity
		top_motor/effort
		torso_motor/position
		torso_motor/velocity
		torso_motor/effort
		hip_motor/position
		hip_motor/velocity
		hip_motor/effort
		bottom_motor/position
		bottom_motor/velocity
		bottom_motor/effort
		top_motor/ready
		top_motor/feedback_valid
		top_motor/reverse_limit
		top_motor/forward_limit
		torso_motor/ready
		torso_motor/feedback_valid
		torso_motor/reverse_limit
		torso_motor/forward_limit
		hip_motor/ready
		hip_motor/feedback_valid
		hip_motor/reverse_limit
		hip_motor/forward_limit
		bottom_motor/ready
		bottom_motor/feedback_valid
		bottom_motor/reverse_limit
		bottom_motor/forward_limit
		left_force_plate/force.x
		left_force_plate/force.y
		left_force_plate/force.z
		left_force_plate/torque.x
		left_force_plate/torque.y
		left_force_plate/torque.z
		left_force_plate/valid
		right_force_plate/force.x
		right_force_plate/force.y
		right_force_plate/force.z
		right_force_plate/torque.x
		right_force_plate/torque.y
		right_force_plate/torque.z
		right_force_plate/valid
		RiserSystem/read_time
		ankle_wrench/force.x
		ankle_wrench/force.y
		ankle_wrench/force.z
		ankle_wrench/torque.x
		ankle_wrench/torque.y
		ankle_wrench/torque.z
		ankle_wrench/sample_time
		ankle_wrench/valid
		ankle_wrench/subject_mass_kg
		ankle_wrench/torque.x_before_perturbation
	chained to interfaces:
	exported reference interfaces:
	exported state interfaces:
ankle_wrench_plot_broadcaster  joint_state_broadcaster/JointStateBroadcaster         active  
	update_rate: 25 Hz
	is_async: False
	claimed interfaces:
	required command interfaces:
	required state interfaces:
		ankle_wrench/force.x
		ankle_wrench/force.y
		ankle_wrench/force.z
		ankle_wrench/torque.x
		ankle_wrench/torque.y
		ankle_wrench/torque.z
		ankle_wrench/torque.x_before_perturbation
		ankle_wrench/subject_mass_kg
		ankle_wrench/sample_time
		ankle_wrench/valid
	chained to interfaces:
	exported reference interfaces:
	exported state interfaces:
joint_state_broadcaster        joint_state_broadcaster/JointStateBroadcaster         active  
	update_rate: 1000 Hz
	is_async: False
	claimed interfaces:
	required command interfaces:
	required state interfaces:
		backboard_pitch/position
		backboard_pitch/velocity
		backboard_pitch/effort
		backboard_pitch/reverse_limit
		backboard_pitch/forward_limit
		backboard_pitch/valid
		foot_plate_pitch/position
		foot_plate_pitch/velocity
		foot_plate_pitch/effort
		foot_plate_pitch/reverse_limit
		foot_plate_pitch/forward_limit
		foot_plate_pitch/valid
		ml_angle/position
		ml_angle/velocity
		ml_angle/effort
		ml_angle/reverse_limit
		ml_angle/forward_limit
		ml_angle/valid
		ml_angle/separation_limit
		top_motor/position
		top_motor/velocity
		top_motor/effort
		torso_motor/position
		torso_motor/velocity
		torso_motor/effort
		hip_motor/position
		hip_motor/velocity
		hip_motor/effort
		bottom_motor/position
		bottom_motor/velocity
		bottom_motor/effort
		top_motor/ready
		top_motor/feedback_valid
		top_motor/reverse_limit
		top_motor/forward_limit
		torso_motor/ready
		torso_motor/feedback_valid
		torso_motor/reverse_limit
		torso_motor/forward_limit
		hip_motor/ready
		hip_motor/feedback_valid
		hip_motor/reverse_limit
		hip_motor/forward_limit
		bottom_motor/ready
		bottom_motor/feedback_valid
		bottom_motor/reverse_limit
		bottom_motor/forward_limit
		left_force_plate/force.x
		left_force_plate/force.y
		left_force_plate/force.z
		left_force_plate/torque.x
		left_force_plate/torque.y
		left_force_plate/torque.z
		left_force_plate/valid
		right_force_plate/force.x
		right_force_plate/force.y
		right_force_plate/force.z
		right_force_plate/torque.x
		right_force_plate/torque.y
		right_force_plate/torque.z
		right_force_plate/valid
		RiserSystem/read_time
		ankle_wrench/force.x
		ankle_wrench/force.y
		ankle_wrench/force.z
		ankle_wrench/torque.x
		ankle_wrench/torque.y
		ankle_wrench/torque.z
		ankle_wrench/sample_time
		ankle_wrench/valid
		ankle_wrench/subject_mass_kg
		ankle_wrench/torque.x_before_perturbation
	chained to interfaces:
	exported reference interfaces:
	exported state interfaces:
hip_position_profile           riser_motion/MotionController                         inactive
	update_rate: 1000 Hz
	is_async: False
	claimed interfaces:
	required command interfaces:
		hip_motor/position
	required state interfaces:
		hip_motor/position
		hip_motor/velocity
		hip_motor/ready
		hip_motor/reverse_limit
		hip_motor/forward_limit
		hip_motor/feedback_valid
		RiserSystem/read_time
	chained to interfaces:
	exported reference interfaces:
	exported state interfaces:
torso_position_profile         riser_motion/MotionController                         inactive
	update_rate: 1000 Hz
	is_async: False
	claimed interfaces:
	required command interfaces:
		torso_motor/position
	required state interfaces:
		torso_motor/position
		torso_motor/velocity
		torso_motor/ready
		torso_motor/reverse_limit
		torso_motor/forward_limit
		torso_motor/feedback_valid
		RiserSystem/read_time
	chained to interfaces:
	exported reference interfaces:
	exported state interfaces:
motor_profile                  riser_motion/MotionController                         inactive
	update_rate: 1000 Hz
	is_async: False
	claimed interfaces:
	required command interfaces:
		bottom_motor/velocity
	required state interfaces:
		bottom_motor/position
		bottom_motor/velocity
		bottom_motor/ready
		bottom_motor/reverse_limit
		bottom_motor/forward_limit
		bottom_motor/feedback_valid
		RiserSystem/read_time
	chained to interfaces:
	exported reference interfaces:
	exported state interfaces:
calibration_controller         riser_calibration/CalibrationController               inactive
	update_rate: 1000 Hz
	is_async: False
	claimed interfaces:
	required command interfaces:
		top_motor/velocity
		top_motor/calibration_midpoint
		top_motor/calibration_half_travel
		torso_motor/velocity
		torso_motor/calibration_midpoint
		torso_motor/calibration_half_travel
		hip_motor/velocity
		hip_motor/calibration_midpoint
		hip_motor/calibration_half_travel
		bottom_motor/velocity
		bottom_motor/calibration_midpoint
		bottom_motor/calibration_half_travel
	required state interfaces:
		top_motor/velocity
		top_motor/position
		top_motor/reverse_limit
		top_motor/forward_limit
		top_motor/ready
		top_motor/feedback_valid
		torso_motor/velocity
		torso_motor/position
		torso_motor/reverse_limit
		torso_motor/forward_limit
		torso_motor/ready
		torso_motor/feedback_valid
		hip_motor/velocity
		hip_motor/position
		hip_motor/reverse_limit
		hip_motor/forward_limit
		hip_motor/ready
		hip_motor/feedback_valid
		bottom_motor/velocity
		bottom_motor/position
		bottom_motor/reverse_limit
		bottom_motor/forward_limit
		bottom_motor/ready
		bottom_motor/feedback_valid
	chained to interfaces:
	exported reference interfaces:
	exported state interfaces:
ml_profile                     riser_motion/MotionController                         inactive
	update_rate: 1000 Hz
	is_async: False
	claimed interfaces:
	required command interfaces:
		ml_angle/velocity
	required state interfaces:
		ml_angle/position
		ml_angle/velocity
		ml_angle/valid
		ml_angle/reverse_limit
		ml_angle/forward_limit
		RiserSystem/read_time
	chained to interfaces:
	exported reference interfaces:
	exported state interfaces:
hip_profile                    riser_motion/MotionController                         inactive
	update_rate: 1000 Hz
	is_async: False
	claimed interfaces:
	required command interfaces:
		hip_motor/velocity
	required state interfaces:
		hip_motor/position
		hip_motor/velocity
		hip_motor/ready
		hip_motor/reverse_limit
		hip_motor/forward_limit
		hip_motor/feedback_valid
		RiserSystem/read_time
	chained to interfaces:
	exported reference interfaces:
	exported state interfaces:
motor_position_profile         riser_motion/MotionController                         inactive
	update_rate: 1000 Hz
	is_async: False
	claimed interfaces:
	required command interfaces:
		bottom_motor/position
	required state interfaces:
		bottom_motor/position
		bottom_motor/velocity
		bottom_motor/ready
		bottom_motor/reverse_limit
		bottom_motor/forward_limit
		bottom_motor/feedback_valid
		RiserSystem/read_time
	chained to interfaces:
	exported reference interfaces:
	exported state interfaces:
backboard_position_profile     riser_motion/MotionController                         inactive
	update_rate: 1000 Hz
	is_async: False
	claimed interfaces:
	required command interfaces:
		backboard_pitch/position
	required state interfaces:
		backboard_pitch/position
		backboard_pitch/velocity
		backboard_pitch/valid
		backboard_pitch/reverse_limit
		backboard_pitch/forward_limit
		RiserSystem/read_time
	chained to interfaces:
	exported reference interfaces:
	exported state interfaces:
torso_profile                  riser_motion/MotionController                         inactive
	update_rate: 1000 Hz
	is_async: False
	claimed interfaces:
	required command interfaces:
		torso_motor/velocity
	required state interfaces:
		torso_motor/position
		torso_motor/velocity
		torso_motor/ready
		torso_motor/reverse_limit
		torso_motor/forward_limit
		torso_motor/feedback_valid
		RiserSystem/read_time
	chained to interfaces:
	exported reference interfaces:
	exported state interfaces:
top_profile                    riser_motion/MotionController                         inactive
	update_rate: 1000 Hz
	is_async: False
	claimed interfaces:
	required command interfaces:
		top_motor/velocity
	required state interfaces:
		top_motor/position
		top_motor/velocity
		top_motor/ready
		top_motor/reverse_limit
		top_motor/forward_limit
		top_motor/feedback_valid
		RiserSystem/read_time
	chained to interfaces:
	exported reference interfaces:
	exported state interfaces:
top_position_profile           riser_motion/MotionController                         inactive
	update_rate: 1000 Hz
	is_async: False
	claimed interfaces:
	required command interfaces:
		top_motor/position
	required state interfaces:
		top_motor/position
		top_motor/velocity
		top_motor/ready
		top_motor/reverse_limit
		top_motor/forward_limit
		top_motor/feedback_valid
		RiserSystem/read_time
	chained to interfaces:
	exported reference interfaces:
	exported state interfaces:
```

`ros2 topic echo --once /g5_plot/dynamic_joint_states` (exit 0)

```text
header:
  stamp:
    sec: 10
    nanosec: 174000000
  frame_id: base_link
joint_names:
- foot_plate_pitch
- ml_angle
- top_motor
- torso_motor
- hip_motor
- backboard_pitch
- bottom_motor
- left_force_plate
- right_force_plate
- RiserSystem
interface_values:
- interface_names:
  - position
  - velocity
  - reverse_limit
  - forward_limit
  - effort
  - valid
  values:
  - -0.001724995729714681
  - -5.013974535575868e-17
  - 0.0
  - 0.0
  - 91.82983430338466
  - 0.0
- interface_names:
  - position
  - velocity
  - reverse_limit
  - forward_limit
  - effort
  - valid
  - separation_limit
  values:
  - 0.0
  - 0.0
  - 0.0
  - 0.0
  - 0.0
  - 0.0
  - 0.0
- interface_names:
  - position
  - velocity
  - effort
  - feedback_valid
  - reverse_limit
  - ready
  - forward_limit
  values:
  - 0.0010060920297823017
  - 3.700167066942251e-17
  - -398.8631564860271
  - 1.0
  - 0.0
  - 2.0
  - 0.0
- interface_names:
  - position
  - velocity
  - effort
  - feedback_valid
  - reverse_limit
  - ready
  - forward_limit
  values:
  - 0.0
  - -0.0
  - -0.0
  - 1.0
  - 0.0
  - 2.0
  - 0.0
- interface_names:
  - position
  - velocity
  - effort
  - feedback_valid
  - reverse_limit
  - ready
  - forward_limit
  values:
  - 0.0
  - -0.0
  - -0.0
  - 1.0
  - 0.0
  - 2.0
  - 0.0
- interface_names:
  - position
  - velocity
  - reverse_limit
  - forward_limit
  - effort
  - valid
  values:
  - -0.0006570966712133014
  - -2.4168387297060676e-17
  - 0.0
  - 0.0
  - 610.6573424639396
  - 0.0
- interface_names:
  - position
  - velocity
  - effort
  - feedback_valid
  - reverse_limit
  - ready
  - forward_limit
  values:
  - -0.0006380196468842303
  - -1.8539233455260233e-17
  - 248.35571110017017
  - 1.0
  - 0.0
  - 2.0
  - 0.0
- interface_names:
  - force.y
  - force.z
  - torque.x
  - torque.y
  - torque.z
  - force.x
  - valid
  values:
  - -0.4978963312629089
  - -288.63598259265586
  - 0.17161663401324875
  - -0.01808123052091528
  - 3.1190076373075586e-05
  - 0.0
  - 1.0
- interface_names:
  - force.y
  - force.z
  - torque.x
  - torque.y
  - torque.z
  - force.x
  - valid
  values:
  - -0.4978963312629089
  - -288.63598259265586
  - 0.17161663401324875
  - -0.01808123052091528
  - 3.1190076373075586e-05
  - 0.0
  - 1.0
- interface_names:
  - read_time
  values:
  - 10.175
---
```

`ros2 topic info -v /controller_manager/activity` (exit 0)

```text
Type: controller_manager_msgs/msg/ControllerManagerActivity

Publisher count: 1

Node name: controller_manager
Node namespace: /
Topic type: controller_manager_msgs/msg/ControllerManagerActivity
Topic type hash: RIHS01_35b7de5d611b6780e89732de325f2f765eacdb8a7adfe5821a27af4a03a7c244
Endpoint type: PUBLISHER
GID: 01.0f.6a.08.6b.3a.20.1f.00.00.00.00.00.00.2b.03
QoS profile:
  Reliability: RELIABLE
  History (Depth): UNKNOWN
  Durability: TRANSIENT_LOCAL
  Lifespan: Infinite
  Deadline: Infinite
  Liveliness: AUTOMATIC
  Liveliness lease duration: Infinite

Subscription count: 0
```

`ros2 topic echo --once --qos-durability transient_local /controller_manager/activity` (exit timeout)

No output captured.

`ros2 service list` (exit 0)

```text
/ankle_wrench/describe_parameters
/ankle_wrench/get_logger_levels
/ankle_wrench/get_parameter_types
/ankle_wrench/get_parameters
/ankle_wrench/get_type_description
/ankle_wrench/list_parameters
/ankle_wrench/measure_mass
/ankle_wrench/play_perturbation
/ankle_wrench/set_logger_levels
/ankle_wrench/set_multisine
/ankle_wrench/set_parameters
/ankle_wrench/set_parameters_atomically
/ankle_wrench/tare
/ankle_wrench_plot_broadcaster/describe_parameters
/ankle_wrench_plot_broadcaster/get_logger_levels
/ankle_wrench_plot_broadcaster/get_parameter_types
/ankle_wrench_plot_broadcaster/get_parameters
/ankle_wrench_plot_broadcaster/get_type_description
/ankle_wrench_plot_broadcaster/list_parameters
/ankle_wrench_plot_broadcaster/set_logger_levels
/ankle_wrench_plot_broadcaster/set_parameters
/ankle_wrench_plot_broadcaster/set_parameters_atomically
/ankle_wrench_state_broadcaster/describe_parameters
/ankle_wrench_state_broadcaster/get_logger_levels
/ankle_wrench_state_broadcaster/get_parameter_types
/ankle_wrench_state_broadcaster/get_parameters
/ankle_wrench_state_broadcaster/get_type_description
/ankle_wrench_state_broadcaster/list_parameters
/ankle_wrench_state_broadcaster/set_logger_levels
/ankle_wrench_state_broadcaster/set_parameters
/ankle_wrench_state_broadcaster/set_parameters_atomically
/calibration_controller/describe_parameters
/calibration_controller/get_logger_levels
/calibration_controller/get_parameter_types
/calibration_controller/get_parameters
/calibration_controller/get_type_description
/calibration_controller/list_parameters
/calibration_controller/set_logger_levels
/calibration_controller/set_parameters
/calibration_controller/set_parameters_atomically
/inverted_pendulum/activate_pendulum
/inverted_pendulum/describe_parameters
/inverted_pendulum/get_logger_levels
/inverted_pendulum/get_parameter_types
/inverted_pendulum/get_parameters
/inverted_pendulum/get_type_description
/inverted_pendulum/list_parameters
/inverted_pendulum/return_to_vertical
/inverted_pendulum/set_logger_levels
/inverted_pendulum/set_parameters
/inverted_pendulum/set_parameters_atomically
```

`ros2 param get /inverted_pendulum mode` (exit 0)

```text
String value is: backboard
```

`ros2 param get /inverted_pendulum hard_lower_angle_rad` (exit 0)

```text
Double value is: -0.18
```

`ros2 param get /inverted_pendulum hard_upper_angle_rad` (exit 0)

```text
Double value is: 0.18
```

`ros2 param list /calibration_controller` (exit 0)

```text
is_async
  max_travel_m
  max_velocity_m_s
  qos_overrides./clock.subscription.depth
  qos_overrides./clock.subscription.durability
  qos_overrides./clock.subscription.history
  qos_overrides./clock.subscription.reliability
  result.bottom_motor.negative_travel_m
  result.bottom_motor.positive_travel_m
  result.bottom_motor.valid
  result.hip_motor.negative_travel_m
  result.hip_motor.positive_travel_m
  result.hip_motor.valid
  result.top_motor.negative_travel_m
  result.top_motor.positive_travel_m
  result.top_motor.valid
  result.torso_motor.negative_travel_m
  result.torso_motor.positive_travel_m
  result.torso_motor.valid
  speed_m_s
  start_type_description_service
  thread_priority
  update_rate
  use_sim_time
```

`ros2 topic list` (exit 0)

```text
/angle_position_profile/jog_heartbeat
/angle_position_profile/transition_event
/angle_profile/jog_heartbeat
/angle_profile/transition_event
/ankle_wrench/transition_event
/ankle_wrench_plot_broadcaster/dynamic_joint_states
/ankle_wrench_plot_broadcaster/joint_states
/ankle_wrench_plot_broadcaster/transition_event
/ankle_wrench_state_broadcaster/dynamic_joint_states
/ankle_wrench_state_broadcaster/joint_states
/ankle_wrench_state_broadcaster/transition_event
/backboard_position_profile/jog_heartbeat
/backboard_position_profile/transition_event
/backboard_profile/jog_heartbeat
/backboard_profile/transition_event
/calibration_controller/transition_event
/clock
/controller_manager/activity
/controller_manager/introspection_data/full
/controller_manager/introspection_data/names
/controller_manager/introspection_data/values
/controller_manager/statistics/full
/controller_manager/statistics/names
/controller_manager/statistics/values
/diagnostics
/dynamic_joint_states
/g5_plot/dynamic_joint_states
/g5_plot/joint_states
/g5_plot/transition_event
/hip_position_profile/jog_heartbeat
/hip_position_profile/transition_event
/hip_profile/jog_heartbeat
/hip_profile/transition_event
/inverted_pendulum/transition_event
/joint_state_broadcaster/transition_event
/joint_states
/ml_position_profile/jog_heartbeat
/ml_position_profile/transition_event
/ml_profile/jog_heartbeat
/ml_profile/transition_event
/motor_position_profile/jog_heartbeat
/motor_position_profile/transition_event
/motor_profile/jog_heartbeat
/motor_profile/transition_event
/parameter_events
/riser/force_plates/left/raw
/riser/force_plates/left/wrench
/riser/force_plates/right/raw
/riser/force_plates/right/wrench
/riser/physical_joint_states
/riser/plot/ankle_before_perturbation
/riser/plot/ankle_exported
/robot_description
/rosout
/subject_simulation/wrench_input
/tf
/tf_static
/top_position_profile/jog_heartbeat
/top_position_profile/transition_event
/top_profile/jog_heartbeat
/top_profile/transition_event
/torso_position_profile/jog_heartbeat
/torso_position_profile/transition_event
/torso_profile/jog_heartbeat
/torso_profile/transition_event
```

## Mock bench graph

Launch: `ros2 launch riser_bringup ethercat.launch.py drive_backend:=mock`

Readiness query exit: 0. Launch shutdown exit: 0.

`ros2 control list_controllers -v` (exit 0)

```text
[INFO] [1796604628.409595448] [_ros2cli_15341]: waiting for service /controller_manager/list_controllers to become available...
g5_plot                 joint_state_broadcaster/JointStateBroadcaster  active
	update_rate: 25 Hz
	is_async: False
	claimed interfaces:
	required command interfaces:
	required state interfaces:
		bottom_motor/brake_output_feedback
		bottom_motor/brake_release_request
		bottom_motor/host_fault
		bottom_motor/physical_brake
		bottom_motor/ready
		bottom_motor/digital_inputs
		bottom_motor/statusword
		bottom_motor/forward_limit
		bottom_motor/position
		bottom_motor/discovered
		bottom_motor/reverse_limit
		bottom_motor/velocity
		bottom_motor/feedback_valid
		bottom_motor/torque_nm
		bottom_motor/torque_raw
		bottom_motor/controlword
		bottom_motor/operating_mode
		bottom_motor/fault_code
		top_excluded/discovered
		torso_excluded/discovered
		hip_excluded/discovered
	chained to interfaces:
	exported reference interfaces:
	exported state interfaces:
joint_state_broadcaster joint_state_broadcaster/JointStateBroadcaster  active
	update_rate: 1000 Hz
	is_async: False
	claimed interfaces:
	required command interfaces:
	required state interfaces:
		bottom_motor/brake_output_feedback
		bottom_motor/brake_release_request
		bottom_motor/host_fault
		bottom_motor/physical_brake
		bottom_motor/ready
		bottom_motor/digital_inputs
		bottom_motor/statusword
		bottom_motor/forward_limit
		bottom_motor/position
		bottom_motor/discovered
		bottom_motor/reverse_limit
		bottom_motor/velocity
		bottom_motor/feedback_valid
		bottom_motor/torque_nm
		bottom_motor/torque_raw
		bottom_motor/controlword
		bottom_motor/operating_mode
		bottom_motor/fault_code
		top_excluded/discovered
		torso_excluded/discovered
		hip_excluded/discovered
	chained to interfaces:
	exported reference interfaces:
	exported state interfaces:
```

`ros2 topic echo --once /g5_plot/dynamic_joint_states` (exit 0)

```text
header:
  stamp:
    sec: 1796604633
    nanosec: 201595263
  frame_id: base_link
joint_names:
- bottom_motor
- top_excluded
- torso_excluded
- hip_excluded
interface_values:
- interface_names:
  - brake_release_request
  - brake_output_feedback
  - host_fault
  - physical_brake
  - ready
  - controlword
  - operating_mode
  - feedback_valid
  - torque_nm
  - velocity
  - torque_raw
  - reverse_limit
  - discovered
  - position
  - fault_code
  - forward_limit
  - statusword
  - digital_inputs
  values:
  - 0.0
  - -1.0
  - 0.0
  - -1.0
  - 2.0
  - 0.0
  - 0.0
  - 1.0
  - 0.0
  - 0.0
  - 0.0
  - 0.0
  - 1.0
  - 0.0
  - 0.0
  - 0.0
  - 0.0
  - 0.0
- interface_names:
  - discovered
  values:
  - 0.0
- interface_names:
  - discovered
  values:
  - 0.0
- interface_names:
  - discovered
  values:
  - 0.0
---
```

`ros2 topic echo --once --full-length --qos-durability transient_local /robot_description` (exit timeout)

No output captured.

## Retry observations

### gazebo

- `foot_plate_pitch`: position, velocity, reverse_limit, forward_limit, effort, valid
- `ml_angle`: position, velocity, reverse_limit, forward_limit, effort, valid, separation_limit
- `top_motor`: position, velocity, effort, feedback_valid, reverse_limit, ready, forward_limit
- `torso_motor`: position, velocity, effort, feedback_valid, reverse_limit, ready, forward_limit
- `hip_motor`: position, velocity, effort, feedback_valid, reverse_limit, ready, forward_limit
- `backboard_pitch`: position, velocity, reverse_limit, forward_limit, effort, valid
- `bottom_motor`: position, velocity, effort, feedback_valid, reverse_limit, ready, forward_limit
- `left_force_plate`: force.y, force.z, torque.x, torque.y, torque.z, force.x, valid
- `right_force_plate`: force.y, force.z, torque.x, torque.y, torque.z, force.x, valid
- `RiserSystem`: read_time

### mock

- `bottom_motor`: brake_release_request, brake_output_feedback, host_fault, physical_brake, ready, controlword, operating_mode, feedback_valid, torque_nm, velocity, torque_raw, reverse_limit, discovered, position, fault_code, forward_limit, statusword, digital_inputs
- `top_excluded`: discovered
- `torso_excluded`: discovered
- `hip_excluded`: discovered

Mock robot_description parameter commissioning_disabled values: ['1']. The topic query still timed out. Both retries stopped cleanly.

## Assumption verdicts

A3: publisher QoS confirmed as RELIABLE and TRANSIENT_LOCAL. Message delivery and update-error lifecycle events remain unverified after repeated timeouts.

A4: REFUTED for ankle-wrench data on g5_plot. Angle joints expose position, velocity, and valid, but the captured message contains no ankle_wrench entry.

## Plan deltas

1. Resolve ankle-wrench telemetry from its separate broadcaster.
2. Use the configured axes for mock readiness. Stock mock output contains bottom_motor and excluded markers for the other three axes.
3. The robot-description parameter provides a read-only fallback when the topic is unavailable.

## Verification disposition

The user authorized proceeding without outstanding verification. A3 message delivery and update-error transitions remain unverified. Later plans must retain polling as a fallback. Mock commissioning inhibit was observed via the parameter service; the description topic did not deliver a sample.
