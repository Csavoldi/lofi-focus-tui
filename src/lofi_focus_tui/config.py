import os
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from lofi_focus_tui.generation.settings import GenerationSettings

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - exercised only on Python 3.10
    import tomli as tomllib


class GenerationConfig(BaseModel):
    backend: Literal["mock", "ace-step", "ace-step-http", "runpod"] = "ace-step-http"
    output_format: Literal["wav"] = "wav"
    # ACE-Step 1.5 turbo defaults; see GenerationSettings for base/sft guidance.
    inference_steps: int = Field(default=8, ge=1, le=100)
    guidance_scale: float = Field(default=7.0, ge=0.0, le=30.0)
    batch_size: int = Field(default=1, ge=1, le=8)
    chunk_seconds: int = Field(default=600, ge=10, le=600)
    checkpoint_path: str = ""
    enable_thinking: bool = True
    # Optional model override (e.g. base checkpoint); None keeps the server default.
    model: str | None = None
    # Server audio transport: "wav32" (float32 WAV, lossless) by default;
    # "wav" for older servers that reject wav32.
    audio_request_format: Literal["wav", "wav32"] = "wav32"

    def to_settings(self, seed: int = -1) -> GenerationSettings:
        return GenerationSettings(
            output_format=self.output_format,
            inference_steps=self.inference_steps,
            guidance_scale=self.guidance_scale,
            batch_size=self.batch_size,
            seed=seed,
            enable_thinking=self.enable_thinking,
            model=self.model,
            audio_request_format=self.audio_request_format,
        )


class PlaybackConfig(BaseModel):
    volume: float = Field(default=0.8, ge=0.0, le=1.0)
    fade_seconds: float = Field(default=1.5, ge=0.0, le=10.0)


class AceStepHttpConfig(BaseModel):
    base_url: str = "http://127.0.0.1:8001"
    api_key: str = ""
    timeout_seconds: float = Field(default=1800.0, gt=0.0)


class RunPodConfig(BaseModel):
    api_key: str = ""
    gpu_type: str = "NVIDIA GeForce RTX 4090"
    template_id: str = ""
    volume_id: str = ""
    auto_destroy: bool = True


class QualityConfig(BaseModel):
    # "none" keeps the app dependency-free; "audiobox" scores every completed
    # session through the optional audiobox_aesthetics package and feeds the
    # producer rules that adjust the next prompt.
    backend: Literal["none", "audiobox"] = "none"
    excerpt_seconds: float = Field(default=60.0, gt=0.0)
    # Auto-refinement: when a finished take scores below target, regenerate
    # it with an adjusted prompt before playback, keeping the best attempt.
    # max_refinement_attempts counts TOTAL takes per session (2 = one retry).
    auto_refine: bool = True
    max_refinement_attempts: int = Field(default=2, ge=1, le=4)


class MasteringConfig(BaseModel):
    enabled: bool = True
    profile: Literal[
        "auto",
        "studio",
        "warm_tape",
        "lofi_vinyl",
        "punchy",
        "clean",
        "off",
    ] = "auto"
    backend: Literal["auto", "pedalboard", "numpy"] = "auto"
    target_lufs: float = Field(default=-14.0, ge=-24.0, le=-6.0)
    true_peak_db: float = Field(default=-1.0, ge=-6.0, le=-0.1)


class UIConfig(BaseModel):
    """Terminal UI preferences (the ``[ui]`` TOML section)."""

    show_nsfw: bool = False


class AppConfig(BaseModel):
    theme: str = "city_pop"
    ui: UIConfig = Field(default_factory=UIConfig)
    generation: GenerationConfig = Field(default_factory=GenerationConfig)
    playback: PlaybackConfig = Field(default_factory=PlaybackConfig)
    ace_step_http: AceStepHttpConfig = Field(default_factory=AceStepHttpConfig)
    runpod: RunPodConfig = Field(default_factory=RunPodConfig)
    quality: QualityConfig = Field(default_factory=QualityConfig)
    mastering: MasteringConfig = Field(default_factory=MasteringConfig)


DEFAULT_CONFIG_PATHS = [
    Path("config.toml"),
    Path.home() / ".config" / "lofi-focus-tui" / "config.toml",
]


def load_config(path: Path | None = None) -> AppConfig:
    config_path = _resolve_config_path(path)
    data: dict[str, Any] = {}
    if config_path is not None:
        with config_path.open("rb") as config_file:
            data = tomllib.load(config_file)

    config = AppConfig.model_validate(data)
    overrides: dict[str, Any] = {}
    if backend := os.environ.get("LOFI_BACKEND"):
        overrides["backend"] = backend
    if checkpoint_path := os.environ.get("ACESTEP_CHECKPOINT_PATH"):
        overrides["checkpoint_path"] = checkpoint_path
    if overrides:
        data = config.model_dump()
        data["generation"].update(overrides)
        config = AppConfig.model_validate(data)
    return config


def _resolve_config_path(path: Path | None) -> Path | None:
    if path is not None:
        if path.exists():
            return path
    for default_path in DEFAULT_CONFIG_PATHS:
        if default_path.exists():
            return default_path
    return None
