# VibeStrings — Software and DSP architecture

**Target:** VibeStrings v0.0.1 reference engine and planned C++/iPlug2 port  
**Revision:** 0 — proposed implementation architecture  
**Date:** 2026-12-24  
**Language:** English  
**Distribution target:** GPL-3.0, Windows, Linux, macOS

## 1. Purpose, authority and design constraints

This document translates the project's functional requirements into an implementable software architecture. It defines module boundaries, data ownership, signal flow, physical states, threading, file contracts, real-time scheduling, numerical validation and migration strategy. It is not a report of completed implementation or measured performance.

Read these companion documents first:

- [VibeStrings_Cahier_des_charges_v0.0.1.md](VibeStrings_Cahier_des_charges_v0.0.1.md): user-approved functional scope and quality goals.
- [PATENTS.md](PATENTS.md): patent screening, candidate alternatives and review gates, especially Section 9.

The functional specification remains authoritative. This architecture proposes the implementation decisions that are not yet fixed. Patent alternatives are engineering candidates, not freedom-to-operate conclusions. Do not silently relax the specification to make the implementation easier.

### 1.1 Mandatory choices

- Python, NumPy and Numba as the initial reference implementation. Internal DSP state and coefficients use float64. No explicitly vectorized SIMD implementation initially.
- Shared physical model for bowed, plucked, struck and electromagnetic sustain excitation.
- Bidirectional digital waveguides, fractional delay, dispersion, frequency-dependent loss, dynamic tension, two transverse polarizations, longitudinal and torsional behavior.
- Mechanically coupled modal bodies and sympathetic resonance; distinct physical state for every string and each musician.
- One active ensemble with arbitrary configurable membership within bounded resource limits, 3D source/microphone positions and a 2D editor.
- Stereo audio output, VibeReverb integration, a shared late FDN, source-specific direct and early paths.
- Real-time conventional MIDI, one selected external device, MIDI Learn, configurable keyswitches, virtual keyboard, continuous CC1 expression. No MPE or aftertouch.
- Four preset quality levels, configurable CPU budget, adaptive oversampling, bounded processing and multicore support.
- Tkinter, English UI, warm dark brown/beige theme, zoom, operation at 800 × 600, undo/redo, static string depiction and embedded oscilloscope.
- Editable JSON definitions, reproducible calibration within one cent under specified steady-state conditions, documented algorithms and independent regression tests.
- Future native C++ engine, iPlug2, VST3, CLAP, standalone, without Python as runtime dependency.

### 1.2 Constraints and gates

No claim has yet been cleared by legal review. No actual source code of VibeReverb or VibeOrgan was inspected for this architecture. The initial proposed body configuration derives from independently specified physical modes or structural/mechanical calibration; automatic measured-IR modal synthesis remains a future required feature behind the review gate in PATENTS.md. Do not implement or distribute the gated measured-IR production workflow or an unreviewed SDN merely because an interface exists. Keep the application useful without either gated capability. No offline MIDI renderer is part of the initial scope.

All class names, file schema details, numerical algorithms and proposed default behaviors below are design contracts to implement and test, not existing APIs. Finalizing nonlinear laws, integration methods, patent claim charts and machine-specific CPU budgets is a milestone, not an assumption.

## 2. System context and major components

```mermaid
flowchart LR
    UI[Tkinter application] --> APP[Application controller]
    LIB[Preset files and schemas] <--> APP
    CAL[Calibration and preparation] <--> APP
    APP --> EV[Bounded control event transport]
    MIDI[Single MIDI input or plugin host] --> EV
    EV --> PERF[Performance and fingering]
    PERF --> ENS[Ensemble simulation]
    ENS --> SRC[Per-musician radiation buses]
    SRC --> SPACE[Spatial engine]
    REV[VibeReverb adapter] <--> SPACE
    SPACE --> MIX[Stereo output]
    MIX --> HOST[PortAudio or plugin host]
    ENS --> TEL[Telemetry and scope snapshots]
    MIX --> TEL
    TEL --> UI
```

Four execution domains are deliberately separate:

| Domain | Responsible for | Never responsible for |
|---|---|---|
| Application/control | Files, user commands, routing, preset validation, editor undo/redo, device configuration | Per-sample physics |
| Preparation | Physical coefficients, memory capacities, compiled kernels, calibration, scene path plans | Changing live state without an explicit handover |
| Real-time engine | Events, physical simulation, deterministic mixing, spatial DSP, bounded telemetry | File access, UI, dynamic schema validation, heavy optimization |
| UI/diagnostics | Input devices, visual editing, scope drawing, monitoring | Owning or directly changing mutable DSP buffers |

The engine accepts normalized events and renders blocks without depending on PortAudio, Tkinter or the plugin format. A physical instrument is not a conventional one-note oscillator voice; it is an assembly of persistent strings, contacts, body states and controls.

## 3. Repository organization

```text
VibeStrings/
  ARCHITECTURE.md
  PATENTS.md
  README.md
  LICENSE
  python/
    pyproject.toml                  # proposed; package layout to finalize
    vibestrings/
      __init__.py
      app/
        controller.py
        commands.py
        preferences.py
        lifecycle.py
      model/
        definitions.py
        identifiers.py
        units.py
        enums.py
        validation.py
      storage/
        registry.py
        json_io.py
        migrations.py
      dsp/
        constants.py
        buffers.py
        fractional_delay.py
        filters.py
        dispersion.py
        wave_variables.py
        string_kernel.py
        contacts.py
        mechanical_ports.py
        integrators.py
        oversampling.py
        energy.py
      exciters/
        bow.py
        pluck.py
        hammer.py
        sustainer.py
        profiles.py
      resonators/
        modal_body.py
        bridge.py
        structural_preparation.py
        radiation.py
      instruments/
        factory.py
        topology.py
        state.py
        simulator.py
        pickups.py
        rules.py
      performance/
        events.py
        fingering.py
        articulation.py
        expression.py
        bow_gesture.py
        vibrato.py
        intonation.py
      ensemble/
        definition.py
        allocation.py
        humanization.py
        layout.py
        scheduler.py
        renderer.py
      acoustics/
        scene.py
        paths.py
        microphone.py
        stereo_mix.py
        vibereverb_adapter.py
      midi/
        input.py
        mapping.py
        scala.py
      audio/
        device.py
        engine.py
        transport.py
        worker_pool.py
        quality.py
        telemetry.py
      calibration/
        pitch.py
        tension.py
        spectral_metrics.py
        body_identification.py
        optimizer.py
      gui/
        main_window.py
        theme.py
        widgets/
        editors/
          string_editor.py
          body_editor.py
          instrument_editor.py
          ensemble_editor.py
          microphone_editor.py
          performance_editor.py
      main.py
  cpp/
    engine/                         # future platform-neutral native DSP
    adapters/
    iplug2/                         # future VST3/CLAP/standalone target
    tests/
  schemas/
  presets/
    strings/
    bodies/
    instruments/
    ensembles/
    microphones/
    performances/
  tests/
    unit/
    physics/
    calibration/
    integration/
    regression/
    fixtures/
  benchmarks/
  docs/
    equations/
    algorithms/
    patent_checks/
    decisions/
    measurements/
```

Package paths are proposed. Match the user's earlier separation of python/ and cpp/. Keep optional external dependencies behind adapters. Use relative repository paths and deterministic identifiers. If an existing repository is later supplied, inspect its instructions and package structure before changing them.

### 3.1 Dependency rules

- model and dsp have no dependency on GUI, device APIs, storage or MIDI.
- exciters, resonators and pickups use shared DSP primitives, not one another's GUI or persistence.
- instruments own topology and simulation; performance chooses actions, not DSP implementation.
- ensemble schedules instruments; acoustics processes source buses, not instrument buffers.
- audio.engine connects the renderer, transport and output; host/device adapters call the engine API.
- storage serializes definitions and validates references without requiring an active audio device.
- calibration uses the same engine kernels with a headless test harness, never a separate approximation that cannot be compared to the real engine.
- GUI manipulates application commands and reads immutable snapshots.
- Import-cycle and boundary tests enforce these directions.

