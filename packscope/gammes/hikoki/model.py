"""Data model + thresholds for the HiKOKI MultiVolt (two-bank) decoder.

Mirrors PocketOBI-BSL's ``MVBatteryData`` and the threshold #defines in
``pocketobi_bsl.h``. Thresholds are the firmware's (provisional there too); never
re-guess them here.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from enum import Enum
from typing import List

from ...core.verdict import Verdict  # noqa: F401

# --- Thresholds (pocketobi_bsl.h) — keep in lockstep with the firmware -----------
CELL_V_DEAD = 2.0    # below this a cell is dead/unrecoverable -> FAULT
CELL_V_CRIT = 3.0    # bar colour: critically low (display only)
CELL_V_MIN = 2.5     # healthy minimum; [DEAD, MIN) = recoverable over-discharge
DIFF_WARN = 0.15     # imbalance: warn (display only)
DIFF_BAD = 0.30      # imbalance spread -> FAULT
DIFF_BANK_CHECK = 0.06  # D85: bank L vs H per-cell average on an unlocked pack -> SUSPECT (0.30 V over 5S)


def f32(x: float) -> float:
    """Round to IEEE-754 single precision, as the firmware's ``float`` arithmetic does.

    The verdict compares float32 values against float32 thresholds; emulating it keeps
    the Desk's tier identical to the device's even for a spread right at a threshold.
    """
    return struct.unpack("f", struct.pack("f", x))[0]


class ResetConfidence(str, Enum):
    NONE = "NONE"        # nothing a reset could act on
    LIKELY = "LIKELY"    # every set lock bit cleared and held on the bench
    FUTILE = "FUTILE"    # over-charge / over-voltage: refused
    POSSIBLE = "POSSIBLE"  # any other non-fault lock (D83): offered, may clear, may re-lock


@dataclass
class MVBatteryData:
    valid: bool = False
    model_id: int = 0
    model: str = ""
    is_18v: bool = False
    # Bank L — per-cell exposed
    cell_count_l: int = 5
    cell_l: List[float] = field(default_factory=lambda: [0.0] * 5)   # V; 0.0 = dead
    bank_l_v: float = 0.0
    # Bank H — total only
    bank_h_v: float = 0.0
    pack_v: float = 0.0
    cell_spread_l: float = 0.0
    # One temperature, C: R1004[12,13]; R1004[14,15] repeat it (decode.cpp tempC).
    temp_c: float = 0.0
    # Live current, signed: R1004[4] magnitude, negative when R1004[3] = 1 (discharge). Raw units
    # (probably mA, not bench-pinned). Display only, never a verdict input (decode.cpp currentRaw).
    current_raw: int = 0
    led_code: int = 0
    soft_version: int = 0        # R1001[4] BMS firmware version (per-variant table selection)
    charge_count: int = 0
    # R1010 per-tool usage: raw id + count (category resolved by toolcat)
    tool_id: List[int] = field(default_factory=list)
    tool_count: List[int] = field(default_factory=list)
    wake_time_s: int = 0
    work_time_36_s: int = 0
    work_time_18_brushless_s: int = 0
    work_time_18_brush_s: int = 0
    fuse_blown: bool = False
    broken_mask: int = 0          # R1004[20] raw byte (= lock_flags[3]); kept for display / old rows
    # The live lock fingerprint, REGISTER ORDER (verdict.cpp): lock_flags[0..5] = R1004[17..22]
    # (R1004[18] b0 masked out: set on unlocked packs too), lock_flags[6] = R1016[69] (0 when R1016
    # does not answer). Every set bit is judged by the verdict.
    lock_flags: List[int] = field(default_factory=lambda: [0] * 7)
    # The pack's own lock (its fault LEDs) from the model's lock mask (mv_pack_locked). Display only.
    locked_fw: bool = False
    # The maker's per-model "broken" mask over the fingerprint. Display only; maker_known = False
    # when no mask is known for the model.
    maker_broken: bool = False
    maker_known: bool = False
    # The fault snapshot in R1016[3..24]: the pack's state at the first qualifying logged event
    # since the last re-arm (a reset re-arms it), not the live reading (decode.cpp). stored_valid =
    # a reading is held (bank L > 0); trip_valid = one of its six lock bytes is set. trip_flags =
    # R1016[16..21] raw, R1004[17..22] order. Display only, never a verdict input.
    stored_valid: bool = False
    stored_bank_l_v: float = 0.0
    stored_bank_h_v: float = 0.0
    stored_temp_c: float = 0.0
    stored_cell_l_v: List[float] = field(default_factory=lambda: [0.0] * 5)
    stored_current_raw: int = 0
    trip_valid: bool = False
    trip_flags: List[int] = field(default_factory=lambda: [0] * 6)
    trip_io: List[int] = field(default_factory=lambda: [0, 0])
    trip_fuse: bool = False
    # State-of-charge ESTIMATE (%) from the 5S bank voltage (mv_soc_pct); -1 = not computed.
    soc_pct: float = -1.0
    # Honest-limit seam: set only after a bench reset failed to clear the live lock.
    mask_survived_reset: bool = False
    # Error registers
    critical_over_charge: bool = False
    code_fault: bool = False
    code_suspect: bool = False
    fault_fam: int = 0
    suspect_fam: int = 0
    error_code: List[int] = field(default_factory=list)
    error_fam: List[int] = field(default_factory=list)
    has_error_history: bool = False
    hist_over_charge: int = 0
    hist_over_discharge: int = 0
    hist_over_current: int = 0
    hist_high_temp: int = 0
    hist_unbalance: int = 0
    hist_detect_err: int = 0
    mfg_y: int = 0
    mfg_m: int = 0
    mfg_d: int = 0
    serial: str = ""
    # raw register fields, kept so a reading can be re-decoded after a decoder fix
    raw: dict = field(default_factory=dict)

    @property
    def serial_no(self) -> str:
        return self.serial
