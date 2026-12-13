import functools
import math
from dataclasses import dataclass

import numpy as np


def rms(audio: np.ndarray) -> float:
    samples = np.asarray(audio, dtype=np.float32)
    if samples.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(np.square(samples))))


def peak(audio: np.ndarray) -> float:
    samples = np.asarray(audio, dtype=np.float32)
    if samples.size == 0:
        return 0.0
    return float(np.max(np.abs(samples)))


def is_silent(audio: np.ndarray, threshold: float = 1e-4) -> bool:
    return rms(audio) <= threshold


def is_clipped(audio: np.ndarray, threshold: float = 0.99) -> bool:
    return peak(audio) >= threshold


def ensure_stereo(audio: np.ndarray) -> np.ndarray:
    """Duplicate genuine mono audio into two identical channels.

    Leaves true multi-channel audio (e.g. ``(N, 2)`` stereo) untouched so
    independent left/right channels are never collapsed.
    """
    samples = np.asarray(audio, dtype=np.float32)
    if samples.ndim == 1:
        return np.stack([samples, samples], axis=1)
    if samples.ndim == 2 and samples.shape[1] == 1:
        return np.repeat(samples, 2, axis=1)
    return samples


# The model likes to close every generation like a finished song: a multi
# second fade-out at the end and a fade-in at the start. At internal chunk
# boundaries those fades stack into near-silence, so the seam trimmer cuts the
# quiet edges before the crossfade joins two energetic passages instead.
EDGE_WINDOW_SECONDS = 0.05
EDGE_SILENCE_RMS = 0.004
EDGE_RELATIVE_THRESHOLD = 0.35  # -9 dB against the chunk's own loud level
EDGE_MAX_TRIM_FRACTION = 0.15


def trim_edge_silence(
    audio: np.ndarray,
    sample_rate: int,
    edge: str,
    window_seconds: float = EDGE_WINDOW_SECONDS,
    threshold: float = EDGE_SILENCE_RMS,
    relative_threshold: float = EDGE_RELATIVE_THRESHOLD,
    max_trim_fraction: float = EDGE_MAX_TRIM_FRACTION,
) -> np.ndarray:
    """Trim a quiet fade from one edge of a chunk.

    Only the trailing (``edge="end"``) or leading (``edge="start"``) quiet
    region is removed, bounded by ``max_trim_fraction`` of the chunk, so a
    genuinely quiet or silent chunk is left intact. A window counts as quiet
    when it sits below an absolute silence floor or well below the chunk's own
    loud level, so gradual fades are caught too, not just digital silence.
    """
    if edge not in ("start", "end"):
        raise ValueError(f"edge must be 'start' or 'end', got {edge!r}")
    samples = np.asarray(audio, dtype=np.float32)
    if samples.size == 0 or is_silent(samples):
        return samples
    window = max(1, int(sample_rate * window_seconds))
    if len(samples) <= window:
        return samples
    max_trim = int(len(samples) * max_trim_fraction)
    mono = samples.mean(axis=1) if samples.ndim > 1 else samples

    levels = [
        float(np.sqrt(np.mean(np.square(mono[start : start + window]))))
        for start in range(0, len(mono) - window + 1, window)
    ]
    loud_reference = float(np.percentile(levels, 95)) if levels else 0.0
    effective_threshold = max(threshold, relative_threshold * loud_reference)

    first_loud_start: int | None = None
    last_loud_end = 0
    for index, level in enumerate(levels):
        if level > effective_threshold:
            if first_loud_start is None:
                first_loud_start = index * window
            last_loud_end = (index + 1) * window

    if edge == "start":
        trim = first_loud_start if first_loud_start is not None else len(samples)
    else:
        trim = len(samples) - last_loud_end if last_loud_end > 0 else len(samples)
    trim = min(trim, max_trim)

    if trim <= 0:
        return samples
    return samples[:-trim] if edge == "end" else samples[trim:]


