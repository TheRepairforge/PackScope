"""Small reusable UI components, so screens are composition, not copy-paste.

All pure CustomTkinter. Colour "kinds" are semantic keys (green/amber/orange/red/
accent/muted) mapped to the theme, so a badge is styled the same everywhere.
"""

from __future__ import annotations

import customtkinter as ctk

from ..i18n import t
from ..core.verdict import Verdict, verdict_kind  # noqa: F401
from . import theme

def _fg(kind: str) -> str:
    # Resolved at CALL time so badges follow the active (light/dark) palette.
    return {"green": theme.GREEN, "amber": theme.AMBER, "orange": theme.ORANGE,
            "red": theme.RED, "accent": theme.ACCENT, "muted": theme.MUTED,
            "text": theme.TEXT}.get(kind, theme.MUTED)


def _bg(kind: str) -> str:
    return {"green": theme.GREEN_BG, "amber": theme.AMBER_BG, "orange": theme.ORANGE_BG,
            "red": theme.RED_BG, "accent": theme.ACCENT_DIM, "muted": theme.PANEL2,
            "text": theme.PANEL2}.get(kind, theme.PANEL2)


def color_of(kind: str) -> str:
    return _fg(kind)


class SectionHeader(ctk.CTkLabel):
    """Small uppercase eyebrow label (instrument feel)."""

    def __init__(self, master, app, text):
        super().__init__(master, text=text.upper(), font=app.f_label,
                         text_color=theme.DIM, anchor="w")


def divider(master, color=None):
    return ctk.CTkFrame(master, height=1, fg_color=color or theme.BORDER)


def vdivider(master, color=None):
    return ctk.CTkFrame(master, width=1, fg_color=color or theme.BORDER)


class StatusBadge(ctk.CTkLabel):
    """A compact rounded pill: tinted background + same-hue text."""

    def __init__(self, master, app, text="", kind="muted"):
        self._app = app
        super().__init__(master, text=text, font=app.f_badge, corner_radius=6,
                         padx=9, pady=3)
        self.set(text, kind)

    def set(self, text, kind="muted"):
        self.configure(text=text, text_color=_fg(kind), fg_color=_bg(kind))


class Metric(ctk.CTkFrame):
    """A labelled value (small muted label above, bold value below) with an
    optional trailing badge (e.g. a grade word)."""

    def __init__(self, master, app, label, big=False):
        super().__init__(master, fg_color="transparent")
        self._app = app
        ctk.CTkLabel(self, text=label, font=app.f_small, text_color=theme.MUTED,
                     anchor="w", width=0).grid(row=0, column=0, sticky="w")
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.grid(row=1, column=0, sticky="w", pady=(10 if big else 1, 0))
        self.value = ctk.CTkLabel(row, text="—", width=0, font=app.f_big if big else app.f_stat,
                                  text_color=theme.TEXT)
        self.value.pack(side="left")
        self.badge = StatusBadge(row, app, "", "muted")

    def set(self, value, color=None, badge=None, badge_kind="muted"):
        self.value.configure(text=value, text_color=color or theme.TEXT)
        if badge:
            self.badge.set(badge, badge_kind)
            self.badge.pack(side="left", padx=(8, 0))
        else:
            self.badge.pack_forget()


class VerdictStrip(ctk.CTkFrame):
    """A row of small colour cells, one per reading (oldest left) — the pack's
    verdict evolution at a glance."""

    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self._app = app
        self._cells = []

    def set(self, verdicts):
        for c in self._cells:
            c.destroy()
        self._cells = []
        for i, v in enumerate(verdicts[-48:]):
            lab = ctk.CTkLabel(self, text="", width=12, height=18, corner_radius=3,
                               fg_color=theme.verdict_color(v))
            lab.grid(row=0, column=i, padx=1)
            self._cells.append(lab)
        if not verdicts:
            lab = ctk.CTkLabel(self, text=t("DESK_NO_READINGS"), font=self._app.f_small,
                               text_color=theme.DIM)
            lab.grid(row=0, column=0)
            self._cells.append(lab)