## 4. Object model and data ownership

### 4.1 Definitions, preparation and live state

```mermaid
classDiagram
    class StringDefinition {
      id
      physicalParameters
      material
      calibration
    }
    class PreparedString {
      rate
      delays
      filterCoefficients
      impedances
      portLayout
    }
    class StringState {
      waveBuffers
      filterMemory
      contactStates
      tension
      energyEstimate
    }
    class BodyDefinition {
      modes
      portParticipation
      geometry
    }
    class PreparedBody {
      discretizedModes
      massDamping
      portMatrices
    }
    class BodyState {
      displacement
      velocity
      history
    }
    class InstrumentDefinition {
      stringRefs
      bodyRef
      playingRules
      exciters
      pickups
    }
    class PreparedInstrument {
      topology
      resourcePlan
    }
    class InstrumentState {
      stringStates
      bodyState
      gestureState
      pickupStates
    }
    class EnsembleDefinition {
      sections
      musicians
      scene
    }
    class MusicianState {
      instrumentState
      musicalAssignment
      randomState
    }
    StringDefinition --> PreparedString
    PreparedString --> StringState
    BodyDefinition --> PreparedBody
    PreparedBody --> BodyState
    InstrumentDefinition --> StringDefinition
    InstrumentDefinition --> BodyDefinition
    InstrumentDefinition --> PreparedInstrument
    PreparedInstrument --> InstrumentState
    InstrumentState *-- StringState
    InstrumentState *-- BodyState
    EnsembleDefinition --> InstrumentDefinition
    EnsembleDefinition --> MusicianState
    MusicianState *-- InstrumentState
```

Definitions are immutable, versioned user data. Prepared data are immutable coefficient arrays tied to definition revision, sample rate, quality and topology. Runtime state is mutable, allocated once, and owned by the worker simulating that musician. Several musicians can share logically immutable prepared data but never wave-line memory, modal memory, excitation state, RNG state or note assignments. Musical editing never mutates an active state through a Python reference.

Use a content hash and dependency revisions for cache invalidation; do not make a cache entry the source of truth. Prepared data may be rebuilt at any time outside the audio thread. Avoid serializing arbitrary Python objects or JIT state. Keep user-owned presets separate from read-only built-in resources; user edits create explicit overrides.

### 4.2 Main conceptual classes

| Class/interface | Responsibility |
|---|---|
| DefinitionRegistry | Resolve stable ids and paths, detect cycles, cache immutable definitions |
| PresetStore | Read/write atomic JSON, validate schemas, migrations and provenance |
| StringDefinition, PreparedString, StringState | Physical data, derived coefficients and private dynamic state respectively |
| WaveguideBank | Manage preallocated directional buffers and filter states for all enabled wave channels in an instrument |
| ContactSolver | Solve contact force against discrete mechanical mobility with iteration limits |
| BowExciter, PluckExciter, HammerExciter, SustainerExciter | Excitation parameters, gesture state and force law dispatch |
| ModalBody, MechanicalBridge | Prepare/integrate structural modes and exchange forces/velocities |
| RadiationReadout, PickupEngine | Observe mechanical states, produce acoustic and/or electrical buses |
| InstrumentFactory, PreparedInstrument, InstrumentState | Resolve topology, memory and independent runtime state |
| InstrumentSimulator | Perform coherent mechanical updates for all strings, contacts and body in one instrument |
| PerformanceRouter, FingeringEngine, ArticulationEngine | Translate MIDI/keyswitches into physically valid assignments and actions |
| GestureController, IntonationController | Smooth physical gestures, vibrato and ensemble-aware pitch targets |
| EnsembleDefinition, MusicianState, EnsembleRenderer | Sections, divisi, per-player simulation and source output |
| HumanizationEngine, LayoutGenerator | Seeded correlated variations and manual/preset spatial layouts |
| SpatialScene, PathPlan, MicrophoneArray | Positioning, propagation and receiver response |
| ReverbBackend, VibeReverbAdapter | Internal contract for common late reverb and supported spatial operations |
| AudioEngine, QualityManager, WorkerPool | Block lifecycle, scheduling, resource limits and adaptation |
| EventTransport, TelemetrySnapshot | Bounded inter-domain changes and read-only monitoring |
| CalibrationService | Prepare and validate pitch and empirically calibrated physical parameters |
| ApplicationController, CommandHistory | Editor transactions and undo/redo independent of audio processing |

Do not instantiate each as a Python object inside a sample loop. Use classes as orchestration, definitions or preparation interfaces. DSP uses Numba-compatible flat typed arrays and indexed modes. Add explicit shape, dtype, range and contiguity validation outside the callback.

## 5. Engine API and lifecycle

These are proposed signatures, not calls to an existing codebase:

```python
class AudioEngine:
    def prepare(self, ensemble, performance, scene, audio_config, quality):
        """Resolve references, allocate state, warm kernels; off audio thread."""
    def start(self):
        """Activate a fully prepared configuration."""
    def render_block(self, out_stereo, frame_count, event_batch):
        """Write output in place; no preparation or GUI callbacks."""
    def request_change(self, command):
        """Enqueue a bounded scalar edit or a prepared transaction."""
    def snapshot(self):
        """Return a nonblocking, read-only telemetry view."""
    def stop(self):
        """Stop stream and quiesce workers before releasing memory."""
```

Internal contract: range frame_count <= maximum prepared block; event offsets are valid; source and output buffers are float64, preallocated, explicit shape; the device or host wrapper converts at the output boundary if required. The callback never loads an instrument or parses JSON. Exceeding capacity is an error handled by the device/control path, not unbounded audio-thread allocation.

Lifecycle: STOPPED → PREPARING → READY → RUNNING → STOPPING → STOPPED. Configuration errors lead to ERROR with a useful diagnostic. A rebuild may run in a preparation thread while the old scene remains active, with a bounded transition, but a device/sample-rate change may require stopping and reopening. No claim of seamless device switching. On shutdown, silence/ramp the output and join processing workers before releasing arrays or replacing native resources.

Separate changes:

| Change | Handling |
|---|---|
| Continuous scalar (CC1, bow pressure, gain) | Timestamped event, smoothing in DSP/control trajectory |
| New note/articulation/keyswitch | Ordered event, action at its block offset |
| New filter coefficients, moderate retune | Prepared revision, validated state mapping and smoothed change/crossfade |
| New string topology, scene size, body structure | Prepared transaction with capacity check; explicit safe swap, bounded crossfade or stop/restart |
| New audio device/sample rate/buffer capacity | Full re-prepare as needed, recalibrate and reopen |
| Quality level / oversampling | Controlled transition at a safe boundary, allowed only with compatible physical state |

Telemetry records engine status, last error, sample clock, negotiated sample rate/block, reported device latency, active strings/musicians, physical substeps, CPU deadline statistics and xruns. Large display buffers are copied at a bounded reduced rate or protected by an ownership-swapped snapshot, never a live mutable view.

## 6. Physical DSP model: digital waveguide strings

### 6.1 Physical parameters and units

Store SI units at engine boundary: m, kg, s, N, Pa, Hz, rad, linear gain; explicit conversions for mm, cents, degrees and dB in UI/presets. A material profile carries effective density, elastic constants, losses and other model-specific coefficients. For wound strings, use calibrated effective linear density, stiffness and torsional properties instead of assuming a homogeneous cylinder.

