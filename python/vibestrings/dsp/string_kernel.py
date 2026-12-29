"""Coupled waveguide kernel: N strings x 2 transverse axes on one modal body.

Convention (ARCHITECTURE.md 6.3): v = a + b, F = Z0 (a - b), with a the velocity
wave arriving at the bridge and b the wave leaving it. Each line is split at the
contact point. The nut reflection and all loop filters are lumped at the nut:

    contact --R1(d)--> bridge --L1(d)--> contact --N2(t)--> -[AP_1..AP_M, loss] --N3(e)--> contact

N2(t) is a fractional delay read directly in the line. Tension variation shortens
it. String elongation is the sum of squared arriving waves over one round trip, so
it follows the mean stretch; ripple at twice the string frequency is not modelled.

The bow touches the string over its width, as groups of hairs one sample of travel apart.
Each group adds its force to the waves passing under it, in the lines themselves. N3 is
there so that the groups on the nut side find the waves that come back from the nut.

The bow can travel along the string: its hair is then shared among the groups anew at each
sample. A finger that only touches the string is a resistance at any point of it, spread on
two samples. The stopped end can move: its speed adds to the wave that the nut sends back.

A bowed string also carries torsional waves, as surface speed: the bow turns the string
as well as pushing it. They reflect at both ends with losses and do not reach the body.

A hammer is a free mass that touches one to three strings through its felt. Its speed and
the forces on all its strings are solved together, at the same sample.

A string can also carry waves along its length, driven by the stretch of its transverse
motion (`axial_step`). They push the bridge through a given share and take no energy back.

The vibration along the plate can do the same (`sideways`): the bridge is rigid for it, so it lasts
as long as the string alone, and a share of its force still shakes the body.

All state is passed explicitly, so results do not depend on the block size.
"""
from __future__ import annotations

import numpy as np
from numba import njit

IDLE, PULLING, RELEASING = 0, 1, 2
SOLVER_STEPS = 60
HAMMER_CLEAR = 1e-3       # m, distance at which a hammer that falls back is forgotten


@njit(cache=True, nogil=True, inline="always")
def lagrange5(d, h):
    """Six taps of the order-5 Lagrange interpolator, delay d in [2, 3]."""
    a0, a1, a2, a3, a4, a5 = d, d - 1.0, d - 2.0, d - 3.0, d - 4.0, d - 5.0
    h[0] = -a1 * a2 * a3 * a4 * a5 / 120.0
    h[1] = a0 * a2 * a3 * a4 * a5 / 24.0
    h[2] = -a0 * a1 * a3 * a4 * a5 / 12.0
    h[3] = a0 * a1 * a2 * a4 * a5 / 12.0
    h[4] = -a0 * a1 * a2 * a3 * a5 / 24.0
    h[5] = a0 * a1 * a2 * a3 * a4 / 120.0


@njit(cache=True, nogil=True, fastmath=True)
def filtered(coef, history, n, x):
    """One sample of a filter of n coefficients. A function of its own: only here can the sum be reordered."""
    acc = 0.0
    for m in range(1, n):
        acc += coef[m] * history[m - 1]
    for m in range(n - 1, 0, -1):
        history[m] = history[m - 1]
    history[0] = x
    return acc + coef[0] * x


@njit(cache=True, nogil=True)
def contact_law(d, u, k, p, h):
    if d <= 0.0:
        return 0.0
    return max(0.0, k * d**p * (1.0 + h * u))


@njit(cache=True, nogil=True)
def solve_contact(d0, free, mobility, half_t, k, p, h):
    """Solve F = law(d, u), u = free - mobility F, d = d0 + half_t u.

    law - F decreases with F, so [0, law(F=0)] brackets the only root. Newton
    steps, with bisection when a step leaves the bracket or shrinks it too little.
    Returns (F, steps); steps = SOLVER_STEPS + 1 reports a failure, with F the
    lower bracket, which can only under-estimate the force.
    """
    lo, hi = 0.0, contact_law(d0 + half_t * free, free, k, p, h)
    if hi <= 0.0:
        return 0.0, 0
    f = 0.0
    g = hi
    width = hi
    for step in range(1, SOLVER_STEPS + 1):
        u = free - mobility * f
        d = d0 + half_t * u
        slope = -1.0
        if d > 0.0 and 1.0 + h * u > 0.0:
            slope -= mobility * k * d**(p - 1.0) * (p * half_t * (1.0 + h * u) + d * h)
        f -= g / slope
        if not (lo < f < hi) or (step % 3 == 0 and hi - lo > 0.25 * width):
            f = 0.5 * (lo + hi)
        if step % 3 == 0:
            width = hi - lo
        u = free - mobility * f
        g = contact_law(d0 + half_t * u, u, k, p, h) - f
        if g > 0.0:
            lo = f
        else:
            hi = f
        if abs(g) <= 1e-11 * (1.0 + f) or hi - lo <= 1e-12 * (1.0 + hi):
            return f, step
    return lo, SOLVER_STEPS + 1


