"""
Deep Quant Audit: Position Sizing, Leverage, Sub-Strategy Risk Parity & Kelly Frontier on V3.4 Full-Stack Pro
=============================================================================================================
Re-evaluates position sizing AFTER all V3.2 (Entry Pro) + V3.3 (Exit Pro) + V3.4 (Stop-Loss Pro) upgrades!
Strictly zero-lookahead, 0.0-diff parity with bot_engine.STRATEGY_CATALOG, liquidation & HardSL checked FIRST.

Outputs:
  - backend/benchmarks/v34_sizing_audit.md
  - backend/benchmarks/v34_sizing_audit.json
"""

from __future__ import annotations

import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

BACKEND_DIR = Path(__file__).resolve().parent
OUT_DIR = BACKEND_DIR / "benchmarks"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import bot_engine  # noqa: E402
import bot_mt5_bridge  # noqa: E402
import benchmark_strategies as bs  # noqa: E402
import study_entry_points as sep  # noqa: E402
import study_exit_points as sxp  # noqa: E402
import study_stop_loss as ssl  # noqa: E402


# ---------------------------------------------------------------------------
# Helpers: Extra Diagnostics (Ulcer Index, Avg Notional %, Sortino, Dollar-WR)
# ---------------------------------------------------------------------------
def extra_metrics(
    cap: float,
    deq: Dict[str, float],
    trades: List[Dict[str, Any]],
    ann_factor: float = 365.0,
) -> Dict[str, Any]:
    m = bs.summarize_curve(cap, deq, trades, None, ann_factor)
    vals = [float(deq[k]) for k in sorted(deq.keys())] if deq else [cap]
    peak = vals[0]
    sq_dds = []
    for v in vals:
        if v > peak:
            peak = v
        dd_pct = ((v / max(peak, 1e-9)) - 1.0) * 100.0
        sq_dds.append(dd_pct * dd_pct)
    ulcer = float(math.sqrt(sum(sq_dds) / max(len(sq_dds), 1)))
    # Sortino
    rets = []
    for i in range(1, len(vals)):
        rets.append((vals[i] / max(vals[i - 1], 1e-9)) - 1.0)
    downside = [r for r in rets if r < 0]
    if len(downside) >= 2:
        d_std = float(np.std(downside, ddof=1)) * math.sqrt(ann_factor)
        mean_ann = float(np.mean(rets)) * ann_factor
        sortino = round(mean_ann / max(d_std, 1e-9), 2)
    else:
        sortino = 0.0
    m["ulcer"] = round(ulcer, 2)
    m["sortino"] = sortino
    return m


