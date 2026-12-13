import io
import json
import wave
from threading import Event

import httpx
import numpy as np
import pytest

from lofi_focus_tui.composition import create_blueprint
from lofi_focus_tui.domain import EnergyLevel, SessionRequest
from lofi_focus_tui.generation.base import GenerationCancelledError
from lofi_focus_tui.generation.http_ace_step import AceStepHttpAdapter, TaskResult
from lofi_focus_tui.generation.prompt_engine import (
    MAX_PROMPT_LENGTH,
    compose_local_prompt,
    key_scale_for_metadata,
)
from lofi_focus_tui.generation.runpod import RunPodAceStepAdapter
from lofi_focus_tui.generation.settings import GenerationSettings
from lofi_focus_tui.presets import expand_preset


def make_blueprint():
    plan = expand_preset(
        SessionRequest(
            preset="deep_work",
            duration_minutes=30,
            energy=EnergyLevel.STEADY,
            seed=123,
        )
    )
    return create_blueprint(plan)


def make_wav_bytes() -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(22050)
        wav.writeframes(np.array([0, 1200, -1200], dtype=np.int16).tobytes())
    return buffer.getvalue()


def test_http_adapter_health_reports_success_and_failure():
    success = AceStepHttpAdapter(
        base_url="http://ace.test",
        transport=httpx.MockTransport(lambda request: httpx.Response(200)),
    )
    failure = AceStepHttpAdapter(
        base_url="http://ace.test",
        transport=httpx.MockTransport(lambda request: httpx.Response(503)),
    )

    assert success.health() is True
    assert failure.health() is False


def test_http_adapter_client_uses_short_connect_timeout():
    adapter = AceStepHttpAdapter(base_url="http://ace.test", timeout_seconds=1800.0)

    assert adapter.client.timeout.connect == 10.0
    assert adapter.client.timeout.read == 1800.0
    assert adapter.client.timeout.write == 1800.0
    assert adapter.client.timeout.pool == 1800.0


def test_http_adapter_wraps_unreachable_service_errors():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("timed out")

    adapter = AceStepHttpAdapter(
        base_url="http://ace.test",
        transport=httpx.MockTransport(handler),
        poll_interval_seconds=0.0,
    )

    with pytest.raises(RuntimeError, match="cannot reach ACE-Step service at http://ace.test"):
        adapter.generate(make_blueprint(), duration_seconds=1)


def test_http_adapter_wraps_mid_request_connection_resets():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadError("[Errno 104] Connection reset by peer")

    adapter = AceStepHttpAdapter(
        base_url="http://ace.test",
        transport=httpx.MockTransport(handler),
        poll_interval_seconds=0.0,
    )

    with pytest.raises(RuntimeError, match="lost connection to the ACE-Step service"):
        adapter.generate(make_blueprint(), duration_seconds=1)


def test_task_result_parses_double_encoded_audio_result():
    result = TaskResult.from_payload(
        {
            "data": {
                "task_id": "task-1",
                "status": "succeeded",
                "result": json.dumps({"audio_path": "rendered.wav"}),
            }
        }
    )

    assert result.task_id == "task-1"
    assert result.status == "succeeded"
    assert result.audio.path == "rendered.wav"


def test_task_result_parses_ace_step_15_batch_audio_result():
    result = TaskResult.from_payload(
        {
            "data": [
                {
                    "task_id": "task-1",
                    "status": 1,
                    "result": json.dumps(
                        [
                            {
                                "file": "/v1/audio?path=%2Ftmp%2Fapi_audio%2Frendered.wav",
                                "lm_model": "acestep-5Hz-lm-0.6B",
                                "dit_model": "acestep-v15-turbo",
                            }
                        ]
                    ),
                }
            ]
        }
    )

    assert result.task_id == "task-1"
    assert result.status == "succeeded"
    assert result.audio.path == "/tmp/api_audio/rendered.wav"


def test_task_result_parses_ace_step_15_running_status():
    result = TaskResult.from_payload({"data": [{"task_id": "task-1", "status": 0}]})

    assert result.task_id == "task-1"
    assert result.status == "running"
    assert result.audio is None


