"""
Signal Screener & Strategy Auto-Ranker powered by all 34 indicators + Backtest Engine.
- Scans Watchlist / Preset Market Groups in parallel (live data only, never demo fallback)
- Evaluates any combination of the 34 tradable indicators + optional 1Y backtest validation
- Auto-ranks top strategies on a single symbol to discover the best historical fit
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from data_provider import fetch_ohlcv, _VN_KNOWN_TICKERS
from global_market import classify_symbol
from indicators import attach_all_indicators, compute_extra_indicator_signals
from backtester import BacktestConfig, run_backtest

CORE_INDICATORS = {
    "CM_MACD_MTF",
    "ADX_DI",
    "WEIS_WAVE",
    "SUPERTREND",
    "SQUEEZE_MOMENTUM",
    "WAVETREND",
}
NON_TRADABLE = {"VOL", "VOLUME_PROFILE"}
INDEX_SKIP = {"VNINDEX", "VN30", "HNXINDEX", "HNX30", "UPCOMINDEX", "SPX", "NDX", "DJI", "DXY"}

SCREENER_PRESET_UNIVERSES: Dict[str, List[str]] = {
    "VN30": [
        "ACB", "BCM", "BID", "BVH", "CTG", "FPT", "GAS", "GVR", "HDB", "HPG",
        "MBB", "MSN", "MWG", "PLX", "POW", "SAB", "SHB", "SSB", "SSI", "STB",
        "TCB", "TPB", "VCB", "VHM", "VIB", "VIC", "VJC", "VNM", "VPB", "VRE",
    ],
    "BANKING": ["VCB", "BID", "CTG", "TCB", "MBB", "ACB", "VPB", "HDB", "STB", "TPB", "VIB", "SHB", "LPB", "SSB", "MSB", "OCB"],
    "SECURITIES": ["SSI", "VIX", "VND", "HCM", "VCI", "MBS", "SHS", "CTS", "FTS", "BSI", "AGR", "VDS", "ORS", "BVS"],
    "REAL_ESTATE": ["VHM", "VIC", "VRE", "NVL", "PDR", "DIG", "DXG", "KDH", "NLG", "CEO", "BCM", "KBC", "IDC", "SZC"],
    "TECH_ENERGY": ["FPT", "CMG", "CTR", "VTP", "ELC", "PVD", "PVS", "BSR", "GAS", "PLX", "PC1", "REE", "NT2", "POW"],
    "CRYPTO": ["BTCUSDT", "ETHUSDT", "BNBUSDT", "SOLUSDT", "XRPUSDT", "ADAUSDT", "DOGEUSDT", "AVAXUSDT", "LINKUSDT", "SUIUSDT", "TONUSDT", "NEARUSDT"],
    "US_STOCKS": ["AAPL", "MSFT", "NVDA", "GOOGL", "AMZN", "META", "TSLA", "AMD", "NFLX", "AVGO", "JPM", "TSM"],
}

RANK_STRATEGIES: List[Dict[str, Any]] = [
    {
        "id": "squeeze_only",
        "name": "Squeeze Momentum (#1 TV)",
        "indicators": ["SQUEEZE_MOMENTUM"],
        "cfg": dict(use_macd=False, use_adx=False, use_weis_wave=False, use_squeeze=True),
    },
    {
        "id": "supertrend_only",
        "name": "SuperTrend ATR (Xu hướng)",
        "indicators": ["SUPERTREND"],
        "cfg": dict(use_macd=False, use_adx=False, use_weis_wave=False, use_supertrend=True),
    },
    {
        "id": "squeeze_supertrend",
        "name": "Squeeze + SuperTrend ATR",
        "indicators": ["SQUEEZE_MOMENTUM", "SUPERTREND"],
        "cfg": dict(use_macd=False, use_adx=False, use_weis_wave=False, use_squeeze=True, use_supertrend=True),
    },
    {
        "id": "macd_adx_ww",
        "name": "MACD MTF + ADX/DI + Weis Wave",
        "indicators": ["CM_MACD_MTF", "ADX_DI", "WEIS_WAVE"],
        "cfg": dict(use_macd=True, use_adx=True, use_weis_wave=True),
    },
    {
        "id": "ichimoku",
        "name": "Mây Ichimoku Cloud",
        "indicators": ["ICHIMOKU"],
        "cfg": dict(use_macd=False, use_adx=False, use_weis_wave=False, extra_indicators=["ICHIMOKU"]),
    },
    {
        "id": "vixfix_wt",
        "name": "CM VixFix + WaveTrend (Bắt đáy)",
        "indicators": ["WILLIAMS_VIX_FIX", "WAVETREND"],
        "cfg": dict(use_macd=False, use_adx=False, use_weis_wave=False, use_wavetrend=True, extra_indicators=["WILLIAMS_VIX_FIX"]),
    },
    {
        "id": "wavetrend_only",
        "name": "WaveTrend Oscillator (#3 TV)",
        "indicators": ["WAVETREND"],
        "cfg": dict(use_macd=False, use_adx=False, use_weis_wave=False, use_wavetrend=True),
    },
    {
        "id": "stochrsi_cmf",
        "name": "StochRSI + CMF (Dòng tiền)",
        "indicators": ["STOCH_RSI", "CMF"],
        "cfg": dict(use_macd=False, use_adx=False, use_weis_wave=False, extra_indicators=["STOCH_RSI", "CMF"]),
    },
    {
        "id": "ma_cross",
        "name": "MA (20/50) Golden Cross",
        "indicators": ["MA"],
        "cfg": dict(use_macd=False, use_adx=False, use_weis_wave=False, extra_indicators=["MA"]),
    },
    {
        "id": "ema_boll",
        "name": "EMA (12/26) + Bollinger Bands",
        "indicators": ["EMA", "BOLL"],
        "cfg": dict(use_macd=False, use_adx=False, use_weis_wave=False, extra_indicators=["EMA", "BOLL"]),
    },
    {
        "id": "sar_macd",
        "name": "Parabolic SAR + MACD MTF",
        "indicators": ["SAR", "CM_MACD_MTF"],
        "cfg": dict(use_macd=True, use_adx=False, use_weis_wave=False, extra_indicators=["SAR"]),
    },
    {
        "id": "tsi_ww",
        "name": "TSI + Weis Wave Volume",
        "indicators": ["TSI", "WEIS_WAVE"],
        "cfg": dict(use_macd=False, use_adx=False, use_weis_wave=True, extra_indicators=["TSI"]),
    },
]


def _core_bull_series(df: pd.DataFrame, code: str) -> pd.Series:
    if code == "CM_MACD_MTF":
        return (df["cm_macd"] > df["cm_signal"]) & (df["cm_hist"] > df["cm_hist"].shift(1))
    if code == "ADX_DI":
        return (df["di_plus"] > df["di_minus"]) & (df["adx"] >= 18.0)
    if code == "WEIS_WAVE":
        return df["ww_wave"] > 0
    if code == "SUPERTREND":
        return df["st_trend"] > 0
    if code == "SQUEEZE_MOMENTUM":
        return (df["sqz_mom"] > 0) & (df["sqz_color"] == 1)
    if code == "WAVETREND":
        return df["wt1"] > df["wt2"]
    return pd.Series(False, index=df.index)


def _eval_symbol(
    sym: str,
    raw_df: pd.DataFrame,
    origin: str,
    target_inds: List[str],
    min_liquidity_bn: float,
    run_bt: bool,
) -> Optional[Dict[str, Any]]:
    route, _ = classify_symbol(sym, _VN_KNOWN_TICKERS)
    is_global = route != "vn"

    df = attach_all_indicators(raw_df.copy())
    close = df["close"].astype(float)
    vol = df["volume"].astype(float)
    n = len(df)
    if n < 30:
        return None

    last_close = float(close.iloc[-1])
    prev_close = float(close.iloc[-2]) if n >= 2 else last_close
    pct_1d = ((last_close - prev_close) / prev_close * 100.0) if prev_close else 0.0
    c5 = float(close.iloc[-6]) if n >= 6 else prev_close
    pct_5d = ((last_close - c5) / c5 * 100.0) if c5 else 0.0
    avg_vol20 = float(vol.tail(20).mean()) if n >= 20 else float(vol.mean())
    vol_ratio = (float(vol.iloc[-1]) / avg_vol20) if avg_vol20 > 0 else 0.0

    price_vnd = last_close * 1000.0 if (not is_global and last_close < 500.0) else last_close
    avg_val_bn = (avg_vol20 * price_vnd) / 1e9 if not is_global else 999.0
    if not is_global and avg_val_bn < min_liquidity_bn:
        return None

    extra_needed = [i for i in target_inds if i not in CORE_INDICATORS]
    extra_map = compute_extra_indicator_signals(df, extra_needed) if extra_needed else {}

    matched: List[str] = []
    fresh_list: List[str] = []
    for ind in target_inds:
        bull = False
        fresh = False
        if ind in CORE_INDICATORS:
            arr = _core_bull_series(df, ind).fillna(False).to_numpy(dtype=bool)
            bull = bool(arr[-1])
            fresh = bool((arr[-1] and not arr[-2]) or (n >= 3 and arr[-1] and arr[-2] and not arr[-3]))
        elif ind in extra_map:
            arr, _ = extra_map[ind]
            bull = bool(arr[-1])
            fresh = bool((arr[-1] and not arr[-2]) or (n >= 3 and arr[-1] and arr[-2] and not arr[-3]))
        if bull:
            matched.append(ind)
            if fresh:
                fresh_list.append(ind)

    match_cnt = len(matched)
    total_cnt = len(target_inds)
    match_ratio = (match_cnt / total_cnt) if total_cnt > 0 else 0.0
    adx_val = float(df["adx"].iloc[-1]) if not np.isnan(df["adx"].iloc[-1]) else 0.0

    currency = "USDT" if route == "crypto" else ("USD" if is_global else "VND")
    item: Dict[str, Any] = {
        "symbol": sym,
        "route": route,
        "currency": currency,
        "origin": origin,
        "close": round(last_close, 4 if (is_global and last_close < 20) else (2 if is_global else 0)),
        "pct_1d": round(pct_1d, 2),
        "pct_5d": round(pct_5d, 2),
        "vol_ratio": round(vol_ratio, 2),
        "avg_val_bn": round(avg_val_bn, 1) if not is_global else None,
        "adx": round(adx_val, 1),
        "matched_count": match_cnt,
        "total_indicators": total_cnt,
        "match_pct": round(match_ratio * 100.0, 0),
        "matched_indicators": matched,
        "fresh_indicators": fresh_list,
        "fresh_count": len(fresh_list),
        "bt_return_pct": None,
        "bt_win_rate_pct": None,
        "bt_trades": None,
        "bt_max_dd_pct": None,
    }

    if run_bt and match_cnt >= max(1, total_cnt - 1):
        try:
            cfg = BacktestConfig(
                initial_capital=10_000.0 if is_global else 100_000_000.0,
                lot_size=0 if is_global else 100,
                buy_fee_rate=0.0010 if is_global else 0.0015,
                sell_fee_rate=0.0010 if is_global else 0.0015,
                sell_tax_rate=0.0 if is_global else 0.0010,
                enforce_t_plus_2=not is_global,
                is_global=is_global,
                currency=currency,
                use_macd="CM_MACD_MTF" in target_inds,
                use_adx="ADX_DI" in target_inds,
                use_weis_wave="WEIS_WAVE" in target_inds,
                use_supertrend="SUPERTREND" in target_inds,
                use_squeeze="SQUEEZE_MOMENTUM" in target_inds,
                use_wavetrend="WAVETREND" in target_inds,
                extra_indicators=[i for i in target_inds if i not in CORE_INDICATORS],
                combine_mode="AND",
            )
            bt = run_backtest(raw_df, cfg)
            m = bt["metrics"]
            item["bt_return_pct"] = m["total_return_pct"]
            item["bt_win_rate_pct"] = m["win_rate_pct"]
            item["bt_trades"] = m["total_trades"]
            item["bt_max_dd_pct"] = m["max_drawdown_pct"]
        except Exception:
            pass

    return item


def run_signal_screener(
    symbols: Optional[List[str]] = None,
    universe: str = "WATCHLIST",
    indicators: Optional[List[str]] = None,
    interval: str = "1D",
    min_match_pct: float = 60.0,
    min_liquidity_bn: float = 3.0,
    include_backtest: bool = True,
) -> Dict[str, Any]:
    target_inds = [
        str(x).strip().upper()
        for x in (indicators or ["SQUEEZE_MOMENTUM", "SUPERTREND"])
        if str(x).strip().upper() not in NON_TRADABLE and str(x).strip()
    ]
    if not target_inds:
        target_inds = ["SQUEEZE_MOMENTUM", "SUPERTREND"]

    u_key = str(universe or "WATCHLIST").strip().upper()
    raw_syms = symbols if (u_key == "WATCHLIST" and symbols) else SCREENER_PRESET_UNIVERSES.get(u_key, symbols or SCREENER_PRESET_UNIVERSES["VN30"])

    clean_syms: List[str] = []
    seen = set()
    for s in raw_syms:
        su = str(s).strip().upper()
        if su and su not in seen and su not in INDEX_SKIP:
            seen.add(su)
            clean_syms.append(su)
    clean_syms = clean_syms[:140]

    lookback_days = 420 if interval.upper() in ("1D", "D", "1W", "W") else 180
    start_dt = (datetime.now() - timedelta(days=lookback_days)).strftime("%Y-%m-%d")
    end_dt = datetime.now().strftime("%Y-%m-%d")

    def _fetch(sym: str):
        try:
            df, origin = fetch_ohlcv(sym, start_date=start_dt, end_date=end_dt, interval=interval)
            if df is not None and len(df) >= 40 and "demo" not in str(origin).lower():
                return sym, df, origin
        except Exception:
            pass
        return sym, None, None

    fetched: Dict[str, tuple] = {}
    with ThreadPoolExecutor(max_workers=14) as ex:
        futs = [ex.submit(_fetch, s) for s in clean_syms]
        for fut in as_completed(futs):
            sym, df, origin = fut.result()
            if df is not None:
                fetched[sym] = (df, origin)

    rows: List[Dict[str, Any]] = []
    for sym, (df, origin) in fetched.items():
        try:
            item = _eval_symbol(sym, df, origin, target_inds, min_liquidity_bn, run_bt=False)
            if item and item["match_pct"] >= min_match_pct:
                rows.append(item)
        except Exception:
            pass

    rows.sort(
        key=lambda r: (r["matched_count"], r["fresh_count"], r["vol_ratio"], r["adx"], r["pct_1d"]),
        reverse=True,
    )

    # Run backtest validation on top 20 candidates for speed (<2s total)
    if include_backtest and rows:
        top_slice = rows[:20]
        for r in top_slice:
            df, origin = fetched[r["symbol"]]
            updated = _eval_symbol(r["symbol"], df, origin, target_inds, 0.0, run_bt=True)
            if updated:
                r["bt_return_pct"] = updated["bt_return_pct"]
                r["bt_win_rate_pct"] = updated["bt_win_rate_pct"]
                r["bt_trades"] = updated["bt_trades"]
                r["bt_max_dd_pct"] = updated["bt_max_dd_pct"]

    return {
        "scanned_count": len(fetched),
        "requested_count": len(clean_syms),
        "matched_count": len(rows),
        "indicators": target_inds,
        "interval": interval,
        "results": rows[:50],
    }


def rank_strategies_for_symbol(
    symbol: str,
    start_date: str,
    end_date: str,
    interval: str = "1D",
    initial_capital: Optional[float] = None,
) -> Dict[str, Any]:
    sym = str(symbol or "VNINDEX").strip().upper()
    route, _ = classify_symbol(sym, _VN_KNOWN_TICKERS)
    is_global = route != "vn"
    currency = "USDT" if route == "crypto" else ("USD" if is_global else "VND")
    cap = float(initial_capital) if (initial_capital and initial_capital > 0) else (10_000.0 if is_global else 100_000_000.0)

    df, origin = fetch_ohlcv(symbol=sym, start_date=start_date, end_date=end_date, interval=interval)
    if df is None or len(df) < 50:
        return {"symbol": sym, "currency": currency, "origin": origin, "rankings": []}

    rankings: List[Dict[str, Any]] = []
    for strat in RANK_STRATEGIES:
        try:
            cfg = BacktestConfig(
                initial_capital=cap,
                lot_size=0 if is_global else 100,
                buy_fee_rate=0.0010 if is_global else 0.0015,
                sell_fee_rate=0.0010 if is_global else 0.0015,
                sell_tax_rate=0.0 if is_global else 0.0010,
                enforce_t_plus_2=not is_global,
                is_global=is_global,
                currency=currency,
                combine_mode="AND",
                **strat["cfg"],
            )
            res = run_backtest(df, cfg)
            m = res["metrics"]
            rankings.append({
                "id": strat["id"],
                "name": strat["name"],
                "indicators": strat["indicators"],
                "total_return_pct": m["total_return_pct"],
                "buy_hold_return_pct": m["buy_hold_return_pct"],
                "win_rate_pct": m["win_rate_pct"],
                "max_drawdown_pct": m["max_drawdown_pct"],
                "sharpe_ratio": m["sharpe_ratio"],
                "profit_factor": m["profit_factor"],
                "total_trades": m["total_trades"],
            })
        except Exception:
            pass

    rankings.sort(key=lambda r: (r["total_trades"] > 0, r["total_return_pct"], r["sharpe_ratio"]), reverse=True)
    return {
        "symbol": sym,
        "currency": currency,
        "is_global": is_global,
        "origin": origin,
        "bars": len(df),
        "rankings": rankings,
    }
