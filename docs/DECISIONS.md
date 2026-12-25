# Decisions

| Topic | Choice in this prototype | State |
|---|---|---|
| Package layout | `python/vibestrings/`, as in ARCHITECTURE.md | Proposed, reversible |
| Body modes | Plate formula and hand-entered modes; no impulse response import | Proposed, follows PATENTS.md 9.6 |
| Fractional delay | Lagrange order 5 | Tested |
| Oversampling | None: contact is the only fast nonlinearity and it is short | Revisit with bow and hammer |
| Dispersion | Up to 24 allpass sections with separate poles, under 1 cent | Tested |
| Stopped notes | Fret or finger placed in tune by default; `offset` moves it | Tested |
| Tension variation | Smoothed mean over one period, on by default, `tension_variation=False` to disable | Tested |
| Wound strings | Effective properties from construction, or a measured inharmonicity instead of the computed stiffness | Compared with published guitars |
| String files | Schema 2: `axial_stiffness_n` or a `construction` block. Schema 1 still loads, without tension variation | Proposed |
| Room reverb | Simplified VibeReverb rewritten in `acoustics/`, one shared network; not a binding to the C++ plug-in | Tested, listening pending |
| Room coordinates | x left to right facing the stage, y from the stage to the back, z up, as in VibeReverb | Proposed |
| Bow | Not started, on request | Waiting |
| License | GPL-3.0, "only" or "or later". `acoustics/` and `dsp/band_filter.py` derive from VibeReverb, which is under GPL v3 | Open |

## Patent review status

The design follows the candidate alternatives ALT-01, 02, 03, 05 and 06 of PATENTS.md.
No claim chart has been written and no legal status has been checked. VS-P02 (string
and body coupling) and VS-P03 (sympathetic resonance) must be compared with
`dsp/string_kernel.py` before any public distribution.

A quick web search on tension variation in string synthesis (2026-12-25) showed no
obviously matching patent. It covers little and clears nothing.

A search for the dispersion filter reference returned US 8,391,504 ("Method and system
for artificial reverberation employing dispersive delays"). It has not been read. Add it
to the review, with `dsp/dispersion.py`.

### Room reverb (2026-12-25)

The parts of VibeReverb reused here were read in its source code. It is a classical feedback delay network
with separate early paths, not a scattering delay network: no line stands for a wall, and
wall junctions are not connected to each other. This is candidate A of PATENTS.md 9.5
(VS-P04). Precautions of VibeReverb's own patent file that are kept here:

- outputs are read from the lines, before the matrix (US 8,345,887, active);
- there is no "size" control: line lengths come from the real room (US 10,559,295, active);
- no velvet noise, no measured or modelled ear response.

One web search added a family closer to a reverb shared by several sources: Creative,
US 6,188,769, US 6,917,686 and US 7,561,699, priority 1998. Google Patents lists the last
two as expired; the first was not opened. None of this is a legal opinion.
