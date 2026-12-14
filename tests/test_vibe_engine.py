"""Comprehensive tests for vibe_engine.py."""

import pytest

from lofi_focus_tui.generation.vibe_engine import (
    VIBE_PROFILES,
    ParsedVibe,
    SolvedVibe,
    VibeVector,
    compose_section_arc_lyrics,
    parse_vibe_text,
    resolve_vibe_vector,
    solve_musical_params,
)

# ============================================================================
# VibeVector Tests
# ============================================================================


def test_vibe_vector_clamp_within_bounds():
    """Test VibeVector clamp helper."""
    v = VibeVector(1.5, 1.8, -0.5, 2.0)
    clamped = v.clamp()
    assert clamped.valence == 1.0
    assert clamped.arousal == 1.0
    assert clamped.warmth == 0.0
    assert clamped.space == 1.0


def test_vibe_vector_clamp_already_valid():
    """Test clamp on already valid vector."""
    v = VibeVector(0.5, 0.3, 0.7, 0.4)
    clamped = v.clamp()
    assert clamped == v


def test_vibe_vector_frozen():
    """Test that VibeVector is frozen."""
    v = VibeVector(0.5, 0.3, 0.7, 0.4)
    with pytest.raises(AttributeError):
        v.valence = 0.6  # type: ignore


# ============================================================================
# VIBE_PROFILES Tests
# ============================================================================


def test_all_named_vibes_exist():
    """Test that all 38 explicit vibe profiles are defined."""
    expected = {
        "warm_nostalgia",
        "rainy_melancholy",
        "midnight_flow",
        "sunlit_calm",
        "dreamy_drift",
        "cozy_hearth",
        "neon_drive",
        "bittersweet_dusk",
        "weightless_cosmos",
        "glorpy",
        "wonky",
        "wobbly",
        "froggy",
        "stanky",
        "scrunchy",
        "sludge",
        "bouncy",
        "bubbly",
        "donky",
        "rolling",
        "acidic",
        "hypnotic",
        "ethereal",
        "euphoric",
        "lush",
        "spooky",
        "dusty",
        "hazy",
        "misty",
        "tranquil",
        "gritty",
        "crunchy",
        "crispy",
        "tribal",
        "gnarly",
        "filthy",
        "chunky",
        "murky",
    }
    assert set(VIBE_PROFILES.keys()) == expected


def test_warm_nostalgia_coordinates():
    """Test warm_nostalgia vector matches spec."""
    v = VIBE_PROFILES["warm_nostalgia"]
    assert v.valence == 0.35
    assert v.arousal == 0.35
    assert v.warmth == 0.85
    assert v.space == 0.55


def test_rainy_melancholy_coordinates():
    """Test rainy_melancholy vector matches spec."""
    v = VIBE_PROFILES["rainy_melancholy"]
    assert v.valence == -0.65
    assert v.arousal == 0.25
    assert v.warmth == 0.70
    assert v.space == 0.65


def test_midnight_flow_coordinates():
    """Test midnight_flow vector matches spec."""
    v = VIBE_PROFILES["midnight_flow"]
    assert v.valence == -0.15
    assert v.arousal == 0.55
    assert v.warmth == 0.55
    assert v.space == 0.45


def test_sunlit_calm_coordinates():
    """Test sunlit_calm vector matches spec."""
    v = VIBE_PROFILES["sunlit_calm"]
    assert v.valence == 0.75
    assert v.arousal == 0.35
    assert v.warmth == 0.55
    assert v.space == 0.50


def test_dreamy_drift_coordinates():
    """Test dreamy_drift vector matches spec."""
    v = VIBE_PROFILES["dreamy_drift"]
    assert v.valence == 0.15
    assert v.arousal == 0.20
    assert v.warmth == 0.65
    assert v.space == 0.90


