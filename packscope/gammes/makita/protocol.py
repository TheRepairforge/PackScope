"""Makita LXT protocol transactions over a PocketOBI bridge.

Command bytes are taken verbatim from PocketOBI.ino (which took them from
makita_lxt.py, upstream OBI tag v0.2.3). Each command is the ArduinoOBI frame
``[0x01, len, rsp_len, cmd, data...]``; the bridge returns ``rsp_len`` payload
bytes, which we hand to ``decode``.

Read ordering (from the hardware findings):
  1. MODEL  (0xCC) — detects standard vs older F0513, does NOT lock out live.
  2. LIVE   (0xCC) — MUST be read before the 0x33 static message: the pack
     stops answering live data once the 0x33 message read has run.
  3. MESSAGE(0x33) — ROM ID + 32-byte static frame.
  4. EXTENDED (D4/D6) — best-effort; needs TESTMODE first (see caveat below).
"""

from __future__ import annotations

from . import decode
from ...bridge import BridgeClient, BridgeError, exclusive
from ...core.contract import (CONTRACT_CMD, EXPECTED_PROTOCOL, GAMME_LXT, GAMME_M18,  # noqa: F401
                              GAMME_NAMES, GAMME_XGT, VERSION_CMD, Contract, read_contract,
                              read_protocol_version, read_version)
from .models import CELL_V_SENSE, TEMP_RAW_MAX, TEMP_RAW_MIN, Reading

# --- Command frames (ino: the `const uint8_t *_CMD[]` block) ----------------

MODEL_CMD = bytes([0x01, 0x02, 0x10, 0xCC, 0xDC, 0x0C])
READ_DATA_CMD = bytes([0x01, 0x04, 0x1D, 0xCC, 0xD7, 0x00, 0x00, 0xFF])
READ_MSG_CMD = bytes([0x01, 0x02, 0x28, 0x33, 0xAA, 0x00])
TESTMODE_CMD = bytes([0x01, 0x03, 0x09, 0x33, 0xD9, 0x96, 0xA5])
TESTMODE_EXIT_CMD = bytes([0x01, 0x03, 0x00, 0xCC, 0xD9, 0xFF, 0xFF])
RESET_ERROR_CMD = bytes([0x01, 0x02, 0x09, 0x33, 0xDA, 0x04])
ARM_CMD = bytes([0x01, 0x02, 0x20, 0xCC, 0xF0, 0x00])          # arm charger-write
STORE_CMD = bytes([0x01, 0x02, 0x08, 0x33, 0x55, 0xA5])        # store / commit

# F0513 (older generation) — raw model + per-cell / temperature reads.
F0513_MODEL_CMD = bytes([0x01, 0x00, 0x02, 0x31])
F0513_VCELL_CMDS = [
    bytes([0x01, 0x01, 0x02, 0xCC, 0x31]),
    bytes([0x01, 0x01, 0x02, 0xCC, 0x32]),
    bytes([0x01, 0x01, 0x02, 0xCC, 0x33]),
    bytes([0x01, 0x01, 0x02, 0xCC, 0x34]),
    bytes([0x01, 0x01, 0x02, 0xCC, 0x35]),
]
F0513_TEMP_CMD = bytes([0x01, 0x01, 0x02, 0xCC, 0x52])
# How many times a cell under CELL_V_SENSE is read again before it counts (#86, firmware lockstep).
F0513_ZERO_REREADS = 2
# How many times a command with no usable answer is asked (firmware READ_RETRIES).
READ_RETRIES = 4


def _read_f0513_cells(bridge: BridgeClient) -> list:
    """The five F0513 cell reads, raw mV. A cell under CELL_V_SENSE is read again (#86): a BL1830
    once answered 00 00 for C1 and C2 on one read in ~20, which gave a sense-wire verdict. A broken
    sense wire reads 0 V every time and survives; a missed answer does not. All cells at 0 V is a
    failed read anyway: no re-reads then (firmware readF0513Cells)."""
    cells = [decode.le16(bridge.transaction(c), 0) for c in F0513_VCELL_CMDS]
    if any(v / 1000.0 >= CELL_V_SENSE for v in cells):
        for i, cmd in enumerate(F0513_VCELL_CMDS):
            for _ in range(F0513_ZERO_REREADS):
                if cells[i] / 1000.0 >= CELL_V_SENSE:
                    break
                resp = bridge.transaction(cmd)
                if len(resp) >= 2 and not decode.is_all_ff(resp[:2]):
                    cells[i] = decode.le16(resp, 0)
    return cells


