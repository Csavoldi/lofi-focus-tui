"""Tests for the studio mastering DSP pipeline, config, and session integration."""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest

from lofi_focus_tui.audio import output as output_mod
from lofi_focus_tui.audio.mastering import (
    MASTERING_PROFILES,
    master_session_audio,
    resolve_mastering_profile,
)
from lofi_focus_tui.audio.output import OutputManager
from lofi_focus_tui.backend.session_manager import SessionManager
from lofi_focus_tui.config import AppConfig, MasteringConfig
from lofi_focus_tui.domain import EnergyLevel, SessionRequest
from lofi_focus_tui.generation.base import GenerationResult
from lofi_focus_tui.history import HistoryStore


def _make_stereo_program(sample_rate: int = 44100, seconds: float = 3.0) -> np.ndarray:
    n = int(sample_rate * seconds)
    t = np.arange(n, dtype=np.float64) / float(sample_rate)
    # Rich stereo musical test signal (sub bass + chords + high sparkle)
    left = (
        0.16 * np.sin(2.0 * np.pi * 65.0 * t)
        + 0.12 * np.sin(2.0 * np.pi * 220.0 * t)
        + 0.08 * np.sin(2.0 * np.pi * 1400.0 * t)
        + 0.04 * np.sin(2.0 * np.pi * 7500.0 * t)
    )
    right = (
        0.16 * np.sin(2.0 * np.pi * 65.0 * t + 0.1)
        + 0.12 * np.sin(2.0 * np.pi * 220.0 * t + 0.4)
        + 0.08 * np.sin(2.0 * np.pi * 1400.0 * t + 1.1)
        + 0.04 * np.sin(2.0 * np.pi * 7500.0 * t + 1.7)
    )
    return np.stack([left, right], axis=1).astype(np.float32)


class _StereoModel:
    name = "stereo-test"

    def __init__(self, sample_rate: int = 44100, seconds: float = 2.5) -> None:
        self.sample_rate = sample_rate
        self.seconds = seconds
        self.audio = _make_stereo_program(sample_rate, seconds)

    def generate(self, blueprint, duration_seconds, settings=None):
        return GenerationResult(
            audio=self.audio.copy(),
            sample_rate=self.sample_rate,
            duration_seconds=self.seconds,
            metadata={"session_id": blueprint.session_id, "backend": self.name},
        )


class _RecordingPlayback:
    mode = "recording"

    def __init__(self) -> None:
        self.loaded: GenerationResult | None = None
        self.current: GenerationResult | None = None
        self.volume = 0.8
        self.position_seconds = 0.0
        self.duration_seconds = 0.0
        self.loop = False

    def load(self, result: GenerationResult) -> None:
        self.loaded = result
        self.current = result
        self.duration_seconds = float(result.duration_seconds)

    def pause(self) -> None:
        pass

    def resume(self) -> None:
        pass

    def stop(self) -> None:
        self.current = None


def test_resolve_mastering_profile_auto_mapping():
    assert resolve_mastering_profile("auto", preset="jazz_vinyl") == "lofi_vinyl"
    assert resolve_mastering_profile("auto", preset="boom_bap") == "lofi_vinyl"
    assert (
        resolve_mastering_profile("auto", preset="peaceful_piano", texture="vinyl_crackle")
        == "lofi_vinyl"
    )
    assert resolve_mastering_profile("auto", preset="classic_lofi") == "warm_tape"
    assert resolve_mastering_profile("auto", preset="neo_soul") == "warm_tape"
    assert resolve_mastering_profile("auto", preset="ambient_tape") == "warm_tape"
    assert resolve_mastering_profile("auto", preset="synthwave") == "punchy"
    assert resolve_mastering_profile("auto", preset="city_pop") == "punchy"
    assert resolve_mastering_profile("auto", preset="lofi_house") == "punchy"
    assert resolve_mastering_profile("auto", preset="experimental_bass") == "punchy"
    assert resolve_mastering_profile("auto", preset="deep_dubstep") == "punchy"
    assert resolve_mastering_profile("auto", preset="bass_house") == "punchy"
    assert resolve_mastering_profile("auto", preset="uk_garage") == "punchy"
    assert resolve_mastering_profile("auto", preset="peaceful_piano") == "clean"
    assert resolve_mastering_profile(None, preset="unknown_preset") == "studio"
    assert resolve_mastering_profile("punchy", preset="jazz_vinyl") == "punchy"
    assert resolve_mastering_profile("off", preset="synthwave") == "off"

    with pytest.raises(ValueError, match="Unknown mastering profile"):
        resolve_mastering_profile("nonexistent")


