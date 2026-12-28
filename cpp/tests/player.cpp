// The adapter of the plug-ins, as a host and a window use it at the same time: instruments that change while notes play, controls from two
// sides, a rate that changes. The audio thread must neither take nor give back memory, and the sound must stay clean.
//
//     player first.vsinst second.vsinst [seconds]

#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <memory>
#include <stdexcept>
#include <thread>
#include <vector>

#include "Counting.h"
#include "Player.h"

namespace vs = vibestrings;

static int wrong = 0;
static void check(bool good, const char* what) {
  if (!good) {
    ++wrong;
    std::printf("wrong: %s\n", what);
  }
}

static std::shared_ptr<const vs::Instrument> open(const char* path) {
  auto file = std::make_shared<vs::InstrumentFile>();
  if (!file->load(path)) throw std::runtime_error(file->error());
  return std::make_shared<const vs::Instrument>(file);
}

/// Loudest sample of so many blocks.
static double loudest(vs::Player& player, int blocks, int frames = 128) {
  std::vector<double> left(static_cast<std::size_t>(frames)), right(left);
  double most = 0.0;
  for (int k = 0; k < blocks; ++k) {
    player.process(left.data(), right.data(), frames);
    for (int i = 0; i < frames; ++i) most = std::max({most, std::abs(left[static_cast<std::size_t>(i)]), std::abs(right[static_cast<std::size_t>(i)])});
  }
  return most;
}

static void meanings(const std::shared_ptr<const vs::Instrument>& x) {
  using Kind = vs::MidiMap::Meaning::Kind;
  const vs::MidiMap map(*x);
  check(map.read(0x90, 60, 100, 2.0).event.kind == vs::Event::NoteOn, "note on");
  check(map.read(0x93, 60, 0, 2.0).event.kind == vs::Event::NoteOff, "velocity 0 is note off");
  check(std::abs(map.read(0xE0, 127, 127, 2.0).event.x - 2.0) < 1e-12 && std::abs(map.read(0xE0, 0, 0, 2.0).event.x + 2.0) < 1e-12 &&
            map.read(0xE0, 0, 64, 2.0).event.x == 0.0, "wheel");
  check(map.read(0xB0, 123, 0, 2.0).event.kind == vs::Event::Panic && map.read(0xB0, 121, 0, 2.0).kind == Kind::Reset, "channel messages");
  check(map.read(0xB0, 7, 100, 2.0).kind == Kind::Volume && map.read(0xB0, 7, 100, 2.0).volume == 1.0, "volume");
  check(map.read(0xB0, 20, 100, 2.0).kind == Kind::Nothing && map.read(0xF8, 0, 0, 2.0).kind == Kind::Nothing, "other messages");
  if (!x->articulations.empty() && map.firstSwitch >= 0) {
    check(map.firstSwitch % 12 == 0 && map.firstSwitch + static_cast<int>(x->articulations.size()) <= x->lowest, "silent keys under the instrument");
    const auto m = map.read(0x90, map.firstSwitch + 1, 90, 2.0);
    check(m.event.kind == vs::Event::Articulation && m.event.a == static_cast<int>(x->articulations[1]), "silent key");
    check(map.read(0x80, map.firstSwitch + 1, 0, 2.0).kind == Kind::Nothing, "a silent key that rises");
  }
}

