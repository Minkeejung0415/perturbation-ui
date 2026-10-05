"""GEN-02..04: MVS spectral bins and syncMS pulse synthesis."""

import math

import numpy as np

from perturbation_ui.backend.generator import signals, validation


def _generate(spec, rate=100, duration=2):
    result, issues = signals.generate(spec, rate, duration, variable="force_x", unit="N")
    assert not issues
    assert result is not None
    return result


def test_parse_frequency_list():
    assert validation.parse_frequency_list("0.5, 1.0, 2.0") == ((0.5, 1.0, 2.0), [])


def test_frequency_list_empty():
    assert validation.parse_frequency_list("")[1][0].format_line() == "Frequencies: enter at least one frequency"


def test_frequency_list_bad_token():
    assert validation.parse_frequency_list("1, abc, 2")[1][0].format_line() == 'Frequencies: "abc" is not a number'


def test_frequency_list_empty_entry():
    assert validation.parse_frequency_list("1,,2")[1][0].format_line() == "Frequencies: entry 2 is empty"


def test_mvs_off_bin():
    lines = [i.format_line() for i in validation.validate_mvs((3.3,), 1, 1000, 2)]
    assert lines == ["Frequencies: 3.3 Hz is not a multiple of 0.5 Hz (1 / duration)"]


def test_mvs_nyquist():
    assert "Nyquist" in validation.validate_mvs((500,), 1, 1000, 2)[0].format_line()


def test_mvs_duplicate_bin():
    assert validation.validate_mvs((1.0, 1), 1, 100, 2)[0].format_line() == "Frequencies: 1 Hz is listed twice"


def test_mvs_spectral_support():
    values = _generate(signals.MvsSpec((0.5, 1, 2.5), 1, seed=3, candidates=20)).values
    spectrum = np.abs(np.fft.rfft(values))
    other = np.delete(spectrum, [1, 2, 5])
    assert np.max(other) < np.max(spectrum) * 1e-9


def test_mvs_crest_winner_and_roll():
    rng = np.random.default_rng(3)
    half = np.zeros((20, 101), dtype=complex)
    half[:, [1, 2, 5]] = np.exp(2j * np.pi * rng.random((20, 3)))
    candidates = np.fft.irfft(half, n=200, axis=1)
    crest = np.max(np.abs(candidates), axis=1) / np.std(candidates, axis=1, ddof=1)
    expected = np.roll(candidates[np.argmin(crest)], -1)
    expected = signals.scale_amplitude(expected, "peak", 1)
    assert np.allclose(_generate(signals.MvsSpec((0.5, 1, 2.5), 1, seed=3, candidates=20)).values, expected, atol=1e-12)


def test_mvs_seed_reproducible():
    spec = signals.MvsSpec((0.5, 1), 1, seed=3, candidates=10)
    assert np.array_equal(_generate(spec).values, _generate(spec).values)


def test_mvs_seed_recorded_and_frequencies_preserved():
    result = _generate(signals.MvsSpec((0.5, 1), 1, seed=None, candidates=3))
    assert isinstance(result.provenance["seed"], int)
    assert result.provenance["params"]["frequencies_hz"] == [0.5, 1]


def test_mvs_describe():
    assert signals.describe(signals.MvsSpec((0.5, 1, 2), 1), "N") == "MVS 3 freqs 0.5–2 Hz · peak 1 N"


def test_syncms_length_and_pulses():
    values = _generate(signals.SyncMsSpec(2, 3, seed=5), duration=10).values
    assert len(values) == 1000
    assert np.all(values[:200] == 3)
    assert np.all(values[-200:] == 3)


def test_syncms_middle_matches_reference():
    rng = np.random.default_rng(5)
    f = rng.uniform(0.01, 0.5, 1000)
    a = rng.uniform(-1, 1, 1000)
    phase = rng.uniform(0, math.pi, 1000)
    t = (np.arange(600) + 1) / 100
    expected = np.sum(a[:, None] * np.sin(2 * np.pi * f[:, None] * t + phase[:, None]), axis=0)
    expected /= np.max(np.abs(expected))
    actual = _generate(signals.SyncMsSpec(2, 1, seed=5), duration=10).values[200:800]
    assert np.allclose(actual, expected, atol=1e-12, rtol=0)


def test_syncms_rms():
    values = _generate(signals.SyncMsSpec(2, 0.5, "rms", 5), duration=10).values
    np.testing.assert_allclose(math.sqrt(float(np.mean(values * values))), 0.5, rtol=1e-12)


def test_syncms_rejects_duration():
    assert "must be longer" in validation.validate_syncms(2, 1000, 2)[0].format_line()


def test_syncms_rejects_fractional_pulse():
    assert "1.5 samples" in validation.validate_syncms(0.0015, 1000, 10)[0].format_line()


def test_syncms_rejects_zero_pulse():
    assert validation.validate_syncms(0, 100, 10)[0].format_line() == "Sync pulse: must be a finite number greater than 0"


def test_syncms_seed_reproducible():
    spec = signals.SyncMsSpec(2, 1, seed=5)
    assert np.array_equal(_generate(spec, duration=10).values, _generate(spec, duration=10).values)
