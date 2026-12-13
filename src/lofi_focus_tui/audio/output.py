import json
import re
import shutil
import wave
from pathlib import Path

import numpy as np

from lofi_focus_tui.audio.normalization import (
    DEFAULT_TARGET_LUFS,
    DEFAULT_TRUE_PEAK_DB,
    apply_tpdf_dither,
    master_audio,
)
from lofi_focus_tui.generation.base import GenerationResult


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")
    return (slug or "session")[:40]


def write_wav24(
    path: Path,
    audio: np.ndarray,
    sample_rate: int,
    *,
    dither: bool = True,
    dither_seed: int | None = None,
) -> Path:
    """Write mono or stereo float32 audio as a 24-bit PCM WAV file with optional TPDF dither."""
    samples = np.asarray(audio, dtype=np.float32)
    if dither:
        samples = apply_tpdf_dither(samples, bit_depth=24, seed=dither_seed)
    else:
        samples = np.clip(samples, -1.0, 1.0).astype(np.float32, copy=False)

    try:
        import soundfile as sf
    except ImportError:
        channels = samples.shape[1] if samples.ndim == 2 else 1
        max_val = float(1 << 23)
        quantized = np.clip(
            np.round(samples.astype(np.float64) * max_val),
            -(1 << 23),
            (1 << 23) - 1,
        ).astype("<i4")
        raw = quantized.view(np.uint8).reshape(-1, 4)[:, :3].tobytes()
        with wave.open(str(path), "wb") as wav:
            wav.setnchannels(channels)
            wav.setsampwidth(3)
            wav.setframerate(sample_rate)
            wav.writeframes(raw)
        return path

    sf.write(str(path), samples, sample_rate, format="WAV", subtype="PCM_24")
    return path


class OutputManager:
    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def create_session_dir(self, session_id: str, preset: str) -> Path:
        directory = self.base_dir / f"{session_id}_{slugify(preset)}"
        directory.mkdir(parents=True, exist_ok=True)
        return directory

    def save_wav(
        self,
        result: GenerationResult,
        directory: Path,
        filename: str = "audio.wav",
        *,
        master: bool = True,
        target_lufs: float = DEFAULT_TARGET_LUFS,
        true_peak_db: float = DEFAULT_TRUE_PEAK_DB,
        bit_depth: int = 24,
        dither: bool = True,
    ) -> Path:
        if bit_depth not in (16, 24):
            raise ValueError(f"bit_depth must be 16 or 24, got {bit_depth}")
        path = directory / filename
        audio = np.asarray(result.audio, dtype=np.float32)
        already_mastered = (
            isinstance(result.metadata, dict)
            and isinstance(result.metadata.get("mastering"), dict)
        )
        if master and not already_mastered:
            audio = master_audio(
                audio,
                result.sample_rate,
                target_lufs=target_lufs,
                true_peak_db=true_peak_db,
                dither_bits=(bit_depth if dither else None),
            )
            applied_dither = False
        else:
            applied_dither = dither

        if bit_depth == 24:
            return write_wav24(path, audio, result.sample_rate, dither=applied_dither)

        if applied_dither:
            audio = apply_tpdf_dither(audio, bit_depth=16)
        channels = audio.shape[1] if audio.ndim == 2 else 1
        pcm = np.clip(audio, -1.0, 1.0)
        pcm = (pcm * np.iinfo(np.int16).max).astype(np.int16)
        with wave.open(str(path), "wb") as wav:
            wav.setnchannels(channels)
            wav.setsampwidth(2)
            wav.setframerate(result.sample_rate)
            wav.writeframes(pcm.tobytes())
        return path

    def save_metadata(self, metadata: dict, directory: Path) -> Path:
        path = directory / "metadata.json"
        path.write_text(
            json.dumps(metadata, indent=2, sort_keys=True),
            encoding="utf-8",
        )
        return path

    def export_session(self, audio_path: Path, directory: Path) -> tuple[Path, Path]:
        audio_path = Path(audio_path).expanduser()
        if not audio_path.is_file():
            raise FileNotFoundError(f"audio file not found: {audio_path}")
        metadata_path = audio_path.parent / "metadata.json"
        if not metadata_path.is_file():
            raise FileNotFoundError(f"metadata file not found: {metadata_path}")

        export_dir = Path(directory).expanduser()
        session_dir = export_dir / audio_path.parent.name
        session_dir.mkdir(parents=True, exist_ok=True)
        exported_audio = session_dir / "audio.wav"
        exported_metadata = session_dir / "metadata.json"
        shutil.copy2(audio_path, exported_audio)
        shutil.copy2(metadata_path, exported_metadata)
        return exported_audio, exported_metadata
