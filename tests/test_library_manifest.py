"""Strict manifest schema tests (Stage B) — LIB-02, LIB-03, LIB-04, LIB-05, LIB-06, LIB-07.

Schema cases call the pure `parse_manifest(raw, listing)` with a hand-built
`ArchiveListing`; the two end-to-end cases build a ZIP with `make_library_zip`
and run `load_library_zip`. Qt-free.
"""

from __future__ import annotations

import copy
import math

import pytest
import yaml

from perturbation_ui.backend.library.archive import ArchiveListing, entry_name_problem
from perturbation_ui.backend.library.loader import load_library_zip
from perturbation_ui.backend.library.manifest import parse_manifest

M = "manifest.yaml"
# Same text as conftest.VALID_MANIFEST (the manifest inside `valid_library_files`).
VALID_TEXT = (
    "library_version: '1.0'\n"
    "sample_rate_hz: 1000\n"
    "duration_s: 0.004\n"
    "profiles: [A, B]\n"
    "variables:\n"
    "  - {name: force_x, file: force_x.csv, unit: N}\n"
    "  - {name: force_y, file: force_y.csv, unit: N, min_value: -5.0, max_value: 5.0}\n"
)
DEFAULT_NAMES = ("manifest.yaml", "force_x.csv", "force_y.csv")

BASE_DOC = {
    "library_version": "1.0",
    "sample_rate_hz": 1000,
    "duration_s": 0.004,
    "profiles": ["A", "B"],
    "variables": [
        {"name": "force_x", "file": "force_x.csv", "unit": "N"},
        {"name": "force_y", "file": "force_y.csv", "unit": "N", "min_value": -5.0, "max_value": 5.0},
    ],
}
DROP = object()


def listing_for(names=DEFAULT_NAMES, manifest_dir: str = "") -> ArchiveListing:
    return ArchiveListing(
        source_name="library.zip",
        names=tuple(names),
        manifest_name=manifest_dir + "manifest.yaml",
        manifest_dir=manifest_dir,
    )


def manifest_doc(var: dict[int, dict] | None = None, **top) -> dict:
    """BASE_DOC with top-level and per-variable overrides; DROP removes a key."""
    doc = copy.deepcopy(BASE_DOC)
    for key, value in top.items():
        if value is DROP:
            doc.pop(key, None)
        else:
            doc[key] = value
    for index, overrides in (var or {}).items():
        for key, value in overrides.items():
            if value is DROP:
                doc["variables"][index].pop(key, None)
            else:
                doc["variables"][index][key] = value
    return doc


def render(doc: dict) -> str:
    return yaml.safe_dump(doc, sort_keys=False, allow_unicode=True)


def parse(source, listing: ArchiveListing | None = None):
    """Parse a dict (rendered to YAML), str, or bytes; return (spec, format_line list)."""
    if isinstance(source, dict):
        source = render(source)
    raw = source.encode("utf-8") if isinstance(source, str) else source
    spec, issues = parse_manifest(raw, listing or listing_for())
    return spec, [issue.format_line() for issue in issues]


def names_of(spec) -> tuple[str, ...]:
    return tuple(v.name for v in spec.variables)


# --- structural ---------------------------------------------------------------


def test_structural_valid_manifest_parses_cleanly():
    spec, lines = parse(VALID_TEXT)
    assert lines == []
    assert spec is not None
    assert spec.library_version == "1.0"
    assert spec.sample_rate_hz == 1000.0
    assert spec.duration_s == 0.004
    assert spec.sample_count == 4
    assert spec.profiles == ("A", "B")
    assert names_of(spec) == ("force_x", "force_y")
    force_x, force_y = spec.variables
    assert force_x.member_name == "force_x.csv"
    assert force_x.profiles == ("A", "B")
    assert force_x.min_value is None and force_x.max_value is None
    assert (force_y.min_value, force_y.max_value) == (-5.0, 5.0)


@pytest.mark.parametrize(
    "key", ["library_version", "sample_rate_hz", "duration_s", "profiles", "variables"]
)
def test_structural_missing_top_level_field(key):
    spec, lines = parse(manifest_doc(**{key: DROP}))
    assert f"{M}: missing required field '{key}'" in lines
    if key != "library_version":
        assert spec is None


@pytest.mark.parametrize("key", ["name", "file", "unit"])
def test_structural_missing_variable_field(key):
    spec, lines = parse(manifest_doc(var={1: {key: DROP}}))
    assert f"{M}: variable #2: missing required field '{key}'" in lines
    assert spec is not None
    assert names_of(spec) == ("force_x",)


