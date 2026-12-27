// What an exported instrument holds, and how long it takes to load.
//
//     inspect_instrument violin.vsinst             summary
//     inspect_instrument violin.vsinst --all       one line per array: name, type, shape, sum of its values
#include "../adapters/InstrumentFile.h"

#include <chrono>
#include <cstdio>
#include <string>

int main(int argc, char** argv) {
  if (argc < 2) {
    std::fprintf(stderr, "usage: inspect_instrument FILE [--all]\n");
    return 2;
  }
  vibestrings::InstrumentFile file;
  const auto start = std::chrono::steady_clock::now();
  if (!file.load(argv[1])) {
    std::fprintf(stderr, "%s\n", file.error().c_str());
    return 1;
  }
  const double took = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - start).count();
  if (argc > 2 && std::string(argv[2]) == "--all") {
    for (std::size_t i = 0; i < file.entries(); ++i) {
      const auto& e = file.entry(i);
      std::printf("%s %u ", e.name, e.type);
      for (std::uint32_t d = 0; d < e.dimensions; ++d) std::printf(d ? "x%llu" : "%llu", static_cast<unsigned long long>(e.shape[d]));
      double sum = 0.0;
      for (double x : file.numbers(e.name)) sum += x;
      for (std::int64_t x : file.integers(e.name)) sum += static_cast<double>(x);
      for (unsigned char x : file.text(e.name)) sum += x;
      std::printf(e.dimensions ? " %.17g\n" : "- %.17g\n", sum);
    }
    return 0;
  }
  const std::string name(file.text("name")), kind(file.text("kind"));
  std::printf("%s (%s), notes %.0f to %.0f, strings at %.0f Hz\n", name.c_str(), kind.c_str(), file.number("lowest"), file.number("highest"),
              file.number("fs"));
  std::printf("%zu arrays, %.2f MB, loaded and checked in %.2f ms\n", file.entries(), 1e-6 * static_cast<double>(file.size()), took);
  return 0;
}
