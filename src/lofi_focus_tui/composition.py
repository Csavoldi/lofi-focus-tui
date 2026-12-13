import logging

from lofi_focus_tui.domain import CompositionBlueprint, SessionPlan
from lofi_focus_tui.generation.vibe_engine import solve_musical_params
from lofi_focus_tui.options import FOCUS_OPTIONS, PRESET_OPTIONS, TEXTURE_OPTIONS

logger = logging.getLogger(__name__)

# Every focus session asks for a continuous bed under the beat: without it
# the model defaults to a sparse drum-forward mix whose ~30 dB dips between
# beat events read as hiccups (measured 2026-10-15, scripts/listen.py).
BED_TEXTURE_LAYER = "sustained warm pad bed"

def _resolve_pin(pinned: str | None, pool: list[str], label: str) -> str | None:
    """Return the pinned value if valid, else None (fall back to seed pick)."""
    if not pinned:
        return None
    if pinned in pool:
        return pinned
    logger.warning("Invalid %s pin %r not in preset pool; falling back to auto", label, pinned)
    return None


def _resolve_texture(requested: str | None, preset_default: str) -> str:
    """Resolve effective texture: request -> preset default -> 'clean'."""
    if requested and requested in TEXTURE_OPTIONS:
        return requested
    if preset_default and preset_default in TEXTURE_OPTIONS:
        return preset_default
    return "clean"


_DEFAULT_LOFI_STYLE_TRAITS = frozenset({"lofi", "neo soul"})


def create_blueprint(plan: SessionPlan) -> CompositionBlueprint:
    focus = FOCUS_OPTIONS[plan.focus]
    preset = PRESET_OPTIONS[plan.preset]
    variant = preset.variants[plan.seed % len(preset.variants)]

    # Validate pins against the active preset's variant pool.
    motif_pool = [v.motif for v in preset.variants]
    drum_pool = [v.drum_feel for v in preset.variants]
    bass_pool = [v.bass_behavior for v in preset.variants]

    keys_choice = _resolve_pin(plan.keys_choice, motif_pool, "keys")
    drums_choice = _resolve_pin(plan.drums_choice, drum_pool, "drums")
    bass_choice = _resolve_pin(plan.bass_choice, bass_pool, "bass")

    # Use pinned values instead of seed pick when valid.
    motif = keys_choice if keys_choice else variant.motif
    drum_feel = drums_choice if drums_choice else variant.drum_feel
    bass_behavior = bass_choice if bass_choice else variant.bass_behavior

    # Resolve effective texture: request -> preset default -> "clean".
    texture = _resolve_texture(plan.texture, preset.default_texture)

    solved = solve_musical_params(
        vibe=plan.vibe,
        prompt=plan.prompt,
        preset=plan.preset,
        energy=plan.energy.value,
        focus=plan.focus,
        seed=plan.seed,
        tempo_range=plan.tempo_range,
        style_tags=plan.style_traits,
    )
    is_club = (preset.style_family == "club") or solved.is_club
    texture_layers = list(plan.style_traits)
    if is_club:
        if texture_layers and all(
            trait.strip().lower() in _DEFAULT_LOFI_STYLE_TRAITS for trait in texture_layers
        ):
            # Suppress the TUI's default lo-fi focus style tags on club/dubstep sessions
            # unless the user picked an explicit non-lofi style like "club, sub_bass".
            texture_layers = []
    elif BED_TEXTURE_LAYER not in texture_layers:
        texture_layers.append(BED_TEXTURE_LAYER)

    return CompositionBlueprint(
        session_id=plan.session_id,
        seed=plan.seed,
        focus=plan.focus,
        focus_constraints=list(plan.focus_constraints),
        tempo_bpm=solved.tempo_bpm,
        meter=solved.meter,
        key_center=solved.key_scale,
        harmonic_palette=["i", "VI", "III", "VII"],
        motif=motif,
        drum_feel=drum_feel,
        bass_behavior=bass_behavior,
        texture_layers=texture_layers,
        genre_tags=preset.genre_tags,
        arrangement_sections=list(focus.arrangement_sections),
        boundary_constraints=[
            "preserve stable tempo",
            "preserve key center",
            "preserve shared motif",
            "avoid abrupt section jumps",
        ],
        prompt=plan.prompt,
        vocal_mode=plan.vocal_mode,
        energy=plan.energy,
        vibe=plan.vibe,
        vibe_mood=solved.mood_word,
        vibe_articulation=solved.articulation,
        vibe_space=solved.space_phrase,
        vibe_patina=solved.patina_phrase,
        texture=texture,
        keys_choice=keys_choice,
        drums_choice=drums_choice,
        bass_choice=bass_choice,
        style_family="club" if is_club else "focus",
        sound_design_tags=list(solved.sound_design_tags),
    )


def create_chunk_blueprint(
    plan: SessionPlan,
    chunk_index: int,
    chunk_count: int,
    continuation_constraints: list[str] | None = None,
    base_blueprint: CompositionBlueprint | None = None,
) -> CompositionBlueprint:
    blueprint = base_blueprint if base_blueprint is not None else create_blueprint(plan)
    section = blueprint.arrangement_sections[
        min(chunk_index, len(blueprint.arrangement_sections) - 1)
    ]
    constraints = list(continuation_constraints or [])
    if chunk_count > 1:
        # The model tends to treat every generation as a complete song, fading
        # out at the end and fading in at the start; at internal chunk
        # boundaries those fades stack into seconds of near-silence. Ask for
        # energy held through the final bar / a mid-groove entry instead.
        if chunk_index < chunk_count - 1:
            constraints.append("carries full energy through the final bar, ending mid-groove")
        if chunk_index > 0:
            constraints.append(
                "begins mid-groove at full energy, continuing the established texture"
            )
    return blueprint.model_copy(
        update={
            "section": section,
            "continuation_constraints": constraints,
        }
    )
