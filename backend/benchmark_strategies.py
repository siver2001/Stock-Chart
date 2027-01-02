"""
Reproducible 3-Pillar Institutional Benchmark Suite: V1 vs V2 vs V3 + Rebalancing
================================================================================
Compares V1 (Baseline) vs V2 (Institutional 2-Way) vs V3 (Gold Hawkish Macro Shield
+ Crypto 3D-Avg Funding Cap <= 0.03%/8h + Monthly Cross-Pillar Rebalancing / Risk Parity)
across 6 full years (2021-2026) of real OHLCV, Macro (DXY, ^TNX), and Binance Funding data:
  - Pillar 1: Gold & Silver (PAXG 4h+1D 6Y & GC=F+SI=F 4h+1D 2-slot 2025-2026)
  - Pillar 2: Crypto Dynamic Top-50 (48 Binance Futures 1D coins + real 8h funding rates)
  - Pillar 3: US Stocks Top-120 (119 US Stocks/ETFs + SPY 1D, NEXT_OPEN + Gap Guard)

Outputs reproducible comparison artifacts for future upgrade diffs:
  - backend/benchmarks/latest_comparison.json
  - backend/benchmarks/latest_comparison.md

Usage:
  python backend/benchmark_strategies.py
  python backend/benchmark_strategies.py --refresh-data
  python backend/benchmark_strategies.py --gold 1250 --crypto 1520.39 --us 770.98
"""

from __future__ import annotations

import argparse
import json
import math
import pickle
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

BACKEND_DIR = Path(__file__).resolve().parent
REPO_DIR = BACKEND_DIR.parent
DEFAULT_CACHE_DIR = BACKEND_DIR / "data" / "benchmark_cache"
DEFAULT_OUT_DIR = BACKEND_DIR / "benchmarks"

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import bot_engine  # noqa: E402
import bot_mt5_bridge  # noqa: E402
from backtester import _build_htf_trend_masks  # noqa: E402
from data_provider import fetch_ohlcv  # noqa: E402
from indicators import attach_all_indicators, compute_extra_indicator_signals, compute_supertrend  # noqa: E402
from screener import SCREENER_PRESET_UNIVERSES  # noqa: E402


# ---------------------------------------------------------------------------
# Strategy Parameter Presets (V1 Baseline vs V2 2-Way vs V3 Institutional)
# ---------------------------------------------------------------------------
GOLD_V1_CFG: Dict[str, Any] = {}
GOLD_V2_CFG: Dict[str, Any] = {
    "trail_after_r": 4.0,
    "trail_mult": 5.0,
    "bull_mr_long": True,
    "bull_mr_rsi": 15.0,
    "bull_mr_crsi": 22.0,
    "bull_mr_ibs": 0.30,
    "bull_mr_risk": 2.0,
    "short_ibs_min": 0.70,
}
GOLD_V3_CFG: Dict[str, Any] = {
    **GOLD_V2_CFG,
    "hawk_scale": 0.60,
}

CRYPTO_V1_CFG: Dict[str, Any] = {}
CRYPTO_V2_CFG: Dict[str, Any] = {
    "max_port_risk_pct": 8.0,
    "short_pyr": 0.5,
    "max_ext_atr": 3.5,
    "vol_target": 0.55,
    "use_vol10": True,
    "bear_e20_rej_short": True,
    "max_short_slots": 3,
}
CRYPTO_V3_CFG: Dict[str, Any] = {
    **CRYPTO_V2_CFG,
    "fund_cap_3d": 0.0003,
}

US_V1_CFG: Dict[str, Any] = {}
US_V2_LONG_CFG: Dict[str, Any] = {
    "mr_above_e50": True,
    "spy_e50_up": True,
    "vol_target": 0.16,
    "dc_bear_core": False,
}
US_V2_BOTH_CFG: Dict[str, Any] = {
    "mr_above_e50": True,
    "spy_e50_up": True,
    "vol_target": 0.16,
    "dc_bear_core": True,
    "max_short_slots": 2,
    "short_risk": 1.8,
}
US_V3_BOTH_CFG: Dict[str, Any] = dict(US_V2_BOTH_CFG)


# ---------------------------------------------------------------------------
# Causal Indicator Helpers (Parity-Verified Against bot_engine.py)
# ---------------------------------------------------------------------------
def _date_str(ts_ms: int) -> str:
    return datetime.fromtimestamp(ts_ms / 1000.0, tz=timezone.utc).strftime("%Y-%m-%d")


def _year_of(ts_ms: int) -> int:
    return datetime.fromtimestamp(ts_ms / 1000.0, tz=timezone.utc).year


def _calc_atr_series(df: pd.DataFrame) -> np.ndarray:
    c = df["close"].astype(float)
    h = df["high"].astype(float)
    l = df["low"].astype(float)
    pc = c.shift(1).fillna(c)
    tr = pd.concat([(h - l).abs(), (h - pc).abs(), (l - pc).abs()], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1.0 / 14.0, adjust=False).mean().to_numpy(dtype=float)
    c_arr = c.to_numpy(dtype=float)
    return np.where(np.isfinite(atr) & (atr > 0), np.maximum(atr, c_arr * 0.001), c_arr * 0.01)


def _calc_rsi2_series(close_s: pd.Series) -> np.ndarray:
    d = close_s.diff()
    g = d.clip(lower=0).ewm(alpha=0.5, adjust=False).mean()
    lo = (-d.clip(upper=0)).ewm(alpha=0.5, adjust=False).mean().replace(0, 1e-12)
    return (100.0 - 100.0 / (1.0 + g / lo)).fillna(50.0).to_numpy(dtype=float)


def _calc_crsi_array(close_arr: np.ndarray) -> np.ndarray:
    """Strictly causal Connors RSI matching bot_engine._calc_connors_rsi_at (0.0 diff)."""
    n = len(close_arr)
    out = np.full(n, 50.0, dtype=float)
    if n < 12:
        return out

    def _wilder_rsi_all(arr: np.ndarray, period: int) -> np.ndarray:
        res = np.full(len(arr), 50.0, dtype=float)
        d = np.diff(arr, prepend=arr[0])
        g = np.where(d > 0.0, d, 0.0)
        lo = np.where(d < 0.0, -d, 0.0)
        ag = 0.0
        al = 0.0
        alpha = 1.0 / float(period)
        for k in range(1, len(arr)):
            ag = alpha * g[k] + (1.0 - alpha) * ag
            al = alpha * lo[k] + (1.0 - alpha) * al
            if al <= 1e-12:
                res[k] = 100.0 if ag > 1e-12 else 50.0
            else:
                res[k] = 100.0 - 100.0 / (1.0 + ag / al)
        return res

    rsi3 = _wilder_rsi_all(close_arr, 3)
    streak = np.zeros(n, dtype=float)
    for k in range(1, n):
        if close_arr[k] > close_arr[k - 1]:
            streak[k] = streak[k - 1] + 1.0 if streak[k - 1] > 0.0 else 1.0
        elif close_arr[k] < close_arr[k - 1]:
            streak[k] = streak[k - 1] - 1.0 if streak[k - 1] < 0.0 else -1.0
    srsi2 = _wilder_rsi_all(streak, 2)

    rets = np.zeros(n, dtype=float)
    rets[1:] = (close_arr[1:] / np.maximum(close_arr[:-1], 1e-12)) - 1.0
    prank = np.full(n, 50.0, dtype=float)
    for i in range(10, n):
        lb = min(100, i - 1)
        if lb >= 5:
            win = rets[i - lb: i]
            prank[i] = 100.0 * float(np.mean(win < rets[i]))
    out = np.clip((rsi3 + srsi2 + prank) / 3.0, 0.0, 100.0)
    out[:10] = 50.0
    return out


def _calc_chop14_array(h: np.ndarray, l: np.ndarray, c: np.ndarray, period: int = 14) -> np.ndarray:
    n = len(c)
    out = np.full(n, 50.0, dtype=float)
    pc = np.empty_like(c)
    pc[0] = c[0]
    pc[1:] = c[:-1]
    tr = np.maximum(h - l, np.maximum(np.abs(h - pc), np.abs(l - pc)))
    denom = math.log10(float(period))
    for i in range(period, n):
        s_tr = float(np.sum(tr[i - period + 1: i + 1]))
        hl_rng = float(np.max(h[i - period + 1: i + 1]) - np.min(l[i - period + 1: i + 1]))
        if hl_rng > 1e-12 and s_tr > 1e-12:
            v = 100.0 * math.log10(s_tr / hl_rng) / denom
            if math.isfinite(v):
                out[i] = max(0.0, min(100.0, v))
    return out


def _calc_ker10_array(c: np.ndarray, period: int = 10) -> np.ndarray:
    n = len(c)
    out = np.full(n, 0.5, dtype=float)
    for i in range(period, n):
        net = abs(float(c[i] - c[i - period]))
        path = float(np.sum(np.abs(np.diff(c[i - period: i + 1]))))
        out[i] = max(0.0, min(1.0, net / path)) if path > 1e-12 else 0.0
    return out


def verify_indicator_parity() -> None:
    """Asserts 100% mathematical parity with bot_engine.py causal indicator implementations."""
    rng = np.random.default_rng(42)
    c = 100.0 * np.exp(np.cumsum(rng.normal(0.0005, 0.015, size=260)))
    h = c * (1.0 + rng.uniform(0.002, 0.02, size=260))
    l = c * (1.0 - rng.uniform(0.002, 0.02, size=260))
    crsi_vec = _calc_crsi_array(c)
    chop_vec = _calc_chop14_array(h, l, c, 14)
    ker_vec = _calc_ker10_array(c, 10)
    for idx in (40, 120, 200, 259):
        assert abs(crsi_vec[idx] - bot_engine._calc_connors_rsi_at(c, idx)) < 1e-9, "CRSI parity mismatch!"
        assert abs(chop_vec[idx] - bot_engine._calc_choppiness_index_at(h, l, c, idx, 14)) < 1e-9, "CHOP14 parity mismatch!"
        assert abs(ker_vec[idx] - bot_engine._calc_kaufman_er_at(c, idx, 10)) < 1e-9, "KER10 parity mismatch!"


