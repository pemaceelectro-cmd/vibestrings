#include "StringKernel.h"

#include <cmath>

#include "Simd.h"

namespace vibestrings {

namespace {

constexpr double kHammerClear = 1e-3;      // m, distance at which a hammer that falls back is forgotten
constexpr double kLanding = 0.004;         // s, time constant of what is laid on a string

/// Six taps of the order-5 Lagrange interpolator, delay d in [2, 3].
void lagrange5(double d, double* h) {
  const double a0 = d, a1 = d - 1.0, a2 = d - 2.0, a3 = d - 3.0, a4 = d - 4.0, a5 = d - 5.0;
  h[0] = -a1 * a2 * a3 * a4 * a5 / 120.0;
  h[1] = a0 * a2 * a3 * a4 * a5 / 24.0;
  h[2] = -a0 * a1 * a3 * a4 * a5 / 12.0;
  h[3] = a0 * a1 * a2 * a4 * a5 / 12.0;
  h[4] = -a0 * a1 * a2 * a3 * a5 / 24.0;
  h[5] = a0 * a1 * a2 * a3 * a4 / 120.0;
}

/// First and last + 1 of the values that are not zero.
void inUse(const double* x, int n, int& first, int& last) {
  first = 0;
  last = n;
  while (first < last && x[first] == 0.0) ++first;
  while (last > first && x[last - 1] == 0.0) --last;
}

/// Mean over each cell of scale * (slope of the string)^2, from the waves around the middle of the history of the bridge: those that came
/// after it, and those that came before it, the nearest first.
void stretchCells(const double* after, const double* before, int half, int cells, double scale, double* square) {
  int start = 0;
  for (int c = 0; c < cells; ++c) {
    const int stop = (c + 1) * half / cells;
    Pack sum = Pack::all(0.0);
    int d = start;
    for (; d + 4 <= stop; d += 4) {
      const Pack x = Pack::load(after + d) + Pack::load(before + d);
      sum = Pack::fma(x, x, sum);
    }
    double total = sum.sum();
    for (; d < stop; ++d) total += (after[d] + before[d]) * (after[d] + before[d]);
    square[c] = scale * total / (stop - start);
    start = stop;
  }
}

std::size_t padded(int n) { return (static_cast<std::size_t>(n) + 7) / 8 * 8; }      // rows start on a cache line

}  // namespace

void StringKernel::prepare(const StringLayout& given, const Body& body, const Table& ports) {
  layout = given;
  layout.modes = body.modes;
  const int count = layout.strings, ports_n = 2 * count;
  sets.resize(static_cast<std::size_t>(count));
  strings.assign(static_cast<std::size_t>(count), StringState());
  hammers.assign(layout.keyboard ? static_cast<std::size_t>(count) : 0, Hammer());
  now_.assign(static_cast<std::size_t>(count), Now{});
  awake_.assign(static_cast<std::size_t>(count), 0);
  axes_.assign(static_cast<std::size_t>(count), layout.axes);
  for (const SidewaysRow& row : sideways) axes_[static_cast<std::size_t>(row.string)] = 2;

  const std::size_t line = padded(layout.lineSize), square = padded(layout.squareSize), groups = padded(layout.groups);
  const std::size_t torsion = layout.keyboard ? 0 : line;
  const std::size_t each = 8 * line + padded(4 * layout.sections) + 2 * padded(2 * layout.taps) + square + 2 * torsion + 3 * groups;
  memory_.assign(each * static_cast<std::size_t>(count), 0.0);
  double* p = memory_.data();
  const auto take = [&p](std::size_t n) { double* x = p; p += n; return x; };
  for (StringState& x : strings) {
    for (int a = 0; a < 2; ++a) x.r1[a] = take(line), x.l1[a] = take(line), x.n2[a] = take(line), x.n3[a] = take(line);
    x.allpass = take(padded(4 * layout.sections));
    for (int a = 0; a < 2; ++a) x.lossHistory[a] = take(padded(2 * layout.taps));
    x.square = take(square);
    x.torsionBridge = take(torsion);
    x.torsionNut = take(torsion);
    x.temperature = take(groups);
    x.hairStretch = take(groups);
    x.share = take(groups);
  }
  waves_.assign(axial.size(), Axial());
  axialOn.assign(axial.size(), 0);
  std::size_t room = 0;
  int cells = 0;
  for (const AxialRow& row : axial) {
    room += 2 * padded(4 * row.half + 2) + 3 * padded(row.cells);
    cells = std::max(cells, row.cells);
  }
  axialMemory_.assign(room, 0.0);
  p = axialMemory_.data();
  for (std::size_t r = 0; r < axial.size(); ++r) {
    waves_[r].history = take(padded(4 * axial[r].half + 2));
    waves_[r].mirror = take(padded(4 * axial[r].half + 2));
    waves_[r].square = take(padded(axial[r].cells));
    waves_[r].toBridge = take(padded(axial[r].cells));
    waves_[r].toNut = take(padded(axial[r].cells));
  }
  along_.assign(static_cast<std::size_t>(cells), 0.0);

  if (layout.precise) exact_.prepare(body, ports.rows(), layout.fs);
  else light_.prepare(body, ports.rows(), layout.fs);
  carry(body, ports, ports.rows());
  struck_.reserve(hammers.size());
  for (Buffer* x : {&arrived_, &bridgeSpeed_, &portForce_}) x->assign(static_cast<std::size_t>(ports_n), 0.0);
  const std::size_t places = layout.keyboard ? static_cast<std::size_t>(count) : 0;
  for (Buffer* x : {&twice_, &drop_, &moveSpeed_, &moveForce_, &pushed_}) x->assign(places, 0.0);
  for (Buffer* x : {&pull_, &mobility_, &limit_, &groupForce_}) x->assign(groups, 0.0);
  active_.assign(groups, 0);
  sustainer = Sustainer();
  position = 0;
  diagnostics = Diagnostics();
}

void StringKernel::carry(const Body& body, const Table& ports, int places) {
  const auto to = [&](auto& modes) {
    modes.load(body);
    for (int j = 0; j < places; ++j) std::copy(ports[j], ports[j] + body.modes, modes.shares[j]);
  };
  if (layout.precise) to(exact_);
  else to(light_);
}

/// Everything at rest, with the memory that is already there.
void StringKernel::clear() {
  std::fill(memory_.begin(), memory_.end(), 0.0);
  std::fill(axialMemory_.begin(), axialMemory_.end(), 0.0);
  exact_.clear();
  light_.clear();
  for (Axial& w : waves_) w.slow = 0.0, w.at = 0;
  std::fill(axialOn.begin(), axialOn.end(), char(0));
  for (Hammer& h : hammers) h = Hammer();
  sustainer = Sustainer();
  for (StringState& x : strings) {
    StringState y;
    for (int a = 0; a < 2; ++a) y.r1[a] = x.r1[a], y.l1[a] = x.l1[a], y.n2[a] = x.n2[a], y.n3[a] = x.n3[a], y.lossHistory[a] = x.lossHistory[a];
    y.allpass = x.allpass, y.square = x.square, y.torsionBridge = x.torsionBridge, y.torsionNut = x.torsionNut;
    y.temperature = x.temperature, y.hairStretch = x.hairStretch, y.share = x.share;
    x = y;
  }
  position = 0;
}

double StringKernel::axialStep(std::size_t row, double wave) {
  // Tension: T = EA (du/dx + slope^2 / 2). Each cell of one sample of travel adds the change of EA slope^2 / 2 to the waves going both ways,
  // half each. Both ends are fixed and send the waves back with the gain `keep`.
  const AxialRow& r = axial[row];
  Axial& w = waves_[row];
  const int span = 2 * r.half + 1;
  w.history[w.at] = w.history[w.at + span] = wave;
  w.mirror[span - 1 - w.at] = w.mirror[2 * span - 1 - w.at] = wave;
  stretchCells(w.history + w.at + 1 + r.half, w.mirror + span + r.half - 1 - w.at, r.half, r.cells, r.scale, along_.data());
  const double atBridge = w.toBridge[0], atNut = w.toNut[r.cells - 1];
  std::copy(w.toBridge + 1, w.toBridge + r.cells, w.toBridge);
  std::copy_backward(w.toNut, w.toNut + r.cells - 1, w.toNut + r.cells);
  w.toBridge[r.cells - 1] = r.keep * atNut;
  w.toNut[0] = r.keep * atBridge;
  for (int c = 0; c < r.cells; ++c) {
    const double x = 0.5 * (along_[static_cast<std::size_t>(c)] - w.square[c]);
    w.toBridge[c] += x;
    w.toNut[c] += x;
    w.square[c] = along_[static_cast<std::size_t>(c)];
  }
  w.at = wrap(w.at + 1, span);
  return atBridge + r.keep * atBridge;
}

/// Bridge of a keyboard: vb = 2 a + solve (history - 2 a), for the places that move.
template <class T>
void StringKernel::solveMoving(Modes<T>& body) {
  const int places = moving.places;
  double *twice = twice_.data(), *drop = drop_.data(), *speed = moveSpeed_.data(), *f = moveForce_.data(), *pushed = pushed_.data();
  std::fill(twice, twice + places, 0.0);
  for (int j = 0; j < moving.count; ++j) {
    const auto k = static_cast<std::size_t>(j);
    twice[moving.place[k]] += 2.0 * moving.share[k] * arrived_[static_cast<std::size_t>(2 * moving.string[k])];
  }
  project(body.shares, places, body.free.data(), body.count, drop);
  for (int j = 0; j < places; ++j) drop[j] -= twice[j];
  bool push = false;
  for (std::size_t r = 0; r < axial.size(); ++r) {
    const int s = axial[r].string;
    if (!axialOn[r] || strings[static_cast<std::size_t>(s)].resting) continue;
    if (!push) std::fill(pushed, pushed + places, 0.0);
    push = true;
    const double x = axialStep(r, arrived_[static_cast<std::size_t>(2 * s)]);
    waves_[r].slow += axial[r].highpass * (x - waves_[r].slow);
    pushed[axial[r].place] += axial[r].share * (x - waves_[r].slow);
  }
  for (const SidewaysRow& row : sideways) {
    if (strings[static_cast<std::size_t>(row.string)].resting) continue;
    if (!push) std::fill(pushed, pushed + places, 0.0);
    push = true;
    pushed[row.place] += row.force * arrived_[static_cast<std::size_t>(2 * row.string + 1)];
  }
  if (push)
    for (int j = 0; j < places; ++j) drop[j] += dot(moving.mobility[j], pushed, places);
  for (int j = 0; j < places; ++j) {
    const double x = dot(moving.solve[j], drop, places);
    f[j] = -moving.impedance[static_cast<std::size_t>(j)] * x;
    speed[j] = x + twice[j];
  }
  for (int j = 0; j < moving.count; ++j) {
    const auto k = static_cast<std::size_t>(j);
    bridgeSpeed_[static_cast<std::size_t>(2 * moving.string[k])] = speed[moving.place[k]];
  }
  for (int j = 0; j < places && push; ++j) f[j] += pushed[j];
  spread(body.pushed.data(), body.shares, places, f, body.count);
}

/// Bridge of a few strings: all of them with all the modes.
template <class T>
void StringKernel::solveAll(Modes<T>& body) {
  const int n = 2 * layout.strings;
  double* seen = portForce_.data();                    // free until the forces are known
  project(body.shares, n, body.free.data(), body.count, seen);
  for (int j = 0; j < n; ++j) {
    const double *s = solve + j * n, *d = drive + j * n;
    double x = 0.0;
    for (int m = 0; m < n; ++m) x += s[m] * seen[m] + d[m] * arrived_[static_cast<std::size_t>(m)];
    bridgeSpeed_[static_cast<std::size_t>(j)] = x;
  }
}

template <class T>
void StringKernel::bridge(Modes<T>& body, int i, double* bodyOut, double* sideOut) {
  const int size = layout.lineSize, slow = static_cast<int>(position % size), fast = static_cast<int>(2 * position % size);
  const int awake = static_cast<int>(awake_.size());
  for (int one = 0; one < awake; ++one) {
    const int s = awake_[static_cast<std::size_t>(one)], d = sets[static_cast<std::size_t>(s)].dist;
    const StringState& x = strings[static_cast<std::size_t>(s)];
    for (int a = 0; a < axes_[static_cast<std::size_t>(s)]; ++a)
      arrived_[static_cast<std::size_t>(2 * s + a)] =
          s < layout.fast ? x.r1[a][wrap(slow - d, size)]
                          : 0.5 * (x.r1[a][wrap(fast - d, size)] + x.r1[a][wrap(wrap(fast + 1, size) - d, size)]);
  }
  body.begin();
  if (layout.keyboard) solveMoving(body);
  else {
    solveAll(body);
    for (int j = 0; j < 2 * layout.strings; ++j) {
      const auto p = static_cast<std::size_t>(j);
      portForce_[p] = sets[p / 2].impedance * (2.0 * arrived_[p] - bridgeSpeed_[p]);
    }
    spread(body.pushed.data(), body.shares, 2 * layout.strings, portForce_.data(), body.count);
  }
  for (int one = 0; one < awake; ++one) {
    const int s = awake_[static_cast<std::size_t>(one)], d = sets[static_cast<std::size_t>(s)].dist;
    StringState& x = strings[static_cast<std::size_t>(s)];
    if (x.resting) continue;                           // at rest: what leaves is lost, as in the damper
    for (int a = 0; a < axes_[static_cast<std::size_t>(s)]; ++a) {
      const auto j = static_cast<std::size_t>(2 * s + a);
      if (s < layout.fast) x.l1[a][slow] = bridgeSpeed_[j] - arrived_[j];
      else {
        const int next = wrap(fast + 1, size);
        x.l1[a][fast] = bridgeSpeed_[j] - x.r1[a][wrap(fast - d, size)];
        x.l1[a][next] = bridgeSpeed_[j] - x.r1[a][wrap(next - d, size)];
      }
    }
  }
  bodyOut[i] = body.end(sideOut ? sideOut + i : nullptr);
}

/// Nut filters of a string, and the waves that reach its contact point.
/// The waves that come out of the delay, before the filters.
void StringKernel::read(int s, int i, long long step, int at, const Controls& c, double close) {
  const StringSet& p = sets[static_cast<std::size_t>(s)];
  StringState& x = strings[static_cast<std::size_t>(s)];
  Now& now = now_[static_cast<std::size_t>(s)];
  const int size = layout.lineSize;
  x.damper += close * (x.damperTarget - x.damper);
  x.absorb += close * (x.absorbTarget - x.absorb);
  now.open = 1.0 / (1.0 + x.damper / (2.0 * p.impedance));
  // Mean stretch -> tighter string -> shorter round trip.
  const double each = 1.0 / p.period;
  int turn = static_cast<int>(step - p.period * static_cast<long long>(static_cast<double>(step) * each));      // step % period, much faster
  if (turn < 0) turn += p.period;
  if (turn >= p.period) turn -= p.period;
  if (turn == 0) {                                     // exact refresh, no drift
    double sum = 0.0;
    for (int m = 0; m < p.period; ++m) sum += x.square[m];
    x.squareSum = sum;
  }
  const int k = wrap(at - p.dist, size);
  const double wave = x.r1[0][k] * x.r1[0][k] + x.r1[1][k] * x.r1[1][k];
  x.squareSum += wave - x.square[turn];
  x.square[turn] = wave;
  // The window is one period at rest, not at the raised pitch: smooth over two periods, or the leftover ripple can pump energy in.
  x.smooth += (x.squareSum - x.smooth) * (0.5 * each);
  const double far = p.farDelay + (c.bend ? c.bend[i] : 0.0), floor = 3.0 + p.nutGap, limit = std::min(0.08 * p.period, far - floor);
  double shift = p.stretch * x.smooth;
  if (shift > limit) {
    shift = limit;
    ++diagnostics.limited;
  }
  now.delay = std::max(floor, far - std::max(0.0, shift));
  const int whole = static_cast<int>(now.delay) - 2;
  double taps[6];
  lagrange5(now.delay - whole, taps);
  const int from = wrap(at - whole, size);
  now.wave[0] = now.wave[1] = 0.0;
  for (int a = 0; a < axes_[static_cast<std::size_t>(s)]; ++a)
    if (from >= 5) {
      const double* line = x.n2[a] + from;
      for (int m = 0; m < 6; ++m) now.wave[a] += taps[m] * line[-m];
    } else {
      for (int m = 0; m < 6; ++m) now.wave[a] += taps[m] * x.n2[a][wrap(from - m, size)];
    }
}

/// All-passes of the stiffness, transposed form II. Both axes go through the same filters.
void StringKernel::disperse(int s, int from) {
  const StringSet& p = sets[static_cast<std::size_t>(s)];
  StringState& x = strings[static_cast<std::size_t>(s)];
  double* wave = now_[static_cast<std::size_t>(s)].wave;
  Pair y = Pair::load(wave);
  for (int m = from; m < p.sections; ++m) {
    const Pair a1 = Pair::all(p.allpass[2 * m]), a2 = Pair::all(p.allpass[2 * m + 1]);
    double* state = x.allpass + 4 * m;
    const Pair out = a2 * y + Pair::load(state);
    (a1 * (y - out) + Pair::load(state + 2)).store(state);
    (y - a2 * out).store(state + 2);
    y = out;
  }
  y.store(wave);
}

/// The same for four strings. Each section waits for the one before it: the processor has time for four strings instead of one.
void StringKernel::disperse(const int* four) {
  const StringSet* p[4];
  double *state[4], *wave[4];
  for (int j = 0; j < 4; ++j) {
    const auto s = static_cast<std::size_t>(four[j]);
    p[j] = &sets[s], state[j] = strings[s].allpass, wave[j] = now_[s].wave;
  }
  const int common = std::min({p[0]->sections, p[1]->sections, p[2]->sections, p[3]->sections});
  Pack y[2] = {join(wave[0], wave[1]), join(wave[2], wave[3])};
  for (int m = 0; m < common; ++m)
    for (int h = 0; h < 2; ++h) {
      const double *f = p[2 * h]->allpass + 2 * m, *g = p[2 * h + 1]->allpass + 2 * m;
      double *u = state[2 * h] + 4 * m, *v = state[2 * h + 1] + 4 * m;
      const Pack a1 = join(f[0], g[0]), a2 = join(f[1], g[1]), out = a2 * y[h] + join(u, v);
      part(a1 * (y[h] - out) + join(u + 2, v + 2), u, v);
      part(y[h] - a2 * out, u + 2, v + 2);
      y[h] = out;
    }
  part(y[0], wave[0], wave[1]);
  part(y[1], wave[2], wave[3]);
  for (int j = 0; j < 4; ++j)
    if (p[j]->sections > common) disperse(four[j], common);
}

/// The waves that arrive at the contact point, after the losses.
void StringKernel::arrive(int s, int i, int at, const Controls& c) {
  const StringSet& p = sets[static_cast<std::size_t>(s)];
  StringState& x = strings[static_cast<std::size_t>(s)];
  Now& now = now_[static_cast<std::size_t>(s)];
  const int size = layout.lineSize, k = wrap(at - p.dist, size);
  x.lossAt = x.lossAt == 0 ? layout.taps - 1 : x.lossAt - 1;
  for (int a = 0; a < axes_[static_cast<std::size_t>(s)]; ++a) {
    double* history = x.lossHistory[a];
    history[x.lossAt] = history[x.lossAt + layout.taps] = now.wave[a];
    x.n3[a][at] = -dot(p.loss, history + x.lossAt, p.taps) * (1.0 - x.absorb);      // rigid nut
    if (c.endSpeed[a]) x.n3[a][at] += c.endSpeed[a][i];                             // or an end that is moved
    now.arriving[a][0] = x.n3[a][wrap(at - p.nutGap, size)];
    now.arriving[a][1] = x.l1[a][k];
  }
}

void StringKernel::strike(Hammer& h, double t) {
  Struck on[3];
  int count = 0;
  while (count < 3 && h.strings[count] >= 0) {
    const auto s = static_cast<std::size_t>(h.strings[count]);
    const StringState& x = strings[s];
    const Now& now = now_[s];
    Struck& one = on[count++];
    one.back = now.open * (x.normal[0] * (now.arriving[0][0] + now.arriving[0][1]) + x.normal[1] * (now.arriving[1][0] + now.arriving[1][1]));
    one.mobility = now.open / (2.0 * sets[s].impedance);
    one.extension = x.extension;
    one.speed = x.contactSpeed;
    one.force = 0.0;
  }
  const Solved solved = solveHammer(h.speed, h.force, on, count, 0.5 * t, 1.0 / h.mass, h.law);
  diagnostics.count(solved.steps);
  h.speed = solved.value;
  h.force = 0.0;
  bool gone = h.speed < 0.0;
  for (int k = 0; k < count; ++k) {
    StringState& x = strings[static_cast<std::size_t>(h.strings[k])];
    const double u = h.speed - on[k].back - on[k].mobility * on[k].force;
    x.extension += 0.5 * t * (u + x.contactSpeed);
    x.contactSpeed = u;
    now_[static_cast<std::size_t>(h.strings[k])].struck = on[k].force;
    h.force += on[k].force;
    gone = gone && x.extension < -kHammerClear;
  }
  if (gone) h.on = false;                              // caught by the action
}

/// Share of the bow force on each group, for hair centred `place` samples from the contact point.
void StringKernel::spreadHair(StringState& x, const StringSet& p, double place) const {
  const int centre = layout.groups / 2;
  const double half = std::max(x.hairHalf, 0.5);
  std::fill(x.share + x.hairFrom, x.share + std::max(x.hairFrom, x.hairTo), 0.0);
  int first = std::max(0, centre + static_cast<int>(std::floor(std::max(-double(p.nutGap), place - half - 0.5))));
  int last = std::min(layout.groups, centre + static_cast<int>(std::ceil(std::min(double(p.bridgeGap), place + half + 0.5))) + 1);
  double total = 0.0;
  for (int g = first; g < last; ++g) {
    const int o = g - centre;
    if (o < -p.nutGap || o > p.bridgeGap) continue;
    x.share[g] = std::max(0.0, std::min(o + 0.5, place + half) - std::max(o - 0.5, place - half));
    total += x.share[g];
  }
  if (total == 0.0) {                                  // all the hair is beyond an end: the nearest group takes it
    first = centre + (place < 0 ? -p.nutGap : p.bridgeGap);
    last = first + 1;
    x.share[first] = total = 1.0;
  }
  for (int g = first; g < last; ++g) x.share[g] /= total;
  x.hairFrom = first;
  x.hairTo = last;
}

/// What the waves under a place of the string give as speed, `offset` samples from the contact point towards the bridge.
double StringKernel::heard(const StringState& x, const StringSet& p, int axis, int offset, int at) const {
  const int size = layout.lineSize;
  return offset >= 0 ? x.r1[axis][wrap(at - offset, size)] + x.l1[axis][wrap(at - p.dist + offset, size)]
                     : x.n2[axis][wrap(at + offset, size)] + x.n3[axis][wrap(at - p.nutGap - offset, size)];
}

/// Hair on the string, with the torsional waves that it makes. held: a finger pulls the string, the bow does not touch it. atContact: the friction at the contact point; the rest goes into the lines.
void StringKernel::bow(int s, int i, int at, double t, const Controls& c, double close, bool held, double& atContact) {
  const StringSet& p = sets[static_cast<std::size_t>(s)];
  StringState& x = strings[static_cast<std::size_t>(s)];
  const Now& now = now_[static_cast<std::size_t>(s)];
  const int size = layout.lineSize, centre = layout.groups / 2, axes = layout.axes;
  const double zz = 2.0 * p.impedance, qd = now.open, zt = 2.0 * p.torsion[0];
  // Torsional waves reaching the bow, from the bridge and from the nut.
  const double moved = c.bowPlace ? 2.0 * c.bowPlace[i] : 0.0;
  double d = std::max(1.0, p.torsion[1] - moved / p.torsion[2]);
  int whole = static_cast<int>(d);
  const double fromBridge = -((1.0 - d + whole) * x.torsionBridge[wrap(at - whole, size)] + (d - whole) * x.torsionBridge[wrap(at - whole - 1, size)]);
  d = std::max(1.0, (now.delay + p.torsion[5] + moved) / p.torsion[2]);
  whole = static_cast<int>(d);
  x.torsionLow = p.torsion[3] * ((1.0 - d + whole) * x.torsionNut[wrap(at - whole, size)] + (d - whole) * x.torsionNut[wrap(at - whole - 1, size)]) +
                 p.torsion[4] * x.torsionLow;
  const double fromNut = -x.torsionLow;
  double twisting = 0.0;
  const double normal = c.bowForce ? c.bowForce[i] : 0.0;
  if (normal > 0.0 && !held) {
    if (c.bowPlace) spreadHair(x, p, c.bowPlace[i]);
    if (x.warmFrom == x.warmTo) {
      x.warmFrom = x.hairFrom;
      x.warmTo = x.hairTo;
    } else {
      x.warmFrom = std::min(x.warmFrom, x.hairFrom);
      x.warmTo = std::max(x.warmTo, x.hairTo);
    }
    const double speed = c.bowSpeed ? c.bowSpeed[i] : 0.0, twist = fromBridge + fromNut, hair = rosin.hairDamping + t * rosin.hairStiffness;
    x.travel += speed * t;
    int count = 0;
    for (int g = x.hairFrom; g < x.hairTo; ++g) {
      const double w = x.share[g];
      if (w <= 0.0) continue;
      const int o = g - centre;                        // samples towards the bridge
      double in = 0.0;
      for (int a = 0; a < axes; ++a)
        in += x.bowDirection[a] * (o == 0 ? qd * (now.arriving[a][0] + now.arriving[a][1]) : heard(x, p, a, o, at));
      // Friction: different hairs, so another place in the profile.
      double y = x.travel / rosin.grain + 997.0 * g;
      const double floor = std::floor(y);
      y -= floor;
      const int here = modulo(static_cast<long long>(floor), rosin.hairSize);
      const double rough = (1.0 - y) * rosin.hair[here] + y * rosin.hair[here + 1 == rosin.hairSize ? 0 : here + 1];
      y = x.temperature[g] / rosin.frictionStep;
      const int row = static_cast<int>(std::min(y, double(rosin.frictionSize - 2)));
      y = std::min(y - row, 1.0);
      const double mu = rough * ((1.0 - y) * rosin.friction[row] + y * rosin.friction[row + 1]);
      // Hair: spring and damper in parallel, backward Euler.
      const auto k = static_cast<std::size_t>(count++);
      const double give = w * hair;
      pull_[k] = speed + w * rosin.hairStiffness * x.hairStretch[g] / give - in - twist;
      mobility_[k] = (o == 0 ? qd : 1.0) / zz + 1.0 / give;
      limit_[k] = mu * w * normal;
      active_[k] = g;
    }
    const Solved solved = solveBow(pull_.data(), mobility_.data(), limit_.data(), 1.0 / zt, groupForce_.data(), count);
    diagnostics.count(solved.steps);
    twisting = solved.value;
    // Area ~ force: the heat capacity and the mean flux scale with it, conduction with the radius.
    const double root = std::sqrt(normal), flux = rosin.heat[2] * normal / std::sqrt(root);
    for (int n = 0; n < count; ++n) {
      const auto k = static_cast<std::size_t>(n);
      const int g = active_[k], o = g - centre;
      const double w = x.share[g], f = groupForce_[k], slip = pull_[k] - mobility_[k] * f - twisting / zt;
      x.hairStretch[g] += t * (f - w * rosin.hairStiffness * x.hairStretch[g]) / (w * hair);
      const double lost = rosin.heat[1] * root + flux * std::sqrt(std::abs(slip)), capacity = rosin.heat[0] * normal;
      x.temperature[g] = (capacity * x.temperature[g] + t * std::abs(f * slip) / w) / (capacity + t * lost);
      if (o == 0) {
        atContact = f;
        continue;
      }
      for (int a = 0; a < axes; ++a) {
        const double y = f * x.bowDirection[a] / zz;
        if (o > 0) {
          x.r1[a][wrap(at - o, size)] += y;
          x.l1[a][wrap(at - p.dist + o, size)] += y;
        } else {
          x.n3[a][wrap(at - p.nutGap - o, size)] += y;
          x.n2[a][wrap(at + o, size)] += y;
        }
      }
    }
  } else {
    for (int g = x.warmFrom; g < x.warmTo; ++g) {      // hair off the string
      x.temperature[g] *= 1.0 - close;
      if (x.temperature[g] < 1e-9) x.temperature[g] = 0.0;
      x.hairStretch[g] = 0.0;
    }
  }
  x.torsionBridge[at] = fromNut + twisting / zt;
  x.torsionNut[at] = fromBridge + twisting / zt;
}

/// Light finger `place` samples from the contact point: a resistance 2 Z0 rho, on the two samples around it.
void StringKernel::rub(StringState& x, const StringSet& p, double place, double rho, int at) const {
  const int size = layout.lineSize, whole = static_cast<int>(std::floor(place));
  for (int k = 0; k < 2; ++k) {
    double y = place - whole;
    y = rho * (k ? y : 1.0 - y);
    y /= 1.0 + y;
    const int o = whole + k;
    if (o == 0 || y == 0.0) continue;                  // the contact point has its own damper
    for (int a = 0; a < layout.axes; ++a) {
      const double taken = y * heard(x, p, a, o, at);
      if (o > 0) {
        x.r1[a][wrap(at - o, size)] -= taken;
        x.l1[a][wrap(at - p.dist + o, size)] -= taken;
      } else {
        x.n2[a][wrap(at + o, size)] -= taken;
        x.n3[a][wrap(at - p.nutGap - o, size)] -= taken;
      }
    }
  }
}

/// Finger, pick and bow of a string, then the waves that leave its contact point.
void StringKernel::leave(int s, int i, int at, double t, const Controls& c, double close) {
  const StringSet& p = sets[static_cast<std::size_t>(s)];
  StringState& x = strings[static_cast<std::size_t>(s)];
  Now& now = now_[static_cast<std::size_t>(s)];
  const double gate = x.stage == Stage::Pulling ? 1.0 : x.stage == Stage::Releasing ? 0.5 * (1.0 + std::cos(kPi * x.fade)) : 0.0;
  const double zz = 2.0 * p.impedance, qd = now.open;
  double push = now.struck, rubbed = 0.0;
  now.struck = 0.0;
  if (gate > 0.0) {
    const double in = x.normal[0] * (now.arriving[0][0] + now.arriving[0][1]) + x.normal[1] * (now.arriving[1][0] + now.arriving[1][1]);
    const double free = (x.stage == Stage::Pulling ? x.pullSpeed : 0.0) - qd * in;
    const ContactLaw law{gate * x.law.stiffness, x.law.exponent, x.law.damping};
    const Solved solved = solveContact(x.extension + 0.5 * t * x.contactSpeed, free, qd / zz, 0.5 * t, law);
    diagnostics.count(solved.steps);
    push = solved.value;
    const double u = free - push * qd / zz;
    x.extension += 0.5 * t * (u + x.contactSpeed);
    x.contactSpeed = u;
  }
  if (x.bowed) bow(s, i, at, t, c, close, gate > 0.0, rubbed);
  for (int a = 0; a < axes_[static_cast<std::size_t>(s)]; ++a) {
    const double f = push * x.normal[a] + rubbed * x.bowDirection[a];
    const double speed = qd * (now.arriving[a][0] + now.arriving[a][1] + f / zz);
    x.r1[a][at] = speed - now.arriving[a][1];
    x.n2[a][at] = speed - now.arriving[a][0];
  }
  x.touch += close * (x.touchTarget - x.touch);
  if (x.touch > 1e-6) rub(x, p, x.touchAt, x.touch / zz, at);
  if (x.stage == Stage::Pulling && push >= x.releaseForce) {
    x.stage = Stage::Releasing;
    x.fade = 0.0;
  } else if (x.stage == Stage::Releasing) {
    x.fade += 1.0 / x.releaseSamples;
    if (x.fade >= 1.0) x.stage = Stage::Idle;
  }
  if (x.restIn > 0 && --x.restIn == 0 && x.stage == Stage::Idle) rest(x);
}

void StringKernel::rest(StringState& x) {
  const auto empty = [](double* p, int n) { std::fill(p, p + n, 0.0); };
  x.resting = true;
  x.squareSum = x.smooth = x.torsionLow = 0.0;
  empty(x.square, layout.squareSize);
  if (!layout.keyboard) {
    empty(x.torsionBridge, layout.lineSize);
    empty(x.torsionNut, layout.lineSize);
  }
  for (int a = 0; a < 2; ++a) {
    for (double* line : {x.r1[a], x.l1[a], x.n2[a], x.n3[a]}) empty(line, layout.lineSize);
    empty(x.lossHistory[a], 2 * layout.taps);
  }
  empty(x.allpass, 4 * layout.sections);
}

/// The device hears one place of the string and pushes another from the next sample on.
void StringKernel::sustain(int i, int at) {
  Sustainer& d = sustainer;
  StringState& x = strings[static_cast<std::size_t>(d.string)];
  const StringSet& p = sets[static_cast<std::size_t>(d.string)];
  const int size = layout.lineSize;
  double in = 0.0;
  for (int m = 0; m < d.sense.count; ++m) in += d.sense.weight[m] * heard(x, p, 0, d.sense.first + m, at);
  d.seed = (d.seed * 1103515245 + 12345) % 2147483648;                    // even noise, the same at each run
  in += d.noise * 3.4641 * (static_cast<double>(d.seed) / 2147483648.0 - 0.5);
  d.slow += d.low * (in - d.slow);
  d.heard += d.high * (in - d.slow - d.heard);
  const double limit = sustainerLimit ? sustainerLimit[i] : 0.0;
  d.force += d.coil * (limit * std::tanh(d.polarity * d.gain * d.heard) - d.force);
  const double f = d.force / (2.0 * p.impedance);
  for (int m = 0; m < d.push.count; ++m) {
    const double y = d.push.weight[m] * f;
    const int o = d.push.first + m;
    if (o > 0) {
      x.r1[0][wrap(at - o, size)] += y;
      x.l1[0][wrap(at - p.dist + o, size)] += y;
    } else if (o == 0) {
      x.r1[0][at] += y;
      x.n2[0][at] += y;
    } else {
      x.n2[0][wrap(at + o, size)] += y;
      x.n3[0][wrap(at - p.nutGap - o, size)] += y;
    }
  }
}

void StringKernel::run(int n, const Controls* controls, double* bodyOut, double* sideOut, Table& coilOut) {
  static const Controls kNothing;
  const auto of = [&](int s) -> const Controls& { return controls ? controls[s] : kNothing; };
  // Strings that are computed in this call: with a whole keyboard, most of them rest.
  awake_.clear();
  awakeSlow_ = 0;
  for (int s = 0; s < layout.strings; ++s) {
    StringState& x = strings[static_cast<std::size_t>(s)];
    std::fill(arrived_.begin() + 2 * s, arrived_.begin() + 2 * s + 2, 0.0);
    std::fill(bridgeSpeed_.begin() + 2 * s, bridgeSpeed_.begin() + 2 * s + 2, 0.0);
    now_[static_cast<std::size_t>(s)] = Now{};
    if (x.resting) continue;
    awake_.push_back(s);                               // the room is there
    awakeSlow_ += s < layout.fast;
    if (!x.bowed) continue;
    int from, to;
    inUse(x.share, layout.groups, x.hairFrom, x.hairTo);
    inUse(x.temperature, layout.groups, x.warmFrom, x.warmTo);
    inUse(x.hairStretch, layout.groups, from, to);
    if (x.warmFrom == x.warmTo) x.warmFrom = from, x.warmTo = to;
    else if (to > from) x.warmFrom = std::min(x.warmFrom, from), x.warmTo = std::max(x.warmTo, to);
  }
  struck_.clear();
  for (std::size_t k = 0; k < hammers.size(); ++k)
    if (hammers[k].on) struck_.push_back(static_cast<int>(k));
  const int awake = static_cast<int>(awake_.size());
  const double dt = 1.0 / layout.fs, close[2] = {1.0 - std::exp(-dt / kLanding), 1.0 - std::exp(-0.5 * dt / kLanding)};
  for (int i = 0; i < n; ++i) {
    // FAST strings take two steps for one of the body: they feel the speed of the bridge held over both, and the body feels the mean of
    // their two forces. The work given on one side is exactly the work received on the other. The first step comes before the bridge,
    // which needs the wave of the second.
    for (int part = awakeSlow_ < awake ? 0 : 1; part < 3; ++part) {
      if (part == 1) layout.precise ? bridge(exact_, i, bodyOut, sideOut) : bridge(light_, i, bodyOut, sideOut);
      const bool slow = part == 2;
      const int first = slow ? 0 : awakeSlow_, last = slow ? awakeSlow_ : awake;
      if (first == last) continue;
      const long long step = slow ? position : 2 * position + part;
      const double t = slow ? dt : 0.5 * dt, landing = close[slow ? 0 : 1];
      const int at = static_cast<int>(step % layout.lineSize);
      const int* turn = awake_.data();                 // a string that has just come to rest is computed until the end of the call: it is empty
      for (int one = first; one < last; ++one) read(turn[one], i, step, at, of(turn[one]), landing);
      int one = first;
      for (; one + 4 <= last; one += 4) disperse(turn + one);
      for (; one < last; ++one) disperse(turn[one], 0);
      for (one = first; one < last; ++one) arrive(turn[one], i, at, of(turn[one]));
      for (const int k : struck_)
        if (Hammer& h = hammers[static_cast<std::size_t>(k)]; h.on && (h.strings[0] < layout.fast) == slow) strike(h, t);
      for (one = first; one < last; ++one) {
        const int s = awake_[static_cast<std::size_t>(one)];
        if (!strings[static_cast<std::size_t>(s)].resting) leave(s, i, at, t, of(s), landing);
      }
    }
    // Pickups: speed of the strings, read only.
    const int at = static_cast<int>(position % layout.lineSize);
    for (std::size_t r = 0; r < coils.size(); ++r) {
      const Coil& coil = coils[r];
      const StringState& x = strings[static_cast<std::size_t>(coil.string)];
      const StringSet& p = sets[static_cast<std::size_t>(coil.string)];
      double sum[2] = {0.0, 0.0};
      const int size = layout.lineSize, middle = std::min(std::max(-coil.first, 0), layout.coilWidth);      // weights on the nut side
      // Both waves are read along the string: one forwards in its line, the other backwards, in stretches where neither starts again.
      const auto read = [&](const double* const* ahead, const double* const* back, int up, int down, int from, int to) {
        for (int m = from; m < to;) {
          const int run = std::min({to - m, size - up, down + 1});
          const double *weight = coil.weight + m, *f0 = ahead[0] + up, *f1 = ahead[1] + up, *b0 = back[0] + down, *b1 = back[1] + down;
          double x0 = 0.0, x1 = 0.0;
          for (int k = 0; k < run; ++k) {
            x0 += weight[k] * (f0[k] + b0[-k]);
            x1 += weight[k] * (f1[k] + b1[-k]);
          }
          sum[0] += x0;
          sum[1] += x1;
          m += run;
          up = up + run == size ? 0 : up + run;
          down = down < run ? size - 1 : down - run;
        }
      };
      read(x.n2, x.n3, wrap(at + coil.first, size), wrap(at - p.nutGap - coil.first, size), 0, middle);
      read(x.l1, x.r1, wrap(at - p.dist + coil.first + middle, size), wrap(at - coil.first - middle, size), middle, layout.coilWidth);
      for (int a = 0; a < 2; ++a) coilOut[static_cast<int>(2 * r) + a][i] = sum[a];
    }
    if (sustainer.string >= 0) sustain(i, at);
    ++position;
  }
}

}  // namespace vibestrings