def test_structural_yaml_syntax_error():
    spec, lines = parse("a: [1")
    assert spec is None
    assert len(lines) == 1
    assert lines[0].startswith(f"{M}: YAML syntax error at line")


def test_structural_duplicate_key_names_key_and_line():
    text = "library_version: '1.0'\nsample_rate_hz: 1000\nsample_rate_hz: 2000\n"
    spec, lines = parse(text)
    assert spec is None
    assert lines == [f"{M}: duplicate key 'sample_rate_hz' (line 3)"]


def test_structural_unhashable_key_is_an_issue_not_an_exception():
    spec, lines = parse("? [a, b]\n: 1\n")
    assert spec is None
    assert len(lines) == 1
    assert lines[0].startswith(f"{M}: ")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (b"when: 2020-13-45\n", "contains an invalid YAML value"),
        (b"a: " + b"[" * 5000 + b"]" * 5000 + b"\n", "is nested too deeply to parse"),
        (b"&a {x: *a}\n", "(line 1)"),
    ],
)
def test_structural_hostile_yaml_is_an_issue_not_an_exception(raw, expected):
    spec, lines = parse(raw)
    assert spec is None
    assert len(lines) == 1
    assert lines[0].startswith(f"{M}: ")
    assert expected in lines[0]


@pytest.mark.parametrize(
    "value", ["!!python/name:builtins.print", "!!python/object/apply:os.getcwd []"]
)
def test_structural_unsafe_yaml_tag_rejected(value):
    text = VALID_TEXT.replace("library_version: '1.0'", f"library_version: {value}")
    spec, lines = parse(text)
    assert spec is None
    assert len(lines) == 1
    assert lines[0].startswith(f"{M}: ")
    assert "(line 1)" in lines[0]


def test_structural_root_must_be_mapping():
    spec, lines = parse("- a\n- b\n")
    assert spec is None
    assert lines == [f"{M}: must be a mapping of fields (found list)"]


def test_structural_invalid_utf8():
    spec, lines = parse(b"\xff\xfe\x00")
    assert spec is None
    assert lines == [f"{M}: not valid UTF-8 text"]


def test_structural_utf8_bom_accepted():
    spec, lines = parse(b"\xef\xbb\xbf" + VALID_TEXT.encode("utf-8"))
    assert lines == []
    assert spec is not None


def test_structural_library_version_float_needs_quotes():
    text = VALID_TEXT.replace("library_version: '1.0'", "library_version: 1.10")
    _spec, lines = parse(text)
    assert lines == [f"{M}: library_version must be text — quote it, e.g. '1.10'"]


@pytest.mark.parametrize("value", [[], {"force_x": "force_x.csv"}])
def test_structural_variables_must_be_non_empty_list(value):
    spec, lines = parse(manifest_doc(variables=value))
    assert spec is None
    assert f"{M}: variables must be a non-empty list" in lines


def test_structural_variable_entry_must_be_mapping():
    doc = manifest_doc()
    doc["variables"][0] = "force_x"
    spec, lines = parse(doc, listing_for(("manifest.yaml", "force_y.csv")))
    assert lines == [f"{M}: variable #1 must be a mapping"]
    assert spec is not None
    assert names_of(spec) == ("force_y",)


def test_structural_unknown_keys_rejected():
    # Reversed from "ignored" (WR-01): an unknown key may be a typo'd safety bound.
    doc = manifest_doc(author="x", var={0: {"notes": "y"}})
    spec, lines = parse(doc)
    assert any("unknown top-level field 'author'" in line for line in lines)
    assert any("variable #1" in line and "unknown variable field 'notes'" in line for line in lines)
    assert names_of(spec) == ("force_y",)


def test_structural_missing_file_reference_excludes_variable():
    doc = manifest_doc(var={0: {"file": "position_x.csv"}})
    spec, lines = parse(doc, listing_for(("manifest.yaml", "force_y.csv")))
    assert lines == [f"{M}: references position_x.csv, which is not in the archive"]
    assert spec is not None
    assert names_of(spec) == ("force_y",)


def test_structural_case_mismatched_file_reference_hints():
    doc = manifest_doc(var={0: {"file": "Force_X.csv"}})
    spec, lines = parse(doc)
    assert lines == [
        f"{M}: references Force_X.csv, which is not in the archive "
        "(did you mean force_x.csv? names are case-sensitive)"
    ]
    assert names_of(spec) == ("force_y",)


