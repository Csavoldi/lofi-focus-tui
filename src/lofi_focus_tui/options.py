from dataclasses import dataclass
from typing import Generic, Literal, TypeVar

try:
    from enum import StrEnum
except ImportError:  # pragma: no cover - compatibility for Python 3.10
    from enum import Enum

    class StrEnum(str, Enum):
        pass

from lofi_focus_tui.domain import EnergyLevel


class TextureValue(StrEnum):
    CLEAN = "clean"
    VINYL_CRACKLE = "vinyl_crackle"
    TAPE_SATURATION = "tape_saturation"
    WARM_ANALOG = "warm_analog"
    CASSETTE = "cassette"
    ROOM_AIR = "room_air"


class FocusValue(StrEnum):
    DEEP_WORK = "deep_work"
    READING = "reading"
    CODING = "coding"
    WIND_DOWN = "wind_down"
    CREATIVE_FLOW = "creative_flow"
    STUDY = "study"
    SPRINT = "sprint"
    LATE_NIGHT = "late_night"
    MEDITATION = "meditation"
    WORKOUT = "workout"


class MusicPresetValue(StrEnum):
    CLASSIC_LOFI = "classic_lofi"
    NEO_SOUL = "neo_soul"
    AMBIENT_TAPE = "ambient_tape"
    JAZZ_VINYL = "jazz_vinyl"
    LOFI_HOUSE = "lofi_house"
    SYNTHWAVE = "synthwave"
    CITY_POP = "city_pop"
    BOOM_BAP = "boom_bap"
    PEACEFUL_PIANO = "peaceful_piano"
    EXPERIMENTAL_BASS = "experimental_bass"
    DEEP_DUBSTEP = "deep_dubstep"
    BASS_HOUSE = "bass_house"
    UK_GARAGE = "uk_garage"
    LIQUID_DNB = "liquid_dnb"
    MELODIC_TECHNO = "melodic_techno"
    DEEP_HOUSE = "deep_house"
    AFRO_HOUSE = "afro_house"
    BREAKBEAT = "breakbeat"
    VAPORWAVE = "vaporwave"
    CHILLHOP = "chillhop"
    BOSSA_NOVA = "bossa_nova"
    TRIP_HOP = "trip_hop"
    ACOUSTIC_FOLK = "acoustic_folk"
    DOWNTEMPO = "downtempo"
    DARK_AMBIENT = "dark_ambient"
    NEUROFUNK = "neurofunk"
    RIDDIM = "riddim"
    JUNGLE = "jungle"
    PHONK = "phonk"
    TECH_HOUSE = "tech_house"
    PSYTRANCE = "psytrance"


class StyleValue(StrEnum):
    LOFI_NEO_SOUL = "lofi, neo_soul"
    AMBIENT_TAPE = "ambient, tape"
    RAINY_MELLOW = "rainy, mellow"
    JAZZ_VINYL = "jazz, vinyl"
    VINYL_DUST = "vinyl, dust"
    NEON_RETRO = "neon, retro"
    CLUB_BASS = "club, sub_bass"
    ACID_GLITCH = "acid, glitch"
    DUB_REVERB = "dub, reverb"
    LIQUID_DNB = "liquid, atmospheric"
    ANALOG_WARMTH = "analog, warmth"
    DARK_WAREHOUSE = "dark, warehouse"
    TROPICAL_GROOVE = "tropical, percussion"
    CINEMATIC_LUSH = "cinematic, lush"
    SOUND_SYSTEM = "soundsystem, heavy"
    RAVE_LASER = "rave, euphoric"
    ORGANIC_WOOD = "organic, acoustic"
    HAZY_DREAM = "hazy, ethereal"


class VibeValue(StrEnum):
    AUTO = "auto"
    WARM_NOSTALGIA = "warm_nostalgia"
    RAINY_MELANCHOLY = "rainy_melancholy"
    MIDNIGHT_FLOW = "midnight_flow"
    SUNLIT_CALM = "sunlit_calm"
    DREAMY_DRIFT = "dreamy_drift"
    COZY_HEARTH = "cozy_hearth"
    NEON_DRIVE = "neon_drive"
    BITTERSWEET_DUSK = "bittersweet_dusk"
    WEIGHTLESS_COSMOS = "weightless_cosmos"
    GLORPY = "glorpy"
    WONKY = "wonky"
    WOBBLY = "wobbly"
    FROGGY = "froggy"
    STANKY = "stanky"
    SCRUNCHY = "scrunchy"
    SLUDGE = "sludge"
    BOUNCY = "bouncy"
    BUBBLY = "bubbly"
    DONKY = "donky"
    ROLLING = "rolling"
    ACIDIC = "acidic"
    HYPNOTIC = "hypnotic"
    ETHEREAL = "ethereal"
    EUPHORIC = "euphoric"
    LUSH = "lush"
    SPOOKY = "spooky"
    DUSTY = "dusty"
    HAZY = "hazy"
    MISTY = "misty"
    TRANQUIL = "tranquil"
    GRITTY = "gritty"
    CRUNCHY = "crunchy"
    CRISPY = "crispy"
    TRIBAL = "tribal"
    GNARLY = "gnarly"
    FILTHY = "filthy"
    CHUNKY = "chunky"
    MURKY = "murky"


@dataclass(frozen=True, slots=True)
class FocusOption:
    value: FocusValue
    description: str
    focus_constraints: list[str]
    arrangement_sections: list[str]


@dataclass(frozen=True, slots=True)
class PresetVariant:
    motif: str
    drum_feel: str
    bass_behavior: str


@dataclass(frozen=True, slots=True)
class PresetOption:
    value: MusicPresetValue
    description: str
    # Genre words the caption leads with; ACE-Step anchors hardest on these,
    # so each preset must name its genre explicitly (e.g. jazz_vinyl says
    # "jazz, vinyl") instead of relying on the generic lo-fi umbrella.
    genre_tags: str
    tempo_range: tuple[int, int]
    variants: tuple[PresetVariant, ...]
    # Texture cycler default: the starting texture when the user opens the
    # texture cycler without picking a value yet.
    default_texture: str = "clean"
    # Production aesthetic family: focus presets use pad-bed/smooth rules;
    # club presets unlock electronic bass/house drops and crisp transients.
    style_family: Literal["focus", "club"] = "focus"


OptionValue = TypeVar("OptionValue")


@dataclass(frozen=True, slots=True)
class DescribedOption(Generic[OptionValue]):
    value: OptionValue
    description: str

@dataclass(frozen=True, slots=True)
class TextureOption:
    value: TextureValue
    description: str
    caption_phrase: str


FOCUS_OPTIONS = {
    FocusValue.DEEP_WORK: FocusOption(
        FocusValue.DEEP_WORK,
        "sustained concentration and low distraction",
        ["minimal variation", "stable tempo", "no abrupt changes"],
        ["warmup", "steady_work", "cooldown"],
    ),
    FocusValue.READING: FocusOption(
        FocusValue.READING,
        "spacious, calm, gentle pulse",
        ["spacious pacing", "light percussion", "no abrupt changes"],
        ["warmup", "reading", "cooldown"],
    ),
    FocusValue.CODING: FocusOption(
        FocusValue.CODING,
        "forward momentum and a steady groove",
        ["consistent forward pulse", "stable groove", "no abrupt changes"],
        ["warmup", "steady_work", "momentum"],
    ),
    FocusValue.WIND_DOWN: FocusOption(
        FocusValue.WIND_DOWN,
        "soft, slow decompression",
        ["low density", "minimal percussion", "soft transitions", "no abrupt changes"],
        ["settle", "unwind", "cooldown"],
    ),
    FocusValue.CREATIVE_FLOW: FocusOption(
        FocusValue.CREATIVE_FLOW,
        "expansive, inspiring, gently evolving ideas",
        ["expressive harmony", "gradual evolution", "no abrupt changes"],
        ["warmup", "creative", "cooldown"],
    ),
    FocusValue.STUDY: FocusOption(
        FocusValue.STUDY,
        "clear, structured, steady retention",
        ["clean harmonic structure", "stable tempo", "minimal distraction", "no abrupt changes"],
        ["warmup", "steady_work", "cooldown"],
    ),
    FocusValue.SPRINT: FocusOption(
        FocusValue.SPRINT,
        "brisk, locked-in, deadline momentum",
        ["tight rhythmic drive", "consistent forward pulse", "no abrupt changes"],
        ["warmup", "momentum", "drive"],
    ),
    FocusValue.LATE_NIGHT: FocusOption(
        FocusValue.LATE_NIGHT,
        "nocturnal, velvety, quiet after-hours focus",
        ["warm low-end", "muted highs", "soft transitions", "no abrupt changes"],
        ["settle", "nocturnal", "cooldown"],
    ),
    FocusValue.MEDITATION: FocusOption(
        FocusValue.MEDITATION,
        "still, breath-paced, near-beatless calm",
        ["minimal percussion", "spacious pacing", "long harmonic decay", "no abrupt changes"],
        ["settle", "stillness", "cooldown"],
    ),
    FocusValue.WORKOUT: FocusOption(
        FocusValue.WORKOUT,
        "high-drive, punchy, relentless physical energy",
        ["driving rhythmic groove", "punchy transients", "sustained momentum"],
        ["warmup", "drive", "peak"],
    ),
}