def test_http_adapter_generates_audio_from_remote_task():
    requests = []
    blueprint = make_blueprint().model_copy(update={"prompt": "late-night rainy room"})
    expected_key = key_scale_for_metadata(blueprint.key_center)

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.method == "POST" and request.url.path == "/format_input":
            assert request.headers["authorization"] == "Bearer secret"
            assert request.extensions["timeout"] == {
                "connect": 10.0,
                "read": 30.0,
                "write": 30.0,
                "pool": 30.0,
            }
            assert json.loads(request.content) == {
                "prompt": local_prompt,
                "lyrics": "[Instrumental]",
                "temperature": 0.85,
                "param_obj": (
                    f'{{"bpm":{blueprint.tempo_bpm},"duration":10,"key":"{expected_key}",'
                    '"language":"unknown","time_signature":"4"}'
                ),
            }
            return httpx.Response(
                200,
                json={"data": {"caption": "formatted rainy room"}},
            )
        if request.method == "POST" and request.url.path == "/release_task":
            payload = json.loads(request.content)
            assert set(payload) == {
                "audio_duration",
                "prompt",
                "lyrics",
                "thinking",
                "inference_steps",
                "guidance_scale",
                "audio_format",
                "batch_size",
                "use_random_seed",
                "seed",
                "bpm",
                "key_scale",
                "time_signature",
            }
            assert payload["audio_duration"] == 10
            assert payload["inference_steps"] == 12
            assert payload["audio_format"] == "wav32"
            assert payload["batch_size"] == 1
            assert payload["use_random_seed"] is False
            assert payload["seed"] == 456
            assert payload["bpm"] == blueprint.tempo_bpm
            # Key is now solved deterministically by vibe_engine (not hardcoded "A Minor").
            assert payload["key_scale"] == expected_key
            assert payload["time_signature"] == "4"
            assert payload["prompt"] == "late-night rainy room. formatted rainy room"
            assert payload["lyrics"] == "[Instrumental]"
            # GenerationSettings.enable_thinking now defaults to True for ACE-Step 5Hz LM planning.
            assert payload["thinking"] is True
            assert request.headers["authorization"] == "Bearer secret"
            return httpx.Response(200, json={"task_id": "task-1"})
        if request.method == "POST" and request.url.path == "/query_result":
            payload = json.loads(request.content)
            assert payload == {"task_id_list": ["task-1"]}
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "task_id": "task-1",
                            "status": 1,
                            "result": json.dumps(
                                [
                                    {
                                        "file": "/v1/audio?path=rendered.wav",
                                        "lm_model": "acestep-5Hz-lm-0.6B",
                                        "dit_model": "acestep-v15-turbo",
                                    }
                                ]
                            ),
                        }
                    ]
                },
            )
        if request.method == "GET" and request.url.path == "/v1/audio":
            assert request.url.params["path"] == "rendered.wav"
            return httpx.Response(200, content=make_wav_bytes())
        return httpx.Response(404)

    adapter = AceStepHttpAdapter(
        base_url="http://ace.test",
        api_key="secret",
        transport=httpx.MockTransport(handler),
        poll_interval_seconds=0.0,
    )
    settings = GenerationSettings(inference_steps=12, seed=456)

    blueprint = blueprint.model_copy(
        update={"continuation_constraints": ["match the previous chunk's loudness"]}
    )
    local_prompt = compose_local_prompt(blueprint)
    result = adapter.generate(blueprint, duration_seconds=10, settings=settings)

    assert result.sample_rate == 22050
    assert result.duration_seconds == 10
    assert result.audio.shape == (3,)
    assert result.metadata["backend"] == "ace-step-http"
    assert result.metadata["task_id"] == "task-1"
    assert result.metadata["path"] == "rendered.wav"
    assert [request.url.path for request in requests] == [
        "/format_input",
        "/release_task",
        "/query_result",
        "/v1/audio",
    ]


