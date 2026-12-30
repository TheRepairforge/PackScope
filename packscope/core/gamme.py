"""The Gamme interface — one implementation per battery family.

PackScope does not know what a BMS is (DATA_MODEL.md §1). It knows how to ask a registered
gamme to read a pack over the bridge, give a verdict, describe the reading as a declarative
view, and flatten it into the database row. Everything brand-specific lives behind this
interface; nothing outside ``packscope/gammes/<brand>/`` may name a brand.

To add a brand: create ``packscope/gammes/<brand>/``, subclass :class:`Gamme`, and register
the instance in ``packscope/gammes/__init__.py``. The Desk then routes to it by the gamme id
the device declares in the bridge contract (opcode 0x02), shows its tab in the history, draws
its pages through the generic renderer, and stores its readings through ``to_row``.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date
from typing import Any, Callable, Dict, FrozenSet, List, Optional, Tuple

from ..bridge import BridgeClient
from .verdict import Verdict
from .view import ReadingView


@dataclass
class ViewContext:
    """Per-render settings a gamme needs to localize / format its view."""
    temp_unit: str = "C"
    today: Optional[date] = None
    recently_used: bool = False     # pack just charged / worked: soften temperature findings


@dataclass
class RepairOffer:
    """What the Repair screen shows for a PC-triggered repair (e.g. a lockout reset): a button that
    is active only when the device is ready, a hint saying why or what, and the confirm dialog.
    All text is already localized by the gamme."""
    ready: bool
    button: str
    hint: str = ""
    hint_kind: str = "muted"        # colour key of the hint
    confirm_title: str = ""
    confirm_text: str = ""
    running_text: str = ""


@dataclass
class RepairOutcome:
    """The result of running a PC-triggered repair, ready to display."""
    kind: str                       # colour key: "green" / "amber" / "red" / "muted"
    text: str
    reread: bool = True             # the Desk should re-read the pack afterwards


# Capability flags a gamme may declare.
CAP_REPAIR_VIA_BRIDGE = "repair_via_bridge"   # the Desk can drive the repair/unlock itself


class Gamme(ABC):
    # ---- identity -------------------------------------------------------------------
    gamme_id: int                  # id declared by the device in the bridge contract
    key: str                       # stable value of the DB ``gamme`` column
    tab_label: str                 # label of the history family tab
    display_name: str              # e.g. "Makita LXT 18V"
    capabilities: FrozenSet[str] = frozenset()

    # Optional brand accent as (dark_hex, light_hex); None keeps the PackScope accent.
    accent: Optional[Tuple[str, str]] = None

    # ---- the pack -------------------------------------------------------------------
    @abstractmethod
    def read(self, bridge: BridgeClient) -> Any:
        """Read the connected pack into this gamme's own reading object (opaque to the Desk)."""

    @abstractmethod
    def is_valid(self, reading: Any) -> bool:
        """True when the read produced a usable pack."""

    @abstractmethod
    def verdict(self, reading: Any) -> Verdict:
        ...

    @abstractmethod
    def verdict_word(self, v: Verdict, model: str = "", charger_locked: bool = True) -> str:
        """The gamme's on-screen word for a verdict, in the active language. ``model`` (the
        stored model string) lets a gamme word it per pack, e.g. LXT 14.4 V reads LOCKED;
        ``charger_locked`` (the stored flag) lets LXT read RESET ERROR when only the error
        flag is set. A gamme without that split ignores it."""

    @abstractmethod
    def describe(self, reading: Any, ctx: ViewContext) -> ReadingView:
        """The declarative view of a reading (localized text, semantic colours)."""

    # ---- storage --------------------------------------------------------------------
    @abstractmethod
    def to_row(self, reading: Any) -> Dict[str, Any]:
        """Flatten a reading into ``readings`` columns (core + ``gamme_data_json`` +
        ``raw_frame_hex`` + ``verdict`` + ``verdict_detail``). Omitted columns store NULL."""

    def row_metrics(self, row, temp_unit: str = "C") -> Dict[str, str]:
        """Label -> value pairs summarising one stored row, for the history compare table."""
        return {}

    def compare_extra(self, row_a, row_b) -> str:
        """Gamme-specific text for the history compare window (e.g. a raw-frame diff)."""
        return ""

    def detail_lines(self, row) -> List[str]:
        """Extra lines for the history 'full reading' dump, from a stored row."""
        return []

    # ---- optional pieces --------------------------------------------------------------
    def demo_packs(self) -> Dict[str, Callable[[], BridgeClient]]:
        """Named canned packs (fake bridges) for exploring the app without hardware."""
        return {}

    def seed_demo_history(self, conn) -> int:
        """Insert demo history rows; returns how many were added (0 if already seeded)."""
        return 0

    def pack_answered(self, reading: Any) -> bool:
        """For a reading that is not valid: did a pack answer part of the read (True), or nothing at
        all (False)? A pack that answered in part must not be reported as absent."""
        return False

    def bridge_repair_offer(self, bridge: BridgeClient, reading: Any) -> Optional[RepairOffer]:
        """A PC-triggered repair this gamme can offer over the bridge for ``reading``, or None when it
        has none. Probing must be READ-ONLY (it runs on every read to set the button's state)."""
        return None

    def bridge_repair_run(self, bridge: BridgeClient, reading: Any = None) -> RepairOutcome:
        """Run the repair offered above for ``reading``. Only called after the user confirmed; when the
        pack attached now is not that one, nothing is written. May raise
        BridgeError (outcome unknown): the caller shows it and asks for a re-read, never a retry."""
        raise NotImplementedError

    def repair_frame_class(self) -> Optional[type]:
        """A custom Repair screen (a CTkFrame subclass taking ``(master, app)``), or None to
        use the generic advisor screen built from ``ReadingView.repair_page``."""
        return None
