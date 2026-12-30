"""The seventh lock byte comes from R1016, which some packs do not have: unread, it shows as `--` (as on
the device), not as a clear 00."""

from bsl_device import load_packs
from packscope import db as dbmod
from packscope.core import registry
from packscope.core.gamme import ViewContext
from packscope.gammes.hikoki import decode
from packscope.i18n import t


def _pack(with_1016):
    p = next(p for p in load_packs().values()
             if p["expect"]["valid"] and p["regs"].get("1016"))
    regs = {int(k): v for k, v in p["regs"].items() if with_1016 or k != "1016"}
    return decode.decode_all(regs.get)


def _identity_line(g, b):
    page = next(p for p in g.describe(b, ViewContext()).pages if p.key == "identity")
    return dict(page.blocks[0].items)[t("HK_LOCK_BYTES")]


def test_an_unread_seventh_byte_is_dashes_on_screen_and_in_a_stored_row():
    g = registry.by_id(4)
    for with_1016 in (True, False):
        b = _pack(with_1016)
        assert b.valid
        want = " ".join("%02X" % x for x in b.lock_flags[:6]) + (
            " %02X" % b.lock_flags[6] if with_1016 else " --")
        assert _identity_line(g, b) == want
        conn = dbmod.connect_memory()
        row = dbmod.get_reading(conn, dbmod.insert_reading(conn, g, b))
        assert any(line.startswith(f"Lock bytes   {want} ") for line in g.detail_lines(row))


def test_a_row_without_its_raw_registers_keeps_the_stored_bytes():
    g = registry.by_id(4)
    row = dict(g.to_row(_pack(True)), raw_frame_hex=None)
    assert "--" not in g.detail_lines(row)[2]
