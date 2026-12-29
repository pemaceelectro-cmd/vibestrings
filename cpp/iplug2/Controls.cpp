#include "Controls.h"

#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <utility>

#include "IGraphics.h"
#include "IPlug_include_in_plug_hdr.h"
#include "Theme.h"

namespace controls {

namespace {

constexpr float kRow = 18.f, kRound = 3.f, kFrom = -135.f, kTo = 135.f;       // degrees from the top
const IBlend kFaded(EBlend::Default, 0.65f);                                  // over a control that changes nothing now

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

// --- MIDI controller

void ControllerMenu::Fill(IPopupMenu& menu) const {
  const int chosen = controllers_.Chosen(param_), usual = controllers_.Usual(param_);
  const auto named = [](int controller) { return "CC " + std::to_string(controller); };
  const std::string now = chosen != Controllers::kNone ? named(chosen) : usual != Controllers::kNone ? named(usual) + " (usual)" : "none";
  const std::string back = usual != Controllers::kNone ? "Back to " + named(usual) : "Remove the controller";
  menu.AddItem(("MIDI controller: " + now).c_str(), -1, IPopupMenu::Item::kDisabled);
  menu.AddItem(Learning() ? "Cancel MIDI learn" : "MIDI learn");
  menu.AddItem("Assign CC (0 to 119)...");
  menu.AddItem(back.c_str(), -1, chosen != Controllers::kNone ? IPopupMenu::Item::kNoFlags : IPopupMenu::Item::kDisabled);
}

void ControllerMenu::Open(float x, float y, bool tellHost) {
  if (OpenInHost(x, y)) {
    if (tellHost) owner_.GetDelegate()->EndInformHostOfParamChangeFromUI(param_);
    return;
  }
  menu_.Clear();
  Fill(menu_);
  owner_.GetUI()->CreatePopupMenu(owner_, menu_, x, y, kValue);      // ends the gesture itself
}

/// Not all the hosts have a menu to add to; IGraphics would then show nothing.
bool ControllerMenu::OpenInHost([[maybe_unused]] float x, [[maybe_unused]] float y) {
#if defined VST3_API
  auto* plug = dynamic_cast<PLUGIN_API_BASE*>(owner_.GetDelegate());
  if (!plug || !plug->GetComponentHandler() || !plug->GetView()) return false;
  Steinberg::FUnknownPtr<Steinberg::Vst::IComponentHandler3> handler(plug->GetComponentHandler());
  if (!handler) return false;
  const Steinberg::Vst::ParamID id = static_cast<Steinberg::Vst::ParamID>(param_);
  Steinberg::Vst::IContextMenu* menu = handler->createContextMenu(plug->GetView(), &id);
  if (!menu) return false;
  menu->release();
  IGraphics* graphics = owner_.GetUI();
  graphics->ReleaseMouseCapture();
  graphics->PopupHostContextMenuForParam(&owner_, param_, x, y);
  return true;
#else
  return false;
#endif
}

void ControllerMenu::Pick(int item, const IRECT& entry) {
  if (item == kLearn) controllers_.Learn(param_, !Learning());
  else if (item == kBack) controllers_.Choose(param_, Controllers::kNone);
  else if (item == kType) {
    const int now = controllers_.Chosen(param_) != Controllers::kNone ? controllers_.Chosen(param_) : controllers_.Usual(param_);
    owner_.GetUI()->CreateTextEntry(owner_, theme::Text(theme::kDark, EAlign::Center), entry, now != Controllers::kNone ? std::to_string(now).c_str() : "", kNoValIdx);
  }
  owner_.SetDirty(false);
}

/// "74", but "CC 74" too. Anything else changes nothing.
void ControllerMenu::Typed(const char* text) {
  const std::string typed = text ? text : "";
  const auto from = typed.find_first_of("0123456789");
  if (from == std::string::npos || (from && typed[from - 1] == '-')) return;
  const long number = std::strtol(typed.c_str() + from, nullptr, 10);
  if (number >= 0 && number < 120) controllers_.Choose(param_, static_cast<int>(number));
  owner_.SetDirty(false);
}

std::string ControllerMenu::Note() const {
  if (Learning()) return "Move a CC";
  const int chosen = controllers_.Chosen(param_);
  return chosen == Controllers::kNone ? "" : "CC " + std::to_string(chosen);
}

// --- knob

Knob::Knob(const IRECT& bounds, int param, const char* label, const char* help, Controllers& controllers)
    : IKnobControlBase(bounds, param), label_(label), controller_(*this, controllers, param) {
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

bool Knob::IsDirty() {
  if (controller_.Note() != note_) SetDirty(false);
  return IKnobControlBase::IsDirty();
}

void Knob::Draw(IGraphics& g) {
  note_ = controller_.Note();
  const bool learning = controller_.Learning();
  g.DrawText(theme::Text(learning ? theme::kAccent : theme::kDim, EAlign::Center, 13.f), learning ? note_.c_str() : label_.c_str(), mRECT.GetFromTop(kRow));
  const float x = ring_.MW(), y = ring_.MH(), r = 0.5f * ring_.W() - 3.f;
  const float angle = kFrom + static_cast<float>(GetValue()) * (kTo - kFrom);
  g.FillCircle(mMouseIsOver ? theme::kEdge : theme::kField, x, y, r - 5.f);
  g.DrawArc(theme::kField, x, y, r, kFrom, kTo, nullptr, 4.f);
  g.DrawArc(theme::kAccent, x, y, r, kFrom, angle, nullptr, 4.f);
  g.DrawRadialLine(theme::kText, x, y, angle, 0.3f * r, r - 7.f, nullptr, 2.f);
  if (!learning && !note_.empty()) g.DrawText(theme::Text(theme::kAccent, EAlign::Center, 11.f), note_.c_str(), ring_.GetFromBottom(12.f));
  WDL_String shown;
  if (const IParam* param = GetParam()) param->GetDisplayWithLabel(shown);
  g.FillRoundRect(theme::kField, value_.GetHPadded(-6.f), kRound);
  g.DrawText(theme::Text(theme::kText, EAlign::Center, 13.f), shown.Get(), value_);
  if (IsDisabled()) g.FillRect(theme::kPanel, mRECT, &kFaded);
}

void Knob::OnMouseDown(float x, float y, const IMouseMod& mod) {
  if (mod.R) {
    controller_.Open(x, y, true);
    return;
  }
  if (value_.Contains(x, y)) {
    PromptUserInput(value_);
    return;
  }
  IKnobControlBase::OnMouseDown(x, y, mod);
}

void Knob::OnPopupMenuSelection(IPopupMenu* menu, int index) {
  if (index == ControllerMenu::kValue && menu) controller_.Pick(menu->GetChosenItemIdx(), value_);
}

void Knob::OnTextEntryCompletion(const char* text, int index) {
  if (index == kNoValIdx) controller_.Typed(text);
}

// --- menu

Menu::Menu(const IRECT& bounds, const char* label, const char* help, std::function<std::string()> shown,
           std::function<std::vector<std::string>()> items, std::function<void(int)> chosen,
           Controllers* controllers, int param)
    : IControl(bounds), label_(label), shown_(std::move(shown)), items_(std::move(items)), chosen_(std::move(chosen)) {
  SetTooltip(help);
  if (controllers) controller_ = std::make_unique<ControllerMenu>(*this, *controllers, param);
}

IRECT Menu::Box() const { return label_.empty() ? mRECT : mRECT.GetReducedFromTop(kRow + 2.f); }

bool Menu::IsDirty() {
  if (shown_() != last_ || (controller_ && controller_->Note() != note_)) SetDirty(false);
  return IControl::IsDirty();
}

void Menu::Draw(IGraphics& g) {
  last_ = shown_();
  const IRECT box = Box();
  if (controller_) note_ = controller_->Note();
  const bool learning = controller_ && controller_->Learning();
  if (!label_.empty()) g.DrawText(theme::Text(learning ? theme::kAccent : theme::kDim, EAlign::Near, 13.f), learning ? note_.c_str() : label_.c_str(), mRECT.GetFromTop(kRow));
  if (!learning && !note_.empty()) g.DrawText(theme::Text(theme::kAccent, EAlign::Far, 11.f), note_.c_str(), mRECT.GetFromTop(kRow));
  g.FillRoundRect(theme::kField, box, kRound);
  g.DrawRoundRect(mMouseIsOver ? theme::kAccent : theme::kEdge, box.GetPadded(-0.5f), kRound);
  const float x = box.R - 13.f, y = box.MH();
  g.FillTriangle(theme::kAccent, x - 4.f, y - 2.f, x + 4.f, y - 2.f, x, y + 3.f);
  const IRECT inside = box.GetReducedFromLeft(8.f).GetReducedFromRight(24.f);
  g.DrawText(theme::Text(), fitted(g, theme::Text(), last_, inside.W()).c_str(), inside);
}

void Menu::OnMouseDown(float x, float y, const IMouseMod& mod) {
  if (mod.R) {
    if (controller_) controller_->Open(x, y, false);
    return;
  }
  menu_.Clear();
  const std::string now = shown_();
  int index = 0;
  for (const auto& item : items_()) {
    menu_.AddItem(item.c_str());
    if (item == now) menu_.CheckItem(index, true);
    ++index;
  }
  if (menu_.NItems()) GetUI()->CreatePopupMenu(*this, menu_, Box());
}

void Menu::CreateContextMenu(IPopupMenu& menu) {
  if (controller_) controller_->Fill(menu);
}

void Menu::OnContextSelection(int item) {
  if (controller_) controller_->Pick(item, Box());
}

void Menu::OnTextEntryCompletion(const char* text, int index) {
  if (controller_ && index == kNoValIdx) controller_->Typed(text);
}

void Menu::OnPopupMenuSelection(IPopupMenu* menu, int index) {
  if (index == ControllerMenu::kValue) {
    if (menu) OnContextSelection(menu->GetChosenItemIdx());
  } else if (menu && menu->GetChosenItemIdx() >= 0) chosen_(menu->GetChosenItemIdx());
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

// --- plan

Plan::Plan(const IRECT& bounds, const char* help, std::function<Shown()> look, std::function<void(Part, double, double)> moved)
    : IControl(bounds), look_(std::move(look)), moved_(std::move(moved)) {
  SetTooltip(help);
}

bool Plan::IsDirty() {
  if (!(look_() == shown_)) SetDirty(false);
  return IControl::IsDirty();
}

/// The width of the room, and its length as far as something is to be seen.
void Plan::Fit() {
  double deep = std::max(shown_.conductor[1] + 2.0, shown_.microphones[1] + 2.0);
  for (const auto& p : shown_.players) deep = std::max(deep, p.second + 1.0);
  const IRECT inside = mRECT.GetPadded(-8.f);
  if (held_ == kNothing) scale_ = std::min(inside.W() / static_cast<float>(shown_.width), inside.H() / static_cast<float>(std::min(deep, shown_.length)));
  const float width = scale_ * static_cast<float>(shown_.width), length = scale_ * static_cast<float>(shown_.length);
  cut_ = length > inside.H() + 0.5f;
  room_ = inside.GetMidHPadded(0.5f * width).GetFromTop(std::min(length, inside.H()));
}

void Plan::Draw(IGraphics& g) {
  shown_ = look_();
  g.FillRoundRect(theme::kField, mRECT, kRound);
  if (!shown_.any) {
    g.DrawText(theme::Text(theme::kDim, EAlign::Center, 13.f), "No room: the sound of the instrument alone", mRECT);
    return;
  }
  Fit();
  g.FillRect(theme::kPanel, room_);
  g.DrawLine(theme::kDim, room_.L, room_.T, room_.R, room_.T, nullptr, 2.f);
  g.DrawLine(theme::kDim, room_.L, room_.T, room_.L, room_.B, nullptr, 2.f);
  g.DrawLine(theme::kDim, room_.R, room_.T, room_.R, room_.B, nullptr, 2.f);
  if (!cut_) g.DrawLine(theme::kDim, room_.L, room_.B, room_.R, room_.B, nullptr, 2.f);
  g.DrawText(theme::Text(theme::kDim, EAlign::Center, 11.f), "stage", room_.GetFromTop(14.f));
  if (room_.H() > 40.f) g.DrawText(theme::Text(theme::kDim, EAlign::Center, 11.f), "hall", room_.GetFromBottom(14.f));
  const float cx = X(shown_.conductor[0]), cy = Y(shown_.conductor[1]);
  g.DrawLine(theme::kEdge, cx - 4.f, cy, cx + 4.f, cy);
  g.DrawLine(theme::kEdge, cx, cy - 4.f, cx, cy + 4.f);
  const float size = std::max(3.5f, std::min(6.f, 0.3f * scale_));
  for (const auto& p : shown_.players) g.FillCircle(held_ == kPlayers ? theme::kText : theme::kAccent, X(p.first), Y(p.second), size);
  const float mx = X(shown_.microphones[0]), my = Y(shown_.microphones[1]), turn = static_cast<float>(0.5 * shown_.angle);
  const IColor& colour = held_ == kMicrophones ? theme::kAccent : theme::kText;
  for (const float side : {-1.f, 1.f}) {
    g.DrawRadialLine(colour, mx + side * 3.f, my, side * turn, 0.f, 11.f, nullptr, 2.f);
    g.FillCircle(colour, mx + side * 3.f, my, 3.f);
  }
}

void Plan::OnMouseDown(float x, float y, const IMouseMod& mod) {
  if (mod.R || !shown_.any) return;
  // The nearest of the two, wherever the click falls near it.
  const auto distance = [&](double px, double py) { return std::hypot(x - X(px), y - Y(py)); };
  float players = 1e9f;
  for (const auto& p : shown_.players) players = std::min(players, static_cast<float>(distance(p.first, p.second)));
  const float microphones = static_cast<float>(distance(shown_.microphones[0], shown_.microphones[1]));
  if (std::min(players, microphones) > 25.f) return;
  held_ = players <= microphones ? kPlayers : kMicrophones;
  SetDirty(false);
}

void Plan::OnMouseDrag(float x, float y, float, float, const IMouseMod&) {
  if (held_ == kNothing) return;
  moved_(held_, (x - room_.L) / scale_ - shown_.conductor[0], (y - room_.T) / scale_ - shown_.conductor[1]);
  SetDirty(false);
}

void Plan::OnMouseUp(float, float, const IMouseMod&) {
  held_ = kNothing;
  SetDirty(false);
}

// --- keyboard

Keys::Keys(const IRECT& bounds, int lowest, int highest)
    : IVKeyboardControl(bounds, lowest, highest, false, theme::kText, theme::kDark, theme::kAccent, theme::kEdge, theme::kDim) {}

void Keys::Show(int lowest, int highest, int switches) {
  switches_ = switches;
  SetNoteRange(lowest, highest);
  SetDirty(false);
}

/// As the keyboard of iPlug2 draws it, which has one colour for all the white keys and one for all the black ones.
void Keys::Draw(IGraphics& g) {
  const float bottom = mRECT.T + mRECT.H() * mBKHeightRatio;
  const int count = mIsBlackKeyList.GetSize();
  for (const bool black : {false, true})                             // the black keys lie over the white ones
    for (int k = 0; k < count; ++k) {
      if (mIsBlackKeyList.Get()[k] != black) continue;
      const float left = mKeyXPos.Get()[k];
      const IRECT key(left, mRECT.T, left + (black ? mBKWidthRatio * mWKWidth : mWKWidth), black ? bottom : mRECT.B);
      const bool chooses = k < switches_;
      g.FillRect(mPressedKeys.Get()[k] ? mPK_COLOR : chooses ? (black ? theme::kSwitchDark : theme::kSwitch) : (black ? mBK_COLOR : mWK_COLOR), key);
      g.DrawRect(mFR_COLOR, key);
    }
  g.DrawRect(mFR_COLOR, mRECT);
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
