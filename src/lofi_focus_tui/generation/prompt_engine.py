import re

from lofi_focus_tui.domain import CompositionBlueprint, EnergyLevel
from lofi_focus_tui.generation.vibe_engine import (
    SLANG_ALIASES,
    VIBE_PROFILES,
    compose_section_arc_lyrics,
    parse_vibe_text,
    resolve_vibe_vector,
)
from lofi_focus_tui.options import TEXTURE_OPTIONS

MAX_PROMPT_LENGTH = 1024
MAX_CORE_TAGS = 12
MAX_CLUB_CORE_TAGS = 14
_CLUB_MIX_PHRASE = "punchy club mix, clean sub-bass headroom, tight rhythmic pocket"
SEPARATOR = ". "
_PAD_BED_MARKER = "sustained warm pad bed"

_NEGATION_WORD_RE = re.compile(r"\b(?:not|no|never|without|less)\b", re.IGNORECASE)
_CLEAN_PATINA_RE = re.compile(
    r"\b(?:polished|studio|digital|crystalline|hi-fi|hifi|clean(?!(?:-guitar|\s+guitar)))\b",
    re.IGNORECASE,
)
_DUSTY_PATINA_RE = re.compile(
    r"\b(?:dusty|vinyl|tape|crackle|analog|saturation|wobble)\b",
    re.IGNORECASE,
)
_DRY_SPACE_RE = re.compile(
    r"\b(?:intimate|close-mic|close\s+mic|dry|tight\s+room)\b",
    re.IGNORECASE,
)
_WIDE_SPACE_RE = re.compile(
    r"\b(?:reverb|cavernous|ambient|spacious|cosmic|vast|wide|hall)\b",
    re.IGNORECASE,
)
_PATINA_OVERLAP_TERMS = ("vinyl", "tape", "dusty", "crackle")
_SPACE_OVERLAP_TERMS = ("reverb", "close-mic", "close mic", "intimate")

_ENERGY_CAPTION_WORDS = {
    EnergyLevel.AMBIENT: "ambient",
    EnergyLevel.LOW: "mellow",
    EnergyLevel.CHILL: "gentle",
    EnergyLevel.STEADY: "relaxed",
    EnergyLevel.HIGH: "lively",
    EnergyLevel.PEAK: "energetic",
}

_ENERGY_LYRICS_MODIFIERS = {
    EnergyLevel.AMBIENT: "still",
    EnergyLevel.LOW: "mellow",
    EnergyLevel.CHILL: "gentle",
    EnergyLevel.STEADY: "steady",
    EnergyLevel.HIGH: "driving",
    EnergyLevel.PEAK: "soaring",
}

_FOCUS_CAPTION_PHRASES = {
    "deep_work": "unobtrusive and hypnotic for deep focus",
    "reading": "spacious and calm with a gentle pulse",
    "coding": "steady forward momentum with a consistent groove",
    "wind_down": "soft and soothing for winding down",
    "creative_flow": "expansive and evocative for creative exploration",
    "study": "clear and structured with steady melodic flow",
    "sprint": "brisk and locked-in for focused momentum",
    "late_night": "nocturnal and velvety with muted upper frequencies",
    "meditation": "still, breath-paced, and near-beatless for quiet presence",
    "workout": "punchy, driving groove with sustained physical energy",
}

_SECTION_CAPTION_PHRASES = {
    "warmup": "opening section that eases in gently",
    "settle": "soft opening section",
    "steady_work": "steady main section",
    "reading": "calm main section",
    "creative": "evolving expressive main section",
    "nocturnal": "warm late-night main section",
    "stillness": "spacious breathing main section",
    "drive": "propulsive driving section",
    "peak": "high-energy peak climax section",
    "unwind": "gently unwinding main section",
    "momentum": "forward-driving section",
    "cooldown": "closing section that settles down",
}

_SECTION_LYRICS_TAGS = {
    "warmup": "Intro",
    "settle": "Intro",
    "steady_work": "Main Theme",
    "reading": "Main Theme",
    "creative": "Main Theme",
    "nocturnal": "Main Theme",
    "stillness": "Ambient Drift",
    "drive": "Drop",
    "peak": "Peak",
    "unwind": "Main Theme",
    "momentum": "Build",
    "cooldown": "Outro",
}

