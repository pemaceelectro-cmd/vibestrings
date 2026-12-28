#include "Room.h"

#include <cmath>
#include <complex>
#include <stdexcept>

#include "RoomTaps.h"
#include "Simd.h"

namespace vibestrings {

namespace {

constexpr double kNear = 0.25;                         // m, 1/r is held constant closer than this
constexpr double kDecay = 13.815510557964274;          // nepers of energy in one reverberation time
constexpr double kShortestLine = 11.0, kLongestLine = 41.0;      // ms, before scaling to the room
constexpr double kInMs[2][4] = {{3.1, 4.7, 7.3, 11.3}, {3.7, 5.3, 8.1, 12.1}}, kOutMs[2][2] = {{1.7, 4.3}, {2.3, 5.1}};
constexpr double kInGain = 0.45, kOutGain = 0.5;
constexpr double kTurnDepth = 1.2, kTurnRate = 2.0;    // rad, Hz: rotation of the pairs of lines
constexpr int kTurnEvery = 16;                         // samples: the angle barely moves in that time
constexpr double kFieldSpacing = 0.4e-3, kFieldGrowth = 0.006, kFieldMost = 1.6;      // s, share of the tap time, s
constexpr double kTiny = 1e-60;                        // states below this are cleared, to avoid slow denormal numbers

constexpr double kFrequencies[kBands] = {125.0, 250.0, 500.0, 1000.0, 2000.0, 4000.0, 8000.0};
/// Random-incidence absorption at 125 Hz to 4 kHz, in the order of Material. From VibeReverb.
constexpr double kAbsorption[][6] = {
    {0.29, 0.10, 0.05, 0.04, 0.07, 0.09},              // gypsum board
    {0.01, 0.02, 0.02, 0.03, 0.04, 0.05},              // plaster
    {0.10, 0.45, 0.62, 0.64, 0.64, 0.64},              // furnished floor
    {0.35, 0.50, 0.70, 0.81, 0.79, 0.75},              // audience and stage
    {0.25, 0.19, 0.13, 0.09, 0.10, 0.11},              // hall walls
    {0.39, 0.57, 0.80, 0.94, 0.92, 0.87},              // seated audience
    {0.02, 0.02, 0.03, 0.04, 0.05, 0.05},              // rough stone
    {0.28, 0.22, 0.17, 0.09, 0.10, 0.11},              // wood panelling
    {0.24, 0.30, 0.33, 0.41, 0.43, 0.43}};             // wooden pews
/// Wall, ceiling and floor hits of each class of reflection.
constexpr int kHits[7][3] = {{1, 0, 0}, {0, 1, 0}, {0, 0, 1}, {2, 0, 0}, {1, 1, 0}, {1, 0, 1}, {0, 1, 1}};

double keep(double x) { return std::abs(x) > kTiny ? x : 0.0; }
int powerOfTwo(int n) {
  int size = 1;
  while (size < n) size *= 2;
  return size;
}
double dot3(const Point& a, const Point& b) { return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]; }
double distance(const Point& a, const Point& b) {
  const Point d = {a[0] - b[0], a[1] - b[1], a[2] - b[2]};
  return std::sqrt(dot3(d, d));
}
double sinc(double x) { return x == 0.0 ? 1.0 : std::sin(kPi * x) / (kPi * x); }
double diffuseEnergy(const Microphone& m) { return m.pattern * m.pattern + (1 - m.pattern) * (1 - m.pattern) / 3; }

/// Energies of the two outputs, and what they share, in a diffuse field of energy 1 (Cook et al. 1955).
void diffuseOutputs(const std::vector<Microphone>& all, double f, double speed, double (&out)[2][2]) {
  for (auto& row : out) row[0] = row[1] = 0.0;
  for (const Microphone& a : all)
    for (const Microphone& b : all) {
      const double shared = (a.pattern * b.pattern + (1 - a.pattern) * (1 - b.pattern) * dot3(a.axis, b.axis) / 3)
                            * sinc(2 * f * distance(a.position, b.position) / speed);
      for (int i = 0; i < 2; ++i)
        for (int j = 0; j < 2; ++j) out[i][j] += shared * a.mix[i] * b.mix[j];
    }
}

/// Energy attenuation of the air in 1/m, ISO 9613-1 at 101.325 kPa.
double airLoss(double f, double temperature, double humidity) {
  const double f2 = f * f, t = temperature + 273.15, ratio = t / 293.15;
  const double h = humidity * std::pow(10.0, -6.8346 * std::pow(273.16 / t, 1.261) + 4.6151);
  const double oxygen = 24 + 4.04e4 * h * (0.02 + h) / (0.391 + h);
  const double nitrogen = std::pow(ratio, -0.5) * (9 + 280 * h * std::exp(-4.170 * (std::pow(ratio, -1.0 / 3) - 1)));
  const double relaxation = 0.01275 * std::exp(-2239.1 / t) / (oxygen + f2 / oxygen) + 0.1068 * std::exp(-3352.0 / t) / (nitrogen + f2 / nitrogen);
  return 2 * f2 * (1.84e-11 * std::sqrt(ratio) + std::pow(ratio, -2.5) * relaxation);
}

/// Energy gain of all-passes in series on a field that decays at `rate` nepers per second.
double spread(double gain, const double* ms, int count, double rate) {
  const double g2 = gain * gain;
  double out = 1.0;
  for (int k = 0; k < count; ++k) {
    const double x = std::exp(rate * ms[k] * 1e-3);
    out *= g2 + (1 - g2) * (1 - g2) * x / std::max(1 - g2 * x, 0.1);
  }
  return out;
}

bool prime(int n) {
  for (int d = 2; d * d <= n; ++d)
    if (n % d == 0) return false;
  return n > 1;
}

// --- filters

/// Band k of the cascade: low shelf, peaks, high shelf.
std::array<double, 5> section(int k, double decibels, double fs) {
  const double a = std::pow(10.0, decibels / 40);
  double b[3], d[3];
  if (k > 0 && k < kBands - 1) {
    const double w = 2 * kPi * kFrequencies[k] / fs, alpha = std::sin(w) * std::sinh(std::log(2.0) / 2);      // one octave wide
    b[0] = 1 + alpha * a, b[1] = -2 * std::cos(w), b[2] = 1 - alpha * a;
    d[0] = 1 + alpha / a, d[1] = -2 * std::cos(w), d[2] = 1 - alpha / a;
  } else {
    const int low = k == 0 ? 0 : kBands - 2;
    const double w = 2 * kPi * std::sqrt(kFrequencies[low] * kFrequencies[low + 1]) / fs, sign = k == 0 ? 1.0 : -1.0;
    const double c = sign * std::cos(w), s = std::sqrt(2 * a) * std::sin(w);                  // the high shelf mirrors the low one
    b[0] = a * (a + 1 - (a - 1) * c + s), b[1] = sign * 2 * a * (a - 1 - (a + 1) * c), b[2] = a * (a + 1 - (a - 1) * c - s);
    d[0] = a + 1 + (a - 1) * c + s, d[1] = sign * -2 * (a - 1 + (a + 1) * c), d[2] = a + 1 + (a - 1) * c - s;
  }
  return {b[0] / d[0], b[1] / d[0], b[2] / d[0], d[1] / d[0], d[2] / d[0]};
}

double response(const std::array<double, 5>& c, double f, double fs) {
  const std::complex<double> z = std::polar(1.0, -2 * kPi * f / fs);
  return 20 * std::log10(std::abs((c[0] + z * (c[1] + z * c[2])) / (1.0 + z * (c[3] + z * c[4]))));
}

constexpr int kPoints = 2 * kBands + 3, kUnknowns = kBands + 1;

/// Least squares by Householder reflections. a: [point][unknown], both changed.
std::array<double, kUnknowns> solve(double (&a)[kPoints][kUnknowns], double (&y)[kPoints]) {
  for (int k = 0; k < kUnknowns; ++k) {
    double norm = 0.0;
    for (int i = k; i < kPoints; ++i) norm += a[i][k] * a[i][k];
    norm = a[k][k] > 0 ? -std::sqrt(norm) : std::sqrt(norm);
    double v[kPoints] = {}, size = 0.0;
    for (int i = k; i < kPoints; ++i) v[i] = a[i][k] - (i == k ? norm : 0.0), size += v[i] * v[i];
    if (size == 0.0) continue;
    const auto reflect = [&](auto&& at) {
      double sum = 0.0;
      for (int i = k; i < kPoints; ++i) sum += v[i] * at(i);
      for (int i = k; i < kPoints; ++i) at(i) -= 2 * sum / size * v[i];
    };
    for (int j = k; j < kUnknowns; ++j) reflect([&](int i) -> double& { return a[i][j]; });
    reflect([&](int i) -> double& { return y[i]; });
  }
  std::array<double, kUnknowns> x{};
  for (int k = kUnknowns - 1; k >= 0; --k) {
    double sum = y[k];
    for (int j = k + 1; j < kUnknowns; ++j) sum -= a[k][j] * x[static_cast<std::size_t>(j)];
    x[static_cast<std::size_t>(k)] = sum / a[k][k];
  }
  return x;
}

/// out += the line, `whole` samples late and through the 6 taps.
void addPath(const double* line, int size, long long at, int whole, const double* taps, double* out, int n) {
  const double* x = line + ((at - whole - 5) & (size - 1));
  int i = 0;
  Pack t[6];
  for (int k = 0; k < 6; ++k) t[k] = Pack::all(taps[5 - k]);
  for (; i + Pack::kSize <= n; i += Pack::kSize) {
    Pack y = Pack::load(out + i);
    for (int k = 0; k < 6; ++k) y = Pack::fma(t[k], Pack::load(x + i + k), y);
    y.store(out + i);
  }
  for (; i < n; ++i)
    for (int k = 0; k < 6; ++k) out[i] += taps[5 - k] * x[i + k];
}

/// Every line is written twice, `size` samples apart, so that a block is read in one piece.
void writeLine(double* line, int size, long long at, const double* x, int n) {
  for (int i = 0; i < n; ++i) {
    const auto w = (at + i) & (size - 1);
    line[w] = line[w + size] = x[i];
  }
}

}  // namespace

