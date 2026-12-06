"""Integration tests against the native mock build (argv[1]).

Verifies protocol/data handling, not electrical timing or real throughput:
FIFO decode, no lost/duplicated samples, file integrity + atomic rename,
UDP content equals file content, overflow/misalignment recovery, SPI speed
rejection, and pre-hardware argument/disk checks.
"""
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from icm_log import IMU, MAG, EVENT, AI, AFTER_GAP, read_log, parse_udp, integrity_issues, parse_header, loopback_report

exe = os.path.abspath(sys.argv[1])
root = tempfile.mkdtemp(prefix="icm_stream_test_")


def run(name, args=(), fault="", udp=False, duration="1.5", stream_fault=""):
    out = os.path.join(root, name)
    env = dict(os.environ, ICM_MOCK_FAIL=fault, ICM_STREAM_FAIL=stream_fault)
    packets, sock = [], None
    cmd = [exe, "--run", "--duration", duration, "--out", out, "--min-free-mb", "1", *args]
    if udp:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind(("127.0.0.1", 0)); sock.settimeout(0.3)
        cmd += ["--udp", f"127.0.0.1:{sock.getsockname()[1]}"]
        done = threading.Event()

        def listen():
            while not done.is_set():
                try: packets.append(sock.recv(2048))
                except socket.timeout: pass
        t = threading.Thread(target=listen); t.start()
    p = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=60)
    if udp:
        done.set(); t.join(); sock.close()
    files = sorted(os.listdir(out)) if os.path.isdir(out) else []
    return p, out, files, packets


def check_imu_continuity(imu):
    assert [r["seq"] for r in imu] == list(range(len(imu))), "IMU seq must be contiguous"
    gaps = 0
    for prev, cur in zip(imu, imu[1:]):
        step = (cur["raw"][5] - prev["raw"][5]) % 20000  # mock gz = frame counter
        if cur["flags"] & AFTER_GAP:
            gaps += 1
        else:
            assert step == 1, (prev, cur)
        assert cur["t_ns"] >= prev["t_ns"] - 1_000_000, "timestamps must not run backwards by > 1 ms"
    return gaps


# ---- normal capture: disk + UDP ----
p, out, files, packets = run("normal", udp=True)
assert p.returncode == 0 and "[COMPLETE]" in p.stderr, p.stderr
assert len(files) == 1 and files[0].endswith(".bin"), files  # .part renamed on clean close
h, recs, tail = read_log(os.path.join(out, files[0]))
assert h["version"] == 2 and h["mag_policy"] == 2
assert tail == 0 and h["odr_hz"] == 1125 and h["accel_lsb_per_g"] == 4096 and h["gyro_lsb_per_dps"] == 32.768
imu = [r for r in recs if r["type"] == IMU]
mag = [r for r in recs if r["type"] == MAG]
ev = [r for r in recs if r["type"] == EVENT]
assert len(imu) > 1100, len(imu)
# Zero gaps is the myRIO result; a Windows stall can overflow the mock FIFO, which
# is acceptable only as a reported loss: one FIFO_OVERFLOW/RESYNC event per gap.
reported = sum(1 for e in ev if e["name"] in ("FIFO_OVERFLOW", "FIFO_RESYNC"))
assert check_imu_continuity(imu) == reported
for r in imu:
    assert r["raw"][:5] == (16384, -8192, 4096, 131, -262) and r["flags"] & ~4 == 0
    assert abs(r["temp_raw"] / 333.87 + 21 - 25) < 0.1
