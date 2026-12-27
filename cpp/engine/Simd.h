// Sums over the modes of a body or the taps of a filter, several values at a time.
//
// These loops take most of the time of the engine, and compilers do not reorder a sum of doubles by themselves. They are written once,
// for a pack of four doubles: AVX2 and FMA where the build allows them, plain C++ elsewhere. Only the last bits depend on it.

#pragma once

#include <cstddef>

#if defined(__AVX2__)
#include <immintrin.h>
#elif defined(_M_X64) || defined(__SSE2__)
#include <emmintrin.h>
#endif

namespace vibestrings {

struct Pack {
  static constexpr int kSize = 4;
#if defined(__AVX2__)
  __m256d x;
  static Pack load(const double* p) { return {_mm256_loadu_pd(p)}; }
  static Pack all(double a) { return {_mm256_set1_pd(a)}; }
  void store(double* p) const { _mm256_storeu_pd(p, x); }
  friend Pack operator+(Pack a, Pack b) { return {_mm256_add_pd(a.x, b.x)}; }
  friend Pack operator-(Pack a, Pack b) { return {_mm256_sub_pd(a.x, b.x)}; }
  friend Pack operator*(Pack a, Pack b) { return {_mm256_mul_pd(a.x, b.x)}; }
  /// a * b + c
  static Pack fma(Pack a, Pack b, Pack c) { return {_mm256_fmadd_pd(a.x, b.x, c.x)}; }
  /// c - a * b
  static Pack less(Pack a, Pack b, Pack c) { return {_mm256_fnmadd_pd(a.x, b.x, c.x)}; }
  bool positive() const { return _mm256_movemask_pd(_mm256_cmp_pd(x, _mm256_setzero_pd(), _CMP_LE_OQ)) == 0; }      // all of them
  double sum() const {
    const __m128d half = _mm_add_pd(_mm256_castpd256_pd128(x), _mm256_extractf128_pd(x, 1));
    return _mm_cvtsd_f64(_mm_add_sd(half, _mm_unpackhi_pd(half, half)));
  }
#else
  double x[4];
  static Pack load(const double* p) { return {{p[0], p[1], p[2], p[3]}}; }
  static Pack all(double a) { return {{a, a, a, a}}; }
  void store(double* p) const { for (int i = 0; i < 4; ++i) p[i] = x[i]; }
  friend Pack operator+(Pack a, Pack b) { for (int i = 0; i < 4; ++i) a.x[i] += b.x[i]; return a; }
  friend Pack operator-(Pack a, Pack b) { for (int i = 0; i < 4; ++i) a.x[i] -= b.x[i]; return a; }
  friend Pack operator*(Pack a, Pack b) { for (int i = 0; i < 4; ++i) a.x[i] *= b.x[i]; return a; }
  static Pack fma(Pack a, Pack b, Pack c) { return a * b + c; }
  static Pack less(Pack a, Pack b, Pack c) { return c - a * b; }
  bool positive() const { return x[0] > 0.0 && x[1] > 0.0 && x[2] > 0.0 && x[3] > 0.0; }
  double sum() const { return (x[0] + x[2]) + (x[1] + x[3]); }
#endif
};

/// Two doubles, for the two axes of a string.
struct Pair {
#if defined(_M_X64) || defined(__SSE2__)
  __m128d x;
  static Pair load(const double* p) { return {_mm_loadu_pd(p)}; }
  static Pair all(double a) { return {_mm_set1_pd(a)}; }
  void store(double* p) const { _mm_storeu_pd(p, x); }
  friend Pair operator+(Pair a, Pair b) { return {_mm_add_pd(a.x, b.x)}; }
  friend Pair operator-(Pair a, Pair b) { return {_mm_sub_pd(a.x, b.x)}; }
  friend Pair operator*(Pair a, Pair b) { return {_mm_mul_pd(a.x, b.x)}; }
#else
  double x[2];
  static Pair load(const double* p) { return {{p[0], p[1]}}; }
  static Pair all(double a) { return {{a, a}}; }
  void store(double* p) const { p[0] = x[0], p[1] = x[1]; }
  friend Pair operator+(Pair a, Pair b) { return {{a.x[0] + b.x[0], a.x[1] + b.x[1]}}; }
  friend Pair operator-(Pair a, Pair b) { return {{a.x[0] - b.x[0], a.x[1] - b.x[1]}}; }
  friend Pair operator*(Pair a, Pair b) { return {{a.x[0] * b.x[0], a.x[1] * b.x[1]}}; }
#endif
};

/// Sum of a[i] b[i].
inline double dot(const double* a, const double* b, int n) {
  Pack s = Pack::all(0.0), t = s;
  int i = 0;
  for (; i + 8 <= n; i += 8) {
    s = Pack::fma(Pack::load(a + i), Pack::load(b + i), s);
    t = Pack::fma(Pack::load(a + i + 4), Pack::load(b + i + 4), t);
  }
  double total = (s + t).sum();
  for (; i < n; ++i) total += a[i] * b[i];
  return total;
}

/// y += g x
inline void addScaled(double* y, const double* x, double g, int n) {
  const Pack gain = Pack::all(g);
  int i = 0;
  for (; i + 4 <= n; i += 4) Pack::fma(gain, Pack::load(x + i), Pack::load(y + i)).store(y + i);
  for (; i < n; ++i) y[i] += g * x[i];
}

/// out[j] = sum of rows[j][i] x[i], for four rows read together.
inline void dot4(const double* const rows[4], const double* x, int n, double* out) {
  Pack s[4] = {Pack::all(0.0), Pack::all(0.0), Pack::all(0.0), Pack::all(0.0)};
  int i = 0;
  for (; i + 4 <= n; i += 4) {
    const Pack y = Pack::load(x + i);
    for (int j = 0; j < 4; ++j) s[j] = Pack::fma(Pack::load(rows[j] + i), y, s[j]);
  }
  for (int j = 0; j < 4; ++j) {
    out[j] = s[j].sum();
    for (int k = i; k < n; ++k) out[j] += rows[j][k] * x[k];
  }
}

/// y += sum of g[j] rows[j], for four rows read together.
inline void addScaled4(double* y, const double* const rows[4], const double* g, int n) {
  const Pack gain[4] = {Pack::all(g[0]), Pack::all(g[1]), Pack::all(g[2]), Pack::all(g[3])};
  int i = 0;
  for (; i + 4 <= n; i += 4) {
    Pack sum = Pack::load(y + i);
    for (int j = 0; j < 4; ++j) sum = Pack::fma(gain[j], Pack::load(rows[j] + i), sum);
    sum.store(y + i);
  }
  for (; i < n; ++i) y[i] += g[0] * rows[0][i] + g[1] * rows[1][i] + g[2] * rows[2][i] + g[3] * rows[3][i];
}

/// The same for the first `count` rows of a table: out = rows x, and y += rows^T g.
template <class Rows>
void project(const Rows& rows, int count, const double* x, int n, double* out) {
  int j = 0;
  for (; j + 4 <= count; j += 4) {
    const double* const four[4] = {rows[j], rows[j + 1], rows[j + 2], rows[j + 3]};
    dot4(four, x, n, out + j);
  }
  for (; j < count; ++j) out[j] = dot(rows[j], x, n);
}
template <class Rows>
void spread(double* y, const Rows& rows, int count, const double* g, int n) {
  int j = 0;
  for (; j + 4 <= count; j += 4) {
    const double* const four[4] = {rows[j], rows[j + 1], rows[j + 2], rows[j + 3]};
    addScaled4(y, four, g + j, n);
  }
  for (; j < count; ++j) addScaled(y, rows[j], g[j], n);
}

}  // namespace vibestrings