@njit(cache=True, nogil=True)
def solve_hammer(speed, pushed, ext, u_old, back, mobility, n, half_t, inverse_mass, k, p, h, force):
    """Hammer speed at the end of the sample, and the force on each of its n strings.

    Trapezoidal rule: vp = speed - half_t inverse_mass (pushed + sum(force)), with `pushed`
    the sum of the forces of the sample before. back: speed of each string without force.
    The forces grow with vp, so vp + half_t inverse_mass sum(force(vp)) does too, and there
    is one solution, between the two values taken as bracket. Returns (vp, steps).
    """
    a = half_t * inverse_mass
    hi = speed - a * pushed
    lo = vp = top = hi
    worst = 0
    for step in range(1, SOLVER_STEPS + 1):
        total, slope = 0.0, 1.0
        for i in range(n):
            free = vp - back[i]
            force[i], used = solve_contact(ext[i] + half_t * u_old[i], free, mobility[i],
                                           half_t, k, p, h)
            worst = max(worst, used)
            total += force[i]
            u = free - mobility[i] * force[i]
            d = ext[i] + half_t * (u_old[i] + u)
            if force[i] > 0.0 and d > 0.0:
                g = k * d**(p - 1.0) * (p * half_t * (1.0 + h * u) + d * h)
                slope += a * g / (1.0 + mobility[i] * g)
        gap = vp + a * total - hi
        if abs(gap) <= 1e-12 * (1.0 + abs(hi) + a * total):
            return vp, max(worst, step)
        if step == 1:
            lo = vp - gap
        elif gap > 0.0:
            top = vp
        else:
            lo = vp
        vp -= gap / slope
        if not (lo <= vp <= top) or step % 8 == 0:
            vp = 0.5 * (lo + top)
    return vp, SOLVER_STEPS + 1


@njit(cache=True, nogil=True)
def solve_bow(pull, mobility, limit, shared, force, n):
    """Friction forces of n groups of hairs, for one sample. Returns (sum, steps).

    Group k slips at pull[k] - mobility[k] force[k] - shared * sum(force): `shared` is the
    twist of the string, felt by all. It sticks if that can be zero with
    |force[k]| <= limit[k]; otherwise the force is the limit, against the slip. For a
    given sum each force is known, and falls when the sum grows, so there is one solution.
    """
    lo = hi = 0.0
    for k in range(n):
        lo -= limit[k]
        hi += limit[k]
    total = 0.0
    for step in range(1, SOLVER_STEPS + 1):
        acc, slope = 0.0, 1.0
        for k in range(n):
            f = (pull[k] - shared * total) / mobility[k]
            if f > limit[k]:
                f = limit[k]
            elif f < -limit[k]:
                f = -limit[k]
            else:
                slope += shared / mobility[k]
            force[k] = f
            acc += f
        gap = acc - total
        if abs(gap) <= 1e-10 * (1.0 + abs(total)):
            return total, step
        if gap > 0.0:
            lo = max(lo, total)
        else:
            hi = min(hi, total)
        total += gap / slope          # exact once the sticking groups are known
        if not (lo <= total <= hi) or step % 4 == 0:
            total = 0.5 * (lo + hi)
    return acc, SOLVER_STEPS + 1


@njit(cache=True, nogil=True, inline="always")
def wrap(i, size):
    """Index in a circular line, for i less than one length outside. Faster than a modulo."""
    return i + size if i < 0 else i - size if i >= size else i


@njit(cache=True, nogil=True, fastmath=True)
def stretch_cells(history, r, middle, half, cells, scale, square):
    """Fill square[c] with scale * (slope of the string)^2, mean over cell c from the bridge.

    history [r]: waves that reached the bridge, middle: the one whose slope is centred. The
    string at a distance of d samples holds the wave that arrives in d samples and the
    one that left d samples ago, so the picture is half a period late.
    """
    start = 0
    for c in range(cells):
        stop = (c + 1) * half // cells
        acc = 0.0
        for d in range(start, stop):         # unsigned: no negative index to look for, so whole vectors are read
            x = history[r, np.uint64(middle + d)] + history[r, np.uint64(middle - d)]
            acc += x * x
        square[c] = scale * acc / (stop - start)
        start = stop


# The modes of a body, whose sums may be taken in any order: several modes at a time in one instruction.

@njit(cache=True, nogil=True, fastmath={"reassoc", "contract"})
def along_modes(ports_t, j, x):
    """What port j sees of a quantity of each mode."""
    total = 0.0
    for k in range(x.shape[0]):
        total += ports_t[j, k] * x[k]
    return total


@njit(cache=True, nogil=True, fastmath={"reassoc", "contract"})
def push_modes(f_mode, ports_t, j, force):
    for k in range(f_mode.shape[0]):
        f_mode[k] += ports_t[j, k] * force


@njit(cache=True, nogil=True, fastmath={"reassoc", "contract"})
def move_modes(f_mode, v_hist, cf, q, v, f_old, radiation, velocity_radiation, fs):
    """One sample of the modes under their forces; returns the pressure at 1 m."""
    rad = late = 0.0
    half_dt = 0.5 / fs
    for k in range(v.shape[0]):
        vn = v_hist[k] + cf[k] * f_mode[k]
        rad += radiation[k] * (vn - v[k])
        late += velocity_radiation[k] * 0.5 * (vn + v[k])
        q[k] += half_dt * (vn + v[k])
        v[k] = vn
        f_old[k] = f_mode[k]
    return rad * fs + late


