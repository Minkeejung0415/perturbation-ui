import json
import os

import pytest

from perturbation_ui.backend.riser.connection_settings import (
    ENV_NAMES, ConnectionSettings, ConnectionSettingsStore, default_store_path,
    resolve_connection_settings, validate_fields,
)


def test_missing_file_gives_defaults(tmp_path):
    settings, notices = ConnectionSettingsStore(tmp_path / "x.json").load()
    assert settings == ConnectionSettings()
    assert notices == ()
    assert settings.backend == "gazebo" and settings.host == "riserms"
    assert settings.ros_domain_id == 63 and settings.enabled_axes == ("bottom", "hip", "torso")
    assert settings.identity_file == "~/.ssh/id_ed25519_riserms"


def test_round_trip_and_version(tmp_path):
    store = ConnectionSettingsStore(tmp_path / "x.json")
    custom = ConnectionSettings(
        backend="real", host="10.0.0.5", user="lab", port=2222, ros_domain_id=7,
        enabled_axes=("hip",), pendulum_mode="ml", force_plates=False,
        remote_csv_dir="/data/csv", remote_workspace="/ws/install/setup.bash",
        remote_ros_setup="/opt/ros/x/setup.bash", identity_file="/home/u/.ssh/k",
    )
    store.save(custom)
    assert json.loads((tmp_path / "x.json").read_text())["version"] == 1
    loaded, notices = store.load()
    assert loaded == custom and notices == ()


def test_bad_fields_fall_back_with_notice_each(tmp_path):
    path = tmp_path / "x.json"
    path.write_text(json.dumps({
        "port": "abc", "enabled_axes": ["top"], "remote_csv_dir": "relative/x",
        "host": "bad host;rm", "user": "kept",
    }))
    settings, notices = ConnectionSettingsStore(path).load()
    defaults = ConnectionSettings()
    assert settings.port == defaults.port
    assert settings.enabled_axes == defaults.enabled_axes
    assert settings.remote_csv_dir == defaults.remote_csv_dir
    assert settings.host == defaults.host
    assert settings.user == "kept"
    assert len(notices) == 4
    for caption in ("Port", "Axes", "Robot CSV folder", "Host"):
        assert any(n.startswith(caption) for n in notices)


def test_unknown_keys_ignored(tmp_path):
    path = tmp_path / "x.json"
    path.write_text(json.dumps({"mystery": 1, "user": "abc"}))
    settings, notices = ConnectionSettingsStore(path).load()
    assert settings.user == "abc" and notices == ()


@pytest.mark.parametrize("content", ["{not json", "[1, 2]", ""])
def test_bad_file_gives_defaults_and_notice(tmp_path, content):
    path = tmp_path / "x.json"
    path.write_text(content)
    settings, notices = ConnectionSettingsStore(path).load()
    assert settings == ConnectionSettings()
    assert len(notices) == 1


def test_saved_file_has_no_secret_keys(tmp_path):
    store = ConnectionSettingsStore(tmp_path / "x.json")
    store.save(ConnectionSettings())
    data = json.loads((tmp_path / "x.json").read_text())
    for key in ("password", "passphrase", "private_key"):
        assert key not in data


def test_save_rejects_key_material_as_identity_path(tmp_path):
    store = ConnectionSettingsStore(tmp_path / "x.json")
    bad = ConnectionSettings(identity_file="-----BEGIN OPENSSH PRIVATE KEY-----\nabc")
    with pytest.raises(ValueError):
        store.save(bad)
    assert not (tmp_path / "x.json").exists()


def test_save_rejects_invalid_and_leaves_no_tmp(tmp_path):
    store = ConnectionSettingsStore(tmp_path / "x.json")
    with pytest.raises(ValueError):
        store.save(ConnectionSettings(port=0))
    assert list(tmp_path.iterdir()) == []


def test_save_is_atomic_no_leftover_tmp(tmp_path):
    store = ConnectionSettingsStore(tmp_path / "sub" / "x.json")
    store.save(ConnectionSettings())
    assert [p.name for p in (tmp_path / "sub").iterdir()] == ["x.json"]


@pytest.mark.skipif(os.name != "posix", reason="POSIX file modes")
def test_save_mode_0600(tmp_path):
    store = ConnectionSettingsStore(tmp_path / "x.json")
    store.save(ConnectionSettings())
    assert (tmp_path / "x.json").stat().st_mode & 0o777 == 0o600


def test_env_overrides_file_and_reports_fields():
    stored = ConnectionSettings(host="filehost", user="fileuser")
    env = {
        "EXPMASTER_RISER_ROBOT_HOST": "envhost", "EXPMASTER_RISER_SSH_PORT": "2200",
        "EXPMASTER_RISER_KIND": "real", "EXPMASTER_RISER_FORCE_PLATES": "false",
        "EXPMASTER_RISER_ENABLED_AXES": "hip,torso",
    }
    resolved = resolve_connection_settings(env, stored, ("note",))
    assert resolved.settings.host == "envhost"
    assert resolved.settings.user == "fileuser"
    assert resolved.settings.port == 2200
    assert resolved.settings.backend == "real"
    assert resolved.settings.force_plates is False
    assert resolved.settings.enabled_axes == ("hip", "torso")
    assert dict(resolved.overridden) == {
        "host": "EXPMASTER_RISER_ROBOT_HOST", "port": "EXPMASTER_RISER_SSH_PORT",
        "backend": "EXPMASTER_RISER_KIND", "force_plates": "EXPMASTER_RISER_FORCE_PLATES",
        "enabled_axes": "EXPMASTER_RISER_ENABLED_AXES",
    }
    assert resolved.notices == ("note",)


def test_no_env_means_no_overrides():
    resolved = resolve_connection_settings({}, ConnectionSettings())
    assert resolved.overridden == () and resolved.settings == ConnectionSettings()


def test_invalid_env_raises_naming_variable():
    with pytest.raises(ValueError, match="EXPMASTER_RISER_SSH_PORT"):
        resolve_connection_settings({"EXPMASTER_RISER_SSH_PORT": "99999"}, ConnectionSettings())


def test_top_axis_rejected_message():
    with pytest.raises(ValueError, match="the real robot has bottom, hip and torso only"):
        resolve_connection_settings({"EXPMASTER_RISER_ENABLED_AXES": "top,hip"}, ConnectionSettings())


def test_validate_fields_collects_all_issues():
    bad = ConnectionSettings(
        user="bad user", ros_domain_id=999, pendulum_mode="x", identity_file="/mnt/c/k",
        remote_workspace="/ws/../x/setup.bash",
    )
    issues = validate_fields(bad)
    assert len(issues) == 5
    assert validate_fields(ConnectionSettings()) == ()


def test_env_names_cover_all_panel_fields():
    assert set(ENV_NAMES) == {
        "backend", "host", "user", "port", "ros_domain_id", "enabled_axes", "pendulum_mode",
        "force_plates", "remote_csv_dir", "remote_workspace", "identity_file",
    }


def test_default_store_path_follows_parameters_env(monkeypatch, tmp_path):
    monkeypatch.setenv("EXPMASTER_PARAMETERS_PATH", str(tmp_path / "parameters.yaml"))
    assert default_store_path() == tmp_path / "riser_connection.json"
