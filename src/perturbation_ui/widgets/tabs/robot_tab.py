"""Injected robot monitor; no ROS imports or command execution in the GUI."""
import math
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget
from perturbation_ui.backend.robot_interface import RobotMonitor


class RobotTab(QWidget):
    def __init__(self, monitor: RobotMonitor):
        super().__init__()
        self.monitor = monitor
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("RISER robot — live ROS telemetry"))
        note = QLabel("Read-only connection. Experiment Arm/Start/Abort elsewhere in this UI do not control RISER. "
                      "Robot motion, homing and perturbation execution are not connected yet.")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.connect_button = QPushButton("Connect to ROS 2")
        self.disconnect_button = QPushButton("Disconnect monitor")
        self.connect_button.clicked.connect(monitor.start)
        self.disconnect_button.clicked.connect(monitor.stop)
        layout.addWidget(self.connect_button)
        layout.addWidget(self.disconnect_button)
        self.status = QLabel("Disconnected")
        self.status.setWordWrap(True)
        self.controllers = QLabel()
        self.positions = QLabel()
        self.wrench = QLabel()
        for label in (self.status, self.controllers, self.positions, self.wrench):
            label.setWordWrap(True)
            layout.addWidget(label)
        layout.addStretch()
        self.timer = QTimer(self)
        self.timer.setInterval(200)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.refresh()

    def refresh(self):
        state = self.monitor.snapshot()
        self.status.setText(state.status)
        self.controllers.setText("Controllers:\n" + ("\n".join(f"{n}: {s}" for n, s in state.controllers) or "Unavailable"))
        self.positions.setText("Joint positions:\n" + ("\n".join(
            f"{n}: {math.degrees(v):.3f}° ({v:.5f} rad)" for n, v in state.positions) or "Unavailable"))
        self.wrench.setText("Ankle wrench:\n" + ("\n".join(
            f"{name}: {value:.3f} {unit}" for name, unit, value in zip(
                ("Fx", "Fy", "Fz", "Tx", "Ty", "Tz"), ("N", "N", "N", "Nm", "Nm", "Nm"), state.wrench)) or "Unavailable"))

    def shutdown(self):
        self.timer.stop()
        self.monitor.stop()
