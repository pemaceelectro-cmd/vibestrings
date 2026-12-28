// Coupled waveguides: strings with two transverse axes on one modal body. Port of python/vibestrings/dsp/string_kernel.py, where the
// physics is explained; docs/ARCHITECTURE.md 6.3 has the equations.
//
// Convention: v = a + b, F = Z0 (a - b), with a the velocity wave arriving at the bridge and b the wave leaving it. Each line is split
// at the contact point of the finger, bow or hammer:
//
//     contact --r1--> bridge --l1--> contact --n2--> -[all-passes, losses] --n3--> contact
//
// Memory is taken by `prepare`. `run` allocates nothing and its result does not depend on the size of the blocks.

#pragma once

#include <cstdint>
#include <vector>

#include "Contact.h"
#include "Modes.h"
#include "Numeric.h"

namespace vibestrings {

inline constexpr int kLongest = 512;       // samples of one call of a kernel, at most

/// One string at one place of the left hand. The pointers belong to the instrument file.
struct StringSet {
  double impedance = 1.0, farDelay = 0.0, stretch = 0.0, pitch = 0.0;
  int dist = 0, nutGap = 0, bridgeGap = 0, period = 1, sections = 0, taps = 1;
  const double* allpass = nullptr;      // [section, 2]
  const double* loss = nullptr;
  const double* torsion = nullptr;      // impedance, delay, ratio of speeds, gain and pole at the nut, delay of the filter
  const double* hairShare = nullptr;    // [group]
};

/// The strings of the bridge that move, for a keyboard: only their places are solved.
struct MovingBridge {
  int places = 0, count = 0;
  std::vector<int> string, place;           // of each string that loads one of these places
  std::vector<double> share, impedance;     // of each string at its place; of each place
  Table solve, mobility;                    // [place, place]
};

/// Waves along the strings that have them, one row per string.
struct AxialRow {
  int string = 0, half = 0, cells = 0, place = 0;
  double scale = 0.0, keep = 0.0, share = 0.0, highpass = 0.0;
};

/// Strings of a keyboard that also vibrate along the plate, one row per string. The bridge is rigid for this motion, but its force still pushes the body.
struct SidewaysRow {
  int string = 0, place = 0;
  double force = 0.0;                        // on the bridge, N per m/s of the wave that arrives
};

struct Rosin {
  double hairDamping = 0.0, hairStiffness = 0.0, frictionStep = 1.0, grain = 1.0;
  const double *friction = nullptr, *hair = nullptr;
  int frictionSize = 0, hairSize = 0;
  double heat[3] = {};
};

/// What a coil reads of a string: velocity at a few samples.
struct Coil {
  int string = 0, pickup = 0, first = 0;
  const double* weight = nullptr;
};

struct StringLayout {
  int strings = 0, axes = 2, fast = 0;      // strings from `fast` on are computed at twice the rate
  int lineSize = 0, squareSize = 0, sections = 0, taps = 0, groups = 1, modes = 0, coilWidth = 0;
  bool keyboard = false;                    // bridge solved by MovingBridge, strings with hammers
  bool precise = false;                     // the body in double precision, as in Python: slower, and nobody hears it
  double fs = 0.0;
};

/// Gestures of one block, one value per sample. Null: nothing.
struct Controls {
  const double *bowSpeed = nullptr, *bowForce = nullptr;
  const double* bend = nullptr;             // samples added to the delay
  const double* bowPlace = nullptr;         // samples from the contact point towards the bridge; null: the hair stays
  const double* endSpeed[2] = {};           // m/s, of the stopped end
};

/// Electromagnetic sustainer over one string: python/vibestrings/exciters/sustainer.py. One coil hears the string, the other pushes it.
struct Sustainer {
  static constexpr int kWidest = 96;
  struct Window {
    int first = 0, count = 0;                // samples from the contact point towards the bridge
    double weight[kWidest] = {};
  };
  int string = -1;                           // none: it is lifted
  double polarity = 1.0;                     // -1: it feeds the harmonics that have a node between the coils
  Window sense, push;
  double gain = 0.0, noise = 0.0, low = 0.0, high = 0.0, coil = 0.0;      // of the amplifier; of the three filters
  double slow = 0.0, heard = 0.0, force = 0.0;
  std::int64_t seed = 1;
};

struct Hammer {
  int strings[3] = {-1, -1, -1};
  double mass = 1.0, speed = 0.0, force = 0.0;
  ContactLaw law;
  bool on = false;
};

/// Changing state of one string. The gestures of `live` write in it between two blocks.
struct StringState {
  double *r1[2], *l1[2], *n2[2], *n3[2];             // travelling waves, circular
  double* allpass;                                   // [section, 2 delays, 2 axes]
  double* lossHistory[2];                            // the newest at lossAt, twice in a row
  int lossAt = 0;
  double* square;                                    // squared waves of one period
  double squareSum = 0.0, smooth = 0.0;
  Stage stage = Stage::Idle;
  double extension = 0.0, contactSpeed = 0.0, fade = 0.0;
  double damper = 0.0, damperTarget = 0.0, absorb = 0.0, absorbTarget = 0.0;
  double normal[2] = {1.0, 0.0}, pullSpeed = 0.0, releaseForce = 0.0, releaseSamples = 1.0;
  ContactLaw law;
  double touchAt = 0.0, touch = 0.0, touchTarget = 0.0;
  bool resting = false;                              // not computed, its lines are empty
  int restIn = 0;                                    // samples before it rests
  bool bowed = false;
  double bowDirection[2] = {0.0, 1.0}, travel = 0.0, torsionLow = 0.0, hairHalf = 0.0;
  double *torsionBridge, *torsionNut, *temperature, *hairStretch, *share;
  int hairFrom = 0, hairTo = 0, warmFrom = 0, warmTo = 0;
};

class StringKernel {
public:
  /// ports [2 string + axis, mode]; with a keyboard, empty with one row for each place, and `carry` gives them later.
  void prepare(const StringLayout& layout, const Body& body, const Table& ports);
  void clear();
  /// Other coefficients of the body, and its places that move: [place, mode], `places` rows.
  void carry(const Body& body, const Table& ports, int places);
  /// A static force more on the body, `share` of it on each mode.
  void lean(const double* share, double force) { layout.precise ? exact_.lean(share, force) : light_.lean(share, force); }
  bool bodyStill(double speed) const { return layout.precise ? exact_.still(speed) : light_.still(speed); }

