"""One stiff string above a fingerboard, on a grid of points along its length.

The waveguide of `string_kernel` lumps the stiffness of the string near the nut, so it does not know
where the string is close to the finger. Here every point has its place, and can hit the board or a fret.

Points are counted from the stop (0) to the bridge (n). Explicit centred differences in time:

    rho u_tt = T u_xx - EI u_xxxx - losses + forces

The stop can move: the points stay evenly spread between it and the bridge.
"""
from __future__ import annotations

import numpy as np
from numba import njit

from .string_kernel import IDLE, PULLING, RELEASING, SOLVER_STEPS, solve_contact

STRIKING = 3              # a thumb thrown at the string
AWAY = 1e-3               # m, distance at which it is forgotten


@njit(cache=True, nogil=True, inline="always")
def surface(x, length, end, relief):
    """Height of the board (m, negative: hollow) at x from the bridge. It is straight at both ends."""
    u = min(1.0, max(0.0, (length - x) / (length - end)))
    return -4.0 * relief * u * (1.0 - u)


@njit(cache=True, nogil=True)
def clearances(clear, n, length, board):
    """Free height under each point. Returns the number of points that are above the board.

    board: length of the open string, end of the board from the bridge, height of the string at the
    nut and at the bridge, relief.
    """
    full, end, nut, bridge, relief = board[0], board[1], board[2], board[3], board[4]
    foot = nut if length > full - 1e-6 else surface(length, full, end, relief)
    h = length / n
    count = 0
    for i in range(1, n):
        x = length - i * h
        if x < end:
            break
        clear[i] = max(0.0, foot + (bridge - foot) * i / n - surface(x, full, end, relief))
        count = i
    return count


@njit(cache=True, nogil=True, fastmath=True)
def advance(u, old, new, lap, lap_old, lag, share, keep, n, tension, bend, air, inner):
    """One step of all the inner points of one axis, without the point forces.

    lag [relaxation, link]: part of the strain that the material has already followed.
    """
    lap[0] = lap[n] = 0.0
    for i in range(1, n):
        lap[i] = u[i + 1] - 2.0 * u[i] + u[i - 1]
    for i in range(1, n):
        new[i] = (2.0 * u[i] - (1.0 - air) * old[i] + tension * lap[i]
                  - bend * (lap[i + 1] - 2.0 * lap[i] + lap[i - 1])
                  + inner * (lap[i] - lap_old[i])) / (1.0 + air)
    for r in range(share.shape[0]):
        g, a = tension * share[r] / (1.0 + air), keep[r]
        b = 0.5 * (1.0 - a)
        row = lag[r]
        for i in range(n):
            row[i] = a * row[i] + b * (u[i + 1] - u[i] + old[i + 1] - old[i])
        for i in range(1, n):
            new[i] += g * (lap[i] - row[i] + row[i - 1])
    for i in range(1, n):
        lap_old[i] = lap[i]


@njit(cache=True, nogil=True)
def push(new, at, n, amount):
    """Add a displacement shared by the two points around `at`."""
    i = min(max(int(at), 0), n - 1)
    a = at - i
    if i > 0:
        new[i] += (1.0 - a) * amount
    if i + 1 < n:
        new[i + 1] += a * amount


@njit(cache=True, nogil=True)
def speed(new, u, at, n, dt):
    i = min(max(int(at), 0), n - 1)
    a = at - i
    return ((1.0 - a) * (new[i] - u[i]) + a * (new[i + 1] - u[i + 1])) / dt


@njit(cache=True, nogil=True)
def width(at, n):
    """Sum of the squared shares of the two points around `at` that are free."""
    i = min(max(int(at), 0), n - 1)
    a = at - i
    return (0.0 if i == 0 else (1.0 - a) ** 2) + (0.0 if i + 1 >= n else a * a)


