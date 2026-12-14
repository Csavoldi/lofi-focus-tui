"""Unit tests for the audio meter DSP pipeline (visualizer upgrade brief B.3).

Covers the 4096-point FFT, interpolated narrow low-frequency bands, the
one-pole lowpass trigger pre-filter with steepest-crossing selection, the
bounded soft AGC, and the stereo payload fields (rms_l/rms_r, peak_l/peak_r,
corr, wave_r) forwarded through PlaybackManager. The vectorized lowpass and
steepest-crossing kernels are pinned against explicit scalar reference
recurrences (impulse/step/sine, empty, no-crossing, tie-break, crackle), and
the meter payload is verified to be backend-transparent.
"""

from __future__ import annotations

import inspect
import math

import numpy as np
import pytest

from lofi_focus_tui.audio.playback import PlaybackManager
from lofi_focus_tui.audio.player import (
    _AGC_MAX_GAIN,
    _AGC_MIN_GAIN,
    _SCOPE_FILTER_ALPHA,
    NullPlayer,
    _one_pole_lowpass,
    _soft_agc_gain,
    _steepest_rising_crossing,
    _stereo_correlation,
    compute_audio_meter,
    inactive_meter,
)
from lofi_focus_tui.generation.base import GenerationResult

SR = 44100

METER_KEYS = {
    "active",
    "bands",
    "wave",
    "wave_r",
    "rms",
    "peak",
    "rms_l",
    "rms_r",
    "peak_l",
    "peak_r",
    "corr",
}


def sine(freq: float, seconds: float, *, sr: int = SR, amp: float = 0.5) -> np.ndarray:
    t = np.arange(int(seconds * sr)) / sr
    return (amp * np.sin(2.0 * math.pi * freq * t)).astype(np.float32)


def _numbers(payload: dict[str, object], key: str) -> list[float]:
    """Return a meter payload's numeric-list field, asserting its shape."""
    value = payload[key]
    assert isinstance(value, list)
    return [float(item) for item in value]


def _scalar(payload: dict[str, object], key: str) -> float:
    """Return a meter payload's numeric-scalar field, asserting its type."""
    value = payload[key]
    assert isinstance(value, (int, float))
    return float(value)


# --- contract ------------------------------------------------------------------


def test_fft_size_default_is_4096():
    parameters = inspect.signature(compute_audio_meter).parameters
    assert parameters["fft_size"].default == 4096


def test_inactive_meter_carries_full_contract():
    payload = inactive_meter()
    assert set(payload) == METER_KEYS
    assert payload["active"] is False
    assert _scalar(payload, "corr") == 1.0
    assert compute_audio_meter(None, SR, 0) == payload


def test_active_meter_keeps_legacy_keys_and_adds_stereo_fields():
    audio = sine(220.0, 0.5)
    meter = compute_audio_meter(audio, SR, len(audio), bands=16, wave_points=32)
    assert set(meter) == METER_KEYS
    assert meter["active"] is True
    assert len(_numbers(meter, "bands")) == 16
    assert len(_numbers(meter, "wave")) == 32
    assert len(_numbers(meter, "wave_r")) == 32
    # Mono payload: the right trace mirrors the mono trace, correlation is 1.0.
    assert _numbers(meter, "wave_r") == _numbers(meter, "wave")
    assert _scalar(meter, "rms_l") == _scalar(meter, "rms") == _scalar(meter, "rms_r")
    assert _scalar(meter, "peak_l") == _scalar(meter, "peak") == _scalar(meter, "peak_r")
    assert _scalar(meter, "corr") == 1.0


# --- spectrum bands --------------------------------------------------------------


def test_narrow_low_bass_bands_separate_via_interpolation():
    # 46 Hz sits between the centers of the first two log bands. At
    # 44.1 kHz / 4096-point FFT those bands span less than one bin each, so
    # integer bin mapping would collapse them onto identical values; the
    # interpolated centers keep them distinct, and band 1 (whose center is
    # closest to 46 Hz) reads highest.
    audio = sine(46.0, 0.5, amp=0.4)
    meter = compute_audio_meter(audio, SR, len(audio), bands=32, wave_points=64)
    bands = _numbers(meter, "bands")
    assert bands[0] != bands[1]
    assert bands[1] > bands[0]
    assert bands[1] == max(bands[:3])


