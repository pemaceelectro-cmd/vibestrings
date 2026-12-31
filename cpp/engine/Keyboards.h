// Piano and harpsichord under the fingers: every key is ready, and only what moves is computed. Port of
// python/vibestrings/live/keyboards.py.
//
// The soundboard takes most of the time: it is solved together with all the strings, at each sample. Only the places of the bridge whose
// strings move are solved. The strings that rest under their dampers still load the board, but their load is spread over its modes as
// damping, mode by mode.

#pragma once

#include <vector>

#include "InstrumentFile.h"
#include "StringKernel.h"
#include "Sway.h"
#include "Voice.h"

namespace vibestrings {

/// What piano and harpsichord have in common, as it is in the file.
struct KeyboardBank {
  explicit KeyboardBank(const InstrumentFile& file);
  struct Key {
    int number = 0, strings[3] = {-1, -1, -1}, count = 0;
    // Piano
    ContactLaw felt;
    double hammerMass = 0.0, absorption = 0.0;
    bool damped = false;
  };
  struct Jack {
    int key = 0;                             // row of `keys`
    double force = 0.0, place = 0.0, brushForce = 0.0, quillDelay = 0.0, damperDelay = 0.0, resistance = 0.0, absorption = 0.0;
  };
  bool piano = false;
  int lowest = 0;                            // MIDI note of key 1
  std::vector<Key> keys;
  std::vector<int> rowOf;                    // number of a key: its row, or -1
  std::vector<Jack> jacks;                   // harpsichord, one per string
  PluckProfile quill;
  double apart = 0.0, fall = 0.0;            // m between two choirs; m/s of a jack that falls
  StringLayout layout;
  std::vector<StringSet> strings;
  std::vector<AxialRow> axial;               // place: of the bridge
  std::vector<int> axialOf;                  // string: its row, or -1
  std::vector<SidewaysRow> sideways;         // place: of the bridge
  std::vector<double> beside;                // of each string: what the bridge feels of its motion along the board, share; 0: it has none
  double askew = 0.0;                        // rad, blow of the hammer on these strings
  std::vector<int> place;                    // of each string on the bridge
  std::vector<double> load;                  // N s/m, strings of each place
  Table ports;                               // [place, mode]
  Body body;
  double pressureFactor = 1.0;
  // Noise of the keys
  int noiseModes = 0;
  double noiseLevel = 0.0, bottomSpeed = 1.0, varied[2] = {};
  ArrayView<double> noiseFrequency, noiseDecay, fixed[3], size[3];      // the key that reaches the bottom, that comes back, and that comes to rest
  struct Blow { int kind; double after, size; };
  std::vector<Blow> back;                    // what is heard once a key is let go, s after that moment
};

/// The strings of a keyboard and their soundboard. Strings are at rest until something moves them.
class KeyboardStrings {
public:
  explicit KeyboardStrings(const KeyboardBank& bank, bool precise = false);
  void clear();
  /// Adds n samples to both channels, Pa at 1 m.
  void run(int n, double* const* out);
  bool resting(int s) const { return state(s).resting; }
  int sounding() const;
  /// Largest wave on a string over its last period, m/s.
  double level(int s) const;
  void wake(int s);
  void damp(int s, double resistance, double absorption);
  void rest(int s) { state(s).restIn = 1; }
  void strike(const int* strings, int count, const KeyboardBank::Key& key, double speed, double hardness = 1.0);
  void pluck(int s, const KeyboardBank::Jack& jack, double speed, double more = 1.0);
  /// The quill of a string passes back over it.
  void brush(int s, const KeyboardBank::Jack& jack);
  bool touched(int s) const { return kernel_.hammers[static_cast<std::size_t>(s)].on || state(s).stage != Stage::Idle; }
  bool stopping(int s) const { return state(s).restIn > 0; }
  const Diagnostics& diagnostics() const { return kernel_.diagnostics; }

private:
  StringState& state(int s) { return kernel_.strings[static_cast<std::size_t>(s)]; }
  const StringState& state(int s) const { return kernel_.strings[static_cast<std::size_t>(s)]; }
  double rate(int s) const { return s < bank_.layout.fast ? bank_.layout.fs : 2.0 * bank_.layout.fs; }
  void refresh();
  void invert(int n);

