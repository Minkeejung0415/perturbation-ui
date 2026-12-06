"""Read icm20948_stream logs (.bin, or .part from an interrupted run) and UDP packets.

Usage:
    python icm_log.py LOG.bin                 # summary only
    python icm_log.py LOG.bin --csv OUTPREFIX # writes OUTPREFIX_imu.csv, _mag.csv, _events.csv

Record layout (32 bytes, little-endian) is defined in records.h.
"""
import argparse
import csv
import struct
import sys

HEADER = struct.Struct("<12s3I7d2q4I32s112x")
RECORD = struct.Struct("<BBHIq7hH")
EVENT_PAYLOAD = struct.Struct("<4i")
CONFIG = struct.Struct("<BBHIq4f")
UDP_HEADER = struct.Struct("<4sHHIHHq")
IMU, MAG, EVENT, CONFIG_T, AI = 1, 2, 3, 4, 5
ACCEL_SAT, GYRO_SAT, AFTER_GAP = 1, 2, 4
EVENTS = {1: "START", 2: "FIFO_OVERFLOW", 3: "FIFO_RESYNC", 4: "SLV0_NACK",
          5: "DISK_DROP", 6: "STOP", 7: "LATE_POLL", 8: "MAG_SKIP", 9: "MAG_TIMEOUT",
          10: "AI_STOP", 11: "AI_GAP", 12: "AO_SET", 13: "PLAY_LOADED", 14: "PLAY_START",
          15: "PLAY_END", 16: "PLAY_STEP"}
ABORT_REASONS = {1: "ABORT command", 2: "watchdog (PC silent)", 3: "PC link lost", 4: "program stopping"}
# Events that mean a sensor sample never reached the device log.
LOSS_EVENTS = {"FIFO_OVERFLOW": "IMU samples lost (FIFO overflow)",
               "FIFO_RESYNC": "IMU batch discarded (misaligned FIFO)",
               "MAG_SKIP": "magnetometer conversion lost (AK09916 ST1.DOR)",
               "DISK_DROP": "records dropped before reaching disk",
               "SLV0_NACK": "magnetometer auxiliary I2C NACK",
               "AI_GAP": "analog input sample periods missed"}
AI_VOLTS_PER_COUNT = 0.001220703  # MXP A/B analog input, 12-bit 0-5 V
assert HEADER.size == 256 and RECORD.size == 32 and CONFIG.size == 32 and UDP_HEADER.size == 24


def parse_header(data):
    if len(data) < HEADER.size:
        raise ValueError("truncated log header")
    f = HEADER.unpack_from(data)
    if f[0] != b"ICM20948LOG\0":
        raise ValueError("not an icm20948_stream log")
    keys = ["magic", "version", "header_size", "record_size", "odr_hz", "accel_lsb_per_g",
            "gyro_lsb_per_dps", "mag_ut_per_lsb", "temp_lsb_per_c", "temp_offset_c", "spi_khz",
            "start_unix_ns", "start_mono_ns", "odr_div", "accel_fs_g", "gyro_fs_dps", "poll_us", "build"]
    h = dict(zip(keys, f))
    if h["version"] not in (1, 2) or h["header_size"] != 256 or h["record_size"] != 32:
        raise ValueError("unsupported log format")
    if h["version"] == 2:
        h.update(zip(("mag_dly", "aux_cycled", "mag_policy"), struct.unpack_from("<3I", data, 144)))
        h["ai_mask"], = struct.unpack_from("<I", data, 156)
        h["ai_hz"], h["ai_volts_per_count"] = struct.unpack_from("<2f", data, 160)
        ao_plus1, h["ao_hz"], h["ao_low_v"], h["ao_high_v"] = struct.unpack_from("<I3f", data, 168)
        h["ao_channel"] = ao_plus1 - 1 if ao_plus1 else None
        h["playback"], h["ao_safe_v"], h["watchdog_ms"] = struct.unpack_from("<IfI", data, 184)
    h["build"] = h["build"].split(b"\0")[0].decode()
    return h


