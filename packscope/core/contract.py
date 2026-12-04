"""The bridge contract — brand-independent.

Every PocketOBI-family firmware answers the same two queries (opcodes 0x01 version and 0x02
contract), whatever pack it reads. The contract carries the gamme id the Desk routes on
(see ``core/registry.py``); everything after it is the gamme's own business.
"""

from __future__ import annotations

from typing import NamedTuple, Optional, Tuple

from ..bridge import BridgeClient, BridgeError

VERSION_CMD = bytes([0x01, 0x00, 0x03, 0x01])              # interface/fw version
CONTRACT_CMD = bytes([0x01, 0x00, 0x03, 0x02])             # Desk<->fw contract (3 bytes)

# Compatibility-contract version this Desk build was written against. Must match
# PROTOCOL_VERSION in PocketOBI.ino and PocketOBI-BSL. Bump BOTH together, and ONLY when the coupling
# actually changes (a bridge command, a decode offset, or a mirrored verdict rule) —
# NOT on cosmetic firmware version bumps. A firmware that reports a different value
# (or none: an old firmware predating opcode 0x02) means verdicts may diverge.
# The 0x02 response is [protocol_version, gamme, cell_count]; byte 0 is still the version,
# so this check is unchanged for older 1-byte firmware.
EXPECTED_PROTOCOL = 2

# Gamme/family ids reported by the device in the contract (must match GAMME_* in
# PocketOBI.ino). Used to route decoding by what the device says, not the model string.
GAMME_LXT, GAMME_XGT, GAMME_M18, GAMME_MV = 1, 2, 3, 4
GAMME_NAMES = {GAMME_LXT: "LXT", GAMME_XGT: "XGT", GAMME_M18: "M18", GAMME_MV: "HiKOKI MV"}


def read_version(bridge: BridgeClient) -> Tuple[int, int, int]:
    """Query the bridge's interface/firmware version (3 bytes)."""
    p = bridge.transaction(VERSION_CMD)
    if len(p) < 3:
        raise BridgeError(f"short version response: {p.hex()}")
    return p[0], p[1], p[2]


class Contract(NamedTuple):
    """The device's compatibility contract (bridge opcode 0x02). Any field is
    ``None`` when the firmware is too old to report it (see :func:`read_contract`)."""
    protocol: Optional[int]     # contract version — checked against EXPECTED_PROTOCOL
    gamme: Optional[int]        # family id (GAMME_*) — for decoder routing
    cell_count: Optional[int]   # active family cell count reported by the device

    @property
    def gamme_name(self) -> str:
        return GAMME_NAMES.get(self.gamme, "?")


def read_contract(bridge: BridgeClient) -> Contract:
    """Query the firmware's compatibility contract (see CONTRACT_CMD).

    Returns a :class:`Contract`. Every field is ``None`` for a "legacy" firmware
    that predates opcode 0x02: such a firmware drops 0x02 into serviceBridge's
    default branch — it echoes the requested rsp_len but sends NO payload, so the
    read times out -> BridgeError. A firmware that predates the 3-byte contract
    (v1) answers with just the version byte, so ``gamme`` / ``cell_count`` come back
    ``None`` while ``protocol`` is still read. This probe never raises: a mismatch is
    a non-blocking warning, never a hard failure (the transport is a stable drop-in
    ArduinoOBI regardless of version).
    """
    try:
        p = bridge.transaction(CONTRACT_CMD, retries=0)
    except BridgeError:
        return Contract(None, None, None)
    return Contract(
        p[0] if len(p) >= 1 else None,
        p[1] if len(p) >= 2 else None,
        p[2] if len(p) >= 3 else None,
    )


def read_protocol_version(bridge: BridgeClient) -> int | None:
    """Contract version only (byte 0). Thin wrapper over :func:`read_contract`."""
    return read_contract(bridge).protocol