BandFilter fitBands(const BandGains& wanted, double fs, bool insideLoop) {
  double at[kPoints], weight[kPoints], target[kPoints];
  int p = 0;
  const auto point = [&](double f, double w) { at[p] = f, weight[p++] = w; };
  for (const double f : kFrequencies) point(f, 3.0);
  for (int k = 1; k < kBands; ++k) point(std::sqrt(kFrequencies[k] * kFrequencies[k - 1]), 1.0);
  for (const double f : {kFrequencies[0] / 1.6, kFrequencies[0] / 3.0, kFrequencies[kBands - 1] * 1.4, kFrequencies[kBands - 1] * 2.0}) point(f, 0.5);
  double octaves[kBands];
  for (int k = 0; k < kBands; ++k) octaves[k] = std::log(kFrequencies[k]);
  for (int i = 0; i < kPoints; ++i) target[i] = interpolate(std::log(at[i]), octaves, wanted.data(), kBands);
  BandGains gains;
  gains.fill(-1.0);
  double offset = 0.0;
  for (int turn = 0; turn < 4; ++turn) {               // what a band does to the others depends on the gains: measured again
    double a[kPoints][kUnknowns], y[kPoints];
    for (int k = 0; k < kBands; ++k) {
      const double g = gains[static_cast<std::size_t>(k)], probe = std::abs(g) < 0.05 ? -0.05 : g;
      const auto c = section(k, probe, fs);
      for (int i = 0; i < kPoints; ++i) a[i][k] = response(c, at[i], fs) / probe * weight[i];
    }
    for (int i = 0; i < kPoints; ++i) a[i][kBands] = weight[i], y[i] = target[i] * weight[i];
    const auto x = solve(a, y);
    std::copy(x.begin(), x.begin() + kBands, gains.begin());
    offset = x[kBands];
  }
  BandFilter out;
  for (int k = 0; k < kBands; ++k) out[static_cast<std::size_t>(k)] = section(k, gains[static_cast<std::size_t>(k)], fs);
  if (insideLoop) {                                    // below 0 dB at every frequency
    double most = -1e9;
    for (int i = 0; i <= 400; ++i) {
      const double f = i == 0 ? 0.0 : 10.0 * std::pow(fs / 20.0, (i - 1) / 399.0);
      double sum = 0.0;
      for (const auto& c : out) sum += response(c, f, fs);
      most = std::max(most, sum);
    }
    offset = std::min(offset, -0.02 - most);
  }
  for (int k = 0; k < 3; ++k) out[0][static_cast<std::size_t>(k)] *= std::pow(10.0, offset / 20);
  return out;
}