assert all(m["raw"][1] == -200 and 100 <= m["raw"][0] <= 106 and m["flags"] & 2 for m in mag)
# mock mz = conversion index. No conversion may be duplicated, and none may be
# lost SILENTLY: any jump must carry the DOR flag and a MAG_SKIP event. (Zero
# loss itself needs the myRIO's real-time scheduling; a Windows pause > 10 ms
# genuinely loses a conversion, which must then be reported.)
steps = [((b["raw"][2] - a["raw"][2]) % 1000, b["flags"]) for a, b in zip(mag, mag[1:])]
assert all(st >= 1 for st, _ in steps), "duplicated magnetometer conversion"
assert all(fl & 4 for st, fl in steps if st > 1), "magnetometer conversion lost without DOR flag"
skips = sum(1 for r in recs if r["type"] == EVENT and r["name"] == "MAG_SKIP")
assert skips == sum(1 for st, fl in steps if fl & 4)
mspan = (mag[-1]["t_ns"] - mag[0]["t_ns"]) / 1e9
assert len(mag) > 100 and abs((len(mag) - 1 + sum(st - 1 for st, _ in steps)) / mspan - 100) < 5, (len(mag), mspan)
assert all(any(k in i for k in ("magnetometer conversion lost", "FIFO overflow", "misaligned", "IMU gap flags"))
           for i in integrity_issues(recs, tail)), integrity_issues(recs, tail)
assert [m["seq"] for m in mag] == list(range(len(mag)))
names = [e["name"] for e in ev]
assert names[0] == "START" and names[-1] == "STOP" and ev[-1]["a"] == len(imu) and ev[-1]["b"] == len(mag)
print(f"PASS capture: {len(imu)} contiguous IMU samples, {len(mag)} MAG = every conversion at ~100 Hz, header/scales, START/STOP, atomic rename")

udp_recs = []
seqs = []
for raw in packets:
    pk = parse_udp(raw); seqs.append(pk["packet_seq"]); udp_recs += pk["records"]
    assert pk["dropped"] == 0
assert seqs == list(range(len(seqs))), "UDP packet sequence must be contiguous on loopback"
udp_imu = [r for r in udp_recs if r["type"] == IMU]
assert udp_imu == imu, "UDP IMU records must equal the logged records"
assert any(r["type"] == 4 for r in udp_recs), "CONFIG record must be sent"
print(f"PASS UDP: {len(packets)} packets, every IMU record identical to disk, CONFIG present")

# ---- FIFO overflow: logged gap, capture continues ----
p, out, files, _ = run("overflow", fault="fifo_overflow")
assert p.returncode == 0, p.stderr
h, recs, _ = read_log(os.path.join(out, files[0]))
imu = [r for r in recs if r["type"] == IMU]
ov = [r for r in recs if r["type"] == EVENT and r["name"] == "FIFO_OVERFLOW"]
# The injected overflow is always present; a Windows sleep stall (>30 ms) can add
# genuine ones. Every overflow must appear as exactly one flagged gap.
assert len(ov) >= 1 and all(e["b"] > 480 for e in ov)
resyncs = sum(1 for r in recs if r["type"] == EVENT and r["name"] == "FIFO_RESYNC")
assert check_imu_continuity(imu) == len(ov) + resyncs and len(imu) > 1000  # every gap is a reported loss
print(f"PASS FIFO overflow: {len(ov)} logged gap event(s), each with one AFTER_GAP flag, data intact")

# ---- FIFO misalignment: detected by temperature word, resynchronised ----
p, out, files, _ = run("misalign", fault="fifo_misalign")
assert p.returncode == 0, p.stderr
h, recs, _ = read_log(os.path.join(out, files[0]))
imu = [r for r in recs if r["type"] == IMU]
rs = [r for r in recs if r["type"] == EVENT and r["name"] == "FIFO_RESYNC"]
ovs = sum(1 for r in recs if r["type"] == EVENT and r["name"] == "FIFO_OVERFLOW")  # Windows stalls only
assert len(rs) == 1 and check_imu_continuity(imu) == 1 + ovs
assert all(r["raw"][:5] == (16384, -8192, 4096, 131, -262) for r in imu), "no misaligned frame may be logged"
print("PASS FIFO misalignment: batch discarded, resync event, no corrupt samples logged")

# ---- auxiliary NACK during streaming: counted/logged, IMU unaffected ----
p, out, files, _ = run("nack", fault="stream_nack")
assert p.returncode == 0, p.stderr
h, recs, _ = read_log(os.path.join(out, files[0]))
assert any(r["type"] == EVENT and r["name"] == "SLV0_NACK" for r in recs)
assert not any(r["type"] == MAG for r in recs) and sum(r["type"] == IMU for r in recs) > 1000
print("PASS SLV0 NACK: event logged, no magnetic records accepted, IMU continues")

