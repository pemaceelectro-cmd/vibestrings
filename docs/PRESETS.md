# Presets and editors

## Files

| File | Holds | Where |
|---|---|---|
| `*.string.json` | One string: length, pitch, effective properties or construction, losses, torsion. Schema 1 or 2, see ALGORITHMS.md | `presets/strings/` |
| `*.body.json` | One body, schema 1 | `presets/bodies/` |
| `*.instrument.json` | A body, its strings and how they are played, schema 1 | `presets/instruments/` |
| `*.ensemble.json` | Sections, seats, room, differences between musicians, and the microphones they use, schema 1 | `presets/ensembles/` |
| `*.microphones.json` | A stereo array, spot microphones and their channels, schema 1 | `presets/microphones/` |

Values are in SI units, with the unit in the name of the key. The editors show them in the usual units. Limits, labels and units
are declared once, in `vibestrings/presets/strings.py`, `bodies.py`, `instruments.py`, `ensembles.py` and `microphones.py`: the same declaration checks the files
and makes the forms.

All share an envelope: `schema_version`, `type`, `id` (also the file name), `name`, `description`, `provenance`,
`parameters`, and `references` for the instruments. A newer `schema_version`, a missing value, a value outside its limits or a
number that is not finite is refused with a message. Keys that this version does not know are kept when the file is written again.

### Bodies

`parameters.kind` is one of:

| Kind | Used for | Modes in the file |
|---|---|---|
| `bowed` | Violin family: two plates, a bridge, ribs | `modes`: the measured low modes. The others are computed from the plates. `air_to_hz`, which may be absent, adds sparse modes above `max_frequency_hz`. `loss_factor_per_khz`, 0 when missing, damps the high modes. `bridge.slope_share`, 1 when missing, is the share of the bouncing of the bridge that the bow reaches |
| `guitar` | Acoustic guitars: one plate and the air | `modes`: the measured low modes. The others are computed; `radiation_trim`, which may be absent, sets their balance |
| `solid` | Neck and body of the electric instruments | `modes`: all of them |
| `soundboard` | Piano and harpsichord: `layout` is `piano` (when missing) or `harpsichord` | None: all are computed |

A computed mode that is changed by hand goes to `edited_modes`, with its half-wave numbers and its values. When the size or the
wood changes, the computed modes are computed again, and the modes in `modes` and `edited_modes` do not move.

There is no import of impulse responses (PATENTS.md, VS-P05).

### Instruments

`parameters.kind` is `acoustic`, `electric`, `piano` or `harpsichord`. `strings` goes from the lowest to the highest; each entry names a string
preset, the note it is tuned to and its own playing values. `left_hand`, `pluck`, `bow`, and for the electric instruments the
pickups and the circuit, describe the rest. An electric instrument can have a `fingerboard` block (height of the strings,
hollow, end, hardness, friction, and optionally height and hardness of the frets). Without frets, its strings then hit the board. With frets, they hit them when
`pluck.technique` is `slap`; it is `fingers` when missing. Without this block the strings touch nothing, and cannot be slapped.
`bow.attack_s` is the time to reach the bow speed on the highest string; `bow.attack_growth`, 0 when missing, makes it longer on the lower ones. `least_attack_s` of a string, optional, is the shortest time, however loud the note. `bow.hair_roughness`, 0.03 when missing, is the spread of the friction along the hair: the noise of the bow.
`grip` of a string, optional, is the extra bow force at the end of the attack of the loudest notes, as a share of the usual one (0.8: 80 % more). It grows from velocity 96, where there is none, to 127; the attack is then shorter too, down to half, even under `least_attack_s`.
`bow.landing` gives the shares of the speed and force of the bow when it meets a string; when null, the bow starts at rest with half the force. On a string that it has just left it comes back moving in both cases. The piano and the harpsichord keep their strings, hammers and jacks in the code and only expose their settings.

`python python/tools/build_presets.py` writes the bodies, the instruments, the microphones and the ensembles of the repository from the definitions in the code.
A test checks that both give the same engine objects, so run it again after a change in the code. The MIDI tools still use the
definitions of the code, not the presets.

### Ensembles

Made in the Ensemble tab. `render_ensemble.py --ensemble` takes the id.
Delivered: `solo_violin`, `duo`, `string_quartet`, `chamber_orchestra` (8, 6, 4, 4, 2) and `symphonic_strings` (16, 10, 10, 6, 4).

- `sections`: each has an `id`, a `name`, the id of a bowed `instrument`, a number of `players`, a `level_db`, and `seats`: a sector around the conductor (0° towards the back of the stage,
  positive to the right as heard from the hall), and the distances between rows, desks and the two players of a desk. `doubles`, optional, names the section whose part it plays when the score has none for it.
- `musicians`, optional: the players that differ from the section, by number from 1, with a `profile` (`usual`, `leader`, `discreet` or `expressive`), a `level_db` or a `seat_m` [x, y, z].
- `humanization`: `amount` (0 to 2, 1 is usual), `synchronization` (0 to 1) and `seed`; a null seed gives another performance each time.
- `room`: `space`, one of the four rooms, the place of the conductor, and what differs from that room: `size_m` [width, length, height], `walls`, `ceiling`, `floor`, `scattering`.
- `references.microphones`: the id of a microphone preset. Older files have a `microphones` block instead, with a pair, its distance behind the conductor and its height; they still load.

### Microphones

All places are counted from the conductor, so that a preset serves in several rooms: `position_m` is [to the right, behind (towards the hall), above the floor].
`yaw_deg` is 0 towards the back of the stage and positive to the right; a negative `tilt_deg` looks down.
Delivered: `chamber_ortf`, and for the orchestra `hall_ortf`, `hall_ab`, `hall_xy`, `hall_nos`, `hall_blumlein`, `hall_mid_side`, `hall_decca` and `hall_decca_spots`. Their places are assumed.

