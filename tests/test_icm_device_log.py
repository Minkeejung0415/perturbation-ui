import csv
import struct

import pytest

import json

from perturbation_ui.backend.icm_device_log import CAL_COLUMNS, convert, read_header
from perturbation_ui.backend.icm_stream import AI_COLUMNS, CSV_HEADER


def header(mag_policy=2):
    h = bytearray(256)
    h[:12] = b'ICM20948LOG\0'
    struct.pack_into('<3I', h, 12, 2, 256, 32)
    struct.pack_into('<7d', h, 24, 1125.0, 4096.0, 32.768, 0.15, 333.87, 21.0, 1000.0)
    h[112:130] = b'icm20948_stream v5'
    struct.pack_into('<3I', h, 144, 0, 1, mag_policy)
    return bytes(h)


def rec(kind, seq, t_ns, values=(0,) * 7, flags=0, code=0):
    return struct.pack('<BBHIq7hH', kind, flags, code, seq, t_ns, *values, 0)


def event(code, seq, t_ns, a=0, b=0, c=0, d=0):
    return struct.pack('<BBHIq4i', 3, 0, code, seq, t_ns, a, b, c, d)


def config():
    return struct.pack('<BBHIq4f', 4, 0, 1, 0, 0, 1125.0, 4096.0, 32.768, 0.15)


def log(imu=4, mag=2, extra=b'', stop=True, mag_policy=2):
    body = config() + event(1, 0, 0)
    for i in range(imu):
        body += rec(1, i, i * 888_889, (4096, -2048, 1024, 33, -66, 99, 1335))
    for i in range(mag):
        body += rec(2, i, i * 10_000_000, (100, -200, 300, 1, 16, 0, 0), flags=2)
    body += extra
    if stop: body += event(6, imu, 99, imu, mag)
    return header(mag_policy) + body


def test_complete_log_converts_with_scales(tmp_path):
    src = tmp_path / 'run_device.bin'; src.write_bytes(log())
    s = convert(src, tmp_path / 'run_device.csv')
    assert s['complete'] and s['issues'] == [] and (s['imu'], s['mag']) == (4, 2)
    rows = list(csv.reader((tmp_path / 'run_device.csv').open()))
    assert tuple(rows[0][:20]) == CSV_HEADER and tuple(rows[0][20:29]) == CAL_COLUMNS and tuple(rows[0][29:]) == AI_COLUMNS
    assert not s['baseline']['valid'] and 'shorter than 3 s' in s['baseline']['reason']
    assert all(r[20:29] == [''] * 9 for r in rows[1:])  # no correction without a valid baseline
    imu = [r for r in rows if r[0] == 'imu']; mag = [r for r in rows if r[0] == 'mag']
    assert [float(x) for x in imu[0][3:9]] == [1, -0.5, 0.25, 33 / 32.768, -66 / 32.768, 99 / 32.768]
    assert [round(float(x), 6) for x in mag[0][9:12]] == [15, -30, 45] and mag[0][13:15] == ['1', '16']
    assert [r[15:20] for r in rows if r[0] == 'event'][-1] == ['6', '4', '2', '0', '0']
    assert not (tmp_path / 'run_device.csv.partial').exists()


@pytest.mark.parametrize('variant, expected', [
    (dict(extra=event(8, 3, 5, 1)), 'magnetometer conversion lost'),
    (dict(extra=event(2, 3, 5, 7, 600)), 'FIFO overflow'),
    (dict(extra=rec(1, 9, 5)), 'IMU sequence is not contiguous'),
    (dict(stop=False), 'no final STOP'),
    (dict(mag_policy=1), 'older capture build'),
])
def test_incomplete_logs_are_reported(tmp_path, variant, expected):
    src = tmp_path / 'x.bin'; src.write_bytes(log(**variant))
    s = convert(src, tmp_path / 'x.csv')
    assert not s['complete'] and any(expected in i for i in s['issues']), s['issues']


def test_truncated_record_and_bad_files(tmp_path):
    src = tmp_path / 'cut.bin'; src.write_bytes(log()[:-5])
    assert any('partial record' in i for i in convert(src, tmp_path / 'cut.csv')['issues'])
    with pytest.raises(ValueError): read_header(b'not a log' + bytes(300))
    existing = tmp_path / 'exists.csv'; (tmp_path / 'exists.csv.partial').write_text('')
    with pytest.raises(FileExistsError): convert(src, existing)


