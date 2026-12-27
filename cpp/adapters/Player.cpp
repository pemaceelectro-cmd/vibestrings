#include "Player.h"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <utility>

namespace vibestrings {

namespace {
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

Player::Seat::Seat(std::shared_ptr<const Instrument> i, double rate, int longest)
    : instrument(i), map(*i), engine(i, rate, longest), left(static_cast<std::size_t>(longest)), right(static_cast<std::size_t>(longest)) {
  given.fill(kNotYet);
}

Player::Player() {
  for (auto& x : controls_) x.store(0.0);
  controls_[index(Control::Dynamics)].store(-1.0);
  controls_[index(Control::VibratoRate)].store(0.5);
  controls_[index(Control::BowPlace)].store(0.5);
  for (auto& x : levels_) x.store(1.0);
  messages_.reserve(4096);
}

Player::~Player() {
  delete next_.load();
  delete done_.load();
  delete playing_;
}

// --- main

void Player::replace(std::unique_ptr<Seat> seat) {
  latency_.store(seat ? seat->engine.latency() : 0);
  silence_.store(!seat);
  delete next_.exchange(seat.release());               // one that the audio thread has not taken yet never plays
}

void Player::use(std::shared_ptr<const Instrument> instrument) {
  const std::lock_guard<std::mutex> turn(main_);
  std::unique_ptr<Seat> seat;
  if (instrument && longest_ > 0) seat = std::make_unique<Seat>(instrument, rate_, longest_);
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
  replace(instrument_ ? std::make_unique<Seat>(instrument_, rate_, longest_) : nullptr);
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
    seat.engine.send(offset, vibestrings::control(control, x));
    controls_[index(control)].store(seat.given[index(control)] = x);
  } else {
    switch (what) {
      case Setting::Volume: volume_.store(kLowest + x * (kHighest - kLowest)); break;
      case Setting::Articulation: {
        const auto& all = seat.instrument->articulations;
        const int chosen = static_cast<int>(all[static_cast<std::size_t>(step(all.size()))]);
        if (chosen == seat.articulation) return;
        seat.engine.send(offset, vibestrings::articulation(static_cast<Articulation>(chosen)));
        articulation_.store(seat.articulation = chosen);
        break;
      }
      case Setting::Tone: tone_.store(x); break;
      case Setting::Knob: knob_.store(x); break;
      case Setting::Switch: position_.store(step(seat.instrument->positions.size())); break;
      case Setting::BendRange: bendRange_.store(x * kMostBend); break;
      default: levels_[static_cast<std::size_t>(what) - static_cast<std::size_t>(Setting::Level1)].store(x);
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
  Engine& engine = seat.engine;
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

void Player::render(Seat& seat, double* left, double* right, int frames) {
  using Clock = std::chrono::steady_clock;
  const auto begin = Clock::now();
  const double decibels = volume_.load();
  const double gain = decibels <= kLowest ? 0.0 : std::pow(10.0, decibels / 20.0);
  seat.engine.setVolume(replaced(seat, Setting::Volume) ? gain : gain * midiVolume_);
  seat.engine.process(left, right, frames);
  const double took = std::chrono::duration<double>(Clock::now() - begin).count() * rate_ / std::max(1, frames);
  smoothLoad_ += 0.1 * (took - smoothLoad_);
  load_.store(smoothLoad_);
  if (!offline_.load()) seat.engine.busy(frames >= kShortest ? std::max(took, smoothLoad_) : smoothLoad_);
  sounding_.store(seat.engine.sounding());
  refused_.store(seat.engine.refused);
  faults_.store(seat.engine.faults);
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
  Seat* leaving = nullptr;
  if (!done_.load() && (next_.load() || (silence_.load() && playing_))) {      // else the one before is still to be cleared away
    leaving = playing_;
    playing_ = next_.exchange(nullptr);
  }
  if (stop_.exchange(false) && playing_) {
    playing_->engine.send(0, panic());
    release();
  }
  if (playing_) {
    feed(*playing_);
    render(*playing_, left, right, frames);
  } else messages_.clear();
  if (leaving) {                                       // fades out while the new one starts
    leaving->engine.process(leaving->left.data(), leaving->right.data(), frames);
    for (int i = 0; i < frames; ++i) {
      const double x = 1.0 - (i + 1.0) / frames;
      left[i] += x * leaving->left[static_cast<std::size_t>(i)];
      right[i] += x * leaving->right[static_cast<std::size_t>(i)];
    }
    done_.store(leaving);
  }
  if (!playing_) {
    sounding_.store(0);
    load_.store(smoothLoad_ = 0.0);
  }
}

}  // namespace vibestrings