std::vector<Microphone> microphones(Array kind, const Point& centre) {
  struct Shape { double spacing, angle, pattern, forward; };
  constexpr Shape shapes[] = {{0.60, 0, 1, 0}, {0, 90, 0.5, 0}, {0.17, 110, 0.5, 0}, {0.30, 90, 0.5, 0}, {0, 90, 0, 0}, {2.0, 0, 1, 1.5}, {0, 0, 0.5, 0}};
  const Shape& s = shapes[static_cast<int>(kind)];
  const double half = std::sqrt(0.5);
  if (kind == Array::MidSide)                           // left = (M + S) / sqrt 2, right = (M - S) / sqrt 2; the side one faces left
    return {{centre, {0, -1, 0}, s.pattern, {half, half}}, {centre, {-1, 0, 0}, 0.0, {half, -half}}};
  const double turn = s.angle / 2 * kPi / 180;
  std::vector<Microphone> out;
  for (const double side : {-1.0, 1.0})
    out.push_back({{centre[0] + side * s.spacing / 2, centre[1], centre[2]}, {side * std::sin(turn), -std::cos(turn), 0},
                   s.pattern, {side < 0 ? 1.0 : 0.0, side < 0 ? 0.0 : 1.0}});
  if (kind == Array::DeccaTree) out.push_back({{centre[0], centre[1] - s.forward, centre[2]}, {0, -1, 0}, s.pattern, {half, half}});
  return out;
}

// --- preparation

