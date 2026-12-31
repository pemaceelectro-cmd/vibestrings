# VibeStrings — Patent landscape and implementation watchlist

**Project:** VibeStrings v0.0.1  
**Scope:** Python/Numba reference engine, future C++/iPlug2 port, GPL-3.0 distribution  
**Review date:** 2026-12-24  
**Revision:** 2 (2026-12-28) — granted claims compared with the code, section 1.1  
**Document status:** Preliminary technical patent screening — not a freedom-to-operate (FTO) opinion  
**Languages:** English, as specified for the project's technical documentation.

## 1. Executive summary

VibeStrings' proposed digital waveguide, bow, pluck and hammer engine has substantial historical patent literature. Several foundational US waveguide and excitation patents from the 1990s are explicitly listed as expired. This is encouraging for development using independently implemented, documented classical methods.

However, several newer patent families deserve claim-by-claim analysis before the corresponding features are implemented or publicly distributed:

| Review priority | Family / representative publications | VibeStrings feature |
|---|---|---|
| P1 | [US7915515B2](https://patents.google.com/patent/US7915515B2/en), [EP2047455B1](https://patents.google.com/patent/EP2047455B1/en), [FR2904462B1](https://patents.google.com/patent/FR2904462B1/fr) — Modartt | Physical keyboard-string instrument parameters, presynthesis of modal partials, real-time piano/harpsichord |
| P1 | [US8115092B2](https://patents.google.com/patent/US8115092B2/en), [EP2261891B1](https://patents.google.com/patent/EP2261891B1/en) — Yamaha | Multi-axis string vibration, modal string/body coupling and acoustic radiation |
| P1 | [US8530736B2](https://patents.google.com/patent/US8530736B2/en) — Yamaha (added 2026-12-26) | String as a delay loop, force on its support, body in modal coordinates: the core of the engine, for every instrument |
| P1 | [EP3800630B1](https://patents.google.com/patent/EP3800630B1/en), [US11562723B2](https://patents.google.com/patent/US11562723B2/en) — Casio | Sympathetic resonance through coupled pitch-specific feedback loops |
| P1 | [US8908875B2](https://patents.google.com/patent/US8908875B2/en) — King's College London | Scattering delay network (SDN) room reverberation, if present in VibeReverb |
| P1 | [US8895831B2](https://patents.google.com/patent/US8895831/en) — Yamaha (added 2026-12-28) | Piano dampers and soft pedal |
| P1 | [US11961499B2](https://patents.google.com/patent/US11961499B2/en) — Yamaha (raised to P1 on 2026-12-28) | Order of the string and of the key noise |
| P1/P2 | [US9805704B1](https://patents.google.com/patent/US9805704B1/en), [US11049482B1](https://patents.google.com/patent/US11049482B1/en) and related documents | Modal filter identification from room impulse responses; spatially varying modal reverberation |
| P2 | [US8729376B2](https://patents.google.com/patent/US8729376B2/en) — Yamaha | Resonant delay-loop excitation from processed recordings |
| P2 | [US8648240B2](https://patents.google.com/patent/US8648240B2/en) | Virtual retuning of physical string-instrument signals |
| P2 | [US12207075B2](https://patents.google.com/patent/US12207075B2/en) — Agora | Shared spatial reverberation in networked communication; narrower than the project |

**Priority legend**

- **P1:** perform focused claim chart and territory review before committing to an implementation.
- **P2:** review if the specified feature adopts the indicated mechanism.
- **P3:** background or lower apparent overlap; retain as prior art and investigate if scope changes.
- **Historical:** document appears expired, or its age indicates it is outside the ordinary patent term; not a clearance of subsequent patents.

These are qualitative engineering review priorities, not findings of infringement, enforceability or patent validity. A title, abstract, similarity of results, programming language, different product name, or independent invention alone cannot establish that an implementation lies outside a patent claim.

Section 9 adds concrete alternative architectures, comparison points, tests and release gates to the patent inventory. They are candidate engineering designs, not legal clearance.

This document does **not** establish that all VibeStrings algorithms are patent-free. Sections 3 to 5 were first written against the specification; section 1.1 and the "Compared with the code" notes look at the code itself.

### 1.1 Granted claims compared with the code (2026-12-28)

Independent claims read in the granted publications (PDF text, or page images for US11961499); those of US7728213, US7109406, US11893968 and US7572972 only through an extraction of the published text, not word for word. The comparison is an engineer's, not a legal opinion; dates and status are the estimates
of Google Patents, and **no official register was consulted**. "Close" means that no clear difference was found on at least one independent claim.

| Patent, indexed end | What decides | Against the code | Result |
|---|---|---|---|
| US8530736 (Yamaha), 2031-12-02 | Delay loop, force on a support, body in modal coordinates, sound from the modes; **United States and Japan** | Each element of claims 1, 5 and 6 has a counterpart: 3, VS-P06 | **Close: the whole engine** |
| EP3800630 (Casio), 2040-09-10 | Loops of two keys summed, own signal subtracted, result returned to the loop | The bridge gives each string its velocity minus the wave that arrived: 3, VS-P03 | **Close: every instrument with several strings, in force in France** |
| US8895831 (Yamaha), 2030-10-07 | Damper coefficient varied in time from the key and the pedal | The piano damper lands in about 4 ms when the key or the pedal moves: 3, VS-P07 | **Uncertain: piano** |
| US11961499 (Yamaha), 2040-04-15 | Two sounds per key whose order reverses with the acceleration of the key | The order never reverses since 2026-12-29, offline like in the plug-in: 3, VS-P08 | Element absent |
| US11922911 (StaffPad), 2042-12-02 | One map per characteristic of the score, a ledger of levels of the dynamics | Lines of tempo and level in `notation/interpret.py`: 6.21 | **Uncertain: scores only** |
| US8115092 (Yamaha), 2030-06-06 | String displacement **in modal coordinates**, and pressure by **convolution** with an impulse response | Neither is there: 3, VS-P02 | Two elements absent |
| US7915515 (Modartt), 2027-10-20 | Frequency and damping of each **partial** computed beforehand; sound made of these partials | Strings are delay loops; no partial is computed for synthesis: 3, VS-P01 | Main element absent |
| US7702116 (microphone bleed), 2029-02-18 | Low-pass filter, delay and attenuator in series for each spot microphone, **and** a reverb, room microphones with the same series, a multiplexer | No low-pass filter on a direct path: 6.17 | Element absent |
| US7728213 and US7109406 (divisi), 2025-03-29 for the first | Live, iterative allocation of channels to notes; allocation tables | No allocation; and the first is indexed as expired: 6.16 | Not used |
| US11893968 (Casio, stroke sound), 2042 | Window-multiplied **waveform data**, stroke **data** without the partials | Nothing recorded, no waveform data: 6.6 | Element absent |
| US7572972 (Softube), expired for fees | Loop through an amplifier, a **room** and a string | No amplifier with loudspeaker or room in the loop: 6.7 | Element absent |

**France:** of the five first families, only EP3800630 has a member in force there according to Google Patents. The others are listed in the United States, with Japan for the two of VS-P06 and VS-P08, and Germany for VS-P08.

An absent element is a good sign, not a clearance: equivalents and dependent claims are for a specialist. The five first lines are the questions to give to one, **before any public distribution**.

### 1.2 Second look at the five patents (2026-12-29)

Claims of US8530736, EP3800630, US8895831 and US11562723 read again on Google Patents, and earlier publications sought. An engineer's reading, not a legal opinion. The European register and the USPTO Patent Center
could not be read by a program: both have to be opened by hand ([EP20195432](https://register.epo.org/application?number=EP20195432), and [Patent Center](https://patentcenter.uspto.gov/) for application 13/314,563).

| Patent | In the installer? | What is new | What remains |
|---|---|---|---|
| EP3800630 and US11562723 (Casio) | Yes | Smith published in 2005 the very junction that the engine uses, fourteen years before the priority | In force in France, Germany and Great Britain, and in the United States (4th-year fee paid on 2026-07-08): a specialist must confirm the argument |
| US8530736 (Yamaha) | Yes | Two earlier publications, both more than a year before the filing in the United States | In force in the United States; Japan not read |
| US8895831 (Yamaha, damper) | Piano only | **Possibly expired since 2026-11-25** | One look at Patent Center |
| US11961499 (Yamaha, key noise) | No | The Python program now has the timing of the plug-in: the order of the two sounds never reverses | Nothing on the main point; German and Japanese claims not read |
| US11922911 (StaffPad) | No: it concerns scores, in Python only | Not read again (page not available) | Public release of the Python program |

**Casio.** J. O. Smith, *Physical Audio Signal Processing*, [December 2005 edition](https://ccrma.stanford.edu/~jos/pasp05/Two_Ideal_Strings_Coupled.html), two strings on one bridge: the velocity of the bridge is a filter applied to the
sum of the waves of the strings, `Vb = Hb (R1 V1+ + R2 V2+)`, and each string receives `v- = vb - v+`, its own wave subtracted. This is what `string_kernel.py` and `StringKernel.cpp` compute, the filter being the modes of the body.

- If claim 1 is read broadly enough to cover the engine, it seems to cover that text too, which bears on its validity. If it is read narrowly, as its description shows it (the sum of the loops minus one's own, so that only the *other* notes return), the engine differs:
  `vb` still holds the answer of the body to the string itself, and the subtraction is the reflection that closes the loop, not the removal of one's own share.
- The examiner cited EP0459393 (Yamaha, 1990: two string loops that feed each other). Smith's text is not in the list of citations of Google Patents. No opposition was filed and the time for it is over: a dispute would go through a court.
- The text says "keys": two notes held together, on any instrument of the plug-in.

**Yamaha, whole engine.** The application was filed in the United States on 2011-12-02, before the law of 2013. Under that law ([35 USC 119(a)](https://bitlaw.com/source/35usc/119-(pre-AIA).html)), a publication more than one year before the *American* filing
counts against the patent whatever the Japanese priority date. This corrects what VS-P06 said before.

- Bank and Karjalainen, DAFx-10, 6 to 10 September 2010: almost fifteen months before. Waveguide string with loss filters, bridge as a sum of modes, one second-order filter per mode driven by the forces (section 3.2, equations 5a and 5b), wave returned to the string,
  sound taken from the velocity of the bridge. It does not say "modal coordinates", but each filter is the equation of motion of one mode.
- J. Woodhouse, [On the synthesis of guitar plucks](https://euphonics.org/wp-content/uploads/2022/03/Guitar_I.pdf), Acta Acustica 90, 2004, section 2.4: waveguide string, and body resonances put in with recursive filters, "one per mode". He found the method often unstable.
- Whether one of them shows *every* element of claim 1 is the question for a specialist.

**Yamaha, damper.** Granted on 2014-11-25. The 12th-year fee was due by 2026-05-25, or with a surcharge until 2026-11-25. A reminder was mailed on 2026-07-13, so it was not paid then, and Google Patents shows nothing after. If it was not paid, the patent has expired.

**What this changes.** For the plug-in, the question for a specialist comes down to two families, with documents to show for each. It is not a clearance: the engine still resembles the claims, and only a court, or a qualified opinion, can say that a patent does not hold.

## 2. Legal scope and research methodology

### 2.1 Sources and limits

Screening was performed using public web searches and patent publications indexed by Google Patents and, where useful, Justia, with selected independent claims inspected. Links to the underlying documents are provided for reproducibility. Google Patents' legal status is expressly an estimate and must not be treated as an official register decision.

The European Patent Register was attempted for the Modartt, Yamaha and Casio applications, but the individual records could not be retrieved through the search interface used. National status, maintenance fees, reinstatement, unitary effect, European validations, opposition/limitation and continuation status therefore remain unverified. No exhaustive professional patent database search, legal claim construction, or opinion from a patent attorney was performed.

Search terms included:

- digital/closed waveguide networks, filtered delay loop, physical model synthesis, string dispersion;
- bowed string, friction, hammer, felt, pluck, piano, longitudinal modes, sympathetic resonance;
- Modartt/Pianoteq, Yamaha, Casio, Stanford, Julius O. Smith;
- modal resonators, impulse-response mode extraction, adaptive reverberation, scattering delay network;
- virtual pickups, electric guitar modelling, E-Bow/sustainer, MIDI fingering, pitch correction, dynamic voice allocation and oversampling.

The review prioritizes French/European and US publications because the project is developed in France and intends worldwide open-source distribution. Where a family includes JP, CN, CA, GB or other members, they must be assessed separately if relevant. Country coverage is not the same as operating-system support.

### 2.2 Rules for interpreting patents

- The ordinary European patent term is 20 years from filing, subject to earlier lapse and exceptions. US utility patent terms generally run 20 years from the applicable filing date, with adjustments, transitional rules and maintenance fees.
- Protection is territorial. A US patent is not a French patent; an EP grant requires checking its territorial effect and the status relevant to each country.
- A WO/PCT publication is an international application, not a worldwide granted patent; A1/A2 publications generally identify applications, while B1/B2 generally identify grants. Historical US A-number documents can also be granted patents.
- Under EPC Article 69, claims define the scope of protection with the description and drawings used to interpret them. Compare granted independent claims and relevant dependent claims, including amended claims and equivalents with legal advice.
- The GPL-3.0 does not grant authorization under unrelated third-party patents. Section 11 addresses patent grants and obligations involving contributors and others; it is not a global patent license.
- Noncommercial or free distribution does not automatically remove patent risk. Exceptions and acts governed by a patent are jurisdiction-specific.
- Expiration of a foundational patent does not imply that later improvement patents have expired. Expired claims may serve as technical references; copying third-party source code still has separate licensing implications.

**Official references:**

- [EPO — Article 63, term of the European patent](https://www.epo.org/en/legal/epc/2020/a63.html)
- [EPO — Article 69, extent of protection](https://www.epo.org/en/legal/epc/2020/a69.html)
- [European Patent Register](https://register.epo.org/)
- [INPI — French patent register and status extract](https://www.inpi.fr/etat-des-inscriptions-d-un-brevet), [DATA INPI](https://data.inpi.fr/)
- [USPTO — Patent policy and term](https://www.uspto.gov/ip-policy/patent-policy/patents), [USPTO — Maintenance fees and term](https://www.uspto.gov/patents/maintain)
- [GPLv3 — Section 11 (Patents)](https://gcc.gnu.org/onlinedocs/libstdc%2B%2B/manual/appendix_gpl.html)

## 3. P1 — Detailed dossiers

### VS-P01 — Modartt: physical modelling of keyboard-and-string instruments

| Field | Observation |
|---|---|
| Inventor | Philippe Guillaume |
| Assignee on US/EP records | Modartt |
| Earliest priority | 2006-07-28 |
| US | [US7915515B2](https://patents.google.com/patent/US7915515B2/en), issued 2011-03-29; indexed as active, adjusted expiration 2027-10-20 |
| EP | [EP2047455B1](https://patents.google.com/patent/EP2047455B1/en), granted 2011-09-07; indexed as ceased, underlying anticipated term date 2027-07-13 |
| FR | [FR2904462B1](https://patents.google.com/patent/FR2904462B1/fr), indexed as expired for fees |
| International and other members | [WO2008012412A2](https://patents.google.com/patent/WO2008012412A2/en), JP5261385B2, CN101473368B, CA2651981A1, ATE523873T1 (family members identified through the FR document; individual statuses not checked) |

**Source and claim:** US granted claim 1, available in the [Justia grant text](https://patents.justia.com/patent/7915515). It concerns a combination of physical characteristics of keyboard-instrument strings and soundboard, a presynthesis stage computing the frequencies and decay coefficients of damped partials, and real-time synthesis of the sound from those partials. The user-editable physical parameters are also relevant to dependent claims.

**Potential overlap:**

- Piano, harpsichord and other keyboard-based string instruments.
- Body and string editors.
- Offline preparation of physical parameters and modal coefficients.
- Replacing the complete coupled system by precomputed damped sinusoidal partials for efficiency.
- Coupled detuned strings, editable physical soundboard properties.

**Important distinction:** VibeStrings specifies **real-time bidirectional string waveguides and dynamic mechanical coupling** to a modal body. That is not automatically equivalent to the claimed presynthesis/partial-rendering combination. Nevertheless, merely putting a waveguide somewhere in the signal chain would not provide clearance if the rest of the claimed combination were implemented.

**Action:** Do not adopt a precomputed whole-instrument additive partial renderer for piano/harpsichord without a US claim chart. Keep explicit time-domain string state and causal contact dynamics as the baseline; have the resulting architecture assessed. Verify FR and national validations of the EP grant separately; the non-active EP/FR indexing does NOT mean the US patent is expired. Recheck all territories and the US adjusted date before release.

**Compared with the code (2026-12-28), US claim 1, the only independent one besides the recording medium of claim 24:** it needs a presynthesis module that gives the frequency and the damping of each exponentially damped
sinusoidal partial from a soundboard parameter and a string parameter, and sound composed of these partials. The piano and the harpsichord compute delay loops and body modes sample by sample; what is prepared beforehand is filters.
The modes of the body are damped sinusoids too, but they are those of the soundboard, driven by the strings, not the partials of a sound. Main element absent, equivalents to be judged. Indexed end: 2027-10-20.

### VS-P02 — Yamaha: modal string/body/radiation synthesis

| Field | Observation |
|---|---|
| Inventor | Eiji Tominaga |
| Assignee | Yamaha Corporation |
| Priority | 2009-06-03 |
| US | [US8115092B2](https://patents.google.com/patent/US8115092B2/en), granted 2012-02-14; indexed active, adjusted expiry 2030-06-06 |
| EP | [EP2261891B1](https://patents.google.com/patent/EP2261891B1/fr), granted 2012-02-15; indexed not in force, nominal term ending 2030-06-02 |
| Related applications | [EP2365481A1](https://patents.google.com/patent/EP2365481A1/fr), also CN101908333B and ATE545929T1 in the family; legal status and exact claims separately unverified |

**Source and claim:** US granted claim 1 covers a particular simulation chain connecting force and displacement at string support points, modal-coordinate string motion, mechanically coupled body modes, feedback of support displacement, and acoustic radiation reconstructed using a response/convolution from body modal velocities at an air observation point. Dependent claims discuss three-axis vibration, dampers, hammers and soft pedals.

**Potential overlap:**

- Both transverse directions and longitudinal string vibration.
- Mechanical bridge/soundboard feedback and multiple strings.
- Modal body resonators, multiple support/coupling points.
- Piano hammer compression, damper and soft-pedal models.
- Microphone acoustic radiation if mode-to-pressure responses are convolved.

**Action:** Compare claims 1 and relevant apparatus/system claims with the proposed waveguide-string/modal-body architecture, including exact coordinates, force/displacement exchange and radiation path. Direct waveguide state propagation is a technically meaningful distinction from solving string modal coordinates, but no non-infringement conclusion follows without a chart. The project already excludes instrument directivity and intends modal rather than convolution-based body rendering; preserve those choices unless an explicit review permits changes. Verify EP national status and the additional related applications.

**Compared with the code (2026-12-28), independent claims 1 and 9:** both need the displacement of the string on a **modal coordinate system** and the sound pressure as a sum of **convolutions** with an impulse or frequency response. The strings
are delay loops (finite differences for the fretless and slap basses), and the pressure is a weighted sum of the motion of the modes. Two elements absent. Keep both: no modal string and no radiation by convolution.
**Family:** a divisional, US8895831, has different claims: VS-P07. Google Patents gives EP2261891B1 as not in force, EP2365481A1 as withdrawn and CN101908333B as lapsed for fees; CN103531192B as lapsed too. The family listed has no other member in force than the two US grants.

### VS-P03 — Casio: closed-loop sympathetic resonance synthesis

| Field | Observation |
|---|---|
| Assignee | Casio Computer Co., Ltd. |
| Priority | 2019-09-24 |
| EP | [EP3800630B1](https://patents.google.com/patent/EP3800630B1/en), filed 2020-09-10, granted 2024-12-04; indexed active, anticipated expiry 2040-09-10 |
| Other family members | [US11562723B2](https://patents.google.com/patent/US11562723B2/en), JP7167892B2, CN112634848B; their independent statuses must be checked |

**Source and claim:** EP granted independent claims 1 and 8 concern combining pitch-specific loop outputs, subtracting a contribution circulating in the destination loop, and feeding the resulting other-pitch components back into that loop to produce resonance. Claim 13 relates to a program/storage medium and related attenuation.

**Potential overlap:**

- Sympathetic resonance between piano strings or other stringed instruments.
- Optimization that sums all loop outputs and removes each recipient's own signal before reinjection.
- Pitch-dependent feedback and control of resonance amplitude.

**Action:** Do not select the specific global-sum/self-subtraction loop feedback structure without claim analysis. The proposed physical coupling via a mechanical bridge and independently modelled body resonances should be reviewed as a concrete alternative, not assumed free from the claim. Ensure the final matrix/network and its algebraically equivalent implementations are examined. Confirm whether EP protection is actually valid in France and other markets.

**Compared with the code (2026-12-28), EP claim 1:** for two keys pressed, a loop per pitch; (a) an integration signal made from the two loop outputs; (b) the signal circulating in the first loop subtracted from it; (c) the result returned to the first loop, whose
output then carries components of the other pitch. In `dsp/string_kernel.py` and `cpp/engine`, the waves of all the strings drive the modes of the body, whose bridge velocity `vb` returns to each string as `vb - a_in`, `a_in` being the wave of that same string.

- (b) and (c) have a direct counterpart. For (a), `vb` is not a sum of the outputs: it is the answer of the modes to the sum of the forces. Whether "integrating" covers that is **the question for a specialist**. **No clear difference: close.**
- It touches live playing of any instrument whose strings share a body, in the countries where the European patent is in force. **It is in force in France**, according to the events that Google Patents copies from the EPO: French fee of the 7th year paid on 2026-08-11, German and British ones too; no opposition filed; lapsed in most other countries.
- **For validity:** this subtraction is the ordinary junction of digital waveguides (outgoing wave = velocity of the junction minus incoming wave), for which US4984276, expired, is the reference of section 4 (its text was not read again). The guitar bridge of Bank and Karjalainen
  ([DAFx 2010](https://www.dafx.de/paper-archive/2010/DAFx10/BankKarjalainen_DAFx10_P60.pdf)) sends a reflected velocity wave back to each delay line from modes in parallel. Both are earlier than the priority of 2019.

### VS-P04 — King's College London: SDN digital reverberator

| Field | Observation |
|---|---|
| Inventors | Enzo De Sena, Zoran Cvetkovic, Huseyin Hacihabiboglu |
| Assignee | King's College London |
| US | [US8908875B2](https://patents.google.com/patent/US8908875B2/en) (application US20130202125A1) |
| Filed | 2012-02-02 |
| Granted | 2014-12-09 |
| Indexed status | Active; adjusted estimated expiry 2032-11-28 |
| Territorial search | The public family table lists only US for this family (rechecked 2026-12-24). No EP/FR equivalent was identified by this search; not proof that no related rights exist. |

**Source and claim:** US claim 1 describes a room-surface network with junctions linked to every other junction by bidirectional delays, source injection and receiver extraction through separate directed delay paths, and surface filtering arranged to act once per reflection.

**Potential overlap:**

- VibeReverb if it includes a geometrically positioned fully connected SDN with the claimed injection/extraction/filtering arrangements.
- Source/receiver positions and acoustic reflections.
- Room absorption model and multi-microphone extraction.

**Important distinction:** A generic shared late feedback delay network (FDN) does not necessarily implement this specific SDN combination. Likewise, a selectively connected SDN is not automatically legally clear: the other claims, equivalents, and related patents must be examined.

**Action:** Obtain the real VibeReverb code and topology. Compare graph connectivity, competing claims, placement of absorption filters, injection/extraction points, and each bidirectional delay. Prefer a documented classical FDN for the late field with separate early paths as an engineering baseline if appropriate, conditional on review. Do not copy the contested SDN architecture simply because the related academic paper is public.

Academic references for study, not licenses:
- [De Sena et al., Scattering Delay Network: an Interactive Reverberator for Computer Games (2011)](https://desena.org/sdn/)
- [De Sena et al., Efficient Synthesis of Room Acoustics via Scattering Delay Networks (2015)](https://doi.org/10.1109/TASLP.2015.2438547)

### VS-P05 — Artificial reverberation using modal decomposition

**Documents:**

- [US9805704B1](https://patents.google.com/patent/US9805704B1/en), granted 2017; status not independently obtained in this review.
- [US11049482B1](https://patents.google.com/patent/US11049482B1/en), granted 2021-06-29; indexed active, anticipated expiry 2034-12-02.
- The latter document identifies related US10825443B2, US11087733B1, US11488574B2, US12087267B2 and US12770598B1. Check these individually; related filings are not automatically identical claims or statuses.

**Claim focus:**

- US9805704B1 claim 1 concerns parallel mode filters for artificial reverberation, designed using a measured room response with mode frequencies selected based on measured amplitude versus a threshold.
- US11049482B1 claim 1 concerns adapting mode gains during movement of a source between positions by fitting data from multiple measured impulse responses. **Independent claim 14 must also be reviewed:** it covers a measured response of a room or resonating object, filter parameter estimation from that response, parallel modal processing and summation for artificial reverberation; it is not restricted to moving sources or threshold-based mode selection. The published claim must be read as a whole.

**Potential overlap:** Importing room impulse responses and automatically choosing resonant modes, particularly in a spatially adaptive reverb or microphone model. VibeStrings also imports body IRs, but body identification is not necessarily the claimed procedure of measuring a room and rendering reverberation. Examine the distinction, including the additional family claims that may address resonating objects or other modes of operation.

**Action:** Separate body/bridge mechanical modelling from room reverberation. Defer the automatic measured-IR-to-parallel-modal-filter synthesis workflow pending review of the entire family, particularly claim 14 of US11049482B1; a static source and the absence of amplitude thresholding alone are not sufficient distinctions. Continue with manually specified physical modal parameters, mechanics-based calculations and permitted validation measurements while that review is pending. A mathematical modal resonator by itself is not equivalent to the complete claimed methods.

### VS-P06 — Yamaha: delay-loop string driving a modal body (found 2026-12-26)

| Field | Observation |
|---|---|
| Inventors | Encai Liu, Masatsugu Okazaki, Eiji Tominaga |
| Assignee | Yamaha Corporation |
| Priority | 2010-12-02 |
| US | [US8530736B2](https://patents.google.com/patent/US8530736B2/en), granted 2013-09-10; indexed active, anticipated expiry 2031-12-02 |
| Other members | JP5605192B2; no EP or FR member listed by Google Patents (2026-12-28) |

**Independent claims 1 (method), 5 (storage medium) and 6 (apparatus)**, read in the granted text on 2026-12-28, carry the same elements:

| Element | In VibeStrings |
|---|---|
| A string and a body with two supports, the vibration going through at least one | Bridge and nut; the bridge moves |
| Excitation from performance information, put in a closed loop with a delay element | `r1`, `l1`, `n2`, `n3` in `dsp/string_kernel.py`; `StringKernel.cpp` |
| An element that changes amplitude or frequency characteristics in the loop | Loss and dispersion filters |
| Force of the string on a support, from the signal of the loop | `force_b = z0 (2 a_in - vb)` |
| Displacement of each mode of the body, or a derivative, in modal coordinates, from an equation of motion under this force | `move_modes`: `q`, `v` |
| Sound calculated from these modes | `radiation`, `velocity_radiation` |

Claim 2 (motion of the support fed back to the loop) also has a counterpart. Claim 3 adds a hammer, claim 4 a convolution, which is not used. **All the elements of the independent claims seem present, in Python and in C++.**

**Territory:** the family listed by Google Patents is this US grant (12th-year fee paid) and JP5605192B2 in Japan, whose claims and status were not read. **No European or French member is listed.** A distribution on the internet still reaches the United States and Japan.

**For validity**, published before the priority of 2010-12-02 and to be compared by a specialist:

- B. Bank and M. Karjalainen, [Passive admittance matrix modeling for guitar synthesis](https://www.dafx.de/paper-archive/2010/DAFx10/BankKarjalainen_DAFx10_P60.pdf), DAFx-10, 6 to 10 September 2010: strings as digital waveguides with loss filters, bridge
  as a sum of second-order modal filters, reflected wave returned to the strings, output taken as the bridge velocity. **The closest found.** Less than three months before the priority, but almost fifteen months before the American filing: see 1.2.
- Older work named in B. Bank's [thesis](https://home.mit.bme.hu/~bank/phd/phd.pdf) (2006, section 2.5.1): Cuzzucoli and Lombardo 1999 (guitar body with three modes), Woodhouse 2004 (modal guitar body). Seen through the thesis only; whether their strings are delay loops was not checked.

**Action:** have these claims, their validity and the territories reviewed by a qualified person before any public distribution. Candidate directions if needed: a body that is not computed in
modal coordinates, or strings that are not delay loops (the fretless and slap basses already use finite differences); neither has been studied for the other instruments.

### VS-P07 — Yamaha: piano dampers and soft pedal (found 2026-12-28)

[US8895831B2](https://patents.google.com/patent/US8895831/en), Eiji Tominaga, a divisional of VS-P02: priority 2009-06-03, granted 2014-11-25, indexed active until 2030-10-07 (reminder of the 12th-year fee mailed on 2026-07-13: check whether it was paid). No member in force is listed outside the United States. Four independent claims, read in the granted text. **None asks for modal
coordinates or a convolution**, so the differences noted for VS-P02 do not help here.

- **Claims 1 and 2 (damper):** from the stroke of the key and of the damper pedal, the resistance of the damper on the string is found by varying the value of its viscous coefficient over time. In the piano, `Damp` events from the key and the pedal move the
  share of the wave that the damper absorbs towards its target, with a time constant of 4 ms. There are differences: key and pedal are only up or down (threshold at 64, no half-pedal), and the absorption is not a viscous coefficient. **Overlap uncertain.**
- **Claims 3 and 4 (soft pedal):** the elasticity of the hammer is varied from the stroke of the pedal. Not used: with `UNA_CORDA` the hammer misses one string of three and its felt does not change.
- **Do not add before a review:** half-pedalling, a damper resistance that follows the travel of the key, or a softer felt with the soft pedal.
- The harpsichord has no damper pedal, which both damper claims require.

### VS-P08 — Yamaha: order of the string and the key noise (claims read 2026-12-28)

[US11961499B2](https://patents.google.com/patent/US11961499B2/en), priority 2018-09-14, indexed active until 2040-04-15; granted members in Germany (DE112018007984B4, 2025-03-20) and Japan (JP7306402B2), whose claims were not read; none listed in France. Independent claims 1, 10 and 11: a key gives two different sound signals; the
decay of the first is controlled apart from that of the second, by the pedal or the release of the key; their timing depends on a physical quantity of the key press that **includes an acceleration**; the first sounds **before** the second when the
acceleration is small and **after** it when it is large.

**Before 2026-12-29:**

- **Offline piano** (`exciters/action_noise.py`, `bottom_delay`): the noise of the key bottom comes 12 ms after the hammer when soft and 3 ms before it when loud, so the order reverses as in the claims, and the dampers act on the strings, not on this noise. The quantity is the
  speed of the hammer, from the MIDI velocity, not an acceleration: **the only difference seen.**
- **Offline harpsichord, registrations with several choirs:** the noise comes 12 ms after the first choir at every speed, and the next choirs later when the key is slow (`STAGGER / speed`: 24 ms at 0.05 m/s,
  4 ms at 0.3 m/s. The noise is before the second choir when slow and after it when fast: the order reverses here too, from the speed of the jack.
- **Play tab and plug-in:** on the piano the delay is never below zero (`max(0, ...)`); on the harpsichord the noise starts with the first choir. The order never reverses: that element is absent.
- **For validity:** the reversal is a measured fact of the piano, published by Askenfelt and Jansson in [1990](https://www.speech.kth.se/music/5_lectures/askenflt/keybott.html).
- **Changed on 2026-12-29:** offline has the timing of the Play tab and of the plug-in (`ActionNoise.bottom_delay`, never below zero; `late=0` for the harpsichord). The noise moved by 3 ms at most on loud piano notes, and by 12 ms on the harpsichord.
  With a real piano it would come first on loud notes: do not put this back without a review.

## 4. Historical patent references — core synthesis

The following patents provide historical background for implementing the classical algorithms independently. Exact statuses below apply only to the named documents, not all family members or later improvements.

| Document | Grant year | Indexed status / screening | Relevance |
|---|---:|---|---|
| [US4984276A](https://patents.google.com/patent/US4984276A/en) | 1991 | Expired — lifetime (2008 date shown) | Foundational travelling-wave/delay-line networks |
| [US5212334A](https://patents.google.com/patent/US5212334A/en) | 1993 | Expired — lifetime | Closed waveguide networks and junctions |
| [US5448010A](https://patents.google.com/patent/US5448010A/en) | 1995 | Expired — lifetime (2012 date shown) | Closed digital waveguide networks; related to foundational Smith filings |
| [US5614686A](https://patents.google.com/patent/US5614686A/en) | 1997 | Expired — fees | Multidimensional digital waveguide networks |
| [US5500486A](https://patents.google.com/patent/US5500486A/en) | 1996 | Expired — lifetime | Filtered delay loops, resonance and physical modelling |
| [US5587548A](https://patents.google.com/patent/US5587548A/en) | 1996 | Expired — lifetime | Related shortened excitation table, commuted-type synthesis |
| [US5466884A](https://patents.google.com/patent/US5466884A/en) | 1995 | Expired — fees | Resonant digital waveguide struck by felt-covered hammer |
| [US5777255A](https://patents.google.com/patent/US5777255A/en) / [EP0811225B1](https://patents.google.com/patent/EP0811225B1/en) | 1998 (US) | US expired — fees; EP individual status not obtained, historical | Efficient synthesis of nonlinear excitation, hammer/resonator interactions |
| [US5512705A](https://patents.google.com/patent/US5512705A/en) | 1996 | Expired — lifetime | Nonlinear plucked/struck string excitation; two delays determine excitation location |
| [US5315058A](https://patents.google.com/patent/US5315058A/en) | 1994 | Historical; individual status unverified | Bowing-effect artificial string source |
| [US5396025A](https://patents.google.com/patent/US5396025A/en) | 1995 | Historical; individual status unverified | String tone controls including friction |
| [US5241129A](https://patents.google.com/patent/US5241129A/en) | 1993 | Historical; individual status unverified | Physical-model tone generator/intonation control |
| [US5854438A](https://patents.google.com/patent/US5854438A/en) / [EP0802520B1](https://patents.google.com/patent/EP0802520B1/fr) | 1998 (US) | Historical; individual official status unverified | Sympathetic resonance via harmonics of excited/free notes |
| [US5744743A](https://patents.google.com/patent/US5744743A/en) | 1998 | Historical; individual status unverified | Digital-piano pedal resonance |
| [US6011213A](https://patents.google.com/patent/US6011213A/en) | 2000 | Historical; individual status unverified | Plucked-string synthesis including transient/longitudinal elements |
| [US6292791B1](https://patents.google.com/patent/US6292791B1/en) | 2001 | Historical; individual status unverified | Neural-network-based plucked-string synthesis; not selected in current project |

**Development recommendation:** Classical bidirectional delay lines, fractional-delay Lagrange interpolation, frequency-dependent loss and dispersion filters, non-linear bow/string and hammer contact, and passive mechanical coupling are reasonable research starting points. Document precise algorithms and verify newer improvement claims before choosing the final implementation. This search has not established a specific active patent covering the general Lagrange interpolation or the basic bow friction model in isolation. That absence of a match is not proof of freedom to operate.

## 5. P2/P3 — Additional patents and adjacent technologies

### 5.1 Synthesis and performance control

| Patent | Indexed status and priority | What to check |
|---|---|---|
| [US8729376B2](https://patents.google.com/patent/US8729376B2/en) | Active; adjusted estimated expiry 2032-07-10. P2 | Claims 1–2 concern processing recorded resonant waveform content by removing below-threshold components before using it as delay-loop excitation. A dynamically calculated physical contact source is the intended baseline, rather than adopting that recorded-waveform method. |
| [US9640160B2](https://patents.google.com/patent/US9640160B2/en), [US10163428B2](https://patents.google.com/patent/US10163428B2/en), [US20150379974A9](https://patents.google.com/patent/US20150379974A9/en) | Smule family, first cited priority 2010. The A9-linked record is indexed expired for fees; each grant/continuation must be separately verified. P3 | Multi-touch gesture capture, visual score cues and synthetic string performance; limited apparent overlap with a normal MIDI keyboard/Tkinter, but relevant if touch violin performance is added. |
| [EP3039671B1](https://patents.google.com/patent/EP3039671B1/en), [US20160210950A1](https://patents.google.com/patent/US20160210950A1/en), [WO2015028793A1](https://patents.google.com/patent/WO2015028793A1/en) | EP indexed not in force; US grant/status unverified. P3 | Finger gestures on a touch-sensitive keyboard mapped to musical effects including articulations. VibeStrings currently uses conventional MIDI controls, not this hardware interface. |
| [US7518057B2](https://patents.google.com/patent/US7518057B2/en), [US7238876](https://patents.google.com/patent/US7238876), [US7345236B2](https://patents.google.com/patent/US7345236B2/en) | First listed grant expired for fees; other statuses unverified. P2/P3 | Automated fingering search; compare search cost, constraints, fretboard mapping and chord/sequence algorithms before choosing a specific technique. |
| [US5010800A](https://patents.google.com/patent/US5010800A/en) | Historical; status unverified. P3 | Electronic switching between fretted/fretless modes. |
| [US7271331B2](https://patents.google.com/patent/US7271331B2/en) | Expired — fees; anticipated term date 2026-01-30. Historical | Expressive portamento via pitch-wheel control. |
| [US7728213B2](https://patents.google.com/patent/US7728213B2/en), [EP2015855A1](https://patents.google.com/patent/EP2015855A1/en) | US expired — lifetime (2025-03-29); EP status unverified. P3 | Dynamic synthesizer note assignment. |

### 5.2 Electric guitar, bass and E-Bow-like excitation

| Patent | Indexed status / screening | What to check |
|---|---|---|
| [US6787690B1](https://patents.google.com/patent/US6787690B1/en), [WO2004008428A2](https://patents.google.com/patent/WO2004008428A2/en) | US expired — lifetime. Historical/P3 | Embedded DSP instrument models, originally Line 6; physical per-string signal input. Related US7279631B2, US7812243B2, US7799986B2, US8692101B2 must be checked separately. |
| [US8648240B2](https://patents.google.com/patent/US8648240B2/en) | Active; adjusted estimated expiry 2032-08-08. P2 | Virtual retuning of string instruments; screen if adding pitch-processing of recorded/physical string inputs. The planned calibration changes simulated tension and delay rather than processing an external guitar recording; claim chart still required if implementation changes. |
| [US9679550B2](https://patents.google.com/patent/US9679550B2/en), [WO2015106203A1](https://patents.google.com/patent/WO2015106203A1/fr) | Status unverified. P3 | Low-inductance physical pickup coil and associated device; software-only virtual pickup model appears less directly related. |
| [US9401134B2](https://patents.google.com/patent/US9401134B2/en) | Status unverified. P3 | Specific physical pickup placement, switching and guitar circuitry; not a general virtual-pickup algorithm. |
| [US5523526A](https://patents.google.com/patent/US5523526A/en) | Historical; status unverified. P3 | Physical string sustainers; relevant background for electromagnetic-style stimulation. |
| [WO1989011717A1](https://patents.google.com/patent/WO1989011717A1/fr) / [CA1318158C](https://patents.google.com/patent/CA1318158C/en) | Historical; status unverified. P3 | Sustain transducers and circuitry. |

The virtual pickup engine should initially calculate the response from simulated string motion and a documented electrical model, not process digitized real-guitar signals. Avoid requiring proprietary pickup geometry or embedded hardware schemes. Use the generic feature name "electromagnetic sustainer" in public documentation unless brand naming rights are checked separately; trademark clearance is outside this patent review.

### 5.3 Acoustics, spatialization and adaptive CPU

| Patent | Indexed status / screening | What to check |
|---|---|---|
| [US5491754A](https://patents.google.com/patent/US5491754A/en) | Historical; status unverified. P3 | Artificial spatialization and digital delays; reference for classical FDN-type work. |
| [US4338581](https://patents.google.com/patent/US4338581) | Historical; status unverified. P3 | Room acoustics simulator. |
| [US5812674A](https://patents.google.com/patent/US5812674A/en) | Historical; status unverified. P3 | Digital simulation of room acoustics. |
| [US12207075B2](https://patents.google.com/patent/US12207075B2/en) | Active; anticipated expiry 2042-07-07. P2/P3 | Granted claim 1 is directed to networked real-time communication and uniform spatial reverberation. A local orchestra plugin is apparently distinct; revisit if networked multi-user performance is added. |
| [US20240259746A1](https://patents.google.com/patent/US20240259746A1/en), [US20240259761A1](https://patents.google.com/patent/US20240259761A1/en), [WO2024151946A1](https://patents.google.com/patent/WO2024151946A1/en) | Recent publications, family/grant/status unverified. P3 | Room-informed binaural rendering, described FDN implementations; VibeStrings has a microphone-based stereo output, not individualized binaural HRTF rendering. |
| [US20220264244A1](https://patents.google.com/patent/US20220264244A1/en), [US20210227344A1](https://patents.google.com/patent/US20210227344A1/en) | Application publications, status and relationship unverified. P3 | Optimized binaural room impulse response methods; assess only if adding this processing. |
| [US20050011341A1](https://patents.google.com/patent/US20050011341A1/en), [EP1654725B1](https://patents.google.com/patent/EP1654725B1/fr) | Wavetable processing-load control; statuses unverified. P3 | Dynamic CPU adaptation of wavetable synthesis. Review if using comparable control logic. |
| [US20220329257A1](https://patents.google.com/patent/US20220329257A1/en) | Linked US grant indexed active; number/claim relevance not yet established. P3 | Rohm audio processing circuit. Search hit on oversampling; not evidence of a patent on general adaptive oversampling. |

No specific blocking patent was established for standard stereo microphone arrangements (ORTF, AB, XY, NOS, Decca Tree, Blumlein, Mid-Side), general thread pools, ordinary MIDI CC1/keyswitch mappings, standard fractional delays or conventional numeric solvers. These are **incomplete search areas**, not cleared technologies. A specific implementation can still be claimed.

## 6. Implementation decision register

Use this table during technical design and code review.

| Feature / source module | Initial engineering choice | Patent action |
|---|---|---|
| dsp/string | Bidirectional waveguide, explicit time-domain state, fractional delay and passive loss | Use historical references; search specific dispersion, torsion and delay-control methods |
| exciters/bow | Physical stick-slip and independently documented contact law | Verify exact non-linear solver/contact model, including extensions for torsion or hair elasticity |
| exciters/pluck | Time-domain compliant contact with finger/pick | Review source method and prior art, especially longitudinal excitation |
| exciters/hammer | Nonlinear compression of felt with dynamic contact | Review VS-P01 and VS-P02 when integrating full keyboard/body behaviour |
| body | Physical modal body with mechanical bridge exchange | VS-P01, VS-P02, VS-P05 claim charts |
| instruments/resonance | Local physical coupling through the body | VS-P03: review actual matrix and reinjection formulas |
| identification | Fit authorized measured instrument responses to body modes | VS-P05: review exact estimation and selection procedure |
| electric pickups | Virtual readout from physical state, raw electric output | Review electronics, virtual tuning and newer family claims if extending |
| ensemble | Independent instrument states, correlation and divisi | Search dynamic fingering, allocation and humanization implementation; see 6.16; no specific ensemble family cleared |
| acoustics | Shared classical late FDN, distinct early paths if compatible | Obtain VibeReverb source; VS-P04 and VS-P05 are mandatory review items |
| quality | Fixed Eco/Normal/High/Ultra presets and bounded adaptive load | Search chosen oversampling switching and state migration scheme |
| MIDI | Normal single-device MIDI, no MPE/aftertouch | Check selected non-standard gesture/control algorithms |
| portability | Python reference then C++/iPlug2 | License and third-party dependency review separate from patents |

### 6.1 Bridge of the violin family (2026-12-25)

- **Method:** a two-part bridge (rocking and bouncing springs) is added to the body modes by a symmetric eigenvalue
  problem solved once, before rendering. The run-time structure stays a string waveguide on a passive modal load.
- **Origin:** Reinicke's and Woodhouse's published bridge models; textbook component mode coupling.
- **Search:** two web searches for granted patents on simulated bridge vibration, bridge mass or stiffness as synthesis
  parameters and coupled bridge/body modes. Nothing specific to this method was found; the results concern real
  instruments and pickups. This is a screening, not an exhaustive search. VS-P02 (Yamaha) remains open for the body as a whole;
  this change does not add string modal coordinates or a radiation convolution.

### 6.2 Bodies set on published measurements (2026-12-25)

- **Method:** typed tables of low modes (frequency, Q, peak mobility), taken from medians and averages over
  published measurements of real instruments, then plate modes from a formula. The guitar plate carries its bridge
  as a mass, by the same symmetric eigenvalue problem as in 6.1.
- **Not done, on purpose (VS-P05):** no impulse response is converted into a bank of modal filters, by the
  program or by its tools. The measurements are used to choose constants by hand and to check band averages.
- **Origin:** modal testing of instruments (Jansson, Bissinger, Woodhouse); mass-loaded plate, textbook mechanics.
- **Search:** one web search for patents on body modes from measured bridge admittance in string synthesis;
  a screening, not an exhaustive search. VS-P02 and VS-P05 remain open for the body as a whole.

### 6.3 Hammer and piano (2026-12-26)

- **Method:** a free mass with a power-law felt, solved with one to three waveguide strings at the same sample; separate
  detuned strings; plate modes for the soundboard; dampers as a loss in the loop. Same run-time structure as the other
  instruments: time-domain strings on a passive modal load.
- **Not done, on purpose (VS-P01):** no frequency or decay of the partials of the coupled piano is computed in advance to synthesise the sound.
  Sympathetic resonance comes from the motion of the bridge, not from a sum of loops minus their own signal (VS-P03).
- **Origin:** felt law and data of Chaigne, Askenfelt, Chabassier and Joly; soundboard data of Ege and Boutillon; unisons of Weinreich.
- **Search:** three web searches on hammer, unison and soundboard synthesis; a screening, not an exhaustive search.
  - US8530736B2 (Yamaha) concerns the whole engine: see VS-P06. **Open.**
  - US9293126B2 (Viscount, priority 2012): hammer, primary and longitudinal, secondary and duplex resonator modules built from filter
    banks, with a soundboard module. Indexed as expired for fees; its EP member (EP2826034) was not checked. No such modules here.
  - US5466884A (waveguide struck by a felt hammer) is listed as expired in section 4.
  - VS-P01 and VS-P02 remain open: a piano is what they aim at. VS-P02's dependent claims name hammers, dampers and soft pedals.

### 6.4 Two rates and strings at rest (2026-12-26)

- **Origin:** own derivation. A velocity held over two steps, and the mean of the two forces, are adjoint operations, so the
  power is the same on both sides. Not computing a part of the model that is still is ordinary programming.
- **Searched** (web, three queries: strings at different sampling rates on one bridge; skipping damped strings; sampling rate by pitch
  in delay loops): US9293126B2 (soundboard and hammer strings; its text names no rate per string), US5777255, US5241129, US5519167, USRE41757 and
  US5981860 came up. Only the claims of the first were consulted, through a summary, and no legal status was checked. No claim on these two techniques was seen.
- **Fixed choices, on purpose:** the rate of a string is set by its key before the sound starts. Nothing switches the sample rate while playing (see
  "Adaptive quality" in section 9.8).
- This does not change VS-P06, which remains open. A screening, not an exhaustive search.

### 6.5 Electric instruments (2026-12-26)

- **Origin:** flux law published by Novak et al. (DAFx 2018), textbook RLC circuit, bending modes published by Fleischer. The place of the
  pickup is read on the simulated string; no signal of a real instrument is used or processed.
- **Searched** (web, two queries on simulated pickups and pickup position): the US7279631B2 and US7812243B2 family (Line 6, modelling fed by the strings of
  a real instrument) came up, listed as expired by Google Patents (the second on 2024-03-06). US7799986B2 and DE10392940B4 of the same family
  could not be opened, so their status and claims are **not checked**. The other results are physical pickups. No claim on a pickup
  read from a simulated string was seen; the claims of the family were not read.
- This does not change VS-P06, which describes a delay-loop string driving a body: the neck uses the same modal body. A screening, not an exhaustive search.

### 6.6 Waves along piano strings and noise of the keys (2026-12-26)

- **Origin:** stretch of a vibrating string (Bank and Sujbert, 2004 and 2005; textbook equation) in a waveguide of travelling longitudinal waves, own
  discretisation. Noise: damped modes with random frequencies, set on levels per band. No recording is played, and no impulse response is converted into modes (VS-P05).
- **Not done, on purpose (VS-P02):** the longitudinal motion is not computed in modal coordinates.
- **Searched** (web, four queries on longitudinal waves and on key and action noise in synthesis):
  - US11893968B2 (Casio, priority 2020-03-17, indexed active to 2042): a sampled stroke sound combined with string loops, from its description. Claims 1, 7 and 9, read on Justia on 2026-12-28, need window-multiplied
    waveform data, string sound data made from it, and stroke sound data without the partials. Here nothing is recorded: element absent.
  - US8729376B2 (excitation of a loop from a recorded waveform), US11138961B2 (three stored signals shifted in pitch differently): claims seen through a summary, both on stored sounds. US7642445B2 (Kawai) is indexed as expired for fees.
  - US10978031B2 and US7429699B2 could not be opened: **not checked**.
  - VS-P01, VS-P02 (its text names longitudinal vibration) and VS-P06 remain open. A screening, not an exhaustive search.

**Evening of the soundboard (2026-12-28).** `tools/voice_piano.py` solves a regularised least-squares problem (textbook) for the radiation of each mode, so that levels per key and frequency follow smooth
curves set on levels of recorded notes. The strings, the hammers and the coupling are still computed in time; no partial is computed or stored in advance for synthesis (VS-P01) and no recording becomes modes (VS-P05).
Searched (web, two queries on fitted radiation of soundboard modes and on levels from key to key): US8729376, US9293126, US7915515 and US8115092 came back, all listed above; no claim on such a fit was seen.
VS-P01, VS-P02 and VS-P06 remain open. A screening, not an exhaustive search.

### 6.7 Electromagnetic sustainer (2026-12-26)

- **Origin:** principle of US4075921 (Heet, two coils and an amplifier, reversed current for harmonics), indexed as expired; own discretisation on the lines of the string.
- **Searched** (web, two queries on simulated sustainers and on simulated feedback): US4941388 (sustainer with coils balanced against direct coupling), indexed as expired. US7572972B2 (Softube, feedback through an amplifier, a room and a string emulator),
  indexed as expired for fees; no amplifier or room is in the loop here. Other results are physical devices. No claim on a sustainer acting on a simulated string was seen. A screening, not an exhaustive search.
- The product name of the device is a trademark: code and documentation say "electromagnetic sustainer". This does not change VS-P06.

### 6.8 Fingering and articulations (2026-12-26)

- **Origin:** beam search over hand positions, common in published work on automatic fingering; light finger as a lossy junction, moving end as a boundary velocity,
  both textbook waveguide elements; own code.
- **Searched** (web, two queries on simulated articulations and on automatic fingering): US7238876, US7345236 and US7518057 (automated finger finding, priority
  2003, shortest path of hand movement). The first and the last are indexed as expired for fees; the page of the second was not opened. Claims read only in summary. No active patent on simulated
  harmonics, bow position or slurs was seen. A screening, not an exhaustive search. This does not change VS-P06.

### 6.9 Irregular vibrato (2026-12-26)

- **Origin:** random rate and depth for each cycle, with spreads measured on recorded notes (TinySOL and Guitar-TECHS, both CC BY 4.0). No recording is stored or played; own code.
- **Searched** (web, one query on vibrato synthesis with random variation), pages read through a text extraction:
  - US5763807 (priority 1996-09-12): vibrato by a sinusoid plus a weaker second harmonic, which is close to the wave used here. Google Patents lists it as expired for unpaid fees; its 20 years have passed in any case.
  - US6175073: claim 1 is about a loop with a switched nonlinear conversion, not vibrato. Its status was not checked.
- This is one query, not a full search.

### 6.10 String that hits a fingerboard (2026-12-27)

- **Origin:** finite differences of the stiff string (Chaigne and Askenfelt 1994) with a one-sided spring at each point (Bilbao, Torin and Chatziioannou 2015; Issanchou et al. 2018); own code. No modal
  coordinates for the string (VS-P02) and no delay loop (VS-P06) in this part; the neck is still the modal body of the other instruments.
- **Searched** (web, two queries on simulated contact of a string with a fret or fingerboard), pages read through a text extraction:
  - US5229536 and EP0459393 (Yamaha, priority 1990): loops excited by the reaction force of a hammer or pick. Indexed as expired.
  - US8874243 (Harmonix, indexed as active): game controller and scoring; no string contact seen, claims not in the text that was read.
  - US8530736 (VS-P06): no contact with a neck or fret in the part of the description that was read; claims not in it.
- No claim on a simulated string hitting a fingerboard was seen. A screening, not an exhaustive search. VS-P02 and VS-P06 remain open for the engine.

### 6.11 Slap bass (2026-12-27)

- **Origin:** Rank and Kubin, ICASSP 1997 (slap bass by physical model, published); free mass against a string as in Chaigne and Askenfelt 1994; frets as in Issanchou et al. 2018. No
  recording is played or triggered, and there is no delay loop in this part.
- **Searched:**
  - US8912422 (electronic stringed instrument, priority 2013): detects on a real instrument that a string touches several frets, and triggers a slap sound. Not used here: nothing is
    detected on an instrument and no sound is triggered.
  - US8729376 (Yamaha, priority 2011-03-24, listed active until 2032-07-10): a loop excited by a recording from which resonances were removed. Not used here: no recording excites the string.
- No claim on a simulated thumb or on simulated frets was seen. A screening, not an exhaustive search; claims were read in summary. VS-P02 and VS-P06 remain open for the engine.

### 6.12 Harpsichord (2026-12-27)

- **Origin:** the plucked string and the plate soundboard of the engine, with published dimensions (Di Veroli; Pate et al. 2017; Fletcher and Beebe) and the
  published model of Valimaki et al. (2004) as a guide. Levels and decays are set on tables of partials of recorded notes (CC0); no recording is played, and no impulse
  response is converted into modes (VS-P05).
- **Searched** (web, queries on harpsichord synthesis, jacks and plectra, two signals per key):
  - US11961499B2 (Yamaha, priority 2018-09-14, indexed active to 2040-04-15): a keyboard instrument that makes two sound signals with different decays, from its
    description. **Claims read on 2026-12-28: see VS-P08**, for the piano first and for the second choir of the harpsichord offline.
  - JP6149354B2 (priority 2012, indexed active): key switches and a delay before each sound. Claims seen only in summary, about organ feet that follow each other; the harpsichord is in the description. **To be read** before a
    distribution in Japan: here the choirs of a key also start one after the other, from the height of their plectra and the speed of the jack.
  - US4418601A (string snubbing, 1983) is expired. JPH0363079 and US5003859 came up and were not read.
- **Release of the keys (added 2026-12-27):** the quill that passes back over the string is the pluck of the engine with a small force, and the damper is a resistance on the string; no
  recorded release sound is played (that is the method of Valimaki et al. 2004). A web query on harpsichord releases returned US11094307, whose text could not be read: **open**.
- No claim on a simulated jack or plectrum was seen. A screening, not an exhaustive search, and not a legal opinion. VS-P01, VS-P02 and VS-P06 remain open for the engine.

### 6.13 Live playing (2026-12-27)

- **Origin:** the engine as it is, computed block by block. Filters of each stop are prepared before the sound starts, as the offline renders already did for a known score;
  no sound, partial or impulse response is computed in advance and stored. Published basis: MIDI 1.0 controllers, digital waveguides with a changing delay (Smith), modal damping by perturbation.
- **Searched** (web, queries on keyswitches, live string models, sympathetic strings, software synthesizers under load):
  - US6867359 (Yamaha, priority 2003-02-28): keys outside the played range choose a style of playing, which is what the silent keys do. Indexed as expired for unpaid fees; its
    ordinary term would have ended in 2024.
  - EP0775996B1 (Yamaha, 1990s): software tone generation in small time slices. Indexed as expired. The rest of this family (EP0752697, EP1011090, EP1011091, US6040516,
    US5596159, US5808221) dates from the same years and came up in the results only: not read.
  - US5468906 (priority 1993): sympathetic strings added after a synthesis model. Indexed as expired in 2013. Not used: here the strings share a soundboard.
  - US8937237 (priority 2012-03-06): touch zones on a screen, tied to chords, that start recorded sounds. Not used: the keyboard on the screen is an ordinary piano keyboard and nothing is
    recorded. US9224378 and US8940992, on the same subject, were not read. **To be read** before any touch interface with chords or strings.
- Not used: MPE, touch strips, chords made from one key, pitch correction, change of the sound quality through stored partials.
- **VS-P01 stays open** and matters more here than offline: US7915515 is about a real-time piano or harpsichord whose partials are computed beforehand. Here the strings are waveguides computed as they
  sound, and only filter coefficients are prepared; the claims still have to be compared by a professional. VS-P02 and VS-P06 remain open for the engine.
- A screening, not an exhaustive search, and not a legal opinion. Claims were read in summary; "expired" is the estimate of Google Patents.

### 6.14 Vibrato of open strings (2026-12-27)

- **Origin:** a gesture of violinists, described by Demoucron and Weisser (2012) and by Ge and Zhang (2024): a finger vibrates at the octave on the next string. The model only moves that finger; the coupling at
  the bridge is the one already there. Own code.
- **Searched** (web, two queries on open-string vibrato in bowed-string models and electronic instruments): only mechanical vibrato devices for guitars (such as US7718873) and sympathetic strings
  (US10733965, US10891925), read by their titles. No patent on this gesture was seen. This is not a full search, and does not change VS-P06.

### 6.15 Grip of loud bowed notes (2026-12-28)

- **Origin:** an ordinary accent of string players: more bow force at the start of the stroke, then released. Here only the force and speed curves of the simulated bow change with the MIDI velocity; the friction model is the one already there. Own code.
- **Searched** (web, one query on bow force, velocity and attack in physical models of bowed strings): US5179242, US5290966, US5396025, US5167179, US5403970 and EP0440174, on controllers and sound sources for
  electronic string instruments. Seen by their titles only, not read; their numbers place them in the early 1990s, so their ordinary terms should be over, which was not checked in a register. This is not a full search, and does not change VS-P06.

### 6.16 Ensembles (2026-12-28)

- **Origin:** independent simulations with small random differences, first-order random processes, desks and divisi by rank as string sections do; own code. Offline, from a known score.
- **Searched** (web, two queries on ensemble synthesis with several virtual performers and on divisi or note allocation):
  - US7728213 and US7109406 (Stone; the first filed 2006-04-25 as a continuation in part of an application of 2003-10-10): notes shared among a fixed number of players, a sampled
    orchestra. Claims 1 and 16 of the first were read only in summary: in real time, all the simultaneous notes are examined, and an iterative process gives each note its channels, then
    passes the channels left over to the next turn. Google Patents gives the first as expired on 2025-03-29. Claims 1 and 16 read on
    Justia on 2026-12-28: they need this live iterative process. US7109406: tables that allot channels to notes; status not checked. Here there is no live allocation, no channel and no sample: ranks take lines in turn, over a whole passage of a
    known score. **A live divisi** would still need the status of US7109406 (filed 2003-10-10) in a register.
  - US9418641 (Swap Divisi, provisional 2013-07-26): sampled groups swapped as notes are added, with volume compensation. Google Patents lists it as expired for fees; claims not read. Not used: no samples, no groups.
  - US4205580 (ensemble effect, chorus) dates from 1980. Not used.
- No claim on independent physical models of the players of a section was seen. A screening, not an exhaustive search, and not a legal opinion. VS-P02 and VS-P06 remain open for the engine.

### 6.17 Room and microphones (2026-12-28)

- **Origin:** VibeReverb (same author) for the arrays and the coherence of two microphones in a diffuse field (Cook et al. 1955); image sources (Allen and Berry 1979); recording practice for ORTF, NOS, Decca tree and spots;
  Blumlein 1931. Virtual microphones in a simulated room were published by Braasch, Peters and Valente (2008). The mix of the diffuse field for several microphones is own code, from textbook statistics.
- **Searched** (web, three queries on virtual microphones in a simulated room, virtual orchestra seating, and spot microphones):
  - **US7702116** (Stone and Davis, "Microphone bleed simulator", priority 2005-08-22): indexed as active, reinstated, until 2029-02-18. **Granted claims read on 2026-12-28.** There is one independent claim,
    narrower than the application: spot microphone processors, each with a low-pass filter, a delay and an attenuator **in series**; **and** a reverb; **and** room microphone processors fed by it, each with the same three elements; **and** a multiplexer that
    sums subsets of them. Here the path from a player to a microphone is a delay and a gain given by the geometry, without any low-pass filter; only reflections are filtered, on the sum of all the players. **Element absent**, so spot microphones as they are
    look possible in the plug-in too. Still do not add a low-pass filter (air loss, distance) on the direct path to a spot. The interpolation of the delay between two samples is not meant as a filter, but a specialist should know of it.
  - US6188769 (Creative, priority 1998-11-13): one reverberation block shared by several sources. Indexed as expired.
  - US20030152237 / WO0188901 (Nielsen, TC Electronic, priority 2000-05-18): a room simulated through components with different directivities, then combined. Status not checked; its ordinary term of 20 years from the 2001 filing
    ended in 2021.
  - US12267668 (Yamaha, priority 2021-03-19): reflections played by loudspeakers around a listener, moved to where a loudspeaker can render them. Not used: there is no loudspeaker model.
- No claim on the usual stereo arrays in a simulation was seen. A screening, not an exhaustive search, and not a legal opinion. VS-P04 stays as it is: the late network has no wall junctions.

### 6.18 Tuning by ear, treble hammers, single precision (2026-12-28)

- **Origin:** a musician who listens and corrects; own code. Each note of the simulated instrument is rendered beforehand, its pitch measured, and the offset of the finger kept in a table. The felt law `K d^p` of the hammers is the one
  already there (Chabassier, Chaigne and Joly); only its numbers changed, set on levels of partials of recorded notes. Floats for the modes of the body are ordinary arithmetic.
- **Searched** (web, two queries: automatic tuning of physical models by measuring their own notes; velocity and felt in hammer models):
  - **US5461189** ("Waveguide electronic musical instrument employing pre-performance tuning"), the closest by its title to the tuning made here. Seen by its title only; its number places it in 1995, so its ordinary term
    should be over, which was not checked in a register.
  - US5466884 (string struck by a felt hammer, digital waveguide) and US5777255 (nonlinear excitations): 1995 and 1998 by their numbers. Seen by their titles only, terms not checked. Nothing of their commuted excitation is used.
  - JP2991037 and KR0142008 (pitch adjustment of a synthesis device): titles only.
- **Tempo words and marks** (one web query, titles only): a list of usual words looked up in the text, no learning and no image recognition. The query gave US7105733 (above), score scrolling (EP2919228, EP3117427) and score displays
  (US7649134, US8445766); claims not read. This adds nothing to the question of the tempo map in US11922911, which stays open.
- A screening, not an exhaustive search, and not a legal opinion. VS-P06 remains open for the engine.

### 6.19 Ensembles, room and sustainer in the plug-in (2026-12-28)

- **Ensembles.** The musicians of 6.16, in real time. Every player plays every note that arrives; the only thing that depends on the player is a delay, small differences of the instrument and of the gestures. **No note is assigned
  to a player or a channel**, which is what the claims of US7728213, read in summary, are about. It is indexed as expired since 2025-03-29 (6.16). When the computer is too slow, whole players stop; this looks at the load, never at the notes.
- **Room.** The method of 6.17, written again in C++, with the late network of VibeReverb read before its matrix. The direct path stays a delay and a gain, without a filter. Spot microphones were left out because the granted claims
  of US7702116 had not been read; they have been since (6.17). A new scene is a cross-fade of the inputs of two rooms, which is ordinary practice.
- **Sustainer.** The coils and the saturated amplifier of the offline model, on one string at a time. The new part eases the force as the motion of the string comes near a level: an ordinary automatic gain control. The harmonics
  come from the sign and the place of the coil.
  - US7572972 (simulation of acoustic feedback) is indexed as expired for fees. Its independent claims, read on Justia on 2026-12-28, need an amplifier and loudspeaker, a room and a string in the loop. Here nothing goes through air or a loudspeaker: the model is the electromagnet held over a string.
- A screening, not an exhaustive search, and not a legal opinion. VS-P06 remains open for the engine.

### 6.20 Round robin (2026-12-28)

- **Origin:** small random changes of the gesture at each note, as any player makes; own code, ordinary random numbers. No sample is chosen or alternated.
- **Searched** (web, two queries on random variation of repeated notes, in physical models and in samplers):
  - US4148239 (randomness in tone elements): Google Patents gives it as expired, lifetime. Claims not read.
  - US7342166 (randomized variation of musical data, priority 1998-01-28): given as expired for fees, term ended in January 2019 at the latest. Claims not read.
  - US5521325 (random modulation of a waveform signal) and US5225619 (random reading of waveform segments): titles only; their numbers place them before 1997, so their ordinary terms should be over, which was not checked.
- A screening, not an exhaustive search, and not a legal opinion. VS-P06 remains open for the engine.

### 6.21 Playing a MusicXML score (2026-12-28)

- **Origin:** a published file format, usual music theory (what a slur or a dynamic means) and the idea of the KTH performance rules (Friberg, Bresin, Sundberg, 2006), with our own values. Own code, no recording.
- **Open: US11922911** (Staffpad Ltd, "Method and system for performing musical score", priority 2022-12-02). Google Patents gives it as **active, until 2042-12-02**, which it calls an assumption. Claim 1 read word for word on Google Patents on 2026-12-28, the others in a list made from the USPTO file. Claims 1 (method) and 14 (system):
  score maps made from the score, each for one characteristic (note position, dynamics, tempo, harmony, layout, articulation), processed into playback maps, with a ledger of values of the overall intensity of the dynamics.
  - The words are broad. `interpret.loudness` turns dynamics into a line of levels and `interpret.tempo` tempo marks into a table of times, **which may be read as such maps: overlap uncertain**.
  - Score programs published before the priority date do comparable things: MuseScore 2.0.3 and 3.2.3 have a list of velocities filled from dynamics and hairpins (`libmscore/velo.h`,
    [Debian sources](https://sources.debian.org/src/musescore/2.0.3+dfsg1-2/libmscore/velo.h), found by title, code not studied). This bears on validity and scope, for a specialist to judge.
  - Neither claim asks for sound: the maps alone are enough. The difference to argue is that there is no map per characteristic turned into a playback map: `interpret` reads the signs and writes notes directly. **Uncertain.**
  - The international application WO2024115897 is listed as "PCT designated stage expired"; the family listed by Google Patents has no European or French member (2026-12-28).
  - The official register must be read **before any public distribution**.
- **Expired according to Google Patents:** US7105733 and US7439441 ("Musical notation system", priority 2002-06-11). US7589271, same family: page not read.
- **Not used:** US6911591 (rendition style found from the lengths and gaps of the notes), seen in summary, dates not seen. Here the score states the articulations.
- **Pedals** (one web query, 2026-12-29, on pedal data made from a score): signs are read as up or down, and "con pedale" follows plain rules on the notes written. The query gave US12437737 (performance analysis) and US6703549 (generation of performance data), seen by their
  titles only, claims **not read**. No half pedal, for VS-P07.
- **Humanization of a score:** the independent, bounded random deviations of the ensembles (6.16) applied to one staff, drawn from a seed. Since 2026-12-31 the staff also has the habits and the instrument of such a musician, and so has a track of the plug-in (6.19): the same method, for one player. No new search was made: US7342166 (randomized variation of musical data), seen for 6.20, is given as expired.
- **Col legno and mute** (one web query): the struck string, the bow and the mass on the bridge are those of the engine, with other values. The query gave US5359146 (smoothly varying parameters, priority 1991-02-19: expired according to Google Patents)
  and US4449438 and US4667560, which are mutes to put on an instrument, not sound synthesis; claims not read. Nothing on synthesis of either was seen.
  The mute of the plug-in (2026-12-29) is the same body, chosen by a setting; no new search was made for it.
- A screening, not an exhaustive search, and not a legal opinion. VS-P06 remains open for the engine.
- **Release of the harpsichord** (2026-12-29, one query): other values for the noises that were already there, no new method. Live, their fade is now the one of the renderings (half a cosine, as the sum of three
  damped modes: trigonometry), without a new search. The query gave US4418601 (string snub effect: the envelope and harmonics change
  when the key is let go), given as expired by Google Patents, and US7754957, US8785759 and US6765142, seen by their titles only.

### 6.22 Bow friction and legato from MIDI (2026-12-28)

- **Thermal friction, hair and torsion of the bow** (one query): only academic work came back, such as Smith and Woodhouse's thermal model and the finite-width bow of ICMC 2014. No patent on a simulated thermal friction was seen.
- **Arco legato and arco sustain** (one query; overlapping keys share a bow, separate keys turn it): US4332183 (automatic legato keying) and US6316710 (expressive phrasing), old by their numbers and seen by their titles only.
  EP3288021A1 (retrigger from a presumed legato or staccato) could not be opened: **not checked**.
- US8391504 (reverberation with dispersive delays), named in DECISIONS.md, could not be opened either: **not checked**.
- A screening, not an exhaustive search, and not a legal opinion.

### 6.23 Vibration of the piano strings along the board (2026-12-28)

- **Method:** the first string of each piano key gets a second waveguide axis, already used by the plucked and bowed strings. Its bridge end is rigid, and a share of its force is added to the force on the soundboard. Loss factors and mistuning of the strings are only other values.
- **Origin:** G. Weinreich, Coupled piano strings, JASA 1977, and [The coupled motion of piano strings](https://www.speech.kth.se/music/5_lectures/weinreic/motion.html): two polarizations with different decays. Two coupled polarizations in waveguides: J. O. Smith, [Coupled horizontal and vertical waves](https://ccrma.stanford.edu/~jos/pasp04/Coupled_Horizontal_Vertical_Waves.html).
- **Searched** (web, two queries on polarization, horizontal vibration and two-stage decay in piano synthesis): only patents already listed here came up, and US5286915 (hammer simulation, 1994 by its number; status not checked). US9293126B2 (section 6.3) names double decay in its text and gets it by changing the decay time of a resonator; its claim 1,
  read through a summary, needs note modules per hammer with speed detectors. No claim on two polarizations was seen. A screening, not an exhaustive search.
- VS-P01, VS-P02 and VS-P06 remain open: this changes nothing in how the strings and the board are coupled for them. No frequency or decay of a partial is computed in advance.

### 6.24 Slurs of the bowed instruments (2026-12-31)

- **Method:** at a slurred note the simulated finger moves in 10 to 22 ms, the bow gives up some speed and force for 50 ms, a soft resistance lies on the string for 12 ms, and the vibrato goes on with part of its depth. Each value varies from one slur to the next.
- **Origin:** ordinary technique of the instruments, applied to the gestures of the existing string simulation. D. Jaffe and J. O. Smith, [Performance expression in commuted waveguide synthesis of bowed strings](https://ccrma.stanford.edu/%7ejos/pdf/JaffeSmith95.pdf), 1995, came up in the search. The values come from our own measurements of a recording, see ALGORITHMS.md, "Slurs".
- **Searched** (web, three queries on legato, slur, vibrato and pitch transition in bowed string synthesis):
  - [US7271331B2](https://patents.google.com/patent/US7271331B2/en) (expressive portamento, filed in 2006): "Expired - Fee Related" on Google Patents. Its claim 1 shapes a portamento from the pitch wheel, which is not used here.
  - US5216189 (slur effect), US5781461 (legato with a multitap delay line and a cross-fade), US5315058 (bowed string sound source) and US5286916 (excitation of a closed loop): from the 1990s by their numbers, seen by their titles only.
- A screening, not an exhaustive search, and not a legal opinion.

## 7. Required pre-implementation/pre-release workflow

For each P1 feature:

1. Record the exact algorithm including formulas, signal paths, diagrams and intended units; identify the source publication and version.
2. Build the family tree: national grants, continuations, divisionals and relevant related patents. Do not count publications as distinct inventions without checking family relationships.
3. Check current status in official registers for the target countries (US maintenance, FR national register, EP validation/unitary effect and any additional territories).
4. Read granted claims including post-grant amendments. Map each mandatory element to the proposed code/data flow. If an element seems absent, document why; consider equivalents with qualified counsel.
5. Where material overlap remains, obtain a patent professional's advice, choose an independently reviewed alternative, defer the feature or obtain compatible authorization.
6. Re-run the analysis after architecture changes and before public distribution. Record date, sources and claim text reference, not unsupported assurances.
7. Perform separate copyright, data rights, trademark and GPL compatibility review.

### Claim-chart template

| Field | Value |
|---|---|
| Patent and jurisdiction | |
| Granted claim number/version | |
| Official register URL and date | |
| Confirmed status / estimated end date | |
| Required claim element | |
| Code module and operation | |
| Present / absent / uncertain | |
| Evidence and reasoning | |
| Possible equivalent feature | |
| Decision (review/defer/alternative/license) | |
| Reviewer and date | |

### Search backlog

- Search CPC/IPC classes G10H (electronic musical instruments), relevant G10H7/00 and G10H7/08–10 subclasses, G10K15 (acoustic processing), H04S (spatial audio), and relevant G06F signal processing classes, including claims and family citations.
- Expand search in French, English, German and Japanese for physical-model string, bridge scattering, violin bow friction, nonlinear solvers, string torsion, and sympathetic vibration; search Japanese patents on Yamaha, Roland, Kawai, Casio and Korg.
- Verify related Modartt and Yamaha applications and patent families.
- Search exact candidate algorithms for mode extraction/calibration from instrument IRs (e.g. chosen system identification procedure), adaptive oversampling, energy passivity and fractional delay switching.
- Search fingering, automatic bow gestures, intelligent instrument allocation, divisi, correlated humanization and ensemble intonation.
- Obtain and audit the current VibeReverb source: identify FDN vs SDN, network topology, early reflection algorithm, absorption, geometry, receiver/source paths, and any pre-existing license constraints.
- Investigate all relevant new filings, citations and unpublished-application limitations immediately before release.

## 8. Go/no-go checklist

- [ ] Official register evidence obtained for VS-P01 through VS-P08 in intended territories (Google Patents gives EP3800630 as in force in France, and US8895831 as unpaid on 2026-07-13; neither confirmed in the register).
- [ ] Modartt US adjusted expiry and EP/FR status verified; no inference from the FR result alone.
- [x] Yamaha modal mechanical coupling and Casio resonance claims compared with the actual engine (2026-12-28, section 1.1): **overlap found, opinion of a specialist needed**; earlier publications found for both (section 1.2).
- [ ] Modal IR fitting workflow and any related active US families reviewed.
- [ ] VibeReverb code acquired and SDN/FDN topology checked against grants.
- [ ] Historical and newer improvement patents distinguished.
- [ ] Exact algorithms for each module documented and specific patent search completed.
- [ ] Copyright/license compatibility verified separately.
- [ ] Qualified patent advice obtained when uncertainty is material.
- [ ] Candidate alternatives in Section 9 documented and tested against the actual code.
- [ ] Automatic measured-IR modal synthesis disabled/deferred until the scope of US11049482B1 claim 14 and related claims has been reviewed.
- [ ] Final release review dated and recorded.

## 9. Alternative engineering architectures and design-around candidates

**Purpose:** preserve the functional requirements of VibeStrings while investigating materially different technical architectures from the claim combinations identified in Sections 3–5. No patent is declared safe or inapplicable solely because an alternative is suggested here. These are engineering hypotheses requiring claim-level and territorial analysis. Moving a computation between Python/C++, splitting it across modules or modifying names does not make an otherwise equivalent mechanism distinct.

### 9.1 Recommended reference architecture

Candidate design for the initial prototype:

```mermaid
flowchart TD
    A[Physical bow / pluck / hammer contact] <--> S[Time-domain bidirectional string waveguides]
    S <--> J[Passive mechanical bridge junction]
    J <--> B[Reduced mechanical body modes]
    J <--> S2[Other physical strings]
    B --> R[Physical body radiation readout]
    S --> E[Virtual electrical pickups]
    R --> P[Independent musicians and spatial scene]
    E --> P
    P --> D[Direct and early acoustic paths]
    P --> F[Shared classical late FDN]
    D --> M[Virtual microphones / stereo mixing]
    F --> M
```

- The main musical state is stored in propagating waves and physical contact states, not in a table of precomputed complete-note partials.
- Resonators implement a mechanical body and exchange forces and velocities with the string termination, rather than producing an unrelated post-processing resonance effect.
- Sympathetic excitation follows local physical connections and body dynamics. Maintain explicit mechanical definitions and do not assume that a mathematical re-expression of the Casio feedback algorithm is a distinct mechanism.
- For electric instruments, the pickup reads simulated string motion and a separately documented electrical circuit.
- The room uses direct and early paths plus a shared late reverberation network if the inspected VibeReverb implementation supports them.
- Modal structure is initially prepared from manually specified mechanical properties, geometry-based calculations and/or independently measured mechanical parameters. The exact estimation workflow and the use of measured acoustic impulse responses are separate decisions.

The diagram is a functional proposal. An implementable design must specify normalized wave variables, port impedances, signs, energy accounting, coefficient updates and synchronization. It does not replace a granted-claim chart.

### 9.2 ALT-01 — Modartt: retain dynamic waveguides for piano and harpsichord

**Affected patent:** VS-P01, primarily [US7915515B2, claim 1](https://patents.google.com/patent/US7915515B2/en).

**Candidate:** use real-time propagation through the actual simulated string, including stiffness, fractional delays, loss filters, multiple strings per note, hammer/plectrum contact, damper action and exchange of energy with the mechanical soundboard.

- Compute only physical parameters and component coefficients in preparation, such as waveguide delays, local filter coefficients, nodal impedances and the soundboard dynamics.
- Preserve the evolving wave state across note releases, repeated excitation and damper transitions.
- Avoid introducing an optimization that renders the entire keyboard instrument by summing precomputed damped sinusoidal partials obtained from both string and soundboard physical properties until the claim is reviewed. Precomputation by itself is not the distinguishing element; its outputs and subsequent synthesis matter.
- Model piano unisons as distinct strings, with slight detuning and mechanical exchange; do not generate detuned replicas as the only physical simulation.

**Technical alternative if waveguide dispersion proves inadequate:** an energy-stable finite-difference model for the required string or high-frequency corrections, provided the actual equations and patent landscape are reviewed. Such a model may cost substantially more than digital waveguides; prioritize the latter for realtime orchestral use.

**Research:** Bensa, Bilbao, Kronland-Martinet and Smith, [The simulation of piano string vibration: from physical models to finite difference schemes and digital waveguides](https://pubmed.ncbi.nlm.nih.gov/12942987/) (2003), is a concrete public reference for stiff, lossy strings and the connection between waveguides and discretized physical equations.

**Acceptance evidence:** show string internal state persisting over hammer rebound, repeated notes, selective dampers and una corda. Trace where each coefficient originates and how output is generated. Compare pitch and decay with measurement targets. Review the US claim as a combination, including relevant dependent claims, and separately verify any live national family members.

**Status:** recommended engineering baseline; P1 review open.

### 9.3 ALT-02 — Yamaha: mechanical admittance at the bridge

**Affected patent:** VS-P02, [US8115092B2, claim 1](https://patents.google.com/patent/US8115092B2/en), and European/other family members.

**Candidate:** couple travelling waves to a physically defined passive mechanical load. A useful scalar starting model is the ratio of port velocity to applied force:

- Mechanical admittance: Y(s) = velocity(s) / force(s).
- Mechanical impedance: Z(s) = force(s) / velocity(s).
- A damped single-degree-of-freedom mass/spring/damper load has velocity admittance Y(s) = s / (m s² + r s + k), with positive mass m, nonnegative damping r and positive stiffness k.
- A reduced multi-mode body can be represented by a matrix admittance across specified bridge ports. Its physical variables, cross-coupling and passivity must be derived and tested rather than obtained by arbitrary inter-voice audio feedback.
- Convert the mechanical boundary to a scattering/reflectance relation compatible with the selected force-wave or velocity-wave convention. The exact conversion and discretization must be documented and reviewed.

This preserves the two independent transverse waveguide polarizations, longitudinal vibration and torsion where mechanically meaningful. Use physically appropriate and dimensionally consistent variables for torsion (torque/angular velocity); do not simply reuse a scalar force/velocity coefficient for all polarizations.

**Potential differentiating elements:** waves propagate in the string domain, rather than calculating all string displacements from a modal-coordinate representation. Radiation can be read from the mechanical body state with documented output weights and fixed geometric propagation, rather than implementing the particular modal-velocity-to-air convolution path stated in the cited claim. These distinctions are hypotheses for claim analysis, not a conclusion that the claim is avoided.

**Source:** Bank and Karjalainen, [Passive Admittance Matrix Modeling for Guitar Synthesis](https://dafx.de/paper-archive/details/KhIp4wXYNNsFzCbLHElaPA), DAFx-2010. The paper describes passive mechanical coupling appropriate to wave-based synthesis. It is an engineering reference, not a patent license. Check separate patent rights associated with the selected formulation.

**Tradeoffs:** fewer explicit string modes and a controllable number of body states can make the calculation efficient. Multiport coupling, stable discretization and changing terminations are still nontrivial.

**Acceptance evidence:** verify passivity of the unexcited coupled subsystem, reciprocal cross-responses when assumed by the model, stable multi-string behavior, calibrated mode frequencies, realistic decay and performance as the mode count increases. Confirm precisely how string and body states, output radiation and any filters differ from each relevant independent claim.

**Status:** recommended for prototype; P1 review open.

### 9.4 ALT-03 — Casio: mechanical sympathetic coupling, not global loop mixing

**Affected patent:** VS-P03, [EP3800630B1, claims 1, 8 and 13](https://patents.google.com/patent/EP3800630B1/en), [US11562723B2](https://patents.google.com/patent/US11562723B2/en).

**Candidate A (preferred):** perform mechanical exchanges at the bridge through independently validated body states. Each string is a mechanical port; another string vibrates because the bridge moves in response to forces from the first. String-to-string transmission can be frequency-dependent, delayed, damped and cross-polarized as physically justified.

**Candidate B (optional):** a reduced network of passive local mechanical connections/multiport impedances where a full body model is too expensive. Preserve causality, energy balance and each string's physical state.

Do not implement the EP claim's combination by creating a common integrated pitch-loop signal, removing the recipient's circulating component, then feeding the remainder back into the recipient loop. A vectorized coupling matrix or a differently named sum-minus-own expression may perform the same operation. Even a physically motivated design may reduce to an equivalent form, so inspect its discrete equations, not just its block diagram.

**Acceptance evidence:**

- Excite A while B is unplayed; measure B's response across near-match and off-resonant frequencies.
- Repeat with B damped and undamped; no artificial note triggering is necessary for the mechanical model.
- Remove/disconnect the relevant mechanical coupling; sympathetic response should decrease accordingly.
- Check passive energy balance, cross-coupling, decay, unison detuning and transitions at Note Off.
- Review the algorithm for the independent claims and relevant equivalents in the intended jurisdictions. Assess its mathematical reduction, including optimized versions.

**Status:** P1; the mechanical alternative is preferred but not cleared. EP family territory/official status review is mandatory before public distribution.

### 9.5 ALT-04 — SDN: shared classical FDN plus independent early paths

**Affected patent:** VS-P04, [US8908875B2, claims 1 and 17 and related claims](https://patents.google.com/patent/US8908875B2/en).

The public patent-family record identifies only a US filing. No corresponding European/FR family grant was located in this preliminary search. This distinction reduces the apparent relevance of this exact US patent to European-only activity, but does not establish FTO for an open-source project distributed worldwide.

**Candidate A (preferred):** early geometric reflections via the classical image-source method and a shared late FDN. The FDN models diffuse, decaying energy; it need not map each feedback junction to a particular room surface or connect every wall junction to every other wall junction.

```text
Musician sources
    |--> independent distance + direct path --> microphone array
    |--> image-source early reflections ----> microphone array
    +--> injection into common late FDN ----> microphone array
                                               |
                                             stereo
```

- Use independent source-to-microphone paths with appropriate propagation delay and mic directivity.
- In the late network, use a classical feedback mixing structure, delay lengths, damping and decay target derived by documented methods.
- Avoid making a permanently separate expensive late network per musician; independent early paths and source injection weights can preserve differentiation while sharing the late state.
- Maintain dry/early/late coherence, energy scaling, output gain and delay alignment. No double-counting of direct or early reflection energy.
- Inspect actual VibeReverb code and choose the best supported integration rather than assuming it already provides this candidate.

**Other candidates:**

| Method | Potential usefulness | Cost/limitation |
|---|---|---|
| Classical FDN only | Fast diffuse late field | Less explicit early geometry |
| Image method + late FDN | Recommended hybrid | Early-path growth must be controlled |
| Geometric ray tracing + late FDN | Complex rooms or occlusion | More costly and stochastic; separate claim search |
| Digital waveguide mesh | Spatial wave propagation | High state and computational cost in 3D |
| FDTD acoustic field | Reference physical model | Fine grid required to model high frequencies; expensive in realtime |

A selectively connected SDN is **not** assumed cleared merely because the full graph condition of claim 1 differs. Review all independent claims, algebraic equivalents and additional patents. The same applies to modified SDN-plus-FDN hybrids.

**References:** Allen and Berkley, [Image method for efficiently simulating small-room acoustics](https://experts.illinois.edu/en/publications/image-method-for-efficiently-simulating-small-room-acoustics/) (1979); Jot and Chaigne, [Digital Delay Networks for Designing Artificial Reverberators](https://aes.org/publications/elibrary-page/?id=5663) (1991). These publications establish historical technical approaches, not a blanket right to every modern implementation.

**Acceptance evidence:** graph diagram of the chosen VibeReverb configuration including source/receiver extraction, filter placement, geometrical associations and delay directions; stability of late feedback; per-band RT60, early arrival times, stereo array outputs, energy conservation/decay, 46-player benchmark. Compare the actual signal routing and graph against claims.

**Status:** recommended hybrid subject to compatibility verification. P1 review before integrating any SDN implementation.

### 9.6 ALT-05 — Modal body design without an automatic measured-IR reverberator pipeline

**Affected patents:** VS-P05, [US9805704B1](https://patents.google.com/patent/US9805704B1/en) and [US11049482B1](https://patents.google.com/patent/US11049482B1/en), especially the latter's independent claims 1 and 14; inspect related grants.

**Important correction to the scope of the initial screening:** claim 14 does not require the source to move or modes to be picked by a threshold. It also expressly covers resonating objects, not just rooms, in its measured-response/parameter-estimation/parallel-mode-filter reverberation combination. Merely changing the estimation algorithm (e.g. Prony instead of matrix pencil), using manually selected peaks from the same measured IR, caching coefficients, or leaving positions fixed is not by itself a reliable design-around.

**Candidate A — editable mechanical modal definition:** accept physical eigenfrequencies, damping factors, port participation vectors and other independently defined body parameters. Keep contact force and structural motion coupled within the live mechanical simulation. Start from known/calibrated presets and manually entered physical parameters.

**Candidate B — structural computation:** derive the body's modes from mass and stiffness matrices or reduced solid/plate/shell models, then perform model-order reduction before realtime execution. A candidate undamped eigenproblem is K phi = omega² M phi; damping and mode participation require additional modelling. This obtains mode data from a structural model rather than from an acoustic IR, but the final processing and all actual claims still require assessment. Computational work is done at instrument preparation, not in the audio callback.

**Candidate C — mechanical calibration:** determine model parameters from permitted mechanical admittance/impedance, modal vibration, resonance-frequency and decay measurements. Specify exactly how these measurements are obtained; a frequency response generated from a measured IR, or an equivalent transformed representation, is not automatically distinct merely because the input label is changed. Review the precise workflow and separate rights.

**Candidate D — physical reference model:** use a reduced mass-spring network, explicit plate simulation or a structural finite-difference model to check body behavior. This may need more CPU and calibration than a reduced modal model. Use it as a reference or fallback if appropriate.

**Retained functional goal:** an editable and empirically calibrated modal body remains in the project. Defer only the automatic measured-IR-to-modal-artificial-reverberation production workflow until its claim scope is reviewed or a validated alternative/authorization is available. If IR input is used only for offline analytical comparison of an independently constructed model to a permitted measurement, retain evidence of that separation; the actual purpose and processing must be reviewed. Do not treat "offline" alone as an exemption.

**Acceptance evidence:** record provenance and method of each mode parameter; distinguish physical calibration inputs from acoustic response data. Validate body resonances, port response, damping, measured-versus-simulated magnitude/phase and stability. A later IR import implementation must have its own documented claim chart before enabling it in a distributed build.

**Status:** P1. Manual/structural modal design is the candidate initial path; automated IR workflow remains gated.

### 9.7 ALT-06 — Yamaha: physical excitation rather than processed recordings

**Affected patent:** [US8729376B2, claims 1–2 and relevant dependent claims](https://patents.google.com/patent/US8729376B2/en).

Use the live non-linear force interactions of an independently documented bow, plectrum/finger or hammer model. The injected signal follows the current displacement/velocity, contact state, excitation position and physical parameters.

Do not use the combination of stored resonant waveforms, threshold-based spectral removal and reinjection into the tone-generation loop described in the cited claims without review. If a future empirical excitation profile contains recorded samples or filtered resonance waveforms, review its original data, processing method, input and feedback path.

**Acceptance evidence:** measured force/velocity relation, contact energy, attack behavior, release, hammer rebound, oversampling and aliasing tests. Test with procedural contact stimuli and authorized isolated measurements. Document exact excitation signal provenance.

**Status:** candidate baseline; P2 review if a recorded-waveform approach is introduced.

### 9.8 Adjacent technology choices

| Feature | Prefer initially | Review again if |
|---|---|---|
| Electric pickup | Simulated string velocity/displacement at pickup position and documented electrical filter | External real guitar recordings are processed, patented tuning/transduction/hardware schemes are copied or an actual sustainer is manufactured |
| Retuning | Change simulated waveguide delay/tension, recalibrate frequency | Digitized physical-instrument pitch shifting or specific virtual-tuning method is used (US8648240B2) |
| Automatic fingering | Constraint-based assignment from geometry, playable notes/positions, cost and transition continuity | Using a specific patented fingering search/optimization procedure or reproducing its data flow |
| Humanization/divisi | Explicit simulator states and correlated, bounded gesture variation | Adopting a particular patented voice-routing, performance-capture or phrase prediction mechanism |
| Adaptive quality | Bounded CPU budget, predefined profiles, hysteresis, measured transition behavior | Adopting a specific patented sample-rate switching or interpolation scheme |
| Multi-microphone stereo | Standard positions/directivity, independent acoustic paths and documented mix/decoding | Adding binaural HRTF optimization, multi-user networking, or a more specialized patented spatial renderer |

A lower review priority reflects the planned architecture and current evidence, not proof that these subfields contain no enforceable patents.

### 9.9 Verification matrix and impact on the specification

| Original VibeStrings feature | Engineering decision proposed | Before release |
|---|---|---|
| Double-precision fractional-delay guides, losses and dispersion | Retain | Review exact dispersion, interpolation and update algorithms |
| Bow/pluck/hammer and torsional/longitudinal waves | Retain | Verify contact model references, stability and newer improvement claims |
| Modal caisse | Retain with explicit mechanical coupling | VS-P01, VS-P02, VS-P05 |
| Sympathetic strings | Local passive mechanical coupling | VS-P03 |
| Import IR and automatically extract modes | Temporarily gate; retain as future requirement | VS-P05 comprehensive family claim chart |
| Electric guitar/bass | Pure simulation and raw electrical output | Inspect actual pickup and calibration method |
| 46 musicians with independent state | Retain; share immutable coefficients, not states | Benchmark actual CPU/memory and physical coupling |
| Common late FDN | Retain proposed baseline | Audit actual VibeReverb |
| SDN option | Do not enable by default pending review | VS-P04 and related patent search |
| Stereo microphones and 3D placement | Retain | Verify any specific new spatialization algorithm |

This update is a proposal for the next implementation milestone. It does not silently amend the separate specification or remove user-requested features. If the alternatives are accepted, align the implementation plan and specification with these gates explicitly.

### 9.10 Engineering evidence and decision milestones

1. Store the patent claim-chart record for each sensitive module with exact granted-document identifier, claim, jurisdiction, official status-check date, algorithm revision and source references.
2. Start the minimal isolated prototype with the selected documented historical waveguide approach, live physical excitation and explicit body coupling. Prototype results are not release approval.
3. Validate stability, passivity, impulse/port response, tuning error (< 1 cent under the defined test conditions), attack, sympathetic decay and CPU performance. Preserve tests and baseline data.
4. Before implementing automatic measured-IR modal synthesis or enabling an SDN path for distribution, obtain specific review of the relevant family and actual architecture.
5. Compare complete granted independent claims and relevant dependent claims against both the mathematical design and optimized Python/C++ code. A function split, source-code rewrite, or slower/faster representation alone is insufficient.
6. Verify actual license compatibility (GPL-3.0, reused sources and dependencies) and relevant national patent status. If significant uncertainty remains, defer, redesign with review, seek compatible authorization or obtain qualified patent advice.
7. Update this register whenever design choices, jurisdictions or patent status change. Do not mark a module "patent-free" unless the conclusion has an appropriate evidentiary basis.

**Validation status:** alternatives are documented, but no implementation, acoustic benchmark, official-register clearance, or legal approval has been performed as part of this revision.

**Conclusion:** Begin research and prototyping using classical documented waveguide methods. Prioritize P1 patent claims before committing to the keyboard-instrument modal architecture, sympathetic resonance implementation, measured-IR modal workflow and VibeReverb spatial algorithm. Do not interpret this preliminary inventory as a guarantee of patent-free distribution.
