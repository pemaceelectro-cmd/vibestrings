# Algorithms (stages 0 to 4, hammer and piano, harpsichord, electric instruments, room reverb, eleventh version)

SI units, float64. Wave convention at a termination: `v = a + b`, `F = Z0 (a - b)`,
`a` arriving, `b` leaving.

## String

- **Tuning law.** `f_n = n f_1 sqrt((1 + B n^2)/(1 + B))`, `B = pi^2 EI / (T L^2)`.
  Tension is solved from `f_1`, length and linear density.
- **Propagation.** Two directional delay lines per transverse axis, split at the
  contact point. The nut is rigid; dispersion, loss and fractional delay are lumped there.
- **Fractional delay.** Lagrange, order 5, fractional part kept in [2, 3] samples, where
  the gain never exceeds 1 (checked numerically). It is recomputed at each sample.
- **Dispersion.** Cascade of up to 24 second-order allpass sections, each with its own
  poles. Starting poles come from the Abel and Smith band splitting (each section covers
  2 pi of group-delay area); least squares then minimise the error in cents on the
  partials (up to number 60 or 9 kHz). Sections are added until the worst error is
  under 1 cent; the presets need 1 to 17 at 48 kHz.
- **Losses.** Loss factor `eta(f) = (1 - lambda) eta_F + eta_air(f) + lambda eta_B`,
  with `lambda = B n^2/(1 + B n^2)`. A 17, 25 or
  33-tap symmetric FIR (longer for longer periods) is fitted to the
  round-trip gain by linear programming, with its own gain <= 1 as a constraint. The
  bound applies to the FIR alone: the interpolator moves with tension, so relying on
  its damping at rest made an early version unstable. The bound is enforced by adding
  the points that violate it and solving again, not by rescaling the result.
- **Pitch.** The total delay is solved so that the loop phase at `f_1` is exactly one
  turn, bridge phase included. Pitch is then measured on the rendered signal.

## Fretted and finger-stopped notes

`string.stopped(f0, by="fret" or "finger")` gives the same string at the same tension,
shortened. The stop is placed by default exactly where the stiff string sounds at `f0`,
so the note is in tune. `offset`, in metres, moves it on purpose: positive towards the
bridge, which raises the pitch. The distance from the nut is
`open.length - note.length`. It differs from the usual fret rule, which ignores
stiffness, by about 0.2 mm at most on the presets (frets 1 to 24).

The dispersion filter is designed again for each stopped length, since a shorter string
has a larger `B`. A fret keeps the losses of the open string. A bare finger triples
`eta_friction` (Mansour et al. 2016).

## Tension variation

Mean elongation is `sum(a^2) / (2 c fs)`, summed over the last round trip of waves
arriving at the bridge (both axes). Then `dT = EA * elongation / L`, and the round trip
is shortened by `period * dT / (2 T)`. The sum over one full period, then a smoothing over
two periods, remove the ripple at twice the string frequency, so the model gives the
pitch glide only. Without the smoothing, very hard repeated plucks could gain energy. The shortening is
limited to 8 % of the period; limiter hits are counted.

## Wound strings

`model/wound.py` computes effective properties from the core and the windings:

- mass: core plus each close-wound layer, `rho pi^2 d (D + d)/4` for wire and
  `rho pi t (D + t)` for flat ribbon;
- axial stiffness: core only, since windings carry under 1 % of the tension (Kemp 2017);
- bending stiffness: core times a factor (1.4 here; Kemp 2020 fits 1.3 to 1.6);
- cores: round, hexagonal (gauge across flats) or stranded, with a fill and a cohesion
  parameter for nylon floss.

A preset with a `construction` block uses this. Cello strings keep their published
measured values. A measured open-string `inharmonicity` can be given next to the
construction; it then replaces the computed bending stiffness (used for wound nylon,
where the computed value was 1.5 to 4.5 times too low). Damping of windings is not predicted: `eta_friction` and `eta_bending`
are given per string.

## Inharmonicity against published measurements

Partials are deliberately not harmonic: they follow the stiffness of each string.
"Within 1 cent" in this document means within 1 cent of that stretched law. `B` for open
strings, and the stretch of partial 20 above the exact harmonic:

| String | B, model | B, published | Partial 20, model |
|---|---|---|---|
| Nylon E4 / B3 / G3 | 4.6e-5 / 7.8e-5 / 1.6e-4 | 4.1e-5 / 6.6e-5 / 1.3e-4 | 16 / 27 / 53 cents |
| Wound nylon D3 / A2 / E2 (fitted) | 1.6e-5 / 1.4e-5 / 1.8e-5 | same | 6 / 5 / 6 cents |
| Steel E4 / B3 | 1.9e-5 / 6.1e-5 | 1.1e-5 to 1.5e-5 / 2.9e-5 to 5.0e-5 | 7 / 21 cents |
| Wound steel D3 | 4.8e-5 | 4.5e-5 to 5.3e-5 | 16 cents |
| Wound steel A2 | 8.5e-5 | 6.5e-5 to 9.0e-5 | 29 cents |
| Wound steel E2 | 1.5e-4 | 1.1e-4 to 1.6e-4 | 50 cents |

For a five-string bass B string (Kemp 2020), measurements give about 100 cents at partial
10 on fret 12 and at partial 6 on fret 21; the construction model gives 120 and 116. No
published `B` for a bass E string was found that could be relied on.

`B` grows as 1/L^2 on a stopped string: it is four times larger at fret 12.

## Pluck

Contact acts along the pull direction, never pulls back, and follows
`F = K d^p (1 + h dd/dt)`: `p` = 2 for the finger, 1.5 for nail and pick. It is solved
with the string at each sample by Newton steps with bisection, 60 at most; failures are
counted. When the force reaches the chosen force F0, the string slips off in
`2 Z0 w (F0/2.5 N)^(1/p) / (0.13 F0)`, so harder plucks release faster and sound
brighter. This slip law is our own simplification, with `w` set so that durations agree
with published ones: about 0.5 ms for guitar, 1.2 to 6.1 ms for harp. Stiffness and
damping values are assumed.

**Pizzicato of the violin family** (`PIZZICATO`). The release time grows with the impedance of the string, so the usual fingertip left
these heavy strings in 1 to 8 ms, against 0.5 ms on a guitar: almost nothing was heard above 1 kHz. The slip is now 0.12 mm instead of 0.6, set on recorded
pizzicati (VSCO 2 Community Edition, CC0, two dynamics; only levels were compared). Level of the first 0.6 s against the
recordings, whole note as reference, median over eight pitches, with slips of 0.6, 0.14 and 0.10 mm:

| | 1 to 2 kHz | 2 to 4 kHz |
|---|---|---|
| Violin | -9 / -2 / -1 dB | -17 / -6 / -5 dB |
| Cello | -16 / -6 / -2 dB | -15 / -9 / -5 dB |
| Double bass | -17 / -18 / -12 dB | -40 / -45 / -45 dB |

Single notes scatter by 10 dB. The double bass stays too dull, above all above 2 kHz: the noise of the finger and of the string on the
fingerboard is not modelled. The viola has no recordings to compare with; it follows the violin.

A damper is a resistance at the contact point.

## Bow

`exciters/bow.py`, solved in `dsp/string_kernel.py` at each sample.

- **Friction.** The string sticks to the hair while the force this takes is below
  `mu(T) N`; otherwise it slips and the force is `mu(T) N` against the slip. `T` is the
  temperature of the rosin at the contact: friction work heats it, the string and fresh
  rosin cool it. So friction depends on what happened just before, not on speed alone.
  `mu(T)` is deduced from the friction measured in steady sliding,
  `0.4 exp(-v/0.01) + 0.45 exp(-v/0.1) + 0.35` (Smith and Woodhouse). In the comparison
  published by Galluzzo, Woodhouse and Mansour, this kind of model came closest to
  measured strings, ahead of friction that depends on speed.
- **Our reduction.** One heat balance with a mean flux, instead of the published
  conduction calculation. Contact radius (250 um at 1 N) and rosin layer (1 um) are
  published; heat capacity and conductivity of rosin are assumed.
- **Width.** Flat hair covers 10 mm of string (the width given for violin and cello bows by
  Woodhouse). It is split into groups one sample of wave travel apart: at 96 kHz, about 9
  on the violin G string and 3 to 5 on the A and E, the outer ones partly filled. Each group
  has its own friction, temperature and hair stretch, and adds its force to the waves
  that pass under it. Some groups can then slip while others stick. Pressure is even across the
  width. `BowStroke(width=...)` uses less hair, as when the bow is tilted.
- **Solution.** The temperature used is that of the sample before. Twisting is shared by all
  groups, so their forces are solved together: one unknown, their sum, and always exactly
  one solution. The force never drives the slip.
- **Torsion.** The bow also twists the string. Each bowed string has two more delay lines,
  with a one-pole loss at the nut. Speed and impedance ratios (5.2 and 3.3) are those of
  a measured cello D string, except for the violin E, computed as a solid steel wire.
- **Hair.** Each group is held by a spring and a damper in parallel, as in the published
  finite-width models. The values follow from the hair: wave impedance 10 N s/m, wave speed
  2300 m/s, 0.30 m of hair on each side (assumed, bow near its middle). Friction varies by 3 %
  (standard deviation) every 0.2 mm along the hair: assumed, it gives the bow noise. The violin has 10 %, the viola and the cello 9 %, the double bass 6 % (`hair_roughness`), set on recorded notes, see the noise of the bow below.
- **Gestures.** A `BowStroke` is a list of (time, speed, force) points; the sign of the speed is the
  direction. A `PitchCurve` moves the finger: vibrato, slurs and slides change the delay
  while the string keeps vibrating, from 200 cents below to 1500 above the prepared note.

Bowed notes go flat when the bow is heavy, as real ones do. `render_bowed_violin.py`
corrects the finger as a player does by ear: it plays the phrase once, measures each note, then
plays it again.

Steady regimes, bow speed 0.25 m/s, first finger, rigid support, 96 kHz (pitch in cents):

| String, distance to bridge | Single contact point | 10 mm of hair |
|---|---|---|
| G, 9 % of the length, 1.05 N | -22 cents | 0 cents |
| G, 9 %, 1.7 N | rough | -6 cents, regular |
| A, 6 % | regular from 0.4 to 2.9 N | regular from 0.4 to 2.9 N, steadier pitch |
| A, 9 % | regular up to 0.2 N, then less and less | regular up to 1.7 N |
| A, 13 % | regular up to 0.6 N, -20 cents | regular up to 1 N, -27 cents |

Below these forces the string slips several times per period; far above, it is rough or hardly
sounds. Players use about 0.5 to 2 N at 0.2 to 0.4 m/s (Askenfelt): with its width, the bow
now covers most of that range on a single string. On the violin body the
limit is lower for the G string, about 1 N at 9 %. Single notes there settle in about 15 to 100 ms at the
demo's forces.

The demo violinist (`tools/render_bowed_violin.py`) plays with 0.60, 0.55, 0.30 and 0.23 N on the
G, D, A and E strings at level 1, less in high positions, forms the notes in 25 ms on the E string and in up to 71 on the G string, and stops the
bow when it leaves for another string. These were tuned to reduce scratching, measured as the
sound above 1.5 kHz that does not repeat from one period to the next: about 3 dB less in the
slow phrase and 4 dB less in the fast one than with the first settings (0.70 to 0.40 N, 35 ms).
Much lighter forces scratch less still, but fast notes then slip several times per period.

**Attack of the low strings.** Thick strings accept only a slower start of the bow (Guettler, see the sources). With 25 ms on all strings,
the open G of the violin was irregular for 0.3 s on average and up to 0.6 s when played alone and loud, up to 30 cents flat. The time to reach the speed
now grows as (pitch of the highest string / pitch of the string)^0.85 on the violin (`attack_growth`): 71, 50, 35 and 25 ms. The open G settles in
0.08 s on average, 0.18 s at worst over ten velocities. The exponent was set by measuring the periodicity, not on recordings. Less force
instead made the note jump to the octave. Left as they are: a stopped G sharp or A on that string at the highest velocities, which can still
break up now and then, and the other instruments, where a slower start changed little (viola, double bass) or only the lowest string (cello).

**Notes played again, live.** A bow that starts at rest on a string that still rings fights with it: the low strings of the violin scratched again, whatever the
attack time. The bow now comes back at up to 0.7 of its speed, less as the silence gets longer (time constant 0.08 s), and goes on in the direction of
the last stroke when the silence is under 0.2 s, since the string still moves with it. On a silent string it starts at rest: a moving bow slips twice per
period there, and the note jumps to the octave. These values were set on the model, by the periodicity of the sound and the slips under the hair, not measured on players.
Irregular share of the time between 60 and 220 ms, eight detached notes on the G and D strings, 20 / 35 / 50 / 75 / 100 ms of silence: 20 / 10 / 11 / 14 / 17 % with
one attack for all strings, 12 / 8 / 8 / 7 / 8 % with slower low strings, 0.4 / 5 / 4 / 3 / 6 % with both. The rest is mostly in loud notes. The A and E strings were clean before and stay so.
The viola, the cello and the double bass use it too.

**Start on a silent string, double bass.** A bow at rest at first lets the thick strings scratch before they settle. The bow of the double bass now lands with 0.3 of its speed and
half its force (`landing`), and presses the A string with 2.2 N instead of 1.8. Share of the time between 60 and 350 ms when a period does not look like the next one (correlation under 0.9),
five stops, velocities 55 to 120; first note, then the same one again after 30 and 150 ms of silence: E string 20 / 2 / 20 % before, 6 / 2 / 7 % after; A string 6 / 1 / 5 % and 2 / 0 / 1 %. None
of these notes jumps to the octave. With a landing at 0.3 of the force, 10 to 15 % of the notes did, and with 0.5 of the speed up to 35 %.
On the cello, the viola and the violin the gain is small or none: they keep their start at rest.

**Shortest attack, live and MIDI files.** A louder note has a faster bow, and the attack was also made shorter, so the string was started much faster, and scratched. `least_attack_s`,
per string, is a time under which the bow never reaches its speed. A thick string also needs less force than was given at first: too much makes the first periods irregular. Both were set on the model by
counting the attacks that take more than 0.1 s (or seven periods) to become periodic, then checked on other notes and velocities, eight detached notes, 20 to 150 ms of silence:

| Lowest string | Shortest attack | Force, before and after | Slow attacks of repeated notes | First notes | Time at the octave, held notes |
|---|---|---|---|---|---|
| Violin | 160 ms (D string 85) | 0.75, 0.38 N | 20 %, 1 % | 25 %, 8 % | 0, 0 |
| Viola | 180 ms (then 110, 80) | 1.30, 0.65 N | 56 %, 3 % | 75 %, 0 % | 0, 0 |
| Cello | 200 ms (then 130, 100, 80) | 1.00, 0.60 N | 51 %, 10 % | 79 %, 67 % | 4 %, 1 % |
| Double bass | 300 ms (then 190, 140, 100) | 3.0, 1.7 N | 35 %, 4 % | 42 %, 58 % | 15 %, 1 % |

Three notes, velocities 50 to 127, silences of 30 and 150 ms; the last column is on six notes. A light bow slips more easily twice per period, and the note then sounds an octave higher: with 1.5 N at 14 cm from the bridge
a held low G sharp of the double bass did so at nearly every velocity. A periodic note is not enough as a check: the slips under the hair must not repeat at half the period. The bow on that string is now at 19 cm, where a light one holds the
fundamental. The D and G strings of the double bass go from about 50 % of slow attacks to 12 and 4 %, the A string from 36 to 15; its bow no longer lands moving on a silent string.
The first note on the lowest string of the double bass is not better (42 and 58 %). On the lowest strings of the cello and the
double bass a second, smaller slip per period stays frequent, before as after. Held notes on the lowest string keep
their level within 2 dB on average, but notes of 0.12 s are softer, since the bow has no time to reach its speed: by 4 dB on average, 8 on the cello. The velocity no longer sharpens the attack on these strings, only its force.
The times are gestures of this model, not measured on players.

