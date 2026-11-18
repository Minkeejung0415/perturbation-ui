"""Receive myRIO ICMU v1 telemetry independently of experiment execution and Qt.

The myRIO binary log is authoritative. UDP CSV is a potentially lossy live copy.
Timestamps are device estimates; v5+ logs one magnetic record per conversion.
"""
from __future__ import annotations

import csv
import ipaddress
import math
from pathlib import Path
import queue
import socket
import struct
import threading
import time
from typing import Protocol

PACKET = struct.Struct('<4sHHIHHq')
RECORD = struct.Struct('<BBHIq7hH')
CONFIG = struct.Struct('<BBHIq4f')
CSV_HEADER = ('kind', 'seq', 't_est_s', 'ax_g', 'ay_g', 'az_g',
              'gx_dps', 'gy_dps', 'gz_dps', 'mx_uT', 'my_uT', 'mz_uT',
              'flags', 'st1', 'st2', 'event_code', 'event_a', 'event_b', 'event_c', 'event_d')


def decode_packet(data):
    if len(data) < PACKET.size:
        raise ValueError('Short ICMU header')
    magic, version, size, seq, count, dropped, _ = PACKET.unpack_from(data)
    if magic != b'ICMU' or version != 1 or size != 32 or not 1 <= count <= 44 or len(data) != 24 + count * 32:
        raise ValueError('Invalid ICMU packet')
    rows = []
    for offset in range(24, len(data), 32):
        kind, flags, code, rseq, stamp, *values = RECORD.unpack_from(data, offset)
        if kind == 4:
            _, _, ver, _, _, odr, accel, gyro, mag = CONFIG.unpack_from(data, offset)
            if ver != 1 or not all(math.isfinite(v) and v > 0 for v in (odr, accel, gyro, mag)):
                raise ValueError('Invalid ICMU scales')
            rows.append(('config', (accel, gyro, mag)))
        elif kind in (1, 2, 3):
            payload = struct.unpack_from('<4i', data, offset + 16) if kind == 3 else values[:7]
            rows.append((kind, flags, code, rseq, stamp / 1e9, payload))
        else:
            raise ValueError('Unknown ICMU record')
    return seq, dropped, rows


class PacketSource(Protocol):
    def packets(self, cancelled: threading.Event):
        """Yield datagrams or None on a short receive timeout; respect cancellation."""


class UdpSource:
    def __init__(self, host: str, port: int = 55010):
        self.host = str(ipaddress.IPv4Address(host))
        if not 1 <= port <= 65535:
            raise ValueError('UDP port must be between 1 and 65535')
        self.port = port
        self.ready = threading.Event()

    def packets(self, cancelled):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 << 20)
            sock.bind(('0.0.0.0', self.port))
            sock.settimeout(.2)
            self.ready.set()
            while not cancelled.is_set():
                try:
                    data, sender = sock.recvfrom(2048)
                    yield data if sender[0] == self.host else None
                except socket.timeout:
                    yield None


