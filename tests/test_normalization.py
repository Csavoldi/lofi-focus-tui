import math

import numpy as np
import pytest

from lofi_focus_tui.audio.normalization import (
    apply_fade,
    apply_master,
    apply_tpdf_dither,
    apply_true_peak_limiter,
    crossfade,
    ensure_stereo,
    is_clipped,
    is_silent,
    master_audio,
    measure_integrated_lufs,
    measure_true_peak_db,
    peak,
    rms,
    trim_edge_silence,
)


def test_rms_and_peak_handle_empty_and_non_empty_audio():
    assert rms(np.array([], dtype=np.float32)) == 0.0
    assert peak(np.array([], dtype=np.float32)) == 0.0

    audio = np.array([-0.5, 0.25, 0.5], dtype=np.float32)

    assert rms(audio) == np.float32(np.sqrt(0.1875))
    assert peak(audio) == 0.5


def test_silence_and_clipping_detection():
    assert is_silent(np.zeros(100, dtype=np.float32)) is True
    assert is_silent(np.full(100, 0.01, dtype=np.float32)) is False

    assert is_clipped(np.array([0.0, 0.25, -0.98], dtype=np.float32), threshold=0.99) is False
    assert is_clipped(np.array([0.0, 0.25, -0.995], dtype=np.float32), threshold=0.99) is True


def test_apply_fade_shapes_audio_edges_without_changing_length():
    audio = np.ones(10, dtype=np.float32)

    faded = apply_fade(audio, sample_rate=10, fade_seconds=0.2)

    assert faded.shape == audio.shape
    assert faded[0] == 0.0
    assert faded[1] == 0.5
    assert faded[2] == 1.0
    assert faded[-2] == 0.5
    assert faded[-1] == 0.0


def test_crossfade_overlaps_audio_by_requested_duration():
    left = np.ones(6, dtype=np.float32)
    right = np.zeros(6, dtype=np.float32)

    mixed = crossfade(left, right, sample_rate=10, seconds=0.2)

    assert mixed.shape == (10,)
    np.testing.assert_allclose(mixed[:4], np.ones(4, dtype=np.float32))
    expected_overlap = np.array([1.0, np.cos(np.pi / 4.0)], dtype=np.float32)
    np.testing.assert_allclose(mixed[4:6], expected_overlap, atol=1e-6)
    np.testing.assert_allclose(mixed[6:], np.zeros(4, dtype=np.float32))


def test_crossfade_preserves_equal_power_energy_without_dip():
    sample_rate = 48000
    seconds = 1.0
    rng = np.random.default_rng(42)
    left = (rng.standard_normal((sample_rate * 2, 2)) * 0.2).astype(np.float32)
    right = (rng.standard_normal((sample_rate * 2, 2)) * 0.2).astype(np.float32)

    mixed = crossfade(left, right, sample_rate=sample_rate, seconds=seconds)

    assert mixed.shape == (sample_rate * 3, 2)
    fade_region = mixed[sample_rate : sample_rate * 2]
    # Uncorrelated equal-RMS signals keep constant power across an equal-power
    # fade (whereas linear crossfades dip by ~3 dB at the midpoint).
    mid_start = sample_rate // 4
    mid_end = (3 * sample_rate) // 4
    mid_rms = rms(fade_region[mid_start:mid_end])
    ref_rms = 0.5 * (rms(left) + rms(right))
    assert mid_rms == pytest.approx(ref_rms, rel=0.05)


def test_ensure_stereo_upmixes_2d_mono_without_collapsing_stereo():
    mono_2d = np.array([[0.1], [-0.2], [0.3]], dtype=np.float32)

    stereo = ensure_stereo(mono_2d)

    assert stereo.shape == (3, 2)
    np.testing.assert_allclose(stereo[:, 0], mono_2d[:, 0])
    np.testing.assert_allclose(stereo[:, 1], mono_2d[:, 0])


def test_ensure_stereo_duplicates_mono_into_two_identical_channels():
    mono = np.array([0.0, 0.25, -0.5], dtype=np.float32)

    stereo = ensure_stereo(mono)

    assert stereo.shape == (3, 2)
    np.testing.assert_allclose(stereo[:, 0], mono)
    np.testing.assert_allclose(stereo[:, 1], mono)


def test_ensure_stereo_passes_stereo_through_unchanged():
    stereo = np.stack([np.ones(4, dtype=np.float32), np.zeros(4, dtype=np.float32)], axis=1)

    result = ensure_stereo(stereo)

    np.testing.assert_array_equal(result, stereo)


