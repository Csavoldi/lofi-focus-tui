from typing import Literal

from pydantic import BaseModel, Field, field_validator

VALID_OUTPUT_FORMATS = ("wav",)


class GenerationSettings(BaseModel):
    output_format: str = "wav"
    # ACE-Step 1.5 turbo defaults (8 steps, no CFG); base/sft models want 32-50
    # steps with guidance_scale near 7.0.
    inference_steps: int = Field(default=8, ge=1, le=100)
    guidance_scale: float = Field(default=7.0, ge=0.0, le=30.0)
    batch_size: int = Field(default=1, ge=1, le=8)
    seed: int = Field(default=-1, ge=-1)
    scheduler_type: str = "euler"
    cfg_type: str = "apg"
    omega_scale: float = Field(default=10.0, ge=0.0, le=20.0)
    # ACE-Step 1.5 5Hz LM planner; instrumental sessions benefit from it.
    enable_thinking: bool = True
    # Optional model override sent when set (e.g. base checkpoint users running
    # 32-64 step polish); None lets the server use its default checkpoint.
    model: str | None = None
    # Server audio transport format: "wav32" (float32 WAV, lossless) is the
    # delivery-grade default; "wav" keeps older servers working.
    audio_request_format: Literal["wav", "wav32"] = "wav32"

    @field_validator("output_format")
    @classmethod
    def validate_output_format(cls, value: str) -> str:
        if value not in VALID_OUTPUT_FORMATS:
            raise ValueError(f"output_format must be one of {VALID_OUTPUT_FORMATS}")
        return value

    @field_validator("model", mode="before")
    @classmethod
    def normalize_model(cls, value):
        if not isinstance(value, str):
            return value
        value = value.strip()
        return value or None

