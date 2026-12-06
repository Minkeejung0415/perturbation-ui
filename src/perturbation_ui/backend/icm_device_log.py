"""Read the myRIO's authoritative icm20948_stream binary log and convert it to CSV.

The device log is complete by construction (every FIFO sample and magnetometer
conversion, or an explicit loss event). The UDP CSV is only a live copy.
Format: 256-byte header, then 32-byte little-endian records (records.h in
myRIO-EVS/examples/icm20948_stream). No Qt dependency.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path
import struct

import numpy as np

from perturbation_ui.backend.icm_stream import AI_COLUMNS, CSV_HEADER, ai_volts

RECORD = np.dtype([('type', 'u1'), ('flags', 'u1'), ('code', '<u2'), ('seq', '<u4'),
                   ('t', '<i8'), ('v', '<i2', 7), ('pad', '<u2')])
assert RECORD.itemsize == 32
IMU, MAG, EVENT, CONFIG, AI = 1, 2, 3, 4, 5
AFTER_GAP = 4
EVENT_NAMES = {1: 'START', 2: 'FIFO_OVERFLOW', 3: 'FIFO_RESYNC', 4: 'SLV0_NACK', 5: 'DISK_DROP',
               6: 'STOP', 7: 'LATE_POLL', 8: 'MAG_SKIP', 9: 'MAG_TIMEOUT', 10: 'AI_STOP', 11: 'AI_GAP', 12: 'AO_SET',
               13: 'PLAY_LOADED', 14: 'PLAY_START', 15: 'PLAY_END', 16: 'PLAY_STEP'}
PLAY_ABORT_REASONS = {1: 'abort command', 2: 'watchdog', 3: 'PC link lost', 4: 'program stopping'}
LOSS_EVENTS = {2: 'IMU samples lost (FIFO overflow)', 3: 'IMU batch discarded (misaligned FIFO)',
               4: 'magnetometer I2C NACK', 5: 'records dropped before disk',
               8: 'magnetometer conversion lost', 11: 'analog input sample periods missed'}


def read_header(data: bytes) -> dict:
    if len(data) < 256 or data[:12] != b'ICM20948LOG\0':
        raise ValueError('Not an icm20948_stream device log')
    version, header_size, record_size = struct.unpack_from('<3I', data, 12)
    if header_size != 256 or record_size != 32 or version not in (1, 2):
        raise ValueError('Unsupported device log format')
    odr, accel, gyro, mag = struct.unpack_from('<4d', data, 24)
    h = {'version': version, 'odr_hz': odr, 'accel_lsb_per_g': accel, 'gyro_lsb_per_dps': gyro,
         'mag_ut_per_lsb': mag, 'build': data[112:144].split(b'\0')[0].decode('ascii', 'replace'),
         'mag_policy': struct.unpack_from('<I', data, 152)[0] if version == 2 else 0,
         'ai_mask': struct.unpack_from('<I', data, 156)[0] if version == 2 else 0,
         'ai_hz': struct.unpack_from('<f', data, 160)[0] if version == 2 else 0.0}
    if not all(v > 0 for v in (odr, accel, gyro, mag)):
        raise ValueError('Device log has invalid scale factors')
    return h


def check(header: dict, rec: np.ndarray, trailing: int) -> list[str]:
    """Return problems that mean the log is not a complete record; [] means complete."""
    issues = []
    if trailing: issues.append(f'trailing partial record ({trailing} bytes): recording was cut off')
    for kind, label in ((IMU, 'IMU'), (MAG, 'magnetometer'), (AI, 'analog input')):
        seq = rec['seq'][rec['type'] == kind].astype(np.int64)
        if len(seq) and (seq[0] != 0 or np.any(np.diff(seq) != 1)):
            issues.append(f'{label} sequence is not contiguous')
    # Two streams share the file, each closed by its own end record that must
    # follow all of its rows: sensor (IMU/MAG) -> STOP, analog (AI) -> AI_STOP.
    def last(mask):
        idx = np.flatnonzero(mask)
        return int(idx[-1]) if len(idx) else -1
    def payload(i):
        return rec.view(np.uint8).reshape(-1, 32)[i, 16:24].copy().view('<i4')
    stop = last((rec['type'] == EVENT) & (rec['code'] == 6))
    if stop < 0 or stop < last(np.isin(rec['type'], (IMU, MAG))):
        issues.append('no final STOP record: capture did not end cleanly')
    else:
        a, b = payload(stop)
        if a != np.count_nonzero(rec['type'] == IMU) or b != np.count_nonzero(rec['type'] == MAG):
            issues.append('STOP counts do not match the recorded rows')
    ai_rows = int(np.count_nonzero(rec['type'] == AI))
    ai_stop = last((rec['type'] == EVENT) & (rec['code'] == 10))
    if ai_rows or ai_stop >= 0:
        if ai_stop < last(rec['type'] == AI):
            issues.append('no final AI_STOP record: analog capture did not end cleanly')
        elif payload(ai_stop)[0] != ai_rows:
            issues.append('AI_STOP count does not match the recorded analog rows')
    events = rec['code'][rec['type'] == EVENT]
    for code, what in LOSS_EVENTS.items():
        n = int(np.count_nonzero(events == code))
        if n: issues.append(f'{what}: {n} event(s)')
    gaps = int(np.count_nonzero((rec['type'] == IMU) & (rec['flags'] & AFTER_GAP != 0)))
    if gaps: issues.append(f'IMU gap flags: {gaps}')
    if header['mag_policy'] != 2:
        issues.append('older capture build: magnetometer completeness was not tracked')
    return issues


BASELINE_S = 3.0
BASELINE_GYRO_DEV_DPS = 5.0  # max |gyro - median| per axis while "still" (rest noise ~0.2 dps rms)
BASELINE_ACCEL_STD_G = 0.02  # max accel std per axis while "still" (rest noise ~3.5 mg rms)
CAL_COLUMNS = ('gx_cal_dps', 'gy_cal_dps', 'gz_cal_dps',   # gyro minus rest bias
               'ax_rel_g', 'ay_rel_g', 'az_rel_g',         # accel change from starting pose (incl. gravity)
               'mx_rel_uT', 'my_rel_uT', 'mz_rel_uT')      # field change from start


def baseline(rec: np.ndarray, a_s: float, g_s: float, m_s: float, seconds: float = BASELINE_S) -> dict:
    """Rest baseline from the first `seconds` of IMU data (device clock).

    Gyro: the mean is the zero-rate bias (a true calibration while still).
    Accel/mag: the mean is the starting reading; one pose cannot separate sensor
    offset from gravity or hard-iron from Earth's field, so these give change-
    from-start values, valid while orientation is unchanged.
    The window must be still, otherwise nothing is applied.
    """
    imu = rec[rec['type'] == IMU]; mag = rec[rec['type'] == MAG]
    out = {'seconds': seconds, 'valid': False}
    if not len(imu):
        out['reason'] = 'no IMU samples'; return out
    t0 = int(imu['t'][0]); end = t0 + int(seconds * 1e9)
    if int(imu['t'][-1]) < end:
        out['reason'] = f'recording shorter than {seconds:g} s'; return out
    v = imu['v'][imu['t'] < end].astype(np.float64)
    acc, gyr = v[:, :3] / a_s, v[:, 3:6] / g_s
    dev = np.abs(gyr - np.median(gyr, axis=0)).max(axis=0); astd = acc.std(axis=0)
    mw = mag['v'][(mag['t'] >= t0) & (mag['t'] < end), :3].astype(np.float64) * m_s
    out.update({'start_s': t0 / 1e9, 'imu_samples': len(v), 'mag_samples': len(mw),
                'gyro_bias_dps': gyr.mean(axis=0).tolist(), 'accel_rest_g': acc.mean(axis=0).tolist(),
                'mag_rest_uT': mw.mean(axis=0).tolist() if len(mw) else None,
                'gyro_peak_deviation_dps': dev.tolist(), 'accel_std_g': astd.tolist()})
    if np.any(dev >= BASELINE_GYRO_DEV_DPS) or np.any(astd >= BASELINE_ACCEL_STD_G):
        out['reason'] = f'sensor moved during the first {seconds:g} s; baseline not applied'
    elif out['mag_rest_uT'] is None:
        out['reason'] = 'no magnetometer data in the baseline window'
    else:
        out['valid'] = True
    return out


def convert(log_path: Path, csv_path: Path, calibration=None) -> dict:
    """Write the device log as CSV (UDP CSV columns + baseline-corrected columns);
    raw values are never modified. Writes <csv stem>_calibration.json. Returns a summary."""
    data = Path(log_path).read_bytes()
    header = read_header(data)
    body = data[256:]
    trailing = len(body) % 32
    rec = np.frombuffer(body[:len(body) - trailing], dtype=RECORD)
    a_s, g_s, m_s = header['accel_lsb_per_g'], header['gyro_lsb_per_dps'], header['mag_ut_per_lsb']
    events32 = rec.view(np.uint8).reshape(-1, 32)[:, 16:32].copy().view('<i4') if len(rec) else np.zeros((0, 4), '<i4')
    base = calibration if calibration is not None else baseline(rec, a_s, g_s, m_s)
    ok = base['valid']
    gb = base.get('gyro_bias_dps') or [0, 0, 0]; ab = base.get('accel_rest_g') or [0, 0, 0]
    mb = base.get('mag_rest_uT') or [0, 0, 0]
    csv_path = Path(csv_path)
    tmp = csv_path.with_name(csv_path.name + '.partial')
    with tmp.open('x', newline='', encoding='utf-8') as fh:
        w = csv.writer(fh)
        w.writerow(CSV_HEADER + CAL_COLUMNS + AI_COLUMNS)
        types, flags, codes, seqs = rec['type'].tolist(), rec['flags'].tolist(), rec['code'].tolist(), rec['seq'].tolist()
        times, vals, ev = (rec['t'] / 1e9).tolist(), rec['v'].tolist(), events32.tolist()
        blank = [''] * (17 + len(CAL_COLUMNS) + len(AI_COLUMNS))
        for i, kind in enumerate(types):
            row = ['', seqs[i], f'{times[i]:.9f}'] + blank
            row[12] = flags[i]
            v = vals[i]
            if kind == IMU:
                row[0] = 'imu'
                ax, ay, az, gx, gy, gz = v[0] / a_s, v[1] / a_s, v[2] / a_s, v[3] / g_s, v[4] / g_s, v[5] / g_s
                row[3:9] = [ax, ay, az, gx, gy, gz]
                if ok: row[20:26] = [gx - gb[0], gy - gb[1], gz - gb[2], ax - ab[0], ay - ab[1], az - ab[2]]
            elif kind == MAG:
                row[0] = 'mag'
                mx, my, mz = v[0] * m_s, v[1] * m_s, v[2] * m_s
                row[9:12] = [mx, my, mz]
                row[13:15] = [v[3] & 0xff, v[4] & 0xff]
                if ok: row[26:29] = [mx - mb[0], my - mb[1], mz - mb[2]]
            elif kind == AI:
                row[0] = 'ai'
                row[29:34] = ["" if x is None else x for x in ai_volts(v)]
            elif kind == EVENT:
                row[0] = 'event'
                row[15:20] = [codes[i], *ev[i]]
            else:
                continue  # CONFIG: scales are already applied
            w.writerow(row)
    tmp.replace(csv_path)
    cal_path = csv_path.with_name(csv_path.stem + '_calibration.json')
    cal_path.write_text(json.dumps({'source': str(log_path), 'build': header['build'],
                                    'columns': CAL_COLUMNS, **base}, indent=2), encoding='utf-8')
    issues = check(header, rec, trailing)
    imu = int(np.count_nonzero(rec['type'] == IMU)); mag = int(np.count_nonzero(rec['type'] == MAG))
    imu_t = rec['t'][rec['type'] == IMU]; mag_t = rec['t'][rec['type'] == MAG]
    ai_t = rec['t'][rec['type'] == AI]; ai = len(ai_t)
    rate = lambda t, n: (n - 1) / ((t[-1] - t[0]) / 1e9) if n > 1 and t[-1] > t[0] else 0.0
    ends = rec[(rec['type'] == EVENT) & (rec['code'] == 15)]
    end_payload = ends.view(np.uint8).reshape(-1, 32)[:, 16:32].copy().view('<i4') if len(ends) else np.zeros((0, 4), '<i4')
    return {'imu': imu, 'mag': mag, 'imu_hz': rate(imu_t, imu), 'mag_hz': rate(mag_t, mag),
            'ai': ai, 'ai_hz': rate(ai_t, ai), 'ai_mask': header['ai_mask'],
            'ao_changes': int(np.count_nonzero((rec['type'] == EVENT) & (rec['code'] == 12))),
            # perturbation playback (v8+): trials started / completed / aborted (by reason code)
            'play_started': int(np.count_nonzero((rec['type'] == EVENT) & (rec['code'] == 14))),
            'play_completed': int(np.count_nonzero(end_payload[:, 2] == 1)),
            'play_aborted': {int(r): int(n) for r, n in zip(*np.unique(end_payload[end_payload[:, 2] == 0, 3], return_counts=True))},
            'issues': issues, 'complete': not issues, 'build': header['build'], 'csv': csv_path,
            'baseline': base, 'calibration': cal_path}