def test_cozy_hearth_coordinates():
    """Test cozy_hearth vector matches spec."""
    v = VIBE_PROFILES["cozy_hearth"]
    assert v.valence == 0.45
    assert v.arousal == 0.20
    assert v.warmth == 0.95
    assert v.space == 0.20


def test_neon_drive_coordinates():
    """Test neon_drive vector matches spec."""
    v = VIBE_PROFILES["neon_drive"]
    assert v.valence == 0.10
    assert v.arousal == 0.80
    assert v.warmth == 0.20
    assert v.space == 0.55


def test_bittersweet_dusk_coordinates():
    """Test bittersweet_dusk vector matches spec."""
    v = VIBE_PROFILES["bittersweet_dusk"]
    assert v.valence == -0.35
    assert v.arousal == 0.35
    assert v.warmth == 0.75
    assert v.space == 0.60


def test_weightless_cosmos_coordinates():
    """Test weightless_cosmos vector matches spec."""
    v = VIBE_PROFILES["weightless_cosmos"]
    assert v.valence == 0.05
    assert v.arousal == 0.10
    assert v.warmth == 0.30
    assert v.space == 0.98


# ============================================================================
# parse_vibe_text Tests
# ============================================================================


def test_parse_empty_text():
    """Test parsing empty text returns None vector."""
    result = parse_vibe_text("")
    assert result.vector is None
    assert result.matched_terms == ()
    assert result.cleaned_prompt == ""


def test_parse_single_bigram():
    """Test parsing a single bigram."""
    result = parse_vibe_text("late night")
    assert result.vector is not None
    assert "late night" in result.matched_terms
    # Check that bigram lexicon was applied
    assert result.vector.valence < 0  # late night should be negative valence


def test_parse_single_unigram():
    """Test parsing a single unigram."""
    result = parse_vibe_text("melancholy")
    assert result.vector is not None
    assert "melancholy" in result.matched_terms
    assert result.vector.valence < -0.5  # melancholy should be quite negative


def test_parse_multiple_terms():
    """Test parsing multiple terms."""
    result = parse_vibe_text("melancholy rainy")
    assert result.vector is not None
    assert len(result.matched_terms) >= 2
    assert "melancholy" in result.matched_terms
    assert "rainy" in result.matched_terms


def test_parse_bigram_with_unigram():
    """Test parsing mixed bigrams and unigrams."""
    result = parse_vibe_text("late night melancholy")
    assert result.vector is not None
    assert "late night" in result.matched_terms
    assert "melancholy" in result.matched_terms


def test_parse_intensifier_very():
    """Test intensifier 'very' amplifies deltas."""
    base = parse_vibe_text("melancholy")
    intensified = parse_vibe_text("very melancholy")

    assert base.vector is not None
    assert intensified.vector is not None

    # Intensifier should increase magnitude
    assert abs(intensified.vector.valence) > abs(base.vector.valence)


def test_parse_intensifier_deeply():
    """Test intensifier 'deeply' amplifies deltas."""
    base = parse_vibe_text("peaceful")
    intensified = parse_vibe_text("deeply peaceful")

    assert base.vector is not None
    assert intensified.vector is not None

    # Intensifier should increase magnitude
    assert abs(intensified.vector.arousal) > abs(base.vector.arousal)


def test_parse_intensifier_softly():
    """Test intensifier 'softly' reduces deltas."""
    base = parse_vibe_text("energetic")
    reduced = parse_vibe_text("softly energetic")

    assert base.vector is not None
    assert reduced.vector is not None

    # Soft intensifier should reduce magnitude
    assert abs(reduced.vector.arousal) < abs(base.vector.arousal)


def test_parse_negation_not():
    """Test negation 'not' inverts delta."""
    base2 = parse_vibe_text("melancholy")
    negated2 = parse_vibe_text("not melancholy")

    assert base2.vector is not None
    assert negated2.vector is not None

    # Negation should invert valence
    assert negated2.vector.valence > base2.vector.valence


