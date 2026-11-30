#pragma once

#include <math.h>
#include <stdint.h>
#include <stdlib.h>

inline bool parseResistance(const char *input, float &ohms) {
  char *end = nullptr;
  const float parsed = strtof(input, &end);
  if (end == input || *end != '\0' || !isfinite(parsed) || parsed <= 0.0f) {
    return false;
  }
  ohms = parsed < 0.1f ? 0.1f : (parsed > 100000.0f ? 100000.0f : parsed);
  return true;
}

inline uint32_t captureElapsedUs(uint32_t start, uint32_t sample, uint32_t duration) {
  const uint32_t elapsed = sample - start;
  return elapsed < duration ? elapsed : duration;
}
