"""HiKOKI MultiVolt (BSL) gamme — gamme id 4, read through PocketOBI-BSL's register bridge.

A 1:1 mirror of the PocketOBI-BSL firmware's decode / verdict / error-family logic, fed by the
bridge's register pass-through (opcode 0x10). The firmware is the single source of truth;
when a threshold, a family range or a rule changes there, change it here in lockstep.

The Desk never writes to a HiKOKI pack itself. It can ask the device to run its own lockout reset
(bridge opcode 0x11, D32), with the same gates as the device's Repair flow (``ui_nav.cpp``).
"""

from __future__ import annotations

import dataclasses
import json
from typing import Any, Dict, List

from ... import i18n
from ...bridge import BridgeClient, BridgeError, exclusive
from ...core.gamme import Gamme, RepairOffer, RepairOutcome, ViewContext
from ...core.verdict import Verdict, verdict_kind
from ...core.view import (Advice, CellBar, CellGroup, CellGroups, Finding, Findings, Hero,
                          KeyValues, Metric, MetricGrid, Page, ReadingView, Table)
from ...units import fmt_temp, pack_age_years
from . import demo, demo_history, errclass, protocol
from .protocol import ResetStatus
from .model import (CELL_V_CRIT, CELL_V_DEAD, CELL_V_MIN, DIFF_BAD, DIFF_WARN, MVBatteryData,
                    ResetConfidence, f32)
from .toolcat import tool_category
from .verdict import (compute_verdict, lock_or, mv_any_lock, mv_bit_characterised,
                      mv_lock_bit_class, mv_lock_bit_ref, mv_lock_bits, mv_lock_class_code,
                      mv_relock_hidden_bank, mv_trip_class, LockClass,
                      reset_confidence, reset_non_resettable_warning, reset_offered, verdict_action,
                      verdict_reason, _bank_to_bank_bad)

t = i18n.t

_VERDICT_LABEL_KEY = {
    Verdict.HEALTHY: "S_HEALTHY",
    Verdict.REPAIRABLE: "S_UNLOCK",
    Verdict.SUSPECT: "HK_CHECK",
    Verdict.REAL_FAULT: "S_HARDWARE_FIX",
    Verdict.UNKNOWN: "S_NO_PACK",
    # Tiers this gamme no longer produces (the firmware has four): kept only so rows stored by an
    # earlier Desk build still show their word in History.
    Verdict.NEEDS_CHARGE: "HK_NEEDS_CHARGE",
    Verdict.IMBALANCE: "HK_IMBALANCE",
    Verdict.DEAD: "HK_DEAD_V",
}
_RESET_PILL = {
    ResetConfidence.LIKELY: ("HK_RESET_LIKELY", "green"),
    ResetConfidence.NONE: ("HK_RESET_NA", "muted"),
    ResetConfidence.FUTILE: ("HK_RESET_FUTILE", "amber"),
    ResetConfidence.POSSIBLE: ("HK_RESET_POSSIBLE", "amber"),
}
_CLASS_KIND = {errclass.Cls.FAULT: "red", errclass.Cls.SUSPECT: "orange",
               errclass.Cls.INFO: "muted"}


def _sev(kind: str) -> str:
    """Severity chip text for a finding colour (red = critical, orange/amber = warning)."""
    return {"red": t("HK_SEV_CRITICAL"), "orange": t("HK_SEV_WARNING"),
            "amber": t("HK_SEV_WARNING")}.get(kind, "")


def _hm(seconds: int) -> str:
    return f"{seconds // 3600}:{(seconds % 3600) // 60:02d}"


def _mfg_date(b: MVBatteryData):
    y, m, d = 2000 + b.mfg_y, b.mfg_m, b.mfg_d
    return f"{y:04d}-{m:02d}-{d:02d}" if (2005 <= y <= 2099 and 1 <= m <= 12 and 1 <= d <= 31) else None


def _cell_kind(b: MVBatteryData, v: float) -> str:
    """Bar colour — the firmware's cellColor() policy."""
    if v < CELL_V_DEAD:
        return "red"
    if v < CELL_V_CRIT:
        return "orange"
    if b.cell_spread_l > f32(DIFF_BAD) and v <= CELL_V_DEAD + 0.01:
        return "red"
    if b.cell_spread_l > f32(DIFF_WARN):
        return "amber"
    return "green"


