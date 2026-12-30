"""Seeded fuzz of the HiKOKI read, the reset button and the history: a faulty link, registers that miss,
and register frames mutated from the real bench packs (fixtures/bsl_packs_v1.0.0.json).

Every case is reproducible: its seed is in the assertion message. Not covered on purpose: a late reply
to ANOTHER register. The 0x10 reply carries no register number, so the Desk cannot tell it apart; the
register timeout outlasting the device is what prevents it (protocol.REGISTER_TIMEOUT_S).
"""

import json
import random

import pytest

from bsl_device import MockBslDevice, load_packs
from fuzz_link import FAULTS, FaultySerial, NoiseSerial, open_bridge
from packscope import db as dbmod
from packscope.bridge import BridgeError
from packscope.core import registry
from packscope.core.gamme import ViewContext
from packscope.core.verdict import Verdict
from packscope.gammes.hikoki import decode, protocol
from packscope.gammes.hikoki.verdict import reset_confidence, reset_offered

G = registry.by_id(4)
PACKS = load_packs()
VALID = [p for p in PACKS.values() if p["expect"]["valid"]]
LINK_FAULTS = tuple(f for f in FAULTS if f != "late")


@pytest.fixture(autouse=True)
def _fresh_session(monkeypatch):
    monkeypatch.setattr(protocol, "_seen_1016", None)
    for k in ("_last_id", "_survived_id", "_last_reading"):
        monkeypatch.setattr(G, k, None)


@pytest.fixture
def conn():
    c = dbmod.connect_memory()
    yield c
    c.close()


def _regs(pack):
    return {int(k): (list(v) if v is not None else None) for k, v in pack["regs"].items()}


def _check_valid(b, conn, why):
    """What holds for ANY valid reading: it draws, and its stored row reloads and re-decodes the same."""
    assert {"R1001", "R1003", "R1004"} <= set(b.raw), why
    assert b.model_id and len(b.cell_l) == 5 and len(b.lock_flags) == 7, why
    assert all(0 <= x <= 0xFF for x in b.lock_flags) and b.soc_pct <= 100, why
    # A field is a 16-bit word: nothing decoded from one can leave that (a missing field is -1).
    assert all(0.0 <= v <= 65.536 for v in b.cell_l + [b.bank_l_v, b.bank_h_v]), why
    assert abs(b.temp_c) <= 0xFFFF and 0 <= b.charge_count <= 0xFFFF, why
    v = G.verdict(b)
    assert v != Verdict.UNKNOWN, why
    assert G.describe(b, ViewContext()).pages, why
    row = G.to_row(b)
    stored = dbmod.get_reading(conn, dbmod.insert_reading(conn, G, b))
    assert {k: stored[k] for k in row} == row, why
    raw = json.loads(stored["raw_frame_hex"])
    again = decode.decode_all(lambda reg: raw.get(f"R{reg}"))
    again.mask_survived_reset = b.mask_survived_reset
    assert again == b, why
    G.row_metrics(stored)
    G.detail_lines(stored)


def _check_invalid(b, conn, why):
    assert not G.is_valid(b) and G.verdict(b) == Verdict.UNKNOWN, why
    assert not reset_offered(reset_confidence(b, Verdict.UNKNOWN)), why
    with pytest.raises(ValueError):
        dbmod.insert_reading(conn, G, b)


def test_link_faults_never_change_a_valid_reading(monkeypatch, conn):
    seen = {"ok": 0, "failed": 0}
    clean = [decode.decode_all(_regs(p).get) for p in VALID]
    for seed in range(400):
        rng = random.Random(seed)
        protocol._seen_1016 = None
        i, j = rng.randrange(len(VALID)), rng.randrange(len(VALID))
        dev = MockBslDevice(VALID[i])
        ser = FaultySerial(dev, rng, rng.choice((0.1, 0.3, 0.6)), LINK_FAULTS)
        bridge = open_bridge(monkeypatch, ser)
        why = f"seed {seed}"
        try:
            b = G.read(bridge)
        except BridgeError:
            seen["failed"] += 1
        else:
            why += f" faults {ser.hits}"
            if b.valid:
                seen["ok"] += 1
                assert b == clean[i], why
            else:
                _check_invalid(b, conn, why)
        # The next pack on a good link reads as if nothing had happened before.
        ser.rate = 0.0
        dev.attach(VALID[j])
        assert G.read(bridge) == clean[j], why
    assert min(seen.values()) > 25, seen