@pytest.mark.parametrize("backend", ["pedalboard", "numpy"])
@pytest.mark.parametrize("profile", list(MASTERING_PROFILES.keys()))
def test_master_session_audio_profiles_and_backends(backend: str, profile: str):
    audio = _make_stereo_program(44100, 3.0)
    mastered, report = master_session_audio(
        audio,
        44100,
        profile=profile,
        backend=backend,
        target_lufs=-14.0,
        true_peak_db=-1.0,
    )
    spec = MASTERING_PROFILES[profile]
    assert mastered.shape == audio.shape
    assert mastered.dtype == np.float32
    assert report.profile == profile
    assert report.engine == backend
    assert not report.bypassed
    assert abs(report.output_lufs - (-14.0 + spec.target_lufs_offset)) < 1.0
    assert report.true_peak_db <= -0.9

    # Mono input shape preservation
    mono = audio.mean(axis=1)
    mastered_mono, mono_report = master_session_audio(
        mono,
        44100,
        profile=profile,
        backend=backend,
    )
    assert mastered_mono.shape == mono.shape
    assert mastered_mono.dtype == np.float32
    assert not mono_report.bypassed


def test_mid_side_mono_bass_centers_sub_and_preserves_high_stereo():
    sr = 44100
    t = np.arange(sr * 3, dtype=np.float64) / float(sr)
    # 60 Hz completely out-of-phase sub bass + 2 kHz completely out-of-phase high tone
    sub_side = 0.25 * np.sin(2.0 * np.pi * 60.0 * t)
    high_side = 0.10 * np.sin(2.0 * np.pi * 2000.0 * t)
    mid_pad = 0.15 * np.sin(2.0 * np.pi * 440.0 * t)
    raw = np.stack([mid_pad + sub_side + high_side, mid_pad - sub_side - high_side], axis=1).astype(
        np.float32
    )

    mastered, report = master_session_audio(raw, sr, profile="studio", backend="pedalboard")
    assert not report.bypassed

    # Measure side energy around 60 Hz vs 2 kHz via DFT magnitude ratio
    side_out = 0.5 * (mastered[:, 0].astype(np.float64) - mastered[:, 1].astype(np.float64))
    steady = side_out[sr:]  # skip initial transient
    freqs = np.fft.rfftfreq(len(steady), 1.0 / sr)
    mag = np.abs(np.fft.rfft(steady)) / (len(steady) * 0.5)
    sub_bin = int(np.argmin(np.abs(freqs - 60.0)))
    high_bin = int(np.argmin(np.abs(freqs - 2000.0)))
    # 60 Hz side must be heavily attenuated relative to the preserved 2 kHz stereo tone
    sub_db = 20.0 * math.log10(max(float(mag[sub_bin]), 1e-12))
    high_db = 20.0 * math.log10(max(float(mag[high_bin]), 1e-12))
    assert high_db - sub_db > 15.0


def test_master_session_audio_off_and_edge_guards():
    audio = _make_stereo_program(44100, 1.5)
    bypassed, off_report = master_session_audio(audio, 44100, profile="off")
    assert off_report.bypassed is True
    assert off_report.engine == "bypass"
    assert np.array_equal(bypassed, audio)

    low_sr = np.ones((2000, 2), dtype=np.float32) * 0.1
    out_low, low_report = master_session_audio(low_sr, 10, profile="studio")
    assert low_report.bypassed is True
    assert np.array_equal(out_low, low_sr)

    bad = audio.copy()
    bad[10, 0] = np.nan
    out_bad, bad_report = master_session_audio(bad, 44100, profile="studio")
    assert bad_report.bypassed is True
    assert "non-finite" in (bad_report.warning or "")

    empty = np.zeros((0, 2), dtype=np.float32)
    out_empty, empty_report = master_session_audio(empty, 44100, profile="studio")
    assert empty_report.bypassed is True
    assert out_empty.shape == (0, 2)


def test_mastering_config_defaults_and_overrides():
    cfg = AppConfig()
    assert cfg.mastering.enabled is True
    assert cfg.mastering.profile == "auto"
    assert cfg.mastering.backend == "auto"
    assert cfg.mastering.target_lufs == -14.0
    assert cfg.mastering.true_peak_db == -1.0

    custom = AppConfig.model_validate(
        {"mastering": {"profile": "warm_tape", "backend": "numpy", "target_lufs": -16.0}}
    )
    assert custom.mastering.profile == "warm_tape"
    assert custom.mastering.backend == "numpy"
    assert custom.mastering.target_lufs == -16.0


