from __future__ import annotations

import importlib
import importlib.util
from typing import Protocol

import numpy as np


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
