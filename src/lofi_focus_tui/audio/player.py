from __future__ import annotations

import functools
import importlib
import importlib.util
import math
from typing import Protocol

import numpy as np

try:  # scipy is an optional accelerator; the scalar recurrence is the fallback.
    from scipy.signal import lfilter as _scipy_lfilter
except ImportError:  # pragma: no cover - only when scipy is not installed
    _scipy_lfilter = None


def inactive_meter() -> dict[str, object]:
    """Return an empty inactive audio meter payload."""
    return {
        "active": False,
        "bands": [],
        "wave": [],
        "wave_r": [],
        "rms": 0.0,
        "peak": 0.0,
        "rms_l": 0.0,
        "rms_r": 0.0,
        "peak_l": 0.0,
        "peak_r": 0.0,
        "corr": 1.0,
    }


# Oscilloscope trigger pre-filter: a causal one-pole lowpass at this fraction
# of the sample rate smooths single-sample crackle impulses without blurring
# the waveform itself (the displayed trace stays unfiltered).
_SCOPE_CUTOFF_RATIO = 0.02
_SCOPE_FILTER_ALPHA = 1.0 - math.exp(-2.0 * math.pi * _SCOPE_CUTOFF_RATIO)

# Soft AGC bounds for the oscilloscope trace: quiet ambient tracks get boosted
# up to 4x, mastered/loaded tracks stay at unity gain so nothing clips.
_AGC_MIN_GAIN = 1.0
_AGC_MAX_GAIN = 4.0
_AGC_TARGET = 0.7


@functools.lru_cache(maxsize=8)
def _hann_window(size: int) -> np.ndarray:
    return np.hanning(size).astype(np.float32)


@functools.lru_cache(maxsize=16)
def _log_band_hz_edges(
    sample_rate: int, fft_size: int, bands: int
) -> tuple[tuple[float, float], ...]:
    """Log-spaced spectrum band edges in Hz (fractional bins are resolved later)."""
    low_hz = 35.0
    high_hz = min(14000.0, max(low_hz * 1.5, sample_rate * 0.48))
    freqs = np.geomspace(low_hz, high_hz, bands + 1)
    return tuple((float(freqs[i]), float(freqs[i + 1])) for i in range(bands))


def _interp_spectrum_at(spec: np.ndarray, position: float) -> float:
    """Linearly interpolate ``spec`` at fractional bin ``position``.

    Used for bands narrower than one FFT bin width: interpolating across the
    two adjacent bins keeps neighbouring low-frequency bands (e.g. 35-120 Hz
    bass) distinct instead of collapsing them onto the same integer bin.
    """
    if spec.size == 0:
        return 0.0
    if spec.size == 1:
        return float(spec[0])
    clamped = min(max(position, 0.0), float(spec.size - 1))
    lo = int(math.floor(clamped))
    hi = min(lo + 1, spec.size - 1)
    frac = clamped - lo
    return float(spec[lo] * (1.0 - frac) + spec[hi] * frac)


def _one_pole_lowpass(
    samples: np.ndarray, alpha: float = _SCOPE_FILTER_ALPHA
) -> np.ndarray:
    """Causal one-pole IIR lowpass: ``y[n] = y[n-1] + alpha * (x[n] - y[n-1])``.

    Vectorized with ``scipy.signal.lfilter`` when scipy is installed. The
    filter is seeded with ``zi = [x[0] * (1 - alpha)]`` so the first output is
    ``y[0] = x[0]``, matching the scalar recurrence bit for bit. Falls back to
    the explicit scalar recurrence when scipy is unavailable.
    """
    if samples.size == 0:
        return np.empty(0, dtype=np.float32)
    data = np.asarray(samples, dtype=np.float64)
    if _scipy_lfilter is not None:
        # y[n] = alpha * x[n] + (1 - alpha) * y[n - 1]; b/a encode that
        # recursion and zi primes the state so y[0] == x[0].
        b = np.array([alpha], dtype=np.float64)
        a = np.array([1.0, -(1.0 - alpha)], dtype=np.float64)
        zi = np.array([float(data[0]) * (1.0 - alpha)], dtype=np.float64)
        return _scipy_lfilter(b, a, data, zi=zi)[0].astype(np.float32)
    output = np.empty(data.shape, dtype=np.float32)
    previous = float(data[0])
    output[0] = previous
    for index in range(1, data.size):
        previous += alpha * (float(data[index]) - previous)
        output[index] = previous
    return output


