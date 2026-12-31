<div align="center">

# VibeStrings

**Strings, bows, hammers and wood. Computed, not sampled.**

Fourteen string instruments, from solo violin to concert grand, played by a physical model.<br>
A plug-in for your DAW, a studio to build your own instruments, and a string orchestra of 46.

[Listen](#listen) · [Instruments](#fourteen-instruments) · [Download](https://github.com/pemaceelectro-cmd/vibestrings/releases) · [Get started](#get-started) · [How it works](#how-it-works) · [Documentation](#documentation)

![License: GPL v3](https://img.shields.io/badge/license-GPL--3.0--only-c39060)
![Plug-in: VST3, CLAP, standalone](https://img.shields.io/badge/plug--in-VST3%20%C2%B7%20CLAP%20%C2%B7%20standalone-c39060)
![Studio: Windows, Linux](https://img.shields.io/badge/studio-Windows%20%C2%B7%20Linux-c39060)

<img src="docs/images/plugin.png" width="800" alt="The VibeStrings plug-in with the violin loaded: articulation, mute, dynamics, vibrato, bow place, players, room and microphones">

</div>

There are no recordings inside VibeStrings. When you press a key, a bow really catches a string, a hammer really strikes one, a quill really lets one go,
and the vibration travels through a bridge into a body that answers. That is why the notes of a phrase stay connected, why the open strings ring along, and why
you can move the bow towards the bridge *in the middle of a note*.

It also travels light: **all fourteen instruments together take about 8 MB.**

## Listen

Everything here was computed by VibeStrings. GitHub does not play audio in the page: open a file, then download it.

| | |
|---|---|
| **String orchestra** | [46 players, each with their own simulation, in a concert hall](samples/VibeStrings_orchestra_46_strings.mp3) |
| **String quartet** | [Andante in G major, in a small hall](samples/VibeStrings_quatuor.mp3) |
| **Grand piano** | [Bach, prelude](samples/VibeStrings_piano_bach_prelude.mp3) |
| **Harpsichord** | [Its registrations and its two keyboards](samples/VibeStrings_clavecin_registres_clavier_salle.mp3) |
| **Violin** | [Its articulations, one after the other](samples/VibeStrings_violon_articulations_salle.mp3) |
| **Electric guitar** | [One phrase through each pickup, without an amplifier](samples/VibeStrings_electrique_guitare_5_micros.mp3) |
| **Electric guitars and basses** | [Held by an electromagnetic sustainer](samples/VibeStrings_electrique_sustainer.mp3) |

More in [`samples/`](samples). They were rendered as the project grew, so some are older than the current sound.

## Why a physical model

- **Expression that is continuous.** Bow place, dynamics, vibrato and its rate are quantities of the simulation. There are no layers to cross-fade.
- **No two notes alike.** The round robin does not alternate recordings: each attack is made again, a little differently.
- **Sections of real individuals.** Up to 16 bowed players in the plug-in, each with their own instrument, bow, vibrato and tuning, and another player on each track. No chorus effect, no copies.
- **Instruments that you can open.** Change the gauge of a string, the thickness of a top plate or the mass of a bridge, and hear what it does.
- **Strings that behave like strings.** Stiff ones have stretched partials, checked against published measurements. Hard plucks start a little sharp, and glide down.

## Fourteen instruments

| Family | Instruments | What you can do with them |
|---|---|---|
| **Bowed** | Violin, viola, cello, double bass | Arco legato and sustain with double stops, pizzicato, spiccato, tremolo, sul ponticello, sul tasto, harmonics, mute |
| **Acoustic guitars** | Classical, folk | Fingered notes, hammer-ons and pull-offs, palm mute, harmonics |
| **Electric guitars** | Single coils, humbuckers | Pickup selection, volumes and tone as a real passive circuit, electromagnetic sustainer |
| **Electric basses** | Split coil, two coils, fretless, slap | Strings that really hit the fingerboard or the frets on the fretless and slap basses |
| **Keyboards** | Grand piano, French harpsichord | 88 keys and three pedals; two manuals and three choirs of strings |

## Two ways to use it

### The plug-in: play

VST3, CLAP and a standalone application, for Windows.

- Keyswitches, MIDI learn on the controls, and usual controllers already assigned.
- A room seen from above: drag the players and the microphones while the notes sound.
- The host session holds the whole instrument, so it opens on another computer without the file.
- A solo violin takes about 20 % of one core of a 2017 laptop. The piano, the fretless and slap basses and the larger sections ask for more. [All the measurements](docs/PLUGIN.md#load)

### The studio: build, compose, render

A desktop application in Python, for Windows and Linux.

<table>
<tr>
<td width="50%"><img src="docs/images/editor_bodies.png" alt="The body editor, with the plates and modes of a violin"><br><b>Build a body.</b> Wood, plates, bridge, and every mode of vibration.</td>
<td width="50%"><img src="docs/images/editor_ensemble.png" alt="The ensemble editor, with 46 musicians on the plan of a concert hall"><br><b>Seat an orchestra.</b> Move each musician, choose the hall and the microphones.</td>
</tr>
<tr>
<td><img src="docs/images/editor_play.png" alt="The Play tab, with its controls, articulations and keyboard"><br><b>Play it live.</b> From a MIDI keyboard, the mouse or the keys of the computer.</td>
<td><img src="docs/images/editor_score.png" alt="The Score tab, with the staves of a string quartet"><br><b>Hand it a score.</b> MusicXML in, 48 kHz / 24-bit WAV out.</td>
</tr>
</table>

The score reader follows tempo words, dynamics, slurs, ornaments, pizzicato, *col legno*, *con sordino* and the piano pedals, with an adjustable touch of human
imprecision. And whatever you build in the studio, you can export as one file for the plug-in.

## Get started

### Studio

```sh
git clone https://github.com/pemaceelectro-cmd/vibestrings.git
cd vibestrings
```

| | Install, once | Start |
|---|---|---|
| **Windows** | `install.bat` | `launch.bat` |
| **Linux** | `./install.sh` | `./launch.sh` |

Windows needs [Python](https://www.python.org/downloads/windows/) 3.10 or newer. On Linux, the script installs what is missing through `sudo`; it was tried on Ubuntu only.

Then open the **Play** tab, choose an instrument and press **Start**. The first time, it is prepared for up to a minute and a half; after that, it is kept ready.

### Plug-in

Download the Windows installer from the [releases page](https://github.com/pemaceelectro-cmd/vibestrings/releases). It holds the VST3, the CLAP, the standalone application and the fourteen instruments.
Load VibeStrings on an instrument track, choose an instrument in the list, and play.

To build it yourself, with Visual Studio 2026 and iPlug2, follow [the build steps](docs/PLUGIN.md#build).

## How it works

```mermaid
flowchart LR
    G["Bow, finger, pick,<br>hammer or quill"] <--> S["String<br>digital waveguide"]
    S <--> B["Bridge and body<br>modes of vibration"]
    B --> R["Room and<br>microphones"]
    S --> P["Pickups and<br>circuit"]
```

The arrows that go both ways matter most. The string pushes back on the bow, and the body pushes back on the string: the grip of an attack
and the resonance of the open strings come out of the model instead of being added to it.

Every equation, source, measured result and known limit is written down in [ALGORITHMS.md](docs/ALGORITHMS.md). The studio is Python and Numba; the plug-in has its own
C++17 engine, tested against the Python one.

## Where the project stands

VibeStrings is young and moving fast. What to know before you rely on it:

- The plug-in is for Windows only. Its installer is not signed, so Windows warns before it runs.
- Large ensembles, divisi and spot microphones are rendered offline by the studio, not in real time.
- Not everything in the specification is done: [ACCEPTANCE.md](docs/ACCEPTANCE.md) keeps the honest list.

Found a note that sounds wrong? [Open an issue](https://github.com/pemaceelectro-cmd/vibestrings/issues) with the instrument, the note and the articulation.

## Documentation

| | |
|---|---|
| [PLUGIN.md](docs/PLUGIN.md) | Every control of the plug-in, its MIDI, how to build it, and the load it puts on a computer |
| [COMMAND_LINE.md](docs/COMMAND_LINE.md) | Render MIDI files, scores and demos from a terminal, and install for development |
| [PRESETS.md](docs/PRESETS.md) | The editors and the preset files: strings, bodies, instruments, ensembles, microphones |
| [ALGORITHMS.md](docs/ALGORITHMS.md) | The physics, the sources, the measurements |
| [ARCHITECTURE.md](docs/ARCHITECTURE.md), [DECISIONS.md](docs/DECISIONS.md) | How the software is designed, and why |
| [PLUGIN_FILE.md](docs/PLUGIN_FILE.md) | The format of the `.vsinst` instrument files |
| [PATENTS.md](docs/PATENTS.md) | Patent screening |
| [Specification](docs/VibeStrings_Cahier_des_charges_v0.0.1.md) | The original specification, in French |

## License

[GNU General Public License, version 3 only](LICENSE) (`GPL-3.0-only`). The libraries of the plug-in keep their own licenses, all compatible with it: [`installer/licenses`](installer/licenses).