Room::Room(const Space& space, std::vector<Point> sources, std::vector<Microphone> microphones, double fs, double sooner)
    : space_(space), positions_(std::move(sources)), microphones_(std::move(microphones)), fs_(fs) {
  if (fs < kLowestRate) throw std::runtime_error("the sample rate is too low for the room");
  if (positions_.empty() || positions_.size() > kMostSources || microphones_.empty()) throw std::runtime_error("a room needs sources and microphones");
  const Point size = space_.size();
  const auto inside = [&](const Point& p) {
    for (std::size_t k = 0; k < 3; ++k)
      if (!(p[k] > 0.0 && p[k] < size[k])) return false;
    return true;
  };
  for (const Point& p : positions_)
    if (!inside(p)) throw std::runtime_error("a source is outside the room");
  for (const Microphone& m : microphones_)
    if (!inside(m.position)) throw std::runtime_error("a microphone is outside the room");
  speed_ = 331.3 * std::sqrt(1 + space_.temperature / 273.15);
  const double floor = space_.width * space_.length, walls = 2 * (space_.width + space_.length) * space_.height, area = walls + 2 * floor;
  freePath_ = 4 * space_.volume() / area;
  const Material materials[3] = {space_.walls, space_.ceiling, space_.floor};
  double logs = 0.0;
  longest_ = 0.0;
  for (std::size_t b = 0; b < kBands; ++b) {
    for (std::size_t k = 0; k < 3; ++k) absorption_[k][b] = kAbsorption[static_cast<int>(materials[k])][std::min<std::size_t>(b, 5)];
    const double mean = (walls * absorption_[0][b] + floor * (absorption_[1][b] + absorption_[2][b])) / area;
    const double air = airLoss(kFrequencies[b], space_.temperature, space_.humidity);      // Eyring
    decay_[b] = std::min(30.0, std::max(0.1, 0.161 * space_.volume() / (-area * std::log(1 - mean) + 4 * air * space_.volume())));
    longest_ = std::max(longest_, decay_[b]);
    if (b >= 2 && b < 5) logs += std::log(decay_[b]) / 3;
  }
  middle_ = std::exp(logs);
  fieldEnergy_ = 4 * kPi * speed_ / (space_.volume() * fs_);
  preparePaths();
  prepareNetwork();
  prepareField();
  prepareCoherence();
  advance(sooner);
  clear();
}

/// Whole delay and the taps of a fractional one (Lagrange, order 5) from a point to a microphone.
Room::Path Room::path(const Point& from, const Microphone& to, double gain) const {
  constexpr double kLeast = 2.0;                       // samples: the taps are best between 2 and 3
  const double far = distance(from, to.position);
  const Point way = {(from[0] - to.position[0]) / std::max(far, 1e-9), (from[1] - to.position[1]) / std::max(far, 1e-9),
                     (from[2] - to.position[2]) / std::max(far, 1e-9)};
  const double delay = std::max(far / speed_ * fs_, kLeast);
  Path out;
  out.whole = static_cast<int>(std::floor(delay - kLeast));
  const double rest = delay - out.whole;
  gain *= (to.pattern + (1 - to.pattern) * dot3(way, to.axis)) / std::max(far, kNear);
  for (int k = 0; k < kTaps; ++k) {
    double h = 1.0;
    for (int m = 0; m < kTaps; ++m)
      if (m != k) h *= (rest - m) / (k - m);
    out.taps[k] = gain * h;
  }
  return out;
}

namespace {

struct Image {
  Point place;
  int kind, order;
};

/// Images of a source in a rectangular room, orders 1 and 2 (Allen and Berry 1979).
std::vector<Image> images(const Point& source, const Point& size) {
  constexpr int axis[6][2] = {{0, 0}, {0, 1}, {1, 0}, {1, 1}, {-1, 0}, {-1, 1}};
  std::vector<Image> out;
  for (const auto& x : axis)
    for (const auto& y : axis)
      for (const auto& z : axis) {
        const int hits[3] = {std::abs(x[0]) + std::abs(x[0] - x[1]) + std::abs(y[0]) + std::abs(y[0] - y[1]), std::abs(z[0]), std::abs(z[0] - z[1])};
        const int order = hits[0] + hits[1] + hits[2];
        if (order < 1 || order > 2) continue;
        Image i{{}, 0, order};
        const int* side[3] = {x, y, z};
        for (std::size_t k = 0; k < 3; ++k) i.place[k] = (1 - 2 * side[k][1]) * source[k] + 2 * side[k][0] * size[k];
        while (kHits[i.kind][0] != hits[0] || kHits[i.kind][1] != hits[1] || kHits[i.kind][2] != hits[2]) ++i.kind;
        out.push_back(i);
      }
  return out;
}

}  // namespace

void Room::preparePaths() {
  // The diffuse field is heard from one place: that of the microphones, weighted by the energy that each one brings.
  Point centre{};
  double total = 0.0;
  for (const Microphone& m : microphones_) {
    const double w = diffuseEnergy(m) * (m.mix[0] * m.mix[0] + m.mix[1] * m.mix[1]);
    total += w;
    for (std::size_t k = 0; k < 3; ++k) centre[k] += w * m.position[k];
  }
  for (double& x : centre) x /= total;
  std::vector<double> second;                          // m, from the images of order 2
  double farthest = 0.0;
  for (const Point& p : positions_) {
    farthest = std::max(farthest, distance(p, centre));
    const auto all = images(p, space_.size());
    for (const Image& i : all) {
      classOf_.push_back(i.kind);
      if (i.order == 2) second.push_back(distance(i.place, centre));
    }
    for (const Microphone& m : microphones_) {
      direct_.push_back(path(p, m, 1.0));
      for (const Image& i : all) images_.push_back(path(i.place, m, std::pow(1 - space_.scattering, 0.5 * i.order)));
    }
  }
  std::sort(second.begin(), second.end());
  const std::size_t half = second.size() / 2;
  mixing_ = 0.5 * (second[half - 1] + second[half]) / speed_;
  fieldStart_ = farthest / speed_;                     // when the direct sound of the farthest source arrives
  for (int c = 0; c < kClasses; ++c) {
    BandGains loss{};
    for (std::size_t b = 0; b < kBands; ++b)
      for (std::size_t k = 0; k < 3; ++k) loss[b] += kHits[c][k] * 10 * std::log10(1 - absorption_[k][b]);
    reflected_[0][c].coef = reflected_[1][c].coef = fitBands(loss, fs_);
  }
}