def test_trim_edge_silence_cuts_trailing_fade():
    # 1.8s of tone, then 0.2s of near-silence at 100 Hz sample rate (within
    # the 15% trim cap).
    sr = 100
    tone = np.full(int(1.8 * sr), 0.3, dtype=np.float32)
    quiet = np.full(int(0.2 * sr), 1e-5, dtype=np.float32)
    chunk = np.concatenate([tone, quiet])

    trimmed = trim_edge_silence(chunk, sr, edge="end")

    assert len(trimmed) == int(1.8 * sr)
    np.testing.assert_allclose(trimmed, tone)


def test_trim_edge_silence_cuts_leading_fade_but_keeps_loud_tail():
    sr = 100
    quiet = np.full(int(0.2 * sr), 1e-5, dtype=np.float32)
    tone = np.full(int(1.8 * sr), 0.3, dtype=np.float32)
    chunk = np.concatenate([quiet, tone])

    trimmed = trim_edge_silence(chunk, sr, edge="start")

    assert len(trimmed) == int(1.8 * sr)
    np.testing.assert_allclose(trimmed, tone)


def test_trim_edge_silence_leaves_energetic_and_fully_silent_audio_alone():
    sr = 100
    loud = np.full(2 * sr, 0.3, dtype=np.float32)
    np.testing.assert_array_equal(trim_edge_silence(loud, sr, edge="end"), loud)

    silent = np.zeros(2 * sr, dtype=np.float32)
    np.testing.assert_array_equal(trim_edge_silence(silent, sr, edge="end"), silent)


def test_trim_edge_silence_is_bounded_and_stereo_aware():
    sr = 100
    # Mostly quiet chunk: trimming must stop at the 15% cap, not eat the tone.
    quiet = np.full(int(8.5 * sr), 1e-5, dtype=np.float32)
    tone = np.full(int(1.5 * sr), 0.3, dtype=np.float32)
    chunk = np.stack([np.concatenate([quiet, tone])] * 2, axis=1)

    trimmed = trim_edge_silence(chunk, sr, edge="start")

    max_trim = int((len(quiet) + len(tone)) * 0.15)
    assert trimmed.shape == (int(10 * sr) - max_trim, 2)


@pytest.mark.parametrize("sample_rate", [48000, 44100])
def test_measure_integrated_lufs_matches_bs1770_1khz_stereo_anchor(sample_rate):
    # ITU-R BS.1770-4 anchor: 1 kHz stereo sine at -20 dBFS peak (A = 0.1)
    # measures -20.0 LUFS (±0.1 LU).
    t = np.arange(sample_rate * 2, dtype=np.float64) / sample_rate
    sine = (0.1 * np.sin(2.0 * math.pi * 1000.0 * t)).astype(np.float32)
    stereo = np.stack([sine, sine], axis=1)

    measured = measure_integrated_lufs(stereo, sample_rate)

    assert measured == pytest.approx(-20.0, abs=0.1)


def test_measure_integrated_lufs_handles_silence_short_and_non_finite():
    assert math.isinf(measure_integrated_lufs(np.zeros((48000, 2), dtype=np.float32), 48000))
    assert math.isinf(measure_integrated_lufs(np.ones(10, dtype=np.float32) * 0.5, 48000))
    bad = np.array([0.1, np.nan, 0.2], dtype=np.float32)
    assert math.isinf(measure_integrated_lufs(bad, 48000))


def test_measure_true_peak_detects_intersample_peak():
    # fs/4 sine shifted by pi/4 has sample peak 0.7071 (-3.01 dBFS) but true
    # inter-sample peak 1.0 (0.0 dBTP). Fade the edges so the test signal is
    # band-limited rather than starting with a step discontinuity.
    idx = np.arange(4800, dtype=np.float64)
    signal = np.sin(2.0 * math.pi * 0.25 * idx + math.pi / 4.0).astype(np.float32)
    signal = apply_fade(signal, sample_rate=48000, fade_seconds=0.005)

    assert peak(signal) < 0.72
    assert measure_true_peak_db(signal, sample_rate=48000) == pytest.approx(0.0, abs=0.1)


def test_true_peak_limiter_enforces_ceiling_on_hot_stereo_input():
    sample_rate = 48000
    t = np.arange(sample_rate * 2, dtype=np.float64) / sample_rate
    left = (2.0 * np.sin(2.0 * math.pi * 440.0 * t)).astype(np.float32)
    right = (1.5 * np.sin(2.0 * math.pi * 660.0 * t)).astype(np.float32)
    hot = np.stack([left, right], axis=1)

    limited, reduction_db = apply_true_peak_limiter(
        hot, sample_rate=sample_rate, ceiling_dbtp=-1.0
    )

    assert limited.shape == hot.shape
    assert reduction_db > 5.0
    assert measure_true_peak_db(limited, sample_rate) <= -1.0 + 1e-3
    # Stereo-linked limiting preserves channel amplitude ratio.
    assert rms(limited[:, 0]) / rms(limited[:, 1]) == pytest.approx(
        rms(hot[:, 0]) / rms(hot[:, 1]), rel=0.02
    )