def test_session_manager_masters_live_playback_once_and_saves_without_double_mastering(
    tmp_path, monkeypatch
):
    master_audio_calls = 0
    real_master_audio = output_mod.master_audio

    def spy_master_audio(*args, **kwargs):
        nonlocal master_audio_calls
        master_audio_calls += 1
        return real_master_audio(*args, **kwargs)

    monkeypatch.setattr(output_mod, "master_audio", spy_master_audio)

    model = _StereoModel()
    playback = _RecordingPlayback()
    output_dir = tmp_path / "outputs"
    history = HistoryStore(tmp_path / "history.jsonl")
    manager = SessionManager(
        model=model,
        playback=playback,
        output_manager=OutputManager(output_dir),
        history_store=history,
        mastering_config=MasteringConfig(profile="auto", backend="pedalboard"),
    )
    try:
        req = SessionRequest(
            focus="deep_work",
            preset="synthwave",
            duration_minutes=5,
            energy=EnergyLevel.STEADY,
            style_tags=["synthwave"],
            avoid_tags=["vocals"],
        )
        manager.start_session(req)
        final = manager.wait_for_active_task()
        assert final.state == "playing"
        assert playback.loaded is not None
        # Live playback received mastered audio (not identical to raw input)
        assert not np.allclose(playback.loaded.audio, model.audio)
        mastering_meta = playback.loaded.metadata["mastering"]
        assert mastering_meta["profile"] == "punchy"
        assert mastering_meta["engine"] == "pedalboard"
        assert not mastering_meta["bypassed"]

        # OutputManager.save_wav did NOT double-run master_audio
        assert master_audio_calls == 0

        records = history.list(limit=5)
        assert len(records) == 1
        assert Path(records[0].audio_path).exists()
        saved_meta = json.loads(Path(records[0].metadata_path).read_text(encoding="utf-8"))
        assert saved_meta["mastering"]["profile"] == "punchy"

        # Explicit master_profile persists in rerun request
        req_tape = req.model_copy(update={"master_profile": "warm_tape"})
        manager.start_session(req_tape)
        manager.wait_for_active_task()
        latest_record = history.list(limit=1)[0]
        rerun = manager.build_rerun_request(latest_record.session_id, 25)
        assert rerun.master_profile == "warm_tape"
    finally:
        manager.shutdown()


def test_session_manager_master_profile_off_keeps_raw_audio(tmp_path):
    model = _StereoModel()
    playback = _RecordingPlayback()
    manager = SessionManager(
        model=model,
        playback=playback,
        output_manager=OutputManager(tmp_path / "outputs"),
        history_store=HistoryStore(tmp_path / "history.jsonl"),
    )
    try:
        req = SessionRequest(
            focus="deep_work",
            preset="classic_lofi",
            duration_minutes=5,
            energy=EnergyLevel.STEADY,
            style_tags=["lofi"],
            avoid_tags=["vocals"],
            master_profile="off",
        )
        manager.start_session(req)
        final = manager.wait_for_active_task()
        assert final.state == "playing"
        assert playback.loaded is not None
        assert playback.loaded.metadata["mastering"]["bypassed"] is True
        assert np.array_equal(playback.loaded.audio, model.audio)
    finally:
        manager.shutdown()


def test_resolve_mastering_profile_covers_expanded_presets():
    from lofi_focus_tui.audio.mastering import resolve_mastering_profile

    assert resolve_mastering_profile("auto", preset="chillhop") == "lofi_vinyl"
    assert resolve_mastering_profile("auto", preset="trip_hop") == "lofi_vinyl"
    assert resolve_mastering_profile("auto", preset="vaporwave") == "warm_tape"
    assert resolve_mastering_profile("auto", preset="downtempo") == "warm_tape"
    assert resolve_mastering_profile("auto", preset="dark_ambient") == "warm_tape"
    assert resolve_mastering_profile("auto", preset="liquid_dnb") == "punchy"
    assert resolve_mastering_profile("auto", preset="neurofunk") == "punchy"
    assert resolve_mastering_profile("auto", preset="psytrance") == "punchy"
    assert resolve_mastering_profile("auto", preset="bossa_nova") == "clean"
    assert resolve_mastering_profile("auto", preset="acoustic_folk") == "clean"
