#include "VibeStrings.h"

#include <algorithm>
#include <cmath>
#include <filesystem>
#include <random>
#include <utility>

#include "IPlug_include_in_plug_src.h"

#if IPLUG_EDITOR
#include "IControls.h"
#include "Theme.h"
#endif

namespace vs = vibestrings;
namespace fs = std::filesystem;

namespace {

constexpr int kStateVersion = 3;                       // 2: the MIDI controllers; 3: the window is higher, for the players and the room
constexpr const char* kSuffix = "vsinst";
constexpr double kVelocity = -1.0;                     // value of the dynamics knob, in %, where the level follows the velocity

/// Parameters that MIDI and the strings know as controls.
constexpr std::pair<int, vs::Control> kMoved[] = {
    {kDynamics, vs::Control::Dynamics}, {kVibrato, vs::Control::Vibrato}, {kVibratoRate, vs::Control::VibratoRate}, {kBowPlace, vs::Control::BowPlace}};

/// Between the units of the parameters and those of the player.
double unit(int index) { return index == kDifferences || index == kTogether || index == kVariation ? 0.01 : 1.0; }

double fraction(double percent) { return percent < 0.0 ? -1.0 : 0.01 * percent; }

std::string capital(std::string x) {
  if (!x.empty() && x[0] >= 'a' && x[0] <= 'z') x[0] = static_cast<char>(x[0] - 'a' + 'A');
  return x;
}

/// Where the installer (installer/VibeStrings.iss) put the instruments, or nothing. An installation for the user alone comes first.
fs::path Installed() {
#ifdef OS_WIN
  for (HKEY root : {HKEY_CURRENT_USER, HKEY_LOCAL_MACHINE}) {
    wchar_t folder[1024];
    DWORD bytes = sizeof(folder);
    if (RegGetValueW(root, L"Software\\VibeStrings", L"InstrumentsDir", RRF_RT_REG_SZ, nullptr, folder, &bytes) != ERROR_SUCCESS) continue;
    std::error_code problem;
    if (fs::is_directory(folder, problem)) return folder;
  }
#endif
  return {};
}

/// The folder of the instrument that plays. Without one, or if the folder is gone (a session of another computer), that of the installer.
fs::path Folder(const std::string& instrument) {
  std::error_code problem;
  const auto own = fs::u8path(instrument).parent_path();
  return !own.empty() && fs::is_directory(own, problem) ? own : Installed();
}

}  // namespace

