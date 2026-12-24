"""HiKOKI MultiVolt decoder tests.

Ground truth: a real BSL36A18 on the bench, one cell reading 0 mV (a dead cell). The
raw register fields below are the firmware's own canned fixture, so decode + verdict
here must land exactly where the device lands on the same pack.
"""

import copy
import os
import sys
import threading
import unittest
import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from packscope.bridge import BridgeError, FakeBridge
from packscope.gammes.hikoki import decode, errclass, protocol
from packscope.core.verdict import Verdict
from packscope.gammes.hikoki.model import ResetConfidence
from packscope.gammes.hikoki.toolcat import tool_category
from packscope.gammes.hikoki.verdict import (compute_verdict, reset_confidence, verdict_action,
                                             verdict_reason, reset_non_resettable_warning,
                                             LockClass, MC_36B, mv_lock_bit_class, mv_lock_byte,
                                             mv_model_class, mv_pack_locked, mv_soc_pct)

R1001 = [200, 1, 2, 18, 1, 1, 1, 0, 19, 1, 26, 13, 42, 20] + [0] * 50
R1004 = [200, 1, 1, 31, 14417, 3655, 3646, 3637, 3479, 0, 13945, 0, 29, 0, 29, 0,
         64, 3, 0, 0, 0, 0, 16, 0, 0]
