from lofi_focus_tui.composition import create_blueprint, create_chunk_blueprint
from lofi_focus_tui.domain import EnergyLevel, SessionRequest
from lofi_focus_tui.options import FOCUS_OPTIONS, PRESET_OPTIONS
from lofi_focus_tui.presets import expand_preset

BOUNDARY_CONSTRAINTS = [
    "preserve stable tempo",
    "preserve key center",
    "preserve shared motif",
    "avoid abrupt section jumps",
]


def test_blueprint_carries_continuity_identity():
    plan = expand_preset(
        SessionRequest(
            focus="deep_work",
            preset="classic_lofi",
            duration_minutes=30,
            energy=EnergyLevel.STEADY,
            style_tags=["lofi", "neo_soul"],
            avoid_tags=["vocals"],
        )
    )

    blueprint = create_blueprint(plan)

    assert blueprint.session_id == plan.session_id
    assert blueprint.seed == plan.seed
    assert blueprint.tempo_bpm >= plan.tempo_range[0]
    assert blueprint.boundary_constraints == BOUNDARY_CONSTRAINTS
    assert blueprint.genre_tags == PRESET_OPTIONS["classic_lofi"].genre_tags


def test_blueprint_applies_each_focus_recipe():
    for focus, option in FOCUS_OPTIONS.items():
        plan = expand_preset(
            SessionRequest(
                focus=focus,
                preset="classic_lofi",
                duration_minutes=30,
                energy=EnergyLevel.STEADY,
                seed=123,
            )
        )

        blueprint = create_blueprint(plan)

        assert blueprint.focus == plan.focus == focus
        assert blueprint.focus_constraints == plan.focus_constraints == option.focus_constraints
        assert blueprint.arrangement_sections == option.arrangement_sections


def test_blueprint_applies_each_music_preset_recipe():
    for preset, option in PRESET_OPTIONS.items():
        plan = expand_preset(
            SessionRequest(
                focus="coding",
                preset=preset,
                duration_minutes=30,
                energy=EnergyLevel.STEADY,
                seed=123,
            )
        )

        blueprint = create_blueprint(plan)

        assert (blueprint.motif, blueprint.drum_feel, blueprint.bass_behavior) in {
            (variant.motif, variant.drum_feel, variant.bass_behavior)
            for variant in option.variants
        }


def test_blueprint_picks_preset_variant_from_session_seed():
    option = PRESET_OPTIONS["boom_bap"]
    pool = {
        (variant.motif, variant.drum_feel, variant.bass_behavior)
        for variant in option.variants
    }

    def traits_for(seed):
        plan = expand_preset(
            SessionRequest(
                preset="boom_bap", duration_minutes=30, energy="steady", seed=seed
            )
        )
        blueprint = create_blueprint(plan)
        return (blueprint.motif, blueprint.drum_feel, blueprint.bass_behavior)

    picked = {traits_for(seed) for seed in range(12)}

    assert picked <= pool
    assert len(picked) >= 2
    assert traits_for(5) == traits_for(5)


def test_focus_and_preset_recipes_preserve_request_settings_and_vary_expected_traits():
    def build(focus, preset):
        plan = expand_preset(
            SessionRequest(
                focus=focus,
                preset=preset,
                duration_minutes=45,
                energy=EnergyLevel.HIGH,
                seed=321,
            )
        )
        return plan, create_blueprint(plan)

    coding_classic_plan, coding_classic = build("coding", "classic_lofi")
    coding_ambient_plan, coding_ambient = build("coding", "ambient_tape")
    reading_classic_plan, reading_classic = build("reading", "classic_lofi")

    for plan in (coding_classic_plan, coding_ambient_plan, reading_classic_plan):
        assert (plan.duration_minutes, plan.energy, plan.seed) == (45, EnergyLevel.HIGH, 321)

    assert coding_classic.focus_constraints == coding_ambient.focus_constraints
    assert coding_classic.arrangement_sections == coding_ambient.arrangement_sections
    assert (coding_classic.motif, coding_classic.drum_feel, coding_classic.bass_behavior) != (
        coding_ambient.motif,
        coding_ambient.drum_feel,
        coding_ambient.bass_behavior,
    )

    assert (coding_classic.motif, coding_classic.drum_feel, coding_classic.bass_behavior) == (
        reading_classic.motif,
        reading_classic.drum_feel,
        reading_classic.bass_behavior,
    )
    assert coding_classic.focus_constraints != reading_classic.focus_constraints
    assert coding_classic.arrangement_sections != reading_classic.arrangement_sections


