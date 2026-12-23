"""End-to-end tests: FakeBridge -> protocol.read_all -> decode -> verdict.

Proves the whole link/decode/verdict chain wires together, and pins the
live-before-0x33 read ordering.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from packscope.gammes.makita import protocol
from packscope.bridge import FakeBridge
from packscope.gammes.makita.models import Verdict
from packscope.gammes.makita.verdict import compute_verdict


def le(v):
    return bytes([v & 0xFF, (v >> 8) & 0xFF])


def build_live(pack_mv, cells_mv, t1_raw, t2_raw):
    p = bytearray(29)
    p[0:2] = le(pack_mv)
    for i in range(5):
        p[2 + 2 * i:4 + 2 * i] = le(cells_mv[i])
    p[14:16] = le(t1_raw)
    p[16:18] = le(t2_raw)
    return bytes(p)


def build_msg_resp(rom_hex, msg=None):
    rom = bytes.fromhex(rom_hex)
    msg = bytes(msg) if msg is not None else bytes(32)
    return rom + msg


def test_read_all_bl1860b_healthy():
    bridge = FakeBridge()
    bridge.add(protocol.MODEL_CMD, b"BL1860B" + b"\x00" * 9)
    bridge.add(protocol.READ_DATA_CMD, build_live(20457, [4096] * 5, 3053, 3061))
    bridge.add(protocol.READ_MSG_CMD, build_msg_resp("1807050214BC4E37"))
    # No extended responses -> FakeBridge returns 0xFF -> graceful skip.

    r = protocol.read_all(bridge)

    assert r.valid and not r.is_f0513
    assert r.model == "BL1860B"
    assert r.serial_no == "1807050214BC4E37"
    assert r.pack_voltage == pytest.approx(20.457, abs=1e-3)
    assert r.temp_cell == pytest.approx(32.15, abs=0.01)
    assert r.latched_fault is False        # extended degraded gracefully
    assert compute_verdict(r) == Verdict.HEALTHY


def test_read_ordering_live_before_message():
    bridge = FakeBridge()
    bridge.add(protocol.MODEL_CMD, b"BL1860B" + b"\x00" * 9)
    bridge.add(protocol.READ_DATA_CMD, build_live(20457, [4096] * 5, 3053, 3061))
    bridge.add(protocol.READ_MSG_CMD, build_msg_resp("1807050214BC4E37"))

    protocol.read_all(bridge)

    # MODEL first, then LIVE (0xCC D7) strictly before MESSAGE (0x33 AA).
    assert bridge.sent[0] == protocol.MODEL_CMD
    assert bridge.sent[1] == protocol.READ_DATA_CMD
    assert bridge.sent[2] == protocol.READ_MSG_CMD
    live_i = bridge.sent.index(protocol.READ_DATA_CMD)
    msg_i = bridge.sent.index(protocol.READ_MSG_CMD)
    assert live_i < msg_i


def test_read_all_bl1850b_locked_repairable():
    # Balanced cells, normal temps, charger-locked (nibble=3). The D6 markers are set but
    # D24 no longer treats them as latched: the lock drives the verdict -> REPAIRABLE.
    msg = bytearray(32)
    msg[20] = 0x03                         # locked nibble
    bridge = FakeBridge()
    bridge.add(protocol.MODEL_CMD, b"BL1850B" + b"\x00" * 9)
    bridge.add(protocol.READ_DATA_CMD, build_live(18570, [3720] * 5, 2992, 3002))
    bridge.add(protocol.READ_MSG_CMD, build_msg_resp("1809150211AA0102", msg))
    # Extended: a COMPLETE, in-TESTMODE block — every addressed read carries its 0x06 ACK
    # (that terminator is what proves the read was answered in TESTMODE; #13). D6 markers
    # non-zero (0x58D=0x0B, 0x309=0x48) — the BL1850B constant, not a latch — od count not 0xFF (#38).
    bridge.add(protocol._d6_read_byte(0x58D), bytes([0x0B, 0x06]))
    bridge.add(protocol._d6_read_byte(0x309), bytes([0x48, 0x06]))
    bridge.add(protocol._d4_read(0x000, 1), bytes([0x18, 0x06]))
    bridge.add(protocol._d4_read(0x001, 1), bytes([0x09, 0x06]))
    bridge.add(protocol._d4_read(0x002, 1), bytes([0x0F, 0x06]))
    bridge.add(protocol._d4_read(0x150, 2), bytes([0x00, 0x14, 0x06]))
    bridge.add(protocol._d4_read(0x0BA, 1), bytes([0x02, 0x06]))   # 2 over-discharge events
    bridge.add(protocol._d4_read(0x08D, 7), bytes([0, 0, 0, 0, 0, 0, 0, 0x06]))

    r = protocol.read_all(bridge, extended=True)

    assert r.locked is True
    assert r.latched_fault is False
    assert compute_verdict(r) == Verdict.REPAIRABLE


def test_read_all_bridge_noise_no_false_latched():
    # #13: over the bridge, TESTMODE does not persist across the per-transaction ENABLE
    # power-cycle, so the D4/D6 addressed reads run OUTSIDE testmode and come back as
    # phase-echo NOISE with NO 0x06 ACK terminator. A non-0xFF noisy marker must NOT be
    # trusted as a latched fault. Ground truth: HEALTHY (balanced cells, normal temps,
    # unlocked) — a good pack that PackScope was falsely flagging as latched.
    bridge = FakeBridge()
    bridge.add(protocol.MODEL_CMD, b"BL1830" + b"\x00" * 10)
    bridge.add(protocol.READ_DATA_CMD, build_live(18570, [3720] * 5, 2992, 3002))
    bridge.add(protocol.READ_MSG_CMD, build_msg_resp("1809150211AA0102"))
    # Markers non-zero (would fake a latched) AND od not 0xFF (slips the #38 guard), but NONE
    # of the reads carry the 0x06 ACK — exactly what a dropped-TESTMODE bridge returns.
    bridge.add(protocol._d6_read_byte(0x58D), bytes([0xFD, 0xFD]))
    bridge.add(protocol._d6_read_byte(0x309), bytes([0xFD, 0xFD]))
    bridge.add(protocol._d4_read(0x000, 1), bytes([0x86, 0x86]))
    bridge.add(protocol._d4_read(0x001, 1), bytes([0x86, 0x86]))
    bridge.add(protocol._d4_read(0x002, 1), bytes([0x86, 0x86]))
    bridge.add(protocol._d4_read(0x150, 2), bytes([0x08, 0x24, 0x24]))
    bridge.add(protocol._d4_read(0x0BA, 1), bytes([0x43, 0x43]))    # not 0xFF -> old guard passes
    bridge.add(protocol._d4_read(0x08D, 7), bytes([0x43] * 8))

    r = protocol.read_all(bridge, extended=True)

    assert r.valid is True
    assert r.ext_valid is False        # block rejected: no ACK terminator -> untrusted
    assert r.latched_fault is False    # the #13 false positive is gone
    assert compute_verdict(r) == Verdict.HEALTHY


def test_standard_pack_with_nonascii_model_is_identified_by_frame():
    # #38: an old pack answers READ_MSG + live but returns non-ASCII to MODEL. It must stay on
    # the standard path, NOT fall into F0513 (which zeroes fields). With five plausible cells it
    # is a 5S pack: the silent model is labelled by its voltage class, "LXT 18V" (#43).
    bridge = FakeBridge()
    bridge.add(protocol.MODEL_CMD, b"\xff" * 16)                    # MODEL silent / non-ASCII
    bridge.add(protocol.READ_DATA_CMD, build_live(18490, [3698] * 5, 2972, 2982))
    bridge.add(protocol.READ_MSG_CMD, build_msg_resp("1301070211AA0102"))

    r = protocol.read_all(bridge)

    assert r.valid and not r.is_f0513
    assert r.model == "LXT 18V" and r.cell_count == 5 and not r.read_only
    assert r.serial_no == "1301070211AA0102"
    assert r.pack_voltage == pytest.approx(18.490, abs=1e-3)


def test_silent_model_4s_pack_read_as_14v():
    # #43: a silent-model 14.4 V pack (BL1440): MODEL silent, D7 silent, and the F0513 cell set
    # answers four plausible cells plus a fifth that is not a cell (~6.5 V on bench). It must read
    # as 4S/read-only and be labelled "LXT 14.4V", like the firmware, NOT rejected or called a fault.
    bridge = FakeBridge()
    bridge.add(protocol.MODEL_CMD, b"\xff" * 16)                    # MODEL silent / non-ASCII
    # READ_DATA_CMD unregistered -> D7 silent -> F0513 cell fallback.
    bridge.add(protocol.READ_MSG_CMD, build_msg_resp("0F020103025F0081"))
    for i, c in enumerate(protocol.F0513_VCELL_CMDS):
        bridge.add(c, le([3628, 3629, 3630, 3632, 6506][i]))
    bridge.add(protocol.F0513_TEMP_CMD, le(2972))

    r = protocol.read_all(bridge)

    assert r.valid and not r.is_f0513
    assert r.model == "LXT 14.4V" and r.cell_count == 4 and r.read_only
    assert r.pack_voltage == pytest.approx(14.519, abs=1e-3)   # 4 cells, fifth dropped
    assert compute_verdict(r) != Verdict.REAL_FAULT


def test_identified_5s_high_fifth_stays_rejected():
    # Parity guard (firmware caseIdentified18vHighCell5): a high fifth cell on an IDENTIFIED pack
    # (not a silent "LXT ?") is a sense-tap fault, never a 4S downgrade -> rejected read.
    bridge = FakeBridge()
    bridge.add(protocol.MODEL_CMD, b"BL1830B" + b"\x00" * 9)        # ASCII model -> not "LXT ?"
    bridge.add(protocol.READ_MSG_CMD, build_msg_resp("1301070211AA0102"))
    for i, c in enumerate(protocol.F0513_VCELL_CMDS):
        bridge.add(c, le([3600, 3610, 3600, 3590, 7400][i]))       # D7 silent -> F0513 cells
    bridge.add(protocol.F0513_TEMP_CMD, le(2972))

    r = protocol.read_all(bridge)

    assert not r.valid and r.cell_count == 5 and not r.read_only


def test_silent_model_ambiguous_fifth_stays_question():
    # #43/D64: a silent-model pack whose fifth cell reads ~0 is ambiguous — a 4S pack, or a 5S with
    # a broken cell-5 sense line. PackScope must NOT assert "LXT 18V": the model stays "LXT ?".
    bridge = FakeBridge()
    bridge.add(protocol.MODEL_CMD, b"\xff" * 16)                    # MODEL silent / non-ASCII
    bridge.add(protocol.READ_DATA_CMD, build_live(14800, [3700, 3710, 3700, 3690, 0], 2972, 2982))
    bridge.add(protocol.READ_MSG_CMD, build_msg_resp("1301070211AA0102"))

    r = protocol.read_all(bridge)

    assert r.valid and r.model == "LXT ?" and r.cell_count == 5 and not r.read_only


def test_d7_silent_standard_pack_falls_back_to_f0513_cells():
    # #38: a standard pack (valid 0x33 frame) whose D7 live read is silent (all-FF) must
    # read its cells over the F0513 set, single-sensor — NOT decode FF as ~65 V / ~6280 C.
    bridge = FakeBridge()
    bridge.add(protocol.MODEL_CMD, b"BL1830B" + b"\x00" * 9)
    # READ_DATA_CMD left unregistered -> FakeBridge returns all-0xFF (D7 silent).
    bridge.add(protocol.READ_MSG_CMD, build_msg_resp("1301070211AA0102"))
    for c in protocol.F0513_VCELL_CMDS:
        bridge.add(c, le(3200))
    bridge.add(protocol.F0513_TEMP_CMD, le(2972))

    r = protocol.read_all(bridge)

    assert r.valid and not r.is_f0513          # still a standard pack by identity
    assert r.board_temp_valid is False         # single-sensor fallback
    assert r.pack_voltage == pytest.approx(16.0, abs=1e-3)   # 5 x 3.200 V, not 65 V
    assert r.temp_cell == pytest.approx(24.05, abs=0.01)  # 2972/10-273.15, shows 24 C


def test_extended_bails_when_overdischarge_count_is_ff():
    # #38: latched markers set but the D4 over-discharge count reads 0xFF (D4 path silent)
    # -> the whole extended block is untrusted, latched stays False (no false SUSPECT).
    bridge = FakeBridge()
    bridge.add(protocol.MODEL_CMD, b"BL1850B" + b"\x00" * 9)
    bridge.add(protocol.READ_DATA_CMD, build_live(18570, [3720] * 5, 2992, 3002))
    bridge.add(protocol.READ_MSG_CMD, build_msg_resp("1809150211AA0102"))
    bridge.add(protocol._d6_read_byte(0x58D), bytes([0x0B, 0x06]))
    bridge.add(protocol._d6_read_byte(0x309), bytes([0x48, 0x06]))
    # 0x0BA (over-discharge count) left unregistered -> 0xFF -> extended block bails.

    r = protocol.read_all(bridge, extended=True)

    assert r.ext_valid is False
    assert r.latched_fault is False
    assert compute_verdict(r) == Verdict.HEALTHY


def test_read_all_f0513_path():
    bridge = FakeBridge()
    bridge.add(protocol.MODEL_CMD, b"\xff" * 16)          # not ASCII -> F0513
    bridge.add(protocol.F0513_MODEL_CMD, bytes([0x18, 0x50]))
    for c in protocol.F0513_VCELL_CMDS:
        bridge.add(c, le(3600))
    bridge.add(protocol.F0513_TEMP_CMD, le(2980))

    r = protocol.read_all(bridge)

    assert r.is_f0513
    assert r.model.startswith("BL")
    assert r.pack_voltage == pytest.approx(18.0, abs=1e-3)   # 5 x 3.600 V


def test_read_version():
    bridge = FakeBridge()
    bridge.add(protocol.VERSION_CMD, bytes([0x00, 0x09, 0x06]))
    assert protocol.read_version(bridge) == (0, 9, 6)


def test_read_protocol_version_present():
    bridge = FakeBridge()
    bridge.add(protocol.CONTRACT_CMD, bytes([protocol.EXPECTED_PROTOCOL]))
    assert protocol.read_protocol_version(bridge) == protocol.EXPECTED_PROTOCOL


def test_read_protocol_version_legacy_firmware_is_none():
    # A firmware predating opcode 0x02 has no canned response; on the real bridge
    # this manifests as a BridgeError (echoed rsp_len but no payload -> timeout).
    # FakeBridge(default_ff=False) raises BridgeError the same way -> None, no raise.
    bridge = FakeBridge(default_ff=False)
    assert protocol.read_protocol_version(bridge) is None


def test_read_contract_full():
    # v2 contract: [protocol_version, gamme, cell_count].
    bridge = FakeBridge()
    bridge.add(protocol.CONTRACT_CMD,
               bytes([protocol.EXPECTED_PROTOCOL, protocol.GAMME_LXT, 5]))
    c = protocol.read_contract(bridge)
    assert c.protocol == protocol.EXPECTED_PROTOCOL
    assert c.gamme == protocol.GAMME_LXT and c.gamme_name == "LXT"
    assert c.cell_count == 5


def test_read_contract_v1_firmware_reports_version_only():
    # A v1 firmware answers the contract query with just the version byte: the
    # version still reads, gamme/cell_count come back None (graceful downgrade).
    bridge = FakeBridge()
    bridge.add(protocol.CONTRACT_CMD, bytes([1]))
    c = protocol.read_contract(bridge)
    assert c.protocol == 1 and c.gamme is None and c.cell_count is None
    assert c.gamme_name == "?"


def test_read_contract_legacy_firmware_all_none():
    bridge = FakeBridge(default_ff=False)
    c = protocol.read_contract(bridge)
    assert c == protocol.Contract(None, None, None)


# ---- 14.4 V LXT packs (#28): 4S, cell 5 reads 0, read-only (mirror of firmware 2.5.1) ----
def _bl1415n(locked=False):
    msg = bytearray(32)
    if locked:
        msg[20] = 0x03                     # locked nibble
    bridge = FakeBridge()
    bridge.add(protocol.MODEL_CMD, b"BL1415N" + b"\x00" * 9)
    bridge.add(protocol.READ_DATA_CMD, build_live(15820, [3950, 3960, 3950, 3960, 0], 2995, 2990))
    bridge.add(protocol.READ_MSG_CMD, build_msg_resp("0F051E64320209BF", msg))
    return bridge


def test_bl14_reads_as_four_cells_and_healthy():
    r = protocol.read_all(_bl1415n())
    assert r.cell_count == 4 and r.read_only
    assert len(r.cell) == 4                 # cell 5 (0 V) is not a cell on a 4S pack
    assert r.cell_diff == pytest.approx(0.01, abs=1e-3)
    assert compute_verdict(r) == Verdict.HEALTHY   # was a sense-wire REAL_FAULT on 5 cells


def test_bl18_with_cell5_at_zero_is_still_a_fault():
    # Same live data on an 18 V model: a 0 V cell 5 is a broken sense line, not a 4S pack.
    bridge = _bl1415n()
    bridge.add(protocol.MODEL_CMD, b"BL1815N" + b"\x00" * 9)
    r = protocol.read_all(bridge)
    assert r.cell_count == 5 and not r.read_only
    assert compute_verdict(r) == Verdict.REAL_FAULT


def test_bl14_locked_is_stated_never_unlocked():
    from packscope.gammes.makita.verdict import verdict_key, verdict_label
    bridge = _bl1415n(locked=True)
    r = protocol.read_all(bridge)
    v = compute_verdict(r)
    assert v == Verdict.REPAIRABLE
    assert verdict_key(v, r.read_only) == "S_LOCKEDV" and verdict_label(v, True) == "LOCKED"
    bridge.sent.clear()
    with pytest.raises(protocol.BridgeError):
        protocol.unlock(bridge, r)
    assert protocol.ARM_CMD not in bridge.sent and protocol.RESET_ERROR_CMD not in bridge.sent


class _FlakyBridge(FakeBridge):
    """FakeBridge whose first answers to given commands come from a queue (#86)."""

    def __init__(self, queued):
        super().__init__()
        self._queued = {self._key(k): list(v) for k, v in queued.items()}

    def transaction(self, frame, retries=0, timeout=None):
        q = self._queued.get(self._key(frame))
        if q:
            self.sent.append(bytes(frame))
            return q.pop(0)
        return super().transaction(frame, retries, timeout)


def _f0513_pack(bridge):
    bridge.add(protocol.MODEL_CMD, b"\xff" * 16)
    bridge.add(protocol.F0513_MODEL_CMD, bytes([0x18, 0x30]))
    for c in protocol.F0513_VCELL_CMDS:
        bridge.add(c, le(4050))
    bridge.add(protocol.F0513_TEMP_CMD, le(2980))
    return bridge


def test_f0513_missed_cell_answer_is_read_again():
    # #86: one read in ~20, a BL1830 answered 00 00 for C1 and C2; that is not a 0 V cell.
    v1, v2 = protocol.F0513_VCELL_CMDS[0], protocol.F0513_VCELL_CMDS[1]
    bridge = _f0513_pack(_FlakyBridge({v1: [le(0)], v2: [le(0)]}))

    r = protocol.read_all(bridge)

    assert r.cell[:5] == pytest.approx([4.05] * 5)
    assert compute_verdict(r) != Verdict.REAL_FAULT


def test_f0513_broken_sense_wire_still_reads_zero():
    # A real broken sense wire answers 0 V every time: it keeps its 0 V after the re-reads.
    v2 = protocol.F0513_VCELL_CMDS[1]
    bridge = _f0513_pack(FakeBridge())
    bridge.add(v2, le(0))

    r = protocol.read_all(bridge)

    assert r.cell[1] == pytest.approx(0.0)
    assert bridge.sent.count(v2) == 1 + protocol.F0513_ZERO_REREADS


def test_f0513_missed_temperature_answer_is_asked_again():
    # One missed CC 52 answer must not fail the read (firmware readF0513Cells, READ_RETRIES).
    for missed in (b"\xff\xff", le(0)):
        bridge = _f0513_pack(_FlakyBridge({protocol.F0513_TEMP_CMD: [missed]}))
        r = protocol.read_all(bridge)
        assert r.valid and r.temp_cell_valid
        assert bridge.sent.count(protocol.F0513_TEMP_CMD) == 2