def apply_fade(audio: np.ndarray, sample_rate: int, fade_seconds: float) -> np.ndarray:
    samples = np.asarray(audio, dtype=np.float32).copy()
    fade_samples = _fade_sample_count(samples, sample_rate, fade_seconds)
    if fade_samples == 0:
        return samples

    fade_in = np.linspace(0.0, 1.0, fade_samples + 1, dtype=np.float32)[:-1]
    fade_out = np.linspace(1.0, 0.0, fade_samples + 1, dtype=np.float32)[1:]
    if samples.ndim > 1:
        fade_in = fade_in[:, None]
        fade_out = fade_out[:, None]

    samples[:fade_samples] *= fade_in
    samples[-fade_samples:] *= fade_out
    return samples


def crossfade(
    left: np.ndarray,
    right: np.ndarray,
    sample_rate: int,
    seconds: float,
) -> np.ndarray:
    """Join two audio segments with an equal-power (cos/sin) crossfade.

    Equal-power slopes satisfy ``cos(theta)**2 + sin(theta)**2 == 1``, avoiding
    the -3 dB loudness dip that linear crossfades introduce on uncorrelated
    audio chunks.
    """
    left_samples = np.asarray(left, dtype=np.float32)
    right_samples = np.asarray(right, dtype=np.float32)
    if left_samples.ndim != right_samples.ndim:
        left_samples = ensure_stereo(left_samples)
        right_samples = ensure_stereo(right_samples)
    fade_samples = min(
        int(sample_rate * seconds),
        len(left_samples),
        len(right_samples),
    )
    if fade_samples <= 0:
        return np.concatenate([left_samples, right_samples])

    angles = np.linspace(
        0.0, np.pi / 2.0, fade_samples, endpoint=False, dtype=np.float32
    )
    fade_out = np.cos(angles)
    fade_in = np.sin(angles)
    if left_samples.ndim > 1:
        fade_in = fade_in[:, None]
        fade_out = fade_out[:, None]

    overlap = (left_samples[-fade_samples:] * fade_out) + (
        right_samples[:fade_samples] * fade_in
    )
    return np.concatenate(
        [
            left_samples[:-fade_samples],
            overlap,
            right_samples[fade_samples:],
        ]
    )


