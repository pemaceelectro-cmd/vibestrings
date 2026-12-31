# The plug-in

VibeStrings in a host: VST3, CLAP, and a standalone application, for Windows. It plays an instrument exported from the Play tab
(`docs/PLUGIN_FILE.md`), and needs neither Python nor the presets.

## Use

1. In the Play tab of VibeStrings, "Export to plug-in…", or `python python/tools/export_plugin.py --all`. The files go to the folder `instruments` at the root of the repository, unless another one is chosen.
2. Load the plug-in on an instrument track, press "Open…" and choose the `.vsinst` file, or drop it on the window. `<`, `>` and the list go through the
   other instruments of the same folder.

The session of the host holds the whole instrument (0.3 to 1 MB): it opens on another computer without the file.

| Control | MIDI | Meaning |
|---|---|---|
| Articulation | Silent keys, green on the keyboard of the window, from a C under the lowest note | Those of the instrument. For the bow: "Arco legato" slurs one line, the top note of the chords; "Arco sustain" detaches each note and plays double stops |
| Dynamics | 1, bowed | Far left: the level follows the velocity. Else the control sets the level, and the velocity the attack only. In both cases the bow catches the string at the start of the notes above velocity 96, more and more up to 127 |
| Vibrato, its rate | 77 and 76; 1 and 76 for the plucked ones | Half way: the usual vibrato of a bowed instrument, and the usual rate. On a bowed open string, a finger vibrates on the string beside it |
| Bow place | 74 | Left: near the bridge. Right: over the fingerboard |
| Pickups, their volumes, tone, knob | | The passive circuit of an electric instrument, computed: the knobs act on each other |
| Round robin (R. robin) | | How much each note differs from the last one, see below |
| Sustainer | | Electric guitars and basses: an electromagnet held over one string, see below |
| Mute | | Bowed instruments: off, or on the bridge (con sordino), see below. No usual controller: a right click assigns one, on from 64 |
| Player | | Who plays: the seed of the musician, see below. Another one for each new track |
| Players, humanize, together | | Bowed instruments: 1 to 16 musicians on the same part, and how freely they play, see below |
| Room, its level, microphones, seat | | See below |
| Bend range | Pitch wheel | Two semitones at most. The keyboards do not bend |
| Volume | 7 | Of the output |
| | 64, 66, 67 | Sustain: holds the keys that are played, and frees no other string; sostenuto and soft for the piano |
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

### Round robin

There are no recordings to alternate here: each attack is made again, a little differently. At 50 %, the default, a repeated note changes by about 0.2 to 0.6 dB, and its partials by 0.3 to 2 dB; at 100 % by about twice as much; at 0 the
same key always makes the same gesture, as before. What changes:

| Instruments | At each note |
|---|---|
| Plucked | Force, direction, time that the string takes to slip off; place, for the fretless and slapped basses only |
| Bowed | Force, speed, place and first moment of the stroke; the pitch of stopped notes, by about one cent |
| Piano | Speed of the hammer, hardness of the felt |
| Harpsichord | Speed of the jack, force of each quill |

The pitch of the others does not move, or by less than one cent, and no note comes late. Sessions made before the round robin open with it at 0. Two renders of the same piece are no longer the same to the last bit.

### Players

Each track has its own player: *Player* is a number, drawn when the plug-in is put on a track and kept by the session. "Someone else" draws another one, and the host can set it, from 1 to 9999.

- **Bowed instruments**, alone or in a section: the number decides the instrument of the musician (body and open strings a little different), the bow, the vibrato, the tuning, the level, and how all of it wanders from note to note.
  Four tracks of one player each make a quartet of four people. *Humanize* scales all of it: 0 is exact, 100 % usual, 200 % the most. At 100 %, one note of a violin changes by 2 dB and 5 cents (standard deviations over 6 players and 12 notes; 7 dB and 14 cents at most).
- **The others**: the number decides the chances of the round robin and of the noise of the keys, so that two guitars never repeat the same accidents.
- **"As in the file"** (0) is the instrument itself, without any person. Sessions made before the players had a number open with it, and sound as they did.
- A copy of a track is the same player: choose "Someone else" on it.

