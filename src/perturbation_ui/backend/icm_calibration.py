"""Three-second pre-recording baseline; no hardware or GUI dependencies."""
import numpy as np

class StillnessCalibration:
    def __init__(self):
        self.imu = []
        self.mag = []
        self.result = None
        self.message = 'Calibrating: keep the IMU still for 3 seconds.'

    def add(self, kind, seq, stamp, values, flags):
        if self.result is not None:
            return
        if kind not in (1, 2):
            return
        rows = self.imu if kind == 1 else self.mag
        if flags & 1 or (kind == 1 and flags) or (kind == 2 and flags & 4):
            self.reset('Sensor error during calibration; keep still to retry.')
            return
        if rows and (seq != rows[-1][0] + 1 or stamp <= rows[-1][1]):
            self.reset('Data gap during calibration; keep still to retry.')
            return
        if len(rows) >= 20000:
            self.reset('Calibration window incomplete; keep still to retry.')
            return
        rows.append((seq, stamp, *values))
        if kind != 1 or stamp - self.imu[0][1] < 3:
            return
        a = np.asarray(self.imu)
        m = np.asarray(self.mag)
        if len(a) < 30 or len(m) < 3 or m[-1, 1] - m[0, 1] < 2.8:
            self.reset('Insufficient sensor data; keep still to retry.')
            return
        acc, gyro = a[:, 2:5], a[:, 5:8]
        if np.any(acc.std(0) >= .02) or np.any(np.abs(gyro - np.median(gyro, axis=0)).max(0) >= 5):
            self.reset('Movement detected; keep still for another 3 seconds.')
            return
        self.result = dict(valid=True, seconds=3, start_s=float(a[0, 1]),
            end_s=float(a[-1, 1]), imu_samples=len(a), mag_samples=len(m),
            gyro_bias_dps=gyro.mean(0).tolist(), accel_rest_g=acc.mean(0).tolist(),
            mag_rest_uT=m[:, 2:5].mean(0).tolist())
        self.message = 'Ready: baseline accepted. Press Start recording.'

    def reset(self, message):
        self.imu.clear()
        self.mag.clear()
        self.message = message
