"""RISER config export: merged launch config, per-trial changes, mass rule, stock restore."""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from perturbation_ui.backend.riser.config_export import (ConfigExportError, dump_merged_yaml,
                                                         merge_controller_config,
                                                         pendulum_mass_for_trial,
                                                         stock_restore_values,
                                                         trial_parameter_changes,
                                                         write_merged_config)

FIX = Path(__file__).parent / "fixtures" / "riser"
CONTROLLERS = (FIX / "controllers.yaml").read_text(encoding="utf-8")
PENDULUM = (FIX / "pendulum.yaml").read_text(encoding="utf-8")
P = "ros__parameters"


def doc(**nodes):
    return {n: {P: body} for n, body in nodes.items()}


def merged(parameters_doc):
    return merge_controller_config(CONTROLLERS, PENDULUM, parameters_doc)


def test_controller_manager_preserved():
    m = merged(doc(ankle_wrench={"scaling": True}))
    cm = m["controller_manager"][P]
    assert cm["inverted_pendulum"]["type"] == "riser_inverted_pendulum/InvertedPendulumController"
    assert cm["update_rate"] == 1000


def test_ankle_override_keeps_arrays():
    m = merged(doc(ankle_wrench={"perturbation": {"multisine_peak_nm": 3.0}}))
    aw = m["ankle_wrench"][P]
    assert aw["perturbation"]["multisine_peak_nm"] == 3.0
    assert aw["perturbation"]["multisine_low_hz"] == 0.2
    assert aw["ankle_to_left_plate_origin"] == [0.127, 0.1016, 0.08509]


def test_pendulum_override_and_default():
    m = merged(doc(inverted_pendulum={"height": 1.78, "viscosity": 300.0}))
    ip = m["inverted_pendulum"][P]
    assert ip["height"] == 1.78 and ip["viscosity"] == 300.0
    m2 = merged(doc(ankle_wrench={"scaling": True}))
    assert m2["inverted_pendulum"][P]["height"] == 1.7
    assert m2["inverted_pendulum"][P]["viscosity"] == 250.0
    assert merged(None)["inverted_pendulum"][P]["height"] == 1.7


def test_ui_node_dropped():
    m = merged(doc(expmaster_ui={"foo": 1.0}, ankle_wrench={"scaling": True}))
    assert "expmaster_ui" not in m


def test_unknown_node_rejected():
    with pytest.raises(ConfigExportError, match="calibration_controller"):
        merged(doc(calibration_controller={"speeds": 1.0}))


def test_list_from_parameters_rejected():
    with pytest.raises(ConfigExportError):
        merged(doc(ankle_wrench={"ankle_to_left_plate_origin": [1.0, 2.0, 3.0]}))


def test_missing_controller_manager():
    with pytest.raises(ConfigExportError, match="stock controllers.yaml has no controller_manager"):
        merge_controller_config("foo:\n  bar: 1\n", PENDULUM, None)


def test_dump_roundtrip():
    m = merged(doc(ankle_wrench={"perturbation": {"multisine_peak_nm": 3.0}}))
    text = dump_merged_yaml(m)
    assert yaml.load(text, Loader=yaml.SafeLoader) == m


def test_write_merged_config(tmp_path):
    m = merged(None)
    out = write_merged_config(tmp_path, m)
    assert out.endswith("controllers.merged.yaml")
    assert yaml.load(Path(out).read_text(encoding="utf-8"), Loader=yaml.SafeLoader) == m
    with pytest.raises(ConfigExportError):
        write_merged_config(Path("rel"), m)


def test_mass_rule():
    assert pendulum_mass_for_trial(0.0, 71.3) == (71.3, "carried")
    assert pendulum_mass_for_trial(80.0, 71.3) == (80.0, "override")
    for carried in (None, 0.0, -1.0, float("nan"), float("inf")):
        with pytest.raises(ConfigExportError, match="subject mass unknown"):
            pendulum_mass_for_trial(0.0, carried)


def changes(parameters_doc=None, **kw):
    args = dict(csv_path="/home/u/.cache/x/trial01_ap_torque.csv", sample_period_s=0.001,
                pendulum_mass=71.3)
    args.update(kw)
    return trial_parameter_changes(parameters_doc, **args)


PD = doc(ankle_wrench={"perturbation": {"multisine_peak_nm": 3, "csv_sample_period_s": 0.5},
                       "scaling": True, "ankle_to_left_plate_origin": [1.0, 2.0, 3.0]},
         inverted_pendulum={"height": 1.78, "viscosity": 250, "max_backboard_rate_rad_s": 0.0,
                            "is_male": False, "mass": 99.0},
         expmaster_ui={"x": 1.0})


