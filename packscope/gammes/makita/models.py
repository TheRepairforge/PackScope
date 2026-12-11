"""Data model + diagnostic thresholds for PackScope.

The thresholds and the Reading fields are a 1:1 mirror of the PocketOBI
firmware (PocketOBI/PocketOBI.ino) so the desktop app and the on-device
tool always reach the SAME verdict on the same pack. When a firmware
threshold changes, change it here too.

Field names follow the firmware's `BatteryData` struct, not new parallel
naming, per the project spec.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional

from ...core.verdict import Verdict  # noqa: F401  (re-exported for the gamme)


# ---------------------------------------------------------------------------
# Diagnostic thresholds. These MIRROR the firmware #defines of the SAME name in
# PocketOBI.ino (the "Cell diagnostic thresholds" block) — keep the values in sync
# there, which is the single source of truth for the verdict.
# ---------------------------------------------------------------------------
CELL_V_MIN = 2.5    # below this = recoverable over-discharge (SUSPECT), not healthy
CELL_V_DEAD = 2.0   # below this a cell is genuinely dead/unrecoverable (FAULT)
CELL_V_MAX = 4.2    # full cell, bar-scale top
CELL_V_CRIT = 3.0   # critical cell voltage
DIFF_WARN = 0.15    # moderate imbalance, spread in volts
DIFF_BAD = 0.30     # bad imbalance, spread in volts
CELL_V_SENSE = 0.50  # below this = broken sense wire, not a real cell
CELL_V_IMPLAUS = 5.0           # a cell above this is a bad read, not a cell (#54)
PACK_V_IMPLAUS_PER_CELL = 4.4  # pack above cell_count x this (22 V for 5S) = bad read



def f32(x: float) -> float:
    """Round to IEEE-754 single precision, as the firmware's ``float`` arithmetic does.

    The firmware stores cells and the spread as ``float`` and compares them against
    ``float`` thresholds (0.30f is not 0.30). Emulating it keeps the Desk's verdict
    identical to the device's for a spread right at a threshold.
    """
    return struct.unpack("f", struct.pack("f", x))[0]


def pack_v_out_of_range(r: "Reading") -> bool:
    """Pack voltage outside the firmware's read window (readAllData: packVoltage < 5.0f or >
    cellCount * PACK_V_IMPLAUS_PER_CELL, in float). Such a read is no pack on the device, so
    the Desk marks it invalid too and never stores it."""
    return r.pack_voltage < 5.0 or r.pack_voltage > f32(len(r.cell) * f32(PACK_V_IMPLAUS_PER_CELL))


# Raw temperature word (0.1 K) that can be a reading at all (#94 M2, firmware TEMP_RAW_MIN/MAX):
# -100 C .. +250 C. Outside it the word was not answered (0xFFFF, a tail trending to 0xFF, a
# missed 00 00): no read, never a thermistor verdict. A dead sensor pins near -30 C or ~99 C.
TEMP_RAW_MIN = 1732
TEMP_RAW_MAX = 5232
TEMP_MIN_PLAUS = -20.0  # plausible temperature window, low end
TEMP_MAX_PLAUS = 80.0   # plausible temperature window, high end
TEMP_SPREAD_BAD = 10.0  # two in-range sensors disagreeing by more => suspect NTC
TEMP_WARM_C = 45.0      # Desk advisory only: above this a probe reads "warm" (let it cool)


def valid_ymd(year: int, month: int, day: int) -> bool:
    """Plausible pack date (ino: fmtPackDate). Old packs read the ROM/assembly-date
    bytes back as all-FF (-> 2255/255/255) or leave them 0; only a real date formats."""
    return 2005 <= year <= 2099 and 1 <= month <= 12 and 1 <= day <= 31


class HwFault(str, Enum):
    """Stage-1 hardware fault classes (PocketOBI.ino, enum HwFault)."""

    NONE = "NONE"
    SENSE_WIRE = "SENSE_WIRE"    # a cell near 0 V while the pack is alive
    WEAK_CELL = "WEAK_CELL"      # a cell below the minimum
    IMBALANCE = "IMBALANCE"      # spread too wide
    THERMISTOR = "THERMISTOR"    # pinned sensor / sensors disagree



def is_14v_model(model) -> bool:
    """A 14.4 V LXT pack (4 cells) by its model string: a BL14xx model (firmware:
    strncmp(model, "BL14", 4)), or the voltage-class label shown for a silent-model
    14.4 V pack whose exact model cannot be read (#43)."""
    return bool(model) and (model.startswith("BL14") or model == "LXT 14.4V")

@dataclass
class Reading:
    """One decoded pack reading. Mirrors the firmware `BatteryData` struct.

    Populated by the functions in ``decode.py`` (apply_static / apply_live /
    apply_extended). A freshly-constructed Reading is ``valid == False`` until
    a static read succeeds.
    """

    # --- identity / static ---
    valid: bool = False
    model: str = ""
    command_version: str = ""          # "" = standard, "F0513" = older generation
    cell_count_override: Optional[int] = None   # 4 when a silent-model pack is found 4S from its cells (#43)
    rom_id: bytes = b""                # 8-byte ROM ID
    msg: bytes = b""                   # raw 32-byte "battery message" frame
    raw_model: bytes = b""             # raw MODEL_CMD payload (kept for re-decode)
    raw_live: bytes = b""              # raw READ_DATA payload (kept for re-decode)
    charge_count: int = 0
    locked: bool = False               # BMS internal lock, msg[20] low nibble > 0
    charger_locked: bool = False       # charger will refuse: nybble34 / CS0 / CS2
    error_code: int = 0                # msg[19]
    capacity_ah: float = 0.0
    battery_type: int = 0
    mfg_year: int = 0
    mfg_month: int = 0
    mfg_day: int = 0
    overload_pct: int = 0              # decoded from msg[25]
    overdischarge_pct: int = 0         # decoded from msg[24]
    health_est_pct: int = 0            # ESTIMATE from cycle count, not the BMS gauge

    # --- live ---
    pack_voltage: float = 0.0
    cell: List[float] = field(default_factory=lambda: [0.0] * 5)
    cell_diff: float = 0.0
    temp_cell: float = 0.0             # "Sensor 1", offset 14 (label unverified)
    temp_mosfet: float = -1.0          # "Sensor 2", offset 16 (-1 if unavailable)
    board_temp_valid: bool = False     # False = single-sensor read (F0513 cell path): ignore temp_mosfet
    temp_cell_valid: bool = True       # False = a genuine F0513 pack whose temperature read did not answer (#94 M2)

    # --- extended (D4/D6), read only on standard packs ---
    ext_valid: bool = False
    latched_fault: bool = False        # DISABLED (D24): D6 0x58D/0x309 is the model's resting constant, not a latch. Always False. Raw bytes in fault_marker_a/b.
    soc_raw: int = 0                   # D4 0x150: charge level (SOC), NOT health
    od_event_count: int = 0            # D4 0x0BA: over-discharge event count
    ol_event_count: int = 0            # D4 0x08D: over-load event count
    od_wear_pct: int = 0               # SECONDARY/UNPROVEN
    ol_wear_pct: int = 0               # SECONDARY/UNPROVEN
    fault_marker_a: int = 0            # raw D6 0x58D
    fault_marker_b: int = 0            # raw D6 0x309
    asm_year: int = 0
    asm_month: int = 0
    asm_day: int = 0

    @property
    def is_f0513(self) -> bool:
        return self.command_version == "F0513"

    @property
    def cell_count(self) -> int:
        """4 for a 14.4 V LXT pack (model BL14xx), else 5 (firmware readStaticInfo, #28).

        A 4S pack answers like an 18 V pack. A silent model ("LXT ?") has no BL14xx string,
        so it is found 4S from its cells instead (``cell_count_override``, set in
        ``apply_live_f0513`` like the firmware readF0513Cells, #43); without that override a
        5S pack with a broken cell-5 sense line still reads as 5S."""
        if self.cell_count_override is not None:
            return self.cell_count_override
        return 4 if is_14v_model(self.model) else 5

    @property
    def read_only(self) -> bool:
        """14.4 V pack: read and diagnose only, no unlock / error reset (firmware packReadOnly)."""
        return self.cell_count == 4

    @property
    def rom_hex(self) -> str:
        """ROM ID as Makita's tool prints it: uppercase hex, no separators."""
        return self.rom_id.hex().upper()

    @property
    def serial_no(self) -> str:
        """Serial number = the ROM ID, as 16-char uppercase hex (Makita format)."""
        return self.rom_hex

    def mfg_date_iso(self) -> Optional[str]:
        if not self.mfg_year:
            return None
        if not valid_ymd(self.mfg_year, self.mfg_month, self.mfg_day):
            return "?"      # garbage ROM (all-FF) -> "?" not "2255-255-255" (ino: fmtPackDate)
        return f"{self.mfg_year:04d}-{self.mfg_month:02d}-{self.mfg_day:02d}"
