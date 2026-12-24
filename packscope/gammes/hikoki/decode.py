"""Raw register fields -> engineering values. Mirrors PocketOBI-BSL/decode.cpp.

Field convention (same as the firmware): ``f[k]`` is the k-th data field of a register
frame; a missing index reads as ``-1``. The bridge hands us exactly the firmware's own
field arrays (opcode 0x10), so this runs the same indexing the device does.
"""

from __future__ import annotations

from typing import Callable, Optional, Sequence, Tuple

from . import errclass
from .model import MVBatteryData, f32
from .verdict import (mv_is_18v_model, mv_lock_byte, mv_lock_flags_from, mv_maker_broken,
                      mv_pack_locked, mv_soc_pct)

# read_register(reg) -> list of fields, or None when the register did not answer.
RegisterReader = Callable[[int], Optional[Sequence[int]]]


# Fields R1004 must carry to be decoded: f[0..24] (fuse = f[24] = R1004[25]). A shorter
# frame is "not read", never decoded with -1 holes (a hole at f[19] would fake a lockout).
# Mirrors MV_R1004_MIN_FIELDS in PocketOBI-BSL/decode.cpp.
R1004_MIN_FIELDS = 25
# Fields R1003 must carry: f[0..17], up to the last error-code slot. A shorter log would read the
# missing slots as empty and could drop an over-charge or short code: no log, no reading.
# Mirrors MV_R1003_MIN_FIELDS in PocketOBI-BSL/decode.cpp.
R1003_MIN_FIELDS = 18

# Model id -> public product name (mirrors modelName() in decode.cpp). Ids 1, 4, 5 and 12 are
# not batteries; an id not listed reads "MV pack".
MODEL_NAMES = {
    2: "BSL36A18", 3: "BSL36B18", 6: "BSL1215", 7: "BSL1240M", 8: "BSL1225M", 9: "BSL36C18",
    10: "BSL36A18B", 11: "BSL36B18B", 13: "BSL1820M", 14: "BSL1830M", 15: "BSL1840M",
    16: "BSL1850MA", 17: "BSL36A18X", 25: "BSL36A18X", 18: "BSL36B18X", 27: "BSL36B18X",
    19: "BSL36A18BX", 26: "BSL36A18BX", 20: "BSL36B18BX", 28: "BSL36B18BX", 21: "BSL1220M",
    22: "BSL3640MVT", 23: "BSL3640MVBT", 24: "BSL1240MT",
}


def _nd(f: Sequence[int], k: int) -> int:
    return f[k] if 0 <= k < len(f) else -1


def _u8(v: int) -> int:
    return v & 0xFF


def _u16(v: int) -> int:
    return v & 0xFFFF


def model_name(model_id: int) -> str:
    """Model id -> public product name; an unknown id reads "MV pack"."""
    return MODEL_NAMES.get(model_id, "MV pack")