/// Filter of a field that decayed for `seconds`, relative to the middle bands.
BandFilter Room::colour(double seconds) const {
  BandGains g;
  for (std::size_t b = 0; b < kBands; ++b) g[b] = -60 * seconds * (1 / decay_[b] - 1 / middle_);
  return fitBands(g, fs_);
}

void Room::prepareNetwork() {
  // Lengths: distinct primes, evenly spread in log time, dealt across the groups of 4.
  double base[kLines], mean = 0.0;
  for (int j = 0; j < kLines; ++j) mean += (base[j] = kShortestLine * std::pow(kLongestLine / kShortestLine, j / double(kLines - 1))) / kLines;
  const double scale = std::min(6.0, std::max(0.25, freePath_ / speed_ / (mean * 1e-3)));
  int last = 1, sum = 0;
  for (int j = 0; j < kLines; ++j) {
    last = std::max(static_cast<int>(base[j] * 1e-3 * scale * fs_), last + 1);
    while (!prime(last)) ++last;
    lengths_[static_cast<std::size_t>((j % 4) * 4 + j / 4)] = last;
    sum += last;
  }
  loop_.assign(kBands * 5 * kLines, 0.0);
  for (std::size_t j = 0; j < kLines; ++j) {
    BandGains g;
    for (std::size_t b = 0; b < kBands; ++b) g[b] = -60 * lengths_[j] / (fs_ * decay_[b]);
    const BandFilter c = fitBands(g, fs_, true);
    for (std::size_t k = 0; k < kBands; ++k)
      for (std::size_t m = 0; m < 5; ++m) loop_[(5 * k + m) * kLines + j] = c[k][m];
  }
  for (int j = 0; j < kLines / 2; ++j) turnStep_[j] = 2 * kPi * kTurnRate * (1 + 0.29 * j / 16) * 16 / fs_;      // a rate of its own for each pair
  const auto allPass = [&](AllPass& a, double ms) {
    a.delay = static_cast<int>(std::nearbyint(ms * 1e-3 * fs_));
    a.line.resize(static_cast<std::size_t>(powerOfTwo(a.delay + 1)));
  };
  const double rate = kDecay / middle_;
  double in = 0.0, out = 0.0;
  for (int m = 0; m < 2; ++m) {
    for (int k = 0; k < 4; ++k) allPass(in_[m][k], kInMs[m][k]);
    for (int k = 0; k < 2; ++k) allPass(out_[m][k], kOutMs[m][k]);
    in += spread(kInGain, kInMs[m], 4, rate) / 2;
    out += spread(kOutGain, kOutMs[m], 2, rate) / 2;
  }
  // First output of the network at the median arrival of the images of order 2.
  const int shortest = *std::min_element(lengths_.begin(), lengths_.end());
  lateDelay_ = static_cast<int>(std::max(0.0, mixing_ - shortest / fs_) * fs_);
  // Diffuse field of a source of unit pressure at 1 m: 4 pi c / V per second. The network gives 1 / (sum of the lines) per sample for a
  // unit of energy. The all-passes only delay the sound: their spread is compensated.
  const double start = lateDelay_ / fs_ + std::log(in * out) / rate;
  lateGain_ = std::sqrt(fieldEnergy_ * sum * std::exp(-rate * start)) / std::sqrt(2.0);
  lateFilter_.coef = colour(std::max(0.0, start));
}

