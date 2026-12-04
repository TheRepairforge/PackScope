"""Render every demo pack through the real UI and save one PNG per page / screen.

Why this exists: the pytest suite never imports ``packscope.ui``, so a broken layout (clipped
labels, a bad grid option, a syntax slip in a widget file) passes all tests. This script is the
visual check: it builds the actual window, connects each demo, draws every page of every gamme,
then visits every sidebar screen and screenshots the window.

    .venv/Scripts/python tools/ui_shots.py                  # all demos + screens -> %TEMP%/packscope_shots
    .venv/Scripts/python tools/ui_shots.py --demo hikoki    # only demos whose name contains "hikoki"
    .venv/Scripts/python tools/ui_shots.py --size 1000x720 --out shots   # the app's minimum size

Output names: ``<demo>__<page>.png`` for live-read pages (single-page gammes: ``<demo>__live``)
and ``screen__<key>.png`` for connect / repair / history / settings / about.

Notes
- Needs a real desktop session (Pillow ``ImageGrab`` grabs the screen region of the window).
  The window is forced topmost for the grab; do not click elsewhere while it runs.
- Default size is the app's own default (1040x720). Test at 1000x720 too: that is its minimum
  (Summary's tile grid no longer fits below ~720 px of height).
- It reads the demo packs synchronously and calls ``LiveReadFrame.render`` directly instead of
  pressing "Read pack", because the async reader needs a running mainloop.
- A non-zero exit means a screen raised while building; the traceback is printed.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", default=os.path.join(tempfile.gettempdir(), "packscope_shots"))
    ap.add_argument("--size", default="1040x720", help="window size WxH (default 1040x720)")
    ap.add_argument("--demo", default="", help="only demos whose name contains this text")
    ap.add_argument("--no-screens", action="store_true", help="skip connect/repair/... screens")
    ap.add_argument("--lang", default="", help="UI language for this run (an i18n.LANGS code)")
    args = ap.parse_args()

    from PIL import ImageGrab

    from packscope.ui import connect
    from packscope.ui.app import App

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    app = App()
    if args.lang:
        saved = app.settings.language                # apply_language persists: restore it after
        app.apply_language(args.lang)
        app.settings.language = saved
        from packscope import config
        config.save_settings(app.settings)
    app.geometry(f"{args.size}+20+20")
    app.attributes("-topmost", True)
    app.lift()
    app.update()

    def snap(name: str) -> None:
        import time
        app.update_idletasks()
        app.update()
        time.sleep(0.25)                         # let the compositor paint a rebuilt page before the grab
        app.update()
        x, y = app.winfo_rootx(), app.winfo_rooty()
        ImageGrab.grab((x, y, x + app.winfo_width(), y + app.winfo_height())).save(
            out / f"{name}.png")

    n = 0
    for label in list(connect._demo_packs().keys()):
        if args.demo.lower() not in label.lower():
            continue
        conn = app.screens["connect"]          # screens are rebuilt when the gamme changes
        conn.demo_pick.set(label)
        conn._use_demo()
        app.update()
        app.show_screen("live")
        live = app.screens["live"]
        live.render(app.gamme.read(app.bridge))
        app.update()
        pages = live._pages
        for p in pages:
            if len(pages) > 1:
                live.tabs.select(p.title, notify=True)
            snap(f"{_slug(label)}__{p.key if len(pages) > 1 else 'live'}")
            n += 1
    if not args.no_screens:
        for key in list(app.screens):
            app.show_screen(key)
            snap(f"screen__{key}")
            n += 1
    app.destroy()
    print(f"{n} screenshots in {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