def parse_record(buf, offset=0):
    """Return a dict for one 32-byte record."""
    typ, flags, code, seq, t_ns, *v = RECORD.unpack_from(buf, offset)
    v = v[:7]
    if typ == IMU:
        return {"type": IMU, "flags": flags, "seq": seq, "t_ns": t_ns, "raw": tuple(v[:6]), "temp_raw": v[6]}
    if typ == MAG:
        return {"type": MAG, "flags": flags, "seq": seq, "t_ns": t_ns, "raw": tuple(v[:3]),
                "st1": v[3] & 0xff, "st2": v[4] & 0xff}
    if typ == EVENT:
        a, b, c, d = EVENT_PAYLOAD.unpack_from(buf, offset + 16)
        return {"type": EVENT, "code": code, "name": EVENTS.get(code, str(code)), "seq": seq, "t_ns": t_ns,
                "a": a, "b": b, "c": c, "d": d}
    if typ == AI:  # MXP B AI0..AI3 raw counts (0..4095); v[4] = channel mask
        return {"type": AI, "flags": flags, "seq": seq, "t_ns": t_ns, "raw": tuple(x & 0xffff for x in v[:4]),
                "mask": v[4] & 0xf, "ao": (v[5] & 0xffff) if v[6] else None, "ao_channel": v[6] - 1 if v[6] else None}
    if typ == CONFIG_T:
        _, _, ver, _, t_ns, odr, alsb, glsb, mut = CONFIG.unpack_from(buf, offset)
        return {"type": CONFIG_T, "odr_hz": odr, "accel_lsb_per_g": alsb, "gyro_lsb_per_dps": glsb, "mag_ut_per_lsb": mut}
    return {"type": typ, "unknown": True}


def read_log(path):
    with open(path, "rb") as fh:
        data = fh.read()
    h = parse_header(data)
    body = data[h["header_size"]:]
    usable = len(body) - len(body) % 32  # a power cut may leave a partial last record
    records = [parse_record(body, i) for i in range(0, usable, 32)]
    return h, records, len(body) - usable


def parse_udp(packet):
    if len(packet) < UDP_HEADER.size:
        raise ValueError("truncated UDP header")
    magic, ver, rsize, pseq, count, dropped, t_send = UDP_HEADER.unpack_from(packet)
    if magic != b"ICMU" or ver != 1 or rsize != 32 or len(packet) != 24 + 32 * count:
        raise ValueError("bad packet")
    return {"packet_seq": pseq, "dropped": dropped, "t_send_ns": t_send,
            "records": [parse_record(packet, 24 + 32 * i) for i in range(count)]}


def integrity_issues(recs, tail=0):
    issues = []
    if tail: issues.append(f"trailing partial record: {tail} bytes")
    for typ, label in ((IMU, "IMU"), (MAG, "MAG"), (AI, "AI")):
        rows = [r for r in recs if r["type"] == typ]
        expected = 0
        for r in rows:
            if r["seq"] != expected:
                issues.append(f"{label} sequence discontinuity: expected {expected}, got {r['seq']}")
            expected = (r["seq"] + 1) & 0xffffffff
        backwards = sum(b["t_ns"] < a["t_ns"] for a, b in zip(rows, rows[1:]))
        if backwards: issues.append(f"{label} timestamps move backwards {backwards} time(s)")
    # Two streams share the file: sensor (IMU/MAG/events, ends with STOP) and
    # analog input (AI, ends with AI_STOP). Each end record must follow all of
    # its stream's rows and carry matching counts.
    def last_index(pred):
        return max((i for i, r in enumerate(recs) if pred(r)), default=-1)
    stop_i = last_index(lambda r: r["type"] == EVENT and r["code"] == 6)
    if stop_i < 0 or stop_i < last_index(lambda r: r["type"] in (IMU, MAG)):
        issues.append("missing final STOP record; completion unverified")
    else:
        stop = recs[stop_i]
        for typ, field, label in ((IMU, "a", "IMU"), (MAG, "b", "MAG")):
            if stop[field] != sum(r["type"] == typ for r in recs):
                issues.append(f"{label} STOP count does not match recorded rows")
    ai_rows = sum(r["type"] == AI for r in recs)
    ai_stop_i = last_index(lambda r: r["type"] == EVENT and r["code"] == 10)
    if ai_rows or ai_stop_i >= 0:
        if ai_stop_i < last_index(lambda r: r["type"] == AI):
            issues.append("missing final AI_STOP record; analog completion unverified")
        elif recs[ai_stop_i]["a"] != ai_rows:
            issues.append("AI_STOP count does not match recorded analog rows")
    for name, what in LOSS_EVENTS.items():
        n = sum(1 for r in recs if r["type"] == EVENT and r["name"] == name)
        if n: issues.append(f"{what}: {n} event(s)")
    gaps = sum(1 for r in recs if r["type"] == IMU and r.get("flags", 0) & AFTER_GAP)
    if gaps: issues.append(f"IMU gap flags: {gaps}")
    return issues