VibeStrings::VibeStrings(const InstanceInfo& info) : iplug::Plugin(info, MakeConfig(kNumParams, kNumPresets)) {
  GetParam(kVolume)->InitDouble("Volume", 0.0, vs::Player::kLowest, vs::Player::kHighest, 0.1, "dB");
  GetParam(kArticulation)
      ->InitEnum("Articulation", 0, {"Normal", "Palm mute", "Harmonic", "Legato", "Arco legato", "Pizzicato", "Spiccato", "Tremolo", "Sul ponticello", "Sul tasto", "Arco sustain"});
  GetParam(kDynamics)->InitDouble("Dynamics", kVelocity, kVelocity, 100.0, 1.0, "%");
  GetParam(kDynamics)->SetDisplayText(kVelocity, "velocity");
  GetParam(kVibrato)->InitDouble("Vibrato", 0.0, 0.0, 100.0, 1.0, "%");
  GetParam(kVibratoRate)->InitDouble("Vibrato rate", 50.0, 0.0, 100.0, 1.0, "%");
  GetParam(kBowPlace)->InitDouble("Bow place", 50.0, 0.0, 100.0, 1.0, "%");
  GetParam(kTone)->InitDouble("Tone", 100.0, 0.0, 100.0, 1.0, "%");
  GetParam(kKnob)->InitDouble("Volume knob", 100.0, 0.0, 100.0, 1.0, "%");
  GetParam(kPickups)->InitInt("Pickup switch", 1, 1, vs::Player::kMostSwitch);
  for (int k = 0; k < vs::kMostPickups; ++k)
    GetParam(kLevel1 + k)->InitDouble(("Pickup " + std::to_string(k + 1)).c_str(), 100.0, 0.0, 100.0, 1.0, "%");
  GetParam(kBendRange)->InitDouble("Bend range", vs::Player::kMostBend, 0.0, vs::Player::kMostBend, 0.1, "st");
  const auto range = [](int k) { return vs::rangeOf(static_cast<vs::Setting>(k)); };
  const auto number = [&](int k, const char* name, double step, const char* label) {
    const vs::Range r = range(k);
    GetParam(k)->InitDouble(name, r.usual / unit(k), r.low / unit(k), r.high / unit(k), step, label);
  };
  GetParam(kHall)->InitEnum("Room", 0, {"Off", "Small room", "Chamber hall", "Concert hall", "Church"});
  number(kRoomLevel, "Room level", 0.1, "dB");
  GetParam(kRoomLevel)->SetDisplayText(vs::kNoRoom, "off");
  GetParam(kArray)->InitEnum("Microphones", static_cast<int>(vs::Array::ORTF), {"AB", "XY", "ORTF", "NOS", "Blumlein", "Decca tree", "Mid-Side"});
  number(kArrayBack, "Microphone distance", 0.1, "m");
  number(kArrayHeight, "Microphone height", 0.1, "m");
  number(kSeatAngle, "Seat angle", 1.0, "deg");
  number(kSeatDistance, "Seat distance", 0.1, "m");
  GetParam(kPlayers)->InitInt("Players", 1, 1, vs::Section::kMost);
  number(kDifferences, "Humanize", 1.0, "%");
  number(kTogether, "Together", 1.0, "%");
  number(kVariation, "Round robin", 1.0, "%");
  GetParam(kSustainer)->InitEnum("Sustainer", 0, {"Off", "On the note", "On a harmonic"});
  GetParam(kMute)->InitEnum("Mute", 0, {"Off", "On"});
  GetParam(kPerson)->InitInt("Player", 0, 0, vs::kPersons);
  GetParam(kPerson)->SetDisplayText(0, "as in the file");
  GetParam(kPerson)->Set(Someone());                   // two tracks are two players; the session keeps them
  for (int k = 0; k < kNumParams; ++k) OnParamChange(k);

#if IPLUG_EDITOR
  mMakeGraphicsFunc = [&]() { return MakeGraphics(*this, PLUG_WIDTH, PLUG_HEIGHT, PLUG_FPS, GetScaleForScreen(PLUG_WIDTH, PLUG_HEIGHT)); };
  mLayoutFunc = [&](IGraphics* graphics) { Layout(graphics); };
#endif
}

int VibeStrings::Someone() { return 1 + static_cast<int>(std::random_device{}() % static_cast<unsigned>(vs::kPersons)); }

/// Called from any thread, the audio one too: the player only notes the value.
void VibeStrings::OnParamChange(int index) {
  const double x = GetParam(index)->Value();
  for (const auto& [param, control] : kMoved)
    if (param == index) player_.setControl(control, fraction(x));
  switch (index) {
    case kVolume: player_.setVolume(x); break;
    case kArticulation: player_.setArticulation(static_cast<vs::Articulation>(GetParam(index)->Int())); break;
    case kTone: player_.setTone(0.01 * x); break;
    case kKnob: player_.setKnob(0.01 * x); break;
    case kPickups: player_.setPosition(GetParam(index)->Int() - 1); break;
    case kBendRange: player_.setBendRange(x); break;
    default:
      if (index >= kHall) player_.set(static_cast<vs::Setting>(index), unit(index) * x);
      else if (index >= kLevel1 && index <= kLevel4) player_.setLevel(index - kLevel1, 0.01 * x);
  }
}

/// The value of a parameter as the player has it.
double VibeStrings::Heard(int index) const {
  for (const auto& [param, control] : kMoved)
    if (param == index) {
      const double x = player_.control(control);
      return x < 0.0 ? kVelocity : 100.0 * x;
    }
  switch (index) {
    case kVolume: return player_.volume();
    case kArticulation: return static_cast<int>(player_.articulation());
    case kTone: return 100.0 * player_.tone();
    case kKnob: return 100.0 * player_.knob();
    case kPickups: return player_.position() + 1;
    case kBendRange: return player_.bendRange();
    default: return index >= kHall ? player_.get(static_cast<vs::Setting>(index)) / unit(index) : 100.0 * player_.level(index - kLevel1);
  }
}

