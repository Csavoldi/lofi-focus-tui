# Usage

## Install

```bash
python -m pip install -e ".[dev]"
```

Add optional playback support when you want local audio output through `sounddevice`:

```bash
python -m pip install -e ".[playback]"
```

If you want to run the Rust Ratatui interface (`lofi-ui`), build it from `ratatui-ui`:

```bash
cd ratatui-ui
cargo build
```

## Start the app

### Ratatui frontend (`lofi-ui` and `lofi-serve`)

Start the control daemon, then connect `lofi-ui`:

```bash
.venv/bin/lofi-serve --host 127.0.0.1 --port 8791 &
ratatui-ui/target/debug/lofi-ui --url http://127.0.0.1:8791 --no-spawn
```

To let `lofi-ui` spawn and manage the daemon for you, set `LOFI_SERVE_CMD=$PWD/.venv/bin/lofi-serve` and run `ratatui-ui/target/debug/lofi-ui`. For an offline run, set `LOFI_BACKEND=mock` when starting `lofi-serve`.

### Textual frontend (`lofi`)

To run the single-process Python TUI against a separate ACE-Step HTTP service (see [`docs/ace-step.md`](ace-step.md)):

```bash
lofi
```

For mock mode without ACE-Step:

```bash
LOFI_BACKEND=mock lofi
```

Port `8001` belongs only to the external ACE-Step service. When running `lofi`, no Lofi HTTP server is started; when running `lofi-ui`, `lofi-serve` defaults to port `8791`.

## Session controls

The TUI starts with a `deep_work` / `classic_lofi` session. Select your options with keys or mouse clicks, then press `s` to generate.

Shared keys across both frontends:

```text
1       cycle focus mode
p       cycle music preset
2       cycle duration (5, 25, 30, 45, 60, or 90 minutes)
3       cycle energy level
4       cycle style tags
5       cycle vibe
i       edit the free-form prompt
v       toggle instrumental or vocal mode
t       cycle built-in themes and skins
s       start a session (queues next take if one is already playing)
space   pause or resume
x       stop playback
r       refresh status and history
[ / ]   lower or raise volume by 10%
, / .   rewind or seek forward 10 seconds
0       restart the current track without regenerating
n       play the queued next track once generation finishes
l       toggle gapless loop playback
f       star or unstar the active session
e       open the export dialog
o       play a saved session from history without regenerating
y       rerun a saved session at another duration
h       open the option and control guide
Escape  close modal, collapse full-stage visualizer, or cancel prompt edit
q       quit
```

Additional controls in `lofi-ui`:

```text
6       cycle mastering profile
c       cancel an in-flight background generation
g       extend a saved clip to a longer duration using reference audio
w       cycle visualizer mode (spectrum, scope, vu, mirror, off)
W       toggle full-stage visualizer panel
k       open the Winamp skins browser and Museum search
C       toggle classic transport chrome
```

Additional controls in the Python Textual `lofi` TUI:

```text
6       cycle keys motif pin (auto or active preset variant)
7       cycle drums feel pin
8       cycle bass behavior pin
9       cycle production texture
```

In `lofi-ui`, mouse clicks and scroll wheels cycle settings, scrub the progress bar, adjust volume, play recent tracks, cycle visualizer modes (left click advances, right click steps back), and trigger classic transport buttons. Pressing `h` opens the option guide; selection and playback keys stay disabled while any modal is open, and `Escape` closes it.

## Background queue, reruns, and extending clips

If you press `s` while music is already playing, the new session generates in the background and queues itself without interrupting playback. The header shows `+next` once the new audio is ready. Press `n` to switch to it, or `c` (`lofi-ui`) to cancel generation and clear the queue.

Press `o` to load any recent session straight from disk. Press `y` to rerun a past session at a longer duration using the same settings and a fresh seed. In `lofi-ui`, press `g` to extend a past session: pick a duration longer than the original clip and ACE-Step receives the saved WAV as reference audio so the longer render continues the same theme.

## Visualizer and Winamp skins

In `lofi-ui`, press `w` to switch between five visualizer renderers:

- `spectrum` draws multi-row frequency bars across skin gradient stops with falling peak caps.
- `scope` plots high-resolution Braille traces, adding a second color overlay when stereo channels diverge.
- `vu` renders left and right RMS meters with peak-hold markers above a `-1` to `+1` phase correlation bar.
- `mirror` reflects spectrum bars outward symmetrically from the center row.
- `off` displays a muted placeholder and pauses `/meter` HTTP polling.

Press `W` to expand the visualizer across the middle stage (`Esc` returns to the session and recent panels). Press `k` to list built-in themes (`city_pop`, `neon_tokyo`, `vhs`, `sakura`, `midnight`, `cassette`, `arcade`, `rain`, `lavender_mist`, `slate_amber`), import a local `.wsz` file, or search and install skins from the Winamp Skin Museum. Classic transport chrome toggles automatically for imported `.wsz` skins and can be toggled any time with `C`.

## Option meanings

### Focus modes

