"""Studio mastering chain for generated sessions and offline WAV refinement.

Applies tonal shaping, mono-bass tightening, stereo width, bus glue
compression, subtle analog warmth, BS.1770-4 loudness normalization, and
true-peak ceiling limiting. Uses Spotify's ``pedalboard`` (C++/JUCE) when
installed and falls back to a vectorized pure-NumPy implementation.
"""

from __future__ import annotations

import functools
import importlib.util
import math
from dataclasses import dataclass

import numpy as np

from lofi_focus_tui.audio.normalization import (
    _BLOCK_FRAMES,
    DEFAULT_TARGET_LUFS,
    DEFAULT_TRUE_PEAK_DB,
    _fft_convolve_causal,
    apply_master,
    measure_integrated_lufs,
)

MIN_MASTERING_SAMPLE_RATE = 8000
_PRE_STAGE_LUFS = -18.0
_MAX_PRE_STAGE_GAIN_DB = 18.0
_VALID_BACKENDS = ("auto", "pedalboard", "numpy")


@dataclass(frozen=True)
class MasteringProfileSpec:
    """Parameters defining a mastering tonal and dynamic character profile."""

    name: str
    description: str
    hpf_hz: float
    bass_mono_hz: float
    stereo_width: float
    low_shelf_hz: float
    low_shelf_db: float
    mud_hz: float
    mud_db: float
    mud_q: float
    presence_hz: float
    presence_db: float
    presence_q: float
    high_shelf_hz: float
    high_shelf_db: float
    comp_threshold_db: float
    comp_ratio: float
    comp_attack_ms: float
    comp_release_ms: float
    warmth: float
    target_lufs_offset: float


MASTERING_OPTION_DESCRIPTIONS: dict[str, str] = {
    "auto": "match preset automatically",
    "studio": "balanced clarity, tight bass, gentle bus glue",
    "warm_tape": "analog tape warmth, smooth highs, glued mids",
    "lofi_vinyl": "dusty rolled-off top, fat warm low end, soft glue",
    "punchy": "tight sub, crisp top sheen, wide stereo, energetic glue",
    "clean": "transparent polish, wide dynamics, natural tone",
    "off": "bypass tonal mastering (raw output)",
}

VALID_MASTERING_PROFILES: tuple[str, ...] = tuple(MASTERING_OPTION_DESCRIPTIONS.keys())

MASTERING_PROFILES: dict[str, MasteringProfileSpec] = {
    "studio": MasteringProfileSpec(
        name="studio",
        description=MASTERING_OPTION_DESCRIPTIONS["studio"],
        hpf_hz=28.0,
        bass_mono_hz=120.0,
        stereo_width=1.08,
        low_shelf_hz=85.0,
        low_shelf_db=0.8,
        mud_hz=280.0,
        mud_db=-1.5,
        mud_q=1.0,
        presence_hz=3200.0,
        presence_db=0.8,
        presence_q=0.9,
        high_shelf_hz=10500.0,
        high_shelf_db=1.2,
        comp_threshold_db=-18.0,
        comp_ratio=1.8,
        comp_attack_ms=22.0,
        comp_release_ms=150.0,
        warmth=0.04,
        target_lufs_offset=0.0,
    ),
    "warm_tape": MasteringProfileSpec(
        name="warm_tape",
        description=MASTERING_OPTION_DESCRIPTIONS["warm_tape"],
        hpf_hz=30.0,
        bass_mono_hz=115.0,
        stereo_width=1.04,
        low_shelf_hz=95.0,
        low_shelf_db=1.4,
        mud_hz=260.0,
        mud_db=-1.3,
        mud_q=0.9,
        presence_hz=2600.0,
        presence_db=0.4,
        presence_q=0.8,
        high_shelf_hz=8500.0,
        high_shelf_db=-1.2,
        comp_threshold_db=-19.0,
        comp_ratio=2.0,
        comp_attack_ms=25.0,
        comp_release_ms=180.0,
        warmth=0.14,
        target_lufs_offset=-0.5,
    ),
    "lofi_vinyl": MasteringProfileSpec(
        name="lofi_vinyl",
        description=MASTERING_OPTION_DESCRIPTIONS["lofi_vinyl"],
        hpf_hz=34.0,
        bass_mono_hz=130.0,
        stereo_width=0.96,
        low_shelf_hz=100.0,
        low_shelf_db=1.8,
        mud_hz=310.0,
        mud_db=-1.2,
        mud_q=0.85,
        presence_hz=2200.0,
        presence_db=-0.5,
        presence_q=0.8,
        high_shelf_hz=6800.0,
        high_shelf_db=-2.8,
        comp_threshold_db=-20.0,
        comp_ratio=2.2,
        comp_attack_ms=28.0,
        comp_release_ms=200.0,
        warmth=0.18,
        target_lufs_offset=-0.5,
    ),
    "punchy": MasteringProfileSpec(
        name="punchy",
        description=MASTERING_OPTION_DESCRIPTIONS["punchy"],
        hpf_hz=26.0,
        bass_mono_hz=135.0,
        stereo_width=1.14,
        low_shelf_hz=75.0,
        low_shelf_db=1.5,
        mud_hz=270.0,
        mud_db=-2.0,
        mud_q=1.1,
        presence_hz=3500.0,
        presence_db=1.2,
        presence_q=0.9,
        high_shelf_hz=11000.0,
        high_shelf_db=1.8,
        comp_threshold_db=-16.5,
        comp_ratio=2.4,
        comp_attack_ms=16.0,
        comp_release_ms=110.0,
        warmth=0.06,
        target_lufs_offset=1.0,
    ),
    "clean": MasteringProfileSpec(
        name="clean",
        description=MASTERING_OPTION_DESCRIPTIONS["clean"],
        hpf_hz=24.0,
        bass_mono_hz=90.0,
        stereo_width=1.03,
        low_shelf_hz=80.0,
        low_shelf_db=0.3,
        mud_hz=290.0,
        mud_db=-0.8,
        mud_q=1.0,
        presence_hz=3000.0,
        presence_db=0.4,
        presence_q=0.8,
        high_shelf_hz=12000.0,
        high_shelf_db=0.8,
        comp_threshold_db=-21.0,
        comp_ratio=1.4,
        comp_attack_ms=30.0,
        comp_release_ms=200.0,
        warmth=0.0,
        target_lufs_offset=-1.0,
    ),
}


