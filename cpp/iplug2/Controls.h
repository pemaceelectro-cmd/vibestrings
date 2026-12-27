// The controls of the window, drawn with the colours of the desktop program.

#pragma once

#include <functional>
#include <string>
#include <vector>

#include "IControl.h"

namespace controls {

using namespace iplug;
using namespace igraphics;

/// Knob, name above and value below. A click on the value types it; a double click gives back the default.
class Knob final : public IKnobControlBase {
public:
  Knob(const IRECT& bounds, int param, const char* label, const char* help);
  void Draw(IGraphics& g) override;
  void OnResize() override;
  void OnMouseDown(float x, float y, const IMouseMod& mod) override;
  IRECT GetKnobDragBounds() override { return ring_; }

private:
  std::string label_;
  IRECT ring_, value_;
};

/// A box with a text that opens a list. The list is asked for each time.
class Menu final : public IControl {
public:
  Menu(const IRECT& bounds, const char* label, const char* help, std::function<std::string()> shown,
       std::function<std::vector<std::string>()> items, std::function<void(int)> chosen);
  void Draw(IGraphics& g) override;
  bool IsDirty() override;
  void OnMouseDown(float x, float y, const IMouseMod& mod) override;
  void OnPopupMenuSelection(IPopupMenu* menu, int index) override;

private:
  std::string label_, last_;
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