/// The taps of the early diffuse field, with the energy that the images leave out, until the network takes over.
void Room::prepareField() {
  const double shortest = *std::min_element(lengths_.begin(), lengths_.end()) / fs_, longest = *std::max_element(lengths_.begin(), lengths_.end()) / fs_;
  const double fade = 0.035 + 0.25 * (longest - shortest), begin = std::min(lateDelay_ / fs_ + shortest, kFieldMost - fade);
  const double s = space_.scattering, q = 1 - s;
  std::vector<double> energy;
  double total = 0.0, moment = 0.0, most = 0.0;
  for (const FieldTap& tap : kFieldTaps) {
    const double t = tap.time, n = t * speed_ / freePath_;                                    // mean number of reflections
    const double specular = std::exp(-n * s), rendered = std::exp(-n) * (1 + n * q + 0.5 * n * q * n * q);
    const double share = 1 - specular + std::max(0.0, specular - rendered) * std::min(1.0, s / 0.05);
    const double fall = std::cos(kPi / 2 * std::min(1.0, std::max(0.0, (t - begin) / fade)));
    const double e = t < fieldStart_ ? 0.0 : fieldEnergy_ * std::exp(-kDecay * t / middle_) * share * fall * fall * (kFieldSpacing + kFieldGrowth * t) * fs_;
    energy.push_back(e);
    total += e;
    moment += e * t;
    most = std::max(most, e);
  }
  for (std::size_t k = 0; k < energy.size(); ++k)
    if (const FieldTap& tap = kFieldTaps[k]; energy[k] > 1e-12 * most)
      field_[tap.group].push_back({static_cast<int>(std::nearbyint(tap.time * fs_)), tap.sign * std::sqrt(energy[k])});
  fieldFilter_.coef = colour(total > 0 ? moment / total : 0.0);
}

/// Mixes two signals that have nothing in common so that they match the two outputs in a diffuse field.
void Room::prepareCoherence() {
  double apart = 1e9;
  for (std::size_t a = 0; a < microphones_.size(); ++a)
    for (std::size_t b = a + 1; b < microphones_.size(); ++b)
      if (const double d = distance(microphones_[a].position, microphones_[b].position); d > 0.01) apart = std::min(apart, d);
  if (apart == 1e9) apart = 0.01;
  // Two regions meet where k d = 1 for the closest microphones: those farther apart share nothing in either.
  const double corner = std::min(5000.0, std::max(50.0, speed_ / (2 * kPi * apart)));
  const auto matrix = [&](double f, double (&out)[2][2]) {
    double e[2][2];
    diffuseOutputs(microphones_, f, speed_, e);
    const double own[2] = {std::sqrt(std::max(e[0][0], 0.0)), std::sqrt(std::max(e[1][1], 0.0))};
    double c = std::min(own[0], own[1]) > 1e-9 * std::max(own[0], own[1]) ? e[0][1] / (own[0] * own[1]) : 0.0;
    c = std::min(0.999, std::max(-0.999, c));
    const double p = std::sqrt((1 + c) / 2), m = std::sqrt((1 - c) / 2);                      // each signal goes in equal shares to both sides
    for (int i = 0; i < 2; ++i)
      for (int j = 0; j < 2; ++j) out[i][j] = own[i] * (i == j ? p + m : p - m) / std::sqrt(2.0);
  };
  matrix(0.5 * corner, low_);
  matrix(kPi * corner, high_);
  crossover_ = 1 - std::exp(-2 * kPi * corner / fs_);
}

void Room::advance(double seconds) {
  int n = static_cast<int>(seconds * fs_);
  for (const Path& p : direct_) n = std::min(n, p.whole);
  for (Path& p : direct_) p.whole -= n;
  for (Path& p : images_) p.whole -= n;
  for (auto& group : field_)
    for (Tap& t : group) t.delay = std::max(0, t.delay - n);
  lateDelay_ = std::max(0, lateDelay_ - n);
}

double Room::power(const Point& place) const {
  constexpr double f = 500.0;
  const auto heard = [&](const Point& p, double gain) {
    double sum = 0.0, g[8] = {};
    const std::size_t count = std::min<std::size_t>(8, microphones_.size());
    for (std::size_t a = 0; a < count; ++a) {
      const Path x = path(p, microphones_[a], gain);
      for (const double t : x.taps) g[a] += t;
    }
    for (std::size_t a = 0; a < count; ++a)
      for (std::size_t b = 0; b < count; ++b)
        sum += g[a] * g[b] * sinc(2 * f * distance(microphones_[a].position, microphones_[b].position) / speed_)
               * (microphones_[a].mix[0] * microphones_[b].mix[0] + microphones_[a].mix[1] * microphones_[b].mix[1]);
    return std::max(0.0, sum);
  };
  double total = heard(place, 1.0);
  for (const Image& i : images(place, space_.size())) {
    double kept = 1.0;
    for (std::size_t k = 0; k < 3; ++k) kept *= std::pow(1 - absorption_[k][2], kHits[i.kind][k]);
    total += heard(i.place, std::sqrt(kept * std::pow(1 - space_.scattering, i.order)));
  }
  double field[2][2];
  diffuseOutputs(microphones_, f, speed_, field);
  const double start = (mixing_ + fieldStart_) / 2;                                           // the images carry a part of what comes before
  return total + (field[0][0] + field[1][1]) * fieldEnergy_ * fs_ * middle_ / kDecay * std::exp(-kDecay * start / middle_);
}

// --- what sounds

