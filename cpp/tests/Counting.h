// Counts the memory that this thread takes. To be included in one file of a test.

#pragma once

#include <cstdlib>
#include <new>
#if defined(_WIN32)
#include <malloc.h>
#endif

static thread_local long long taken = 0;               // and gives back

static void* take(std::size_t size, std::size_t align) {
  ++taken;
#if defined(_WIN32)
  void* p = _aligned_malloc(size ? size : 1, align);
#else
  void* p = std::aligned_alloc(align, (size + align) / align * align);
#endif
  if (!p) throw std::bad_alloc();
  return p;
}
static void give(void* p) {
  if (p) ++taken;
#if defined(_WIN32)
  _aligned_free(p);
#else
  std::free(p);
#endif
}
void* operator new(std::size_t n) { return take(n, 16); }
void* operator new[](std::size_t n) { return take(n, 16); }
void* operator new(std::size_t n, std::align_val_t a) { return take(n, static_cast<std::size_t>(a)); }
void* operator new[](std::size_t n, std::align_val_t a) { return take(n, static_cast<std::size_t>(a)); }
void* operator new[](std::size_t n, std::align_val_t a, const std::nothrow_t&) noexcept { return take(n, static_cast<std::size_t>(a)); }
void operator delete(void* p) noexcept { give(p); }
void operator delete[](void* p) noexcept { give(p); }
void operator delete(void* p, std::size_t) noexcept { give(p); }
void operator delete[](void* p, std::size_t) noexcept { give(p); }
void operator delete(void* p, std::align_val_t) noexcept { give(p); }
void operator delete[](void* p, std::align_val_t) noexcept { give(p); }
void operator delete(void* p, std::size_t, std::align_val_t) noexcept { give(p); }
void operator delete[](void* p, std::size_t, std::align_val_t) noexcept { give(p); }
void operator delete[](void* p, std::align_val_t, const std::nothrow_t&) noexcept { give(p); }