**Grip of loud notes, live and MIDI files.** With these settings a loud note was only louder: its start was as smooth as that of a soft one. Above velocity 96 the bow now catches the string. The attack gets shorter, down to
half at velocity 127, even under the shortest attack, and the bow reaches its speed with an extra force, `grip` times the usual one, that it lets go in 30 ms. Both grow linearly with the velocity; up to 96 nothing changes, to the
last bit. Slurred notes, spiccato, tremolo and harmonics do not have it. The extra force is set per string: 0.8, 0.8, 3 and 4 on the violin, 0.8, 0.8, 1.2 and 3.5 on the viola, 0.6, 0.8, 0.9 and 0.5 on the cello, 0.8, 0.8,
0.8 and 0.6 on the double bass. The thin strings of the violin and viola settle within 20 ms, and need more for the scratch to be heard.
At velocity 127, single notes, nine per string, before and after:

| | First 80 ms, level | The same, high frequencies | Time to become periodic |
|---|---|---|---|
| Violin, G and D | +8 and +2 dB | +6 and +3 dB | 57 to 44, 50 to 49 ms |
| Violin, A and E | 0 and +2 dB | +1 and 0 dB | 18 to 43, 14 to 29 ms |
| Viola, from C to A | +5, +4, +2, 0 dB | +6, +4, +3, 0 dB | 91 to 98, 51 to 53, 31 to 33, 22 to 42 ms |
| Cello, from C to A | +4, +5, +5, +3 dB | +8, +6, +4, +2 dB | 86 to 106, 67 to 77, 48 to 51, 56 to 50 ms |
| Double bass, from E to G | +5, +5, +5, +3 dB | +8, +6, +4, +5 dB | 146 to 177, 96 to 102, 70 to 85, 57 to 70 ms |

Levels are relative to the held note. Guettler gives about 50 ms of scratch as accepted on the violin. The cost is on repeated notes of the low strings: the irregular share of the time between 60 and 220 ms goes from 10 to 23 % on the G string
of the cello and from 50 to 66 % on the E string of the double bass, at velocity 127. Some notes also settle on another of their regimes, up to 17 cents away, as they already did from one velocity to the next. The values are set on the model, not measured on players.

## Hammer

`exciters/hammer.py`, solved in `dsp/string_kernel.py`. The hammer is a free mass `M` that arrives at a given
speed and touches one to three strings through its felt. On each string `F = K d^p (1 + h dd/dt)`, never adhesive;
`M dv/dt = -sum(F)`. The hammer speed and all the forces are solved at the same sample (trapezoidal rule), by Newton
steps kept inside a bracket: the forces grow with the hammer speed, so there is one solution. The rebound and the contacts
that follow, when waves come back in the bass, are not programmed. The hammer is forgotten once it falls back 1 mm
from its strings.

| Key, 1.5 m/s | A0 | D#1 | C2 | C3 | C4 | C5 | C6 | C7 | A7 |
|---|---|---|---|---|---|---|---|---|---|
| Last contact, ms | 2.4 | 5.5 | 3.3 | 2.9 | 2.1 | 1.7 | 1.2 | 0.7 | 0.4 |
| Peak force, N, all strings | 22 | 20 | 23 | 15 | 20 | 23 | 14 | 15 | 16 |

Askenfelt and Jansson measured about 4 ms in the bass and less than 1 ms at the top, and on C4 about 20 % more or less from
piano to fortissimo; the model gives 18 % more at 0.5 m/s and 10 % less at 4 m/s.

## Piano

`model/piano.py` gives the 88 keys, `piano_like_body` the soundboard, `tools/piano_midi.py` plays.

- **Strings.** Length, core, mass and tension of five keys of a Steinway D are published (D#1, C2, F3, C#5, G6: Chabassier,
  Chaigne and Joly, table III). The others are interpolated. Assumed: 2.01 m for A0, one string up to E1, two up to A1,
  three above, plain strings from F2, tensions of the double strings, all loss factors.
- **Inharmonicity** follows from these dimensions. Against the recorded notes of another piano (Yamaha C5): within 20 %
  from C3 to C6 except F#2 (30 % low); in the bass it is 2 to 3 times lower. The C5 is shorter (about 2 m against 2.74 m).
