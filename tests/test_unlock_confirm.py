"""Makita unlock: only a re-read of the SAME pack, with its data frame, confirms the write."""

from types import SimpleNamespace

from packscope import i18n
from packscope.gammes.makita import decode, demo, protocol
from packscope.gammes.makita.models import Reading
from packscope.ui.repair import RepairFrame, unlock_outcome


class _AfterStore:
    """The false-lock pack until the unlock's last frame, then whatever ``swap`` makes of the bus."""

    def __init__(self, swap):
        self.fb, self.swap = demo.false_lock(), swap

    def transaction(self, frame, retries=0, timeout=None):
        out = self.fb.transaction(frame, retries, timeout)
        if self.swap and protocol.RESET_ERROR_CMD in self.fb.sent \
                and bytes(frame) == protocol.TESTMODE_EXIT_CMD:
            swap, self.swap = self.swap, None
            swap(self.fb)
        return out


def _unlock_then(swap):
    b = _AfterStore(swap)
    before = protocol.read_all(b, extended=False)
    after = protocol.unlock(b, before)
    assert protocol.STORE_CMD in b.fb.sent and b.swap is None      # it was written
    return unlock_outcome(after)


def _cleared(fb, rom=None):
    r = protocol.read_all(fb, extended=False)
    fb.add(protocol.READ_MSG_CMD, (rom or r.rom_id) + decode.build_repaired_frame(r.msg))


def test_the_same_pack_read_unlocked_after_the_write_is_a_success():
    assert _unlock_then(_cleared) == ("DESK_RPR_RES_HEALTHY", True)


def test_a_missed_frame_on_the_re_read_does_not_confirm_the_unlock():
    """The data frame is missed and the older generation's id command answers: that path carries no
    lock state (every pack reads "not locked" there), so it confirms nothing."""
    def swap(fb):
        fb.add(protocol.READ_MSG_CMD, b"\xff" * 40)
        fb.add(protocol.F0513_MODEL_CMD, bytes([0x18, 0x30]))
        for c in protocol.F0513_VCELL_CMDS:
            fb.add(c, (3800).to_bytes(2, "little"))
        fb.add(protocol.F0513_TEMP_CMD, (2985).to_bytes(2, "little"))
    assert _unlock_then(swap) == ("S_W_NOT_REREAD", None)


def test_another_pack_on_the_re_read_does_not_confirm_the_unlock():
    assert _unlock_then(lambda fb: _cleared(fb, bytes.fromhex("1807050214BC4E37"))) == (
        "S_W_NOT_REREAD", None)


def test_an_all_zero_frame_on_the_re_read_does_not_confirm_the_unlock():
    """DATA low for the length of the frame: 32 x 00 has matching sums and no lock nibble."""
    def swap(fb):
        rom = protocol.read_all(fb, extended=False).rom_id
        fb.add(protocol.READ_MSG_CMD, bytes(rom) + bytes(32))
    assert _unlock_then(swap) == ("S_W_NOT_REREAD", None)


def test_leaving_the_screen_during_the_unlock_does_not_break_the_wizard():
    """Coming back to the Repair screen restarts the wizard (on_show). An unlock still running then
    reports in the status line; it must not open the confirm step of a wizard that has no pack."""
    said, rendered, jobs = [], [], []
    widget = SimpleNamespace(configure=lambda **k: said.append(k.get("text")))
    f = RepairFrame.__new__(RepairFrame)
    f.app = SimpleNamespace(bridge=object(), run_async=lambda fn, done, err: jobs.append(done))
    f.status = f.unlock_btn = widget
    f._render = lambda: rendered.append(f.step)
    f.before = f.after = protocol.read_all(demo.false_lock())
    f.step = 3
    f._do_unlock()
    f._reset()                                                     # the user left and came back
    jobs[0](protocol.read_all(demo.healthy()))
    assert f.step == 1 and rendered == [1]
    assert said[-1]                                                # the outcome is still said


def test_a_failed_re_read_is_not_summarised_as_unlocked():
    prev = i18n.current()
    i18n.set_language("en")
    try:
        text = RepairFrame._summary(None, Reading())
    finally:
        i18n.set_language(prev)
    assert "unlocked" not in text.lower() and text == "NOT RE-READ"