def test_http_adapter_omits_seed_only_for_random_seed_payload():
    payloads = {}

    def handler(request: httpx.Request) -> httpx.Response:
        payloads[request.url.path] = json.loads(request.content)
        if request.url.path == "/format_input":
            return httpx.Response(200, json={"data": {"caption": "caption"}})
        return httpx.Response(200, json={"task_id": "task-1"})

    adapter = AceStepHttpAdapter(
        base_url="http://ace.test",
        transport=httpx.MockTransport(handler),
    )
    settings = GenerationSettings(seed=-1)
    blueprint = make_blueprint().model_copy(update={"seed": -1})

    adapter.submit_task(blueprint, duration_seconds=10, settings=settings)

    assert set(payloads["/release_task"]) == {
        "audio_duration",
        "prompt",
        "lyrics",
        "thinking",
        "inference_steps",
        "guidance_scale",
        "audio_format",
        "batch_size",
        "use_random_seed",
        "bpm",
        "key_scale",
        "time_signature",
    }
    assert payloads["/release_task"]["use_random_seed"] is True


def _generate_with_format_response(format_response, blueprint=None):
    requests = []
    blueprint = blueprint or make_blueprint()
    local_prompt = compose_local_prompt(blueprint)

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/format_input":
            if isinstance(format_response, BaseException):
                raise format_response
            if isinstance(format_response, httpx.Response):
                return format_response
            return httpx.Response(200, json=format_response)
        if request.url.path == "/release_task":
            assert json.loads(request.content)["prompt"] == local_prompt
            return httpx.Response(200, json={"task_id": "task-1"})
        if request.url.path == "/query_result":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "task_id": "task-1",
                            "status": 1,
                            "result": json.dumps({"audio_path": "rendered.wav"}),
                        }
                    ]
                },
            )
        if request.url.path == "/v1/audio":
            return httpx.Response(200, content=make_wav_bytes())
        return httpx.Response(404)

    adapter = AceStepHttpAdapter(
        base_url="http://ace.test",
        transport=httpx.MockTransport(handler),
        poll_interval_seconds=0.0,
    )
    result = adapter.generate(blueprint, duration_seconds=1)
    return result, requests


@pytest.mark.parametrize(
    "failure",
    [
        httpx.ConnectError("connection refused"),
        httpx.ReadTimeout("timed out"),
        httpx.Response(503),
        httpx.Response(200, content=b"not json"),
        {"data": []},
        {"data": {}},
        {"data": {"caption": None}},
        {"data": {"caption": 123}},
        {"data": {"caption": "  "}},
        {"data": {"caption": "x" * (MAX_PROMPT_LENGTH + 1)}},
    ],
    ids=[
        "connection",
        "timeout",
        "http",
        "invalid-json",
        "non-dictionary-data",
        "missing-caption",
        "missing-caption-value",
        "non-string-caption",
        "blank-caption",
        "overlong-caption",
    ],
)
def test_http_adapter_falls_back_to_local_prompt_for_enrichment_failures(failure):
    result, requests = _generate_with_format_response(failure)

    assert result.sample_rate == 22050
    assert [request.url.path for request in requests].count("/format_input") == 1
    assert [request.url.path for request in requests] == [
        "/format_input",
        "/release_task",
        "/query_result",
        "/v1/audio",
    ]


@pytest.mark.parametrize("lyrics", [123, "  ", "x" * 4097])
def test_http_adapter_ignores_invalid_optional_lyrics(lyrics):
    blueprint = make_blueprint().model_copy(
        update={"prompt": "user wording", "vocal_mode": "vocals"}
    )
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/format_input":
            return httpx.Response(
                200,
                json={"data": {"caption": "generated caption", "lyrics": lyrics}},
            )
        if request.url.path == "/release_task":
            payload = json.loads(request.content)
            assert payload["prompt"] == "user wording. generated caption"
            assert payload["lyrics"] == ""
            assert payload["thinking"] is True
            return httpx.Response(200, json={"task_id": "task-1"})
        if request.url.path == "/query_result":
            return httpx.Response(
                200,
                json={"task_id": "task-1", "status": "done", "result": "rendered.wav"},
            )
        return httpx.Response(200, content=make_wav_bytes())

    adapter = AceStepHttpAdapter(
        base_url="http://ace.test",
        transport=httpx.MockTransport(handler),
        poll_interval_seconds=0.0,
    )
    adapter.generate(blueprint, duration_seconds=1)

    assert [request.url.path for request in requests][:2] == ["/format_input", "/release_task"]


