#include "Placement.h"

#include <algorithm>
#include <cmath>
#include <utility>

namespace vibestrings {

namespace {
constexpr double kSeatHeight = 1.0, kDesk = 1.5, kChair = 0.7, kRow = 1.3;        // m: height of an instrument; between desks, chairs, rows
constexpr double kReference = 3.0;                     // m from the conductor, where the loudness is set
constexpr double kHeadroom = 0.55;                     // of the loudness without a room: the reflections add up in peaks, which the output would bend
constexpr double kWidth = 1.0;                         // m between the two halves of a keyboard
constexpr double kFade = 0.05;                         // s
constexpr double kSpread = 0.8;                        // of the way to each side: the players when there is no room

double within(double x, double low, double high) { return std::max(low, std::min(high, x)); }
Point inside(Point p, const Space& s) {
  const Point size = s.size();
  for (std::size_t k = 0; k < 3; ++k) p[k] = within(p[k], kGap, size[k] - kGap);
  return p;
}
Point seat(const Scene& scene, double radius, double angle) {
  const HallShape& h = hall(scene.hall);
  return inside({h.conductor[0] + radius * std::sin(angle), h.conductor[1] - radius * std::cos(angle), kSeatHeight}, h.space);
}
}  // namespace

const HallShape& hall(Hall which) {
  using M = Material;
  static const HallShape shapes[] = {
      {"Off", {}, {6.15, 4.5}},
      {"Small room", {5.0, 6.0, 2.6, M::GypsumBoard, M::Plaster, M::FurnishedFloor}, {2.5, 3.2}},
      {"Chamber hall", {12.3, 22.9, 10.2, M::GypsumBoard, M::Plaster, M::AudienceAndStage}, {6.15, 4.5}},
      {"Concert hall", {19.1, 48.9, 17.75, M::HallWalls, M::Plaster, M::SeatedAudience}, {9.55, 9.0}},
      {"Church", {14.0, 35.0, 15.0, M::RoughStone, M::WoodPanelling, M::WoodenPews}, {7.0, 8.0}}};
  return shapes[static_cast<std::size_t>(within(static_cast<int>(which), 0, static_cast<int>(Hall::Count) - 1))];
}

Point microphonePlace(const Scene& scene) {
  const HallShape& h = hall(scene.hall);
  Point p = inside({h.conductor[0], h.conductor[1] + scene.back, scene.height}, h.space);
  if (scene.array == Array::DeccaTree) p[1] = std::max(p[1], 1.5 + kGap);           // its third microphone is in front
  return p;
}

std::vector<Point> seats(const Scene& scene, int players) {
  const double middle = scene.angle * kPi / 180;
  std::vector<Point> out;
  int desks = (players + 1) / 2;
  const int across = static_cast<int>(std::ceil(std::sqrt(double(desks))));
  for (double radius = scene.distance; desks > 0; radius += kRow) {
    // A row is not wider than half a circle: near the conductor there is only room for one or two desks.
    const int here = std::min({desks, across, std::max(1, static_cast<int>(kPi * radius / kDesk))});
    for (int d = 0; d < here; ++d)
      for (int side = -1; side <= 1; side += 2) {
        const int left = players - static_cast<int>(out.size());
        if (left == 0) break;
        const bool alone = left == 1 && side == -1;
        out.push_back(seat(scene, radius, middle + ((d - 0.5 * (here - 1)) * kDesk + (alone ? 0.0 : 0.5 * side * kChair)) / radius));
      }
    desks -= here;
  }
  return out;
}

Placement::Placement(int sources, bool wide, double rate, int longest)
    : sources_(sources), wide_(wide), rate_(rate), fade_(std::max(1, static_cast<int>(kFade * rate))), fed_(sources, longest), tail_(2, longest) {
  playing_ = make(asked_).release();
}

Placement::~Placement() {
  delete next_.load();
  delete done_.load();
  delete playing_;
  delete leaving_;
}

std::unique_ptr<Placement::Place> Placement::make(const Scene& scene) const {
  auto out = std::make_unique<Place>();
  for (int s = 0; s < sources_; ++s) {
    double* pan = out->pan[s];
    if (wide_) pan[s % 2] = 1.0;
    else if (sources_ == 1) pan[0] = pan[1] = 1.0;
    else {
      // From the middle to the sides: those who are left out to save time are at the ends.
      const int at = (sources_ - 1) / 2 + (s % 2 ? (s + 1) / 2 : -(s / 2));
      const double where = kSpread * ((2.0 * at + 1.0) / sources_ - 1.0), a = (where + 1.0) * kPi / 4;
      pan[0] = std::sqrt(2.0) * std::cos(a), pan[1] = std::sqrt(2.0) * std::sin(a);
    }
  }
  if (scene.hall == Hall::None || rate_ < Room::kLowestRate) return out;
  const Space& space = hall(scene.hall).space;
  std::vector<Point> places = seats(scene, wide_ ? 1 : sources_);
  if (wide_) {
    places.push_back(places[0]);
    places[0][0] -= kWidth / 2, places[1][0] += kWidth / 2;
    for (Point& p : places) p = inside(p, space);
  }
  const Point centre = microphonePlace(scene);
  std::vector<Microphone> microphones = vibestrings::microphones(scene.array, centre);
  double nearest = 1e9;
  for (Microphone& m : microphones) {
    m.position = inside(m.position, space);
    // Nobody waits for the way that every sound has to go, wherever the player sits: it would only be a delay under the fingers. It is the
    // same for all the instruments that share these microphones, so that they stay together.
    nearest = std::min(nearest, std::hypot(std::max(0.0, m.position[1] - hall(scene.hall).conductor[1]), m.position[2] - kSeatHeight));
  }
  out->room = std::make_unique<Room>(space, places, microphones, rate_, nearest / 343.3);
  out->gain = kHeadroom * std::sqrt(2.0 / out->room->power(seat(scene, kReference, 0.0)));
  if (wide_) out->gain *= std::sqrt(0.5);
  out->life = static_cast<int>(0.8 * out->room->longestDecay() * rate_);
  return out;
}

void Placement::set(const Scene& scene, bool now) {
  if (scene == asked_) return;
  auto place = make(scene);
  asked_ = scene;
  if (now) {
    delete std::exchange(playing_, place.release());
    delete std::exchange(leaving_, nullptr);
    delete next_.exchange(nullptr);
  } else delete next_.exchange(place.release());
}

/// Adds the sound of one place. in: how much of the players it gets at the first sample, and how much more at each.
void Placement::play(Place& place, const double* const* sources, double* const* out, int n, double in, double step, double from, double to) {
  double* fed[kMostSources];
  for (int s = 0; s < sources_; ++s) {
    fed[s] = fed_[s];
    for (int i = 0; i < n; ++i) fed[s][i] = place.gain * std::min(1.0, std::max(0.0, in + step * i)) * sources[s][i];
  }
  if (place.room) {
    place.room->process(fed, out, n, from, to);
    return;
  }
  for (int s = 0; s < sources_; ++s)
    for (int side = 0; side < 2; ++side)
      if (const double g = place.pan[s][side]; g != 0.0)
        for (int i = 0; i < n; ++i) out[side][i] += g * fed[s][i];
}

void Placement::process(const double* const* sources, double* left, double* right, int n, double wet) {
  std::fill(left, left + n, 0.0);
  std::fill(right, right + n, 0.0);
  if (wet_ < 0.0) wet_ = wet;
  if (next_.load() && !done_.load()) {
    if (!leaving_) {
      leaving_ = playing_;
      playing_ = next_.exchange(nullptr);
      moved_ = 0;
      left_ = fade_ + leaving_->life;
    } else left_ = std::min(left_, std::max(0, fade_ - moved_));      // a third one waits: this one stops sounding first
  }
  double* out[2] = {left, right};
  const double step = 1.0 / fade_;
  if (!leaving_) play(*playing_, sources, out, n, 1.0, 0.0, wet_, wet);
  else {
    const double done = moved_ * step;
    play(*playing_, sources, out, n, done, step, wet_, wet);
    double* old[2] = {tail_[0], tail_[1]};
    for (double* x : old) std::fill(x, x + n, 0.0);
    play(*leaving_, sources, old, n, 1.0 - done, -step, wet_, wet);
    for (int side = 0; side < 2; ++side)
      for (int i = 0; i < n; ++i) out[side][i] += std::min(1.0, std::max(0.0, 1.0 + (left_ - i) * step)) * old[side][i];
    moved_ = std::min(fade_, moved_ + n);
    left_ -= n;
    if (left_ <= -fade_) done_.store(std::exchange(leaving_, nullptr));
  }
  wet_ = wet;
}

}  // namespace vibestrings
