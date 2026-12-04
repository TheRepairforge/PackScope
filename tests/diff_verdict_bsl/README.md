# diff_verdict_bsl: HiKOKI verdict, firmware vs Desk

Differential test (BACKLOG #62). Feeds identical inputs to the firmware's
`PocketOBI-BSL/verdict.cpp` and `reset.cpp` (compiled natively with `MV_RESET_ENABLED=0`, never
copied here) and to `packscope/gammes/hikoki/verdict.py`, and compares every output below.

Run from the PackScope root:

    python tests/diff_verdict_bsl/run_diff.py

Env: `FW_DIR` (firmware dir, default `../PocketOBI-BSL`), `CXX` (default `g++`;
`CXX="python -m ziglang c++"` also works), `SEED`, `N_RANDOM`. Exit code 1 on any
disagreement. `stubs/` holds empty Arduino/GFX headers so the firmware headers parse;
no logic is stubbed. `tr()` and `millis()` are defined in `driver.cpp` (display text and the
reset session clock are not under test).

## Field mapping (CSV column = C++ `MVBatteryData` = Python `MVBatteryData`)

| col | firmware | Desk | notes |
|---|---|---|---|
| valid | valid | valid | |
| fuse | fuseBlown | fuse_blown | |
| crit | criticalOverCharge | critical_over_charge | |
| count | cellCountL (u8) | cell_count_l | harness uses 0..5 (C++ array is 5 wide; Python slices) |
| c0..c4 | cellL[5] (float, V) | cell_l (list) | float32-exact values passed to both |
| spread | cellSpreadL (V) | cell_spread_l | an INPUT to the verdict on both sides (not recomputed) |
| is18 | is18V | is_18v | |
| bankL / bankH | bankLV / bankHV (V) | bank_l_v / bank_h_v | |
| codeFault / codeSuspect | codeFault / codeSuspect | code_fault / code_suspect | |
| survived | maskSurvivedReset | mask_survived_reset | |
| faultFam / suspectFam | faultFam / suspectFam (u8, MvErrFamily) | fault_fam / suspect_fam (Fam) | numbering identical (0..12) |
| modelId | modelId (u8) | model_id | selects the family masks and the characterised (model, bit) pairs |
| f0..f6 | lockFlags[0..6] | lock_flags | the seven lock bytes in REGISTER ORDER: R1004[17..22], R1016[69] |
| r0..r5 | raw R1004[17..22] fields | same | fed to `mvLockFlagsFrom(f, nf, modelId)` / `mv_lock_flags_from(f, model_id)` |
| r16 | raw R1016[69] field | same | fed to `mvLockByte` / `mv_lock_byte` |
| socV | 5S bank voltage | same | fed to `mvSocPct` / `mv_soc_pct` (compared bit-exact as float32) |

Outputs per vector: verdict (firmware `Verdict` enum -> Desk enum, four tiers), reason and action
(firmware `StrId` names map to Desk codes by dropping `S_`), `resetConfidence` and
`resetNonResettableWarning` (reset.cpp), `mvPackLocked`, `mvMakerBroken` + its `known` flag, the
`mvSocPct` float bits, the seven bytes from `mvLockFlagsFrom` (with [6] = `mvLockByte(r16)`).

Units: volts, no scaling on either side. Missing data is encoded as 0.0 V cells,
count 0, NaN/inf, negative values, raw fields -1 / 0 / above a byte, family ids beyond 12.
Boundary vectors cover every single lock bit on every model family, every pair of lock bits on
four models, the cell / spread / bank-to-bank thresholds under several lock contexts, and the SOC
breakpoints; random vectors cover the rest.

Fields not used by any of these functions (identity, temps, tool usage, history...) are ignored.