# ---------------------------------------------------------------------------
# 1. CRYPTO 1D V3.4 SIZING SIMULATOR (Exact V3.4 Rules + Rich Sizing Levers)
# ---------------------------------------------------------------------------
def sim_crypto_sizing(
    prepped: Dict[str, Dict[str, Any]],
    btc_reg: Dict[int, Dict[str, Any]],
    btc_vol10: Dict[int, float],
    cap: float,
    sy: int,
    ey: int,
    cfg: Optional[Dict[str, Any]] = None,
    fee_mult: float = 1.0,
) -> Tuple[Dict[str, float], List[Dict[str, Any]], Dict[str, Any]]:
    cfg = cfg or {}
    bluechips = bot_engine._CRYPTO_MR_BLUECHIP_15
    fee_maker = 0.0002 * fee_mult
    fee_open = 0.0004 * fee_mult
    fee_close = 0.0006 * fee_mult
    fund_per_day = 0.0003 * fee_mult
    day_ms = 86_400_000

    # --- Fixed V3.4 Strategy Rules (EXACT match with STRATEGY_CATALOG) ---
    sl_l_tr = 2.5
    sl_l_mr = 2.0
    sl_s_tr = 2.0
    step_trig = 1.0
    step_new_loss = 0.40
    short_hard_tp_r = 4.0
    short_mfe_minr = 2.5
    short_mfe_keep = 0.60
    cooldown_days = 2

    # --- Sizing Levers ---
    risk_l_tr = float(cfg.get("risk_l_tr", 3.0))
    risk_l_mr = float(cfg.get("risk_l_mr", 3.0))
    risk_s_tr = float(cfg.get("risk_s_tr", 2.5))
    alt_risk_mult = float(cfg.get("alt_risk_mult", 1.0))  # Optional scale for non-BTC/ETH or non-BlueChip
    alt_scope = str(cfg.get("alt_scope", "NON_MAJOR"))    # NON_MAJOR | NON_BC

    lev_major = float(cfg.get("lev_major", 2.0))
    lev_alt = float(cfg.get("lev_alt", 1.5))
    max_slots = int(cfg.get("max_slots", 5))
    max_mr_slots = int(cfg.get("max_mr_slots", 2))
    max_short_slots = int(cfg.get("max_short_slots", 3))
    max_new_per_day = int(cfg.get("max_new_per_day", 2))
    max_port_risk_pct = float(cfg.get("max_port_risk_pct", 10.0))
    slot_not_mult = float(cfg.get("slot_not_mult", 1.5))
    port_lev_cap_mult = float(cfg.get("port_lev_cap_mult", 1.25))
    btc_vt = float(cfg.get("btc_vt", 0.55))               # 0.0 disables BTC vol targeting
    pyr_frac_l = float(cfg.get("pyr_frac_l", 0.5))
    pyr_frac_s = float(cfg.get("pyr_frac_s", 0.5))
    sizing_mode = str(cfg.get("sizing_mode", "RISK_ADJ"))  # RISK_ADJ | EQUAL_NOTIONAL | FIXED_MARGIN
    eq_notional_pct = float(cfg.get("eq_notional_pct", 20.0))

    # Dynamic Drawdown Governor / Equity MA / Conviction
    dd_gov = cfg.get("dd_gov", None)  # e.g. [(-12, 0.70), (-22, 0.45)]
    eq_ma_len = int(cfg.get("eq_ma_len", 0))
    eq_ma_mult = float(cfg.get("eq_ma_mult", 0.65))
    conv_mode = str(cfg.get("conv_mode", ""))  # KER_VOL | LOW_ATR | FUND_EDGE

    all_ts = sorted({int(t) for t in prepped["BTCUSDT"]["ts"] if sy <= bs._year_of(int(t)) <= ey})
    eq = float(cap)
    peak_eq = float(cap)
    eq_hist: List[float] = []
    open_pos: Dict[str, Dict[str, Any]] = {}
    cd_until: Dict[str, int] = {}
    trades: List[Dict[str, Any]] = []
    deq: Dict[str, float] = {}
    liqs = 0
    worst_trade_pct = 0.0
    notl_ratios: List[float] = []
    skip_counts = {"slots": 0, "open_risk": 0, "min_not": 0, "margin": 0, "slot_cap": 0}
    slot_cap_hits = 0

    for t in all_ts:
        closed_syms = set()
        for sym in list(open_pos.keys()):
            d = prepped[sym]
            idx = d["ts_map"].get(t)
            if idx is None or idx < 65:
                continue
            p = open_pos[sym]
            bo, bh, bl, bc = d["o"][idx], d["h"][idx], d["l"][idx], d["c"][idx]
            side, kind = p["side"], p["kind"]
            atr_v = d["atr"][idx]
            days_h = (t - p["open_ts"]) / 86_400_000.0
            p["funding"] += abs(p["qty"] * bc) * (fund_per_day if side == "LONG" else -fund_per_day * 0.5)

            liq_px = p["entry"] * (1.0 - 0.95 / max(1.0, p["lev"])) if side == "LONG" else p["entry"] * (1.0 + 0.95 / max(1.0, p["lev"]))
            is_liq = (side == "LONG" and bl <= liq_px and p["sl"] <= liq_px) or (side == "SHORT" and bh >= liq_px and p["sl"] >= liq_px)

            ex = None; rsn = None; ex_fee_r = fee_close
            if is_liq:
                ex = liq_px; rsn = "LIQUIDATION"; liqs += 1
            elif side == "LONG" and bl <= p["sl"]:
                ex = min(bo, p["sl"]); rsn = "HARD_SL"
            elif side == "SHORT" and bh >= p["sl"]:
                ex = max(bo, p["sl"]); rsn = "HARD_SL"

            if ex is None and side == "SHORT" and kind == "TR" and p["tp"] > 0 and bl <= p["tp"]:
                ex = min(bo, p["tp"]); rsn = "HARD_TP"; ex_fee_r = fee_maker

            if ex is None and side == "LONG" and kind == "MR":
                if (idx > 0 and bc > d["c"][idx - 1]) or d["rsi2"][idx] > 75.0 or days_h >= 10.0:
                    ex = bc; rsn = "MR_EXIT"
            elif ex is None and side == "LONG" and kind == "TR":
                cur_r = (bc - p["ie"]) / max(p["sd"], 1e-9)
                if d["st"][idx] == -1:
                    ex = bc; rsn = "ST_FLIP"
                elif bc < d["ema50"][idx] and bc > p["entry"] and cur_r >= 0.3:
                    ex = bc; rsn = "PP_EMA50"
            elif ex is None and side == "SHORT" and kind == "TR":
                cur_r = (p["ie"] - bc) / max(p["sd"], 1e-9)
                if d["st"][idx] == 1:
                    ex = bc; rsn = "ST_FLIP"
                elif bc > d["ema50"][idx] and bc < p["entry"] and cur_r >= 0.3:
                    ex = bc; rsn = "PP_EMA50"

            if ex is not None:
                eq_before = eq
                gross = ((ex - p["entry"]) * p["qty"]) if side == "LONG" else ((p["entry"] - ex) * p["qty"])
                net_rem = gross - p["fee"] - abs(p["qty"] * ex) * ex_fee_r - p["funding"]
                margin_pos = abs(p["entry"] * p["qty"]) / max(1.0, p["lev"])
                if net_rem < -margin_pos:
                    net_rem = -margin_pos
                eq = max(10.0, eq + net_rem)
                tr_pct = (net_rem / max(eq_before, 10.0)) * 100.0
                if tr_pct < worst_trade_pct:
                    worst_trade_pct = tr_pct
                trades.append({
                    "sym": sym, "side": side, "kind": kind,
                    "close_year": bs._year_of(t), "pnl_usd": net_rem,
                    "reason": rsn, "r_mult": net_rem / max(p["risk_usd"], 1e-6),
                })
                if rsn in ("HARD_SL", "LIQUIDATION") and net_rem < 0 and cooldown_days > 0:
                    cd_until[sym] = t + cooldown_days * day_ms
                del open_pos[sym]
                closed_syms.add(sym)
                continue

            if kind == "TR":
                if not p["be"] and not p["stepped"]:
                    if side == "LONG" and bh >= p["ie"] + step_trig * p["sd"]:
                        s_sl = min(p["ie"] - step_new_loss * p["sd"], bc * 0.998)
                        if s_sl > p["sl"]: p["sl"] = s_sl
                        p["stepped"] = True
                    elif side == "SHORT" and bl <= p["ie"] - step_trig * p["sd"]:
                        s_sl = max(p["ie"] + step_new_loss * p["sd"], bc * 1.002)
                        if s_sl < p["sl"]: p["sl"] = s_sl
                        p["stepped"] = True

                if not p["be"]:
                    if side == "LONG" and bh >= p["ie"] + 1.5 * p["sd"]:
                        p["sl"] = max(p["sl"], min(p["ie"] + 0.12 * p["sd"], bc * 0.998))
                        p["be"] = True
                    elif side == "SHORT" and bl <= p["ie"] - 1.5 * p["sd"]:
                        p["sl"] = min(p["sl"], max(p["ie"] - 0.12 * p["sd"], bc * 1.002))
                        p["be"] = True

                pf_use = pyr_frac_l if side == "LONG" else pyr_frac_s
                if p["be"] and not p["pyr"] and pf_use > 0.0:
                    if side == "LONG" and bh >= p["ie"] + 1.8 * p["sd"]:
                        ppx = max(bo, p["ie"] + 1.8 * p["sd"])
                        lev_p = lev_major if sym in ("BTCUSDT", "ETHUSDT") else lev_alt
                        add_q = min(p["iq"] * pf_use, ((eq / max_slots) * lev_p * 0.90) / max(ppx, 1e-9))
                        if add_q * ppx >= (100.0 if sym in ("BTCUSDT", "ETHUSDT") else 20.0):
                            nq = p["qty"] + add_q
                            p["entry"] = (p["entry"] * p["qty"] + ppx * add_q) / nq
                            p["qty"] = nq
                            p["fee"] += add_q * ppx * fee_close
                            p["sl"] = max(p["sl"], p["ie"] + 0.25 * p["sd"])
                            p["pyr"] = True
                    elif side == "SHORT" and bl <= p["ie"] - 1.8 * p["sd"]:
                        ppx = min(bo, p["ie"] - 1.8 * p["sd"])
                        lev_p = lev_major if sym in ("BTCUSDT", "ETHUSDT") else lev_alt
                        add_q = min(p["iq"] * pf_use, ((eq / max_slots) * lev_p * 0.90) / max(ppx, 1e-9))
                        if add_q * ppx >= (100.0 if sym in ("BTCUSDT", "ETHUSDT") else 20.0):
                            nq = p["qty"] + add_q
                            p["entry"] = (p["entry"] * p["qty"] + ppx * add_q) / nq
                            p["qty"] = nq
                            p["fee"] += add_q * ppx * fee_close
                            p["sl"] = min(p["sl"], p["ie"] - 0.25 * p["sd"])
                            p["pyr"] = True

                if side == "LONG":
                    p["best"] = max(p["best"], bh, bc)
                    csl = min(p["best"] - 4.0 * atr_v, bc * 0.998)
                    if csl > p["sl"]: p["sl"] = csl
                else:
                    p["best"] = min(p["best"], bl, bc)
                    csl = max(p["best"] + 3.5 * atr_v, bc * 1.002)
                    mfe_r = (p["ie"] - p["best"]) / max(p["sd"], 1e-9)
                    if mfe_r >= short_mfe_minr:
                        fsl = max(p["ie"] - (p["ie"] - p["best"]) * short_mfe_keep, bc * 1.002)
                        csl = min(csl, fsl)
                    if csl < p["sl"]: p["sl"] = csl
            p["last"] = bc

        # Causal equity DD & MA multiplier for new entries today
        cur_eq_mtm = eq + sum((((op["last"] - op["entry"]) if op["side"] == "LONG" else (op["entry"] - op["last"])) * op["qty"] - op["fee"] - op["funding"]) for op in open_pos.values())
        cur_eq_mtm = max(10.0, cur_eq_mtm)
        if cur_eq_mtm > peak_eq:
            peak_eq = cur_eq_mtm
        cur_dd_pct = ((cur_eq_mtm / max(peak_eq, 1e-9)) - 1.0) * 100.0
        dyn_mult = 1.0
        if dd_gov:
            for th, mult in sorted(dd_gov, key=lambda x: x[0], reverse=True):
                if cur_dd_pct <= th:
                    dyn_mult = min(dyn_mult, float(mult))
        if eq_ma_len > 0 and len(eq_hist) >= eq_ma_len:
            if cur_eq_mtm < float(np.mean(eq_hist[-eq_ma_len:])):
                dyn_mult *= eq_ma_mult

        breg = btc_reg.get(t, {"is_bull": True, "st_dir": 1, "ann_vol": 0.50})
        btc_bull = bool(breg["is_bull"])
        btc_bear = (not btc_bull) and (int(breg["st_dir"]) == -1)
        eff_vol = max(breg["ann_vol"], btc_vol10.get(t, 0.50))
        vol_mult = (max(0.45, btc_vt / eff_vol) if eff_vol > btc_vt else 1.0) if btc_vt > 0.0 else 1.0

        cands = []
        for sym, d in prepped.items():
            if sym in open_pos or sym in closed_syms:
                continue
            idx = d["ts_map"].get(t)
            if idx is None or idx < 150 or cd_until.get(sym, 0) > t:
                continue
            bh, bl, bc = d["h"][idx], d["l"][idx], d["c"][idx]
            atr_v = d["atr"][idx]
            e20, e50, e140 = d["ema20"][idx], d["ema50"][idx], d["ema140"][idx]
            st_now, st_prev = int(d["st"][idx]), int(d["st"][idx - 1])
            ker_v = float(d["ker10"][idx])
            ker_ok = ker_v >= 0.25
            vr_v = float(d["vol_ratio"][idx])
            fv = float(d["f_3d"][idx])
            wk_bull = bool(bc > e140)
            btc_ok = True if sym in ("BTCUSDT", "ETHUSDT") else btc_bull
            ext_l = (bc - e50) / max(atr_v, 1e-9)
            atr_pct = atr_v / max(bc, 1e-9)
            low_atr_pts = max(0.0, min(50.0, 50.0 - atr_pct * 500.0))

            # Optional altcoin risk weight
            is_alt = (sym not in ("BTCUSDT", "ETHUSDT")) if alt_scope == "NON_MAJOR" else (sym not in bluechips)
            a_mult = alt_risk_mult if is_alt else 1.0

            # Optional causal conviction multiplier
            cm = 1.0
            if conv_mode == "KER_VOL":
                if ker_v >= 0.45 and vr_v >= 1.3: cm = 1.25
                elif ker_v < 0.32: cm = 0.80
            elif conv_mode == "LOW_ATR":
                if atr_pct <= 0.045: cm = 1.20
                elif atr_pct >= 0.085: cm = 0.75
            elif conv_mode == "FUND_EDGE":
                if fv <= 0.0: cm = 1.20

            if ker_ok and vr_v >= 1.0 and st_now == 1 and st_prev == -1 and bc > e50 and wk_bull and btc_ok and ext_l <= 3.5 and fv <= 0.0003:
                cands.append((105.0 + low_atr_pts, sym, "LONG", "TR", bc, sl_l_tr * atr_v, risk_l_tr * vol_mult * dyn_mult * a_mult * cm))
            elif sym in bluechips and bc > e50 and wk_bull and btc_ok and d["rsi2"][idx] < 12.0 and fv <= 0.0003:
                cands.append((min(99.9, 50.0 + low_atr_pts * 0.5 + (12.0 - d["rsi2"][idx])), sym, "LONG", "MR", bc, sl_l_mr * atr_v, risk_l_mr * vol_mult * dyn_mult * a_mult))
            elif ker_ok and btc_bear and bc < e50 and e50 < e140 and fv >= -0.0003:
                s_cm = 1.20 if (conv_mode == "FUND_EDGE" and fv >= 0.0001) else cm
                if st_now == -1 and st_prev == 1:
                    cands.append((105.0 + low_atr_pts, sym, "SHORT", "TR", bc, sl_s_tr * atr_v, risk_s_tr * vol_mult * dyn_mult * a_mult * s_cm))
                elif st_now == -1 and bh >= e20 and bc < e20 and d["c"][idx - 1] >= d["ema20"][idx - 1]:
                    cands.append((102.0 + low_atr_pts, sym, "SHORT", "TR", bc, sl_s_tr * atr_v, risk_s_tr * vol_mult * dyn_mult * a_mult * s_cm))

        cands.sort(key=lambda x: x[0], reverse=True)
        opened_today = 0
        for _, sym, side, kind, ep, sd_base, eff_r in cands:
            if len(open_pos) >= max_slots or opened_today >= max_new_per_day:
                skip_counts["slots"] += 1
                break
            if kind == "MR" and sum(1 for op in open_pos.values() if op["kind"] == "MR") >= max_mr_slots:
                skip_counts["slots"] += 1
                continue
            if side == "SHORT" and sum(1 for op in open_pos.values() if op["side"] == "SHORT") >= max_short_slots:
                skip_counts["slots"] += 1
                continue

            sizing_sl = (ep - sd_base) if side == "LONG" else (ep + sd_base)
            if sizing_sl <= 0:
                continue
            cur_open_r = sum(max(0.0, ((op["entry"] - op["sl"]) if op["side"] == "LONG" else (op["sl"] - op["entry"])) * op["qty"]) for op in open_pos.values() if op["side"] == side) / max(eq, 1e-9) * 100.0
            if sizing_mode == "RISK_ADJ" and max_port_risk_pct > 0 and (cur_open_r + eff_r > max_port_risk_pct):
                skip_counts["open_risk"] += 1
                continue

            lev = lev_major if sym in ("BTCUSDT", "ETHUSDT") else lev_alt
            ex_not = sum(abs(op["qty"] * op["last"]) for op in open_pos.values())
            avail_m = max(0.0, eq - sum(abs(op["qty"] * op["last"]) / op["lev"] for op in open_pos.values()))
            min_not = 100.0 if sym in ("BTCUSDT", "ETHUSDT") else 20.0

            if sizing_mode == "RISK_ADJ":
                risk_usd = eq * (max(0.25, min(eff_r, 12.0)) / 100.0)
                raw_not = (risk_usd / max(sd_base, 1e-9)) * ep
                max_slot_not = (eq / max(1, max_slots)) * lev * slot_not_mult
                max_port_not = eq * lev * port_lev_cap_mult
                rem_not = max(0.0, max_port_not - ex_not)
                if raw_not > max_slot_not:
                    slot_cap_hits += 1
                notl = min(raw_not, max_slot_not, rem_not)
                if notl < eq * 0.03:
                    skip_counts["slot_cap"] += 1
                    continue
                qty = notl / ep
                mrg = notl / max(1.0, lev)
            elif sizing_mode == "EQUAL_NOTIONAL":
                notl = min(eq * (eq_notional_pct / 100.0), max(0.0, eq * lev * port_lev_cap_mult - ex_not))
                qty = notl / ep
                mrg = notl / max(1.0, lev)
            else:  # FIXED_MARGIN: fixed % of equity as margin * lev
                mrg_target = eq * (1.0 / max(1, max_slots)) * 0.90
                mrg = min(mrg_target, avail_m * 0.92)
                notl = mrg * lev
                qty = notl / ep

            if notl < min_not:
                rq = min_not / ep
                if sizing_mode == "RISK_ADJ" and (sd_base * rq / max(eq, 1e-9)) * 100.0 <= min(eff_r * 1.35, 6.5) and (min_not / lev) <= avail_m * 0.92:
                    qty, notl, mrg = rq, min_not, min_not / lev
                else:
                    skip_counts["min_not"] += 1
                    continue
            if mrg > avail_m * 0.92:
                mrg = avail_m * 0.90; notl = mrg * lev; qty = notl / ep
                if notl < min_not:
                    skip_counts["margin"] += 1
                    continue

            tp_px = max(0.0, ep - short_hard_tp_r * sd_base) if (side == "SHORT" and kind == "TR") else 0.0
            actual_risk_usd = qty * sd_base
            notl_ratios.append(notl / max(eq, 1e-9) * 100.0)
            open_pos[sym] = {
                "sym": sym, "side": side, "kind": kind, "lev": lev, "entry": ep, "ie": ep, "qty": qty, "iq": qty,
                "sl": sizing_sl, "sd": sd_base, "tp": tp_px, "risk_usd": actual_risk_usd,
                "be": False, "stepped": False, "pyr": False,
                "best": ep, "fee": notl * fee_open, "funding": 0.0, "open_ts": t, "last": ep,
            }
            opened_today += 1

        upnl = sum((((op["last"] - op["entry"]) if op["side"] == "LONG" else (op["entry"] - op["last"])) * op["qty"] - op["fee"] - op["funding"]) for op in open_pos.values())
        day_eq = max(10.0, eq + upnl)
        deq[bs._date_str(t)] = day_eq
        eq_hist.append(day_eq)

    return deq, trades, {
        "liqs": liqs,
        "worst_tr_pct": round(worst_trade_pct, 2),
        "avg_notl_pct": round(float(np.mean(notl_ratios)), 1) if notl_ratios else 0.0,
        "slot_cap_hits": slot_cap_hits,
        "skips": skip_counts,
        **sxp._side_pnl_breakdown(trades),
    }