@pytest.mark.parametrize("returned_lyrics", ["[Verse]\nhello", None])
def test_http_adapter_vocal_payload_uses_returned_or_empty_lyrics(returned_lyrics):
    blueprint = make_blueprint().model_copy(update={"vocal_mode": "vocals"})
    response_data = {"caption": "caption"}
    if returned_lyrics is not None:
        response_data["lyrics"] = returned_lyrics
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/format_input":
            assert json.loads(request.content)["lyrics"] == ""
            return httpx.Response(200, json={"data": response_data})
        if request.url.path == "/release_task":
            payload = json.loads(request.content)
            assert payload["lyrics"] == (returned_lyrics or "")
            assert payload["thinking"] is True
            return httpx.Response(200, json={"task_id": "task-1"})
        if request.url.path == "/query_result":
            return httpx.Response(
                200,
                json={"task_id": "task-1", "status": "done", "result": "rendered.wav"},
            )
        return httpx.Response(200, content=make_wav_bytes())

    adapter = AceStepHttpAdapter(
        base_url="http://ace.test",
        transport=httpx.MockTransport(handler),
        poll_interval_seconds=0.0,
    )
    adapter.generate(blueprint, duration_seconds=1)


def test_runpod_adapter_inherits_vocal_http_payload():
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/format_input":
            return httpx.Response(200, json={"data": {"caption": "caption", "lyrics": "verse"}})
        if request.url.path == "/release_task":
            payload = json.loads(request.content)
            assert payload["lyrics"] == "verse"
            assert payload["thinking"] is True
            assert request.headers["authorization"] == "Bearer secret"
            return httpx.Response(200, json={"task_id": "task-1"})
        if request.url.path == "/query_result":
            return httpx.Response(
                200,
                json={"task_id": "task-1", "status": "done", "result": "rendered.wav"},
            )
        return httpx.Response(200, content=make_wav_bytes())

    adapter = RunPodAceStepAdapter(
        api_key="secret",
        base_url="http://runpod.test",
        timeout_seconds=60.0,
    )
    adapter.client = httpx.Client(
        base_url="http://runpod.test",
        transport=httpx.MockTransport(handler),
    )
    adapter.generate(
        make_blueprint().model_copy(update={"vocal_mode": "vocals"}),
        duration_seconds=1,
    )

    assert [request.url.path for request in requests] == [
        "/format_input",
        "/release_task",
        "/query_result",
        "/v1/audio",
    ]


def test_http_adapter_raises_when_remote_task_fails():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/release_task":
            return httpx.Response(200, json={"task_id": "task-1"})
        return httpx.Response(
            200,
            json={"data": [{"task_id": "task-1", "status": 2, "error": "out of memory"}]},
        )

    adapter = AceStepHttpAdapter(
        base_url="http://ace.test",
        transport=httpx.MockTransport(handler),
        poll_interval_seconds=0.0,
    )

    with pytest.raises(RuntimeError, match="out of memory"):
        adapter.generate(make_blueprint(), duration_seconds=1)


def test_http_adapter_times_out_when_remote_task_never_finishes():
    now = [100.0]

    def clock() -> float:
        now[0] += 2.0
        return now[0]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/release_task":
            return httpx.Response(200, json={"task_id": "task-1"})
        return httpx.Response(200, json={"task_id": "task-1", "status": "running"})

    adapter = AceStepHttpAdapter(
        base_url="http://ace.test",
        transport=httpx.MockTransport(handler),
        timeout_seconds=1.0,
        poll_interval_seconds=0.0,
        clock=clock,
    )

    with pytest.raises(TimeoutError, match="timed out"):
        adapter.generate(make_blueprint(), duration_seconds=1)


def test_http_adapter_stops_polling_when_generation_is_cancelled():
    cancel_event = Event()
    query_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal query_count
        if request.url.path == "/release_task":
            return httpx.Response(200, json={"task_id": "task-1"})
        query_count += 1
        cancel_event.set()
        return httpx.Response(200, json={"task_id": "task-1", "status": "running"})

    adapter = AceStepHttpAdapter(
        base_url="http://ace.test",
        transport=httpx.MockTransport(handler),
        poll_interval_seconds=0.0,
    )

    with pytest.raises(GenerationCancelledError):
        adapter.generate(make_blueprint(), duration_seconds=1, cancel_event=cancel_event)

    assert query_count == 1


