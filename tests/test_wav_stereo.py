import io
import math
import wave

import numpy as np
import pytest
import soundfile as sf

from lofi_focus_tui.audio.normalization import (
    measure_integrated_lufs,
    measure_true_peak_db,
)
from lofi_focus_tui.audio.output import OutputManager, write_wav24
from lofi_focus_tui.audio.wav import read_wav_bytes, read_wav_file
from lofi_focus_tui.generation.base import GenerationResult


def _make_stereo_pair(sample_rate: int = 48000, seconds: float = 1.0) -> np.ndarray:
    t = np.arange(int(sample_rate * seconds), dtype=np.float64) / sample_rate
    left = (0.25 * np.sin(2.0 * math.pi * 330.0 * t)).astype(np.float32)
    right = (0.25 * np.sin(2.0 * math.pi * 495.0 * t)).astype(np.float32)
    return np.stack([left, right], axis=1)


@pytest.mark.parametrize("subtype", ["PCM_16", "PCM_24", "PCM_32", "FLOAT"])
def test_read_wav_bytes_preserves_true_stereo_across_encodings(subtype):
    stereo = _make_stereo_pair(sample_rate=48000, seconds=0.05)
    buf = io.BytesIO()
    sf.write(buf, stereo, 48000, format="WAV", subtype=subtype)

    decoded, sample_rate = read_wav_bytes(buf.getvalue())

    assert sample_rate == 48000
    assert decoded.dtype == np.float32
    assert decoded.shape == stereo.shape
    atol = 1e-3 if subtype == "PCM_16" else 1e-5
    np.testing.assert_allclose(decoded, stereo, atol=atol)
    # Left and right channels must remain distinct (not downmixed to mono).
    assert not np.allclose(decoded[:, 0], decoded[:, 1])


@pytest.mark.parametrize("subtype", ["PCM_16", "PCM_24", "FLOAT"])
def test_read_wav_file_preserves_mono_as_1d_and_stereo_as_2d(tmp_path, subtype):
    stereo = _make_stereo_pair(sample_rate=44100, seconds=0.05)
    mono = stereo[:, 0]

    mono_path = tmp_path / f"mono_{subtype}.wav"
    stereo_path = tmp_path / f"stereo_{subtype}.wav"
    sf.write(str(mono_path), mono, 44100, format="WAV", subtype=subtype)
    sf.write(str(stereo_path), stereo, 44100, format="WAV", subtype=subtype)

    decoded_mono, sr_mono = read_wav_file(mono_path)
    decoded_stereo, sr_stereo = read_wav_file(stereo_path)

    assert sr_mono == 44100
    assert decoded_mono.shape == mono.shape
    assert decoded_mono.ndim == 1

    assert sr_stereo == 44100
    assert decoded_stereo.shape == stereo.shape
    assert decoded_stereo.ndim == 2
    assert not np.allclose(decoded_stereo[:, 0], decoded_stereo[:, 1])


def test_read_wav_bytes_handles_empty_stereo_wav():
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(48000)
        wav.writeframes(b"")

    decoded, sample_rate = read_wav_bytes(buf.getvalue())

    assert sample_rate == 48000
    assert decoded.shape == (0, 2)
    assert decoded.dtype == np.float32


def test_write_wav24_round_trip_preserves_stereo_and_24bit_precision(tmp_path):
    stereo = _make_stereo_pair(sample_rate=48000, seconds=0.1)
    path = tmp_path / "roundtrip24.wav"

    write_wav24(path, stereo, 48000, dither=True, dither_seed=99)

    with wave.open(str(path), "rb") as wav:
        assert wav.getnchannels() == 2
        assert wav.getsampwidth() == 3
        assert wav.getframerate() == 48000
        assert wav.getnframes() == len(stereo)

    decoded, sample_rate = read_wav_file(path)
    assert sample_rate == 48000
    assert decoded.shape == stereo.shape
    np.testing.assert_allclose(decoded, stereo, atol=1e-5)


def test_output_manager_save_wav_delivers_mastered_24bit_stereo(tmp_path):
    sample_rate = 48000
    stereo = _make_stereo_pair(sample_rate=sample_rate, seconds=2.0) * 0.2
    result = GenerationResult(
        audio=stereo.astype(np.float32),
        sample_rate=sample_rate,
        duration_seconds=2,
        metadata={"backend": "mock"},
    )
    manager = OutputManager(tmp_path)
    session_dir = manager.create_session_dir("session-stereo", "deep_work")

    audio_path = manager.save_wav(result, session_dir)

    with wave.open(str(audio_path), "rb") as wav:
        assert wav.getnchannels() == 2
        assert wav.getsampwidth() == 3
        assert wav.getframerate() == sample_rate
        assert wav.getnframes() == len(stereo)

    decoded, decoded_sr = read_wav_file(audio_path)
    assert decoded_sr == sample_rate
    assert decoded.shape == stereo.shape
    assert measure_integrated_lufs(decoded, decoded_sr) == pytest.approx(-14.0, abs=0.25)
    assert measure_true_peak_db(decoded, decoded_sr) <= -1.0 + 1e-3
    # True stereo independence preserved end-to-end.
    corr = float(np.corrcoef(decoded[:, 0], decoded[:, 1])[0, 1])
    assert abs(corr) < 0.05