# ---------------------------------------------------------------------------
# Data Loading / Refreshing
# ---------------------------------------------------------------------------
def _fetch_binance_paged(symbol: str, interval: str, start_ms: int, end_ms: int, max_pages: int = 20) -> pd.DataFrame:
    import urllib.request
    base = "https://fapi.binance.com/fapi/v1/klines" if symbol != "PAXGUSDT" else "https://api.binance.com/api/v3/klines"
    rows: List[List[Any]] = []
    cur = start_ms
    for _ in range(max_pages):
        url = f"{base}?symbol={symbol}&interval={interval}&startTime={cur}&endTime={end_ms}&limit=1000"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 VNStockProBench/2.0"})
        with urllib.request.urlopen(req, timeout=15) as r:
            chunk = json.loads(r.read().decode("utf-8"))
        if not chunk:
            break
        rows.extend(chunk)
        last_ts = int(chunk[-1][0])
        if last_ts <= cur or len(chunk) < 1000:
            break
        cur = last_ts + 1
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame([
        {
            "timestamp": int(x[0]),
            "open": float(x[1]),
            "high": float(x[2]),
            "low": float(x[3]),
            "close": float(x[4]),
            "volume": float(x[5]),
        }
        for x in rows
    ])
    return df.drop_duplicates(subset=["timestamp"]).sort_values("timestamp").reset_index(drop=True)


def ensure_market_cache(cache_dir: Path, refresh: bool = False) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
    cache_dir.mkdir(parents=True, exist_ok=True)
    gp, cp, up = cache_dir / "gold_data.pkl", cache_dir / "crypto_data.pkl", cache_dir / "us_data.pkl"
    if not refresh and gp.exists() and cp.exists() and up.exists():
        with open(gp, "rb") as f:
            gd = pickle.load(f)
        with open(cp, "rb") as f:
            cd = pickle.load(f)
        with open(up, "rb") as f:
            ud = pickle.load(f)
        return gd, cd, ud

    print("[Benchmark] Downloading fresh 6-year OHLCV data into", cache_dir)
    now_dt = datetime.now(timezone.utc)
    start_dt = "2020-07-01"
    end_dt = (now_dt + timedelta(days=1)).strftime("%Y-%m-%d")
    start_ms = int(datetime(2020, 7, 1, tzinfo=timezone.utc).timestamp() * 1000)
    end_ms = int(now_dt.timestamp() * 1000)

    paxg_4h = _fetch_binance_paged("PAXGUSDT", "4h", start_ms, end_ms, max_pages=20)
    paxg_1d = _fetch_binance_paged("PAXGUSDT", "1d", start_ms, end_ms, max_pages=5)
    xau_4h, _ = fetch_ohlcv("XAUUSD", start_date=(now_dt - timedelta(days=720)).strftime("%Y-%m-%d"), end_date=end_dt, interval="4h", bypass_cache=True)
    xau_1d, _ = fetch_ohlcv("XAUUSD", start_date=start_dt, end_date=end_dt, interval="1D", bypass_cache=True)
    xag_4h, _ = fetch_ohlcv("XAGUSD", start_date=(now_dt - timedelta(days=720)).strftime("%Y-%m-%d"), end_date=end_dt, interval="4h", bypass_cache=True)
    xag_1d, _ = fetch_ohlcv("XAGUSD", start_date=start_dt, end_date=end_dt, interval="1D", bypass_cache=True)
    gd = {
        "server_utc": now_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "PAXG_4h": paxg_4h,
        "PAXG_1D": paxg_1d,
        "XAUUSD_4h": xau_4h,
        "XAUUSD_1D": xau_1d,
        "XAGUSD_4h": xag_4h,
        "XAGUSD_1D": xag_1d,
    }
    with open(gp, "wb") as f:
        pickle.dump(gd, f)

    crypto_syms = bot_engine._get_crypto_dynamic_universe()
    c_map: Dict[str, pd.DataFrame] = {}
    for s in crypto_syms:
        try:
            df = _fetch_binance_paged(s, "1d", start_ms, end_ms, max_pages=4)
            if len(df) >= 200:
                c_map[s] = df
        except Exception:
            continue
    cd = {"server_utc": gd["server_utc"], "symbols": c_map}
    with open(cp, "wb") as f:
        pickle.dump(cd, f)

    us_syms = list(dict.fromkeys(["SPY"] + list(SCREENER_PRESET_UNIVERSES["US_ALL"])))
    u_map: Dict[str, pd.DataFrame] = {}
    for s in us_syms:
        try:
            df, _ = fetch_ohlcv(s, start_date=start_dt, end_date=end_dt, interval="1D", bypass_cache=True)
            if df is not None and len(df) >= 220:
                u_map[s] = df.reset_index(drop=True)
        except Exception:
            continue
    ud = {"server_utc": gd["server_utc"], "symbols": u_map}
    with open(up, "wb") as f:
        pickle.dump(ud, f)
    return gd, cd, ud


def ensure_v3_aux_cache(cache_dir: Path, crypto_syms: List[str], refresh: bool = False) -> Tuple[Dict[str, pd.DataFrame], Dict[str, pd.DataFrame]]:
    """Loads or fetches 6Y Macro 1D (DX-Y.NYB, ^TNX) & Binance 8h Funding Rate history for V3 parity."""
    mp, fp = cache_dir / "macro_1d.pkl", cache_dir / "crypto_funding.pkl"
    macro_data: Dict[str, pd.DataFrame] = {}
    fund_data: Dict[str, pd.DataFrame] = {}
    if not refresh and mp.exists() and fp.exists():
        with open(mp, "rb") as f:
            macro_data = pickle.load(f)
        with open(fp, "rb") as f:
            fund_data = pickle.load(f)
        return macro_data, fund_data

    import urllib.request
    from global_market import fetch_yahoo_ohlcv

    now_ts = int(datetime.now(timezone.utc).timestamp())
    from_ts = int(datetime(2020, 7, 1, tzinfo=timezone.utc).timestamp())
    for y_sym in ("DX-Y.NYB", "^TNX"):
        try:
            df_m = fetch_yahoo_ohlcv(y_sym, y_sym, "1D", from_ts, now_ts, lambda df, _: df)
            if df_m is not None and len(df_m) >= 200:
                macro_data[y_sym] = df_m.reset_index(drop=True)
        except Exception:
            continue
    if macro_data:
        with open(mp, "wb") as f:
            pickle.dump(macro_data, f)

    start_ms = from_ts * 1000
    end_ms = now_ts * 1000
    for sym in crypto_syms:
        rows: List[Dict[str, Any]] = []
        cur = start_ms
        for _ in range(10):
            url = f"https://fapi.binance.com/fapi/v1/fundingRate?symbol={sym}&startTime={cur}&endTime={end_ms}&limit=1000"
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 VNStockProBench/3.0"})
                with urllib.request.urlopen(req, timeout=12) as r:
                    chunk = json.loads(r.read().decode("utf-8"))
                if not chunk:
                    break
                for x in chunk:
                    rows.append({"timestamp": int(x["fundingTime"]), "rate": float(x["fundingRate"])})
                last_t = int(chunk[-1]["fundingTime"])
                if last_t <= cur or len(chunk) < 1000:
                    break
                cur = last_t + 1
            except Exception:
                break
        if rows:
            fund_data[sym] = pd.DataFrame(rows).drop_duplicates(subset=["timestamp"]).sort_values("timestamp").reset_index(drop=True)
    if fund_data:
        with open(fp, "wb") as f:
            pickle.dump(fund_data, f)
    return macro_data, fund_data


# ---------------------------------------------------------------------------
# Feature Preparation (100% Causal)
# ---------------------------------------------------------------------------
def prepare_gold_symbol(
    sym: str,
    df_4h: pd.DataFrame,
    df_1d: pd.DataFrame,
    macro_data: Optional[Dict[str, pd.DataFrame]] = None,
) -> Dict[str, Any]:
    df = df_4h.reset_index(drop=True).copy()
    df = attach_all_indicators(df)
    ts = df["timestamp"].to_numpy(dtype=np.int64)
    hb, hs = _build_htf_trend_masks(df, ts, "1D", htf_df=df_1d.reset_index(drop=True))
    extra = compute_extra_indicator_signals(df, ["BOLL", "SAR", "TSI"])
    g_boll_b = extra["BOLL"][0]
    g_sar_b = extra["SAR"][0]
    g_tsi_b = extra["TSI"][0]
    g_macd_b = ((df["cm_macd"] > df["cm_signal"]) & (df["cm_hist"] >= df["cm_hist"].shift(1))).fillna(False).to_numpy(dtype=bool)
    g_ww_b = (df["ww_wave"].to_numpy(dtype=int) == 1)
    c5_b = g_boll_b.astype(int) + g_sar_b.astype(int) + g_tsi_b.astype(int) + g_macd_b.astype(int) + g_ww_b.astype(int)

    hc = df_1d["close"].astype(float)
    he140 = hc.ewm(span=140, adjust=False).mean().to_numpy(dtype=float)
    hc_arr = hc.to_numpy(dtype=float)
    hts = df_1d["timestamp"].to_numpy(dtype=np.int64)
    wk_b = np.ones(len(df), dtype=bool)
    wk_s = np.ones(len(df), dtype=bool)
    for i in range(len(df)):
        pos_w = int(np.searchsorted(hts, int(ts[i]) - 86_400_000, side="right")) - 1
        if pos_w >= 0:
            wk_b[i] = bool(hc_arr[pos_w] > he140[pos_w])
            wk_s[i] = bool(hc_arr[pos_w] < he140[pos_w])

    c_s = df["close"].astype(float)
    h_arr = df["high"].to_numpy(dtype=float)
    l_arr = df["low"].to_numpy(dtype=float)
    c_arr = c_s.to_numpy(dtype=float)
    rng = np.maximum(h_arr - l_arr, 1e-9)

    hawkish = np.zeros(len(df), dtype=bool)
    if macro_data and "DX-Y.NYB" in macro_data and "^TNX" in macro_data:
        dxy_df = macro_data["DX-Y.NYB"]
        tnx_df = macro_data["^TNX"]
        dxy_c = dxy_df["close"].astype(float)
        dxy_e50 = dxy_c.ewm(span=50, adjust=False).mean().to_numpy(dtype=float)
        dxy_arr = dxy_c.to_numpy(dtype=float)
        dxy_ts = dxy_df["timestamp"].to_numpy(dtype=np.int64)
        tnx_c = tnx_df["close"].astype(float)
        tnx_e50 = tnx_c.ewm(span=50, adjust=False).mean().to_numpy(dtype=float)
        tnx_arr = tnx_c.to_numpy(dtype=float)
        tnx_ts = tnx_df["timestamp"].to_numpy(dtype=np.int64)
        for i in range(len(df)):
            p1 = int(np.searchsorted(dxy_ts, int(ts[i]) - 86_400_000, side="right")) - 1
            p2 = int(np.searchsorted(tnx_ts, int(ts[i]) - 86_400_000, side="right")) - 1
            if p1 >= 5 and p2 >= 5:
                hawkish[i] = bool(dxy_arr[p1] > dxy_e50[p1] and dxy_e50[p1] > dxy_e50[p1 - 5] and tnx_arr[p2] > tnx_e50[p2])

    return {
        "sym": sym,
        "ts": ts,
        "o": df["open"].to_numpy(dtype=float),
        "h": h_arr,
        "l": l_arr,
        "c": c_arr,
        "atr": _calc_atr_series(df),
        "adx": df["adx"].fillna(20.0).to_numpy(dtype=float),
        "rsi2": _calc_rsi2_series(c_s),
        "crsi": _calc_crsi_array(c_arr),
        "ibs": (c_arr - l_arr) / rng,
        "ema4": c_s.ewm(span=4, adjust=False).mean().to_numpy(dtype=float),
        "chop14": _calc_chop14_array(h_arr, l_arr, c_arr, 14),
        "c5_b": c5_b,
        "htf_bull": np.asarray(hb, dtype=bool),
        "htf_bear": np.asarray(hs, dtype=bool),
        "wk_bull": wk_b,
        "wk_bear": wk_s,
        "hawkish": hawkish,
        "ts_map": {int(t): i for i, t in enumerate(ts)},
    }


