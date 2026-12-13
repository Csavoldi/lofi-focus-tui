import json
import time
import urllib.parse
from pathlib import Path
from threading import Event, Lock
from typing import Any, Callable

import httpx
import numpy as np
from pydantic import BaseModel

from lofi_focus_tui.audio.wav import extract_reference_excerpt_bytes, read_wav_bytes
from lofi_focus_tui.domain import CompositionBlueprint
from lofi_focus_tui.generation.base import GenerationCancelledError, GenerationResult
from lofi_focus_tui.generation.prompt_engine import (
    MAX_PROMPT_LENGTH,
    compose_enriched_prompt,
    compose_instrumental_lyrics,
    compose_local_prompt,
    key_scale_for_metadata,
)
from lofi_focus_tui.generation.settings import GenerationSettings

MAX_AUDIO_BYTES = 200 * 1024 * 1024

SUCCEEDED_STATUSES = {"1", "succeeded", "success", "completed", "done"}
FAILED_STATUSES = {"2", "failed", "error", "cancelled", "canceled"}
STATUS_ALIASES = {
    "0": "running",
    "1": "succeeded",
    "2": "failed",
}


class TaskSubmission(BaseModel):
    task_id: str

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> "TaskSubmission":
        data = _unwrap_data(payload)
        task_id = data.get("task_id") or data.get("taskId") or data.get("id")
        if not task_id:
            raise RuntimeError("ACE-Step HTTP response did not include a task id")
        return cls(task_id=str(task_id))


class AudioResult(BaseModel):
    path: str

    @classmethod
    def from_payload(cls, payload: Any) -> "AudioResult":
        data = _decode_jsonish(payload)
        if isinstance(data, list):
            if not data:
                raise RuntimeError("ACE-Step HTTP audio result list was empty")
            data = _first_successful_result(data)
        if isinstance(data, str):
            return cls(path=_audio_download_path(data))
        if not isinstance(data, dict):
            raise RuntimeError("ACE-Step HTTP audio result must be an object or path")
        path = (
            data.get("file")
            or data.get("path")
            or data.get("audio_path")
            or data.get("output_path")
            or data.get("url")
        )
        if not path:
            raise RuntimeError("ACE-Step HTTP result did not include an audio path")
        return cls(path=_audio_download_path(str(path)))


class TaskResult(BaseModel):
    task_id: str | None = None
    status: str
    audio: AudioResult | None = None
    error: str | None = None

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> "TaskResult":
        data = _unwrap_task_result_data(payload)
        status = _normalize_status(_status_value(data))
        if not status:
            raise RuntimeError("ACE-Step HTTP result did not include a status")
        result = data.get("result") or data.get("audio") or data.get("output")
        audio = None
        if result is not None and status in SUCCEEDED_STATUSES:
            audio = AudioResult.from_payload(result)
        return cls(
            task_id=data.get("task_id") or data.get("taskId") or data.get("id"),
            status=status,
            audio=audio,
            error=data.get("error") or data.get("message"),
        )


