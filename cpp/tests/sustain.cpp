// Holds the sustainer over one string with a constant force, to compare with Python: the voltage of the first pickup, raw doubles.
//
//     sustain <guitar.vsinst> <string> <stop> <harmonic: 0 or 1> <newtons> <samples> <out.f64>

#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <vector>

#include "Denormals.h"
#include "Strings.h"

namespace vs = vibestrings;

int main(int count, char** a) try {
  if (count != 8) return 2;
  vs::InstrumentFile file;
  if (!file.load(a[1])) return 1;
  const vs::StringBank bank(file, "strings");
  vs::WaveStrings strings(bank, true);
  const int s = std::atoi(a[2]), samples = std::atoi(a[6]);
  strings.jump(s, std::atof(a[3]));
  if (!strings.sustain(s, std::atoi(a[4]) != 0)) return 3;
  std::fill(std::begin(strings.drive), std::end(strings.drive), std::atof(a[5]));
  std::FILE* out = std::fopen(a[7], "wb");
  if (!out) return 2;
  const vs::NoDenormals guard;
  std::vector<double> pressure(256);
  vs::Table emf(vs::kMostPickups, 256);
  for (int at = 0; at < samples; at += 256) {
    emf.clear();
    strings.run(256, pressure.data(), emf);
    std::fwrite(emf[0], sizeof(double), 256, out);
  }
  std::fclose(out);
  return 0;
} catch (const std::exception& error) {
  std::fprintf(stderr, "%s\n", error.what());
  return 1;
}
