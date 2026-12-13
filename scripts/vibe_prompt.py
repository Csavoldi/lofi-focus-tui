"""Vibe prompt preview and local ACE-Step audition CLI.

Dry-run (default) resolves a vibe through the same pipeline the app uses
(SessionRequest -> expand_preset -> create_blueprint -> prompt engine) and
prints the 4D vibe vector, key/tempo/meter, the budgeted caption, and the
instrumental section-arc lyrics. Nothing is sent anywhere:

    .venv/bin/python scripts/vibe_prompt.py --vibe rainy_melancholy --duration 120
    .venv/bin/python scripts/vibe_prompt.py --prompt "late night coffee shop" --json

--generate renders the same prompt on a live ACE-Step instance, saves the WAV
plus metadata.json under .uat/vibe-audition/, and scores the take with the
local MIR envelope metrics (dip_ratio, sustained_fraction):

    # REST API server (AceStepHttpAdapter)
    .venv/bin/python scripts/vibe_prompt.py --vibe neon_drive --generate \\
        --api-url http://127.0.0.1:8001
    # Already-running Gradio UI (python app.py --port 7860)
    .venv/bin/python scripts/vibe_prompt.py --vibe neon_drive --generate \\
        --gradio-url http://127.0.0.1:7860
"""

from __future__ import annotations

import argparse
import inspect
import json
import math
import sys
import time
import urllib.parse
from pathlib import Path
from typing import Any

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from lofi_focus_tui.composition import create_blueprint  # noqa: E402
from lofi_focus_tui.domain import CompositionBlueprint, SessionRequest  # noqa: E402
from lofi_focus_tui.generation import prompt_engine  # noqa: E402
from lofi_focus_tui.generation.settings import GenerationSettings  # noqa: E402
from lofi_focus_tui.generation.vibe_engine import solve_musical_params  # noqa: E402
from lofi_focus_tui.options import (  # noqa: E402
    ENERGY_OPTIONS,
    FOCUS_OPTIONS,
    PRESET_OPTIONS,
    VIBE_OPTIONS,
)
from lofi_focus_tui.presets import expand_preset  # noqa: E402
from lofi_focus_tui.quality import AudioboxAnalyzer, build_report  # noqa: E402

DEFAULT_DURATION_SECONDS = 60
DEFAULT_OUTPUT_DIR = Path(".uat") / "vibe-audition"
GRADIO_ENDPOINT = "generation_wrapper"
MAX_AUDIO_BYTES = 200 * 1024 * 1024


# ---------------------------------------------------------------------------
# Dry-run: resolve the vibe through the real pipeline
# ---------------------------------------------------------------------------


def build_request(args: argparse.Namespace) -> SessionRequest:
    minutes = max(5, math.ceil(args.duration / 60))
    return SessionRequest(
        focus=args.focus,
        preset=args.preset,
        duration_minutes=minutes,
        energy=args.energy,
        style_tags=list(args.style),
        seed=args.seed,
        prompt=args.prompt,
        vibe=args.vibe,
    )


def _compose_lyrics(blueprint: CompositionBlueprint, duration_seconds: int) -> str:
    compose = prompt_engine.compose_instrumental_lyrics
    if "duration_seconds" in inspect.signature(compose).parameters:
        return compose(blueprint, duration_seconds)
    return compose(blueprint)


def resolve(args: argparse.Namespace) -> tuple[CompositionBlueprint, dict[str, Any]]:
    """Return the blueprint plus a JSON-ready description of what would be sent."""
    request = build_request(args)
    plan = expand_preset(request)
    blueprint = create_blueprint(plan)
    solved = solve_musical_params(
        vibe=request.vibe,
        prompt=request.prompt,
        preset=request.preset,
        energy=request.energy.value,
        focus=request.focus,
        seed=plan.seed,
        tempo_range=plan.tempo_range,
        style_tags=plan.style_traits,
    )
    caption = prompt_engine.compose_local_prompt(blueprint)
    lyrics = _compose_lyrics(blueprint, args.duration)
    vector = solved.vector
    info: dict[str, Any] = {
        "vibe": request.vibe,
        "prompt": request.prompt,
        "preset": request.preset,
        "energy": request.energy.value,
        "focus": request.focus,
        "style_tags": list(request.style_tags),
        "duration_seconds": args.duration,
        "seed": plan.seed,
        "vector": {
            "valence": round(vector.valence, 3),
            "arousal": round(vector.arousal, 3),
            "warmth": round(vector.warmth, 3),
            "space": round(vector.space, 3),
        },
        "matched_terms": list(solved.matched_terms),
        # What is actually sent to ACE-Step: the blueprint the app composes.
        "key_scale": prompt_engine.key_scale_for_metadata(blueprint.key_center),
        "tempo_bpm": blueprint.tempo_bpm,
        "meter": blueprint.meter,
        # What the vibe solver derived on its own, for cross-checking.
        "solver": {
            "key_scale": solved.key_scale,
            "tempo_bpm": solved.tempo_bpm,
            "meter": solved.meter,
            "mood": solved.mood_word,
            "articulation": solved.articulation,
            "space": solved.space_phrase,
            "patina": solved.patina_phrase,
        },
        "caption": caption,
        "caption_length": len(caption),
        "caption_tag_count": len([t for t in caption.split(",") if t.strip()]),
        "lyrics": lyrics,
    }
    return blueprint, info