class AceStepHttpAdapter:
    name = "ace-step-http"

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8001",
        api_key: str = "",
        timeout_seconds: float = 1800.0,
        connect_timeout_seconds: float = 10.0,
        poll_interval_seconds: float = 1.0,
        transport: httpx.BaseTransport | None = None,
        client: httpx.Client | None = None,
        clock: Callable[[], float] | None = None,
        sleep: Callable[[float], None] | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout_seconds = timeout_seconds
        self.connect_timeout_seconds = connect_timeout_seconds
        self.poll_interval_seconds = poll_interval_seconds
        self.clock = clock or time.monotonic
        self.sleep = sleep or time.sleep
        self._owns_client = client is None
        self._close_lock = Lock()
        self._closed = False
        self.client = client if client is not None else httpx.Client(
            base_url=self.base_url, timeout=self._request_timeout(), transport=transport
        )

    def _request_timeout(self, read_seconds: float | None = None) -> httpx.Timeout:
        if read_seconds is None:
            read_seconds = self.timeout_seconds
        read = min(read_seconds, self.timeout_seconds)
        return httpx.Timeout(
            connect=self.connect_timeout_seconds, read=read, write=read, pool=read
        )

    def _post(self, path: str, json: dict, timeout: httpx.Timeout | None = None) -> httpx.Response:
        try:
            return self.client.post(path, json=json, headers=self._headers(), timeout=timeout)
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            raise RuntimeError(f"cannot reach ACE-Step service at {self.base_url}: {exc}") from exc
        except httpx.TransportError as exc:
            raise RuntimeError(
                f"lost connection to the ACE-Step service at {self.base_url} "
                f"(it may be restarting): {exc}"
            ) from exc

    def _post_multipart(
        self,
        path: str,
        data: dict[str, str],
        files: dict[str, Any],
        timeout: httpx.Timeout | None = None,
    ) -> httpx.Response:
        try:
            return self.client.post(
                path,
                data=data,
                files=files,
                headers=self._headers(),
                timeout=timeout,
            )
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            raise RuntimeError(f"cannot reach ACE-Step service at {self.base_url}: {exc}") from exc
        except httpx.TransportError as exc:
            raise RuntimeError(
                f"lost connection to the ACE-Step service at {self.base_url} "
                f"(it may be restarting): {exc}"
            ) from exc

    def _get(self, path: str, params: dict) -> httpx.Response:
        try:
            return self.client.get(path, params=params, headers=self._headers())
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            raise RuntimeError(f"cannot reach ACE-Step service at {self.base_url}: {exc}") from exc
        except httpx.TransportError as exc:
            raise RuntimeError(
                f"lost connection to the ACE-Step service at {self.base_url} "
                f"(it may be restarting): {exc}"
            ) from exc

    def close(self) -> None:
        with self._close_lock:
            if self._closed:
                return
            self._closed = True
            if self._owns_client:
                self.client.close()

    def health(self) -> bool:
        try:
            response = self.client.get("/health", headers=self._headers())
            return response.is_success
        except httpx.HTTPError:
            return False

    def submit_task(
        self,
        blueprint: CompositionBlueprint,
        duration_seconds: int,
        settings: GenerationSettings | None = None,
    ) -> TaskSubmission:
        settings = settings or GenerationSettings(seed=blueprint.seed)
        seed = settings.seed if settings.seed >= 0 else blueprint.seed
        local_prompt = compose_local_prompt(blueprint)
        lyrics = compose_instrumental_lyrics(blueprint, duration_seconds=int(duration_seconds))
        prompt = local_prompt
        thinking = False if blueprint.reference_audio_path else settings.enable_thinking
        key_scale = key_scale_for_metadata(blueprint.key_center)
        if not blueprint.reference_audio_path:
            try:
                response = self.client.post(
                    "/format_input",
                    json={
                        "prompt": local_prompt,
                        "lyrics": lyrics,
                        "temperature": 0.85,
                        "param_obj": json.dumps(
                            {
                                "duration": int(duration_seconds),
                                "bpm": int(blueprint.tempo_bpm),
                                "key": key_scale,
                                "time_signature": blueprint.meter.split("/", 1)[0],
                                "language": "unknown",
                            },
                            sort_keys=True,
                            separators=(",", ":"),
                        ),
                    },
                    headers=self._headers(),
                    timeout=self._request_timeout(30.0),
                )
                response.raise_for_status()
                formatted = response.json()
                if not isinstance(formatted, dict) or not isinstance(formatted.get("data"), dict):
                    raise ValueError("ACE-Step HTTP format response data must be an object")
                data = formatted["data"]
                caption = data.get("caption")
                if (
                    not isinstance(caption, str)
                    or not (caption := caption.strip())
                    or len(caption) > MAX_PROMPT_LENGTH
                ):
                    raise ValueError("ACE-Step HTTP format response caption is invalid")
                prompt = compose_enriched_prompt(blueprint, caption)
                if blueprint.vocal_mode == "vocals":
                    lyrics = data.get("lyrics", "")
                    if (
                        not isinstance(lyrics, str)
                        or not (lyrics := lyrics.strip())
                        or len(lyrics) > 4096
                    ):
                        lyrics = ""
            except (httpx.HTTPError, TypeError, ValueError):
                pass
        payload = {
            "audio_duration": duration_seconds,
            "prompt": prompt,
            "lyrics": lyrics,
            "thinking": thinking,
            "inference_steps": settings.inference_steps,
            "guidance_scale": settings.guidance_scale,
            "audio_format": settings.audio_request_format,
            "batch_size": settings.batch_size,
            "use_random_seed": seed < 0,
            "bpm": int(blueprint.tempo_bpm),
            "key_scale": key_scale,
            "time_signature": blueprint.meter.split("/", 1)[0],
        }
        if settings.model:
            payload["model"] = settings.model
        if seed >= 0:
            payload["seed"] = seed
        if blueprint.reference_audio_path:
            payload["use_cot_caption"] = False
            payload["use_cot_language"] = False
            excerpt_bytes = extract_reference_excerpt_bytes(
                Path(blueprint.reference_audio_path), max_seconds=30.0
            )
            form_data = {
                key: (str(value).lower() if isinstance(value, bool) else str(value))
                for key, value in payload.items()
            }
            response = self._post_multipart(
                "/release_task",
                data=form_data,
                files={"ref_audio": ("reference.wav", excerpt_bytes, "audio/wav")},
            )
        else:
            response = self._post("/release_task", json=payload)
        response.raise_for_status()
        return TaskSubmission.from_payload(response.json())

    def query_result(self, task_id: str) -> TaskResult:
        response = self._post("/query_result", json={"task_id_list": [task_id]})
        response.raise_for_status()
        return TaskResult.from_payload(response.json())

    def download_audio(self, path: str) -> tuple[np.ndarray, int]:
        target, params = self._resolve_audio_target(path)
        try:
            with self.client.stream(
                "GET",
                target,
                params=params,
                headers=self._headers(),
                timeout=self._request_timeout(),
            ) as response:
                response.raise_for_status()
                buffer = bytearray()
                for chunk in response.iter_bytes():
                    buffer.extend(chunk)
                    if len(buffer) > MAX_AUDIO_BYTES:
                        raise RuntimeError(
                            f"ACE-Step HTTP audio response exceeded the {MAX_AUDIO_BYTES} byte cap"
                        )
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            raise RuntimeError(f"cannot reach ACE-Step service at {self.base_url}: {exc}") from exc
        except httpx.TransportError as exc:
            raise RuntimeError(
                f"lost connection to the ACE-Step service at {self.base_url} "
                f"(it may be restarting): {exc}"
            ) from exc
        return read_wav_bytes(bytes(buffer))

    def _resolve_audio_target(self, path_or_url: str) -> tuple[str, dict[str, str]]:
        parsed = urllib.parse.urlparse(path_or_url)
        base = urllib.parse.urlparse(self.base_url)
        if parsed.scheme or path_or_url.startswith("//"):
            if (parsed.scheme, parsed.netloc) != (base.scheme, base.netloc):
                raise RuntimeError(
                    "ACE-Step HTTP returned an off-host audio URL "
                    f"{parsed.scheme or 'scheme-relative'}://{parsed.netloc or path_or_url}"
                    " — refusing to fetch a URL outside the configured service"
                )
            if parsed.path == "/v1/audio":
                query = urllib.parse.parse_qs(parsed.query)
                if inner := query.get("path", [None])[0]:
                    return "/v1/audio", {"path": inner}
            return parsed.path or "/", dict(urllib.parse.parse_qsl(parsed.query))
        return "/v1/audio", {"path": path_or_url}

    def generate(
        self,
        blueprint: CompositionBlueprint,
        duration_seconds: int,
        settings: GenerationSettings | None = None,
        cancel_event: Event | None = None,
    ) -> GenerationResult:
        submission = self.submit_task(blueprint, duration_seconds, settings)
        started_at = self.clock()
        while True:
            self._raise_if_cancelled(cancel_event)
            if self.clock() - started_at > self.timeout_seconds:
                raise TimeoutError(f"ACE-Step HTTP task timed out after {self.timeout_seconds:g}s")
            result = self.query_result(submission.task_id)
            if result.status in SUCCEEDED_STATUSES:
                if result.audio is None:
                    raise RuntimeError("ACE-Step HTTP task succeeded without audio")
                audio, sample_rate = self.download_audio(result.audio.path)
                return GenerationResult(
                    audio=audio,
                    sample_rate=sample_rate,
                    duration_seconds=duration_seconds,
                    metadata={
                        "session_id": blueprint.session_id,
                        "backend": self.name,
                        "task_id": submission.task_id,
                        "path": result.audio.path,
                    },
                )
            if result.status in FAILED_STATUSES:
                raise RuntimeError(result.error or f"ACE-Step HTTP task {result.status}")
            if self.poll_interval_seconds > 0:
                self.sleep(self.poll_interval_seconds)

    def _headers(self) -> dict[str, str]:
        if not self.api_key:
            return {}
        return {"Authorization": f"Bearer {self.api_key}"}

    @staticmethod
    def _raise_if_cancelled(cancel_event: Event | None) -> None:
        if cancel_event is not None and cancel_event.is_set():
            raise GenerationCancelledError("generation cancelled")


