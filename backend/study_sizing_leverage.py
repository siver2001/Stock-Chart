"""
Deep Quant Study: Leverage, Position Sizing, SL/BE/PYR/Partial-TP & Efficient Frontier
======================================================================================
Answers systematically across 6 full years (2021-2026) of real market data:
  1. CRYPTO (48 Binance Futures coins 1D, real 8h funding):
     - Why AAVEUSDT SHORT had $162 notional & BE @ -26% (2.5*ATR SL + 1.5R BE)
     - Sweep SL multiplier (1.5x / 1.8x / 2.0x / 2.2x / 2.5x / 3.0x ATR) -> tighter SL = larger notional!
     - Sweep BE-Lock & Pyramid triggers (BE @ 0.8R / 1.0R / 1.2R / 1.5R; PYR @ 1.2R / 1.5R / 1.8R; frac 0.5x / 0.75x / 1.0x)
     - Sweep Partial Take-Profit (30%-50% @ +1.0R / +1.2R / +1.5R) & Chandelier Trail (2.5x..4.5x ATR)
     - Sweep Risk % per trade (2.0%..5.0%), Leverage (x1.5/2 vs x2/3 vs x3/4 vs x4/5), OpenRisk Cap (8%..16%)
     - Exact Isolated-Margin Liquidation Simulation (counts REAL liquidations at high leverage!)
  2. GOLD & SILVER (PAXG 6Y $1,250 & $10k + Real 2-Slot GC+SI 2025-2026 $1,250):
     - Sweep Leverage (x4 / x6 / x8 / x10), Risk % (1.5% / 2.0% / 2.5% / 3.0%)
     - Sweep SL (1.5x / 1.8x / 2.0x / 2.5x), BE (1.0R / 1.2R / 1.5R), PYR (0.5x / 1.0x / 1.5x @ 1.5R / 2.0R), Trail
  3. US STOCKS (119 US Stocks 1D, $770.98 LIVE & $10k):
     - Sweep Sizing SL (1.5x / 1.8x / 2.0x / 2.5x ATR keeping HardSL 4.5x), Risk % (2.0% / 2.5% / 3.0% / 3.5%), Leverage (x2 / x3 / x4)
  4. UNIFIED 3-PILLAR EFFICIENT FRONTIER (IS 2021-2023, OOS 2024-2026, 2x Fees Stress, Monthly Rebalance & Risk Parity 60D)

Saves permanent reproducible comparison artifacts:
  - backend/benchmarks/sizing_leverage_study.md
  - backend/benchmarks/sizing_leverage_study.json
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


# ---------------------------------------------------------------------------
# 1. Generalized Crypto Simulator (with exact Isolated Margin Liquidation!)
# ---------------------------------------------------------------------------
def sim_crypto_study(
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
    fee_open, fee_close = 0.0004 * fee_mult, 0.0006 * fee_mult
    fund_per_day = 0.0003 * fee_mult
    day_ms = 86_400_000

    # Tunable levers (defaults = exact V3 Clean baseline!)
    long_risk = float(cfg.get("long_risk", 2.5))
    short_risk = float(cfg.get("short_risk", 2.0))
    lev_major = float(cfg.get("lev_major", 2.0))
    lev_alt = float(cfg.get("lev_alt", 1.5))
    max_slots = int(cfg.get("max_slots", 5))
    max_short_slots = int(cfg.get("max_short_slots", 3))
    max_port_risk_pct = float(cfg.get("max_port_risk_pct", 8.0))
    sl_mult_l = float(cfg.get("sl_mult_l", 2.5))
    sl_mult_s = float(cfg.get("sl_mult_s", 2.5))
    be_r_l = float(cfg.get("be_r_l", 1.5))
    be_r_s = float(cfg.get("be_r_s", 1.5))
    be_plus_r = float(cfg.get("be_plus_r", 0.12))
    pyr_r_l = float(cfg.get("pyr_r_l", 1.8))
    pyr_r_s = float(cfg.get("pyr_r_s", 1.8))
    pyr_frac_l = float(cfg.get("pyr_frac_l", 0.5))
    pyr_frac_s = float(cfg.get("pyr_frac_s", 0.5))
    trail_l = float(cfg.get("trail_l", 4.0))
    trail_s = float(cfg.get("trail_s", 3.5))
    partial_tp_r = float(cfg.get("partial_tp_r", 0.0))
    partial_frac = float(cfg.get("partial_frac", 0.0))
    fund_cap_3d = float(cfg.get("fund_cap_3d", 0.0003))
    dd_throttle = bool(cfg.get("dd_throttle", False))  # Dynamic DD governor: halve risk when DD < -15%
    slot_not_mult = float(cfg.get("slot_not_mult", 1.5))
    port_lev_cap_mult = float(cfg.get("port_lev_cap_mult", 1.25))

    all_ts = sorted({int(t) for t in prepped["BTCUSDT"]["ts"] if sy <= bs._year_of(int(t)) <= ey})
    eq = float(cap)
    peak_eq = float(cap)
    open_pos: Dict[str, Dict[str, Any]] = {}
    cd_until: Dict[str, int] = {}
    trades: List[Dict[str, Any]] = []
    deq: Dict[str, float] = {}
    liqs = 0
    notl_ratios: List[float] = []
    hold_days_list: List[float] = []
    be_hits = 0
    pyr_hits = 0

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

            # Exact Isolated-Margin Liquidation Check (MMR ~ 1% + buffer -> liq at ~95% of 1/lev move!)
            liq_dist = (0.95 / max(1.0, p["lev"]))
            liq_px = p["entry"] * (1.0 - liq_dist) if side == "LONG" else p["entry"] * (1.0 + liq_dist)
            is_liq = (side == "LONG" and bl <= liq_px and p["sl"] <= liq_px) or (side == "SHORT" and bh >= liq_px and p["sl"] >= liq_px)

            ex = None
            rsn = None
            if is_liq:
                ex = liq_px
                rsn = "LIQUIDATION"
                liqs += 1
            elif side == "LONG" and bl <= p["sl"]:
                ex = min(bo, p["sl"])
                rsn = "HARD_SL"
            elif side == "SHORT" and bh >= p["sl"]:
                ex = max(bo, p["sl"])
                rsn = "HARD_SL"
            elif side == "LONG" and kind == "MR":
                if (idx > 0 and bc > d["c"][idx - 1]) or d["rsi2"][idx] > 75.0 or days_h >= 10.0:
                    ex = bc
                    rsn = "MR_LONG_EXIT"
            elif side == "LONG" and kind == "TR":
                if d["st"][idx] == -1:
                    ex = bc
                    rsn = "ST_FLIP"
                elif bc < d["ema50"][idx] and bc > p["entry"] and p["sd"] > 0 and ((bc - p["entry"]) / p["sd"]) >= 0.3:
                    ex = bc
                    rsn = "PP_EMA50"
            elif side == "SHORT" and kind == "TR":
                if d["st"][idx] == 1:
                    ex = bc
                    rsn = "ST_FLIP"
                elif bc > d["ema50"][idx] and bc < p["entry"] and p["sd"] > 0 and ((p["entry"] - bc) / p["sd"]) >= 0.3:
                    ex = bc
                    rsn = "PP_EMA50"

            if ex is not None:
                gross = ((ex - p["entry"]) * p["qty"]) if side == "LONG" else ((p["entry"] - ex) * p["qty"])
                net = gross - p["fee"] - abs(p["qty"] * ex) * fee_close - p["funding"]
                margin_pos = abs(p["entry"] * p["qty"]) / max(1.0, p["lev"])
                if net < -margin_pos:
                    net = -margin_pos
                eq = max(10.0, eq + net)
                peak_eq = max(peak_eq, eq)
                trades.append({"sym": sym, "side": side, "kind": kind, "close_year": bs._year_of(t), "pnl_usd": net + p["realized_pt"], "reason": rsn})
                hold_days_list.append(days_h)
                if rsn in ("HARD_SL", "LIQUIDATION") and (net + p["realized_pt"]) < 0:
                    cd_until[sym] = t + 2 * day_ms
                del open_pos[sym]
                closed_syms.add(sym)
                continue

            if kind == "TR":
                # Optional Partial TP1 (takes partial_frac at +partial_tp_r and locks BE!)
                if partial_tp_r > 0 and partial_frac > 0 and not p["pt_done"] and p["sd"] > 0:
                    pt_px = (p["ie"] + partial_tp_r * p["sd"]) if side == "LONG" else (p["ie"] - partial_tp_r * p["sd"])
                    hit_pt = (side == "LONG" and bh >= pt_px) or (side == "SHORT" and bl <= pt_px)
                    if hit_pt:
                        fill_pt = max(bo, pt_px) if side == "LONG" else min(bo, pt_px)
                        cq = p["qty"] * partial_frac
                        pt_gross = ((fill_pt - p["entry"]) * cq) if side == "LONG" else ((p["entry"] - fill_pt) * cq)
                        pt_net = pt_gross - abs(cq * fill_pt) * fee_open
                        eq = max(10.0, eq + pt_net)
                        peak_eq = max(peak_eq, eq)
                        p["qty"] -= cq
                        p["realized_pt"] += pt_net
                        p["pt_done"] = True
                        if side == "LONG":
                            p["sl"] = max(p["sl"], min(p["ie"] + be_plus_r * p["sd"], bc * 0.998))
                        else:
                            p["sl"] = min(p["sl"], max(p["ie"] - be_plus_r * p["sd"], bc * 1.002))
                        p["be"] = True
                        be_hits += 1

                if not p["be"]:
                    if side == "LONG" and be_r_l > 0 and bh >= p["ie"] + be_r_l * p["sd"]:
                        p["sl"] = max(p["sl"], min(p["ie"] + be_plus_r * p["sd"], bc * 0.998))
                        p["be"] = True
                        be_hits += 1
                    elif side == "SHORT" and be_r_s > 0 and bl <= p["ie"] - be_r_s * p["sd"]:
                        p["sl"] = min(p["sl"], max(p["ie"] - be_plus_r * p["sd"], bc * 1.002))
                        p["be"] = True
                        be_hits += 1

                if p["be"] and not p["pyr"]:
                    if side == "LONG" and pyr_frac_l > 0 and pyr_r_l > 0 and bh >= p["ie"] + pyr_r_l * p["sd"]:
                        ppx = max(bo, p["ie"] + pyr_r_l * p["sd"])
                        lev_p = lev_major if sym in ("BTCUSDT", "ETHUSDT") else lev_alt
                        add_q = min(p["iq"] * pyr_frac_l, ((eq / max_slots) * lev_p * 0.90) / max(ppx, 1e-9))
                        if add_q * ppx >= (100.0 if sym in ("BTCUSDT", "ETHUSDT") else 20.0):
                            nq = p["qty"] + add_q
                            p["entry"] = (p["entry"] * p["qty"] + ppx * add_q) / nq
                            p["qty"] = nq
                            p["fee"] += add_q * ppx * fee_close
                            p["sl"] = max(p["sl"], p["ie"] + 0.25 * p["sd"])
                            p["pyr"] = True
                            pyr_hits += 1
                    elif side == "SHORT" and pyr_frac_s > 0 and pyr_r_s > 0 and bl <= p["ie"] - pyr_r_s * p["sd"]:
                        ppx = min(bo, p["ie"] - pyr_r_s * p["sd"])
                        lev_p = lev_major if sym in ("BTCUSDT", "ETHUSDT") else lev_alt
                        add_q = min(p["iq"] * pyr_frac_s, ((eq / max_slots) * lev_p * 0.90) / max(ppx, 1e-9))
                        if add_q * ppx >= (100.0 if sym in ("BTCUSDT", "ETHUSDT") else 20.0):
                            nq = p["qty"] + add_q
                            p["entry"] = (p["entry"] * p["qty"] + ppx * add_q) / nq
                            p["qty"] = nq
                            p["fee"] += add_q * ppx * fee_close
                            p["sl"] = min(p["sl"], p["ie"] - 0.25 * p["sd"])
                            p["pyr"] = True
                            pyr_hits += 1

                if side == "LONG":
                    p["best"] = max(p["best"], bh, bc)
                    csl = min(p["best"] - trail_l * atr_v, bc * 0.998)
                    if csl > p["sl"]:
                        p["sl"] = csl
                else:
                    p["best"] = min(p["best"], bl, bc)
                    csl = max(p["best"] + trail_s * atr_v, bc * 1.002)
                    if csl < p["sl"]:
                        p["sl"] = csl
            p["last"] = bc

        breg = btc_reg.get(t, {"is_bull": True, "st_dir": 1, "ann_vol": 0.50})
        btc_bull = bool(breg["is_bull"])
        btc_bear = (not btc_bull) and (int(breg["st_dir"]) == -1)
        eff_vol = max(breg["ann_vol"], btc_vol10.get(t, 0.50))
        vol_mult = max(0.45, 0.55 / eff_vol) if eff_vol > 0.55 else 1.0
        cur_dd_pct = ((eq - peak_eq) / max(peak_eq, 1e-9)) * 100.0
        dd_mult = 0.55 if (dd_throttle and cur_dd_pct <= -15.0) else (0.75 if (dd_throttle and cur_dd_pct <= -10.0) else 1.0)

        cands = []
        for sym, d in prepped.items():
            if sym in open_pos or sym in closed_syms:
                continue
            idx = d["ts_map"].get(t)
            if idx is None or idx < 150 or cd_until.get(sym, 0) > t:
                continue
            bc, atr_v = d["c"][idx], d["atr"][idx]
            e50, e140 = d["ema50"][idx], d["ema140"][idx]
            st_now, st_prev = int(d["st"][idx]), int(d["st"][idx - 1])
            ker_ok = bool(d["ker10"][idx] >= 0.25)
            wk_bull = bool(bc > e140)
            btc_ok = True if sym in ("BTCUSDT", "ETHUSDT") else btc_bull
            low_atr_pts = max(0.0, min(50.0, 50.0 - (atr_v / max(bc, 1e-9)) * 500.0))
            ext_atr = (bc - e50) / max(atr_v, 1e-9)
            fv = float(d["f_3d"][idx]) if "f_3d" in d else 0.0001

            if ker_ok and st_now == 1 and st_prev == -1 and bc > e50 and wk_bull and btc_ok and ext_atr <= 3.5:
                if fund_cap_3d > 0 and fv > fund_cap_3d:
                    continue
                cands.append((100.0 + low_atr_pts, sym, "LONG", "TR", bc, bc - sl_mult_l * atr_v, long_risk * vol_mult * dd_mult))
            elif sym in bluechips and bc > e50 and wk_bull and btc_ok and d["rsi2"][idx] < 12.0:
                if fund_cap_3d > 0 and fv > fund_cap_3d:
                    continue
                cands.append((min(99.9, 50.0 + low_atr_pts * 0.5 + (12.0 - d["rsi2"][idx])), sym, "LONG", "MR", bc, bc - 2.5 * atr_v, long_risk * vol_mult * dd_mult))
            elif ker_ok and btc_bear and bc < e50 and e50 < e140:
                if fund_cap_3d > 0 and fv < -fund_cap_3d:
                    continue
                if st_now == -1 and st_prev == 1:
                    cands.append((105.0 + low_atr_pts, sym, "SHORT", "TR", bc, bc + sl_mult_s * atr_v, short_risk * vol_mult * dd_mult))
                elif st_now == -1 and d["h"][idx] >= d["ema20"][idx] and bc < d["ema20"][idx] and d["c"][idx - 1] >= d["ema20"][idx - 1]:
                    cands.append((102.0 + low_atr_pts, sym, "SHORT", "TR", bc, bc + sl_mult_s * atr_v, short_risk * vol_mult * dd_mult))

        cands.sort(key=lambda x: x[0], reverse=True)
        opened_today = 0
        for _, sym, side, kind, ep, sl, eff_r in cands:
            if len(open_pos) >= max_slots or opened_today >= 2:
                break
            if kind == "MR" and sum(1 for op in open_pos.values() if op["kind"] == "MR") >= 2:
                continue
            if side == "SHORT" and sum(1 for op in open_pos.values() if op["side"] == "SHORT") >= max_short_slots:
                continue
            if max_port_risk_pct > 0:
                cur_open_r = sum(
                    max(0.0, ((op["entry"] - op["sl"]) if op["side"] == "LONG" else (op["sl"] - op["entry"])) * op["qty"])
                    for op in open_pos.values() if op["side"] == side
                ) / max(eq, 1e-9) * 100.0
                if cur_open_r + eff_r > max_port_risk_pct:
                    continue
            lev = lev_major if sym in ("BTCUSDT", "ETHUSDT") else lev_alt
            ex_not = sum(abs(op["qty"] * op["last"]) for op in open_pos.values())
            avail_m = max(0.0, eq - sum(abs(op["qty"] * op["last"]) / op["lev"] for op in open_pos.values()))

            # Generalized Risk-Sized Order with custom slot/port multipliers
            sd = abs(ep - sl)
            if ep <= 0 or sd <= 0 or eq < 10.0:
                continue
            risk_usd = eq * (max(0.25, min(eff_r, 10.0)) / 100.0)
            raw_notl = (risk_usd / sd) * ep
            max_slot_notl = (eq / max_slots) * lev * slot_not_mult
            max_port_notl = eq * lev * port_lev_cap_mult
            rem_port_notl = max(0.0, max_port_notl - ex_not)
            notl = min(raw_notl, max_slot_notl, rem_port_notl)
            qty = notl / ep if notl >= eq * 0.03 else 0.0
            mrg = notl / max(1.0, lev)

            min_not = 100.0 if sym in ("BTCUSDT", "ETHUSDT") else 20.0
            if notl < min_not:
                rq = min_not / ep
                if (sd * rq / max(eq, 1e-9)) * 100.0 <= min(eff_r * 1.35, 6.5) and (min_not / lev) <= avail_m * 0.92:
                    qty, notl, mrg = rq, min_not, min_not / lev
                else:
                    continue
            if mrg > avail_m * 0.92:
                mrg = avail_m * 0.90
                notl = mrg * lev
                qty = notl / ep
                if notl < min_not:
                    continue
            notl_ratios.append(notl / max(eq, 1e-9))
            open_pos[sym] = {
                "sym": sym, "side": side, "kind": kind, "lev": lev, "entry": ep, "ie": ep, "qty": qty, "iq": qty,
                "sl": sl, "sd": sd, "be": False, "pyr": False, "pt_done": False, "realized_pt": 0.0,
                "best": ep, "fee": notl * fee_open, "funding": 0.0, "open_ts": t, "last": ep,
            }
            opened_today += 1
        upnl = sum((((op["last"] - op["entry"]) if op["side"] == "LONG" else (op["entry"] - op["last"])) * op["qty"] - op["fee"] - op["funding"]) for op in open_pos.values())
        cur_eq_tot = max(10.0, eq + upnl)
        peak_eq = max(peak_eq, cur_eq_tot)
        deq[bs._date_str(t)] = cur_eq_tot

    diag = {
        "liqs": liqs,
        "avg_notional_pct": round(float(np.mean(notl_ratios)) * 100.0, 1) if notl_ratios else 0.0,
        "avg_hold_days": round(float(np.mean(hold_days_list)), 1) if hold_days_list else 0.0,
        "be_hits": be_hits,
        "pyr_hits": pyr_hits,
    }
    return deq, trades, diag


# ---------------------------------------------------------------------------
# 2. Generalized Gold & Silver Simulator
# ---------------------------------------------------------------------------
def sim_gold_study(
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
    open_pos: Dict[str, Dict[str, Any]] = {}
    cd_until: Dict[str, int] = {}
    trades: List[Dict[str, Any]] = []
    deq: Dict[str, float] = {}

    base_risk = float(cfg.get("risk_pct", 2.0))
    max_lev = float(cfg.get("max_lev", 6.0))
    sl_mult = float(cfg.get("sl_mult", 2.0))
    be_r = float(cfg.get("be_r", 1.5))
    pyr_r = float(cfg.get("pyr_r", 2.0))
    pyr_frac = float(cfg.get("pyr_frac", 1.0))
    trail_after_r = float(cfg.get("trail_after_r", 4.0))
    trail_mult = float(cfg.get("trail_mult", 5.0))
    hawk_scale = float(cfg.get("hawk_scale", 0.60))
    notl_ratios: List[float] = []

    for t in all_ts:
        closed_syms = set()
        for sym in list(open_pos.keys()):
            d = prepped[sym]
            idx = d["ts_map"].get(t)
            if idx is None or idx < 65:
                continue
            p = open_pos[sym]
            bo, bh, bl, bc = d["o"][idx], d["h"][idx], d["l"][idx], d["c"][idx]
            atr_v = d["atr"][idx]
            side, kind = p["side"], p["kind"]
            days_h = (t - p["open_ts"]) / 86_400_000.0
            ex = None
            rsn = None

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
                gross = ((ex - p["entry"]) * p["qty"]) if side == "LONG" else ((p["entry"] - ex) * p["qty"])
                net = gross - p["fee"] - abs(p["qty"] * ex) * fee_side
                eq = max(10.0, eq + net)
                trades.append({"sym": sym, "side": side, "kind": kind, "close_year": bs._year_of(t), "pnl_usd": net, "reason": rsn})
                if rsn == "HARD_SL" and net < 0:
                    cd_until[sym] = t + 2 * bar_ms
                del open_pos[sym]
                closed_syms.add(sym)
                continue

            if kind == "TR" and side == "LONG":
                p["best"] = max(p["best"], bh, bc)
                if not p["be"] and bh >= p["ie"] + be_r * p["sd"]:
                    p["sl"] = max(p["sl"], p["ie"] + 0.15 * p["sd"])
                    p["be"] = True
                if p["be"] and not p["pyr"] and pyr_frac > 0 and bh >= p["ie"] + pyr_r * p["sd"]:
                    ppx = max(bo, p["ie"] + pyr_r * p["sd"])
                    tot_not = sum(abs(op["qty"] * op["last"]) for op in open_pos.values())
                    add_q = min(p["iq"] * pyr_frac, max(0.0, eq * max_lev * 1.05 - tot_not) / max(ppx, 1e-9))
                    if use_min_lot:
                        spec = bot_mt5_bridge.get_mt5_contract_spec(sym, "GOLD")
                        su = float(spec["lot_step"]) * float(spec["contract_size"])
                        mu = float(spec["min_lot"]) * float(spec["contract_size"])
                        add_q = math.floor((add_q + 1e-9) / su) * su
                        if add_q < mu:
                            add_q = 0.0
                    if add_q > 0:
                        used_bm = sum(abs(op["qty"] * op["last"]) / 20.0 for op in open_pos.values())
                        if (add_q * ppx / 20.0) <= max(0.0, (eq - used_bm) * 0.92):
                            nq = p["qty"] + add_q
                            p["entry"] = (p["entry"] * p["qty"] + ppx * add_q) / nq
                            p["qty"] = nq
                            p["fee"] += add_q * ppx * fee_side
                            p["sl"] = max(p["sl"], p["ie"] + 0.25 * p["sd"])
                            p["pyr"] = True
                if trail_after_r > 0 and (p["best"] - p["ie"]) >= trail_after_r * p["sd"]:
                    csl = min(p["best"] - trail_mult * atr_v, bc * 0.998)
                    if csl > p["sl"]:
                        p["sl"] = csl
            p["last"] = bc

        cands = []
        for sym, d in prepped.items():
            if sym in open_pos or sym in closed_syms:
                continue
            idx = d["ts_map"].get(t)
            if idx is None or idx < 65 or cd_until.get(sym, 0) > t:
                continue
            c5_now, c5_prev = int(d["c5_b"][idx]), int(d["c5_b"][idx - 1])
            bc, atr_v = d["c"][idx], d["atr"][idx]
            lm = hawk_scale if (hawk_scale < 0.999 and d.get("hawkish") is not None and d["hawkish"][idx]) else 1.0
            if d["htf_bull"][idx] and d["wk_bull"][idx] and c5_now >= 4 and c5_prev < 4 and d["chop14"][idx] < 58.0:
                cands.append((100.0 + float(d["adx"][idx]), sym, "LONG", "TR", bc, bc - sl_mult * atr_v, base_risk, lm))
            elif d["htf_bull"][idx] and d["wk_bull"][idx] and d["rsi2"][idx] < 15.0 and d["crsi"][idx] < 22.0 and d["ibs"][idx] <= 0.30:
                cands.append((80.0 + (15.0 - d["rsi2"][idx]), sym, "LONG", "MR", bc, bc - 2.5 * atr_v, base_risk, lm))
            elif d["htf_bear"][idx] and d["wk_bear"][idx] and d["rsi2"][idx] > 88.0 and d["ibs"][idx] >= 0.70:
                cands.append((float(d["rsi2"][idx]), sym, "SHORT", "MR", bc, bc + 2.5 * atr_v, base_risk, 1.0))

        cands.sort(key=lambda x: x[0], reverse=True)
        for _, sym, side, kind, ep, sl, eff_r, lm in cands:
            if len(open_pos) >= 2:
                break
            ex_not = sum(abs(op["qty"] * op["last"]) for op in open_pos.values())
            cur_r = sum(max(0.0, ((op["entry"] - op["sl"]) if op["side"] == "LONG" else (op["sl"] - op["entry"])) * op["qty"]) for op in open_pos.values())
            avail_m = max(0.0, eq - sum(abs(op["qty"] * op["last"]) / 20.0 for op in open_pos.values()))
            qty, notl, mrg, _ = bot_engine.compute_risk_sized_order(eq, ep, sl, eff_r, max_lev, 2, ex_not, vol_scale=lm)
            if use_min_lot:
                acct_s = {"mode": "LIVE", "exchange": "EXNESS_CFD", "mt5_bridge": {"configured": True}, "daily_max_loss_pct": max(6.0, base_risk * 3.0), "max_slots": 2}
                ok_g, qty, notl, mrg, _ = bot_engine._apply_exchange_minimum_guard(
                    acct=acct_s, exec_mode="LIVE", sym=sym, strat_market="GOLD",
                    live_p=ep, sl_ref=sl, eq_now=eq, risk_pct=eff_r, max_lev=max_lev, usable_margin=avail_m * 0.92,
                    qty=qty, notional_usd=notl, margin_usd=mrg,
                    current_open_risk_pct=(cur_r / max(eq, 1e-9)) * 100.0, existing_notional=ex_not, daily_max_loss_pct=max(6.0, base_risk * 3.0),
                )
                if not ok_g:
                    continue
            if qty <= 0:
                continue
            notl_ratios.append(notl / max(eq, 1e-9))
            open_pos[sym] = {
                "sym": sym, "side": side, "kind": kind, "entry": ep, "ie": ep, "qty": qty, "iq": qty,
                "sl": sl, "sd": abs(ep - sl), "be": False, "pyr": False,
                "best": ep, "fee": notl * fee_side, "open_ts": t, "last": ep,
            }
        upnl = sum((((op["last"] - op["entry"]) if op["side"] == "LONG" else (op["entry"] - op["last"])) * op["qty"] - op["fee"]) for op in open_pos.values())
        deq[bs._date_str(t)] = max(10.0, eq + upnl)
    return deq, trades, {"avg_notional_pct": round(float(np.mean(notl_ratios)) * 100.0, 1) if notl_ratios else 0.0}


# ---------------------------------------------------------------------------
# 3. Generalized US Stocks Simulator
# ---------------------------------------------------------------------------
def sim_us_study(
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
    max_slots = int(cfg.get("max_slots", 5))
    long_risk = float(cfg.get("long_risk", 2.5))
    short_risk = float(cfg.get("short_risk", 1.8))
    max_lev = float(cfg.get("max_lev", 2.0))
    sizing_sl_mult = float(cfg.get("sizing_sl_mult", 2.5))
    hard_sl_mult = float(cfg.get("hard_sl_mult", 4.5))
    dc_bear_core = bool(cfg.get("dc_bear_core", True))

    spy = prepped["SPY"]
    spy_dates = [(bs._date_str(int(t)), int(t)) for t in spy["ts"] if sy <= bs._year_of(int(t)) <= ey]
    eq = float(cap); open_pos = {}; cd_idx = {}; p_in = []; p_out = {}; trades = []; deq = {}
    notl_ratios: List[float] = []

    for day_i, (dstr, t) in enumerate(spy_dates):
        for sym, rsn in list(p_out.items()):
            if sym not in open_pos: continue
            d = prepped[sym]; idx = d["date_map"].get(dstr)
            if idx is None: continue
            p = open_pos[sym]; ex = d["o"][idx]
            gross = ((ex - p["entry"]) * p["qty"]) if p["side"] == "LONG" else ((p["entry"] - ex) * p["qty"])
            net = gross - p["fee"] - abs(p["qty"] * ex) * fee_side
            eq = max(10.0, eq + net)
            trades.append({"sym": sym, "side": p["side"], "kind": p["kind"], "close_year": bs._year_of(t), "pnl_usd": net, "reason": rsn})
            del open_pos[sym]
        p_out.clear()

        p_in.sort(key=lambda x: x[0], reverse=True)
        for _, sym, side, kind, sig_c, sig_atr, eff_r in p_in:
            if len(open_pos) >= max_slots or sym in open_pos: continue
            if side == "SHORT" and sum(1 for op in open_pos.values() if op["side"] == "SHORT") >= 2: continue
            d = prepped[sym]; idx = d["date_map"].get(dstr)
            if idx is None: continue
            op = d["o"][idx]
            if op <= 0 or sig_c <= 0: continue
            gap = (op / sig_c) - 1.0
            if side == "LONG" and (gap > 0.01 or gap < -0.05): continue
            if side == "SHORT" and (gap < -0.02 or gap > 0.04): continue
            ssl = round(op - sizing_sl_mult * sig_atr, 2) if side == "LONG" else round(op + 2.5 * sig_atr, 2)
            hsl = round(op - hard_sl_mult * sig_atr, 2) if side == "LONG" else ssl
            if ssl <= 0 or hsl <= 0: continue
            ex_not = sum(abs(o["qty"] * o["last"]) for o in open_pos.values())
            cur_r = sum(max(0.0, ((o["entry"] - o["ssl"]) if o["side"] == "LONG" else (o["ssl"] - o["entry"])) * o["qty"]) for o in open_pos.values())
            avail_m = max(0.0, eq - ex_not / 5.0)
            qty, notl, mrg, _ = bot_engine.compute_risk_sized_order(eq, op, ssl, eff_r, max_lev, max_slots, ex_not)
            if use_min_lot:
                acct_s = {"mode": "LIVE", "exchange": "EXNESS_CFD", "mt5_bridge": {"configured": True}, "daily_max_loss_pct": max(5.0, long_risk * 2.5), "max_slots": max_slots}
                ok_g, qty, notl, mrg, _ = bot_engine._apply_exchange_minimum_guard(
                    acct=acct_s, exec_mode="LIVE", sym=sym, strat_market="US_STOCK", live_p=op, sl_ref=ssl, eq_now=eq, risk_pct=eff_r, max_lev=max_lev, usable_margin=avail_m * 0.92,
                    qty=qty, notional_usd=notl, margin_usd=mrg, current_open_risk_pct=(cur_r / max(eq, 1e-9)) * 100.0, existing_notional=ex_not, daily_max_loss_pct=max(5.0, long_risk * 2.5),
                )
                if not ok_g: continue
            if qty <= 0: continue
            notl_ratios.append(notl / max(eq, 1e-9))
            open_pos[sym] = {"sym": sym, "side": side, "kind": kind, "entry": op, "ie": op, "qty": qty, "ssl": ssl, "hsl": hsl, "sd": abs(op - ssl), "best": op, "be": False, "fee": notl * fee_side, "open_ts": t, "last": op}
        p_in.clear()

        for sym in list(open_pos.keys()):
            d = prepped[sym]; idx = d["date_map"].get(dstr)
            if idx is None: continue
            p = open_pos[sym]; bo, bh, bl, bc = d["o"][idx], d["h"][idx], d["l"][idx], d["c"][idx]
            atr_v = d["atr"][idx]; days_h = (t - p["open_ts"]) / 86_400_000.0
            if p["side"] == "LONG" and bl <= p["hsl"]:
                ex = min(bo, p["hsl"])
                net = (ex - p["entry"]) * p["qty"] - p["fee"] - abs(p["qty"] * ex) * fee_side
                eq = max(10.0, eq + net); trades.append({"sym": sym, "side": "LONG", "kind": p["kind"], "close_year": bs._year_of(t), "pnl_usd": net, "reason": "HARD_SL"})
                cd_idx[sym] = day_i + 1; del open_pos[sym]; continue
            if p["side"] == "SHORT" and bh >= p["hsl"]:
                ex = max(bo, p["hsl"])
                net = (p["entry"] - ex) * p["qty"] - p["fee"] - abs(p["qty"] * ex) * fee_side
                eq = max(10.0, eq + net); trades.append({"sym": sym, "side": "SHORT", "kind": p["kind"], "close_year": bs._year_of(t), "pnl_usd": net, "reason": "HARD_SL"})
                cd_idx[sym] = day_i + 2; del open_pos[sym]; continue
            p["last"] = bc
            if p["side"] == "LONG":
                if t >= p["open_ts"] and (bc > d["ema4"][idx] or d["rsi2"][idx] > 75.0 or days_h >= 16.0):
                    p_out[sym] = "MR_EXIT"
            elif p["side"] == "SHORT" and p["kind"] == "TR":
                p["best"] = min(p["best"], bl, bc)
                if not p["be"] and bl <= p["ie"] - 1.5 * p["sd"]: p["hsl"] = min(p["hsl"], p["ie"] - 0.15 * p["sd"]); p["be"] = True
                csl = max(p["best"] + 3.0 * atr_v, bc * 1.002)
                if csl < p["hsl"]: p["hsl"] = csl
                if t > p["open_ts"] and (not spy_reg.get(t, {}).get("is_death_cross", False)):
                    p_out[sym] = "CORE_SHORT_EXIT"

        sreg = spy_reg.get(t, {"is_bull": False, "ema50_up": True, "ann_vol_20": 0.14, "is_death_cross": False})
        svol = float(sreg["ann_vol_20"])
        vol_mult = min(1.0, max(0.45, 0.16 / svol)) if svol > 0.16 else 1.0
        if sreg["is_bull"] and sreg["ema50_up"]:
            for sym, d in prepped.items():
                if sym == "SPY" or sym in open_pos or cd_idx.get(sym, -1) >= day_i: continue
                idx = d["date_map"].get(dstr)
                if idx is None or idx < 205: continue
                bc, m2 = d["c"][idx], d["ma200"][idx]
                if not np.isfinite(m2) or bc <= m2 or d["ema50"][idx] <= m2 or bc <= d["ema50"][idx]: continue
                if d["rsi2"][idx] < 20.0 and d["crsi"][idx] < 18.0 and d["cmf"][idx] > 0.0:
                    h252 = d["h252"][idx] if np.isfinite(d["h252"][idx]) and d["h252"][idx] > 0 else bc
                    p_in.append((100.0 + max(0.0, min(1.0, bc / h252)) * 50.0, sym, "LONG", "MR", bc, d["atr"][idx], long_risk * vol_mult))
        if dc_bear_core and sreg["is_death_cross"] and (not sreg["is_bull"]):
            for sym in ("QQQ", "SPY", "IWM"):
                if sym not in prepped or sym in open_pos or cd_idx.get(sym, -1) >= day_i: continue
                d = prepped[sym]; idx = d["date_map"].get(dstr)
                if idx is None or idx < 205: continue
                bc = d["c"][idx]
                if d["st"][idx] == -1 and bc < d["ema50"][idx] and d["ker10"][idx] >= 0.25:
                    p_in.append((120.0, sym, "SHORT", "TR", bc, d["atr"][idx], short_risk * vol_mult))
        upnl = sum((((o["last"] - o["entry"]) if o["side"] == "LONG" else (o["entry"] - o["last"])) * o["qty"] - o["fee"]) for o in open_pos.values())
        deq[dstr] = max(10.0, eq + upnl)
    return deq, trades, {"avg_notional_pct": round(float(np.mean(notl_ratios)) * 100.0, 1) if notl_ratios else 0.0}


def main() -> None:
    gd, cd, ud = bs.ensure_market_cache(bs.DEFAULT_CACHE_DIR, refresh=False)
    md, fd = bs.ensure_v3_aux_cache(bs.DEFAULT_CACHE_DIR, list(cd["symbols"].keys()), refresh=False)
    paxg = {"XAUUSD": bs.prepare_gold_symbol("XAUUSD", gd["PAXG_4h"], gd["PAXG_1D"], macro_data=md)}
    gcsi = {
        "XAUUSD": bs.prepare_gold_symbol("XAUUSD", gd["XAUUSD_4h"], gd["XAUUSD_1D"], macro_data=md),
        "XAGUSD": bs.prepare_gold_symbol("XAGUSD", gd["XAGUSD_4h"], gd["XAGUSD_1D"], macro_data=md),
    }
    crypto_prep, btc_reg, btc_vol10 = bs.prepare_crypto_universe(cd["symbols"], funding_data=fd)
    us_prep, spy_reg = bs.prepare_us_universe(ud["symbols"])

    results: Dict[str, Any] = {
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "capital_live": {"gold": 1250.0, "crypto": 1520.39, "us": 770.98, "total": 3541.37},
        "crypto_sl_be_pyr_tp": [],
        "crypto_risk_leverage": [],
        "gold_sizing_leverage": [],
        "us_sizing_leverage": [],
        "frontier_3pillar": [],
    }

    # =========================================================================
    # SECTION 1A: CRYPTO SL / BE-LOCK / PYRAMID / PARTIAL TP / TRAIL SWEEP
    # =========================================================================
    print("=== 1A. CRYPTO TRADE MANAGEMENT SWEEP (SL / BE / PYR / PARTIAL TP / TRAIL) — $1,520.39 LIVE ===")
    c_mgmt_tests = [
        ("V3_BASE (SL2.5 BE1.5 PYR1.8×0.5 Tr4/3.5)", {}),
        # Tighter SL -> increases notional per trade automatically!
        ("SL_2.0x (both) · BE1.5 PYR1.8", {"sl_mult_l": 2.0, "sl_mult_s": 2.0}),
        ("SL_1.8x (both) · BE1.5 PYR1.8", {"sl_mult_l": 1.8, "sl_mult_s": 1.8}),
        ("SL_2.2x (both) · BE1.5 PYR1.8", {"sl_mult_l": 2.2, "sl_mult_s": 2.2}),
        ("SL_2.0x_ShortOnly (L2.5/S2.0)", {"sl_mult_l": 2.5, "sl_mult_s": 2.0}),
        # Faster BE & Pyramid (fixes 'waiting for -26% drop'!)
        ("FastBE_1.0R + PYR_1.3R×0.5", {"be_r_l": 1.0, "be_r_s": 1.0, "pyr_r_l": 1.3, "pyr_r_s": 1.3}),
        ("FastBE_1.2R + PYR_1.5R×0.5", {"be_r_l": 1.2, "be_r_s": 1.2, "pyr_r_l": 1.5, "pyr_r_s": 1.5}),
        ("FastBE_1.0R + PYR_1.5R×0.75", {"be_r_l": 1.0, "be_r_s": 1.0, "pyr_r_l": 1.5, "pyr_r_s": 1.5, "pyr_frac_l": 0.75, "pyr_frac_s": 0.75}),
        ("FastBE_1.2R + PYR_1.5R×1.0", {"be_r_l": 1.2, "be_r_s": 1.2, "pyr_r_l": 1.5, "pyr_r_s": 1.5, "pyr_frac_l": 1.0, "pyr_frac_s": 1.0}),
        ("V3_BE1.5 + PYR_1.8R×1.0 (Bigger PYR)", {"pyr_frac_l": 1.0, "pyr_frac_s": 1.0}),
        ("ShortFast (S:SL2.0 BE1.0 PYR1.3 Tr2.8)", {"sl_mult_s": 2.0, "be_r_s": 1.0, "pyr_r_s": 1.3, "trail_s": 2.8}),
        # Tighter SL + Faster BE/PYR combo
        ("SL2.0 + BE1.2 + PYR1.5×0.75", {"sl_mult_l": 2.0, "sl_mult_s": 2.0, "be_r_l": 1.2, "be_r_s": 1.2, "pyr_r_l": 1.5, "pyr_r_s": 1.5, "pyr_frac_l": 0.75, "pyr_frac_s": 0.75}),
        # Partial TP vs Runner
        ("PartialTP 40%@+1.0R + Trail", {"partial_tp_r": 1.0, "partial_frac": 0.40}),
        ("PartialTP 40%@+1.5R + Trail", {"partial_tp_r": 1.5, "partial_frac": 0.40}),
        ("PartialTP 50%@+1.2R + Trail", {"partial_tp_r": 1.2, "partial_frac": 0.50}),
        # Trail tightness
        ("TightTrail (L3.0/S2.5 ATR)", {"trail_l": 3.0, "trail_s": 2.5}),
        ("WideTrail (L4.5/S4.0 ATR)", {"trail_l": 4.5, "trail_s": 4.0}),
    ]
    for nm, c in c_mgmt_tests:
        deq, tr, dg = sim_crypto_study(crypto_prep, btc_reg, btc_vol10, 1520.39, 2021, 2026, c)
        st = bs.summarize_curve(1520.39, deq, tr, None, 365.0)
        di, ti, _ = sim_crypto_study(crypto_prep, btc_reg, btc_vol10, 1520.39, 2021, 2023, c)
        do, to, _ = sim_crypto_study(crypto_prep, btc_reg, btc_vol10, 1520.39, 2024, 2026, c)
        si = bs.summarize_curve(1520.39, di, ti, None, 365.0)
        so = bs.summarize_curve(1520.39, do, to, None, 365.0)
        row = {"name": nm, "cfg": c, **st, **dg, "is_ret": si["ret_pct"], "is_dd": si["max_dd_pct"], "oos_ret": so["ret_pct"], "oos_dd": so["max_dd_pct"]}
        results["crypto_sl_be_pyr_tp"].append(row)
        print(f"  {nm:40s} | Notl={dg['avg_notional_pct']:4.1f}% Hold={dg['avg_hold_days']:4.1f}d BE={dg['be_hits']:3d} PYR={dg['pyr_hits']:2d} | WR={st['wr_pct']:4.1f}% CAGR={st['cagr_pct']:+6.1f}% DD={st['max_dd_pct']:5.1f}% Cal={st['calmar']:4.2f} Sh={st['sharpe']:4.2f} PF={st['pf']:4.2f} | IS:{si['ret_pct']:+5.0f}% OO:{so['ret_pct']:+5.0f}%")

    # =========================================================================
    # SECTION 1B: CRYPTO RISK % / LEVERAGE / OPEN-RISK CAP / DD GOVERNOR
    # =========================================================================
    print("\n=== 1B. CRYPTO RISK % / LEVERAGE / OPEN-RISK CAP / LIQUIDATION AUDIT — $1,520.39 LIVE ===")
    c_rl_tests = [
        ("V3_BASE (R2.5/2.0 · x2/1.5 · Cap8%)", {}),
        ("LevUp_Only (R2.5/2.0 · x3/2.0 · Cap8%)", {"lev_major": 3.0, "lev_alt": 2.0}),
        ("LevUp_High (R2.5/2.0 · x4/3.0 · Cap8%)", {"lev_major": 4.0, "lev_alt": 3.0}),
        ("LevUp_Max  (R2.5/2.0 · x5/4.0 · Cap8%)", {"lev_major": 5.0, "lev_alt": 4.0}),
        ("Risk3.0/2.5 · x2/1.5 · Cap10%", {"long_risk": 3.0, "short_risk": 2.5, "max_port_risk_pct": 10.0}),
        ("Risk3.0/2.5 · x3/2.0 · Cap10%", {"long_risk": 3.0, "short_risk": 2.5, "lev_major": 3.0, "lev_alt": 2.0, "max_port_risk_pct": 10.0}),
        ("Risk3.5/3.0 · x3/2.0 · Cap12%", {"long_risk": 3.5, "short_risk": 3.0, "lev_major": 3.0, "lev_alt": 2.0, "max_port_risk_pct": 12.0}),
        ("Risk3.5/3.0 · x3/2.5 · Cap12% + DD_Gov", {"long_risk": 3.5, "short_risk": 3.0, "lev_major": 3.0, "lev_alt": 2.5, "max_port_risk_pct": 12.0, "dd_throttle": True}),
        ("Risk4.0/3.0 · x3/2.5 · Cap12%", {"long_risk": 4.0, "short_risk": 3.0, "lev_major": 3.0, "lev_alt": 2.5, "max_port_risk_pct": 12.0}),
        ("Risk4.0/3.0 · x4/3.0 · Cap14% + DD_Gov", {"long_risk": 4.0, "short_risk": 3.0, "lev_major": 4.0, "lev_alt": 3.0, "max_port_risk_pct": 14.0, "dd_throttle": True}),
        ("Risk5.0/3.5 · x4/3.0 · Cap16%", {"long_risk": 5.0, "short_risk": 3.5, "lev_major": 4.0, "lev_alt": 3.0, "max_port_risk_pct": 16.0}),
        ("Risk3.0/2.5 · x3/2.0 · Cap10% + DD_Gov", {"long_risk": 3.0, "short_risk": 2.5, "lev_major": 3.0, "lev_alt": 2.0, "max_port_risk_pct": 10.0, "dd_throttle": True}),
        ("V3_BASE + DD_Governor (-10/-15%)", {"dd_throttle": True}),
        ("SlotCapUp (R3.0/2.5 · x3/2.5 · Slot2.0×)", {"long_risk": 3.0, "short_risk": 2.5, "lev_major": 3.0, "lev_alt": 2.5, "max_port_risk_pct": 10.0, "slot_not_mult": 2.0, "port_lev_cap_mult": 1.5}),
    ]
    for nm, c in c_rl_tests:
        deq, tr, dg = sim_crypto_study(crypto_prep, btc_reg, btc_vol10, 1520.39, 2021, 2026, c)
        st = bs.summarize_curve(1520.39, deq, tr, None, 365.0)
        di, ti, _ = sim_crypto_study(crypto_prep, btc_reg, btc_vol10, 1520.39, 2021, 2023, c)
        do, to, _ = sim_crypto_study(crypto_prep, btc_reg, btc_vol10, 1520.39, 2024, 2026, c)
        si = bs.summarize_curve(1520.39, di, ti, None, 365.0)
        so = bs.summarize_curve(1520.39, do, to, None, 365.0)
        row = {"name": nm, "cfg": c, **st, **dg, "is_ret": si["ret_pct"], "is_dd": si["max_dd_pct"], "oos_ret": so["ret_pct"], "oos_dd": so["max_dd_pct"]}
        results["crypto_risk_leverage"].append(row)
        print(f"  {nm:42s} | Liq={dg['liqs']} Notl={dg['avg_notional_pct']:4.1f}% | End=${st['end_eq']:9,.0f} CAGR={st['cagr_pct']:+6.1f}% DD={st['max_dd_pct']:5.1f}% Cal={st['calmar']:4.2f} Sh={st['sharpe']:4.2f} | IS:{si['ret_pct']:+5.0f}% OO:{so['ret_pct']:+5.0f}%")

    # =========================================================================
    # SECTION 2: GOLD & SILVER LEVERAGE, RISK & SL/BE/PYR SWEEP
    # =========================================================================
    print("\n=== 2. GOLD & SILVER SIZING / LEVERAGE / SL-BE-PYR (PAXG 6Y $1,250 & $10k + GC+SI 2Y $1,250) ===")
    g_tests = [
        ("G_V3_BASE (R2.0 · x6 · SL2.0 BE1.5 PYR1.0@2.0)", {}),
        ("G_Lev4 (R2.0 · x4)", {"max_lev": 4.0}),
        ("G_Lev8 (R2.0 · x8)", {"max_lev": 8.0}),
        ("G_Lev10 (R2.0 · x10)", {"max_lev": 10.0}),
        ("G_Risk2.5 · x6", {"risk_pct": 2.5, "max_lev": 6.0}),
        ("G_Risk2.5 · x8", {"risk_pct": 2.5, "max_lev": 8.0}),
        ("G_Risk3.0 · x8", {"risk_pct": 3.0, "max_lev": 8.0}),
        ("G_Risk3.0 · x10", {"risk_pct": 3.0, "max_lev": 10.0}),
        ("G_SL1.7 · R2.0 · x6", {"sl_mult": 1.7}),
        ("G_BE1.2 + PYR1.0@1.6", {"be_r": 1.2, "pyr_r": 1.6}),
        ("G_BE1.2 + PYR1.5@1.8 · x8", {"be_r": 1.2, "pyr_r": 1.8, "pyr_frac": 1.5, "max_lev": 8.0}),
        ("G_PYR1.5@2.0 · x8", {"pyr_frac": 1.5, "max_lev": 8.0}),
    ]
    for nm, c in g_tests:
        d1, t1, dg1 = sim_gold_study(paxg, 1250.0, 2021, 2026, True, c)
        s1 = bs.summarize_curve(1250.0, d1, t1, None, 365.0)
        d10, t10, _ = sim_gold_study(paxg, 10000.0, 2021, 2026, False, c)
        s10 = bs.summarize_curve(10000.0, d10, t10, None, 365.0)
        dgs, tgs, _ = sim_gold_study(gcsi, 1250.0, 2025, 2026, True, c)
        sgs = bs.summarize_curve(1250.0, dgs, tgs, None, 365.0)
        row = {"name": nm, "cfg": c, "live_1250": s1, "uncon_10k": s10, "gcsi_1250": sgs, "avg_notl_1250": dg1["avg_notional_pct"]}
        results["gold_sizing_leverage"].append(row)
        print(f"  {nm:46s} | $1250: CAGR={s1['cagr_pct']:+5.1f}% DD={s1['max_dd_pct']:5.1f}% Cal={s1['calmar']:4.2f} | $10k: CAGR={s10['cagr_pct']:+5.1f}% DD={s10['max_dd_pct']:5.1f}% Cal={s10['calmar']:4.2f} | GCSI: CAGR={sgs['cagr_pct']:+6.1f}% DD={sgs['max_dd_pct']:5.1f}% Cal={sgs['calmar']:4.2f}")

    # =========================================================================
    # SECTION 3: US STOCKS LEVERAGE, RISK & SIZING-SL SWEEP
    # =========================================================================
    print("\n=== 3. US STOCKS SIZING / LEVERAGE / SIZING-SL ($770.98 LIVE & $10,000) ===")
    u_tests = [
        ("U_V3_BASE (R2.5 · x2 · SzSL2.5)", {}),
        ("U_Lev3 (R2.5 · x3 · SzSL2.5)", {"max_lev": 3.0}),
        ("U_Risk3.0 · x2 · SzSL2.5", {"long_risk": 3.0, "max_lev": 2.0}),
        ("U_Risk3.0 · x3 · SzSL2.5", {"long_risk": 3.0, "max_lev": 3.0}),
        ("U_Risk3.5 · x3 · SzSL2.5", {"long_risk": 3.5, "max_lev": 3.0}),
        ("U_Risk4.0 · x3 · SzSL2.5", {"long_risk": 4.0, "max_lev": 3.0}),
        ("U_SzSL2.0 · R2.5 · x2 (Bigger Size)", {"sizing_sl_mult": 2.0, "max_lev": 2.0}),
        ("U_SzSL2.0 · R2.5 · x3 (Bigger Size)", {"sizing_sl_mult": 2.0, "max_lev": 3.0}),
        ("U_SzSL1.8 · R2.5 · x3", {"sizing_sl_mult": 1.8, "max_lev": 3.0}),
        ("U_Risk3.0 · x3 · SzSL2.0", {"long_risk": 3.0, "max_lev": 3.0, "sizing_sl_mult": 2.0}),
    ]
    for nm, c in u_tests:
        d1, t1, dg1 = sim_us_study(us_prep, spy_reg, 770.98, 2021, 2026, True, c)
        s1 = bs.summarize_curve(770.98, d1, t1, None, 252.0)
        d10, t10, _ = sim_us_study(us_prep, spy_reg, 10000.0, 2021, 2026, False, c)
        s10 = bs.summarize_curve(10000.0, d10, t10, None, 252.0)
        row = {"name": nm, "cfg": c, "live_771": s1, "uncon_10k": s10, "avg_notl_771": dg1["avg_notional_pct"]}
        results["us_sizing_leverage"].append(row)
        print(f"  {nm:38s} | $771 Notl={dg1['avg_notional_pct']:4.1f}%: CAGR={s1['cagr_pct']:+5.1f}% DD={s1['max_dd_pct']:5.1f}% Cal={s1['calmar']:4.2f} Sh={s1['sharpe']:4.2f} | $10k: CAGR={s10['cagr_pct']:+5.1f}% DD={s10['max_dd_pct']:5.1f}% Cal={s10['calmar']:4.2f} Sh={s10['sharpe']:4.2f}")

    # =========================================================================
    # SECTION 4: UNIFIED 3-PILLAR EFFICIENT FRONTIER ($3,541.37 LIVE + REBALANCE + 2x FEES)
    # =========================================================================
    print("\n=== 4. UNIFIED 3-PILLAR EFFICIENT FRONTIER ($3,541.37 LIVE — IS / OOS / 2x FEES / REBALANCE) ===")
    frontier_profiles = [
        ("P1_V3_CURRENT (An toàn chuẩn)", {}, {}, {}),
        (
            "P2_V3_SMART_SPEED (BE/PYR nhanh hơn, giữ nguyên Risk/Lev)",
            {"be_r": 1.2, "pyr_r": 1.6},
            {"be_r_l": 1.2, "be_r_s": 1.2, "pyr_r_l": 1.5, "pyr_r_s": 1.5, "pyr_frac_l": 0.75, "pyr_frac_s": 0.75},
            {},
        ),
        (
            "P3_V3_BALANCED_BOOST (Crypto R3/2.5 x3/2 Cap10 + Gold R2.5 x8 + US R3 x3)",
            {"risk_pct": 2.5, "max_lev": 8.0},
            {"long_risk": 3.0, "short_risk": 2.5, "lev_major": 3.0, "lev_alt": 2.0, "max_port_risk_pct": 10.0},
            {"long_risk": 3.0, "max_lev": 3.0},
        ),
        (
            "P4_V3_BOOST_WITH_DD_GOV (P3 + DD Governor Crypto + FastBE/PYR)",
            {"risk_pct": 2.5, "max_lev": 8.0, "be_r": 1.2, "pyr_r": 1.6},
            {"long_risk": 3.0, "short_risk": 2.5, "lev_major": 3.0, "lev_alt": 2.0, "max_port_risk_pct": 10.0, "dd_throttle": True, "be_r_l": 1.2, "be_r_s": 1.2, "pyr_r_l": 1.5, "pyr_r_s": 1.5, "pyr_frac_l": 0.75, "pyr_frac_s": 0.75},
            {"long_risk": 3.0, "max_lev": 3.0},
        ),
        (
            "P5_V3_TURBO (Crypto R3.5/3 x3/2.5 Cap12 + Gold R3 x8 + US R3.5 x3)",
            {"risk_pct": 3.0, "max_lev": 8.0},
            {"long_risk": 3.5, "short_risk": 3.0, "lev_major": 3.0, "lev_alt": 2.5, "max_port_risk_pct": 12.0},
            {"long_risk": 3.5, "max_lev": 3.0},
        ),
        (
            "P6_GOLDEN_0LIQ (Crypto S:SL2.0 R3.0/2.5 x2/1.5 Cap10 + Gold R2.5 x8 + US R3.0 x2)",
            {"risk_pct": 2.5, "max_lev": 8.0},
            {"sl_mult_s": 2.0, "long_risk": 3.0, "short_risk": 2.5, "lev_major": 2.0, "lev_alt": 1.5, "max_port_risk_pct": 10.0},
            {"long_risk": 3.0, "max_lev": 2.0},
        ),
        (
            "P7_TURBO_0LIQ (Crypto S:SL2.0 R3.5/3.0 x2/1.5 Cap12 + Gold R2.5 x8 + US R3.5 x3)",
            {"risk_pct": 2.5, "max_lev": 8.0},
            {"sl_mult_s": 2.0, "long_risk": 3.5, "short_risk": 3.0, "lev_major": 2.0, "lev_alt": 1.5, "max_port_risk_pct": 12.0},
            {"long_risk": 3.5, "max_lev": 3.0},
        ),
    ]
    for nm, gc, cc, uc in frontier_profiles:
        dg, tg, _ = sim_gold_study(paxg, 1250.0, 2021, 2026, True, gc)
        dc, tc, dgc = sim_crypto_study(crypto_prep, btc_reg, btc_vol10, 1520.39, 2021, 2026, cc)
        du, tu, _ = sim_us_study(us_prep, spy_reg, 770.98, 2021, 2026, True, uc)
        comb = bs.combine_daily_curves([(1250.0, dg), (1520.39, dc), (770.98, du)])
        s_all = bs.summarize_curve(3541.37, comb, tg + tc + tu, None, 365.0)
        s_r30 = bs.summarize_curve(3541.37, bs.simulate_monthly_rebalance(3541.37, [(1250.0, dg), (1520.39, dc), (770.98, du)], (0.30, 0.40, 0.30)), tg + tc + tu, None, 365.0)
        s_r50 = bs.summarize_curve(3541.37, bs.simulate_monthly_rebalance(3541.37, [(1250.0, dg), (1520.39, dc), (770.98, du)], (0.25, 0.50, 0.25)), tg + tc + tu, None, 365.0)
        s_rp = bs.summarize_curve(3541.37, bs.simulate_monthly_rebalance(3541.37, [(1250.0, dg), (1520.39, dc), (770.98, du)], None, inv_vol_60d=True), tg + tc + tu, None, 365.0)

        # 2x Fees Stress + IS / OOS + 2-Slot GC+SI
        dg2, tg2, _ = sim_gold_study(paxg, 1250.0, 2021, 2026, True, gc, fee_mult=2.0)
        dc2, tc2, _ = sim_crypto_study(crypto_prep, btc_reg, btc_vol10, 1520.39, 2021, 2026, cc, fee_mult=2.0)
        du2, tu2, _ = sim_us_study(us_prep, spy_reg, 770.98, 2021, 2026, True, uc, fee_mult=2.0)
        s_2x = bs.summarize_curve(3541.37, bs.combine_daily_curves([(1250.0, dg2), (1520.39, dc2), (770.98, du2)]), tg2 + tc2 + tu2, None, 365.0)

        dgi, tgi, _ = sim_gold_study(paxg, 1250.0, 2021, 2023, True, gc)
        dci, tci, _ = sim_crypto_study(crypto_prep, btc_reg, btc_vol10, 1520.39, 2021, 2023, cc)
        dui, tui, _ = sim_us_study(us_prep, spy_reg, 770.98, 2021, 2023, True, uc)
        s_is = bs.summarize_curve(3541.37, bs.combine_daily_curves([(1250.0, dgi), (1520.39, dci), (770.98, dui)]), tgi + tci + tui, None, 365.0)

        dgo, tgo, _ = sim_gold_study(paxg, 1250.0, 2024, 2026, True, gc)
        dco, tco, _ = sim_crypto_study(crypto_prep, btc_reg, btc_vol10, 1520.39, 2024, 2026, cc)
        duo, tuo, _ = sim_us_study(us_prep, spy_reg, 770.98, 2024, 2026, True, uc)
        s_oos = bs.summarize_curve(3541.37, bs.combine_daily_curves([(1250.0, dgo), (1520.39, dco), (770.98, duo)]), tgo + tco + tuo, None, 365.0)

        dgg, tgg, _ = sim_gold_study(gcsi, 1250.0, 2025, 2026, True, gc)
        dcg, tcg, _ = sim_crypto_study(crypto_prep, btc_reg, btc_vol10, 1520.39, 2025, 2026, cc)
        dug, tug, _ = sim_us_study(us_prep, spy_reg, 770.98, 2025, 2026, True, uc)
        s_gs = bs.summarize_curve(3541.37, bs.combine_daily_curves([(1250.0, dgg), (1520.39, dcg), (770.98, dug)]), tgg + tcg + tug, None, 365.0)

        row = {
            "name": nm,
            "cfgs": {"gold": gc, "crypto": cc, "us": uc},
            "liqs": dgc["liqs"],
            "no_rebal": s_all,
            "rebal_30_40_30": s_r30,
            "rebal_25_50_25": s_r50,
            "risk_parity_60d": s_rp,
            "stress_2x": s_2x,
            "is_21_23": s_is,
            "oos_24_26": s_oos,
            "gcsi_25_26": s_gs,
        }
        results["frontier_3pillar"].append(row)
        print(f"  {nm}")
        print(f"    NoRebal : End=${s_all['end_eq']:9,.0f} CAGR={s_all['cagr_pct']:+5.1f}% DD={s_all['max_dd_pct']:5.1f}% Cal={s_all['calmar']:4.2f} Sh={s_all['sharpe']:4.2f} Liq={dgc['liqs']}")
        print(f"    Reb30/40: End=${s_r30['end_eq']:9,.0f} CAGR={s_r30['cagr_pct']:+5.1f}% DD={s_r30['max_dd_pct']:5.1f}% Cal={s_r30['calmar']:4.2f} Sh={s_r30['sharpe']:4.2f} | Reb25/50: End=${s_r50['end_eq']:9,.0f} ({s_r50['cagr_pct']:+5.1f}% DD{s_r50['max_dd_pct']:5.1f}%) | RP60D: End=${s_rp['end_eq']:9,.0f} ({s_rp['cagr_pct']:+5.1f}% DD{s_rp['max_dd_pct']:5.1f}% Cal{s_rp['calmar']:4.2f})")
        print(f"    IS/OOS  : IS={s_is['ret_pct']:+5.0f}%(DD{s_is['max_dd_pct']:5.1f}%) OOS={s_oos['ret_pct']:+5.0f}%(DD{s_oos['max_dd_pct']:5.1f}%) | 2xFee=${s_2x['end_eq']:8,.0f}({s_2x['cagr_pct']:+5.1f}%) | GCSI=${s_gs['end_eq']:7,.0f}(Cal{s_gs['calmar']:4.2f})")

    # Save permanent JSON + Markdown reports for future comparison!
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    jpath = OUT_DIR / "sizing_leverage_study.json"
    mpath = OUT_DIR / "sizing_leverage_study.md"
    with open(jpath, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)

    md: List[str] = [
        "# Nghiên cứu Chuyên sâu: Đòn bẩy, Khối lượng (Risk Sizing), SL/BE/PYR/Partial-TP & Đường biên Hiệu quả",
        "",
        f"- **Thời điểm chạy (UTC)**: `{results['generated_utc']}`",
        "- **Vốn LIVE chuẩn**: Vàng `$1,250.00` · Crypto `$1,520.39` · CP Mỹ `$770.98` · **Tổng `$3,541.37`**",
        "- **Dữ liệu 6 năm (`2021–2026`)**: `48 Crypto Futures 1D + Funding thật`, `PAXG 4h+1D 6Y`, `GC+SI 2-Slot 2025–2026`, `119 US Stocks + SPY 1D`, `DXY & ^TNX 1D`",
        "",
        "## 1A. Crypto 1D — Tối ưu SL, Mốc BE-Lock, Pyramid, Partial TP & Trail (`$1,520.39` LIVE)",
        "",
        "| Cấu hình | Notl TB (% ví) | Giữ TB | Số lần BE / PYR | WR | CAGR/năm | Max DD | Calmar | Sharpe | PF | IS `21–23` | OOS `24–26` |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in results["crypto_sl_be_pyr_tp"]:
        md.append(
            f"| {r['name']} | `{r['avg_notional_pct']:.1f}%` | `{r['avg_hold_days']:.1f}d` | `{r['be_hits']}` / `{r['pyr_hits']}` | `{r['wr_pct']:.1f}%` | `{r['cagr_pct']:+.1f}%` | `{r['max_dd_pct']:.1f}%` | `{r['calmar']:.2f}` | `{r['sharpe']:.2f}` | `{r['pf']:.2f}` | `{r['is_ret']:+.0f}%` | `{r['oos_ret']:+.0f}%` |"
        )

    md.extend([
        "",
        "## 1B. Crypto 1D — Tối ưu Risk % / Đòn bẩy / Trần OpenRisk & Thanh lý (`$1,520.39` LIVE)",
        "",
        "| Cấu hình | Thanh lý | Notl TB | Vốn cuối 6Y | CAGR/năm | Max DD | Calmar | Sharpe | IS `21–23` | OOS `24–26` |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for r in results["crypto_risk_leverage"]:
        md.append(
            f"| {r['name']} | `{r['liqs']}` | `{r['avg_notional_pct']:.1f}%` | `${r['end_eq']:,.0f}` | `{r['cagr_pct']:+.1f}%` | `{r['max_dd_pct']:.1f}%` | `{r['calmar']:.2f}` | `{r['sharpe']:.2f}` | `{r['is_ret']:+.0f}%` | `{r['oos_ret']:+.0f}%` |"
        )

    md.extend([
        "",
        "## 2. Vàng & Bạc `4h+1D` — Đòn bẩy, Risk %, SL & BE/PYR",
        "",
        "| Cấu hình | PAXG `$1,250` CAGR / DD / Cal | PAXG `$10k` CAGR / DD / Cal | 2-Slot `GC+SI $1,250` CAGR / DD / Cal |",
        "|---|---|---|---|",
    ])
    for r in results["gold_sizing_leverage"]:
        a, b, g = r["live_1250"], r["uncon_10k"], r["gcsi_1250"]
        md.append(
            f"| {r['name']} | `{a['cagr_pct']:+.1f}%` / `{a['max_dd_pct']:.1f}%` / `{a['calmar']:.2f}` | `{b['cagr_pct']:+.1f}%` / `{b['max_dd_pct']:.1f}%` / `{b['calmar']:.2f}` | `{g['cagr_pct']:+.1f}%` / `{g['max_dd_pct']:.1f}%` / `{g['calmar']:.2f}` |"
        )

    md.extend([
        "",
        "## 3. Cổ phiếu Mỹ `1D` — Đòn bẩy, Risk % & Sizing SL",
        "",
        "| Cấu hình | `$771` Notl TB | `$771` CAGR / DD / Cal / Sh | `$10k` CAGR / DD / Cal / Sh |",
        "|---|---:|---|---|",
    ])
    for r in results["us_sizing_leverage"]:
        a, b = r["live_771"], r["uncon_10k"]
        md.append(
            f"| {r['name']} | `{r['avg_notl_771']:.1f}%` | `{a['cagr_pct']:+.1f}%` / `{a['max_dd_pct']:.1f}%` / `{a['calmar']:.2f}` / `{a['sharpe']:.2f}` | `{b['cagr_pct']:+.1f}%` / `{b['max_dd_pct']:.1f}%` / `{b['calmar']:.2f}` / `{b['sharpe']:.2f}` |"
        )

    md.extend([
        "",
        "## 4. Đường biên Hiệu quả 3 Trụ (`$3,541.37` LIVE — Không Rebal vs Rebal `30/40/30` vs `25/50/25` vs Risk Parity 60D)",
        "",
        "| Hồ sơ | Liq | Không Rebal (End / CAGR / DD / Sh) | Rebal `30/40/30` (End / CAGR / DD / Cal) | Rebal `25/50/25` (End / CAGR / DD) | Risk Parity 60D (End / CAGR / DD / Cal) | 2× Phí Stress | 2-Slot `GC+SI` |",
        "|---|---:|---|---|---|---|---|---|",
    ])
    for r in results["frontier_3pillar"]:
        n0, r30, r50, rp, s2, gs = r["no_rebal"], r["rebal_30_40_30"], r["rebal_25_50_25"], r["risk_parity_60d"], r["stress_2x"], r["gcsi_25_26"]
        md.append(
            f"| **{r['name']}** | `{r['liqs']}` | `${n0['end_eq']:,.0f}` / `{n0['cagr_pct']:+.1f}%` / `{n0['max_dd_pct']:.1f}%` / `{n0['sharpe']:.2f}` | `${r30['end_eq']:,.0f}` / `{r30['cagr_pct']:+.1f}%` / `{r30['max_dd_pct']:.1f}%` / `{r30['calmar']:.2f}` | `${r50['end_eq']:,.0f}` / `{r50['cagr_pct']:+.1f}%` / `{r50['max_dd_pct']:.1f}%` | `${rp['end_eq']:,.0f}` / `{rp['cagr_pct']:+.1f}%` / `{rp['max_dd_pct']:.1f}%` / `{rp['calmar']:.2f}` | `${s2['end_eq']:,.0f}` (`{s2['cagr_pct']:+.1f}%`) | `${gs['end_eq']:,.0f}` (`Cal {gs['calmar']:.2f}`) |"
        )
    md.append("")
    with open(mpath, "w", encoding="utf-8") as f:
        f.write("\n".join(md))

    print(f"\n[SAVED] JSON -> {jpath}")
    print(f"[SAVED] MD   -> {mpath}")


if __name__ == "__main__":
    main()
