// A room around the instruments, and the microphones that hear them. Port of python/vibestrings/acoustics: room_reverb.py,
// reverb_kernel.py, microphone.py, scene.py and band_filter.py. The same taps and the same order: the sound is that of Python, sample by sample.
//
//     source k --+--> direct sound ------------------------------> microphones
//                +--> 24 image sources --> 7 reflection filters -> microphones
//                +--> sum --+--> early diffuse field --(+)--> all-pass, coherence --> microphones
//                           +--> delay, colour, all-pass --> feedback delay network --^
//
// Coordinates in metres: x from left to right as heard by a listener who faces the stage, y from the stage wall to the back wall, z up. The
// origin is a corner on the floor.

#pragma once

#include <array>
#include <vector>

#include "Numeric.h"

namespace vibestrings {

using Point = std::array<double, 3>;

enum class Material { GypsumBoard, Plaster, FurnishedFloor, AudienceAndStage, HallWalls, SeatedAudience, RoughStone, WoodPanelling, WoodenPews };

/// A rectangular room: size, materials, share of the energy scattered at each reflection.
struct Space {
  double width = 12.3, length = 22.9, height = 10.2;
  Material walls = Material::GypsumBoard, ceiling = Material::Plaster, floor = Material::AudienceAndStage;
  double scattering = 0.2, temperature = 20.0, humidity = 50.0;
  Point size() const { return {width, length, height}; }
  double volume() const { return width * length * height; }
};

/// First order: 1 omni, 0.5 cardioid, 0 figure-8. mix: signed gains to the left and right outputs.
struct Microphone {
  Point position{}, axis{};
  double pattern = 0.5, mix[2] = {1.0, 0.0};
};

/// The usual stereo arrays, in the order of the menu.
enum class Array { AB, XY, ORTF, NOS, Blumlein, DeccaTree, MidSide, Count };
/// The microphones of an array of the usual shape that faces the stage, centred on `centre`.
std::vector<Microphone> microphones(Array kind, const Point& centre);

/// Seven biquads fitted to a gain in dB at 125 Hz to 8 kHz. Rows: b0, b1, b2, a1, a2.
constexpr int kBands = 7;
using BandGains = std::array<double, kBands>;
using BandFilter = std::array<std::array<double, 5>, kBands>;
BandFilter fitBands(const BandGains& decibels, double fs, bool insideLoop = false);

class Room {
public:
  static constexpr int kMostSources = 16;
  /// The lowest rate at which the bands of the filters exist.
  static constexpr double kLowestRate = 33000.0;

  /// To be made where one may wait. Throws if a position is outside the room, or the rate too low.
  /// sooner: seconds taken off the way of every sound, as long as nothing would come before it is played.
  Room(const Space& space, std::vector<Point> sources, std::vector<Microphone> microphones, double fs, double sooner = 0.0);
  void clear();
  /// Adds n samples to both outputs. sources: pressures at 1 m. The reflections and the reverberation go from `from` to `to`, 1 for the
  /// balance of the room; the direct sound does not change.
  void process(const double* const* sources, double* const* out, int n, double from = 1.0, double to = 1.0);

  int sources() const { return static_cast<int>(positions_.size()); }
  /// Seconds until the sound has fallen by 60 dB, at the frequency where it takes longest.
  double longestDecay() const { return longest_; }
  /// Power gain from a source at `place` to both outputs together, reflections and reverberation included, around 500 Hz.
  double power(const Point& place) const;

private:
  static constexpr int kChunk = 64, kImages = 24, kClasses = 7, kTaps = 6, kLines = 16;
  struct Path {
    int whole = 0;
    double taps[kTaps] = {};
  };
  struct Biquads {
    BandFilter coef{};
    double state[kBands][2] = {};
    void run(double* x, int n);
  };
  struct AllPass {
    std::vector<double> line;
    int delay = 0;
    void run(double* x, int n, long long at, double gain);
  };

  Path path(const Point& from, const Microphone& to, double gain) const;
  BandFilter colour(double seconds) const;
  void preparePaths();
  void prepareNetwork();
  void prepareField();
  void prepareCoherence();
  void advance(double seconds);
  void chunk(const double* const* sources, double* const* out, int n, double wet, double step);
  void network(double* left, double* right, int n);

  Space space_;
  std::vector<Point> positions_;
  std::vector<Microphone> microphones_;
  double fs_, speed_, freePath_, middle_ = 1.0, longest_ = 1.0;
  std::array<BandGains, 3> absorption_{};                  // walls, ceiling, floor
  BandGains decay_{};

  // Prepared, then read only
  std::vector<Path> direct_, images_;                      // [source, microphone], [source, microphone, image]
  std::vector<int> classOf_;                               // [source, image]
  double mixing_ = 0.0, fieldStart_ = 0.0, fieldEnergy_ = 0.0, lateGain_ = 0.0;
  int lateDelay_ = 0;
  struct Tap {
    int delay;
    double gain;
  };
  std::vector<Tap> field_[2];
  std::array<int, kLines> lengths_{};
  Buffer loop_;                                            // [section, coefficient, line]
  double turnStep_[kLines / 2] = {};
  double low_[2][2] = {}, high_[2][2] = {}, crossover_ = 0.0;

  // What sounds
  long long at_ = 0;
  Table heard_, lines_, fieldLine_, lateLine_, network_, classes_, scratch_;
  Biquads reflected_[2][kClasses], fieldFilter_, lateFilter_;
  AllPass in_[2][4], out_[2][2];
  Buffer loopState_;                                       // [section, 2, line]
  double cross_[2] = {}, cos_[kLines / 2] = {}, sin_[kLines / 2] = {};
};

}  // namespace vibestrings