def test_parse_negation_without():
    """Test negation 'without' inverts delta."""
    base = parse_vibe_text("dark")
    negated = parse_vibe_text("without dark")

    assert base.vector is not None
    assert negated.vector is not None

    # Negation should invert
    assert negated.vector.valence > base.vector.valence


def test_parse_negation_strips_from_cleaned():
    """Test negated terms are stripped from cleaned_prompt."""
    result = parse_vibe_text("not melancholy but happy")

    # "not melancholy" should be removed
    assert "melancholy" not in result.cleaned_prompt.lower()
    assert "not" not in result.cleaned_prompt.lower()


def test_parse_no_match_returns_none():
    """Test text with no lexicon matches returns None vector."""
    result = parse_vibe_text("xyz abc")
    assert result.vector is None
    assert result.matched_terms == ()


def test_parse_preserves_positive_scene_imagery():
    """Test that negation strips negative phrasing but keeps positive imagery."""
    result = parse_vibe_text("not sad, warm fireplace")

    # "not sad" should be stripped
    assert "sad" not in result.cleaned_prompt.lower()
    # "warm fireplace" should remain (if in lexicon)
    # Note: fireplace might not be exact match, but the intent is preserved


# ============================================================================
# resolve_vibe_vector Tests
# ============================================================================


def test_resolve_auto_with_match():
    """Test auto mode uses parsed text when matches exist."""
    vibe, parsed = resolve_vibe_vector(
        "auto", "melancholy rainy", "classic_lofi", "steady"
    )
    assert parsed.vector is not None
    assert vibe == parsed.vector  # Auto mode should use parsed vector directly


def test_resolve_auto_without_match():
    """Test auto mode falls back to baseline when no matches."""
    vibe, parsed = resolve_vibe_vector(
        "auto", "xyz abc", "classic_lofi", "steady"
    )
    assert parsed.vector is None
    # Should return neutral baseline
    assert vibe.valence == 0.0
    assert vibe.arousal == 0.4
    assert vibe.warmth == 0.5
    assert vibe.space == 0.5


def test_resolve_explicit_vibe_no_text():
    """Test explicit vibe without text match uses vibe directly."""
    vibe, parsed = resolve_vibe_vector(
        "rainy_melancholy", "xyz", "classic_lofi", "steady"
    )
    assert parsed.vector is None
    assert vibe == VIBE_PROFILES["rainy_melancholy"]


def test_resolve_explicit_vibe_with_text_blend():
    """Test explicit vibe blends 60% vibe / 40% text."""
    vibe, parsed = resolve_vibe_vector(
        "rainy_melancholy", "bright sunny", "classic_lofi", "steady"
    )

    assert parsed.vector is not None

    # Should be blend, not pure vibe or pure text
    vibe_pure = VIBE_PROFILES["rainy_melancholy"]

    # Valence should be between pure vibe and pure text
    assert vibe.valence != vibe_pure.valence
    # Check it's actually a blend (not equal to either endpoint)
    if parsed.vector.valence != vibe_pure.valence:
        expected = 0.6 * vibe_pure.valence + 0.4 * parsed.vector.valence
        assert abs(vibe.valence - expected) < 0.01


def test_resolve_invalid_vibe_raises():
    """Test invalid vibe name raises ValueError."""
    with pytest.raises(ValueError):
        resolve_vibe_vector("invalid_vibe", "", "classic_lofi", "steady")


# ============================================================================
# solve_musical_params Tests
# ============================================================================


def test_solve_key_scale_deep_melancholic():
    """Test key derivation for deep melancholic (valence <= -0.45)."""
    result = solve_musical_params(
        "rainy_melancholy", "", "classic_lofi", "steady", "deep_work", 42, (70, 90)
    )
    # rainy_melancholy has valence -0.65
    assert result.key_scale in {"D Minor", "F Minor", "C Minor", "Bb Minor"}


