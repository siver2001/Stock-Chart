"""
Priority #2 Institutional Quant Study — Uncorrelated Alpha Expansion & VN Exit Assistant (Rev 2)
================================================================================================
Exhaustive 6-year (2021-2026), Zero-Lookahead, Cross-Timezone-Exact, IS (2021-2023) vs OOS (2024-2026)
+ 2x Fees stress study testing:

  PART A — US Bear-Rally Fade SHORT Overlay (Connors/Quantpedia plateau across 5 configs vs V3.4 US)
  PART B — 14 Institutional Pillar #4 Candidates on Exness MT5 ($1,000 base & merged into V3.4 $3,541.37 LIVE):
    2A/2B. Forex Majors 2-Way Mean-Reversion (7 majors)
    3A/3B. JPY Carry Crosses Turtle Donchian 20/10 & 55/20 (5 JPY crosses)
    3C.    Commodities Energy/Copper Turtle 20/10 (USOIL, UKOIL, XNGUSD, COPPER)
    4A/4B/4C. Global Equity Indices 6-Asset (USTEC, US500, US30, DE40, JP225, UK100):
              2-Way MR, Dip-Buy LONG >MA200, and Dual-Engine (Donchian + Dip-Buy)
    5A/5B/5C. Non-US International Indices Only (DE40, JP225, UK100) — Geographic diversification
    6A.    Institutional CTA Managed Futures (16 Exness Macro: FX + JPY + Commod, TSMOM + Chandelier 3xATR)
    6B.    Cross-Sectional FX Momentum/Carry Rotation (12 Exness FX pairs, Long Top-2 / Short Bottom-2 weekly)
    6C.    All-Asset Exness CTA Managed Futures (All 22 Exness instruments: FX + Commod + Global Indices)
  PART C — Large-Sample VN Stock Holding Exit Assistant Benchmark (Top 45 Liquid VN Stocks, 2021-2026):
    Tests 8 exit engines (Current Profit-Protect, Pure Z1.5/TP20, Larry PrevHigh, EMA10,
    Chandelier 2.0/2.5/3.0xATR, BE-Lock + Chandelier 2.5xATR, and Hybrid Scale-50% + Chandelier 2.5xATR)
    under EXACT T+2.5 settlement + 0.40% VN round-trip fee & tax across 3 real setups:
      - Setup A: VN_SNIPER (Exact Bot #4: VNI>MA50 + C>MA100 + 5CB(20p)>=3 + OBV + Z<=-1.5)
      - Setup B: VN_PULLBACK_PRO (VNI>MA50 + C>MA100 + 5CB(20p)>=3 + OBV + Z<=-1.0)
      - Setup C: VN_TREND_5CB (VNI>MA50 + C>MA50 + 5CB>=4 + OBV)
    Includes both trade-level stats AND realistic 5-slot portfolio CAGR / Max DD / IS vs OOS!

Outputs:
  - backend/benchmarks/priority2_alpha_study.md
  - backend/benchmarks/priority2_alpha_study.json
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
CACHE_FILE = OUT_DIR / "cache" / "priority2_exness_1d.json"
VN50_CACHE_FILE = OUT_DIR / "cache" / "priority2_vn45_1d.json"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import bot_engine  # noqa: E402
import benchmark_strategies as bs  # noqa: E402
import study_entry_points as sep  # noqa: E402
import study_exit_points as sxp  # noqa: E402
import study_stop_loss as ssl  # noqa: E402
from data_provider import fetch_ohlcv  # noqa: E402
from indicators import attach_all_indicators  # noqa: E402


EXNESS_UNIVERSES = {
    "FX_MR": {
        "EURUSD": "EURUSD=X",
        "GBPUSD": "GBPUSD=X",
        "AUDUSD": "AUDUSD=X",
        "USDCAD": "USDCAD=X",
        "USDCHF": "USDCHF=X",
        "NZDUSD": "NZDUSD=X",
        "EURGBP": "EURGBP=X",
    },
    "FX_CARRY": {
        "USDJPY": "USDJPY=X",
        "EURJPY": "EURJPY=X",
        "GBPJPY": "GBPJPY=X",
        "AUDJPY": "AUDJPY=X",
        "CADJPY": "CADJPY=X",
    },
    "COMMOD": {
        "USOIL": "CL=F",
        "UKOIL": "BZ=F",
        "XNGUSD": "NG=F",
        "COPPER": "HG=F",
    },
    "INDICES_US": {
        "USTEC": "^NDX",
        "US500": "^GSPC",
        "US30": "^DJI",
    },
    "INDICES_INTL": {
        "DE40": "^GDAXI",
        "JP225": "^N225",
        "UK100": "^FTSE",
    },
}

# 45 liquid HOSE/HNX leaders (VN30 + top VNMidcap liquid stocks across Banking, Brokerage, Steel, Tech, Retail, Oil, Chemicals, Industrial)
VN_LIQUID_45 = [
    "VNINDEX",
    "SSI", "VCI", "HCM", "VND", "FTS", "BSI", "VIX",
    "MBB", "TCB", "CTG", "BID", "ACB", "VPB", "STB", "VIB", "HDB", "TPB", "LPB", "VCB",
    "HPG", "HSG", "NKG",
    "FPT", "MWG", "DGW", "FRT", "PNJ", "MSN", "VNM",
    "VHM", "KDH", "NLG", "DXG", "DIG", "PDR", "KBC", "SZC", "IDC",
    "GMD", "HAH", "PVT", "PVD", "PVS", "GAS", "DGC", "DCM", "DPM", "REE", "PC1",
]


def _df_to_rows(df: pd.DataFrame) -> List[Dict[str, Any]]:
    return [
        {
            "timestamp": int(r["timestamp"]),
            "open": float(r["open"]),
            "high": float(r["high"]),
            "low": float(r["low"]),
            "close": float(r["close"]),
            "volume": float(r.get("volume") or 0.0),
        }
        for _, r in df.iterrows()
    ]


def load_exness_1d_cache(refresh: bool = False) -> Dict[str, List[Dict[str, Any]]]:
    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    if (not refresh) and CACHE_FILE.exists():
        try:
            d = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
            if isinstance(d, dict) and d.get("_verified_real") is True and len(d.get("symbols") or {}) >= 18:
                return d["symbols"]
        except Exception:
            pass
    all_pairs: Dict[str, str] = {}
    for grp in EXNESS_UNIVERSES.values():
        all_pairs.update(grp)
    out: Dict[str, List[Dict[str, Any]]] = {}
    for sym, y_tk in all_pairs.items():
        try:
            df, origin = fetch_ohlcv(y_tk, start_date="2020-01-01", end_date="2026-12-31", interval="1D", bypass_cache=True)
            if df is not None and len(df) >= 250 and "demo" not in str(origin or "").lower():
                out[sym] = _df_to_rows(df)
        except Exception:
            pass
    if len(out) < 16:
        raise RuntimeError(f"Only fetched {len(out)} real Exness assets. Needs outbound network!")
    CACHE_FILE.write_text(json.dumps({"_verified_real": True, "symbols": out}), encoding="utf-8")
    return out


def load_vn45_1d_cache(refresh: bool = False) -> Dict[str, List[Dict[str, Any]]]:
    VN50_CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    if (not refresh) and VN50_CACHE_FILE.exists():
        try:
            d = json.loads(VN50_CACHE_FILE.read_text(encoding="utf-8"))
            if isinstance(d, dict) and d.get("_verified_real") is True and len(d.get("symbols") or {}) >= 35:
                return d["symbols"]
        except Exception:
            pass
    # Reuse already cached 19 VN stocks first to save time!
    existing: Dict[str, List[Dict[str, Any]]] = {}
    old_cache = OUT_DIR / "cache" / "priority2_vn_1d.json"
    if old_cache.exists():
        try:
            od = json.loads(old_cache.read_text(encoding="utf-8"))
            if isinstance(od, dict) and od.get("_verified_real") is True:
                existing = dict(od.get("symbols") or {})
        except Exception:
            pass
    out = dict(existing)
    for sym in VN_LIQUID_45:
        if sym in out and len(out[sym]) >= 250:
            continue
        try:
            df, origin = fetch_ohlcv(sym, start_date="2020-01-01", end_date="2026-12-31", interval="1D", bypass_cache=True)
            if df is not None and len(df) >= 250 and "demo" not in str(origin or "").lower():
                out[sym] = _df_to_rows(df)
        except Exception:
            pass
    if len(out) < 30:
        raise RuntimeError(f"Only fetched {len(out)} real VN stocks. Needs outbound network for VNDIRECT!")
    VN50_CACHE_FILE.write_text(json.dumps({"_verified_real": True, "symbols": out}), encoding="utf-8")
    return out


def _prep_asset_1d(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    df = pd.DataFrame(rows).sort_values("timestamp").drop_duplicates("timestamp").reset_index(drop=True)
    # Normalize by calendar date (YYYY-MM-DD) so cross-timezone assets (Tokyo/Frankfurt/London/NY) align cleanly!
    df["dstr"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True).dt.strftime("%Y-%m-%d")
    df = df.drop_duplicates("dstr", keep="last").reset_index(drop=True)

    c = df["close"].to_numpy(dtype=float)
    h = df["high"].to_numpy(dtype=float)
    l = df["low"].to_numpy(dtype=float)
    o = df["open"].to_numpy(dtype=float)
    v = df["volume"].to_numpy(dtype=float)
    ts = df["timestamp"].to_numpy(dtype=np.int64)
    dates = list(df["dstr"].astype(str))
    n = len(df)
    cs = pd.Series(c)
    hs = pd.Series(h)
    ls = pd.Series(l)
    tr = np.maximum(h - l, np.maximum(np.abs(h - np.roll(c, 1)), np.abs(l - np.roll(c, 1))))
    tr[0] = h[0] - l[0]
    atr = pd.Series(tr).ewm(alpha=1.0 / 14.0, adjust=False).mean().to_numpy(dtype=float)
    delta = cs.diff()
    g2 = delta.clip(lower=0).ewm(alpha=0.5, adjust=False).mean()
    l2 = (-delta.clip(upper=0)).ewm(alpha=0.5, adjust=False).mean().replace(0, 1e-12)
    rsi2 = (100.0 - 100.0 / (1.0 + g2 / l2)).fillna(50.0).to_numpy(dtype=float)
    ibs = (c - l) / np.maximum(h - l, 1e-9)
    ema4 = cs.ewm(span=4, adjust=False).mean().to_numpy(dtype=float)
    ema5 = cs.ewm(span=5, adjust=False).mean().to_numpy(dtype=float)
    ema20 = cs.ewm(span=20, adjust=False).mean().to_numpy(dtype=float)
    ema50 = cs.ewm(span=50, adjust=False).mean().to_numpy(dtype=float)
    ma200 = cs.rolling(200, min_periods=120).mean().bfill().to_numpy(dtype=float)
    don_h20 = hs.shift(1).rolling(20, min_periods=20).max().to_numpy(dtype=float)
    don_l20 = ls.shift(1).rolling(20, min_periods=20).min().to_numpy(dtype=float)
    don_h55 = hs.shift(1).rolling(55, min_periods=55).max().to_numpy(dtype=float)
    don_l55 = ls.shift(1).rolling(55, min_periods=55).min().to_numpy(dtype=float)
    don_h10 = hs.shift(1).rolling(10, min_periods=10).max().to_numpy(dtype=float)
    don_l10 = ls.shift(1).rolling(10, min_periods=10).min().to_numpy(dtype=float)
    ret20 = (cs / cs.shift(20) - 1.0).fillna(0.0).to_numpy(dtype=float)
    ret60 = (cs / cs.shift(60) - 1.0).fillna(0.0).to_numpy(dtype=float)
    ret120 = (cs / cs.shift(120) - 1.0).fillna(0.0).to_numpy(dtype=float)
    vol20 = (cs.pct_change().rolling(20, min_periods=15).std() * np.sqrt(252.0)).fillna(0.15).to_numpy(dtype=float)
    return {
        "ts": ts,
        "dates": dates,
        "date_map": {d: i for i, d in enumerate(dates)},
        "o": o, "h": h, "l": l, "c": c, "v": v, "atr": atr, "rsi2": rsi2, "ibs": ibs,
        "ema4": ema4, "ema5": ema5, "ema20": ema20, "ema50": ema50, "ma200": ma200,
        "don_h20": don_h20, "don_l20": don_l20, "don_h55": don_h55, "don_l55": don_l55,
        "don_h10": don_h10, "don_l10": don_l10,
        "ret20": ret20, "ret60": ret60, "ret120": ret120, "vol20": vol20,
        "n": n,
    }


def _sim_n_pillar_rebal(
    init_total: float,
    curves: List[Tuple[float, Dict[str, float]]],
    weights: Optional[Tuple[float, ...]] = None,
    inv_vol_60d: bool = False,
) -> Dict[str, float]:
    """Exact parity with bs.simulate_monthly_rebalance generalized to N pillars."""
    all_dates = sorted({d for _, c in curves for d in c.keys()})
    n_p = len(curves)
    vals = np.zeros((len(all_dates), n_p), dtype=float)
    last_v = [float(ic) for ic, _ in curves]
    for i, dt in enumerate(all_dates):
        for k, (_, c) in enumerate(curves):
            if dt in c:
                last_v[k] = float(c[dt])
            vals[i, k] = last_v[k]
    rets = np.zeros_like(vals)
    rets[1:] = (vals[1:] / np.maximum(vals[:-1], 1e-9)) - 1.0

    w_base = np.array(weights if weights is not None else ([1.0 / n_p] * n_p), dtype=float)
    w_base = w_base / np.sum(w_base)
    w_cur = w_base.copy()
    lo_clip = 0.15 if n_p == 3 else 0.10
    hi_clip = 0.55 if n_p == 3 else 0.50
    eq = float(init_total)
    out: Dict[str, float] = {}
    prev_ym = ""
    for i, dt in enumerate(all_dates):
        ym = dt[:7]
        if i > 0 and ym != prev_ym:
            if inv_vol_60d and i >= 60:
                vols = np.array([max(float(np.std(rets[i - 60: i, k])) * math.sqrt(365.0), 0.08) for k in range(n_p)])
                inv = 1.0 / vols
                rw = np.clip(inv / np.sum(inv), lo_clip, hi_clip)
                w_cur = rw / np.sum(rw)
            elif weights is not None:
                w_cur = w_base.copy()
        prev_ym = ym
        p_ret = float(np.dot(w_cur, rets[i]))
        eq = max(10.0, eq * (1.0 + p_ret))
        out[dt] = eq
    return out


# ---------------------------------------------------------------------------
# PART A — ENGINE 1: US Bear-Rally Fade SHORT Overlay
# ---------------------------------------------------------------------------
def sim_us_bear_rally_fade(
    us_prep: Dict[str, Dict[str, Any]],
    spy_reg: Dict[int, Dict[str, Any]],
    cap: float,
    sy: int,
    ey: int,
    rsi_th: float = 85.0,
    ibs_th: float = 0.70,
    exit_mode: str = "PREV_LOW",
    require_dc: bool = False,
    fee_mult: float = 1.0,
) -> Tuple[Dict[str, float], List[Dict[str, Any]]]:
    du_base, tu_base, _ = ssl.sim_us_sl(us_prep, spy_reg, cap, sy, ey, True, {}, fee_mult=fee_mult)
    short_syms = [s for s in ("QQQ", "SPY") if s in us_prep]
    ts_maps = {s: {int(tt): ii for ii, tt in enumerate(us_prep[s]["ts"])} for s in short_syms}
    all_ts = sorted({int(t) for s in short_syms for t in us_prep[s]["ts"]})
    fee_side = 0.0004 * fee_mult
    open_s: Dict[str, Dict[str, Any]] = {}
    short_trades: List[Dict[str, Any]] = []
    cum_pnl = 0.0
    daily_pnl: Dict[str, float] = {}
    p_in: Dict[str, float] = {}
    p_out: set[str] = set()

    for t in all_ts:
        yr = bs._year_of(t)
        if yr < sy or yr > ey:
            continue
        dstr = bs._date_str(t)
        cur_eq = max(100.0, float(du_base.get(dstr, cap)) + cum_pnl)

        for sym in list(p_out):
            if sym not in open_s:
                p_out.discard(sym)
                continue
            d = us_prep[sym]
            idx = ts_maps[sym].get(t)
            if idx is None:
                continue
            p = open_s[sym]
            xp = float(d["o"][idx])
            net = (p["entry"] - xp) * p["qty"] - p["fee"] - abs(xp * p["qty"]) * fee_side
            cum_pnl += net
            short_trades.append({"sym": sym, "side": "SHORT", "kind": "MR", "close_year": yr, "pnl_usd": net, "reason": "BEAR_FADE_EXIT"})
            del open_s[sym]
            p_out.discard(sym)

        for sym in list(p_in.keys()):
            d = us_prep[sym]
            idx = ts_maps[sym].get(t)
            if idx is None:
                continue
            sig_atr = p_in.pop(sym)
            if sym in open_s or len(open_s) >= 2:
                continue
            bo, bh, bl, bc = float(d["o"][idx]), float(d["h"][idx]), float(d["l"][idx]), float(d["c"][idx])
            sd = 2.5 * sig_atr
            sl_px = bo + sd
            qty = min((cur_eq * 0.02) / max(sd, 1e-9), (cur_eq * 1.0) / bo)
            if qty <= 0:
                continue
            fee_o = abs(bo * qty) * fee_side
            if bh >= sl_px:
                net = (bo - sl_px) * qty - fee_o - abs(sl_px * qty) * fee_side
                cum_pnl += net
                short_trades.append({"sym": sym, "side": "SHORT", "kind": "MR", "close_year": yr, "pnl_usd": net, "reason": "SAME_BAR_SL"})
                continue
            open_s[sym] = {"entry": bo, "last": bc, "qty": qty, "sl": sl_px, "fee": fee_o, "days": 0}

        for sym in list(open_s.keys()):
            d = us_prep[sym]
            idx = ts_maps[sym].get(t)
            if idx is None:
                continue
            p = open_s[sym]
            bh, bl, bc = float(d["h"][idx]), float(d["l"][idx]), float(d["c"][idx])
            p["last"] = bc
            p["days"] += 1
            if bh >= p["sl"]:
                xp = p["sl"]
                net = (p["entry"] - xp) * p["qty"] - p["fee"] - abs(xp * p["qty"]) * fee_side
                cum_pnl += net
                short_trades.append({"sym": sym, "side": "SHORT", "kind": "MR", "close_year": yr, "pnl_usd": net, "reason": "HARD_SL"})
                del open_s[sym]
                continue
            prev_l = float(d["l"][idx - 1]) if idx > 0 else bc
            ema4_v = float(d["ema4"][idx])
            hit_exit = (bc < prev_l) if exit_mode == "PREV_LOW" else (bc < ema4_v or float(d["rsi2"][idx]) < 25.0)
            if hit_exit or p["days"] >= 8:
                p_out.add(sym)

        reg = spy_reg.get(t, {})
        bear_ok = (bool(reg.get("is_death_cross", False)) if require_dc else True) and (not bool(reg.get("is_bull", True)))
        if bear_ok and len(open_s) < 2:
            for sym in short_syms:
                if sym in open_s or sym in p_in:
                    continue
                d = us_prep[sym]
                idx = ts_maps[sym].get(t)
                if idx is None or idx < 200:
                    continue
                bh, bl, bc = float(d["h"][idx]), float(d["l"][idx]), float(d["c"][idx])
                ibs = (bc - bl) / max(bh - bl, 1e-9)
                if bc < float(d["ma200"][idx]) and float(d["rsi2"][idx]) > rsi_th and ibs >= ibs_th:
                    p_in[sym] = float(d["atr"][idx])

        upnl = sum((p["entry"] - p["last"]) * p["qty"] - p["fee"] for p in open_s.values())
        daily_pnl[dstr] = cum_pnl + upnl

    comb: Dict[str, float] = {}
    last_s = 0.0
    for dstr in sorted(du_base.keys()):
        if dstr in daily_pnl:
            last_s = daily_pnl[dstr]
        comb[dstr] = max(10.0, float(du_base[dstr]) + last_s)
    return comb, tu_base + short_trades


# ---------------------------------------------------------------------------
# PART B — CROSS-TIMEZONE-EXACT EXNESS PILLAR #4 ENGINES (Date-aligned!)
# ---------------------------------------------------------------------------
def sim_2way_mr_basket(
    prepped: Dict[str, Dict[str, Any]],
    cap: float,
    sy: int,
    ey: int,
    rsi_l: float = 15.0,
    rsi_s: float = 85.0,
    ibs_l: float = 0.30,
    ibs_s: float = 0.70,
    use_ma200_trend: bool = True,
    allow_short: bool = True,
    exit_mode: str = "PREV_HL",  # PREV_HL | EMA5
    max_days: int = 8,
    sl_atr: float = 2.5,
    risk_pct: float = 2.0,
    max_lev: float = 4.0,
    max_slots: int = 3,
    fee_side: float = 0.00025,
    swap_day: float = 0.00004,
    fee_mult: float = 1.0,
) -> Tuple[Dict[str, float], List[Dict[str, Any]]]:
    all_dates = sorted({dstr for d in prepped.values() for dstr in d["dates"] if sy <= int(dstr[:4]) <= ey})
    eq = float(cap)
    open_pos: Dict[str, Dict[str, Any]] = {}
    trades: List[Dict[str, Any]] = []
    deq: Dict[str, float] = {}
    p_in: Dict[str, Tuple[str, float]] = {}   # per-symbol pending next-open entry!
    p_out: set[str] = set()                   # per-symbol pending next-open exit!
    fs = fee_side * fee_mult
    sw = swap_day * fee_mult

    for dstr in all_dates:
        yr = int(dstr[:4])

        # 1. Execute per-symbol queued next-open exits ONLY if symbol trades today
        for sym in list(p_out):
            if sym not in open_pos:
                p_out.discard(sym)
                continue
            d = prepped[sym]
            idx = d["date_map"].get(dstr)
            if idx is None:
                continue
            p = open_pos[sym]
            xp = float(d["o"][idx])
            is_l = p["side"] == "LONG"
            gross = ((xp - p["entry"]) if is_l else (p["entry"] - xp)) * p["qty"]
            net = gross - p["fee"] - abs(xp * p["qty"]) * fs - p["swap"]
            eq = max(10.0, eq + net)
            trades.append({"sym": sym, "side": p["side"], "kind": "MR", "close_year": yr, "pnl_usd": net, "reason": "MR_EXIT"})
            del open_pos[sym]
            p_out.discard(sym)

        # 2. Execute per-symbol queued next-open entries ONLY if symbol trades today
        for sym in list(p_in.keys()):
            d = prepped[sym]
            idx = d["date_map"].get(dstr)
            if idx is None:
                continue
            side, sig_atr = p_in.pop(sym)
            if sym in open_pos or len(open_pos) >= max_slots or sig_atr <= 0:
                continue
            bo, bh, bl, bc = float(d["o"][idx]), float(d["h"][idx]), float(d["l"][idx]), float(d["c"][idx])
            is_l = side == "LONG"
            sd = sl_atr * sig_atr
            sl_px = (bo - sd) if is_l else (bo + sd)
            qty = min((eq * (risk_pct / 100.0)) / max(sd, 1e-9), (eq * (max_lev / max_slots)) / bo)
            if qty <= 0:
                continue
            fee_o = abs(bo * qty) * fs
            if (is_l and bl <= sl_px) or ((not is_l) and bh >= sl_px):
                gross = ((sl_px - bo) if is_l else (bo - sl_px)) * qty
                net = gross - fee_o - abs(sl_px * qty) * fs
                eq = max(10.0, eq + net)
                trades.append({"sym": sym, "side": side, "kind": "MR", "close_year": yr, "pnl_usd": net, "reason": "SAME_BAR_SL"})
                continue
            open_pos[sym] = {"side": side, "entry": bo, "last": bc, "qty": qty, "sl": sl_px, "fee": fee_o, "swap": 0.0, "days": 0}

        # 3. Manage open positions (SL before signal exit)
        for sym in list(open_pos.keys()):
            d = prepped[sym]
            idx = d["date_map"].get(dstr)
            if idx is None:
                continue
            p = open_pos[sym]
            bh, bl, bc = float(d["h"][idx]), float(d["l"][idx]), float(d["c"][idx])
            is_l = p["side"] == "LONG"
            p["last"] = bc
            p["days"] += 1
            p["swap"] += abs(bc * p["qty"]) * sw
            if (is_l and bl <= p["sl"]) or ((not is_l) and bh >= p["sl"]):
                xp = p["sl"]
                gross = ((xp - p["entry"]) if is_l else (p["entry"] - xp)) * p["qty"]
                net = gross - p["fee"] - abs(xp * p["qty"]) * fs - p["swap"]
                eq = max(10.0, eq + net)
                trades.append({"sym": sym, "side": p["side"], "kind": "MR", "close_year": yr, "pnl_usd": net, "reason": "HARD_SL"})
                del open_pos[sym]
                continue
            prev_h = float(d["h"][idx - 1]) if idx > 0 else bc
            prev_l = float(d["l"][idx - 1]) if idx > 0 else bc
            if exit_mode == "PREV_HL":
                hit = (bc > prev_h) if is_l else (bc < prev_l)
            else:
                hit = (bc > float(d["ema5"][idx])) if is_l else (bc < float(d["ema5"][idx]))
            if hit or p["days"] >= max_days:
                p_out.add(sym)

        # 4. Evaluate close signals
        free_slots = max_slots - len(open_pos) - len(p_in)
        if free_slots > 0:
            cands: List[Tuple[float, str, str, float]] = []
            for sym, d in prepped.items():
                if sym in open_pos or sym in p_in:
                    continue
                idx = d["date_map"].get(dstr)
                if idx is None or idx < 200:
                    continue
                bc = float(d["c"][idx])
                r2 = float(d["rsi2"][idx])
                ibs = float(d["ibs"][idx])
                ma2 = float(d["ma200"][idx])
                atr = float(d["atr"][idx])
                if atr <= 0:
                    continue
                if r2 < rsi_l and ibs <= ibs_l and ((not use_ma200_trend) or bc > ma2):
                    cands.append((100.0 - r2, sym, "LONG", atr))
                elif allow_short and r2 > rsi_s and ibs >= ibs_s and ((not use_ma200_trend) or bc < ma2):
                    cands.append((r2, sym, "SHORT", atr))
            cands.sort(reverse=True)
            for _, sym, side, atr in cands[:free_slots]:
                p_in[sym] = (side, atr)

        upnl = sum((((p["last"] - p["entry"]) if p["side"] == "LONG" else (p["entry"] - p["last"])) * p["qty"] - p["fee"] - p["swap"]) for p in open_pos.values())
        deq[dstr] = max(10.0, eq + upnl)

    return deq, trades


def sim_turtle_donchian(
    prepped: Dict[str, Dict[str, Any]],
    cap: float,
    sy: int,
    ey: int,
    entry_len: int = 20,
    exit_len: int = 10,
    sl_atr: float = 2.0,
    risk_pct: float = 2.0,
    max_lev: float = 6.0,
    max_slots: int = 4,
    use_chandelier: bool = False,
    chand_mult: float = 3.0,
    require_tsmom: bool = False,
    fee_side: float = 0.00025,
    swap_day: float = 0.00004,
    fee_mult: float = 1.0,
) -> Tuple[Dict[str, float], List[Dict[str, Any]]]:
    """Date-aligned, Zero-Lookahead (next-open fill) Donchian / CTA Managed Futures engine."""
    all_dates = sorted({dstr for d in prepped.values() for dstr in d["dates"] if sy <= int(dstr[:4]) <= ey})
    eq = float(cap)
    open_pos: Dict[str, Dict[str, Any]] = {}
    trades: List[Dict[str, Any]] = []
    deq: Dict[str, float] = {}
    p_in: Dict[str, Tuple[str, float]] = {}
    p_out: set[str] = set()
    fs = fee_side * fee_mult
    sw = swap_day * fee_mult
    eh_k = "don_h55" if entry_len >= 50 else "don_h20"
    el_k = "don_l55" if entry_len >= 50 else "don_l20"
    xh_k = "don_h20" if exit_len >= 20 else "don_h10"
    xl_k = "don_l20" if exit_len >= 20 else "don_l10"

    for dstr in all_dates:
        yr = int(dstr[:4])

        # 1. Execute queued exits on next open
        for sym in list(p_out):
            if sym not in open_pos:
                p_out.discard(sym)
                continue
            d = prepped[sym]
            idx = d["date_map"].get(dstr)
            if idx is None:
                continue
            p = open_pos[sym]
            xp = float(d["o"][idx])
            is_l = p["side"] == "LONG"
            gross = ((xp - p["entry"]) if is_l else (p["entry"] - xp)) * p["qty"]
            net = gross - p["fee"] - abs(xp * p["qty"]) * fs - p["swap"]
            eq = max(10.0, eq + net)
            trades.append({"sym": sym, "side": p["side"], "kind": "TR", "close_year": yr, "pnl_usd": net, "reason": "TREND_EXIT"})
            del open_pos[sym]
            p_out.discard(sym)

        # 2. Execute queued entries on next open
        for sym in list(p_in.keys()):
            d = prepped[sym]
            idx = d["date_map"].get(dstr)
            if idx is None:
                continue
            side, sig_atr = p_in.pop(sym)
            if sym in open_pos or len(open_pos) >= max_slots or sig_atr <= 0:
                continue
            bo, bh, bl, bc = float(d["o"][idx]), float(d["h"][idx]), float(d["l"][idx]), float(d["c"][idx])
            is_l = side == "LONG"
            sd = sl_atr * sig_atr
            sl_px = (bo - sd) if is_l else (bo + sd)
            qty = min((eq * (risk_pct / 100.0)) / max(sd, 1e-9), (eq * (max_lev / max_slots)) / bo)
            if qty <= 0:
                continue
            fee_o = abs(bo * qty) * fs
            if (is_l and bl <= sl_px) or ((not is_l) and bh >= sl_px):
                gross = ((sl_px - bo) if is_l else (bo - sl_px)) * qty
                net = gross - fee_o - abs(sl_px * qty) * fs
                eq = max(10.0, eq + net)
                trades.append({"sym": sym, "side": side, "kind": "TR", "close_year": yr, "pnl_usd": net, "reason": "SAME_BAR_SL"})
                continue
            open_pos[sym] = {
                "side": side, "entry": bo, "last": bc, "best": bh if is_l else bl,
                "qty": qty, "sl": sl_px, "fee": fee_o, "swap": 0.0,
            }

        # 3. Manage open positions
        for sym in list(open_pos.keys()):
            d = prepped[sym]
            idx = d["date_map"].get(dstr)
            if idx is None:
                continue
            p = open_pos[sym]
            bh, bl, bc = float(d["h"][idx]), float(d["l"][idx]), float(d["c"][idx])
            atr = float(d["atr"][idx])
            is_l = p["side"] == "LONG"
            p["last"] = bc
            p["swap"] += abs(bc * p["qty"]) * sw
            if is_l:
                p["best"] = max(p["best"], bh)
            else:
                p["best"] = min(p["best"], bl)
            if (is_l and bl <= p["sl"]) or ((not is_l) and bh >= p["sl"]):
                xp = p["sl"]
                gross = ((xp - p["entry"]) if is_l else (p["entry"] - xp)) * p["qty"]
                net = gross - p["fee"] - abs(xp * p["qty"]) * fs - p["swap"]
                eq = max(10.0, eq + net)
                trades.append({"sym": sym, "side": p["side"], "kind": "TR", "close_year": yr, "pnl_usd": net, "reason": "HARD_SL"})
                del open_pos[sym]
                continue
            if use_chandelier:
                hit = (bc < p["best"] - chand_mult * atr) if is_l else (bc > p["best"] + chand_mult * atr)
            else:
                xh = float(d[xh_k][idx])
                xl = float(d[xl_k][idx])
                hit = (is_l and np.isfinite(xl) and bc < xl) or ((not is_l) and np.isfinite(xh) and bc > xh)
            if hit:
                p_out.add(sym)

        # 4. Evaluate close signals
        free_slots = max_slots - len(open_pos) - len(p_in)
        if free_slots > 0:
            cands: List[Tuple[float, str, str, float]] = []
            for sym, d in prepped.items():
                if sym in open_pos or sym in p_in:
                    continue
                idx = d["date_map"].get(dstr)
                if idx is None or idx < 150:
                    continue
                bc = float(d["c"][idx])
                atr = float(d["atr"][idx])
                eh = float(d[eh_k][idx])
                el = float(d[el_k][idx])
                if atr <= 0 or not (np.isfinite(eh) and np.isfinite(el)):
                    continue
                tsm_l = (not require_tsmom) or (float(d["ret60"][idx]) > 0.0 and float(d["ret120"][idx]) > 0.0)
                tsm_s = (not require_tsmom) or (float(d["ret60"][idx]) < 0.0 and float(d["ret120"][idx]) < 0.0)
                if bc > eh and bc > float(d["ma200"][idx]) and tsm_l:
                    score = float(d["ret60"][idx]) / max(float(d["vol20"][idx]), 0.05)
                    cands.append((score, sym, "LONG", atr))
                elif bc < el and bc < float(d["ma200"][idx]) and tsm_s:
                    score = -float(d["ret60"][idx]) / max(float(d["vol20"][idx]), 0.05)
                    cands.append((score, sym, "SHORT", atr))
            cands.sort(reverse=True)
            for _, sym, side, atr in cands[:free_slots]:
                p_in[sym] = (side, atr)

        upnl = sum((((p["last"] - p["entry"]) if p["side"] == "LONG" else (p["entry"] - p["last"])) * p["qty"] - p["fee"] - p["swap"]) for p in open_pos.values())
        deq[dstr] = max(10.0, eq + upnl)

    return deq, trades


def sim_fx_xs_momentum(
    prepped: Dict[str, Dict[str, Any]],
    cap: float,
    sy: int,
    ey: int,
    top_k: int = 2,
    rebal_days: int = 10,
    target_vol: float = 0.14,
    fee_side: float = 0.00018,
    swap_day: float = 0.00002,
    fee_mult: float = 1.0,
) -> Tuple[Dict[str, float], List[Dict[str, Any]]]:
    """Institutional Cross-Sectional FX Momentum (Long Top-K / Short Bottom-K Risk-Adjusted Momentum)."""
    all_dates = sorted({dstr for d in prepped.values() for dstr in d["dates"] if sy <= int(dstr[:4]) <= ey})
    eq = float(cap)
    open_pos: Dict[str, Dict[str, Any]] = {}
    trades: List[Dict[str, Any]] = []
    deq: Dict[str, float] = {}
    fs = fee_side * fee_mult
    sw = swap_day * fee_mult
    days_since_reb = rebal_days

    for dstr in all_dates:
        yr = int(dstr[:4])
        # Mark-to-market & accrue swap
        for sym, p in open_pos.items():
            d = prepped[sym]
            idx = d["date_map"].get(dstr)
            if idx is not None:
                bc = float(d["c"][idx])
                p["last"] = bc
                p["swap"] += abs(bc * p["qty"]) * sw

        days_since_reb += 1
        if days_since_reb >= rebal_days:
            # Rank all available pairs by vol-adjusted (60D + 120D) momentum using PRIOR day close (zero-lookahead)
            scored: List[Tuple[float, str, float, float]] = []
            for sym, d in prepped.items():
                idx = d["date_map"].get(dstr)
                if idx is None or idx < 130:
                    continue
                prev = idx - 1
                vol = max(float(d["vol20"][prev]), 0.04)
                mom = 0.5 * float(d["ret60"][prev]) + 0.5 * float(d["ret120"][prev])
                scored.append((mom / vol, sym, float(d["o"][idx]), vol))
            if len(scored) >= top_k * 2 + 1:
                scored.sort(reverse=True)
                desired: Dict[str, Tuple[str, float, float]] = {}
                for _, sym, op, vol in scored[:top_k]:
                    desired[sym] = ("LONG", op, vol)
                for _, sym, op, vol in scored[-top_k:]:
                    desired[sym] = ("SHORT", op, vol)
                # Close positions not in desired or flipped side
                for sym in list(open_pos.keys()):
                    p = open_pos[sym]
                    d = prepped[sym]
                    idx = d["date_map"].get(dstr)
                    if idx is None:
                        continue
                    if sym not in desired or desired[sym][0] != p["side"]:
                        xp = float(d["o"][idx])
                        is_l = p["side"] == "LONG"
                        gross = ((xp - p["entry"]) if is_l else (p["entry"] - xp)) * p["qty"]
                        net = gross - p["fee"] - abs(xp * p["qty"]) * fs - p["swap"]
                        eq = max(10.0, eq + net)
                        trades.append({"sym": sym, "side": p["side"], "kind": "XSMOM", "close_year": yr, "pnl_usd": net, "reason": "REBAL_EXIT"})
                        del open_pos[sym]
                # Open new desired positions
                n_legs = len(desired)
                for sym, (side, op, vol) in desired.items():
                    if sym in open_pos or op <= 0:
                        continue
                    # Vol-target sizing capped at 1.5x per leg (total max 6x across 4 legs)
                    lev_leg = min((target_vol / math.sqrt(max(n_legs, 1))) / max(vol, 0.05), 1.5)
                    notional = eq * lev_leg
                    qty = notional / op
                    open_pos[sym] = {"side": side, "entry": op, "last": op, "qty": qty, "fee": notional * fs, "swap": 0.0}
                days_since_reb = 0

        upnl = sum((((p["last"] - p["entry"]) if p["side"] == "LONG" else (p["entry"] - p["last"])) * p["qty"] - p["fee"] - p["swap"]) for p in open_pos.values())
        deq[dstr] = max(10.0, eq + upnl)

    return deq, trades


def sim_indices_dual_hybrid(
    prepped: Dict[str, Dict[str, Any]],
    cap: float,
    sy: int,
    ey: int,
    fee_mult: float = 1.0,
) -> Tuple[Dict[str, float], List[Dict[str, Any]]]:
    """50% Dip-Buy MR (>MA200, RSI2<15 + IBS<=0.30 -> PrevHigh) + 50% Donchian 20/10 2-Way Trend."""
    d_mr, t_mr = sim_2way_mr_basket(prepped, cap * 0.5, sy, ey, 15, 85, 0.30, 0.70, True, False, "PREV_HL", 8, 3.0, 2.0, 4.0, 3, 0.00025, 0.00004, fee_mult)
    d_tr, t_tr = sim_turtle_donchian(prepped, cap * 0.5, sy, ey, 20, 10, 2.5, 2.0, 4.0, 3, True, 3.0, False, 0.00025, 0.00004, fee_mult)
    comb = bs.combine_daily_curves([(cap * 0.5, d_mr), (cap * 0.5, d_tr)])
    return comb, t_mr + t_tr


# ---------------------------------------------------------------------------
# PART C — ENGINE 6: Large-Sample VN45 Exit Assistant Benchmark (T+2.5 + 0.40% Fee/Tax)
# ---------------------------------------------------------------------------
def _prepare_vn45_universe(vn_raw: Dict[str, List[Dict[str, Any]]]) -> Tuple[Dict[str, bool], Dict[str, Dict[str, Any]]]:
    vni_df = pd.DataFrame(vn_raw["VNINDEX"]).sort_values("timestamp").reset_index(drop=True)
    vni_df["ma50"] = vni_df["close"].rolling(50, min_periods=30).mean()
    vni_df["dstr"] = pd.to_datetime(vni_df["timestamp"], unit="ms", utc=True).dt.strftime("%Y-%m-%d")
    vni_bull_map = dict(zip(vni_df["dstr"], (vni_df["close"] > vni_df["ma50"]).fillna(True)))

    stocks: Dict[str, Dict[str, Any]] = {}
    for sym, rows in vn_raw.items():
        if sym == "VNINDEX":
            continue
        df = attach_all_indicators(pd.DataFrame(rows).sort_values("timestamp").drop_duplicates("timestamp").reset_index(drop=True))
        if len(df) < 150:
            continue
        df["dstr"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True).dt.strftime("%Y-%m-%d")
        df = df.drop_duplicates("dstr", keep="last").reset_index(drop=True)
        c = df["close"].to_numpy(dtype=float)
        h = df["high"].to_numpy(dtype=float)
        l = df["low"].to_numpy(dtype=float)
        o = df["open"].to_numpy(dtype=float)
        dates = list(df["dstr"].astype(str))
        extra = bot_engine.compute_extra_indicator_signals(df, ["BOLL", "SAR", "TSI", "OBV", "ZSCORE"])
        g_boll = extra["BOLL"][0]
        g_sar = extra["SAR"][0]
        g_tsi = extra["TSI"][0]
        g_macd = ((df["cm_macd"] > df["cm_signal"]) & (df["cm_hist"] >= df["cm_hist"].shift(1))).fillna(False).to_numpy(dtype=bool)
        g_ww = (df["ww_wave"].to_numpy(dtype=int) == 1)
        c5 = g_boll.astype(int) + g_sar.astype(int) + g_tsi.astype(int) + g_macd.astype(int) + g_ww.astype(int)
        c5_20 = pd.Series(c5).rolling(20, min_periods=1).max().to_numpy(dtype=int)
        cs = pd.Series(c)
        ma50 = cs.rolling(50, min_periods=30).mean().bfill().to_numpy(dtype=float)
        ma100 = cs.rolling(100, min_periods=50).mean().bfill().to_numpy(dtype=float)
        ema10 = cs.ewm(span=10, adjust=False).mean().to_numpy(dtype=float)
        ema20 = cs.ewm(span=20, adjust=False).mean().to_numpy(dtype=float)
        sma20 = cs.rolling(20, min_periods=10).mean().to_numpy(dtype=float)
        std20 = cs.rolling(20, min_periods=10).std().replace(0, np.nan).to_numpy(dtype=float)
        z20 = np.where(np.isfinite(std20) & (std20 > 0), (c - sma20) / std20, 0.0)
        tr = np.maximum(h - l, np.maximum(np.abs(h - np.roll(c, 1)), np.abs(l - np.roll(c, 1))))
        tr[0] = h[0] - l[0]
        atr = pd.Series(tr).ewm(alpha=1.0 / 14.0, adjust=False).mean().to_numpy(dtype=float)
        stocks[sym] = {
            "dates": dates, "date_map": {d: i for i, d in enumerate(dates)},
            "o": o, "h": h, "l": l, "c": c,
            "c5": c5, "c5_20": c5_20, "ma50": ma50, "ma100": ma100, "ema10": ema10, "ema20": ema20,
            "obv_b": extra["OBV"][0], "z20": z20, "atr": atr,
            "macd_bear": (df["cm_macd"] < df["cm_signal"]).fillna(False).to_numpy(dtype=bool),
        }
    return vni_bull_map, stocks


def sim_vn_portfolio_exit_rule(
    vni_bull: Dict[str, bool],
    stocks: Dict[str, Dict[str, Any]],
    entry_setup: str,   # VN_SNIPER | VN_PULLBACK_PRO | VN_TREND_5CB
    exit_mode: str,
    sy: int = 2021,
    ey: int = 2026,
    max_slots: int = 5,
) -> Dict[str, Any]:
    """
    Realistic 5-slot cash-account VN stock simulation (100M VND, no margin, T+2.5 settlement lock,
    0.15% buy fee + 0.15% sell fee + 0.10% VN sell tax = 0.40% round-trip). Zero-lookahead next-open fills.
    """
    all_dates = sorted({dstr for d in stocks.values() for dstr in d["dates"] if sy <= int(dstr[:4]) <= ey})
    init_cap = 100.0  # 100M VND
    cash = init_cap
    open_pos: Dict[str, Dict[str, Any]] = {}
    p_in: Dict[str, float] = {}
    p_out: Dict[str, float] = {}  # sym -> fraction to sell (1.0 full, 0.5 partial)
    trades: List[Dict[str, Any]] = []
    deq: Dict[str, float] = {}
    buy_fee = 0.0015
    sell_fee_tax = 0.0025  # 0.15% fee + 0.10% VN tax

    for dstr in all_dates:
        yr = int(dstr[:4])

        # 1. Execute queued next-open sells
        for sym in list(p_out.keys()):
            if sym not in open_pos:
                p_out.pop(sym, None)
                continue
            d = stocks[sym]
            idx = d["date_map"].get(dstr)
            if idx is None:
                continue
            frac = p_out.pop(sym)
            p = open_pos[sym]
            xp = float(d["o"][idx])
            sell_qty = p["qty"] * frac
            proceeds = sell_qty * xp * (1.0 - sell_fee_tax)
            cost_basis = p["cost"] * frac
            pnl = proceeds - cost_basis
            ret_pct = (pnl / max(cost_basis, 1e-9)) * 100.0
            cash += proceeds
            if frac >= 0.99:
                tot_pnl = pnl + float(p.get("partial_pnl", 0.0))
                tot_cost = cost_basis + float(p.get("partial_cost", 0.0))
                tot_ret_pct = (tot_pnl / max(tot_cost, 1e-9)) * 100.0
                trades.append({"sym": sym, "year": yr, "ret_pct": tot_ret_pct, "pnl": tot_pnl, "hold": p["bars"]})
                del open_pos[sym]
            else:
                p["qty"] -= sell_qty
                p["cost"] -= cost_basis
                p["scaled"] = True
                p["be_locked"] = True
                p["partial_pnl"] = p.get("partial_pnl", 0.0) + pnl
                p["partial_cost"] = p.get("partial_cost", 0.0) + cost_basis

        # 2. Execute queued next-open buys
        for sym in list(p_in.keys()):
            d = stocks[sym]
            idx = d["date_map"].get(dstr)
            if idx is None:
                continue
            p_in.pop(sym)
            if sym in open_pos or len(open_pos) >= max_slots:
                continue
            eq_now = cash + sum(pp["qty"] * pp["last"] for pp in open_pos.values())
            alloc = min(cash, eq_now / max_slots)
            if alloc < eq_now * 0.08:
                continue
            op = float(d["o"][idx])
            if op <= 0:
                continue
            qty = (alloc * (1.0 - buy_fee)) / op
            cash -= alloc
            open_pos[sym] = {
                "entry": op, "last": float(d["c"][idx]), "best": float(d["h"][idx]),
                "qty": qty, "cost": alloc, "bars": 0, "scaled": False, "be_locked": False,
            }

        # 3. Manage open positions (respecting T+2.5 -> earliest sell signal on bar >= 3 -> sells open bar 4!)
        for sym in list(open_pos.keys()):
            d = stocks[sym]
            idx = d["date_map"].get(dstr)
            if idx is None:
                continue
            p = open_pos[sym]
            bc = float(d["c"][idx])
            bh = float(d["h"][idx])
            atr = float(d["atr"][idx])
            p["last"] = bc
            p["bars"] += 1
            if bh > p["best"]:
                p["best"] = bh
            # T+2.5 lock: shares bought at day 0 open settle afternoon of day 2 -> earliest actionable EOD close is bar >= 3
            if p["bars"] < 3:
                continue
            ret_c = (bc - p["entry"]) / p["entry"]

            # Hard close SL -7% (or BE +0.5% if locked)
            sl_th = 0.005 if p["be_locked"] else -0.07
            if ret_c <= sl_th:
                p_out[sym] = 1.0
                continue

            if exit_mode == "CURRENT_PROFIT_PROTECT":
                if ret_c >= 0.20 or d["z20"][idx] >= 1.5 or (ret_c >= 0.03 and bc < d["ema20"][idx]) or (ret_c >= 0.02 and d["macd_bear"][idx] and (not d["obv_b"][idx])):
                    p_out[sym] = 1.0
            elif exit_mode == "PURE_Z15_TP20":
                if ret_c >= 0.20 or d["z20"][idx] >= 1.5:
                    p_out[sym] = 1.0
            elif exit_mode == "LARRY_PREV_HIGH":
                if idx > 0 and bc > float(d["h"][idx - 1]):
                    p_out[sym] = 1.0
            elif exit_mode == "EMA10_REBOUND":
                if (ret_c > 0.0 and bc > d["ema10"][idx]) or d["z20"][idx] >= 1.5 or ret_c >= 0.20:
                    p_out[sym] = 1.0
            elif exit_mode == "CHANDELIER_20ATR":
                if bc < p["best"] - 2.0 * atr:
                    p_out[sym] = 1.0
            elif exit_mode == "CHANDELIER_25ATR":
                if bc < p["best"] - 2.5 * atr:
                    p_out[sym] = 1.0
            elif exit_mode == "CHANDELIER_30ATR":
                if bc < p["best"] - 3.0 * atr:
                    p_out[sym] = 1.0
            elif exit_mode == "BE_LOCK_CHAND25":
                if ret_c >= 0.07:
                    p["be_locked"] = True
                if bc < p["best"] - 2.5 * atr:
                    p_out[sym] = 1.0
            elif exit_mode == "HYBRID_SCALE50_CHAND25":
                if (not p["scaled"]) and (ret_c >= 0.10 or (ret_c >= 0.04 and d["z20"][idx] >= 1.5)):
                    p_out[sym] = 0.5
                elif bc < p["best"] - 2.5 * atr:
                    p_out[sym] = 1.0

        # 4. Evaluate EOD entry signals
        free = max_slots - len(open_pos) - len(p_in)
        if free > 0 and vni_bull.get(dstr, False):
            cands: List[Tuple[float, str]] = []
            for sym, d in stocks.items():
                if sym in open_pos or sym in p_in:
                    continue
                idx = d["date_map"].get(dstr)
                if idx is None or idx < 100:
                    continue
                bc = float(d["c"][idx])
                if entry_setup == "VN_SNIPER":
                    ok = (bc > d["ma100"][idx] and d["c5_20"][idx] >= 3 and d["obv_b"][idx] and d["z20"][idx] <= -1.5)
                    sc = -float(d["z20"][idx])
                elif entry_setup == "VN_PULLBACK_PRO":
                    ok = (bc > d["ma100"][idx] and d["c5_20"][idx] >= 3 and d["obv_b"][idx] and d["z20"][idx] <= -1.0)
                    sc = -float(d["z20"][idx])
                else:  # VN_TREND_5CB
                    ok = (bc > d["ma50"][idx] and d["c5"][idx] >= 4 and d["obv_b"][idx])
                    sc = float(d["c5"][idx]) - float(d["z20"][idx]) * 0.2
                if ok:
                    cands.append((sc, sym))
            cands.sort(reverse=True)
            for _, sym in cands[:free]:
                p_in[sym] = 1.0

        eq_eod = cash + sum(pp["qty"] * pp["last"] for pp in open_pos.values())
        deq[dstr] = eq_eod

    # Summarize curve + trade metrics
    m = bs.summarize_curve(init_cap, deq, [{"pnl_usd": t["pnl"], "close_year": t["year"], "side": "LONG"} for t in trades], None, 252.0)
    rets = [t["ret_pct"] for t in trades]
    holds = [t["hold"] for t in trades]
    return {
        "mode": exit_mode,
        "end_vnd": round(m["end_eq"], 1),
        "cagr": m["cagr_pct"],
        "max_dd": m["max_dd_pct"],
        "calmar": m["calmar"],
        "sharpe": m["sharpe"],
        "trades": len(trades),
        "wr_pct": m["wr_pct"],
        "pf": m["pf"],
        "avg_ret_pct": round(float(np.mean(rets)), 2) if rets else 0.0,
        "avg_hold_d": round(float(np.mean(holds)), 1) if holds else 0.0,
    }


def main() -> None:
    print("[1/4] Loading 6Y real data (22 Exness assets + 45 liquid VN stocks)...")
    gd, cd, ud = bs.ensure_market_cache(bs.DEFAULT_CACHE_DIR, refresh=False)
    md, fd = bs.ensure_v3_aux_cache(bs.DEFAULT_CACHE_DIR, list(cd["symbols"].keys()), refresh=False)
    ex_raw = load_exness_1d_cache(refresh=False)
    vn_raw = load_vn45_1d_cache(refresh=False)
    print(f"      Loaded {len(ex_raw)} Exness assets & {len(vn_raw)-1} VN stocks (+ VNINDEX).")

    ex_prep = {k: _prep_asset_1d(v) for k, v in ex_raw.items()}
    paxg = {"XAUUSD": bs.prepare_gold_symbol("XAUUSD", gd["PAXG_4h"], gd["PAXG_1D"], macro_data=md)}
    sep._enrich_gold(paxg, {"XAUUSD": gd["PAXG_4h"]}, {"XAUUSD": gd["PAXG_1D"]}); sxp.enrich_exit_features(paxg); ssl.enrich_sl_features(paxg)
    c_cat = bot_engine.STRATEGY_CATALOG["bot_crypto_1d_supertrend"]
    v34_cfg = {
        "sl_l_tr": float(c_cat["long_sl_atr_mult"]), "sl_l_mr": float(c_cat["mr_long_sl_atr_mult"]), "sl_s_tr": float(c_cat["short_sl_atr_mult"]),
        "step_trig_l": float(c_cat["step_sl_trigger_r"]), "step_new_loss_l": float(c_cat["step_sl_loss_r"]),
        "step_trig_s": float(c_cat["short_step_sl_trigger_r"]), "step_new_loss_s": float(c_cat["short_step_sl_loss_r"]),
    }
    crypto_prep, btc_reg, btc_vol10 = bs.prepare_crypto_universe(cd["symbols"], funding_data=fd)
    sep._enrich_crypto(crypto_prep, cd["symbols"]); sxp.enrich_exit_features(crypto_prep); ssl.enrich_sl_features(crypto_prep)
    us_prep, spy_reg = bs.prepare_us_universe(ud["symbols"])
    sep._enrich_us(us_prep, ud["symbols"]); sxp.enrich_exit_features(us_prep); ssl.enrich_sl_features(us_prep)

    dg, tg, _ = ssl.sim_gold_sl(paxg, 1250.0, 2021, 2026, True, {})
    dc, tc, _ = ssl.sim_crypto_sl(crypto_prep, btc_reg, btc_vol10, 1520.39, 2021, 2026, v34_cfg)
    du_base, tu_base, _ = ssl.sim_us_sl(us_prep, spy_reg, 770.98, 2021, 2026, True, {})
    m_us_base = bs.summarize_curve(770.98, du_base, tu_base, None, 252.0)

    print("[2/4] Part A: US Bear-Rally Fade SHORT plateau (5 configs vs V3.4 LONG-only)...")
    bear_results = []
    for lbl, rth, ibs, exm, rdc in [
        ("BearFade RSI2>80 + IBS≥0.70 (PrevLow, <MA200)", 80.0, 0.70, "PREV_LOW", False),
        ("BearFade RSI2>85 + IBS≥0.70 (PrevLow, <MA200)", 85.0, 0.70, "PREV_LOW", False),
        ("BearFade RSI2>90 + IBS≥0.70 (PrevLow, <MA200)", 90.0, 0.70, "PREV_LOW", False),
        ("BearFade RSI2>85 + IBS≥0.70 (EMA4, <MA200)", 85.0, 0.70, "EMA4", False),
        ("BearFade RSI2>85 + IBS≥0.70 (PrevLow, DeathCross)", 85.0, 0.70, "PREV_LOW", True),
    ]:
        d1, t1 = sim_us_bear_rally_fade(us_prep, spy_reg, 770.98, 2021, 2026, rth, ibs, exm, rdc, fee_mult=1.0)
        d2, t2 = sim_us_bear_rally_fade(us_prep, spy_reg, 770.98, 2021, 2026, rth, ibs, exm, rdc, fee_mult=2.0)
        m1 = bs.summarize_curve(770.98, d1, t1, None, 252.0)
        m2 = bs.summarize_curve(770.98, d2, t2, None, 252.0)
        s_tr = [x for x in t1 if x.get("side") == "SHORT"]
        s_pnl = sum(float(x["pnl_usd"]) for x in s_tr)
        s_wr = (sum(1 for x in s_tr if x["pnl_usd"] > 0) / len(s_tr) * 100.0) if s_tr else 0.0
        bear_results.append({"label": lbl, "m1": m1, "m2": m2, "short_n": len(s_tr), "short_wr": round(s_wr, 1), "short_pnl": round(s_pnl, 1)})

    print("[3/4] Part B: Testing 14 Cross-Timezone-Exact Exness Pillar #4 Candidates...")
    fx_mr_u = {k: ex_prep[k] for k in EXNESS_UNIVERSES["FX_MR"] if k in ex_prep}
    fx_carry_u = {k: ex_prep[k] for k in EXNESS_UNIVERSES["FX_CARRY"] if k in ex_prep}
    fx_all12_u = {**fx_mr_u, **fx_carry_u}
    commod_u = {k: ex_prep[k] for k in EXNESS_UNIVERSES["COMMOD"] if k in ex_prep}
    macro16_u = {**fx_all12_u, **commod_u}
    idx_all_u = {k: ex_prep[k] for k in list(EXNESS_UNIVERSES["INDICES_US"]) + list(EXNESS_UNIVERSES["INDICES_INTL"]) if k in ex_prep}
    idx_intl_u = {k: ex_prep[k] for k in EXNESS_UNIVERSES["INDICES_INTL"] if k in ex_prep}
    all22_u = {**macro16_u, **idx_all_u}

    candidates = [
        ("FX_MR_TREND", "2A. Forex Majors MR (7 cặp · >MA200 · RSI2<15/85 · PrevHL)", lambda sy, ey, fm: sim_2way_mr_basket(fx_mr_u, 1000.0, sy, ey, 15, 85, 0.30, 0.70, True, True, "PREV_HL", 8, 2.5, 2.0, 6.0, 3, 0.00018, 0.00003, fm)),
        ("FX_MR_PURE", "2B. Forex Majors MR (7 cặp · Pure 2-Way · RSI2<10/90 · EMA5)", lambda sy, ey, fm: sim_2way_mr_basket(fx_mr_u, 1000.0, sy, ey, 10, 90, 0.25, 0.75, False, True, "EMA5", 8, 2.5, 2.0, 6.0, 3, 0.00018, 0.00003, fm)),
        ("JPY_TURTLE20", "3A. JPY Carry Crosses Donchian 20/10 (5 cặp JPY)", lambda sy, ey, fm: sim_turtle_donchian(fx_carry_u, 1000.0, sy, ey, 20, 10, 2.0, 2.0, 8.0, 3, False, 3.0, False, 0.00020, 0.00003, fm)),
        ("JPY_TURTLE55", "3B. JPY Carry Crosses Donchian 55/20 (5 cặp JPY)", lambda sy, ey, fm: sim_turtle_donchian(fx_carry_u, 1000.0, sy, ey, 55, 20, 2.0, 2.0, 8.0, 3, False, 3.0, False, 0.00020, 0.00003, fm)),
        ("COMMOD_TURTLE20", "3C. Hàng hóa Dầu/Khí/Đồng Donchian 20/10 (4 mã)", lambda sy, ey, fm: sim_turtle_donchian(commod_u, 1000.0, sy, ey, 20, 10, 2.5, 2.0, 5.0, 3, False, 3.0, False, 0.00035, 0.00006, fm)),
        ("IDX_ALL_2WAY", "4A. Chỉ số Toàn cầu 6 mã (USTEC/US500/US30/DE40/JP225/UK100 · 2-Way MR)", lambda sy, ey, fm: sim_2way_mr_basket(idx_all_u, 1000.0, sy, ey, 15, 85, 0.30, 0.70, True, True, "PREV_HL", 8, 3.0, 2.0, 4.0, 3, 0.00025, 0.00004, fm)),
        ("IDX_ALL_LONG", "4B. Chỉ số Toàn cầu 6 mã (Dip-Buy LONG >MA200 · PrevHigh)", lambda sy, ey, fm: sim_2way_mr_basket(idx_all_u, 1000.0, sy, ey, 15, 85, 0.30, 0.70, True, False, "PREV_HL", 8, 3.0, 2.0, 4.0, 3, 0.00025, 0.00004, fm)),
        ("IDX_ALL_HYBRID", "4C. Chỉ số Toàn cầu 6 mã (Hybrid 50% Dip-Buy + 50% Trend 20/10)", lambda sy, ey, fm: sim_indices_dual_hybrid(idx_all_u, 1000.0, sy, ey, fm)),
        ("IDX_INTL_2WAY", "5A. Chỉ số Ngoài Mỹ (DE40, JP225, UK100 · 2-Way MR)", lambda sy, ey, fm: sim_2way_mr_basket(idx_intl_u, 1000.0, sy, ey, 15, 85, 0.30, 0.70, True, True, "PREV_HL", 8, 3.0, 2.0, 4.0, 2, 0.00025, 0.00004, fm)),
        ("IDX_INTL_LONG", "5B. Chỉ số Ngoài Mỹ (DE40, JP225, UK100 · Dip-Buy LONG >MA200)", lambda sy, ey, fm: sim_2way_mr_basket(idx_intl_u, 1000.0, sy, ey, 15, 85, 0.30, 0.70, True, False, "PREV_HL", 8, 3.0, 2.0, 4.0, 2, 0.00025, 0.00004, fm)),
        ("IDX_INTL_TREND", "5C. Chỉ số Ngoài Mỹ (DE40, JP225, UK100 · Donchian 20/10 + Chand 3×ATR)", lambda sy, ey, fm: sim_turtle_donchian(idx_intl_u, 1000.0, sy, ey, 20, 10, 2.5, 2.0, 4.0, 2, True, 3.0, False, 0.00025, 0.00004, fm)),
        ("CTA_MACRO16", "6A. CTA Managed Futures 16 Macro (FX+JPY+Hàng hóa · TSMOM + Chand 3×ATR)", lambda sy, ey, fm: sim_turtle_donchian(macro16_u, 1000.0, sy, ey, 20, 10, 2.0, 1.5, 8.0, 5, True, 3.0, True, 0.00025, 0.00004, fm)),
        ("FX_XSMOM12", "6B. Cross-Sectional FX Momentum 12 cặp (Long Top-2 / Short Bot-2 · 10D)", lambda sy, ey, fm: sim_fx_xs_momentum(fx_all12_u, 1000.0, sy, ey, 2, 10, 0.14, 0.00018, 0.00002, fm)),
        ("CTA_ALL22", "6C. CTA All-Asset 22 mã Exness (FX+Hàng hóa+Chỉ số · TSMOM + Chand 3×ATR)", lambda sy, ey, fm: sim_turtle_donchian(all22_u, 1000.0, sy, ey, 20, 10, 2.0, 1.5, 8.0, 6, True, 3.0, True, 0.00025, 0.00004, fm)),
    ]

    CAP_TOTAL = 3541.37
    pts3 = [(1250.0, dg), (1520.39, dc), (770.98, du_base)]
    p3_r30 = bs.summarize_curve(CAP_TOTAL, _sim_n_pillar_rebal(CAP_TOTAL, pts3, (0.30, 0.40, 0.30)), tg + tc + tu_base, None, 365.0)
    p3_rp = bs.summarize_curve(CAP_TOTAL, _sim_n_pillar_rebal(CAP_TOTAL, pts3, None, inv_vol_60d=True), tg + tc + tu_base, None, 365.0)

    s_g = pd.Series(dg).pct_change().dropna()
    s_c = pd.Series(dc).pct_change().dropna()
    s_u = pd.Series(du_base).pct_change().dropna()

    cand_rows = []
    for cid, label, fn in candidates:
        d6, t6 = fn(2021, 2026, 1.0)
        d_is, t_is = fn(2021, 2023, 1.0)
        d_oos, t_oos = fn(2024, 2026, 1.0)
        d_2x, t_2x = fn(2021, 2026, 2.0)
        m6 = bs.summarize_curve(1000.0, d6, t6, None, 252.0)
        mis = bs.summarize_curve(1000.0, d_is, t_is, None, 252.0)
        moos = bs.summarize_curve(1000.0, d_oos, t_oos, None, 252.0)
        m2x = bs.summarize_curve(1000.0, d_2x, t_2x, None, 252.0)

        sr = pd.Series(d6).pct_change().dropna()
        cg = float(sr.corr(s_g)) if len(sr) > 20 else 0.0
        cc = float(sr.corr(s_c)) if len(sr) > 20 else 0.0
        cu = float(sr.corr(s_u)) if len(sr) > 20 else 0.0

        pts4 = [(1250.0, dg), (1520.39, dc), (770.98, du_base), (1000.0, d6)]
        p4_fix = bs.summarize_curve(CAP_TOTAL, _sim_n_pillar_rebal(CAP_TOTAL, pts4, (0.25, 0.35, 0.25, 0.15)), tg + tc + tu_base + t6, None, 365.0)
        p4_rp = bs.summarize_curve(CAP_TOTAL, _sim_n_pillar_rebal(CAP_TOTAL, pts4, None, inv_vol_60d=True), tg + tc + tu_base + t6, None, 365.0)

        cand_rows.append({
            "id": cid, "label": label,
            "m6": m6, "mis": mis, "moos": moos, "m2x": m2x,
            "trades_wk": round(len(t6) / 312.0, 2),
            "corr_g": round(cg, 3) if np.isfinite(cg) else 0.0,
            "corr_c": round(cc, 3) if np.isfinite(cc) else 0.0,
            "corr_u": round(cu, 3) if np.isfinite(cu) else 0.0,
            "p4_fix": p4_fix, "p4_rp": p4_rp,
        })

    print("[4/4] Part C: Benchmarking 9 VN Exit Rules across 3 Setups on 45 Liquid VN Stocks (IS vs OOS)...")
    vni_bull, vn_stocks = _prepare_vn45_universe(vn_raw)
    vn_modes = [
        ("CURRENT_PROFIT_PROTECT", "Hiện tại (EMA20@3% / MACD+OBV@2% / Z≥1.5 / TP20%)"),
        ("PURE_Z15_TP20", "Gốc cũ (Chỉ Z≥1.5 / TP +20% / SL -7%)"),
        ("LARRY_PREV_HIGH", "Larry Williams (Close > High[-1] sau T+2.5)"),
        ("EMA10_REBOUND", "Thoát nhanh EMA10 (Close > EMA10 khi lãi)"),
        ("CHANDELIER_20ATR", "Chandelier Trail 2.0×ATR (không trần TP)"),
        ("CHANDELIER_25ATR", "Chandelier Trail 2.5×ATR (không trần TP)"),
        ("CHANDELIER_30ATR", "Chandelier Trail 3.0×ATR (không trần TP)"),
        ("BE_LOCK_CHAND25", "Hòa vốn @+7% + Chandelier Trail 2.5×ATR"),
        ("HYBRID_SCALE50_CHAND25", "Hybrid: Chốt 50% @+10%/Z1.5 + BE + 50% Chand 2.5×ATR"),
    ]
    vn_benchmarks: Dict[str, List[Dict[str, Any]]] = {}
    for setup_id in ("VN_SNIPER", "VN_PULLBACK_PRO", "VN_TREND_5CB"):
        rows_s = []
        for mid, lbl in vn_modes:
            full = sim_vn_portfolio_exit_rule(vni_bull, vn_stocks, setup_id, mid, 2021, 2026, 5)
            r_is = sim_vn_portfolio_exit_rule(vni_bull, vn_stocks, setup_id, mid, 2021, 2023, 5)
            r_oos = sim_vn_portfolio_exit_rule(vni_bull, vn_stocks, setup_id, mid, 2024, 2026, 5)
            rows_s.append({"mode": mid, "label": lbl, "full": full, "is": r_is, "oos": r_oos})
        vn_benchmarks[setup_id] = rows_s

    # Build comprehensive markdown report
    lines = [
        "# Nghiên cứu Chuyên sâu Nhóm Ưu tiên #2 — Mở rộng Alpha Độc lập & Trợ lý Thoát lệnh VN (Rev 2 · Cross-Timezone Exact)",
        "",
        f"- **Thời điểm kiểm thử (UTC)**: `{datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}`",
        f"- **Dữ liệu thật 100%**: 22 tài sản Exness (`FX + JPY + Hàng hóa + 6 Chỉ số toàn cầu`) + `{len(vn_stocks)}` mã cổ phiếu VN thanh khoản lớn nhất (`+ VNINDEX`).",
        "- **Tiêu chuẩn loại lọc nghiêm ngặt**: 6 năm `2021–2026`, Zero-Lookahead (khớp Open phiên sau), dương cả IS (`2021–2023`) lẫn OOS (`2024–2026`), sống sót Stress `2×` phí, và nâng chất lượng thực sự của danh mục 3 trụ V3.4 (`$92,539` R30 / `$75,687` RP60D)!",
        "",
        "## 1. Phần A — SHORT Sóng Hồi Bear-Market Mỹ (`USTEC/US500` · Connors Bear-Rally Fade)",
        "",
        "| Cấu hình Trụ Cổ phiếu Mỹ (`$771` LIVE · 6Y) | Vốn cuối | CAGR | Lệnh (`SHORT`) | WR Tổng (`SHORT`) | PF | Max DD | Calmar | Sharpe | Stress `2×` Phí |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        f"| **Baseline V3.4 LONG-Only (Hiện tại)** | `${m_us_base['end_eq']:,.0f}` | `+{m_us_base['cagr_pct']:.1f}%` | `{m_us_base['trades']}` (`0S`) | `{m_us_base['wr_pct']:.1f}%` (`—`) | `{m_us_base['pf']:.2f}` | `{m_us_base['max_dd_pct']:.1f}%` | `{m_us_base['calmar']:.2f}` | `{m_us_base['sharpe']:.2f}` | `—` |",
    ]
    for r in bear_results:
        m1, m2 = r["m1"], r["m2"]
        lines.append(
            f"| {r['label']} | `${m1['end_eq']:,.0f}` | `{m1['cagr_pct']:+.1f}%` | `{m1['trades']}` (`+{r['short_n']}S`) | "
            f"`{m1['wr_pct']:.1f}%` (`{r['short_wr']:.0f}%`, `${r['short_pnl']:+.0f}`) | `{m1['pf']:.2f}` | "
            f"`{m1['max_dd_pct']:.1f}%` | `{m1['calmar']:.2f}` | `{m1['sharpe']:.2f}` | `${m2['end_eq']:,.0f}` (`{m2['cagr_pct']:+.1f}%`) |"
        )

    lines += [
        "",
        "## 2. Phần B — 14 Chiến lược Ứng viên Trụ #4 trên Exness (`$1,000` · 6 năm `2021–2026` · Cross-Timezone Exact)",
        "",
        "| Ứng viên Trụ #4 (Exness MT5) | 6Y CAGR (End) | WR / PF | Max DD | Cal / Sh | IS (`21–23`) | OOS (`24–26`) | Stress `2×` | L/tuần | Corr (G/C/U) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for c in cand_rows:
        m6, mis, moos, m2x = c["m6"], c["mis"], c["moos"], c["m2x"]
        lines.append(
            f"| **{c['label']}** | `{m6['cagr_pct']:+.1f}%` (`${m6['end_eq']:,.0f}`) | `{m6['wr_pct']:.0f}%` / `{m6['pf']:.2f}` | "
            f"`{m6['max_dd_pct']:.1f}%` | `{m6['calmar']:.2f}` / `{m6['sharpe']:.2f}` | `{mis['cagr_pct']:+.1f}%` | `{moos['cagr_pct']:+.1f}%` | "
            f"`{m2x['cagr_pct']:+.1f}%` | `{c['trades_wk']:.2f}` | `{c['corr_g']:+.2f}/{c['corr_c']:+.2f}/{c['corr_u']:+.2f}` |"
        )

    lines += [
        "",
        "## 3. Tác động thực tế khi Ghép Trụ #4 vào Danh mục V3.4 (`$3,541.37` LIVE · 6 năm)",
        "",
        "| Danh mục | Rebal Cố định (`25/35/25/15` vs `30/40/30`) | Risk Parity 60D (Inverse-Vol) |",
        "|---|---|---|",
        f"| **🏆 BASELINE 3 Trụ V3.4 (`30/40/30` & RP60D)** | `${p3_r30['end_eq']:,.0f}` (`{p3_r30['cagr_pct']:+.1f}%`, DD `{p3_r30['max_dd_pct']:.1f}%`, Cal `{p3_r30['calmar']:.2f}`, Sh `{p3_r30['sharpe']:.2f}`) | `${p3_rp['end_eq']:,.0f}` (`{p3_rp['cagr_pct']:+.1f}%`, DD `{p3_rp['max_dd_pct']:.1f}%`, Cal `{p3_rp['calmar']:.2f}`, Sh `{p3_rp['sharpe']:.2f}`) |",
    ]
    for c in cand_rows:
        pf, pr = c["p4_fix"], c["p4_rp"]
        lines.append(
            f"| + {c['id']} | `${pf['end_eq']:,.0f}` (`{pf['cagr_pct']:+.1f}%`, DD `{pf['max_dd_pct']:.1f}%`, Cal `{pf['calmar']:.2f}`, Sh `{pf['sharpe']:.2f}`) | "
            f"`${pr['end_eq']:,.0f}` (`{pr['cagr_pct']:+.1f}%`, DD `{pr['max_dd_pct']:.1f}%`, Cal `{pr['calmar']:.2f}`, Sh `{pr['sharpe']:.2f}`) |"
        )

    lines += [
        "",
        f"## 4. Phần C — Benchmark Trợ lý Thoát lệnh Cổ phiếu VN trên `{len(vn_stocks)}` mã Thanh khoản Lớn (5 Slots · T+2.5 · Phí+Thuế `0.40%`)",
    ]
    setup_titles = {
        "VN_SNIPER": "Setup A: `VN_SNIPER` (Chuẩn Bot #4: `VNI>MA50 + C>MA100 + 5CB(20p)≥3 + OBV + Z≤-1.5`)",
        "VN_PULLBACK_PRO": "Setup B: `VN_PULLBACK_PRO` (Mẫu lớn: `VNI>MA50 + C>MA100 + 5CB(20p)≥3 + OBV + Z≤-1.0`)",
        "VN_TREND_5CB": "Setup C: `VN_TREND_5CB` (Đánh sóng đà tăng: `VNI>MA50 + C>MA50 + 5CB≥4 + OBV`)",
    }
    for sid, stitle in setup_titles.items():
        lines += [
            "",
            f"### {stitle}",
            "",
            "| Quy tắc Thoát lệnh (Vốn `100tr` · 5 Slots · T+2.5) | Cuối kỳ | CAGR 6Y | Max DD | Cal / Sh | Lệnh | WR / PF | Lãi TB | Giữ TB | IS (`21–23`) | OOS (`24–26`) |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for row in vn_benchmarks[sid]:
            f, ri, ro = row["full"], row["is"], row["oos"]
            lines.append(
                f"| **{row['label']}** | `{f['end_vnd']:.1f}tr` | `{f['cagr']:+.1f}%` | `{f['max_dd']:.1f}%` | "
                f"`{f['calmar']:.2f}` / `{f['sharpe']:.2f}` | `{f['trades']}` | `{f['wr_pct']:.0f}%` / `{f['pf']:.2f}` | "
                f"`{f['avg_ret_pct']:+.2f}%` | `{f['avg_hold_d']:.1f}d` | `{ri['cagr']:+.1f}%` (PF `{ri['pf']:.2f}`) | `{ro['cagr']:+.1f}%` (PF `{ro['pf']:.2f}`) |"
            )

    md_text = "\n".join(lines) + "\n"
    (OUT_DIR / "priority2_alpha_study.md").write_text(md_text, encoding="utf-8")
    (OUT_DIR / "priority2_alpha_study.json").write_text(
        json.dumps(
            {
                "generated_utc": datetime.now(timezone.utc).isoformat(),
                "us_baseline": m_us_base,
                "bear_fade": bear_results,
                "baseline_3pillar": {"r30": p3_r30, "rp60d": p3_rp},
                "pillar4_candidates": cand_rows,
                "vn45_count": len(vn_stocks),
                "vn_benchmarks": vn_benchmarks,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    print("\n" + md_text)


if __name__ == "__main__":
    main()