@njit(cache=True, nogil=True)
def render(
    steps, dt, n, per_sample,
    # string: density, tension at rest, EI, EA, air loss (1/s), inner loss (m^2/s)
    rho, tension, stiffness, axial, air_loss, inner_loss,
    # relaxations of the material: [open or stopped, relaxation] and what each keeps per step
    share, keep, stopped,
    # length per output sample, height and side of the stop per output sample
    length, stop_at,
    # board, see `clearances`; stiffness of the contact (N/m per metre) and friction; 0: no contact
    board, hard, rub,
    # frets: places from the bridge (none: no fret) and stiffness of the contact, N/m; height of the wood below them
    frets, metal, below,
    # body: per mode, and participations [mode, axis]
    cv, cq, cf, ports,
    # places from the bridge: plucking, light finger; places read
    pluck_place, touch_place, read_place, read_share,
    # gesture as in `string_kernel`: normal x, y, speed, K, p, h, force, release steps; for a thumb, its speed (state) and
    # its mass take the places of the speed and the force
    gesture,
    # state
    u, old, lap_old, lag, q, v, f_old,
    # stage, compression, speed of the compression, fade, hand, its target, light finger, its target
    stage, hold,
    counters, out,
):
    new, lap = np.zeros(n + 1), np.zeros(n + 1)
    clear, seen = np.zeros(n + 1), -1.0
    above = 0
    modes = len(cv)
    lands = 1.0 - np.exp(-dt / 0.004)
    free = np.zeros(2)
    h = 1.0
    for i in range(steps):
        now = i // per_sample
        if length[now] != seen:
            seen = length[now]
            h = seen / n
            above = clearances(clear, n, seen, board) if hard > 0.0 or len(frets) else 0
        # Stretch of the whole string, felt at once along it.
        stretch = 0.0
        for ax in range(2):
            w = u[ax]
            for k in range(n):
                stretch += (w[k + 1] - w[k]) ** 2
        t_now = tension + axial * stretch / (2.0 * h * seen)
        c1, c2 = t_now * dt * dt / (rho * h * h), stiffness * dt * dt / (rho * h**4)
        kind = 1 if stopped[now] else 0
        point = dt / (rho * h)                       # speed given by 1 N on one point in one step
        hold[4] += lands * (hold[5] - hold[4])
        hold[6] += lands * (hold[7] - hold[6])
        at, touched = (seen - pluck_place) / h, (seen - touch_place) / h
        for k in range(modes):
            f_old[k, 1] = cv[k] * v[k] - cq[k] * q[k] + cf[k] * f_old[k, 0]
            f_old[k, 0] = 0.0
        for ax in range(2):
            w = u[ax]
            advance(w, old[ax], new, lap, lap_old[ax], lag[ax], share[kind], keep, n, c1, c2, air_loss * dt,
                    2.0 * inner_loss * dt / (h * h))
            bridge = t_now * (w[n - 1] - w[n]) / h - stiffness * lap[n - 1] / h**3
            for k in range(modes):
                f_old[k, 0] += ports[k, ax] * bridge
            new[0], new[n] = stop_at[ax, now], w[n]
            if hold[6] > 1e-6:                       # finger that only touches
                m = point * width(touched, n)
                x = speed(new, w, touched, n, dt)
                push(new, touched, n, -dt * point * hold[6] * x / (1.0 + hold[6] * m))
            # `old` becomes the new position; the two are exchanged below
            for k in range(n + 1):
                old[ax, k] = new[k]
        # Finger or pick, and the hand that stops the string
        m = point * width(at, n)
        eased = 1.0 / (1.0 + hold[4] * m)
        for ax in range(2):
            free[ax] = speed(old[ax], u[ax], at, n, dt)
        gate, force = 0.0, 0.0
        if stage[0] == STRIKING:
            gap = gesture[2] - eased * (gesture[0] * free[0] + gesture[1] * free[1])
            force, used = solve_contact(hold[1] + 0.5 * dt * hold[2], gap, eased * m + dt / gesture[6], 0.5 * dt, gesture[3], gesture[4], gesture[5])
            if used > SOLVER_STEPS:
                counters[0] += 1
            x = gap - (eased * m + dt / gesture[6]) * force
            hold[1] += 0.5 * dt * (x + hold[2])
            hold[2] = x
            gesture[2] -= dt * force / gesture[6]
            if gesture[2] < 0.0 and hold[1] < -AWAY:
                stage[0] = IDLE
        elif stage[0] == PULLING:
            gate = 1.0
        elif stage[0] == RELEASING:
            gate = 0.5 * (1.0 + np.cos(np.pi * hold[3]))
        if gate > 0.0:
            vin = gesture[0] * free[0] + gesture[1] * free[1]
            gap = (gesture[2] if stage[0] == PULLING else 0.0) - eased * vin
            force, used = solve_contact(hold[1] + 0.5 * dt * hold[2], gap, eased * m, 0.5 * dt, gate * gesture[3], gesture[4], gesture[5])
            if used > SOLVER_STEPS:
                counters[0] += 1
            x = gap - eased * m * force
            hold[1] += 0.5 * dt * (x + hold[2])
            hold[2] = x
        for ax in range(2):
            total = eased * (gesture[ax] * force - hold[4] * free[ax])
            if total != 0.0:
                push(old[ax], at, n, dt * point * total)
        if stage[0] == PULLING and force >= gesture[6]:
            stage[0], hold[3] = RELEASING, 0.0
        elif stage[0] == RELEASING:
            hold[3] += 1.0 / gesture[7]
            if hold[3] >= 1.0:
                stage[0] = IDLE
        # The board pushes back the points that are in it, and rubs them.
        for j in range(len(frets)):
            if frets[j] > seen - 4e-3 or metal == 0.0:     # behind or under the finger
                continue
            x = (seen - frets[j]) / h
            k = min(int(x), n - 1)
            a = x - k
            foot = board[2] if seen > board[0] - 1e-6 else surface(seen, board[0], board[1], board[4])
            room = max(0.0, foot + (board[3] - foot) * x / n - surface(frets[j], board[0], board[1], board[4]))
            deep = -(room + (1.0 - a) * old[0, k] + a * old[0, k + 1])
            if deep > 0.0:
                give = metal * dt * point
                force = deep / (1.0 + give * width(x, n))
                push(old[0], x, n, give * force)
                counters[1] += 1
        if above and hard > 0.0:
            give = hard * dt * dt / rho
            give /= 1.0 + give
            touching = 0
            for k in range(1, above + 1):
                deep = -(clear[k] + below + old[0, k])
                if deep > 0.0:
                    touching += 1
                    x = give * deep
                    old[0, k] += x
                    way = old[1, k] - u[1, k]
                    old[1, k] -= min(abs(way), rub * x) * (1.0 if way > 0.0 else -1.0)
            if touching:
                counters[1] += 1
                counters[2] = max(counters[2], touching)
        # Body, then the end of the string on it
        across = along = 0.0
        for k in range(modes):
            x = f_old[k, 1] + cf[k] * f_old[k, 0]
            q[k] += 0.5 * dt * (x + v[k])
            v[k] = x
            across += ports[k, 0] * x
            along += ports[k, 1] * x
        old[0, n] += dt * across
        old[1, n] += dt * along
        # Mean speed over one output sample, at the places read
        for r in range(read_place.shape[0]):
            if read_place[r] >= seen:
                continue
            x = (seen - read_place[r]) / h
            j = min(int(x), n - 1)
            a = x - j
            for ax in range(2):
                out[int(read_share[r, 0]), ax, now] += read_share[r, 1] / (dt * per_sample) * (
                    (1.0 - a) * (old[ax, j] - u[ax, j]) + a * (old[ax, j + 1] - u[ax, j + 1]))
        for ax in range(2):
            for k in range(n + 1):
                x = u[ax, k]
                u[ax, k] = old[ax, k]
                old[ax, k] = x
