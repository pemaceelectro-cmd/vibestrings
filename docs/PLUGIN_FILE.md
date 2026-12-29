# The instrument file of the plug-in

`*.vsinst`: one instrument, with everything that takes time to compute already computed. The plug-in only has to read it.
The plug-in is described in `docs/PLUGIN.md`.

| | |
|---|---|
| Written by | "Export to plug-in…" in the Play tab, or `python python/tools/export_plugin.py violin grand_piano` (`--all`: every instrument), in the folder `instruments` at the root of the repository. The files are committed: export and commit them again after a change that they depend on |
| Layout | `python/vibestrings/plugin/container.py` |
| Meaning | `python/vibestrings/plugin/export.py` |
| Read in C++ by | `cpp/adapters/InstrumentFile.h`: header only, C++17, no dependency |
| Read in Python by | `python/vibestrings/plugin/restore.py`, which plays an instrument from its file alone |

`tests/test_plugin_file.py` plays every articulation and control with a prepared instrument, then with its file, and compares the
sound: the difference is below 1e-9 of the peak. The same comparison was made once on the 14 complete instruments of the repository: identical,
except for the last bit of the piano and the harpsichord (2026-12-27).

## Time and size

Measured on 4 cores of a cloud machine, Linux, on 2026-12-27. "Prepared" is the first start of an instrument in the Play tab, without the compilation of
the kernels. "Loaded" is reading and checking the file in C++, already in the cache of the disk. Not measured on Windows.

| Instrument | Prepared | Loaded | File |
|---|---|---|---|
| Violin | 20 s | 1.6 ms | 0.56 MB |
| Cello | 24 s | 1.4 ms | 0.70 MB |
| Classical guitar | 15 s | 1.0 ms | 0.38 MB |
| Fretless bass | 0.5 s | 0.8 ms | 0.31 MB |
| Grand piano | 33 s | 2.1 ms | 0.96 MB |
| Harpsichord | 10 s | 2.3 ms | 0.93 MB |

Since then every note is tuned by ear during the preparation, which makes it longer: 37 s for the violin, 51 s for the double bass, 13 to 22 s for the basses, 17 to 48 s for the guitars on the same kind of machine (2026-12-28).
What is prepared is kept for 40 instruments, and is only made again when its preset changes, or the code that its family runs: a second export of everything takes seconds.

## In the plug-in

```cpp
#include "InstrumentFile.h"

auto file = std::make_shared<vibestrings::InstrumentFile>();
if (!file->load(path)) { showError(file->error()); return; }        // on a thread that may wait, never in ProcessBlock
auto loss = file->numbers("strings/set/loss");                      // [set, string, coefficient], used where it lies
const double* row = loss.row(set, string);
double fs = file->number("fs");
```

- Prepare the instrument away from the audio thread, then hand it over; let go of the old one away from it too.
- `loadFromMemory` and `bytes()` are there to keep the instrument in the state of the host, so that a session opens without the file.
- A single value is read with `number()`. `text()` gives a text; a list has one item per line.
- The strings run at their own rate, `fs`, whatever the host does: the file has the filters to go to 44.1, 48, 88.2, 96, 176.4 and 192 kHz.
- `cpp/tools/inspect_instrument.cpp` shows what a file holds: `cmake -S cpp -B build && cmake --build build`.

## Layout

Little-endian; numbers are IEEE doubles or 64-bit integers, arrays are in C order (the last index moves fastest).

| Part | Content |
|---|---|
| Header, 64 bytes | `VibeStr\x1a`, version u32, number of entries u32, size of the file u64, CRC-32 (that of zlib) of all that follows the header u32, zeros |
| Table, 128 bytes per entry, sorted by name | Name (64 bytes, ends with a zero), type u32 (1 double, 2 integer, 3 UTF-8 text), dimensions u32, shape 4 × u64, offset from the start of the file u64, bytes u64, zeros |
| Data | Each array on a multiple of 64 bytes; equal arrays are stored once |

The version changes when an older reader would get something wrong; a new name alone does not change it. A reader refuses the versions it does
not know, and files that are cut or damaged. The file is a result, not a source: when the engine changes, export again. It holds no code and
nothing to execute.

## Entries

SI units. "Set": the coefficients for a few neighbouring stops of the left hand; `first_stop` gives the first semitone of each, and set 0 is the open string.
Axis 0 is normal to the plate, axis 1 along it. "Contact": the place of the finger, pick, quill, hammer or bow.

### All instruments

| Name | Meaning |
|---|---|
| `id`, `name`, `program`, `engine` | Preset, version of VibeStrings, and short hash of the code that computed the file |
| `kind` | `plucked`, `board` (strings that hit the fingerboard), `bowed`, `piano`, `harpsichord` |
| `preset` | JSON of the preset with its strings and body: what "Open" of the editors reads |
| `fs`, `gain`, `channels` | Rate of the strings; factor from pascals or volts to the output; 2 for the keyboards, heard in stereo |
| `pressure_factor` | From the output of the string kernel to the pressure at 1 m |
| `pluck_reference_force` | N, force at which `slip_length` and `speed` of a pluck are given |
| `lowest`, `highest`, `articulations`, `controls` | MIDI notes, and what can be chosen or moved |
| `resample/<host rate>/` | `up`, `down`, `delay` (s), `bank` [phase, coefficient]; no `bank` when the rates are equal |

### `strings/` of `plucked` and `bowed`, and `pizzicato/strings/` of `bowed`

