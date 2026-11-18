"""Live sensor diagnostics; acquisition and recording run outside the GUI thread."""
from collections import deque
from datetime import datetime
from pathlib import Path
import queue
import time

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QComboBox, QLineEdit, QPushButton, QFileDialog, QCheckBox, QDoubleSpinBox, QSpinBox)
import pyqtgraph as pg
from perturbation_ui.backend.telemetry import CHANNELS, CaptureSession, SimulatedSource, SshSource, PasswordSshSource

from perturbation_ui.backend.icm_stream import IcmCaptureSession

from perturbation_ui.backend.icm_ssh import SshIcmSource

class LiveMonitorTab(QWidget):
    capture_changed = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.session = None
        self.active = False
        self.stopping = False  # Stop pressed: download/convert may run without data events
        self.allowed = True
        self.imu_rows = []
        self.mag_rows = []
        self.rows = deque()  # Retain the entire current capture for plotting.
        self.last_received = time.monotonic()
        layout = QVBoxLayout(self)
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
        self.icm_executable = QLineEdit("/home/admin/icm20948_stream_v5")
        self.icm_executable.setPlaceholderText("Device executable path")
        layout.addWidget(self.icm_executable)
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
        self.source.currentIndexChanged.connect(self.refresh_controls)
        self.safe.toggled.connect(self.refresh_controls)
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
        self.icm_spi.setVisible(udp); self.icm_spi.setEnabled(not self.active)
        self.udp_port.setVisible(udp); self.udp_port.setEnabled(not self.active)
        self.udp_notice.setVisible(udp)
        self.retrieve.setVisible(udp); self.retrieve.setEnabled(not self.active)
        self.delete_remote.setVisible(udp)
        self.delete_remote.setEnabled(not self.active and self.retrieve.isChecked())
        self.gyro_plot.setVisible(udp); self.mag_plot.setVisible(udp)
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
                    retrieve_to=device_log, delete_after_retrieve=self.delete_remote.isChecked())
            elif source_override not in (None, False):
                source = source_override
            elif hardware and self.auth.currentIndex() == 0:
                source = PasswordSshSource(self.host.text().strip(), self.user.text().strip(), self.password.text(), duration=duration)
            elif hardware:
                source = SshSource(self.host.text().strip(), self.user.text().strip(), duration=duration)
            else:
                source = SimulatedSource(count=None if duration is None else max(1, round(duration * 20)))
            self.password.clear()
            self.session = (IcmCaptureSession(source, destination, duration)
                            if self.source.currentIndex() == 2 else CaptureSession(source, destination))
            self.imu_rows.clear(); self.mag_rows.clear()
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

    def stop_capture(self):
        if self.session and self.active:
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
                    (self.imu_rows if sensor == "imu" else self.mag_rows).append(row)
                changed = True; self.last_received = time.monotonic()
                self.status.setText(f"Receiving ICM: {len(self.imu_rows)} IMU rows, {len(self.mag_rows)} magnetometer rows | "
                                    f"UDP packet gaps {self.session.packet_loss}; sender drops {self.session.sender_drops}")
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
            # Keep all received display history; cap rendered vertices per plot.
            imu = self.imu_rows[::max(1, (len(self.imu_rows) + 4999)//5000)]
            mag = self.mag_rows[::max(1, (len(self.mag_rows) + 4999)//5000)]
            for axis, curve in enumerate(self.curves):
                curve.setData([r[1] for r in imu], [r[axis+2] for r in imu])
            for axis, curve in enumerate(self.icm_curves[0]):
                curve.setData([r[1] for r in imu], [r[axis+5] for r in imu])
            for axis, curve in enumerate(self.icm_curves[1]):
                curve.setData([r[1] for r in mag], [r[axis+2] for r in mag])
        elif changed:
            for axis, curve in enumerate(self.curves):
                curve.setData([r[1] for r in self.rows], [r[axis+3] for r in self.rows])
        if self.active and not self.stopping and time.monotonic()-self.last_received > 2:
            self.status.setText("Waiting for ICM data: check SSH connection and UDP firewall." if self.source.currentIndex() == 2 else "Waiting for data: check myRIO connection, power and SSH authentication.")

    def shutdown(self):
        self.password.clear()
        if self.session:
            self.session.stop()
            if self.session.thread: self.session.thread.join(timeout=8)
