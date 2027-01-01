"""
Signal Screener Pro & Strategy Auto-Ranker powered by all 66 tradable indicators + Backtest Engine.
- Scans Watchlist / Whole VN Quality Market (~152 stocks) / Sector / Global Crypto & US in parallel
- Supports any combination of all 66 tradable indicators + MA100 Uptrend Filter + Smart Auto-Exit
- Validates candidates with live historical Backtest & filters by Win Rate, Profitability, Freshness
- Auto-ranks 16 proven strategies (including community TradingView combos) on a single symbol
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from data_provider import (
    fetch_ohlcv,
    fetch_live_quotes,
    fetch_vn_exchange_universe,
    _VN_KNOWN_TICKERS,
)
from global_market import classify_symbol, fetch_binance_top_usdt_symbols
from indicators import attach_all_indicators, compute_extra_indicator_signals
from backtester import BacktestConfig, run_backtest, _build_htf_trend_masks

CORE_INDICATORS = {
    "CM_MACD_MTF",
    "ADX_DI",
    "WEIS_WAVE",
    "SUPERTREND",
    "SQUEEZE_MOMENTUM",
    "WAVETREND",
}
PULLBACK_OSCILLATORS = {
    "WR",
    "CCI",
    "CONNORS_RSI",
    "ZSCORE",
    "RSI2",
}

import threading

_VNI_REGIME_LOCK = threading.RLock()
_VNI_REGIME_CACHE: Dict[str, Any] = {"ts": 0.0, "map": {}, "status": None}
_VNI_REGIME_TTL_SEC = 300.0


def get_vni_regime_data(force_refresh: bool = False) -> tuple:
    """
    Fetch & cache VN-Index Market Regime (VNINDEX > MA50) with 5-minute TTL (thread-safe).
    Returns (date_bull_map: Dict[str, bool], status_dict: Dict[str, Any]).
    """
    import time
    now = time.time()
    with _VNI_REGIME_LOCK:
        if not force_refresh and _VNI_REGIME_CACHE["status"] is not None and (now - _VNI_REGIME_CACHE["ts"]) < _VNI_REGIME_TTL_SEC:
            return _VNI_REGIME_CACHE["map"], _VNI_REGIME_CACHE["status"]

    try:
        start_dt = (datetime.now() - timedelta(days=1825)).strftime("%Y-%m-%d")
        end_dt = datetime.now().strftime("%Y-%m-%d")
        vdf, origin = fetch_ohlcv("VNINDEX", start_date=start_dt, end_date=end_dt, interval="1D")
        if vdf is not None and len(vdf) >= 35:
            vc = vdf["close"].astype(float)
            ma50_s = vc.rolling(50, min_periods=30).mean()
            ma100_s = vc.rolling(100, min_periods=50).mean()
            dates_s = pd.to_datetime(vdf["timestamp"], unit="ms").dt.strftime("%Y-%m-%d")
            bull_s = (vc > ma50_s).fillna(True)
            vmap = dict(zip(dates_s, bull_s))

            last_c = float(vc.iloc[-1])
            last_ma50 = float(ma50_s.iloc[-1]) if not np.isnan(ma50_s.iloc[-1]) else last_c
            last_ma100 = float(ma100_s.iloc[-1]) if not np.isnan(ma100_s.iloc[-1]) else last_ma50
            is_bull = bool(last_c > last_ma50)
            diff_pct = round(((last_c - last_ma50) / last_ma50) * 100.0, 2) if last_ma50 > 0 else 0.0
            status = {
                "symbol": "VNINDEX",
                "is_bullish": is_bull,
                "close": round(last_c, 2),
                "ma50": round(last_ma50, 2),
                "ma100": round(last_ma100, 2),
                "diff_ma50_pct": diff_pct,
                "date": str(dates_s.iloc[-1]),
                "label": "Thuận pha (VN-Index > MA50)" if is_bull else "Phòng thủ (VN-Index < MA50)",
                "origin": origin,
            }
            with _VNI_REGIME_LOCK:
                _VNI_REGIME_CACHE["ts"] = now
                _VNI_REGIME_CACHE["map"] = vmap
                _VNI_REGIME_CACHE["status"] = status
            return vmap, status
    except Exception:
        pass

    fallback = {
        "symbol": "VNINDEX",
        "is_bullish": True,
        "close": None,
        "ma50": None,
        "ma100": None,
        "diff_ma50_pct": 0.0,
        "date": None,
        "label": "Chưa có dữ liệu VN-Index",
        "origin": "unavailable",
    }
    return {}, fallback
NON_TRADABLE = {"VOL", "VOLUME_PROFILE"}
INDEX_SKIP = {"VNINDEX", "VN30", "HNXINDEX", "HNX30", "UPCOMINDEX", "SPX", "NDX", "DJI", "DXY"}

# ~160 reputable, investable VN stocks across HOSE / HNX / large UPCOM (excludes junk/illiquid tickers)
VN_MARKET_QUALITY_UNIVERSE: List[str] = [
    # Banking (19)
    "VCB", "BID", "CTG", "TCB", "MBB", "ACB", "VPB", "STB", "HDB", "SHB",
    "LPB", "TPB", "VIB", "MSB", "OCB", "EIB", "SSB", "NAB", "ABB",
    # Securities & Finance (16)
    "SSI", "VND", "VIX", "VCI", "HCM", "SHS", "MBS", "FTS", "BSI", "CTS",
    "AGR", "VDS", "ORS", "BVS", "EVF", "BVH",
    # Real Estate & Industrial Parks (27)
    "VHM", "VIC", "VRE", "KDH", "NLG", "PDR", "DXG", "DIG", "NVL", "CEO",
    "TCH", "HDC", "NTL", "VPI", "SCR", "DXS", "HDG", "KBC", "IDC", "BCM",
    "SZC", "VGC", "SIP", "PHR", "DPR", "LHG", "IJC",
    # Steel, Construction & Materials (16)
    "HPG", "HSG", "NKG", "VGS", "CTD", "VCG", "HHV", "FCN", "LCG", "CII",
    "KSB", "BMP", "NTP", "HT1", "DPG", "VCS",
    # Oil, Gas, Energy & Utilities (19)
    "GAS", "PLX", "PVD", "PVS", "BSR", "OIL", "PVT", "PVC", "POW", "PC1",
    "REE", "GEG", "NT2", "TV2", "BWE", "TDM", "QTP", "VSH", "PGV",
    # Tech & Telecom (8)
    "FPT", "CMG", "CTR", "VTP", "ELC", "FOX", "VGI", "ITD",
    # Chemicals, Fertilizer & Rubber (10)
    "DGC", "DCM", "DPM", "BFC", "GVR", "CSV", "LAS", "DDV", "DRC", "CSM",
    # Retail, Consumer & Food (18)
    "MWG", "PNJ", "FRT", "DGW", "MSN", "VNM", "SAB", "MCH", "QNS", "SBT",
    "DBC", "BAF", "HAG", "PAN", "KDC", "HAX", "PET", "VHC",
    # Logistics, Seaport, Aviation, Export & Pharma (19)
    "GMD", "HAH", "VOS", "VSC", "SCS", "PHP", "SGP", "VJC", "HVN", "ACV",
    "ANV", "IDI", "FMC", "TNG", "MSH", "TCM", "PTB", "DHG", "IMP",
]

FOREX_MAJORS: List[str] = [
    "EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "NZDUSD", "USDCAD", "USDCHF",
]
FOREX_CROSSES: List[str] = [
    "EURGBP", "EURJPY", "EURAUD", "EURNZD", "EURCAD", "EURCHF",
    "GBPJPY", "GBPAUD", "GBPNZD", "GBPCAD", "GBPCHF",
    "AUDJPY", "AUDNZD", "AUDCAD", "AUDCHF",
    "NZDJPY", "NZDCAD", "NZDCHF",
    "CADJPY", "CADCHF", "CHFJPY",
]
FOREX_28: List[str] = FOREX_MAJORS + FOREX_CROSSES
FOREX_EXOTICS: List[str] = [
    "XAUUSD", "XAGUSD",
    "USDVND", "USDSGD", "USDHKD", "USDTHB", "USDCNY", "USDKRW",
    "USDMXN", "USDZAR", "USDTRY", "USDSEK", "USDNOK", "USDPLN",
    "EURSEK", "EURNOK", "EURTRY",
]
FOREX_ALL: List[str] = FOREX_28 + FOREX_EXOTICS

US_TECH_UNIVERSE: List[str] = [
    "AAPL", "MSFT", "NVDA", "GOOGL", "AMZN", "META", "TSLA", "AVGO", "ORCL", "CRM",
    "AMD", "NFLX", "ADBE", "QCOM", "TXN", "AMAT", "LRCX", "KLAC", "MU", "INTC",
    "ARM", "SMCI", "NOW", "INTU", "PANW", "CRWD", "SNPS", "CDNS", "CSCO", "IBM",
    "PLTR", "COIN", "UBER", "ABNB", "SHOP", "SNOW", "NET", "DDOG", "MSTR", "HOOD",
    "SPOT", "APP", "ANET", "MRVL", "BKNG", "MELI", "ASML", "TSM", "PYPL", "TMUS",
]
US_BLUECHIP_UNIVERSE: List[str] = [
    "BRK-B", "JPM", "V", "MA", "BAC", "WFC", "GS", "MS", "BLK", "SCHW", "AXP", "C",
    "LLY", "UNH", "JNJ", "ABBV", "MRK", "PFE", "TMO", "ISRG", "AMGN", "GILD",
    "WMT", "COST", "HD", "LOW", "PG", "KO", "PEP", "MCD", "DIS", "NKE", "SBUX",
    "XOM", "CVX", "COP", "SLB", "GE", "CAT", "BA", "RTX", "LMT", "HON", "UNP", "UPS",
    "DE", "LIN", "NEE", "NEM", "FCX", "VZ", "T", "GM", "F", "BABA",
]
US_ETF_UNIVERSE: List[str] = [
    "SPY", "QQQ", "VOO", "IWM", "DIA", "GLD", "SLV", "TLT",
    "SMH", "XLF", "XLK", "XLE", "XLV", "ARKK", "IBIT",
]
US_EXNESS_UNIVERSE: List[str] = list(dict.fromkeys(US_TECH_UNIVERSE + US_BLUECHIP_UNIVERSE))
US_ALL_UNIVERSE: List[str] = list(dict.fromkeys(US_TECH_UNIVERSE + US_BLUECHIP_UNIVERSE + US_ETF_UNIVERSE))

COMMODITIES_METALS_ENERGY: List[str] = [
    "XAUUSD", "XAGUSD", "HG=F", "PL=F", "PA=F",
    "CL=F", "BZ=F", "NG=F", "RB=F", "HO=F",
]
COMMODITIES_AGRI: List[str] = [
    "ZC=F", "ZW=F", "ZS=F", "KC=F", "SB=F", "CC=F", "CT=F",
]
COMMODITIES_INDICES: List[str] = [
    "ES=F", "NQ=F", "YM=F", "RTY=F", "DXY",
]
COMMODITIES_ALL: List[str] = COMMODITIES_METALS_ENERGY + COMMODITIES_AGRI + COMMODITIES_INDICES

SCREENER_PRESET_UNIVERSES: Dict[str, List[str]] = {
    "VN_MARKET": VN_MARKET_QUALITY_UNIVERSE,
    "VN30": [
        "ACB", "BCM", "BID", "BVH", "CTG", "FPT", "GAS", "GVR", "HDB", "HPG",
        "MBB", "MSN", "MWG", "PLX", "POW", "SAB", "SHB", "SSB", "SSI", "STB",
        "TCB", "TPB", "VCB", "VHM", "VIB", "VIC", "VJC", "VNM", "VPB", "VRE",
    ],
    "BANKING": ["VCB", "BID", "CTG", "TCB", "MBB", "ACB", "VPB", "HDB", "STB", "TPB", "VIB", "SHB", "LPB", "SSB", "MSB", "OCB", "NAB", "EIB"],
    "SECURITIES": ["SSI", "VIX", "VND", "HCM", "VCI", "MBS", "SHS", "CTS", "FTS", "BSI", "AGR", "VDS", "ORS", "BVS"],
    "REAL_ESTATE": ["VHM", "VIC", "VRE", "NVL", "PDR", "DIG", "DXG", "KDH", "NLG", "CEO", "BCM", "KBC", "IDC", "SZC", "VGC", "SIP", "TCH", "HDC"],
    "TECH_ENERGY": ["FPT", "CMG", "CTR", "VTP", "ELC", "VGI", "PVD", "PVS", "BSR", "GAS", "PLX", "PC1", "REE", "NT2", "POW"],
    "CRYPTO": [
        "BTCUSDT", "ETHUSDT", "BNBUSDT", "SOLUSDT", "XRPUSDT", "ADAUSDT", "DOGEUSDT", "AVAXUSDT",
        "LINKUSDT", "SUIUSDT", "TONUSDT", "NEARUSDT", "DOTUSDT", "TRXUSDT", "LTCUSDT", "UNIUSDT",
        "APTUSDT", "ARBUSDT", "OPUSDT", "INJUSDT",
    ],
    "US_STOCKS": US_ALL_UNIVERSE,
    "US_ALL": US_ALL_UNIVERSE,
    "US_EXNESS_104": US_EXNESS_UNIVERSE,
    "US_TECH": US_TECH_UNIVERSE,
    "US_BLUECHIP": US_BLUECHIP_UNIVERSE,
    "US_ETF": US_ETF_UNIVERSE,
    "FOREX": FOREX_ALL,
    "FOREX_ALL": FOREX_ALL,
    "FOREX_28": FOREX_28,
    "FOREX_MAJORS": FOREX_MAJORS,
    "FOREX_EXOTICS": FOREX_EXOTICS,
    "COMMODITIES": COMMODITIES_ALL,
    "COMMODITIES_ALL": COMMODITIES_ALL,
    "COMMODITIES_METALS_ENERGY": COMMODITIES_METALS_ENERGY,
    "COMMODITIES_AGRI": COMMODITIES_AGRI,
    "GOLD_METALS": ["XAUUSD", "XAGUSD"],
    "CRYPTO_TOP15": [
        "BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT",
        "DOGEUSDT", "ADAUSDT", "AVAXUSDT", "LINKUSDT", "SUIUSDT",
        "TONUSDT", "DOTUSDT", "LTCUSDT", "TRXUSDT", "ATOMUSDT",
    ],
}

_GLOBAL_UNIVERSE_KEYS = {
    "CRYPTO", "CRYPTO_TOP15", "CRYPTO_TOP50", "CRYPTO_TOP100", "CRYPTO_ALL_LIQUID",
    "US_STOCKS", "US_ALL", "US_EXNESS_104", "US_TECH", "US_BLUECHIP", "US_ETF",
    "FOREX", "FOREX_ALL", "FOREX_28", "FOREX_MAJORS", "FOREX_EXOTICS", "GOLD_METALS",
    "COMMODITIES", "COMMODITIES_ALL", "COMMODITIES_METALS_ENERGY", "COMMODITIES_AGRI",
}


def _resolve_universe_symbols(
    u_key: str,
    symbols: List[str],
    quality_only: bool,
    min_price_vnd: float,
) -> tuple:
    """
    Resolve dynamic or preset universe symbols.
    Returns (symbol_list, universe_total_discovered, pre_filtered_out, used_dynamic_vn_filter).
    """
    eff_min_p = float(min_price_vnd) if quality_only else 0.0

    if u_key == "WATCHLIST" and symbols:
        return list(symbols), len(symbols), 0, False

    # Dynamic Vietnam full-exchange & live index universes (SSI iBoard / Vietcap)
    if u_key in ("VN_ALL", "HOSE", "HNX", "UPCOM", "VN100", "VN30", "HNX30"):
        max_cap = 420 if u_key in ("VN_ALL", "HOSE") else (300 if u_key == "HNX" else 220)
        dyn_syms, total_listed, pre_out = fetch_vn_exchange_universe(
            scope=u_key,
            min_price_vnd=eff_min_p,
            priority_tickers=VN_MARKET_QUALITY_UNIVERSE,
            max_symbols=max_cap,
        )
        if dyn_syms:
            return dyn_syms, total_listed, pre_out, True
        fallback = SCREENER_PRESET_UNIVERSES.get(u_key, VN_MARKET_QUALITY_UNIVERSE)
        return list(fallback), len(fallback), 0, False

    # Dynamic Binance Spot USDT top volume universes
    if u_key in ("CRYPTO", "CRYPTO_TOP50"):
        syms, total_u = fetch_binance_top_usdt_symbols(limit=50, min_quote_vol_usd=3_000_000.0)
        return syms, total_u, 0, False
    if u_key == "CRYPTO_TOP100":
        syms, total_u = fetch_binance_top_usdt_symbols(limit=100, min_quote_vol_usd=2_000_000.0)
        return syms, total_u, 0, False
    if u_key == "CRYPTO_ALL_LIQUID":
        syms, total_u = fetch_binance_top_usdt_symbols(limit=160, min_quote_vol_usd=5_000_000.0)
        return syms, total_u, 0, False

    preset = SCREENER_PRESET_UNIVERSES.get(u_key, symbols or VN_MARKET_QUALITY_UNIVERSE)
    return list(preset), len(preset), 0, False

RANK_STRATEGIES: List[Dict[str, Any]] = [
    {
        "id": "bot_gold_4h1d_keltner",
        "name": "🏆 TOP 1 Bot · Vàng & Bạc (5CB + CHOP + BullMR/BearMR · Proxy ATR SL/TP 2:4 · x8)",
        "indicators": ["BOLL", "SAR", "CM_MACD_MTF", "WEIS_WAVE", "TSI", "CHOP"],
        "use_ma100_filter": False,
        "trade_direction": "BOTH",
        "htf_trend_filter": "1D",
        "cfg": dict(
            use_macd=True, use_adx=False, use_weis_wave=True,
            extra_indicators=["BOLL", "SAR", "TSI", "CHOP"],
            combine_mode="MAJORITY",
            use_ma100_filter=False, trade_direction="BOTH", htf_trend_filter="1D",
            exit_mode="atr_only", stop_loss_pct=0.0, take_profit_pct=0.0, trailing_stop_pct=0.0,
            atr_sl_mult=2.0, atr_tp_mult=4.0, leverage=8.0, sl_on_close=False,
        ),
    },
    {
        "id": "bot_crypto_1d_supertrend",
        "name": "🥈 TOP 2 Bot · Crypto Top-50 2 Chiều (SuperTrend 1D · Proxy · x2)",
        "indicators": ["SUPERTREND"],
        "use_ma100_filter": False,
        "trade_direction": "BOTH",
        "htf_trend_filter": "1W",
        "cfg": dict(
            use_macd=False, use_adx=False, use_weis_wave=False, use_supertrend=True,
            extra_indicators=[],
            combine_mode="AND",
            use_ma100_filter=False, trade_direction="BOTH", htf_trend_filter="1W",
            exit_mode="supertrend", stop_loss_pct=0.0, take_profit_pct=0.0, trailing_stop_pct=0.0,
            atr_sl_mult=2.0, atr_tp_mult=0.0, leverage=2.0, funding_rate_8h=0.0001, sl_on_close=False,
        ),
    },
    {
        "id": "us_mega15_1d_rsi2",
        "name": "🥉 TOP 3 Bot · Cổ phiếu Mỹ (GoldenCross + ADX≥22 + RSI2<5 + CRSI≤30 + CMF>0 · SMA5 Proxy)",
        "indicators": ["CMF", "RSI2", "CONNORS_RSI", "ADX_DI"],
        "use_ma100_filter": False,
        "use_golden_cross": True,
        "trade_direction": "LONG",
        "cfg": dict(
            use_macd=False, use_adx=True, adx_threshold=22.0, use_weis_wave=False,
            extra_indicators=["CMF", "RSI2", "CONNORS_RSI"],
            use_golden_cross=True, trade_direction="LONG",
            exit_mode="sma5_rebound", stop_loss_pct=0.0, take_profit_pct=0.0, trailing_stop_pct=0.0,
            atr_sl_mult=2.5, atr_tp_mult=0.0, leverage=2.0, sl_on_close=False,
        ),
    },
    {
        "id": "vn_sniper_1d",
        "name": "🏅 TOP 4 Bot · VN Sniper 1D (VNI>MA50 + MA100 + 5CB(20p)≥3 + OBV + Z≤-1.5 · Chandelier 2×ATR)",
        "indicators": ["OBV", "ZSCORE"],
        "use_ma100_filter": True,
        "trade_direction": "LONG",
        "cfg": dict(
            use_macd=False, use_adx=False, use_weis_wave=False,
            extra_indicators=["OBV", "ZSCORE"],
            use_ma100_filter=True, use_vni_regime=True, core5_gate_window=20,
            trade_direction="LONG", exit_mode="chandelier_2atr",
            stop_loss_pct=7.0, take_profit_pct=0.0, trailing_stop_pct=0.0,
            sl_on_close=True,
        ),
    },
    {
        "id": "bot_crypto_4h1d_2way",
        "name": "Bot Crypto Top-15 2 chiều (4h+1D · x2): OBV + Z-Score",
        "indicators": ["OBV", "ZSCORE"],
        "use_ma100_filter": True,
        "trade_direction": "BOTH",
        "htf_trend_filter": "1D",
        "cfg": dict(
            use_macd=False, use_adx=False, use_weis_wave=False,
            extra_indicators=["OBV", "ZSCORE"],
            use_ma100_filter=True, trade_direction="BOTH", htf_trend_filter="1D",
            exit_mode="pullback_rebound", stop_loss_pct=0.0, take_profit_pct=0.0, trailing_stop_pct=0.0,
            atr_sl_mult=2.5, atr_tp_mult=0.0, leverage=2.0, funding_rate_8h=0.0001, sl_on_close=True,
        ),
    },
    {
        "id": "sniper_gc_vni_obv_zscore",
        "name": "Siêu Bắn Tỉa Win 90%: Golden Cross + VNI>MA50 + OBV + Z-Score",
        "indicators": ["OBV", "ZSCORE"],
        "use_ma100_filter": False,
        "use_golden_cross": True,
        "use_vni_regime": True,
        "core5_gate_window": 0,
        "cfg": dict(
            use_macd=False, use_adx=False, use_weis_wave=False,
            extra_indicators=["OBV", "ZSCORE"],
            use_golden_cross=True, use_vni_regime=True,
            exit_mode="pullback_rebound", stop_loss_pct=0.07, take_profit_pct=0.20, trailing_stop_pct=0.0, sl_on_close=True,
        ),
    },
    {
        "id": "sniper_vni_core5_obv_zscore",
        "name": "Bắn Tỉa 5CB Win 88%: VNI>MA50 + 5CB(20p) + MA100 + OBV + Z-Score",
        "indicators": ["OBV", "ZSCORE"],
        "use_ma100_filter": True,
        "use_golden_cross": False,
        "use_vni_regime": True,
        "core5_gate_window": 20,
        "cfg": dict(
            use_macd=False, use_adx=False, use_weis_wave=False,
            extra_indicators=["OBV", "ZSCORE"],
            use_ma100_filter=True, use_vni_regime=True, core5_gate_window=20,
            exit_mode="pullback_rebound", stop_loss_pct=0.07, take_profit_pct=0.20, trailing_stop_pct=0.0, sl_on_close=True,
        ),
    },
    {
        "id": "gc_core5_obv_zscore",
        "name": "Lọc kép Golden Cross Win 80%: GC + 5CB(20p) + OBV + Z-Score",
        "indicators": ["OBV", "ZSCORE"],
        "use_ma100_filter": False,
        "use_golden_cross": True,
        "use_vni_regime": False,
        "core5_gate_window": 20,
        "cfg": dict(
            use_macd=False, use_adx=False, use_weis_wave=False,
            extra_indicators=["OBV", "ZSCORE"],
            use_golden_cross=True, core5_gate_window=20,
            exit_mode="pullback_rebound", stop_loss_pct=0.07, take_profit_pct=0.20, trailing_stop_pct=0.0, sl_on_close=True,
        ),
    },
    {
        "id": "gc_obv_zscore",
        "name": "Golden Cross Toàn diện Win 79%: MA50>200 + OBV + Z-Score",
        "indicators": ["OBV", "ZSCORE"],
        "use_ma100_filter": False,
        "use_golden_cross": True,
        "use_vni_regime": False,
        "core5_gate_window": 0,
        "cfg": dict(
            use_macd=False, use_adx=False, use_weis_wave=False,
            extra_indicators=["OBV", "ZSCORE"],
            use_golden_cross=True,
            exit_mode="pullback_rebound", stop_loss_pct=0.07, take_profit_pct=0.20, trailing_stop_pct=0.0, sl_on_close=True,
        ),
    },
    {
        "id": "gc_cmf_rsi2",
        "name": "Quant RSI(2) < 5 · DD 6%: Golden Cross + CMF + RSI(2) (Chốt SMA5)",
        "indicators": ["CMF", "RSI2"],
        "use_ma100_filter": False,
        "use_golden_cross": True,
        "use_vni_regime": False,
        "core5_gate_window": 0,
        "cfg": dict(
            use_macd=False, use_adx=False, use_weis_wave=False,
            extra_indicators=["CMF", "RSI2"],
            use_golden_cross=True,
            exit_mode="sma5_rebound", stop_loss_pct=0.07, take_profit_pct=0.20, trailing_stop_pct=0.0, sl_on_close=True,
        ),
    },
    {
        "id": "hybrid_core5_obv_zscore",
        "name": "Lọc kép 2 tầng #1: 5 chỉ báo (20p) + MA100 + OBV + Z-Score",
        "indicators": ["OBV", "ZSCORE"],
        "use_ma100_filter": True,
        "core5_gate_window": 20,
        "cfg": dict(
            use_macd=False, use_adx=False, use_weis_wave=False,
            extra_indicators=["OBV", "ZSCORE"],
            use_ma100_filter=True, core5_gate_window=20,
            exit_mode="pullback_rebound", stop_loss_pct=0.07, take_profit_pct=0.20, trailing_stop_pct=0.0, sl_on_close=True,
        ),
    },
    {
        "id": "hybrid_core5_cmf_wr",
        "name": "Lọc kép 2 tầng Cân bằng: 5 chỉ báo (20p) + MA100 + CMF + WR",
        "indicators": ["CMF", "WR"],
        "use_ma100_filter": True,
        "core5_gate_window": 20,
        "cfg": dict(
            use_macd=False, use_adx=False, use_weis_wave=False,
            extra_indicators=["CMF", "WR"],
            use_ma100_filter=True, core5_gate_window=20,
            exit_mode="pullback_rebound", stop_loss_pct=0.07, take_profit_pct=0.20, trailing_stop_pct=0.0, sl_on_close=True,
        ),
    },
    {
        "id": "hybrid_core5_adl_wr",
        "name": "Lọc kép 2 tầng An toàn: 5 chỉ báo (20p) + MA100 + A/D Line + WR",
        "indicators": ["AD_LINE", "WR"],
        "use_ma100_filter": True,
        "core5_gate_window": 20,
        "cfg": dict(
            use_macd=False, use_adx=False, use_weis_wave=False,
            extra_indicators=["AD_LINE", "WR"],
            use_ma100_filter=True, core5_gate_window=20,
            exit_mode="pullback_rebound", stop_loss_pct=0.07, take_profit_pct=0.20, trailing_stop_pct=0.0, sl_on_close=True,
        ),
    },
    {
        "id": "user_5_bb_sar_macd_ww_tsi",
        "name": "5 chỉ báo (BB+SAR+MACD+WW+TSI) + SuperTrend + MA100 (Gồng sóng)",
        "indicators": ["BOLL", "SAR", "CM_MACD_MTF", "WEIS_WAVE", "TSI", "SUPERTREND"],
        "use_ma100_filter": True,
        "core5_gate_window": 0,
        "cfg": dict(
            use_macd=True,
            use_adx=False,
            use_weis_wave=True,
            use_supertrend=True,
            extra_indicators=["BOLL", "SAR", "TSI"],
            combine_mode="MAJORITY",
            use_ma100_filter=True,
            exit_mode="supertrend",
            stop_loss_pct=0.07,
            take_profit_pct=0.0,
            trailing_stop_pct=0.08,
            sl_on_close=True,
        ),
    },
    {
        "id": "pullback_obv_zscore",
        "name": "Pullback Định Lượng (MA100 + OBV + Z-Score · SL đóng cửa 7%)",
        "indicators": ["OBV", "ZSCORE"],
        "use_ma100_filter": True,
        "cfg": dict(use_macd=False, use_adx=False, use_weis_wave=False, extra_indicators=["OBV", "ZSCORE"], use_ma100_filter=True, exit_mode="pullback_rebound", stop_loss_pct=0.07, take_profit_pct=0.20, trailing_stop_pct=0.0, sl_on_close=True),
    },
    {
        "id": "pullback_adl_wr",
        "name": "Tích Lũy Dòng Tiền (MA100 + A/D Line + WR · SL đóng cửa 7%)",
        "indicators": ["AD_LINE", "WR"],
        "use_ma100_filter": True,
        "cfg": dict(use_macd=False, use_adx=False, use_weis_wave=False, extra_indicators=["AD_LINE", "WR"], use_ma100_filter=True, exit_mode="pullback_rebound", stop_loss_pct=0.07, take_profit_pct=0.20, trailing_stop_pct=0.0, sl_on_close=True),
    },
    {
        "id": "pullback_cmf_wr",
        "name": "Dòng Tiền Bắt Nhịp Chỉnh (MA100 + CMF + WR · SL đóng cửa 7%)",
        "indicators": ["CMF", "WR"],
        "use_ma100_filter": True,
        "cfg": dict(use_macd=False, use_adx=False, use_weis_wave=False, extra_indicators=["CMF", "WR"], use_ma100_filter=True, exit_mode="pullback_rebound", stop_loss_pct=0.07, take_profit_pct=0.20, trailing_stop_pct=0.0, sl_on_close=True),
    },
    {
        "id": "pullback_cmf_zscore",
        "name": "Dòng Tiền + Z-Score (MA100 + CMF + Z-Score · SL đóng cửa 7%)",
        "indicators": ["CMF", "ZSCORE"],
        "use_ma100_filter": True,
        "cfg": dict(use_macd=False, use_adx=False, use_weis_wave=False, extra_indicators=["CMF", "ZSCORE"], use_ma100_filter=True, exit_mode="pullback_rebound", stop_loss_pct=0.07, take_profit_pct=0.20, trailing_stop_pct=0.0, sl_on_close=True),
    },
    {
        "id": "pullback_obv_wr",
        "name": "Săn Nhịp Chỉnh (MA100 + OBV + WR · SL đóng cửa 7%)",
        "indicators": ["OBV", "WR"],
        "use_ma100_filter": True,
        "cfg": dict(use_macd=False, use_adx=False, use_weis_wave=False, extra_indicators=["OBV", "WR"], use_ma100_filter=True, exit_mode="pullback_rebound", stop_loss_pct=0.07, take_profit_pct=0.20, trailing_stop_pct=0.0, sl_on_close=True),
    },
    {
        "id": "pullback_hull_wr",
        "name": "Hull Suite + Williams %R (MA100 · SL đóng cửa 7%)",
        "indicators": ["HULL_SUITE", "WR"],
        "use_ma100_filter": True,
        "cfg": dict(use_macd=False, use_adx=False, use_weis_wave=False, extra_indicators=["HULL_SUITE", "WR"], use_ma100_filter=True, exit_mode="pullback_rebound", stop_loss_pct=0.07, take_profit_pct=0.20, trailing_stop_pct=0.0, sl_on_close=True),
    },
    {
        "id": "pullback_alpha_crsi",
        "name": "AlphaTrend + Connors RSI (MA100 · SL đóng cửa 7%)",
        "indicators": ["ALPHA_TREND", "CONNORS_RSI"],
        "use_ma100_filter": True,
        "cfg": dict(use_macd=False, use_adx=False, use_weis_wave=False, extra_indicators=["ALPHA_TREND", "CONNORS_RSI"], use_ma100_filter=True, exit_mode="pullback_rebound", stop_loss_pct=0.07, take_profit_pct=0.20, trailing_stop_pct=0.0, sl_on_close=True),
    },
    {
        "id": "pullback_obv_cci",
        "name": "Pullback Sâu An Toàn (MA100 + OBV + CCI · SL đóng cửa 7%)",
        "indicators": ["OBV", "CCI"],
        "use_ma100_filter": True,
        "cfg": dict(use_macd=False, use_adx=False, use_weis_wave=False, extra_indicators=["OBV", "CCI"], use_ma100_filter=True, exit_mode="pullback_rebound", stop_loss_pct=0.07, take_profit_pct=0.20, trailing_stop_pct=0.0, sl_on_close=True),
    },
    {
        "id": "supertrend_wr",
        "name": "SuperTrend + Williams %R (MA100 · SL đóng cửa 7%)",
        "indicators": ["SUPERTREND", "WR"],
        "use_ma100_filter": True,
        "cfg": dict(use_macd=False, use_adx=False, use_weis_wave=False, use_supertrend=True, extra_indicators=["WR"], use_ma100_filter=True, exit_mode="pullback_rebound", stop_loss_pct=0.07, take_profit_pct=0.20, trailing_stop_pct=0.0, sl_on_close=True),
    },
    {
        "id": "ut_bot_qqe",
        "name": "UT Bot + QQE Mod [QuantNomad + Mihkel00]",
        "indicators": ["UT_BOT", "QQE_MOD"],
        "cfg": dict(use_macd=False, use_adx=False, use_weis_wave=False, extra_indicators=["UT_BOT", "QQE_MOD"], exit_mode="selected_bearish", trailing_stop_pct=0.08),
    },
    {
        "id": "hull_alpha",
        "name": "Hull Suite + AlphaTrend [InSilico + Kivanc]",
        "indicators": ["HULL_SUITE", "ALPHA_TREND"],
        "cfg": dict(use_macd=False, use_adx=False, use_weis_wave=False, extra_indicators=["HULL_SUITE", "ALPHA_TREND"], exit_mode="selected_bearish", trailing_stop_pct=0.08),
    },
    {
        "id": "supertrend_only",
        "name": "SuperTrend ATR (Gồng sóng PF cao nhất)",
        "indicators": ["SUPERTREND"],
        "cfg": dict(use_macd=False, use_adx=False, use_weis_wave=False, use_supertrend=True, exit_mode="supertrend", trailing_stop_pct=0.08),
    },
    {
        "id": "squeeze_supertrend",
        "name": "Squeeze + SuperTrend ATR",
        "indicators": ["SQUEEZE_MOMENTUM", "SUPERTREND"],
        "cfg": dict(use_macd=False, use_adx=False, use_weis_wave=False, use_squeeze=True, use_supertrend=True, trailing_stop_pct=0.08),
    },
    {
        "id": "ichimoku",
        "name": "Mây Ichimoku Cloud",
        "indicators": ["ICHIMOKU"],
        "cfg": dict(use_macd=False, use_adx=False, use_weis_wave=False, extra_indicators=["ICHIMOKU"], trailing_stop_pct=0.08),
    },
    {
        "id": "alphatrend_only",
        "name": "AlphaTrend [KivancOzbilgic] (PF 1.22 · +8.7%)",
        "indicators": ["ALPHA_TREND"],
        "cfg": dict(use_macd=False, use_adx=False, use_weis_wave=False, extra_indicators=["ALPHA_TREND"], exit_mode="selected_bearish", trailing_stop_pct=0.08),
    },
    {
        "id": "macd_adx_ww",
        "name": "MACD MTF + ADX/DI + Weis Wave",
        "indicators": ["CM_MACD_MTF", "ADX_DI", "WEIS_WAVE"],
        "cfg": dict(use_macd=True, use_adx=True, use_weis_wave=True, trailing_stop_pct=0.08),
    },
]


def _core_bull_series(df: pd.DataFrame, code: str) -> pd.Series:
    if code == "CM_MACD_MTF":
        return (df["cm_macd"] > df["cm_signal"]) & (df["cm_hist"] > df["cm_hist"].shift(1))
    if code == "ADX_DI":
        return (df["di_plus"] > df["di_minus"]) & (df["adx"] >= 20.0)
    if code == "WEIS_WAVE":
        return df["ww_wave"] > 0
    if code == "SUPERTREND":
        return df["st_trend"] > 0
    if code == "SQUEEZE_MOMENTUM":
        return (df["sqz_mom"] > 0) & (df["sqz_color"] == 1)
    if code == "WAVETREND":
        return (df["wt1"] > df["wt2"]) & (df["wt1"] <= 0.0)
    return pd.Series(False, index=df.index)


def _core_bear_series(df: pd.DataFrame, code: str) -> pd.Series:
    if code == "CM_MACD_MTF":
        return (df["cm_macd"] < df["cm_signal"]) & (df["cm_hist"] <= df["cm_hist"].shift(1))
    if code == "ADX_DI":
        return (df["di_minus"] > df["di_plus"]) & (df["adx"] >= 20.0)
    if code == "WEIS_WAVE":
        return df["ww_wave"] < 0
    if code == "SUPERTREND":
        return df["st_trend"] < 0
    if code == "SQUEEZE_MOMENTUM":
        return (df["sqz_mom"] < 0) | ((df["sqz_color"] == 2) & (df["sqz_color"].shift(1) == 2))
    if code == "WAVETREND":
        return (df["wt1"] < df["wt2"]) & (df["wt1"] >= 40.0)
    return pd.Series(False, index=df.index)


def _resolve_exit_settings(target_inds: List[str], exit_mode: str = "auto") -> tuple[str, float]:
    mode = str(exit_mode or "auto").strip().lower()
    if mode == "auto":
        if "KELTNER_BO" in target_inds:
            return "atr_only", 0.0
        if "RSI2" in target_inds:
            return "sma5_rebound", 0.0
        if any(ind in PULLBACK_OSCILLATORS for ind in target_inds):
            return "pullback_rebound", 0.0
        if target_inds == ["SUPERTREND"]:
            return "supertrend", 0.08
        return "selected_bearish", 0.08
    if mode in ("pullback_rebound", "sma5_rebound", "atr_only", "chandelier_2atr"):
        return mode, 0.0
    if mode in ("supertrend", "macd_or_di", "macd_cross", "any_bearish", "squeeze", "wavetrend", "selected_bearish", "consensus"):
        return mode, 0.08
    return "selected_bearish", 0.08


def _global_px_dec(val: float) -> int:
    av = abs(float(val or 0.0))
    if av < 0.001:
        return 8
    if av < 0.1:
        return 6
    if av < 20.0:
        return 4
    return 2


def _round_px(val: float, is_global: bool) -> float:
    if not np.isfinite(val) or val <= 0:
        return 0.0
    if is_global:
        return round(float(val), _global_px_dec(val))
    # Vietnam exchange tick-size rounding (HOSE/HNX clean steps)
    if val >= 50000:
        return float(round(val / 100.0) * 100)
    if val >= 10000:
        return float(round(val / 50.0) * 50)
    return float(round(val / 10.0) * 10)


def _build_trade_setup(
    df: pd.DataFrame,
    target_inds: List[str],
    resolved_exit: str,
    fresh_count: int,
    is_global: bool,
    signal_side: str = "LONG",
    atr_sl_mult: float = 0.0,
    atr_tp_mult: float = 0.0,
) -> Dict[str, Any]:
    """Compute realistic strategy-specific Entry Zone, Stop Loss, TP1/TP2, and R:R for LONG or SHORT plotting."""
    c = df["close"].astype(float)
    h = df["high"].astype(float)
    l = df["low"].astype(float)
    last_c = float(c.iloc[-1])
    ma20 = float(c.rolling(20, min_periods=10).mean().iloc[-1])
    ma50 = float(c.rolling(50, min_periods=20).mean().iloc[-1])
    ma100 = float(c.rolling(100, min_periods=50).mean().iloc[-1]) if len(df) >= 50 else ma50
    hi10 = float(h.tail(10).max())
    hi20 = float(h.tail(20).max())
    hi60 = float(h.tail(60).max())
    lo10 = float(l.tail(10).min())
    lo20 = float(l.tail(20).min())
    lo60 = float(l.tail(60).min())

    tr = pd.concat([(h - l), (h - c.shift(1)).abs(), (l - c.shift(1)).abs()], axis=1).max(axis=1)
    atr14 = float(tr.ewm(alpha=1.0 / 14.0, adjust=False).mean().iloc[-1])
    if not np.isfinite(atr14) or atr14 <= 0:
        atr14 = last_c * 0.025

    is_pullback = resolved_exit in ("pullback_rebound", "sma5_rebound")
    dist_ma20_pct = ((last_c - ma20) / ma20 * 100.0) if ma20 > 0 else 0.0
    is_short = str(signal_side or "LONG").upper() == "SHORT"

    if is_short:
        # SHORT setup: sell near resistance, SL ABOVE entry, TP1/TP2 BELOW entry!
        if is_pullback:
            status = "SHORT_ZONE"
            status_label = "Vùng Bán Short (Hồi đỉnh)"
            e_low = min(last_c * 0.996, ma20)
            e_high = max(last_c * 1.004, min(hi10 * 1.005, last_c + 0.75 * atr14))
        else:
            status = "SHORT_ZONE" if (fresh_count > 0 or dist_ma20_pct >= -4.5) else "WAIT_PULLBACK"
            status_label = "Mới bật Short*" if fresh_count > 0 else ("Điểm bán Short" if status == "SHORT_ZONE" else "Chờ hồi test MA20")
            e_low = last_c * 0.995
            e_high = max(last_c * 1.005, last_c + 0.65 * atr14)
        if e_low > e_high:
            e_low, e_high = e_high * 0.992, e_low
        entry_mid = (e_low + e_high) / 2.0
        sl_mult = atr_sl_mult if atr_sl_mult > 0 else 2.0
        tp_mult = atr_tp_mult if atr_tp_mult > 0 else 3.0
        sl = entry_mid + sl_mult * atr14
        risk = max(sl - entry_mid, entry_mid * 0.008)
        tp1 = max(entry_mid * 0.5, entry_mid - max(1.5 * risk, (tp_mult * 0.65) * atr14))
        tp2 = max(entry_mid * 0.35, min(lo20 if lo20 < tp1 else tp1 - 0.8 * risk, entry_mid - max(2.2 * risk, tp_mult * atr14)))
        if tp2 >= tp1:
            tp2 = max(entry_mid * 0.3, tp1 - 0.8 * risk)
        note = "Bán khống (SHORT) thuận xu hướng giảm; cắt lỗ phía trên SL; chốt lời khi giá giảm về TP1/TP2."

        e_low_r, e_high_r = _round_px(e_low, is_global), _round_px(e_high, is_global)
        if e_low_r > e_high_r:
            e_low_r, e_high_r = e_high_r, e_low_r
        mid_r = (e_low_r + e_high_r) / 2.0
        sl_r = _round_px(sl, is_global)
        tp1_r = _round_px(tp1, is_global)
        tp2_r = _round_px(tp2, is_global)
        risk_pct = round((sl_r - mid_r) / mid_r * 100.0, 2) if mid_r > 0 else 3.0
        tp1_pct = round((mid_r - tp1_r) / mid_r * 100.0, 2) if mid_r > 0 else 5.0
        tp2_pct = round((mid_r - tp2_r) / mid_r * 100.0, 2) if mid_r > 0 else 8.0
        rr_tp1 = round(tp1_pct / risk_pct, 2) if risk_pct > 0 else 1.5
        rr_tp2 = round(tp2_pct / risk_pct, 2) if risk_pct > 0 else 2.0
        return {
            "side": "SHORT",
            "status": status,
            "status_label": status_label,
            "style": "PULLBACK" if is_pullback else "TREND",
            "entry_low": e_low_r,
            "entry_high": e_high_r,
            "stop_loss": sl_r,
            "sl_pct": risk_pct,
            "tp1": tp1_r,
            "tp1_pct": tp1_pct,
            "tp2": tp2_r,
            "tp2_pct": tp2_pct,
            "rr_tp1": rr_tp1,
            "rr_tp2": rr_tp2,
            "ma20": _round_px(ma20, is_global),
            "ma50": _round_px(ma50, is_global),
            "ma100": _round_px(ma100, is_global),
            "note": note,
        }

    if is_pullback:
        # Pullback strategies buy near support (MA20/MA50/Lo10), never chase extended rallies
        if dist_ma20_pct <= 1.5:
            status = "BUY_ZONE"
            status_label = "Vùng mua Pullback"
            e_low = max(lo10 * 0.995, last_c - 0.75 * atr14)
            e_high = min(last_c * 1.005, max(last_c, ma20))
            if e_low > e_high:
                e_low = e_high * 0.985
        else:
            status = "WAIT_PULLBACK"
            status_label = "Chờ chỉnh về MA20"
            e_low = max(ma50, ma20 - 0.5 * atr14)
            e_high = ma20 * 1.005
            if e_low > e_high:
                e_low = e_high * 0.98
        entry_mid = (e_low + e_high) / 2.0
        # Stop loss & targets: respect explicit ATR multipliers symmetrically with SHORT!
        if atr_sl_mult > 0:
            sl = max(entry_mid * 0.5, entry_mid - atr_sl_mult * atr14)
        else:
            tech_sl = min(lo20 * 0.99, entry_mid - 1.5 * atr14)
            sl = min(entry_mid * 0.962, max(entry_mid * 0.935, tech_sl))
        risk = max(entry_mid - sl, entry_mid * 0.008 if atr_sl_mult > 0 else entry_mid * 0.03)
        if atr_tp_mult > 0:
            tp1 = entry_mid + max(1.5 * risk, (atr_tp_mult * 0.65) * atr14)
            tp2 = max(tp1 + 0.8 * risk, entry_mid + max(2.2 * risk, atr_tp_mult * atr14))
        else:
            tp1 = max(min(hi20, entry_mid + 2.2 * risk), entry_mid + 1.5 * risk)
            tp2 = max(tp1 + 0.8 * risk, min(hi60, entry_mid + 3.2 * risk))
        note = "Canh mua vùng hỗ trợ; cắt lỗ đóng nến dưới SL; chốt dần khi WR/Connors/Z-Score hồi quá mua."
    else:
        # Trend / Breakout strategies (SuperTrend, Ichimoku, AlphaTrend, Hull Suite, UT Bot...)
        st_col = "st_val" if "st_val" in df.columns else ("st_line" if "st_line" in df.columns else "")
        st_line = float(df[st_col].iloc[-1]) if (st_col and not np.isnan(df[st_col].iloc[-1]) and df[st_col].iloc[-1] < last_c) else 0.0
        if fresh_count > 0 or dist_ma20_pct <= 4.5:
            status = "BUY_ZONE"
            status_label = "Điểm mua Xu hướng" if fresh_count == 0 else "Mới bật tín hiệu*"
            e_low = max(st_line if st_line > 0 else ma20 * 0.99, last_c - 0.65 * atr14)
            e_high = last_c * 1.006
            if e_low > e_high:
                e_low = last_c * 0.985
        else:
            status = "WAIT_PULLBACK"
            status_label = "Đã kéo xa — chờ test MA20"
            e_low = ma20 * 0.995
            e_high = ma20 + 0.55 * atr14
        entry_mid = (e_low + e_high) / 2.0
        if atr_sl_mult > 0:
            sl = max(entry_mid * 0.5, entry_mid - atr_sl_mult * atr14)
        else:
            tech_sl = st_line * 0.992 if (st_line > 0 and st_line < entry_mid * 0.97) else min(lo10 * 0.99, entry_mid - 1.7 * atr14)
            sl = min(entry_mid * 0.955, max(entry_mid * 0.935, tech_sl))
        risk = max(entry_mid - sl, entry_mid * 0.008 if atr_sl_mult > 0 else entry_mid * 0.035)
        if atr_tp_mult > 0:
            tp1 = entry_mid + max(1.5 * risk, (atr_tp_mult * 0.65) * atr14)
            tp2 = max(tp1 + 0.8 * risk, entry_mid + max(2.2 * risk, atr_tp_mult * atr14))
        else:
            tp1 = max(min(hi20 * 1.02, entry_mid + 2.4 * risk), entry_mid + 1.8 * risk)
            tp2 = max(tp1 + 1.0 * risk, min(hi60 * 1.02, entry_mid + 3.8 * risk))
        note = "Bám xu hướng theo nến 1D; SL đóng nến 6% & gồng sóng theo SuperTrend / AlphaTrend / Trailing 8%."

    e_low_r = _round_px(e_low, is_global)
    e_high_r = _round_px(e_high, is_global)
    if e_low_r > e_high_r:
        e_low_r, e_high_r = e_high_r, e_low_r
    mid_r = (e_low_r + e_high_r) / 2.0
    sl_r = _round_px(sl, is_global)
    tp1_r = _round_px(tp1, is_global)
    tp2_r = _round_px(tp2, is_global)

    risk_pct = round((mid_r - sl_r) / mid_r * 100.0, 1) if mid_r > 0 else 6.0
    tp1_pct = round((tp1_r - mid_r) / mid_r * 100.0, 1) if mid_r > 0 else 8.0
    tp2_pct = round((tp2_r - mid_r) / mid_r * 100.0, 1) if mid_r > 0 else 15.0
    rr_tp1 = round(tp1_pct / risk_pct, 2) if risk_pct > 0 else 1.5
    rr_tp2 = round(tp2_pct / risk_pct, 2) if risk_pct > 0 else 2.5

    return {
        "side": "LONG",
        "status": status,
        "status_label": status_label,
        "style": "PULLBACK" if is_pullback else "TREND",
        "entry_low": e_low_r,
        "entry_high": e_high_r,
        "stop_loss": sl_r,
        "sl_pct": risk_pct,
        "tp1": tp1_r,
        "tp1_pct": tp1_pct,
        "tp2": tp2_r,
        "tp2_pct": tp2_pct,
        "rr_tp1": rr_tp1,
        "rr_tp2": rr_tp2,
        "ma20": _round_px(ma20, is_global),
        "ma50": _round_px(ma50, is_global),
        "ma100": _round_px(ma100, is_global),
        "note": note,
    }


def _daily_vol_scale(interval: str) -> float:
    """Scale factor to normalize a single bar's volume into daily-equivalent volume for VN liquidity gates."""
    s = str(interval or "1D").strip()
    if s.endswith("M") and not s.endswith("min"):
        return 1.0 / 21.0
    low = s.lower()
    digits = "".join(ch for ch in s if ch.isdigit())
    mult = max(1, int(digits)) if digits else 1
    if low.endswith("w"):
        return 1.0 / (5.0 * mult)
    if low.endswith("d"):
        return 1.0 / float(mult)
    if low.endswith("h"):
        # VN market trades ~4.5 hours/day
        return max(1.0, 4.5 / float(mult))
    if low.endswith("m"):
        # VN market trades ~270 minutes/day
        return max(1.0, 270.0 / float(mult))
    return 1.0


