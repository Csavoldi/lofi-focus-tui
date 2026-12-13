import pytest
from pydantic import ValidationError

from lofi_focus_tui.generation.settings import VALID_OUTPUT_FORMATS, GenerationSettings


def test_generation_settings_defaults_match_expected_values():
    settings = GenerationSettings()

    assert settings.output_format == "wav"
    assert settings.inference_steps == 8
    assert settings.guidance_scale == 7.0
    assert settings.batch_size == 1
    assert settings.seed == -1
    assert settings.scheduler_type == "euler"
    assert settings.cfg_type == "apg"
    assert settings.omega_scale == 10.0
    assert settings.enable_thinking is True
    assert settings.model is None
    assert settings.audio_request_format == "wav32"


def test_generation_settings_accepts_model_override():
    settings = GenerationSettings(model="ace-step-1.5-base")

    assert settings.model == "ace-step-1.5-base"


def test_generation_settings_blank_model_normalizes_to_none():
    assert GenerationSettings(model="").model is None
    assert GenerationSettings(model="   ").model is None


def test_generation_settings_accepts_wav32_audio_request_format():
    settings = GenerationSettings(audio_request_format="wav32")

    assert settings.audio_request_format == "wav32"


def test_generation_settings_accepts_wav_audio_request_format():
    settings = GenerationSettings(audio_request_format="wav")

    assert settings.audio_request_format == "wav"


def test_generation_settings_rejects_unknown_audio_request_format():
    with pytest.raises(ValidationError):
        GenerationSettings(audio_request_format="mp3")


@pytest.mark.parametrize("output_format", ["mp3", "flac", "opus", "aac", "ogg"])
def test_non_wav_output_format_raises_value_error(output_format):
    with pytest.raises(ValidationError):
        GenerationSettings(output_format=output_format)


def test_valid_output_formats_are_accepted():
    for output_format in VALID_OUTPUT_FORMATS:
        settings = GenerationSettings(output_format=output_format)

        assert settings.output_format == output_format

    assert VALID_OUTPUT_FORMATS == ("wav",)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("inference_steps", 0),
        ("inference_steps", 101),
        ("batch_size", 0),
        ("batch_size", 9),
        ("omega_scale", -0.1),
        ("omega_scale", 20.1),
    ],
)
def test_numeric_bounds_reject_invalid_values(field, value):
    with pytest.raises(ValidationError):
        GenerationSettings(**{field: value})


def test_enable_thinking_accepts_explicit_false():
    settings = GenerationSettings(enable_thinking=False)

    assert settings.enable_thinking is False