@njit(cache=True, nogil=True, fastmath={"reassoc", "contract"})
def move_modes_stereo(f_mode, v_hist, cf, q, v, f_old, radiation, velocity_radiation, side_radiation, fs):
    """The same, with the difference between the microphones."""
    rad = late = across = 0.0
    half_dt = 0.5 / fs
    for k in range(v.shape[0]):
        vn = v_hist[k] + cf[k] * f_mode[k]
        change, mean = vn - v[k], 0.5 * (vn + v[k])
        rad += radiation[k] * change
        late += velocity_radiation[k] * mean
        across += side_radiation[0, k] * change * fs + side_radiation[1, k] * mean
        q[k] += half_dt * (vn + v[k])
        v[k] = vn
        f_old[k] = f_mode[k]
    return rad * fs + late, across


@njit(cache=True, nogil=True)
def axial_step(r, wave, history, write, half, cells, scale, keep, old, square, near, away):
    """One sample of the waves along the string of row r; returns the change of tension at the bridge, N.

    Tension: T = EA (du/dx + slope^2 / 2). Each cell of one sample of travel adds the change of
    EA slope^2 / 2 to the waves going both ways, half each. Both ends are fixed
    and send the waves back with the gain `keep`.
    """
    span = 2 * half + 1
    history[r, write] = history[r, write + span] = wave
    stretch_cells(history, r, write + 1 + half, half, cells, scale, square)
    at_bridge, at_nut = near[r, 0], away[r, cells - 1]
    for c in range(cells - 1):
        near[r, c] = near[r, c + 1]
    for c in range(cells - 1, 0, -1):
        away[r, c] = away[r, c - 1]
    near[r, cells - 1], away[r, 0] = keep * at_nut, keep * at_bridge
    for c in range(cells):
        x = 0.5 * (square[c] - old[r, c])
        near[r, c] += x
        away[r, c] += x
        old[r, c] = square[c]
    return at_bridge + keep * at_bridge


@njit(cache=True, nogil=True)
def spread_hair(share, place, half, nut_gap, bridge_gap, first, last):
    """Share of the bow force on each group, for hair centred `place` samples from the contact point.

    first, last: groups that had a share. Returns those that may have one now.
    """
    centre = share.shape[0] // 2
    half = max(half, 0.5)
    share[first:last] = 0.0
    first = max(0, centre + int(np.floor(max(-nut_gap, place - half - 0.5))))
    last = min(share.shape[0], centre + int(np.ceil(min(bridge_gap, place + half + 0.5))) + 1)
    total = 0.0
    for g in range(first, last):
        x = g - centre
        if -nut_gap <= x <= bridge_gap:
            share[g] = max(0.0, min(x + 0.5, place + half) - max(x - 0.5, place - half))
            total += share[g]
    if total == 0.0:                         # all the hair is beyond an end: the nearest group takes it
        first = centre + (-nut_gap if place < 0 else bridge_gap)
        share[first] = 1.0
        return first, first + 1
    for g in range(first, last):
        share[g] /= total
    return first, last


@njit(cache=True, nogil=True)
def in_use(x):
    """First and last + 1 of the values that are not zero."""
    first, last = 0, x.shape[0]
    while first < last and x[first] == 0.0:
        first += 1
    while last > first and x[last - 1] == 0.0:
        last -= 1
    return first, last


@njit(cache=True, nogil=True)
def rub(place, rho, s, axes, at, size, dist, nut_gap, r1, l1, n2, n3):
    """Light finger on string s, `place` samples from the contact point: a resistance 2 Z0 rho."""
    whole = int(np.floor(place))
    for k in range(2):
        x = place - whole
        x = rho * (x if k else 1.0 - x)
        x /= 1.0 + x
        o = whole + k
        if o == 0 or x == 0.0:                       # the contact point has its own damper
            continue
        for j in range(2 * s, 2 * s + axes):
            if o > 0:
                a = x * (r1[j, wrap(at - o, size)] + l1[j, wrap(at - dist + o, size)])
                r1[j, wrap(at - o, size)] -= a
                l1[j, wrap(at - dist + o, size)] -= a
            else:
                a = x * (n2[j, wrap(at + o, size)] + n3[j, wrap(at - nut_gap - o, size)])
                n2[j, wrap(at + o, size)] -= a
                n3[j, wrap(at - nut_gap - o, size)] -= a


