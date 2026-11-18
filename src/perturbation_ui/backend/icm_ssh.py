"""SSH-managed ICM capture with UDP data; no Qt or experiment-control dependency."""
import ipaddress
import math
from pathlib import Path
import re
import shlex
import socket
import time


REMOTE_LOG = re.compile(r'\[FILE\] (/home/admin/imu_logs/[A-Za-z0-9_.-]+\.(?:bin|part)) ')


class SshIcmSource:
    """Runs the device capture over SSH and, after a confirmed stop, downloads the
    device's binary log (the complete record) over the same SSH connection."""
    def __init__(self, host, user='admin', password=None, port=55010,
                 executable='/home/admin/icm20948_stream_v5', spi_khz=1000,
                 retrieve_to=None, delete_after_retrieve=False):
        self.host = str(ipaddress.IPv4Address(host))
        if not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]*', user):
            raise ValueError('Invalid SSH username')
        if not executable.startswith('/') or '\n' in executable or '\x00' in executable:
            raise ValueError('Enter an absolute device executable path')
        if not 1 <= port <= 65535: raise ValueError('Invalid UDP port')
        self.user, self._password, self.port = user, password, port
        if not math.isfinite(spi_khz) or not 10 <= spi_khz <= 4000:
            raise ValueError("SPI speed must be between 10 and 4000 kHz")
        self.spi_khz = spi_khz
        self.executable = executable
        self.stop_confirmed = False
        self.diagnostics = ''
        # Device-log retrieval (None disables it). Results are reported, never raised,
        # so a download problem cannot hide the capture's own outcome.
        self.retrieve_to = Path(retrieve_to) if retrieve_to else None
        self.delete_after_retrieve = delete_after_retrieve
        self.progress = None  # optional callable(str), set by the capture session
        self.device_log_remote = self.device_log_local = self.retrieve_error = None
        self.device_log_partial = self.device_log_deleted = False

    def clear_credentials(self):
        self._password = None

    def command(self, pc_ip):
        ipaddress.IPv4Address(pc_ip)
        return 'exec ' + ' '.join(shlex.quote(x) for x in (
            'env', 'LD_LIBRARY_PATH=/usr/local/natinst/lib', self.executable,
            '--run', '--aux-cycled', '--continuous', '--spi-khz', f'{self.spi_khz:g}', '--udp', f'{pc_ip}:{self.port}',
            '--out', '/home/admin/imu_logs'))

    def _drain(self, channel):
        # PTY merges stderr into stdout. Drain both for test/non-PTY compatibility.
        for ready, receive in ((channel.recv_ready, channel.recv),
                               (channel.recv_stderr_ready, channel.recv_stderr)):
            for _ in range(8):
                if not ready(): break
                self.diagnostics = (self.diagnostics + receive(32768).decode('utf-8', 'replace'))[-8192:]

    def packets(self, cancelled):
        import paramiko
        client = paramiko.SSHClient()
        channel = None
        launched = False
        try:
            # Binding first prevents starting an FPGA session if the port is occupied.
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
                udp.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 << 20)
                udp.bind(('0.0.0.0', self.port)); udp.settimeout(.1)
                known = Path.home()/'.ssh'/'known_hosts'
                if not known.is_file():
                    raise RuntimeError('Verify this device first with ssh admin@' + self.host + ' in a terminal.')
                client.load_host_keys(str(known))
                client.set_missing_host_key_policy(paramiko.RejectPolicy())
                if cancelled.is_set(): return
                key_auth = self._password is None
                client.connect(self.host, username=self.user, password=self._password,
                               allow_agent=key_auth, look_for_keys=key_auth,
                               timeout=10, banner_timeout=10, auth_timeout=10, channel_timeout=10)
                self.clear_credentials()
                if cancelled.is_set(): return
                transport = client.get_transport()
                transport.set_keepalive(5)
                pc_ip = transport.sock.getsockname()[0]
                channel = transport.open_session(timeout=10)
                # Ctrl+C signals only this dedicated foreground process, never a name-wide kill.
                channel.get_pty(term='vt100')
                channel.exec_command(self.command(pc_ip))
                launched = True
                while not cancelled.is_set():
                    self._drain(channel)
                    if channel.exit_status_ready():
                        code = channel.recv_exit_status()
                        self.stop_confirmed = True
                        if code: raise RuntimeError(f'myRIO capture exited {code}: {self.diagnostics[-2000:]}')
                        return
                    if not transport.is_active():
                        raise RuntimeError('SSH connection lost; remote stop is unconfirmed.')
                    try:
                        packet, sender = udp.recvfrom(2048)
                        yield packet if sender[0] == self.host else None
                    except socket.timeout:
                        yield None
        except paramiko.AuthenticationException:
            raise RuntimeError('SSH authentication failed. Check username and password.') from None
        except paramiko.BadHostKeyException:
            raise RuntimeError('SSH host key changed. Verify device identity in a terminal.') from None
        except paramiko.SSHException:
            raise RuntimeError('SSH connection or host verification failed. Verify the host in a terminal.') from None
        finally:
            self.clear_credentials()
            try:
                if launched and not self.stop_confirmed:
                    channel.settimeout(2)
                    if not channel.exit_status_ready(): channel.sendall(b'\x03')
                    deadline = time.monotonic() + 6
                    while not channel.exit_status_ready() and time.monotonic() < deadline:
                        self._drain(channel)
                        time.sleep(.05)
                    self._drain(channel)
                    if not channel.exit_status_ready():
                        raise RuntimeError('Remote stop not confirmed. Check myRIO before restarting capture.')
                    code = channel.recv_exit_status()
                    self.stop_confirmed = True
                    if code not in (0, 130):
                        raise RuntimeError(f'myRIO exited {code}: {self.diagnostics[-2000:]}')
            finally:
                try:
                    if launched and self.stop_confirmed and self.retrieve_to is not None:
                        try: self._drain(channel)  # final [SUMMARY]/[FILE] lines
                        except Exception: pass
                        self._retrieve(client)
                finally:
                    if channel is not None: channel.close()
                    client.close()

    def _say(self, text):
        if self.progress:
            try: self.progress(text)
            except Exception: pass

    def _retrieve(self, client):
        """Download the log named by the device's '[FILE] <path> ...' line, verify its size."""
        local = self.retrieve_to
        tmp = local.with_name(local.name + '.download')
        try:
            found = REMOTE_LOG.findall(self.diagnostics)
            if not found:
                raise RuntimeError('device did not report a log file (see device output)')
            remote = found[-1]
            if local.exists(): raise FileExistsError(f'{local} already exists')
            sftp = client.open_sftp()
            try:
                size = sftp.stat(remote).st_size
                self._say(f'Downloading device log {remote} ({size / 1e6:.1f} MB)...')
                step = [0]
                def report(done, total):
                    pct = int(100 * done / total) if total else 100
                    if pct >= step[0] + 10: step[0] = pct; self._say(f'Downloading device log: {pct}%')
                sftp.get(remote, str(tmp), callback=report)
                if tmp.stat().st_size != size:
                    raise RuntimeError(f'download incomplete ({tmp.stat().st_size} of {size} bytes)')
                tmp.replace(local)
                self.device_log_remote, self.device_log_local = remote, local
                self.device_log_partial = remote.endswith('.part')
                if self.delete_after_retrieve and not self.device_log_partial:
                    sftp.remove(remote); self.device_log_deleted = True
            finally:
                sftp.close()
        except Exception as exc:
            self.retrieve_error = str(exc) or type(exc).__name__
            try:
                if tmp.exists(): tmp.unlink()
            except OSError: pass
