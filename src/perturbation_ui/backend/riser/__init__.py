"""Qt-free orchestration of the unmodified riser-control-main stack.

rclpy is imported lazily only in `ros_port.py`; nothing in this package may run
inside a ros2_control update loop.
"""