def test_structural_missing_file_end_to_end_reports_once(make_library_zip, valid_library_files):
    valid_library_files["manifest.yaml"] = VALID_TEXT + (
        "  - {name: position_x, file: position_x.csv, unit: m}\n"
    )
    result, loaded = load_library_zip(make_library_zip(valid_library_files))
    assert result.ok is False
    assert loaded is None
    mentions = [i.format_line() for i in result.issues if "position_x.csv" in i.format_line()]
    assert mentions == [f"{M}: references position_x.csv, which is not in the archive"]


def test_structural_nested_listing_resolves_member_names():
    names = ("my_library/", "my_library/manifest.yaml", "my_library/force_x.csv", "my_library/force_y.csv")
    spec, lines = parse(VALID_TEXT, listing_for(names, manifest_dir="my_library/"))
    assert lines == []
    assert [v.member_name for v in spec.variables] == [
        "my_library/force_x.csv",
        "my_library/force_y.csv",
    ]
    assert [v.file for v in spec.variables] == ["force_x.csv", "force_y.csv"]


def test_structural_unreferenced_csv_rejected():
    _spec, issues = parse_manifest(
        VALID_TEXT.encode(), listing_for(DEFAULT_NAMES + ("force_z.csv",))
    )
    assert [i.format_line() for i in issues] == [
        "library.zip: force_z.csv is not referenced by manifest.yaml"
    ]
    assert issues[0].file == "library.zip"


def test_structural_unreferenced_csv_extension_case_insensitive():
    _spec, lines = parse(VALID_TEXT, listing_for(DEFAULT_NAMES + ("extra.CSV",)))
    assert lines == ["library.zip: extra.CSV is not referenced by manifest.yaml"]


def test_structural_metadata_and_non_csv_entries_ignored():
    extras = ("README.txt", "__MACOSX/", "__MACOSX/._force_x.csv", ".DS_Store", "docs/")
    spec, lines = parse(VALID_TEXT, listing_for(DEFAULT_NAMES + extras))
    assert lines == []
    assert spec is not None


def test_structural_collect_all_keeps_good_variable():
    doc = manifest_doc(var={0: {"file": "../x.csv"}})
    spec, lines = parse(doc, listing_for(("manifest.yaml", "force_y.csv")))
    assert lines == [
        f"{M}: variable 'force_x' file ../x.csv escapes the library root (contains a '..' segment)"
    ]
    assert spec is not None
    assert names_of(spec) == ("force_y",)


def test_structural_collect_all_end_to_end(make_library_zip, valid_library_files):
    valid_library_files["manifest.yaml"] = VALID_TEXT.replace(
        "file: force_x.csv", "file: ../x.csv"
    )
    del valid_library_files["force_x.csv"]
    valid_library_files["force_y.csv"] = "A,B\n0.0,-1.0\n0.5,-1.5\n1.0,-2.0\n"
    result, loaded = load_library_zip(make_library_zip(valid_library_files))
    assert result.ok is False
    assert loaded is None
    lines = [i.format_line() for i in result.issues]
    assert (
        f"{M}: variable 'force_x' file ../x.csv escapes the library root "
        "(contains a '..' segment)"
    ) in lines
    assert "force_y.csv: expected 4 samples, found 3" in lines


# --- containment --------------------------------------------------------------


@pytest.mark.parametrize("value", ["../x.csv", "/abs.csv", "C:/x.csv", "sub\\x.csv"])
def test_containment_unsafe_file_reference_rejected(value):
    doc = manifest_doc(var={0: {"file": value}})
    spec, lines = parse(doc, listing_for(("manifest.yaml", "force_y.csv")))
    assert lines == [f"{M}: variable 'force_x' file {value} {entry_name_problem(value)}"]
    assert names_of(spec) == ("force_y",)


def test_containment_parent_segment_exact_wording():
    doc = manifest_doc(var={0: {"file": "../x.csv"}})
    _spec, lines = parse(doc, listing_for(("manifest.yaml", "force_y.csv")))
    assert lines == [
        f"{M}: variable 'force_x' file ../x.csv escapes the library root (contains a '..' segment)"
    ]


# --- values -------------------------------------------------------------------


@pytest.mark.parametrize("key", ["sample_rate_hz", "duration_s"])
@pytest.mark.parametrize("value", [0, -1, True, "1e3", math.nan, math.inf])
def test_values_timing_must_be_positive_finite_number(key, value):
    spec, lines = parse(manifest_doc(**{key: value}))
    assert spec is None
    prefix = f"{M}: {key} must be a number greater than 0 (got "
    matching = [line for line in lines if line.startswith(prefix)]
    assert len(matching) == 1
    if value == "1e3":
        assert matching[0].endswith(" — write 1000 or 1.0e+3")
    else:
        assert "write 1000" not in matching[0]