def _compute_core5_recent_max(df: pd.DataFrame, extra_map: Dict[str, Any], window: int) -> int:
    """Return max bullish score (0..5) of the 5 core indicators (BOLL, SAR, CM_MACD_MTF, WEIS_WAVE, TSI) within the last `window` bars."""
    w = max(1, int(window))
    missing = [k for k in ("BOLL", "SAR", "TSI") if k not in extra_map]
    gate_map = compute_extra_indicator_signals(df, missing) if missing else {}
    g_boll = extra_map["BOLL"][0] if "BOLL" in extra_map else gate_map["BOLL"][0]
    g_sar = extra_map["SAR"][0] if "SAR" in extra_map else gate_map["SAR"][0]
    g_tsi = extra_map["TSI"][0] if "TSI" in extra_map else gate_map["TSI"][0]
    g_macd = ((df["cm_macd"] > df["cm_signal"]) & (df["cm_hist"] >= df["cm_hist"].shift(1))).fillna(False).to_numpy(dtype=bool)
    g_ww = (df["ww_wave"].to_numpy(dtype=int) == 1)
    cnt = g_macd.astype(int) + g_ww.astype(int) + g_boll.astype(int) + g_sar.astype(int) + g_tsi.astype(int)
    tail = cnt[-w:] if len(cnt) >= w else cnt
    return int(np.max(tail)) if len(tail) > 0 else 0


