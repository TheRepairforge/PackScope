"""Verdict engine — mirrors PocketOBI-BSL/verdict.cpp and reset.cpp (resetConfidence).

Four tiers (HEALTHY / REPAIRABLE / SUSPECT / FAULT), top-down, first match wins, in exactly the
firmware's order. The verdict is derived from the decoded raw fields only; nothing the device
computed crosses the bridge (D13). The reason / action are stable codes (the firmware StrId names
without their ``S_`` prefix); the UI maps them to localized text.

The live lock state is the seven-byte fingerprint in REGISTER ORDER:
``lock_flags[0..5] = R1004[17..22]`` (R1004[18] b0 masked out on read), ``lock_flags[6] = R1016[69]``.
"""

from __future__ import annotations

from enum import IntEnum
from typing import List, Sequence, Tuple

from .errclass import Fam
from ...core.verdict import Verdict
from .model import (CELL_V_DEAD, CELL_V_MIN, DIFF_BAD, DIFF_BANK_CHECK, MVBatteryData,
                    ResetConfidence, f32)

_DIFF_BAD = f32(DIFF_BAD)
_DIFF_BANK_CHECK = f32(DIFF_BANK_CHECK)

# ---------------- The lock fingerprint (seven bytes) ----------------
# R1004[18] b0 is masked out on read for the non-B families: it was set on unlocked packs (one
# before and after its clear), not a lock. The B family keeps it as a lock bit (its lock mask
# covers all of R1004[18]). Mirrors MV_R1004_18_STATUS_BIT.
MV_R1004_18_STATUS_BIT = 0x01


def mv_lock_byte(v: int) -> int:
    """One lock byte from a raw field (R1004 and R1016[69] alike): <= 0 -> 0, > 255 -> 0xFF."""
    if v <= 0:
        return 0
    if v > 0xFF:
        return 0xFF
    return v


def mv_lock_flags_from(f: Sequence[int], model_id: int) -> List[int]:
    """lock_flags[0..5] from an R1004 field list (f[k] = R1004[k+1], so R1004[17..22] = f[16..21]).
    [6] is zeroed; the R1016 read fills it. Mirrors mvLockFlagsFrom()."""
    out = []
    for i in range(6):
        v = mv_lock_byte(f[16 + i] if 16 + i < len(f) else 0)
        if i == 1 and mv_model_class(model_id) != MC_36B:
            v &= ~MV_R1004_18_STATUS_BIT & 0xFF     # after the byte rule: 0x100 reads 0xFE
        out.append(v)
    out.append(0)
    return out


def mv_any_lock(fl: Sequence[int]) -> bool:
    return any(fl[i] for i in range(7))


def lock_or(fl: Sequence[int]) -> int:
    """The OR of the seven lock bytes: the mask the device reports for a reset (0 = no lock)."""
    o = 0
    for x in fl[:7]:
        o |= x
    return o


# ---------------- Model classes (by model id) ----------------
MC_UNKNOWN, MC_36, MC_36B, MC_18M = range(4)     # mirrors MvModelClass

_MC_36 = frozenset((2, 3, 9, 17, 18, 22, 25, 27))
_MC_36B = frozenset((10, 11, 19, 20, 23, 26, 28))
_MC_18M = frozenset((13, 14, 15, 16))


def mv_model_class(model_id: int) -> int:
    """Model id -> pack family; an id outside the lists is MC_UNKNOWN. Mirrors mvModelClass()."""
    if model_id in _MC_36:
        return MC_36
    if model_id in _MC_36B:
        return MC_36B
    if model_id in _MC_18M:
        return MC_18M
    return MC_UNKNOWN


def mv_is_18v_model(model_id: int) -> bool:
    """18 V line (BSL18xxM, one 5S bank): ids 13..16."""
    return mv_model_class(model_id) == MC_18M


# The maker's per-model "broken" masks over the fingerprint (register order). Display only.
MV_MAKER_MASK = (
    (0, 0, 0, 0, 0, 0, 0),                        # MC_UNKNOWN: no mask known
    (0x42, 0x00, 0xE0, 0x80, 0x00, 0x13, 0x03),   # MC_36
    (0x42, 0x00, 0xC0, 0x00, 0x00, 0x33, 0x03),   # MC_36B
    (0x02, 0x00, 0x00, 0x80, 0x00, 0x00, 0x03),   # MC_18M
)


