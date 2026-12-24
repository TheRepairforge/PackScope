"""Generic Repair screen for gammes without a Desk-driven repair wizard.

Reads the pack and shows the gamme's advice page (verdict reason, action, reset confidence), like
the Live read screen minus the tabs and the save button.

If the gamme can run a repair over the bridge (``Gamme.bridge_repair_offer``), a button appears
below. It is ACTIVE only when the device says it is ready: a device with the repair disabled — the
default for HiKOKI's lockout reset — leaves it inactive, with the reason next to it. Pressing it asks
for confirmation, runs the repair ONCE on the device (never resent), then re-reads the pack so the
verdict shown is the one the pack reports after the attempt.
"""

from __future__ import annotations

from tkinter import messagebox
from typing import Optional

import customtkinter as ctk

from ..core.gamme import RepairOffer
from . import theme
from .liveread import LiveReadFrame


class AdvisorFrame(LiveReadFrame):
    def __init__(self, master, app):
        super().__init__(master, app)
        self.save_btn.grid_remove()
        self._offer: Optional[RepairOffer] = None

        # --- repair row (hidden until the gamme offers a repair) ---
        self.rst_row = ctk.CTkFrame(self, fg_color="transparent")
        self.rst_row.grid(row=4, column=0, sticky="ew", padx=24, pady=(0, 16))
        self.rst_row.grid_columnconfigure(1, weight=1)
        self.rst_btn = ctk.CTkButton(self.rst_row, text="", font=app.f_body, height=38,
                                     corner_radius=8, fg_color=theme.PANEL2,
                                     hover_color=theme.PANEL2, text_color=theme.TEXT,
                                     text_color_disabled=theme.DIM, state="disabled",
                                     command=self._on_reset)
        self.rst_btn.grid(row=0, column=0, rowspan=2, sticky="w")
        self.rst_hint = ctk.CTkLabel(self.rst_row, text="", font=app.f_small,
                                     text_color=theme.MUTED, justify="left", anchor="w",
                                     wraplength=640)
        self.rst_hint.grid(row=0, column=1, sticky="w", padx=14)
        self.rst_result = ctk.CTkLabel(self.rst_row, text="", font=app.f_body,
                                       text_color=theme.MUTED, justify="left", anchor="w",
                                       wraplength=640)
        self.rst_result.grid(row=1, column=1, sticky="w", padx=14)
        self.rst_row.grid_remove()

    # ------------------------------------------------------------------ render
    def render(self, reading):
        self.reading = reading
        self.view = self.app.gamme.describe(reading, self._context())
        page = self.view.repair_page or (self.view.pages[0] if self.view.pages else None)
        self._pages = [page] if page else []
        self.tabs_row.grid_remove()
        if page:
            self.pageview.show(page)
        detail = self.view.reason + (f"\n›  {self.view.action}" if self.view.action else "")
        self.banner.show(self.view.verdict, self.view.verdict_label, detail)
        self._probe_offer(reading)

    def _drop_reading(self):
        super()._drop_reading()
        self._offer = None                           # the row stays: it may hold a reset's outcome
        self.rst_hint.configure(text="")
        self._style_button(False)

    # ----------------------------------------------------------------- the offer
    def _probe_offer(self, reading):
        """Ask the gamme (read-only) whether it can run a repair now; set the button accordingly."""
        gamme, bridge = self.app.gamme, self.app.bridge
        if bridge is None:
            return

        def done(offer):
            if reading is self.reading:              # not the answer for a pack read before
                self._apply_offer(offer)

        self.app.run_async(lambda: gamme.bridge_repair_offer(bridge, reading), done,
                           lambda exc: done(None))

    def _apply_offer(self, offer: Optional[RepairOffer]):
        self._offer = offer
        if offer is None:
            self.rst_row.grid_remove()
            return
        self.rst_row.grid()
        self.rst_btn.configure(text=offer.button)
        self.rst_hint.configure(text=offer.hint, text_color=theme.kind_color(offer.hint_kind))
        self._style_button(offer.ready)

    def _style_button(self, ready: bool):
        if ready:
            self.rst_btn.configure(state="normal", fg_color=theme.ORANGE,
                                   hover_color=theme.ORANGE, text_color="#FFFFFF")
        else:
            self.rst_btn.configure(state="disabled", fg_color=theme.PANEL2,
                                   hover_color=theme.PANEL2)

    # ------------------------------------------------------------------ the action
    def _set_busy(self, busy: bool, text: str = ""):
        if busy:
            self.rst_btn.configure(state="disabled")
            self.read_btn.configure(state="disabled")
            self.rst_result.configure(text=text, text_color=theme.MUTED)
        else:
            self.read_btn.configure(state="normal")
            self._style_button(bool(self._offer and self._offer.ready))

    def _on_reset(self):
        offer = self._offer
        if not (offer and offer.ready) or self.app.bridge is None:
            return                                   # inactive: nothing to do
        if not messagebox.askokcancel(offer.confirm_title, offer.confirm_text, parent=self):
            return
        gamme, bridge, reading = self.app.gamme, self.app.bridge, self.reading
        self._set_busy(True, offer.running_text)

        def done(outcome):
            self._set_busy(False)
            self.rst_result.configure(text=outcome.text,
                                      text_color=theme.kind_color(outcome.kind))
            if outcome.reread:
                self._read()                         # show what the pack reports now

        def err(exc):
            # The outcome is UNKNOWN (the link failed mid-reset): say so, never retry blindly.
            self._set_busy(False)
            self.rst_result.configure(text=str(exc), text_color=theme.RED)

        self.app.run_async(lambda: gamme.bridge_repair_run(bridge, reading), done, err)
