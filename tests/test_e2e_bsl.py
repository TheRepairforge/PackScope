"""End to end on a mocked PocketOBI-BSL 1.0.0 board (#62): the real SerialBridge, the real contract
probe and gamme routing, the HiKOKI read, verdict and view, the history database and the reset
request, against a device that answers byte for byte as bridge.cpp v1.0.0 and keeps its own reset
gate (bsl_device.py). Every pack is a real bench read (fixtures/bsl_packs_v1.0.0.json).

What this cannot show: the pack's bus timing, a real wake, a real write. That is the bench half of
#62 (a real BSL board), which stays open.
"""
import json
import os
import subprocess

import pytest
import serial

from bsl_device import (COOLDOWN_S, FIRMWARE_TAG, FIXTURE, FakeSerial, MockBslDevice, RS_BAD_REQUEST,
                        load_packs)
from packscope import db as dbmod
from packscope import i18n
from packscope.bridge import BridgeError, SerialBridge
from packscope.core import contract as contractmod
from packscope.core import registry
from packscope.core.gamme import ViewContext
from packscope.core.verdict import Verdict
from packscope.gammes.hikoki import protocol

PACKS = load_packs()


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


@pytest.fixture
def rig(monkeypatch):
    """Returns make(pack_name, **device_kwargs) -> (device, fake_serial, bridge, gamme, conn)."""
    made = []

    def make(name, **kw):
        clock = Clock()
        dev = MockBslDevice(PACKS[name] if name else None, clock=clock, **kw)
        dev.clock_ctl = clock
        ser = FakeSerial(dev)
        monkeypatch.setattr(serial, "Serial", lambda: ser)
        bridge = SerialBridge("COM-MOCK")            # as the Connect screen opens it
        ver = contractmod.read_version(bridge)
        contract = contractmod.read_contract(bridge)
        gamme = registry.for_contract(contract)
        # The gamme is a module singleton that remembers a survived pack for the app session.
        monkeypatch.setattr(gamme, "_survived_id", None)
        monkeypatch.setattr(gamme, "_last_id", None)
        monkeypatch.setattr(protocol, "_seen_1016", None)
        conn = dbmod.connect_memory()
        made.append(conn)
        return dev, ser, bridge, gamme, conn, ver, contract

    yield make
    for c in made:
        c.close()


def _save(conn, gamme, reading, at):
    return dbmod.insert_reading(conn, gamme, reading, fw_version="1.0", read_at=at)


# ------------------------------------------------------------------- connect and route
def test_connect_routes_to_hikoki_without_resetting_the_board(rig):
    dev, ser, bridge, gamme, conn, ver, contract = rig("pack2")
    assert ser.dtr_rts_at_open == (False, False)       # no ESP32-C3 auto-reset pulse
    assert ver == (1, 0, 0)
    assert contract == (contractmod.EXPECTED_PROTOCOL, contractmod.GAMME_MV, 10)
    assert gamme.key == "HIKOKI-MV"
    assert dev.bus_reads == []                         # the handshake never touches the pack


def test_the_declared_cell_count_is_the_device_s_last_full_read(rig):
    """cellCount (decode.cpp) is set by the device's own full read (boot, reset), never by the 0x10
    pass-through: an 18 V pack attached at boot is declared 5, one plugged in later is not. The
    Desk routes on the gamme id only, never on this count."""
    name = next(n for n, p in PACKS.items() if p["expect"]["is18"])
    *_, contract = rig(name)
    assert contract.cell_count == 5
    dev, ser, bridge, gamme, *_, contract = rig(None)
    assert contract.cell_count == 10
    dev.attach(PACKS[name])
    b = gamme.read(bridge)
    assert gamme.is_valid(b) and b.is_18v                     # the Desk reads it right anyway
    assert contractmod.read_contract(bridge).cell_count == 10