def test_wide_bands_still_track_their_tone():
    # A 2 kHz tone spans many bins per band in the upper-middle of the log
    # layout; its energy must peak there and leave the bass bands quiet.
    audio = sine(2000.0, 0.5, amp=0.5)
    meter = compute_audio_meter(audio, SR, len(audio), bands=32, wave_points=64)
    bands = _numbers(meter, "bands")
    peak_index = max(range(len(bands)), key=bands.__getitem__)
    assert 18 <= peak_index <= 26
    assert bands[0] < 0.5


# --- oscilloscope trigger ---------------------------------------------------------


def test_one_pole_lowpass_smooths_crackle_and_preserves_dc():
    clean = sine(60.0, 0.05, amp=0.5)
    crackle = clean.copy()
    crackle[10] += 5.0  # impulse far outside the signal's range
    filtered = _one_pole_lowpass(crackle)
    assert float(np.max(np.abs(filtered))) < 1.0  # impulse smoothed away
    constant = np.full(16, 0.3, dtype=np.float32)
    assert np.allclose(_one_pole_lowpass(constant), 0.3)
    assert _one_pole_lowpass(np.empty(0, dtype=np.float32)).size == 0


def test_steepest_rising_crossing_rejects_shallow_jitter():
    signal = np.array([-1.0, -0.5, 0.2, 0.5, -0.3, -0.6, 0.9, 0.4], dtype=np.float32)
    # Rising crossings at k=2 (slope 0.7) and k=6 (slope 1.5): steepest wins.
    assert _steepest_rising_crossing(signal, len(signal)) == 6
    falling_only = np.array([0.5, 0.2, -0.1, -0.4], dtype=np.float32)
    assert _steepest_rising_crossing(falling_only, len(falling_only)) == 0


# --- vectorization equivalence (numerical ground truth) -----------------------------


def _reference_lowpass(samples: np.ndarray, alpha: float) -> np.ndarray:
    """Explicit scalar one-pole recurrence: the numerical ground truth."""
    out = np.empty(samples.size, dtype=np.float64)
    prev = float(samples[0])
    out[0] = prev
    for index in range(1, samples.size):
        prev += alpha * (float(samples[index]) - prev)
        out[index] = prev
    return out


def _reference_crossing(filtered: np.ndarray, search_limit: int) -> int:
    """Original scalar steepest-crossing scan: the numerical ground truth."""
    best_k = 0
    best_slope: float | None = None
    for k in range(1, max(1, int(search_limit))):
        if filtered[k - 1] <= 0.0 < filtered[k]:
            slope = float(filtered[k]) - float(filtered[k - 1])
            if best_slope is None or slope > best_slope:
                best_k = k
                best_slope = slope
    return best_k


@pytest.mark.parametrize("use_scipy", [True, False])
def test_one_pole_lowpass_matches_scalar_recurrence(use_scipy, monkeypatch):
    # Exercise both kernels: the scipy lfilter path and the pure-NumPy
    # recurrence fallback, each against the explicit scalar reference.
    if not use_scipy:
        monkeypatch.setattr("lofi_focus_tui.audio.player._scipy_lfilter", None)
    rng = np.random.default_rng(1234)
    impulse = np.zeros(128, dtype=np.float32)
    impulse[0] = 1.0
    delayed = np.zeros(128, dtype=np.float32)
    delayed[40] = -1.0
    step = np.ones(96, dtype=np.float32)
    t = np.arange(200) / SR
    tone = (0.5 * np.sin(2.0 * math.pi * 220.0 * t)).astype(np.float32)
    noise = rng.uniform(-1.0, 1.0, 256).astype(np.float32)
    inputs = (
        ("impulse", impulse),
        ("delayed-impulse", delayed),
        ("step", step),
        ("tone", tone),
        ("noise", noise),
    )
    for alpha in (_SCOPE_FILTER_ALPHA, 0.5):
        for name, x in inputs:
            got = _one_pole_lowpass(x, alpha)
            want = _reference_lowpass(x, alpha)
            diff = float(np.max(np.abs(got.astype(np.float64) - want)))
            assert diff < 1e-5, f"{name} alpha={alpha}: max abs diff {diff:.3e}"
            # The zi seeding convention pins y[0] == x[0].
            assert float(got[0]) == pytest.approx(float(x[0]), abs=1e-6)


