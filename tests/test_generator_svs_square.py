"""SVS and Square generation tests: GEN-02, GEN-03, GEN-04, D-15, D-19, D-25, D-17, D-29.

Qt-free; candidate counts are kept small so the file runs in about a second.
"""

from __future__ import annotations

import math

import numpy as np
import pytest
from scipy import signal as sps

from perturbation_ui.backend.generator import signals as s

FS = 1000.0


def lines(issues):
    return [i.format_line() for i in issues]


def power_fraction(values, fs, lo, hi):
    spectrum = np.abs(np.fft.rfft(values)) ** 2
    freqs = np.fft.rfftfreq(len(values), 1.0 / fs)
    band = (freqs >= lo) & (freqs <= hi)
    return float(spectrum[band].sum() / spectrum.sum())


def gen(spec, duration, **kw):
    return s.generate(spec, FS, duration, variable="v", **kw)


# --- SVS ----------------------------------------------------------------------


def test_svs_lowpass_spectrum_inside_passband():
    signal, issues = gen(s.SvsSpec(0, 20, 4, 1.0, "peak", seed=1, candidates=5), 20.0)
    assert issues == []
    assert len(signal.values) == 20000
    assert power_fraction(signal.values, FS, 0.0, 24.0) >= 0.95


def test_svs_bandpass_spectrum_inside_passband():
    signal, issues = gen(s.SvsSpec(2, 20, 4, 1.0, "peak", seed=3, candidates=5), 10.0)
    assert issues == []
    assert power_fraction(signal.values, FS, 1.6, 24.0) >= 0.95


def reference_winner(seed, n_candidates, n, order, f_high, fs=FS):
    sos = sps.butter(order, f_high / (fs / 2), btype="low", output="sos")
    rng = np.random.default_rng(seed)
    noise = np.clip(rng.random((n_candidates, n)) - 0.5, -0.1, 0.1)
    y = sps.sosfiltfilt(sos, noise, axis=-1, padlen=3 * order)
    y = y / np.max(np.abs(y), axis=1, keepdims=True)
    rms = np.sqrt(np.mean(y**2, axis=1))
    return y[int(np.argmax(rms))]


def test_svs_winner_is_independent_argmax_rms():
    signal, issues = gen(s.SvsSpec(0, 20, 4, 1.0, "peak", seed=11, candidates=6), 4.0)
    assert issues == []
    expected = reference_winner(11, 6, 4000, 4, 20)
    assert np.array_equal(signal.values, expected)


def test_sosfiltfilt_padlen_matches_ba_filtfilt():
    rng = np.random.default_rng(0)
    x = np.clip(rng.random(4000) - 0.5, -0.1, 0.1)
    b, a = sps.butter(4, 20 / (FS / 2), btype="low")
    sos = sps.butter(4, 20 / (FS / 2), btype="low", output="sos")
    ba = sps.filtfilt(b, a, x, padlen=12)
    assert np.allclose(sps.sosfiltfilt(sos, x, padlen=12), ba, rtol=0, atol=1e-9)


def test_svs_seed_reproducible_and_distinct():
    a1, _ = gen(s.SvsSpec(0, 20, 4, 1.0, "peak", seed=1, candidates=4), 2.0)
    a2, _ = gen(s.SvsSpec(0, 20, 4, 1.0, "peak", seed=1, candidates=4), 2.0)
    b1, _ = gen(s.SvsSpec(0, 20, 4, 1.0, "peak", seed=2, candidates=4), 2.0)
    assert np.array_equal(a1.values, a2.values)
    assert not np.array_equal(a1.values, b1.values)
    assert a1.provenance["seed"] == 1


def test_svs_blank_seed_is_drawn_and_recorded():
    spec = s.SvsSpec(0, 20, 4, 1.0, "peak", seed=None, candidates=4)
    first, issues = gen(spec, 2.0)
    assert issues == []
    seed = first.provenance["seed"]
    assert isinstance(seed, int) and seed >= 0
    again, _ = gen(s.SvsSpec(0, 20, 4, 1.0, "peak", seed=seed, candidates=4), 2.0)
    assert np.array_equal(first.values, again.values)


def test_resolve_seed():
    assert s.resolve_seed(7) == 7
    drawn = s.resolve_seed(None)
    assert isinstance(drawn, int) and drawn >= 0


def test_svs_independent_of_chunk_size(monkeypatch):
    spec = s.SvsSpec(0, 20, 4, 1.0, "peak", seed=5, candidates=7)
    default, _ = gen(spec, 2.0)
    monkeypatch.setattr(s, "_CHUNK_ELEMENTS", 2 * 2000)
    chunked, _ = gen(spec, 2.0)
    assert np.array_equal(default.values, chunked.values)


def test_best_of_first_index_wins_ties():
    def make_batch(count):
        return np.tile(np.arange(4.0), (count, 1))

    winner = s.best_of(5, 4, make_batch, lambda y: np.ones(len(y)), True)
    assert np.array_equal(winner, np.arange(4.0))


def test_svs_peak_and_rms_scaling():
    peak, _ = gen(s.SvsSpec(0, 20, 4, 5.0, "peak", seed=1, candidates=3), 2.0)
    assert float(np.max(np.abs(peak.values))) == 5.0
    rms, _ = gen(s.SvsSpec(0, 20, 4, 1.5, "rms", seed=1, candidates=3), 2.0)
    measured = math.sqrt(float(np.mean(rms.values**2)))
    assert abs(measured - 1.5) <= 1e-12 * 1.5


