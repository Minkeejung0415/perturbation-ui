import csv
import threading
from pathlib import Path
import pytest
from perturbation_ui.backend.telemetry import (HEADER, StreamParser, CaptureSession, SimulatedSource, SshSource, TelemetrySource)
from perturbation_ui.widgets.tabs.live_monitor_tab import LiveMonitorTab


def finish(session):
    session.start(); session.thread.join(3)
    assert not session.thread.is_alive()
    events=[]
    while not session.events.empty(): events.append(session.events.get())
    return events


def test_simulated_recording(tmp_path):
    path=tmp_path/"run.csv"
    events=finish(CaptureSession(SimulatedSource(period=0),path))
    assert events[-1][0]=="complete"
    rows=list(csv.DictReader(path.open()))
    assert len(rows)==200
    assert rows[-1]["sample"]=="199"
    assert float(rows[-1]["read_start_s"])==pytest.approx(9.95)


def test_preserve_existing(tmp_path):
    path=tmp_path/"run.csv";path.write_text("original")
    assert finish(CaptureSession(SimulatedSource(period=0),path))[-1][0]=="error"
    assert path.read_text()=="original"


@pytest.mark.parametrize("bad", ["ERROR -52006", "0,0,.1,nan,0,1", "0,.2,.1,0,0,1", "2,0,.1,0,0,1"])
def test_bad_rows(bad):
    parser=StreamParser();parser.parse(HEADER)
    with pytest.raises(ValueError): parser.parse(bad)


class BrokenSource(TelemetrySource):
    def lines(self, cancelled):
        yield HEADER
        yield "0,0,.00001,0,0,1"
        raise RuntimeError("Connection reset")


def test_disconnect_preserves_partial(tmp_path):
    path=tmp_path/"run.csv"
    events=finish(CaptureSession(BrokenSource(),path))
    assert events[-1][0]=="error"
    assert "Connection reset" in events[-1][1]
    assert len(path.read_text().splitlines())==2


def test_ssh_uses_noninteractive_validated_arguments():
    command=SshSource().command()
    assert "BatchMode=yes" in command
    assert "StrictHostKeyChecking=yes" in command
    with pytest.raises(ValueError): SshSource("-oProxyCommand=evil")
    with pytest.raises(ValueError): SshSource(user="admin;anything")


def test_ui_simulation(qtbot,tmp_path):
    tab=LiveMonitorTab();qtbot.addWidget(tab)
    tab.output.setText(str(tmp_path/"ui.csv"))
    tab.start_capture(SimulatedSource(period=0))
    qtbot.waitUntil(lambda: not tab.active,timeout=3000)
    assert len(tab.rows)==200
    assert "Complete" in tab.status.text()
    assert len(tab.curves[0].getData()[0])==200
    tab.shutdown()


def test_ui_safety_and_cancel(qtbot,tmp_path):
    tab=LiveMonitorTab();qtbot.addWidget(tab)
    tab.source.setCurrentIndex(1)
    assert not tab.start_button.isEnabled()
    tab.safe.setChecked(True)
    tab.set_capture_allowed(False)
    assert not tab.start_button.isEnabled()
    tab.set_capture_allowed(True)
    tab.output.setText(str(tmp_path/"cancel.csv"))
    tab.start_capture(SimulatedSource(period=.05))
    tab.stop_capture()
    qtbot.waitUntil(lambda:not tab.active,timeout=3000)
    assert "Stopped" in tab.status.text()
    tab.shutdown()


def test_ssh_error_is_visible(tmp_path, monkeypatch):
    import io
    from perturbation_ui.backend import telemetry
    class Process:
        def __init__(self, command, **kwargs):
            self.stdout=io.StringIO("")
            self.stdin=io.StringIO()
            kwargs["stderr"].write(b"Permission denied (publickey).")
        def poll(self): return 255
        def wait(self, timeout=None): return 255
    monkeypatch.setattr(telemetry.subprocess, "Popen", Process)
    events=finish(CaptureSession(SshSource(), tmp_path/"failed.csv"))
    assert events[-1][0]=="error"
    assert "Permission denied" in events[-1][1]


