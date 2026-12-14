import pytest
from pydantic import ValidationError

from lofi_focus_tui.composition import create_blueprint, create_chunk_blueprint
from lofi_focus_tui.domain import CompositionBlueprint, EnergyLevel, SessionPlan, SessionRequest
from lofi_focus_tui.generation.prompt_engine import (
    MAX_CORE_TAGS,
    MAX_PROMPT_LENGTH,
    append_prompt_parts,
    compose_enriched_prompt,
    compose_instrumental_lyrics,
    compose_local_prompt,
    key_scale_for_metadata,
)
from lofi_focus_tui.presets import expand_preset


def make_request(**overrides):
    values = {
        "preset": "classic_lofi",
        "duration_minutes": 30,
        "energy": EnergyLevel.STEADY,
    }
    values.update(overrides)
    return SessionRequest(**values)


@pytest.fixture
def golden_blueprint():
    return CompositionBlueprint(
        session_id="session",
        seed=1,
        prompt="rainy room",
        texture_layers=[" dusty tape ", "", "soft piano"],
        motif="motif",
        drum_feel="drums",
        bass_behavior="bass",
        energy=EnergyLevel.STEADY,
        focus="deep_work",
        focus_constraints=["minimal variation", " stable tempo ", "", "no abrupt changes"],
        tempo_bpm=80,
        key_center="D minor",
        meter="4/4",
        arrangement_sections=["warmup", "", "steady_work"],
        boundary_constraints=[" stable tempo ", ""],
        continuation_constraints=["carry motif"],
        harmonic_palette=[],
    )


def test_compose_local_prompt_has_canonical_golden_output(golden_blueprint):
    assert compose_local_prompt(golden_blueprint) == (
        "relaxed instrumental lo-fi: motif, drums, bass, dusty tape, soft piano. "
        "easy mid-tempo pulse. continuous pad bed under the beat, smoothly connected "
        "phrases, steady relaxed pulse. rainy room. unobtrusive and hypnotic for deep "
        "focus. minimal variation, stable tempo, smooth transitions, recurring motif"
    )


def test_compose_local_prompt_adds_smoothness_phrase_for_every_energy(golden_blueprint):
    golden_blueprint.focus_constraints = []
    golden_blueprint.boundary_constraints = []
    golden_blueprint.continuation_constraints = []
    golden_blueprint.prompt = ""
    golden_blueprint.section = ""
    golden_blueprint.focus = "reading"

    golden_blueprint.energy = EnergyLevel.AMBIENT
    assert "weightless suspended flow" in compose_local_prompt(golden_blueprint)
    golden_blueprint.energy = EnergyLevel.LOW
    assert "held pad bed" in compose_local_prompt(golden_blueprint)
    golden_blueprint.energy = EnergyLevel.CHILL
    assert "soft cushioned groove" in compose_local_prompt(golden_blueprint)
    golden_blueprint.energy = EnergyLevel.STEADY
    assert "continuous pad bed under the beat" in compose_local_prompt(golden_blueprint)
    golden_blueprint.energy = EnergyLevel.HIGH
    result = compose_local_prompt(golden_blueprint)
    assert "continuous pad bed under the beat" in result
    assert "steady relaxed pulse" not in result
    golden_blueprint.energy = EnergyLevel.PEAK
    assert "full dense harmonic layer" in compose_local_prompt(golden_blueprint)

    for focus in ("creative_flow", "study", "sprint", "late_night", "meditation", "workout"):
        golden_blueprint.focus = focus
        golden_blueprint.energy = EnergyLevel.STEADY
        assert compose_local_prompt(golden_blueprint)

    for section in ("creative", "drive", "nocturnal", "stillness", "peak"):
        golden_blueprint.section = section
        assert compose_local_prompt(golden_blueprint)


def test_compose_local_prompt_leads_with_preset_genre_tags():
    plan = expand_preset(make_request(preset="jazz_vinyl", seed=2))

    result = compose_local_prompt(create_blueprint(plan))

    assert result.startswith("jazz, vinyl, ")
    assert "instrumental lo-fi:" in result


