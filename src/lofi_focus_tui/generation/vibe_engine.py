"""Deterministic feeling & vibe prompt engine for ACE-Step 1.5.

Generates high-quality, emotionally distinct, musically cohesive instrumental
prompts from feelings and vibes using a pure deterministic algorithm.

Zero LLM latency/dependencies, seed-reproducible, offline-safe, fully unit-tested.

4-Axis Affective Vector Space:
- valence: melancholic/dark/introspective (-1.0) ↔ bright/warm-hearted/uplifting (+1.0)
- arousal: still/meditative (0.0) ↔ lively/driving (1.0)
- warmth: crisp/crystalline/modern (0.0) ↔ dusty/analog/cozy (1.0)
- space: intimate/dry/close-mic (0.0) ↔ wide/reverb-washed/cosmic (1.0)
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Literal

# ============================================================================
# Data Models
# ============================================================================


@dataclass(frozen=True, slots=True)
class VibeVector:
    """4-axis affective vector in continuous space."""

    valence: float
    arousal: float
    warmth: float
    space: float

    def clamp(self) -> VibeVector:
        """Return a new vector with all components clamped to valid ranges."""
        return VibeVector(
            valence=max(-1.0, min(1.0, self.valence)),
            arousal=max(0.0, min(1.0, self.arousal)),
            warmth=max(0.0, min(1.0, self.warmth)),
            space=max(0.0, min(1.0, self.space)),
        )


@dataclass(frozen=True, slots=True)
class ParsedVibe:
    """Result of parsing free-form vibe text."""

    vector: VibeVector | None
    matched_terms: tuple[str, ...]
    cleaned_prompt: str
    sound_design_tags: tuple[str, ...] = ()
    is_club: bool = False


@dataclass(frozen=True, slots=True)
class SolvedVibe:
    """Complete musical parameter solution from vibe engine."""

    vector: VibeVector
    key_scale: str
    tempo_bpm: int
    meter: Literal["4/4", "3/4", "6/8"]
    mood_word: str
    articulation: str
    space_phrase: str
    patina_phrase: str
    matched_terms: tuple[str, ...]
    cleaned_prompt: str
    sound_design_tags: tuple[str, ...] = ()
    is_club: bool = False


# ============================================================================
# Named Vibes (9 focus presets + 12 club sound-design presets + auto)
# ============================================================================

VIBE_PROFILES: dict[str, VibeVector] = {
    "warm_nostalgia": VibeVector(0.35, 0.35, 0.85, 0.55),
    "rainy_melancholy": VibeVector(-0.65, 0.25, 0.70, 0.65),
    "midnight_flow": VibeVector(-0.15, 0.55, 0.55, 0.45),
    "sunlit_calm": VibeVector(0.75, 0.35, 0.55, 0.50),
    "dreamy_drift": VibeVector(0.15, 0.20, 0.65, 0.90),
    "cozy_hearth": VibeVector(0.45, 0.20, 0.95, 0.20),
    "neon_drive": VibeVector(0.10, 0.80, 0.20, 0.55),
    "bittersweet_dusk": VibeVector(-0.35, 0.35, 0.75, 0.60),
    "weightless_cosmos": VibeVector(0.05, 0.10, 0.30, 0.98),
    # Dubstep / experimental bass / house / UKG sound-design vibes
    "glorpy": VibeVector(-0.10, 0.78, 0.25, 0.50),
    "wonky": VibeVector(0.05, 0.72, 0.35, 0.45),
    "wobbly": VibeVector(-0.35, 0.80, 0.25, 0.40),
    "froggy": VibeVector(-0.20, 0.82, 0.20, 0.35),
    "stanky": VibeVector(-0.45, 0.85, 0.30, 0.35),
    "scrunchy": VibeVector(-0.30, 0.90, 0.15, 0.35),
    "sludge": VibeVector(-0.55, 0.62, 0.45, 0.55),
    "bouncy": VibeVector(0.20, 0.82, 0.25, 0.35),
    "bubbly": VibeVector(0.35, 0.75, 0.30, 0.45),
    "donky": VibeVector(0.15, 0.80, 0.22, 0.32),
    "rolling": VibeVector(-0.10, 0.85, 0.20, 0.38),
    "acidic": VibeVector(-0.15, 0.82, 0.22, 0.42),
    # Additional atmospheric / focus vibes
    "hypnotic": VibeVector(-0.05, 0.55, 0.45, 0.72),
    "ethereal": VibeVector(0.25, 0.18, 0.40, 0.94),
    "euphoric": VibeVector(0.85, 0.88, 0.30, 0.65),
    "lush": VibeVector(0.45, 0.32, 0.82, 0.75),
    "spooky": VibeVector(-0.72, 0.42, 0.45, 0.80),
    "dusty": VibeVector(0.20, 0.30, 0.96, 0.35),
    "hazy": VibeVector(0.05, 0.22, 0.75, 0.85),
    "misty": VibeVector(-0.15, 0.18, 0.55, 0.88),
    "tranquil": VibeVector(0.50, 0.12, 0.60, 0.65),
    # Additional club / bass / rave vibes
    "gritty": VibeVector(-0.40, 0.78, 0.45, 0.32),
    "crunchy": VibeVector(-0.25, 0.86, 0.25, 0.34),
    "crispy": VibeVector(0.15, 0.80, 0.15, 0.40),
    "tribal": VibeVector(0.05, 0.78, 0.60, 0.48),
    "gnarly": VibeVector(-0.50, 0.92, 0.18, 0.35),
    "filthy": VibeVector(-0.55, 0.90, 0.22, 0.34),
    "chunky": VibeVector(0.10, 0.84, 0.32, 0.32),
    "murky": VibeVector(-0.65, 0.52, 0.55, 0.68),
}

# Verified acoustic/synthesis descriptor expansions for colloquial club/bass terms.
# ACE-Step's DiT responds strongly to concrete synthesis & groove phrasing rather than raw slang.
CLUB_VIBE_TIMBRES: dict[str, tuple[str, ...]] = {
    "glorpy": (
        "wet squelchy resonant low-pass filter bass",
        "rubbery pitch-bent FM synth",
        "liquid formant sweeps",
        "bouncy syncopated sub bass",
    ),
    "wonky": (
        "swung off-kilter groove",
        "pitch-bending rubbery synth bass",
        "lopsided syncopated halftime drums",
        "eccentric choppy synth stabs",
    ),
    "wobbly": (
        "heavy LFO wobble bass",
        "sweeping resonant low-pass filter",
        "deep sub-bass weight",
    ),
    "froggy": (
        "talking formant vowel bass",
        "croaking comb-filtered mid-bass",
        "elastic upward pitch-bent synths",
        "metallic snare clank",
    ),
    "stanky": (
        "gritty saturated dirty bass growls",
        "nasty distorted mid-bass",
        "swaggering heavy pocket",
        "raw sub-bass pressure",
    ),
    "scrunchy": (
        "heavily distorted crunchy wavetable bass",
        "abrasive metallic mid-bass growls",
        "bitcrushed upper harmonics",
        "aggressive compressed punchy drums",
    ),
    "sludge": (
        "thick heavy swampy reese bass",
        "slow syrupy detuned sub-bass swells",
        "dark dense low-mid weight",
    ),
    "bouncy": (
        "bouncy elastic syncopated bassline",
        "pumping sidechain groove",
        "tight punchy club kick",
    ),
    "bubbly": (
        "bubbly liquid filter-pluck synths",
        "playful effervescent bouncing bassline",
        "shuffled crisp percussion",
    ),
    "donky": (
        "rubbery hollow FM donk bass",
        "punchy short pitch-envelope synth plucks",
        "shuffled off-beat hi-hats",
    ),
    "rolling": (
        "relentless rolling 16th-note bassline",
        "hypnotic driving club groove",
        "shuffling crisp shakers",
    ),
    "acidic": (
        "hypnotic squelchy 303 acid bassline",
        "twisting high-resonance filter sweeps",
        "driving analog drum machine",
    ),
    "gritty": (
        "analog tape-driven overdrive bass",
        "gritty saturated snare crunch",
        "raw textured low-mid weight",
    ),
    "crunchy": (
        "bitcrushed crispy harmonic synth bass",
        "snappy distorted drum transients",
        "punchy overdriven groove",
    ),
    "crispy": (
        "razor-sharp crisp hi-hats and tops",
        "tight clinical sub bassline",
        "clean punchy transient snap",
    ),
    "tribal": (
        "polyrhythmic bongos and wooden percussion",
        "deep rolling sub groove",
        "organic hand-drum call and response",
    ),
    "gnarly": (
        "snarling metallic neuro bassline",
        "aggressive modulating wavetable growls",
        "heavy tearing sub-bass drops",
    ),
    "filthy": (
        "nasty distorted heavy dubstep bass",
        "menacing sub-octave growl swells",
        "slamming half-time neck-snap drums",
    ),
    "chunky": (
        "thick chunky sidechained house bass",
        "weighty muted synth chord stabs",
        "driving four-on-the-floor kick",
    ),
    "murky": (
        "submerged underwater dub bass swells",
        "foggy cavernous spring-reverb hits",
        "moody dark halftime weight",
    ),
}

SLANG_ALIASES: dict[str, str] = {
    "glorp": "glorpy",
    "glorpy": "glorpy",
    "slimey": "glorpy",
    "slimy": "glorpy",
    "zappy": "glorpy",
    "lasery": "glorpy",
    "wonky": "wonky",
    "wobbly": "wobbly",
    "wubby": "wobbly",
    "wub": "wobbly",
    "wubs": "wobbly",
    "froggy": "froggy",
    "yoink": "froggy",
    "yoi": "froggy",
    "stanky": "stanky",
    "stankface": "stanky",
    "grimey": "stanky",
    "grimy": "stanky",
    "scrunchy": "scrunchy",
    "neuro": "scrunchy",
    "sludge": "sludge",
    "swampy": "sludge",
    "bouncy": "bouncy",
    "bubbly": "bubbly",
    "donk": "donky",
    "donky": "donky",
    "rolling": "rolling",
    "acidic": "acidic",
    "acid": "acidic",
    "squelchy": "acidic",
    "gritty": "gritty",
    "crunchy": "crunchy",
    "crispy": "crispy",
    "tribal": "tribal",
    "gnarly": "gnarly",
    "filthy": "filthy",
    "chunky": "chunky",
    "murky": "murky",
}


# ============================================================================
# Lexicon for Free-Text Parsing
# ============================================================================

# Bigram patterns (phrase → delta vector: valence, arousal, warmth, space)
_BIGRAM_LEXICON: dict[str, tuple[float, float, float, float]] = {
    "late night": (-0.25, 0.35, 0.45, 0.55),
    "golden hour": (0.30, 0.25, 0.70, 0.50),
    "rainy window": (-0.30, 0.15, 0.65, 0.60),
    "deep space": (0.05, 0.08, 0.25, 0.95),
    "coffee shop": (0.20, 0.30, 0.75, 0.35),
    "morning sun": (0.60, 0.40, 0.55, 0.45),
    "neon rain": (0.10, 0.65, 0.30, 0.60),
    "autumn dusk": (-0.20, 0.20, 0.70, 0.55),
    "quiet library": (0.00, 0.15, 0.55, 0.30),
    "ocean mist": (0.10, 0.12, 0.50, 0.85),
    "warm fire": (0.50, 0.25, 0.90, 0.25),
    "cold star": (-0.10, 0.15, 0.20, 0.90),
    "dark alley": (-0.35, 0.40, 0.35, 0.50),
    "bright light": (0.70, 0.45, 0.45, 0.40),
    "soft shadow": (0.20, 0.18, 0.65, 0.55),
    "gentle rain": (0.15, 0.15, 0.60, 0.65),
    "heavy bass": (0.05, 0.70, 0.40, 0.30),
    "airy pads": (0.25, 0.20, 0.35, 0.90),
    "smooth jazz": (0.35, 0.35, 0.65, 0.45),
    "lofi beats": (0.15, 0.40, 0.80, 0.40),
    "crackling fire": (0.45, 0.20, 0.95, 0.20),
    "winter morning": (0.25, 0.20, 0.60, 0.50),
    "summer evening": (0.40, 0.35, 0.65, 0.45),
    "midnight city": (-0.10, 0.45, 0.40, 0.55),
    "sunrise glow": (0.55, 0.30, 0.60, 0.45),
    "twilight haze": (-0.05, 0.15, 0.65, 0.70),
    "velvet night": (-0.15, 0.20, 0.70, 0.60),
    "crystal clear": (0.30, 0.40, 0.15, 0.60),
    "dusty records": (0.20, 0.25, 0.95, 0.35),
    "analog warmth": (0.30, 0.30, 0.85, 0.40),
}

# Unigram patterns (word → delta vector: valence, arousal, warmth, space)
_UNIGRAM_LEXICON: dict[str, tuple[float, float, float, float]] = {
    # Valence spectrum (negative to positive)
    "melancholy": (-0.60, 0.20, 0.55, 0.60),
    "melancholic": (-0.55, 0.20, 0.55, 0.60),
    "sad": (-0.70, 0.15, 0.50, 0.55),
    "sadness": (-0.65, 0.15, 0.50, 0.55),
    "dark": (-0.45, 0.35, 0.40, 0.55),
    "darkness": (-0.40, 0.30, 0.40, 0.55),
    "somber": (-0.55, 0.20, 0.50, 0.60),
    "moody": (-0.35, 0.30, 0.50, 0.50),
    "nostalgic": (0.25, 0.25, 0.70, 0.50),
    "nostalgia": (0.25, 0.25, 0.70, 0.50),
    "wistful": (-0.15, 0.25, 0.65, 0.55),
    "bittersweet": (-0.20, 0.25, 0.70, 0.55),
    "tender": (0.30, 0.20, 0.65, 0.50),
    "warm": (0.40, 0.30, 0.80, 0.45),
    "warmth": (0.35, 0.28, 0.80, 0.45),
    "bright": (0.65, 0.40, 0.45, 0.45),
    "brightness": (0.60, 0.38, 0.45, 0.45),
    "sunny": (0.70, 0.45, 0.50, 0.40),
    "joyful": (0.75, 0.50, 0.55, 0.40),
    "joy": (0.70, 0.48, 0.55, 0.40),
    "hopeful": (0.55, 0.35, 0.50, 0.45),
    "hope": (0.50, 0.33, 0.50, 0.45),
    "cheerful": (0.60, 0.45, 0.50, 0.42),
    "uplifting": (0.65, 0.48, 0.50, 0.42),
    "reflective": (-0.10, 0.22, 0.55, 0.55),
    "introspective": (-0.20, 0.18, 0.55, 0.60),
    "contemplative": (-0.15, 0.15, 0.55, 0.60),
    "dreamy": (0.15, 0.15, 0.60, 0.85),
    "dreamlike": (0.15, 0.13, 0.58, 0.85),
    "ethereal": (0.10, 0.12, 0.40, 0.92),
    "heavenly": (0.45, 0.20, 0.50, 0.80),
    "angelic": (0.40, 0.18, 0.48, 0.82),
    "playful": (0.55, 0.55, 0.55, 0.38),
    "whimsical": (0.45, 0.40, 0.55, 0.45),
    "mysterious": (-0.25, 0.25, 0.50, 0.70),
    "mystical": (-0.15, 0.20, 0.45, 0.75),
    "magical": (0.40, 0.35, 0.55, 0.65),
    "enchanting": (0.45, 0.30, 0.55, 0.65),
    "haunting": (-0.30, 0.22, 0.55, 0.70),
    "ghostly": (-0.35, 0.15, 0.45, 0.80),
    "otherworldly": (-0.05, 0.12, 0.35, 0.88),
    # Arousal spectrum (low to high)
    "still": (-0.10, 0.05, 0.50, 0.60),
    "stillness": (-0.08, 0.04, 0.50, 0.60),
    "calm": (0.20, 0.15, 0.55, 0.55),
    "calmness": (0.18, 0.14, 0.55, 0.55),
    "peaceful": (0.35, 0.15, 0.60, 0.50),
    "peacefulness": (0.33, 0.14, 0.60, 0.50),
    "serene": (0.30, 0.12, 0.55, 0.60),
    "serenity": (0.28, 0.11, 0.55, 0.60),
    "quiet": (0.10, 0.10, 0.50, 0.45),
    "silence": (0.08, 0.08, 0.50, 0.50),
    "silent": (0.08, 0.08, 0.50, 0.50),
    "gentle": (0.25, 0.18, 0.65, 0.50),
    "gentleness": (0.23, 0.17, 0.65, 0.50),
    "soft": (0.20, 0.20, 0.70, 0.50),
    "softness": (0.18, 0.19, 0.70, 0.50),
    "mellow": (0.22, 0.22, 0.68, 0.48),
    "smooth": (0.25, 0.30, 0.62, 0.45),
    "steady": (0.15, 0.40, 0.55, 0.45),
    "flowing": (0.20, 0.45, 0.50, 0.55),
    "fluid": (0.20, 0.42, 0.48, 0.55),
    "driving": (0.10, 0.70, 0.40, 0.40),
    "energetic": (0.30, 0.75, 0.45, 0.35),
    "energy": (0.28, 0.72, 0.45, 0.35),
    "lively": (0.40, 0.70, 0.50, 0.40),
    "liveliness": (0.38, 0.68, 0.50, 0.40),
    "dynamic": (0.25, 0.65, 0.45, 0.45),
    "vibrant": (0.45, 0.60, 0.48, 0.40),
    "pulsing": (0.15, 0.62, 0.42, 0.40),
    "groovy": (0.35, 0.55, 0.60, 0.38),
    "rhythmic": (0.20, 0.58, 0.48, 0.40),
    "hypnotic": (0.05, 0.45, 0.55, 0.55),
    "trance": (0.05, 0.40, 0.50, 0.65),
    "meditative": (0.10, 0.10, 0.52, 0.70),
    "meditation": (0.08, 0.09, 0.52, 0.70),
    # Warmth spectrum (crisp to cozy)
    "crisp": (-0.05, 0.40, 0.15, 0.45),
    "crystalline": (0.10, 0.30, 0.10, 0.55),
    "clean": (0.15, 0.35, 0.20, 0.50),
    "clarity": (0.15, 0.32, 0.18, 0.52),
    "polished": (0.20, 0.40, 0.25, 0.45),
    "studio": (0.10, 0.35, 0.30, 0.50),
    "digital": (0.05, 0.45, 0.15, 0.50),
    "modern": (0.15, 0.40, 0.20, 0.50),
    "sleek": (0.15, 0.42, 0.22, 0.48),
    "sharp": (0.05, 0.50, 0.18, 0.42),
    "analog": (0.25, 0.35, 0.75, 0.45),
    "tape": (0.20, 0.30, 0.85, 0.45),
    "vinyl": (0.25, 0.30, 0.90, 0.40),
    "dusty": (0.15, 0.25, 0.95, 0.35),
    "cozy": (0.35, 0.20, 0.90, 0.25),
    "cosiness": (0.33, 0.19, 0.90, 0.25),
    "intimate": (0.25, 0.18, 0.85, 0.20),
    "intimacy": (0.23, 0.17, 0.85, 0.20),
    "close": (0.20, 0.20, 0.80, 0.15),
    "closeness": (0.18, 0.19, 0.80, 0.15),
    "dry": (0.10, 0.35, 0.45, 0.15),
    "tight": (0.05, 0.40, 0.50, 0.10),
    # Space spectrum (intimate to cosmic)
    "balanced": (0.20, 0.40, 0.55, 0.45),
    "stereo": (0.15, 0.35, 0.50, 0.60),
    "wide": (0.20, 0.30, 0.45, 0.75),
    "wideness": (0.18, 0.28, 0.45, 0.75),
    "reverb": (0.15, 0.25, 0.50, 0.80),
    "reverb-washed": (0.13, 0.23, 0.48, 0.82),
    "spacious": (0.20, 0.20, 0.45, 0.85),
    "space": (0.00, 0.08, 0.35, 0.90),
    "spaciousness": (0.18, 0.19, 0.45, 0.85),
    "ambient": (0.15, 0.15, 0.50, 0.90),
    "cosmic": (0.05, 0.08, 0.30, 0.95),
    "cosmos": (0.04, 0.07, 0.30, 0.95),
    "vast": (0.00, 0.05, 0.35, 0.90),
    "vasts": (0.00, 0.04, 0.35, 0.90),
    "expansive": (0.10, 0.15, 0.40, 0.88),
    "infinite": (0.02, 0.06, 0.32, 0.93),
    "boundless": (0.05, 0.08, 0.35, 0.92),
    "floating": (0.12, 0.12, 0.50, 0.82),
    "drifting": (0.10, 0.10, 0.52, 0.80),
    "hovering": (0.08, 0.09, 0.50, 0.78),
    # Scene/texture descriptors
    "rain": (-0.25, 0.18, 0.65, 0.65),
    "rainy": (-0.30, 0.15, 0.70, 0.65),
    "rainfall": (-0.22, 0.16, 0.65, 0.65),
    "storm": (-0.40, 0.45, 0.50, 0.60),
    "thunder": (-0.45, 0.55, 0.45, 0.65),
    "lightning": (-0.35, 0.60, 0.40, 0.60),
    "night": (-0.20, 0.30, 0.50, 0.60),
    "nighttime": (-0.18, 0.28, 0.50, 0.60),
    "midnight": (-0.25, 0.25, 0.55, 0.65),
    "evening": (-0.05, 0.25, 0.60, 0.55),
    "dusk": (-0.15, 0.25, 0.65, 0.55),
    "twilight": (-0.10, 0.20, 0.70, 0.60),
    "morning": (0.40, 0.35, 0.50, 0.45),
    "sunrise": (0.50, 0.35, 0.55, 0.45),
    "sunset": (0.25, 0.25, 0.70, 0.50),
    "golden": (0.35, 0.30, 0.75, 0.45),
    "silver": (0.20, 0.28, 0.35, 0.55),
    "neon": (0.10, 0.60, 0.25, 0.55),
    "retro": (0.20, 0.45, 0.75, 0.45),
    "vintage": (0.25, 0.30, 0.85, 0.40),
    "antique": (0.22, 0.25, 0.82, 0.42),
    "electric": (0.20, 0.65, 0.25, 0.45),
    "acoustic": (0.30, 0.25, 0.65, 0.35),
    "synth": (0.15, 0.50, 0.30, 0.55),
    "synthetic": (0.12, 0.48, 0.28, 0.55),
    "organic": (0.28, 0.28, 0.70, 0.40),
    "natural": (0.25, 0.25, 0.68, 0.42),
    "earthy": (0.20, 0.22, 0.75, 0.38),
    "piano": (0.25, 0.25, 0.60, 0.45),
    "guitar": (0.20, 0.35, 0.65, 0.40),
    "drums": (0.10, 0.60, 0.45, 0.35),
    "percussion": (0.12, 0.58, 0.43, 0.36),
    "bass": (0.05, 0.55, 0.50, 0.30),
    "strings": (0.30, 0.20, 0.60, 0.55),
    "orchestral": (0.35, 0.30, 0.55, 0.65),
    "symphonic": (0.32, 0.28, 0.53, 0.65),
    "pads": (0.20, 0.15, 0.45, 0.80),
    "pad": (0.18, 0.14, 0.45, 0.80),
    "atmosphere": (0.15, 0.12, 0.45, 0.85),
    "atmospheric": (0.14, 0.11, 0.45, 0.85),
    "texture": (0.10, 0.25, 0.60, 0.55),
    "textural": (0.09, 0.24, 0.60, 0.55),
    "depth": (0.05, 0.20, 0.50, 0.75),
    "deep": (0.04, 0.18, 0.50, 0.78),
    "haze": (0.10, 0.12, 0.55, 0.80),
    "hazy": (0.09, 0.11, 0.55, 0.80),
    "mist": (0.05, 0.10, 0.50, 0.85),
    "misty": (0.04, 0.09, 0.50, 0.85),
    "fog": (-0.05, 0.08, 0.55, 0.80),
    "foggy": (-0.04, 0.07, 0.55, 0.80),
    "cloud": (0.08, 0.10, 0.52, 0.78),
    "clouds": (0.07, 0.09, 0.52, 0.78),
    "cloudy": (0.02, 0.08, 0.55, 0.75),
    "ocean": (0.10, 0.15, 0.48, 0.82),
    "waves": (0.08, 0.18, 0.50, 0.80),
    "sea": (0.10, 0.14, 0.48, 0.82),
    "river": (0.12, 0.16, 0.52, 0.78),
    "stream": (0.10, 0.15, 0.52, 0.78),
    "forest": (0.15, 0.18, 0.60, 0.70),
    "woods": (0.14, 0.17, 0.60, 0.70),
    "mountain": (0.18, 0.22, 0.55, 0.75),
    "valley": (0.15, 0.18, 0.55, 0.72),
    "meadow": (0.25, 0.22, 0.58, 0.65),
    "garden": (0.30, 0.25, 0.60, 0.60),
    "fire": (0.35, 0.35, 0.85, 0.30),
    "fireplace": (0.40, 0.22, 0.92, 0.22),
    "candle": (0.30, 0.15, 0.88, 0.28),
    "candlelight": (0.28, 0.14, 0.88, 0.28),
    "ember": (0.25, 0.18, 0.82, 0.32),
    "snow": (0.05, 0.10, 0.45, 0.70),
    "winter": (-0.10, 0.15, 0.55, 0.65),
    "summer": (0.35, 0.40, 0.60, 0.50),
    "spring": (0.40, 0.35, 0.58, 0.52),
    "autumn": (0.05, 0.25, 0.70, 0.55),
    "fall": (0.05, 0.25, 0.70, 0.55),
    "wind": (0.05, 0.25, 0.50, 0.70),
    "breeze": (0.20, 0.22, 0.52, 0.65),
    "breezy": (0.22, 0.24, 0.52, 0.65),
    "air": (0.15, 0.18, 0.42, 0.75),
    "airy": (0.18, 0.20, 0.40, 0.78),
    "light": (0.35, 0.35, 0.50, 0.55),
    "lightness": (0.32, 0.33, 0.50, 0.55),
    "weightless": (0.10, 0.10, 0.40, 0.88),
    "grounded": (0.20, 0.30, 0.65, 0.30),
    "solid": (0.15, 0.35, 0.60, 0.28),
    "stable": (0.18, 0.32, 0.58, 0.32),
    "flow": (0.15, 0.40, 0.52, 0.50),
    "momentum": (0.18, 0.55, 0.45, 0.40),
    "pulse": (0.12, 0.50, 0.48, 0.42),
    "heartbeat": (0.20, 0.35, 0.62, 0.35),
    "breath": (0.10, 0.12, 0.55, 0.60),
    "breathing": (0.09, 0.11, 0.55, 0.60),
    "throb": (0.08, 0.45, 0.50, 0.38),
    "thump": (0.05, 0.48, 0.52, 0.35),
    "beat": (0.10, 0.52, 0.47, 0.38),
    "groove": (0.25, 0.50, 0.58, 0.38),
    "swing": (0.28, 0.45, 0.65, 0.40),
    "shuffle": (0.25, 0.42, 0.62, 0.40),
    "syncopated": (0.20, 0.55, 0.50, 0.38),
    "laid-back": (0.22, 0.28, 0.68, 0.42),
    "laid back": (0.22, 0.28, 0.68, 0.42),
    "chill": (0.20, 0.20, 0.62, 0.48),
    "relaxed": (0.25, 0.22, 0.60, 0.45),
    "relaxation": (0.23, 0.21, 0.60, 0.45),
    "unwind": (0.20, 0.18, 0.58, 0.48),
    "unwinding": (0.19, 0.17, 0.58, 0.48),
    "decompress": (0.15, 0.15, 0.55, 0.50),
    "focus": (0.10, 0.42, 0.50, 0.42),
    "concentration": (0.08, 0.40, 0.50, 0.42),
    "zone": (0.12, 0.38, 0.48, 0.45),
    "mesmerizing": (0.10, 0.42, 0.52, 0.58),
    "captivating": (0.15, 0.40, 0.50, 0.55),
    "engaging": (0.18, 0.42, 0.48, 0.50),
    "immersive": (0.12, 0.30, 0.50, 0.70),
    "enveloping": (0.10, 0.25, 0.52, 0.75),
    "surrounding": (0.08, 0.22, 0.50, 0.78),
    "wrapping": (0.12, 0.20, 0.65, 0.55),
    "embracing": (0.18, 0.22, 0.70, 0.50),
    "cradling": (0.15, 0.18, 0.72, 0.48),
    "shielding": (0.12, 0.15, 0.70, 0.42),
    "protecting": (0.10, 0.18, 0.68, 0.40),
    "safe": (0.25, 0.18, 0.75, 0.35),
    "security": (0.22, 0.16, 0.72, 0.36),
    "comfort": (0.30, 0.20, 0.80, 0.38),
    "comfortable": (0.28, 0.19, 0.80, 0.38),
    "snug": (0.32, 0.18, 0.85, 0.25),
    "sheltered": (0.25, 0.15, 0.78, 0.30),
    "harbor": (0.20, 0.18, 0.65, 0.50),
    "haven": (0.22, 0.16, 0.68, 0.48),
    "retreat": (0.18, 0.15, 0.70, 0.42),
    "sanctuary": (0.25, 0.14, 0.72, 0.40),
    "refuge": (0.20, 0.15, 0.70, 0.40),
    "shelter": (0.22, 0.15, 0.72, 0.38),
}

# Intensifiers and their multipliers
_INTENSIFIERS: dict[str, float] = {
    "very": 1.35,
    "deeply": 1.35,
    "super": 1.35,
    "extremely": 1.35,
    "softly": 0.65,
    "slightly": 0.65,
    "gently": 0.65,
    "subtle": 0.65,
}

# Negations (local scope: next token only)
_NEGATIONS: frozenset[str] = frozenset({
    "not", "no", "never", "without", "less",
})


# ============================================================================
# Free-Text Parser
# ============================================================================


def parse_vibe_text(text: str) -> ParsedVibe:
    """Parse free-form vibe text into a VibeVector.

    Handles bigrams, unigrams, intensifiers, and local negations.
    Returns cleaned_prompt with negated phrases stripped.
    """
    text_lower = text.lower()
    tokens = re.findall(r"\b\w+\b", text_lower)

    matched_terms: list[str] = []
    sound_tags: list[str] = []
    seen_sound_tags: set[str] = set()
    is_club = False
    cleaned_tokens = list(tokens)
    vector_sum = [0.0, 0.0, 0.0, 0.0]
    has_any_match = False  # Track if we processed any lexicon token (even negated)

    # Track state for negation and intensification
    negated_next = False  # True if previous token was a negation
    intensifier_multiplier = 1.0  # Current intensifier (1.0 = no intensifier)

    i = 0
    while i < len(tokens):
        token = tokens[i]

        # Check if this token is a negation
        if token in _NEGATIONS:
            negated_next = True
            cleaned_tokens[i] = ""  # Remove negation from cleaned prompt
            i += 1
            continue

        # Check if this token is an intensifier
        if token in _INTENSIFIERS:
            intensifier_multiplier = _INTENSIFIERS[token]
            cleaned_tokens[i] = ""  # Remove intensifier from cleaned prompt
            i += 1
            continue

        # Try to match bigram first
        if i < len(tokens) - 1:
            bigram = f"{token} {tokens[i+1]}"
            if bigram in _BIGRAM_LEXICON:
                delta = _BIGRAM_LEXICON[bigram]
                has_any_match = True

                # Apply negation if active
                if negated_next:
                    delta = tuple(-d for d in delta)
                    negated_next = False  # Reset after use
                    cleaned_tokens[i] = ""  # Remove bigram token 1
                    cleaned_tokens[i+1] = ""  # Remove bigram token 2
                else:
                    matched_terms.append(bigram)

                # Apply intensifier if active
                for j in range(4):
                    vector_sum[j] += delta[j] * intensifier_multiplier
                intensifier_multiplier = 1.0  # Reset after use

                i += 2
                continue

        # Try to match unigram or colloquial sound-design slang
        if token in _UNIGRAM_LEXICON:
            delta = _UNIGRAM_LEXICON[token]
            has_any_match = True

            # Apply negation if active
            if negated_next:
                delta = tuple(-d for d in delta)
                negated_next = False  # Reset after use
                cleaned_tokens[i] = ""  # Remove negated term
            else:
                matched_terms.append(token)

            # Apply intensifier if active
            for j in range(4):
                vector_sum[j] += delta[j] * intensifier_multiplier
            intensifier_multiplier = 1.0  # Reset after use
        elif token in SLANG_ALIASES:
            canonical = SLANG_ALIASES[token]
            profile = VIBE_PROFILES[canonical]
            delta = (profile.valence, profile.arousal, profile.warmth, profile.space)
            has_any_match = True
            # Always strip raw slang from cleaned_prompt so ACE-Step gets the
            # acoustic synthesis expansion instead of an out-of-vocab word.
            cleaned_tokens[i] = ""

            if negated_next:
                delta = tuple(-d for d in delta)
                negated_next = False
            else:
                matched_terms.append(token)
                is_club = True
                for phrase in CLUB_VIBE_TIMBRES.get(canonical, ()):
                    if phrase not in seen_sound_tags and len(sound_tags) < 5:
                        seen_sound_tags.add(phrase)
                        sound_tags.append(phrase)

            for j in range(4):
                vector_sum[j] += delta[j] * intensifier_multiplier
            intensifier_multiplier = 1.0

        i += 1

    # Build cleaned prompt
    cleaned_prompt = " ".join(t for t in cleaned_tokens if t)

    # Build vector if we matched anything (including negated terms)
    if has_any_match:
        vector = VibeVector(*vector_sum).clamp()
        return ParsedVibe(
            vector=vector,
            matched_terms=tuple(matched_terms),
            cleaned_prompt=cleaned_prompt,
            sound_design_tags=tuple(sound_tags),
            is_club=is_club,
        )

    return ParsedVibe(
        vector=None,
        matched_terms=(),
        cleaned_prompt=text.strip(),
        sound_design_tags=(),
        is_club=False,
    )


# ============================================================================
# Vibe Vector Resolution
# ============================================================================


def resolve_vibe_vector(
    vibe: str,
    prompt: str,
    preset: str,
    energy: str,
) -> tuple[VibeVector, ParsedVibe]:
    """Resolve final vibe vector from named vibe + parsed text + preset/energy.

    auto: uses parsed text strongly when matched, else preset/energy baseline
    explicit vibe: blends 60% vibe / 40% text delta when text matches
    """
    parsed = parse_vibe_text(prompt)

    # Determine baseline from preset + energy
    if vibe == "auto":
        if parsed.vector is not None:
            # Auto mode: use parsed text strongly
            return parsed.vector, parsed

        # No text match: use preset/energy baseline (simplified to neutral for now)
        baseline = VibeVector(0.0, 0.4, 0.5, 0.5)
        return baseline, parsed

    # Explicit vibe
    if vibe not in VIBE_PROFILES:
        raise ValueError(f"Unknown vibe: {vibe}")

    vibe_vector = VIBE_PROFILES[vibe]

    if parsed.vector is not None:
        # Blend 60% named vibe / 40% parsed text
        blended = VibeVector(
            valence=0.6 * vibe_vector.valence + 0.4 * parsed.vector.valence,
            arousal=0.6 * vibe_vector.arousal + 0.4 * parsed.vector.arousal,
            warmth=0.6 * vibe_vector.warmth + 0.4 * parsed.vector.warmth,
            space=0.6 * vibe_vector.space + 0.4 * parsed.vector.space,
        )
        return blended.clamp(), parsed

    # No text match: use named vibe directly
    return vibe_vector, parsed


# ============================================================================
# Music Theory Solver
# ============================================================================


def _derive_key_scale(valence: float, warmth: float, seed: int) -> str:
    """Derive ACE-Step valid full key_scale from (valence, warmth, seed)."""
    # Determine key band from valence
    if valence <= -0.45:
        keys = ["D Minor", "F Minor", "C Minor", "Bb Minor"]
    elif -0.45 < valence < 0.05:
        keys = ["A Minor", "E Minor", "G Minor", "B Minor"]
    elif 0.05 <= valence < 0.45:
        keys = ["F Major", "Eb Major", "Bb Major", "Ab Major"]
    else:  # valence >= 0.45
        keys = ["C Major", "G Major", "D Major", "A Major"]

    # Deterministic selection from seed + warmth
    hash_input = f"{seed}_{warmth:.2f}".encode()
    hash_val = int(hashlib.md5(hash_input).hexdigest(), 16)
    key_index = hash_val % len(keys)

    return keys[key_index]


def _derive_tempo(
    energy: str,
    arousal: float,
    tempo_range: tuple[int, int],
    seed: int,
) -> int:
    """Derive tempo_bpm clamped inside tempo_range using energy + arousal + seed jitter."""
    tempo_low, tempo_high = tempo_range

    # Base tempo from energy
    energy_ratios = {
        "ambient": 0.1,
        "low": 0.3,
        "chill": 0.4,
        "steady": 0.5,
        "high": 0.7,
        "peak": 0.9,
    }
    base_ratio = energy_ratios.get(energy, 0.5)

    # Adjust for arousal
    arousal_ratio = 0.6 * arousal + 0.4 * base_ratio

    # Linear interpolation within tempo range
    base_tempo = tempo_low + (tempo_high - tempo_low) * arousal_ratio

    # Add small seed jitter (±2 BPM)
    hash_input = f"tempo_{seed}".encode()
    hash_val = int(hashlib.md5(hash_input).hexdigest(), 16)
    jitter = ((hash_val % 5) - 2)  # Range: -2 to +2

    final_tempo = int(round(base_tempo + jitter))

    # Clamp to tempo range
    return max(tempo_low, min(tempo_high, final_tempo))


def _derive_meter(
    arousal: float,
    preset: str,
    seed: int,
) -> str:
    """Select meter based on arousal and preset.

    Returns "6/8" or "3/4" for low-arousal (<=0.30) intimate/dreamy acoustic
    presets (peaceful_piano, jazz_vinyl, ambient_tape) when seed selects it,
    else "4/4".
    """
    if arousal > 0.30:
        return "4/4"

    # Low arousal: check if preset is in intimate/dreamy list
    intimate_presets = {
        "peaceful_piano",
        "jazz_vinyl",
        "ambient_tape",
        "acoustic_folk",
        "bossa_nova",
        "dark_ambient",
    }
    if preset not in intimate_presets:
        return "4/4"

    # Deterministic selection from seed
    hash_input = f"meter_{seed}".encode()
    hash_val = int(hashlib.md5(hash_input).hexdigest(), 16)

    # 50% chance for compound/triple feel
    if hash_val % 2 == 0:
        # Alternate between 6/8 and 3/4
        if hash_val % 4 == 0:
            return "6/8"
        else:
            return "3/4"

    return "4/4"


def _derive_mood_word(valence: float, arousal: float) -> str:
    """Derive mood_word from (valence, arousal)."""
    if valence < -0.4 and arousal < 0.3:
        return "tender melancholic"
    elif valence < -0.2 and arousal < 0.5:
        return "reflective bittersweet"
    elif valence < 0.2 and arousal < 0.4:
        return "calm introspective"
    elif valence < 0.4 and arousal < 0.5:
        return "warm nostalgic"
    elif valence < 0.6 and arousal < 0.4:
        return "sunlit peaceful"
    elif arousal > 0.7:
        return "driving energetic"
    elif arousal > 0.5:
        return "focused forward"
    else:
        return "gentle steady"


def _derive_articulation(arousal: float, warmth: float) -> str:
    """Derive articulation from arousal + warmth."""
    if arousal < 0.25:
        if warmth > 0.7:
            return "delicate unhurried phrasing"
        else:
            return "precise gentle articulation"
    elif arousal < 0.5:
        if warmth > 0.6:
            return "laid-back pocketed phrasing"
        else:
            return "smooth relaxed articulation"
    elif warmth > 0.7:
        return "warm forward articulation"
    else:
        return "crisp forward articulation"


def _derive_space_phrase(space: float) -> str:
    """Derive space_phrase from space value."""
    if space < 0.35:
        return "intimate close-mic room"
    elif space <= 0.70:
        return "warm balanced stereo space"
    else:
        return "wide lush ambient reverb"


def _derive_patina_phrase(warmth: float) -> str:
    """Derive patina_phrase from warmth value."""
    if warmth < 0.35:
        return "clean polished studio sheen"
    elif warmth <= 0.70:
        return "soft analog warmth"
    else:
        return "warm tape saturation and subtle vinyl dust"


def _check_style_conflicts(
    style_tags: tuple[str, ...],
    patina_phrase: str,
    space_phrase: str,
) -> tuple[str, str]:
    """Check if style_tags already specify patina/space that conflicts with derived phrases.

    Returns (safe_patina, safe_space) with conflicts resolved.
    """
    style_text = " ".join(style_tags).lower()

    # Check for patina conflicts
    if any(word in style_text for word in ["clean", "polished", "studio", "digital"]):
        # Style specifies clean/polished, skip dusty/warm patina
        if "dusty" in patina_phrase or "tape" in patina_phrase or "vinyl" in patina_phrase:
            patina_phrase = ""

    if any(word in style_text for word in ["dusty", "analog", "tape", "vinyl", "warm"]):
        # Style specifies warm/dusty, skip clean/polished patina
        if "clean" in patina_phrase or "polished" in patina_phrase or "studio" in patina_phrase:
            patina_phrase = ""

    # Check for space conflicts
    if any(word in style_text for word in ["intimate", "close", "dry", "tight"]):
        # Style specifies intimate/close, skip wide/reverb space
        if "wide" in space_phrase or "reverb" in space_phrase or "ambient" in space_phrase:
            space_phrase = ""

    if any(word in style_text for word in ["wide", "reverb", "ambient", "spacious", "cosmic"]):
        # Style specifies wide/ambient, skip intimate space
        if "intimate" in space_phrase or "close" in space_phrase or "dry" in space_phrase:
            space_phrase = ""

    return patina_phrase, space_phrase


def solve_musical_params(
    vibe: str,
    prompt: str,
    preset: str,
    energy: str,
    focus: str,
    seed: int,
    tempo_range: tuple[int, int],
    style_tags: list[str] | tuple[str, ...] = (),
) -> SolvedVibe:
    """Solve complete musical parameters from vibe engine inputs."""
    # Resolve vibe vector
    vector, parsed = resolve_vibe_vector(vibe, prompt, preset, energy)

    # Derive musical parameters
    key_scale = _derive_key_scale(vector.valence, vector.warmth, seed)
    tempo_bpm = _derive_tempo(energy, vector.arousal, tempo_range, seed)
    meter = _derive_meter(vector.arousal, preset, seed)
    mood_word = _derive_mood_word(vector.valence, vector.arousal)
    articulation = _derive_articulation(vector.arousal, vector.warmth)
    space_phrase = _derive_space_phrase(vector.space)
    patina_phrase = _derive_patina_phrase(vector.warmth)

    # Apply conflict guard for style tags
    patina_phrase, space_phrase = _check_style_conflicts(
        tuple(style_tags), patina_phrase, space_phrase
    )

    from lofi_focus_tui.options import PRESET_OPTIONS

    preset_option = PRESET_OPTIONS.get(preset)
    preset_is_club = preset_option is not None and preset_option.style_family == "club"

    sound_tags: list[str] = []
    seen_sound: set[str] = set()
    if vibe in CLUB_VIBE_TIMBRES:
        for phrase in CLUB_VIBE_TIMBRES[vibe]:
            if phrase not in seen_sound and len(sound_tags) < 5:
                seen_sound.add(phrase)
                sound_tags.append(phrase)
    for phrase in parsed.sound_design_tags:
        if phrase not in seen_sound and len(sound_tags) < 5:
            seen_sound.add(phrase)
            sound_tags.append(phrase)
    is_club = preset_is_club or (vibe in CLUB_VIBE_TIMBRES) or parsed.is_club

    return SolvedVibe(
        vector=vector,
        key_scale=key_scale,
        tempo_bpm=tempo_bpm,
        meter=meter,
        mood_word=mood_word,
        articulation=articulation,
        space_phrase=space_phrase,
        patina_phrase=patina_phrase,
        matched_terms=parsed.matched_terms,
        cleaned_prompt=parsed.cleaned_prompt,
        sound_design_tags=tuple(sound_tags),
        is_club=is_club,
    )


# ============================================================================
# Section-Arc Lyrics Generator
# ============================================================================


def _compose_club_section_arc(
    duration_seconds: int,
    energy: str,
    sound_design_tags: tuple[str, ...],
    section: str = "",
) -> str:
    """Compose club/electronic drop arrangement tags for ACE-Step 1.5."""
    energy_mod = "heavy" if energy == "high" else ("deep" if energy == "low" else "energetic")
    drop_focus = (
        ", ".join(sound_design_tags[:2])
        if sound_design_tags
        else "heavy modulated bass, tight rhythmic groove"
    )
    if section:
        if section in {"warmup", "settle", "intro"}:
            return "[Intro - atmospheric synth texture, filtered drums]"
        if section == "momentum":
            return "[Build-Up - rising filter sweep, accelerating snare roll]"
        if section == "cooldown":
            return "[Outro - groove strips back, low-pass filter sweep]"
        return f"[Drop - {drop_focus}, punchy drums, deep sub pocket]"

    if duration_seconds < 20:
        return "[Instrumental]"

    if duration_seconds < 60:
        return "\n\n".join([
            "[Intro - filtered percussion, eerie synth texture]",
            "[Build-Up - rising filter sweep, tight snare roll]",
            f"[Drop - {drop_focus}, punchy drums, deep sub pocket]",
        ])

    return "\n\n".join([
        "[Intro - filtered percussion, atmospheric synth texture]",
        "[Build-Up - rising filter sweep, accelerating snare roll, building tension]",
        f"[Drop - {drop_focus}, punchy drums, deep sub pocket]",
        "[Breakdown - stripped-back atmospheric interlude, filtered synth motif]",
        f"[Second Drop - {energy_mod} alternate bass pattern, glitch fills, full energy]",
        "[Outro - groove strips back, low-pass filter sweep]",
    ])


def compose_section_arc_lyrics(
    duration_seconds: int,
    energy: str,
    vector: VibeVector,
    section: str = "",
    style_family: str = "focus",
    sound_design_tags: tuple[str, ...] = (),
) -> str:
    """Compose instrumental section-arc lyrics.

    Multi-chunk: returns section tag compatible with existing behavior.
    Single-track short (<45s focus / <20s club): returns "[Instrumental]".
    Single-track long: returns vibe- or club-shaped multi-section arc.
    """
    if style_family == "club":
        return _compose_club_section_arc(
            duration_seconds=duration_seconds,
            energy=energy,
            sound_design_tags=sound_design_tags,
            section=section,
        )

    # Multi-chunk: return section tag
    if section:
        # Determine energy modifier
        if energy == "low":
            modifier = "mellow"
        elif energy == "high":
            modifier = "driving"
        else:  # steady
            modifier = "steady"

        # Map section to tag (compatible with prompt_engine._SECTION_LYRICS_TAGS)
        if section in {"warmup", "settle", "intro"}:
            tag = "Intro"
        elif section in {"steady_work", "reading", "unwind", "main"}:
            tag = "Main Theme"
        elif section == "momentum":
            tag = "Build"
        elif section == "cooldown":
            tag = "Outro"
        else:
            tag = "Main Theme"  # Default fallback

        return f"[{tag} - {modifier}]"

    # Single-track: check duration
    if duration_seconds < 45:
        return "[Instrumental]"

    # Single-track long: generate vibe-shaped multi-section arc
    # Use vector to shape descriptors
    energy_mod = "mellow" if energy == "low" else ("driving" if energy == "high" else "steady")

    sections = []

    # Intro: sparse and atmospheric
    if vector.space > 0.7:
        sections.append("[Intro - sparse, atmospheric, wide]")
    elif vector.arousal < 0.3:
        sections.append("[Intro - sparse, gentle]")
    else:
        sections.append("[Intro - soft, establishing]")

    # Main Theme: core vibe
    if vector.valence > 0.4:
        sections.append(f"[Main Theme - warm, {energy_mod}, melodic]")
    elif vector.valence < -0.3:
        sections.append(f"[Main Theme - tender, {energy_mod}, reflective]")
    else:
        sections.append(f"[Main Theme - balanced, {energy_mod}, flowing]")

    # Development: build complexity
    if vector.arousal > 0.5:
        sections.append("[Development - layered, building intensity]")
    elif vector.space > 0.6:
        sections.append("[Development - expanding textures, gentle build]")
    else:
        sections.append("[Development - deepening groove, subtle layers]")

    # Bridge: transition
    if vector.warmth > 0.7:
        sections.append("[Bridge - warm, intimate moment]")
    elif vector.arousal > 0.6:
        sections.append("[Bridge - dynamic shift, forward momentum]")
    else:
        sections.append("[Bridge - gentle transition, breathing space]")

    # Main Theme return
    if vector.valence > 0.3:
        sections.append(f"[Main Theme - renewed, {energy_mod}, bright]")
    else:
        sections.append(f"[Main Theme - returned, {energy_mod}, grounded]")

    # Outro: resolution
    if vector.space > 0.8:
        sections.append("[Outro - fading into wide space]")
    elif vector.arousal < 0.2:
        sections.append("[Outro - settling, quiet resolution]")
    else:
        sections.append("[Outro - gentle fade, peaceful close]")

    return "\n\n".join(sections)


# ============================================================================
# Public API
# ============================================================================

__all__ = [
    "CLUB_VIBE_TIMBRES",
    "SLANG_ALIASES",
    "VibeVector",
    "ParsedVibe",
    "SolvedVibe",
    "VIBE_PROFILES",
    "parse_vibe_text",
    "resolve_vibe_vector",
    "solve_musical_params",
    "compose_section_arc_lyrics",
]
