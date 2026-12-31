#include "Person.h"

#include <cmath>
#include <complex>
#include <stdexcept>

namespace vibestrings {

namespace {

// Standard deviations between players, for an amount of 1.
constexpr double kOnset = 0.018;                       // s, of an attack around the beat of the ensemble
constexpr double kHabit = 0.35, kWander = 0.75;        // shares of this spread: always early or late; from note to note, with a memory
constexpr double kPitchHabit = 2.5, kLevelHabit = 0.10;          // cents; relative
constexpr double kForce = 0.06, kSpeed = 0.05, kPlace = 0.05;    // relative: bow
constexpr double kVibratoDepth = 0.22, kVibratoRate = 0.05;      // relative
constexpr double kOpenString = 1.5;                    // cents
constexpr double kModes = 0.012, kMode = 0.012, kRadiation = 0.12;                    // relative: all the modes of a body, each one, its sound
constexpr double kLimit = 2.2;                         // standard deviations, never more

/// a <- the inverse of a, n x n.
void invert(std::vector<double>& a, int n) {
  const auto at = [n](int i, int j) { return static_cast<std::size_t>(i * n + j); };
  std::vector<double> out(a.size(), 0.0);
  for (int i = 0; i < n; ++i) out[at(i, i)] = 1.0;
  for (int k = 0; k < n; ++k) {
    int best = k;
    for (int i = k + 1; i < n; ++i)
      if (std::abs(a[at(i, k)]) > std::abs(a[at(best, k)])) best = i;
    for (int j = 0; j < n; ++j) std::swap(a[at(k, j)], a[at(best, j)]), std::swap(out[at(k, j)], out[at(best, j)]);
    const double pivot = a[at(k, k)];
    for (int j = 0; j < n; ++j) a[at(k, j)] /= pivot, out[at(k, j)] /= pivot;
    for (int i = 0; i < n; ++i) {
      const double f = a[at(i, k)];
      if (i == k || f == 0.0) continue;
      for (int j = 0; j < n; ++j) a[at(i, j)] -= f * a[at(k, j)], out[at(i, j)] -= f * out[at(k, j)];
    }
  }
  a = std::move(out);
}

}  // namespace

/// Far enough from one another: a player also uses the few numbers after its own.
std::uint64_t seedOf(int rank, int seed) { return 0x5EC7104Eull + 7919ull * static_cast<std::uint64_t>(rank) + 1000003ull * static_cast<std::uint64_t>(seed); }

double someone(Random& random) { return std::min(kLimit, std::max(-kLimit, random.normal())); }

double Wander::step(double seconds, Random& random) {
  const double keep = begun_ ? std::exp(-seconds / memory_) : 0.0;
  begun_ = true;
  return value_ = keep * value_ + std::sqrt(1.0 - keep * keep) * someone(random);
}

double Timing::attack(double seconds, double amount) {
  static const double rest = std::sqrt(1.0 - kHabit * kHabit - kWander * kWander);
  const double wander = wander_.step(seconds, random_), x = kHabit * late_ + kWander * wander + rest * someone(random_);
  return amount * kOnset * std::min(kLimit, std::max(-kLimit, x));
}

Musician::Musician(const BowStyle& s, const StringBank& bowed, const StringBank& plucked, std::uint64_t start, double x)
    : amount(x), seed(start), style(s), strings(bowed), pizzicato(plucked) {
  Random random(seed);
  double draw[9];
  for (double& d : draw) d = someone(random);
  late = draw[0];
  sharp = x * kPitchHabit * draw[1];
  level = 1.0 + x * kLevelHabit * draw[2];
  for (double& f : style.force) f *= 1.0 + x * kForce * draw[3];
  for (double& p : style.place) p *= 1.0 + x * kPlace * draw[5];
  style.speed *= 1.0 + x * kSpeed * draw[4];
  style.vibratoCents *= std::exp(x * kVibratoDepth * draw[6]);
  style.vibratoRate *= 1.0 + x * kVibratoRate * draw[7];
  double cents[kMostStrings];
  for (double& c : cents) c = x * kOpenString * someone(random);
  // The same body under the bow and under the finger.
  std::vector<double> pitch, loud;
  for (int k = 0; k < std::max(strings.body.modes, pizzicato.body.modes); ++k) {
    pitch.push_back(std::exp(x * (kModes * draw[8] + kMode * someone(random))));
    loud.push_back(std::exp(x * kRadiation * someone(random)));
  }
  change(strings, shells_[0], pitch, loud, cents);
  change(pizzicato, shells_[1], pitch, loud, cents);
}

/// The modes at other frequencies, with the same mass and the same Q, and the bridge solved again with the strings.
void Musician::change(StringBank& bank, Shell& shell, const std::vector<double>& pitch, const std::vector<double>& loud, const double* cents) const {
  Body& body = bank.body;
  const double fs = bank.layout.fs;
  const auto modes = static_cast<std::size_t>(body.modes);
  for (std::vector<double>* v : {&shell.cv, &shell.cq, &shell.cf, &shell.radiation, &shell.velocityRadiation}) v->resize(modes);
  for (std::size_t k = 0; k < modes; ++k) {
    // Mass, resistance and stiffness of the trapezoidal rule, back from its coefficients.
    const double den = 0.5 / body.cf[k], mass = 0.5 * den * (1.0 + body.cv[k]) / fs, stiffness = body.cq[k] * den;
    const double resistance = den * (1.0 - body.cv[k]) - 0.5 * stiffness / fs;
    const std::complex<double> root = std::sqrt(std::complex<double>(resistance * resistance - 4.0 * mass * stiffness));
    const std::complex<double> s = (-resistance + root) / (2.0 * mass), z = (1.0 + 0.5 * s / fs) / (1.0 - 0.5 * s / fs);
    // Then the exact pole, moved, and the rule again.
    const std::complex<double> moved = std::exp(std::log(z) * pitch[k]), now = 2.0 * fs * (moved - 1.0) / (moved + 1.0);
    const double r = -2.0 * now.real() * mass, c = std::norm(now) * mass, total = mass * fs + 0.5 * r + 0.25 * c / fs;
    shell.cv[k] = (mass * fs - 0.5 * r - 0.25 * c / fs) / total;
    shell.cq[k] = c / total;
    shell.cf[k] = 0.5 / total;
    shell.radiation[k] = body.radiation[k] * loud[k];
    shell.velocityRadiation[k] = body.velocityRadiation[k] * loud[k];
  }
  const int ports = 2 * bank.strings;
  const auto at = [ports](int i, int j) { return static_cast<std::size_t>(i * ports + j); };
  std::vector<double> seen(static_cast<std::size_t>(ports * ports));                          // mobility of the bridge times the impedance of the strings
  for (int i = 0; i < ports; ++i)
    for (int j = 0; j < ports; ++j) {
      double sum = 0.0;
      for (int k = 0; k < body.modes; ++k) sum += bank.ports[i][k] * shell.cf[static_cast<std::size_t>(k)] * bank.ports[j][k];
      seen[at(i, j)] = sum * bank.set(0, j / 2).impedance;
    }
  shell.solve = seen;
  for (int i = 0; i < ports; ++i) shell.solve[at(i, i)] += 1.0;
  invert(shell.solve, ports);
  shell.drive.assign(seen.size(), 0.0);
  for (int i = 0; i < ports; ++i)
    for (int j = 0; j < ports; ++j)
      for (int k = 0; k < ports; ++k) shell.drive[at(i, j)] += 2.0 * shell.solve[at(i, k)] * seen[at(k, j)];
  body.cv = shell.cv.data(), body.cq = shell.cq.data(), body.cf = shell.cf.data();
  body.radiation = shell.radiation.data(), body.velocityRadiation = shell.velocityRadiation.data();
  bank.solve = shell.solve.data(), bank.drive = shell.drive.data();
  for (int s = 0; s < bank.strings; ++s) bank.tuning[s] = cents[s];
}

}  // namespace vibestrings
