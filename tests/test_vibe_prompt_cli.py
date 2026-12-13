import importlib.util
import io
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import numpy as np
import pytest
import soundfile as sf

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "vibe_prompt.py"


@pytest.fixture(scope="module")
def cli():
    spec = importlib.util.spec_from_file_location("vibe_prompt_cli", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _json_run(cli, capsys, *argv):
    assert cli.main([*argv, "--json"]) == 0
    return json.loads(capsys.readouterr().out)


def _wav_bytes(seconds=2.0, sample_rate=8000, channels=2):
    t = np.arange(int(seconds * sample_rate)) / sample_rate
    tone = (0.3 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    audio = np.stack([tone] * channels, axis=1) if channels > 1 else tone
    buffer = io.BytesIO()
    sf.write(buffer, audio, sample_rate, format="WAV", subtype="PCM_16")
    return buffer.getvalue()


# --- dry-run ---------------------------------------------------------------


def test_dry_run_text_shows_vector_harmony_caption_and_lyrics(cli, capsys):
    assert cli.main(["--vibe", "rainy_melancholy", "--seed", "7", "--duration", "120"]) == 0
    out = capsys.readouterr().out
    for needle in ("vector", "valence=", "key_scale", "tempo_bpm", "meter", "caption", "lyrics:"):
        assert needle in out


def test_dry_run_json_has_resolved_fields(cli, capsys):
    info = _json_run(cli, capsys, "--vibe", "neon_drive", "--seed", "11", "--duration", "90")
    assert set(info["vector"]) == {"valence", "arousal", "warmth", "space"}
    assert info["seed"] == 11
    assert info["duration_seconds"] == 90
    assert info["tempo_bpm"] > 0
    assert info["meter"] in {"4/4", "3/4", "6/8"}
    assert info["key_scale"]
    assert info["caption"] and info["caption_length"] == len(info["caption"])
    assert info["lyrics"].startswith("[")
    assert info["solver"]["key_scale"]


def test_dry_run_is_deterministic_for_a_seed(cli, capsys):
    first = _json_run(cli, capsys, "--vibe", "dreamy_drift", "--seed", "5")
    second = _json_run(cli, capsys, "--vibe", "dreamy_drift", "--seed", "5")
    first.pop("solver"), second.pop("solver")
    assert first == second


def test_vector_follows_named_vibe_and_free_text(cli, capsys):
    sad = _json_run(cli, capsys, "--vibe", "rainy_melancholy", "--seed", "1")
    happy = _json_run(cli, capsys, "--vibe", "sunlit_calm", "--seed", "1")
    assert sad["vector"]["valence"] < 0 < happy["vector"]["valence"]
    text = _json_run(cli, capsys, "--prompt", "late night", "--seed", "1")
    assert "late night" in text["matched_terms"]


def test_style_tags_and_preset_are_forwarded(cli, capsys):
    info = _json_run(
        cli, capsys, "--preset", "neo_soul", "--energy", "high", "--style", "vinyl", "--seed", "3"
    )
    assert info["preset"] == "neo_soul"
    assert info["energy"] == "high"
    assert info["style_tags"] == ["vinyl"]


def test_long_duration_produces_multi_section_arc_once_prompt_engine_supports_it(cli, capsys):
    info = _json_run(cli, capsys, "--vibe", "warm_nostalgia", "--seed", "2", "--duration", "180")
    assert info["lyrics"].startswith("[")
    if "duration_seconds" in __import__("inspect").signature(
        cli.prompt_engine.compose_instrumental_lyrics
    ).parameters:
        assert "[Main Theme" in info["lyrics"] and "[Outro" in info["lyrics"]


@pytest.mark.parametrize(
    "argv",
    [
        ["--vibe", "not_a_vibe"],
        ["--duration", "5"],
        ["--generate"],
        ["--generate", "--api-url", "http://a", "--gradio-url", "http://b"],
    ],
)
def test_invalid_arguments_exit(cli, argv):
    with pytest.raises(SystemExit):
        cli.main(argv)


# --- Gradio ----------------------------------------------------------------

GRADIO_INFO = {
    "named_endpoints": {
        "/generation_wrapper": {
            "parameters": [
                {"label": "Music Caption", "parameter_has_default": False},
                {"label": "Lyrics", "parameter_has_default": False},
                {"label": "BPM (Beats Per Minute)", "parameter_has_default": False},
                {"label": "Key", "parameter_has_default": True, "parameter_default": ""},
                {"label": "Time Signature", "parameter_has_default": True, "parameter_default": ""},
                {"label": "Vocal Language", "parameter_has_default": True,
                 "parameter_default": "unknown"},
                {"label": "DiT Inference Steps", "parameter_has_default": True,
                 "parameter_default": 8},
                {"label": "Random Seed", "parameter_has_default": True, "parameter_default": True},
                {"label": "Seed", "parameter_has_default": True, "parameter_default": "-1"},
                {"label": "Reference Audio", "parameter_has_default": False},
                {"label": "Audio Duration (seconds)", "parameter_has_default": True,
                 "parameter_default": -1},
                {"label": "Batch Size", "parameter_has_default": True, "parameter_default": 2},
                {"label": "Source Audio", "parameter_has_default": False},
                {"label": "LM Codes Hints", "parameter_has_default": False},
                {"label": "Audio Format", "parameter_has_default": True,
                 "parameter_default": "mp3"},
                {"label": "Think", "parameter_has_default": True, "parameter_default": True},
                {"label": "Track Name", "parameter_has_default": False},
                {"label": "source caption", "parameter_has_default": True, "parameter_default": ""},
                {"label": "source lyrics", "parameter_has_default": True, "parameter_default": ""},
            ]
        }
    }
}


def _gradio_transport(captured, *, audio_url="http://127.0.0.1:7860/gradio_api/file=/tmp/a.wav",
                      sse=None):
    wav = _wav_bytes()
    complete = [{"path": "/tmp/a.wav", "url": audio_url}] + [None] * 9 + ["done"]
    sse = sse if sse is not None else (
        "event: heartbeat\ndata: null\n\n"
        f"event: complete\ndata: {json.dumps(complete)}\n\n"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/gradio_api/info":
            return httpx.Response(200, json=GRADIO_INFO)
        if path == "/gradio_api/call/generation_wrapper":
            captured["data"] = json.loads(request.content)["data"]
            return httpx.Response(200, json={"event_id": "evt1"})
        if path == "/gradio_api/call/generation_wrapper/evt1":
            return httpx.Response(200, text=sse)
        if path.startswith("/gradio_api/file="):
            return httpx.Response(200, content=wav)
        return httpx.Response(404)

    return httpx.MockTransport(handler)


def _blueprint(cli):
    args = cli.build_parser().parse_args(["--vibe", "midnight_flow", "--seed", "9"])
    blueprint, info = cli.resolve(args)
    return blueprint, info


def test_gradio_generation_maps_prompt_to_positional_data(cli):
    blueprint, info = _blueprint(cli)
    captured: dict = {}
    client = httpx.Client(transport=_gradio_transport(captured))
    settings = cli.GenerationSettings(seed=9)
    audio, sample_rate, backend = cli.generate_via_gradio(
        "http://127.0.0.1:7860/", info["caption"], info["lyrics"], blueprint, 30, settings,
        key_scale=info["key_scale"], client=client,
    )
    data = captured["data"]
    assert data[0] == info["caption"]
    assert data[1] == info["lyrics"]
    assert data[2] == blueprint.tempo_bpm
    assert data[3] == info["key_scale"]
    assert data[4] == blueprint.meter.split("/")[0]
    assert data[7] is False and data[8] == "9"  # fixed seed
    assert data[10] == 30 and data[11] == 1 and data[14] == "wav"
    assert data[5] == "unknown"  # untouched parameters keep their Gradio default
    assert sample_rate == 8000 and len(audio) == 16000
    assert backend["backend"] == "ace-step-gradio" and backend["status"] == "done"


def test_gradio_error_event_raises(cli):
    blueprint, info = _blueprint(cli)
    transport = _gradio_transport({}, sse='event: error\ndata: "model not loaded"\n\n')
    with pytest.raises(RuntimeError, match="model not loaded"):
        cli.generate_via_gradio(
            "http://127.0.0.1:7860", info["caption"], info["lyrics"], blueprint, 30,
            cli.GenerationSettings(), key_scale=info["key_scale"],
            client=httpx.Client(transport=transport),
        )


def test_gradio_refuses_off_host_audio_url(cli):
    blueprint, info = _blueprint(cli)
    transport = _gradio_transport({}, audio_url="http://evil.example/a.wav")
    with pytest.raises(RuntimeError, match="off-host"):
        cli.generate_via_gradio(
            "http://127.0.0.1:7860", info["caption"], info["lyrics"], blueprint, 30,
            cli.GenerationSettings(), key_scale=info["key_scale"],
            client=httpx.Client(transport=transport),
        )


def test_gradio_data_rejects_unmapped_required_parameter(cli):
    schema = {"named_endpoints": {"/x": {"parameters": [
        {"label": "Mystery", "parameter_has_default": False}]}}}
    with pytest.raises(RuntimeError, match="Mystery"):
        cli._gradio_data(schema, "x", {})
    with pytest.raises(RuntimeError, match="missing expected"):
        cli._gradio_data(schema, "x", {"Mystery": 1, "Absent": 2})


# --- REST + end to end -----------------------------------------------------


def test_rest_generation_uses_adapter_and_always_closes(cli):
    blueprint, _ = _blueprint(cli)
    audio = np.zeros(100, dtype=np.float32)
    calls = []

    class FakeAdapter:
        def generate(self, bp, duration, settings):
            calls.append((bp, duration, settings))
            return SimpleNamespace(audio=audio, sample_rate=48000, metadata={"task_id": "t1"})

        def close(self):
            calls.append("closed")

    settings = cli.GenerationSettings(seed=9)
    got_audio, rate, meta = cli.generate_via_rest(
        "http://127.0.0.1:8001", blueprint, 30, settings, adapter=FakeAdapter()
    )
    assert got_audio is audio and rate == 48000 and meta == {"task_id": "t1"}
    assert calls[0][1] == 30 and calls[-1] == "closed"


def test_generate_saves_wav_metadata_and_quality(cli, tmp_path, monkeypatch, capsys):
    rate = 8000
    t = np.arange(rate * 3) / rate
    audio = (0.2 * np.sin(2 * np.pi * 110 * t)).astype(np.float32)

    def fake_gradio(url, caption, lyrics, blueprint, duration, settings, **kwargs):
        assert url == "http://127.0.0.1:7860"
        assert settings.seed == blueprint.seed
        return audio, rate, {"backend": "ace-step-gradio"}

    monkeypatch.setattr(cli, "generate_via_gradio", fake_gradio)
    code = cli.main([
        "--vibe", "cozy_hearth", "--seed", "4", "--generate",
        "--gradio-url", "http://127.0.0.1:7860", "--out-dir", str(tmp_path), "--json",
    ])
    assert code == 0
    result = json.loads(capsys.readouterr().out)
    folder = Path(result["folder"])
    assert folder.parent == tmp_path
    wav, sample_rate = sf.read(folder / "audio.wav")
    assert sample_rate == rate and len(wav) == len(audio)
    metadata = json.loads((folder / "metadata.json").read_text())
    assert metadata["vibe"] == "cozy_hearth"
    assert metadata["caption"] and metadata["lyrics"]
    quality = metadata["quality"]
    assert 0.0 <= quality["dip_ratio"] <= 1.0
    assert 0.0 <= quality["sustained_fraction"] <= 1.0
    assert metadata["backend"]["backend"] == "ace-step-gradio"


def test_generate_with_audiobox_records_scores(cli, tmp_path, monkeypatch, capsys):
    rate = 8000
    t = np.arange(rate * 2) / rate
    audio = (0.2 * np.sin(2 * np.pi * 110 * t)).astype(np.float32)

    class FakeAnalyzer:
        last_error = None

        def scores_for(self, got_audio, got_rate):
            assert got_rate == rate and len(got_audio) == len(audio)
            return SimpleNamespace(ce=8.1, cu=8.2, pc=8.3, pq=8.4)

    monkeypatch.setattr(cli, "AudioboxAnalyzer", FakeAnalyzer)
    monkeypatch.setattr(
        cli,
        "generate_via_rest",
        lambda *args, **kwargs: (audio, rate, {"backend": "ace-step-http", "task_id": "t2"}),
    )
    code = cli.main([
        "--vibe", "sunlit_calm", "--seed", "0", "--generate", "--audiobox",
        "--api-url", "http://127.0.0.1:8001", "--out-dir", str(tmp_path),
    ])
    assert code == 0
    out = capsys.readouterr().out
    assert "CE=8.10 CU=8.20 PC=8.30 PQ=8.40" in out
    folders = list(tmp_path.iterdir())
    assert len(folders) == 1
    metadata = json.loads((folders[0] / "metadata.json").read_text())
    assert metadata["seed"] == 0
    assert metadata["quality"]["scores"] == {"CE": 8.1, "CU": 8.2, "PC": 8.3, "PQ": 8.4}
