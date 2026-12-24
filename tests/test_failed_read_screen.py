"""The Live read and Repair screens after a read that gave no reading: nothing of the pack read before
stays on screen, can be saved again, or can be reset. No Tk: the frames' own methods run on stubs."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from bsl_device import load_packs
from packscope import i18n
from packscope.bridge import BridgeError, FakeBridge
from packscope.core import registry
from packscope.gammes.hikoki import protocol as hk
from packscope.gammes.makita import demo, protocol
from packscope.i18n import t
from packscope.ui.advisor import AdvisorFrame
from packscope.ui.liveread import LiveReadFrame
from packscope.ui.repair import RepairFrame

WIDGETS = ("read_btn", "status", "tabs_row", "tabs", "pageview", "banner", "save_btn",
           "rst_row", "rst_btn", "rst_hint", "rst_result", "stepper")


def _run(fn, done, err=None):
    try:
        res = fn()
    except Exception as exc:  # noqa: BLE001 - as App.run_async
        err(exc)
        return
    done(res)


def _frame(cls, gamme, bridge):
    f = cls.__new__(cls)
    f.app = SimpleNamespace(gamme=gamme, bridge=bridge, run_async=_run, fw_version="1.0", conn=None,
                            settings=SimpleNamespace(temp_unit="C"))
    for w in WIDGETS:
        setattr(f, w, MagicMock())
    f.reading = f.view = f._offer = None
    f._pages = []
    return f


def _said(f):
    return f.status.configure.call_args.kwargs["text"]


def _state(widget):
    return [c.kwargs["state"] for c in widget.configure.call_args_list if "state" in c.kwargs][-1]


def _bsl(regs):
    b = FakeBridge()
    for r, fields in regs.items():
        b.add(hk.register_frame(int(r)), hk.encode_register_response(fields))
    b.add(hk.reset_query_frame(), bytes([hk.ResetStatus.READY, 0, 0, 0]))
    for r in (1001, 1003, 1004, 1009, 1010, 1016):
        if str(r) not in regs:
            b.add(hk.register_frame(r), b"\xff")
    return b


class _Dead(FakeBridge):
    def transaction(self, frame, retries=0, timeout=None):
        raise BridgeError("timeout: expected 1 bytes, got 0 ()")


NO_PACK = {"mute": FakeBridge, "link lost": _Dead}


@pytest.fixture(autouse=True)
def _english():
    prev = i18n.current()
    i18n.set_language("en")
    yield
    i18n.set_language(prev)


@pytest.mark.parametrize("after", list(NO_PACK))
def test_live_read_drops_the_previous_pack_when_the_next_read_fails(after):
    f = _frame(LiveReadFrame, registry.by_id(1), demo.healthy())
    f._read()
    assert f.reading is not None and _state(f.save_btn) == "normal"
    f.pageview.reset_mock()
    f.app.bridge = NO_PACK[after]()
    f._read()
    assert f.reading is None and f.view is None and f._pages == []
    f.pageview.clear.assert_called()
    f.banner.clear.assert_called()
    assert _state(f.save_btn) == "disabled"


@pytest.mark.parametrize("after", list(NO_PACK))
def test_repair_screen_drops_the_reset_offer_when_the_next_read_fails(after):
    pack = next(p for p in load_packs().values()
                if p["expect"]["valid"] and p["expect"]["reset"] == "LIKELY")
    f = _frame(AdvisorFrame, registry.by_id(4), _bsl(pack["regs"]))
    f._read()
    assert f._offer is not None and f._offer.ready
    f.app.bridge = NO_PACK[after]()
    if after == "mute":
        f.app.bridge = _bsl({})
    f._read()
    assert f.reading is None and f._offer is None
    assert _state(f.rst_btn) == "disabled"
    f.rst_row.grid_remove.assert_not_called()          # the outcome of a reset just run stays readable


# ------------------------------------------------------- answered, but not whole
def _partial_makita():
    b = demo.healthy()
    b.add(protocol.READ_DATA_CMD, b"\xff" * 29)        # frame answers, no live data
    return b


def test_a_pack_that_answered_in_part_is_not_reported_absent():
    want = t("DESK_READ_FAIL", t("S_RETRY_REINSERT"))
    pack = next(p for p in load_packs().values() if p["expect"]["valid"])
    partial = {k: v for k, v in pack["regs"].items() if k != "1004"}
    for cls, gid, bridge in ((LiveReadFrame, 1, _partial_makita()), (RepairFrame, 1, _partial_makita()),
                             (LiveReadFrame, 4, _bsl(partial)), (AdvisorFrame, 4, _bsl(partial))):
        f = _frame(cls, registry.by_id(gid), bridge)
        (f._do_read if cls is RepairFrame else f._read)()
        assert _said(f) == want, (cls, gid)


def test_no_pack_is_still_no_pack():
    zero = FakeBridge()
    zero.add(protocol.READ_MSG_CMD, bytes(40))         # the data line held low is not a pack
    zero.add(protocol.READ_DATA_CMD, bytes(29))
    for cls, gid, bridge in ((LiveReadFrame, 1, FakeBridge()), (RepairFrame, 1, FakeBridge()),
                             (LiveReadFrame, 1, zero), (LiveReadFrame, 4, _bsl({}))):
        f = _frame(cls, registry.by_id(gid), bridge)
        (f._do_read if cls is RepairFrame else f._read)()
        assert _said(f) == t("DESK_NO_PACK_DETECTED"), (cls, gid)