def test_trial_changes_typed():
    c = changes(PD)
    aw, ip = c["ankle_wrench"], c["inverted_pendulum"]
    assert aw["perturbation.csv_path"] == "/home/u/.cache/x/trial01_ap_torque.csv"
    assert aw["perturbation.csv_sample_period_s"] == 0.001  # library wins
    assert aw["perturbation.multisine_peak_nm"] == 3.0
    assert isinstance(aw["perturbation.multisine_peak_nm"], float)
    assert aw["scaling"] is True
    assert "ankle_to_left_plate_origin" not in aw
    assert ip["mass"] == 71.3
    assert ip["viscosity"] == 250.0 and isinstance(ip["viscosity"], float)
    assert ip["is_male"] is False
    assert "expmaster_ui" not in c


def test_trial_changes_without_doc():
    c = changes(None)
    assert c["inverted_pendulum"] == {"mass": 71.3}
    assert set(c["ankle_wrench"]) == {"perturbation.csv_path", "perturbation.csv_sample_period_s"}


@pytest.mark.parametrize("path", ["relative.csv", "/a/b\nc.csv", "/a/\x00b.csv", ""])
def test_bad_csv_path(path):
    with pytest.raises(ConfigExportError):
        changes(PD, csv_path=path)


@pytest.mark.parametrize("period", [0.0, -0.001, float("nan"), float("inf")])
def test_bad_period(period):
    with pytest.raises(ConfigExportError):
        changes(PD, sample_period_s=period)


def test_stock_restore_values():
    keys = {"ankle_wrench": ["perturbation.multisine_peak_nm", "perturbation.csv_path",
                             "perturbation.csv_sample_period_s"],
            "inverted_pendulum": ["height", "viscosity", "mass", "is_male",
                                  "max_backboard_rate_rad_s"]}
    values, unrestorable = stock_restore_values(CONTROLLERS, PENDULUM, keys)
    aw, ip = values["ankle_wrench"], values["inverted_pendulum"]
    assert aw["perturbation.multisine_peak_nm"] == 0.0
    assert aw["perturbation.csv_path"] == ""
    assert aw["perturbation.csv_sample_period_s"] == 0.001
    assert ip["height"] == 1.7 and ip["viscosity"] == 250.0
    assert ip["mass"] == 0.0 and ip["is_male"] is True
    assert ip["max_backboard_rate_rad_s"] == 0.0
    assert unrestorable == ()


def test_restore_always_includes_safety_keys_and_unrestorable():
    values, unrestorable = stock_restore_values(CONTROLLERS, PENDULUM,
                                                {"ankle_wrench": ["no_such_key"]})
    assert values["ankle_wrench"]["perturbation.multisine_peak_nm"] == 0.0
    assert values["ankle_wrench"]["perturbation.csv_path"] == ""
    assert values["inverted_pendulum"]["mass"] == 0.0
    assert unrestorable == ("ankle_wrench.no_such_key",)

def test_dev_configuration():
    from pathlib import Path
    from perturbation_ui.backend.riser import config_export as ce

    fixture = Path(__file__).parent / "fixtures" / "riser_dev"
    doc = {"inverted_pendulum": {"ros__parameters": {
        "mass": 80, "mode": "ml", "max_backboard_rate_rad_s": .1,
    }}}
    assert ce.resolve_pendulum_mass(doc, 72.5) == (72.5, "measured")
    assert ce.resolve_pendulum_mass(doc, None) == (80., "parameters")
    result = ce.dev_trial_parameter_changes(
        doc, csv_path="/abs/x.csv", sample_period_s=.001, pendulum_mass=72.5,
    )
    assert result["inverted_pendulum"] == {"mass": 72.5, "max_rate_rad_s": .1}
    assert "max_backboard_rate_rad_s" in doc["inverted_pendulum"]["ros__parameters"]
    assert ce.validate_pendulum_model(result["inverted_pendulum"], -.18, .18) == ()
    assert ce.validate_pendulum_model({"mass": 0}, -.18, .18) == ("mass must be finite and > 0",)
    merged = ce.merge_controller_config(
        (fixture / "controllers.yaml").read_text(), (fixture / "pendulum.yaml").read_text(),
        ce.migrate_pendulum_keys(doc),
    )
    assert merged["controller_manager"]["ros__parameters"]["inverted_pendulum"]["type"]