# ----------------------------------------------------------------------- read and verdict
@pytest.mark.parametrize("name", list(PACKS))
def test_every_bench_pack_reads_to_the_firmware_verdict(rig, name):
    dev, ser, bridge, gamme, conn, *_ = rig(name)
    want = PACKS[name]["expect"]
    b = gamme.read(bridge)
    assert gamme.is_valid(b) == want["valid"]
    v = gamme.verdict(b)
    assert v.name == want["verdict"]
    assert ",".join("%02X" % x for x in b.lock_flags) == want["lock"]
    # One wake, then reads back to back; a pack without R1016 is woken once more
    # (the identity: still the same pack? then R1016 again).
    assert dev.wakes == (1 if dev.regs.get(1016) else 2)
    assert set(dev.bus_reads) <= {1001, 1003, 1004, 1009, 1010, 1016}
    view = gamme.describe(b, ViewContext())
    assert view.verdict == v and view.verdict_label and view.pages
    for f, timeout in ser.writes:
        if f[3] == protocol.REGISTER_CMD:
            assert timeout == protocol.REGISTER_TIMEOUT_S


def test_a_read_after_30_s_idle_wakes_the_pack_again(rig):
    dev, ser, bridge, gamme, *_ = rig("pack2")
    gamme.read(bridge)
    first = dev.wakes
    dev.clock_ctl.t += 31
    gamme.read(bridge)
    assert dev.wakes == 2 * first


PACK_1016 = next(n for n, p in PACKS.items() if p["expect"]["valid"] and p["regs"].get("1016"))


def test_a_missed_r1016_is_asked_again(rig):
    # One missed R1016 read is not "seventh lock byte clear" (firmware readAllData).
    dev, ser, bridge, gamme, *_ = rig(PACK_1016)
    real, missed = dev._read_register, []

    def flaky(reg):
        if reg == 1016 and not missed:
            missed.append(reg)
            dev.last_answer = None
            return None
        return real(reg)

    dev._read_register = flaky
    b = gamme.read(bridge)
    assert missed and gamme.is_valid(b)
    assert ",".join("%02X" % x for x in b.lock_flags) == PACKS[PACK_1016]["expect"]["lock"]


def test_a_pack_pulled_before_r1016_is_no_reading(rig):
    # The firmware gives no reading when the wake before the R1016 retry fails; the bridge answers the
    # same 0xFF for that and for a pack without R1016, so the identity is asked again.
    name = next(n for n, p in PACKS.items() if p["expect"]["valid"] and not p["regs"].get("1016"))
    dev, ser, bridge, gamme, *_ = rig(name)
    real = dev._read_register

    def pulled(reg):
        if reg == 1016:
            dev._mute = True
        return real(reg)

    dev._read_register = pulled
    assert not gamme.is_valid(gamme.read(bridge))


def test_a_pack_swapped_before_the_r1016_retry_is_no_reading(rig):
    # Pack A never answers R1016 and is swapped for B: B's seventh lock byte must not land on A.
    a = next(n for n, p in PACKS.items() if p["expect"]["valid"] and not p["regs"].get("1016"))
    dev, ser, bridge, gamme, *_ = rig(a)
    real = dev._read_register

    def swapped(reg):
        fields = real(reg)
        if reg == 1016 and fields is None:
            dev.attach(PACKS[PACK_1016])
        return fields

    dev._read_register = swapped
    assert not gamme.is_valid(gamme.read(bridge))


def test_a_pack_that_answered_r1016_earlier_gives_no_reading_without_it(rig):
    dev, ser, bridge, gamme, *_ = rig(PACK_1016)
    assert gamme.is_valid(gamme.read(bridge))
    dev.regs[1016] = None
    assert not gamme.is_valid(gamme.read(bridge))
    # another pack, never seen answering it, still reads
    other = next(n for n, p in PACKS.items() if p["expect"]["valid"] and not p["regs"].get("1016"))
    dev.attach(PACKS[other])
    assert gamme.is_valid(gamme.read(bridge))


def test_no_pack_attached_is_no_reading(rig):
    dev, ser, bridge, gamme, conn, *_ = rig(None)
    b = gamme.read(bridge)
    assert not gamme.is_valid(b)
    with pytest.raises(ValueError):
        dbmod.insert_reading(conn, gamme, b)


# --------------------------------------------------------------------------- history
def test_readings_land_in_history_under_the_hikoki_tab(rig):
    dev, ser, bridge, gamme, conn, *_ = rig("pack2")
    b = gamme.read(bridge)
    _save(conn, gamme, b, "2026-12-10T10:00:00")
    _save(conn, gamme, gamme.read(bridge), "2026-12-10T10:05:00")
    rows = dbmod.list_batteries(conn, family="HIKOKI-MV")
    assert len(rows) == 1 and rows[0]["n_readings"] == 2
    assert rows[0]["serial_no"] == b.serial_no
    assert dbmod.list_batteries(conn, family="LXT") == []
    hist = dbmod.get_history(conn, b.serial_no)
    assert [h["verdict"] for h in hist] == ["HEALTHY", "HEALTHY"]
    gd = json.loads(hist[0]["gamme_data_json"])
    assert gd["lock_flags"] == [0] * 7
    assert json.loads(hist[0]["raw_frame_hex"])        # raw register fields kept
    assert gamme.row_metrics(hist[0]) and gamme.detail_lines(hist[0])