def _lock_hex(fl, read_1016: bool = True) -> str:
    """The seven lock bytes, register order: R1004[17..22] then R1016[69], ``--`` when R1016 was not
    read (as the device: an unread byte is not a clear one)."""
    out = [f"{x & 0xFF:02X}" for x in list(fl)[:7]]
    if not read_1016:
        out[6:] = ["--"]
    return " ".join(out)


def _row_read_1016(rd) -> bool:
    """Whether a stored row read R1016; a row that kept no registers is not doubted."""
    try:
        raw = json.loads(rd["raw_frame_hex"] or "{}")
    except (json.JSONDecodeError, TypeError):
        return True
    return not raw or "R1016" in raw


def _row_locked(rc: Dict[str, Any]) -> bool:
    """A stored row's lock state: the seven lock bytes, or R1004[20] alone on older rows."""
    fl = rc.get("lock_flags")
    if fl:
        return lock_or(fl) != 0
    return bool(rc.get("broken_mask"))



def _stored_line(st) -> str:
    """The R1016 fault snapshot, as the firmware Debug rows (not the live reading). Rows stored
    before 2026-11-23 carry 'temp_l_c' and no current or lock bytes."""
    if not st:
        return "-"
    temp = st.get("temp_c", st.get("temp_l_c"))
    line = (f"L {st['bank_l_mv'] / 1000:.2f} V  H {st['bank_h_mv'] / 1000:.2f} V  "
            f"{temp:.0f} C  cells L {st['cell_l_mv']}")
    if "current_raw" in st:
        line += f"  I {st['current_raw']}"
    return line


def _trip_hex(fl) -> str:
    """The six lock bytes of the R1016 fault snapshot (R1016[16..21], R1004[17..22] order)."""
    return " ".join(f"{x & 0xFF:02X}" for x in list(fl)[:6])

