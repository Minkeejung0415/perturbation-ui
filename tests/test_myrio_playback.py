"""Perturbation playback on the myRIO: exporter, link protocol, device executor, backend.

No hardware and no SSH: the link is driven with fake upload/send callables and
device reply lines; tests/test_myrio_device.py (opt-in) runs the same Python
against the real device program's mock build.
"""
from __future__ import annotations

import struct
import zlib

import numpy as np
import pytest

from perturbation_ui.backend import myrio_link
from perturbation_ui.backend.compiler import compile_schedule
from perturbation_ui.backend.experiment.state import ExperimentState
from perturbation_ui.backend.mock_backend import MockBackend
from perturbation_ui.backend.myrio_executor import NOT_CONNECTED, DeviceExecutor
from perturbation_ui.backend.myrio_playback import (AO_VOLTS_PER_COUNT, HEADER, OutputMapping,
                                                    PlaybackExportError, export_trial)


@pytest.fixture
def trial(sample_library, schedule_factory):
    names = [v.name for v in sample_library.metadata.variables]
    schedule = schedule_factory(names, steps=2, step_s=1.0, rest_s=0.5, profile="C")
    result = compile_schedule(schedule, sample_library)
    assert result.ok, result.issues
    return result.plan.trials[0], sample_library.metadata


def parse(data):
    magic, version, channel, n, rate, steps, crc = HEADER.unpack_from(data)
    body = data[HEADER.size:]
    step_starts = struct.unpack_from(f"<{steps}I", body)
    counts = np.frombuffer(body[4 * steps:], dtype="<u2")
    return dict(magic=magic, version=version, channel=channel, n=n, rate=rate, steps=step_starts,
                crc=crc, counts=counts, crc_ok=zlib.crc32(body) & 0xFFFFFFFF == crc)


# ---------------------------------------------------------------- exporter
def test_export_scales_declared_range_around_safe_voltage(trial):
    plan, metadata = trial
    f = export_trial(plan, metadata, OutputMapping())  # first variable: force_x, declared +/-20 N
    p = parse(f.data)
    assert f.variable == "force_x" and f.unit == "N" and f.volts_per_unit == pytest.approx(2.5 / 20)
    assert p["magic"] == b"ICMPLAY1" and p["version"] == 1 and p["channel"] == 0 and p["crc_ok"]
    assert p["n"] == plan.sample_count == f.sample_count and p["rate"] == 100.0
    assert p["steps"] == (0, 100)  # two 1 s steps at 100 Hz
    expected = np.clip(np.rint((2.5 + plan.samples["force_x"] * 2.5 / 20) / AO_VOLTS_PER_COUNT), 0, 4095)
    assert np.array_equal(p["counts"], expected.astype(np.uint16))
    # value 0 is exactly the safe level; +/-20 N would be 0 V / 5 V
    assert round(2.5 / AO_VOLTS_PER_COUNT) == 2048


def test_export_refuses_instead_of_clipping(trial):
    plan, metadata = trial
    peak = float(np.max(np.abs(plan.samples["force_x"])))
    with pytest.raises(PlaybackExportError, match="refused, never clipped"):
        export_trial(plan, metadata, OutputMapping(volts_per_unit=3.0 / peak))  # peak -> 5.5 V or -0.5 V
    with pytest.raises(PlaybackExportError, match="outside"):  # explicit scale beyond a tighter hard limit
        export_trial(plan, metadata, OutputMapping(max_v=2.6, volts_per_unit=2.5 / 20))
    # automatic scale shrinks so the declared range fits the tighter limit (headroom 0.1 V / 20 N)
    f = export_trial(plan, metadata, OutputMapping(max_v=2.6))
    assert f.volts_per_unit == pytest.approx(0.1 / 20)
    assert parse(f.data)["counts"].max() <= round(2.6 / AO_VOLTS_PER_COUNT)


def test_export_needs_explicit_scale_without_declared_limits(trial):
    plan, metadata = trial
    with pytest.raises(PlaybackExportError, match="no declared min_value/max_value"):
        export_trial(plan, metadata, OutputMapping(variable="force_y"))
    f = export_trial(plan, metadata, OutputMapping(variable="force_y", volts_per_unit=0.01))
    assert f.variable == "force_y" and f.volts_per_unit == 0.01
    with pytest.raises(PlaybackExportError, match="not in"):
        export_trial(plan, metadata, OutputMapping(variable="nope"))
    with pytest.raises(PlaybackExportError, match="channel"):
        export_trial(plan, metadata, OutputMapping(channel=2))


