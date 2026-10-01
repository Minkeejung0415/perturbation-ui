"""CSV waveform tests (Stages C + D) — LIB-03, LIB-04, LIB-05, LIB-08.

Cases call the pure `parse_variable_csv(raw, spec, N)` with a hand-built
`VariableSpec`; one end-to-end case builds a ZIP with `make_library_zip` and
runs `load_library_zip`. Test names carry the tokens `load`, `consistency`,
`values`, `limits`, and `no_repair`. Qt-free.
"""

from __future__ import annotations

import numpy as np
import pytest

from perturbation_ui.backend.library.loader import load_library_zip
from perturbation_ui.backend.library.manifest import VariableSpec
from perturbation_ui.backend.library.waveforms import parse_variable_csv

VALID_ROWS = ("0.0,1.0", "0.1,1.1", "0.2,1.2", "0.3,1.3")


def spec(name="force_x", profiles=("A", "B"), min_value=None, max_value=None) -> VariableSpec:
    return VariableSpec(
        name=name,
        file=f"{name}.csv",
        member_name=f"{name}.csv",
        unit="N",
        profiles=tuple(profiles),
        min_value=min_value,
        max_value=max_value,
    )


def csv_bytes(*lines: str) -> bytes:
    return ("\n".join(lines) + "\n").encode("utf-8")


def parse(raw: bytes, variable: VariableSpec | None = None, n: int = 4):
    return parse_variable_csv(raw, variable or spec(), n)


def lines_of(issues) -> list[str]:
    return [i.format_line() for i in issues]


def with_cell(sample: int, cell: str, column: int = 1) -> bytes:
    """VALID_ROWS with the cell at (sample, column) replaced by `cell`."""
    rows = [row.split(",") for row in VALID_ROWS]
    rows[sample][column] = cell
    return csv_bytes("A,B", *(",".join(r) for r in rows))


# --- load --------------------------------------------------------------------


def test_load_valid_csv_gives_read_only_float64_arrays():
    arrays, issues = parse(csv_bytes("A,B", *VALID_ROWS))
    assert issues == []
    assert set(arrays) == {"A", "B"}
    np.testing.assert_array_equal(arrays["A"], [0.0, 0.1, 0.2, 0.3])
    np.testing.assert_array_equal(arrays["B"], [1.0, 1.1, 1.2, 1.3])
    for arr in arrays.values():
        assert arr.dtype == np.float64
        assert arr.shape == (4,)
        assert not arr.flags.writeable
        with pytest.raises(ValueError):
            arr[0] = 99.0


def test_load_utf8_bom_is_accepted():
    arrays, issues = parse(b"\xef\xbb\xbf" + csv_bytes("A,B", *VALID_ROWS))
    assert issues == []
    np.testing.assert_array_equal(arrays["A"], [0.0, 0.1, 0.2, 0.3])


def test_load_trailing_blank_lines_are_ignored():
    arrays, issues = parse(csv_bytes("A,B", *VALID_ROWS, "", "", ""))
    assert issues == []
    assert arrays is not None


def test_load_end_to_end_nan_issue_reaches_load_result(make_library_zip, valid_library_files):
    valid_library_files["force_y.csv"] = "A,B\n0.0,-1.0\n0.5,-1.5\n1.0,nan\n1.5,-2.5\n"
    result, loaded = load_library_zip(make_library_zip(valid_library_files))
    assert not result.ok
    assert result.metadata is None
    assert loaded is None
    assert "force_y.csv / profile B: NaN found at sample 2 (CSV line 4)" in lines_of(result.issues)


# --- consistency: header -------------------------------------------------------


def test_consistency_columns_matched_by_name_not_position():
    arrays, issues = parse(csv_bytes("B,A", "1.0,0.0", "1.1,0.1", "1.2,0.2", "1.3,0.3"))
    assert issues == []
    np.testing.assert_array_equal(arrays["A"], [0.0, 0.1, 0.2, 0.3])
    np.testing.assert_array_equal(arrays["B"], [1.0, 1.1, 1.2, 1.3])


def test_consistency_missing_profile_column():
    arrays, issues = parse(csv_bytes("A", "0.0", "0.1", "0.2", "0.3"))
    assert arrays is None
    assert lines_of(issues) == ["force_x.csv / profile B: missing profile column 'B'"]
    assert issues[0].profile == "B"
    assert issues[0].variable == "force_x"
    assert issues[0].file == "force_x.csv"


