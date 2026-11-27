"""AP-torque CSV export for RISER's ``ankle_wrench`` torque perturbation.

This runs BEFORE the real-time boundary: it turns one prepared ``TrialPlan``
buffer into a plain text file (one N·m value per line, no header). RISER then
computes torque.x = tared measurement + multisine + csv; positive torque.x
drives positive backboard pitch (perturbation-tutorial.md). Validation is
strict and never repairs: invalid trials are refused with every reason.
Qt-free and ROS-free.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from perturbation_ui.backend.parameters import write_atomic
from perturbation_ui.backend.robot_session import ROLE_AP_TORQUE, ROLE_PREVIEW_ONLY

_NM = "N·m"
_NM_VARIANTS = {"n·m", "n m", "nm", "n*m", "n.m", "n-m"}


@dataclass(frozen=True)
class ApTorqueMapping:
    variable: str | None
    cap_nm: float = 50.0


@dataclass(frozen=True)
class CsvExport:
    text: str
    variable: str
    sample_count: int
    sample_rate_hz: float
    sample_period_s: float
    duration_s: float


class CsvExportError(ValueError):
    def __init__(self, issues) -> None:
        self.issues = tuple(issues)
        super().__init__("; ".join(self.issues))


def normalize_unit(unit: str) -> str:
    stripped = unit.strip()
    return _NM if stripped.casefold() in _NM_VARIANTS else stripped


def export_ap_torque_csv(plan, metadata, mapping: ApTorqueMapping) -> CsvExport:
    issues: list[str] = []
    name = mapping.variable
    if not (math.isfinite(mapping.cap_nm) and mapping.cap_nm > 0):
        issues.append(f"torque cap must be finite and > 0 (found {mapping.cap_nm})")
    rate = float(plan.sample_rate_hz)
    if not (math.isfinite(rate) and rate > 0):
        issues.append(f"library sample rate must be finite and > 0 (found {rate})")
    if not name:
        issues.append("no AP-torque variable is mapped; choose one in the RISER tab")
        raise CsvExportError(issues)
    info = next((v for v in metadata.variables if v.name == name), None)
    if info is None or name not in plan.samples:
        issues.append(f"variable '{name}' is not in this trial/library")
        raise CsvExportError(issues)
    if normalize_unit(info.unit) != _NM:
        issues.append(f"variable '{name}' has unit '{info.unit}', expected N·m")
    values = np.asarray(plan.samples[name], dtype=float)
    if values.size < 2:
        issues.append(f"'{name}' needs at least 2 samples (found {values.size})")
    if values.size:
        bad = np.flatnonzero(~np.isfinite(values))
        if bad.size:
            issues.append(f"'{name}' has a non-finite value at sample index {int(bad[0])}")
        else:
            if values[0] != 0.0:
                issues.append(f"first sample must be exactly 0 (found {format(float(values[0]), '.9g')})")
            if values[-1] != 0.0:
                issues.append(f"last sample must be exactly 0 (found {format(float(values[-1]), '.9g')})")
            peak = float(np.max(np.abs(values)))
            if math.isfinite(mapping.cap_nm) and peak > mapping.cap_nm:
                issues.append(f"max |value| {format(peak, '.9g')} N·m exceeds cap "
                              f"{format(mapping.cap_nm, '.9g')} N·m (refused, never clipped)")
    if issues:
        raise CsvExportError(issues)
    period = 1.0 / rate
    text = "".join(format(float(v), ".9g") + "\n" for v in values)
    return CsvExport(text, name, int(values.size), rate, period, (values.size - 1) * period)


def write_csv_atomic(directory, trial_index: int, export: CsvExport) -> str:
    d = Path(directory)
    if not d.is_absolute():
        raise CsvExportError([f"CSV output directory must be absolute (found '{directory}')"])
    path = d / f"trial{trial_index:02d}_ap_torque.csv"
    write_atomic(path, export.text)
    return path.resolve().as_posix()


def channel_roles(metadata, ap_variable):
    if metadata is None:
        return ()
    return tuple((v.name, ROLE_AP_TORQUE if v.name == ap_variable else ROLE_PREVIEW_ONLY)
                 for v in metadata.variables)
