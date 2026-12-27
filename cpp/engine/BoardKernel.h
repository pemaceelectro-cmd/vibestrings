// One stiff string above a fingerboard, on a grid of points: the "mwah" of a fretless bass, and slap. Port of
// python/vibestrings/dsp/board_kernel.py, where the physics is explained, at one step per sample.
//
// Points are counted from the stop (0) to the bridge (n). The stop can move: the points stay evenly spread between it and the bridge.

#pragma once

#include <vector>

#include "Contact.h"
#include "Numeric.h"

namespace vibestrings {

inline constexpr int kRelaxations = 6;

/// Coefficients of a string for a few neighbouring stops.
struct Grid {
  int cells = 0, points = 0;                 // points: of the table of lengths
  double tension = 0.0, stiffness = 0.0, air = 0.0, inner = 0.0;
  const double* share = nullptr;             // [open or stopped, relaxation]
  const double *cents = nullptr, *lengths = nullptr;
  explicit operator bool() const { return cells > 0; }
  double length(double at) const { return interpolate(at, cents, lengths, points); }
};

/// What does not change while a string plays.
struct BoardString {
  std::vector<Grid> grids;                   // per range of stops
  double density = 0.0, axial = 0.0, impedance = 0.0, openLength = 0.0;
  const double* keep = nullptr;              // of each relaxation, per step
  const double* board = nullptr;             // open length, end from the bridge, height at the nut and at the bridge, hollow
  double hardness = 0.0, friction = 0.0, fretHardness = 0.0, below = 0.0;
  const double* frets = nullptr;
  int fretCount = 0;
  int modes = 0;
  const double *cv = nullptr, *cq = nullptr, *cf = nullptr, *ports = nullptr;      // ports [mode, axis]
  int reads = 0, rows = 0;
  const double *readPlace = nullptr, *readShare = nullptr;      // places of the coils; [read, (row, share)]
};

struct BoardGesture {
  double normal[2] = {1.0, 0.0}, speed = 0.0;      // speed: of the finger that pulls, or of the thumb, which changes
  ContactLaw law;
  double force = 0.0, releaseSamples = 1.0;        // force: at the release; for a thumb, its mass in kg
};

class BoardKernel {
public:
  void prepare(const BoardString& string, double fs);
  void clear();
  void use(int set);                         // another range of stops: the string keeps its shape and its speed

  /// length, end[axis], stopped: per sample. out [2 row + axis]: speeds are added to it.
  void run(int n, const double* length, const bool* stopped, const double* const end[2], double place, double touchPlace, Table& out);

  const BoardString& string() const { return *string_; }
  const Grid& grid() const { return string_->grids[static_cast<std::size_t>(set_)]; }

  // State, written by the gestures between two blocks
  // lag: strains followed by each relaxation, over (1 - keep) / 2
  Buffer u[2], old[2], lapOld[2], lag[2][kRelaxations];
  Stage stage = Stage::Idle;
  double pressed = 0.0, pressedSpeed = 0.0, fade = 0.0;
  double hand = 0.0, handTarget = 0.0, touch = 0.0, touchTarget = 0.0;
  BoardGesture gesture;
  Diagnostics diagnostics;
  long long hits = 0;

private:
  int clearances(double length);
  void advance(int axis, const double* share, double c1, double c2, double air, double inner);

  const BoardString* string_ = nullptr;
  double fs_ = 0.0;
  int set_ = 0;
  Buffer lap_, clear_, spare_, followed_, q_, v_, force_, before_;
};

}  // namespace vibestrings