def test_compose_local_prompt_adds_qualitative_tempo(golden_blueprint):
    golden_blueprint.tempo_bpm = 74
    assert "slow, unhurried tempo" in compose_local_prompt(golden_blueprint)
    golden_blueprint.tempo_bpm = 112
    assert "steady up-tempo pulse" in compose_local_prompt(golden_blueprint)
    golden_blueprint.tempo_bpm = 122
    assert "driving up-tempo momentum" in compose_local_prompt(golden_blueprint)


def test_compose_local_prompt_marks_vocal_mode_in_genre(golden_blueprint):
    golden_blueprint.vocal_mode = "vocals"

    assert compose_local_prompt(golden_blueprint).startswith(
        "relaxed lo-fi with vocals:"
    )


def test_compose_local_prompt_handles_category_only_and_empty_items(golden_blueprint):
    golden_blueprint.prompt = ""
    golden_blueprint.texture_layers = [" ", "rain", "", "  "]
    golden_blueprint.focus_constraints = []
    golden_blueprint.arrangement_sections = []
    golden_blueprint.boundary_constraints = []
    golden_blueprint.continuation_constraints = []

    result = compose_local_prompt(golden_blueprint)

    assert result == (
        "relaxed instrumental lo-fi: motif, drums, bass, rain. "
        "easy mid-tempo pulse. continuous pad bed under the beat, smoothly connected "
        "phrases, steady relaxed pulse. unobtrusive and hypnotic for deep focus"
    )
    assert "  " not in result


def test_compose_local_prompt_is_deterministic_and_preserves_user_wording(golden_blueprint):
    first = compose_local_prompt(golden_blueprint)
    second = compose_local_prompt(golden_blueprint)

    assert first == second
    assert "rainy room" in first
    assert ". " in first


def test_compose_local_prompt_keeps_technical_values_out_of_the_caption(golden_blueprint):
    result = compose_local_prompt(golden_blueprint)

    assert str(golden_blueprint.tempo_bpm) not in result
    assert "bpm" not in result.lower()
    assert "meter" not in result.lower()
    assert "key center: d minor" not in result.lower()


def test_compose_local_prompt_rewrites_constraints_positively(golden_blueprint):
    golden_blueprint.boundary_constraints = [
        "preserve stable tempo",
        "preserve key center",
        "preserve shared motif",
        "avoid abrupt section jumps",
    ]
    golden_blueprint.continuation_constraints = [
        "match the previous chunk's loudness at the transition",
        "avoid a sharp transient at the transition",
    ]

    result = compose_local_prompt(golden_blueprint)

    assert "steady consistent tempo" in result
    assert "consistent key center" in result
    assert "recurring signature motif" in result
    assert "smooth section transitions" in result
    assert "smooth transition from the previous section" in result
    assert "loudness" not in result
    lowered = result.lower()
    for marker in ("no ", "not ", "avoid ", "preserve "):
        assert marker not in lowered


def test_compose_local_prompt_drops_unknown_negatives_and_keeps_unknown_positives(
    golden_blueprint,
):
    golden_blueprint.continuation_constraints = [
        "whispered saxophone accents",
        "no loud hits",
    ]

    result = compose_local_prompt(golden_blueprint)

    assert "whispered saxophone accents" in result
    assert "loud hits" not in result


def test_compose_local_prompt_describes_chunk_section():
    plan = expand_preset(make_request(prompt="late-night rainy room", seed=5))
    chunk = create_chunk_blueprint(plan, chunk_index=1, chunk_count=3)

    result = compose_local_prompt(chunk)

    assert chunk.section == "steady_work"
    assert "steady main section" in result


def test_compose_instrumental_lyrics_defaults_to_instrumental_tag(golden_blueprint):
    assert compose_instrumental_lyrics(golden_blueprint) == "[Instrumental]"


