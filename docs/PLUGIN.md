# The plug-in

VibeStrings in a host: VST3, CLAP, and a standalone application, for Windows. It plays an instrument exported from the Play tab
(`docs/PLUGIN_FILE.md`), and needs neither Python nor the presets.

## Use

1. In the Play tab of VibeStrings, "Export to plug-in…", or `python python/tools/export_plugin.py --all -o exported`.
2. Load the plug-in on an instrument track, press "Open…" and choose the `.vsinst` file, or drop it on the window. `<`, `>` and the list go through the
   other instruments of the same folder.

The session of the host holds the whole instrument (0.3 to 1 MB): it opens on another computer without the file.

| Control | MIDI | Meaning |
|---|---|---|
| Articulation | Silent keys, from a C under the lowest note | Those of the instrument |
| Dynamics | 1, bowed | Far left: the level follows the velocity. Else the control sets the level, and the velocity the attack only. In both cases the bow catches the string at the start of the notes above velocity 96, more and more up to 127 |
| Vibrato, its rate | 77 and 76; 1 and 76 for the plucked ones | Half way: the usual vibrato of a bowed instrument, and the usual rate. On a bowed open string, a finger vibrates on the string beside it |
| Bow place | 74 | Left: near the bridge. Right: over the fingerboard |
| Pickups, their volumes, tone, knob | | The passive circuit of an electric instrument, computed: the knobs act on each other |
| Bend range | Pitch wheel | Two semitones at most. The keyboards do not bend |
| Volume | 7 | Of the output |
| | 64, 66, 67 | Sustain; sostenuto and soft for the piano |
| | 120, 123 to 127; 121 | Everything stops; wheel and sustain at rest |

A click on the value of a knob types it; a double click gives back the default. Every control but the pedals is a parameter of the host.
The line at the bottom shows the load, the strings that sound, and the notes that no hand could play: a bow does not play three strings at once.

### Another MIDI controller

A right click on a control, except those of the top line, opens its MIDI menu. In a VST3 host that has a menu for parameters, its entries are there too.

- **MIDI learn**: the next controller that moves is taken. The control shows "Move a CC" meanwhile; the same menu cancels.
- **Assign CC…**: type the number, 0 to 119. From 120 on, the numbers are messages for the whole channel.
- **Back to CC …**, or **Remove the controller** for a control that has none in the table.

The number chosen is shown on the control. It replaces the usual controller of the table, and moves the control over its whole way: the volume from silence to
+12 dB, the articulations and the pickup switch in equal parts. A controller can move several controls; it then loses its usual meaning, unless the instrument
does not have the control: the mod wheel given to the tone of a guitar still plays the dynamics of a violin. MIDI learn passes over the numbers that keyboards
send by themselves (banks 0 and 32, data 6, 38 and 96 to 101), which can still be typed. The choices are saved in the session of the host, for each
plug-in; a session made before them opens with the usual controllers. In a VST3 host, only the controllers of MIDI channel 1 arrive.

Not in the plug-in: the room (use the reverb of the host, or VibeReverb), the sustainer, MPE, aftertouch, and several outputs.

## Build

Visual Studio 2026, CMake 4.2 or newer, and iPlug2 with its VST3 and CLAP SDKs in `dependencies/iPlug2` (never committed; `-DIPLUG2_DIR=` takes another copy).

```powershell
cd cpp\iplug2
cmake --preset vs2026
cmake --build --preset release      # result in build\plugin\out
```

The preset `vs2026-deploy` also copies the plug-ins to the folders where hosts look for them. LNK1104 or LNK1114 is most often a file still held by the
antivirus or by a host: build again.

The engine is built for AVX2, which processors have had since about 2013; `-DVIBESTRINGS_AVX2=OFF` makes a slower one for the others.

## How it is made

| Folder | Content |
|---|---|
| `cpp/engine` | The instrument that plays: messages in, blocks out. Standard C++17, no library |
| `cpp/adapters` | `InstrumentFile.h` reads the file; `Midi.h` gives the meaning of the messages; `Assignments.h` holds the controllers that the player chose; `Player` holds the threads apart |
| `cpp/iplug2` | Parameters, saved state, window |
| `cpp/tests`, `cpp/tools` | Programs that `tests/test_cpp_engine.py` compiles and runs |

- **Threads.** Reading a file and preparing the instrument is done on the thread that asks, never on that of the sound: some milliseconds. The new
  instrument is then handed over at the start of a block, while the old one fades out during that block; the old one is given back to be freed elsewhere.
- **Audio thread.** No memory taken or given back, no lock. A test counts the allocations.
- **Second thread.** Only for the basses over a fingerboard, and only with two cores or more. It sleeps when it has nothing to do. Both threads take the strings
  one by one from the same list, so that the thread of the sound computes by itself what the other did not take, and waits only for a string that is already begun.
  The strings are added in their own order: the sound is the same, to the last bit, as with one thread. On Windows it has the priority of audio threads.
- **Precision.** The strings are in double precision, the modes of the bodies and soundboards in single, eight at a time (`engine/Modes.h`): over 90 dB under the notes.
  What is computed is the change of speed of each mode, not the speed itself, or floats would lose the damping. `Engine(..., precise = true)` keeps doubles everywhere.