  const KeyboardBank& bank_;
  StringKernel kernel_;
  std::vector<char> seen_, now_;
  std::vector<int> index_;                   // of each place among those that move, or -1
  Buffer total_, den_, num_, stiff_, half_, cv_, cq_, cf_, body_, side_;
  Table ports_;                              // [place, mode], of the places that move
  Table weighted_, work_;
  Body loaded_;                              // the soundboard with the strings at rest that load it
  bool fresh_ = true;
};

/// Noise of the keys: wooden modes that all the blows set in motion.
/** Noise of the keys: one bank of modes that all the blows set in motion.
    A blow is full for 0.42 s, then fades along half a cosine and is over at 0.7 s, as in the Python engine. Half a cosine is the sum of three
    modes: half of the blow as it was, and two quarters a little higher and a little lower. Two more banks are enough, however many blows ring. */
class KeyNoise {
public:
  explicit KeyNoise(const KeyboardBank& bank, std::uint64_t seed = 0);
  void clear();
  void blow(int kind, int row, double size);
  void run(int n, double* const* out);

private:
  const KeyboardBank& bank_;
  static constexpr int kBlows = 256;         // that ring together: over 100 notes per second
  void put(int stage, long long blow);
  std::size_t modes_;
  Buffer turnRe_, turnIm_, re_[2], im_[2];   // the bank, then the two beside it
  Buffer thenRe_[2], thenIm_[2];             // what a mode has become when its blow starts to fade, and when it is over
  int when_[2];                              // samples after a blow
  Buffer start_;                             // [blow, microphone, mode], in a ring
  std::vector<long long> at_;                // sample of each blow
  long long now_ = 0, blows_ = 0, full_ = 0, fading_ = 0;      // blows given; first one still full; first one still heard
  Random random_;
};

class Keyboard final : public Voice {
public:
  /// seed: of its chances, those of the noise of the keys and of the round robin.
  Keyboard(const KeyboardBank& bank, Schedule& schedule, bool precise = false, std::uint64_t seed = 0);
  void noteOn(int note, int velocity) override;
  void noteOff(int note) override;
  void control(Control what, double value) override;
  void panic() override;
  void remind(const Reminder& what) override;
  void clear() override;
  void run(int n, double* const* out) override;
  int sounding() const override { return strings_.sounding(); }
  Diagnostics diagnostics() const override { return strings_.diagnostics(); }
  void busy(double load) override;

private:
  enum { Noise, Brush, Fall, Quill };
  const KeyboardBank::Key& key(int row) const { return bank_.keys[static_cast<std::size_t>(row)]; }
  int rowOf(int note) const;
  void quill(int s, double speed);
  double about(double spread) { return variation_ > 0.0 ? std::exp(variation_ * spread * chance_.mild()) : 1.0; }
  bool down(int row) const { return held_[static_cast<std::size_t>(row)] != 0; }
  void lay(int row, bool forced);
  void apply(int s, int row, bool quill);
  void fall(int row);
  void sustain(bool on);
  void sostenuto(bool on);
  void listen();

  const KeyboardBank& bank_;
  KeyboardStrings strings_;
  KeyNoise noise_;
  Random chance_;                            // for the round robin
  std::vector<int> held_;                    // number of the press, 0: up
  std::vector<char> kept_, waiting_;         // by the sostenuto pedal; harpsichord: keys up, held by the pedal
  int press_ = 0, most_, limit_, look_ = 0, wait_ = 0;
  bool sustain_ = false, sostenuto_ = false, soft_ = false;
  struct Level { double level; int row, strings; };
  std::vector<Level> levels_;
};

}  // namespace vibestrings
