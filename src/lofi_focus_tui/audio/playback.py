from lofi_focus_tui.audio.normalization import apply_fade
from lofi_focus_tui.audio.player import NullPlayer, Player, inactive_meter
from lofi_focus_tui.generation.base import GenerationResult


class PlaybackManager:
    def __init__(
        self,
        player: Player | None = None,
        volume: float = 0.8,
        fade_seconds: float = 0.0,
    ) -> None:
        self.player = player or NullPlayer()
        self.volume = max(0.0, min(1.0, float(volume)))
        self.fade_seconds = fade_seconds
        self.loop = False
        self.current: GenerationResult | None = None
        self.paused = False
        self.last_error: str | None = None

    def load(self, result: GenerationResult) -> None:
        playback_audio = apply_fade(result.audio, result.sample_rate, self.fade_seconds)
        self._sync_player_loop()
        try:
            self.player.play(playback_audio, result.sample_rate, self.volume)
            self.last_error = None
        except Exception as exc:
            self.last_error = str(exc)
            try:
                self.player.stop()
            except Exception:
                pass
            self.player = NullPlayer()
            self._sync_player_loop()
            self.player.play(playback_audio, result.sample_rate, self.volume)
        self.current = result
        self.paused = False

    def set_loop(self, enabled: bool) -> bool:
        self.loop = bool(enabled)
        self._sync_player_loop()
        return self.loop

    def toggle_loop(self) -> bool:
        return self.set_loop(not self.loop)

    def _sync_player_loop(self) -> None:
        setter = getattr(self.player, "set_loop", None)
        if callable(setter):
            setter(self.loop)

    @property
    def mode(self) -> str:
        if isinstance(self.player, NullPlayer):
            return "disabled"
        return self.player.__class__.__name__.removesuffix("Player").lower()

    def pause(self) -> bool:
        if self.current is None:
            return False
        self.paused = True
        if self.player.pause() is False:
            self.paused = False
            return False
        return True

    def resume(self) -> bool:
        if self.current is None:
            return False
        if self.player.resume() is False:
            return False
        self.paused = False
        return True

    def stop(self) -> None:
        self.current = None
        self.paused = False
        self.player.stop()

    def adjust_volume(self, delta: float) -> bool:
        if self.current is None:
            return False
        self.volume = max(0.0, min(1.0, self.volume + delta))
        self.player.set_volume(self.volume)
        return True

    def seek(self, seconds: float) -> bool:
        if self.current is None:
            return False
        return self.player.seek(seconds)

    def restart(self) -> bool:
        if self.current is None:
            return False
        return self.player.restart()

    @property
    def position_seconds(self) -> float:
        return self.player.position_seconds() if self.current is not None else 0.0

    @property
    def duration_seconds(self) -> float:
        return self.player.duration_seconds() if self.current is not None else 0.0

    @property
    def sample_rate(self) -> int | None:
        """Sample rate of the loaded track, or None when nothing is loaded."""
        result = self.current
        if result is None:
            return None
        return int(result.sample_rate)

    @property
    def channels(self) -> int | None:
        """Channel count of the loaded track (1 = mono), or None when empty."""
        result = self.current
        if result is None:
            return None
        shape = getattr(result.audio, "shape", None)
        if shape is None:
            return None
        return int(shape[1]) if len(shape) > 1 else 1

    @property
    def finished(self) -> bool:
        if self.current is None or self.paused or self.loop:
            return False
        if getattr(self.player, "state", None) != "stopped":
            return False
        duration = self.duration_seconds
        return duration > 0.0 and self.position_seconds >= duration

    def meter(self, bands: int = 32, wave_points: int = 64) -> dict[str, object]:
        if self.current is None or self.paused:
            return inactive_meter()
        player_meter = getattr(self.player, "meter", None)
        if not callable(player_meter):
            return inactive_meter()
        return player_meter(bands=bands, wave_points=wave_points)
