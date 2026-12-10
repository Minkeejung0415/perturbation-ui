import pytest
from fakes_riser import FakeRobotSession, FakeRosPort, FakeProcessPort
from perturbation_ui import riser_composition as composition
from perturbation_ui.main_window import MainWindow, TAB_SPECS
from perturbation_ui.backend.mock_backend import MockBackend
from perturbation_ui.backend.riser.executor import RiserExecutor
from perturbation_ui.widgets.status_banner import StatusBanner


def test_selection():
    assert composition.use_riser(["expmaster", "--riser"], {})
    assert composition.use_riser([], {"EXPMASTER_BACKEND": "riser"})
    assert not composition.use_riser([], {"EXPMASTER_BACKEND": "myrio"})


def test_real_mode_hides_simulation_and_blocks_arming(qtbot, stub_backend):
    window = MainWindow(stub_backend, robot_session=FakeRobotSession())
    qtbot.addWidget(window)
    tab_index = window.tabs.indexOf(window._riser_tab)
    window._mode.setCurrentText("Real")
    assert not window.tabs.isTabVisible(tab_index)
    assert not window._schedule_tab.run_strip.arm_button.isEnabled()
    assert "homing" in window._schedule_tab.run_strip.arm_button.toolTip()
    window._mode.setCurrentText("Simulation")
    assert window.tabs.isTabVisible(tab_index)
    window.close()


def test_non_linux_refused():
    with pytest.raises(SystemExit, match="--riser needs the UI running inside WSL"):
        composition.make_riser_backend(object, {}, platform="win32")


def test_backend_seams(monkeypatch):
    fake = FakeRobotSession()
    fake.hardware_status = lambda: ("test", True)
    monkeypatch.setattr(composition, "RiserService", lambda *args, **kwargs: fake)
    class Backend:
        def __init__(self, **kwargs):
            self.kwargs = kwargs
    backend, service = composition.make_riser_backend(Backend, {}, platform="linux",
        ros_port=FakeRosPort(), process_port=FakeProcessPort())
    assert service is fake
    assert backend.kwargs["hardware_status"] == fake.hardware_status
    assert isinstance(backend.kwargs["executor_factory"](lambda: 0, lambda: None), RiserExecutor)
    assert backend.kwargs["parameters_path"] == composition.default_parameters_path()


def test_gazebo_controller_label_in_status_banner(qtbot, monkeypatch):
    session = FakeRobotSession()
    session.hardware_status = lambda: ("RISER Gazebo: DISCONNECTED", False)
    monkeypatch.setattr(composition, "RiserService", lambda *args, **kwargs: session)
    backend, _ = composition.make_riser_backend(
        MockBackend, {"EXPMASTER_RISER_KIND": "gazebo"}, platform="linux",
        ros_port=FakeRosPort(), process_port=FakeProcessPort())
    banner = StatusBanner(backend)
    qtbot.addWidget(banner)
    assert banner._value_labels["controller"].text() == "Managed by RISER"


def test_default_tabs_unchanged(qtbot, stub_backend):
    window = MainWindow(stub_backend)
    qtbot.addWidget(window)
    assert [window.tabs.tabText(i) for i in range(window.tabs.count())] == [label for _, label in TAB_SPECS]
    window.close()


def test_composition_resolves_panel_host_and_private_paths(tmp_path):
    from perturbation_ui.backend.robot_connection import ConnectionFields
    from perturbation_ui.backend.riser.remote_bringup import EthercatRecipe

    config = tmp_path / "ssh_config"
    config.write_text("Host phase-test\n  HostName 127.0.0.1\n", encoding="utf-8")
    known_hosts = tmp_path / "known_hosts"
    composed = composition.make_riser_composition(
        MockBackend, {"EXPMASTER_RISER_SSH_KEY": "/home/lab/.ssh/phase-test"},
        platform="linux", ros_port=FakeRosPort(), process_port=FakeProcessPort(),
        store_path=tmp_path / "store.json", known_hosts_path=known_hosts, ssh_config_path=config,
    )
    try:
        service = composed.connection
        assert isinstance(service._recipe, EthercatRecipe)
        fields = ConnectionFields(host="phase-test", user="smplab", port=2200)
        target = service._resolve_target(fields)
        assert (target.hostname, target.user, target.port) == ("127.0.0.1", "smplab", 2200)
        assert target.identity_file == "/home/lab/.ssh/phase-test"
        transfer = service._transfer_factory(target, fields)
        assert transfer.known_hosts_path == known_hosts
        assert transfer.ssh_config_path == config
    finally:
        composed.connection.shutdown()
        composed.session.shutdown()


def test_riser_tab_placement_and_shutdown(qtbot, stub_backend):
    session = FakeRobotSession()
    window = MainWindow(stub_backend, robot_session=session)
    qtbot.addWidget(window)
    names = [window.tabs.tabText(i) for i in range(window.tabs.count())]
    assert names[names.index("Schedule") + 1] == "RISER"
    window.close()
    assert "shutdown" in session.requested


def test_library_and_run_forwarding(qtbot, stub_backend, monkeypatch):
    window = MainWindow(stub_backend, robot_session=FakeRobotSession())
    qtbot.addWidget(window)
    calls = []
    monkeypatch.setattr(window._riser_tab, "on_library_changed", calls.append)
    window._on_setup_library_changed("NOT_LOADED")
    assert calls
    states = []
    monkeypatch.setattr(window._riser_tab, "on_run_state_changed", states.append)
    window._on_run_state_changed()
    assert states
    window.close()
