"""Verdict tests — 5-state logic, ported 1:1 from the firmware.

Ground truth (real packs on the bench):
  * BL1860B — healthy                                          -> HEALTHY
  * BL1830B — faulty thermistor pinned at raw ~2430 (-30 C)    -> REAL_FAULT (red)
  * BL1850B — charger-locked (nibble=3), re-locks on charge     -> REPAIRABLE
  * false lock (healthy cells/temps, charger lock)             -> REPAIRABLE
The D6 "latched" marker was retired (D24): it is the BL1850B resting constant, not a
fault, so it no longer drives a verdict. Sensor-spread is the remaining SOFT signal -> SUSPECT.
"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from packscope.gammes.makita.models import HwFault, Reading, Verdict
from packscope.gammes.makita.verdict import (
    cell_spread_grade,
    compute_verdict,
    find_hardware_fault,
    health_band,
    thermistor_fault,
    thermistor_suspect,
    verdict_label,
)


def test_cell_spread_grade_bound_to_firmware_thresholds():
    assert cell_spread_grade(0.01) == ("EXCELLENT", "green")
    assert cell_spread_grade(0.08) == ("GOOD", "green")
    assert cell_spread_grade(0.20) == ("WARNING", "amber")   # >= DIFF_WARN (0.15)
    assert cell_spread_grade(0.35) == ("CRITICAL", "red")    # >= DIFF_BAD (0.30)


def test_health_band():
    assert health_band(100) == "green"
    assert health_band(80) == "green"     # boundary
    assert health_band(79) == "amber"
    assert health_band(50) == "amber"     # boundary
    assert health_band(49) == "red"
    assert health_band(0) == "red"


def make_reading(cells, t1, t2, locked=False, charger_locked=False,
                 latched=False, valid=True):
    r = Reading(valid=valid)
    r.cell = list(cells)
    r.cell_diff = max(r.cell) - min(r.cell)
    r.pack_voltage = sum(r.cell)
    r.temp_cell = t1
    r.temp_mosfet = t2
    r.board_temp_valid = True   # two-sensor D7 read (single-sensor packs set this False)
    r.locked = locked
    r.charger_locked = charger_locked
    r.latched_fault = latched
    return r


def test_verdict_unknown_when_invalid():
    assert compute_verdict(Reading()) == Verdict.UNKNOWN


def test_verdict_unknown_when_no_live_data():
    # valid=True (static decoded) but no live read yet -> pack ~0 V. Must be UNKNOWN,
    # never HEALTHY (firmware #38 defence-in-depth guard).
    r = make_reading([0.0] * 5, 25.0, 26.0)
    assert compute_verdict(r) == Verdict.UNKNOWN


def test_bl1860b_healthy():
    r = make_reading([4.096] * 5, 32.15, 32.95)
    assert compute_verdict(r) == Verdict.HEALTHY
    assert find_hardware_fault(r)[0] == HwFault.NONE


def test_bl1830b_thermistor_pinned_is_real_fault():
    # A sensor pinned at -30 C = CONFIRMED fault (red), not a suspicion.
    r = make_reading([3.13] * 5, -30.15, 35.35)
    assert thermistor_fault(r) is True
    assert thermistor_suspect(r) is False
    assert compute_verdict(r) == Verdict.REAL_FAULT
    assert find_hardware_fault(r)[0] == HwFault.THERMISTOR


def test_marker_set_but_healthy_reads_healthy():
    # D24: a balanced, unlocked pack whose D6 markers are set (the retired "latched"
    # signal) must read HEALTHY, not SUSPECT. This is the misiukosta false positive (#13).
    r = make_reading([3.72] * 5, 26.05, 27.05, latched=True)
    assert compute_verdict(r) == Verdict.HEALTHY
    assert verdict_label(Verdict.SUSPECT) == "POSSIBLE HW FIX"


def test_sensor_spread_is_suspect():
    # Both sensors in range but disagreeing by > TEMP_SPREAD_BAD (10 C) -> soft
    # SUSPECT (not red). Here 40 C apart.
    r = make_reading([3.9] * 5, 20.0, 60.0)
    assert thermistor_fault(r) is False
    assert thermistor_suspect(r) is True
    assert compute_verdict(r) == Verdict.SUSPECT


def test_false_lock_is_repairable():
    r = make_reading([3.80] * 5, 25.0, 26.0, charger_locked=True, latched=False)
    assert compute_verdict(r) == Verdict.REPAIRABLE
    assert verdict_label(Verdict.REPAIRABLE) == "UNLOCK"


def test_error_flag_only_reads_reset_error():
    # #50: no charger lock, only the BMS error flag -> still REPAIRABLE (stored enum
    # unchanged, D3), but the word names the action that applies: RESET ERROR, as the
    # firmware's verdictText. A 14.4 V pack keeps LOCKED (#28).
    from packscope.gammes.makita.verdict import verdict_key
    r = make_reading([3.99] * 5, 25.0, 25.0, charger_locked=False, latched=False)
    r.locked = True
    assert compute_verdict(r) == Verdict.REPAIRABLE
    assert verdict_label(Verdict.REPAIRABLE, charger_locked=r.charger_locked) == "RESET ERROR"
    assert verdict_key(Verdict.REPAIRABLE, False, False) == "S_RESET_ERR_V"
    assert verdict_key(Verdict.REPAIRABLE, True, False) == "S_LOCKEDV"
    assert verdict_key(Verdict.REPAIRABLE, False, True) == "S_UNLOCK"


def test_lock_plus_marker_is_repairable():
    # D24: the retired marker no longer wins over the lock. A locked pack with the D6
    # marker set reads REPAIRABLE (the lock drives it), not SUSPECT.
    r = make_reading([3.8] * 5, 25.0, 26.0, charger_locked=True, latched=True)
    assert compute_verdict(r) == Verdict.REPAIRABLE


def test_dead_cell_is_real_fault():
    # A cell genuinely below the dead floor (< CELL_V_DEAD 2.0 V) -> FAULT, and the
    # weak-cell path fires before imbalance (D13).
    r = make_reading([3.9, 3.9, 1.5, 3.9, 3.9], 25.0, 26.0)
    assert compute_verdict(r) == Verdict.REAL_FAULT
    fault, group, _ = find_hardware_fault(r)
    assert fault == HwFault.WEAK_CELL and group == 3


def test_uniform_over_discharge_is_suspect_not_fault():
    # Uniform ~2.2 V/cell, no imbalance: recoverable over-discharge (D13) -> orange
    # SUSPECT, NOT red, and it does NOT register as a hardware fault (unlock stays open).
    r = make_reading([2.2] * 5, 25.0, 26.0)
    assert compute_verdict(r) == Verdict.SUSPECT
    assert find_hardware_fault(r)[0] == HwFault.NONE


def test_over_discharged_cell_with_imbalance_is_real_fault():
    # A single cell at 2.1 V (in the recoverable band) but far below the rest is a real
    # bad cell -> surfaces as an imbalance -> FAULT, independent of the absolute level (D13).
    r = make_reading([3.9, 3.9, 2.1, 3.9, 3.9], 25.0, 26.0)
    assert compute_verdict(r) == Verdict.REAL_FAULT
    assert find_hardware_fault(r)[0] == HwFault.IMBALANCE


def test_broken_sense_wire_detected_first():
    r = make_reading([3.9, 0.1, 3.9, 3.9, 3.9], 25.0, 26.0)
    fault, group, _ = find_hardware_fault(r)
    assert fault == HwFault.SENSE_WIRE and group == 2
    assert compute_verdict(r) == Verdict.REAL_FAULT


def test_imbalance_is_real_fault():
    r = make_reading([4.1, 4.1, 4.1, 4.1, 3.5], 25.0, 26.0)  # spread 0.6 > 0.30
    assert compute_verdict(r) == Verdict.REAL_FAULT
    assert find_hardware_fault(r)[0] == HwFault.IMBALANCE


def _live_payload(pack_mv, cells_mv, t1_raw=2981, t2_raw=2981):
    import struct
    return list(struct.pack("<6H", pack_mv, *cells_mv) + b"\0\0" + struct.pack("<2H", t1_raw, t2_raw))


def test_spread_at_threshold_matches_firmware_float():
    """The firmware keeps cells and the spread in float and compares to 0.30f: at exactly
    300 mV the result depends on float rounding, and the Desk must land on the same side."""
    from packscope.gammes.makita.decode import apply_live_standard
    # 3002/2702: float spread 0.30000019 > 0.30f -> red on the device.
    r = Reading(valid=True)
    apply_live_standard(r, _live_payload(15010, [3002, 3002, 3002, 3002, 2702]))
    assert compute_verdict(r) == Verdict.REAL_FAULT
    # 3003/2703: float spread 0.29999995 -> not red on the device.
    r = Reading(valid=True)
    apply_live_standard(r, _live_payload(15015, [3003, 3003, 3003, 3003, 2703]))
    assert compute_verdict(r) != Verdict.REAL_FAULT
    assert cell_spread_grade(r.cell_diff)[1] != "red"


def test_f0513_cell_at_zero_names_its_own_group():
    """An F0513 cell still at 0 V after its re-reads: the imbalance names that group, not the
    lowest one above 0.1 V (PocketOBI #88; firmware hostsim case86RealZero)."""
    r = make_reading([0.0, 3.61, 3.62, 3.60, 3.61], 25.0, 26.0)
    r.command_version = "F0513"
    fault, group, _ = find_hardware_fault(r)
    assert fault == HwFault.IMBALANCE and group == 1
    assert compute_verdict(r) == Verdict.REAL_FAULT


def test_f0513_dropped_cell_read_is_no_pack_not_fault():
    """A 0xFFFF cell (dropped read) invalidates the reading, as readF0513Cells() does."""
    from packscope.gammes.makita.decode import apply_live_f0513
    r = Reading(valid=True)
    apply_live_f0513(r, [3700, 3700, 0xFFFF, 3700, 3700], 2981)
    assert compute_verdict(r) == Verdict.UNKNOWN


def test_d7_marginal_read_is_no_pack_not_fault():
    """#54 / issue #16: a D7 answer whose bytes trend to 0xFF (62-63 V cells, 29.56 V pack)
    is no read, as readLiveData() rejects it - never a HARDWARE FIX on the battery."""
    from packscope.gammes.makita.decode import apply_live_standard
    r = Reading(valid=True)
    apply_live_standard(r, _live_payload(29560, [62320, 63350, 63350, 63480, 63480]))
    assert not r.valid
    assert compute_verdict(r) == Verdict.UNKNOWN


def test_d7_tail_dropout_is_no_read_not_thermistor_fault():
    """#94 M2: the cells answered, the tail of the D7 reply did not. A temperature word of
    0xFFFF decodes to 6280 C; a healthy pack must not become a thermistor fault (readLiveData)."""
    from packscope.gammes.makita.decode import apply_live_standard
    cells = [3950, 3960, 3940, 3950, 3960]
    for t1, t2 in ((2981, 0xFFFF), (0xFFFF, 0xFFFF), (0xFFFF, 2981)):
        r = Reading(valid=True)
        apply_live_standard(r, _live_payload(19760, cells, t1, t2))
        assert not r.valid, (t1, t2)
        assert compute_verdict(r) == Verdict.UNKNOWN
    # Bytes past the two temperature words at 0xFF are fields nobody decodes: still a read.
    r = Reading(valid=True)
    apply_live_standard(r, _live_payload(19760, cells) + [0xFF] * 11)
    assert r.valid
    assert compute_verdict(r) == Verdict.HEALTHY


def test_f0513_unanswered_temperature_is_no_read():
    """#94 M2, single-sensor path (F0513, or a D7-silent standard pack's fallback): a
    temperature read that did not answer (0xFFFF) is no read (readF0513Cells returns false)."""
    from packscope.gammes.makita.decode import apply_live_f0513
    r = Reading(valid=True)
    apply_live_f0513(r, [3950, 3960, 3940, 3950, 3960], 0xFFFF)
    assert not r.valid
    assert compute_verdict(r) == Verdict.UNKNOWN
    r = Reading(valid=True)
    apply_live_f0513(r, [3950, 3960, 3940, 3950, 3960], 2972)
    assert r.valid and abs(r.temp_cell - 24.05) < 0.1


def test_temperature_word_outside_window_is_no_read():
    """#94 M2 (firmware 49abc0f): a temperature word outside TEMP_RAW_MIN..MAX (1732..5232,
    0.1 K = -100..+250 C) was not answered (a tail trending to 0xFF, a missed 00 00): no read,
    on the D7 path and on a D7-silent standard pack's fallback. A dead sensor pinned at
    -30 C (raw 2430) stays inside the window and is still a thermistor fault."""
    from packscope.gammes.makita.decode import apply_live_f0513, apply_live_standard
    cells = [3950, 3960, 3940, 3950, 3960]
    for bad in (0, 1, 1731, 5233, 0xFDE8, 0xFFFE):
        for t1, t2 in ((bad, 2981), (2981, bad)):
            r = Reading(valid=True)
            apply_live_standard(r, _live_payload(19760, cells, t1, t2))
            assert not r.valid, (t1, t2)
        r = Reading(valid=True)                       # command_version "": a fallback read
        apply_live_f0513(r, cells, bad)
        assert not r.valid, bad
    for edge in (1732, 5232):                         # inside the window: a read
        r = Reading(valid=True)
        apply_live_standard(r, _live_payload(19760, cells, edge, 2981))
        assert r.valid and r.temp_cell_valid, edge
        r = Reading(valid=True)
        apply_live_f0513(r, cells, edge)
        assert r.valid and r.temp_cell_valid, edge
    r = Reading(valid=True)
    apply_live_standard(r, _live_payload(19760, cells, 2430, 2981))
    assert r.valid and compute_verdict(r) == Verdict.REAL_FAULT


def test_genuine_f0513_unanswered_temperature_keeps_the_read():
    """#94 M2 (firmware 49abc0f): on a genuine F0513 pack the temperature gates nothing, so an
    unanswered CC 52 word keeps the read with the temperature unknown (tempCellValid=false,
    shown '--'), never 6280 C on screen or in the database."""
    from packscope.gammes.makita import GAMME as MAKITA
    from packscope.gammes.makita.decode import apply_live_f0513
    for bad in (0xFFFF, 0, 5233):
        r = Reading(valid=True, command_version="F0513", model="BL1830")
        apply_live_f0513(r, [3950, 3960, 3940, 3950, 3960], bad)
        assert r.valid and not r.temp_cell_valid, bad
        assert compute_verdict(r) == Verdict.HEALTHY
        assert MAKITA.to_row(r)["temp1_c"] is None
    r = Reading(valid=True, command_version="F0513", model="BL1830")
    apply_live_f0513(r, [3950, 3960, 3940, 3950, 3960], 2972)
    assert r.temp_cell_valid and MAKITA.to_row(r)["temp1_c"] is not None


def test_pack_upper_bound_22v():
    """#54: a pack field past 22 V (5S x 4.4 V, float) is no read; 22.000 V still reads."""
    from packscope.gammes.makita.decode import apply_live_f0513, apply_live_standard
    r = Reading(valid=True)
    apply_live_standard(r, _live_payload(22000, [3600] * 5))
    assert r.valid
    r = Reading(valid=True)
    apply_live_standard(r, _live_payload(22001, [3600] * 5))
    assert compute_verdict(r) == Verdict.UNKNOWN
    r = Reading(valid=True)
    apply_live_f0513(r, [4401, 4401, 4400, 4400, 4400], 2981)   # cell sum 22.002 V
    assert compute_verdict(r) == Verdict.UNKNOWN


def test_pack_below_5v_is_no_read():
    """A pack under 5 V is no read on the device (readAllData: bat.valid = false), so the Desk
    marks it invalid too: the verdict is UNKNOWN and db.insert_reading never stores it."""
    from packscope.gammes.makita.decode import apply_live_f0513, apply_live_standard
    r = Reading(valid=True)
    apply_live_standard(r, _live_payload(4999, [3600] * 5))
    assert not r.valid and compute_verdict(r) == Verdict.UNKNOWN
    r = Reading(valid=True)
    apply_live_standard(r, _live_payload(5000, [1000] * 5))
    assert r.valid
    r = Reading(valid=True)
    apply_live_f0513(r, [999, 1000, 1000, 1000, 1000], 2981)    # cell sum 4.999 V
    assert not r.valid
