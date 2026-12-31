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

#include "Assignments.h"
#include "Engine.h"
#include "Midi.h"

namespace vibestrings {

class Player {
public:
  static constexpr int kControls = 7, kMostSwitch = 16;
  static constexpr double kLowest = -60.0, kHighest = 12.0;           // dB, volume; the lowest is silence
  static constexpr double kMostBend = 2.0;                            // semitones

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
  /// Brings the room and the players to what the settings ask for. Call it now and then; an offline render does it by itself.
  void refresh();

  // --- any thread

  /// Controls by their value from 0 to 1; dynamics below 0: the level follows the velocity.
  void setControl(Control what, double value) { controls_[index(what)].store(value); }
  double control(Control what) const { return controls_[index(what)].load(); }
  void setArticulation(Articulation what) { articulation_.store(static_cast<int>(what)); }
  Articulation articulation() const { return static_cast<Articulation>(articulation_.load()); }
  void setVolume(double decibels) { volume_.store(decibels); }
  double volume() const { return volume_.load(); }
  void setBendRange(double semitones) { bendRange_.store(semitones); }
  double bendRange() const { return bendRange_.load(); }
  /// Knobs of an electric instrument, from 0 to 1, and a position of its switch.
  void setTone(double x) { tone_.store(x); }
  double tone() const { return tone_.load(); }
  void setKnob(double x) { knob_.store(x); }
  double knob() const { return knob_.load(); }
  void setPosition(int x) { position_.store(x); }
  int position() const { return position_.load(); }
  void setLevel(int pickup, double x) { levels_[static_cast<std::size_t>(pickup)].store(x); }
  double level(int pickup) const { return levels_[static_cast<std::size_t>(pickup)].load(); }
  /// The settings from Hall on, in the units of their range.
  void set(Setting what, double x) { numbers_[number(what)].store(std::min(rangeOf(what).high, std::max(rangeOf(what).low, x))); }
  double get(Setting what) const { return numbers_[number(what)].load(); }
  Scene scene() const;
  /// The controllers that the player chose.
  Assignments& assignments() { return assignments_; }
  const Assignments& assignments() const { return assignments_; }
  /// Every note stops at the start of the next block.
  void stop() { stop_.store(true); }
  /// An offline render has all the time it needs: no string is left out then.
  void setOffline(bool yes) { offline_.store(yes); }
  /// The settings that MIDI moved since the last call, one bit each (see Setting): the window can then show the new values.
  unsigned movedByMidi() { return moved_.exchange(0u); }

  double load() const { return load_.load(); }                       // share of the real time, over the last blocks
  int sounding() const { return sounding_.load(); }                  // strings
  int refused() const { return refused_.load(); }                    // notes that no hand could play
  int faults() const { return faults_.load(); }                      // restarts of the instrument
  int playing() const { return people_.load(); }                     // players; fewer than chosen if the computer cannot follow

  // --- audio

  /// A MIDI message for the next block. offset: samples of the host from its start.
  void midi(int offset, int status, int first, int second);
  /// The outputs are replaced.
  void process(double* left, double* right, int frames);

private:
  /// An engine and what is only read by the audio thread while it plays.
  struct Seat {
    Seat(std::shared_ptr<const Instrument> i, double rate, int longest, int players, double amount, int person, const Scene& scene);
    std::shared_ptr<const Instrument> instrument;
    MidiMap map;
    int players;
    double amount;                                                   // how human they are
    int person;                                                      // their seed
    Section section;
    Placement placement;
    std::vector<double> left, right;                                 // to add to what fades out
    std::array<double, kControls> given;                             // controls as the engine has them; NaN: not yet
    int articulation = -1, device = 0;
  };
  struct Message {
    int offset, status, first, second;
  };

  static std::size_t index(Control x) { return static_cast<std::size_t>(x); }
  static std::size_t number(Setting x) { return static_cast<std::size_t>(static_cast<int>(x) - kFirstNumber); }
  /// The instrument that must sound: with its mute if the setting asks for it.
  std::shared_ptr<const Instrument> wanted(const std::shared_ptr<const Instrument>& instrument) const;
  std::unique_ptr<Seat> make(const std::shared_ptr<const Instrument>& instrument) const;
  void replace(std::unique_ptr<Seat> seat);
  void feed(Seat& seat);
  bool assigned(Seat& seat, const Message& m);
  bool replaced(const Seat& seat, Setting x) const { return assignments_.of(x) != Assignments::kUsual && has(*seat.instrument, x); }
  void move(Seat& seat, int offset, Setting what, double x);
  void tell(Setting x) { moved_.fetch_or(1u << static_cast<int>(x)); }
  void release();
  void sound(Seat& seat, double* left, double* right, int frames, double from, double to);
  void render(Seat& seat, double* left, double* right, int frames);

  mutable std::mutex main_;                                          // never taken by the audio thread
  std::shared_ptr<const Instrument> instrument_;
  double rate_ = 48000.0;
  int longest_ = 0;
  std::atomic<int> latency_{0};

  Seat* newest_ = nullptr;                                           // the last one that was made: it is `next_` or `playing_`
  std::atomic<Seat*> next_{nullptr}, done_{nullptr};                 // to the audio thread, and back from it
  std::atomic<bool> silence_{false};                                 // the instrument was taken away
  Seat* playing_ = nullptr;                                          // audio

  std::array<std::atomic<double>, kControls> controls_;
  std::atomic<int> articulation_{0}, position_{-1};
  std::atomic<double> volume_{0.0}, bendRange_{kMostBend}, tone_{1.0}, knob_{1.0};
  std::array<std::atomic<double>, kMostPickups> levels_;
  std::array<std::atomic<double>, kNumbers> numbers_;
  Assignments assignments_;
  std::atomic<unsigned> moved_{0u};
  std::atomic<bool> stop_{false}, offline_{false};
  std::atomic<double> load_{0.0};
  std::atomic<int> sounding_{0}, refused_{0}, faults_{0}, people_{0};

  std::vector<Message> messages_;                                    // audio
  double midiVolume_ = 1.0, reached_ = -1.0, smoothLoad_ = 0.0, steadyLoad_ = 0.0, bend_ = 0.0;          // audio
};

}  // namespace vibestrings