def test_main_window_capture_excludes_experiment(qtbot,tmp_path):
    from perturbation_ui.main_window import MainWindow
    from perturbation_ui.backend.mock_backend import MockBackend
    window=MainWindow(MockBackend());qtbot.addWidget(window)
    tab=window._live_monitor_tab
    tab.output.setText(str(tmp_path/"exclusive.csv"))
    tab.start_capture(SimulatedSource(period=.01))
    assert not window._schedule_tab.isEnabled()
    tab.stop_capture()
    qtbot.waitUntil(lambda:not tab.active,timeout=3000)
    assert window._schedule_tab.isEnabled()
    window.close()


@pytest.mark.parametrize("fails", [False, True])
def test_password_auth_and_secret_cleanup(tmp_path, monkeypatch, fails):
    import paramiko
    from perturbation_ui.backend.telemetry import PasswordSshSource
    (tmp_path/".ssh").mkdir()
    (tmp_path/".ssh"/"known_hosts").write_text("mock")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    calls={}
    class Channel:
        data=(HEADER+"\n0,0,.00001,0,0,1\n").encode()
        def exec_command(self, cmd): calls["command"]=cmd
        def sendall(self, data): calls["control"]=data
        def recv_ready(self): return bool(self.data)
        def recv(self, count): data=self.data; self.data=b"";return data
        def recv_stderr_ready(self): return False
        def exit_status_ready(self): return not self.data
        def recv_exit_status(self): return 0
        def close(self): calls["channel_closed"]=True
    class Transport:
        def set_keepalive(self,n): pass
        def open_session(self,timeout): return Channel()
    class Client:
        def load_host_keys(self,path): calls["known_hosts"]=path
        def set_missing_host_key_policy(self,policy): assert isinstance(policy,paramiko.RejectPolicy)
        def connect(self,host,**kwargs):
            assert kwargs["password"]=="secret-for-test"
            assert not kwargs["allow_agent"] and not kwargs["look_for_keys"]
            if fails: raise paramiko.AuthenticationException("secret-for-test")
        def get_transport(self): return Transport()
        def close(self): calls["closed"]=True
    monkeypatch.setattr(paramiko,"SSHClient",Client)
    source=PasswordSshSource(password="secret-for-test")
    events=finish(CaptureSession(source,tmp_path/"password.csv"))
    assert source._password is None
    assert calls["closed"]
    assert "secret-for-test" not in str(events)
    assert events[-1][0]==("error" if fails else "partial")
    if fails: assert "Authentication failed" in events[-1][1]


def test_password_widget_masks_and_clears(qtbot,tmp_path):
    from PySide6.QtWidgets import QLineEdit
    tab=LiveMonitorTab();qtbot.addWidget(tab)
    tab.source.setCurrentIndex(1);tab.safe.setChecked(True)
    tab.password.setText("example")
    assert tab.password.echoMode()==QLineEdit.EchoMode.Password
    tab.output.setText(str(tmp_path/"masked.csv"))
    tab.start_capture(SimulatedSource(period=0))
    assert tab.password.text()==""
    qtbot.waitUntil(lambda:not tab.active,timeout=3000)
    tab.shutdown()


def test_duration_and_continuous_commands():
    assert "--duration 35" in SshSource(duration=35).command()[-1]
    assert "--continuous" in SshSource(duration=None).command()[-1]
    assert "--control-stdin" in SshSource().command()[-1]
    for bad in (0, -1, float("nan")):
        with pytest.raises(ValueError): SshSource(duration=bad)


