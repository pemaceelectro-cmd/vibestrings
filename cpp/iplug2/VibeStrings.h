// The plug-in: an exported instrument (.vsinst) played by the host. The sound is made in cpp/engine, the threads are held apart in
// cpp/adapters/Player.h; here are only the parameters, the saved state and the window.

#pragma once

#include <memory>
#include <mutex>
#include <string>
#include <vector>

#include "IPlug_include_in_plug_hdr.h"
#include "Player.h"
#if IPLUG_EDITOR
#include "Controls.h"
#endif

const int kNumPresets = 1;

/// Saved in the sessions by their number: new ones go before kNumParams, and none is ever moved or removed.
/// They have the numbers of vibestrings::Setting, for the MIDI controllers.
enum Parameters {
  kVolume = 0,
  kArticulation,
  kDynamics,
  kVibrato,
  kVibratoRate,
  kBowPlace,
  kTone,
  kKnob,             // volume knob of an electric instrument, before the cable
  kPickups,          // position of the switch
  kLevel1,           // of each pickup, for the instruments that have a volume for each
  kLevel2,
  kLevel3,
  kLevel4,
  kBendRange,
  kHall,
  kRoomLevel,
  kArray,
  kArrayBack,
  kArrayHeight,
  kSeatAngle,
  kSeatDistance,
  kPlayers,
  kDifferences,
  kTogether,
  kSustainer,
  kVariation,
  kMute,
  kPerson,           // seed of the player; 0: nobody in particular
  kNumParams
};
static_assert(kNumParams == vibestrings::kSettings && kBendRange == static_cast<int>(vibestrings::Setting::BendRange) &&
              kPerson == static_cast<int>(vibestrings::Setting::Person));

enum ControlTags { kTagKeyboard = 0 };

using namespace iplug;
using namespace igraphics;

class VibeStrings final : public iplug::Plugin
#if IPLUG_EDITOR
    , private controls::Controllers
#endif
{
public:
  explicit VibeStrings(const InstanceInfo& info);

  void OnParamChange(int index) override;
  void OnIdle() override;
  /// The whole instrument is in the state: a session opens on a computer that does not have the file.
  bool SerializeState(IByteChunk& chunk) const override;
  int UnserializeState(const IByteChunk& chunk, int start) override;

#if IPLUG_DSP
  void ProcessBlock(sample** inputs, sample** outputs, int frames) override;
  void ProcessMidiMsg(const IMidiMsg& message) override;
  void OnReset() override;
#endif

private:
  /// False if the file cannot be played; the instrument stays then, and message_ says why.
  bool Open(const std::string& path);
  bool Take(std::shared_ptr<vibestrings::InstrumentFile> file, const std::string& path);
  /// The knobs as the file has them, where the ones of the last instrument mean nothing.
  void Settle(const vibestrings::Instrument& now, bool sameFamily);
  void Set(int index, double value);
  double Heard(int index) const;
  /// Seed of a player that nobody has met.
  static int Someone();
#if IPLUG_EDITOR
  void Layout(IGraphics* graphics);
  void Arrange();
  controls::Plan::Shown Look() const;
  void Move(controls::Plan::Part part, double right, double back);
  void Step(int by);
  // The MIDI controllers, for the menus of the right click.
  int Chosen(int param) const override;
  int Usual(int param) const override;
  void Choose(int param, int controller) override;
  bool Learning(int param) const override;
  void Learn(int param, bool yes) override;
  std::vector<std::string> Neighbours() const;                       // the instruments of the same folder
#endif

  vibestrings::Player player_;
  mutable std::mutex state_;                                         // path_ and message_: hosts save from other threads
  std::string path_, message_;
  std::shared_ptr<const vibestrings::Instrument> arranged_;          // instrument that the window shows
  std::vector<double> left_, right_;
#if IPLUG_EDITOR
  std::vector<std::pair<IControl*, int>> knobs_;                     // and their parameters
  IControl *articulations_ = nullptr, *pickups_ = nullptr, *sustainer_ = nullptr, *mute_ = nullptr;
  std::vector<std::pair<IControl*, int>> around_;                    // the knobs of the players and of the room
  IRECT row_, second_;
  bool room_ = false;                                                // the window shows a room
#endif
};
