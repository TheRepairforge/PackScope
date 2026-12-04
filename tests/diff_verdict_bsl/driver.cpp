// Differential-test driver: reads one CSV vector per stdin line, fills the firmware's
// MVBatteryData, calls the firmware's REAL functions (verdict.cpp and reset.cpp are compiled from
// the firmware tree, not copied) and prints one line of integers per vector:
//   verdict reasonStrId actionStrId resetConfidence nonResettable packLocked makerBroken makerKnown
//   socBits lf0..lf6 lb
// where lf0..lf6 = mvLockFlagsFrom(raw R1004[17..22], modelId) with [6] = mvLockByte(raw R1016[69]),
// lb = mvLockByte(raw R1016[69]) and socBits = the float32 bits of mvSocPct(socV).
// Field order: see README.md. Floats are hex-float or nan/inf (exact float32 values).
#include "pocketobi_bsl.h"
#include "errclass.h"
#include "verdict.h"
#include "reset.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

// Normally defined in the sketch; verdict.cpp only needs it for the display-text helpers.
const char* tr(StrId) { return ""; }
// reset.cpp (built with MV_RESET_ENABLED 0) only needs a clock for its session bookkeeping.
unsigned long millis() { return 0; }

static char *tok(char **s) {
  char *p = *s, *q = strchr(p, ',');
  if (q) { *q = 0; *s = q + 1; } else { *s = p + strlen(p); }
  return p;
}
static float F(char **s) { return (float)strtod(tok(s), nullptr); }
static long  I(char **s) { return strtol(tok(s), nullptr, 10); }

int main() {
  static char line[1024];
  while (fgets(line, sizeof line, stdin)) {
    char *s = line;
    size_t n = strlen(s);
    while (n && (s[n-1] == '\n' || s[n-1] == '\r')) s[--n] = 0;
    MVBatteryData b;
    b.valid = I(&s);
    b.fuseBlown = I(&s);
    b.criticalOverCharge = I(&s);
    b.cellCountL = (uint8_t)I(&s);
    for (int i = 0; i < 5; i++) b.cellL[i] = F(&s);
    b.cellSpreadL = F(&s);
    b.is18V = I(&s);
    b.bankLV = F(&s);
    b.bankHV = F(&s);
    b.codeFault = I(&s);
    b.maskSurvivedReset = I(&s);
    b.codeSuspect = I(&s);
    b.faultFam = (uint8_t)I(&s);
    b.suspectFam = (uint8_t)I(&s);
    b.modelId = (uint8_t)I(&s);
    // The seven lock bytes as the verdict sees them (register order).
    for (int i = 0; i < 7; i++) b.lockFlags[i] = (uint8_t)I(&s);
    // Raw fields for the decode helpers: R1004[17..22] (placed at f[16..21]) and R1016[69].
    long f[22] = {0};
    for (int i = 0; i < 6; i++) f[16 + i] = I(&s);
    long raw1016 = I(&s);
    float socV = F(&s);

    Verdict v = computeVerdict(b);
    bool known = false;
    bool maker = mvMakerBroken(b.modelId, b.lockFlags, &known);
    uint8_t lf[7];
    mvLockFlagsFrom(f, 22, b.modelId, lf);
    uint8_t lb = mvLockByte(raw1016);
    lf[6] = lb;
    float soc = mvSocPct(socV);
    uint32_t socBits;
    memcpy(&socBits, &soc, 4);
    printf("%d %d %d %d %d %d %d %d %u %d %d %d %d %d %d %d %d\n", (int)v, (int)verdictReason(b, v),
           (int)verdictAction(b, v), (int)resetConfidence(b, v), (int)resetNonResettableWarning(b),
           (int)mvPackLocked(b.modelId, b.lockFlags), (int)maker, (int)known, (unsigned)socBits,
           lf[0], lf[1], lf[2], lf[3], lf[4], lf[5], lf[6], lb);
  }
  return 0;
}