def test_compose_instrumental_lyrics_uses_section_structure_tags():
    plan = expand_preset(make_request(seed=3))
    warmup = create_chunk_blueprint(plan, chunk_index=0, chunk_count=3)
    steady = create_chunk_blueprint(plan, chunk_index=1, chunk_count=3)
    cooldown = create_chunk_blueprint(plan, chunk_index=2, chunk_count=3)

    assert compose_instrumental_lyrics(warmup) == "[Intro - steady]"
    assert compose_instrumental_lyrics(steady) == "[Main Theme - steady]"
    assert compose_instrumental_lyrics(cooldown) == "[Outro - steady]"


def test_compose_instrumental_lyrics_is_empty_for_vocal_mode(golden_blueprint):
    golden_blueprint.vocal_mode = "vocals"

    assert compose_instrumental_lyrics(golden_blueprint) == ""


def test_key_scale_for_metadata_maps_app_keys_to_model_anchor_keys():
    assert key_scale_for_metadata("minor pentatonic") == "A Minor"
    assert key_scale_for_metadata(" D minor ") == "D minor"


@pytest.mark.parametrize(
    ("parts", "expected"),
    [
        (["x" * MAX_PROMPT_LENGTH, "tail"], "x" * MAX_PROMPT_LENGTH),
        (["x" * (MAX_PROMPT_LENGTH - 3), "tail"], "x" * (MAX_PROMPT_LENGTH - 3) + ". t"),
        (["x" * (MAX_PROMPT_LENGTH - 2), "tail"], "x" * (MAX_PROMPT_LENGTH - 2)),
    ],
)
def test_append_prompt_parts_obeys_512_character_boundary(parts, expected):
    result = append_prompt_parts(parts)

    assert result == expected
    assert len(result) <= MAX_PROMPT_LENGTH
    assert result == result.rstrip()
    assert not result.endswith(". ")


def test_compose_enriched_prompt_uses_stripped_caption_without_user_prompt(golden_blueprint):
    golden_blueprint.prompt = "  "

    assert compose_enriched_prompt(golden_blueprint, "  a generated caption  ") == (
        "a generated caption"
    )


def test_compose_enriched_prompt_appends_caption_to_user_prompt(golden_blueprint):
    golden_blueprint.prompt = "  user wording  "

    assert compose_enriched_prompt(golden_blueprint, "  generated caption  ") == (
        "user wording. generated caption"
    )


def test_compose_enriched_prompt_trims_whitespace_and_respects_caption_boundary(golden_blueprint):
    golden_blueprint.prompt = "  user wording  "

    result = compose_enriched_prompt(golden_blueprint, f"  {'caption' * 200}  ")

    assert result.startswith("user wording. caption")
    assert len(result) == MAX_PROMPT_LENGTH
    assert result == result.rstrip()
    assert not result.endswith(". ")


def test_compose_enriched_prompt_uses_full_trimmed_caption_at_boundary(golden_blueprint):
    golden_blueprint.prompt = "  "
    caption = f"  {'x' * MAX_PROMPT_LENGTH}  "

    assert compose_enriched_prompt(golden_blueprint, caption) == "x" * MAX_PROMPT_LENGTH


def test_prompt_is_stripped_and_whitespace_only_becomes_empty():
    assert make_request(prompt="  rainy evening  ").prompt == "rainy evening"
    assert make_request(prompt=" \t\n ").prompt == ""


def test_prompt_accepts_raw_unicode_lengths_up_to_512():
    assert len(make_request(prompt="é" * 511).prompt) == 511
    assert len(make_request(prompt="é" * 512).prompt) == 512


def test_prompt_rejects_raw_unicode_longer_than_512():
    with pytest.raises(ValidationError):
        make_request(prompt="é" * 513)


def test_prompt_rejects_decomposed_value_over_raw_length_limit():
    with pytest.raises(ValidationError):
        make_request(prompt=("e" + chr(0x301)) * 257)


def test_prompt_rejects_non_string_values():
    with pytest.raises(ValidationError):
        make_request(prompt=123)


def test_vocal_mode_is_stripped_and_lowercased():
    assert make_request(vocal_mode="  VoCaLs ").vocal_mode == "vocals"


def test_prompt_and_vocal_mode_default_values():
    request = make_request()
    assert request.prompt == ""
    assert request.vocal_mode == "instrumental"