/// A value that the plug-in chose itself: the host and the window are told.
void VibeStrings::Set(int index, double value) {
  IParam* param = GetParam(index);
  value = param->Constrain(value);
  if (value == param->Value()) return;
  const double normalized = param->ToNormalized(value);
  BeginInformHostOfParamChangeFromUI(index);
  SendParameterValueFromUI(index, normalized);
  EndInformHostOfParamChangeFromUI(index);
  SendParameterValueFromDelegate(index, normalized, true);
}

void VibeStrings::OnIdle() {
  player_.refresh();
  const unsigned moved = player_.movedByMidi();        // the knobs follow, and the session will hold what is heard
  for (int k = 0; k < kNumParams; ++k) {
    if (!(moved >> k & 1u)) continue;
    GetParam(k)->Set(Heard(k));
    SendParameterValueFromDelegate(k, GetParam(k)->GetNormalized(), true);
  }
#if IPLUG_EDITOR
  if (GetUI() && (player_.instrument() != arranged_ || room_ != (GetParam(kHall)->Int() > 0))) Arrange();
#endif
}

// --- instrument

bool VibeStrings::Open(const std::string& path) {
  auto file = std::make_shared<vs::InstrumentFile>();
  file->load(fs::u8path(path));
  const auto before = player_.instrument();
  if (!Take(std::move(file), path)) return false;
  const auto now = player_.instrument();
  Settle(*now, before && before->bowed() == now->bowed() && before->keyboard() == now->keyboard());
  return true;
}

/// Reading and preparing take some milliseconds. It is done at once, so that an offline render that follows has its instrument.
bool VibeStrings::Take(std::shared_ptr<vs::InstrumentFile> file, const std::string& path) {
  std::string wrong = file->loaded() ? "" : file->error();
  if (wrong.empty()) {
    try {
      player_.use(std::make_shared<const vs::Instrument>(std::move(file)));
      SetLatency(player_.latency());
    } catch (const std::exception& error) {
      wrong = error.what();
    }
  }
  const std::lock_guard<std::mutex> turn(state_);
  message_ = wrong.empty() ? "" : fs::u8path(path).filename().u8string() + ": " + wrong;
  if (wrong.empty()) path_ = path;
  return wrong.empty();
}

void VibeStrings::Settle(const vs::Instrument& now, bool sameFamily) {
  const auto articulation = static_cast<vs::Articulation>(GetParam(kArticulation)->Int());
  if (!now.articulations.empty() && !now.has(articulation)) Set(kArticulation, static_cast<int>(now.articulations.front()));
  if (!sameFamily) Set(kVibrato, now.bowed() ? 50.0 : 0.0);
  if (!now.electric) return;
  Set(kTone, 100.0 * now.circuit.tone);
  Set(kKnob, 100.0 * now.circuit.volume);
  for (int k = 0; k < now.circuit.pickups; ++k) Set(kLevel1 + k, 100.0 * now.circuit.level[k]);
  for (std::size_t p = 0; p < now.selected.size(); ++p)
    if (std::equal(now.selected[p].begin(), now.selected[p].end(), now.circuit.selected)) {
      Set(kPickups, static_cast<double>(p + 1));
      break;
    }
}

// --- state: version, window, parameters, their MIDI controllers, path of the file, then the file itself

bool VibeStrings::SerializeState(IByteChunk& chunk) const {
  chunk.Put(&kStateVersion);
#if IPLUG_EDITOR
  if (!SerializeEditorState(chunk)) return false;
#else
  const int w = PLUG_WIDTH, h = PLUG_HEIGHT;
  const float zoom = 1.f;
  chunk.Put(&w);
  chunk.Put(&h);
  chunk.Put(&zoom);
#endif
  const int count = NParams();
  chunk.Put(&count);
  if (!SerializeParams(chunk)) return false;
  for (int k = 0; k < count; ++k) {
    const int controller = player_.assignments().of(static_cast<vs::Setting>(k));
    chunk.Put(&controller);
  }
  {
    const std::lock_guard<std::mutex> turn(state_);
    chunk.PutStr(path_.c_str());
  }
  const auto now = player_.instrument();
  const int size = now ? static_cast<int>(now->file().size()) : 0;
  chunk.Put(&size);
  return !size || chunk.PutBytes(now->file().bytes(), size) > 0;
}

