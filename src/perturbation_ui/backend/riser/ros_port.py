"""Private-context ROS adapter. ROS imports occur only when connecting."""
from collections import deque
import json
import math
import os
import threading
import time

from .ports import CallResult, ControllerInfo, JointSample, LogEvent, ParamResult, RiserError
from .ports import ControllerActivity, TelemetryFrame, TrialMarkerError
from .settings import (
    ACTIVITY_TOPIC, ANKLE_WRENCH, G5_PLOT_TOPIC, ROBOT_DESCRIPTION_TOPIC,
    TRIAL_EVENT_TOPIC, WRENCH_PLOT_TOPIC,
)


def frame_from_dynamic_joint_state(msg, received_s):
    return TelemetryFrame({
        name: dict(zip(interfaces.interface_names, interfaces.values))
        for name, interfaces in zip(msg.joint_names, msg.interface_values)
    }, received_s)


def controller_info_from_state(state):
    return ControllerInfo(
        state.name, state.state, getattr(state, "type", ""),
        tuple(getattr(state, "claimed_interfaces", ())),
        tuple(getattr(state, "required_state_interfaces", ())),
    )


def activity_from_message(msg, received_s):
    return tuple(ControllerActivity(item.name, item.state.label, received_s)
                 for item in msg.controllers)



def parameter_value_fields(value):
    if isinstance(value, bool):
        return "bool", value
    if isinstance(value, int):
        return "integer", value
    if isinstance(value, float) and math.isfinite(value):
        return "double", value
    if isinstance(value, str):
        return "string", value
    raise RiserError(f"unsupported scalar ROS parameter: {value!r}")


# Measured by tests/test_riser_ros_env.py::test_discovery_range_is_reread_per_context.
DISCOVERY_RANGE_PER_CONTEXT = True
_ROS_IDENTITY_KEYS = ("ROS_DOMAIN_ID", "ROS_AUTOMATIC_DISCOVERY_RANGE")


def export_ros_identity(env, target=None):
    """Copy the domain id and discovery range into the process env before rclpy.init."""
    target = os.environ if target is None else target
    for key in _ROS_IDENTITY_KEYS:
        if key in env:
            target[key] = env[key]


