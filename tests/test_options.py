import pytest

from lofi_focus_tui.domain import EnergyLevel
from lofi_focus_tui.options import (
    ENERGY_OPTIONS,
    FOCUS_OPTIONS,
    LEGACY_FOCUS_VALUES,
    PRESET_OPTIONS,
    STYLE_OPTIONS,
    TEXTURE_OPTIONS,
    VIBE_OPTIONS,
    PresetVariant,
    TextureValue,
    VibeValue,
)


def test_catalogs_expose_expected_values_and_descriptions():
    assert set(FOCUS_OPTIONS) == {
        "deep_work",
        "reading",
        "coding",
        "wind_down",
        "creative_flow",
        "study",
        "sprint",
        "late_night",
        "meditation",
        "workout",
    }
    assert set(PRESET_OPTIONS) == {
        "classic_lofi",
        "neo_soul",
        "ambient_tape",
        "jazz_vinyl",
        "lofi_house",
        "synthwave",
        "city_pop",
        "boom_bap",
        "peaceful_piano",
        "experimental_bass",
        "deep_dubstep",
        "bass_house",
        "uk_garage",
        "liquid_dnb",
        "melodic_techno",
        "deep_house",
        "afro_house",
        "breakbeat",
        "vaporwave",
        "chillhop",
        "bossa_nova",
        "trip_hop",
        "acoustic_folk",
        "downtempo",
        "dark_ambient",
        "neurofunk",
        "riddim",
        "jungle",
        "phonk",
        "tech_house",
        "psytrance",
    }
    assert set(ENERGY_OPTIONS) == set(EnergyLevel)
    assert set(STYLE_OPTIONS) == {
        "lofi, neo_soul",
        "ambient, tape",
        "rainy, mellow",
        "jazz, vinyl",
        "vinyl, dust",
        "neon, retro",
        "club, sub_bass",
        "acid, glitch",
        "dub, reverb",
        "liquid, atmospheric",
        "analog, warmth",
        "dark, warehouse",
        "tropical, percussion",
        "cinematic, lush",
        "soundsystem, heavy",
        "rave, euphoric",
        "organic, acoustic",
        "hazy, ethereal",
    }

    assert len(FOCUS_OPTIONS) == 10
    assert len(PRESET_OPTIONS) == 31
    assert len(ENERGY_OPTIONS) == 6
    assert len(STYLE_OPTIONS) == 18
    for catalog in (FOCUS_OPTIONS, PRESET_OPTIONS, ENERGY_OPTIONS, STYLE_OPTIONS):
        assert all(option.description for option in catalog.values())

    assert LEGACY_FOCUS_VALUES == {"deep_work", "reading", "coding", "wind_down"}
    assert LEGACY_FOCUS_VALUES.isdisjoint(PRESET_OPTIONS)


def test_style_values_split_into_two_texture_tags():
    for value in STYLE_OPTIONS:
        tags = [tag.strip() for tag in value.split(",")]
        assert len(tags) == 2
        assert all(tags)


