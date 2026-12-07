"""Select and compose the RISER adapter; the caller supplies the backend class."""
import atexit
import os
import sys
from perturbation_ui.backend.parameters import default_parameters_path
from perturbation_ui.backend.riser.settings import BackendKind, RiserSettings
from perturbation_ui.backend.riser.csv_transfer import SftpFileTransfer, UnconfiguredFileTransfer
from perturbation_ui.backend.riser.service import RiserService
from perturbation_ui.backend.riser.executor import RiserExecutor
from perturbation_ui.backend.riser.process_port import SubprocessProcessPort
from perturbation_ui.backend.riser.ros_port import RclpyRosPort


def use_riser(argv, environ=os.environ):
    return "--riser" in argv or environ.get("EXPMASTER_BACKEND", "").lower() == "riser"


def make_riser_backend(backend_cls, environ=os.environ, *, platform=sys.platform,
                       ros_port=None, process_port=None):
    if platform != "linux":
        raise SystemExit("--riser needs the UI running inside WSL Ubuntu-24.04 next to ROS 2 Jazzy (see docs/riser-gazebo.md)")
    try:
        settings = RiserSettings.from_environ(environ)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    transfer = None
    if settings.backend_kind == BackendKind.REAL:
        if settings.robot_host and settings.remote_csv_dir:
            transfer = SftpFileTransfer(settings.robot_host)
        else:
            transfer = UnconfiguredFileTransfer()
    service = RiserService(settings, ros_port if ros_port is not None else RclpyRosPort(),
        process_port if process_port is not None else SubprocessProcessPort(settings),
        parameters_path=default_parameters_path(), dev=True, file_transfer=transfer)
    try:
        backend = backend_cls(executor_factory=lambda clock, get_metadata: RiserExecutor(
            clock, get_metadata, service, completion_margin_sim_s=settings.completion_margin_sim_s),
            hardware_status=service.hardware_status, parameters_path=default_parameters_path(),
            controller_label="Managed by RISER")
    except Exception:
        service.shutdown()
        raise
    atexit.register(service.shutdown)
    return backend, service