def test_prompt_and_vocal_mode_propagate_through_blueprints():
    plan = expand_preset(
        make_request(prompt="late-night rainy room", vocal_mode="vocals", seed=7)
    )
    blueprint = create_blueprint(plan)
    chunk = create_chunk_blueprint(plan, chunk_index=0, chunk_count=1)

    for value in (plan, blueprint, chunk):
        assert value.prompt == "late-night rainy room"
        assert value.vocal_mode == "vocals"


@pytest.mark.parametrize("value", ["", "  ", 123])
def test_vocal_mode_rejects_blank_and_non_string_values(value):
    with pytest.raises(ValidationError):
        make_request(vocal_mode=value)


def test_session_plan_defaults_new_fields_when_validating_old_payload():
    plan = SessionPlan(
        session_id="session",
        focus="deep_work",
        seed=1,
        preset="classic_lofi",
        duration_minutes=30,
        energy=EnergyLevel.STEADY,
        phases=[],
        tempo_range=(72, 88),
        key_center="minor pentatonic",
        style_traits=[],
        avoid_traits=[],
        focus_constraints=[],
        continuity_requirements=[],
    )
    payload = plan.model_dump()
    payload.pop("prompt")
    payload.pop("vocal_mode")
    restored = SessionPlan.model_validate(payload)
    assert restored.prompt == ""
    assert restored.vocal_mode == "instrumental"
    assert SessionPlan.model_validate({**payload, "vocal_mode": "  VoCaLs "}).vocal_mode == "vocals"


def test_composition_blueprint_defaults_new_fields_when_validating_old_payload():
    blueprint = CompositionBlueprint(
        session_id="session",
        seed=1,
        focus="deep_work",
        focus_constraints=[],
        tempo_bpm=80,
        key_center="minor pentatonic",
        harmonic_palette=[],
        motif="motif",
        drum_feel="laid back",
        bass_behavior="steady",
        texture_layers=[],
        arrangement_sections=[],
        boundary_constraints=[],
    )
    payload = blueprint.model_dump()
    payload.pop("prompt")
    payload.pop("vocal_mode")
    payload.pop("energy")
    restored = CompositionBlueprint.model_validate(payload)
    assert restored.prompt == ""
    assert restored.vocal_mode == "instrumental"
    assert restored.energy == EnergyLevel.STEADY
    assert CompositionBlueprint.model_validate(
        {**payload, "vocal_mode": "  VoCaLs "}
    ).vocal_mode == "vocals"


def _count_core_tags(caption: str) -> int:
    header = caption.split(". ", 1)[0]
    if ": " in header:
        style, instruments = header.split(": ", 1)
        style_tags = [tag.strip() for tag in style.split(",") if tag.strip()]
        inst_tags = [tag.strip() for tag in instruments.split(",") if tag.strip()]
        return len(style_tags) + len(inst_tags) + 1  # +1 for qualitative tempo slot
    return len([tag.strip() for tag in header.split(",") if tag.strip()]) + 1


def test_compose_local_prompt_enforces_12_tag_budget_with_priority_drops(golden_blueprint):
    overloaded = golden_blueprint.model_copy(
        update={
            "genre_tags": "jazz, vinyl",
            "vibe_mood": "warm nostalgic",
            "motif": "rhodes melody",
            "drum_feel": "brushed kit",
            "bass_behavior": "upright bass",
            "texture_layers": [
                "rain",
                "coffee chatter",
                "distant train",
                "fireplace",
                "wind chimes",
                "sustained warm pad bed",
            ],
            "vibe_articulation": "laid-back pocketed phrasing",
            "vibe_space": "warm balanced stereo space",
            "vibe_patina": "soft analog warmth",
        }
    )

    caption = compose_local_prompt(overloaded)

    assert _count_core_tags(caption) <= MAX_CORE_TAGS
    # Protected core tags and smoothness pad bed must never drop.
    for protected in (
        "jazz",
        "vinyl",
        "warm nostalgic",
        "relaxed instrumental lo-fi:",
        "rhodes melody",
        "brushed kit",
        "upright bass",
        "easy mid-tempo pulse",
        "continuous pad bed under the beat",
    ):
        assert protected in caption
    # Lowest-priority patina and space drop before articulation / earlier textures.
    assert "soft analog warmth" not in caption
    assert "warm balanced stereo space" not in caption
    assert "wind chimes" not in caption
    assert "laid-back pocketed phrasing" in caption


