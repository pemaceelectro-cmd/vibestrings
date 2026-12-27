#include "BoardKernel.h"

#include <cmath>

#include "Simd.h"

namespace vibestrings {

namespace {

constexpr double kAway = 1e-3;             // m, distance at which a thumb is forgotten
constexpr double kLanding = 0.004;         // s, time constant of a hand that lands

/// Height of the board (m, negative: hollow) at x from the bridge. It is straight at both ends.
double surface(double x, double length, double end, double relief) {
  const double u = std::min(1.0, std::max(0.0, (length - x) / (length - end)));
  return -4.0 * relief * u * (1.0 - u);
}

/// A place between two points of the grid.
struct Between {
  int i;
  double a;
  Between(double at, int n) : i(std::min(std::max(static_cast<int>(at), 0), n - 1)), a(at - i) {}
  /// Add a displacement shared by the two points.
  void push(double* y, int n, double amount) const {
    if (i > 0) y[i] += (1.0 - a) * amount;
    if (i + 1 < n) y[i + 1] += a * amount;
  }
  double speed(const double* now, const double* before, double dt) const {
    return ((1.0 - a) * (now[i] - before[i]) + a * (now[i + 1] - before[i + 1])) / dt;
  }
  /// Sum of the squared shares of the points that are free.
  double width(int n) const { return (i == 0 ? 0.0 : (1.0 - a) * (1.0 - a)) + (i + 1 >= n ? 0.0 : a * a); }
};

}  // namespace

void BoardKernel::prepare(const BoardString& string, double fs) {
  string_ = &string;
  fs_ = fs;
  int most = 0;
  for (const Grid& g : string.grids) most = std::max(most, g.cells);
  const auto room = static_cast<std::size_t>(most) + 8;
  for (int a = 0; a < 2; ++a) {
    for (Buffer* x : {&u[a], &old[a], &lapOld[a]}) x->assign(room, 0.0);
    for (Buffer& x : lag[a]) x.assign(room, 0.0);
  }
  for (Buffer* x : {&lap_, &clear_, &spare_, &followed_}) x->assign(room, 0.0);
  for (Buffer* x : {&q_, &v_, &force_, &before_}) x->assign(static_cast<std::size_t>(string.modes), 0.0);
  clear();
}

void BoardKernel::clear() {
  for (int a = 0; a < 2; ++a) {
    for (Buffer* x : {&u[a], &old[a], &lapOld[a]}) std::fill(x->begin(), x->end(), 0.0);
    for (Buffer& x : lag[a]) std::fill(x.begin(), x.end(), 0.0);
  }
  for (Buffer* x : {&q_, &v_, &force_, &before_}) std::fill(x->begin(), x->end(), 0.0);
}

void BoardKernel::use(int set) {
  if (set == set_) return;
  const int before = grid().cells;
  set_ = set;
  const int n = grid().cells;
  if (n == before) return;
  double* y = spare_.data();
  // Points m at (m + shift) / n, read from those that were at (m + shift) / before.
  const auto stretch = [&](Buffer& x, int to, int from, double shift, double gain) {
    const int last = shift > 0.0 ? from - 1 : from, count = shift > 0.0 ? to : to + 1;
    for (int m = 0; m < count; ++m) {
      const double at = std::min(double(last), std::max(0.0, (m + shift) * from / to - shift));
      const int i = std::min(static_cast<int>(at), last - 1);
      const auto k = static_cast<std::size_t>(i);
      y[m] = gain * (x[k] + (x[k + 1] - x[k]) * (at - i));
    }
    std::fill(x.begin(), x.end(), 0.0);
    std::copy(y, y + count, x.begin());
  };
  for (int a = 0; a < 2; ++a) {
    stretch(u[a], n, before, 0.0, 1.0);
    stretch(old[a], n, before, 0.0, 1.0);
    std::fill(lapOld[a].begin(), lapOld[a].end(), 0.0);
    const double* w = old[a].data();
    for (int i = 1; i < n; ++i) lapOld[a][static_cast<std::size_t>(i)] = w[i + 1] - 2.0 * w[i] + w[i - 1];
    for (Buffer& x : lag[a]) stretch(x, n, before, 0.5, double(before) / n);
  }
}

/// Free height under each point. Returns the number of points that are above the board.
int BoardKernel::clearances(double length) {
  const double *b = string_->board, full = b[0], end = b[1], nut = b[2], bridge = b[3], relief = b[4];
  const int n = grid().cells;
  const double foot = length > full - 1e-6 ? nut : surface(length, full, end, relief), h = length / n;
  int count = 0;
  for (int i = 1; i < n; ++i) {
    const double x = length - i * h;
    if (x < end) break;
    clear_[static_cast<std::size_t>(i)] = std::max(0.0, foot + (bridge - foot) * i / n - surface(x, full, end, relief));
    count = i;
  }
  return count;
}

/// One step of all the inner points of one axis, without the point forces: `old` becomes the new position.
void BoardKernel::advance(int axis, const double* share, double c1, double c2, double air, double inner) {
  const int n = grid().cells;
  const double* w = u[axis].data();
  double *y = old[axis].data(), *lap = lap_.data(), *last = lapOld[axis].data(), *followed = followed_.data();
  // Part of the strain that the material has already followed: each relaxation keeps its own, and only their sum pulls the points. What is
  // kept is the sum of the strains without the factor (1 - keep) / 2, which saves a third of the work.
  double gain[kRelaxations], total = 0.0, *row[kRelaxations];
  Pack a[kRelaxations], g[kRelaxations];
  for (int r = 0; r < kRelaxations; ++r) {
    total += c1 * share[r];
    gain[r] = c1 * share[r] * 0.5 * (1.0 - string_->keep[r]);
    row[r] = lag[axis][r].data();
    a[r] = Pack::all(string_->keep[r]);
    g[r] = Pack::all(gain[r]);
  }
  int i = 0;
  for (; i + 4 <= n; i += 4) {
    const Pack strain = Pack::load(w + i + 1) - Pack::load(w + i) + Pack::load(y + i + 1) - Pack::load(y + i);
    // Written out, because not every compiler unrolls it.
    const Pack x0 = Pack::fma(a[0], Pack::load(row[0] + i), strain), x1 = Pack::fma(a[1], Pack::load(row[1] + i), strain);
    const Pack x2 = Pack::fma(a[2], Pack::load(row[2] + i), strain), x3 = Pack::fma(a[3], Pack::load(row[3] + i), strain);
    const Pack x4 = Pack::fma(a[4], Pack::load(row[4] + i), strain), x5 = Pack::fma(a[5], Pack::load(row[5] + i), strain);
    static_assert(kRelaxations == 6, "one for each");
    x0.store(row[0] + i);
    x1.store(row[1] + i);
    x2.store(row[2] + i);
    x3.store(row[3] + i);
    x4.store(row[4] + i);
    x5.store(row[5] + i);
    const Pack even = Pack::fma(g[4], x4, Pack::fma(g[2], x2, g[0] * x0)), odd = Pack::fma(g[5], x5, Pack::fma(g[3], x3, g[1] * x1));
    (even + odd).store(followed + i);
  }
  for (; i < n; ++i) {
    const double strain = w[i + 1] - w[i] + y[i + 1] - y[i];
    followed[i] = 0.0;
    for (int r = 0; r < kRelaxations; ++r) followed[i] += gain[r] * (row[r][i] = string_->keep[r] * row[r][i] + strain);
  }
  lap[0] = lap[n] = 0.0;
  const Pack two = Pack::all(2.0);
  for (i = 1; i + 4 <= n; i += 4) Pack::less(two, Pack::load(w + i), Pack::load(w + i + 1) + Pack::load(w + i - 1)).store(lap + i);
  for (; i < n; ++i) lap[i] = w[i + 1] - 2.0 * w[i] + w[i - 1];
  // y = (2 w - (1 - air) y + (c1 + total) lap - c2 (difference of lap) + inner (lap - last) - difference of what is followed) / (1 + air)
  const double scale = 1.0 / (1.0 + air), twice = 2.0 * scale, before = (1.0 - air) * scale, own = (c1 + total + 2.0 * c2 + inner) * scale;
  const double beside = c2 * scale, past = inner * scale;
  const Pack kTwice = Pack::all(twice), kBefore = Pack::all(before), kOwn = Pack::all(own), kBeside = Pack::all(beside), kPast = Pack::all(past);
  const Pack kScale = Pack::all(scale);
  for (i = 1; i + 4 <= n; i += 4) {
    const Pack l = Pack::load(lap + i);
    const Pack x = Pack::less(kBefore, Pack::load(y + i), Pack::fma(kOwn, l, kTwice * Pack::load(w + i)));
    const Pack z = Pack::fma(kPast, Pack::load(last + i), Pack::fma(kScale, Pack::load(followed + i) - Pack::load(followed + i - 1),
                                                                   kBeside * (Pack::load(lap + i + 1) + Pack::load(lap + i - 1))));
    (x - z).store(y + i);
    l.store(last + i);
  }
  for (; i < n; ++i) {
    y[i] = twice * w[i] - before * y[i] + own * lap[i] - beside * (lap[i + 1] + lap[i - 1]) - past * last[i] - scale * (followed[i] - followed[i - 1]);
    last[i] = lap[i];
  }
}

void BoardKernel::run(int steps, const double* length, const bool* stopped, const double* const end[2], double place, double touchPlace, Table& out) {
  const BoardString& s = *string_;
  const Grid& g = grid();
  const int n = g.cells;
  const double dt = 1.0 / fs_, lands = 1.0 - std::exp(-dt / kLanding), *b = s.board, inverseMass = dt / std::max(gesture.force, 1e-9);
  double seen = -1.0, h = 1.0, c2 = 0.0, inner = 0.0, unit = 0.0, point = 0.0, stretched = 0.0, most = 0.0;
  const double* share = nullptr;
  int above = 0;
  for (int i = 0; i < steps; ++i) {
    if (const double* own = g.share + (stopped[i] ? kRelaxations : 0); length[i] != seen || own != share) {
      seen = length[i];
      share = own;
      h = seen / n;
      above = s.hardness > 0.0 || s.fretCount ? clearances(seen) : 0;
      unit = dt * dt / (s.density * h * h);
      c2 = g.stiffness * unit / (h * h);
      inner = 2.0 * g.inner * dt / (h * h);
      point = dt / (s.density * h);                    // speed given by 1 N on one point in one step
      stretched = s.axial / (2.0 * h * seen);
      // A string struck again and again can be stretched more than the grid can follow: it is then held at the edge of its stability.
      double held = 1.0;
      for (int r = 0; r < kRelaxations; ++r) held += share[r];
      most = 0.99 * (1.0 - 4.0 * c2 - 2.0 * inner) / (held * unit);
    }
    // Stretch of the whole string, felt at once along it.
    double stretch = 0.0;
    for (int a = 0; a < 2; ++a) {
      const double* w = u[a].data();
      Pack sum = Pack::all(0.0);
      int k = 0;
      for (; k + 4 <= n; k += 4) {
        const Pack x = Pack::load(w + k + 1) - Pack::load(w + k);
        sum = Pack::fma(x, x, sum);
      }
      stretch += sum.sum();
      for (; k < n; ++k) stretch += (w[k + 1] - w[k]) * (w[k + 1] - w[k]);
    }
    double tension = g.tension + stretched * stretch;
    if (tension > most) {
      tension = most;
      ++diagnostics.limited;
    }
    const double c1 = tension * unit;
    hand += lands * (handTarget - hand);
    touch += lands * (touchTarget - touch);
    const Between at((seen - place) / h, n), touched((seen - touchPlace) / h, n);
    for (int k = 0; k < s.modes; ++k) {
      const auto m = static_cast<std::size_t>(k);
      before_[m] = s.cv[k] * v_[m] - s.cq[k] * q_[m] + s.cf[k] * force_[m];
      force_[m] = 0.0;
    }
    for (int a = 0; a < 2; ++a) {
      const double* w = u[a].data();
      double *next = old[a].data(), *lap = lap_.data();
      advance(a, share, c1, c2, g.air * dt, inner);
      const double bridge = tension * (w[n - 1] - w[n]) / h - g.stiffness * lap[n - 1] / (h * h * h);
      for (int k = 0; k < s.modes; ++k) force_[static_cast<std::size_t>(k)] += s.ports[2 * k + a] * bridge;
      next[0] = end[a][i];
      next[n] = w[n];
      if (touch > 1e-6) {                              // finger that only touches
        const double m = point * touched.width(n);
        touched.push(next, n, -dt * point * touch * touched.speed(next, w, dt) / (1.0 + touch * m));
      }
    }
    // Finger or pick, and the hand that stops the string.
    const double m = point * at.width(n), eased = 1.0 / (1.0 + hand * m);
    double free[2], gate = 0.0, force = 0.0;
    for (int a = 0; a < 2; ++a) free[a] = at.speed(old[a].data(), u[a].data(), dt);
    const double in = gesture.normal[0] * free[0] + gesture.normal[1] * free[1];
    if (stage == Stage::Striking) {
      const double gap = gesture.speed - eased * in, give = eased * m + inverseMass;
      const Solved solved = solveContact(pressed + 0.5 * dt * pressedSpeed, gap, give, 0.5 * dt, gesture.law);
      diagnostics.count(solved.steps);
      force = solved.value;
      const double x = gap - give * force;
      pressed += 0.5 * dt * (x + pressedSpeed);
      pressedSpeed = x;
      gesture.speed -= force * inverseMass;
      if (gesture.speed < 0.0 && pressed < -kAway) stage = Stage::Idle;
    } else if (stage == Stage::Pulling) gate = 1.0;
    else if (stage == Stage::Releasing) gate = 0.5 * (1.0 + std::cos(kPi * fade));
    if (gate > 0.0) {
      const double gap = (stage == Stage::Pulling ? gesture.speed : 0.0) - eased * in;
      const ContactLaw law{gate * gesture.law.stiffness, gesture.law.exponent, gesture.law.damping};
      const Solved solved = solveContact(pressed + 0.5 * dt * pressedSpeed, gap, eased * m, 0.5 * dt, law);
      diagnostics.count(solved.steps);
      force = solved.value;
      const double x = gap - eased * m * force;
      pressed += 0.5 * dt * (x + pressedSpeed);
      pressedSpeed = x;
    }
    for (int a = 0; a < 2; ++a)
      if (const double total = eased * (gesture.normal[a] * force - hand * free[a]); total != 0.0) at.push(old[a].data(), n, dt * point * total);
    if (stage == Stage::Pulling && force >= gesture.force) {
      stage = Stage::Releasing;
      fade = 0.0;
    } else if (stage == Stage::Releasing) {
      fade += 1.0 / gesture.releaseSamples;
      if (fade >= 1.0) stage = Stage::Idle;
    }
    // The board pushes back the points that are in it, and rubs them.
    double *w = old[0].data(), *side = old[1].data();
    for (int j = 0; j < s.fretCount; ++j) {
      if (s.frets[j] > seen - 4e-3 || s.fretHardness == 0.0) continue;      // behind or under the finger
      const double x = (seen - s.frets[j]) / h;
      const Between fret(x, n);
      const double foot = seen > b[0] - 1e-6 ? b[2] : surface(seen, b[0], b[1], b[4]);
      const double room = std::max(0.0, foot + (b[3] - foot) * x / n - surface(s.frets[j], b[0], b[1], b[4]));
      const double deep = -(room + (1.0 - fret.a) * w[fret.i] + fret.a * w[fret.i + 1]);
      if (deep > 0.0) {
        const double give = s.fretHardness * dt * point;
        fret.push(w, n, give * deep / (1.0 + give * fret.width(n)));
        ++hits;
      }
    }
    if (above && s.hardness > 0.0) {
      double give = s.hardness * dt * dt / s.density;
      give /= 1.0 + give;
      const double* clear = clear_.data();
      const double* across = u[1].data();
      for (int k = 1; k <= above; ++k) {
        if (k + 4 <= above + 1 && (Pack::load(clear + k) + Pack::all(s.below) + Pack::load(w + k)).positive()) {
          k += 3;                                      // four points above the board
          continue;
        }
        const double deep = -(clear[k] + s.below + w[k]);
        if (deep <= 0.0) continue;
        const double x = give * deep, way = side[k] - across[k];
        w[k] += x;
        side[k] -= std::min(std::abs(way), s.friction * x) * (way > 0.0 ? 1.0 : -1.0);
        ++hits;
      }
    }
    // Body, then the end of the string on it.
    double up = 0.0, along = 0.0;
    for (int k = 0; k < s.modes; ++k) {
      const auto j = static_cast<std::size_t>(k);
      const double x = before_[j] + s.cf[k] * force_[j];
      q_[j] += 0.5 * dt * (x + v_[j]);
      v_[j] = x;
      up += s.ports[2 * k] * x;
      along += s.ports[2 * k + 1] * x;
    }
    w[n] += dt * up;
    side[n] += dt * along;
    // Speed at the places read by the coils.
    for (int r = 0; r < s.reads; ++r) {
      if (s.readPlace[r] >= seen) continue;
      const Between read((seen - s.readPlace[r]) / h, n);
      const int row = static_cast<int>(s.readShare[2 * r]);
      for (int a = 0; a < 2; ++a) out[2 * row + a][i] += s.readShare[2 * r + 1] * read.speed(old[a].data(), u[a].data(), dt);
    }
    for (int a = 0; a < 2; ++a) u[a].swap(old[a]);     // `old` was the new position
  }
}

}  // namespace vibestrings
