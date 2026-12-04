"""The cross-gamme verdict enum (DECISIONS D3/D28).

Every gamme reaches one of these five states by its own rules; the traffic-light meaning is
the same on every brand's screen. The ``.value`` strings are the stable database
identifiers — never store the display word.
"""

from __future__ import annotations

from enum import Enum


class Verdict(str, Enum):
    UNKNOWN = "UNKNOWN"              # no valid pack
    HEALTHY = "HEALTHY"             # green
    REPAIRABLE = "REPAIRABLE"       # yellow: a false lockout our unlock/reset may clear
    SUSPECT = "SUSPECT"             # orange: soft / empirical hint, investigate
    REAL_FAULT = "REAL_FAULT"      # red: confirmed hardware fault
    # No gamme produces these any more: the HiKOKI verdict mirrors PocketOBI-BSL/verdict.cpp,
    # which has the four tiers above (2026-11-22). Kept so rows an earlier Desk build stored
    # still load and render; never remove a stored .value.
    NEEDS_CHARGE = "NEEDS_CHARGE"   # amber: a recoverable over-discharge - charge, then re-read
    DEAD = "DEAD"                   # muted: no serial after wake+warmup (hard-lock / brown-out)
    IMBALANCE = "IMBALANCE"         # amber: a recoverable imbalance latch - balance-charge, re-read


# Semantic colour key per verdict (resolved to a palette colour by the UI).
VERDICT_KIND = {
    Verdict.HEALTHY: "green",
    Verdict.REPAIRABLE: "amber",
    Verdict.NEEDS_CHARGE: "amber",
    Verdict.IMBALANCE: "amber",
    Verdict.SUSPECT: "orange",
    Verdict.REAL_FAULT: "red",
    Verdict.DEAD: "muted",
    Verdict.UNKNOWN: "muted",
}


def verdict_kind(v: Verdict) -> str:
    return VERDICT_KIND.get(v, "muted")