/// Controllers chosen by the player instead of the usual ones.
static void assignments(vs::Player& player, const vs::Instrument& x) {
  using vs::Setting;
  auto& chosen = player.assignments();
  const auto bit = [](Setting s) { return 1u << static_cast<int>(s); };
  const auto send = [&](int controller, int value) {
    player.midi(0, 0xB0, controller, value);
    loudest(player, 1);
    return player.movedByMidi();
  };
  loudest(player, 1);
  player.movedByMidi();
  const double volume = player.volume();
  chosen.learn(Setting::Volume);
  player.midi(0, 0x90, 1, 100);
  player.midi(0, 0xB0, 123, 0);
  player.midi(0, 0xB0, 0, 5);
  loudest(player, 1);
  check(chosen.learning() == static_cast<int>(Setting::Volume), "notes, channel messages and banks are not learnt");
  check(send(20, 127) == bit(Setting::Volume) && chosen.learning() == vs::Assignments::kNobody && chosen.of(Setting::Volume) == 20 &&
            player.volume() == vs::Player::kHighest, "learnt, and moved at once");
  check(player.movedByMidi() == 0, "told once");
  check(send(20, 0) == bit(Setting::Volume) && player.volume() == vs::Player::kLowest, "the whole way");
  loudest(player, 2);
  player.midi(0, 0x90, x.lowest, 100);
  check(loudest(player, 20) == 0.0, "the lowest volume is silence");
  chosen.learn(Setting::Volume);
  chosen.cancel();
  check(send(21, 50) == 0 && chosen.of(Setting::Volume) == 20, "learning cancelled");
  chosen.assign(Setting::Volume, 120);
  check(chosen.of(Setting::Volume) == vs::Assignments::kUsual && send(20, 50) == 0, "120 is no controller; back to the usual one");
  player.setVolume(volume);

  const vs::MidiMap map(x);
  for (int k = 0; k < vs::kSettings; ++k) {
    const auto s = static_cast<Setting>(k);
    const int usual = vs::usualController(map, s);
    if (s == Setting::Volume) continue;
    chosen.assign(s, 21);
    if (!vs::has(x, s)) {
      check(send(21, 127) == 0, "a setting that the instrument does not have");
    } else {
      send(21, 0);
      check(send(21, 127) == bit(s), "a setting moves");
      if (usual >= 0) check(send(usual, 64) == 0, "the usual controller is replaced");
    }
    chosen.assign(s, vs::Assignments::kUsual);
    if (usual >= 0 && vs::has(x, s)) check(send(usual, 64) == bit(s), "the usual controller is back");
  }
  if (vs::has(x, Setting::Articulation)) {
    chosen.assign(Setting::Articulation, 21);
    for (std::size_t k = 0; k < x.articulations.size(); ++k) {
      send(21, static_cast<int>((k + 0.5) / static_cast<double>(x.articulations.size()) * 127.0));
      check(player.articulation() == x.articulations[k], "every articulation has its share of the way");
    }
    player.setArticulation(x.articulations.front());
  }
  if (vs::has(x, Setting::Vibrato)) {                  // where vibrato does not exist, its controller keeps its usual meaning
    chosen.assign(Setting::Vibrato, 7);
    check(send(7, 127) == bit(Setting::Vibrato) && player.control(vs::Control::Vibrato) == 1.0, "a controller that has another usual meaning");
  }
  chosen.clear();
  player.setVolume(volume);
}