@dataclass(frozen=True)
class MasteringReport:
    """Telemetry produced by a mastering pass."""

    profile: str
    requested_profile: str
    engine: str
    input_lufs: float
    output_lufs: float
    gain_db: float
    true_peak_db: float
    limiter_reduction_db: float
    bypassed: bool = False
    warning: str | None = None

    def to_dict(self) -> dict[str, float | bool | str | None]:
        return {
            "profile": self.profile,
            "requested_profile": self.requested_profile,
            "engine": self.engine,
            "input_lufs": self.input_lufs if math.isfinite(self.input_lufs) else None,
            "output_lufs": self.output_lufs if math.isfinite(self.output_lufs) else None,
            "gain_db": float(self.gain_db),
            "true_peak_db": (
                self.true_peak_db if math.isfinite(self.true_peak_db) else None
            ),
            "limiter_reduction_db": float(self.limiter_reduction_db),
            "bypassed": self.bypassed,
            "warning": self.warning,
        }


def pedalboard_available() -> bool:
    """Return True if Spotify's ``pedalboard`` package is importable."""
    return importlib.util.find_spec("pedalboard") is not None


def resolve_mastering_backend(backend: str = "auto") -> str:
    """Resolve mastering DSP engine: ``pedalboard`` or ``numpy``."""
    normalized = backend.strip().lower()
    if normalized not in _VALID_BACKENDS:
        raise ValueError(f"Unknown mastering backend: {backend!r}")
    if normalized == "numpy":
        return "numpy"
    if pedalboard_available():
        return "pedalboard"
    if normalized == "pedalboard":
        raise RuntimeError(
            "Mastering backend 'pedalboard' requested, but 'pedalboard' is not installed"
        )
    return "numpy"


