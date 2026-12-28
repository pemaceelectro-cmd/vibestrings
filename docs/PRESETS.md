# Presets and editors

## Files

| File | Holds | Where |
|---|---|---|
| `*.string.json` | One string: length, pitch, effective properties or construction, losses, torsion. Schema 1 or 2, see ALGORITHMS.md | `presets/strings/` |
| `*.body.json` | One body, schema 1 | `presets/bodies/` |
| `*.instrument.json` | A body, its strings and how they are played, schema 1 | `presets/instruments/` |
| `*.ensemble.json` | Sections, seats, room, microphones, differences between musicians, schema 1 | `presets/ensembles/` |

Values are in SI units, with the unit in the name of the key. The editors show them in the usual units. Limits, labels and units
are declared once, in `vibestrings/presets/strings.py`, `bodies.py`, `instruments.py` and `ensembles.py`: the same declaration checks the files
and makes the forms.

All share an envelope: `schema_version`, `type`, `id` (also the file name), `name`, `description`, `provenance`,
`parameters`, and `references` for the instruments. A newer `schema_version`, a missing value, a value outside its limits or a
number that is not finite is refused with a message. Keys that this version does not know are kept when the file is written again.

### Bodies

`parameters.kind` is one of:

| Kind | Used for | Modes in the file |
|---|---|---|
| `bowed` | Violin family: two plates, a bridge, ribs | `modes`: the measured low modes. The others are computed from the plates |
| `guitar` | Acoustic guitars: one plate and the air | `modes`: the measured low modes. The others are computed |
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
`bow.attack_s` is the time to reach the bow speed on the highest string; `bow.attack_growth`, 0 when missing, makes it longer on the lower ones. `least_attack_s` of a string, optional, is the shortest time, however loud the note.
`grip` of a string, optional, is the extra bow force at the end of the attack of the loudest notes, as a share of the usual one (0.8: 80 % more). It grows from velocity 96, where there is none, to 127; the attack is then shorter too, down to half, even under `least_attack_s`.
`bow.landing` gives the shares of the speed and force of the bow when it meets a string; when null, the bow starts at rest with half the force, or moving on a string that it has just left. The piano and the harpsichord keep their strings, hammers and jacks in the code and only expose their settings.

`python python/tools/build_presets.py` writes the bodies, the instruments and the ensembles of the repository from the definitions in the code.
A test checks that both give the same engine objects, so run it again after a change in the code. The MIDI tools still use the
definitions of the code, not the presets.

### Ensembles

There is no editor for them yet: edit a copy of the file in `VibeStrings/presets/ensembles`, under another `id`. `render_ensemble.py --ensemble` takes the id.
Delivered: `solo_violin`, `duo`, `string_quartet`, `chamber_orchestra` (8, 6, 4, 4, 2) and `symphonic_strings` (16, 10, 10, 6, 4).

- `sections`: each has an `id`, a `name`, the id of a bowed `instrument`, a number of `players`, a `level_db`, and `seats`: a sector around the conductor (0° towards the back of the stage,
  positive to the right as heard from the hall), and the distances between rows, desks and the two players of a desk. `doubles`, optional, names the section whose part it plays when the score has none for it.
- `musicians`, optional: the players that differ from the section, by number from 1, with a `profile` (`usual`, `leader`, `discreet` or `expressive`), a `level_db` or a `seat_m` [x, y, z].
- `humanization`: `amount` (0 to 2, 1 is usual), `synchronization` (0 to 1) and `seed`; a null seed gives another performance each time.
- `room`: one of the four rooms and the place of the conductor. `microphones`: a pair, its distance behind the conductor and its height.

### Folders

The presets of VibeStrings are never written by the editors. Yours are in `VibeStrings/presets` in your home folder, or in
`$VIBESTRINGS_HOME/presets`. "Export" writes one file that also carries (`embedded`) the strings and the body that an instrument
needs, to give it to someone. "Open" reads such a file.

## The window

`python -m vibestrings.gui`, with four tabs: Strings, Bodies, Instruments, Play. It is usable from 800 × 600, with a zoom from 80 to
200 %; what does not fit is reached with scroll bars.

- Every number can be typed, with a point or a comma, or set with its slider or the arrow keys. A value that cannot be used is
  refused, and the line at the bottom says why.
- Undo and redo (Ctrl+Z, Ctrl+Y) go through every change of the current tab. The drag of a slider is one step.
- "Save" on a preset of VibeStrings asks for a name and saves a copy.
- "Note" (F5) and "Phrase" compute the sound with the values on the screen, saved or not, and play it. "Previous sound"
  goes back and forth between the last two sounds. The computation takes a few seconds, longer the first time, and the window stays
  usable meanwhile. All sounds are played at the same peak level.
- A string or a body is heard on the instrument chosen next to the buttons.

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

![Strings](images/editor_strings.png)
![Bodies](images/editor_bodies.png)
![Instruments](images/editor_instruments.png)
![Play](images/editor_play.png)