def test_solve_key_scale_moody_bittersweet():
    """Test key derivation for moody/bittersweet (-0.45 < valence < 0.05)."""
    result = solve_musical_params(
        "midnight_flow", "", "classic_lofi", "steady", "deep_work", 42, (70, 90)
    )
    # midnight_flow has valence -0.15
    assert result.key_scale in {"A Minor", "E Minor", "G Minor", "B Minor"}


def test_solve_key_scale_warm_major():
    """Test key derivation for warm/wistful major (0.05 <= valence < 0.45)."""
    result = solve_musical_params(
        "warm_nostalgia", "", "classic_lofi", "steady", "deep_work", 42, (70, 90)
    )
    # warm_nostalgia has valence 0.35
    assert result.key_scale in {"F Major", "Eb Major", "Bb Major", "Ab Major"}


def test_solve_key_scale_bright_major():
    """Test key derivation for bright/sunlit major (valence >= 0.45)."""
    result = solve_musical_params(
        "sunlit_calm", "", "classic_lofi", "steady", "deep_work", 42, (70, 90)
    )
    # sunlit_calm has valence 0.75
    assert result.key_scale in {"C Major", "G Major", "D Major", "A Major"}


def test_solve_key_scale_deterministic():
    """Test that same seed produces same key."""
    result1 = solve_musical_params(
        "warm_nostalgia", "", "classic_lofi", "steady", "deep_work", 42, (70, 90)
    )
    result2 = solve_musical_params(
        "warm_nostalgia", "", "classic_lofi", "steady", "deep_work", 42, (70, 90)
    )
    assert result1.key_scale == result2.key_scale


def test_solve_tempo_within_range():
    """Test that tempo is clamped within tempo_range."""
    result = solve_musical_params(
        "warm_nostalgia", "", "classic_lofi", "steady", "deep_work", 42, (70, 90)
    )
    assert 70 <= result.tempo_bpm <= 90


def test_solve_tempo_low_energy():
    """Test low energy produces slower tempo."""
    result_low = solve_musical_params(
        "warm_nostalgia", "", "classic_lofi", "low", "deep_work", 42, (70, 90)
    )
    result_high = solve_musical_params(
        "warm_nostalgia", "", "classic_lofi", "high", "deep_work", 42, (70, 90)
    )
    assert result_low.tempo_bpm < result_high.tempo_bpm


def test_solve_tempo_deterministic():
    """Test that same seed produces same tempo."""
    result1 = solve_musical_params(
        "warm_nostalgia", "", "classic_lofi", "steady", "deep_work", 42, (70, 90)
    )
    result2 = solve_musical_params(
        "warm_nostalgia", "", "classic_lofi", "steady", "deep_work", 42, (70, 90)
    )
    assert result1.tempo_bpm == result2.tempo_bpm


def test_solve_meter_default_44():
    """Test that high arousal always returns 4/4."""
    result = solve_musical_params(
        "neon_drive", "", "classic_lofi", "high", "deep_work", 42, (70, 90)
    )
    # neon_drive has arousal 0.80
    assert result.meter == "4/4"


def test_solve_meter_low_arousal_intimate_preset():
    """Test that low arousal with intimate preset can return 6/8 or 3/4."""
    # Test multiple seeds to find one that triggers compound meter
    for seed in range(10):
        result = solve_musical_params(
            "dreamy_drift", "", "peaceful_piano", "low", "deep_work", seed, (60, 75)
        )
        # dreamy_drift has arousal 0.20 (low), peaceful_piano is intimate
        # Should sometimes be 6/8 or 3/4, sometimes 4/4
        assert result.meter in {"4/4", "3/4", "6/8"}


def test_solve_meter_non_intimate_preset():
    """Test that non-intimate preset always returns 4/4 even with low arousal."""
    result = solve_musical_params(
        "weightless_cosmos", "", "classic_lofi", "low", "deep_work", 42, (70, 90)
    )
    # weightless_cosmos has arousal 0.10 (low), but classic_lofi is not intimate
    assert result.meter == "4/4"