class RclpyRosPort:
    def __init__(self):
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._logs = deque(maxlen=2000)
        self._joints, self._clients = {}, {}
        self._sim = None
        self._node = self._context = self._executor = self._thread = None
        self._failure = None
        self._time_mode = "sim"
        self._telemetry = self._wrench = self._description = self._polled = None
        self._activity = deque(maxlen=200)
        self._poll_future = None
        self._poll_sent = 0.0
        self._range_used = None

    def check_range_change(self, env):
        new = env.get("ROS_AUTOMATIC_DISCOVERY_RANGE")
        old = self._range_used
        if DISCOVERY_RANGE_PER_CONTEXT or old is None or new is None or new == old:
            return
        raise RiserError(f"The ROS network setting changed from {old} to {new}. "
                         "Close and reopen ExpMaster to apply it.")

    def connect(self, env):
        if self.is_connected():
            return
        self.check_range_change(env)
        try:
            import rclpy
            from rclpy.context import Context
            from rclpy.duration import Duration as RclpyDuration
            from rclpy.executors import SingleThreadedExecutor
            from rclpy.qos import QoSProfile, ReliabilityPolicy, DurabilityPolicy, qos_profile_sensor_data
            from rclpy.parameter import Parameter as NodeParameter
            from rosgraph_msgs.msg import Clock
            from sensor_msgs.msg import JointState
            from rcl_interfaces.msg import Log, Parameter, ParameterValue
            from rcl_interfaces.srv import SetParameters, GetParameters, SetParametersAtomically
            from control_msgs.msg import DynamicJointState
            from controller_manager_msgs.msg import ControllerManagerActivity
            from controller_manager_msgs.srv import ListControllers, SwitchController, ConfigureController
            from std_srvs.srv import Trigger, SetBool
            from std_msgs.msg import String
            from builtin_interfaces.msg import Duration
        except ImportError as exc:
            raise RiserError(f"ROS 2 is not available: {exc}. Run inside sourced WSL/Jazzy.") from exc
        self._types = dict(Parameter=Parameter, ParameterValue=ParameterValue, SetParameters=SetParameters,
            SetParametersAtomically=SetParametersAtomically,
            GetParameters=GetParameters, ListControllers=ListControllers, SwitchController=SwitchController,
            ConfigureController=ConfigureController, Trigger=Trigger, SetBool=SetBool, String=String, Duration=Duration, RclpyDuration=RclpyDuration)
        self._stop.clear()
        self._failure = None
        try:
            self._context = Context()
            export_ros_identity(env)
            kwargs = {"domain_id": int(env["ROS_DOMAIN_ID"])} if "ROS_DOMAIN_ID" in env else {}
            rclpy.init(args=[], context=self._context, **kwargs)
            self._range_used = env.get("ROS_AUTOMATIC_DISCOVERY_RANGE", self._range_used)
            self._node = rclpy.create_node("expmaster_riser_session", context=self._context,
                parameter_overrides=[NodeParameter("use_sim_time", value=False)])
            reliable = QoSProfile(depth=1000, reliability=ReliabilityPolicy.RELIABLE,
                durability=DurabilityPolicy.TRANSIENT_LOCAL)
            self._node.create_subscription(Clock, "/clock", self._clock, qos_profile_sensor_data)
            self._node.create_subscription(Log, "/rosout", self._log, reliable)
            self._node.create_subscription(JointState, "/riser/physical_joint_states", self._joint, qos_profile_sensor_data)
            latched = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE,
                                 durability=DurabilityPolicy.TRANSIENT_LOCAL)
            self._node.create_subscription(DynamicJointState, G5_PLOT_TOPIC,
                                           self._dev_telemetry, qos_profile_sensor_data)
            self._node.create_subscription(DynamicJointState, WRENCH_PLOT_TOPIC,
                                           self._dev_wrench, qos_profile_sensor_data)
            self._node.create_subscription(ControllerManagerActivity, ACTIVITY_TOPIC,
                                           self._dev_activity, latched)
            self._node.create_subscription(String, ROBOT_DESCRIPTION_TOPIC,
                                           self._dev_description, latched)
            self._node.create_timer(1.0, self._poll_controllers)
            marker_qos = QoSProfile(depth=10, reliability=ReliabilityPolicy.RELIABLE,
                durability=DurabilityPolicy.VOLATILE)
            self._publisher = self._node.create_publisher(String, TRIAL_EVENT_TOPIC, marker_qos)
            self._executor = SingleThreadedExecutor(context=self._context)
            self._executor.add_node(self._node)
            self._thread = threading.Thread(target=self._spin, name="riser-ros-spin", daemon=True)
            self._thread.start()
        except Exception as exc:
            self.close()
            raise RiserError(f"ROS connection failed: {exc}") from exc

    def set_time_mode(self, mode):
        if mode not in {"sim", "wall"}:
            raise ValueError(f"Unknown RISER time mode: {mode}")
        with self._lock:
            self._time_mode = mode

    def now_s(self):
        with self._lock:
            return self._sim if self._time_mode == "sim" else time.time()

    def _dev_telemetry(self, msg):
        with self._lock:
            self._telemetry = frame_from_dynamic_joint_state(msg, time.monotonic())

    def _dev_wrench(self, msg):
        with self._lock:
            self._wrench = frame_from_dynamic_joint_state(msg, time.monotonic())

    def _dev_activity(self, msg):
        with self._lock:
            self._activity.extend(activity_from_message(msg, time.monotonic()))

    def _dev_description(self, msg):
        with self._lock:
            self._description = msg.data

    def telemetry(self):
        with self._lock:
            frame = self._telemetry
            if frame is None:
                return None
            merged = {name: dict(values) for name, values in frame.interfaces.items()}
            wrench = self._wrench
            if wrench is not None and 0 <= time.monotonic() - wrench.received_s <= 1.0:
                values = wrench.interfaces.get(ANKLE_WRENCH)
                if values is not None:
                    merged[ANKLE_WRENCH] = dict(values)
            return TelemetryFrame(merged, frame.received_s)

    def drain_activity(self):
        with self._lock:
            events = tuple(self._activity)
            self._activity.clear()
            return events

    def cached_controllers(self):
        with self._lock:
            return self._polled

    def robot_description(self):
        with self._lock:
            return self._description

    def _poll_controllers(self):
        with self._lock:
            if not self.is_connected():
                return
            stamp = time.monotonic()
            client = self._client("ListControllers", "/controller_manager/list_controllers")
            if self._poll_future is not None:
                if stamp - self._poll_sent < 2:
                    return
                pending, self._poll_future = self._poll_future, None
                client.remove_pending_request(pending)
                pending.cancel()
            if not client.service_is_ready():
                return
            self._poll_sent = stamp
            self._poll_future = client.call_async(self._types["ListControllers"].Request())
            self._poll_future.add_done_callback(lambda future: self._finish_poll(future, stamp))

    def _finish_poll(self, future, stamp):
        with self._lock:
            if future is not self._poll_future:
                return
            self._poll_future = None
            try:
                response = future.result()
            except Exception:
                return
            if response is not None:
                self._polled = tuple(controller_info_from_state(c) for c in response.controller), stamp

    def _spin(self):
        try:
            while not self._stop.is_set() and self._context.ok():
                self._executor.spin_once(timeout_sec=.05)
        except Exception as exc:
            with self._lock:
                self._failure = str(exc)
            self._stop.set()

    def _clock(self, message):
        with self._lock:
            self._sim = message.clock.sec + message.clock.nanosec * 1e-9

    def _log(self, message):
        with self._lock:
            self._logs.append(LogEvent(message.name, message.level, message.msg, self._sim))

    def _joint(self, message):
        stamp = message.header.stamp.sec + message.header.stamp.nanosec * 1e-9
        with self._lock:
            self._joints = {name: JointSample(message.position[i],
                message.velocity[i] if i < len(message.velocity) else float("nan"), stamp)
                for i, name in enumerate(message.name) if i < len(message.position)}

    def is_connected(self):
        return self._node is not None and not self._stop.is_set()

    def sim_time_s(self):
        with self._lock:
            return self._sim

    def physical_joint(self, name):
        with self._lock:
            return self._joints.get(name)

    def drain_logs(self):
        with self._lock:
            logs = tuple(self._logs)
            self._logs.clear()
            return logs

    def _client(self, kind, name):
        with self._lock:
            if not self.is_connected():
                raise RiserError("ROS is disconnected" + (f": {self._failure}" if self._failure else ""))
            if name not in self._clients:
                self._clients[name] = self._node.create_client(self._types[kind], name)
            return self._clients[name]

    def controller_manager_available(self):
        if not self.is_connected():
            return False
        return self._client("ListControllers", "/controller_manager/list_controllers").service_is_ready()

    def _call(self, kind, name, request, timeout_s):
        client = self._client(kind, name)
        deadline = time.monotonic() + timeout_s
        while not client.service_is_ready():
            if time.monotonic() >= deadline:
                raise RiserError(f"service {name} not available")
            if self._stop.wait(.02):
                raise RiserError("ROS connection closed")
        future = client.call_async(request)
        done = threading.Event()
        future.add_done_callback(lambda _: done.set())
        while not done.wait(max(0, min(.05, deadline - time.monotonic()))):
            if time.monotonic() >= deadline or self._stop.is_set():
                client.remove_pending_request(future)
                future.cancel()
                raise RiserError(f"{name} timed out after {timeout_s:g} s")
        try:
            response = future.result()
        except Exception as exc:
            raise RiserError(f"{name}: {exc}") from exc
        if response is None:
            raise RiserError(f"{name}: empty response")
        return response

    def list_controllers(self, timeout_s):
        response = self._call("ListControllers", "/controller_manager/list_controllers",
            self._types["ListControllers"].Request(), timeout_s)
        return tuple(controller_info_from_state(c) for c in response.controller)

    def switch_controllers(self, activate, deactivate, timeout_s):
        request = self._types["SwitchController"].Request()
        request.activate_controllers, request.deactivate_controllers = list(activate), list(deactivate)
        request.strictness = request.STRICT
        request.activate_asap = False
        request.timeout = self._types["Duration"](sec=10)
        response = self._call("SwitchController", "/controller_manager/switch_controller", request, timeout_s)
        return CallResult(response.ok, getattr(response, "message", ""))

    def configure_controller(self, name, timeout_s):
        request = self._types["ConfigureController"].Request()
        request.name = name
        response = self._call("ConfigureController", "/controller_manager/configure_controller", request, timeout_s)
        return CallResult(response.ok, getattr(response, "message", ""))

    def set_parameters(self, node, values, timeout_s):
        request = self._types["SetParameters"].Request()
        numbers = {"bool": 1, "integer": 2, "double": 3, "string": 4}
        for name, value in values.items():
            kind, scalar = parameter_value_fields(value)
            pv = self._types["ParameterValue"](type=numbers[kind], **{kind + "_value": scalar})
            request.parameters.append(self._types["Parameter"](name=name, value=pv))
        response = self._call("SetParameters", f"/{node.strip('/')}/set_parameters", request, timeout_s)
        if len(response.results) != len(values):
            raise RiserError(f"{node}: parameter result count mismatch")
        return tuple(ParamResult(name, result.successful, result.reason)
            for name, result in zip(values, response.results))

    def set_parameters_atomically(self, node, values, timeout_s):
        request = self._types["SetParametersAtomically"].Request()
        numbers = {"bool": 1, "integer": 2, "double": 3, "string": 4}
        for name, value in values.items():
            kind, scalar = parameter_value_fields(value)
            pv = self._types["ParameterValue"](type=numbers[kind], **{kind + "_value": scalar})
            request.parameters.append(self._types["Parameter"](name=name, value=pv))
        response = self._call("SetParametersAtomically", f"/{node.strip('/')}/set_parameters_atomically",
                              request, timeout_s)
        return CallResult(response.result.successful, response.result.reason)

    def get_parameters(self, node, names, timeout_s):
        request = self._types["GetParameters"].Request()
        request.names = list(names)
        response = self._call("GetParameters", f"/{node.strip('/')}/get_parameters", request, timeout_s)
        if len(response.values) != len(names):
            raise RiserError(f"{node}: parameter value count mismatch")
        fields = {1: "bool_value", 2: "integer_value", 3: "double_value", 4: "string_value"}
        return {name: getattr(value, fields[value.type]) if value.type in fields else None
            for name, value in zip(names, response.values)}

    def call_trigger(self, service, timeout_s):
        response = self._call("Trigger", service, self._types["Trigger"].Request(), timeout_s)
        return CallResult(response.success, response.message)

    def call_set_bool(self, service, data, timeout_s):
        request = self._types["SetBool"].Request()
        request.data = data
        response = self._call("SetBool", service, request, timeout_s)
        return CallResult(response.success, response.message)

    def wait_for_trial_recorder(self, timeout_s=2.0):
        with self._lock:
            if not self.is_connected():
                raise TrialMarkerError("ROS is disconnected while waiting for the recorder")
            node, publisher = self._node, self._publisher
        deadline = time.monotonic() + timeout_s
        while not self._stop.is_set():
            endpoints = node.get_subscriptions_info_by_topic(TRIAL_EVENT_TOPIC)
            if publisher.get_subscription_count() and any(
                endpoint.node_name == "rosbag2_recorder" for endpoint in endpoints
            ):
                return
            remaining = deadline - time.monotonic()
            if remaining <= 0 or self._stop.wait(min(.02, remaining)):
                break
        raise TrialMarkerError("trial marker recorder subscription unavailable")

    def publish_trial_event(self, payload):
        event = payload.get("event")
        recorded = event in ("playback_started", "trial_finished")
        if recorded:
            self.wait_for_trial_recorder()
        with self._lock:
            if not self.is_connected():
                raise TrialMarkerError("ROS is disconnected while publishing the trial marker")
            publisher = self._publisher
            publisher.publish(self._types["String"](data=json.dumps(dict(payload), sort_keys=True)))
        if recorded:
            timeout = self._types["RclpyDuration"](seconds=2)
            if not publisher.wait_for_all_acked(timeout):
                raise TrialMarkerError(f"{event} marker acknowledgement timed out")

    def close(self):
        self._stop.set()
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=2)
            if self._thread.is_alive():
                raise RiserError("ROS spin thread did not stop")
        if self._executor is not None:
            self._executor.shutdown(timeout_sec=1)
        if self._node is not None:
            self._node.destroy_node()
        if self._context is not None and self._context.ok():
            self._context.shutdown()
        with self._lock:
            self._node = self._context = self._executor = None
            self._clients.clear()
            self._joints.clear()
            self._logs.clear()
            self._activity.clear()
            self._telemetry = self._wrench = self._description = self._polled = None
            self._poll_future = None
            self._sim = None
