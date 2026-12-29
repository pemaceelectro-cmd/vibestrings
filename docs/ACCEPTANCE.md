# State against the specification (stage 12, 2026-12-28)

What `docs/VibeStrings_Cahier_des_charges_v0.0.1.md` asks (sections 19 and 21), and where the project stands. "Partly" and "no" say what is missing.
The figures come from `docs/ALGORITHMS.md` and `docs/PLUGIN.md`, where the conditions of each measure are given.

## Acceptance criteria (section 21)

| Criterion | State | |
|---|---|---|
| Common physical engine, waveguides, double precision, any sample rate | yes | The strings are in double precision. The plug-in computes the bodies in single precision: over 90 dB under the sound |
| Transverse (two directions), longitudinal and torsional waves, coupling | partly | Longitudinal waves on the piano only. Torsion under the bow |
| Bow, pluck, hammer, sustainer; articulations | yes | Ensembles play few articulations offline |
| Independent modal bodies and sympathetic strings | yes | |
| Calibration under 1 cent | partly | On 14 instruments, over 95 % of the notes with a neck; see "Tuning by ear" in ALGORITHMS.md for those that are not |
| Modes and parameters set from authorised measurements | partly | Done by hand and with tools for the bodies and the piano. Automatic extraction from an impulse response is held back by `PATENTS.md` |
| Tunings, temperaments, Scala, fingering, polyphony | partly | No import of Scala files. Temperaments on the harpsichord only |
| MIDI, CC1, MIDI Learn, keyswitches | yes | Never tried with a real MIDI keyboard |
| Tkinter window: zoom, editors, keyboard, oscilloscope, undo | partly | No oscilloscope |
| Documented JSON formats and presets | yes | `PRESETS.md` |
| Ensembles: 3D seats, 2D view, independent musicians, profiles | yes | In the plug-in: one bowed section of 1 to 16 |
| Divisi, layouts, 46 players | yes | Offline only: too heavy in real time, and there is no live divisi, see `PATENTS.md` 6.16 |
| Room with one common late network, microphones, stereo mix | yes | In the plug-in without spot microphones, see `PATENTS.md` 6.17 |
| Four quality levels, adaptive oversampling, load management | no | One quality. Strings at rest are not computed, and the keyboards let their weakest strings go when the load is high |
| CPU and latency measures, automatic tests, documentation in English | yes | |
| Distribution that respects licenses | no | GPL v3, with compatible libraries (`PLUGIN.md`, "Licenses"); but `PATENTS.md` asks for a professional review first |
| C++ engine and plug-in formats | partly | VST3, CLAP and standalone on Windows. No divisi, no orchestra, no spot microphone |

## Tests (section 19.1)

| | State | Where |
|---|---|---|
| T01 ideal string | yes | `test_string.py` |
| T02 tuning under 1 cent, every note | partly | `test_live.py` on small instruments, `tools/check_instruments.py` on the whole ones |
| T03 dispersion, T04 losses | yes | `test_string.py` |
| T05 stability | yes | All, and `cpp/tests/stress.cpp` |
| T06 bow | yes | `test_bow.py`, `test_cpp_engine.py` |
| T07 pluck and hammer | yes | `test_string.py`, `test_piano.py` |
| T08 sympathetic strings, T09 body | yes | `test_bridge.py`, `test_body_measurements.py` |
| T10 modes from an impulse response | no | Not written, see `PATENTS.md` |
| T11 legato | yes | `test_live.py`, `test_performance.py` |
| T12 block size, T13 rate | yes | `test_cpp_engine.py` |
| T14 adaptive quality, sleep | partly | Sleep and wake-up only (`test_piano.py`) |
| T15 tunings and Scala | partly | No Scala |
| T16 pickups | yes | `test_electric.py` |

Benchmarks (19.3): soloists are measured in `PLUGIN.md`, ensembles offline in `ALGORITHMS.md`. Sections of up to 16 violins in real time are in `PLUGIN.md` too; 46 players in real time were not tried.
