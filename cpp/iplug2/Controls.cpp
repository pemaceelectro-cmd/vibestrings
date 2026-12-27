#include "Controls.h"

#include <algorithm>
#include <utility>

#include "IGraphics.h"
#include "Theme.h"

namespace controls {

namespace {

constexpr float kRow = 18.f, kRound = 3.f, kFrom = -135.f, kTo = 135.f;       // degrees from the top

/// The text cut with dots so that it fits.
std::string fitted(IGraphics& g, const IText& style, std::string text, float width) {
  IRECT size;
  const auto wide = [&](const std::string& x) {
    size = IRECT();
    g.MeasureText(style, x.c_str(), size);
    return size.W() > width;
  };
  if (!wide(text)) return text;
  while (!text.empty() && wide(text + "...")) {
    do text.pop_back();
    while (!text.empty() && (static_cast<unsigned char>(text.back()) & 0xC0) == 0x80);       // never half a letter
    if (!text.empty() && (static_cast<unsigned char>(text.back()) & 0xC0) == 0xC0) text.pop_back();
  }
  return text + "...";
}

}  // namespace

// --- knob

Knob::Knob(const IRECT& bounds, int param, const char* label, const char* help) : IKnobControlBase(bounds, param), label_(label) {
  SetTooltip(help);
}

void Knob::OnResize() {
  value_ = mRECT.GetFromBottom(kRow);
  const IRECT area = mRECT.GetReducedFromTop(kRow + 2.f).GetReducedFromBottom(kRow + 2.f);
  const float d = std::min(area.W(), area.H());
  ring_ = area.GetCentredInside(d, d);
  SetTargetRECT(mRECT);
  SetDirty(false);
}

void Knob::Draw(IGraphics& g) {
  g.DrawText(theme::Text(theme::kDim, EAlign::Center, 13.f), label_.c_str(), mRECT.GetFromTop(kRow));
  const float x = ring_.MW(), y = ring_.MH(), r = 0.5f * ring_.W() - 3.f;
  const float angle = kFrom + static_cast<float>(GetValue()) * (kTo - kFrom);
  g.FillCircle(mMouseIsOver ? theme::kEdge : theme::kField, x, y, r - 5.f);
  g.DrawArc(theme::kField, x, y, r, kFrom, kTo, nullptr, 4.f);
  g.DrawArc(theme::kAccent, x, y, r, kFrom, angle, nullptr, 4.f);
  g.DrawRadialLine(theme::kText, x, y, angle, 0.3f * r, r - 7.f, nullptr, 2.f);
  WDL_String shown;
  if (const IParam* param = GetParam()) param->GetDisplayWithLabel(shown);
  g.FillRoundRect(theme::kField, value_.GetHPadded(-6.f), kRound);
  g.DrawText(theme::Text(theme::kText, EAlign::Center, 13.f), shown.Get(), value_);
}

void Knob::OnMouseDown(float x, float y, const IMouseMod& mod) {
  if (value_.Contains(x, y) && !mod.R) {
    PromptUserInput(value_);
    return;
  }
  IKnobControlBase::OnMouseDown(x, y, mod);
}

// --- menu

Menu::Menu(const IRECT& bounds, const char* label, const char* help, std::function<std::string()> shown,
           std::function<std::vector<std::string>()> items, std::function<void(int)> chosen)
    : IControl(bounds), label_(label), shown_(std::move(shown)), items_(std::move(items)), chosen_(std::move(chosen)) {
  SetTooltip(help);
}

bool Menu::IsDirty() {
  if (shown_() != last_) SetDirty(false);
  return IControl::IsDirty();
}

void Menu::Draw(IGraphics& g) {
  last_ = shown_();
  IRECT box = mRECT;
  if (!label_.empty()) {
    g.DrawText(theme::Text(theme::kDim, EAlign::Near, 13.f), label_.c_str(), mRECT.GetFromTop(kRow));
    box = mRECT.GetReducedFromTop(kRow + 2.f);
  }
  g.FillRoundRect(theme::kField, box, kRound);
  g.DrawRoundRect(mMouseIsOver ? theme::kAccent : theme::kEdge, box.GetPadded(-0.5f), kRound);
  const float x = box.R - 13.f, y = box.MH();
  g.FillTriangle(theme::kAccent, x - 4.f, y - 2.f, x + 4.f, y - 2.f, x, y + 3.f);
  const IRECT inside = box.GetReducedFromLeft(8.f).GetReducedFromRight(24.f);
  g.DrawText(theme::Text(), fitted(g, theme::Text(), last_, inside.W()).c_str(), inside);
}

void Menu::OnMouseDown(float, float, const IMouseMod&) {
  menu_.Clear();
  const std::string now = shown_();
  int index = 0;
  for (const auto& item : items_()) {
    menu_.AddItem(item.c_str());
    if (item == now) menu_.CheckItem(index, true);
    ++index;
  }
  if (menu_.NItems()) GetUI()->CreatePopupMenu(*this, menu_, label_.empty() ? mRECT : mRECT.GetReducedFromTop(kRow + 2.f));
}

void Menu::OnPopupMenuSelection(IPopupMenu* menu, int) {
  if (menu && menu->GetChosenItemIdx() >= 0) chosen_(menu->GetChosenItemIdx());
  SetDirty(false);
}

// --- button

Button::Button(const IRECT& bounds, const char* label, const char* help, std::function<void()> pressed, bool strong)
    : IControl(bounds), label_(label), pressed_(std::move(pressed)), strong_(strong) {
  SetTooltip(help);
}

void Button::Draw(IGraphics& g) {
  g.FillRoundRect(strong_ ? (mMouseIsOver ? theme::kText : theme::kAccent) : (mMouseIsOver ? theme::kEdge : theme::kPanel), mRECT, kRound);
  g.DrawText(theme::Text(strong_ ? theme::kDark : theme::kText, EAlign::Center), label_.c_str(), mRECT);
}

void Button::OnMouseDown(float, float, const IMouseMod& mod) {
  if (!mod.R) pressed_();
}

// --- text

Live::Live(const IRECT& bounds, const IText& style, std::function<Line()> say) : IControl(bounds), say_(std::move(say)) {
  mText = style;
  mIgnoreMouse = true;
}

bool Live::IsDirty() {
  if (say_() != line_) SetDirty(false);
  return IControl::IsDirty();
}

void Live::Draw(IGraphics& g) {
  line_ = say_();
  IText style = mText;
  if (line_.error) style.mFGColor = theme::kError;
  g.DrawText(style, fitted(g, style, line_.text, mRECT.W()).c_str(), mRECT);
}

}  // namespace controls