def prepare_crypto_universe(
    symbols_dict: Dict[str, pd.DataFrame],
    funding_data: Optional[Dict[str, pd.DataFrame]] = None,
) -> Tuple[Dict[str, Dict[str, Any]], Dict[int, Dict[str, Any]], Dict[int, float]]:
    prepped: Dict[str, Dict[str, Any]] = {}
    for sym, raw_df in symbols_dict.items():
        df = raw_df.reset_index(drop=True).copy()
        st_df = compute_supertrend(df, 10, 3.0)
        c_s = df["close"].astype(float)
        c_arr = c_s.to_numpy(dtype=float)
        ts = df["timestamp"].to_numpy(dtype=np.int64)
        f_3d = np.full(len(ts), 0.0001, dtype=float)
        if funding_data and sym in funding_data and len(funding_data[sym]) > 10:
            fdf = funding_data[sym]
            fts = fdf["timestamp"].to_numpy(dtype=np.int64)
            fr = fdf["rate"].to_numpy(dtype=float)
            f9 = pd.Series(fr).rolling(9, min_periods=3).mean().fillna(0.0001).to_numpy(dtype=float)
            for i, t_v in enumerate(ts):
                p = int(np.searchsorted(fts, int(t_v), side="right")) - 1
                if p >= 0:
                    f_3d[i] = float(f9[p])
        prepped[sym] = {
            "sym": sym,
            "ts": ts,
            "o": df["open"].to_numpy(dtype=float),
            "h": df["high"].to_numpy(dtype=float),
            "l": df["low"].to_numpy(dtype=float),
            "c": c_arr,
            "atr": _calc_atr_series(df),
            "ema20": c_s.ewm(span=20, adjust=False).mean().to_numpy(dtype=float),
            "ema50": c_s.ewm(span=50, adjust=False).mean().to_numpy(dtype=float),
            "ema140": c_s.ewm(span=140, adjust=False).mean().to_numpy(dtype=float),
            "rsi2": _calc_rsi2_series(c_s),
            "ker10": _calc_ker10_array(c_arr, 10),
            "st": st_df["st_trend"].fillna(0).to_numpy(dtype=int),
            "f_3d": f_3d,
            "ts_map": {int(t): i for i, t in enumerate(ts)},
        }

    btc = prepped["BTCUSDT"]
    btc_reg: Dict[int, Dict[str, Any]] = {}
    btc_vol10: Dict[int, float] = {}
    for i, t in enumerate(btc["ts"]):
        ti = int(t)
        v20 = 0.50
        if i >= 20:
            w = btc["c"][i - 20: i + 1]
            if np.all(w > 0):
                vv = float(np.std(np.diff(np.log(w))) * math.sqrt(365.0))
                if math.isfinite(vv) and vv > 0:
                    v20 = vv
        v10 = 0.50
        if i >= 10:
            w = btc["c"][i - 10: i + 1]
            if np.all(w > 0):
                vv = float(np.std(np.diff(np.log(w))) * math.sqrt(365.0))
                if math.isfinite(vv) and vv > 0:
                    v10 = vv
        btc_reg[ti] = {
            "is_bull": bool(btc["c"][i] > btc["ema50"][i]),
            "st_dir": int(btc["st"][i]),
            "ann_vol": v20,
        }
        btc_vol10[ti] = v10
    return prepped, btc_reg, btc_vol10


def prepare_us_universe(symbols_dict: Dict[str, pd.DataFrame]) -> Tuple[Dict[str, Dict[str, Any]], Dict[int, Dict[str, Any]]]:
    prepped: Dict[str, Dict[str, Any]] = {}
    for sym, raw_df in symbols_dict.items():
        df = raw_df.reset_index(drop=True).copy()
        c_s = df["close"].astype(float)
        h_s = df["high"].astype(float)
        l_s = df["low"].astype(float)
        v_s = df["volume"].astype(float) if "volume" in df.columns else pd.Series(np.ones(len(df)))
        hl_rng = (h_s - l_s).replace(0, np.nan)
        mfv = (((c_s - l_s) - (h_s - c_s)) / hl_rng).fillna(0.0) * v_s
        cmf = (mfv.rolling(20, min_periods=10).sum() / v_s.rolling(20, min_periods=10).sum().replace(0, np.nan)).fillna(0.0).to_numpy(dtype=float)
        c_arr = c_s.to_numpy(dtype=float)
        ts = df["timestamp"].to_numpy(dtype=np.int64)
        st_df = compute_supertrend(df, 10, 3.0)
        prepped[sym] = {
            "sym": sym,
            "ts": ts,
            "dates": [_date_str(int(t)) for t in ts],
            "o": df["open"].to_numpy(dtype=float),
            "h": h_s.to_numpy(dtype=float),
            "l": l_s.to_numpy(dtype=float),
            "c": c_arr,
            "atr": _calc_atr_series(df),
            "ema4": c_s.ewm(span=4, adjust=False).mean().to_numpy(dtype=float),
            "ema50": c_s.ewm(span=50, adjust=False).mean().to_numpy(dtype=float),
            "ma200": c_s.rolling(200, min_periods=100).mean().to_numpy(dtype=float),
            "h252": h_s.rolling(252, min_periods=100).max().to_numpy(dtype=float),
            "rsi2": _calc_rsi2_series(c_s),
            "crsi": _calc_crsi_array(c_arr),
            "cmf": cmf,
            "st": st_df["st_trend"].fillna(0).to_numpy(dtype=int),
            "ker10": _calc_ker10_array(c_arr, 10),
        }
        prepped[sym]["date_map"] = {d: i for i, d in enumerate(prepped[sym]["dates"])}

    spy = prepped["SPY"]
    spy_reg: Dict[int, Dict[str, Any]] = {}
    for i, t in enumerate(spy["ts"]):
        ti = int(t)
        v20 = 0.14
        if i >= 20:
            w = spy["c"][i - 20: i + 1]
            if np.all(w > 0):
                vv = float(np.std(np.diff(np.log(w))) * math.sqrt(252.0))
                if math.isfinite(vv) and vv > 0:
                    v20 = vv
        spy_reg[ti] = {
            "is_bull": bool(spy["c"][i] > spy["ema50"][i]),
            "ema50_up": bool(i >= 5 and spy["ema50"][i] > spy["ema50"][i - 5]),
            "ann_vol_20": v20,
            "is_death_cross": bool(np.isfinite(spy["ma200"][i]) and spy["c"][i] < spy["ma200"][i] and spy["ema50"][i] < spy["ma200"][i]),
        }
    return prepped, spy_reg