def _eval_symbol(
    sym: str,
    raw_df: pd.DataFrame,
    origin: str,
    target_inds: List[str],
    min_liquidity_bn: float,
    min_price_vnd: float,
    min_avg_vol: float,
    quality_only: bool,
    run_bt: bool,
    use_ma100_filter: bool = False,
    exit_mode: str = "auto",
    interval: str = "1D",
    bt_combine_mode: str = "AND",
    core5_gate_window: int = 0,
    use_golden_cross: bool = False,
    use_vni_regime: bool = False,
    vni_regime_map: Optional[Dict[str, bool]] = None,
    trade_direction: str = "LONG",
    htf_trend_filter: Optional[str] = None,
    atr_sl_mult: float = 0.0,
    atr_tp_mult: float = 0.0,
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
    vol_tail20 = vol.tail(20)
    avg_vol20 = float(vol_tail20.mean()) if len(vol_tail20) > 0 else float(vol.mean())
    vol_ratio = (float(vol.iloc[-1]) / avg_vol20) if avg_vol20 > 0 else 0.0

    # Uptrend MA100 & Golden Cross (Close > MA200 and MA50 > MA200) filter status
    ma50_series = close.rolling(50, min_periods=50).mean()
    ma100_series = close.rolling(100, min_periods=50).mean()
    ma200_series = close.rolling(200, min_periods=120).mean()
    last_ma50 = float(ma50_series.iloc[-1]) if not np.isnan(ma50_series.iloc[-1]) else 0.0
    last_ma100 = float(ma100_series.iloc[-1]) if not np.isnan(ma100_series.iloc[-1]) else 0.0
    last_ma200 = float(ma200_series.iloc[-1]) if not np.isnan(ma200_series.iloc[-1]) else 0.0
    above_ma100 = bool(last_ma100 > 0 and last_close > last_ma100)
    below_ma100 = bool(last_ma100 > 0 and last_close < last_ma100)
    golden_cross = bool(last_ma200 > 0 and last_ma50 > 0 and last_close > last_ma200 and last_ma50 > last_ma200)
    death_cross = bool(last_ma200 > 0 and last_ma50 > 0 and last_close < last_ma200 and last_ma50 < last_ma200)

    # Effective trade direction (VN spot stocks default LONG unless explicitly SHORT)
    t_dir = str(trade_direction or "LONG").strip().upper()
    if t_dir not in ("LONG", "SHORT", "BOTH"):
        t_dir = "LONG"
    if not is_global and t_dir == "BOTH":
        t_dir = "LONG"

    # Optional Higher-Timeframe Trend Gate (e.g. 1D for 4h — strictly closed HTF bars!)
    htf_trend_label = None
    htf_up_ok = True
    htf_dn_ok = True
    if htf_trend_filter:
        try:
            ts_arr = df["timestamp"].to_numpy(dtype=np.int64)
            hu, hd = _build_htf_trend_masks(raw_df, ts_arr, htf_trend_filter)
            if hu is not None and len(hu) > 0:
                htf_up_ok = bool(hu[-1])
                htf_dn_ok = bool(hd[-1])
                htf_trend_label = "UP" if htf_up_ok else ("DOWN" if htf_dn_ok else "NEUTRAL")
        except Exception:
            pass

    price_vnd = last_close * 1000.0 if (not is_global and last_close < 500.0) else last_close
    vol_scale = _daily_vol_scale(interval)
    daily_eq_vol = avg_vol20 * vol_scale
    avg_val_bn = (daily_eq_vol * price_vnd) / 1e9 if not is_global else 999.0

    # Strict Anti-Junk / Stability Quality Gate for VN stocks
    if not is_global:
        if avg_val_bn < min_liquidity_bn:
            return None
        if quality_only:
            if min_price_vnd > 0 and price_vnd < min_price_vnd:
                return None
            is_high_price_bluechip = price_vnd >= 60_000.0 and avg_val_bn >= max(min_liquidity_bn, 15.0)
            if min_avg_vol > 0 and daily_eq_vol < min_avg_vol and not is_high_price_bluechip:
                return None
            active_days = int((vol_tail20 > 0).sum())
            if len(vol_tail20) >= 15 and active_days < len(vol_tail20) - 1:
                return None

    long_gate_ok = (t_dir in ("LONG", "BOTH")) and htf_up_ok
    short_gate_ok = (t_dir in ("SHORT", "BOTH")) and htf_dn_ok
    if use_ma100_filter:
        long_gate_ok = long_gate_ok and above_ma100
        short_gate_ok = short_gate_ok and below_ma100
    if use_golden_cross:
        long_gate_ok = long_gate_ok and golden_cross
        short_gate_ok = short_gate_ok and death_cross
    if not long_gate_ok and not short_gate_ok:
        return None

    extra_needed = [i for i in target_inds if i not in CORE_INDICATORS]
    extra_map = compute_extra_indicator_signals(df, extra_needed) if extra_needed else {}

    # Optional 2-Stage Core-5 Gate (LONG only)
    core5_win = int(core5_gate_window or 0)
    core5_recent_max = None
    if core5_win > 0 and long_gate_ok:
        core5_recent_max = _compute_core5_recent_max(df, extra_map, core5_win)
        if core5_recent_max < 4:
            long_gate_ok = False
    if not long_gate_ok and not short_gate_ok:
        return None

    def _collect_side(is_short_side: bool):
        m_list: List[str] = []
        f_list: List[str] = []
        for ind in target_inds:
            hit = False
            fresh = False
            if ind in CORE_INDICATORS:
                arr = (_core_bear_series(df, ind) if is_short_side else _core_bull_series(df, ind)).fillna(False).to_numpy(dtype=bool)
                hit = bool(arr[-1])
                fresh = bool((arr[-1] and not arr[-2]) or (n >= 3 and arr[-1] and arr[-2] and not arr[-3]))
            elif ind in extra_map:
                bull_arr, bear_arr = extra_map[ind]
                arr = bear_arr if is_short_side else bull_arr
                hit = bool(arr[-1])
                fresh = bool((arr[-1] and not arr[-2]) or (n >= 3 and arr[-1] and arr[-2] and not arr[-3]))
            if hit:
                m_list.append(ind)
                if fresh:
                    f_list.append(ind)
        return m_list, f_list

    long_m, long_f = _collect_side(False) if long_gate_ok else ([], [])
    short_m, short_f = _collect_side(True) if short_gate_ok else ([], [])

    # Pick winning side (LONG or SHORT)
    if short_gate_ok and (not long_gate_ok or (len(short_m), len(short_f)) > (len(long_m), len(long_f))):
        signal_side = "SHORT"
        matched, fresh_list = short_m, short_f
    else:
        signal_side = "LONG"
        matched, fresh_list = long_m, long_f

    match_cnt = len(matched)
    total_cnt = len(target_inds)
    match_ratio = (match_cnt / total_cnt) if total_cnt > 0 else 0.0
    adx_val = float(df["adx"].iloc[-1]) if not np.isnan(df["adx"].iloc[-1]) else 0.0

    currency = "USDT" if route == "crypto" else ("USD" if is_global else "VND")
    resolved_exit, resolved_ts = _resolve_exit_settings(target_inds, exit_mode)
    trade_setup = _build_trade_setup(
        df, target_inds, resolved_exit, len(fresh_list), is_global,
        signal_side=signal_side, atr_sl_mult=atr_sl_mult, atr_tp_mult=atr_tp_mult,
    )
    item: Dict[str, Any] = {
        "symbol": sym,
        "signal_side": signal_side,
        "htf_trend": htf_trend_label,
        "route": route,
        "currency": currency,
        "origin": origin,
        "close": round(last_close, _global_px_dec(last_close) if is_global else 0),
        "pct_1d": round(pct_1d, 2),
        "pct_5d": round(pct_5d, 2),
        "vol_ratio": round(vol_ratio, 2),
        "avg_vol20": int(round(avg_vol20)),
        "avg_val_bn": round(avg_val_bn, 1) if not is_global else None,
        "adx": round(adx_val, 1),
        "above_ma100": above_ma100,
        "below_ma100": below_ma100,
        "golden_cross": golden_cross,
        "death_cross": death_cross,
        "core5_gate_window": core5_win,
        "core5_recent_max": core5_recent_max,
        "matched_count": match_cnt,
        "total_indicators": total_cnt,
        "match_pct": round(match_ratio * 100.0, 0),
        "matched_indicators": matched,
        "fresh_indicators": fresh_list,
        "fresh_count": len(fresh_list),
        "trade_setup": trade_setup,
        "bt_return_pct": None,
        "bt_win_rate_pct": None,
        "bt_profit_factor": None,
        "bt_trades": None,
        "bt_max_dd_pct": None,
    }

    if run_bt and match_cnt >= 1:
        try:
            is_pb_or_hybrid = resolved_exit in ("pullback_rebound", "sma5_rebound") or core5_win > 0
            use_atr_sl = atr_sl_mult > 0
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
                adx_threshold=22.0 if "KELTNER_BO" in target_inds else 20.0,
                use_weis_wave="WEIS_WAVE" in target_inds,
                use_supertrend="SUPERTREND" in target_inds,
                use_squeeze="SQUEEZE_MOMENTUM" in target_inds,
                use_wavetrend="WAVETREND" in target_inds,
                use_ma100_filter=use_ma100_filter,
                use_golden_cross=use_golden_cross,
                use_vni_regime=use_vni_regime,
                core5_gate_window=core5_win,
                trade_direction=t_dir,
                htf_trend_filter=htf_trend_filter,
                atr_sl_mult=atr_sl_mult,
                atr_tp_mult=atr_tp_mult,
                funding_rate_8h=0.0001 if (route == "crypto" and t_dir in ("SHORT", "BOTH")) else 0.0,
                extra_indicators=[i for i in target_inds if i not in CORE_INDICATORS],
                combine_mode=bt_combine_mode,
                exit_mode=resolved_exit,
                stop_loss_pct=0.0 if use_atr_sl else (0.07 if (is_pb_or_hybrid or resolved_exit == "supertrend") else 0.06),
                take_profit_pct=0.0 if atr_tp_mult > 0 else (0.20 if is_pb_or_hybrid else 0.0),
                trailing_stop_pct=resolved_ts,
                sl_on_close=False if resolved_exit == "atr_only" else True,
            )
            bt = run_backtest(raw_df, cfg, vni_regime_map=vni_regime_map)
            m = bt["metrics"]
            item["bt_return_pct"] = m["total_return_pct"]
            item["bt_win_rate_pct"] = m["win_rate_pct"]
            item["bt_profit_factor"] = m["profit_factor"]
            item["bt_trades"] = m["total_trades"]
            item["bt_max_dd_pct"] = m["max_drawdown_pct"]
        except Exception:
            pass

    return item