def long_log(move_at_s=None, seconds=4.0, imu_hz=200, mag_hz=20):
    """Still sensor: accel (0, 0, 1 g), gyro bias (+1.8, -0.1, +0.25) dps, field (-58, 24, -22) uT."""
    body = config() + event(1, 0, 0)
    n = int(seconds * imu_hz)
    for i in range(n):
        t = i / imu_hz
        gx = 1.8 + (300 if move_at_s is not None and abs(t - move_at_s) < 0.05 else 0)
        g = [round(x * 32.768) for x in (gx, -0.1, 0.25)]
        body += rec(1, i, int(t * 1e9), (0, 0, 4096, *g, 1335))
    m = int(seconds * mag_hz)
    for i in range(m):
        body += rec(2, i, int(i / mag_hz * 1e9), (round(-58 / .15), 160, round(-22 / .15), 1, 16, 0, 0), flags=2)
    body += event(6, n, int(seconds * 1e9), n, m)
    return header() + body


def test_still_start_gives_baseline_and_corrected_columns(tmp_path):
    src = tmp_path / 'still_device.bin'; src.write_bytes(long_log())
    s = convert(src, tmp_path / 'still_device.csv')
    b = s['baseline']
    assert s['complete'] and b['valid'] and b['imu_samples'] == 600 and b['mag_samples'] == 60
    expected = [round(x * 32.768) / 32.768 for x in (1.8, -0.1, 0.25)]  # stored as integer counts
    assert b['gyro_bias_dps'] == pytest.approx(expected, abs=1e-9)
    assert [round(x, 3) for x in b['accel_rest_g']] == [0, 0, 1]
    rows = list(csv.reader((tmp_path / 'still_device.csv').open()))
    imu = [r for r in rows if r[0] == 'imu']; mag = [r for r in rows if r[0] == 'mag']
    # raw values untouched; corrected gyro ~0 and accel change ~0 while still
    assert abs(float(imu[-1][7]) + 0.1) < 0.02 and all(abs(float(x)) < 0.02 for x in imu[-1][20:26])
    assert all(abs(float(x)) < 1e-6 for x in mag[-1][26:29])
    saved = json.loads((tmp_path / 'still_device_calibration.json').read_text())
    assert saved['valid'] and saved['columns'] == list(CAL_COLUMNS) and saved['seconds'] == 3.0


def test_movement_in_first_3_s_rejects_baseline(tmp_path):
    src = tmp_path / 'moved.bin'; src.write_bytes(long_log(move_at_s=1.0))
    s = convert(src, tmp_path / 'moved.csv')
    assert not s['baseline']['valid'] and 'moved' in s['baseline']['reason']
    rows = list(csv.reader((tmp_path / 'moved.csv').open()))
    assert all(r[20:29] == [''] * 9 for r in rows[1:])


def test_movement_after_3_s_keeps_baseline(tmp_path):
    src = tmp_path / 'later.bin'; src.write_bytes(long_log(move_at_s=3.5))
    assert convert(src, tmp_path / 'later.csv')['baseline']['valid']


def ai_rec(seq, t_ns, a0, a1=0, mask=0b0001):
    return rec(5, seq, t_ns, (a0, a1, 0, 0, mask, 0, 0))


def test_analog_input_converted_and_checked(tmp_path):
    analog = b''.join(ai_rec(i, i * 1_000_000, 4095 if (i // 50) % 2 == 0 else 0) for i in range(200))
    good = log(extra=b'') + analog + event(10, 200, 99, 200, 0)  # AI stream ends after the sensor STOP
    src = tmp_path / 'a_device.bin'; src.write_bytes(good)
    s = convert(src, tmp_path / 'a_device.csv')
    assert s['complete'] and s['ai'] == 200 and abs(s['ai_hz'] - 1000) < 1, s
    rows = [r for r in csv.reader((tmp_path / 'a_device.csv').open()) if r[0] == 'ai']
    assert len(rows) == 200 and float(rows[0][29]) == pytest.approx(4.9988, abs=1e-3)
    assert float(rows[60][29]) == 0 and rows[0][30:33] == ['', '', '']


@pytest.mark.parametrize('tail, expected', [
    (b'', 'no final AI_STOP'),
    (event(10, 200, 99, 150, 0), 'AI_STOP count does not match'),
    (event(11, 100, 50, 3, 4000) + event(10, 200, 99, 200, 1), 'analog input sample periods missed'),
])
def test_analog_input_problems_reported(tmp_path, tail, expected):
    analog = b''.join(ai_rec(i, i * 1_000_000, 0) for i in range(200))
    src = tmp_path / 'b.bin'; src.write_bytes(log() + analog + tail)
    s = convert(src, tmp_path / 'b.csv')
    assert not s['complete'] and any(expected in i for i in s['issues']), s['issues']