def test_catalog_descriptions_are_exact():
    assert {
        value: option.description for value, option in FOCUS_OPTIONS.items()
    } == {
        "deep_work": "sustained concentration and low distraction",
        "reading": "spacious, calm, gentle pulse",
        "coding": "forward momentum and a steady groove",
        "wind_down": "soft, slow decompression",
        "creative_flow": "expansive, inspiring, gently evolving ideas",
        "study": "clear, structured, steady retention",
        "sprint": "brisk, locked-in, deadline momentum",
        "late_night": "nocturnal, velvety, quiet after-hours focus",
        "meditation": "still, breath-paced, near-beatless calm",
        "workout": "high-drive, punchy, relentless physical energy",
    }
    assert {
        value: option.description for value, option in PRESET_OPTIONS.items()
    } == {
        "classic_lofi": "dusty keys, swung drums, round bass",
        "neo_soul": "warm chords, pocketed rhythm, mellow bass",
        "ambient_tape": "sparse pulse, wide pads, tape haze",
        "jazz_vinyl": "brushed drums, jazz harmony, vinyl texture",
        "lofi_house": "washed chord stabs, four-on-the-floor, tape hiss",
        "synthwave": "analog arps, gated drums, neon nostalgia",
        "city_pop": "funky bass, bright keys, 80s sheen",
        "boom_bap": "gritty breaks, sampled chops, vinyl grit",
        "peaceful_piano": "felt piano, dreamy pads, near-weightless",
        "experimental_bass": "glorpy squelches, wonky halftime, elastic sub",
        "deep_dubstep": "heavy wobble bass, dark sub, half-time snap",
        "bass_house": "bouncy sidechain bass, chunky stabs, club kick",
        "uk_garage": "donky FM bass, skippy 2-step, bubbly synths",
        "liquid_dnb": "rolling 174 bpm breaks, lush pads, deep Reese bass",
        "melodic_techno": "hypnotic arps, cavernous atmosphere, four-on-the-floor",
        "deep_house": "warm organ stabs, soulful sub, smooth 120 bpm groove",
        "afro_house": "organic polyrhythms, warm marimba, hypnotic club pulse",
        "breakbeat": "chopped funk breaks, gritty acid leads, big-beat bass",
        "vaporwave": "slowed 80s synth funk, VHS reverb haze, mall-soft glow",
        "chillhop": "bouncy jazzy beats, crisp snares, uplifting warm keys",
        "bossa_nova": "nylon acoustic guitar, brushed rhythm, sunny jazz chords",
        "trip_hop": "cinematic Bristol breaks, smoky vinyl strings, moody bass",
        "acoustic_folk": "fingerpicked guitar, warm wood resonance, gentle organic air",
        "downtempo": "blissful sunset synths, mid-tempo pocket, dub echoes",
        "dark_ambient": "cavernous drones, sub-zero textures, vast brooding stillness",
        "neurofunk": "snarling modulated reese, surgical 175 bpm breaks, dark tech",
        "riddim": "squelchy robotic quarter-note chops, heavy neck-snap halftime",
        "jungle": "chopped Amen breaks, deep 808 subs, dub sirens & ragga chords",
        "phonk": "808 cowbells, distorted Memphis tape grit, dark bass",
        "tech_house": "tight club kick, rolling sub groove, minimal vocal-chop feel",
        "psytrance": "galloping 16th-note KBBB bass, squelchy FM zaps, hypnotic drive",
    }
    assert {
        value: option.description for value, option in ENERGY_OPTIONS.items()
    } == {
        EnergyLevel.AMBIENT: "ultra-slow and weightless, floating below the preset's floor",
        EnergyLevel.LOW: "slow and spacious, resting at the soft end of the preset's tempo range",
        EnergyLevel.CHILL: "gentle cushioned pace, softer than steady without losing groove",
        EnergyLevel.STEADY: "the preset's natural tempo, balanced for ordinary focus work",
        EnergyLevel.HIGH: "livelier end of the preset's tempo range, still non-distracting",
        EnergyLevel.PEAK: "maximum forward drive, pushing past the top of the tempo range",
    }
    assert {
        value: option.description for value, option in STYLE_OPTIONS.items()
    } == {
        "lofi, neo_soul": "warm, dusty, chord-forward texture",
        "ambient, tape": "spacious, hazy, slowly moving texture",
        "rainy, mellow": "rainy-day atmosphere, soft and subdued",
        "jazz, vinyl": "brushed, tactile, lightly swinging texture",
        "vinyl, dust": "crackly, gritty beattape texture",
        "neon, retro": "bright 80s sheen, nostalgic glow",
        "club, sub_bass": "punchy club mix, deep sub headroom",
        "acid, glitch": "squelchy filter sweeps, glitchy percussion",
        "dub, reverb": "deep spring-reverb echoes, spacious dub delay",
        "liquid, atmospheric": "lush rolling pads, liquid drum-and-bass sheen",
        "analog, warmth": "saturated hardware synths, round vintage low-end",
        "dark, warehouse": "cavernous concrete reverb, brooding industrial pulse",
        "tropical, percussion": "sun-drenched shakers, organic polyrhythmic sway",
        "cinematic, lush": "widescreen strings, sweeping atmospheric swells",
        "soundsystem, heavy": "chest-rattling sub weight, raw warehouse pressure",
        "rave, euphoric": "bright trance stabs, soaring festival energy",
        "organic, acoustic": "close-mic wood resonance, natural room breath",
        "hazy, ethereal": "washed shoegaze blur, shimmering soft tails",
    }


def test_focus_constraints_and_arrangements_are_exact():
    assert {
        value: (option.focus_constraints, option.arrangement_sections)
        for value, option in FOCUS_OPTIONS.items()
    } == {
        "deep_work": (
            ["minimal variation", "stable tempo", "no abrupt changes"],
            ["warmup", "steady_work", "cooldown"],
        ),
        "reading": (
            ["spacious pacing", "light percussion", "no abrupt changes"],
            ["warmup", "reading", "cooldown"],
        ),
        "coding": (
            ["consistent forward pulse", "stable groove", "no abrupt changes"],
            ["warmup", "steady_work", "momentum"],
        ),
        "wind_down": (
            ["low density", "minimal percussion", "soft transitions", "no abrupt changes"],
            ["settle", "unwind", "cooldown"],
        ),
        "creative_flow": (
            ["expressive harmony", "gradual evolution", "no abrupt changes"],
            ["warmup", "creative", "cooldown"],
        ),
        "study": (
            [
                "clean harmonic structure",
                "stable tempo",
                "minimal distraction",
                "no abrupt changes",
            ],
            ["warmup", "steady_work", "cooldown"],
        ),
        "sprint": (
            ["tight rhythmic drive", "consistent forward pulse", "no abrupt changes"],
            ["warmup", "momentum", "drive"],
        ),
        "late_night": (
            ["warm low-end", "muted highs", "soft transitions", "no abrupt changes"],
            ["settle", "nocturnal", "cooldown"],
        ),
        "meditation": (
            ["minimal percussion", "spacious pacing", "long harmonic decay", "no abrupt changes"],
            ["settle", "stillness", "cooldown"],
        ),
        "workout": (
            ["driving rhythmic groove", "punchy transients", "sustained momentum"],
            ["warmup", "drive", "peak"],
        ),
    }


