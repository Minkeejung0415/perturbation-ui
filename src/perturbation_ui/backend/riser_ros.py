"""Optional read-only RISER adapter. ROS runs on a worker, never the Qt thread."""
from dataclasses import replace
import math
import threading
import time

from .robot_interface import RobotSnapshot


class RiserRosMonitor:
    def __init__(self):
        self._lock = threading.Lock()
        self._state = RobotSnapshot()
        self._stop = threading.Event()
        self._thread = None

    def snapshot(self):
        with self._lock:
            return self._state

    def _set(self, **values):
        with self._lock:
            self._state = replace(self._state, **values)

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        with self._lock:
            self._state = RobotSnapshot(status="Connecting to ROS 2…")
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
        self._set(status="Disconnected", controllers=(), positions=(), wrench=())

    def _run(self):
        node = executor = context = None
        try:
            import rclpy
            from rclpy.context import Context
            from rclpy.executors import SingleThreadedExecutor
            from rclpy.qos import qos_profile_sensor_data
            from sensor_msgs.msg import JointState
            from control_msgs.msg import DynamicJointState
            from controller_manager_msgs.srv import ListControllers

            context = Context()
            rclpy.init(args=[], context=context)
            node = rclpy.create_node("expmaster_riser_monitor", context=context)
            executor = SingleThreadedExecutor(context=context)
            executor.add_node(node)
            seen = {"joints": 0.0, "wrench": 0.0, "controllers": 0.0}

            def joints(msg):
                wanted = {"backboard_pitch", "foot_plate_pitch", "ml_angle"}
                values = tuple((n, float(v)) for n, v in zip(msg.name, msg.position)
                               if n in wanted and math.isfinite(v))
                if len(values) == 3:
                    seen["joints"] = time.monotonic()
                    self._set(positions=values)

            def wrench(msg):
                for name, interfaces in zip(msg.joint_names, msg.interface_values):
                    if name != "ankle_wrench":
                        continue
                    values = dict(zip(interfaces.interface_names, interfaces.values))
                    keys = ("force.x", "force.y", "force.z", "torque.x", "torque.y", "torque.z")
                    if values.get("valid", 0) > 0 and all(math.isfinite(values.get(k, math.nan)) for k in keys):
                        seen["wrench"] = time.monotonic()
                        self._set(wrench=tuple(float(values[k]) for k in keys))
                    else:
                        self._set(wrench=())

            node.create_subscription(JointState, "/joint_states", joints, qos_profile_sensor_data)
            node.create_subscription(DynamicJointState,
                "/ankle_wrench_state_broadcaster/dynamic_joint_states", wrench, qos_profile_sensor_data)
            client = node.create_client(ListControllers, "/controller_manager/list_controllers")
            future = None
            requested = 0.0
            while not self._stop.is_set():
                executor.spin_once(timeout_sec=0.05)
                now = time.monotonic()
                if future is not None and future.done():
                    response = future.result()
                    self._set(controllers=tuple((c.name, c.state) for c in response.controller))
                    seen["controllers"] = now
                    future = None
                if future is not None and now - requested > 3:
                    client.remove_pending_request(future)
                    future.cancel()
                    future = None
                if future is None and now - requested >= 1 and client.service_is_ready():
                    future = client.call_async(ListControllers.Request())
                    requested = now
                stale = [key for key, stamp in seen.items() if now - stamp > 3]
                updates = {"status": "Connected — read-only" if not stale else "Waiting/stale: " + ", ".join(stale)}
                if "joints" in stale:
                    updates["positions"] = ()
                if "wrench" in stale:
                    updates["wrench"] = ()
                if "controllers" in stale:
                    updates["controllers"] = ()
                self._set(**updates)
        except ImportError as exc:
            self._set(status=f"ROS unavailable: {exc}. Run this UI in sourced Ubuntu/Jazzy.")
        except Exception as exc:
            self._set(status=f"ROS connection error: {exc}", controllers=(), positions=(), wrench=())
        finally:
            if executor:
                executor.shutdown(timeout_sec=1)
            if node:
                node.destroy_node()
            if context and context.ok():
                context.shutdown()
