# diff_verdict_lxt: Makita LXT verdict, firmware vs Desk

Differential test, the Makita counterpart of `tests/diff_verdict_bsl/`. Both sides read the
SAME raw pack bytes through their real read and decode paths. The test then compares the
verdict and the stage-1 hardware fault (kind and group). The firmware is the reference
(DECISIONS D4/D13).

Run from the PackScope root:

    python tests/diff_verdict_lxt/run_diff.py

Env: `FW_DIR` (firmware dir, default `../PocketOBI`), `CXX` (default `g++`;
`CXX="python -m ziglang c++"` also works), `SEED` (default 20261008), `N_RANDOM` (default
60000) and `MAX_GROUPS` (outcome pairs printed per class, default 6). It exits with 1 on any
disagreement and 2 if the known-answer self-check fails. A run takes about 25 s.

## How each side is driven

**Firmware.** `build.sh` compiles `protocol.cpp`, `unlock.cpp` and `decode.cpp` straight from
the firmware tree, without changes, together with `driver.cpp`. `OneWire2.cpp` is not compiled.
`driver.cpp` provides the `OneWire` methods (`reset`, `write`, `read`) as a fake bus. The fake
answers each read from the bytes written since the last reset, the way a pack does: `33` gives
the ROM ID, then `AA 00` gives the 32-byte frame. `CC DC 0C` gives the model, `CC D7 00 00 FF`
the live data, `CC 31..35` and `CC 52` the F0513 cells and temperature, and a bare `31` (after
`CC 99`) the F0513 id. Each vector runs the real `readAllData()` on a fresh `bat`:
sendCommand / readF0513Raw, then readStaticInfo / readLiveData / readF0513Cells, the
`packVoltage < 5` gate and the `> 5 V` cell rejection. The real `computeVerdict()` and
`findHardwareFault()` run after it. `driver.cpp` also defines the globals the sketch normally
owns (`bat`, `makita`, `lang`, `tr()`). `stubs/` holds empty Arduino, GFX and library headers.
GPIO and delays are no-ops. The board and CJK flags are pinned so a local `board_local.h`
cannot change the build.

**Desk.** A `packscope.bridge.FakeBridge` answers every bridge frame with what the
firmware's `serviceBridge()` returns for the same image:

- `0x33`: the ROM ID, then the payload.
- `0xCC`: the payload.
- `0x31`: `[b2, b1]`.

The real `protocol.read_all(extended=False)` runs `decode.apply_static_*` and `apply_live_*`,
then `verdict.compute_verdict` and `find_hardware_fault`.

**What is compared.** The verdict is always compared. The hardware-fault kind and group are
compared only when at least one side has a pack (verdict not UNKNOWN). The wizard and the
unlock gate never run without a pack, and the firmware leaves `cellDiff` unset when it rejects
a read.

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
| model | 1 = ASCII model, 0 = all-FF MODEL answer ("LXT ?") |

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
- **G.** Routing edges: a silent MODEL, a ROM-only frame, a silent F0513 id.
- Random vectors (`N_RANDOM`, seeded): mixed paths, cells, temperatures and random frames.

## Output

Each disagreement is assigned to a root-cause class (first match wins):

- `ROUTE_ROM_ONLY`: the ROM answers but the frame payload is all-FF.
- `F0513_SILENT_ID`: the F0513 id read is silent.
- `CELL_AT_0V1`: a cell reads exactly 100 mV.
- `TEMP_SPREAD_10C`: the two sensors are exactly 100 raw (10 °C) apart.
- `OTHER`: none of the above.

For each class, the output gives the count, the outcome pairs, and a minimal vector, reduced
field by field towards BASE while the same (fw, desk) pair persists. Firmware outcome coverage
is printed first, so a run that exercises nothing cannot pass silently.