def test_every_preset_offers_ten_distinct_variants():
    for option in PRESET_OPTIONS.values():
        assert len(option.variants) == 10
        assert len(set(option.variants)) == len(option.variants)


def test_preset_variant_pools_are_exact():
    expected_focus_pools = {
        "classic_lofi": (
            PresetVariant(
                "dusty electric-piano figure",
                "soft swung lofi backbeat",
                "round sustained bass",
            ),
            PresetVariant(
                "muted clean-guitar figure with tape wobble",
                "lazy swung drum loop",
                "soft rounded bass",
            ),
            PresetVariant(
                "muffled sampled melody",
                "dusty swung breakbeat",
                "warm rounded bass",
            ),
            PresetVariant(
                "soft music-box melody",
                "hazy swung beat with shuffled hats",
                "mellow round bass",
            ),
            PresetVariant(
                "rainy electric-piano figure",
                "slow swung backbeat",
                "deep soft bass",
            ),
            PresetVariant(
                "warm flute phrase",
                "gentle swung lofi groove",
                "round mellow bass",
            ),
            PresetVariant(
                "taped melodic-hook sample",
                "dusty mid-tempo swing",
                "soft subby bass",
            ),
            PresetVariant(
                "nostalgic bell melody",
                "loose swung drum loop",
                "rounded warm bass",
            ),
            PresetVariant(
                "dreamy synthesizer melody",
                "soft swung beat with vinyl dust",
                "mellow deep bass",
            ),
            PresetVariant(
                "wistful tape-warped piano figure",
                "laid-back swung backbeat",
                "smooth rounded bass",
            ),
        ),
        "neo_soul": (
            PresetVariant(
                "warm Rhodes-style chord figure",
                "pocketed neo-soul groove",
                "mellow melodic bass",
            ),
            PresetVariant(
                "silky clean-guitar chords",
                "laid-back pocket groove",
                "sliding melodic bass",
            ),
            PresetVariant(
                "gospel-tinged organ chords",
                "head-nod pocket groove",
                "deep melodic bass",
            ),
            PresetVariant(
                "velvet Rhodes chords with string swells",
                "smooth mid-tempo pocket groove",
                "round melodic bass",
            ),
            PresetVariant(
                "shimmering electric-piano chords",
                "relaxed swing-pocket groove",
                "warm melodic bass",
            ),
            PresetVariant(
                "lush wah-wah guitar licks",
                "head-bob pocket groove",
                "rolling melodic bass",
            ),
            PresetVariant(
                "mellow Rhodes-and-flute interplay",
                "silky slow-jam groove",
                "soft melodic bass",
            ),
            PresetVariant(
                "warm clavinet licks",
                "bouncy pocket groove",
                "plucky melodic bass",
            ),
            PresetVariant(
                "hazy vibraphone chords",
                "smooth pocket groove with soft brushes",
                "deep warm melodic bass",
            ),
            PresetVariant(
                "soulful sampled-chord stacks",
                "gently swinging pocket groove",
                "mellow round melodic bass",
            ),
        ),
        "ambient_tape": (
            PresetVariant(
                "sparse washed pad motif",
                "minimal soft pulse",
                "long sustained low movement",
            ),
            PresetVariant(
                "hazy field-recording drone",
                "barely-there soft pulse",
                "distant sustained low movement",
            ),
            PresetVariant(
                "gentle music-box motif",
                "weightless slow pulse",
                "soft sustained low movement",
            ),
            PresetVariant(
                "layered tape-warped synth pads",
                "slow breathing pulse",
                "deep sustained drone",
            ),
            PresetVariant(
                "warm analog drone swells",
                "drifting ambient pulse",
                "subsonic sustained movement",
            ),
            PresetVariant(
                "soft choral pad texture",
                "nearly still slow pulse",
                "warm sustained low movement",
            ),
            PresetVariant(
                "filtered rain-washed keys",
                "faint slow pulse",
                "muted sustained low movement",
            ),
            PresetVariant(
                "gauzy choir-and-tape texture",
                "weightless drifting pulse",
                "long deep low movement",
            ),
            PresetVariant(
                "shimmering bell overtones over pads",
                "glacial slow pulse",
                "cavernous sustained movement",
            ),
            PresetVariant(
                "dusty cassette-loop motif",
                "hazy minimal pulse",
                "warm sustained low movement",
            ),
        ),
        "jazz_vinyl": (
            PresetVariant(
                "jazzy electric-piano motif",
                "brushed light swing",
                "warm upright-style movement",
            ),
            PresetVariant(
                "smoky saxophone phrase",
                "brushed mid-tempo swing",
                "walking upright bass movement",
            ),
            PresetVariant(
                "muted jazz-guitar motif",
                "soft brushed swing",
                "warm upright bass movement",
            ),
            PresetVariant(
                "late-night piano motif with lush voicings",
                "relaxed brush swing",
                "round upright movement",
            ),
            PresetVariant(
                "mellow vibraphone motif",
                "soft brush-and-rim swing",
                "walking upright bass movement",
            ),
            PresetVariant(
                "warm muted-trumpet phrase",
                "gentle swung brush pattern",
                "plump upright movement",
            ),
            PresetVariant(
                "soulful organ vamps",
                "lazy brushed swing",
                "deep walking bass movement",
            ),
            PresetVariant(
                "airy flute lead over jazz chords",
                "light brushed swing",
                "supple upright movement",
            ),
            PresetVariant(
                "taped piano-trio refrain",
                "brushed swing with soft ride",
                "warm sustained upright movement",
            ),
            PresetVariant(
                "dusty horn-section stab",
                "medium brushed swing",
                "firm walking upright movement",
            ),
        ),
        "lofi_house": (
            PresetVariant(
                "washed chord-stab loop",
                "soft four-on-the-floor house kick",
                "deep rolling bassline",
            ),
            PresetVariant(
                "dubbed-out chord washes",
                "muffled four-on-the-floor kick",
                "dubby rolling bassline",
            ),
            PresetVariant(
                "warped organ-chord loop",
                "soft four-on-the-floor groove with shuffled hats",
                "bouncing deep bassline",
            ),
            PresetVariant(
                "dusty piano-chord loop",
                "tape-saturated four-on-the-floor kick",
                "warm rolling bassline",
            ),
            PresetVariant(
                "hazy chopped-sample texture",
                "muted thumping house groove",
                "deep pulsing bassline",
            ),
            PresetVariant(
                "filtered synth-string swells",
                "soft four-on-the-floor groove with offbeat hats",
                "smooth rolling bassline",
            ),
            PresetVariant(
                "lo-fi Rhodes-chord loop",
                "gently swinging four-on-the-floor kick",
                "round deep bassline",
            ),
            PresetVariant(
                "tape-warped acid bass hook",
                "muffled pumping house kick",
                "squelchy rolling bassline",
            ),
            PresetVariant(
                "misty pad washes with vinyl crackle",
                "steady soft house kick",
                "subsonic rolling bassline",
            ),
            PresetVariant(
                "glittering toy-piano loop",
                "laid-back four-on-the-floor groove",
                "bouncing warm bassline",
            ),
        ),
        "synthwave": (
            PresetVariant(
                "analog synth arpeggio",
                "gated 80s drum machine",
                "pulsing synth bass",
            ),
            PresetVariant(
                "soaring analog pad theme",
                "steady 80s drum machine with gated snare",
                "smooth sliding synth bass",
            ),
            PresetVariant(
                "bright retro lead-melody arp",
                "crisp 80s drum machine",
                "driving synth bass",
            ),
            PresetVariant(
                "neon synth-brass stabs",
                "punchy gated drum machine",
                "driving octave synth bass",
            ),
            PresetVariant(
                "dreamy synth-bell melody",
                "soft 80s drum machine with gated reverb",
                "gliding synth bass",
            ),
            PresetVariant(
                "chrome analog arp with tape warble",
                "steady mid-tempo gated drums",
                "warm pulsing synth bass",
            ),
            PresetVariant(
                "airy analog pad theme",
                "relaxed 80s drum groove",
                "mellow synth bass",
            ),
            PresetVariant(
                "retro arcade-lead melody",
                "crisp gated drum machine with electronic hats",
                "bouncy synth bass",
            ),
            PresetVariant(
                "widescreen analog-string swells",
                "slow gated drum pulse",
                "deep sliding synth bass",
            ),
            PresetVariant(
                "pulsing sequencer motif",
                "tight 80s drum machine with rimshots",
                "rolling synth bass",
            ),
        ),
        "city_pop": (
            PresetVariant(
                "bright electric-piano lick",
                "light funk groove",
                "bouncy fingered bassline",
            ),
            PresetVariant(
                "mellow electric-piano theme",
                "smooth soft funk groove",
                "gliding fingered bassline",
            ),
            PresetVariant(
                "sparkling synth-key lick with string swells",
                "disco-tinged light funk groove",
                "pumping fingered bassline",
            ),
            PresetVariant(
                "warm saxophone phrase",
                "sleek mid-tempo city groove",
                "round fingered bassline",
            ),
            PresetVariant(
                "glassy Rhodes chords with brass flourishes",
                "upbeat light funk groove",
                "popping fingered bassline",
            ),
            PresetVariant(
                "tropical synth-key theme",
                "breezy soft funk groove",
                "smooth sliding bassline",
            ),
            PresetVariant(
                "airy flute lick over bright chords",
                "sunny light funk groove",
                "bouncy round bassline",
            ),
            PresetVariant(
                "velvety clean-guitar licks with chorus",
                "polished soft funk groove",
                "warm fingered bassline",
            ),
            PresetVariant(
                "shimmering marimba-like synth motif",
                "easygoing light funk groove",
                "nimble fingered bassline",
            ),
            PresetVariant(
                "nostalgic piano-and-strings theme",
                "gentle city-night groove",
                "mellow fingered bassline",
            ),
        ),
        "boom_bap": (
            PresetVariant(
                "sampled melodic chop",
                "dusty boom-bap break with a fat snare",
                "subby round bass",
            ),
            PresetVariant(
                "jazzy sampled horn stab",
                "head-nod boom-bap break",
                "deep round bass",
            ),
            PresetVariant(
                "filtered soul-sample loop",
                "crackling dusty boom-bap break",
                "warm round bass",
            ),
            PresetVariant(
                "chopped soul-sample hook",
                "hard-hitting boom-bap break",
                "thick round bass",
            ),
            PresetVariant(
                "muffled Rhodes sample loop",
                "shuffling boom-bap break",
                "deep rounded bass",
            ),
            PresetVariant(
                "gritty funk-sample riff",
                "punchy boom-bap break with crisp snare",
                "rolling round bass",
            ),
            PresetVariant(
                "melancholy piano-sample loop",
                "slow heavy boom-bap break",
                "sub-heavy round bass",
            ),
            PresetVariant(
                "bright bell-sample melody",
                "tight boom-bap break with swung hats",
                "soft round bass",
            ),
            PresetVariant(
                "wah-wah funk-guitar sample",
                "bouncy boom-bap break",
                "deep melodic round bass",
            ),
            PresetVariant(
                "orchestral soul-sample swell",
                "fat mid-tempo boom-bap break",
                "warm subby bass",
            ),
        ),
        "peaceful_piano": (
            PresetVariant(
                "soft felt-piano figure",
                "sparse gentle pulse",
                "sparse low piano notes",
            ),
            PresetVariant(
                "tender piano-and-strings figure",
                "barely-there gentle pulse",
                "warm low piano notes",
            ),
            PresetVariant(
                "dreamy piano-and-pad figure",
                "weightless gentle pulse",
                "soft low piano notes",
            ),
            PresetVariant(
                "slow lullaby piano motif",
                "almost still gentle pulse",
                "deep soft piano notes",
            ),
            PresetVariant(
                "rain-washed piano figure",
                "faint gentle pulse",
                "muted low piano notes",
            ),
            PresetVariant(
                "hymn-like piano chords",
                "serene slow pulse",
                "warm sustained piano notes",
            ),
            PresetVariant(
                "delicate piano-and-harp figure",
                "weightless slow pulse",
                "soft sustained low notes",
            ),
            PresetVariant(
                "wistful solo piano phrase",
                "spacious gentle pulse",
                "sparse deep piano notes",
            ),
            PresetVariant(
                "music-box-like piano twinkles",
                "hazy gentle pulse",
                "soft low piano notes",
            ),
            PresetVariant(
                "warm piano-with-choir-pad figure",
                "serene nearly still pulse",
                "round low piano notes",
            ),
        ),
    }
    assert {
        value: PRESET_OPTIONS[value].variants for value in expected_focus_pools
    } == expected_focus_pools


