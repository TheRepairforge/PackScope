#pragma once
// Test stub (no logic): the type only. The two virtual write()s and GFXfont exist so the firmware's
// narrow_render.h (PocketTFT, the measuring helpers) declares against it.
#include <stddef.h>
#include <stdint.h>
struct GFXfont;
class Adafruit_ST7789 {
public:
  virtual ~Adafruit_ST7789() {}
  virtual size_t write(uint8_t) { return 1; }
  virtual size_t write(const uint8_t *, size_t n) { return n; }
};
