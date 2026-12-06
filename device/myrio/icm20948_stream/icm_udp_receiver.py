"""Live receiver for icm20948_stream UDP packets (run on the host PC).

    python icm_udp_receiver.py --port 55010            # print rates/loss once per second
    python icm_udp_receiver.py --port 55010 --csv live.csv

UDP is the live view; the myRIO log file is the authoritative record. Loss is
reported from packet sequence gaps and the sender's own queue-drop counter.
"""
import argparse
import csv
import socket
import time

from icm_log import IMU, MAG, EVENT, CONFIG_T, parse_udp


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=55010)
    ap.add_argument("--bind", default="0.0.0.0")
    ap.add_argument("--csv")
    a = ap.parse_args()
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 << 20)
    s.bind((a.bind, a.port)); s.settimeout(0.5)
    out = None
    if a.csv:
        out = csv.writer(open(a.csv, "w", newline=""))
        out.writerow(["seq", "t_s", "ax_g", "ay_g", "az_g", "gx_dps", "gy_dps", "gz_dps"])
    cfg = None; last_pkt = None; lost_pkts = 0; sender_drops = 0
    imu = mag = 0; last_print = time.time(); latest = None
    print(f"listening on {a.bind}:{a.port}")
    while True:
        try:
            data, _ = s.recvfrom(2048)
        except socket.timeout:
            data = None
        if data:
            try:
                p = parse_udp(data)
            except ValueError:
                continue
            if last_pkt is not None and p["packet_seq"] > last_pkt + 1:
                lost_pkts += p["packet_seq"] - last_pkt - 1
            last_pkt = p["packet_seq"]; sender_drops += p["dropped"]
            for r in p["records"]:
                if r["type"] == CONFIG_T:
                    cfg = r
                elif r["type"] == IMU:
                    imu += 1; latest = r
                    if out and cfg:
                        ax, ay, az, gx, gy, gz = r["raw"]
                        out.writerow([r["seq"], r["t_ns"] / 1e9, *(x / cfg["accel_lsb_per_g"] for x in (ax, ay, az)),
                                      *(x / cfg["gyro_lsb_per_dps"] for x in (gx, gy, gz))])
                elif r["type"] == MAG:
                    mag += 1
                elif r["type"] == EVENT:
                    print(f"[EVENT] {r['name']} seq={r['seq']} a={r['a']} b={r['b']}")
        now = time.time()
        if now - last_print >= 1:
            dt = now - last_print
            text = ""
            if latest and cfg:
                ax, ay, az, gx, gy, gz = latest["raw"]
                text = (f" accel=({ax / cfg['accel_lsb_per_g']:+.3f},{ay / cfg['accel_lsb_per_g']:+.3f},{az / cfg['accel_lsb_per_g']:+.3f})g"
                        f" gyro=({gx / cfg['gyro_lsb_per_dps']:+.1f},{gy / cfg['gyro_lsb_per_dps']:+.1f},{gz / cfg['gyro_lsb_per_dps']:+.1f})dps")
            print(f"imu {imu / dt:7.1f} Hz  mag_changes {mag / dt:5.1f}/s  lost_packets {lost_pkts}  sender_drops {sender_drops}{text}")
            imu = mag = 0; last_print = now


if __name__ == "__main__":
    main()