def test_values_timing_zero_exact_wording():
    _spec, lines = parse(manifest_doc(sample_rate_hz=0))
    assert lines == [f"{M}: sample_rate_hz must be a number greater than 0 (got 0)"]


def test_values_non_integral_sample_count():
    spec, lines = parse(manifest_doc(sample_rate_hz=1000, duration_s=0.0015))
    assert spec is None
    assert lines == [f"{M}: sample_rate_hz × duration_s = 1.5 is not a whole number of samples"]


def test_values_zero_samples_takes_precedence():
    spec, lines = parse(manifest_doc(sample_rate_hz=1, duration_s=0.4))
    assert spec is None
    assert lines == [f"{M}: sample_rate_hz × duration_s gives 0 samples; at least 1 is required"]


def test_values_float_noise_within_tolerance_accepted():
    spec, lines = parse(manifest_doc(sample_rate_hz=10, duration_s=0.3))
    assert lines == []
    assert spec.sample_count == 3


def test_values_overflowing_sample_count_is_an_issue():
    spec, lines = parse(manifest_doc(sample_rate_hz=1e308, duration_s=10))
    assert spec is None
    assert len(lines) == 1
    assert lines[0].startswith(f"{M}: sample_rate_hz × duration_s")


# --- consistency / no_repair / discover ---------------------------------------


def test_consistency_duplicate_profile_ids():
    spec, lines = parse(manifest_doc(profiles=["A", "A"]))
    assert spec is None
    assert f"{M}: profiles: 'A' is listed more than once" in lines


def test_consistency_empty_profiles():
    spec, lines = parse(manifest_doc(profiles=[]))
    assert spec is None
    assert f"{M}: profiles must be a non-empty list" in lines


@pytest.mark.parametrize(
    ("token", "shown"),
    [("a", "'a'"), ("AB", "'AB'"), ("None", "'None'"), ("1", "1"), ("No", "False"), ("null", "None")],
)
def test_no_repair_profile_ids_must_be_single_uppercase_letter(token, shown):
    text = VALID_TEXT.replace("profiles: [A, B]", f"profiles: [{token}]")
    spec, lines = parse(text)
    assert spec is None
    assert f"{M}: profiles: {shown} is not a single uppercase letter (A–Z)" in lines


@pytest.mark.parametrize(
    ("profiles", "expected"), [(["A", "C", "D"], ("A", "C", "D")), (["F", "B"], ("F", "B"))]
)
def test_discover_profiles_in_manifest_order(profiles, expected):
    spec, lines = parse(manifest_doc(profiles=profiles))
    assert lines == []
    assert spec.profiles == expected
    assert all(v.profiles == expected for v in spec.variables)


def test_consistency_duplicate_variable_names():
    doc = manifest_doc(var={1: {"name": "force_x"}})
    _spec, lines = parse(doc)
    assert lines == [f"{M}: variable name 'force_x' is used more than once"]


def test_consistency_duplicate_file_references():
    doc = manifest_doc(var={1: {"file": "force_x.csv"}})
    _spec, lines = parse(doc, listing_for(("manifest.yaml", "force_x.csv")))
    assert lines == [f"{M}: file force_x.csv is referenced by more than one variable"]


def test_consistency_empty_variable_name():
    doc = manifest_doc(var={0: {"name": ""}})
    spec, lines = parse(doc)
    assert f"{M}: variable #1: name must be non-empty text" in lines
    assert names_of(spec) == ("force_y",)


def test_consistency_variable_profiles_must_be_subset():
    doc = manifest_doc(var={0: {"profiles": ["A", "G"]}})
    spec, lines = parse(doc)
    assert lines == [
        f"{M}: variable 'force_x' profiles include 'G', which is not in the top-level profiles"
    ]
    assert names_of(spec) == ("force_y",)


def test_consistency_variable_profiles_non_empty():
    doc = manifest_doc(var={0: {"profiles": []}})
    _spec, lines = parse(doc)
    assert lines == [f"{M}: variable 'force_x' profiles must be a non-empty list"]


def test_consistency_variable_profiles_unique():
    doc = manifest_doc(var={0: {"profiles": ["A", "A"]}})
    _spec, lines = parse(doc)
    assert lines == [f"{M}: variable 'force_x' profiles: 'A' is listed more than once"]


def test_consistency_variable_profiles_subset_accepted():
    doc = manifest_doc(var={0: {"profiles": ["A"]}})
    spec, lines = parse(doc)
    assert lines == []
    assert spec.variables[0].profiles == ("A",)
    assert spec.variables[1].profiles == ("A", "B")


