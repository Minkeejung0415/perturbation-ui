"""Interactive preview of a linearized pendulum and motor selection."""
import numpy as np
import pyqtgraph as pg
from PySide6.QtWidgets import (
    QCheckBox, QDoubleSpinBox, QFormLayout, QGroupBox, QHBoxLayout,
    QLabel, QVBoxLayout, QWidget,
)


class ModelsTab(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        note = QLabel("Preview the pendulum response and select motors for your model. These controls do not command actuators.")
        note.setWordWrap(True)
        layout.addWidget(note)
        controls = QHBoxLayout()
        layout.addLayout(controls)
        dynamics = QGroupBox("Pendulum dynamics")
        form = QFormLayout(dynamics)
        self._length = self._number(form, "Effective length (m)", 0.25, 3.0, 0.9)
        self._damping = self._number(form, "Damping (1/s)", 0.0, 10.0, 2.0)
        self._lean = self._number(form, "Initial lean (°)", -15.0, 15.0, 2.0)
        self._fall = QCheckBox("Fake fall (initial angular velocity)")
        form.addRow(self._fall)
        controls.addWidget(dynamics)

        motors = QGroupBox("Motor selection")
        motor_layout = QVBoxLayout(motors)
        self._motors = {}
        for name in ("Top", "Torso", "Hip", "Bottom"):
            checkbox = QCheckBox(f"{name} motor")
            checkbox.setChecked(True)
            motor_layout.addWidget(checkbox)
            self._motors[name] = checkbox
        controls.addWidget(motors)

        self._plot = pg.PlotWidget()
        self._plot.setLabel("bottom", "Time", units="s")
        self._plot.setLabel("left", "Lean", units="°")
        self._plot.showGrid(x=True, y=True, alpha=0.2)
        self._curve = self._plot.plot(pen=pg.mkPen("#50b7e8", width=2))
        layout.addWidget(self._plot, 1)
        for field in (self._length, self._damping, self._lean):
            field.valueChanged.connect(self._preview)
        self._fall.toggled.connect(self._preview)
        self._preview()

    @staticmethod
    def _number(form, label, minimum, maximum, initial):
        field = QDoubleSpinBox()
        field.setRange(minimum, maximum)
        field.setValue(initial)
        field.setSingleStep(0.1)
        form.addRow(label, field)
        return field

    def _preview(self):
        time = np.linspace(0.0, 3.0, 301)
        angle = self._lean.value()
        speed = 15.0 if self._fall.isChecked() else 0.0
        gravity_gain = 9.81 / self._length.value()
        damping = self._damping.value()
        angles = [angle]
        for _ in time[1:]:
            # The upright linear approximation ends at 20 degrees.
            acceleration = gravity_gain * angle - damping * speed
            speed += acceleration * 0.01
            angle += speed * 0.01
            angles.append(angle)
            if abs(angle) >= 20.0:
                break
        self._curve.setData(time[:len(angles)], angles)