int main(int count, char** arguments) {
  if (count < 3) return 2;
  const double seconds = count > 3 ? std::atof(arguments[3]) : 5.0;
  const auto first = open(arguments[1]), second = open(arguments[2]);
  meanings(first);
  meanings(second);
  const int note = first->lowest;

  vs::Player player;
  check(loudest(player, 4) == 0.0, "silence before anything");
  player.prepare(48000.0, 512);
  check(loudest(player, 4) == 0.0, "silence without an instrument");
  player.use(first);
  check(player.latency() >= 0 && player.instrument() == first, "instrument");
  player.midi(0, 0x90, note, 100);
  check(loudest(player, 100) > 1e-3, "a note sounds");
  assignments(player, *first);
  player.stop();
  check(loudest(player, 1500) > 0.0 && loudest(player, 4) < 1e-2, "stop");
  check(player.control(vs::Control::Sustain) == 0.0, "stop raises the pedals");
  player.prepare(44100.0, 64);                         // a block longer than the host said is still played
  player.midi(0, 0x90, note, 100);
  check(loudest(player, 10, 1000) > 1e-3, "another rate, and long blocks");
  player.setVolume(vs::Player::kLowest);
  loudest(player, 2);
  check(loudest(player, 10) == 0.0, "volume");
  player.setVolume(0.0);
  player.use(nullptr);
  loudest(player, 1);
  check(loudest(player, 4) == 0.0 && player.sounding() == 0, "taken away");
  player.tidy();

  // The players and the room, one after the other.
  player.setOffline(true);                             // else a slow computer keeps fewer players
  player.use(first);
  for (int hall = 1; hall < static_cast<int>(vs::Hall::Count); ++hall)
    for (int array = 0; array < static_cast<int>(vs::Array::Count); ++array)
      for (const double far : {-3.0, 20.0}) {          // clamped inside every room
        player.set(vs::Setting::Hall, hall);
        player.set(vs::Setting::Array, array);
        player.set(vs::Setting::ArrayBack, far);
        player.set(vs::Setting::ArrayHeight, far > 0.0 ? 12.0 : 0.5);
        player.set(vs::Setting::SeatAngle, 4.5 * far);
        player.set(vs::Setting::SeatDistance, far > 0.0 ? 10.0 : 1.0);
        player.set(vs::Setting::Players, first->bowed() ? 1 + array : 1);
        player.refresh();
        loudest(player, 1);
      }
  loudest(player, 1);
  check(player.playing() == (first->bowed() ? static_cast<int>(vs::Array::Count) : 1), "players");
  player.midi(0, 0x90, note, 100);
  check(loudest(player, 100) > 1e-3, "a note in a room");
  for (int k = vs::kFirstNumber; k < vs::kSettings; ++k) player.set(static_cast<vs::Setting>(k), vs::kRanges[k - vs::kFirstNumber].usual);
  player.refresh();
  player.setOffline(false);

  // Now both at once.
  player.prepare(48000.0, 256);
  player.use(first);
  std::atomic<bool> over{false};
  std::atomic<long long> blocks{0};
  long long memory = -1;
  double most = 0.0;
  bool finite = true;
  std::thread audio([&] {
    std::vector<double> left(256), right(256);
    vs::Random random(7);
    const long long before = taken;
    while (!over.load()) {
      const int n = 1 + static_cast<int>(random.uniform() * 255.0);
      if (random.uniform() < 0.1) player.midi(static_cast<int>(random.uniform() * n), 0x90, 40 + static_cast<int>(random.uniform() * 40), 90);
      if (random.uniform() < 0.1) player.midi(0, 0x80, 40 + static_cast<int>(random.uniform() * 40), 0);
      if (random.uniform() < 0.05) player.midi(0, 0xB0, 1 + static_cast<int>(random.uniform() * 80), 100);
      if (random.uniform() < 0.01) player.midi(0, 0xB0, 123, 0);
      player.process(left.data(), right.data(), n);
      for (int i = 0; i < n; ++i) {
        const double x = std::max(std::abs(left[static_cast<std::size_t>(i)]), std::abs(right[static_cast<std::size_t>(i)]));
        finite = finite && x <= 2.0;                   // two instruments at most, each within full scale
        most = std::max(most, x);
      }
      ++blocks;
    }
    memory = taken - before;
  });
  vs::Random random(3);
  const auto end = std::chrono::steady_clock::now() + std::chrono::duration<double>(seconds);
  int changes = 0;
  while (std::chrono::steady_clock::now() < end) {
    player.use(random.uniform() < 0.1 ? nullptr : random.uniform() < 0.5 ? first : second);
    ++changes;
    for (int k = 0; k < 5; ++k) {
      player.setControl(static_cast<vs::Control>(static_cast<int>(random.uniform() * 4)), random.uniform());
      player.setArticulation(static_cast<vs::Articulation>(static_cast<int>(random.uniform() * 10)));
      player.setTone(random.uniform());
      player.setPosition(static_cast<int>(random.uniform() * 5) - 1);
      player.setLevel(0, random.uniform());
      const auto setting = static_cast<vs::Setting>(static_cast<int>(random.uniform() * vs::kSettings));
      if (random.uniform() < 0.5) player.assignments().learn(setting);
      else player.assignments().assign(setting, static_cast<int>(random.uniform() * 100) - 1);
      const auto number = static_cast<vs::Setting>(vs::kFirstNumber + static_cast<int>(random.uniform() * vs::kNumbers));
      const vs::Range& range = vs::rangeOf(number);
      const double high = number == vs::Setting::Players ? 4.0 : range.high, x = random.between(range.low, high + 1.0);
      if (random.uniform() < 0.3) player.set(number, range.whole ? std::floor(x) : x);
      player.refresh();
      if (random.uniform() < 0.05) player.stop();
      player.movedByMidi();
      player.tidy();
      std::this_thread::sleep_for(std::chrono::milliseconds(3));
    }
  }
  over = true;
  audio.join();
  check(memory == 0, "no memory on the audio thread");
  check(finite, "sound within full scale");
  check(most > 1e-3, "sound");
  std::printf("%d changes, %lld blocks, peak %.2f, allocations %lld, faults %d\n", changes, blocks.load(), most, memory, player.faults());
  return wrong ? 1 : 0;
}
