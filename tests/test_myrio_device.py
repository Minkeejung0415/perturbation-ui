"""Device program (device/myrio) tests against its Windows mock build.

Opt-in because they build C++ with zig and run ~2-3 minutes of simulated capture:
    set PERTURBATION_UI_DEVICE_TESTS=1 && python -m pytest tests/test_myrio_device.py
No myRIO hardware is used.
"""
import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
DEVICE = ROOT / 'device' / 'myrio'

pytestmark = pytest.mark.skipif(os.environ.get('PERTURBATION_UI_DEVICE_TESTS') != '1',
                                reason='set PERTURBATION_UI_DEVICE_TESTS=1 to build and test the myRIO program')


def test_device_program_against_mock():
    build = subprocess.run(['powershell', '-ExecutionPolicy', 'Bypass', '-File', str(DEVICE / 'build_myrio.ps1'), '-Mock'],
                           capture_output=True, text=True, timeout=900)
    assert build.returncode == 0, build.stdout + build.stderr
    run = subprocess.run([sys.executable, str(DEVICE / 'icm20948_stream' / 'test_stream.py'),
                          str(ROOT / 'build' / 'myrio' / 'icm20948_stream_mock.exe')],
                         capture_output=True, text=True, timeout=1800)
    assert run.returncode == 0 and 'ALL PASS' in run.stdout, run.stdout[-4000:] + run.stderr[-4000:]


def test_experiment_plays_trial_on_device_program(sample_library_zip, schedule_factory, tmp_path):
    """Real Python stack (MockBackend + DeviceExecutor + exporter + PlaybackLink) against the
    real device program (mock build), with SSH replaced by a pipe: proves both sides agree."""
    import threading
    import time
    import numpy as np
    from perturbation_ui.backend import myrio_link
    from perturbation_ui.backend.experiment.state import ExperimentState
    from perturbation_ui.backend.mock_backend import MockBackend
    from perturbation_ui.backend.myrio_executor import DeviceExecutor
    from perturbation_ui.backend.myrio_playback import OutputMapping
    sys.path.insert(0, str(DEVICE / 'icm20948_stream'))
    from icm_log import read_log, loopback_report, EVENT, AI

    exe = ROOT / 'build' / 'myrio' / 'icm20948_stream_mock.exe'
    if not exe.exists():
        build = subprocess.run(['powershell', '-ExecutionPolicy', 'Bypass', '-File', str(DEVICE / 'build_myrio.ps1'), '-Mock'],
                               capture_output=True, text=True, timeout=900)
        assert build.returncode == 0, build.stdout + build.stderr
    out = tmp_path / 'log'
    proc = subprocess.Popen([str(exe), '--run', '--continuous', '--out', str(out), '--min-free-mb', '1',
                             '--ai-b', '0', '--ai-hz', '1000', '--playback', '--ao-b', '0', '--ao-safe-v', '2.5'],
                            stdin=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1)
    link = myrio_link.PlaybackLink(OutputMapping(), ai_hz=1000, remote_dir=str(tmp_path).replace('\\', '/'))
    threading.Thread(target=lambda: [link.on_line(l.rstrip()) for l in proc.stderr], daemon=True).start()
    stop = threading.Event()

    def session():  # stands in for SshIcmSource's loop: uploads are local files, commands go to stdin
        def upload(path, data): open(path, 'wb').write(data)
        def send(text): proc.stdin.write(text + '\n'); proc.stdin.flush()
        while not stop.is_set():
            link.service(upload, send); time.sleep(0.02)
    threading.Thread(target=session, daemon=True).start()

    clock = time.monotonic
    backend = MockBackend(clock=clock, executor_factory=lambda clk, md: DeviceExecutor(clk, md, get_link=lambda: link))
    try:
        assert backend.load_library(str(sample_library_zip)).ok
        names = [v.name for v in backend.get_library_metadata().variables]
        assert backend.arm_trial(schedule_factory(names, steps=2, step_s=1.0, rest_s=0.3, profile='C')).ok
        deadline = time.time() + 20
        while backend.get_experiment_state() in (ExperimentState.ARMED, ExperimentState.RUNNING) and time.time() < deadline:
            backend.advance(); time.sleep(0.02)
        assert backend.get_experiment_state() is ExperimentState.COMPLETE, backend.get_experiment_state()
    finally:
        stop.set(); time.sleep(0.1)
        proc.stdin.close(); proc.wait(30)
    log = next(out.glob('*.bin'))
    h, recs, tail = read_log(str(log))
    ev = [r for r in recs if r['type'] == EVENT]
    start, = [e for e in ev if e['name'] == 'PLAY_START']
    end, = [e for e in ev if e['name'] == 'PLAY_END']
    assert (start['a'], start['b'], start['c']) == (1, 200, 100000) and (end['b'], end['c']) == (200, 1)
    # what the myRIO applied equals what the Python exporter computed, sample by sample
    library_values = backend._library.waveforms[('force_x', 'C')]
    step = library_values[:100]  # each 1 s step restarts the profile (compiler: src[:n] per step)
    expected = np.clip(np.rint((2.5 + np.concatenate([step, step]) * 2.5 / 20) / 0.001220703), 0, 4095)
    applied = [e for e in ev if e['name'] == 'AO_SET' and e['c'] == 1 and e['d'] >= 0]
    assert applied and all(e['a'] == int(expected[e['d']]) for e in applied)
    report = '\n'.join(loopback_report(h, [r for r in recs if r['type'] == AI], ev, [0]))
    assert 'complete' in report and 'returned to safe 2.500 V: yes' in report, report