# ---- unreliable SPI at speed is rejected before capture; no file left behind ----
p, out, files, _ = run("spi", fault="spi_fast_corrupt")
assert p.returncode == 1 and "[FAIL] 3b SPI speed" in p.stderr and "lower --spi-khz" in p.stderr, p.stderr
assert files == [] and "[MOCK] CS released; session closed" in p.stderr
print("PASS corrupt high-speed SPI rejected by integrity test; FPGA released; no empty log")

# ---- startup failure keeps cleanup behaviour ----
p, out, files, _ = run("identity", fault="identity")
assert p.returncode == 1 and "[FAIL] 3 ICM identity" in p.stderr and files == []
print("PASS identity failure: clean failure, no log file")

# ---- argument and disk checks never open hardware ----
for args in (["--odr-div", "256"], ["--mag-dly", "32"], ["--accel-fs", "3"], ["--gyro-fs", "300"], ["--spi-khz", "5000"], ["--spi-khz", "100"],
             ["--poll-ms", "20"], ["--udp", "nohostport"], ["--continuous"],
             ["--ai-b", "4"], ["--ai-b", "0,,1"], ["--ai-b", "01"], ["--ai-hz", "5001"], ["--ai-hz", "5"],
             ["--ao-square", "1,0"], ["--ao-square", "1,0,6"], ["--ao-square", "0,0,5"], ["--ao-square", "1,0,5x"],
             ["--ao-b", "2"], ["--ao-square", "200,0,5", "--ai-hz", "1000"]):
    p = subprocess.run([exe, "--run", "--duration", "1", *args], capture_output=True, text=True, timeout=10)
    assert p.returncode == 2 and "[START]" not in p.stderr, (args, p.stderr)
p = subprocess.run([exe, "--run", "--duration", "1", "--out", os.path.join(root, "space"), "--min-free-mb", "999999"],
                   capture_output=True, text=True, timeout=10)
assert p.returncode == 1 and "need" in p.stderr and "[START]" not in p.stderr
p = subprocess.run([exe, "--help"], capture_output=True, text=True, timeout=10)
assert p.returncode == 0 and "--udp HOST:PORT" in p.stdout
print("PASS argument validation, free-space precheck, --help (no hardware access)")

# ---- a lost magnetometer conversion is detected (ST1.DOR), flagged and reported ----
p, out, files, _ = run("magskip", fault="mag_skip")
assert p.returncode == 0 and "mag_skips=0" not in p.stderr, p.stderr
h, recs, tail = read_log(os.path.join(out, files[0]))
mag = [r for r in recs if r["type"] == MAG]
steps = [(b["raw"][2] - a["raw"][2]) % 1000 for a, b in zip(mag, mag[1:])]
assert steps.count(2) >= 1 and all(x >= 1 for x in steps)  # injected skip (+ any Windows pause)
assert sum(1 for r in recs if r["type"] == EVENT and r["name"] == "MAG_SKIP") == sum(1 for m in mag if m["flags"] & 4) >= 1
assert all(b["flags"] & 4 for a, b in zip(mag, mag[1:]) if (b["raw"][2] - a["raw"][2]) % 1000 > 1)
assert any("magnetometer conversion lost" in i for i in integrity_issues(recs, tail))
print("PASS lost magnetometer conversion: DOR flag, MAG_SKIP event, analyzer reports it")

# ---- same-name logs never collide (magskip log + two quick runs = 3 files) ----
p2 = subprocess.run([exe, "--run", "--duration", "0.3", "--out", out, "--min-free-mb", "1"], capture_output=True, text=True, timeout=30)
p3 = subprocess.run([exe, "--run", "--duration", "0.3", "--out", out, "--min-free-mb", "1"], capture_output=True, text=True, timeout=30)
assert p2.returncode == 0 and p3.returncode == 0
assert len([f for f in os.listdir(out) if f.endswith(".bin")]) == 3
print("PASS repeated runs never overwrite a log")

