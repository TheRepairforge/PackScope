"""Error-code classifier — mirrors PocketOBI-BSL/errclass.cpp.

Maps a raw error-log code to our own family + verdict class by numeric range.
Ranges and short labels are our own; keep them identical to the firmware's.
"""

from __future__ import annotations

from enum import IntEnum


class Fam(IntEnum):
    NONE = 0
    OVERCHARGE = 1      # FAULT, non-resettable
    SHORT = 2           # FAULT (safety)
    TEMP_SENSOR = 3     # FAULT but repairable (resolder / replace the NTC)
    OVERCHARGE1 = 4     # SUSPECT
    OVERCURRENT = 5
    HIGH_TEMP = 6
    UNBALANCE = 7
    CELL_ABNORMAL = 8
    SYSTEM = 9
    BROKEN_DETECT = 10
    OVERDISCHARGE = 11  # INFO
    PARTIAL_CHG = 12    # INFO


class Cls(IntEnum):
    INFO = 0
    SUSPECT = 1
    FAULT = 2


def family(code: int) -> Fam:
    """Raw error code -> family. Order matters (most severe / most specific first)."""
    if code <= 0:
        return Fam.NONE
    if code in (8, 9, 108, 109, 216, 217):
        return Fam.OVERCHARGE
    if 186 <= code <= 188:
        return Fam.SHORT
    if code in (67, 68, 69, 70, 75, 167, 168, 169, 170, 175):
        return Fam.TEMP_SENSOR
    if 1 <= code <= 6 or 101 <= code <= 106:
        return Fam.OVERCHARGE1
    if code == 19 or 144 <= code <= 149 or code in (206, 207):
        return Fam.OVERCURRENT
    if (code in (11, 12, 82, 83, 89, 182, 183, 189, 201, 202)
            or 51 <= code <= 60 or 151 <= code <= 160):
        return Fam.HIGH_TEMP
    if code in (78, 79, 80, 85, 178, 179, 180, 185):
        return Fam.UNBALANCE
    if 21 <= code <= 26:
        return Fam.CELL_ABNORMAL
    if code in (72, 73, 74, 76, 172, 173, 174, 176):
        return Fam.SYSTEM
    if code in (221, 222):
        return Fam.BROKEN_DETECT
    if (28 <= code <= 43 or 128 <= code <= 143 or code in (211, 212, 90, 190)):
        return Fam.OVERDISCHARGE
    if 14 <= code <= 17 or 162 <= code <= 165:
        return Fam.PARTIAL_CHG
    return Fam.NONE


def error_class(f: Fam) -> Cls:
    if f in (Fam.OVERCHARGE, Fam.SHORT, Fam.TEMP_SENSOR):
        return Cls.FAULT
    if f in (Fam.OVERCHARGE1, Fam.OVERCURRENT, Fam.HIGH_TEMP, Fam.UNBALANCE,
             Fam.CELL_ABNORMAL, Fam.SYSTEM, Fam.BROKEN_DETECT):
        return Cls.SUSPECT
    return Cls.INFO


def non_resettable(f: Fam) -> bool:
    """Over-charge / over-voltage: the lockout reset will not clear it."""
    return f == Fam.OVERCHARGE


_LABELS = {
    Fam.OVERCHARGE: "Over-charge",
    Fam.SHORT: "Internal short",
    Fam.TEMP_SENSOR: "Temp sensor",
    Fam.OVERCHARGE1: "Over-charge 1",
    Fam.OVERCURRENT: "Over-current",
    Fam.HIGH_TEMP: "High temp",
    Fam.UNBALANCE: "Unbalance",
    Fam.CELL_ABNORMAL: "Cell abnormal",
    Fam.SYSTEM: "Sensor error",
    Fam.BROKEN_DETECT: "Broken flag",
    Fam.OVERDISCHARGE: "Over-discharge",
    Fam.PARTIAL_CHG: "Partial charge",
}


def family_label(f: Fam) -> str:
    return _LABELS.get(f, "-")
