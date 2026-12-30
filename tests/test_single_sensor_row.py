"""A pack read through the single-sensor path (the F0513 generation, or a standard pack whose D7 read
is silent) has no board temperature: the stored row must say so, not carry the decoder's sentinel."""

from packscope import csvexport, db as dbmod, healthcard
from packscope.bridge import FakeBridge
from packscope.core import registry
from packscope.gammes.makita import demo, protocol
from packscope.ui.history import _metric_series


def _f0513():
    b = FakeBridge()
    b.add(protocol.F0513_MODEL_CMD, bytes([0x18, 0x30]))
    for c in protocol.F0513_VCELL_CMDS:
        b.add(c, (4050).to_bytes(2, "little"))
    b.add(protocol.F0513_TEMP_CMD, (2980).to_bytes(2, "little"))
    return b


def test_no_board_sensor_is_stored_as_unknown(tmp_path):
    g = registry.by_id(1)
    r = g.read(_f0513())
    assert r.valid and not r.board_temp_valid
    conn = dbmod.connect_memory()
    row = dbmod.get_reading(conn, dbmod.insert_reading(conn, g, r))
    assert row["temp2_c"] is None
    temp = [v for v in g.row_metrics(row).values() if "°" in v]
    assert temp and "/" not in temp[0]                 # the one sensor it has is still shown
    assert "/ -1" not in healthcard.build_html(conn, row["serial_no"])
    assert _metric_series([row], "Temp spread")[0] == [0.0]
    out = tmp_path / "x.csv"
    csvexport.export_csv(conn, out)
    assert "-1.0" not in out.read_text(encoding="utf-8-sig")


def test_two_sensors_are_still_stored():
    g = registry.by_id(1)
    r = g.read(demo.healthy())
    assert g.to_row(r)["temp2_c"] == r.temp_mosfet