@njit(cache=True, nogil=True)
def render(
    n, fs,
    # prepared, per string
    z0, dist, far_delay, ap_coef, ap_m, loss, loss_n, period, stretch,
    # prepared, body
    cv, cq, cf, ports, radiation, velocity_radiation, side_radiation, solve, drive,
    # the same joint solution in matrix form, for many strings: the ports that move, their
    # place on the bridge (strings of one key share theirs) and their share of the impedance
    # there, then per place: impedance, participations, their transpose and `solve`
    moving, place, place_share, place_z, move_ports, move_ports_t, move_solve,
    # state
    pos, r1, l1, n2, ap_state, loss_hist, square, square_sum, smooth,
    q, v, f_old, stage, ext, u_old, fade, damper, damper_target,
    # active gesture, per string:
    # normal_x, normal_y, speed, K, p, h, force, release samples
    gesture,
    # prepared torsion, per string: impedance, delay to the bridge and back,
    # speed ratio to transverse waves, gain and pole of the reflection at the nut
    torsion,
    # bow: samples between the contact point and the last group on the nut side, share of
    # the hair in each group (string, group; the middle one is the contact point, higher
    # ones are nearer the bridge), hair damping and stiffness of the whole width, friction against temperature and its step, friction along the
    # hair and its grain, contact heat at 1 N (C, G0, G1), direction per string
    nut_gap, share, hair_r, hair_k, friction, friction_step, hair, grain, heat, bow_dir,
    # state: contact temperature and hair stretch per group, hair travelled, torsional lines (bridge, nut), nut filter
    # and flag of strings bowed so far
    n3, temperature, hair_x, travel, tors_b, tors_n, tors_lp, bowed,
    # controls, per string and sample: bow speed, bow force, delay added by the finger
    bow_speed, bow_force, bend,
    # travel of the bow, per string and sample: samples from the contact point towards the bridge
    # (nan: the hair stays as in `share`); empty if no bow moves. Then half the width of the hair
    # and the last group on the bridge side, per string
    bow_place, hair_half, bridge_gap,
    # speed of the stopped end [2 string + axis, sample], m/s; empty if no end moves
    end_speed,
    # finger that touches the string, per string: samples from the contact point towards the
    # bridge, resistance (state) and its target
    touch_at, touch, touch_target,
    # hammers, one row per hammer: strings struck (-1: none), then mass, K, p, h
    hammer_strings, hammer,
    # state per hammer: 1 while it moves freely or touches, speed, force of the sample before
    hammer_on, hammer_v, hammer_f,
    # state per string: share of the wave absorbed per round trip by a wide damper, and its target
    absorb, absorb_target,
    # number of vibration axes computed, per string: 1 leaves out the one along the plate
    axes,
    # first of the strings computed at twice the rate (ns: none)
    fast,
    # state per string: 1 while it is not computed, its lines empty; samples before a damped
    # string is put to rest
    resting, rest_in,
    # waves along the strings, one row per string that has them: string, half period, cells, place on
    # the bridge, then EA / (2 c^2), gain at the ends, share of the force felt by the bridge
    # and coefficient of the high-pass on it;
    # mobility between the places of the bridge over one sample
    axial, axial_law, move_mobility,
    # strings whose vibration along the plate pushes the bridge without being moved by it, one row each: string, place
    # on the bridge; then force on the bridge / arriving wave (N s/m)
    sideways, sideways_law,
    # state per row: 1 once struck, write index, waves arrived at the bridge (twice in a row),
    # slow part of the force, squared slopes, waves towards the bridge and away from it
    axial_on, axial_at, axial_history, axial_slow, axial_square, axial_near, axial_away,
    # pickups, one row per coil and string: string, first sample read (from the contact point,
    # positive towards the bridge) and weights of the samples
    read_string, read_first, read_weight,
    # electromagnetic sustainer, one row per string: string, first sample sensed, first sample
    # driven (counted as above), then weights [row, coil, sample] and
    # gain, noise, filter coefficients (high-pass, sensing coil, driving coil)
    sus, sus_weight, sus_law,
    # largest force per string and sample; polarity per string (0: device never there)
    sus_limit, sus_polarity,
    # state per row: slow part, sensed velocity, force; state of the noise generator
    sus_state, sus_seed,
    # diagnostics: contact solves not converged, tension limiter hits, max steps
    counters,
    # outputs
    out_body, out_bridge, out_side,
    # velocity seen by each row of the pickups, [row, axis, sample]
    out_read,
):
    ns = z0.shape[0]
    ports_n = 2 * ns
    modes = v.shape[0]
    size = r1.shape[1]
    taps = np.empty(6)
    groups = share.shape[1]
    centre = groups // 2
    pull, mobility = np.empty(groups), np.empty(groups)
    limits, group_force = np.empty(groups), np.empty(groups)
    active = np.empty(groups, np.int64)
    # Per string: groups that have hair, groups that are warm or have their hair stretched.
    hair_from, hair_to = np.zeros(ns, np.int64), np.zeros(ns, np.int64)
    warm_from, warm_to = np.zeros(ns, np.int64), np.zeros(ns, np.int64)
    for s in range(ns):
        if bowed[s]:
            hair_from[s], hair_to[s] = in_use(share[s])
            first, last = in_use(temperature[s])
            k, g = in_use(hair_x[s])
            if last == first:
                first, last = k, g
            elif g > k:
                first, last = min(first, k), max(last, g)
            warm_from[s], warm_to[s] = first, last
    dt = 1.0 / fs
    a_in = np.zeros(ports_n)
    vb = np.zeros(ports_n)
    # Strings that are computed in this call: with a whole keyboard, most of them rest.
    awake, awake_slow = np.empty(ns, np.int64), 0
    count = 0
    for s in range(ns):
        if not resting[s]:
            awake[count] = s
            count += 1
            awake_slow += s < fast
    awake_all = count
    strikes, strikes_n = np.empty(hammer_on.shape[0], np.int64), 0
    for g in range(hammer_on.shape[0]):
        if hammer_on[g]:
            strikes[strikes_n] = g
            strikes_n += 1
    hist = np.empty(ports_n)
    force_b = np.empty(ports_n)
    f_mode = np.empty(modes)
    v_hist = np.empty(modes)
    ports_t = ports.T.copy()
    many = moving.shape[0]
    stereo = side_radiation.shape[1] > 0
    places = place_z.shape[0]
    twice, drop, v_move = np.empty(places), np.empty(places), np.empty(places)
    f_move, pushed = np.empty(places), np.zeros(places)
    along = np.empty(axial_square.shape[1])
    arriving = np.zeros((ns, 2, 2))
    far = np.empty(ns)
    open_ = np.empty(ns)
    struck = np.zeros(ns)
    ham_back, ham_mob, ham_force = np.empty(3), np.empty(3), np.empty(3)
    ham_ext, ham_u = np.empty(3), np.empty(3)
    for i in range(n):
        now_at = pos[0]
        slow_at, fast_at = now_at % size, 2 * now_at % size
        # FAST strings take two steps for one of the body: they feel the bridge velocity
        # held over both, and the body feels the mean of their two forces. The work given
        # on one side is exactly the work received on the other. The first step comes
        # before the bridge, which needs the wave of the second.
        for part in range(0 if fast < ns else 1, 3):
            if part == 1:
                # --- bridge: joint solution of all ports and body modes -------------
                for one in range(awake_all):
                    s = awake[one]
                    for j in range(2 * s, 2 * s + axes[s]):
                        if s < fast:
                            a_in[j] = r1[j, wrap(slow_at - dist[s], size)]
                        else:               # mean of the two samples, see FAST strings above
                            a_in[j] = 0.5 * (r1[j, wrap(fast_at - dist[s], size)]
                                             + r1[j, wrap(wrap(fast_at + 1, size) - dist[s], size)])
                for k in range(modes):
                    v_hist[k] = cv[k] * v[k] - cq[k] * q[k] + cf[k] * f_old[k]
                if many:                    # vb = 2a + solve (hist - 2a), as drive = 2 (1 - solve)
                    np.dot(move_ports_t, v_hist, drop)
                    for j in range(places):         # a: mean wave of the strings of the place
                        twice[j] = 0.0
                    for j in range(many):
                        twice[place[j]] += 2.0 * place_share[j] * a_in[moving[j]]
                    for j in range(places):
                        drop[j] -= twice[j]
                    push = False
                    for r in range(axial.shape[0]):
                        s = axial[r, 0]
                        if not axial_on[r] or resting[s]:
                            continue
                        if not push:
                            push = True
                            pushed[:] = 0.0
                        x = axial_step(
                            r, a_in[2 * s], axial_history, axial_at[r], axial[r, 1], axial[r, 2],
                            axial_law[r, 0], axial_law[r, 1], axial_square, along,
                            axial_near, axial_away)
                        axial_slow[r] += axial_law[r, 3] * (x - axial_slow[r])
                        pushed[axial[r, 3]] += axial_law[r, 2] * (x - axial_slow[r])
                        axial_at[r] = wrap(axial_at[r] + 1, 2 * axial[r, 1] + 1)
                    for r in range(sideways.shape[0]):
                        s = sideways[r, 0]
                        if resting[s]:
                            continue
                        if not push:
                            push = True
                            pushed[:] = 0.0
                        pushed[sideways[r, 1]] += sideways_law[r] * a_in[2 * s + 1]
                    if push:
                        for j in range(places):
                            for m in range(places):
                                drop[j] += move_mobility[j, m] * pushed[m]
                    np.dot(move_solve, drop, v_move)
                    for j in range(places):
                        f_move[j] = -place_z[j] * v_move[j]
                        v_move[j] += twice[j]
                    for j in range(many):   # the places that cannot move keep their speed of 0
                        vb[moving[j]] = v_move[place[j]]
                    if push:
                        for j in range(places):
                            f_move[j] += pushed[j]
                    np.dot(move_ports, f_move, f_mode)
                else:
                    for j in range(ports_n):
                        hist[j] = along_modes(ports_t, j, v_hist)
                    for j in range(ports_n):
                        acc = 0.0
                        for m in range(ports_n):
                            acc += solve[j, m] * hist[m] + drive[j, m] * a_in[m]
                        vb[j] = acc
                tot = 0.0
                for j in range(ports_n):
                    force_b[j] = z0[j >> 1] * (2.0 * a_in[j] - vb[j])
                for one in range(awake_all):
                    s = awake[one]
                    if resting[s]:
                        continue            # at rest: what leaves is lost, as in the damper
                    for j in range(2 * s, 2 * s + axes[s]):
                        if s < fast:
                            l1[j, slow_at] = vb[j] - a_in[j]
                        else:
                            k = wrap(fast_at + 1, size)
                            l1[j, fast_at] = vb[j] - r1[j, wrap(fast_at - dist[s], size)]
                            l1[j, k] = vb[j] - r1[j, wrap(k - dist[s], size)]
                for j in range(0, ports_n, 2):
                    tot += force_b[j]
                out_bridge[i] = tot
                if not many:
                    f_mode[:] = 0.0
                    for j in range(ports_n):
                        if force_b[j] != 0.0:
                            push_modes(f_mode, ports_t, j, force_b[j])
                if stereo:
                    out_body[i], out_side[i] = move_modes_stereo(
                        f_mode, v_hist, cf, q, v, f_old, radiation, velocity_radiation, side_radiation, fs)
                else:
                    out_body[i] = move_modes(f_mode, v_hist, cf, q, v, f_old, radiation, velocity_radiation, fs)
            if part == 2:
                first, last, p, t = 0, awake_slow, now_at, dt
            else:
                first, last, p, t = awake_slow, awake_all, 2 * now_at + part, 0.5 * dt
            if first == last:
                continue
            at = p % size
            damp_c = 1.0 - np.exp(-t / 0.004)
            # --- strings: nut filters and waves reaching the contact point --------
            for one in range(first, last):
                s = awake[one]
                if resting[s]:
                    continue
                damper[s] += damp_c * (damper_target[s] - damper[s])
                absorb[s] += damp_c * (absorb_target[s] - absorb[s])
                open_[s] = 1.0 / (1.0 + damper[s] / (2.0 * z0[s]))
                # Mean elongation -> shorter round trip (see stretch in simulator).
                j = 2 * s
                idx = p % period[s]
                if idx == 0:                      # exact refresh, no drift
                    acc = 0.0
                    for m in range(period[s]):
                        acc += square[s, m]
                    square_sum[s] = acc
                k = wrap(at - dist[s], size)
                now = r1[j, k] * r1[j, k] + r1[j + 1, k] * r1[j + 1, k]
                square_sum[s] += now - square[s, idx]
                square[s, idx] = now
                # The window is one period at rest, not at the raised pitch: smooth
                # over two periods, or the leftover ripple can pump energy in.
                smooth[s] += (square_sum[s] - smooth[s]) / (2.0 * period[s])
                shift = stretch[s] * smooth[s]
                floor = 3.0 + nut_gap[s]
                limit = min(0.08 * period[s], far_delay[s] + bend[s, i] - floor)
                if shift > limit:
                    shift = limit
                    counters[1] += 1
                delay = max(floor, far_delay[s] + bend[s, i] - max(0.0, shift))
                whole = int(np.floor(delay)) - 2
                lagrange5(delay - whole, taps)
                for ax in range(axes[s]):
                    j = 2 * s + ax
                    x = 0.0
                    for m in range(6):
                        x += taps[m] * n2[j, wrap(at - whole - m, size)]
                    for m in range(ap_m[s]):      # allpass, transposed form II
                        a1, a2 = ap_coef[s, m, 0], ap_coef[s, m, 1]
                        y = a2 * x + ap_state[j, m, 0]
                        ap_state[j, m, 0] = a1 * (x - y) + ap_state[j, m, 1]
                        ap_state[j, m, 1] = x - a2 * y
                        x = y
                    acc = loss[s, 0] * x
                    for m in range(loss_n[s] - 1, 0, -1):
                        loss_hist[j, m] = loss_hist[j, m - 1]
                        acc += loss[s, m] * loss_hist[j, m]
                    loss_hist[j, 0] = x
                    n3[j, at] = -acc * (1.0 - absorb[s])        # rigid nut
                    if end_speed.shape[1] > 0:                  # or an end that is moved
                        n3[j, at] += end_speed[j, i]
                    arriving[s, ax, 0] = n3[j, wrap(at - nut_gap[s], size)]
                    arriving[s, ax, 1] = l1[j, wrap(at - dist[s], size)]
                far[s] = delay
            # --- hammers ----------------------------------------------------------
            for one in range(strikes_n):
                g = strikes[one]
                if not hammer_on[g] or (hammer_strings[g, 0] < fast) != (part == 2):
                    continue
                count = 0
                while count < 3 and hammer_strings[g, count] >= 0:
                    s = hammer_strings[g, count]
                    ham_back[count] = open_[s] * (
                        gesture[s, 0] * (arriving[s, 0, 0] + arriving[s, 0, 1])
                        + gesture[s, 1] * (arriving[s, 1, 0] + arriving[s, 1, 1]))
                    ham_mob[count] = open_[s] / (2.0 * z0[s])
                    ham_ext[count], ham_u[count] = ext[s], u_old[s]
                    count += 1
                hammer_v[g], steps = solve_hammer(
                    hammer_v[g], hammer_f[g], ham_ext, ham_u, ham_back, ham_mob, count, 0.5 * t,
                    1.0 / hammer[g, 0], hammer[g, 1], hammer[g, 2], hammer[g, 3], ham_force)
                if steps > SOLVER_STEPS:
                    counters[0] += 1
                elif steps > counters[2]:
                    counters[2] = steps
                hammer_f[g] = 0.0
                gone = hammer_v[g] < 0.0
                for k in range(count):
                    s = hammer_strings[g, k]
                    u = hammer_v[g] - ham_back[k] - ham_mob[k] * ham_force[k]
                    ext[s] += 0.5 * t * (u + u_old[s])
                    u_old[s] = u
                    struck[s] = ham_force[k]
                    hammer_f[g] += ham_force[k]
                    gone = gone and ext[s] < -HAMMER_CLEAR
                if gone:                                  # caught by the action
                    hammer_on[g] = 0
            # --- finger, pick and bow, then waves leaving the contact point -------
            for one in range(first, last):
                s = awake[one]
                if resting[s]:
                    continue
                gate = 0.0
                if stage[s] == PULLING:
                    gate = 1.0
                elif stage[s] == RELEASING:
                    gate = 0.5 * (1.0 + np.cos(np.pi * fade[s]))
                zz = 2.0 * z0[s]
                qd = open_[s]
                delay = far[s]
                force, struck[s] = struck[s], 0.0
                nx, ny = gesture[s, 0], gesture[s, 1]
                if gate > 0.0:
                    vin = (nx * (arriving[s, 0, 0] + arriving[s, 0, 1])
                           + ny * (arriving[s, 1, 0] + arriving[s, 1, 1]))
                    vp = gesture[s, 2] if stage[s] == PULLING else 0.0
                    free = vp - qd * vin
                    force, steps = solve_contact(
                        ext[s] + 0.5 * t * u_old[s], free, qd / zz, 0.5 * t,
                        gate * gesture[s, 3], gesture[s, 4], gesture[s, 5])
                    if steps > SOLVER_STEPS:
                        counters[0] += 1
                    elif steps > counters[2]:
                        counters[2] = steps
                    u = free - force * qd / zz
                    ext[s] += 0.5 * t * (u + u_old[s])
                    u_old[s] = u
                fb = ft = 0.0            # force at the contact point, over the whole width
                if bowed[s]:
                    # Torsional waves reaching the bow, from the bridge and from the nut.
                    zt = 2.0 * torsion[s, 0]
                    # Way from the bow to the bridge and back; the rest is on the nut side.
                    moved = 0.0
                    if bow_place.shape[1] > 0 and not np.isnan(bow_place[s, i]):
                        moved = 2.0 * bow_place[s, i]
                    d = max(1.0, torsion[s, 1] - moved / torsion[s, 2])
                    whole = int(d)
                    from_b = -((1.0 - d + whole) * tors_b[s, wrap(at - whole, size)]
                               + (d - whole) * tors_b[s, wrap(at - whole - 1, size)])
                    d = max(1.0, (delay + torsion[s, 5] + moved) / torsion[s, 2])
                    whole = int(d)
                    x = ((1.0 - d + whole) * tors_n[s, wrap(at - whole, size)]
                         + (d - whole) * tors_n[s, wrap(at - whole - 1, size)])
                    tors_lp[s] = torsion[s, 3] * x + torsion[s, 4] * tors_lp[s]
                    from_n = -tors_lp[s]
                    normal = bow_force[s, i]
                    if normal > 0.0 and gate == 0.0:
                        if bow_place.shape[1] > 0 and not np.isnan(bow_place[s, i]):
                            hair_from[s], hair_to[s] = spread_hair(
                                share[s], bow_place[s, i], hair_half[s], nut_gap[s], bridge_gap[s], hair_from[s], hair_to[s])
                        if warm_from[s] == warm_to[s]:
                            warm_from[s], warm_to[s] = hair_from[s], hair_to[s]
                        else:
                            warm_from[s] = min(warm_from[s], hair_from[s])
                            warm_to[s] = max(warm_to[s], hair_to[s])
                        speed = bow_speed[s, i]
                        travel[s] += speed * t
                        twist = from_b + from_n
                        count = 0
                        for g in range(hair_from[s], hair_to[s]):
                            w = share[s, g]
                            if w <= 0.0:
                                continue
                            o = g - centre               # samples towards the bridge
                            vin = 0.0
                            for ax in range(axes[s]):
                                j = 2 * s + ax
                                if o == 0:
                                    a = qd * (arriving[s, ax, 0] + arriving[s, ax, 1])
                                elif o > 0:
                                    a = r1[j, wrap(at - o, size)] + l1[j, wrap(at - dist[s] + o, size)]
                                else:
                                    a = n3[j, wrap(at - nut_gap[s] - o, size)] + n2[j, wrap(at + o, size)]
                                vin += bow_dir[s, ax] * a
                            # Friction: different hairs, so another place in the profile.
                            x = travel[s] / grain + 997.0 * g
                            whole = int(np.floor(x))
                            x -= whole
                            rough = ((1.0 - x) * hair[whole % hair.shape[0]]
                                     + x * hair[(whole + 1) % hair.shape[0]])
                            x = temperature[s, g] / friction_step
                            whole = min(int(x), friction.shape[0] - 2)
                            x = min(x - whole, 1.0)
                            mu = rough * ((1.0 - x) * friction[whole] + x * friction[whole + 1])
                            # Hair: spring and damper in parallel, backward Euler.
                            d = w * (hair_r + t * hair_k)
                            pull[count] = speed + w * hair_k * hair_x[s, g] / d - vin - twist
                            mobility[count] = (qd if o == 0 else 1.0) / zz + 1.0 / d
                            limits[count] = mu * w * normal
                            active[count] = g
                            count += 1
                        ft, steps = solve_bow(pull, mobility, limits, 1.0 / zt, group_force, count)
                        if steps > SOLVER_STEPS:
                            counters[0] += 1
                        elif steps > counters[2]:
                            counters[2] = steps
                        # Area ~ force: C and mean flux scale with it, conduction with radius.
                        root = np.sqrt(normal)
                        for k in range(count):
                            g = active[k]
                            w = share[s, g]
                            f = group_force[k]
                            slip = pull[k] - mobility[k] * f - ft / zt
                            d = w * (hair_r + t * hair_k)
                            hair_x[s, g] += t * (f - w * hair_k * hair_x[s, g]) / d
                            loss_g = (heat[1] * root
                                      + heat[2] * normal / np.sqrt(root) * np.sqrt(abs(slip)))
                            temperature[s, g] = (
                                (heat[0] * normal * temperature[s, g] + t * abs(f * slip) / w)
                                / (heat[0] * normal + t * loss_g))
                            o = g - centre
                            if o == 0:
                                fb = f
                                continue
                            for ax in range(axes[s]):
                                j = 2 * s + ax
                                x = f * bow_dir[s, ax] / zz
                                if o > 0:
                                    r1[j, wrap(at - o, size)] += x
                                    l1[j, wrap(at - dist[s] + o, size)] += x
                                else:
                                    n3[j, wrap(at - nut_gap[s] - o, size)] += x
                                    n2[j, wrap(at + o, size)] += x
                    else:
                        for g in range(warm_from[s], warm_to[s]):      # hair off the string
                            temperature[s, g] *= 1.0 - damp_c
                            if temperature[s, g] < 1e-9:               # cold: no need to compute it
                                temperature[s, g] = 0.0
                            hair_x[s, g] = 0.0
                    tors_b[s, at] = from_n + ft / zt
                    tors_n[s, at] = from_b + ft / zt
                for ax in range(axes[s]):
                    j = 2 * s + ax
                    fa = force * (nx if ax == 0 else ny) + fb * bow_dir[s, ax]
                    vs = qd * (arriving[s, ax, 0] + arriving[s, ax, 1] + fa / zz)
                    r1[j, at] = vs - arriving[s, ax, 1]
                    n2[j, at] = vs - arriving[s, ax, 0]
                touch[s] += damp_c * (touch_target[s] - touch[s])
                if touch[s] > 1e-6:
                    rub(touch_at[s], touch[s] / zz, s, axes[s], at, size, dist[s], nut_gap[s], r1, l1, n2, n3)
                if stage[s] == PULLING and force >= gesture[s, 6]:
                    stage[s] = RELEASING
                    fade[s] = 0.0
                elif stage[s] == RELEASING:
                    fade[s] += 1.0 / gesture[s, 7]
                    if fade[s] >= 1.0:
                        stage[s] = IDLE
                if rest_in[s] > 0:
                    rest_in[s] -= 1
                    if rest_in[s] == 0 and stage[s] == IDLE:
                        resting[s] = 1
                        square_sum[s] = smooth[s] = tors_lp[s] = 0.0
                        square[s] = 0.0
                        tors_b[s] = 0.0
                        tors_n[s] = 0.0
                        for j in (2 * s, 2 * s + 1):
                            r1[j] = 0.0
                            l1[j] = 0.0
                            n2[j] = 0.0
                            n3[j] = 0.0
                            ap_state[j] = 0.0
                            loss_hist[j] = 0.0
        # --- pickups: velocity of the strings, read only -----------------------
        for r in range(read_string.shape[0]):
            s = read_string[r]
            for ax in range(axes[s]):
                j = 2 * s + ax
                acc = 0.0
                for m in range(read_weight.shape[1]):
                    w = read_weight[r, m]
                    if w == 0.0:
                        continue
                    o = read_first[r] + m
                    if o >= 0:
                        a = r1[j, wrap(slow_at - o, size)] + l1[j, wrap(slow_at - dist[s] + o, size)]
                    else:
                        a = n2[j, wrap(slow_at + o, size)] + n3[j, wrap(slow_at - nut_gap[s] - o, size)]
                    acc += w * a
                out_read[r, ax, i] = acc
        # --- sustainer: hears one place, pushes another from the next sample on --
        for r in range(sus.shape[0]):
            s = sus[r, 0]
            if sus_polarity[s] == 0.0:
                continue
            j = 2 * s
            acc = 0.0
            for m in range(sus_weight.shape[2]):
                w = sus_weight[r, 0, m]
                if w == 0.0:
                    continue
                o = sus[r, 1] + m
                if o >= 0:
                    a = r1[j, wrap(slow_at - o, size)] + l1[j, wrap(slow_at - dist[s] + o, size)]
                else:
                    a = n2[j, wrap(slow_at + o, size)] + n3[j, wrap(slow_at - nut_gap[s] - o, size)]
                acc += w * a
            # Even noise, from a congruential generator: the same at each run.
            sus_seed[r] = (sus_seed[r] * 1103515245 + 12345) % 2147483648
            acc += sus_law[r, 1] * 3.4641 * (sus_seed[r] / 2147483648.0 - 0.5)
            sus_state[r, 0] += sus_law[r, 2] * (acc - sus_state[r, 0])
            sus_state[r, 1] += sus_law[r, 3] * (acc - sus_state[r, 0] - sus_state[r, 1])
            x = sus_limit[s, i] * np.tanh(sus_polarity[s] * sus_law[r, 0] * sus_state[r, 1])
            sus_state[r, 2] += sus_law[r, 4] * (x - sus_state[r, 2])
            f = sus_state[r, 2] / (2.0 * z0[s])
            for m in range(sus_weight.shape[2]):
                w = sus_weight[r, 1, m]
                if w == 0.0:
                    continue
                o = sus[r, 2] + m
                if o > 0:
                    r1[j, wrap(slow_at - o, size)] += w * f
                    l1[j, wrap(slow_at - dist[s] + o, size)] += w * f
                elif o == 0:
                    r1[j, slow_at] += w * f
                    n2[j, slow_at] += w * f
                else:
                    n2[j, wrap(slow_at + o, size)] += w * f
                    n3[j, wrap(slow_at - nut_gap[s] - o, size)] += w * f
        pos[0] = now_at + 1
