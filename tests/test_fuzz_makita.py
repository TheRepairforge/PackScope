"""Seeded fuzz of the Makita read, the unlock and the history on a faulty link and faulty packs.

Every case is reproducible: its seed is in the assertion message. What a failing link may do to a read
is fail it (BridgeError) or leave it invalid; it may never change what a valid reading says.
"""

import random

import pytest

from fuzz_link import FaultySerial, MockLxtDevice, NoiseSerial, open_bridge
from packscope import db as dbmod
from packscope.bridge import BridgeError
from packscope.core import registry
from packscope.core.contract import read_contract
from packscope.core.gamme import ViewContext
from packscope.core.verdict import Verdict
from packscope.gammes.makita import decode, demo, protocol
from packscope.ui.repair import unlock_outcome

G = registry.by_id(1)
PACKS = list(demo.DEMO_PACKS.values())
# Fields the optional D4/D6 sweep fills: a fault there leaves them out, which is allowed.
EXTENDED = {"ext_valid", "soc_raw", "od_event_count", "ol_event_count", "od_wear_pct", "ol_wear_pct",
            "fault_marker_a", "fault_marker_b", "asm_year", "asm_month", "asm_day"}


def _facts(r):
    return {k: v for k, v in vars(r).items() if k not in EXTENDED}


def _check_valid(r, conn, why):
    """What holds for ANY valid reading: physical ranges, a drawable view, an identical stored row."""
    assert 5.0 <= r.pack_voltage <= 22.0, why
    assert all(0.0 <= c <= 5.0 for c in r.cell) and len(r.cell) in (4, 5), why
    if r.temp_cell_valid:
        assert -100.0 <= r.temp_cell <= 250.0, why
    if r.board_temp_valid:
        assert -100.0 <= r.temp_mosfet <= 250.0, why
    assert 0 <= r.charge_count <= 0xFFF and 0 <= r.health_est_pct <= 100, why
    assert 0 <= r.capacity_ah <= 25.5, why
    view = G.describe(r, ViewContext())
    assert view.pages and view.verdict != Verdict.UNKNOWN, why
    row = G.to_row(r)
    stored = dbmod.get_reading(conn, dbmod.insert_reading(conn, G, r))
    assert {k: stored[k] for k in row} == row, why
    assert row["temp2_c"] is None or -100.0 <= row["temp2_c"] <= 250.0, why
    G.row_metrics(stored)
    G.detail_lines(stored)


def _check_invalid(r, conn, why):
    assert not G.is_valid(r), why
    assert G.verdict(r) == Verdict.UNKNOWN, why
    with pytest.raises(ValueError):
        dbmod.insert_reading(conn, G, r)
    assert unlock_outcome(r) == ("S_W_NOT_REREAD", None), why


@pytest.fixture
def conn():
    c = dbmod.connect_memory()
    yield c
    c.close()


def test_link_faults_never_change_a_valid_reading(monkeypatch, conn):
    seen = {"ok": 0, "failed": 0}
    clean = [protocol.read_all(p()) for p in PACKS]
    for seed in range(400):
        rng = random.Random(seed)
        i = rng.randrange(len(PACKS))
        dev = MockLxtDevice(PACKS[i]())
        ser = FaultySerial(dev, rng, rate=rng.choice((0.1, 0.3, 0.6)))
        bridge = open_bridge(monkeypatch, ser)
        why = f"seed {seed}"
        try:
            r = G.read(bridge)
        except BridgeError:
            seen["failed"] += 1
        else:
            why += f" faults {ser.hits}"
            if r.valid:
                seen["ok"] += 1
                assert _facts(r) == _facts(clean[i]), why
            else:
                _check_invalid(r, conn, why)
        # The next pack on a good link reads as if nothing had happened before.
        ser.rate, ser.held = 0.0, b""
        j = rng.randrange(len(PACKS))
        dev.attach(PACKS[j]())
        assert G.read(bridge) == clean[j], why
    assert min(seen.values()) > 25, seen


def _mutate(rng, data):
    """A pack that answers badly: flipped bytes, a tail or a run that did not answer (FF or 00)."""
    d = bytearray(data)
    kind = rng.randrange(4)
    if kind == 0:
        for _ in range(rng.randint(1, 4)):
            d[rng.randrange(len(d))] = rng.randrange(256)
    elif kind == 1:
        k = rng.randrange(len(d))
        d[k:] = b"\xff" * (len(d) - k)
    elif kind == 2:
        k = rng.randrange(len(d))
        n = rng.randint(1, len(d) - k)
        d[k:k + n] = bytes([rng.choice((0x00, 0xFF))]) * n
    else:
        d[:] = rng.randbytes(len(d))
    return bytes(d)


