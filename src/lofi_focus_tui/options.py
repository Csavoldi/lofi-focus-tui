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


class StyleValue(StrEnum):
    LOFI_NEO_SOUL = "lofi, neo_soul"
    AMBIENT_TAPE = "ambient, tape"
    RAINY_MELLOW = "rainy, mellow"
    JAZZ_VINYL = "jazz, vinyl"
    VINYL_DUST = "vinyl, dust"
    NEON_RETRO = "neon, retro"
    CLUB_BASS = "club, sub_bass"
    ACID_GLITCH = "acid, glitch"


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
}

ENERGY_OPTIONS = {
    EnergyLevel.LOW: DescribedOption(
        EnergyLevel.LOW,
        "slow and spacious, resting at the soft end of the preset's tempo range",
    ),
    EnergyLevel.STEADY: DescribedOption(
        EnergyLevel.STEADY,
        "the preset's natural tempo, balanced for ordinary focus work",
    ),
    EnergyLevel.HIGH: DescribedOption(
        EnergyLevel.HIGH,
        "livelier end of the preset's tempo range, still non-distracting",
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

LEGACY_FOCUS_VALUES = {value.value for value in FocusValue}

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