def test_compose_local_prompt_suppresses_conflicting_patina_and_space(golden_blueprint):
    dusty_conflict = golden_blueprint.model_copy(
        update={
            "genre_tags": "jazz, vinyl",
            "texture_layers": ["dusty tape", "intimate room"],
            "vibe_patina": "clean polished studio sheen",
            "vibe_space": "wide lush ambient reverb",
        }
    )
    dusty_caption = compose_local_prompt(dusty_conflict)
    assert "clean polished studio sheen" not in dusty_caption
    assert "wide lush ambient reverb" not in dusty_caption

    clean_conflict = golden_blueprint.model_copy(
        update={
            "genre_tags": "ambient",
            "texture_layers": ["clean studio synth"],
            "vibe_patina": "warm tape saturation and subtle vinyl dust",
            "vibe_space": "intimate close-mic room",
        }
    )
    clean_caption = compose_local_prompt(clean_conflict)
    assert "warm tape saturation" not in clean_caption
    assert "intimate close-mic room" not in clean_caption


def test_compose_local_prompt_strips_negated_user_vibe_text(golden_blueprint):
    negated = golden_blueprint.model_copy(update={"prompt": "not dark, cozy coffee shop"})
    caption = compose_local_prompt(negated)
    assert "cozy coffee shop" in caption
    assert "not dark" not in caption.lower()

    negated_only = golden_blueprint.model_copy(update={"prompt": "not melancholic"})
    only_caption = compose_local_prompt(negated_only)
    assert "not melancholic" not in only_caption.lower()


def test_compose_instrumental_lyrics_duration_aware_and_single_arg_compatible():
    rainy_bp = create_blueprint(
        expand_preset(make_request(vibe="rainy_melancholy", energy=EnergyLevel.LOW, seed=4))
    )
    sunlit_bp = create_blueprint(
        expand_preset(make_request(vibe="sunlit_calm", energy=EnergyLevel.LOW, seed=4))
    )

    # Single-arg legacy call and short durations stay "[Instrumental]".
    assert compose_instrumental_lyrics(rainy_bp) == "[Instrumental]"
    assert compose_instrumental_lyrics(rainy_bp, duration_seconds=30) == "[Instrumental]"

    # Long single-track durations produce vibe-shaped multi-section arcs.
    rainy_arc = compose_instrumental_lyrics(rainy_bp, duration_seconds=180)
    sunlit_arc = compose_instrumental_lyrics(sunlit_bp, duration_seconds=180)
    for tag in ("[Intro", "[Main Theme", "[Development", "[Bridge", "[Outro"):
        assert tag in rainy_arc
        assert tag in sunlit_arc
    assert rainy_arc != sunlit_arc

    # Multi-chunk blueprints preserve section-boundary tags regardless of duration.
    chunk = create_chunk_blueprint(
        expand_preset(make_request(vibe="rainy_melancholy", seed=4)),
        chunk_index=1,
        chunk_count=3,
    )
    assert compose_instrumental_lyrics(chunk, duration_seconds=180) == "[Main Theme - steady]"

    # Vocal mode always returns empty string.
    vocal_bp = rainy_bp.model_copy(update={"vocal_mode": "vocals"})
    assert compose_instrumental_lyrics(vocal_bp, duration_seconds=180) == ""


def test_compose_local_prompt_includes_texture_caption_phrase():
    """Texture caption phrase is included in core budget when set."""

    blueprint = CompositionBlueprint(
        session_id="session",
        seed=1,
        prompt="",
        texture_layers=["soft piano"],
        motif="motif",
        drum_feel="drums",
        bass_behavior="bass",
        energy=EnergyLevel.STEADY,
        focus="deep_work",
        focus_constraints=[],
        tempo_bpm=80,
        key_center="D minor",
        meter="4/4",
        arrangement_sections=["steady_work"],
        boundary_constraints=[],
        harmonic_palette=[],
        texture="vinyl_crackle",
    )
    caption = compose_local_prompt(blueprint)
    # Texture phrase should appear in caption
    assert "vinyl crackle" in caption