def playback_report(h, ai, ev, chans):
    """Perturbation playback: per trial, when it started (device clock), how it ended,
    whether each output change happened on schedule (start + index / rate), and, for
    AI channels wired to the output, how closely the measured voltage followed."""
    vpc = h.get("ai_volts_per_count") or AI_VOLTS_PER_COUNT
    ch = h["ao_channel"]
    lines = [f"PLAYBACK on MXP B AO{ch} (pin {2 + 2 * ch}): safe {h['ao_safe_v']:.3f} V, watchdog {h['watchdog_ms']} ms"]
    starts = [e for e in ev if e["name"] == "PLAY_START"]
    ends = [e for e in ev if e["name"] == "PLAY_END"]
    sets = [e for e in ev if e["name"] == "AO_SET"]
    for s in starts:
        trial, n, rate = s["a"], s["b"], s["c"] / 1000
        end = next((e for e in ends if e["a"] == trial and e["t_ns"] >= s["t_ns"]), None)
        how = ("no PLAY_END (log cut off)" if end is None else "complete" if end["c"] == 1
               else f"ABORTED by {ABORT_REASONS.get(end['d'], end['d'])} after {end['b']}/{n} samples")
        steps = [e for e in ev if e["name"] == "PLAY_STEP" and e["a"] == trial and e["t_ns"] >= s["t_ns"]
                 and (end is None or e["t_ns"] <= end["t_ns"])]
        changes = [e for e in sets if e["c"] == trial and e["d"] >= 0 and e["t_ns"] >= s["t_ns"]
                   and (end is None or e["t_ns"] <= end["t_ns"])]
        late = [(e["t_ns"] - s["t_ns"]) / 1e6 - e["d"] / rate * 1000 for e in changes]
        lines.append(f"  trial {trial}: started t={s['t_ns'] / 1e9:.6f} s, {n} samples at {rate:g} Hz, {how}; "
                     f"{len(steps)} step(s), {len(changes)} output changes")
        if late:
            late.sort()
            lines.append(f"    output change vs schedule: median {late[len(late) // 2]:+.3f} ms, "
                         f"max {late[-1]:+.3f} ms after start + index/rate")
        if end is not None:
            back = next((e for e in sets if e["t_ns"] >= end["t_ns"] - 1_000_000 and e["d"] == -1), None)
            safe_ok = back is not None or (changes and changes[-1]["a"] == round(h["ao_safe_v"] / vpc))
            lines.append(f"    output returned to safe {h['ao_safe_v']:.3f} V: {'yes' if safe_ok else 'NOT CONFIRMED'}")
        span = [r for r in ai if r["t_ns"] >= s["t_ns"] and (end is None or r["t_ns"] <= end["t_ns"]) and r["ao"] is not None]
        for c in chans:
            err = [(r["raw"][c] - r["ao"]) * vpc * 1000 for r in span]
            if not err: continue
            within = sum(abs(x) < 50 for x in err) / len(err)
            if within < 0.5:
                lines.append(f"    AI{c}: does not follow the output (not wired to AO{ch})")
            else:
                lines.append(f"    AI{c} - commanded: mean {sum(err) / len(err):+.1f} mV, worst {max(abs(x) for x in err):.1f} mV "
                             f"({within * 100:.1f}% of samples within 50 mV; transitions included)")
    return lines