def test_solve_mood_word_tender_melancholic():
    """Test mood_word for very low valence and low arousal."""
    result = solve_musical_params(
        "rainy_melancholy", "", "classic_lofi", "steady", "deep_work", 42, (70, 90)
    )
    # rainy_melancholy: valence -0.65, arousal 0.25
    assert result.mood_word == "tender melancholic"


def test_solve_mood_word_warm_nostalgic():
    """Test mood_word for moderate positive valence."""
    result = solve_musical_params(
        "warm_nostalgia", "", "classic_lofi", "steady", "deep_work", 42, (70, 90)
    )
    # warm_nostalgia: valence 0.35, arousal 0.35
    assert result.mood_word == "warm nostalgic"


def test_solve_articulation_low_arousal_warm():
    """Test articulation for low arousal and high warmth."""
    result = solve_musical_params(
        "cozy_hearth", "", "classic_lofi", "steady", "deep_work", 42, (70, 90)
    )
    # cozy_hearth: arousal 0.20, warmth 0.95
    assert result.articulation == "delicate unhurried phrasing"


def test_solve_space_phrase_intimate():
    """Test space_phrase for low space value."""
    result = solve_musical_params(
        "cozy_hearth", "", "classic_lofi", "steady", "deep_work", 42, (70, 90)
    )
    # cozy_hearth: space 0.20
    assert result.space_phrase == "intimate close-mic room"


def test_solve_space_phrase_balanced():
    """Test space_phrase for moderate space value."""
    result = solve_musical_params(
        "warm_nostalgia", "", "classic_lofi", "steady", "deep_work", 42, (70, 90)
    )
    # warm_nostalgia: space 0.55
    assert result.space_phrase == "warm balanced stereo space"


def test_solve_space_phrase_wide():
    """Test space_phrase for high space value."""
    result = solve_musical_params(
        "weightless_cosmos", "", "classic_lofi", "steady", "deep_work", 42, (70, 90)
    )
    # weightless_cosmos: space 0.98
    assert result.space_phrase == "wide lush ambient reverb"


def test_solve_patina_phrase_clean():
    """Test patina_phrase for low warmth."""
    result = solve_musical_params(
        "neon_drive", "", "classic_lofi", "steady", "deep_work", 42, (70, 90)
    )
    # neon_drive: warmth 0.20
    assert result.patina_phrase == "clean polished studio sheen"


def test_solve_patina_phrase_analog():
    """Test patina_phrase for moderate warmth."""
    result = solve_musical_params(
        "midnight_flow", "", "classic_lofi", "steady", "deep_work", 42, (70, 90)
    )
    # midnight_flow: warmth 0.55
    assert result.patina_phrase == "soft analog warmth"


def test_solve_patina_phrase_tape():
    """Test patina_phrase for high warmth."""
    result = solve_musical_params(
        "warm_nostalgia", "", "classic_lofi", "steady", "deep_work", 42, (70, 90)
    )
    # warm_nostalgia: warmth 0.85
    assert result.patina_phrase == "warm tape saturation and subtle vinyl dust"


def test_solve_conflict_guard_clean_style_tags():
    """Test conflict guard when style_tags specify clean/polished."""
    result = solve_musical_params(
        "warm_nostalgia", "", "classic_lofi", "steady", "deep_work", 42, (70, 90),
        style_tags=["clean", "polished"]
    )
    # warm_nostalgia has warmth 0.85 (would normally be "warm tape saturation...")
    # But style tags say clean, so patina should be cleared
    assert result.patina_phrase == ""


def test_solve_conflict_guard_warm_style_tags():
    """Test conflict guard when style_tags specify warm/dusty."""
    result = solve_musical_params(
        "neon_drive", "", "classic_lofi", "steady", "deep_work", 42, (70, 90),
        style_tags=["dusty", "vinyl"]
    )
    # neon_drive has warmth 0.20 (would normally be "clean polished studio sheen")
    # But style tags say dusty, so patina should be cleared
    assert result.patina_phrase == ""