def mv_maker_broken(model_id: int, fl: Sequence[int]) -> Tuple[bool, bool]:
    """(broken, known): a set bit meets the model's maker mask; known = a mask exists."""
    c = mv_model_class(model_id)
    m = MV_MAKER_MASK[c]
    return any(fl[i] & m[i] for i in range(7)), c != MC_UNKNOWN


# The bits that hold the pack's own output off and light its fault LEDs (register order).
# Bench 2026-11-22: agreed with the blinking fault LEDs on all eight packs read. Display only:
# the verdict judges every set bit.
MV_LOCK_MASK = (
    (0x42, 0x00, 0xE0, 0xC0, 0x00, 0x93, 0x07),   # MC_UNKNOWN: as MC_36
    (0x42, 0x00, 0xE0, 0xC0, 0x00, 0x93, 0x07),   # MC_36
    (0x40, 0xFF, 0xCF, 0x3F, 0x00, 0x7C, 0x07),   # MC_36B
    (0x02, 0x00, 0x00, 0xC0, 0x00, 0x80, 0x07),   # MC_18M
)


def mv_pack_locked(model_id: int, fl: Sequence[int]) -> bool:
    m = MV_LOCK_MASK[mv_model_class(model_id)]
    return any(fl[i] & m[i] for i in range(7))


# ---------------- What each lock bit is about ----------------
class LockClass(IntEnum):
    """Mirrors MvLockClass (our own labels; OTHER = trigger not pinned)."""
    NONE = 0
    OVERVOLT = 1
    CELL = 2
    IMBALANCE = 3
    OVERDISCH = 4
    CHARGE = 5
    CURRENT = 6
    THERMAL = 7
    OTHER = 8


_L = LockClass
_O = LockClass.OTHER
MV_BIT_CLASS = (
    # b0          b1            b2            b3            b4            b5            b6            b7
    (_L.OVERVOLT, _L.CHARGE, _O, _L.THERMAL, _O, _L.THERMAL, _L.CELL, _O),                          # R1004[17]
    (_L.OVERDISCH, _L.OVERDISCH, _O, _L.OVERDISCH, _L.CURRENT, _L.CURRENT, _L.CURRENT, _L.CURRENT),  # R1004[18]
    (_O, _L.THERMAL, _L.THERMAL, _L.CHARGE, _L.THERMAL, _L.THERMAL, _L.CHARGE, _L.CHARGE),           # R1004[19]
    (_L.THERMAL, _L.OVERVOLT, _L.OVERVOLT, _L.CHARGE, _O, _O, _L.IMBALANCE, _L.OVERDISCH),           # R1004[20]
    (_L.IMBALANCE,) * 8,                                                                            # R1004[21]
    (_O, _L.OVERDISCH, _O, _O, _L.CHARGE, _L.CHARGE, _O, _O),                                       # R1004[22]
    (_L.IMBALANCE, _L.IMBALANCE, _L.IMBALANCE, _O, _O, _O, _O, _O),                                  # R1016[69]
)


def mv_lock_bit_class(idx: int, bit: int) -> LockClass:
    if 0 <= idx < 7 and 0 <= bit < 8:
        return MV_BIT_CLASS[idx][bit]
    return LockClass.OTHER


# Bench-characterised clearable (model id, byte index, bits). They grade the reset offer (D83):
# every set bit in this list -> LIKELY; any other lock on a pack that is not a fault -> POSSIBLE.
#   BSL36A18, R1004[20] b7: cleared and held on two packs, negative control passed (2026-09/10).
#   BSL36A18, R1004[22] b4: cleared on the first application and held, fault LEDs off
#   (2026-11-22, one pack).
MV_CLEARABLE = (
    (2, 3, 0x80),
    (2, 5, 0x10),
)


def _clearable_bits(model_id: int, idx: int) -> int:
    m = 0
    for model, i, bits in MV_CLEARABLE:
        if model == model_id and i == idx:
            m |= bits
    return m


def mv_bit_characterised(model_id: int, idx: int, bit: int) -> bool:
    return bool((_clearable_bits(model_id, idx) >> bit) & 1)


def mv_lock_characterised(model_id: int, fl: Sequence[int]) -> bool:
    """True iff at least one bit is set and EVERY set bit is a characterised pair for the model."""
    if not mv_any_lock(fl):
        return False
    return not any(fl[i] & ~_clearable_bits(model_id, i) for i in range(7))


_REASON_ORDER = (LockClass.OVERVOLT, LockClass.CELL, LockClass.IMBALANCE, LockClass.OVERDISCH,
                 LockClass.CHARGE, LockClass.CURRENT, LockClass.THERMAL, LockClass.OTHER)