# Failure paths must join existing threads and never finalize partial logs.
for point in ("after-writer", "before-acquisition"):
    p, out, files, _ = run(point, udp=True, stream_fault=point)
    assert p.returncode == 1 and "injected startup failure" in p.stderr, p.stderr
    assert files == [] and "session closed" in p.stderr, (files, p.stderr)
p, out, files, _ = run("capture-failure", stream_fault="during-capture")
assert p.returncode == 1 and len(files) == 1 and files[0].endswith(".part"), (files, p.stderr)
h, recs, tail = read_log(os.path.join(out, files[0]))
assert any("STOP" in issue for issue in integrity_issues(recs, tail))
assert any(r["type"] == IMU for r in recs)
print("PASS thread-start failures joined; empty captures removed; partial data retained")

p, out, files, _ = run("sync-failure", stream_fault="final-sync", duration="0.3")
assert p.returncode == 1 and len(files) == 1 and files[0].endswith(".part"), (files, p.stderr)
assert "[COMPLETE]" not in p.stderr
print("PASS final sync failure retains .part and returns failure")

rows = [dict(type=IMU, seq=0, t_ns=10), dict(type=IMU, seq=2, t_ns=5)]
issues = integrity_issues(rows, 3)
assert any("sequence" in x for x in issues) and any("backwards" in x for x in issues)
assert any("STOP" in x for x in issues) and any("partial" in x for x in issues)
for parser in (parse_udp, parse_header):
    try: parser(b"short")
    except ValueError: pass
    else: raise AssertionError("truncated header accepted")
print("PASS analyzer detects sequence/time/completion issues and truncated headers")

# ---- MXP B analog input: simulated function generator (AI0 10 Hz square 0/5 V, AI1 2.5 V) ----
p, out, files, packets = run("analog", args=["--ai-b", "0,1", "--ai-hz", "200"], udp=True, duration="2")
assert p.returncode == 0 and "[RT] analog input MXP B mask 0x3 at 200 Hz" in p.stderr, p.stderr
h, recs, tail = read_log(os.path.join(out, files[0]))
assert h["ai_mask"] == 3 and h["ai_hz"] == 200 and abs(h["ai_volts_per_count"] - 0.001220703) < 1e-9
ai = [r for r in recs if r["type"] == AI]
assert len(ai) > 300 and [r["seq"] for r in ai] == list(range(len(ai)))
assert all(r["mask"] == 3 and r["raw"][2:] == (0, 0) for r in ai)
assert {r["raw"][0] for r in ai} == {0, 4095} and {r["raw"][1] for r in ai} == {2048}
assert all(b["t_ns"] > a["t_ns"] for a, b in zip(ai, ai[1:]))
# square-wave edges every 50 ms on the device clock (+/- one 5 ms sample period)
edges = [b["t_ns"] for a, b in zip(ai, ai[1:]) if (a["raw"][0] > 2048) != (b["raw"][0] > 2048)]
spacing = [(y - x) / 1e6 for x, y in zip(edges, edges[1:])]
ai_stop = [r for r in recs if r["type"] == EVENT and r["name"] == "AI_STOP"]
gaps = [r for r in recs if r["type"] == EVENT and r["name"] == "AI_GAP"]
# An edge seen late (a stalled sample, e.g. Windows scheduling in this mock) makes one
# interval long and the next short; that is only acceptable next to a reported AI_GAP.
for x, y in zip(edges, edges[1:]):
    assert 40e6 <= y - x <= 60e6 or any(x - 60e6 < g["t_ns"] <= y for g in gaps), (spacing, len(gaps))
assert len(spacing) > 20
assert len(ai_stop) == 1 and ai_stop[0]["a"] == len(ai) and ai_stop[0]["b"] == len(gaps)
# every gap event matches a real interval > 1.5 periods, and vice versa (nothing silent)
long_steps = sum(1 for a, b in zip(ai, ai[1:]) if b["t_ns"] - a["t_ns"] > 7_500_000)
assert long_steps == len(gaps), (long_steps, len(gaps))
issues = integrity_issues(recs, tail)
assert all("analog input sample periods missed" in i or "magnetometer conversion lost" in i for i in issues), issues
assert not gaps or any("analog input sample periods missed" in i for i in issues)
# both stream end records present; IMU/MAG STOP counts still verified
assert not any("STOP" in i for i in issues)
udp_ai = [r for raw in packets for r in parse_udp(raw)["records"] if r["type"] == AI]
assert udp_ai and all(r in ai for r in udp_ai[:50])
print(f"PASS analog input: {len(ai)} MXP B samples on the IMU clock, 10 Hz square edges every 50 ms, "
      f"AI_STOP count verified, {len(gaps)} gap(s) all reported, UDP carries AI")