void Room::clear() {
  at_ = 0;
  int farthest = 0;
  for (const Path& p : images_) farthest = std::max(farthest, p.whole);
  for (const Path& p : direct_) farthest = std::max(farthest, p.whole);
  int late = lateDelay_;
  for (const auto& group : field_)
    for (const Tap& t : group) late = std::max(late, t.delay);
  lines_.resize(sources(), 2 * powerOfTwo(farthest + kChunk + 6));
  fieldLine_.resize(1, 2 * powerOfTwo(late + kChunk));
  lateLine_.resize(1, 2 * powerOfTwo(late + kChunk));
  network_.resize(kLines, powerOfTwo(*std::max_element(lengths_.begin(), lengths_.end()) + 1));
  heard_.resize(kClasses + 1, kChunk);
  classes_.resize(2 * kClasses, kChunk);
  scratch_.resize(6, kChunk);
  loopState_.assign(kBands * 2 * kLines, 0.0);
  const auto rest = [](Biquads& b) {
    for (auto& s : b.state) s[0] = s[1] = 0.0;
  };
  for (auto& side : reflected_)
    for (Biquads& b : side) rest(b);
  rest(fieldFilter_);
  rest(lateFilter_);
  for (int m = 0; m < 2; ++m) {
    for (AllPass& a : in_[m]) std::fill(a.line.begin(), a.line.end(), 0.0);
    for (AllPass& a : out_[m]) std::fill(a.line.begin(), a.line.end(), 0.0);
    cross_[m] = 0.0;
  }
}

void Room::Biquads::run(double* x, int n) {
  for (int k = 0; k < kBands; ++k) {
    const auto& c = coef[static_cast<std::size_t>(k)];
    double z1 = state[k][0], z2 = state[k][1];
    for (int i = 0; i < n; ++i) {
      const double y = c[0] * x[i] + z1;
      z1 = c[1] * x[i] - c[3] * y + z2;
      z2 = c[2] * x[i] - c[4] * y;
      x[i] = y;
    }
    state[k][0] = keep(z1), state[k][1] = keep(z2);
  }
}

void Room::AllPass::run(double* x, int n, long long at, double gain) {
  const auto mask = static_cast<long long>(line.size()) - 1;
  for (int i = 0; i < n; ++i) {
    const double old = line[static_cast<std::size_t>((at + i - delay) & mask)], v = x[i] + gain * old;
    line[static_cast<std::size_t>((at + i) & mask)] = keep(v);
    x[i] = old - gain * v;
  }
}

/// The feedback delay network, in place. Even lines take and give the left signal, odd lines the right one. The outputs are read from the
/// lines, before the matrix (VibeReverb docs/PATENTS.md, US 8,345,887). Each pair of lines is turned by a slowly varying angle (Schlecht and
/// Habets 2015): the loop stays lossless, but its resonances never settle.
void Room::network(double* left, double* right, int n) {
  const int mask = network_.columns() - 1;
  const double gain = std::sqrt(2.0 / kLines);
  const auto sign = [](int j) { return j / 2 % 2 ? -1.0 : 1.0; };
  alignas(32) double v[kLines];
  for (int i = 0; i < n; ++i) {
    const long long now = at_ + i;
    if (i == 0 || now % kTurnEvery == 0) {
      const auto step = static_cast<double>(now / kTurnEvery);
      for (int j = 0; j < kLines / 2; ++j) {
        const double angle = kTurnDepth * std::sin(2.39996 * j + turnStep_[j] * step);
        cos_[j] = std::cos(angle), sin_[j] = std::sin(angle);
      }
    }
    for (int j = 0; j < kLines; ++j) v[j] = network_[j][(now - lengths_[static_cast<std::size_t>(j)]) & mask];
    for (int k = 0; k < kBands; ++k) {
      const double* c = loop_.data() + 5 * k * kLines;
      double* z = loopState_.data() + 2 * k * kLines;
      for (int j = 0; j < kLines; j += Pack::kSize) {
        const Pack x = Pack::load(v + j), y = Pack::fma(Pack::load(c + j), x, Pack::load(z + j));
        const Pack next = Pack::less(Pack::load(c + 3 * kLines + j), y, Pack::fma(Pack::load(c + kLines + j), x, Pack::load(z + kLines + j)));
        next.store(z + j);
        Pack::less(Pack::load(c + 4 * kLines + j), y, Pack::load(c + 2 * kLines + j) * x).store(z + kLines + j);
        y.store(v + j);
      }
    }
    double a = 0.0, b = 0.0;
    for (int j = 0; j < kLines; j += 2) a += sign(j) * v[j], b += sign(j) * v[j + 1];
    for (int j = 0; j < kLines / 2; ++j) {
      const double x = v[2 * j], y = v[2 * j + 1];
      v[2 * j] = cos_[j] * x - sin_[j] * y;
      v[2 * j + 1] = sin_[j] * x + cos_[j] * y;
    }
    for (int g = 0; g < kLines; g += 4) {              // H x H, with H = I - 1 1' / 2 of order 4
      const double s = 0.5 * (v[g] + v[g + 1] + v[g + 2] + v[g + 3]);
      for (int j = 0; j < 4; ++j) v[g + j] -= s;
    }
    for (int j = 0; j < 4; ++j) {
      const double s = 0.5 * (v[j] + v[j + 4] + v[j + 8] + v[j + 12]);
      for (int g = 0; g < kLines; g += 4) v[g + j] -= s;
    }
    for (int j = 0; j < kLines; ++j) network_[j][now & mask] = keep(v[j] + sign(j) * gain * (j % 2 ? right[i] : left[i]));
    left[i] = a * gain;
    right[i] = b * gain;
  }
  for (double& z : loopState_) z = keep(z);
}