def _steepest_rising_crossing(filtered: np.ndarray, search_limit: int) -> int:
    """Index of the steepest rising zero crossing in ``filtered[:search_limit]``.

    Returns 0 when no crossing exists. Selecting the steepest crossing instead
    of the first one rejects crackle jitter: small impulses near the window
    start produce shallow crossings, while the waveform's true crossing is
    steep and wins. Vectorized: rising edges come from a boolean mask plus
    ``np.flatnonzero``; ``np.argmax`` keeps the first maximal slope, matching
    the original strict ``>`` scan.
    """
    limit = min(filtered.size, max(1, int(search_limit)))
    if limit < 2:
        return 0
    crossings = np.flatnonzero(
        (filtered[: limit - 1] <= 0.0) & (filtered[1:limit] > 0.0)
    )
    if crossings.size == 0:
        return 0
    slopes = filtered[crossings + 1] - filtered[crossings]
    return int(crossings[int(np.argmax(slopes))] + 1)


def _soft_agc_gain(window_peak: float) -> float:
    """Bounded soft AGC gain for the oscilloscope trace (1.0x .. 4.0x).

    A smoothstep between the bounds gives a gentle knee: silence and already
    mastered material stay at unity gain, quiet ambient tracks ramp up toward
    4x so the visualizer stays expressive without clipping.
    """
    if window_peak <= 1e-6:
        return _AGC_MIN_GAIN
    raw = _AGC_TARGET / float(window_peak)
    if raw <= _AGC_MIN_GAIN:
        return _AGC_MIN_GAIN
    if raw >= _AGC_MAX_GAIN:
        return _AGC_MAX_GAIN
    span = _AGC_MAX_GAIN - _AGC_MIN_GAIN
    t = (raw - _AGC_MIN_GAIN) / span
    return _AGC_MIN_GAIN + span * (t * t * (3.0 - 2.0 * t))


def _stereo_correlation(left: np.ndarray, right: np.ndarray) -> float:
    """Pearson correlation of two channels, clamped to [-1, 1].

    Returns 1.0 when either channel is silent (zero variance) or when the
    signals are too short to correlate, matching the "1.0 when silent/mono"
    frontend contract.
    """
    size = min(left.size, right.size)
    if size < 2:
        return 1.0
    left_centered = left[:size] - left[:size].mean()
    right_centered = right[:size] - right[:size].mean()
    denominator = float(
        np.sqrt(
            np.sum(left_centered * left_centered)
            * np.sum(right_centered * right_centered)
        )
    )
    if denominator <= 1e-12:
        return 1.0
    value = float(np.sum(left_centered * right_centered)) / denominator
    return max(-1.0, min(1.0, value))


def _trace_values(segment: np.ndarray, wave_points: int, gain: float) -> list[float]:
    """Resample a triggered scope segment to ``wave_points`` samples in [-1, 1]."""
    if segment.size == 0:
        return [0.0] * wave_points
    if segment.size == 1:
        val = round(max(-1.0, min(1.0, float(segment[0]) * gain)), 3)
        return [val] * wave_points
    src_x = np.linspace(0.0, 1.0, segment.size, dtype=np.float32)
    dst_x = np.linspace(0.0, 1.0, wave_points, dtype=np.float32)
    resampled = np.clip(np.interp(dst_x, src_x, segment) * gain, -1.0, 1.0)
    return [round(float(v), 3) for v in resampled]