def test_one_pole_lowpass_empty_stays_empty():
    out = _one_pole_lowpass(np.empty(0, dtype=np.float32))
    assert out.size == 0
    assert out.dtype == np.float32


def test_steepest_rising_crossing_matches_scalar_scan():
    # Randomized equivalence against the original scalar loop over many
    # window sizes and search limits.
    rng = np.random.default_rng(99)
    for _ in range(300):
        n = int(rng.integers(2, 220))
        x = rng.uniform(-1.0, 1.0, n).astype(np.float32)
        limit = int(rng.integers(1, n + 1))
        assert _steepest_rising_crossing(x, limit) == _reference_crossing(x, limit)


def test_steepest_rising_crossing_edge_cases():
    # Empty and single-sample windows report no crossing.
    assert _steepest_rising_crossing(np.empty(0, dtype=np.float32), 10) == 0
    assert _steepest_rising_crossing(np.array([0.5], dtype=np.float32), 5) == 0
    # No rising edge anywhere.
    falling = np.array([-1.0, -0.5, -0.2], dtype=np.float32)
    assert _steepest_rising_crossing(falling, len(falling)) == 0
    # Degenerate search limits collapse to "no crossing".
    sig = np.array([-1.0, 1.0, -1.0, 1.0], dtype=np.float32)
    assert _steepest_rising_crossing(sig, 0) == 0
    assert _steepest_rising_crossing(sig, 1) == 0
    assert _steepest_rising_crossing(sig, -5) == 0
    # A tie on the maximal slope keeps the first crossing.
    tie = np.array([-1.0, -0.5, 0.5, -0.5, 0.5], dtype=np.float32)
    assert _steepest_rising_crossing(tie, len(tie)) == 2
    # A search limit beyond the window is clamped to the window size.
    assert _steepest_rising_crossing(sig, 99) == _steepest_rising_crossing(sig, len(sig))


def test_steepest_rising_crossing_rejects_crackle_impulse():
    # A tiny single-sample blip near the window start yields a shallow rising
    # crossing; the waveform's genuine steep crossing later in the window wins.
    x = np.array([-0.2, -0.1, 0.0, 0.01, -0.05, -0.1, 0.8, 0.3], dtype=np.float32)
    assert _steepest_rising_crossing(x, len(x)) == 6


def test_meter_payload_identical_across_filter_backends(monkeypatch):
    # The lowpass only feeds the integer trigger index, so the scipy and
    # scalar-recurrence backends must yield a bit-identical meter payload.
    tone = sine(220.0, 0.5, amp=0.6)
    audio = np.stack([tone, tone * 0.4], axis=1)
    active = compute_audio_meter(audio, SR, len(tone), bands=16, wave_points=32)
    monkeypatch.setattr("lofi_focus_tui.audio.player._scipy_lfilter", None)
    fallback = compute_audio_meter(audio, SR, len(tone), bands=16, wave_points=32)
    assert active == fallback


# --- soft AGC -----------------------------------------------------------------------


def test_soft_agc_gain_is_bounded_and_monotonic():
    assert _soft_agc_gain(0.0) == _AGC_MIN_GAIN  # silence: no boost
    assert _soft_agc_gain(1.0) == _AGC_MIN_GAIN  # mastered: unity gain
    assert _soft_agc_gain(0.05) == _AGC_MAX_GAIN  # quiet ambient: full boost
    peaks = np.linspace(0.02, 1.0, 60)
    gains = [_soft_agc_gain(float(p)) for p in peaks]
    assert all(_AGC_MIN_GAIN <= g <= _AGC_MAX_GAIN for g in gains)
    assert all(later <= earlier for earlier, later in zip(gains, gains[1:]))