class StepIndicator(ctk.CTkFrame):
    """A graphical stepper: done (accent + check) / active (accent + number) /
    future (muted + number), joined by a progress line."""

    def __init__(self, master, app, steps):
        super().__init__(master, fg_color="transparent")
        self._app = app
        self.steps = list(steps)
        self.circles = []
        self.labels = []
        self.lines = []
        n = len(self.steps)
        for c in range(2 * n - 1):
            self.grid_columnconfigure(c, weight=(1 if c % 2 else 0))
        for i, name in enumerate(self.steps):
            circ = ctk.CTkLabel(self, text="", width=26, height=26, corner_radius=13,
                                font=app.f_badge, fg_color=theme.PANEL2,
                                text_color=theme.MUTED)
            circ.grid(row=0, column=2 * i, padx=2)
            lab = ctk.CTkLabel(self, text=name, font=app.f_small, text_color=theme.MUTED)
            lab.grid(row=1, column=2 * i, padx=2, pady=(4, 0))
            self.circles.append(circ)
            self.labels.append(lab)
            if i < n - 1:
                ln = ctk.CTkFrame(self, height=2, fg_color=theme.BORDER)
                ln.grid(row=0, column=2 * i + 1, sticky="ew", padx=4)
                self.lines.append(ln)

    def set_current(self, idx):
        for i, circ in enumerate(self.circles):
            if i < idx:
                circ.configure(fg_color=theme.ACCENT, text_color=theme.ACCENT_INK, text="✓")
                self.labels[i].configure(text_color=theme.MUTED)
            elif i == idx:
                circ.configure(fg_color=theme.ACCENT, text_color=theme.ACCENT_INK,
                               text=str(i + 1))
                self.labels[i].configure(text_color=theme.TEXT)
            else:
                circ.configure(fg_color=theme.PANEL2, text_color=theme.MUTED,
                               text=str(i + 1))
                self.labels[i].configure(text_color=theme.MUTED)
        for j, ln in enumerate(self.lines):
            ln.configure(fg_color=theme.ACCENT if j < idx else theme.BORDER)


class TabBar(ctk.CTkFrame):
    """Underline tabs: flat text buttons, the selected one gets an accent underline."""

    def __init__(self, master, app, command):
        super().__init__(master, fg_color="transparent")
        self._app = app
        self._command = command
        self._cells = {}
        self._current = None

    def set_tabs(self, titles, current=None, badges=None):
        for c in self._cells.values():
            c["box"].destroy()
        self._cells = {}
        for i, title in enumerate(titles):
            box = ctk.CTkFrame(self, fg_color="transparent")
            box.grid(row=0, column=i, padx=(0, 6))
            btn = ctk.CTkButton(box, text=title, font=self._app.f_body, height=34,
                                width=max(64, 11 * len(title) + 30),
                                corner_radius=6, fg_color="transparent",
                                hover_color=theme.PANEL2, text_color=theme.MUTED,
                                command=lambda t_=title: self.select(t_, notify=True))
            btn.grid(row=0, column=0)
            pill = (badges or {}).get(title)
            if pill:
                StatusBadge(box, self._app, pill, "red").grid(row=0, column=1, padx=(0, 8))
            bar = ctk.CTkFrame(box, width=1, height=3, corner_radius=2, fg_color="transparent")
            bar.grid(row=1, column=0, columnspan=2, sticky="ew", padx=8)
            self._cells[title] = {"box": box, "btn": btn, "bar": bar}
        self.select(current or (titles[0] if titles else None))

    def select(self, title, notify=False):
        self._current = title
        for name, c in self._cells.items():
            on = name == title
            c["btn"].configure(text_color=theme.TEXT if on else theme.MUTED)
            c["bar"].configure(fg_color=theme.ACCENT if on else "transparent")
        if notify and title is not None:
            self._command(title)


class VerdictBanner(ctk.CTkFrame):
    """Compact verdict banner: round dot + coloured eyebrow label + detail, with room on the
    right for an action button (column 2)."""

    def __init__(self, master, app):
        super().__init__(master, corner_radius=12, fg_color=theme.PANEL2,
                         border_width=1, border_color=theme.BORDER)
        self._app = app
        self.grid_columnconfigure(1, weight=1)
        self.dot = ctk.CTkLabel(self, text="", width=26, height=26, corner_radius=13,
                                fg_color=theme.DIM)
        self.dot.grid(row=0, column=0, rowspan=2, padx=(18, 14), pady=14)
        self.title = ctk.CTkLabel(self, text=t("DESK_NO_READING").upper(), font=app.f_label,
                                  text_color=theme.MUTED, anchor="w")
        self.title.grid(row=0, column=1, sticky="sw", pady=(12, 0))
        self.detail = ctk.CTkLabel(self, text="", font=app.f_body,
                                   text_color=theme.MUTED, anchor="w",
                                   justify="left", wraplength=640)
        self.detail.grid(row=1, column=1, sticky="nw", pady=(0, 12))

    def show(self, verdict, label, detail):
        col = theme.verdict_color(verdict)
        bg = theme.verdict_bg(verdict)
        self.configure(fg_color=bg, border_color=_mix(col, bg, 0.55))
        self.dot.configure(fg_color=col)
        self.title.configure(text=label.upper(), text_color=col)
        self.detail.configure(text=detail.replace("\n", "  "), text_color=theme.TEXT)

    def clear(self):
        """Back to the state before any reading."""
        self.configure(fg_color=theme.PANEL2, border_color=theme.BORDER)
        self.dot.configure(fg_color=theme.DIM)
        self.title.configure(text=t("DESK_NO_READING").upper(), text_color=theme.MUTED)
        self.detail.configure(text="")


def _mix(h1: str, h2: str, f: float) -> str:
    a = [int(h1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(h2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(a[i] + (b[i] - a[i]) * f) for i in range(3))
