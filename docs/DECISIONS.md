# Decisions

| Topic | Choice in this prototype | State |
|---|---|---|
| Package layout | `python/vibestrings/`, as in ARCHITECTURE.md | Proposed, reversible |
| Body modes | Plate formula and hand-entered modes; no impulse response import | Proposed, follows PATENTS.md 9.6 |
| Body radiation | Violin, viola, cello and double bass: levels set on the band balance of recorded notes (TinySOL, CC BY 4.0). For the viola and double bass, the frequencies and damping of the first six modes are also fitted to the levels of these notes. No impulse response is measured or used; to be read with VS-P05 all the same | Tested, listening pending |
| Fractional delay | Lagrange order 5 | Tested |
| Oversampling | None inside the engine; bowed sounds are computed at 96 kHz, then converted. Piano: see below | Tested |
| Dispersion | Up to 24 allpass sections with separate poles, under 1 cent | Tested |
| Stopped notes | Fret or finger placed in tune by default; `offset` moves it | Tested |
| Tension variation | Smoothed mean over one period, on by default, `tension_variation=False` to disable | Tested |
| Wound strings | Effective properties from construction, or a measured inharmonicity instead of the computed stiffness | Compared with published guitars |
| String files | Schema 2: `axial_stiffness_n` or a `construction` block. Schema 1 still loads, without tension variation | Proposed |
| Room reverb | Simplified VibeReverb rewritten in `acoustics/`, one shared network; not a binding to the C++ plug-in | Tested, listening pending |
| Microphones | Any number, each with two signed gains to the stereo outputs; one shared tail matched to what they hear in a diffuse field, instead of one tail per microphone | Tested, listening pending |
| Microphone presets | Their own files, `.microphones.json`, with places counted from the conductor | Proposed in the specification, now used |
| No filter on the path of a spot microphone | US 7,702,116 (indexed as active until 2029) claims a low-pass filter, a delay and an attenuator in series for each spot: see PATENTS.md 6.17 | Granted claims read on 2026-12-28: keep |
| Moving a microphone while the sound plays | In the plug-in: the input fades in 50 ms from the old room to the new one, and the old one rings out. A slow drag is a series of such fades, without the change of pitch of a moving microphone. The editors mix again between two sounds | Tested, listening pending |
| Room coordinates | x left to right facing the stage, y from the stage to the back, z up, as in VibeReverb | Proposed |
| Bow | Hair 10 mm wide by default (0 = one point), thermal rosin friction, torsion, trajectories of speed and force | Tested, listening pending |
| Slurs and vibrato | Moving delay on the prepared string (`PitchCurve`) | Tested |
| Hammer | Free mass, power-law felt with damping, solved with one to three strings at the same sample | Tested |
| Piano | Strings and hammers interpolated from five published keys of a Steinway D; decay and balance set on recorded notes of a Yamaha C5 (CC BY 3.0) | Tested, listening pending |
| Piano dampers | Loss at each round trip, the same for all partials, instead of a resistance at one point, which would leave some partials ringing | Tested |
| Piano soundboard, second version | Mobility falling with frequency, little low-frequency motion in the treble, two microphones | Tested, listening pending |
| Slow end of the piano notes | Vibration of the strings along the board, computed on one string per key; smaller string losses up to A5; more loss for A0 and C1 | Tested, listening pending |
| Tone and noise of the piano, third version | Key noise set per key and much weaker, faster decay and lighter hammers in the treble, radiation evened from key to key, all on levels and decays of recorded notes | Tested, listening pending |
| Metallic bass and noise of the piano | Waves along the strings in a second waveguide, noise of the keys from damped modes set on recorded levels | Tested, listening pending |
| Speed of the piano | Strings below C#6 and the soundboard at 48 kHz, the others at 96 kHz; damped strings not computed once still; one vibration axis | Tested, listening pending |
| Pickups | Published flux law read on the lines, passive circuit integrated exactly, 96 kHz; the pickup never acts on the string | Tested, listening pending |
| Electromagnetic sustainer | Sensing and driving coils on the lines, saturated amplifier, force limit as the gesture. In the plug-in: one note at a time, force eased as the string reaches its level | Tested, listening pending |
| Fingering | One hand per instrument, beam search with costs set by hand | Tested on two MIDI files |
| Notes that cannot be played | Refused and reported, never moved or given a string of their own; the MIDI tools stop unless `--skip-unplayable` | Provisional, to be validated |
| Harmonics, sul ponticello, sul tasto, hammer-on, pull-off | Light finger, travelling bow and moving string end in the kernel | Tested, listening pending |
| Vibrato | Irregular from cycle to cycle, each instrument as measured on recorded notes; behind a fret the pitch only rises | Tested; violin accepted by ear, the others pending |
| Neck of solid instruments | Bending modes lumped at the bridge, participation from the stopped length | Tested, Q assumed |
| Editors | Strings, bodies and instruments first; the ensemble and the microphones came with stage 10, the performance is in the Play tab | Chosen by Pierre, 2026-12-27 |
| Listening in the editors | A note or a phrase computed on demand in a second process, then played; no live keyboard before stage 8 | Chosen by Pierre, 2026-12-27 |
| Size of a body | Computed modes follow the size and the wood; modes changed by hand and measured low modes stay | Chosen by Pierre, 2026-12-27 |
| Live playing | Its own process, away from the window; one instrument at a time; filters prepared for one stop out of four semitones, kept on disk | Tested, also with a MIDI keyboard; listening pending |
| MIDI input | Windows: the system library, through `ctypes`, because python-rtmidi has no build for Python 3.14 there; elsewhere python-rtmidi | Tested with simulated messages only |
| Plucks played live | The string starts already pulled, because a slow pull would delay the note by 20 to 80 ms | Tested, listening pending |
| Too many strings for the computer | Piano and harpsichord damp their weakest strings; a refused note is reported, never moved | Provisional |
| Growl of the fretless bass | Its strings are computed on a grid of points, to know where they hit the board; the waveguide stays for all other instruments | Asked by Pierre, 2026-12-27; tested, listening pending |
| Pizzicato of the violin family | Its own fingertip, which leaves the string five times sooner than on a guitar, set on recorded pizzicati | Direction approved by Pierre on a sketch, 2026-12-29; final sound pending |
| Treble of the folk guitar | Pick that leaves the string sooner and a gain on the radiation of the plate, set on 13 recorded solos by six players | Direction approved by Pierre on a sketch, 2026-12-29; final sound pending |
| Air of the bowed instruments | Sparse plate modes up to 14 kHz and a new balance above 3 kHz, set on the recorded notes of TinySOL | Direction approved by Pierre on a sketch, 2026-12-29; final sound pending |
| Deeper, less metallic cello | Body set again on recorded notes of several cellos, then a little brighter | Asked by Pierre, 2026-12-31 and 2027-01-01; tested, listening pending |
| Noise of the bow | Rougher hair on the violin, viola, cello and double bass, set on recorded notes | Asked by Pierre, 2027-01-01, after the cello; tested, listening pending |
| Less metal in the bowed instruments | High modes of the body damped more, balance set again string by string on three recorded instruments each, lowest string of the viola and cello less hard | Asked by Pierre, 2027-01-02; tested, listening pending |
| Slap on the electric basses | A technique of the instrument (fingers or slap), computed on the grid of the fretless bass with frets added; fingers keep the waveguide | Asked by Pierre, 2026-12-27; tested, listening pending |
| Harpsichord | French double manual after Taskin 1769, equal temperament and A = 440 Hz by default so that it plays with the other instruments; one registration per render | Tested, listening pending |
| File for the plug-in | Named arrays in one binary file, read by a C++ header without dependency; results of the computations, not Python objects; the plug-in itself is stage 12 | Asked by Pierre, 2026-12-27; tested: the file alone gives the same sound |
| Ensembles | Offline first, in Python: 46 players need about 11 cores in the C++ engine, too many to play live on an ordinary computer. Same simulations for each player, no chorus | Proposed, reversible; listening pending |
| Rehearsal of a section | One average player finds strings, bowing and tuning for all; four takes for each of the 46 would take four times longer | Tested |
| Doubling | Double basses play the part of the cellos an octave lower when the score has none for them | Proposed |
| Preset files | JSON, schema 1 for bodies and instruments, described in PRESETS.md; unknown keys are kept | Tested |
| Presets of VibeStrings | Never written by the editors: a change is saved as a copy in the folder of the person | Tested |
| License | GPL v3, that version only: chosen by the owner on 2026-12-29. `acoustics/` and `dsp/band_filter.py` derive from VibeReverb, which is under GPL v3 too | Decided |

