#include "Player.h"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <utility>

#include "Denormals.h"

namespace vibestrings {

namespace {
constexpr double kSteady = 0.1;                // s, time over which the load of an ensemble is averaged
constexpr int kShortest = 256;               // samples: a shorter block says little about the load
constexpr double kNotYet = std::numeric_limits<double>::quiet_NaN();

/// Setting::Count for the pedals, which the window does not show.
Setting settingOf(Control x) {
  switch (x) {
    case Control::Dynamics: return Setting::Dynamics;
    case Control::Vibrato: return Setting::Vibrato;
    case Control::VibratoRate: return Setting::VibratoRate;
    case Control::BowPlace: return Setting::BowPlace;
    default: return Setting::Count;
  }
}
}  // namespace

Player::Seat::Seat(std::shared_ptr<const Instrument> i, double rate, int longest, int count, double human, int seed, const Scene& scene)
    : instrument(i), map(*i), players(count), amount(human), person(seed), section(i, rate, longest, count, human, seed),
      placement(section.sources(), section.wide(), rate, longest), left(static_cast<std::size_t>(longest)), right(static_cast<std::size_t>(longest)) {
  given.fill(kNotYet);
  placement.set(scene, true);
}

Player::Player() {
  for (auto& x : controls_) x.store(0.0);
  controls_[index(Control::Dynamics)].store(-1.0);
  controls_[index(Control::VibratoRate)].store(0.5);
  controls_[index(Control::BowPlace)].store(0.5);
  for (auto& x : levels_) x.store(1.0);
  for (int k = 0; k < kNumbers; ++k) numbers_[static_cast<std::size_t>(k)].store(kRanges[k].usual);
  messages_.reserve(4096);
}

Player::~Player() {
  delete next_.load();
  delete done_.load();
  delete playing_;
}

// --- main

void Player::replace(std::unique_ptr<Seat> seat) {
  latency_.store(seat ? seat->section.latency() : 0);
  newest_ = seat.get();
  silence_.store(!seat);
  delete next_.exchange(seat.release());               // one that the audio thread has not taken yet never plays
}

Scene Player::scene() const {
  Scene s;
  s.hall = static_cast<Hall>(static_cast<int>(get(Setting::Hall)));
  s.array = static_cast<Array>(static_cast<int>(get(Setting::Array)));
  s.back = get(Setting::ArrayBack);
  s.height = get(Setting::ArrayHeight);
  s.angle = get(Setting::SeatAngle);
  s.distance = get(Setting::SeatDistance);
  return s;
}

std::shared_ptr<const Instrument> Player::wanted(const std::shared_ptr<const Instrument>& instrument) const {
  return get(Setting::Mute) > 0.5 && instrument->muted() ? instrument->muted() : instrument;
}

std::unique_ptr<Player::Seat> Player::make(const std::shared_ptr<const Instrument>& instrument) const {
  return std::make_unique<Seat>(wanted(instrument), rate_, longest_, instrument->bowed() ? static_cast<int>(get(Setting::Players)) : 1, get(Setting::Differences),
                                static_cast<int>(get(Setting::Person)), scene());
}

void Player::refresh() {
  tidy();
  const std::lock_guard<std::mutex> turn(main_);
  if (!newest_) return;
  const int players = instrument_->bowed() ? static_cast<int>(get(Setting::Players)) : 1, person = static_cast<int>(get(Setting::Person));
  const bool human = instrument_->bowed() && (players > 1 || person > 0);
  if (newest_->instrument != wanted(instrument_) || newest_->players != players || newest_->person != person || (human && newest_->amount != get(Setting::Differences))) replace(make(instrument_));
  else newest_->placement.set(scene());
  newest_->placement.tidy();
}

void Player::use(std::shared_ptr<const Instrument> instrument) {
  const std::lock_guard<std::mutex> turn(main_);
  std::unique_ptr<Seat> seat;
  if (instrument && longest_ > 0) seat = make(instrument);
  instrument_ = std::move(instrument);
  replace(std::move(seat));
}

void Player::prepare(double rate, int longest) {
  const std::lock_guard<std::mutex> turn(main_);
  longest = std::max(longest, 16);
  if (rate == rate_ && longest == longest_) {
    stop();
    return;
  }
  rate_ = rate;
  longest_ = longest;
  delete std::exchange(playing_, nullptr);             // made for other blocks; no block is running
  delete done_.exchange(nullptr);
  messages_.clear();
  replace(instrument_ ? make(instrument_) : nullptr);
}

std::shared_ptr<const Instrument> Player::instrument() const {
  const std::lock_guard<std::mutex> turn(main_);
  return instrument_;
}

void Player::tidy() { delete done_.exchange(nullptr); }

// --- audio

void Player::midi(int offset, int status, int first, int second) {
  assignments_.hear(status, first);
  if (messages_.size() < messages_.capacity()) messages_.push_back({offset, status, first, second});
}

/// The pedals, after everything was stopped.
void Player::release() {
  for (const Control pedal : {Control::Sustain, Control::Sostenuto, Control::Soft}) controls_[index(pedal)].store(0.0);
}

/// Moves a setting from one end to the other with x from 0 to 1.
void Player::move(Seat& seat, int offset, Setting what, double x) {
  const auto step = [x](std::size_t count) { return std::min(static_cast<int>(x * static_cast<double>(count)), static_cast<int>(count) - 1); };
  Control control;
  if (controlOf(what, control)) {
    seat.section.send(offset, vibestrings::control(control, x));
    controls_[index(control)].store(seat.given[index(control)] = x);
  } else {
    switch (what) {
      case Setting::Volume: volume_.store(kLowest + x * (kHighest - kLowest)); break;
      case Setting::Articulation: {
        const auto& all = seat.instrument->articulations;
        const int chosen = static_cast<int>(all[static_cast<std::size_t>(step(all.size()))]);
        if (chosen == seat.articulation) return;
        seat.section.send(offset, vibestrings::articulation(static_cast<Articulation>(chosen)));
        articulation_.store(seat.articulation = chosen);
        break;
      }
      case Setting::Tone: tone_.store(x); break;
      case Setting::Knob: knob_.store(x); break;
      case Setting::Switch: position_.store(step(seat.instrument->positions.size())); break;
      case Setting::BendRange: bendRange_.store(x * kMostBend); break;
      default:
        if (static_cast<int>(what) >= kFirstNumber) {
          const Range& r = rangeOf(what);
          set(what, r.whole ? r.low + step(static_cast<std::size_t>(r.high - r.low) + 1) : r.low + x * (r.high - r.low));
        } else levels_[static_cast<std::size_t>(what) - static_cast<std::size_t>(Setting::Level1)].store(x);
    }
  }
  tell(what);
}

/// Moves the settings that the player gave to this controller. False: none in this instrument, the controller has its usual meaning.
bool Player::assigned(Seat& seat, const Message& m) {
  if ((m.status & 0xF0) != 0xB0 || !Assignments::valid(m.first)) return false;
  bool any = false;
  for (int k = 0; k < kSettings; ++k) {
    const auto what = static_cast<Setting>(k);
    if (assignments_.of(what) != m.first || !has(*seat.instrument, what)) continue;
    move(seat, m.offset, what, m.second / 127.0);
    any = true;
  }
  return any;
}

/// What changed since the last block, then the MIDI messages of this one.
void Player::feed(Seat& seat) {
  Section& engine = seat.section;
  const bool fresh = seat.articulation < 0;
  for (std::size_t k = 0; k < controls_.size(); ++k) {
    const double x = controls_[k].load();
    if (x == seat.given[k]) continue;
    seat.given[k] = x;
    engine.send(0, vibestrings::control(static_cast<Control>(k), x));
  }
  if (const int x = articulation_.load(); x != seat.articulation) {
    seat.articulation = x;
    engine.send(0, vibestrings::articulation(static_cast<Articulation>(x)));
  }
  if (const int x = static_cast<int>(get(Setting::Sustainer)); x != seat.device) {
    seat.device = x;
    engine.send(0, vibestrings::device(static_cast<Device>(x)));
  }
  if (fresh) engine.send(0, vibestrings::bend(bend_));
  for (const Message& m : messages_) {
    if (assigned(seat, m)) continue;
    const MidiMap::Meaning x = seat.map.read(m.status, m.first, m.second, bendRange_.load());
    if (x.kind == MidiMap::Meaning::Volume) midiVolume_ = x.volume;
    else if (x.kind == MidiMap::Meaning::Reset) {
      bend_ = 0.0;
      engine.send(m.offset, vibestrings::bend(0.0));
      engine.send(m.offset, vibestrings::control(Control::Sustain, 0.0));
      controls_[index(Control::Sustain)].store(seat.given[index(Control::Sustain)] = 0.0);
    } else if (x.kind == MidiMap::Meaning::Play) {
      const Setting moves = x.event.kind == Event::Control ? settingOf(static_cast<Control>(x.event.a)) : Setting::Count;
      if (moves != Setting::Count && replaced(seat, moves)) continue;          // another controller has taken its place
      engine.send(m.offset, x.event);
      if (x.event.kind == Event::Panic) release();
      else if (x.event.kind == Event::Bend) bend_ = x.event.x;
      else if (x.event.kind == Event::Control) {
        controls_[static_cast<std::size_t>(x.event.a)].store(seat.given[static_cast<std::size_t>(x.event.a)] = x.event.x);
        if (moves != Setting::Count) tell(moves);
      } else if (x.event.kind == Event::Articulation) {
        articulation_.store(seat.articulation = x.event.a);
        tell(Setting::Articulation);
      }
    }
  }
  messages_.clear();
  if (seat.instrument->electric) {                     // after the messages: they can move its knobs
    Circuit c = seat.instrument->circuit;
    c.tone = tone_.load();
    c.volume = knob_.load();
    const int position = position_.load();
    if (position >= 0 && position < static_cast<int>(seat.instrument->selected.size())) {
      const auto& on = seat.instrument->selected[static_cast<std::size_t>(position)];
      for (int k = 0; k < c.pickups; ++k) c.selected[k] = on[static_cast<std::size_t>(k)];
    }
    for (int k = 0; k < c.pickups && c.blendPot > 0.0; ++k) c.level[k] = levels_[static_cast<std::size_t>(k)].load();
    engine.setCircuit(c);
  }
}

/// The players, then the room, then the volume.
void Player::sound(Seat& seat, double* left, double* right, int frames, double from, double to) {
  const double decibels = get(Setting::RoomLevel);
  seat.section.render(frames);
  seat.placement.process(seat.section.out(), left, right, frames, decibels <= kNoRoom ? 0.0 : std::pow(10.0, decibels / 20.0));
  const double step = (to - from) / std::max(1, frames - 1);
  for (double* x : {left, right}) {
    for (int i = 0; i < frames; ++i) x[i] *= from + step * i;
    Engine::bend(x, frames);
  }
}

void Player::render(Seat& seat, double* left, double* right, int frames) {
  using Clock = std::chrono::steady_clock;
  const auto begin = Clock::now();
  const NoDenormals guard;
  const double decibels = volume_.load();
  double gain = decibels <= kLowest ? 0.0 : std::pow(10.0, decibels / 20.0);
  if (!replaced(seat, Setting::Volume)) gain *= midiVolume_;
  seat.section.setTogether(get(Setting::Together));
  seat.section.setVariation(get(Setting::Variation));
  sound(seat, left, right, frames, reached_ < 0.0 ? gain : reached_, gain);
  reached_ = gain;
  const double took = std::chrono::duration<double>(Clock::now() - begin).count() * rate_ / std::max(1, frames);
  smoothLoad_ += 0.1 * (took - smoothLoad_);
  load_.store(smoothLoad_);
  if (offline_.load()) {
    if (seat.players > 1) seat.section.busy(-1.0);
  } else if (seat.players > 1) {                       // sending a player away is heard: not for one late block
    steadyLoad_ += std::min(1.0, frames / (kSteady * rate_)) * (took - steadyLoad_);
    seat.section.busy(steadyLoad_);
  } else seat.section.busy(frames >= kShortest ? std::max(took, smoothLoad_) : smoothLoad_);
  sounding_.store(seat.section.sounding());
  refused_.store(seat.section.refused());
  faults_.store(seat.section.faults());
  people_.store(seat.section.playing());
}

void Player::process(double* left, double* right, int frames) {
  if (frames <= 0) return;
  std::fill(left, left + frames, 0.0);
  std::fill(right, right + frames, 0.0);
  if (frames > longest_) {                             // more than the host said: in pieces
    for (Message& m : messages_) m.offset = std::min(m.offset, longest_ - 1);
    for (int at = 0; at < frames && longest_ > 0; at += longest_) process(left + at, right + at, std::min(longest_, frames - at));
    return;
  }
  if (offline_.load()) refresh();                      // there is time, and what is written must follow the automation
  Seat* leaving = nullptr;
  if (!done_.load() && (next_.load() || (silence_.load() && playing_))) {      // else the one before is still to be cleared away
    leaving = playing_;
    playing_ = next_.exchange(nullptr);
  }
  if (stop_.exchange(false) && playing_) {
    playing_->section.send(0, panic());
    release();
  }
  if (playing_) {
    feed(*playing_);
    render(*playing_, left, right, frames);
  } else messages_.clear();
  if (leaving) {                                       // fades out while the new one starts
    sound(*leaving, leaving->left.data(), leaving->right.data(), frames, reached_, reached_);
    for (int i = 0; i < frames; ++i) {
      const double x = 1.0 - (i + 1.0) / frames;
      left[i] += x * leaving->left[static_cast<std::size_t>(i)];
      right[i] += x * leaving->right[static_cast<std::size_t>(i)];
    }
    done_.store(leaving);
  }
  if (!playing_) {
    sounding_.store(0);
    people_.store(0);
    load_.store(smoothLoad_ = steadyLoad_ = 0.0);
  }
}

}  // namespace vibestrings