def test_consistency_extra_undeclared_column():
    arrays, issues = parse(csv_bytes("A,B,C", *(r + ",9.0" for r in VALID_ROWS)))
    assert arrays is None
    assert lines_of(issues) == ["force_x.csv: unexpected column 'C' (not declared for this variable)"]


def test_consistency_time_column_is_unexpected():
    arrays, issues = parse(csv_bytes("time,A,B", *(f"0.00{i}," + r for i, r in enumerate(VALID_ROWS))))
    assert arrays is None
    assert lines_of(issues) == [
        "force_x.csv: unexpected column 'time' (not declared for this variable)"
    ]


def test_consistency_duplicate_column():
    arrays, issues = parse(csv_bytes("A,A,B", *("9.0," + r for r in VALID_ROWS)))
    assert arrays is None
    assert "force_x.csv: column 'A' appears more than once" in lines_of(issues)


def test_consistency_empty_column_name():
    arrays, issues = parse(csv_bytes("A,,B", "0.0,9,1.0", "0.1,9,1.1", "0.2,9,1.2", "0.3,9,1.3"))
    assert arrays is None
    assert lines_of(issues) == ["force_x.csv: header has an empty column name at position 2"]


def test_consistency_semicolon_header_gets_comma_hint():
    arrays, issues = parse(csv_bytes("A;B", "0.0;1.0", "0.1;1.1", "0.2;1.2", "0.3;1.3"))
    assert arrays is None
    lines = lines_of(issues)
    assert "force_x.csv: unexpected column 'A;B' (not declared for this variable)" in lines
    assert "force_x.csv: columns must be comma-separated (found ';' in the header)" in lines


# --- consistency: rows ---------------------------------------------------------


def test_consistency_interior_blank_line_rejected_with_csv_line():
    arrays, issues = parse(csv_bytes("A,B", VALID_ROWS[0], VALID_ROWS[1], "", *VALID_ROWS[2:]))
    assert arrays is None
    assert lines_of(issues) == ["force_x.csv: blank line at CSV line 4 (inside the sample rows)"]


def test_consistency_ragged_rows_aggregated_per_file():
    raw = csv_bytes("A,B", "0.0,1.0", "0.1", "0.2,1.2,9.9", "0.3,1.3")
    arrays, issues = parse(raw)
    assert arrays is None
    assert lines_of(issues) == [
        "force_x.csv: row at CSV line 3 has 1 field(s), expected 2 (and 1 more rows)"
    ]


def test_consistency_too_few_rows():
    arrays, issues = parse(csv_bytes("A,B", *VALID_ROWS[:3]))
    assert arrays is None
    assert lines_of(issues) == ["force_x.csv: expected 4 samples, found 3"]


def test_consistency_too_many_rows():
    arrays, issues = parse(csv_bytes("A,B", *VALID_ROWS, "0.4,1.4"))
    assert arrays is None
    assert lines_of(issues) == ["force_x.csv: has more than 4 samples"]


# --- values: encoding / empty ----------------------------------------------------


def test_values_invalid_utf8_rejected():
    arrays, issues = parse(b"A,B\n\xff,1\n0.1,1.1\n0.2,1.2\n0.3,1.3\n")
    assert arrays is None
    assert lines_of(issues) == ["force_x.csv: not valid UTF-8 text"]


@pytest.mark.parametrize("raw", [b"", b"\n\n\n", b"\r\n"])
def test_values_empty_file_rejected(raw):
    arrays, issues = parse(raw)
    assert arrays is None
    assert lines_of(issues) == ["force_x.csv: is empty (no header row)"]


# --- values: cells ---------------------------------------------------------------


@pytest.mark.parametrize("cell", ["nan", "NaN"])
def test_values_nan_rejected_with_sample_and_csv_line(cell):
    arrays, issues = parse(with_cell(2, cell))
    assert arrays is None
    assert lines_of(issues) == ["force_x.csv / profile B: NaN found at sample 2 (CSV line 4)"]
    assert issues[0].sample_index == 2
    assert issues[0].profile == "B"


@pytest.mark.parametrize("cell", ["inf", "-Infinity"])
def test_values_infinity_rejected(cell):
    arrays, issues = parse(with_cell(1, cell))
    assert arrays is None
    assert lines_of(issues) == [
        "force_x.csv / profile B: infinite value found at sample 1 (CSV line 3)"
    ]
    assert issues[0].sample_index == 1


