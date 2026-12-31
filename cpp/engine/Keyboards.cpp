#include "Keyboards.h"

#include <cmath>
#include <stdexcept>
#include <string>

#include "Simd.h"
#include "Strings.h"

namespace vibestrings {

namespace {

constexpr double kQuiet = 3e-6;              // m/s, waves of a string that is no longer heard: about 90 dB under a soft note
constexpr double kListen = 0.05;             // s, between two looks for such strings
constexpr double kRestDrop = 80.0;           // dB, fall of a damped string before it is no longer computed
constexpr int kMostPiano = 130, kMostHarpsichord = 120;      // strings computed at once

/// m/s: 0.3 at velocity 0, 1.2 at 64, 5 at 127 (grand_piano.py).
// Round robin, standard deviations of a full one, shares: speed and felt of the hammer, speed of the jack, force of the quill. Assumed.
constexpr double kNoiseLast = 0.7, kNoiseFadeFrom = 0.6;     // s, and the part of it where a blow starts to fade: LAST and FADE_FROM in Python
constexpr double kRestLoad = 0.3;          // harpsichord, share of the load of the strings at rest: REST_LOAD in Python
constexpr double kHammerSpread = 0.06, kFeltSpread = 0.15, kJackSpread = 0.05, kQuillSpread = 0.03;

double hammerSpeed(int velocity) { return 0.3 * std::pow(5.0 / 0.3, velocity / 127.0); }
/// m/s: 0.05 to 0.3 (harpsichord.py).
double jackSpeed(int velocity) { return 0.05 * std::pow(6.0, velocity / 127.0); }

/// Time from the hammer blow to the key bottom, s: late when soft, never before the blow (action_noise.py; docs/PATENTS.md, VS-P08).
double bottomDelay(double speed) {
  const double x[3] = {std::log(0.4), std::log(1.2), std::log(5.0)}, y[3] = {0.012, 0.0, -0.003};
  return std::max(0.0, interpolate(std::log(speed), x, y, 3));
}

}  // namespace

// --- the file

KeyboardBank::KeyboardBank(const InstrumentFile& file) {
  const auto numbers = [&](const std::string& name) {
    const auto x = file.numbers(name);
    if (!x) throw std::runtime_error("the file has no " + name);
    return x;
  };
  const auto integers = [&](const std::string& name) {
    const auto x = file.integers(name);
    if (!x) throw std::runtime_error("the file has no " + name);
    return x;
  };
  piano = file.text("kind") == "piano";
  lowest = piano ? 21 : 29;
  pressureFactor = file.number("pressure_factor");

  const auto physics = numbers("strings/physics"), far = numbers("strings/far_delay"), stretch = numbers("strings/stretch"), pitch = numbers("strings/pitch");
  const auto allpass = numbers("strings/ap_coef"), loss = numbers("strings/loss"), torsion = numbers("strings/torsion");
  const auto dist = integers("strings/dist"), nut = integers("strings/nut_gap"), bridge = integers("strings/bridge_gap");
  const auto period = integers("strings/period"), sections = integers("strings/ap_m"), taps = integers("strings/loss_n"), on = integers("strings/body/place");
  const auto count = physics.shape(0);
  layout.strings = static_cast<int>(count);
  layout.keyboard = true;
  layout.axes = static_cast<int>(file.number("strings/axes"));
  layout.fast = static_cast<int>(file.number("strings/first_fast"));
  layout.fs = file.number("strings/fs");
  layout.lineSize = static_cast<int>(file.number("strings/line_size"));
  layout.squareSize = static_cast<int>(file.number("strings/square_size"));
  layout.sections = static_cast<int>(allpass.shape(1));
  layout.taps = static_cast<int>(loss.shape(1));
  for (std::size_t s = 0; s < count; ++s) {
    StringSet x;
    x.impedance = physics(s, 2);
    x.farDelay = far[s];
    x.stretch = stretch[s];
    x.pitch = pitch[s];
    x.dist = static_cast<int>(dist[s]);
    x.nutGap = static_cast<int>(nut[s]);
    x.bridgeGap = static_cast<int>(bridge[s]);
    x.period = static_cast<int>(period[s]);
    x.sections = static_cast<int>(sections[s]);
    x.taps = static_cast<int>(taps[s]);
    x.allpass = allpass.row(s);
    x.loss = loss.row(s);
    x.torsion = torsion.row(s);
    strings.push_back(x);
    place.push_back(static_cast<int>(on[s]));
  }
  for (const double x : numbers("strings/body/place_load")) load.push_back(x);
  const auto shares = numbers("strings/body/place_ports");
  body.modes = layout.modes = static_cast<int>(shares.shape(0));
  body.cv = numbers("strings/body/cv").data();
  body.cq = numbers("strings/body/cq").data();
  body.cf = numbers("strings/body/cf").data();
  body.radiation = numbers("strings/body/radiation").data();
  body.velocityRadiation = numbers("strings/body/velocity_radiation").data();
  body.side = numbers("strings/body/side").data();
  ports.resize(static_cast<int>(shares.shape(1)), body.modes);
  for (int k = 0; k < body.modes; ++k)
    for (int j = 0; j < ports.rows(); ++j) ports[j][k] = shares(k, j);
  const auto row = integers("strings/axial/row");
  const auto law = numbers("strings/axial/law");
  axialOf.assign(count, -1);
  for (std::size_t r = 0; r < row.shape(0); ++r) {
    AxialRow x;
    x.string = static_cast<int>(row(r, 0));
    x.half = static_cast<int>(row(r, 1));
    x.cells = static_cast<int>(row(r, 2));
    x.place = place[static_cast<std::size_t>(x.string)];
    x.scale = law(r, 0), x.keep = law(r, 1), x.share = law(r, 2), x.highpass = law(r, 3);
    axialOf[static_cast<std::size_t>(x.string)] = static_cast<int>(r);
    axial.push_back(x);
  }

  // Not in the files of the harpsichord, nor in those exported before 2026-12-29.
  beside.assign(count, 0.0);
  if (const auto on = file.integers("strings/sideways/string")) {
    const auto force = numbers("strings/sideways/force");
    askew = file.number("strings/sideways/angle");
    if (force.size() != on.size()) throw std::runtime_error("the vibration along the board is not complete");
    for (std::size_t r = 0; r < on.size(); ++r) {
      if (on[r] < 0 || on[r] >= static_cast<std::int64_t>(count)) throw std::runtime_error("the vibration along the board is on a string that does not exist");
      const auto s = static_cast<std::size_t>(on[r]);
      sideways.push_back({static_cast<int>(s), place[s], force[r]});
      beside[s] = force[r] / (2.0 * strings[s].impedance);
    }
  }

  const auto number = integers("keys/number"), group = integers("keys/strings");
  const auto hammer = file.numbers("keys/hammer"), absorption = file.numbers("keys/absorption");
  const auto damped = file.integers("keys/damped");
  for (std::size_t k = 0; k < number.size(); ++k) {
    Key x;
    x.number = static_cast<int>(number[k]);
    for (std::size_t j = 0; j < std::min<std::size_t>(3, group.shape(1)); ++j)
      if (group(k, j) >= 0) x.strings[x.count++] = static_cast<int>(group(k, j));
    if (x.number < 0 || x.number > 200 || x.count == 0) throw std::runtime_error("the file has keys that this engine does not play");
    if (piano) {
      if (!hammer || !absorption || !damped) throw std::runtime_error("the file has no hammers");
      x.hammerMass = hammer(k, 0);
      x.felt = {hammer(k, 1), hammer(k, 2), hammer(k, 3)};
      x.damped = damped[k] != 0;
      x.absorption = absorption[k];
      // The strings of a key stretch alike: the waves along them are computed on the first, for all of them.
      if (const int r = axialOf[static_cast<std::size_t>(x.strings[0])]; r >= 0) axial[static_cast<std::size_t>(r)].share *= x.count;
    }
    rowOf.resize(std::max(rowOf.size(), static_cast<std::size_t>(x.number) + 1), -1);
    rowOf[static_cast<std::size_t>(x.number)] = static_cast<int>(k);
    keys.push_back(x);
  }
  if (!piano) {
    quill = PluckProfile::from(numbers("jacks/quill").data());
    apart = file.number("keys/choirs_apart");
    fall = file.number("jacks/fall_speed");
    const auto key = integers("jacks/key");
    const auto force = numbers("jacks/force"), where = numbers("jacks/place"), brush = numbers("jacks/brush_force"), first = numbers("jacks/quill_delay");
    const auto then = numbers("jacks/damper_delay"), resistance = numbers("jacks/damper_resistance"), taken = numbers("jacks/damper_absorption");
    for (std::size_t s = 0; s < count; ++s) {
      const auto k = static_cast<std::size_t>(key[s]);
      if (k >= rowOf.size() || rowOf[k] < 0) throw std::runtime_error("the file has keys that this engine does not play");
      jacks.push_back({rowOf[k], force[s], where[s], brush[s], first[s], then[s], resistance[s], taken[s]});
    }
  }
  noiseLevel = file.number("noise/level");
  bottomSpeed = file.number("noise/bottom_speed", 1.0);
  noiseFrequency = numbers("noise/frequency");
  noiseDecay = numbers("noise/decay");
  noiseModes = static_cast<int>(noiseFrequency.size());
  const auto spread = numbers("noise/varied");
  varied[0] = spread[0], varied[1] = spread[1];
  fixed[0] = numbers("noise/bottom_fixed"), fixed[1] = numbers("noise/return_fixed");
  size[0] = numbers("noise/bottom_size"), size[1] = numbers("noise/return_size");
  const bool settles = static_cast<bool>(file.numbers("noise/settle_fixed"));
  if (settles) fixed[2] = numbers("noise/settle_fixed"), size[2] = numbers("noise/settle_size");
  // Not in the files exported before 2026-12-29: the damper lands, then the key comes back on its rest.
  back = {{1, 0.015, 0.5}, {1, 0.075, 0.9}};
  if (const auto x = file.numbers("noise/back")) {
    back.clear();
    if (x.shape(1) != 3) throw std::runtime_error("the noises of the keys are not complete");
    for (std::size_t k = 0; k < x.shape(0); ++k) {
      if (!(x(k, 0) >= 0.0 && x(k, 0) < (settles ? 3.0 : 2.0)) || !(x(k, 1) >= 0.0)) throw std::runtime_error("the file has noises of the keys that this engine does not play");
      back.push_back({static_cast<int>(x(k, 0)), x(k, 1), x(k, 2)});
    }
  }
}

// --- strings

KeyboardStrings::KeyboardStrings(const KeyboardBank& bank, bool precise) : bank_(bank) {
  const auto modes = static_cast<std::size_t>(bank.body.modes), count = bank.strings.size(), places = bank.load.size();
  kernel_.sets = bank.strings;
  kernel_.axial = bank.axial;
  kernel_.sideways = bank.sideways;
  StringLayout layout = bank.layout;
  layout.precise = precise;
  ports_.resize(static_cast<int>(places), bank.body.modes);
  kernel_.prepare(layout, bank.body, ports_);
  for (Buffer* x : {&total_, &den_, &num_, &stiff_, &half_, &cv_, &cq_, &cf_}) x->assign(modes, 0.0);
  body_.assign(kLongest, 0.0);
  side_.assign(kLongest, 0.0);
  for (std::size_t k = 0; k < modes; ++k) {
    den_[k] = 0.5 / bank.body.cf[k];
    num_[k] = bank.body.cv[k] * den_[k];
    stiff_[k] = bank.body.cq[k] * den_[k];
    for (std::size_t j = 0; j < places; ++j) {
      const double x = bank.ports[static_cast<int>(j)][k];
      total_[k] += x * x * bank.load[j];               // damping of each mode by all the strings at rest
    }
  }
  loaded_ = bank.body;
  loaded_.cv = cv_.data();
  loaded_.cq = cq_.data();
  loaded_.cf = cf_.data();
  const int rows = static_cast<int>(places);
  MovingBridge& m = kernel_.moving;
  m.string.resize(count);
  m.place.resize(count);
  m.share.resize(count);
  m.impedance.resize(places);
  m.solve.resize(rows, rows);
  m.mobility.resize(rows, rows);
  weighted_.resize(rows, bank.body.modes);
  work_.resize(rows, rows);
  index_.resize(places);
  seen_.assign(count, 0);
  now_.assign(count, 0);
  clear();
}

void KeyboardStrings::clear() {
  kernel_.clear();
  for (StringState& x : kernel_.strings) x.resting = true;
  fresh_ = true;
}

/// Solve the bridge for the strings that move now.
void KeyboardStrings::refresh() {
  const std::size_t count = bank_.strings.size(), places = bank_.load.size();
  for (std::size_t s = 0; s < count; ++s) now_[s] = !kernel_.strings[s].resting;
  if (!fresh_ && now_ == seen_) return;
  fresh_ = false;
  std::copy(now_.begin(), now_.end(), seen_.begin());
  MovingBridge& m = kernel_.moving;
  std::fill(index_.begin(), index_.end(), -1);
  for (std::size_t s = 0; s < count; ++s)
    if (now_[s]) index_[static_cast<std::size_t>(bank_.place[s])] = 0;
  if (std::all_of(index_.begin(), index_.end(), [](int x) { return x < 0; })) index_[0] = 0;
  const int modes = bank_.body.modes;
  std::copy(total_.begin(), total_.end(), half_.begin());
  m.places = 0;
  for (std::size_t j = 0; j < places; ++j) {
    if (index_[j] < 0) continue;
    const double *port = bank_.ports[static_cast<int>(j)], load = bank_.load[j];
    const int row = index_[j] = m.places++;
    m.impedance[static_cast<std::size_t>(row)] = load;
    std::copy(port, port + modes, ports_[row]);
    for (int k = 0; k < modes; ++k) half_[static_cast<std::size_t>(k)] -= port[k] * port[k] * load;
  }
  const double rest = bank_.piano ? 1.0 : kRestLoad;
  for (std::size_t k = 0; k < half_.size(); ++k) {
    const double half = 0.5 * rest * std::max(0.0, half_[k]), den = den_[k] + half;
    cv_[k] = (num_[k] - half) / den;
    cq_[k] = stiff_[k] / den;
    cf_[k] = 0.5 / den;
  }
  // All the strings of a place that moves are solved, also those that rest: they load it.
  m.count = 0;
  for (std::size_t s = 0; s < count; ++s) {
    const int row = index_[static_cast<std::size_t>(bank_.place[s])];
    if (row < 0) continue;
    const auto j = static_cast<std::size_t>(m.count++);
    m.string[j] = static_cast<int>(s);
    m.place[j] = row;
    m.share[j] = bank_.strings[s].impedance / m.impedance[static_cast<std::size_t>(row)];
  }
  for (std::size_t r = 0; r < kernel_.axial.size(); ++r) kernel_.axial[r].place = std::max(0, index_[static_cast<std::size_t>(bank_.axial[r].place)]);
  for (std::size_t r = 0; r < kernel_.sideways.size(); ++r) kernel_.sideways[r].place = std::max(0, index_[static_cast<std::size_t>(bank_.sideways[r].place)]);
  for (int j = 0; j < m.places; ++j) {
    double* row = weighted_[j];
    const double* port = ports_[j];
    for (int k = 0; k < modes; ++k) row[k] = port[k] * cf_[static_cast<std::size_t>(k)];
    project(ports_, j + 1, row, modes, m.mobility[j]);
    for (int i = 0; i < j; ++i) m.mobility[i][j] = m.mobility[j][i];
  }
  kernel_.carry(loaded_, ports_, m.places);
  invert(m.places);
}

/// solve = (1 + mobility Z)^-1, with Z the impedances. S = 1 + Z^1/2 mobility Z^1/2 is symmetric and positive: S = L L^T.
void KeyboardStrings::invert(int n) {
  MovingBridge& m = kernel_.moving;
  Table& l = work_;
  const auto root = [&](int j) { return std::sqrt(m.impedance[static_cast<std::size_t>(j)]); };
  for (int r = 0; r < n; ++r)
    for (int c = 0; c <= r; ++c) {
      const double x = (r == c ? 1.0 : 0.0) + root(r) * m.mobility[r][c] * root(c) - dot(l[r], l[c], c);
      l[r][c] = r == c ? std::sqrt(x) : x / l[c][c];
    }
  // Rows of the inverse of L, over the diagonal of the same table: u[c][r] = (L^-1)[r][c].
  for (int c = 0; c < n; ++c) {
    const double own = 1.0 / l[c][c];
    for (int r = c + 1; r < n; ++r) {
      const double x = l[r][c] * own + dot(l[r] + c + 1, l[c] + c + 1, r - c - 1);
      l[c][r] = -x / l[r][r];
    }
  }
  // S^-1 = L^-T L^-1
  for (int a = 0; a < n; ++a)
    for (int b = 0; b <= a; ++b) {
      double x = l[b][a] / l[a][a];                    // k = a; (L^-1)[a][a] = 1 / l[a][a]
      if (a == b) x = 1.0 / (l[a][a] * l[a][a]);
      if (a + 1 < n) x += dot(l[a] + a + 1, l[b] + a + 1, n - a - 1);
      m.solve[a][b] = x * root(b) / root(a);
      m.solve[b][a] = x * root(a) / root(b);
    }
}

void KeyboardStrings::run(int n, double* const* out) {
  refresh();
  static Table none;
  kernel_.run(n, nullptr, body_.data(), side_.data(), none);
  for (int i = 0; i < n; ++i) {
    const double middle = body_[static_cast<std::size_t>(i)], side = side_[static_cast<std::size_t>(i)];
    out[0][i] += bank_.pressureFactor * (middle + side);
    out[1][i] += bank_.pressureFactor * (middle - side);
  }
}

int KeyboardStrings::sounding() const {
  int count = 0;
  for (const StringState& x : kernel_.strings) count += !x.resting;
  return count;
}

double KeyboardStrings::level(int s) const {
  const int size = bank_.layout.lineSize, n = std::min(bank_.strings[static_cast<std::size_t>(s)].period, size);
  int at = modulo(kernel_.position * (s >= bank_.layout.fast ? 2 : 1) - 1, size);
  const double *line = state(s).r1[0], *along = state(s).r1[1], share = bank_.beside[static_cast<std::size_t>(s)];
  double most = 0.0;
  for (int k = 0; k < n; ++k, at = at ? at - 1 : size - 1) most = std::max({most, std::abs(line[at]), share * std::abs(along[at])});
  return most;
}

void KeyboardStrings::wake(int s) {
  StringState& x = state(s);
  x.resting = false;
  x.restIn = 0;
  x.damperTarget = x.absorbTarget = 0.0;
}

void KeyboardStrings::damp(int s, double resistance, double absorption) {
  StringState& x = state(s);
  x.damperTarget = resistance;
  x.absorbTarget = absorption;
  if (absorption <= 0.0) {
    x.resting = false;
    x.restIn = 0;
    return;
  }
  // Stop computing the string once its damper has done its work, or now if it is still.
  if (x.resting) return;
  bool still = true;
  for (int k = 0; k < bank_.layout.lineSize && still; ++k) still = x.r1[0][k] == 0.0 && x.n2[0][k] == 0.0;
  const double trips = kRestDrop / 20.0 * std::log(10.0) / -std::log1p(-std::min(absorption, 0.999));
  x.restIn = still ? 1 : static_cast<int>(0.02 * rate(s) + trips * bank_.strings[static_cast<std::size_t>(s)].period);
}

/// The hammer arrives on its strings. The row of the hammer is that of its first string.
void KeyboardStrings::strike(const int* strings, int count, const KeyboardBank::Key& key, double speed, double hardness) {
  for (Hammer& h : kernel_.hammers)                    // struck again before the hammer has left
    for (int k = 0; k < 3 && h.on; ++k)
      for (int j = 0; j < count; ++j)
        if (h.strings[k] == strings[j]) h.on = false;
  Hammer& h = kernel_.hammers[static_cast<std::size_t>(strings[0])];
  h = Hammer();
  h.mass = key.hammerMass;
  h.law = key.felt;
  h.law.stiffness *= hardness;
  h.speed = speed;
  h.on = true;
  for (int j = 0; j < count; ++j) {
    h.strings[j] = strings[j];
    wake(strings[j]);
    StringState& x = state(strings[j]);
    x.stage = Stage::Idle;
    const double angle = bank_.beside[static_cast<std::size_t>(strings[j])] > 0.0 ? bank_.askew : 0.0;
    x.normal[0] = std::cos(angle);
    x.normal[1] = std::sin(angle);
    x.extension = x.contactSpeed = 0.0;
  }
  if (const int r = bank_.axialOf[static_cast<std::size_t>(strings[0])]; r >= 0) kernel_.axialOn[static_cast<std::size_t>(r)] = 1;
}

void KeyboardStrings::pluck(int s, const KeyboardBank::Jack& jack, double speed, double more) {
  const double* const port[2] = {bank_.ports[bank_.place[static_cast<std::size_t>(s)]], nullptr};
  const double force = more * jack.force;
  release(kernel_, s, port, force, 0.0, bank_.quill, speed * kPluckReference / force, jack.place);
}

void KeyboardStrings::brush(int s, const KeyboardBank::Jack& jack) {
  wake(s);
  StringState& x = state(s);
  x.normal[0] = -1.0;
  x.normal[1] = 0.0;
  x.pullSpeed = bank_.fall;
  x.law = bank_.quill.law;
  x.releaseForce = jack.brushForce;
  x.releaseSamples = std::max(1.0, bank_.quill.releaseTime(jack.brushForce, bank_.strings[static_cast<std::size_t>(s)].impedance) * rate(s));
  x.extension = x.contactSpeed = 0.0;
  x.stage = Stage::Pulling;
}

// --- noise

KeyNoise::KeyNoise(const KeyboardBank& bank, std::uint64_t seed) : bank_(bank), modes_(static_cast<std::size_t>(bank.noiseModes)), random_(seed + 88u) {
  const double fs = bank.layout.fs;
  when_[1] = static_cast<int>(kNoiseLast * fs);
  when_[0] = static_cast<int>(kNoiseFadeFrom * kNoiseLast * fs);
  for (Buffer* x : {&turnRe_, &turnIm_, &re_[0], &re_[1], &im_[0], &im_[1]}) x->assign(3 * modes_, 0.0);
  const double beside[3] = {0.0, kPi / (when_[1] - when_[0]), -kPi / (when_[1] - when_[0])};
  for (std::size_t k = 0; k < modes_; ++k) {
    const double size = std::exp(-bank.noiseDecay[k] / fs), turn = 2.0 * kPi * bank.noiseFrequency[k] / fs;
    for (std::size_t j = 0; j < 3; ++j) {
      turnRe_[j * modes_ + k] = size * std::cos(turn + beside[j]);
      turnIm_[j * modes_ + k] = size * std::sin(turn + beside[j]);
    }
  }
  for (int stage = 0; stage < 2; ++stage) {
    thenRe_[stage].assign(modes_, 0.0);
    thenIm_[stage].assign(modes_, 0.0);
    for (std::size_t k = 0; k < modes_; ++k) {
      const double size = std::exp(-bank.noiseDecay[k] * when_[stage] / fs), turn = 2.0 * kPi * bank.noiseFrequency[k] * when_[stage] / fs;
      thenRe_[stage][k] = size * std::cos(turn);
      thenIm_[stage][k] = size * std::sin(turn);
    }
  }
  start_.assign(kBlows * 2 * modes_, 0.0);
  at_.assign(kBlows, 0);
}

void KeyNoise::clear() {
  for (Buffer* x : {&re_[0], &re_[1], &im_[0], &im_[1]}) std::fill(x->begin(), x->end(), 0.0);
  now_ = blows_ = full_ = fading_ = 0;
}

void KeyNoise::blow(int kind, int row, double size) {
  if (bank_.noiseLevel <= 0.0 || blows_ - fading_ >= kBlows) return;
  // One size per mode for all the keys, or one row per key.
  const auto& sizes = bank_.size[kind];
  const std::size_t first = sizes.size() > modes_ ? static_cast<std::size_t>(row) * modes_ : 0, slot = static_cast<std::size_t>(blows_ % kBlows);
  double* start = start_.data() + slot * 2 * modes_;
  for (std::size_t k = 0; k < modes_; ++k) {
    const double both = bank_.varied[0] * random_.normal();
    for (int ch = 0; ch < 2; ++ch) {
      const double x = bank_.noiseLevel * size * (bank_.fixed[kind](row, ch, k) + (both + bank_.varied[1] * random_.normal()) * sizes[first + k]);
      start[static_cast<std::size_t>(ch) * modes_ + k] = x;
      re_[ch][k] += x;
    }
  }
  at_[slot] = now_;
  ++blows_;
}

/** Take half of a blow, as it is now, from the bank, and give a quarter to each of the two beside it. When it is over these two have turned
    by half a turn, and the same step leaves nothing of it. */
void KeyNoise::put(int stage, long long blow) {
  const double* start = start_.data() + static_cast<std::size_t>(blow % kBlows) * 2 * modes_;
  for (int ch = 0; ch < 2; ++ch, start += modes_)
    for (std::size_t j = 0; j < 3; ++j) {
      const double share = j == 0 ? -0.5 : 0.25;
      for (std::size_t k = 0; k < modes_; ++k) {
        re_[ch][j * modes_ + k] += share * start[k] * thenRe_[stage][k];
        im_[ch][j * modes_ + k] += share * start[k] * thenIm_[stage][k];
      }
    }
}

void KeyNoise::run(int n, double* const* out) {
  if (blows_ == 0) return;
  for (int done = 0; done < n && fading_ < blows_;) {
    const auto due = [&](long long blow, int stage) { return at_[static_cast<std::size_t>(blow % kBlows)] + when_[stage] - now_; };
    for (; full_ < blows_ && due(full_, 0) <= 0; ++full_) put(0, full_);
    for (; fading_ < full_ && due(fading_, 1) <= 0; ++fading_) put(1, fading_);
    long long until = n - done;
    if (full_ < blows_) until = std::min(until, due(full_, 0));
    if (fading_ < full_) until = std::min(until, due(fading_, 1));
    const int step = static_cast<int>(until), modes = static_cast<int>(fading_ < full_ ? 3 * modes_ : modes_);
    for (int ch = 0; ch < 2; ++ch) {
      double *re = re_[ch].data(), *im = im_[ch].data();
      if (fading_ == full_) {          // what rounding left in the two banks beside
        std::fill(re + modes_, re + 3 * modes_, 0.0);
        std::fill(im + modes_, im + 3 * modes_, 0.0);
      }
      for (int i = done; i < done + step; ++i) {
        Pack sum = Pack::all(0.0);
        int k = 0;
        for (; k + 4 <= modes; k += 4) {
          const Pack a = Pack::load(re + k), b = Pack::load(im + k), c = Pack::load(turnRe_.data() + k), s = Pack::load(turnIm_.data() + k);
          (c * a - s * b).store(re + k);
          Pack::fma(s, a, c * b).store(im + k);
          sum = sum + b;
        }
        double total = sum.sum();
        for (; k < modes; ++k) {
          const auto m = static_cast<std::size_t>(k);
          const double a = re[k], b = im[k];
          re[k] = turnRe_[m] * a - turnIm_[m] * b;
          im[k] = turnIm_[m] * a + turnRe_[m] * b;
          total += b;
        }
        out[ch][i] += total;
      }
    }
    done += step;
    now_ += step;
  }
  if (fading_ == blows_) clear();
}

// --- keys

Keyboard::Keyboard(const KeyboardBank& bank, Schedule& schedule, bool precise, std::uint64_t seed)
    : Voice(schedule), bank_(bank), strings_(bank, precise), noise_(bank, seed), chance_(seed + 61u), held_(bank.keys.size()), kept_(bank.keys.size()), waiting_(bank.keys.size()),
      most_(bank.piano ? kMostPiano : kMostHarpsichord), limit_(most_) {
  levels_.reserve(bank.keys.size());
}

void Keyboard::clear() {
  strings_.clear();
  noise_.clear();
  std::fill(held_.begin(), held_.end(), 0);
  std::fill(kept_.begin(), kept_.end(), char(0));
  std::fill(waiting_.begin(), waiting_.end(), char(0));
  sustain_ = sostenuto_ = soft_ = false;
  look_ = wait_ = refused = dropped = 0;
  limit_ = most_;
}

int Keyboard::rowOf(int note) const {
  const int number = note - bank_.lowest + 1;
  return number >= 0 && number < static_cast<int>(bank_.rowOf.size()) ? bank_.rowOf[static_cast<std::size_t>(number)] : -1;
}

void Keyboard::noteOn(int note, int velocity) {
  const int row = rowOf(note);
  if (row < 0) {
    ++refused;
    return;
  }
  const KeyboardBank::Key& k = key(row);
  held_[static_cast<std::size_t>(row)] = ++press_;
  waiting_[static_cast<std::size_t>(row)] = 0;
  if (!bank_.piano) {
    // The jacks of a key do not pluck together: the next choirs come a little later.
    const double speed = jackSpeed(velocity) * about(kJackSpread);
    for (int order = 0; order < k.count; ++order) {
      const int s = k.strings[order];
      if (order == 0) quill(s, speed);
      else later(order * bank_.apart / speed, Quill, s, press_, speed);
    }
    noise_.blow(0, row, speed / bank_.bottomSpeed);
    return;
  }
  const double speed = hammerSpeed(velocity) * about(kHammerSpread);
  if (k.damped)
    for (int j = 0; j < k.count; ++j) strings_.wake(k.strings[j]);
  strings_.strike(k.strings, soft_ && k.count == 3 ? 2 : k.count, k, speed, about(kFeltSpread));
  later(bottomDelay(speed), Noise, row, 0, speed / bank_.bottomSpeed);
}

/// One quill plucks its string. It does not hold it quite alike each time.
void Keyboard::quill(int s, double speed) { strings_.pluck(s, bank_.jacks[static_cast<std::size_t>(s)], speed, about(kQuillSpread)); }

void Keyboard::noteOff(int note) {
  const int row = rowOf(note);
  if (row < 0 || !down(row)) return;
  held_[static_cast<std::size_t>(row)] = 0;
  for (const KeyboardBank::Blow& x : bank_.back) later(x.after, Noise, row, x.kind, x.size);
  if (bank_.piano) {
    if (!sustain_ && !kept_[static_cast<std::size_t>(row)]) lay(row, false);
  } else if (sustain_) waiting_[static_cast<std::size_t>(row)] = 1;      // no such pedal on the instrument: the fingers hold the keys
  else fall(row);
}

/// The jacks of a key fall, the last choir first: each quill passes its string, then its damper lands.
void Keyboard::fall(int row) {
  const KeyboardBank::Key& k = key(row);
  for (int j = k.count - 1; j >= 0; --j) {
    const int s = k.strings[j];
    later(bank_.jacks[static_cast<std::size_t>(s)].quillDelay, Brush, s);
    later(bank_.jacks[static_cast<std::size_t>(s)].damperDelay, Fall, s);
  }
}

void Keyboard::remind(const Reminder& what) {
  if (what.what == Noise) {
    noise_.blow(what.b, what.a, what.x);
    return;
  }
  const int s = what.a, row = bank_.jacks[static_cast<std::size_t>(s)].key;
  if (what.what == Quill) {
    if (held_[static_cast<std::size_t>(row)] == what.b) quill(s, what.x);
  } else apply(s, row, what.what == Brush);
}

/// The quill or the damper of a jack that falls. The key may be down again.
void Keyboard::apply(int s, int row, bool quill) {
  if (strings_.resting(s) || down(row)) return;
  const KeyboardBank::Jack& jack = bank_.jacks[static_cast<std::size_t>(s)];
  if (quill) strings_.brush(s, jack);
  else strings_.damp(s, jack.resistance, jack.absorption);
}

/// The dampers fall on the strings of a key, at once. forced: also where the piano has none.
void Keyboard::lay(int row, bool forced) {
  const KeyboardBank::Key& k = key(row);
  for (int j = 0; j < k.count; ++j) {
    const int s = k.strings[j];
    if (!bank_.piano) apply(s, row, false);
    else if (!strings_.resting(s) && (k.damped || forced)) strings_.damp(s, 0.0, k.damped ? k.absorption : 0.05);
  }
}

/// The pedal holds the keys that are played. The dampers of the others stay on their strings, unlike those of a real piano: asked by Pierre.
void Keyboard::sustain(bool on) {
  if (sustain_ == on) return;
  sustain_ = on;
  if (!bank_.piano) {
    for (std::size_t k = 0; k < waiting_.size() && !on; ++k)
      if (waiting_[k]) {
        waiting_[k] = 0;
        fall(static_cast<int>(k));
      }
    return;
  }
  if (on) return;
  for (std::size_t k = 0; k < bank_.keys.size(); ++k)
    if (!held_[k] && !kept_[k]) lay(static_cast<int>(k), false);
}

void Keyboard::sostenuto(bool on) {
  if (sostenuto_ == on) return;
  sostenuto_ = on;
  for (std::size_t k = 0; k < bank_.keys.size(); ++k) {
    const bool before = kept_[k];
    kept_[k] = on && held_[k];
    if (before && !on && !sustain_ && !held_[k]) lay(static_cast<int>(k), false);
  }
}

void Keyboard::control(Control what, double value) {
  if (what == Control::Sustain) sustain(value >= 0.5);
  else if (bank_.piano && what == Control::Sostenuto) sostenuto(value >= 0.5);
  else if (bank_.piano && what == Control::Soft) soft_ = value >= 0.5;
}

void Keyboard::panic() {
  std::fill(held_.begin(), held_.end(), 0);
  std::fill(kept_.begin(), kept_.end(), char(0));
  std::fill(waiting_.begin(), waiting_.end(), char(0));
  sustain_ = sostenuto_ = soft_ = false;
  for (std::size_t k = 0; k < bank_.keys.size(); ++k) lay(static_cast<int>(k), true);
}

void Keyboard::run(int n, double* const* out) {
  strings_.run(n, out);
  noise_.run(n, out);
  look_ += n;
  if (look_ >= kListen * bank_.layout.fs) {
    look_ = 0;
    listen();
  }
}

/// Strings that no longer sound are put to rest; too many, and the weakest ones are damped.
void Keyboard::listen() {
  levels_.clear();
  for (std::size_t row = 0; row < bank_.keys.size(); ++row) {
    const KeyboardBank::Key& k = bank_.keys[row];
    double level = 0.0;
    int on = 0, first = -1;
    bool touched = false;
    for (int j = 0; j < k.count; ++j) {
      const int s = k.strings[j];
      if (strings_.resting(s)) continue;
      if (first < 0) first = s;
      ++on;
      level = std::max(level, strings_.level(s));
      touched = touched || strings_.touched(s);
    }
    if (!on) continue;
    if (level < kQuiet && !touched) {
      for (int j = 0; j < k.count; ++j)
        if (!strings_.resting(k.strings[j])) strings_.rest(k.strings[j]);
    } else if (!held_[row]) levels_.push_back({level, static_cast<int>(row), on});
  }
  int over = strings_.sounding() - limit_;
  if (over <= 0) return;
  std::sort(levels_.begin(), levels_.end(), [](const Level& a, const Level& b) { return a.level != b.level ? a.level < b.level : a.row < b.row; });
  for (const Level& x : levels_) {
    if (over <= 0) break;
    over -= x.strings;
    if (strings_.stopping(key(x.row).strings[0])) continue;      // already under its damper
    lay(x.row, true);
    ++dropped;
  }
}

/// Fewer strings when the computation takes too long.
void Keyboard::busy(double load) {
  if (wait_ > 0) --wait_;                              // what was damped takes a moment to stop
  else if (load > 0.65) {                              // room is left for the next chord
    limit_ = std::max(16, std::min(limit_, static_cast<int>(0.55 / load * strings_.sounding())));
    wait_ = 4;
  } else if (load < 0.5 && limit_ < most_) ++limit_;
}

}  // namespace vibestrings
