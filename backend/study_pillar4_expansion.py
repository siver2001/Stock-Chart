"""
V3.5 Research Study: Uncorrelated Alpha Expansion (Exness US Bear Index SHORT & Pillar #4 Forex/Oil)
====================================================================================================
Strictly zero-lookahead 6-year (2021-2026) IS/OOS + 2x Fees stress test comparing:
  1. US Stocks Pillar (Exness 104) LONG-only V3.4 vs LONG + Death-Cross Core Index SHORT (QQQ/SPY -> USTEC/US500)
  2. Pillar #4 Macro Trend on Exness (USDJPY, EURUSD, GBPUSD, AUDUSD, CL=F Oil 1D 2-Way Trend Following)
     + Correlation matrix vs Gold, Crypto, US Stocks + 4-Pillar Portfolio impact + Exness weekly trade cadence.

Outputs:
  - backend/benchmarks/pillar4_expansion_study.md
  - backend/benchmarks/pillar4_expansion_study.json
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
import pandas as pd

BACKEND_DIR = Path(__file__).resolve().parent
OUT_DIR = BACKEND_DIR / "benchmarks"
CACHE_FILE = OUT_DIR / "cache" / "pillar4_macro_1d.json"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import bot_engine  # noqa: E402
import benchmark_strategies as bs  # noqa: E402
import study_entry_points as sep  # noqa: E402
import study_exit_points as sxp  # noqa: E402
import study_stop_loss as ssl  # noqa: E402
from data_provider import fetch_ohlcv  # noqa: E402
from indicators import attach_all_indicators  # noqa: E402


MACRO_UNIVERSE = {
    "USDJPY": "USDJPY=X",
    "EURUSD": "EURUSD=X",
    "GBPUSD": "GBPUSD=X",
    "AUDUSD": "AUDUSD=X",
    "USOIL": "CL=F",
}


def load_macro_1d_cache(refresh: bool = False) -> Dict[str, List[Dict[str, Any]]]:
    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    if (not refresh) and CACHE_FILE.exists():
        try:
            data = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("_verified_real") is True and len(data.get("symbols") or {}) >= 4:
                return data["symbols"]
        except Exception:
            pass
    out: Dict[str, List[Dict[str, Any]]] = {}
    for sym, y_tk in MACRO_UNIVERSE.items():
        df, origin = fetch_ohlcv(y_tk, start_date="2020-01-01", end_date="2026-12-31", interval="1D", bypass_cache=True)
        if df is not None and len(df) >= 200 and "demo" not in str(origin or "").lower():
            rows = []
            for _, r in df.iterrows():
                rows.append({
                    "timestamp": int(r["timestamp"]),
                    "open": float(r["open"]),
                    "high": float(r["high"]),
                    "low": float(r["low"]),
                    "close": float(r["close"]),
                    "volume": float(r.get("volume") or 0.0),
                })
            out[sym] = rows
    if len(out) < 4:
        raise RuntimeError(f"Failed to fetch real Yahoo Macro 1D data (only got {list(out.keys())}). Needs outbound network!")
    CACHE_FILE.write_text(json.dumps({"_verified_real": True, "symbols": out}), encoding="utf-8")
    return out


def sim_us_bear_index_short(
    us_prep: Dict[str, Dict[str, Any]],
    spy_reg: Dict[int, Dict[str, Any]],
    cap: float,
    sy: int,
    ey: int,
    fee_mult: float = 1.0,
) -> Tuple[Dict[str, float], List[Dict[str, Any]]]:
    """
    Simulates V3.4 US Stocks Exness-104 LONG + Death-Cross Bear Index SHORT (QQQ/SPY -> USTEC/US500 on Exness)
    using exact bot_engine rules: SPY Death-Cross + not spy_bull + ST == -1 + Close < EMA50 + KER10 >= 0.25,
    Risk 1.8%, x2 lev, SL 2.5*ATR, BE+0.15R@+1.5R, Trail 3.0*ATR, exit when Death-Cross ends or ST flips +1.
    """
    # Baseline V3.4 US LONG curve & trades
    du_base, tu_base, _ = ssl.sim_us_sl(us_prep, spy_reg, cap, sy, ey, True, {}, fee_mult=fee_mult)

    # Simulate Bear Index SHORT overlay on QQQ & SPY independently (since LONG is blocked during SPY bear anyway!)
    short_syms = [s for s in ("QQQ", "SPY") if s in us_prep]
    if not short_syms:
        return du_base, tu_base

    # Collect sorted union of trading timestamps
    ts_maps = {s: {int(tt): ii for ii, tt in enumerate(us_prep[s]["ts"])} for s in short_syms}
    all_ts = sorted({int(t) for s in short_syms for t in us_prep[s]["ts"]})
    # Precompute daily PnL overlay from Bear Index SHORT (scaled to baseline equity at entry)
    eq_map = dict(du_base)
    fee_side = 0.0004 * fee_mult
    open_s: Dict[str, Dict[str, Any]] = {}
    short_trades: List[Dict[str, Any]] = []
    cum_short_pnl = 0.0
    daily_short_pnl: Dict[str, float] = {}

    for t in all_ts:
        yr = bs._year_of(t)
        if yr < sy or yr > ey:
            continue
        dstr = bs._date_str(t)
        cur_base_eq = float(eq_map.get(dstr, cap))
        eq_now = max(100.0, cur_base_eq + cum_short_pnl)
        reg = spy_reg.get(t, {})
        is_dc = bool(reg.get("is_death_cross", False)) and (not bool(reg.get("is_bull", True)))

        # Manage open shorts
        for sym in list(open_s.keys()):
            d = us_prep[sym]
            idx = ts_maps[sym].get(t)
            if idx is None:
                continue
            p = open_s[sym]
            bh, bl, bc = float(d["h"][idx]), float(d["l"][idx]), float(d["c"][idx])
            atr = float(d["atr"][idx])
            p["last"] = bc
            if bl < p["best"]:
                p["best"] = bl
            # Hard SL check first
            if bh >= p["sl"]:
                xp = p["sl"]
                net = (p["entry"] - xp) * p["qty"] - p["fee"] - abs(xp * p["qty"]) * fee_side
                cum_short_pnl += net
                short_trades.append({"sym": sym, "side": "SHORT", "kind": "TR", "close_year": yr, "pnl_usd": net, "reason": "HARD_SL"})
                del open_s[sym]
                continue
            # Regime exit or ST flip +1
            st_v = int(d["st"][idx]) if "st" in d else 0
            if (not is_dc) or st_v == 1:
                xp = bc
                net = (p["entry"] - xp) * p["qty"] - p["fee"] - abs(xp * p["qty"]) * fee_side
                cum_short_pnl += net
                short_trades.append({"sym": sym, "side": "SHORT", "kind": "TR", "close_year": yr, "pnl_usd": net, "reason": "REGIME_EXIT"})
                del open_s[sym]
                continue
            # BE +0.15R @ +1.5R and Chandelier Trail 3.0xATR
            r_now = (p["entry"] - p["best"]) / max(p["sd"], 1e-9)
            if (not p["be"]) and r_now >= 1.5:
                p["be"] = True
                p["sl"] = min(p["sl"], p["entry"] - 0.15 * p["sd"])
            if atr > 0:
                tr_sl = p["best"] + 3.0 * atr
                if tr_sl < p["sl"]:
                    p["sl"] = tr_sl

        # New SHORT entries when SPY Death-Cross active
        if is_dc and len(open_s) < 2:
            for sym in short_syms:
                if sym in open_s or len(open_s) >= 2:
                    continue
                d = us_prep[sym]
                idx = ts_maps[sym].get(t)
                if idx is None or idx < 50:
                    continue
                st_v = int(d["st"][idx]) if "st" in d else 0
                c_v = float(d["c"][idx])
                e50_v = float(d["ema50"][idx]) if "ema50" in d else c_v
                atr_v = float(d["atr"][idx])
                ker_v = float(d["ker10"][idx]) if "ker10" in d else bot_engine._calc_kaufman_er_at(d["c"], idx, period=10)
                if st_v == -1 and c_v < e50_v and ker_v >= 0.25 and atr_v > 0:
                    sd = 2.5 * atr_v
                    risk_usd = eq_now * 0.018
                    qty = min(risk_usd / sd, (eq_now * 1.0) / c_v)
                    if qty <= 0:
                        continue
                    open_s[sym] = {
                        "entry": c_v, "best": c_v, "last": c_v, "qty": qty, "sd": sd,
                        "sl": c_v + sd, "be": False, "fee": abs(c_v * qty) * fee_side,
                    }

        upnl = sum((p["entry"] - p["last"]) * p["qty"] - p["fee"] for p in open_s.values())
        daily_short_pnl[dstr] = cum_short_pnl + upnl

    comb_curve: Dict[str, float] = {}
    last_s = 0.0
    for dstr in sorted(du_base.keys()):
        if dstr in daily_short_pnl:
            last_s = daily_short_pnl[dstr]
        comb_curve[dstr] = max(10.0, float(du_base[dstr]) + last_s)
    return comb_curve, tu_base + short_trades


def sim_macro_pillar4(
    macro_raw: Dict[str, List[Dict[str, Any]]],
    cap: float,
    sy: int,
    ey: int,
    risk_pct: float = 2.0,
    max_lev: float = 6.0,
    sl_atr: float = 2.5,
    trail_atr: float = 3.5,
    fee_mult: float = 1.0,
) -> Tuple[Dict[str, float], List[Dict[str, Any]]]:
    """
    Clean 2-Way Trend Following on Exness Forex Majors + WTI Oil (1D):
    - Entry LONG: SuperTrend flip +1 (or EMA20 pullback bounce while ST==+1 & Close>EMA50>EMA140) + KER10>=0.25 + ADX>=20
    - Entry SHORT: Symmetric mirror (ST==-1 & Close<EMA50<EMA140 + KER10>=0.25 + ADX>=20)
    - Stop Loss: 2.5x ATR | Stepping-Stone +1R->-0.4R | BE +0.15R@+1.5R | Chandelier Trail 3.5xATR | Exit on ST flip
    - Realistic Exness spread + overnight swap cost (fee_side=0.00025 + swap 0.00005/day)
    """
    prepped: Dict[str, Dict[str, Any]] = {}
    for sym, rows in macro_raw.items():
        df = attach_all_indicators(pd.DataFrame(rows))
        c = df["close"].to_numpy(dtype=float)
        h = df["high"].to_numpy(dtype=float)
        l = df["low"].to_numpy(dtype=float)
        o = df["open"].to_numpy(dtype=float)
        ts = df["timestamp"].to_numpy(dtype=np.int64)
        e20 = pd.Series(c).ewm(span=20, adjust=False).mean().to_numpy(dtype=float)
        e50 = pd.Series(c).ewm(span=50, adjust=False).mean().to_numpy(dtype=float)
        e140 = pd.Series(c).ewm(span=140, adjust=False).mean().to_numpy(dtype=float)
        tr = np.maximum(h - l, np.maximum(np.abs(h - np.roll(c, 1)), np.abs(l - np.roll(c, 1))))
        tr[0] = h[0] - l[0]
        atr = pd.Series(tr).ewm(alpha=1.0 / 14.0, adjust=False).mean().to_numpy(dtype=float)
        st = df["st_trend"].fillna(0).to_numpy(dtype=int)
        adx = df["adx"].fillna(0).to_numpy(dtype=float)
        prepped[sym] = {
            "ts": ts, "ts_map": {int(t): i for i, t in enumerate(ts)},
            "o": o, "h": h, "l": l, "c": c, "e20": e20, "e50": e50, "e140": e140,
            "atr": atr, "st": st, "adx": adx,
        }

    all_ts = sorted({int(t) for d in prepped.values() for t in d["ts"]})
    eq = float(cap)
    open_pos: Dict[str, Dict[str, Any]] = {}
    trades: List[Dict[str, Any]] = []
    deq: Dict[str, float] = {}
    cd_until: Dict[str, int] = {}
    fee_side = 0.00025 * fee_mult
    swap_day = 0.00005 * fee_mult

    for t in all_ts:
        yr = bs._year_of(t)
        if yr < sy or yr > ey:
            continue
        dstr = bs._date_str(t)

        # 1. Manage open positions (SL before TP/Exit)
        for sym in list(open_pos.keys()):
            d = prepped[sym]
            idx = d["ts_map"].get(t)
            if idx is None:
                continue
            p = open_pos[sym]
            bh, bl, bc = float(d["h"][idx]), float(d["l"][idx]), float(d["c"][idx])
            atr = float(d["atr"][idx])
            st = int(d["st"][idx])
            p["last"] = bc
            p["swap"] += abs(bc * p["qty"]) * swap_day
            is_l = p["side"] == "LONG"

            if (is_l and bl <= p["sl"]) or ((not is_l) and bh >= p["sl"]):
                xp = p["sl"]
                gross = ((xp - p["entry"]) if is_l else (p["entry"] - xp)) * p["qty"]
                net = gross - p["fee"] - abs(xp * p["qty"]) * fee_side - p["swap"]
                eq = max(10.0, eq + net)
                trades.append({"sym": sym, "side": p["side"], "kind": "TR", "close_year": yr, "pnl_usd": net, "reason": "HARD_SL"})
                if net < 0:
                    cd_until[sym] = t + 2 * 86_400_000
                del open_pos[sym]
                continue

            if (is_l and bh > p["best"]) or ((not is_l) and bl < p["best"]):
                p["best"] = bh if is_l else bl

            # Trend reversal exit
            if (is_l and st == -1) or ((not is_l) and st == 1):
                xp = bc
                gross = ((xp - p["entry"]) if is_l else (p["entry"] - xp)) * p["qty"]
                net = gross - p["fee"] - abs(xp * p["qty"]) * fee_side - p["swap"]
                eq = max(10.0, eq + net)
                trades.append({"sym": sym, "side": p["side"], "kind": "TR", "close_year": yr, "pnl_usd": net, "reason": "ST_EXIT"})
                del open_pos[sym]
                continue

            # Stepping-Stone SL (+1.0R -> -0.40R), BE (+1.5R -> +0.15R), Chandelier Trail
            r_now = ((p["best"] - p["entry"]) if is_l else (p["entry"] - p["best"])) / max(p["sd"], 1e-9)
            if (not p["be"]) and r_now >= 1.5:
                p["be"] = True
                p["stepped"] = True
                new_sl = (p["entry"] + 0.15 * p["sd"]) if is_l else (p["entry"] - 0.15 * p["sd"])
                p["sl"] = max(p["sl"], new_sl) if is_l else min(p["sl"], new_sl)
            elif (not p["stepped"]) and r_now >= 1.0:
                p["stepped"] = True
                new_sl = (p["entry"] - 0.40 * p["sd"]) if is_l else (p["entry"] + 0.40 * p["sd"])
                p["sl"] = max(p["sl"], new_sl) if is_l else min(p["sl"], new_sl)

            if atr > 0 and r_now >= 1.5:
                tr_sl = (p["best"] - trail_atr * atr) if is_l else (p["best"] + trail_atr * atr)
                p["sl"] = max(p["sl"], tr_sl) if is_l else min(p["sl"], tr_sl)

        # 2. Entries (max 3 concurrent slots)
        if len(open_pos) < 3:
            for sym, d in prepped.items():
                if sym in open_pos or len(open_pos) >= 3:
                    continue
                if t < cd_until.get(sym, 0):
                    continue
                idx = d["ts_map"].get(t)
                if idx is None or idx < 150:
                    continue
                c_v, c_prev = float(d["c"][idx]), float(d["c"][idx - 1])
                h_v, l_v = float(d["h"][idx]), float(d["l"][idx])
                e20_v, e20_p = float(d["e20"][idx]), float(d["e20"][idx - 1])
                e50_v, e140_v = float(d["e50"][idx]), float(d["e140"][idx])
                atr_v = float(d["atr"][idx])
                st_now, st_prev = int(d["st"][idx]), int(d["st"][idx - 1])
                adx_v = float(d["adx"][idx])
                if atr_v <= 0 or adx_v < 20.0:
                    continue
                ker_v = bot_engine._calc_kaufman_er_at(d["c"], idx, period=10)
                if ker_v < 0.25:
                    continue

                side = None
                if st_now == 1 and c_v > e50_v and e50_v > e140_v:
                    if st_prev == -1 or (l_v <= e20_v and c_v > e20_v and c_prev <= e20_p):
                        if (c_v - e20_v) / atr_v <= 2.5:
                            side = "LONG"
                elif st_now == -1 and c_v < e50_v and e50_v < e140_v:
                    if st_prev == 1 or (h_v >= e20_v and c_v < e20_v and c_prev >= e20_p):
                        if (e20_v - c_v) / atr_v <= 2.5:
                            side = "SHORT"

                if not side:
                    continue
                sd = sl_atr * atr_v
                risk_usd = eq * (risk_pct / 100.0)
                max_notl = eq * (max_lev / 3.0)
                qty = min(risk_usd / sd, max_notl / c_v)
                if qty <= 0:
                    continue
                sl_px = (c_v - sd) if side == "LONG" else (c_v + sd)
                open_pos[sym] = {
                    "side": side, "entry": c_v, "best": c_v, "last": c_v, "qty": qty, "sd": sd,
                    "sl": sl_px, "be": False, "stepped": False, "fee": abs(c_v * qty) * fee_side, "swap": 0.0,
                }

        upnl = sum((((p["last"] - p["entry"]) if p["side"] == "LONG" else (p["entry"] - p["last"])) * p["qty"] - p["fee"] - p["swap"]) for p in open_pos.values())
        deq[dstr] = max(10.0, eq + upnl)

    return deq, trades


def daily_returns_corr(curves: Dict[str, Dict[str, float]]) -> Dict[str, Dict[str, float]]:
    df = pd.DataFrame({k: pd.Series(v) for k, v in curves.items()}).sort_index().ffill().dropna()
    rets = df.pct_change().dropna()
    corr = rets.corr().round(3)
    return {k: {k2: float(corr.loc[k, k2]) for k2 in corr.columns} for k in corr.index}


def _sim_n_pillar_rebal(
    cap_total: float,
    pts: List[Tuple[float, Dict[str, float]]],
    weights: Tuple[float, ...] | None,
    inv_vol_60d: bool = False,
) -> Dict[str, float]:
    """Generic N-pillar monthly rebalance / 60D inverse-vol Risk Parity simulator (handles 3 or 4+ pillars)."""
    k = len(pts)
    df = pd.DataFrame({i: pd.Series(c) for i, (_, c) in enumerate(pts)}).sort_index().ffill().dropna()
    dates = list(df.index)
    arr = df.to_numpy(dtype=float)
    rets = np.zeros_like(arr)
    rets[1:] = (arr[1:] / np.maximum(arr[:-1], 1e-9)) - 1.0
    w_base = np.array(weights if weights is not None else ([1.0 / k] * k), dtype=float)
    w_base = w_base / w_base.sum()
    w_cur = w_base.copy()
    eq = float(cap_total)
    out: Dict[str, float] = {}
    prev_ym = ""
    for i, dstr in enumerate(dates):
        ym = str(dstr)[:7]
        if i > 0 and ym != prev_ym:
            if inv_vol_60d and i >= 60:
                vols = np.std(rets[i - 60 : i], axis=0) * np.sqrt(252.0)
                inv_v = 1.0 / np.maximum(vols, 0.05)
                w_cur = inv_v / inv_v.sum()
            else:
                w_cur = w_base.copy()
        if i > 0:
            p_ret = float(np.dot(w_cur, rets[i]))
            eq = max(10.0, eq * (1.0 + p_ret))
            grown = w_cur * (1.0 + rets[i])
            s_g = float(grown.sum())
            if s_g > 1e-9:
                w_cur = grown / s_g
        out[str(dstr)] = eq
        prev_ym = ym
    return out


def main() -> None:
    print("[1/4] Loading V3.4 baseline market cache + Macro Forex/Oil 1D data...")
    gd, cd, ud = bs.ensure_market_cache(bs.DEFAULT_CACHE_DIR, refresh=False)
    md, fd = bs.ensure_v3_aux_cache(bs.DEFAULT_CACHE_DIR, list(cd["symbols"].keys()), refresh=False)
    macro_raw = load_macro_1d_cache(refresh=False)

    paxg = {"XAUUSD": bs.prepare_gold_symbol("XAUUSD", gd["PAXG_4h"], gd["PAXG_1D"], macro_data=md)}
    sep._enrich_gold(paxg, {"XAUUSD": gd["PAXG_4h"]}, {"XAUUSD": gd["PAXG_1D"]})
    sxp.enrich_exit_features(paxg); ssl.enrich_sl_features(paxg)

    c_cat = bot_engine.STRATEGY_CATALOG["bot_crypto_1d_supertrend"]
    v34_cfg = {
        "sl_l_tr": float(c_cat["long_sl_atr_mult"]),
        "sl_l_mr": float(c_cat["mr_long_sl_atr_mult"]),
        "sl_s_tr": float(c_cat["short_sl_atr_mult"]),
        "step_trig_l": float(c_cat["step_sl_trigger_r"]),
        "step_new_loss_l": float(c_cat["step_sl_loss_r"]),
        "step_trig_s": float(c_cat["short_step_sl_trigger_r"]),
        "step_new_loss_s": float(c_cat["short_step_sl_loss_r"]),
    }
    crypto_prep, btc_reg, btc_vol10 = bs.prepare_crypto_universe(cd["symbols"], funding_data=fd)
    sep._enrich_crypto(crypto_prep, cd["symbols"]); sxp.enrich_exit_features(crypto_prep); ssl.enrich_sl_features(crypto_prep)

    us_prep, spy_reg = bs.prepare_us_universe(ud["symbols"])
    sep._enrich_us(us_prep, ud["symbols"]); sxp.enrich_exit_features(us_prep); ssl.enrich_sl_features(us_prep)

    print("[2/4] Running V3.4 Baseline + US Bear Index SHORT + Pillar #4 Macro Forex/Oil (2021-2026)...")
    dg, tg, _ = ssl.sim_gold_sl(paxg, 1250.0, 2021, 2026, True, {})
    dc, tc, _ = ssl.sim_crypto_sl(crypto_prep, btc_reg, btc_vol10, 1520.39, 2021, 2026, v34_cfg)
    du_base, tu_base, _ = ssl.sim_us_sl(us_prep, spy_reg, 770.98, 2021, 2026, True, {})
    du_both, tu_both = sim_us_bear_index_short(us_prep, spy_reg, 770.98, 2021, 2026, fee_mult=1.0)
    du_both_2x, tu_both_2x = sim_us_bear_index_short(us_prep, spy_reg, 770.98, 2021, 2026, fee_mult=2.0)

    dm, tm = sim_macro_pillar4(macro_raw, 1000.0, 2021, 2026, risk_pct=2.0, max_lev=6.0, fee_mult=1.0)
    dm_2x, tm_2x = sim_macro_pillar4(macro_raw, 1000.0, 2021, 2026, risk_pct=2.0, max_lev=6.0, fee_mult=2.0)
    dm_is, tm_is = sim_macro_pillar4(macro_raw, 1000.0, 2021, 2023, risk_pct=2.0, max_lev=6.0, fee_mult=1.0)
    dm_oos, tm_oos = sim_macro_pillar4(macro_raw, 1000.0, 2024, 2026, risk_pct=2.0, max_lev=6.0, fee_mult=1.0)

    m_us_base = bs.summarize_curve(770.98, du_base, tu_base, None, 252.0)
    m_us_both = bs.summarize_curve(770.98, du_both, tu_both, None, 252.0)
    m_us_both_2x = bs.summarize_curve(770.98, du_both_2x, tu_both_2x, None, 252.0)
    m_macro = bs.summarize_curve(1000.0, dm, tm, None, 252.0)
    m_macro_2x = bs.summarize_curve(1000.0, dm_2x, tm_2x, None, 252.0)
    m_macro_is = bs.summarize_curve(1000.0, dm_is, tm_is, None, 252.0)
    m_macro_oos = bs.summarize_curve(1000.0, dm_oos, tm_oos, None, 252.0)

    print("[3/4] Testing 3-Pillar vs 4-Pillar Portfolio (Rebalance & Risk Parity 60D) + Correlation Matrix...")
    CAP_TOTAL = 3541.37
    pts3 = [(1250.0, dg), (1520.39, dc), (770.98, du_base)]
    pts3_bear = [(1250.0, dg), (1520.39, dc), (770.98, du_both)]
    pts4 = [(1250.0, dg), (1520.39, dc), (770.98, du_base), (1000.0, dm)]

    c3_r30 = _sim_n_pillar_rebal(CAP_TOTAL, pts3, (0.30, 0.40, 0.30))
    c3b_r30 = _sim_n_pillar_rebal(CAP_TOTAL, pts3_bear, (0.30, 0.40, 0.30))
    c4_r25 = _sim_n_pillar_rebal(CAP_TOTAL, pts4, (0.25, 0.35, 0.20, 0.20))
    c3_rp = _sim_n_pillar_rebal(CAP_TOTAL, pts3, None, inv_vol_60d=True)
    c4_rp = _sim_n_pillar_rebal(CAP_TOTAL, pts4, None, inv_vol_60d=True)

    p3_r30 = bs.summarize_curve(CAP_TOTAL, c3_r30, tg + tc + tu_base, None, 365.0)
    p3b_r30 = bs.summarize_curve(CAP_TOTAL, c3b_r30, tg + tc + tu_both, None, 365.0)
    p4_r25 = bs.summarize_curve(CAP_TOTAL, c4_r25, tg + tc + tu_base + tm, None, 365.0)
    p3_rp = bs.summarize_curve(CAP_TOTAL, c3_rp, tg + tc + tu_base, None, 365.0)
    p4_rp = bs.summarize_curve(CAP_TOTAL, c4_rp, tg + tc + tu_base + tm, None, 365.0)

    corr = daily_returns_corr({"Gold": dg, "Crypto": dc, "US_Stocks": du_base, "Macro_FX_Oil": dm})

    # Also evaluate 2022 Bear year specifically for US LONG vs US LONG+SHORT
    u22_b = [t for t in tu_base if t.get("close_year") == 2022]
    u22_s = [t for t in tu_both if t.get("close_year") == 2022]
    s_only = [t for t in tu_both if t.get("side") == "SHORT"]

    lines = [
        "# Nghiên cứu Mở rộng Alpha Độc lập (V3.5 Research Study)",
        "",
        f"- **Thời điểm kiểm thử (UTC)**: `{datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}`",
        "- **Chuẩn kiểm định**: 6 năm `2021–2026`, Zero-Lookahead, IS (`2021–2023`) vs OOS (`2024–2026`), Stress `2×` Phí.",
        "",
        "## 1. Thử nghiệm A — Bật thêm SHORT Chỉ số Mỹ (`QQQ/SPY → USTEC/US500`) khi `SPY Death-Cross`",
        "",
        "| Cấu hình Trụ Cổ phiếu Mỹ (`$771` LIVE · 6Y) | Vốn cuối | CAGR/năm | Lệnh | Win Rate | PF | Max DD | Calmar | Sharpe |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        f"| **V3.4 LONG-Only (Hiện tại)** | `${m_us_base['end_eq']:,.0f}` | `{m_us_base['cagr_pct']:+.1f}%` | `{m_us_base['trades']}` | `{m_us_base['wr_pct']:.1f}%` | `{m_us_base['pf']:.2f}` | `{m_us_base['max_dd_pct']:.1f}%` | `{m_us_base['calmar']:.2f}` | `{m_us_base['sharpe']:.2f}` |",
        f"| **V3.4 + Bear Index SHORT (1× Phí)** | `${m_us_both['end_eq']:,.0f}` | `{m_us_both['cagr_pct']:+.1f}%` | `{m_us_both['trades']}` (`+{len(s_only)}S`) | `{m_us_both['wr_pct']:.1f}%` | `{m_us_both['pf']:.2f}` | `{m_us_both['max_dd_pct']:.1f}%` | `{m_us_both['calmar']:.2f}` | `{m_us_both['sharpe']:.2f}` |",
        f"| **V3.4 + Bear Index SHORT (2× Phí)** | `${m_us_both_2x['end_eq']:,.0f}` | `{m_us_both_2x['cagr_pct']:+.1f}%` | `{m_us_both_2x['trades']}` | `{m_us_both_2x['wr_pct']:.1f}%` | `{m_us_both_2x['pf']:.2f}` | `{m_us_both_2x['max_dd_pct']:.1f}%` | `{m_us_both_2x['calmar']:.2f}` | `{m_us_both_2x['sharpe']:.2f}` |",
        "",
        f"- **Số lệnh SHORT chỉ số trong 6 năm**: `{len(s_only)}` lệnh (năm 2022 tổng lệnh US: `{len(u22_b)} → {len(u22_s)}`).",
        "",
        "## 2. Thử nghiệm B — Trụ #4 Độc lập trên Exness: Forex Majors & Dầu WTI (`USDJPY, EURUSD, GBPUSD, AUDUSD, USOIL` · 1D)",
        "",
        "| Giai đoạn (`$1,000` giả định) | Vốn cuối | CAGR/năm | Lệnh (`L/wk`) | Win Rate | PF | Max DD | Calmar | Sharpe |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        f"| **6 năm Full (`2021–2026`, 1× Phí)** | `${m_macro['end_eq']:,.0f}` | `{m_macro['cagr_pct']:+.1f}%` | `{m_macro['trades']}` (`{m_macro['trades']/312.9:.2f}/wk`) | `{m_macro['wr_pct']:.1f}%` | `{m_macro['pf']:.2f}` | `{m_macro['max_dd_pct']:.1f}%` | `{m_macro['calmar']:.2f}` | `{m_macro['sharpe']:.2f}` |",
        f"| **6 năm Stress `2×` Phí** | `${m_macro_2x['end_eq']:,.0f}` | `{m_macro_2x['cagr_pct']:+.1f}%` | `{m_macro_2x['trades']}` | `{m_macro_2x['wr_pct']:.1f}%` | `{m_macro_2x['pf']:.2f}` | `{m_macro_2x['max_dd_pct']:.1f}%` | `{m_macro_2x['calmar']:.2f}` | `{m_macro_2x['sharpe']:.2f}` |",
        f"| **In-Sample (`2021–2023`)** | `${m_macro_is['end_eq']:,.0f}` | `{m_macro_is['cagr_pct']:+.1f}%` | `{m_macro_is['trades']}` | `{m_macro_is['wr_pct']:.1f}%` | `{m_macro_is['pf']:.2f}` | `{m_macro_is['max_dd_pct']:.1f}%` | `{m_macro_is['calmar']:.2f}` | `{m_macro_is['sharpe']:.2f}` |",
        f"| **Out-of-Sample (`2024–2026`)** | `${m_macro_oos['end_eq']:,.0f}` | `{m_macro_oos['cagr_pct']:+.1f}%` | `{m_macro_oos['trades']}` | `{m_macro_oos['wr_pct']:.1f}%` | `{m_macro_oos['pf']:.2f}` | `{m_macro_oos['max_dd_pct']:.1f}%` | `{m_macro_oos['calmar']:.2f}` | `{m_macro_oos['sharpe']:.2f}` |",
        "",
        "## 3. So sánh Danh mục Tổng (`$3,541.37` LIVE · 6 năm `2021–2026`)",
        "",
        "| Danh mục | Vốn cuối | CAGR/năm | Max DD | Calmar | Sharpe |",
        "|---|---:|---:|---:|---:|---:|",
        f"| **3 Trụ V3.4 chuẩn (`30/40/30` Rebal)** | `${p3_r30['end_eq']:,.0f}` | `{p3_r30['cagr_pct']:+.1f}%` | `{p3_r30['max_dd_pct']:.1f}%` | `{p3_r30['calmar']:.2f}` | `{p3_r30['sharpe']:.2f}` |",
        f"| **3 Trụ V3.4 + US Bear SHORT (`30/40/30`)** | `${p3b_r30['end_eq']:,.0f}` | `{p3b_r30['cagr_pct']:+.1f}%` | `{p3b_r30['max_dd_pct']:.1f}%` | `{p3b_r30['calmar']:.2f}` | `{p3b_r30['sharpe']:.2f}` |",
        f"| **4 Trụ + Macro FX/Oil (`25/35/20/20`)** | `${p4_r25['end_eq']:,.0f}` | `{p4_r25['cagr_pct']:+.1f}%` | `{p4_r25['max_dd_pct']:.1f}%` | `{p4_r25['calmar']:.2f}` | `{p4_r25['sharpe']:.2f}` |",
        f"| **3 Trụ V3.4 Risk Parity 60D** | `${p3_rp['end_eq']:,.0f}` | `{p3_rp['cagr_pct']:+.1f}%` | `{p3_rp['max_dd_pct']:.1f}%` | `{p3_rp['calmar']:.2f}` | `{p3_rp['sharpe']:.2f}` |",
        f"| **4 Trụ Risk Parity 60D** | `${p4_rp['end_eq']:,.0f}` | `{p4_rp['cagr_pct']:+.1f}%` | `{p4_rp['max_dd_pct']:.1f}%` | `{p4_rp['calmar']:.2f}` | `{p4_rp['sharpe']:.2f}` |",
        "",
        "## 4. Ma trận Tương quan Lợi nhuận Ngày",
        "",
        "| Trụ | Gold | Crypto | US_Stocks | Macro_FX_Oil |",
        "|---|---:|---:|---:|---:|",
    ]
    for k in ("Gold", "Crypto", "US_Stocks", "Macro_FX_Oil"):
        row = corr.get(k, {})
        lines.append(f"| **{k}** | `{row.get('Gold', 0):.3f}` | `{row.get('Crypto', 0):.3f}` | `{row.get('US_Stocks', 0):.3f}` | `{row.get('Macro_FX_Oil', 0):.3f}` |")

    md_text = "\n".join(lines)
    (OUT_DIR / "pillar4_expansion_study.md").write_text(md_text, encoding="utf-8")
    (OUT_DIR / "pillar4_expansion_study.json").write_text(
        json.dumps(
            {
                "us_base": m_us_base,
                "us_with_bear_short": m_us_both,
                "us_with_bear_short_2x": m_us_both_2x,
                "macro_pillar4": {"full": m_macro, "stress_2x": m_macro_2x, "is": m_macro_is, "oos": m_macro_oos},
                "portfolios": {
                    "p3_r30": p3_r30, "p3b_r30": p3b_r30, "p4_r25": p4_r25, "p3_rp": p3_rp, "p4_rp": p4_rp,
                },
                "correlation": corr,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print("\n" + md_text)


if __name__ == "__main__":
    main()
