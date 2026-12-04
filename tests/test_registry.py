"""Gamme registry + declarative views, across every installed gamme and language."""

import dataclasses
import os
import re
import sys
from datetime import date

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest

from packscope import csvexport, db, healthcard, i18n
from packscope.core import registry
from packscope.core.gamme import Gamme, ViewContext
from packscope.core.verdict import Verdict
from packscope.core.view import (Advice, CellGroups, Findings, Hero, KeyValues, MetricGrid,
                                 Page, ReadingView, Table)

KEY_LIKE = re.compile(r"^(HK|DESK|S)_[A-Z0-9_]+$")


def _strings(obj):
    """Every string found anywhere inside a view (dataclasses, lists, tuples)."""
    if isinstance(obj, str):
        yield obj
    elif dataclasses.is_dataclass(obj):
        for f in dataclasses.fields(obj):
            yield from _strings(getattr(obj, f.name))
    elif isinstance(obj, (list, tuple)):
        for x in obj:
            yield from _strings(x)


def _all_demos():
    out = []
    for g in registry.all_gammes():
        for name, factory in g.demo_packs().items():
            out.append((g, name, factory))
    return out


def test_builtin_gammes_registered_by_contract_id():
    assert registry.by_id(1).key == "LXT"
    assert registry.by_id(4).key == "HIKOKI-MV"
    assert registry.by_key("HIKOKI-MV") is registry.by_id(4)
    assert registry.by_id(99) is None and registry.by_id(None) is None


def test_ids_and_keys_are_unique():
    gs = registry.all_gammes()
    assert len({g.gamme_id for g in gs}) == len(gs)
    assert len({g.key for g in gs}) == len(gs)


def test_duplicate_registration_refused():
    with pytest.raises(ValueError):
        registry.register(registry.by_id(1))


def test_each_gamme_implements_the_interface():
    for g in registry.all_gammes():
        assert isinstance(g, Gamme)
        assert g.display_name and g.tab_label and g.demo_packs()


@pytest.mark.parametrize("lang", ["en", "fr", "de", "es"])
def test_every_demo_view_is_fully_translated(lang):
    i18n.set_language(lang)
    try:
        for g, name, factory in _all_demos():
            r = g.read(factory())
            assert g.is_valid(r), name
            view = g.describe(r, ViewContext(today=date(2026, 10, 1)))
            assert isinstance(view, ReadingView) and view.pages, name
            leaked = [s for s in _strings(view) if KEY_LIKE.match(s)]
            assert not leaked, (lang, name, leaked)
            assert view.verdict_label and view.reason, name
    finally:
        i18n.set_language("en")


def test_view_blocks_are_catalogue_types():
    allowed = (Hero, MetricGrid, CellGroups, Findings, Table, KeyValues, Advice)
    for g, name, factory in _all_demos():
        view = g.describe(g.read(factory()), ViewContext())
        for page in view.pages:
            assert isinstance(page, Page)
            for b in page.blocks + page.side:
                assert isinstance(b, allowed), (name, type(b))


def test_verdict_of_view_matches_gamme_verdict():
    for g, name, factory in _all_demos():
        r = g.read(factory())
        assert g.describe(r, ViewContext()).verdict == g.verdict(r), name


def test_hikoki_dead_cell_view_shows_two_banks():
    g = registry.by_id(4)
    view = g.describe(g.read(g.demo_packs()["Dead cell (BSL36A18)"]()), ViewContext())
    assert view.verdict == Verdict.REAL_FAULT
    groups = [b for b in view.pages[0].side if isinstance(b, CellGroups)][0].groups
    assert [x.title for x in groups] == ["Bank L", "Bank H"]
    assert groups[0].cells[4].volts is None and groups[0].cells[4].note == "DEAD"
    assert groups[1].total_only == "13.94 V" or groups[1].total_only.endswith(" V")
    assert not groups[1].cells                  # bank H is a total only


def test_storage_round_trip_for_every_gamme():
    conn = db.connect_memory()
    for g, name, factory in _all_demos():
        r = g.read(factory())
        rid = db.insert_reading(conn, g, r, fw_version="t")
        row = db.get_reading(conn, rid)
        assert row["gamme"] == g.key
        assert row["verdict"] == g.verdict(r).value
        assert row["serial_no"] and row["raw_frame_hex"]
    assert {r["gamme"] for r in conn.execute("SELECT gamme FROM readings")} == \
        {g.key for g in registry.all_gammes()}


def test_invalid_reading_refused_by_any_gamme():
    conn = db.connect_memory()
    g = registry.by_id(4)
    bad = g.read(registry.by_id(4).demo_packs()["Dead cell (BSL36A18)"]())
    bad.valid = False
    with pytest.raises(ValueError):
        db.insert_reading(conn, g, bad)


def test_history_filters_by_gamme_key():
    conn = db.connect_memory()
    for g, name, factory in _all_demos():
        db.insert_reading(conn, g, g.read(factory()))
    hk = db.list_batteries(conn, family="HIKOKI-MV")
    assert hk and all(r["gamme"] == "HIKOKI-MV" for r in hk)
    assert len(db.list_batteries(conn, family="ALL")) >= len(hk)


def test_healthcard_and_csv_handle_a_hikoki_row(tmp_path):
    conn = db.connect_memory()
    g = registry.by_id(4)
    db.insert_reading(conn, g, g.read(g.demo_packs()["Dead cell (BSL36A18)"]()))
    serial = conn.execute("SELECT serial_no FROM readings").fetchone()[0]
    html = healthcard.build_html(conn, serial, generated_at="2026-10-01T10:00")
    assert "BSL36A18" in html and "HARDWARE FIX" in html
    assert csvexport.export_csv(conn, tmp_path / "x.csv") == 1


def test_makita_and_hikoki_share_the_same_verdict_enum_values():
    for g in registry.all_gammes():
        for _n, factory in g.demo_packs().items():
            assert isinstance(g.verdict(g.read(factory())), Verdict)


def test_demo_history_seeds_every_gamme_including_bsl():
    conn = db.connect_memory()
    created = {g.key: g.seed_demo_history(conn) for g in registry.all_gammes()}
    assert created["LXT"] == 5 and created["HIKOKI-MV"] == 4
    # idempotent per gamme, and one gamme never blocks the other
    assert all(g.seed_demo_history(conn) == 0 for g in registry.all_gammes())
    bsl = db.list_batteries(conn, family="HIKOKI-MV")
    assert len(bsl) == 4 and all(r["model"] == "BSL36A18" for r in bsl)
    every = {r[0] for r in conn.execute("SELECT verdict FROM readings WHERE gamme = 'HIKOKI-MV'")}
    assert every >= {"HEALTHY", "REPAIRABLE", "SUSPECT", "REAL_FAULT"}   # all four tiers shown
    watch = [r for r in bsl if r["alias"] == "BSL pack under watch"][0]
    series = [v for _d, v in db.verdict_series(conn, watch["serial_no"])]
    assert series == ["HEALTHY", "HEALTHY", "SUSPECT", "REAL_FAULT"]
    assert db.get_repair_sessions(conn, [r for r in bsl if r["owner"] == "Client Dubois"][0]["serial_no"])
    db.clear_demo(conn)
    assert not db.list_batteries(conn)
