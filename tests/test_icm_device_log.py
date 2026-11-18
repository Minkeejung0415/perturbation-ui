import csv
import struct

import pytest

from perturbation_ui.backend.icm_device_log import convert, read_header
from perturbation_ui.backend.icm_stream import CSV_HEADER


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
    assert tuple(rows[0]) == CSV_HEADER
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
