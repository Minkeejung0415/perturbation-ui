from pathlib import Path
import socket
import threading
from types import SimpleNamespace

import paramiko
import pytest

from perturbation_ui.backend.icm_ssh import SshIcmSource
from perturbation_ui.backend.icm_stream import IcmCaptureSession
from perturbation_ui.widgets.tabs.live_monitor_tab import LiveMonitorTab


@pytest.fixture
def remote(monkeypatch, tmp_path):
    (tmp_path/'.ssh').mkdir(); (tmp_path/'.ssh'/'known_hosts').touch()
    monkeypatch.setattr(Path, 'home', lambda: tmp_path)
    state = SimpleNamespace(command='', sent=[], exit=False, closed=False, kwargs={}, code=0, pty=False,
                            output=b'', files={}, removed=[])
    class Channel:
        def get_pty(self, **kwargs): state.pty = True
        def exec_command(self, command): state.command = command
        def recv_ready(self): return bool(state.output)
        def recv_stderr_ready(self): return False
        def recv(self, n):
            out, state.output = state.output, b''
            return out
        def recv_stderr(self, n): return b''
        def exit_status_ready(self): return state.exit
        def recv_exit_status(self): return state.code
        def settimeout(self, value): pass
        def sendall(self, value):
            state.sent.append(value)
            if not getattr(state, 'ignore_stop', False): state.exit = True
        def close(self): pass
    class Client:
        def load_host_keys(self, path): pass
        def set_missing_host_key_policy(self, policy): assert isinstance(policy, paramiko.RejectPolicy)
        def connect(self, host, **kwargs):
            state.kwargs = kwargs
            if getattr(state, 'fail_auth', False): raise paramiko.AuthenticationException()
        def get_transport(self):
            return SimpleNamespace(sock=SimpleNamespace(getsockname=lambda: ('127.0.0.1', 32123)),
                                   set_keepalive=lambda n: None, open_session=lambda **k: Channel(),
                                   is_active=lambda: True)
        def close(self): state.closed = True
        def open_sftp(self):
            class Sftp:
                def stat(self, path): return SimpleNamespace(st_size=len(state.files[path]))
                def get(self, remote, local, callback=None):
                    data = state.files[remote][:getattr(state, 'short', None)]
                    Path(local).write_bytes(data)
                    if callback: callback(len(data), len(state.files[remote]))
                def remove(self, path): state.removed.append(path)
                def close(self): pass
            return Sftp()
    monkeypatch.setattr(paramiko, 'SSHClient', Client)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(('127.0.0.1', 0)); state.port = sock.getsockname()[1]
    return state


def test_ssh_launch_and_confirmed_stop(remote):
    source = SshIcmSource('127.0.0.1', password='secret', port=remote.port)
    stream = source.packets(threading.Event())
    assert next(stream) is None
    assert remote.pty and source._password is None
    assert '--udp 127.0.0.1:' in remote.command and '--continuous' in remote.command
    assert '--spi-khz 1000' in remote.command and 'icm20948_stream_v5' in remote.command
    assert 'secret' not in remote.command
    assert remote.kwargs['password'] == 'secret' and not remote.kwargs['look_for_keys']
    stream.close()
    assert remote.sent == [b'\x03'] and remote.closed and source.stop_confirmed


def test_auth_failure_no_csv_and_secret_cleared(remote, tmp_path):
    remote.fail_auth = True
    source = SshIcmSource('127.0.0.1', password='secret', port=remote.port)
    session = IcmCaptureSession(source, tmp_path/'fail.csv')
    session.start(); session.thread.join(2)
    assert not session.thread.is_alive() and not session.destination.exists()
    kind, message = session.events.get_nowait()
    assert kind == 'error' and 'authentication failed' in message
    assert source._password is None and remote.closed and not remote.command


def test_busy_udp_port_never_launches(remote):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(('0.0.0.0', remote.port))
        source = SshIcmSource('127.0.0.1', password='secret', port=remote.port)
        with pytest.raises(OSError): next(source.packets(threading.Event()))
    assert not remote.command and source._password is None


def test_remote_exit_error_is_reported(remote):
    source = SshIcmSource('127.0.0.1', port=remote.port)
    stream = source.packets(threading.Event()); next(stream)
    remote.code = 127; remote.exit = True
    with pytest.raises(RuntimeError, match='127'): next(stream)
    assert remote.kwargs['look_for_keys'] and remote.closed


def test_unconfirmed_stop_is_error(remote, monkeypatch):
    import itertools
    source = SshIcmSource('127.0.0.1', port=remote.port)
    stream = source.packets(threading.Event()); next(stream)
    remote.ignore_stop = True
    ticks = itertools.count()
    monkeypatch.setattr('perturbation_ui.backend.icm_ssh.time.monotonic', lambda: next(ticks))
    monkeypatch.setattr('perturbation_ui.backend.icm_ssh.time.sleep', lambda _: None)
    with pytest.raises(RuntimeError, match='Remote stop not confirmed'): stream.close()
    assert not source.stop_confirmed and remote.closed


def test_password_field_and_launch_configuration(qtbot, monkeypatch, tmp_path):
    tab = LiveMonitorTab(); qtbot.addWidget(tab)
    tab.source.setCurrentIndex(2)
    assert not tab.password.isHidden() and not tab.auth.isHidden()
    assert not tab.start_button.isEnabled()
    tab.safe.setChecked(True)
    tab.password.setText('private')
    tab.icm_spi.setValue(250)
    tab.output.setText(str(tmp_path/'ui.csv'))
    sources = []
    class Session:
        def __init__(self, source, *args): sources.append(source)
        def start(self): pass
        def stop(self): pass
        thread = None
    monkeypatch.setattr('perturbation_ui.widgets.tabs.live_monitor_tab.IcmCaptureSession', Session)
    tab.start_capture()
    assert isinstance(sources[0], SshIcmSource)
    assert '--spi-khz 250' in sources[0].command('127.0.0.1')
    assert sources[0]._password == 'private' and tab.password.text() == ''
    tab.active = False; sources[0].clear_credentials(); tab.shutdown()