def compute_audio_meter(
    audio: np.ndarray | None,
    sample_rate: int | None,
    frame: int,
    *,
    volume: float = 1.0,
    loop: bool = False,
    bands: int = 32,
    wave_points: int = 64,
    fft_size: int = 4096,
) -> dict[str, object]:
    """Compute log-frequency spectrum bands and a triggered oscilloscope trace.

    Beyond the legacy mono fields (``bands``/``wave``/``rms``/``peak``) the
    payload carries per-channel data for stereo frontends: ``wave_r``,
    ``rms_l``/``rms_r``, ``peak_l``/``peak_r`` and ``corr`` (Pearson
    correlation, 1.0 when silent or mono). The scope trigger locks onto the
    steepest rising zero crossing of a one-pole lowpassed copy of the window
    so crackle jitter cannot destabilize the trace, and a bounded soft AGC
    keeps quiet ambient tracks expressive without clipping mastered ones.
    """
    if (
        audio is None
        or sample_rate is None
        or sample_rate <= 0
        or len(audio) == 0
        or bands <= 0
        or wave_points <= 0
    ):
        return inactive_meter()

    samples = np.asarray(audio, dtype=np.float32)
    total = len(samples)
    frame_idx = int(frame)
    vol = np.float32(max(0.0, min(1.0, float(volume))))

    if loop:
        indices = np.arange(frame_idx - fft_size, frame_idx, dtype=np.int64) % total
        window_raw = samples[indices]
        live_raw = window_raw
    elif frame_idx <= 0:
        chunk = samples[: min(total, fft_size)]
        live_raw = chunk
        if len(chunk) < fft_size:
            pad_shape = (fft_size - len(chunk), *samples.shape[1:])
            window_raw = np.concatenate([chunk, np.zeros(pad_shape, dtype=np.float32)], axis=0)
        else:
            window_raw = chunk
    else:
        stop = min(total, frame_idx)
        start = max(0, stop - fft_size)
        chunk = samples[start:stop]
        live_raw = chunk
        if len(chunk) < fft_size:
            pad_shape = (fft_size - len(chunk), *samples.shape[1:])
            window_raw = np.concatenate([np.zeros(pad_shape, dtype=np.float32), chunk], axis=0)
        else:
            window_raw = chunk

    stereo = window_raw.ndim > 1 and window_raw.shape[1] >= 2
    mono = (
        window_raw.mean(axis=1, dtype=np.float32)
        if window_raw.ndim > 1
        else window_raw.astype(np.float32, copy=False)
    ) * vol
    live_mono = (
        live_raw.mean(axis=1, dtype=np.float32)
        if live_raw.ndim > 1
        else live_raw.astype(np.float32, copy=False)
    ) * vol

    if live_mono.size > 0:
        rms_val = min(1.0, float(np.sqrt(np.mean(live_mono * live_mono))))
        peak_val = min(1.0, float(np.max(np.abs(live_mono))))
    else:
        rms_val = 0.0
        peak_val = 0.0

    # Per-channel levels for stereo frontends; mono collapses to the mixed
    # values with correlation pinned at 1.0.
    if stereo:
        live_left = live_raw[:, 0] * vol
        live_right = live_raw[:, 1] * vol
        if live_left.size > 0:
            rms_l = min(1.0, float(np.sqrt(np.mean(live_left * live_left))))
            rms_r = min(1.0, float(np.sqrt(np.mean(live_right * live_right))))
            peak_l = min(1.0, float(np.max(np.abs(live_left))))
            peak_r = min(1.0, float(np.max(np.abs(live_right))))
            corr = _stereo_correlation(live_left, live_right)
        else:
            rms_l = rms_r = rms_val
            peak_l = peak_r = peak_val
            corr = 1.0
    else:
        rms_l = rms_r = rms_val
        peak_l = peak_r = peak_val
        corr = 1.0

    hann = _hann_window(fft_size)
    norm_scale = 2.0 / float(np.sum(hann))
    spec = np.abs(np.fft.rfft(mono * hann)) * norm_scale
    max_bin = fft_size // 2
    hz_per_bin = float(sample_rate) / float(fft_size)
    edges = _log_band_hz_edges(sample_rate, fft_size, bands)
    denom = max(1, bands - 1)
    band_values: list[float] = []
    for i, (lo_hz, hi_hz) in enumerate(edges):
        lo_bin = lo_hz / hz_per_bin
        hi_bin = hi_hz / hz_per_bin
        if hi_bin - lo_bin < 1.0:
            # Band narrower than one FFT bin: interpolate across the adjacent
            # bins at the band centre so low bass bands stay separated.
            band_rms = _interp_spectrum_at(spec, 0.5 * (lo_bin + hi_bin))
        else:
            lo = max(1, min(max_bin - 1, int(math.floor(lo_bin))))
            hi = max(lo + 1, min(max_bin + 1, int(math.ceil(hi_bin))))
            segment = spec[lo:hi]
            band_rms = float(np.sqrt(np.mean(segment * segment))) if segment.size else 0.0
        db = 20.0 * math.log10(max(band_rms, 1e-7))
        tilt_db = 8.0 * (i / denom)
        norm = (db + tilt_db + 56.0) / 48.0
        band_values.append(round(max(0.0, min(1.0, norm)), 3))

    # Soft AGC level reference: loudest analysis-window channel (stereo uses
    # the per-channel peak so anti-phase content is not missed by the mix).
    if stereo:
        window_peak = float(vol) * max(
            float(np.max(np.abs(window_raw[:, 0]))),
            float(np.max(np.abs(window_raw[:, 1]))),
        )
    else:
        window_peak = float(np.max(np.abs(mono))) if mono.size else 0.0
    agc_gain = _soft_agc_gain(window_peak)

    if len(live_mono) >= 2:
        osc_source = live_mono
        osc_right = live_raw[:, 1] * vol if stereo else None
    else:
        osc_source = mono
        osc_right = window_raw[:, 1] * vol if stereo else None
    osc_len = max(
        min(len(osc_source), wave_points),
        min(len(osc_source), int(sample_rate * 0.02)),
    )
    osc_slice = osc_source[-osc_len:] if osc_len > 0 else osc_source
    right_slice = osc_right[-osc_len:] if osc_right is not None else None
    # Trigger on a lowpassed copy: single-sample crackle impulses get smoothed
    # away, and the steepest rising crossing wins over shallow jitter.
    filtered = _one_pole_lowpass(osc_slice)
    trigger = _steepest_rising_crossing(filtered, max(1, len(osc_slice) // 3))
    span = max(wave_points, osc_len // 2)
    triggered = osc_slice[trigger : trigger + span]
    if len(triggered) < 2:
        triggered = osc_slice
    wave_out = _trace_values(triggered, wave_points, agc_gain)
    if right_slice is None:
        wave_r_out = list(wave_out)
    else:
        triggered_r = right_slice[trigger : trigger + span]
        if len(triggered_r) < 2:
            triggered_r = right_slice
        wave_r_out = _trace_values(triggered_r, wave_points, agc_gain)

    return {
        "active": True,
        "bands": band_values,
        "wave": wave_out,
        "wave_r": wave_r_out,
        "rms": round(rms_val, 4),
        "peak": round(peak_val, 4),
        "rms_l": round(rms_l, 4),
        "rms_r": round(rms_r, 4),
        "peak_l": round(peak_l, 4),
        "peak_r": round(peak_r, 4),
        "corr": round(corr, 4),
    }


class Player(Protocol):
    def play(self, audio: np.ndarray, sample_rate: int, volume: float = 1.0) -> None:
        ...

    def pause(self) -> bool:
        ...

    def resume(self) -> bool:
        ...

    def stop(self) -> None:
        ...

    def set_volume(self, volume: float) -> None:
        ...

    def seek(self, seconds: float) -> bool:
        ...

    def restart(self) -> bool:
        ...

    def position_seconds(self) -> float:
        ...

    def duration_seconds(self) -> float:
        ...


class NullPlayer:
    def __init__(self) -> None:
        self.audio: np.ndarray | None = None
        self.sample_rate: int | None = None
        self.volume = 1.0
        self.loop = False
        self._frame = 0
        self.state = "stopped"

    def play(self, audio: np.ndarray, sample_rate: int, volume: float = 1.0) -> None:
        self.audio = np.array(audio, copy=True)
        self.sample_rate = sample_rate
        self.volume = max(0.0, min(1.0, float(volume)))
        self._frame = 0
        self.state = "playing"

    def pause(self) -> bool:
        self.state = "paused"
        return True

    def resume(self) -> bool:
        self.state = "playing"
        return True

    def stop(self) -> None:
        self.state = "stopped"

    def set_volume(self, volume: float) -> None:
        self.volume = max(0.0, min(1.0, float(volume)))

    def set_loop(self, enabled: bool) -> None:
        self.loop = bool(enabled)

    def seek(self, seconds: float) -> bool:
        if self.audio is None or self.sample_rate is None:
            return False
        self._frame = max(
            0,
            min(len(self.audio), self._frame + int(seconds * self.sample_rate)),
        )
        return True

    def restart(self) -> bool:
        if self.audio is None:
            return False
        self._frame = 0
        self.state = "playing"
        return True

    def position_seconds(self) -> float:
        if self.sample_rate is None:
            return 0.0
        return self._frame / self.sample_rate

    def duration_seconds(self) -> float:
        if self.audio is None or self.sample_rate is None:
            return 0.0
        return len(self.audio) / self.sample_rate

    def meter(self, bands: int = 32, wave_points: int = 64) -> dict[str, object]:
        if self.state != "playing" or self.audio is None or self.sample_rate is None:
            return inactive_meter()
        return compute_audio_meter(
            self.audio,
            self.sample_rate,
            self._frame,
            volume=self.volume,
            loop=self.loop,
            bands=bands,
            wave_points=wave_points,
        )


class SoundDevicePlayer:
    def __init__(self) -> None:
        self._audio: np.ndarray | None = None
        self._sample_rate: int | None = None
        self._frame = 0
        self._volume = 1.0
        self._loop = False
        self._stream = None
        self.state = "stopped"

    def play(self, audio: np.ndarray, sample_rate: int, volume: float = 1.0) -> None:
        self.stop()
        self._audio = self._prepare_audio(audio)
        self._sample_rate = sample_rate
        self._volume = max(0.0, min(1.0, float(volume)))
        self._frame = 0
        self._start_stream()

    def pause(self) -> bool:
        self._close_stream()
        self.state = "paused"
        return True

    def resume(self) -> bool:
        if self._audio is None or self._sample_rate is None:
            return False
        if self._frame >= len(self._audio):
            return False
        self._start_stream()
        return True

    def stop(self) -> None:
        self._close_stream()
        self._audio = None
        self._sample_rate = None
        self._frame = 0
        self._volume = 1.0
        self.state = "stopped"

    def set_volume(self, volume: float) -> None:
        self._volume = max(0.0, min(1.0, float(volume)))

    def set_loop(self, enabled: bool) -> None:
        self._loop = bool(enabled)

    def seek(self, seconds: float) -> bool:
        if self._audio is None or self._sample_rate is None:
            return False
        self._frame = max(
            0,
            min(len(self._audio), self._frame + int(seconds * self._sample_rate)),
        )
        if self.state == "playing":
            self._start_stream()
        return True

    def restart(self) -> bool:
        if self._audio is None or self._sample_rate is None:
            return False
        self._frame = 0
        if self.state == "playing":
            self._start_stream()
        else:
            self.state = "paused"
        return True

    def position_seconds(self) -> float:
        if self._sample_rate is None:
            return 0.0
        return self._frame / self._sample_rate

    def duration_seconds(self) -> float:
        if self._audio is None or self._sample_rate is None:
            return 0.0
        return len(self._audio) / self._sample_rate

    def meter(self, bands: int = 32, wave_points: int = 64) -> dict[str, object]:
        audio = self._audio
        sample_rate = self._sample_rate
        frame = self._frame
        state = self.state
        volume = self._volume
        loop = self._loop
        if state != "playing" or audio is None or sample_rate is None:
            return inactive_meter()
        return compute_audio_meter(
            audio,
            sample_rate,
            frame,
            volume=volume,
            loop=loop,
            bands=bands,
            wave_points=wave_points,
        )

    @staticmethod
    def available() -> bool:
        try:
            return importlib.util.find_spec("sounddevice") is not None
        except (ImportError, ValueError):
            return False

    def _sounddevice(self):
        return importlib.import_module("sounddevice")

    @staticmethod
    def _prepare_audio(audio: np.ndarray) -> np.ndarray:
        output = np.asarray(audio, dtype=np.float32)
        if output.ndim == 1:
            output = output.reshape(-1, 1)
        return np.ascontiguousarray(output, dtype=np.float32)

    def _start_stream(self) -> None:
        if self._audio is None or self._sample_rate is None:
            return
        self._close_stream()
        sounddevice = self._sounddevice()
        self._stream = sounddevice.OutputStream(
            samplerate=self._sample_rate,
            channels=self._audio.shape[1],
            dtype="float32",
            callback=self._write_audio,
        )
        try:
            self._stream.start()
        except Exception:
            self._close_stream()
            raise
        self.state = "playing"

    def _write_audio(self, outdata, frames: int, time, status) -> None:
        del time, status
        if self._audio is None or len(self._audio) == 0:
            outdata[:] = 0
            raise self._sounddevice().CallbackStop()
        total = len(self._audio)
        volume = np.float32(self._volume)
        if not self._loop:
            start = self._frame
            stop = min(start + frames, total)
            chunk = self._audio[start:stop]
            outdata[: len(chunk)] = chunk * volume
            if len(chunk) < frames:
                outdata[len(chunk) :] = 0
            self._frame = stop
            if stop >= total:
                self.state = "stopped"
                raise self._sounddevice().CallbackStop()
            return
        written = 0
        while written < frames:
            start = self._frame % total
            take = min(frames - written, total - start)
            outdata[written : written + take] = self._audio[start : start + take] * volume
            written += take
            self._frame = (start + take) % total

    def _close_stream(self) -> None:
        if self._stream is None:
            return
        self._stream.stop()
        self._stream.close()
        self._stream = None
