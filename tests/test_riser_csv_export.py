"""RISER AP-torque CSV export: strict, never-repairing (RISER-07, RISER-13)."""
from __future__ import annotations

import numpy as np
import pytest

from perturbation_ui.backend.compiler import TrialPlan
from perturbation_ui.backend.library.models import LibraryMetadata, VariableInfo
from perturbation_ui.backend.riser.csv_export import (ApTorqueMapping, CsvExport, CsvExportError,
                                                      channel_roles, export_ap_torque_csv,
                                                      normalize_unit, write_csv_atomic)
from perturbation_ui.backend.robot_session import ROLE_AP_TORQUE, ROLE_PREVIEW_ONLY


def make(values, unit="N·m", rate=1000.0, name="ap_torque"):
    arr = np.asarray(values, dtype=float)
    plan = TrialPlan(index=0, sample_rate_hz=rate, rest_s=0.0, sample_count=len(arr),
                     time_s=np.arange(len(arr)) / rate if rate else np.zeros(len(arr)),
                     samples={name: arr, "force_x": np.zeros(len(arr))}, steps=())
    variables = (VariableInfo(name, unit, "a.csv", ("A",), len(arr)),
                 VariableInfo("force_x", "N", "b.csv", ("A",), len(arr)))
    meta = LibraryMetadata("lib", "1", rate, len(arr) / rate if rate else 0.0, len(arr),
                           ("A",), variables)
    return plan, meta


def issues_of(plan, meta, mapping=None):
    with pytest.raises(CsvExportError) as e:
        export_ap_torque_csv(plan, meta, mapping or ApTorqueMapping("ap_torque"))
    return e.value.issues


def test_export_text_and_timing():
    plan, meta = make([0, 1.5, -2.25, 0])
    ex = export_ap_torque_csv(plan, meta, ApTorqueMapping("ap_torque"))
    assert isinstance(ex, CsvExport)
    assert ex.text == "0\n1.5\n-2.25\n0\n"
    assert ex.sample_period_s == pytest.approx(0.001) and ex.sample_count == 4
    assert ex.duration_s == pytest.approx(0.003) and ex.variable == "ap_torque"


@pytest.mark.parametrize("unit", ["N·m", "N m", "Nm", "N*m", "N.m", "n·m"])
def test_unit_variants_accepted(unit):
    assert normalize_unit(unit) == "N·m"
    plan, meta = make([0, 1, 0], unit=unit)
    export_ap_torque_csv(plan, meta, ApTorqueMapping("ap_torque"))


def test_wrong_unit_refused():
    plan, meta = make([0, 1, 0], unit="N")
    msg = " ".join(issues_of(plan, meta))
    assert "ap_torque" in msg and "N" in msg and "unit" in msg


def test_no_mapping():
    plan, meta = make([0, 1, 0])
    assert "no AP-torque variable is mapped; choose one in the RISER tab" in issues_of(
        plan, meta, ApTorqueMapping(None))


def test_unknown_variable():
    plan, meta = make([0, 1, 0])
    assert any("nope" in i for i in issues_of(plan, meta, ApTorqueMapping("nope")))


def test_first_and_last_must_be_zero():
    plan, meta = make([0.001, 1, 0])
    assert "first sample must be exactly 0 (found 0.001)" in issues_of(plan, meta)
    plan, meta = make([0, 1, 0.5])
    assert any(i.startswith("last sample must be exactly 0") for i in issues_of(plan, meta))


@pytest.mark.parametrize("bad", [np.nan, np.inf])
def test_non_finite(bad):
    plan, meta = make([0, bad, 1, 0])
    assert any("index 1" in i for i in issues_of(plan, meta))


def test_single_sample():
    plan, meta = make([0])
    assert any("needs at least 2 samples" in i for i in issues_of(plan, meta))


def test_cap_refused_not_clipped():
    plan, meta = make([0, 60, 0])
    issues = issues_of(plan, meta, ApTorqueMapping("ap_torque", cap_nm=50.0))
    assert any("60" in i and "50" in i for i in issues)
    ok, _ = make([0, 50, 0])
    export_ap_torque_csv(ok, meta, ApTorqueMapping("ap_torque", cap_nm=50.0))


def test_multiple_issues_listed():
    plan, meta = make([0.5, 60, 0.5], unit="N")
    assert len(issues_of(plan, meta)) >= 4


@pytest.mark.parametrize("rate", [0.0, float("nan")])
def test_bad_sample_rate(rate):
    plan, meta = make([0, 1, 0], rate=1000.0)
    object.__setattr__(plan, "sample_rate_hz", rate)
    assert any("sample rate" in i for i in issues_of(plan, meta))


def test_bad_cap():
    plan, meta = make([0, 1, 0])
    assert issues_of(plan, meta, ApTorqueMapping("ap_torque", cap_nm=0.0))


def test_write_atomic(tmp_path):
    plan, meta = make([0, 1, 0])
    ex = export_ap_torque_csv(plan, meta, ApTorqueMapping("ap_torque"))
    path = write_csv_atomic(tmp_path / "out", 3, ex)
    assert path.endswith("trial03_ap_torque.csv") and "\\" not in path
    assert (tmp_path / "out" / "trial03_ap_torque.csv").read_text() == "0\n1\n0\n"
    with pytest.raises(CsvExportError):
        write_csv_atomic("relative/dir", 3, ex)


def test_channel_roles():
    _, meta = make([0, 1, 0])
    assert channel_roles(meta, "ap_torque") == (("ap_torque", ROLE_AP_TORQUE),
                                                ("force_x", ROLE_PREVIEW_ONLY))
    assert channel_roles(meta, None) == (("ap_torque", ROLE_PREVIEW_ONLY),
                                         ("force_x", ROLE_PREVIEW_ONLY))
    assert channel_roles(None, "x") == ()
