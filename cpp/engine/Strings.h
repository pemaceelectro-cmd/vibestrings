// The strings of an instrument while they are played: what the hands of `Plucked` and `Bowed` act on. Every call takes effect at the next
// sample computed. Ports of python/vibestrings/live/bank.py and boards.py.

#pragma once

#include <memory>
#include <vector>

#include "BoardKernel.h"
#include "Electrics.h"
#include "Helper.h"
#include "InstrumentFile.h"
#include "StringKernel.h"

namespace vibestrings {

inline constexpr int kMostStrings = 8;       // of an instrument with a neck
inline constexpr double kLandingTime = 0.008;      // s, a finger that lands or leaves

/// A value of a table [string, stop], between two stops too.
double between(const ArrayView<double>& table, int string, double stop);

/// Coefficients of every stop of every string, as they are in the file under a prefix.
struct StringBank {
  /// bodies: before the name of the body in the file, for the one with a mute.
  StringBank(const InstrumentFile& file, const std::string& prefix, const std::string& bodies = "");
  int setOf(int string, double stop) const;
  /// Cents that put a stop in tune by ear.
  double offset(int string, double stop) const;
  /// Samples to add to the delay of a string, for cents above the open one.
  double delay(int string, int set, double cents) const;
  /// Samples from the contact point to a place in m from the bridge.
  double place(int string, int set, double metres) const;

  int strings = 0, sets = 0, step = 4;
  std::vector<int> first, reach;
  std::vector<double> openLength;
  double tuning[kMostStrings] = {};          // cents, of a musician whose strings are not quite in tune
  double bowWidth = 0.0, pressureFactor = 1.0;
  StringLayout layout;
  Body body;
  Table ports;
  const double *solve = nullptr, *drive = nullptr;
  Rosin rosin;
  const StringSet& set(int k, int s) const { return coefficients_[static_cast<std::size_t>(k * strings + s)]; }
  double spacing(int s, int k) const { return spacing_[static_cast<std::size_t>(k * strings + s)]; }      // m per sample
  double hairHalf(int s) const;                                     // half the width of the hair, in samples
  std::vector<int> coilString, coilPickup;
  Coil coil(int k, std::size_t row) const;
  FluxLaw law(int k, std::size_t row) const;

private:
  std::vector<StringSet> coefficients_;
  std::vector<double> spacing_, speed_;
  ArrayView<double> cents_, bendCents_, bendDelay_, readWeight_, readLaw_;
  ArrayView<std::int64_t> bendFirst_, bendCount_, readFirst_;
};

/// The calls that a plucked instrument needs, whatever computes its strings.
class PluckedStrings {
public:
  virtual ~PluckedStrings() = default;
  virtual void clear() = 0;
  virtual double fs() const = 0;
  virtual int reach(int s) const = 0;
  virtual double length(int s, double semitones) const = 0;         // m, of the string stopped there
  virtual bool canTouch(int s, double semitones, int partial, double nearest) const = 0;
  /// The finger goes to a stop. The string keeps its vibration.
  virtual void stop(int s, double semitones, double seconds = kLandingTime) = 0;
  /// The same on a string about to be plucked: at once.
  virtual void jump(int s, double semitones) = 0;
  /// The stopped end is moved by so many metres. lifted: height it falls from.
  virtual void pushEnd(int s, double seconds, double across, double along, double lifted) = 0;
  virtual void pluck(int s, double force, double angle, const PluckProfile& profile) = 0;
  /// Moves the next plucks, m from the usual place. Only for the strings computed point by point: the lines of the others are cut there.
  virtual void shift(double) {}
  virtual void slap(int, double) {}
  virtual void damp(int s, double resistance) = 0;
  /// The electromagnetic sustainer comes over a string; false if this one is too short for it. Its force is `drive`, for the next call of `run`.
  virtual bool sustain(int, bool) { return false; }
  virtual void unsustain() {}
  /// How much a string moves: N, the pull of a finger that would give waves of this size.
  virtual double motion(int) const { return 0.0; }
  /// Light finger, m from the bridge; false if this string has no room for it there.
  virtual bool touch(int s, double place, double resistance) = 0;
  virtual bool silent() const = 0;
  virtual int sounding() const = 0;
  /// Adds n samples: pressure, or voltages of the pickups.
  virtual void run(int n, double* pressure, Table& emf) = 0;
  virtual const Diagnostics& diagnostics() const = 0;

  double stopAt[kMostStrings] = {};          // semitones, where each finger is
  double sway[kMostStrings] = {};            // cents of vibrato and pitch wheel, at the end of the next block
  double drive[kLongest] = {};               // N, largest force of the sustainer

protected:
  struct Push {
    int string, left;
    double across, along;
  };
  double target_[kMostStrings] = {}, pitch_[kMostStrings] = {}, pace_[kMostStrings] = {}, swayed_[kMostStrings] = {};
  std::vector<Push> pushes_;
};

/// Place (m from the bridge) of a node of `partial` on a string of this length, as far as possible but beyond `nearest`; 0: none.
double node(double length, int partial, double nearest);

/// A string leaves the finger, pick or quill that had already pulled it, `share` of its length from the bridge: a player starts to pull
/// 20 to 80 ms before the note, a key cannot. port: share of each mode under the string, per axis.
void release(StringKernel& kernel, int s, const double* const port[2], double force, double angle, const PluckProfile& profile,
             double speed, double share);

/// Strings on a body, all computed together.
class WaveStrings final : public PluckedStrings {
public:
  /// bank must live as long as this.
  explicit WaveStrings(const StringBank& bank, bool precise = false);
  void clear() override;
  double fs() const override { return bank_.layout.fs; }
  int reach(int s) const override { return bank_.reach[static_cast<std::size_t>(s)]; }
  double length(int s, double semitones) const override;
  bool canTouch(int s, double semitones, int partial, double nearest) const override;
  void stop(int s, double semitones, double seconds = kLandingTime) override;
  void jump(int s, double semitones) override;
  /// The finger of a slur: the pitch leaves gently and arrives gently.
  void slide(int s, double semitones, double seconds);
  void pushEnd(int s, double seconds, double across, double along, double lifted) override;
  void pluck(int s, double force, double angle, const PluckProfile& profile) override;
  void damp(int s, double resistance) override { state(s).damperTarget = resistance; }
  bool touch(int s, double place, double resistance) override;
  bool sustain(int s, bool harmonic) override;
  void unsustain() override { kernel_.sustainer.string = -1; }
  double motion(int s) const override;
  bool silent() const override;
  int sounding() const override;
  void run(int n, double* pressure, Table& emf) override;
  const Diagnostics& diagnostics() const override { return kernel_.diagnostics; }