@pytest.mark.parametrize(
    ("texts", "duration", "expected"),
    [
        (
            {"f_low": "0", "f_high": "600", "order": "4", "amplitude": "1", "candidates": "3"},
            2.0,
            "High cutoff: 600 Hz is not below the Nyquist frequency 500 Hz",
        ),
        (
            {"f_low": "30", "f_high": "20", "order": "4", "amplitude": "1", "candidates": "3"},
            2.0,
            "Low cutoff: 30 Hz must be below the high cutoff 20 Hz",
        ),
        (
            {"f_low": "0", "f_high": "20", "order": "4.5", "amplitude": "1", "candidates": "3"},
            2.0,
            "Filter order: must be a whole number of 1 or more",
        ),
        (
            {"f_low": "0", "f_high": "20", "order": "4", "amplitude": "1", "candidates": "0"},
            2.0,
            "Candidates: must be a whole number of 1 or more",
        ),
        (
            {
                "f_low": "0",
                "f_high": "20",
                "order": "4",
                "amplitude": "1",
                "candidates": "3",
                "seed": "-3",
            },
            2.0,
            "Seed: must be a whole number of 0 or more",
        ),
        (
            {"f_low": "2", "f_high": "20", "order": "4", "amplitude": "1", "candidates": "3"},
            0.024,
            "SVS: 24 samples are too few for a band-pass filter of order 8 (needs more than 24)",
        ),
    ],
)
def test_svs_rejections(texts, duration, expected):
    spec, issues = s.build_spec("svs", texts, "peak")
    if spec is not None:
        signal, issues = gen(spec, duration)
        assert signal is None
    assert expected in lines(issues)


def test_svs_all_problems_listed_together():
    texts = {"f_low": "30", "f_high": "20", "order": "0", "amplitude": "1", "candidates": "0"}
    spec, issues = s.build_spec("svs", texts, "peak")
    assert spec is None
    assert len(issues) >= 3


def test_svs_describe_and_tooltip():
    assert s.describe(s.SvsSpec(0, 20, 4, 1.5, "rms"), "N") == "SVS 0–20 Hz · RMS 1.5 N"
    assert (
        s.describe(s.SvsSpec(0.5, 20, 4, 1.0, "peak"), "N")
        == "SVS 0.5–20 Hz · peak 1 N"
    )
    signal, _ = gen(s.SvsSpec(0, 20, 4, 1.0, "peak", seed=9, candidates=5), 2.0)
    assert s.format_profile_tooltip(signal.provenance) == "SVS · seed 9 · candidates 5 · order 4"


def test_svs_registered():
    assert s.SIGNAL_KINDS["svs"] == "SVS"
    assert s.SvsSpec.kind == "svs"


# --- Square -------------------------------------------------------------------


def test_square_levels_and_period():
    signal, issues = gen(s.SquareSpec(2.0, 1.0, 50.0), 2.0)
    assert issues == []
    v = signal.values
    assert set(np.unique(v)) == {2.0, -2.0}
    # t = (i+1)/fs: phase is 0 (high) at the last sample of each period, so the
    # wave is high for samples 0..498, low for 499..998 and high again at 999.
    assert np.all(v[:499] == 2.0)
    assert np.all(v[499:999] == -2.0)
    assert v[999] == 2.0
    assert int(np.sum(v[:1000] > 0)) == 500
    assert np.array_equal(v[:1000], v[1000:])


def test_square_duty_fraction():
    signal, _ = gen(s.SquareSpec(1.0, 2.0, 25.0), 2.0)
    assert int(np.sum(signal.values > 0)) == 500


def test_square_offset_and_limits_on_final_array():
    signal, issues = gen(s.SquareSpec(1.0, 1.0, 50.0, 0.5), 2.0)
    assert issues == []
    assert set(np.unique(signal.values)) == {1.5, -0.5}
    bad, issues = gen(s.SquareSpec(1.0, 1.0, 50.0, 0.5), 2.0, max_value=1.2)
    assert bad is None
    assert lines(issues) == ["v: generated maximum 1.50 exceeds max_value 1.20 by 0.30"]


@pytest.mark.parametrize(
    ("texts", "expected"),
    [
        (
            {"amplitude": "1", "frequency": "1", "duty": "100"},
            "Duty cycle: must be greater than 0 and less than 100 %, got 100",
        ),
        (
            {"amplitude": "1", "frequency": "1", "duty": "0"},
            "Duty cycle: must be greater than 0 and less than 100 %, got 0",
        ),
        (
            {"amplitude": "1", "frequency": "500", "duty": "50"},
            "Frequency: 500 Hz is not below the Nyquist frequency 500 Hz",
        ),
        (
            {"amplitude": "0", "frequency": "1", "duty": "50"},
            "Amplitude: must be a finite number greater than 0",
        ),
        (
            {"amplitude": "1", "frequency": "1", "duty": "50", "offset": "nan"},
            "Offset: must be a finite number",
        ),
    ],
)
def test_square_rejections(texts, expected):
    spec, issues = s.build_spec("square", texts, None)
    if spec is not None:
        signal, issues = gen(spec, 2.0)
        assert signal is None
    assert expected in lines(issues)


def test_square_describe_and_tooltip():
    assert s.describe(s.SquareSpec(1, 2, 50, 0), "N") == "Square 2 Hz 50% · amp 1 N"
    assert (
        s.describe(s.SquareSpec(1, 2, 50, -0.5), "N")
        == "Square 2 Hz 50% · amp 1 N · offset −0.5 N"
    )
    signal, _ = gen(s.SquareSpec(1.0, 2.0, 50.0), 2.0)
    assert s.format_profile_tooltip(signal.provenance) == "Square"
    assert signal.provenance["seed"] is None
    assert signal.provenance["params"] == {
        "frequency_hz": 2.0,
        "duty_percent": 50.0,
        "offset": 0.0,
    }


def test_square_registered():
    assert s.SIGNAL_KINDS["square"] == "Square"
    assert s.SquareSpec.kind == "square"