# ACE-Step captions describe the music positively; negations ("no abrupt
# changes") and mixing instructions ("match the previous chunk's loudness")
# do not translate to the DiT. Rewrite known constraints and drop the rest.
_CONSTRAINT_REWRITES = {
    "no abrupt changes": "smooth transitions",
    "no abrupt section jumps": "smooth section transitions",
    "avoid abrupt section jumps": "smooth section transitions",
    "avoid a sharp transient at the transition": (
        "a smooth transition from the previous section"
    ),
    "avoid sharp transients": "smooth transients",
    "preserve stable tempo": "steady consistent tempo",
    "preserve key center": "consistent key center",
    "preserve shared motif": "recurring signature motif",
    "carry motif": "recurring motif",
    "match the previous chunk's loudness at the transition": "",
    "maintain continuous low-level texture through the transition": (
        "continuous low-level texture carried across the section change"
    ),
    "reduce peak density and avoid aggressive transients": "gentle transients",
    "continue the established timbral balance into the next section": (
        "timbre carried consistently from the previous section"
    ),
}

_NEGATIVE_PREFIXES = ("no ", "not ", "never ", "avoid ", "without ", "don't ")

# ACE-Step metadata expects a full key name like "A Minor"; "minor pentatonic"
# is the app's tonal flavor, not a key name the model anchors on.
_KEY_SCALE_ALIASES = {
    "minor pentatonic": "A Minor",
}

# Community guidance for ACE-Step 1.5 captions keeps tempo qualitative in the
# caption (the numeric bpm rides in metadata): short phrases beat prose, and
# the tempo slot sits between the instrument list and the vibe description.
_TEMPO_PHRASES = (
    (80, "slow, unhurried tempo"),
    (100, "easy mid-tempo pulse"),
    (120, "steady up-tempo pulse"),
)
_TEMPO_PHRASE_MAX = "driving up-tempo momentum"

# Smoothness asks, scaled by energy: without an explicit bed the model ships
# a sparse drum-forward mix with ~30 dB dips between beat events that read as
# hiccups (measured 2026-10-15, scripts/listen.py). Worded positively —
# ACE-Step captions describe what the music does, never what it avoids.
_SMOOTHNESS_PHRASES = {
    EnergyLevel.AMBIENT: (
        "weightless suspended flow, long held ambient harmonic swells"
    ),
    EnergyLevel.LOW: (
        "unbroken low-level flow, smoothly connected phrases over a held pad bed"
    ),
    EnergyLevel.CHILL: (
        "soft cushioned groove, smoothly connected phrases over warm pads"
    ),
    EnergyLevel.STEADY: (
        "continuous pad bed under the beat, smoothly connected phrases, steady relaxed pulse"
    ),
    EnergyLevel.HIGH: "continuous pad bed under the beat with connected phrases",
    EnergyLevel.PEAK: (
        "full dense harmonic layer driving forward with continuous rhythmic energy"
    ),
}


def _qualitative_tempo(bpm: int) -> str:
    for threshold, phrase in _TEMPO_PHRASES:
        if bpm < threshold:
            return phrase
    return _TEMPO_PHRASE_MAX


def _clean_items(items):
    return [item.strip() for item in items if item.strip()]


def append_prompt_parts(parts) -> str:
    result = ""
    for raw_part in parts:
        part = raw_part.strip()
        if not part:
            continue
        separator = SEPARATOR if result else ""
        remaining = MAX_PROMPT_LENGTH - len(result)
        if remaining < len(separator) + 1:
            break
        prefix = part[: remaining - len(separator)].rstrip()
        if not prefix:
            break
        result += separator + prefix
        if len(prefix) < len(part):
            break
    return result


def _has_patina_conflict(existing_text: str, candidate: str) -> bool:
    if not candidate:
        return True
    existing_clean = bool(_CLEAN_PATINA_RE.search(existing_text))
    existing_dusty = bool(_DUSTY_PATINA_RE.search(existing_text))
    candidate_clean = bool(_CLEAN_PATINA_RE.search(candidate))
    candidate_dusty = bool(_DUSTY_PATINA_RE.search(candidate))
    if (existing_clean and candidate_dusty) or (existing_dusty and candidate_clean):
        return True
    lowered_candidate = candidate.lower()
    return any(
        term in existing_text and term in lowered_candidate for term in _PATINA_OVERLAP_TERMS
    )


