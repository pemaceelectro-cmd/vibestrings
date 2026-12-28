"""Room reverb: a simplified VibeReverb, shared by all the sources of a scene.

    source k --+--> direct sound ------------------------------> microphones
               +--> 24 image sources --> 7 reflection filters -> microphones
               +--> sum --+--> early diffuse field --(+)--> all-pass, coherence --> microphones
                          +--> delay, colour, all-pass --> FDN --^

Written from the VibeReverb 1.6.0 sources (GPL v3, same author): ReverbEngine, Fdn,
EarlyDiffuse, EarlyReflections. The room gives everything: delays, levels, decay.
docs/ALGORITHMS.md lists what was left out.

Sources are pressures at 1 m in Pa. Each microphone gives the pressure where it is, in Pa, and goes to the
left and right outputs with its two gains and its delay (microphone.py). The diffuse part is computed once for
the two outputs, whatever the number of microphones.
Changing the room, a position or a microphone means preparing a new reverb.
"""
from __future__ import annotations

import numpy as np

from ..dsp import band_filter, fractional_delay
from . import reverb_kernel
from .microphone import diffuse_outputs, stereo_array
from .paths import CLASS_HITS, IMAGES, image_sources

CHUNK = 64
NEAR = 0.25                     # m, 1/r is held constant closer than this
DECAY = np.log(1e6)             # nepers of energy in one reverberation time
LINES = 16
LINE_MS = (11.0, 41.0)          # shortest and longest line, before scaling to the room
FDN_SCALE = (0.25, 6.0)
IN_MS = ((3.1, 4.7, 7.3, 11.3), (3.7, 5.3, 8.1, 12.1))
OUT_MS = ((1.7, 4.3), (2.3, 5.1))
IN_GAIN, OUT_GAIN = 0.45, 0.5
TURN_DEPTH, TURN_RATE = 1.2, 2.0   # rad, Hz: rotation of the pairs of lines
FIELD_SPACING, FIELD_GROWTH = 0.4e-3, 0.006     # s, share of the tap time
FIELD_MAX = 1.6                 # s


def _allpass_spread(gain, delay_ms, rate):
    """Energy gain of an all-pass on a field decaying at `rate` nepers per second."""
    g2, x = gain * gain, np.exp(rate * np.asarray(delay_ms) * 1e-3)
    return np.prod(g2 + (1 - g2) ** 2 * x / np.maximum(1 - g2 * x, 0.1))


def _is_prime(n):
    return n > 1 and all(n % d for d in range(2, int(n ** 0.5) + 1))


