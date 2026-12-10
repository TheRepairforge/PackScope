"""A mocked PocketOBI-BSL 1.0.0 device on a fake serial port, for end-to-end tests.

``MockBslDevice`` answers the bytes PackScope writes exactly as PocketOBI-BSL 1.0.0's
``serviceBridge()`` (bridge.cpp, tag v1.0.0) does: the 0x01 start-byte resync, the
``[0x01, len, rsp_len, cmd, data...]`` framing, a frame declaring more than 48 data bytes swallowed
unanswered, opcodes 0x01 / 0x02 echoing ``rsp_len`` zero-padded bytes, the 0x10 register
pass-through with its allowlist and its ``0xFF`` no-reply sentinel, the 0x11 query / armed reset
with its cooldown, and the empty echo of an unknown opcode.

The pack behind it is one of the real bench reads (11) in ``fixtures/bsl_packs_v1.0.0.json`` (a verbatim
copy of PocketOBI-BSL ``tools/hostsim/packs.json`` at v1.0.0, whose ``expect`` blocks
``test_packs.py`` checks against the firmware's own decode.cpp / verdict.cpp / reset.cpp). The
device's reset gate is the firmware's: it is taken from that pack's ``expect`` (``lock`` = the seven
lock bytes the device reads, ``reset`` = the device's own reset confidence), NEVER from PackScope's
verdict, so a test sees the device refuse what the device refuses (resetLockoutEx, reset.cpp):

    fresh read fails                         -> RS_NO_PACK, after 0, nothing written
    the pack survived a run this session     -> RS_BAD_REQUEST, nothing written
    no lock byte set                         -> RS_NOTHING, nothing written
    rated RC_NONE or RC_FUTILE               -> RS_BAD_REQUEST, nothing written
    otherwise                                -> written; ``outcome`` says what the pack does:
        "clears"   the lock bytes read 0 after (RS_CLEARED, before = OR of the seven bytes, after 0)
        "survives" they are still set (RS_SURVIVED, after = before, survived 1; refused until reboot)
        "mute"     the pack never answers again (RS_NO_PACK, after 0xFF)

Any run that wrote starts the 60 s cooldown (MV_BRIDGE_RESET_COOLDOWN_MS); the device clock is
injectable so a test can step past it. ``reboot()`` forgets the session memory as a power cycle does,
and runs the boot read (PocketOBI-BSL.ino setup): the cell count opcode 0x02 declares is the global
``cellCount`` (decode.cpp), 10 until a device-side full read of an 18 V pack sets 5. The 0x10
pass-through never sets it; the boot read and a reset's fresh read do. A pack plugged in after boot
is therefore declared with the previous count. Simplification: a pack that survives keeps exactly
the lock bits it had (the firmware reports the last read's mask, which could differ).
"""

from __future__ import annotations

import json
import os
import time
from typing import Callable, Dict, List, Optional

FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures",
                       "bsl_packs_v1.0.0.json")
FIRMWARE_TAG = "v1.0.0"

# PocketOBI-BSL 1.0.0 constants (pocketobi_bsl.h, bridge.cpp, reset.h). Wire values, never renumber.
FW_VERSION = (1, 0, 0)
PROTOCOL_VERSION = 2
GAMME_MV = 4
READABLE = (1001, 1003, 1004, 1007, 1008, 1009, 1010, 1011, 1016)
WAKE_IDLE_S = 30.0
COOLDOWN_S = 60.0
RESET_CONFIRM, RESET_QUERY = 0xA5, 0x00
RS_DISABLED, RS_CLEARED, RS_SURVIVED, RS_NOTHING, RS_NO_PACK, RS_BAD_REQUEST, RS_READY = range(7)
R1004_18_STATUS_BIT = 0x01      # R1004[18] b0, masked out of the lock bytes on non-B packs


def load_packs() -> Dict[str, dict]:
    """The bench reads only: the fixture's synthetic entries (``captured: synthetic``, the D85
    threshold pins) carry no lock bytes in ``expect``, so the device's gate has nothing to go on."""
    with open(FIXTURE, encoding="utf-8") as fh:
        return {p["name"]: p for p in json.load(fh)["packs"] if p["captured"] != "synthetic"}