def _has_space_conflict(existing_text: str, candidate: str) -> bool:
    if not candidate:
        return True
    existing_dry = bool(_DRY_SPACE_RE.search(existing_text))
    existing_wide = bool(_WIDE_SPACE_RE.search(existing_text))
    candidate_dry = bool(_DRY_SPACE_RE.search(candidate))
    candidate_wide = bool(_WIDE_SPACE_RE.search(candidate))
    if (existing_dry and candidate_wide) or (existing_wide and candidate_dry):
        return True
    lowered_candidate = candidate.lower()
    return any(
        term in existing_text and term in lowered_candidate for term in _SPACE_OVERLAP_TERMS
    )


def _clean_user_atmosphere(raw_prompt: str) -> str:
    text = raw_prompt.strip()
    if not text:
        return ""
    tokens = re.findall(r"\b\w+\b", text.lower())
    if _NEGATION_WORD_RE.search(text) or any(tok in SLANG_ALIASES for tok in tokens):
        return parse_vibe_text(text).cleaned_prompt
    return text


def _budget_core_tags(
    blueprint: CompositionBlueprint,
    tempo_phrase: str,
) -> tuple[list[str], list[str]]:
    is_club = blueprint.style_family == "club"
    if is_club:
        genre = (
            "instrumental electronic"
            if blueprint.vocal_mode == "instrumental"
            else "electronic with vocals"
        )
        anchor = genre
    else:
        genre = (
            "instrumental lo-fi"
            if blueprint.vocal_mode == "instrumental"
            else "lo-fi with vocals"
        )
        mood = _ENERGY_CAPTION_WORDS[blueprint.energy]
        anchor = f"{mood} {genre}"

    seen: set[str] = set()
    pre_colon: list[str] = []
    for tag in _clean_items(blueprint.genre_tags.split(",")):
        key = tag.lower()
        if key not in seen and key != anchor.lower():
            seen.add(key)
            pre_colon.append(tag)

    vibe_mood = blueprint.vibe_mood.strip()
    if vibe_mood and not is_club:
        mood_key = vibe_mood.lower()
        if mood_key not in seen and mood_key != anchor.lower():
            seen.add(mood_key)
            pre_colon.append(vibe_mood)

    seen.add(anchor.lower())
    pre_colon.append(anchor)

    core_instruments: list[str] = []
    for tag in _clean_items(
        [
            blueprint.motif,
            blueprint.drum_feel,
            blueprint.bass_behavior,
            *blueprint.sound_design_tags,
        ]
    ):
        key = tag.lower()
        if key not in seen:
            seen.add(key)
            core_instruments.append(tag)

    droppables: list[tuple[str, str]] = []
    kept_textures: list[str] = []
    for tag in _clean_items(blueprint.texture_layers):
        key = tag.lower()
        if key not in seen:
            seen.add(key)
            kept_textures.append(tag)
            kind = "pad_bed" if key == _PAD_BED_MARKER else "aux"
            droppables.append((tag, kind))

    existing_text = " ".join([*pre_colon, *core_instruments, *kept_textures]).lower()

    # Resolve effective texture phrase from TEXTURE_OPTIONS and add to budget
    # before vibe_patina (conflict-guarded so patina does not duplicate texture cues).
    texture_phrase = ""
    if blueprint.texture and blueprint.texture in TEXTURE_OPTIONS:
        texture_phrase = TEXTURE_OPTIONS[blueprint.texture].caption_phrase.strip()
    if texture_phrase and texture_phrase.lower() not in seen:
        seen.add(texture_phrase.lower())
        droppables.append((texture_phrase, "texture"))

    articulation = blueprint.vibe_articulation.strip()
    if articulation and not is_club and articulation.lower() not in seen:
        seen.add(articulation.lower())
        droppables.append((articulation, "articulation"))

    space = blueprint.vibe_space.strip()
    if space and space.lower() not in seen and not _has_space_conflict(existing_text, space):
        seen.add(space.lower())
        droppables.append((space, "space"))

    # Patina is suppressed when texture already covers similar cues (conflict guard).
    patina = blueprint.vibe_patina.strip()
    if (
        patina
        and not is_club
        and patina.lower() not in seen
        and not _has_patina_conflict(existing_text, patina)
        and not (texture_phrase and _has_patina_conflict(texture_phrase, patina))
    ):
        seen.add(patina.lower())
        droppables.append((patina, "patina"))

    reserved_tempo = 1 if tempo_phrase else 0
    max_tags = MAX_CLUB_CORE_TAGS if is_club else MAX_CORE_TAGS
    drop_order = ("patina", "space", "texture", "aux", "articulation", "pad_bed")
    while len(pre_colon) + len(core_instruments) + len(droppables) + reserved_tempo > max_tags:
        dropped = False
        for kind in drop_order:
            for index in range(len(droppables) - 1, -1, -1):
                if droppables[index][1] == kind:
                    droppables.pop(index)
                    dropped = True
                    break
            if dropped:
                break
        if not dropped:
            break

    post_colon = [*core_instruments, *(tag for tag, _ in droppables)]
    return pre_colon, post_colon


