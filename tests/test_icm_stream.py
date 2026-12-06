import csv
import struct
import threading

import pytest

from perturbation_ui.backend.icm_stream import (
    CONFIG, PACKET, RECORD, IcmCaptureSession, UdpSource, decode_packet,
)
from perturbation_ui.widgets.tabs.live_monitor_tab import LiveMonitorTab


def packet(seq=0, config=True, stop=False):
    records = []
    if config:
        records.append(CONFIG.pack(4, 0, 1, 0, 0, 1125, 4096, 32.768, .15))
    records.append(RECORD.pack(1, 0, 0, seq, 1000000 * seq, 4096, 0, -4096, 328, 0, -328, 0, 0))
    records.append(RECORD.pack(2, 2, 0, seq, 1000000 * seq, 100, -200, 300, 1, 0, 0, 0, 0))
    if stop:
        records.append(struct.pack('<BBHIq4i', 3, 0, 6, 2, 2000000, 2, 2, 0, 0))
    return PACKET.pack(b'ICMU', 1, 32, seq, len(records), 0, 0) + b''.join(records)


class Source:
    def __init__(self, packets):
        self.data = packets
        self.closed = False

    def packets(self, cancelled):
        try:
            for data in self.data:
                if cancelled.is_set(): return
                yield data
        finally:
            self.closed = True


def finish(session):
    session.start(); session.thread.join(3)
    assert not session.thread.is_alive()
    events = []
    while not session.events.empty(): events.append(session.events.get_nowait())
    return events


def test_decode_and_record(tmp_path):
    source = Source([packet(0), packet(1, stop=True)])
    path = tmp_path / 'stream.csv'
    session = IcmCaptureSession(source, path)
    events = finish(session)
    assert events[-1][0] == 'complete' and 'STOP' in events[-1][1]
    assert source.closed
    rows = list(csv.DictReader(path.open()))
    assert len(rows) == 5 and rows[0]['ax_g'] == '1.0'
    assert float(rows[0]['gx_dps']) == pytest.approx(10.009765, rel=1e-5)
    assert float(rows[1]['mx_uT']) == pytest.approx(15)
    assert rows[1]['ax_g'] == '' and rows[0]['mx_uT'] == ''


def test_packet_gaps_duplicates_and_unscaled(tmp_path):
    session = IcmCaptureSession(Source([packet(0, False), packet(2), packet(2), packet(1), packet(3, stop=True)]), tmp_path/'loss.csv')
    finish(session)
    assert session.packet_loss == 1 and session.out_of_order == 2 and session.unscaled == 2


def test_empty_invalid_and_existing(tmp_path):
    path = tmp_path/'empty.csv'
    session = IcmCaptureSession(Source([b'bad']), path)
    events = finish(session)
    assert events[-1][0] == 'error' and not path.exists() and session.invalid_packets == 1
    path.write_text('keep')
    assert finish(IcmCaptureSession(Source([packet()]), path))[-1][0] == 'error'
    assert path.read_text() == 'keep'
    with pytest.raises(ValueError): decode_packet(b'bad')
    with pytest.raises(ValueError): UdpSource('not-an-ip')


def test_display_queue_does_not_lose_csv(tmp_path):
    path = tmp_path/'long.csv'
    session = IcmCaptureSession(Source([packet(i) for i in range(300)]), path)
    finish(session)
    assert session.display_drops > 0
    assert len(path.read_text().splitlines()) == 601


def test_cancel_udp_releases_port(tmp_path):
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
    session = IcmCaptureSession(UdpSource('127.0.0.1', port), tmp_path/'cancel.csv')
    session.start(); session.stop(); session.thread.join(2)
    assert not session.thread.is_alive() and not session.destination.exists()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(('0.0.0.0', port))


def test_icm_ui_all_axes_and_state_gate(qtbot, tmp_path):
    tab = LiveMonitorTab(); qtbot.addWidget(tab)
    tab.source.setCurrentIndex(2)
    tab.set_capture_allowed(False)
    assert not tab.start_button.isEnabled()
    tab.set_capture_allowed(True)
    tab.safe.setChecked(True)
    assert tab.start_button.isEnabled()
    tab.output.setText(str(tmp_path/'ui.csv'))
    tab.calibrate.setChecked(False)
    tab.start_capture(Source([packet(0), packet(1, stop=True)]))
    qtbot.waitUntil(lambda: not tab.active, timeout=3000)
    assert len(tab.imu_rows) == 2 and len(tab.mag_rows) == 2
    for curves in (tab.curves, *tab.icm_curves):
        assert all(len(curve.getData()[0]) == 2 for curve in curves)
    assert 'STOP' in tab.status.text()
    tab.shutdown()