# ---------------------------------------------------------------------------
# Pillar Simulators (Exact Exchange Min-Lot, Fees, Funding, Causal Execution)
# ---------------------------------------------------------------------------
def sim_gold(
    prepped: Dict[str, Dict[str, Any]],
    cap: float,
    sy: int,
    ey: int,
    use_min_lot: bool = True,
    cfg: Optional[Dict[str, Any]] = None,
    fee_mult: float = 1.0,
) -> Tuple[Dict[str, float], List[Dict[str, Any]]]:
    cfg = cfg or {}
    fee_side = 0.00008 * fee_mult  # Exness Raw Spread Gold/Silver CFD
    bar_ms = 4 * 3600 * 1000
    all_ts = sorted({int(t) for d in prepped.values() for t in d["ts"] if sy <= _year_of(int(t)) <= ey})
    eq = float(cap)
    open_pos: Dict[str, Dict[str, Any]] = {}
    cd_until: Dict[str, int] = {}
    trades: List[Dict[str, Any]] = []
    deq: Dict[str, float] = {}

    trail_after_r = float(cfg.get("trail_after_r", 0.0))
    trail_mult = float(cfg.get("trail_mult", 5.0))
    bull_mr_long = bool(cfg.get("bull_mr_long", False))
    bull_mr_rsi = float(cfg.get("bull_mr_rsi", 15.0))
    bull_mr_crsi = float(cfg.get("bull_mr_crsi", 22.0))
    bull_mr_ibs = float(cfg.get("bull_mr_ibs", 0.30))
    bull_mr_risk = float(cfg.get("bull_mr_risk", 2.0))
    short_ibs_min = float(cfg.get("short_ibs_min", 0.0))
    hawk_scale = float(cfg.get("hawk_scale", 1.0))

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
                ex = min(bo, p["sl"])
                rsn = "HARD_SL"
            elif side == "SHORT" and bh >= p["sl"]:
                ex = max(bo, p["sl"])
                rsn = "HARD_SL"
            elif side == "LONG" and kind == "TR" and d["htf_bear"][idx]:
                ex = bc
                rsn = "1D_BEAR"
            elif side == "LONG" and kind == "MR" and (bc > d["ema4"][idx] or d["rsi2"][idx] > 75.0 or days_h >= 3.0):
                ex = bc
                rsn = "MR_LONG_EXIT"
            elif side == "SHORT" and kind == "MR" and (bc < d["ema4"][idx] or d["rsi2"][idx] < 25.0 or days_h >= 3.0):
                ex = bc
                rsn = "MR_SHORT_EXIT"

            if ex is not None:
                gross = ((ex - p["entry"]) * p["qty"]) if side == "LONG" else ((p["entry"] - ex) * p["qty"])
                net = gross - p["fee"] - abs(p["qty"] * ex) * fee_side
                eq = max(10.0, eq + net)
                trades.append({"sym": sym, "side": side, "kind": kind, "close_year": _year_of(t), "pnl_usd": net, "reason": rsn})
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
                    add_q = min(p["iq"], max(0.0, eq * 6.0 * 1.05 - tot_not) / max(ppx, 1e-9))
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
                cands.append((100.0 + float(d["adx"][idx]), sym, "LONG", "TR", bc, bc - 2.0 * atr_v, 2.0, lm))
            elif bull_mr_long and d["htf_bull"][idx] and d["wk_bull"][idx] and d["rsi2"][idx] < bull_mr_rsi and d["crsi"][idx] < bull_mr_crsi and d["ibs"][idx] <= bull_mr_ibs:
                cands.append((80.0 + (bull_mr_rsi - d["rsi2"][idx]), sym, "LONG", "MR", bc, bc - 2.5 * atr_v, bull_mr_risk, lm))
            elif d["htf_bear"][idx] and d["wk_bear"][idx] and d["rsi2"][idx] > 88.0 and d["ibs"][idx] >= short_ibs_min:
                cands.append((float(d["rsi2"][idx]), sym, "SHORT", "MR", bc, bc + 2.5 * atr_v, 2.0, 1.0))

        cands.sort(key=lambda x: x[0], reverse=True)
        for _, sym, side, kind, ep, sl, eff_r, lm in cands:
            if len(open_pos) >= 2:
                break
            ex_not = sum(abs(op["qty"] * op["last"]) for op in open_pos.values())
            cur_r = sum(max(0.0, ((op["entry"] - op["sl"]) if op["side"] == "LONG" else (op["sl"] - op["entry"])) * op["qty"]) for op in open_pos.values())
            avail_m = max(0.0, eq - sum(abs(op["qty"] * op["last"]) / 20.0 for op in open_pos.values()))
            qty, notl, mrg, _ = bot_engine.compute_risk_sized_order(eq, ep, sl, eff_r, 6.0, 2, ex_not, vol_scale=lm)
            if use_min_lot:
                acct_s = {"mode": "LIVE", "exchange": "EXNESS_CFD", "mt5_bridge": {"configured": True}, "daily_max_loss_pct": 6.0, "max_slots": 2}
                ok_g, qty, notl, mrg, _ = bot_engine._apply_exchange_minimum_guard(
                    acct=acct_s, exec_mode="LIVE", sym=sym, strat_market="GOLD",
                    live_p=ep, sl_ref=sl, eq_now=eq, risk_pct=eff_r, max_lev=6.0, usable_margin=avail_m * 0.92,
                    qty=qty, notional_usd=notl, margin_usd=mrg,
                    current_open_risk_pct=(cur_r / max(eq, 1e-9)) * 100.0, existing_notional=ex_not, daily_max_loss_pct=6.0,
                )
                if not ok_g:
                    continue
            if qty <= 0:
                continue
            open_pos[sym] = {
                "sym": sym, "side": side, "kind": kind, "entry": ep, "ie": ep, "qty": qty, "iq": qty,
                "sl": sl, "sd": abs(ep - sl), "be": False, "pyr": False,
                "best": ep, "fee": notl * fee_side, "open_ts": t, "last": ep,
            }
        upnl = sum((((op["last"] - op["entry"]) if op["side"] == "LONG" else (op["entry"] - op["last"])) * op["qty"] - op["fee"]) for op in open_pos.values())
        deq[_date_str(t)] = max(10.0, eq + upnl)
    return deq, trades


def sim_crypto(
    prepped: Dict[str, Dict[str, Any]],
    btc_reg: Dict[int, Dict[str, Any]],
    btc_vol10: Dict[int, float],
    cap: float,
    sy: int,
    ey: int,
    cfg: Optional[Dict[str, Any]] = None,
    fee_mult: float = 1.0,
) -> Tuple[Dict[str, float], List[Dict[str, Any]]]:
    cfg = cfg or {}
    bluechips = bot_engine._CRYPTO_MR_BLUECHIP_15
    fee_open, fee_close = 0.0004 * fee_mult, 0.0006 * fee_mult
    fund_per_day = 0.0003 * fee_mult
    max_slots, max_mr_slots, max_new_per_day = 5, 2, 2
    day_ms = 86_400_000

    max_short_slots = int(cfg.get("max_short_slots", 2))
    max_port_risk_pct = float(cfg.get("max_port_risk_pct", 0.0))
    short_pyr = float(cfg.get("short_pyr", 0.0))
    max_ext_atr = float(cfg.get("max_ext_atr", 0.0))
    vol_target = float(cfg.get("vol_target", 0.60))
    use_vol10 = bool(cfg.get("use_vol10", False))
    bear_e20_rej_short = bool(cfg.get("bear_e20_rej_short", False))
    fund_cap_3d = float(cfg.get("fund_cap_3d", 0.0))

    all_ts = sorted({int(t) for t in prepped["BTCUSDT"]["ts"] if sy <= _year_of(int(t)) <= ey})
    eq = float(cap)
    open_pos: Dict[str, Dict[str, Any]] = {}
    cd_until: Dict[str, int] = {}
    trades: List[Dict[str, Any]] = []
    deq: Dict[str, float] = {}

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
            ex = None
            rsn = None

            if side == "LONG" and bl <= p["sl"]:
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
                eq = max(10.0, eq + net)
                trades.append({"sym": sym, "side": side, "kind": kind, "close_year": _year_of(t), "pnl_usd": net, "reason": rsn})
                if rsn == "HARD_SL" and net < 0:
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
                if side == "LONG" and p["be"] and not p["pyr"] and bh >= p["ie"] + 1.8 * p["sd"]:
                    ppx = max(bo, p["ie"] + 1.8 * p["sd"])
                    lev_p = 2.0 if sym in ("BTCUSDT", "ETHUSDT") else 1.5
                    add_q = min(p["iq"] * 0.5, ((eq / max_slots) * lev_p * 0.90) / max(ppx, 1e-9))
                    if add_q * ppx >= (100.0 if sym in ("BTCUSDT", "ETHUSDT") else 20.0):
                        nq = p["qty"] + add_q
                        p["entry"] = (p["entry"] * p["qty"] + ppx * add_q) / nq
                        p["qty"] = nq
                        p["fee"] += add_q * ppx * fee_close
                        p["sl"] = max(p["sl"], p["ie"] + 0.25 * p["sd"])
                        p["pyr"] = True
                elif side == "SHORT" and short_pyr > 0 and p["be"] and not p["pyr"] and bl <= p["ie"] - 1.8 * p["sd"]:
                    ppx = min(bo, p["ie"] - 1.8 * p["sd"])
                    lev_p = 2.0 if sym in ("BTCUSDT", "ETHUSDT") else 1.5
                    add_q = min(p["iq"] * short_pyr, ((eq / max_slots) * lev_p * 0.90) / max(ppx, 1e-9))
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

        breg = btc_reg.get(t, {"is_bull": True, "st_dir": 1, "ann_vol": 0.50})
        btc_bull = bool(breg["is_bull"])
        btc_bear = (not btc_bull) and (int(breg["st_dir"]) == -1)
        eff_vol = max(breg["ann_vol"], btc_vol10.get(t, 0.50)) if use_vol10 else breg["ann_vol"]
        vol_mult = max(0.45, vol_target / eff_vol) if eff_vol > vol_target else 1.0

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
            atr_pct = atr_v / max(bc, 1e-9)
            low_atr_pts = max(0.0, min(50.0, 50.0 - atr_pct * 500.0))
            ext_atr = (bc - e50) / max(atr_v, 1e-9)
            fv = float(d["f_3d"][idx]) if "f_3d" in d else 0.0001

            if ker_ok and st_now == 1 and st_prev == -1 and bc > e50 and wk_bull and btc_ok:
                if max_ext_atr > 0 and ext_atr > max_ext_atr:
                    continue
                if fund_cap_3d > 0 and fv > fund_cap_3d:
                    continue
                cands.append((100.0 + low_atr_pts, sym, "LONG", "TR", bc, bc - 2.5 * atr_v, 2.5 * vol_mult))
            elif sym in bluechips and bc > e50 and wk_bull and btc_ok and d["rsi2"][idx] < 12.0:
                if fund_cap_3d > 0 and fv > fund_cap_3d:
                    continue
                cands.append((min(99.9, 50.0 + low_atr_pts * 0.5 + (12.0 - d["rsi2"][idx])), sym, "LONG", "MR", bc, bc - 2.5 * atr_v, 2.5 * vol_mult))
            elif ker_ok and btc_bear and bc < e50 and e50 < e140:
                if fund_cap_3d > 0 and fv < -fund_cap_3d:
                    continue
                if st_now == -1 and st_prev == 1:
                    cands.append((105.0 + low_atr_pts, sym, "SHORT", "TR", bc, bc + 2.5 * atr_v, 2.0 * vol_mult))
                elif bear_e20_rej_short and st_now == -1 and d["h"][idx] >= d["ema20"][idx] and bc < d["ema20"][idx] and d["c"][idx - 1] >= d["ema20"][idx - 1]:
                    cands.append((102.0 + low_atr_pts, sym, "SHORT", "TR", bc, bc + 2.5 * atr_v, 2.0 * vol_mult))

        cands.sort(key=lambda x: x[0], reverse=True)
        opened_today = 0
        for _, sym, side, kind, ep, sl, eff_r in cands:
            if len(open_pos) >= max_slots or opened_today >= max_new_per_day:
                break
            if kind == "MR" and sum(1 for op in open_pos.values() if op["kind"] == "MR") >= max_mr_slots:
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
            lev = 2.0 if sym in ("BTCUSDT", "ETHUSDT") else 1.5
            ex_not = sum(abs(op["qty"] * op["last"]) for op in open_pos.values())
            avail_m = max(0.0, eq - sum(abs(op["qty"] * op["last"]) / op["lev"] for op in open_pos.values()))
            qty, notl, mrg, _ = bot_engine.compute_risk_sized_order(eq, ep, sl, eff_r, lev, max_slots, ex_not)
            min_not = 100.0 if sym in ("BTCUSDT", "ETHUSDT") else 20.0
            if notl < min_not:
                rq = min_not / ep
                if (abs(ep - sl) * rq / max(eq, 1e-9)) * 100.0 <= min(eff_r * 1.35, 6.5) and (min_not / lev) <= avail_m * 0.92:
                    qty, notl, mrg = rq, min_not, min_not / lev
                else:
                    continue
            if mrg > avail_m * 0.92:
                mrg = avail_m * 0.90
                notl = mrg * lev
                qty = notl / ep
                if notl < min_not:
                    continue
            open_pos[sym] = {
                "sym": sym, "side": side, "kind": kind, "lev": lev, "entry": ep, "ie": ep, "qty": qty, "iq": qty,
                "sl": sl, "sd": abs(ep - sl), "be": False, "pyr": False, "best": ep, "fee": notl * fee_open, "funding": 0.0, "open_ts": t, "last": ep,
            }
            opened_today += 1
        upnl = sum((((op["last"] - op["entry"]) if op["side"] == "LONG" else (op["entry"] - op["last"])) * op["qty"] - op["fee"] - op["funding"]) for op in open_pos.values())
        deq[_date_str(t)] = max(10.0, eq + upnl)
    return deq, trades


