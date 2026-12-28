"""Audio loop of the room reverb (see room_reverb.py for the signal path).

Input lines are written twice, `size` samples apart, so that every read of a block is
contiguous. All state is explicit and each output sample is computed in the same order
whatever the block size.
"""
from __future__ import annotations

import numpy as np
from numba import njit

TINY = 1e-60    # states below this are cleared, to avoid slow denormal numbers


@njit(cache=True, nogil=True)
def write_line(line, size, pos, x, n):
    for i in range(n):
        w = (pos + i) & (size - 1)
        line[w] = line[w + size] = x[i]


@njit(cache=True, nogil=True)
def add_path(line, size, pos, whole, taps, out, n):
    """out += line delayed by `whole` samples and filtered by the 6 taps."""
    a = (pos - whole - 5) & (size - 1)
    t0, t1, t2, t3, t4, t5 = taps[0], taps[1], taps[2], taps[3], taps[4], taps[5]
    x = line[a:a + n + 5]
    for i in range(n):
        out[i] += (t5 * x[i] + t4 * x[i + 1] + t3 * x[i + 2]
                   + t2 * x[i + 3] + t1 * x[i + 4] + t0 * x[i + 5])


@njit(cache=True, nogil=True)
def filter_bands(x, n, coef, state):
    """Biquad cascade in place, transposed direct form II."""
    for k in range(coef.shape[0]):
        b0, b1, b2, a1, a2 = coef[k, 0], coef[k, 1], coef[k, 2], coef[k, 3], coef[k, 4]
        z1, z2 = state[k, 0], state[k, 1]
        for i in range(n):
            y = b0 * x[i] + z1
            z1 = b1 * x[i] - a1 * y + z2
            z2 = b2 * x[i] - a2 * y
            x[i] = y
        state[k, 0] = z1 if abs(z1) > TINY else 0.0
        state[k, 1] = z2 if abs(z2) > TINY else 0.0


@njit(cache=True, nogil=True)
def allpass(x, n, pos, line, delay, g):
    """Schroeder all-pass in place."""
    size = line.shape[0]
    for i in range(n):
        old = line[(pos + i - delay) & (size - 1)]
        v = x[i] + g * old
        line[(pos + i) & (size - 1)] = v if abs(v) > TINY else 0.0
        x[i] = old - g * v


@njit(cache=True, nogil=True)
def mix_lines(v):
    """v <- (H x H) v, H = I - 1 1^T / 2 of order 4: orthogonal, 16 lines."""
    for g in range(0, 16, 4):
        s = 0.5 * (v[g] + v[g + 1] + v[g + 2] + v[g + 3])
        for j in range(4):
            v[g + j] -= s
    for j in range(4):
        s = 0.5 * (v[j] + v[j + 4] + v[j + 8] + v[j + 12])
        for g in range(0, 16, 4):
            v[g + j] -= s