def test_http_adapter_closes_owned_client_exactly_once(monkeypatch):
    adapter = AceStepHttpAdapter(
        base_url="http://ace.test",
        transport=httpx.MockTransport(lambda request: httpx.Response(200)),
    )
    original_close = adapter.client.close
    close_calls = 0

    def close_once():
        nonlocal close_calls
        close_calls += 1
        original_close()

    monkeypatch.setattr(adapter.client, "close", close_once)

    adapter.close()
    adapter.close()

    assert close_calls == 1
    assert adapter.client.is_closed


def test_http_adapter_does_not_close_injected_client():
    class InjectedClient:
        def __init__(self):
            self.close_calls = 0

        def close(self):
            self.close_calls += 1

    client = InjectedClient()
    adapter = AceStepHttpAdapter(client=client)

    adapter.close()
    adapter.close()

    assert client.close_calls == 0


def _adapter_with_spy(handler_requests, body: bytes | None = None):
    payload = make_wav_bytes() if body is None else body

    def handler(request: httpx.Request) -> httpx.Response:
        handler_requests.append(request)
        return httpx.Response(200, content=payload)

    transport = httpx.MockTransport(handler)
    return AceStepHttpAdapter(base_url="http://gpu.test:8001", transport=transport)


def test_bare_path_still_downloads_via_v1_audio():
    seen: list[httpx.Request] = []
    adapter = _adapter_with_spy(seen)
    try:
        audio, sr = adapter.download_audio("/gen/x.wav")
    finally:
        adapter.close()
    assert seen[0].url.path == "/v1/audio"
    assert seen[0].url.params["path"] == "/gen/x.wav"
    assert sr == 22050
    assert audio.size == 3


def test_same_origin_absolute_audio_url_still_works():
    seen: list[httpx.Request] = []
    adapter = _adapter_with_spy(seen)
    try:
        adapter.download_audio("http://gpu.test:8001/gen/x.wav")
    finally:
        adapter.close()
    assert str(seen[0].url).startswith("http://gpu.test:8001/gen/x.wav")


def test_cross_origin_audio_url_is_refused_without_request():
    seen: list[httpx.Request] = []
    adapter = _adapter_with_spy(seen)
    try:
        with pytest.raises(RuntimeError, match="off-host"):
            adapter.download_audio("http://169.254.169.254/latest/meta-data/")
        with pytest.raises(RuntimeError, match="off-host"):
            adapter.download_audio("//evil.test/x.wav")
        with pytest.raises(RuntimeError, match="off-host"):
            adapter.download_audio("file:///etc/passwd")
    finally:
        adapter.close()
    assert seen == []


def test_download_audio_caps_oversized_response(monkeypatch):
    from lofi_focus_tui.generation import http_ace_step

    monkeypatch.setattr(http_ace_step, "MAX_AUDIO_BYTES", 1024)
    seen: list[httpx.Request] = []
    adapter = _adapter_with_spy(seen, body=b"x" * 2048)
    try:
        with pytest.raises(RuntimeError, match="exceeded"):
            adapter.download_audio("/gen/big.wav")
    finally:
        adapter.close()


def test_transport_error_interpolates_exception_message():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.RemoteProtocolError("peer reset connection")

    adapter = AceStepHttpAdapter(
        base_url="http://ace.test",
        transport=httpx.MockTransport(handler),
    )
    try:
        with pytest.raises(RuntimeError, match="peer reset connection") as exc_info:
            adapter.download_audio("/gen/x.wav")
        assert "{exc}" not in str(exc_info.value)
    finally:
        adapter.close()


@pytest.mark.parametrize("vocal_mode", ["instrumental", "vocals"])
def test_http_adapter_honors_enable_thinking_false(vocal_mode):
    payloads = {}

    def handler(request: httpx.Request) -> httpx.Response:
        payloads[request.url.path] = json.loads(request.content)
        if request.url.path == "/format_input":
            return httpx.Response(200, json={"data": {"caption": "caption"}})
        return httpx.Response(200, json={"task_id": "task-1"})

    adapter = AceStepHttpAdapter(
        base_url="http://ace.test",
        transport=httpx.MockTransport(handler),
    )
    try:
        blueprint = make_blueprint().model_copy(update={"vocal_mode": vocal_mode})
        settings = GenerationSettings(enable_thinking=False)
        adapter.submit_task(blueprint, duration_seconds=10, settings=settings)
    finally:
        adapter.close()

    assert payloads["/release_task"]["thinking"] is False