# ---------------------------------------------------------------------------
# 2. GOLD & SILVER 4h+1D V3.4 SIZING SIMULATOR
# ---------------------------------------------------------------------------
def sim_gold_sizing(
    prepped: Dict[str, Dict[str, Any]],
    cap: float,
    sy: int,
    ey: int,
    use_min_lot: bool = True,
    cfg: Optional[Dict[str, Any]] = None,
    fee_mult: float = 1.0,
) -> Tuple[Dict[str, float], List[Dict[str, Any]], Dict[str, Any]]:
    cfg = cfg or {}
    fee_side = 0.00008 * fee_mult
    bar_ms = 4 * 3600 * 1000
    all_ts = sorted({int(t) for d in prepped.values() for t in d["ts"] if sy <= bs._year_of(int(t)) <= ey})
    eq = float(cap)
    peak_eq = float(cap)
    open_pos: Dict[str, Dict[str, Any]] = {}
    cd_until: Dict[str, int] = {}
    trades: List[Dict[str, Any]] = []
    deq: Dict[str, float] = {}

    risk_tr_l = float(cfg.get("risk_tr_l", 2.5))
    risk_mr_l = float(cfg.get("risk_mr_l", 2.5))
    risk_mr_s = float(cfg.get("risk_mr_s", 2.5))
    max_lev = float(cfg.get("max_lev", 8.0))
    hawk_scale = float(cfg.get("hawk_scale", 0.60))
    pyr_frac = float(cfg.get("pyr_frac", 1.0))
    slot_not_mult = float(cfg.get("slot_not_mult", 1.5))
    port_lev_mult = float(cfg.get("port_lev_mult", 1.05))
    dd_gov = cfg.get("dd_gov", None)
    conv_mode = str(cfg.get("conv_mode", ""))  # C5_ADX | CHOP_LOW
    sizing_mode = str(cfg.get("sizing_mode", "RISK_ADJ"))  # RISK_ADJ | EQUAL_NOTIONAL
    dml_cap = float(cfg.get("dml_cap", 6.0))
    min_lot_corridor = bool(cfg.get("min_lot_corridor", True))

    worst_trade_pct = 0.0
    notl_ratios: List[float] = []
    skip_min_lot = 0
    skip_risk = 0
    min_lot_bumped = 0

    for t in all_ts:
        closed_syms = set()
        for sym in list(open_pos.keys()):
            d = prepped[sym]; idx = d["ts_map"].get(t)
            if idx is None or idx < 65: continue
            p = open_pos[sym]; bo, bh, bl, bc = d["o"][idx], d["h"][idx], d["l"][idx], d["c"][idx]
            atr_v = d["atr"][idx]; side, kind = p["side"], p["kind"]
            days_h = (t - p["open_ts"]) / 86_400_000.0
            ex = None; rsn = None

            if side == "LONG" and bl <= p["sl"]:
                ex = min(bo, p["sl"]); rsn = "HARD_SL"
            elif side == "SHORT" and bh >= p["sl"]:
                ex = max(bo, p["sl"]); rsn = "HARD_SL"
            elif side == "LONG" and kind == "TR" and d["htf_bear"][idx]:
                ex = bc; rsn = "1D_BEAR"
            elif side == "LONG" and kind == "MR" and (bc > d["ema4"][idx] or d["rsi2"][idx] > 75.0 or days_h >= 3.0):
                ex = bc; rsn = "MR_LONG_EXIT"
            elif side == "SHORT" and kind == "MR" and (bc < d["ema4"][idx] or d["rsi2"][idx] < 25.0 or days_h >= 3.0):
                ex = bc; rsn = "MR_SHORT_EXIT"

            if ex is not None:
                eq_before = eq
                gross = ((ex - p["entry"]) * p["qty"]) if side == "LONG" else ((p["entry"] - ex) * p["qty"])
                net_rem = gross - p["fee"] - abs(p["qty"] * ex) * fee_side
                eq = max(10.0, eq + net_rem)
                tr_pct = (net_rem / max(eq_before, 10.0)) * 100.0
                if tr_pct < worst_trade_pct: worst_trade_pct = tr_pct
                trades.append({"sym": sym, "side": side, "kind": kind, "close_year": bs._year_of(t), "pnl_usd": net_rem, "reason": rsn})
                if rsn == "HARD_SL" and net_rem < 0:
                    cd_until[sym] = t + 2 * bar_ms
                del open_pos[sym]; closed_syms.add(sym); continue

            if kind == "TR" and side == "LONG":
                p["best"] = max(p["best"], bh, bc)
                if not p["be"] and bh >= p["ie"] + 1.5 * p["sd"]:
                    p["sl"] = max(p["sl"], p["ie"] + 0.15 * p["sd"]); p["be"] = True
                if p["be"] and not p["pyr"] and pyr_frac > 0.0 and bh >= p["ie"] + 2.0 * p["sd"]:
                    ppx = max(bo, p["ie"] + 2.0 * p["sd"])
                    tot_not = sum(abs(op["qty"] * op["last"]) for op in open_pos.values())
                    add_q = min(p["iq"] * pyr_frac, max(0.0, eq * max_lev * port_lev_mult - tot_not) / max(ppx, 1e-9))
                    if use_min_lot:
                        spec = bot_mt5_bridge.get_mt5_contract_spec(sym, "GOLD")
                        su = float(spec["lot_step"]) * float(spec["contract_size"])
                        mu = float(spec["min_lot"]) * float(spec["contract_size"])
                        add_q = math.floor((add_q + 1e-9) / su) * su
                        if add_q < mu: add_q = 0.0
                    if add_q > 0:
                        used_bm = sum(abs(op["qty"] * op["last"]) / 20.0 for op in open_pos.values())
                        if (add_q * ppx / 20.0) <= max(0.0, (eq - used_bm) * 0.92):
                            nq = p["qty"] + add_q; p["entry"] = (p["entry"] * p["qty"] + ppx * add_q) / nq
                            p["qty"] = nq; p["fee"] += add_q * ppx * fee_side
                            p["sl"] = max(p["sl"], p["ie"] + 0.25 * p["sd"]); p["pyr"] = True
                if (p["best"] - p["ie"]) >= 4.0 * p["sd"]:
                    csl = min(p["best"] - 5.0 * atr_v, bc * 0.998)
                    if csl > p["sl"]: p["sl"] = csl
            p["last"] = bc

        cur_eq_mtm = max(10.0, eq + sum((((op["last"] - op["entry"]) if op["side"] == "LONG" else (op["entry"] - op["last"])) * op["qty"] - op["fee"]) for op in open_pos.values()))
        if cur_eq_mtm > peak_eq: peak_eq = cur_eq_mtm
        cur_dd_pct = ((cur_eq_mtm / max(peak_eq, 1e-9)) - 1.0) * 100.0
        dyn_mult = 1.0
        if dd_gov:
            for th, mult in sorted(dd_gov, key=lambda x: x[0], reverse=True):
                if cur_dd_pct <= th: dyn_mult = min(dyn_mult, float(mult))

        cands = []
        for sym, d in prepped.items():
            if sym in open_pos or sym in closed_syms: continue
            idx = d["ts_map"].get(t)
            if idx is None or idx < 65 or cd_until.get(sym, 0) > t: continue
            bh, bl, bc = d["h"][idx], d["l"][idx], d["c"][idx]
            atr_v = d["atr"][idx]; c5_now, c5_prev = int(d["c5_b"][idx]), int(d["c5_b"][idx - 1])
            lm = hawk_scale if (d.get("hawkish") is not None and d["hawkish"][idx]) else 1.0
            ext_e20_g = (bc - d["ema20"][idx]) / max(atr_v, 1e-9)
            chop_v = float(d["chop14"][idx])
            adx_v = float(d["adx"][idx])
            cm = 1.0
            if conv_mode == "C5_ADX":
                if c5_now >= 5 and adx_v >= 28.0: cm = 1.25
                elif c5_now == 4 and adx_v < 20.0: cm = 0.80
            elif conv_mode == "CHOP_LOW":
                if chop_v < 45.0: cm = 1.25
                elif chop_v > 53.0: cm = 0.80

            if d["htf_bull"][idx] and d["wk_bull"][idx] and c5_now >= 4 and c5_prev < 4 and chop_v < 58.0 and ext_e20_g <= 2.5:
                cands.append((100.0 + adx_v, sym, "LONG", "TR", bc, 2.0 * atr_v, risk_tr_l * dyn_mult * cm, lm))
            elif d["htf_bull"][idx] and d["wk_bull"][idx] and d["rsi2"][idx] < 15.0 and d["crsi"][idx] < 22.0 and d["ibs"][idx] <= 0.30:
                cands.append((80.0 + (15.0 - d["rsi2"][idx]), sym, "LONG", "MR", bc, 2.5 * atr_v, risk_mr_l * dyn_mult, lm))
            elif d["htf_bear"][idx] and d["wk_bear"][idx] and d["rsi2"][idx] > 88.0 and d["ibs"][idx] >= 0.70:
                cands.append((float(d["rsi2"][idx]), sym, "SHORT", "MR", bc, 2.5 * atr_v, risk_mr_s * dyn_mult, 1.0))

        cands.sort(key=lambda x: x[0], reverse=True)
        for _, sym, side, kind, ep, sd_base, eff_r, lm in cands:
            if sym in open_pos or len(open_pos) >= 2: continue
            sizing_sl = (ep - sd_base) if side == "LONG" else (ep + sd_base)
            ex_not = sum(abs(op["qty"] * op["last"]) for op in open_pos.values())
            cur_r = sum(max(0.0, ((op["entry"] - op["sl"]) if op["side"] == "LONG" else (op["sl"] - op["entry"])) * op["qty"]) for op in open_pos.values())
            avail_m = max(0.0, eq - sum(abs(op["qty"] * op["last"]) / 20.0 for op in open_pos.values()))

            if sizing_mode == "RISK_ADJ":
                risk_usd = eq * (max(0.25, min(eff_r, 10.0)) / 100.0) * lm
                raw_not = (risk_usd / max(sd_base, 1e-9)) * ep
                max_slot_not = (eq / 2.0) * max_lev * slot_not_mult * lm
                rem_not = max(0.0, eq * max_lev * port_lev_mult - ex_not)
                notl = min(raw_not, max_slot_not, rem_not)
                if notl < eq * 0.03:
                    skip_risk += 1
                    continue
                qty = notl / ep
                mrg = notl / max(1.0, max_lev)
            else:  # EQUAL_NOTIONAL (split 50% equity * max_lev per slot)
                notl = min(eq * 0.50 * max_lev * lm * 0.70, max(0.0, eq * max_lev * port_lev_mult - ex_not))
                qty = notl / ep
                mrg = notl / max(1.0, max_lev)

            if use_min_lot:
                mt5_info = bot_mt5_bridge.compute_mt5_lots(sym, qty, "GOLD")
                was_below = float(mt5_info["raw_lots"]) < float(mt5_info["min_lot"])
                if not min_lot_corridor and was_below:
                    skip_min_lot += 1
                    continue
                acct_s = {"mode": "LIVE", "exchange": "EXNESS_CFD", "mt5_bridge": {"configured": True}, "daily_max_loss_pct": dml_cap, "max_slots": 2}
                ok_g, qty, notl, mrg, _ = bot_engine._apply_exchange_minimum_guard(
                    acct=acct_s, exec_mode="LIVE", sym=sym, strat_market="GOLD",
                    live_p=ep, sl_ref=sizing_sl, eq_now=eq, risk_pct=eff_r, max_lev=max_lev, usable_margin=avail_m * 0.92,
                    qty=qty, notional_usd=notl, margin_usd=mrg,
                    current_open_risk_pct=(cur_r / max(eq, 1e-9)) * 100.0, existing_notional=ex_not, daily_max_loss_pct=dml_cap, max_slots=2,
                )
                if not ok_g:
                    skip_min_lot += 1
                    continue
                if was_below:
                    min_lot_bumped += 1
            if qty <= 0: continue
            notl_ratios.append(notl / max(eq, 1e-9) * 100.0)
            open_pos[sym] = {
                "sym": sym, "side": side, "kind": kind, "entry": ep, "ie": ep, "qty": qty, "iq": qty,
                "sl": sizing_sl, "sd": sd_base, "be": False, "pyr": False, "best": ep, "fee": notl * fee_side, "open_ts": t, "last": ep,
            }
        upnl = sum((((op["last"] - op["entry"]) if op["side"] == "LONG" else (op["entry"] - op["last"])) * op["qty"] - op["fee"]) for op in open_pos.values())
        deq[bs._date_str(t)] = max(10.0, eq + upnl)
    return deq, trades, {
        "worst_tr_pct": round(worst_trade_pct, 2),
        "avg_notl_pct": round(float(np.mean(notl_ratios)), 1) if notl_ratios else 0.0,
        "skip_min_lot": skip_min_lot,
        "skip_risk": skip_risk,
        "min_lot_bumped": min_lot_bumped,
        **sxp._side_pnl_breakdown(trades),
    }


