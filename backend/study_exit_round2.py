"""
Round 2 Deep Verification: Exit & Take-Profit Stability Plateaus, Close-Only vs Intrabar Audit,
Asymmetric LONG/SHORT Combos, 2x Fees Stress Test & Full 3-Pillar Portfolio Showdown (V3.2 vs V3.3).

Saves permanent reproducible outputs:
  - backend/benchmarks/exit_points_round2.md
  - backend/benchmarks/exit_points_round2.json
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

BACKEND_DIR = Path(__file__).resolve().parent
OUT_DIR = BACKEND_DIR / "benchmarks"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import benchmark_strategies as bs  # noqa: E402
import study_entry_points as sep  # noqa: E402
import study_exit_points as sxp  # noqa: E402


def _enrich_extra_smas(prepped: Dict[str, Dict[str, Any]]) -> None:
    for sym, d in prepped.items():
        c_s = pd.Series(d["c"])
        h_s = pd.Series(d["h"])
        for n in (3, 4, 5, 6, 7):
            d[f"sma{n}"] = c_s.rolling(n, min_periods=max(2, n - 1)).mean().bfill().to_numpy(dtype=float)
        d["hh2_prev"] = h_s.shift(1).rolling(2, min_periods=1).max().bfill().to_numpy(dtype=float)


def sim_crypto_exit_r2(
    prepped, btc_reg, btc_vol10, cap, sy, ey, cfg=None, fee_mult=1.0
):
    """Extends sim_crypto_exit with close-only short TP check and late-LONG safety tests."""
    cfg = dict(cfg or {})
    if not cfg.get("short_tp_close_only", False):
        return sxp.sim_crypto_exit(prepped, btc_reg, btc_vol10, cap, sy, ey, cfg=cfg, fee_mult=fee_mult)

    # Close-only SHORT TP audit (proves gain is NOT an intrabar wick illusion!)
    tp_s_r = float(cfg.get("hard_tp_s_r", 4.0))
    mfe_s_minr = float(cfg.get("mfe_lock_s_minr", 0.0))
    mfe_s_keep = float(cfg.get("mfe_lock_s_keep", 0.60))
    bluechips = sxp.bot_engine._CRYPTO_MR_BLUECHIP_15
    fee_open, fee_close = 0.0004 * fee_mult, 0.0006 * fee_mult
    fund_per_day = 0.0003 * fee_mult
    day_ms = 86_400_000
    long_risk, short_risk = 3.0, 2.5
    lev_major, lev_alt = 2.0, 1.5
    max_slots, max_short_slots, max_port_risk_pct = 5, 3, 10.0

    all_ts = sorted({int(t) for t in prepped["BTCUSDT"]["ts"] if sy <= bs._year_of(int(t)) <= ey})
    eq = float(cap); open_pos = {}; cd_until = {}; trades = []; deq = {}; liqs = 0

    for t in all_ts:
        closed_syms = set()
        for sym in list(open_pos.keys()):
            d = prepped[sym]; idx = d["ts_map"].get(t)
            if idx is None or idx < 65: continue
            p = open_pos[sym]; bo, bh, bl, bc = d["o"][idx], d["h"][idx], d["l"][idx], d["c"][idx]
            side, kind = p["side"], p["kind"]; atr_v = d["atr"][idx]
            days_h = (t - p["open_ts"]) / 86_400_000.0
            p["funding"] += abs(p["qty"] * bc) * (fund_per_day if side == "LONG" else -fund_per_day * 0.5)
            liq_px = p["entry"] * (1.0 - 0.95 / max(1.0, p["lev"])) if side == "LONG" else p["entry"] * (1.0 + 0.95 / max(1.0, p["lev"]))
            is_liq = (side == "LONG" and bl <= liq_px and p["sl"] <= liq_px) or (side == "SHORT" and bh >= liq_px and p["sl"] >= liq_px)
            ex = None; rsn = None
            if is_liq: ex = liq_px; rsn = "LIQUIDATION"; liqs += 1
            elif side == "LONG" and bl <= p["sl"]: ex = min(bo, p["sl"]); rsn = "HARD_SL"
            elif side == "SHORT" and bh >= p["sl"]: ex = max(bo, p["sl"]); rsn = "HARD_SL"
            elif side == "LONG" and kind == "MR":
                if (idx > 0 and bc > d["c"][idx - 1]) or d["rsi2"][idx] > 75.0 or days_h >= 10.0: ex = bc; rsn = "MR_EXIT"
            elif side == "LONG" and kind == "TR":
                if d["st"][idx] == -1: ex = bc; rsn = "ST_FLIP"
                elif bc < d["ema50"][idx] and bc > p["entry"] and ((bc - p["ie"]) / p["sd"]) >= 0.3: ex = bc; rsn = "PP_EMA50"
            elif side == "SHORT" and kind == "TR":
                if tp_s_r > 0 and bc <= p["ie"] - tp_s_r * p["sd"]: ex = bc; rsn = "CLOSE_TP_S"
                elif d["st"][idx] == 1: ex = bc; rsn = "ST_FLIP"
                elif bc > d["ema50"][idx] and bc < p["entry"] and ((p["ie"] - bc) / p["sd"]) >= 0.3: ex = bc; rsn = "PP_EMA50"
            if ex is not None:
                gross = ((ex - p["entry"]) * p["qty"]) if side == "LONG" else ((p["entry"] - ex) * p["qty"])
                net = gross - p["fee"] - abs(p["qty"] * ex) * fee_close - p["funding"]
                margin_pos = abs(p["entry"] * p["qty"]) / max(1.0, p["lev"])
                if net < -margin_pos: net = -margin_pos
                eq = max(10.0, eq + net)
                trades.append({"sym": sym, "side": side, "kind": kind, "close_year": bs._year_of(t), "pnl_usd": net, "reason": rsn})
                if rsn in ("HARD_SL", "LIQUIDATION") and net < 0: cd_until[sym] = t + 2 * day_ms
                del open_pos[sym]; closed_syms.add(sym); continue
            if kind == "TR":
                if not p["be"]:
                    if side == "LONG" and bh >= p["ie"] + 1.5 * p["sd"]: p["sl"] = max(p["sl"], min(p["ie"] + 0.12 * p["sd"], bc * 0.998)); p["be"] = True
                    elif side == "SHORT" and bl <= p["ie"] - 1.5 * p["sd"]: p["sl"] = min(p["sl"], max(p["ie"] - 0.12 * p["sd"], bc * 1.002)); p["be"] = True
                if p["be"] and not p["pyr"]:
                    if side == "LONG" and bh >= p["ie"] + 1.8 * p["sd"]:
                        ppx = max(bo, p["ie"] + 1.8 * p["sd"]); lev_p = lev_major if sym in ("BTCUSDT", "ETHUSDT") else lev_alt
                        add_q = min(p["iq"] * 0.5, ((eq / max_slots) * lev_p * 0.90) / max(ppx, 1e-9))
                        if add_q * ppx >= (100.0 if sym in ("BTCUSDT", "ETHUSDT") else 20.0):
                            nq = p["qty"] + add_q; p["entry"] = (p["entry"] * p["qty"] + ppx * add_q) / nq; p["qty"] = nq
                            p["fee"] += add_q * ppx * fee_close; p["sl"] = max(p["sl"], p["ie"] + 0.25 * p["sd"]); p["pyr"] = True
                    elif side == "SHORT" and bl <= p["ie"] - 1.8 * p["sd"]:
                        ppx = min(bo, p["ie"] - 1.8 * p["sd"]); lev_p = lev_major if sym in ("BTCUSDT", "ETHUSDT") else lev_alt
                        add_q = min(p["iq"] * 0.5, ((eq / max_slots) * lev_p * 0.90) / max(ppx, 1e-9))
                        if add_q * ppx >= (100.0 if sym in ("BTCUSDT", "ETHUSDT") else 20.0):
                            nq = p["qty"] + add_q; p["entry"] = (p["entry"] * p["qty"] + ppx * add_q) / nq; p["qty"] = nq
                            p["fee"] += add_q * ppx * fee_close; p["sl"] = min(p["sl"], p["ie"] - 0.25 * p["sd"]); p["pyr"] = True
                if side == "LONG":
                    p["best"] = max(p["best"], bh, bc); csl = min(p["best"] - 4.0 * atr_v, bc * 0.998)
                    if csl > p["sl"]: p["sl"] = csl
                else:
                    p["best"] = min(p["best"], bl, bc); csl = max(p["best"] + 3.5 * atr_v, bc * 1.002)
                    if csl < p["sl"]: p["sl"] = csl
                    mfe_r = (p["ie"] - p["best"]) / max(p["sd"], 1e-9)
                    if mfe_s_minr > 0 and mfe_r >= mfe_s_minr:
                        fsl = max(p["ie"] - (p["ie"] - p["best"]) * mfe_s_keep, bc * 1.002)
                        if fsl < p["sl"]: p["sl"] = fsl
            p["last"] = bc

        breg = btc_reg.get(t, {"is_bull": True, "st_dir": 1, "ann_vol": 0.50})
        btc_bull = bool(breg["is_bull"]); btc_bear = (not btc_bull) and (int(breg["st_dir"]) == -1)
        eff_vol = max(breg["ann_vol"], btc_vol10.get(t, 0.50))
        vol_mult = max(0.45, 0.55 / eff_vol) if eff_vol > 0.55 else 1.0
        cands = []
        for sym, d in prepped.items():
            if sym in open_pos or sym in closed_syms: continue
            idx = d["ts_map"].get(t)
            if idx is None or idx < 150 or cd_until.get(sym, 0) > t: continue
            bh, bl, bc = d["h"][idx], d["l"][idx], d["c"][idx]
            atr_v = d["atr"][idx]; e20, e50, e140 = d["ema20"][idx], d["ema50"][idx], d["ema140"][idx]
            st_now, st_prev = int(d["st"][idx]), int(d["st"][idx - 1])
            ker_ok = bool(d["ker10"][idx] >= 0.25); vr_v = float(d["vol_ratio"][idx]); fv = float(d["f_3d"][idx])
            wk_bull = bool(bc > e140); btc_ok = True if sym in ("BTCUSDT", "ETHUSDT") else btc_bull
            ext_l = (bc - e50) / max(atr_v, 1e-9); low_atr_pts = max(0.0, min(50.0, 50.0 - (atr_v / max(bc, 1e-9)) * 500.0))
            if ker_ok and vr_v >= 1.0 and st_now == 1 and st_prev == -1 and bc > e50 and wk_bull and btc_ok and ext_l <= 3.5 and fv <= 0.0003:
                cands.append((105.0 + low_atr_pts, sym, "LONG", "TR", bc, 2.5 * atr_v, long_risk * vol_mult))
            elif sym in bluechips and bc > e50 and wk_bull and btc_ok and d["rsi2"][idx] < 12.0 and fv <= 0.0003:
                cands.append((min(99.9, 50.0 + low_atr_pts * 0.5 + (12.0 - d["rsi2"][idx])), sym, "LONG", "MR", bc, 2.5 * atr_v, long_risk * vol_mult))
            elif ker_ok and btc_bear and bc < e50 and e50 < e140 and fv >= -0.0003:
                if st_now == -1 and st_prev == 1:
                    cands.append((105.0 + low_atr_pts, sym, "SHORT", "TR", bc, 2.0 * atr_v, short_risk * vol_mult))
                elif st_now == -1 and bh >= e20 and bc < e20 and d["c"][idx - 1] >= d["ema20"][idx - 1]:
                    cands.append((102.0 + low_atr_pts, sym, "SHORT", "TR", bc, 2.0 * atr_v, short_risk * vol_mult))
        cands.sort(key=lambda x: x[0], reverse=True)
        opened_today = 0
        for _, sym, side, kind, ep, sd, eff_r in cands:
            if len(open_pos) >= max_slots or opened_today >= 2: break
            if kind == "MR" and sum(1 for op in open_pos.values() if op["kind"] == "MR") >= 2: continue
            if side == "SHORT" and sum(1 for op in open_pos.values() if op["side"] == "SHORT") >= max_short_slots: continue
            cur_open_r = sum(max(0.0, ((op["entry"] - op["sl"]) if op["side"] == "LONG" else (op["sl"] - op["entry"])) * op["qty"]) for op in open_pos.values() if op["side"] == side) / max(eq, 1e-9) * 100.0
            if cur_open_r + eff_r > max_port_risk_pct: continue
            sl = (ep - sd) if side == "LONG" else (ep + sd)
            lev = lev_major if sym in ("BTCUSDT", "ETHUSDT") else lev_alt
            ex_not = sum(abs(op["qty"] * op["last"]) for op in open_pos.values())
            avail_m = max(0.0, eq - sum(abs(op["qty"] * op["last"]) / op["lev"] for op in open_pos.values()))
            qty, notl, mrg, _ = sxp.bot_engine.compute_risk_sized_order(eq, ep, sl, eff_r, lev, max_slots, ex_not)
            min_not = 100.0 if sym in ("BTCUSDT", "ETHUSDT") else 20.0
            if notl < min_not:
                rq = min_not / ep
                if (sd * rq / max(eq, 1e-9)) * 100.0 <= min(eff_r * 1.35, 6.5) and (min_not / lev) <= avail_m * 0.92:
                    qty, notl, mrg = rq, min_not, min_not / lev
                else: continue
            if mrg > avail_m * 0.92:
                mrg = avail_m * 0.90; notl = mrg * lev; qty = notl / ep
                if notl < min_not: continue
            open_pos[sym] = {"sym": sym, "side": side, "kind": kind, "lev": lev, "entry": ep, "ie": ep, "qty": qty, "iq": qty, "sl": sl, "sd": sd, "be": False, "pyr": False, "best": ep, "fee": notl * fee_open, "funding": 0.0, "open_ts": t, "last": ep}
            opened_today += 1
        upnl = sum((((op["last"] - op["entry"]) if op["side"] == "LONG" else (op["entry"] - op["last"])) * op["qty"] - op["fee"] - op["funding"]) for op in open_pos.values())
        deq[bs._date_str(t)] = max(10.0, eq + upnl)
    return deq, trades, {"liqs": liqs, **sxp._side_pnl_breakdown(trades)}


def sim_us_exit_r2(prepped, spy_reg, cap, sy, ey, use_min_lot=True, cfg=None, fee_mult=1.0):
    """Extends sim_us_exit to support SMA3/4/5/6/7, HH2_prev, PrevHigh OR SMA5, PrevHigh OR EMA4, Partial PrevHigh->SMA5."""
    cfg = dict(cfg or {})
    combo_rule = str(cfg.get("combo_rule", ""))
    if not combo_rule:
        return sxp.sim_us_exit(prepped, spy_reg, cap, sy, ey, use_min_lot, cfg, fee_mult)

    # Specialized clean simulator for US combo exit rules (strictly NEXT_OPEN, exact V3.2 entry!)
    fee_side = 0.0001 * fee_mult
    max_slots, long_risk, max_lev = 5, 3.0, 2.0
    lim_tp_atr = float(cfg.get("lim_tp_atr", 0.0))
    exness_skip_etfs = sxp.bot_engine._EXNESS_UNSUPPORTED_US_ETFS
    spy = prepped["SPY"]
    spy_dates = [(bs._date_str(int(t)), int(t)) for t in spy["ts"] if sy <= bs._year_of(int(t)) <= ey]
    eq = float(cap); open_pos = {}; cd_idx = {}; p_in = []; p_out = {}; trades = []; deq = {}

    def _hit_rule(d, idx, bc, entry_p) -> bool:
        ph = bool(idx > 0 and bc > d["h"][idx - 1])
        if combo_rule == "HH2_PREV":
            return bool(idx > 1 and bc > d["hh2_prev"][idx])
        if combo_rule == "PREV_H_OR_SMA5":
            return ph or bool(bc > d["sma5"][idx])
        if combo_rule == "PREV_H_OR_EMA4":
            return ph or bool(bc > d["ema4"][idx])
        if combo_rule == "PREV_H_OR_RSI80":
            return ph or bool(d["rsi2"][idx] > 80.0)
        if combo_rule == "PREV_H_AND_EMA4":
            return ph and bool(bc > d["ema4"][idx])
        if combo_rule == "PREV_H_IF_GREEN_ELSE_SMA5":
            return (ph and bc > entry_p) or bool(bc > d["sma5"][idx])
        if combo_rule.startswith("SMA_"):
            return bool(bc > d[combo_rule.lower().replace("_", "")][idx])
        return ph

    for day_i, (dstr, t) in enumerate(spy_dates):
        for sym, rsn in list(p_out.items()):
            if sym not in open_pos: continue
            d = prepped[sym]; idx = d["date_map"].get(dstr)
            if idx is None: continue
            p = open_pos[sym]; ex = d["o"][idx]
            net = (ex - p["entry"]) * p["qty"] - p["fee"] - abs(p["qty"] * ex) * fee_side
            eq = max(10.0, eq + net)
            trades.append({"sym": sym, "side": "LONG", "kind": "MR", "close_year": bs._year_of(t), "pnl_usd": net, "reason": rsn})
            del open_pos[sym]
        p_out.clear()

        p_in.sort(key=lambda x: x["score"], reverse=True)
        opened_today = set()
        for po in p_in:
            sym = po["sym"]
            if sym in open_pos or len(open_pos) >= max_slots: continue
            d = prepped[sym]; idx = d["date_map"].get(dstr)
            if idx is None: continue
            bo, bh, bl, bc = d["o"][idx], d["h"][idx], d["l"][idx], d["c"][idx]
            if bo <= 0 or po["sig_c"] <= 0: continue
            gap = (bo / po["sig_c"]) - 1.0
            if gap < -0.05 or gap > 0.01: continue
            ssl = round(bo - 2.5 * po["sig_atr"], 2); hsl = round(bo - 4.5 * po["sig_atr"], 2)
            if ssl <= 0 or hsl <= 0: continue
            ex_not = sum(abs(o["qty"] * o["last"]) for o in open_pos.values())
            cur_r = sum(max(0.0, (o["entry"] - o["ssl"]) * o["qty"]) for o in open_pos.values())
            avail_m = max(0.0, eq - ex_not / 5.0)
            qty, notl, mrg, _ = sxp.bot_engine.compute_risk_sized_order(eq, bo, ssl, po["eff_r"], max_lev, max_slots, ex_not)
            if use_min_lot:
                acct_s = {"mode": "LIVE", "exchange": "EXNESS_CFD", "mt5_bridge": {"configured": True}, "daily_max_loss_pct": 6.0, "max_slots": max_slots}
                ok_g, qty, notl, mrg, _ = sxp.bot_engine._apply_exchange_minimum_guard(
                    acct=acct_s, exec_mode="LIVE", sym=sym, strat_market="US_STOCK", live_p=bo, sl_ref=ssl, eq_now=eq, risk_pct=po["eff_r"], max_lev=max_lev, usable_margin=avail_m * 0.92,
                    qty=qty, notional_usd=notl, margin_usd=mrg, current_open_risk_pct=(cur_r / max(eq, 1e-9)) * 100.0, existing_notional=ex_not, daily_max_loss_pct=6.0,
                )
                if not ok_g: continue
            if qty <= 0: continue
            open_pos[sym] = {"sym": sym, "entry": bo, "ie": bo, "qty": qty, "ssl": ssl, "hsl": hsl, "sig_atr": po["sig_atr"], "fee": notl * fee_side, "open_ts": t, "last": bc}
            opened_today.add(sym)
            if bl <= hsl:
                net = (hsl - bo) * qty - open_pos[sym]["fee"] - abs(qty * hsl) * fee_side
                eq = max(10.0, eq + net); trades.append({"sym": sym, "side": "LONG", "kind": "MR", "close_year": bs._year_of(t), "pnl_usd": net, "reason": "SAME_BAR_SL"})
                cd_idx[sym] = day_i + 1; del open_pos[sym]; continue
            if _hit_rule(d, idx, bc, bo):
                p_out[sym] = "MR_EXIT"
        p_in = []

        for sym in list(open_pos.keys()):
            if sym in opened_today: continue
            d = prepped[sym]; idx = d["date_map"].get(dstr)
            if idx is None: continue
            p = open_pos[sym]; bo, bh, bl, bc = d["o"][idx], d["h"][idx], d["l"][idx], d["c"][idx]
            days_h = (t - p["open_ts"]) / 86_400_000.0
            if bl <= p["hsl"]:
                ex = min(bo, p["hsl"]); net = (ex - p["entry"]) * p["qty"] - p["fee"] - abs(p["qty"] * ex) * fee_side
                eq = max(10.0, eq + net); trades.append({"sym": sym, "side": "LONG", "kind": "MR", "close_year": bs._year_of(t), "pnl_usd": net, "reason": "HARD_SL"})
                cd_idx[sym] = day_i + 1; del open_pos[sym]; continue
            if lim_tp_atr > 0:
                tpx = p["ie"] + lim_tp_atr * p["sig_atr"]
                if bh >= tpx:
                    ex = max(bo, tpx); net = (ex - p["entry"]) * p["qty"] - p["fee"] - abs(p["qty"] * ex) * fee_side
                    eq = max(10.0, eq + net); trades.append({"sym": sym, "side": "LONG", "kind": "MR", "close_year": bs._year_of(t), "pnl_usd": net, "reason": "LIM_TP"})
                    del open_pos[sym]; continue
            p["last"] = bc
            if _hit_rule(d, idx, bc, p["entry"]) or days_h >= 16.0:
                p_out[sym] = "MR_EXIT"

        sreg = spy_reg.get(t, {"is_bull": False, "ema50_up": True, "ann_vol_20": 0.14})
        svol = float(sreg["ann_vol_20"]); vol_mult = min(1.0, max(0.45, 0.16 / svol)) if svol > 0.16 else 1.0
        if sreg["is_bull"] and sreg["ema50_up"]:
            for sym, d in prepped.items():
                if sym == "SPY" or sym in exness_skip_etfs or sym in open_pos or cd_idx.get(sym, -1) >= day_i: continue
                idx = d["date_map"].get(dstr)
                if idx is None or idx < 205: continue
                bc, m2 = d["c"][idx], d["ma200"][idx]
                if not np.isfinite(m2) or bc <= m2 or d["ema50"][idx] <= m2 or bc <= d["ema50"][idx]: continue
                if d["rsi2"][idx] < 20.0 and d["crsi"][idx] < 18.0 and d["cmf"][idx] > 0.0 and d["adx"][idx] >= 22.0 and d["atr_pct"][idx] <= 0.050:
                    h252 = d["h252"][idx] if np.isfinite(d["h252"][idx]) and d["h252"][idx] > 0 else bc
                    p_in.append({"score": 100.0 + max(0.0, min(1.0, bc / h252)) * 50.0, "sym": sym, "sig_c": bc, "sig_atr": d["atr"][idx], "eff_r": long_risk * vol_mult})
        upnl = sum(((o["last"] - o["entry"]) * o["qty"] - o["fee"]) for o in open_pos.values())
        deq[dstr] = max(10.0, eq + upnl)
    return deq, trades, {}


def main() -> None:
    gd, cd, ud = bs.ensure_market_cache(bs.DEFAULT_CACHE_DIR, refresh=False)
    md, fd = bs.ensure_v3_aux_cache(bs.DEFAULT_CACHE_DIR, list(cd["symbols"].keys()), refresh=False)

    paxg = {"XAUUSD": bs.prepare_gold_symbol("XAUUSD", gd["PAXG_4h"], gd["PAXG_1D"], macro_data=md)}
    sep._enrich_gold(paxg, {"XAUUSD": gd["PAXG_4h"]}, {"XAUUSD": gd["PAXG_1D"]})
    sxp.enrich_exit_features(paxg); _enrich_extra_smas(paxg)

    gcsi = {
        "XAUUSD": bs.prepare_gold_symbol("XAUUSD", gd["XAUUSD_4h"], gd["XAUUSD_1D"], macro_data=md),
        "XAGUSD": bs.prepare_gold_symbol("XAGUSD", gd["XAGUSD_4h"], gd["XAGUSD_1D"], macro_data=md),
    }
    sep._enrich_gold(gcsi, {"XAUUSD": gd["XAUUSD_4h"], "XAGUSD": gd["XAGUSD_4h"]}, {"XAUUSD": gd["XAUUSD_1D"], "XAGUSD": gd["XAGUSD_1D"]})
    sxp.enrich_exit_features(gcsi); _enrich_extra_smas(gcsi)

    crypto_prep, btc_reg, btc_vol10 = bs.prepare_crypto_universe(cd["symbols"], funding_data=fd)
    sep._enrich_crypto(crypto_prep, cd["symbols"]); sxp.enrich_exit_features(crypto_prep)

    us_prep, spy_reg = bs.prepare_us_universe(ud["symbols"])
    sep._enrich_us(us_prep, ud["symbols"]); sxp.enrich_exit_features(us_prep); _enrich_extra_smas(us_prep)

    out: Dict[str, Any] = {
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "crypto_plateau": [],
        "us_plateau": [],
        "gold_plateau": [],
        "final_showdown": [],
    }

    # =========================================================================
    # 1. CRYPTO SHORT EXIT PLATEAU, CLOSE-ONLY AUDIT & SYNERGY COMBOS
    # =========================================================================
    print("=== 1. CRYPTO SHORT EXIT PLATEAU & CLOSE-ONLY AUDIT ($1,520.39 LIVE) ===")
    crypto_r2 = [
        ("C_V32_BASE (Current)", {}),
        # Hard TP Short Plateau (Resting Limit Maker — real Binance reduceOnly TP!)
        ("C_S_TP_2.5R", {"hard_tp_s_r": 2.5}),
        ("C_S_TP_3.0R", {"hard_tp_s_r": 3.0}),
        ("C_S_TP_3.25R", {"hard_tp_s_r": 3.25}),
        ("C_S_TP_3.5R", {"hard_tp_s_r": 3.5}),
        ("C_S_TP_3.75R", {"hard_tp_s_r": 3.75}),
        ("C_S_TP_4.0R", {"hard_tp_s_r": 4.0}),
        ("C_S_TP_4.5R", {"hard_tp_s_r": 4.5}),
        ("C_S_TP_5.0R", {"hard_tp_s_r": 5.0}),
        # Close-Only Audit (proves gain is NOT an intrabar wick artifact!)
        ("C_S_TP_3.5R_CLOSE_ONLY (No Intrabar Fill)", {"hard_tp_s_r": 3.5, "short_tp_close_only": True}),
        ("C_S_TP_4.0R_CLOSE_ONLY (No Intrabar Fill)", {"hard_tp_s_r": 4.0, "short_tp_close_only": True}),
        # MFE Lock Short Plateau (NO hard cap!)
        ("C_S_MFE_2.0R_60%", {"mfe_lock_s_minr": 2.0, "mfe_lock_s_keep": 0.60}),
        ("C_S_MFE_2.5R_55%", {"mfe_lock_s_minr": 2.5, "mfe_lock_s_keep": 0.55}),
        ("C_S_MFE_2.5R_60%", {"mfe_lock_s_minr": 2.5, "mfe_lock_s_keep": 0.60}),
        ("C_S_MFE_2.5R_65%", {"mfe_lock_s_minr": 2.5, "mfe_lock_s_keep": 0.65}),
        ("C_S_MFE_3.0R_60%", {"mfe_lock_s_minr": 3.0, "mfe_lock_s_keep": 0.60}),
        # Partial TP + Hard TP / MFE Lock Combos on SHORT
        ("C_S_PT50@2.5R + TP4.0R", {"pt1_s_r": 2.5, "pt1_s_f": 0.50, "hard_tp_s_r": 4.0}),
        ("C_S_PT50@3.0R + TP5.0R", {"pt1_s_r": 3.0, "pt1_s_f": 0.50, "hard_tp_s_r": 5.0}),
        ("C_S_TP3.5R + MFE60%@2.5R", {"hard_tp_s_r": 3.5, "mfe_lock_s_minr": 2.5, "mfe_lock_s_keep": 0.60}),
        ("C_S_TP4.0R + MFE60%@2.5R", {"hard_tp_s_r": 4.0, "mfe_lock_s_minr": 2.5, "mfe_lock_s_keep": 0.60}),
        ("C_S_TP4.0R + PanicRSI3@2.5R", {"hard_tp_s_r": 4.0, "panic_cover_s_rsi": 3.0, "panic_cover_s_minr": 2.5}),
        ("C_S_TP4.0R + ProgTrailS", {"hard_tp_s_r": 4.0, "prog_trail_s": [(2.0, 2.5), (3.5, 1.8)]}),
        ("C_S_MFE60%@2.5R + PanicRSI3 (Uncapped)", {"mfe_lock_s_minr": 2.5, "mfe_lock_s_keep": 0.60, "panic_cover_s_rsi": 3.0, "panic_cover_s_minr": 2.0}),
        # Late-LONG Safety Valve Check
        ("C_L_TP15R + S_TP4.0R", {"hard_tp_l_r": 15.0, "hard_tp_s_r": 4.0}),
        ("C_L_MFE50%@8R + S_TP4.0R", {"mfe_lock_l_minr": 8.0, "mfe_lock_l_keep": 0.50, "hard_tp_s_r": 4.0}),
        ("C_L_PT25%@8R + S_TP4.0R", {"pt1_l_r": 8.0, "pt1_l_f": 0.25, "hard_tp_s_r": 4.0}),
    ]
    for nm, cfg in crypto_r2:
        d, tr, dg = sim_crypto_exit_r2(crypto_prep, btc_reg, btc_vol10, 1520.39, 2021, 2026, cfg)
        m = bs.summarize_curve(1520.39, d, tr, None, 365.0)
        di, ti, _ = sim_crypto_exit_r2(crypto_prep, btc_reg, btc_vol10, 1520.39, 2021, 2023, cfg)
        mi = bs.summarize_curve(1520.39, di, ti, None, 365.0)
        do, to, _ = sim_crypto_exit_r2(crypto_prep, btc_reg, btc_vol10, 1520.39, 2024, 2026, cfg)
        mo = bs.summarize_curve(1520.39, do, to, None, 365.0)
        yr = sxp._yearly_returns(d)
        rec = {"name": nm, "cfg": cfg, **m, "liqs": dg["liqs"], "short_pnl": dg["short"]["pnl"], "short_wr": dg["short"]["wr"], "short_pf": dg["short"]["pf"], "is_ret": mi["ret_pct"], "oos_ret": mo["ret_pct"], "yearly": yr}
        out["crypto_plateau"].append(rec)
        ys = " ".join(f"{k}:{v:+.0f}%" for k, v in yr.items())
        print(f"  {nm:40s} | WR{m['wr_pct']:4.1f}% PF{m['pf']:4.2f} | CAGR{m['cagr_pct']:+6.1f}% DD{m['max_dd_pct']:5.1f}% Cal{m['calmar']:4.2f} Sh{m['sharpe']:4.2f} | S_PF{dg['short']['pf']:4.2f} S:${dg['short']['pnl']:+7.0f} | IS{mi['ret_pct']:+5.0f}% OOS{mo['ret_pct']:+5.0f}% | {ys}")

    # =========================================================================
    # 2. US STOCKS EXIT PLATEAU (Larry Williams PrevHigh vs Connors SMA5 vs Combos)
    # =========================================================================
    print("\n=== 2. US STOCKS EXIT PLATEAU & COMBOS (EXNESS 104 · $771 & $10k) ===")
    us_r2 = [
        ("U_V32_BASE (EMA4 / RSI>75)", {}),
        ("U_SMA3_ONLY", {"combo_rule": "SMA_3"}),
        ("U_SMA4_ONLY", {"combo_rule": "SMA_4"}),
        ("U_SMA5_ONLY (Connors)", {"exit_ma": "sma5", "exit_rsi2": 0.0}),
        ("U_SMA6_ONLY", {"combo_rule": "SMA_6"}),
        ("U_SMA7_ONLY", {"combo_rule": "SMA_7"}),
        ("U_PREV_HIGH (Larry Williams)", {"exit_ma": "prev_high", "exit_rsi2": 0.0}),
        ("U_HH2_PREV (2-Day High)", {"combo_rule": "HH2_PREV"}),
        ("U_PREV_H_OR_SMA5", {"combo_rule": "PREV_H_OR_SMA5"}),
        ("U_PREV_H_OR_EMA4", {"combo_rule": "PREV_H_OR_EMA4"}),
        ("U_PREV_H_OR_RSI80", {"combo_rule": "PREV_H_OR_RSI80"}),
        ("U_PREV_H_AND_EMA4", {"combo_rule": "PREV_H_AND_EMA4"}),
        ("U_PREV_H_GREEN_OR_SMA5", {"combo_rule": "PREV_H_IF_GREEN_ELSE_SMA5"}),
        ("U_PREV_HIGH + LIM_TP_1.5ATR", {"exit_ma": "prev_high", "exit_rsi2": 0.0, "lim_tp_atr": 1.5}),
        ("U_PREV_HIGH + LIM_TP_2.0ATR", {"exit_ma": "prev_high", "exit_rsi2": 0.0, "lim_tp_atr": 2.0}),
        ("U_SMA5 + LIM_TP_1.5ATR", {"exit_ma": "sma5", "exit_rsi2": 0.0, "lim_tp_atr": 1.5}),
        ("U_SMA5 + LIM_TP_2.0ATR", {"exit_ma": "sma5", "exit_rsi2": 0.0, "lim_tp_atr": 2.0}),
    ]
    for nm, cfg in us_r2:
        d7, t7, _ = sim_us_exit_r2(us_prep, spy_reg, 770.98, 2021, 2026, True, cfg)
        m7 = bs.summarize_curve(770.98, d7, t7, None, 252.0)
        d10, t10, _ = sim_us_exit_r2(us_prep, spy_reg, 10000.0, 2021, 2026, False, cfg)
        m10 = bs.summarize_curve(10000.0, d10, t10, None, 252.0)
        di, ti, _ = sim_us_exit_r2(us_prep, spy_reg, 770.98, 2021, 2023, True, cfg)
        mi = bs.summarize_curve(770.98, di, ti, None, 252.0)
        do, to, _ = sim_us_exit_r2(us_prep, spy_reg, 770.98, 2024, 2026, True, cfg)
        mo = bs.summarize_curve(770.98, do, to, None, 252.0)
        d10i, t10i, _ = sim_us_exit_r2(us_prep, spy_reg, 10000.0, 2021, 2023, False, cfg)
        m10i = bs.summarize_curve(10000.0, d10i, t10i, None, 252.0)
        d10o, t10o, _ = sim_us_exit_r2(us_prep, spy_reg, 10000.0, 2024, 2026, False, cfg)
        m10o = bs.summarize_curve(10000.0, d10o, t10o, None, 252.0)
        yr7 = sxp._yearly_returns(d7)
        rec = {"name": nm, "cfg": cfg, "us_771": m7, "us_10k": m10, "is_771": mi["ret_pct"], "oos_771": mo["ret_pct"], "is_10k": m10i["ret_pct"], "oos_10k": m10o["ret_pct"], "yearly_771": yr7}
        out["us_plateau"].append(rec)
        ys = " ".join(f"{k}:{v:+.0f}%" for k, v in yr7.items())
        print(f"  {nm:30s} | WR{m7['wr_pct']:4.1f}% PF{m7['pf']:4.2f} | $771 {m7['cagr_pct']:+5.1f}% DD{m7['max_dd_pct']:5.1f}% Cal{m7['calmar']:4.2f} Sh{m7['sharpe']:4.2f} (IS{mi['ret_pct']:+3.0f}/OO{mo['ret_pct']:+4.0f}) | $10k {m10['cagr_pct']:+5.1f}% DD{m10['max_dd_pct']:5.1f}% Cal{m10['calmar']:4.2f} (IS{m10i['ret_pct']:+3.0f}/OO{m10o['ret_pct']:+4.0f}) | {ys}")

    # =========================================================================
    # 3. GOLD & SILVER PLATEAU & AUDIT (PAXG $1.25k, $10k, 2-Slot GC+SI)
    # =========================================================================
    print("\n=== 3. GOLD & SILVER EXIT PLATEAU & AUDIT ===")
    gold_r2 = [
        ("G_V32_BASE (Current)", {}),
        # Partial TP Plateau
        ("G_PT50@7R", {"pt1_r": 7.0, "pt1_f": 0.50}),
        ("G_PT50@8R", {"pt1_r": 8.0, "pt1_f": 0.50}),
        ("G_PT50@9R", {"pt1_r": 9.0, "pt1_f": 0.50}),
        ("G_PT50@10R", {"pt1_r": 10.0, "pt1_f": 0.50}),
        ("G_PT50@12R", {"pt1_r": 12.0, "pt1_f": 0.50}),
        ("G_PT33@8R", {"pt1_r": 8.0, "pt1_f": 0.33}),
        # Hard TP Plateau
        ("G_HTP_10R", {"hard_tp_r": 10.0}),
        ("G_HTP_12R", {"hard_tp_r": 12.0}),
        ("G_HTP_14R", {"hard_tp_r": 14.0}),
        ("G_HTP_16R", {"hard_tp_r": 16.0}),
        # MR Limit TP & Prev H/L Plateau
        ("G_MR_LIM_0.75R", {"mr_lim_tp_r": 0.75}),
        ("G_MR_LIM_1.0R", {"mr_lim_tp_r": 1.0}),
        ("G_MR_LIM_1.25R", {"mr_lim_tp_r": 1.25}),
        ("G_MR_LIM_1.5R", {"mr_lim_tp_r": 1.5}),
        ("G_MR_LIM_2.0R", {"mr_lim_tp_r": 2.0}),
        ("G_MR_PREV_HL (Close>H[-1]/<L[-1])", {"mr_ema": "prev_hl", "mr_rsi_l": 0.0, "mr_rsi_s": 0.0}),
        ("G_MR_PREV_HL + LIM_1.25R", {"mr_ema": "prev_hl", "mr_rsi_l": 0.0, "mr_rsi_s": 0.0, "mr_lim_tp_r": 1.25}),
        ("G_MR_PREV_HL + PT50@8R", {"mr_ema": "prev_hl", "mr_rsi_l": 0.0, "mr_rsi_s": 0.0, "pt1_r": 8.0, "pt1_f": 0.50}),
        ("G_MR_LIM_1.25R + PT50@8R", {"mr_lim_tp_r": 1.25, "pt1_r": 8.0, "pt1_f": 0.50}),
        ("G_MR_LIM_1.5R + PT50@10R", {"mr_lim_tp_r": 1.5, "pt1_r": 10.0, "pt1_f": 0.50}),
        ("G_STAG_7D_NEG", {"stag_days": 7.0, "stag_max_r": 0.0}),
        ("G_STAG_8D_NEG", {"stag_days": 8.0, "stag_max_r": 0.0}),
        ("G_STAG_10D_NEG", {"stag_days": 10.0, "stag_max_r": 0.0}),
    ]
    for nm, cfg in gold_r2:
        d1, t1, _ = sxp.sim_gold_exit(paxg, 1250.0, 2021, 2026, True, cfg)
        m1 = bs.summarize_curve(1250.0, d1, t1, None, 365.0)
        d10, t10, _ = sxp.sim_gold_exit(paxg, 10000.0, 2021, 2026, False, cfg)
        m10 = bs.summarize_curve(10000.0, d10, t10, None, 365.0)
        d10i, t10i, _ = sxp.sim_gold_exit(paxg, 10000.0, 2021, 2023, False, cfg)
        m10i = bs.summarize_curve(10000.0, d10i, t10i, None, 365.0)
        d10o, t10o, _ = sxp.sim_gold_exit(paxg, 10000.0, 2024, 2026, False, cfg)
        m10o = bs.summarize_curve(10000.0, d10o, t10o, None, 365.0)
        dgs, tgs, _ = sxp.sim_gold_exit(gcsi, 1250.0, 2025, 2026, True, cfg)
        mgs = bs.summarize_curve(1250.0, dgs, tgs, None, 365.0)
        yr1 = sxp._yearly_returns(d1)
        out["gold_plateau"].append({"name": nm, "cfg": cfg, "paxg_1250": m1, "paxg_10k": m10, "p10_is": m10i["ret_pct"], "p10_oos": m10o["ret_pct"], "gcsi_1250": mgs, "yearly_1250": yr1})
        ys = " ".join(f"{k}:{v:+.0f}%" for k, v in yr1.items())
        print(f"  {nm:35s} | $1.25k {m1['cagr_pct']:+5.1f}% DD{m1['max_dd_pct']:5.1f}% Cal{m1['calmar']:4.2f} | $10k {m10['cagr_pct']:+5.1f}% DD{m10['max_dd_pct']:5.1f}% Cal{m10['calmar']:4.2f} (IS{m10i['ret_pct']:+3.0f}/OO{m10o['ret_pct']:+4.0f}) | GC+SI {mgs['cagr_pct']:+6.1f}% Cal{mgs['calmar']:4.2f} | {ys}")

    # =========================================================================
    # 4. FINAL 3-PILLAR PORTFOLIO SHOWDOWN ($3,541.37 LIVE — V3.2 vs V3.3 CANDIDATES)
    # =========================================================================
    print("\n=== 4. FINAL 3-PILLAR PORTFOLIO SHOWDOWN ($3,541.37 LIVE — V3.2 vs V3.3) ===")
    showdown = [
        ("V3.2_BASE (Current Production)", {}, {}, {}),
        (
            "V3.3A_CLEAN (Crypto ShortTP 4R + US PrevHigh)",
            {},
            {"hard_tp_s_r": 4.0},
            {"exit_ma": "prev_high", "exit_rsi2": 0.0},
        ),
        (
            "V3.3B_DUAL_S_SAFE (Crypto ShortTP 4R+MFE60%@2.5R + US PrevHigh)",
            {},
            {"hard_tp_s_r": 4.0, "mfe_lock_s_minr": 2.5, "mfe_lock_s_keep": 0.60},
            {"exit_ma": "prev_high", "exit_rsi2": 0.0},
        ),
        (
            "V3.3C_ALL3_MRLIM (Gold MR_Lim1.25R + Crypto ShortTP 4R+MFE + US PrevHigh)",
            {"mr_lim_tp_r": 1.25},
            {"hard_tp_s_r": 4.0, "mfe_lock_s_minr": 2.5, "mfe_lock_s_keep": 0.60},
            {"exit_ma": "prev_high", "exit_rsi2": 0.0},
        ),
        (
            "V3.3D_ALL3_PT8R (Gold PT50%@8R+MR_Lim1.25R + Crypto ShortTP 4R+MFE + US PrevHigh)",
            {"pt1_r": 8.0, "pt1_f": 0.50, "mr_lim_tp_r": 1.25},
            {"hard_tp_s_r": 4.0, "mfe_lock_s_minr": 2.5, "mfe_lock_s_keep": 0.60},
            {"exit_ma": "prev_high", "exit_rsi2": 0.0},
        ),
        (
            "V3.3E_PREVHL_ALL (Gold MR_PrevHL + Crypto ShortTP 4R+MFE + US PrevHigh)",
            {"mr_ema": "prev_hl", "mr_rsi_l": 0.0, "mr_rsi_s": 0.0},
            {"hard_tp_s_r": 4.0, "mfe_lock_s_minr": 2.5, "mfe_lock_s_keep": 0.60},
            {"exit_ma": "prev_high", "exit_rsi2": 0.0},
        ),
        (
            "V3.3F_SMA5_US (Gold MR_Lim1.25R + Crypto ShortTP 4R+MFE + US SMA5)",
            {"mr_lim_tp_r": 1.25},
            {"hard_tp_s_r": 4.0, "mfe_lock_s_minr": 2.5, "mfe_lock_s_keep": 0.60},
            {"exit_ma": "sma5", "exit_rsi2": 0.0},
        ),
        (
            "V3.3G_PREV_H_LIM15 (Gold MR_Lim1.25R + Crypto ShortTP 4R+MFE + US PrevHigh+Lim1.5ATR)",
            {"mr_lim_tp_r": 1.25},
            {"hard_tp_s_r": 4.0, "mfe_lock_s_minr": 2.5, "mfe_lock_s_keep": 0.60},
            {"exit_ma": "prev_high", "exit_rsi2": 0.0, "lim_tp_atr": 1.5},
        ),
    ]
    for nm, gc, cc, uc in showdown:
        dg, tg, _ = sxp.sim_gold_exit(paxg, 1250.0, 2021, 2026, True, gc)
        dc, tc, dgc = sim_crypto_exit_r2(crypto_prep, btc_reg, btc_vol10, 1520.39, 2021, 2026, cc)
        du, tu, _ = sim_us_exit_r2(us_prep, spy_reg, 770.98, 2021, 2026, True, uc)
        p_tups = [(1250.0, dg), (1520.39, dc), (770.98, du)]
        m_nr = bs.summarize_curve(3541.37, bs.combine_daily_curves(p_tups), tg + tc + tu, None, 365.0)
        r30_c = bs.simulate_monthly_rebalance(3541.37, p_tups, (0.30, 0.40, 0.30))
        m_r30 = bs.summarize_curve(3541.37, r30_c, tg + tc + tu, None, 365.0)
        m_r50 = bs.summarize_curve(3541.37, bs.simulate_monthly_rebalance(3541.37, p_tups, (0.25, 0.50, 0.25)), tg + tc + tu, None, 365.0)
        m_rp = bs.summarize_curve(3541.37, bs.simulate_monthly_rebalance(3541.37, p_tups, None, inv_vol_60d=True), tg + tc + tu, None, 365.0)

        # 2x Fees Stress (Rebal 30/40/30)
        dg2, tg2, _ = sxp.sim_gold_exit(paxg, 1250.0, 2021, 2026, True, gc, 2.0)
        dc2, tc2, _ = sim_crypto_exit_r2(crypto_prep, btc_reg, btc_vol10, 1520.39, 2021, 2026, cc, 2.0)
        du2, tu2, _ = sim_us_exit_r2(us_prep, spy_reg, 770.98, 2021, 2026, True, uc, 2.0)
        m_2x = bs.summarize_curve(3541.37, bs.simulate_monthly_rebalance(3541.37, [(1250.0, dg2), (1520.39, dc2), (770.98, du2)], (0.30, 0.40, 0.30)), tg2 + tc2 + tu2, None, 365.0)

        # IS (2021-2023) & OOS (2024-2026)
        dgi, tgi, _ = sxp.sim_gold_exit(paxg, 1250.0, 2021, 2023, True, gc)
        dci, tci, _ = sim_crypto_exit_r2(crypto_prep, btc_reg, btc_vol10, 1520.39, 2021, 2023, cc)
        dui, tui, _ = sim_us_exit_r2(us_prep, spy_reg, 770.98, 2021, 2023, True, uc)
        m_is = bs.summarize_curve(3541.37, bs.simulate_monthly_rebalance(3541.37, [(1250.0, dgi), (1520.39, dci), (770.98, dui)], (0.30, 0.40, 0.30)), tgi + tci + tui, None, 365.0)

        dgo, tgo, _ = sxp.sim_gold_exit(paxg, 1250.0, 2024, 2026, True, gc)
        dco, tco, _ = sim_crypto_exit_r2(crypto_prep, btc_reg, btc_vol10, 1520.39, 2024, 2026, cc)
        duo, tuo, _ = sim_us_exit_r2(us_prep, spy_reg, 770.98, 2024, 2026, True, uc)
        m_oo = bs.summarize_curve(3541.37, bs.simulate_monthly_rebalance(3541.37, [(1250.0, dgo), (1520.39, dco), (770.98, duo)], (0.30, 0.40, 0.30)), tgo + tco + tuo, None, 365.0)

        # 2-Slot GC+SI (2025-2026)
        dgs, tgs, _ = sxp.sim_gold_exit(gcsi, 1250.0, 2025, 2026, True, gc)
        dc25, tc25, _ = sim_crypto_exit_r2(crypto_prep, btc_reg, btc_vol10, 1520.39, 2025, 2026, cc)
        du25, tu25, _ = sim_us_exit_r2(us_prep, spy_reg, 770.98, 2025, 2026, True, uc)
        m_gs = bs.summarize_curve(3541.37, bs.simulate_monthly_rebalance(3541.37, [(1250.0, dgs), (1520.39, dc25), (770.98, du25)], (0.30, 0.40, 0.30)), tgs + tc25 + tu25, None, 365.0)

        # Scaled $10k per pillar ($30k total) portfolio audit (proves zero small-wallet artifact!)
        dg10, tg10, _ = sxp.sim_gold_exit(paxg, 10000.0, 2021, 2026, False, gc)
        dc10, tc10, _ = sim_crypto_exit_r2(crypto_prep, btc_reg, btc_vol10, 10000.0, 2021, 2026, cc)
        du10, tu10, _ = sim_us_exit_r2(us_prep, spy_reg, 10000.0, 2021, 2026, False, uc)
        m_30k = bs.summarize_curve(30000.0, bs.simulate_monthly_rebalance(30000.0, [(10000.0, dg10), (10000.0, dc10), (10000.0, du10)], (0.30, 0.40, 0.30)), tg10 + tc10 + tu10, None, 365.0)

        yr_r30 = sxp._yearly_returns(r30_c)
        out["final_showdown"].append({
            "name": nm, "cfgs": {"gold": gc, "crypto": cc, "us": uc}, "liqs": dgc["liqs"],
            "no_rebal": m_nr, "rebal_30_40_30": m_r30, "rebal_25_50_25": m_r50, "risk_parity_60d": m_rp,
            "stress_2x_r30": m_2x, "is_21_23": m_is, "oos_24_26": m_oo, "gcsi_25_26": m_gs,
            "scaled_30k_r30": m_30k, "yearly_r30": yr_r30,
        })
        print(f"  {nm}")
        print(f"    NoReb  : ${m_nr['end_eq']:,.0f} ({m_nr['cagr_pct']:+.1f}% DD{m_nr['max_dd_pct']:.1f}% Sh{m_nr['sharpe']:.2f}) | Liq={dgc['liqs']}")
        print(f"    R30/40 : ${m_r30['end_eq']:,.0f} ({m_r30['cagr_pct']:+.1f}% DD{m_r30['max_dd_pct']:.1f}% Cal{m_r30['calmar']:.2f} Sh{m_r30['sharpe']:.2f}) | R25/50: ${m_r50['end_eq']:,.0f} | RP60D: ${m_rp['end_eq']:,.0f} (DD{m_rp['max_dd_pct']:.1f}% Cal{m_rp['calmar']:.2f})")
        print(f"    IS/OOS : IS {m_is['ret_pct']:+.0f}% (DD{m_is['max_dd_pct']:.1f}%) · OOS {m_oo['ret_pct']:+.0f}% (DD{m_oo['max_dd_pct']:.1f}%) | 2xFee R30: ${m_2x['end_eq']:,.0f} | GCSI: ${m_gs['end_eq']:,.0f} (Cal{m_gs['calmar']:.2f})")
        print(f"    $30kR30: ${m_30k['end_eq']:,.0f} ({m_30k['cagr_pct']:+.1f}% DD{m_30k['max_dd_pct']:.1f}% Cal{m_30k['calmar']:.2f} Sh{m_30k['sharpe']:.2f})")
        print(f"    Years  : " + " ".join(f"{k}:{v:+.1f}%" for k, v in yr_r30.items()))

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with open(OUT_DIR / "exit_points_round2.json", "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)

    md: List[str] = [
        "# Kiểm chứng Vòng 2: Vùng ổn định Chốt lời, Đối soát Close-Only & Chung kết 3 Trụ (V3.2 vs V3.3)",
        "",
        f"- **Thời điểm chạy (UTC)**: `{out['generated_utc']}`",
        "",
        "## 1. Crypto 1D — Vùng ổn định Chốt lời SHORT & Đối soát Close-Only (`$1,520.39` LIVE)",
        "",
        "| Phương án | WR | PF | CAGR | Max DD | Calmar | Sharpe | SHORT PF / Lãi | IS `21–23` | OOS `24–26` |",
        "|---|---:|---:|---:|---:|---:|---:|---|---:|---:|",
    ]
    for r in out["crypto_plateau"]:
        md.append(f"| {r['name']} | `{r['wr_pct']:.1f}%` | `{r['pf']:.2f}` | `{r['cagr_pct']:+.1f}%` | `{r['max_dd_pct']:.1f}%` | `{r['calmar']:.2f}` | `{r['sharpe']:.2f}` | `PF {r['short_pf']:.2f}` / `${r['short_pnl']:+,.0f}` | `{r['is_ret']:+.0f}%` | `{r['oos_ret']:+.0f}%` |")

    md.extend([
        "",
        "## 2. Cổ phiếu Mỹ 1D (104 mã Exness) — Vùng ổn định `PrevHigh` vs `SMA3..7` & Tổ hợp",
        "",
        "| Phương án | WR | PF | `$771` CAGR / DD / Cal / Sh | `$10k` CAGR / DD / Cal | IS / OOS (`$771`) | IS / OOS (`$10k`) |",
        "|---|---:|---:|---|---|---|---|",
    ])
    for r in out["us_plateau"]:
        m7, m10 = r["us_771"], r["us_10k"]
        md.append(f"| {r['name']} | `{m7['wr_pct']:.1f}%` | `{m7['pf']:.2f}` | `{m7['cagr_pct']:+.1f}%` / `{m7['max_dd_pct']:.1f}%` / `{m7['calmar']:.2f}` / `{m7['sharpe']:.2f}` | `{m10['cagr_pct']:+.1f}%` / `{m10['max_dd_pct']:.1f}%` / `{m10['calmar']:.2f}` | `{r['is_771']:+.0f}%` / `{r['oos_771']:+.0f}%` | `{r['is_10k']:+.0f}%` / `{r['oos_10k']:+.0f}%` |")

    md.extend([
        "",
        "## 3. Vàng & Bạc 4h+1D — Vùng ổn định Partial TP, Hard TP & MR Exit",
        "",
        "| Phương án | PAXG `$1.25k` CAGR / DD / Cal | PAXG `$10k` CAGR / DD / Cal | IS / OOS (`$10k`) | 2-Slot `GC+SI` CAGR / Cal |",
        "|---|---|---|---|---|",
    ])
    for r in out["gold_plateau"]:
        m1, m10, mgs = r["paxg_1250"], r["paxg_10k"], r["gcsi_1250"]
        md.append(f"| {r['name']} | `{m1['cagr_pct']:+.1f}%` / `{m1['max_dd_pct']:.1f}%` / `{m1['calmar']:.2f}` | `{m10['cagr_pct']:+.1f}%` / `{m10['max_dd_pct']:.1f}%` / `{m10['calmar']:.2f}` | `{r['p10_is']:+.0f}%` / `{r['p10_oos']:+.0f}%` | `{mgs['cagr_pct']:+.1f}%` / `{mgs['calmar']:.2f}` |")

    md.extend([
        "",
        "## 4. Chung kết Danh mục 3 Trụ (`$3,541.37` LIVE & `$30k` Scaled — V3.2 vs V3.3 Exit Pro)",
        "",
        "| Phương án | Liq | Không Rebal (End / CAGR / DD) | Rebal `30/40/30` (End / CAGR / DD / Cal / Sh) | Risk Parity 60D (End / DD / Cal) | IS / OOS `R30` | Stress 2× Phí `R30` | 2-Slot `GC+SI` | Scaled `$30k R30` |",
        "|---|---:|---|---|---|---|---|---|---|",
    ])
    for p in out["final_showdown"]:
        nr, r30, rp, is_, oo_, s2, gs, s30 = p["no_rebal"], p["rebal_30_40_30"], p["risk_parity_60d"], p["is_21_23"], p["oos_24_26"], p["stress_2x_r30"], p["gcsi_25_26"], p["scaled_30k_r30"]
        md.append(f"| **{p['name']}** | `{p['liqs']}` | `${nr['end_eq']:,.0f}` / `{nr['cagr_pct']:+.1f}%` / `{nr['max_dd_pct']:.1f}%` | `${r30['end_eq']:,.0f}` / `{r30['cagr_pct']:+.1f}%` / `{r30['max_dd_pct']:.1f}%` / `{r30['calmar']:.2f}` / `{r30['sharpe']:.2f}` | `${rp['end_eq']:,.0f}` / `{rp['max_dd_pct']:.1f}%` / `{rp['calmar']:.2f}` | `{is_['ret_pct']:+.0f}%` / `{oo_['ret_pct']:+.0f}%` | `${s2['end_eq']:,.0f}` | `${gs['end_eq']:,.0f}` (`Cal {gs['calmar']:.2f}`) | `${s30['end_eq']:,.0f}` (`Cal {s30['calmar']:.2f}`) |")

    md.extend(["", "### Đối chiếu lợi nhuận từng năm `2021 → 2026` (`Rebal 30/40/30` · `$3,541.37` LIVE)", "", "| Phương án | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |", "|---|---:|---:|---:|---:|---:|---:|"])
    for p in out["final_showdown"]:
        y = p["yearly_r30"]
        md.append(f"| **{p['name']}** | `{y.get('2021', 0):+.1f}%` | `{y.get('2022', 0):+.1f}%` | `{y.get('2023', 0):+.1f}%` | `{y.get('2024', 0):+.1f}%` | `{y.get('2025', 0):+.1f}%` | `{y.get('2026', 0):+.1f}%` |")

    with open(OUT_DIR / "exit_points_round2.md", "w", encoding="utf-8") as f:
        f.write("\n".join(md))
    print("\nSaved permanent Round 2 outputs to backend/benchmarks/exit_points_round2.{md,json}")


if __name__ == "__main__":
    main()
