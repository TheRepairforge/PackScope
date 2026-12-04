"""Demo HISTORY dataset for the HiKOKI gamme — realistic BSL36A18 packs so the Batteries screen
can be explored, demoed or filmed without hardware. Everything is tagged is_demo=1, so
db.clear_demo() removes it cleanly and real data stays untouched.

Includes: a healthy daily pack, a false lockout cleared on the device and held after charging,
the dead-cell pack read on the bench, and a pack that DEGRADES over time
(HEALTHY -> HEALTHY -> SUSPECT -> REAL_FAULT) for the verdict-evolution strip and trends.
"""

from __future__ import annotations

from typing import List, Optional

from ... import db as dbmod
from . import decode, demo


def _regs(serial: tuple, charges: int, cells: List[int], bank_h: int, mask: int = 0,
          codes: Optional[List[int]] = None, fuse: int = 0, bc4: int = 0):
    """Register fields for one pack state, built on the bench-read base frame. The base frame is a
    locked pack, so the 7-byte fingerprint (R1004[17..22]) is cleared and set explicitly: ``bc4``
    (R1004[18]) is the firmware lockout (axis B, V2), ``mask`` (R1004[20]) the vendor flag (axis A)."""
    r = demo.base_registers()
    r[1001][8:14] = list(serial)                       # date (YY, MM, DD) + 3 more fields
    f = r[1004]
    f[5:10] = cells
    f[4] = sum(cells)                                  # bank L total = sum of its cells
    f[10] = bank_h
    for i in range(16, 22):                            # clean fingerprint, then set the intended lock
        f[i] = 0
    f[19] = mask or bc4                                # R1004[20]: NON-B lockout bit (b7) + vendor flag
    _ = bc4                                            # (bc4 kept in the signature for callers)
    f[24] = fuse
    r[1010][2] = charges
    r[1003] = [200, 1] + [0] * 36
    for i, c in enumerate(codes or []):
        r[1003][8 + i] = c
    return r


def _read(regs):
    return decode.decode_all(lambda reg: regs.get(reg))


def _ins(conn, regs, read_at):
    from . import GAMME      # lazy: the package imports this module
    return dbmod.insert_reading(conn, GAMME, _read(regs), fw_version="demo",
                                read_at=read_at, is_demo=True)


def _serial(regs) -> str:
    return _read(regs).serial


def seed(conn) -> int:
    """Insert the HiKOKI demo dataset. Returns the number of batteries created."""
    if conn.execute("SELECT 1 FROM readings WHERE is_demo = 1 AND gamme = 'HIKOKI-MV' LIMIT 1"
                    ).fetchone():
        return 0

    healthy = [3640, 3650, 3630, 3645, 3635]

    # 1) Healthy daily pack ---------------------------------------------------
    A = (21, 5, 17, 10, 22, 31)
    sA = _serial(_regs(A, 120, healthy, sum(healthy)))
    dbmod.upsert_battery(conn, sA, alias="Grinder pack 36V", owner="mine",
                         status="repaired", tags=["daily"], is_demo=True)
    for d, n in (("2026-06-02T09:10:00", 120), ("2026-07-06T14:00:00", 150),
                 ("2026-08-09T10:30:00", 185)):
        _ins(conn, _regs(A, n, healthy, sum(healthy)), d)

    # 2) False lockout, reset on the device, held after charging --------------
    B = (20, 11, 3, 14, 8, 2)
    low = [3250, 3260, 3255, 3250, 3245]
    sB = _serial(_regs(B, 96, low, sum(low), mask=0x80))
    dbmod.upsert_battery(conn, sB, alias="", owner="Client Dubois",
                         status="repaired", tags=["false-lockout"], is_demo=True)
    b_before = _ins(conn, _regs(B, 96, low, sum(low), mask=0x80), "2026-08-12T11:00:00")
    b_after = _ins(conn, _regs(B, 96, low, sum(low)), "2026-08-12T11:06:00")
    sid = dbmod.create_repair_session(conn, sB, b_before, "REPAIRABLE",
                                      started_at="2026-08-12T11:03:00", is_demo=True)
    dbmod.finish_repair_session(conn, sid, after_reading_id=b_after,
                                unlocked_ok=True, held=True,
                                notes="Lockout flag cleared by the reset on the device; held after a full charge.")

    # 3) Dead cell, read on the bench (the bench-read base frame) -------------
    C = (19, 1, 26, 13, 42, 20)
    r = demo.base_registers()
    sC = _serial(r)
    dbmod.upsert_battery(conn, sC, alias="Bench pack, dead cell", owner="mine",
                         status="parts", tags=["dead-cell"], is_demo=True)
    _ins(conn, r, "2026-09-15T16:20:00")

    # 4) Degrading pack: HEALTHY -> HEALTHY -> SUSPECT -> REAL_FAULT ----------
    D = (22, 3, 9, 7, 41, 12)
    sD = _serial(_regs(D, 210, healthy, sum(healthy)))
    dbmod.upsert_battery(conn, sD, alias="BSL pack under watch", owner="mine",
                         status="to_diagnose", tags=["watch"], is_demo=True)
    _ins(conn, _regs(D, 210, healthy, sum(healthy)), "2026-05-11T10:00:00")
    _ins(conn, _regs(D, 250, [3600, 3640, 3620, 3610, 3630], 18100), "2026-06-20T10:00:00")
    _ins(conn, _regs(D, 285, [3580, 3600, 3590, 3585, 3595], 18350, codes=[51]),
         "2026-07-24T10:00:00")                       # banks drift 0.40 V apart (D85: the live gap is the CHECK)
    _ins(conn, _regs(D, 310, [3560, 3580, 3570, 3565, 3575], 17900, codes=[108]),
         "2026-08-30T10:00:00")                       # a critical over-charge logged
    return 4
