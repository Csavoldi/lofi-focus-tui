#!/usr/bin/env python3
"""Offline studio mastering & A/B comparison utility for existing WAV files.

Example usage:
    .venv/bin/python scripts/master_wav.py path/to/audio.wav --all
    .venv/bin/python scripts/master_wav.py path/to/audio.wav --profile warm_tape
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from lofi_focus_tui.audio.mastering import (
    MASTERING_PROFILES,
    VALID_MASTERING_PROFILES,
    master_session_audio,
)
from lofi_focus_tui.audio.normalization import DEFAULT_TARGET_LUFS, DEFAULT_TRUE_PEAK_DB
from lofi_focus_tui.audio.output import write_wav24
from lofi_focus_tui.audio.wav import read_wav_file


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Apply studio mastering profiles to an existing WAV file for A/B auditioning."
    )
    parser.add_argument("input_wav", type=Path, help="Path to source WAV file")
    parser.add_argument(
        "--profile",
        choices=VALID_MASTERING_PROFILES,
        default="studio",
        help="Mastering profile to apply (default: studio)",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Render all active profiles (studio, warm_tape, lofi_vinyl, punchy, clean)",
    )
    parser.add_argument(
        "--backend",
        choices=("auto", "pedalboard", "numpy"),
        default="auto",
        help="DSP backend (default: auto)",
    )
    parser.add_argument(
        "--preset",
        default=None,
        help="Optional preset hint when --profile auto is selected",
    )
    parser.add_argument(
        "--texture",
        default=None,
        help="Optional texture hint when --profile auto is selected",
    )
    parser.add_argument(
        "--target-lufs",
        type=float,
        default=DEFAULT_TARGET_LUFS,
        help=f"Integrated loudness target in LUFS (default: {DEFAULT_TARGET_LUFS})",
    )
    parser.add_argument(
        "--true-peak-db",
        type=float,
        default=DEFAULT_TRUE_PEAK_DB,
        help=f"True-peak limiter ceiling in dBTP (default: {DEFAULT_TRUE_PEAK_DB})",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path(".uat/master-ab"),
        help="Directory to write mastered WAV files (default: .uat/master-ab)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    if not args.input_wav.exists():
        print(f"Error: file not found: {args.input_wav}", file=sys.stderr)
        return 2

    audio, sample_rate = read_wav_file(args.input_wav)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    stem = args.input_wav.stem
    profiles = list(MASTERING_PROFILES.keys()) if args.all else [args.profile]

    header = (
        f"{'PROFILE':<12} {'ENGINE':<10} {'IN LUFS':>8} {'OUT LUFS':>9} "
        f"{'TRUE PK':>8} {'GR dB':>7} {'TIME':>6}  OUTPUT"
    )
    print(header)
    print("-" * len(header))

    for profile in profiles:
        t0 = time.perf_counter()
        mastered, report = master_session_audio(
            audio,
            sample_rate,
            profile=profile,
            preset=args.preset,
            texture=args.texture,
            backend=args.backend,
            target_lufs=args.target_lufs,
            true_peak_db=args.true_peak_db,
        )
        out_path = args.out_dir / f"{stem}_{report.profile}.wav"
        write_wav24(out_path, mastered, sample_rate, dither=True)
        elapsed = time.perf_counter() - t0
        print(
            f"{report.profile:<12} {report.engine:<10} "
            f"{report.input_lufs:>8.2f} {report.output_lufs:>9.2f} "
            f"{report.true_peak_db:>8.2f} {report.limiter_reduction_db:>7.2f} "
            f"{elapsed:>5.2f}s  {out_path}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
