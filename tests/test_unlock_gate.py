"""Makita unlock: nothing is written unless the fresh pre-write read is the pack the wizard
classified, shows no hardware fault, and carries a complete 0x33 frame (2026-12-10 review P1, M3,
M1; the device's samePackBeforeWrite / hardware-fault gate / frame check, D49)."""

from packscope.bridge import BridgeError
from packscope.gammes.makita import decode, demo, protocol
from packscope.gammes.makita.models import Reading

WRITES = (protocol.ARM_CMD, protocol.STORE_CMD, protocol.RESET_ERROR_CMD)


def _no_write(b):
    assert not any(f in b.sent for f in WRITES)
    assert not any(f[3] == 0x33 and f[4] == 0x0F for f in b.sent if len(f) > 4)


def _refused(b, diagnosed):
    b.sent.clear()
    try:
        protocol.unlock(b, diagnosed)
    except BridgeError:
        pass
    else:
        raise AssertionError("unlock must refuse")
    _no_write(b)


def test_the_classified_false_lock_is_still_unlocked():
    b = demo.false_lock()
    before = protocol.read_all(b, extended=False)
    b.sent.clear()
    protocol.unlock(b, before)
    assert protocol._frame_write_cmd(decode.build_repaired_frame(before.msg)) in b.sent


def test_another_pack_swapped_in_after_the_diagnosis_is_refused():
    b = demo.false_lock()
    before = protocol.read_all(b, extended=False)
    other = demo.false_lock()                      # same frame, another pack's ROM id
    msg = bytearray(protocol.read_all(other, extended=False).msg)
    b.add(protocol.READ_MSG_CMD, bytes.fromhex("1807050214BC4E37") + bytes(msg))
    _refused(b, before)


def test_a_hardware_fault_on_the_fresh_read_is_refused():
    b = demo.false_lock()
    before = protocol.read_all(b, extended=False)
    live = bytearray(b._responses[protocol.READ_DATA_CMD[3:]])
    live[2:4] = (1500).to_bytes(2, "little")        # group 1 now reads 1.5 V: a weak group
    b.add(protocol.READ_DATA_CMD, bytes(live))
    _refused(b, before)


def test_a_partly_answered_frame_is_never_written():
    """bytes 21..31 trail to 0xFF (a marginal pack): the repaired frame would carry FF over the
    thresholds, the cycle count and byte 31. Refused, whatever the read gate decides."""
    b = demo.false_lock()
    before = protocol.read_all(b, extended=False)
    resp = bytearray(b._responses[protocol.READ_MSG_CMD[3:]])
    resp[8 + 21:8 + 32] = b"\xff" * 11
    b.add(protocol.READ_MSG_CMD, bytes(resp))
    _refused(b, before)


def test_an_ff_ff_tail_is_refused_even_when_its_sums_match():
    b = demo.false_lock()
    before = protocol.read_all(b, extended=False)
    resp = bytearray(b._responses[protocol.READ_MSG_CMD[3:]])
    f = resp[8:40]
    f[22:30] = bytes([0x0F, 0x00, 0x01, 0, 0, 0, 0, 0])   # CS3 = 0xF; CS4 = 1 + 30 (byte 30) = 0xF
    f[30] = f[31] = 0xFF
    assert decode.nyb_get(f, 62) == decode.cs_calc(f, 44, 47)
    assert decode.nyb_get(f, 63) == decode.cs_calc(f, 48, 61)
    assert not decode.frame_intact(f)
    resp[8:40] = f
    b.add(protocol.READ_MSG_CMD, bytes(resp))
    _refused(b, before)


def test_the_demo_packs_still_pass_the_integrity_rule():
    # Real frames carry CS3/CS4 (three found, checked on the firmware side for 2.9.2); too few
    # to gate the read on, so the rule refuses only the write. The demo frames must pass it too.
    for fb in (demo.healthy(), demo.false_lock(), demo.thermistor(), demo.latched()):
        assert decode.frame_intact(protocol.read_all(fb, extended=False).msg)


def test_the_wizard_does_not_proceed_on_a_partial_frame():
    from packscope.ui.repair import proceed_allowed
    assert proceed_allowed(False, True, True)
    assert not proceed_allowed(False, True, False)
    assert not proceed_allowed(True, True, True)


def test_an_unknown_pack_identity_is_refused():
    b = demo.false_lock()
    _refused(b, Reading())


def test_a_fresh_frame_that_differs_from_the_diagnosis_is_never_written():
    """Byte 31 covers bytes 22-30 only: an FF hole in bytes 0-21 passes frame_intact and reads as a
    checksum 'lock cause'. The fresh frame must equal the diagnosed one byte for byte (PocketOBI
    2.9.2 5203af6, review M1)."""
    b = demo.false_lock()
    before = protocol.read_all(b, extended=False)
    resp = bytearray(b._responses[protocol.READ_MSG_CMD[3:]])
    resp[8 + 5] = 0xFF                               # a hole in the CS0 range
    assert decode.frame_intact(resp[8:40]) and decode.lock_causes(resp[8:40]) != 0
    b.add(protocol.READ_MSG_CMD, bytes(resp))
    _refused(b, before)