def test_club_presets_mark_style_family_and_distinct_variants():
    club_presets = {
        "experimental_bass",
        "deep_dubstep",
        "bass_house",
        "uk_garage",
        "liquid_dnb",
        "melodic_techno",
        "deep_house",
        "afro_house",
        "breakbeat",
        "neurofunk",
        "riddim",
        "jungle",
        "phonk",
        "tech_house",
        "psytrance",
    }
    for value, option in PRESET_OPTIONS.items():
        if value in club_presets:
            assert option.style_family == "club"
        else:
            assert option.style_family == "focus"


def test_every_music_preset_carries_a_tempo_range():
    expected = {
        "classic_lofi": (70, 90),
        "neo_soul": (65, 85),
        "ambient_tape": (60, 80),
        "jazz_vinyl": (65, 85),
        "lofi_house": (110, 125),
        "synthwave": (80, 110),
        "city_pop": (100, 115),
        "boom_bap": (75, 95),
        "peaceful_piano": (60, 75),
        "experimental_bass": (138, 146),
        "deep_dubstep": (138, 144),
        "bass_house": (124, 130),
        "uk_garage": (130, 136),
        "liquid_dnb": (170, 176),
        "melodic_techno": (122, 128),
        "deep_house": (118, 124),
        "afro_house": (118, 124),
        "breakbeat": (126, 136),
        "vaporwave": (68, 92),
        "chillhop": (78, 94),
        "bossa_nova": (95, 118),
        "trip_hop": (72, 92),
        "acoustic_folk": (72, 98),
        "downtempo": (75, 98),
        "dark_ambient": (55, 72),
        "neurofunk": (172, 178),
        "riddim": (140, 146),
        "jungle": (160, 172),
        "phonk": (120, 138),
        "tech_house": (124, 130),
        "psytrance": (136, 144),
    }
    assert {
        value: option.tempo_range for value, option in PRESET_OPTIONS.items()
    } == expected