@pytest.mark.parametrize("cell", ["abc", "", "1_000"])
def test_values_non_numeric_rejected(cell):
    arrays, issues = parse(with_cell(3, cell))
    assert arrays is None
    assert lines_of(issues) == [
        f"force_x.csv / profile B: non-numeric value {cell!r} at sample 3 (CSV line 5)"
    ]
    assert issues[0].sample_index == 3


def test_values_surrounding_spaces_rejected():
    # Reversed from "accepted" (WR-05): padded cells are never normalized.
    arrays, issues = parse(with_cell(3, " 1.5 "))
    assert arrays is None
    assert lines_of(issues) == [
        "force_x.csv / profile B: non-numeric value ' 1.5 ' at sample 3 (CSV line 5)"
    ]


def test_values_all_nan_column_is_one_aggregated_issue():
    n = 10_000
    raw = ("A\n" + "nan\n" * n).encode("utf-8")
    arrays, issues = parse(raw, spec(profiles=("A",)), n)
    assert arrays is None
    assert lines_of(issues) == [
        "force_x.csv / profile A: NaN found at sample 0 (CSV line 2) (and 9999 more samples)"
    ]


def test_values_every_violated_column_is_listed():
    raw = csv_bytes("A,B", "0.0,1.0", "nan,1.1", "0.2,abc", "0.3,1.3")
    arrays, issues = parse(raw)
    assert arrays is None
    assert lines_of(issues) == [
        "force_x.csv / profile A: NaN found at sample 1 (CSV line 3)",
        "force_x.csv / profile B: non-numeric value 'abc' at sample 2 (CSV line 4)",
    ]


# --- limits ----------------------------------------------------------------------


def force_y(**limits) -> VariableSpec:
    return spec("force_y", **limits)


def test_limits_value_above_max_rejected():
    raw = with_cell(1, "7.5", column=0)
    arrays, issues = parse(raw, force_y(min_value=-5.0, max_value=5.0))
    assert arrays is None
    assert lines_of(issues) == [
        "force_y.csv / profile A: value 7.5 at sample 1 (CSV line 3) is above max_value 5.0"
    ]
    assert issues[0].sample_index == 1
    assert issues[0].variable == "force_y"


def test_limits_value_below_min_rejected():
    raw = with_cell(1, "-7.5", column=0)
    arrays, issues = parse(raw, force_y(min_value=-5.0, max_value=5.0))
    assert arrays is None
    assert lines_of(issues) == [
        "force_y.csv / profile A: value -7.5 at sample 1 (CSV line 3) is below min_value -5.0"
    ]


def test_limits_repeated_violation_aggregated():
    raw = csv_bytes("A,B", "0.0,1.0", "7.5,1.1", "0.2,1.2", "6.0,1.3")
    arrays, issues = parse(raw, force_y(min_value=-5.0, max_value=5.0))
    assert arrays is None
    assert lines_of(issues) == [
        "force_y.csv / profile A: value 7.5 at sample 1 (CSV line 3) is above max_value 5.0"
        " (and 1 more samples)"
    ]


def test_limits_not_checked_when_undeclared():
    raw = csv_bytes("A,B", "1e6,-1e6", "0.1,1.1", "0.2,1.2", "0.3,1.3")
    arrays, issues = parse(raw, force_y())
    assert issues == []
    assert arrays["A"][0] == 1e6
    assert arrays["B"][0] == -1e6


def test_limits_only_declared_bound_checked():
    raw = csv_bytes("A,B", "1e6,-1e6", "0.1,1.1", "0.2,1.2", "0.3,1.3")
    arrays, issues = parse(raw, force_y(max_value=5.0))
    assert arrays is None
    assert lines_of(issues) == [
        "force_y.csv / profile A: value 1000000.0 at sample 0 (CSV line 2) is above max_value 5.0"
    ]


def test_limits_non_finite_column_not_range_checked_but_others_are():
    raw = csv_bytes("A,B", "nan,1.0", "99.0,1.1", "0.2,99.0", "0.3,1.3")
    arrays, issues = parse(raw, force_y(min_value=-5.0, max_value=5.0))
    assert arrays is None
    assert lines_of(issues) == [
        "force_y.csv / profile A: NaN found at sample 0 (CSV line 2)",
        "force_y.csv / profile B: value 99.0 at sample 2 (CSV line 4) is above max_value 5.0",
    ]