# ----------------------------------------------------------------- reset request, cleared
def test_false_lockout_reset_clears_then_history_shows_before_and_after(rig):
    dev, ser, bridge, gamme, conn, *_ = rig("pack3", outcome="clears")
    b = gamme.read(bridge)
    assert gamme.verdict(b) == Verdict.REPAIRABLE
    _save(conn, gamme, b, "2026-12-10T10:00:00")
    reads_before = len(dev.bus_reads)
    offer = gamme.bridge_repair_offer(bridge, b)
    assert offer.ready and offer.confirm_text
    assert dev.writes == 0 and len(dev.bus_reads) == reads_before   # the probe is read-only

    out = gamme.bridge_repair_run(bridge)
    assert out.kind == "green" and out.reread
    assert dev.writes == 1
    armed = [(f, to) for f, to in ser.writes if f == protocol.reset_frame()]
    assert len(armed) == 1                                     # sent once, never resent
    assert armed[0][1] == protocol.RESET_TIMEOUT_S             # long timeout for the run only
    assert ser.timeout == 1.0                                  # restored afterwards

    after = gamme.read(bridge)
    assert gamme.verdict(after) == Verdict.HEALTHY
    assert not any(after.lock_flags)
    _save(conn, gamme, after, "2026-12-10T10:02:00")
    assert [v for _, v in dbmod.verdict_series(conn, b.serial_no)] == ["REPAIRABLE", "HEALTHY"]
    # A second offer on the cleared pack is not active: nothing left to clear.
    assert not gamme.bridge_repair_offer(bridge, after).ready


def test_the_device_refuses_a_second_write_inside_its_cooldown(rig):
    dev, ser, bridge, gamme, *_ = rig("pack8a", outcome="clears")
    b = gamme.read(bridge)
    assert gamme.bridge_repair_offer(bridge, b).ready          # POSSIBLE
    gamme.bridge_repair_run(bridge)
    dev.attach(PACKS["pack6"])                                 # next locked pack, same board
    dev.clock_ctl.t += 10
    b6 = gamme.read(bridge)
    assert gamme.bridge_repair_offer(bridge, b6).ready         # the Desk would offer it...
    out = gamme.bridge_repair_run(bridge)                      # ...the device says no
    assert out.kind == "amber" and not out.reread
    assert dev.writes == 1
    dev.clock_ctl.t += COOLDOWN_S
    assert gamme.bridge_repair_run(bridge).kind == "green"
    assert dev.writes == 2


# ---------------------------------------------------------------- reset request, re-locks
def test_a_lock_that_survives_is_a_fault_for_the_session_on_both_sides(rig):
    dev, ser, bridge, gamme, conn, *_ = rig("pack6", outcome="survives")
    b = gamme.read(bridge)
    assert gamme.verdict(b) == Verdict.REPAIRABLE
    out = gamme.bridge_repair_run(bridge)
    assert out.kind == "red"
    again = gamme.read(bridge)
    assert gamme.verdict(again) == Verdict.REAL_FAULT          # Desk mirrors the device memory
    assert not gamme.bridge_repair_offer(bridge, again).ready
    dev.clock_ctl.t += COOLDOWN_S * 10
    refused = gamme.bridge_repair_run(bridge)                  # device: refused until reboot
    assert refused.kind == "red" and not refused.reread        # ...and the Desk says it re-locked
    # Nothing was written by this request: never the "after 4 attempts" text of a run.
    assert i18n.t("HK_RST_SURVIVED") not in refused.text
    assert refused.text.startswith(i18n.t("HK_FAULT_RELOCK")) and i18n.t("HK_RST_REFUSED") in refused.text
    assert dev.writes == 1
    dev.reboot()
    assert gamme.bridge_repair_run(bridge).kind == "red"       # a power cycle forgets it
    assert dev.writes == 2


