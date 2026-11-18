"""Bounded diagnostic telemetry, independent of experiment control and Qt."""
from __future__ import annotations
from abc import ABC, abstractmethod
import itertools
import csv
import math
from pathlib import Path
import queue
import re
import subprocess
import tempfile
import threading
import time

HEADER = "sample,read_start_s,read_end_s,ax_g,ay_g,az_g"
CHANNELS = (("ax_g", "X", "g"), ("ay_g", "Y", "g"), ("az_g", "Z", "g"))

class StreamParser:
    def __init__(self):
        self.header = False
        self.previous = None

    def parse(self, line):
        fields = line.strip().lstrip("\ufeff")
        if not self.header:
            if fields != HEADER:
                raise ValueError("Expected accelerometer CSV header: " + fields[:160])
            self.header = True
            return None
        fields = next(csv.reader([fields]))
        if len(fields) != 6:
            raise ValueError("Expected six CSV columns")
        row = (int(fields[0]), *(float(v) for v in fields[1:]))
        if not all(math.isfinite(v) for v in row[1:]) or row[1] < 0 or row[2] < row[1]:
            raise ValueError("Invalid sensor value or read timestamp")
        expected = 0 if self.previous is None else self.previous[0] + 1
        if row[0] != expected or (self.previous and row[1] < self.previous[2]):
            raise ValueError("Missing/out-of-order sample or timestamp")
        self.previous = row
        return row

class TelemetrySource(ABC):
    @abstractmethod
    def lines(self, cancelled: threading.Event):
        """Yield CSV lines; raise on transport/device failure. Must observe cancellation."""

class SimulatedSource(TelemetrySource):
    def __init__(self, count=200, period=.05):
        self.count, self.period = count, period
        self.duration = None if count is None else count * .05
        self.stop_confirmed = True

    def lines(self, cancelled):
        yield HEADER
        for i in (itertools.count() if self.count is None else range(self.count)):
            if cancelled.is_set():
                return
            t = i * .05
            angle = .7 * math.sin(t)
            yield f"{i},{t},{t+.00001},{math.sin(angle)},0,{math.cos(angle)}"
            if cancelled.wait(self.period):
                return

