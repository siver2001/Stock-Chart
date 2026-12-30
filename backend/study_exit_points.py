"""
Deep Quant Study: Take-Profit, Partial Scale-Out & Adaptive Exit Optimization (V3.2 Baseline)
=============================================================================================
Systematically tests BOTH LONG and SHORT take-profit & exit architectures across 6 full years
(2021-2026) starting from the exact deployed V3.2 Entry Pro + V3.1 Golden LIVE baseline:
  - Gold & Silver 4h+1D : $1,250 LIVE (R2.5% x8 · ExtE20 <= 2.5 ATR · DXY/TNX Shield)
  - Crypto Top-48 1D    : $1,520.39 LIVE (R3.0%/2.5% x2/x1.5 · SL 2.5L/2.0S · LongVol >= 1.0 · Cap 10%)
  - US Stocks Exness-104: $770.98 LIVE (R3.0% x2 · Wilder ADX >= 22 · ATR <= 5% · SPY Vol 16%)

Strict Institutional Safeguards (ZERO Lookahead / ZERO Optimistic Bias):
  1. HARD_SL is ALWAYS checked BEFORE any intrabar TP / Partial TP on the same bar.
  2. Trailing stops & MFE profit-locks updated strictly AFTER bar t exit check (apply to bar t+1).
  3. Signal/climax exits on US Stocks execute strictly at NEXT_OPEN (matching Exness live engine).
  4. Exact Exness MT5 0.01-lot splittability & Binance partial-close constraints modeled faithfully
     (non-splittable 0.01-lot positions fall back to SL-lock only, never phantom-splitting 0.005 lot!).
  5. Every candidate evaluated across Full 6Y (2021-2026), IS (2021-2023), OOS (2024-2026),
     LONG vs SHORT PnL attribution, and 0-Liquidation check.

Saves permanent reproducible outputs:
  - backend/benchmarks/exit_points_study.md
  - backend/benchmarks/exit_points_study.json
"""

from __future__ import annotations

import json
import math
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

import bot_engine  # noqa: E402
import bot_mt5_bridge  # noqa: E402
import benchmark_strategies as bs  # noqa: E402
import study_entry_points as sep  # noqa: E402


# ---------------------------------------------------------------------------
# Extra Causal Exit Features (EMA5/6/8/10, SMA5/10, Donchian Low/High, BB Upper/Lower)
# ---------------------------------------------------------------------------
def enrich_exit_features(prepped: Dict[str, Dict[str, Any]]) -> None:
    for sym, d in prepped.items():
        c = d["c"]
        h = d["h"]
        l = d["l"]
        c_s = pd.Series(c)
        h_s = pd.Series(h)
        l_s = pd.Series(l)
        if "ema4" not in d:
            d["ema4"] = c_s.ewm(span=4, adjust=False).mean().to_numpy(dtype=float)
        d["ema5"] = c_s.ewm(span=5, adjust=False).mean().to_numpy(dtype=float)
        d["ema6"] = c_s.ewm(span=6, adjust=False).mean().to_numpy(dtype=float)
        d["ema8"] = c_s.ewm(span=8, adjust=False).mean().to_numpy(dtype=float)
        d["ema10"] = c_s.ewm(span=10, adjust=False).mean().to_numpy(dtype=float)
        if "ema20" not in d:
            d["ema20"] = c_s.ewm(span=20, adjust=False).mean().to_numpy(dtype=float)
        d["sma5"] = c_s.rolling(5, min_periods=3).mean().bfill().to_numpy(dtype=float)
        d["sma10"] = c_s.rolling(10, min_periods=5).mean().bfill().to_numpy(dtype=float)
        d["ll10"] = l_s.rolling(10, min_periods=5).min().bfill().to_numpy(dtype=float)
        d["hh10"] = h_s.rolling(10, min_periods=5).max().bfill().to_numpy(dtype=float)
        d["ll14"] = l_s.rolling(14, min_periods=7).min().bfill().to_numpy(dtype=float)
        d["hh14"] = h_s.rolling(14, min_periods=7).max().bfill().to_numpy(dtype=float)
        # 20-bar Bollinger Upper/Lower for climax detection
        ma20 = c_s.rolling(20, min_periods=10).mean().bfill().to_numpy(dtype=float)
        sd20 = c_s.rolling(20, min_periods=10).std().fillna(0.0).to_numpy(dtype=float)
        d["bb_up25"] = ma20 + 2.5 * sd20
        d["bb_dn25"] = ma20 - 2.5 * sd20


def _side_pnl_breakdown(trades: List[Dict[str, Any]]) -> Dict[str, Any]:
    l_tr = [x for x in trades if x.get("side") == "LONG"]
    s_tr = [x for x in trades if x.get("side") == "SHORT"]
    def _st(lst):
        if not lst:
            return {"n": 0, "wr": 0.0, "pnl": 0.0, "pf": 0.0}
        w = sum(x["pnl_usd"] for x in lst if x["pnl_usd"] > 0)
        lo = abs(sum(x["pnl_usd"] for x in lst if x["pnl_usd"] < 0))
        wr = sum(1 for x in lst if x["pnl_usd"] > 0) / len(lst) * 100.0
        pf = (w / lo) if lo > 1e-9 else (99.0 if w > 0 else 0.0)
        return {"n": len(lst), "wr": round(wr, 1), "pnl": round(sum(x["pnl_usd"] for x in lst), 1), "pf": round(min(pf, 99.0), 2)}
    return {"long": _st(l_tr), "short": _st(s_tr)}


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