def compose_local_prompt(blueprint: CompositionBlueprint) -> str:
    tempo_phrase = _qualitative_tempo(blueprint.tempo_bpm)
    is_club = blueprint.style_family == "club"
    # Caption slots follow the community-validated order for ACE-Step:
    # genre/style tags, mood/instrumental anchor, lead instruments and vibe
    # descriptors (capped at MAX_CORE_TAGS / MAX_CLUB_CORE_TAGS), qualitative tempo,
    # smoothness or club-mix feel, cleaned user atmosphere, focus, section, continuity.
    pre_colon, post_colon = _budget_core_tags(blueprint, tempo_phrase)
    style = ", ".join(pre_colon)
    parts = [f"{style}: {', '.join(post_colon)}" if post_colon else style]
    parts.append(tempo_phrase)
    parts.append(
        _CLUB_MIX_PHRASE if is_club else _SMOOTHNESS_PHRASES.get(blueprint.energy, "")
    )
    if blueprint.quality_adjustments:
        parts.append(", ".join(blueprint.quality_adjustments))
    parts.append(_clean_user_atmosphere(blueprint.prompt))
    if not is_club:
        parts.append(_FOCUS_CAPTION_PHRASES.get(blueprint.focus, ""))
    parts.append(_SECTION_CAPTION_PHRASES.get(blueprint.section.strip(), ""))
    if not is_club:
        parts.append(_continuity_phrase(blueprint))
    return append_prompt_parts(parts)


def compose_instrumental_lyrics(
    blueprint: CompositionBlueprint,
    duration_seconds: int | None = None,
) -> str:
    if blueprint.vocal_mode != "instrumental":
        return ""
    section = blueprint.section.strip()
    vibe_name = (
        blueprint.vibe
        if blueprint.vibe == "auto" or blueprint.vibe in VIBE_PROFILES
        else "auto"
    )
    vector, _ = resolve_vibe_vector(
        vibe=vibe_name,
        prompt=blueprint.prompt,
        preset="",
        energy=blueprint.energy.value,
    )
    if section:
        if section not in _SECTION_LYRICS_TAGS:
            return "[Instrumental]"
        return compose_section_arc_lyrics(
            duration_seconds=int(duration_seconds or 0),
            energy=blueprint.energy.value,
            vector=vector,
            section=section,
            style_family=blueprint.style_family,
            sound_design_tags=tuple(blueprint.sound_design_tags),
        )
    if duration_seconds is None and blueprint.style_family != "club":
        return "[Instrumental]"
    return compose_section_arc_lyrics(
        duration_seconds=int(duration_seconds or 30),
        energy=blueprint.energy.value,
        vector=vector,
        section="",
        style_family=blueprint.style_family,
        sound_design_tags=tuple(blueprint.sound_design_tags),
    )


def key_scale_for_metadata(key_center: str) -> str:
    key = key_center.strip()
    return _KEY_SCALE_ALIASES.get(key.lower(), key)


def compose_enriched_prompt(blueprint: CompositionBlueprint, caption: str) -> str:
    caption = caption.strip()
    prompt = blueprint.prompt.strip()
    return append_prompt_parts([prompt, caption]) if prompt else append_prompt_parts([caption])


def _continuity_phrase(blueprint: CompositionBlueprint) -> str:
    rewritten = []
    for constraint in (
        *blueprint.focus_constraints,
        *blueprint.boundary_constraints,
        *blueprint.continuation_constraints,
    ):
        phrase = _rewrite_constraint(constraint)
        if phrase and phrase not in rewritten:
            rewritten.append(phrase)
    return ", ".join(rewritten)


def _rewrite_constraint(constraint: str) -> str:
    text = constraint.strip().lower()
    if not text:
        return ""
    if text in _CONSTRAINT_REWRITES:
        return _CONSTRAINT_REWRITES[text]
    if text.startswith(_NEGATIVE_PREFIXES):
        return ""
    return constraint.strip()
