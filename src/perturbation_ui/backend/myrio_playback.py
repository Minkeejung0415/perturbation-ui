"""Export one compiled trial as a myRIO playback file (device/myrio/.../playback.h).

Qt-free and I/O-free: bytes in memory only. The file is the prepared buffer the
myRIO plays on MXP B analog output, on its own clock, after the PC sends ARM.

Scaling is explicit and never inferred from the waveform data, so the same value
always gives the same voltage across trials:
    volts = safe_v + value * volts_per_unit
volts_per_unit defaults to (headroom around safe_v) / max(|min_value|, |max_value|)
from the variable's declared library limits, i.e. the declared range fills the
output range symmetrically around the safe voltage. Without declared limits it
must be given explicitly. Any sample outside [min_v, max_v] is refused, never clipped.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import struct
import zlib

import numpy as np

from perturbation_ui.backend.compiler import TrialPlan
from perturbation_ui.backend.library.models import LibraryMetadata

AO_VOLTS_PER_COUNT = 0.001220703   # MXP A/B analog output, 12-bit 0-5 V
MAGIC = b"ICMPLAY1"
HEADER = struct.Struct("<8sIIIdII")  # magic, version, channel, samples, rate, steps, crc32


@dataclass(frozen=True)
class OutputMapping:
    """Which variable drives which MXP B AO channel, and how values become volts."""

    variable: str | None = None          # None: the first variable in library order
    channel: int = 0                     # 0 = AO0 (pin 2), 1 = AO1 (pin 4)
    safe_v: float = 2.5                  # idle / abort / link-loss level = value 0
    min_v: float = 0.0
    max_v: float = 5.0
    volts_per_unit: float | None = None  # None: from the declared library limits


@dataclass(frozen=True)
class PlaybackFile:
    data: bytes
    crc: int
    variable: str
    channel: int
    sample_count: int
    sample_rate_hz: float
    volts_per_unit: float
    unit: str


class PlaybackExportError(ValueError):
    """The trial cannot be played safely with this mapping; the message says why."""


def resolve_scale(metadata: LibraryMetadata, mapping: OutputMapping, variable: str) -> tuple[float, str]:
    info = next((v for v in metadata.variables if v.name == variable), None)
    if info is None:
        raise PlaybackExportError(f"output variable {variable!r} is not in the loaded library")
    if mapping.volts_per_unit is not None:
        if not (math.isfinite(mapping.volts_per_unit) and mapping.volts_per_unit != 0):
            raise PlaybackExportError("volts per unit must be a non-zero number")
        return mapping.volts_per_unit, info.unit
    bounds = [abs(b) for b in (info.min_value, info.max_value) if b is not None]
    if not bounds or max(bounds) == 0:
        raise PlaybackExportError(
            f"{variable} has no declared min_value/max_value in the library, so its voltage scale "
            f"cannot be derived; enter volts per {info.unit or 'unit'} explicitly")
    headroom = min(mapping.safe_v - mapping.min_v, mapping.max_v - mapping.safe_v)
    if headroom <= 0:
        raise PlaybackExportError("the safe voltage must lie strictly inside the output range")
    return headroom / max(bounds), info.unit


def export_trial(trial: TrialPlan, metadata: LibraryMetadata, mapping: OutputMapping) -> PlaybackFile:
    if mapping.channel not in (0, 1):
        raise PlaybackExportError("MXP B analog output channel must be 0 (pin 2) or 1 (pin 4)")
    if not (0 <= mapping.min_v <= mapping.safe_v <= mapping.max_v <= 5):
        raise PlaybackExportError("need 0 <= min_v <= safe_v <= max_v <= 5 V")
    names = tuple(trial.samples)
    variable = mapping.variable or (names[0] if names else None)
    if variable is None or variable not in trial.samples:
        raise PlaybackExportError(f"output variable {variable!r} is not in this trial")
    vpu, unit = resolve_scale(metadata, mapping, variable)
    values = np.asarray(trial.samples[variable], dtype=np.float64)
    if values.size == 0:
        raise PlaybackExportError(f"trial {trial.index} has no samples")
    volts = mapping.safe_v + values * vpu
    bad = np.flatnonzero(~np.isfinite(volts) | (volts < mapping.min_v - 1e-9) | (volts > mapping.max_v + 1e-9))
    if bad.size:
        i = int(bad[0])
        raise PlaybackExportError(
            f"trial {trial.index}: {variable} sample {i} = {values[i]:g} {unit} -> {volts[i]:.3f} V is outside "
            f"{mapping.min_v:g}..{mapping.max_v:g} V ({bad.size} sample(s)); refused, never clipped")
    counts = np.clip(np.rint(volts / AO_VOLTS_PER_COUNT), 0, 4095).astype("<u2")
    steps = np.array([s.start for s in trial.steps if s.start < values.size], dtype="<u4")
    if steps.size and (steps[0] != 0 or np.any(np.diff(steps.astype(np.int64)) <= 0)):
        # zero-length steps share a start; keep the first occurrence of each start
        steps = np.unique(steps).astype("<u4")
    body = steps.tobytes() + counts.tobytes()
    crc = zlib.crc32(body) & 0xFFFFFFFF
    header = HEADER.pack(MAGIC, 1, mapping.channel, int(values.size), float(trial.sample_rate_hz), int(steps.size), crc)
    return PlaybackFile(header + body, crc, variable, mapping.channel, int(values.size),
                        float(trial.sample_rate_hz), vpu, unit)