One player alone always starts with the key: moving the attacks of a track would delay what is played by hand.

Each musician of a bowed ensemble is computed: nothing is copied from one to the next. *Humanize* also sets how apart their attacks are, and *Together* how close their attacks are: at the far right they all start at once. The first one starts as the key is pressed, since nobody can play before it, and the others after.
They all play every note: there is no divisi. The level stays about that of one player.

When the ensemble takes more than half of the time that the computer has, fewer musicians play, and the bottom line says how many ("Players 5 of 8"). They come back in a silence. An offline
render of the host always has them all.

### Room and microphones

*Room* puts the players in one of the four rooms of the desktop program, in front of a pair of microphones, a Decca tree or Mid-Side. The plan shows the room from above, the stage at the top:
drag the instrument (gold) or the microphones (white), or type the distances. The walls and the ceiling stop them. *Room level* at 0 dB is the balance of the real room; at the far left only the direct
sound is left. Any of it can change while notes sound: the new place fades in over 50 ms, and the old reverberation ends by itself.

The travel time from the stage, common to all the players, is taken off, so that the room adds no delay under the fingers. A room lowers the level by about 5 dB, to leave space for its peaks. With *Off* and the player "As in the file" the sound is exactly that of the instrument.
There is no spot microphone, see `PATENTS.md` 6.17.

### Mute

The concert mute of the scores: a mass on top of the bridge (6.44 g on the violin, 8, 22 and 44 g on the others), and notes 8 dB softer. It acts on the bow and on the pizzicato, and on all the players.

- The muted body is computed at the export and is in the `.vsinst` file. **Files exported before 2026-12-29, and the sessions that hold them, have none: the menu does not show.** Export the bowed instruments again and open them again.
- The strings keep the tuning of the open instrument. Every other stop of the four instruments was measured: half of the muted bowed notes are within 1.5 cents, 90 % within 4.5, the worst is 8 away.
  For the pizzicato, 1.3, 6.4 and 22 cents; the worst are on the double bass, which is up to 17 cents away without the mute too.
- Putting it on or taking it off changes the instrument, like a change of the number of players: held notes stop. Do it in a silence, as a player does.

### Sustainer

The electromagnet is held by hand over one string, and carries it as long as the key is down: on the fundamental (*On the note*) or on the partials above it (*On a harmonic*, much quieter on the basses). One note
at a time: a new key moves it, slurred if the hand can reach, and the other strings are damped. The notes at the very top of the last string are refused, because there is no room left for it.

Not in the plug-in: divisi, several instruments at once (use several tracks), spot microphones, MPE, aftertouch, and several outputs.

## Build

Visual Studio 2026, CMake 4.2 or newer, and iPlug2 with its VST3 and CLAP SDKs in `dependencies/iPlug2` (never committed; `-DIPLUG2_DIR=` takes another copy).
The standalone application also needs the ASIO SDK of Steinberg in `dependencies/asio` (`-DASIO_SDK_DIR=` for another copy), from the root of the repository:

```powershell
git clone https://github.com/audiosdk/asio dependencies\asio      # tried with commit 496a076
```

```powershell
cd cpp\iplug2
cmake --preset vs2026
cmake --build --preset release      # result in build\plugin\out
```

The preset `vs2026-deploy` also copies the plug-ins to the folders where hosts look for them. LNK1104 or LNK1114 is most often a file still held by the
antivirus or by a host: build again.

The engine is built for AVX2, which processors have had since about 2013; `-DVIBESTRINGS_AVX2=OFF` makes a slower one for the others.

## Installer

One Setup.exe with the VST3, the CLAP, the standalone application and the instruments, made with Inno Setup 6. From the root of the repository, after the build:

```powershell
.venv\Scripts\python.exe python\tools\export_plugin.py --all
& "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" installer\VibeStrings.iss      # result in build\installer
```

It takes every `.vsinst` file of `instruments`, and is not made if there is none. The version is that of `config.h`.

