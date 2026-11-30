#include <assert.h>
#include <initializer_list>

#include "../Wireless-Scope/Measurement.h"

int main() {
  float ohms = 30.0f;
  for (const char *invalid : {"", "0", "-1", "abc", "30junk", "nan", "inf"}) {
    assert(!parseResistance(invalid, ohms));
    assert(ohms == 30.0f);
  }
  assert(parseResistance("30.5", ohms) && ohms == 30.5f);
  assert(parseResistance("1e+2", ohms) && ohms == 100.0f);
  assert(parseResistance("0.01", ohms) && ohms == 0.1f);
  assert(parseResistance("100001", ohms) && ohms == 100000.0f);

  constexpr uint32_t duration = 30000000;
  constexpr uint32_t start = UINT32_MAX - 1000;
  const uint32_t first = captureElapsedUs(start, start + uint32_t{5000}, duration);
  const uint32_t last = captureElapsedUs(start, start + duration + uint32_t{12000}, duration);
  assert(first == 5000);
  assert(last == duration);
  const double watts = 6.0 * 6.0 / 30.0;
  assert(fabs(watts * first / 1e6 + watts * (last - first) / 1e6 - 36.0) < 1e-9);
}
