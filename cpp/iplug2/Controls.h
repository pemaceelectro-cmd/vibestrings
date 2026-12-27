// The controls of the window, drawn with the colours of the desktop program.

#pragma once

#include <functional>
#include <memory>
#include <string>
#include <vector>

#include "IControl.h"

namespace controls {

using namespace iplug;
using namespace igraphics;

/// Which MIDI controller moves a parameter: asked and changed by the menu of the right click.
class Controllers {
public:
  static constexpr int kNone = -1;
  virtual ~Controllers() = default;
  virtual int Chosen(int param) const = 0;                           // by the player; kNone: the usual one
  virtual int Usual(int param) const = 0;                            // kNone: the parameter has none
  virtual void Choose(int param, int controller) = 0;                // kNone: back to the usual one
  virtual bool Learning(int param) const = 0;
  virtual void Learn(int param, bool yes) = 0;
};

/// The menu of the right click on a control, and what the control says of its controller.
class ControllerMenu {
public:
  static constexpr int kValue = 1000;                                // says that a menu of the control is this one

  ControllerMenu(IControl& owner, Controllers& controllers, int param) : owner_(owner), controllers_(controllers), param_(param) {}
  /// With the entries of the host where it has some. tellHost: the control holds the parameter, whose gesture IGraphics has begun.
  void Open(float x, float y, bool tellHost);
  void Fill(IPopupMenu& menu) const;
  void Pick(int item, const IRECT& entry);
  void Typed(const char* text);
  bool Learning() const { return controllers_.Learning(param_); }
  /// Empty where the usual controller holds.
  std::string Note() const;

private:
  enum Items { kTitle, kLearn, kType, kBack };
  bool OpenInHost(float x, float y);
  IControl& owner_;
  Controllers& controllers_;
  int param_;
  IPopupMenu menu_;
};

/// Knob, name above and value below. A click on the value types it; a double click gives back the default;
/// a right click chooses the MIDI controller.
class Knob final : public IKnobControlBase {
public:
  Knob(const IRECT& bounds, int param, const char* label, const char* help, Controllers& controllers);
  void Draw(IGraphics& g) override;
  bool IsDirty() override;
  void OnResize() override;
  void OnMouseDown(float x, float y, const IMouseMod& mod) override;
  void OnPopupMenuSelection(IPopupMenu* menu, int index) override;
  void CreateContextMenu(IPopupMenu& menu) override { controller_.Fill(menu); }
  void OnContextSelection(int item) override { controller_.Pick(item, value_); }
  void OnTextEntryCompletion(const char* text, int index) override;
  IRECT GetKnobDragBounds() override { return ring_; }

private:
  std::string label_, note_;
  ControllerMenu controller_;
  IRECT ring_, value_;
};

/// A box with a text that opens a list. The list is asked for each time. With a parameter, a right click chooses its MIDI controller.
class Menu final : public IControl {
public:
  Menu(const IRECT& bounds, const char* label, const char* help, std::function<std::string()> shown,
       std::function<std::vector<std::string>()> items, std::function<void(int)> chosen,
       Controllers* controllers = nullptr, int param = kNoParameter);
  void Draw(IGraphics& g) override;
  bool IsDirty() override;
  void OnMouseDown(float x, float y, const IMouseMod& mod) override;
  void OnPopupMenuSelection(IPopupMenu* menu, int index) override;
  void CreateContextMenu(IPopupMenu& menu) override;
  void OnContextSelection(int item) override;
  void OnTextEntryCompletion(const char* text, int index) override;

private:
  IRECT Box() const;
  std::string label_, last_, note_;
  std::unique_ptr<ControllerMenu> controller_;
  std::function<std::string()> shown_;
  std::function<std::vector<std::string>()> items_;
  std::function<void(int)> chosen_;
  IPopupMenu menu_;
};

class Button final : public IControl {
public:
  Button(const IRECT& bounds, const char* label, const char* help, std::function<void()> pressed, bool strong = false);
  void Draw(IGraphics& g) override;
  void OnMouseDown(float x, float y, const IMouseMod& mod) override;

private:
  std::string label_;
  std::function<void()> pressed_;
  bool strong_;
};

/// A line of text that follows what the plug-in says.
class Live final : public IControl {
public:
  struct Line {
    std::string text;
    bool error = false;
    bool operator!=(const Line& other) const { return text != other.text || error != other.error; }
  };
  Live(const IRECT& bounds, const IText& style, std::function<Line()> say);
  void Draw(IGraphics& g) override;
  bool IsDirty() override;

private:
  std::function<Line()> say_;
  Line line_;
};

}  // namespace controls