def sim_us(
    prepped: Dict[str, Dict[str, Any]],
    spy_reg: Dict[int, Dict[str, Any]],
    cap: float,
    sy: int,
    ey: int,
    use_min_lot: bool = True,
    cfg: Optional[Dict[str, Any]] = None,
    fee_mult: float = 1.0,
) -> Tuple[Dict[str, float], List[Dict[str, Any]]]:
    cfg = cfg or {}
    fee_side = 0.0001 * fee_mult  # Exness US Stock CFD Raw Spread
    max_slots = 5
    spy = prepped["SPY"]
    spy_dates = [(_date_str(int(t)), int(t)) for t in spy["ts"] if sy <= _year_of(int(t)) <= ey]
    eq = float(cap)
    open_pos: Dict[str, Dict[str, Any]] = {}
    cd_idx: Dict[str, int] = {}
    p_in: List[Tuple[Any, ...]] = []
    p_out: Dict[str, str] = {}
    trades: List[Dict[str, Any]] = []
    deq: Dict[str, float] = {}

    mr_above_e50 = bool(cfg.get("mr_above_e50", False))
    spy_e50_up = bool(cfg.get("spy_e50_up", False))
    vol_target = float(cfg.get("vol_target", 0.0))
    dc_bear_core = bool(cfg.get("dc_bear_core", False))
    max_short_slots = int(cfg.get("max_short_slots", 2))
    short_risk = float(cfg.get("short_risk", 1.8))

    for day_i, (dstr, t) in enumerate(spy_dates):
        for sym, rsn in list(p_out.items()):
            if sym not in open_pos:
                continue
            d = prepped[sym]
            idx = d["date_map"].get(dstr)
            if idx is None:
                continue
            p = open_pos[sym]
            ex = d["o"][idx]
            gross = ((ex - p["entry"]) * p["qty"]) if p["side"] == "LONG" else ((p["entry"] - ex) * p["qty"])
            net = gross - p["fee"] - abs(p["qty"] * ex) * fee_side
            eq = max(10.0, eq + net)
            trades.append({"sym": sym, "side": p["side"], "kind": p["kind"], "close_year": _year_of(t), "pnl_usd": net, "reason": rsn})
            del open_pos[sym]
        p_out.clear()

        p_in.sort(key=lambda x: x[0], reverse=True)
        for _, sym, side, kind, sig_c, sig_atr, eff_r in p_in:
            if len(open_pos) >= max_slots or sym in open_pos:
                continue
            if side == "SHORT" and sum(1 for op in open_pos.values() if op["side"] == "SHORT") >= max_short_slots:
                continue
            d = prepped[sym]
            idx = d["date_map"].get(dstr)
            if idx is None:
                continue
            op = d["o"][idx]
            if op <= 0 or sig_c <= 0:
                continue
            gap = (op / sig_c) - 1.0
            if side == "LONG" and (gap > 0.01 or gap < -0.05):
                continue
            if side == "SHORT" and (gap < -0.02 or gap > 0.04):
                continue
            if side == "LONG":
                ssl = round(op - 2.5 * sig_atr, 2)
                hsl = round(op - 4.5 * sig_atr, 2)
            else:
                ssl = round(op + 2.5 * sig_atr, 2)
                hsl = ssl
            if ssl <= 0 or hsl <= 0:
                continue
            ex_not = sum(abs(o["qty"] * o["last"]) for o in open_pos.values())
            cur_r = sum(max(0.0, ((o["entry"] - o["ssl"]) if o["side"] == "LONG" else (o["ssl"] - o["entry"])) * o["qty"]) for o in open_pos.values())
            avail_m = max(0.0, eq - sum(abs(o["qty"] * o["last"]) / 5.0 for o in open_pos.values()))
            qty, notl, mrg, _ = bot_engine.compute_risk_sized_order(eq, op, ssl, eff_r, 2.0, max_slots, ex_not)
            if use_min_lot:
                acct_s = {"mode": "LIVE", "exchange": "EXNESS_CFD", "mt5_bridge": {"configured": True}, "daily_max_loss_pct": 5.0, "max_slots": max_slots}
                ok_g, qty, notl, mrg, _ = bot_engine._apply_exchange_minimum_guard(
                    acct=acct_s, exec_mode="LIVE", sym=sym, strat_market="US_STOCK",
                    live_p=op, sl_ref=ssl, eq_now=eq, risk_pct=eff_r, max_lev=2.0, usable_margin=avail_m * 0.92,
                    qty=qty, notional_usd=notl, margin_usd=mrg,
                    current_open_risk_pct=(cur_r / max(eq, 1e-9)) * 100.0, existing_notional=ex_not, daily_max_loss_pct=5.0,
                )
                if not ok_g:
                    continue
            if qty <= 0:
                continue
            open_pos[sym] = {
                "sym": sym, "side": side, "kind": kind, "entry": op, "ie": op, "qty": qty,
                "ssl": ssl, "hsl": hsl, "sd": abs(op - ssl), "best": op, "be": False,
                "fee": notl * fee_side, "open_ts": t, "last": op,
            }
        p_in.clear()

        for sym in list(open_pos.keys()):
            d = prepped[sym]
            idx = d["date_map"].get(dstr)
            if idx is None:
                continue
            p = open_pos[sym]
            bo, bh, bl, bc = d["o"][idx], d["h"][idx], d["l"][idx], d["c"][idx]
            atr_v = d["atr"][idx]
            days_h = (t - p["open_ts"]) / 86_400_000.0
            if p["side"] == "LONG" and bl <= p["hsl"]:
                ex = min(bo, p["hsl"])
                net = (ex - p["entry"]) * p["qty"] - p["fee"] - abs(p["qty"] * ex) * fee_side
                eq = max(10.0, eq + net)
                trades.append({"sym": sym, "side": "LONG", "kind": p["kind"], "close_year": _year_of(t), "pnl_usd": net, "reason": "HARD_SL"})
                cd_idx[sym] = day_i + 1
                del open_pos[sym]
                continue
            if p["side"] == "SHORT" and bh >= p["hsl"]:
                ex = max(bo, p["hsl"])
                net = (p["entry"] - ex) * p["qty"] - p["fee"] - abs(p["qty"] * ex) * fee_side
                eq = max(10.0, eq + net)
                trades.append({"sym": sym, "side": "SHORT", "kind": p["kind"], "close_year": _year_of(t), "pnl_usd": net, "reason": "HARD_SL"})
                cd_idx[sym] = day_i + 2
                del open_pos[sym]
                continue
            p["last"] = bc
            if p["side"] == "LONG":
                if t >= p["open_ts"] and (bc > d["ema4"][idx] or d["rsi2"][idx] > 75.0 or days_h >= 16.0):
                    p_out[sym] = "MR_EXIT"
            elif p["side"] == "SHORT" and p["kind"] == "TR":
                p["best"] = min(p["best"], bl, bc)
                if not p["be"] and bl <= p["ie"] - 1.5 * p["sd"]:
                    p["hsl"] = min(p["hsl"], p["ie"] - 0.15 * p["sd"])
                    p["be"] = True
                csl = max(p["best"] + 3.0 * atr_v, bc * 1.002)
                if csl < p["hsl"]:
                    p["hsl"] = csl
                if t > p["open_ts"] and (not spy_reg.get(t, {}).get("is_death_cross", False)):
                    p_out[sym] = "CORE_SHORT_EXIT"

        sreg = spy_reg.get(t, {"is_bull": False, "ema50_up": True, "ann_vol_20": 0.14, "is_death_cross": False})
        svol = float(sreg["ann_vol_20"])
        vol_mult = min(1.0, max(0.45, vol_target / svol)) if (vol_target > 0 and svol > vol_target) else 1.0

        if sreg["is_bull"] and ((not spy_e50_up) or sreg["ema50_up"]):
            for sym, d in prepped.items():
                if sym == "SPY" or sym in open_pos or cd_idx.get(sym, -1) >= day_i:
                    continue
                idx = d["date_map"].get(dstr)
                if idx is None or idx < 205:
                    continue
                bc, m2 = d["c"][idx], d["ma200"][idx]
                if not np.isfinite(m2) or bc <= m2 or d["ema50"][idx] <= m2:
                    continue
                if mr_above_e50 and bc <= d["ema50"][idx]:
                    continue
                if d["rsi2"][idx] < 20.0 and d["crsi"][idx] < 18.0 and d["cmf"][idx] > 0.0:
                    h252 = d["h252"][idx] if np.isfinite(d["h252"][idx]) and d["h252"][idx] > 0 else bc
                    near52 = max(0.0, min(1.0, bc / h252))
                    p_in.append((100.0 + near52 * 50.0, sym, "LONG", "MR", bc, d["atr"][idx], 2.5 * vol_mult))

        if dc_bear_core and sreg["is_death_cross"] and (not sreg["is_bull"]):
            for sym in ("QQQ", "SPY", "IWM"):
                if sym not in prepped or sym in open_pos or cd_idx.get(sym, -1) >= day_i:
                    continue
                d = prepped[sym]
                idx = d["date_map"].get(dstr)
                if idx is None or idx < 205:
                    continue
                bc = d["c"][idx]
                if d["st"][idx] == -1 and bc < d["ema50"][idx] and d["ker10"][idx] >= 0.25:
                    p_in.append((120.0, sym, "SHORT", "TR", bc, d["atr"][idx], short_risk * vol_mult))

        upnl = sum((((o["last"] - o["entry"]) if o["side"] == "LONG" else (o["entry"] - o["last"])) * o["qty"] - o["fee"]) for o in open_pos.values())
        deq[dstr] = max(10.0, eq + upnl)
    return deq, trades