  /// bodyOut, sideOut: as the kernel gives them, `pressure_factor` turns them into Pa. coilOut [2 coil + axis]: rows of n samples.
  void run(int n, const Controls* controls, double* bodyOut, double* sideOut, Table& coilOut);

  // Prepared by the owner; may change between two blocks.
  StringLayout layout;
  std::vector<StringSet> sets;               // what each string uses now
  const double *solve = nullptr, *drive = nullptr;      // [port, port], without MovingBridge
  MovingBridge moving;
  std::vector<AxialRow> axial;
  std::vector<SidewaysRow> sideways;
  Rosin rosin;
  std::vector<Coil> coils;
  Sustainer sustainer;
  const double* sustainerLimit = nullptr;    // N, one value per sample of the next call; null: nothing

  // State
  std::vector<StringState> strings;
  std::vector<Hammer> hammers;
  std::vector<char> axialOn;
  long long position = 0;                    // samples since the start
  Diagnostics diagnostics;

private:
  struct Now {                               // what a string keeps from one step of a sample to the next
    double arriving[2][2], delay, open, struck;
    double wave[2];                          // that goes through the filters of the string
  };
  template <class T>
  void bridge(Modes<T>& body, int i, double* bodyOut, double* sideOut);
  template <class T>
  void solveMoving(Modes<T>& body);
  template <class T>
  void solveAll(Modes<T>& body);
  double axialStep(std::size_t row, double wave);
  void read(int s, int i, long long step, int at, const Controls& c, double close);
  void disperse(const int* four);
  void disperse(int s, int from);
  void arrive(int s, int i, int at, const Controls& c);
  void strike(Hammer& h, double t);
  void leave(int s, int i, int at, double t, const Controls& c, double close);
  void rub(StringState& x, const StringSet& p, double place, double rho, int at) const;
  void bow(int s, int i, int at, double t, const Controls& c, double close, bool held, double& atContact);
  void spreadHair(StringState& x, const StringSet& p, double place) const;
  void rest(StringState& x);
  void sustain(int i, int at);
  double heard(const StringState& x, const StringSet& p, int axis, int offset, int at) const;

  Buffer memory_, axialMemory_;
  std::vector<int> awake_;
  int awakeSlow_ = 0;
  std::vector<Now> now_;
  std::vector<int> axes_;                    // of each string: those of `sideways` have two
  Modes<double> exact_;                      // one of the two is used
  Modes<float> light_;
  std::vector<int> struck_;                  // hammers in flight or on their strings
  Buffer arrived_, bridgeSpeed_, portForce_;                                  // per port
  Buffer twice_, drop_, moveSpeed_, moveForce_, pushed_, along_;              // per place
  Buffer pull_, mobility_, limit_, groupForce_;
  std::vector<int> active_;
  struct Axial {
    double *history, *mirror, *square, *toBridge, *toNut;   // history: twice in a row; mirror: the same backwards
    double slow = 0.0;
    int at = 0;
  };
  std::vector<Axial> waves_;
};

}  // namespace vibestrings