Reference ideal flexible transverse string: c = sqrt(T / mu), f0 = c/(2L), characteristic transverse impedance Z0 = sqrt(T mu) (N·s/m). For model preparation, one-way nominal delay samples = Fs L / c and round-trip delay = 2 Fs L / c. Actual phase delay includes interpolation, boundary and dispersion filters. These formulas are initialization, not the final calibrated pitch. Longitudinal and torsional propagation require separate constitutive models and port units. Physical controls must satisfy model-valid bounds; no NaN or invalid length/tension is allowed.

### 6.2 Wave channels and state

Each physical string can have:

| Branch | Coordinates | Effort / flow |
|---|---|---|
| Transverse 1 | deflection in first transverse direction | transverse force / velocity |
| Transverse 2 | independent orthogonal transverse direction | transverse force / velocity |
| Longitudinal | motion along string | axial force / velocity |
| Torsional | angular motion about axis | torque / angular velocity |

Separate forward/backward delay lines, fractional tap coefficients, dispersion/loss filter states, and contact/termination state. Interactions between branches must come from explicit mechanical laws; adding an unrelated sine oscillator is not a substitute. Disabled branches are documented reduced-model modes. Share immutable materials/coefficient tables, not delay state.

Use power-of-two circular buffers where helpful, explicit read/write indices, bounded delay ranges and no fractional-delay read beyond valid history. Budget both travel directions and every branch at the prepared maximum sample rate/oversampling. Segment the waveguide at coupling points or use an equivalent bidirectional scattering/tap formulation with explicit travel distances. Do not inadvertently duplicate path delay or contact energy.

- Fractional delay: Lagrange interpolation as requested; order and passivity/phase-delay characteristics to establish experimentally. Lagrange coefficients alone do not guarantee a passive feedback loop.
- Dispersion: review and tune frequency-dependent all-pass sections for stiff-string phase delay; losses separately modeled with stable filters.
- Terminations: loss/reflection at nut, bridge, finger/fret and dampers; actual changed vibrating length and state continuity during legato/slides.
- Dynamic tension: derive a bounded mechanical law using axial strain or transverse elongation, with appropriate coupling. Calibrate stability and modulation behavior; no unbounded instantaneous coefficient modulation.
- Dynamic changes: smooth control trajectories, validate pole locations, delay limits, state transforms, energy and pitch during retunes. For varying travel time, account for modulation energy rather than claiming passive behavior unconditionally.

### 6.3 Port convention and bridge coupling

Proposed explicit convention at a termination: a is the incoming velocity wave towards the load, b the outgoing reflected velocity wave; v = a + b; F = Z0 (a - b) is the force delivered to the load. Fixed boundary implies v = 0 and b = -a; free boundary implies F = 0 and b = a. With real positive Z0 the incident-minus-reflected power equals Z0(a² - b²). Different conventions must never be mixed.

For a load with velocity v and linear impedance ZL, the scalar reflection for this convention is (Z0 - ZL)/(Z0 + ZL). Use power-normalized waves or explicitly weight different port impedances when combining coupled channels. For torsion substitute angular velocity/torque with positive characteristic rotational impedance; energy is torque times angular velocity. A rigid bridge may impose a shared projected velocity at attachment points; a compliant bridge/body has its own causal dynamics.

Do not apply a scalar reflection formula independently across coupled ports unless the approximation is justified. Design a passive multiport impedance/admittance with attachment geometry and explicit force–velocity coupling. A numerical conversion to scattering should preserve the physically relevant passivity bound after discretization and account for unequal impedance normalizations. Instantaneous interaction loops must be solved as a joint algebraic/implicit problem if required by the chosen method. Do not insert undocumented one-sample delays as a cure: they modify phase and tuning. The exact stable discrete scheme is an open engineering decision subject to PATENTS.md VS-P02/VS-P03.

### 6.4 Substep processing contract

For each instrument and each internal time step:

1. Read incoming wave values and relevant local states; map current physical gesture to contact geometry and forces/constraints.
2. Evaluate the implicit or otherwise validated interaction of contact(s), waveguide ports and mechanical terminations. Each principal exciter is singular per string; finger, damper and bridge interactions are constraints/loads, not additional principal exciters.
3. Compute outgoing waves and update body dynamics exactly once using a consistent time level.
4. Apply documented propagation/dispersion/loss, advance wave memories, update observable displacements/velocities and energy estimates.
5. Produce radiation and/or pickup readouts; perform resampling/reconstruction once at the internal rate boundary.

Do not process a complete audio block independently for each string and then feed the body response back one block late; that would distort coupling and create block-size-dependent physics. Loop ordering must be equivalent across different host block sizes and across Python/C++ implementations.

## 7. Excitation and contact solver

The contact interface separates relatively slow human controls from audio-rate force interactions. Prepare coefficients from selected profiles; solver consumes incident conditions, mechanical mobility, old contact state and smoothed gesture values, then returns force or scattering output, updated state and convergence information.

| Exciter | Physical state and controls | Required behavior |
|---|---|---|
| BowExciter | Speed with sign, normal force, position, tilt, contact width, bow travel, bristle compliance, stick compliance, friction/rosin profile | Stick-slip and Helmholtz regimes, realistic changes of force/speed, inversions of bow direction, grating under poor technique without numerical instability |
| PluckExciter | Contact location, deflection, force/release, finger/nail/pick type, compliance and damping | Physical pull and release, different materials, fret interactions, palm muting |
| HammerExciter | Hammer mass, position/velocity, deformation, stiffness/exponent, damping/rebound, strike geometry | Nonlinear felt contact, simultaneous groups of unison strings through one hammer mechanism where applicable, damper/pedal interaction |
| SustainerExciter | Position, drive strength, bounded feedback/excitation state | Continuous electromagnetic-style excitation; actuator injects energy but no simulation of pickup-field back-action |

The generic longitudinal/transverse contact interaction is not necessarily identical for all exciter types. Select a documented stick-slip law and contact-solver equations after research. A candidate felt law is a compression-only power relation F proportional to delta^p with damping, where delta is nonnegative overlap; choose exponent, hysteresis, discretization and contact exit via measured calibration. This is a proposed model family, not a fully specified or validated law.

Solver design:
- Solve at the audio/internal substep rate. Use previous valid state as starting guess for iterative methods, domain bounds, finite checks, explicit tolerance and maximum iterations associated with quality.
- Define fallback only after validating energy and sound: bounded dissipative contact or controlled release when the intended solver fails; register every fallback count. Do not silently use a divergent last iterate.
- Keep friction power, hammer energy, string/body energy and boundary work distinguishable. An active bow/sustainer intentionally supplies mechanical energy; a passive junction must not generate energy.
- Smoothing applied to gesture commands, not to physical impact events that are needed to create realistic attacks; remove numerical discontinuities without erasing legitimate transient effects.
- Implement pizzicato and col legno through documented mode switching/contact choices. For col legno, support the desired striking articulation first; clarify rubbed wood variants before implementation.
- Model different rosin and material profiles; no progressive rosin wear or fatigue. Default automatic settings should allow coherent playing while manual settings can provoke physical instabilities such as poor bow technique, not software instability.
- Avoid processed waveform injection as baseline (PATENTS.md ALT-06). No concurrent distinct principal exciters on one string; manage transitions at safe boundaries with retained physical state.

## 8. Structural modal body and sympathetic resonance

### 8.1 State, preparation and coupling

Define a finite collection of structural modes with natural frequencies, damping, effective mass/normalization, port participation and radiation weights. One possible mechanical state formulation is

```text
M q_ddot + C q_dot + K q = B F
v_ports = B^T q_dot              # under consistent collocated normalization
radiation = R(q, q_dot, ...)
```

Here q is the modal coordinate vector, F the forces/torques at physical ports and B the port participation matrix, normalized consistently with M, C, K. For positive mass/stiffness and nonnegative damping, the continuous model has a mechanical energy interpretation; the discrete implementation still requires passivity validation. With collocated coupling, port force/velocity are power conjugate. Rotational ports have distinct units. A diagonal modal form is desirable for efficiency; non-proportional coupling requires justification and appropriate solver.

