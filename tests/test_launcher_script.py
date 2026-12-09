import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
LAUNCH = ROOT / "scripts" / "expmaster-launch.sh"
INSTALL = ROOT / "scripts" / "install-desktop-shortcut.ps1"


def test_scripts_are_lf_only_and_do_not_pick_backend_kind():
    for path in (LAUNCH, INSTALL):
        assert b"\r" not in path.read_bytes(), path
    text = LAUNCH.read_text()
    assert "EXPMASTER_RISER_KIND" not in text
    assert "ROS_DOMAIN_ID" not in text
    assert "ROS_AUTOMATIC_DISCOVERY_RANGE" not in text


def _run(env_extra):
    env = dict(os.environ)
    env.update(env_extra)
    return subprocess.run(["bash", str(LAUNCH)], env=env, capture_output=True, text=True, timeout=30)


@pytest.mark.skipif(sys.platform != "linux", reason="bash launcher dry-run needs Linux")
def test_dry_run_prints_resolved_command():
    result = _run({"EXPMASTER_LAUNCH_DRYRUN": "1", "EXPMASTER_LAUNCH_WS": "/nonexistent/setup.bash"})
    assert result.returncode == 0
    lines = result.stdout.splitlines()
    assert f"REPO={ROOT}" in lines
    assert "ROS_SETUP=/opt/ros/jazzy/setup.bash" in lines
    assert any(line.startswith("WORKSPACE_SETUP=") for line in lines)
    assert "EXPMASTER_BACKEND=riser" in lines
    assert any(line.startswith("EXEC=") and line.endswith("-m perturbation_ui.main") for line in lines)


@pytest.mark.skipif(sys.platform != "linux", reason="bash launcher needs Linux")
def test_missing_workspace_exits_3():
    result = _run({"EXPMASTER_LAUNCH_DRYRUN": "check", "EXPMASTER_LAUNCH_WS": "/nonexistent/setup.bash"})
    assert result.returncode == 3
    assert "WORKSPACE_MISSING=/nonexistent/setup.bash" in result.stderr


@pytest.mark.skipif(sys.platform != "win32", reason="PowerShell shortcut installer is Windows-only")
def test_shortcut_installer_writes_lnk_into_tmp(tmp_path):
    result = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(INSTALL),
         "-Destination", str(tmp_path)],
        capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    lnk = tmp_path / "ExpMaster (RISER).lnk"
    assert lnk.exists()
    read = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{lnk}');"
         "Write-Output $s.TargetPath; Write-Output $s.Arguments"],
        capture_output=True, text=True, timeout=60)
    target, args = read.stdout.strip().splitlines()[:2]
    assert target.endswith(("wslg.exe", "wsl.exe"))
    assert "-d Ubuntu-24.04" in args
    assert "scripts/expmaster-launch.sh" in args