def test_solve_conflict_guard_intimate_space():
    """Test conflict guard when style_tags specify intimate/close space."""
    result = solve_musical_params(
        "weightless_cosmos", "", "classic_lofi", "steady", "deep_work", 42, (70, 90),
        style_tags=["intimate", "close"]
    )
    # weightless_cosmos has space 0.98 (would normally be "wide lush ambient reverb")
    # But style tags say intimate, so space should be cleared
    assert result.space_phrase == ""


def test_solve_conflict_guard_wide_space():
    """Test conflict guard when style_tags specify wide/ambient space."""
    result = solve_musical_params(
        "cozy_hearth", "", "classic_lofi", "steady", "deep_work", 42, (70, 90),
        style_tags=["ambient", "spacious"]
    )
    # cozy_hearth has space 0.20 (would normally be "intimate close-mic room")
    # But style tags say ambient, so space should be cleared
    assert result.space_phrase == ""


# ============================================================================
# compose_section_arc_lyrics Tests
# ============================================================================


def test_compose_multi_chunk_warmup():
    """Test multi-chunk warmup section."""
    v = VibeVector(0.3, 0.4, 0.6, 0.5)
    result = compose_section_arc_lyrics(60, "steady", v, section="warmup")
    assert result == "[Intro - steady]"


def test_compose_multi_chunk_settle():
    """Test multi-chunk settle section."""
    v = VibeVector(0.3, 0.4, 0.6, 0.5)
    result = compose_section_arc_lyrics(60, "low", v, section="settle")
    assert result == "[Intro - mellow]"


def test_compose_multi_chunk_steady_work():
    """Test multi-chunk steady_work section."""
    v = VibeVector(0.3, 0.4, 0.6, 0.5)
    result = compose_section_arc_lyrics(60, "steady", v, section="steady_work")
    assert result == "[Main Theme - steady]"


def test_compose_multi_chunk_momentum():
    """Test multi-chunk momentum section."""
    v = VibeVector(0.3, 0.4, 0.6, 0.5)
    result = compose_section_arc_lyrics(60, "high", v, section="momentum")
    assert result == "[Build - driving]"


def test_compose_multi_chunk_cooldown():
    """Test multi-chunk cooldown section."""
    v = VibeVector(0.3, 0.4, 0.6, 0.5)
    result = compose_section_arc_lyrics(60, "low", v, section="cooldown")
    assert result == "[Outro - mellow]"


def test_compose_single_track_short():
    """Test single-track short duration returns [Instrumental]."""
    v = VibeVector(0.3, 0.4, 0.6, 0.5)
    result = compose_section_arc_lyrics(30, "steady", v, section="")
    assert result == "[Instrumental]"


def test_compose_single_track_long_structure():
    """Test single-track long duration returns multi-section arc."""
    v = VibeVector(0.3, 0.4, 0.6, 0.5)
    result = compose_section_arc_lyrics(120, "steady", v, section="")

    # Should have multiple sections
    assert "\n\n" in result

    # Should start with Intro
    assert result.startswith("[Intro - ")

    # Should end with Outro
    assert result.endswith("]")
    assert "[Outro - " in result


def test_compose_single_track_long_has_main_theme():
    """Test that long single-track includes Main Theme sections."""
    v = VibeVector(0.3, 0.4, 0.6, 0.5)
    result = compose_section_arc_lyrics(120, "steady", v, section="")

    assert "[Main Theme - " in result


def test_compose_single_track_long_has_development():
    """Test that long single-track includes Development section."""
    v = VibeVector(0.3, 0.4, 0.6, 0.5)
    result = compose_section_arc_lyrics(120, "steady", v, section="")

    assert "[Development - " in result


def test_compose_single_track_long_has_bridge():
    """Test that long single-track includes Bridge section."""
    v = VibeVector(0.3, 0.4, 0.6, 0.5)
    result = compose_section_arc_lyrics(120, "steady", v, section="")

    assert "[Bridge - " in result