# ---------------------------------------------------------------------------
# 1. CRYPTO 1D EXIT & TAKE-PROFIT SIMULATOR (Exact V3.2 Entry Pro Baseline)
# ---------------------------------------------------------------------------
def sim_crypto_exit(
    prepped: Dict[str, Dict[str, Any]],
    btc_reg: Dict[int, Dict[str, Any]],
    btc_vol10: Dict[int, float],
    cap: float,
    sy: int,
    ey: int,
    cfg: Optional[Dict[str, Any]] = None,
    fee_mult: float = 1.0,
) -> Tuple[Dict[str, float], List[Dict[str, Any]], Dict[str, Any]]:
    """
    Exact V3.2 Entry Pro baseline (LongVol >= 1.0x on LONG TR, SL 2.5L/2.0S, R3.0/2.5, x2/x1.5, Cap 10%)
    with comprehensive configurable exit & take-profit mechanisms for BOTH LONG & SHORT!
    """
    cfg = cfg or {}
    bluechips = bot_engine._CRYPTO_MR_BLUECHIP_15
    fee_maker = 0.0002 * fee_mult
    fee_open = 0.0004 * fee_mult
    fee_close = 0.0006 * fee_mult
    fund_per_day = 0.0003 * fee_mult
    day_ms = 86_400_000

    # V3.2 Entry & Sizing Constants
    long_risk, short_risk = 3.0, 2.5
    lev_major, lev_alt = 2.0, 1.5
    max_slots, max_short_slots, max_port_risk_pct = 5, 3, 10.0

    # --- Exit / TP Levers (default = exact V3.2!) ---
    # A. Partial TP (Resting Limit fixed-R, separate LONG / SHORT)
    pt1_l_r = float(cfg.get("pt1_l_r", 0.0))
    pt1_l_f = float(cfg.get("pt1_l_f", 0.0))
    pt2_l_r = float(cfg.get("pt2_l_r", 0.0))
    pt2_l_f = float(cfg.get("pt2_l_f", 0.0))
    pt1_s_r = float(cfg.get("pt1_s_r", 0.0))
    pt1_s_f = float(cfg.get("pt1_s_f", 0.0))
    pt2_s_r = float(cfg.get("pt2_s_r", 0.0))
    pt2_s_f = float(cfg.get("pt2_s_f", 0.0))
    pt_lock_be = bool(cfg.get("pt_lock_be", True))
    pt2_lock_1r = bool(cfg.get("pt2_lock_1r", True))

    # B. Hard Full TP Cap (optional, separate LONG / SHORT)
    hard_tp_l_r = float(cfg.get("hard_tp_l_r", 0.0))
    hard_tp_s_r = float(cfg.get("hard_tp_s_r", 0.0))

    # C. Parabolic / Climax Partial TP or Climax Bar Stop (Close-evaluated -> zero lookahead!)
    climax_pt_l_ext = float(cfg.get("climax_pt_l_ext", 0.0))  # e.g. 3.5 / 4.0 ATR above EMA20
    climax_pt_l_minr = float(cfg.get("climax_pt_l_minr", 2.5))
    climax_pt_l_f = float(cfg.get("climax_pt_l_f", 0.35))
    climax_pt_s_ext = float(cfg.get("climax_pt_s_ext", 0.0))  # e.g. 3.0 ATR below EMA20
    climax_pt_s_minr = float(cfg.get("climax_pt_s_minr", 2.0))
    climax_pt_s_f = float(cfg.get("climax_pt_s_f", 0.40))
    climax_rsi_s_th = float(cfg.get("climax_rsi_s_th", 0.0))  # e.g. RSI2 <= 5 while SHORT R >= minr
    climax_bar_stop_l_ext = float(cfg.get("climax_bar_stop_l_ext", 0.0))  # Move SL to bar Low on parabolic bar
    climax_bar_stop_l_minr = float(cfg.get("climax_bar_stop_l_minr", 3.0))
    climax_bar_stop_s_ext = float(cfg.get("climax_bar_stop_s_ext", 0.0))  # Move SL to bar High on crash bar
    climax_bar_stop_s_minr = float(cfg.get("climax_bar_stop_s_minr", 2.0))
    panic_cover_s_rsi = float(cfg.get("panic_cover_s_rsi", 0.0))  # Full SHORT exit on RSI2 <= th & R >= minr
    panic_cover_s_minr = float(cfg.get("panic_cover_s_minr", 2.0))

    # D. Chandelier Trail (Base, Delayed Activation, Progressive Tightening)
    trail_l = float(cfg.get("trail_l", 4.0))
    trail_s = float(cfg.get("trail_s", 3.5))
    trail_after_r_l = float(cfg.get("trail_after_r_l", 0.0))
    trail_after_r_s = float(cfg.get("trail_after_r_s", 0.0))
    # Progressive tightening: list of (min_mfe_r, tighter_atr_mult)
    prog_trail_l = cfg.get("prog_trail_l")  # e.g. [(3.0, 3.0), (6.0, 2.2)]
    prog_trail_s = cfg.get("prog_trail_s")  # e.g. [(2.0, 2.5), (4.0, 1.8)]
    donch_trail_l = int(cfg.get("donch_trail_l", 0))  # e.g. 10 / 14 -> after +2.5R trail with LL10/LL14
    donch_trail_s = int(cfg.get("donch_trail_s", 0))

    # E. MFE Profit-Lock Retracement Floor (Never give back > X% of peak open profit once MFE >= min_r!)
    mfe_lock_l_minr = float(cfg.get("mfe_lock_l_minr", 0.0))
    mfe_lock_l_keep = float(cfg.get("mfe_lock_l_keep", 0.55))  # keep 55% of MFE
    mfe_lock_s_minr = float(cfg.get("mfe_lock_s_minr", 0.0))
    mfe_lock_s_keep = float(cfg.get("mfe_lock_s_keep", 0.60))

    # F. R-Step Ratchet (discrete lock milestones)
    r_steps_l = cfg.get("r_steps_l")  # e.g. [(3.0, 1.2), (5.0, 2.8), (8.0, 5.5)]
    r_steps_s = cfg.get("r_steps_s")

    # G. BE / PYR / Profit-Protect / Time-Stop
    be_r_l = float(cfg.get("be_r_l", 1.5))
    be_plus_l = float(cfg.get("be_plus_l", 0.12))
    be_r_s = float(cfg.get("be_r_s", 1.5))
    be_plus_s = float(cfg.get("be_plus_s", 0.12))
    pp_mode = str(cfg.get("pp_mode", "EMA50_03R"))  # EMA50_03R | OFF | EMA20_2R | EMA20_3R | EMA50_1R
    stag_days_l = int(cfg.get("stag_days_l", 0))
    stag_max_r_l = float(cfg.get("stag_max_r_l", 0.0))
    stag_days_s = int(cfg.get("stag_days_s", 0))
    stag_max_r_s = float(cfg.get("stag_max_r_s", 0.0))

    # H. Crypto LONG MR Exit Variations
    mr_exit_mode = str(cfg.get("mr_exit_mode", "BASE"))  # BASE (c>c[-1] | rsi>75 | 10d) | EMA4 | EMA5 | EMA8 | PREV_HIGH | RSI80_ONLY | PROFIT_ONLY | LIM_1R | LIM_15R | PART50_EMA8

    all_ts = sorted({int(t) for t in prepped["BTCUSDT"]["ts"] if sy <= bs._year_of(int(t)) <= ey})
    eq = float(cap)
    open_pos: Dict[str, Dict[str, Any]] = {}
    cd_until: Dict[str, int] = {}
    trades: List[Dict[str, Any]] = []
    deq: Dict[str, float] = {}
    liqs = 0
    partial_fills = 0

    def _book_partial(p: Dict[str, Any], frac_of_init: float, px: float, fee_r: float) -> bool:
        nonlocal eq, partial_fills
        part_q = min(p["qty"] * 0.90, p["iq"] * frac_of_init)
        rem_q = p["qty"] - part_q
        if part_q <= 0 or (part_q * px) < 10.0 or (rem_q * px) < 10.0:
            return False
        gross_p = ((px - p["entry"]) * part_q) if p["side"] == "LONG" else ((p["entry"] - px) * part_q)
        pfee = abs(part_q * px) * fee_r
        net_p = gross_p - pfee
        eq = max(10.0, eq + net_p)
        p["realized_part"] += net_p
        p["qty"] = rem_q
        partial_fills += 1
        return True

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
            # 1. STRICTLY CHECK LIQUIDATION & HARD SL FIRST (Zero optimistic bias!)
            if is_liq:
                ex = liq_px; rsn = "LIQUIDATION"; liqs += 1
            elif side == "LONG" and bl <= p["sl"]:
                ex = min(bo, p["sl"]); rsn = "HARD_SL"
            elif side == "SHORT" and bh >= p["sl"]:
                ex = max(bo, p["sl"]); rsn = "HARD_SL"

            # 2. Full Hard TP (Resting Limit — only checked AFTER surviving SL!)
            if ex is None and kind == "TR":
                if side == "LONG" and hard_tp_l_r > 0:
                    tpx = p["ie"] + hard_tp_l_r * p["sd"]
                    if bh >= tpx:
                        ex = max(bo, tpx); rsn = "HARD_TP"; ex_fee_r = fee_maker
                elif side == "SHORT" and hard_tp_s_r > 0:
                    tpx = p["ie"] - hard_tp_s_r * p["sd"]
                    if bl <= tpx:
                        ex = min(bo, tpx); rsn = "HARD_TP"; ex_fee_r = fee_maker

            # 3. Resting Limit Partial TPs (TR only — checked AFTER surviving SL!)
            if ex is None and kind == "TR":
                pt1_r = pt1_l_r if side == "LONG" else pt1_s_r
                pt1_f = pt1_l_f if side == "LONG" else pt1_s_f
                pt2_r = pt2_l_r if side == "LONG" else pt2_s_r
                pt2_f = pt2_l_f if side == "LONG" else pt2_s_f
                if pt1_r > 0 and pt1_f > 0 and not p["pt1"]:
                    t1 = (p["ie"] + pt1_r * p["sd"]) if side == "LONG" else (p["ie"] - pt1_r * p["sd"])
                    hit1 = (side == "LONG" and bh >= t1) or (side == "SHORT" and bl <= t1)
                    if hit1:
                        px1 = max(bo, t1) if side == "LONG" else min(bo, t1)
                        if _book_partial(p, pt1_f, px1, fee_maker):
                            p["pt1"] = True
                            if pt_lock_be:
                                if side == "LONG":
                                    p["sl"] = max(p["sl"], min(p["ie"] + 0.12 * p["sd"], bc * 0.998))
                                else:
                                    p["sl"] = min(p["sl"], max(p["ie"] - 0.12 * p["sd"], bc * 1.002))
                                p["be"] = True
                if pt2_r > 0 and pt2_f > 0 and p["pt1"] and not p["pt2"]:
                    t2 = (p["ie"] + pt2_r * p["sd"]) if side == "LONG" else (p["ie"] - pt2_r * p["sd"])
                    hit2 = (side == "LONG" and bh >= t2) or (side == "SHORT" and bl <= t2)
                    if hit2:
                        px2 = max(bo, t2) if side == "LONG" else min(bo, t2)
                        if _book_partial(p, pt2_f, px2, fee_maker):
                            p["pt2"] = True
                            if pt2_lock_1r:
                                if side == "LONG":
                                    p["sl"] = max(p["sl"], min(p["ie"] + 1.0 * p["sd"], bc * 0.998))
                                else:
                                    p["sl"] = min(p["sl"], max(p["ie"] - 1.0 * p["sd"], bc * 1.002))

            # 4. Signal / MR / Climax / Stagnation Exits (Close-evaluated!)
            if ex is None and side == "LONG" and kind == "MR":
                if mr_exit_mode == "BASE":
                    if (idx > 0 and bc > d["c"][idx - 1]) or d["rsi2"][idx] > 75.0 or days_h >= 10.0:
                        ex = bc; rsn = "MR_EXIT"
                elif mr_exit_mode == "EMA4":
                    if bc > d["ema4"][idx] or d["rsi2"][idx] > 80.0 or days_h >= 10.0:
                        ex = bc; rsn = "MR_EMA4"
                elif mr_exit_mode == "EMA5":
                    if bc > d["ema5"][idx] or d["rsi2"][idx] > 85.0 or days_h >= 10.0:
                        ex = bc; rsn = "MR_EMA5"
                elif mr_exit_mode == "EMA8":
                    if bc > d["ema8"][idx] or days_h >= 12.0:
                        ex = bc; rsn = "MR_EMA8"
                elif mr_exit_mode == "PREV_HIGH":
                    if (idx > 0 and bc > d["h"][idx - 1]) or days_h >= 10.0:
                        ex = bc; rsn = "MR_PREV_H"
                elif mr_exit_mode == "RSI80_ONLY":
                    if d["rsi2"][idx] > 80.0 or days_h >= 10.0:
                        ex = bc; rsn = "MR_RSI80"
                elif mr_exit_mode == "PROFIT_ONLY":
                    if (((idx > 0 and bc > d["c"][idx - 1]) or d["rsi2"][idx] > 75.0) and bc > p["entry"]) or days_h >= 10.0:
                        ex = bc; rsn = "MR_PROF"
                elif mr_exit_mode in ("LIM_1R", "LIM_15R"):
                    mult_m = 1.0 if mr_exit_mode == "LIM_1R" else 1.5
                    tpx = p["ie"] + mult_m * p["sd"]
                    if bh >= tpx:
                        ex = max(bo, tpx); rsn = mr_exit_mode; ex_fee_r = fee_maker
                    elif days_h >= 10.0:
                        ex = bc; rsn = "MR_TIME"
                elif mr_exit_mode == "PART50_EMA8":
                    if not p["pt1"] and ((idx > 0 and bc > d["c"][idx - 1]) or d["rsi2"][idx] > 75.0):
                        if _book_partial(p, 0.50, bc, fee_close):
                            p["pt1"] = True
                            p["sl"] = max(p["sl"], min(p["ie"], bc * 0.998))
                    elif p["pt1"] and (bc > d["ema8"][idx] or d["rsi2"][idx] > 90.0 or days_h >= 12.0):
                        ex = bc; rsn = "MR_RUNNER"
                    elif days_h >= 10.0:
                        ex = bc; rsn = "MR_TIME"

            elif ex is None and kind == "TR":
                cur_r = ((bc - p["ie"]) / p["sd"]) if side == "LONG" else ((p["ie"] - bc) / p["sd"])
                ext_e20 = ((bc - d["ema20"][idx]) / max(atr_v, 1e-9)) if side == "LONG" else ((d["ema20"][idx] - bc) / max(atr_v, 1e-9))

                # Climax Partial TP (Close-evaluated -> take windfall on parabolic spike!)
                if side == "LONG" and climax_pt_l_ext > 0 and not p["cpt"]:
                    if ext_e20 >= climax_pt_l_ext and cur_r >= climax_pt_l_minr:
                        if _book_partial(p, climax_pt_l_f, bc, fee_close):
                            p["cpt"] = True
                if side == "SHORT" and not p["cpt"]:
                    hit_cs = (climax_pt_s_ext > 0 and ext_e20 >= climax_pt_s_ext and cur_r >= climax_pt_s_minr) or (
                        climax_rsi_s_th > 0 and d["rsi2"][idx] <= climax_rsi_s_th and cur_r >= climax_pt_s_minr
                    )
                    if hit_cs:
                        if _book_partial(p, climax_pt_s_f, bc, fee_close):
                            p["cpt"] = True

                # Full Exit Signals
                if side == "LONG":
                    if d["st"][idx] == -1:
                        ex = bc; rsn = "ST_FLIP"
                    elif pp_mode == "EMA50_03R" and bc < d["ema50"][idx] and bc > p["entry"] and cur_r >= 0.3:
                        ex = bc; rsn = "PP_EMA50"
                    elif pp_mode == "EMA50_1R" and bc < d["ema50"][idx] and cur_r >= 1.0:
                        ex = bc; rsn = "PP_EMA50"
                    elif pp_mode == "EMA20_2R" and bc < d["ema20"][idx] and cur_r >= 2.0:
                        ex = bc; rsn = "PP_EMA20"
                    elif pp_mode == "EMA20_3R" and bc < d["ema20"][idx] and cur_r >= 3.0:
                        ex = bc; rsn = "PP_EMA20"
                    elif stag_days_l > 0 and days_h >= stag_days_l and cur_r <= stag_max_r_l:
                        ex = bc; rsn = "STAG_EXIT"
                else:
                    if d["st"][idx] == 1:
                        ex = bc; rsn = "ST_FLIP"
                    elif panic_cover_s_rsi > 0 and d["rsi2"][idx] <= panic_cover_s_rsi and cur_r >= panic_cover_s_minr:
                        ex = bc; rsn = "PANIC_COVER"
                    elif pp_mode == "EMA50_03R" and bc > d["ema50"][idx] and bc < p["entry"] and cur_r >= 0.3:
                        ex = bc; rsn = "PP_EMA50"
                    elif pp_mode == "EMA50_1R" and bc > d["ema50"][idx] and cur_r >= 1.0:
                        ex = bc; rsn = "PP_EMA50"
                    elif pp_mode == "EMA20_2R" and bc > d["ema20"][idx] and cur_r >= 2.0:
                        ex = bc; rsn = "PP_EMA20"
                    elif pp_mode == "EMA20_3R" and bc > d["ema20"][idx] and cur_r >= 3.0:
                        ex = bc; rsn = "PP_EMA20"
                    elif stag_days_s > 0 and days_h >= stag_days_s and cur_r <= stag_max_r_s:
                        ex = bc; rsn = "STAG_EXIT"

            if ex is not None:
                gross = ((ex - p["entry"]) * p["qty"]) if side == "LONG" else ((p["entry"] - ex) * p["qty"])
                net_rem = gross - p["fee"] - abs(p["qty"] * ex) * ex_fee_r - p["funding"]
                margin_pos = abs(p["entry"] * p["qty"]) / max(1.0, p["lev"])
                if net_rem < -margin_pos:
                    net_rem = -margin_pos
                eq = max(10.0, eq + net_rem)
                tot_pnl = net_rem + p["realized_part"]
                trades.append({"sym": sym, "side": side, "kind": kind, "close_year": bs._year_of(t), "pnl_usd": tot_pnl, "reason": rsn})
                if rsn in ("HARD_SL", "LIQUIDATION") and tot_pnl < 0:
                    cd_until[sym] = t + 2 * day_ms
                del open_pos[sym]
                closed_syms.add(sym)
                continue

            # 5. Causal Post-Bar SL / Pyramid / Adaptive Trail / MFE-Lock / Climax-Stop Update (applies to bar t+1!)
            if kind == "TR":
                if not p["be"]:
                    if side == "LONG" and bh >= p["ie"] + be_r_l * p["sd"]:
                        p["sl"] = max(p["sl"], min(p["ie"] + be_plus_l * p["sd"], bc * 0.998))
                        p["be"] = True
                    elif side == "SHORT" and bl <= p["ie"] - be_r_s * p["sd"]:
                        p["sl"] = min(p["sl"], max(p["ie"] - be_plus_s * p["sd"], bc * 1.002))
                        p["be"] = True
                if p["be"] and not p["pyr"] and not p["pt1"]:
                    if side == "LONG" and bh >= p["ie"] + 1.8 * p["sd"]:
                        ppx = max(bo, p["ie"] + 1.8 * p["sd"])
                        lev_p = lev_major if sym in ("BTCUSDT", "ETHUSDT") else lev_alt
                        add_q = min(p["iq"] * 0.5, ((eq / max_slots) * lev_p * 0.90) / max(ppx, 1e-9))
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
                        add_q = min(p["iq"] * 0.5, ((eq / max_slots) * lev_p * 0.90) / max(ppx, 1e-9))
                        if add_q * ppx >= (100.0 if sym in ("BTCUSDT", "ETHUSDT") else 20.0):
                            nq = p["qty"] + add_q
                            p["entry"] = (p["entry"] * p["qty"] + ppx * add_q) / nq
                            p["qty"] = nq
                            p["fee"] += add_q * ppx * fee_close
                            p["sl"] = min(p["sl"], p["ie"] - 0.25 * p["sd"])
                            p["pyr"] = True

                if side == "LONG":
                    p["best"] = max(p["best"], bh, bc)
                    mfe_r = (p["best"] - p["ie"]) / max(p["sd"], 1e-9)
                    # Adaptive Chandelier Trail
                    if mfe_r >= trail_after_r_l:
                        tm = trail_l
                        if prog_trail_l:
                            for r_th, mult_v in prog_trail_l:
                                if mfe_r >= r_th:
                                    tm = mult_v
                        csl = min(p["best"] - tm * atr_v, bc * 0.998)
                        if csl > p["sl"]:
                            p["sl"] = csl
                    if donch_trail_l > 0 and mfe_r >= 2.5:
                        dl = d["ll10"][idx] if donch_trail_l == 10 else d["ll14"][idx]
                        csl = min(dl, bc * 0.998)
                        if csl > p["sl"]:
                            p["sl"] = csl
                    # MFE Retracement Floor (never give back > (1-keep) of peak profit!)
                    if mfe_lock_l_minr > 0 and mfe_r >= mfe_lock_l_minr:
                        floor_sl = min(p["ie"] + (p["best"] - p["ie"]) * mfe_lock_l_keep, bc * 0.998)
                        if floor_sl > p["sl"]:
                            p["sl"] = floor_sl
                    # Discrete R-Step Ratchet
                    if r_steps_l:
                        for r_th, lock_r in r_steps_l:
                            if mfe_r >= r_th:
                                s_sl = min(p["ie"] + lock_r * p["sd"], bc * 0.998)
                                if s_sl > p["sl"]:
                                    p["sl"] = s_sl
                    # Climax Bar Low Stop (Livermore / Minervini!)
                    if climax_bar_stop_l_ext > 0:
                        ext_c = (bc - d["ema20"][idx]) / max(atr_v, 1e-9)
                        if ext_c >= climax_bar_stop_l_ext and mfe_r >= climax_bar_stop_l_minr:
                            c_sl = min(bl, bc * 0.998)
                            if c_sl > p["sl"]:
                                p["sl"] = c_sl
                else:
                    p["best"] = min(p["best"], bl, bc)
                    mfe_r = (p["ie"] - p["best"]) / max(p["sd"], 1e-9)
                    if mfe_r >= trail_after_r_s:
                        tm = trail_s
                        if prog_trail_s:
                            for r_th, mult_v in prog_trail_s:
                                if mfe_r >= r_th:
                                    tm = mult_v
                        csl = max(p["best"] + tm * atr_v, bc * 1.002)
                        if csl < p["sl"]:
                            p["sl"] = csl
                    if donch_trail_s > 0 and mfe_r >= 2.0:
                        dh = d["hh10"][idx] if donch_trail_s == 10 else d["hh14"][idx]
                        csl = max(dh, bc * 1.002)
                        if csl < p["sl"]:
                            p["sl"] = csl
                    if mfe_lock_s_minr > 0 and mfe_r >= mfe_lock_s_minr:
                        floor_sl = max(p["ie"] - (p["ie"] - p["best"]) * mfe_lock_s_keep, bc * 1.002)
                        if floor_sl < p["sl"]:
                            p["sl"] = floor_sl
                    if r_steps_s:
                        for r_th, lock_r in r_steps_s:
                            if mfe_r >= r_th:
                                s_sl = max(p["ie"] - lock_r * p["sd"], bc * 1.002)
                                if s_sl < p["sl"]:
                                    p["sl"] = s_sl
                    if climax_bar_stop_s_ext > 0:
                        ext_c = (d["ema20"][idx] - bc) / max(atr_v, 1e-9)
                        if ext_c >= climax_bar_stop_s_ext and mfe_r >= climax_bar_stop_s_minr:
                            c_sl = max(bh, bc * 1.002)
                            if c_sl < p["sl"]:
                                p["sl"] = c_sl
            p["last"] = bc

        # Scan EXACT V3.2 Entry Pro Signals
        breg = btc_reg.get(t, {"is_bull": True, "st_dir": 1, "ann_vol": 0.50})
        btc_bull = bool(breg["is_bull"])
        btc_bear = (not btc_bull) and (int(breg["st_dir"]) == -1)
        eff_vol = max(breg["ann_vol"], btc_vol10.get(t, 0.50))
        vol_mult = max(0.45, 0.55 / eff_vol) if eff_vol > 0.55 else 1.0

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
            ker_ok = bool(d["ker10"][idx] >= 0.25)
            vr_v = float(d["vol_ratio"][idx])
            fv = float(d["f_3d"][idx])
            wk_bull = bool(bc > e140)
            btc_ok = True if sym in ("BTCUSDT", "ETHUSDT") else btc_bull
            ext_l = (bc - e50) / max(atr_v, 1e-9)
            low_atr_pts = max(0.0, min(50.0, 50.0 - (atr_v / max(bc, 1e-9)) * 500.0))

            # V3.2 LONG TR: LongVol >= 1.0x MA20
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
            if len(open_pos) >= max_slots or opened_today >= 2:
                break
            if kind == "MR" and sum(1 for op in open_pos.values() if op["kind"] == "MR") >= 2:
                continue
            if side == "SHORT" and sum(1 for op in open_pos.values() if op["side"] == "SHORT") >= max_short_slots:
                continue
            cur_open_r = sum(max(0.0, ((op["entry"] - op["sl"]) if op["side"] == "LONG" else (op["sl"] - op["entry"])) * op["qty"]) for op in open_pos.values() if op["side"] == side) / max(eq, 1e-9) * 100.0
            if cur_open_r + eff_r > max_port_risk_pct:
                continue
            sl = (ep - sd) if side == "LONG" else (ep + sd)
            lev = lev_major if sym in ("BTCUSDT", "ETHUSDT") else lev_alt
            ex_not = sum(abs(op["qty"] * op["last"]) for op in open_pos.values())
            avail_m = max(0.0, eq - sum(abs(op["qty"] * op["last"]) / op["lev"] for op in open_pos.values()))
            qty, notl, mrg, _ = bot_engine.compute_risk_sized_order(eq, ep, sl, eff_r, lev, max_slots, ex_not)
            min_not = 100.0 if sym in ("BTCUSDT", "ETHUSDT") else 20.0
            if notl < min_not:
                rq = min_not / ep
                if (sd * rq / max(eq, 1e-9)) * 100.0 <= min(eff_r * 1.35, 6.5) and (min_not / lev) <= avail_m * 0.92:
                    qty, notl, mrg = rq, min_not, min_not / lev
                else:
                    continue
            if mrg > avail_m * 0.92:
                mrg = avail_m * 0.90; notl = mrg * lev; qty = notl / ep
                if notl < min_not:
                    continue
            open_pos[sym] = {
                "sym": sym, "side": side, "kind": kind, "lev": lev, "entry": ep, "ie": ep, "qty": qty, "iq": qty,
                "sl": sl, "sd": sd, "be": False, "pyr": False, "pt1": False, "pt2": False, "cpt": False,
                "realized_part": 0.0, "best": ep, "fee": notl * fee_open, "funding": 0.0, "open_ts": t, "last": ep,
            }
            opened_today += 1

        upnl = sum((((op["last"] - op["entry"]) if op["side"] == "LONG" else (op["entry"] - op["last"])) * op["qty"] - op["fee"] - op["funding"]) for op in open_pos.values())
        deq[bs._date_str(t)] = max(10.0, eq + upnl)

    return deq, trades, {"liqs": liqs, "partial_fills": partial_fills, **_side_pnl_breakdown(trades)}