- **Hammers.** Mass, `K` and `p` of the same table. The five felts scatter a lot, so straight lines are fitted along the
  keyboard. From C5 up they are corrected: with the plain lines the hammer stayed a whole period or more on the string and cancelled
  the fundamental of some notes (A#6 30 dB too weak). The hammers are lighter (0.23 times at F#6, 0.18 at the top), and their felt is soft when it is hardly pressed but stiffens
  faster (`p` = 4.5 around C6). This makes the treble brighter when it is played louder, as on the recorded notes. Mean of A5, C6, D#6 and F#6, level of a partial against
  the fundamental, soft / medium / loud: second partial -29 / -21 / -16 dB, recorded -26 / -18 / -12, and -27 / -27 / -25 with the hammers used before; third partial
  -54 / -32 / -23, recorded -42 / -36 / -23, before -31 / -31 / -32. The light masses are assumed: they stand for all that this hammer does not have (width, shank). Felt damping `h` = 0.10 s/m is assumed. The strike point is 12 to 13 % of the length, as published.
- **Unisons.** Strings are 0.5 cent apart (assumed; 0.35 from D#6 up) and always the same for a key. They push the
  bridge together, then drift apart: the fast then slow decay described by Weinreich comes from this.
- **Tuning.** Octaves are stretched on the partials of the strings: -3 cents at A0, 0 at A4, 16 at C7, 33 at C8. The bridge pulls strings that
  move together more than one alone, so `unison_offsets` puts the mean of partials 1 to 5 in tune. Seven keys tested: within 2.5 cents.
- **Soundboard.** Below 1160 Hz, modes of a clamped plate with the density (0.05 per Hz and 1.26 m2) and losses (about 2.3 %)
  measured by Ege, Boutillon and Rebillat. Above, where they found that waves run between the ribs, twelve spaces have their own modes,
  one per 250 Hz at 2.5 kHz, felt by the strings near them. Only the motion perpendicular to the board is coupled.
- **Mobility.** 1e-3 s/kg on average at 150 Hz, near the boards measured by others, falling to 3e-4 at 600 Hz and 1e-4 at 2 kHz. A factor per key (`PIANO_EASE`), from 0.8 in the
  bass to 6 at the top, makes the bridge easier to move for the treble: without it the partials of the recorded notes fell about twice as fast from A3 up. In the first quarter
  of a second, between 2.5 and 4 kHz for example: 46 dB/s at A4 and 52 at A5, recorded 52 and 54, before 28 and 26.
- **Narrow treble.** The strings of the treble hardly move the board at low frequency: a factor 1 / (1 + (f_n / f)^4) on the modes, f_n from 70 Hz at C3 to
  3.5 kHz at the top, and the shapes of a beam clamped at its ends. The form and `f_n` are assumed. With a square instead of the fourth power, the easier bridge gave every note
  of the middle the same thump at 100 to 160 Hz, 7 to 9 dB over the recorded notes; it is now about 6 dB under them.
- **Radiation** is the pressure of each mode at two microphones 35 cm above the board (places assumed), summed over its shape, so the sound is in stereo.
  A few modes near a node of the board made neighbouring keys jump by up to 10 dB. `tools/voice_piano.py` corrects the radiation of each mode, in and out of phase, so that the partials
  of the 88 keys follow smooth curves of level along the keyboard; the result is written in `resonators/piano_voicing.py`. The curves are set on notes A0 to C8 of the
  Salamander Grand Piano (Yamaha C5, A. Holm, CC BY 3.0, microphones close to the strings). Only levels, decays and partial frequencies were measured: no sound is used
  and nothing is converted into modes. Level of a key around its four neighbours at mezzo forte: 1.7 dB rms, 4.4 at most, against 3 and 11 without the correction. With the first hammers it was 1.5 and 4.1: the new ones are a little less even, A5 above all (4 dB weak), and more correction spoils the partials.
  The two microphones are about 1.8 rad apart, in a direction that turns with frequency: correlation 0.5 on average over the keys, 0.2 on the recorded notes (-0.8 to 0.7).
- **Waves along the strings** (`axial_step`, keys up to F4). The transverse motion stretches the string: `T = EA (du/dx + y'^2 / 2)`. The square of the slope,
  mean over cells of one sample of longitudinal travel, feeds a small second waveguide with fixed ends (time constant 0.1 s, after Bank and Sujbert).
  This gives the phantom partials, at sums and doubles of the frequencies of the partials and strongest near the longitudinal modes, and their growth with the square of the level.
  The slope is read in the waves that reach the bridge, one period long, so these waves are late by half a period (18 ms at A0, 4 ms at C3). They push the bridge
  across the board through a first-order high-pass at 1 kHz (rocking the bridge moves the board less at long wavelengths), with 0.8 of the change of tension for the wound strings and 0.15 for
  the plain ones: assumed, set on the phantom partials of five recorded notes. Between 0.6 and 2.2 kHz these are 4 dB too weak on average at forte (from 19 below to 11 above) and
  12 dB at mezzo forte. They take no energy from the transverse motion. Longitudinal modes fall within half a sample of travel, up to 8 % at F4.
- **Noise of the keys** (`exciters/action_noise.py`). The key hits its bottom, then the damper lands and the key comes back on its rest. About 130 damped modes from 28 Hz to 3.8 kHz, at frequencies
  drawn once, each key with its own shares and small changes at each blow. Level per band is given for seven keys, from the floor between the partials of recorded notes, and interpolated; level in proportion to the
  hammer speed as on three nuances. A first version used the spectrum of the top octave for all keys: up to 27 dB too much above 1.8 kHz in the bass, and it rang too long. Noise against the note, A-weighted,
  first 0.1 s at mezzo forte, seven keys from E2 to G7: 15 to 30 dB under it, against 2 to 18 before; from 50 to 250 ms, 31 to 39 dB under it. The key bottom comes 12 ms after the blow when soft, with it from mezzo forte on
  (after Askenfelt and Jansson, values assumed; a real key is there up to 3 ms before a loud blow, left out because of `docs/PATENTS.md`, VS-P08). The release noise has the spectrum of recorded releases, 10 to 25 dB under the
  key bottom; its level comes from the settings of a sampler, not from a measurement. The noise is added to the sound and does not shake the strings. `render(noise=0)` leaves it out.
- **Dampers** take a share of the wave at each round trip (60 dB in 0.5 s in the bass to 0.12 s at F6, assumed), equal for all
  partials. No damper above F6. Sustain, sostenuto and una corda pedals; the last one strikes two strings of three.
- **One run.** A piece is one run of the whole instrument, so a key can be struck again while its strings move, and
  free strings ring with the pedal. Keys that are not struck have one string each.
- **Two rates.** The soundboard, the hammers and the keys below 65 (C#6) run at 48 kHz, the strings above at 96 kHz (`fast=`), as their
  loops are too short at 48. They feel the bridge velocity held for two steps, and the soundboard feels the mean of the two
  forces. The work given on one side is the work received on the other, so the coupling creates no energy; the factor
  `cos^2(pi f / 96000)` on the bridge admittance (-0.5 dB at 10 kHz one way) is taken into account in the tuning.
- **Strings at rest.** A string is no longer computed once its damper has taken 80 dB, or if it is damped and has not
  moved. It still loads the bridge like an endless string, but no longer answers to the others. It starts again, from rest,
  when it is struck or its damper is lifted. While the sustain pedal is down no string rests.
- **Vibration along the board** (`Sideways`, keys up to F#6). The blow of the hammer is 0.3 rad askew, so the strings also move along the board. The bridge is rigid for this motion, which lasts as long as the string
  alone, but it rocks: 0.8 (bass) to 1.35 (F#4 to A5) of the force along the board also pushes across it, and nothing at the top. This is the slow end of the note described by Weinreich. It is computed on the first string of a key, for all of them, and does
  not feel the bridge in return (its loss there is not computed); its pitch is within 3 cents of the note. Only the product of the angle and the share matters. Both are assumed and larger than on a real piano, as strings in tune with each other hold the
  bridge and hide part of this force: the product is set on recorded notes.
- **Slow end of the notes** (2026-12-28). Partials 1 to 8 of 30 held notes, median level against the start, recorded / model / model before. F#4 to F#5: -28 / -33 / -44 dB after 2 s and -40 / -43 / -63 after 5 s. D#3 to D#4: -35 / -33 / -40 after 5 s.
  A5 to A6: -35 / -35 / -44 after 2 s. The level of the first half second is within 2 dB of what it was (`LIFT` in `tools/voice_piano.py`). Three changes: the vibration along the board, strings a little further apart (0.35 cent before), and a loss factor `eta_friction` of 0.3e-4 up to A5 instead of 0.6e-4 to 0.9e-4. Against that, A0 and C1 rang too long and
  lose more (`air_excess`, assumed). A hammer that reaches the three strings one after the other (gaps up to 0.2 mm) was tried and changed little: left out. Compared with one recorded piano only. Still off: C2 falls too slowly in the first second, D#1 a little too fast.
- **Shared bridge points.** The strings of a key meet the soundboard at the same point, solved once.
- **Cost**, first 6 s of the Bach prelude, 122 strings, one core: 1.4 s per second of sound with the pedal, 0.65 without
  (3.9 before these five changes), plus about 13 s to prepare the instrument. The waves along the strings and the noise do not change it measurably.
  Against the engine at 96 kHz throughout, on 13 single notes: partials within 0.1 cent except the fifth of keys 60 and 64
  (0.9), level within 0.12 dB except key 60 (+1.0 dB, as its strike point falls on another whole sample).
  On the prelude: octave bands from 40 Hz to 10 kHz within 0.9 dB with the pedal and 1.5 dB without.
- **Not modelled:** the duplex scale, the noise of the pedals, hammer width and shank, half pedal, horizontal motion of the bridge, windings stopped short of the ends. At 96 kHz, the second
  partial of C8 is 46 cents off and the preparation warns about it.

## Harpsichord

`model/harpsichord.py` gives the strings and jacks of a French double-manual harpsichord, F1 to F6, with two 8-foot choirs and one
4-foot; `resonators/harpsichord_board.py` its soundboard; `instruments/harpsichord.py` plays; `tools/harpsichord_midi.py` reads MIDI files.

- **Strings.** Gauges, metals (red brass, yellow brass, iron) and lengths at F1 and the Cs up to C5 are those published by Di Veroli for the
  harpsichord of Taskin, 1769. His gauges were chosen for A = 400 Hz; the default here is 440, and 415 or 392 can be set. The lengths
  in between are interpolated, and those above C5 and at the ends of the 4-foot come from a Hubbard harpsichord.
- **Losses.** Air damping follows the theory of a thin cylinder (`air_excess=0`): the 0.2 mm added for nylon and gut damps these
  thin wires too much. Friction and bending losses are set on the decay of recorded notes.
- **Plectra.** A quill is a spring that holds the string up to a force, 1 N in the middle (`FORCES`), then lets it slip. With a published G4
  string (475 mm), the string is lifted by 2.1 mm; Pate et al. measured 1.7 to 2.4 mm. The speed of the jack, 0.05 to 0.3 m/s as they
  measured, changes the time of the pull and hardly the loudness, so velocity does little, as on a real harpsichord.
- **Places of the plectra.** For the lower 8-foot, read in the missing partials of recorded notes: 0.10 of the length at C2, 0.14 at C3, 0.24 at C4,
  0.39 at C5, 0.47 at F6. The upper 8-foot (nearer the nut, so thinner and more nasal) and the 4-foot are assumed.
- **Registrations.** Lower or upper 8', both, 8' + 4', full, 4' alone, and the buff stop (a loss factor of 0.02 added to the lower 8', assumed).
  Choirs do not pluck together: 1.2 mm of jack travel apart (assumed), 10 ms at 0.12 m/s. The two 8' are 0.6 cent apart (assumed).
- **Tuning.** Equal, Vallotti, Werckmeister III or quarter-comma meantone, with A unchanged.
- **Soundboard.** Modes of a clamped plate, 793 up to 10 kHz, with the density published by Fletcher and Beebe (36 below 600 Hz).
  Its mobility, 3e-3 to 6.5e-3 s/kg, is set on the decay of recorded notes and its radiation on their balance. Median decay of the
  partials in dB/s, by frequency of the partial, for the keys 1 to 19 / 20 to 39 / 40 to 61:

  | Band | Model | Recorded |
  |---|---|---|
  | 400 to 800 Hz | 4.9 / 8.5 / 15.3 | 5.6 / 8.1 / 15.0 |
  | 800 to 1600 Hz | 7.9 / 12.0 / 18.2 | 4.4 / 12.5 / 16.9 |
  | 1.6 to 3.2 kHz | 9.6 / 17.9 / 23.4 | 8.8 / 13.8 / 23.1 |
  | 3.2 to 6.4 kHz | 16.9 / 22.3 / 30.1 | 11.9 / 20.0 / 33.8 |
  | 6.4 to 12 kHz | 24.6 / 31.3 / 36.8 | 22.2 / 34.4 / 42.5 |

- **Recorded notes.** 28 notes of one 8' of a French double harpsichord, Versilian Community Sample Library (CC0), read as published
  tables of partials in steps of 0.5 dB (`@supersynth/instruments`). Only frequencies, levels and decays were used: no sound is played, and nothing is converted into modes.
- **Level.** Single notes of one 8' reach 63 to 69 dB at 1 m over 125 ms. Fletcher and Beebe give 70 dBA, within 5, at 2 m: the
  absolute level is probably several dB low. This changes nothing in a file, which is brought to a peak level. From key to key, levels differ from the
  recorded ones by 4 dB on half of the notes and up to 13 on a few.
- **Release.** The jacks fall at 0.15 m/s, the choir that plucked last first. Each quill comes back on its string, turns away on its tongue with 0.06 times the force
  of the pluck, and slips under: a small sound, about 25 dB under the partials of the note. The cloth of the damper lands 8 ms later. It is a resistance of
  2 Z0 at one place, which stops the high partials in some 50 ms and lets the low ones ring a little, plus a loss for all partials (60 dB in 0.8 s at F1 to 0.25 s at F6).
  Heights, speed, force and resistance are assumed. A key can be struck again on a string that still moves: its level then varies, up to 7 dB with three choirs at ten notes a second.
  When the key goes down again, the cloth leaves the string 20 ms before the plectrum touches it (assumed; it is above the plectrum on the jack): a repeated note is then as loud as the first one.
- **Recorded releases** (2026-12-29), 23 of the French harpsichord and those of a Flemish one, from the same published tables. They were recorded on strings that no
  longer sounded: their partials are what the quill sets in motion when it comes back, then what the cloth leaves of it. Room included:

  | | Recorded, French / Flemish | Model |
  |---|---|---|
  | Partials set in motion by the quill, under those of the note | 20 to 37 / 14 to 32 dB | 20 to 45 dB |
  | Fade under the cloth, bass (F1 to B2) | 40 / 100 dB/s | 150 to 800 dB/s |
  | Fade, C3 and above | 130 to 200 / 90 to 150 dB/s | 200 to 900 dB/s |
  | Noise above 700 Hz, from 30 to 80 ms after its start | falls by 7 to 10 / 3 to 7 dB | falls by 2 to 3 dB (before: rose by 4 to 5) |

  The model stops the strings faster than the recordings, on purpose: a cloth set on them was tried and refused by Pierre after listening (`docs/DECISIONS.md`).
- **Noise of the jacks and keys**: same model as the piano, but always with the first choir, set on the recorded releases and on what the notes hold under their fundamental.
  At the release, the noise of the jacks comes with the cloth; the key that comes to rest 60 ms later is a dull sound, below 700 Hz. Levels are near those of the French harpsichord; the Flemish one is some 14 dB louder.
- **Cost**, first 7 s of the Bach prelude, one core: 0.45 to 0.58 s per second of sound, plus 1.1 to 1.4 s of preparation.
- **Not modelled:** the strings behind the bridge, the ringing of strings that are not
  played, the horizontal motion of the strings, the case and the lid.

## Electric guitars and basses

`electric/pickups.py` reads the strings, `electric/circuit.py` is the electronics, `electric/instruments.py` holds two guitars
and three basses, `solid_body` their neck. The output is the raw voltage at the amplifier input: no amplifier, speaker or effect.

- **Reading.** The velocity of the string is read on the lines at the place of each coil, as a mean over a raised cosine
  10 mm wide at half height (assumed). Two coils 18 mm apart make a humbucker; a split coil hears two strings with each half.
  A coil beyond the stopped point hears nothing. The pickup only reads: forces and motion are bit-identical with and without it.
- **Flux.** `flux(x) = A [(x + L) / cbrt(r^2 + (x + L)^2) - x / cbrt(r^2 + x^2)]`, x the distance from string to pole, with the constants
  fitted by Novak et al. on a real single coil and a real humbucker (string of 1 mm). The voltage is its time derivative, so it is not
  linear: a loud string near the pole gives new harmonics. `A` is taken proportional to the diameter of the string (assumed; it stands
  for the thicker steel and the staggered poles).
- **Motion along the plate** counts through `sqrt(x^2 + 3.2 h^2)`. The factor 3.2 is read roughly from the magnified curves of Horton and Moore. It
  gives a weak signal at twice the frequency for a centred string. The string is 1 mm beside the pole axis by default (assumed).
- **Circuit.** Each coil is R + (L in parallel with an eddy-current resistance), and a capacitance. Then switch or one volume
  per pickup, tone pot and capacitor, volume pot, 470 pF of cable and 1 Mohm of amplifier. It is linear, integrated exactly between samples. Moving a control
  cross-fades over 10 ms. Inductances: 2.2 H single coil, 4.2 and 8 H humbuckers, 6 and 3.6 H basses, from "Pickup Measuring Techniques".
  Resistances and capacitances are orders of magnitude, eddy resistances are assumed.
- **Check:** 2.2 H with 470 pF and 200 kohm peaks within 8 % of the 4.5 kHz measured on such a pickup.
- **Piezo.** `piezo_voltage`: 0.05 V per newton of normal bridge force (assumed), high-pass at 32 Hz from its capacitance and load.
- **Neck.** Bending modes of a beam hinged at the bridge and free at the head, the ratios found by Fleischer. The conductance is the
  highest at 0.03 s/kg along the neck and small at the bridge, as published. It depends on the fret, so notes near a mode die faster: on the G string of the bass,
  6.6 dB/s at fret 6 (C#3) against 2 at fret 3. Q (35) and the motion along the plate (0.4) are assumed. Torsion of the neck is left out.
- **Strings.** B of the six guitar strings against Barbancho et al. (1e-5, E2 to E4): 14.9 / 8.5 / 4.8 / 11.1 / 4.1 / 1.4, published 15.6 / 9.0 / 5.3 / 8.3 / 5.0 / 1.5.
- **Places of the coils.** Basses: from measured instruments (pickup position database). Guitars: 41, 98 and 162 mm, 45 and 150 mm, usual
  values quoted from memory, not checked against a source.
- **Bass finger.** The usual fingertip would leave a bass string in 6 ms. A shorter slip is assumed (`BASS_FINGER`).
- **Not modelled:** pull of the magnets on the strings (excluded by the specification), string touching the pole, frets that buzz under a
  string played with the fingers (only slap has them, below), hum and noise.
- **Limits.** Stiffness is lumped at the nut, so for a coil the place of high partials is slightly wrong: 1 % at partial 12 of the low E. On the
  highest frets, a neck pickup is read a few samples nearer the bridge than it is.
- **Cost** at 96 kHz, one core: about 0.35 s per second of sound for a guitar, 0.2 for a bass.

## Fretless bass: strings that hit the fingerboard

`dsp/board_kernel.py`, `instruments/fingerboard.py`, heights in `model/fingerboard.py`. Without frets, a stopped string starts at the level
of the board and leaves it at a small angle: a normal pluck throws it on the wood again and again, close to the finger. This feeds the high
partials while the note lasts, which players call "mwah" or growl.

- **Why not the waveguide.** `string_kernel` lumps the stiffness at the nut, as a delay that can take 65 % of the loop on a thick string stopped at the octave. The
  motion near the finger, where the contact happens, is not in its lines. These strings are therefore computed point by point: explicit centred
  differences of the stiff string, 140 to 550 points, 192 kHz, both axes.
- **Matched to the other strings.** Tension and stiffness are corrected (stiffness by 12 % at most) so that the partials of the grid follow the stiff-string law: within
  12 cents up to partial 40 or 6 kHz. Losses: six relaxations of the material, a constant and a second-order term, fitted on `loss_factor` with positive weights. The largest gap is
  45 %, at the edges of the band. Without contact, the levels of four bands up to 2.5 kHz stay within 4 dB of the waveguide, and the pitch within 5 cents.
- **Board.** Free height under each point from the height of the open strings at the 12th fret (1.6 mm), at the nut (0.3 mm) and the hollow of the board
  (0.15 mm). Players report 2.4 to 2.7 mm at the 17th fret and lower for this sound; these are forum figures, not measurements.
- **Contact.** Each point in the wood is pushed back by a spring of 3e8 N/m per metre of string (assumed), taken at the end of the step, which can only lose energy. Friction of
  0.2 across the board (assumed). Between 1e8 and 1e10 N/m2 the treble changes by several dB: this value and the height of the strings are the ones to set by ear.
- **Result**, usual setting against no contact, strings E, A and D, note stopped at the 5th or 7th semitone: 5 dB more or better between 1.2 and 5 kHz at the attack, 2 dB or more
  half a second later, and 3 to 5 dB less in the lowest partials. The sequence of contacts is chaotic: with a finer grid (384 and 768 kHz) the levels move by a few dB, not the character.
- **Limits.** Each string is alone: the others do not ring in sympathy. The finger is a rigid end with higher losses, and the board does not vibrate.
  The sustainer still uses the waveguide, without contact. Fretted instruments use this calculation only when slapped.
- **Cost**: about 1 s per second of sound for each string.
- **Sources**: Issanchou et al. 2018 (string and frets of an electric bass, measured and simulated), Bilbao, Torin and Chatziioannou 2015 (collisions in
  finite differences), Chaigne and Askenfelt 1994 (stiff string in finite differences).

## Slap bass: thumb, pop and frets

Same calculation as the fretless bass, with the frets. `exciters/slap.py`, `performance/slap.py`. The electric basses slap when their technique says
so; played with the fingers they keep the waveguide, and their sound is unchanged to the last bit.

- **Frets.** 20 points of contact, at the places of the notes, read between the two nearest points of the grid. A string below a fret is pushed back by a spring of
  1e7 N/m (metal on metal, assumed), at the end of the step, so that the contact cannot create energy. The wood is 1.2 mm lower. Setting: 2.0 mm at the 12th fret,
  0.3 mm at the nut, hollow of 0.25 mm. The fret that stops the note is the rigid end of the string.
- **Thumb.** A free mass of 30 g thrown at the string at 3 m/s at velocity 100, 255 mm from the bridge, over the last frets, with a compliant side (1.6e6 N/m^1.5, hysteresis
  0.3 s/m). It drives the string to the frets and leaves when the string sends it back. All assumed.
- **Pop.** A finger pulls the string straight away from the board, three times harder than a normal pluck (12 to 13 N), 215 mm from the bridge, and lets it go in 0.25 ms. The string falls back on the frets.
- **Which gesture.** Thumb on the lower half of the strings, pop on the others. In a phrase, each note can choose (`attack="slap"` or `"pop"`), and hammer-ons follow either.
- **Result**, against the same note played with the fingers: at least 10 dB more above 1200 Hz relative to the lows, of which 4 dB or more come from the frets alone. The pitch stays
  within 15 cents. A harder thumb gives a stronger attack, but the frets limit what rings afterwards, as a compressor would.
- **Limits.** Each string is alone. Right hand resting on the strings, dead notes and noise of the hand are not modelled. The places and values of the gestures are to be set by ear.
- **Cost**: 1 to 2.5 s per second of sound for each string.
- **Sources**: Rank and Kubin 1997 (slap bass on a waveguide: velocity impulse, triangular pull, reflection on the frets), Issanchou et al. 2018. The first gives no measured gesture.

## Electromagnetic sustainer

`exciters/sustainer.py`: a hand-held device with two coils in line over one string. One hears the velocity of the string, an amplifier saturates, the other drives the string.

- **Force:** `F = low-pass[limit tanh(gain x)]`, `x` the velocity under the sensing coil through a high-pass at 30 Hz and a low-pass at 6 kHz. The coils are 33 mm apart (1.3 inches, measured by
  an owner who opened a device), read and driven over the same window as a pickup. `limit`, in newtons, is the gesture: pressing or tilting the device. Everything except the spacing is assumed.
- **Coil current.** The low-pass is set at 120 Hz: a mostly inductive coil. Without it (2 kHz), an open string sounded an octave higher, as the device sits near
  a quarter of its length; the guide of the maker says that the normal mode favours the fundamental. At 120 Hz the fundamental wins on guitar strings except on the open low E at weak drive, where partial 2 still wins, as on the
  low string of a bass with the device at 0.2 m.
- **Start.** A still string starts from the noise of the amplifier (1e-4 m/s, assumed), in about 0.3 to 1.5 s, the low strings last. The level then follows `limit`; the examples use 3 to 60 mN, more with the polarity reversed.
- **Reversed polarity.** Partials that were driven are braked, those with a node between the coils are driven. Held at a quarter of an open string (162 mm, the default place), partial 4 takes over, two octaves up.
  A pickup under the device then hears almost nothing, as it is at the node: use the bridge pickup.
- **Not modelled:** magnets that pull or brake the string (excluded by the specification), a force that depends on the distance of the moving string, direct pickup of the driving coil by the guitar or by the sensing coil, a device that
  slides during a note, resting on the neighbouring strings. A strong drive on a loose string raises its pitch, more than one semitone on the low E.
- **In the plug-in** (`cpp/engine/Plucked.cpp`) the level must hold by itself: `limit` is a share of the pick, and falls as the motion of the string comes near 0.3 of that of a pluck for the low notes, 0.6 from E3 up: driven harder, a slack string sounds sharp (40 cents on the low E at 0.6). One note at a time, the other strings
  damped. The device moves towards the bridge when the lines are too short for its usual place, and a note without room for the two coils is refused.
- **Use:** `Sustainer` in `PreparedStrings`, `Sustain` events, `pluck_midi.py --sustainer` or `--harmonic`, `render_sustainer.py`.

## Fingering and articulations

`performance/` turns notes into gestures. One simulation plays a whole phrase, so slurred notes share the
vibration of their string.

- **Fingering** (`fingering.py`). A hand stands at a position; each finger reaches a few stops and holds one note,
  or neighbouring strings at the same stop (all of them for a barre). A beam search takes the cheapest path: low positions,
  few shifts, more costly when there is little time, few changes of string, held notes left in place. String,
  finger and position can be imposed. The costs are preferences set by hand. The order of finger offsets follows usual
  tutors: whole or half step for the violin, half steps for the cello, 1-2-4 for the double bass, one finger per fret for
  the guitar. High on the cello and double bass, the thumb lies on the string and the third finger is
  five or six half steps above it. A note that the hand cannot take is refused, or stops the program;
  it is never moved. A note whose finger or string is needed elsewhere ends there.
- **Range.** Semitones above the open string, on the lower strings and on the highest one: violin 19 and 27, viola 19 and 24, cello 19 and 27,
  double bass 17 and 24, classical guitar 19, folk guitar 20, electric guitar 21, electric basses 20, pizzicato 12 and 19. They lie within the
  fingerboards or are the usual number of frets. Above the octave the bow comes nearer the bridge, in proportion to the string, and on
  the cello and double bass it presses half as much. Climbing 21 to 24 semitones on the highest string, the notes above the first are within
  4 cents after the correction by ear.
- **Room in the loop** (`highest`). A short string leaves little delay for the filters. A string that goes above the octave in a
  phrase is prepared at its lowest note in that phrase, and its stiffness filter is told how far it climbs: it then uses fewer sections.
  On the G string of the double bass, open to two octaves in one phrase, partial 8 is 2 cents flat and partial 20 is 14 cents flat.
- **Light finger** (`Touch`). A resistance `R` at a point of the string: both waves lose `rho/(1+rho)` of the local velocity,
  with `rho = R/(2 Z0)`, shared between two samples. This can only take energy. The finger is put at the
  node on the bridge side of the middle: the partials damped are the same as with a real finger near the nut, the transient
  is not. Plucked, the other partials are at least 40 dB down after 0.2 s.
- **Moving bow.** Points of a `BowStroke` can carry a distance to the bridge. The hair is then shared among the
  groups of the finite-width bow at each sample, and the torsional delays follow. Near the bridge the player bows more slowly and
  presses more: at the usual speed the simulated string jumps to the octave.
- **Moving end** (`EndMotion`). The nut end of the sounding part moves: its speed is added to the reflected wave. A hammer-on
  brings the end down by 1 mm in 2 ms, a pull-off drags it 1.2 mm sideways and lets it go (both assumed), while the
  length changes. No other energy is added, so on a nylon string each slurred note is weaker than the one before.
- **Bowing techniques.** Staccato stops the bow on the string; spiccato is one contact of at most 90 ms, landing slowly (0.3 of the speed) with the whole force, up to 1.8 times it in the middle: landing fast and light, the string slipped twice per period and about one note in five jumped to the octave; tremolo
  has 13 strokes per second; col legno is a free mass of 4 g with hard contact. These values are assumed. When a phrase has pizzicato or
  col legno, the contact point is 95 mm from the bridge and the bow is placed by its points.
- **Harmonics with the bow.** The bow is nearer the bridge (1.8/k of the usual distance) with 0.4 of the usual force. With the
  usual gestures, harmonics were 20 to 60 cents flat. Natural harmonics are now within 6 cents, artificial ones 10 to 20 cents flat before the
  correction by ear.

## Slurs

`performance/slur.py`, `Bowed::slur` in the plug-in. Two notes of one bow used to be joined by a finger that moved in a straight line in 8 ms, always the same, under a
bow that did not notice, and the vibrato stopped, waited and grew again on each note. That last point was the largest difference with a real player.

Set on "Expressive Solo Violin" (one professional violinist, normal and exaggerated takes of nine excerpts, close microphone). The note changes heard there (pitch from the
period, every 2.5 ms) were compared with the same notes, at the same times, played by the plug-in with "Arco legato". Medians over the steps of one or two semitones, unless said:

| Violin | Recorded | Before | Now |
|---|---|---|---|
| Vibrato before the change, cents each way | 8 to 10 | 7 to 8 | 7 to 8 |
| Vibrato from 30 to 210 ms after it | 8 to 11 | 1.3 | 6 to 6.5 |
| Share of the interval done 10 and 5 ms before the middle, 5 and 10 ms after | 0.07, 0.17, 0.73, 0.86 | 0.01, 0.07, 0.83, 0.95 | 0.06, 0.16, 0.79, 0.93 |
| Level at the change | -1.5 dB | -0.2 to -1 dB | -2.6 dB |
| Above 3 kHz | -3.0 dB | +0.4 dB | -3.0 dB |

- **Recorded levels** are those of the changes with a dip under 4 dB: the recording does not say where the bow turns, and all the changes together dip by 4.6 dB, bow changes included. The room of the recording also fills the holes.
- **Finger.** To a stop one or two semitones away the pitch goes in 22 ms, with a gentle start and end; farther away a finger falls on the string or leaves it, in 10 ms (the recorded leaps are as quick as the measurement can tell).
- **Bow.** It gives up about 30 % of its speed and 35 % of its force for a moment and is back after 50 ms. A soft finger between two notes also takes from the high partials: a resistance of 0.2 of the impedance of the string during 12 ms.
- **Vibrato.** The hand keeps 50 to 100 % of its movement, and the rest is back in about 0.3 s, also when the next note is on another string. In a written part, a note under 0.1 s has no vibrato and one over 0.3 s all of it; a key does not say how long it will last.
- **Change of string.** The bow stays about 20 ms on the string that it leaves, while it lands on the next one.
- **No two alike.** Times vary by 40 % and the shares of the bow by 50 % (standard deviations of their logarithms, assumed), with a generator for each player.
- **Written parts** ("Score", MIDI files, ensembles) use half of the shares of the bow and of the finger, because their notes already end a little lighter. The bow and the finger can move before the change there; under the keys, everything starts with the key.
- **Other instruments.** The viola, the cello and the double bass use the values of the violin. Checked on the same lines transposed: no new jump to the octave. The cello, checked with more players, scratches a little less in the first 60 ms of the notes (15 % of that time instead of 17) and a little more after (1.5 % instead of 1.1). They were not compared with recordings.

## Vibrato

`performance/vibrato.py`. No cycle has quite the rate or the depth of the one before. Each instrument has its own habits, set on recorded
notes: the pitch of the strongest of the first four partials, by demodulation, then each cycle between 3 and 9.5 Hz. Medians over the notes:

| | Notes with vibrato | Rate | Spread of the rate in a note | Depth each way | Spread of the depth in a note |
|---|---|---|---|---|---|
| Violin | 254 of 284 | 5.2 Hz | 4.2 % | 8 cents | 21 % |
| Viola | 286 of 309 | 5.5 Hz | 3.4 % | 11 cents | 16 % |
| Cello | 273 of 291 | 5.2 Hz | 4.7 % | 14 cents | 15 % |
| Double bass | 119 of 309 | 5.5 Hz | 5.1 % | 8 cents | 25 % |
| Electric guitar | 81 of 131 | 4.0 Hz | 3.5 % | 10 cents | 15 % |

- Sources: TinySOL for the bowed instruments, ordinary playing; Guitar-TECHS, first guitarist, direct input. For the double bass, 85 more
  notes were left out because their movement was too small or too uneven to be told from noise.
- The pitch curves of the model, analysed in the same way, give the same spreads within a tenth.
- The rate of a cycle hardly depends on that of the one before, except on the cello, which the model ignores; the depths of two cycles
  that follow each other are correlated (0.55 to 0.65; about 0.2 on the guitar).
- The pitch of bowed notes also wanders by about 3 cents, and the movement has a second harmonic, about 10 % on the violin and assumed the same on the others.
- **Behind a fret** the finger pushes the string aside, so the pitch only rises: in the recordings each swing comes back to the pitch
  of the attack and reaches about 25 cents above it. The model does the same for the electric guitar and the sustainer. On a bent string it moves
  both ways, which is assumed. An open string of a plucked instrument has no vibrato.
- The second guitarist of the same recordings moves much more slowly (about 1 Hz): the rate is a matter of taste, 4 Hz is only a default.
- Not measured: a nylon guitar, the start of the vibrato (delay and growth) and the spread of the mean depth from note to note.
- `vibrato_life=0` gives back a perfect sine. The mean depths are 13, 13, 14 and 10 cents from violin to double bass, deeper than these isolated notes on the violin and viola.
- **Open strings under the bow.** The player cannot move their pitch, so a finger vibrates on the string beside them, at the octave: the second
  partial of the open string finds there a string in tune, then not, five times a second. On the highest string, which has no such neighbour, the finger goes to
  the same pitch on the string below. The gesture is documented for the octave (Demoucron and Weisser 2012: the even partials are modulated in
  amplitude; Ge and Zhang 2024: open G of a violin, the second partial moves most, far less in all than with an ordinary vibrato), and is a player's trick, not a
  measured setting, for the highest string. Nothing is drawn on the sound: the strings meet at the bridge as all the others do. In the model, on the open G of the violin, the
  second partial moves by 5 dB (standard deviation) instead of 0.9, and the fundamental hardly more than without. On the highest string the fundamental itself moves,
  by 2.6 dB on the violin and 3.9 on the cello (`tools/render_open_strings.py`). The effect is weakest on the double bass.
  The finger comes 80 ms after the note, on notes longer than 0.3 s (0.45 s from a MIDI file), and only if that string is free: not in a double stop. Its depth is that of
  the ordinary vibrato, which is assumed. With the vibrato at zero there is no finger and the open string sounds as before.
- The bow does not yet move with the vibrato, and musical context (length, place in the phrase) only acts through the length of the note.

## Bridge and body

Each string has two force/velocity ports (normal and in-plane). All ports and body
modes are solved jointly at each sample, without an added delay, so sympathetic
vibration comes from bridge motion. Each mode is a mass, spring and damper discretized
by the trapezoidal rule with exact pole placement.

Low modes are entered by hand from published measurements; the modes above come from an
orthotropic plate formula. No impulse response is used by the model or converted into its modes. Radiated pressure is a fixed weighted sum of modal
accelerations and, for the violin, viola and cello plates, velocities: the parts of a plate are at
different distances from the listener, so part of its sound comes a quarter period late.

## Bodies against measurements

Published data sets give the bridge mobility (velocity per newton) of real instruments. Averages by
third of an octave were computed from them once, to correct and check the bodies. The entered values
are typed constants: medians for the guitar, rounded averages for the violin.

| Body | Measurements | Difference in mobility, dB rms, before | now |
|---|---|---|---|
| Guitar | 39 classical and flamenco guitars of full size (Mores 2021), 80 to 8000 Hz | 6.2 | 3.3 |
| Violin | 3 violins (CNSM data set 2026), 250 to 8000 Hz | 4.6 | 3.1 |
| Cello | 1 beginner's cello, wooden bridge (Mayer and Pamies-Vila 2026), 80 to 5000 Hz | 6.5 | 6.1 |
| Viola, double bass | none found | | |

- **Guitar:** eight modes are entered with their median frequency, Q and peak: neck, air (100 Hz), top
  with back, top against back, cross mode, and three from 352 to 443 Hz. Two are moved inside the
  measured range so that they do not sit on an open string: neck 78 Hz (76 to 90), top 204 Hz (184 to 209).
  Above 450 Hz, a plate carries the bridge as a rigid part, which lowers the mobility above 2 kHz as measured.
  Below the air mode the flow of the hole cancels that of the top. The other radiation areas are assumed;
  the levels of the air and top modes agree with microphones 10 cm above the same guitars.
- **Violin:** the B1 modes of the three violins move about twice as much as assumed before, and are more
  damped (Q 13 to 26); the model has Q 22. Bissinger found about 41 on violins hung freely: a held
  violin is more damped. All three have a strong mode near 1000 to 1050 Hz, now entered at 1020 Hz. The hill near 2.5 kHz
  is broad: the rocking spring has Q 2 and the bridge rocks at 3.1 kHz (Bissinger: 2.6 to 3.6). The mode A1
  (469 Hz) is left out. B1- and B1+ radiate about as much as each
  other and the air mode less than half of it (0.6, 0.7 and 0.24 Pa/N at 1 m in one direction; Bissinger's averages: 1.0, 0.95 and 0.3).
- **Cello:** the main mode has Q 24 (18 to 26 measured on cellos, about 39 on this one) and the mode at
  281 Hz moves twice as much. The bridge rocks at 1050 Hz: the hill is near 800 to 1000 Hz on this cello. The
  model still moves too much near 1250 Hz (13 dB) and its main mode is lower than on this cello (194 Hz).
- **Viola and double bass:** no table of bridge mobility was found. They follow the damping and bridge changes of
  the violin and the cello; the bass bridge resonances are lower than the cello's (Askenfelt). This stays assumed.

**Folk guitar** (`folk_guitar_like_body`): mode frequencies from the modal analysis of one large flat-top guitar
(Russell); main top mode at about 0.007 s/kg times Q, where Gore gives about 0.012 for the best factory
steel-string guitars; the other levels, Q, radiation, bridge mass and brace share are assumed. The strings are steel (B, E) and
phosphor bronze presets with the published gauges and tensions of a light set (.012 to .053); core sizes are assumed. Losses are those of new strings: air as for a thin
cylinder (`air_excess_m` 0, against 0.2 mm for nylon and gut), bending 1e-3 for the steel as Woodhouse et al. take for a banjo, 3e-3 for the bronze (assumed), friction
6e-5 and 8e-5 (assumed; Woodhouse et al. take 3e-5). A hard pick (0.025 mm of slip instead of 0.10) leaves the string sooner: see the next table. `render_folk_guitar.py` plays a short original piece with picks.

The treble of the folk guitar is set on GuitarSet (Xi et al. 2018, CC BY 4.0, one microphone in front of the guitar): 13 solos by six players, whose
notes are played again by the model and compared one by one (first half second, whole note as reference). Two values were changed: the slip of
the hard pick, 0.025 mm instead of 0.06, which acts most on the low strings, and `radiation_trim`, a gain on the radiation of the plate modes (up to 11 dB, near 3.8 kHz).
It must be large to be heard: above 2 kHz the entered low modes keep a constant level that covers the plate.
Gap with the recordings, mean of the players' medians, in dB:

| Hz | 80-300 | 300-1000 | 1000-1500 | 1500-2200 | 2200-3200 | 3200-4600 | 4600-6500 | 6500-9000 | 9000-13000 |
|---|---|---|---|---|---|---|---|---|---|
| Before | 0 | 2 | -2 | -5 | -3 | -7 | -4 | -5 | -8 |
| After | 0 | 2 | -1 | -3 | 1 | -2 | 0 | 0 | -1 |

The players differ from each other by 10 to 18 dB above 4 kHz (pick, strings, place of the hand), so this is an average guitar. On the two lowest strings, above 6.5 kHz,
the model stays about 24 dB too weak.

Next to a body resonance the bridge pulls the fundamental of a note and not its other partials. On both guitars,
`pluck_midi.by_ear` therefore puts partials 1 to 5 in tune on average instead of the fundamental: offsets reach 20 cents,
on G2 near the air mode. A real fret does not follow each note this way.

`tests/test_body_measurements.py` holds the measured averages of the guitar and the violin.

## Violin

Strings: masses and diameters are mid-range values measured by Pickering; stiffness and
losses are fitted to the partials and bandwidths of one measured set (Jansson, tables 4.7
and 4.9). Partial 10 is 19, 17, 1 and 4 cents sharp on G, D, A and E.

`violin_like_body`: modes A0, CBR, B1- and B1+ at published average frequencies
(Bissinger), then top and back plate modes from the dimensions of Woodhouse's model. The
strings act through a bridge with two feet (next section), so bowing-direction force drives
the body most. Modal masses are set on measured bridge mobilities (previous section); foot
participations are assumed (radiation: see below). The body detunes notes by a few cents near its resonances, by coupling.

## Bridge of the violin family

`Bridge` has two parts joined by springs, after Woodhouse's model. The foot part moves with the
two feet. The top part rocks sideways about the waist (first resonance) and bounces up and down
(second resonance). Editable: mass, the two stiffnesses, their Q, height of the strings above the
waist, and a mute clamped on top. `changed(mass=..., stiffness=..., mute=...)` scales a bridge, and the MIDI players
have `--bridge-mass`, `--bridge-stiffness` and `--mute`.

The two motions are added to the body modes, and the modes of the whole are computed once (symmetric
eigenvalue problem), before rendering. The kernel is unchanged and the result is passive: only the damping between modes is
left out. The entered body resonances are those with the usual bridge; another bridge moves them.

| Bridge | Mass | Resonances, feet clamped | Waist to strings | Source |
|---|---|---|---|---|
| Violin | 2.4 g | 3100 and 6000 Hz | 19 mm | Woodhouse; inertia 4.3e-7 kg m2; Bissinger |
| Viola | 3.6 g | 2450 and 4700 Hz | 22 mm | assumed, from the violin |
| Cello | 19 g | 1050 and 2800 Hz | 49 mm | mass measured; first resonance set on a measured hill; the rest assumed |
| Double bass | 60 g | 900 and 2000 Hz | 90 mm | assumed |

- Each string has its own bow direction, tangent to the top of the bridge (radius 42 to 90 mm, assumed). This is how
  the bow reaches the bouncing motion, most on the outer strings. The viola and the cello keep 30 % of it (`slope_share`), set on recorded notes, see the radiation below.
- Shares of the mass that rock (50 %) and bounce (60 %) are assumed, except the rocking share of the violin, which follows from the
  measured inertia. The Q of the rocking spring is 2 to 2.5, set on the measured hills; the other spring has 15, assumed.
- Not modelled: forward and backward motion, bending of the legs, contact of the feet with the top.

## Cello

Strings: mass, stiffness and losses measured on one set (Mansour et al. 2016, table 1).
Outer diameters (air damping) and axial stiffness are assumed. Torsion uses the ratios
measured on a cello D string and the Q of steel strings, 34.

`cello_like_body` is built like the violin body, with its own numbers:

- modes entered at 98, 144, 172, 203, 219 and 281 Hz (Bynum and Rossing; Zhang and Woodhouse);
- main mode at 172 Hz, its mass set so that the conductance along the bow is 0.10 s/kg on average
  (as the bow is tilted, more on C than on A); Fleischer measured 0.10 to 0.13 near 165 Hz;
- bridge: 19 g; its resonance was measured in place at 1200 to 1500 Hz on three cellos (Zhang and Woodhouse), lower on the cello of the previous section.

The other masses, plate dimensions, foot participations and damping (violin trend, moved down)
are assumed: a plausible cello, not a measured one.

Near 172 Hz (F3) the string and the body are strongly coupled. This shifts notes: about 14 cents
for E3 when plucked, 27 when F3 is bowed on the G string. The beating of a real wolf note was looked for on the G
string, around F3 with several forces and distances, and was **not** clearly obtained: at most 12 %
of level variation near 4 Hz.

`render_bowed_cello.py` bows 85 (A) to 115 mm (C) from the bridge at 0.19 m/s with 0.60 (A) to 0.90 N (C).
No published table of cellists' bow forces was found, so these come from trials on the model. The bow was
first at 70 mm and 0.24 m/s: the C and D strings then lost their fundamental on many notes. In the quartet,
where 12 of the 64 cello notes had a fundamental more than 8 dB weaker than recorded notes of the same pitch, 1
has now. Very short notes (0.25 s) on the C string are still about 6 dB weak. A string left by the bow is
damped by the hand. Worst tuning in the quartet: 14 cents on one B2, 3.4 cents standard deviation.

## Viola

Strings: masses from tensions of 49 to 77 N at 370 mm, inside published ranges. Diameters, stiffness
and losses are assumed, close to those of the violin and cello strings. `viola_like_body` is the violin
body enlarged 1.155 times, with resonances entered at 221, 288, 346, 418, 483 and 725 Hz. They are
fitted to the peaks in the levels of recorded viola notes (one instrument); published main air and wood
resonances are near 230, 350 and 440 Hz.

`render_quartet.py` plays an original piece for two violins, viola and cello. The second violin is the
first with its body modes moved by 1.5 %. The four parts share one tempo map; each note may be up to
15 ms early or late. The balance between instruments is set by hand. The hall is the chamber hall of the
room reverb, heard from about 2.5 m, where the direct sound is slightly louder than the room.

Tuning: each player renders the part, measures every note over its period (vibrato included), retunes
those off by more than 3 cents, and repeats; the best take is kept. A faster and
lighter viola bow closer to the bridge (0.50 m/s, 36 mm) keeps every note within 7 cents, but
it slips more than once per period on many notes: the fundamental is lost and the note sounds the
octave. The viola therefore bows at 0.30 m/s, 35 to 58 mm from the bridge. Its notes are 3 cents (standard
deviation) from equal temperament; the worst are 14 cents off on short notes of the C string, and one held D4
is measured between 0 and 17. The violin notes are within 8 cents, the cello notes within 14. The bow has no limited length in this model.

## Double bass

Strings: masses from tensions of 310 (E) to 285 N (G) at 1.05 m; published sets of steel orchestra
strings run from about 57 to 84 lb (254 to 374 N). Impedances are 3.6 to 1.4 kg/s (Guettler: 1.3 to 5.3
for basses). Diameters, stiffness and losses are assumed, close to those of the measured cello strings.

`contrabass_like_body` is built like the other bodies:

- published modes: air near 65 Hz and top plate near 110 Hz (Askenfelt), then modes near 145 and 240 Hz
  (Brown). Six modes are entered at 72, 101, 113.5, 141.5, 192 and 238.5 Hz: starting from the published
  ones, they are fitted to the levels of 103 recorded double bass notes (TinySOL, one instrument, mf and ff);
- radiation fitted to the same notes. Played by the model and compared in bands of 1/12 octave (1/6 above
  600 Hz) from 60 to 8000 Hz, the difference is 3.0 dB rms; single real notes scatter by 4.3 dB around
  their own mean curve;
- no absolute bridge mobility of a double bass was found. Masses, plate dimensions, participations, damping
  and the bridge are assumed. The conductance along the bow is 0.024 s/kg at 113 Hz.

`render_bowed_contrabass.py` bows 140 to 170 mm from the bridge at 0.22 m/s with 1.9 (G) to 3.6 N (A). No
table of double bass bow forces was found: these come from trials on the model. A string left by the bow
is damped by the hand (`damping`), as it would otherwise cover the next note. The 48 bowed notes of the
piece are within 11 cents of equal temperament; half of them settle in less than 0.1 s, the slowest
take the whole note (B1 on the A string). The bow lands already
moving, with a light force (`landing`, `bite`): between 400 and 2000 Hz, the noise between the harmonics
during the first quarter of a second is 3 to 6 dB lower than when it starts at rest, and still about 4 dB above
recorded notes. It is lower than theirs above 2000 Hz.

## Radiation of the violin, viola and cello bodies

The radiation areas do not act on the strings: they only set how loud each mode is heard. They are
set so that bowed notes have the balance of real ones, taken from recorded notes of violin, viola
and cello in TinySOL (ordinary bowing, three dynamics; only levels were measured, no sound is used).
Mean share of the energy of a note in each band, in dB, same pitches, real notes at mf:

| Band, Hz | 120-200 | 200-350 | 350-600 | 600-1000 | 1000-1700 | 1700-3000 | 3000-5000 | 5000-9000 |
|---|---|---|---|---|---|---|---|---|
| Violin, real | -34 | -9 | -5 | -6 | -11 | -8 | -11 | -24 |
| Violin, model | -35 | -7 | -6 | -5 | -14 | -8 | -12 | -22 |
| Violin, before | -41 | -9 | -8 | -5 | -7 | -7 | -15 | -28 |
| Cello, real | -6 | -4 | -9 | -16 | -15 | -17 | -32 | -40 |
| Cello, model | -5 | -3 | -11 | -13 | -15 | -18 | -31 | -42 |
| Cello, before | -9 | -5 | -9 | -6 | -9 | -28 | -37 | -51 |
| Viola, real | -16 | -5 | -4 | -11 | -11 | -12 | -17 | -36 |
| Viola, model | -15 | -4 | -5 | -12 | -11 | -11 | -19 | -37 |

- The air mode radiates against the body modes, so the response has no hole between them and falls
  below the air mode.
- The back faces away from the top: its sound has the opposite sign, at half the level (assumed).
- A gain by frequency on the plate modes (`radiation_trim`) stands for what the plate formula leaves
  out: arching, f-holes. It is a fit, not a prediction. It was fitted again when the bridge became
  a mechanical part, and again on the measured bodies. In bands of a third of an octave up to 6.5 kHz, notes played by the model are then 2.8 (violin and
  viola), 2.3 (cello) and 4.1 dB rms (double bass) from the recorded ones; 3.2, 3.2, 2.6 and 4.2 before the bodies
  were set on measurements. The table above dates from before the bridge.
- **Air** (2026-12-29). The plate modes stopped at 9 kHz (violin, viola), 6 kHz (cello) and 5 kHz (double bass), and the notes lacked sound above.
  They now go on up to 14 kHz (`air_to`), but only one every 60 Hz: they are some 100 Hz wide there, and all of them would have doubled the
  number of modes of the cello. The trim was set again above 3 kHz on the same recordings (mf). Gap with them, each note against
  the same recorded one, median, in dB:

  | Hz | 3000-4500 | 4500-6000 | 6000-7500 | 7500-9000 | 9000-11000 | 11000-14000 |
  |---|---|---|---|---|---|---|
  | Violin, before / after | -5 / -2 | -4 / -1 | -5 / -1 | -7 / -2 | -23 / 1 | -34 / 0 |
  | Viola | -2 / 0 | -3 / 0 | -4 / 0 | -9 / -2 | -18 / -3 | -26 / -4 |
  | Cello | -6 / -2 | -2 / 1 | -16 / -5 | -31 / -6 | -42 / -18 | -44 / -7 |
  | Double bass | -2 / -1 | -3 / 1 | -28 / -5 | -35 / -9 | -36 / -6 | -41 / -16 |

  The gain is a compromise between strings: a higher one, right for the low strings, made the A string of the cello up to 20 dB too bright above 7.5 kHz.

  The load of the engine grows by 10 to 25 %. The other tables of this section date from before.
- **Cello, body and bow noise** (2026-12-31). Asked by Pierre: deeper, less metallic. Compared with notes of several cellos and players: TinySOL, Good-sounds (two cellists, Neumann and AKG microphones; one of them also on a
  phone) and MUSERC (two groups, professional and amateur), all CC BY 4.0. Only levels were measured. The level of each partial was compared with that of a sawtooth, and the curves of the recordings were averaged with weights. Three gaps were
  found. The notes had a hollow from 500 to 1000 Hz; the A string was too strong from 2.5 to 5 kHz; and there was 10 to 15 dB too little sound between the partials above 1 kHz.
  The radiation was set again (`radiation_trim`, more points, and the areas of the six low modes), then the low modes were raised by hand by 3.5 dB. The first version was 3 dB darker above 1.9 kHz;
  Pierre found it a little too dark. The friction of the hair varies by 9 % instead of 3 %. The strings, the bowing and the bridge did not change.
  Share of the energy of a note in each band, in dB, median over the notes of a string, TinySOL at mf / Good-sounds, Neumann, two cellists / model before / now:

  | String | 500-1000 Hz | 2500-5000 Hz | above 5000 Hz |
  |---|---|---|---|
  | C | -12 / -13, -11 / -20 / -14 | -31 / -41, -28 / -29 / -30 | -42 / -49, -46 / -48 / -47 |
  | G | -12 / -11, -9 / -17 / -13 | -26 / -38, -26 / -28 / -27 | -37 / -48, -44 / -44 / -43 |
  | D | -11 / -12, -10 / -15 / -10 | -21 / -32, -25 / -29 / -32 | -31 / -38, -39 / -43 / -43 |
  | A | -11 / -8, -7 / -9 / -7 | -14 / -22, -15 / -12 / -17 | -23 / -30, -30 / -26 / -24 |

  On 72 notes without vibrato (three levels, six stops per string), 9 % of roughness gave no more irregular attacks, octave jumps or pitch error than 3 %. The levels of single partials still
  scatter more from note to note than on TinySOL (5 to 7 dB against 3 to 4 from 400 to 1200 Hz). The tables above date from before.
- **Noise of the bow** (2027-01-01). Level between the partials against the partials next to them, in dB, median of the same notes, recorded (TinySOL, mf) and played by the model, both with vibrato; 3 % is the former roughness of the hair, the last column the value kept:

  | | Recorded, 1-2 / 2-3.5 kHz | 3 % | Kept |
  |---|---|---|---|
  | Violin | -27 / -24 | -42 / -38 | 10 %: about -32 / -29 |
  | Viola | -30 / -23 | -42 / -34 | 9 %: -32 / -24 |
  | Cello | -23 / -16 | -35 / -28 | 9 %: -27 / -19 |
  | Double bass | -19 / -15 | -28 / -18 | 6 %: -24 / -15 |

  A second violin (Good-sounds) is quieter than that of TinySOL and asks for 6 to 9 %; 10 % is between the two. A second double bass is within 2 dB of the first from 500 Hz to 8 kHz. The viola has one recording only.
  The recordings include the noise of the room. Sixty notes per instrument (three levels) showed no more irregular time, octave jumps or pitch error than with 3 %, tried with 12 and 14 % on the violin.
- **Less metal in the bowed instruments** (2027-01-02). Asked by Pierre: correct the bowed strings from recordings. Each instrument was compared string by string with three recorded ones at mf:
  TinySOL and the two sets of the University of Iowa (before 2012, and 2012; anechoic chamber, free of restrictions). TinySOL alone had set the violin, the viola and the double bass; it is the brightest of the three above 3 kHz, by 2 to 6 dB over their mean.
  The level of each partial was compared with that of a sawtooth, in cells of 1/6 octave. Only levels were measured, no sound is used. Three causes were found:
  - **The high modes rang too long.** The Q of the plates grew without end (80 near 5 kHz on the violin, 134 on the double bass). A loss factor of 0.005 per kHz is added (`high_loss`), close to the 0.004 of
    the guitar plate. Step between neighbouring partials from 4 to 8 kHz, in dB rms, the two Iowa sets / before / now: violin 6.0 and 6.7 / 8.7 / 8.7, viola 5.6 and 6.4 / 9.4 / 8.3, cello 3.4 and 4.1 / 9.1 / 7.7,
    double bass 2.7 and 3.2 / 8.3 / 4.0. The violin does not improve on this measure.
  - **The balance.** `radiation_trim` and the areas of the low modes were fitted again, string by string, on the mean of the three sets; the former cello, set on other recordings with Pierre,
    counted as a fourth one. Then the low modes of the cello were raised by hand by 2.5 dB and the top of the double bass lowered.
    The low modes of the violin keep the signs and nearly the proportions they had: fitted freely, they cancelled the fundamental of its A at 440 Hz by 13 dB, which balances by band do not show.
  - **The lowest string of the viola and the cello was harder than the others.** The bouncing of the bridge reaches the bow through the slope of its top, so the outer strings had up to 10 dB more than the middle
    ones above the bridge resonances. They now get 30 % of it (`slope_share`, assumed). It did not help on the violin nor the double bass, which keep 100 %.

  Gap between the model and the mean of the three recorded instruments, in dB, before / now, each string with its own level:

  | String | 700-1400 Hz | 1400-2800 Hz | 2800-5600 Hz | 5600-11000 Hz |
  |---|---|---|---|---|
  | Violin G | -2 / 0 | -3 / -3 | 0 / -1 | 9 / 3 |
  | Violin D | -1 / 0 | -2 / -1 | 1 / -1 | 3 / -3 |
  | Violin A | -4 / -3 | -3 / -2 | 0 / -4 | -6 / -7 |
  | Violin E | -3 / -2 | 0 / 0 | 2 / -1 | -6 / -6 |
  | Viola C | -2 / 0 | -2 / 1 | 6 / 3 | 8 / -4 |
  | Viola G | -1 / 0 | -3 / 0 | 5 / 2 | 2 / -8 |
  | Viola D | 1 / 1 | -3 / 0 | 0 / -2 | -9 / -4 |
  | Viola A | 0 / -1 | -3 / 1 | 0 / -5 | -5 / 4 |
  | Cello C | -4 / -2 | -2 / -1 | 7 / 2 | -5 / -8 |
  | Cello G | 0 / 0 | -2 / 0 | 5 / 1 | -7 / -10 |
  | Cello D | -3 / -3 | 1 / 0 | -3 / 0 | -6 / -1 |
  | Cello A | 0 / 1 | 0 / -2 | -3 / -1 | 0 / 4 |
  | Double bass E | -2 / -2 | 0 / 1 | 4 / 2 | -14 / -1 |
  | Double bass A | 2 / 2 | -4 / -2 | -1 / -3 | -22 / -10 |
  | Double bass D | 4 / 2 | -5 / -3 | -4 / -4 | -20 / -8 |
  | Double bass G | 4 / 2 | 0 / 1 | -1 / 1 | -7 / 6 |

  The three recorded instruments are themselves 3 to 3.5 dB rms from their mean, and up to 10 dB above 5.6 kHz, so the remaining gaps are within what separates two instruments, except on the top of some strings.
  The loudness of the notes is kept within 1 dB (violin, viola, cello) and 2 dB (double bass), and the pitch does not change.
  **Not reproduced:** the partials of a real held note move by 2 to 4 dB from 2 to 8 kHz, those of the model by about 1 dB. The tables above date from before.
- **Not reproduced:** a real instrument gets brighter when played louder, by 1 to 5 dB above 3 kHz from mf to ff in the same recordings, the double bass
  most. In the model the velocity changes the level only, and moving the bow nearer the bridge brings that change on the double bass alone.
- The recordings include their room and microphone, so the balance is no finer than a few dB. The
  listener is in one direction; real instruments radiate differently all around above 1 kHz.

## Room reverb (simplified VibeReverb)

`acoustics/` is a reduced Python version of VibeReverb 1.6.0, written from its C++ sources.
One reverb serves all the sources of a scene; string code does not depend on it.

- **Room.** Rectangular, one material for the walls, one for the ceiling, one for the
  floor. Eyring decay at seven octave bands (125 Hz to 8 kHz) with ISO 9613-1 air loss.
- **Direct sound and early reflections.** Per source and microphone: distance delay
  (Lagrange, order 5), 1/r, microphone pattern; then 24 image sources of orders 1 and 2.
  Images hitting the same kinds of surfaces share one filter per microphone, so the number
  of filters does not grow with the number of sources. 1/r is held below 0.25 m.
- **Early diffuse field.** About 90 to 130 fixed random taps carry the energy the images leave
  out (scattering, orders 3 and up) and fade out while the network builds up.
- **Late reverb.** One 16-line feedback delay network. Line lengths are distinct primes scaled to
  the mean free path. The matrix is the product of two order-4 Householder matrices, after
  slow rotations of pairs of lines (1.2 rad, 2 Hz). Each line has a seven-band filter
  set from the decay time, with a gain below 1 at every frequency; as the matrix and
  rotations are orthogonal, the loop is stable.
- **Level.** The tail follows the diffuse field of the room, `4 pi c / V` per second for a
  source of 1 Pa at 1 m. No level is set by ear.
- **Microphones.** Any number of first-order microphones (omni, cardioid, hypercardioid, figure-8), each with a place, a direction, and two signed gains to the
  left and right outputs. Direct sound and reflections are computed for each source and each microphone. Gain, pan and
  polarity make the two gains; the delay is added to the travel time.
- **Arrays.** AB, XY, ORTF, NOS, Blumlein, Decca tree (left and right 2 m apart, the centre 1.5 m in front, as
  Schoeps describes it, and -3 dB on each side as in VibeReverb) and Mid-Side: left = (M + S) / sqrt 2, right = (M - S) / sqrt 2, a rotation that keeps the energy.
  A tilted array turns as one block around its left-right axis. Pan keeps the power: -3 dB on each side in the middle.
- **Diffuse sound through several microphones.** The network runs once, whatever their number. In a diffuse field the energy of each output, and
  what the two share, follow from the patterns, distances, gains and delays (`diffuse_outputs`); two uncorrelated signals are mixed to match them, below and
  above a crossover set by the two closest microphones. It is least exact around that crossover (91 Hz for AB).
  The tail so has one start and one delay for all, those of the microphones averaged by energy: a spot does not hear the tail earlier than the array does.
- **Spots.** "Align" delays a spot so that its nearest player reaches the mix at the same time through the spot and through the middle of the array.

Left out from VibeReverb: polygon rooms and churches with vaults, surround, binaural head, source directivity, 12 adjustable bands, manual decay, pre-delay, size
control, equalizers, choice of matrix and of the number of lines, all-pass and modulated
delay in the lines, and every live change: moving a source or a microphone means preparing a
new reverb. Air loss is not applied to the direct sound and the images.

| Check (small room, chamber hall, concert hall, church) | Result |
|---|---|
| Decay time per band, measured on the rendered response | within 15 % of the room model |
| Tail energy against the diffuse field, 350 Hz to 2.8 kHz | within 2.5 dB |
| Loop gain at 44.1, 48 and 96 kHz | below 1 at all tested frequencies |
| Block sizes 1, 37, 64, 4096 | bit-identical output |
| Tail energy of a Decca tree, of Mid-Side and of a pair with three spots, against the diffuse field that they hear | within 2.5 dB |
| Omni and figure-8 in Mid-Side, against two cardioids back to back | same direct sound, reflections and tail |
| Pairs AB, XY, ORTF and Blumlein, before and after several microphones were possible | bit-identical output |
| Cost at 48 kHz, one core, concert hall, a pair, 1 / 16 / 46 sources | about 0.03 / 0.1 / 0.2 s per second of sound |
| The same, 46 sources and 3 / 8 / 15 microphones | 0.33 / 0.71 / 1.6 s per second of sound |

These checks compare the reverb with its own room model, not with recordings of rooms.

## Measured results

1332 tests pass. Linux container, 4 cores.

| Check | Result |
|---|---|
| Pitch at rest, 23 strings, 44.1/48/96 kHz, rigid support | worst error 0.0004 cent |
| Partials 1 to 30 measured on the rendered sound: 23 open strings, frets 1/5/7/12/19, cello and violin finger notes 2/7/12 semitones up | all within 1 cent of the stiff-string law |
| Dispersion design up to partial 60, 44.1/48/96 kHz | worst error 0.96 cent |
| Pitch at rest, 120 stopped notes (6 strings, frets 0 to 19) | all < 1 cent |
| Pitch at rest, open strings on the body, others damped | worst error 0.51 cent |
| Decay of partials 1, 2, 4 against the loss law | ratio 0.80 to 1.20 |
| Mass ratio of 3 wound strings against Kemp 2017, table 6 | within 4 % |
| Glide at the attack against the tension formula, 4 N | within 15 % |
| Mean spectral frequency, wound nylon D3, finger, 0.5 / 1.5 / 4.5 N | 237 / 267 / 286 Hz |
| Contact solver | at most 45 steps on 20000 random cases, no failure |
| Loss filter gain; loop gain at rest; bridge scattering norm | <= 1 at all tested frequencies |
| Block sizes 1, 37, 512, 4096 | bit-identical output |
| Cost: 6 strings, 86 modes, 48 kHz, one core | 0.09 to 0.12 s per second of sound |
| Cost: violin, 4 strings bowed at once, one core | 0.19 s per second of sound at 48 kHz, 0.55 at 96 kHz |

Pitch glide about 0.4 s after a pluck, in cents: nylon E4 at 2.5 N, 0.2; steel E4 at
2.5 N, 0.8; wound steel E2 at 2.5 N, 12 and at 6 N, 74; bass E1 at 6 N, 11.

## Live playing

`vibestrings/live/` plays one instrument block by block. It calls the kernels of the offline renders. What differs is that
the score is not known.

- **Filters.** Each string is prepared open and then at one stop out of four semitones. The moving delay does the semitones in between, the
  vibrato and the pitch wheel. A change of set changes the filters at the nut and keeps the waves, as when a finger lands. The prepared
  sets are written to disk and depend on the preset and on the code that its family runs (`rig.PRIVATE`): a second start takes a fraction of a second, and a change in the piano does not
  prepare the violins again.
- **Plucks.** Offline, the finger pulls the string for 20 to 80 ms before it lets go. A key cannot announce its note, so the string starts from the static
  shape of that slow pull: two straight lines, plus the stretch. Piano hammers and harpsichord jacks keep their own travel.
- **Bow.** Speed and force follow the controls during the stroke. "Arco legato" plays one line: keys that overlap, or are less than
  60 ms apart, share a bow; the same key again gets a new attack; after 60 % of the longest stroke the bow turns with the next note; a chord keeps its top note. "Arco sustain" gives each
  note its own attack, and keys held together sound on two neighbouring strings; a third one takes the place of the oldest, and a step of one or two semitones replaces the held note unless both
  keys come together. In the other articulations, overlapping keys are slurred, detached keys change the direction, keys pressed within 35 ms make a double stop, and a third key is refused.
- **Tuning by ear** (`rig._tune`). During the preparation every stop of every string is played at velocity 80, without vibrato, and the finger is moved by what is heard, up to five times; an open string is
  corrected by its peg. The bow flattens the notes, a pluck stretches the string, and near a resonance of the body the bridge moves some partials and not others: no filter computed
  beforehand makes up for all that. The pitch heard is the mean of the first six partials, each with the weight of its amplitude (`calibration.pitch.heard_cents`). See the table below.
- **Hand.** Same costs as "Fingering and articulations", one note at a time. A note with no free string is refused and reported; no
  sounding note is taken away. An earlier note of the same chord may move to another string during its first 35 ms.
- **Piano and harpsichord.** Only the strings that move are solved with the soundboard. Those at rest load it as damping, spread over its modes, instead of being solved place by place.
  On the harpsichord they count for 0.3 of their load (`REST_LOAD`): a rendered piece only has the strings of its keys, and with all the strings at full load the board fell silent
  up to 10 dB sooner in the first 0.3 s after a note. The value is set on a rendered piece, not measured.
  Each blow of the keys fades on its own, from 0.42 to 0.7 s, as in the renderings. Before, the noise of a short note rang on after its release, 5 to 9 dB louder, then was cut at once.
  The sustain pedal holds the keys that are played and leaves the other dampers down, unlike the offline piano, where it frees all the strings. When the
  computation takes too long, the weakest strings are damped.
- **Time.** Audio and MIDI are in their own process. A message is placed in the block at its own time plus one block, so
  the delay is constant and there is no jitter of one block. Strings run at their own rate; a windowed-sinc converter goes to the rate of the device.

Measured in a container (one core of a Xeon at 2.1 GHz, Linux, other programs running: the same run varies by a factor of two):

- Fretless bass: within 1 to 2 dB per partial of the offline grid at the same rate. Piano: about 1 dB. Harpsichord: each string within 0.6 dB alone; the balance
  of two choirs that sound together depends on their exact timing, and differs more.
- Violin: within 7 cents, except for a moment after a loud double stop (35 cents once).

Load and delay on a laptop (i7-7700HQ, 2.8 GHz, 4 cores, Windows, Python 3.14, 2026-12-27) with `python/tools/live_benchmark.py`: blocks of 256 samples at 48 kHz, chords of
four notes (two under the bow) all over the range, four per second, pedal always down on the keyboards. Load is the time of computation over the time of sound; a block
above 1 is late, and the sound may be interrupted.

| Instrument | Mean load | 99 % of the blocks | Late, of 937 | Strings |
|---|---|---|---|---|
| Classical guitar | 0.21 | 0.60 | 2 | 6 |
| Violin | 0.43 | 0.63 | 0 | 4 |
| Double bass | 0.62 | 0.82 | 1 | 4 |
| Fretless bass | 0.68 | 1.10 | 20 | 4 |
| Electric guitar, single coils | 0.71 | 1.11 | 19 | 6 |
| Harpsichord | 1.00 | 1.67 | 435 | 46 |
| Grand piano | 1.03 | 2.05 | 435 | 53 |

- This is far denser than most music, but the piano and the harpsichord cannot take it: the sound is interrupted. Since this measure, they give up their weakest strings
  earlier; in the container this lowers the late blocks in most runs, not all, and it was not measured again on the laptop.
- Preparation on the laptop: 5 s for the fretless bass, 20 s for the classical guitar, 29 s for the harpsichord, 39 to 74 s for the others.

| Output of the laptop (Realtek) | Buffer | From a key to the output | Announced by the device |
|---|---|---|---|
| WASAPI, shared | 256 | 27.3 ms | 22.0 ms |
| WASAPI, shared | 128 | 24.7 ms | 22.0 ms |
| WASAPI, exclusive | 256 | 13.7 ms | 8.3 ms |
| WASAPI, exclusive | 128 | 8.3 ms | 5.7 ms |

These delays are computed from what the device announces; none was measured with a microphone, and the travel of the hammer or of the jack is not counted.

Notes heard more than 1 cent from their pitch, at velocity 80, before and after the tuning by ear (`python python/tools/check_instruments.py --all`):

| | Notes | Median, worst before, cents | Over 1 cent | Median, worst after | Over 1 cent |
|---|---|---|---|---|---|
| Violin | 88 | 1.06, 12 | 47 | 0.14, 3.5 | 3 |
| Viola | 85 | 0.77, 21 | 41 | 0.14, 6.7 | 2 |
| Cello | 88 | 1.82, 33 | 51 | 0.23, 4.3 | 5 |
| Double bass | 79 | 1.01, 27 | 40 | 0.22, 7.1 | 3 |
| Classical guitar | 120 | 3.32, 37 | 99 | 0.14, 8.7 | 14 |
| Folk guitar | 126 | 2.76, 35 | 97 | 0.18, 10.2 | 7 |
| Electric guitars, each | 132 | 1.6, 9.2 | 88 to 94 | 0.03, 0.05, 0.8 | 0 |
| Basses with coils, each | 84 | 2.0, 11 | 59 to 65 | 0.03, 0.04, 8.6 | 1 |
| Slap bass | 84 | 5.24, 25 | 78 | 0.18, 0.8 | 0 |
| Fretless bass | 84 | 4.56, 9.3 | 83 | 0.04, 0.5 | 0 |
| Grand piano, not tuned by ear | 88 | 0.41, 2.9 | 13 | 0.46, 2.9 | 14 |
| Harpsichord, not tuned by ear | 61 | 0.99, 2.8 | 29 | 0.99, 2.8 | 29 |

Over the 12 instruments with a neck: 36 notes of 1186 are left, about 840 before.

- The notes that stay off are near a resonance of the body (F#3 on the A string of the folk guitar, for example): the pitch then changes from one take to the next by more than the
  correction, and the best take is kept. Before, only the first partial was tuned on plucked strings, and ten stops of each string under the bow.
- The bias hardly depends on the velocity; what is left is a spread of about 0.7 to 0.9 cent (median) from soft to loud, as the string stretches more.
- The measure is the one that the tuning uses. The first partial alone, which a tuner would read, is within 0.2 to 0.9 cent (median), but up to 1.8 on the acoustic guitars.

Limits of live playing: on the low strings of the basses, harmonics 2 and 3 are refused, because the
loop has no room for the light finger. The slow pull before a pluck, and its small noise, are missing. The hand does not know the next notes, so its choice can be worse than that of the
offline fingering. One instrument at a time; no MPE, no aftertouch.

## Ensembles

`ensemble/` renders a score offline with up to 100 bowed players. Each one is a whole simulation: strings, body, bow, finger. There is no chorus and no copy; two
players share only what a section agrees on.

- **Who plays what** (`divisi.py`). The whole score is known. Where a part has several notes at once it is cut into lines, high to low, and the players take
  them in turn by rank, so the two players of a desk separate. Nobody is added. The double basses follow the cellos an octave lower when the score has no
  part for them, back up an octave under their lowest string.
- **Rehearsal.** For each different part, an average player chooses strings and bow strokes and corrects the finger by ear over four takes (`performance/bowing.py`).
  Everyone in the section then plays one take with these corrections, plus their own deviations.
- **Differences** (`musician.py`), drawn from the seed, the section and the rank: a player does not change when others are added, or with the number of processes.
  The slow ones keep a memory (first-order process), nothing is drawn at each sample, and all are cut at 2.2 standard deviations.

| Between players, standard deviation | Value | From |
|---|---|---|
| Attack, synchronization 0 | 18 ms each, so about 25 ms between two players | Wing et al. 2014: 24 and 28 ms against the first violin, two quartets |
| Attack, orchestra presets (synchronization 0.4) | 11 ms | Assumed: they follow a conductor and a leader |
| Pitch: habit, slow drift, each note | 2.5, 3 and 4 cents | Set so that the result falls in the range of Ioannou and Kob 2019: 4 to 15 cents for 4 to 9 violins |
| Vibrato: depth, rate | 22 %, 5 % | Depth assumed; rate about 0.3 Hz |
| Level: habit, drift | 10 %, 8 % of the gesture | Assumed |
| Bow: force, speed, place | 6, 5, 5 % | Assumed, small enough to stay in the playable range |
| Open strings; body modes, together and each; radiation of each mode | 1.5 cents; 1.2 %, 1.2 %; 12 % | Assumed |

- `amount` scales all of it, `synchronization` the attacks only. At amount 0 players still have the small random gestures and irregular vibrato of any player, each their own.
- An attack may come before the beat: the piece starts 0.15 s late to leave room for that. At least 60 % of the time between two attacks is kept.
- **Seats** (`layout.py`): desks of two, in rows around the conductor, each section in a sector; a seat can be imposed. Then one shared room, with a direct sound and early
  reflections for each player and one reverberant tail. The players hear nothing of each other: only the shared rehearsal keeps a section in tune, and sections are not tuned to one another.
- **Balance.** Sound power at forte, ISO 23591 (quoted by Skalevik 2023): violin 89, viola 87, cello 90, double bass 92 dB. The levels of the presets bring the engine there: played alone at
  velocity 90 over ten notes, it gives 62.8, 72.5, 68.9 and 74.5 dB at 1 m (mean energy). Notes of one instrument differ by up to 18 dB, so this is good to a few dB only.

Measured on 3 bars of the quartet by the 46 players, notes over 0.3 s: the pitch differs between the players of a section by 4 to 7 cents (median per section; 12 at most), and
the middle of a section is 3 to 7 cents rms off the written pitch.

Cost, 46 players, 4 cores in a container: 370 s for the 38 s of ten bars, about ten times the length of the piece, on processors shared with others. The time is proportional to the length.

**In the plug-in** (`cpp/engine/Person`, `Section`): one bowed section of 1 to 16 players, with the same differences of instrument, pitch, level and gesture. The attacks come after the key instead of around the beat,
and all the players take all the notes. Load in `PLUGIN.md`. One player alone is such a musician too, on time, unless the seed is 0. The random numbers start at `0x5EC7104E + 7919 x rank + 1000003 x seed`.

## Round robin of the plug-in

`Voice::vary` in `cpp/engine`: at each attack, a few quantities of the gesture are multiplied by `exp(share x spread x n)`, with `n` a normal number kept within 2. Spreads at 100 %, all assumed: pluck, force 10 %, slip-off time 20 %, direction 0.1 rad,
place 5 mm; bow, force 8 %, speed 5 %, place 8 %, first moment 20 %, and half of the pitch and level drift of an ensemble player; hammer, speed 6 %, felt 15 %; jack, speed 5 %, quill 3 %. The place of a pluck on the waveguides does not
move, as the lines are cut there. The desktop program does not have it.

Six repeated notes at 50 %, standard deviation of the level: classical guitar 0.60 dB (0.06 without), electric guitar 0.37 (0.02), piano middle C 0.33 (0.17, from the noise of the keys), harpsichord 0.19 (0.02), violin 0.19 (0.00), cello 0.48 (0.00).

## Known limits

- Room: rectangular only, sources without directivity, no obstacle and no air loss on the direct sound. Moving something prepares a new reverb: it is done
  between two sounds, or in the plug-in by a fade of 50 ms from one room to the other. The tail is the same everywhere in the room but for its level.
- Ensembles: bowed instruments only. Offline, a MIDI file has no slurs, articulations or bowings, so sections play neither spiccato, tremolo nor pizzicato.

- Longitudinal waves (except on the piano) and fret contact are not implemented. A `PitchCurve` keeps the
  stiffness and loss filters of the prepared string: partials of plucked notes far above it are stretched too much. Prepare a new string for those.
  The same fixed filters limit how high a curve can go. Players ask for the room they need (`highest`, `highest_stops`).
  A bowed player asks for it above the octave, and below it on a string whose filters leave none (the C string of the viola
  from the ninth semitone).
- Slurs do not exist in MIDI files (they do in MusicXML): `pluck_midi.py` plucks every note and `play_midi.py` slurs within its bow strokes.
- A pluck and a hammer act at the contact point only, which is one place per string and render.
- Tension variation has no ripple at twice the string frequency, so no force on the
  bridge from it, no phantom partials, no coupling between the two axes. With a moving
  delay, stability is tested, not proven.
- While the string is held, the stretch is estimated from the bridge side only and is
  too large. It becomes right one round trip after release.
- Bow: pressure is even over the width, the hair in use is fixed during a stroke, and twist
  is taken as equal over the width; the stick does not bend or bounce (spiccato is an imposed gesture), and the force is the
  one asked for. Bowing and plucking one string at the same time is not possible: the pluck wins.
- Bow: compute at 96 kHz. At 48 kHz it is stable but the timing of each slip is coarser.
- Winding noise (fingers scraping) and wear are not modelled.
- Individual partials of real wound strings also scatter around the smooth law. Published
  causes are bridge and nut compliance, body resonances and uneven or stopped-short
  windings. Only the bridge and body effects are modelled, and only with a body.
- For stopped notes, the extra tension from pressing the string down and the softness of
  the fingertip are not modelled.
- The contact point is rounded to a whole sample.
- A static force creeps slowly while a string is held, because the loop is lossy. It
  can leave a small decaying offset in the bridge force, not in the radiated sound.
- A preparation warning reports poor fits. No preset triggers it at 44.1, 48 or 96 kHz; the top piano key does.
- The contact is point-like: finger width is not modelled.
- Loss factors of steel strings and every `eta_friction` marked "assumed" need calibration.

## Sources

- Expressive Solo Violin, https://zenodo.org/records/5765676, CC BY 4.0: note changes of a real player, "Slurs". Nothing of it is in the program.
- Decca tree, usual sizes and places: https://en.wikipedia.org/wiki/Decca_tree, which quotes Schoeps (2 m wide, 1.5 m deep) and Pellowe.
- J. Braasch, N. Peters, D. L. Valente, "A loudspeaker-based projection technique for spatial music applications using virtual microphone control", Computer Music Journal 32(3), 2008: virtual microphones with patterns, distances and image sources.

- A. Novak, B. Lihoreau, P. Lotton, E. Brasseur, L. Simon, [Experimental Study of Guitar Pickup Nonlinearity](https://www.dafx.de/paper-archive/2018/papers/DAFx2018_paper_39.pdf), DAFx 2018: flux law and its constants.
- N. Horton, T. Moore, Modeling the magnetic pickup of an electric guitar, American Journal of Physics, 2009: motion across and along the plate.
- [Pickup Measuring Techniques](https://www.planetz.com/wp-content/uploads/2026/01/Pickup_Measuring_Techniques.pdf): inductances, resonance of a loaded single coil.
- R. Elliott, [Guitar pickups](https://sound-au.com/articles/pickups.htm): resistances, capacitances, cable, tone capacitors.
- H. Fleischer, [Schwingungen von E-Gitarren](https://www.rz.unibw-muenchen.de/lrt4/veroeffentlichungen/2001_2_schwingungen_egitarren.pdf), 2001, and Vibrations of electric basses, 1999 (unibw.de): modes and conductance of the neck.
- A. Pate, J.-L. Le Carrou, B. Fabre, [Predicting the decay time of solid body electric guitar tones](https://www.lam.jussieu.fr/Membres/LeCarrou/Articles/A8_Pate_PredictingDecayTime.pdf): conductance at the bridge and neck.
- [Pickup position database](https://agschaid.github.io/pickup-position-db): places of bass pickups.
- J. Chabassier, A. Chaigne, P. Joly, [Modeling and simulation of a grand piano](https://perso.ensta.fr/~touze/PDF/Batwoman/chabassier-jasa.pdf), JASA, 2013: strings and hammers of five keys, bridge positions, hammer speeds.
- A. Askenfelt, E. Jansson, [From touch to string vibrations](https://www.speech.kth.se/music/5_lectures/askenflt/stricont.html), KTH: contact times, highest hammer speeds.
- K. Ege, X. Boutillon, M. Rebillat, [Vibroacoustics of the piano soundboard](https://arxiv.org/pdf/1212.3068), and X. Boutillon, K. Ege, [Synthetic description of the piano soundboard mechanical mobility](https://arxiv.org/pdf/1210.5688): modal density, losses, waves between the ribs, mobility.
- J. Bensa et al., [The simulation of piano string vibration](https://core.ac.uk/download/28975049.pdf), JASA, 2003: orders of magnitude of string losses.
- G. Weinreich, [The coupled motion of piano strings](https://www.speech.kth.se/music/5_lectures/weinreic/motion.html), KTH: two decays of unison strings.
- B. Bank, L. Sujbert, [Generation of longitudinal vibrations in piano strings](https://web.phys.ntnu.no/~stovneng/TFY4160_2007/oving8/longitudinal_vibrations_in_piano_strings.pdf), JASA, 2005, and [A piano model including longitudinal string vibrations](https://dafx.de/paper-archive/2004/P_089.PDF), DAFx 2004: phantom partials, decay of the longitudinal modes.
- A. Askenfelt, E. Jansson, [From touch to string vibrations](https://www.speech.kth.se/music/5_lectures/askenflt/keybott.html), KTH: timing of the key bottom.
- Maker's [player's guide](https://ebow.com/players-guide) of a hand-held sustainer: places, normal and harmonic modes. [Description of its inside](https://diystompboxes.com/smfforum/index.php?msg=449987) by an owner: coils 1.3 inches apart. G. Heet, [US4075921](https://patents.google.com/patent/US4075921), expired: principle, reversed current.
- A. Holm, Salamander Grand Piano V3 (Yamaha C5), CC BY 3.0, [compressed copy](https://www.npmjs.com/package/@audio-samples/piano-velocity9): recorded notes used to set decay and balance.
- J. H. Smith, J. Woodhouse, [Modelling the friction of rosin](https://www.ioa.org.uk/system/files/proceedings/jh_smith_j_woodhouse_modelling_the_friction_of_rosin.pdf): steady-sliding friction, thermal model.
- P. Galluzzo, J. Woodhouse, H. Mansour, [Assessing friction laws for simulating bowed-string motion](https://api.repository.cam.ac.uk/server/api/core/bitstreams/d7446362-cc0c-4385-9030-9c1e745e5458/content): comparison of friction models, contact radius and layer, torsion data.
- H. Mansour, J. Woodhouse, G. Scavone, [Enhanced wave-based modelling of musical strings, Part 2](https://core.ac.uk/download/83938783.pdf), 2016: bow hair, torsion, effect of each on the playable range.
- J. Woodhouse, [Simulating a finite-width bow](https://euphonics.org/9-7-1-simulating-a-finite-width-bow/): width, hair as spring and damper, comparison with measurements.
- E. Bynum, T. D. Rossing, [Holographic studies of cello vibrations](https://www.ioa.org.uk/system/files/proceedings/eric_bynum_and_thomas_d._rossing_holographic_studies_of_cello_vibrations.pdf): cello body and air modes.
- A. Zhang, J. Woodhouse, [paper on cello bridges and body modes](https://core.ac.uk/download/77596296.pdf) and [Motion of the cello bridge](https://www.ioa.org.uk/system/files/proceedings/a_zhang_j_woodhouse_motion_of_the_cello_bridge.pdf): body modes, bridge resonance and foot width.
- H. Fleischer, [cello study, 2010](https://www.rz.unibw-muenchen.de/lrt4/veroeffentlichungen/cello_2010_netzversion.pdf) (German): bridge conductance.
- S. Serafin et al., [Torsion waves and friction characteristics](https://ccrma.stanford.edu/~serafin/SerafinEtAl.pdf), 1999: torsional speed ratio and Q.
- A. Askenfelt, [Measurement of the bowing parameters in violin playing](https://scispace.com/pdf/measurement-of-the-bowing-parameters-in-violin-playing-57d39anzgo.pdf): force, speed and distance used by players.
- K. Guettler, [paper on bowed attacks](https://viennatalk.mdw.ac.at/papers/Pap_01_20_Guettler.pdf): accepted durations of attack noise, 50 to 90 ms.
- [Bimanual coordination of bowing and fingering in violinists](https://core.ac.uk/download/20649867.pdf): fingers land 26 to 41 ms before the bow turns, on average. Not used yet.
- C. E. Cella et al., [TinySOL](https://zenodo.org/records/3685367), CC BY 4.0: recorded notes used to set the radiated balance. They also set the irregularity of the vibrato.
- University of Iowa Electronic Music Studios, [Musical Instrument Samples](https://theremin.music.uiowa.edu/MIS.html): recorded notes of violin, viola, cello and double bass, string by string, two sets. Levels measured to set the bodies, no sound is used.
- O. Romaní Picas et al., [Good-sounds](https://zenodo.org/records/4588740), and [MUSERC](https://zenodo.org/records/1560651), CC BY 4.0: recorded notes of cello (both), violin and double bass (Good-sounds), for the balance of the cello body and the noise of the bow.
- H. E. Pedroza Villalobos et al., [Guitar-TECHS](https://zenodo.org/records/14963133), CC BY 4.0: recorded notes used to set the vibrato of the electric guitar.
- Knut's Acoustics, [Typical string properties](https://knutsacoustics.com/files/Typical-string-properties.pdf), and Larsen, [Aurora viola strings](https://larsenstrings.com/wp-content/uploads/2025/09/larsen-aurora-viola-44-2025.pdf): viola string tensions.
- H. Johannsson, [Acoustics](https://www.hansjohannsson.com/rapidweaver%20export/rapidweaver%20export/ac.html): main resonances of violas.
- A. Askenfelt, [Eigenmodes and tone quality of the double bass](https://www.speech.kth.se/qpsr/1982/1982_23_4_149-174.pdf), STL-QPSR 23(4), 1982: air and top plate modes of double basses.
- A. Brown, [Double bass plate modes by laser vibrometer](https://awbmusic.com/wp-content/uploads/2021/06/2004_Documentation_of_Double_Bass_Plate_Modes_Using_the_Scanning_Laser_Vibrometer.pdf), 2004: modes of two double basses.
- J. Kirkness, [Double bass string tensions](https://jordankirkness.tripod.com/dbstringtension.html): tensions of published string sets.
- K. Guettler, [The bowed string](https://knutsacoustics.com/files/thesis-guettler-020607.pdf), thesis, KTH, 2002: impedances of double bass strings.
- J. Woodhouse, D. Politzer, H. Mansour, [Acoustics of the banjo: measurements and sound synthesis](https://acta-acustica.edpsciences.org/10.1051/aacus/2021009), Acta Acustica 5, 15, 2021: damping of steel strings.
- D. Russell, [Modal Analysis of an Acoustic Folk Guitar](https://www.acs.psu.edu/drussell/guitars/hummingbird.html), Penn State: mode frequencies.
- C. Issanchou et al., [String/frets contacts in the electric bass sound: simulations and experiments](https://hal-ensta.archives-ouvertes.fr/hal-01582578): the contact of a bass string with its neck.
- S. Bilbao, A. Torin, V. Chatziioannou, [Numerical modeling of collisions in musical instruments](https://arxiv.org/pdf/1405.2589): one-sided springs in finite differences.
- A. Chaigne, A. Askenfelt, Numerical simulations of piano strings, JASA 95(2), 1994: finite differences of a stiff string with losses.
- D'Addario, [EJ16 phosphor bronze set](https://daddario.com/products/guitar/acoustic-guitar/phosphor-bronze/ej16-phosphor-bronze-acoustic-guitar-strings-light-12-53): tensions.
- R. Mores, [Archive for the acoustical documentation of classical Spanish guitars, flamenco guitars and romantic guitars](https://zenodo.org/records/4604577), 2021, CC BY 4.0: bridge mobility and near-field sound of 65 guitars.
- [CNSM Dataset](https://zenodo.org/records/18696786), 2026, CC BY 4.0: bridge admittance of three violins.
- A. Mayer, M. Pamies-Vila, [A Comparative Study of 3D-Printed Cello Bridges, data set](https://zenodo.org/records/20797149), 2026, CC BY 4.0: hammer measurements on a cello; the wooden bridge is used here.
- E. Jansson, [Acoustics for Violin and Guitar Makers, chapter 8](https://www.speech.kth.se/music/acviguit4/part8.pdf), KTH: spectra of good and poor violins.
- E. Jansson, [Acoustics for Violin and Guitar Makers, chapter 4](https://www.speech.kth.se/music/acviguit4/part4.pdf), KTH: violin string masses, partial frequencies and bandwidths.
- G. Bissinger, [Structural acoustics of good and bad violins](http://strad3d.org/files/bissinger/JASA%202008%20Struct%20Acoust%20good%20bad%20violins.pdf), JASA, 2008: signature modes, damping trend.
- J. Woodhouse, [Tonal adjustment in the violin: the bridge](https://euphonics.org/7-5-tonal-adjustment-in-the-violin/): rocking and bouncing resonances, inertia, masses, mutes.
- J. Woodhouse, [On the "bridge hill" of the violin](https://archive.violinbridges.co.uk/wp-content/uploads/2015/06/Bridgehill.pdf), 2004: plate and bridge dimensions.
- I. Barbancho et al., [Inharmonicity-Based Method for the Automatic Generation of Guitar Tablature](https://riuma.uma.es/entities/publication/a6596b84-8c45-4440-827c-d79247375685), IEEE, 2012, table II: average `B` of classical and electric guitar strings.
- [Inharmonicity of Sounds from Electric Guitars](https://www.ce.cit.tum.de/fileadmin/w00cgn/mmk/Lehre/Musikalische_Akustik/PDF/1048.pdf), table 1: `B` of electric strings, attributed to Zollner 2007.
- M. Zollner, [Wound strings](https://www.gitec-forum-eng.de/wp-content/uploads/2020/08/poteg-1-2-wound-strings.pdf): usual core to outer diameter ratios.
- P. Chumnantas, [Inharmonicity in overwound strings](https://core.ac.uk/download/429733599.pdf), thesis, Edinburgh, 1995: windings stopped short of the ends raise the inharmonicity of piano bass strings.
- J. Woodhouse, N. Lynch-Aird, [Choosing Strings for Plucked Musical Instruments](https://core.ac.uk/download/222832012.pdf), Acta Acustica united with Acustica 105, 2019: nylon and gut data, air damping, harp gauges.
- H. Mansour, J. Woodhouse, G. Scavone, [Enhanced wave-based modelling of musical strings, Part 1](https://core.ac.uk/download/83938784.pdf), 2016: loss law and cello string data.
- B. Bank, M. Karjalainen, [Passive Admittance Matrix Modeling for Guitar Synthesis](https://dafx.de/paper-archive/details/KhIp4wXYNNsFzCbLHElaPA), DAFx 2010: passive multiport bridge (abstract consulted).
- J. Rauhala, V. Valimaki, [Dispersion Modeling in Waveguide Piano Synthesis Using Tunable Allpass Filters](https://dafx.de/paper-archive/details/n4Qv1ScD_VbmqShsq0ZVQQ), DAFx 2006: allpass cascade (abstract consulted; its closed form is not used).
- J. S. Abel, J. O. Smith, "Robust Design of Very High-Order Allpass Dispersion Filters", DAFx 2006: band splitting used for the starting poles.
- J. O. Smith, [Odd-order Lagrange interpolation summary](https://ccrma.stanford.edu/%7Ejos/pasp/Odd_Order_Lagrange_Interpolation_Summary.html), Physical Audio Signal Processing.
- C. Kemp, [The physics of unwound and wound strings on the electric guitar](https://core.ac.uk/download/96709297.pdf), PLoS ONE 12, 2017: core and winding model, gauges, measured mass ratios.
- [Bass string inharmonicity study](https://link.springer.com/article/10.1007/s42452-020-2391-2), SN Applied Sciences, 2020 ("Kemp 2020" above): hexagonal cores, winding stiffness factor.
- J. Pakarinen, [Spatially Distributed Computational Modeling of a Nonlinear Vibrating String](https://core.ac.uk/download/80700836.pdf), 2004, and J. O. Smith, [Tension Modulation](https://ccrma.stanford.edu/%7Ejos/pasp/Tension_Modulation.html): elongation from waves, delay variation.
- D. Chadefaux, J.-L. Le Carrou, B. Fabre, [Experimentally based description of harp plucking](https://www.lam.jussieu.fr/Membres/LeCarrou/Articles/A5_Chadefaux_HarpPluckingDescription.pdf), 2012, and its [modelling companion](https://www.lam.jussieu.fr/Membres/LeCarrou/Articles/A6_Chadefaux_HarpPluckingModeling.pdf): sticking and slipping phases, durations.
- C. Di Veroli, [Taskin 1769 stringing](https://www.braybaroque.ie/harps/Taskin_stringing.htm) and following pages, and [restringing](http://harps.braybaroque.ie/restringing.htm) of a Hubbard: lengths, gauges and metals of the harpsichord.
- A. Pate, J.-L. Le Carrou, A. Givois, A. Roy, [Influence of plectrum shape and jack velocity on the sound of the harpsichord](https://www.lam.jussieu.fr/Membres/LeCarrou/Articles/A17_Pate_PlectrumShapeJackVelocitySoundHarpsichord.pdf), JASA 141, 2017: lift, speed of the jack, modulus of iron wire.
- N. H. Fletcher, C. Beebe, [Acoustics of the Harpsichord and Clavichord](https://newt.phys.unsw.edu.au/music/people/publications/Acoustics%20of%20the%20Harpsichord%20and%20Clavichord.pdf): modes of the soundboard, levels.
- V. Valimaki et al., [Sound Synthesis of the Harpsichord Using a Computationally Efficient Physical Model](https://www.ee.columbia.edu/~dpwe/e6820/papers/ValPK04-harpsi.pdf), 2004: range of the plucking points.
- [Versilian Community Sample Library](https://github.com/sgossner/VCSL), CC0: recorded French harpsichord, for levels and decays only.
- M. Demoucron, S. Weisser, [Bowed strings and sympathy, from violins to indian sarangis](https://hal.archives-ouvertes.fr/hal-00810608), Acoustics 2012: vibrato of an open string through the string beside it. Read in summary only.
- A. M. Wing, S. Endo, A. Bradbury, D. Vorberg, [Optimal feedback correction in string quartet synchronization](https://pmc.ncbi.nlm.nih.gov/articles/PMC3928944), J. R. Soc. Interface, 2014: spread of the attacks. Read through a text extraction.
- S. Ioannou, M. Kob, [Investigation of the blending of sound in a string ensemble](https://www.pub.dega-akustik.de/ISMA2019/data/articles/000093.pdf), ISMA 2019: pitch between violinists in unison. The authors warn that vibrato makes it uncertain. Read through a text extraction.
- M. Skalevik, [paper 125](https://dael.euracoustics.org/confs/fa2023/data/articles/000125.pdf), Forum Acusticum 2023: table of ISO 23591 sound powers. Read through a text extraction; the standard itself was not read.
- P. Ge, L. Zhang, [Open string vibrato: does it exist?](https://emerginginvestigators.org/articles/24-001), Journal of Emerging Investigators, 2024: recordings of the open G of a violin, one player. Read through a text extraction.
- VibeReverb 1.6.0, `docs/ARCHITECTURE.md` and `docs/REFERENCES.md` of its repository: origin of the room reverb, with its own sources (Allen and Berry 1979, Jot and Chaigne 1991, Schroeder 1962, Moorer 1979, Schlecht and Habets 2015, Valimaki and Liski 2017).

## MIDI files

`play_midi.py` bows a MIDI file on the violin, viola, cello or double bass; `pluck_midi.py` plucks it on
a classical guitar or on one of those four instruments. One file is one instrument: `--voices` selects
tracks and `--transpose` moves the notes. A MIDI file has no fingering and no bowing, so
strings, fingers and positions are chosen as in "Fingering and articulations", and `play_midi.py` changes bow on each quarter note. This is not a model of a
musician. `render_ensemble.py` gives its tracks to the sections of an ensemble, see "Ensembles". A chord that the hand cannot take, or a note out of range, stops the program with the
name of the notes and the bar; with `--skip-unplayable`, those notes are left out.

- Bow: two strings at most under the hair. In chords of three or four notes the low strings come first,
  for 0.20 to 0.25 s. Each part is played up to four times to correct the finger, as in the quartet.
- Harpsichord: `harpsichord_midi.py` plays all the tracks but the percussion on one instrument, with one registration; pedals are ignored.
- Plucked strings: each note is a run of the whole instrument with the held notes stopped and the others
  free, and the runs are added. Two notes that sound together are therefore not coupled in tension.
- Tuning of four bars with chords: 1 to 2 cents rms (violin, viola, cello). On the double bass, played
  alone in a single line, 6 cents rms, median 1; the worst is a note of 0.15 s, 36 cents off.
  Single plucked notes over the whole range are within 6 cents, except at body resonances: up to 12 on the
  double bass, 9 on the viola and guitar, 8 on the cello.
- Limits: range of "Fingering and articulations";
  no slur, tempo rubato or dynamics beyond the velocities and tempo changes of the file, besides small default ones.

## MusicXML

`play_musicxml.py` and the "Score" tab play a staff of a MusicXML score on any of the 14 instruments. `notation/musicxml.py` reads the file, `notation/interpret.py` decides
what the player does, `notation/render.py` plays it with the engine. These are plain rules, not a model of a musician.

- **Read:** `.musicxml`, `.xml`, `.mxl`, by parts or by measures; notes, ties, voices, chords, grace notes, transposing parts, octave signs, repeats, endings, D.C., D.S., Fine and Coda, files with several movements.
- **Time** comes from the whole score, never from one staff, so that staves played one by one stay together: the playback tempo of the file, else the metronome mark (drawn, or typed
  as in "♩. = 72", "noire = 66", "M.M. 80", "ca. 120-132"), else tempo words in Italian, French, German and English (usual values, shaded by "molto", "poco", "ma non troppo"), else 100 quarter notes a minute.
  Then "più mosso", "langsamer" (12 % faster or slower), "doppio movimento", "l'istesso tempo", "quarter = dotted quarter", "a tempo" and "Tempo I". Rit. and accel. go down to 72 % or up to 130 %, less with "poco" and more with "molto",
  over their dashes, else two bars, or up to the next sign with "poco a poco". A repeated bar has the tempo of the first time. `notation/tempi.py` has the words. Also fermatas (1.8 times longer), and a last bar that slows down when the score says nothing there.
- **Loudness:** each dynamic has a level, from pp 32 to ff 108 around mf 76 on the scale of MIDI velocities. A hairpin, or cresc. and dim., goes to the next dynamic, or changes by 16 without one. Accents add to it.
- **Expression**, which can be set from 0 to 200 %: the first beat of a bar a little louder, slurs that grow and fade, higher notes slightly louder. These follow the general idea of the KTH performance rules, with our own values, set by judgement and not yet by listening.
- **Humanization**, from 0 to 200 %, 50 by default (`notation/human.py`): each staff has its own musician of an ensemble ("Ensembles"), with habits (always a little early or late, sharp or flat) and, for the bow, an instrument, a vibrato and gestures of their own. At 100 %, standard deviations of about 15 ms for the attacks, 1.2 dB, and 5 cents for bowed notes,
  with 18 % on the depth of the vibrato; at 50 %, half of it. Part of each deviation lasts a few seconds, the rest changes at each note. The delay is around the time of the score and never adds up, so staves still stay together; a chord moves as one,
  its keys up to 13 ms apart on a keyboard. Pitch and vibrato are left alone on open strings, frets and keyboards. A bowed note is tuned to the pitch it means, not to the exact one. The draw depends on the seed ("Player", 1 by default) and on the number of the staff: the same rendering twice, but
  another one for each staff, and for each seed when two players share a staff. Even at 0, the vibrato and the small gestures of the bow are those of the player. A plucked note takes one of three strengths and the length of the score, so that notes alike are still computed once. The values are set by judgement, not by listening. 0 moves no note.
- **Bow:** a slur is one bow, notes without slur have their own. Hairpins change speed and force inside a note. Staccato, spiccato, tremolo, sul ponticello, sul tasto, pizzicato, natural and
  artificial harmonics, trills, mordents, turns and slides are played. A string cannot be prepared for a harmonic and for high stops at once: a harmonic is a part computed apart, and is pressed as an ordinary note where that fails.
- **Pizzicato, bow and wood** follow the words of the staff, with their usual spellings, abbreviations and mistakes ("pizzicatto", "con legno", "c.l.b.", "arco", "senza legno"), also when a program cut them in pieces. Without words: the playback signs
  (`pizzicato`, or a change to the General MIDI program 46), a note given to a pizzicato instrument, or a part named "pizz.". Words win over playback signs, because "col legno" often comes with "no pizzicato". A sign holds until the next one, and the
  report counts the notes of each kind. Rehearsal marks, lyrics and page texts are not read for this.
- **Wood of the bow** (`notation/wood.py`), where "col legno" is written or from the start of the staff. Each note is a computation of its own. *Struck* (battuto, the usual meaning): the free mass of 4 g with hard contact of
  "Fingering and articulations", so the note is short, thin and in tune: 10 to 20 dB softer than the bow over one second. *Drawn* (tratto, when that word is written): a bow stroke with 8 % of the friction of rosin on 2 mm of uneven
  contact, faster and heavier than usual. It is 5 to 25 dB softer than the bow, with a pitch that comes and goes. No measurement of either contact was found: the values are assumed. The noise of the wood itself is not modelled.
- **Mute**, where "con sordino" is written (or "con sord.", "avec sourdine", "mit Dämpfer"... until "senza sordino"), or for the whole staff, or never. It is a mass on top of the bridge ("Bridge of the violin family"): 6.44 g on the violin, a classic ebony mute weighed by Acta Acustica 2025. Those of the other
  instruments follow the mass of the bridge to the power 0.6, assumed: 8, 22 and 44 g. Muted and open notes are computed on two instruments and added. The violin and viola lose 11 to 16 dB from 1.5 to 6 kHz, the cello 5 to 8 dB from 0.7 to 3 kHz and the double bass about 4 dB from 0.3 to 3 kHz.
  This mass changes the A-weighted level by only -0.7 to +3 dB with the same bow, where the article measured a violin 28 % less loud with this mute, about 5 phons. The muted notes are therefore lowered by 8 dB more, a plain gain
  asked for by Pierre, not a model. It is kept when the whole staff is muted: the file then peaks at -9 dBFS instead of -1, and is 6 dB softer on average on a violin excerpt, 8 on a cello one.
- **Plucked strings:** short slurs, hammer-ons, pull-offs, slides and ornaments are made by the left hand. Where the filters of a thick string leave no room for the curve (first string of the folk guitar five semitones up from the fourth fret, for instance), the arrival note is plucked again.
- **Keyboards:** two staves can be chosen together.
- **Pedals of the piano** (`notation/pedals.py`), read on all the staves of the part. *Sustain:* the signs start, stop, change, resume and discontinue, "Ped." and "\*" typed as words, or the playback marks of the file when nothing is printed; 50 % and more is down. A new "Ped." while
  the pedal is down, or a stop and a start together, is a change. The foot lifts with the notes and presses 0.12 s after them, or half the length of the shortest one if it is less: pressed with them, it would keep the previous chord. After grace notes, it catches the first one.
  "Con pedale", "Ped. simile": a change at each bar, and at each beat with a note that was not there yet, until the next sign or "senza pedale". A pedal begun before the first bar chosen is down; a repeat or a new movement lifts it.
  *Sostenuto* signs, and *una corda* / *tre corde*, are followed too. No half pedal (`docs/PATENTS.md`, VS-P07). The delays and rules are set by judgement.
- **Range:** a staff that does not fit moves by octaves, unless a transposition is given. A note that the hand cannot take is left out and named in the report.
- **File:** 24-bit PCM, 48 kHz, peak at -1 dBFS without a mute, 0.2 s before the first instant of the score or of the bars chosen. Mono for a dry bowed or plucked instrument, stereo for keyboards and in a room.
  Each file has its own gain: the balance between staves is to be set in the mix.
- **Tried:** 807 scores of the music21 corpus: 788 read, the 19 others hold no note. On four excerpts, the pitch of the measured notes is within 5 cents at the median, the resolution of the check;
  1 of 52 notes on the violin, 2 of 35 on the cello and 2 of 147 on the guitar were further off, short or covered by others. One minute of guitar takes 25 s on 4 cores, 30 s of cello about 20 s, 12 bars of piano 36 s. **Not listened to yet.**
- **Not played, and said in the report when seen:** harmonics of plucked strings, slides on keyboards.
  Percussion without pitch, cue notes, swing and lyrics are ignored. Very short high spiccato notes of the cello can lack a clear pitch.
- **Source:** A. Friberg, R. Bresin, J. Sundberg, [Overview of the KTH rule system for musical performance](https://doaj.org/article/b9777deda14d4bfd918b6112f9f21c85), 2006.
  Masses and loudness of violin mutes: [Acta Acustica 9, 2025, table 1](https://acta-acustica.edpsciences.org/articles/aacus/full_html/2025/01/aacus250004/T1.html).