def test_written_then_mute_is_outcome_unknown_and_asks_for_a_reread(rig):
    dev, ser, bridge, gamme, *_ = rig("pack3", outcome="mute")
    gamme.read(bridge)
    out = gamme.bridge_repair_run(bridge)
    assert out.kind == "amber" and out.reread
    assert not gamme.is_valid(gamme.read(bridge))


# ------------------------------------------------------- the device owns the unlock gate
@pytest.mark.parametrize("name", [n for n, p in PACKS.items()
                                  if p["expect"]["reset"] in ("NONE", "FUTILE")])
def test_the_device_gate_refuses_what_it_rates_none_or_futile(rig, name):
    """Even when the Desk is bypassed (the button is inactive for these), an armed request writes
    nothing: the gate is the device's."""
    dev, ser, bridge, gamme, *_ = rig(name)
    b = gamme.read(bridge)
    if b.valid:
        assert not gamme.bridge_repair_offer(bridge, b).ready
    r = protocol.reset_lockout(bridge)
    assert not r.written and dev.writes == 0
    locked = any(int(x, 16) for x in PACKS[name]["expect"]["lock"].split(","))
    assert r.status == (protocol.ResetStatus.BAD_REQUEST if locked else protocol.ResetStatus.NOTHING)


def test_a_disabled_build_leaves_the_button_inactive_and_writes_nothing(rig):
    dev, ser, bridge, gamme, *_ = rig("pack3", reset_enabled=False)
    b = gamme.read(bridge)
    offer = gamme.bridge_repair_offer(bridge, b)
    assert not offer.ready
    assert gamme.bridge_repair_run(bridge).kind == "muted"
    assert dev.writes == 0


def test_a_pack_swapped_after_the_read_is_judged_by_the_device_on_its_own(rig):
    """The request carries no identity: the device re-reads whatever pack is attached now."""
    dev, ser, bridge, gamme, *_ = rig("pack3")
    b = gamme.read(bridge)
    assert gamme.bridge_repair_offer(bridge, b).ready
    dev.attach(PACKS["pack1"])                                 # dead-cell pack plugged in instead
    r = protocol.reset_lockout(bridge)
    assert r.status == protocol.ResetStatus.BAD_REQUEST and dev.writes == 0


# ----------------------------------------------------------------- framing, as bridge.cpp
def _raw(dev, data):
    dev.tx.clear()
    dev.feed(bytes(data))
    return bytes(dev.tx)


def test_bridge_framing_edges():
    dev = MockBslDevice(PACKS["pack2"])
    assert _raw(dev, [0x55, 0x01, 0x00, 0x03, 0x01]) == bytes([1, 3, 1, 0, 0])   # junk resynced
    assert _raw(dev, [0x01, 49, 0, 0x10] + [0] * 49) == b""                    # oversized: swallowed
    assert _raw(dev, [0x01, 0x00, 0x00, 0x7E]) == bytes([0x7E, 0])             # unknown opcode
    assert _raw(dev, [0x01, 0x01, 0x00, 0x10, 0x03]) == bytes([0x10, 1, 0xFF]) # 0x10 wrong length
    assert _raw(dev, list(protocol.register_frame(1012))) == bytes([0x10, 1, 0xFF])
    assert dev.bus_reads == [] and dev.wakes == 0                              # R1012 never reaches the bus
    assert _raw(dev, [0x01, 0x01, 0x00, 0x11, 0x42]) == bytes([0x11, 4, RS_BAD_REQUEST, 0, 0, 0])
    assert dev.writes == 0


class BusyAtConnect(FakeSerial):
    """A board busy when the port opens (its boot read of the pack, ~seconds): the frames the PC
    sends meanwhile wait in its input FIFO. Once free, the device services ONE frame per loop()
    pass (serviceBridge), so its replies trickle out while the PC has moved on: modelled as the
    next queued frame serviced once the previous reply has been read. ``reset_input_buffer`` drops
    only replies already sent."""

    def __init__(self, device, busy_writes):
        super().__init__(device)
        self.busy_writes = busy_writes
        self.fifo: list = []

    def write(self, data):
        self.writes.append((bytes(data), self.timeout))
        self.fifo.append(bytes(data))
        return len(data)

    def read(self, n):
        if len(self.writes) > self.busy_writes and self.fifo and not self.device.tx:
            self.device.feed(self.fifo.pop(0))
        return super().read(n)