def test_mutated_pack_answers_stay_in_range(conn):
    valid = 0
    for seed in range(1500):
        rng = random.Random(seed)
        b = rng.choice(PACKS)()
        for cmd in (protocol.MODEL_CMD, protocol.READ_DATA_CMD, protocol.READ_MSG_CMD):
            if rng.random() < 0.5:
                b.add(cmd, _mutate(rng, b._responses[cmd[3:]]))
        if rng.random() < 0.4:                       # the older generation's answers, some of them wild
            b.add(protocol.F0513_MODEL_CMD, bytes([0x18, 0x30]))
            for c in protocol.F0513_VCELL_CMDS + [protocol.F0513_TEMP_CMD]:
                v = rng.choice((3700, 2980, 0, 6500, 0xFFFF, rng.randrange(0x10000)))
                b.add(c, v.to_bytes(2, "little"))
            if rng.random() < 0.5:
                b.add(protocol.READ_DATA_CMD, b"\xff" * 29)
        r = G.read(b)
        if r.valid:
            valid += 1
            _check_valid(r, conn, f"seed {seed}")
        else:
            _check_invalid(r, conn, f"seed {seed}")
    assert valid > 200


def test_a_live_answer_cut_short_is_never_a_reading():
    """The bytes the pack did not send read FF: no cut inside the decoded words (0..17) is valid."""
    for make in PACKS:
        for k in range(18):
            for fill in (0xFF, 0x00):
                b = make()
                live = bytearray(b._responses[protocol.READ_DATA_CMD[3:]])
                live[k:] = bytes([fill]) * (29 - k)
                b.add(protocol.READ_DATA_CMD, bytes(live))
                assert not G.read(b).valid, (make.__name__, k, fill)


def test_a_locked_pack_never_reads_healthy_from_a_cut_frame():
    """Bytes 0..21 carry the lock state. (A tail lost after them is the firmware's own rule: the verdict
    does not use byte 31, the write gate does, decode.frame_intact.)"""
    for make in (demo.false_lock, demo.latched):
        for k in range(1, 32):
            b = make()
            resp = bytearray(b._responses[protocol.READ_MSG_CMD[3:]])
            resp[8 + k:] = b"\xff" * (32 - k)
            b.add(protocol.READ_MSG_CMD, bytes(resp))
            r = G.read(b)
            assert G.verdict(r) != Verdict.HEALTHY, (make.__name__, k)
            assert not decode.frame_intact(r.msg), (make.__name__, k)


def test_arbitrary_bytes_from_the_port(monkeypatch, conn):
    for seed in range(400):
        rng = random.Random(seed)
        bridge = open_bridge(monkeypatch, NoiseSerial(rng))
        read_contract(bridge)                       # never raises
        try:
            r = G.read(bridge)
        except BridgeError:
            continue
        (_check_valid if r.valid else _check_invalid)(r, conn, f"seed {seed}")


# --------------------------------------------------------------------------- the unlock
def test_the_unlock_reports_success_only_for_the_pack_it_unlocked(monkeypatch):
    """Link faults and a pack swapped at any moment. "Unlocked" is only ever said when the diagnosed
    pack stored the repaired frame and answered the confirming read of it; a pack swapped in before
    the check is not written."""
    seen = {"ok": 0, "not re-read": 0, "refused": 0, "swapped": 0}
    for seed in range(600):
        rng = random.Random(seed)
        mine, other = demo.false_lock(), demo.false_lock()
        rom = mine._responses[protocol.READ_MSG_CMD[3:]][:8]
        frame = mine._responses[protocol.READ_MSG_CMD[3:]][8:]
        other.add(protocol.READ_MSG_CMD, bytes.fromhex("1807050214BC4E37") + frame)
        other_rom = bytes.fromhex("1807050214BC4E37")
        dev = MockLxtDevice(mine)
        ser = FaultySerial(dev, rng)
        bridge = open_bridge(monkeypatch, ser)
        before = G.read(bridge)
        dev.frames.clear()

        swap_at = rng.choice((None, None, rng.randrange(16)))
        swap_to = rng.choice((other, None))

        confirmed = []

        def swap(d, f):
            if swap_at is not None and len(d.frames) == swap_at:
                d.attach(swap_to)
            if f == protocol.READ_MSG_CMD and d.pack is mine and d.stored:
                confirmed.append(seed)
        dev.on_frame = swap
        ser.rate = rng.choice((0.0, 0.0, 0.05, 0.2))
        why = f"seed {seed} swap {swap_at}"
        try:
            after = protocol.unlock(bridge, before)
        except BridgeError:
            seen["refused"] += 1
            ok = None
        else:
            ok = unlock_outcome(after)[1]
            seen["ok" if ok else "not re-read"] += 1
        why += f" faults {ser.hits}"
        if swap_at is not None:
            seen["swapped"] += 1
        if ok:
            assert confirmed and (rom, decode.build_repaired_frame(frame)) in dev.stored, why
        # Swapped in before the fresh read of the frame (3 reads, no fault): never written.
        if swap_at is not None and swap_at < 3 and not ser.hits:
            assert not dev.stored, why
            assert ok is None, why
        for r, f in dev.stored:
            assert f == decode.build_repaired_frame(frame), why
            assert r in (rom, other_rom), why
    assert min(seen.values()) > 20, seen
