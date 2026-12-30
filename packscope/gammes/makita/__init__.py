"""Makita LXT gamme (gamme id 1) — the original PocketOBI family.

Wraps the OneWire decode / verdict modules of this package behind the :class:`Gamme`
interface. Nothing here is a new rule: the thresholds and verdict logic are the firmware's,
ported 1:1 in ``decode.py`` / ``verdict.py``; this file only maps them to the declarative view
and the database row.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List

from ... import i18n
from ...bridge import BridgeClient
from ...core.gamme import CAP_REPAIR_VIA_BRIDGE, Gamme, ViewContext
from ...core.verdict import Verdict, verdict_kind
from ...core.view import (CellBar, CellGroup, CellGroups, Gauge, Hero, Metric,
                          MetricGrid, Page, ReadingView)
from ...units import fmt_delta, fmt_temp, fmt_wear, pack_age_years
from . import decode, demo, demo_history, protocol
from .models import (is_14v_model, CELL_V_CRIT, CELL_V_MIN, DIFF_BAD, DIFF_WARN, TEMP_MAX_PLAUS,
                     TEMP_MIN_PLAUS, Reading, valid_ymd)
from .verdict import (cell_spread_grade, compute_verdict, health_band, thermistor_fault,
                      thermistor_suspect, verdict_key, verdict_reason, verdict_detail_text,
                      temp_implausible)

t = i18n.t


def _implausible(temp: float) -> bool:
    return temp < TEMP_MIN_PLAUS or temp > TEMP_MAX_PLAUS


def _cell_kind(v: float, mn: float, diff: float) -> str:
    """Bar colour key for a cell (firmware / mockup rules)."""
    if v < CELL_V_MIN or v < CELL_V_CRIT:
        return "red"
    if abs(v - mn) < 1e-6 and diff > DIFF_WARN:
        return "red" if diff > DIFF_BAD else "amber"
    return "green"


class MakitaLxt(Gamme):
    gamme_id = 1
    key = "LXT"                      # stored in readings.gamme (kept from the pre-registry DB)
    tab_label = "LXT"
    display_name = "Makita LXT 18V"
    capabilities = frozenset({CAP_REPAIR_VIA_BRIDGE})
    accent = None                    # PackScope's own accent

    # ---- the pack ------------------------------------------------------------------
    def read(self, bridge: BridgeClient) -> Reading:
        return protocol.read_all(bridge)

    def is_valid(self, reading: Reading) -> bool:
        return bool(reading and reading.valid)

    def pack_answered(self, r: Reading) -> bool:
        # As the firmware (readAnswered): the static frame answered, and not all zero (a data line
        # held low reads 00 everywhere). The older generation has no frame: its id answered.
        return bool(r and (r.is_f0513 or any(r.msg) or any(r.rom_id)))

    def verdict(self, reading: Reading) -> Verdict:
        return compute_verdict(reading)

    def verdict_word(self, v: Verdict, model: str = "", charger_locked: bool = True) -> str:
        # 14.4 V: LOCKED, not UNLOCK (#28); error flag only: RESET ERROR (#50)
        return t(verdict_key(v, is_14v_model(model), charger_locked))

    # ---- view ----------------------------------------------------------------------
    def describe(self, r: Reading, ctx: ViewContext) -> ReadingView:
        v = compute_verdict(r)
        label = t(verdict_key(v, r.read_only, r.charger_locked))

        # Our own cycle-based health estimate (not the BMS gauge). F0513 reports no cycles.
        if r.is_f0513:
            gauge = Gauge(t("DESK_HEALTH_EST"), 0.0, "—", "muted")
        else:
            hp = r.health_est_pct
            gauge = Gauge(t("DESK_HEALTH_EST"), hp / 100, f"{hp}%", health_band(hp))

        prod = r.mfg_date_iso()
        sub: List[str] = []
        if prod:
            txt = f"{t('S_PRODUCED')} {prod}"
            age = pack_age_years(prod, ctx.today) if ctx.today else None
            if age is not None:
                txt += f"  ({t('DESK_AGE_YEARS', age)})"
            sub.append(txt)
        cap = f"  ·  {r.capacity_ah:.1f} Ah" if r.capacity_ah else ""
        hero = Hero(
            model=r.model or "—", serial=f"{t('S_SN')} {r.serial_no or '—'}", sublines=sub,
            big_value=f"{r.pack_voltage:.2f} V", big_caption=t("DESK_PACK_VOLTAGE"),
            big_note=t("DESK_NOMINAL", len(r.cell)) + cap, gauge=gauge,
            badge=label, badge_kind=verdict_kind(v))

        unit = ctx.temp_unit
        tc_kind = "red" if (not r.is_f0513 and _implausible(r.temp_cell)) else "text"
        if not r.board_temp_valid:
            tboard, tspread = Metric(t("DESK_BOARD_TEMP"), "—", "muted"), \
                Metric(t("DESK_TEMP_SPREAD"), "—", "muted")
        else:
            tb_kind = "red" if _implausible(r.temp_mosfet) else "text"
            ts_kind = ("red" if thermistor_fault(r) else
                       "orange" if thermistor_suspect(r) else "text")
            tboard = Metric(t("DESK_BOARD_TEMP"), fmt_temp(r.temp_mosfet, unit), tb_kind)
            tspread = Metric(t("DESK_TEMP_SPREAD"),
                             fmt_delta(abs(r.temp_mosfet - r.temp_cell), unit), ts_kind)

        def wear(label_key, ev):
            kind = "muted" if not r.ext_valid else ("text" if ev else "green")
            return Metric(t(label_key), fmt_wear(r.ext_valid, ev), kind)

        metrics = MetricGrid([
            Metric(t("DESK_CYCLES"), str(r.charge_count)),
            wear("S_OVERDISCHARGE", r.od_event_count),
            wear("S_OVERLOAD", r.ol_event_count),
            (Metric(t("DESK_CELL_TEMP"), fmt_temp(r.temp_cell, unit), tc_kind) if r.temp_cell_valid
             else Metric(t("DESK_CELL_TEMP"), "—", "muted")),   # unanswered on an F0513 pack (#94 M2)
            tboard, tspread,
        ], columns=3)

        mn = min([c for c in r.cell if c > 0.1], default=0)
        diff = (max(r.cell) - mn) if mn else 0
        bars = [CellBar(f"C{i + 1}", c if c > 0.1 else None, _cell_kind(c, mn, diff))
                for i, c in enumerate(r.cell)]
        _, gkind = cell_spread_grade(r.cell_diff)
        cells = CellGroups([CellGroup(t("DESK_CELL_VOLTAGES"), bars,
                                      summary=f"Δ {r.cell_diff:.2f} V", summary_kind=gkind)],
                           lo=CELL_V_MIN, hi=4.2)

        live = Page("live", t("DESK_NAV_LIVE"), blocks=[hero, metrics], side=[cells])
        return ReadingView(verdict=v, verdict_label=label, reason=verdict_reason(r),
                           pages=[live])

    # ---- storage -------------------------------------------------------------------
    def to_row(self, r: Reading) -> Dict[str, Any]:
        t1_fault = 1 if (not r.is_f0513 and temp_implausible(r.temp_cell)) else 0
        # temp_mosfet is valid only on the two-sensor path (mirror firmware thermistorFault).
        t2_fault = 1 if (r.board_temp_valid and temp_implausible(r.temp_mosfet)) else 0
        asm_date = None
        if r.ext_valid and r.asm_year:
            asm_y = 2000 + r.asm_year
            asm_date = (f"{asm_y:04d}-{r.asm_month:02d}-{r.asm_day:02d}"
                        if valid_ymd(asm_y, r.asm_month, r.asm_day) else "?")
        return {
            "serial_no": r.serial_no, "model": r.model,
            "command_version": r.command_version, "cycle_count": r.charge_count,
            "pack_voltage_mv": int(round(r.pack_voltage * 1000)),
            "cell_voltages_mv": json.dumps([int(round(c * 1000)) for c in r.cell]),
            "temp1_c": r.temp_cell if r.temp_cell_valid else None, "temp1_fault": t1_fault,
            "temp2_c": r.temp_mosfet if r.board_temp_valid else None, "temp2_fault": t2_fault,
            "locked": 1 if r.locked else 0, "charger_locked": 1 if r.charger_locked else 0,
            "error_code": r.error_code, "capacity_ah": r.capacity_ah,
            "battery_type": r.battery_type, "production_date": r.mfg_date_iso(),
            "assembly_date": asm_date,
            "gamme_data_json": json.dumps({
                "soc_raw": r.soc_raw, "od_event_count": r.od_event_count,
                "ol_event_count": r.ol_event_count, "od_wear_pct": r.od_wear_pct,
                "ol_wear_pct": r.ol_wear_pct, "overload_pct": r.overload_pct,
                "overdischarge_pct": r.overdischarge_pct,
                "health_est_pct": r.health_est_pct, "ext_valid": r.ext_valid,
                "fault_marker_58d": r.fault_marker_a, "fault_marker_309": r.fault_marker_b,
            }),
            "verdict": compute_verdict(r).value,
            "verdict_detail": verdict_detail_text(r),
            "raw_frame_hex": json.dumps({
                "rom": r.rom_id.hex(), "msg": r.msg.hex(),
                "model": r.raw_model.hex(), "live": r.raw_live.hex()}),
        }

    def detail_lines(self, rd) -> List[str]:
        try:
            rc = json.loads(rd["gamme_data_json"] or "{}")
        except (json.JSONDecodeError, TypeError):
            rc = {}
        ext = rc.get("ext_valid")
        return [
            f"Temp cell    {rd['temp1_c']} °C  (fault={rd['temp1_fault']})"
            if rd["temp1_c"] is not None else "Temp cell    —",
            f"Temp board   {rd['temp2_c']} °C  (fault={rd['temp2_fault']})"
            if rd["temp2_c"] is not None else "Temp board   —",
            f"Locked       {rd['locked']}   ChargerLock {rd['charger_locked']}",
            f"Fault 58D/309 {rc.get('fault_marker_58d')} / {rc.get('fault_marker_309')}",
            f"Over-disch   {rc.get('od_event_count') if ext else '—'} evt"
            f"   threshold {rc.get('overdischarge_pct')}%",
            f"Over-load    {rc.get('ol_event_count') if ext else '—'} evt"
            f"   threshold {rc.get('overload_pct')}%",
            f"SOC raw      {rc.get('soc_raw')}   (ext_valid={ext})",
            f"Assembled    {rd['assembly_date']}",
        ]

    def row_metrics(self, r, temp_unit: str = "C") -> Dict[str, str]:
        try:
            cv = [c / 1000.0 for c in json.loads(r["cell_voltages_mv"] or "[]") if c]
        except (json.JSONDecodeError, TypeError):
            cv = []
        spread = (max(cv) - min(cv)) if cv else 0.0
        t1, t2 = r["temp1_c"], r["temp2_c"]
        temp = " / ".join(fmt_temp(x, temp_unit) for x in (t1, t2) if x is not None) or "—"
        yes, no = t("S_YES"), t("DESK_HIST_NO")
        return {
            t("DESK_HIST_ROW_VERDICT"): (r["verdict"] or "").replace("_", " "),
            t("DESK_HIST_ROW_PACKV"): f"{(r['pack_voltage_mv'] or 0) / 1000:.2f} V",
            t("DESK_HIST_ROW_CELLSPREAD"): f"{spread:.2f} V",
            t("DESK_HIST_ROW_TEMP"): temp,
            t("DESK_HIST_ROW_LOCKED"): yes if r["locked"] else no,
            t("DESK_HIST_ROW_CHGLOCK"): yes if r["charger_locked"] else no,
        }

    @staticmethod
    def _msg_bytes(r) -> bytes:
        try:
            return bytes.fromhex(json.loads(r["raw_frame_hex"] or "{}").get("msg", ""))
        except (json.JSONDecodeError, TypeError, ValueError):
            return b""

    def compare_extra(self, ra, rb) -> str:
        out = ["FRAME DIFF (static 32-byte message)", ""]
        fa, fb = self._msg_bytes(ra), self._msg_bytes(rb)
        if len(fa) >= 32 and len(fb) >= 32:
            diffs = decode.frame_diff(fa, fb)
            if not diffs:
                out.append("Frames identical.")
            for n, byte, old, new, lab in diffs:
                out.append(f"nybble {n:>2} (byte {byte:>2})  {old:X} -> {new:X}   {lab}")
        else:
            out.append("No raw frame stored for one of these readings.")
        return chr(10).join(out)

    # ---- optional pieces -----------------------------------------------------------
    def demo_packs(self):
        return dict(demo.DEMO_PACKS)

    def seed_demo_history(self, conn) -> int:
        return demo_history.seed(conn)

    def repair_frame_class(self):
        from ...ui.repair import RepairFrame      # lazy: pulls in the Tk UI
        return RepairFrame


GAMME = MakitaLxt()