def test_every_music_preset_names_its_genre_for_the_caption():
    expected = {
        "classic_lofi": "lo-fi hip hop",
        "neo_soul": "neo soul",
        "ambient_tape": "ambient",
        "jazz_vinyl": "jazz, vinyl",
        "lofi_house": "lo-fi house",
        "synthwave": "synthwave",
        "city_pop": "city pop",
        "boom_bap": "boom bap hip hop",
        "peaceful_piano": "peaceful piano",
        "experimental_bass": "dubstep, glitch hop",
        "deep_dubstep": "dubstep, grime",
        "bass_house": "bass house, tech house",
        "uk_garage": "uk garage, 2-step garage",
        "liquid_dnb": "liquid drum and bass, atmospheric dnb",
        "melodic_techno": "melodic techno, progressive techno",
        "deep_house": "deep house, soulful house",
        "afro_house": "afro house, organic house",
        "breakbeat": "breakbeat, nu skool breaks",
        "vaporwave": "vaporwave, slushwave",
        "chillhop": "chillhop, instrumental hip hop",
        "bossa_nova": "bossa nova, brazilian jazz",
        "trip_hop": "trip hop, downtempo breaks",
        "acoustic_folk": "acoustic folk, fingerstyle guitar",
        "downtempo": "downtempo, chillout electronica",
        "dark_ambient": "dark ambient, cinematic drone",
        "neurofunk": "neurofunk, drum and bass",
        "riddim": "riddim dubstep, heavy dubstep",
        "jungle": "jungle, ragga jungle, breakbeat hardcore",
        "phonk": "drift phonk, memphis phonk",
        "tech_house": "tech house, minimal tech house",
        "psytrance": "psytrance, progressive psytrance",
    }
    assert {
        value: option.genre_tags for value, option in PRESET_OPTIONS.items()
    } == expected


