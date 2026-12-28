// Plays a list of messages with what surrounds the strings in the plug-in, the players and the room, as an offline render of a host does.
//
//     play_scene violin.vsinst messages.txt sound.f64 [rate] [block]
//
// One message per line, in order: a sample of the output, then
//     on <note> <velocity>, off <note>, controller <number> <0-127>, set <number of the setting> <value in its units>, articulation <number>, end
// The sound is written as pairs of doubles. The numbers of the settings are in adapters/Assignments.h.

#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <exception>
#include <memory>
#include <vector>

#include "Player.h"

namespace vs = vibestrings;

int main(int count, char** a) try {
  if (count < 4) return 2;
  auto file = std::make_shared<vs::InstrumentFile>();
  if (!file->load(a[1])) {
    std::fprintf(stderr, "%s\n", file->error().c_str());
    return 1;
  }
  const double rate = count > 4 ? std::atof(a[4]) : 48000.0;
  const int block = count > 5 ? std::atoi(a[5]) : 256;
  std::FILE *in = std::fopen(a[2], "r"), *out = std::fopen(a[3], "wb");
  if (!in || !out) return 2;
  vs::Player player;
  player.setOffline(true);
  auto instrument = std::make_shared<const vs::Instrument>(file);
  if (!instrument->articulations.empty()) player.setArticulation(instrument->articulations.front());
  std::vector<double> left(static_cast<std::size_t>(block)), right(left);
  bool ready = false;
  long long now = 0, at = 0;
  char what[32];
  double x = 0.0, y = 0.0;
  // The settings of the first sample are those of a session that opens: everything is made with them.
  const auto open = [&] {
    if (ready) return;
    player.prepare(rate, block);
    player.use(instrument);
    ready = true;
  };
  while (std::fscanf(in, "%lld %31s", &at, what) == 2) {
    while (now < at) {
      open();
      const int n = static_cast<int>(std::min<long long>(block, at - now));
      player.process(left.data(), right.data(), n);
      for (int i = 0; i < n; ++i) {
        const double both[2] = {left[static_cast<std::size_t>(i)], right[static_cast<std::size_t>(i)]};
        std::fwrite(both, sizeof(double), 2, out);
      }
      now += n;
    }
    if (!std::strcmp(what, "end")) break;
    const bool two = std::strcmp(what, "off") && std::strcmp(what, "articulation");
    if (std::fscanf(in, "%lf", &x) != 1 || (two && std::fscanf(in, "%lf", &y) != 1)) return 2;
    if (std::strcmp(what, "set")) open();
    if (!std::strcmp(what, "on")) player.midi(0, 0x90, static_cast<int>(x), static_cast<int>(y));
    else if (!std::strcmp(what, "off")) player.midi(0, 0x80, static_cast<int>(x), 0);
    else if (!std::strcmp(what, "controller")) player.midi(0, 0xB0, static_cast<int>(x), static_cast<int>(y));
    else if (!std::strcmp(what, "articulation")) player.setArticulation(static_cast<vs::Articulation>(static_cast<int>(x)));
    else if (!std::strcmp(what, "set") && x >= vs::kFirstNumber && x < vs::kSettings) player.set(static_cast<vs::Setting>(static_cast<int>(x)), y);
    else return 2;
  }
  std::fclose(in);
  std::fclose(out);
  if (player.faults()) std::fprintf(stderr, "%d restarts\n", player.faults());
  return player.faults() ? 1 : 0;
} catch (const std::exception& error) {
  std::fprintf(stderr, "%s\n", error.what());
  return 1;
}