def test_first_connect_to_a_busy_board_still_routes_to_hikoki(monkeypatch):
    """PR-1 (#94): on the first real connect the board is still reading the pack it booted with, so
    the version frames of the Connect screen's retries queue up and are answered late. A stale 0x01
    reply then met the 0x02 contract probe, which took the echo mismatch for a legacy firmware and
    routed a HiKOKI board to the Makita gamme."""
    import packscope.bridge as bridgemod
    monkeypatch.setattr(bridgemod.time, "sleep", lambda s: None)
    ser = BusyAtConnect(MockBslDevice(PACKS["pack2"]), busy_writes=2)
    monkeypatch.setattr(serial, "Serial", lambda: ser)
    bridge = SerialBridge("COM-MOCK")
    ver = None
    for _ in range(6):                       # the Connect screen's handshake loop
        try:
            ver = contractmod.read_version(bridge)
            contract = contractmod.read_contract(bridge)
            break
        except BridgeError:
            continue
    assert ver == (1, 0, 0)
    assert contract == (contractmod.EXPECTED_PROTOCOL, contractmod.GAMME_MV, 10)
    assert registry.for_contract(contract).key == "HIKOKI-MV"
    gamme = registry.for_contract(contract)
    assert gamme.read(bridge).valid          # and the first read is not fed a stale reply


def test_the_serial_bridge_reports_a_mute_device_as_a_bridge_error(monkeypatch):
    class Dead(FakeSerial):
        def write(self, data):
            self.writes.append((bytes(data), self.timeout))
            return len(data)
    ser = Dead(MockBslDevice(PACKS["pack2"]))
    monkeypatch.setattr(serial, "Serial", lambda: ser)
    bridge = SerialBridge("COM-MOCK")
    with pytest.raises(BridgeError):
        contractmod.read_version(bridge)
    assert contractmod.read_contract(bridge) == (None, None, None)


# ------------------------------------------------------------------ fixture pinned to v1.0.0
FW_DIR = os.environ.get("FW_DIR", os.path.join(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))), "PocketOBI-BSL"))


@pytest.mark.skipif(not os.path.isdir(os.path.join(FW_DIR, ".git")),
                    reason="no PocketOBI-BSL checkout next to PackScope")
def test_the_fixture_is_the_firmware_packs_json_at_the_tag():
    try:
        fw = subprocess.run(["git", "-C", FW_DIR, "show", f"{FIRMWARE_TAG}:tools/hostsim/packs.json"],
                            capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip(f"tag {FIRMWARE_TAG} not in {FW_DIR}")
    with open(FIXTURE, "rb") as fh:
        assert json.loads(fh.read()) == json.loads(fw)


# --------------------------------------------------------------- the pack swapped before the reset
def test_a_lockable_pack_swapped_in_before_the_reset_is_not_written(rig):
    """The button was offered for one pack; another one that the device WOULD reset is attached when it
    is pressed. The Desk checks the identity first and sends nothing."""
    dev, ser, bridge, gamme, *_ = rig("pack3")
    b = gamme.read(bridge)
    assert gamme.bridge_repair_offer(bridge, b).ready
    dev.attach(PACKS["pack6"])
    out = gamme.bridge_repair_run(bridge, b)
    assert dev.armed_requests == 0 and dev.writes == 0
    assert out.text == i18n.t("S_TOAST_PACK_CHANGED") and out.reread


def test_the_reset_is_for_the_pack_the_repair_screen_shows(rig):
    """Another pack read on the Live screen meanwhile does not become the pack the offer was for."""
    dev, ser, bridge, gamme, *_ = rig("pack3")
    shown = gamme.read(bridge)
    dev.attach(PACKS["pack6"])
    gamme.read(bridge)
    gamme.bridge_repair_run(bridge, shown)
    assert dev.armed_requests == 0
    dev.attach(PACKS["pack3"])
    assert gamme.bridge_repair_run(bridge, shown).kind == "green" and dev.writes == 1


def test_a_pack_that_no_longer_answers_is_not_reset(rig):
    dev, ser, bridge, gamme, *_ = rig("pack3")
    b = gamme.read(bridge)
    dev.attach(None)
    out = gamme.bridge_repair_run(bridge, b)
    assert dev.armed_requests == 0 and out.text == i18n.t("HK_RST_NO_PACK")