@pytest.mark.parametrize("speed", [0, 4001, float('nan'), float('inf')])
def test_invalid_spi_speed(speed):
    with pytest.raises(ValueError, match='SPI speed'):
        SshIcmSource('127.0.0.1', spi_khz=speed)


FILE_LINE = b'[SUMMARY] imu=4 mag=2\r\n[FILE] /home/admin/imu_logs/icm_1.bin closed and synced\r\n'


def stop_with_file(remote, line=FILE_LINE):
    """Ctrl+C makes the fake device exit and print its final [FILE] line."""
    remote.files['/home/admin/imu_logs/icm_1.bin'] = b'LOGDATA' * 100
    original = remote.sent.append
    def on_send(value):
        original(value); remote.output = line
    remote.sent = SimpleNamespace(append=on_send, items=remote.sent)


def test_device_log_downloaded_after_confirmed_stop(remote, tmp_path):
    local = tmp_path / 'run_device.bin'
    source = SshIcmSource('127.0.0.1', port=remote.port, retrieve_to=local, delete_after_retrieve=True)
    messages = []; source.progress = messages.append
    stop_with_file(remote)
    stream = source.packets(threading.Event()); next(stream)
    stream.close()
    assert source.stop_confirmed and source.retrieve_error is None
    assert local.read_bytes() == b'LOGDATA' * 100 and source.device_log_local == local
    assert remote.removed == ['/home/admin/imu_logs/icm_1.bin'] and source.device_log_deleted
    assert any('Downloading' in m for m in messages) and remote.closed


def test_short_download_is_rejected_and_kept_on_device(remote, tmp_path):
    local = tmp_path / 'run_device.bin'
    source = SshIcmSource('127.0.0.1', port=remote.port, retrieve_to=local, delete_after_retrieve=True)
    stop_with_file(remote); remote.short = 10
    stream = source.packets(threading.Event()); next(stream); stream.close()
    assert 'incomplete' in source.retrieve_error and not local.exists()
    assert remote.removed == [] and not list(tmp_path.glob('*.download'))


def test_partial_recording_downloaded_but_never_deleted(remote, tmp_path):
    local = tmp_path / 'p_device.bin'
    source = SshIcmSource('127.0.0.1', port=remote.port, retrieve_to=local, delete_after_retrieve=True)
    stop_with_file(remote, b'[FILE] /home/admin/imu_logs/icm_1.part PARTIAL recording; inspect diagnostics\r\n')
    remote.files['/home/admin/imu_logs/icm_1.part'] = b'PART'
    stream = source.packets(threading.Event()); next(stream); stream.close()
    assert local.read_bytes() == b'PART' and source.device_log_partial and remote.removed == []


def test_no_file_line_reports_error_without_raising(remote, tmp_path):
    source = SshIcmSource('127.0.0.1', port=remote.port, retrieve_to=tmp_path / 'n.bin')
    stream = source.packets(threading.Event()); next(stream); stream.close()
    assert 'did not report a log file' in source.retrieve_error and source.stop_confirmed


def test_session_converts_device_log_and_reports(remote, tmp_path, monkeypatch):
    import perturbation_ui.backend.icm_device_log as dl
    local = tmp_path / 'ui_device.bin'
    source = SshIcmSource('127.0.0.1', port=remote.port, retrieve_to=local)
    stop_with_file(remote)
    calls = []
    def fake_convert(src, dst):
        calls.append((src, dst))
        return {'imu': 4, 'mag': 2, 'imu_hz': 1125.0, 'mag_hz': 100.0, 'issues': [], 'complete': True, 'csv': dst}
    monkeypatch.setattr(dl, 'convert', fake_convert)
    session = IcmCaptureSession(source, tmp_path / 'ui.csv')
    session.start(); __import__("time").sleep(0.5); session.stop(); session.thread.join(10)
    events = []
    while not session.events.empty(): events.append(session.events.get_nowait())
    assert calls == [(local, local.with_suffix('.csv'))]
    assert any(k == 'status' for k, _ in events)
    kind, detail = events[-1]
    assert 'DEVICE LOG' in detail and 'COMPLETE' in detail and '100.0 Hz' in detail, detail


def test_tab_requests_download_next_to_csv(qtbot, monkeypatch, tmp_path):
    tab = LiveMonitorTab(); qtbot.addWidget(tab)
    tab.source.setCurrentIndex(2); tab.safe.setChecked(True)
    assert tab.icm_spi.value() == 1000 and tab.icm_executable.text().endswith('_v5')
    assert tab.retrieve.isChecked() and not tab.delete_remote.isChecked()
    tab.output.setText(str(tmp_path / 'ui.csv'))
    sources = []
    class Session:
        def __init__(self, source, *args): sources.append(source)
        def start(self): pass
        def stop(self): pass
        thread = None
    monkeypatch.setattr('perturbation_ui.widgets.tabs.live_monitor_tab.IcmCaptureSession', Session)
    tab.start_capture()
    assert sources[0].retrieve_to == tmp_path / 'ui_device.bin' and not sources[0].delete_after_retrieve
    tab.session.events = __import__('queue').Queue(); tab.session.events.put(('status', 'Downloading device log: 50%'))
    tab.poll()
    assert tab.active and 'Downloading' in tab.status.text()
    tab.active = False; tab.shutdown()
