"""Repair: frame-repair safety, unlock command sequence, repair_sessions DB."""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from packscope import db as dbmod
from packscope.gammes.makita import GAMME as MAKITA
from packscope.gammes.makita import decode, demo, protocol
from packscope.bridge import BridgeError
from packscope.gammes.makita.models import HwFault, Reading
from packscope.gammes.makita.verdict import diagnose
from packscope.ui import repair as repair_ui
from packscope.ui.repair import proceed_allowed


def test_build_repaired_frame_clears_lock_keeps_failure_code():
    m = bytearray(32)
    decode.nyb_set(m, 40, 0xF)     # failure code = dead
    decode.nyb_set(m, 34, 0x1)     # charger lock set
    out = decode.build_repaired_frame(m)

    assert decode.nyb_get(out, 34) == 0        # lock cleared
    assert decode.nyb_get(out, 40) == 0xF      # failure code NEVER touched
    assert decode.lock_causes(out) == 0        # frame is self-consistent -> unlocked


def test_frame_diff_flags_changed_nybbles():
    a = bytearray(32)
    b = bytearray(32)
    decode.nyb_set(b, 34, 1)      # charger-lock nybble changed
    decode.nyb_set(b, 20, 5)      # some other byte
    diffs = {d[0]: d for d in decode.frame_diff(a, b)}
    assert 34 in diffs and diffs[34][4] == "charger lock (N34)"
    assert diffs[34][2] == 0 and diffs[34][3] == 1
    assert 20 in diffs


def test_build_repaired_frame_unlocks_a_locked_pack():
    # A demo false-locked frame -> after repair, no lock causes remain.
    before = protocol.read_all(demo.false_lock(), extended=False)
    assert decode.lock_causes(before.msg) != 0
    repaired = decode.build_repaired_frame(before.msg)
    assert decode.lock_causes(repaired) == 0


def test_unlock_issues_the_repair_sequence():
    b = demo.false_lock()
    before = protocol.read_all(b, extended=False)
    b.sent.clear()
    after = protocol.unlock(b, before)

    assert protocol.ARM_CMD in b.sent
    assert protocol.STORE_CMD in b.sent
    assert protocol.TESTMODE_CMD in b.sent
    assert protocol.RESET_ERROR_CMD in b.sent
    repaired = decode.build_repaired_frame(before.msg)
    assert protocol._frame_write_cmd(repaired) in b.sent
    assert isinstance(after, Reading)


def test_repair_session_roundtrip():
    conn = dbmod.connect_memory()
    before = protocol.read_all(demo.false_lock())
    bid = dbmod.insert_reading(conn, MAKITA, before)
    sid = dbmod.create_repair_session(conn, before.serial_no, bid, "REPAIRABLE")

    after = protocol.read_all(demo.healthy())
    aid = dbmod.insert_reading(conn, MAKITA, after, wizard_session_id=sid)
    dbmod.finish_repair_session(conn, sid, after_reading_id=aid,
                                unlocked_ok=True,
                                held=True, notes="held after charge")

    rows = dbmod.get_repair_sessions(conn)
    assert len(rows) == 1
    s = rows[0]
    assert s["before_reading_id"] == bid
    assert s["after_reading_id"] == aid
    assert s["unlocked_ok"] == 1
    assert s["held"] == 1
    assert s["verdict_before"] == "REPAIRABLE"


# --- D49: the Desk unlock gate is the firmware's (no override, lockCauses != 0) ---

def _gate(bridge):
    d = diagnose(protocol.read_all(bridge, extended=False))
    return proceed_allowed(d["hw_fault"] != HwFault.NONE, d["lock_causes"] != 0)


def test_gate_allows_a_false_lock():
    d = diagnose(protocol.read_all(demo.false_lock(), extended=False))
    assert d["lock_causes"] == decode.LF_N34
    assert _gate(demo.false_lock())


def test_gate_refuses_failure_code_without_lock_causes():
    # Failure-code nybble set (r.locked) but a self-consistent frame: the firmware
    # finds no lock cause and refuses ("nothing to repair"); so must the Desk.
    r = protocol.read_all(demo.latched(), extended=False)
    assert r.locked and decode.lock_causes(r.msg) == 0
    assert not _gate(demo.latched())


def test_gate_refuses_a_healthy_pack():
    assert not _gate(demo.healthy())


def test_gate_refuses_a_hardware_fault_even_with_a_lock():
    # No override exists: a hardware fault blocks Proceed whatever the lock state.
    assert not proceed_allowed(True, True)
    assert not proceed_allowed(True, False)
    assert proceed_allowed(False, True)
    assert not proceed_allowed(False, False)


def test_unlock_writes_nothing_without_lock_causes():
    # Second gate, like the firmware CONFIRM_UNLOCK step: no cause -> no write.
    b = demo.latched()
    diagnosed = protocol.read_all(b, extended=False)
    b.sent.clear()
    try:
        protocol.unlock(b, diagnosed)
    except BridgeError:
        pass
    else:
        raise AssertionError("unlock must refuse a pack with no lock cause")
    assert protocol.ARM_CMD not in b.sent
    assert protocol.STORE_CMD not in b.sent
    assert protocol.RESET_ERROR_CMD not in b.sent


def test_override_used_is_always_written_as_zero():
    # Retired field (D49): the column stays for schema compatibility, always 0.
    conn = dbmod.connect_memory()
    before = protocol.read_all(demo.false_lock())
    bid = dbmod.insert_reading(conn, MAKITA, before)
    sid = dbmod.create_repair_session(conn, before.serial_no, bid, "REPAIRABLE")
    dbmod.finish_repair_session(conn, sid, after_reading_id=bid, unlocked_ok=False)
    assert dbmod.get_repair_sessions(conn)[0]["override_used"] == 0


def test_failed_reread_after_unlock_is_never_unlocked():
    # The pack takes the write, then part of the re-read is unanswered: the lock bits in that
    # reading may look clear, but nothing was verified (firmware unlockRepair returns 0xFF).
    after = Reading()
    assert not after.valid and not after.locked and not after.charger_locked
    assert repair_ui.unlock_outcome(after) == ("S_W_NOT_REREAD", None)


def test_unlock_outcome_of_a_valid_reread():
    after = protocol.read_all(demo.false_lock(), extended=False)
    key, ok = repair_ui.unlock_outcome(after)
    assert (key, ok) == ("DESK_RPR_RES_STILLLOCKED", False)


def test_saving_a_failed_reread_closes_the_session(monkeypatch):
    # Save used to raise ValueError in insert_reading and leave the session open.
    conn = dbmod.connect_memory()
    before = protocol.read_all(demo.false_lock(), extended=False)
    before_id = dbmod.insert_reading(conn, MAKITA, before)
    sid = dbmod.create_repair_session(conn, before.serial_no, before_id, "REPAIRABLE")
    repair_ui.save_outcome(conn, MAKITA, sid, Reading(), None, notes="n", fw_version="2.10.3")
    row = dbmod.get_repair_sessions(conn)[0]
    assert row["after_reading_id"] is None and row["unlocked_ok"] is None and row["notes"] == "n"