def test_http_adapter_sends_section_arc_lyrics_for_long_instrumental():
    payloads = {}

    def handler(request: httpx.Request) -> httpx.Response:
        payloads[request.url.path] = json.loads(request.content)
        if request.url.path == "/format_input":
            return httpx.Response(200, json={"data": {"caption": "caption"}})
        return httpx.Response(200, json={"task_id": "task-1"})

    adapter = AceStepHttpAdapter(
        base_url="http://ace.test",
        transport=httpx.MockTransport(handler),
    )
    try:
        plan = expand_preset(
            SessionRequest(
                preset="classic_lofi",
                duration_minutes=30,
                energy=EnergyLevel.STEADY,
                vibe="warm_nostalgia",
                seed=7,
            )
        )
        blueprint = create_blueprint(plan)
        adapter.submit_task(blueprint, duration_seconds=180)
    finally:
        adapter.close()

    format_lyrics = payloads["/format_input"]["lyrics"]
    release_lyrics = payloads["/release_task"]["lyrics"]
    assert format_lyrics == release_lyrics
    for marker in ("[Intro", "[Main Theme", "[Development", "[Bridge", "[Outro"):
        assert marker in release_lyrics
    assert payloads["/release_task"]["thinking"] is True


def test_http_adapter_uses_audio_request_format_wav32():
    """Default audio_request_format is wav32 for delivery-grade transport."""
    payloads = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/format_input":
            return httpx.Response(200, json={"data": {"caption": "test"}})
        if request.url.path == "/release_task":
            payloads["/release_task"] = json.loads(request.content)
            return httpx.Response(200, json={"task_id": "task-1"})
        if request.url.path == "/query_result":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "task_id": "task-1",
                            "status": 1,
                            "result": json.dumps({"audio_path": "rendered.wav"}),
                        }
                    ]
                },
            )
        if request.url.path == "/v1/audio":
            return httpx.Response(200, content=make_wav_bytes())
        return httpx.Response(404)

    adapter = AceStepHttpAdapter(
        base_url="http://ace.test",
        transport=httpx.MockTransport(handler),
        poll_interval_seconds=0.0,
    )
    try:
        adapter.generate(make_blueprint(), duration_seconds=1)
    finally:
        adapter.close()

    # Default audio_request_format should be "wav32"
    assert payloads["/release_task"]["audio_format"] == "wav32"


def test_http_adapter_uses_audio_request_format_wav_fallback():
    """Explicit audio_request_format='wav' is passed for older servers."""
    payloads = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/format_input":
            return httpx.Response(200, json={"data": {"caption": "test"}})
        if request.url.path == "/release_task":
            payloads["/release_task"] = json.loads(request.content)
            return httpx.Response(200, json={"task_id": "task-1"})
        if request.url.path == "/query_result":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "task_id": "task-1",
                            "status": 1,
                            "result": json.dumps({"audio_path": "rendered.wav"}),
                        }
                    ]
                },
            )
        if request.url.path == "/v1/audio":
            return httpx.Response(200, content=make_wav_bytes())
        return httpx.Response(404)

    adapter = AceStepHttpAdapter(
        base_url="http://ace.test",
        transport=httpx.MockTransport(handler),
        poll_interval_seconds=0.0,
    )
    try:
        settings = GenerationSettings(audio_request_format="wav")
        adapter.generate(make_blueprint(), duration_seconds=1, settings=settings)
    finally:
        adapter.close()

    assert payloads["/release_task"]["audio_format"] == "wav"


