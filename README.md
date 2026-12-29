# VibeStrings reference engine (prototype)

Physical string synthesis in Python/Numba. This revision covers stage 0 (algorithm
choice), stage 1 (string, tension variation, wound strings, fretted and
finger-stopped notes) and first versions of stage 2 (nonlinear pluck) and stage 3 (bridge and modal body), plus a room
reverb reduced from VibeReverb. A first bow (stage 4) plays violin, viola,
cello and double bass strings. A felt hammer (stage 5) plays a grand piano of 88 keys with
its three pedals, and quills play a French harpsichord with three choirs of strings. MIDI files and MusicXML scores can be rendered offline. Two electric guitars and three basses give the raw signal
of their pickups. An electromagnetic sustainer can drive their strings. Fingering is chosen automatically, and articulations (harmonics,
spiccato, tremolo, hammer-ons, bends...) can be played. Ensembles of up to 100 bowed players sit in a room, heard through any number of
microphones (stage 10). A window edits strings, bodies, instruments, ensembles and microphones, saved as presets, and plays them on demand, or live from a MIDI keyboard (stage 8).
Live playing has not been tried yet with a real MIDI keyboard. An instrument can be exported, with all that was computed for it, to one file for
the C++ plug-in: VST3, CLAP and a standalone application with sections of up to 16 players, a room with microphones and an electromagnetic sustainer (`docs/PLUGIN.md`). `docs/ACCEPTANCE.md` says what is done and what is not against the specification.

To install and start the window: `install.bat` then `launch.bat` on Windows, `./install.sh` then `./launch.sh` on Linux. Windows needs
Python 3.10 or newer from python.org; on Linux, the script installs it, with Tkinter and PortAudio, through `sudo` (Debian, Ubuntu, Fedora, Arch, openSUSE; tried on Ubuntu only).
Everything goes to the folder `.venv`; run the install script again after an update that adds a dependency. For development, or by hand:

    python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
    pip install -e "python[dev,gui]"
    python -m vibestrings.gui                         # the editors
    python -m pytest tests
    python python/tools/check_instruments.py --all    # pitch and level of every note
    python python/tools/live_benchmark.py --device    # can this computer play live? load and latency
    python python/tools/render_samples.py samples
    python python/tools/render_room_demo.py room.wav   # dry, then in four rooms
    python python/tools/render_violin.py violin.wav   # violin pizzicato, dry
    python python/tools/render_bowed_violin.py bowed  # bowed violin, dry
    python python/tools/render_bowed_cello.py cello.wav  # bowed and plucked cello, dry
    python python/tools/render_bowed_contrabass.py bass.wav  # bowed and plucked double bass, dry
    python python/tools/render_quartet.py quartet.wav  # string quartet in a small hall
    python python/tools/play_midi.py piece.mid piece.wav --instrument cello --bars 4  # MIDI file, bowed
    python python/tools/play_musicxml.py score.mxl    # lists the staves of a MusicXML score
    python python/tools/play_musicxml.py score.mxl staff.wav --staff 1  # plays one: 48 kHz, 24 bits, any instrument (options: --play-with col-legno, --mute on, --humanize 0)
    python python/tools/pluck_midi.py piece.mid piece.wav --instrument guitar  # MIDI file, plucked
    python python/tools/pluck_midi.py piece.mid piece.wav --instrument single-coils --pickup neck  # electric guitar
    python python/tools/render_electric.py electric    # electric guitars and basses, raw signal
    python python/tools/render_fretless.py fretless    # fretless bass, strings hitting the board or not
    python python/tools/render_slap.py slap            # slap bass, against the same line with the fingers
    python python/tools/pluck_midi.py line.mid line.wav --instrument slap-bass  # MIDI file, slapped
    python python/tools/render_sustainer.py sustainer.wav  # the same with an electromagnetic sustainer
    python python/tools/render_articulations.py violin violin.wav  # articulations (or: guitar, electric)
    python python/tools/render_vibrato.py vibrato.wav     # regular vibrato, then a real hand, on each bowed instrument
    python python/tools/piano_midi.py piece.mid piece.wav  # MIDI file, grand piano
    python python/tools/render_piano.py prelude piano.wav  # piano: Bach prelude (or: tour)
    python python/tools/harpsichord_midi.py piece.mid piece.wav  # MIDI file, harpsichord
    python python/tools/render_harpsichord.py tour harpsichord.wav --room  # its registrations (or: prelude)

    python python/tools/export_plugin.py violin   # one file for the plug-in, in instruments/ (or: --all)

To play live, choose an instrument in the "Play" tab, press Start, and play with a MIDI keyboard, the mouse or the keys of the computer. The first start of an
instrument prepares it, for up to a minute and a half; the result is kept in `VibeStrings/cache`. Windows needs nothing more for MIDI; on Linux and
macOS, install python-rtmidi: `pip install -e "python[dev,gui,midi]"`.

To play a MIDI file with an ensemble, from one violin to 46 strings: `python python/tools/render_ensemble.py piece.mid piece.wav --ensemble symphonic_strings`, with `--microphones hall_decca_spots` for others than those of the ensemble. The tracks go to the
sections in order (`--parts` changes that). It is computed, not live. `python python/tools/quartet_midi.py piece.mid 17 26` writes a piece to try.

The editors need Tkinter, which comes with Python on Windows (`apt install python3-tk` on Debian and Ubuntu). Without
`sounddevice` they work, but silently. Presets you save go to `VibeStrings/presets` in your home folder, or in the folder named
by the environment variable `VIBESTRINGS_HOME`. On a computer without a display, the tests of the window run under `xvfb-run`,
and are skipped otherwise.

Tested only on Linux, Python 3.12 and 3.13, NumPy/Numba 0.68, SciPy 1.18.

- `docs/ALGORITHMS.md`: equations, sources, measured results and known limits.
- `docs/DECISIONS.md`: choices made, and the ones still open.
- `docs/VibeStrings_Cahier_des_charges_v0.0.1.md`: functional specification (French).
- `docs/ARCHITECTURE.md`: proposed software and DSP architecture.
- `docs/PRESETS.md`: the preset files and the editors.
- `docs/PLUGIN.md`: the plug-in, its C++ engine in `cpp/`, and how to build them.
- `docs/PLUGIN_FILE.md`: the instrument file of the plug-in.
- `docs/PATENTS.md`: patent screening and review gates.
- `samples/`: listening samples rendered by the current code.
- `presets/strings/`: string definitions. `provenance` says which values are
  published and which are assumed.
- `presets/bodies/`, `presets/instruments/`: the 10 bodies and 14 instruments of the engine, in `presets/ensembles/` 5 ensembles, and in `presets/microphones/` 9 arrays, written by
  `python python/tools/build_presets.py` from the definitions in the code.

License: GNU General Public License, version 3 only (`LICENSE`, SPDX `GPL-3.0-only`). The libraries of the plug-in keep their own licenses, all compatible with it: `installer/licenses`.