void Room::process(const double* const* sources, double* const* out, int n, double from, double to) {
  const double step = (to - from) / std::max(1, n);
  std::array<const double*, kMostSources> x{};
  for (int at = 0; at < n; at += kChunk) {
    const int size = std::min(kChunk, n - at);
    for (std::size_t s = 0; s < positions_.size(); ++s) x[s] = sources[s] + at;
    double* y[2] = {out[0] + at, out[1] + at};
    chunk(x.data(), y, size, from + step * at, step);
  }
}

void Room::chunk(const double* const* sources, double* const* out, int n, double wet, double step) {
  const int size = lines_.columns() / 2, count = this->sources();
  double *sum = scratch_[0], *field[2] = {scratch_[1], scratch_[2]}, *late[2] = {scratch_[3], scratch_[4]}, *work = scratch_[5];
  std::fill(sum, sum + n, 0.0);
  classes_.clear();
  for (int s = 0; s < count; ++s) {
    writeLine(lines_[s], size, at_, sources[s], n);
    for (int i = 0; i < n; ++i) sum[i] += sources[s][i];
  }
  // What each microphone gets, by class of reflection, the direct sound last; then to both outputs.
  const int mics = static_cast<int>(microphones_.size());
  for (int m = 0; m < mics; ++m) {
    heard_.clear();
    for (int s = 0; s < count; ++s) {
      const auto at = static_cast<std::size_t>(s * mics + m);
      addPath(lines_[s], size, at_, direct_[at].whole, direct_[at].taps, heard_[kClasses], n);
      for (std::size_t k = 0; k < kImages; ++k) {
        const Path& p = images_[at * kImages + k];
        addPath(lines_[s], size, at_, p.whole, p.taps, heard_[classOf_[static_cast<std::size_t>(s) * kImages + k]], n);
      }
    }
    for (int side = 0; side < 2; ++side) {
      const double g = microphones_[static_cast<std::size_t>(m)].mix[side];
      if (g == 0.0) continue;
      for (int i = 0; i < n; ++i) out[side][i] += g * heard_[kClasses][i];
      for (int c = 0; c < kClasses; ++c) {
        double* bus = classes_[side * kClasses + c];
        for (int i = 0; i < n; ++i) bus[i] += g * heard_[c][i];
      }
    }
  }
  for (int side = 0; side < 2; ++side)
    for (int c = 0; c < kClasses; ++c) {
      double* bus = classes_[side * kClasses + c];
      reflected_[side][c].run(bus, n);
      for (int i = 0; i < n; ++i) out[side][i] += (wet + step * i) * bus[i];
    }
  // Early diffuse field: two groups of taps on the sum of the sources.
  std::copy(sum, sum + n, work);
  fieldFilter_.run(work, n);
  const int length = fieldLine_.columns() / 2;
  writeLine(fieldLine_[0], length, at_, work, n);
  for (int g = 0; g < 2; ++g) {
    std::fill(field[g], field[g] + n, 0.0);
    for (const Tap& t : field_[g]) {
      const double* x = fieldLine_[0] + ((at_ - t.delay) & (length - 1));
      for (int i = 0; i < n; ++i) field[g][i] += t.gain * x[i];
    }
  }
  // Late reverberation: one network for every source.
  writeLine(lateLine_[0], length, at_, sum, n);
  const double* x = lateLine_[0] + ((at_ - lateDelay_) & (length - 1));
  for (int i = 0; i < n; ++i) work[i] = x[i] * lateGain_;
  lateFilter_.run(work, n);
  for (int m = 0; m < 2; ++m) {
    std::copy(work, work + n, late[m]);
    for (AllPass& a : in_[m]) a.run(late[m], n, at_, kInGain);
  }
  network(late[0], late[1], n);
  for (int i = 0; i < n; ++i) {                        // sum and difference of the groups: two signals with nothing in common
    const double w = wet + step * i;
    late[0][i] = w * (late[0][i] + field[0][i] + field[1][i]);
    late[1][i] = w * (late[1][i] + field[0][i] - field[1][i]);
  }
  for (int m = 0; m < 2; ++m)
    for (AllPass& a : out_[m]) a.run(late[m], n, at_, kOutGain);
  // What the two outputs have in common, below and above the crossover.
  for (int i = 0; i < n; ++i) {
    for (int m = 0; m < 2; ++m) cross_[m] = keep(cross_[m] + crossover_ * (late[m][i] - cross_[m]));
    for (int m = 0; m < 2; ++m)
      out[m][i] += low_[m][0] * cross_[0] + high_[m][0] * (late[0][i] - cross_[0]) + low_[m][1] * cross_[1] + high_[m][1] * (late[1][i] - cross_[1]);
  }
  at_ += n;
}

}  // namespace vibestrings
