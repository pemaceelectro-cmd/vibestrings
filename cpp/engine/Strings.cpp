#include "Strings.h"

#include <cmath>
#include <numeric>
#include <stdexcept>
#include <string>

namespace vibestrings {

namespace {

constexpr double kPopForce = 3.0, kPopPlace = 0.215;         // of performance/slap.py: pull per N of an ordinary pluck, m from the bridge
constexpr double kThumbSpeed = 0.6;                          // m/s per N
constexpr double kThumbPlace = 0.255, kThumbMass = 0.030;    // of exciters/slap.py: m, kg
const ContactLaw kThumb{1.6e6, 1.5, 0.3};
const PluckProfile kHook{{6.0e5, 2.0, 1.0}, 0.25e-3, 0.40, 0.08};
// The sustainer, of exciters/sustainer.py: m from the bridge to its middle, between its coils, of each coil; s/m; Hz; m/s.
constexpr double kDevicePlace = 0.162, kDeviceSpacing = 33e-3, kDeviceAperture = 10e-3, kDeviceGain = 25.0;
constexpr double kDeviceLow = 30.0, kDeviceHigh = 6000.0, kDeviceCoil = 120.0, kDeviceNoise = 1e-4;
constexpr double kStill = 2e-5;                              // m/s at the pickups: nearly 90 dB under a note

/// An array that the file must have.
template <class T>
ArrayView<T> need(ArrayView<T> x, const std::string& name) {
  if (!x) throw std::runtime_error("the file has no " + name);
  return x;
}

/// Mean of the velocity around a place: a raised cosine, of total width twice the aperture, for samples `step` apart. dist: of the bridge.
void window(Sustainer::Window& out, double place, double step, int reach, int dist) {
  constexpr int kPoints = 400;
  double weight[Sustainer::kWidest] = {}, sum = 0.0;
  const auto at = [&](int k) { return std::min(double(reach), std::max(1.0, (place + ((k + 0.5) / kPoints * 2 - 1) * kDeviceAperture) / step)); };
  const int first = static_cast<int>(std::floor(at(0)));
  int last = first;
  for (int k = 0; k < kPoints; ++k) {
    const double x = at(k), share = 0.5 * (1 + std::cos(kPi * ((k + 0.5) / kPoints * 2 - 1)));
    const int whole = std::min(static_cast<int>(std::floor(x)), reach - 1), m = whole - first;
    if (m + 1 >= Sustainer::kWidest) break;
    weight[m] += share * (1 - (x - whole));
    weight[m + 1] += share * (x - whole);
    sum += share;
    last = std::max(last, whole + 1);
  }
  out.count = last - first + 1;
  out.first = dist - last;
  for (int m = 0; m < out.count; ++m) out.weight[m] = weight[out.count - 1 - m] / sum;
}

double sign(double x) { return x > 0.0 ? 1.0 : x < 0.0 ? -1.0 : 0.0; }

}  // namespace

double node(double length, int partial, double nearest) {
  for (int k = partial / 2; k > 0; --k)
    if (std::gcd(k, partial) == 1 && length * k / partial > nearest) return length * k / partial;
  return 0.0;
}

double between(const ArrayView<double>& table, int s, double stop) {
  const int last = static_cast<int>(table.shape(1)) - 1;
  const double at = std::min(double(last), std::max(0.0, stop));
  const int k = std::min(static_cast<int>(at), std::max(0, last - 1));
  const double* row = table.row(s);
  return last == 0 ? row[0] : row[k] + (row[k + 1] - row[k]) * (at - k);
}

// --- coefficients

StringBank::StringBank(const InstrumentFile& file, const std::string& prefix, const std::string& bodies) {
  const auto numbers = [&](const char* name) { return need(file.numbers(prefix + "/" + name), name); };
  const auto integers = [&](const char* name) { return need(file.integers(prefix + "/" + name), name); };
  const auto number = [&](const char* name) { return file.number(prefix + "/" + name); };
  const auto physics = numbers("physics");
  const auto firsts = integers("first_stop"), reaches = integers("reach");
  strings = static_cast<int>(physics.shape(0));
  sets = static_cast<int>(firsts.size());
  if (strings < 1 || strings > kMostStrings || sets < 1) throw std::runtime_error("the file has strings that this engine does not play");
  step = static_cast<int>(number("stops_per_set"));
  for (int k = 0; k < sets; ++k) first.push_back(static_cast<int>(firsts[static_cast<std::size_t>(k)]));
  for (int s = 0; s < strings; ++s) {
    reach.push_back(static_cast<int>(reaches[static_cast<std::size_t>(s)]));
    openLength.push_back(physics(s, 0));
    speed_.push_back(std::sqrt(physics(s, 3) / physics(s, 4)));
  }
  pressureFactor = file.number("pressure_factor");
  layout.strings = layout.fast = strings;
  layout.axes = static_cast<int>(number("axes"));
  layout.fs = number("fs");
  layout.lineSize = static_cast<int>(number("line_size"));
  layout.squareSize = static_cast<int>(number("square_size"));

  const auto allpass = numbers("set/ap_coef"), loss = numbers("set/loss"), torsion = numbers("set/torsion"), hair = numbers("set/hair_share");
  const auto far = numbers("set/far_delay"), stretch = numbers("set/stretch"), pitch = numbers("set/pitch"), length = numbers("set/length");
  const auto dist = integers("set/dist"), nut = integers("set/nut_gap"), bridge = integers("set/bridge_gap"), period = integers("set/period");
  const auto sections = integers("set/ap_m"), taps = integers("set/loss_n");
  layout.sections = static_cast<int>(allpass.shape(2));
  layout.taps = static_cast<int>(loss.shape(2));
  layout.groups = static_cast<int>(hair.shape(2));
  for (int k = 0; k < sets; ++k)
    for (int s = 0; s < strings; ++s) {
      StringSet x;
      x.impedance = physics(s, 2);
      x.farDelay = far(k, s);
      x.stretch = stretch(k, s);
      x.pitch = pitch(k, s);
      x.dist = static_cast<int>(dist(k, s));
      x.nutGap = static_cast<int>(nut(k, s));
      x.bridgeGap = static_cast<int>(bridge(k, s));
      x.period = static_cast<int>(period(k, s));
      x.sections = static_cast<int>(sections(k, s));
      x.taps = static_cast<int>(taps(k, s));
      x.allpass = allpass.row(k, s);
      x.loss = loss.row(k, s);
      x.torsion = torsion.row(k, s);
      x.hairShare = hair.row(k, s);
      coefficients_.push_back(x);
      spacing_.push_back(2.0 * length(k, s) * x.pitch / layout.fs);
    }
  cents_ = numbers("cents");
  bendFirst_ = integers("bend/first");
  bendCount_ = integers("bend/count");
  bendCents_ = numbers("bend/cents");
  bendDelay_ = numbers("bend/delay");

  const auto ofBody = [&](const char* name) { return need(file.numbers(bodies + prefix + "/body/" + name), name); };
  const auto shares = ofBody("ports");
  body.modes = layout.modes = static_cast<int>(shares.shape(0));
  body.cv = ofBody("cv").data();
  body.cq = ofBody("cq").data();
  body.cf = ofBody("cf").data();
  body.radiation = ofBody("radiation").data();
  body.velocityRadiation = ofBody("velocity_radiation").data();
  ports.resize(2 * strings, body.modes);
  for (int k = 0; k < body.modes; ++k)
    for (int j = 0; j < 2 * strings; ++j) ports[j][k] = shares(k, j);
  solve = ofBody("solve").data();
  drive = ofBody("drive").data();

  const auto friction = numbers("bow/friction"), profile = numbers("bow/hair"), heat = numbers("bow/heat");
  bowWidth = number("bow/width");
  rosin.hairDamping = number("bow/hair_damping");
  rosin.hairStiffness = number("bow/hair_stiffness");
  rosin.frictionStep = number("bow/friction_step");
  rosin.grain = number("bow/grain");
  rosin.friction = friction.data();
  rosin.frictionSize = static_cast<int>(friction.size());
  rosin.hair = profile.data();
  rosin.hairSize = static_cast<int>(profile.size());
  for (std::size_t k = 0; k < 3; ++k) rosin.heat[k] = heat[k];

  const auto readString = integers("read_string"), readPickup = integers("read_pickup");
  for (std::size_t r = 0; r < readString.size(); ++r) {
    coilString.push_back(static_cast<int>(readString[r]));
    coilPickup.push_back(static_cast<int>(readPickup[r]));
  }
  readFirst_ = integers("set/read_first");
  readWeight_ = numbers("set/read_weight");
  readLaw_ = numbers("set/read_law");
  layout.coilWidth = static_cast<int>(readWeight_.shape(2));
}

int StringBank::setOf(int s, double stop) const {
  if (stop < 0.5) return 0;
  const int most = reach[static_cast<std::size_t>(s)];
  return std::min(1 + static_cast<int>((stop - 0.5) / step), most ? 1 + (most - 1) / step : 0);
}

double StringBank::offset(int s, double stop) const { return between(cents_, s, stop) + tuning[s]; }

double StringBank::delay(int s, int k, double cents) const {
  const auto from = bendFirst_(k, s);
  return interpolate(cents - 100.0 * first[static_cast<std::size_t>(k)], bendCents_.data() + from, bendDelay_.data() + from, static_cast<int>(bendCount_(k, s)));
}

double StringBank::place(int s, int k, double metres) const { return set(k, s).dist - metres / spacing(s, k); }

double StringBank::hairHalf(int s) const { return 0.5 * bowWidth * layout.fs / speed_[static_cast<std::size_t>(s)]; }

Coil StringBank::coil(int k, std::size_t row) const {
  return {coilString[row], coilPickup[row], static_cast<int>(readFirst_(k, row)), readWeight_.row(k, row)};
}

FluxLaw StringBank::law(int k, std::size_t row) const { return FluxLaw::from(readLaw_.row(k, row)); }

// --- strings on a body

void release(StringKernel& kernel, int s, const double* const port[2], double force, double angle, const PluckProfile& profile,
             double speed, double share) {
  constexpr double keep = 0.3;                         // what the finger lets vibrate of the note before
  // The string starts from the shape that the slow pull gives it: two straight lines, at rest. In terms of waves, constant values on the
  // lines; the body is under the same static force. A string at twice the rate gives the body the mean of two samples: nothing changes for
  // a constant force.
  StringState& x = kernel.strings[static_cast<std::size_t>(s)];
  const StringSet& p = kernel.sets[static_cast<std::size_t>(s)];
  const StringLayout& layout = kernel.layout;
  x.resting = false;
  x.restIn = 0;
  x.damper = x.damperTarget = x.absorb = x.absorbTarget = 0.0;
  const double direction[2] = {std::cos(angle), std::sin(angle)};
  double waves = 0.0;
  for (int a = 0; a < 2; ++a) {
    const double f = a < layout.axes ? force * direction[a] : 0.0, near = f * (1.0 - share) / (2.0 * p.impedance), far = f * share / (2.0 * p.impedance);
    for (int k = 0; k < layout.lineSize; ++k) {
      x.r1[a][k] = keep * x.r1[a][k] + near;
      x.l1[a][k] = keep * x.l1[a][k] - near;
      x.n2[a][k] = keep * x.n2[a][k] + far;            // beyond the finger the string slopes the other way
      x.n3[a][k] = keep * x.n3[a][k] - far;
    }
    for (int m = 0; m < layout.sections; ++m) {
      double* state = x.allpass + 4 * m + a;
      const bool on = m < p.sections;
      state[0] = keep * state[0] + (on ? far * (1.0 - p.allpass[2 * m + 1]) : 0.0);
      state[2] = keep * state[2] + (on ? far * (1.0 - p.allpass[2 * m + 1]) : 0.0);
    }
    for (int k = 0; k < 2 * layout.taps; ++k) x.lossHistory[a][k] = keep * x.lossHistory[a][k] + far;
    waves += near * near;
    if (f != 0.0 && port[a]) kernel.lean(port[a], f * (1.0 - share));
  }
  for (int k = 0; k < layout.squareSize; ++k) x.square[k] = keep * keep * x.square[k] + waves;
  x.squareSum = keep * keep * x.squareSum + waves * p.period;
  x.smooth = x.squareSum;
  x.normal[0] = direction[0];
  x.normal[1] = direction[1];
  x.pullSpeed = speed * force / kPluckReference;
  x.law = profile.law;
  x.releaseForce = force;
  const double rate = s < layout.fast ? layout.fs : 2.0 * layout.fs;
  x.releaseSamples = std::max(1.0, profile.releaseTime(force, p.impedance) * rate);
  x.extension = profile.pressed(force);
  x.contactSpeed = x.fade = 0.0;
  x.stage = Stage::Releasing;
}

WaveStrings::WaveStrings(const StringBank& bank, bool precise) : bank_(bank) {
  kernel_.solve = bank.solve;
  kernel_.drive = bank.drive;
  kernel_.rosin = bank.rosin;
  kernel_.coils.resize(bank.coilString.size());
  StringLayout layout = bank.layout;
  layout.precise = precise;
  kernel_.prepare(layout, bank.body, bank.ports);
  laws_.resize(bank.coilString.size());
  displacement_.resize(2 * bank.coilString.size());
  const int count = bank.strings;
  controls_.resize(static_cast<std::size_t>(count));
  for (Table* x : {&bowSpeed, &bowForce, &bowPlace, &bend_}) x->resize(count, kLongest);
  end_.resize(2 * count, kLongest);
  coilOut_.resize(2 * static_cast<int>(bank.coilString.size()), kLongest);
  body_.resize(kLongest);
  spare_.resize(4 * static_cast<std::size_t>(bank.layout.lineSize));
  pushes_.reserve(64);
  clear();
}

void WaveStrings::clear() {
  kernel_.clear();
  std::fill(displacement_.begin(), displacement_.end(), 0.0);
  pushes_.clear();
  pressed = hairMoved_ = false;
  for (int s = 0; s < bank_.strings; ++s) {
    use(s, 0);
    std::copy(bank_.set(0, s).hairShare, bank_.set(0, s).hairShare + bank_.layout.groups, state(s).share);
    stopAt[s] = sway[s] = pace_[s] = swayed_[s] = slides_[s] = 0.0;
    target_[s] = pitch_[s] = bank_.offset(s, 0.0);
    placed[s] = false;
  }
}

double WaveStrings::length(int s, double semitones) const { return bank_.openLength[static_cast<std::size_t>(s)] * std::pow(2.0, -semitones / 12.0); }

bool WaveStrings::canTouch(int s, double semitones, int partial, double nearest) const {
  const int k = bank_.setOf(s, semitones);
  const double place = node(length(s, semitones), partial, nearest);
  if (place <= 0.0) return false;
  const double at = bank_.place(s, k, place);
  return -bank_.set(k, s).nutGap <= at && at <= bank_.set(k, s).dist - 2;
}

void WaveStrings::use(int s, int k) {
  kernel_.sets[static_cast<std::size_t>(s)] = bank_.set(k, s);
  for (std::size_t r = 0; r < kernel_.coils.size(); ++r)
    if (bank_.coilString[r] == s) {
      kernel_.coils[r] = bank_.coil(k, r);
      laws_[r] = bank_.law(k, r);
    }
  used_[s] = k;
  if (kernel_.sustainer.string == s) placeSustainer(s);
}

/// Both coils over the part of the string that the lines describe: the device moves towards the bridge if it has to.
bool WaveStrings::placeSustainer(int s) {
  const StringSet& p = bank_.set(used_[s], s);
  const double step = bank_.spacing(s, used_[s]), half = 0.5 * kDeviceSpacing;
  const int most = p.dist + p.nutGap;
  const double place = std::min(kDevicePlace, most * step - half - kDeviceAperture);
  if (place <= half + kDeviceAperture) return false;
  window(kernel_.sustainer.sense, place - half, step, most, p.dist);
  window(kernel_.sustainer.push, place + half, step, most, p.dist);
  return true;
}

bool WaveStrings::sustain(int s, bool harmonic) {
  if (length(s, stopAt[s]) <= kDevicePlace + 0.5 * kDeviceSpacing + kDeviceAperture || !placeSustainer(s)) return false;
  Sustainer& d = kernel_.sustainer;
  const auto corner = [&](double f) { return 1.0 - std::exp(-2.0 * kPi * f / fs()); };
  d.gain = kDeviceGain;
  d.noise = kDeviceNoise * std::sqrt(fs() / 48000.0);
  d.low = corner(kDeviceLow), d.high = corner(kDeviceHigh), d.coil = corner(kDeviceCoil);
  d.slow = d.heard = d.force = 0.0;
  d.polarity = harmonic ? -1.0 : 1.0;
  d.seed = s + 1;
  d.string = s;
  StringState& x = state(s);
  x.resting = false;
  x.restIn = 0;
  x.damperTarget = x.absorbTarget = 0.0;
  return true;
}

/// Other filters at the nut, and the contact point elsewhere: the waves keep their place on the string, as when a finger lands.
void WaveStrings::change(int s, int k) {
  StringState& x = state(s);
  const StringSet before = bank_.set(used_[s], s);
  use(s, k);
  const StringSet& after = bank_.set(k, s);
  const int size = bank_.layout.lineSize, d = before.dist, g = before.nutGap, d2 = after.dist, g2 = after.nutGap;
  std::copy(after.hairShare, after.hairShare + bank_.layout.groups, x.share);
  if (d != d2 || g != g2) {
    const long long last = kernel_.position - 1;       // the newest sample
    const auto at = [&](int age) { return modulo(last - age, size); };
    const int far = size - std::max(d, d2) - 1, count = std::min(d + g, d2 + g2);
    double *towards = spare_.data(), *away = towards + 2 * size;
    for (int a = 0; a < 2; ++a) {
      // In the order of the place on the string, from the bridge.
      std::fill(towards, towards + 2 * size, 0.0);
      for (int m = 0; m < count; ++m) towards[m] = m < d ? x.r1[a][at(d - 1 - m)] : x.n3[a][at(d + g - 1 - m)];
      for (int m = 0; m < d + far; ++m) away[m] = m < d ? x.l1[a][at(m)] : x.n2[a][at(m - d)];
      std::fill(x.r1[a], x.r1[a] + size, 0.0);
      std::fill(x.n3[a], x.n3[a] + size, 0.0);
      for (int m = 0; m < d2; ++m) x.r1[a][at(d2 - 1 - m)] = towards[m];
      for (int m = 0; m < g2; ++m) x.n3[a][at(g2 - 1 - m)] = towards[d2 + m];
      for (int m = 0; m < d2; ++m) x.l1[a][at(m)] = away[m];
      for (int m = 0; m < std::min(far, d + far - d2); ++m) x.n2[a][at(m)] = away[d2 + m];
    }
  }
  x.squareSum = 0.0;
  for (int m = 0; m < after.period; ++m) x.squareSum += x.square[m];
  std::fill(x.allpass + 4 * after.sections, x.allpass + 4 * bank_.layout.sections, 0.0);
}

void WaveStrings::stop(int s, double semitones, double seconds) {
  if (const int k = bank_.setOf(s, semitones); k != used_[s]) change(s, k);
  stopAt[s] = semitones;
  target_[s] = 100.0 * semitones + bank_.offset(s, semitones);
  pace_[s] = std::abs(target_[s] - pitch_[s]) / std::max(1.0, seconds * fs());
  slides_[s] = 0.0;
}

void WaveStrings::slide(int s, double semitones, double seconds) {
  stop(s, semitones);
  slideFrom_[s] = pitch_[s];
  slid_[s] = 0.0;
  slides_[s] = std::max(1.0, seconds * fs());
}

void WaveStrings::jump(int s, double semitones) {
  stop(s, semitones);
  pitch_[s] = target_[s];
  pace_[s] = 0.0;
}

void WaveStrings::pushEnd(int s, double seconds, double across, double along, double) {
  const int n = std::max(1, static_cast<int>(seconds * fs()));
  if (pushes_.size() < pushes_.capacity()) pushes_.push_back({s, n, across / n * fs(), along / n * fs()});
}

void WaveStrings::pluck(int s, double force, double angle, const PluckProfile& profile) {
  const StringSet& p = bank_.set(used_[s], s);
  const double* const port[2] = {bank_.ports[2 * s], bank_.ports[2 * s + 1]};
  release(kernel_, s, port, force, angle, profile, profile.speed, std::min(p.dist * 2.0 * p.pitch / fs(), 0.45));
}

bool WaveStrings::touch(int s, double place, double resistance) {
  StringState& x = state(s);
  if (resistance > 0.0) {
    const StringSet& p = bank_.set(used_[s], s);
    const double at = bank_.place(s, used_[s], place);
    if (at < -p.nutGap || at > p.dist - 2) return false;
    x.touchAt = at;
  }
  x.touchTarget = resistance;
  return true;
}

void WaveStrings::bow(int s, double angle) {
  StringState& x = state(s);
  x.resting = false;
  x.restIn = 0;
  x.damperTarget = x.absorbTarget = 0.0;
  x.bowDirection[0] = std::cos(angle);
  x.bowDirection[1] = std::sin(angle);
  x.bowed = true;
  x.hairHalf = bank_.hairHalf(s);
}

void WaveStrings::settleHair() {
  if (!hairMoved_) return;
  hairMoved_ = false;
  for (int s = 0; s < bank_.strings; ++s) {
    const double* share = bank_.set(used_[s], s).hairShare;
    std::copy(share, share + bank_.layout.groups, state(s).share);
  }
}

double WaveStrings::motion(int s) const {
  const StringSet& p = bank_.set(used_[s], s);
  return 2.0 * p.impedance * std::sqrt(std::max(0.0, state(s).squareSum) / p.period);
}

bool WaveStrings::silent() const {
  if (pressed || kernel_.sustainer.string >= 0) return false;
  for (const StringState& x : kernel_.strings)
    if (x.squareSum >= 1e-13 || x.stage != Stage::Idle) return false;
  return kernel_.bodyStill(1e-9);
}

int WaveStrings::sounding() const {
  int count = 0;
  for (const StringState& x : kernel_.strings) count += x.squareSum > 1e-9;
  return count;
}

/// Delay of a string for each sample of the block: the finger on its way, the vibrato and the wheel.
void WaveStrings::bends(int s, int n) {
  double* out = bend_[s];
  const double a = pitch_[s], b = target_[s], from = swayed_[s], to = sway[s];
  const int set = used_[s];
  if (a == b && from == to) {
    std::fill(out, out + n, bank_.delay(s, set, a + from));
    return;
  }
  const int pieces = 1 + n / 64;
  const auto way = [&](double x) {
    if (slides_[s] <= 0.0) return a + sign(b - a) * std::min(pace_[s] * x, std::abs(b - a));
    const double share = std::min(1.0, (slid_[s] + x) / slides_[s]);
    return slideFrom_[s] + (b - slideFrom_[s]) * share * share * (3.0 - 2.0 * share);
  };
  const auto at = [&](double x) { return bank_.delay(s, set, way(x) + from + (to - from) * x / n); };
  double x0 = 0.0, y0 = at(0.0);
  int i = 0;
  for (int k = 1; k <= pieces; ++k) {
    const double x1 = double(n) * k / pieces, y1 = at(x1);
    for (; i < n && i <= x1; ++i) out[i] = y0 + (y1 - y0) / (x1 - x0) * (i - x0);
    x0 = x1;
    y0 = y1;
  }
  if (slides_[s] > 0.0) {
    pitch_[s] = way(n);
    slid_[s] += n;
    if (slid_[s] >= slides_[s]) slides_[s] = 0.0, pitch_[s] = b;
  } else pitch_[s] = pace_[s] * n >= std::abs(b - a) ? b : way(n);
  swayed_[s] = to;
}

void WaveStrings::run(int n, double* pressure, Table& emf) {
  for (int s = 0; s < bank_.strings; ++s) {
    Controls& c = controls_[static_cast<std::size_t>(s)];
    bends(s, n);
    c.bend = bend_[s];
    c.bowSpeed = pressed ? bowSpeed[s] : nullptr;
    c.bowForce = pressed ? bowForce[s] : nullptr;
    c.bowPlace = pressed && placed[s] ? bowPlace[s] : nullptr;
    hairMoved_ = hairMoved_ || c.bowPlace;
    c.endSpeed[0] = c.endSpeed[1] = nullptr;
  }
  for (Push& push : pushes_) {
    Controls& c = controls_[static_cast<std::size_t>(push.string)];
    double* rows[2] = {end_[2 * push.string], end_[2 * push.string + 1]};
    if (!c.endSpeed[0])
      for (int a = 0; a < 2; ++a) {
        std::fill(rows[a], rows[a] + n, 0.0);
        c.endSpeed[a] = rows[a];
      }
    const int m = std::min(push.left, n);
    for (int i = 0; i < m; ++i) {
      rows[0][i] += push.across;
      rows[1][i] += push.along;
    }
    push.left -= m;
  }
  pushes_.erase(std::remove_if(pushes_.begin(), pushes_.end(), [](const Push& x) { return x.left <= 0; }), pushes_.end());
  kernel_.sustainerLimit = drive;
  kernel_.run(n, controls_.data(), body_.data(), nullptr, coilOut_);
  for (int i = 0; i < n; ++i) pressure[i] += bank_.pressureFactor * body_[static_cast<std::size_t>(i)];
  for (std::size_t r = 0; r < laws_.size(); ++r) {
    const int row = 2 * static_cast<int>(r);
    transduce(n, coilOut_[row], coilOut_[row + 1], laws_[r], &displacement_[2 * r], fs(), emf[bank_.coilPickup[r]]);
  }
}

// --- strings above a fingerboard

BoardBank::BoardBank(const InstrumentFile& file) {
  const auto numbers = [&](const std::string& name) { return need(file.numbers("board/" + name), name); };
  const auto integers = [&](const std::string& name) { return need(file.integers("board/" + name), name); };
  const auto number = [&](const std::string& name) { return file.number("board/" + name); };
  const auto physics = numbers("physics");
  const auto reaches = integers("reach");
  const int count = static_cast<int>(physics.shape(0)), sets = static_cast<int>(integers("first_stop").size());
  if (count < 1 || count > kMostStrings) throw std::runtime_error("the file has strings that this engine does not play");
  step = static_cast<int>(number("stops_per_set"));
  fs = number("fs");
  pluckPlace = file.number("pluck/place");
  thumb = file.number("pluck/slapped") != 0.0;
  cents = file.numbers("board/cents");
  if (cents && cents.shape(0) != physics.shape(0)) throw std::runtime_error("the file has strings that this engine does not play");
  if (numbers("keep").size() != kRelaxations) throw std::runtime_error("the file has strings that this engine does not play");
  for (int s = 0; s < count; ++s) {
    const std::string mine = std::to_string(s) + "/";
    BoardString x;
    reach.push_back(static_cast<int>(reaches[static_cast<std::size_t>(s)]));
    x.openLength = physics(s, 0);
    x.impedance = physics(s, 2);
    x.density = physics(s, 4);
    x.axial = physics(s, 5);
    x.keep = numbers("keep").data();
    x.board = numbers(mine + "board").data();
    x.hardness = number("hardness");
    x.friction = number("friction");
    x.fretHardness = number("fret_hardness");
    x.below = number("fret_height");
    x.frets = numbers(mine + "frets").data();
    x.fretCount = static_cast<int>(numbers(mine + "frets").size());
    x.modes = static_cast<int>(numbers(mine + "body/cv").size());
    x.cv = numbers(mine + "body/cv").data();
    x.cq = numbers(mine + "body/cq").data();
    x.cf = numbers(mine + "body/cf").data();
    x.ports = numbers(mine + "body/ports").data();
    x.reads = static_cast<int>(numbers(mine + "read_place").size());
    x.readPlace = numbers(mine + "read_place").data();
    x.readShare = numbers(mine + "read_share").data();
    for (int k = 0; k < sets; ++k) {
      const std::string at = mine + "grid/" + std::to_string(k) + "/";
      if (!file.has("board/" + at + "cells")) break;
      Grid g;
      g.cells = static_cast<int>(number(at + "cells"));
      g.tension = number(at + "tension");
      g.stiffness = number(at + "stiffness");
      g.air = number(at + "air");
      g.inner = number(at + "inner");
      g.share = numbers(at + "share").data();
      g.cents = numbers(at + "cents").data();
      g.lengths = numbers(at + "lengths").data();
      g.points = static_cast<int>(numbers(at + "cents").size());
      x.grids.push_back(g);
    }
    const auto owner = integers(mine + "read_pickup");
    const auto laws = numbers(mine + "read_law");
    pickup.emplace_back();
    law.emplace_back();
    for (std::size_t r = 0; r < owner.size(); ++r) {
      pickup.back().push_back(static_cast<int>(owner[r]));
      law.back().push_back(FluxLaw::from(laws.row(r)));
    }
    x.rows = static_cast<int>(owner.size());
    if (x.grids.empty()) throw std::runtime_error("the file has a string without a grid");
    strings.push_back(std::move(x));
  }
}

BoardStrings::BoardStrings(const BoardBank& bank, int threads) : bank_(bank), strings_(bank.strings.size()) {
  for (std::size_t s = 0; s < strings_.size(); ++s) {
    One& x = strings_[s];
    x.kernel.prepare(bank.strings[s], bank.fs);
    x.displacement.resize(2 * static_cast<std::size_t>(bank.strings[s].rows));
    x.out.resize(2 * bank.strings[s].rows, kLongest);
    x.ends.resize(2, kLongest);
    x.length.resize(kLongest);
    x.stopped.reset(new bool[kLongest]);
  }
  if (threads > 1 && strings_.size() > 1 && Helper::useful()) helper_ = std::make_unique<Helper>();
  pushes_.reserve(64);
  clear();
}

void BoardStrings::clear() {
  pushes_.clear();
  for (std::size_t s = 0; s < strings_.size(); ++s) {
    One& x = strings_[s];
    x.kernel.use(0);
    x.kernel.clear();
    x.kernel.stage = Stage::Idle;
    x.kernel.pressed = x.kernel.pressedSpeed = x.kernel.fade = x.kernel.hand = x.kernel.handTarget = x.kernel.touch = x.kernel.touchTarget = 0.0;
    x.awake = false;
    x.place = bank_.pluckPlace;
    x.touchPlace = x.end[0] = x.end[1] = 0.0;
    std::fill(x.displacement.begin(), x.displacement.end(), 0.0);
    stopAt[s] = sway[s] = pace_[s] = swayed_[s] = 0.0;
    target_[s] = pitch_[s] = bank_.offset(static_cast<int>(s), 0.0);
  }
}

double BoardStrings::length(int s, double semitones) const { return bank_.strings[static_cast<std::size_t>(s)].openLength * std::pow(2.0, -semitones / 12.0); }

void BoardStrings::stop(int s, double semitones, double seconds) {
  one(s).kernel.use(std::min(bank_.setOf(semitones), static_cast<int>(bank_.strings[static_cast<std::size_t>(s)].grids.size()) - 1));
  stopAt[s] = semitones;
  target_[s] = 100.0 * semitones + bank_.offset(s, semitones);
  pace_[s] = std::abs(target_[s] - pitch_[s]) / std::max(1.0, seconds * bank_.fs);
}

void BoardStrings::jump(int s, double semitones) {
  stop(s, semitones);
  pitch_[s] = target_[s];
  pace_[s] = 0.0;
}

void BoardStrings::pushEnd(int s, double seconds, double across, double along, double lifted) {
  if (!one(s).awake) return;                           // nothing is computed that could move
  const int n = std::max(1, static_cast<int>(seconds * bank_.fs));
  one(s).end[0] += lifted;
  if (pushes_.size() < pushes_.capacity()) pushes_.push_back({s, n, across / n, along / n});      // metres here, not a speed
}

/// The string leaves the finger that had pulled it: it starts from the shape of a slow pull.
void BoardStrings::pull(int s, double force, double angle, const PluckProfile& profile, double place) {
  One& x = one(s);
  BoardKernel& k = x.kernel;
  x.awake = true;
  x.place = place;
  const Grid& g = k.grid();
  const int n = g.cells;
  const double length = g.length(pitch_[s]), h = length / n;
  const double corner = std::min(std::max(n - std::min(place, 0.45 * length) / h, 1.0), n - 1.0);      // counted from the stop
  const double pulled = force * corner * (n - corner) / n * h / g.tension;
  for (int a = 0; a < 2; ++a) {
    const double way = a ? std::sin(angle) : std::cos(angle);
    double *u = k.u[a].data(), *old = k.old[a].data(), *lap = k.lapOld[a].data();
    for (int i = 0; i <= n; ++i) {
      const double shape = way * pulled * std::min(i / corner, (n - i) / (n - corner));
      u[i] = 0.3 * u[i] + shape;
      old[i] = 0.3 * old[i] + shape;
    }
    for (int i = 1; i < n; ++i) lap[i] = old[i + 1] - 2.0 * old[i] + old[i - 1];
    for (int r = 0; r < kRelaxations; ++r)             // the material has followed
      for (int i = 0; i < n; ++i) k.lag[a][r][static_cast<std::size_t>(i)] = 2.0 / (1.0 - k.string().keep[r]) * (old[i + 1] - old[i]);
    k.gesture.normal[a] = way;
  }
  k.gesture.speed = profile.speed * force / kPluckReference;
  k.gesture.law = profile.law;
  k.gesture.force = force;
  k.gesture.releaseSamples = std::max(1.0, profile.releaseTime(force, bank_.strings[static_cast<std::size_t>(s)].impedance) * bank_.fs);
  k.pressed = profile.pressed(force);                  // the finger already pushes with this force
  k.pressedSpeed = k.fade = k.hand = k.handTarget = k.touch = k.touchTarget = 0.0;
  k.stage = Stage::Releasing;
}

void BoardStrings::slap(int s, double force) {
  if (2 * s >= static_cast<int>(strings_.size())) {
    pull(s, kPopForce * force, 0.0, kHook, kPopPlace);
    return;
  }
  One& x = one(s);
  BoardKernel& k = x.kernel;
  x.awake = true;
  x.place = kThumbPlace;
  k.pressed = k.pressedSpeed = k.handTarget = 0.0;
  k.gesture.normal[0] = -1.0;                          // straight to the board
  k.gesture.normal[1] = 0.0;
  k.gesture.speed = kThumbSpeed * force;
  k.gesture.law = kThumb;
  k.gesture.force = kThumbMass;
  k.gesture.releaseSamples = 1.0;
  k.stage = Stage::Striking;
}

bool BoardStrings::touch(int s, double place, double resistance) {
  one(s).kernel.touchTarget = resistance;
  if (resistance > 0.0) one(s).touchPlace = place;
  return true;
}

int BoardStrings::sounding() const {
  int count = 0;
  for (const One& x : strings_) count += x.awake;
  return count;
}

const Diagnostics& BoardStrings::diagnostics() const {
  diagnostics_ = Diagnostics();
  for (const One& x : strings_) {
    diagnostics_.failed += x.kernel.diagnostics.failed;
    diagnostics_.limited += x.kernel.diagnostics.limited;
    diagnostics_.most = std::max(diagnostics_.most, x.kernel.diagnostics.most);
  }
  return diagnostics_;
}

/// Length and end of a string during this call, from the finger and what it does.
void BoardStrings::lead(int s, int n) {
  One& x = one(s);
  double* const ends[2] = {x.ends[0], x.ends[1]};
  const double a = pitch_[s], b = target_[s], from = swayed_[s], to = sway[s];
  const Grid& g = x.kernel.grid();
  const double pegs = bank_.offset(s, 0.0);
  for (int i = 0; i < n; ++i) {
    const double cents = a + sign(b - a) * std::min(pace_[s] * (i + 1), std::abs(b - a)) + from + (to - from) * (i + 1) / n;
    x.length[static_cast<std::size_t>(i)] = i && a == b && from == to ? x.length[0] : g.length(cents);
    x.stopped[static_cast<std::size_t>(i)] = cents - pegs > 1.0;
  }
  pitch_[s] = pace_[s] * n >= std::abs(b - a) ? b : a + sign(b - a) * pace_[s] * n;
  swayed_[s] = to;
  for (int axis = 0; axis < 2; ++axis) std::fill(ends[axis], ends[axis] + n, x.end[axis]);
  for (Push& push : pushes_) {
    if (push.string != s || push.left <= 0) continue;
    for (int i = 0; i < n; ++i) {
      const int m = std::min(i + 1, push.left);
      ends[0][i] += push.across * m;
      ends[1][i] += push.along * m;
    }
    push.left -= std::min(push.left, n);
  }
  const bool back = std::abs(ends[0][n - 1]) <= 1e-9 && std::abs(ends[1][n - 1]) <= 1e-9;
  for (int axis = 0; axis < 2; ++axis) x.end[axis] = back ? 0.0 : ends[axis][n - 1];
}

/// Nearly all the work. It touches nothing but the string: any thread can do it.
void BoardStrings::move(int s, int n) {
  One& x = one(s);
  for (int row = 0; row < x.out.rows(); ++row) std::fill(x.out[row], x.out[row] + n, 0.0);
  const double* const end[2] = {x.ends[0], x.ends[1]};
  const double most = x.kernel.stage == Stage::Striking ? 0.6 : 0.45;
  x.kernel.run(n, x.length.data(), x.stopped.get(), end, std::min(x.place, most * x.length[0]), x.touchPlace, x.out);
}

/// What the coils hear of a string, and its rest when they hear nothing.
void BoardStrings::listen(int s, int n, Table& emf) {
  One& x = one(s);
  const auto j = static_cast<std::size_t>(s);
  double loudest = 0.0;
  for (int row = 0; row < bank_.strings[j].rows; ++row) {
    transduce(n, x.out[2 * row], x.out[2 * row + 1], bank_.law[j][static_cast<std::size_t>(row)], &x.displacement[2 * static_cast<std::size_t>(row)], bank_.fs,
              emf[bank_.pickup[j][static_cast<std::size_t>(row)]]);
    for (int i = 0; i < n; ++i) loudest = std::max({loudest, std::abs(x.out[2 * row][i]), std::abs(x.out[2 * row + 1][i])});
  }
  if (x.kernel.stage == Stage::Idle && loudest < kStill) {
    x.awake = false;
    x.kernel.clear();
  }
}

void BoardStrings::run(int n, double*, Table& emf) {
  struct Work {
    BoardStrings* strings;
    int n, count, awake[kMostStrings];
  } work{this, n, 0, {}};
  for (int s = 0; s < static_cast<int>(strings_.size()); ++s) {
    if (!one(s).awake) continue;
    lead(s, n);
    work.awake[work.count++] = s;
  }
  const auto task = [](void* what, int index) {
    const Work& w = *static_cast<const Work*>(what);
    w.strings->move(w.awake[index], w.n);
  };
  if (helper_ && work.count > 1) helper_->run(work.count, task, &work);
  else
    for (int k = 0; k < work.count; ++k) task(&work, k);
  // The strings are added in their own order, whoever computed them: the sound is the same to the last bit.
  for (int k = 0; k < work.count; ++k) listen(work.awake[k], n, emf);
  pushes_.erase(std::remove_if(pushes_.begin(), pushes_.end(), [](const Push& x) { return x.left <= 0; }), pushes_.end());
}

}  // namespace vibestrings
