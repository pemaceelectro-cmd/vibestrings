// Where the players sit in a room and where the microphones are, and the change from one such scene to another while the sound goes on.

#pragma once

#include <atomic>
#include <memory>
#include <vector>

#include "Room.h"

namespace vibestrings {

/// Rooms in the order of the menu. Saved in the sessions by their number: add at the end only.
enum class Hall { None, SmallRoom, ChamberHall, ConcertHall, Church, Count };

struct HallShape {
  const char* name;
  Space space;
  double conductor[2];                                 // m, from the left wall and from the stage wall
};
const HallShape& hall(Hall which);

/// What the player chooses. Lengths in m; the angle in degrees, positive to the right of a listener who faces the stage.
struct Scene {
  Hall hall = Hall::None;
  Array array = Array::ORTF;
  double back = 3.0, height = 3.0;                     // microphones: behind the conductor, above the floor
  double angle = 0.0, distance = 3.0;                  // the instrument, seen from the conductor
  bool operator==(const Scene& o) const {
    return hall == o.hall && (hall == Hall::None || (array == o.array && back == o.back && height == o.height && angle == o.angle && distance == o.distance));
  }
};

/// Everything is kept this far from the walls, m.
constexpr double kGap = 0.3;
/// Centre of the array, inside the room.
Point microphonePlace(const Scene& scene);
/// One seat per player, in desks of two, the first row at the distance that was chosen.
std::vector<Point> seats(const Scene& scene, int players);

/// The sources of one instrument, in the scene that was chosen last. "Main" and "audio" threads as in Player.h.
class Placement {
public:
  static constexpr int kMostSources = Room::kMostSources;

  /// sources: the players, or the left and right of a keyboard if `wide`.
  Placement(int sources, bool wide, double rate, int longest);
  ~Placement();
  Placement(const Placement&) = delete;
  Placement& operator=(const Placement&) = delete;

  // --- main: one thread at a time
  /// Prepares the room if the scene is not the one that was last asked for. `now`: no block is running, it is there at once.
  void set(const Scene& scene, bool now = false);
  void tidy() { delete done_.exchange(nullptr); }

  // --- audio
  /// The outputs are replaced. wet: gain of the reflections and of the reverberation.
  void process(const double* const* sources, double* left, double* right, int n, double wet);

private:
  /// A room, or none: then the players are only spread between left and right.
  struct Place {
    std::unique_ptr<Room> room;
    double gain = 1.0;
    double pan[kMostSources][2] = {};
    int life = 0;                                      // samples it is still heard once nobody plays in it
  };
  std::unique_ptr<Place> make(const Scene& scene) const;
  void play(Place& place, const double* const* sources, double* const* out, int n, double in, double step, double from, double to);

  int sources_;
  bool wide_;
  double rate_;
  int fade_;                                           // samples
  Scene asked_;                                        // main
  std::atomic<Place*> next_{nullptr}, done_{nullptr};
  Place *playing_, *leaving_ = nullptr;                // audio
  int moved_ = 0, left_ = 0;                           // samples: of the way into the new place; of the life of the old one, then it fades out
  double wet_ = -1.0;
  Table fed_, tail_;
};

}  // namespace vibestrings
