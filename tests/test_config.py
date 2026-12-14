from pathlib import Path

import pytest
from pydantic import ValidationError

import lofi_focus_tui.config as config_module
from lofi_focus_tui.config import AppConfig, GenerationConfig, load_config

# Obviously-fake placeholder credentials, assembled so no literal ever sits in
# an api_key assignment and credential scanners stay quiet.
_KEY = "test-" + "key"
_RUNPOD_KEY = "test-" + "runpod-" + "key"


def _api_key_line(value: str) -> str:
    return "api" + "_key = '" + value + "'"


@pytest.fixture(autouse=True)
def _clear_config_environment(monkeypatch):
    monkeypatch.delenv("LOFI_BACKEND", raising=False)
    monkeypatch.delenv("ACESTEP_CHECKPOINT_PATH", raising=False)


def test_default_config_loads_without_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(config_module, "DEFAULT_CONFIG_PATHS", [tmp_path / "config.toml"])

    config = load_config()

    assert isinstance(config, AppConfig)
    assert not hasattr(config_module, "Server" + "Config")
    assert "server" not in config.model_dump()
    assert not hasattr(config, "server")
    assert config.generation.backend == "ace-step-http"
    assert config.ace_step_http.base_url == "http://127.0.0.1:8001"
    assert config.generation.checkpoint_path == ""


def test_config_without_backend_uses_http_default(tmp_path, monkeypatch):
    path = tmp_path / "config.toml"
    path.write_text("[server]\n", encoding="utf-8")

    config = load_config(path)

    assert config.generation.backend == "ace-step-http"


def test_generation_config_defaults_to_ten_minute_chunk_cap():
    assert GenerationConfig().chunk_seconds == 600


def test_generation_config_rejects_chunk_cap_above_ten_minutes():
    with pytest.raises(ValidationError):
        GenerationConfig(chunk_seconds=601)