- **Rate.** The strings keep their own rate, 48 or 96 kHz. The latency told to the host is that of the conversion: 0 to 25 samples at 48 kHz and below.
- **Blocks.** Notes start at the sample asked, to within 16 samples of the strings (0.17 or 0.33 ms). A finger that moves and the pitch wheel glide over one
  block, 512 samples of the strings at most.
- **Too heavy.** The piano and the harpsichord let go of their weakest strings when the load goes above 65 %, except in an offline render.
- **Never silent for good.** If the sound stops being a number, the instrument starts again at rest; the window counts it.

## The same sound as Python

`tests/test_cpp_engine.py` plays every articulation and control in both engines from the same file, with the bodies in double precision and without the noises that chance makes, and compares the samples.
Largest difference on the complete instruments of the repository, relative to the peak (2026-12-27, Linux):

| Instruments | Difference | |
|---|---|---|
| Classical and folk guitars, harpsichord, piano | below 1e-13, piano 5e-12 | |
| Basses with coils or fingerboard | below 5e-11, slap 1e-8 | |
| Electric guitars | 5e-5 | The loss filter of the C++ strings keeps all its past when the finger moves; that of Python drops what the coefficients before did not use |
| Bowed | as large as the sound, after some notes | A bow slips and sticks: any difference in the last bit grows. Python differs from itself as much when its friction changes by 1e-14. The start of the notes agrees to 1e-6, then level and partials are compared |

The noises of chance (bow hair, keys) and the vibrato use another generator than Python: they have the same statistics, not the same samples.

## Load

Share of the real time of one core, with ordinary music (`cpp/tools/measure_load.cpp`), blocks of 128 samples at 48 kHz, on a laptop with an i7-7700HQ of 2017,
Windows, Visual Studio 2026 (2026-12-27; the first group was measured just before the last optimisations). "Late": blocks that took longer than they last.

| Instrument | Mean | 99 % of the blocks below | Late |
|---|---|---|---|
| Classical guitar | 0.08 | 0.13 | 0 of 3750 |
| Violin | 0.20 | 0.24 | 0 |
| Electric guitar, humbuckers | 0.29 | 0.38 | 0 |
| Harpsichord | 0.33 | 0.51 | 0 |
| Double bass | 0.37 | 0.42 to 0.57 | 0 |
| Grand piano, six-note chords four times a second with the pedal | 0.62 | 1.07 to 1.18 | 136 to 162 |
| Fretless bass, four strings ringing | 0.66 | 0.81 to 1.13 | 1 to 60 |
| Slap bass, four strings ringing | 0.75 | 0.90 to 1.12 | 16 to 93 |

The piano can crackle on such a computer: a larger buffer helps. The two basses at the end were measured on one core; they now use two.

**Two cores for the basses over a fingerboard.** Their strings are computed point by point, up to 318 points each, and do not depend on each other: a second
thread takes a share of them (`engine/Helper.h`). Measured on 2026-12-28 with blocks of 128, each started at its own time as in a host (`measure_load --paced`),
four strings ringing. Each cell: mean, 99 % of the blocks below, late blocks. On the laptop, the higher of two runs.

| Computer | Instrument | One core | Two cores |
|---|---|---|---|
| The same laptop, Windows, 3750 blocks | Fretless bass | 0.63, 0.87, 9 | 0.37, 0.65, 0 |
| | Slap bass | 0.72, 0.96, 19 | 0.42, 0.72, 2 |
| Cloud machine, Xeon at 2.1 GHz, Linux, 3000 blocks | Fretless bass | 0.70, 1.27, 128 | 0.41, 0.62, 2 |
| | Slap bass | 0.83, 1.74, 591 | 0.47, 0.76, 11 |

One string alone gains nothing. When other programs keep every core busy (tried on the cloud machine only), the mean is still a little lower, but there are more late blocks than with one core
(870 against 594 for the slap bass): the sound must then wait for a string that the second thread has begun.

**Single precision and other savings (2026-12-28).** Cloud machine, one Xeon at 2.1 GHz, Linux, shared with others, blocks of 128, median of three runs. Mean load and the value that 99 % of the blocks stay below.
It was not measured again on the laptop, whose figures above are older.

| Instrument | Before | After | Mean |
|---|---|---|---|
| Violin | 0.11, 0.15 | 0.09, 0.11 | -18 % |
| Viola | 0.12, 0.17 | 0.10, 0.14 | -17 % |
| Cello | 0.16, 0.23 | 0.12, 0.19 | -25 % |
| Double bass | 0.21, 0.29 | 0.15, 0.22 | -29 % |
| Harpsichord | 0.19, 0.29 | 0.13, 0.20 | -32 % |
| Grand piano | 0.46, 0.84 | 0.39, 0.65 | -15 % |
| Acoustic guitars | 0.04 | 0.03 to 0.04 | |
| Electric guitars | 0.12 to 0.14 | 0.13 to 0.15 | +0.01: their bodies have four modes, and gain nothing |
| Basses | not changed, within the noise of the measure | | |

## Before any distribution

The engine is the one that `docs/PATENTS.md` describes: the review asked for there (VS-P06 first) also holds for the plug-in. The license of VibeStrings is not
chosen yet. iPlug2, the VST3 and CLAP SDKs, NanoVG and the Roboto font (Apache 2.0) each ask for their notice to be kept.