# ---------------------------------------------------------------------------
# 3. US STOCKS 1D V3.4 SIZING SIMULATOR (Exness 104 · Exact V3.4 Rules)
# ---------------------------------------------------------------------------
def sim_us_sizing(
    prepped: Dict[str, Dict[str, Any]],
    spy_reg: Dict[int, Dict[str, Any]],
    cap: float,
    sy: int,
    ey: int,
    use_min_lot: bool = True,
    cfg: Optional[Dict[str, Any]] = None,
    fee_mult: float = 1.0,
) -> Tuple[Dict[str, float], List[Dict[str, Any]], Dict[str, Any]]:
    cfg = cfg or {}
    fee_side = 0.0001 * fee_mult
    exness_skip_etfs = bot_engine._EXNESS_UNSUPPORTED_US_ETFS

    long_risk = float(cfg.get("long_risk", 3.0))
    max_lev = float(cfg.get("max_lev", 2.0))
    max_slots = int(cfg.get("max_slots", 5))
    sizing_sl_atr = float(cfg.get("sizing_sl_atr", 2.5))
    hard_sl_atr = float(cfg.get("hard_sl_atr", 4.5))
    spy_vt = float(cfg.get("spy_vt", 0.16))             # 0.0 disables SPY vol targeting
    slot_not_mult = float(cfg.get("slot_not_mult", 1.5))
    port_lev_mult = float(cfg.get("port_lev_mult", 1.25))
    max_port_risk_pct = float(cfg.get("max_port_risk_pct", 0.0))  # Optional open-risk heat cap
    dd_gov = cfg.get("dd_gov", None)
    conv_mode = str(cfg.get("conv_mode", ""))            # RSI2_EXT | ADX_CMF | NEAR_HIGH
    sizing_mode = str(cfg.get("sizing_mode", "RISK_ADJ"))  # RISK_ADJ | EQUAL_NOTIONAL
    dml_cap = float(cfg.get("dml_cap", 6.0))

    spy = prepped["SPY"]
    spy_dates = [(bs._date_str(int(t)), int(t)) for t in spy["ts"] if sy <= bs._year_of(int(t)) <= ey]
    eq = float(cap); peak_eq = float(cap); open_pos = {}; cd_idx = {}; p_in = []; p_out = {}
    trades = []; deq = {}; worst_trade_pct = 0.0
    notl_ratios: List[float] = []
    skip_min_lot = 0
    skip_slot = 0
    skip_heat = 0
    slot_cap_hits = 0

    for day_i, (dstr, t) in enumerate(spy_dates):
        for sym, rsn in list(p_out.items()):
            if sym not in open_pos: continue
            d = prepped[sym]; idx = d["date_map"].get(dstr)
            if idx is None: continue
            p = open_pos[sym]; ex = d["o"][idx]; eq_b = eq
            net = (ex - p["entry"]) * p["qty"] - p["fee"] - abs(p["qty"] * ex) * fee_side
            eq = max(10.0, eq + net)
            worst_trade_pct = min(worst_trade_pct, (net / max(eq_b, 10.0)) * 100.0)
            trades.append({"sym": sym, "side": "LONG", "kind": "MR", "close_year": bs._year_of(t), "pnl_usd": net, "reason": rsn})
            if net < 0 and "SL" in rsn: cd_idx[sym] = day_i + 1
            del open_pos[sym]
        p_out.clear()

        p_in.sort(key=lambda x: x["score"], reverse=True)
        opened_today = set()
        for po in p_in:
            sym = po["sym"]
            if sym in open_pos or len(open_pos) >= max_slots:
                skip_slot += 1
                continue
            d = prepped[sym]; idx = d["date_map"].get(dstr)
            if idx is None: continue
            bo, bh, bl, bc = d["o"][idx], d["h"][idx], d["l"][idx], d["c"][idx]
            if bo <= 0 or po["sig_c"] <= 0: continue
            gap = (bo / po["sig_c"]) - 1.0
            if gap < -0.05 or gap > 0.01: continue
            ssl = round(bo - sizing_sl_atr * po["sig_atr"], 2)
            hsl = round(bo - hard_sl_atr * po["sig_atr"], 2)
            if ssl <= 0 or hsl <= 0: continue

            ex_not = sum(abs(o["qty"] * o["last"]) for o in open_pos.values())
            cur_r_pct = sum(max(0.0, (o["entry"] - o["ssl"]) * o["qty"]) for o in open_pos.values()) / max(eq, 1e-9) * 100.0
            if max_port_risk_pct > 0 and (cur_r_pct + po["eff_r"] > max_port_risk_pct):
                skip_heat += 1
                continue
            avail_m = max(0.0, eq - ex_not / 5.0)

            if sizing_mode == "RISK_ADJ":
                risk_usd = eq * (max(0.25, min(po["eff_r"], 12.0)) / 100.0)
                raw_not = (risk_usd / max(bo - ssl, 1e-9)) * bo
                max_slot_not = (eq / max(1, max_slots)) * max_lev * slot_not_mult
                rem_not = max(0.0, eq * max_lev * port_lev_mult - ex_not)
                if raw_not > max_slot_not:
                    slot_cap_hits += 1
                notl = min(raw_not, max_slot_not, rem_not)
                if notl < eq * 0.03:
                    skip_slot += 1
                    continue
                qty = notl / bo
                mrg = notl / max(1.0, max_lev)
            else:  # EQUAL_NOTIONAL
                notl = min((eq * max_lev * 0.90) / max(1, max_slots), max(0.0, eq * max_lev * port_lev_mult - ex_not))
                qty = notl / bo
                mrg = notl / max(1.0, max_lev)

            if use_min_lot:
                acct_s = {"mode": "LIVE", "exchange": "EXNESS_CFD", "mt5_bridge": {"configured": True}, "daily_max_loss_pct": dml_cap, "max_slots": max_slots}
                ok_g, qty, notl, mrg, _ = bot_engine._apply_exchange_minimum_guard(
                    acct=acct_s, exec_mode="LIVE", sym=sym, strat_market="US_STOCK",
                    live_p=bo, sl_ref=ssl, eq_now=eq, risk_pct=po["eff_r"], max_lev=max_lev, usable_margin=avail_m * 0.92,
                    qty=qty, notional_usd=notl, margin_usd=mrg,
                    current_open_risk_pct=cur_r_pct, existing_notional=ex_not, daily_max_loss_pct=dml_cap, max_slots=max_slots,
                )
                if not ok_g:
                    skip_min_lot += 1
                    continue
            if qty <= 0: continue
            notl_ratios.append(notl / max(eq, 1e-9) * 100.0)
            open_pos[sym] = {"sym": sym, "entry": bo, "qty": qty, "ssl": ssl, "hsl": hsl, "fee": notl * fee_side, "open_ts": t, "last": bc}
            opened_today.add(sym)
            if bl <= hsl:
                eq_b = eq; net = (hsl - bo) * qty - open_pos[sym]["fee"] - abs(qty * hsl) * fee_side
                eq = max(10.0, eq + net); worst_trade_pct = min(worst_trade_pct, (net / max(eq_b, 10.0)) * 100.0)
                trades.append({"sym": sym, "side": "LONG", "kind": "MR", "close_year": bs._year_of(t), "pnl_usd": net, "reason": "SAME_BAR_SL"})
                cd_idx[sym] = day_i + 1; del open_pos[sym]; continue
            if idx > 0 and bc > d["h"][idx - 1]:
                p_out[sym] = "MR_EXIT"
        p_in = []

        for sym in list(open_pos.keys()):
            if sym in opened_today: continue
            d = prepped[sym]; idx = d["date_map"].get(dstr)
            if idx is None: continue
            p = open_pos[sym]; bo, bh, bl, bc = d["o"][idx], d["h"][idx], d["l"][idx], d["c"][idx]
            days_h = (t - p["open_ts"]) / 86_400_000.0
            if bl <= p["hsl"]:
                ex = min(bo, p["hsl"]); eq_b = eq
                net = (ex - p["entry"]) * p["qty"] - p["fee"] - abs(p["qty"] * ex) * fee_side
                eq = max(10.0, eq + net); worst_trade_pct = min(worst_trade_pct, (net / max(eq_b, 10.0)) * 100.0)
                trades.append({"sym": sym, "side": "LONG", "kind": "MR", "close_year": bs._year_of(t), "pnl_usd": net, "reason": "HARD_SL"})
                if net < 0: cd_idx[sym] = day_i + 1
                del open_pos[sym]; continue
            p["last"] = bc
            if idx > 0 and bc > d["h"][idx - 1]:
                p_out[sym] = "MR_EXIT"
            elif days_h >= 16.0:
                p_out[sym] = "TIME_EXIT"

        cur_eq_mtm = max(10.0, eq + sum(((o["last"] - o["entry"]) * o["qty"] - o["fee"]) for o in open_pos.values()))
        if cur_eq_mtm > peak_eq: peak_eq = cur_eq_mtm
        cur_dd_pct = ((cur_eq_mtm / max(peak_eq, 1e-9)) - 1.0) * 100.0
        dyn_mult = 1.0
        if dd_gov:
            for th, mult in sorted(dd_gov, key=lambda x: x[0], reverse=True):
                if cur_dd_pct <= th: dyn_mult = min(dyn_mult, float(mult))

        sreg = spy_reg.get(t, {"is_bull": False, "ema50_up": True, "ann_vol_20": 0.14})
        svol = float(sreg["ann_vol_20"])
        vol_mult = (min(1.0, max(0.45, spy_vt / svol)) if svol > spy_vt else 1.0) if spy_vt > 0.0 else 1.0

        if sreg["is_bull"] and sreg["ema50_up"]:
            for sym, d in prepped.items():
                if sym == "SPY" or sym in exness_skip_etfs or sym in open_pos or cd_idx.get(sym, -1) >= day_i: continue
                idx = d["date_map"].get(dstr)
                if idx is None or idx < 205: continue
                bc, m2 = d["c"][idx], d["ma200"][idx]
                if not np.isfinite(m2) or bc <= m2 or d["ema50"][idx] <= m2 or bc <= d["ema50"][idx]: continue
                rsi2_v, crsi_v, cmf_v, adx_v = d["rsi2"][idx], d["crsi"][idx], d["cmf"][idx], d["adx"][idx]
                if rsi2_v < 20.0 and crsi_v < 18.0 and cmf_v > 0.0 and adx_v >= 22.0 and d["atr_pct"][idx] <= 0.050:
                    h252 = d["h252"][idx] if np.isfinite(d["h252"][idx]) and d["h252"][idx] > 0 else bc
                    near_h = max(0.0, min(1.0, bc / h252))
                    cm = 1.0
                    if conv_mode == "RSI2_EXT":
                        if rsi2_v < 7.0 and crsi_v < 10.0: cm = 1.30
                        elif rsi2_v > 14.0: cm = 0.75
                    elif conv_mode == "ADX_CMF":
                        if adx_v >= 30.0 and cmf_v >= 0.12: cm = 1.25
                        elif adx_v < 25.0: cm = 0.80
                    elif conv_mode == "NEAR_HIGH":
                        if near_h >= 0.90: cm = 1.25
                        elif near_h < 0.75: cm = 0.75
                    p_in.append({"score": 100.0 + near_h * 50.0, "sym": sym, "sig_c": bc, "sig_atr": d["atr"][idx], "eff_r": long_risk * vol_mult * dyn_mult * cm})

        upnl = sum(((o["last"] - o["entry"]) * o["qty"] - o["fee"]) for o in open_pos.values())
        deq[dstr] = max(10.0, eq + upnl)
    return deq, trades, {
        "worst_tr_pct": round(worst_trade_pct, 2),
        "avg_notl_pct": round(float(np.mean(notl_ratios)), 1) if notl_ratios else 0.0,
        "slot_cap_hits": slot_cap_hits,
        "skip_min_lot": skip_min_lot,
        "skip_slot": skip_slot,
        "skip_heat": skip_heat,
    }