def decode_all(read_register: RegisterReader,
               seen_1016: Optional[Tuple[int, str]] = None) -> MVBatteryData:
    """Read R1001/R1004/R1010/R1003/R1009/R1016 and decode them. ``valid`` stays False when the
    identity (R1001, model id), the live frame (R1004) or the error log (R1003) is missing or too
    short — same rule as the firmware. ``seen_1016`` is the (model id, serial) of a pack that answered
    R1016 earlier in this session: a miss on that pack is a failed read, not a clear seventh byte."""
    b = MVBatteryData()

    # --- R1001: identity ---
    f = read_register(1001)
    if f is not None:
        b.raw["R1001"] = list(f)
    if f is not None and len(f) > 2:
        b.model_id = _u8(_nd(f, 2))
        b.model = model_name(b.model_id)
        b.soft_version = _u8(_nd(f, 3))   # R1001[4] (per-variant table selection)
        b.mfg_y, b.mfg_m, b.mfg_d = _u8(_nd(f, 8)), _u8(_nd(f, 9)), _u8(_nd(f, 10))
        if len(f) > 13:
            b.serial = "%02d%02d%02d%02d%02d%02d" % (
                b.mfg_y, b.mfg_m, b.mfg_d, _nd(f, 11), _nd(f, 12), _nd(f, 13))
    else:
        # No model id = no reading, as the firmware: the id picks the lock masks (R1004[18] b0 is a
        # lock only on the B family), the 18 V vs 36 V layout and the LIKELY rating.
        b.model = model_name(0)
        return b                           # valid stays False
    # 18 V line = the BSL18xxM models (ids 13..16): one 5S bank, reported in both bank fields.
    b.is_18v = mv_is_18v_model(b.model_id)

    # --- R1004: live state ---
    f = read_register(1004)
    if f is None or len(f) < R1004_MIN_FIELDS:
        return b
    b.raw["R1004"] = list(f)
    b.bank_l_v = f32(_nd(f, 4) / 1000.0)
    b.cell_l = [f32(_nd(f, 5 + i) / 1000.0) for i in range(5)]
    b.cell_count_l = 5
    b.bank_h_v = f32(_nd(f, 10) / 1000.0)
    # Current: R1004[3] sign (1 = negative = discharge), R1004[4] magnitude (f[2], f[3]).
    b.current_raw = -_nd(f, 3) if _nd(f, 2) else _nd(f, 3)
    # One temperature: R1004[12,13] = sign, magnitude (f[11], f[12]); R1004[14,15] repeat it.
    b.temp_c = float(-_nd(f, 12) if _nd(f, 11) else _nd(f, 12))
    b.led_code = _u8(_nd(f, 15))
    b.lock_flags = mv_lock_flags_from(f, b.model_id)   # R1004[17..22] -> lock_flags[0..5]
    b.fuse_blown = _nd(f, 24) > 0
    b.pack_v = b.bank_h_v if b.is_18v else f32(b.bank_l_v + b.bank_h_v)
    b.cell_spread_l = f32(max(b.cell_l) - min(b.cell_l))
    # State-of-charge ESTIMATE from the 5S bank voltage (36 V: the mean of the two banks).
    b.soc_pct = mv_soc_pct(b.bank_h_v if b.is_18v else f32(f32(b.bank_l_v + b.bank_h_v) / 2.0))

    # --- R1010: usage / counters ---
    f = read_register(1010)
    if f is not None:
        b.raw["R1010"] = list(f)
    if f is not None and len(f) > 2:
        b.charge_count = _u16(_nd(f, 2))
        for i in range(10):
            tid = _nd(f, 15 + i)
            if tid <= 0:
                continue
            b.tool_id.append(_u16(tid))
            b.tool_count.append(_u16(_nd(f, 25 + i)))
        if len(f) > 14:
            b.wake_time_s = _nd(f, 3) * 3600 + _nd(f, 4) * 60 + _nd(f, 5)
            b.work_time_36_s = _nd(f, 6) * 3600 + _nd(f, 7) * 60 + _nd(f, 8)
            b.work_time_18_brushless_s = _nd(f, 9) * 3600 + _nd(f, 10) * 60 + _nd(f, 11)
            b.work_time_18_brush_s = _nd(f, 12) * 3600 + _nd(f, 13) * 60 + _nd(f, 14)

    # --- R1003: error log — only the 10 code slots [8..17] (data slots can hold 8/9). The log
    # feeds the verdict (a logged over-charge or internal short is FAULT): no log, no reading.
    f = read_register(1003)
    if f is None or len(f) < R1003_MIN_FIELDS:
        f = read_register(1003)            # one retry, as the device does (a bus glitch is common)
    if f is not None:
        b.raw["R1003"] = list(f)
    if f is None or len(f) < R1003_MIN_FIELDS:
        return b                           # valid stays False
    for i in range(10):
        code = _nd(f, 8 + i)
        if code <= 0:
            continue
        fam = errclass.family(code)
        if len(b.error_code) < 10:
            b.error_code.append(_u16(code))
            b.error_fam.append(int(fam))
        cls = errclass.error_class(fam)
        if cls == errclass.Cls.FAULT:
            b.code_fault = True
            if b.fault_fam == errclass.Fam.NONE:
                b.fault_fam = int(fam)
            if errclass.non_resettable(fam):
                b.critical_over_charge = True
        elif cls == errclass.Cls.SUSPECT:
            b.code_suspect = True
            if b.suspect_fam == errclass.Fam.NONE:
                b.suspect_fam = int(fam)

    # --- R1009: cumulative counters — display enrichment, never a verdict input ---
    f = read_register(1009)
    if f is not None:
        b.raw["R1009"] = list(f)
    if f is not None and len(f) > 2:
        b.has_error_history = any(v != 0 for v in f[2:])
    if f is not None and len(f) > 29:
        b.hist_over_charge = _u16(_nd(f, 2))
        b.hist_over_discharge = _u16(sum(_nd(f, i) for i in range(6, 11)))
        b.hist_over_current = _u16(_nd(f, 5) + _nd(f, 11) + _nd(f, 12) + _nd(f, 13) + _nd(f, 14))
        b.hist_high_temp = _u16(_u16(_nd(f, 3)) + _u16(_nd(f, 15))
                                + sum(_u16(_nd(f, i)) for i in range(16, 20)))
        b.hist_unbalance = _u16(_nd(f, 4) + _nd(f, 20) + _nd(f, 26) + _nd(f, 27)
                                + _nd(f, 28) + _nd(f, 29))
        b.hist_detect_err = _u16(sum(_nd(f, i) for i in range(21, 26)))

    # --- R1016, read last as optional: the seventh lock byte, lock_flags[6] = R1016[69] (f[68]).
    # A miss is not "byte 7 clear" (firmware readAllData): ask again (the device wakes the pack first
    # after a miss). Still missing on a pack that answered it earlier this session, or a frame too
    # short to hold R1016[69]: no reading. Still missing on a pack never seen answering it: a pack
    # without R1016, the seventh byte stays 0.
    f16 = read_register(1016)
    if f16 is None:
        # The bridge answers the same "no reply" for a pack without R1016, one that went mute and one
        # that was pulled. The identity first (asked twice: a wake can miss once), as the firmware does:
        # a pack swapped here would lend its seventh lock byte to this one.
        again = read_register(1001) or read_register(1001)
        if again is None or again[2:3] + again[8:14] != b.raw["R1001"][2:3] + b.raw["R1001"][8:14]:
            return b                       # valid stays False
        f16 = read_register(1016)
        if f16 is None and seen_1016 == (b.model_id, b.serial):
            return b
    if f16 is not None and len(f16) <= 68:
        b.raw["R1016"] = list(f16)
        return b
    if f16 is not None:
        b.raw["R1016"] = list(f16)
        if len(f16) > 68:
            b.lock_flags[6] = mv_lock_byte(_nd(f16, 68))
        # The fault snapshot, R1016[3..24] = f[2..23] (decode.cpp): current sign and magnitude,
        # bank L, its cells, bank H, temperature, the six lock bytes, IO-detect, fuse.
        if len(f16) > 23:
            if _nd(f16, 4) > 0:
                b.stored_valid = True
                b.stored_current_raw = -_nd(f16, 3) if _nd(f16, 2) else _nd(f16, 3)
                b.stored_bank_l_v = _nd(f16, 4) / 1000.0
                b.stored_cell_l_v = [_nd(f16, 5 + i) / 1000.0 for i in range(5)]
                b.stored_bank_h_v = _nd(f16, 10) / 1000.0
                b.stored_temp_c = float((-1 if _nd(f16, 11) else 1) * _nd(f16, 12))
            b.trip_flags = [mv_lock_byte(_nd(f16, 15 + i)) for i in range(6)]
            b.trip_valid = any(b.trip_flags)
            b.trip_io = [mv_lock_byte(_nd(f16, 21)), mv_lock_byte(_nd(f16, 22))]
            b.trip_fuse = _nd(f16, 23) > 0
    # Derived from the lock bytes (mvRefreshLockDerived): R1004[20], the pack's own lock and the
    # maker's per-model mask. Display only, never the verdict.
    b.broken_mask = b.lock_flags[3]
    b.locked_fw = mv_pack_locked(b.model_id, b.lock_flags)
    b.maker_broken, b.maker_known = mv_maker_broken(b.model_id, b.lock_flags)

    b.valid = True
    return b