def _lookback_days_for_interval(interval: str) -> int:
    s = str(interval or "1D").strip()
    if s.endswith("M"):
        return 3650
    low = s.lower()
    digits = "".join(ch for ch in s if ch.isdigit())
    mult = int(digits) if digits else 1
    if low.endswith("w"):
        return 1460 * min(mult, 2)
    if low.endswith("d"):
        return 560 if mult <= 1 else min(1825, 560 * mult)
    if low.endswith("h"):
        return 420 if mult >= 6 else 220
    if low.endswith("m"):
        if mult <= 3:
            return 7
        if mult <= 5:
            return 21
        return 55
    return 560


_BOT_V34_SCREENER_STRATEGIES = {
    "bot_gold_4h1d_keltner",
    "bot_crypto_1d_supertrend",
    "us_mega15_1d_rsi2",
    "vn_sniper_1d",
}


def _strip_exchange_prefix_for_bot(sym: str) -> str:
    s = str(sym or "").strip().upper()
    if ":" in s:
        s = s.split(":", 1)[1]
    if s.endswith(".P"):
        s = s[:-2]
    return s


def _build_bot_v34_trade_setup(sig: Dict[str, Any], is_global: bool) -> Dict[str, Any]:
    """Build exact V3.4 Bot Entry / Stop Loss / TP1 / TP2 chart overlay payload from _evaluate_symbol_live output."""
    side = str(sig.get("signal_side") or "LONG").upper()
    is_short = side == "SHORT"
    px = float(sig.get("live_price") or sig.get("eval_close") or 0.0)
    atr = float(sig.get("atr") or max(px * 0.02, 1e-6))
    hard_sl = float(sig.get("hard_stop") or sig.get("stop_loss") or 0.0)
    hard_tp = float(sig.get("take_profit") or 0.0)
    kind = str(sig.get("entry_kind") or "TR").upper()

    e_low = _round_px(px * 0.997, is_global)
    e_high = _round_px(px * 1.003, is_global)
    if e_low > e_high:
        e_low, e_high = e_high, e_low
    mid = (e_low + e_high) / 2.0

    if is_short:
        sl_raw = hard_sl if hard_sl > mid else (mid + 2.0 * atr)
        sl_r = _round_px(sl_raw, is_global)
        risk = max(sl_r - mid, mid * 0.005)
        tp1_raw = max(mid * 0.15, mid - (2.5 if kind == "TR" else 1.5) * risk)
        tp2_raw = hard_tp if (0 < hard_tp < mid) else max(mid * 0.10, mid - 4.0 * risk)
        if tp2_raw >= tp1_raw:
            tp2_raw = max(mid * 0.10, tp1_raw - 0.8 * risk)
        tp1_r = _round_px(tp1_raw, is_global)
        tp2_r = _round_px(tp2_raw, is_global)
        sl_pct = round((sl_r - mid) / mid * 100.0, 2) if mid > 0 else 3.0
        tp1_pct = round((mid - tp1_r) / mid * 100.0, 2) if mid > 0 else 5.0
        tp2_pct = round((mid - tp2_r) / mid * 100.0, 2) if mid > 0 else 8.0
        status = "SHORT_ZONE"
        status_label = f"Bot V3.4 SHORT ({kind})"
    else:
        sl_raw = hard_sl if (0 < hard_sl < mid) else max(mid * 0.5, mid - 2.0 * atr)
        sl_r = _round_px(sl_raw, is_global)
        risk = max(mid - sl_r, mid * 0.005)
        tp1_raw = hard_tp if hard_tp > mid else (mid + 1.5 * risk)
        tp2_raw = max(tp1_raw + 0.8 * risk, mid + 3.0 * risk)
        tp1_r = _round_px(tp1_raw, is_global)
        tp2_r = _round_px(tp2_raw, is_global)
        sl_pct = round((mid - sl_r) / mid * 100.0, 2) if mid > 0 else 3.0
        tp1_pct = round((tp1_r - mid) / mid * 100.0, 2) if mid > 0 else 5.0
        tp2_pct = round((tp2_r - mid) / mid * 100.0, 2) if mid > 0 else 10.0
        status = "BUY_ZONE"
        status_label = f"Bot V3.4 LONG ({kind})"

    rr_tp1 = round(tp1_pct / sl_pct, 2) if sl_pct > 0 else 1.5
    rr_tp2 = round(tp2_pct / sl_pct, 2) if sl_pct > 0 else 3.0
    return {
        "side": side,
        "status": status,
        "status_label": status_label,
        "style": "PULLBACK" if kind == "MR" else "TREND",
        "entry_low": e_low,
        "entry_high": e_high,
        "stop_loss": sl_r,
        "sl_pct": sl_pct,
        "tp1": tp1_r,
        "tp1_pct": tp1_pct,
        "tp2": tp2_r,
        "tp2_pct": tp2_pct,
        "rr_tp1": rr_tp1,
        "rr_tp2": rr_tp2,
        "note": str(sig.get("score_text") or "Tín hiệu trực tiếp từ Động cơ Bot Trade V3.4 Full-Stack Pro."),
    }


