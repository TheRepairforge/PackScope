"""Declarative view model — what a gamme tells the UI to show.

A gamme never builds widgets. ``Gamme.describe()`` returns a :class:`ReadingView`: a verdict
banner plus a list of :class:`Page` objects, each a list of *blocks* taken from the small
catalogue below. The UI renderer (``ui/render.py``) knows how to draw every block; a new
brand needs no UI code unless it genuinely needs a block that does not exist yet.

All text in a view is ALREADY localized by the gamme (via ``i18n.t``); colours are semantic
keys ("green" / "amber" / "orange" / "red" / "accent" / "muted" / "text"), resolved to the
active palette by the renderer.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple, Union

from .verdict import Verdict


# ------------------------------------------------------------------ small parts
@dataclass
class Metric:
    label: str
    value: str
    kind: str = "text"        # colour key of the value
    badge: str = ""           # optional trailing grade word
    badge_kind: str = "muted"


@dataclass
class Gauge:
    """A labelled 0..1 bar (e.g. an estimated-health bar)."""
    label: str
    fraction: float
    text: str
    kind: str = "muted"


@dataclass
class CellBar:
    label: str                # "C1"
    volts: Optional[float]    # None = not available
    kind: str = "green"       # bar colour key
    note: str = ""            # e.g. "DEAD" printed over a 0 V cell


@dataclass
class CellGroup:
    """One row/bank of cells. ``total_only`` replaces the bars with a single tile for a
    bank that reports a total but no per-cell data."""
    title: str
    cells: List[CellBar] = field(default_factory=list)
    summary: str = ""         # e.g. "Δ 0.18 V"
    summary_kind: str = "muted"
    total_only: Optional[str] = None      # e.g. "13.95 V"
    total_note: str = ""                  # e.g. "total only"


@dataclass
class Finding:
    """An evidence-based line: observation / likely cause / what to check."""
    kind: str                 # "red" / "orange" / "amber" / "green" / "muted"
    title: str
    observation: str = ""
    cause: str = ""
    check: str = ""
    badge: str = ""           # severity chip text ("Critical" ...), coloured by ``kind``


# ----------------------------------------------------------------------- blocks
@dataclass
class Hero:
    model: str
    serial: str = ""
    sublines: List[str] = field(default_factory=list)   # e.g. production date
    big_value: str = ""                                  # e.g. "20.45 V"
    big_caption: str = ""                                # e.g. "PACK VOLTAGE"
    big_note: str = ""                                   # e.g. "5S · 6.0 Ah"
    gauge: Optional[Gauge] = None
    badge: str = ""
    badge_kind: str = "muted"


@dataclass
class MetricGrid:
    items: List[Metric]
    columns: int = 3
    title: str = ""
    big: bool = False         # large tiles (headline numbers); display-only


@dataclass
class CellGroups:
    groups: List[CellGroup]
    title: str = ""
    lo: float = 2.5           # bar scale
    hi: float = 4.2


@dataclass
class Findings:
    items: List[Finding]
    title: str = ""


@dataclass
class Table:
    headers: List[str]
    rows: List[Sequence[str]]
    title: str = ""
    empty: str = ""
    bar_col: int = -1         # numeric column also drawn as a bar (relative to the max)


@dataclass
class KeyValues:
    items: List[Tuple[str, str]]
    title: str = ""
    bars: Optional[List[Optional[float]]] = None   # per item: 0..1 share bar, None = no bar


@dataclass
class Advice:
    """The 'what to do' line, with an optional pill (e.g. reset confidence)."""
    action: str
    pill: str = ""
    pill_kind: str = "muted"
    note: str = ""


Block = Union[Hero, MetricGrid, CellGroups, Findings, Table, KeyValues, Advice]


@dataclass
class Page:
    """``blocks`` fill the main column; ``side`` (optional) fills a second column beside it,
    so a hero + metrics card can sit next to the cell bars. Empty ``side`` = one column."""
    key: str
    title: str
    blocks: List[Block]
    side: List[Block] = field(default_factory=list)
    badge: str = ""           # small count pill on the tab (e.g. number of active faults)


@dataclass
class ReadingView:
    verdict: Verdict
    verdict_label: str        # localized word shown on the badge / banner
    reason: str               # one-line reason (banner detail)
    action: str = ""          # one-line "what to do" (banner), may be empty
    pages: List[Page] = field(default_factory=list)
    repair_page: Optional[Page] = None   # shown by the generic Repair screen