def test_real_udp_loopback(tmp_path):
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
        sender.bind(('127.0.0.1', 0))
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as reserve:
            reserve.bind(('127.0.0.1', 0)); port = reserve.getsockname()[1]
        source = UdpSource('127.0.0.1', port)
        session = IcmCaptureSession(source, tmp_path/'udp.csv')
        session.start()
        assert source.ready.wait(2)
        sender.sendto(packet(0), ('127.0.0.1', port))
        sender.sendto(packet(1, stop=True), ('127.0.0.1', port))
        session.thread.join(3)
        assert not session.thread.is_alive()
        assert len(session.destination.read_text().splitlines()) == 6


def test_timeout_does_not_create_file(tmp_path):
    class Silent:
        def packets(self, cancelled):
            while not cancelled.wait(.02): yield None
    session = IcmCaptureSession(Silent(), tmp_path/'silent.csv', timeout=.05)
    assert finish(session)[-1][0] == 'error'
    assert not session.destination.exists()


def test_analog_input_records_decoded_recorded_and_plotted(tmp_path):
    from perturbation_ui.backend.icm_stream import AI_COLUMNS
    ai = RECORD.pack(5, 0, 0, 7, 3_000_000, 4095, 2048, 0, 0, 0b0011, 0, 0, 0)
    data = PACKET.pack(b'ICMU', 1, 32, 0, 2, 0, 0) + CONFIG.pack(4, 0, 1, 0, 0, 1125, 4096, 32.768, .15) + ai
    _, _, rows = decode_packet(data)
    assert rows[1][0] == 5
    path = tmp_path / 'ai.csv'
    events = finish(IcmCaptureSession(Source([data, packet(1, stop=True)]), path))
    header = next(csv.reader(path.open()))
    assert tuple(header[-5:]) == AI_COLUMNS
    row = [r for r in csv.DictReader(path.open()) if r['kind'] == 'ai'][0]
    assert float(row['ai0_V']) == pytest.approx(4.9988, abs=1e-3) and float(row['ai1_V']) == pytest.approx(2.5, abs=1e-3)
    assert row['ai2_V'] == '' and row['ai3_V'] == ''  # channels not sampled stay empty
    batch = [b for kind, b in events if kind == 'icm_batch'][0]
    sensor, values = batch[0]
    assert sensor == 'ai' and values[0] == 7 and values[4] is None and values[5] is None


def test_peak_envelope_preserves_short_motion_and_endpoints():
    import numpy as np
    from perturbation_ui.widgets.tabs.live_monitor_tab import peak_envelope
    times = np.arange(1276989) / 1125
    values = np.zeros(len(times))
    # Both spikes fall between points selected by the old every-256th scheme.
    values[513] = 8
    values[514] = -3
    values[-1] = .7
    x, y = peak_envelope(times, values)
    assert len(x) <= 5000
    assert np.all(np.diff(x) > 0)
    assert x[0] == times[0] and x[-1] == times[-1]
    assert y.max() == 8 and y.min() == -3 and y[-1] == .7


def test_peak_envelope_keeps_short_capture_unchanged():
    import numpy as np
    from perturbation_ui.widgets.tabs.live_monitor_tab import peak_envelope
    t = np.arange(12)
    v = np.sin(t)
    x, y = peak_envelope(t, v)
    np.testing.assert_array_equal(x, t)
    np.testing.assert_array_equal(y, v)


def test_analog_output_value_recorded_with_input():
    from perturbation_ui.backend.icm_stream import ai_volts
    volts = ai_volts((4095, 0, 0, 0, 0b0001, 4095, 1))
    assert volts[0] == pytest.approx(4.9988, abs=1e-3) and volts[4] == pytest.approx(4.9988, abs=1e-3)
    assert ai_volts((0, 0, 0, 0, 0b0001, 0, 0))[4] is None  # AO off
