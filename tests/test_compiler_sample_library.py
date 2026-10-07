"""End-to-end compile over the shipped sample library (PERT-06). Qt-free."""

from __future__ import annotations

import zipfile
from pathlib import Path

import numpy as np

from perturbation_ui.backend.compiler import compile_schedule
from perturbation_ui.backend.library.loader import load_library_zip
from perturbation_ui.backend.schedule import ExperimentSchedule, ScheduleStep, Trial

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "examples" / "sample_library"


def _zip_dir(source: Path, dest: Path) -> Path:
    files = sorted(p for p in source.iterdir() if p.is_file())
    assert files, f"no library files found in {source}"
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in files:
            zf.write(path, arcname=path.name)
    return dest


def test_sample_library_end_to_end(tmp_path):
    archive = _zip_dir(SAMPLE_DIR, tmp_path / "sample_library.zip")
    result, library = load_library_zip(archive)
    assert result.ok
    assert library is not None

    names = [v.name for v in library.metadata.variables]
    assert names[0] == "force_x"

    def step(duration: float) -> ScheduleStep:
        perturbations = {n: None for n in names}
        perturbations["force_x"] = "C"
        return ScheduleStep(duration, perturbations)

    schedule = ExperimentSchedule((Trial((step(5.0), step(1.0)), 0.0),))
    compiled = compile_schedule(schedule, library)
    assert compiled.ok
    assert compiled.issues == ()
    plan = compiled.plan
    assert plan.variables == tuple(names)

    trial = plan.trials[0]
    c = library.waveforms[("force_x", "C")]
    fx = trial.samples["force_x"]
    assert trial.sample_count == 600
    assert len(fx) == 600
    np.testing.assert_array_equal(fx[0:200], c)
    np.testing.assert_array_equal(fx[200:500], np.zeros(300))
    np.testing.assert_array_equal(fx[500:600], c[:100])
    assert [(s.start, s.end) for s in trial.steps] == [(0, 500), (500, 600)]
    for other in names[1:]:
        np.testing.assert_array_equal(trial.samples[other], np.zeros(600))
    assert trial.time_s[-1] == 599 / 100
