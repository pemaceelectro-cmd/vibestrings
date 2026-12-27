// What a plug-in needs around an engine: instruments that change while the host plays, controls moved from any thread, the load.
// Knows nothing of iPlug2, so that it is tested without it.
//
// Two kinds of threads. "Main": those that may wait, such as the one of the window; the host can call from several, which take turns here.
// "Audio": the one that calls midi() and process(); there no memory is taken or given back, and nothing waits.

#pragma once

#include <array>
#include <atomic>
#include <limits>
#include <memory>
#include <mutex>
#include <vector>

#include "Engine.h"
#include "Midi.h"

namespace vibestrings {

class Player {
public:
  static constexpr int kControls = 7, kMostSwitch = 16;

  Player();
  ~Player();
  Player(const Player&) = delete;
  Player& operator=(const Player&) = delete;

  // --- main

  /// Plays this instrument from the next block on; the one before fades out. Throws if the rate cannot be used. Null: silence.
  void use(std::shared_ptr<const Instrument> instrument);
  /// Before the first block, and whenever the host changes the rate or its longest block. No block may be running then.
  /// The same values again only stop the sound, and take no memory.
  void prepare(double rate, int longest);
  std::shared_ptr<const Instrument> instrument() const;
  int latency() const { return latency_.load(); }                    // samples of the host
  /// Gives back the memory of the engines that no longer play. Call it now and then.
  void tidy();

  // --- any thread

  /// Controls by their value from 0 to 1; dynamics below 0: the level follows the velocity.
  void setControl(Control what, double value) { controls_[index(what)].store(value); }
  double control(Control what) const { return controls_[index(what)].load(); }
  void setArticulation(Articulation what) { articulation_.store(static_cast<int>(what)); }
  Articulation articulation() const { return static_cast<Articulation>(articulation_.load()); }
  void setGain(double gain) { gain_.store(gain); }
  void setBendRange(double semitones) { bendRange_.store(semitones); }
  /// Knobs of an electric instrument, from 0 to 1, and a position of its switch.
  void setTone(double x) { tone_.store(x); }
  void setKnob(double x) { knob_.store(x); }
  void setPosition(int x) { position_.store(x); }
  void setLevel(int pickup, double x) { levels_[static_cast<std::size_t>(pickup)].store(x); }
  /// Every note stops at the start of the next block.
  void stop() { stop_.store(true); }
  /// An offline render has all the time it needs: no string is left out then.
  void setOffline(bool yes) { offline_.store(yes); }
  /// True once after MIDI moved a control or the articulation: the window can then show the new value.
  bool movedByMidi() { return moved_.exchange(false); }

  double load() const { return load_.load(); }                       // share of the real time, over the last blocks
  int sounding() const { return sounding_.load(); }                  // strings
  int refused() const { return refused_.load(); }                    // notes that no hand could play
  int faults() const { return faults_.load(); }                      // restarts of the instrument

  // --- audio

  /// A MIDI message for the next block. offset: samples of the host from its start.
  void midi(int offset, int status, int first, int second);
  /// The outputs are replaced.
  void process(double* left, double* right, int frames);

private:
  /// An engine and what is only read by the audio thread while it plays.
  struct Seat {
    Seat(std::shared_ptr<const Instrument> i, double rate, int longest);
    std::shared_ptr<const Instrument> instrument;
    MidiMap map;
    Engine engine;
    std::vector<double> left, right;                                 // to add to what fades out
    std::array<double, kControls> given;                             // controls as the engine has them; NaN: not yet
    int articulation = -1;
  };
  struct Message {
    int offset, status, first, second;
  };

  static std::size_t index(Control x) { return static_cast<std::size_t>(x); }
  void replace(std::unique_ptr<Seat> seat);
  void feed(Seat& seat);
  void release();
  void render(Seat& seat, double* left, double* right, int frames);

  mutable std::mutex main_;                                          // never taken by the audio thread
  std::shared_ptr<const Instrument> instrument_;
  double rate_ = 48000.0;
  int longest_ = 0;
  std::atomic<int> latency_{0};

  std::atomic<Seat*> next_{nullptr}, done_{nullptr};                 // to the audio thread, and back from it
  std::atomic<bool> silence_{false};                                 // the instrument was taken away
  Seat* playing_ = nullptr;                                          // audio

  std::array<std::atomic<double>, kControls> controls_;
  std::atomic<int> articulation_{0}, position_{-1};
  std::atomic<double> gain_{1.0}, bendRange_{2.0}, tone_{1.0}, knob_{1.0};
  std::array<std::atomic<double>, kMostPickups> levels_;
  std::atomic<bool> stop_{false}, moved_{false}, offline_{false};
  std::atomic<double> load_{0.0};
  std::atomic<int> sounding_{0}, refused_{0}, faults_{0};

  std::vector<Message> messages_;                                    // audio
  double midiVolume_ = 1.0, smoothLoad_ = 0.0, bend_ = 0.0;          // audio
};

}  // namespace vibestrings
