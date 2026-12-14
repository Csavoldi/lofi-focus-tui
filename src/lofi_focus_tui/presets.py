import hashlib
from uuid import uuid4

from lofi_focus_tui.domain import EnergyLevel, SessionPhase, SessionPlan, SessionRequest
from lofi_focus_tui.options import FOCUS_OPTIONS, PRESET_OPTIONS


def _tempo_range(base: tuple[int, int], energy: EnergyLevel) -> tuple[int, int]:
    low, high = base
    span = high - low
    half = span // 2
    if energy == EnergyLevel.AMBIENT:
        return (max(45, low - 8), low + max(2, span // 4))
    if energy == EnergyLevel.LOW:
        return (low, low + half)
    if energy == EnergyLevel.CHILL:
        return (low + span // 5, low + (span * 3) // 5)
    if energy == EnergyLevel.HIGH:
        return (low + half, high)
    if energy == EnergyLevel.PEAK:
        return (low + (span * 3) // 4, high + 6)
    return base


def expand_preset(request: SessionRequest) -> SessionPlan:
    preset_option = PRESET_OPTIONS[request.preset]
    tempo_range = _tempo_range(preset_option.tempo_range, request.energy)
    avoid_traits = [tag.replace("_", " ") for tag in request.avoid_tags]
    legacy_vocal_tags = {"vocals", "no vocals"}
    avoid_traits = [
        tag
        for tag in avoid_traits
        if tag.replace("_", " ").strip().lower() not in legacy_vocal_tags
        or request.vocal_mode == "instrumental"
    ]
    if request.vocal_mode == "instrumental":
        avoid_traits.append("vocals")
    if preset_option.style_family == "focus":
        avoid_traits.extend(["sharp transients", "sudden drops"])
    seed = request.seed
    if seed is None:
        payload = "|".join([request.preset, str(request.duration_minutes), *request.style_tags])
        seed = int.from_bytes(hashlib.sha256(payload.encode("utf-8")).digest()[:4], "big") % 2**31

    return SessionPlan(
        session_id=str(uuid4()),
        focus=request.focus,
        seed=seed,
        preset=request.preset,
        duration_minutes=request.duration_minutes,
        energy=request.energy,
        phases=[SessionPhase.WARMUP, SessionPhase.STEADY_WORK, SessionPhase.COOLDOWN],
        tempo_range=tempo_range,
        key_center="minor pentatonic",
        style_traits=[tag.replace("_", " ") for tag in request.style_tags],
        avoid_traits=sorted(set(avoid_traits)),
        focus_constraints=list(FOCUS_OPTIONS[request.focus].focus_constraints),
        continuity_requirements=[
            "stable tempo",
            "consistent key center",
            "shared motif",
            "no abrupt section jumps",
        ],
        prompt=request.prompt,
        vocal_mode=request.vocal_mode,
        vibe=request.vibe,
        texture=request.texture,
        keys_choice=request.keys_choice,
        drums_choice=request.drums_choice,
        bass_choice=request.bass_choice,
    )
