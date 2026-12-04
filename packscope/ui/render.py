"""Generic renderer for the declarative view model (``core/view.py``).

``PageView`` draws one :class:`Page` — a main column, plus an optional side column — by
dispatching each block to a small builder. No gamme-specific code lives here: a brand shows up
on screen purely through what its ``describe()`` returns. Colours arrive as semantic keys and
are resolved against the active palette at draw time.
"""

from __future__ import annotations

import tkinter as tk
from typing import List

import customtkinter as ctk

from ..core.view import (Advice, Block, CellGroup, CellGroups, Findings, Hero, KeyValues,
                         MetricGrid, Page, Table)
from ..i18n import t
from . import theme
from .components import Metric, SectionHeader, StatusBadge, divider, vdivider


def _blend(h1: str, h2: str, f: float) -> str:
    """Linear blend of two #rrggbb colours (f=0 -> h1, f=1 -> h2)."""
    a = [int(h1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(h2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(a[i] + (b[i] - a[i]) * f) for i in range(3))


# --------------------------------------------------------------------- cell bars
class CellBarsCanvas(tk.Canvas):
    """One row of vertical cell bars for a :class:`CellGroup` (value on top, label below).
    The scale is [lo, hi] on purpose, so a weak cell is visually obvious."""

    def __init__(self, master, group: CellGroup, lo: float, hi: float):
        super().__init__(master, bg=theme.PANEL, highlightthickness=0, bd=0, height=150)
        self.group, self.lo, self.hi = group, lo, hi
        self.bind("<Configure>", lambda e: self._draw())

    def _draw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        cells = self.group.cells
        if w < 20 or h < 20 or not cells:
            return
        top_pad, bot_pad = 26, 24
        slot = w / len(cells)
        bar_w = min(84, slot * 0.62)
        t_top, t_bot = top_pad, h - bot_pad
        t_h = max(1, t_bot - t_top)
        for i, c in enumerate(cells):
            cx = slot * (i + 0.5)
            x0, x1 = cx - bar_w / 2, cx + bar_w / 2
            self.create_rectangle(x0, t_top, x1, t_bot, fill=theme.PANEL2, outline="")
            if c.volts is not None:
                frac = max(0.04, min(1.0, (c.volts - self.lo) / (self.hi - self.lo)))
                col = theme.kind_color(c.kind)
                top_y = t_bot - t_h * frac
                c_top, c_bot = _blend(col, "#ffffff", 0.30), _blend(col, "#000000", 0.12)
                hh = t_bot - top_y
                steps = max(1, int(hh / 2))
                for s in range(steps):
                    self.create_rectangle(
                        x0, top_y + hh * s / steps, x1, top_y + hh * (s + 1) / steps,
                        fill=_blend(c_top, c_bot, s / max(1, steps - 1)), outline="")
                self.create_text(cx, t_top - 12, text=f"{c.volts:.2f}", fill=theme.TEXT,
                                 font=(theme.MONO_FAMILY, 11))
            elif c.note:                                   # e.g. a dead cell: no bar, a word
                self.create_text(cx, t_top - 12, text=c.note, fill=theme.kind_color(c.kind),
                                 font=(theme.FONT_FAMILY, 11, "bold"))
            self.create_text(cx, t_bot + 12, text=c.label, fill=theme.MUTED,
                             font=(theme.FONT_FAMILY, 11))


# --------------------------------------------------------------------- block builders
def _build_hero(parent, app, b: Hero):
    hero = ctk.CTkFrame(parent, fg_color="transparent")
    hero.grid_columnconfigure(0, weight=1)
    head = ctk.CTkFrame(hero, fg_color="transparent")
    head.grid(row=0, column=0, sticky="ew")
    head.grid_columnconfigure(0, weight=1)
    ctk.CTkLabel(head, text=b.model, font=app.f_model, text_color=theme.TEXT,
                 anchor="w").grid(row=0, column=0, sticky="w")
    if b.badge:
        StatusBadge(head, app, b.badge, b.badge_kind).grid(row=0, column=1, sticky="e")
    r = 1
    if b.serial:
        ctk.CTkLabel(hero, text=b.serial, font=app.f_mono, text_color=theme.MUTED,
                     anchor="w").grid(row=r, column=0, sticky="w", pady=(2, 0))
        r += 1
    for line in b.sublines:
        ctk.CTkLabel(hero, text=line, font=app.f_mono, text_color=theme.MUTED,
                     anchor="w").grid(row=r, column=0, sticky="w", pady=(1, 0))
        r += 1
    if b.big_value:
        ctk.CTkLabel(hero, text=b.big_value, font=app.f_packv, text_color=theme.TEXT,
                     anchor="w").grid(row=r, column=0, sticky="w", pady=(8, 0))
        r += 1
        sub = ctk.CTkFrame(hero, fg_color="transparent")
        sub.grid(row=r, column=0, sticky="w")
        SectionHeader(sub, app, b.big_caption).grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(sub, text=b.big_note, font=app.f_small, text_color=theme.DIM,
                     anchor="w").grid(row=0, column=1, sticky="w", padx=(10, 0))
        r += 1
    if b.gauge:
        g = b.gauge
        hb = ctk.CTkFrame(hero, fg_color="transparent")
        hb.grid(row=r, column=0, sticky="ew", pady=(10, 0))
        hb.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(hb, text=g.label, font=app.f_small, text_color=theme.MUTED,
                     anchor="w").grid(row=0, column=0, sticky="w")
        bar = ctk.CTkProgressBar(hb, height=10, corner_radius=5,
                                 progress_color=theme.kind_color(g.kind))
        bar.set(max(0.0, min(1.0, g.fraction)))
        bar.grid(row=0, column=1, sticky="ew", padx=10)
        ctk.CTkLabel(hb, text=g.text, font=app.f_body,
                     text_color=theme.kind_color(g.kind)).grid(row=0, column=2, sticky="e")
    return hero


def _build_metrics(parent, app, b: MetricGrid):
    box = ctk.CTkFrame(parent, fg_color="transparent")
    if b.title:
        SectionHeader(box, app, b.title).grid(row=0, column=0, columnspan=b.columns,
                                              sticky="w", pady=(0, 6))
    start = 1 if b.title else 0
    for c in range(b.columns):
        box.grid_columnconfigure(c, weight=1, uniform="m")
    for i, m in enumerate(b.items):
        tint = m.kind in ("amber", "orange", "red", "green")
        tile = ctk.CTkFrame(box, corner_radius=10, border_width=1,
                            fg_color=theme.kind_bg(m.kind) if tint else theme.PANEL2,
                            border_color=_blend(theme.kind_color(m.kind), theme.PANEL, 0.7)
                            if tint else theme.BORDER)
        w = Metric(tile, app, m.label, big=b.big)
        w.set(m.value, theme.kind_color(m.kind) if m.kind != "text" else theme.TEXT,
              m.badge or None, m.badge_kind)
        w.pack(anchor="w", padx=10, pady=18 if b.big else 8)
        tile.grid(row=start + i // b.columns, column=i % b.columns, sticky="ew",
                  padx=(0, 10 if i % b.columns < b.columns - 1 else 0),
                  pady=(0, 10))
    return box


def _build_cell_groups(parent, app, b: CellGroups):
    box = ctk.CTkFrame(parent, fg_color="transparent")
    box.grid_columnconfigure(0, weight=1)
    if b.title:
        SectionHeader(box, app, b.title).grid(row=0, column=0, sticky="w")
    row = 1 if b.title else 0
    for g in b.groups:
        hdr = ctk.CTkFrame(box, fg_color="transparent")
        hdr.grid(row=row, column=0, sticky="ew", pady=(8, 0))
        hdr.grid_columnconfigure(0, weight=1)
        SectionHeader(hdr, app, g.title).grid(row=0, column=0, sticky="w")
        if g.summary:
            ctk.CTkLabel(hdr, text=g.summary, font=app.f_small, anchor="e",
                         text_color=theme.kind_color(g.summary_kind)).grid(
                row=0, column=1, sticky="e")
        row += 1
        if g.total_only is not None:
            tile = ctk.CTkFrame(box, fg_color=theme.PANEL2, corner_radius=10)
            tile.grid(row=row, column=0, sticky="ew", pady=(6, 0))
            tile.grid_columnconfigure(0, weight=1)
            ctk.CTkLabel(tile, text=g.total_only, font=app.f_stat,
                         text_color=theme.TEXT).grid(row=0, column=0, pady=(10, 0))
            ctk.CTkLabel(tile, text=g.total_note, font=app.f_small,
                         text_color=theme.DIM).grid(row=1, column=0, pady=(0, 10))
        else:
            CellBarsCanvas(box, g, b.lo, b.hi).grid(row=row, column=0, sticky="nsew",
                                                    pady=(6, 0))
            box.grid_rowconfigure(row, weight=1)
        row += 1
    return box


def _build_findings(parent, app, b: Findings):
    box = ctk.CTkFrame(parent, fg_color="transparent")
    all_wrapped = []
    box.grid_columnconfigure(0, weight=1)
    row = 0
    if b.title:
        SectionHeader(box, app, b.title).grid(row=row, column=0, sticky="w", pady=(0, 6))
        row += 1
    for f in b.items:
        col = theme.kind_color(f.kind)
        item = ctk.CTkFrame(box, corner_radius=10, border_width=1,
                            fg_color=theme.kind_bg(f.kind),
                            border_color=_blend(col, theme.PANEL, 0.7))
        item.grid(row=row, column=0, sticky="ew", pady=(0, 8))
        item.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(item, text="", width=12, height=12, corner_radius=6,
                     fg_color=col).grid(row=0, column=0, rowspan=4, sticky="n",
                                        padx=(14, 10), pady=(15, 0))
        wrapped = []
        title_lbl = ctk.CTkLabel(item, text=f.title, font=app.f_body, text_color=col,
                                 anchor="w", justify="left", wraplength=200, width=0)
        title_lbl.grid(row=0, column=1, sticky="w", pady=(10, 0), padx=(0, 14))
        wrapped.append((title_lbl, 150))
        all_wrapped.append((title_lbl, 150))
        if f.badge:
            StatusBadge(item, app, f.badge.upper(), f.kind).grid(
                row=0, column=2, sticky="ne", padx=(0, 14), pady=(10, 0))
        r = 1
        for label_key, text in (("DESK_RPR_OBSERVATION", f.observation),
                                ("DESK_RPR_CAUSE", f.cause), ("DESK_RPR_CHECK", f.check)):
            if not text:
                continue
            lbl = ctk.CTkLabel(item, text=f"{t(label_key)}: {text}", font=app.f_small,
                               text_color=theme.TEXT if label_key == "DESK_RPR_OBSERVATION"
                               else theme.MUTED, anchor="w", justify="left", wraplength=200, width=0)
            lbl.grid(row=r, column=1, columnspan=2, sticky="w", padx=(0, 14))
            all_wrapped.append((lbl, 70))
            r += 1
        ctk.CTkFrame(item, height=6, fg_color="transparent").grid(row=r, column=1)
        row += 1

    def _rewrap(e):
        scale = ctk.ScalingTracker.get_widget_scaling(box)
        for lbl, pad in all_wrapped:
            w = max(120, int(e.width / scale) - pad - 40)
            lbl.configure(wraplength=w, width=w)
    box.bind("<Configure>", _rewrap)
    return box


def _tile_rows(box, start, ncols, rows, make_cell, weights=None):
    """Rows as tiles: one rounded PANEL2 strip per row, its cells inside on equal columns so
    they stay aligned from row to row. make_cell(strip, col, text) returns the widget."""
    strips = []
    for i, r in enumerate(rows):
        strip = ctk.CTkFrame(box, corner_radius=8, fg_color=theme.PANEL2, height=34)
        strips.append(strip)
        strip.grid(row=start + i, column=0, columnspan=ncols, sticky="ew", pady=2)
        for c in range(ncols):
            strip.grid_columnconfigure(c, weight=(weights or {}).get(c, 1), uniform="tr")
        for c, cell in enumerate(r):
            w = make_cell(strip, c, cell)
            w.grid(row=0, column=c, sticky="w" if c == 0 or ncols > 2 else "e",
                   padx=(14, 6) if c == 0 else (6, 14 if c == ncols - 1 else 6), pady=7)
    return strips


def _col_weight(b: Table, c: int) -> int:
    return 5 if c == b.bar_col else (1 if c == 0 else 2)


def _build_table(parent, app, b: Table):
    box = ctk.CTkFrame(parent, fg_color="transparent")
    row = 0
    if b.title:
        SectionHeader(box, app, b.title).grid(row=row, column=0, columnspan=len(b.headers),
                                              sticky="w", pady=(0, 6))
        row += 1
    if not b.rows:
        ctk.CTkLabel(box, text=b.empty, font=app.f_small, text_color=theme.DIM,
                     anchor="w").grid(row=row, column=0, sticky="w")
        return box
    for c, h in enumerate(b.headers):
        box.grid_columnconfigure(c, weight=_col_weight(b, c), uniform="tr")
        ctk.CTkLabel(box, text=h, font=app.f_label, text_color=theme.DIM, anchor="w").grid(
            row=row, column=c, sticky="w", padx=(14 if c == 0 else 6, 6), pady=(0, 2))
    def num(x):
        try:
            return float(x)
        except (TypeError, ValueError):
            return 0.0
    top = max([num(r[b.bar_col]) for r in b.rows] + [1.0]) if b.bar_col >= 0 else 1.0

    def cell(m, c, text):
        if c != b.bar_col:
            return ctk.CTkLabel(m, text=text, font=app.f_mono if c else app.f_small,
                                text_color=theme.TEXT, anchor="w", width=0)
        f = ctk.CTkFrame(m, fg_color="transparent")
        f.grid_columnconfigure(0, weight=1)
        bar = ctk.CTkProgressBar(f, height=8, corner_radius=4, fg_color=theme.PANEL,
                                 progress_color=theme.AMBER)
        bar.set(num(text) / top)
        bar.grid(row=0, column=0, sticky="ew", padx=(0, 10))
        ctk.CTkLabel(f, text=text, font=app.f_mono, text_color=theme.TEXT, width=0).grid(
            row=0, column=1)
        return f
    _tile_rows(box, row + 1, len(b.headers), b.rows, cell,
               weights={c: _col_weight(b, c) for c in range(len(b.headers))})
    return box


def _build_kv(parent, app, b: KeyValues):
    box = ctk.CTkFrame(parent, fg_color="transparent")
    box.grid_columnconfigure(0, weight=1)
    box.grid_columnconfigure(1, weight=1)
    row = 0
    if b.title:
        SectionHeader(box, app, b.title).grid(row=row, column=0, columnspan=2, sticky="w",
                                              pady=(0, 6))
        row += 1
    strips = _tile_rows(box, row, 2, b.items,
                        lambda m, c, cell: ctk.CTkLabel(
                            m, text=cell, font=app.f_mono if c else app.f_small,
                            text_color=theme.TEXT if c else theme.MUTED,
                            anchor="e" if c else "w", width=0))
    for strip, share in zip(strips, b.bars or []):
        if share is None:
            continue
        bar = ctk.CTkProgressBar(strip, height=8, corner_radius=4, fg_color=theme.PANEL,
                                 progress_color=theme.ACCENT)
        bar.set(max(0.02, min(1.0, share)) if share > 0 else 0)
        bar.grid(row=1, column=0, columnspan=2, sticky="ew", padx=14, pady=(0, 12))
    return box


def _build_advice(parent, app, b: Advice):
    box = ctk.CTkFrame(parent, fg_color=theme.PANEL2, corner_radius=10)
    box.grid_columnconfigure(0, weight=1)
    ctk.CTkLabel(box, text="›  " + b.action, font=app.f_body, text_color=theme.ACCENT,
                 anchor="w", justify="left", wraplength=560).grid(
        row=0, column=0, sticky="w", padx=14, pady=(10, 4))
    if b.pill:
        StatusBadge(box, app, b.pill, b.pill_kind).grid(row=0, column=1, padx=14, pady=(10, 4))
    if b.note:
        ctk.CTkLabel(box, text=b.note, font=app.f_small, text_color=theme.MUTED, anchor="w",
                     justify="left", wraplength=640).grid(
            row=1, column=0, columnspan=2, sticky="w", padx=14, pady=(0, 10))
    return box


_BUILDERS = {Hero: _build_hero, MetricGrid: _build_metrics, CellGroups: _build_cell_groups,
             Findings: _build_findings, Table: _build_table, KeyValues: _build_kv,
             Advice: _build_advice}


def build_block(parent, app, block: Block):
    return _BUILDERS[type(block)](parent, app, block)


# --------------------------------------------------------------------- page view
class PageView(ctk.CTkFrame):
    """Draws one Page. A page with a ``side`` column is two cards side by side (main | side);
    otherwise every block gets its own card, flowed two per row (tables, advice and big metric
    rows span the full width) in a scrolling area."""

    @staticmethod
    def _full(b) -> bool:
        return isinstance(b, Advice) or (isinstance(b, MetricGrid) and b.big)

    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self._body = None

    def clear(self):
        if self._body is not None:
            self._body.destroy()
            self._body = None

    def _card(self, parent):
        return ctk.CTkFrame(parent, fg_color=theme.PANEL, corner_radius=14,
                            border_width=1, border_color=theme.BORDER)

    def show(self, page: Page):
        self.clear()
        if page.side:
            wl, wr = (78, 122) if any(isinstance(x, MetricGrid) and x.big for x in page.side) else (100, 100)
            body = ctk.CTkFrame(self, fg_color="transparent")
            body.grid_columnconfigure(0, weight=wl, uniform="pg")
            body.grid_columnconfigure(1, weight=wr, uniform="pg")
            body.grid_rowconfigure(0, weight=1)
            for col, blocks, padx in ((0, page.blocks, (0, 8)), (1, page.side, (8, 0))):
                card = self._card(body)
                card.grid(row=0, column=col, sticky="nsew", padx=padx)
                card.grid_columnconfigure(0, weight=1)
                card.grid_rowconfigure(0, weight=1)
                self._column(card, blocks)
        else:
            body = ctk.CTkScrollableFrame(self, fg_color="transparent", corner_radius=0)
            body.grid_columnconfigure(0, weight=1, uniform="cd")
            body.grid_columnconfigure(1, weight=1, uniform="cd")
            r = c = 0
            for b in page.blocks:
                full = self._full(b)
                if full and c == 1:
                    r, c = r + 1, 0
                card = self._card(body)
                card.grid_columnconfigure(0, weight=1)
                card.grid(row=r, column=c, columnspan=2 if full else 1, sticky="nsew",
                          padx=(0, 0) if full else ((0, 8) if c == 0 else (8, 0)),
                          pady=(0, 14))
                w = build_block(card, self.app, b)
                w.grid(row=0, column=0, sticky="nsew", padx=20, pady=16)
                if full or c == 1:
                    r, c = r + 1, 0
                else:
                    c = 1
        body.grid(row=0, column=0, sticky="nsew")
        self._body = body

    def _column(self, card, blocks):
        # Hero | cells is laid out on plain frames so the cell bars stretch to fill the card.
        host = ctk.CTkFrame(card, fg_color="transparent")
        host.grid(row=0, column=0, sticky="nsew", padx=20, pady=18)
        host.grid_columnconfigure(0, weight=1)
        for i, b in enumerate(blocks):
            w = build_block(host, self.app, b)
            stretch = isinstance(b, CellGroups)
            w.grid(row=2 * i, column=0, sticky="nsew" if stretch else "ew", pady=(0, 6))
            if stretch:
                host.grid_rowconfigure(2 * i, weight=1)
            if i < len(blocks) - 1 and isinstance(b, (Hero, MetricGrid)):
                divider(host).grid(row=2 * i + 1, column=0, sticky="ew", pady=6)