| Name | Meaning |
|---|---|
| `fs`, `axes`, `name`, `first_stop`, `stops_per_set`, `reach` | `reach`: highest stop of each string |
| `physics` [string, 7] | Length, frequency, impedance, tension, mass per metre, axial stiffness, diameter |
| `line_size`, `square_size` | Samples to allocate for each travelling wave, and for the squared speeds of one period |
| `cents` [string, stop] | What the finger adds so that each note is in tune by ear, under this bow for the bowed ones |
| `set/dist`, `far_delay`, `nut_gap`, `bridge_gap`, `period`, `pitch`, `stretch` [set, string] | Delays in samples: to the contact, and beyond it; room on each side of it; stretch of the tension |
| `set/ap_coef`, `ap_m` | Stiffness: second-order all-pass sections, and how many are used |
| `set/loss`, `loss_n` | Losses: coefficients of the filter, and how many are used |
| `set/torsion` [set, string, 6] | Impedance, delay, ratio of speeds, gain and pole at the nut, delay of the filter |
| `set/hair_share` [set, string, group] | Share of the bow force on each group of hairs; the middle one is the contact |
| `set/length` [set, string] | m, sounding length at the first stop of the set |
| `bend/first`, `count` [set, string], `cents`, `delay` | Piece of `cents` and `delay` for a set: samples to add for so many cents above its first stop. No piece: the set is not used |
| `read_string`, `read_pickup`, `set/read_first`, `read_weight`, `read_law` | Coils: string and pickup of each row, first sample read from the contact, weights, and the flux law (strength, length, radius², distance, side) |
| `body/cv`, `cq`, `cf`, `ports` [mode, 2 string + axis] | Modes of the body, discretized |
| `body/radiation`, `velocity_radiation`, `side` | What each mode radiates |
| `body/solve`, `drive` | Joint solution of the bridge for all the strings |
| `muted/level`, `muted/strings/body/…`, `muted/pizzicato/strings/body/…` | At the root of the file, bowed instruments, since 2026-12-29; may be absent. The same arrays as `body/…` with a mute on the bridge, and the factor on the gain |
| `bow/…` | Hair and rosin: `width`, `grain`, `hair`, `hair_damping`, `hair_stiffness`, `friction` against temperature and `friction_step`, `heat` |

### `strings/` of `piano` and `harpsichord`

The same names without sets, [string, …]. Strings from `first_fast` on are computed at twice `fs`. In addition:

| Name | Meaning |
|---|---|
| `body/place`, `place_ports` [mode, place], `place_load` | Place of each string on the bridge, share of each mode there, impedance of the strings of a place. The solution for the strings that move is computed while playing, as in `live/keyboards.py` |
| `axial/row`, `axial/law` | Waves along the strings of the piano |
| `sideways/string`, `force`, `angle` | Piano, since 2026-12-28; may be absent. Strings that also vibrate along the board, force on the bridge per m/s of the wave that arrives (N s/m), angle of the hammer on them (rad). An engine that does not know them plays the notes with a shorter end |
| `keys/number`, `keys/strings` [key, 3] | Key from 1; its strings, -1 where there are fewer |
| `keys/hammer` [key, 4], `damped`, `absorption` | Piano: mass, stiffness, exponent, damping of the hammer; whether it has a damper, and what the damper takes |
| `keys/choirs_apart`, `jacks/…` | Harpsichord: m between two choirs; per string, force and place of the quill, resistance and absorption of its damper, and seconds from the release of the key to each |
| `noise/…` | Noise of the keys: `frequency` and `decay` (1/s) of the modes, `bottom_fixed`, `return_fixed` and, for the harpsichord, `settle_fixed` [key, microphone, mode], always the same. `back`, absent before 2026-12-29: what is heard once a key is let go, [blow, (0 bottom, 1 return or 2 settle; seconds; size)]. For each blow add (`varied`[0] a + `varied`[1] b) `…_size`, with a normal draw a per mode and b per microphone and mode. A size is [mode], or [key, mode] when it changes along the keyboard |

### `board/` of `board`

| Name | Meaning |
|---|---|
| `cents` [string, stop] | What the finger, or the peg for an open string, adds so that each note is in tune by ear. Zero in a file that does not have it |
| `<string>/grid/<set>/` | `cells`, `tension`, `stiffness`, `air`, `inner`, `share` [open or stopped, relaxation], and the sounding length `lengths` for `cents` |
| `<string>/board`, `frets` | Open length, end of the board, height at the nut and at the bridge, hollow; places of the frets |
| `<string>/body/…`, `<string>/read_…` | Modes of the neck, and coils |
| `keep`, `hardness`, `friction`, `fret_hardness`, `fret_height` | Relaxations of the string over one sample, and what it hits |

### Playing

| Name | Meaning |
|---|---|
| `pluck/…` | `tuning`, `force`, `place` (m from the bridge), `profile` [string: stiffness, exponent, damping, slip length, slip ratio, speed], `angle`, `damping`, `fretted`, `slapped`, `reach`, `top_reach` |
| `stroke/…` | The bow: `force`, `place`, `speed`, `attack` (s, highest string), `attack_growth` (0 when missing: the attack of a string is `attack` × (pitch of the highest string / pitch of the string)^`attack_growth`), `least_attack` (s, per string, shortest time to reach the speed; empty or missing: no limit), `grip` (per string, extra share of the force at the end of the loudest attacks; empty or missing: none), `longest` (s), and the other values of `performance.bowed.Player`; `vibrato_habit`: spread of the rate and of the depth, drift, memory, second harmonic |
| `pluck/hand/`, `stroke/hand/` | Stops that each finger reaches; -128 where there is none |
| `circuit/…` | Pickups and electronics: the values, the positions of the switch, and `state`, `input_before`, `input_now`, solved for the controls as they are. When a knob moves, solve again from the values, as `electric/circuit.py` does |

What stays in the engine, and has to be written in C++: the kernels, the hands that choose strings and fingers, and the gestures of `live/`.
The room is not in the file.
