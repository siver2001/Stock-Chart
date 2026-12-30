"""
Round 2 Deep Verification: Parameter Stability Plateaus, Asymmetric Long/Short Crypto Filters,
US Stocks (ADX + LowATR + Limit + Exness BearMR) Combos & Full 3-Pillar Portfolio Showdown.
Appends / saves clean permanent results into:
  - backend/benchmarks/entry_points_round2.md
  - backend/benchmarks/entry_points_round2.json
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np

BACKEND_DIR = Path(__file__).resolve().parent
OUT_DIR = BACKEND_DIR / "benchmarks"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import benchmark_strategies as bs  # noqa: E402
import study_entry_points as sep  # noqa: E402


def _yearly_returns(deq: Dict[str, float]) -> Dict[str, float]:
    out: Dict[str, float] = {}
    if not deq:
        return out
    dates = sorted(deq.keys())
    by_y: Dict[str, List[Tuple[str, float]]] = {}
    for d in dates:
        by_y.setdefault(d[:4], []).append((d, deq[d]))
    prev_end = None
    for y in sorted(by_y.keys()):
        pts = by_y[y]
        start_v = prev_end if prev_end is not None else pts[0][1]
        end_v = pts[-1][1]
        out[y] = round(((end_v / max(start_v, 1e-9)) - 1.0) * 100.0, 1)
        prev_end = end_v
    return out


def sim_crypto_asym(
    prepped, btc_reg, btc_vol10, breadth, cap, sy, ey, cfg=None, fee_mult=1.0
):
    """Extends sim_crypto_entry to test asymmetric LONG-only vs SHORT-only filters & combo ranking."""
    cfg = dict(cfg or {})
    # Handle combo rank & asymmetric filters by running a lean dedicated loop only when asymmetric flags are set
    if not any(k in cfg for k in ("short_only_vol", "short_only_ibs", "long_only_ibs", "long_only_vol", "short_only_adx", "short_only_range", "long_only_range", "rank_combo_e20_atr")):
        return sep.sim_crypto_entry(prepped, btc_reg, btc_vol10, breadth, cap, sy, ey, cfg=cfg, fee_mult=fee_mult)

    # Lightweight asymmetric check reusing exact V3.1 mechanics
    bluechips = sep.bot_engine._CRYPTO_MR_BLUECHIP_15
    fee_open, fee_close = 0.0004 * fee_mult, 0.0006 * fee_mult
    fund_per_day = 0.0003 * fee_mult
    day_ms = 86_400_000
    long_risk, short_risk = 3.0, 2.5
    lev_major, lev_alt = 2.0, 1.5
    max_slots, max_short_slots, max_port_risk_pct = 5, 3, 10.0

    s_vol = float(cfg.get("short_only_vol", 0.0))
    s_ibs = float(cfg.get("short_only_ibs", 1.0))
    s_adx = float(cfg.get("short_only_adx", 0.0))
    s_rng = float(cfg.get("short_only_range", 0.0))
    l_ibs = float(cfg.get("long_only_ibs", 0.0))
    l_vol = float(cfg.get("long_only_vol", 0.0))
    l_rng = float(cfg.get("long_only_range", 0.0))
    combo_rk = bool(cfg.get("rank_combo_e20_atr", False))

    all_ts = sorted({int(t) for t in prepped["BTCUSDT"]["ts"] if sy <= bs._year_of(int(t)) <= ey})
    eq = float(cap)
    open_pos: Dict[str, Dict[str, Any]] = {}
    cd_until: Dict[str, int] = {}
    trades: List[Dict[str, Any]] = []
    deq: Dict[str, float] = {}
    liqs = 0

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
            elif side == "LONG" and kind == "MR" and ((idx > 0 and bc > d["c"][idx - 1]) or d["rsi2"][idx] > 75.0 or days_h >= 10.0): ex = bc; rsn = "MR_LONG_EXIT"
            elif side == "LONG" and kind == "TR":
                if d["st"][idx] == -1: ex = bc; rsn = "ST_FLIP"
                elif bc < d["ema50"][idx] and bc > p["entry"] and p["sd"] > 0 and ((bc - p["entry"]) / p["sd"]) >= 0.3: ex = bc; rsn = "PP_EMA50"
            elif side == "SHORT" and kind == "TR":
                if d["st"][idx] == 1: ex = bc; rsn = "ST_FLIP"
                elif bc > d["ema50"][idx] and bc < p["entry"] and p["sd"] > 0 and ((p["entry"] - bc) / p["sd"]) >= 0.3: ex = bc; rsn = "PP_EMA50"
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
            ker_ok = bool(d["ker10"][idx] >= 0.25)
            ibs_v, vr_v, adx_v, ra_v = float(d["ibs"][idx]), float(d["vol_ratio"][idx]), float(d["adx"][idx]), float(d["range_atr"][idx])
            fv = float(d["f_3d"][idx])
            wk_bull = bool(bc > e140); btc_ok = True if sym in ("BTCUSDT", "ETHUSDT") else btc_bull
            ext_l = (bc - e50) / max(atr_v, 1e-9)
            low_atr_pts = max(0.0, min(50.0, 50.0 - (atr_v / max(bc, 1e-9)) * 500.0))
            near_e20_pts = max(0.0, 50.0 - (abs(bc - e20) / max(atr_v, 1e-9)) * 15.0)
            rk_pts = (0.5 * low_atr_pts + 0.5 * near_e20_pts) if combo_rk else low_atr_pts

            if ker_ok and st_now == 1 and st_prev == -1 and bc > e50 and wk_bull and btc_ok and ext_l <= 3.5:
                if fv <= 0.0003 and (l_ibs <= 0 or ibs_v >= l_ibs) and (l_vol <= 0 or vr_v >= l_vol) and (l_rng <= 0 or ra_v <= l_rng):
                    cands.append((105.0 + rk_pts, sym, "LONG", "TR", bc, 2.5 * atr_v, long_risk * vol_mult))
            elif sym in bluechips and bc > e50 and wk_bull and btc_ok and d["rsi2"][idx] < 12.0:
                if fv <= 0.0003:
                    cands.append((min(99.9, 50.0 + low_atr_pts * 0.5 + (12.0 - d["rsi2"][idx])), sym, "LONG", "MR", bc, 2.5 * atr_v, long_risk * vol_mult))
            elif ker_ok and btc_bear and bc < e50 and e50 < e140 and fv >= -0.0003:
                if (s_ibs >= 1.0 or ibs_v <= s_ibs) and (s_vol <= 0 or vr_v >= s_vol) and (s_adx <= 0 or adx_v >= s_adx) and (s_rng <= 0 or ra_v <= s_rng):
                    if st_now == -1 and st_prev == 1:
                        cands.append((105.0 + rk_pts, sym, "SHORT", "TR", bc, 2.0 * atr_v, short_risk * vol_mult))
                    elif st_now == -1 and bh >= e20 and bc < e20 and d["c"][idx - 1] >= d["ema20"][idx - 1]:
                        cands.append((102.0 + rk_pts, sym, "SHORT", "TR", bc, 2.0 * atr_v, short_risk * vol_mult))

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
            qty, notl, mrg, _ = sep.bot_engine.compute_risk_sized_order(eq, ep, sl, eff_r, lev, max_slots, ex_not)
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
    return deq, trades, {"liqs": liqs}


def main() -> None:
    gd, cd, ud = bs.ensure_market_cache(bs.DEFAULT_CACHE_DIR, refresh=False)
    md, fd = bs.ensure_v3_aux_cache(bs.DEFAULT_CACHE_DIR, list(cd["symbols"].keys()), refresh=False)
    paxg = {"XAUUSD": bs.prepare_gold_symbol("XAUUSD", gd["PAXG_4h"], gd["PAXG_1D"], macro_data=md)}
    sep._enrich_gold(paxg, {"XAUUSD": gd["PAXG_4h"]}, {"XAUUSD": gd["PAXG_1D"]})
    gcsi = {
        "XAUUSD": bs.prepare_gold_symbol("XAUUSD", gd["XAUUSD_4h"], gd["XAUUSD_1D"], macro_data=md),
        "XAGUSD": bs.prepare_gold_symbol("XAGUSD", gd["XAGUSD_4h"], gd["XAGUSD_1D"], macro_data=md),
    }
    sep._enrich_gold(gcsi, {"XAUUSD": gd["XAUUSD_4h"], "XAGUSD": gd["XAGUSD_4h"]}, {"XAUUSD": gd["XAUUSD_1D"], "XAGUSD": gd["XAGUSD_1D"]})
    crypto_prep, btc_reg, btc_vol10 = bs.prepare_crypto_universe(cd["symbols"], funding_data=fd)
    crypto_breadth = sep._enrich_crypto(crypto_prep, cd["symbols"])
    us_prep, spy_reg = bs.prepare_us_universe(ud["symbols"])
    sep._enrich_us(us_prep, ud["symbols"])

    out: Dict[str, Any] = {
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "us_plateau_and_combos": [],
        "gold_plateau": [],
        "crypto_asym": [],
        "final_showdown": [],
    }

    # 1. US STOCKS STABILITY PLATEAU & COMBOS (EXNESS 104 REAL STOCKS)
    print("=== 1. US STOCKS STABILITY PLATEAU & COMBOS (EXNESS 104 REAL STOCKS · R3.0% x2) ===")
    us_r2 = [
        ("U_BASE (V3.1 Current)", {}),
        # ADX plateau
        ("U_ADX_16", {"min_adx": 16.0}),
        ("U_ADX_18", {"min_adx": 18.0}),
        ("U_ADX_20", {"min_adx": 20.0}),
        ("U_ADX_22", {"min_adx": 22.0}),
        ("U_ADX_24", {"min_adx": 24.0}),
        # Low-ATR plateau
        ("U_ATR_4.5%", {"max_atr_pct": 0.045}),
        ("U_ATR_5.0%", {"max_atr_pct": 0.050}),
        ("U_ATR_5.5%", {"max_atr_pct": 0.055}),
        ("U_ATR_6.0%", {"max_atr_pct": 0.060}),
        # Clean Combos (NO Limit vs WITH Limit vs WITH Exness Stock BearMR!)
        ("U_ADX18 + ATR≤5%", {"min_adx": 18.0, "max_atr_pct": 0.050}),
        ("U_ADX20 + ATR≤5%", {"min_adx": 20.0, "max_atr_pct": 0.050}),
        ("U_ADX22 + ATR≤5%", {"min_adx": 22.0, "max_atr_pct": 0.050}),
        ("U_ADX20 + ATR≤5.5%", {"min_adx": 20.0, "max_atr_pct": 0.055}),
        ("U_ADX18 + ATR≤5% + BearMR(Open)", {"min_adx": 18.0, "max_atr_pct": 0.050, "add_stock_bear_mr": True}),
        ("U_ADX20 + ATR≤5% + BearMR(Open)", {"min_adx": 20.0, "max_atr_pct": 0.050, "add_stock_bear_mr": True}),
        ("U_ADX20 + ATR≤5% + BearMR(Lim+0.5ATR)", {"min_adx": 20.0, "max_atr_pct": 0.050, "add_stock_bear_mr": True, "stock_bear_mr_lim_atr": 0.50}),
        ("U_ADX20 + ATR≤5% + LimClose-0.5ATR", {"min_adx": 20.0, "max_atr_pct": 0.050, "entry_mode": "LIMIT_CLOSE_ATR", "limit_param": 0.50}),
        ("U_ADX20 + ATR≤5% + LimClose-1%", {"min_adx": 20.0, "max_atr_pct": 0.050, "entry_mode": "LIMIT_CLOSE_PCT", "limit_param": 0.01}),
        ("U_ADX20 + LimClose-0.5ATR + BearMR_Lim", {"min_adx": 20.0, "max_atr_pct": 0.050, "entry_mode": "LIMIT_CLOSE_ATR", "limit_param": 0.50, "add_stock_bear_mr": True, "stock_bear_mr_lim_atr": 0.50}),
    ]
    for nm, cfg in us_r2:
        d7, t7, _ = sep.sim_us_entry(us_prep, spy_reg, 770.98, 2021, 2026, True, cfg)
        m7 = bs.summarize_curve(770.98, d7, t7, None, 252.0)
        d10, t10, _ = sep.sim_us_entry(us_prep, spy_reg, 10000.0, 2021, 2026, False, cfg)
        m10 = bs.summarize_curve(10000.0, d10, t10, None, 252.0)
        di, ti, _ = sep.sim_us_entry(us_prep, spy_reg, 770.98, 2021, 2023, True, cfg)
        mi = bs.summarize_curve(770.98, di, ti, None, 252.0)
        do, to, _ = sep.sim_us_entry(us_prep, spy_reg, 770.98, 2024, 2026, True, cfg)
        mo = bs.summarize_curve(770.98, do, to, None, 252.0)
        yr = _yearly_returns(d7)
        rec = {"name": nm, "cfg": cfg, "us_771": m7, "us_10k": m10, "is_771": mi, "oos_771": mo, "yearly_771": yr}
        out["us_plateau_and_combos"].append(rec)
        y_str = " ".join(f"{k}:{v:+.0f}%" for k, v in yr.items())
        print(f"  {nm:40s} | Tr{m7['trades']:3d} WR{m7['wr_pct']:4.1f}% | $771 {m7['cagr_pct']:+5.1f}% DD{m7['max_dd_pct']:5.1f}% Cal{m7['calmar']:4.2f} Sh{m7['sharpe']:4.2f} | $10k {m10['cagr_pct']:+5.1f}% DD{m10['max_dd_pct']:5.1f}% Cal{m10['calmar']:4.2f} | {y_str}")

    # 2. GOLD STABILITY PLATEAU
    print("\n=== 2. GOLD ANTI-CHASE STABILITY PLATEAU (R2.5% x8) ===")
    gold_r2 = [
        ("G_BASE (V3.1 Current)", {}),
        ("G_EXT_E20_2.0", {"max_ext_e20_atr": 2.0}),
        ("G_EXT_E20_2.5", {"max_ext_e20_atr": 2.5}),
        ("G_EXT_E20_3.0", {"max_ext_e20_atr": 3.0}),
        ("G_EXT_E20_3.5", {"max_ext_e20_atr": 3.5}),
        ("G_EXT2.5 + BullMR_E50", {"max_ext_e20_atr": 2.5, "bull_mr_e50": True}),
    ]
    for nm, cfg in gold_r2:
        d1, t1, _ = sep.sim_gold_entry(paxg, 1250.0, 2021, 2026, True, cfg)
        m1 = bs.summarize_curve(1250.0, d1, t1, None, 365.0)
        d10, t10, _ = sep.sim_gold_entry(paxg, 10000.0, 2021, 2026, False, cfg)
        m10 = bs.summarize_curve(10000.0, d10, t10, None, 365.0)
        dgs, tgs, _ = sep.sim_gold_entry(gcsi, 1250.0, 2025, 2026, True, cfg)
        mgs = bs.summarize_curve(1250.0, dgs, tgs, None, 365.0)
        out["gold_plateau"].append({"name": nm, "cfg": cfg, "paxg_1250": m1, "paxg_10k": m10, "gcsi_1250": mgs})
        print(f"  {nm:28s} | $1.25k {m1['cagr_pct']:+5.1f}% DD{m1['max_dd_pct']:5.1f}% | $10k {m10['cagr_pct']:+5.1f}% DD{m10['max_dd_pct']:5.1f}% Cal{m10['calmar']:4.2f} | GC+SI {mgs['cagr_pct']:+6.1f}% DD{mgs['max_dd_pct']:5.1f}% Cal{mgs['calmar']:4.2f}")

    # 3. CRYPTO ASYMMETRIC LONG-ONLY vs SHORT-ONLY FILTERS & COMBO RANKING
    print("\n=== 3. CRYPTO ASYMMETRIC LONG-ONLY vs SHORT-ONLY FILTERS & RANKING ===")
    crypto_r2 = [
        ("C_BASE (V3.1 Current)", {}),
        ("C_RANK_NEAR_E20", {"rank_mode": "NEAR_E20"}),
        ("C_RANK_COMBO_E20_ATR (50/50)", {"rank_combo_e20_atr": True}),
        ("C_SHORT_ONLY_IBS45 (Only Short IBS≤0.45)", {"short_only_ibs": 0.45}),
        ("C_SHORT_ONLY_VOL10 (Only Short Vol≥1.0)", {"short_only_vol": 1.0}),
        ("C_SHORT_ONLY_ADX18 (Only Short ADX≥18)", {"short_only_adx": 18.0}),
        ("C_SHORT_ONLY_RNG25 (Only Short Range≤2.5)", {"short_only_range": 2.5}),
        ("C_LONG_ONLY_IBS50 (Only Long IBS≥0.50)", {"long_only_ibs": 0.50}),
        ("C_LONG_ONLY_VOL085 (Only Long Vol≥0.85)", {"long_only_vol": 0.85}),
        ("C_LONG_ONLY_VOL095 (Only Long Vol≥0.95)", {"long_only_vol": 0.95}),
        ("C_LONG_ONLY_VOL10 (Only Long Vol≥1.00)", {"long_only_vol": 1.00}),
        ("C_LONG_ONLY_VOL105 (Only Long Vol≥1.05)", {"long_only_vol": 1.05}),
        ("C_LONG_ONLY_VOL115 (Only Long Vol≥1.15)", {"long_only_vol": 1.15}),
        ("C_LONG_ONLY_RNG25 (Only Long Range≤2.5)", {"long_only_range": 2.5}),
    ]
    for nm, cfg in crypto_r2:
        d, tr, dg = sim_crypto_asym(crypto_prep, btc_reg, btc_vol10, crypto_breadth, 1520.39, 2021, 2026, cfg)
        m = bs.summarize_curve(1520.39, d, tr, None, 365.0)
        di, ti, _ = sim_crypto_asym(crypto_prep, btc_reg, btc_vol10, crypto_breadth, 1520.39, 2021, 2023, cfg)
        mi = bs.summarize_curve(1520.39, di, ti, None, 365.0)
        do, to, _ = sim_crypto_asym(crypto_prep, btc_reg, btc_vol10, crypto_breadth, 1520.39, 2024, 2026, cfg)
        mo = bs.summarize_curve(1520.39, do, to, None, 365.0)
        out["crypto_asym"].append({"name": nm, "cfg": cfg, **m, "liqs": dg["liqs"], "is_ret": mi["ret_pct"], "oos_ret": mo["ret_pct"]})
        print(f"  {nm:42s} | Tr{m['trades']:3d}(S:{m['short_trades']:2d}) WR{m['wr_pct']:4.1f}% | CAGR {m['cagr_pct']:+6.1f}% DD{m['max_dd_pct']:5.1f}% Cal{m['calmar']:4.2f} Sh{m['sharpe']:4.2f} PF{m['pf']:4.2f} | IS{mi['ret_pct']:+5.0f}% OOS{mo['ret_pct']:+5.0f}%")

    # 4. FINAL 3-PILLAR PORTFOLIO SHOWDOWN ($3,541.37 LIVE)
    print("\n=== 4. FINAL 3-PILLAR SHOWDOWN ($3,541.37 LIVE — V3.1 vs V3.2 ENTRY UPGRADES) ===")
    showdown = [
        ("V3.1_BASE (Current Production)", {}, {}, {}),
        (
            "V3.2A_CLEAN_FILTER (US: ADX≥20 + ATR≤5% | Gold: Ext≤2.5)",
            {"max_ext_e20_atr": 2.5},
            {},
            {"min_adx": 20.0, "max_atr_pct": 0.050},
        ),
        (
            "V3.2_PRO_ALL3 (Gold Ext≤2.5 + Crypto LongVol≥1.0 + US ADX≥20 & ATR≤5%)",
            {"max_ext_e20_atr": 2.5},
            {"long_only_vol": 1.0},
            {"min_adx": 20.0, "max_atr_pct": 0.050},
        ),
        (
            "V3.2_PRO_ADX22 (Gold Ext≤2.5 + Crypto LongVol≥1.0 + US ADX≥22 & ATR≤5%)",
            {"max_ext_e20_atr": 2.5},
            {"long_only_vol": 1.0},
            {"min_adx": 22.0, "max_atr_pct": 0.050},
        ),
        (
            "V3.2_PRO_2WAY_US (V3.2_PRO_ALL3 + US Exness Stock BearMR SHORT)",
            {"max_ext_e20_atr": 2.5},
            {"long_only_vol": 1.0},
            {"min_adx": 20.0, "max_atr_pct": 0.050, "add_stock_bear_mr": True},
        ),
    ]
    for nm, gc, cc, uc in showdown:
        dg, tg, _ = sep.sim_gold_entry(paxg, 1250.0, 2021, 2026, True, gc)
        dc, tc, dgc = sim_crypto_asym(crypto_prep, btc_reg, btc_vol10, crypto_breadth, 1520.39, 2021, 2026, cc)
        du, tu, _ = sep.sim_us_entry(us_prep, spy_reg, 770.98, 2021, 2026, True, uc)
        p_tups = [(1250.0, dg), (1520.39, dc), (770.98, du)]
        m_nr = bs.summarize_curve(3541.37, bs.combine_daily_curves(p_tups), tg + tc + tu, None, 365.0)
        r30_c = bs.simulate_monthly_rebalance(3541.37, p_tups, (0.30, 0.40, 0.30))
        m_r30 = bs.summarize_curve(3541.37, r30_c, tg + tc + tu, None, 365.0)
        m_r50 = bs.summarize_curve(3541.37, bs.simulate_monthly_rebalance(3541.37, p_tups, (0.25, 0.50, 0.25)), tg + tc + tu, None, 365.0)
        m_rp = bs.summarize_curve(3541.37, bs.simulate_monthly_rebalance(3541.37, p_tups, None, inv_vol_60d=True), tg + tc + tu, None, 365.0)

        # 2x Fees
        dg2, tg2, _ = sep.sim_gold_entry(paxg, 1250.0, 2021, 2026, True, gc, 2.0)
        dc2, tc2, _ = sim_crypto_asym(crypto_prep, btc_reg, btc_vol10, crypto_breadth, 1520.39, 2021, 2026, cc, 2.0)
        du2, tu2, _ = sep.sim_us_entry(us_prep, spy_reg, 770.98, 2021, 2026, True, uc, 2.0)
        m_2x = bs.summarize_curve(3541.37, bs.simulate_monthly_rebalance(3541.37, [(1250.0, dg2), (1520.39, dc2), (770.98, du2)], (0.30, 0.40, 0.30)), tg2 + tc2 + tu2, None, 365.0)

        # IS / OOS (Rebal 30/40/30)
        dgi, tgi, _ = sep.sim_gold_entry(paxg, 1250.0, 2021, 2023, True, gc)
        dci, tci, _ = sim_crypto_asym(crypto_prep, btc_reg, btc_vol10, crypto_breadth, 1520.39, 2021, 2023, cc)
        dui, tui, _ = sep.sim_us_entry(us_prep, spy_reg, 770.98, 2021, 2023, True, uc)
        m_is = bs.summarize_curve(3541.37, bs.simulate_monthly_rebalance(3541.37, [(1250.0, dgi), (1520.39, dci), (770.98, dui)], (0.30, 0.40, 0.30)), tgi + tci + tui, None, 365.0)

        dgo, tgo, _ = sep.sim_gold_entry(paxg, 1250.0, 2024, 2026, True, gc)
        dco, tco, _ = sim_crypto_asym(crypto_prep, btc_reg, btc_vol10, crypto_breadth, 1520.39, 2024, 2026, cc)
        duo, tuo, _ = sep.sim_us_entry(us_prep, spy_reg, 770.98, 2024, 2026, True, uc)
        m_oo = bs.summarize_curve(3541.37, bs.simulate_monthly_rebalance(3541.37, [(1250.0, dgo), (1520.39, dco), (770.98, duo)], (0.30, 0.40, 0.30)), tgo + tco + tuo, None, 365.0)

        # 2-Slot GC+SI (2025-2026)
        dgs, tgs, _ = sep.sim_gold_entry(gcsi, 1250.0, 2025, 2026, True, gc)
        dc25, tc25, _ = sim_crypto_asym(crypto_prep, btc_reg, btc_vol10, crypto_breadth, 1520.39, 2025, 2026, cc)
        du25, tu25, _ = sep.sim_us_entry(us_prep, spy_reg, 770.98, 2025, 2026, True, uc)
        m_gs = bs.summarize_curve(3541.37, bs.simulate_monthly_rebalance(3541.37, [(1250.0, dgs), (1520.39, dc25), (770.98, du25)], (0.30, 0.40, 0.30)), tgs + tc25 + tu25, None, 365.0)

        yr_r30 = _yearly_returns(r30_c)
        out["final_showdown"].append({
            "name": nm, "cfgs": {"gold": gc, "crypto": cc, "us": uc}, "liqs": dgc["liqs"],
            "no_rebal": m_nr, "rebal_30_40_30": m_r30, "rebal_25_50_25": m_r50, "risk_parity_60d": m_rp,
            "stress_2x_r30": m_2x, "is_21_23": m_is, "oos_24_26": m_oo, "gcsi_25_26": m_gs, "yearly_r30": yr_r30,
        })
        print(f"  {nm}")
        print(f"    NoReb  : ${m_nr['end_eq']:,.0f} ({m_nr['cagr_pct']:+.1f}% DD{m_nr['max_dd_pct']:.1f}% Sh{m_nr['sharpe']:.2f}) | Liq={dgc['liqs']}")
        print(f"    R30/40 : ${m_r30['end_eq']:,.0f} ({m_r30['cagr_pct']:+.1f}% DD{m_r30['max_dd_pct']:.1f}% Cal{m_r30['calmar']:.2f} Sh{m_r30['sharpe']:.2f}) | R25/50: ${m_r50['end_eq']:,.0f} | RP60D: ${m_rp['end_eq']:,.0f} (DD{m_rp['max_dd_pct']:.1f}% Cal{m_rp['calmar']:.2f})")
        print(f"    IS/OOS : IS {m_is['ret_pct']:+.0f}% (DD{m_is['max_dd_pct']:.1f}%) · OOS {m_oo['ret_pct']:+.0f}% (DD{m_oo['max_dd_pct']:.1f}%) | 2xFee R30: ${m_2x['end_eq']:,.0f} | GCSI: ${m_gs['end_eq']:,.0f} (Cal{m_gs['calmar']:.2f})")
        print(f"    Years  : " + " ".join(f"{k}:{v:+.1f}%" for k, v in yr_r30.items()))

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with open(OUT_DIR / "entry_points_round2.json", "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)

    md: List[str] = [
        "# Kiểm chứng Vòng 2: Vùng ổn định tham số, Bộ lọc bất đối xứng & So sánh Tổng thể 3 Trụ",
        "",
        f"- **Thời điểm chạy (UTC)**: `{out['generated_utc']}`",
        "",
        "## 1. Cổ phiếu Mỹ (104 mã Exness thật) — Vùng ổn định `ADX` & `ATR/Close` & Tổ hợp 2 Chiều",
        "",
        "| Phương án | Lệnh | WR | `$771` CAGR / DD / Cal / Sh | `$10k` CAGR / DD / Cal | Từng năm (`2021 → 2026`) |",
        "|---|---:|---:|---|---|---|",
    ]
    for r in out["us_plateau_and_combos"]:
        m7, m10 = r["us_771"], r["us_10k"]
        ys = " · ".join(f"`{k}:{v:+.0f}%`" for k, v in r["yearly_771"].items())
        md.append(f"| {r['name']} | `{m7['trades']}` | `{m7['wr_pct']:.1f}%` | `{m7['cagr_pct']:+.1f}%` / `{m7['max_dd_pct']:.1f}%` / `{m7['calmar']:.2f}` / `{m7['sharpe']:.2f}` | `{m10['cagr_pct']:+.1f}%` / `{m10['max_dd_pct']:.1f}%` / `{m10['calmar']:.2f}` | {ys} |")

    md.extend([
        "",
        "## 2. Vàng & Bạc — Vùng ổn định Anti-Chase `Close - EMA20 <= k×ATR`",
        "",
        "| Phương án | PAXG `$1,250` CAGR / DD | PAXG `$10k` CAGR / DD / Cal | 2-Slot `GC+SI $1,250` CAGR / DD / Cal |",
        "|---|---|---|---|",
    ])
    for r in out["gold_plateau"]:
        m1, m10, mgs = r["paxg_1250"], r["paxg_10k"], r["gcsi_1250"]
        md.append(f"| {r['name']} | `{m1['cagr_pct']:+.1f}%` / `{m1['max_dd_pct']:.1f}%` | `{m10['cagr_pct']:+.1f}%` / `{m10['max_dd_pct']:.1f}%` / `{m10['calmar']:.2f}` | `{mgs['cagr_pct']:+.1f}%` / `{mgs['max_dd_pct']:.1f}%` / `{mgs['calmar']:.2f}` |")

    md.extend([
        "",
        "## 3. Crypto 1D — Bộ lọc bất đối xứng riêng từng chiều (LONG-only vs SHORT-only) & Xếp hạng",
        "",
        "| Phương án | Lệnh (S) | WR | CAGR | Max DD | Calmar | Sharpe | PF | IS `21–23` | OOS `24–26` |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for r in out["crypto_asym"]:
        md.append(f"| {r['name']} | `{r['trades']}` (`{r['short_trades']}`) | `{r['wr_pct']:.1f}%` | `{r['cagr_pct']:+.1f}%` | `{r['max_dd_pct']:.1f}%` | `{r['calmar']:.2f}` | `{r['sharpe']:.2f}` | `{r['pf']:.2f}` | `{r['is_ret']:+.0f}%` | `{r['oos_ret']:+.0f}%` |")

    md.extend([
        "",
        "## 4. Chung kết Danh mục 3 Trụ (`$3,541.37` LIVE — V3.1 vs V3.2 Entry Upgrades)",
        "",
        "| Phương án | Liq | Không Rebal (End / CAGR / DD) | Rebal `30/40/30` (End / CAGR / DD / Cal / Sh) | Risk Parity 60D (End / DD / Cal) | IS / OOS `30/40/30` | Stress 2× Phí `R30` | 2-Slot `GC+SI` |",
        "|---|---:|---|---|---|---|---|---|",
    ])
    for p in out["final_showdown"]:
        nr, r30, rp, is_, oo_, s2, gs = p["no_rebal"], p["rebal_30_40_30"], p["risk_parity_60d"], p["is_21_23"], p["oos_24_26"], p["stress_2x_r30"], p["gcsi_25_26"]
        md.append(f"| **{p['name']}** | `{p['liqs']}` | `${nr['end_eq']:,.0f}` / `{nr['cagr_pct']:+.1f}%` / `{nr['max_dd_pct']:.1f}%` | `${r30['end_eq']:,.0f}` / `{r30['cagr_pct']:+.1f}%` / `{r30['max_dd_pct']:.1f}%` / `{r30['calmar']:.2f}` / `{r30['sharpe']:.2f}` | `${rp['end_eq']:,.0f}` / `{rp['max_dd_pct']:.1f}%` / `{rp['calmar']:.2f}` | `{is_['ret_pct']:+.0f}%` / `{oo_['ret_pct']:+.0f}%` | `${s2['end_eq']:,.0f}` | `${gs['end_eq']:,.0f}` (`Cal {gs['calmar']:.2f}`) |")

    with open(OUT_DIR / "entry_points_round2.md", "w", encoding="utf-8") as f:
        f.write("\n".join(md))
    print("\nSaved permanent Round 2 outputs to backend/benchmarks/entry_points_round2.{md,json}")


if __name__ == "__main__":
    main()
