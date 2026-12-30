"""Live read screen — gamme-agnostic.

Reads the connected pack through the gamme the device declared, asks that gamme to describe
the reading, and draws the resulting pages with the generic renderer. A gamme with several
pages (e.g. HiKOKI: Summary / Faults / Usage / Identity) gets a tab bar; a single-page gamme
(Makita) looks exactly as before.
"""

from __future__ import annotations

from datetime import date
from typing import List, Optional

import customtkinter as ctk

from .. import db as dbmod
from ..core.view import Page, ReadingView
from ..core.gamme import ViewContext
from ..i18n import t
from . import theme
from .components import TabBar, VerdictBanner, divider
from .render import PageView


def no_reading_text(gamme, reading) -> str:
    """What to say of a read that gave no reading: a pack that answered in part is not absent."""
    if gamme.pack_answered(reading):
        return t("DESK_READ_FAIL", t("S_RETRY_REINSERT"))
    return t("DESK_NO_PACK_DETECTED")


class LiveReadFrame(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color=theme.BG, corner_radius=0)
        self.app = app
        self.reading = None
        self.view: Optional[ReadingView] = None
        self._pages: List[Page] = []
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        top = ctk.CTkFrame(self, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew", padx=24, pady=(18, 10))
        self.read_btn = ctk.CTkButton(top, text=t("DESK_READ_PACK"), font=app.f_body, height=38,
                                      corner_radius=8, fg_color=theme.ACCENT,
                                      hover_color=theme.ACCENT_HOVER,
                                      text_color=theme.ACCENT_INK, command=self._read)
        self.read_btn.grid(row=0, column=0)
        self.status = ctk.CTkLabel(top, text=t("DESK_CONNECT_FIRST_HINT"),
                                   font=app.f_small, text_color=theme.MUTED,
                                   justify="left", wraplength=560)
        self.status.grid(row=0, column=1, padx=14, sticky="w")

        # page tabs (only shown when the gamme has more than one page)
        self.tabs_row = ctk.CTkFrame(self, fg_color="transparent")
        self.tabs_row.grid(row=1, column=0, sticky="ew", padx=24, pady=(0, 8))
        self.tabs_row.grid_columnconfigure(0, weight=1)
        self.tabs = TabBar(self.tabs_row, app, self._on_tab)
        self.tabs.grid(row=0, column=0, sticky="w")
        divider(self.tabs_row).grid(row=1, column=0, sticky="ew")
        self.tabs_row.grid_remove()

        self.pageview = PageView(self, app)
        self.pageview.grid(row=2, column=0, sticky="nsew", padx=24, pady=6)

        self.banner = VerdictBanner(self, app)
        self.banner.grid(row=3, column=0, sticky="ew", padx=24, pady=(8, 16))

        self.save_btn = ctk.CTkButton(self.banner, text=t("DESK_SAVE_READING"), font=app.f_body,
                                      height=38, corner_radius=8, fg_color="transparent",
                                      border_width=1, border_color=theme.BORDER2,
                                      hover_color=theme.PANEL, text_color=theme.TEXT,
                                      command=self._save, state="disabled")
        self.save_btn.grid(row=0, column=2, rowspan=2, padx=18)

    # ------------------------------------------------------------- actions
    def _read(self):
        if self.app.bridge is None:
            self.status.configure(text=t("DESK_NOT_CONNECTED"), text_color=theme.AMBER)
            return
        gamme = self.app.gamme
        self.read_btn.configure(state="disabled", text=t("DESK_READING"))
        self.status.configure(text=t("DESK_READING_PACK"), text_color=theme.MUTED)

        def done(r):
            self.read_btn.configure(state="normal", text=t("DESK_READ_PACK"))
            if not gamme.is_valid(r):
                self._drop_reading()
                self.status.configure(text=no_reading_text(gamme, r), text_color=theme.AMBER)
                return
            self.render(r)
            self.status.configure(text=t("DESK_READ_OK"), text_color=theme.GREEN)

        def err(exc):
            self.read_btn.configure(state="normal", text=t("DESK_READ_PACK"))
            self._drop_reading()
            msg = str(exc).lower()
            if "timeout" in msg or "got 0" in msg:
                text = t("DESK_READ_FAIL_BRIDGE")
            else:
                text = t("DESK_READ_FAIL", exc)
            self.status.configure(text=text, text_color=theme.RED)

        self.app.run_async(lambda: gamme.read(self.app.bridge), done, err)

    def _drop_reading(self):
        """A read that failed: the pack attached now is not known to be the one read before, so
        nothing of that one stays on screen, to be saved again or acted on."""
        self.reading = self.view = None
        self._pages = []
        self.tabs_row.grid_remove()
        self.pageview.clear()
        self.banner.clear()
        self.save_btn.configure(state="disabled")

    def _save(self):
        if self.reading is None:
            return
        gamme = self.app.gamme
        if not gamme.is_valid(self.reading):
            return
        try:
            rid = dbmod.insert_reading(self.app.conn, gamme, self.reading,
                                       fw_version=self.app.fw_version)
        except Exception as exc:  # noqa: BLE001
            self.status.configure(text=t("DESK_SAVE_FAIL", exc), text_color=theme.RED)
            return
        self.status.configure(text=t("DESK_SAVED_READING", rid), text_color=theme.GREEN)

    # -------------------------------------------------------------- render
    def _context(self) -> ViewContext:
        return ViewContext(temp_unit=self.app.settings.temp_unit, today=date.today())

    def render(self, reading):
        self.reading = reading
        gamme = self.app.gamme
        self.view = gamme.describe(reading, self._context())
        self._pages = self.view.pages
        titles = [p.title for p in self._pages]
        if len(titles) > 1:
            self.tabs.set_tabs(titles, titles[0],
                                {p.title: p.badge for p in self._pages if p.badge})
            self.tabs_row.grid()
        else:
            self.tabs_row.grid_remove()
        if self._pages:
            self.pageview.show(self._pages[0])
        detail = self.view.reason + (f"\n›  {self.view.action}" if self.view.action else "")
        self.banner.show(self.view.verdict, self.view.verdict_label, detail)
        self.save_btn.configure(state="normal")

    def _on_tab(self, title: str):
        for p in self._pages:
            if p.title == title:
                self.pageview.show(p)
                return

    def on_show(self):
        pass