def _line_lengths(scale, fs):
    """Distinct primes, evenly spread in log time, dealt across the groups of 4."""
    lengths, last = np.zeros(LINES, np.int64), 1
    for j, ms in enumerate(np.geomspace(*LINE_MS, LINES)):
        last = max(int(ms * 1e-3 * scale * fs), last + 1)
        while not _is_prime(last):
            last += 1
        lengths[(j % 4) * 4 + j // 4] = last
    return lengths


def _power_of_two(n):
    return 1 << int(np.ceil(np.log2(n)))


def field_taps():
    """Fixed random taps, the same in every room: spacing around 0.4 ms at first, growing with time.

    (times in s, spacings in s, signs, group 0 or 1). The plug-in has a copy of them: `python -m vibestrings.plugin.room_taps`.
    """
    rng = np.random.default_rng(1)
    times, spacings, t = [], [], rng.random() * FIELD_SPACING
    while t < FIELD_MAX:
        spacing = FIELD_SPACING + FIELD_GROWTH * t
        times.append(t)
        spacings.append(spacing)
        t += spacing * (0.5 + rng.random())
    sign = rng.choice([-1.0, 1.0], len(times))
    # One tap of each pair in each group, in random order.
    group = (np.arange(len(times)) + np.repeat(rng.integers(0, 2, len(times)), 2)[:len(times)]) % 2
    return np.array(times), np.array(spacings), sign, group


class RoomReverb:
    """Prepared coefficients and state for fixed sources, microphones and room.

    positions: [source, xyz] in metres. microphones: from `Setup.microphones` or `stereo_array`.
    levels: linear gains of the direct sound, image reflections and diffuse sound; all 1
    is the physical balance.
    """

    def __init__(self, room, positions, microphones, fs, levels=(1.0, 1.0, 1.0)):
        self.room, self.fs = room, float(fs)
        self.microphones = tuple(microphones)
        self.positions = np.atleast_2d(np.asarray(positions, float))
        self.levels = np.array(levels, float)
        if not self.microphones:
            raise ValueError("at least one microphone is needed")
        for p in [*self.positions, *(m.position for m in self.microphones)]:
            if not all(0 < u < d for u, d in zip(p, room.size)):
                raise ValueError(f"position {tuple(p)} is outside the room")
        self.rt60 = room.rt60()
        self.mid_rt60 = float(np.exp(np.mean(np.log(self.rt60[2:5]))))  # 500 Hz to 2 kHz
        self._prepare_paths()
        self._prepare_late()
        self._prepare_field()
        self._prepare_coherence()
        self._prepared = (
            self.direct_whole, self.direct_taps, self.image_whole, self.image_taps,
            self.image_class, self.class_coef, self.mix,
            self.field_delay, self.field_gain, self.field_group, self.field_coef,
            self.late_delay, self.late_gain, self.late_coef,
            self.in_delay, IN_GAIN, self.out_delay, OUT_GAIN,
            self.fdn_delay, self.fdn_coef, self.fdn_sign, np.sqrt(2 / LINES),
            self.turn_depth, self.turn_step,
            self.spread_low, self.spread_high, self.crossover)
        self.reset()

    # --- contract of ARCHITECTURE.md 11.2 -----------------------------------------

    def describe_capabilities(self):
        return {"paths": ("direct", "early", "late"), "sources": len(self.positions),
                "receivers": len(self.microphones), "outputs": 2, "sample_rate": self.fs}

    def reported_latency_samples(self):
        """Algorithmic latency. The travel time of sound in the room is not latency."""
        return 0

    def process(self, sources, out, frames=None):
        """Read [source, frame], write [left/right, frame] in place."""
        frames = sources.shape[1] if frames is None else frames
        if (sources.shape[0] != len(self.positions) or out.shape[0] != 2
                or min(sources.shape[1], out.shape[1]) < frames):
            raise ValueError("buffer shapes do not match the prepared scene")
        reverb_kernel.process(sources, out, frames, CHUNK, self.levels, *self._prepared,
                              *self._state, *self._scratch)

    def reset(self):
        """Silence: clear every line and filter."""
        sections = band_filter.SECTIONS
        classes = len(CLASS_HITS)
        ap_size = _power_of_two(max(self.in_delay.max(), self.out_delay.max()) + 1)
        fdn_size = _power_of_two(self.fdn_delay.max() + 1)
        source_size = _power_of_two(self.image_whole.max() + CHUNK + 6)
        line_size = _power_of_two(max(self.late_delay, self.field_delay.max(initial=0)) + CHUNK)
        self._state = (
            np.zeros(1, np.int64), np.zeros((len(self.positions), 2 * source_size)),
            np.zeros((2, classes, sections, 2)),
            np.zeros(2 * line_size), np.zeros((sections, 2)),
            np.zeros(2 * line_size), np.zeros((sections, 2)),
            np.zeros((2, 4, ap_size)), np.zeros((2, 2, ap_size)),
            np.zeros((LINES, fdn_size)), np.zeros((sections, 2, LINES)), np.zeros(2))
        self._scratch = (np.zeros((2, classes, CHUNK)), np.zeros((2, CHUNK)),
                         np.zeros((2, CHUNK)), np.zeros((2, CHUNK)), np.zeros((classes + 1, CHUNK)))

    def render(self, sources, tail=0.0):
        """Offline helper: whole signals in, [2, frame] out, with `tail` seconds added."""
        x = np.atleast_2d(np.asarray(sources, float))
        x = np.pad(x, ((0, 0), (0, int(tail * self.fs))))
        out = np.zeros((2, x.shape[1]))
        self.process(np.ascontiguousarray(x), out)
        return out

    # --- preparation ----------------------------------------------------------------

    def _taps(self, points, mic, gain):
        """Whole delay and 6 interpolation taps from points to a microphone."""
        path = points - np.asarray(mic.position)
        distance = np.linalg.norm(path, axis=-1)
        direction = path / np.maximum(distance, 1e-9)[:, None]
        delay = np.maximum((distance / self.room.sound_speed + mic.delay) * self.fs, fractional_delay.D_MIN)
        whole = np.floor(delay - fractional_delay.D_MIN).astype(np.int64)
        gain = gain * mic.gain(direction) / np.maximum(distance, NEAR)
        taps = np.array([g * fractional_delay.lagrange(d) for g, d in zip(gain, delay - whole)])
        return whole, taps

    def _prepare_paths(self):
        count, mics = len(self.positions), len(self.microphones)
        self.mix = np.array([m.mix for m in self.microphones], float)
        self.direct_whole = np.zeros((count, mics), np.int64)
        self.direct_taps = np.zeros((count, mics, fractional_delay.TAPS))
        self.image_whole = np.zeros((count, mics, IMAGES), np.int64)
        self.image_taps = np.zeros((count, mics, IMAGES, fractional_delay.TAPS))
        self.image_class = np.zeros((count, IMAGES), np.int64)
        # The diffuse field is heard from one place and with one delay: those of the microphones, weighted by the energy
        # that each one brings.
        weight = np.array([m.diffuse_energy * np.sum(np.square(m.mix)) for m in self.microphones])
        weight = weight / weight.sum() if weight.sum() > 0 else np.full(mics, 1 / mics)
        centre = weight @ np.array([m.position for m in self.microphones], float)
        self.desk_delay = int(round(float(weight @ [m.delay for m in self.microphones]) * self.fs))
        second = []         # travel times of the order-2 images
        for s, position in enumerate(self.positions):
            images, self.image_class[s], order = image_sources(position, self.room.size)
            specular = (1 - self.room.scattering) ** (order / 2)
            second.append(np.linalg.norm(images - centre, axis=1)[order == 2])
            for m, mic in enumerate(self.microphones):
                whole, taps = self._taps(position[None], mic, np.ones(1))
                self.direct_whole[s, m], self.direct_taps[s, m] = whole[0], taps[0]
                self.image_whole[s, m], self.image_taps[s, m] = self._taps(images, mic, specular)
        speed = self.room.sound_speed
        self.mixing_time = float(np.median(second)) / speed
        # The diffuse field is shared: it starts when the direct sound of the farthest
        # source arrives there.
        self.field_start = np.linalg.norm(self.positions - centre, axis=1).max() / speed
        loss = 10 * np.log10(1 - self.room.absorption())
        self.class_coef = np.array([band_filter.design(np.dot(hits, loss), self.fs)
                                    for hits in CLASS_HITS])

    def _colour(self, seconds):
        """Filter of a field that decayed for `seconds`, relative to the mid bands."""
        return band_filter.design(-60 * seconds * (1 / self.rt60 - 1 / self.mid_rt60), self.fs)

    def _prepare_late(self):
        room, fs = self.room, self.fs
        base_mean = np.mean(np.geomspace(*LINE_MS, LINES)) * 1e-3
        scale = np.clip(room.mean_free_path / room.sound_speed / base_mean, *FDN_SCALE)
        self.fdn_delay = _line_lengths(scale, fs)
        self.fdn_coef = np.stack(
            [band_filter.design(-60 * m / (fs * self.rt60), fs, limit_loop=True)
             for m in self.fdn_delay], axis=-1)
        self.fdn_sign = np.where(np.arange(LINES) // 2 % 2, -1.0, 1.0)
        # A slightly different rate for each pair, per step of 16 samples.
        self.turn_depth = TURN_DEPTH
        self.turn_step = 2 * np.pi * TURN_RATE * (1 + 0.29 * np.arange(8) / 16) * 16 / fs
        to_samples = lambda ms: np.round(np.array(ms) * 1e-3 * fs).astype(np.int64)
        self.in_delay, self.out_delay = to_samples(IN_MS), to_samples(OUT_MS)
        # First output of the network at the median arrival of the order-2 images.
        shortest = self.fdn_delay.min() / fs
        self.late_delay = int(max(0.0, self.mixing_time - shortest) * fs)
        # Diffuse field of a source of unit pressure at 1 m: 4 pi c / V per second. The
        # network gives 1 / (sum of the lines) per sample for a unit of energy. The
        # all-passes only delay the sound: their spread is compensated.
        self.field_energy = 4 * np.pi * room.sound_speed / (room.volume * fs)
        rate = DECAY / self.mid_rt60
        spread = (np.mean([_allpass_spread(IN_GAIN, ms, rate) for ms in IN_MS])
                  * np.mean([_allpass_spread(OUT_GAIN, ms, rate) for ms in OUT_MS]))
        start = self.late_delay / fs + np.log(spread) / rate
        level = np.sqrt(self.field_energy * self.fdn_delay.sum() * np.exp(-rate * start))
        self.late_gain = level / np.sqrt(2)     # the sum feeds both sides of the network
        self.late_coef = self._colour(max(0.0, start))

    def _field_envelope(self, t):
        """Energy per sample left out by the images, until the network takes over."""
        n = t * self.room.sound_speed / self.room.mean_free_path    # mean reflections
        s = self.room.scattering
        q = 1 - s
        specular = np.exp(-n * s)
        rendered = np.exp(-n) * (1 + n * q + 0.5 * (n * q) ** 2)
        share = 1 - specular + np.maximum(0, specular - rendered) * min(1.0, s / 0.05)
        shortest, longest = self.fdn_delay.min() / self.fs, self.fdn_delay.max() / self.fs
        fade_length = 0.035 + 0.25 * (longest - shortest)
        fade_start = min(self.late_delay / self.fs + shortest, FIELD_MAX - fade_length)
        x = np.clip((t - fade_start) / fade_length, 0, 1)
        return (self.field_energy * np.exp(-DECAY * t / self.mid_rt60) * share
                * np.cos(np.pi / 2 * x) ** 2 * (t >= self.field_start))

    def _prepare_field(self):
        """The taps of the early diffuse field, with the energy that the room gives to each."""
        times, spacings, sign, group = field_taps()
        energy = self._field_envelope(times) * spacings * self.fs
        used = energy > 1e-12 * energy.max()     # taps past the hand-over are dropped
        self.field_delay = np.round(times[used] * self.fs).astype(np.int64)
        self.field_gain = (sign * np.sqrt(energy))[used]
        self.field_group = group[used].astype(np.int64)
        total = energy.sum()
        centroid = float(times @ energy / total) if total > 0 else 0.0
        self.field_coef = self._colour(centroid)

    def _prepare_coherence(self):
        """Mix two uncorrelated signals so that they match the two outputs in a diffuse field."""
        speed, mics = self.room.sound_speed, self.microphones
        apart = [np.linalg.norm(np.subtract(a.position, b.position)) + speed * abs(a.delay - b.delay)
                 for k, a in enumerate(mics) for b in mics[k + 1:]]
        # Two regions meet where k d = 1 for the closest microphones: those farther apart share nothing in either.
        distance = min((d for d in apart if d > 0.01), default=0.01)
        corner = np.clip(speed / (2 * np.pi * distance), 50.0, 5000.0)

        def matrix(f):
            energy = diffuse_outputs(mics, f, speed)
            own = np.sqrt(np.maximum(np.diag(energy), 0.0))
            c = energy[0, 1] / (own[0] * own[1]) if own.min() > 1e-9 * own.max() else 0.0
            c = np.clip(c, -0.999, 0.999)
            # Symmetric square root: both sides get the same share of each signal.
            p, m = np.sqrt((1 + c) / 2), np.sqrt((1 - c) / 2)
            return own[:, None] * np.array([[p + m, p - m], [p - m, p + m]]) / np.sqrt(2)

        self.spread_low, self.spread_high = matrix(0.5 * corner), matrix(np.pi * corner)
        self.crossover = 1 - np.exp(-2 * np.pi * corner / self.fs)
        self.late_delay += self.desk_delay
        self.field_delay += self.desk_delay


def place(room, positions, distance_ratio=0.45, height=1.5, kind="ORTF", fs=48000, **kw):
    """Reverb with a stereo array on the axis of the room, at a share of its length."""
    array = stereo_array((room.width / 2, distance_ratio * room.length, height), kind)
    return RoomReverb(room, positions, array, fs, **kw)