Proposed stage:
1. Prepare mode frequencies, mass-normalization, damping and port weights from editable physical data or an approved structural/measurement workflow.
2. Precompute rate-specific stable integration coefficients and coupling matrices. Choose integration method (e.g. passivity-aware implicit or state-space discrete form) after comparing numerical properties.
3. At each internal substep solve exchange with bridge and strings at consistent time levels; update mode displacement and velocity.
4. Read body radiation from state via calibrated output weights. Do not assume observed pressure equals raw modal velocity; document projection, units and radiation gain.
5. For a common bridge, distribute shared mechanical response to the attached ports. Do not synthesize sympathetic notes by adding a global pitch-loop sum with the destination's own signal removed.

Sympathetic strings remain physical strings with independent buffers. They can be unplayed and still resonate. Dampers alter physical coupling/loss, not MIDI presence. In piano, unison strings are separate waveguide states with their own tuning and shared physical hammer/soundboard interaction. Violin sourdine modifies the bridge/load characteristics and output response according to a validated model.

### 8.2 Body preparation and patent gate

Initially support manual modal parameters, geometry/material-based reduced structural estimates and independently validated mechanical calibration. Model air resonance with appropriate mechanical/acoustic modes coupled through explicit participation. A full FEM solver is not required in v0.0.1; structural preparation may be an offline tool (not an offline MIDI renderer).

Maintain a separate, optional BodyIdentification service for future authorized IR mode extraction. Its production pipeline must remain unimplemented or disabled until PATENTS.md VS-P05 claim review, especially US11049482B1 claim 14, and a recorded decision. Changing threshold, estimator or using fixed microphone positions is not by itself clearance. Metadata records mode source, provenance, method and calibration timestamp. Do not enable a GUI option as if implemented when it is gated: show why it is unavailable.

### 8.3 Electrical observation

Virtual pickup reads local displacement/velocity of the simulated string at physical pickup position. Model adjustable transfer function, aperture and simple-coil/humbucker/piezo behavior, polarity and signal combination as appropriate to each type, plus selector, volume and tone circuit. Preserve state when switching smoothly. No actual amplifier/cabinet simulation or magnetic feedback from pickup on string. Electrical source bus is raw instrument output; optionally route it into the ensemble mix with documented spatial mapping. Do not confuse sensor directivity/placement with acoustic instrument directivity, which is expressly out of scope.

## 9. Instruments, performance and MIDI

### 9.1 Instrument topology and presets

The topology is built from physical strings and their attachment points, body, playable ranges, contact and actuator locations, allowed exciters, fingering constraints, and output transducers. A MIDI note is a request to play a physical configuration, not an instruction to allocate a disposable oscillator.

| Family | Implementation-specific topology |
|---|---|
| Violin, viola, cello, double bass | Four strings by default unless preset specifies otherwise; continuous stopped length, bow and pizzicato, string-selection rules, harmonics and double stops |
| Classical/folk/12-string guitars, lute, mandolin | Fretted courses where appropriate, coupled/doubled strings, alternate tuning, pick/finger, bends, damping |
| Harp | Dedicated strings with register-dependent lengths, allowed damping and pitch configuration |
| Harpsichord | Keyboard-mapped strings/courses, plucked contact and dampers |
| Piano/grand/upright | Keyboard-mapped one/two/three-string groups, shared hammer action, dampers, sustain/sostenuto/una corda |
| Tympanon | Struck string courses with position and energy constraints |
| Electric guitar/bass/fretless | Fretted or continuous stopping, virtual pickup and passive circuit, raw electric output |

Definition carries one or more physically valid playing rules, not a hardcoded family switch distributed throughout the DSP. A new instrument selects the applicable prepared state layout and exciter types. Family-specific actions are mapped through a rules/gesture layer to the common mechanical interface.

Preset library also includes historical gut strings and multiple realistic instrument variants. Build and validate a small reference set first, then expand the library once common DSP is stable.

### 9.2 MIDI input and event transport

One external MIDI input at a time (standalone), plus local virtual keyboard through the same abstract event interface. The future plugin receives host MIDI; no requirement for MPE or aftertouch. Use a minimal cross-platform MIDI adapter chosen after dependency/license review; do not assume PortAudio itself supplies MIDI.

```text
EventHeader:
    absolute_sample_index : uint64
    sequence              : uint64
    kind                  : enum
    source                : enum
    channel               : uint8
    target_id             : bounded integer
EventPayload:
    bounded typed fields (note, velocity, controller, value, command revision...)
```

Timestamp host events precisely when host offsets are available. For standalone, bridge the input timestamp clock to the audio sample clock; measure scheduling latency/jitter and clamp late events to the earliest feasible sample while counting them. Do not rely on GUI refresh timing. Within a block, sort/merge by offset and stable sequence; for simultaneous independent event streams define explicit precedence, including panic, keyswitch, articulation, pedal and note order. Do not reorder intended Note Off/On transitions indiscriminately.

Use fixed-capacity transport or preallocated arrays with bounded producers. Continuous controller changes may be coalesced safely; note releases, all-notes-off, all-sound-off and pedal releases require guaranteed recovery behavior on overflow (e.g. critical queue or panic/ramp and reset of performance assignments). GUI and MIDI producers should have separate SPSC queues or a proven bounded multi-producer transport; a Python list plus shared unsynchronized indices is not a real-time guarantee. Pure Python can have interpreter/GC latency; document and measure it.

Pipeline:
- MIDI Learn mapping resolves raw CC/notes into logical controls.
- Keyswitch table uses selected positions/notes/channels; consumed switches do not sound unless explicitly configured.
- PerformanceRouter maps input to ensemble/section policy. User has specified one ensemble active, not final MIDI channel routing. Provide a provisional shared/default input route and a configurable internal route table so a final single/multi-channel section mapping is not hardcoded. Confirm exact UI before implementation.
- Note requests receive stable note instance IDs; overlapping identical pitches maintain a consistent Note Off policy. Handle sustained/latched notes, repeated notes, pitch bend and device disconnect.
- Gesture trajectories drive the relevant physical simulator.

### 9.3 Fingering and physically valid polyphony

The FingeringEngine holds a model of playable strings, open pitches, stopping range, frets, current position, occupied contacts and available hands/bow. For a chord or legato sequence choose a feasible assignment based on constraints first, then costs (distance to current position, continuity, fingering preference, bow reach, transitions), with deterministic tie-breaking. Keep an overridable forced string/finger/position option from keyswitches.

For an unplayable request, try permissible alternative assignment. Do not automatically steal the last note. Proposed safe provisional behavior is to reject the unplayable new request with telemetry rather than overwrite existing notes; deferral or another conflict policy requires user validation. Preserve a correct map of rejected note IDs so later Note Off does not release an unrelated note.

For legato:
- On the same string, transition the physical stopping contact and effective length, transporting/interpreting existing wave energy under a validated varying-boundary algorithm.
- Across strings, coordinate the outgoing release and incoming excitation; do not migrate raw wave memory into a different physical string.
- Double stops use two feasible physical strings with bow/contact conditions respecting geometry.
- Natural/artificial harmonics are constraints on string motion/fingering; do not create an extra polyphonic voice on the same string.
- Hammer-on/pull-off/slide/bend and palm mute alter contact state; avoid hard resets that produce clicks.

### 9.4 Articulation and gesture state machine

```mermaid
stateDiagram-v2
    [*] --> Idle
    Idle --> Attacking: feasible note on
    Attacking --> Sustained: stable contact
    Sustained --> Transition: legato / articulation change
    Transition --> Sustained: new gesture reached
    Attacking --> Releasing: note off
    Sustained --> Releasing: note off
    Transition --> Releasing: note off
    Releasing --> Residual: contact released
    Residual --> Attacking: re-excited
    Residual --> Idle: low energy and no coupling need
```