def _fade_sample_count(audio: np.ndarray, sample_rate: int, fade_seconds: float) -> int:
    if sample_rate <= 0 or fade_seconds <= 0.0 or len(audio) == 0:
        return 0
    return min(int(sample_rate * fade_seconds), len(audio) // 2)


# ---------------------------------------------------------------------------
# Delivery mastering (BS.1770-4 LUFS, 4x true-peak limiter, TPDF dither)
# ---------------------------------------------------------------------------

DEFAULT_TARGET_LUFS = -14.0
DEFAULT_TRUE_PEAK_DB = -1.0
MAX_MASTER_GAIN_DB = 24.0
_MIN_K_WEIGHT_SAMPLE_RATE = 4001


@dataclass(frozen=True)
class MasterMetrics:
    input_lufs: float
    output_lufs: float
    gain_db: float
    true_peak_db: float
    limiter_reduction_db: float
    bypassed: bool = False
    warning: str | None = None

    def to_dict(self) -> dict[str, float | bool | str | None]:
        return {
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


@functools.lru_cache(maxsize=16)
def _k_weighting_ir(sample_rate: int) -> np.ndarray:
    """Cached causal impulse response of the ITU-R BS.1770-4 K-weighting filter."""
    # Stage 1: acoustic shelving pre-filter (+4 dB high-shelf at ~1681.97 Hz)
    f0_s1 = 1681.974450955533
    gain_s1 = 3.999843853973347
    q_s1 = 0.7071752369554196
    k1 = math.tan(math.pi * f0_s1 / sample_rate)
    vh = 10.0 ** (gain_s1 / 20.0)
    vb = vh**0.4996667741545416
    a0_s1 = 1.0 + k1 / q_s1 + k1 * k1
    b10 = (vh + vb * k1 / q_s1 + k1 * k1) / a0_s1
    b11 = 2.0 * (k1 * k1 - vh) / a0_s1
    b12 = (vh - vb * k1 / q_s1 + k1 * k1) / a0_s1
    a11 = 2.0 * (k1 * k1 - 1.0) / a0_s1
    a12 = (1.0 - k1 / q_s1 + k1 * k1) / a0_s1

    # Stage 2: RLB high-pass weighting (~38.14 Hz)
    f0_s2 = 38.13547087602444
    q_s2 = 0.5003270373238773
    k2 = math.tan(math.pi * f0_s2 / sample_rate)
    a0_s2 = 1.0 + k2 / q_s2 + k2 * k2
    a21 = 2.0 * (k2 * k2 - 1.0) / a0_s2
    a22 = (1.0 - k2 / q_s2 + k2 * k2) / a0_s2

    ir_len = min(max(256, int(round(0.25 * sample_rate))), 32768)
    h1 = np.empty(ir_len, dtype=np.float64)
    z1 = 0.0
    z2 = 0.0
    for idx in range(ir_len):
        x = 1.0 if idx == 0 else 0.0
        y = b10 * x + z1
        z1 = b11 * x - a11 * y + z2
        z2 = b12 * x - a12 * y
        h1[idx] = y

    h = np.empty(ir_len, dtype=np.float64)
    z1 = 0.0
    z2 = 0.0
    for idx in range(ir_len):
        x = float(h1[idx])
        y = x + z1
        z1 = -2.0 * x - a21 * y + z2
        z2 = x - a22 * y
        h[idx] = y
    return h


def _fft_convolve_causal(samples_2d: np.ndarray, kernel: np.ndarray) -> np.ndarray:
    """Exact causal convolution along axis 0 using overlap-add FFT."""
    n, channels = samples_2d.shape
    m = len(kernel)
    block = max(m * 4, 32768)
    if n <= block:
        nfft = 1 << (n + m - 2).bit_length()
        h_fft = np.fft.rfft(kernel, nfft)[:, None]
        conv = np.fft.irfft(np.fft.rfft(samples_2d, nfft, axis=0) * h_fft, nfft, axis=0)
        return conv[:n]

    nfft = 1 << (block + m - 2).bit_length()
    h_fft = np.fft.rfft(kernel, nfft)[:, None]
    out = np.zeros((n, channels), dtype=np.float64)
    for start in range(0, n, block):
        end = min(start + block, n)
        chunk = samples_2d[start:end]
        conv = np.fft.irfft(np.fft.rfft(chunk, nfft, axis=0) * h_fft, nfft, axis=0)
        valid = min(len(conv), n - start)
        out[start : start + valid] += conv[:valid]
    return out


def measure_integrated_lufs(audio: np.ndarray, sample_rate: int) -> float:
    """Measure ITU-R BS.1770-4 integrated loudness in LUFS.

    Uses K-weighting (stage-1 high-shelf + stage-2 RLB high-pass), 400 ms
    gating blocks with 75% overlap (100 ms hop), absolute -70 LUFS gate, and
    relative -10 LU gate with unity L/R channel weights. Returns ``-inf`` for
    empty, silent, non-finite, or sub-block audio.
    """
    samples = np.asarray(audio, dtype=np.float64)
    if sample_rate <= 0 or samples.size == 0 or not np.all(np.isfinite(samples)):
        return -math.inf

    if samples.ndim == 1:
        samples_2d = samples[:, None]
    elif samples.ndim == 2:
        samples_2d = samples
    else:
        raise ValueError(f"audio must be 1D or 2D, got shape {samples.shape}")

    n, channels = samples_2d.shape
    block_size = int(round(0.4 * sample_rate))
    hop_size = max(1, int(round(0.1 * sample_rate)))
    if block_size <= 0 or n < block_size or channels == 0:
        return -math.inf

    if sample_rate >= _MIN_K_WEIGHT_SAMPLE_RATE:
        weighted = _fft_convolve_causal(samples_2d, _k_weighting_ir(sample_rate))
    else:
        weighted = samples_2d

    cumsum = np.zeros((n + 1, channels), dtype=np.float64)
    np.cumsum(weighted * weighted, axis=0, out=cumsum[1:])
    starts = np.arange(0, n - block_size + 1, hop_size)
    block_ms = (cumsum[starts + block_size] - cumsum[starts]) / float(block_size)

    if channels <= 3:
        weights = np.ones(channels, dtype=np.float64)
    else:
        weights = np.ones(channels, dtype=np.float64)
        weights[3:] = 1.41
    z_blocks = block_ms @ weights

    block_lufs = -0.691 + 10.0 * np.log10(np.maximum(z_blocks, 1e-30))
    abs_mask = (z_blocks > 0.0) & (block_lufs > -70.0)
    if not np.any(abs_mask):
        return -math.inf

    gamma_r = -0.691 + 10.0 * math.log10(float(np.mean(z_blocks[abs_mask]))) - 10.0
    rel_mask = abs_mask & (block_lufs > gamma_r)
    if not np.any(rel_mask):
        return -math.inf

    return -0.691 + 10.0 * math.log10(float(np.mean(z_blocks[rel_mask])))


@functools.lru_cache(maxsize=4)
def _true_peak_polyphase_kernels(
    oversample: int = 4, taps_per_phase: int = 12
) -> tuple[np.ndarray, ...]:
    """Fractional-delay polyphase FIR kernels (Kaiser-windowed sinc) for true-peak detection."""
    half = taps_per_phase // 2
    n = np.arange(-half + 1, half + 1, dtype=np.float64)
    beta = 5.0
    denom = float(np.i0(beta))
    kernels: list[np.ndarray] = []
    for phase in range(1, oversample):
        frac = phase / float(oversample)
        x = n - frac
        u = np.clip(x / float(half), -1.0, 1.0)
        window = np.i0(beta * np.sqrt(np.maximum(0.0, 1.0 - u * u))) / denom
        kernel = np.sinc(x) * window
        kernel /= np.sum(kernel)
        kernels.append(kernel.astype(np.float32))
    return tuple(kernels)


_BLOCK_FRAMES = 262_144


def _true_peak_envelope(samples_2d: np.ndarray) -> np.ndarray:
    """Stereo-linked 4x oversampled per-sample true-peak envelope."""
    n = len(samples_2d)
    if n == 0:
        return np.array([], dtype=np.float32)
    x = np.asarray(samples_2d, dtype=np.float32)
    if n < 4:
        return np.max(np.abs(x), axis=1).astype(np.float32, copy=True)

    kernels = _true_peak_polyphase_kernels(4, 12)
    taps = len(kernels[0])
    pad_left = taps // 2 - 1
    pad_right = taps - 1 - pad_left
    channels = x.shape[1]
    block_frames = max(1, int(_BLOCK_FRAMES))
    env = np.empty(n, dtype=np.float32)

    for start in range(0, n, block_frames):
        end = min(start + block_frames, n)
        blk_len = end - start
        src_start = max(0, start - pad_left)
        src_end = min(n, end + pad_right)
        left_zero = src_start - (start - pad_left)
        right_zero = (end + pad_right) - src_end
        if left_zero == 0 and right_zero == 0:
            padded = x[src_start:src_end]
        else:
            padded = np.zeros((blk_len + pad_left + pad_right, channels), dtype=np.float32)
            padded[left_zero : left_zero + (src_end - src_start)] = x[src_start:src_end]

        blk_env = np.max(np.abs(x[start:end]), axis=1).astype(np.float32, copy=True)
        acc = np.empty((blk_len, channels), dtype=np.float32)
        for kernel in kernels:
            acc.fill(0.0)
            for idx, coeff in enumerate(kernel):
                acc += coeff * padded[idx : idx + blk_len]
            np.maximum(blk_env, np.max(np.abs(acc), axis=1), out=blk_env)
        env[start:end] = blk_env
    return env


def measure_true_peak_db(audio: np.ndarray, sample_rate: int = 48000) -> float:
    """Measure 4x oversampled true peak in dBTP (``-inf`` for empty/silent audio)."""
    _ = sample_rate
    samples = np.asarray(audio, dtype=np.float32)
    if samples.size == 0 or not np.all(np.isfinite(samples)):
        return -math.inf
    samples_2d = samples[:, None] if samples.ndim == 1 else samples
    max_tp = float(np.max(_true_peak_envelope(samples_2d)))
    if max_tp <= 0.0:
        return -math.inf
    return 20.0 * math.log10(max_tp)


def _sliding_max_centered(values: np.ndarray, radius: int) -> np.ndarray:
    """O(N) centered sliding maximum via van Herk prefix/suffix blocks."""
    n = len(values)
    if n == 0 or radius <= 0:
        return values.copy()
    window = min(2 * radius + 1, n)
    pad_left = min(radius, window - 1)
    pad_right = window - 1 - pad_left
    padded = np.pad(values, (pad_left, pad_right), mode="edge")
    rem = len(padded) % window
    if rem:
        padded = np.pad(padded, (0, window - rem), mode="edge")
    blocks = padded.reshape(-1, window)
    prefix = np.maximum.accumulate(blocks, axis=1).reshape(-1)
    suffix = np.maximum.accumulate(blocks[:, ::-1], axis=1)[:, ::-1].reshape(-1)
    idx = np.arange(n)
    return np.maximum(suffix[idx], prefix[idx + window - 1])


def _centered_boxcar_smooth(values: np.ndarray, radius: int) -> np.ndarray:
    """O(N) centered moving average using cumulative sums."""
    n = len(values)
    if n == 0 or radius <= 0:
        return values.copy()
    r = min(radius, max(1, n - 1))
    window = 2 * r + 1
    padded = np.pad(values.astype(np.float64, copy=False), (r, r), mode="edge")
    cumsum = np.zeros(len(padded) + 1, dtype=np.float64)
    np.cumsum(padded, out=cumsum[1:])
    return (cumsum[window:] - cumsum[:-window]) / float(window)


def apply_true_peak_limiter(
    audio: np.ndarray,
    sample_rate: int,
    ceiling_dbtp: float = DEFAULT_TRUE_PEAK_DB,
    lookahead_ms: float = 5.0,
    soft_knee_db: float = 2.0,
) -> tuple[np.ndarray, float]:
    """Apply a stereo-linked 4x oversampled lookahead soft-knee true-peak limiter.

    Returns ``(limited_audio, max_gain_reduction_db)`` where
    ``max_gain_reduction_db >= 0.0`` indicates the peak attenuation applied.
    """
    samples = np.asarray(audio, dtype=np.float32)
    if samples.size == 0 or not np.all(np.isfinite(samples)):
        return samples.copy(), 0.0

    was_1d = samples.ndim == 1
    samples_2d = samples[:, None] if was_1d else samples
    ceiling_lin = 10.0 ** (ceiling_dbtp / 20.0)
    knee_db = max(0.0, float(soft_knee_db))
    knee_start_lin = 10.0 ** ((ceiling_dbtp - knee_db) / 20.0)

    env = _true_peak_envelope(samples_2d).astype(np.float64, copy=False)
    peak_env = float(np.max(env))
    if peak_env <= knee_start_lin:
        return samples.copy(), 0.0

    lookahead_samples = (
        max(1, int(round(sample_rate * (lookahead_ms / 1000.0))))
        if sample_rate > 0 and lookahead_ms > 0.0
        else 1
    )
    lookahead_samples = min(lookahead_samples, len(samples_2d))
    lookahead_peak = _sliding_max_centered(env, lookahead_samples)

    pk_db = 20.0 * np.log10(np.maximum(lookahead_peak, 1e-12))
    over_db = pk_db - ceiling_dbtp
    gr_db = np.zeros_like(over_db)
    if knee_db > 0.0:
        in_knee = (over_db > -knee_db) & (over_db < knee_db)
        x_knee = over_db[in_knee] + knee_db
        gr_db[in_knee] = -(x_knee * x_knee) / (4.0 * knee_db)
        above_knee = over_db >= knee_db
        gr_db[above_knee] = -over_db[above_knee]
    else:
        above = over_db > 0.0
        gr_db[above] = -over_db[above]

    # Two-pass boxcar smooth of radius <= lookahead/2 stays inside the
    # lookahead hold plateau, guaranteeing smooth ramps with zero overshoot.
    smooth_radius = lookahead_samples // 2
    if smooth_radius > 0 and len(samples_2d) > 2:
        gain_lin = np.power(10.0, gr_db / 20.0)
        gain_lin = _centered_boxcar_smooth(gain_lin, smooth_radius)
        gain_lin = _centered_boxcar_smooth(gain_lin, smooth_radius)
        gain_lin = np.clip(gain_lin, 1e-6, 1.0)
    else:
        gain_lin = np.power(10.0, gr_db / 20.0)

    limited = (samples_2d.astype(np.float64) * gain_lin[:, None]).astype(np.float32)

    # Final 4x true-peak check to absorb any inter-sample gain-modulation ripple.
    tp_after = float(np.max(_true_peak_envelope(limited)))
    extra_reduction_db = 0.0
    if tp_after > ceiling_lin:
        trim = ceiling_lin / tp_after
        limited = (limited.astype(np.float64) * trim).astype(np.float32)
        extra_reduction_db = -20.0 * math.log10(trim)

    min_gain = float(np.min(gain_lin))
    max_reduction_db = max(0.0, -20.0 * math.log10(max(min_gain, 1e-12))) + extra_reduction_db
    return (limited[:, 0] if was_1d else limited), max_reduction_db


def apply_tpdf_dither(
    audio: np.ndarray,
    bit_depth: int = 24,
    seed: int | None = None,
) -> np.ndarray:
    """Apply 1-LSB Triangular PDF (TPDF) dither for PCM quantization."""
    if bit_depth not in (16, 24):
        raise ValueError(f"bit_depth must be 16 or 24, got {bit_depth}")
    samples = np.asarray(audio, dtype=np.float32)
    if samples.size == 0 or not np.all(np.isfinite(samples)):
        return samples.copy()

    lsb = 1.0 / float(1 << (bit_depth - 1))
    rng = np.random.default_rng(seed)
    out = np.empty(samples.shape, dtype=np.float32)
    block_frames = max(1, int(_BLOCK_FRAMES))
    n = samples.shape[0]
    for start in range(0, n, block_frames):
        end = min(start + block_frames, n)
        blk = samples[start:end]
        u1 = rng.uniform(-0.5, 0.5, size=blk.shape)
        u2 = rng.uniform(-0.5, 0.5, size=blk.shape)
        dithered = blk.astype(np.float64) + (u1 + u2) * lsb
        out[start:end] = np.clip(dithered, -1.0, 1.0 - lsb).astype(np.float32)
    return out


def apply_master(
    audio: np.ndarray,
    sample_rate: int,
    target_lufs: float = DEFAULT_TARGET_LUFS,
    ceiling_dbtp: float = DEFAULT_TRUE_PEAK_DB,
    max_gain_db: float = MAX_MASTER_GAIN_DB,
    dither_bits: int | None = None,
    dither_seed: int | None = None,
) -> tuple[np.ndarray, MasterMetrics]:
    """Master float32 mono or stereo audio to target LUFS and true-peak ceiling.

    Pipeline: NaN/Inf guard -> BS.1770-4 integrated LUFS -> bounded linear gain
    (``±max_gain_db``) -> 4x oversampled soft-knee lookahead true-peak limiter ->
    optional one-shot loudness re-measure/makeup (max 2 iterations) -> optional
    TPDF dither.
    """
    samples = np.asarray(audio, dtype=np.float32)
    if samples.size == 0 or sample_rate <= 0:
        return samples.copy(), MasterMetrics(
            input_lufs=-math.inf,
            output_lufs=-math.inf,
            gain_db=0.0,
            true_peak_db=-math.inf,
            limiter_reduction_db=0.0,
            bypassed=True,
            warning="empty audio or invalid sample rate",
        )

    if not np.all(np.isfinite(samples)):
        return samples.copy(), MasterMetrics(
            input_lufs=-math.inf,
            output_lufs=-math.inf,
            gain_db=0.0,
            true_peak_db=-math.inf,
            limiter_reduction_db=0.0,
            bypassed=True,
            warning="non-finite audio samples",
        )

    input_lufs = measure_integrated_lufs(samples, sample_rate)

    # Reserve a tiny ceiling margin when TPDF dither will follow so dither
    # noise never nudges the final true peak above ceiling_dbtp.
    effective_ceiling = ceiling_dbtp
    if dither_bits is not None:
        lsb = 1.0 / float(1 << (dither_bits - 1))
        ceiling_lin = 10.0 ** (ceiling_dbtp / 20.0)
        dither_margin_db = max(
            0.002, 20.0 * math.log10(1.0 + (2.0 * lsb) / max(ceiling_lin, 1e-6))
        )
        effective_ceiling = ceiling_dbtp - dither_margin_db

    total_gain_db = 0.0
    working = samples.copy()
    if math.isfinite(input_lufs):
        gain_db = max(-max_gain_db, min(max_gain_db, target_lufs - input_lufs))
        total_gain_db = gain_db
        working = (working.astype(np.float64) * (10.0 ** (gain_db / 20.0))).astype(
            np.float32
        )

    limited, limiter_reduction_db = apply_true_peak_limiter(
        working,
        sample_rate=sample_rate,
        ceiling_dbtp=effective_ceiling,
    )

    # Re-measure once if limiter engagement pulled loudness below target (max 2 passes).
    output_lufs = measure_integrated_lufs(limited, sample_rate)
    if (
        math.isfinite(input_lufs)
        and math.isfinite(output_lufs)
        and limiter_reduction_db > 0.05
        and (target_lufs - output_lufs) > 0.25
    ):
        remaining_budget = max_gain_db - total_gain_db
        makeup_db = max(0.0, min(remaining_budget, target_lufs - output_lufs))
        if makeup_db > 0.1:
            total_gain_db += makeup_db
            pushed = (
                limited.astype(np.float64) * (10.0 ** (makeup_db / 20.0))
            ).astype(np.float32)
            limited, second_reduction_db = apply_true_peak_limiter(
                pushed,
                sample_rate=sample_rate,
                ceiling_dbtp=effective_ceiling,
            )
            limiter_reduction_db += second_reduction_db
            output_lufs = measure_integrated_lufs(limited, sample_rate)

    if dither_bits is not None:
        limited = apply_tpdf_dither(limited, bit_depth=dither_bits, seed=dither_seed)

    final_tp_db = measure_true_peak_db(limited, sample_rate)
    return limited, MasterMetrics(
        input_lufs=input_lufs,
        output_lufs=output_lufs,
        gain_db=total_gain_db,
        true_peak_db=final_tp_db,
        limiter_reduction_db=limiter_reduction_db,
        bypassed=False,
        warning=None,
    )


def master_audio(
    audio: np.ndarray,
    sample_rate: int,
    target_lufs: float = DEFAULT_TARGET_LUFS,
    true_peak_db: float = DEFAULT_TRUE_PEAK_DB,
    *,
    dither_bits: int | None = 24,
    dither_seed: int | None = None,
    max_gain_db: float = MAX_MASTER_GAIN_DB,
) -> np.ndarray:
    """Master audio to ``target_lufs`` and ``true_peak_db`` with optional TPDF dither."""
    mastered, _metrics = apply_master(
        audio,
        sample_rate=sample_rate,
        target_lufs=target_lufs,
        ceiling_dbtp=true_peak_db,
        max_gain_db=max_gain_db,
        dither_bits=dither_bits,
        dither_seed=dither_seed,
    )
    return mastered
