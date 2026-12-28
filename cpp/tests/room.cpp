// Plays sounds in a room, to compare with Python: raw doubles in, left and right out.
//
//     room <space 0-3> <array 0-6> <rate> <microphone x y z> <sources> <x y z of each> <in.f64: [source, sample]> <out.f64: [sample, 2]>

#include <cstdio>
#include <cstdlib>
#include <exception>
#include <vector>

#include "Denormals.h"
#include "Room.h"
#include "Placement.h"

namespace vs = vibestrings;

int main(int count, char** a) try {
  if (count < 8) return 2;
  const int sources = std::atoi(a[7]);
  if (count != 10 + 3 * sources) return 2;
  const double rate = std::atof(a[3]);
  std::vector<vs::Point> places;
  for (int s = 0; s < sources; ++s) places.push_back({std::atof(a[8 + 3 * s]), std::atof(a[9 + 3 * s]), std::atof(a[10 + 3 * s])});
  vs::Room room(vs::hall(static_cast<vs::Hall>(std::atoi(a[1]) + 1)).space, places,
                vs::microphones(static_cast<vs::Array>(std::atoi(a[2])), {std::atof(a[4]), std::atof(a[5]), std::atof(a[6])}), rate);
  std::vector<double> x;
  std::FILE* file = std::fopen(a[count - 2], "rb");
  if (!file) return 2;
  double part[1024];
  while (const std::size_t n = std::fread(part, sizeof(double), 1024, file)) x.insert(x.end(), part, part + n);
  std::fclose(file);
  const std::size_t length = x.size() / static_cast<std::size_t>(sources);
  std::vector<double> left(length), right(length);
  const vs::NoDenormals guard;
  for (std::size_t at = 0; at < length;) {             // blocks of any size
    const std::size_t n = std::min<std::size_t>(length - at, 1 + at * 7 % 301);
    std::vector<const double*> in;
    for (int s = 0; s < sources; ++s) in.push_back(x.data() + static_cast<std::size_t>(s) * length + at);
    double* out[2] = {left.data() + at, right.data() + at};
    room.process(in.data(), out, static_cast<int>(n));
    at += n;
  }
  file = std::fopen(a[count - 1], "wb");
  if (!file) return 2;
  for (std::size_t i = 0; i < length; ++i) {
    const double both[2] = {left[i], right[i]};
    std::fwrite(both, sizeof(double), 2, file);
  }
  std::fclose(file);
  std::printf("%.9g\n", room.power(places[0]));
  return 0;
} catch (const std::exception& error) {
  std::fprintf(stderr, "%s\n", error.what());
  return 1;
}