| | For everyone (administrator) | For the current user |
|---|---|---|
| Plug-ins | `C:\Program Files\Common Files\VST3` and `CLAP` | `%LOCALAPPDATA%\Programs\Common\VST3` and `CLAP` |
| Application | `C:\Program Files\VibeStrings` | `%LOCALAPPDATA%\Programs\VibeStrings` |
| Instruments | Public documents, `VibeStrings\Instruments` | Documents, `VibeStrings\Instruments` |

The registry holds the folder of the instruments (`Software\VibeStrings`, `InstrumentsDir`). With no instrument open, or when the folder of the last one is gone, the list, `<`, `>` and "Open…" use it.
Your own exports can be added there: removing VibeStrings leaves them, but a new version replaces the files that have the same names as its own.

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
- **Ensembles.** One complete engine for each musician (`engine/Section.h`), shared among up to half of the cores. The helpers sleep between the blocks.
- **Room.** `engine/Room.h` is the room of Python, to 1e-9 (`tests/test_cpp_room.py`). A new place, or a new number of players, is prepared on the thread of the window or of the timer of the host
  and handed over like an instrument. An offline render prepares it at once, so that two renders are the same.
- **Sessions.** The state has version 3. Older ones open with the room off, one player, no sustainer and no mute: they sound as before. Their window keeps its zoom, not its height.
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

**Ensembles and room (2026-12-28).** The same cloud machine, four cores, blocks of 128, violins with two-note music, one run each.

| Players | No room | Chamber hall | Concert hall |
|---|---|---|---|
| 1 | 0.09 | 0.12 | |
| 4 | 0.19 | | |
| 8 | 0.30 | 0.34 | |
| 10 | | | 0.45 (99 % below 0.68, 2 late blocks of 3750) |
| 16 | | | 0.64 (99 % below 0.91, 3 late) |

On the laptop above (i7-7700HQ, Windows, Visual Studio, other programs open, `--paced`, 10 s, two runs each; the worse one is given). All the players are kept here, which the plug-in would not do:

| Violins | Room | Block | Mean | 99 % of the blocks below | Late |
|---|---|---|---|---|---|
| 1 | none | 128 | 0.21 | 0.45 | 0 of 3750 |
| 1 | concert hall | 128 | 0.27 | 0.98 | 35 (0 in the other run) |
| 4 | none | 128 | 0.36 | 1.08 | 46 (8) |
| 6 | concert hall | 128 | 0.58 | 1.49 | 174 (139) |
| 6 | concert hall | 512 | 0.48 | 0.83 | 1 of 938, one run |
| 8 | concert hall | 512 | 0.69 | 1.66 | 56 (21) |
| 12 | concert hall | 512 | 1.04 | 1.83 | 411 (153) |

On such a computer an ensemble needs blocks of 512, and about six players are the most in real time. An offline render has no limit.

## Before any distribution

The engine is the one that `docs/PATENTS.md` describes: the review asked for there (VS-P06 first) also holds for the plug-in. The installer is not signed: Windows warns before it runs.
The GPL v3 gives those who receive the installer a right to the source code of that version, build scripts included: the repository is public, and each release has a tag on the commit it was built from.

## Licenses

VibeStrings is under the GPL, version 3 only (`LICENSE`). What the binaries contain besides is compatible with it (read at the source on 2026-12-29; not a legal opinion). `installer/licenses` holds the notices.

| Component | License |
|---|---|
| iPlug2, WDL, NanoVG, NanoSVG | zlib, or alike |
| VST3 SDK, CLAP SDK, RtAudio, RtMidi, Yoga | MIT |
| ASIO SDK, `common`: the interface | GPL v3, chosen among the two licenses that Steinberg offers since October 2025 |
| ASIO SDK, `host`: list of the drivers | BSD, three clauses |
| Roboto font | Apache 2.0, compatible with the version 3 of the GPL |

RtAudio, in iPlug2, comes with older copies of the ASIO files (1996 to 2013), which carry no license: `cpp/iplug2/CMakeLists.txt` puts those of the SDK in their place.
One line of the `asio.cpp` of the SDK is changed during the build: a test without which the application stops as soon as ASIO is chosen.
ASIO is a trademark of Steinberg Media Technologies GmbH: its name and logo have their own rules, in the SDK.