int VibeStrings::UnserializeState(const IByteChunk& chunk, int start) {
  int version = 0, count = 0, size = 0;
  int at = chunk.Get(&version, start);
  if (at < 0 || version < 1 || version > kStateVersion) return -1;
  int w = 0, h = 0;
  float zoom = 0.f;
  at = chunk.Get(&w, at);
  if (at >= 0) at = chunk.Get(&h, at);
  if (at >= 0) at = chunk.Get(&zoom, at);
#if IPLUG_EDITOR
  if (at >= 0) {                                       // the window of another version had another size: only the zoom is kept
    IByteChunk window;
    if (version < 3) w = PLUG_WIDTH, h = PLUG_HEIGHT;
    window.Put(&w);
    window.Put(&h);
    window.Put(&zoom);
    UnserializeEditorState(window, 0);
  }
#endif
  if (at >= 0) at = chunk.Get(&count, at);
  if (at < 0 || count < 0 || count > 10000) return -1;
  for (int k = 0; k < count; ++k) {                    // a session made before a parameter existed has fewer of them
    double value = 0.0;
    at = chunk.Get(&value, at);
    if (at < 0) return -1;
    if (k < NParams() && std::isfinite(value)) GetParam(k)->Set(value);
  }
  for (int k = count; k < NParams(); ++k) GetParam(k)->SetToDefault();
  if (count <= kVariation) GetParam(kVariation)->Set(0.0);        // a session from before the round robin keeps its sound
  // Nobody in particular in a session from before the players had a seed: that is the default, 0.
  OnParamReset(kPresetRecall);
  player_.assignments().clear();
  for (int k = 0; version >= 2 && k < count; ++k) {
    int controller = 0;
    at = chunk.Get(&controller, at);
    if (at < 0) return -1;
    if (k < kNumParams) player_.assignments().assign(static_cast<vs::Setting>(k), controller);
  }
  WDL_String path;
  at = chunk.GetStr(path, at);
  if (at >= 0) at = chunk.Get(&size, at);
  if (at < 0 || size < 0 || size > chunk.Size() - at) return -1;
  if (size) {
    auto file = std::make_shared<vs::InstrumentFile>();
    file->loadFromMemory(chunk.GetData() + at, static_cast<std::size_t>(size));
    Take(std::move(file), path.Get());
  } else {
    player_.use(nullptr);
    const std::lock_guard<std::mutex> turn(state_);
    path_.clear();
    message_.clear();
  }
  return at + size;
}

// --- sound

#if IPLUG_DSP
void VibeStrings::OnReset() {
  player_.prepare(GetSampleRate(), GetBlockSize());
  IPlugProcessor::SetLatency(player_.latency());       // the host asks for it once it has prepared the plug-in: no need to call it
  const auto size = static_cast<std::size_t>(std::max(16, GetBlockSize()));
  if (left_.size() != size) {
    left_.assign(size, 0.0);
    right_.assign(size, 0.0);
  }
}

void VibeStrings::ProcessMidiMsg(const IMidiMsg& message) { player_.midi(message.mOffset, message.mStatus, message.mData1, message.mData2); }

void VibeStrings::ProcessBlock(sample**, sample** outputs, int frames) {
  player_.setOffline(GetRenderingOffline());
  const int channels = NOutChansConnected();
  if constexpr (std::is_same_v<sample, double>) {
    if (channels >= 2) {
      player_.process(reinterpret_cast<double*>(outputs[0]), reinterpret_cast<double*>(outputs[1]), frames);
      return;
    }
  }
  const int longest = static_cast<int>(left_.size());
  for (int at = 0; at < frames && longest > 0; at += longest) {
    const int n = std::min(longest, frames - at);
    player_.process(left_.data(), right_.data(), n);
    for (int i = 0; i < n; ++i) {
      const auto k = static_cast<std::size_t>(i);
      if (channels >= 2) {
        outputs[0][at + i] = static_cast<sample>(left_[k]);
        outputs[1][at + i] = static_cast<sample>(right_[k]);
      } else if (channels == 1) outputs[0][at + i] = static_cast<sample>(0.5 * (left_[k] + right_[k]));
    }
  }
}
#endif

// --- window