class HikokiMv(Gamme):
    gamme_id = 4
    key = "HIKOKI-MV"
    tab_label = "HiKOKI"
    display_name = "HiKOKI MultiVolt"
    capabilities = frozenset()               # advice only; the reset is device-side
    accent = ("#00A563", "#007749")          # HiKOKI green (dark, light)

    # ---- the pack ------------------------------------------------------------------
    # Rule 5 / F5: a lockout flag that survives a reset is a real fault. The device remembers the
    # pack (model id + serial) whose lockout survived a run, for the session, so a re-read keeps its
    # FAULT verdict (decode.cpp resetSurvivedFor, DECISIONS.md D71 amending D38 pt 3). The Desk
    # mirrors it: the pack read before a SURVIVED outcome is remembered until the app closes.
    _last_id: tuple | None = None
    _survived_id: tuple | None = None
    _last_reading: MVBatteryData | None = None

    def read(self, bridge: BridgeClient) -> MVBatteryData:
        b = protocol.read_all(bridge)
        if b is not None and b.valid:
            self._last_id = (b.model_id, b.serial)
            self._last_reading = b
            b.mask_survived_reset = self._last_id == self._survived_id
        return b

    def is_valid(self, reading: MVBatteryData) -> bool:
        return bool(reading and reading.valid)

    def pack_answered(self, reading: MVBatteryData) -> bool:
        return bool(reading and reading.raw)     # a register answered (the identity is asked first)

    def verdict(self, reading: MVBatteryData) -> Verdict:
        return compute_verdict(reading)

    def verdict_word(self, v: Verdict, model: str = "", charger_locked: bool = True) -> str:
        key = _VERDICT_LABEL_KEY.get(v)
        return t(key) if key else v.value.replace("_", " ")

    # ---- view ----------------------------------------------------------------------
    def _banks(self, b: MVBatteryData) -> CellGroups:
        sum_l = f32(sum(b.cell_l))
        sum_ok = abs(f32(sum_l - b.bank_l_v)) < f32(0.05)
        bars = []
        for i, v in enumerate(b.cell_l[:b.cell_count_l]):
            if v < CELL_V_DEAD:
                bars.append(CellBar(f"C{i + 1}", None, "red", note=t("HK_DEAD")))
            else:
                bars.append(CellBar(f"C{i + 1}", v, _cell_kind(b, v)))
        spread = b.cell_spread_l
        kind = ("red" if (not sum_ok or spread > f32(DIFF_BAD)) else
                "amber" if spread > f32(DIFF_WARN) else "green")
        summary = (f"Δ {spread:.2f} V  ·  L = {b.bank_l_v:.2f} V  "
                   f"{t('HK_SUM_OK') if sum_ok else t('HK_SUM_BAD')}")
        groups = [CellGroup(t("HK_BANK_L"), bars, summary=summary, summary_kind=kind)]
        groups.append(CellGroup(t("HK_BANK_H"), total_only=f"{b.bank_h_v:.2f} V",
                                total_note=t("HK_TOTAL_ONLY")))
        return CellGroups(groups, lo=CELL_V_MIN, hi=4.2)

    def _faults(self, b: MVBatteryData, v: Verdict) -> List[Any]:
        vk = verdict_kind(v)
        reason = t("HK_" + verdict_reason(b, v))
        action = t("HK_" + verdict_action(b, v))
        items: List[Finding] = []
        for i, c in enumerate(b.cell_l[:b.cell_count_l]):
            if c < CELL_V_DEAD:
                items.append(Finding("red", t("HK_FIND_DEAD"), t("HK_FIND_DEAD_OBS", i + 1, c),
                                     badge=_sev("red")))
        if b.cell_spread_l > f32(DIFF_BAD):
            items.append(Finding("red", t("HK_FIND_SPREAD"),
                                 t("HK_FIND_SPREAD_OBS", b.cell_spread_l), badge=_sev("red")))
        if _bank_to_bank_bad(b):
            items.append(Finding("red", t("HK_FIND_B2B"), t(
                "HK_FIND_B2B_OBS", b.bank_l_v / b.cell_count_l, b.bank_h_v / 5.0),
                                 badge=_sev("red")))
        if b.fuse_blown:
            items.append(Finding("red", t("HK_FIND_FUSE"), badge=_sev("red")))
        if not items:
            # No specific measured defect explains the verdict: lead with its own reason
            # (e.g. a possible false lockout, a recoverable over-discharge, a logged code).
            items.append(Finding(vk, reason))
        # Every live lock bit of the seven lock bytes, named by what it is about (as the device's
        # Faults page): a bench-characterised (model, bit) pair is the yellow REPAIRABLE candidate,
        # any other set bit is orange (never unlocked).
        for idx, bit in mv_lock_bits(b.lock_flags):
            known = mv_bit_characterised(b.model_id, idx, bit)
            kind = "amber" if known else "orange"
            ref = mv_lock_bit_ref(idx, bit)
            if known:
                ref += "  ·  " + t("HK_CTX_CLEARABLE")
            items.append(Finding(kind, t("HK_" + mv_lock_class_code(mv_lock_bit_class(idx, bit))),
                                 ref, badge=_sev(kind)))
        # The pack's own lock and the maker's per-model mask: context lines, never the verdict.
        if b.locked_fw:
            items.append(Finding("muted", t("HK_FLT_PACKLOCK")))
        if b.maker_known and b.maker_broken:
            items.append(Finding("muted", t("HK_FLT_MAKER"), b.model))
        # The first trip: the lock bytes of the R1016 fault snapshot (the first qualifying logged
        # event since the last reset), named by their most severe class. Shown even when the live
        # bytes have since cleared; history, never the verdict (as the device's Faults page).
        tc = mv_trip_class(b.model_id, b.trip_flags) if b.trip_valid else LockClass.NONE
        if tc != LockClass.NONE:
            items.append(Finding("muted", t("HK_" + mv_lock_class_code(tc)),
                                 "R1016[16..21]  ·  " + t("HK_FIRST_TRIP")))
        coded: List[Finding] = []
        for code, fam in zip(b.error_code, b.error_fam):
            f = errclass.Fam(fam)
            kind = _CLASS_KIND[errclass.error_class(f)]
            coded.append(Finding(kind, errclass.family_label(f),
                                 t("HK_CODE_LINE", code, errclass.family_label(f)),
                                 badge=_sev(kind)))
        errs = Findings(coded or [Finding("green", t("HK_FIND_NONE"))], title=t("HK_FIND_CODES"))
        if b.has_error_history:
            errs.items.append(Finding("muted", t("HK_FIND_HISTORY")))

        rc = reset_confidence(b, v)
        pill_key, pill_kind = _RESET_PILL[rc]
        note = t("HK_FUTILE_WARN") + " " if reset_non_resettable_warning(b) else ""
        advice = Advice(action, t(pill_key), pill_kind, note + t("HK_RESET_ON_DEVICE"))
        return [Findings(items), errs, advice]

    def describe(self, b: MVBatteryData, ctx: ViewContext) -> ReadingView:
        v = compute_verdict(b)
        label = self.verdict_word(v)
        reason = t("HK_" + verdict_reason(b, v))
        action = t("HK_" + verdict_action(b, v))
        unit = ctx.temp_unit

        prod = _mfg_date(b)
        sub: List[str] = []
        if prod:
            txt = f"{t('HK_PRODUCED')} {prod}"
            age = pack_age_years(prod, ctx.today) if ctx.today else None
            if age is not None:
                txt += f"  ({t('DESK_AGE_YEARS', age)})"
            sub.append(txt)
        hero = Hero(
            model=b.model or "—", serial=f"{t('S_SN')} {b.serial or '—'}", sublines=sub,
            big_value=f"{b.pack_v:.2f} V", big_caption=t("DESK_PACK_VOLTAGE"),
            big_note=self._soc_note(b),
            badge=label, badge_kind=verdict_kind(v))
        locked = mv_any_lock(b.lock_flags)
        lock = Metric(t("HK_LOCKOUT"),
                      t("HK_LOCKOUT_SET") if locked else t("HK_LOCKOUT_CLEAR"),
                      "amber" if locked else "green")
        fuse = Metric(t("HK_FUSE"), t("HK_FUSE_BLOWN") if b.fuse_blown else t("HK_FUSE_OK"),
                      "red" if b.fuse_blown else "green")
        metrics = MetricGrid([
            Metric(t("HK_CHARGES"), str(b.charge_count)),
            Metric(t("HK_TEMP"), fmt_temp(b.temp_c, unit)),
            lock, fuse,
            Metric(t("HK_ERR_CODES"), str(len(b.error_code)),
                   "text" if not b.error_code else "orange"),
        ], columns=3)
        summary = Page("summary", t("HK_PAGE_SUMMARY"), blocks=[hero, metrics],
                       side=[self._banks(b)])

        faults_blocks = self._faults(b, v)
        active = [f for f in faults_blocks[0].items if f.kind in ("red", "orange", "amber")]
        faults = Page("faults", t("HK_PAGE_FAULTS"), blocks=faults_blocks,
                      badge=str(len(active)) if active else "")

        rows = [(str(i + 1), tool_category(tid), str(tid), str(cnt))
                for i, (tid, cnt) in enumerate(zip(b.tool_id, b.tool_count))]
        usage = Page("usage", t("HK_PAGE_USAGE"), blocks=[
            MetricGrid([Metric(t("HK_CHARGES"), str(b.charge_count)),
                        Metric(t("HK_WAKE_TIME"), _hm(b.wake_time_s)),
                        Metric(t("HK_WORKTIME"),
                               _hm(b.work_time_36_s + b.work_time_18_brushless_s
                                   + b.work_time_18_brush_s))],
                       columns=3, big=True),
            KeyValues([(t("HK_WAKE_TIME"), _hm(b.wake_time_s)),
                       (t("HK_WORK_36V"), _hm(b.work_time_36_s)),
                       (t("HK_WORK_18_BL"), _hm(b.work_time_18_brushless_s)),
                       (t("HK_WORK_18_BRUSH"), _hm(b.work_time_18_brush_s))],
                      title=t("HK_WORKTIME"),
                      bars=[None] + [(w / b.wake_time_s) if b.wake_time_s else 0.0 for w in (
                          b.work_time_36_s, b.work_time_18_brushless_s,
                          b.work_time_18_brush_s)]),
            Table([t("HK_COL_NUM"), t("HK_COL_CATEGORY"), t("HK_COL_ID"), t("HK_COL_USES")],
                  rows, title=t("HK_TOOLS"), empty=t("HK_NO_USAGE"), bar_col=3),
        ])

        ident_items = [(t("HK_SERIAL"), b.serial or "—"),
                       (t("S_MODEL"), b.model or "—"), (t("HK_MODEL_ID"), str(b.model_id)),
                       (t("HK_PRODUCED"), prod or "?"), (t("HK_LED_CODE"), str(b.led_code)),
                       (t("HK_LOCK_BYTES"), _lock_hex(b.lock_flags, "R1016" in b.raw)),
                       (t("HK_CURRENT"), str(b.current_raw)),
                       (t("HK_FIRST_TRIP"), _trip_hex(b.trip_flags) if b.trip_valid else "—")]
        ident_blocks: List[Any] = [KeyValues(ident_items)]
        ident_side: List[Any] = []
        if b.has_error_history:
            hist = [(t("HK_H_OVERCHARGE"), b.hist_over_charge),
                    (t("HK_H_OVERDISCHARGE"), b.hist_over_discharge),
                    (t("HK_H_OVERCURRENT"), b.hist_over_current),
                    (t("HK_H_HIGHTEMP"), b.hist_high_temp),
                    (t("HK_H_UNBALANCE"), b.hist_unbalance),
                    (t("HK_H_DETECT"), b.hist_detect_err)]
            ident_side.append(MetricGrid(
                [Metric(k, str(n), "amber" if n else "text") for k, n in hist],
                columns=3, title=t("HK_HISTORY"), big=True))
        identity = Page("identity", t("HK_PAGE_IDENTITY"), blocks=ident_blocks, side=ident_side)

        return ReadingView(verdict=v, verdict_label=label, reason=reason, action=action,
                           pages=[summary, faults, usage, identity], repair_page=faults)

    def _soc_note(self, b: MVBatteryData) -> str:
        """Under the pack voltage: the state-of-charge estimate, then the bank layout."""
        layout = t("HK_SINGLE") if b.is_18v else t("HK_DUAL")
        if b.soc_pct is None or b.soc_pct < 0:
            return layout
        return f"{t('HK_SOC_EST')} {int(b.soc_pct + 0.5)}%  ·  {layout}"

    # ---- storage -------------------------------------------------------------------
    def _english(self, fn):
        prev = i18n.current()
        i18n.set_language("en")
        try:
            return fn()
        finally:
            i18n.set_language(prev)

    def to_row(self, b: MVBatteryData) -> Dict[str, Any]:
        v = compute_verdict(b)
        detail = self._english(lambda: f"{t('HK_' + verdict_reason(b, v))} | "
                                       f"{t('HK_' + verdict_action(b, v))}")
        return {
            "serial_no": b.serial or "UNKNOWN", "model": b.model, "command_version": "",
            "cycle_count": b.charge_count, "pack_voltage_mv": int(round(b.pack_v * 1000)),
            "cell_voltages_mv": json.dumps([int(round(c * 1000)) for c in b.cell_l]),
            "temp1_c": b.temp_c, "temp1_fault": 0, "temp2_c": None, "temp2_fault": 0,
            "locked": 1 if mv_any_lock(b.lock_flags) else 0, "charger_locked": 0,
            "error_code": b.error_code[0] if b.error_code else 0,
            "capacity_ah": None, "battery_type": b.model_id,
            "production_date": _mfg_date(b), "assembly_date": None,
            "gamme_data_json": json.dumps({
                "bank_l_mv": int(round(b.bank_l_v * 1000)),
                "bank_h_mv": int(round(b.bank_h_v * 1000)),
                "is_18v": b.is_18v, "broken_mask": b.broken_mask, "fuse_blown": b.fuse_blown,
                "lock_flags": list(b.lock_flags), "pack_locked": b.locked_fw,
                "maker_broken": b.maker_broken if b.maker_known else None,
                "soc_pct": round(b.soc_pct, 1) if b.soc_pct >= 0 else None,
                "current_raw": b.current_raw,
                "stored": ({"bank_l_mv": int(round(b.stored_bank_l_v * 1000)),
                            "bank_h_mv": int(round(b.stored_bank_h_v * 1000)),
                            "cell_l_mv": [int(round(v * 1000)) for v in b.stored_cell_l_v],
                            "temp_c": b.stored_temp_c,
                            "current_raw": b.stored_current_raw} if b.stored_valid else None),
                "trip": ({"lock_flags": list(b.trip_flags), "io": list(b.trip_io),
                          "fuse": b.trip_fuse} if b.trip_valid else None),
                "led_code": b.led_code, "error_codes": b.error_code, "error_fams": b.error_fam,
                "tools": [[i, c] for i, c in zip(b.tool_id, b.tool_count)],
                "wake_time_s": b.wake_time_s, "work_time_36_s": b.work_time_36_s,
                "work_time_18_brushless_s": b.work_time_18_brushless_s,
                "work_time_18_brush_s": b.work_time_18_brush_s,
                "hist": [b.hist_over_charge, b.hist_over_discharge, b.hist_over_current,
                         b.hist_high_temp, b.hist_unbalance, b.hist_detect_err],
                "reset_confidence": reset_confidence(b, v).value,
                "reason": verdict_reason(b, v), "action": verdict_action(b, v),
            }),
            "verdict": v.value, "verdict_detail": detail,
            "raw_frame_hex": json.dumps(b.raw),
        }

    def row_metrics(self, r, temp_unit: str = "C") -> Dict[str, str]:
        try:
            rc = json.loads(r["gamme_data_json"] or "{}")
        except (json.JSONDecodeError, TypeError):
            rc = {}
        try:
            cv = [c / 1000.0 for c in json.loads(r["cell_voltages_mv"] or "[]") if c]
        except (json.JSONDecodeError, TypeError):
            cv = []
        spread = (max(cv) - min(cv)) if cv else 0.0
        t1, t2 = r["temp1_c"], r["temp2_c"]
        if t1 is None:
            temp = "—"
        elif t2 is None:            # one temperature (rows since 2026-11-23)
            temp = fmt_temp(t1, temp_unit)
        else:                       # older rows: the same value stored twice
            temp = f"{fmt_temp(t1, temp_unit)} / {fmt_temp(t2, temp_unit)}"
        return {
            t("DESK_HIST_ROW_VERDICT"): (r["verdict"] or "").replace("_", " "),
            t("DESK_HIST_ROW_PACKV"): f"{(r['pack_voltage_mv'] or 0) / 1000:.2f} V",
            t("DESK_HIST_ROW_CELLSPREAD"): f"{spread:.2f} V",
            t("HK_TEMP"): temp,
            t("HK_LOCKOUT"): t("HK_LOCKOUT_SET") if _row_locked(rc) else t("HK_LOCKOUT_CLEAR"),
            t("HK_ERR_CODES"): str(len(rc.get("error_codes", []))),
        }

    def detail_lines(self, rd) -> List[str]:
        try:
            rc = json.loads(rd["gamme_data_json"] or "{}")
        except (json.JSONDecodeError, TypeError):
            rc = {}
        return [
            f"Bank L / H   {rc.get('bank_l_mv')} / {rc.get('bank_h_mv')} mV",
            f"Temp         {rd['temp1_c']} °C" + (f" / {rd['temp2_c']} °C" if rd['temp2_c'] is not None else "")
            + f"   Current {rc.get('current_raw', '-')}",
            f"Lock bytes   {_lock_hex(rc['lock_flags'], _row_read_1016(rd)) if rc.get('lock_flags') else '-'}"
            f"   (R1004[20] {rc.get('broken_mask')})   Fuse flag {rc.get('fuse_blown')}",
            f"Error codes  {rc.get('error_codes')}",
            f"Stored R1016 {_stored_line(rc.get('stored'))}",
            f"First trip   {_trip_hex(rc['trip']['lock_flags']) if rc.get('trip') else '-'}",
            f"Reason       {rc.get('reason')}   Action {rc.get('action')}",
            f"Reset        {rc.get('reset_confidence')}",
            f"Tools (id,n) {rc.get('tools')}",
        ]

    # ---- optional pieces -----------------------------------------------------------
    def demo_packs(self):
        return dict(demo.DEMO_PACKS)

    # ---- PC-triggered lockout reset (bridge opcode 0x11; the device build decides, D71) ---------
    def bridge_repair_offer(self, bridge: BridgeClient, b: MVBatteryData):
        """The reset button's state: ACTIVE only when the device answers READY to the read-only
        query. A device with the reset disabled (the default) leaves the button inactive."""
        label = t("HK_RST_BUTTON")
        try:
            status = protocol.reset_available(bridge)
        except BridgeError:
            return RepairOffer(False, label, t("HK_RST_HINT_NOLINK"), "amber")
        if status == ResetStatus.READY:
            v = compute_verdict(b)
            rc = reset_confidence(b, v)
            if not reset_offered(rc):
                # Same gate as the device's Diagnose step (ui_nav.cpp, D83): nothing a reset could
                # fix (no lockout flag, a pure hardware fault, a live over-voltage bit). Say which.
                # A fault, or a pack held by a live lock flag: name why (the Faults reason);
                # "no lockout to clear" only fits a pack with no lock at all.
                names_lock = v == Verdict.REAL_FAULT or mv_any_lock(b.lock_flags)
                hint = t("HK_" + verdict_reason(b, v)) if names_lock else t("HK_RESET_NA")
                return RepairOffer(False, label, hint, "muted")
            pill_key, _ = _RESET_PILL[rc]
            return RepairOffer(True, label, f"{t('HK_RST_HINT_READY')}  {t(pill_key)}", "green",
                               t("HK_RST_CONFIRM_TITLE"), t("HK_RST_CONFIRM"),
                               t("HK_RST_RUNNING"))
        if status == ResetStatus.DISABLED:
            return RepairOffer(False, label, t("HK_RST_HINT_DISABLED"), "muted")
        return RepairOffer(False, label, t("HK_RST_HINT_UNSUPPORTED"), "amber")

    def _survived_text(self, text: str) -> str:
        """``text`` plus the bank H hint (#91) when it applies, as the device's result line does."""
        last = self._last_reading
        if last is not None and last.valid:
            held = dataclasses.replace(last, mask_survived_reset=True)
            if mv_relock_hidden_bank(held, compute_verdict(held)):
                text += "  " + t("HK_RST_RELOCKS_H")
        return text

    def bridge_repair_run(self, bridge: BridgeClient,
                          reading: MVBatteryData | None = None) -> RepairOutcome:
        """Run the reset on the device (sent once, never resent). May raise BridgeError: the
        outcome is then unknown and the caller asks for a re-read. The request names no pack, so the
        one attached is first checked to be ``reading``'s; the device then runs its own gates."""
        with exclusive(bridge):              # nothing between the check and the request
            if reading is not None:
                now = protocol.read_identity(bridge)
                if now is None:
                    return RepairOutcome("amber", t("HK_RST_NO_PACK"), reread=False)
                if now != protocol.identity(reading.raw["R1001"]):
                    return RepairOutcome("amber", t("S_TOAST_PACK_CHANGED"))
                self._last_id = (reading.model_id, reading.serial)   # what the outcome is about
                self._last_reading = reading
            r = protocol.reset_lockout(bridge)
        mute = t("HK_RST_MUTE_AFTER") if r.mask_after == 0xFF and r.status == ResetStatus.NO_PACK else ""
        st = r.status
        if st == ResetStatus.CLEARED:
            # mask_before / mask_after: the OR of the seven lock bytes (R1004[20] alone on older
            # device builds).
            return RepairOutcome("green", t("HK_RST_CLEARED", r.mask_before, r.mask_after))
        if st == ResetStatus.SURVIVED:
            # A lock bit that was not there before the run: the reading the hint is judged on is
            # out of date (the device judges the bits left by the run); the re-read says it.
            new_bits = r.mask_after & ~r.mask_before
            self._survived_id = self._last_id   # mirror the device's session memory (read() above)
            return RepairOutcome("red", (t("HK_RST_SURVIVED") if new_bits
                                         else self._survived_text(t("HK_RST_SURVIVED"))) + mute)
        if st == ResetStatus.NOTHING:
            return RepairOutcome("muted", t("HK_RST_NOTHING"), reread=False)
        if st == ResetStatus.NO_PACK:
            if r.mask_after == 0xFF:        # written, then the pack never answered: re-read it
                return RepairOutcome("amber", mute.strip())
            return RepairOutcome("amber", t("HK_RST_NO_PACK"), reread=False)
        if st == ResetStatus.DISABLED:
            return RepairOutcome("muted", t("HK_RST_DISABLED_NOW"), reread=False)
        if st == ResetStatus.BAD_REQUEST:   # D53 cooldown, or a pack that already survived a run (reset.h)
            if self._last_id is not None and self._last_id == self._survived_id:
                # The refusal reason is not on the wire; the pack the Desk last read is the one that
                # re-locked, so say that, as the device does on RR_SURVIVED, and that nothing was sent.
                text = f"{t('HK_FAULT_RELOCK')}. {t('HK_RST_REFUSED')}"
                return RepairOutcome("red", self._survived_text(text), reread=False)
            return RepairOutcome("amber", t("HK_RST_REFUSED"), reread=False)
        return RepairOutcome("amber", t("HK_RST_BAD", int(st)), reread=False)

    def seed_demo_history(self, conn) -> int:
        return demo_history.seed(conn)


GAMME = HikokiMv()