@njit(cache=True, nogil=True)
def fdn(left, right, n, pos, lines, delay, coef, state, sign, io_gain, turn_depth, turn_step):
    """Feedback delay network, in place.

    Even lines take and give the left signal, odd lines the right one. Outputs are read
    from the lines, before the matrix (VibeReverb docs/PATENTS.md, US 8,345,887).
    Before the matrix, each pair of lines is turned by a slowly varying angle (Schlecht and
    Habets 2015): the loop stays lossless, but its resonances never settle.
    coef: [section, 5, line], state: [section, 2, line].
    """
    size = lines.shape[1]
    v = lines[:, 0].copy()
    count = lines.shape[0]
    cos, sin = np.ones(count // 2), np.zeros(count // 2)
    for i in range(n):
        if i == 0 or (pos + i) % 16 == 0:       # the angle barely moves in 16 samples
            step = (pos + i) // 16
            for j in range(count // 2):
                angle = turn_depth * np.sin(2.39996 * j + turn_step[j] * step)
                cos[j], sin[j] = np.cos(angle), np.sin(angle)
        for j in range(count):
            v[j] = lines[j, (pos + i - delay[j]) & (size - 1)]
        for k in range(coef.shape[0]):
            for j in range(count):
                x = v[j]
                y = coef[k, 0, j] * x + state[k, 0, j]
                state[k, 0, j] = coef[k, 1, j] * x - coef[k, 3, j] * y + state[k, 1, j]
                state[k, 1, j] = coef[k, 2, j] * x - coef[k, 4, j] * y
                v[j] = y
        a = b = 0.0
        for j in range(0, count, 2):
            a += sign[j] * v[j]
            b += sign[j + 1] * v[j + 1]
        for j in range(count // 2):
            x, y = v[2 * j], v[2 * j + 1]
            v[2 * j] = cos[j] * x - sin[j] * y
            v[2 * j + 1] = sin[j] * x + cos[j] * y
        mix_lines(v)
        w = (pos + i) & (size - 1)
        for j in range(0, count, 2):
            x = v[j] + sign[j] * io_gain * left[i]
            y = v[j + 1] + sign[j + 1] * io_gain * right[i]
            lines[j, w] = x if abs(x) > TINY else 0.0
            lines[j + 1, w] = y if abs(y) > TINY else 0.0
        left[i] = a * io_gain
        right[i] = b * io_gain
    for k in range(coef.shape[0]):
        for m in range(2):
            for j in range(count):
                if abs(state[k, m, j]) < TINY:
                    state[k, m, j] = 0.0


@njit(cache=True, nogil=True)
def process(
    sources, out, frames, chunk, levels,
    # direct and image paths
    direct_whole, direct_taps, image_whole, image_taps, image_class, class_coef, mix,
    # early diffuse field
    field_delay, field_gain, field_group, field_coef,
    # late reverb
    late_delay, late_gain, late_coef, in_delay, in_gain, out_delay, out_gain,
    fdn_delay, fdn_coef, fdn_sign, fdn_gain, turn_depth, turn_step, spread_low, spread_high, crossover,
    # state
    pos, source_lines, class_state, field_line, field_state, late_line, late_state,
    in_lines, out_lines, fdn_lines, fdn_state, cross_state,
    # scratch
    bus, field, wet, work, heard,
):
    source_size = source_lines.shape[1] // 2
    line_size = field_line.shape[0] // 2
    done = 0
    while done < frames:
        n = min(chunk, frames - done)
        p = pos[0]
        out[:, done:done + n] = 0.0
        bus[:] = 0.0
        field[:] = 0.0
        work[:] = 0.0
        # --- each source, then each microphone: direct sound and images ----------
        for s in range(sources.shape[0]):
            x = sources[s, done:done + n]
            line = source_lines[s]
            write_line(line, source_size, p, x, n)
            for i in range(n):
                work[0, i] += x[i]
        # heard: what one microphone gets, by class of reflection, the direct sound last.
        classes = bus.shape[1]
        for m in range(mix.shape[0]):
            heard[:] = 0.0
            for s in range(sources.shape[0]):
                line = source_lines[s]
                if levels[0] != 0.0:
                    add_path(line, source_size, p, direct_whole[s, m], direct_taps[s, m], heard[classes], n)
                for k in range(image_whole.shape[2]):
                    add_path(line, source_size, p, image_whole[s, m, k], image_taps[s, m, k], heard[image_class[s, k]], n)
            for side in range(2):
                g = mix[m, side]
                if g != 0.0:
                    for i in range(n):
                        out[side, done + i] += g * heard[classes, i]
                    for c in range(classes):
                        for i in range(n):
                            bus[side, c, i] += g * heard[c, i]
        for m in range(2):
            for i in range(n):
                out[m, done + i] *= levels[0]
            for c in range(bus.shape[1]):
                filter_bands(bus[m, c], n, class_coef[c], class_state[m, c])
                for i in range(n):
                    out[m, done + i] += levels[1] * bus[m, c, i]
        # --- early diffuse field: two groups of taps on the sum of the sources --
        for i in range(n):
            work[1, i] = work[0, i]
        filter_bands(work[1], n, field_coef, field_state)
        write_line(field_line, line_size, p, work[1], n)
        for t in range(field_delay.shape[0]):
            a = (p - field_delay[t]) & (line_size - 1)
            x = field_line[a:a + n]
            y = field[field_group[t]]
            g = field_gain[t]
            for i in range(n):
                y[i] += g * x[i]
        # --- late reverb: one network for every source ---------------------------
        write_line(late_line, line_size, p, work[0], n)
        a = (p - late_delay) & (line_size - 1)
        for i in range(n):
            work[0, i] = late_line[a + i] * late_gain
        filter_bands(work[0], n, late_coef, late_state)
        for m in range(2):
            for i in range(n):
                wet[m, i] = work[0, i]
            for k in range(4):
                allpass(wet[m], n, p, in_lines[m, k], in_delay[m, k], in_gain)
        fdn(wet[0], wet[1], n, p, fdn_lines, fdn_delay, fdn_coef, fdn_state, fdn_sign, fdn_gain,
            turn_depth, turn_step)
        for i in range(n):
            # Sum and difference of the groups: two uncorrelated channels.
            wet[0, i] = levels[2] * (wet[0, i] + field[0, i] + field[1, i])
            wet[1, i] = levels[2] * (wet[1, i] + field[0, i] - field[1, i])
        for m in range(2):
            for k in range(2):
                allpass(wet[m], n, p, out_lines[m, k], out_delay[m, k], out_gain)
        # --- coherence of the two microphones, below and above the crossover -----
        for i in range(n):
            for m in range(2):
                cross_state[m] += crossover * (wet[m, i] - cross_state[m])
                if abs(cross_state[m]) < TINY:
                    cross_state[m] = 0.0
            for m in range(2):
                acc = 0.0
                for j in range(2):
                    low = cross_state[j]
                    acc += spread_low[m, j] * low + spread_high[m, j] * (wet[j, i] - low)
                out[m, done + i] += acc
        pos[0] = p + n
        done += n