def resolve_mastering_profile(
    profile: str | None,
    *,
    preset: str | None = None,
    texture: str | None = None,
) -> str:
    """Resolve ``auto`` mastering profile from preset/texture or validate an explicit name."""
    if profile is None or not str(profile).strip():
        normalized = "auto"
    else:
        normalized = str(profile).strip().lower()
    if normalized not in VALID_MASTERING_PROFILES:
        raise ValueError(f"Unknown mastering profile: {profile!r}")
    if normalized != "auto":
        return normalized

    preset_norm = (preset or "").strip().lower()
    texture_norm = (texture or "").strip().lower()
    if texture_norm == "vinyl_crackle" or preset_norm in (
        "jazz_vinyl",
        "boom_bap",
        "chillhop",
        "trip_hop",
    ):
        return "lofi_vinyl"
    if texture_norm in ("tape_saturation", "cassette", "warm_analog") or preset_norm in (
        "classic_lofi",
        "neo_soul",
        "ambient_tape",
        "vaporwave",
        "downtempo",
        "dark_ambient",
    ):
        return "warm_tape"
    if preset_norm in (
        "lofi_house",
        "synthwave",
        "city_pop",
        "experimental_bass",
        "deep_dubstep",
        "bass_house",
        "uk_garage",
        "liquid_dnb",
        "melodic_techno",
        "deep_house",
        "afro_house",
        "breakbeat",
        "neurofunk",
        "riddim",
        "jungle",
        "phonk",
        "tech_house",
        "psytrance",
    ):
        return "punchy"
    if texture_norm == "clean" or preset_norm in (
        "peaceful_piano",
        "bossa_nova",
        "acoustic_folk",
    ):
        return "clean"
    return "studio"


# ---------------------------------------------------------------------------
# Pure-NumPy IIR filter & Mid/Side helpers
# ---------------------------------------------------------------------------

def _rbj_highpass(sample_rate: int, cutoff_hz: float, q: float = 0.70710678) -> np.ndarray:
    f0 = max(1.0, min(cutoff_hz, 0.45 * sample_rate))
    w0 = 2.0 * math.pi * f0 / float(sample_rate)
    cos_w0 = math.cos(w0)
    alpha = math.sin(w0) / (2.0 * q)
    a0 = 1.0 + alpha
    b0 = ((1.0 + cos_w0) * 0.5) / a0
    b1 = -(1.0 + cos_w0) / a0
    b2 = b0
    a1 = (-2.0 * cos_w0) / a0
    a2 = (1.0 - alpha) / a0
    return np.array([b0, b1, b2, a1, a2], dtype=np.float64)


def _rbj_peak(sample_rate: int, cutoff_hz: float, gain_db: float, q: float) -> np.ndarray:
    f0 = max(1.0, min(cutoff_hz, 0.45 * sample_rate))
    a_amp = 10.0 ** (gain_db / 40.0)
    w0 = 2.0 * math.pi * f0 / float(sample_rate)
    cos_w0 = math.cos(w0)
    alpha = math.sin(w0) / (2.0 * q)
    a0 = 1.0 + alpha / a_amp
    b0 = (1.0 + alpha * a_amp) / a0
    b1 = (-2.0 * cos_w0) / a0
    b2 = (1.0 - alpha * a_amp) / a0
    a1 = (-2.0 * cos_w0) / a0
    a2 = (1.0 - alpha / a_amp) / a0
    return np.array([b0, b1, b2, a1, a2], dtype=np.float64)


def _rbj_low_shelf(
    sample_rate: int, cutoff_hz: float, gain_db: float, q: float = 0.70710678
) -> np.ndarray:
    f0 = max(1.0, min(cutoff_hz, 0.45 * sample_rate))
    a_amp = 10.0 ** (gain_db / 40.0)
    w0 = 2.0 * math.pi * f0 / float(sample_rate)
    cos_w0 = math.cos(w0)
    two_sqrt_a_alpha = math.sin(w0) * math.sqrt(a_amp) / q
    a0 = (a_amp + 1.0) + (a_amp - 1.0) * cos_w0 + two_sqrt_a_alpha
    b0 = (a_amp * ((a_amp + 1.0) - (a_amp - 1.0) * cos_w0 + two_sqrt_a_alpha)) / a0
    b1 = (2.0 * a_amp * ((a_amp - 1.0) - (a_amp + 1.0) * cos_w0)) / a0
    b2 = (a_amp * ((a_amp + 1.0) - (a_amp - 1.0) * cos_w0 - two_sqrt_a_alpha)) / a0
    a1 = (-2.0 * ((a_amp - 1.0) + (a_amp + 1.0) * cos_w0)) / a0
    a2 = ((a_amp + 1.0) + (a_amp - 1.0) * cos_w0 - two_sqrt_a_alpha) / a0
    return np.array([b0, b1, b2, a1, a2], dtype=np.float64)