This state machine describes gesture ownership, not whether the mechanical state is zero. Residual/sympathetic states continue to exist while unplayed.

| Gesture | Control path |
|---|---|
| Legato / staccato | Contact duration, transition timing, bow inversion or pluck release |
| Tremolo | Repeated physical excitations, bow direction and timing |
| Sul tasto / ordinario / sul ponticello | Continuous bow-position trajectory |
| Pizzicato / col legno | Principal excitation and contact-profile switch with controlled release |
| Harmonics / double stops | Fingering geometry and contact constraints |
| Mute | Bridge/load/damping parameters |
| Vibrato / slide | Gesture/contact length trajectory and constrained pitch target |

Vibrato controller: manual or automatic mode, rate, depth, onset delay, ramp; units explicit (cents/Hz/seconds before physical mapping). No aftertouch. CC1 produces sustained dynamics by controlling coherent bow pressure/speed or another compatible physical action, not merely post gain. Velocity primarily maps attack character/energy. Bow travel integrates signed velocity and resets/reverses through automatic gesture policy based on available bow length. Styles adjust gesture/humanization distributions (baroque, classical, romantic, contemporary) rather than alter arbitrary spectra.

### 9.5 Tuning, calibration and intonation

Tuning service produces nominal target frequencies from A4/diapason, temperament, instrument tuning, note mapping, .scl scale and .kbm keyboard mapping, and piano stretch. Distinguish:
- fixed nominal temperament and open string pitch;
- per-string/individual unison detune;
- physical contact pitch with calibrated dispersion/termination;
- expressive bend/vibrato;
- slowly varying ensemble intonation and humanization.

Calibration first solves a feasible physical tension/length/delay configuration; optionally iterates with bracketed root finding against a headless measured fundamental. Frequency error in cents = 1200 log2(f_measured / f_target). Define steady-state measurement windows, confidence and exclusions. For a transient/fundamental-weak signal report measurement uncertainty instead of claiming inaccurate success. Validate strictly below one cent only for calibrated playable steady pitches without intentional variations. Calibration runs off audio thread; results versioned per topology/rate/quality and applied as prepared state transitions. Preserve physical units and don't conflate tuning with post-output pitch shifting.

IntonationController uses bounded slow target correction across a section, based on nominal tuning and available note relationships. Final algorithm/limits and behavior of dissonance must be documented and tested; do not force all players to unison or continually chase measured variations. Keep automatic and manual vibrato independent. Recover the actual VibeOrgan tuning formats only after code inspection; no invented compatibility promise.

## 10. Ensemble renderer and humanization

Each active ensemble contains sections, stand pairs, musicians and their instrument references. IDs remain stable across edits. Section assignments are logical; direct routing and divisi do not instantiate extra physical players. A note or part can be delivered to a subset of existing members based on a documented routing policy. The chosen policy must remain coherent at Note Off even if the divisi is edited.

Reference workload: 16 first violins + 10 second violins + 10 violas + 6 cellos + 4 double basses = 46 independent musicians (at least 184 physical strings for four-string presets, before variant-specific topology). Body count also 46. Simulation is not one violin plus chorus. Different players may share prepared data for the exact same instrument preset/rate, while individual detune/material variation either selects separate prepared data or uses validated per-player control parameters.

```mermaid
flowchart TD
    EVT[Ordered ensemble events] --> ROUTE[Section routing / divisi]
    ROUTE --> H1[Player 1 gesture state]
    ROUTE --> H2[Player 2 gesture state]
    ROUTE --> HN[Player N gesture state]
    H1 --> I1[Own strings / contacts / modal body]
    H2 --> I2[Own strings / contacts / modal body]
    HN --> IN[Own strings / contacts / modal body]
    I1 --> O[Source bus array]
    I2 --> O
    IN --> O
    O --> SCENE[Shared spatial scene and FDN]
```

Each musician has own simulation state, timing offset, velocity/pressure tendencies, vibrato trajectory, intonation correction and RNG streams. Use a stable independently seeded PRNG per musician and/or gesture dimension. Correlated variation via a smooth bounded stochastic process (candidate low-pass filtered noise or state process updated at control rate), not random values at every sample. Reproducible mode derives seeds from an ensemble seed and stable IDs, independent of thread schedule. Renewed-random mode stores/chooses a seed once and can report it. No fatigue model. Humanization global depth scales variation; virtual conductor synchronization scales timing correlation without forcing identical attacks. Bound early/negative attack timing using defined scheduling lookahead or restrict causal offsets; no retroactively generated samples. Lookahead latency if used must be declared.

LayoutGenerator proposes rows/arcs, stands/pairs and preset positions; manual x/y/z and orientation edits take precedence. No automatic placement based on musician dimensions. Define coordinates in metres (proposed x left/right, y front/back, z up); explicitly state front-of-stage/microphone orientation and channel assignment once, test speaker left/right mapping. Display 2D plan with z field. No acoustic coupling between distinct musicians required beyond shared room; sympathetic mechanical exchange is within an instrument.

## 11. Spatial engine and VibeReverb

### 11.1 Scene organization

Source buses are stable per musician, with optional acoustic/electrical contributions mapped to a source. The scene owns room dimensions, source positions and mic positions/orientations; sources have no directional radiation model in this scope. Microphone directions are supported. Path planning, geometry, material/filter coefficients and memory sizes prepared off audio thread. Direct paths and early paths are independent source-to-mic delay/gain/filter trajectories. Obstacle/complex geometry is not implied by the rectangular-room baseline. Path-dependent acoustic delays are intentional, not latency to remove.

Candidate reference design from PATENTS.md ALT-04:
- Direct propagation with distance delay d/c_air, distance gain with a bounded near-distance convention, and mic directional response.
- Early geometric image-source reflections where compatible with inspected VibeReverb. Wall absorption and maximum reflection order/time budget to be selected by measured quality. Updating source paths requires gradual delay/weight transitions; no sudden reset.
- Common late FDN, not a separate FDN per musician or section. Define source injection, output/readout channels, energy scaling and per-band decay. Do not create two late tails by overlapping the external backend and an internal substitute.
- Preserve relative direct/early/late energy, stereo phase and distances; use appropriate room decay calibration and transition.
- No unreviewed full SDN: topology and claim review gate before enabling any SDN option.

Where VibeReverb provides direct, early and late processing together, the adapter should use only one authoritative implementation for each path. The diagram does not require duplicating VibeReverb capabilities.

### 11.2 Backend adapter contract

Internal interface invented for VibeStrings only, explicitly not a claim about the existing VibeReverb API:

```text
describe_capabilities() -> supported paths, inputs, outputs, rate, capacity
prepare(scene_definition, audio_config, max_sources, max_receivers) -> backend_state
process(source_bus_block, receiver_bus_block, frame_count) -> writes in place
apply_prepared_change(change) -> bounded update or explicit restart requirement
reset() / close() -> lifecycle
reported_latency_samples() -> algorithmic latency, not room propagation
```

Inspect source code, actual file APIs, licenses, data formats, input/output topology, shared FDN support and SDN components first. Validate buffer layout and rate, no allocations in its steady processing path, and whether it can deliver multiple receiver/mic feeds. If unsupported, design a compatible adapter/backend revision with the user; do not claim a fake integration or replace the requested VibeReverb as a finalized design. A dry-only test backend is permitted for development and explicitly labeled. VibeReverb code must not become a dependency of low-level string physics.

### 11.3 Microphones and stereo mix

Each microphone has stable ID, position, orientation/unit forward vector, polar pattern, gain (dB converted to linear), pan/mix matrix, delay and optional polarity. Proposed ideal first-order pattern g(theta) = a + b cos(theta): omni (1,0), cardioid (0.5,0.5), figure-eight (0,1), and hypercardioid (0.25,0.75). Signed polar responses preserve rear-lobe phase. These are idealized defaults, not measured hardware. Receiver directions are computed per direct/reflected path; late diffuse response handled by backend/readout with appropriate approximation.

