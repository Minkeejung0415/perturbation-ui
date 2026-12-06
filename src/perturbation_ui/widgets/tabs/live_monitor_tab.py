"""Live sensor diagnostics; acquisition and recording run outside the GUI thread."""
from collections import deque
from datetime import datetime
from pathlib import Path
import queue
import time

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QComboBox, QLineEdit, QPushButton, QFileDialog, QCheckBox, QDoubleSpinBox, QSpinBox, QScrollArea, QFrame, QSizePolicy, QLayout)
import numpy as np
import pyqtgraph as pg
from perturbation_ui.backend.telemetry import CHANNELS, CaptureSession, SimulatedSource, SshSource, PasswordSshSource

from perturbation_ui.backend.icm_stream import IcmCaptureSession

from perturbation_ui.backend.icm_ssh import SshIcmSource
from perturbation_ui.backend.myrio_playback import OutputMapping

def peak_envelope(times, values, max_points=5000):
    """Keep both extrema per time-ordered bucket, plus the capture endpoints."""
    n = len(times)
    if n <= max_points:
        return times, values
    buckets = max(1, (max_points - 2) // 2)
    width = (n + buckets - 1) // buckets
    full = n // width
    blocks = values[:full * width].reshape(full, width)
    offsets = np.arange(full) * width
    indices = [np.array([0, n - 1]), offsets + blocks.argmin(axis=1),
               offsets + blocks.argmax(axis=1)]
    if full * width < n:
        tail = values[full * width:]
        indices.append(full * width + np.array([tail.argmin(), tail.argmax()]))
    selected = np.unique(np.concatenate(indices))
    return times[selected], values[selected]


class LiveMonitorTab(QWidget):
    capture_changed = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.session = None
        self.active = False
        self.stopping = False  # Stop pressed: download/convert may run without data events
        self.allowed = True
        self.imu_rows = []
        self.ai_rows = deque(maxlen=50000)  # analog display window (>= 5 s at 5 kHz)
        self.mag_rows = []
        self.rows = deque()  # Retain the entire current capture for plotting.
        self.last_received = time.monotonic()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.scroll_area = QScrollArea(self)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(self.scroll_area)
        self.page = QWidget()
        layout = QVBoxLayout(self.page)
        layout.setContentsMargins(20, 20, 20, 24)
        layout.setSpacing(14)
        layout.setSizeConstraint(QLayout.SizeConstraint.SetMinAndMaxSize)
        self.scroll_area.setWidget(self.page)
        title = QLabel("myRIO sensor monitor")
        layout.addWidget(title)
        layout.addWidget(QLabel("Live XYZ readings and PC CSV recording. This does not start a perturbation experiment."))
        form = QHBoxLayout()
        self.source = QComboBox()
        self.source.addItems(["Simulated sensor", "myRIO over SSH", "myRIO ICM-20948 over SSH"])
        self.host = QLineEdit("172.16.0.1")
        self.user = QLineEdit("admin")
        form.addWidget(QLabel("Source")); form.addWidget(self.source)
        form.addWidget(QLabel("Host")); form.addWidget(self.host)
        form.addWidget(QLabel("User")); form.addWidget(self.user)
        layout.addLayout(form)
        self.udp_port = QSpinBox()
        self.udp_port.setRange(1, 65535); self.udp_port.setValue(55010)
        self.udp_port.setPrefix("Local UDP port: ")
        layout.addWidget(self.udp_port)
        self.icm_spi = QSpinBox()
        self.icm_spi.setRange(10, 4000); self.icm_spi.setValue(1000)
        self.icm_spi.setPrefix("SPI speed: "); self.icm_spi.setSuffix(" kHz")
        self.icm_spi.setToolTip("1000 kHz recommended. Full-rate (1125 Hz) capture needs at least 460 kHz; the device refuses slower speeds.")
        layout.addWidget(self.icm_spi)
        self.icm_executable = QLineEdit("/home/admin/icm20948_stream_v8")
        self.icm_executable.setPlaceholderText("Device executable path")
        layout.addWidget(self.icm_executable)
        # MXP B analog input (0-5 V; AI0..AI3 = pins 3,5,7,9, AGND = pin 6), sampled on the
        # myRIO clock with the IMU. Needs icm20948_stream v6 or later.
        ai_row = QHBoxLayout()
        self.ai_label = QLabel("MXP B analog input (0-5 V, AGND pin 6):")
        self.ai_checks = [QCheckBox(f"AI{c} (pin {3 + 2 * c})") for c in range(4)]
        self.ai_hz = QSpinBox()
        self.ai_hz.setRange(10, 5000); self.ai_hz.setValue(1000)
        self.ai_hz.setPrefix("Rate: "); self.ai_hz.setSuffix(" Hz")
        ai_row.addWidget(self.ai_label)
        for box in self.ai_checks: ai_row.addWidget(box)
        ai_row.addWidget(self.ai_hz); ai_row.addStretch()
        layout.addLayout(ai_row)
        # MXP B analog output: square wave generated on the myRIO (icm20948_stream v7+),
        # switched on the analog sample clock; each confirmed change is logged.
        ao_row = QHBoxLayout()
        self.ao_enable = QCheckBox("MXP B analog output square wave on")
        self.ao_channel = QComboBox(); self.ao_channel.addItems(["AO0 (pin 2)", "AO1 (pin 4)"])
        self.ao_hz = QDoubleSpinBox(); self.ao_hz.setRange(0.01, 500); self.ao_hz.setDecimals(2); self.ao_hz.setValue(1)
        self.ao_hz.setPrefix("Freq: "); self.ao_hz.setSuffix(" Hz")
        self.ao_low = QDoubleSpinBox(); self.ao_low.setRange(0, 5); self.ao_low.setDecimals(3); self.ao_low.setValue(0)
        self.ao_low.setPrefix("Low: "); self.ao_low.setSuffix(" V")
        self.ao_high = QDoubleSpinBox(); self.ao_high.setRange(0, 5); self.ao_high.setDecimals(3); self.ao_high.setValue(5)
        self.ao_high.setPrefix("High: "); self.ao_high.setSuffix(" V")
        for widget in (self.ao_enable, self.ao_channel, self.ao_hz, self.ao_low, self.ao_high): ao_row.addWidget(widget)
        ao_row.addStretch()
        layout.addLayout(ao_row)
        # Perturbation playback (icm20948_stream v8+): the Experiment tab's trials are played
        # on the selected AO channel by the myRIO itself (start the app with --myrio).
        play_row = QHBoxLayout()
        self.play_enable = QCheckBox("Perturbation playback on the AO channel above (safe 2.5 V)")
        self.play_variable = QLineEdit(); self.play_variable.setPlaceholderText("Output variable (blank = first in library)")
        self.play_vpu = QLineEdit(); self.play_vpu.setPlaceholderText("V per unit (blank = from library limits)")
        for widget in (self.play_enable, self.play_variable, self.play_vpu): play_row.addWidget(widget)
        play_row.addStretch()
        layout.addLayout(play_row)
        self.udp_notice = QLabel("SSH starts and stops the device capture. Live data uses UDP; the PC address is detected automatically. "
            "The myRIO's binary log is the complete record; the UDP CSV is a live copy that can miss packets.")
        self.udp_notice.setWordWrap(True)
        layout.addWidget(self.udp_notice)
        self.retrieve = QCheckBox("After Stop, download the complete device log and convert it to CSV (<name>_device.bin / _device.csv)")
        self.retrieve.setChecked(True)
        self.delete_remote = QCheckBox("Then delete it from the myRIO (only after a size-verified download)")
        self.retrieve.toggled.connect(self.refresh_controls)
        layout.addWidget(self.retrieve); layout.addWidget(self.delete_remote)
        auth_row = QHBoxLayout()
        self.auth = QComboBox()
        self.auth.addItems(["Password", "SSH key"])
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.password.setPlaceholderText("SSH password (not saved)")
        auth_row.addWidget(self.auth)
        auth_row.addWidget(self.password)
        layout.addLayout(auth_row)
        self.auth.currentIndexChanged.connect(self.refresh_controls)
        self.notice = QLabel("Enter the SSH password used in your terminal. It is cleared after capture begins and is not saved. The host must already be verified in SSH.")
        self.notice.setWordWrap(True)
        layout.addWidget(self.notice)
        self.safe = QCheckBox("FPGA is exclusively available and experimental actuators are disconnected (test resets FPGA)")
        layout.addWidget(self.safe)
        output_row = QHBoxLayout()
        self.output = QLineEdit(self.new_path())
        self.browse = QPushButton("Save location?")
        self.browse.clicked.connect(self.choose_output)
        output_row.addWidget(QLabel("CSV")); output_row.addWidget(self.output); output_row.addWidget(self.browse)
        layout.addLayout(output_row)
        duration_row = QHBoxLayout()
        self.continuous = QCheckBox("Continuous (until Stop)")
        self.duration = QDoubleSpinBox()
        self.duration.setRange(.1, 31536000)
        self.duration.setValue(10)
        self.duration.setSuffix(" s")
        duration_row.addWidget(QLabel("Duration"))
        duration_row.addWidget(self.duration)
        duration_row.addWidget(self.continuous)
        layout.addLayout(duration_row)
        self.continuous.toggled.connect(self.refresh_controls)
        actions = QHBoxLayout()
        self.calibrate = QCheckBox("Calibrate before recording (keep IMU still for 3 seconds)")
        self.calibrate.setChecked(True)
        layout.addWidget(self.calibrate)
        self.record_button = QPushButton("Start recording")
        self.record_button.setEnabled(False)
        self.record_button.clicked.connect(self.begin_recording)
        layout.addWidget(self.record_button)
        self.start_button = QPushButton("Capture")
        self.stop_button = QPushButton("Stop capture")
        self.start_button.clicked.connect(self.start_capture)
        self.stop_button.clicked.connect(self.stop_capture)
        actions.addWidget(self.start_button); actions.addWidget(self.stop_button); actions.addStretch()
        layout.addLayout(actions)
        self.status = QLabel("Ready ? simulated sensor selected")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.plot = pg.PlotWidget()
        self.plot.setLabel("bottom", "myRIO read start", units="s")
        self.plot.setLabel("left", "Acceleration", units="g")
        self.plot.addLegend(); self.plot.showGrid(x=True, y=True)
        self.curves = [self.plot.plot(name=name, pen=pg.mkPen(color, width=2))
                       for (_,name,_),color in zip(CHANNELS, ("#2995ff", "#ef9c30", "#39b87f"))]
        layout.addWidget(self.plot)
        self.gyro_plot = pg.PlotWidget(); self.mag_plot = pg.PlotWidget()
        self.icm_curves = []
        for plot, label, unit in ((self.gyro_plot, "Angular velocity", "deg/s"), (self.mag_plot, "Magnetic field", "uT")):
            plot.setLabel("left", label, units=unit); plot.setLabel("bottom", "Device estimated time", units="s")
            plot.addLegend(); plot.showGrid(x=True, y=True)
            self.icm_curves.append([plot.plot(name=axis, pen=pg.mkPen(color, width=2))
                                   for axis, color in zip(("X", "Y", "Z"), ("#2995ff", "#ef9c30", "#39b87f"))])
            layout.addWidget(plot)
        self.analog_status = QLabel()
        self.analog_status.setWordWrap(True)
        layout.addWidget(self.analog_status)
        self.ao_status = QLabel()
        self.ao_status.setWordWrap(True)
        layout.addWidget(self.ao_status)
        self.ai_plot = pg.PlotWidget()
        self.ai_plot.setLabel("left", "MXP B analog in / out", units="V")
        self.ai_plot.setLabel("bottom", "Device estimated time (last 5 s, every sample)", units="s")
        self.ai_plot.addLegend(); self.ai_plot.showGrid(x=True, y=True)
        # Fixed full input range: autoscaling would magnify 1-count (1.2 mV) noise into a fake waveform.
        self.ai_plot.setYRange(-0.1, 5.1, padding=0); self.ai_plot.enableAutoRange(axis='y', enable=False)
        self.ai_curves = [self.ai_plot.plot(name=f"AI{c}", pen=pg.mkPen(color, width=2))
                          for c, color in enumerate(("#2995ff", "#ef9c30", "#39b87f", "#c05bd6"))]
        self.ao_curve = self.ai_plot.plot(name="AO set", pen=pg.mkPen("#e04848", width=1, style=Qt.PenStyle.DashLine))
        layout.addWidget(self.ai_plot)
        for graph in (self.plot, self.gyro_plot, self.mag_plot, self.ai_plot):
            graph.setMinimumHeight(420)
            graph.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        layout.addStretch()
        self.source.currentIndexChanged.connect(self.refresh_controls)
        self.safe.toggled.connect(self.refresh_controls)
        for box in self.ai_checks: box.toggled.connect(self.refresh_controls)
        self.ao_enable.toggled.connect(self.refresh_controls)
        self.play_enable.toggled.connect(self.refresh_controls)
        for spin in (self.ao_hz, self.ao_low, self.ao_high): spin.valueChanged.connect(self.refresh_controls)
        self.ao_channel.currentIndexChanged.connect(self.refresh_controls)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(50)
        self.refresh_controls()

    @staticmethod
    def new_path():
        folder = Path.home()/"Downloads"
        if not folder.is_dir(): folder = Path.home()
        return str(folder / ("myrio_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f") + ".csv"))

    def choose_output(self):
        path, _ = QFileDialog.getSaveFileName(self, "New recording", self.output.text(), "CSV (*.csv)")
        if path: self.output.setText(path)

    def set_capture_allowed(self, allowed):
        self.allowed = allowed
        self.refresh_controls()

    def refresh_controls(self, *_):
        hardware = self.source.currentIndex() in (1, 2)
        udp = self.source.currentIndex() == 2
        self.calibrate.setVisible(udp)
        self.calibrate.setEnabled(not self.active)
        self.record_button.setVisible(udp)
        if not self.active: self.record_button.setEnabled(False)
        self.icm_spi.setVisible(udp); self.icm_spi.setEnabled(not self.active)
        self.udp_port.setVisible(udp); self.udp_port.setEnabled(not self.active)
        self.udp_notice.setVisible(udp)
        self.retrieve.setVisible(udp); self.retrieve.setEnabled(not self.active)
        self.delete_remote.setVisible(udp)
        self.delete_remote.setEnabled(not self.active and self.retrieve.isChecked())
        self.gyro_plot.setVisible(udp); self.mag_plot.setVisible(udp)
        analog = any(box.isChecked() for box in self.ai_checks)
        for widget in (self.ai_label, self.ai_hz, *self.ai_checks): widget.setVisible(udp)
        for widget in (self.ai_hz, *self.ai_checks): widget.setEnabled(not self.active)
        self.ai_plot.setVisible(udp)
        self.analog_status.setVisible(udp)
        self.ao_status.setVisible(udp)
        self.analog_status.setText("Analog input (AI): selected MXP B channels are shown below." if analog else
            "Analog input (AI): select AI0-AI3 above before capture to record and display voltage. For an AO0 -> AI0 loopback (pin 2 to pin 3), select AI0.")
        ao_on = self.ao_enable.isChecked()
        play_on = self.play_enable.isChecked()
        for widget in (self.ao_enable, self.ao_channel, self.ao_hz, self.ao_low, self.ao_high,
                       self.play_enable, self.play_variable, self.play_vpu): widget.setVisible(udp)
        # Square wave and playback both drive the AO pin: only one at a time.
        self.ao_enable.setEnabled(not self.active and not play_on)
        self.play_enable.setEnabled(not self.active and not ao_on)
        for widget in (self.ao_hz, self.ao_low, self.ao_high): widget.setEnabled(not self.active and ao_on)
        self.ao_channel.setEnabled(not self.active and (ao_on or play_on))
        for widget in (self.play_variable, self.play_vpu): widget.setEnabled(not self.active and play_on)
        pin = 2 + 2 * self.ao_channel.currentIndex()
        if play_on:
            self.ao_status.setText(f"Analog output (AO): perturbation playback on AO{self.ao_channel.currentIndex()} (pin {pin}). "
                                   "The myRIO holds 2.5 V (= value 0) until a trial plays; Abort, a silent PC (2 s watchdog) or a lost "
                                   "link return it to 2.5 V and are logged. Arm trials in the Experiment tab (app started with --myrio). "
                                   "Needs icm20948_stream v8.")
        elif not ao_on:
            self.ao_status.setText("Analog output (AO): off. The myRIO holds MXP B AO at 0 V.")
        elif self.ao_hz.value() * 8 > self.ai_hz.value():
            self.ao_status.setText(f"Analog output (AO): {self.ao_hz.value():g} Hz is too fast for the {self.ai_hz.value()} Hz "
                                   "analog rate (needs rate >= 8 x frequency). Lower the frequency or raise the rate.")
        else:
            self.ao_status.setText(f"Analog output (AO): {self.ao_hz.value():g} Hz square wave {self.ao_low.value():.3f} / "
                                   f"{self.ao_high.value():.3f} V on AO{self.ao_channel.currentIndex()} (pin {pin}), generated by the myRIO "
                                   "on the analog sample clock and returned to 0 V at Stop. Each change is logged (AO_SET) and the "
                                   "set value is recorded as ao_V. Needs icm20948_stream v7.")
        self.start_button.setText("Start capture" if udp else "Capture")
        self.icm_executable.setVisible(udp); self.icm_executable.setEnabled(not self.active)
        self.plot.setLabel("bottom", "Device estimated time" if udp else "myRIO read start", units="s")
        self.start_button.setEnabled(not self.active and self.allowed and (not hardware or self.safe.isChecked()))
        self.stop_button.setEnabled(self.active)
        self.continuous.setEnabled(not self.active)
        self.duration.setEnabled(not self.active and not self.continuous.isChecked())
        for widget in (self.source, self.output, self.browse): widget.setEnabled(not self.active)
        self.host.setEnabled((hardware or udp) and not self.active)
        self.user.setEnabled(hardware and not self.active)
        self.auth.setEnabled(hardware and not self.active)
        self.password.setEnabled(hardware and not self.active and self.auth.currentIndex() == 0)
        self.auth.setVisible(hardware)
        self.password.setVisible(hardware and self.auth.currentIndex() == 0)
        self.safe.setEnabled(hardware and not self.active)
        self.notice.setVisible(hardware)
        self.safe.setVisible(hardware)

    def playback_mapping(self):
        """OutputMapping for perturbation playback, or None when playback is off."""
        if not self.play_enable.isChecked():
            return None
        text = self.play_vpu.text().strip()
        try:
            vpu = float(text) if text else None
        except ValueError:
            raise ValueError("V per unit must be a number (or blank to use the library limits)") from None
        return OutputMapping(variable=self.play_variable.text().strip() or None,
                             channel=self.ao_channel.currentIndex(), safe_v=2.5, volts_per_unit=vpu)

    def start_capture(self, source_override=None):
        if self.active or not self.allowed: return
        hardware = self.source.currentIndex() in (1, 2)
        if hardware and not self.safe.isChecked(): return
        try:
            destination = Path(self.output.text())
            if destination.exists(): raise ValueError("CSV already exists. Choose a new filename.")
            if not destination.parent.is_dir(): raise ValueError("Output folder does not exist")
            duration = None if self.continuous.isChecked() else self.duration.value()
            if self.source.currentIndex() == 2:
                device_log = None
                if self.retrieve.isChecked():
                    device_log = destination.with_name(destination.stem + "_device.bin")
                    for path in (device_log, device_log.with_suffix(".csv")):
                        if path.exists(): raise ValueError(f"{path.name} already exists. Choose a new filename.")
                source = source_override if source_override not in (None, False) else SshIcmSource(
                    self.host.text().strip(), self.user.text().strip(),
                    self.password.text() if self.auth.currentIndex() == 0 else None,
                    self.udp_port.value(), self.icm_executable.text().strip(), self.icm_spi.value(),
                    retrieve_to=device_log, delete_after_retrieve=self.delete_remote.isChecked(),
                    ai_channels=[c for c, box in enumerate(self.ai_checks) if box.isChecked()],
                    ai_hz=self.ai_hz.value(),
                    ao_channel=self.ao_channel.currentIndex() if self.ao_enable.isChecked() else None,
                    ao_hz=self.ao_hz.value(), ao_low_v=self.ao_low.value(), ao_high_v=self.ao_high.value(),
                    playback=self.playback_mapping())
            elif source_override not in (None, False):
                source = source_override
            elif hardware and self.auth.currentIndex() == 0:
                source = PasswordSshSource(self.host.text().strip(), self.user.text().strip(), self.password.text(), duration=duration)
            elif hardware:
                source = SshSource(self.host.text().strip(), self.user.text().strip(), duration=duration)
            else:
                source = SimulatedSource(count=None if duration is None else max(1, round(duration * 20)))
            self.password.clear()
            self.session = (IcmCaptureSession(source, destination, duration, calibrate=self.calibrate.isChecked())
                            if self.source.currentIndex() == 2 else CaptureSession(source, destination))
            self.imu_rows.clear(); self.mag_rows.clear(); self.ai_rows.clear()
            for curve in (*self.ai_curves, self.ao_curve): curve.setData([], [])
            for group in self.icm_curves:
                for curve in group: curve.setData([], [])
            self.rows.clear()
            for curve in self.curves: curve.setData([], [])
            self.last_received = time.monotonic()
            self.stopping = False
            self.status.setText("Connecting to myRIO over SSH..." if self.source.currentIndex() == 2 else "Connecting?" if hardware else "Receiving simulated data?")
            self.active = True
            self.refresh_controls()
            self.capture_changed.emit(True)
            self.session.start()
        except Exception as exc:
            self.active = False
            self.refresh_controls()
            self.status.setText("Error: " + str(exc))

    def begin_recording(self):
        if self.session and self.active and not self.stopping:
            self.session.begin_recording()
            self.record_button.setEnabled(False)

    def stop_capture(self):
        if self.session and self.active:
            self.record_button.setEnabled(False)
            self.stopping = True
            self.session.stop()
            self.status.setText("Stopping myRIO capture over SSH; waiting for confirmation." if self.source.currentIndex() == 2 else "Stopping capture and saving CSV; waiting for device confirmation.")

    def poll(self):
        if not self.session or not self.active: return
        changed = False
        for _ in range(1000):
            try: kind, data = self.session.events.get_nowait()
            except queue.Empty: break
            if kind == "icm_batch":
                for sensor, row in data:
                    (self.imu_rows if sensor == "imu" else self.ai_rows if sensor == "ai" else self.mag_rows).append(row)
                changed = True; self.last_received = time.monotonic()
                self.status.setText(f"Receiving ICM: {len(self.imu_rows)} IMU rows, {len(self.mag_rows)} magnetometer rows | "
                                    f"UDP packet gaps {self.session.packet_loss}; sender drops {self.session.sender_drops}")
            elif kind in ("calibration", "ready", "recording"):
                self.status.setText(data)
                self.last_received = time.monotonic()
                self.record_button.setEnabled(kind == "ready" and not self.stopping)
            elif kind == "status":
                self.status.setText(data); self.last_received = time.monotonic()
            elif kind == "sample":
                self.rows.append(data); changed = True
                self.last_received = time.monotonic()
                self.status.setText(f"Receiving: {data[0]+1} samples | X {data[3]:.3f}, Y {data[4]:.3f}, Z {data[5]:.3f} g")
            else:
                self.active = False
                self.status.setText(kind.capitalize() + ": " + data + " | " + self.output.text())
                self.refresh_controls()
                self.capture_changed.emit(False)
        if changed and self.source.currentIndex() == 2:
            # Reduce each axis independently: a short spike on any axis must survive.
            # Preserve chronological extrema and the latest point, with full history visible.
            for rows, groups in ((self.imu_rows, ((self.curves, 2), (self.icm_curves[0], 5))),
                                 (self.mag_rows, ((self.icm_curves[1], 2),))):
                if not rows:
                    continue
                data = np.asarray(rows)
                for curves, offset in groups:
                    for axis, curve in enumerate(curves):
                        x, y = peak_envelope(data[:, 1], data[:, offset + axis])
                        curve.setData(x, y)
            if self.ai_rows:
                # Last 5 s at full resolution: square-wave edges must not be decimated away.
                newest = self.ai_rows[-1][1]
                window = [r for r in self.ai_rows if r[1] >= newest - 5]
                for c, curve in enumerate(self.ai_curves):
                    pts = [(r[1], r[2 + c]) for r in window if r[2 + c] is not None]
                    curve.setData([p[0] for p in pts], [p[1] for p in pts])
                ao = [(r[1], r[6]) for r in window if len(r) > 6 and r[6] is not None]
                self.ao_curve.setData([p[0] for p in ao], [p[1] for p in ao])
        elif changed:
            for axis, curve in enumerate(self.curves):
                curve.setData([r[1] for r in self.rows], [r[axis+3] for r in self.rows])
        if self.active and not self.stopping and not (getattr(self.session, "calibration", None) and not self.session.recording) and time.monotonic()-self.last_received > 2:
            self.status.setText("Waiting for ICM data: check SSH connection and UDP firewall." if self.source.currentIndex() == 2 else "Waiting for data: check myRIO connection, power and SSH authentication.")

    def shutdown(self):
        self.password.clear()
        if self.session:
            self.session.stop()
            if self.session.thread: self.session.thread.join(timeout=8)