# ---- MXP B analog output loopback: AO0 (pin 2) jumpered to AI0 (pin 3) in the mock ----
p, out, files, _ = run("loopback", args=["--ai-b", "0,1", "--ai-hz", "1000", "--ao-square", "2,1,4"], duration="2")
assert p.returncode == 0 and "[AO] MXP B AO0 (pin 2): 2 Hz square wave 1.000 V / 4.000 V" in p.stderr, p.stderr
h, recs, tail = read_log(os.path.join(out, files[0]))
assert h["ao_channel"] == 0 and h["ao_hz"] == 2 and h["ao_low_v"] == 1 and h["ao_high_v"] == 4
sets = [r for r in recs if r["type"] == EVENT and r["name"] == "AO_SET"]
hi, lo = round(4 / 0.001220703), round(1 / 0.001220703)
assert sets[0]["a"] == hi and sets[-1]["a"] == 0, "starts high, ends back at 0 V"
assert all(s["a"] in (hi, lo) for s in sets[1:-1]) and len(sets) >= 6
assert all(a["a"] != b["a"] for a, b in zip(sets, sets[1:])), "each AO_SET is a real change"
half = [(b["t_ns"] - a["t_ns"]) / 1e6 for a, b in zip(sets[:-1], sets[1:-1])]
assert all(240 <= d <= 260 for d in half), half  # 2 Hz -> 250 ms half period, on the 1 ms grid
ai = [r for r in recs if r["type"] == AI]
assert all(r["ao_channel"] == 0 and r["ao"] in (hi, lo) for r in ai)
report = "\n".join(loopback_report(h, ai, [r for r in recs if r["type"] == EVENT], [0, 1]))
assert "AI0: follows the output" in report and "AI1: does NOT follow" in report, report
print("PASS analog output loopback: square wave on AO0, every change logged (AO_SET), AI0 follows, AI1 does not, 0 V at exit")

# ======================= perturbation playback (--playback, stdin commands) =======================
import queue
import struct
import time
import zlib

SAFE = 2048  # 2.5 V


def pbk(counts, rate, steps=(0,), channel=0, corrupt=False):
    sb = struct.pack(f"<{len(steps)}I", *steps)
    cb = struct.pack(f"<{len(counts)}H", *counts)
    crc = zlib.crc32(sb + cb) & 0xffffffff
    return b"ICMPLAY1" + struct.pack("<IIIdII", 1, channel, len(counts), rate, len(steps), crc ^ corrupt) + sb + cb


class Device:
    """The mock program in playback mode, driven like the PC does over SSH."""

    def __init__(self, name, extra=()):
        self.out = os.path.join(root, name)
        self.p = subprocess.Popen([exe, "--run", "--continuous", "--out", self.out, "--min-free-mb", "1",
                                   "--ai-b", "0", "--ai-hz", "1000", "--playback", *extra],
                                  stdin=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1)
        self.lines, self.all = queue.Queue(), []
        threading.Thread(target=self._read, daemon=True).start()
        self.wait("[PLAYBACK]")

    def _read(self):
        for line in self.p.stderr:
            self.all.append(line.rstrip()); self.lines.put(line.rstrip())

    def send(self, text):
        self.p.stdin.write(text + "\n"); self.p.stdin.flush()

    def wait(self, prefix, timeout=15, ping=True):
        end = time.time() + timeout
        while time.time() < end:
            try:
                line = self.lines.get(timeout=0.2)
            except queue.Empty:
                if ping: self.send("PING")
                continue
            if line.startswith(prefix): return line
        raise AssertionError(f"timeout waiting for {prefix}; output tail: {self.all[-15:]}")

    def load(self, data, name="t.pbk"):
        path = os.path.join(root, name)
        open(path, "wb").write(data)
        self.send(f"LOAD {path}")

    def close(self):
        self.p.stdin.close(); self.p.wait(30)
        h, recs, tail = read_log(os.path.join(self.out, [f for f in os.listdir(self.out) if f.endswith(".bin")][0]))
        return self.p.returncode, h, recs, tail