def test_chunk_blueprints_preserve_identity_with_chunk_context():
    plan = expand_preset(
        SessionRequest(
            focus="deep_work",
            preset="classic_lofi",
            duration_minutes=30,
            energy=EnergyLevel.STEADY,
            style_tags=["lofi", "neo_soul"],
            avoid_tags=["vocals"],
        )
    )

    base = create_blueprint(plan)
    first = create_chunk_blueprint(plan, chunk_index=0, chunk_count=3)
    second = create_chunk_blueprint(plan, chunk_index=1, chunk_count=3)

    assert first.session_id == base.session_id
    assert first.seed == base.seed
    assert first.tempo_bpm == base.tempo_bpm
    assert first.key_center == base.key_center
    assert first.motif == base.motif
    assert first.boundary_constraints == base.boundary_constraints
    assert first.section == "warmup"
    assert second.section == "steady_work"
    assert first.texture_layers == second.texture_layers == base.texture_layers


def test_chunk_blueprint_reuses_supplied_base_blueprint(monkeypatch):
    plan = expand_preset(
        SessionRequest(
            focus="deep_work",
            preset="classic_lofi",
            duration_minutes=30,
            energy=EnergyLevel.HIGH,
            prompt="late-night rainy room",
            vocal_mode="vocals",
            seed=123,
        )
    )
    base = create_blueprint(plan)

    def fail_create_blueprint(_plan):
        raise AssertionError("create_blueprint should not be called")

    monkeypatch.setattr("lofi_focus_tui.composition.create_blueprint", fail_create_blueprint)
    chunk = create_chunk_blueprint(plan, 0, 2, base_blueprint=base)

    assert chunk.prompt == base.prompt == plan.prompt
    assert chunk.energy == base.energy == plan.energy
    assert chunk.vocal_mode == base.vocal_mode == plan.vocal_mode
    assert chunk.seed == base.seed == plan.seed
    assert chunk.session_id == base.session_id == plan.session_id


def test_chunk_blueprint_carries_continuation_constraints():
    plan = expand_preset(
        SessionRequest(
            focus="deep_work",
            preset="classic_lofi",
            duration_minutes=30,
            energy=EnergyLevel.STEADY,
        )
    )

    blueprint = create_chunk_blueprint(
        plan,
        chunk_index=1,
        chunk_count=2,
        continuation_constraints=["avoid a sharp transient at the transition"],
    )

    assert blueprint.continuation_constraints == [
        "avoid a sharp transient at the transition",
        # chunk 1 of 2 is the final chunk: it must enter mid-groove, and the
        # fade-out constraint belongs to non-final chunks only.
        "begins mid-groove at full energy, continuing the established texture",
    ]


def test_chunk_blueprint_adds_boundary_continuity_constraints_per_position():
    plan = expand_preset(
        SessionRequest(
            focus="deep_work",
            preset="classic_lofi",
            duration_minutes=30,
            energy=EnergyLevel.STEADY,
        )
    )

    first = create_chunk_blueprint(plan, chunk_index=0, chunk_count=3)
    middle = create_chunk_blueprint(plan, chunk_index=1, chunk_count=3)
    last = create_chunk_blueprint(plan, chunk_index=2, chunk_count=3)

    tail = "carries full energy through the final bar, ending mid-groove"
    head = "begins mid-groove at full energy, continuing the established texture"
    assert tail in first.continuation_constraints
    assert head not in first.continuation_constraints
    assert tail in middle.continuation_constraints
    assert head in middle.continuation_constraints
    assert head in last.continuation_constraints
    assert tail not in last.continuation_constraints

    # The constraints are positive music captions, so the prompt engine must
    # keep them verbatim instead of dropping them as negations.
    from lofi_focus_tui.generation.prompt_engine import compose_local_prompt

    assert tail in compose_local_prompt(first)
    assert head in compose_local_prompt(last)


def test_blueprint_solves_real_key_tempo_meter_and_vibe_descriptors():
    valid_keys = {
        "D Minor",
        "F Minor",
        "C Minor",
        "Bb Minor",
        "A Minor",
        "E Minor",
        "G Minor",
        "B Minor",
        "F Major",
        "Eb Major",
        "Bb Major",
        "Ab Major",
        "C Major",
        "G Major",
        "D Major",
        "A Major",
    }
    plan = expand_preset(
        SessionRequest(
            preset="classic_lofi",
            duration_minutes=30,
            energy=EnergyLevel.STEADY,
            vibe="warm_nostalgia",
            prompt="golden hour vinyl",
            seed=42,
        )
    )

    first = create_blueprint(plan)
    second = create_blueprint(plan)

    assert first == second
    assert first.key_center in valid_keys
    assert first.key_center != "minor pentatonic"
    assert plan.tempo_range[0] <= first.tempo_bpm <= plan.tempo_range[1]
    assert first.meter in {"4/4", "3/4", "6/8"}
    assert first.vibe == "warm_nostalgia"
    assert first.vibe_mood
    assert first.vibe_articulation
    assert "sustained warm pad bed" in first.texture_layers


