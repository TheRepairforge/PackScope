# diff_verdict_lxt: Makita LXT decode and verdict, firmware vs Desk

Differential test, the Makita counterpart of `tests/diff_verdict_bsl/`. Both sides read the
SAME raw pack bytes through their real read and decode paths. The test then compares the
verdict, the stage-1 hardware fault (kind and group) and the decoded fields. The firmware is the
reference (DECISIONS D4/D13), except where a decision says otherwise (see "Known open classes").

Run from the PackScope root:

    python tests/diff_verdict_lxt/run_diff.py

Env: `FW_DIR` (firmware dir, default `../PocketOBI`), `GFX_DIR` (Adafruit GFX Library, default:
the firmware's `.pio/libdeps`, then the Arduino libraries folder), `CXX` (default `g++`;
`CXX="python -m ziglang c++"` also works), `SEED` (default 20261008), `N_RANDOM` (default
60000), `MAX_GROUPS` (outcome groups printed per class, default 6) and `STRICT` (1 = a known
open class fails the run too). It exits with 1 on any disagreement outside the known open
classes and 2 if the known-answer self-check fails. A run takes about 35 s (233 021 vectors).

## How each side is driven

**Firmware.** `build.sh` compiles `protocol.cpp`, `unlock.cpp` and `decode.cpp` straight from
the firmware tree, without changes, together with `driver.cpp`. The headers come from the
firmware's own host shim (`tools/hostsim/shim`, the one its CI host tests use) and the real GFX
headers, so they follow the firmware; a private stub copy used to live here and broke when the
firmware started including GFX fonts and `esp_timer`. `OneWire2.cpp` is not compiled, and
`-DPOCKETOBI_HOSTTEST` keeps the shim's own OneWire out. `driver.cpp` provides the `OneWire`
methods (`reset`, `write`, `read`) as a fake bus. The fake answers each read from the bytes
written since the last reset, the way a pack does: `33` gives the ROM ID, then `AA 00` gives
the 32-byte frame. `CC DC 0C` gives the model, `CC D7 00 00 FF` the live data, `CC 31..35` and
`CC 52` the F0513 cells and temperature, and a bare `31` (after `CC 99`) the F0513 id. Anything
else (the CLEARs) reads FF. Each vector runs the real `readAllData()` on a fresh `bat`:
readStaticInfo (with the 0x31 model read of a silent-MODEL pack, #36) / readLiveData /
readF0513Cells (with the #86 re-reads and the silent-model 4S rule), the `packVoltage` window
and the `> 5 V` cell rejection. The real `computeVerdict()` and `findHardwareFault()` run after
it, and the driver prints the decoded fields. GPIO and delays are the shim's (a simulated clock).

**Desk.** A `packscope.bridge.FakeBridge` answers every bridge frame with what the
firmware's `serviceBridge()` returns for the same image:

- `0x33`: the ROM ID, then the payload.
- `0xCC`: the payload.
- `0x31`: `[b2, b1]`.

The real `protocol.read_all(extended=False)` runs `decode.apply_static_*` and `apply_live_*`,
then `verdict.compute_verdict` and `find_hardware_fault`.

**What is compared.**

- The verdict, always. The hardware-fault kind and group only when at least one side has a pack
  (verdict not UNKNOWN): the wizard and the unlock gate never run without a pack.
- `valid` (the read is kept), always.
- When both sides keep the read: generation (F0513 or not), cell count, `locked`,
  `charger_locked`, `board_temp_valid`, `temp_cell_valid`, the model string, pack voltage and
  cell spread (mV), each cell up to the cell count (mV), the cell sensor when both call it
  answered and the board sensor when both read it (0.1 °C). The firmware leaves stale fields
  behind on a rejected read, so nothing past `valid` is compared there.

## Pack image (one line per vector, hex, 99 bytes)

`model[16] rom[8] msg[32] live[29] f0513cell[5][2] f0513temp[2] f0513id[2]`

`live` is the D7 payload: pack u16, 5 cells u16, 2 pad bytes, t1 u16 (offset 14), t2 u16
(offset 16), then 11 zero bytes. Cells are in mV and temperatures in 1/10 K, little-endian.
`run_diff.py` builds the image from these parameters:

| param | meaning |
|---|---|
| kind | `std` (frame + D7 answer: two sensors) · `d7silent` (D7 all-FF: F0513 cell fallback, one sensor) · `f0513` (ROM + frame all-FF) · `romonly` (ROM answers, 32-byte payload all-FF) · `f0513_noid` (f0513 whose raw 0x31 id read is FF FF) |
| c0..c4 | raw cell mV, served on D7 and on the F0513 cell commands |
| pack | raw D7 pack mV (the F0513 path sums the cells) |
| t1, t2 | raw 1/10 K. t1 = D7 offset 14 and the F0513 temp command, t2 = D7 offset 16 |
| nib, n34 | frame nybble 40 (failure code, i.e. `locked`) and nybble 34 (charger lock) |
| bad | bits 0/1/2 corrupt CS0/CS1/CS2 after the checksums are recomputed |
| frame | seed for a fully random 32-byte frame (overrides nib/n34/bad) |
| model | MODEL answer: 0 all-FF (silent), 1 BL1850B, 2 BL1415N and 3 BL1460B (4S, #28), 4 BL1860B, 5 a printable non-BL string, 6 a non-printable byte in the first 7, 7 all-00 |
| idv | the two bytes the raw 0x31 read clocks out (read order); default BL1830, BL1430 for models 2/3, FF FF for `f0513_noid` |
| lhole | `(start, end, fill)`: D7 bytes [start, end) replaced by `fill` (a partial or dropped live answer) |
| mhole | `(start, end, fill)`: the same on the 32-byte 0x33 payload, after the checksums |

## Vector families

- **A.** One cell swept over 0/1, 0.1, 0.5, 2.0, 2.5 and 5.0 V (±1 mV), plus 3.6, 4.2 and
  65.535 V. This is crossed with the D7 pack voltage around 5 and 10 V, the lock and
  checksum contexts, and the temperature contexts, on the `std`, `d7silent` and `f0513`
  paths.
- **B.** Exact spread boundaries (149/150/151 and 299/300/301 mV) at every cell level from
  1990 to 4200 mV, on all three paths.
- **C.** Uniform cells from 0 to 2.7 V, in steps of 1 mV on std and 3 mV on the other paths,
  at pack voltages around 5 and 10 V.
- **D.** Temperature sweeps: two sensors with a gap of ±99/100/101 (the 10 °C spread) over
  −24.95 … 86.85 °C, a grid around −20 and +80 °C, and single-sensor sweeps.
- **E.** The F0513-path float sum around 5 and 10 V (5 cells, each ±2 mV around 1.0 or 2.0 V).
- **F.** Lock nibble (0..15) × N34 × CS corruption × cell and temperature profile.
- **G.** Routing edges: every MODEL answer on every path, a ROM-only frame, a silent F0513 id.
- **H.** Read plausibility (#54): cells across 5 V, the pack across 22 V, the #16 fingerprint.
- **I.** Temperature-word window (#94 M2, raw 1732..5232): each sensor word at the edges and at
  the unanswered values (0, FFFF, FDE8, FFFE) on every path, 5S and 4S, with lock contexts.
- **J.** Partial D7 answers: the tail dropped from every byte, every single byte and every
  16-bit word missing, FF and 00 fill.
- **K.** Partial 0x33 frames: the tail dropped from every byte and every single byte missing,
  FF and 00 fill, under each lock context, on the D7 and D7-silent paths.
- **L.** The F0513 id read: every id answer (BL18xx BCD, leading-zero BCD, non-BCD, BL14xx,
  noise, FF FF, 00 00) × every MODEL answer × every path, with a fifth reading across the
  firmware's 4S band (5..10 V) and the other four cells across its 2.0 V and 5.0 V edges.
- Random vectors (`N_RANDOM`, seeded): mixed paths, cells, temperatures, random frames, model
  and id answers, D7 and frame holes.

## Output

Each disagreement is assigned to a root-cause class (first match wins):

- `MODEL_FROM_0x31_ID` (known, open): only the model string differs, the firmware's from the
  0x31 id read.
- `ROUTE_ROM_ONLY`: the ROM answers but the frame payload is all-FF.
- `F0513_SILENT_ID`: the F0513 id read is silent.
- `CELL_AT_0V1`: a cell reads exactly 100 mV.
- `TEMP_SPREAD_10C`: the two sensors are exactly 100 raw (10 °C) apart.
- `OTHER`: none of the above.

For each class, the output gives the count, the outcome groups (the verdict pair and the
differing decode fields, with both sides' values) and a minimal vector, reduced field by field
towards BASE while the same group persists. Firmware outcome and decode coverage are printed
first, so a run that exercises nothing cannot pass silently.

## Known open classes

One class is reported in full but does not fail the run (`STRICT=1` makes it fail).

- **`MODEL_FROM_0x31_ID`**: firmware `readStaticInfo()` (2.10.x, #36) names a frame-answering,
  unlocked pack with a silent MODEL from the 0x31 id read when it spells BL18xx in BCD. The Desk
  sends no 0x31 read there and shows the voltage class (`LXT 18V`, or `LXT ?` when the fifth cell
  is near 0). Model string only: the cell count and the verdict are the same (BL18xx is 5S either
  way). The firmware follows the id read with a bus power-cycle and, on a failure, a 2 s idle and
  a second read; whether the bridge's own ENABLE timing is enough is a bench question.

The firmware's 4S rule for a silent model (four real cells, a fifth reading in 5..10 V) used to
be a second open class. Both sides have it now, so a difference there fails the run.

The firmware remembers in RAM the ROM id of a pack that failed after the 0x31 read, and stops
asking it. `driver.cpp` therefore gives every vector its own ROM id: with one fixed id the first
failing vector switched that path off for the rest of the run.