Array definitions: AB, XY, ORTF, NOS, Decca Tree, Blumlein, Mid-Side; preset geometry and decode coefficients documented and validated. Example layout parameters are configurable rather than assumed to model specific microphone products. Mid-Side stereo decode uses a defined sum/difference gain convention. Three Decca Tree channels mix to stereo with calibrated center level; no extra physical hardware outputs. Arbitrary spot mic count within preflight capacity and CPU budget. User mix gains, pan and delays affect channels before final stereo output. Avoid automatic normalization that hides physical dynamics or changing instrument count unless explicitly documented. Ensure no NaN/infinite gain; output headroom and clipping policy configurable only within reasonable safety limits, no default artificial body compression.

## 12. Real-time execution, threading and memory

### 12.1 Data layout

Use typed contiguous NumPy buffers and precomputed index tables, with a structure-of-arrays layout where it improves Numba loop efficiency. Avoid per-sample objects, dynamic lists, exceptions as control flow, dict lookups, strings and dynamic allocations. Variable-length wave-line buffers can be packed in memory pools with per-line offset/capacity/write-index arrays. Use explicit dtype int32/int64 where appropriate, float64 states/coefficients, uint64 PRNG seeds, bool/uint8 flags. Use deterministic reduction order where requested. Device boundary conversion may require float32.

Indicative arrays:
- Prepared: string parameter vectors, per-line capacity/offset, modal coefficient arrays, port maps, control bounds, resampling filter coefficients, instrument topology.
- Mutable: delay pool(s), head indices, fractional delay state, dispersion/loss histories, contact states, body q/v, performance assignments, RNG, energy estimates, source buffers.
- Audio: [player, maximum_frames] mono source buses (expand bus dimension only where needed), [receiver, maximum_frames] mic buses, [maximum_frames, 2] stereo output, preallocated reduction scratch.
- Event and telemetry arrays are capacity-bounded and have explicit ownership. Validate indexes including all active modes and optional branches.

Calculate required memory before prepare: sum over each line of capacity × 8 bytes, for all directions, branches, strings and players; add modal/contact/resampling state, event and audio scratch, crossfade reserve and spatial delay capacity. For a low-pitch string, higher Fs/oversampling requires more samples; long room delays and additional mics also affect memory. Refuse unreasonable capacities rather than silently overallocate.

### 12.2 Scheduling

```mermaid
sequenceDiagram
    participant UI as GUI/MIDI producers
    participant C as Audio callback/coordinator
    participant W as Persistent instrument workers
    participant S as Spatial/mix engine
    UI->>C: bounded timestamped events / prepared revisions
    C->>C: validate event offsets, select block and task groups
    C->>W: dispatch deterministic disjoint musician chunks
    W->>W: integrate contacts, strings, body per sample
    W-->>C: completed source buses for current block
    C->>S: render direct/early/late and stereo
    S-->>C: stereo buffer
    C->>C: publish bounded telemetry
```

Schedule by musician/instrument or sufficiently large chunks, because internal mechanical coupling must be advanced coherently at each substep. Keep same instrument state on only one worker at a time. Parallelism is between independent instruments; use specialized within-instrument optimization only after numerical validation. Task grouping cost estimates reflect physical active strings, internal rates, mode count and enabled branches. Balance chunks without excessive synchronization. Preserve deterministic summation order (by stable source id) in reproducibility mode.

For Python/Numba, choose nopython kernels with GIL release where supported (e.g. relevant nogil kernels), warm all signatures before streaming, and validate actual parallel speedup. Avoid nested parallel runtimes/oversubscription (external pool + Numba parallel loops). A permanent coordinator-managed worker pool minimizes startup overhead; Python callbacks and scheduling cannot be guaranteed hard-real-time. Measure first; a sequential path is valid for small workloads. Prefer a native bounded scheduler/control transport if Python coordination proves insufficient, while preserving the reference engine. Do not introduce a process per musician or transfer large buffers each block.

The audio-time deadline includes dispatch/completion and spatial mixing. A coordinator must never mix partially written or stale worker outputs. Define ownership and completion barrier; workers cannot start another write on the same state until previous tasks finish. On overrun, use bounded silence/fade or driver-underflow handling and record an xrun; quiesce in-flight jobs before reusing/resetting state. A fallback to fewer workers or lower quality happens at a safe subsequent block or stream restart, not concurrently rerunning a block that already advanced states. Exact overrun recovery/timeout parameters to be designed and tested. A lock-free or bounded mechanism is a goal, not an assertion about Python thread primitives.

Host block budget = N/Fs seconds. Include UI-independent events and callback overhead in measurement. Report peak/p95/p99 and real driver xruns separately. Do not guarantee the user’s actual latency or a 46-player realtime target without benchmarks on a known machine.

### 12.3 Oversampling and rate domains

Four user-facing presets:

| Level | Indicative maximum oversampling | Modal/solver policy |
|---|---:|---|
| Eco | 1× | Reduced modes, bounded coarse tolerance |
| Normal | 2× | Medium modes/iterations |
| High | 4× | More modes and tighter solving |
| Ultra | 8× | Complete prepared modes and fine solving; optional adaptation |

Factors are maximum candidate defaults from the functional spec; actual active rate, measured error, memory, iteration limit and transition rules must be verified. No UI for arbitrary advanced per-profile parameters; internal engineering constants remain documented and tested. Individually disable torsion, longitudinal and sympathetic branches as requested. Adaptive quality may reduce active modes and oversampling of less audible strings given physical constraints.

Rate strategy:
- Host rate fixed for the duration of a stream. Start with one common internal physical rate per coupled instrument, because string/body coupling at mismatched rates can inject energy or delay feedback.
- Preprepare compatible physical rates and filter banks outside callback. Higher rates may be chosen for nonlinear contacts. A local oversampled contact or individually varying string rate is a later optimization: requires a causal multirate interface, consistent port flux, anti-alias filters, validated synchronization and compensation of algorithmic delays; do not merely advance one port more often.
- Use properly designed anti-imaging and anti-alias decimation/reconstruction filters as appropriate to the contact/topology. Document group delay and phase. Acoustic propagation is separate from digital algorithmic latency.
- Switch rates at safe boundaries with a validated state projection or bounded transition between preallocated states, preserving pitch, phase/energy and unison behavior. Crossfading two independently evolving instrument states consumes extra resources; reserve capacity and avoid simultaneous mass transitions. If state conversion cannot be validated, hold the rate fixed for the affected live state and change at safe rest/reprepare.
- For modes dropped under load, define energy-consistent fade/reinitialization; never truncate body state during active bridge interaction without stability checks.
- Parallel workers and spatial engine process precisely N host-rate samples per block; internal substep rates are private. Compensate digital latency differences before sample-aligned mixing without deleting intended propagation delays. Future host latency changes handled according to the host API after explicit verification.

### 12.4 Sleep, quality and telemetry

Assign each physical string a state Active / Residual / QuiescentCandidate / Sleeping. Determine eligibility from measured energy and possible coupling. A quiet string coupled to a moving bridge is not safely discarded merely because no key is held. When necessary keep it active at reduced complexity, or maintain a proven coupling-aware wake mechanism with a conservative energy threshold. Reset only after state is negligible under hysteresis and no incoming mechanical excitation requires it. Body state may outlast all held notes.

QualityManager compares smoothed block time/headroom with target CPU budget and xrun signals; use hysteresis, dwell time and bounded changes. Prioritize less audible/released instruments subject to sympathetic constraints. Apply prepared alternatives before hard voice stealing; no arbitrary latest-note priority. Measure accuracy, energy and audibility effects. If overload persists, report it and offer lower preset/buffer or reduced membership; do not silently substitute chorus copies for independent musicians.

