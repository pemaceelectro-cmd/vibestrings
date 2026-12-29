// Colours and text sizes: those of the desktop program (python/vibestrings/gui/theme.py).

#pragma once

#include "IGraphicsStructs.h"

namespace theme {

using iplug::igraphics::EAlign;
using iplug::igraphics::EVAlign;
using iplug::igraphics::IColor;
using iplug::igraphics::IText;

inline const IColor kBack{255, 48, 37, 29};              // window
inline const IColor kPanel{255, 68, 51, 41};
inline const IColor kAccent{255, 191, 145, 99};
inline const IColor kText{255, 238, 218, 193};
inline const IColor kField{255, 36, 27, 21};
inline const IColor kEdge{255, 107, 84, 66};
inline const IColor kSwitch{255, 127, 156, 122};          // keys that choose the articulation
inline const IColor kSwitchDark{255, 74, 97, 70};        // the black ones
inline const IColor kDim{255, 179, 157, 134};
inline const IColor kDark{255, 27, 20, 16};
inline const IColor kError{255, 239, 154, 128};

inline constexpr const char* kRegular = "Roboto-Regular";
inline constexpr const char* kBold = "Roboto-Bold";

inline IText Text(const IColor& color = kText, EAlign align = EAlign::Near, float size = 14.f) {
  return IText(size, color, kRegular, align, EVAlign::Middle);
}
inline IText Title(EAlign align = EAlign::Near) { return IText(18.f, kAccent, kBold, align, EVAlign::Middle); }

}  // namespace theme