R1010 = [200, 1, 417, 2480, 28, 19, 49, 20, 37, 0, 0, 53, 0, 0, 0, 10088, 10004,
         0, 0, 0, 0, 0, 0, 0, 0, 1537, 1519, 0, 0, 0, 0, 0, 0, 0, 0, 11, 16, 24,
         0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
R1003 = [200, 1, 64, 3, 0, 0, 0, 0, 26, 173, 180, 178, 173, 179, 102, 179, 101, 15,
         1, 250, 1, 1, 250, 1, 1, 8, 3, 1, 417, 2, 3, 3, 3, 3, 3, 7, 7, 7]
R1009 = [200, 1, 166, 0, 7, 0, 192, 3, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
         0, 0, 255, 0, 0, 0, 1, 9, 1, 0, 410, 410, 410, 410, 410, 410, 0, 0, 0, 410,
         410, 410]


def regs(**over):
    base = {1001: R1001, 1004: R1004, 1010: R1010, 1003: R1003, 1009: R1009, 1016: None}
    base = copy.deepcopy(base)
    for k, v in over.items():
        base[int(k[1:])] = v
    return base


def decoded(**over):
    r = regs(**over)
    return decode.decode_all(lambda reg: r.get(reg))


def healthy_r1004(**cells):
    f = list(R1004)
    f[4], f[5:10], f[10] = 18000, [3600, 3600, 3600, 3600, 3600], 18000
    for i in range(16, 22):               # clear the lock bytes R1004[17..22]: the real base
        f[i] = 0                          # frame is a locked pack
    return f


def nonb_lock_r1004(byte=0x80):
    """A healthy BSL36A18 frame with R1004[20] b7 set (f[19] = 0x80): a bench-characterised
    (model 2, bit) pair."""
    f = healthy_r1004()
    f[19] = byte
    return f


class TestDecodeFixture(unittest.TestCase):
    def setUp(self):
        self.b = decoded()

    def test_identity(self):
        self.assertTrue(self.b.valid)
        self.assertEqual(self.b.model, "BSL36A18")
        self.assertEqual(self.b.charge_count, 417)

    def test_banks_and_cells(self):
        b = self.b
        self.assertAlmostEqual(b.bank_l_v, 14.417, places=3)
        self.assertAlmostEqual(b.bank_h_v, 13.945, places=3)
        self.assertAlmostEqual(b.pack_v, 28.362, places=3)
        self.assertAlmostEqual(b.cell_l[3], 3.479, places=3)
        self.assertEqual(b.cell_l[4], 0.0)
        self.assertAlmostEqual(b.cell_spread_l, 3.655, places=3)
        self.assertEqual(b.temp_c, 29.0)

    def test_usage(self):
        self.assertEqual(self.b.tool_id, [10088, 10004])
        self.assertEqual(self.b.tool_count, [1537, 1519])
        self.assertEqual(tool_category(10088), "Grinder")

    def test_error_log_is_suspect_not_fault(self):
        # Codes in the 10 code slots only: 26 (cell abnormal), 173/174-ish detect,
        # 178/180 unbalance, 101/102 over-charge-1, 15 partial. No FAULT-class code.
        b = self.b
        self.assertEqual(b.error_code, [26, 173, 180, 178, 173, 179, 102, 179, 101, 15])
        self.assertTrue(b.code_suspect)
        self.assertFalse(b.code_fault)
        self.assertFalse(b.critical_over_charge)
        self.assertTrue(b.has_error_history)

    def test_verdict_dead_cell(self):
        v = compute_verdict(self.b)
        self.assertEqual(v, Verdict.REAL_FAULT)
        self.assertEqual(verdict_reason(self.b, v), "FAULT_DEAD")
        self.assertEqual(verdict_action(self.b, v), "ACT_REPLACE_CELL")
        self.assertEqual(reset_confidence(self.b, v), ResetConfidence.NONE)

    def test_missing_live_frame_is_invalid(self):
        b = decoded(R1004=None)
        self.assertFalse(b.valid)
        self.assertEqual(compute_verdict(b), Verdict.UNKNOWN)

    def test_error_log_must_carry_every_code_slot(self):
        # 17 fields would read the last code slot (f[17]) as empty (decode.cpp MV_R1003_MIN_FIELDS)
        log = [200, 1] + [0] * 36
        self.assertFalse(decoded(R1004=healthy_r1004(), R1003=log[:17]).valid)
        self.assertTrue(decoded(R1004=healthy_r1004(), R1003=log[:18]).valid)

    def test_missing_identity_is_invalid(self):
        # No R1001 = no model id: no guessed id 0 (it would drop a B-family lock bit and read an
        # 18 V pack as 36 V), no verdict (firmware decode.cpp, same rule).
        for r1001 in (None, [200, 1]):
            b = decoded(R1001=r1001)
            self.assertFalse(b.valid)
            self.assertEqual(compute_verdict(b), Verdict.UNKNOWN)

    def test_truncated_live_frame_is_not_read(self):
        # A frame cut before the lockout mask (f[19]) must not decode its missing field
        # as -1 -> 0xFF, which used to fake a lockout (REPAIRABLE, reset LIKELY) on an
        # unlocked pack. Any R1004 shorter than the fuse field [24] is "not read".
        for n in (11, 19, 20, 24):
            b = decoded(R1004=healthy_r1004()[:n], R1003=[200, 1] + [0] * 36)
            self.assertFalse(b.valid, n)
            self.assertEqual(b.broken_mask, 0, n)
            self.assertEqual(compute_verdict(b), Verdict.UNKNOWN, n)
        b = decoded(R1004=healthy_r1004()[:decode.R1004_MIN_FIELDS], R1003=[200, 1] + [0] * 36)
        self.assertTrue(b.valid)
        self.assertEqual(compute_verdict(b), Verdict.HEALTHY)


class TestVerdictTiers(unittest.TestCase):
    def test_healthy(self):
        b = decoded(R1004=healthy_r1004(), R1003=[200, 1] + [0] * 36)
        self.assertEqual(compute_verdict(b), Verdict.HEALTHY)

    def test_false_lockout_is_repairable(self):
        # A lock whose every set bit is a characterised (model 2, R1004[20] b7) pair, balanced
        # cells -> REPAIRABLE.
        b = decoded(R1004=nonb_lock_r1004(), R1003=[200, 1] + [0] * 36)
        v = compute_verdict(b)
        self.assertEqual(v, Verdict.REPAIRABLE)
        self.assertEqual(verdict_reason(b, v), "REPAIR_LOCK")
        self.assertEqual(verdict_action(b, v), "ACT_UNLOCK")
        self.assertEqual(reset_confidence(b, v), ResetConfidence.LIKELY)

    def test_lockout_that_survives_reset_is_fault(self):
        b = decoded(R1004=nonb_lock_r1004(), R1003=[200, 1] + [0] * 36)
        b.mask_survived_reset = True
        v = compute_verdict(b)
        self.assertEqual(v, Verdict.REAL_FAULT)
        self.assertEqual(verdict_reason(b, v), "FAULT_RELOCK")

    def test_uniform_over_discharge_is_repairable_by_charge(self):
        # No lock flag, every cell in [DEAD, MIN) and balanced: REPAIRABLE, recharge.
        f = healthy_r1004()
        f[4], f[5:10], f[10] = 11500, [2300] * 5, 11500
        b = decoded(R1004=f, R1003=[200, 1] + [0] * 36)
        v = compute_verdict(b)
        self.assertEqual(v, Verdict.REPAIRABLE)
        self.assertEqual(verdict_reason(b, v), "REPAIR_OD")
        self.assertEqual(verdict_action(b, v), "ACT_RECHARGE")
        self.assertEqual(reset_confidence(b, v), ResetConfidence.NONE)   # a charge, not a reset

    def test_fuse_blown(self):
        f = healthy_r1004()
        f[24] = 1
        b = decoded(R1004=f, R1003=[200, 1] + [0] * 36)
        v = compute_verdict(b)
        self.assertEqual((v, verdict_reason(b, v)), (Verdict.REAL_FAULT, "FAULT_FUSE"))
        self.assertEqual(verdict_action(b, v), "ACT_CHECK_FUSE")

    def test_spread_over_diff_bad(self):
        f = healthy_r1004()
        f[5:10] = [3600, 3600, 3600, 3600, 3950]      # 350 mV spread
        b = decoded(R1004=f, R1003=[200, 1] + [0] * 36)
        v = compute_verdict(b)
        self.assertEqual((v, verdict_reason(b, v)), (Verdict.REAL_FAULT, "FAULT_IMB"))
        self.assertEqual(verdict_action(b, v), "ACT_REBALANCE")

    def test_bank_to_bank_imbalance(self):
        f = healthy_r1004()
        f[10] = 20000                                  # H avg 4.0 V vs L avg 3.6 V
        b = decoded(R1004=f, R1003=[200, 1] + [0] * 36)
        v = compute_verdict(b)
        self.assertEqual((v, verdict_reason(b, v)), (Verdict.REAL_FAULT, "FAULT_IMB"))

    def _codes(self, *codes):
        f = [200, 1, 0, 0, 0, 0, 0, 0] + list(codes) + [0] * (10 - len(codes)) + [0] * 20
        return f

    def test_over_charge_code_is_fault_and_futile_reset(self):
        b = decoded(R1004=healthy_r1004(), R1003=self._codes(108))
        v = compute_verdict(b)
        self.assertEqual((v, verdict_reason(b, v)), (Verdict.REAL_FAULT, "FAULT_OVERCHG"))
        self.assertEqual(verdict_action(b, v), "ACT_SCRAP")
        self.assertEqual(reset_confidence(b, v), ResetConfidence.FUTILE)

    def test_internal_short_is_fault(self):
        b = decoded(R1004=healthy_r1004(), R1003=self._codes(187))
        v = compute_verdict(b)
        self.assertEqual((v, verdict_reason(b, v)), (Verdict.REAL_FAULT, "FAULT_SHORT"))
        self.assertEqual(verdict_action(b, v), "ACT_SCRAP")

    def test_temp_sensor_is_fault_but_repairable(self):
        b = decoded(R1004=healthy_r1004(), R1003=self._codes(68))
        v = compute_verdict(b)
        self.assertEqual((v, verdict_reason(b, v)), (Verdict.REAL_FAULT, "FAULT_SENSOR"))
        self.assertEqual(verdict_action(b, v), "ACT_REPAIR_SENSOR")

    def test_suspect_family_codes_are_history(self):
        # D85 (amends D28): a logged SUSPECT-class code on a pack that measures clean is history,
        # the log never empties; HEALTHY, the reason points at the log.
        for code in (51, 19, 78, 22):
            b = decoded(R1004=healthy_r1004(), R1003=self._codes(code))
            self.assertTrue(b.code_suspect, code)
            v = compute_verdict(b)
            self.assertEqual((v, verdict_reason(b, v)), (Verdict.HEALTHY, "NO_FAULT_HIST"), code)
            self.assertEqual(verdict_action(b, v), "ACT_USE")

    def test_bank_gap_is_suspect_on_an_unlocked_pack(self):
        # D85: banks 0.4 V apart (0.08 V a cell, over DIFF_BANK_CHECK 0.06), nothing locked.
        f = healthy_r1004()
        f[10] = 18400
        b = decoded(R1004=f, R1003=self._codes(0))
        v = compute_verdict(b)
        self.assertEqual((v, verdict_reason(b, v)), (Verdict.SUSPECT, "SUSPECT_BANKGAP"))
        self.assertEqual(verdict_action(b, v), "ACT_INVESTIGATE")
        f[10] = 18250                        # 0.05 V a cell: under the check
        b = decoded(R1004=f, R1003=self._codes(0))
        self.assertEqual(compute_verdict(b), Verdict.HEALTHY)

    def test_info_codes_do_not_change_tier(self):
        b = decoded(R1004=healthy_r1004(), R1003=self._codes(30, 15))
        self.assertEqual(compute_verdict(b), Verdict.HEALTHY)
        self.assertEqual(b.error_code, [30, 15])

    def test_data_slots_are_not_scanned_as_codes(self):
        # A data field holding 8 (a critical code number) must not trip the classifier.
        f = self._codes(0)
        f[8 + 10 + 7] = 8
        b = decoded(R1004=healthy_r1004(), R1003=f)
        self.assertFalse(b.critical_over_charge)
        self.assertEqual(compute_verdict(b), Verdict.HEALTHY)

    def test_nan_cell_matches_firmware(self):
        # A NaN cell is not < CELL_V_DEAD, so it is no dead cell; a characterised lock on balanced
        # cells stays REPAIRABLE, as in verdict.cpp.
        b = decoded(R1004=nonb_lock_r1004(), R1003=[200, 1] + [0] * 36)
        b.cell_l[0] = float("nan")
        v = compute_verdict(b)
        self.assertEqual((v, verdict_reason(b, v), verdict_action(b, v)),
                         (Verdict.REPAIRABLE, "REPAIR_LOCK", "ACT_UNLOCK"))

    def test_live_measurement_beats_info_log(self):
        # Error-log history never overrides a measured defect.
        b = decoded(R1003=self._codes(30))
        self.assertEqual(compute_verdict(b), Verdict.REAL_FAULT)


class TestLockFingerprint(unittest.TestCase):
    """The seven lock bytes in REGISTER ORDER (lock_flags[0..5] = R1004[17..22], [6] = R1016[69])
    and the four-tier verdict over them. Mirrors PocketOBI-BSL verdict.cpp / decode.cpp."""

    NO_CODES = [200, 1] + [0] * 36

    def _fp(self, model_id=2, r1016=None, cells=None, **idx):
        """A decoded healthy frame with chosen R1004 fields set (f19=0x80 -> R1004[20] = 0x80)."""
        f = healthy_r1004()
        if cells is not None:
            f[5:10] = cells
            f[4] = sum(cells)
            f[10] = sum(cells)
        for k, v in idx.items():
            f[int(k[1:])] = v
        r1001 = list(R1001)
        r1001[2] = model_id
        return decoded(R1001=r1001, R1004=f, R1003=list(self.NO_CODES), R1016=r1016)

    def _vra(self, b):
        v = compute_verdict(b)
        return v, verdict_reason(b, v), verdict_action(b, v)

    # ---- register order: R1004[21] is byte 4, R1004[22] is byte 5 (the old port swapped them) ----
    def test_register_order(self):
        b = self._fp(f16=0x01, f18=0x04, f19=0x08, f20=0x20, f21=0x40)
        self.assertEqual(b.lock_flags, [0x01, 0x00, 0x04, 0x08, 0x20, 0x40, 0x00])

    def test_bench_2026_11_22_lock_on_r1004_22_b4_is_repairable(self):
        # Packs locked ONLY by R1004[22] = 0x10 lit their fault LEDs (bench 2026-11-22). On a
        # BSL36A18 (id 2) the bit is a bench-characterised pair -> REPAIRABLE, reset LIKELY.
        b = self._fp(f21=0x10)
        self.assertEqual(b.lock_flags[5], 0x10)
        self.assertTrue(b.locked_fw)                          # the pack's own lock (fault LEDs)
        self.assertEqual(self._vra(b), (Verdict.REPAIRABLE, "REPAIR_LOCK", "ACT_UNLOCK"))
        self.assertEqual(reset_confidence(b, compute_verdict(b)), ResetConfidence.LIKELY)

    def test_r1004_21_is_imbalance_offered_as_possible(self):
        b = self._fp(f20=0x10)                                # R1004[21] b4: imbalance class
        self.assertEqual(b.lock_flags[4], 0x10)
        self.assertEqual(self._vra(b), (Verdict.REPAIRABLE, "LC_IMBALANCE", "ACT_UNLOCK"))
        self.assertEqual(reset_confidence(b, compute_verdict(b)), ResetConfidence.POSSIBLE)

    def test_characterised_pair_is_per_model(self):
        b = self._fp(model_id=3, f21=0x10)                    # BSL36B18: not characterised
        self.assertEqual(self._vra(b), (Verdict.REPAIRABLE, "LC_CHARGE", "ACT_UNLOCK"))
        self.assertEqual(reset_confidence(b, compute_verdict(b)), ResetConfidence.POSSIBLE)

    def test_r1004_20_b7_is_repairable_even_when_flat(self):
        b = self._fp(f19=0x80)
        self.assertEqual(self._vra(b), (Verdict.REPAIRABLE, "REPAIR_LOCK", "ACT_UNLOCK"))
        # A locked, slightly over-discharged pack straddling CELL_V_MIN is the target pack.
        b = self._fp(f19=0x80, cells=[2450, 2550, 2500, 2450, 2550])
        self.assertEqual(self._vra(b), (Verdict.REPAIRABLE, "REPAIR_LOCK", "ACT_UNLOCK"))
        b = self._fp(f19=0x80, cells=[2300] * 5)
        self.assertEqual(self._vra(b), (Verdict.REPAIRABLE, "REPAIR_LOCK", "ACT_UNLOCK"))

    def test_both_characterised_bits_are_likely_one_more_is_possible(self):
        b = self._fp(f19=0x80, f21=0x10)
        self.assertEqual(reset_confidence(b, compute_verdict(b)), ResetConfidence.LIKELY)
        b = self._fp(f19=0x80, f21=0x90)                      # + R1004[22] b7 (not pinned)
        self.assertEqual(self._vra(b), (Verdict.REPAIRABLE, "SUSPECT_LOCK", "ACT_UNLOCK"))
        self.assertEqual(reset_confidence(b, compute_verdict(b)), ResetConfidence.POSSIBLE)

    def test_lock_with_spread_is_fault(self):
        b = self._fp(f19=0x80, cells=[3600, 3600, 3600, 3600, 3950])
        self.assertEqual(self._vra(b)[:2], (Verdict.REAL_FAULT, "FAULT_IMB"))

    def test_lock_that_survives_reset_is_fault(self):
        b = self._fp(f21=0x10)
        b.mask_survived_reset = True
        self.assertEqual(self._vra(b)[:2], (Verdict.REAL_FAULT, "FAULT_RELOCK"))

    def test_r1004_18_b0_masked_for_non_b_kept_for_b(self):
        b = self._fp(f17=0x01)                                # BSL36A18: a status bit, not a lock
        self.assertEqual(b.lock_flags[1], 0)
        self.assertEqual(compute_verdict(b), Verdict.HEALTHY)
        b = self._fp(model_id=10, f17=0x01)                   # BSL36A18B: a lock bit
        self.assertEqual(b.lock_flags[1], 0x01)
        self.assertTrue(b.locked_fw)
        self.assertEqual(self._vra(b), (Verdict.REPAIRABLE, "LC_OVERDISCH", "ACT_UNLOCK"))

    def test_an_over_discharge_lock_is_unlocked_not_recharged(self):
        # D83: a locked pack cannot take a charge, so an over-discharge latch offers the reset.
        b = self._fp(f21=0x02)                                # R1004[22] b1: over-discharge
        self.assertEqual(self._vra(b), (Verdict.REPAIRABLE, "LC_OVERDISCH", "ACT_UNLOCK"))
        b = self._fp(f21=0x02, f16=0x08)                      # + R1004[17] b3: thermal
        self.assertEqual(self._vra(b), (Verdict.REPAIRABLE, "LC_OVERDISCH", "ACT_UNLOCK"))
        b = self._fp(f21=0x12)                                # + the characterised b4: ignored
        self.assertEqual(self._vra(b), (Verdict.REPAIRABLE, "LC_OVERDISCH", "ACT_UNLOCK"))
        self.assertEqual(reset_confidence(b, compute_verdict(b)), ResetConfidence.POSSIBLE)

    def test_reason_names_the_most_severe_class_and_overvolt_is_futile(self):
        b = self._fp(f16=0x41, f19=0x80)                      # R1004[17] b0 over-volt + b6 cell
        v = compute_verdict(b)
        self.assertEqual(verdict_reason(b, v), "LC_OVERVOLT")
        self.assertTrue(reset_non_resettable_warning(b))
        self.assertEqual(reset_confidence(b, v), ResetConfidence.FUTILE)
        self.assertEqual(v, Verdict.SUSPECT)

    def test_r1016_69_is_the_seventh_byte(self):
        r1016 = [0] * 70
        r1016[68] = 0x01
        b = self._fp(r1016=r1016)
        self.assertEqual(b.lock_flags[6], 0x01)
        self.assertEqual(self._vra(b), (Verdict.REPAIRABLE, "LC_IMBALANCE", "ACT_UNLOCK"))
        self.assertFalse(self._fp(r1016=[0] * 60).valid)                # too short for [69]: no reading
        self.assertEqual(self._fp(r1016=None).lock_flags[6], 0)         # mute: 0

    def test_lock_byte_clamps(self):
        self.assertEqual([mv_lock_byte(v) for v in (-1, 0, 1, 255, 256, 65535)],
                         [0, 0, 1, 255, 255, 255])
        r1016 = [0] * 70
        r1016[68] = 300
        b = self._fp(f19=256, r1016=r1016)
        self.assertEqual((b.lock_flags[3], b.lock_flags[6]), (0xFF, 0xFF))
        # The byte rule first, then the R1004[18] b0 mask (non-B): 0x100 reads 0xFE.
        self.assertEqual(self._fp(f17=0x100).lock_flags[1], 0xFE)
        self.assertEqual(self._fp(model_id=10, f17=0x100).lock_flags[1], 0xFF)

    def test_lock_bit_classes(self):
        self.assertEqual(mv_lock_bit_class(0, 0), LockClass.OVERVOLT)
        self.assertEqual(mv_lock_bit_class(3, 7), LockClass.OVERDISCH)
        self.assertEqual(mv_lock_bit_class(3, 6), LockClass.IMBALANCE)
        self.assertEqual(mv_lock_bit_class(4, 3), LockClass.IMBALANCE)
        self.assertEqual(mv_lock_bit_class(5, 4), LockClass.CHARGE)
        self.assertEqual(mv_lock_bit_class(6, 3), LockClass.OTHER)

    def test_maker_mask_and_pack_lock_are_display_only(self):
        b = self._fp(f19=0x80)
        self.assertEqual((b.maker_broken, b.maker_known), (True, True))
        self.assertEqual(compute_verdict(b), Verdict.REPAIRABLE)    # not the verdict
        b = self._fp(model_id=0, f19=0x80)                          # unknown id: no maker mask
        self.assertEqual((b.maker_broken, b.maker_known), (False, False))
        self.assertTrue(mv_pack_locked(0, b.lock_flags))            # lock mask as MC_36

    def test_model_names_and_18v_line(self):
        self.assertEqual(decode.model_name(13), "BSL1820M")
        self.assertEqual(decode.model_name(25), "BSL36A18X")
        self.assertEqual(decode.model_name(12), "MV pack")
        b = self._fp(model_id=13)
        self.assertTrue(b.is_18v)
        self.assertAlmostEqual(b.pack_v, 18.0, places=3)            # bank H alone
        self.assertFalse(self._fp(model_id=2).is_18v)
        self.assertEqual(mv_model_class(23), MC_36B)

    def test_soc_estimate(self):
        self.assertEqual(mv_soc_pct(14.0), 0.0)
        self.assertEqual(mv_soc_pct(21.0), 100.0)
        self.assertAlmostEqual(mv_soc_pct(16.0), 10.0, places=3)
        b = self._fp()                                              # 18.0 V per bank
        self.assertAlmostEqual(b.soc_pct, 40 + 0.07 * 20 / 0.775, places=2)

    def test_short_error_log_is_not_a_reading(self):
        b = decoded(R1004=healthy_r1004(), R1003=[200, 1] + [0] * 15)
        self.assertFalse(b.valid)
        self.assertEqual(compute_verdict(b), Verdict.UNKNOWN)


class TestErrclass(unittest.TestCase):
    def test_ranges(self):
        F = errclass.Fam
        cases = {0: F.NONE, 8: F.OVERCHARGE, 216: F.OVERCHARGE, 186: F.SHORT,
                 188: F.SHORT, 189: F.HIGH_TEMP, 67: F.TEMP_SENSOR, 175: F.TEMP_SENSOR,
                 5: F.OVERCHARGE1, 105: F.OVERCHARGE1, 19: F.OVERCURRENT,
                 55: F.HIGH_TEMP, 79: F.UNBALANCE, 24: F.CELL_ABNORMAL,
                 73: F.SYSTEM, 222: F.BROKEN_DETECT, 35: F.OVERDISCHARGE,
                 163: F.PARTIAL_CHG, 71: F.NONE, 255: F.NONE}
        for code, fam in cases.items():
            self.assertEqual(errclass.family(code), fam, code)

    def test_only_overcharge_is_non_resettable(self):
        for f in errclass.Fam:
            self.assertEqual(errclass.non_resettable(f), f == errclass.Fam.OVERCHARGE)


class TestBridgePassThrough(unittest.TestCase):
    def _bridge(self, **over):
        fb = FakeBridge()
        for reg, fields in regs(**over).items():
            fb.add(protocol.register_frame(reg), protocol.encode_register_response(fields))
        return fb

    def test_frame_layout(self):
        self.assertEqual(protocol.register_frame(1004), bytes([0x01, 0x02, 0x00, 0x10, 0x03, 0xEC]))

    def test_round_trip_matches_direct_decode(self):
        via_bridge = protocol.read_all(self._bridge())
        direct = decoded()
        self.assertEqual(compute_verdict(via_bridge), compute_verdict(direct))
        self.assertEqual(via_bridge.cell_l, direct.cell_l)
        self.assertEqual(via_bridge.error_code, direct.error_code)
        self.assertEqual(via_bridge.tool_id, direct.tool_id)

    def test_no_reply_sentinel(self):
        b = protocol.read_all(self._bridge(R1004=None))
        self.assertFalse(b.valid)

    def test_longest_frame_fits(self):
        fields = list(range(71))
        payload = protocol.encode_register_response(fields)
        self.assertEqual(len(payload), 1 + 2 * 71)
        self.assertEqual(protocol.parse_register_response(payload), fields)

    def test_length_mismatch_raises(self):
        with self.assertRaises(BridgeError):
            protocol.parse_register_response(bytes([3, 1, 0]))


if __name__ == "__main__":
    unittest.main()


# ----------------------------------------------------------------------- lockout reset (0x11)
from packscope.bridge import SerialBridge  # noqa: E402
from packscope.gammes.hikoki.protocol import (ResetStatus, parse_reset_response,  # noqa: E402
                                              reset_frame, reset_lockout)


class _StubSerial:
    """A serial port that answers from a script and records writes and timeout changes."""

    def __init__(self, reply: bytes):
        self.reply, self.pos, self.writes = reply, 0, []
        self.timeout = 1.0
        self.timeouts_seen = []

    def reset_input_buffer(self):
        pass

    def write(self, b):
        self.writes.append(bytes(b))

    def flush(self):
        pass

    def read(self, n):
        self.timeouts_seen.append(self.timeout)
        chunk = self.reply[self.pos:self.pos + n]
        self.pos += n
        return chunk


def _serial_bridge(stub):
    sb = SerialBridge.__new__(SerialBridge)      # skip opening a real port
    sb._ser = stub
    sb.lock = threading.RLock()                  # __init__ is skipped
    return sb


class TestResetOpcode:
    def test_frame_is_armed_and_fixed(self):
        assert reset_frame() == bytes([0x01, 0x01, 0x00, 0x11, 0xA5])

    def test_every_status_parses(self):
        for st in (ResetStatus.DISABLED, ResetStatus.CLEARED, ResetStatus.SURVIVED,
                   ResetStatus.NOTHING, ResetStatus.NO_PACK, ResetStatus.BAD_REQUEST):
            r = parse_reset_response(bytes([int(st), 128, 0, 0]))
            assert r.status == st and r.mask_before == 128 and r.mask_after == 0

    def test_wire_values_are_pinned(self):
        # These numbers are the firmware's (reset.h ResetStatus): renumbering breaks the link.
        assert [int(s) for s in (ResetStatus.DISABLED, ResetStatus.CLEARED, ResetStatus.SURVIVED,
                                 ResetStatus.NOTHING, ResetStatus.NO_PACK,
                                 ResetStatus.BAD_REQUEST)] == [0, 1, 2, 3, 4, 5]

    def test_survived_and_written_flags(self):
        r = parse_reset_response(bytes([2, 128, 128, 1]))
        assert r.survived and r.written
        assert not parse_reset_response(bytes([0, 0, 0, 0])).written     # disabled: nothing written
        assert not parse_reset_response(bytes([3, 0, 0, 0])).written     # nothing to clear
        assert parse_reset_response(bytes([4, 128, 0xFF, 0])).written    # written, then mute
        assert not parse_reset_response(bytes([4, 0, 0, 0])).written     # mute before any write

    def test_old_firmware_empty_payload_is_unsupported(self):
        assert parse_reset_response(b"").status == ResetStatus.UNSUPPORTED

    def test_malformed_payloads_raise(self):
        with pytest.raises(BridgeError):
            parse_reset_response(bytes([1, 2]))
        with pytest.raises(BridgeError):
            parse_reset_response(bytes([77, 0, 0, 0]))

    def test_disabled_device_round_trip(self):
        fb = FakeBridge()
        fb.add(reset_frame(), bytes([0, 0, 0, 0]))
        assert reset_lockout(fb).status == ResetStatus.DISABLED
        assert len(fb.sent) == 1

    def test_never_resent_when_the_link_fails(self):
        fb = FakeBridge(default_ff=False)                # no canned answer -> BridgeError
        with pytest.raises(BridgeError, match="UNKNOWN"):
            reset_lockout(fb)
        assert len(fb.sent) == 1                         # exactly one attempt, no retry

    def test_serial_write_sent_once_with_long_timeout_then_restored(self):
        stub = _StubSerial(bytes([0x11, 4, 1, 128, 0, 0]))
        result = reset_lockout(_serial_bridge(stub))
        assert result.status == ResetStatus.CLEARED
        assert stub.writes == [reset_frame()]            # one write, never repeated
        assert max(stub.timeouts_seen) >= 25.0           # waited long enough for the device
        assert stub.timeout == 1.0                       # and put the port timeout back

    def test_serial_timeout_does_not_resend_the_write(self):
        stub = _StubSerial(b"")                          # device never answers
        with pytest.raises(BridgeError):
            reset_lockout(_serial_bridge(stub))
        assert len(stub.writes) == 1
        assert stub.timeout == 1.0

    def test_default_reads_still_retry(self):
        # Reads keep their resend-on-timeout behaviour: only the write path opts out.
        stub = _StubSerial(b"")
        with pytest.raises(BridgeError):
            _serial_bridge(stub).transaction(bytes([0x01, 0x00, 0x03, 0x01]))
        assert len(stub.writes) == 3                     # 1 try + 2 retries


# ------------------------------------------------- the Desk reset button (offer + run), no Tk
from packscope.core import registry as _registry  # noqa: E402
from packscope.gammes.hikoki import demo as _demo  # noqa: E402
from packscope.gammes.hikoki.protocol import reset_available  # noqa: E402


def _hk():
    return _registry.by_id(4)


def _pack_and_offer(bridge):
    g = _hk()
    r = g.read(bridge)
    return g, r, g.bridge_repair_offer(bridge, r)


class TestResetButton:
    def test_default_demo_device_leaves_the_button_inactive(self):
        br = _demo.false_lockout()                       # the shipped default: reset disabled
        g, r, offer = _pack_and_offer(br)
        assert offer is not None and offer.ready is False
        assert "disabled" in offer.hint.lower()
        assert not any(f[3] == 0x11 and f[4] == 0xA5 for f in br.sent)   # never armed, never wrote

    def test_ready_device_activates_the_button_with_a_confirm(self):
        g, r, offer = _pack_and_offer(_demo.reset_enabled_clears())
        assert offer.ready and offer.confirm_title and offer.confirm_text
        assert "reset" in offer.hint.lower()

    def test_probing_is_read_only(self):
        br = _demo.reset_enabled_clears()
        _pack_and_offer(br)
        assert br.resets_applied == 0
        assert br.registers[1004][19] == 0x80            # the lockout flag is untouched

    def test_old_firmware_means_unsupported_not_ready(self):
        br = FakeBridge(default_ff=True)                 # answers empty to opcode 0x11
        assert reset_available(br) == ResetStatus.UNSUPPORTED
        offer = _hk().bridge_repair_offer(br, _hk().read(_demo.false_lockout()))
        assert offer.ready is False and "firmware" in offer.hint.lower()

    def test_link_down_means_inactive_with_a_reason(self):
        offer = _hk().bridge_repair_offer(FakeBridge(default_ff=False),
                                          _hk().read(_demo.false_lockout()))
        assert offer.ready is False and offer.hint

    def test_run_clears_and_the_reread_shows_the_pack_unlocked(self):
        br = _demo.reset_enabled_clears()
        g, r, offer = _pack_and_offer(br)
        assert compute_verdict(r) == Verdict.REPAIRABLE
        out = g.bridge_repair_run(br)
        assert out.kind == "green" and out.reread and br.resets_applied == 1
        assert compute_verdict(g.read(br)) == Verdict.HEALTHY

    def test_run_that_survives_reports_red_and_the_reread_keeps_the_fault(self):
        # D71 pt 3 (amends D38 pt 3): like the device (decode.cpp resetSurvivedFor), the Desk
        # remembers the pack whose lockout survived a run until the app closes, so a re-read
        # keeps its FAULT verdict instead of offering the reset again. A fresh instance, not
        # the registry singleton, so the memory does not leak into other tests.
        g = type(_hk())()
        br = _demo.reset_enabled_survives()
        r = g.read(br)
        assert not r.mask_survived_reset and compute_verdict(r) != Verdict.REAL_FAULT
        out = g.bridge_repair_run(br)
        assert out.kind == "red"
        again = g.read(br)
        assert again.mask_survived_reset
        assert compute_verdict(again) == Verdict.REAL_FAULT
        # The memory ends with the session: a new instance (app restart) reads the pack fresh.
        assert not type(_hk())().read(br).mask_survived_reset

    def test_a_survived_mask_of_ff_is_not_a_mute_pack(self):
        # The OR of the seven lock bytes can be 0xFF on a pack that answered (firmware drawResetResult).
        from packscope import i18n
        from packscope.gammes.hikoki import protocol as p
        g = type(_hk())()
        orig = p.reset_lockout
        p.reset_lockout = lambda _b: p.ResetResult(p.ResetStatus.SURVIVED, 0xFF, 0xFF, True)
        try:
            out = g.bridge_repair_run(None)
        finally:
            p.reset_lockout = orig
        assert i18n.t("HK_RST_MUTE_AFTER").strip() not in out.text

    def test_a_36v_relock_with_fine_cells_points_at_bank_h(self):
        # #91 (PocketOBI-BSL mvRelockHiddenBank): the demo pack is 36 V, every reported cell and
        # both banks fine, its lock bit is not over-voltage / thermal / current class.
        from packscope import i18n
        from packscope.gammes.hikoki.verdict import mv_relock_hidden_bank, verdict_action
        g = type(_hk())()
        br = _demo.reset_enabled_survives()
        g.read(br)
        out = g.bridge_repair_run(br)
        assert i18n.t("HK_RST_RELOCKS_H") in out.text
        again = g.read(br)
        v = compute_verdict(again)
        assert mv_relock_hidden_bank(again, v) and verdict_action(again, v) == "ACT_MEASURE_H"
        # Not on the 18 V line (one bank, nothing hidden).
        again.is_18v = True
        assert not mv_relock_hidden_bank(again, compute_verdict(again))

    def test_no_reset_offered_when_confidence_is_none(self):
        # Same gate as the device's Diagnose step: RC_NONE never reaches Confirm.
        br = _demo.reset_enabled_clears()
        for i in range(16, 22):                          # clear the whole fingerprint: no lock
            br.registers[1004][i] = 0
        g, r, offer = _pack_and_offer(br)
        assert reset_confidence(r, compute_verdict(r)) == ResetConfidence.NONE
        assert offer.ready is False and offer.hint

    def test_nothing_to_clear_writes_nothing_and_skips_the_reread(self):
        br = _demo.reset_enabled_clears()
        for i in range(16, 22):                          # clear the whole fingerprint: no lock
            br.registers[1004][i] = 0
        g, r, offer = _pack_and_offer(br)
        out = g.bridge_repair_run(br)
        assert out.kind == "muted" and not out.reread and br.resets_applied == 0

    def test_a_disabled_device_that_is_armed_anyway_reports_it_and_wrote_nothing(self):
        br = _demo.false_lockout()
        g = _hk()
        out = g.bridge_repair_run(br)
        assert out.kind == "muted" and not out.reread

    def test_refused_request_says_why_and_how_to_retry(self, monkeypatch):
        # D53: the device answers BAD_REQUEST during its cooldown (60 s after a write, until
        # reboot after SURVIVED); the Desk names the refusal instead of a bare status number.
        monkeypatch.setattr(protocol, "reset_lockout",
                            lambda bridge: protocol.ResetResult(ResetStatus.BAD_REQUEST))
        out = _hk().bridge_repair_run(FakeBridge(default_ff=False))
        assert out.kind == "amber" and not out.reread
        assert "refused" in out.text.lower() and "status" not in out.text.lower()

    def test_link_failure_during_the_run_raises_and_asks_for_a_reread(self):
        g = _hk()
        with pytest.raises(BridgeError, match="UNKNOWN"):
            g.bridge_repair_run(FakeBridge(default_ff=False))

    def test_over_charge_is_refused_and_named(self):
        # D83: FUTILE no longer reaches Confirm (the device refuses it too); the hint names why.
        regs = _demo.base_registers()
        regs[1004] = _demo._healthy_r1004()
        regs[1004][19] = 0x80
        regs[1003] = [200, 1, 0, 0, 0, 0, 0, 0, 108] + [0] * 29
        g, r, offer = _pack_and_offer(_demo.ResettableBridge(regs))
        assert reset_confidence(r, compute_verdict(r)) == ResetConfidence.FUTILE
        assert offer.ready is False and offer.hint

    def test_an_uncharacterised_lock_is_offered_as_possible(self):
        regs = _demo.base_registers()
        regs[1004] = _demo._healthy_r1004()
        regs[1004][20] = 0x10                            # R1004[21] b4: imbalance, not characterised
        g, r, offer = _pack_and_offer(_demo.ResettableBridge(regs))
        assert reset_confidence(r, compute_verdict(r)) == ResetConfidence.POSSIBLE
        assert offer.ready and offer.confirm_text

    def test_every_gamme_without_a_repair_offers_nothing(self):
        mk = _registry.by_id(1)
        assert mk.bridge_repair_offer(FakeBridge(), None) is None
