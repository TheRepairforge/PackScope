"""HiKOKI MV register pass-through over the PocketOBI-BSL bridge (opcode 0x10).

Wire format (PocketOBI-BSL/bridge.cpp is the source of truth):

    request  [0x01, len=2, rsp_len(ignored), 0x10, regHi, regLo]
    response [0x10, outLen, count, f0Lo, f0Hi, f1Lo, f1Hi, ...]

``count`` little-endian uint16 fields follow; ``count == 0xFF`` means the register did
not answer (mute pack / timeout / Old-protocol reply). ``outLen`` is the real response
length and overrides the request's declared ``rsp_len``.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum
from typing import List, Optional, Tuple

from ...bridge import BridgeClient, BridgeError
from . import decode
from .model import MVBatteryData

REGISTER_CMD = 0x10
NO_REPLY = 0xFF

# Lockout reset (bridge opcode 0x11, DECISIONS.md D32). Enabled in every release build (D71); a
# PocketOBI-BSL built with MV_RESET_ENABLED 0 answers ResetStatus.DISABLED and never touches the pack.
RESET_CMD = 0x11
RESET_CONFIRM = 0xA5          # mandatory arming byte, mirrors MV_BRIDGE_RESET_CONFIRM
RESET_QUERY = 0x00            # asks "is the reset available?" — never writes, mirrors MV_BRIDGE_RESET_QUERY
# A real reset runs up to 4 x (apply + re-wake + re-read) on the device, then up to 3 hold reads.
# The per-read timeout of this one transaction is raised well above the default 1 s. On the firmware
# (reset.cpp resetLockoutEx, MV_RESET_ATTEMPTS = 4): one full pack read first, a pre-write state read,
# then per attempt 6 x (50, 51) pairs = 3.4 s of writes + a state read (wake + R1001 + R1004 + R1016,
# each read up to 3.6 s at the retry limit) and, after a mute read, one more before the next attempt;
# then 3 hold reads 1 s apart. Typically 20-45 s; with every read needing its retries, about 140 s
# (full read ~26 s, a state read ~12 s each). 150 s covers the slow-but-alive run, so it is not
# reported as "outcome unknown" (tools/check_coherence.py, D38). A device that died mid-run is
# reported after the same wait.
RESET_TIMEOUT_S = 150.0
# One 0x10 read on the device is up to MV_READ_RETRIES (3) x (400 ms first byte + up to 700 chars
# at 9600 Bd + 30 ms), about 3.6 s worst case (PocketOBI-BSL protocol.cpp mvReadRegister). The
# echo carries no register number, so a reply that arrives after a Desk-side timeout would be
# taken as the answer to the NEXT register. The timeout must therefore outlast the device, which
# also wakes the pack first after 30 s idle (bridge.cpp, about 2.5 s more): ~6 s worst case.
REGISTER_TIMEOUT_S = 8.0


def register_frame(reg: int) -> bytes:
    return bytes([0x01, 0x02, 0x00, REGISTER_CMD, (reg >> 8) & 0xFF, reg & 0xFF])


def encode_register_response(fields: Optional[List[int]]) -> bytes:
    """Device-side encoding of a register reply (used by the fake bridge and tests)."""
    if fields is None:
        return bytes([NO_REPLY])
    out = bytearray([len(fields)])
    for v in fields:
        out += bytes([v & 0xFF, (v >> 8) & 0xFF])
    return bytes(out)


def parse_register_response(payload: bytes) -> Optional[List[int]]:
    """Payload -> list of fields, or None for the no-reply sentinel."""
    if len(payload) < 1:
        raise BridgeError("empty register response")
    count = payload[0]
    if count == NO_REPLY:
        return None
    if len(payload) != 1 + 2 * count:
        raise BridgeError(
            f"register response length mismatch: count={count}, payload={len(payload)}")
    return [payload[1 + 2 * i] | (payload[2 + 2 * i] << 8) for i in range(count)]


def read_register(bridge: BridgeClient, reg: int) -> Optional[List[int]]:
    return parse_register_response(
        bridge.transaction(register_frame(reg), retries=1, timeout=REGISTER_TIMEOUT_S))


def identity(r1001: List[int]) -> List[int]:
    """What tells one pack from another in R1001: the model id, the date and the serial."""
    return list(r1001[2:3]) + list(r1001[8:14])


def read_identity(bridge: BridgeClient) -> Optional[List[int]]:
    """Identity of the pack attached now, None when it does not answer (asked twice: a wake can miss)."""
    f = read_register(bridge, 1001) or read_register(bridge, 1001)
    return identity(f) if f else None


# The last pack that answered R1016 this session, (model id, serial): one slot, as on the device
# (decode.cpp mvNote1016Seen). A later miss on that pack gives no reading.
_seen_1016: Optional[Tuple[int, str]] = None


def read_all(bridge: BridgeClient) -> MVBatteryData:
    """Full read of the connected HiKOKI pack into a decoded ``MVBatteryData``.
    A pack that does not answer yields ``valid == False``, not an exception."""
    global _seen_1016
    b = decode.decode_all(lambda reg: read_register(bridge, reg), _seen_1016)
    if b.valid and "R1016" in b.raw:
        _seen_1016 = (b.model_id, b.serial)
    return b


# ----------------------------------------------------------------------------- lockout reset
class ResetStatus(IntEnum):
    """Wire values of the reset response (PocketOBI-BSL reset.h ``ResetStatus``) — never renumber."""
    DISABLED = 0       # device build has the reset off: nothing was written
    CLEARED = 1        # lockout flag observed cleared
    SURVIVED = 2       # every application done, flag still set: a real fault (rule 5 / F5)
    NOTHING = 3        # no lockout flag was set: nothing written
    NO_PACK = 4        # pack did not answer: nothing written, or (mask_after 0xFF) written then mute
    BAD_REQUEST = 5    # refused, nothing done: arming byte missing, the D53 cooldown, or a pack that survived a run
    READY = 6          # answer to the QUERY: the reset is enabled, an armed request will write
    UNSUPPORTED = 255  # Desk-side only: firmware predates opcode 0x11


@dataclass
class ResetResult:
    status: ResetStatus
    mask_before: int = 0
    mask_after: int = 0       # 0xFF = the pack went mute, final mask unknown
    survived: bool = False

    @property
    def written(self) -> bool:
        """True when the device sent write frames to the pack: CLEARED, SURVIVED, or NO_PACK with
        mask_after 0xFF (written, then mute; the device starts its cooldown on it too, bridge.cpp)."""
        return (self.status in (ResetStatus.CLEARED, ResetStatus.SURVIVED)
                or (self.status == ResetStatus.NO_PACK and self.mask_after == 0xFF))


def reset_frame() -> bytes:
    return bytes([0x01, 0x01, 0x00, RESET_CMD, RESET_CONFIRM])


def reset_query_frame() -> bytes:
    return bytes([0x01, 0x01, 0x00, RESET_CMD, RESET_QUERY])


def parse_reset_response(payload: bytes) -> ResetResult:
    """Payload -> result. An EMPTY payload is how a firmware without opcode 0x11 answers (it echoes
    the command with length 0), reported as UNSUPPORTED rather than an error."""
    if len(payload) == 0:
        return ResetResult(ResetStatus.UNSUPPORTED)
    if len(payload) != 4:
        raise BridgeError(f"reset response length mismatch: {len(payload)} bytes")
    try:
        status = ResetStatus(payload[0])
    except ValueError as exc:
        raise BridgeError(f"unknown reset status 0x{payload[0]:02X}") from exc
    return ResetResult(status, payload[1], payload[2], bool(payload[3]))


def reset_lockout(bridge: BridgeClient) -> ResetResult:
    """Ask the device to run its lockout reset and report what happened.

    SAFETY: this is a WRITE. It is sent exactly once (``retries=0``) — never resent on a timeout,
    because a resend could apply the sequence twice and the outcome of a timed-out attempt is
    unknown. If the link times out, a BridgeError is raised; the caller must tell the user to
    RE-READ the pack to see where it stands, not to retry blindly.
    The device does the apply -> re-wake -> re-read -> retry loop itself; the Desk only triggers it.
    """
    try:
        payload = bridge.transaction(reset_frame(), retries=0, timeout=RESET_TIMEOUT_S)
    except BridgeError as exc:
        raise BridgeError(
            f"no answer to the reset request ({exc}); its outcome is UNKNOWN - re-read the pack "
            "before doing anything else") from exc
    return parse_reset_response(payload)


def reset_available(bridge: BridgeClient) -> ResetStatus:
    """Ask the device whether the lockout reset is available. READ-ONLY: the query never writes and
    never touches the pack, so it is safe to call at any time (and may be retried like any read).

    READY        the device build has the reset enabled
    DISABLED     the build has it off (the default): the repairer resets on the device or not at all
    UNSUPPORTED  the firmware predates opcode 0x11 (or its query)
    """
    result = parse_reset_response(bridge.transaction(reset_query_frame()))
    if result.status in (ResetStatus.READY, ResetStatus.DISABLED):
        return result.status
    return ResetStatus.UNSUPPORTED