def test_limits_check_declared_limits_is_a_separate_pass():
    from perturbation_ui.backend.library.waveforms import check_declared_limits

    arrays = {"A": np.array([0.0, 7.5, -7.5, 0.0]), "B": np.array([0.0, 0.0, 0.0, 0.0])}
    lines = {i: i + 2 for i in range(4)}
    issues = check_declared_limits(force_y(min_value=-5.0, max_value=5.0), arrays, lines)
    assert sorted(lines_of(issues)) == sorted([
        "force_y.csv / profile A: value 7.5 at sample 1 (CSV line 3) is above max_value 5.0",
        "force_y.csv / profile A: value -7.5 at sample 2 (CSV line 4) is below min_value -5.0",
    ])
    assert check_declared_limits(force_y(), arrays, lines) == []


# --- no_repair -------------------------------------------------------------------


def test_no_repair_header_is_never_recased():
    arrays, issues = parse(csv_bytes("a,b", *VALID_ROWS))
    assert arrays is None
    assert set(lines_of(issues)) == {
        "force_x.csv / profile A: missing profile column 'A'",
        "force_x.csv / profile B: missing profile column 'B'",
        "force_x.csv: unexpected column 'a' (not declared for this variable)",
        "force_x.csv: unexpected column 'b' (not declared for this variable)",
    }


def test_no_repair_header_is_never_stripped():
    arrays, issues = parse(csv_bytes(" A,B", *VALID_ROWS))
    assert arrays is None
    lines = lines_of(issues)
    assert "force_x.csv: unexpected column ' A' (not declared for this variable)" in lines
    assert "force_x.csv / profile A: missing profile column 'A'" in lines


def test_no_repair_accepted_values_are_exact():
    rows = ("-4.999999,4.999999", "1e-300,-0.0", "3.456789012345,5.0", "-5.0,0.1")
    arrays, issues = parse(csv_bytes("A,B", *rows), force_y(min_value=-5.0, max_value=5.0))
    assert issues == []
    np.testing.assert_array_equal(arrays["A"], [float(r.split(",")[0]) for r in rows])
    np.testing.assert_array_equal(arrays["B"], [float(r.split(",")[1]) for r in rows])


@pytest.mark.parametrize(
    "raw",
    [
        with_cell(0, "nan"),
        csv_bytes("A,B", *VALID_ROWS[:3]),
        csv_bytes("A,B,C", *(r + ",1" for r in VALID_ROWS)),
    ],
)
def test_no_repair_no_arrays_for_any_issue(raw):
    arrays, issues = parse(raw)
    assert issues
    assert arrays is None


def test_load_trailing_all_empty_cell_row_is_rejected_not_dropped():
    # WR-03: ",," is a sample row with empty cells, not blank padding.
    arrays, issues = parse(csv_bytes("A,B", *VALID_ROWS, ","))
    assert arrays is None
    out = lines_of(issues)
    assert "force_x.csv: has more than 4 samples" in out
    assert any("non-numeric value ''" in line and "sample 4" in line for line in out)


@pytest.mark.parametrize("cell", [" 1.5", "1.5 ", " 1.5 ", "\t1.5"])
def test_load_whitespace_padded_cell_is_rejected(cell):
    # WR-05: float(" 1.5 ") succeeds, but padded cells must not be normalized.
    arrays, issues = parse(with_cell(2, cell))
    assert arrays is None
    assert any("non-numeric value" in line and "sample 2" in line for line in lines_of(issues))


def test_load_stops_collecting_rows_after_sample_count_plus_one():
    # WR-04: a huge CSV is not fully materialized; the issue says "more than N".
    n = 4
    raw = csv_bytes("A,B", *(["0.0,1.0"] * 100_000))
    arrays, issues = parse(raw, spec(), n)
    assert arrays is None
    assert "force_x.csv: has more than 4 samples" in lines_of(issues)
    assert not any("expected 4 samples, found" in line for line in lines_of(issues))


def test_load_many_blank_lines_are_capped():
    raw = csv_bytes("A,B", *VALID_ROWS) + b"\n" * 5_000
    arrays, issues = parse(raw)
    assert arrays is None
    assert any("has more than 1000 blank lines" in line for line in lines_of(issues))