def test_registers_that_miss_never_make_a_better_verdict(conn):
    """Each register, missed at random, as a mute pack does: the identity, live frame and log gate the
    reading; the counters are display only; R1016 on a pack that answered it this session gates too."""
    for seed in range(600):
        rng = random.Random(seed)
        pack = rng.choice(VALID)
        clean = decode.decode_all(_regs(pack).get)
        regs = _regs(pack)
        seen = (clean.model_id, clean.serial) if "R1016" in clean.raw else None
        missed = set()

        def read(reg):
            if rng.random() < 0.15:
                missed.add(reg)
                return None
            f = regs.get(reg)
            if f is not None and rng.random() < 0.05:
                missed.add(reg)
                return f[:rng.randrange(len(f))]      # a short frame
            return f
        b = decode.decode_all(read, seen)
        why = f"seed {seed} {pack['name']} missed {sorted(missed)}"
        if not b.valid:
            _check_invalid(b, conn, why)
            continue
        assert G.verdict(b) == G.verdict(clean), why
        assert b.lock_flags == clean.lock_flags, why
        assert reset_confidence(b, G.verdict(b)) == reset_confidence(clean, G.verdict(clean)), why


def test_mutated_register_frames(conn):
    valid = 0
    for seed in range(1500):
        rng = random.Random(seed)
        regs = _regs(rng.choice(VALID))
        for _ in range(rng.randint(1, 6)):
            reg = rng.choice(list(regs))
            f = regs[reg]
            if not f:
                continue
            kind = rng.randrange(4)
            if kind == 0:
                f[rng.randrange(len(f))] = rng.choice((0, 1, 0xFF, 0x7FFF, 0xFFFF, rng.randrange(0x10000)))
            elif kind == 1:
                regs[reg] = f[:rng.randrange(len(f))]
            elif kind == 2:
                regs[reg] = [rng.randrange(0x10000) for _ in f]
            else:
                regs[reg] = f + [rng.randrange(0x10000) for _ in range(rng.randint(1, 50))]
        b = decode.decode_all(regs.get)
        if b.valid:
            valid += 1
            _check_valid(b, conn, f"seed {seed}")
        else:
            _check_invalid(b, conn, f"seed {seed}")
    assert valid > 300


def test_arbitrary_bytes_from_the_port(monkeypatch, conn):
    shown = decode.decode_all(_regs(VALID[0]).get)
    for seed in range(400):
        rng = random.Random(seed)
        bridge = open_bridge(monkeypatch, NoiseSerial(rng))
        try:
            b = G.read(bridge)
        except BridgeError:
            pass
        else:
            (_check_valid if b.valid else _check_invalid)(b, conn, f"seed {seed}")
        try:
            G.bridge_repair_offer(bridge, shown)
        except BridgeError:                         # the screen then shows no offer
            pass


# --------------------------------------------------------------------------- the reset
def test_the_reset_reports_success_only_when_the_offered_pack_cleared(monkeypatch):
    """Link faults and a pack swapped after the offer: one armed request at most, never one for another
    pack, and "cleared" only when the device cleared this one."""
    lockable = [p for p in VALID if p["expect"]["reset"] in ("LIKELY", "POSSIBLE")]
    seen = {"green": 0, "refused": 0, "unknown": 0}
    for seed in range(400):
        rng = random.Random(seed)
        mine, other = rng.sample(lockable, 2)
        dev = MockBslDevice(mine, outcome=rng.choice(("clears", "clears", "survives", "mute")))
        ser = FaultySerial(dev, rng, 0.0, LINK_FAULTS)
        bridge = open_bridge(monkeypatch, ser)
        G._survived_id = protocol._seen_1016 = None
        b = G.read(bridge)
        assert G.bridge_repair_offer(bridge, b).ready
        swapped = rng.random() < 0.3
        same = b.raw["R1001"][2:3] + b.raw["R1001"][8:14] == (
            other["regs"]["1001"][2:3] + other["regs"]["1001"][8:14])
        if swapped:
            dev.attach(rng.choice((other, None)))
        ser.rate = rng.choice((0.0, 0.0, 0.3))
        why = f"seed {seed} swapped {swapped}"
        try:
            out = G.bridge_repair_run(bridge, b)
        except BridgeError:
            seen["unknown"] += 1
            out = None
        why += f" faults {ser.hits}"
        assert dev.armed_requests <= 1, why
        if swapped and not same:
            assert dev.armed_requests == 0 and (out is None or out.kind == "amber"), why
            seen["refused"] += 1
        if out is not None and out.kind == "green":
            seen["green"] += 1
            assert dev.writes == 1 and dev.outcome == "clears", why
            ser.rate = 0.0
            assert not any(G.read(bridge).lock_flags), why
    assert min(seen.values()) > 10, seen