# ---------------------------------------------------------------------------
# Metrics & Portfolio Aggregation
# ---------------------------------------------------------------------------
def combine_daily_curves(curves: List[Tuple[float, Dict[str, float]]]) -> Dict[str, float]:
    all_dates = sorted({d for _, c in curves for d in c.keys()})
    combined: Dict[str, float] = {}
    last_vals = [init_c for init_c, _ in curves]
    for d in all_dates:
        tot = 0.0
        for i, (_, c) in enumerate(curves):
            if d in c:
                last_vals[i] = c[d]
            tot += last_vals[i]
        combined[d] = tot
    return combined


def summarize_curve(
    init_cap: float,
    daily_eq: Dict[str, float],
    trades: List[Dict[str, Any]],
    year_filter: Optional[int] = None,
    ann_days: float = 365.0,
) -> Dict[str, Any]:
    dates = sorted(daily_eq.keys())
    if year_filter is not None:
        yr_dates = [d for d in dates if d.startswith(f"{year_filter}-")]
        prev_dates = [d for d in dates if d < f"{year_filter}-01-01"]
        start_eq = daily_eq[prev_dates[-1]] if prev_dates else init_cap
        end_eq = daily_eq[yr_dates[-1]] if yr_dates else start_eq
        eq_seq = [start_eq] + [daily_eq[d] for d in yr_dates]
        tr = [t for t in trades if t["close_year"] == year_filter]
        yrs_n = 1.0
    else:
        start_eq = init_cap
        end_eq = daily_eq[dates[-1]] if dates else init_cap
        eq_seq = [init_cap] + [daily_eq[d] for d in dates]
        tr = list(trades)
        if len(dates) >= 2:
            n_days = max(1, (datetime.strptime(dates[-1], "%Y-%m-%d") - datetime.strptime(dates[0], "%Y-%m-%d")).days)
            yrs_n = max(0.5, n_days / 365.25)
        else:
            yrs_n = 1.0

    pk = eq_seq[0]
    mdd = 0.0
    for v in eq_seq:
        if v > pk:
            pk = v
        dd = ((v - pk) / pk) * 100.0 if pk > 0 else 0.0
        if dd < mdd:
            mdd = dd

    wins = [t["pnl_usd"] for t in tr if t["pnl_usd"] > 0]
    losses = [t["pnl_usd"] for t in tr if t["pnl_usd"] <= 0]
    wr = (len(wins) / len(tr) * 100.0) if tr else 0.0
    gp = sum(wins)
    gl = abs(sum(losses))
    pf = (gp / gl) if gl > 1e-9 else (9.99 if gp > 0 else 0.0)
    ret_pct = ((end_eq / start_eq) - 1.0) * 100.0 if start_eq > 0 else 0.0
    cagr = ((end_eq / start_eq) ** (1.0 / yrs_n) - 1.0) * 100.0 if (start_eq > 0 and end_eq > 0) else 0.0
    calmar = cagr / max(abs(mdd), 1.0)
    vals = np.asarray(eq_seq[1:] if len(eq_seq) > 2 else eq_seq, dtype=float)
    if len(vals) >= 3:
        rets = np.diff(vals) / np.maximum(vals[:-1], 1e-9)
        sharpe = float(np.mean(rets) / max(np.std(rets), 1e-9) * math.sqrt(ann_days))
    else:
        sharpe = 0.0

    return {
        "trades": len(tr),
        "short_trades": sum(1 for t in tr if t["side"] == "SHORT"),
        "wr_pct": round(wr, 2),
        "ret_pct": round(ret_pct, 2),
        "pnl_usd": round(end_eq - start_eq, 2),
        "cagr_pct": round(cagr, 2),
        "max_dd_pct": round(mdd, 2),
        "calmar": round(calmar, 2),
        "sharpe": round(sharpe, 2),
        "pf": round(pf, 2),
        "start_eq": round(start_eq, 2),
        "end_eq": round(end_eq, 2),
    }


def simulate_monthly_rebalance(
    init_total: float,
    curves: List[Tuple[float, Dict[str, float]]],
    weights: Optional[Tuple[float, float, float]] = None,
    inv_vol_60d: bool = False,
    daily_fixed_weight: bool = False,
) -> Dict[str, float]:
    """Causal monthly drifting cross-pillar rebalance (rebalances only on month boundaries) or 60D Inverse-Vol Risk Parity."""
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

    w_cur = np.array(weights if weights is not None else (0.30, 0.40, 0.30), dtype=float)
    w_sum = float(np.sum(w_cur))
    w_cur = (w_cur / w_sum) if w_sum > 0 else np.full(n_p, 1.0 / max(n_p, 1), dtype=float)
    alloc = float(init_total) * w_cur.copy()
    eq = float(init_total)
    out: Dict[str, float] = {}
    prev_ym = ""
    for i, dt in enumerate(all_dates):
        ym = dt[:7]
        if i > 0 and ym != prev_ym:
            if inv_vol_60d and i >= 60:
                vols = np.array([max(float(np.std(rets[i - 60: i, k])) * math.sqrt(365.0), 0.08) for k in range(n_p)])
                inv = 1.0 / vols
                rw = np.clip(inv / np.sum(inv), 0.15, 0.55)
                w_cur = rw / np.sum(rw)
            elif weights is not None:
                w_cur = np.array(weights, dtype=float)
                w_sum_m = float(np.sum(w_cur))
                w_cur = (w_cur / w_sum_m) if w_sum_m > 0 else np.full(n_p, 1.0 / max(n_p, 1), dtype=float)
            if not daily_fixed_weight:
                alloc = max(0.0, float(np.sum(alloc))) * w_cur.copy()
        prev_ym = ym
        if daily_fixed_weight:
            p_ret = float(np.dot(w_cur, rets[i]))
            eq = max(10.0, eq * (1.0 + p_ret))
            out[dt] = eq
        else:
            alloc = np.maximum(0.0, alloc * (1.0 + rets[i]))
            eq = max(10.0, float(np.sum(alloc)))
            out[dt] = eq
    return out


def eval_portfolio_block(
    gold_ds: Dict[str, Dict[str, Any]],
    crypto_prep: Dict[str, Dict[str, Any]],
    btc_reg: Dict[int, Dict[str, Any]],
    btc_vol10: Dict[int, float],
    us_prep: Dict[str, Dict[str, Any]],
    spy_reg: Dict[int, Dict[str, Any]],
    cg: float,
    cc: float,
    cu: float,
    sy: int,
    ey: int,
    use_min_lot: bool,
    g_cfg: Dict[str, Any],
    c_cfg: Dict[str, Any],
    u_cfg: Dict[str, Any],
    fee_mult: float = 1.0,
    include_rebalance: bool = False,
) -> Dict[str, Any]:
    dg, tg = sim_gold(gold_ds, cg, sy, ey, use_min_lot, g_cfg, fee_mult=fee_mult)
    dc, tc = sim_crypto(crypto_prep, btc_reg, btc_vol10, cc, sy, ey, c_cfg, fee_mult=fee_mult)
    du, tu = sim_us(us_prep, spy_reg, cu, sy, ey, use_min_lot, u_cfg, fee_mult=fee_mult)
    comb = combine_daily_curves([(cg, dg), (cc, dc), (cu, du)])
    all_t = tg + tc + tu
    yearly = {}
    for y in range(sy, ey + 1):
        yearly[str(y)] = {
            "gold": summarize_curve(cg, dg, tg, y, 365.0),
            "crypto": summarize_curve(cc, dc, tc, y, 365.0),
            "us": summarize_curve(cu, du, tu, y, 252.0),
            "total": summarize_curve(cg + cc + cu, comb, all_t, y, 365.0),
        }
    res: Dict[str, Any] = {
        "gold": summarize_curve(cg, dg, tg, None, 365.0),
        "crypto": summarize_curve(cc, dc, tc, None, 365.0),
        "us": summarize_curve(cu, du, tu, None, 252.0),
        "total": summarize_curve(cg + cc + cu, comb, all_t, None, 365.0),
        "yearly": yearly,
    }
    if include_rebalance:
        tot_cap = cg + cc + cu
        raw_curves = [(cg, dg), (cc, dc), (cu, du)]
        res["rebalanced"] = {
            "growth_30_40_30": summarize_curve(tot_cap, simulate_monthly_rebalance(tot_cap, raw_curves, (0.30, 0.40, 0.30)), all_t, None, 365.0),
            "max_profit_25_50_25": summarize_curve(tot_cap, simulate_monthly_rebalance(tot_cap, raw_curves, (0.25, 0.50, 0.25)), all_t, None, 365.0),
            "defensive_25_35_40": summarize_curve(tot_cap, simulate_monthly_rebalance(tot_cap, raw_curves, (0.25, 0.35, 0.40)), all_t, None, 365.0),
            "risk_parity_60d": summarize_curve(tot_cap, simulate_monthly_rebalance(tot_cap, raw_curves, None, inv_vol_60d=True), all_t, None, 365.0),
        }
    return res


def _git_short_sha() -> str:
    try:
        out = subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=str(REPO_DIR), stderr=subprocess.DEVNULL)
        return out.decode("utf-8").strip()
    except Exception:
        return "unknown"