def _unwrap_data(payload: dict[str, Any]) -> dict[str, Any]:
    data = payload.get("data", payload)
    if not isinstance(data, dict):
        raise RuntimeError("ACE-Step HTTP response data must be an object")
    return data


def _unwrap_task_result_data(payload: dict[str, Any]) -> dict[str, Any]:
    data = payload.get("data", payload)
    if isinstance(data, list):
        if not data:
            raise RuntimeError("ACE-Step HTTP response data list was empty")
        data = data[0]
    if not isinstance(data, dict):
        raise RuntimeError("ACE-Step HTTP response data must be an object")
    return data


def _first_successful_result(results: list[Any]) -> Any:
    for result in results:
        if isinstance(result, dict):
            status = _normalize_status(result.get("status", "succeeded"))
            if status in SUCCEEDED_STATUSES:
                return result
    return results[0]


def _normalize_status(value: Any) -> str:
    if value is None:
        return ""
    status = str(value).lower()
    return STATUS_ALIASES.get(status, status)


def _status_value(data: dict[str, Any]) -> Any:
    if "status" in data:
        return data["status"]
    return data.get("state")


def _audio_download_path(path_or_url: str) -> str:
    parsed = urllib.parse.urlparse(path_or_url)
    if parsed.path == "/v1/audio":
        query = urllib.parse.parse_qs(parsed.query)
        if path := query.get("path", [None])[0]:
            return path
    return path_or_url


def _decode_jsonish(payload: Any) -> Any:
    if isinstance(payload, str):
        try:
            return json.loads(payload)
        except json.JSONDecodeError:
            return payload
    return payload