Expose charge (% of callback budget), sample rate, negotiated buffer, estimated/driver latency, active strings, quality, and xrun count. No built-in detailed stage profiler requested; separate benchmark scripts instrument waveguides, contacts, bodies, workers and VibeReverb. Scope feed is a preallocated two-channel history or bounded snapshot from the real output; GUI updates independently of sample clock. Prevent scope/monitoring copies from dominating CPU.

## 13. Persistence, schemas and preparation

The formats in use for strings, bodies and instruments, and what the first editors do, are in [PRESETS.md](PRESETS.md).

### 13.1 Definition graph

```mermaid
flowchart LR
    STR[.string.json] --> INS[.instrument.json]
    BOD[.body.json] --> INS
    INS --> ENS[.ensemble.json]
    MIC[.microphones.json] --> ENS
    PER[.performance.json] --> APP[Active session]
    ENS --> APP
    PREF[User preferences] --> APP
```

The proposed microphone extension is the one suggested in the specification; finalize schema before presets proliferate. Standard envelope:

| Field | Contract |
|---|---|
| schema_version | Integer independent of application version; required |
| type | Explicit discriminator matching family of file |
| id | Stable portable id, unique within registry |
| name, description | English descriptive metadata |
| parameters | Typed domain-specific object with explicit units |
| references | Stable ids/portable relative paths, validated against registry |
| provenance | Recommended origin/rights/calibration metadata for applicable data |

Objects:
- String: material, physical geometry/tension, stiffness/loss/dispersion, dynamic behavior and calibration.
- Body: geometry/materials, per-mode frequency/damping/mass-normalization, port participation, radiation readout and provenance.
- Instrument: physical string instances (not just one reference per type), body/common contacts, frets, rules, exciters, pickup configuration, playable ranges.
- Ensemble: sections, stand groups, player IDs, instance overrides, divisi, layout coordinates, room, microphone ref, humanization seed/profile.
- Microphones: array template and overrides, patterns, coordinate system, orientation, gain/delay, mix to stereo.
- Performance: logical control mappings, articulations/keyswitches, expression, fingering constraints, vibrato, style, quality, global humanization and routing definitions.

The following illustrates shape only, not a fixed schema or a playable preset:
```json
{
  "schema_version": 1,
  "type": "instrument",
  "id": "example.instrument",
  "name": "Example definition",
  "references": {
    "body": "example.body"
  },
  "parameters": {
    "strings": [],
    "exciter_types": [],
    "playing_rule_id": "unconfigured"
  }
}
```
An empty strings list is intentionally non-playable; real instrument validation must reject it. No actual preset values are implied.

Write JSON atomically via temp file then replace, preserve unknown extension fields according to version policy, fail clearly on required fields/new unsupported schema, reject non-finite floats and reference cycles. Use locale-independent serialization. No absolute host-specific paths in shareable presets. Cache prepared coefficients separately, keyed to definition hash, Fs, quality, algorithm/schema revision; invalidate referenced dependents. Include source path/rights metadata for acoustical data, no protected data copied without authorization.

### 13.2 Edits and undo/redo

Command objects (SetProperty, AddString, RemovePlayer, MoveMicrophone, AssignArticulation, etc.) operate on a definition snapshot. Validate structural consistency and capacity before generating a prepared transaction. Undo/redo stores inverse commands or immutable before/after snapshots; it restores editable state, not literal past waveform buffers. Active audio reacts to reverted definitions through the same bounded transition as normal edits. Coalesce slider drags into one undo operation, while streaming smoothed previews if safe. File save captures current valid definition, not pending temporary live state. If preparation fails, show explicit failure and keep last valid engine configuration.

Preferences include device IDs/name fallback, sample rate, buffer, MIDI input, mappings, quality/budget, thread count, zoom and last-opened preset paths. Use platform user configuration directory; naming/schema proposed separately. No dependency on a fixed working directory.

## 14. Tkinter and I/O integration

### 14.1 GUI

MainWindow with notebook or page controller, toolbar (new/open/save/undo/redo), status line and virtual keyboard. Six editors:
- String Editor: edit physical dimensions/material/tension, losses, branch switches, preset and calibration diagnostics.
- Body Editor: geometry, mode table with frequency/amplitude/damping and port participation; manual and structural mode tools, gated IR import status.
- Instrument Editor: strings/courses, body, contact profiles, fretboard, tuning, pickup controls; static string visualization.
- Ensemble Editor: member table, sections, divisi, humanization and 2D scene placement.
- Microphone Editor: array templates, mic positioning/height/orientation/pattern, gain/delay and stereo mix.
- Performance Editor: MIDI Learn, keyswitches, gesture mapping, expression, vibrato, styles, quality, CPU settings and per-player controls.