def test_agc_keeps_quiet_tracks_expressive_and_mastered_clean():
    quiet = compute_audio_meter(
        sine(50.0, 0.5, amp=0.02), SR, SR // 2, bands=16, wave_points=64
    )
    mastered = compute_audio_meter(
        sine(50.0, 0.5, amp=0.9), SR, SR // 2, bands=16, wave_points=64
    )
    quiet_peak = max(abs(w) for w in _numbers(quiet, "wave"))
    mastered_peak = max(abs(w) for w in _numbers(mastered, "wave"))
    assert quiet_peak > 0.05  # boosted ~4x above the 0.02 input peak
    assert 0.8 <= mastered_peak <= 0.95  # unity gain, no clipping flattening
    assert all(-1.0 <= w <= 1.0 for w in _numbers(mastered, "wave"))
    assert sum(1 for w in _numbers(mastered, "wave") if abs(w) >= 0.999) == 0


# --- stereo fields --------------------------------------------------------------------


def test_stereo_correlation_clamped_and_silent_is_one():
    left = np.array([1.0, -1.0, 1.0, -1.0], dtype=np.float32)
    assert _stereo_correlation(left, left * 0.5) == pytest.approx(1.0)
    assert _stereo_correlation(left, -left) == pytest.approx(-1.0)
    silence = np.zeros(8, dtype=np.float32)
    assert _stereo_correlation(silence, silence) == 1.0
    assert _stereo_correlation(left[:1], left[:1]) == 1.0  # too short to correlate


def test_stereo_payload_reports_channels():
    t = np.arange(int(0.5 * SR)) / SR
    left = (0.8 * np.sin(2.0 * math.pi * 220 * t)).astype(np.float32)
    right = (0.3 * np.sin(2.0 * math.pi * 330 * t + 0.7)).astype(np.float32)
    audio = np.stack([left, right], axis=1)
    meter = compute_audio_meter(audio, SR, len(left), bands=16, wave_points=64)
    assert meter["active"] is True
    assert _scalar(meter, "peak_l") == pytest.approx(0.8, abs=0.01)
    assert _scalar(meter, "peak_r") == pytest.approx(0.3, abs=0.01)
    assert _scalar(meter, "rms_l") > _scalar(meter, "rms_r")
    assert -1.0 <= _scalar(meter, "corr") <= 1.0
    assert len(_numbers(meter, "wave_r")) == 64
    assert _numbers(meter, "wave_r") != _numbers(meter, "wave")  # decorrelated


def test_stereo_anti_phase_reports_negative_correlation():
    tone = sine(220.0, 0.5, amp=0.6)
    audio = np.stack([tone, -tone], axis=1)
    meter = compute_audio_meter(audio, SR, len(tone), bands=16, wave_points=64)
    assert _scalar(meter, "corr") == pytest.approx(-1.0, abs=0.01)
    assert _numbers(meter, "wave_r") != _numbers(meter, "wave")


# --- PlaybackManager wiring + format fields (brief A.3) --------------------------------


def test_playback_manager_forwards_stereo_meter():
    tone = sine(220.0, 0.5, amp=0.6)
    result = GenerationResult(
        audio=np.stack([tone, tone * 0.4], axis=1),
        sample_rate=SR,
        duration_seconds=0.5,
        metadata={},
    )
    manager = PlaybackManager(player=NullPlayer(), volume=1.0)
    manager.load(result)
    meter = manager.meter(bands=16, wave_points=32)
    assert meter["active"] is True
    assert _scalar(meter, "peak_l") == pytest.approx(0.6, abs=0.01)
    assert _scalar(meter, "peak_r") == pytest.approx(0.24, abs=0.01)
    assert _scalar(meter, "corr") == pytest.approx(1.0, abs=0.01)  # R scaled copy
    assert len(_numbers(meter, "wave_r")) == 32
    assert manager.sample_rate == SR
    assert manager.channels == 2


def test_playback_manager_exposes_format_and_clears_on_stop():
    tone = sine(220.0, 0.25, amp=0.5)
    manager = PlaybackManager(player=NullPlayer())
    assert manager.sample_rate is None
    assert manager.channels is None
    manager.load(
        GenerationResult(
            audio=tone, sample_rate=SR, duration_seconds=0.25, metadata={}
        )
    )
    assert manager.sample_rate == SR
    assert manager.channels == 1  # mono source
    manager.stop()
    assert manager.sample_rate is None
    assert manager.channels is None