def _run_bot_v34_screener(
    bot_strategy_id: str,
    symbols: Optional[List[str]],
    u_key: str,
    target_inds: List[str],
    trade_direction: str,
    min_liquidity_bn: float,
    min_price_vnd: float,
    min_avg_vol: float,
    quality_only: bool,
    use_vni_regime: bool,
    sort_by: str,
) -> Dict[str, Any]:
    """
    Runs the EXACT deployed V3.4 Full-Stack Pro Bot Engine signal evaluator (`bot_engine._evaluate_symbol_live`)
    directly inside the Screener so signals match LIVE Auto-Bot 1:1 (including Anti-Chase, CHOP<58, BullMR/BearMR,
    DXY/TNX Shield, Crypto LongVol>=1x, Bear EMA20 Reject SHORT, StepSL, SHORT TP4R+MFE60%, US Wilder ADX>=22 & ATR<=5%).
    """
    import bot_engine  # Lazy import to avoid circular dependency at module load time

    strat = bot_engine.STRATEGY_CATALOG.get(bot_strategy_id)
    if not strat:
        return {}

    strat_tf = str(strat.get("timeframe") or "1D")
    strat_htf = str(strat.get("htf_timeframe") or "") or None
    mkt = str(strat.get("market") or "").upper()
    is_vn = mkt == "VN_STOCK"
    t_dir = str(trade_direction or strat.get("default_direction") or "BOTH").strip().upper()
    if is_vn:
        t_dir = "LONG"

    # Pre-warm global regime caches ONCE before parallel worker fan-out
    market_regime: Optional[Dict[str, Any]] = None
    bot_regime_parts: List[str] = []
    if is_vn:
        _, market_regime = get_vni_regime_data()
        if market_regime and market_regime.get("close") is not None:
            vni_ok = bool(market_regime.get("is_bullish", True))
            bot_regime_parts.append(
                f"VN-Index {'🟢 Thuận pha >MA50' if vni_ok else '🔴 Phòng thủ <MA50'} ({market_regime['close']})"
            )
            if use_vni_regime and not vni_ok:
                return {
                    "universe": u_key,
                    "universe_total": 0,
                    "scanned_count": 0,
                    "qualified_count": 0,
                    "requested_count": 0,
                    "pre_filtered_out": 0,
                    "matched_count": 0,
                    "quality_only": quality_only,
                    "use_ma100_filter": True,
                    "use_golden_cross": False,
                    "use_vni_regime": True,
                    "regime_blocked": True,
                    "market_regime": market_regime,
                    "core5_gate_window": 20,
                    "trade_direction": "LONG",
                    "htf_trend_filter": strat_htf,
                    "exit_mode": "pullback_rebound",
                    "min_win_rate_pct": 0.0,
                    "profitable_only": False,
                    "fresh_only": False,
                    "sort_by": str(sort_by or "score").strip().lower(),
                    "indicators": target_inds,
                    "interval": strat_tf,
                    "intervals": [strat_tf],
                    "bot_strategy_id": bot_strategy_id,
                    "bot_strategy_name": strat.get("name", bot_strategy_id),
                    "bot_regime_summary": " · ".join(bot_regime_parts),
                    "results": [],
                }
    elif mkt == "CRYPTO":
        btc_r = bot_engine._get_btc_regime_data()
        btc_bull = bool(btc_r.get("is_bull", True))
        btc_st = int(btc_r.get("st_dir", 0))
        btc_vol = float(btc_r.get("ann_vol_20", 0.50) or 0.50) * 100.0
        if btc_bull:
            bot_regime_parts.append(f"BTC 🟢 Bull >EMA50 (Vol {btc_vol:.0f}%) — Bật LONG Trend & Blue-Chip MR")
        elif btc_st == -1:
            bot_regime_parts.append(f"BTC 🔴 Bear <EMA50 & ST↓ (Vol {btc_vol:.0f}%) — Bật SHORT BearEMA20/ST↓")
        else:
            bot_regime_parts.append(f"BTC 🟡 Chuyển pha <EMA50 (Vol {btc_vol:.0f}%) — Đứng ngoài lọc nhiễu")
    elif mkt == "US_STOCK":
        spy_r = bot_engine._get_spy_regime_data()
        spy_bull = bool(spy_r.get("is_bull", False))
        spy_e50_up = bool(spy_r.get("ema50_up", True))
        spy_dc = bool(spy_r.get("is_death_cross", False))
        spy_vol = float(spy_r.get("ann_vol_20", 0.14) or 0.14) * 100.0
        if spy_bull and spy_e50_up:
            bot_regime_parts.append(f"SPY 🟢 Thuận pha >MA200 & EMA50↑ (Vol {spy_vol:.0f}%) — Mở LONG Top-104 Exness")
        elif spy_dc:
            bot_regime_parts.append(f"SPY 🔴 Death-Cross (Vol {spy_vol:.0f}%) — Khóa LONG, phòng thủ")
        else:
            bot_regime_parts.append(f"SPY 🟡 Chưa thuận pha (Vol {spy_vol:.0f}%) — Tạm ngưng mở LONG Mỹ")
    elif mkt == "GOLD":
        gm = bot_engine._get_gold_macro_regime_data()
        if gm.get("is_hawkish"):
            bot_regime_parts.append("Vĩ mô 🛡 DXY↑ + TNX↑ (Hawkish — Bot tự hạ Risk LONG còn 0.40×)")
        else:
            bot_regime_parts.append("Vĩ mô 🟢 DXY/TNX ổn định — Risk chuẩn 3.0% · x8 · Anti-Chase ≤2.5 ATR")

    raw_syms, universe_total, pre_filtered_out, used_dyn_vn = _resolve_universe_symbols(
        u_key, symbols or [], quality_only if is_vn else False, min_price_vnd if is_vn else 0.0
    )

    clean_syms: List[str] = []
    seen = set()
    for s in raw_syms:
        su = _strip_exchange_prefix_for_bot(s)
        if not su or su in seen or su in INDEX_SKIP:
            continue
        if mkt == "US_STOCK" and u_key == "US_EXNESS_104" and su in bot_engine._EXNESS_UNSUPPORTED_US_ETFS:
            continue
        seen.add(su)
        clean_syms.append(su)
    clean_syms = clean_syms[:160 if not is_vn else 220]

    # Fast price pre-filter for VN stocks
    if is_vn and not used_dyn_vn and quality_only and min_price_vnd > 0 and len(clean_syms) >= 20:
        try:
            live_q = fetch_live_quotes(clean_syms)
            kept: List[str] = []
            for s in clean_syms:
                q = live_q.get(s)
                if q and q.get("close") is not None:
                    px = float(q["close"])
                    px_vnd = px * 1000.0 if px < 500.0 else px
                    if px_vnd < min_price_vnd:
                        pre_filtered_out += 1
                        continue
                kept.append(s)
            clean_syms = kept
        except Exception:
            pass

    def _worker(sym: str):
        try:
            sig = bot_engine._evaluate_symbol_live(sym, bot_strategy_id, direction=t_dir)
            return sym, sig
        except Exception:
            return sym, None

    workers = 10 if mkt in ("US_STOCK", "GOLD") else 16
    scanned_ok = 0
    rows: List[Dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(_worker, s) for s in clean_syms]
        for fut in as_completed(futs):
            sym, sig = fut.result()
            if not sig:
                continue
            scanned_ok += 1
            side = sig.get("signal_side")
            if side not in ("LONG", "SHORT"):
                continue

            route, _ = classify_symbol(sym, _VN_KNOWN_TICKERS)
            is_global = route != "vn"
            currency = "USDT" if route == "crypto" else ("USD" if is_global else "VND")
            live_px = float(sig.get("live_price") or sig.get("eval_close") or 0.0)
            prev_c = float(sig.get("prev_close") or sig.get("eval_close") or live_px or 1.0)
            pct_1d = round(((live_px - prev_c) / prev_c * 100.0), 2) if prev_c > 0 else 0.0
            avg_vol20 = float(sig.get("avg_vol20") or 0.0)
            vol_ratio = float(sig.get("vol_ratio") or 1.0)
            avg_val_bn = float(sig.get("avg_val_bn") or 0.0)
            active_days_20 = int(sig.get("active_days_20") or 0)
            adx_v = float(sig.get("adx") or 0.0)
            if is_vn and quality_only:
                px_vnd = live_px * 1000.0 if live_px < 500.0 else live_px
                if min_price_vnd > 0 and px_vnd < min_price_vnd:
                    continue
                if min_liquidity_bn > 0 and avg_val_bn < min_liquidity_bn:
                    continue
                if min_avg_vol > 0 and avg_vol20 < min_avg_vol:
                    continue
                if active_days_20 < 19:
                    continue
            kind = str(sig.get("entry_kind") or "TR").upper()

            if bot_strategy_id == "bot_gold_4h1d_keltner":
                tags = (
                    ["V3.4", "5CB≥4/5", "CHOP<58", "Anti-Chase"]
                    if (side == "LONG" and kind == "TR")
                    else (["V3.4", "BullMR", "RSI2<15", "IBS≤0.3"] if side == "LONG" else ["V3.4", "BearMR", "RSI2>88", "IBS≥0.7"])
                )
            elif bot_strategy_id == "bot_crypto_1d_supertrend":
                tags = (
                    ["V3.4", "ST_RAW↑", "Vol≥1×", "StepSL"]
                    if (side == "LONG" and kind == "TR")
                    else (["V3.4", "BlueChip MR", "RSI2<12", "SL2.0×"] if side == "LONG" else ["V3.4", "BearEMA20↓", "StepSL", "TP4R+MFE60%"])
                )
            elif bot_strategy_id == "us_mega15_1d_rsi2":
                tags = ["BOT US", "ADX≥22", "ATR≤5%", "RSI2<20", "CRSI<18", ">High[-1]"]
            else:
                tags = ["BOT VN", "5CB≥3", "VNI>50", "OBV", "Z-Score"]

            htf_lbl = "UP" if sig.get("htf_bull") else ("DOWN" if sig.get("htf_bear") else None)
            ts = _build_bot_v34_trade_setup(sig, is_global)
            rows.append({
                "symbol": sym,
                "signal_side": side,
                "htf_trend": htf_lbl,
                "route": route,
                "currency": currency,
                "origin": str(sig.get("origin") or "bot_v34"),
                "close": round(live_px, _global_px_dec(live_px) if is_global else 0),
                "pct_1d": pct_1d,
                "pct_5d": 0.0,
                "vol_ratio": round(vol_ratio, 2),
                "avg_vol20": int(round(avg_vol20)),
                "avg_val_bn": round(avg_val_bn, 1) if not is_global else None,
                "adx": round(adx_v, 1),
                "above_ma100": side == "LONG",
                "below_ma100": side == "SHORT",
                "golden_cross": bot_strategy_id == "us_mega15_1d_rsi2" and side == "LONG",
                "death_cross": False,
                "core5_gate_window": 20 if bot_strategy_id == "vn_sniper_1d" else 0,
                "core5_recent_max": (4 if bot_strategy_id == "bot_gold_4h1d_keltner" else (3 if bot_strategy_id == "vn_sniper_1d" else None)),
                "matched_count": len(tags),
                "total_indicators": len(tags),
                "match_pct": 100.0,
                "matched_indicators": tags,
                "fresh_indicators": tags[:2],
                "fresh_count": 2,
                "trade_setup": ts,
                "bt_return_pct": float(strat.get("backtest_ann_pct") or 0.0),
                "bt_win_rate_pct": float(strat.get("backtest_win_rate") or 0.0),
                "bt_profit_factor": float(strat.get("backtest_pf") or 0.0),
                "bt_trades": None,
                "bt_max_dd_pct": float(strat.get("backtest_max_dd") or 0.0),
                "bot_engine_v34": True,
                "bot_entry_kind": kind,
                "bot_score": float(sig.get("signal_score") or 50.0),
                "bot_reason": str(sig.get("score_text") or ""),
            })

    s_key_bot = str(sort_by or "score").strip().lower()
    if s_key_bot == "pct_1d":
        rows.sort(key=lambda r: (r["pct_1d"], r.get("bot_score", 0.0)), reverse=True)
    elif s_key_bot in ("volume", "vol_ratio"):
        rows.sort(key=lambda r: (r["vol_ratio"], r["avg_vol20"], r.get("bot_score", 0.0)), reverse=True)
    else:
        rows.sort(key=lambda r: (r.get("bot_score", 0.0), r["pct_1d"], r["symbol"]), reverse=True)
    return {
        "universe": u_key,
        "universe_total": universe_total,
        "scanned_count": scanned_ok + pre_filtered_out,
        "qualified_count": scanned_ok,
        "requested_count": len(clean_syms) + pre_filtered_out,
        "pre_filtered_out": pre_filtered_out,
        "matched_count": len(rows),
        "quality_only": quality_only,
        "use_ma100_filter": bot_strategy_id == "vn_sniper_1d",
        "use_golden_cross": bot_strategy_id == "us_mega15_1d_rsi2",
        "use_vni_regime": bot_strategy_id == "vn_sniper_1d",
        "regime_blocked": False,
        "market_regime": market_regime,
        "core5_gate_window": 20 if bot_strategy_id == "vn_sniper_1d" else 0,
        "trade_direction": t_dir,
        "htf_trend_filter": strat_htf,
        "exit_mode": "bot_v34",
        "min_win_rate_pct": 0.0,
        "profitable_only": False,
        "fresh_only": False,
        "sort_by": str(sort_by or "score").strip().lower(),
        "indicators": target_inds,
        "interval": strat_tf,
        "intervals": [strat_tf],
        "bot_strategy_id": bot_strategy_id,
        "bot_strategy_name": strat.get("name", bot_strategy_id),
        "bot_regime_summary": " · ".join(bot_regime_parts),
        "results": rows[:80],
    }


