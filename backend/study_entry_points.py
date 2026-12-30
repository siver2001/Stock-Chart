"""
Deep Quant Study: Entry-Point Optimization (Execution Price, Setups, Filters & Ranking)
=======================================================================================
Systematically tests BOTH LONG and SHORT entry points across 6 full years (2021-2026)
on the exact V3.1 Standard LIVE capital baseline ($1,250 Gold / $1,520.39 Crypto / $770.98 US):
  - ZERO lookahead: every limit/stop entry is evaluated strictly on bar t+1 (with conservative
    same-bar SL checks so limit fills NEVER overstate performance!).
  - Strict IS (2021-2023) vs OOS (2024-2026) validation + 2x Fees Stress + 0-Liquidation check.
  - Exness-realistic US universe (excludes the 15 ETFs unavailable on Exness MT5).

Saves permanent reproducible outputs:
  - backend/benchmarks/entry_points_study.md
  - backend/benchmarks/entry_points_study.json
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
from indicators import attach_all_indicators, compute_extra_indicator_signals  # noqa: E402


# ---------------------------------------------------------------------------
# Extra Causal Feature Enrichment (IBS, ADX, VolRatio, Donchian, ATR Ratio, Streak, RS, Breadth)
# ---------------------------------------------------------------------------
def _enrich_crypto(prepped: Dict[str, Dict[str, Any]], raw_symbols: Dict[str, pd.DataFrame]) -> Dict[int, float]:
    """Adds causal entry features to prepped Crypto universe and returns daily breadth (% > EMA50)."""
    btc = prepped["BTCUSDT"]
    btc_c = btc["c"]
    btc_ret20_map: Dict[int, float] = {}
    for i, t in enumerate(btc["ts"]):
        btc_ret20_map[int(t)] = float(btc_c[i] / btc_c[i - 20] - 1.0) if i >= 20 and btc_c[i - 20] > 0 else 0.0

    above_e50_cnt: Dict[int, int] = {}
    total_cnt: Dict[int, int] = {}

    for sym, d in prepped.items():
        raw_df = raw_symbols[sym].reset_index(drop=True)
        o, h, l, c = d["o"], d["h"], d["l"], d["c"]
        atr = d["atr"]
        n = len(c)
        rng = np.maximum(h - l, 1e-9)
        d["ibs"] = (c - l) / rng
        d["range_atr"] = (h - l) / np.maximum(atr, 1e-9)
        c_s = pd.Series(c)
        h_s = pd.Series(h)
        l_s = pd.Series(l)
        d["ema4"] = c_s.ewm(span=4, adjust=False).mean().to_numpy(dtype=float)
        d["hh20"] = h_s.shift(1).rolling(20, min_periods=10).max().bfill().to_numpy(dtype=float)
        d["ll20"] = l_s.shift(1).rolling(20, min_periods=10).min().bfill().to_numpy(dtype=float)
        atr50 = pd.Series(atr).rolling(50, min_periods=20).mean().bfill().to_numpy(dtype=float)
        d["atr_ratio"] = atr / np.maximum(atr50, 1e-9)
        vol = raw_df["volume"].astype(float).to_numpy(dtype=float) if "volume" in raw_df.columns else np.ones(n)
        vol_ma20 = pd.Series(vol).rolling(20, min_periods=10).mean().replace(0, np.nan).bfill().fillna(1.0).to_numpy(dtype=float)
        d["vol_ratio"] = vol / np.maximum(vol_ma20, 1e-9)
        # Causal Wilder ADX(14)
        df_adx = attach_all_indicators(raw_df.copy())
        d["adx"] = df_adx["adx"].fillna(20.0).to_numpy(dtype=float) if "adx" in df_adx.columns else np.full(n, 20.0)
        d["crsi"] = bs._calc_crsi_array(c)
        # RS20 vs BTC
        rs20 = np.zeros(n, dtype=float)
        for i, t in enumerate(d["ts"]):
            if i >= 20 and c[i - 20] > 0:
                r_sym = float(c[i] / c[i - 20] - 1.0)
                rs20[i] = r_sym - btc_ret20_map.get(int(t), 0.0)
            ti = int(t)
            if i >= 50:
                total_cnt[ti] = total_cnt.get(ti, 0) + 1
                if c[i] > d["ema50"][i]:
                    above_e50_cnt[ti] = above_e50_cnt.get(ti, 0) + 1
        d["rs20"] = rs20

    breadth = {t: (above_e50_cnt.get(t, 0) / max(1, cnt)) for t, cnt in total_cnt.items()}
    return breadth


def _enrich_gold(prepped: Dict[str, Dict[str, Any]], raw_4h_map: Dict[str, pd.DataFrame], raw_1d_map: Dict[str, pd.DataFrame]) -> None:
    """Adds causal entry features (c5_s, ema20, ema50, ker10, range_atr, d1_bull_e20) to Gold/Silver."""
    for sym, d in prepped.items():
        df4 = raw_4h_map[sym].reset_index(drop=True).copy()
        df4 = attach_all_indicators(df4)
        extra = compute_extra_indicator_signals(df4, ["BOLL", "SAR", "TSI"])
        g_boll_s = extra["BOLL"][1]
        g_sar_s = extra["SAR"][1]
        g_tsi_s = extra["TSI"][1]
        g_macd_s = ((df4["cm_macd"] < df4["cm_signal"]) & (df4["cm_hist"] <= df4["cm_hist"].shift(1))).fillna(False).to_numpy(dtype=bool)
        g_ww_s = (df4["ww_wave"].to_numpy(dtype=int) == -1)
        d["c5_s"] = g_boll_s.astype(int) + g_sar_s.astype(int) + g_tsi_s.astype(int) + g_macd_s.astype(int) + g_ww_s.astype(int)

        c = d["c"]
        h = d["h"]
        l = d["l"]
        atr = d["atr"]
        c_s = pd.Series(c)
        d["ema20"] = c_s.ewm(span=20, adjust=False).mean().to_numpy(dtype=float)
        d["ema50"] = c_s.ewm(span=50, adjust=False).mean().to_numpy(dtype=float)
        d["ker10"] = bs._calc_ker10_array(c, 10)
        d["range_atr"] = (h - l) / np.maximum(atr, 1e-9)

        # Causal prior closed 1D Close > 1D EMA20
        df1 = raw_1d_map[sym].reset_index(drop=True)
        hc = df1["close"].astype(float)
        he20 = hc.ewm(span=20, adjust=False).mean().to_numpy(dtype=float)
        hc_arr = hc.to_numpy(dtype=float)
        hts = df1["timestamp"].to_numpy(dtype=np.int64)
        d1_e20_bull = np.ones(len(c), dtype=bool)
        for i, ts_i in enumerate(d["ts"]):
            pw = int(np.searchsorted(hts, int(ts_i) - 86_400_000, side="right")) - 1
            if pw >= 0:
                d1_e20_bull[i] = bool(hc_arr[pw] > he20[pw])
        d["d1_e20_bull"] = d1_e20_bull


def _enrich_us(prepped: Dict[str, Dict[str, Any]], raw_symbols: Dict[str, pd.DataFrame]) -> None:
    """Adds causal entry features (ibs, streak, ema20, adx, rs126, atr_pct) to US Stocks universe."""
    for sym, d in prepped.items():
        c, h, l = d["c"], d["h"], d["l"]
        n = len(c)
        rng = np.maximum(h - l, 1e-9)
        d["ibs"] = (c - l) / rng
        d["atr_pct"] = d["atr"] / np.maximum(c, 1e-9)
        c_s = pd.Series(c)
        d["ema20"] = c_s.ewm(span=20, adjust=False).mean().to_numpy(dtype=float)
        # Consecutive down-day streak
        down_st = np.zeros(n, dtype=int)
        for i in range(1, n):
            down_st[i] = (down_st[i - 1] + 1) if c[i] < c[i - 1] else 0
        d["down_streak"] = down_st
        # 6-month (126d) momentum
        rs126 = np.zeros(n, dtype=float)
        for i in range(126, n):
            if c[i - 126] > 0:
                rs126[i] = float(c[i] / c[i - 126] - 1.0)
        d["rs126"] = rs126
        # ADX(14)
        raw_df = raw_symbols[sym].reset_index(drop=True)
        # Lightweight Wilder ADX without full indicator suite overhead
        tr = np.maximum(h - l, np.maximum(np.abs(h - np.roll(c, 1)), np.abs(l - np.roll(c, 1))))
        tr[0] = h[0] - l[0]
        up_m = np.diff(h, prepend=h[0])
        dn_m = -np.diff(l, prepend=l[0])
        pdm = np.where((up_m > dn_m) & (up_m > 0), up_m, 0.0)
        mdm = np.where((dn_m > up_m) & (dn_m > 0), dn_m, 0.0)
        p = 14.0
        atr_w = pd.Series(tr).ewm(alpha=1.0 / p, adjust=False).mean().to_numpy(dtype=float)
        pdi = 100.0 * pd.Series(pdm).ewm(alpha=1.0 / p, adjust=False).mean().to_numpy(dtype=float) / np.maximum(atr_w, 1e-9)
        mdi = 100.0 * pd.Series(mdm).ewm(alpha=1.0 / p, adjust=False).mean().to_numpy(dtype=float) / np.maximum(atr_w, 1e-9)
        dx = 100.0 * np.abs(pdi - mdi) / np.maximum(pdi + mdi, 1e-9)
        d["adx"] = pd.Series(dx).ewm(alpha=1.0 / p, adjust=False).mean().fillna(20.0).to_numpy(dtype=float)


# ---------------------------------------------------------------------------
# 1. Generalized Crypto 1D Entry-Point Simulator (V3.1 Base: R3.0/2.5 x2/1.5 SL2.5/2.0 Cap10%)
# ---------------------------------------------------------------------------
def sim_crypto_entry(
    prepped: Dict[str, Dict[str, Any]],
    btc_reg: Dict[int, Dict[str, Any]],
    btc_vol10: Dict[int, float],
    breadth: Dict[int, float],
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

    # V3.1 Standard Sizing Defaults (0 Liquidations)
    long_risk = float(cfg.get("long_risk", 3.0))
    short_risk = float(cfg.get("short_risk", 2.5))
    lev_major = float(cfg.get("lev_major", 2.0))
    lev_alt = float(cfg.get("lev_alt", 1.5))
    max_slots = int(cfg.get("max_slots", 5))
    max_short_slots = int(cfg.get("max_short_slots", 3))
    max_port_risk_pct = float(cfg.get("max_port_risk_pct", 10.0))
    sl_mult_l = float(cfg.get("sl_mult_l", 2.5))
    sl_mult_s = float(cfg.get("sl_mult_s", 2.0))
    fund_cap_3d = float(cfg.get("fund_cap_3d", 0.0003))

    # Entry Execution Levers (strictly causal next-bar t+1 when enabled!)
    exec_mode = str(cfg.get("exec_mode", "CLOSE"))  # CLOSE | NEXT_OPEN | LIMIT | STOP_CONFIRM
    limit_atr = float(cfg.get("limit_atr", 0.0))    # e.g. 0.35 / 0.50 / 0.75
    limit_scope = str(cfg.get("limit_scope", "ALL"))  # ALL | MR_ONLY | TR_ONLY | SHORT_ONLY | LONG_ONLY
    limit_ttl = int(cfg.get("limit_ttl", 1))

    # Setup Levers
    add_bull_ema20_rej = bool(cfg.get("add_bull_ema20_rej", False))
    add_bull_ema20_wick = bool(cfg.get("add_bull_ema20_wick", False))
    add_donch20_vcp = bool(cfg.get("add_donch20_vcp", False))
    bear_ema20_wick = bool(cfg.get("bear_ema20_wick", False))
    add_bear_mr = bool(cfg.get("add_bear_mr", False))
    add_bear_donch20 = bool(cfg.get("add_bear_donch20", False))
    mr_ibs_max = float(cfg.get("mr_ibs_max", 1.0))
    mr_all_coins = bool(cfg.get("mr_all_coins", False))
    mr_rsi_th = float(cfg.get("mr_rsi_th", 12.0))

    # Filter & Ranking Levers
    min_ibs_l = float(cfg.get("min_ibs_l", 0.0))
    max_ibs_s = float(cfg.get("max_ibs_s", 1.0))
    min_vol_ratio = float(cfg.get("min_vol_ratio", 0.0))
    min_adx = float(cfg.get("min_adx", 0.0))
    max_bar_range_atr = float(cfg.get("max_bar_range_atr", 0.0))
    max_long_ext = float(cfg.get("max_long_ext", 3.5))
    max_short_ext = float(cfg.get("max_short_ext", 0.0))
    require_rs_btc = bool(cfg.get("require_rs_btc", False))
    use_breadth_gate = bool(cfg.get("use_breadth_gate", False))
    ker_min = float(cfg.get("ker_min", 0.25))
    rank_mode = str(cfg.get("rank_mode", "LOW_ATR"))  # LOW_ATR | RS_LOWATR | MOM_ATR | SQUEEZE | NEAR_E20

    all_ts = sorted({int(t) for t in prepped["BTCUSDT"]["ts"] if sy <= bs._year_of(int(t)) <= ey})
    eq = float(cap)
    open_pos: Dict[str, Dict[str, Any]] = {}
    pending_orders: Dict[str, Dict[str, Any]] = {}  # For strictly causal bar t+1 fills!
    cd_until: Dict[str, int] = {}
    trades: List[Dict[str, Any]] = []
    deq: Dict[str, float] = {}
    liqs = 0
    signals_generated = 0
    orders_filled = 0

    def _try_open_position(sym: str, side: str, kind: str, ep: float, sl_dist: float, eff_r: float, t_open: int, open_fee_rate: float) -> bool:
        nonlocal orders_filled
        if sym in open_pos or len(open_pos) >= max_slots:
            return False
        if kind == "MR" and sum(1 for op in open_pos.values() if op["kind"] == "MR") >= 2:
            return False
        if side == "SHORT" and sum(1 for op in open_pos.values() if op["side"] == "SHORT") >= max_short_slots:
            return False
        if max_port_risk_pct > 0:
            cur_open_r = sum(
                max(0.0, ((op["entry"] - op["sl"]) if op["side"] == "LONG" else (op["sl"] - op["entry"])) * op["qty"])
                for op in open_pos.values() if op["side"] == side
            ) / max(eq, 1e-9) * 100.0
            if cur_open_r + eff_r > max_port_risk_pct:
                return False
        sl = (ep - sl_dist) if side == "LONG" else (ep + sl_dist)
        if ep <= 0 or sl <= 0 or sl_dist <= 0 or eq < 10.0:
            return False
        lev = lev_major if sym in ("BTCUSDT", "ETHUSDT") else lev_alt
        ex_not = sum(abs(op["qty"] * op["last"]) for op in open_pos.values())
        avail_m = max(0.0, eq - sum(abs(op["qty"] * op["last"]) / op["lev"] for op in open_pos.values()))
        qty, notl, mrg, _ = bot_engine.compute_risk_sized_order(eq, ep, sl, eff_r, lev, max_slots, ex_not)
        min_not = 100.0 if sym in ("BTCUSDT", "ETHUSDT") else 20.0
        if notl < min_not:
            rq = min_not / ep
            if (sl_dist * rq / max(eq, 1e-9)) * 100.0 <= min(eff_r * 1.35, 6.5) and (min_not / lev) <= avail_m * 0.92:
                qty, notl, mrg = rq, min_not, min_not / lev
            else:
                return False
        if mrg > avail_m * 0.92:
            mrg = avail_m * 0.90
            notl = mrg * lev
            qty = notl / ep
            if notl < min_not:
                return False
        open_pos[sym] = {
            "sym": sym, "side": side, "kind": kind, "lev": lev, "entry": ep, "ie": ep, "qty": qty, "iq": qty,
            "sl": sl, "sd": sl_dist, "be": False, "pyr": False,
            "best": ep, "fee": notl * open_fee_rate, "funding": 0.0, "open_ts": t_open, "last": ep,
        }
        orders_filled += 1
        return True

    for t in all_ts:
        closed_syms = set()
        opened_from_pending = set()

        # 0. Process pending next-bar orders (STRICTLY CAUSAL on bar t, placed at close of t-1!)
        if pending_orders:
            pend_list = sorted(pending_orders.values(), key=lambda x: x["score"], reverse=True)
            opened_pend = 0
            next_pending: Dict[str, Dict[str, Any]] = {}
            for po in pend_list:
                sym = po["sym"]
                d = prepped[sym]
                idx = d["ts_map"].get(t)
                if idx is None or sym in open_pos:
                    continue
                bo, bh, bl, bc = d["o"][idx], d["h"][idx], d["l"][idx], d["c"][idx]
                side, kind = po["side"], po["kind"]
                fill_px = None
                used_fee = fee_open
                if po["order_kind"] == "NEXT_OPEN":
                    fill_px = bo
                    used_fee = fee_open
                elif po["order_kind"] == "LIMIT":
                    lpx = po["target_px"]
                    if side == "LONG" and bl <= lpx:
                        fill_px = min(bo, lpx)
                        used_fee = fee_maker
                    elif side == "SHORT" and bh >= lpx:
                        fill_px = max(bo, lpx)
                        used_fee = fee_maker
                elif po["order_kind"] == "STOP_CONFIRM":
                    spx = po["target_px"]
                    if side == "LONG" and bh >= spx:
                        fill_px = max(bo, spx)
                        used_fee = fee_close
                    elif side == "SHORT" and bl <= spx:
                        fill_px = min(bo, spx)
                        used_fee = fee_close

                if fill_px is not None and fill_px > 0:
                    if opened_pend < 2 and _try_open_position(sym, side, kind, fill_px, po["sl_dist"], po["eff_r"], t, used_fee):
                        opened_pend += 1
                        opened_from_pending.add(sym)
                        # Conservative SAME-BAR SL check immediately on fill bar!
                        p_new = open_pos[sym]
                        if (side == "LONG" and bl <= p_new["sl"]) or (side == "SHORT" and bh >= p_new["sl"]):
                            ex_sl = p_new["sl"]
                            gross = ((ex_sl - p_new["entry"]) * p_new["qty"]) if side == "LONG" else ((p_new["entry"] - ex_sl) * p_new["qty"])
                            net = gross - p_new["fee"] - abs(p_new["qty"] * ex_sl) * fee_close
                            eq = max(10.0, eq + net)
                            trades.append({"sym": sym, "side": side, "kind": kind, "close_year": bs._year_of(t), "pnl_usd": net, "reason": "SAME_BAR_SL"})
                            if net < 0:
                                cd_until[sym] = t + 2 * day_ms
                            del open_pos[sym]
                            closed_syms.add(sym)
                        else:
                            p_new["last"] = bc
                else:
                    if po["ttl"] > 1:
                        po2 = dict(po)
                        po2["ttl"] -= 1
                        next_pending[sym] = po2
            pending_orders = next_pending

        # 1. Manage open positions (skip positions that just opened on this bar via pending)
        for sym in list(open_pos.keys()):
            if sym in opened_from_pending:
                continue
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

            liq_dist = 0.95 / max(1.0, p["lev"])
            liq_px = p["entry"] * (1.0 - liq_dist) if side == "LONG" else p["entry"] * (1.0 + liq_dist)
            is_liq = (side == "LONG" and bl <= liq_px and p["sl"] <= liq_px) or (side == "SHORT" and bh >= liq_px and p["sl"] >= liq_px)

            ex = None
            rsn = None
            if is_liq:
                ex = liq_px; rsn = "LIQUIDATION"; liqs += 1
            elif side == "LONG" and bl <= p["sl"]:
                ex = min(bo, p["sl"]); rsn = "HARD_SL"
            elif side == "SHORT" and bh >= p["sl"]:
                ex = max(bo, p["sl"]); rsn = "HARD_SL"
            elif side == "LONG" and kind == "MR":
                if (idx > 0 and bc > d["c"][idx - 1]) or d["rsi2"][idx] > 75.0 or days_h >= 10.0:
                    ex = bc; rsn = "MR_LONG_EXIT"
            elif side == "SHORT" and kind == "MR":
                if bc < d["ema4"][idx] or d["rsi2"][idx] < 25.0 or days_h >= 5.0:
                    ex = bc; rsn = "MR_SHORT_EXIT"
            elif side == "LONG" and kind == "TR":
                if d["st"][idx] == -1:
                    ex = bc; rsn = "ST_FLIP"
                elif bc < d["ema50"][idx] and bc > p["entry"] and p["sd"] > 0 and ((bc - p["entry"]) / p["sd"]) >= 0.3:
                    ex = bc; rsn = "PP_EMA50"
            elif side == "SHORT" and kind == "TR":
                if d["st"][idx] == 1:
                    ex = bc; rsn = "ST_FLIP"
                elif bc > d["ema50"][idx] and bc < p["entry"] and p["sd"] > 0 and ((p["entry"] - bc) / p["sd"]) >= 0.3:
                    ex = bc; rsn = "PP_EMA50"

            if ex is not None:
                gross = ((ex - p["entry"]) * p["qty"]) if side == "LONG" else ((p["entry"] - ex) * p["qty"])
                net = gross - p["fee"] - abs(p["qty"] * ex) * fee_close - p["funding"]
                margin_pos = abs(p["entry"] * p["qty"]) / max(1.0, p["lev"])
                if net < -margin_pos:
                    net = -margin_pos
                eq = max(10.0, eq + net)
                trades.append({"sym": sym, "side": side, "kind": kind, "close_year": bs._year_of(t), "pnl_usd": net, "reason": rsn})
                if rsn in ("HARD_SL", "LIQUIDATION") and net < 0:
                    cd_until[sym] = t + 2 * day_ms
                del open_pos[sym]
                closed_syms.add(sym)
                continue

            if kind == "TR":
                if not p["be"]:
                    if side == "LONG" and bh >= p["ie"] + 1.5 * p["sd"]:
                        p["sl"] = max(p["sl"], min(p["ie"] + 0.12 * p["sd"], bc * 0.998))
                        p["be"] = True
                    elif side == "SHORT" and bl <= p["ie"] - 1.5 * p["sd"]:
                        p["sl"] = min(p["sl"], max(p["ie"] - 0.12 * p["sd"], bc * 1.002))
                        p["be"] = True
                if p["be"] and not p["pyr"]:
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
                    csl = min(p["best"] - 4.0 * atr_v, bc * 0.998)
                    if csl > p["sl"]:
                        p["sl"] = csl
                else:
                    p["best"] = min(p["best"], bl, bc)
                    csl = max(p["best"] + 3.5 * atr_v, bc * 1.002)
                    if csl < p["sl"]:
                        p["sl"] = csl
            p["last"] = bc

        # 2. Scan NEW entry candidates on closed bar t
        breg = btc_reg.get(t, {"is_bull": True, "st_dir": 1, "ann_vol": 0.50})
        btc_bull = bool(breg["is_bull"])
        btc_bear = (not btc_bull) and (int(breg["st_dir"]) == -1)
        eff_vol = max(breg["ann_vol"], btc_vol10.get(t, 0.50))
        vol_mult = max(0.45, 0.55 / eff_vol) if eff_vol > 0.55 else 1.0
        br_v = breadth.get(t, 0.50)

        cands = []
        for sym, d in prepped.items():
            if sym in open_pos or sym in closed_syms:
                continue
            idx = d["ts_map"].get(t)
            if idx is None or idx < 150 or cd_until.get(sym, 0) > t:
                continue
            bo, bh, bl, bc = d["o"][idx], d["h"][idx], d["l"][idx], d["c"][idx]
            atr_v = d["atr"][idx]
            e20, e50, e140 = d["ema20"][idx], d["ema50"][idx], d["ema140"][idx]
            st_now, st_prev = int(d["st"][idx]), int(d["st"][idx - 1])
            ker_ok = bool(d["ker10"][idx] >= ker_min)
            ibs_v = float(d["ibs"][idx])
            vr_v = float(d["vol_ratio"][idx])
            adx_v = float(d["adx"][idx])
            ra_v = float(d["range_atr"][idx])
            rs_v = float(d["rs20"][idx])
            fv = float(d["f_3d"][idx]) if "f_3d" in d else 0.0001
            wk_bull = bool(bc > e140)
            btc_ok = True if sym in ("BTCUSDT", "ETHUSDT") else btc_bull
            ext_l = (bc - e50) / max(atr_v, 1e-9)
            ext_s = (e50 - bc) / max(atr_v, 1e-9)

            # Candidate ranking score
            low_atr_pts = max(0.0, min(50.0, 50.0 - (atr_v / max(bc, 1e-9)) * 500.0))
            def _score(base: float, side_s: str) -> float:
                if rank_mode == "RS_LOWATR":
                    rs_bonus = max(-20.0, min(30.0, (rs_v if side_s == "LONG" else -rs_v) * 100.0))
                    return base + low_atr_pts * 0.6 + rs_bonus
                if rank_mode == "MOM_ATR":
                    mom = ((bc / max(d["c"][idx - 20], 1e-9)) - 1.0) / max(atr_v / max(bc, 1e-9), 0.01)
                    return base + (mom if side_s == "LONG" else -mom) * 5.0
                if rank_mode == "SQUEEZE":
                    return base + max(0.0, 50.0 - float(d["atr_ratio"][idx]) * 30.0)
                if rank_mode == "NEAR_E20":
                    dist_e20 = abs(bc - e20) / max(atr_v, 1e-9)
                    return base + max(0.0, 50.0 - dist_e20 * 15.0)
                return base + low_atr_pts

            # Common TR quality filters
            tr_long_qual = (
                (min_ibs_l <= 0.0 or ibs_v >= min_ibs_l)
                and (min_vol_ratio <= 0.0 or vr_v >= min_vol_ratio)
                and (min_adx <= 0.0 or adx_v >= min_adx)
                and (max_bar_range_atr <= 0.0 or ra_v <= max_bar_range_atr)
                and (not require_rs_btc or sym in ("BTCUSDT", "ETHUSDT") or rs_v > 0.0)
                and (not use_breadth_gate or br_v >= 0.30)
            )
            tr_short_qual = (
                (max_ibs_s >= 1.0 or ibs_v <= max_ibs_s)
                and (min_vol_ratio <= 0.0 or vr_v >= min_vol_ratio)
                and (min_adx <= 0.0 or adx_v >= min_adx)
                and (max_bar_range_atr <= 0.0 or ra_v <= max_bar_range_atr)
                and (max_short_ext <= 0.0 or ext_s <= max_short_ext)
                and (not require_rs_btc or rs_v < 0.0)
                and (not use_breadth_gate or br_v <= 0.45)
            )

            # LONG TR Setups
            long_tr_hit = False
            long_tr_base = 100.0
            if ker_ok and bc > e50 and wk_bull and btc_ok and ext_l <= max_long_ext and tr_long_qual:
                if st_now == 1 and st_prev == -1:
                    long_tr_hit = True; long_tr_base = 105.0
                elif add_bull_ema20_rej and st_now == 1 and e50 > e140 and bl <= e20 and bc > e20 and d["c"][idx - 1] <= d["ema20"][idx - 1]:
                    long_tr_hit = True; long_tr_base = 102.0
                elif add_bull_ema20_wick and st_now == 1 and e50 > e140 and bl <= e20 and bc > e20 and bc > bo and ibs_v >= 0.55:
                    long_tr_hit = True; long_tr_base = 101.0
                elif add_donch20_vcp and st_now == 1 and bc > d["hh20"][idx] and float(d["atr_ratio"][idx]) < 1.0 and vr_v >= 1.2:
                    long_tr_hit = True; long_tr_base = 103.0

            if long_tr_hit:
                if fund_cap_3d > 0 and fv > fund_cap_3d:
                    continue
                cands.append((_score(long_tr_base, "LONG"), sym, "LONG", "TR", bc, sl_mult_l * atr_v, atr_v, bh, bl, long_risk * vol_mult))
                continue

            # LONG MR Setup
            mr_eligible = mr_all_coins or (sym in bluechips)
            if mr_eligible and bc > e50 and wk_bull and btc_ok and d["rsi2"][idx] < mr_rsi_th and ibs_v <= mr_ibs_max:
                if (not mr_all_coins) or (d["crsi"][idx] < 15.0):
                    if fund_cap_3d > 0 and fv > fund_cap_3d:
                        continue
                    cands.append((min(99.9, 50.0 + low_atr_pts * 0.5 + (mr_rsi_th - d["rsi2"][idx])), sym, "LONG", "MR", bc, 2.5 * atr_v, atr_v, bh, bl, long_risk * vol_mult))
                    continue

            # SHORT Setups
            if btc_bear and bc < e50 and e50 < e140:
                if fund_cap_3d > 0 and fv < -fund_cap_3d:
                    continue
                short_tr_hit = False
                short_base = 102.0
                if ker_ok and tr_short_qual:
                    if st_now == -1 and st_prev == 1:
                        short_tr_hit = True; short_base = 105.0
                    elif (not bear_ema20_wick) and st_now == -1 and bh >= e20 and bc < e20 and d["c"][idx - 1] >= d["ema20"][idx - 1]:
                        short_tr_hit = True; short_base = 102.0
                    elif bear_ema20_wick and st_now == -1 and bh >= e20 and bc < e20 and bc < bo and ibs_v <= 0.45:
                        short_tr_hit = True; short_base = 102.0
                    elif add_bear_donch20 and st_now == -1 and bc < d["ll20"][idx] and vr_v >= 1.2:
                        short_tr_hit = True; short_base = 101.0
                if short_tr_hit:
                    cands.append((_score(short_base, "SHORT"), sym, "SHORT", "TR", bc, sl_mult_s * atr_v, atr_v, bh, bl, short_risk * vol_mult))
                elif add_bear_mr and d["rsi2"][idx] > 88.0 and ibs_v >= 0.70:
                    cands.append((95.0 + min(4.9, d["rsi2"][idx] - 88.0), sym, "SHORT", "MR", bc, 2.5 * atr_v, atr_v, bh, bl, short_risk * vol_mult))

        cands.sort(key=lambda x: x[0], reverse=True)
        opened_today = 0
        for score, sym, side, kind, bc, sl_dist, atr_v, bh, bl, eff_r in cands:
            signals_generated += 1
            use_lim = (
                exec_mode == "LIMIT"
                and limit_atr > 0.0
                and (
                    limit_scope == "ALL"
                    or (limit_scope == "MR_ONLY" and kind == "MR")
                    or (limit_scope == "TR_ONLY" and kind == "TR")
                    or (limit_scope == "SHORT_ONLY" and side == "SHORT")
                    or (limit_scope == "LONG_ONLY" and side == "LONG")
                )
            )
            if use_lim:
                tgt = (bc - limit_atr * atr_v) if side == "LONG" else (bc + limit_atr * atr_v)
                pending_orders[sym] = {
                    "score": score, "sym": sym, "side": side, "kind": kind,
                    "order_kind": "LIMIT", "target_px": tgt, "sl_dist": sl_dist, "eff_r": eff_r, "ttl": limit_ttl,
                }
            elif exec_mode == "NEXT_OPEN":
                pending_orders[sym] = {
                    "score": score, "sym": sym, "side": side, "kind": kind,
                    "order_kind": "NEXT_OPEN", "target_px": bc, "sl_dist": sl_dist, "eff_r": eff_r, "ttl": 1,
                }
            elif exec_mode == "STOP_CONFIRM":
                tgt = bh if side == "LONG" else bl
                pending_orders[sym] = {
                    "score": score, "sym": sym, "side": side, "kind": kind,
                    "order_kind": "STOP_CONFIRM", "target_px": tgt, "sl_dist": sl_dist, "eff_r": eff_r, "ttl": 1,
                }
            else:
                if opened_today >= 2:
                    break
                if _try_open_position(sym, side, kind, bc, sl_dist, eff_r, t, fee_open):
                    opened_today += 1

        upnl = sum((((op["last"] - op["entry"]) if op["side"] == "LONG" else (op["entry"] - op["last"])) * op["qty"] - op["fee"] - op["funding"]) for op in open_pos.values())
        deq[bs._date_str(t)] = max(10.0, eq + upnl)

    diag = {
        "liqs": liqs,
        "signals": signals_generated,
        "filled": orders_filled,
        "fill_rate_pct": round((orders_filled / max(1, signals_generated)) * 100.0, 1),
    }
    return deq, trades, diag


# ---------------------------------------------------------------------------
# 2. Generalized Gold & Silver 4h+1D Entry-Point Simulator (V3.1 Base: R2.5% x8)
# ---------------------------------------------------------------------------
def sim_gold_entry(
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
    pending_orders: Dict[str, Dict[str, Any]] = {}
    cd_until: Dict[str, int] = {}
    trades: List[Dict[str, Any]] = []
    deq: Dict[str, float] = {}

    base_risk = float(cfg.get("risk_pct", 2.5))
    max_lev = float(cfg.get("max_lev", 8.0))
    hawk_scale = float(cfg.get("hawk_scale", 0.60))

    # Entry levers
    exec_mode = str(cfg.get("exec_mode", "CLOSE"))  # CLOSE | LIMIT | STOP_CONFIRM
    limit_atr = float(cfg.get("limit_atr", 0.0))
    limit_scope = str(cfg.get("limit_scope", "ALL"))  # ALL | TR_ONLY | MR_ONLY
    chop_max = float(cfg.get("chop_max", 58.0))
    max_range_atr = float(cfg.get("max_range_atr", 0.0))
    max_ext_e20_atr = float(cfg.get("max_ext_e20_atr", 0.0))
    min_ibs_tr = float(cfg.get("min_ibs_tr", 0.0))
    min_adx_tr = float(cfg.get("min_adx_tr", 0.0))
    min_ker_tr = float(cfg.get("min_ker_tr", 0.0))
    req_d1_e20 = bool(cfg.get("req_d1_e20", False))
    add_e20_pb_long = bool(cfg.get("add_e20_pb_long", False))
    add_bear_tr = bool(cfg.get("add_bear_tr", False))
    bear_mr_rsi = float(cfg.get("bear_mr_rsi", 88.0))
    bear_mr_crsi = float(cfg.get("bear_mr_crsi", 0.0))
    bull_mr_e50 = bool(cfg.get("bull_mr_e50", False))
    bear_mr_e50 = bool(cfg.get("bear_mr_e50", False))

    def _try_open_gold(sym: str, side: str, kind: str, ep: float, sl_dist: float, eff_r: float, lm: float, t_open: int) -> bool:
        if sym in open_pos or len(open_pos) >= 2:
            return False
        sl = (ep - sl_dist) if side == "LONG" else (ep + sl_dist)
        if ep <= 0 or sl <= 0 or sl_dist <= 0:
            return False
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
                return False
        if qty <= 0:
            return False
        open_pos[sym] = {
            "sym": sym, "side": side, "kind": kind, "entry": ep, "ie": ep, "qty": qty, "iq": qty,
            "sl": sl, "sd": sl_dist, "be": False, "pyr": False,
            "best": ep, "fee": notl * fee_side, "open_ts": t_open, "last": ep,
        }
        return True

    for t in all_ts:
        closed_syms = set()
        opened_from_pend = set()

        # 0. Strictly causal bar t+1 fills for LIMIT / STOP_CONFIRM
        if pending_orders:
            for po in sorted(pending_orders.values(), key=lambda x: x["score"], reverse=True):
                sym = po["sym"]
                d = prepped[sym]
                idx = d["ts_map"].get(t)
                if idx is None or sym in open_pos:
                    continue
                bo, bh, bl, bc = d["o"][idx], d["h"][idx], d["l"][idx], d["c"][idx]
                side, kind = po["side"], po["kind"]
                fill_px = None
                if po["order_kind"] == "LIMIT":
                    lpx = po["target_px"]
                    if side == "LONG" and bl <= lpx:
                        fill_px = min(bo, lpx)
                    elif side == "SHORT" and bh >= lpx:
                        fill_px = max(bo, lpx)
                elif po["order_kind"] == "STOP_CONFIRM":
                    spx = po["target_px"]
                    if side == "LONG" and bh >= spx:
                        fill_px = max(bo, spx)
                    elif side == "SHORT" and bl <= spx:
                        fill_px = min(bo, spx)
                if fill_px is not None and _try_open_gold(sym, side, kind, fill_px, po["sl_dist"], po["eff_r"], po["lm"], t):
                    opened_from_pend.add(sym)
                    p_new = open_pos[sym]
                    if (side == "LONG" and bl <= p_new["sl"]) or (side == "SHORT" and bh >= p_new["sl"]):
                        ex_sl = p_new["sl"]
                        gross = ((ex_sl - p_new["entry"]) * p_new["qty"]) if side == "LONG" else ((p_new["entry"] - ex_sl) * p_new["qty"])
                        net = gross - p_new["fee"] - abs(p_new["qty"] * ex_sl) * fee_side
                        eq = max(10.0, eq + net)
                        trades.append({"sym": sym, "side": side, "kind": kind, "close_year": bs._year_of(t), "pnl_usd": net, "reason": "SAME_BAR_SL"})
                        if net < 0:
                            cd_until[sym] = t + 2 * bar_ms
                        del open_pos[sym]
                        closed_syms.add(sym)
                    else:
                        p_new["last"] = bc
            pending_orders = {}

        # 1. Manage open positions
        for sym in list(open_pos.keys()):
            if sym in opened_from_pend:
                continue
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

            if side == "LONG" and bl <= p["sl"]:
                ex = min(bo, p["sl"]); rsn = "HARD_SL"
            elif side == "SHORT" and bh >= p["sl"]:
                ex = max(bo, p["sl"]); rsn = "HARD_SL"
            elif side == "LONG" and kind == "TR" and d["htf_bear"][idx]:
                ex = bc; rsn = "1D_BEAR"
            elif side == "SHORT" and kind == "TR" and d["htf_bull"][idx]:
                ex = bc; rsn = "1D_BULL"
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
                if (p["best"] - p["ie"]) >= 4.0 * p["sd"]:
                    csl = min(p["best"] - 5.0 * atr_v, bc * 0.998)
                    if csl > p["sl"]:
                        p["sl"] = csl
            elif kind == "TR" and side == "SHORT":
                p["best"] = min(p["best"], bl, bc)
                if not p["be"] and bl <= p["ie"] - 1.5 * p["sd"]:
                    p["sl"] = min(p["sl"], p["ie"] - 0.15 * p["sd"])
                    p["be"] = True
                if (p["ie"] - p["best"]) >= 2.5 * p["sd"]:
                    csl = max(p["best"] + 3.5 * atr_v, bc * 1.002)
                    if csl < p["sl"]:
                        p["sl"] = csl
            p["last"] = bc

        # 2. Scan NEW entry candidates
        cands = []
        for sym, d in prepped.items():
            if sym in open_pos or sym in closed_syms:
                continue
            idx = d["ts_map"].get(t)
            if idx is None or idx < 65 or cd_until.get(sym, 0) > t:
                continue
            bo, bh, bl, bc = d["o"][idx], d["h"][idx], d["l"][idx], d["c"][idx]
            atr_v = d["atr"][idx]
            c5_now, c5_prev = int(d["c5_b"][idx]), int(d["c5_b"][idx - 1])
            c5s_now, c5s_prev = int(d["c5_s"][idx]), int(d["c5_s"][idx - 1])
            lm = hawk_scale if (hawk_scale < 0.999 and d.get("hawkish") is not None and d["hawkish"][idx]) else 1.0
            tr_qual = (
                d["chop14"][idx] < chop_max
                and (max_range_atr <= 0.0 or d["range_atr"][idx] <= max_range_atr)
                and (max_ext_e20_atr <= 0.0 or ((bc - d["ema20"][idx]) / max(atr_v, 1e-9)) <= max_ext_e20_atr)
                and (min_ibs_tr <= 0.0 or d["ibs"][idx] >= min_ibs_tr)
                and (min_adx_tr <= 0.0 or d["adx"][idx] >= min_adx_tr)
                and (min_ker_tr <= 0.0 or d["ker10"][idx] >= min_ker_tr)
                and ((not req_d1_e20) or bool(d["d1_e20_bull"][idx]))
            )
            if d["htf_bull"][idx] and d["wk_bull"][idx] and c5_now >= 4 and c5_prev < 4 and tr_qual:
                cands.append((100.0 + float(d["adx"][idx]), sym, "LONG", "TR", bc, 2.0 * atr_v, atr_v, bh, bl, base_risk, lm))
            elif add_e20_pb_long and d["htf_bull"][idx] and d["wk_bull"][idx] and d["chop14"][idx] < 55.0 and bc > d["ema50"][idx] and bl <= d["ema20"][idx] and bc > d["ema20"][idx] and bc > bo and d["ibs"][idx] >= 0.55:
                cands.append((95.0 + float(d["adx"][idx]) * 0.5, sym, "LONG", "TR", bc, 2.0 * atr_v, atr_v, bh, bl, base_risk, lm))
            elif d["htf_bull"][idx] and d["wk_bull"][idx] and d["rsi2"][idx] < 15.0 and d["crsi"][idx] < 22.0 and d["ibs"][idx] <= 0.30 and ((not bull_mr_e50) or bc > d["ema50"][idx]):
                cands.append((80.0 + (15.0 - d["rsi2"][idx]), sym, "LONG", "MR", bc, 2.5 * atr_v, atr_v, bh, bl, base_risk, lm))
            elif add_bear_tr and d["htf_bear"][idx] and d["wk_bear"][idx] and c5s_now >= 4 and c5s_prev < 4 and d["chop14"][idx] < 55.0:
                cands.append((92.0 + float(d["adx"][idx]) * 0.5, sym, "SHORT", "TR", bc, 2.0 * atr_v, atr_v, bh, bl, base_risk * 0.8, 1.0))
            elif d["htf_bear"][idx] and d["wk_bear"][idx] and d["rsi2"][idx] > bear_mr_rsi and d["ibs"][idx] >= 0.70 and (bear_mr_crsi <= 0.0 or d["crsi"][idx] >= bear_mr_crsi) and ((not bear_mr_e50) or bc < d["ema50"][idx]):
                cands.append((float(d["rsi2"][idx]), sym, "SHORT", "MR", bc, 2.5 * atr_v, atr_v, bh, bl, base_risk, 1.0))

        cands.sort(key=lambda x: x[0], reverse=True)
        for score, sym, side, kind, bc, sl_dist, atr_v, bh, bl, eff_r, lm in cands:
            use_lim = (
                exec_mode == "LIMIT"
                and limit_atr > 0.0
                and (limit_scope == "ALL" or (limit_scope == "TR_ONLY" and kind == "TR") or (limit_scope == "MR_ONLY" and kind == "MR"))
            )
            if use_lim:
                tgt = (bc - limit_atr * atr_v) if side == "LONG" else (bc + limit_atr * atr_v)
                pending_orders[sym] = {"score": score, "sym": sym, "side": side, "kind": kind, "order_kind": "LIMIT", "target_px": tgt, "sl_dist": sl_dist, "eff_r": eff_r, "lm": lm}
            elif exec_mode == "STOP_CONFIRM" and kind == "TR":
                tgt = bh if side == "LONG" else bl
                pending_orders[sym] = {"score": score, "sym": sym, "side": side, "kind": kind, "order_kind": "STOP_CONFIRM", "target_px": tgt, "sl_dist": sl_dist, "eff_r": eff_r, "lm": lm}
            else:
                _try_open_gold(sym, side, kind, bc, sl_dist, eff_r, lm, t)

        upnl = sum((((op["last"] - op["entry"]) if op["side"] == "LONG" else (op["entry"] - op["last"])) * op["qty"] - op["fee"]) for op in open_pos.values())
        deq[bs._date_str(t)] = max(10.0, eq + upnl)
    return deq, trades, {}


# ---------------------------------------------------------------------------
# 3. Generalized US Stocks 1D Entry-Point Simulator (Exness 104 Real Stocks! V3.1 Base: R3.0% x2)
# ---------------------------------------------------------------------------
def sim_us_entry(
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
    long_risk = float(cfg.get("long_risk", 3.0))
    short_risk = float(cfg.get("short_risk", 2.0))
    max_lev = float(cfg.get("max_lev", 2.0))

    # Execution Levers
    entry_mode = str(cfg.get("entry_mode", "NEXT_OPEN"))  # NEXT_OPEN | LIMIT_CLOSE_PCT | LIMIT_CLOSE_ATR | LIMIT_OPEN_ATR
    limit_param = float(cfg.get("limit_param", 0.0))      # pct (e.g. 0.01, 0.02) or ATR mult (e.g. 0.3, 0.5)
    limit_ttl = int(cfg.get("limit_ttl", 1))
    gap_up_cap = float(cfg.get("gap_up_cap", 0.01))
    gap_down_cap = float(cfg.get("gap_down_cap", 0.05))

    # Signal & Filter Levers
    rsi2_th = float(cfg.get("rsi2_th", 20.0))
    crsi_th = float(cfg.get("crsi_th", 18.0))
    max_ibs_l = float(cfg.get("max_ibs_l", 1.0))
    min_streak = int(cfg.get("min_streak", 0))
    min_adx = float(cfg.get("min_adx", 0.0))
    max_atr_pct = float(cfg.get("max_atr_pct", 0.0))
    rank_mode = str(cfg.get("rank_mode", "NEAR_52W"))  # NEAR_52W | DEEP_CRSI | LOW_IBS | RS126 | COMBO_52W_CRSI

    # Individual Stock Bear SHORT (works on Exness with ZERO ETFs!)
    add_stock_bear_mr = bool(cfg.get("add_stock_bear_mr", False))
    stock_bear_mr_lim_atr = float(cfg.get("stock_bear_mr_lim_atr", 0.0))
    add_stock_bear_tr = bool(cfg.get("add_stock_bear_tr", False))

    exness_skip_etfs = bot_engine._EXNESS_UNSUPPORTED_US_ETFS
    spy = prepped["SPY"]
    spy_dates = [(bs._date_str(int(t)), int(t)) for t in spy["ts"] if sy <= bs._year_of(int(t)) <= ey]
    eq = float(cap); open_pos = {}; cd_idx = {}; p_in: List[Dict[str, Any]] = []; p_out = {}; trades = []; deq = {}
    sigs_n = 0; fills_n = 0

    for day_i, (dstr, t) in enumerate(spy_dates):
        # 1. Process next-open exits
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

        # 2. Process pending entries (STRICTLY CAUSAL on day_i!)
        p_in.sort(key=lambda x: x["score"], reverse=True)
        next_p_in: List[Dict[str, Any]] = []
        opened_today_syms = set()
        for po in p_in:
            sym = po["sym"]
            if sym in open_pos:
                continue
            d = prepped[sym]; idx = d["date_map"].get(dstr)
            if idx is None:
                continue
            bo, bh, bl, bc = d["o"][idx], d["h"][idx], d["l"][idx], d["c"][idx]
            if bo <= 0 or po["sig_c"] <= 0:
                continue
            side, kind = po["side"], po["kind"]
            gap = (bo / po["sig_c"]) - 1.0
            if side == "LONG" and gap < -gap_down_cap:
                continue  # Never catch falling knives on -5%+ overnight bad news!
            if side == "SHORT" and gap > 0.05:
                continue

            fill_px = None
            po_mode = po["mode"]
            po_lpar = po["lpar"]
            if po_mode == "NEXT_OPEN":
                if side == "LONG" and gap > gap_up_cap:
                    continue
                if side == "SHORT" and gap < -0.02:
                    continue
                fill_px = bo
            elif po_mode == "LIMIT_CLOSE_PCT":
                lpx = po["sig_c"] * (1.0 - po_lpar) if side == "LONG" else po["sig_c"] * (1.0 + po_lpar)
                if side == "LONG" and bl <= lpx:
                    fill_px = min(bo, lpx)
                elif side == "SHORT" and bh >= lpx:
                    fill_px = max(bo, lpx)
            elif po_mode == "LIMIT_CLOSE_ATR":
                lpx = (po["sig_c"] - po_lpar * po["sig_atr"]) if side == "LONG" else (po["sig_c"] + po_lpar * po["sig_atr"])
                if side == "LONG" and bl <= lpx:
                    fill_px = min(bo, lpx)
                elif side == "SHORT" and bh >= lpx:
                    fill_px = max(bo, lpx)
            elif po_mode == "LIMIT_OPEN_ATR":
                if side == "LONG" and gap > gap_up_cap:
                    continue
                lpx = (bo - po_lpar * po["sig_atr"]) if side == "LONG" else (bo + po_lpar * po["sig_atr"])
                if side == "LONG" and bl <= lpx:
                    fill_px = lpx
                elif side == "SHORT" and bh >= lpx:
                    fill_px = lpx

            if fill_px is None or fill_px <= 0:
                if po["ttl"] > 1:
                    po2 = dict(po); po2["ttl"] -= 1
                    next_p_in.append(po2)
                continue

            if len(open_pos) >= max_slots:
                continue
            if side == "SHORT" and sum(1 for op in open_pos.values() if op["side"] == "SHORT") >= 2:
                continue

            ssl = round(fill_px - 2.5 * po["sig_atr"], 2) if side == "LONG" else round(fill_px + 2.5 * po["sig_atr"], 2)
            hsl = round(fill_px - 4.5 * po["sig_atr"], 2) if side == "LONG" else (round(fill_px + 3.5 * po["sig_atr"], 2) if kind == "MR" else round(fill_px + 2.0 * po["sig_atr"], 2))
            if ssl <= 0 or hsl <= 0:
                continue
            ex_not = sum(abs(o["qty"] * o["last"]) for o in open_pos.values())
            cur_r = sum(max(0.0, ((o["entry"] - o["ssl"]) if o["side"] == "LONG" else (o["ssl"] - o["entry"])) * o["qty"]) for o in open_pos.values())
            avail_m = max(0.0, eq - ex_not / 5.0)
            qty, notl, mrg, _ = bot_engine.compute_risk_sized_order(eq, fill_px, ssl, po["eff_r"], max_lev, max_slots, ex_not)
            if use_min_lot:
                acct_s = {"mode": "LIVE", "exchange": "EXNESS_CFD", "mt5_bridge": {"configured": True}, "daily_max_loss_pct": 6.0, "max_slots": max_slots}
                ok_g, qty, notl, mrg, _ = bot_engine._apply_exchange_minimum_guard(
                    acct=acct_s, exec_mode="LIVE", sym=sym, strat_market="US_STOCK", live_p=fill_px, sl_ref=ssl, eq_now=eq, risk_pct=po["eff_r"], max_lev=max_lev, usable_margin=avail_m * 0.92,
                    qty=qty, notional_usd=notl, margin_usd=mrg, current_open_risk_pct=(cur_r / max(eq, 1e-9)) * 100.0, existing_notional=ex_not, daily_max_loss_pct=6.0,
                )
                if not ok_g:
                    continue
            if qty <= 0:
                continue

            fills_n += 1
            open_pos[sym] = {
                "sym": sym, "side": side, "kind": kind, "entry": fill_px, "ie": fill_px, "qty": qty,
                "ssl": ssl, "hsl": hsl, "sd": abs(fill_px - ssl), "best": fill_px, "be": False,
                "fee": notl * fee_side, "open_ts": t, "last": bc,
            }
            opened_today_syms.add(sym)
            # Conservative same-bar Hard SL check on fill day!
            if (side == "LONG" and bl <= hsl) or (side == "SHORT" and bh >= hsl):
                net = (((hsl - fill_px) if side == "LONG" else (fill_px - hsl)) * qty) - open_pos[sym]["fee"] - abs(qty * hsl) * fee_side
                eq = max(10.0, eq + net)
                trades.append({"sym": sym, "side": side, "kind": kind, "close_year": bs._year_of(t), "pnl_usd": net, "reason": "SAME_BAR_SL"})
                cd_idx[sym] = day_i + 1
                del open_pos[sym]
            elif side == "LONG" and (bc > d["ema4"][idx] or d["rsi2"][idx] > 75.0):
                p_out[sym] = "MR_EXIT"
            elif side == "SHORT" and kind == "MR" and (bc < d["ema4"][idx] or d["rsi2"][idx] < 25.0):
                p_out[sym] = "MR_SHORT_EXIT"
        p_in = next_p_in

        # 3. Manage existing open positions
        for sym in list(open_pos.keys()):
            if sym in opened_today_syms:
                continue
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
                if bc > d["ema4"][idx] or d["rsi2"][idx] > 75.0 or days_h >= 16.0:
                    p_out[sym] = "MR_EXIT"
            elif p["side"] == "SHORT" and p["kind"] == "MR":
                if bc < d["ema4"][idx] or d["rsi2"][idx] < 25.0 or days_h >= 10.0:
                    p_out[sym] = "MR_SHORT_EXIT"
            elif p["side"] == "SHORT" and p["kind"] == "TR":
                p["best"] = min(p["best"], bl, bc)
                if not p["be"] and bl <= p["ie"] - 1.5 * p["sd"]:
                    p["hsl"] = min(p["hsl"], p["ie"] - 0.15 * p["sd"]); p["be"] = True
                csl = max(p["best"] + 3.0 * atr_v, bc * 1.002)
                if csl < p["hsl"]: p["hsl"] = csl
                if not spy_reg.get(t, {}).get("is_death_cross", False):
                    p_out[sym] = "BEAR_TR_EXIT"

        # 4. Scan NEW signals at market close of day_i (strictly Exness real stocks, NO ETFs!)
        sreg = spy_reg.get(t, {"is_bull": False, "ema50_up": True, "ann_vol_20": 0.14, "is_death_cross": False})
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
                if d["rsi2"][idx] < rsi2_th and d["crsi"][idx] < crsi_th and d["cmf"][idx] > 0.0:
                    if d["ibs"][idx] > max_ibs_l:
                        continue
                    if min_streak > 0 and d["down_streak"][idx] < min_streak:
                        continue
                    if min_adx > 0 and d["adx"][idx] < min_adx:
                        continue
                    if max_atr_pct > 0 and d["atr_pct"][idx] > max_atr_pct:
                        continue
                    h252 = d["h252"][idx] if np.isfinite(d["h252"][idx]) and d["h252"][idx] > 0 else bc
                    near52 = max(0.0, min(1.0, bc / h252))
                    if rank_mode == "DEEP_CRSI":
                        sc = 100.0 + (100.0 - d["crsi"][idx])
                    elif rank_mode == "LOW_IBS":
                        sc = 100.0 + (1.0 - d["ibs"][idx]) * 50.0
                    elif rank_mode == "RS126":
                        sc = 100.0 + d["rs126"][idx] * 50.0
                    elif rank_mode == "COMBO_52W_CRSI":
                        sc = 100.0 + near52 * 50.0 + (30.0 - d["crsi"][idx]) * 1.2
                    else:
                        sc = 100.0 + near52 * 50.0
                    sigs_n += 1
                    p_in.append({
                        "score": sc, "sym": sym, "side": "LONG", "kind": "MR",
                        "sig_c": bc, "sig_atr": d["atr"][idx], "eff_r": long_risk * vol_mult,
                        "mode": entry_mode, "lpar": limit_param, "ttl": limit_ttl,
                    })

        # Individual Exness US Stock Bear SHORT (Death Cross bear regime only!)
        if (add_stock_bear_mr or add_stock_bear_tr) and sreg["is_death_cross"] and (not sreg["is_bull"]):
            for sym, d in prepped.items():
                if sym == "SPY" or sym in exness_skip_etfs or sym in open_pos or cd_idx.get(sym, -1) >= day_i:
                    continue
                idx = d["date_map"].get(dstr)
                if idx is None or idx < 205:
                    continue
                bc, m2, e50, e20 = d["c"][idx], d["ma200"][idx], d["ema50"][idx], d["ema20"][idx]
                if not np.isfinite(m2) or bc >= m2 or e50 >= m2 or bc >= e50:
                    continue
                if add_stock_bear_mr and d["rsi2"][idx] > 90.0 and d["crsi"][idx] > 82.0 and d["ibs"][idx] >= 0.70:
                    sigs_n += 1
                    p_in.append({
                        "score": 100.0 + d["crsi"][idx], "sym": sym, "side": "SHORT", "kind": "MR",
                        "sig_c": bc, "sig_atr": d["atr"][idx], "eff_r": short_risk * vol_mult,
                        "mode": "LIMIT_CLOSE_ATR" if stock_bear_mr_lim_atr > 0 else "NEXT_OPEN",
                        "lpar": stock_bear_mr_lim_atr, "ttl": 1,
                    })
                elif add_stock_bear_tr and d["st"][idx] == -1 and d["ker10"][idx] >= 0.25 and d["h"][idx] >= e20 and bc < e20 and d["c"][idx - 1] >= d["ema20"][idx - 1]:
                    sigs_n += 1
                    p_in.append({
                        "score": 110.0 - d["atr_pct"][idx] * 200.0, "sym": sym, "side": "SHORT", "kind": "TR",
                        "sig_c": bc, "sig_atr": d["atr"][idx], "eff_r": short_risk * vol_mult,
                        "mode": "NEXT_OPEN", "lpar": 0.0, "ttl": 1,
                    })

        upnl = sum((((o["last"] - o["entry"]) if o["side"] == "LONG" else (o["entry"] - o["last"])) * o["qty"] - o["fee"]) for o in open_pos.values())
        deq[dstr] = max(10.0, eq + upnl)

    diag = {"signals": sigs_n, "filled": fills_n, "fill_rate_pct": round((fills_n / max(1, sigs_n)) * 100.0, 1)}
    return deq, trades, diag


def main() -> None:
    gd, cd, ud = bs.ensure_market_cache(bs.DEFAULT_CACHE_DIR, refresh=False)
    md, fd = bs.ensure_v3_aux_cache(bs.DEFAULT_CACHE_DIR, list(cd["symbols"].keys()), refresh=False)

    print("[Prep] Enriching 6Y Crypto, Gold/Silver, and Exness US Stocks with causal entry features...")
    paxg = {"XAUUSD": bs.prepare_gold_symbol("XAUUSD", gd["PAXG_4h"], gd["PAXG_1D"], macro_data=md)}
    _enrich_gold(paxg, {"XAUUSD": gd["PAXG_4h"]}, {"XAUUSD": gd["PAXG_1D"]})
    gcsi = {
        "XAUUSD": bs.prepare_gold_symbol("XAUUSD", gd["XAUUSD_4h"], gd["XAUUSD_1D"], macro_data=md),
        "XAGUSD": bs.prepare_gold_symbol("XAGUSD", gd["XAGUSD_4h"], gd["XAGUSD_1D"], macro_data=md),
    }
    _enrich_gold(gcsi, {"XAUUSD": gd["XAUUSD_4h"], "XAGUSD": gd["XAGUSD_4h"]}, {"XAUUSD": gd["XAUUSD_1D"], "XAGUSD": gd["XAGUSD_1D"]})
    crypto_prep, btc_reg, btc_vol10 = bs.prepare_crypto_universe(cd["symbols"], funding_data=fd)
    crypto_breadth = _enrich_crypto(crypto_prep, cd["symbols"])
    us_prep, spy_reg = bs.prepare_us_universe(ud["symbols"])
    _enrich_us(us_prep, ud["symbols"])

    results: Dict[str, Any] = {
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "baseline": "V3.1 Standard Zero-Liq (Gold R2.5% x8 · Crypto SL2.0S R3.0/2.5 x2/1.5 Cap10% · US Exness-104 R3.0% x2)",
        "crypto_entries": [],
        "gold_entries": [],
        "us_entries": [],
        "portfolio_candidates": [],
    }

    # =========================================================================
    # SECTION 1: CRYPTO 1D ENTRY POINTS ($1,520.39 LIVE, V3.1 BASE)
    # =========================================================================
    print("\n=== 1. CRYPTO 1D ENTRY-POINT STUDY ($1,520.39 LIVE · V3.1 BASE) ===")
    crypto_tests = [
        ("C_V31_BASE (Close · ST+MR / Bear ST+E20)", {}),
        # A. Execution Style
        ("C_NEXT_OPEN (Market Open t+1)", {"exec_mode": "NEXT_OPEN"}),
        ("C_LIM_ALL_025ATR (Limit -0.25 ATR 1d)", {"exec_mode": "LIMIT", "limit_atr": 0.25, "limit_scope": "ALL"}),
        ("C_LIM_ALL_050ATR (Limit -0.50 ATR 1d)", {"exec_mode": "LIMIT", "limit_atr": 0.50, "limit_scope": "ALL"}),
        ("C_LIM_ALL_050ATR_2D (Limit -0.50 ATR 2d)", {"exec_mode": "LIMIT", "limit_atr": 0.50, "limit_scope": "ALL", "limit_ttl": 2}),
        ("C_LIM_MR_050ATR (TR Close / MR Limit -0.5 ATR)", {"exec_mode": "LIMIT", "limit_atr": 0.50, "limit_scope": "MR_ONLY"}),
        ("C_LIM_MR_075ATR (TR Close / MR Limit -0.75 ATR)", {"exec_mode": "LIMIT", "limit_atr": 0.75, "limit_scope": "MR_ONLY"}),
        ("C_LIM_SHORT_035ATR (Long Close / Short Limit +0.35)", {"exec_mode": "LIMIT", "limit_atr": 0.35, "limit_scope": "SHORT_ONLY"}),
        ("C_LIM_SHORT_050ATR (Long Close / Short Limit +0.50)", {"exec_mode": "LIMIT", "limit_atr": 0.50, "limit_scope": "SHORT_ONLY"}),
        ("C_STOP_CONFIRM (Breakout High/Low t+1)", {"exec_mode": "STOP_CONFIRM"}),
        # B. New LONG & SHORT Setups
        ("C_ADD_BULL_E20_REJ (+Bull EMA20 Cross Bounce)", {"add_bull_ema20_rej": True}),
        ("C_ADD_BULL_E20_WICK (+Bull EMA20 Wick IBS≥0.55)", {"add_bull_ema20_wick": True}),
        ("C_ADD_DONCH20_VCP (+Donch20 + Vol Squeeze)", {"add_donch20_vcp": True}),
        ("C_BEAR_E20_WICK (Short EMA20 Wick IBS≤0.45)", {"bear_ema20_wick": True}),
        ("C_ADD_BEAR_MR (+Bear MR Fade RSI2>88 IBS≥0.7)", {"add_bear_mr": True}),
        ("C_ADD_BEAR_DONCH20 (+Bear Donch20 Breakdown)", {"add_bear_donch20": True}),
        ("C_MR_IBS_35 (Long MR + IBS≤0.35)", {"mr_ibs_max": 0.35}),
        ("C_MR_ALL_RSI10 (All-48 MR RSI2<10 CRSI<15 IBS≤0.25)", {"mr_all_coins": True, "mr_rsi_th": 10.0, "mr_ibs_max": 0.25}),
        # C. Quality Filters & Ranking
        ("C_FLT_IBS_50 (TR L:IBS≥0.50 / S:IBS≤0.50)", {"min_ibs_l": 0.50, "max_ibs_s": 0.50}),
        ("C_FLT_IBS_55 (TR L:IBS≥0.55 / S:IBS≤0.45)", {"min_ibs_l": 0.55, "max_ibs_s": 0.45}),
        ("C_FLT_VOL_10 (TR Vol ≥ 1.0×MA20)", {"min_vol_ratio": 1.0}),
        ("C_FLT_VOL_12 (TR Vol ≥ 1.2×MA20)", {"min_vol_ratio": 1.2}),
        ("C_FLT_ADX_18 (TR ADX ≥ 18)", {"min_adx": 18.0}),
        ("C_FLT_ADX_22 (TR ADX ≥ 22)", {"min_adx": 22.0}),
        ("C_FLT_ANTISPIKE_22 (Block Range > 2.2×ATR)", {"max_bar_range_atr": 2.2}),
        ("C_FLT_ANTISPIKE_25 (Block Range > 2.5×ATR)", {"max_bar_range_atr": 2.5}),
        ("C_FLT_SHORT_EXT_25 (Anti-Chase Short ≤2.5 ATR)", {"max_short_ext": 2.5}),
        ("C_FLT_SHORT_EXT_30 (Anti-Chase Short ≤3.0 ATR)", {"max_short_ext": 3.0}),
        ("C_FLT_LONG_EXT_25 (Tighter Long Anti-Chase ≤2.5)", {"max_long_ext": 2.5}),
        ("C_FLT_RS_BTC (RS20 vs BTC aligned)", {"require_rs_btc": True}),
        ("C_FLT_BREADTH (Market Breadth ≥30% L / ≤45% S)", {"use_breadth_gate": True}),
        ("C_FLT_KER_30 (KER10 ≥ 0.30)", {"ker_min": 0.30}),
        ("C_FLT_KER_20 (KER10 ≥ 0.20)", {"ker_min": 0.20}),
        ("C_RANK_RS_LOWATR (Rank RS + LowATR)", {"rank_mode": "RS_LOWATR"}),
        ("C_RANK_MOM_ATR (Rank Mom/ATR)", {"rank_mode": "MOM_ATR"}),
        ("C_RANK_SQUEEZE (Rank Vol Squeeze)", {"rank_mode": "SQUEEZE"}),
        ("C_RANK_NEAR_E20 (Rank Closest to EMA20)", {"rank_mode": "NEAR_E20"}),
    ]
    c_base_rec = None
    for name, cfg in crypto_tests:
        deq, tr, diag = sim_crypto_entry(crypto_prep, btc_reg, btc_vol10, crypto_breadth, 1520.39, 2021, 2026, cfg=cfg)
        m = bs.summarize_curve(1520.39, deq, tr, None, 365.0)
        deq_is, tr_is, _ = sim_crypto_entry(crypto_prep, btc_reg, btc_vol10, crypto_breadth, 1520.39, 2021, 2023, cfg=cfg)
        m_is = bs.summarize_curve(1520.39, deq_is, tr_is, None, 365.0)
        deq_oos, tr_oos, _ = sim_crypto_entry(crypto_prep, btc_reg, btc_vol10, crypto_breadth, 1520.39, 2024, 2026, cfg=cfg)
        m_oos = bs.summarize_curve(1520.39, deq_oos, tr_oos, None, 365.0)
        rec = {
            "name": name, "cfg": cfg, **m, **diag,
            "is_ret": m_is["ret_pct"], "is_dd": m_is["max_dd_pct"],
            "oos_ret": m_oos["ret_pct"], "oos_dd": m_oos["max_dd_pct"],
        }
        results["crypto_entries"].append(rec)
        if c_base_rec is None:
            c_base_rec = rec
        beat_both = (m_is["ret_pct"] >= c_base_rec["is_ret"] * 0.98 and m_oos["ret_pct"] >= c_base_rec["oos_ret"] * 0.98 and (m["calmar"] > c_base_rec["calmar"] or m["cagr_pct"] > c_base_rec["cagr_pct"]))
        mark = " ★" if (beat_both and name != c_base_rec["name"]) else ""
        print(f"  {name:52s} | Tr {m['trades']:3d} (S:{m['short_trades']:2d}) | WR {m['wr_pct']:4.1f}% | CAGR {m['cagr_pct']:+6.1f}% | DD {m['max_dd_pct']:6.1f}% | Cal {m['calmar']:4.2f} | Sh {m['sharpe']:4.2f} | IS {m_is['ret_pct']:+5.0f}% OOS {m_oos['ret_pct']:+5.0f}%{mark}")

    # =========================================================================
    # SECTION 2: GOLD & SILVER 4h+1D ENTRY POINTS (V3.1 BASE: R2.5% x8)
    # =========================================================================
    print("\n=== 2. GOLD & SILVER 4h+1D ENTRY-POINT STUDY (V3.1 BASE R2.5% · x8) ===")
    gold_tests = [
        ("G_V31_BASE (5CB≥4 CHOP<58 + BullMR + BearMR)", {}),
        # A. Execution Style
        ("G_LIM_TR_025 (TR Limit -0.25 ATR / MR Close)", {"exec_mode": "LIMIT", "limit_atr": 0.25, "limit_scope": "TR_ONLY"}),
        ("G_LIM_TR_040 (TR Limit -0.40 ATR / MR Close)", {"exec_mode": "LIMIT", "limit_atr": 0.40, "limit_scope": "TR_ONLY"}),
        ("G_LIM_MR_025 (TR Close / MR Limit ±0.25 ATR)", {"exec_mode": "LIMIT", "limit_atr": 0.25, "limit_scope": "MR_ONLY"}),
        ("G_LIM_MR_040 (TR Close / MR Limit ±0.40 ATR)", {"exec_mode": "LIMIT", "limit_atr": 0.40, "limit_scope": "MR_ONLY"}),
        ("G_LIM_ALL_030 (All Limit ±0.30 ATR)", {"exec_mode": "LIMIT", "limit_atr": 0.30, "limit_scope": "ALL"}),
        ("G_STOP_CONFIRM (TR Breakout High t+1)", {"exec_mode": "STOP_CONFIRM"}),
        # B. Entry Quality Filters
        ("G_FLT_ANTISPIKE_22 (TR Block Range > 2.2 ATR)", {"max_range_atr": 2.2}),
        ("G_FLT_ANTISPIKE_25 (TR Block Range > 2.5 ATR)", {"max_range_atr": 2.5}),
        ("G_FLT_EXT_E20_25 (TR Close-EMA20 ≤ 2.5 ATR)", {"max_ext_e20_atr": 2.5}),
        ("G_FLT_IBS_50 (TR IBS ≥ 0.50)", {"min_ibs_tr": 0.50}),
        ("G_FLT_CHOP_52 (TR CHOP14 < 52)", {"chop_max": 52.0}),
        ("G_FLT_CHOP_55 (TR CHOP14 < 55)", {"chop_max": 55.0}),
        ("G_FLT_ADX_18 (TR ADX ≥ 18)", {"min_adx_tr": 18.0}),
        ("G_FLT_KER_20 (TR KER10 ≥ 0.20)", {"min_ker_tr": 0.20}),
        ("G_FLT_1D_E20 (TR Require 1D Close > 1D EMA20)", {"req_d1_e20": True}),
        # C. New Setups & MR Tuning
        ("G_ADD_E20_PB_LONG (+4h EMA20 Pullback Trend L)", {"add_e20_pb_long": True}),
        ("G_ADD_BEAR_TR (+4h 5CB≥4 Bear Breakdown SHORT)", {"add_bear_tr": True}),
        ("G_BEAR_MR_85_CRSI78 (BearMR RSI>85 CRSI≥78)", {"bear_mr_rsi": 85.0, "bear_mr_crsi": 78.0}),
        ("G_BULL_MR_E50 (BullMR Require Close > EMA50)", {"bull_mr_e50": True}),
        ("G_BEAR_MR_E50 (BearMR Require Close < EMA50)", {"bear_mr_e50": True}),
    ]
    for name, cfg in gold_tests:
        d1250, t1250, _ = sim_gold_entry(paxg, 1250.0, 2021, 2026, use_min_lot=True, cfg=cfg)
        m1250 = bs.summarize_curve(1250.0, d1250, t1250, None, 365.0)
        d10k, t10k, _ = sim_gold_entry(paxg, 10000.0, 2021, 2026, use_min_lot=False, cfg=cfg)
        m10k = bs.summarize_curve(10000.0, d10k, t10k, None, 365.0)
        d10k_is, t10k_is, _ = sim_gold_entry(paxg, 10000.0, 2021, 2023, use_min_lot=False, cfg=cfg)
        m_is = bs.summarize_curve(10000.0, d10k_is, t10k_is, None, 365.0)
        d10k_oos, t10k_oos, _ = sim_gold_entry(paxg, 10000.0, 2024, 2026, use_min_lot=False, cfg=cfg)
        m_oos = bs.summarize_curve(10000.0, d10k_oos, t10k_oos, None, 365.0)
        dgs, tgs, _ = sim_gold_entry(gcsi, 1250.0, 2025, 2026, use_min_lot=True, cfg=cfg)
        mgs = bs.summarize_curve(1250.0, dgs, tgs, None, 365.0)
        rec = {"name": name, "cfg": cfg, "paxg_1250": m1250, "paxg_10k": m10k, "is_10k": m_is, "oos_10k": m_oos, "gcsi_1250": mgs}
        results["gold_entries"].append(rec)
        print(f"  {name:48s} | $1.25k {m1250['cagr_pct']:+5.1f}% DD{m1250['max_dd_pct']:5.1f}% | $10k {m10k['cagr_pct']:+5.1f}% DD{m10k['max_dd_pct']:5.1f}% Cal{m10k['calmar']:4.2f} (IS{m_is['ret_pct']:+4.0f}% OOS{m_oos['ret_pct']:+4.0f}%) | GC+SI {mgs['cagr_pct']:+6.1f}% DD{mgs['max_dd_pct']:5.1f}% Cal{mgs['calmar']:4.2f}")

    # =========================================================================
    # SECTION 3: US STOCKS 1D ENTRY POINTS (EXNESS 104 REAL STOCKS · V3.1 R3.0% x2)
    # =========================================================================
    print("\n=== 3. US STOCKS 1D ENTRY-POINT STUDY (EXNESS 104 REAL STOCKS · V3.1 R3.0% x2) ===")
    us_tests = [
        ("U_V31_BASE (NextOpen Gap -5..+1% · Near52W)", {}),
        # A. Execution — Gap & Larry Connors Limit Dip
        ("U_GAP_NOCHASE_0 (Gap ≤ 0.0% · No Gap-Up Chase)", {"gap_up_cap": 0.0}),
        ("U_GAP_DOWN_05 (Only Gap-Down ≤ -0.5%)", {"gap_up_cap": -0.005}),
        ("U_LIM_CLOSE_1PCT (Buy Limit Close -1%)", {"entry_mode": "LIMIT_CLOSE_PCT", "limit_param": 0.01}),
        ("U_LIM_CLOSE_2PCT (Buy Limit Close -2%)", {"entry_mode": "LIMIT_CLOSE_PCT", "limit_param": 0.02}),
        ("U_LIM_CLOSE_3PCT (Buy Limit Close -3%)", {"entry_mode": "LIMIT_CLOSE_PCT", "limit_param": 0.03}),
        ("U_LIM_CLOSE_03ATR (Buy Limit Close -0.3 ATR)", {"entry_mode": "LIMIT_CLOSE_ATR", "limit_param": 0.30}),
        ("U_LIM_CLOSE_05ATR (Buy Limit Close -0.5 ATR)", {"entry_mode": "LIMIT_CLOSE_ATR", "limit_param": 0.50}),
        ("U_LIM_CLOSE_075ATR (Buy Limit Close -0.75 ATR)", {"entry_mode": "LIMIT_CLOSE_ATR", "limit_param": 0.75}),
        ("U_LIM_2DAY_05ATR (2-Day Limit Close -0.5 ATR)", {"entry_mode": "LIMIT_CLOSE_ATR", "limit_param": 0.50, "limit_ttl": 2}),
        ("U_LIM_OPEN_03ATR (Buy Limit Open -0.3 ATR)", {"entry_mode": "LIMIT_OPEN_ATR", "limit_param": 0.30}),
        ("U_LIM_OPEN_05ATR (Buy Limit Open -0.5 ATR)", {"entry_mode": "LIMIT_OPEN_ATR", "limit_param": 0.50}),
        # B. Signal & Quality Filters
        ("U_FLT_IBS_25 (Require Washout Close IBS≤0.25)", {"max_ibs_l": 0.25}),
        ("U_FLT_IBS_35 (Require Washout Close IBS≤0.35)", {"max_ibs_l": 0.35}),
        ("U_FLT_STREAK_2 (Require ≥2 Down Days)", {"min_streak": 2}),
        ("U_FLT_RSI15_CRSI15 (Stricter RSI2<15 CRSI<15)", {"rsi2_th": 15.0, "crsi_th": 15.0}),
        ("U_WIDE_RSI25_LIM05 (RSI2<25 CRSI<22 + Lim -0.5ATR)", {"rsi2_th": 25.0, "crsi_th": 22.0, "entry_mode": "LIMIT_CLOSE_ATR", "limit_param": 0.50}),
        ("U_WIDE_RSI25_LIM075 (RSI2<25 CRSI<22 + Lim -0.75ATR)", {"rsi2_th": 25.0, "crsi_th": 22.0, "entry_mode": "LIMIT_CLOSE_ATR", "limit_param": 0.75}),
        ("U_FLT_ADX_20 (Require ADX ≥ 20)", {"min_adx": 20.0}),
        ("U_FLT_LOW_ATR5 (Cap ATR/Close ≤ 5%)", {"max_atr_pct": 0.05}),
        # C. Ranking
        ("U_RANK_DEEP_CRSI (Rank Lowest CRSI First)", {"rank_mode": "DEEP_CRSI"}),
        ("U_RANK_LOW_IBS (Rank Lowest IBS First)", {"rank_mode": "LOW_IBS"}),
        ("U_RANK_RS126 (Rank Highest 6M Momentum)", {"rank_mode": "RS126"}),
        ("U_RANK_COMBO_52W_CRSI (Rank 52W + Deep CRSI)", {"rank_mode": "COMBO_52W_CRSI"}),
        # D. Individual Exness Stock Bear SHORT (No ETFs!)
        ("U_ADD_BEAR_MR (+Stock BearMR RSI>90 CRSI>82)", {"add_stock_bear_mr": True}),
        ("U_ADD_BEAR_MR_LIM (+Stock BearMR Limit +0.5ATR)", {"add_stock_bear_mr": True, "stock_bear_mr_lim_atr": 0.50}),
        ("U_ADD_BEAR_TR (+Stock Bear ST/EMA20 SHORT)", {"add_stock_bear_tr": True}),
    ]
    for name, cfg in us_tests:
        d771, t771, diag771 = sim_us_entry(us_prep, spy_reg, 770.98, 2021, 2026, use_min_lot=True, cfg=cfg)
        m771 = bs.summarize_curve(770.98, d771, t771, None, 252.0)
        d10k, t10k, _ = sim_us_entry(us_prep, spy_reg, 10000.0, 2021, 2026, use_min_lot=False, cfg=cfg)
        m10k = bs.summarize_curve(10000.0, d10k, t10k, None, 252.0)
        d_is, t_is, _ = sim_us_entry(us_prep, spy_reg, 770.98, 2021, 2023, use_min_lot=True, cfg=cfg)
        m_is = bs.summarize_curve(770.98, d_is, t_is, None, 252.0)
        d_oos, t_oos, _ = sim_us_entry(us_prep, spy_reg, 770.98, 2024, 2026, use_min_lot=True, cfg=cfg)
        m_oos = bs.summarize_curve(770.98, d_oos, t_oos, None, 252.0)
        rec = {"name": name, "cfg": cfg, "us_771": m771, "us_10k": m10k, "is_771": m_is, "oos_771": m_oos, **diag771}
        results["us_entries"].append(rec)
        print(f"  {name:50s} | Tr {m771['trades']:3d} WR {m771['wr_pct']:4.1f}% | $771 {m771['cagr_pct']:+5.1f}% DD{m771['max_dd_pct']:5.1f}% Cal{m771['calmar']:4.2f} Sh{m771['sharpe']:4.2f} (IS{m_is['ret_pct']:+4.0f}% OOS{m_oos['ret_pct']:+4.0f}%) | $10k {m10k['cagr_pct']:+5.1f}% Cal{m10k['calmar']:4.2f}")

    # =========================================================================
    # SECTION 4: AUTO-DISCOVER TOP WINNERS PER PILLAR + TEST COMBINED 3-PILLAR PORTFOLIO!
    # =========================================================================
    print("\n=== 4. COMBINING TOP IS+OOS VALIDATED ENTRY UPGRADES ON 3-PILLAR LIVE PORTFOLIO ($3,541.37) ===")
    # Identify top non-overfit candidates from each section
    def _pick_best_crypto() -> List[Tuple[str, Dict[str, Any]]]:
        base = results["crypto_entries"][0]
        winners = []
        for r in results["crypto_entries"][1:]:
            if r["liqs"] == 0 and r["is_ret"] >= base["is_ret"] * 0.98 and r["oos_ret"] >= base["oos_ret"] * 0.98 and r["calmar"] > base["calmar"]:
                winners.append(r)
        winners.sort(key=lambda x: (x["calmar"] * 0.6 + x["sharpe"] * 0.4), reverse=True)
        out = [(w["name"], dict(w["cfg"])) for w in winners[:3]]
        # Also test merging top 2 orthogonal winners if available!
        if len(winners) >= 2:
            merged: Dict[str, Any] = {}
            for w in winners[:3]:
                for k, v in w["cfg"].items():
                    if k not in merged:
                        merged[k] = v
            if merged != winners[0]["cfg"]:
                out.append(("C_COMBO_TOP_WINNERS", merged))
        return out

    def _pick_best_gold() -> List[Tuple[str, Dict[str, Any]]]:
        base = results["gold_entries"][0]
        winners = []
        for r in results["gold_entries"][1:]:
            if (
                r["is_10k"]["ret_pct"] >= base["is_10k"]["ret_pct"] * 0.95
                and r["oos_10k"]["ret_pct"] >= base["oos_10k"]["ret_pct"] * 0.95
                and r["paxg_10k"]["calmar"] > base["paxg_10k"]["calmar"]
                and r["gcsi_1250"]["calmar"] >= base["gcsi_1250"]["calmar"] * 0.95
            ):
                winners.append(r)
        winners.sort(key=lambda x: (x["paxg_10k"]["calmar"] + x["gcsi_1250"]["calmar"] * 0.25), reverse=True)
        return [(w["name"], dict(w["cfg"])) for w in winners[:2]]

    def _pick_best_us() -> List[Tuple[str, Dict[str, Any]]]:
        base = results["us_entries"][0]
        winners = []
        for r in results["us_entries"][1:]:
            if (
                r["is_771"]["ret_pct"] >= base["is_771"]["ret_pct"] * 0.95
                and r["oos_771"]["ret_pct"] >= base["oos_771"]["ret_pct"] * 0.95
                and r["us_771"]["calmar"] > base["us_771"]["calmar"]
                and r["us_10k"]["calmar"] > base["us_10k"]["calmar"]
            ):
                winners.append(r)
        winners.sort(key=lambda x: (x["us_771"]["calmar"] * 0.6 + x["us_771"]["sharpe"] * 0.4), reverse=True)
        out = [(w["name"], dict(w["cfg"])) for w in winners[:3]]
        # Also test combining best Limit/Filter with best Bear MR if Bear MR beat baseline
        bear_ws = [r for r in winners if r["cfg"].get("add_stock_bear_mr") or r["cfg"].get("add_stock_bear_tr")]
        non_bear_ws = [r for r in winners if not (r["cfg"].get("add_stock_bear_mr") or r["cfg"].get("add_stock_bear_tr"))]
        if bear_ws and non_bear_ws:
            m_cfg = {**non_bear_ws[0]["cfg"], **bear_ws[0]["cfg"]}
            out.append(("U_COMBO_LONG_PLUS_BEAR", m_cfg))
        return out

    top_c = _pick_best_crypto()
    top_g = _pick_best_gold()
    top_u = _pick_best_us()
    print(f"  [Auto-Selected IS+OOS Winners] Crypto: {[x[0] for x in top_c]} | Gold: {[x[0] for x in top_g]} | US: {[x[0] for x in top_u]}")

    # Build portfolio candidates
    port_defs: List[Tuple[str, Dict[str, Any]]] = [
        ("V3.1_STANDARD_BASE", {"gold": {}, "crypto": {}, "us": {}}),
    ]
    if top_c:
        port_defs.append((f"V3.1 + {top_c[0][0]}", {"gold": {}, "crypto": top_c[0][1], "us": {}}))
    if top_u:
        port_defs.append((f"V3.1 + {top_u[0][0]}", {"gold": {}, "crypto": {}, "us": top_u[0][1]}))
    if top_g:
        port_defs.append((f"V3.1 + {top_g[0][0]}", {"gold": top_g[0][1], "crypto": {}, "us": {}}))
    # Full combined best across all pillars
    best_all = {
        "gold": top_g[0][1] if top_g else {},
        "crypto": top_c[0][1] if top_c else {},
        "us": top_u[0][1] if top_u else {},
    }
    if any(best_all.values()):
        port_defs.append(("V3.2_BEST_SINGLE_PER_PILLAR", best_all))
    if len(top_c) > 1 or len(top_u) > 1:
        combo_all = {
            "gold": top_g[0][1] if top_g else {},
            "crypto": top_c[-1][1] if top_c else {},
            "us": top_u[-1][1] if top_u else {},
        }
        if combo_all != best_all:
            port_defs.append(("V3.2_COMBO_MULTI_WINNERS", combo_all))

    for pname, cfgs in port_defs:
        dg, tg, _ = sim_gold_entry(paxg, 1250.0, 2021, 2026, use_min_lot=True, cfg=cfgs["gold"])
        dc, tc, diagc = sim_crypto_entry(crypto_prep, btc_reg, btc_vol10, crypto_breadth, 1520.39, 2021, 2026, cfg=cfgs["crypto"])
        du, tu, _ = sim_us_entry(us_prep, spy_reg, 770.98, 2021, 2026, use_min_lot=True, cfg=cfgs["us"])
        p_tups = [(1250.0, dg), (1520.39, dc), (770.98, du)]
        m_nr = bs.summarize_curve(3541.37, bs.combine_daily_curves(p_tups), tg + tc + tu, None, 365.0)
        m_r30 = bs.summarize_curve(3541.37, bs.simulate_monthly_rebalance(3541.37, p_tups, (0.30, 0.40, 0.30)), tg + tc + tu, None, 365.0)
        m_r50 = bs.summarize_curve(3541.37, bs.simulate_monthly_rebalance(3541.37, p_tups, (0.25, 0.50, 0.25)), tg + tc + tu, None, 365.0)
        m_rp = bs.summarize_curve(3541.37, bs.simulate_monthly_rebalance(3541.37, p_tups, None, inv_vol_60d=True), tg + tc + tu, None, 365.0)

        # Stress 2x Fees
        dg2, tg2, _ = sim_gold_entry(paxg, 1250.0, 2021, 2026, use_min_lot=True, cfg=cfgs["gold"], fee_mult=2.0)
        dc2, tc2, _ = sim_crypto_entry(crypto_prep, btc_reg, btc_vol10, crypto_breadth, 1520.39, 2021, 2026, cfg=cfgs["crypto"], fee_mult=2.0)
        du2, tu2, _ = sim_us_entry(us_prep, spy_reg, 770.98, 2021, 2026, use_min_lot=True, cfg=cfgs["us"], fee_mult=2.0)
        m_2x = bs.summarize_curve(3541.37, bs.combine_daily_curves([(1250.0, dg2), (1520.39, dc2), (770.98, du2)]), tg2 + tc2 + tu2, None, 365.0)

        # IS & OOS (Rebal 30/40/30)
        dg_is, tg_is, _ = sim_gold_entry(paxg, 1250.0, 2021, 2023, use_min_lot=True, cfg=cfgs["gold"])
        dc_is, tc_is, _ = sim_crypto_entry(crypto_prep, btc_reg, btc_vol10, crypto_breadth, 1520.39, 2021, 2023, cfg=cfgs["crypto"])
        du_is, tu_is, _ = sim_us_entry(us_prep, spy_reg, 770.98, 2021, 2023, use_min_lot=True, cfg=cfgs["us"])
        m_is = bs.summarize_curve(3541.37, bs.simulate_monthly_rebalance(3541.37, [(1250.0, dg_is), (1520.39, dc_is), (770.98, du_is)], (0.30, 0.40, 0.30)), tg_is + tc_is + tu_is, None, 365.0)

        dg_oo, tg_oo, _ = sim_gold_entry(paxg, 1250.0, 2024, 2026, use_min_lot=True, cfg=cfgs["gold"])
        dc_oo, tc_oo, _ = sim_crypto_entry(crypto_prep, btc_reg, btc_vol10, crypto_breadth, 1520.39, 2024, 2026, cfg=cfgs["crypto"])
        du_oo, tu_oo, _ = sim_us_entry(us_prep, spy_reg, 770.98, 2024, 2026, use_min_lot=True, cfg=cfgs["us"])
        m_oo = bs.summarize_curve(3541.37, bs.simulate_monthly_rebalance(3541.37, [(1250.0, dg_oo), (1520.39, dc_oo), (770.98, du_oo)], (0.30, 0.40, 0.30)), tg_oo + tc_oo + tu_oo, None, 365.0)

        # 2-Slot GC+SI (2025-2026)
        dgs, tgs, _ = sim_gold_entry(gcsi, 1250.0, 2025, 2026, use_min_lot=True, cfg=cfgs["gold"])
        dc25, tc25, _ = sim_crypto_entry(crypto_prep, btc_reg, btc_vol10, crypto_breadth, 1520.39, 2025, 2026, cfg=cfgs["crypto"])
        du25, tu25, _ = sim_us_entry(us_prep, spy_reg, 770.98, 2025, 2026, use_min_lot=True, cfg=cfgs["us"])
        m_gcsi = bs.summarize_curve(3541.37, bs.simulate_monthly_rebalance(3541.37, [(1250.0, dgs), (1520.39, dc25), (770.98, du25)], (0.30, 0.40, 0.30)), tgs + tc25 + tu25, None, 365.0)

        prec = {
            "name": pname, "cfgs": cfgs, "liqs": diagc["liqs"],
            "no_rebal": m_nr, "rebal_30_40_30": m_r30, "rebal_25_50_25": m_r50, "risk_parity_60d": m_rp,
            "stress_2x": m_2x, "is_21_23": m_is, "oos_24_26": m_oo, "gcsi_25_26": m_gcsi,
        }
        results["portfolio_candidates"].append(prec)
        print(f"  {pname:36s} | Liq={diagc['liqs']} | NoReb ${m_nr['end_eq']:,.0f} ({m_nr['cagr_pct']:+.1f}% DD{m_nr['max_dd_pct']:.1f}% Sh{m_nr['sharpe']:.2f}) | R30/40/30 ${m_r30['end_eq']:,.0f} ({m_r30['cagr_pct']:+.1f}% DD{m_r30['max_dd_pct']:.1f}% Cal{m_r30['calmar']:.2f} Sh{m_r30['sharpe']:.2f}) | RP ${m_rp['end_eq']:,.0f} (DD{m_rp['max_dd_pct']:.1f}%) | IS{m_is['ret_pct']:+.0f}% OOS{m_oo['ret_pct']:+.0f}% | 2x ${m_2x['end_eq']:,.0f} | GCSI ${m_gcsi['end_eq']:,.0f}")

    # Write permanent JSON & Markdown reports
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with open(OUT_DIR / "entry_points_study.json", "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)

    md: List[str] = [
        "# Nghiên cứu Chuyên sâu: Tối ưu Điểm Vào Lệnh (Execution, Setup 2 Chiều, Bộ lọc & Xếp hạng)",
        "",
        f"- **Thời điểm chạy (UTC)**: `{results['generated_utc']}`",
        f"- **Nền so sánh chuẩn**: `{results['baseline']}`",
        "- **Nguyên tắc kiểm thử**: 100% Zero-Lookahead (lệnh Limit/Stop khớp trên nến `t+1` kèm kiểm tra SL ngay trong nến khớp), tách IS (`2021–2023`) vs OOS (`2024–2026`), Stress `2×` phí, Exness 104 CP Mỹ thật (bỏ 15 ETF).",
        "",
        "## 1. Crypto 1D — Điểm vào lệnh LONG & SHORT (`$1,520.39` LIVE · V3.1 R3.0/2.5 · x2/x1.5 · SL L2.5/S2.0)",
        "",
        "| Phương án điểm vào lệnh | Lệnh (Short) | WR | CAGR/năm | Max DD | Calmar | Sharpe | PF | IS `21–23` | OOS `24–26` |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in results["crypto_entries"]:
        md.append(
            f"| {r['name']} | `{r['trades']}` (`{r['short_trades']}`) | `{r['wr_pct']:.1f}%` | `{r['cagr_pct']:+.1f}%` | `{r['max_dd_pct']:.1f}%` | `{r['calmar']:.2f}` | `{r['sharpe']:.2f}` | `{r['pf']:.2f}` | `{r['is_ret']:+.0f}%` | `{r['oos_ret']:+.0f}%` |"
        )
    md.extend([
        "",
        "## 2. Vàng & Bạc `4h+1D` — Điểm vào lệnh LONG & SHORT (V3.1 R2.5% · x8)",
        "",
        "| Phương án điểm vào lệnh | PAXG `$1,250` CAGR / DD | PAXG `$10k` CAGR / DD / Cal | IS / OOS `$10k` | 2-Slot `GC+SI $1,250` CAGR / DD / Cal |",
        "|---|---|---|---|---|",
    ])
    for r in results["gold_entries"]:
        m1, m10, mis, moo, mgs = r["paxg_1250"], r["paxg_10k"], r["is_10k"], r["oos_10k"], r["gcsi_1250"]
        md.append(
            f"| {r['name']} | `{m1['cagr_pct']:+.1f}%` / `{m1['max_dd_pct']:.1f}%` | `{m10['cagr_pct']:+.1f}%` / `{m10['max_dd_pct']:.1f}%` / `{m10['calmar']:.2f}` | `{mis['ret_pct']:+.0f}%` / `{moo['ret_pct']:+.0f}%` | `{mgs['cagr_pct']:+.1f}%` / `{mgs['max_dd_pct']:.1f}%` / `{mgs['calmar']:.2f}` |"
        )
    md.extend([
        "",
        "## 3. Cổ phiếu Mỹ `1D` — Điểm vào lệnh (104 mã Exness thật, bỏ ETF · V3.1 R3.0% · x2)",
        "",
        "| Phương án điểm vào lệnh | Lệnh | WR | `$771` CAGR / DD / Cal / Sh | IS / OOS `$771` | `$10k` CAGR / DD / Cal |",
        "|---|---:|---:|---|---|---|",
    ])
    for r in results["us_entries"]:
        m7, m10, mis, moo = r["us_771"], r["us_10k"], r["is_771"], r["oos_771"]
        md.append(
            f"| {r['name']} | `{m7['trades']}` | `{m7['wr_pct']:.1f}%` | `{m7['cagr_pct']:+.1f}%` / `{m7['max_dd_pct']:.1f}%` / `{m7['calmar']:.2f}` / `{m7['sharpe']:.2f}` | `{mis['ret_pct']:+.0f}%` / `{moo['ret_pct']:+.0f}%` | `{m10['cagr_pct']:+.1f}%` / `{m10['max_dd_pct']:.1f}%` / `{m10['calmar']:.2f}` |"
        )
    md.extend([
        "",
        "## 4. Tổng hợp Danh mục 3 Trụ (`$3,541.37` LIVE — V3.1 vs Các phương án Điểm vào lệnh mới)",
        "",
        "| Phương án | Liq | Không Rebal (End / CAGR / DD / Sh) | Rebal `30/40/30` (End / CAGR / DD / Cal / Sh) | Risk Parity 60D (End / DD / Cal) | IS / OOS `30/40/30` | Stress 2× Phí | 2-Slot `GC+SI` |",
        "|---|---:|---|---|---|---|---|---|",
    ])
    for p in results["portfolio_candidates"]:
        nr, r30, rp, is_, oo_, s2, gs = p["no_rebal"], p["rebal_30_40_30"], p["risk_parity_60d"], p["is_21_23"], p["oos_24_26"], p["stress_2x"], p["gcsi_25_26"]
        md.append(
            f"| **{p['name']}** | `{p['liqs']}` | `${nr['end_eq']:,.0f}` / `{nr['cagr_pct']:+.1f}%` / `{nr['max_dd_pct']:.1f}%` / `{nr['sharpe']:.2f}` | `${r30['end_eq']:,.0f}` / `{r30['cagr_pct']:+.1f}%` / `{r30['max_dd_pct']:.1f}%` / `{r30['calmar']:.2f}` / `{r30['sharpe']:.2f}` | `${rp['end_eq']:,.0f}` / `{rp['max_dd_pct']:.1f}%` / `{rp['calmar']:.2f}` | `{is_['ret_pct']:+.0f}%` / `{oo_['ret_pct']:+.0f}%` | `${s2['end_eq']:,.0f}` (`{s2['cagr_pct']:+.1f}%`) | `${gs['end_eq']:,.0f}` (`Cal {gs['calmar']:.2f}`) |"
        )

    with open(OUT_DIR / "entry_points_study.md", "w", encoding="utf-8") as f:
        f.write("\n".join(md))
    print("\nSaved permanent outputs to backend/benchmarks/entry_points_study.{md,json}")


if __name__ == "__main__":
    main()
