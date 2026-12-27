#include "Electrics.h"

#include <cmath>
#include <cstdint>
#include <cstring>

namespace vibestrings {

namespace {

constexpr double kSide = 3.2;              // see python/vibestrings/electric/pickups.py for these three
constexpr double kNearest = 0.5e-3;        // m
constexpr double kDrift = 3.0;             // Hz
constexpr double kContact = 10.0;          // ohm, a closed switch or the end of a pot
constexpr double kFade = 0.01;             // s

/// a to the power -4/3, for 1e-30 < a < 1e30: a first guess from the exponent of the number, then Newton. Four times faster than std::cbrt.
inline double power(double a) {
  const float rough = static_cast<float>(a);
  std::uint32_t bits;
  std::memcpy(&bits, &rough, sizeof bits);
  bits = 0x54a2fa8cu - bits / 3u;
  float guess;
  std::memcpy(&guess, &bits, sizeof guess);
  double y = guess;                                    // a^(-1/3), within 4 %
  for (int k = 0; k < 4; ++k) y += y * (1.0 - a * y * y * y) * (1.0 / 3.0);
  return y * y * y * y;
}

inline double slope(double x, double radius2, double length) {
  const double y = x + length;
  return (radius2 + y * y / 3.0) * power(radius2 + y * y) - (radius2 + x * x / 3.0) * power(radius2 + x * x);
}

/// Share of the resistance of an audio pot: about 12 % half way.
double taper(double turn) { return turn * turn * turn; }

}  // namespace

void transduce(int n, const double* across, const double* along, const FluxLaw& law, double* place, double fs, double* emf) {
  const double keep = 1.0 - 2.0 * kPi * kDrift / fs, dt = 1.0 / fs;
  for (int i = 0; i < n; ++i) {
    place[0] = keep * place[0] + dt * across[i];
    place[1] = keep * place[1] + dt * along[i];
    const double x = std::max(kNearest, law.distance + place[0]), h = law.side + place[1], far = std::sqrt(x * x + kSide * h * h);
    emf[i] += law.strength * slope(far, law.radius2, law.length) * (x * across[i] + kSide * h * along[i]) / far;
  }
}

bool Circuit::sameControls(const Circuit& other) const {
  bool same = volume == other.volume && tone == other.tone;
  for (int k = 0; k < pickups; ++k) same = same && selected[k] == other.selected[k] && level[k] == other.level[k];
  return same;
}

void Electronics::prepare(const Circuit& circuit, double fs) {
  fs_ = fs;
  states_ = 2 * circuit.pickups + 2;
  fade_ = std::max(1, static_cast<int>(kFade * fs));
  asked_ = playing_ = circuit;
  solve(circuit, solution_);
  clear();
}

void Electronics::clear() {
  charge_ = oldCharge_ = Charge();
  left_ = 0;
  if (waiting_) {
    playing_ = asked_;
    solve(playing_, solution_);
    waiting_ = false;
  }
}

void Electronics::set(const Circuit& circuit) {
  asked_ = circuit;
  waiting_ = !asked_.sameControls(playing_);
}

void Electronics::turn() {
  old_ = solution_;
  oldCharge_ = charge_;
  playing_ = asked_;
  solve(playing_, solution_);
  left_ = fade_;
  waiting_ = false;
}

/// States: current and voltage of each coil, tone capacitor, output. x' = a x + b u, then exactly from one sample to the next.
void Electronics::solve(const Circuit& c, Solution& out) {
  const int n = states_, m = c.pickups, tone = n - 2, end = n - 1, whole = n + 2 * m;
  double a[kStates][kStates] = {}, b[kStates][kMostPickups] = {}, g[kStates] = {};
  // The common point has no capacitor: its voltage is the mean of its neighbours, by conductance.
  const double gTone = 1.0 / (taper(c.tone) * c.tonePot + kContact), gTop = 1.0 / ((1.0 - taper(c.volume)) * c.volumePot + kContact);
  const double gLow = 1.0 / (taper(c.volume) * c.volumePot + kContact);
  g[tone] = gTone;
  g[end] = gTop;
  for (int k = 0; k < m; ++k)
    if (c.selected[k]) g[2 * k + 1] = 1.0 / (kContact + (1.0 - taper(c.level[k])) * c.blendPot);
  double total = 0.0;
  for (int k = 0; k < n; ++k) total += g[k];
  const auto common = [&](int row, double gain) {
    for (int k = 0; k < n; ++k) a[row][k] += gain * g[k] / total;
  };
  for (int k = 0; k < m; ++k) {
    const auto& p = c.coil[k];
    const int i = 2 * k, v = 2 * k + 1;
    const double part = 1.0 / (1.0 + p.resistance / p.eddy);
    // Voltage on the inductance, L di/dt; the eddy resistance carries its own current.
    a[i][i] = -part * p.resistance / p.inductance;
    a[i][v] = -part / p.inductance;
    b[i][k] = part / p.inductance;
    a[v][i] = part / p.capacitance;
    a[v][v] = -part / p.eddy / p.capacitance;
    b[v][k] = part / p.eddy / p.capacitance;
    common(v, g[v] / p.capacitance);
    a[v][v] -= g[v] / p.capacitance;
    if (c.blendPot > 0.0) a[v][v] -= 1.0 / (taper(c.level[k]) * c.blendPot + kContact) / p.capacitance;
  }
  common(tone, gTone / c.toneCapacitor);
  a[tone][tone] -= gTone / c.toneCapacitor;
  common(end, gTop / c.cable);
  a[end][end] -= (gTop + gLow + 1.0 / c.amplifier) / c.cable;

  // Exponential of [[a dt, b dt, 0], [0, 0, 1], [0, 0, 0]], by scaling and squaring. The coils in amperes and in volts differ by orders of
  // magnitude: each state is first counted in units that even the matrix out.
  using Matrix = std::array<std::array<double, kWhole>, kWhole>;
  Matrix x{}, power{}, sum{}, next{};
  double unit[kStates];
  for (int k = 0; k < n; ++k) unit[k] = 1.0;
  for (int k = 0; k < m; ++k) unit[2 * k] = std::sqrt(c.coil[k].capacitance / c.coil[k].inductance);
  double norm = 0.0;
  for (int r = 0; r < n; ++r) {
    double row = 0.0;
    for (int k = 0; k < n; ++k) row += std::abs(x[r][k] = a[r][k] * unit[k] / unit[r] / fs_);
    for (int k = 0; k < m; ++k) row += std::abs(x[r][n + k] = b[r][k] / unit[r] / fs_);
    norm = std::max(norm, row);
  }
  for (int k = 0; k < m; ++k) x[n + k][n + m + k] = 1.0;
  norm = std::max(norm, 1.0);
  const int halvings = std::max(0, static_cast<int>(std::ceil(std::log2(norm))) + 2);
  const double scale = std::ldexp(1.0, -halvings);
  for (int r = 0; r < whole; ++r) {
    for (int k = 0; k < whole; ++k) x[r][k] *= scale;
    sum[r][r] = power[r][r] = 1.0;
  }
  const auto product = [whole](const Matrix& p, const Matrix& q, Matrix& result) {
    for (int r = 0; r < whole; ++r)
      for (int k = 0; k < whole; ++k) {
        double t = 0.0;
        for (int j = 0; j < whole; ++j) t += p[r][j] * q[j][k];
        result[r][k] = t;
      }
  };
  for (int order = 1; order <= 14; ++order) {
    product(power, x, next);
    for (int r = 0; r < whole; ++r)
      for (int k = 0; k < whole; ++k) sum[r][k] += power[r][k] = next[r][k] / order;
  }
  for (int k = 0; k < halvings; ++k) {
    product(sum, sum, next);
    sum = next;
  }
  for (int r = 0; r < n; ++r) {
    for (int k = 0; k < n; ++k) out.state[static_cast<std::size_t>(r * n + k)] = sum[r][k] * unit[r] / unit[k];
    for (int k = 0; k < m; ++k) {
      const auto at = static_cast<std::size_t>(r * m + k);
      out.now[at] = sum[r][n + m + k] * unit[r];
      out.before[at] = (sum[r][n + k] - sum[r][n + m + k]) * unit[r];
    }
  }
}

double Electronics::step(const Solution& s, Charge& c, const Table& emf, int i) const {
  const int n = states_, m = playing_.pickups;
  std::array<double, kStates> y;
  for (int r = 0; r < n; ++r) {
    double sum = 0.0;
    for (int k = 0; k < n; ++k) sum += s.state[static_cast<std::size_t>(r * n + k)] * c.x[static_cast<std::size_t>(k)];
    for (int k = 0; k < m; ++k) {
      const auto at = static_cast<std::size_t>(r * m + k);
      sum += s.before[at] * c.last[static_cast<std::size_t>(k)] + s.now[at] * emf[k][i];
    }
    y[static_cast<std::size_t>(r)] = sum;
  }
  for (int r = 0; r < n; ++r) c.x[static_cast<std::size_t>(r)] = y[static_cast<std::size_t>(r)];
  for (int k = 0; k < m; ++k) c.last[static_cast<std::size_t>(k)] = emf[k][i];
  return y[static_cast<std::size_t>(n - 1)];
}

void Electronics::process(int n, const Table& emf, double* out) {
  for (int i = 0; i < n; ++i) {
    if (waiting_ && left_ == 0) turn();
    out[i] = step(solution_, charge_, emf, i);
    if (left_ > 0) {
      out[i] += double(left_) / fade_ * (step(old_, oldCharge_, emf, i) - out[i]);
      --left_;
    }
  }
}

}  // namespace vibestrings