def _read_f0513_temp(bridge: BridgeClient) -> int:
    """The F0513 temperature word, asked again when it is no reading at all: this generation misses
    answers, and one miss would fail the read (firmware readF0513Cells)."""
    raw = 0xFFFF
    for _ in range(READ_RETRIES):
        raw = decode.le16(bridge.transaction(F0513_TEMP_CMD), 0)
        if TEMP_RAW_MIN <= raw <= TEMP_RAW_MAX:
            break
    return raw


def _d4_read(addr: int, count: int) -> bytes:
    """A D4 addressed read of ``count`` bytes: CC D4 <lo> <hi> <count>.
    rsp_len = count + 1 so the response includes the trailing 0x06 ACK the BMS
    returns; callers slice it off (``[:count]`` / ``[0]``)."""
    return bytes([0x01, 0x04, count + 1, 0xCC, 0xD4,
                  addr & 0xFF, (addr >> 8) & 0xFF, count])


def _d6_read_byte(addr: int) -> bytes:
    """A D6 addressed single-byte read: CC D6 <lo> <hi> 01."""
    return bytes([0x01, 0x04, 0x02, 0xCC, 0xD6,
                  addr & 0xFF, (addr >> 8) & 0xFF, 0x01])


def _read_extended(bridge: BridgeClient, r: Reading) -> None:
    """Best-effort extended D4/D6 read (latched-fault markers, counters, dates).

    On-device, readExtended() does the whole D4/D6 sweep inside ONE ENABLE session
    after a single TESTMODE. The bridge CANNOT: every bridged command is a separate
    transaction and the firmware power-cycles ENABLE around each one, which drops
    TESTMODE before the next read. So these addressed reads run OUTSIDE testmode and
    come back as bus-idle 0xFF or phase-echo noise, for every pack (issue #13).

    An addressed read answered in TESTMODE ends in a 0x06 ACK; a dropped-TESTMODE read
    does not. We gate the whole block on that ACK: unless every read carries it, the
    block is untrusted (ext_valid stays False, latched_fault "—", verdict computed from
    cell/temperature signals) rather than misparsed into a false latched fault
    (DATA_MODEL §4, fail-clean). A real over-the-bridge read awaits a device-side sweep
    opcode that runs the sweep in one session (fix B; backlog #53).
    """
    if r.is_f0513:
        return
    try:
        with exclusive(bridge):        # TESTMODE .. exit as one block, no frame from another thread
            bridge.transaction(TESTMODE_CMD)
            rf_a  = bridge.transaction(_d6_read_byte(0x58D))
            rf_b  = bridge.transaction(_d6_read_byte(0x309))
            r_asm = [bridge.transaction(_d4_read(a, 1)) for a in (0x000, 0x001, 0x002)]
            r_soc = bridge.transaction(_d4_read(0x150, 2))
            r_od  = bridge.transaction(_d4_read(0x0BA, 1))
            r_ol  = bridge.transaction(_d4_read(0x08D, 7))
            bridge.transaction(TESTMODE_EXIT_CMD)
    except (BridgeError, IndexError):
        return  # extended is optional; leave ext_valid False

    # An addressed D4/D6 read answered IN TESTMODE ends in a 0x06 ACK (see _d4_read).
    # Over the bridge the firmware toggles ENABLE per transaction, power-cycling the
    # bus and dropping TESTMODE, so these reads run OUTSIDE testmode and return bus-idle
    # 0xFF or phase-echo noise with NO valid ACK. Trust the whole block only when every
    # read carried its terminator — otherwise a noisy marker (e.g. 0x309=0xFD) fabricates
    # a false latched fault (issue #13). A real device-side sweep (fix B) restores the ACKs.
    reads = [rf_a, rf_b, *r_asm, r_soc, r_od, r_ol]
    if not all(len(x) >= 1 and x[-1] == 0x06 for x in reads):
        return  # extended block unreliable over this bridge -> ext_valid stays False, latched "—"

    fault_a, fault_b = rf_a[0], rf_b[0]
    asm = [x[0] for x in r_asm]
    soc = r_soc[:2]
    od_event = r_od[0]
    ol_block = r_ol[:7]

    # A 0xFF over-discharge count means the D4 path did not answer (ino: readExtended).
    if od_event == 0xFF:
        return
    decode.apply_extended(r, fault_a, fault_b, asm, soc, od_event, ol_block)