#if IPLUG_EDITOR
std::vector<std::string> VibeStrings::Neighbours() const {
  std::string path;
  {
    const std::lock_guard<std::mutex> turn(state_);
    path = path_;
  }
  std::vector<std::string> found;
  std::error_code problem;
  const auto folder = Folder(path);
  if (folder.empty()) return found;
  for (fs::directory_iterator it(folder, problem), end; !problem && it != end; it.increment(problem))
    if (it->path().extension() == std::string(".") + kSuffix) found.push_back(it->path().u8string());
  std::sort(found.begin(), found.end());
  return found;
}

void VibeStrings::Step(int by) {
  const auto all = Neighbours();
  if (all.empty()) return;
  std::error_code problem;
  const auto here = fs::u8path(path_);
  int at = by > 0 ? -1 : 0;
  for (std::size_t k = 0; k < all.size(); ++k)
    if (fs::equivalent(fs::u8path(all[k]), here, problem)) at = static_cast<int>(k);
  const int count = static_cast<int>(all.size());
  Open(all[static_cast<std::size_t>(((at + by) % count + count) % count)]);
}

void VibeStrings::Layout(IGraphics* graphics) {
  using namespace controls;
  graphics->AttachCornerResizer(EUIResizerMode::Scale, false);
  graphics->EnableMouseOver(true);
  graphics->EnableTooltips(true);
  graphics->LoadFont(theme::kRegular, ROBOTO_FN);
  graphics->LoadFont(theme::kBold, ROBOTO_BOLD_FN);
  graphics->AttachPopupMenuControl(theme::Text());
  graphics->AttachTextEntryControl();
  graphics->AttachPanelBackground(theme::kBack);
  graphics->SetDropHandlerFunc([this](const std::vector<const char*>& paths, float, float) {
    if (!paths.empty()) Open(paths.front());
    return true;
  });

  IRECT area = graphics->GetBounds().GetPadded(-12.f);
  IRECT header = area.ReduceFromTop(30.f);
  graphics->AttachControl(new Live(header.ReduceFromLeft(120.f), theme::Title(), [] { return Live::Line{"VibeStrings"}; }));
  graphics->AttachControl(new Button(header.ReduceFromRight(70.f), "Open...", "Open an instrument exported by VibeStrings (.vsinst). It can also be dropped on the window.", [this, graphics] {
    WDL_String file, folder;
    const auto before = Folder(path_).u8string();
    folder.Set(before.c_str());
    graphics->PromptForFile(file, folder, EFileAction::Open, kSuffix, [this](const WDL_String& chosen, const WDL_String&) {
      if (chosen.GetLength()) Open(chosen.Get());
    });
  }, true));
  header.ReduceFromRight(8.f);
  graphics->AttachControl(new Button(header.ReduceFromRight(28.f), ">", "Next instrument of the folder", [this] { Step(1); }));
  header.ReduceFromRight(4.f);
  graphics->AttachControl(new Button(header.ReduceFromRight(28.f), "<", "Previous instrument of the folder", [this] { Step(-1); }));
  header.ReduceFromRight(8.f);
  graphics->AttachControl(new Menu(header, "", "The instruments of the same folder",
      [this] {
        const auto now = player_.instrument();
        return now ? now->name : std::string("No instrument: open a .vsinst file, or drop it here");
      },
      [this] {
        std::vector<std::string> names;
        for (const auto& path : Neighbours()) names.push_back(fs::u8path(path).stem().u8string());
        return names;
      },
      [this](int k) {
        const auto all = Neighbours();
        if (k < static_cast<int>(all.size())) Open(all[static_cast<std::size_t>(k)]);
      }));

  area.ReduceFromTop(10.f);
  const IRECT status = area.ReduceFromBottom(22.f);
  area.ReduceFromBottom(6.f);
  graphics->AttachControl(new Keys(area.ReduceFromBottom(118.f), 36, 84), kTagKeyboard);
  area.ReduceFromBottom(10.f);
  const IRECT around = area.ReduceFromBottom(196.f);
  area.ReduceFromBottom(10.f);
  graphics->AttachControl(new IPanelControl(area, theme::kPanel));
  graphics->AttachControl(new IPanelControl(around, theme::kPanel));
  row_ = area.GetPadded(-12.f);
  second_ = around.GetPadded(-12.f);

  // Everything has its place in Arrange(), once the instrument is known.
  const IRECT anywhere = row_.GetFromLeft(74.f);
  articulations_ = graphics->AttachControl(new Menu(anywhere, "Articulation", "The green keys under the lowest note of the instrument choose it too, without a sound.",
      [this] { return capital(vs::nameOf(static_cast<vs::Articulation>(GetParam(kArticulation)->Int()))); },
      [this] {
        std::vector<std::string> names;
        if (const auto now = player_.instrument())
          for (const auto x : now->articulations) names.push_back(capital(vs::nameOf(x)));
        return names;
      },
      [this](int k) {
        const auto now = player_.instrument();
        if (now && k < static_cast<int>(now->articulations.size())) Set(kArticulation, static_cast<int>(now->articulations[static_cast<std::size_t>(k)]));
      },
      this, kArticulation));
  pickups_ = graphics->AttachControl(new Menu(anywhere, "Pickups", "Switch of the electric instrument",
      [this] {
        const auto now = player_.instrument();
        const auto k = static_cast<std::size_t>(GetParam(kPickups)->Int() - 1);
        return now && k < now->positions.size() ? capital(now->positions[k]) : std::string();
      },
      [this] {
        std::vector<std::string> names;
        if (const auto now = player_.instrument())
          for (const auto& x : now->positions) names.push_back(capital(x));
        return names;
      },
      [this](int k) { Set(kPickups, k + 1); }, this, kPickups));
  // The names of an enumerated parameter, for a menu.
  const auto choice = [&](int param, const char* label, const char* help) {
    return graphics->AttachControl(new Menu(anywhere, label, help,
        [this, param] {
          WDL_String now;
          GetParam(param)->GetDisplay(now);
          return std::string(now.Get());
        },
        [this, param] {
          std::vector<std::string> names;
          for (int k = 0; k < GetParam(param)->NDisplayTexts(); ++k) names.emplace_back(GetParam(param)->GetDisplayTextAtIdx(k));
          return names;
        },
        [this, param](int k) { Set(param, k); }, this, param));
  };
  sustainer_ = choice(kSustainer, "Sustainer", "An electromagnet held by hand over one string: a note without a pick, for as long as the key is down. One note at a time.");
  mute_ = choice(kMute, "Mute", "Con sordino: a mute on the bridge of a bowed instrument. Darker and softer. Notes that are held stop when it is put on or taken off.");
  knobs_.clear();
  const auto knob = [&](int param, const char* label, const char* help) {
    knobs_.emplace_back(graphics->AttachControl(new Knob(anywhere, param, label, help, *this)), param);
  };
  knob(kDynamics, "Dynamics", "Bow force and speed together (mod wheel). At the far left the level follows the velocity; else the velocity only sets the attack.");
  knob(kVibrato, "Vibrato", "Depth. Half way is the usual vibrato of a bowed instrument. On an open string of a bowed instrument, the finger vibrates on the string beside it.");
  knob(kVibratoRate, "Vib. rate", "Half way: the usual rate of the instrument.");
  knob(kBowPlace, "Bow place", "Left: near the bridge. Half way: the usual place. Right: over the fingerboard.");
  knob(kLevel1, "Pickup 1", "Volume of the first pickup");
  knob(kLevel2, "Pickup 2", "Volume of the second pickup");
  knob(kLevel3, "Pickup 3", "Volume of the third pickup");
  knob(kLevel4, "Pickup 4", "Volume of the fourth pickup");
  knob(kTone, "Tone", "Tone knob of the electric instrument");
  knob(kKnob, "Knob", "Volume knob of the electric instrument. With a passive circuit it changes the tone a little too.");
  knob(kVariation, "R. robin", "Round robin: each note is played a little differently from the last one, in force, place and angle. At 0, the same key always makes the same gesture.");
  knob(kBendRange, "Bend", "Semitones at the end of the pitch wheel");
  knob(kVolume, "Volume", "Of the output. It changes nothing in the instrument.");

  // The room: its plan on the left, what surrounds the instrument on the right.
  IRECT right = second_;
  graphics->AttachControl(new Plan(right.ReduceFromLeft(300.f), "The room from above. Drag the instrument (gold) or the microphones (white).",
                                   [this] { return Look(); }, [this](Plan::Part part, double x, double y) { Move(part, x, y); }));
  right.ReduceFromLeft(14.f);
  IRECT menus = right.ReduceFromTop(48.f);
  const auto put = [&](IControl* control) {
    control->SetTargetAndDrawRECTs(menus.ReduceFromLeft(140.f));
    menus.ReduceFromLeft(10.f);
  };
  put(choice(kHall, "Room", "Off: the instrument alone, as before. Else the players sit in a room, in front of the microphones."));
  put(choice(kArray, "Microphones", "The usual pairs, the Decca tree and Mid-Side, in front of the stage"));
  put(graphics->AttachControl(new Menu(anywhere, "Player", "Who plays: another number is another person, with other habits and other chances. Each new track has its own.",
      [this] {
        const int k = GetParam(kPerson)->Int();
        return k ? "No. " + std::to_string(k) : std::string("As in the file");
      },
      [] { return std::vector<std::string>{"Someone else", "As in the file"}; },
      [this](int k) { Set(kPerson, k ? 0 : Someone()); }, this, kPerson)));
  right.ReduceFromTop(10.f);
  second_ = right;
  around_.clear();
  const auto beside = [&](int param, const char* label, const char* help) {
    around_.emplace_back(graphics->AttachControl(new Knob(anywhere, param, label, help, *this)), param);
  };
  beside(kPlayers, "Players", "Musicians who play the same notes, each with an instrument of their own. Fewer play if the computer cannot follow; an offline render has them all.");
  beside(kDifferences, "Humanize", "How far each player departs from the part, in their own way: body, bow, vibrato, tuning, level, and the attacks when there are several. 100 % is usual.");
  beside(kTogether, "Together", "At the right, they all start at the same time.");
  beside(kRoomLevel, "Room level", "Reflections and reverberation. 0 dB: the balance of the real room.");
  beside(kArrayBack, "Mic. dist.", "From the conductor towards the hall");
  beside(kArrayHeight, "Mic. height", "Above the floor. A low ceiling stops the microphones.");
  beside(kSeatAngle, "Seat angle", "Where the instrument sits, seen from the hall: left or right of the middle");
  beside(kSeatDistance, "Seat dist.", "From the conductor towards the back of the stage. The walls stop the players.");

  graphics->AttachControl(new Live(status, theme::Text(theme::kDim, EAlign::Near, 13.f), [this] {
    {
      const std::lock_guard<std::mutex> turn(state_);
      if (!message_.empty()) return Live::Line{message_, true};
    }
    if (const int waits = player_.assignments().learning(); waits >= 0)
      return Live::Line{std::string("MIDI learn: move the controller for ") + GetParam(waits)->GetName() + ". A right click on the control cancels."};
    const auto now = player_.instrument();
    if (!now) return Live::Line{"Instruments are made with \"Export to plug-in\" in the Play tab of VibeStrings."};
    std::string text = "Load " + std::to_string(static_cast<int>(std::lround(100.0 * player_.load()))) + " %     Strings " + std::to_string(player_.sounding());
    if (const int all = GetParam(kPlayers)->Int(); now->bowed() && all > 1) text += "     Players " + std::to_string(player_.playing()) + " of " + std::to_string(all);
    if (const int refused = player_.refused()) text += "     Notes that no hand could play: " + std::to_string(refused);
    if (const int faults = player_.faults()) text += "     Restarted: " + std::to_string(faults);
    return Live::Line{text, player_.load() > 0.9};
  }));
  graphics->SetQwertyMidiKeyHandlerFunc([graphics](const IMidiMsg& message) {
    graphics->GetControlWithTag(kTagKeyboard)->As<IVKeyboardControl>()->SetNoteFromMidi(message.NoteNumber(), message.StatusMsg() == IMidiMsg::kNoteOn);
  });
  Arrange();
}

