#include "Section.h"

#include <algorithm>
#include <cmath>
#include <stdexcept>

#include "Denormals.h"

namespace vibestrings {

namespace {
constexpr double kMostLoad = 0.5;                      // share of the time that an ensemble may take: each block waits for its slowest player
constexpr double kForget = 20.0;                       // s, time constant after which a player who was too much may try again
}  // namespace

Section::Section(std::shared_ptr<const Instrument> instrument, double rate, int longest, int players, double amount, int seed, bool threads)
    : rate_(rate), amount_(std::min(kMostAmount, std::max(0.0, amount))), playing_(players) {
  if (players < 1 || players > kMost) throw std::runtime_error("an ensemble has 1 to 16 players");
  if (players == 1) {                                  // on time: nobody else gives the beat
    const std::uint64_t own = seed ? seedOf(0, seed) : 0;
    engines_.push_back(std::make_unique<Engine>(instrument, rate, longest, threads ? 2 : 1, false, seed && instrument->bowed() ? instrument->musician(own, amount_) : nullptr, own));
  } else
    for (int k = 0; k < players; ++k) {
      auto who = instrument->musician(seedOf(k, seed), amount_);
      people_.push_back({Timing(*who)});
      engines_.push_back(std::make_unique<Engine>(instrument, rate, longest, 1, false, std::move(who)));
    }
  const int cores = static_cast<int>(std::thread::hardware_concurrency());
  if (threads && players > 1 && cores > 1) helper_ = std::make_unique<Helper>(std::min(players - 1, std::max(1, cores / 2)));
  sound_.resize(players * engines_[0]->channels(), longest);
  for (int k = 0; k < sound_.rows(); ++k) rows_.push_back(sound_[k]);
}

int Section::sounding() const {
  int count = 0;
  for (std::size_t k = 0; k < engines_.size(); ++k)
    if (people_.empty() || people_[k].on) count += engines_[k]->sounding();
  return count;
}

int Section::faults() const {
  int count = 0;
  for (const auto& e : engines_) count += e->faults;
  return count;
}

/// Everyone comes in around the beat. Nobody can play a key before it is pressed: the first one plays at once, the others after.
void Section::attack(long long now) {
  const double seconds = struck_ < 0 ? 0.0 : static_cast<double>(now - struck_) / rate_;
  if (struck_ >= 0 && seconds < kFresh) return;        // the other notes of the same chord
  struck_ = now;
  double first = 1e9;
  for (Player& p : people_) first = std::min(first, p.late = p.timing.attack(seconds, amount_ * (1.0 - together_)));
  for (Player& p : people_) p.late -= first;
}

void Section::send(int offset, const Event& event) {
  if (people_.empty()) {
    engines_[0]->send(offset, event);
    return;
  }
  const long long now = clock_ + std::max(0, offset);
  if (event.kind == Event::NoteOn) attack(now);
  for (std::size_t k = 0; k < people_.size(); ++k) {
    Player& p = people_[k];
    p.last = std::max(p.last, now + static_cast<long long>(p.late * rate_));
    engines_[k]->send(static_cast<int>(p.last - clock_), event);
  }
}

void Section::play(void* section, int index) {
  Section& all = *static_cast<Section*>(section);
  Engine& engine = *all.engines_[static_cast<std::size_t>(index)];
  const int channels = engine.channels();
  double* out[2] = {all.sound_[index * channels], channels == 2 ? all.sound_[index * channels + 1] : nullptr};
  if (!all.people_.empty() && !all.people_[static_cast<std::size_t>(index)].on) {
    std::fill(out[0], out[0] + all.frames_, 0.0);
    engine.skip(all.frames_);
    return;
  }
  engine.render(out, all.frames_);
}

void Section::render(int frames) {
  frames_ = frames;
  // About as loud as one player, whatever their number: their sounds add up by their power. A little less, for the peaks where they meet.
  const double each = volume_ * std::pow(double(playing_), -0.6);
  for (std::size_t k = 0; k < engines_.size(); ++k) engines_[k]->setVolume(people_.empty() || !people_[k].leaves ? each : 0.0);
  if (helper_) helper_->run(players(), &Section::play, this);
  else
    for (int k = 0; k < players(); ++k) play(this, k);
  for (Player& p : people_)
    if (p.leaves) p.on = p.leaves = false;             // it has just faded out
  clock_ += frames;
}

void Section::busy(double load) {
  if (people_.empty()) {
    if (load >= 0.0) engines_[0]->busy(load);
    return;
  }
  const bool quiet = sounding() == 0;
  if (load < 0.0) cost_ = 0.0;
  else cost_ = std::max(cost_ * std::exp(-frames_ / rate_ / kForget), load / playing_);
  const int most = cost_ > 0.0 ? std::min(players(), std::max(1, static_cast<int>(kMostLoad / cost_))) : players();
  if (most < playing_)
    for (int k = most; k < playing_; ++k) people_[static_cast<std::size_t>(k)].leaves = true;
  else if (most > playing_ && quiet)                   // between two phrases
    for (int k = playing_; k < most; ++k) {
      Player& p = people_[static_cast<std::size_t>(k)];
      if (!p.on) engines_[static_cast<std::size_t>(k)]->reset();
      p.on = true;
      p.leaves = false;
    }
  else return;
  playing_ = most;
}

}  // namespace vibestrings
