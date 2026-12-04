# PackScope architecture (v2)

PackScope does not know what a BMS is. It talks to a reader over the **bridge contract**,
asks a registered **gamme** (a battery family) to read and judge the pack, draws what that
gamme *describes*, and stores what that gamme *flattens*. Everything brand-specific lives in
one package per gamme.

```
packscope/
  core/                  brand-independent
    contract.py          bridge opcodes 0x01 (version) + 0x02 (contract: version, gamme id, cells)
    gamme.py             the Gamme interface (what a brand implements)
    registry.py          gammes by contract id / DB key; for_contract() routes a device
    verdict.py           the shared 5-state Verdict enum + its colour key
    view.py              declarative view model (pages + blocks) a gamme returns
    scale.py             display scale for cell bars / the printed card
  gammes/
    makita/              gamme id 1 — OneWire decode, verdict, repair wizard, demos
    hikoki/              gamme id 4 — register pass-through decode, verdict, advice, demos
  bridge.py              serial / fake transport (framing only)
  db.py                  gamme-agnostic SQLite (core columns + one JSON bucket per gamme)
  csvexport.py report.py healthcard.py     exports over the stored rows
  ui/
    app.py connect.py    shell; connect routes the device to its gamme by the contract
    liveread.py          read -> gamme.describe() -> render pages (tabs if >1 page)
    advisor.py           generic Repair screen for gammes with no PC-driven repair
    history.py           family tabs from the registry; per-gamme compare / detail hooks
    render.py            the generic renderer for every view block
```

## The flow

1. **Connect.** The Desk reads the contract. `registry.for_contract()` picks the gamme from
   the id the device declares (a legacy firmware with no id is a Makita PocketOBI). An id
   with no installed gamme is refused with a clear message. The accent colour and the Repair
   screen follow the gamme.
2. **Read.** `gamme.read(bridge)` returns that gamme's own reading object — opaque to the Desk.
3. **Describe.** `gamme.describe(reading, ctx)` returns a `ReadingView`: a verdict, a reason, an
   action line and a list of `Page`s made of blocks from a fixed catalogue
   (`Hero`, `MetricGrid`, `CellGroups`, `Findings`, `Table`, `KeyValues`, `Advice`). The gamme
   never builds widgets; text arrives localized and colours arrive as semantic keys.
4. **Store.** `db.insert_reading(conn, gamme, reading)` stores `gamme.to_row(reading)`: the
   universal core columns, a gamme-specific JSON bucket, the verdict (internal enum, never the
   display word) and the raw payload so a row can be re-decoded after a decoder fix.

## Adding a brand

1. Create `packscope/gammes/<brand>/` and subclass `core.gamme.Gamme`: `gamme_id` (the id the
   firmware declares), `key` (the DB value), `tab_label`, `display_name`, and implement `read`,
   `is_valid`, `verdict`, `verdict_word`, `describe`, `to_row`. Optional: `demo_packs`,
   `seed_demo_history`, `row_metrics`, `detail_lines`, `compare_extra`, `repair_frame_class`,
   `accent`, `credits`.
2. Register it in `gammes/__init__.py::register_builtin`.
3. Add its strings (a `<PREFIX>_*` block in `tools/desk_strings_*.py`, merged by
   `tools/gen_locales.py`) in EN / FR / DE / ES.
4. Done: the connect routing, history tab, exports, health card and the live-read pages all
   follow. Write a `tests/test_<brand>.py`; `tests/test_registry.py` already checks every
   installed gamme (view completeness in all four languages, storage round-trip, interface).

If a brand needs a view block that does not exist, add one to `core/view.py` and a builder to
`ui/render.py` — it then exists for every gamme.

## Rules that do not move

- **The firmware is the reference.** A gamme's thresholds, verdict rules and error families are
  mirrored from its firmware, not re-guessed. Change one side, change the other.