int VibeStrings::Chosen(int param) const { return player_.assignments().of(static_cast<vs::Setting>(param)); }

int VibeStrings::Usual(int param) const {
  const auto now = player_.instrument();
  return vs::usualController(now ? vs::MidiMap(*now) : vs::MidiMap(), static_cast<vs::Setting>(param));
}

void VibeStrings::Choose(int param, int controller) {
  if (Learning(param)) player_.assignments().cancel();
  player_.assignments().assign(static_cast<vs::Setting>(param), controller);
}

bool VibeStrings::Learning(int param) const { return player_.assignments().learning() == param; }

void VibeStrings::Learn(int param, bool yes) {
  if (yes) player_.assignments().learn(static_cast<vs::Setting>(param));
  else player_.assignments().cancel();
}

controls::Plan::Shown VibeStrings::Look() const {
  controls::Plan::Shown out;
  const vs::Scene scene = player_.scene();
  if (scene.hall == vs::Hall::None) return out;
  const vs::HallShape& h = vs::hall(scene.hall);
  const auto now = player_.instrument();
  const vs::Point m = vs::microphonePlace(scene);
  out.any = true;
  out.width = h.space.width, out.length = h.space.length;
  out.conductor[0] = h.conductor[0], out.conductor[1] = h.conductor[1];
  out.microphones[0] = m[0], out.microphones[1] = m[1];
  out.angle = scene.array == vs::Array::ORTF ? 110.0 : scene.array == vs::Array::AB || scene.array == vs::Array::DeccaTree || scene.array == vs::Array::MidSide ? 0.0 : 90.0;
  for (const vs::Point& p : vs::seats(scene, now && now->bowed() ? static_cast<int>(player_.get(vs::Setting::Players)) : 1)) out.players.emplace_back(p[0], p[1]);
  return out;
}