def mv_lock_bits(fl: Sequence[int]) -> List[Tuple[int, int]]:
    """Every set lock bit as (byte index, bit), register order."""
    return [(i, bit) for i in range(7) for bit in range(8) if (fl[i] >> bit) & 1]


def mv_lock_reason_class(model_id: int, fl: Sequence[int]) -> LockClass:
    """The most severe class among the set bits that are NOT characterised (NONE if none)."""
    classes = {mv_lock_bit_class(i, bit) for i, bit in mv_lock_bits(fl)
               if not mv_bit_characterised(model_id, i, bit)}
    for want in _REASON_ORDER:
        if want in classes:
            return want
    return LockClass.NONE


# The snapshot's own order (mvTripClass): the classes of the events that take it (cell abnormal,
# unbalance, extreme over-discharge, short, high temperature) first; over-voltage is not one of
# them and ranks after (two over-discharge snapshots on the bench also held R1004[17] b0).
_TRIP_ORDER = (LockClass.CELL, LockClass.IMBALANCE, LockClass.OVERDISCH, LockClass.CURRENT,
               LockClass.THERMAL, LockClass.CHARGE, LockClass.OVERVOLT, LockClass.OTHER)


def mv_trip_class(model_id: int, fl: Sequence[int]) -> LockClass:
    """The class that names the R1016 fault snapshot (the "first trip" line), in _TRIP_ORDER,
    R1004[18] b0 ignored off the B family as on the live read. NONE when nothing is set. Display
    only. Mirrors mvTripClass()."""
    classes = set()
    for i in range(6):
        v = fl[i]
        if i == 1 and mv_model_class(model_id) != MC_36B:
            v &= ~MV_R1004_18_STATUS_BIT & 0xFF
        classes.update(mv_lock_bit_class(i, bit) for bit in range(8) if (v >> bit) & 1)
    for want in _TRIP_ORDER:
        if want in classes:
            return want
    return LockClass.NONE


def mv_lock_overvolt(fl: Sequence[int]) -> bool:
    """A live over-voltage bit (a cell over-charged now): the one lock never offered a reset (D83)."""
    return any(mv_lock_bit_class(i, bit) == LockClass.OVERVOLT for i, bit in mv_lock_bits(fl))


def _uncharacterised_all_overdisch(model_id: int, fl: Sequence[int]) -> bool:
    """At least one uncharacterised set bit, and every one of them is over-discharge class."""
    classes = [mv_lock_bit_class(i, bit) for i, bit in mv_lock_bits(fl)
               if not mv_bit_characterised(model_id, i, bit)]
    return bool(classes) and all(c == LockClass.OVERDISCH for c in classes)


_LC_CODE = {LockClass.OVERVOLT: "LC_OVERVOLT", LockClass.CELL: "LC_CELL",
            LockClass.IMBALANCE: "LC_IMBALANCE", LockClass.OVERDISCH: "LC_OVERDISCH",
            LockClass.CHARGE: "LC_CHARGE", LockClass.CURRENT: "LC_CURRENT",
            LockClass.THERMAL: "LC_THERMAL"}


def mv_lock_class_code(c: LockClass) -> str:
    """Reason code naming a lock class (mvLockClassStr: OTHER / NONE -> SUSPECT_LOCK)."""
    return _LC_CODE.get(c, "SUSPECT_LOCK")


def mv_lock_bit_ref(idx: int, bit: int) -> str:
    """Register reference of one fingerprint bit, as the device's Faults page prints it."""
    return f"R1004[{17 + idx}] b{bit}" if idx < 6 else f"R1016[69] b{bit}"


# ---------------- State-of-charge estimate ----------------
_SOC_V = (14.5, 16.0, 16.935, 17.93, 18.705, 19.41, 20.25)
_SOC_P = (0.0, 10.0, 20.0, 40.0, 60.0, 80.0, 100.0)


def mv_soc_pct(bank_v: float) -> float:
    """Linear between 5S-bank breakpoints (V -> %). An estimate, labelled so on screen. Float32
    arithmetic like the firmware's mvSocPct()."""
    v = f32(bank_v)
    V = [f32(x) for x in _SOC_V]
    if v <= V[0]:
        return 0.0
    if v >= V[6]:
        return 100.0
    for i in range(6):
        if v <= V[i + 1]:
            return f32(_SOC_P[i] + f32(f32(f32(v - V[i]) * f32(_SOC_P[i + 1] - _SOC_P[i]))
                                       / f32(V[i + 1] - V[i])))
    return 100.0