- **No brand name outside `gammes/<brand>/`** except display labels and the registry.
- **The Desk never writes to a pack it cannot verify.** The HiKOKI lockout reset exists only on
  the device; its gamme advises, it does not write.
- **Store the internal verdict enum**, not the display word.

## UI: how a gamme's view reaches the screen

`Gamme.describe()` returns a `ReadingView` of `Page`s made of blocks (`core/view.py`);
`ui/render.py` draws every block, so a brand needs no widget code. Layout is chosen by the
view, not by the renderer:

- A `Page` with a `side` column = two cards side by side (Summary: hero + metrics | cells;
  Identity: pack info | big counters). Without `side`, each block gets its own card, two per
  row; `Advice` and `MetricGrid(big=True)` span the full width.
- `MetricGrid(big=True)` = large headline tiles. A `Metric.kind` of amber/orange/red/green
  tints the tile; use it to flag "above zero" counters.
- `Finding.badge` = severity chip text ("Critical" / "Warning"), coloured by `Finding.kind`.
- `Page.badge` = count pill on the tab (HiKOKI uses it for the number of active faults).
- `KeyValues.bars` = per-row 0..1 share bar (`None` = no bar); `Table.bar_col` = a numeric
  column also drawn as a bar, relative to the column maximum.
- Severity words and any other new text are `HK_*` / `DESK_*` keys in `tools/desk_strings*.py`,
  merged into `locales/*.json` with `python tools/gen_locales.py` (additive; it never
  overwrites reviewed translations). Never hard-code a UI string.
- Verdict colours (green / amber / orange / red) mean the same on every brand (D3); only the
  brand accent may change. Palette and fonts live in `ui/theme.py` and `ui/app.py` (`f_*`).

### Checking the UI: `tools/ui_shots.py`

**The pytest suite never imports `packscope.ui`.** A clipped label, a stray character in a
widget file or a bad grid option passes all tests, so run the screenshot tool after any UI or
`describe()` change:

```
.venv/Scripts/python tools/ui_shots.py                       # every demo, every page, every screen
.venv/Scripts/python tools/ui_shots.py --demo hikoki         # filter demos by name
.venv/Scripts/python tools/ui_shots.py --size 1000x720       # the minimum window size
```

It builds the real window, connects each demo pack, renders every page and sidebar screen, and
writes PNGs (default `%TEMP%/packscope_shots`). Open them and look; a non-zero exit means a
screen raised. Windows desktop session required (Pillow `ImageGrab`). Run it at the default
size and at the minimum; fix clipping before committing.

### CustomTkinter gotchas hit while doing this

- `CTkLabel` has a default `width=140`; text longer than the widget is **clipped**, not
  wrapped. Pass `width=0`, or set `width` together with `wraplength` when wrapping.
- `wraplength` is in logical px but CTk scales it by the Windows DPI factor. When computing it
  from a `<Configure>` event width (physical px), divide by
  `ctk.ScalingTracker.get_widget_scaling(widget)`.
- `CTkFrame` defaults to `width=200, height=200`: pass `width=1` for a thin line or it forces
  its parent wider (this stretched the tab bar).
- A `grid` row that must align across several rows (tables) uses one shared `uniform=` group
  and the same `weight`s in the header and in every row strip.
- Changing the connected gamme rebuilds the screens: re-read `app.screens[...]` after
  `set_gamme`, don't hold on to old frames.

## Repairs triggered from the PC

A gamme may offer a repair over the bridge: `bridge_repair_offer(bridge, reading)` (READ-ONLY; returns a
`RepairOffer` saying whether the button is active, why not, and the confirm text) and `bridge_repair_run(bridge)`
(returns a `RepairOutcome`). The generic `AdvisorFrame` draws the button below the verdict: inactive until the
device reports it is ready, a confirmation before anything is written, the action sent **once** (never resent;
a link failure leaves the outcome unknown and asks for a re-read), then a re-read. Makita offers none (it keeps
its own wizard). `tools/ui_repair_check.py` checks the whole flow in the real Tk loop.