PRESET_OPTIONS = {
    MusicPresetValue.CLASSIC_LOFI: PresetOption(
        MusicPresetValue.CLASSIC_LOFI,
        "dusty keys, swung drums, round bass",
        "lo-fi hip hop",
        (70, 90),
        (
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
        TextureValue.VINYL_CRACKLE,
    ),
    MusicPresetValue.NEO_SOUL: PresetOption(
        MusicPresetValue.NEO_SOUL,
        "warm chords, pocketed rhythm, mellow bass",
        "neo soul",
        (65, 85),
        (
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
        TextureValue.WARM_ANALOG,
    ),
    MusicPresetValue.AMBIENT_TAPE: PresetOption(
        MusicPresetValue.AMBIENT_TAPE,
        "sparse pulse, wide pads, tape haze",
        "ambient",
        (60, 80),
        (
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
        TextureValue.TAPE_SATURATION,
    ),
    MusicPresetValue.JAZZ_VINYL: PresetOption(
        MusicPresetValue.JAZZ_VINYL,
        "brushed drums, jazz harmony, vinyl texture",
        "jazz, vinyl",
        (65, 85),
        (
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
        TextureValue.VINYL_CRACKLE,
    ),
    MusicPresetValue.LOFI_HOUSE: PresetOption(
        MusicPresetValue.LOFI_HOUSE,
        "washed chord stabs, four-on-the-floor, tape hiss",
        "lo-fi house",
        (110, 125),
        (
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
        TextureValue.TAPE_SATURATION,
    ),
    MusicPresetValue.SYNTHWAVE: PresetOption(
        MusicPresetValue.SYNTHWAVE,
        "analog arps, gated drums, neon nostalgia",
        "synthwave",
        (80, 110),
        (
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
        TextureValue.CLEAN,
    ),
    MusicPresetValue.CITY_POP: PresetOption(
        MusicPresetValue.CITY_POP,
        "funky bass, bright keys, 80s sheen",
        "city pop",
        (100, 115),
        (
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
        TextureValue.CLEAN,
    ),
    MusicPresetValue.BOOM_BAP: PresetOption(
        MusicPresetValue.BOOM_BAP,
        "gritty breaks, sampled chops, vinyl grit",
        "boom bap hip hop",
        (75, 95),
        (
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
        TextureValue.VINYL_CRACKLE,
    ),
    MusicPresetValue.PEACEFUL_PIANO: PresetOption(
        MusicPresetValue.PEACEFUL_PIANO,
        "felt piano, dreamy pads, near-weightless",
        "peaceful piano",
        (60, 75),
        (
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
        TextureValue.ROOM_AIR,
    ),
    MusicPresetValue.EXPERIMENTAL_BASS: PresetOption(
        MusicPresetValue.EXPERIMENTAL_BASS,
        "glorpy squelches, wonky halftime, elastic sub",
        "dubstep, glitch hop",
        (138, 146),
        (
            PresetVariant(
                "wet squelchy FM synth lead",
                "swung half-time glitch drums",
                "rubbery pitch-bent sub bass",
            ),
            PresetVariant(
                "wonky pitch-warped synth stabs",
                "lopsided syncopated halftime beat",
                "elastic modulating FM bass",
            ),
            PresetVariant(
                "croaking comb-filter vowel synths",
                "sparse half-time beat with metallic clanks",
                "talking formant mid-bass",
            ),
            PresetVariant(
                "sci-fi laser glitch fills",
                "snappy crisp halftime break",
                "heavy bouncy sub bass",
            ),
            PresetVariant(
                "liquid formant sweep motif",
                "off-kilter swung percussion loop",
                "squelchy resonant low-pass bass",
            ),
            PresetVariant(
                "swampy alien atmospheric pads",
                "sluggish heavy halftime drums",
                "syrupy detuned reese sub bass",
            ),
            PresetVariant(
                "complextro micro-edit synth chops",
                "tight glitch-hop halftime groove",
                "crunchy wavefolded mid-bass",
            ),
            PresetVariant(
                "rubbery elastic pitch-bend lead",
                "bouncy syncopated halftime drums",
                "wet bubbly filter-swept bass",
            ),
            PresetVariant(
                "distorted neuro-reese texture swells",
                "razor-sharp crisp halftime kit",
                "morphing FM growl bass",
            ),
            PresetVariant(
                "quirky alien synth bleeps",
                "stuttering glitch percussion groove",
                "deep LFO wobble sub bass",
            ),
        ),
        TextureValue.CLEAN,
        "club",
    ),
    MusicPresetValue.DEEP_DUBSTEP: PresetOption(
        MusicPresetValue.DEEP_DUBSTEP,
        "heavy wobble bass, dark sub, half-time snap",
        "dubstep, grime",
        (138, 144),
        (
            PresetVariant(
                "dark atmospheric minor pads",
                "crisp 140 half-time drum pocket",
                "heavy LFO wobble sub bass",
            ),
            PresetVariant(
                "gritty grime square-wave stabs",
                "punchy half-time kick and snappy snare",
                "saturated dirty mid-bass growls",
            ),
            PresetVariant(
                "dubbed-out chord delay echoes",
                "minimal deep 140 percussion",
                "sub-heavy rolling reese bass",
            ),
            PresetVariant(
                "metallic neuro resonance textures",
                "tight crisp snare half-time groove",
                "morphing filtered growl bass",
            ),
            PresetVariant(
                "tense minor string drones",
                "heavy swaggering half-time beat",
                "deep resonant LFO wobble bass",
            ),
            PresetVariant(
                "brooding atmospheric synth risers",
                "raw punchy grime drum pattern",
                "thick distorted sub-bass weight",
            ),
            PresetVariant(
                "distorted FM growl riff",
                "hard-hitting half-time dubstep beat",
                "gritty saturated mid-bass",
            ),
            PresetVariant(
                "hollow wooden percussion knocks",
                "spacious tribal 140 half-time beat",
                "deep dark sub-bass pressure",
            ),
            PresetVariant(
                "industrial cold bell chimes",
                "sparse crisp half-time rimshot beat",
                "swampy low-mid reese bass",
            ),
            PresetVariant(
                "dark brooding synth arpeggio",
                "snappy grime-influenced half-time drums",
                "sweeping low-pass wobble bass",
            ),
        ),
        TextureValue.CLEAN,
        "club",
    ),
    MusicPresetValue.BASS_HOUSE: PresetOption(
        MusicPresetValue.BASS_HOUSE,
        "bouncy sidechain bass, chunky stabs, club kick",
        "bass house, tech house",
        (124, 130),
        (
            PresetVariant(
                "chunky analog synth stabs",
                "tight four-on-the-floor club kick",
                "bouncy elastic syncopated bassline",
            ),
            PresetVariant(
                "squelchy 303 acid hook",
                "driving four-on-the-floor with crisp offbeat hats",
                "rolling 16th-note club bassline",
            ),
            PresetVariant(
                "bright metallic FM chord hits",
                "pumping sidechained house groove",
                "chunky low-mid bassline",
            ),
            PresetVariant(
                "rhythmic FM pluck riff",
                "snappy club drums with shuffling shakers",
                "slappy plucky sub-bass hits",
            ),
            PresetVariant(
                "pitched rhythmic synth chops",
                "energetic four-on-the-floor house kit",
                "heavy sidechained bass groove",
            ),
            PresetVariant(
                "classic rave organ chord stabs",
                "tight punchy tech-house groove",
                "bouncy rubbery club bassline",
            ),
            PresetVariant(
                "warehouse filtered chord hits",
                "hypnotic driving house kick and claps",
                "deep rolling analog bassline",
            ),
            PresetVariant(
                "crisp glitchy lead bleeps",
                "sharp off-beat hi-hats over tight kick",
                "squelchy modulated bass house synth",
            ),
            PresetVariant(
                "brassy detuned synth stabs",
                "muscular four-on-the-floor club beat",
                "fat saturated analog bassline",
            ),
            PresetVariant(
                "minimal tech-house vocal-like synth",
                "clean crisp shuffling club percussion",
                "tight pumping sidechain bass",
            ),
        ),
        TextureValue.CLEAN,
        "club",
    ),
    MusicPresetValue.UK_GARAGE: PresetOption(
        MusicPresetValue.UK_GARAGE,
        "donky FM bass, skippy 2-step, bubbly synths",
        "uk garage, 2-step garage",
        (130, 136),
        (
            PresetVariant(
                "bubbly liquid filter-pluck synths",
                "skippy swung 2-step UK garage drums",
                "rubbery hollow FM donk bass",
            ),
            PresetVariant(
                "chopped M1 organ chord stabs",
                "shuffled 2-step beat with ghost hats",
                "deep warped garage sub-bass",
            ),
            PresetVariant(
                "glassy Rhodes UKG chord stabs",
                "crisp swung 2-step percussion and rimshots",
                "bouncing melodic donk bassline",
            ),
            PresetVariant(
                "sparkly pitched synth chops",
                "energetic skippy 2-step garage groove",
                "warm warped reese bassline",
            ),
            PresetVariant(
                "warm filtered garage chord hits",
                "tight swung 2-step drums with shakers",
                "hollow pitch-drop FM bass",
            ),
            PresetVariant(
                "hollow resonant mallet plucks",
                "bouncy UK garage beat with crisp snare",
                "deep sliding sub bassline",
            ),
            PresetVariant(
                "nocturnal electric-piano stabs",
                "smooth shuffled 2-step drum pocket",
                "plucky rubbery garage bass",
            ),
            PresetVariant(
                "filtered lush pad chops",
                "syncopated 2-step groove with crispy hats",
                "heavy warped UKG sub-bass",
            ),
            PresetVariant(
                "jazzy UKG chord flourishes",
                "light swinging 2-step breakbeat",
                "bubbly liquid bassline",
            ),
            PresetVariant(
                "resonant bright synth chord hits",
                "punchy skippy 2-step house crossover",
                "tight elastic FM donk bass",
            ),
        ),
        TextureValue.CLEAN,
        "club",
    ),
    MusicPresetValue.LIQUID_DNB: PresetOption(
        MusicPresetValue.LIQUID_DNB,
        "rolling 174 bpm breaks, lush pads, deep Reese bass",
        "liquid drum and bass, atmospheric dnb",
        (170, 176),
        (
            PresetVariant(
                "lush atmospheric electric piano chords and sweeping pads",
                "rolling fast liquid drum and bass breakbeat",
                "deep smooth gliding reese bassline",
            ),
            PresetVariant(
                "soaring vocal-chop style synth melodies and airy strings",
                "crisp shuffling amen break with tight punchy kick",
                "warm rolling sub-bass groove",
            ),
            PresetVariant(
                "sparkling arpeggiated glass synth over wide chorus pad",
                "crisp two-step liquid dnb drums with brushed shakers",
                "deep melodic gliding sine sub",
            ),
            PresetVariant(
                "jazzy Rhodes progressions with gentle delay tails",
                "fast flowing drum and bass groove with crisp ghost snares",
                "smooth rounded sub bassline",
            ),
            PresetVariant(
                "dreamy filtered analog polysynth swells",
                "driving tight liquid breakbeat with crisp ride cymbals",
                "sustained warm sub-bass undertone",
            ),
            PresetVariant(
                "emotive felt piano ostinato over atmospheric bed",
                "liquid two-step percussion with light rimshots",
                "deep hypnotic sliding bassline",
            ),
            PresetVariant(
                "shimmering bell plucks and warm stereo synth wash",
                "rolling fast hi-hats over punchy crisp dnb snare",
                "clean warm rolling reese bass",
            ),
            PresetVariant(
                "uplifting euphoric chord stabs and tape-washed pads",
                "tight syncopated drum and bass breakbeat",
                "deep elastic sub-bass movement",
            ),
            PresetVariant(
                "nocturnal minor-key synth leads and ambient textures",
                "flowing intricate liquid jungle drums",
                "smooth chest-filling sine sub bass",
            ),
            PresetVariant(
                "bright crystalline harp-like synth arpeggios",
                "crisp driving drum and bass rhythm",
                "melodic rolling low-pass sub",
            ),
        ),
        TextureValue.CLEAN,
        "club",
    ),
    MusicPresetValue.MELODIC_TECHNO: PresetOption(
        MusicPresetValue.MELODIC_TECHNO,
        "hypnotic arps, cavernous atmosphere, four-on-the-floor",
        "melodic techno, progressive techno",
        (122, 128),
        (
            PresetVariant(
                "hypnotic evolving analog synth arpeggio in minor key",
                "tight punchy four-on-the-floor techno kick and crisp hats",
                "deep driving rolling 16th-note techno bass",
            ),
            PresetVariant(
                "brooding Moog sequence with slow filter resonance sweeps",
                "industrial dark clap with tight mechanical percussion",
                "rumbling sub-bass pulse synced to the kick",
            ),
            PresetVariant(
                "soaring melancholic trance-tinged lead over dark pad",
                "steady warehouse techno beat with crisp offbeat hats",
                "deep hypnotic pulsing bassline",
            ),
            PresetVariant(
                "crystalline FM bell ostinato echoing in cavern reverb",
                "minimal four-on-the-floor kick with woody rim ticks",
                "warm saturated dark sub drone",
            ),
            PresetVariant(
                "wide lush orchestral string-synth swell",
                "relentless tight techno rhythm with shuffled shakers",
                "deep tight off-beat analog bass",
            ),
            PresetVariant(
                "chromatic tension synth motif with subtle stereo pan",
                "crisp dry techno percussion and metallic hi-hats",
                "gnarly dark saw bass undertone",
            ),
            PresetVariant(
                "emotional suspended chord progression opening slowly",
                "driving progressive techno drums with sharp snare snap",
                "clean punchy sub-bass groove",
            ),
            PresetVariant(
                "acidic squelchy 303 counter-melody over dark beds",
                "hard crisp four-on-the-floor club pulse",
                "deep rolling octave techno bass",
            ),
            PresetVariant(
                "airy haunting vocal-like formant pad sweeps",
                "spacious wide techno percussion with gated rides",
                "heavy dark resonant bassline",
            ),
            PresetVariant(
                "plucky cascading modular synth sequence",
                "clean crisp progressive house-techno drums",
                "steady hypnotic sub-bass anchor",
            ),
        ),
        TextureValue.CLEAN,
        "club",
    ),
    MusicPresetValue.DEEP_HOUSE: PresetOption(
        MusicPresetValue.DEEP_HOUSE,
        "warm organ stabs, soulful sub, smooth 120 bpm groove",
        "deep house, soulful house",
        (118, 124),
        (
            PresetVariant(
                "warm filtered M1 organ chord stabs with subtle delay",
                "smooth four-on-the-floor house groove with soft shakers",
                "deep round sub-bass walking smoothly",
            ),
            PresetVariant(
                "lush Rhodes seventh chord progression",
                "shuffled crisp hats with warm clap on 2 and 4",
                "bouncy soulful analog bassline",
            ),
            PresetVariant(
                "nocturnal minor-ninth electric piano chops",
                "laid-back crisp house drums with swinging tambourine",
                "warm subby sine bass groove",
            ),
            PresetVariant(
                "silky tape-warmed jazz pad chords",
                "tight deep house kick and brushed closed hi-hats",
                "classic warm Juno bassline",
            ),
            PresetVariant(
                "hypnotic dubby chord echoes drifting across stereo",
                "relaxed four-on-the-floor club groove with congas",
                "deep rolling rounded sub bass",
            ),
            PresetVariant(
                "bright uplifting house piano chord stabs",
                "snappy crisp rimshot percussion over steady kick",
                "punchy melodic deep house bass",
            ),
            PresetVariant(
                "smoky midnight saxophone-style synth pad",
                "minimal deep house drums with subtle clap reverb",
                "thick velvet low-pass bassline",
            ),
            PresetVariant(
                "dreamy vibraphone sparkles over warm synth bed",
                "bouncy swinging 16th-note house hats",
                "deep groovy octaved sub bass",
            ),
            PresetVariant(
                "soulful clavinet licks and filtered organ beds",
                "tight crisp club kick and shaker pocket",
                "warm walking house bassline",
            ),
            PresetVariant(
                "intimate sunset synth chords with gentle chorus",
                "steady hypnotizing four-on-the-floor beat",
                "round melodic deep house sub",
            ),
        ),
        TextureValue.WARM_ANALOG,
        "club",
    ),
    MusicPresetValue.AFRO_HOUSE: PresetOption(
        MusicPresetValue.AFRO_HOUSE,
        "organic polyrhythms, warm marimba, hypnotic club pulse",
        "afro house, organic house",
        (118, 124),
        (
            PresetVariant(
                "warm wooden marimba ostinato with hypnotic chord beds",
                "polyrhythmic congas, shakers, and four-on-the-floor kick",
                "deep warm rolling organic sub bass",
            ),
            PresetVariant(
                "kalimba plucks weaving through bright ambient pads",
                "intricate talking drums and crisp wooden clave rhythms",
                "round hypnotic pumping bassline",
            ),
            PresetVariant(
                "emotive desert guitar picking with subtle delay",
                "tribal djembe groove layered over deep club kick",
                "steady warm sub-bass pulse",
            ),
            PresetVariant(
                "soaring sunset strings and airy woodwind swells",
                "driving organic shakers and tight syncopated bongos",
                "deep soulful afro-house bassline",
            ),
            PresetVariant(
                "bright thumb-piano arpeggios and warm organ chords",
                "lively polyrhythmic percussion with crisp rim clicks",
                "bouncy low-pass filtered sub groove",
            ),
            PresetVariant(
                "hypnotic minor-key synth chant motif",
                "rolling shaker ensemble over steady deep club thump",
                "thick warm rolling analog bass",
            ),
            PresetVariant(
                "gentle acoustic harp harmonics and lush pad mist",
                "syncopated shekere, toms, and clean four-on-the-floor",
                "deep earthy rounded bassline",
            ),
            PresetVariant(
                "radiant brass-pad swells and melodic Rhodes",
                "energetic afro-latin percussion bed",
                "melodic pumping club sub bass",
            ),
            PresetVariant(
                "warm log-drum harmonic patterns and airy flutes",
                "tight swung percussion with subtle cowbell ticks",
                "deep resonant log-drum style sub",
            ),
            PresetVariant(
                "dreamy sunset electric-piano motifs",
                "flowing organic hand-drum ensemble",
                "warm continuous rolling bassline",
            ),
        ),
        TextureValue.ROOM_AIR,
        "club",
    ),
    MusicPresetValue.BREAKBEAT: PresetOption(
        MusicPresetValue.BREAKBEAT,
        "chopped funk breaks, gritty acid leads, big-beat bass",
        "breakbeat, nu skool breaks",
        (126, 136),
        (
            PresetVariant(
                "squelchy resonant 303 synth riff and edgy stabs",
                "punchy chopped funk breakbeat with crisp snare snap",
                "dirty driving saturated breakbeat bass",
            ),
            PresetVariant(
                "sampled atmospheric string chops and rave piano chords",
                "tight big-beat break with heavy boom kick",
                "heavy elastic acid-sub bassline",
            ),
            PresetVariant(
                "futuristic sci-fi synth arps and metallic textures",
                "fast syncopated nu-skool breaks with ghost snares",
                "thick gritty reese bass groove",
            ),
            PresetVariant(
                "bright euphoric old-school breakbeat pad swells",
                "classic dusty Funky Drummer style breakbeat loop",
                "bouncy punchy sub-bassline",
            ),
            PresetVariant(
                "edgy hoover-style synth lead with tight filter sweeps",
                "aggressive crisp breakbeat drums with crunch",
                "rumbling distorted analog bass",
            ),
            PresetVariant(
                "lush atmospheric ambient breaks chords",
                "rolling tight breakbeat percussion with shakers",
                "deep warm gliding bassline",
            ),
            PresetVariant(
                "chopped vocal-textured pad stabs and delay trails",
                "snappy boom-snap breakbeat with tight hi-hats",
                "heavy subby syncopated bassline",
            ),
            PresetVariant(
                "gritty tape-saturated synth horn hits",
                "driving mid-tempo industrial breakbeat",
                "growling overdriven sub groove",
            ),
            PresetVariant(
                "jazzy Rhodes licks chopped against synth stabs",
                "swung energetic breakbeat with tight rimshots",
                "warm funky slapped-style synth bass",
            ),
            PresetVariant(
                "retro electro vocoder-style pad chords",
                "crisp syncopated electro-breaks drum groove",
                "tight rubbery octave bassline",
            ),
        ),
        TextureValue.TAPE_SATURATION,
        "club",
    ),
    MusicPresetValue.VAPORWAVE: PresetOption(
        MusicPresetValue.VAPORWAVE,
        "slowed 80s synth funk, VHS reverb haze, mall-soft glow",
        "vaporwave, slushwave",
        (68, 92),
        (
            PresetVariant(
                "slowed pitch-warped 80s DX7 electric piano chords",
                "heavy reverb-drenched gated snare drums",
                "lazy detuned slap-style retro synth bass",
            ),
            PresetVariant(
                "dreamy slushwave chorus sax and VHS pad wash",
                "slow hypnotic lo-fi 80s drum machine groove",
                "thick warm cassette-hissed bassline",
            ),
            PresetVariant(
                "nostalgic mall-soft muzak flute synth and lush strings",
                "soft muted retro kick with distant clap echoes",
                "round warm slow-motion funk bass",
            ),
            PresetVariant(
                "sparkling late-night Japanese fusion synth bells",
                "pitched-down dusty 80s linn-drum beat",
                "smooth lazy analog octave bass",
            ),
            PresetVariant(
                "washed cathedral-reverb synth brass swells",
                "sparse slow hypnotic drum machine pulse",
                "warm hazy tape-saturated sub bass",
            ),
            PresetVariant(
                "hypnotic shimmering VHS arpeggios and chorus guitar",
                "slow swung retro boogie drums with subtle hiss",
                "groovy pitched-down synth bassline",
            ),
            PresetVariant(
                "bittersweet 80s ballad keys blurred in tape delay",
                "gentle muffled retro snare with long tail",
                "warm slow sustained analog bass",
            ),
            PresetVariant(
                "pastel crystalline chimes and neon synth horizon",
                "steady slow hypnotic 80s electro beat",
                "deep cozy chorus-washed bass",
            ),
            PresetVariant(
                "eccentric choppy retro commercial jingle loops",
                "dusty cassette-warped drum machine groove",
                "warm bouncy slowed-down bassline",
            ),
            PresetVariant(
                "ambient underwater-filtered 80s synth pads",
                "soft barely-there retro percussion pulse",
                "slow enveloping tape-hiss sub",
            ),
        ),
        TextureValue.CASSETTE,
        "focus",
    ),
    MusicPresetValue.CHILLHOP: PresetOption(
        MusicPresetValue.CHILLHOP,
        "bouncy jazzy beats, crisp snares, uplifting warm keys",
        "chillhop, instrumental hip hop",
        (78, 94),
        (
            PresetVariant(
                "bright warm Rhodes chords with playful electric guitar fills",
                "crisp boom-bap influenced chillhop drums with swing",
                "bouncy round upright jazz bassline",
            ),
            PresetVariant(
                "soulful Wurlitzer licks and muted trumpet harmonies",
                "snappy dusty snare with crisp pocketed hats",
                "warm melodic walking sub bass",
            ),
            PresetVariant(
                "dreamy vibraphone sparkles and warm acoustic piano",
                "head-nodding mid-tempo chillhop groove",
                "clean punchy hip-hop bassline",
            ),
            PresetVariant(
                "cozy Kalimba melodies over warm electric piano chords",
                "laid-back crunchy vinyl breakbeat",
                "smooth deep rounded bass groove",
            ),
            PresetVariant(
                "sunlit acoustic guitar chords and delicate bell plucks",
                "crispy foley-layered chillhop beat with rim clicks",
                "warm steady pocketed bassline",
            ),
            PresetVariant(
                "jazzy minor-ninth synth keys and warm brass swells",
                "bouncy swung hip-hop drums with subtle shakers",
                "groovy gliding electric bass",
            ),
            PresetVariant(
                "mellow flute phrases drifting over cozy tape keys",
                "tight crisp boom-clap chillhop pocket",
                "deep warm sub-bass undertone",
            ),
            PresetVariant(
                "uplifting neo-soul organ chords with gentle chorus",
                "smooth head-bobbing lofi breakbeat",
                "warm round fingerstyle bassline",
            ),
            PresetVariant(
                "crispy acoustic harp plucks and mellow Rhodes tails",
                "dusty tight chillhop groove with brush snare",
                "smooth walking acoustic bass",
            ),
            PresetVariant(
                "rainy window guitar harmonics and soft synth bells",
                "crisp subtle vinyl kick and snappy rim",
                "warm comforting low-pass bass",
            ),
        ),
        TextureValue.VINYL_CRACKLE,
        "focus",
    ),
    MusicPresetValue.BOSSA_NOVA: PresetOption(
        MusicPresetValue.BOSSA_NOVA,
        "nylon acoustic guitar, brushed rhythm, sunny jazz chords",
        "bossa nova, brazilian jazz",
        (95, 118),
        (
            PresetVariant(
                "warm nylon-string acoustic guitar syncopated bossa chords",
                "gentle brushed snare and wooden rim-click clave",
                "smooth melodic upright acoustic bass",
            ),
            PresetVariant(
                "airy jazz flute melody over sunny major-seventh guitar",
                "light cabasa, shaker, and subtle brushed kit",
                "warm walking bossa bassline",
            ),
            PresetVariant(
                "tender acoustic piano voicings with gentle nylon comping",
                "soft samba-influenced brushed percussion groove",
                "round woody acoustic double bass",
            ),
            PresetVariant(
                "smooth vibraphone chords and warm nylon guitar picking",
                "crisp subtle surdo thump and bossa shaker",
                "relaxed melodic upright bass",
            ),
            PresetVariant(
                "golden-hour electric piano with breezy guitar countermelody",
                "intimate light jazz drums with subtle tambourine",
                "warm smooth fretless bassline",
            ),
            PresetVariant(
                "wistful minor-key bossa guitar progression",
                "delicate rimshots and steady soft shaker",
                "deep gentle upright bass pulse",
            ),
            PresetVariant(
                "mellow muted trombone harmonies over nylon strumming",
                "breezy brushed bossa groove",
                "warm resonant acoustic bass",
            ),
            PresetVariant(
                "crystalline acoustic guitar arpeggios and airy Rhodes",
                "gentle tropical shakers and soft tom accents",
                "clean warm walking jazz bass",
            ),
            PresetVariant(
                "classic Rio sunset jazz piano and guitar duo",
                "subtle syncopated bossa nova brush pocket",
                "smooth rounded acoustic low end",
            ),
            PresetVariant(
                "breezy afternoon kalimba-and-nylon acoustic weave",
                "light crisp percussion and soft rim clicks",
                "steady warm upright bass anchor",
            ),
        ),
        TextureValue.ROOM_AIR,
        "focus",
    ),
    MusicPresetValue.TRIP_HOP: PresetOption(
        MusicPresetValue.TRIP_HOP,
        "cinematic Bristol breaks, smoky vinyl strings, moody bass",
        "trip hop, downtempo breaks",
        (72, 92),
        (
            PresetVariant(
                "moody cinematic noir strings and smoky vinyl Rhodes",
                "slow heavy swung dusty Bristol breakbeat",
                "deep brooding upright-and-sub bassline",
            ),
            PresetVariant(
                "haunting reversed piano echoes and dark organ chords",
                "lazy gritty slowed-down vinyl drum break",
                "dark sustained sub-bass rumble",
            ),
            PresetVariant(
                "melancholic muted cello and crackling tape pads",
                "heavy head-nodding downtempo snare snap",
                "warm round smoky fuzz bassline",
            ),
            PresetVariant(
                "noir jazz vibraphone with dub spring-reverb tails",
                "crisp dusty scratched vinyl breakbeat",
                "deep sinister slow dub bass",
            ),
            PresetVariant(
                "ethereal choir-pad swells and moody electric guitar",
                "laid-back dark triphop drums with brushed tails",
                "heavy dark reese sub undertone",
            ),
            PresetVariant(
                "rain-soaked minor-key harp plucks and tape hiss",
                "slow chunky dusty boom-bap triphop beat",
                "deep warm muted upright bass",
            ),
            PresetVariant(
                "hypnotic detuned harpsichord motif in dark hall reverb",
                "gritty lo-fi drum machine layered on breakbeat",
                "brooding analog sub-bassline",
            ),
            PresetVariant(
                "nocturnal bluesy slide guitar with smoky echo",
                "lazy heavy swung snare and dusty kick",
                "deep pulsing dark sub groove",
            ),
            PresetVariant(
                "cinematic brass stabs blurred in analog delay",
                "heavy dark downtempo percussion",
                "thick warm vinyl-crackle bassline",
            ),
            PresetVariant(
                "wistful detuned glass bells over moody string bed",
                "slow shadowy Bristol breakbeat",
                "round deep hypnotic bassline",
            ),
        ),
        TextureValue.VINYL_CRACKLE,
        "focus",
    ),
    MusicPresetValue.ACOUSTIC_FOLK: PresetOption(
        MusicPresetValue.ACOUSTIC_FOLK,
        "fingerpicked guitar, warm wood resonance, gentle organic air",
        "acoustic folk, fingerstyle guitar",
        (72, 98),
        (
            PresetVariant(
                "intimate fingerpicked steel-string acoustic guitar",
                "soft organic brushed percussion and subtle wood tap",
                "warm woody upright acoustic bass",
            ),
            PresetVariant(
                "gentle warm acoustic guitar weave with soft cello drone",
                "barely-there ambient frame drum and light shaker",
                "deep comforting acoustic bass notes",
            ),
            PresetVariant(
                "sunlit capoed folk guitar arpeggios with subtle mandolin",
                "light hand-clapped natural room pulse",
                "clean warm upright bass support",
            ),
            PresetVariant(
                "tender parlor guitar melody with warm upright felt piano",
                "soft brushed snare whisper",
                "round subtle cello-like low notes",
            ),
            PresetVariant(
                "breezy folk acoustic guitar and gentle melodica warmth",
                "relaxed organic tambourine and soft bodhran",
                "warm gentle acoustic bassline",
            ),
            PresetVariant(
                "wistful fingerstyle folk picking with natural room air",
                "minimal soft mallet percussion",
                "deep sustained acoustic upright tone",
            ),
            PresetVariant(
                "morning cabin acoustic guitar duet in open tuning",
                "gentle wooden shaker and muted brush",
                "soft warm acoustic sub pulse",
            ),
            PresetVariant(
                "delicate harp-like acoustic harmonics and warm strings",
                "light steady acoustic folk groove",
                "smooth melodic upright bass",
            ),
            PresetVariant(
                "autumnal fingerpicked nylon-and-steel guitar weave",
                "subtle soft cajon thump and brush",
                "warm intimate acoustic low-end",
            ),
            PresetVariant(
                "peaceful solo acoustic guitar with airy room pad",
                "ultra-minimal soft organic pulse",
                "soft grounding upright bass",
            ),
        ),
        TextureValue.ROOM_AIR,
        "focus",
    ),
    MusicPresetValue.DOWNTEMPO: PresetOption(
        MusicPresetValue.DOWNTEMPO,
        "blissful sunset synths, mid-tempo pocket, dub echoes",
        "downtempo, chillout electronica",
        (75, 98),
        (
            PresetVariant(
                "blissful Balearic synth pads and warm guitar delays",
                "relaxed hypnotic downtempo electronica groove",
                "deep warm liquid analog bassline",
            ),
            PresetVariant(
                "organic handpan ripples over glowing analog pads",
                "crisp mid-tempo electronic beat with shakers",
                "smooth rounded sub-bass warmth",
            ),
            PresetVariant(
                "lush Boards-style detuned analog chords in tape haze",
                "dusty tight downtempo drum loop",
                "warm gliding analog synth bass",
            ),
            PresetVariant(
                "sunset electric piano and shimmering arpeggiated synths",
                "laid-back chillout percussion with wooden clicks",
                "deep elastic dub-inflected bass",
            ),
            PresetVariant(
                "dreamy ambient dub chord echoes drifting wide",
                "steady slow hypnotic electronic beat",
                "round heavy warm sub-bassline",
            ),
            PresetVariant(
                "sparkling crystalline marimba plucks and airy strings",
                "crispy minimal electronic percussion",
                "melodic warm bassline movement",
            ),
            PresetVariant(
                "velvety evening Rhodes and soft modular bleeps",
                "relaxed pocketed downtempo drums",
                "deep smooth continuous sub bed",
            ),
            PresetVariant(
                "warm glowing hardware synth swells and flute motifs",
                "subtle swung brush-and-kick electronica groove",
                "warm resonant analog bassline",
            ),
            PresetVariant(
                "peaceful late-night chillout guitar over ambient wash",
                "spacious echoing rimshot and shaker beat",
                "smooth deep mellow sub groove",
            ),
            PresetVariant(
                "floating harp arpeggios and golden synth chords",
                "gentle steady electronic chill pulse",
                "warm cradling synth bassline",
            ),
        ),
        TextureValue.WARM_ANALOG,
        "focus",
    ),
    MusicPresetValue.DARK_AMBIENT: PresetOption(
        MusicPresetValue.DARK_AMBIENT,
        "cavernous drones, sub-zero textures, vast brooding stillness",
        "dark ambient, cinematic drone",
        (55, 72),
        (
            PresetVariant(
                "cavernous bowed metal drones and slow sub-bass swells",
                "distant echoing ceremonial low tom hits",
                "deep tectonic dark ambient sub drone",
            ),
            PresetVariant(
                "haunting minor tape-loop strings stretched into mist",
                "sparse faint glacial shimmer percussion",
                "ominous rumbling low-frequency drone",
            ),
            PresetVariant(
                "subterranean analog synth wash with icy harmonic overtones",
                "no percussion, pure floating drone tide",
                "deep cavernous resonant sub bed",
            ),
            PresetVariant(
                "distant foghorn brass swells and dark metallic chimes",
                "ultra-sparse slow heartbeat pulse",
                "dark murky sub-bass abyss",
            ),
            PresetVariant(
                "gloomy cathedral organ shadows fading into vast reverb",
                "subtle vinyl-dust crackle in deep silence",
                "heavy slow ominous pipe-organ bass",
            ),
            PresetVariant(
                "eerie detuned glass bowls and ghostly choir breath",
                "occasional distant muffled thunder boom",
                "deep shadowy analog drone",
            ),
            PresetVariant(
                "bleak Nordic synth pads and nocturnal wind textures",
                "minimal slow granular tick pulse",
                "sustained cold sub-bass undertone",
            ),
            PresetVariant(
                "brooding cello harmonics drowned in dark tape delay",
                "slow meditative space with soft chimes",
                "warm dark analog sub-bass swell",
            ),
            PresetVariant(
                "ancient cavern water-drop echoes and dark pad horizon",
                "ultra-light distant metallic rattle",
                "heavy brooding ambient drone",
            ),
            PresetVariant(
                "mysterious noir synth chords suspended in endless dark",
                "gentle slow breathing ambient swell",
                "deep abyssal sub-bass anchor",
            ),
        ),
        TextureValue.TAPE_SATURATION,
        "focus",
    ),
    MusicPresetValue.NEUROFUNK: PresetOption(
        MusicPresetValue.NEUROFUNK,
        "snarling modulated reese, surgical 175 bpm breaks, dark tech",
        "neurofunk, drum and bass",
        (172, 178),
        (
            PresetVariant(
                "snarling heavily modulated sci-fi reese bass sweeps",
                "surgical razor-sharp 175 bpm neurofunk snare and kick",
                "twisting tearing neuro-bassline",
            ),
            PresetVariant(
                "dark cybernetic synth stabs and metallic FM textures",
                "fast relentless double-time techstep dnb drums",
                "gnarly distorted pitch-bent sub-bass",
            ),
            PresetVariant(
                "menacing filtered midrange growls with precision chops",
                "tight clinical punchy drum and bass break",
                "heavy modulated gliding sub groove",
            ),
            PresetVariant(
                "tense dystopian atmospheric pads before heavy bass drop",
                "hyper-tight fast hi-hat patterns and snapping snare",
                "aggressive snarling FM reese bass",
            ),
            PresetVariant(
                "glitchy robotic micro-stabs and dark sonar pings",
                "driving mechanical neurofunk drum battery",
                "crunchy overdriven sub-octave bass",
            ),
            PresetVariant(
                "industrial dark choir hits and razor synth leads",
                "relentless slamming 175 bpm breakbeat",
                "twisting filter-swept neuro bassline",
            ),
            PresetVariant(
                "cold futuristic arps slicing over snarling mid-bass",
                "crisp aggressive neurofunk ghost-snare groove",
                "deep rolling punching sub bass",
            ),
            PresetVariant(
                "metallic scraping sci-fi synth effects and dark atmosphere",
                "high-impact punchy two-step neuro drums",
                "heavy menacing morphing reese bass",
            ),
            PresetVariant(
                "cinematic dark tension riser and crisp synth hits",
                "fast syncopated technical drum and bass beat",
                "filthy modulated low-mid bassline",
            ),
            PresetVariant(
                "sharp laser-like FM synth sweeps and icy pads",
                "tight clinical dnb break with rolling rides",
                "deep snarling neuro sub anchor",
            ),
        ),
        TextureValue.CLEAN,
        "club",
    ),
    MusicPresetValue.RIDDIM: PresetOption(
        MusicPresetValue.RIDDIM,
        "squelchy robotic quarter-note chops, heavy neck-snap halftime",
        "riddim dubstep, heavy dubstep",
        (140, 146),
        (
            PresetVariant(
                "squelchy metallic robotic quarter-note synth chops",
                "heavy slamming halftime 140 bpm dubstep drums",
                "chest-rattling deep sub-bass punch",
            ),
            PresetVariant(
                "froggy comb-filtered square wave bass calls",
                "clap-and-clank metallic snare with crisp hats",
                "heavy bouncing triplet sub groove",
            ),
            PresetVariant(
                "glorpy laser-zapped FM riddim synth bounces",
                "sparse hard-hitting halftime neck-snap pocket",
                "deep rubbery sub-bass weight",
            ),
            PresetVariant(
                "hypnotic repetitive chugging industrial synth riffs",
                "driving crisp ride cymbals over massive snare",
                "clean crushing sine sub-bass",
            ),
            PresetVariant(
                "weird eccentric pitch-bent formant synth yoinks",
                "off-kilter swung riddim halftime beat",
                "filthy heavy distorted sub drops",
            ),
            PresetVariant(
                "choppy trench-style hollow square-wave bass patterns",
                "punchy clean halftime kick and snappy claps",
                "thick low-end sub pressure",
            ),
            PresetVariant(
                "high-tension dark bell intro into robotic bass drops",
                "heavy crisp dubstep drums with tight ghost hits",
                "pulsing modulated riddim bassline",
            ),
            PresetVariant(
                "gritty scrunchy bitcrushed synth call-and-response",
                "slamming club halftime groove",
                "deep resonant sub-bassline",
            ),
            PresetVariant(
                "bubbly metallic alien sound-design stabs",
                "heavy clean 140 bpm dubstep drum pocket",
                "bouncy heavy sub-bass drops",
            ),
            PresetVariant(
                "dark chanting pad over stark robotic rhythm chops",
                "tight minimal dubstep beat with sharp hats",
                "massive earth-shaking sub weight",
            ),
        ),
        TextureValue.CLEAN,
        "club",
    ),
    MusicPresetValue.JUNGLE: PresetOption(
        MusicPresetValue.JUNGLE,
        "chopped Amen breaks, deep 808 subs, dub sirens & ragga chords",
        "jungle, ragga jungle, breakbeat hardcore",
        (160, 172),
        (
            PresetVariant(
                "lush soulful 90s pad chords and dub siren echoes",
                "frantic sliced Amen breakbeat with crisp snare rolls",
                "deep booming warm 808 sub-bassline",
            ),
            PresetVariant(
                "chopped reggae dub stabs with tape spring reverb",
                "rolling classic Think-and-Apache breakbeat chops",
                "heavy earth-shaking dub sub groove",
            ),
            PresetVariant(
                "dreamy ambient atmospheric jungle pad horizon",
                "intricate rapid chopped snare fills and crisp hats",
                "smooth gliding deep 808 bassline",
            ),
            PresetVariant(
                "bright nostalgic 90s rave piano stabs and swells",
                "energetic chopped breakbeat hardcore drums",
                "punchy booming sub-bass melody",
            ),
            PresetVariant(
                "nocturnal jazzy flute licks over sliced breaks",
                "tight tape-warmed Amen break groove",
                "deep rolling reggae-style sub bass",
            ),
            PresetVariant(
                "moody dark warehouse synth chords and vocal whispers",
                "heavy chopped-up ragged breakbeat",
                "massive low-end 808 drop",
            ),
            PresetVariant(
                "warm vintage Rhodes harmonies blurred in dub delay",
                "crisp rolling 165 bpm jungle percussion",
                "bouncy warm dub bassline",
            ),
            PresetVariant(
                "ethereal choir pads soaring above chaotic breaks",
                "rapid pitch-shifted jungle snare rolls",
                "deep sustained chest-thumping sub",
            ),
            PresetVariant(
                "squelchy acidic synth flourishes and tape hiss",
                "raw dusty 90s sampler breakbeat chops",
                "heavy rolling 808 bassline",
            ),
            PresetVariant(
                "sunny nostalgic synth strings with echoing brass hits",
                "uplifting crisp sliced breakbeat",
                "round deep melodic jungle sub",
            ),
        ),
        TextureValue.TAPE_SATURATION,
        "club",
    ),
    MusicPresetValue.PHONK: PresetOption(
        MusicPresetValue.PHONK,
        "808 cowbells, distorted Memphis tape grit, dark bass",
        "drift phonk, memphis phonk",
        (120, 138),
        (
            PresetVariant(
                "metallic 808 cowbell melody and dark eerie tape synths",
                "punchy distorted Memphis phonk kick and snare",
                "blown-out saturated heavy 808 bassline",
            ),
            PresetVariant(
                "sinister minor horror-movie piano motif in tape fuzz",
                "tight crispy hi-hat rolls and snappy clap",
                "gnarly distorted booming 808 glides",
            ),
            PresetVariant(
                "hypnotic dark cowbell ostinato and moody bell chimes",
                "fast aggressive drift-phonk drum groove",
                "heavy chest-rattling overdriven 808",
            ),
            PresetVariant(
                "smoky vintage Memphis soul chop washed in cassette hiss",
                "head-nodding gritty trap-phonk beat",
                "thick warm distorted sub-bassline",
            ),
            PresetVariant(
                "brooding dark brass hits and eerie synth choir",
                "hard crisp cowbell-driven phonk drums",
                "filthy clipped 808 bass drops",
            ),
            PresetVariant(
                "retro VHS horror synth arps and dark chimes",
                "driving four-floor house-phonk crossover beat",
                "heavy pulsing distorted 808 sub",
            ),
            PresetVariant(
                "gritty dark electric guitar riff sampled on tape",
                "punchy snappy snare with triplet hi-hats",
                "raw saturated 808 bassline",
            ),
            PresetVariant(
                "menacing nocturnal organ chords with cassette wobble",
                "slamming crisp Memphis drum machine groove",
                "deep muddy overdriven sub",
            ),
            PresetVariant(
                "bright sharp lead cowbell hook over dark pads",
                "relentless tight drift-phonk percussion",
                "punchy distorted 808 glide bass",
            ),
            PresetVariant(
                "eerie detuned music-box notes in dark distortion",
                "heavy laid-back lo-fi phonk drums",
                "thick fuzzy 808 bass undertone",
            ),
        ),
        TextureValue.CASSETTE,
        "club",
    ),
    MusicPresetValue.TECH_HOUSE: PresetOption(
        MusicPresetValue.TECH_HOUSE,
        "tight club kick, rolling sub groove, minimal vocal-chop feel",
        "tech house, minimal tech house",
        (124, 130),
        (
            PresetVariant(
                "minimal hypnotic percussive synth stabs and bleeps",
                "tight punchy tech-house kick and crisp offbeat hats",
                "rolling syncopated warm club bassline",
            ),
            PresetVariant(
                "groovy Latin-inflected synth brass hits and shakers",
                "crisp driving club clap with rolling rimshots",
                "bouncy rubbery sub-bass groove",
            ),
            PresetVariant(
                "quirky chopped robotic synth plucks and FX risers",
                "clean tight four-on-the-floor tech drums",
                "heavy tight pocketed tech-house bass",
            ),
            PresetVariant(
                "acidic squelchy filter-swept resonance line",
                "crisp shuffling shakers and punchy club kick",
                "deep rolling 16th-note club bass",
            ),
            PresetVariant(
                "dark moody minimal organ chord ticks with delay",
                "relentless hypnotic minimal club groove",
                "thick low-pass filtered bassline",
            ),
            PresetVariant(
                "bright chunky house stab hooks and laser zaps",
                "energetic snapping club snare and tight hats",
                "groovy driving octave bassline",
            ),
            PresetVariant(
                "playful marimba-like wooden synth taps",
                "tight swung percussion with crisp tambourine",
                "warm elastic rolling sub-bass",
            ),
            PresetVariant(
                "warehouse siren swells and gritty industrial ticks",
                "heavy slamming clean club kick and crisp claps",
                "deep hypnotic tech-house bassline",
            ),
            PresetVariant(
                "funky filtered disco-chord slices over minimal drums",
                "bouncy crisp 126 bpm club pocket",
                "punchy melodic tech-house sub",
            ),
            PresetVariant(
                "clean crystalline FM bell stabs in tight stereo",
                "steady driving tech-house percussion",
                "deep tightly compressed bass anchor",
            ),
        ),
        TextureValue.CLEAN,
        "club",
    ),
    MusicPresetValue.PSYTRANCE: PresetOption(
        MusicPresetValue.PSYTRANCE,
        "galloping 16th-note KBBB bass, squelchy FM zaps, hypnotic drive",
        "psytrance, progressive psytrance",
        (136, 144),
        (
            PresetVariant(
                "squelchy psychedelic FM synth zaps and liquid sweeps",
                "tight punchy four-on-the-floor psytrance kick and crisp hats",
                "relentless galloping 16th-note rolling psy bass",
            ),
            PresetVariant(
                "hypnotic acidic 303 spiral melody panning wide",
                "driving progressive psytrance drums with sharp claps",
                "tight rolling KBBB octave bassline",
            ),
            PresetVariant(
                "euphoric cosmic soaring synth pads and crystalline arps",
                "crisp fast 140 bpm four-on-the-floor groove",
                "punchy clean galloping sub bass",
            ),
            PresetVariant(
                "weird extraterrestrial formant filter squelches and FX",
                "tight metallic hats and tribal tom fills",
                "deep hypnotic psychedelic rolling bass",
            ),
            PresetVariant(
                "mystical eastern scale synth lead over lush drone",
                "driving crisp progressive psytrance percussion",
                "steady relentless 16th-note sub groove",
            ),
            PresetVariant(
                "glitchy granular sci-fi micro-arps and laser chirps",
                "relentless surgical four-on-the-floor kick",
                "clean bouncing rolling bassline",
            ),
            PresetVariant(
                "deep nocturnal forest-psy organic squelches and clicks",
                "crisp swirling percussion with gated hats",
                "dark rolling driving sub-bassline",
            ),
            PresetVariant(
                "bright trance-style uplifting chord gates and sweeps",
                "energetic festival progressive psytrance drums",
                "full-bodied galloping club bass",
            ),
            PresetVariant(
                "cascading polyrhythmic modular arpeggio sequence",
                "tight crisp offbeat hi-hats over hard kick",
                "precise driving rolling psy bass",
            ),
            PresetVariant(
                "shimmering cosmic ambient intro rising into acid drive",
                "steady hypnotic 138 bpm trance groove",
                "tight continuous rolling bassline",
            ),
        ),
        TextureValue.CLEAN,
        "club",
    ),
}

ENERGY_OPTIONS = {
    EnergyLevel.AMBIENT: DescribedOption(
        EnergyLevel.AMBIENT,
        "ultra-slow and weightless, floating below the preset's floor",
    ),
    EnergyLevel.LOW: DescribedOption(
        EnergyLevel.LOW,
        "slow and spacious, resting at the soft end of the preset's tempo range",
    ),
    EnergyLevel.CHILL: DescribedOption(
        EnergyLevel.CHILL,
        "gentle cushioned pace, softer than steady without losing groove",
    ),
    EnergyLevel.STEADY: DescribedOption(
        EnergyLevel.STEADY,
        "the preset's natural tempo, balanced for ordinary focus work",
    ),
    EnergyLevel.HIGH: DescribedOption(
        EnergyLevel.HIGH,
        "livelier end of the preset's tempo range, still non-distracting",
    ),
    EnergyLevel.PEAK: DescribedOption(
        EnergyLevel.PEAK,
        "maximum forward drive, pushing past the top of the tempo range",
    ),
}

STYLE_OPTIONS = {
    StyleValue.LOFI_NEO_SOUL: DescribedOption(
        StyleValue.LOFI_NEO_SOUL,
        "warm, dusty, chord-forward texture",
    ),
    StyleValue.AMBIENT_TAPE: DescribedOption(
        StyleValue.AMBIENT_TAPE,
        "spacious, hazy, slowly moving texture",
    ),
    StyleValue.RAINY_MELLOW: DescribedOption(
        StyleValue.RAINY_MELLOW,
        "rainy-day atmosphere, soft and subdued",
    ),
    StyleValue.JAZZ_VINYL: DescribedOption(
        StyleValue.JAZZ_VINYL,
        "brushed, tactile, lightly swinging texture",
    ),
    StyleValue.VINYL_DUST: DescribedOption(
        StyleValue.VINYL_DUST,
        "crackly, gritty beattape texture",
    ),
    StyleValue.NEON_RETRO: DescribedOption(
        StyleValue.NEON_RETRO,
        "bright 80s sheen, nostalgic glow",
    ),
    StyleValue.CLUB_BASS: DescribedOption(
        StyleValue.CLUB_BASS,
        "punchy club mix, deep sub headroom",
    ),
    StyleValue.ACID_GLITCH: DescribedOption(
        StyleValue.ACID_GLITCH,
        "squelchy filter sweeps, glitchy percussion",
    ),
    StyleValue.DUB_REVERB: DescribedOption(
        StyleValue.DUB_REVERB,
        "deep spring-reverb echoes, spacious dub delay",
    ),
    StyleValue.LIQUID_DNB: DescribedOption(
        StyleValue.LIQUID_DNB,
        "lush rolling pads, liquid drum-and-bass sheen",
    ),
    StyleValue.ANALOG_WARMTH: DescribedOption(
        StyleValue.ANALOG_WARMTH,
        "saturated hardware synths, round vintage low-end",
    ),
    StyleValue.DARK_WAREHOUSE: DescribedOption(
        StyleValue.DARK_WAREHOUSE,
        "cavernous concrete reverb, brooding industrial pulse",
    ),
    StyleValue.TROPICAL_GROOVE: DescribedOption(
        StyleValue.TROPICAL_GROOVE,
        "sun-drenched shakers, organic polyrhythmic sway",
    ),
    StyleValue.CINEMATIC_LUSH: DescribedOption(
        StyleValue.CINEMATIC_LUSH,
        "widescreen strings, sweeping atmospheric swells",
    ),
    StyleValue.SOUND_SYSTEM: DescribedOption(
        StyleValue.SOUND_SYSTEM,
        "chest-rattling sub weight, raw warehouse pressure",
    ),
    StyleValue.RAVE_LASER: DescribedOption(
        StyleValue.RAVE_LASER,
        "bright trance stabs, soaring festival energy",
    ),
    StyleValue.ORGANIC_WOOD: DescribedOption(
        StyleValue.ORGANIC_WOOD,
        "close-mic wood resonance, natural room breath",
    ),
    StyleValue.HAZY_DREAM: DescribedOption(
        StyleValue.HAZY_DREAM,
        "washed shoegaze blur, shimmering soft tails",
    ),
}

VIBE_OPTIONS = {
    VibeValue.AUTO: DescribedOption(
        VibeValue.AUTO,
        "follows preset, energy, and free-form vibe text",
    ),
    VibeValue.WARM_NOSTALGIA: DescribedOption(
        VibeValue.WARM_NOSTALGIA,
        "golden-hour tape warmth, fond and unhurried",
    ),
    VibeValue.RAINY_MELANCHOLY: DescribedOption(
        VibeValue.RAINY_MELANCHOLY,
        "overcast window rain, tender minor harmony",
    ),
    VibeValue.MIDNIGHT_FLOW: DescribedOption(
        VibeValue.MIDNIGHT_FLOW,
        "focused nocturnal groove, sleek and steady",
    ),
    VibeValue.SUNLIT_CALM: DescribedOption(
        VibeValue.SUNLIT_CALM,
        "open morning light, airy major warmth",
    ),
    VibeValue.DREAMY_DRIFT: DescribedOption(
        VibeValue.DREAMY_DRIFT,
        "soft floating haze, wide reverbed tails",
    ),
    VibeValue.COZY_HEARTH: DescribedOption(
        VibeValue.COZY_HEARTH,
        "intimate close-mic room, crackly and safe",
    ),
    VibeValue.NEON_DRIVE: DescribedOption(
        VibeValue.NEON_DRIVE,
        "crisp nocturnal pulse, electric retro sheen",
    ),
    VibeValue.BITTERSWEET_DUSK: DescribedOption(
        VibeValue.BITTERSWEET_DUSK,
        "wistful twilight chords, tender resolve",
    ),
    VibeValue.WEIGHTLESS_COSMOS: DescribedOption(
        VibeValue.WEIGHTLESS_COSMOS,
        "vast slow horizon, crystalline ambient expanse",
    ),
    VibeValue.GLORPY: DescribedOption(
        VibeValue.GLORPY,
        "wet liquid FM squelches, rubbery pitch-bent sub",
    ),
    VibeValue.WONKY: DescribedOption(
        VibeValue.WONKY,
        "off-kilter swung bounce, eccentric pitch-warped stabs",
    ),
    VibeValue.WOBBLY: DescribedOption(
        VibeValue.WOBBLY,
        "heavy LFO-swept wobble bass, deep half-time weight",
    ),
    VibeValue.FROGGY: DescribedOption(
        VibeValue.FROGGY,
        "croaking comb-filter vowel bass, elastic yoinks",
    ),
    VibeValue.STANKY: DescribedOption(
        VibeValue.STANKY,
        "gritty saturated growls, filthy swaggering pocket",
    ),
    VibeValue.SCRUNCHY: DescribedOption(
        VibeValue.SCRUNCHY,
        "wavefolded bitcrushed bite, hyper-compressed crunch",
    ),
    VibeValue.SLUDGE: DescribedOption(
        VibeValue.SLUDGE,
        "thick swampy reese bass, syrupy heavy low-mid",
    ),
    VibeValue.BOUNCY: DescribedOption(
        VibeValue.BOUNCY,
        "elastic sidechained club bass, snappy syncopated lift",
    ),
    VibeValue.BUBBLY: DescribedOption(
        VibeValue.BUBBLY,
        "playful liquid filter plucks, effervescent groove",
    ),
    VibeValue.DONKY: DescribedOption(
        VibeValue.DONKY,
        "rubbery hollow UKG FM donk bass, skippy 2-step",
    ),
    VibeValue.ROLLING: DescribedOption(
        VibeValue.ROLLING,
        "relentless 16th-note galloping club bassline",
    ),
    VibeValue.ACIDIC: DescribedOption(
        VibeValue.ACIDIC,
        "twisting high-resonance 303 acid filter squelches",
    ),
    VibeValue.HYPNOTIC: DescribedOption(
        VibeValue.HYPNOTIC,
        "trance-inducing cyclical motif, steady locked focus",
    ),
    VibeValue.ETHEREAL: DescribedOption(
        VibeValue.ETHEREAL,
        "celestial shimmering pads, weightless airy tails",
    ),
    VibeValue.EUPHORIC: DescribedOption(
        VibeValue.EUPHORIC,
        "soaring radiant chord lifts, bright festival glow",
    ),
    VibeValue.LUSH: DescribedOption(
        VibeValue.LUSH,
        "velvety thick layered harmonies, warm stereo bloom",
    ),
    VibeValue.SPOOKY: DescribedOption(
        VibeValue.SPOOKY,
        "eerie nocturnal shadows, haunting minor detuned haze",
    ),
    VibeValue.DUSTY: DescribedOption(
        VibeValue.DUSTY,
        "aged vinyl warmth, crunchy crate-dug tape grit",
    ),
    VibeValue.HAZY: DescribedOption(
        VibeValue.HAZY,
        "soft blurred horizon, nostalgic sun-faded wash",
    ),
    VibeValue.MISTY: DescribedOption(
        VibeValue.MISTY,
        "cool morning fog, delicate damp reverbed keys",
    ),
    VibeValue.TRANQUIL: DescribedOption(
        VibeValue.TRANQUIL,
        "still glassy calm, unhurried breath-paced peace",
    ),
    VibeValue.GRITTY: DescribedOption(
        VibeValue.GRITTY,
        "analog tape-driven overdrive bass, raw snare crunch",
    ),
    VibeValue.CRUNCHY: DescribedOption(
        VibeValue.CRUNCHY,
        "bitcrushed crispy harmonics, snappy saturated drums",
    ),
    VibeValue.CRISPY: DescribedOption(
        VibeValue.CRISPY,
        "razor-sharp crisp tops, clinical sub transient snap",
    ),
    VibeValue.TRIBAL: DescribedOption(
        VibeValue.TRIBAL,
        "polyrhythmic bongos and hand drums, rolling sub groove",
    ),
    VibeValue.GNARLY: DescribedOption(
        VibeValue.GNARLY,
        "snarling metallic neuro bass, tearing wavetable growls",
    ),
    VibeValue.FILTHY: DescribedOption(
        VibeValue.FILTHY,
        "nasty heavy distorted dubstep growls, neck-snap pocket",
    ),
    VibeValue.CHUNKY: DescribedOption(
        VibeValue.CHUNKY,
        "thick chunky sidechained house bass, weighty stabs",
    ),
    VibeValue.MURKY: DescribedOption(
        VibeValue.MURKY,
        "submerged underwater dub bass, cavernous spring reverb",
    ),
}

TEXTURE_OPTIONS = {
    TextureValue.CLEAN: TextureOption(
        TextureValue.CLEAN,
        "clean studio polish",
        "clean studio clarity",
    ),
    TextureValue.VINYL_CRACKLE: TextureOption(
        TextureValue.VINYL_CRACKLE,
        "vinyl crackle",
        "vinyl crackle",
    ),
    TextureValue.TAPE_SATURATION: TextureOption(
        TextureValue.TAPE_SATURATION,
        "tape saturation",
        "tape saturation",
    ),
    TextureValue.WARM_ANALOG: TextureOption(
        TextureValue.WARM_ANALOG,
        "warm analog character",
        "warm analog character",
    ),
    TextureValue.CASSETTE: TextureOption(
        TextureValue.CASSETTE,
        "soft cassette fuzz",
        "soft cassette fuzz",
    ),
    TextureValue.ROOM_AIR: TextureOption(
        TextureValue.ROOM_AIR,
        "gentle room air",
        "gentle room air",
    ),
}

LEGACY_FOCUS_VALUES = {
    FocusValue.DEEP_WORK.value,
    FocusValue.READING.value,
    FocusValue.CODING.value,
    FocusValue.WIND_DOWN.value,
}

__all__ = [
    "DescribedOption",
    "ENERGY_OPTIONS",
    "EnergyLevel",
    "FOCUS_OPTIONS",
    "FocusOption",
    "FocusValue",
    "LEGACY_FOCUS_VALUES",
    "PRESET_OPTIONS",
    "PresetOption",
    "PresetVariant",
    "MusicPresetValue",
    "STYLE_OPTIONS",
    "StyleValue",
    "TEXTURE_OPTIONS",
    "TextureOption",
    "TextureValue",
    "VIBE_OPTIONS",
    "VibeValue",
]