## Patent review status

The design follows the candidate alternatives ALT-01, 02, 03, 05 and 06 of PATENTS.md.
The granted claims were compared with the code on 2026-12-28 (PATENTS.md 1.1). VS-P06 (string loop and modal body) and VS-P03
(sympathetic resonance) are close to the engine, VS-P08 to the offline piano and harpsichord; VS-P07 (piano dampers) and US 11,922,911 (scores) are
uncertain. No official register was consulted. A specialist must answer before any public distribution.

A quick web search on tension variation in string synthesis (2026-12-25) showed no
obviously matching patent. It covers little and clears nothing.

A search for the dispersion filter reference returned US 8,391,504 ("Method and system
for artificial reverberation employing dispersive delays"). It has not been read. Add it
to the review, with `dsp/dispersion.py`.

US 8,530,736 (Yamaha, delay-loop string driving a modal body), found on 2026-12-26 while the piano was written, may concern
the whole engine: VS-P06 in PATENTS.md. To be reviewed before any public distribution.

### Bow (2026-12-25)

Two web searches on bowed-string synthesis, friction and torsion found published academic
models, which the code follows, and these patents. None was found that claims a thermal friction
model or a stick or slip test with a bounded force. This is not a legal opinion.

The width of the bow follows published academic work (Pitteroff and Woodhouse, 1998); the earlier
searches, one of which named finite-width bows, showed no matching patent.

- US 7,381,881 (string simulation driven by an air stream): Google Patents lists it as expired.
- US 8,109,146 (measuring bow gestures with sensors): listed as lapsed in 2024; claims not read.
- US 5,340,941 (Yamaha, 1994, bowed-string controller): status not shown; filed in 1991.

### Room reverb (2026-12-25)

The parts of VibeReverb reused here were read in its source code. It is a classical feedback delay network
with separate early paths, not a scattering delay network: no line stands for a wall, and
wall junctions are not connected to each other. This is candidate A of PATENTS.md 9.5
(VS-P04). Precautions of VibeReverb's own patent file that are kept here:

- outputs are read from the lines, before the matrix (US 8,345,887, active);
- there is no "size" control: line lengths come from the real room (US 10,559,295, active);
- no velvet noise, no measured or modelled ear response.

One web search added a family closer to a reverb shared by several sources: Creative,
US 6,188,769, US 6,917,686 and US 7,561,699, priority 1998. Google Patents lists the last
two as expired; the first was not opened. None of this is a legal opinion.

### Calibration and load (stage 11, 2026-12-28)

- **Bowed bodies stay at 96 kHz.** Computing them at 48 kHz would have saved 20 to 30 %, but changes the sound. Single precision saves as much and stays over 90 dB under the notes.
- **The strings stay in double precision**, as the specification asks: a waveguide gains little from floats, and its delays and tuning need the digits. The engine can compute the bodies
  in double too (`precise`), and is compared to Python that way.
- **Not done:** several strings at a time in the bridge and the losses. For the piano only the all-passes are shared by four strings, which gave about 3 %.
- **A kit depends on its family.** The list of private files (`rig.PRIVATE`) is written by hand, and a test traces what each family runs. A forgotten file only makes more work.
- **What is left of the specification** is listed in `ACCEPTANCE.md`.

### Room, ensembles and sustainer in the plug-in (stage 12, 2026-12-28)

- **One section per plug-in**, of one instrument. An orchestra is several tracks. 46 bowed players would need about eleven cores of the machines measured.
- **No live divisi and no spot microphone**, at first because of US 7,728,213 and US 7,702,116. Read on 2026-12-28: the first is indexed as expired, and the
  granted claim of the second needs a filter that is not there (`PATENTS.md` 6.16 and 6.17). Neither feature is built.
- **Fewer players rather than crackles.** The limit follows the load averaged over 0.1 s, not one late block, and players come back only in a silence: an entry inside a note would be heard.
- **Room off and one player by default**, so that existing sessions keep their sound.
- **The files of the instruments did not change:** what the ensembles and the sustainer need is computed when the plug-in opens them.

### Round robin (2026-12-28)

- **Light, and on by default at 50 %**, asked by Pierre. The gestures change, not recordings. Older sessions keep it at 0, and their sound to the last bit. Tested, listening pending.

### Octave jumps of short bowed notes (2026-12-28)

- **Spiccato lands slowly and with its whole weight**, asked by Pierre. Of all the notes of the four instruments at four velocities, about one in five used to jump to the octave. Now it is 0 to 1 % on the
  violin and the viola, 1 to 2 % on the cello and about 4 % on the double bass, whose low strings have few periods in a contact of 90 ms. Notes are 2 to 6 dB louder.
- **The pizzicato of a bowed instrument is computed at 96 kHz, like the bow.** On the cello and the double bass it was prepared at 48 kHz and played at 96 kHz: an octave too high.
  Their `.vsinst` files must be exported again.

### Arco legato and arco sustain (2026-12-28)

- **Two articulations in place of "arco"**, asked by Pierre: legato plays slurred, with a basic reading of the MIDI; sustain detaches each note and allows double stops.
- **Legato, the reading of the MIDI:** one line. Keys that overlap, or are less than 60 ms apart, share a bow: a sequencer often ends a note where the next one starts, or a little before.
  The bow waits these 60 ms at the end of each phrase. A key played again gets a new attack. After 60 % of the longest stroke, the bow turns with the next note rather than inside it.
  A chord keeps its top note. A key still down comes back when the newer one is released.
- **Sustain:** each note has its own attack. A key held sounds with the next one, on the string beside it. A third key takes the place of the oldest one, or is refused inside a chord.
  A step of one or two semitones replaces the held note, unless both keys come together: keys of a scale often overlap a little, and the hand would jump to another string.
- **What changes for older sessions and files:** "arco" opens as "arco legato", so its chords need "arco sustain". The files of the instruments need no new export. There is one silent key more:
  those of the violin start an octave lower, and those after the first are one key higher on the others.
- A key let go under the sustain pedal is forgotten at the next note; before, the bow could go back to it and never leave.

### MusicXML scores (2026-12-28)

- **A staff of a score, played on an instrument and written as WAV, 48 kHz and 24 bits**, asked by Pierre. A command and a "Score" tab do the same work.
- **Dry by default.** Staves are rendered one by one to be mixed; a room can be chosen. All the files of a score start at the same instant and follow the tempo of the whole score.
- **Col legno and mute**, asked by Pierre: an option for the whole staff, and followed where the score writes them. The mute is an ordinary concert one, not a practice mute. Pierre found the first one too loud: its notes are 8 dB lower.
- **Offline, in Python**, not in the plug-in.
- **Open before distribution:** US11922911, PATENTS.md 6.21.
- Pitch and level tested, listening pending.

### Faster scores, and a progress bar (2026-12-28)

- **Asked by Pierre**, who found the rendering very long.
- **Bow:** a passage is no longer rehearsed again when it is already in tune: all its notes within 5 cents, or 10 for the shortest ones, whose pitch is less certain. The passages with the most notes in common with the others go first,
  and the others start with the corrections found there. Over a movement of 5 min 42 s, a violin takes 44 s in place of 86 on 4 cores; its notes are 2.4 cents from their pitch in place of 1.6 (RMS).
- **Plucked notes that are alike are computed once.** Their length is rounded to 10 ms, not their start: 30 s becomes 18 s for a minute of guitar.
- **Piano:** cut where no key and no pedal is down, in passages computed side by side. **Harpsichord:** cut in the same way since its dampers were corrected, see below.
- **The progress bar** counts notes for a score, musicians for an ensemble, and stages for an instrument that is prepared. Without a known share, it only shows that the work goes on.

### Humanized scores (2026-12-28)

- **Asked by Pierre**: a light humanization that can be adjusted. "Humanize, %" in the Score tab, `--humanize` in `tools/play_musicxml.py`.
- **50 % by default**, like the variation of the plug-in. Code that builds a `Reading` itself keeps 0.
- **Reused:** the deviations of the ensembles, rather than a second set of values. To be judged by listening.

### Dampers of the harpsichord (2026-12-28)

- **Corrected, agreed by Pierre:** in the offline engine, a string plucked for the first time sounded louder than the next times, by 6.6 dB on C6 and little in the bass. The damper left at the moment when the plectrum began to pull,
  with a time constant of 4 ms, so it still took a part of the note; a string that had never been damped had none. The damper now leaves 20 ms earlier, as on a jack, where the cloth is above the plectrum.
- **Kept:** the level of the first note, which is the one that was calibrated. Repeated notes are therefore louder than before. The Play tab and the plug-in lift the damper at once and never had this defect.
- Scores on the harpsichord can now be cut in passages: 14 s in place of 22 for 23 s of music, on 4 cores.

### Pedals written in a score (2026-12-29)

- **Asked by Pierre.** Only the plain signs were followed, with two mistakes: a pedal pressed exactly with a chord kept the chord before it, and a stop and a start at the same place left the pedal up.
- **Read now:** words, playback marks, "con pedale", sostenuto and una corda. A score without any of them is played without pedal: nothing is added.
- The harpsichord has no pedal; the report says so, as before.

### The hold pedal in live playing (2026-12-29)

- **Asked by Pierre:** in the plug-in, controller 64 holds the keys without making all the strings sound. On the piano it also freed up to 14 strings around each note, those that share partials with it. They now stay under their dampers.
- A key let go under the pedal sounds exactly like a key kept down. The harpsichord, the plucked and the bowed instruments already worked that way.
- **The Play tab does the same**, because it is the reference that the plug-in is tested against. Scores and MIDI files rendered offline keep the pedal of a real piano, which frees all the strings.

### The mute in the plug-in (2026-12-29)

- **Asked by Pierre.** Read as the mute on the bridge of the bowed instruments, the one of the scores, with its 8 dB. The hand on plucked strings is already the articulation "Palm mute".
- **In the file, not computed in C++:** the damping of the bridge changes with the mass, and this cannot be found again from the discretized modes. The sound is the same as in Python.
- **A setting, not an articulation:** it goes with all of them. It is off by default, so older sessions do not change.
- **The strings are not tuned again** for the muted body: the bowed notes stay within 8 cents, and the export takes no more time.

### Exported instruments in the repository (2026-12-29)

- **Asked by Pierre:** the `.vsinst` files of `instruments` are committed, so that the plug-in and the installer can be used without preparing them. Their `.bak` copies stay out.
- **Cost:** about 8 MB for the 14 files, and as much again in the history each time that all of them are exported and committed.

### Release of the harpsichord (2026-12-29)

- **Asked by Pierre.** Compared with recorded releases of two harpsichords, the key coming to rest made a second click, louder than the first, on strings that were already silent. That second noise is now dull.
- **Refused after listening:** a softer cloth, set on the recordings, whose notes fade in a few tenths of a second. The dampers keep their fast stop, two to six times faster than recorded. A cloth between the two was offered and not chosen.
- **Files of the plug-in:** the noises of a release are now in the file (`noise/back`, `noise/settle_…`). Files exported before still play as they did; an instrument saved in a session keeps its old release until the new file is opened.
- **Same release in the Play tab, the plug-in and the renderings** (asked by Pierre): each noise of a key now fades on its own live too, on the piano as well, and the strings at rest load the
  soundboard of the harpsichord less. The extract chosen by Pierre, played by the engine of the plug-in, is within 1 dB of the rendered one after each note. Only the engine changed, not the files.
- **Corrected on the way:** `tools/render_harpsichord.py prelude` stopped on an error since the change of the dampers of 2026-12-28.

### Each player has a seed (2026-12-31)

- **Asked by Pierre:** a humanization like that of VibeBrass, with a different seed for each musician. Ensembles rendered offline already had it. The plug-in did not: all its tracks held the same musicians, and a single player was the bare instrument.
  In scores, staves had their own times and strengths, but the same instrument, and vibratos and strokes drawn from the same numbers.
- **In the plug-in**, a new track draws its player; "Differences" is now called "Humanize" and goes to 200 %, as in the ensembles of the desktop program. A host that automated it has the same curve over twice the range. Older sessions open with the seed 0, which is their sound.
- **As in VibeBrass, a player alone is never late.** For attacks that move, the Score and Ensemble tabs work on known scores.
- **VibeBrass goes to 300 %**; not followed, because the bow leaves its playable range before that. Assumed, from the spreads of force, speed and place.
- **Renderings of scores made again are not those of before**, since each staff now has its own violinist.

### Slurs that sound less like a synthesizer (2026-12-31)

- **Asked by Pierre**, for the violin, then for the other bowed instruments. Measured against a recorded violinist: ALGORITHMS.md, "Slurs".
- **The vibrato goes on** from one slurred note to the next. It used to start again on each, so a slurred line of short notes had almost none.
- **No setting for it.** The variations between slurs are always there, like those of the vibrato, also with "Variation" at zero.
- **Scores and older sessions change:** slurred bowed notes sound different, separate notes do not. The files of the instruments need no new export.
- **Not measured:** recordings of the viola, the cello and the double bass; slides of the hand between positions, which stay as short as the other leaps.