# ---------------------------------------------------------------- link protocol
class FakeSession:
    def __init__(self, link):
        self.link, self.sent, self.uploads = link, [], {}

    def service(self, now=0.0):
        self.link.service(lambda path, data: self.uploads.__setitem__(path, data), self.sent.append, now)

    def reply(self, line):
        self.link.on_line(line)


def test_link_uploads_loads_then_arms_only_after_matching_crc(trial):
    plan, metadata = trial
    link = myrio_link.PlaybackLink(OutputMapping(), ai_hz=1000)
    s = FakeSession(link)
    f = export_trial(plan, metadata, link.output)
    job = link.submit(f, trial=3, delay_ms=500)
    s.service(now=0.0)
    (path, data), = s.uploads.items()
    assert data == f.data and path.startswith("/tmp/expmaster_trial3_")
    assert s.sent == ["PING", f"LOAD {path}"] and link.snapshot(job).state == "loading"
    s.reply("[PLAY] LOADED samples=1 rate_hz=100 steps=1 crc=deadbeef")   # someone else's file: ignored
    s.service(now=0.1)
    assert "ARM" not in " ".join(s.sent) and link.snapshot(job).state == "loading"
    s.reply(f"[PLAY] LOADED samples={f.sample_count} rate_hz=100 steps=2 crc={f.crc:08x}")
    s.service(now=0.2)
    assert s.sent[-1] == "ARM 500 3"
    s.reply("[PLAY] ARMED trial=3 delay_ms=500"); assert link.snapshot(job).state == "armed"
    s.reply("[PLAY] START trial=3 samples=200 t_s=1.0"); assert link.snapshot(job).state == "playing"
    s.reply("[PLAY] END trial=3 played=200")
    done = link.snapshot(job)
    assert done.state == "done" and done.played == 200 and done.finished
    s.service(now=0.7)
    assert s.sent.count("PING") == 2  # heartbeat every 0.5 s


def test_link_failures_never_arm(trial):
    plan, metadata = trial
    link = myrio_link.PlaybackLink(OutputMapping(), ai_hz=1000)
    s = FakeSession(link)
    f = export_trial(plan, metadata, link.output)
    job = link.submit(f, 1, 0); s.service()
    s.reply("[PLAY] ERROR load: checksum mismatch (corrupt upload)")
    assert link.snapshot(job).state == "failed" and "checksum" in link.snapshot(job).error
    s.service(); assert not any(x.startswith("ARM") for x in s.sent)
    job = link.submit(f, 2, 0)
    link.service(lambda p, d: (_ for _ in ()).throw(OSError("sftp down")), s.sent.append, 1.0)
    assert link.snapshot(job).state == "failed" and "upload failed" in link.snapshot(job).error
    job = link.submit(f, 3, 0); s.service(2.0)
    s.reply(f"[PLAY] LOADED samples=1 rate_hz=100 steps=2 crc={f.crc:08x}"); s.service(2.1)
    s.reply("[PLAY] START trial=3 samples=200 t_s=1"); s.reply("[PLAY] ARMED trial=3 delay_ms=0")
    s.reply("[PLAY] ABORTED trial=3 reason=2 played=17")
    snap = link.snapshot(job)
    assert snap.state == "aborted" and snap.abort_reason == 2 and snap.played == 17 and "watchdog" in snap.error
    link.request_abort(); s.service(3.0); assert "ABORT" in s.sent
    job = link.submit(f, 4, 0); s.service(4.0)
    link.close("capture stopped")
    assert link.snapshot(job).state == "failed" and "capture stopped" in link.snapshot(job).error
    late = link.submit(f, 5, 0)
    assert late.state == "failed" and not link.connected


def test_registry_and_hardware_status():
    assert myrio_link.get_active() is None
    assert myrio_link.hardware_status()[1] is False
    link = myrio_link.PlaybackLink(OutputMapping(channel=1), 1000)
    myrio_link.set_active(link)
    try:
        text, ok = myrio_link.hardware_status()
        assert ok and "AO1 (pin 4)" in text and "2.5 V" in text
    finally:
        myrio_link.clear_active(link)
    assert myrio_link.get_active() is None


# ---------------------------------------------------------------- executor
class Clock:
    def __init__(self): self.t = 100.0
    def __call__(self): return self.t


def test_executor_not_connected_raises_from_tick(trial):
    plan, metadata = trial
    ex = DeviceExecutor(Clock(), lambda: metadata, get_link=lambda: None)
    ex.arm(plan)
    with pytest.raises(RuntimeError, match="not connected"):
        ex.tick()
    assert NOT_CONNECTED.startswith("myRIO playback is not connected")


