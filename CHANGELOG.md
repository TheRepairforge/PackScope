# Changelog

All notable changes to PackScope (the companion PC app) are documented here.
Versioning follows [Semantic Versioning](https://semver.org/): MAJOR.MINOR.PATCH.
The version is defined in `packscope/__init__.py` as `__version__`.

The verdict/decode logic here is a 1:1 port of the PocketOBI firmware
(`PocketOBI/PocketOBI.ino`), which remains the **single source of truth**. Entries
below are kept in sync with the firmware `CHANGELOG.md` when a change touches the
shared protocol, decode offsets, or verdict thresholds.

## [2.2.1] - 2026-12-30

Fixes from an audit with simulated batteries and random faults on the link, and a reviewed Bulgarian. The fixes
were checked with simulated batteries only, not yet on a real one.

### Changed
- **Bulgarian: reviewed by a native speaker** (KoloTest, PocketOBI #46). The battery is now "батерия" throughout, and
  many Repair, Live read, History and HiKOKI lines read more naturally.

### Fixed
- **Repair (Makita): only the same battery, read again in full, confirms an unlock.** If another battery answered the
  check read, or the main data did not come back, Repair could say "Unlocked". It now says "NOT RE-READ".
- **HiKOKI reset: PackScope checks that the battery attached is the one it read** before it asks for the reset.
  If it was swapped or does not answer, nothing is sent.
- **After a failed read, the previous battery no longer stays on screen**, where it could be saved again or acted on.
- **A battery that answered only in part is no longer reported as "No pack detected"**: remove it, put it back and retry.
- **A late reply to an earlier question is no longer taken for the current one** when its length differs, and a
  pulled USB cable gives a clear error.
- **HiKOKI: a lock byte that was not read shows "--"**, not "00".
- **Batteries with a single temperature sensor**: the missing board temperature is stored as empty, not as -1 °C, and
  the history shows the one that was read.

## [2.2.0] - 2026-12-24

HiKOKI release, with PocketOBI-BSL 1.2.0. Nothing changes for Makita batteries.

### Changed
- **HiKOKI: a 36 V battery that locks again after a full reset, with every reported cell fine,**
  now says "Measure bank H cells", and the reset result adds "Re-locks: a bank H cell may be low".
  Bank H reports only its total, so one low cell there can hold the lock without showing.
  Not for 18 V batteries, nor when the lock comes from a high voltage, a temperature or a current.
- **HiKOKI: the fuse flag** now reads "Re-read; if set, open": the flag alone is not proof that
  the fuse is blown. Same wording as PocketOBI-BSL; Polish, Russian and Bulgarian are our own, provisional.
- **HiKOKI: a reset refused because the battery already locked again** now says so, and that
  nothing was sent.

### Fixed
- **HiKOKI: a missed read of the last lock byte is no longer taken for "not locked".** PackScope asks again; a
  battery that gave that byte earlier in the session, or that was swapped or pulled in between, gives no reading
  rather than a wrong one. Same rule as PocketOBI-BSL 1.2.0.
- **HiKOKI: a reset that was written but got no answer afterwards** counts as written: the outcome is unknown,
  read the battery again.
- **Connecting to a board that is still busy** (its first read at power-up) could take a HiKOKI board for a
  Makita one. A late reply to an earlier question is now skipped.

## [2.1.1] - 2026-12-23

### Added
- **14.4 V packs with no readable model now read, and all "LXT ?" packs show their voltage class**
  (PocketOBI [#43](https://github.com/TheRepairforge/PocketOBI/issues/43) / #54, @yukonx). Some older
  14.4 V packs (e.g. the BL1440) answer the main frame but return no model text; PackScope read them as
  5-cell and rejected the reading. It now detects 4 cells from the cell data and reads them read-only, the
  way the handheld does, and labels a pack whose exact model cannot be read by its voltage class —
  **LXT 14.4V** (4 cells) or **LXT 18V** (5 cells) — instead of a bare "LXT ?". In lockstep with
  PocketOBI 2.10.3; the reading is unchanged for packs that give their model.

### Fixed
- **A healthy pack could show a temperature fault.** A temperature the pack did not answer (0xFF 0xFF, about
  6280 °C, or 00 00, about -273 °C) was taken for a dead sensor. A temperature outside -100..+250 °C is now
  treated as no read; a sensor that is really dead still shows as a fault. On the oldest packs (F0513), whose
  temperature is never used for the verdict, it shows a dash instead of a number and is stored empty. A
  pack read cell by cell is asked again for a temperature it missed. Same rules as PocketOBI 2.10.3.
- **Repair: an unlock whose check read failed no longer says "Unlocked".** When the pack did not answer in full
  right after the unlock, the last step could say "Unlocked." and saving the session failed. It now says "NOT
  RE-READ", and the session is saved without a result: read the pack again to know.

## [2.1.0] - 2026-12-23

### Added
- **Bulgarian** (Settings > Language > Български), for Makita LXT and HiKOKI MultiVolt, the same languages as
  the standard PocketOBI 2.10 and PocketOBI-BSL 1.1 builds. The words shared with the PocketOBI screen are
  KoloTest's ([PocketOBI #46](https://github.com/TheRepairforge/PocketOBI/issues/46), thanks!); the app-only
  text is our own translation using the same words, not checked by a native speaker yet: corrections are
  welcome. HiKOKI tool categories and error names stay in English, as in every language of the app.

## [2.0.2] - 2026-12-15

Released with PocketOBI 2.10.0, for the same verdict word on the device and on the PC.

### Changed
- **Makita: a battery with only the BMS error flag set now reads RESET ERROR, not UNLOCK** (#50): UNLOCK when
  the charger lock is set, RESET ERROR when the lock is already gone and only the error flag is left (clear it
  with the device's Tools > Reset error). Before, a battery that had just been unlocked could still read UNLOCK
  and look locked. The stored verdict does not change; a history row saved without the lock flag keeps UNLOCK.
  The new word in Polish, Russian and Vietnamese is ours, to be checked.

## [2.0.1] - 2026-12-10

Safety fix for the Makita unlock, released with PocketOBI 2.9.2.

### Fixed
- **Unlock writes only to the battery you diagnosed.** Right before writing, PackScope reads the
  battery again. It now refuses, and writes nothing, if a different battery is attached, if that
  read shows a hardware fault (a weak or dead cell group, a broken sense wire, a pinned temperature
  sensor, a large imbalance), or if the battery's data was not read completely or differs from the diagnosis. Before, a battery
  swapped in after the diagnosis could be unlocked, and on a battery that answered only part of its
  data the write could damage that data. Re-read the battery and start the repair again. The repair
  wizard also stops at the diagnosis when the data came back incomplete, and asks for a new read.

## [2.0.0] - 2026-12-04

First public release of the v2 line: one app for several battery brands, starting with
**HiKOKI MultiVolt** batteries read through PocketOBI-BSL 1.0.0. Makita LXT works as in 1.x, with
the device's own unlock gate. Mirrors PocketOBI 2.9.1 and PocketOBI-BSL 1.0.0.

### Added
- **Polish and Russian**, as in PackScope 1.x: the words shared with the PocketOBI screen come from
  the firmware's Polish and Russian (PocketOBI 2.9.0); the app-only text is 1.2.0's Polish (a user's
  draft, #2) and our own provisional translation for the HiKOKI and v2-only text and for all the
  Russian. A review by a native speaker is wanted.
- `tools/ui_shots.py`: renders every demo pack, page and screen through the real UI and saves
  PNGs. The pytest suite does not cover `packscope.ui`; use this after UI changes.
- **Multi-brand architecture.** A registry of *gammes* (battery families): each one reads,
  judges and describes its own packs behind one interface (`core/gamme.py`), routed by the
  gamme id the device declares in the bridge contract. Adding a brand no longer touches the
  UI. See `docs/ARCHITECTURE.md`.
- **HiKOKI MultiVolt (BSL) support** over PocketOBI-BSL's register bridge: two-bank cell view
  (bank L per cell, bank H total only), four-state verdict with the action line and reset
  confidence, error log by family, per-tool usage, identity. The Desk advises only; the
  lockout reset is done on the device. Verdict, thresholds and error families mirror the
  PocketOBI-BSL firmware.
- HiKOKI demo history (four BSL36A18 packs: healthy, a false lockout reset on the device, the dead-cell bench pack, and a pack that degrades HEALTHY → SUSPECT → FAULT); demo data is seeded per gamme.
- PocketOBI "PO" icon (battery + pulse) as the app logo in the sidebar and About.
- HiKOKI lockout-reset client for the new bridge opcode `0x11` (`reset_lockout()`): sent once, never resent, with a per-call timeout; the device runs it through the same checks as its own Repair screen. - **Reset button on the Repair screen** (HiKOKI): inactive unless the device answers that its reset is enabled (it is disabled by default); asks for confirmation, runs the reset once on the device, then re-reads the pack. Generic `Gamme.bridge_repair_offer / bridge_repair_run` hooks; `tools/ui_repair_check.py` is the end-to-end check.
- Generic UI renderer for declarative gamme views; history family tabs come from the
  installed gammes; brand accent follows the connected gamme.
- **14.4 V LXT packs (BL14xx), read-only** (PocketOBI issue #28). A model starting with `BL14` is
  read as 4 cells (they report a fifth cell at 0 V); cells, spread, pack window and verdict on
  four; Proceed to unlock is never enabled and `protocol.unlock()` refuses; a charger lock reads
  LOCKED. A silent model stays 5S. `Gamme.verdict_word()` takes an optional `model` so History
  and the health card word a stored 14.4 V lock the same way. The LXT differential harness now
  includes 14.4 V packs (model `BL1415N`, F0513 id `BL1430`). Mirrors PocketOBI firmware 2.5.1.
- **HiKOKI: pack current and first trip.** Identity shows the live current, signed (negative =
  discharge, raw units) and the lock bytes the pack recorded at its first fault event since the
  last reset; Faults names that record in a muted "first trip" row, also after the live lock has
  cleared. Display only, never the verdict. Mirrors PocketOBI-BSL 1.0.0.

### Changed
- **UI redesign (live read).** Underline tab bar (with a fault-count pill), compact verdict bar
  with "Save reading" inside, cards instead of one split panel, metric tiles tinted by state,
  larger fonts, wider cell bars. HiKOKI pages re-laid out: Usage (headline tiles, share bars,
  tool-usage bars), Faults (active | log, severity chips), Identity (pack | big counters).
  New optional view-model fields (`MetricGrid.big`, `Finding.badge`, `Page.badge`,
  `KeyValues.bars`, `Table.bar_col`); two new strings `HK_SEV_CRITICAL` / `HK_SEV_WARNING`.
  Minimum window size is now 1000x720.
- Makita decode / verdict / protocol / demo modules moved under `packscope/gammes/makita/`
  (no behaviour change). The bridge contract moved to `packscope/core/contract.py`.
- `db.insert_reading(conn, gamme, reading, ...)` now takes the gamme (it flattens its own
  reading). The schema is unchanged; existing databases open as before.
- One About screen for every gamme (credits listed once, filled in as the project grows).
- **Makita Repair wizard: the unlock gate is now the firmware's.** The "Override: unlock anyway"
  checkbox is gone: a hardware fault always blocks the unlock, as on the device. "Proceed to
  unlock" is enabled only when the frame has a decoded lock cause (N34 / CS0 / CS1 / CS2), not
  on the failure-code nybble alone, and `protocol.unlock()` writes nothing when the fresh read
  shows no lock cause. `db.finish_repair_session()` no longer takes `override_used`; the column
  stays in `repair_sessions` (always 0) so existing databases and older versions keep working.
  String `DESK_RPR_OVERRIDE` removed from the catalogs.
- **HiKOKI: one temperature.** The pack reports one temperature, sent twice, not two sensors:
  Summary, History and the health card show one value (stored rows keep `temp2_c` empty; older
  rows still show both).
- **Repair wizard, older (F0513) packs.** The unlock step now shows an amber caveat when the
  pack was read through the F0513 cell path (`board_temp_valid` False) — the unlock is not
  validated on this generation and the pack may read still locked. The Unlock button stays
  available; `protocol.unlock()` still refuses a pure F0513. Mirrors PocketOBI firmware 2.5.1
  (`display.cpp` `drawConfirmUnlock`), keyed on the same predicate, after bench evidence that
  the frame write no-ops on an F0513-generation BMS (discussion #27).
- **HiKOKI verdict: the error log is history.** A logged over-current, temperature, unbalance or
  detect code no longer makes a pack that measures clean read SUSPECT: it reads HEALTHY with the
  reason "No fault now; past events in the log". An unlocked 36 V pack whose banks are more than
  0.06 V a cell apart (0.30 V over the banks) reads SUSPECT, "The two banks are out of balance".
  Mirrors PocketOBI-BSL 1.0.0 (`verdict.cpp`); the demo history degrades through a bank gap.

### Fixed
- Makita packs read over the F0513 command set: a cell under 0.5 V is read again before it counts
  (PocketOBI #36, lockstep with the firmware). One missed answer no longer gives a "resolder sense
  wire" verdict; a cell that reads 0 V every time keeps its fault verdict, and the finding now
  names that group instead of the lowest group above 0.1 V (PocketOBI #88).

- **Bridge calls are serialised.** Each UI action runs on its own thread, so a second call (a
  refresh during a long reset, say) could send its frame while the first was still waiting and
  take its reply. `SerialBridge.transaction()` now holds a per-bridge lock for the whole round
  trip, and `bridge.exclusive()` keeps a multi-frame sequence whole (the Makita unlock write
  sequence and the TESTMODE extended read use it).
- HiKOKI verdict: the "all cells healthy" test now uses the firmware's comparison
  (`c < CELL_V_MIN` marks a cell unhealthy), so a NaN cell is judged the same on both sides.
  Not reachable from real data (cells decode from integer mV); the differential test now
  agrees on every vector.

## [1.3.0] - 2026-11-28

### Added
- **Russian.** The words shared with the PocketOBI screen come from the firmware's Russian
  (PocketOBI 2.9.1, reviewed by a native speaker in PocketOBI #37); the app-only text is our own
  translation using the same words: the pack is "Батарея" throughout, and every ending agrees with it.
  A review of the app-only text by a native speaker is still welcome.

## [1.2.0] - 2026-11-15

### Added
- **Polish.** The app-only text starts from a user's draft
  ([#2](https://github.com/TheRepairforge/PackScope/issues/2), thanks!), completed by us; the
  words shared with the PocketOBI screen come from the firmware's Polish (PocketOBI 2.8.0).
  **Provisional:** a review by a native speaker is wanted.

## [1.1.0] - 2026-11-05

### Added
- **Japanese, Korean, Simplified Chinese, Traditional Chinese and Vietnamese.** Settings now picks
  the language from a list, each written in its own name. The wording shared with the PocketOBI
  screen comes from the firmware (Japanese reviewed by a native speaker in
  [PocketOBI #35](https://github.com/TheRepairforge/PocketOBI/pull/35), Chinese written by native
  users in [#29](https://github.com/TheRepairforge/PocketOBI/issues/29) and
  [#38](https://github.com/TheRepairforge/PocketOBI/issues/38)); Vietnamese gets its accents back,
  which the device font cannot draw. The app-only text is our own translation, not yet reviewed
  by a native speaker: corrections are welcome.
- On Windows each of these languages uses its own system UI font, so Chinese characters keep
  their Chinese forms and Japanese its Japanese ones.

## [1.0.4] - 2026-10-22

### Added
- **14.4 V LXT packs (BL14xx), read-only.** These 4-cell packs answer like an 18 V pack but
  report a fifth cell at 0 V, so a healthy pack read as a broken sense wire. A pack whose model
  starts with `BL14` is now read as 4 cells (cells, spread and verdict on four), and the unlock is
  not offered: a charger lock shows as LOCKED with the reason. A pack whose model is not readable
  is still treated as 5 cells. In lockstep with PocketOBI firmware 2.5.1
  ([issue #28](https://github.com/TheRepairforge/PocketOBI/issues/28)).

### Changed
- **Repair wizard, older (F0513) packs.** The unlock step now shows an amber caveat when the
  pack was read through the F0513 cell path: the unlock is not validated on this generation and
  the pack may read still locked. The Unlock button stays available (you can still try); a pure
  F0513 pack is still refused, and a newer pack is unchanged. In lockstep with PocketOBI firmware
  2.5.1, keyed on the same condition, after bench evidence that the frame write does nothing on an
  F0513-generation BMS ([discussion #27](https://github.com/TheRepairforge/PocketOBI/discussions/27)).

### Fixed
- **Unlock commands are sent once.** The arm, frame write, store and error-reset commands of the
  unlock no longer go through the serial link's automatic resend: after a lost reply, a resend
  could apply a write twice or send the frame after the arm was already used.

## [1.0.3] - 2026-10-08

### Changed
- **README uses the verdict words the screen shows**: `HEALTHY` / `UNLOCK` / `POSSIBLE HW FIX` /
  `HARDWARE FIX`, the same as PocketOBI, instead of the internal names. The "latched real fault"
  validation note is gone: that marker was retired in 1.0.2.

### Added
- **Translation help**: [docs/TRANSLATING.md](docs/TRANSLATING.md) and a "Translation fix" issue
  form. German and Spanish are unchecked first drafts; the review pages on
  https://therepairforge.github.io/translate/ open the form already filled in.

## [1.0.2] - 2026-09-18

### Fixed
- **False "suspect hardware" verdict on healthy BL1850B packs** (issue
  [#13](https://github.com/TheRepairforge/PocketOBI/issues/13)). In lockstep with firmware
  v2.1.1: the D6 marker (`0x58D`/`0x309`) that fed a "latched fault" turned out to be a
  constant these packs always carry, not a stored fault — two healthy BL1850B units read an
  identical `0x0B/0x49`. Balanced, unlocked BL1850B packs were being flagged SUSPECT /
  "possible HW fix". The marker no longer affects the verdict; a genuinely locked pack is
  still caught by its charger lock. The raw marker bytes are kept for reference only.

## [1.0.1] - 2026-09-12

### Fixed
- **False "latched fault" over the bridge** (issue
  [#13](https://github.com/TheRepairforge/PocketOBI/issues/13)). The extended D4/D6 reads
  (latched-fault markers, wear counters) run over the USB bridge as separate transactions,
  and the firmware power-cycles ENABLE around each one, which drops TESTMODE. Those reads then
  come back as bus-idle `0xFF` or phase-echo noise; non-`0xFF` noise was being decoded as a
  genuine latched fault and wrongly flagged healthy packs (notably older BL1830s) as
  SUSPECT / "possible HW fix". PackScope now trusts the extended block only when every read
  carries its `0x06` in-TESTMODE ACK terminator; otherwise it shows "—" and the verdict is
  computed from cell/temperature data, matching the device's own reading. A real
  over-the-bridge extended read awaits a device-side sweep opcode (firmware side).

## [1.0.0] - 2026-09-05

First public release of the companion app, published as **PackScope** (renamed from the
internal "PocketOBI Desk"). Licensed **PolyForm Noncommercial 1.0.0**, matching PocketOBI.

### Added
- **Cross-platform builds** — Windows, Linux and macOS executables built by PyInstaller via
  GitHub Actions on each release tag. **Portable mode:** drop a `portable.txt` next to the
  executable to keep the database and settings beside it (USB-stick use) instead of the
  per-user app-data directory.

### Summary
- **Multilingual UI (EN/FR/DE/ES)** — the whole localized interface is now translatable, driven by
  catalogs generated from the firmware STRTAB (single source, "no gap" with the device) plus
  Desk-only `DESK_*` strings. Minor bump for the feature. See the entries below.

### Added / Changed (2026-08-15, Live-read reworked: our health estimate + wear counters)
- **Our own cycle-based health estimate is now shown** — a 3-colour bar + `%` under the pack
  voltage (`DESK_HEALTH_EST` "Health (est.)"; green ≥80 / amber 50-79 / red <50, via the new
  pure `verdict.health_band()`). This is OUR estimate (`health_est_pct = 100 − cycles/8.96`),
  a distinct axis from the verdict badge (repairability) — NOT the Makita SOH gauge, which
  stays out (we don't fake Makita's proprietary SOH). `—` on F0513 packs (no cycle data).
- **Over-discharge / over-load surfaced** (closing a gap with the device Health page): two
  tiles reusing the firmware `S_OVERDISCHARGE` / `S_OVERLOAD` strings (no label drift), showing
  the D4 **event count** as `N×` ("how many times the protection tripped"; `—` when the
  extended read didn't survive the bridge; 0 is green). The protection **threshold** is no
  longer shown on the tile (static config, it confused the reading) — it stays in the History
  technical inspector, which now shows clean `Over-disch` / `Over-load` / `SOC raw` lines
  instead of a raw dict dump.
- **Live-read metrics regrouped** for coherence: capacity moved into the header (it's a spec),
  cell spread (`Δ`) moved next to the cell bars it summarises, and the grid is now two clean
  rows — usage/wear (cycles · over-discharge · over-load) and temperature (cell · board ·
  spread). New `units.fmt_wear()`; +6 tests (89 pass).
- **Production date + age** shown right under the S/N (same mono style): `Fabriqué 2018-07-05
  (8 yr)` — from the ROM ID (`S_PRODUCED`), age in whole years via the new pure
  `units.pack_age_years()` and `DESK_AGE_YEARS`. A plain proxy for pack age, which weighs on
  the repair decision; it also fills the lower area of the card.
- **Fixed `tools/gen_locales.py`** which broke when the firmware i18n table moved to
  `strings_i18n.h` (backlog #25): it now parses the header instead of `PocketOBI.ino`.

### Changed (2026-08-15, bridge contract v2 — gamme + cell count)
- **`EXPECTED_PROTOCOL` 1 → 2**, in lockstep with the firmware's `PROTOCOL_VERSION`. The
  contract query (`CONTRACT_CMD`, opcode `0x02`) now reads **3 bytes** — `[protocol, gamme,
  cell_count]` — via the new `read_contract()`, which returns a `Contract` namedtuple and
  degrades gracefully (a v1 firmware reports only the version; a pre-`0x02` firmware still
  yields all-`None`). Added `GAMME_LXT/XGT/M18` ids. Connect stores the device-reported
  family (`app.device_gamme`) so decoding can be routed by what the device says instead of the
  model string once a second gamme's decoder exists (backlog #20). `read_protocol_version()`
  is kept as a thin wrapper. No behaviour change for the LXT path; the compatibility banner is
  unchanged. 3 new protocol tests.

### Fixed (2026-08-12, Repair finding label overflow in DE)
- The Repair "finding" label column was a fixed 90 px, so a long label collided with the value
  text (spotted in German: "Wahrscheinliche Ursache" ran into the value). Widened the column to
  115 px with an 8 px gap, and shortened the German label to "Mögl. Ursache". FR/ES ("Cause
  probable" / "Causa probable") now have margin too.

### Added (2026-08-12, German + Spanish — full first pass)
- **DE and ES now cover every `DESK_*` key** (nav, Live read, the diagnostic engine, the Repair
  wizard, Connect, Settings, status chip, and Batteries/History) — no more English fallback in
  the Desk-specific strings. Authored in `tools/desk_strings.py` and reseeded into the catalogs
  (`gen_locales.py --overwrite`; EN/FR unchanged, only `de.json`/`es.json` updated). This is a
  first full pass in a consistent register; a native proofread is still recommended (as for the
  firmware `S_*` DE/ES accents). All four languages are now selectable and complete for the whole
  localized UI. 83 tests green.

### Added (2026-08-12, localized Batteries/History screen)
- **The Batteries (History) screen is localized** (EN/FR; DE/ES fall back to EN): filters,
  search, list, detail header/stats/sections, trend, repairs, the edit-identity dialog, the
  compare dialog labels, and export status lines. `DESK_HIST_*` keys added. The metric selector,
  status labels and status filter show translated labels but keep STABLE logical keys internally
  (metrics drive `_metric_series`; status keys are stored in the DB), mapped via per-instance
  dicts rebuilt on a language switch. Fixed a latent shadowing (`for t in …` vs the `t` import).
- **Two technical inspectors stay English on purpose:** the raw reading dump and the frame-diff
  view (aligned monospace, developer-facing). About + Health card also remain English (as noted).

### Added (2026-08-12, localized Connect + Settings + shared chrome)
- **Connect, Settings, the status chip and the shared components are localized** (EN/FR; DE/ES
  fall back to EN). Connect: port picker, buttons, tips, demo section, all status/error lines +
  the firmware-compat banner. Settings: section headers, every option label (Language reuses
  `S_LANGUAGE`), the clear-history dialog; the Appearance/CSV segmented controls show translated
  labels but map back to stable codes (like the Repair held/re-locked control). Status chip
  ("not connected"/"disconnected") and the shared "No reading" placeholders too. `DESK_CONN_*`/
  `DESK_SET_*`/`DESK_STATUS_*` keys added.
- **CSV export now writes `utf-8-sig` (BOM)** so Excel — notably on non-English Windows — reads
  accents correctly. Column headers stay English (stable for external parsers). Test updated to
  read the BOM. 83 tests green.
- **About screen and the printable Health card are intentionally left in English** for now (a
  standalone customer document; its verdict detail comes from the DB, which is English).

### Added (2026-08-12, localized Repair wizard)
- **The Repair wizard (Read/Classify/Unlock/Confirm) is fully localized** (EN/FR; DE/ES fall
  back to EN). Stepper labels, step titles/descriptions, the raw-signal checklist, finding
  labels, result messages, buttons and status lines now go through `i18n.t()`; the verdict word
  uses `i18n.t(verdict_key(v))`. The checklist labels/values (Charger lock/Latched/Thermistor/
  Cells, none/yes/ok/fault) and Before/After reuse the firmware `S_*` keys (device-matching).
  `DESK_RPR_*` keys added (~39). The "held/re-locked/unknown" segmented control shows translated
  labels but maps back to stable logical keys, so stored outcomes are language-independent.

### Added (2026-08-12, localized diagnostic engine — verdict.diagnose)
- **`verdict.diagnose()` is now fully localized (EN/FR).** The rich diagnostic prose
  (Observation / likely Cause / what to Check, per fault class + the latched/thermistor/gap
  findings) was refactored from inline f-strings/concatenation into parameterised catalog
  templates (`DESK_DIAG_*`, 51 keys) resolved via `i18n.t(..., **kwargs)` (`str.format`, so
  word order can vary by language). FR follows the infinitive register; **DE/ES fall back to
  EN** for these sentences until a native review (keeps key-parity, no fake translations).
  Terminology stays anchored to the firmware (same fault classes/verdicts) — richer prose, no
  gap in meaning.
- **`i18n.t()` gains keyword placeholders** (`{name}`, `{val:.0f}`) alongside the printf `%d`
  path, needed for reorderable diagnostic templates.
- **`verdict_detail_text()` (stored in the DB) is forced to ENGLISH** regardless of the UI
  language, so historized data stays stable/analysable (matching the English health card/CSV);
  the UI language is saved and restored around it. +1 test (diagnose translates, DB detail stays
  English). 83 tests green. (Repair screen labels localize in their own later pass.)

### Added (2026-08-12, localized sidebar navigation + top-bar titles)
- **Nav entries and top-bar titles now translate** (EN/FR/DE/ES). `NAV` holds i18n keys resolved
  via `i18n.t()` at build time, so `apply_language` re-translates them: Connect/Live read/Batteries
  are Desk-only (`DESK_NAV_*`), Repair/Settings/About reuse the firmware `S_REPAIR`/`S_SETTINGS`/
  `S_ABOUT` keys (device-matching wording). FR: Connecter / Lecture directe / Réparer / Batteries /
  Réglages / À propos.

### Fixed (2026-08-12, remaining FR imperatives -> infinitive)
- Three user-facing FR strings still in the tu-imperative were switched to the infinitive register:
  `S_NO_PACK_REPLY1` ("Vérifie"→"Vérifier"), `S_ACT_IMB` ("recontrôle"→"recontrôler"),
  `S_TOAST_FIXHW` ("Répare"→"Réparer"). Purely descriptive 3rd-person strings (e.g. "Répare un
  faux verrou seulement") are intentionally left as-is (they describe the action, not command the user).

### Changed (2026-08-12, French register review + non-destructive generator)
- **French UI adopts the INFINITIVE register** (not the tu-imperative): "Connecter…lire"
  instead of "Connecte…lis", "ouvrir/vérifier/Ressouder/Mesurer/Réparer", "votre PC" not
  "ton PC", no article before "PocketOBI", "Temp." abbreviated. JP reviewed the whole
  `fr.json`; the edits were back-ported into the generator sources (`tools/desk_strings.py`
  + `tools/locale_accents.py`) so a reseed reproduces them.
- **`gen_locales.py` is now non-destructive by default (MERGE).** It keeps existing on-disk
  catalog values (so a hand-reviewed translation is NEVER clobbered) and only adds missing
  keys, reporting orphans/drift; `--overwrite` forces a full reseed from the sources. The
  catalogs are generated-then-hand-curated: edit `fr.json` freely, regen is safe.

### Added (2026-08-12, i18n PoC — Live read screen localized + DESK_* infra)
- **Live read is the first fully localized screen** (EN/FR/DE/ES). All its labels, buttons and
  status messages now go through `i18n.t()`; the verdict word uses `i18n.t(verdict_key(v))` so it
  is sourced from the firmware catalog (SAINE / DÉBLOQUER / RÉPA MATÉRIEL…) — no wording gap with
  the device. `verdict.py` gains `verdict_key(v)` (firmware STRTAB key per verdict); `verdict_label()`
  is unchanged (stays English for tests / health card).
- **Desk-only string infrastructure (`DESK_*`).** Strings with no firmware counterpart
  (Connect/Live-read/... chrome) live in `tools/desk_strings.py` (hand-authored, 4 langs) and are
  MERGED into the catalogs by `gen_locales.py` alongside the firmware `S_*` keys. Catalogs are now
  126 firmware + 20 Desk = 146 keys/lang. FR reviewed; DE/ES best-effort (native pass TODO).
- Still English until their own conversion pass: the verdict REASON sentence (`diagnose()`, next
  step) and the other screens (Connect/Repair/History/About). +2 tests (DESK_* resolution, verdict
  key↔label parity). 82 tests green.

### Added (2026-08-12, i18n runtime layer + language selector)
- **`i18n.py` translation layer + a Language selector in Settings (EN/FR/DE/ES).** `t(key,*args)`
  resolves active-language -> English -> the key itself (a missing key stays visible, never
  blank); printf args make the firmware `%d` strings work unchanged. `App.apply_language()`
  persists the choice and rebuilds the UI in place — the SAME mechanism as the light/dark
  switch. Default language = English (user switches in Settings). Not visible on screens yet:
  screens are converted to `t()` starting next (the selector already switches + rebuilds). +6
  tests (catalog key-parity across languages, accent resolution, EN fallback, printf args).

### Added (2026-08-12, i18n groundwork — catalogs derived from the firmware)
- **Translation catalogs generated from the firmware STRTAB** (not yet wired into the UI).
  `tools/gen_locales.py` parses `enum StrId` + `STRTAB` out of `PocketOBI/PocketOBI.ino` and
  emits `packscope/locales/{en,fr,de,es}.json` (126 keys, firmware key names verbatim).
  The firmware is the CANONICAL source of the shared vocabulary (verdicts, field names, DIAG
  terminology) so the two tools never drift ("no gap"). The firmware is ASCII-only (embedded
  font); `tools/locale_accents.py` restores proper accents per language — FR reviewed, DE/ES
  best-effort pending a native pass. Desk-only strings (History/Connect/...) will be added later
  under `DESK_*` keys. Not user-facing yet — the `i18n`/Settings wiring lands next.

### Added (2026-08-12, firmware compatibility check at connect)
- **Warn on a firmware/Desk version mismatch, without ever blocking.** On connect the
  Desk now queries the firmware's compatibility-contract version (bridge opcode `0x02`,
  `protocol.read_protocol_version`) and compares it to `EXPECTED_PROTOCOL` (this build =
  **1**, mirroring `PROTOCOL_VERSION` in `PocketOBI.ino`). A mismatch shows a non-blocking
  amber banner on the Connect screen:
  - `None` (older firmware predating the `0x02` opcode -> the probe times out): "some
    readings and verdicts may be missing or differ; update the firmware for full parity."
  - a different number: "verdicts may diverge; update whichever side is older."
  The connection always succeeds regardless — the transport is a stable drop-in ArduinoOBI
  frame, so a version skew degrades gracefully (missing extended reads, possibly divergent
  verdicts) rather than failing. Rationale: the real risk of running mixed versions is a
  SILENT verdict divergence (e.g. an extended latched-fault read the old side can't do), not
  a broken link. `EXPECTED_PROTOCOL` bumps in lockstep with the firmware `PROTOCOL_VERSION`.

### Fixed (2026-08-12, firmware/Desk coherence review)
- **Verdict parity: `TEMP_SPREAD_BAD` realigned to the firmware, 25 C -> 10 C**
  (`models.py`). The two-sensor "suspect thermistor" spread threshold had drifted to
  25 C here while the firmware (authoritative source of the verdict) uses 10 C. Effect
  of the bug: a pack whose two temperature probes disagreed by 10-25 C (and had no other
  fault) was reported HEALTHY (green) by the Desk while the on-device tool reported
  SUSPECT / POSSIBLE HW FIX (orange) — contradictory verdicts on the same pack. Now
  identical. 10 C is the deliberate empirical charger-refusal signal (see firmware
  `CHANGELOG.md`, "reconcile temp thresholds with Makita ground-truth"). Fixed the stale
  `(ino:953)` code reference to `(ino:1010)`, and the matching test comment.

### Docs (2026-08-12, comment cleanup — no behavior change)
- **Firmware cross-references de-drifted.** The `(ino:NNN)` line-number references in
  `decode.py`, `protocol.py` and `models.py` had gone stale (the firmware moved). Replaced
  them with STABLE references — the firmware symbol/function name (e.g. `ino: readStaticInfo`)
  or the shared byte/nybble offset — which do not drift when `PocketOBI.ino` changes. In
  `models.py` the threshold block now simply notes it mirrors the firmware `#define`s of the
  same name. Also corrected the `verdict.py` thermistor action text to the firmware's
  evidence-based wording ("Re-read cold, then check NTC") and the `_d4_read` ACK comment
  (the 0x06 is included in the response and sliced off by the caller, not stripped upstream).

### Docs (2026-08-12)
- **Read ordering: documented the INTENTIONAL divergence from the firmware** (`protocol.py`,
  no behavior change). The Desk reads live data BEFORE the static `0x33` message (the
  defensive order — live can go mute after a `0x33` read on some packs), whereas the
  firmware `readAllData()` reads static-first. On the device this is safe because
  `sendCommand()` power-cycles ENABLE around every command; the firmware order is
  HW-validated. Added a cross-reference comment so the coherence checker (and readers) see
  it is deliberate, not a desync. See firmware `CHANGELOG.md`.