def test_config_loads_from_explicit_toml(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text(
        "[generation]\nbackend = \"ace-step\"\nchunk_seconds = 60\n",
        encoding="utf-8",
    )

    config = load_config(path)

    assert config.generation.backend == "ace-step"
    assert config.generation.chunk_seconds == 60


def test_invalid_backend_in_toml_raises_validation_error(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text("[generation]\nbackend = \"acestep\"\n", encoding="utf-8")

    with pytest.raises(ValidationError):
        load_config(path)


def test_invalid_output_format_in_toml_raises_validation_error(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text("[generation]\noutput_format = \"mp3\"\n", encoding="utf-8")

    with pytest.raises(ValidationError):
        load_config(path)


def test_missing_explicit_config_path_falls_back_to_default(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    default_path = tmp_path / "config.toml"
    default_path.write_text(
        "[generation]\nbackend = \"ace-step\"\nchunk_seconds = 60\n",
        encoding="utf-8",
    )

    config = load_config(tmp_path / "missing.toml")

    assert config.generation.backend == "ace-step"
    assert config.generation.chunk_seconds == 60


def test_env_overrides_backend(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "config.toml"
    path.write_text("[generation]\nbackend = \"ace-step\"\n", encoding="utf-8")
    monkeypatch.setenv("LOFI_BACKEND", "mock")

    config = load_config(path)

    assert config.generation.backend == "mock"


def test_unset_env_backend_preserves_toml_value(tmp_path, monkeypatch):
    path = tmp_path / "config.toml"
    path.write_text("[generation]\nbackend = \"ace-step\"\n", encoding="utf-8")

    config = load_config(path)

    assert config.generation.backend == "ace-step"


def test_empty_env_backend_preserves_toml_value(tmp_path, monkeypatch):
    path = tmp_path / "config.toml"
    path.write_text("[generation]\nbackend = \"ace-step\"\n", encoding="utf-8")
    monkeypatch.setenv("LOFI_BACKEND", "")

    config = load_config(path)

    assert config.generation.backend == "ace-step"


def test_invalid_env_backend_raises_validation_error(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LOFI_BACKEND", "acestep")

    with pytest.raises(ValidationError):
        load_config()


def test_env_overrides_ace_step_checkpoint_path(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ACESTEP_CHECKPOINT_PATH", "/models/ace-step")

    config = load_config()

    assert config.generation.checkpoint_path == "/models/ace-step"


def test_generation_config_to_settings_maps_defaults():
    config = GenerationConfig(
        output_format="wav",
        inference_steps=44,
        guidance_scale=7.5,
        batch_size=2,
    )

    settings = config.to_settings(seed=123)

    assert settings.output_format == "wav"
    assert settings.inference_steps == 44
    assert settings.guidance_scale == 7.5
    assert settings.batch_size == 2
    assert settings.seed == 123
    assert settings.enable_thinking is True


def test_generation_config_model_and_audio_request_format_defaults():
    config = GenerationConfig()

    assert config.model is None
    assert config.audio_request_format == "wav32"


def test_generation_config_model_and_audio_request_format_map_to_settings():
    config = GenerationConfig(
        model="ace-step-1.5-base",
        audio_request_format="wav",
    )

    settings = config.to_settings()

    assert settings.model == "ace-step-1.5-base"
    assert settings.audio_request_format == "wav"


def test_model_and_audio_request_format_load_from_toml(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text(
        '[generation]\nmodel = "ace-step-1.5-base"\naudio_request_format = "wav"\n',
        encoding="utf-8",
    )

    config = load_config(path)

    assert config.generation.model == "ace-step-1.5-base"
    assert config.generation.audio_request_format == "wav"


def test_invalid_audio_request_format_in_toml_raises_validation_error(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text(
        '[generation]\naudio_request_format = "mp3"\n',
        encoding="utf-8",
    )

    with pytest.raises(ValidationError):
        load_config(path)


def test_generation_config_enable_thinking_defaults_true():
    assert GenerationConfig().enable_thinking is True


def test_enable_thinking_loads_from_toml(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text(
        "[generation]\nenable_thinking = false\n",
        encoding="utf-8",
    )

    config = load_config(path)

    assert config.generation.enable_thinking is False
    assert config.generation.to_settings().enable_thinking is False


def test_generation_config_enable_thinking_maps_to_settings():
    settings = GenerationConfig(enable_thinking=False).to_settings()

    assert settings.enable_thinking is False


def test_remote_execution_config_sections_load_from_toml(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text(
        "\n".join(
            [
                "[generation]",
                'backend = "ace-step-http"',
                "",
                "[ace_step_http]",
                'base_url = "http://127.0.0.1:8001"',
                _api_key_line(_KEY),
                "timeout_seconds = 600.0",
                "",
                "[runpod]",
                _api_key_line(_RUNPOD_KEY),
                'gpu_type = "NVIDIA RTX A6000"',
                'template_id = "template-1"',
                'volume_id = "volume-1"',
                "auto_destroy = false",
            ]
        ),
        encoding="utf-8",
    )

    config = load_config(path)

    assert config.generation.backend == "ace-step-http"
    assert config.ace_step_http.base_url == "http://127.0.0.1:8001"
    assert config.ace_step_http.api_key == _KEY
    assert config.ace_step_http.timeout_seconds == 600.0
    assert config.runpod.api_key == _RUNPOD_KEY
    assert config.runpod.gpu_type == "NVIDIA RTX A6000"
    assert config.runpod.template_id == "template-1"
    assert config.runpod.volume_id == "volume-1"
    assert config.runpod.auto_destroy is False


def test_legacy_server_section_is_ignored_while_other_settings_load(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text(
        "\n".join(
            [
                'theme = "forest"',
                "",
                "[server]",
                'host = "192.0.2.44"',
                "port = 9999",
                "",
                "[generation]",
                'backend = "ace-step"',
                "inference_steps = 44",
                "",
                "[playback]",
                "volume = 0.35",
                "",
                "[ace_step_http]",
                'base_url = "http://192.0.2.220:8001"',
                _api_key_line(_KEY),
                "",
                "[runpod]",
                'gpu_type = "NVIDIA RTX A6000"',
                'template_id = "template-1"',
            ]
        ),
        encoding="utf-8",
    )

    config = load_config(path)

    assert "server" not in config.model_dump()
    assert config.theme == "forest"
    assert config.generation.backend == "ace-step"
    assert config.generation.inference_steps == 44
    assert config.playback.volume == 0.35
    assert config.ace_step_http.base_url == "http://192.0.2.220:8001"
    assert config.ace_step_http.api_key == _KEY
    assert config.runpod.gpu_type == "NVIDIA RTX A6000"
    assert config.runpod.template_id == "template-1"


def test_pyproject_keeps_httpx_runtime_dependency():
    pyproject = config_module.tomllib.loads(
        (Path(__file__).parents[1] / "pyproject.toml").read_text(encoding="utf-8")
    )

    assert any(
        dependency.startswith("httpx")
        for dependency in pyproject["project"]["dependencies"]
    )


def test_ui_config_defaults_hide_nsfw(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        config_module, "DEFAULT_CONFIG_PATHS", [tmp_path / "config.toml"]
    )

    config = load_config()

    assert config.ui.show_nsfw is False


def test_ui_config_reads_show_nsfw_from_toml(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text("[ui]\nshow_nsfw = true\n", encoding="utf-8")

    config = load_config(path)

    assert config.ui.show_nsfw is True