def test_master_audio_hits_target_lufs_and_true_peak_preserving_stereo():
    sample_rate = 48000
    t = np.arange(sample_rate * 2, dtype=np.float64) / sample_rate
    # Quiet uncorrelated stereo pair (different frequencies per channel).
    left = (0.05 * np.sin(2.0 * math.pi * 440.0 * t)).astype(np.float32)
    right = (0.05 * np.sin(2.0 * math.pi * 554.37 * t)).astype(np.float32)
    stereo = np.stack([left, right], axis=1)

    mastered = master_audio(
        stereo,
        sample_rate=sample_rate,
        target_lufs=-14.0,
        true_peak_db=-1.0,
        dither_bits=24,
        dither_seed=123,
    )

    assert mastered.shape == stereo.shape
    assert mastered.dtype == np.float32
    assert measure_integrated_lufs(mastered, sample_rate) == pytest.approx(-14.0, abs=0.2)
    assert measure_true_peak_db(mastered, sample_rate) <= -1.0
    # Channels remain independent (not collapsed to mono).
    corr = float(np.corrcoef(mastered[:, 0], mastered[:, 1])[0, 1])
    assert abs(corr) < 0.05


def test_apply_master_guards_nan_and_bounds_gain():
    sample_rate = 48000
    nan_audio = np.ones((sample_rate, 2), dtype=np.float32) * 0.1
    nan_audio[100, 0] = np.nan

    out, metrics = apply_master(nan_audio, sample_rate)
    assert metrics.bypassed is True
    assert metrics.warning is not None
    assert np.isnan(out[100, 0])

    # Very quiet signal (~-56 LUFS) should respect the +24 dB safety gain cap.
    t = np.arange(sample_rate * 2, dtype=np.float64) / sample_rate
    quiet = np.stack(
        [
            (0.0015 * np.sin(2.0 * math.pi * 1000.0 * t)).astype(np.float32),
            (0.0015 * np.sin(2.0 * math.pi * 1000.0 * t)).astype(np.float32),
        ],
        axis=1,
    )
    _, capped_metrics = apply_master(quiet, sample_rate, target_lufs=-14.0)
    assert capped_metrics.bypassed is False
    assert capped_metrics.gain_db == pytest.approx(24.0, abs=1e-3)


def test_apply_tpdf_dither_is_bounded_zero_mean_and_deterministic():
    audio = np.zeros((10000, 2), dtype=np.float32)

    d1 = apply_tpdf_dither(audio, bit_depth=24, seed=7)
    d2 = apply_tpdf_dither(audio, bit_depth=24, seed=7)

    np.testing.assert_array_equal(d1, d2)
    lsb = 1.0 / float(1 << 23)
    assert float(np.max(np.abs(d1))) <= lsb + 1e-9
    assert abs(float(np.mean(d1))) < lsb * 0.05
    assert is_silent(d1) is True


def test_true_peak_envelope_block_processing_matches_full_array(monkeypatch):
    import lofi_focus_tui.audio.normalization as norm_mod

    rng = np.random.default_rng(123)
    t = np.arange(5000, dtype=np.float64) / 48000.0
    sine = np.sin(2.0 * math.pi * 12000.0 * t).astype(np.float32)[:, None]
    samples = np.concatenate([sine * 0.7, -sine * 0.5], axis=1) + (
        0.15 * rng.standard_normal((5000, 2)).astype(np.float32)
    )

    ref = norm_mod._true_peak_envelope(samples)
    monkeypatch.setattr(norm_mod, "_BLOCK_FRAMES", 1024)
    blocked = norm_mod._true_peak_envelope(samples)

    assert blocked.shape == ref.shape
    assert np.allclose(blocked, ref, atol=1e-6)


def test_apply_tpdf_dither_across_blocks_is_deterministic_and_bounded(monkeypatch):
    import lofi_focus_tui.audio.normalization as norm_mod

    monkeypatch.setattr(norm_mod, "_BLOCK_FRAMES", 1024)
    audio = np.linspace(-1.0, 1.0, 5000 * 2, dtype=np.float32).reshape(5000, 2)

    d1 = apply_tpdf_dither(audio, bit_depth=24, seed=42)
    d2 = apply_tpdf_dither(audio, bit_depth=24, seed=42)

    np.testing.assert_array_equal(d1, d2)
    lsb = 1.0 / float(1 << 23)
    assert d1.dtype == np.float32
    assert float(np.min(d1)) >= -1.0
    assert float(np.max(d1)) <= 1.0 - lsb + 1e-9