  void bow(int s, double angle = 0.5 * kPi);          // the string can be bowed from now on
  /// Another part of the hair is under the string: two bows never scrape alike.
  void startHair(int s, double metres) { state(s).travel = metres; }
  bool quiet(int s) const { return state(s).squareSum < 1e-6 && state(s).stage == Stage::Idle; }
  double place(int s, double metres) const { return bank_.place(s, used_[s], metres); }
  double impedance(int s) const { return bank_.set(used_[s], s).impedance; }
  void settleHair();                                  // back to the usual place of the bow
  /// Of the bow for the next block, [string] rows of n samples; `placed`: the place of this string is given too.
  Table bowSpeed, bowForce, bowPlace;
  bool placed[kMostStrings] = {}, pressed = false;

private:
  StringState& state(int s) { return kernel_.strings[static_cast<std::size_t>(s)]; }
  const StringState& state(int s) const { return kernel_.strings[static_cast<std::size_t>(s)]; }
  void use(int s, int set);
  void change(int s, int set);
  void bends(int s, int n);
  bool placeSustainer(int s);

  const StringBank& bank_;
  StringKernel kernel_;
  int used_[kMostStrings] = {};
  double slid_[kMostStrings] = {}, slides_[kMostStrings] = {}, slideFrom_[kMostStrings] = {};     // samples done and in all (0: no slide); cents at its start
  bool hairMoved_ = false;
  std::vector<Controls> controls_;
  Table bend_, end_, coilOut_;
  std::vector<double> body_, spare_;
  std::vector<FluxLaw> laws_;
  std::vector<double> displacement_;
};

/// Bass strings above their fingerboard, each computed alone.
struct BoardBank {
  explicit BoardBank(const InstrumentFile& file);
  int setOf(double stop) const { return stop < 0.5 ? 0 : 1 + static_cast<int>((stop - 0.5) / step); }
  /// Cents that put a stop in tune by ear.
  double offset(int string, double stop) const { return cents ? between(cents, string, stop) : 0.0; }
  ArrayView<double> cents;                   // [string, stop]; none in older files
  int step = 4;
  double fs = 0.0, pluckPlace = 0.0;
  std::vector<BoardString> strings;
  std::vector<int> reach;
  std::vector<std::vector<int>> pickup;
  std::vector<std::vector<FluxLaw>> law;
  bool thumb = false;                        // slap: the thumb on the lower half of the strings, a finger on the others
};

class BoardStrings final : public PluckedStrings {
public:
  explicit BoardStrings(const BoardBank& bank, int threads = 2);
  void clear() override;
  double fs() const override { return bank_.fs; }
  int reach(int s) const override { return bank_.reach[static_cast<std::size_t>(s)]; }
  double length(int s, double semitones) const override;
  bool canTouch(int, double, int, double) const override { return true; }
  void stop(int s, double semitones, double seconds = kLandingTime) override;
  void jump(int s, double semitones) override;
  void pushEnd(int s, double seconds, double across, double along, double lifted) override;
  void pluck(int s, double force, double angle, const PluckProfile& profile) override { pull(s, force, angle, profile, bank_.pluckPlace + shift_); }
  void shift(double metres) override { shift_ = metres; }
  void slap(int s, double force) override;
  void damp(int s, double resistance) override { one(s).kernel.handTarget = resistance; }
  bool touch(int s, double place, double resistance) override;
  bool silent() const override { return sounding() == 0; }
  int sounding() const override;
  void run(int n, double* pressure, Table& emf) override;
  const Diagnostics& diagnostics() const override;

private:
  struct One {
    BoardKernel kernel;
    bool awake = false;
    double place = 0.0, touchPlace = 0.0, end[2] = {};
    std::vector<double> displacement;
    // For one call of `run`: what the string is given, and its speed at the coils.
    Table out, ends;
    std::vector<double> length;
    std::unique_ptr<bool[]> stopped;
  };
  One& one(int s) { return strings_[static_cast<std::size_t>(s)]; }
  const One& one(int s) const { return strings_[static_cast<std::size_t>(s)]; }
  void pull(int s, double force, double angle, const PluckProfile& profile, double place);
  void lead(int s, int n);
  void move(int s, int n);
  void listen(int s, int n, Table& emf);

  const BoardBank& bank_;
  double shift_ = 0.0;
  std::vector<One> strings_;
  std::unique_ptr<Helper> helper_;                     // none on a computer with one core
  mutable Diagnostics diagnostics_;
};

}  // namespace vibestrings
