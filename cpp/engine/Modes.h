// The modes of a body or soundboard, in double or in single precision.
//
// They are most of the work of the bowed and keyboard instruments, and floats go twice as fast. What is computed is the change of speed of each mode
// over one sample, not its new speed: the damping and the acceleration that radiates are small differences, which floats would lose.

#pragma once

#include <algorithm>
#include <cmath>

#include "Numeric.h"
#include "Simd.h"

namespace vibestrings {

/// Modes of the body, discretized: v' = cv v - cq q + cf (f + f before).
struct Body {
  int modes = 0;
  const double *cv = nullptr, *cq = nullptr, *cf = nullptr;
  const double *radiation = nullptr, *velocityRadiation = nullptr, *side = nullptr;      // side: [2, mode], or none
};

template <class T>
class Modes {
public:
  void prepare(const Body& body, int ports, double fs) {
    const auto n = static_cast<std::size_t>(body.modes);
    count = body.modes;
    half_ = static_cast<T>(0.5 / fs);
    for (BufferOf<T>* x : {&q, &v, &before, &change_, &free, &pushed, &keep_, &spring_, &give_, &radiation_, &late_}) x->assign(n, T(0));
    side_.assign(body.side ? 2 * n : 0, T(0));
    shares.resize(ports, count);
    for (std::size_t k = 0; k < n; ++k) {
      radiation_[k] = static_cast<T>(body.radiation[k] * fs);
      late_[k] = static_cast<T>(body.velocityRadiation[k]);
      if (body.side) side_[k] = static_cast<T>(body.side[k] * fs), side_[n + k] = static_cast<T>(body.side[n + k]);
    }
    load(body);
  }
  /// The coefficients, which may change between two blocks.
  void load(const Body& body) {
    for (std::size_t k = 0; k < keep_.size(); ++k) {
      keep_[k] = static_cast<T>(body.cv[k] - 1.0);
      spring_[k] = static_cast<T>(body.cq[k]);
      give_[k] = static_cast<T>(body.cf[k]);
    }
  }
  void clear() {
    for (BufferOf<T>* x : {&q, &v, &before}) std::fill(x->begin(), x->end(), T(0));
  }
  /// A static force more on the body, `share` of it on each mode.
  void lean(const double* share, double f) {
    for (std::size_t k = 0; k < q.size(); ++k) {
      const double push = share[k] * f;
      q[k] += static_cast<T>(push * 2.0 * give_[k] / spring_[k]);
      before[k] += static_cast<T>(push);
    }
  }
  bool still(double most) const {
    return std::all_of(v.begin(), v.end(), [most](T x) { return std::abs(x) < most; });
  }

  /// First half of a sample: `free`, the speed of each mode if no new force comes.
  void begin() {
    using P = PackOf<T>;
    int k = 0;
    for (; k + P::kSize <= count; k += P::kSize) {
      const P old = P::load(v.data() + k);
      const P x = P::fma(P::load(give_.data() + k), P::load(before.data() + k), P::load(keep_.data() + k) * old - P::load(spring_.data() + k) * P::load(q.data() + k));
      x.store(change_.data() + k);
      (old + x).store(free.data() + k);
    }
    for (auto m = static_cast<std::size_t>(k); m < q.size(); ++m) {
      change_[m] = keep_[m] * v[m] - spring_[m] * q[m] + give_[m] * before[m];
      free[m] = v[m] + change_[m];
    }
  }
  /// Second half, under the forces `pushed`. Returns what the modes radiate; `across`: what the two microphones do not have in common.
  double end(double* across) {
    using P = PackOf<T>;
    const P half = P::all(T(0.5)), step = P::all(half_);
    P rad = P::all(T(0)), late = rad, side = rad;
    const std::size_t n = q.size();
    if (side_.empty()) across = nullptr;
    int k = 0;
    for (; k + P::kSize <= count; k += P::kSize) {
      const P f = P::load(pushed.data() + k), old = P::load(v.data() + k);
      const P change = P::fma(P::load(give_.data() + k), f, P::load(change_.data() + k)), now = old + change, sum = now + old, mean = half * sum;
      rad = P::fma(P::load(radiation_.data() + k), change, rad);
      late = P::fma(P::load(late_.data() + k), mean, late);
      if (across) side = P::fma(P::load(side_.data() + k), change, P::fma(P::load(side_.data() + n + k), mean, side));
      P::fma(step, sum, P::load(q.data() + k)).store(q.data() + k);
      now.store(v.data() + k);
      f.store(before.data() + k);
    }
    double r = rad.sum() + late.sum(), a = side.sum();
    for (auto m = static_cast<std::size_t>(k); m < n; ++m) {
      const T change = change_[m] + give_[m] * pushed[m], now = v[m] + change, mean = T(0.5) * (now + v[m]);
      r += radiation_[m] * change + late_[m] * mean;
      if (across) a += side_[m] * change + side_[n + m] * mean;
      q[m] += half_ * (now + v[m]);
      v[m] = now;
      before[m] = pushed[m];
    }
    if (across) *across = a;
    return r;
  }

  int count = 0;
  TableOf<T> shares;                         // [port or place, mode]
  BufferOf<T> q, v, before, free, pushed;    // before: the force of the sample before

private:
  BufferOf<T> change_, keep_, spring_, give_, radiation_, late_, side_;
  T half_ = T(0);
};

}  // namespace vibestrings
