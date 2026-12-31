// One player, or several who play the same notes: each has strings, a body and habits of their own, nothing is copied from one to the next.
//
// An ensemble shares the cores of the computer. When there are still not enough, some players stop until the notes are over: a chord with
// fewer players is better than a sound with holes. An offline render keeps everyone.

#pragma once

#include <memory>
#include <vector>

#include "Engine.h"
#include "Helper.h"
#include "Person.h"

namespace vibestrings {

class Section {
public:
  static constexpr int kMost = 16;

  static constexpr double kMostAmount = 2.0;

  /// To be made where one may wait. players: more than one for bowed instruments only. amount: how human they are, 0 to 2, 1 being usual.
  /// seed: another number is another player, or other players. With 0, one player alone has exactly the instrument of the file.
  Section(std::shared_ptr<const Instrument> instrument, double rate, int longest, int players = 1, double amount = 1.0, int seed = 0, bool threads = true);

  /// offset: samples of the host from the start of the next block. The players receive it one after the other.
  void send(int offset, const Event& event);
  /// Sounds of each player, or the left and right of a keyboard: `sources()` rows.
  void render(int frames);
  const double* const* out() const { return rows_.data(); }
  void setVolume(double gain) { volume_ = std::max(0.0, gain); }
  void setCircuit(const Circuit& circuit) { engines_[0]->setCircuit(circuit); }
  /// Round robin: how much each note differs from the last one, 0 to 1.
  void setVariation(double share) {
    for (auto& e : engines_) e->setVariation(share);
  }
  /// 1: they all start at the same time. 0: as apart as they are without listening to each other.
  void setTogether(double share) { together_ = std::min(1.0, std::max(0.0, share)); }
  /// Share of the real time that the last blocks took; below 0: there is all the time that is needed.
  void busy(double load);

  int players() const { return static_cast<int>(engines_.size()); }
  int playing() const { return playing_; }
  int sources() const { return static_cast<int>(rows_.size()); }
  bool wide() const { return engines_[0]->channels() == 2; }
  int latency() const { return engines_[0]->latency(); }
  int sounding() const;
  int refused() const { return engines_[0]->refused; }
  int faults() const;

private:
  struct Player {
    Timing timing;
    double late = 0.0;                                 // s after the first one, for this attack
    long long last = 0;                                // sample of the host of the last event that was sent: no event overtakes another
    bool on = true, leaves = false;
  };
  void attack(long long now);
  static void play(void* section, int index);

  double rate_;
  std::vector<std::unique_ptr<Engine>> engines_;
  std::vector<Player> people_;
  std::unique_ptr<Helper> helper_;
  Table sound_;
  std::vector<const double*> rows_;
  long long clock_ = 0, struck_ = -1;
  double volume_ = 1.0, together_ = 0.0, amount_, cost_ = 0.0;
  int playing_, frames_ = 0;
};

}  // namespace vibestrings