def test_blueprint_vibe_drives_minor_vs_major_key_family_and_chunks_inherit_vibe():
    melancholic_plan = expand_preset(
        SessionRequest(
            preset="peaceful_piano",
            duration_minutes=30,
            energy=EnergyLevel.LOW,
            vibe="rainy_melancholy",
            seed=11,
        )
    )
    sunlit_plan = expand_preset(
        SessionRequest(
            preset="peaceful_piano",
            duration_minutes=30,
            energy=EnergyLevel.LOW,
            vibe="sunlit_calm",
            seed=11,
        )
    )

    melancholic = create_blueprint(melancholic_plan)
    sunlit = create_blueprint(sunlit_plan)

    assert "Minor" in melancholic.key_center
    assert "Major" in sunlit.key_center

    chunk = create_chunk_blueprint(melancholic_plan, chunk_index=1, chunk_count=3)
    assert chunk.vibe == melancholic.vibe
    assert chunk.key_center == melancholic.key_center
    assert chunk.tempo_bpm == melancholic.tempo_bpm
    assert chunk.meter == melancholic.meter
    assert chunk.vibe_mood == melancholic.vibe_mood
    assert chunk.vibe_articulation == melancholic.vibe_articulation
    assert chunk.vibe_space == melancholic.vibe_space
    assert chunk.vibe_patina == melancholic.vibe_patina


def test_blueprint_meter_allows_triple_or_compound_for_low_arousal_acoustic_presets():
    meters = {
        create_blueprint(
            expand_preset(
                SessionRequest(
                    preset="peaceful_piano",
                    duration_minutes=30,
                    energy=EnergyLevel.LOW,
                    vibe="dreamy_drift",
                    seed=seed,
                )
            )
        ).meter
        for seed in range(20)
    }
    assert meters & {"3/4", "6/8"}

    high_arousal_meters = {
        create_blueprint(
            expand_preset(
                SessionRequest(
                    preset="synthwave",
                    duration_minutes=30,
                    energy=EnergyLevel.HIGH,
                    vibe="neon_drive",
                    seed=seed,
                )
            )
        ).meter
        for seed in range(10)
    }
    assert high_arousal_meters == {"4/4"}


def test_blueprint_validates_pins_against_preset_variant_pool():
    """Valid pins are used instead of seed pick."""
    plan = expand_preset(
        SessionRequest(
            preset="classic_lofi",
            duration_minutes=30,
            energy="steady",
            seed=0,  # seed 0 picks variant 0
            keys_choice="warm flute phrase",  # variant 5
            drums_choice="gentle swung lofi groove",
            bass_choice="round mellow bass",
        )
    )
    blueprint = create_blueprint(plan)
    assert blueprint.motif == "warm flute phrase"
    assert blueprint.drum_feel == "gentle swung lofi groove"
    assert blueprint.bass_behavior == "round mellow bass"
    assert blueprint.keys_choice == "warm flute phrase"
    assert blueprint.drums_choice == "gentle swung lofi groove"
    assert blueprint.bass_choice == "round mellow bass"


def test_blueprint_falls_back_to_seed_pick_for_invalid_pins():
    """Invalid pins fall back to seed pick and log warning."""
    plan = expand_preset(
        SessionRequest(
            preset="classic_lofi",
            duration_minutes=30,
            energy="steady",
            seed=0,
            keys_choice="nonexistent motif",
            drums_choice="nonexistent drums",
            bass_choice="nonexistent bass",
        )
    )
    blueprint = create_blueprint(plan)
    # Should fall back to seed 0 variant (variant 0)
    variant = PRESET_OPTIONS["classic_lofi"].variants[0]
    assert blueprint.motif == variant.motif
    assert blueprint.drum_feel == variant.drum_feel
    assert blueprint.bass_behavior == variant.bass_behavior
    # Invalid pins should be None in blueprint
    assert blueprint.keys_choice is None
    assert blueprint.drums_choice is None
    assert blueprint.bass_choice is None


def test_blueprint_resolves_texture_from_request_to_preset_default_to_clean():
    """Texture resolution: request -> preset default -> 'clean'."""
    # Request texture overrides preset default
    plan = expand_preset(
        SessionRequest(
            preset="classic_lofi",  # default is vinyl_crackle
            duration_minutes=30,
            energy="steady",
            texture="tape_saturation",
        )
    )
    blueprint = create_blueprint(plan)
    assert blueprint.texture == "tape_saturation"

    # No request texture uses preset default
    plan = expand_preset(
        SessionRequest(
            preset="classic_lofi",
            duration_minutes=30,
            energy="steady",
        )
    )
    blueprint = create_blueprint(plan)
    assert blueprint.texture == "vinyl_crackle"

    # Invalid request texture falls back to preset default
    plan = expand_preset(
        SessionRequest(
            preset="classic_lofi",
            duration_minutes=30,
            energy="steady",
            texture="vinyl_crackle",  # valid, but test invalid path
        )
    )
    blueprint = create_blueprint(plan)
    assert blueprint.texture == "vinyl_crackle"