def loopback_report(h, ai, ev, chans):
    """AO -> AI check. For each confirmed AO change (AO_SET), find the first AI sample
    within 5% of full scale of the new level, on every sampled channel. A channel that
    follows (nearly) every edge is wired to the output; report its delay and accuracy."""
    sets = [e for e in ev if e["name"] == "AO_SET"]
    if not sets or h.get("ao_channel") is None:
        return []
    if h.get("playback"):
        return playback_report(h, ai, ev, chans)
    vpc = h.get("ai_volts_per_count") or AI_VOLTS_PER_COUNT
    lines = [f"AO (MXP B AO{h['ao_channel']}, pin {2 + 2 * h['ao_channel']}): {h['ao_hz']:g} Hz square "
             f"{h['ao_low_v']:.3f}/{h['ao_high_v']:.3f} V, {len(sets)} confirmed output changes"]
    edges = sets[1:-1] if len(sets) > 2 else sets  # skip the initial set and the final return to 0 V
    times = [r["t_ns"] for r in ai]
    import bisect
    for c in chans:
        delays, missed = [], 0
        for e in edges:
            target = e["a"]
            i = bisect.bisect_right(times, e["t_ns"])
            nxt = edges[edges.index(e) + 1]["t_ns"] if e is not edges[-1] else float("inf")
            hit = next((ai[k] for k in range(i, len(ai)) if ai[k]["t_ns"] < nxt and abs(ai[k]["raw"][c] - target) <= 205), None)
            if hit is None: missed += 1
            else: delays.append((hit["t_ns"] - e["t_ns"]) / 1e6)
        if not edges: continue
        followed = len(delays) / len(edges)
        if followed < 0.9:
            lines.append(f"  AI{c}: does NOT follow the output ({len(delays)}/{len(edges)} edges) -> not wired to AO, or no signal")
            continue
        delays.sort()
        # settled level accuracy: AI samples while the output had been steady for > 5 ms
        err = []
        for k, r in enumerate(ai):
            if r["ao"] is None: continue
            j = bisect.bisect_right([e["t_ns"] for e in sets], r["t_ns"]) - 1
            if j >= 0 and r["t_ns"] - sets[j]["t_ns"] > 5_000_000:
                err.append((r["raw"][c] - r["ao"]) * vpc * 1000)
        mean_err = sum(err) / len(err) if err else float("nan")
        worst = max((abs(x) for x in err), default=float("nan"))
        lines.append(f"  AI{c}: follows the output on {len(delays)}/{len(edges)} edges; first AI sample at the new level "
                     f"{delays[len(delays) // 2]:.2f} ms after the confirmed change (median), max {delays[-1]:.2f} ms; "
                     f"settled AI - AO = {mean_err:+.1f} mV mean, {worst:.1f} mV worst")
    return lines