- `array`: its `kind`, place, direction and shape (`spacing_m`, `angle_deg`, `forward_m` for the centre of a Decca tree, `width` for the side signal of Mid-Side), the `pattern`
  (`omni`, `cardioid`, `hypercardioid` or `figure_8`; the middle one for Mid-Side), its `gain_db`, and one entry of `channels` for each of its microphones.
- `spots`: up to 32, each with a `name`, a place, a direction, a `pattern`, its channel, and `inverted` for the polarity.
- A channel has `on`, `gain_db`, `pan` (-1 to 1) and `delay_s`.

### Folders

The presets of VibeStrings are never written by the editors. Yours are in `VibeStrings/presets` in your home folder, or in
`$VIBESTRINGS_HOME/presets`. "Export" writes one file that also carries (`embedded`) the strings and the body that an instrument
needs, or the instruments and microphones of an ensemble, to give it to someone. "Open" reads such a file.

## The window

`python -m vibestrings.gui`, with seven tabs: Strings, Bodies, Instruments, Ensemble, Microphones, Play, Score. It is usable from 800 × 600, with a zoom from 80 to
200 %; what does not fit is reached with scroll bars.

- Every number can be typed, with a point or a comma, or set with its slider or the arrow keys. A value that cannot be used is
  refused, and the line at the bottom says why.
- Undo and redo (Ctrl+Z, Ctrl+Y) go through every change of the current tab. The drag of a slider is one step.
- "Save" on a preset of VibeStrings asks for a name and saves a copy.
- "Note" (F5) and "Phrase" compute the sound with the values on the screen, saved or not, and play it. "Previous sound"
  goes back and forth between the last two sounds. The computation takes a few seconds, longer the first time, and the window stays
  usable meanwhile. All sounds are played at the same peak level.
- A string or a body is heard on the instrument chosen next to the buttons.

The "Ensemble" and "Microphones" tabs show the room from above, the stage at the top:

- Drag a player, the conductor, the array or a spot to move it. The end of the arrow of a chosen microphone turns it. Heights are typed. "Whole room" shows all of it.
- "Phrase" plays a few chords, "Note" a single one, by all the sections or by the one chosen in "On". The musicians play once, which is long:
  40 s for the phrase with 46 of them on 4 cores. Then another room, other seats, levels or microphones only take a new mix: 0.5 s for a quartet, 7 s for the 46 through 8 microphones. "Stop" gives the processors back.
- The Microphones tab shows and plays the ensemble chosen in "On": at first the one on the screen of the Ensemble tab, saved or not.
- "Spot on each section" puts a microphone over each one, at -8 dB, panned to its place and on time with the array. "Align delays" does the last part again after a move.

The "Play" tab plays the instrument live, one MIDI input at a time:

- "Start" plays the instrument as it is on the screen, saved or not. After a change, the button becomes "Play the changes".
- "Learn" waits for the next controller moved, or key pressed, and gives it to that control or articulation. A number or a note can
  also be typed; an empty box removes it. The settings are kept for each family of instruments.
- "Export to plug-in…" writes the instrument as it is on the screen, with everything already computed, to one file for the plug-in
  (PLUGIN_FILE.md). It is ready at once when that instrument is playing; otherwise it is prepared first.
- Silent keys, in green, choose the articulation and make no sound. By default they start from a C below the lowest note.
- Escape, or "All notes off", stops every note.
- The bottom line gives the delay announced by the audio device plus that of the engine, the load, the strings that sound, the dropouts, and the
  notes refused because no string was free for them. A smaller buffer shortens the delay and leaves less margin.
- On Windows, an output whose name ends in "exclusive" goes around the mixer of the system and halves the delay or better; the other programs are silent meanwhile.

The "Score" tab plays a staff of a MusicXML file and writes it to a WAV file, 48 kHz and 24 bits:

- "Open score…" takes `.musicxml`, `.xml` and `.mxl`. Choose a staff in the list; the instrument is proposed from its name and can be changed, for one of yours too.
  Ctrl+click adds a staff on the same instrument, such as the left hand of a piano.
- "Play with" is how a bowed instrument starts: bow, pizzicato, or the wood of the bow, struck or drawn. "Mute" follows the score, or is on or off for the whole staff.
- "Listen" computes and plays, "Create WAV…" writes the file; the same request is not computed twice. Try a few bars first, for example 1 to 8: on 4 cores a staff takes from an eighth of its length (a violin in a long piece) to more than its length (a bass, a few bars).
  A bar at the bottom right shows how far it is, here and while an instrument is prepared in the "Play" tab.
- The files of the staves of a score start together, with or without a room, so that they can be put side by side in a sequencer.
- The tempo that was understood is shown when the score opens and after the computation. If the score has none, 100 quarter notes a minute are played: change "Speed".
- "Humanize, %" adds small deviations of time and strength, and of pitch and vibrato on bowed instruments: 0 plays exactly the score, 50 is light, 200 is a lot. The same value gives the same rendering again.
- "Player" is the number of the person who plays. Each staff already has its own player; when two musicians play the same staff, give them two numbers.
- The line at the bottom says what was left out: notes out of range, signs that are not played.

What is followed in the score: ALGORITHMS.md, "MusicXML".

![Strings](images/editor_strings.png)
![Bodies](images/editor_bodies.png)
![Instruments](images/editor_instruments.png)
![Ensemble](images/editor_ensemble.png)
![Microphones](images/editor_microphones.png)
![Play](images/editor_play.png)
![Score](images/editor_score.png)
