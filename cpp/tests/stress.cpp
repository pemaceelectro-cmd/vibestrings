// Plays an instrument at random, as badly as a host can, and checks what must hold on the audio thread: no memory is taken, the sound is
// finite and within full scale, and the instrument never has to be restarted. Then the panic must bring silence.
//
//     stress violin.vsinst [seconds] [seed] [rate]

#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <memory>
#include <vector>

#include "Counting.h"
#include "Engine.h"

namespace vs = vibestrings;

int main(int count, char** arguments) {
  if (count < 2) return 2;
  const double seconds = count > 2 ? std::atof(arguments[2]) : 10.0, rate = count > 4 ? std::atof(arguments[4]) : 48000.0;
  vs::Random random(count > 3 ? static_cast<std::uint64_t>(std::atoll(arguments[3])) : 1);
  auto file = std::make_shared<vs::InstrumentFile>();
  if (!file->load(arguments[1])) {
    std::printf("%s\n", file->error().c_str());
    return 1;
  }
  constexpr int kBlock = 1024;
  vs::Engine engine(std::make_shared<const vs::Instrument>(file), rate, kBlock);
  const vs::Instrument& instrument = engine.instrument();
  std::vector<double> left(kBlock), right(kBlock);
  const auto whole = [&](int low, int high) { return low + static_cast<int>(random.uniform() * (high - low + 1)); };
  std::vector<int> keys;
  keys.reserve(1000);
  const long long before = taken;
  long long done = 0;
  double loudest = 0.0, total = 0.0, most = 0.0;
  bool sound = true;
  using Clock = std::chrono::steady_clock;
  while (done < seconds * rate) {
    const int n = random.uniform() < 0.2 ? whole(1, kBlock) : 128, events = random.uniform() < 0.1 ? whole(1, 12) : 0;
    const auto begin = Clock::now();
    for (int k = 0; k < events; ++k) {
      const int offset = whole(0, n - 1);
      const double x = random.uniform();
      if (x < 0.45) {
        const int note = whole(instrument.lowest - 3, instrument.highest + 3);
        engine.send(offset, vs::noteOn(note, whole(1, 127)));
        if (keys.size() < keys.capacity()) keys.push_back(note);
      } else if (x < 0.75 && !keys.empty()) {
        const auto at = static_cast<std::size_t>(whole(0, static_cast<int>(keys.size()) - 1));
        engine.send(offset, vs::noteOff(keys[at]));
        keys.erase(keys.begin() + static_cast<std::ptrdiff_t>(at));
      } else if (x < 0.82) engine.send(offset, vs::bend(4.0 * random.uniform() - 2.0));
      else if (x < 0.90 && !instrument.controls.empty())
        engine.send(offset, vs::control(instrument.controls[static_cast<std::size_t>(whole(0, static_cast<int>(instrument.controls.size()) - 1))], random.uniform()));
      else if (x < 0.96 && !instrument.articulations.empty())
        engine.send(offset, vs::articulation(instrument.articulations[static_cast<std::size_t>(whole(0, static_cast<int>(instrument.articulations.size()) - 1))]));
      else if (x < 0.965) engine.send(offset, vs::panic());
      else if (instrument.electric) {
        vs::Circuit c = instrument.circuit;
        c.tone = random.uniform();
        c.volume = random.uniform();
        for (int p = 0; p < c.pickups && c.blendPot > 0.0; ++p) c.level[p] = random.uniform();
        engine.setCircuit(c);
      }
    }
    engine.process(left.data(), right.data(), n);
    const double took = std::chrono::duration<double>(Clock::now() - begin).count();
    total += took;
    if (n >= 128) most = std::max(most, took * rate / n);
    for (int i = 0; i < n; ++i) {
      const double x = std::max(std::abs(left[static_cast<std::size_t>(i)]), std::abs(right[static_cast<std::size_t>(i)]));
      sound = sound && x <= 1.0;                       // false for a number that is not one
      loudest = std::max(loudest, x);
    }
    done += n;
  }
  engine.send(0, vs::bend(0.0));
  engine.send(0, vs::panic());
  double after = 0.0;
  for (long long rest = 0; rest < 4 * rate; rest += 128) {
    engine.process(left.data(), right.data(), 128);
    after = 0.0;
    for (int i = 0; i < 128; ++i) after = std::max(after, std::abs(left[static_cast<std::size_t>(i)]));
  }
  const long long memory = taken - before;
  const vs::Diagnostics d = engine.voice().diagnostics();
  std::printf("%s: load %.2f, worst block %.2f, peak %.3f, after the panic %.1e, allocations %lld, faults %d, refused %d, failed solves %lld, limited %lld, bent %d\n",
              instrument.id.c_str(), total * rate / double(done), most, loudest, after, memory, engine.faults, engine.refused, d.failed, d.limited, engine.bent);
  return sound && !engine.faults && memory == 0 && loudest > 1e-3 && after < 1e-2 ? 0 : 1;
}
