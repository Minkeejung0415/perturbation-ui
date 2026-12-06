import csv
import json
import struct
from perturbation_ui.backend.icm_calibration import StillnessCalibration
from perturbation_ui.backend.icm_stream import IcmCaptureSession, CONFIG, PACKET, RECORD


def feed(c, moving=False):
    for i in range(302):
        c.add(2, i, i / 100, (10, 20, 30), 2)
        c.add(1, i, i / 100, (0, 0, 1, 20 if moving and i == 100 else 1, 2, 3), 0)


def test_stillness_accepts_and_motion_retries():
    c = StillnessCalibration()
    feed(c)
    assert c.result['gyro_bias_dps'] == [1, 2, 3]
    c = StillnessCalibration()
    feed(c, moving=True)
    assert c.result is None and 'Movement' in c.message
    c.reset('retry')
    feed(c)
    assert c.result['valid']


def test_calibration_gap_rejected():
    c = StillnessCalibration()
    c.add(1, 0, 0, (0, 0, 1, 0, 0, 0), 0)
    c.add(1, 2, .01, (0, 0, 1, 0, 0, 0), 0)
    assert c.result is None and 'gap' in c.message


def test_no_csv_before_ready_and_explicit_start(tmp_path):
    path = tmp_path / 'capture.csv'
    class Source:
        def packets(self, cancelled):
            for i in range(320):
                if i == 305:
                    assert session.calibration.result is not None
                    assert not path.exists()
                    session.begin_recording()
                records = [CONFIG.pack(4, 0, 1, 0, 0, 100, 4096, 32.768, .15),
                    RECORD.pack(2, 2, 0, i, i*10000000, 10, 20, 30, 1, 0, 0, 0, 0),
                    RECORD.pack(1, 0, 0, i, i*10000000, 0, 0, 4096, 0, 0, 0, 0, 0)]
                yield PACKET.pack(b'ICMU', 1, 32, i, len(records), 0, 0) + b''.join(records)
    session = IcmCaptureSession(Source(), path, calibrate=True)
    session.start(); session.thread.join(5)
    assert not session.thread.is_alive()
    rows = list(csv.DictReader(path.open()))
    assert len(rows) == 30 and min(float(r['t_est_s']) for r in rows) == 3.05
    meta = json.loads((tmp_path / 'capture_baseline.json').read_text())
    assert meta['recording_start_s'] == 3.05 and meta['valid']


def test_stop_during_calibration_creates_no_csv(tmp_path):
    class Source:
        def packets(self, cancelled):
            session.stop()
            yield None
    session = IcmCaptureSession(Source(), tmp_path / 'cancel.csv', calibrate=True)
    session.start(); session.thread.join(2)
    assert not session.destination.exists()


def test_ui_ready_button_and_recording_transition(qtbot):
    import queue
    from types import SimpleNamespace
    from perturbation_ui.widgets.tabs.live_monitor_tab import LiveMonitorTab
    tab = LiveMonitorTab(); qtbot.addWidget(tab)
    tab.source.setCurrentIndex(2)
    called = []
    events = queue.Queue()
    tab.session = SimpleNamespace(events=events, calibration=True, recording=False,
        begin_recording=lambda: called.append(True), stop=lambda: None, thread=None)
    tab.active = True
    events.put(('calibration', 'Keep still'))
    tab.poll()
    assert not tab.record_button.isEnabled()
    events.put(('ready', 'Ready'))
    tab.poll()
    assert tab.record_button.isEnabled()
    tab.record_button.click()
    assert called == [True] and not tab.record_button.isEnabled()
    tab.active = False
    tab.shutdown()