def _rbj_high_shelf(
    sample_rate: int, cutoff_hz: float, gain_db: float, q: float = 0.70710678
) -> np.ndarray:
    f0 = max(1.0, min(cutoff_hz, 0.45 * sample_rate))
    a_amp = 10.0 ** (gain_db / 40.0)
    w0 = 2.0 * math.pi * f0 / float(sample_rate)
    cos_w0 = math.cos(w0)
    two_sqrt_a_alpha = math.sin(w0) * math.sqrt(a_amp) / q
    a0 = (a_amp + 1.0) - (a_amp - 1.0) * cos_w0 + two_sqrt_a_alpha
    b0 = (a_amp * ((a_amp + 1.0) + (a_amp - 1.0) * cos_w0 + two_sqrt_a_alpha)) / a0
    b1 = (-2.0 * a_amp * ((a_amp - 1.0) + (a_amp + 1.0) * cos_w0)) / a0
    b2 = (a_amp * ((a_amp + 1.0) + (a_amp - 1.0) * cos_w0 - two_sqrt_a_alpha)) / a0
    a1 = (2.0 * ((a_amp - 1.0) - (a_amp + 1.0) * cos_w0)) / a0
    a2 = ((a_amp + 1.0) - (a_amp - 1.0) * cos_w0 - two_sqrt_a_alpha) / a0
    return np.array([b0, b1, b2, a1, a2], dtype=np.float64)


def _cascade_biquad_ir(
    sections: tuple[tuple[float, float, float, float, float], ...],
    ir_len: int,
) -> np.ndarray:
    """Compute causal impulse response of cascaded Direct-Form II transposed biquads."""
    signal = np.zeros(ir_len, dtype=np.float64)
    signal[0] = 1.0
    for b0, b1, b2, a1, a2 in sections:
        out = np.empty(ir_len, dtype=np.float64)
        z1 = 0.0
        z2 = 0.0
        for idx in range(ir_len):
            x = float(signal[idx])
            y = b0 * x + z1
            z1 = b1 * x - a1 * y + z2
            z2 = b2 * x - a2 * y
            out[idx] = y
        signal = out
    return signal


@functools.lru_cache(maxsize=32)
def _side_hpf_ir(sample_rate: int, cutoff_hz: float) -> np.ndarray:
    """4th-order Butterworth high-pass IR for Mid/Side mono-bass crossover."""
    sec1 = tuple(float(v) for v in _rbj_highpass(sample_rate, cutoff_hz, q=0.5411961))
    sec2 = tuple(float(v) for v in _rbj_highpass(sample_rate, cutoff_hz, q=1.3065630))
    ir_len = min(max(512, int(round(0.2 * sample_rate))), 16384)
    return _cascade_biquad_ir((sec1, sec2), ir_len)


@functools.lru_cache(maxsize=32)
def _numpy_eq_ir(sample_rate: int, profile_name: str) -> np.ndarray:
    """Cached cascaded studio EQ impulse response for pure-NumPy fallback."""
    spec = MASTERING_PROFILES[profile_name]
    sections: list[tuple[float, float, float, float, float]] = [
        tuple(float(v) for v in _rbj_highpass(sample_rate, spec.hpf_hz)),
    ]
    if abs(spec.low_shelf_db) > 1e-3:
        sections.append(
            tuple(
                float(v)
                for v in _rbj_low_shelf(sample_rate, spec.low_shelf_hz, spec.low_shelf_db)
            )
        )
    if abs(spec.mud_db) > 1e-3:
        sections.append(
            tuple(float(v) for v in _rbj_peak(sample_rate, spec.mud_hz, spec.mud_db, spec.mud_q))
        )
    if abs(spec.presence_db) > 1e-3:
        sections.append(
            tuple(
                float(v)
                for v in _rbj_peak(sample_rate, spec.presence_hz, spec.presence_db, spec.presence_q)
            )
        )
    if abs(spec.high_shelf_db) > 1e-3:
        sections.append(
            tuple(
                float(v)
                for v in _rbj_high_shelf(sample_rate, spec.high_shelf_hz, spec.high_shelf_db)
            )
        )
    ir_len = min(max(512, int(round(0.25 * sample_rate))), 16384)
    return _cascade_biquad_ir(tuple(sections), ir_len)