class SshSource(TelemetrySource):
    def __init__(self, host="172.16.0.1", user="admin", duration=10):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]*", host):
            raise ValueError("Enter a hostname or IPv4 address")
        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", user):
            raise ValueError("Invalid SSH username")
        if duration is not None and (not math.isfinite(duration) or not 0 < duration <= 31536000):
            raise ValueError("Duration must be positive or continuous")
        self.duration = duration
        self.stop_confirmed = False
        self.host, self.user = host, user

    def command(self):
        return ["ssh", "-T", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
                "-o", "ConnectTimeout=10", "-o", "ServerAliveInterval=5",
                "-o", "ServerAliveCountMax=3", f"{self.user}@{self.host}",
                "env LD_LIBRARY_PATH=/usr/local/natinst/lib /home/admin/accel_test --run --control-stdin "
                + ("--continuous" if self.duration is None else f"--duration {self.duration:g}")]

    def lines(self, cancelled):
        # stderr is kept off the CSV channel; no password prompt inside a GUI process.
        with tempfile.TemporaryFile() as errors:
            process = subprocess.Popen(self.command(), stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=errors, text=True, encoding="utf-8",
                errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            pending = queue.Queue(maxsize=512)
            reader_stop = threading.Event()
            def reader():
                try:
                    for line in process.stdout:
                        while not reader_stop.is_set():
                            try:
                                pending.put(line, timeout=.1)
                                break
                            except queue.Full:
                                pass
                finally:
                    # Sentinel is optional: the consumer also checks process completion.
                    try:
                        pending.put(None, timeout=.1)
                    except queue.Full:
                        pass
            thread = threading.Thread(target=reader, daemon=True)
            thread.start()
            last = time.monotonic()
            sent = 0.0
            stopping = None
            try:
                while True:
                    now = time.monotonic()
                    if cancelled.is_set() and stopping is None:
                        process.stdin.write("S"); process.stdin.flush()
                        stopping = now
                    elif stopping is None and now - sent > 1:
                        process.stdin.write("P"); process.stdin.flush(); sent = now
                    if stopping is not None and now - stopping > 6:
                        raise TimeoutError("Remote stop not confirmed; check myRIO before restarting.")
                    try:
                        line = pending.get(timeout=.1)
                    except queue.Empty:
                        if process.poll() is not None and not thread.is_alive():
                            break
                        if time.monotonic() - last > 20:
                            raise TimeoutError("No data for 20 seconds. Check RIO Wi-Fi and power.")
                        continue
                    if line is None:
                        break
                    last = time.monotonic()
                    yield line
                code = process.wait(timeout=5)
                self.stop_confirmed = code == 0
                if code:
                    errors.seek(0)
                    detail = errors.read(8192).decode("utf-8", "replace").strip()
                    raise RuntimeError(f"SSH/device exited {code}: {detail}")
            finally:
                reader_stop.set()
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()
                thread.join(timeout=2)
                process.stdout.close()
                process.stdin.close()

class PasswordSshSource(SshSource):
    """In-memory password authentication, including SSH keyboard-interactive fallback."""
    def __init__(self, host="172.16.0.1", user="admin", password="", duration=10):
        super().__init__(host, user, duration)
        self._password = password

    def clear_credentials(self):
        self._password = None

    def lines(self, cancelled):
        import paramiko
        client = paramiko.SSHClient()
        channel = None
        try:
            known_hosts = Path.home() / ".ssh" / "known_hosts"
            if not known_hosts.is_file():
                raise RuntimeError("Verify this myRIO host first with ssh in a terminal, then retry.")
            client.load_host_keys(str(known_hosts))
            client.set_missing_host_key_policy(paramiko.RejectPolicy())
            if cancelled.is_set():
                return
            client.connect(self.host, username=self.user, password=self._password,
                allow_agent=False, look_for_keys=False, timeout=10,
                banner_timeout=10, auth_timeout=10, channel_timeout=10)
            self.clear_credentials()
            if cancelled.is_set():
                return
            transport = client.get_transport()
            transport.set_keepalive(5)
            channel = transport.open_session(timeout=10)
            channel.exec_command(self.command()[-1])
            buffer = b""
            last = time.monotonic()
            sent = 0.0
            stopping = None
            while True:
                now = time.monotonic()
                if cancelled.is_set() and stopping is None:
                    channel.sendall(b"S")
                    stopping = now
                elif stopping is None and now - sent > 1:
                    channel.sendall(b"P"); sent = now
                if stopping is not None and now - stopping > 6:
                    raise TimeoutError("Remote stop not confirmed; check myRIO before restarting.")
                if channel.recv_ready():
                    chunk = channel.recv(32768)
                    last = time.monotonic()
                    buffer += chunk
                    if len(buffer) > 65536:
                        raise RuntimeError("Invalid oversized CSV line")
                    while b"\n" in buffer:
                        line, buffer = buffer.split(b"\n", 1)
                        yield line.decode("utf-8", "strict")
                # Drain diagnostics to avoid a blocked remote stderr stream.
                if channel.recv_stderr_ready():
                    channel.recv_stderr(32768)
                if channel.exit_status_ready() and not channel.recv_ready():
                    code = channel.recv_exit_status()
                    if code:
                        raise RuntimeError("Device rejected capture options (exit 2). Upload the duration-capable accel_test executable." if code == 2 else f"SSH/device exited {code}; recording may be partial.")
                    self.stop_confirmed = True
                    if buffer:
                        yield buffer.decode("utf-8", "strict")
                    return
                if not transport.is_active():
                    raise RuntimeError("SSH connection lost; recording may be partial.")
                if time.monotonic() - last > 20:
                    raise TimeoutError("No data for 20 seconds. Check RIO Wi-Fi and power.")
                time.sleep(.02)
        except paramiko.AuthenticationException:
            raise RuntimeError("Authentication failed. Check username and password.") from None
        except paramiko.BadHostKeyException:
            raise RuntimeError("SSH host key changed. Verify the device identity in a terminal.") from None
        except paramiko.SSHException:
            raise RuntimeError("SSH negotiation or host verification failed. Verify this host with ssh in a terminal.") from None
        except OSError:
            raise RuntimeError("SSH connection failed. Check RIO Wi-Fi, address and power.") from None
        finally:
            self.clear_credentials()
            if channel is not None:
                channel.close()
            client.close()

class CaptureSession:
    def __init__(self, source: TelemetrySource, destination: Path):
        self.source, self.destination = source, Path(destination)
        self.events = queue.Queue()
        self.cancelled = threading.Event()
        self.thread = None

    def start(self):
        if self.thread is not None:
            raise RuntimeError("Capture already started")
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def stop(self):
        self.cancelled.set()

    def _run(self):
        count = 0
        parser = StreamParser()
        lines = None
        outcome = None
        output = None
        try:
            if self.destination.exists():
                raise FileExistsError("CSV already exists; choose a new filename")
            lines = self.source.lines(self.cancelled)
            for line in lines:
                row = parser.parse(line)
                if row is None:
                    continue
                if output is None:
                    output = self.destination.open("x", newline="", encoding="utf-8")
                    writer = csv.writer(output)
                    writer.writerow(HEADER.split(","))
                writer.writerow(row)
                output.flush()
                count += 1
                self.events.put(("sample", row))
            if self.cancelled.is_set():
                outcome = ("stopped", f"{count} samples saved. " + ("Stop confirmed." if getattr(self.source, "stop_confirmed", False) else "Remote stop is not confirmed."))
            elif not count:
                raise ValueError("Stream ended without samples")
            else:
                duration = getattr(self.source, "duration", 10)
                reached_end = duration is not None and parser.previous[1] >= max(0, duration - .25)
                kind = "complete" if reached_end else "partial"
                outcome = (kind, f"{count} samples saved" + (" (stream ended early)" if kind == "partial" else ""))
        except Exception as exc:
            outcome = ("error", f"{exc} ? {count} samples saved")
        finally:
            if output is not None:
                output.close()
                if count == 0:
                    self.destination.unlink(missing_ok=True)
            if lines is not None:
                close = getattr(lines, "close", None)
                if close:
                    try:
                        close()
                    except Exception as exc:
                        outcome = ("error", f"Cleanup failed: {exc}; {count} samples saved")
            clear = getattr(self.source, "clear_credentials", None)
            if clear:
                clear()
            self.events.put(outcome)
