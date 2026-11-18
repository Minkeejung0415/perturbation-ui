"""Read the myRIO's authoritative icm20948_stream binary log and convert it to CSV.

The device log is complete by construction (every FIFO sample and magnetometer
conversion, or an explicit loss event). The UDP CSV is only a live copy.
Format: 256-byte header, then 32-byte little-endian records (records.h in
myRIO-EVS/examples/icm20948_stream). No Qt dependency.
"""
from __future__ import annotations

import csv
from pathlib import Path
import struct

import numpy as np

from perturbation_ui.backend.icm_stream import CSV_HEADER

RECORD = np.dtype([('type', 'u1'), ('flags', 'u1'), ('code', '<u2'), ('seq', '<u4'),
                   ('t', '<i8'), ('v', '<i2', 7), ('pad', '<u2')])
assert RECORD.itemsize == 32
IMU, MAG, EVENT, CONFIG = 1, 2, 3, 4
AFTER_GAP = 4
EVENT_NAMES = {1: 'START', 2: 'FIFO_OVERFLOW', 3: 'FIFO_RESYNC', 4: 'SLV0_NACK', 5: 'DISK_DROP',
               6: 'STOP', 7: 'LATE_POLL', 8: 'MAG_SKIP', 9: 'MAG_TIMEOUT'}
LOSS_EVENTS = {2: 'IMU samples lost (FIFO overflow)', 3: 'IMU batch discarded (misaligned FIFO)',
               4: 'magnetometer I2C NACK', 5: 'records dropped before disk',
               8: 'magnetometer conversion lost'}


def read_header(data: bytes) -> dict:
    if len(data) < 256 or data[:12] != b'ICM20948LOG\0':
        raise ValueError('Not an icm20948_stream device log')
    version, header_size, record_size = struct.unpack_from('<3I', data, 12)
    if header_size != 256 or record_size != 32 or version not in (1, 2):
        raise ValueError('Unsupported device log format')
    odr, accel, gyro, mag = struct.unpack_from('<4d', data, 24)
    h = {'version': version, 'odr_hz': odr, 'accel_lsb_per_g': accel, 'gyro_lsb_per_dps': gyro,
         'mag_ut_per_lsb': mag, 'build': data[112:144].split(b'\0')[0].decode('ascii', 'replace'),
         'mag_policy': struct.unpack_from('<I', data, 152)[0] if version == 2 else 0}
    if not all(v > 0 for v in (odr, accel, gyro, mag)):
        raise ValueError('Device log has invalid scale factors')
    return h


def check(header: dict, rec: np.ndarray, trailing: int) -> list[str]:
    """Return problems that mean the log is not a complete record; [] means complete."""
    issues = []
    if trailing: issues.append(f'trailing partial record ({trailing} bytes): recording was cut off')
    for kind, label in ((IMU, 'IMU'), (MAG, 'magnetometer')):
        seq = rec['seq'][rec['type'] == kind].astype(np.int64)
        if len(seq) and (seq[0] != 0 or np.any(np.diff(seq) != 1)):
            issues.append(f'{label} sequence is not contiguous')
    stops = np.flatnonzero((rec['type'] == EVENT) & (rec['code'] == 6))
    if not len(stops) or stops[-1] != len(rec) - 1:
        issues.append('no final STOP record: capture did not end cleanly')
    else:
        a, b = rec.view(np.uint8).reshape(-1, 32)[stops[-1], 16:24].copy().view('<i4')
        if a != np.count_nonzero(rec['type'] == IMU) or b != np.count_nonzero(rec['type'] == MAG):
            issues.append('STOP counts do not match the recorded rows')
    events = rec['code'][rec['type'] == EVENT]
    for code, what in LOSS_EVENTS.items():
        n = int(np.count_nonzero(events == code))
        if n: issues.append(f'{what}: {n} event(s)')
    gaps = int(np.count_nonzero((rec['type'] == IMU) & (rec['flags'] & AFTER_GAP != 0)))
    if gaps: issues.append(f'IMU gap flags: {gaps}')
    if header['mag_policy'] != 2:
        issues.append('older capture build: magnetometer completeness was not tracked')
    return issues


def convert(log_path: Path, csv_path: Path) -> dict:
    """Write the device log as CSV (same columns as the UDP CSV); return a summary."""
    data = Path(log_path).read_bytes()
    header = read_header(data)
    body = data[256:]
    trailing = len(body) % 32
    rec = np.frombuffer(body[:len(body) - trailing], dtype=RECORD)
    a_s, g_s, m_s = header['accel_lsb_per_g'], header['gyro_lsb_per_dps'], header['mag_ut_per_lsb']
    events32 = rec.view(np.uint8).reshape(-1, 32)[:, 16:32].copy().view('<i4') if len(rec) else np.zeros((0, 4), '<i4')
    csv_path = Path(csv_path)
    tmp = csv_path.with_name(csv_path.name + '.partial')
    with tmp.open('x', newline='', encoding='utf-8') as fh:
        w = csv.writer(fh)
        w.writerow(CSV_HEADER)
        types, flags, codes, seqs = rec['type'].tolist(), rec['flags'].tolist(), rec['code'].tolist(), rec['seq'].tolist()
        times, vals, ev = (rec['t'] / 1e9).tolist(), rec['v'].tolist(), events32.tolist()
        blank = [''] * 17
        for i, kind in enumerate(types):
            row = ['', seqs[i], f'{times[i]:.9f}'] + blank
            row[12] = flags[i]
            v = vals[i]
            if kind == IMU:
                row[0] = 'imu'
                row[3:9] = [v[0] / a_s, v[1] / a_s, v[2] / a_s, v[3] / g_s, v[4] / g_s, v[5] / g_s]
            elif kind == MAG:
                row[0] = 'mag'
                row[9:12] = [v[0] * m_s, v[1] * m_s, v[2] * m_s]
                row[13:15] = [v[3] & 0xff, v[4] & 0xff]
            elif kind == EVENT:
                row[0] = 'event'
                row[15:20] = [codes[i], *ev[i]]
            else:
                continue  # CONFIG: scales are already applied
            w.writerow(row)
    tmp.replace(csv_path)
    issues = check(header, rec, trailing)
    imu = int(np.count_nonzero(rec['type'] == IMU)); mag = int(np.count_nonzero(rec['type'] == MAG))
    imu_t = rec['t'][rec['type'] == IMU]; mag_t = rec['t'][rec['type'] == MAG]
    rate = lambda t, n: (n - 1) / ((t[-1] - t[0]) / 1e9) if n > 1 and t[-1] > t[0] else 0.0
    return {'imu': imu, 'mag': mag, 'imu_hz': rate(imu_t, imu), 'mag_hz': rate(mag_t, mag),
            'issues': issues, 'complete': not issues, 'build': header['build'], 'csv': csv_path}