def _apply_mid_side_shaping(
    samples_2d: np.ndarray,
    sample_rate: int,
    spec: MasteringProfileSpec,
) -> np.ndarray:
    """Center bass frequencies (< bass_mono_hz) to mono and scale upper stereo width."""
    if samples_2d.shape[1] != 2:
        return samples_2d
    left = samples_2d[:, 0].astype(np.float64)
    right = samples_2d[:, 1].astype(np.float64)
    mid = 0.5 * (left + right)
    side = 0.5 * (left - right)
    side_hp = _fft_convolve_causal(
        side[:, None], _side_hpf_ir(sample_rate, spec.bass_mono_hz)
    )[:, 0]
    side_out = side_hp * spec.stereo_width
    out = np.empty(samples_2d.shape, dtype=np.float32)
    out[:, 0] = (mid + side_out).astype(np.float32)
    out[:, 1] = (mid - side_out).astype(np.float32)
    return out


# ---------------------------------------------------------------------------
# EQ + Bus Glue Compression backends
# ---------------------------------------------------------------------------

def _iter_safe_blocks(total_frames: int, min_tail_frames: int = 64):
    """Yield (start, end) ranges with _BLOCK_FRAMES max, merging tiny trailing tails."""
    block_frames = max(min_tail_frames + 1, int(_BLOCK_FRAMES))
    start = 0
    while start < total_frames:
        end = min(start + block_frames, total_frames)
        if total_frames - end > 0 and (total_frames - end) < min_tail_frames:
            end = total_frames
        yield start, end
        start = end


def _apply_pedalboard_chain(
    samples_2d: np.ndarray,
    sample_rate: int,
    spec: MasteringProfileSpec,
) -> np.ndarray:
    """Run C++/JUCE Pedalboard EQ + Compressor streaming across contiguous blocks."""
    import pedalboard as pb

    nyquist_limit = 0.45 * float(sample_rate)
    plugins: list[object] = [pb.HighpassFilter(cutoff_frequency_hz=min(spec.hpf_hz, nyquist_limit))]
    if abs(spec.low_shelf_db) > 1e-3:
        plugins.append(
            pb.LowShelfFilter(
                cutoff_frequency_hz=min(spec.low_shelf_hz, nyquist_limit),
                gain_db=spec.low_shelf_db,
                q=0.70710678,
            )
        )
    if abs(spec.mud_db) > 1e-3:
        plugins.append(
            pb.PeakFilter(
                cutoff_frequency_hz=min(spec.mud_hz, nyquist_limit),
                gain_db=spec.mud_db,
                q=spec.mud_q,
            )
        )
    if abs(spec.presence_db) > 1e-3:
        plugins.append(
            pb.PeakFilter(
                cutoff_frequency_hz=min(spec.presence_hz, nyquist_limit),
                gain_db=spec.presence_db,
                q=spec.presence_q,
            )
        )
    if abs(spec.high_shelf_db) > 1e-3:
        plugins.append(
            pb.HighShelfFilter(
                cutoff_frequency_hz=min(spec.high_shelf_hz, nyquist_limit),
                gain_db=spec.high_shelf_db,
                q=0.70710678,
            )
        )
    plugins.append(
        pb.Compressor(
            threshold_db=spec.comp_threshold_db,
            ratio=spec.comp_ratio,
            attack_ms=spec.comp_attack_ms,
            release_ms=spec.comp_release_ms,
        )
    )
    board = pb.Pedalboard(plugins)

    n_frames = samples_2d.shape[0]
    out = np.empty(samples_2d.shape, dtype=np.float32)
    for start, end in _iter_safe_blocks(n_frames, min_tail_frames=max(64, samples_2d.shape[1] + 8)):
        block_cf = np.ascontiguousarray(samples_2d[start:end].T, dtype=np.float32)
        processed_cf = board.process(block_cf, float(sample_rate), reset=(start == 0))
        out[start:end] = processed_cf.T
    return out