def test_continuous_cancel(qtbot,tmp_path):
    tab=LiveMonitorTab();qtbot.addWidget(tab)
    tab.continuous.setChecked(True)
    tab.output.setText(str(tmp_path/"continuous.csv"))
    tab.start_capture()
    qtbot.waitUntil(lambda:len(tab.rows)>=3,timeout=3000)
    assert tab.active
    tab.stop_capture()
    qtbot.waitUntil(lambda:not tab.active,timeout=3000)
    assert "Stop confirmed" in tab.status.text()
    tab.shutdown()


def test_custom_duration(qtbot,tmp_path):
    tab=LiveMonitorTab();qtbot.addWidget(tab)
    tab.duration.setValue(.3)
    tab.output.setText(str(tmp_path/"duration.csv"))
    tab.start_capture()
    qtbot.waitUntil(lambda:not tab.active,timeout=3000)
    assert len(tab.rows)==6
    assert "Complete" in tab.status.text()
    tab.shutdown()


def test_password_stop_waits_for_remote_ack(tmp_path,monkeypatch):
    import paramiko
    from perturbation_ui.backend.telemetry import PasswordSshSource
    (tmp_path/".ssh").mkdir();(tmp_path/".ssh"/"known_hosts").write_text("mock")
    monkeypatch.setattr(Path,"home",lambda:tmp_path)
    stopped=[]
    class Channel:
        data=(HEADER+"\n0,0,.00001,0,0,1\n").encode()
        def exec_command(self,cmd): assert "--continuous" in cmd
        def sendall(self,data):
            if data==b"S": stopped.append(True)
        def recv_ready(self): return bool(self.data)
        def recv(self,n): data=self.data;self.data=b"";return data
        def recv_stderr_ready(self): return False
        def exit_status_ready(self): return bool(stopped)
        def recv_exit_status(self): return 0
        def close(self): pass
    class Transport:
        def set_keepalive(self,n): pass
        def open_session(self,timeout): return Channel()
        def is_active(self): return True
    class Client:
        def load_host_keys(self,path): pass
        def set_missing_host_key_policy(self,p): pass
        def connect(self,*args,**kwargs): pass
        def get_transport(self): return Transport()
        def close(self): pass
    monkeypatch.setattr(paramiko,"SSHClient",Client)
    source=PasswordSshSource(password="test",duration=None)
    cancelled=threading.Event();stream=source.lines(cancelled)
    assert next(stream)==HEADER
    assert next(stream).startswith("0,")
    cancelled.set()
    assert list(stream)==[]
    assert stopped and source.stop_confirmed


@pytest.mark.parametrize("header", [False, True])
def test_no_file_until_first_valid_sample(tmp_path, header):
    class Fails(TelemetrySource):
        def lines(self, cancelled):
            if header: yield HEADER
            raise RuntimeError("Authentication or capture failure")
    path=tmp_path/"retry.csv"
    assert finish(CaptureSession(Fails(),path))[-1][0]=="error"
    assert not path.exists()
    assert finish(CaptureSession(SimulatedSource(period=0),path))[-1][0]=="complete"


def test_invalid_first_row_leaves_no_file(tmp_path):
    class Invalid(TelemetrySource):
        def lines(self, cancelled):
            yield HEADER
            yield "0,0,1,nan,0,1"
    path=tmp_path/"invalid.csv"
    assert finish(CaptureSession(Invalid(),path))[-1][0]=="error"
    assert not path.exists()


def test_full_capture_remains_on_plot(qtbot, tmp_path):
    tab = LiveMonitorTab()
    qtbot.addWidget(tab)
    tab.output.setText(str(tmp_path / "full_history.csv"))
    tab.start_capture(SimulatedSource(count=2401, period=0))
    qtbot.waitUntil(lambda: not tab.active, timeout=5000)
    assert len(tab.rows) == 2401
    for curve in tab.curves:
        times, values = curve.getData()
        assert len(times) == 2401
        assert times[0] == 0
        assert times[-1] == pytest.approx(120)
    assert len((tmp_path / "full_history.csv").read_text().splitlines()) == 2402
    tab.shutdown()