def format_dry_run(info: dict[str, Any]) -> str:
    vec = info["vector"]
    solver = info["solver"]
    lines = [
        f"vibe      : {info['vibe']}"
        + (f"  (text: {info['prompt']!r})" if info["prompt"] else ""),
        f"setup     : preset={info['preset']} energy={info['energy']} focus={info['focus']}"
        f" seed={info['seed']} duration={info['duration_seconds']}s",
        f"vector    : valence={vec['valence']:+.2f} arousal={vec['arousal']:.2f}"
        f" warmth={vec['warmth']:.2f} space={vec['space']:.2f}",
    ]
    if info["matched_terms"]:
        lines.append(f"matched   : {', '.join(info['matched_terms'])}")
    lines += [
        f"key_scale : {info['key_scale']}",
        f"tempo_bpm : {info['tempo_bpm']}",
        f"meter     : {info['meter']}",
        f"solver    : {solver['key_scale']} / {solver['tempo_bpm']} BPM / {solver['meter']}"
        f" — {solver['mood']}, {solver['articulation']}, {solver['space']}, {solver['patina']}",
        "",
        f"caption ({info['caption_length']} chars, {info['caption_tag_count']} comma parts):",
        info["caption"],
        "",
        "lyrics:",
        info["lyrics"],
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Live generation
# ---------------------------------------------------------------------------


def generate_via_rest(
    api_url: str,
    blueprint: CompositionBlueprint,
    duration: int,
    settings: GenerationSettings,
    api_key: str = "",
    adapter: Any = None,
) -> tuple[Any, int, dict[str, Any]]:
    """Render with AceStepHttpAdapter; returns (audio, sample_rate, backend metadata)."""
    if adapter is None:
        from lofi_focus_tui.generation.http_ace_step import AceStepHttpAdapter

        adapter = AceStepHttpAdapter(base_url=api_url, api_key=api_key)
    try:
        result = adapter.generate(blueprint, duration, settings)
    finally:
        adapter.close()
    return result.audio, result.sample_rate, dict(result.metadata)


def _gradio_data(
    info: dict[str, Any], endpoint: str, overrides: dict[str, Any]
) -> list[Any]:
    """Build the positional `data` list for a Gradio endpoint from its /info schema."""
    schema = info["named_endpoints"].get(f"/{endpoint}")
    if schema is None:
        raise RuntimeError(f"Gradio server has no /{endpoint} endpoint")
    data: list[Any] = []
    used: set[str] = set()
    for param in schema["parameters"]:
        label = param["label"]
        if label in overrides:
            data.append(overrides[label])
            used.add(label)
        elif param.get("parameter_has_default"):
            data.append(param.get("parameter_default"))
        else:
            raise RuntimeError(f"Gradio /{endpoint} requires an unmapped parameter: {label!r}")
    missing = set(overrides) - used
    if missing:
        raise RuntimeError(f"Gradio /{endpoint} is missing expected parameters: {sorted(missing)}")
    return data


def _sse_events(response: httpx.Response):
    event = "message"
    data_lines: list[str] = []
    for line in response.iter_lines():
        if line == "":
            if data_lines:
                yield event, "\n".join(data_lines)
            event, data_lines = "message", []
        elif line.startswith("event:"):
            event = line[6:].strip()
        elif line.startswith("data:"):
            data_lines.append(line[5:].lstrip())
    if data_lines:
        yield event, "\n".join(data_lines)


def _gradio_audio_url(base: str, entry: Any) -> str:
    if not isinstance(entry, dict):
        raise RuntimeError(f"Gradio returned no audio (got {entry!r})")
    url = entry.get("url")
    if url:
        parsed, root = urllib.parse.urlparse(url), urllib.parse.urlparse(base)
        if (parsed.scheme, parsed.netloc) != (root.scheme, root.netloc):
            raise RuntimeError(f"Gradio returned an off-host audio URL {url} — refusing to fetch")
        return url
    path = entry.get("path")
    if not path:
        raise RuntimeError("Gradio audio result had neither url nor path")
    return f"{base}/gradio_api/file={urllib.parse.quote(path)}"


def generate_via_gradio(
    gradio_url: str,
    caption: str,
    lyrics: str,
    blueprint: CompositionBlueprint,
    duration: int,
    settings: GenerationSettings,
    *,
    key_scale: str,
    client: httpx.Client | None = None,
    timeout_seconds: float = 1800.0,
) -> tuple[Any, int, dict[str, Any]]:
    """Render on a running ACE-Step Gradio UI through its public /call API."""
    from lofi_focus_tui.audio.wav import read_wav_bytes

    base = gradio_url.rstrip("/")
    owns_client = client is None
    client = client or httpx.Client(
        timeout=httpx.Timeout(connect=10.0, read=timeout_seconds, write=60.0, pool=60.0)
    )
    seed = settings.seed if settings.seed >= 0 else blueprint.seed
    overrides: dict[str, Any] = {
        "Music Caption": caption,
        "Lyrics": lyrics,
        "BPM (Beats Per Minute)": int(blueprint.tempo_bpm),
        "Key": key_scale,
        "Time Signature": blueprint.meter.split("/", 1)[0],
        "DiT Inference Steps": settings.inference_steps,
        "Random Seed": False,
        "Seed": str(seed),
        "Audio Duration (seconds)": duration,
        "Batch Size": 1,
        "Audio Format": "wav",
        "Think": settings.enable_thinking,
        # Required for batch management wrapper (Gradio states from results_section)
        "Track Name": None,
        "LM Codes Hints": "",
        "Reference Audio": None,
        "Source Audio": None,
        "source caption": "",
        "source lyrics": "",
    }
    try:
        try:
            schema = client.get(f"{base}/gradio_api/info")
            schema.raise_for_status()
            schema_json = schema.json()
            data = _gradio_data(schema_json, GRADIO_ENDPOINT, overrides)
            submit = client.post(f"{base}/gradio_api/call/{GRADIO_ENDPOINT}", json={"data": data})
            submit.raise_for_status()
            event_id = submit.json()["event_id"]
            outputs: list[Any] | None = None
            with client.stream(
                "GET", f"{base}/gradio_api/call/{GRADIO_ENDPOINT}/{event_id}"
            ) as stream:
                stream.raise_for_status()
                for event, payload in _sse_events(stream):
                    if event == "complete":
                        outputs = json.loads(payload)
                        break
                    if event == "error":
                        raise RuntimeError(f"Gradio generation failed: {payload}")
            if not outputs:
                raise RuntimeError("Gradio stream ended without a complete event")
            audio_url = _gradio_audio_url(base, outputs[0])
            buffer = bytearray()
            with client.stream("GET", audio_url) as response:
                response.raise_for_status()
                for chunk in response.iter_bytes():
                    buffer.extend(chunk)
                    if len(buffer) > MAX_AUDIO_BYTES:
                        raise RuntimeError("Gradio audio exceeded the byte cap")
        except httpx.TransportError as exc:
            raise RuntimeError(f"cannot reach Gradio at {base}: {exc}") from exc
    finally:
        if owns_client:
            client.close()
    audio, sample_rate = read_wav_bytes(bytes(buffer))
    status = outputs[10] if len(outputs) > 10 and isinstance(outputs[10], str) else ""
    return audio, sample_rate, {"backend": "ace-step-gradio", "url": audio_url, "status": status}


def save_audition(
    out_root: Path,
    info: dict[str, Any],
    audio: Any,
    sample_rate: int,
    report: Any,
    backend: dict[str, Any],
) -> Path:
    import soundfile as sf

    stamp = time.strftime("%Y%m%d-%H%M%S")
    folder = out_root / f"{stamp}-{info['vibe']}-{info['preset']}-s{info['seed']}"
    folder.mkdir(parents=True, exist_ok=True)
    wav_path = folder / "audio.wav"
    sf.write(str(wav_path), audio, sample_rate, subtype="PCM_24")
    metadata = {
        **info,
        "backend": backend,
        "audio_path": str(wav_path),
        "sample_rate": sample_rate,
        "samples": int(len(audio)),
        "channels": 1 if getattr(audio, "ndim", 1) == 1 else int(audio.shape[1]),
        "quality": report.to_dict(),
    }
    (folder / "metadata.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    return folder


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _choices(options: Any) -> list[str]:
    return [str(getattr(key, "value", key)) for key in options]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Preview the vibe-engine prompt and optionally audition it on local ACE-Step.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--vibe", default="auto", choices=_choices(VIBE_OPTIONS))
    parser.add_argument("--prompt", default="", help="free-form vibe text, e.g. 'rainy window'")
    parser.add_argument("--preset", default="classic_lofi", choices=_choices(PRESET_OPTIONS))
    parser.add_argument("--energy", default="steady", choices=_choices(ENERGY_OPTIONS))
    parser.add_argument("--focus", default="deep_work", choices=_choices(FOCUS_OPTIONS))
    parser.add_argument(
        "--style", action="append", default=[], metavar="TAG", help="style tag (repeatable)"
    )
    parser.add_argument(
        "--duration",
        type=int,
        default=DEFAULT_DURATION_SECONDS,
        help=f"track length in seconds (default {DEFAULT_DURATION_SECONDS})",
    )
    parser.add_argument("--seed", type=int, default=None, help="seed (default: derived)")
    parser.add_argument("--json", action="store_true", help="print machine-readable JSON")
    gen = parser.add_argument_group("live generation")
    gen.add_argument("--generate", action="store_true", help="render on a live ACE-Step server")
    gen.add_argument("--api-url", help="ACE-Step REST API, e.g. http://127.0.0.1:8001")
    gen.add_argument("--api-key", default="", help="bearer token for --api-url")
    gen.add_argument("--gradio-url", help="running ACE-Step Gradio UI, e.g. http://127.0.0.1:7860")
    gen.add_argument("--steps", type=int, default=None, help="DiT inference steps (default 8)")
    gen.add_argument("--no-thinking", action="store_true", help="disable the 5Hz LM planner")
    gen.add_argument(
        "--audiobox",
        action="store_true",
        help="also score audio with AudioBox Aesthetics (CE/CU/PC/PQ) if available",
    )
    gen.add_argument("--out-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    return parser


def run(args: argparse.Namespace) -> int:
    if args.duration < 10 or args.duration > 600:
        raise SystemExit("--duration must be between 10 and 600 seconds")
    if args.generate and bool(args.api_url) == bool(args.gradio_url):
        raise SystemExit("--generate needs exactly one of --api-url or --gradio-url")
    blueprint, info = resolve(args)

    if not args.generate:
        print(json.dumps(info, indent=2) if args.json else format_dry_run(info))
        return 0

    overrides: dict[str, Any] = {"enable_thinking": not args.no_thinking, "seed": info["seed"]}
    if args.steps is not None:
        overrides["inference_steps"] = args.steps
    settings = GenerationSettings(**overrides)
    if not args.json:
        print(format_dry_run(info))
        print("\ngenerating...", flush=True)
    started = time.monotonic()
    if args.api_url:
        audio, sample_rate, backend = generate_via_rest(
            args.api_url, blueprint, args.duration, settings, api_key=args.api_key
        )
    else:
        audio, sample_rate, backend = generate_via_gradio(
            args.gradio_url,
            info["caption"],
            info["lyrics"],
            blueprint,
            args.duration,
            settings,
            key_scale=info["key_scale"],
        )
    backend["elapsed_seconds"] = round(time.monotonic() - started, 1)
    scores = None
    if args.audiobox:
        analyzer = AudioboxAnalyzer()
        scores = analyzer.scores_for(audio, sample_rate)
        if analyzer.last_error:
            backend["audiobox_error"] = analyzer.last_error
    report = build_report(audio, sample_rate, scores)
    folder = save_audition(args.out_dir, info, audio, sample_rate, report, backend)
    summary = {"folder": str(folder), "quality": report.to_dict(), "backend": backend}
    if args.json:
        print(json.dumps({**info, **summary}, indent=2))
    else:
        print(f"saved     : {folder}/audio.wav (+ metadata.json) in {backend['elapsed_seconds']}s")
        quality_line = (
            f"quality   : dip_ratio={report.dip_ratio:.3f}"
            f" sustained_fraction={report.sustained_fraction:.3f}"
        )
        if any(
            v is not None
            for v in (report.scores.ce, report.scores.cu, report.scores.pc, report.scores.pq)
        ):
            quality_line += (
                f" CE={report.scores.ce:.2f} CU={report.scores.cu:.2f}"
                f" PC={report.scores.pc:.2f} PQ={report.scores.pq:.2f}"
            )
        print(quality_line)
        for suggestion in report.suggestions:
            print(f"suggest   : {suggestion}")
    return 0


def main(argv: list[str] | None = None) -> int:
    return run(build_parser().parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