def main() -> None:
    CAP_GOLD, CAP_CRYPTO, CAP_US = 1250.00, 1520.39, 770.98
    CAP_TOTAL = round(CAP_GOLD + CAP_CRYPTO + CAP_US, 2)

    print("[Prep] Verifying indicator parity & loading 6Y cached market data...")
    bs.verify_indicator_parity()
    gd, cd, ud = bs.ensure_market_cache(bs.DEFAULT_CACHE_DIR, refresh=False)
    md, fd = bs.ensure_v3_aux_cache(bs.DEFAULT_CACHE_DIR, list(cd["symbols"].keys()), refresh=False)

    paxg = {"XAUUSD": bs.prepare_gold_symbol("XAUUSD", gd["PAXG_4h"], gd["PAXG_1D"], macro_data=md)}
    sep._enrich_gold(paxg, {"XAUUSD": gd["PAXG_4h"]}, {"XAUUSD": gd["PAXG_1D"]})
    sxp.enrich_exit_features(paxg); ssl.enrich_sl_features(paxg)

    gcsi = {
        "XAUUSD": bs.prepare_gold_symbol("XAUUSD", gd["XAUUSD_4h"], gd["XAUUSD_1D"], macro_data=md),
        "XAGUSD": bs.prepare_gold_symbol("XAGUSD", gd["XAGUSD_4h"], gd["XAGUSD_1D"], macro_data=md),
    }
    sep._enrich_gold(gcsi, {"XAUUSD": gd["XAUUSD_4h"], "XAGUSD": gd["XAGUSD_4h"]}, {"XAUUSD": gd["XAUUSD_1D"], "XAGUSD": gd["XAGUSD_1D"]})
    sxp.enrich_exit_features(gcsi); ssl.enrich_sl_features(gcsi)

    crypto_prep, btc_reg, btc_vol10 = bs.prepare_crypto_universe(cd["symbols"], funding_data=fd)
    sep._enrich_crypto(crypto_prep, cd["symbols"]); sxp.enrich_exit_features(crypto_prep); ssl.enrich_sl_features(crypto_prep)

    us_prep, spy_reg = bs.prepare_us_universe(ud["symbols"])
    sep._enrich_us(us_prep, ud["symbols"]); sxp.enrich_exit_features(us_prep); ssl.enrich_sl_features(us_prep)

    results: Dict[str, Any] = {
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "capital_live": {"gold": CAP_GOLD, "crypto": CAP_CRYPTO, "us": CAP_US, "total": CAP_TOTAL},
        "crypto": [],
        "gold": [],
        "us": [],
        "portfolios": [],
    }

    # =========================================================================
    # 1. CRYPTO TOP-48 1D V3.4 POSITION SIZING AUDIT ($1,520.39 LIVE)
    # =========================================================================
    print("\n=== 1. CRYPTO TOP-48 1D V3.4 SIZING AUDIT ($1,520.39 LIVE) ===")
    crypto_tests = [
        ("C_V34_BASE (L3.0/MR3.0/S2.5 · x2/1.5 · Cap10% · VT0.55)", {}),
        # Sizing method proof
        ("C_EQUAL_NOT_20 (Equal 20% notional/slot)", {"sizing_mode": "EQUAL_NOTIONAL", "eq_notional_pct": 20.0}),
        ("C_FIXED_MARGIN (1/5 equity margin * lev)", {"sizing_mode": "FIXED_MARGIN"}),
        # Risk Multiplier / Kelly Curve
        ("C_SCALE_0.67x (L2.0/MR2.0/S1.7 · Cap8%)", {"risk_l_tr": 2.0, "risk_l_mr": 2.0, "risk_s_tr": 1.7, "max_port_risk_pct": 8.0}),
        ("C_SCALE_0.83x (L2.5/MR2.5/S2.0 · Cap8%)", {"risk_l_tr": 2.5, "risk_l_mr": 2.5, "risk_s_tr": 2.0, "max_port_risk_pct": 8.0}),
        ("C_SCALE_1.17x (L3.5/MR3.5/S3.0 · Cap12%)", {"risk_l_tr": 3.5, "risk_l_mr": 3.5, "risk_s_tr": 3.0, "max_port_risk_pct": 12.0}),
        ("C_SCALE_1.33x (L4.0/MR4.0/S3.5 · Cap14%)", {"risk_l_tr": 4.0, "risk_l_mr": 4.0, "risk_s_tr": 3.5, "max_port_risk_pct": 14.0}),
        ("C_SCALE_1.50x (L4.5/MR4.5/S4.0 · Cap16%)", {"risk_l_tr": 4.5, "risk_l_mr": 4.5, "risk_s_tr": 4.0, "max_port_risk_pct": 16.0}),
        ("C_SCALE_1.67x (L5.0/MR5.0/S4.0 · Cap18%)", {"risk_l_tr": 5.0, "risk_l_mr": 5.0, "risk_s_tr": 4.0, "max_port_risk_pct": 18.0}),
        # Asymmetric Edge-Weighted Risk (SHORT PF 8.89 vs LONG PF 2.98!)
        ("C_ASYM_S3.0 (L3.0/MR3.0/S3.0 · Equal L/S)", {"risk_s_tr": 3.0}),
        ("C_ASYM_S3.5 (L3.0/MR3.0/S3.5 · Boost Short)", {"risk_s_tr": 3.5, "max_port_risk_pct": 12.0}),
        ("C_ASYM_S4.0 (L3.0/MR3.0/S4.0 · Strong Short)", {"risk_s_tr": 4.0, "max_port_risk_pct": 12.0}),
        ("C_ASYM_MR2.0 (L3.0/MR2.0/S2.5 · Lower MR)", {"risk_l_mr": 2.0}),
        ("C_ASYM_MR3.5 (L3.0/MR3.5/S3.0 · Higher MR+S)", {"risk_l_mr": 3.5, "risk_s_tr": 3.0}),
        ("C_ASYM_S3.5_L2.5 (Lower Long, Boost Short)", {"risk_l_tr": 2.5, "risk_l_mr": 2.5, "risk_s_tr": 3.5}),
        ("C_ASYM_S4.0_L2.5_M2.5 (Balanced Edge)", {"risk_l_tr": 2.5, "risk_l_mr": 2.5, "risk_s_tr": 4.0, "max_port_risk_pct": 12.0}),
        ("C_ALT_0.75x (Majors 100%, Alt 75% risk)", {"alt_risk_mult": 0.75, "alt_scope": "NON_MAJOR"}),
        ("C_ALT_NONBC_0.7x (BC 100%, NonBC 70% risk)", {"alt_risk_mult": 0.70, "alt_scope": "NON_BC"}),
        # Leverage & Liquidation Check
        ("C_LEV_3/2 (x3 Major / x2 Alt)", {"lev_major": 3.0, "lev_alt": 2.0}),
        ("C_LEV_3/2.5 (x3 Major / x2.5 Alt)", {"lev_major": 3.0, "lev_alt": 2.5}),
        ("C_LEV_2/2 (x2 Major / x2 Alt)", {"lev_major": 2.0, "lev_alt": 2.0}),
        # Slot Geometry & Open-Risk Heat Cap
        ("C_SLOTS_4 (4 slots · Cap10%)", {"max_slots": 4}),
        ("C_SLOTS_6 (6 slots · Cap12%)", {"max_slots": 6, "max_port_risk_pct": 12.0}),
        ("C_SLOTS_7 (7 slots · Cap12%)", {"max_slots": 7, "max_port_risk_pct": 12.0}),
        ("C_SLOTS_6_R2.5 (6 slots · R2.5/2.5 · Cap10%)", {"max_slots": 6, "risk_l_tr": 2.5, "risk_l_mr": 2.5, "risk_s_tr": 2.5, "max_port_risk_pct": 10.0}),
        ("C_CAP_8% (Tight Heat Cap 8%)", {"max_port_risk_pct": 8.0}),
        ("C_CAP_12% (Looser Heat Cap 12%)", {"max_port_risk_pct": 12.0}),
        ("C_CAP_15% (Loose Heat Cap 15%)", {"max_port_risk_pct": 15.0}),
        ("C_SLOTCAP_2.0x (slot_not_mult=2.0)", {"slot_not_mult": 2.0}),
        ("C_SLOTCAP_1.0x (slot_not_mult=1.0)", {"slot_not_mult": 1.0}),
        ("C_MAXNEW_3 (3 new trades/day)", {"max_new_per_day": 3}),
        # BTC Vol-Targeting & Dynamic Risk
        ("C_VT_OFF (No BTC Vol-Targeting)", {"btc_vt": 0.0}),
        ("C_VT_0.45 (Tighter VT 45%)", {"btc_vt": 0.45}),
        ("C_VT_0.70 (Looser VT 70%)", {"btc_vt": 0.70}),
        ("C_VT_0.85 (Light VT 85%)", {"btc_vt": 0.85}),
        # Pyramid Fraction
        ("C_PYR_0.0 (No Pyramid)", {"pyr_frac_l": 0.0, "pyr_frac_s": 0.0}),
        ("C_PYR_0.75 (Bigger PYR 0.75x)", {"pyr_frac_l": 0.75, "pyr_frac_s": 0.75}),
        ("C_PYR_1.0 (Full PYR 1.0x)", {"pyr_frac_l": 1.0, "pyr_frac_s": 1.0}),
        ("C_PYR_S1.0_L0.5 (Boost Short PYR 1.0x)", {"pyr_frac_l": 0.5, "pyr_frac_s": 1.0}),
        # DD Governor, Equity MA & Conviction
        ("C_DDGOV_12/22 (DD-12%→0.70x, -22%→0.45x)", {"dd_gov": [(-12, 0.70), (-22, 0.45)]}),
        ("C_DDGOV_15/25 (DD-15%→0.75x, -25%→0.50x)", {"dd_gov": [(-15, 0.75), (-25, 0.50)]}),
        ("C_EQMA_60 (Eq<MA60 → 0.65x)", {"eq_ma_len": 60, "eq_ma_mult": 0.65}),
        ("C_CONV_KER_VOL (KER+Vol tiered sizing)", {"conv_mode": "KER_VOL"}),
        ("C_CONV_LOW_ATR (Low-ATR tiered sizing)", {"conv_mode": "LOW_ATR"}),
        ("C_CONV_FUND (Funding-edge tiered sizing)", {"conv_mode": "FUND_EDGE"}),
    ]
    for label, cfg in crypto_tests:
        d6, t6, dg6 = sim_crypto_sizing(crypto_prep, btc_reg, btc_vol10, CAP_CRYPTO, 2021, 2026, cfg)
        di, ti, _ = sim_crypto_sizing(crypto_prep, btc_reg, btc_vol10, CAP_CRYPTO, 2021, 2023, cfg)
        do, to, _ = sim_crypto_sizing(crypto_prep, btc_reg, btc_vol10, CAP_CRYPTO, 2024, 2026, cfg)
        m6 = extra_metrics(CAP_CRYPTO, d6, t6, 365.0)
        mi = extra_metrics(CAP_CRYPTO, di, ti, 365.0)
        mo = extra_metrics(CAP_CRYPTO, do, to, 365.0)
        row = {
            "label": label, "cfg": cfg, **m6,
            "liqs": dg6["liqs"], "worst_tr_pct": dg6["worst_tr_pct"],
            "avg_notl_pct": dg6["avg_notl_pct"], "slot_cap_hits": dg6["slot_cap_hits"],
            "skips": dg6["skips"],
            "is_ret": mi["ret_pct"], "is_dd": mi["max_dd_pct"], "is_cal": mi["calmar"],
            "oos_ret": mo["ret_pct"], "oos_dd": mo["max_dd_pct"], "oos_cal": mo["calmar"],
        }
        results["crypto"].append(row)
        print(f"  {label:<46} | Liq={row['liqs']} | End=${row['end_eq']:>9,.0f} | CAGR={row['cagr_pct']:>+6.1f}% | DD={row['max_dd_pct']:>6.1f}% | Cal={row['calmar']:>4.2f} | Sh={row['sharpe']:>4.2f} | WR={row['wr_pct']:>4.1f}% | PF={row['pf']:>4.2f} | IS={row['is_ret']:>+6.0f}% | OOS={row['oos_ret']:>+6.0f}%")

    # =========================================================================
    # 2. GOLD & SILVER 4h+1D V3.4 POSITION SIZING AUDIT
    # =========================================================================
    print("\n=== 2. GOLD & SILVER 4h+1D V3.4 SIZING AUDIT (PAXG $1,250 / $10k & GC+SI $1,250) ===")
    gold_tests = [
        ("G_V34_BASE (R2.5 all · x8 · Hawk0.60 · PYR1.0)", {}),
        ("G_EQUAL_NOT (Equal Notional)", {"sizing_mode": "EQUAL_NOTIONAL"}),
        ("G_NO_CORRIDOR (Strict min-lot, no corridor)", {"min_lot_corridor": False}),
        # Risk/Lev Kelly Curve
        ("G_R1.5_x8 (Conservative 1.5%)", {"risk_tr_l": 1.5, "risk_mr_l": 1.5, "risk_mr_s": 1.5}),
        ("G_R2.0_x8 (Moderate 2.0%)", {"risk_tr_l": 2.0, "risk_mr_l": 2.0, "risk_mr_s": 2.0}),
        ("G_R3.0_x8 (Boost 3.0%)", {"risk_tr_l": 3.0, "risk_mr_l": 3.0, "risk_mr_s": 3.0}),
        ("G_R3.5_x8 (Aggressive 3.5%)", {"risk_tr_l": 3.5, "risk_mr_l": 3.5, "risk_mr_s": 3.5}),
        ("G_R3.0_x10 (R3.0 · x10)", {"risk_tr_l": 3.0, "risk_mr_l": 3.0, "risk_mr_s": 3.0, "max_lev": 10.0}),
        ("G_R3.5_x10 (R3.5 · x10)", {"risk_tr_l": 3.5, "risk_mr_l": 3.5, "risk_mr_s": 3.5, "max_lev": 10.0}),
        ("G_R4.0_x12 (R4.0 · x12)", {"risk_tr_l": 4.0, "risk_mr_l": 4.0, "risk_mr_s": 4.0, "max_lev": 12.0}),
        ("G_R2.5_x6 (Tighter Lev x6)", {"max_lev": 6.0}),
        ("G_R2.5_x10 (Looser Lev x10)", {"max_lev": 10.0}),
        # Asymmetric Sub-Strategy Risk (TR_L vs MR_L vs MR_S WR 72-80%!)
        ("G_ASYM_TR3.0_MR2.0_S2.0 (Boost TR_L)", {"risk_tr_l": 3.0, "risk_mr_l": 2.0, "risk_mr_s": 2.0}),
        ("G_ASYM_TR2.5_MRL1.5_S3.0 (Boost MR_S)", {"risk_tr_l": 2.5, "risk_mr_l": 1.5, "risk_mr_s": 3.0}),
        ("G_ASYM_TR3.0_MRL1.5_S2.5 (Trim MR_L)", {"risk_tr_l": 3.0, "risk_mr_l": 1.5, "risk_mr_s": 2.5}),
        ("G_ASYM_TR3.5_MRL2.0_S3.0 (Balanced Boost)", {"risk_tr_l": 3.5, "risk_mr_l": 2.0, "risk_mr_s": 3.0, "max_lev": 10.0}),
        ("G_ASYM_TR2.5_MRL2.5_S1.5 (Lower Short MR)", {"risk_mr_s": 1.5}),
        # Hawkish Macro Multiplier
        ("G_HAWK_0.40 (Stronger DXY/TNX Shield)", {"hawk_scale": 0.40}),
        ("G_HAWK_0.80 (Lighter DXY/TNX Shield)", {"hawk_scale": 0.80}),
        ("G_HAWK_1.00 (No DXY/TNX Shield)", {"hawk_scale": 1.00}),
        # Pyramid Fraction
        ("G_PYR_0.0 (No Pyramid)", {"pyr_frac": 0.0}),
        ("G_PYR_0.5 (Half Pyramid)", {"pyr_frac": 0.5}),
        ("G_PYR_1.25 (1.25x Pyramid)", {"pyr_frac": 1.25}),
        ("G_PYR_1.50 (1.50x Pyramid)", {"pyr_frac": 1.50}),
        # DD Gov & Conviction
        ("G_DDGOV_12/20 (DD-12%→0.7x, -20%→0.5x)", {"dd_gov": [(-12, 0.70), (-20, 0.50)]}),
        ("G_CONV_C5_ADX (5/5 + ADX≥28 boost)", {"conv_mode": "C5_ADX"}),
        ("G_CONV_CHOP (CHOP<45 boost)", {"conv_mode": "CHOP_LOW"}),
    ]
    for label, cfg in gold_tests:
        d1250, t1250, dg1 = sim_gold_sizing(paxg, CAP_GOLD, 2021, 2026, True, cfg)
        d10k, t10k, dg10 = sim_gold_sizing(paxg, 10000.0, 2021, 2026, False, cfg)
        dgs, tgs, dgg = sim_gold_sizing(gcsi, CAP_GOLD, 2025, 2026, True, cfg)
        m1 = extra_metrics(CAP_GOLD, d1250, t1250, 365.0)
        m10 = extra_metrics(10000.0, d10k, t10k, 365.0)
        mgs = extra_metrics(CAP_GOLD, dgs, tgs, 365.0)
        row = {
            "label": label, "cfg": cfg,
            "live_cagr": m1["cagr_pct"], "live_dd": m1["max_dd_pct"], "live_cal": m1["calmar"], "live_sh": m1["sharpe"], "live_wr": m1["wr_pct"], "live_pf": m1["pf"], "live_trades": m1["trades"], "live_skip_ml": dg1["skip_min_lot"], "live_bumped": dg1["min_lot_bumped"], "live_notl": dg1["avg_notl_pct"],
            "s10k_cagr": m10["cagr_pct"], "s10k_dd": m10["max_dd_pct"], "s10k_cal": m10["calmar"], "s10k_sh": m10["sharpe"], "s10k_wr": m10["wr_pct"], "s10k_pf": m10["pf"],
            "gs_cagr": mgs["cagr_pct"], "gs_dd": mgs["max_dd_pct"], "gs_cal": mgs["calmar"], "gs_wr": mgs["wr_pct"], "gs_trades": mgs["trades"], "gs_skip_ml": dgg["skip_min_lot"],
        }
        results["gold"].append(row)
        print(f"  {label:<44} | $1.25k: {m1['cagr_pct']:>+5.1f}%/{m1['max_dd_pct']:>5.1f}%/Cal{m1['calmar']:>4.2f} (skip={dg1['skip_min_lot']},b={dg1['min_lot_bumped']}) | $10k: {m10['cagr_pct']:>+5.1f}%/{m10['max_dd_pct']:>5.1f}%/Cal{m10['calmar']:>4.2f} | GC+SI: {mgs['cagr_pct']:>+6.1f}%/{mgs['max_dd_pct']:>5.1f}%/Cal{mgs['calmar']:>4.2f}")

    # =========================================================================
    # 3. US STOCKS EXNESS-104 1D V3.4 POSITION SIZING AUDIT
    # =========================================================================
    print("\n=== 3. US STOCKS EXNESS-104 1D V3.4 SIZING AUDIT ($770.98 LIVE & $10k) ===")
    us_tests = [
        ("U_V34_BASE (R3.0 · x2 · 5 slots · SzSL2.5 · VT0.16)", {}),
        ("U_EQUAL_NOT (Equal Notional 5 slots)", {"sizing_mode": "EQUAL_NOTIONAL"}),
        # Risk/Lev Kelly Curve
        ("U_R2.0_x2 (Conservative 2.0%)", {"long_risk": 2.0}),
        ("U_R2.5_x2 (Moderate 2.5%)", {"long_risk": 2.5}),
        ("U_R3.5_x2 (R3.5 · x2)", {"long_risk": 3.5}),
        ("U_R4.0_x2 (R4.0 · x2)", {"long_risk": 4.0}),
        ("U_R3.0_x3 (R3.0 · x3)", {"long_risk": 3.0, "max_lev": 3.0}),
        ("U_R3.5_x3 (R3.5 · x3)", {"long_risk": 3.5, "max_lev": 3.0}),
        ("U_R4.0_x3 (R4.0 · x3)", {"long_risk": 4.0, "max_lev": 3.0}),
        ("U_R4.5_x3 (R4.5 · x3)", {"long_risk": 4.5, "max_lev": 3.0}),
        ("U_R5.0_x3 (R5.0 · x3)", {"long_risk": 5.0, "max_lev": 3.0}),
        ("U_R4.0_x4 (R4.0 · x4)", {"long_risk": 4.0, "max_lev": 4.0}),
        # Sizing SL Width (Keeping HardSL 4.5x ATR fixed!)
        ("U_SzSL2.0_R3.0_x2 (+25% size)", {"sizing_sl_atr": 2.0}),
        ("U_SzSL1.8_R3.0_x2 (+39% size)", {"sizing_sl_atr": 1.8}),
        ("U_SzSL2.0_R3.0_x3 (+25% size, x3)", {"sizing_sl_atr": 2.0, "max_lev": 3.0}),
        ("U_SzSL3.0_R3.0_x2 (-17% size)", {"sizing_sl_atr": 3.0}),
        # Slot Count & Notional Cap Geometry
        ("U_SLOTS_3_x2 (3 concentrated slots)", {"max_slots": 3}),
        ("U_SLOTS_4_x2 (4 slots)", {"max_slots": 4}),
        ("U_SLOTS_6_x2 (6 slots)", {"max_slots": 6}),
        ("U_SLOTS_7_x2 (7 slots)", {"max_slots": 7}),
        ("U_SLOTS_8_x3 (8 slots · x3)", {"max_slots": 8, "max_lev": 3.0}),
        ("U_SLOTCAP_2.0x (slot_not_mult=2.0)", {"slot_not_mult": 2.0}),
        ("U_SLOTCAP_2.5x_x3 (slot_not_mult=2.5 · x3)", {"slot_not_mult": 2.5, "max_lev": 3.0}),
        # SPY Vol-Targeting
        ("U_VT_OFF (No SPY Vol-Targeting)", {"spy_vt": 0.0}),
        ("U_VT_0.12 (Tighter VT 12%)", {"spy_vt": 0.12}),
        ("U_VT_0.20 (Looser VT 20%)", {"spy_vt": 0.20}),
        ("U_VT_0.24 (Light VT 24%)", {"spy_vt": 0.24}),
        # DD Gov & Conviction
        ("U_DDGOV_10/18 (DD-10%→0.7x, -18%→0.5x)", {"dd_gov": [(-10, 0.70), (-18, 0.50)]}),
        ("U_CONV_RSI2 (RSI2<7/CRSI<10 boost)", {"conv_mode": "RSI2_EXT"}),
        ("U_CONV_ADX_CMF (ADX≥30+CMF≥0.12 boost)", {"conv_mode": "ADX_CMF"}),
        ("U_CONV_52W (Near 52W High boost)", {"conv_mode": "NEAR_HIGH"}),
        ("U_R3.5_x3_CONV_RSI2 (Combined)", {"long_risk": 3.5, "max_lev": 3.0, "conv_mode": "RSI2_EXT"}),
    ]
    for label, cfg in us_tests:
        d7, t7, dg7 = sim_us_sizing(us_prep, spy_reg, CAP_US, 2021, 2026, True, cfg)
        d10, t10, dg10 = sim_us_sizing(us_prep, spy_reg, 10000.0, 2021, 2026, False, cfg)
        di, ti, _ = sim_us_sizing(us_prep, spy_reg, CAP_US, 2021, 2023, True, cfg)
        do, to, _ = sim_us_sizing(us_prep, spy_reg, CAP_US, 2024, 2026, True, cfg)
        m7 = extra_metrics(CAP_US, d7, t7, 252.0)
        m10 = extra_metrics(10000.0, d10, t10, 252.0)
        mi = extra_metrics(CAP_US, di, ti, 252.0)
        mo = extra_metrics(CAP_US, do, to, 252.0)
        row = {
            "label": label, "cfg": cfg,
            "live_cagr": m7["cagr_pct"], "live_dd": m7["max_dd_pct"], "live_cal": m7["calmar"], "live_sh": m7["sharpe"], "live_wr": m7["wr_pct"], "live_pf": m7["pf"], "live_trades": m7["trades"], "live_notl": dg7["avg_notl_pct"], "live_cap_hits": dg7["slot_cap_hits"], "live_skip_ml": dg7["skip_min_lot"], "live_skip_slot": dg7["skip_slot"], "live_worst": dg7["worst_tr_pct"],
            "s10k_cagr": m10["cagr_pct"], "s10k_dd": m10["max_dd_pct"], "s10k_cal": m10["calmar"], "s10k_sh": m10["sharpe"], "s10k_wr": m10["wr_pct"], "s10k_pf": m10["pf"], "s10k_cap_hits": dg10["slot_cap_hits"],
            "is_ret": mi["ret_pct"], "oos_ret": mo["ret_pct"],
        }
        results["us"].append(row)
        print(f"  {label:<46} | $771: {m7['cagr_pct']:>+5.1f}%/{m7['max_dd_pct']:>5.1f}%/Cal{m7['calmar']:>4.2f}/Sh{m7['sharpe']:>4.2f}/WR{m7['wr_pct']:>4.1f}% (n={m7['trades']},cap={dg7['slot_cap_hits']},sk={dg7['skip_min_lot']}) | $10k: {m10['cagr_pct']:>+5.1f}%/{m10['max_dd_pct']:>5.1f}%/Cal{m10['calmar']:>4.2f}")

    # =========================================================================
    # 4. UNIFIED 3-PILLAR PORTFOLIO FRONTIER (Testing Top Candidates!)
    # =========================================================================
    print("\n=== 4. UNIFIED 3-PILLAR PORTFOLIO SIZING PROFILES ($3,541.37 LIVE) ===")
    profiles = [
        ("V34_CURRENT (Baseline)", {}, {}, {}),
        ("OPT_A_CONSERVATIVE_MAX_SHARPE (Low DD)", {"dd_gov": [(-15, 0.75), (-25, 0.50)]}, {"risk_tr_l": 2.5, "risk_mr_l": 1.5, "risk_mr_s": 2.5}, {"long_risk": 2.5, "max_lev": 2.0}),
        ("OPT_B_BALANCED_0LIQ (Boost US+Gold+Short)", {"risk_l_tr": 3.0, "risk_l_mr": 3.0, "risk_s_tr": 3.5, "max_port_risk_pct": 12.0}, {"risk_tr_l": 3.0, "risk_mr_l": 2.0, "risk_mr_s": 2.5, "max_lev": 8.0}, {"long_risk": 3.5, "max_lev": 3.0}),
        ("OPT_C_EDGE_WEIGHTED_0LIQ (Short3.5+US4.0x3)", {"risk_l_tr": 3.0, "risk_l_mr": 3.0, "risk_s_tr": 3.5, "max_port_risk_pct": 12.0, "pyr_frac_s": 1.0}, {"risk_tr_l": 3.0, "risk_mr_l": 1.5, "risk_mr_s": 3.0, "max_lev": 10.0}, {"long_risk": 4.0, "max_lev": 3.0}),
        ("OPT_D_TURBO_0LIQ (C3.5/3.5 + G3.0 + U4.0x3)", {"risk_l_tr": 3.5, "risk_l_mr": 3.5, "risk_s_tr": 3.5, "max_port_risk_pct": 12.0}, {"risk_tr_l": 3.0, "risk_mr_l": 3.0, "risk_mr_s": 3.0, "max_lev": 10.0}, {"long_risk": 4.0, "max_lev": 3.0}),
        ("OPT_E_HIGH_GROWTH_0LIQ (C4.0/3.5 + G3.5 + U4.5x3)", {"risk_l_tr": 4.0, "risk_l_mr": 3.5, "risk_s_tr": 3.5, "max_port_risk_pct": 14.0}, {"risk_tr_l": 3.5, "risk_mr_l": 3.5, "risk_mr_s": 3.5, "max_lev": 10.0}, {"long_risk": 4.5, "max_lev": 3.0}),
    ]
    for name, c_cfg, g_cfg, u_cfg in profiles:
        dg, tg, _ = sim_gold_sizing(paxg, CAP_GOLD, 2021, 2026, True, g_cfg)
        dc, tc, dgc = sim_crypto_sizing(crypto_prep, btc_reg, btc_vol10, CAP_CRYPTO, 2021, 2026, c_cfg)
        du, tu, _ = sim_us_sizing(us_prep, spy_reg, CAP_US, 2021, 2026, True, u_cfg)
        pts = [(CAP_GOLD, dg), (CAP_CRYPTO, dc), (CAP_US, du)]
        all_tr = tg + tc + tu
        m_nr = extra_metrics(CAP_TOTAL, bs.combine_daily_curves(pts), all_tr, 365.0)
        m_r30 = extra_metrics(CAP_TOTAL, bs.simulate_monthly_rebalance(CAP_TOTAL, pts, (0.30, 0.40, 0.30)), all_tr, 365.0)
        m_rp = extra_metrics(CAP_TOTAL, bs.simulate_monthly_rebalance(CAP_TOTAL, pts, None, inv_vol_60d=True), all_tr, 365.0)

        # IS & OOS
        dgi, tgi, _ = sim_gold_sizing(paxg, CAP_GOLD, 2021, 2023, True, g_cfg)
        dci, tci, _ = sim_crypto_sizing(crypto_prep, btc_reg, btc_vol10, CAP_CRYPTO, 2021, 2023, c_cfg)
        dui, tui, _ = sim_us_sizing(us_prep, spy_reg, CAP_US, 2021, 2023, True, u_cfg)
        m_is_r30 = extra_metrics(CAP_TOTAL, bs.simulate_monthly_rebalance(CAP_TOTAL, [(CAP_GOLD, dgi), (CAP_CRYPTO, dci), (CAP_US, dui)], (0.30, 0.40, 0.30)), tgi + tci + tui, 365.0)

        dgo, tgo, _ = sim_gold_sizing(paxg, CAP_GOLD, 2024, 2026, True, g_cfg)
        dco, tco, _ = sim_crypto_sizing(crypto_prep, btc_reg, btc_vol10, CAP_CRYPTO, 2024, 2026, c_cfg)
        duo, tuo, _ = sim_us_sizing(us_prep, spy_reg, CAP_US, 2024, 2026, True, u_cfg)
        m_oo_r30 = extra_metrics(CAP_TOTAL, bs.simulate_monthly_rebalance(CAP_TOTAL, [(CAP_GOLD, dgo), (CAP_CRYPTO, dco), (CAP_US, duo)], (0.30, 0.40, 0.30)), tgo + tco + tuo, 365.0)

        # 2x Fee Stress
        dg2, tg2, _ = sim_gold_sizing(paxg, CAP_GOLD, 2021, 2026, True, g_cfg, 2.0)
        dc2, tc2, _ = sim_crypto_sizing(crypto_prep, btc_reg, btc_vol10, CAP_CRYPTO, 2021, 2026, c_cfg, 2.0)
        du2, tu2, _ = sim_us_sizing(us_prep, spy_reg, CAP_US, 2021, 2026, True, u_cfg, 2.0)
        m_2x_r30 = extra_metrics(CAP_TOTAL, bs.simulate_monthly_rebalance(CAP_TOTAL, [(CAP_GOLD, dg2), (CAP_CRYPTO, dc2), (CAP_US, du2)], (0.30, 0.40, 0.30)), tg2 + tc2 + tu2, 365.0)

        # Real 2-Slot GC+SI (2025-2026)
        dgs, tgs, _ = sim_gold_sizing(gcsi, CAP_GOLD, 2025, 2026, True, g_cfg)
        dc25, tc25, _ = sim_crypto_sizing(crypto_prep, btc_reg, btc_vol10, CAP_CRYPTO, 2025, 2026, c_cfg)
        du25, tu25, _ = sim_us_sizing(us_prep, spy_reg, CAP_US, 2025, 2026, True, u_cfg)
        m_gs_r30 = extra_metrics(CAP_TOTAL, bs.simulate_monthly_rebalance(CAP_TOTAL, [(CAP_GOLD, dgs), (CAP_CRYPTO, dc25), (CAP_US, du25)], (0.30, 0.40, 0.30)), tgs + tc25 + tu25, 365.0)

        prow = {
            "name": name, "liqs": dgc["liqs"],
            "nr": m_nr, "r30": m_r30, "rp": m_rp,
            "is_r30": m_is_r30, "oos_r30": m_oo_r30, "s2x_r30": m_2x_r30, "gcsi_r30": m_gs_r30,
        }
        results["portfolios"].append(prow)
        print(f"  {name:<48} | Liq={dgc['liqs']} | NR: ${m_nr['end_eq']:>7,.0f} ({m_nr['cagr_pct']:>+5.1f}%/{m_nr['max_dd_pct']:>5.1f}%) | R30: ${m_r30['end_eq']:>7,.0f} ({m_r30['cagr_pct']:>+5.1f}%/{m_r30['max_dd_pct']:>5.1f}%/Cal{m_r30['calmar']:>4.2f}/Sh{m_r30['sharpe']:>4.2f}) | RP60: {m_rp['cagr_pct']:>+5.1f}%/{m_rp['max_dd_pct']:>5.1f}%/Cal{m_rp['calmar']:>4.2f}")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with open(OUT_DIR / "v34_sizing_audit.json", "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)

    # Save concise Markdown report
    md = [
        "# Kiểm toán Chuyên sâu Khối lượng Vào lệnh (Position Sizing) trên **V3.4 Full-Stack Pro**",
        "",
        f"- **Thời điểm chạy (UTC)**: `{results['generated_utc']}`",
        f"- **Vốn LIVE**: Vàng `${CAP_GOLD:,.2f}` · Crypto `${CAP_CRYPTO:,.2f}` · CP Mỹ `${CAP_US:,.2f}` · **Tổng `${CAP_TOTAL:,.2f}`**",
        "",
        "## 1. Crypto Top-48 1D (`$1,520.39` LIVE)",
        "",
        "| Cấu hình | Liq | End `$` | CAGR | DD | Calmar | Sharpe | Sortino | WR | PF | Notl TB | Lỗ 1L | IS `21-23` | OOS `24-26` |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in results["crypto"]:
        md.append(f"| {r['label']} | `{r['liqs']}` | `${r['end_eq']:,.0f}` | `{r['cagr_pct']:+.1f}%` | `{r['max_dd_pct']:.1f}%` | `{r['calmar']:.2f}` | `{r['sharpe']:.2f}` | `{r['sortino']:.2f}` | `{r['wr_pct']:.1f}%` | `{r['pf']:.2f}` | `{r['avg_notl_pct']:.1f}%` | `{r['worst_tr_pct']:.1f}%` | `{r['is_ret']:+.0f}%` | `{r['oos_ret']:+.0f}%` |")

    md.extend([
        "",
        "## 2. Vàng & Bạc 4h+1D (`PAXG $1,250` / `$10k` / `GC+SI 2-Slot 25-26`)",
        "",
        "| Cấu hình | `$1.25k` CAGR / DD / Cal / WR / SkipML | `$10k` CAGR / DD / Cal / Sh | `GC+SI` CAGR / DD / Cal / WR |",
        "|---|---|---|---|",
    ])
    for r in results["gold"]:
        md.append(f"| {r['label']} | `{r['live_cagr']:+.1f}%` / `{r['live_dd']:.1f}%` / `{r['live_cal']:.2f}` / `{r['live_wr']:.1f}%` / `{r['live_skip_ml']}` | `{r['s10k_cagr']:+.1f}%` / `{r['s10k_dd']:.1f}%` / `{r['s10k_cal']:.2f}` / `{r['s10k_sh']:.2f}` | `{r['gs_cagr']:+.1f}%` / `{r['gs_dd']:.1f}%` / `{r['gs_cal']:.2f}` / `{r['gs_wr']:.1f}%` |")

    md.extend([
        "",
        "## 3. Cổ phiếu Mỹ Exness-104 1D (`$770.98` LIVE / `$10k`)",
        "",
        "| Cấu hình | `$771` CAGR / DD / Cal / Sh / WR / PF | nL / CapHit / SkipML | `$10k` CAGR / DD / Cal / Sh | IS / OOS |",
        "|---|---|---|---|---|",
    ])
    for r in results["us"]:
        md.append(f"| {r['label']} | `{r['live_cagr']:+.1f}%` / `{r['live_dd']:.1f}%` / `{r['live_cal']:.2f}` / `{r['live_sh']:.2f}` / `{r['live_wr']:.1f}%` / `{r['live_pf']:.2f}` | `{r['live_trades']}` / `{r['live_cap_hits']}` / `{r['live_skip_ml']}` | `{r['s10k_cagr']:+.1f}%` / `{r['s10k_dd']:.1f}%` / `{r['s10k_cal']:.2f}` / `{r['s10k_sh']:.2f}` | `{r['is_ret']:+.0f}%` / `{r['oos_ret']:+.0f}%` |")

    md.extend([
        "",
        "## 4. Danh mục 3 Trụ Hợp nhất (`$3,541.37` LIVE)",
        "",
        "| Hồ sơ | Liq | Không Rebal (End / CAGR / DD) | Rebal `30/40/30` (End / CAGR / DD / Cal / Sh) | RP60 (CAGR / DD / Cal) | IS / OOS (`R30`) | `2×` Phí (`R30`) | `GC+SI` (`R30`) |",
        "|---|---:|---|---|---|---|---|---|",
    ])
    for p in results["portfolios"]:
        nr, r3, rp = p["nr"], p["r30"], p["rp"]
        md.append(f"| **{p['name']}** | `{p['liqs']}` | `${nr['end_eq']:,.0f}` / `{nr['cagr_pct']:+.1f}%` / `{nr['max_dd_pct']:.1f}%` | `${r3['end_eq']:,.0f}` / `{r3['cagr_pct']:+.1f}%` / `{r3['max_dd_pct']:.1f}%` / `{r3['calmar']:.2f}` / `{r3['sharpe']:.2f}` | `{rp['cagr_pct']:+.1f}%` / `{rp['max_dd_pct']:.1f}%` / `{rp['calmar']:.2f}` | `{p['is_r30']['ret_pct']:+.0f}%` / `{p['oos_r30']['ret_pct']:+.0f}%` | `{p['s2x_r30']['cagr_pct']:+.1f}%` / `{p['s2x_r30']['max_dd_pct']:.1f}%` | `{p['gcsi_r30']['ret_pct']:+.0f}%` / `{p['gcsi_r30']['max_dd_pct']:.1f}%` |")

    with open(OUT_DIR / "v34_sizing_audit.md", "w", encoding="utf-8") as f:
        f.write("\n".join(md))
    print(f"\n[DONE] Saved report to {OUT_DIR / 'v34_sizing_audit.md'}")


if __name__ == "__main__":
    main()