Dark brown/beige theme (suggested #30251d background, #443329 panels, #bf9163 accents, #eedac1 text). Zoom with smaller-screen scroll regions, responsive grid/pane resizing, readable units and no overlap at 800×600. Scope integrated, not detachable, static cord representation not animated. No requirement for horizontal sliders only. Off-main-thread widgets are prohibited: preparation jobs publish status messages and UI polls via Tkinter scheduling. Keyboard/play indicators must represent routed actions and releases; device errors and rejected events are visible, not hidden.

### 14.2 Standalone audio and MIDI

PortAudio through sounddevice adapter, explicit supported device list, selected output, 32–2048 requested frames subject to hardware, selectable sample rate and stereo. Device negotiation may pick a different actual buffer; report actual supported values. Warm prepared simulation before stream open. Sounddevice callback delegates to the engine, copies/converts into the supplied output buffer as needed, and has bounded exception/underrun handling; no GUI or logging I/O in callback.

Use conventional MIDI adapter supporting Note On/Off, CC, pitch bend, pedal messages and panic. One selected external input. Virtual keyboard events can coexist as local logical input, not a second external MIDI device. Device preference saved even when unavailable, with explicit fallback selection; do not silently route to unrelated gear. Dependencies selected for platform support and compatibility. Use headless audio render-block tests without needing actual audio playback or local MIDI.

## 15. Calibration, science and validation

The CalibrationService is preparation/diagnostics, not a second DSP implementation. It runs short controlled physical stimuli and measurements against the same numeric engine. Define reference quantities, allowed data formats (no CSV requirement), validity and calibration provenance.

Pipeline:
1. Validate nominal geometry, material and target frequencies.
2. Initialize effective physical coefficients; estimate achievable range from bounds.
3. Run instrument/string under specified test conditions and estimate fundamental, spectral structure, decay, modal response and energy.
4. Fit selected empirical parameters with bounded optimization, separating identifiability of different effects. Avoid fitting arbitrary spectral partials as a replacement for the waveguide model.
5. Check passivity, solver behavior and tests at multiple pitches/rates; store coefficients and uncertainties with definition and implementation version.
6. Re-test after quality/topology/algorithm changes. No success claim if measurement confidence inadequate.

No IR-derived parallel modal reverb production path before patent review. Authorized isolated measurement data and physical test stimuli suffice for validation. No original musical composition or offline MIDI file generator is required for the calibration/test system.

### 15.1 Test strategy

| Suite | Example invariant or result |
|---|---|
| unit/delay | Integer/fractional timing, wrap, bounds, no alias memory across strings |
| DSP filters | Magnitude/phase, stable poles, reflection boundary fixed/free, passivity within tested domain |
| physical/energy | No unforced energy growth in passive system, correct work at contacts and rotating ports |
| physical/contact | Bow stick-slip regime, pluck release, felt rebound, bounded solver fallback |
| physical/dispersion | Measured partials vary with stiffness, losses and tension consistently |
| coupling | Body response at selected ports, reciprocity if assumed, sympathetic wake and damping |
| pitch | Absolute error < 1 cent under validated conditions, all feasible calibrated notes |
| legato | State continuity and valid fingering, no unphysical impulse at transitions |
| MIDI | Event offsets, keyswitch consumed, overlapping note IDs, CC1 and pedals, overflow recovery |
| ensemble | Independent players, reproducible seed across worker counts, divisi routing, no hidden-player cloning |
| spatial | Delay/distance/right-left, signed microphone patterns, array decodes, dry/early/late energy, common tail |
| blocks/rates | Equivalent result for different block splits within documented numeric tolerance; tested rate/quality switches |
| persistence | Round trip, broken references, duplicate IDs, validation, migration, atomic saves |
| UI | Zoom and 800×600 access, undo/redo, responsive while calibration/preparation runs |
| rt | No avoidable allocation in kernels, no dynamic compile in callback, deadline stats and recoveries |
| cpp parity | Same test fixtures, rates, blocks, seed and events, comparison of energy, pitch, response and gestures |

Use deterministic analytic fixtures and permitted physical measurements. Do not use subjective listening as sole evidence. Validate output for finite samples, DC, clipping, spectral aliasing, transitions, time-domain behavior and passivity. Test stress across limits, invalid files, direction changes, repeated notes/contacts and near-zero damping. Write tests before implementing optimizations; record baselines with machine, OS, compiler/Numba, configuration, commit and tolerances.

### 15.2 Benchmark matrix

Scenarios: soloist, quartet, section of 16 violins, full 46-musician ensemble, piano unisons/pedal sympathy, sensor/receiver-heavy configuration. For each, record actual internal branch count, physical strings, Fs, buffer, quality, thread count, seed, allocation/memory, p95/p99/max block cost, xruns, latency and numerical failure counts. Compare single core vs pool, with dry test backend and inspected VibeReverb, then changes in mode count/sleep/oversampling. Report actual gain/loss, not predictions. Machine-specific acceptance targets will be agreed after benchmark; user requests a good compromise rather than an unmeasured hard guarantee.

## 16. C++ and iPlug2 migration

Reference design keeps definitions, algorithm equations, port conventions, event meaning and tests independent of Python. Native port should implement identical semantics using types appropriate to double precision, explicit state structures, contiguous vectors/pools preallocated during prepare, RAII/owned resources and a suitable native worker scheduler. No Python runtime dependency and no explicit SIMD requirement in initial native version. Preserve reproducible seed algorithm and event ordering; numerical comparison tolerance for compiler differences documented rather than demanding unsupported bitwise equality.

As built (2026-12-27): `docs/PLUGIN.md`. It differs from the proposal below in that instruments come from files prepared by Python, with their coefficients, and in that AVX2 is used by default.

Proposed layout:
- cpp/engine: physical DSP, topology/state, calibration support and renderer.
- cpp/adapters: JSON and VibeReverb integration, device/host bridge.
- cpp/iplug2: parameter/state bridge, plugin UI and formats.
- cpp/tests: shared fixtures and parity suite; architecture supports Python reference cross-check outside runtime.

Host wrapper consumes timestamped events and parameter updates, prepares for sample-rate/max-block changes outside steady callback, receives transport state when needed, emits stereo, declares measured algorithmic latency, and persists preset/session references or portable embedded data as appropriate. Instrument plugin no audio input is a reasonable proposal pending final DAW routing discussion. Do not assume host supports dynamic latency changes; verify iPlug2 and VST3/CLAP APIs during port. UI: visually consistent with Python version, not a requirement to embed Tkinter. Standalone native target uses host/device adapter. Verify toolkit and third-party licenses and plugin distribution rights before release.

## 17. Implementation milestones and acceptance gates

Follow functional specification's validated order. Gates may overlap where dependencies allow but prevent large preset/GUI investments before the physical reference is stable.

| Stage | Architectural deliverable | Gate |
|---|---|---|
| 0 | Investigate public algorithms, claim charts, licenses, real VibeReverb source | Document selected numerical research and restricted paths; no legal claims fabricated |
| 1 | Flat arrays, waveguide kernels, physical definitions, tuning harness | Stable propagation, fractional phase, losses, pitch calibration |
| 2 | Pluck contact and stopped-string constraints | Correct energy/contact and continuity |
| 3 | Mechanical bridge, body modes, multi-string coupling | Discrete passivity and sympathetic response |
| 4 | Bow contact, torsion, gesture trajectories | Stable solver, motion regimes, profiling |
| 5 | Hammer/piano, electric pickups, sustainer plan | Verified contact/transduction behavior |
| 6 | Fingering/legato, articulation, performance | Valid assignment, state continuity |
| 7 | JSON schemas and unified editors | Preset round-trip, 800×600, undo/redo |
| 8 | Conventional MIDI, mapping and device audio | Event correctness, measured latency |
| 9 | Ensemble and workers, divisi, quality/sleep | Independent state, deterministic seed, actual benchmarks |
| 10 | Spatial scene, adapter, microphones | Inspected VibeReverb, common FDN, coherent stereo |
| 11 | Calibrated library, optimization, non-regression | Documented measured results, release review |
| 12 | Native engine and iPlug2 formats | Python/C++ parity, independent standalone/plugin |

## 18. Architecture decisions and unresolved issues (ADR index)

Record each accepted choice in docs/decisions with context, options, chosen algorithm, consequences, validation and patent-check reference. Suggested IDs:

| ID | Proposed/required decision | State |
|---|---|---|
| ADR-001 | One physical engine, immutable definitions and private state | Scope fixed; array layout proposed |
| ADR-002 | Velocity-wave convention, fractional Lagrange and dispersive delay topology | Convention proposed; filter order/passivity validation open |
| ADR-003 | Passive bridge/body multiport with collocated coupling | Candidate from PATENTS.md; discrete integrator and claims open |
| ADR-004 | Physical contact laws and bounded solver | Required model families, exact equations/tolerance unresolved |
| ADR-005 | Manual/structural modal preparation, IR workflow gated | Proposed milestone, pending patent review and calibration format |
| ADR-006 | Conventional MIDI route table and no latest-note priority | Final per-section routing/conflict behavior open |
| ADR-007 | One primary host rate, common coupled instrument internal substep rate first | Proposed; independently adaptive string rates require multirate validation |
| ADR-008 | Permanent grouped workers and deterministic reduction | Proposed; real Python speedup and bounded synchronization unmeasured |
| ADR-009 | Separate direct/early and shared late FDN | Candidate; actual VibeReverb API/algorithm missing |
| ADR-010 | Versioned JSON definitions and portable references | Exact schemas and microphone extension to finalize |
| ADR-011 | Mechanical/empirical calibration, Scala and pitch tests | Measurement methods and VibeOrgan interoperability open |
| ADR-012 | GPL-3.0 and native plugin integration | GPL-3.0-only (2026-12-29); licenses of the libraries reviewed in `PLUGIN.md` |
| ADR-013 | Quality fallback and overrun recovery | Thresholds, memory capacity, machine reference and latency targets open |
| ADR-014 | Virtual pickup output/raw electrical spatial routing | Exact transduction circuits, position conventions, default mix open |

## 19. Development rules

- Read the specification, PATENTS.md and repository AGENTS.md before coding. This document guides structure; changes to requirements need confirmation.
- Keep physics, numerical methods, data schema and UI separate. No per-note sample playback or precomputed whole-instrument additive surrogate for the physical model.
- Document equations, units, discretizations, bounds, known limitations, ownership and tests for each new DSP module.
- Do not silently drop sympathetic coupling, independent player states or longitudinal/torsional features to hit a CPU target. Approved quality reductions must be observable and tested.
- Do not release unreviewed SDN or measured-IR modal workflows. Review claims for actual math/implementation; an alternative's class name is not a legal basis.
- No external proprietary source copy, unsupported license assertion, or claims of realtime performance without benchmarks.
- Every task must preserve valid presets or document migrations and include tests. Keep all source identifiers, comments and technical documentation in English.

**End of architecture.**
