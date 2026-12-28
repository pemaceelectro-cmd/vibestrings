// Plays a list of messages with an exported instrument, and writes the sound: the tests compare it with that of the Python engine.
//
//     play_instrument violin.vsinst messages.txt sound.f64 [rate] [block] [threads] [precise]
//
// One message per line: "sample what values". The output is raw doubles, left then right for each sample, so that nothing is rounded.
//     0 on 60 100          note, velocity        4800 off 60
//     0 control sustain 1  (the name may hold a space: "control bow place 0.2")
//     0 articulation sul tasto        0 bend 0.7        0 tone 0.4        0 panic        96000 end

#include <algorithm>
#include <chrono>
#include <cstdio>
#include <fstream>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

#include "Engine.h"

namespace vs = vibestrings;

namespace {

struct Line {
  long long time;
  std::string what, rest;
};

void apply(vs::Engine& engine, const Line& line, int offset) {
  std::istringstream in(line.rest);
  int note = 0, velocity = 0;
  double x = 0.0;
  if (line.what == "on") {
    in >> note >> velocity;
    engine.send(offset, vs::noteOn(note, velocity));
  } else if (line.what == "off") {
    in >> note;
    engine.send(offset, vs::noteOff(note));
  } else if (line.what == "bend") {
    in >> x;
    engine.send(offset, vs::bend(x));
  } else if (line.what == "panic") engine.send(offset, vs::panic());
  else if (line.what == "volume") {
    in >> x;
    engine.setVolume(x);
  } else if (line.what == "tone") {
    in >> x;
    vs::Circuit c = engine.instrument().circuit;
    c.tone = x;
    engine.setCircuit(c);
  } else if (line.what == "articulation") {
    for (const auto a : engine.instrument().articulations)
      if (line.rest == vs::nameOf(a)) engine.send(offset, vs::articulation(a));
  } else if (line.what == "control") {
    const auto cut = line.rest.rfind(' ');
    for (const auto c : engine.instrument().controls)
      if (line.rest.substr(0, cut) == vs::nameOf(c)) engine.send(offset, vs::control(c, std::stod(line.rest.substr(cut + 1))));
  }
}

}  // namespace

int main(int count, char** arguments) {
  if (count < 4) {
    std::cerr << "play_instrument <file.vsinst> <messages.txt> <sound.f64> [rate] [block] [threads] [precise]\n";
    return 2;
  }
  const double rate = count > 4 ? std::stod(arguments[4]) : 48000.0;
  const int block = count > 5 ? std::stoi(arguments[5]) : 256, threads = count > 6 ? std::stoi(arguments[6]) : 2;
  const bool precise = count > 7 && std::stoi(arguments[7]) != 0;
  std::vector<Line> script;
  std::ifstream text(arguments[2]);
  for (std::string line; std::getline(text, line);) {
    std::istringstream in(line);
    Line one;
    if (!(in >> one.time >> one.what)) continue;
    in >> std::ws;
    std::getline(in, one.rest);
    script.push_back(one);
  }
  auto file = std::make_shared<vs::InstrumentFile>();
  if (!file->load(arguments[1])) {
    std::cerr << file->error() << "\n";
    return 1;
  }
  try {
    using Clock = std::chrono::steady_clock;
    const auto since = [](Clock::time_point t) { return std::chrono::duration<double>(Clock::now() - t).count(); };
    auto begin = Clock::now();
    vs::Engine engine(std::make_shared<const vs::Instrument>(file), rate, block, threads, precise);
    const double ready = since(begin);
    std::vector<double> left(static_cast<std::size_t>(block)), right(left), out;
    double worst = 0.0, total = 0.0;
    int most = 0;
    std::size_t next = 0;
    const long long end = script.empty() ? 0 : script.back().time;
    for (long long at = 0; at < end; at += block) {
      begin = Clock::now();
      for (; next < script.size() && script[next].time < at + block; ++next) apply(engine, script[next], static_cast<int>(std::max(0ll, script[next].time - at)));
      engine.process(left.data(), right.data(), block);
      const double took = since(begin);
      worst = std::max(worst, took);
      total += took;
      most = std::max(most, engine.sounding());
      for (std::size_t i = 0; i < left.size(); ++i) {
        out.push_back(left[i]);
        out.push_back(right[i]);
      }
    }
    std::ofstream sound(arguments[3], std::ios::binary);
    sound.write(reinterpret_cast<const char*>(out.data()), static_cast<std::streamsize>(out.size() * sizeof(double)));
    const vs::Diagnostics d = engine.voice().diagnostics();
    std::printf("ready %.2f ms, load %.3f, worst block %.3f, strings %d, faults %d, refused %d, failed solves %lld, limited %lld, steps %d\n", 1e3 * ready,
                total * rate / std::max(1ll, end), worst * rate / block, most, engine.faults, engine.refused, d.failed, d.limited, d.most);
    return engine.faults ? 1 : 0;
  } catch (const std::exception& e) {
    std::cerr << e.what() << "\n";
    return 1;
  }
}