def _frame_write_cmd(frame32: bytes) -> bytes:
    """0x33 frame-write: reset, 33, (ROM), write [0x0F, 0x00, <32 frame bytes>].
    rsp_len = 8 (ROM only, no payload) — mirrors the device writeFrame/ow33."""
    return bytes([0x01, 34, 8, 0x33, 0x0F, 0x00]) + bytes(frame32[:32])


def unlock(bridge: BridgeClient, diagnosed: Reading) -> Reading:
    """Clear a charger lock (frame repair) and return a fresh post-unlock reading.

    Clean-room reimplementation of the device unlockRepair() using the same
    opcodes: read the frame, rebuild it (clear nybble 34 + recompute CS0/CS1/CS2,
    NEVER touching the failure code), write it back (arm CC F0 00 -> 33 0F 00 +
    32B -> store 33 55 A5), then a full error reset. Re-reads to verify.

    CAVEAT (needs hardware validation): on-device the write is followed by an
    explicit bus power-cycle so the BMS commits to flash; over the bridge we rely
    on the per-command ENABLE toggling instead. Validate on a KNOWN false-locked
    pack first. Only touches nybble 34 — never the failure code / status.

    ``diagnosed`` is the reading the wizard diagnosed. The fresh read must be that pack (ROM id),
    show no hardware fault, carry a whole frame, and that frame must equal the diagnosed one byte
    for byte, or nothing is written (the device's checks before its write, PocketOBI 2.9.2;
    2026-12-10 review P1, M1, M3).
    """
    from .verdict import find_hardware_fault     # local: verdict imports decode, not protocol
    from .models import HwFault
    r = read_all(bridge, extended=False)
    if not r.valid or r.is_f0513:
        raise BridgeError("no standard pack to unlock")
    expected_rom = bytes(diagnosed.rom_id or b"") if diagnosed is not None else b""
    if not expected_rom or bytes(r.rom_id) != expected_rom:
        raise BridgeError("this is not the pack that was diagnosed: nothing written, read it again")
    # The firmware's unlockGate() order (PocketOBI 2.9.2), on this fresh read.
    if find_hardware_fault(r)[0] != HwFault.NONE:
        raise BridgeError("the fresh read shows a hardware fault: nothing written, fix it first")
    if r.read_only:   # 14.4 V (4S): unlock not validated, never written to (#28)
        raise BridgeError("14.4 V pack: read-only, no unlock")
    # Same second gate as the firmware CONFIRM_UNLOCK step (D49): no decoded lock
    # cause on the fresh read -> nothing to repair, nothing is written.
    if decode.lock_causes(r.msg) == 0:
        raise BridgeError("no lock cause on the pack: nothing to unlock")
    # Byte 31 covers bytes 22-30 only: the fresh frame must also equal the diagnosed one, so a
    # hole in bytes 0-21 on either read is never written with fresh checksums.
    if not decode.frame_intact(r.msg) or bytes(r.msg[:32]) != bytes((diagnosed.msg or b"")[:32]):
        raise BridgeError("the pack's data frame was not read whole: nothing written, read it again")

    repaired = decode.build_repaired_frame(r.msg)
    # Writes go out once (retries=0, the BridgeClient contract): a resend after a lost
    # echo could apply a write twice, or re-send the frame after the arm was consumed.
    # The whole write sequence holds the bridge: a frame from another thread between the arm
    # and the store could consume the arm or land inside TESTMODE.
    with exclusive(bridge):
        bridge.transaction(ARM_CMD, retries=0)                  # arm the charger-write
        bridge.transaction(_frame_write_cmd(repaired), retries=0)
        bridge.transaction(STORE_CMD, retries=0)                # store / commit
        # Full error reset (TESTMODE -> RESET_ERROR -> TESTMODE exit).
        bridge.transaction(TESTMODE_CMD, retries=0)
        bridge.transaction(RESET_ERROR_CMD, retries=0)
        bridge.transaction(TESTMODE_EXIT_CMD, retries=0)

    after = read_all(bridge, extended=True)     # verify
    # Only the same pack, with its data frame, confirms the write. The F0513 path (taken when the
    # frame is missed) reads "not locked" for every pack, and another ROM id is another pack.
    # An all-00 frame is no answer either: its sums match and it shows no lock (as the firmware).
    if after.is_f0513 or bytes(after.rom_id) != expected_rom or not any(after.msg):
        after.valid = False
    return after