void VibeStrings::Move(controls::Plan::Part part, double right, double back) {
  if (part == controls::Plan::kMicrophones) Set(kArrayBack, back);
  else {
    Set(kSeatAngle, std::atan2(right, std::max(0.0, -back)) * 180.0 / PI);
    Set(kSeatDistance, std::hypot(right, std::min(0.0, back)));
  }
}

/// Shows what the instrument has, side by side.
void VibeStrings::Arrange() {
  IGraphics* graphics = GetUI();
  if (!graphics || !articulations_) return;
  arranged_ = player_.instrument();
  const vs::Instrument* now = arranged_.get();
  const auto shows = [&](int param) {
    if (param == kVolume) return true;
    return now && vs::has(*now, static_cast<vs::Setting>(param));
  };
  if (const int waits = player_.assignments().learning(); waits >= 0 && !shows(waits)) player_.assignments().cancel();
  const bool plays = shows(kArticulation), switches = shows(kPickups);
  const bool sustained = shows(kSustainer), mutes = shows(kMute);
  int count = 0;
  for (const auto& [control, param] : knobs_) count += shows(param);
  IRECT row = row_;
  const float room = row.W() - (plays ? 128.f : 0.f) - (switches ? 118.f : 0.f) - (sustained ? 118.f : 0.f) - (mutes ? 90.f : 0.f), width = std::min(74.f, room / static_cast<float>(count) - 6.f);
  const auto place = [&](IControl* control, bool shown, float wide, float height) {
    control->Hide(!shown);
    if (!shown) return;
    control->SetTargetAndDrawRECTs(row.ReduceFromLeft(wide).GetCentredInside(wide, height));
    row.ReduceFromLeft(6.f);
  };
  place(articulations_, plays, 122.f, 48.f);
  place(pickups_, switches, 112.f, 48.f);
  place(sustainer_, sustained, 112.f, 48.f);
  place(mute_, mutes, 84.f, 48.f);
  for (const auto& [control, param] : knobs_) place(control, shows(param), width, std::min(row_.H(), 112.f));
  row = second_;
  room_ = GetParam(kHall)->Int() > 0;
  for (const auto& [control, param] : around_) {
    const bool people = param == kPlayers || param == kDifferences || param == kTogether;
    place(control, !people || (now && now->bowed()), 59.f, std::min(second_.H(), 112.f));
    if (!people) control->SetDisabled(!room_);
  }
  if (now) {
    const int first = vs::MidiMap(*now).firstSwitch;
    auto* keys = graphics->GetControlWithTag(kTagKeyboard)->As<controls::Keys>();
    keys->Show(first >= 0 ? first : now->lowest, now->highest, first >= 0 ? static_cast<int>(now->articulations.size()) : 0);
  }
  graphics->SetAllControlsDirty();
}
#endif
