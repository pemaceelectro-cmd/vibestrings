// A guitar, a bass, or the pizzicato of the violin family under the keys. Port of LivePlucked, python/vibestrings/live/strings.py.

#pragma once

#include <memory>
#include <vector>

#include "Electrics.h"
#include "Hand.h"
#include "Strings.h"
#include "Sway.h"
#include "Voice.h"

namespace vibestrings {

/// How the instrument is plucked.
struct PluckStyle {
  explicit PluckStyle(const InstrumentFile& file);
  std::vector<double> force;                 // N, per string, for an ordinary note at velocity 100
  std::vector<PluckProfile> profile;
  double place = 0.0, angle = 0.0, damping = 0.0;
  bool fretted = false;
  Neck neck;
};

class Plucked final : public Voice {
public:
  /// circuit: of an electric instrument; none: the pressure is heard.
  Plucked(const PluckStyle& style, std::unique_ptr<PluckedStrings> strings, bool slapped, const Circuit* circuit, Schedule& schedule,
          std::uint64_t seed = 0);
  void noteOn(int note, int velocity) override;
  void noteOff(int note) override;
  void bend(double semitones) override { wheel_ = 100.0 * semitones; }
  void control(Control what, double value) override;
  void articulate(Articulation what) override { articulation_ = what; }
  void device(Device what) override;
  void panic() override;
  void remind(const Reminder& what) override;
  void clear() override;
  void run(int n, double* const* out) override;
  int sounding() const override { return strings_->sounding(); }
  Diagnostics diagnostics() const override { return strings_->diagnostics(); }
  bool silent() const { return strings_->silent(); }
  Electronics* electronics() { return electric_ ? &electronics_ : nullptr; }
  int stringOf(int note) { const auto* k = where_.find(note); return k ? k->string : -1; }      // for the display and the tests

private:
  enum { Lift, Mute, Slide, SlideBack };
  struct Found { int string, pitch, partial; };
  void strike(int s, int stop, int velocity, Articulation kind, int partial = 0);
  int makeRoom(int note);
  Found harmonic(int note) const;
  int slur(int note) const;
  void legato(int s, int note);
  void free(int s);
  void unTouch(int s);
  void hold(int note, int velocity);
  void release(int note);
  void lift();
  double push(double time) const;

  const PluckStyle& style_;
  std::unique_ptr<PluckedStrings> strings_;
  Hand hand_;
  KeyList where_;
  bool slapped_, electric_, pedal_ = false, waiting_[kMostStrings] = {}, touched_[kMostStrings] = {};
  Articulation articulation_ = Articulation::Normal;
  double wheel_ = 0.0, depth_ = 0.0, faster_ = 1.0, struck_[kMostStrings] = {};
  Device device_ = Device::Off;
  int driven_ = -1;                          // string under the sustainer, or -1
  double drive_ = 0.0, pull_ = 0.0, ease_ = 1.0, held_ = 0.0, lifted_ = 0.0;     // N; N, the pluck that it should equal; how near it is held; when the device came, and when it leaves
  int turn_[kMostStrings] = {}, velocity_[kMostStrings] = {}, count_;
  std::vector<Sway> sways_;
  Random chance_;                            // for the round robin
  Electronics electronics_;
  Table emf_;
};

}  // namespace vibestrings
