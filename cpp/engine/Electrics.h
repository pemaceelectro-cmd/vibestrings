// Pickups, and the passive circuit behind them. Port of python/vibestrings/electric/pickups.py and circuit.py.

#pragma once

#include <array>
#include <vector>

#include "Numeric.h"

namespace vibestrings {

/// Flux law of a coil over one string, and where the string is above it.
struct FluxLaw {
  double strength = 0.0, length = 0.0, radius2 = 0.0, distance = 0.0, side = 0.0;
  static FluxLaw from(const double* row) { return {row[0], row[1], row[2], row[3], row[4]}; }
};

/// Adds to emf the voltage of a coil for the speeds of its string along both axes. place: displacement without its slow part (state).
void transduce(int n, const double* across, const double* along, const FluxLaw& law, double* place, double fs, double* emf);

inline constexpr int kMostPickups = 4;

/// Values of the parts, and the controls from 0 to 1.
struct Circuit {
  int pickups = 0;
  struct {
    double resistance, inductance, capacitance, eddy;
  } coil[kMostPickups] = {};
  double volumePot = 250e3, tonePot = 250e3, toneCapacitor = 22e-9, blendPot = 0.0, cable = 470e-12, amplifier = 1e6;
  double volume = 1.0, tone = 1.0, level[kMostPickups] = {1.0, 1.0, 1.0, 1.0};      // level: with a blend pot only
  bool selected[kMostPickups] = {};
  bool sameControls(const Circuit& other) const;
};

/// The circuit while it plays, integrated exactly between samples for voltages that go in straight lines.
///
/// A move of the controls is a cross-fade between the circuit as it was and the new one, which starts with the same charges: a pot that jumps
/// would click. Moves that come during a fade wait for its end, and only the last one counts.
class Electronics {
public:
  void prepare(const Circuit& circuit, double fs);
  void set(const Circuit& circuit);
  void clear();
  void process(int n, const Table& emf, double* out);
  const Circuit& circuit() const { return asked_; }

private:
  static constexpr int kStates = 2 * kMostPickups + 2, kWhole = kStates + 2 * kMostPickups;
  struct Solution {
    std::array<double, kStates * kStates> state{};
    std::array<double, kStates * kMostPickups> before{}, now{};      // input of the sample before, and of this one
  };
  struct Charge {
    std::array<double, kStates> x{};
    std::array<double, kMostPickups> last{};
  };
  void solve(const Circuit& circuit, Solution& out);
  double step(const Solution& s, Charge& c, const Table& emf, int i) const;
  void turn();

  Circuit asked_, playing_;
  Solution solution_, old_;
  Charge charge_, oldCharge_;
  double fs_ = 0.0;
  int states_ = 0, left_ = 0, fade_ = 1;
  bool waiting_ = false;
};

}  // namespace vibestrings
