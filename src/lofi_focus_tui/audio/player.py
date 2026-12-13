from __future__ import annotations

import functools
import importlib
import importlib.util
import math
from typing import Protocol

import numpy as np


def inactive_meter() -> dict[str, object]:
    """Return an empty inactive audio meter payload."""
    return {"active": False, "bands": [], "wave": [], "rms": 0.0, "peak": 0.0}


@functools.lru_cache(maxsize=8)
def _hann_window(size: int) -> np.ndarray:
    return np.hanning(size).astype(np.float32)


@functools.lru_cache(maxsize=16)
def _log_band_edges(
    sample_rate: int, fft_size: int, bands: int
) -> tuple[tuple[int, int], ...]:
    max_bin = fft_size // 2
    low_hz = 35.0
    high_hz = min(14000.0, max(low_hz * 1.5, sample_rate * 0.48))
    freqs = np.geomspace(low_hz, high_hz, bands + 1)
    hz_per_bin = sample_rate / float(fft_size)
    edges: list[tuple[int, int]] = []
    for i in range(bands):
        lo = max(1, min(max_bin - 1, int(math.floor(freqs[i] / hz_per_bin))))
        hi = max(lo + 1, min(max_bin + 1, int(math.ceil(freqs[i + 1] / hz_per_bin))))
        edges.append((lo, hi))
    return tuple(edges)


def compute_audio_meter(
    audio: np.ndarray | None,
    sample_rate: int | None,
    frame: int,
    *,
    volume: float = 1.0,
    loop: bool = False,
    bands: int = 32,
    wave_points: int = 64,
    fft_size: int = 2048,
) -> dict[str, object]:
    """Compute log-frequency spectrum bands and a triggered oscilloscope trace."""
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

    hann = _hann_window(fft_size)
    norm_scale = 2.0 / float(np.sum(hann))
    spec = np.abs(np.fft.rfft(mono * hann)) * norm_scale
    edges = _log_band_edges(sample_rate, fft_size, bands)
    denom = max(1, bands - 1)
    band_values: list[float] = []
    for i, (lo, hi) in enumerate(edges):
        segment = spec[lo:hi]
        band_rms = float(np.sqrt(np.mean(segment * segment))) if segment.size else 0.0
        db = 20.0 * math.log10(max(band_rms, 1e-7))
        tilt_db = 8.0 * (i / denom)
        norm = (db + tilt_db + 56.0) / 48.0
        band_values.append(round(max(0.0, min(1.0, norm)), 3))

    osc_source = live_mono if len(live_mono) >= 2 else mono
    osc_len = max(
        min(len(osc_source), wave_points),
        min(len(osc_source), int(sample_rate * 0.02)),
    )
    osc_slice = osc_source[-osc_len:] if osc_len > 0 else osc_source
    trigger = 0
    search_limit = max(1, len(osc_slice) // 3)
    for k in range(1, search_limit):
        if osc_slice[k - 1] <= 0.0 < osc_slice[k]:
            trigger = k
            break
    span = max(wave_points, osc_len // 2)
    triggered = osc_slice[trigger : trigger + span]
    if len(triggered) < 2:
        triggered = osc_slice
    if len(triggered) == 0:
        wave_out = [0.0] * wave_points
    elif len(triggered) == 1:
        val = round(max(-1.0, min(1.0, float(triggered[0]) * 1.8)), 3)
        wave_out = [val] * wave_points
    else:
        src_x = np.linspace(0.0, 1.0, len(triggered), dtype=np.float32)
        dst_x = np.linspace(0.0, 1.0, wave_points, dtype=np.float32)
        resampled = np.clip(np.interp(dst_x, src_x, triggered) * 1.8, -1.0, 1.0)
        wave_out = [round(float(v), 3) for v in resampled]

    return {
        "active": True,
        "bands": band_values,
        "wave": wave_out,
        "rms": round(rms_val, 4),
        "peak": round(peak_val, 4),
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