def run_signal_screener(
    symbols: Optional[List[str]] = None,
    universe: str = "VN_ALL",
    indicators: Optional[List[str]] = None,
    interval: str = "1D",
    intervals: Optional[List[str]] = None,
    min_match_pct: float = 60.0,
    min_liquidity_bn: float = 15.0,
    min_price_vnd: float = 10000.0,
    min_avg_vol: float = 300000.0,
    quality_only: bool = True,
    include_backtest: bool = True,
    use_ma100_filter: bool = False,
    use_golden_cross: bool = False,
    use_vni_regime: bool = False,
    core5_gate_window: int = 0,
    trade_direction: str = "LONG",
    htf_trend_filter: Optional[str] = None,
    atr_sl_mult: float = 0.0,
    atr_tp_mult: float = 0.0,
    exit_mode: str = "auto",
    min_win_rate_pct: float = 0.0,
    profitable_only: bool = False,
    fresh_only: bool = False,
    sort_by: str = "score",
    bot_strategy_id: Optional[str] = None,
) -> Dict[str, Any]:
    raw_inds = [
        ("CM_MACD_MTF" if str(x).strip().upper() == "MACD" else str(x).strip().upper())
        for x in (indicators or ["OBV", "WR"])
        if str(x).strip().upper() not in NON_TRADABLE and str(x).strip()
    ]
    target_inds = list(dict.fromkeys(raw_inds))
    if not target_inds:
        target_inds = ["OBV", "WR"]

    # Direct 1:1 V3.4 Bot Engine scan when user selects one of the 4 live Bot Champions
    bot_id_clean = str(bot_strategy_id or "").strip()
    if bot_id_clean in _BOT_V34_SCREENER_STRATEGIES:
        u_key_bot = str(universe or "VN_ALL").strip().upper()
        return _run_bot_v34_screener(
            bot_strategy_id=bot_id_clean,
            symbols=symbols,
            u_key=u_key_bot,
            target_inds=target_inds,
            trade_direction=trade_direction,
            min_liquidity_bn=min_liquidity_bn,
            min_price_vnd=min_price_vnd,
            min_avg_vol=min_avg_vol,
            quality_only=quality_only,
            use_vni_regime=use_vni_regime,
            sort_by=sort_by,
        )

    # Normalize primary + optional multi-timeframe confirmation intervals (up to 3 total)
    clean_intervals: List[str] = []
    for iv in (intervals or [interval]):
        iv_s = str(iv or "").strip()
        if iv_s and iv_s not in clean_intervals:
            clean_intervals.append(iv_s)
    if not clean_intervals:
        clean_intervals = [str(interval or "1D").strip() or "1D"]
    clean_intervals = clean_intervals[:3]
    primary_interval = clean_intervals[0]
    confirm_intervals = clean_intervals[1:]

    resolved_exit, _ = _resolve_exit_settings(target_inds, exit_mode)
    u_key = str(universe or "VN_ALL").strip().upper()
    is_vn_universe = u_key not in _GLOBAL_UNIVERSE_KEYS
    vni_regime_map: Dict[str, bool] = {}
    market_regime: Optional[Dict[str, Any]] = None
    if is_vn_universe:
        vni_regime_map, market_regime = get_vni_regime_data()
        # Market Regime Gate: pause VN buy signals immediately when VN-Index < MA50
        if use_vni_regime and market_regime and not market_regime.get("is_bullish", True):
            return {
                "universe": u_key,
                "universe_total": 0,
                "scanned_count": 0,
                "qualified_count": 0,
                "requested_count": 0,
                "pre_filtered_out": 0,
                "matched_count": 0,
                "quality_only": quality_only,
                "use_ma100_filter": use_ma100_filter,
                "use_golden_cross": use_golden_cross,
                "use_vni_regime": use_vni_regime,
                "regime_blocked": True,
                "market_regime": market_regime,
                "core5_gate_window": int(core5_gate_window or 0),
                "exit_mode": resolved_exit,
                "min_win_rate_pct": min_win_rate_pct,
                "profitable_only": profitable_only,
                "fresh_only": fresh_only,
                "sort_by": str(sort_by or "score").strip().lower(),
                "indicators": target_inds,
                "interval": primary_interval,
                "intervals": clean_intervals,
                "results": [],
            }

    raw_syms, universe_total, dyn_pre_out, used_dyn_vn = _resolve_universe_symbols(
        u_key, symbols, quality_only, min_price_vnd
    )

    clean_syms: List[str] = []
    seen = set()
    for s in raw_syms:
        su = str(s).strip().upper()
        if su and su not in seen and su not in INDEX_SKIP:
            seen.add(su)
            clean_syms.append(su)
    clean_syms = clean_syms[:450]

    # Fast pre-filter via batch VPS live quotes (<0.4s) for static VN lists that weren't already pre-filtered by SSI iBoard
    pre_filtered_out = dyn_pre_out
    if (
        not used_dyn_vn
        and quality_only
        and min_price_vnd > 0
        and u_key not in _GLOBAL_UNIVERSE_KEYS
    ):
        vn_candidates = [s for s in clean_syms if classify_symbol(s, _VN_KNOWN_TICKERS)[0] == "vn"]
        if len(vn_candidates) >= 20:
            try:
                live_q = fetch_live_quotes(vn_candidates)
                kept: List[str] = []
                for s in clean_syms:
                    q = live_q.get(s)
                    if q and q.get("close") is not None:
                        px = float(q["close"])
                        px_vnd = px * 1000.0 if px < 500.0 else px
                        if px_vnd < min_price_vnd:
                            pre_filtered_out += 1
                            continue
                    kept.append(s)
                clean_syms = kept
            except Exception:
                pass

    lookback_days = _lookback_days_for_interval(primary_interval)
    start_dt = (datetime.now() - timedelta(days=lookback_days)).strftime("%Y-%m-%d")
    end_dt = datetime.now().strftime("%Y-%m-%d")

    def _fetch(sym: str):
        try:
            df, origin = fetch_ohlcv(sym, start_date=start_dt, end_date=end_dt, interval=primary_interval)
            if df is not None and len(df) >= 35 and "demo" not in str(origin).lower():
                return sym, df, origin
        except Exception:
            pass
        return sym, None, None

    # Use higher concurrency for fast VNDirect/Binance feeds, conservative concurrency for Yahoo Finance
    is_yahoo_heavy = u_key in (
        "US_STOCKS", "US_ALL", "US_EXNESS_104", "US_TECH", "US_BLUECHIP", "US_ETF",
        "FOREX", "FOREX_ALL", "FOREX_28", "FOREX_MAJORS", "FOREX_EXOTICS", "GOLD_METALS",
        "COMMODITIES", "COMMODITIES_ALL", "COMMODITIES_METALS_ENERGY", "COMMODITIES_AGRI",
    )
    fetch_workers = 12 if is_yahoo_heavy else 24

    fetched: Dict[str, tuple] = {}
    with ThreadPoolExecutor(max_workers=fetch_workers) as ex:
        futs = [ex.submit(_fetch, s) for s in clean_syms]
        for fut in as_completed(futs):
            sym, df, origin = fut.result()
            if df is not None:
                fetched[sym] = (df, origin)

    rows: List[Dict[str, Any]] = []
    qualified_count = 0
    for sym, (df, origin) in fetched.items():
        try:
            item = _eval_symbol(
                sym,
                df,
                origin,
                target_inds,
                min_liquidity_bn=min_liquidity_bn,
                min_price_vnd=min_price_vnd,
                min_avg_vol=min_avg_vol,
                quality_only=quality_only,
                run_bt=False,
                use_ma100_filter=use_ma100_filter,
                use_golden_cross=use_golden_cross,
                use_vni_regime=use_vni_regime,
                vni_regime_map=vni_regime_map,
                exit_mode=exit_mode,
                interval=primary_interval,
                core5_gate_window=core5_gate_window,
                trade_direction=trade_direction,
                htf_trend_filter=htf_trend_filter,
                atr_sl_mult=atr_sl_mult,
                atr_tp_mult=atr_tp_mult,
            )
            if item is not None:
                qualified_count += 1
                if item["match_pct"] >= min_match_pct:
                    if fresh_only and item["fresh_count"] == 0:
                        continue
                    rows.append(item)
        except Exception:
            pass

    rows.sort(
        key=lambda r: (r["matched_count"], r["fresh_count"], r["above_ma100"], r["vol_ratio"], r["adx"], r["pct_1d"]),
        reverse=True,
    )

    # Run backtest validation in parallel on top candidates (up to 40 if filtering/sorting by Win Rate)
    need_bt = include_backtest or min_win_rate_pct > 0 or profitable_only or sort_by in ("win_rate", "return")
    if need_bt and rows:
        bt_limit = 40 if (min_win_rate_pct > 0 or profitable_only or sort_by in ("win_rate", "return")) else 24
        top_slice = rows[:bt_limit]

        def _bt_worker(r_item: Dict[str, Any]):
            sym = r_item["symbol"]
            df, origin = fetched[sym]
            bt_cmode = "MAJORITY" if (len(target_inds) >= 4 and min_match_pct < 100.0) else "AND"
            updated = _eval_symbol(
                sym,
                df,
                origin,
                target_inds,
                min_liquidity_bn=0.0,
                min_price_vnd=0.0,
                min_avg_vol=0.0,
                quality_only=False,
                run_bt=True,
                use_ma100_filter=use_ma100_filter,
                use_golden_cross=use_golden_cross,
                use_vni_regime=use_vni_regime,
                vni_regime_map=vni_regime_map,
                exit_mode=exit_mode,
                interval=primary_interval,
                bt_combine_mode=bt_cmode,
                core5_gate_window=core5_gate_window,
                trade_direction=trade_direction,
                htf_trend_filter=htf_trend_filter,
                atr_sl_mult=atr_sl_mult,
                atr_tp_mult=atr_tp_mult,
            )
            return r_item, updated

        with ThreadPoolExecutor(max_workers=8) as ex:
            for r_item, updated in ex.map(_bt_worker, top_slice):
                if updated:
                    r_item["bt_return_pct"] = updated["bt_return_pct"]
                    r_item["bt_win_rate_pct"] = updated["bt_win_rate_pct"]
                    r_item["bt_profit_factor"] = updated["bt_profit_factor"]
                    r_item["bt_trades"] = updated["bt_trades"]
                    r_item["bt_max_dd_pct"] = updated["bt_max_dd_pct"]

        if min_win_rate_pct > 0:
            rows = [
                r for r in rows
                if r["bt_win_rate_pct"] is not None
                and (r["bt_trades"] or 0) >= 1
                and r["bt_win_rate_pct"] >= min_win_rate_pct
            ]
        if profitable_only:
            rows = [
                r for r in rows
                if r["bt_return_pct"] is not None and r["bt_return_pct"] > 0.0
            ]

    # Final ranking according to user's chosen sort_by
    s_key = str(sort_by or "score").strip().lower()
    if s_key == "win_rate":
        rows.sort(
            key=lambda r: (
                r["bt_win_rate_pct"] is not None and (r["bt_trades"] or 0) >= 1,
                r["bt_win_rate_pct"] if r["bt_win_rate_pct"] is not None else -1.0,
                r["bt_return_pct"] if r["bt_return_pct"] is not None else -999.0,
                r["matched_count"],
            ),
            reverse=True,
        )
    elif s_key == "return":
        rows.sort(
            key=lambda r: (
                r["bt_return_pct"] is not None,
                r["bt_return_pct"] if r["bt_return_pct"] is not None else -999.0,
                r["bt_win_rate_pct"] if r["bt_win_rate_pct"] is not None else -1.0,
            ),
            reverse=True,
        )
    elif s_key == "fresh":
        rows.sort(
            key=lambda r: (
                r["fresh_count"],
                r["matched_count"],
                r["bt_win_rate_pct"] if r["bt_win_rate_pct"] is not None else -1.0,
                r["vol_ratio"],
            ),
            reverse=True,
        )
    elif s_key == "volume":
        rows.sort(
            key=lambda r: (r["vol_ratio"], r["matched_count"], r["pct_1d"]),
            reverse=True,
        )
    else:
        rows.sort(
            key=lambda r: (
                r["matched_count"],
                r["fresh_count"],
                (r["bt_win_rate_pct"] or 0.0) >= 60.0,
                r["bt_win_rate_pct"] if r["bt_win_rate_pct"] is not None else -1.0,
                r["vol_ratio"],
            ),
            reverse=True,
        )

    # Optional Multi-Timeframe Confirmation across secondary intervals
    if confirm_intervals and rows:
        top_mtf = rows[:80]
        extra_needed = [i for i in target_inds if i not in CORE_INDICATORS]

        def _check_mtf(r_item: Dict[str, Any]):
            sym = r_item["symbol"]
            mtf_list = [{"interval": primary_interval, "matched": True, "match_pct": r_item["match_pct"]}]
            mtf_hits = 1
            for civ in confirm_intervals:
                c_ok = False
                c_pct = 0.0
                try:
                    c_days = _lookback_days_for_interval(civ)
                    c_start = (datetime.now() - timedelta(days=c_days)).strftime("%Y-%m-%d")
                    cdf, corig = fetch_ohlcv(sym, start_date=c_start, end_date=end_dt, interval=civ)
                    if cdf is not None and len(cdf) >= 35 and "demo" not in str(corig).lower():
                        cdf_ind = attach_all_indicators(cdf.copy())
                        cmap = compute_extra_indicator_signals(cdf_ind, extra_needed) if extra_needed else {}
                        is_short_mtf = str(r_item.get("signal_side") or "LONG").upper() == "SHORT"
                        cnt = 0
                        for ind in target_inds:
                            if ind in CORE_INDICATORS:
                                ser = _core_bear_series(cdf_ind, ind) if is_short_mtf else _core_bull_series(cdf_ind, ind)
                                arr = ser.fillna(False).to_numpy(dtype=bool)
                                if bool(arr[-1]):
                                    cnt += 1
                            elif ind in cmap:
                                b_arr, s_arr = cmap[ind]
                                arr = s_arr if is_short_mtf else b_arr
                                if bool(arr[-1]):
                                    cnt += 1
                        c_pct = round((cnt / len(target_inds)) * 100.0, 0) if target_inds else 0.0
                        c_ok = c_pct >= min_match_pct
                        cc = cdf_ind["close"].astype(float)
                        if use_ma100_filter and c_ok:
                            cma = cc.rolling(100, min_periods=50).mean().iloc[-1]
                            if np.isnan(cma):
                                c_ok = False
                            elif (not is_short_mtf) and float(cc.iloc[-1]) <= float(cma):
                                c_ok = False
                            elif is_short_mtf and float(cc.iloc[-1]) >= float(cma):
                                c_ok = False
                        if use_golden_cross and c_ok:
                            cma50 = cc.rolling(50, min_periods=35).mean().iloc[-1]
                            cma200 = cc.rolling(200, min_periods=120).mean().iloc[-1]
                            if np.isnan(cma50) or np.isnan(cma200):
                                c_ok = False
                            elif (not is_short_mtf) and not (float(cc.iloc[-1]) > float(cma200) and float(cma50) > float(cma200)):
                                c_ok = False
                            elif is_short_mtf and not (float(cc.iloc[-1]) < float(cma200) and float(cma50) < float(cma200)):
                                c_ok = False
                except Exception:
                    pass
                if c_ok:
                    mtf_hits += 1
                mtf_list.append({"interval": civ, "matched": c_ok, "match_pct": c_pct})
            r_item["mtf_status"] = mtf_list
            r_item["mtf_matched_count"] = mtf_hits
            r_item["mtf_total"] = len(clean_intervals)

        with ThreadPoolExecutor(max_workers=10) as ex:
            list(ex.map(_check_mtf, top_mtf))

        # Prioritize symbols confirmed across multiple timeframes
        rows.sort(
            key=lambda r: (
                r.get("mtf_matched_count", 1),
                r["matched_count"],
                r["fresh_count"],
                r["bt_win_rate_pct"] if r["bt_win_rate_pct"] is not None else -1.0,
            ),
            reverse=True,
        )

    return {
        "universe": u_key,
        "universe_total": universe_total,
        "scanned_count": len(fetched) + pre_filtered_out,
        "qualified_count": qualified_count,
        "requested_count": len(clean_syms) + pre_filtered_out,
        "pre_filtered_out": pre_filtered_out,
        "matched_count": len(rows),
        "quality_only": quality_only,
        "use_ma100_filter": use_ma100_filter,
        "use_golden_cross": use_golden_cross,
        "use_vni_regime": use_vni_regime,
        "regime_blocked": False,
        "market_regime": market_regime,
        "core5_gate_window": int(core5_gate_window or 0),
        "trade_direction": str(trade_direction or "LONG").upper(),
        "htf_trend_filter": htf_trend_filter,
        "exit_mode": resolved_exit,
        "min_win_rate_pct": min_win_rate_pct,
        "profitable_only": profitable_only,
        "fresh_only": fresh_only,
        "sort_by": s_key,
        "indicators": target_inds,
        "interval": primary_interval,
        "intervals": clean_intervals,
        "results": rows[:80],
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

    vni_map, _ = get_vni_regime_data() if not is_global else ({}, None)
    # Pre-fetch warmed-up padded HTF DataFrames once per unique htf_trend_filter so short backtests don't lose HTF gate
    htf_cache: Dict[str, Optional[pd.DataFrame]] = {}
    for strat in RANK_STRATEGIES:
        h_tf = strat["cfg"].get("htf_trend_filter")
        if h_tf and h_tf not in htf_cache:
            try:
                pad_d = 420 if str(h_tf).upper().endswith("W") else 140
                sd_dt = datetime.strptime(str(start_date)[:10], "%Y-%m-%d") - timedelta(days=pad_d)
                hdf_i, _ = fetch_ohlcv(symbol=sym, start_date=sd_dt.strftime("%Y-%m-%d"), end_date=end_date, interval=str(h_tf))
                htf_cache[h_tf] = hdf_i
            except Exception:
                htf_cache[h_tf] = None

    rankings: List[Dict[str, Any]] = []
    for strat in RANK_STRATEGIES:
        try:
            strat_cfg = dict(strat["cfg"])
            if not is_global:
                # VN spot stocks do not support 8x CFD leverage or short selling
                strat_cfg["leverage"] = 1.0
                strat_cfg["trade_direction"] = "LONG"
                strat_cfg["funding_rate_8h"] = 0.0
            ts_pct = strat_cfg.pop("trailing_stop_pct", 0.08)
            c_mode = strat_cfg.pop("combine_mode", "AND")
            sl_pct = strat_cfg.pop("stop_loss_pct", 0.07)
            tp_pct = strat_cfg.pop("take_profit_pct", 0.0)
            sl_close = strat_cfg.pop("sl_on_close", True)
            cfg = BacktestConfig(
                initial_capital=cap,
                lot_size=0 if is_global else 100,
                buy_fee_rate=0.0010 if is_global else 0.0015,
                sell_fee_rate=0.0010 if is_global else 0.0015,
                sell_tax_rate=0.0 if is_global else 0.0010,
                enforce_t_plus_2=not is_global,
                is_global=is_global,
                currency=currency,
                combine_mode=c_mode,
                stop_loss_pct=sl_pct,
                take_profit_pct=tp_pct,
                trailing_stop_pct=ts_pct,
                sl_on_close=sl_close,
                **strat_cfg,
            )
            htf_df_use = htf_cache.get(cfg.htf_trend_filter) if cfg.htf_trend_filter else None
            res = run_backtest(df, cfg, vni_regime_map=vni_map if cfg.use_vni_regime else None, htf_df=htf_df_use)
            m = res["metrics"]
            rankings.append({
                "id": strat["id"],
                "name": strat["name"],
                "indicators": strat["indicators"],
                "use_ma100_filter": bool(strat.get("use_ma100_filter", False)),
                "use_golden_cross": bool(strat.get("use_golden_cross", strat_cfg.get("use_golden_cross", False))),
                "use_vni_regime": bool(strat.get("use_vni_regime", strat_cfg.get("use_vni_regime", False))),
                "core5_gate_window": int(strat.get("core5_gate_window", strat_cfg.get("core5_gate_window", 0)) or 0),
                "trade_direction": str(cfg.trade_direction),
                "htf_trend_filter": strat.get("htf_trend_filter", strat_cfg.get("htf_trend_filter", None)),
                "atr_sl_mult": float(strat_cfg.get("atr_sl_mult", 0.0) or 0.0),
                "atr_tp_mult": float(strat_cfg.get("atr_tp_mult", 0.0) or 0.0),
                "leverage": float(cfg.leverage),
                "combine_mode": c_mode,
                "exit_mode": strat["cfg"].get("exit_mode", "macd_or_di"),
                "stop_loss_pct": round(sl_pct * 100.0, 2),
                "take_profit_pct": round(tp_pct * 100.0, 2),
                "trailing_stop_pct": round(ts_pct * 100.0, 2),
                "sl_on_close": bool(sl_close),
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
