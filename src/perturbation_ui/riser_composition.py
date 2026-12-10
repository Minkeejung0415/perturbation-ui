"""Select and compose the RISER adapter; the caller supplies the backend class."""
import atexit
import os
import sys
from dataclasses import dataclass, replace

from perturbation_ui.backend.parameters import default_parameters_path
from perturbation_ui.backend.robot_connection import RobotConnection
from perturbation_ui.backend.riser.bringup_driver import SshBringupDriver
from perturbation_ui.backend.riser.connection import RobotConnectionService
from perturbation_ui.backend.riser.connection_settings import (
    ConnectionSettingsStore, default_store_path, resolve_connection_settings,
)
from perturbation_ui.backend.riser.settings import BackendKind, RiserSettings
from perturbation_ui.backend.riser.csv_transfer import SftpFileTransfer, UnconfiguredFileTransfer
from perturbation_ui.backend.riser.service import RiserService
from perturbation_ui.backend.riser.executor import RiserExecutor
from perturbation_ui.backend.riser.process_port import SubprocessProcessPort
from perturbation_ui.backend.riser.ros_port import RclpyRosPort
from perturbation_ui.backend.riser.remote_bringup import EthercatRecipe
from perturbation_ui.backend.riser.ssh_connector import ParamikoSshConnector
from perturbation_ui.backend.riser.ssh_target import DEFAULT_IDENTITY, resolve_ssh_target
from perturbation_ui.backend.riser.ssh_trust import KnownHostsTrustStore


@dataclass(frozen=True)
class RiserComposition:
    backend: object
    session: RiserService
    connection: RobotConnection


def use_riser(argv, environ=os.environ):
    return "--riser" in argv or environ.get("EXPMASTER_BACKEND", "").lower() == "riser"


def make_riser_backend(backend_cls, environ=os.environ, *, platform=sys.platform,
                       ros_port=None, process_port=None):
    composition = make_riser_composition(
        backend_cls, environ, platform=platform, ros_port=ros_port, process_port=process_port,
    )
    return composition.backend, composition.session


def make_riser_composition(backend_cls, environ=os.environ, *, platform=sys.platform,
                           ros_port=None, process_port=None, connector=None, trust=None,
                           store_path=None, bringup_recipe=None, driver_factory=None,
                           known_hosts_path=None, ssh_config_path=None):
    if platform != "linux":
        raise SystemExit("--riser needs the UI running inside WSL Ubuntu-24.04 next to ROS 2 Jazzy (see docs/riser-gazebo.md)")
    try:
        settings = RiserSettings.from_environ(environ)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    store = ConnectionSettingsStore(store_path if store_path is not None else default_store_path())
    stored, notices = store.load()
    fields = resolve_connection_settings(environ, stored, notices).settings
    settings = replace(settings, backend_kind=BackendKind(fields.backend))
    known_hosts_path = known_hosts_path or "~/.ssh/known_hosts"
    ssh_config_path = ssh_config_path or "~/.ssh/config"
    transfer = None
    if settings.backend_kind == BackendKind.REAL:
        if settings.robot_host and settings.remote_csv_dir:
            transfer = SftpFileTransfer(
                settings.robot_host, known_hosts_path=known_hosts_path, ssh_config_path=ssh_config_path,
            )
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
    def transfer_factory(target, _fields):
        return SftpFileTransfer(
            target.hostname, user=target.user, port=target.port, identity_file=target.identity_file,
            known_hosts_path=known_hosts_path, ssh_config_path=ssh_config_path,
        )

    def resolve_target(connection_fields):
        identity = fields.identity_file if (
            "EXPMASTER_RISER_SSH_KEY" in environ or fields.identity_file != DEFAULT_IDENTITY
        ) else None
        return resolve_ssh_target(
            connection_fields.host, connection_fields.user, connection_fields.port, identity,
            ssh_config_path=ssh_config_path, known_hosts_path=known_hosts_path,
        )

    try:
        connection = RobotConnectionService(
            settings, service,
            connector=connector if connector is not None else ParamikoSshConnector(),
            trust=trust if trust is not None else KnownHostsTrustStore(known_hosts_path),
            driver_factory=driver_factory if driver_factory is not None else SshBringupDriver,
            recipe=bringup_recipe if bringup_recipe is not None else EthercatRecipe(),
            store=store, environ=environ,
            resolve_target=resolve_target,
            transfer_factory=transfer_factory,
        )
    except Exception:
        service.shutdown()
        raise
    # atexit callbacks run in reverse registration order.
    atexit.register(service.shutdown)
    atexit.register(connection.shutdown, stop_robot=False)
    return RiserComposition(backend, service, connection)