def play_events(recs, name):
    return [r for r in recs if r["type"] == EVENT and r["name"] == name]


# ---- normal trial: hold / step / ramp at 100 Hz, three steps ----
counts = [SAFE] * 50 + [3000] * 50 + [SAFE + i * 10 for i in range(100)]
dev = Device("play_ok")
dev.load(pbk(counts, 100.0, (0, 50, 100)))
assert "samples=200 rate_hz=100 steps=3" in dev.wait("[PLAY] LOADED")
dev.send("ARM 300 7")
assert "trial=7 delay_ms=300" in dev.wait("[PLAY] ARMED")
dev.wait("[PLAY] START trial=7")
assert "played=200" in dev.wait("[PLAY] END trial=7")
code, h, recs, tail = dev.close()
assert code == 0 and h["playback"] == 1 and h["ao_safe_v"] == 2.5 and h["watchdog_ms"] == 2000
start, = play_events(recs, "PLAY_START"); end, = play_events(recs, "PLAY_END")
assert (start["a"], start["b"], start["c"]) == (7, 200, 100000) and (end["a"], end["b"], end["c"]) == (7, 200, 1)
loaded, = play_events(recs, "PLAY_LOADED")
assert (start["t_ns"] - loaded["t_ns"]) / 1e6 >= 300 - 5, "countdown honoured"
steps = play_events(recs, "PLAY_STEP")
assert [(s["b"], s["c"]) for s in steps] == [(1, 0), (2, 50), (3, 100)]
assert all(abs((s["t_ns"] - start["t_ns"]) / 1e6 - s["c"] * 10) <= 3 for s in steps)
sets = [s for s in play_events(recs, "AO_SET") if s["c"] == 7 and s["d"] >= 0]
assert [s["d"] for s in sets] == [50] + list(range(100, 200)), "every value change applied, in order"
assert all(s["a"] == counts[s["d"]] for s in sets), "applied value equals the uploaded sample"
assert all(-0.5 <= (s["t_ns"] - start["t_ns"]) / 1e6 - s["d"] * 10 <= 3 for s in sets), "on schedule (1 ms ticks)"
first_ao, last_ao = play_events(recs, "AO_SET")[0], play_events(recs, "AO_SET")[-1]
assert first_ao["a"] == SAFE and first_ao["d"] == -1 and last_ao["a"] == SAFE and last_ao["d"] == -1, "idle and end at 2.5 V"
ai = [r for r in recs if r["type"] == AI]
assert all(r["ao"] is not None and r["raw"][0] == r["ao"] for r in ai), "mock jumper: AI0 reads the output"
assert not [i for i in integrity_issues(recs, tail) if "STOP" in i]
report = "\n".join(loopback_report(h, ai, [r for r in recs if r["type"] == EVENT], [0]))
assert "trial 7:" in report and "complete" in report and "returned to safe 2.500 V: yes" in report, report
print("PASS playback: countdown, 200 samples on the device clock, steps, every change on schedule, 2.5 V idle/end, AI0 follows")

# ---- ABORT mid-trial: output to safe at once, capture keeps recording ----
dev = Device("play_abort")
dev.load(pbk([3500] * 500, 100.0))
dev.wait("[PLAY] LOADED"); dev.send("ARM 0 1"); dev.wait("[PLAY] START")
time.sleep(0.5); dev.send("ABORT")
assert "reason=1" in dev.wait("[PLAY] ABORTED trial=1")
time.sleep(0.5)
code, h, recs, tail = dev.close()
end, = play_events(recs, "PLAY_END")
assert end["c"] == 0 and end["d"] == 1 and 0 < end["b"] < 500
back = [s for s in play_events(recs, "AO_SET") if s["t_ns"] >= end["t_ns"] - 2_000_000]
assert back and back[0]["a"] == SAFE and back[0]["d"] == -1 and back[0]["t_ns"] <= end["t_ns"], "safe before the END record"
assert sum(1 for r in recs if r["type"] == AI and r["t_ns"] > end["t_ns"]) > 300, "recording continued after abort"
print("PASS playback ABORT: output to 2.5 V before the END record, reason logged, recording continues")

