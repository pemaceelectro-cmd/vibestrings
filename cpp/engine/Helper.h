// A second thread that takes a share of the strings, when they do not depend on each other.
//
// The thread of the sound never depends on its being awake: both take the tasks one by one from the same list, and the thread of the sound
// computes alone what nobody has taken. It only waits for a task that the helper has already begun. It takes no lock and no memory.

#pragma once

#include <atomic>
#include <condition_variable>
#include <cstdint>
#include <mutex>
#include <thread>

namespace vibestrings {

class Helper {
public:
  using Task = void (*)(void* what, int index);

  /// To be made and destroyed away from the thread of the sound.
  Helper();
  ~Helper();
  Helper(const Helper&) = delete;
  Helper& operator=(const Helper&) = delete;

  /// task(what, 0 to count - 1), each once, on this thread and on the helper. Back when all are done. count: 255 at most.
  void run(int count, Task task, void* what);

  /// Is there a second core to use?
  static bool useful() { return std::thread::hardware_concurrency() > 1; }

private:
  void live();
  bool work();
  static bool left(std::uint64_t list) { return (list & 0xFF) < (list >> 8 & 0xFF); }

  // Number of the list, tasks in it (8 bits), next task (8 bits). Taking a task is adding 1 to the very value that was read: a helper that
  // comes late cannot take a task of another list than the one it saw.
  std::atomic<std::uint64_t> list_{0};
  std::atomic<int> done_{0};
  std::atomic<bool> asleep_{false}, quit_{false};
  Task task_ = nullptr;                                // these two are read only by who has taken a task, and do not change until it is done
  void* what_ = nullptr;
  std::mutex mutex_;
  std::condition_variable wake_;
  std::thread thread_;
};

}  // namespace vibestrings