```text
deep_work:     sustained concentration and low distraction
reading:       spacious, calm, gentle pulse
coding:        forward momentum and a steady groove
wind_down:     soft, slow decompression
creative_flow: expansive, inspiring, gently evolving ideas
study:         clear, structured, steady retention
sprint:        brisk, locked-in, deadline momentum
late_night:    nocturnal, velvety, quiet after-hours focus
meditation:    still, breath-paced, near-beatless calm
workout:       high-drive, punchy, relentless physical energy
```

### Music presets

```text
classic_lofi (70-90 BPM, focus):     dusty keys, swung drums, round bass
neo_soul (65-85 BPM, focus):         warm chords, pocketed rhythm, mellow bass
ambient_tape (60-80 BPM, focus):     sparse pulse, wide pads, tape haze
jazz_vinyl (65-85 BPM, focus):       brushed drums, jazz harmony, vinyl texture
lofi_house (110-125 BPM, focus):     washed chord stabs, four-on-the-floor, tape hiss
synthwave (80-110 BPM, focus):       analog arps, gated drums, neon nostalgia
city_pop (100-115 BPM, focus):       funky bass, bright keys, 80s sheen
boom_bap (75-95 BPM, focus):         gritty breaks, sampled chops, vinyl grit
peaceful_piano (60-75 BPM, focus):   felt piano, dreamy pads, near-weightless
vaporwave (68-92 BPM, focus):        slowed 80s synth funk, VHS reverb haze, mall-soft glow
chillhop (78-94 BPM, focus):         bouncy jazzy beats, crisp snares, uplifting warm keys
bossa_nova (95-118 BPM, focus):      nylon acoustic guitar, brushed rhythm, sunny jazz chords
trip_hop (72-92 BPM, focus):         cinematic Bristol breaks, smoky vinyl strings, moody bass
acoustic_folk (72-98 BPM, focus):    fingerpicked guitar, warm wood resonance, gentle organic air
downtempo (75-98 BPM, focus):        blissful sunset synths, mid-tempo pocket, dub echoes
dark_ambient (55-72 BPM, focus):     cavernous drones, sub-zero textures, vast brooding stillness
experimental_bass (138-146, club):   glorpy squelches, wonky halftime, elastic sub
deep_dubstep (138-144 BPM, club):    heavy wobble bass, dark sub, half-time snap
bass_house (124-130 BPM, club):      bouncy sidechain bass, chunky stabs, club kick
uk_garage (130-136 BPM, club):       donky FM bass, skippy 2-step, bubbly synths
liquid_dnb (170-176 BPM, club):      rolling 174 bpm breaks, lush pads, deep Reese bass
melodic_techno (122-128 BPM, club):  hypnotic arps, cavernous atmosphere, four-on-the-floor
deep_house (118-124 BPM, club):      warm organ stabs, soulful sub, smooth 120 bpm groove
afro_house (118-124 BPM, club):      organic polyrhythms, warm marimba, hypnotic club pulse
breakbeat (126-136 BPM, club):       chopped funk breaks, gritty acid leads, big-beat bass
neurofunk (172-178 BPM, club):       snarling modulated reese, surgical 175 bpm breaks, dark tech
riddim (140-146 BPM, club):          squelchy robotic quarter-note chops, heavy neck-snap halftime
jungle (160-172 BPM, club):          chopped Amen breaks, deep 808 subs, dub sirens & ragga chords
phonk (120-138 BPM, club):           808 cowbells, distorted Memphis tape grit, dark bass
tech_house (124-130 BPM, club):      tight club kick, rolling sub groove, minimal vocal-chop feel
psytrance (136-144 BPM, club):       galloping 16th-note KBBB bass, squelchy FM zaps, hypnotic drive
```

Each preset carries its own tempo range and ten prompt variations with different lead motifs, drum feels, and basslines. The session seed picks one variation, so repeating a seed reproduces the same orchestration across chunks. Focus presets apply gentle-transient continuity rules, while club presets permit punchy transients and drops.

### Energy levels

```text
ambient: ultra-slow and weightless, floating below the preset's floor
low:     slow and spacious, resting at the soft end of the preset's tempo range
chill:   gentle cushioned pace, softer than steady without losing groove
steady:  the preset's natural tempo, balanced for ordinary focus work
high:    livelier end of the preset's tempo range, still non-distracting
peak:    maximum forward drive, pushing past the top of the tempo range
```

### Style tags

```text
lofi, neo_soul:       warm, dusty, chord-forward texture
ambient, tape:        spacious, hazy, slowly moving texture
rainy, mellow:        rainy-day atmosphere, soft and subdued
jazz, vinyl:          brushed, tactile, lightly swinging texture
vinyl, dust:          crackly, gritty beattape texture
neon, retro:          bright 80s sheen, nostalgic glow
club, sub_bass:       punchy club mix, deep sub headroom
acid, glitch:         squelchy filter sweeps, glitchy percussion
dub, reverb:          deep spring-reverb echoes, spacious dub delay
liquid, atmospheric:  lush rolling pads, liquid drum-and-bass sheen
analog, warmth:       saturated hardware synths, round vintage low-end
dark, warehouse:      cavernous concrete reverb, brooding industrial pulse
tropical, percussion: sun-drenched shakers, organic polyrhythmic sway
cinematic, lush:      widescreen strings, sweeping atmospheric swells
soundsystem, heavy:   chest-rattling sub weight, raw warehouse pressure
rave, euphoric:       bright trance stabs, soaring festival energy
organic, acoustic:    close-mic wood resonance, natural room breath
hazy, ethereal:       washed shoegaze blur, shimmering soft tails
```