# ---------------- helpers shared by verdict / reason / action ----------------
def _bank_to_bank_bad(b: MVBatteryData) -> bool:
    """Per-cell average of bank L vs bank H (a 5S string); bank H is total-only."""
    if b.is_18v or b.cell_count_l <= 0:
        return False
    avg_l = f32(b.bank_l_v / b.cell_count_l)
    avg_h = f32(b.bank_h_v / 5.0)
    return abs(f32(avg_l - avg_h)) > _DIFF_BAD


def mv_bank_gap_check(b: MVBatteryData) -> bool:
    """D85, as mvBankGapCheck(): bank L vs bank H per-cell average over DIFF_BANK_CHECK (36 V only)."""
    if b.is_18v or b.cell_count_l <= 0:
        return False
    avg_l = f32(b.bank_l_v / b.cell_count_l)
    avg_h = f32(b.bank_h_v / 5.0)
    return abs(f32(avg_l - avg_h)) > _DIFF_BANK_CHECK


def _dead_cell(b: MVBatteryData) -> bool:
    return any(c < CELL_V_DEAD for c in b.cell_l[:b.cell_count_l])


# ===================== computeVerdict =====================
def compute_verdict(b: MVBatteryData) -> Verdict:
    if not b.valid:
        return Verdict.UNKNOWN

    # --- FAULT (hardware fix) ---
    if b.fuse_blown:
        return Verdict.REAL_FAULT
    if b.critical_over_charge:
        return Verdict.REAL_FAULT
    if _dead_cell(b):
        return Verdict.REAL_FAULT
    if b.cell_spread_l > _DIFF_BAD:
        return Verdict.REAL_FAULT
    if _bank_to_bank_bad(b):
        return Verdict.REAL_FAULT
    if b.code_fault:
        return Verdict.REAL_FAULT
    any_lock = mv_any_lock(b.lock_flags)
    if any_lock and b.mask_survived_reset:
        return Verdict.REAL_FAULT            # rule 5 / F5: the lock outlived a reset

    # --- REPAIRABLE (driven by the live lock / measured voltages, not the code log) ---
    cells = b.cell_l[:b.cell_count_l]
    all_over_discharge = all(CELL_V_DEAD <= c < CELL_V_MIN for c in cells)
    balanced = b.cell_spread_l <= _DIFF_BAD
    # A live lock on a pack that is not a fault: REPAIRABLE whatever the bit (D83), except a live
    # over-voltage bit (SUSPECT, reset FUTILE). The characterised pairs grade the offer only.
    if any_lock:
        if balanced and not mv_lock_overvolt(b.lock_flags):
            return Verdict.REPAIRABLE
        return Verdict.SUSPECT
    # Recoverable over-discharge, no lock flag: recharge.
    if all_over_discharge and balanced:
        return Verdict.REPAIRABLE

    # --- SUSPECT (D85): unlocked, but the banks measure apart now. A logged SUSPECT-class code
    # alone is history (the log never empties): the HEALTHY reason notes it instead. ---
    if mv_bank_gap_check(b):
        return Verdict.SUSPECT

    return Verdict.HEALTHY


def verdict_reason(b: MVBatteryData, v: Verdict) -> str:
    """Machine-stable reason code naming the FIRST matching cause (firmware order)."""
    if v == Verdict.REAL_FAULT:
        if b.fuse_blown:
            return "FAULT_FUSE"
        if b.critical_over_charge:
            return "FAULT_OVERCHG"
        if _dead_cell(b):
            return "FAULT_DEAD"
        if b.cell_spread_l > _DIFF_BAD:
            return "FAULT_IMB"
        if _bank_to_bank_bad(b):
            return "FAULT_IMB"
        if b.code_fault:
            if b.fault_fam == Fam.SHORT:
                return "FAULT_SHORT"
            if b.fault_fam == Fam.TEMP_SENSOR:
                return "FAULT_SENSOR"
            return "FAULT_CODE"
        if mv_any_lock(b.lock_flags) and b.mask_survived_reset:
            return "FAULT_RELOCK"
        return "FAULT_LOCK"
    if v == Verdict.REPAIRABLE:
        if not mv_any_lock(b.lock_flags):
            return "REPAIR_OD"
        # An uncharacterised lock names the latch that holds it (D83).
        lc = mv_lock_reason_class(b.model_id, b.lock_flags)
        return mv_lock_class_code(lc) if lc != LockClass.NONE else "REPAIR_LOCK"
    if v == Verdict.SUSPECT:
        # A LIVE lock flag outranks the error log: name the class of the bit that holds the pack.
        lc = mv_lock_reason_class(b.model_id, b.lock_flags)
        if lc != LockClass.NONE:
            return mv_lock_class_code(lc)
        if mv_bank_gap_check(b):
            return "SUSPECT_BANKGAP"         # D85: the live bank gap
        return {Fam.HIGH_TEMP: "SUSPECT_TEMP",
                Fam.OVERCURRENT: "SUSPECT_CURRENT",
                Fam.UNBALANCE: "SUSPECT_UNBAL"}.get(b.suspect_fam, "SUSPECT_CHECK")
    return "NO_FAULT_HIST" if b.code_suspect else "NO_FAULT"   # D85: past events on the Faults page


