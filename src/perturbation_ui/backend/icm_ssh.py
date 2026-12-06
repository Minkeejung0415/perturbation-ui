"""SSH-managed ICM capture with UDP data; no Qt or experiment-control dependency."""
import io
import ipaddress
import math
from pathlib import Path
import re
import shlex
import socket
import threading
import time

from perturbation_ui.backend import myrio_link
from perturbation_ui.backend.myrio_playback import OutputMapping


REMOTE_LOG = re.compile(r'\[FILE\] (/home/admin/imu_logs/[A-Za-z0-9_.-]+\.(?:bin|part)) ')


class SshIcmSource:
    """Runs the device capture over SSH and, after a confirmed stop, downloads the
    device's binary log (the complete record) over the same SSH connection."""
    def __init__(self, host, user='admin', password=None, port=55010,
                 executable='/home/admin/icm20948_stream_v8', spi_khz=1000,
                 retrieve_to=None, delete_after_retrieve=False, ai_channels=(), ai_hz=1000,
                 ao_channel=None, ao_hz=1.0, ao_low_v=0.0, ao_high_v=5.0,
                 playback: OutputMapping | None = None, watchdog_ms=2000):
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
        # MXP B analog input channels (0..3) sampled on the myRIO clock with the IMU.
        self.ai_channels = tuple(sorted(set(int(c) for c in ai_channels)))
        if any(not 0 <= c <= 3 for c in self.ai_channels):
            raise ValueError('MXP B analog input channels must be 0..3')
        if not math.isfinite(ai_hz) or not 10 <= ai_hz <= 5000:
            raise ValueError('Analog sample rate must be between 10 and 5000 Hz')
        self.ai_hz = ai_hz
        # MXP B analog output square wave (icm20948_stream v7+); None = AO off (0 V).
        if ao_channel is not None:
            if ao_channel not in (0, 1):
                raise ValueError('MXP B analog output channel must be 0 (pin 2) or 1 (pin 4)')
            if not all(math.isfinite(v) for v in (ao_hz, ao_low_v, ao_high_v)) or not 0.01 <= ao_hz <= 500:
                raise ValueError('Analog output frequency must be between 0.01 and 500 Hz')
            if not (0 <= ao_low_v <= 5 and 0 <= ao_high_v <= 5):
                raise ValueError('Analog output voltages must be between 0 and 5 V')
            if ao_hz * 8 > ai_hz:
                raise ValueError(f'Analog output {ao_hz:g} Hz needs an analog rate of at least {ao_hz * 8:g} Hz')
        self.ao_channel, self.ao_hz, self.ao_low_v, self.ao_high_v = ao_channel, ao_hz, ao_low_v, ao_high_v
        # Perturbation playback (icm20948_stream v8+): the experiment uploads trials through
        # a PlaybackLink published while this capture runs. Exclusive with the square wave.
        if playback is not None:
            if ao_channel is not None:
                raise ValueError('Perturbation playback and the AO square wave both drive the analog output; choose one')
            if playback.channel not in (0, 1):
                raise ValueError('MXP B analog output channel must be 0 (pin 2) or 1 (pin 4)')
            if not (0 <= playback.min_v <= playback.safe_v <= playback.max_v <= 5):
                raise ValueError('Playback voltages need 0 <= min <= safe <= max <= 5 V')
            if watchdog_ms != 0 and not 200 <= watchdog_ms <= 60000:
                raise ValueError('Playback watchdog must be 0 (off) or 200..60000 ms')
        self.playback, self.watchdog_ms = playback, watchdog_ms
        self.link = None
        self._line_buffer = ''
        self._send_lock = threading.Lock()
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
        analog = (('--ai-b', ','.join(str(c) for c in self.ai_channels), '--ai-hz', f'{self.ai_hz:g}')
                  if self.ai_channels else ())
        if self.ao_channel is not None:
            if not self.ai_channels: analog += ('--ai-hz', f'{self.ai_hz:g}')
            analog += ('--ao-b', str(self.ao_channel),
                       '--ao-square', f'{self.ao_hz:g},{self.ao_low_v:g},{self.ao_high_v:g}')
        elif self.playback is not None:
            out = self.playback
            if not self.ai_channels: analog += ('--ai-hz', f'{self.ai_hz:g}')
            analog += ('--playback', '--ao-b', str(out.channel), '--ao-safe-v', f'{out.safe_v:g}',
                       '--ao-min-v', f'{out.min_v:g}', '--ao-max-v', f'{out.max_v:g}', '--watchdog-ms', str(self.watchdog_ms))
        return 'exec ' + ' '.join(shlex.quote(x) for x in (
            'env', 'LD_LIBRARY_PATH=/usr/local/natinst/lib', self.executable,
            '--run', '--aux-cycled', '--continuous', '--spi-khz', f'{self.spi_khz:g}', '--udp', f'{pc_ip}:{self.port}',
            '--out', '/home/admin/imu_logs', *analog))

    def _drain(self, channel):
        # PTY merges stderr into stdout. Drain both for test/non-PTY compatibility.
        for ready, receive in ((channel.recv_ready, channel.recv),
                               (channel.recv_stderr_ready, channel.recv_stderr)):
            for _ in range(8):
                if not ready(): break
                text = receive(32768).decode('utf-8', 'replace')
                self.diagnostics = (self.diagnostics + text)[-8192:]
                if self.link is not None:  # complete lines only: "[PLAY] ..." replies from the device
                    self._line_buffer += text
                    *lines, self._line_buffer = self._line_buffer.replace('\r', '').split('\n')
                    self._line_buffer = self._line_buffer[-4096:]
                    for line in lines:
                        if '[PLAY]' in line: self.link.on_line(line)

    def _send_line(self, channel, text):
        with self._send_lock:
            channel.sendall((text + '\n').encode('ascii'))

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
                sftp = None
                def upload(remote, data):
                    nonlocal sftp
                    if sftp is None: sftp = client.open_sftp()
                    sftp.putfo(io.BytesIO(data), remote)
                if self.playback is not None:
                    self.link = myrio_link.PlaybackLink(self.playback, self.ai_hz)
                    myrio_link.set_active(self.link)
                while not cancelled.is_set():
                    self._drain(channel)
                    if self.link is not None:
                        self.link.service(upload, lambda text: self._send_line(channel, text))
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
            if self.link is not None:  # the device returns the output to the safe voltage itself
                self.link.close('capture stopped' if cancelled.is_set() else 'capture session ended')
                myrio_link.clear_active(self.link)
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
