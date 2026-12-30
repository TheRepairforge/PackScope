<div align="center">

<img src="docs/packscope_logo.png" alt="PackScope" width="420">

**Companion PC app for [PocketOBI](https://github.com/TheRepairforge/PocketOBI)** — read, historize and diagnose power-tool battery packs (Makita LXT, HiKOKI MultiVolt).

[![Release](https://img.shields.io/github/v/release/TheRepairforge/PackScope?label=release&color=2f81f7)](https://github.com/TheRepairforge/PackScope/releases)
[![Build](https://github.com/TheRepairforge/PackScope/actions/workflows/release.yml/badge.svg)](https://github.com/TheRepairforge/PackScope/actions/workflows/release.yml)
[![License: PolyForm Noncommercial 1.0.0](https://img.shields.io/badge/license-PolyForm--NC--1.0.0-blue)](LICENSE)
[![Python 3.12](https://img.shields.io/badge/python-3.12-blue)](requirements.txt)
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20Linux%20%7C%20macOS-lightgrey)](#run-it)

[Website](https://therepairforge.github.io/packscope/) · [Status](#status) · [Run it](#run-it) · [Layout](#layout) · [Design notes](#design-notes) · [License](#license)

</div>

---

Companion PC/Mac/linux app for [PocketOBI](https://github.com/TheRepairforge/PocketOBI) — the standalone Makita LXT
battery reader by The Repair Forge — and for [PocketOBI-BSL](https://github.com/TheRepairforge/PocketOBI-BSL),
its HiKOKI MultiVolt counterpart. PackScope reads a pack **through the
device in USB-serial bridge mode**, reuses the firmware's own
decode/verdict logic (ported to Python), and historizes every reading locally
in SQLite.

It replaces Martin Jansson's original PC tool (which no longer decodes the
newer zones PocketOBI reads) and aims for baseline parity with Makita's own
"Battery Checker Management System" — plus PocketOBI's differentiator: a
fault-classification / unlock-viability **verdict** neither of those tools has.

Makita protocol work: [Open Battery Information](https://github.com/mnh-jansson/open-battery-information)
by Martin Jansson (MIT).

## Status

Current release: **[latest](https://github.com/TheRepairforge/PackScope/releases/latest)** (v2) — see [CHANGELOG.md](CHANGELOG.md) for details.
v2 is multi-brand: PackScope routes a device to its battery family by the gamme id it declares,
and draws each family's own pages. HiKOKI MultiVolt (PocketOBI-BSL 1.0.0) joins Makita LXT:
[see it on a HiKOKI pack](https://youtu.be/eqWX17eT-5o?t=674) (video, 11:14). Architecture and how to add a brand: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

| Module | State |
|---|---|
| `models` / `decode` / `verdict` | ✅ ported 1:1 from firmware |
| `bridge` (serial + fake) / `protocol` | ✅ |
| `db` / `config` | ✅ SQLite export-ready + `%APPDATA%` |
| `csvexport` / `report` | ✅ CSV (Makita-compat + full) + manual JSON export |
| UI (Connect / Live read / History) | ✅ CustomTkinter, device dark+teal look |
| Repair wizard (Read/Classify/Unlock/Confirm) | ✅ gated flow, DB-logged sessions |

236 tests green. Validated on real hardware (BL1860B and BL1850B packs). Settings/About screens ✅. Multi-platform PyInstaller builds (Windows/Linux/macOS) ship via GitHub Actions on each release tag.

## Run it

Windows: just double-click **`PackScope.bat`** — on first run it creates the
virtual environment and installs the dependencies, then launches the app. Later
runs start it directly.

Manually / other OS:

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt   # Windows
# .venv/bin/python -m pip install -r requirements.txt      # Linux/Mac
.venv/Scripts/python run.py
```

No PocketOBI unit to hand? On the Connect screen pick a demo pack and click
"Use demo bridge" to explore the whole app offline.

```bash
.venv/Scripts/python -m pip install -r requirements-dev.txt -c constraints.txt   # tests + lint, pinned
.venv/Scripts/python -m pytest -q     # run the tests
.venv/Scripts/python -m ruff check .  # lint (ruff.toml)
```

## Layout

```
packscope/
  core/          brand-independent: bridge contract, Gamme interface, registry,
                 shared Verdict enum, declarative view model
  gammes/
    makita/      Makita LXT: decode, verdict, protocol, repair wizard, demos
    hikoki/      HiKOKI MultiVolt: decode, verdict, error families, demos
  bridge.py      USB-serial <-> firmware framing (serial + fake)
  db.py          gamme-agnostic sqlite3 historization (export-ready)
  config.py      app-data paths + settings
  csvexport.py   CSV export (Makita-compat + extras)
  report.py      manual JSON report export (opt-in anonymize)
  healthcard.py  printable per-pack health card
  ui/            CustomTkinter shell + the generic renderer for gamme views
tests/           pytest suite (per gamme + registry + db + exports); does NOT cover the UI
tools/           locale generation; ui_shots.py = screenshot every demo/page/screen
docs/            ARCHITECTURE.md (incl. how to check the UI)
```

## Design notes

- **Decode source of truth is the firmware**, not `makita_lxt.py`: temperature
  is decoded as **1/10 K** (`T_C = raw/10 - 273.15`), and a sensor pinned near
  raw 2430 (≈ -30 °C) is flagged as a faulty thermistor, not a real reading.
- **Verdict is identical to the on-device logic**, in the same words as the
  PocketOBI screen, so a repair decision on the PC matches the standalone tool:
  `HEALTHY` / `UNLOCK` (a false lock the unlock clears) / `POSSIBLE HW FIX`
  (a soft hint, such as a sensor spread, worth a look before unlocking) /
  `HARDWARE FIX` (a genuine hardware fault: an unlock won't hold).
- **No phone-home.** History is local SQLite. Sharing is manual only (a future
  "Export report (JSON)" you paste where you choose). The DB is kept
  export-ready so this stays a small addition.

## Translations

PackScope is in English, French, German, Spanish, Polish, Russian, Bulgarian, Japanese, Korean, Simplified Chinese,
Traditional Chinese and Vietnamese; pick one in Settings. The wording it shares with the PocketOBI
screen comes from the firmware: its Japanese was reviewed by a native speaker, its Chinese was
written by native users, its Russian starts from a user's draft, its Bulgarian was written by a user, who also reviewed the app's own text. The rest of the Asian text, the Polish
(a user's draft completed by us), the Russian app-only text (ours) and the German and Spanish have not
been checked by a native speaker yet: corrections are welcome, see [docs/TRANSLATING.md](docs/TRANSLATING.md).

## License

PackScope is licensed under the **PolyForm Noncommercial License 1.0.0** — free to use,
modify and share for any **noncommercial** purpose. Commercial use requires a separate
license. See [LICENSE](LICENSE). The upstream Open Battery Information project it builds on
remains under the MIT license.

---

<div align="center">

```
 ___         _    ___
| _ \__ _ __| |__/ __| __ ___ _ __  ___
|  _/ _` / _| / /\__ \/ _/ _ \ '_ \/ -_)
|_| \__,_\__|_\_\|___/\__\___/ .__/\___|
                             |_|
=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=
         . Know before you throw .
=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=
```

Built by **[The Repair Forge](https://www.youtube.com/channel/UCQL_-pcIEkrDPyljl3QPzcw)**

</div>