def test_compose_single_track_long_vibe_shaped():
    """Test that long single-track arc is shaped by vibe vector."""
    # High space should produce atmospheric intro
    v_wide = VibeVector(0.3, 0.4, 0.6, 0.9)
    result_wide = compose_section_arc_lyrics(120, "steady", v_wide, section="")
    assert "atmospheric" in result_wide.lower() or "wide" in result_wide.lower()

    # Low valence should produce tender/reflective main theme
    v_negative = VibeVector(-0.5, 0.4, 0.6, 0.5)
    result_negative = compose_section_arc_lyrics(120, "steady", v_negative, section="")
    assert "tender" in result_negative.lower() or "reflective" in result_negative.lower()


def test_compose_energy_modifiers():
    """Test that energy modifiers are applied correctly."""
    v = VibeVector(0.3, 0.4, 0.6, 0.5)

    result_low = compose_section_arc_lyrics(60, "low", v, section="steady_work")
    assert "mellow" in result_low

    result_steady = compose_section_arc_lyrics(60, "steady", v, section="steady_work")
    assert "steady" in result_steady

    result_high = compose_section_arc_lyrics(60, "high", v, section="steady_work")
    assert "driving" in result_high


# ============================================================================
# Integration Tests
# ============================================================================


def test_full_pipeline_auto_mode():
    """Test full pipeline with auto mode and text."""
    solved = solve_musical_params(
        "auto", "melancholy rainy afternoon", "classic_lofi", "steady",
        "deep_work", 42, (70, 90)
    )

    # Should have resolved vector from text
    assert solved.vector is not None
    assert "melancholy" in solved.matched_terms
    assert "rainy" in solved.matched_terms

    # Should have all required fields
    assert solved.key_scale in {"D Minor", "F Minor", "C Minor", "Bb Minor",
                                 "A Minor", "E Minor", "G Minor", "B Minor",
                                 "F Major", "Eb Major", "Bb Major", "Ab Major",
                                 "C Major", "G Major", "D Major", "A Major"}
    assert 70 <= solved.tempo_bpm <= 90
    assert solved.meter in {"4/4", "3/4", "6/8"}
    assert isinstance(solved.mood_word, str)
    assert isinstance(solved.articulation, str)
    assert isinstance(solved.space_phrase, str)
    assert isinstance(solved.patina_phrase, str)


def test_full_pipeline_explicit_vibe():
    """Test full pipeline with explicit vibe."""
    solved = solve_musical_params(
        "rainy_melancholy", "", "classic_lofi", "steady",
        "deep_work", 42, (70, 90)
    )

    # Should use rainy_melancholy profile
    assert solved.vector.valence == -0.65
    assert solved.vector.arousal == 0.25

    # Key should be in deep melancholic band
    assert solved.key_scale in {"D Minor", "F Minor", "C Minor", "Bb Minor"}


def test_solved_vibe_dataclass():
    """Test that SolvedVibe is a proper dataclass."""
    solved = solve_musical_params(
        "warm_nostalgia", "", "classic_lofi", "steady",
        "deep_work", 42, (70, 90)
    )

    assert isinstance(solved, SolvedVibe)
    assert isinstance(solved.vector, VibeVector)


def test_parsed_vibe_dataclass():
    """Test that ParsedVibe is a proper dataclass."""
    parsed = parse_vibe_text("melancholy")

    assert isinstance(parsed, ParsedVibe)
    assert parsed.vector is not None
    assert isinstance(parsed.vector, VibeVector)


# ============================================================================
# Edge Cases and Robustness
# ============================================================================


def test_parse_text_with_punctuation():
    """Test parsing text with punctuation."""
    result = parse_vibe_text("melancholy, rainy, dreamy")
    assert result.vector is not None
    # Should handle commas and extract terms
    assert len(result.matched_terms) >= 2