def render_markdown_report(rep: Dict[str, Any]) -> str:
    cap = rep["capital"]
    v1_b = rep["modes"]["continuous_6y_live"]["v1_baseline"]
    v2_b = rep["modes"]["continuous_6y_live"]["v2_both"]
    v3_b = rep["modes"]["continuous_6y_live"]["v3_clean"]
    v3_rb = v3_b.get("rebalanced") or {}
    is_v1 = rep["modes"]["walk_forward_is_2021_2023"]["v1_baseline"]["total"]
    is_v2 = rep["modes"]["walk_forward_is_2021_2023"]["v2_both"]["total"]
    is_v3 = rep["modes"]["walk_forward_is_2021_2023"]["v3_clean"]["total"]
    oo_v1 = rep["modes"]["walk_forward_oos_2024_2026"]["v1_baseline"]["total"]
    oo_v2 = rep["modes"]["walk_forward_oos_2024_2026"]["v2_both"]["total"]
    oo_v3 = rep["modes"]["walk_forward_oos_2024_2026"]["v3_clean"]["total"]
    s2_v1 = rep["modes"]["stress_2x_fees_6y_live"]["v1_baseline"]["total"]
    s2_v2 = rep["modes"]["stress_2x_fees_6y_live"]["v2_both"]["total"]
    s2_v3 = rep["modes"]["stress_2x_fees_6y_live"]["v3_clean"]["total"]
    u30_v1 = rep["modes"]["unconstrained_30k_6y"]["v1_baseline"]
    u30_v2 = rep["modes"]["unconstrained_30k_6y"]["v2_both"]
    u30_v3 = rep["modes"]["unconstrained_30k_6y"]["v3_clean"]
    gs_v1 = rep["modes"]["gcsi_2slot_2025_2026_live"]["v1_baseline"]
    gs_v2 = rep["modes"]["gcsi_2slot_2025_2026_live"]["v2_both"]
    gs_v3 = rep["modes"]["gcsi_2slot_2025_2026_live"]["v3_clean"]

    lines: List[str] = [
        "# Benchmark So sánh Chiến lược Bot Trade: V1 vs V2 vs V3 (Institutional Clean + Rebalance)",
        "",
        f"- **Thời điểm chạy (UTC)**: `{rep['generated_utc']}`",
        f"- **Git commit**: `{rep['git_commit']}`",
        f"- **Dữ liệu thị trường**: `{rep['data_snapshot_utc']}` (`PAXG 4h+1D 6Y`, `GC+SI 4h+1D 2Y`, `{rep['universe_counts']['crypto']} Crypto Futures 1D + Funding thật`, `{rep['universe_counts']['us']} US Stocks + SPY 1D`, `DXY & ^TNX 1D`)",
        f"- **Vốn LIVE chuẩn**: Vàng `${cap['gold']:,.2f}` · Crypto `${cap['crypto']:,.2f}` · CP Mỹ `${cap['us']:,.2f}` · **Tổng `${cap['total']:,.2f}`**",
        "",
        "## 1. Tổng hợp Lãi kép 6 năm (`2021–2026`) ở đúng vốn LIVE",
        "",
        "| Phiên bản | Vốn cuối 6Y | Tổng lãi | CAGR/năm | Max DD | Win Rate | Calmar | Sharpe | PF |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        f"| **V1 Baseline (Cũ)** | `${v1_b['total']['end_eq']:,.2f}` | `{v1_b['total']['ret_pct']:+.1f}%` | `{v1_b['total']['cagr_pct']:+.1f}%` | `{v1_b['total']['max_dd_pct']:.1f}%` | `{v1_b['total']['wr_pct']:.1f}%` | `{v1_b['total']['calmar']:.2f}` | `{v1_b['total']['sharpe']:.2f}` | `{v1_b['total']['pf']:.2f}` |",
        f"| **V2 Institutional (2-Way)** | `${v2_b['total']['end_eq']:,.2f}` | `{v2_b['total']['ret_pct']:+.1f}%` | `{v2_b['total']['cagr_pct']:+.1f}%` | `{v2_b['total']['max_dd_pct']:.1f}%` | `{v2_b['total']['wr_pct']:.1f}%` | `{v2_b['total']['calmar']:.2f}` | `{v2_b['total']['sharpe']:.2f}` | `{v2_b['total']['pf']:.2f}` |",
        f"| **V3 Clean (Không Rebalance)** | **`${v3_b['total']['end_eq']:,.2f}`** | **`{v3_b['total']['ret_pct']:+.1f}%`** | **`{v3_b['total']['cagr_pct']:+.1f}%`** | **`{v3_b['total']['max_dd_pct']:.1f}%`** | **`{v3_b['total']['wr_pct']:.1f}%`** | **`{v3_b['total']['calmar']:.2f}`** | **`{v3_b['total']['sharpe']:.2f}`** | **`{v3_b['total']['pf']:.2f}`** |",
    ]
    if v3_rb:
        rb_rows = [
            ("⚖️ **V3 + Rebalance Tháng `30/40/30` (Chuẩn V3)**", v3_rb["growth_30_40_30"]),
            ("🚀 **V3 + Rebalance Tháng `25/50/25` (Tối đa Lãi)**", v3_rb["max_profit_25_50_25"]),
            ("🛡 **V3 + Rebalance Tháng `25/35/40` (Phòng thủ)**", v3_rb["defensive_25_35_40"]),
            ("💎 **V3 + Risk Parity 60D (Bridgewater InvVol)**", v3_rb["risk_parity_60d"]),
        ]
        for lbl, m in rb_rows:
            lines.append(
                f"| {lbl} | **`${m['end_eq']:,.2f}`** | **`{m['ret_pct']:+.1f}%`** | **`{m['cagr_pct']:+.1f}%`** | **`{m['max_dd_pct']:.1f}%`** | `{m['wr_pct']:.1f}%` | **`{m['calmar']:.2f}`** | **`{m['sharpe']:.2f}`** | `{m['pf']:.2f}` |"
            )

    lines.extend([
        "",
        "## 2. Chi tiết từng Trụ (V1 vs V2 vs V3 · Vốn LIVE vs `$10,000`/trụ & 2-Slot `GC+SI`)",
        "",
        "| Trụ & Kịch bản | Phiên bản | Lệnh (Short) | WR | CAGR/năm | Max DD | Calmar | Sharpe | PF | Vốn cuối |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    pillar_rows = [
        ("🏆 Vàng PAXG 6Y (`$1,250` LIVE)", "V1", v1_b["gold"]),
        ("🏆 Vàng PAXG 6Y (`$1,250` LIVE)", "V2", v2_b["gold"]),
        ("🏆 Vàng PAXG 6Y (`$1,250` LIVE)", "**V3**", v3_b["gold"]),
        ("🏆 Vàng PAXG 6Y (`$10,000`)", "V2", u30_v2["gold"]),
        ("🏆 Vàng PAXG 6Y (`$10,000`)", "**V3**", u30_v3["gold"]),
        ("🏆 Vàng+Bạc 2-Slot `GC+SI` (`$1,250`, 2Y)", "V1", gs_v1["gold"]),
        ("🏆 Vàng+Bạc 2-Slot `GC+SI` (`$1,250`, 2Y)", "V2", gs_v2["gold"]),
        ("🏆 Vàng+Bạc 2-Slot `GC+SI` (`$1,250`, 2Y)", "**V3**", gs_v3["gold"]),
        ("🥈 Crypto Top-50 6Y (`$1,520.39` LIVE)", "V1", v1_b["crypto"]),
        ("🥈 Crypto Top-50 6Y (`$1,520.39` LIVE)", "V2", v2_b["crypto"]),
        ("🥈 Crypto Top-50 6Y (`$1,520.39` LIVE)", "**V3**", v3_b["crypto"]),
        ("🥈 Crypto Top-50 6Y (`$10,000`)", "V2", u30_v2["crypto"]),
        ("🥈 Crypto Top-50 6Y (`$10,000`)", "**V3**", u30_v3["crypto"]),
        ("🥉 CP Mỹ Top-120 6Y (`$770.98` LIVE)", "V1", v1_b["us"]),
        ("🥉 CP Mỹ Top-120 6Y (`$770.98` LIVE)", "**V2/V3 (BOTH)**", v3_b["us"]),
        ("💎 Tổng 3 trụ (`$30,000` = `$10k`×3)", "V1", u30_v1["total"]),
        ("💎 Tổng 3 trụ (`$30,000` = `$10k`×3)", "V2", u30_v2["total"]),
        ("💎 Tổng 3 trụ (`$30,000` = `$10k`×3)", "**V3**", u30_v3["total"]),
    ]
    for title, ver, m in pillar_rows:
        lines.append(
            f"| {title} | {ver} | `{m['trades']}` (`{m['short_trades']}`) | `{m['wr_pct']:.1f}%` | `{m['cagr_pct']:+.1f}%` | `{m['max_dd_pct']:.1f}%` | `{m['calmar']:.2f}` | `{m['sharpe']:.2f}` | `{m['pf']:.2f}` | `${m['end_eq']:,.2f}` |"
        )

    lines.extend([
        "",
        "## 3. Kiểm chứng Chống Overfit (Walk-Forward IS/OOS, 2× Phí Stress-Test, 2-Slot `GC+SI`)",
        "",
        "| Bài kiểm tra | V1 Baseline | V2 (2-Way) | **V3 Clean (Mới nhất)** |",
        "|---|---|---|---|",
        f"| **In-Sample (`2021–2023`)** | `{is_v1['ret_pct']:+.1f}%` (`${is_v1['end_eq']:,.0f}`) · DD `{is_v1['max_dd_pct']:.1f}%` | `{is_v2['ret_pct']:+.1f}%` (`${is_v2['end_eq']:,.0f}`) · Sh `{is_v2['sharpe']:.2f}` | **`{is_v3['ret_pct']:+.1f}%` (`${is_v3['end_eq']:,.0f}`) · WR `{is_v3['wr_pct']:.1f}%` · Sh `{is_v3['sharpe']:.2f}`** |",
        f"| **Out-of-Sample (`2024–2026`)** | `{oo_v1['ret_pct']:+.1f}%` (`${oo_v1['end_eq']:,.0f}`) · Sh `{oo_v1['sharpe']:.2f}` | `{oo_v2['ret_pct']:+.1f}%` (`${oo_v2['end_eq']:,.0f}`) · Sh `{oo_v2['sharpe']:.2f}` | **`{oo_v3['ret_pct']:+.1f}%` (`${oo_v3['end_eq']:,.0f}`) · WR `{oo_v3['wr_pct']:.1f}%` · Sh `{oo_v3['sharpe']:.2f}`** |",
        f"| **Stress-Test 2× Phí & Funding (6Y)** | `${s2_v1['end_eq']:,.0f}` (`{s2_v1['cagr_pct']:+.1f}%`) · Sh `{s2_v1['sharpe']:.2f}` | `${s2_v2['end_eq']:,.0f}` (`{s2_v2['cagr_pct']:+.1f}%`) · Sh `{s2_v2['sharpe']:.2f}` | **`${s2_v3['end_eq']:,.0f}` (`{s2_v3['cagr_pct']:+.1f}%`) · WR `{s2_v3['wr_pct']:.1f}%` · Sh `{s2_v3['sharpe']:.2f}`** |",
        f"| **2-Slot `GC+SI` + Crypto + US (`2025–2026`)** | `${gs_v1['total']['end_eq']:,.0f}` (`{gs_v1['total']['ret_pct']:+.1f}%`) · Cal `{gs_v1['total']['calmar']:.2f}` | `${gs_v2['total']['end_eq']:,.0f}` (`{gs_v2['total']['ret_pct']:+.1f}%`) · Cal `{gs_v2['total']['calmar']:.2f}` | **`${gs_v3['total']['end_eq']:,.0f}` (`{gs_v3['total']['ret_pct']:+.1f}%`) · Cal `{gs_v3['total']['calmar']:.2f}` · PF `{gs_v3['total']['pf']:.2f}`** |",
        "",
        "## 4. Từng năm Độc lập (Reset đúng vốn LIVE đầu mỗi năm)",
        "",
        "| Năm | V1 Lãi `%` (`$`) | V2 Lãi `%` (`$`) · WR/DD | **V3 Lãi `%` (`$`) · WR/DD/PF** |",
        "|---|---:|---:|---:|",
    ])
    for yr, ydata in rep["modes"]["independent_yearly_live"].items():
        b0 = ydata["v1_baseline"]["total"]
        b1 = ydata["v2_both"]["total"]
        b2 = ydata["v3_clean"]["total"]
        lines.append(
            f"| **{yr}** | `{b0['ret_pct']:+.1f}%` (`${b0['pnl_usd']:+,.0f}`) | `{b1['ret_pct']:+.1f}%` (`${b1['pnl_usd']:+,.0f}`) · `{b1['wr_pct']:.1f}%`/`{b1['max_dd_pct']:.1f}%` | **`{b2['ret_pct']:+.1f}%` (`${b2['pnl_usd']:+,.0f}`) · `{b2['wr_pct']:.1f}%`/`{b2['max_dd_pct']:.1f}%`/`{b2['pf']:.2f}`** |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run reproducible V1 vs V2 vs V3 3-Pillar Quant Benchmark")
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--refresh-data", action="store_true", help="Re-download 6Y data from Binance/Yahoo")
    parser.add_argument("--gold", type=float, default=1250.00)
    parser.add_argument("--crypto", type=float, default=1520.39)
    parser.add_argument("--us", type=float, default=770.98)
    args = parser.parse_args()

    verify_indicator_parity()
    print("[PASS] Verified 0.0-diff mathematical parity with bot_engine.py causal indicators.")

    gd, cd, ud = ensure_market_cache(args.cache_dir, refresh=args.refresh_data)
    macro_data, fund_data = ensure_v3_aux_cache(args.cache_dir, list(cd["symbols"].keys()), refresh=args.refresh_data)
    paxg = {"XAUUSD": prepare_gold_symbol("XAUUSD", gd["PAXG_4h"], gd["PAXG_1D"], macro_data=macro_data)}
    gcsi = {
        "XAUUSD": prepare_gold_symbol("XAUUSD", gd["XAUUSD_4h"], gd["XAUUSD_1D"], macro_data=macro_data),
        "XAGUSD": prepare_gold_symbol("XAGUSD", gd["XAGUSD_4h"], gd["XAGUSD_1D"], macro_data=macro_data),
    }
    crypto_prep, btc_reg, btc_vol10 = prepare_crypto_universe(cd["symbols"], funding_data=fund_data)
    us_prep, spy_reg = prepare_us_universe(ud["symbols"])

    cg, cc, cu = float(args.gold), float(args.crypto), float(args.us)
    common = (crypto_prep, btc_reg, btc_vol10, us_prep, spy_reg)

    print(f"[Benchmark] Running V1 vs V2 vs V3 suites at LIVE capital (${cg+cc+cu:,.2f}) + $30,000 + 2x Fees + Rebalancing...")
    cont_6y = {
        "v1_baseline": eval_portfolio_block(paxg, *common, cg, cc, cu, 2021, 2026, True, GOLD_V1_CFG, CRYPTO_V1_CFG, US_V1_CFG),
        "v2_us_long": eval_portfolio_block(paxg, *common, cg, cc, cu, 2021, 2026, True, GOLD_V2_CFG, CRYPTO_V2_CFG, US_V2_LONG_CFG),
        "v2_both": eval_portfolio_block(paxg, *common, cg, cc, cu, 2021, 2026, True, GOLD_V2_CFG, CRYPTO_V2_CFG, US_V2_BOTH_CFG),
        "v3_clean": eval_portfolio_block(paxg, *common, cg, cc, cu, 2021, 2026, True, GOLD_V3_CFG, CRYPTO_V3_CFG, US_V3_BOTH_CFG, include_rebalance=True),
    }
    wf_is = {
        "v1_baseline": eval_portfolio_block(paxg, *common, cg, cc, cu, 2021, 2023, True, GOLD_V1_CFG, CRYPTO_V1_CFG, US_V1_CFG),
        "v2_both": eval_portfolio_block(paxg, *common, cg, cc, cu, 2021, 2023, True, GOLD_V2_CFG, CRYPTO_V2_CFG, US_V2_BOTH_CFG),
        "v3_clean": eval_portfolio_block(paxg, *common, cg, cc, cu, 2021, 2023, True, GOLD_V3_CFG, CRYPTO_V3_CFG, US_V3_BOTH_CFG),
    }
    wf_oos = {
        "v1_baseline": eval_portfolio_block(paxg, *common, cg, cc, cu, 2024, 2026, True, GOLD_V1_CFG, CRYPTO_V1_CFG, US_V1_CFG),
        "v2_both": eval_portfolio_block(paxg, *common, cg, cc, cu, 2024, 2026, True, GOLD_V2_CFG, CRYPTO_V2_CFG, US_V2_BOTH_CFG),
        "v3_clean": eval_portfolio_block(paxg, *common, cg, cc, cu, 2024, 2026, True, GOLD_V3_CFG, CRYPTO_V3_CFG, US_V3_BOTH_CFG),
    }
    stress_2x = {
        "v1_baseline": eval_portfolio_block(paxg, *common, cg, cc, cu, 2021, 2026, True, GOLD_V1_CFG, CRYPTO_V1_CFG, US_V1_CFG, fee_mult=2.0),
        "v2_both": eval_portfolio_block(paxg, *common, cg, cc, cu, 2021, 2026, True, GOLD_V2_CFG, CRYPTO_V2_CFG, US_V2_BOTH_CFG, fee_mult=2.0),
        "v3_clean": eval_portfolio_block(paxg, *common, cg, cc, cu, 2021, 2026, True, GOLD_V3_CFG, CRYPTO_V3_CFG, US_V3_BOTH_CFG, fee_mult=2.0),
    }
    uncon_30k = {
        "v1_baseline": eval_portfolio_block(paxg, *common, 10000.0, 10000.0, 10000.0, 2021, 2026, False, GOLD_V1_CFG, CRYPTO_V1_CFG, US_V1_CFG),
        "v2_both": eval_portfolio_block(paxg, *common, 10000.0, 10000.0, 10000.0, 2021, 2026, False, GOLD_V2_CFG, CRYPTO_V2_CFG, US_V2_BOTH_CFG),
        "v3_clean": eval_portfolio_block(paxg, *common, 10000.0, 10000.0, 10000.0, 2021, 2026, False, GOLD_V3_CFG, CRYPTO_V3_CFG, US_V3_BOTH_CFG, include_rebalance=True),
    }
    gcsi_2y = {
        "v1_baseline": eval_portfolio_block(gcsi, *common, cg, cc, cu, 2025, 2026, True, GOLD_V1_CFG, CRYPTO_V1_CFG, US_V1_CFG),
        "v2_both": eval_portfolio_block(gcsi, *common, cg, cc, cu, 2025, 2026, True, GOLD_V2_CFG, CRYPTO_V2_CFG, US_V2_BOTH_CFG),
        "v3_clean": eval_portfolio_block(gcsi, *common, cg, cc, cu, 2025, 2026, True, GOLD_V3_CFG, CRYPTO_V3_CFG, US_V3_BOTH_CFG),
    }
    indep_yearly: Dict[str, Any] = {}
    for yr in range(2021, 2027):
        indep_yearly[str(yr)] = {
            "v1_baseline": eval_portfolio_block(paxg, *common, cg, cc, cu, yr, yr, True, GOLD_V1_CFG, CRYPTO_V1_CFG, US_V1_CFG),
            "v2_both": eval_portfolio_block(paxg, *common, cg, cc, cu, yr, yr, True, GOLD_V2_CFG, CRYPTO_V2_CFG, US_V2_BOTH_CFG),
            "v3_clean": eval_portfolio_block(paxg, *common, cg, cc, cu, yr, yr, True, GOLD_V3_CFG, CRYPTO_V3_CFG, US_V3_BOTH_CFG),
        }

    report = {
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "git_commit": _git_short_sha(),
        "data_snapshot_utc": gd.get("server_utc", ""),
        "capital": {"gold": cg, "crypto": cc, "us": cu, "total": round(cg + cc + cu, 2)},
        "universe_counts": {"gold_6y": 1, "gold_silver_2slot": len(gcsi), "crypto": len(crypto_prep), "us": len(us_prep) - 1},
        "presets": {
            "v1_baseline": {"gold": GOLD_V1_CFG, "crypto": CRYPTO_V1_CFG, "us": US_V1_CFG},
            "v2_optimal": {"gold": GOLD_V2_CFG, "crypto": CRYPTO_V2_CFG, "us_long": US_V2_LONG_CFG, "us_both": US_V2_BOTH_CFG},
            "v3_clean": {"gold": GOLD_V3_CFG, "crypto": CRYPTO_V3_CFG, "us_both": US_V3_BOTH_CFG},
        },
        "modes": {
            "continuous_6y_live": cont_6y,
            "walk_forward_is_2021_2023": wf_is,
            "walk_forward_oos_2024_2026": wf_oos,
            "stress_2x_fees_6y_live": stress_2x,
            "unconstrained_30k_6y": uncon_30k,
            "gcsi_2slot_2025_2026_live": gcsi_2y,
            "independent_yearly_live": indep_yearly,
        },
    }

    args.out_dir.mkdir(parents=True, exist_ok=True)
    json_path = args.out_dir / "latest_comparison.json"
    md_path = args.out_dir / "latest_comparison.md"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    md_text = render_markdown_report(report)
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(md_text)

    print(md_text)
    print(f"[SAVED] JSON -> {json_path}")
    print(f"[SAVED] MD   -> {md_path}")


if __name__ == "__main__":
    main()