def test_executor_follows_device_and_aborts_on_stop(trial):
    plan, metadata = trial
    clock = Clock()
    link = myrio_link.PlaybackLink(OutputMapping(), ai_hz=1000)
    s = FakeSession(link)
    ex = DeviceExecutor(clock, lambda: metadata, get_link=lambda: link)
    ex.arm(plan, startup_delay_s=3.0)
    s.service()
    f = ex.last_file
    assert f is not None and ex.tick().value == "none"
    s.reply(f"[PLAY] LOADED samples=200 rate_hz=100 steps=2 crc={f.crc:08x}"); s.service()
    assert s.sent[-1] == f"ARM {round((3.0 + plan.rest_s) * 1000)} {plan.index}"
    s.reply(f"[PLAY] ARMED trial={plan.index} delay_ms=3500"); s.reply(f"[PLAY] START trial={plan.index} samples=200 t_s=4")
    assert ex.tick().value == "started" and ex.is_running
    clock.t += 1.0
    assert ex.samples_played() == 100 and ex.step_index() == 2
    assert ex.stop() == 100
    s.service()
    assert "ABORT" in s.sent, "unfinished device trial is aborted (myRIO -> safe voltage)"


def test_executor_reports_device_abort_and_unsafe_export(trial):
    plan, metadata = trial
    link = myrio_link.PlaybackLink(OutputMapping(), ai_hz=1000)
    s = FakeSession(link)
    ex = DeviceExecutor(Clock(), lambda: metadata, get_link=lambda: link)
    ex.arm(plan); s.service()
    s.reply(f"[PLAY] LOADED samples=200 rate_hz=100 steps=2 crc={ex.last_file.crc:08x}"); s.service()
    s.reply(f"[PLAY] ARMED trial=1 delay_ms=500"); s.reply("[PLAY] START trial=1 samples=200 t_s=1")
    assert ex.tick().value == "started"
    s.reply("[PLAY] ABORTED trial=1 reason=3 played=40")
    with pytest.raises(RuntimeError, match="PC link lost"):
        ex.tick()
    slow = myrio_link.PlaybackLink(OutputMapping(), ai_hz=50)  # library is 100 Hz
    ex = DeviceExecutor(Clock(), lambda: metadata, get_link=lambda: slow)
    ex.arm(plan)
    with pytest.raises(RuntimeError, match="above the myRIO analog rate"):
        ex.tick()


# ---------------------------------------------------------------- through the real controller
def test_backend_plays_trial_on_device_and_records_completion(sample_library_zip, schedule_factory, fake_clock):
    link = myrio_link.PlaybackLink(OutputMapping(), ai_hz=1000)
    s = FakeSession(link)
    backend = MockBackend(clock=fake_clock,
                          executor_factory=lambda clk, md: DeviceExecutor(clk, md, get_link=lambda: link),
                          hardware_status=lambda: ("myRIO test", True))
    assert backend.is_connected() and backend.get_hardware_state() == "myRIO test"
    assert backend.load_library(str(sample_library_zip)).ok
    names = [v.name for v in backend.get_library_metadata().variables]
    assert backend.arm_trial(schedule_factory(names, step_s=1.0, rest_s=0.2, profile="C")).ok
    assert backend.get_experiment_state() is ExperimentState.ARMED
    s.service(); (path, data), = s.uploads.items()
    crc = HEADER.unpack_from(data)[6]
    s.reply(f"[PLAY] LOADED samples=100 rate_hz=100 steps=1 crc={crc:08x}"); s.service()
    s.reply("[PLAY] ARMED trial=1 delay_ms=200"); s.reply("[PLAY] START trial=1 samples=100 t_s=1")
    backend.advance()
    assert backend.get_experiment_state() is ExperimentState.RUNNING
    s.reply("[PLAY] END trial=1 played=100")
    backend.advance()
    assert backend.get_experiment_state() is ExperimentState.COMPLETE
    record, = backend.get_session_records()
    assert record.outcome.name == "COMPLETE"


def test_backend_without_link_latches_error(sample_library_zip, schedule_factory, fake_clock):
    backend = MockBackend(clock=fake_clock,
                          executor_factory=lambda clk, md: DeviceExecutor(clk, md, get_link=lambda: None))
    assert backend.load_library(str(sample_library_zip)).ok
    names = [v.name for v in backend.get_library_metadata().variables]
    assert backend.arm_trial(schedule_factory(names, profile="C")).ok
    backend.advance()
    assert backend.get_experiment_state() is ExperimentState.ERROR