def _apply_numpy_compressor(
    samples_2d: np.ndarray,
    sample_rate: int,
    spec: MasteringProfileSpec,
) -> np.ndarray:
    """Vectorized stereo-linked soft-knee RMS bus compressor (pure NumPy fallback)."""
    n_frames = samples_2d.shape[0]
    hop = max(1, int(round(0.010 * sample_rate)))  # 10 ms RMS detector frames
    n_hops = max(1, (n_frames + hop - 1) // hop)
    padded_len = n_hops * hop
    sq = np.square(samples_2d.astype(np.float64))
    mono_sq = np.mean(sq, axis=1)
    if padded_len > n_frames:
        mono_sq = np.pad(mono_sq, (0, padded_len - n_frames), mode="edge")
    hop_rms = np.sqrt(np.maximum(mono_sq.reshape(n_hops, hop).mean(axis=1), 1e-18))
    env_db = 20.0 * np.log10(hop_rms)

    hop_dt = float(hop) / float(sample_rate)
    atk_coeff = math.exp(-hop_dt / max(spec.comp_attack_ms / 1000.0, 1e-4))
    rel_coeff = math.exp(-hop_dt / max(spec.comp_release_ms / 1000.0, 1e-3))

    threshold = spec.comp_threshold_db
    ratio = max(1.0, spec.comp_ratio)
    knee_db = 6.0
    half_knee = knee_db * 0.5
    slope = 1.0 - (1.0 / ratio)

    gain_db = np.empty(n_hops, dtype=np.float64)
    gr = 0.0
    for idx in range(n_hops):
        over = float(env_db[idx]) - threshold
        if over <= -half_knee:
            target_gr = 0.0
        elif over < half_knee:
            delta = over + half_knee
            target_gr = -slope * (delta * delta) / (2.0 * knee_db)
        else:
            target_gr = -slope * over
        coeff = atk_coeff if target_gr < gr else rel_coeff
        gr = coeff * gr + (1.0 - coeff) * target_gr
        gain_db[idx] = gr

    hop_centers = np.minimum(np.arange(n_hops) * hop + hop * 0.5, float(n_frames - 1))
    sample_idx = np.arange(n_frames, dtype=np.float64)
    sample_gain = np.power(10.0, np.interp(sample_idx, hop_centers, gain_db) / 20.0)
    return (samples_2d.astype(np.float64) * sample_gain[:, None]).astype(np.float32)


def _apply_numpy_chain(
    samples_2d: np.ndarray,
    sample_rate: int,
    spec: MasteringProfileSpec,
) -> np.ndarray:
    """Pure-NumPy studio EQ convolution + stereo-linked bus compressor."""
    eq_ir = _numpy_eq_ir(sample_rate, spec.name)
    eqed = _fft_convolve_causal(samples_2d.astype(np.float64), eq_ir).astype(np.float32)
    return _apply_numpy_compressor(eqed, sample_rate, spec)


def _apply_tape_warmth(samples_2d: np.ndarray, warmth: float) -> np.ndarray:
    """Subtle block-processed asymmetric soft-saturation with DC removal."""
    if warmth <= 0.0:
        return samples_2d
    drive = 1.0 + 2.2 * warmth
    bias = 0.04 * warmth
    bias_offset = math.tanh(drive * bias)
    wet = min(0.5, warmth * 1.6)
    dry = 1.0 - wet

    out = np.empty(samples_2d.shape, dtype=np.float32)
    n_frames = samples_2d.shape[0]
    block_frames = max(1, int(_BLOCK_FRAMES))
    running_sum = np.zeros(samples_2d.shape[1], dtype=np.float64)
    for start in range(0, n_frames, block_frames):
        end = min(start + block_frames, n_frames)
        blk = samples_2d[start:end].astype(np.float64)
        sat = (np.tanh(drive * (blk + bias)) - bias_offset) / drive
        mixed = dry * blk + wet * sat
        running_sum += np.sum(mixed, axis=0)
        out[start:end] = mixed.astype(np.float32)

    dc_mean = running_sum / float(n_frames)
    if np.any(np.abs(dc_mean) > 1e-6):
        out = (out.astype(np.float64) - dc_mean[None, :]).astype(np.float32)
    return out


# ---------------------------------------------------------------------------
# Public entrypoint
# ---------------------------------------------------------------------------

def master_session_audio(
    audio: np.ndarray,
    sample_rate: int,
    *,
    profile: str | None = "auto",
    preset: str | None = None,
    texture: str | None = None,
    backend: str = "auto",
    target_lufs: float = DEFAULT_TARGET_LUFS,
    true_peak_db: float = DEFAULT_TRUE_PEAK_DB,
) -> tuple[np.ndarray, MasteringReport]:
    """Apply studio mastering polish to float32 mono or stereo audio.

    Pipeline:
      1. Guardrails & bypass checks (``off``, ``sr < 8000``, silent, non-finite)
      2. Pre-level staging to ``-18 LUFS`` so EQ/comp sit in their sweet spot
      3. Mid/Side mono-bass crossover (< 90-135 Hz) + upper stereo width
      4. Studio EQ + Bus Glue Compressor (``pedalboard`` C++ or NumPy fallback)
      5. Subtle analog tape harmonic warmth (profile-dependent)
      6. BS.1770-4 loudness normalization + 4x true-peak ceiling limiter
    """
    requested = (
        "auto"
        if profile is None or not str(profile).strip()
        else str(profile).strip().lower()
    )
    resolved_profile = resolve_mastering_profile(profile, preset=preset, texture=texture)
    engine = "bypass" if resolved_profile == "off" else resolve_mastering_backend(backend)

    samples = np.asarray(audio, dtype=np.float32)
    if samples.size == 0 or sample_rate < MIN_MASTERING_SAMPLE_RATE:
        return samples.copy(), MasteringReport(
            profile=resolved_profile,
            requested_profile=requested,
            engine="bypass",
            input_lufs=-math.inf,
            output_lufs=-math.inf,
            gain_db=0.0,
            true_peak_db=-math.inf,
            limiter_reduction_db=0.0,
            bypassed=True,
            warning="empty audio or sample rate below 8000 Hz",
        )

    if not np.all(np.isfinite(samples)):
        return samples.copy(), MasteringReport(
            profile=resolved_profile,
            requested_profile=requested,
            engine="bypass",
            input_lufs=-math.inf,
            output_lufs=-math.inf,
            gain_db=0.0,
            true_peak_db=-math.inf,
            limiter_reduction_db=0.0,
            bypassed=True,
            warning="non-finite audio samples",
        )

    input_lufs = measure_integrated_lufs(samples, sample_rate)
    if resolved_profile == "off":
        return samples.copy(), MasteringReport(
            profile="off",
            requested_profile=requested,
            engine="bypass",
            input_lufs=input_lufs,
            output_lufs=input_lufs,
            gain_db=0.0,
            true_peak_db=float(20.0 * math.log10(max(float(np.max(np.abs(samples))), 1e-12))),
            limiter_reduction_db=0.0,
            bypassed=True,
            warning=None,
        )

    if not math.isfinite(input_lufs):
        return samples.copy(), MasteringReport(
            profile=resolved_profile,
            requested_profile=requested,
            engine="bypass",
            input_lufs=-math.inf,
            output_lufs=-math.inf,
            gain_db=0.0,
            true_peak_db=-math.inf,
            limiter_reduction_db=0.0,
            bypassed=True,
            warning="silent or too short for loudness metering",
        )

    was_1d = samples.ndim == 1
    working = samples[:, None] if was_1d else samples
    if working.ndim != 2:
        raise ValueError(f"audio must be 1D or 2D, got shape {samples.shape}")

    spec = MASTERING_PROFILES[resolved_profile]

    # Stage gain to -18 LUFS so the bus compressor and saturation always hit
    # their intended operating point regardless of raw model output level.
    pre_gain_db = max(
        -_MAX_PRE_STAGE_GAIN_DB,
        min(_MAX_PRE_STAGE_GAIN_DB, _PRE_STAGE_LUFS - input_lufs),
    )
    working = (working.astype(np.float64) * (10.0 ** (pre_gain_db / 20.0))).astype(np.float32)

    working = _apply_mid_side_shaping(working, sample_rate, spec)
    if engine == "pedalboard":
        working = _apply_pedalboard_chain(working, sample_rate, spec)
    else:
        working = _apply_numpy_chain(working, sample_rate, spec)
    working = _apply_tape_warmth(working, spec.warmth)

    shaped = working[:, 0] if was_1d else working
    effective_target_lufs = float(target_lufs) + spec.target_lufs_offset
    mastered, metrics = apply_master(
        shaped,
        sample_rate=sample_rate,
        target_lufs=effective_target_lufs,
        ceiling_dbtp=float(true_peak_db),
        dither_bits=None,
    )
    net_gain_db = (
        metrics.output_lufs - input_lufs
        if math.isfinite(metrics.output_lufs) and math.isfinite(input_lufs)
        else metrics.gain_db
    )
    return np.asarray(mastered, dtype=np.float32), MasteringReport(
        profile=resolved_profile,
        requested_profile=requested,
        engine=engine,
        input_lufs=input_lufs,
        output_lufs=metrics.output_lufs,
        gain_db=net_gain_db,
        true_peak_db=metrics.true_peak_db,
        limiter_reduction_db=metrics.limiter_reduction_db,
        bypassed=metrics.bypassed,
        warning=metrics.warning,
    )