### Vibes

```text
auto:              follows preset, energy, and free-form vibe text
warm_nostalgia:    golden-hour tape warmth, fond and unhurried
rainy_melancholy:  overcast window rain, tender minor harmony
midnight_flow:     focused nocturnal groove, sleek and steady
sunlit_calm:       open morning light, airy major warmth
dreamy_drift:      soft floating haze, wide reverbed tails
cozy_hearth:       intimate close-mic room, crackly and safe
neon_drive:        crisp nocturnal pulse, electric retro sheen
bittersweet_dusk:  wistful twilight chords, tender resolve
weightless_cosmos: vast slow horizon, crystalline ambient expanse
hypnotic:          trance-inducing cyclical motif, steady locked focus
ethereal:          celestial shimmering pads, weightless airy tails
euphoric:          soaring radiant chord lifts, bright festival glow
lush:              velvety thick layered harmonies, warm stereo bloom
spooky:            eerie nocturnal shadows, haunting minor detuned haze
dusty:             aged vinyl warmth, crunchy crate-dug tape grit
hazy:              soft blurred horizon, nostalgic sun-faded wash
misty:             cool morning fog, delicate damp reverbed keys
tranquil:          still glassy calm, unhurried breath-paced peace
glorpy:            wet liquid FM squelches, rubbery pitch-bent sub
wonky:             off-kilter swung bounce, eccentric pitch-warped stabs
wobbly:            heavy LFO-swept wobble bass, deep half-time weight
froggy:            croaking comb-filter vowel bass, elastic yoinks
stanky:            gritty saturated growls, filthy swaggering pocket
scrunchy:          wavefolded bitcrushed bite, hyper-compressed crunch
sludge:            thick swampy reese bass, syrupy heavy low-mid
bouncy:            elastic sidechained club bass, snappy syncopated lift
bubbly:            playful liquid filter plucks, effervescent groove
donky:             rubbery hollow UKG FM donk bass, skippy 2-step
rolling:           relentless 16th-note galloping club bassline
acidic:            twisting high-resonance 303 acid filter squelches
gritty:            analog tape-driven overdrive bass, raw snare crunch
crunchy:           bitcrushed crispy harmonics, snappy saturated drums
crispy:            razor-sharp crisp tops, clinical sub transient snap
tribal:            polyrhythmic bongos and hand drums, rolling sub groove
gnarly:            snarling metallic neuro bass, tearing wavetable growls
filthy:            nasty heavy distorted dubstep growls, neck-snap pocket
chunky:            thick chunky sidechained house bass, weighty stabs
murky:             submerged underwater dub bass, cavernous spring reverb
```

### Mastering profiles

```text
auto:       match preset automatically
studio:     balanced clarity, tight bass, gentle bus glue
warm_tape:  analog tape warmth, smooth highs, glued mids
lofi_vinyl: dusty rolled-off top, fat warm low end, soft glue
punchy:     tight sub, crisp top sheen, wide stereo, energetic glue
clean:      transparent polish, wide dynamics, natural tone
off:        bypass tonal mastering (raw output)
```

## Playback and long-session chunking

Playback keys work on the completed session currently loaded by the backend and never start new generation. Volume stays clamped between 0% and 100%, and seeking stays within the active audio length. If no audio output device is present, generated audio is still saved to disk and status reports playback as disabled.

Long sessions are generated in quality-oriented chunks: a 5-minute request uses one 5-minute chunk, while longer requests use chunks up to 10 minutes with a shorter final remainder. The generator inspects each chunk boundary and passes targeted continuation guidance into the next prompt. Severe boundary issues retry once, and accepted chunks are stitched with a crossfade.

## Outputs

Generated sessions are saved under:

```text
~/.cache/lofi-focus-tui/outputs
```

History is stored as JSON lines at `~/.cache/lofi-focus-tui/history.jsonl`, and persistent TUI settings (selected options, skin, and visualizer mode) live at `~/.cache/lofi-focus-tui/ui_state.json`.

Each saved session includes `audio.wav` and `metadata.json` with request, plan, blueprint, mastering, seed, and generation metadata. Chunked metadata records per-chunk profiles, boundary warnings, continuation handoffs, and retry counts, along with both requested and stitched durations.

To export a completed session, press `e`, enter a directory, and press `Enter`. The app creates a subdirectory named after the session and copies both `audio.wav` and `metadata.json` there without altering the cached copy. The default export directory is `~/Music/lofi-focus-tui`. Press `Escape` to cancel.

## Diagnostics

Run:

```bash
lofi-doctor
```

Warnings for optional packages are expected unless you installed ACE-Step, RunPod, AudioBox, or playback extras.
