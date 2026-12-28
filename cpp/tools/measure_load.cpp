// The share of the real time that instruments take on this computer, played as music is and through the adapter of the plug-ins.
//
//     measure_load piano.vsinst violin.vsinst ... [--block 256] [--seconds 20] [--paced] [--players 4] [--hall 2]
//
// Bowed: a scale with double stops. Plucked: a full chord twice a second, each string ringing. Keyboards: chords of both hands four times a
// second, with a pedal changed every two seconds. A mean above 0.5, or many late blocks, will crackle.
// --paced: each block waits for its time, as in a host. The second core of the basses then falls asleep between blocks, and must wake up.
// --players: of a bowed instrument, all kept whatever the load. --hall: 1 to 4, the rooms in the order of the menu.

#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <memory>
#include <thread>
#include <vector>

#include "Player.h"

namespace vs = vibestrings;

static bool measure(const char* path, int block, double seconds, bool paced, int players, int hall) {
  auto file = std::make_shared<vs::InstrumentFile>();
  if (!file->load(path)) {
    std::printf("%s: %s\n", path, file->error().c_str());
    return false;
  }
  const double rate = 48000.0;
  auto x = std::make_shared<const vs::Instrument>(file);
  vs::Player player;
  player.set(vs::Setting::Players, players);
  player.set(vs::Setting::Hall, hall);
  player.prepare(rate, block);
  player.use(x);
  if (!x->articulations.empty()) player.setArticulation(x->articulations.front());
  if (players > 1) player.setOffline(true);
  if (x->bowed()) player.setControl(vs::Control::Vibrato, 0.5);

  const int beat = static_cast<int>((x->keyboard() ? 0.25 : 0.5) * rate / block);
  std::vector<int> held;
  std::vector<double> left(static_cast<std::size_t>(block)), right(left), took;
  int step = 0, strings = 0;
  const auto start = std::chrono::steady_clock::now();
  for (int k = 0; k * block < seconds * rate; ++k) {
    if (k % beat == 0) {
      std::vector<int> notes;
      const int low = x->lowest;
      if (x->bowed()) notes = {low + 7 + step % 5, low + 16 + step % 5};
      else if (x->keyboard()) {
        const int root = 48 + (step / 8 * 5) % 12;
        notes = {root - 12, root, root + 7, root + 12 + step % 4 * 2, root + 16, root + 19};
        if (step % 8 == 0) player.midi(0, 0xB0, 64, 0);
        if (step % 8 == 1) player.midi(0, 0xB0, 64, 127);
      } else
        for (int note = low + step % 3, n = 0; note <= x->highest && n < 6; note += 5, ++n) notes.push_back(note);
      for (const int note : held) player.midi(0, 0x80, note, 0);
      for (const int note : notes) player.midi(1, 0x90, note, 70 + step % 4 * 15);
      held = notes;
      ++step;
    }
    if (paced) std::this_thread::sleep_until(start + std::chrono::microseconds(static_cast<long long>(1e6 * k * block / rate)));
    const auto begin = std::chrono::steady_clock::now();
    player.process(left.data(), right.data(), block);
    took.push_back(std::chrono::duration<double>(std::chrono::steady_clock::now() - begin).count() * rate / block);
    strings = std::max(strings, player.sounding());
  }
  double sum = 0.0;
  int late = 0;
  for (const double t : took) sum += t, late += t > 1.0;
  const auto count = took.size();
  std::sort(took.begin(), took.end());
  std::printf("%-24s mean %.2f, 99 %% of the blocks below %.2f, worst %.2f, late %d of %d, strings %d\n", x->id.c_str(), sum / static_cast<double>(count),
              took[count * 99 / 100], took.back(), late, static_cast<int>(count), strings);
  return true;
}

int main(int count, char** arguments) {
  int block = 256, players = 1, hall = 0;
  double seconds = 20.0;
  bool paced = false;
  std::vector<const char*> files;
  for (int k = 1; k < count; ++k) {
    if (!std::strcmp(arguments[k], "--block") && k + 1 < count) block = std::max(16, std::atoi(arguments[++k]));
    else if (!std::strcmp(arguments[k], "--seconds") && k + 1 < count) seconds = std::atof(arguments[++k]);
    else if (!std::strcmp(arguments[k], "--players") && k + 1 < count) players = std::atoi(arguments[++k]);
    else if (!std::strcmp(arguments[k], "--hall") && k + 1 < count) hall = std::atoi(arguments[++k]);
    else if (!std::strcmp(arguments[k], "--paced")) paced = true;
    else files.push_back(arguments[k]);
  }
  if (files.empty()) {
    std::printf("measure_load <file.vsinst>... [--block 256] [--seconds 20] [--paced] [--players 4] [--hall 2]\n");
    return 2;
  }
  bool good = true;
  for (const char* path : files) good = measure(path, block, seconds, paced, players, hall) && good;
  return good ? 0 : 1;
}