def test_vibe_options_expose_exact_values_and_descriptions():
    assert {
        value: option.description for value, option in VIBE_OPTIONS.items()
    } == {
        "auto": "follows preset, energy, and free-form vibe text",
        "warm_nostalgia": "golden-hour tape warmth, fond and unhurried",
        "rainy_melancholy": "overcast window rain, tender minor harmony",
        "midnight_flow": "focused nocturnal groove, sleek and steady",
        "sunlit_calm": "open morning light, airy major warmth",
        "dreamy_drift": "soft floating haze, wide reverbed tails",
        "cozy_hearth": "intimate close-mic room, crackly and safe",
        "neon_drive": "crisp nocturnal pulse, electric retro sheen",
        "bittersweet_dusk": "wistful twilight chords, tender resolve",
        "weightless_cosmos": "vast slow horizon, crystalline ambient expanse",
        "glorpy": "wet liquid FM squelches, rubbery pitch-bent sub",
        "wonky": "off-kilter swung bounce, eccentric pitch-warped stabs",
        "wobbly": "heavy LFO-swept wobble bass, deep half-time weight",
        "froggy": "croaking comb-filter vowel bass, elastic yoinks",
        "stanky": "gritty saturated growls, filthy swaggering pocket",
        "scrunchy": "wavefolded bitcrushed bite, hyper-compressed crunch",
        "sludge": "thick swampy reese bass, syrupy heavy low-mid",
        "bouncy": "elastic sidechained club bass, snappy syncopated lift",
        "bubbly": "playful liquid filter plucks, effervescent groove",
        "donky": "rubbery hollow UKG FM donk bass, skippy 2-step",
        "rolling": "relentless 16th-note galloping club bassline",
        "acidic": "twisting high-resonance 303 acid filter squelches",
        "hypnotic": "trance-inducing cyclical motif, steady locked focus",
        "ethereal": "celestial shimmering pads, weightless airy tails",
        "euphoric": "soaring radiant chord lifts, bright festival glow",
        "lush": "velvety thick layered harmonies, warm stereo bloom",
        "spooky": "eerie nocturnal shadows, haunting minor detuned haze",
        "dusty": "aged vinyl warmth, crunchy crate-dug tape grit",
        "hazy": "soft blurred horizon, nostalgic sun-faded wash",
        "misty": "cool morning fog, delicate damp reverbed keys",
        "tranquil": "still glassy calm, unhurried breath-paced peace",
        "gritty": "analog tape-driven overdrive bass, raw snare crunch",
        "crunchy": "bitcrushed crispy harmonics, snappy saturated drums",
        "crispy": "razor-sharp crisp tops, clinical sub transient snap",
        "tribal": "polyrhythmic bongos and hand drums, rolling sub groove",
        "gnarly": "snarling metallic neuro bass, tearing wavetable growls",
        "filthy": "nasty heavy distorted dubstep growls, neck-snap pocket",
        "chunky": "thick chunky sidechained house bass, weighty stabs",
        "murky": "submerged underwater dub bass, cavernous spring reverb",
    }


