"""HiKOKI decode + verdict on the bench packs (and two synthetic threshold pins).

The register frames and the expected results live in the firmware tree
(PocketOBI-BSL/tools/hostsim/packs.json), which also runs the firmware's own decode on them
(test_packs.py there). This test runs PackScope's side against the same 'expect' blocks, so a decode
or verdict change on either side is caught on real packs. It reads the firmware tree when it is a
sibling of this checkout (FW_DIR overrides the path), else the copy pinned at the firmware's release
tag in fixtures/ (CI has no firmware tree; test_e2e_bsl.py checks the copy against the tag).
"""
import json
import os

import pytest

from packscope.gammes.hikoki import verdict as V
from packscope.gammes.hikoki.decode import decode_all

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FW_DIR = os.environ.get("FW_DIR", os.path.join(os.path.dirname(ROOT), "PocketOBI-BSL"))
FIXTURE = os.path.join(FW_DIR, "tools", "hostsim", "packs.json")
if not os.path.isfile(FIXTURE):
    FIXTURE = os.path.join(ROOT, "tests", "fixtures", "bsl_packs_v1.0.0.json")

PACKS = json.load(open(FIXTURE, encoding="utf-8"))["packs"]


def _mv(x):
    return int(round(x * 1000))


def _desk(regs, survived=False):
    regs = {int(k): v for k, v in regs.items()}
    b = decode_all(lambda reg: regs.get(reg))
    if b.valid and survived:
        b.mask_survived_reset = True     # the lock survived a run this session (D84), as test_packs.py
    v = V.compute_verdict(b) if b.valid else None
    maker, known = V.mv_maker_broken(b.model_id, b.lock_flags)
    return {
        "valid": b.valid, "model": b.model_id, "is18": b.is_18v, "packV": _mv(b.pack_v),
        "bankL": _mv(b.bank_l_v), "bankH": _mv(b.bank_h_v), "cells": [_mv(c) for c in b.cell_l],
        "spread": _mv(b.cell_spread_l), "lock": ",".join("%02X" % x for x in b.lock_flags),
        "verdict": v.name if v is not None else "UNKNOWN",
        "reason": V.verdict_reason(b, v) if v is not None else None,
        "action": V.verdict_action(b, v) if v is not None else None,
        "reset": V.reset_confidence(b, v).name if v is not None else "NONE",
        "nonResettable": V.reset_non_resettable_warning(b),
        "packLocked": V.mv_pack_locked(b.model_id, b.lock_flags), "maker": maker,
        "makerKnown": known, "soc": int(round(b.soc_pct)), "fuse": b.fuse_blown,
        "crit": b.critical_over_charge, "codeFault": b.code_fault, "codeSuspect": b.code_suspect,
        "faultFam": int(b.fault_fam), "suspectFam": int(b.suspect_fam), "charges": b.charge_count,
        "codes": list(b.error_code), "stored": b.stored_valid,
        "storedBankL": _mv(b.stored_bank_l_v), "storedBankH": _mv(b.stored_bank_h_v),
        "temp": int(b.temp_c), "current": b.current_raw, "storedTemp": int(b.stored_temp_c),
        "storedCurrent": b.stored_current_raw, "tripValid": b.trip_valid,
        "trip": ",".join("%02X" % x for x in b.trip_flags), "tripIo": list(b.trip_io),
        "tripFuse": b.trip_fuse, "tripClass": V.mv_trip_class(b.model_id, b.trip_flags).name,
    }


@pytest.mark.parametrize("pack", PACKS, ids=[p["name"] for p in PACKS])
def test_real_pack(pack):
    got = _desk(pack["regs"], pack.get("survived", False))
    diff = {k: (got.get(k), want) for k, want in pack["expect"].items() if got.get(k) != want}
    assert not diff, "%s (%s): got vs expected %s" % (pack["name"], pack["why"], diff)