# ---------------------------------------------------------------------------
# 2. GOLD & SILVER 4h+1D EXIT & TAKE-PROFIT SIMULATOR (Exact V3.2 Entry Pro Baseline)
# ---------------------------------------------------------------------------
def sim_gold_exit(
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

    base_risk, max_lev, hawk_scale = 2.5, 8.0, 0.60

    # --- Exit / TP Levers (default = exact V3.2!) ---
    pt1_r = float(cfg.get("pt1_r", 0.0))
    pt1_f = float(cfg.get("pt1_f", 0.0))
    pt2_r = float(cfg.get("pt2_r", 0.0))
    pt2_f = float(cfg.get("pt2_f", 0.0))
    climax_pt_ext = float(cfg.get("climax_pt_ext", 0.0))
    climax_pt_minr = float(cfg.get("climax_pt_minr", 3.5))
    climax_pt_f = float(cfg.get("climax_pt_f", 0.50))
    climax_bar_stop_ext = float(cfg.get("climax_bar_stop_ext", 0.0))
    climax_bar_stop_minr = float(cfg.get("climax_bar_stop_minr", 4.0))

    trail_mult = float(cfg.get("trail_mult", 5.0))
    trail_after_r = float(cfg.get("trail_after_r", 4.0))
    prog_trail = cfg.get("prog_trail")  # e.g. [(3.0, 4.5), (6.0, 3.5), (10.0, 2.5)]
    mfe_lock_minr = float(cfg.get("mfe_lock_minr", 0.0))
    mfe_lock_keep = float(cfg.get("mfe_lock_keep", 0.55))
    r_steps = cfg.get("r_steps")  # e.g. [(3.0, 1.0), (5.0, 2.5), (8.0, 5.0)]
    pp_ema20_r = float(cfg.get("pp_ema20_r", 0.0))  # close < EMA20 while R >= pp_ema20_r
    stag_days = float(cfg.get("stag_days", 0.0))
    stag_max_r = float(cfg.get("stag_max_r", 0.0))
    hard_tp_r = float(cfg.get("hard_tp_r", 0.0))

    # MR Exit Levers (BullMR LONG & BearMR SHORT)
    mr_ema = str(cfg.get("mr_ema", "ema4"))  # ema4 | ema5 | ema8 | ema10 | prev_hl | none
    mr_rsi_l = float(cfg.get("mr_rsi_l", 75.0))
    mr_rsi_s = float(cfg.get("mr_rsi_s", 25.0))
    mr_max_days = float(cfg.get("mr_max_days", 3.0))
    mr_profit_only = bool(cfg.get("mr_profit_only", False))
    mr_lim_tp_r = float(cfg.get("mr_lim_tp_r", 0.0))  # Intraday Limit TP on MR!
    mr_ibs_exit = float(cfg.get("mr_ibs_exit", 0.0))  # e.g. 0.75 (LONG IBS>=0.75, SHORT IBS<=0.25)

    partial_fills = 0

    def _book_gold_partial(sym: str, p: Dict[str, Any], frac_of_cur: float, px: float) -> bool:
        nonlocal eq, partial_fills
        part_q = p["qty"] * frac_of_cur
        if use_min_lot:
            spec = bot_mt5_bridge.get_mt5_contract_spec(sym, "GOLD")
            su = float(spec["lot_step"]) * float(spec["contract_size"])
            mu = float(spec["min_lot"]) * float(spec["contract_size"])
            part_q = math.floor((part_q + 1e-9) / su) * su
            rem_q = p["qty"] - part_q
            if part_q < mu - 1e-9 or rem_q < mu - 1e-9:
                return False
        else:
            rem_q = p["qty"] - part_q
            if part_q <= 0 or rem_q <= 0:
                return False
        gross_p = ((px - p["entry"]) * part_q) if p["side"] == "LONG" else ((p["entry"] - px) * part_q)
        net_p = gross_p - abs(part_q * px) * fee_side
        eq = max(10.0, eq + net_p)
        p["realized_part"] += net_p
        p["qty"] = rem_q
        partial_fills += 1
        return True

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
            ex = None; rsn = None

            # 1. STRICTLY CHECK HARD SL FIRST!
            if side == "LONG" and bl <= p["sl"]:
                ex = min(bo, p["sl"]); rsn = "HARD_SL"
            elif side == "SHORT" and bh >= p["sl"]:
                ex = max(bo, p["sl"]); rsn = "HARD_SL"

            # 2. Intraday Hard TP / Partial TP (checked AFTER surviving SL!)
            if ex is None and kind == "TR" and side == "LONG":
                if hard_tp_r > 0:
                    tpx = p["ie"] + hard_tp_r * p["sd"]
                    if bh >= tpx:
                        ex = max(bo, tpx); rsn = "HARD_TP"
                if ex is None and pt1_r > 0 and pt1_f > 0 and not p["pt1"]:
                    t1 = p["ie"] + pt1_r * p["sd"]
                    if bh >= t1:
                        px1 = max(bo, t1)
                        if _book_gold_partial(sym, p, pt1_f, px1):
                            p["pt1"] = True
                            p["sl"] = max(p["sl"], min(p["ie"] + 0.50 * p["sd"], bc * 0.998))
                        else:
                            # Non-splittable 0.01 lot -> lock SL only (exact MT5 EA behavior!)
                            p["pt1"] = True
                            p["sl"] = max(p["sl"], min(p["ie"] + 0.50 * p["sd"], bc * 0.998))
                if ex is None and pt2_r > 0 and pt2_f > 0 and p["pt1"] and not p["pt2"]:
                    t2 = p["ie"] + pt2_r * p["sd"]
                    if bh >= t2:
                        px2 = max(bo, t2)
                        if _book_gold_partial(sym, p, pt2_f, px2):
                            p["pt2"] = True
                            p["sl"] = max(p["sl"], min(p["ie"] + 2.0 * p["sd"], bc * 0.998))
                        else:
                            p["pt2"] = True
                            p["sl"] = max(p["sl"], min(p["ie"] + 2.0 * p["sd"], bc * 0.998))

            # 3. MR Intraday Limit TP (checked AFTER surviving SL!)
            if ex is None and kind == "MR" and mr_lim_tp_r > 0:
                tpx = (p["ie"] + mr_lim_tp_r * p["sd"]) if side == "LONG" else (p["ie"] - mr_lim_tp_r * p["sd"])
                if side == "LONG" and bh >= tpx:
                    ex = max(bo, tpx); rsn = "MR_LIM_TP"
                elif side == "SHORT" and bl <= tpx:
                    ex = min(bo, tpx); rsn = "MR_LIM_TP"

            # 4. Signal / Climax / Stagnation Exits
            if ex is None and kind == "TR" and side == "LONG":
                cur_r = (bc - p["ie"]) / max(p["sd"], 1e-9)
                ext_e20 = (bc - d["ema20"][idx]) / max(atr_v, 1e-9)
                if climax_pt_ext > 0 and not p["cpt"] and ext_e20 >= climax_pt_ext and cur_r >= climax_pt_minr:
                    if _book_gold_partial(sym, p, climax_pt_f, bc):
                        p["cpt"] = True
                if d["htf_bear"][idx]:
                    ex = bc; rsn = "1D_BEAR"
                elif pp_ema20_r > 0 and bc < d["ema20"][idx] and cur_r >= pp_ema20_r:
                    ex = bc; rsn = "PP_EMA20"
                elif stag_days > 0 and days_h >= stag_days and cur_r <= stag_max_r:
                    ex = bc; rsn = "STAG_EXIT"

            elif ex is None and kind == "MR":
                if side == "LONG":
                    if mr_ema == "prev_hl":
                        ema_hit = bool(idx > 0 and bc > d["h"][idx - 1])
                    elif mr_ema == "none":
                        ema_hit = False
                    else:
                        ema_hit = bool(bc > d[mr_ema][idx])
                    rsi_hit = bool(mr_rsi_l > 0 and d["rsi2"][idx] > mr_rsi_l)
                    ibs_hit = bool(mr_ibs_exit > 0 and d["ibs"][idx] >= mr_ibs_exit)
                    sig_hit = ema_hit or rsi_hit or ibs_hit
                    if (sig_hit and ((not mr_profit_only) or bc > p["entry"])) or days_h >= mr_max_days:
                        ex = bc; rsn = "MR_LONG_EXIT"
                else:
                    if mr_ema == "prev_hl":
                        ema_hit = bool(idx > 0 and bc < d["l"][idx - 1])
                    elif mr_ema == "none":
                        ema_hit = False
                    else:
                        ema_hit = bool(bc < d[mr_ema][idx])
                    rsi_hit = bool(mr_rsi_s > 0 and d["rsi2"][idx] < mr_rsi_s)
                    ibs_hit = bool(mr_ibs_exit > 0 and d["ibs"][idx] <= (1.0 - mr_ibs_exit))
                    sig_hit = ema_hit or rsi_hit or ibs_hit
                    if (sig_hit and ((not mr_profit_only) or bc < p["entry"])) or days_h >= mr_max_days:
                        ex = bc; rsn = "MR_SHORT_EXIT"

            if ex is not None:
                gross = ((ex - p["entry"]) * p["qty"]) if side == "LONG" else ((p["entry"] - ex) * p["qty"])
                net_rem = gross - p["fee"] - abs(p["qty"] * ex) * fee_side
                eq = max(10.0, eq + net_rem)
                tot_pnl = net_rem + p["realized_part"]
                trades.append({"sym": sym, "side": side, "kind": kind, "close_year": bs._year_of(t), "pnl_usd": tot_pnl, "reason": rsn})
                if rsn == "HARD_SL" and tot_pnl < 0:
                    cd_until[sym] = t + 2 * bar_ms
                del open_pos[sym]
                closed_syms.add(sym)
                continue

            # 5. Causal Post-Bar SL / Pyramid / Adaptive Trail / MFE-Lock / Climax-Stop Update
            if kind == "TR" and side == "LONG":
                p["best"] = max(p["best"], bh, bc)
                mfe_r = (p["best"] - p["ie"]) / max(p["sd"], 1e-9)
                if not p["be"] and bh >= p["ie"] + 1.5 * p["sd"]:
                    p["sl"] = max(p["sl"], p["ie"] + 0.15 * p["sd"])
                    p["be"] = True
                if p["be"] and not p["pyr"] and bh >= p["ie"] + 2.0 * p["sd"]:
                    ppx = max(bo, p["ie"] + 2.0 * p["sd"])
                    tot_not = sum(abs(op["qty"] * op["last"]) for op in open_pos.values())
                    add_q = min(p["iq"] * 1.0, max(0.0, eq * max_lev * 1.05 - tot_not) / max(ppx, 1e-9))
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
                if mfe_r >= trail_after_r and trail_mult > 0:
                    tm = trail_mult
                    if prog_trail:
                        for r_th, mult_v in prog_trail:
                            if mfe_r >= r_th:
                                tm = mult_v
                    csl = min(p["best"] - tm * atr_v, bc * 0.998)
                    if csl > p["sl"]:
                        p["sl"] = csl
                if mfe_lock_minr > 0 and mfe_r >= mfe_lock_minr:
                    floor_sl = min(p["ie"] + (p["best"] - p["ie"]) * mfe_lock_keep, bc * 0.998)
                    if floor_sl > p["sl"]:
                        p["sl"] = floor_sl
                if r_steps:
                    for r_th, lock_r in r_steps:
                        if mfe_r >= r_th:
                            s_sl = min(p["ie"] + lock_r * p["sd"], bc * 0.998)
                            if s_sl > p["sl"]:
                                p["sl"] = s_sl
                if climax_bar_stop_ext > 0:
                    ext_c = (bc - d["ema20"][idx]) / max(atr_v, 1e-9)
                    if ext_c >= climax_bar_stop_ext and mfe_r >= climax_bar_stop_minr:
                        c_sl = min(bl, bc * 0.998)
                        if c_sl > p["sl"]:
                            p["sl"] = c_sl
            p["last"] = bc

        # Scan EXACT V3.2 Entry Pro Signals (ExtE20 <= 2.5 ATR on LONG TR!)
        cands = []
        for sym, d in prepped.items():
            if sym in open_pos or sym in closed_syms:
                continue
            idx = d["ts_map"].get(t)
            if idx is None or idx < 65 or cd_until.get(sym, 0) > t:
                continue
            bh, bl, bc = d["h"][idx], d["l"][idx], d["c"][idx]
            atr_v = d["atr"][idx]
            c5_now, c5_prev = int(d["c5_b"][idx]), int(d["c5_b"][idx - 1])
            lm = hawk_scale if (d.get("hawkish") is not None and d["hawkish"][idx]) else 1.0
            ext_e20_g = (bc - d["ema20"][idx]) / max(atr_v, 1e-9)
            if d["htf_bull"][idx] and d["wk_bull"][idx] and c5_now >= 4 and c5_prev < 4 and d["chop14"][idx] < 58.0 and ext_e20_g <= 2.5:
                cands.append((100.0 + float(d["adx"][idx]), sym, "LONG", "TR", bc, 2.0 * atr_v, base_risk, lm))
            elif d["htf_bull"][idx] and d["wk_bull"][idx] and d["rsi2"][idx] < 15.0 and d["crsi"][idx] < 22.0 and d["ibs"][idx] <= 0.30:
                cands.append((80.0 + (15.0 - d["rsi2"][idx]), sym, "LONG", "MR", bc, 2.5 * atr_v, base_risk, lm))
            elif d["htf_bear"][idx] and d["wk_bear"][idx] and d["rsi2"][idx] > 88.0 and d["ibs"][idx] >= 0.70:
                cands.append((float(d["rsi2"][idx]), sym, "SHORT", "MR", bc, 2.5 * atr_v, base_risk, 1.0))

        cands.sort(key=lambda x: x[0], reverse=True)
        for _, sym, side, kind, ep, sl_dist, eff_r, lm in cands:
            if sym in open_pos or len(open_pos) >= 2:
                continue
            sl = (ep - sl_dist) if side == "LONG" else (ep + sl_dist)
            ex_not = sum(abs(op["qty"] * op["last"]) for op in open_pos.values())
            cur_r = sum(max(0.0, ((op["entry"] - op["sl"]) if op["side"] == "LONG" else (op["sl"] - op["entry"])) * op["qty"]) for op in open_pos.values())
            avail_m = max(0.0, eq - sum(abs(op["qty"] * op["last"]) / 20.0 for op in open_pos.values()))
            qty, notl, mrg, _ = bot_engine.compute_risk_sized_order(eq, ep, sl, eff_r, max_lev, 2, ex_not, vol_scale=lm)
            if use_min_lot:
                acct_s = {"mode": "LIVE", "exchange": "EXNESS_CFD", "mt5_bridge": {"configured": True}, "daily_max_loss_pct": 6.0, "max_slots": 2}
                ok_g, qty, notl, mrg, _ = bot_engine._apply_exchange_minimum_guard(
                    acct=acct_s, exec_mode="LIVE", sym=sym, strat_market="GOLD",
                    live_p=ep, sl_ref=sl, eq_now=eq, risk_pct=eff_r, max_lev=max_lev, usable_margin=avail_m * 0.92,
                    qty=qty, notional_usd=notl, margin_usd=mrg,
                    current_open_risk_pct=(cur_r / max(eq, 1e-9)) * 100.0, existing_notional=ex_not, daily_max_loss_pct=6.0,
                )
                if not ok_g:
                    continue
            if qty <= 0:
                continue
            open_pos[sym] = {
                "sym": sym, "side": side, "kind": kind, "entry": ep, "ie": ep, "qty": qty, "iq": qty,
                "sl": sl, "sd": sl_dist, "be": False, "pyr": False, "pt1": False, "pt2": False, "cpt": False,
                "realized_part": 0.0, "best": ep, "fee": notl * fee_side, "open_ts": t, "last": ep,
            }

        upnl = sum((((op["last"] - op["entry"]) if op["side"] == "LONG" else (op["entry"] - op["last"])) * op["qty"] - op["fee"]) for op in open_pos.values())
        deq[bs._date_str(t)] = max(10.0, eq + upnl)

    return deq, trades, {"partial_fills": partial_fills, **_side_pnl_breakdown(trades)}


# ---------------------------------------------------------------------------
# 3. US STOCKS 1D EXIT & TAKE-PROFIT SIMULATOR (Exness 104 Real Stocks · V3.2 Baseline)
# ---------------------------------------------------------------------------
def sim_us_exit(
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
    max_slots, long_risk, max_lev = 5, 3.0, 2.0

    # --- Exit / TP Levers (default = exact V3.2!) ---
    exit_ma = str(cfg.get("exit_ma", "ema4"))  # ema4 | ema5 | ema6 | ema8 | ema10 | sma5 | sma10 | prev_high | none
    exit_rsi2 = float(cfg.get("exit_rsi2", 75.0))  # 0 = disabled
    exit_ibs = float(cfg.get("exit_ibs", 0.0))     # e.g. 0.75 / 0.80 / 0.85
    profit_only = bool(cfg.get("profit_only", False))
    mom_carry_ibs = float(cfg.get("mom_carry_ibs", 0.0))  # If Close>EMA4 AND IBS>=0.80 -> hold 1 more bar & trail prev Low!
    max_days = float(cfg.get("max_days", 16.0))
    stag_days = float(cfg.get("stag_days", 0.0))   # Exit early if still losing after stag_days
    hard_sl_atr = float(cfg.get("hard_sl_atr", 4.5))
    be_trigger_atr = float(cfg.get("be_trigger_atr", 0.0))  # Move Hard SL to Entry once bar high >= entry + k*ATR
    trail_atr = float(cfg.get("trail_atr", 0.0))            # Trailing stop once in profit >= 1.5*ATR

    # Intraday Limit TP (strictly causal: uses entry price or yesterday's known indicator value!)
    lim_tp_atr = float(cfg.get("lim_tp_atr", 0.0))   # e.g. 1.5 / 2.0 / 2.5 / 3.0 ATR above entry
    lim_tp_prev_ma = str(cfg.get("lim_tp_prev_ma", ""))  # e.g. "ema4" / "ema5" / "prev_high" -> resting TP at yesterday's MA/High!

    # Partial TP + Runner (with exact Exness 1-share min_lot check!)
    part_mode = str(cfg.get("part_mode", ""))  # EMA4_TO_EMA8 | EMA4_TO_EMA10 | EMA4_TO_PREVL | LIM15ATR_TO_EMA8 | LIM2ATR_TO_EMA10
    part_frac = float(cfg.get("part_frac", 0.50))

    exness_skip_etfs = bot_engine._EXNESS_UNSUPPORTED_US_ETFS
    spy = prepped["SPY"]
    spy_dates = [(bs._date_str(int(t)), int(t)) for t in spy["ts"] if sy <= bs._year_of(int(t)) <= ey]
    eq = float(cap); open_pos: Dict[str, Dict[str, Any]] = {}; cd_idx: Dict[str, int] = {}
    p_in: List[Dict[str, Any]] = []; p_out: Dict[str, str] = {}; p_part: Dict[str, float] = {}
    trades: List[Dict[str, Any]] = []; deq: Dict[str, float] = {}
    partial_fills = 0

    def _book_us_partial(sym: str, p: Dict[str, Any], frac: float, px: float) -> bool:
        nonlocal eq, partial_fills
        part_q = p["qty"] * frac
        if use_min_lot:
            part_q = math.floor(part_q + 1e-9)  # 0.01 lot = 1 share minimum step!
            rem_q = p["qty"] - part_q
            if part_q < 1.0 - 1e-9 or rem_q < 1.0 - 1e-9:
                return False
        else:
            rem_q = p["qty"] - part_q
            if part_q <= 0 or rem_q <= 0:
                return False
        net_p = (px - p["entry"]) * part_q - abs(part_q * px) * fee_side
        eq = max(10.0, eq + net_p)
        p["realized_part"] += net_p
        p["qty"] = rem_q
        partial_fills += 1
        return True

    for day_i, (dstr, t) in enumerate(spy_dates):
        # 1. Process NEXT_OPEN full exits & partial exits
        for sym, rsn in list(p_out.items()):
            if sym not in open_pos:
                continue
            d = prepped[sym]; idx = d["date_map"].get(dstr)
            if idx is None:
                continue
            p = open_pos[sym]; ex = d["o"][idx]
            net_rem = (ex - p["entry"]) * p["qty"] - p["fee"] - abs(p["qty"] * ex) * fee_side
            eq = max(10.0, eq + net_rem)
            trades.append({"sym": sym, "side": "LONG", "kind": "MR", "close_year": bs._year_of(t), "pnl_usd": net_rem + p["realized_part"], "reason": rsn})
            del open_pos[sym]
        p_out.clear()

        for sym, frac in list(p_part.items()):
            if sym not in open_pos:
                continue
            d = prepped[sym]; idx = d["date_map"].get(dstr)
            if idx is None:
                continue
            p = open_pos[sym]; bo = d["o"][idx]
            if _book_us_partial(sym, p, frac, bo):
                p["pt1"] = True
                p["hsl"] = max(p["hsl"], min(p["entry"], bo * 0.998))
            else:
                # Cannot split 1 share on Exness: close full at next open if EMA4 partial mode so we don't leave unhedged
                net_rem = (bo - p["entry"]) * p["qty"] - p["fee"] - abs(p["qty"] * bo) * fee_side
                eq = max(10.0, eq + net_rem)
                trades.append({"sym": sym, "side": "LONG", "kind": "MR", "close_year": bs._year_of(t), "pnl_usd": net_rem + p["realized_part"], "reason": "PART_FULL_MINLOT"})
                del open_pos[sym]
        p_part.clear()

        # 2. Process NEXT_OPEN Entries (EXACT V3.2!)
        p_in.sort(key=lambda x: x["score"], reverse=True)
        opened_today_syms = set()
        for po in p_in:
            sym = po["sym"]
            if sym in open_pos or len(open_pos) >= max_slots:
                continue
            d = prepped[sym]; idx = d["date_map"].get(dstr)
            if idx is None:
                continue
            bo, bh, bl, bc = d["o"][idx], d["h"][idx], d["l"][idx], d["c"][idx]
            if bo <= 0 or po["sig_c"] <= 0:
                continue
            gap = (bo / po["sig_c"]) - 1.0
            if gap < -0.05 or gap > 0.01:
                continue
            ssl = round(bo - 2.5 * po["sig_atr"], 2)
            hsl = round(bo - hard_sl_atr * po["sig_atr"], 2)
            if ssl <= 0 or hsl <= 0:
                continue
            ex_not = sum(abs(o["qty"] * o["last"]) for o in open_pos.values())
            cur_r = sum(max(0.0, (o["entry"] - o["ssl"]) * o["qty"]) for o in open_pos.values())
            avail_m = max(0.0, eq - ex_not / 5.0)
            qty, notl, mrg, _ = bot_engine.compute_risk_sized_order(eq, bo, ssl, po["eff_r"], max_lev, max_slots, ex_not)
            if use_min_lot:
                acct_s = {"mode": "LIVE", "exchange": "EXNESS_CFD", "mt5_bridge": {"configured": True}, "daily_max_loss_pct": 6.0, "max_slots": max_slots}
                ok_g, qty, notl, mrg, _ = bot_engine._apply_exchange_minimum_guard(
                    acct=acct_s, exec_mode="LIVE", sym=sym, strat_market="US_STOCK", live_p=bo, sl_ref=ssl, eq_now=eq, risk_pct=po["eff_r"], max_lev=max_lev, usable_margin=avail_m * 0.92,
                    qty=qty, notional_usd=notl, margin_usd=mrg, current_open_risk_pct=(cur_r / max(eq, 1e-9)) * 100.0, existing_notional=ex_not, daily_max_loss_pct=6.0,
                )
                if not ok_g:
                    continue
            if qty <= 0:
                continue

            open_pos[sym] = {
                "sym": sym, "side": "LONG", "kind": "MR", "entry": bo, "ie": bo, "qty": qty,
                "ssl": ssl, "hsl": hsl, "sig_atr": po["sig_atr"], "best": bo, "be": False, "pt1": False,
                "carry_sl": 0.0, "realized_part": 0.0, "fee": notl * fee_side, "open_ts": t, "last": bc,
            }
            opened_today_syms.add(sym)
            # Conservative same-bar SL check FIRST!
            if bl <= hsl:
                net = (hsl - bo) * qty - open_pos[sym]["fee"] - abs(qty * hsl) * fee_side
                eq = max(10.0, eq + net)
                trades.append({"sym": sym, "side": "LONG", "kind": "MR", "close_year": bs._year_of(t), "pnl_usd": net, "reason": "SAME_BAR_SL"})
                cd_idx[sym] = day_i + 1
                del open_pos[sym]
                continue
            # Check same-day close exit signal (will exit NEXT_OPEN)
            if not part_mode:
                ma_hit = (idx > 0 and bc > d["h"][idx - 1]) if exit_ma == "prev_high" else (False if exit_ma == "none" else bc > d[exit_ma][idx])
                r_hit = (exit_rsi2 > 0 and d["rsi2"][idx] > exit_rsi2)
                i_hit = (exit_ibs > 0 and d["ibs"][idx] >= exit_ibs)
                if (ma_hit or r_hit or i_hit) and ((not profit_only) or bc > bo):
                    if mom_carry_ibs > 0 and d["ibs"][idx] >= mom_carry_ibs and bc > bo:
                        open_pos[sym]["carry_sl"] = bl
                    else:
                        p_out[sym] = "MR_EXIT"
            elif part_mode.startswith("EMA4_TO_") and (bc > d["ema4"][idx] or d["rsi2"][idx] > 75.0):
                p_part[sym] = part_frac
        p_in = []

        # 3. Manage existing open positions
        for sym in list(open_pos.keys()):
            if sym in opened_today_syms:
                continue
            d = prepped[sym]; idx = d["date_map"].get(dstr)
            if idx is None:
                continue
            p = open_pos[sym]; bo, bh, bl, bc = d["o"][idx], d["h"][idx], d["l"][idx], d["c"][idx]
            atr_v = d["atr"][idx]; days_h = (t - p["open_ts"]) / 86_400_000.0
            eff_sl = max(p["hsl"], p["carry_sl"])

            # 1. STRICTLY CHECK HARD / CARRY SL FIRST!
            if bl <= eff_sl:
                ex = min(bo, eff_sl)
                net_rem = (ex - p["entry"]) * p["qty"] - p["fee"] - abs(p["qty"] * ex) * fee_side
                eq = max(10.0, eq + net_rem)
                trades.append({"sym": sym, "side": "LONG", "kind": "MR", "close_year": bs._year_of(t), "pnl_usd": net_rem + p["realized_part"], "reason": "HARD_SL"})
                if net_rem + p["realized_part"] < 0:
                    cd_idx[sym] = day_i + 1
                del open_pos[sym]
                continue

            # 2. Causal Intraday Resting Limit TP (ONLY after surviving SL!)
            if lim_tp_atr > 0:
                tpx = p["ie"] + lim_tp_atr * p["sig_atr"]
                if bh >= tpx:
                    ex = max(bo, tpx)
                    net_rem = (ex - p["entry"]) * p["qty"] - p["fee"] - abs(p["qty"] * ex) * fee_side
                    eq = max(10.0, eq + net_rem)
                    trades.append({"sym": sym, "side": "LONG", "kind": "MR", "close_year": bs._year_of(t), "pnl_usd": net_rem + p["realized_part"], "reason": "LIM_TP_ATR"})
                    del open_pos[sym]
                    continue
            if lim_tp_prev_ma and idx > 0:
                tpx = d["h"][idx - 1] if lim_tp_prev_ma == "prev_high" else d[lim_tp_prev_ma][idx - 1]
                if tpx > p["entry"] and bh >= tpx:
                    ex = max(bo, tpx)
                    net_rem = (ex - p["entry"]) * p["qty"] - p["fee"] - abs(p["qty"] * ex) * fee_side
                    eq = max(10.0, eq + net_rem)
                    trades.append({"sym": sym, "side": "LONG", "kind": "MR", "close_year": bs._year_of(t), "pnl_usd": net_rem + p["realized_part"], "reason": "LIM_TP_MA"})
                    del open_pos[sym]
                    continue

            # Intraday Partial Limit TP modes
            if part_mode in ("LIM15ATR_TO_EMA8", "LIM2ATR_TO_EMA10") and not p["pt1"]:
                mult_p = 1.5 if part_mode == "LIM15ATR_TO_EMA8" else 2.0
                tpx = p["ie"] + mult_p * p["sig_atr"]
                if bh >= tpx:
                    px_f = max(bo, tpx)
                    if _book_us_partial(sym, p, part_frac, px_f):
                        p["pt1"] = True
                        p["hsl"] = max(p["hsl"], min(p["entry"], bc * 0.998))
                    else:
                        # Non-splittable 1 share -> exit full at limit TP!
                        net_rem = (px_f - p["entry"]) * p["qty"] - p["fee"] - abs(p["qty"] * px_f) * fee_side
                        eq = max(10.0, eq + net_rem)
                        trades.append({"sym": sym, "side": "LONG", "kind": "MR", "close_year": bs._year_of(t), "pnl_usd": net_rem + p["realized_part"], "reason": "LIM_FULL_MINLOT"})
                        del open_pos[sym]
                        continue

            p["last"] = bc
            # 3. Signal Exits (queued strictly for NEXT_OPEN!)
            if part_mode:
                if not p["pt1"]:
                    if part_mode.startswith("EMA4_TO_") and (bc > d["ema4"][idx] or d["rsi2"][idx] > 75.0):
                        p_part[sym] = part_frac
                    elif days_h >= max_days:
                        p_out[sym] = "TIME_EXIT"
                else:
                    if part_mode in ("EMA4_TO_EMA8", "LIM15ATR_TO_EMA8") and (bc > d["ema8"][idx] or d["rsi2"][idx] > 90.0 or days_h >= max_days):
                        p_out[sym] = "RUNNER_EMA8"
                    elif part_mode in ("EMA4_TO_EMA10", "LIM2ATR_TO_EMA10") and (bc > d["ema10"][idx] or d["rsi2"][idx] > 92.0 or days_h >= max_days):
                        p_out[sym] = "RUNNER_EMA10"
                    elif part_mode == "EMA4_TO_PREVL":
                        # Trail remaining 50% with previous bar Low!
                        if idx > 0 and bc < d["l"][idx - 1]:
                            p_out[sym] = "RUNNER_PREVL"
                        elif days_h >= max_days:
                            p_out[sym] = "TIME_EXIT"
            else:
                if p["carry_sl"] > 0:
                    # Momentum carryover mode: trail with yesterday's low, exit if weak close or max_days
                    if bc < d["ema4"][idx] or days_h >= max_days:
                        p_out[sym] = "CARRY_EXIT"
                    else:
                        p["carry_sl"] = max(p["carry_sl"], bl)
                else:
                    ma_hit = (idx > 0 and bc > d["h"][idx - 1]) if exit_ma == "prev_high" else (False if exit_ma == "none" else bc > d[exit_ma][idx])
                    r_hit = (exit_rsi2 > 0 and d["rsi2"][idx] > exit_rsi2)
                    i_hit = (exit_ibs > 0 and d["ibs"][idx] >= exit_ibs)
                    if (ma_hit or r_hit or i_hit) and ((not profit_only) or bc > p["entry"]):
                        if mom_carry_ibs > 0 and d["ibs"][idx] >= mom_carry_ibs and bc > p["entry"]:
                            p["carry_sl"] = bl
                        else:
                            p_out[sym] = "MR_EXIT"
                    elif stag_days > 0 and days_h >= stag_days and bc < p["entry"]:
                        p_out[sym] = "STAG_EXIT"
                    elif days_h >= max_days:
                        p_out[sym] = "TIME_EXIT"

            # 4. Causal Post-Bar BE / Trailing Stop
            p["best"] = max(p["best"], bh, bc)
            if be_trigger_atr > 0 and not p["be"] and bh >= p["ie"] + be_trigger_atr * p["sig_atr"]:
                p["hsl"] = max(p["hsl"], min(p["ie"], bc * 0.998))
                p["be"] = True
            if trail_atr > 0 and (p["best"] - p["ie"]) >= 1.5 * p["sig_atr"]:
                csl = min(p["best"] - trail_atr * atr_v, bc * 0.998)
                if csl > p["hsl"]:
                    p["hsl"] = csl

        # 4. Scan EXACT V3.2 Entry Pro Signals (Wilder ADX >= 22, ATR <= 5%)
        sreg = spy_reg.get(t, {"is_bull": False, "ema50_up": True, "ann_vol_20": 0.14})
        svol = float(sreg["ann_vol_20"])
        vol_mult = min(1.0, max(0.45, 0.16 / svol)) if svol > 0.16 else 1.0
        if sreg["is_bull"] and sreg["ema50_up"]:
            for sym, d in prepped.items():
                if sym == "SPY" or sym in exness_skip_etfs or sym in open_pos or cd_idx.get(sym, -1) >= day_i:
                    continue
                idx = d["date_map"].get(dstr)
                if idx is None or idx < 205:
                    continue
                bc, m2 = d["c"][idx], d["ma200"][idx]
                if not np.isfinite(m2) or bc <= m2 or d["ema50"][idx] <= m2 or bc <= d["ema50"][idx]:
                    continue
                if d["rsi2"][idx] < 20.0 and d["crsi"][idx] < 18.0 and d["cmf"][idx] > 0.0:
                    if d["adx"][idx] < 22.0 or d["atr_pct"][idx] > 0.050:
                        continue
                    h252 = d["h252"][idx] if np.isfinite(d["h252"][idx]) and d["h252"][idx] > 0 else bc
                    near52 = max(0.0, min(1.0, bc / h252))
                    p_in.append({"score": 100.0 + near52 * 50.0, "sym": sym, "sig_c": bc, "sig_atr": d["atr"][idx], "eff_r": long_risk * vol_mult})

        upnl = sum(((o["last"] - o["entry"]) * o["qty"] - o["fee"]) for o in open_pos.values())
        deq[dstr] = max(10.0, eq + upnl)

    return deq, trades, {"partial_fills": partial_fills}


# ---------------------------------------------------------------------------
# MAIN ROUND-1 EXPERIMENT SWEEP (~110+ Exit & Take-Profit Hypotheses)
# ---------------------------------------------------------------------------
def main() -> None:
    gd, cd, ud = bs.ensure_market_cache(bs.DEFAULT_CACHE_DIR, refresh=False)
    md, fd = bs.ensure_v3_aux_cache(bs.DEFAULT_CACHE_DIR, list(cd["symbols"].keys()), refresh=False)

    print("[Prep] Loading 6Y market data & enriching causal V3.2 entry + exit indicators...")
    paxg = {"XAUUSD": bs.prepare_gold_symbol("XAUUSD", gd["PAXG_4h"], gd["PAXG_1D"], macro_data=md)}
    sep._enrich_gold(paxg, {"XAUUSD": gd["PAXG_4h"]}, {"XAUUSD": gd["PAXG_1D"]})
    enrich_exit_features(paxg)

    gcsi = {
        "XAUUSD": bs.prepare_gold_symbol("XAUUSD", gd["XAUUSD_4h"], gd["XAUUSD_1D"], macro_data=md),
        "XAGUSD": bs.prepare_gold_symbol("XAGUSD", gd["XAGUSD_4h"], gd["XAGUSD_1D"], macro_data=md),
    }
    sep._enrich_gold(gcsi, {"XAUUSD": gd["XAUUSD_4h"], "XAGUSD": gd["XAGUSD_4h"]}, {"XAUUSD": gd["XAUUSD_1D"], "XAGUSD": gd["XAGUSD_1D"]})
    enrich_exit_features(gcsi)

    crypto_prep, btc_reg, btc_vol10 = bs.prepare_crypto_universe(cd["symbols"], funding_data=fd)
    sep._enrich_crypto(crypto_prep, cd["symbols"])
    enrich_exit_features(crypto_prep)

    us_prep, spy_reg = bs.prepare_us_universe(ud["symbols"])
    sep._enrich_us(us_prep, ud["symbols"])
    enrich_exit_features(us_prep)

    results: Dict[str, Any] = {
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "baseline": "V3.2 Entry Pro (Gold ExtE20<=2.5 R2.5% x8 · Crypto LongVol>=1.0 SL2.5L/2.0S R3.0/2.5 x2/1.5 Cap10% · US Exness-104 ADX>=22 ATR<=5% R3.0% x2)",
        "crypto_exits": [],
        "gold_exits": [],
        "us_exits": [],
    }

    # =========================================================================
    # 1. CRYPTO 1D EXIT & TAKE-PROFIT STUDY ($1,520.39 LIVE · V3.2 BASE)
    # =========================================================================
    print("\n=== 1. CRYPTO 1D EXIT & TAKE-PROFIT STUDY ($1,520.39 LIVE · V3.2 BASE) ===")
    crypto_tests = [
        ("C_V32_BASE (Current: Trail 4.0L/3.5S · PP_E50)", {}),
        # A. Fixed-R Partial Take-Profits (BOTH sides)
        ("C_PT1_BOTH_50@2R (50% @ +2R + BE)", {"pt1_l_r": 2.0, "pt1_l_f": 0.50, "pt1_s_r": 2.0, "pt1_s_f": 0.50}),
        ("C_PT1_BOTH_33@3R (33% @ +3R + BE)", {"pt1_l_r": 3.0, "pt1_l_f": 0.33, "pt1_s_r": 3.0, "pt1_s_f": 0.33}),
        ("C_PT1_BOTH_50@3R (50% @ +3R + BE)", {"pt1_l_r": 3.0, "pt1_l_f": 0.50, "pt1_s_r": 3.0, "pt1_s_f": 0.50}),
        ("C_PT1_BOTH_33@4R (33% @ +4R)", {"pt1_l_r": 4.0, "pt1_l_f": 0.33, "pt1_s_r": 4.0, "pt1_s_f": 0.33}),
        ("C_PT1_BOTH_50@5R (50% @ +5R)", {"pt1_l_r": 5.0, "pt1_l_f": 0.50, "pt1_s_r": 5.0, "pt1_s_f": 0.50}),
        ("C_PT2_BOTH_25@3R_25@6R (2-Tier Scale-Out)", {"pt1_l_r": 3.0, "pt1_l_f": 0.25, "pt2_l_r": 6.0, "pt2_l_f": 0.25, "pt1_s_r": 2.5, "pt1_s_f": 0.25, "pt2_s_r": 5.0, "pt2_s_f": 0.25}),
        ("C_PT2_BOTH_33@2.5R_33@5R (2-Tier Fast)", {"pt1_l_r": 2.5, "pt1_l_f": 0.33, "pt2_l_r": 5.0, "pt2_l_f": 0.33, "pt1_s_r": 2.0, "pt1_s_f": 0.33, "pt2_s_r": 4.0, "pt2_s_f": 0.33}),
        # B. Asymmetric Partial TP (LONG-only vs SHORT-only!)
        ("C_PT_LONG_ONLY_33@4R (Long 33%@4R)", {"pt1_l_r": 4.0, "pt1_l_f": 0.33}),
        ("C_PT_LONG_ONLY_33@6R (Long 33%@6R)", {"pt1_l_r": 6.0, "pt1_l_f": 0.33}),
        ("C_PT_SHORT_ONLY_50@2R (Short 50%@2R)", {"pt1_s_r": 2.0, "pt1_s_f": 0.50}),
        ("C_PT_SHORT_ONLY_50@2.5R (Short 50%@2.5R)", {"pt1_s_r": 2.5, "pt1_s_f": 0.50}),
        ("C_PT_SHORT_ONLY_50@3R (Short 50%@3R)", {"pt1_s_r": 3.0, "pt1_s_f": 0.50}),
        ("C_PT_SHORT_ONLY_33@2R_33@4R (Short 2-Tier)", {"pt1_s_r": 2.0, "pt1_s_f": 0.33, "pt2_s_r": 4.0, "pt2_s_f": 0.33}),
        ("C_HARD_TP_SHORT_3R (Short Full TP @ 3R)", {"hard_tp_s_r": 3.0}),
        ("C_HARD_TP_SHORT_4R (Short Full TP @ 4R)", {"hard_tp_s_r": 4.0}),
        ("C_HARD_TP_SHORT_5R (Short Full TP @ 5R)", {"hard_tp_s_r": 5.0}),
        # C. Parabolic / Climax Partial TP & Climax Bar Stop (Livermore / Minervini!)
        ("C_CLIMAX_PT_L_35ATR (Long Trim 35% @ Ext≥3.5)", {"climax_pt_l_ext": 3.5, "climax_pt_l_minr": 2.5, "climax_pt_l_f": 0.35}),
        ("C_CLIMAX_PT_L_45ATR (Long Trim 40% @ Ext≥4.5)", {"climax_pt_l_ext": 4.5, "climax_pt_l_minr": 3.0, "climax_pt_l_f": 0.40}),
        ("C_CLIMAX_PT_S_30ATR (Short Trim 40% @ Ext≥3.0)", {"climax_pt_s_ext": 3.0, "climax_pt_s_minr": 2.0, "climax_pt_s_f": 0.40}),
        ("C_CLIMAX_PT_S_RSI5 (Short Trim 50% @ RSI2≤5)", {"climax_rsi_s_th": 5.0, "climax_pt_s_minr": 1.8, "climax_pt_s_f": 0.50}),
        ("C_PANIC_COVER_S_RSI3 (Short Full Exit RSI2≤3)", {"panic_cover_s_rsi": 3.0, "panic_cover_s_minr": 2.0}),
        ("C_CLIMAX_STOP_L_35ATR (Long SL->BarLow Ext≥3.5)", {"climax_bar_stop_l_ext": 3.5, "climax_bar_stop_l_minr": 3.0}),
        ("C_CLIMAX_STOP_L_45ATR (Long SL->BarLow Ext≥4.5)", {"climax_bar_stop_l_ext": 4.5, "climax_bar_stop_l_minr": 3.5}),
        ("C_CLIMAX_STOP_S_30ATR (Short SL->BarHigh Ext≥3)", {"climax_bar_stop_s_ext": 3.0, "climax_bar_stop_s_minr": 2.0}),
        # D. Adaptive / Progressive / Delayed Chandelier Trail
        ("C_TRAIL_DELAY_L2R (Long Trail starts @ +2R)", {"trail_after_r_l": 2.0}),
        ("C_TRAIL_DELAY_L3R (Long Trail starts @ +3R)", {"trail_after_r_l": 3.0}),
        ("C_TRAIL_DELAY_S2R (Short Trail starts @ +2R)", {"trail_after_r_s": 2.0}),
        ("C_TRAIL_WIDE_L45 (Long Trail 4.5x ATR)", {"trail_l": 4.5}),
        ("C_TRAIL_WIDE_L50 (Long Trail 5.0x ATR)", {"trail_l": 5.0}),
        ("C_TRAIL_TIGHT_L30 (Long Trail 3.0x ATR)", {"trail_l": 3.0}),
        ("C_TRAIL_TIGHT_S25 (Short Trail 2.5x ATR)", {"trail_s": 2.5}),
        ("C_TRAIL_TIGHT_S28 (Short Trail 2.8x ATR)", {"trail_s": 2.8}),
        ("C_TRAIL_WIDE_S40 (Short Trail 4.0x ATR)", {"trail_s": 4.0}),
        ("C_PROG_TRAIL_L (4.5→3.5@3R→2.5@6R)", {"trail_l": 4.5, "prog_trail_l": [(3.0, 3.5), (6.0, 2.5)]}),
        ("C_PROG_TRAIL_L_TIGHT (4.0→2.8@3R→2.0@6R)", {"trail_l": 4.0, "prog_trail_l": [(3.0, 2.8), (6.0, 2.0)]}),
        ("C_PROG_TRAIL_S (3.5→2.5@2R→1.8@4R)", {"trail_s": 3.5, "prog_trail_s": [(2.0, 2.5), (4.0, 1.8)]}),
        ("C_PROG_TRAIL_BOTH (Prog L + Prog S)", {"trail_l": 4.5, "prog_trail_l": [(3.0, 3.5), (6.0, 2.5)], "trail_s": 3.5, "prog_trail_s": [(2.0, 2.5), (4.0, 1.8)]}),
        ("C_DONCH_TRAIL_10 (Donchian10 Trail @ +2.5R)", {"donch_trail_l": 10, "donch_trail_s": 10}),
        ("C_DONCH_TRAIL_14 (Donchian14 Trail @ +2.5R)", {"donch_trail_l": 14, "donch_trail_s": 14}),
        # E. MFE Profit-Lock Retracement Floor & R-Step Ratchet (Solves ATR Blow-off!)
        ("C_MFE_LOCK_L_3R_55% (Long Keep 55% MFE ≥3R)", {"mfe_lock_l_minr": 3.0, "mfe_lock_l_keep": 0.55}),
        ("C_MFE_LOCK_L_4R_65% (Long Keep 65% MFE ≥4R)", {"mfe_lock_l_minr": 4.0, "mfe_lock_l_keep": 0.65}),
        ("C_MFE_LOCK_S_2.5R_60% (Short Keep 60% MFE ≥2.5R)", {"mfe_lock_s_minr": 2.5, "mfe_lock_s_keep": 0.60}),
        ("C_MFE_LOCK_BOTH (L:60%@4R / S:60%@2.5R)", {"mfe_lock_l_minr": 4.0, "mfe_lock_l_keep": 0.60, "mfe_lock_s_minr": 2.5, "mfe_lock_s_keep": 0.60}),
        ("C_RSTEP_BOTH (3R→1.2R, 5R→3R, 8R→5.5R)", {"r_steps_l": [(3.0, 1.2), (5.0, 3.0), (8.0, 5.5)], "r_steps_s": [(2.5, 1.0), (4.0, 2.5), (6.0, 4.2)]}),
        # F. Profit-Protect, BE & Stagnation Time-Stop
        ("C_PP_OFF (Disable PP_EMA50 -> Pure ST+Trail)", {"pp_mode": "OFF"}),
        ("C_PP_EMA20_2R (Exit <EMA20 when R≥2.0)", {"pp_mode": "EMA20_2R"}),
        ("C_PP_EMA20_3R (Exit <EMA20 when R≥3.0)", {"pp_mode": "EMA20_3R"}),
        ("C_BE_FAST_1R (BE +0.15R @ +1.0R Both)", {"be_r_l": 1.0, "be_plus_l": 0.15, "be_r_s": 1.0, "be_plus_s": 0.15}),
        ("C_BE_S_FAST_1R (Short-only BE +0.15R @ +1.0R)", {"be_r_s": 1.0, "be_plus_s": 0.15}),
        ("C_STAG_10D_NEG (Cut dead TR if ≥10d & R≤0)", {"stag_days_l": 10, "stag_max_r_l": 0.0, "stag_days_s": 10, "stag_max_r_s": 0.0}),
        ("C_STAG_14D_NEG (Cut dead TR if ≥14d & R≤0)", {"stag_days_l": 14, "stag_max_r_l": 0.0, "stag_days_s": 14, "stag_max_r_s": 0.0}),
        # G. Crypto LONG MR Exit Upgrades
        ("C_MR_EXIT_EMA4 (MR: Close>EMA4 or RSI>80)", {"mr_exit_mode": "EMA4"}),
        ("C_MR_EXIT_EMA5 (MR: Close>EMA5 or RSI>85)", {"mr_exit_mode": "EMA5"}),
        ("C_MR_EXIT_EMA8 (MR: Close>EMA8)", {"mr_exit_mode": "EMA8"}),
        ("C_MR_EXIT_PREV_H (MR: Close>High[t-1])", {"mr_exit_mode": "PREV_HIGH"}),
        ("C_MR_EXIT_PROFIT (MR: Exit only when Green)", {"mr_exit_mode": "PROFIT_ONLY"}),
        ("C_MR_EXIT_LIM1R (MR: Intraday Limit TP +1.0R)", {"mr_exit_mode": "LIM_1R"}),
        ("C_MR_EXIT_PART50 (MR: 50%@1stBounce + 50%→EMA8)", {"mr_exit_mode": "PART50_EMA8"}),
    ]
    for nm, cfg in crypto_tests:
        d, tr, dg = sim_crypto_exit(crypto_prep, btc_reg, btc_vol10, 1520.39, 2021, 2026, cfg)
        m = bs.summarize_curve(1520.39, d, tr, None, 365.0)
        di, ti, _ = sim_crypto_exit(crypto_prep, btc_reg, btc_vol10, 1520.39, 2021, 2023, cfg)
        mi = bs.summarize_curve(1520.39, di, ti, None, 365.0)
        do, to, _ = sim_crypto_exit(crypto_prep, btc_reg, btc_vol10, 1520.39, 2024, 2026, cfg)
        mo = bs.summarize_curve(1520.39, do, to, None, 365.0)
        rec = {
            "name": nm, "cfg": cfg, **m, "liqs": dg["liqs"], "partial_fills": dg["partial_fills"],
            "long_pnl": dg["long"]["pnl"], "long_wr": dg["long"]["wr"],
            "short_pnl": dg["short"]["pnl"], "short_wr": dg["short"]["wr"],
            "is_ret": mi["ret_pct"], "is_dd": mi["max_dd_pct"], "oos_ret": mo["ret_pct"], "oos_dd": mo["max_dd_pct"],
        }
        results["crypto_exits"].append(rec)
        print(f"  {nm:47s} | WR{m['wr_pct']:4.1f}% PF{m['pf']:4.2f} | CAGR{m['cagr_pct']:+6.1f}% DD{m['max_dd_pct']:5.1f}% Cal{m['calmar']:4.2f} Sh{m['sharpe']:4.2f} | L:${dg['long']['pnl']:+7.0f} S:${dg['short']['pnl']:+6.0f} | IS{mi['ret_pct']:+5.0f}% OOS{mo['ret_pct']:+5.0f}% | Liq={dg['liqs']}")

    # =========================================================================
    # 2. GOLD & SILVER 4h+1D EXIT & TAKE-PROFIT STUDY (PAXG $1.25k, $10k & GC+SI)
    # =========================================================================
    print("\n=== 2. GOLD & SILVER 4h+1D EXIT & TAKE-PROFIT STUDY (V3.2 BASE) ===")
    gold_tests = [
        ("G_V32_BASE (Current: Trail5@4R · MR EMA4/3d)", {}),
        # A. Post-PYR Partial TP & Climax Partial TP
        ("G_PT1_50@4R (Sell 50% @ +4R, lock +0.5R)", {"pt1_r": 4.0, "pt1_f": 0.50}),
        ("G_PT1_50@5R (Sell 50% @ +5R, lock +0.5R)", {"pt1_r": 5.0, "pt1_f": 0.50}),
        ("G_PT1_50@6R (Sell 50% @ +6R, lock +0.5R)", {"pt1_r": 6.0, "pt1_f": 0.50}),
        ("G_PT1_50@8R (Sell 50% @ +8R, lock +0.5R)", {"pt1_r": 8.0, "pt1_f": 0.50}),
        ("G_PT1_33@5R (Sell 33% @ +5R)", {"pt1_r": 5.0, "pt1_f": 0.33}),
        ("G_PT2_33@4R_33@8R (2-Tier Scale-Out)", {"pt1_r": 4.0, "pt1_f": 0.33, "pt2_r": 8.0, "pt2_f": 0.50}),
        ("G_CLIMAX_PT_35ATR (Trim 50% @ Ext≥3.5, R≥3.5)", {"climax_pt_ext": 3.5, "climax_pt_minr": 3.5, "climax_pt_f": 0.50}),
        ("G_CLIMAX_PT_45ATR (Trim 50% @ Ext≥4.5, R≥4.0)", {"climax_pt_ext": 4.5, "climax_pt_minr": 4.0, "climax_pt_f": 0.50}),
        ("G_CLIMAX_STOP_35ATR (SL->BarLow @ Ext≥3.5, R≥4)", {"climax_bar_stop_ext": 3.5, "climax_bar_stop_minr": 4.0}),
        ("G_CLIMAX_STOP_45ATR (SL->BarLow @ Ext≥4.5, R≥5)", {"climax_bar_stop_ext": 4.5, "climax_bar_stop_minr": 5.0}),
        ("G_HARD_TP_10R (Cap Full TP @ +10R)", {"hard_tp_r": 10.0}),
        # B. Adaptive / Progressive / Earlier Trail & MFE Profit-Lock (Closing +2R..+4R Gap!)
        ("G_TRAIL_5@3R (Trail 5x starts @ +3R)", {"trail_after_r": 3.0, "trail_mult": 5.0}),
        ("G_TRAIL_4@3R (Trail 4x starts @ +3R)", {"trail_after_r": 3.0, "trail_mult": 4.0}),
        ("G_TRAIL_4@4R (Trail 4x starts @ +4R)", {"trail_after_r": 4.0, "trail_mult": 4.0}),
        ("G_TRAIL_35@4R (Trail 3.5x starts @ +4R)", {"trail_after_r": 4.0, "trail_mult": 3.5}),
        ("G_TRAIL_6@4R (Trail 6x starts @ +4R)", {"trail_after_r": 4.0, "trail_mult": 6.0}),
        ("G_PROG_TRAIL_A (5x@3R → 3.5x@6R → 2.5x@10R)", {"trail_after_r": 3.0, "trail_mult": 5.0, "prog_trail": [(6.0, 3.5), (10.0, 2.5)]}),
        ("G_PROG_TRAIL_B (5x@4R → 3.5x@7R → 2.5x@11R)", {"trail_after_r": 4.0, "trail_mult": 5.0, "prog_trail": [(7.0, 3.5), (11.0, 2.5)]}),
        ("G_MFE_LOCK_3R_50% (Keep 50% MFE once ≥3R)", {"mfe_lock_minr": 3.0, "mfe_lock_keep": 0.50}),
        ("G_MFE_LOCK_4R_60% (Keep 60% MFE once ≥4R)", {"mfe_lock_minr": 4.0, "mfe_lock_keep": 0.60}),
        ("G_MFE_LOCK_5R_65% (Keep 65% MFE once ≥5R)", {"mfe_lock_minr": 5.0, "mfe_lock_keep": 0.65}),
        ("G_RSTEP_A (3R→1R, 5R→2.5R, 8R→5R)", {"r_steps": [(3.0, 1.0), (5.0, 2.5), (8.0, 5.0)]}),
        ("G_RSTEP_B (3.5R→1.2R, 6R→3.5R, 10R→7R)", {"r_steps": [(3.5, 1.2), (6.0, 3.5), (10.0, 7.0)]}),
        ("G_PP_EMA20_3R (Exit <EMA20 when R≥3.0)", {"pp_ema20_r": 3.0}),
        ("G_PP_EMA20_5R (Exit <EMA20 when R≥5.0)", {"pp_ema20_r": 5.0}),
        ("G_STAG_5D_NEG (Cut dead TR if ≥5d & R≤0)", {"stag_days": 5.0, "stag_max_r": 0.0}),
        ("G_STAG_8D_NEG (Cut dead TR if ≥8d & R≤0)", {"stag_days": 8.0, "stag_max_r": 0.0}),
        # C. Gold BullMR (LONG) & BearMR (SHORT) Exit Upgrades
        ("G_MR_EMA5_RSI80 (MR: EMA5 / RSI 80-20)", {"mr_ema": "ema5", "mr_rsi_l": 80.0, "mr_rsi_s": 20.0}),
        ("G_MR_EMA8_5D (MR: EMA8 / RSI 85-15 / 5d)", {"mr_ema": "ema8", "mr_rsi_l": 85.0, "mr_rsi_s": 15.0, "mr_max_days": 5.0}),
        ("G_MR_EMA10_5D (MR: EMA10 / RSI 85-15 / 5d)", {"mr_ema": "ema10", "mr_rsi_l": 85.0, "mr_rsi_s": 15.0, "mr_max_days": 5.0}),
        ("G_MR_PREV_HL (MR: Close>High[-1] / <Low[-1])", {"mr_ema": "prev_hl", "mr_rsi_l": 0.0, "mr_rsi_s": 0.0}),
        ("G_MR_EMA4_ONLY (MR: Drop RSI2, pure EMA4/3d)", {"mr_ema": "ema4", "mr_rsi_l": 0.0, "mr_rsi_s": 0.0}),
        ("G_MR_PROFIT_ONLY (MR: Exit EMA4 only if Green)", {"mr_profit_only": True, "mr_max_days": 5.0}),
        ("G_MR_LIM_TP_10R (MR: +1.0R Limit TP + EMA4)", {"mr_lim_tp_r": 1.0}),
        ("G_MR_LIM_TP_15R (MR: +1.5R Limit TP + EMA4)", {"mr_lim_tp_r": 1.5}),
        ("G_MR_IBS_75 (MR: Exit on IBS≥0.75 / ≤0.25)", {"mr_ema": "none", "mr_rsi_l": 0.0, "mr_rsi_s": 0.0, "mr_ibs_exit": 0.75}),
    ]
    for nm, cfg in gold_tests:
        d1, t1, dg1 = sim_gold_exit(paxg, 1250.0, 2021, 2026, True, cfg)
        m1 = bs.summarize_curve(1250.0, d1, t1, None, 365.0)
        d10, t10, dg10 = sim_gold_exit(paxg, 10000.0, 2021, 2026, False, cfg)
        m10 = bs.summarize_curve(10000.0, d10, t10, None, 365.0)
        d10i, t10i, _ = sim_gold_exit(paxg, 10000.0, 2021, 2023, False, cfg)
        m10i = bs.summarize_curve(10000.0, d10i, t10i, None, 365.0)
        d10o, t10o, _ = sim_gold_exit(paxg, 10000.0, 2024, 2026, False, cfg)
        m10o = bs.summarize_curve(10000.0, d10o, t10o, None, 365.0)
        dgs, tgs, dggs = sim_gold_exit(gcsi, 1250.0, 2025, 2026, True, cfg)
        mgs = bs.summarize_curve(1250.0, dgs, tgs, None, 365.0)
        rec = {
            "name": nm, "cfg": cfg, "paxg_1250": m1, "paxg_10k": m10, "gcsi_1250": mgs,
            "p10_is_ret": m10i["ret_pct"], "p10_oos_ret": m10o["ret_pct"],
            "p10_long_pnl": dg10["long"]["pnl"], "p10_short_pnl": dg10["short"]["pnl"],
            "partials_1250": dg1["partial_fills"], "partials_10k": dg10["partial_fills"],
        }
        results["gold_exits"].append(rec)
        print(f"  {nm:46s} | $1.25k {m1['cagr_pct']:+5.1f}% DD{m1['max_dd_pct']:5.1f}% Cal{m1['calmar']:4.2f} | $10k {m10['cagr_pct']:+5.1f}% DD{m10['max_dd_pct']:5.1f}% Cal{m10['calmar']:4.2f} (IS{m10i['ret_pct']:+4.0f}% OOS{m10o['ret_pct']:+4.0f}%) | GC+SI {mgs['cagr_pct']:+6.1f}% Cal{mgs['calmar']:4.2f}")

    # =========================================================================
    # 3. US STOCKS 1D EXIT & TAKE-PROFIT STUDY (Exness 104 Real Stocks · V3.2 BASE)
    # =========================================================================
    print("\n=== 3. US STOCKS 1D EXIT & TAKE-PROFIT STUDY (EXNESS 104 · V3.2 BASE) ===")
    us_tests = [
        ("U_V32_BASE (Current: EMA4 / RSI>75 / 16d / SL4.5)", {}),
        # A. Moving-Average & Indicator Exit Variations (NEXT_OPEN)
        ("U_EMA4_ONLY (Drop RSI>75 -> Pure EMA4)", {"exit_ma": "ema4", "exit_rsi2": 0.0}),
        ("U_EMA5_RSI80 (Close>EMA5 or RSI>80)", {"exit_ma": "ema5", "exit_rsi2": 80.0}),
        ("U_EMA5_ONLY (Pure Close>EMA5)", {"exit_ma": "ema5", "exit_rsi2": 0.0}),
        ("U_EMA6_ONLY (Pure Close>EMA6)", {"exit_ma": "ema6", "exit_rsi2": 0.0}),
        ("U_EMA8_ONLY (Pure Close>EMA8)", {"exit_ma": "ema8", "exit_rsi2": 0.0}),
        ("U_EMA10_ONLY (Pure Close>EMA10)", {"exit_ma": "ema10", "exit_rsi2": 0.0}),
        ("U_SMA5_ONLY (Connors Classic: Close>SMA5)", {"exit_ma": "sma5", "exit_rsi2": 0.0}),
        ("U_SMA10_ONLY (Close>SMA10)", {"exit_ma": "sma10", "exit_rsi2": 0.0}),
        ("U_PREV_HIGH (Larry Williams: Close>High[t-1])", {"exit_ma": "prev_high", "exit_rsi2": 0.0}),
        ("U_PREV_HIGH_RSI85 (Close>High[-1] or RSI>85)", {"exit_ma": "prev_high", "exit_rsi2": 85.0}),
        ("U_IBS_75 (Pure IBS >= 0.75)", {"exit_ma": "none", "exit_rsi2": 0.0, "exit_ibs": 0.75}),
        ("U_IBS_80 (Pure IBS >= 0.80)", {"exit_ma": "none", "exit_rsi2": 0.0, "exit_ibs": 0.80}),
        ("U_RSI80_ONLY (Pure RSI2 > 80)", {"exit_ma": "none", "exit_rsi2": 80.0}),
        ("U_RSI85_ONLY (Pure RSI2 > 85)", {"exit_ma": "none", "exit_rsi2": 85.0}),
        ("U_RSI90_ONLY (Pure RSI2 > 90)", {"exit_ma": "none", "exit_rsi2": 90.0}),
        # B. Profit-Gated & Momentum-Carryover Extensions
        ("U_PROFIT_ONLY_EMA4 (EMA4 only when Green)", {"profit_only": True}),
        ("U_PROFIT_ONLY_EMA5 (EMA5 only when Green)", {"exit_ma": "ema5", "exit_rsi2": 80.0, "profit_only": True}),
        ("U_MOM_CARRY_80 (If IBS≥0.80 hold & trail Low)", {"mom_carry_ibs": 0.80}),
        ("U_MOM_CARRY_70 (If IBS≥0.70 hold & trail Low)", {"mom_carry_ibs": 0.70}),
        # C. Causal Intraday Resting Limit Take-Profits
        ("U_LIM_TP_15ATR (Limit TP +1.5x ATR + EMA4)", {"lim_tp_atr": 1.5}),
        ("U_LIM_TP_20ATR (Limit TP +2.0x ATR + EMA4)", {"lim_tp_atr": 2.0}),
        ("U_LIM_TP_25ATR (Limit TP +2.5x ATR + EMA4)", {"lim_tp_atr": 2.5}),
        ("U_LIM_TP_30ATR (Limit TP +3.0x ATR + EMA4)", {"lim_tp_atr": 3.0}),
        ("U_LIM_TP_25ATR_PURE (Limit TP +2.5x ATR only)", {"lim_tp_atr": 2.5, "exit_ma": "none", "exit_rsi2": 0.0}),
        ("U_LIM_TP_PREV_EMA4 (Resting Limit @ EMA4[t-1])", {"lim_tp_prev_ma": "ema4"}),
        ("U_LIM_TP_PREV_EMA5 (Resting Limit @ EMA5[t-1])", {"lim_tp_prev_ma": "ema5"}),
        ("U_LIM_TP_PREV_HIGH (Resting Limit @ High[t-1])", {"lim_tp_prev_ma": "prev_high"}),
        # D. Partial TP + Runner (Exact Exness 1-share min_lot modeled!)
        ("U_PART_50@EMA4_TO_EMA8 (50%@EMA4 + 50%→EMA8)", {"part_mode": "EMA4_TO_EMA8", "part_frac": 0.50}),
        ("U_PART_50@EMA4_TO_EMA10 (50%@EMA4 + 50%→EMA10)", {"part_mode": "EMA4_TO_EMA10", "part_frac": 0.50}),
        ("U_PART_50@EMA4_TO_PREVL (50%@EMA4 + Trail Low)", {"part_mode": "EMA4_TO_PREVL", "part_frac": 0.50}),
        ("U_PART_50@15ATR_TO_EMA8 (50%@+1.5ATR → EMA8)", {"part_mode": "LIM15ATR_TO_EMA8", "part_frac": 0.50}),
        ("U_PART_50@20ATR_TO_EMA10 (50%@+2.0ATR → EMA10)", {"part_mode": "LIM2ATR_TO_EMA10", "part_frac": 0.50}),
        # E. Hard SL, Breakeven, Trail & Time-Stop / Stagnation
        ("U_HSL_35ATR (Hard SL 3.5x ATR)", {"hard_sl_atr": 3.5}),
        ("U_HSL_55ATR (Hard SL 5.5x ATR)", {"hard_sl_atr": 5.5}),
        ("U_HSL_65ATR (Hard SL 6.5x ATR)", {"hard_sl_atr": 6.5}),
        ("U_MAXD_7 (Max Hold 7 Days)", {"max_days": 7.0}),
        ("U_MAXD_10 (Max Hold 10 Days)", {"max_days": 10.0}),
        ("U_MAXD_22 (Max Hold 22 Days)", {"max_days": 22.0}),
        ("U_STAG_5D (Cut Red Trades @ 5d)", {"stag_days": 5.0}),
        ("U_STAG_7D (Cut Red Trades @ 7d)", {"stag_days": 7.0}),
        ("U_BE_15ATR (Move SL->BE @ +1.5x ATR)", {"be_trigger_atr": 1.5}),
        ("U_TRAIL_20ATR (Trail 2x ATR after +1.5x ATR)", {"trail_atr": 2.0, "exit_ma": "ema8", "exit_rsi2": 0.0}),
    ]
    for nm, cfg in us_tests:
        d7, t7, dg7 = sim_us_exit(us_prep, spy_reg, 770.98, 2021, 2026, True, cfg)
        m7 = bs.summarize_curve(770.98, d7, t7, None, 252.0)
        d10, t10, dg10 = sim_us_exit(us_prep, spy_reg, 10000.0, 2021, 2026, False, cfg)
        m10 = bs.summarize_curve(10000.0, d10, t10, None, 252.0)
        di, ti, _ = sim_us_exit(us_prep, spy_reg, 770.98, 2021, 2023, True, cfg)
        mi = bs.summarize_curve(770.98, di, ti, None, 252.0)
        do, to, _ = sim_us_exit(us_prep, spy_reg, 770.98, 2024, 2026, True, cfg)
        mo = bs.summarize_curve(770.98, do, to, None, 252.0)
        rec = {
            "name": nm, "cfg": cfg, "us_771": m7, "us_10k": m10,
            "is_ret": mi["ret_pct"], "is_dd": mi["max_dd_pct"], "oos_ret": mo["ret_pct"], "oos_dd": mo["max_dd_pct"],
            "partials_771": dg7["partial_fills"], "partials_10k": dg10["partial_fills"],
        }
        results["us_exits"].append(rec)
        print(f"  {nm:47s} | WR{m7['wr_pct']:4.1f}% PF{m7['pf']:4.2f} | $771 {m7['cagr_pct']:+5.1f}% DD{m7['max_dd_pct']:5.1f}% Cal{m7['calmar']:4.2f} Sh{m7['sharpe']:4.2f} | $10k {m10['cagr_pct']:+5.1f}% Cal{m10['calmar']:4.2f} | IS{mi['ret_pct']:+4.0f}% OOS{mo['ret_pct']:+4.0f}%")

    # Save permanent JSON & Markdown report
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with open(OUT_DIR / "exit_points_study.json", "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)

    md: List[str] = [
        "# Nghiên cứu Định lượng Sâu: Điểm Chốt Lời, Chốt Từng Phần & Thoát Lệnh (Nền V3.2 Entry Pro)",
        "",
        f"- **Thời điểm chạy (UTC)**: `{results['generated_utc']}`",
        f"- **Nền chuẩn so sánh**: `{results['baseline']}`",
        "- **Nguyên tắc chống thiên vị (Zero Lookahead)**: Trong cùng 1 nến luôn kiểm tra `HARD_SL` TRƯỚC `TP/Partial TP`; Trailing Stop & MFE Lock chỉ cập nhật sau khi đóng nến cho nến kế tiếp; Partial TP trên Exness tuân thủ đúng bước `0.01 Lot` thực tế (không chia ảo `0.005 Lot`).",
        "",
        "## 1. Crypto Top-48 1D (`$1,520.39` LIVE — Cả LONG & SHORT)",
        "",
        "| Phương án | WR | PF | CAGR | Max DD | Calmar | Sharpe | Lãi LONG | Lãi SHORT | IS `21–23` | OOS `24–26` | Liq |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in results["crypto_exits"]:
        md.append(f"| {r['name']} | `{r['wr_pct']:.1f}%` | `{r['pf']:.2f}` | `{r['cagr_pct']:+.1f}%` | `{r['max_dd_pct']:.1f}%` | `{r['calmar']:.2f}` | `{r['sharpe']:.2f}` | `${r['long_pnl']:+,.0f}` | `${r['short_pnl']:+,.0f}` | `{r['is_ret']:+.0f}%` | `{r['oos_ret']:+.0f}%` | `{r['liqs']}` |")

    md.extend([
        "",
        "## 2. Vàng & Bạc 4h+1D (`PAXG $1,250`, `PAXG $10k`, 2-Slot `GC+SI $1,250`)",
        "",
        "| Phương án | PAXG `$1.25k` CAGR / DD / Cal | PAXG `$10k` CAGR / DD / Cal | IS / OOS (`$10k`) | 2-Slot `GC+SI` CAGR / DD / Cal |",
        "|---|---|---|---|---|",
    ])
    for r in results["gold_exits"]:
        m1, m10, mgs = r["paxg_1250"], r["paxg_10k"], r["gcsi_1250"]
        md.append(f"| {r['name']} | `{m1['cagr_pct']:+.1f}%` / `{m1['max_dd_pct']:.1f}%` / `{m1['calmar']:.2f}` | `{m10['cagr_pct']:+.1f}%` / `{m10['max_dd_pct']:.1f}%` / `{m10['calmar']:.2f}` | `{r['p10_is_ret']:+.0f}%` / `{r['p10_oos_ret']:+.0f}%` | `{mgs['cagr_pct']:+.1f}%` / `{mgs['max_dd_pct']:.1f}%` / `{mgs['calmar']:.2f}` |")

    md.extend([
        "",
        "## 3. Cổ phiếu Mỹ 1D (104 mã Exness thật — `$771` LIVE & `$10k`)",
        "",
        "| Phương án | WR | PF | `$771` CAGR / DD / Cal / Sh | `$10k` CAGR / DD / Cal | IS `21–23` | OOS `24–26` |",
        "|---|---:|---:|---|---|---:|---:|",
    ])
    for r in results["us_exits"]:
        m7, m10 = r["us_771"], r["us_10k"]
        md.append(f"| {r['name']} | `{m7['wr_pct']:.1f}%` | `{m7['pf']:.2f}` | `{m7['cagr_pct']:+.1f}%` / `{m7['max_dd_pct']:.1f}%` / `{m7['calmar']:.2f}` / `{m7['sharpe']:.2f}` | `{m10['cagr_pct']:+.1f}%` / `{m10['max_dd_pct']:.1f}%` / `{m10['calmar']:.2f}` | `{r['is_ret']:+.0f}%` | `{r['oos_ret']:+.0f}%` |")

    with open(OUT_DIR / "exit_points_study.md", "w", encoding="utf-8") as f:
        f.write("\n".join(md))
    print("\nSaved permanent Round 1 exit study to backend/benchmarks/exit_points_study.{md,json}")


if __name__ == "__main__":
    main()