def test_vibe_value_enum_matches_vibe_options():
    assert set(VibeValue) == {
        "auto",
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
    assert set(VIBE_OPTIONS) == set(VibeValue)
    for value, option in VIBE_OPTIONS.items():
        assert option.value == value
        assert isinstance(option.value, VibeValue)


def test_session_request_vibe_defaults_and_normalizes():
    from lofi_focus_tui.domain import EnergyLevel, SessionRequest

    request = SessionRequest(
        preset="classic_lofi", duration_minutes=30, energy=EnergyLevel.STEADY
    )
    assert request.vibe == "auto"

    request = SessionRequest(
        preset="classic_lofi", duration_minutes=30, energy=EnergyLevel.STEADY, vibe="NEON_DRIVE"
    )
    assert request.vibe == "neon_drive"


def test_session_request_vibe_rejects_unknown_value():
    from pydantic import ValidationError

    from lofi_focus_tui.domain import EnergyLevel, SessionRequest

    with pytest.raises(ValidationError):
        SessionRequest(
            preset="classic_lofi",
            duration_minutes=30,
            energy=EnergyLevel.STEADY,
            vibe="vaporwave_trance",
        )


def test_session_request_blank_vibe_falls_back_to_auto():
    from lofi_focus_tui.domain import EnergyLevel, SessionRequest

    for blank in (None, "", "   "):
        request = SessionRequest(
            preset="classic_lofi",
            duration_minutes=30,
            energy=EnergyLevel.STEADY,
            vibe=blank,
        )
        assert request.vibe == "auto"


def test_composition_blueprint_vibe_descriptor_defaults():
    from lofi_focus_tui.domain import CompositionBlueprint

    blueprint = CompositionBlueprint(
        session_id="s1",
        seed=42,
        focus="deep_work",
        focus_constraints=["stable tempo"],
        tempo_bpm=85,
        key_center="A Minor",
        harmonic_palette=["i", "iv"],
        motif="m",
        drum_feel="d",
        bass_behavior="b",
        texture_layers=["keys"],
        arrangement_sections=["steady_work"],
        boundary_constraints=["x"],
    )
    assert blueprint.vibe == "auto"
    assert blueprint.vibe_mood == ""
    assert blueprint.vibe_articulation == ""
    assert blueprint.vibe_space == ""
    assert blueprint.vibe_patina == ""


def test_session_plan_defaults_vibe_to_auto():
    from lofi_focus_tui.domain import EnergyLevel, SessionPhase, SessionPlan

    plan = SessionPlan(
        session_id="s1",
        focus="deep_work",
        seed=42,
        preset="classic_lofi",
        duration_minutes=30,
        energy=EnergyLevel.STEADY,
        phases=[SessionPhase.STEADY_WORK],
        tempo_range=(80, 90),
        key_center="A Minor",
        style_traits=[],
        avoid_traits=[],
        focus_constraints=[],
        continuity_requirements=[],
    )
    assert plan.vibe == "auto"


def test_texture_options_expose_exact_values_and_descriptions():
    assert {
        value: option.description for value, option in TEXTURE_OPTIONS.items()
    } == {
        "clean": "clean studio polish",
        "vinyl_crackle": "vinyl crackle",
        "tape_saturation": "tape saturation",
        "warm_analog": "warm analog character",
        "cassette": "soft cassette fuzz",
        "room_air": "gentle room air",
    }


def test_texture_value_enum_matches_texture_options():
    assert set(TextureValue) == {
        "clean",
        "vinyl_crackle",
        "tape_saturation",
        "warm_analog",
        "cassette",
        "room_air",
    }
    assert set(TEXTURE_OPTIONS) == set(TextureValue)
    for value, option in TEXTURE_OPTIONS.items():
        assert option.value == value
        assert isinstance(option.value, TextureValue)
        assert option.caption_phrase


def test_every_preset_declares_a_known_default_texture():
    for option in PRESET_OPTIONS.values():
        assert option.default_texture in TEXTURE_OPTIONS


def test_preset_default_textures_are_exact():
    assert {
        value: option.default_texture for value, option in PRESET_OPTIONS.items()
    } == {
        "classic_lofi": TextureValue.VINYL_CRACKLE,
        "neo_soul": TextureValue.WARM_ANALOG,
        "ambient_tape": TextureValue.TAPE_SATURATION,
        "jazz_vinyl": TextureValue.VINYL_CRACKLE,
        "lofi_house": TextureValue.TAPE_SATURATION,
        "synthwave": TextureValue.CLEAN,
        "city_pop": TextureValue.CLEAN,
        "boom_bap": TextureValue.VINYL_CRACKLE,
        "peaceful_piano": TextureValue.ROOM_AIR,
        "experimental_bass": TextureValue.CLEAN,
        "deep_dubstep": TextureValue.CLEAN,
        "bass_house": TextureValue.CLEAN,
        "uk_garage": TextureValue.CLEAN,
        "liquid_dnb": TextureValue.CLEAN,
        "melodic_techno": TextureValue.CLEAN,
        "deep_house": TextureValue.WARM_ANALOG,
        "afro_house": TextureValue.ROOM_AIR,
        "breakbeat": TextureValue.TAPE_SATURATION,
        "vaporwave": TextureValue.CASSETTE,
        "chillhop": TextureValue.VINYL_CRACKLE,
        "bossa_nova": TextureValue.ROOM_AIR,
        "trip_hop": TextureValue.VINYL_CRACKLE,
        "acoustic_folk": TextureValue.ROOM_AIR,
        "downtempo": TextureValue.WARM_ANALOG,
        "dark_ambient": TextureValue.TAPE_SATURATION,
        "neurofunk": TextureValue.CLEAN,
        "riddim": TextureValue.CLEAN,
        "jungle": TextureValue.TAPE_SATURATION,
        "phonk": TextureValue.CASSETTE,
        "tech_house": TextureValue.CLEAN,
        "psytrance": TextureValue.CLEAN,
    }


def test_session_request_texture_defaults_and_normalizes():
    from lofi_focus_tui.domain import EnergyLevel, SessionRequest

    request = SessionRequest(
        preset="classic_lofi", duration_minutes=30, energy=EnergyLevel.STEADY
    )
    assert request.texture is None
    assert request.keys_choice is None
    assert request.drums_choice is None
    assert request.bass_choice is None

    request = SessionRequest(
        preset="classic_lofi",
        duration_minutes=30,
        energy=EnergyLevel.STEADY,
        texture="vinyl_crackle",
    )
    assert request.texture == "vinyl_crackle"


def test_session_request_texture_rejects_unknown_value():
    from pydantic import ValidationError

    from lofi_focus_tui.domain import EnergyLevel, SessionRequest

    with pytest.raises(ValidationError):
        SessionRequest(
            preset="classic_lofi",
            duration_minutes=30,
            energy=EnergyLevel.STEADY,
            texture="gargle",
        )


def test_session_request_blank_texture_falls_back_to_none():
    from lofi_focus_tui.domain import EnergyLevel, SessionRequest

    for blank in (None, "", "   "):
        request = SessionRequest(
            preset="classic_lofi",
            duration_minutes=30,
            energy=EnergyLevel.STEADY,
            texture=blank,
        )
        assert request.texture is None


def test_session_plan_texture_and_pins_default_to_none():
    from lofi_focus_tui.domain import EnergyLevel, SessionPhase, SessionPlan

    plan = SessionPlan(
        session_id="s1",
        focus="deep_work",
        seed=42,
        preset="classic_lofi",
        duration_minutes=30,
        energy=EnergyLevel.STEADY,
        phases=[SessionPhase.STEADY_WORK],
        tempo_range=(80, 90),
        key_center="A Minor",
        style_traits=[],
        avoid_traits=[],
        focus_constraints=[],
        continuity_requirements=[],
    )
    assert plan.texture is None
    assert plan.keys_choice is None
    assert plan.drums_choice is None
    assert plan.bass_choice is None


def test_composition_blueprint_texture_and_pins_default_to_none():
    from lofi_focus_tui.domain import CompositionBlueprint

    blueprint = CompositionBlueprint(
        session_id="s1",
        seed=42,
        focus="deep_work",
        focus_constraints=["stable tempo"],
        tempo_bpm=85,
        key_center="A Minor",
        harmonic_palette=["i", "iv"],
        motif="m",
        drum_feel="d",
        bass_behavior="b",
        texture_layers=["keys"],
        arrangement_sections=["steady_work"],
        boundary_constraints=["x"],
    )
    assert blueprint.texture is None
    assert blueprint.keys_choice is None
    assert blueprint.drums_choice is None
    assert blueprint.bass_choice is None
