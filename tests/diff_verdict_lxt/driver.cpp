// Differential-test driver (Makita LXT). Reads one pack image per stdin line (hex), serves it
// to the firmware through a FAKE OneWire bus, runs the firmware's REAL readAllData() (protocol.cpp
// + decode.cpp + unlock.cpp, compiled from the firmware tree, never copied) and then its REAL
// computeVerdict() / findHardwareFault(). Prints "verdict hwFault group" as integers, then the decode
// fields (see main()).
//
// Only the OneWire class methods are provided here (OneWire2.cpp is not compiled): the fake
// answers by the bytes written since the last reset, exactly like a pack would.
//
// Line layout (hex, 99 bytes): model[16] rom[8] msg[32] live[29] f0513cells[5][2] f0513temp[2]
// f0513id[2]. f0513id = the two bytes the pack clocks out for the raw 0x31 model read, in read
// order (byte1, byte2). See README.md.
#include "pocketobi.h"
#include "protocol.h"
#include "decode.h"
#include <stdio.h>
#include <string.h>
#include <math.h>

// ---------- globals normally defined in PocketOBI.ino ----------
BatteryData bat;
OneWire makita;
int lang = 0;
// findHardwareFault() formats an action string with tr(); display text is not under test.
const char* tr(StrId) { return ""; }

// ---------- the pack image served on the bus ----------
struct Pack {
  uint8_t model[16], rom[8], msg[32], live[29], cell[5][2], temp[2], id[2];
};
static Pack P;

static uint8_t wlog[64];
static int wn = 0, rcur = 0;
static bool lastRead = false;

void OneWire::begin(uint8_t) {}
uint8_t OneWire::reset(void) { wn = 0; rcur = 0; lastRead = false; return 1; }
void OneWire::write(uint8_t v, uint8_t) {
  if (lastRead) rcur = 0;               // a write after reads starts a new read phase
  lastRead = false;
  if (wn < (int)sizeof wlog) wlog[wn++] = v;
}
static uint8_t at(const uint8_t *buf, int n, int i) { return i < n ? buf[i] : 0xFF; }
uint8_t OneWire::read() {
  lastRead = true;
  int i = rcur++;
  if (wn >= 1 && wlog[0] == 0x33) {                       // read ROM, then command
    if (wn == 1) return at(P.rom, 8, i);
    if (wn == 3 && wlog[1] == 0xAA && wlog[2] == 0x00) return at(P.msg, 32, i);
    return 0xFF;
  }
  if (wn >= 2 && wlog[0] == 0xCC) {                       // skip ROM, then command
    uint8_t c = wlog[1];
    if (wn == 3 && c == 0xDC && wlog[2] == 0x0C) return at(P.model, 16, i);
    if (wn == 5 && c == 0xD7 && wlog[2] == 0 && wlog[3] == 0 && wlog[4] == 0xFF)
      return at(P.live, 29, i);
    if (wn == 2 && c >= 0x31 && c <= 0x35) return at(P.cell[c - 0x31], 2, i);
    if (wn == 2 && c == 0x52) return at(P.temp, 2, i);
    return 0xFF;
  }
  if (wn == 1 && wlog[0] == 0x31) return at(P.id, 2, i);  // F0513 raw model (after CC 99)
  return 0xFF;
}

static int hexv(char c) {
  if (c >= '0' && c <= '9') return c - '0';
  if (c >= 'a' && c <= 'f') return c - 'a' + 10;
  if (c >= 'A' && c <= 'F') return c - 'A' + 10;
  return -1;
}

int main() {
  static char line[1024];
  static_assert(sizeof(Pack) == 99, "pack image layout");
  while (fgets(line, sizeof line, stdin)) {
    uint8_t *p = (uint8_t *)&P;
    size_t n = strlen(line);
    while (n && (line[n - 1] == '\n' || line[n - 1] == '\r')) line[--n] = 0;
    if (n != 2 * sizeof(Pack)) { fprintf(stderr, "bad line length %u\n", (unsigned)n); return 2; }
    for (size_t k = 0; k < sizeof(Pack); k++) p[k] = (uint8_t)(hexv(line[2 * k]) << 4 | hexv(line[2 * k + 1]));
    // A pack of its own per vector: the firmware remembers (in RAM) the ROM id of a pack that did
    // not read after the 0x31 id read, so one fixed id would switch that path off for the whole run.
    static uint32_t serial = 0;
    serial++;
    bool silentRom = true;
    for (uint8_t b : P.rom) if (b != 0xFF) silentRom = false;
    if (!silentRom) for (int k = 0; k < 4; k++) P.rom[4 + k] = (uint8_t)(serial >> (8 * k));
    bat = BatteryData();                 // fresh struct per vector
    readAllData();
    Verdict v = computeVerdict();
    int grp = 0;
    char action[64];
    HwFault hw = findHardwareFault(&grp, action, sizeof action);
    // Decode fields after the verdict: valid, generation, cell count, locks, sensor validity,
    // then the values in integer units (mV, 0.1 C, rounded as run_diff.py rounds the Desk's).
    // The model goes last, as hex, so "LXT ?" survives the split.
    printf("%d %d %d %d %d %d %d %d %d %d %ld %ld %ld %ld %ld %ld %ld %ld %ld ", (int)v, (int)hw, grp,
           (int)bat.valid, strcmp(bat.commandVersion, "F0513") == 0, (int)cellCount, (int)bat.locked,
           (int)bat.chargerLocked, (int)bat.boardTempValid, (int)bat.tempCellValid,
           lround(bat.packVoltage * 1000.0), lround(bat.cell[0] * 1000.0), lround(bat.cell[1] * 1000.0),
           lround(bat.cell[2] * 1000.0), lround(bat.cell[3] * 1000.0), lround(bat.cell[4] * 1000.0),
           lround(bat.cellDiff * 1000.0), lround(bat.tempCell * 10.0), lround(bat.tempMosfet * 10.0));
    for (const char *m = bat.model; *m; m++) printf("%02x", (uint8_t)*m);
    printf("\n");
  }
  return 0;
}
