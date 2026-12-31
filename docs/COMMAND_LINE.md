# Command-line tools

Everything that the window does not do, or that is quicker to script. Install VibeStrings first (`install.bat` or `./install.sh`), then run these from the root of the
repository, with the environment active: `.venv\Scripts\activate` on Windows, `. .venv/bin/activate` on Linux.

```sh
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
python python/tools/play_musicxml.py score.mxl staff.wav --staff 1  # plays one: 48 kHz, 24 bits, any instrument (options: --play-with col-legno, --mute on, --humanize 0, --seed 2)
python python/tools/pluck_midi.py piece.mid piece.wav --instrument guitar  # MIDI file, plucked
python python/tools/pluck_midi.py piece.mid piece.wav --instrument single-coils --pickup neck  # electric guitar
python python/tools/render_electric.py electric    # electric guitars and basses, raw signal
python python/tools/render_fretless.py fretless    # fretless bass, strings hitting the board or not
python python/tools/render_slap.py slap            # slap bass, against the same line with the fingers
python python/tools/pluck_midi.py line.mid line.wav --instrument slap-bass  # MIDI file, slapped
python python/tools/render_sustainer.py sustainer.wav  # electric guitars and basses held by an electromagnetic sustainer
python python/tools/render_articulations.py violin violin.wav  # articulations (or: guitar, electric)
python python/tools/render_vibrato.py vibrato.wav     # regular vibrato, then a real hand, on each bowed instrument
python python/tools/piano_midi.py piece.mid piece.wav  # MIDI file, grand piano
python python/tools/render_piano.py prelude piano.wav  # piano: Bach prelude (or: tour)
python python/tools/harpsichord_midi.py piece.mid piece.wav  # MIDI file, harpsichord
python python/tools/render_harpsichord.py tour harpsichord.wav --room  # its registrations (or: prelude)
python python/tools/export_plugin.py violin   # one file for the plug-in, in instruments/ (or: --all)
```

## Ensembles

To play a MIDI file with an ensemble, from one violin to 46 strings: `python python/tools/render_ensemble.py piece.mid piece.wav --ensemble symphonic_strings`, with `--microphones hall_decca_spots` for others than those of the ensemble. The tracks go to the
sections in order (`--parts` changes that). It is computed, not live. `python python/tools/quartet_midi.py piece.mid 17 26` writes a piece to try.

## Installing by hand, for development

```sh
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e "python[dev,gui]"
python -m vibestrings.gui                         # the window
python -m pytest tests
```

- The editors need Tkinter, which comes with Python on Windows (`apt install python3-tk` on Debian and Ubuntu). Without `sounddevice` they work, but silently.
- A MIDI keyboard needs nothing more on Windows; on Linux and macOS, install python-rtmidi: `pip install -e "python[dev,gui,midi]"`.
- On a computer without a display, the tests of the window run under `xvfb-run`, and are skipped otherwise.
- Presets you save go to `VibeStrings/presets` in your home folder, or in the folder named by the environment variable `VIBESTRINGS_HOME`. What is prepared for live playing is kept in `VibeStrings/cache`.
- The automatic tests have run only on Linux, with Python 3.12 and 3.13, NumPy/Numba 0.68 and SciPy 1.18.
