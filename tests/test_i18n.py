"""i18n runtime layer: catalogs load, key parity, resolution + fallback."""

from __future__ import annotations

import json
from pathlib import Path

from packscope import i18n

_LOCALES = Path(i18n.__file__).resolve().parent / "locales"


def _cat(lang: str) -> dict:
    return json.loads((_LOCALES / f"{lang}.json").read_text(encoding="utf-8"))


def test_all_catalogs_present_and_same_keys():
    keysets = {lang: set(_cat(lang)) for lang in i18n.LANGS}
    en = keysets["en"]
    assert len(en) >= 90                       # ~126 keys parsed from STRTAB
    for lang, ks in keysets.items():
        assert ks == en, f"{lang} key set differs from en: {en ^ ks}"


def test_translation_and_accents():
    i18n.set_language("fr")
    assert i18n.t("S_REPAIR") == "Réparer"
    assert i18n.t("S_CONDITION") == "État"
    i18n.set_language("de")
    assert i18n.t("S_CAPACITY") == "Kapazität"
    i18n.set_language("es")
    assert i18n.t("S_BATTERY") == "Batería"


def test_english_default_and_key_fallback():
    i18n.set_language("en")
    assert i18n.t("S_BATTERY") == "Battery"
    # Unknown key -> returned verbatim (visible, never blank).
    assert i18n.t("S_DOES_NOT_EXIST_XYZ") == "S_DOES_NOT_EXIST_XYZ"


def test_missing_key_falls_back_to_english(monkeypatch):
    i18n._load()
    # Remove a key from the FR catalog in-memory -> should fall back to EN.
    i18n.set_language("fr")
    saved = dict(i18n._catalogs["fr"])
    try:
        i18n._catalogs["fr"].pop("S_BATTERY", None)
        assert i18n.t("S_BATTERY") == "Battery"   # EN fallback
    finally:
        i18n._catalogs["fr"] = saved


def test_printf_args():
    i18n.set_language("en")
    assert i18n.t("S_ACT_SENSE", 3) == "Resolder sense wire on group 3"
    # Format mismatch degrades to the raw string, never raises.
    i18n.set_language("fr")
    assert "%d" not in i18n.t("S_ACT_SENSE", 2)


def test_unknown_language_falls_back_to_default():
    i18n.set_language("jp")           # parked / unsupported
    assert i18n.current() == "en"
    assert i18n.t("S_BATTERY") == "Battery"


def test_desk_only_keys_present_and_translated():
    # DESK_* keys are hand-authored (not from STRTAB) and merged into every catalog.
    i18n.set_language("fr")
    assert i18n.t("DESK_READ_PACK") == "Lire le pack"
    i18n.set_language("en")
    assert i18n.t("DESK_READ_PACK") == "Read pack"


def test_diagnose_translates_but_db_detail_stays_english():
    from packscope.gammes.makita.models import Reading
    from packscope.gammes.makita import verdict as V
    # Pinned-thermistor reading -> THERMISTOR finding (see test_verdict ground truth).
    r = Reading(valid=True)
    r.cell = [3.13] * 5
    r.cell_diff = 0.0
    r.pack_voltage = sum(r.cell)
    r.temp_cell, r.temp_mosfet = -30.15, 35.35
    r.msg = b""

    i18n.set_language("fr")
    d = V.diagnose(r)
    assert "thermistance" in d["cause"].lower()      # translated to FR
    # DB detail is forced to English regardless of the active UI language...
    detail = V.verdict_detail_text(r)
    assert "thermistor" in detail.lower()
    # ...and the UI language is restored afterwards.
    assert i18n.current() == "fr"
    i18n.set_language("en")


def test_verdict_key_matches_english_label():
    # The UI translates the verdict word via i18n.t(verdict_key(v)); in English it
    # must equal verdict_label(v) exactly (no wording gap with the firmware).
    from packscope.gammes.makita.models import Verdict
    from packscope.gammes.makita.verdict import verdict_key, verdict_label
    i18n.set_language("en")
    for v in Verdict:
        assert i18n.t(verdict_key(v)) == verdict_label(v)


def test_asia_catalogs_take_the_firmware_wording():
    # S_* keys come verbatim from the firmware's native-reviewed columns (D70/D72, #35).
    fw = Path(i18n.__file__).resolve().parents[2] / "PocketOBI" / "strings_ja.h"
    i18n.set_language("ja")
    assert i18n.t("S_BATTERY") == "バッテリー"
    if fw.exists():
        assert '"バッテリー"' in fw.read_text(encoding="utf-8")
    i18n.set_language("zh_tw")
    assert i18n.current() == "zh_tw"
    i18n.set_language("en")


def test_vietnamese_has_its_diacritics_back():
    # The firmware's VI is ASCII (device font); the Desk restores the accents.
    i18n.set_language("vi")
    assert i18n.t("S_LANGUAGE") == "Ngôn ngữ"
    i18n.set_language("en")


def test_polish_shares_the_device_words():
    # S_* from the firmware's Polish column (PocketOBI 2.8.0, #39); the Desk text says "Most PC"
    # like the device menu, and the probe names read in Polish (#2).
    i18n.set_language("pl")
    assert i18n.t("S_PC_BRIDGE") == "Most PC"
    assert "Most PC" in i18n.t("DESK_CONN_TIP")
    assert i18n.t("DESK_DIAG_THERM_OBS_ONE", name="sonda ogniw", val=150.0,
                  other_name="sonda płytki", other_v=21.0).startswith("sonda ogniw: 150 °C")
    i18n.set_language("en")


def test_russian_shares_the_device_words():
    # S_* from the firmware's Russian column (PocketOBI 2.9.0, PocketOBI #37); the Desk text names
    # the device menus as the device does ("Сервис › Мост с ПК").
    i18n.set_language("ru")
    assert i18n.t("S_PC_BRIDGE") == "Мост с ПК"
    assert "Сервис › Мост с ПК" in i18n.t("DESK_CONN_TIP")
    i18n.set_language("en")


def test_bulgarian_shares_the_device_words():
    # S_* from the firmware's Bulgarian column (PocketOBI 2.10.0, PocketOBI #46); the Desk text names
    # the device menus as the device does ("Инструменти › Връзка с PC").
    i18n.set_language("bg")
    assert i18n.t("S_PC_BRIDGE") == "Връзка с PC"
    assert "Инструменти › Връзка с PC" in i18n.t("DESK_CONN_TIP")
    assert i18n.t("S_BRIDGE_BOOT") in i18n.t("DESK_CONN_TIP")
    i18n.set_language("en")


def test_bulgarian_desk_text_is_complete():
    # Every Desk-only key has its own Bulgarian entry; none silently falls back to English.
    import sys
    sys.path.insert(0, str(Path(i18n.__file__).resolve().parents[1] / "tools"))
    from desk_strings_bg import BG
    assert {k for k in _cat("en") if not k.startswith("S_")} <= set(BG) <= set(_cat("en"))


def test_placeholders_match_english_in_every_language():
    import re
    ph = re.compile(r"%[-0-9.]*[dsfX]|\{[a-z_]+(?::[^}]*)?\}")
    en = _cat("en")
    for lang in i18n.LANGS:
        cat = _cat(lang)
        for k, v in en.items():
            assert sorted(ph.findall(cat[k])) == sorted(ph.findall(v)), f"{lang} {k}"
