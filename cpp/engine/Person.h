// What makes a musician different from the next one: instrument, habits, and small deviations while playing. The same spreads as in
// python/vibestrings/ensemble/musician.py; docs/ALGORITHMS.md, "Ensembles", says what they rest on. The random numbers are not those of Python.

#pragma once

#include <cstdint>
#include <memory>
#include <vector>

#include "Bowed.h"

namespace vibestrings {

/// Random numbers of standard deviation 1, never far from 0.
double someone(Random& random);

/// Values that keep something of the one before: an error that lasts for a few notes.
class Wander {
public:
  explicit Wander(double memory = 1.0) : memory_(memory) {}
  /// memory: s until two values are almost strangers.
  double step(double seconds, Random& random);

private:
  double memory_, value_ = 0.0;
  bool begun_ = false;
};

/// Where the random numbers of a player begin. rank: from 0, in a section. seed: the number of the person or of the section; 0 gives the players of the
/// sessions made before there was a choice.
std::uint64_t seedOf(int rank, int seed);

/// One player: a style and strings of their own, made from those of the file. A player is the same whatever the number of others.
struct Musician {
  Musician(const BowStyle& style, const StringBank& strings, const StringBank& pizzicato, std::uint64_t seed, double amount);
  Musician(const Musician&) = delete;
  Musician& operator=(const Musician&) = delete;

  double amount;
  std::uint64_t seed;
  double late, level;                                  // standard deviations, always early or late; factor
  double sharp;                                        // cents of the finger, on average
  BowStyle style;
  StringBank strings, pizzicato;

private:
  struct Shell {                                       // a body that is not quite the one of the file
    std::vector<double> cv, cq, cf, radiation, velocityRadiation, solve, drive;
  };
  void change(StringBank& bank, Shell& shell, const std::vector<double>& pitch, const std::vector<double>& loud, const double* cents) const;
  Shell shells_[2];
};

/// How early or late a musician attacks, s around the beat of the ensemble. amount: 0 to 1, without the synchronization.
class Timing {
public:
  explicit Timing(const Musician& who) : late_(who.late), random_(who.seed + 11) {}
  double attack(double seconds, double amount);

private:
  double late_;
  Random random_;
  Wander wander_{1.5};
};

}  // namespace vibestrings
