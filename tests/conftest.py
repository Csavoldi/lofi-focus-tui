"""Shared fixtures for the live ACE-Step HTTP acceptance tests.

``LOFI_UAT_*`` environment variables gate the live gates (see
``docs/user-acceptance-testing.md``). ``live_ace_step_config`` skips cleanly
when ``LOFI_UAT_ACE_STEP_BASE_URL`` is unset so the default suite stays fully
hermetic.

Environment variables:

- ``LOFI_UAT_ACE_STEP_BASE_URL`` — required; the live service base URL.
- ``LOFI_UAT_ACE_STEP_API_KEY`` — optional; the service API key (default "").
- ``LOFI_UAT_ACE_STEP_SECONDS`` — seconds per generated session (default 10).
- ``LOFI_UAT_ACE_STEP_TIMEOUT_SECONDS`` — generation timeout in seconds (default 1800).
- ``LOFI_UAT_ACE_STEP_POLL_SECONDS`` — poll interval in seconds (default 5).
- ``LOFI_UAT_ACE_STEP_INFERENCE_STEPS`` — inference steps (default 8).
- ``LOFI_UAT_ACE_STEP_SEED`` — deterministic seed (default 12345).
- ``LOFI_UAT_OUTPUT_DIR`` — output root for UAT artifacts (default ``.uat/ace-step-http``).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import pytest


@dataclass(frozen=True)
class LiveAceStepConfig:
    """Configuration for live ACE-Step HTTP acceptance tests."""

    base_url: str
    api_key: str
    seconds: int
    timeout_seconds: float
    poll_interval_seconds: float
    inference_steps: int
    seed: int
    output_dir: Path


def _env_str(name: str, default: str = "") -> str:
    return os.environ.get(name, "").strip() or default


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    return int(raw) if raw else default


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    return float(raw) if raw else default


@pytest.fixture
def live_ace_step_config() -> LiveAceStepConfig:
    """Return live ACE-Step settings from the environment, skipping when unset."""
    base_url = os.environ.get("LOFI_UAT_ACE_STEP_BASE_URL", "").strip()
    if not base_url:
        pytest.skip("set LOFI_UAT_ACE_STEP_BASE_URL to run the live ACE-Step-1.5 gates")
    return LiveAceStepConfig(
        base_url=base_url,
        api_key=_env_str("LOFI_UAT_ACE_STEP_API_KEY"),
        seconds=_env_int("LOFI_UAT_ACE_STEP_SECONDS", 10),
        timeout_seconds=_env_float("LOFI_UAT_ACE_STEP_TIMEOUT_SECONDS", 1800.0),
        poll_interval_seconds=_env_float("LOFI_UAT_ACE_STEP_POLL_SECONDS", 5.0),
        inference_steps=_env_int("LOFI_UAT_ACE_STEP_INFERENCE_STEPS", 8),
        seed=_env_int("LOFI_UAT_ACE_STEP_SEED", 12345),
        output_dir=Path(_env_str("LOFI_UAT_OUTPUT_DIR", ".uat/ace-step-http")),
    )
