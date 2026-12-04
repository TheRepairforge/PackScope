"""Canned HiKOKI packs for exploring the app without hardware.

The base register fields are a real BSL36A18 read on our own bench (one cell at 0 mV = a dead
cell); the other demos change only the fields that define the scenario.
"""

from __future__ import annotations

import copy
from typing import Callable, Dict, List, Optional

from ...bridge import FakeBridge
from . import protocol
from .verdict import lock_or, mv_any_lock, mv_lock_flags_from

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

NO_CODES = [200, 1] + [0] * 36


def base_registers() -> Dict[int, Optional[List[int]]]:
    # R1016 as no-reply: not every pack answers it (bench: two BSL36A18 did not); the decode
    # reads it for lock_flags[6] and tolerates a mute register (lock_flags[6] stays 0).
    return copy.deepcopy({1001: R1001, 1004: R1004, 1010: R1010, 1003: R1003, 1009: R1009,
                          1016: None})


def bridge_for(registers: Dict[int, Optional[List[int]]]) -> FakeBridge:
    fb = FakeBridge()
    for reg, fields in registers.items():
        fb.add(protocol.register_frame(reg), protocol.encode_register_response(fields))
    fb.add(bytes([0x01, 0x00, 0x03, 0x01]), bytes([0x00, 0x01, 0x00]))      # fw version
    fb.add(bytes([0x01, 0x00, 0x03, 0x02]), bytes([0x02, 0x04, 0x0A]))      # contract: v2, gamme 4, 10 cells
    # The shipped default: the device build has the lockout reset DISABLED (query and armed
    # request both answer status 0), so the Desk's reset button stays inactive.
    fb.add(protocol.reset_query_frame(), bytes([0, 0, 0, 0]))
    fb.add(protocol.reset_frame(), bytes([0, 0, 0, 0]))
    return fb


class ResettableBridge(FakeBridge):
    """A demo device whose build has the lockout reset ENABLED. The query answers READY and an
    armed request acts on the register state it holds: it clears the lockout flag (so the next
    read shows the pack unlocked) or, with ``survives``, leaves it set like a real fault."""

    def __init__(self, registers, *, survives: bool = False):
        super().__init__(default_ff=True)
        self.registers = registers
        self.survives = survives
        self.resets_applied = 0

    def transaction(self, frame: bytes, retries: int = 0, timeout=None) -> bytes:
        with self.lock:                  # one round trip at a time, like a real bridge
            return self._answer(frame)

    def _answer(self, frame: bytes) -> bytes:
        self.sent.append(bytes(frame))
        cmd = frame[3]
        if cmd == protocol.REGISTER_CMD:
            return protocol.encode_register_response(
                self.registers.get((frame[4] << 8) | frame[5]))
        if cmd == 0x01:
            return bytes([0x00, 0x01, 0x00])
        if cmd == 0x02:
            return bytes([0x02, 0x04, 0x0A])
        if cmd == protocol.RESET_CMD:
            arg = frame[4] if len(frame) > 4 else None
            if arg == protocol.RESET_QUERY:
                return bytes([int(protocol.ResetStatus.READY), 0, 0, 0])
            if arg != protocol.RESET_CONFIRM:
                return bytes([int(protocol.ResetStatus.BAD_REQUEST), 0, 0, 0])
            live = self.registers[1004]
            # The device reports the OR of the seven lock bytes before / after (reset.h).
            model_id = self.registers[1001][2]
            flags = mv_lock_flags_from(live, model_id)
            before = lock_or(flags)
            if not mv_any_lock(flags):
                return bytes([int(protocol.ResetStatus.NOTHING), 0, 0, 0])
            self.resets_applied += 1
            if self.survives:
                return bytes([int(protocol.ResetStatus.SURVIVED), before, before, 1])
            for i in range(16, 22):      # clear the whole fingerprint, as the firmware reset does
                live[i] = 0
            return bytes([int(protocol.ResetStatus.CLEARED), before, 0, 0])
        return b"\xff" * frame[2]


def _healthy_r1004() -> List[int]:
    f = list(R1004)
    f[16] = f[17] = 0            # the dead-cell pack's own lock flags (R1004[17], [18]) go too
    f[5:10] = [3600, 3650, 3620, 3600, 3630]
    f[4] = sum(f[5:10])          # bank L total = sum of its cells
    f[10] = 18100                # bank H total, same per-cell average
    for i in range(16, 22):      # clear the lock bytes R1004[17..22]: the real base frame is a
        f[i] = 0                 # locked pack; a healthy demo must not carry them
    return f


def dead_cell() -> FakeBridge:
    return bridge_for(base_registers())


def healthy() -> FakeBridge:
    r = base_registers()
    r[1004] = _healthy_r1004()
    r[1003] = list(NO_CODES)
    return bridge_for(r)


def false_lockout() -> FakeBridge:
    r = base_registers()
    f = _healthy_r1004()
    f[19] = 0x80                      # R1004[20] b7: a bench-characterised pair on BSL36A18
    r[1004] = f                       # cells healthy and balanced -> REPAIRABLE
    r[1003] = list(NO_CODES)
    return bridge_for(r)


def over_charge() -> FakeBridge:
    r = base_registers()
    r[1004] = _healthy_r1004()
    codes = [200, 1, 0, 0, 0, 0, 0, 0, 108] + [0] * 29
    r[1003] = codes
    return bridge_for(r)


def _locked_registers():
    r = base_registers()
    f = _healthy_r1004()
    f[19] = 0x80                      # R1004[20] b7: a bench-characterised pair on BSL36A18
    r[1004] = f
    r[1003] = list(NO_CODES)
    return r


def reset_enabled_clears() -> FakeBridge:
    """False lockout, device with the reset enabled: the reset clears it."""
    return ResettableBridge(_locked_registers())


def reset_enabled_survives() -> FakeBridge:
    """Device with the reset enabled, but the lockout flag survives it (a real fault)."""
    return ResettableBridge(_locked_registers(), survives=True)


DEMO_PACKS: Dict[str, Callable[[], FakeBridge]] = {
    "Dead cell (BSL36A18)": dead_cell,
    "Healthy (BSL36A18)": healthy,
    "False lockout (BSL36A18)": false_lockout,
    "Over-charge logged (BSL36A18)": over_charge,
    "Lockout, reset enabled (BSL36A18)": reset_enabled_clears,
    "Lockout survives reset (BSL36A18)": reset_enabled_survives,
}