class MockBslDevice:
    """One PocketOBI-BSL 1.0.0 board with one pack attached (``pack`` = a fixture entry)."""

    def __init__(self, pack: Optional[dict], *, outcome: str = "clears",
                 reset_enabled: bool = True, clock: Callable[[], float] = time.monotonic):
        self.clock = clock
        self.reset_enabled = reset_enabled
        self.outcome = outcome
        self.rx = bytearray()           # bytes from the PC not yet parsed
        self.tx = bytearray()           # bytes for the PC not yet read
        self.wakes = 0                  # mvWake() calls (a wake precedes a read after 30 s idle)
        self.bus_reads: List[int] = []  # registers actually read on the pack's bus
        self.writes = 0                 # reset sequences applied to the pack
        self.armed_requests = 0
        self.attach(pack)
        self.reboot()

    # ---- the pack --------------------------------------------------------------------------
    def attach(self, pack: Optional[dict]) -> None:
        """Plug a pack in (None = no pack). Its registers are a private copy: a reset edits them."""
        self.pack = pack
        self.regs = ({int(k): (list(v) if v is not None else None) for k, v in pack["regs"].items()}
                     if pack else {})
        self._locked = bool(pack) and any(int(x, 16) for x in pack["expect"]["lock"].split(","))
        self._mute = pack is None

    def _identity(self):
        r = self.regs.get(1001)
        return (r[2], tuple(r[8:14])) if r else None

    def _lock_or(self) -> int:
        if not self._locked:
            return 0
        o = 0
        for x in self.pack["expect"]["lock"].split(","):
            o |= int(x, 16)
        return o

    def _clear_locks(self) -> None:
        """What a pack that cleared reads afterwards: R1004[17..22] and R1016[69] zero (the
        R1004[18] status bit is not a lock and stays as it was)."""
        f = self.regs[1004]
        for i in range(16, 22):
            f[i] = (f[i] & R1004_18_STATUS_BIT) if i == 17 else 0
        r16 = self.regs.get(1016)
        if r16 is not None and len(r16) > 68:
            r16[68] = 0
        self._locked = False

    # ---- device state that a power cycle resets ---------------------------------------------
    def reboot(self) -> None:
        self.cell_count = 10            # decode.cpp: uint8_t cellCount = 10
        self._device_read()             # setup(): readAllData() once at boot
        self.last_answer = None         # mvLastAnswerMs = 0
        self.wrote_at = None            # rstWrote / rstWroteMs
        self.survived_id = None         # rstSurvivedSet / Model / Serial

    def _read_register(self, reg: int):
        """mvReadRegister on the bus, with the bridge's wake rule (bridge.cpp 0x10)."""
        now = self.clock()
        if self.last_answer is None or now - self.last_answer > WAKE_IDLE_S:
            self.wakes += 1
        self.bus_reads.append(reg)
        fields = None if self._mute else self.regs.get(reg)
        self.last_answer = None if fields is None else now
        return fields

    def _read_all_ok(self) -> bool:
        """readAllData(): identity, live frame and error log must answer (R1016 is optional)."""
        if self._mute:
            return False
        return all(self.regs.get(r) is not None for r in (1001, 1004, 1003, 1010, 1009))

    def _device_read(self) -> bool:
        """readAllData() on the device: sets cellCount when the pack reads."""
        ok = self._read_all_ok()
        if ok:
            self.cell_count = 5 if self.pack["expect"]["is18"] else 10
        return ok

    def _reset(self):
        """resetLockoutEx() as reset.cpp v1.0.0 orders its gate; returns (status, before, after)."""
        if not self._device_read():
            return RS_NO_PACK, 0, 0
        before = self._lock_or()
        if self.survived_id is not None and self.survived_id == self._identity():
            return RS_BAD_REQUEST, before, 0
        if not self._locked:
            return RS_NOTHING, 0, 0
        if self.pack["expect"]["reset"] not in ("LIKELY", "POSSIBLE"):
            return RS_BAD_REQUEST, before, 0
        self.writes += 1
        self.wrote_at = self.clock()
        if self.outcome == "clears":
            self._clear_locks()
            return RS_CLEARED, before, 0
        if self.outcome == "survives":
            self.survived_id = self._identity()
            return RS_SURVIVED, before, before
        if self.outcome == "mute":
            self._mute = True
            return RS_NO_PACK, before, 0xFF
        raise ValueError(self.outcome)

    def _cooling_down(self) -> bool:
        return self.survived_id is not None or (
            self.wrote_at is not None and self.clock() - self.wrote_at < COOLDOWN_S)

    # ---- serviceBridge() --------------------------------------------------------------------
    def feed(self, data: bytes) -> None:
        self.rx += data
        while self._service():
            pass

    def _service(self) -> bool:
        """Parse one frame from ``rx`` if a whole one is there; False when it needs more bytes."""
        if not self.rx:
            return False
        if self.rx[0] != 0x01:                      # resync on junk
            del self.rx[0]
            return True
        if len(self.rx) < 4:
            return False
        length, rsp_len, cmd = self.rx[1], self.rx[2], self.rx[3]
        if length > 48:                             # swallowed whole, never answered
            if len(self.rx) < 4 + length:
                return False
            del self.rx[:4 + length]
            return True
        if len(self.rx) < 4 + length:
            return False
        data = bytes(self.rx[4:4 + length])
        del self.rx[:4 + length]
        rsp_len = min(rsp_len, 40)
        rsp = bytearray(rsp_len)                    # 0x01 / 0x02 echo rsp_len zeroed bytes
        if cmd == 0x01:
            rsp[:3] = bytes(FW_VERSION)[:rsp_len]
        elif cmd == 0x02:
            rsp[:3] = bytes([PROTOCOL_VERSION, GAMME_MV, self.cell_count])[:rsp_len]
        elif cmd == 0x10:
            reg = (data[0] << 8 | data[1]) if length == 2 else -1
            fields = self._read_register(reg) if reg in READABLE else None
            if fields is None:
                rsp = bytearray([0xFF])
            else:
                rsp = bytearray([len(fields)])
                for v in fields:
                    v &= 0xFFFF
                    rsp += bytes([v & 0xFF, v >> 8])
        elif cmd == 0x11:
            st, before, after = RS_BAD_REQUEST, 0, 0
            if length == 1 and data[0] == RESET_QUERY:
                st = RS_READY if self.reset_enabled else RS_DISABLED
            elif length == 1 and data[0] == RESET_CONFIRM:
                self.armed_requests += 1
                if not self.reset_enabled:
                    st = RS_DISABLED
                elif not self._cooling_down():
                    st, before, after = self._reset()
            rsp = bytearray([st, before, after, 1 if st == RS_SURVIVED else 0])
        else:
            rsp = bytearray()
        self.tx += bytes([cmd, len(rsp)]) + rsp
        return True


class FakeSerial:
    """Stands in for ``serial.Serial`` so the real ``SerialBridge`` drives a ``MockBslDevice``.
    Records the DTR / RTS levels at open (the ESP32-C3 auto-reset must not fire) and the read
    timeout in force when each frame was written."""

    def __init__(self, device: MockBslDevice):
        self.device = device
        self.port = None
        self.baudrate = None
        self.timeout = None
        self.dtr = True
        self.rts = True
        self.is_open = False
        self.dtr_rts_at_open = None
        self.writes: List[tuple] = []   # (frame bytes, timeout at write)

    def open(self) -> None:
        self.dtr_rts_at_open = (self.dtr, self.rts)
        self.is_open = True

    def close(self) -> None:
        self.is_open = False

    def reset_input_buffer(self) -> None:
        self.device.tx.clear()

    def write(self, data: bytes) -> int:
        self.writes.append((bytes(data), self.timeout))
        self.device.feed(bytes(data))
        return len(data)

    def flush(self) -> None:
        pass

    def read(self, n: int) -> bytes:
        out = bytes(self.device.tx[:n])
        del self.device.tx[:n]
        return out