def test_compose_local_prompt_texture_conflict_suppresses_patina():
    """When texture covers similar cues, patina is suppressed to avoid duplication."""
    blueprint = CompositionBlueprint(
        session_id="session",
        seed=1,
        prompt="",
        texture_layers=["soft piano"],
        motif="motif",
        drum_feel="drums",
        bass_behavior="bass",
        energy=EnergyLevel.STEADY,
        focus="deep_work",
        focus_constraints=[],
        tempo_bpm=80,
        key_center="D minor",
        meter="4/4",
        arrangement_sections=["steady_work"],
        boundary_constraints=[],
        harmonic_palette=[],
        texture="tape_saturation",
        vibe_patina="warm tape saturation and subtle vinyl dust",
    )
    caption = compose_local_prompt(blueprint)
    # Texture phrase should appear
    assert "tape saturation" in caption
    # Patina should be suppressed because texture already covers tape/vinyl cues
    # The patina phrase contains "tape" and "vinyl" which conflict with texture
    assert "warm tape saturation and subtle vinyl dust" not in caption


def test_compose_local_prompt_texture_respects_12_tag_budget():
    """Texture phrase is included within the 12-tag budget."""
    blueprint = CompositionBlueprint(
        session_id="session",
        seed=1,
        prompt="",
        texture_layers=["rain", "coffee chatter", "sustained warm pad bed"],
        motif="rhodes melody",
        drum_feel="brushed kit",
        bass_behavior="upright bass",
        energy=EnergyLevel.STEADY,
        focus="deep_work",
        focus_constraints=[],
        tempo_bpm=80,
        key_center="D minor",
        meter="4/4",
        arrangement_sections=["steady_work"],
        boundary_constraints=[],
        harmonic_palette=[],
        genre_tags="jazz",
        vibe_mood="warm nostalgic",
        texture="warm_analog",
    )
    caption = compose_local_prompt(blueprint)
    # Should respect budget
    assert _count_core_tags(caption) <= MAX_CORE_TAGS
    # Texture phrase should be present (not dropped)
    assert "warm analog character" in caption


def test_club_preset_and_glorpy_slang_suppress_lofi_guardrails_and_emit_drops():
    plan = expand_preset(
        make_request(
            preset="experimental_bass",
            vibe="glorpy",
            style_tags=["lofi", "neo_soul"],
            prompt="with alien froggy textures",
            seed=7,
        )
    )
    assert "sharp transients" not in plan.avoid_traits
    assert "sudden drops" not in plan.avoid_traits

    blueprint = create_blueprint(plan)
    assert blueprint.style_family == "club"
    assert blueprint.tempo_bpm >= 138

    caption = compose_local_prompt(blueprint)
    assert "instrumental electronic:" in caption
    assert "instrumental lo-fi" not in caption
    assert "sustained warm pad bed" not in caption
    assert "unobtrusive and hypnotic" not in caption
    assert "punchy club mix" in caption
    assert "wet squelchy resonant low-pass filter bass" in caption
    assert "glorpy" not in caption
    assert "froggy" not in caption
    assert "neo soul" not in caption
    assert "with alien textures" in caption

    lyrics = compose_instrumental_lyrics(blueprint, duration_seconds=60)
    assert "[Build-Up" in lyrics
    assert "[Drop" in lyrics
    assert "[Breakdown" in lyrics


def test_club_preset_keeps_explicit_club_style_tags():
    plan = expand_preset(
        make_request(
            preset="uk_garage",
            vibe="donky",
            style_tags=["club", "sub_bass"],
            seed=11,
        )
    )
    blueprint = create_blueprint(plan)
    caption = compose_local_prompt(blueprint)
    assert "uk garage, 2-step garage, instrumental electronic:" in caption
    assert "rubbery hollow FM donk bass" in caption
    assert "sub bass" in caption