def test_consistency_unit_must_be_text():
    doc = manifest_doc(var={0: {"unit": 5}})
    spec, lines = parse(doc)
    assert lines == [f"{M}: variable 'force_x' unit must be text"]
    assert names_of(spec) == ("force_y",)


def test_consistency_empty_unit_accepted():
    spec, lines = parse(manifest_doc(var={0: {"unit": ""}}))
    assert lines == []
    assert spec.variables[0].unit == ""


# --- limits -------------------------------------------------------------------


@pytest.mark.parametrize("value", ["low", True, math.nan])
def test_limits_min_value_must_be_finite_number(value):
    spec, lines = parse(manifest_doc(var={1: {"min_value": value}}))
    assert lines == [f"{M}: variable 'force_y' min_value must be a finite number"]
    assert names_of(spec) == ("force_x",)


def test_limits_max_value_must_be_finite_number():
    _spec, lines = parse(manifest_doc(var={1: {"max_value": math.inf}}))
    assert lines == [f"{M}: variable 'force_y' max_value must be a finite number"]


def test_limits_min_greater_than_max_rejected():
    spec, lines = parse(manifest_doc(var={1: {"min_value": 5, "max_value": -5}}))
    assert lines == [f"{M}: variable 'force_y' min_value 5.0 is greater than max_value -5.0"]
    assert names_of(spec) == ("force_x",)


def test_limits_only_max_value_accepted():
    spec, lines = parse(manifest_doc(var={1: {"min_value": DROP}}))
    assert lines == []
    assert (spec.variables[1].min_value, spec.variables[1].max_value) == (None, 5.0)


# --- CR-01: YAML alias expansion must not hang the loader -------------------------


def _alias_bomb(levels: int = 12, fan_out: int = 9) -> str:
    lines = ["l0: &l0 [lol, lol, lol, lol, lol, lol, lol, lol, lol]"]
    for i in range(1, levels):
        refs = ", ".join([f"*l{i - 1}"] * fan_out)
        lines.append(f"l{i}: &l{i} [{refs}]")
    return "\n".join(lines) + "\n"


@pytest.mark.parametrize("field", ["sample_rate_hz", "duration_s", "library_version"])
def test_alias_bomb_in_scalar_field_is_rejected_quickly(field):
    import time

    top = {"library_version": "'1.0'", "sample_rate_hz": "1000", "duration_s": "0.004"}
    top[field] = "*l11"
    text = (
        _alias_bomb()
        + "".join(f"{k}: {v}\n" for k, v in top.items())
        + "profiles: [A, B]\n"
        + "variables:\n  - {name: force_x, file: force_x.csv, unit: N}\n"
    )
    start = time.monotonic()
    spec, lines = parse(text)
    assert time.monotonic() - start < 5
    assert any(field in line for line in lines)
    if field != "library_version":
        assert any("a list" in line for line in lines)


def test_alias_bomb_in_profiles_and_variable_fields_is_rejected_quickly():
    import time

    text = (
        _alias_bomb()
        + "library_version: '1.0'\nsample_rate_hz: 1000\nduration_s: 0.004\n"
        + "profiles: *l11\n"
        + "variables:\n  - {name: force_x, file: force_x.csv, unit: N, profiles: *l11,"
        + " min_value: *l11}\n"
    )
    start = time.monotonic()
    spec, lines = parse(text)
    assert time.monotonic() - start < 5
    assert lines


# --- WR-01: unknown keys are rejected, never silently ignored ----------------------


def test_unknown_variable_key_typo_is_rejected_with_hint():
    spec, lines = parse(manifest_doc(var={0: {"min_vlaue": -50}}))
    assert any(
        "variable #1" in line and "'min_vlaue'" in line and "did you mean 'min_value'?" in line
        for line in lines
    )
    assert spec is not None
    assert names_of(spec) == ("force_y",)  # the typo'd variable never validates


def test_unknown_top_level_key_is_rejected_with_hint():
    spec, lines = parse(manifest_doc(sample_rate=1000))
    assert any(
        "top-level" in line and "'sample_rate'" in line and "did you mean 'sample_rate_hz'?" in line
        for line in lines
    )


def test_each_unknown_key_gets_its_own_issue():
    _, lines = parse(manifest_doc(zzz=1, qqq=2))
    assert sum("unknown top-level field" in line for line in lines) == 2


def test_unknown_key_without_close_match_has_no_hint():
    _, lines = parse(manifest_doc(zzzzzz=1))
    [line] = [x for x in lines if "unknown top-level field" in x]
    assert "did you mean" not in line