# ---- watchdog: PC silent while playing -> safe, recording continues ----
dev = Device("play_watchdog", ["--watchdog-ms", "500"])
dev.load(pbk([3500] * 1000, 100.0))
dev.wait("[PLAY] LOADED"); dev.send("ARM 0 2"); dev.wait("[PLAY] START")
line = dev.wait("[PLAY] ABORTED trial=2", timeout=5, ping=False)
assert "reason=2" in line
code, h, recs, tail = dev.close()
end, = play_events(recs, "PLAY_END")
assert end["d"] == 2 and 350 <= (end["t_ns"] - play_events(recs, "PLAY_START")[0]["t_ns"]) / 1e6 <= 1500
print("PASS playback watchdog: silent PC -> 2.5 V after ~0.5 s, reason logged")

# ---- PC link lost mid-trial: safe, log finalized, clean exit ----
dev = Device("play_linklost")
dev.load(pbk([3500] * 1000, 100.0))
dev.wait("[PLAY] LOADED"); dev.send("ARM 0 3"); dev.wait("[PLAY] START")
code, h, recs, tail = dev.close()   # stdin EOF = SSH session gone
end, = play_events(recs, "PLAY_END")
assert code == 0 and end["d"] == 3 and end["c"] == 0 and tail == 0
assert play_events(recs, "AO_SET")[-1]["a"] == SAFE and any(i for i in ["[PLAY] LINK_LOST" in l for l in dev.all])
assert play_events(recs, "STOP") and play_events(recs, "AI_STOP"), "log finalized"
print("PASS playback link lost: 2.5 V, reason logged, capture stopped and log finalized")

# ---- refused files and commands never reach the output ----
dev = Device("play_refused", ["--ao-max-v", "4"])
for data, expected in ((pbk([SAFE] * 10, 100.0, corrupt=True), "checksum mismatch"),
                       (pbk([SAFE, 4000], 100.0), "outside the allowed output range"),   # 4000 counts > 4 V
                       (pbk([SAFE] * 10, 2000.0), "must be > 0 and <= the analog rate"),
                       (pbk([SAFE] * 10, 100.0, channel=1), "file is for AO1"),
                       (pbk([SAFE] * 10, 100.0, steps=(0, 20)), "step starts"),
                       (b"not a playback file at all", "not a playback file")):
    dev.load(data)
    assert expected in dev.wait("[PLAY] ERROR load"), expected
dev.send("ARM 0 1")
assert "no playback file loaded" in dev.wait("[PLAY] ERROR arm refused")
dev.send("ARM soon 1"); assert "usage" in dev.wait("[PLAY] ERROR usage")
dev.send("FIRE"); assert "unknown command" in dev.wait("[PLAY] ERROR unknown")
code, h, recs, tail = dev.close()
assert not play_events(recs, "PLAY_LOADED") and not play_events(recs, "PLAY_START")
assert {s["a"] for s in play_events(recs, "AO_SET")} == {SAFE}, "output never left 2.5 V"
print("PASS playback refusals: corrupt/out-of-range/too-fast/wrong-channel/bad-steps files and bad commands rejected; output stayed 2.5 V")

for args in (["--playback", "--ao-square", "1,0,5"], ["--playback", "--ao-safe-v", "6"],
             ["--playback", "--watchdog-ms", "100"], ["--playback", "--ao-min-v", "3", "--ao-safe-v", "2.5"]):
    p = subprocess.run([exe, "--run", "--duration", "1", *args], capture_output=True, text=True, timeout=10)
    assert p.returncode == 2 and "[START]" not in p.stderr, (args, p.stderr)
print("PASS playback option checks before hardware access")

shutil.rmtree(root, ignore_errors=True)
print("ALL PASS")
