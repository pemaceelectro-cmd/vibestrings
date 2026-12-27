// Which MIDI controller moves which setting of the plug-in, when the player chose one instead of the usual one of Midi.h.

#pragma once

#include <array>
#include <atomic>

#include "Engine.h"
#include "Midi.h"

namespace vibestrings {

/// What a controller can move. Saved in the sessions by their number, which is also that of the parameter of the plug-in: add at the end only.
enum class Setting { Volume, Articulation, Dynamics, Vibrato, VibratoRate, BowPlace, Tone, Knob, Switch, Level1, Level2, Level3, Level4, BendRange, Count };
constexpr int kSettings = static_cast<int>(Setting::Count);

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
    case Setting::Volume: return true;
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