class IcmCaptureSession:
    """Disk writes precede bounded display delivery; GUI lag cannot block reception."""
    def __init__(self, source: PacketSource, destination: Path, duration=None, timeout=10):
        self.source, self.destination = source, Path(destination)
        self.duration, self.timeout = duration, timeout
        self.events = queue.Queue(maxsize=256)
        self.cancelled = threading.Event()
        self.thread = None
        self.packet_loss = self.sender_drops = self.invalid_packets = 0
        self.out_of_order = self.unscaled = self.display_drops = 0

    def start(self):
        if self.thread is not None:
            raise RuntimeError('Capture already started')
        if hasattr(self.source, 'progress'):
            self.source.progress = lambda text: self._emit(('status', text))
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def stop(self):
        self.cancelled.set()

    def _emit(self, event):
        try:
            self.events.put_nowait(event)
        except queue.Full:
            try: self.events.get_nowait()
            except queue.Empty: pass
            self.display_drops += 1
            self.events.put_nowait(event)

    def _run(self):
        output = stream = None
        samples = 0
        last_seq = scales = None
        last_valid = time.monotonic()
        first_sample = None
        first_yield = True
        terminal = ('stopped', 'Receiver stopped; device recording is controlled separately.')
        try:
            if self.destination.exists():
                raise FileExistsError('CSV already exists; choose another filename')
            stream = self.source.packets(self.cancelled)
            for packet in stream:
                now = time.monotonic()
                if first_yield:
                    last_valid = now; first_yield = False
                if self.cancelled.is_set(): break
                if first_sample is not None and self.duration is not None and now - first_sample >= self.duration:
                    terminal = ('complete', 'Receiver duration reached; device recording may still be running.')
                    break
                if now - last_valid > self.timeout:
                    raise TimeoutError('No valid ICM stream for 10 seconds. Check device capture, IP and UDP firewall.')
                if packet is None: continue
                try: seq, dropped, records = decode_packet(packet)
                except ValueError:
                    self.invalid_packets += 1
                    continue
                if last_seq is not None:
                    delta = (seq - last_seq) & 0xffffffff
                    if delta == 0 or delta >= 0x80000000:
                        if seq == 0 and last_seq > 0:
                            raise RuntimeError('Sender restarted or packet zero arrived late; start a new recording.')
                        self.out_of_order += 1
                        continue
                    self.packet_loss += delta - 1
                last_seq = seq
                self.sender_drops += dropped
                batch = []
                stop_seen = False
                for rec in records:
                    if rec[0] == 'config':
                        scales = rec[1]
                        continue
                    kind, flags, code, rseq, stamp, values = rec
                    if kind in (1, 2) and scales is None:
                        self.unscaled += 1
                        continue
                    row = ['imu' if kind == 1 else 'mag' if kind == 2 else 'event', rseq, stamp] + [''] * 17
                    row[12] = flags
                    if kind == 1:
                        vals = tuple(v / scales[0 if i < 3 else 1] for i, v in enumerate(values[:6]))
                        row[3:9] = vals
                        batch.append(('imu', (rseq, stamp, *vals)))
                    elif kind == 2:
                        vals = tuple(v * scales[2] for v in values[:3])
                        row[9:12] = vals
                        row[13:15] = values[3:5]
                        batch.append(('mag', (rseq, stamp, *vals)))
                    else:
                        row[15:20] = [code, *values]
                        stop_seen |= code == 6
                    if kind in (1, 2):
                        samples += 1
                        last_valid = now
                        if first_sample is None: first_sample = now
                        if output is None:
                            output = self.destination.open('x', newline='', encoding='utf-8')
                            writer = csv.writer(output)
                            writer.writerow(CSV_HEADER)
                    if output is not None: writer.writerow(row)
                if output is not None: output.flush()
                if batch: self._emit(('icm_batch', batch))
                if stop_seen:
                    terminal = ('complete', 'Device STOP received; UDP completeness is not guaranteed.')
                    break
            if samples == 0 and not self.cancelled.is_set():
                raise ValueError('Stream ended without sensor samples; no CSV created')
        except Exception as exc:
            terminal = ('error', str(exc))
        finally:
            try:
                if output is not None: output.close()
            except OSError as exc:
                terminal = ('error', f'CSV close failed: {exc}')
            try:
                if stream is not None and hasattr(stream, 'close'): stream.close()
            except Exception as exc:
                terminal = ('error', f'Receiver cleanup failed: {exc}')
            clear = getattr(self.source, 'clear_credentials', None)
            if clear: clear()
            if hasattr(self.source, 'stop_confirmed'):
                if self.source.stop_confirmed:
                    if terminal[0] != 'error':
                        terminal = (terminal[0], 'myRIO process exit confirmed; UDP completeness is not guaranteed.')
                elif terminal[0] != 'error':
                    terminal = ('error', 'Remote stop is not confirmed; check myRIO before restarting.')
            detail = (f'{terminal[1]} {samples} sensor rows saved; packet gaps={self.packet_loss}, '
                      f'sender drops={self.sender_drops}, invalid={self.invalid_packets}, '
                      f'old/duplicate={self.out_of_order}, before scales={self.unscaled}, '
                      f'display batches skipped={self.display_drops}.')
            detail += self._device_log_report()
            self._emit((terminal[0], detail))

    def _device_log_report(self):
        """Convert the downloaded device log (complete record) and describe the result."""
        if getattr(self.source, 'retrieve_to', None) is None:
            return ''
        error = getattr(self.source, 'retrieve_error', None)
        local = getattr(self.source, 'device_log_local', None)
        if local is None:
            return f' DEVICE LOG NOT DOWNLOADED: {error or "capture did not finish"}; copy it from /home/admin/imu_logs with scp.'
        from perturbation_ui.backend.icm_device_log import convert
        self._emit(('status', f'Converting device log {local.name} to CSV...'))
        try:
            s = convert(local, local.with_suffix('.csv'))
        except Exception as exc:
            return f' Device log downloaded to {local} but conversion failed: {exc}'
        verdict = ('COMPLETE: every IMU sample and magnetometer conversion recorded'
                   if s['complete'] else 'NOT COMPLETE: ' + '; '.join(s['issues']))
        where = ' (deleted from myRIO)' if getattr(self.source, 'device_log_deleted', False) else ''
        partial = ' [device reported a PARTIAL recording]' if getattr(self.source, 'device_log_partial', False) else ''
        return (f' | DEVICE LOG{partial}: {s["imu"]} IMU ({s["imu_hz"]:.1f} Hz), {s["mag"]} magnetometer '
                f'({s["mag_hz"]:.1f} Hz). {verdict}. -> {s["csv"]}{where}')