def read_all(bridge: BridgeClient, extended: bool = True) -> Reading:
    """Full read of the connected pack into a fresh ``Reading``.

    Handles standard and F0513 packs, preserving the live-before-0x33 ordering.
    Raises ``BridgeError`` only if the initial model read fails entirely.

    ``extended`` (default ON) adds the D4/D6 sweep (latched-fault markers,
    counters, dates). It is the only signal that catches a latched real fault on a
    pack that reads clean at rest (one that re-locks on charge) — without it such a
    pack is wrongly reported HEALTHY. It is best-effort: on any bus error it degrades
    gracefully (see _read_extended),
    and the bridge retries/resyncs the link so an occasional glitch on the D4/D6
    sweep does not break the next read.
    """
    r = Reading()

    model_payload = bridge.transaction(MODEL_CMD)
    model_ascii = decode.is_printable_ascii(model_payload, 7)

    # Read live data BEFORE the 0x33 message: the defensive order for packs where the live
    # read can go mute after a 0x33 read (the bridge does not power-cycle between commands
    # the way the standalone device does).
    live_payload = bridge.transaction(READ_DATA_CMD)   # BEFORE the 0x33 read
    msg_resp = bridge.transaction(READ_MSG_CMD)        # 8 ROM + 32 message

    # Identify by the 0x33 frame, NOT the ASCII model (ino: readStaticInfo): some
    # old packs answer READ_MSG + live perfectly but return all-FF to MODEL. A valid
    # 0x33 frame ⇒ standard pack; fall to F0513 ONLY when READ_MSG itself is silent.
    # "No frame" is judged on the 32 message bytes only, like the firmware: a ROM ID that
    # answers over an all-FF frame is not a standard pack (it decoded as locked).
    if len(msg_resp) >= 40 and not decode.is_all_ff(msg_resp[8:40]):
        # --- Standard pack ---
        rom_id, msg = msg_resp[:8], msg_resp[8:40]
        decode.apply_static_standard(r, model_payload, msg, rom_id)
        if not model_ascii:
            r.model = "LXT ?"   # MODEL silent on this generation: unidentified standard LXT

        # Live: D7 normally; if D7 is silent (all-FF), read the cells over the F0513 set
        # regardless of the static path — a D7-silent standard pack otherwise decodes
        # ~65.5 V / ~6280 C -> false REAL_FAULT (ino: readLiveData fallback).
        if decode.is_all_ff(live_payload):
            cells_raw = _read_f0513_cells(bridge)
            temp_raw = _read_f0513_temp(bridge)
            decode.apply_live_f0513(r, cells_raw, temp_raw)   # single-sensor
        else:
            decode.apply_live_standard(r, live_payload)

        r.raw_model = bytes(model_payload)
        r.raw_live = bytes(live_payload)
        if extended:
            _read_extended(bridge, r)
    else:
        # --- Older F0513 generation (0x33 frame silent) ---
        f = bridge.transaction(F0513_MODEL_CMD)
        # No id answer (FF FF) = no pack, as on the device: the cell reads that follow
        # would otherwise produce a verdict for nothing. `r` is still invalid here.
        if len(f) < 2 or (f[0] == 0xFF and f[1] == 0xFF):
            return r
        # serviceBridge returns [b2, b1]; model = BL{b2:X}{b1:X}.
        model = decode.f0513_model_string(f[1], f[0])
        decode.apply_static_f0513(r, model)

        cells_raw = _read_f0513_cells(bridge)
        temp_raw = _read_f0513_temp(bridge)
        decode.apply_live_f0513(r, cells_raw, temp_raw)

    # A silent-model pack (#43) cannot give its exact model, but the cells can name its voltage class:
    # "LXT 14.4V" (4S, a fifth reading that is not a cell) or "LXT 18V" (5S, five real cells) — the
    # same labels the firmware shows (readAllData). Assert a class only when the cells prove it: a fifth
    # cell near 0 is ambiguous (a 4S pack, or a 5S with a broken cell-5 sense line, D64), so it stays
    # "LXT ?" and the sense-wire verdict still speaks. Display only, after a plausible read.
    if r.valid and r.model == "LXT ?":
        if r.cell_count == 4:
            r.model = "LXT 14.4V"
        elif r.cell[4] >= CELL_V_SENSE:
            r.model = "LXT 18V"
    return r