def fitted_times(imu, odr):
    """Least-squares line t = a + b*seq per gap-free segment; removes per-batch jitter."""
    out, start = [None] * len(imu), 0
    for i in range(1, len(imu) + 1):
        if i == len(imu) or imu[i]["flags"] & AFTER_GAP or imu[i]["seq"] != imu[i-1]["seq"] + 1:
            seg = imu[start:i]
            n = len(seg)
            if n >= 2:
                xs = [r["seq"] for r in seg]; ys = [r["t_ns"] for r in seg]
                mx = sum(xs) / n; my = sum(ys) / n
                sxx = sum((x - mx) ** 2 for x in xs)
                b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
                for k, x in enumerate(xs): out[start + k] = my + b * (x - mx)
            else:
                for k, r in enumerate(seg): out[start + k] = r["t_ns"]
            start = i
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("log"); ap.add_argument("--csv", metavar="PREFIX")
    a = ap.parse_args()
    h, recs, tail = read_log(a.log)
    imu = [r for r in recs if r["type"] == IMU]
    mag = [r for r in recs if r["type"] == MAG]
    ev = [r for r in recs if r["type"] == EVENT]
    span = (imu[-1]["t_ns"] - imu[0]["t_ns"]) / 1e9 if len(imu) > 1 else 0
    print(f"{h['build']}: nominal {h['odr_hz']:.1f} Hz, accel +/-{h['accel_fs_g']} g, gyro +/-{h['gyro_fs_dps']} dps, SPI {h['spi_khz']:.0f} kHz")
    print(f"IMU {len(imu)} samples over {span:.2f} s ({(len(imu) - 1) / span if span else 0:.1f} Hz measured); MAG {len(mag)}")
    print(f"gaps {sum(1 for r in imu if r['flags'] & AFTER_GAP)}, accel-sat {sum(1 for r in imu if r['flags'] & ACCEL_SAT)}, "
          f"gyro-sat {sum(1 for r in imu if r['flags'] & GYRO_SAT)}, trailing partial bytes {tail}")
    if "mag_dly" in h:
        print(f"capture config: aux_cycled={h['aux_cycled']} mag_policy={h['mag_policy']} (1=XYZ changes, 2=every conversion)")
    else:
        print("capture config: legacy file; magnetic delay/scheduling not recorded")
    every_conversion = h.get("mag_policy") == 2
    issues = integrity_issues(recs, tail)
    for issue in issues: print(f"WARNING: {issue}")
    if not issues and every_conversion:
        analog = " and every analog sample" if any(r["type"] == AI for r in recs) else ""
        print(f"COMPLETE: every IMU sample, every magnetometer conversion{analog} is in this log "
              "(contiguous sequences, matching STOP counts, no overflow/resync/DOR/gap/disk-drop events)")
    elif not issues:
        print("record continuity and STOP counts verified; magnetometer completeness not tracked by this older capture")
    ai = [r for r in recs if r["type"] == AI]
    if ai:
        aspan = (ai[-1]["t_ns"] - ai[0]["t_ns"]) / 1e9
        chans = [c for c in range(4) if h.get("ai_mask", ai[0]["mask"]) & (1 << c)]
        print(f"AI (MXP B {', '.join(f'AI{c}' for c in chans)}): {len(ai)} samples at "
              f"{(len(ai) - 1) / aspan if aspan else 0:.1f} Hz (nominal {h.get('ai_hz', 0):g} Hz), same clock as the IMU")
        for line in loopback_report(h, ai, ev, chans): print(line)
    timeouts = sum(1 for r in ev if r["name"] == "MAG_TIMEOUT")
    if timeouts: print(f"note: {timeouts} magnetometer read timeout(s), each retried at the next poll (a real loss would also raise MAG_SKIP)")
    if len(mag) > 10 and span:
        pairs = list(zip(mag, mag[1:]))
        mspan = (mag[-1]["t_ns"] - mag[0]["t_ns"]) / 1e9
        rate = (len(mag) - 1) / mspan if mspan else 0
        dts = [(y["t_ns"] - x["t_ns"]) / 1e6 for x, y in pairs]
        edges = [(0, 7.5), (7.5, 12.5), (12.5, 17.5), (17.5, 22.5), (22.5, 1e9)]
        hist = " ".join(f"{lo:g}-{hi:g}ms:{sum(lo < d <= hi for d in dts)}" if hi < 1e9 else f">{lo:g}ms:{sum(d > lo for d in dts)}"
                        for lo, hi in edges)
        if every_conversion:
            print(f"MAG {rate:.1f} conversions/s (AK09916 continuous mode, nominal 100 Hz, its own oscillator)")
        else:
            print(f"MAG observed XYZ changes: {rate:.1f}/s; not a conversion or loss rate")
        print(f"  intervals {hist}")
    for e in ev:
        if e["name"] not in ("LATE_POLL",):
            print(f"  event {e['name']} at seq {e['seq']} t={e['t_ns'] / 1e9:.3f}s a={e['a']} b={e['b']} c={e['c']} d={e['d']}")
    if not a.csv:
        return
    fit = fitted_times(imu, h["odr_hz"])
    with open(a.csv + "_imu.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["seq", "t_est_s", "t_fit_s", "ax_g", "ay_g", "az_g", "gx_dps", "gy_dps", "gz_dps", "temp_c", "after_gap", "accel_sat", "gyro_sat"])
        for r, tf in zip(imu, fit):
            ax, ay, az, gx, gy, gz = r["raw"]
            w.writerow([r["seq"], f"{r['t_ns'] / 1e9:.6f}", f"{tf / 1e9:.6f}",
                        *(f"{x / h['accel_lsb_per_g']:.6f}" for x in (ax, ay, az)),
                        *(f"{x / h['gyro_lsb_per_dps']:.5f}" for x in (gx, gy, gz)),
                        f"{r['temp_raw'] / h['temp_lsb_per_c'] + h['temp_offset_c']:.2f}",
                        int(bool(r["flags"] & AFTER_GAP)), int(bool(r["flags"] & ACCEL_SAT)), int(bool(r["flags"] & GYRO_SAT))])
    with open(a.csv + "_mag.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["seq", "t_read_s", "mx_uT", "my_uT", "mz_uT", "overflow"])
        for r in mag:
            w.writerow([r["seq"], f"{r['t_ns'] / 1e9:.6f}", *(f"{x * h['mag_ut_per_lsb']:.2f}" for x in r["raw"]), int(bool(r["flags"] & 1))])
    with open(a.csv + "_events.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["event", "imu_seq", "t_s", "a", "b", "c", "d"])
        for e in ev:
            w.writerow([e["name"], e["seq"], f"{e['t_ns'] / 1e9:.6f}", e["a"], e["b"], e["c"], e["d"]])
    written = [f"{a.csv}_imu.csv", f"{a.csv}_mag.csv", f"{a.csv}_events.csv"]
    if ai:
        vpc = h.get("ai_volts_per_count") or AI_VOLTS_PER_COUNT
        chans = [c for c in range(4) if h.get("ai_mask", ai[0]["mask"]) & (1 << c)]
        with open(a.csv + "_ai.csv", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["seq", "t_s", *(f"ai{c}_V" for c in chans), "ao_V"])
            for r in ai:
                w.writerow([r["seq"], f"{r['t_ns'] / 1e9:.6f}", *(f"{r['raw'][c] * vpc:.4f}" for c in chans),
                            "" if r["ao"] is None else f"{r['ao'] * vpc:.4f}"])
        written.append(f"{a.csv}_ai.csv")
    print("wrote " + ", ".join(written))


if __name__ == "__main__":
    sys.exit(main())