def test_http_adapter_includes_model_when_set():
    """Model is included in payload when settings.model is non-empty."""
    payloads = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/format_input":
            return httpx.Response(200, json={"data": {"caption": "test"}})
        if request.url.path == "/release_task":
            payloads["/release_task"] = json.loads(request.content)
            return httpx.Response(200, json={"task_id": "task-1"})
        if request.url.path == "/query_result":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "task_id": "task-1",
                            "status": 1,
                            "result": json.dumps({"audio_path": "rendered.wav"}),
                        }
                    ]
                },
            )
        if request.url.path == "/v1/audio":
            return httpx.Response(200, content=make_wav_bytes())
        return httpx.Response(404)

    adapter = AceStepHttpAdapter(
        base_url="http://ace.test",
        transport=httpx.MockTransport(handler),
        poll_interval_seconds=0.0,
    )
    try:
        settings = GenerationSettings(model="acestep-v15-base")
        adapter.generate(make_blueprint(), duration_seconds=1, settings=settings)
    finally:
        adapter.close()

    assert payloads["/release_task"]["model"] == "acestep-v15-base"


def test_http_adapter_omits_model_when_empty():
    """Model is omitted from payload when settings.model is None or empty."""
    payloads = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/format_input":
            return httpx.Response(200, json={"data": {"caption": "test"}})
        if request.url.path == "/release_task":
            payloads["/release_task"] = json.loads(request.content)
            return httpx.Response(200, json={"task_id": "task-1"})
        if request.url.path == "/query_result":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "task_id": "task-1",
                            "status": 1,
                            "result": json.dumps({"audio_path": "rendered.wav"}),
                        }
                    ]
                },
            )
        if request.url.path == "/v1/audio":
            return httpx.Response(200, content=make_wav_bytes())
        return httpx.Response(404)

    adapter = AceStepHttpAdapter(
        base_url="http://ace.test",
        transport=httpx.MockTransport(handler),
        poll_interval_seconds=0.0,
    )
    try:
        settings = GenerationSettings(model=None)
        adapter.generate(make_blueprint(), duration_seconds=1, settings=settings)
    finally:
        adapter.close()

    assert "model" not in payloads["/release_task"]


def test_http_adapter_submits_reference_audio_as_multipart_without_llm_rewrite(tmp_path):
    ref_path = tmp_path / "source.wav"
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(22050)
        frames = np.zeros((22050 * 4, 2), dtype=np.int16)
        frames[:, 0] = 900
        frames[:, 1] = -900
        wav.writeframes(frames.tobytes())
    ref_path.write_bytes(buffer.getvalue())

    seen: dict[str, object] = {"format_called": False}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/format_input":
            seen["format_called"] = True
            return httpx.Response(500)
        if request.url.path == "/release_task":
            seen["content_type"] = request.headers.get("content-type", "")
            seen["body"] = request.read()
            return httpx.Response(200, json={"data": {"task_id": "task-ref-1"}})
        if request.url.path == "/query_result":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "task_id": "task-ref-1",
                            "status": 1,
                            "result": json.dumps([{"file": "/v1/audio?path=ext.wav"}]),
                        }
                    ]
                },
            )
        if request.url.path == "/v1/audio":
            return httpx.Response(200, content=make_wav_bytes())
        raise AssertionError(f"unexpected path: {request.url.path}")

    adapter = AceStepHttpAdapter(
        base_url="http://ace.test",
        transport=httpx.MockTransport(handler),
        poll_interval_seconds=0.0,
    )
    try:
        blueprint = make_blueprint().model_copy(update={"reference_audio_path": str(ref_path)})
        result = adapter.generate(
            blueprint,
            duration_seconds=24,
            settings=GenerationSettings(seed=777, enable_thinking=True),
        )
    finally:
        adapter.close()

    assert seen["format_called"] is False
    content_type = seen["content_type"]
    assert isinstance(content_type, str) and "multipart/form-data" in content_type
    body = seen["body"]
    assert isinstance(body, bytes)
    assert b'name="ref_audio"' in body
    assert b'filename="reference.wav"' in body
    assert b'name="thinking"\r\n\r\nfalse' in body
    assert b'name="use_cot_caption"\r\n\r\nfalse' in body
    assert b'name="use_cot_language"\r\n\r\nfalse' in body
    assert b'name="use_random_seed"\r\n\r\nfalse' in body
    assert b'name="seed"\r\n\r\n777' in body
    assert b'name="audio_duration"\r\n\r\n24' in body
    assert result.audio.size > 0
    assert result.metadata["task_id"] == "task-ref-1"
