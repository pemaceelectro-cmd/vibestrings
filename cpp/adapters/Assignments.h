// Which MIDI controller moves which setting of the plug-in, when the player chose one instead of the usual one of Midi.h.

#pragma once

#include <array>
#include <atomic>

#include "Engine.h"
#include "Midi.h"
#include "Section.h"
#include "Placement.h"

namespace vibestrings {

/// What a controller can move. Saved in the sessions by their number, which is also that of the parameter of the plug-in: add at the end only.
enum class Setting { Volume, Articulation, Dynamics, Vibrato, VibratoRate, BowPlace, Tone, Knob, Switch, Level1, Level2, Level3, Level4, BendRange,
                     Hall, RoomLevel, Array, ArrayBack, ArrayHeight, SeatAngle, SeatDistance, Players, Differences, Together, Sustainer, Variation, Mute, Person, Count };
constexpr int kSettings = static_cast<int>(Setting::Count);

/// The settings from Hall on are plain numbers that the audio thread or the main one looks at: where they go, and where they start.
struct Range {
  double low, high, usual;
  bool whole;                                          // a choice in a list, or a count
};
constexpr int kFirstNumber = static_cast<int>(Setting::Hall), kNumbers = kSettings - kFirstNumber;
constexpr int kPersons = 9999;
constexpr double kNoRoom = -40.0;                      // dB, level of the room: silence
inline constexpr Range kRanges[kNumbers] = {
    {0, static_cast<double>(static_cast<int>(vibestrings::Hall::Count) - 1), 0, true},      // Hall
    {kNoRoom, 12, 0, false},                                                                // RoomLevel, dB around the balance of the room
    {0, static_cast<double>(static_cast<int>(vibestrings::Array::Count) - 1), 2, true},     // Array
    {-3, 20, 3, false},                                                                     // ArrayBack, m behind the conductor
    {0.5, 12, 3, false},                                                                    // ArrayHeight, m
    {-90, 90, 0, false},                                                                    // SeatAngle, degrees
    {1, 10, 3, false},                                                                      // SeatDistance, m from the conductor
    {1, Section::kMost, 1, true},                                                           // Players
    {0, Section::kMostAmount, 1, false},                                                    // Differences: how human the players are
    {0, 1, 0.5, false},                                                                     // Together
    {0, 2, 0, true},                                                                        // Sustainer: off, on the note, on its harmonic
    {0, 1, 0.5, false},                                                                     // Variation: the round robin
    {0, 1, 0, true},                                                                        // Mute, on the bridge
    {0, kPersons, 0, true}};                                                                // Person: the seed of the player; 0: nobody in particular
inline const Range& rangeOf(Setting x) { return kRanges[static_cast<int>(x) - kFirstNumber]; }

/// True if the setting is a control of the strings, and which.
inline bool controlOf(Setting x, Control& what) {
  switch (x) {
    case Setting::Dynamics: what = Control::Dynamics; return true;
    case Setting::Vibrato: what = Control::Vibrato; return true;
    case Setting::VibratoRate: what = Control::VibratoRate; return true;
    case Setting::BowPlace: what = Control::BowPlace; return true;
    default: return false;
  }
}

/// False for a setting that changes nothing in this instrument: the window hides it, and its controller keeps its usual meaning.
inline bool has(const Instrument& instrument, Setting x) {
  Control what;
  if (controlOf(x, what)) return instrument.has(what);
  switch (x) {
    case Setting::Volume:
    case Setting::Variation:
    case Setting::Person:
    case Setting::Hall:
    case Setting::RoomLevel:
    case Setting::Array:
    case Setting::ArrayBack:
    case Setting::ArrayHeight:
    case Setting::SeatAngle:
    case Setting::SeatDistance: return true;
    case Setting::Players:
    case Setting::Differences:
    case Setting::Together: return instrument.bowed();
    case Setting::Sustainer: return instrument.sustained();
    case Setting::Mute: return instrument.mutes();
    case Setting::Articulation: return instrument.articulations.size() > 1;
    case Setting::Switch: return instrument.positions.size() > 1;
    case Setting::Tone:
    case Setting::Knob: return instrument.electric;
    case Setting::BendRange: return !instrument.keyboard();
    default: return instrument.electric && instrument.circuit.blendPot > 0.0 && static_cast<int>(x) - static_cast<int>(Setting::Level1) < instrument.circuit.pickups;
  }
}

/// The controller that moves the setting if none was chosen; -1: none.
inline int usualController(const MidiMap& map, Setting x) {
  if (x == Setting::Volume) return MidiMap::kVolume;
  Control wanted, what;
  if (!controlOf(x, wanted)) return -1;
  for (int k = 0; k < MidiMap::kSoundOff; ++k)
    if (map.controlOf(k, what) && what == wanted) return k;
  return -1;
}

/// Read and changed from any thread, without waiting. One controller can move several settings.
class Assignments {
public:
  static constexpr int kUsual = -1, kNobody = -1;

  Assignments() { clear(); }

  /// From 120 on, the controllers are messages for the whole channel.
  static bool valid(int controller) { return controller >= 0 && controller < MidiMap::kSoundOff; }
  int of(Setting x) const { return controllers_[index(x)].load(); }
  void assign(Setting x, int controller) { controllers_[index(x)].store(valid(controller) ? controller : kUsual); }
  void clear() {
    for (auto& x : controllers_) x.store(kUsual);
    learning_.store(kNobody);
  }

  /// The next controller that moves is for this setting.
  void learn(Setting x) { learning_.store(static_cast<int>(x)); }
  void cancel() { learning_.store(kNobody); }
  /// The setting that waits for a controller, by its number, or kNobody.
  int learning() const { return learning_.load(); }

  /// Audio thread, for each message that arrives.
  void hear(int status, int first) {
    int who = learning_.load();
    if (who == kNobody || (status & 0xF0) != 0xB0 || !learnable(first)) return;
    if (learning_.compare_exchange_strong(who, kNobody)) controllers_[static_cast<std::size_t>(who)].store(first);
  }

private:
  static std::size_t index(Setting x) { return static_cast<std::size_t>(x); }
  /// Not those that keyboards send by themselves with others: banks, data entry and the numbers of registered parameters. They can be typed.
  static bool learnable(int controller) {
    return valid(controller) && controller != 0 && controller != 32 && controller != 6 && controller != 38 && !(controller >= 96 && controller <= 101);
  }
  std::array<std::atomic<int>, static_cast<std::size_t>(kSettings)> controllers_;
  std::atomic<int> learning_{kNobody};
};

}  // namespace vibestrings