def verdict_action(b: MVBatteryData, v: Verdict) -> str:
    """What to DO — names the fix for the first matching cause (advisor, D28)."""
    if v == Verdict.HEALTHY:
        return "ACT_USE"
    if v == Verdict.REPAIRABLE:
        return "ACT_UNLOCK" if mv_any_lock(b.lock_flags) else "ACT_RECHARGE"
    if v == Verdict.SUSPECT:
        # A charge first only when EVERY uncharacterised set bit is over-discharge class; any
        # other uncharacterised lock, investigate.
        if _uncharacterised_all_overdisch(b.model_id, b.lock_flags):
            return "ACT_RECHARGE"
        return "ACT_INVESTIGATE"
    if v != Verdict.REAL_FAULT:
        return "ACT_INVESTIGATE"
    if b.fuse_blown:
        return "ACT_CHECK_FUSE"
    if b.critical_over_charge:
        return "ACT_SCRAP"
    if _dead_cell(b):
        return "ACT_REPLACE_CELL"
    if b.cell_spread_l > _DIFF_BAD or _bank_to_bank_bad(b):
        return "ACT_REBALANCE"
    if b.code_fault:
        return "ACT_REPAIR_SENSOR" if b.fault_fam == Fam.TEMP_SENSOR else "ACT_SCRAP"
    if mv_relock_hidden_bank(b, v):
        return "ACT_MEASURE_H"           # #91: 36 V, re-locked, every reported cell fine
    return "ACT_SCRAP"


def mv_relock_hidden_bank(b: MVBatteryData, v: Verdict) -> bool:
    """#91 (firmware mvRelockHiddenBank): a 36 V pack whose lock survived a full reset run while
    the re-lock is the FIRST cause the reason names (no dead cell, spread, bank gap, fuse flag or
    fault code found first). Bank H reports a total only, so one low cell there can hold the lock
    unseen. Not when a set bit is over-voltage, temperature or current class: a low cell does not
    explain those, and a live over-voltage bit says a cell is high, not low."""
    if v != Verdict.REAL_FAULT or b.is_18v or verdict_reason(b, v) != "FAULT_RELOCK":
        return False
    for idx, bit in mv_lock_bits(b.lock_flags):
        if mv_lock_bit_class(idx, bit) in (LockClass.OVERVOLT, LockClass.THERMAL, LockClass.CURRENT):
            return False
    return True


# ===================== reset.cpp: warning + confidence =====================
def reset_non_resettable_warning(b: MVBatteryData) -> bool:
    """Over-charge / over-voltage is not clearable by the lockout reset (the write is refused).
    A logged critical over-charge code, or any live OVERVOLT-class lock bit."""
    if b.critical_over_charge:
        return True
    return mv_lock_overvolt(b.lock_flags)


def reset_confidence(b: MVBatteryData, v: Verdict) -> ResetConfidence:
    if reset_non_resettable_warning(b):
        return ResetConfidence.FUTILE
    if v != Verdict.REPAIRABLE or not mv_any_lock(b.lock_flags):
        return ResetConfidence.NONE
    # D83: every set bit cleared and held on the bench -> LIKELY; any other lock -> POSSIBLE.
    if mv_lock_characterised(b.model_id, b.lock_flags):
        return ResetConfidence.LIKELY
    return ResetConfidence.POSSIBLE


def reset_offered(rc: ResetConfidence) -> bool:
    """The one write gate, as the device's resetOffered(): LIKELY or POSSIBLE."""
    return rc in (ResetConfidence.LIKELY, ResetConfidence.POSSIBLE)