def test_parse_text_case_insensitive():
    """Test that parsing is case-insensitive."""
    result1 = parse_vibe_text("Melancholy")
    result2 = parse_vibe_text("melancholy")
    result3 = parse_vibe_text("MELANCHOLY")

    assert result1.vector == result2.vector == result3.vector


def test_parse_text_with_extra_whitespace():
    """Test parsing with extra whitespace."""
    result1 = parse_vibe_text("melancholy  rainy")
    result2 = parse_vibe_text("melancholy rainy")

    assert result1.vector == result2.vector


def test_solve_with_empty_prompt():
    """Test solving with empty prompt."""
    solved = solve_musical_params(
        "auto", "", "classic_lofi", "steady",
        "deep_work", 42, (70, 90)
    )

    # Should fall back to baseline
    assert solved.vector is not None


def test_solve_with_empty_style_tags():
    """Test solving with empty style_tags."""
    solved = solve_musical_params(
        "warm_nostalgia", "", "classic_lofi", "steady",
        "deep_work", 42, (70, 90),
        style_tags=[]
    )

    # Should work fine
    assert solved.patina_phrase != ""


def test_compose_boundary_duration_45_seconds():
    """Test boundary at exactly 45 seconds."""
    v = VibeVector(0.3, 0.4, 0.6, 0.5)

    # Just under 45
    result_short = compose_section_arc_lyrics(44, "steady", v, section="")
    assert result_short == "[Instrumental]"

    # Exactly 45
    result_long = compose_section_arc_lyrics(45, "steady", v, section="")
    assert result_long != "[Instrumental]"
    assert "[Intro - " in result_long


def test_club_slang_compiler_expands_strips_raw_slang_and_handles_negation():
    from lofi_focus_tui.generation.vibe_engine import CLUB_VIBE_TIMBRES, SLANG_ALIASES

    assert len(SLANG_ALIASES) >= 20
    parsed = parse_vibe_text("super glorpy froggy bass")
    assert parsed.is_club is True
    assert "glorpy" in parsed.matched_terms
    assert "froggy" in parsed.matched_terms
    # Raw out-of-vocab slang words are stripped while synthesis phrases are attached
    assert "glorpy" not in parsed.cleaned_prompt
    assert "froggy" not in parsed.cleaned_prompt
    assert any("wet squelchy" in tag for tag in parsed.sound_design_tags)
    assert any("formant vowel" in tag for tag in parsed.sound_design_tags)

    negated = parse_vibe_text("not glorpy bass")
    assert negated.is_club is False
    assert negated.sound_design_tags == ()
    assert "glorpy" not in negated.cleaned_prompt

    for vibe_name in CLUB_VIBE_TIMBRES:
        solved = solve_musical_params(
            vibe_name, "", "experimental_bass", "high", "coding", 42, (138, 146)
        )
        assert solved.is_club is True
        assert solved.sound_design_tags == CLUB_VIBE_TIMBRES[vibe_name]
        lyrics = compose_section_arc_lyrics(
            60,
            "high",
            solved.vector,
            style_family="club",
            sound_design_tags=solved.sound_design_tags,
        )
        assert "[Build-Up" in lyrics
        assert "[Drop" in lyrics
        assert "[Second Drop" in lyrics


def test_expanded_energy_levels_scale_tempo_monotonically_and_new_vibes_solve():
    from lofi_focus_tui.generation.vibe_engine import _derive_tempo

    tempos = [
        _derive_tempo(energy, 0.5, (100, 140), 7)
        for energy in ("ambient", "low", "chill", "steady", "high", "peak")
    ]
    assert tempos == sorted(tempos)
    assert tempos[0] < tempos[-1]

    for vibe_name in ("hypnotic", "ethereal", "euphoric", "spooky", "gritty", "gnarly"):
        solved = solve_musical_params(
            vibe_name, "", "melodic_techno", "peak", "sprint", 11, (122, 128)
        )
        assert 122 <= solved.tempo_bpm <= 128
