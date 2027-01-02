"""
2-Way Auto-Trading Signal Scanner & Risk-Sized Execution Engine (V3.5/V3.6 Audited).

Active Core Strategies (see STRATEGY_CATALOG for authoritative params):
1. bot_gold_4h1d_keltner (TOP 1): XAUUSD, XAGUSD | 4h + 1D + 1W | 5CB>=4 + CHOP<58 + BullMR/BearMR
   | Hawkish DXY+TNX 0.40x + Carver ATR50x0.85 | Risk 3.0% | Lev x8 | PYR +1.0x@2R | Trail 5xATR@+4R.
2. bot_crypto_1d_supertrend (TOP 2): Dynamic Top-50 | 1D + 1W(EMA140) | ST_RAW + Vol>=1x + KER>=0.25
   | Bear ST/EMA20-Reject SHORT (SL 2.0x, TP 4.0R, MFE 60%@2.5R, Trail 3.5x)
   | BTC VolTarget 0.55 + Beta60 + YZ20(1.25) + HouseMoney + 3D Funding +/-0.03% | Risk 3.0% | Lev x2 (Alt x1.5).
3. us_mega15_1d_rsi2 (TOP 3): US_ALL + Movers (Exness drops 15 ETFs) | 1D | RSI2<20 & CRSI<18 & CMF>0
   | Wilder ADX>=22 & ATR<=5% | Exit PREV_HIGH / 16d | SPY VolT 0.16 + YZ20(1.40) Blend + Prado +/-30% + Breadth.
4. vn_sniper_1d (TOP 4, V3.6): VN100/VN30 | 1D Long-Only | VNI>MA50 + 5CB(20p)>=3 + OBV + Z<=-1.5
   | Close SL -7%, BE +5%->+0.5%, Chandelier 2.0xATR uncapped + vn_holdings Exit Assistant.
5. bot_crypto_4h1d_2way (Experimental) & bot_gold_1h_supertrend_tsi (Deprecated).
"""

from __future__ import annotations

import html
import json
import math
import os
import re
import threading
import time
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from backtester import _build_htf_trend_masks
import bot_binance
import bot_mt5_bridge
from bot_storage import (
    append_audit_log,
    cancel_pending_mt5_commands_for_position,
    cancel_rejected_mt5_open_position,
    db_conn,
    enqueue_mt5_command,
    get_account,
    get_runtime_setting,
    get_slippage_summary,
    init_bot_db,
    list_accounts,
    list_equity_snapshots,
    list_vn_holdings,
    load_mt5_bars,
    record_equity_snapshot,
    record_signal,
    release_bar_lock_for_retry,
    rollback_rejected_mt5_partial_close,
    rollback_rejected_mt5_pyramid,
    run_vault_atomic,
    set_runtime_setting,
    update_vn_holding,
    vault_batch,
    VaultOccConflictError,
)
from bot_telegram import (
    defer_telegram_notifications,
    fetch_telegram_updates,
    notify_daily_digest,
    notify_security_event,
    notify_signal,
    notify_trade_execution,
    send_telegram_raw,
)
from data_provider import fetch_ohlcv, fetch_vn_exchange_universe
from global_market import fetch_yahoo_ohlcv
from indicators import attach_all_indicators, compute_extra_indicator_signals
from screener import SCREENER_PRESET_UNIVERSES, get_vni_regime_data

STRATEGY_CATALOG: Dict[str, Dict[str, Any]] = {
    "bot_gold_4h1d_keltner": {
        "id": "bot_gold_4h1d_keltner",
        "rank": 1,
        "name": "🏆 TOP 1 · Vàng & Bạc (DUAL88 + BullMR + DXY/TNX 0.40× + Carver VolFloor · x8 · R3%)",
        "market": "GOLD",
        "timeframe": "4h",
        "htf_timeframe": "1D",
        "bar_ms": 4 * 3600 * 1000,
        "default_leverage": 8.0,
        "recommended_max_leverage": 8.0,
        "hard_max_leverage": 8.0,
        "default_risk_pct": 3.0,
        "hawkish_long_risk_mult": 0.40,
        "carver_vol_floor_mult": 0.85,
        "slot_notional_mult": 1.5,
        "max_tr_ext_e20_atr": 2.5,
        "default_slots": 2,
        "default_same_dir": 2,
        "default_cooldown": 2,
        "default_spike_guard": 0.0,
        "default_direction": "BOTH",
        "partial_tp_r": 0.0,
        "partial_frac": 0.0,
        "partial_tp2_r": 0.0,
        "partial_tp2_frac": 0.0,
        "be_lock_r": 1.5,
        "be_plus_r": 0.15,
        "pyr_r": 2.0,
        "pyr_frac": 1.0,
        "pyr_sl_lock_r": 0.25,
        "bull_mr_rsi_th": 15.0,
        "bull_mr_crsi_th": 22.0,
        "bull_mr_ibs_max": 0.30,
        "mr_long_max_days": 3.0,
        "mr_short_rsi_th": 88.0,
        "short_ibs_min": 0.70,
        "mr_short_max_days": 3.0,
        "trail_atr_mult": 5.0,
        "trail_after_r": 4.0,
        "trail_after_partial_only": False,
        "short_partial_tp_r": 0.0,
        "short_partial_frac": 0.0,
        "short_partial_tp2_r": 0.0,
        "short_partial_tp2_frac": 0.0,
        "short_trail_atr_mult": 0.0,
        "short_trail_after_partial_only": False,
        "universe": ["XAUUSD", "XAGUSD"],
        "fee_maker": 0.0003,
        "fee_taker": 0.0005,
        "default_funding_8h": 0.00005,
        "backtest_win_rate": 69.7,
        "backtest_pf": 3.74,
        "backtest_ann_pct": 178.0,
        "backtest_max_dd": -25.2,
        "summary": "TOP 1 Vàng & Bạc (R3.0% · x8 · 0 Thanh lý · 5CB≥4/5 + CHOP<58 + Anti-Chase≤2.5ATR + BE/PYR1× + Trail 5×@4R + BullMR + BearMR + 🛡 Khiên DXY/TNX 0.40× + Rob Carver ATR50 Floor): PAXG LIVE $1,250 vọt +24.9%→+33.2%/năm ($10k +44.5%/năm, DD giảm -26.3%→-25.2%, Calmar 1.77), 2-Slot GC+SI đạt +178%/năm!",
    },
    "bot_gold_1h_supertrend_tsi": {
        "id": "bot_gold_1h_supertrend_tsi",
        "rank": 99,
        "deprecated": True,
        "name": "⛔ Ngừng khuyến nghị · Vàng & Bạc 1h (5Y lỗ vì phí/nhiễu)",
        "market": "GOLD",
        "timeframe": "1h",
        "htf_timeframe": "1D",
        "bar_ms": 3600 * 1000,
        "default_leverage": 6.0,
        "recommended_max_leverage": 6.0,
        "hard_max_leverage": 6.0,
        "default_risk_pct": 2.0,
        "default_slots": 2,
        "default_same_dir": 2,
        "default_cooldown": 2,
        "default_spike_guard": 2.8,
        "default_direction": "BOTH",
        "partial_tp_r": 1.5,
        "trail_atr_mult": 2.6,
        "trail_after_partial_only": True,
        "universe": ["XAUUSD", "XAGUSD"],
        "fee_maker": 0.0002,
        "fee_taker": 0.0003,
        "default_funding_8h": 0.00005,
        "backtest_win_rate": 44.2,
        "backtest_pf": 0.78,
        "backtest_ann_pct": -19.3,
        "backtest_max_dd": -72.7,
        "summary": "Đã gỡ khỏi tạo mới & Bộ lọc (giữ tương thích ngược DB cũ): PAXG 5Y lỗ $8,218 Raw / $3,421 Swap (-19.3%/năm, MC50 95.4%). Chỉ nên dùng TOP 1 (4h DUAL88+PYR1.0)!",
    },
    "bot_crypto_1d_supertrend": {
        "id": "bot_crypto_1d_supertrend",
        "rank": 2,
        "name": "🥈 TOP 2 · Crypto Top-50 (2 Chiều · Beta60 + Yang-Zhang + HouseMoney · S3% · StepSL · TP4R)",
        "market": "CRYPTO",
        "timeframe": "1D",
        "htf_timeframe": "1W",
        "bar_ms": 24 * 3600 * 1000,
        "default_leverage": 2.0,
        "recommended_max_leverage": 2.0,
        "hard_max_leverage": 3.0,
        "default_risk_pct": 3.0,
        "short_risk_pct": 3.0,
        "short_risk_delta_pct": 0.0,
        "use_btc_beta_norm": True,
        "use_yz_vol_floor": True,
        "use_locked_profit_equity": True,
        "slot_notional_mult": 1.5,
        "long_sl_atr_mult": 2.5,
        "mr_long_sl_atr_mult": 2.0,
        "short_sl_atr_mult": 2.0,
        "step_sl_trigger_r": 1.0,
        "step_sl_loss_r": 0.40,
        "short_step_sl_trigger_r": 1.0,
        "short_step_sl_loss_r": 0.40,
        "long_tr_min_vol_ratio": 1.0,
        "short_hard_tp_r": 4.0,
        "short_mfe_lock_min_r": 2.5,
        "short_mfe_lock_keep": 0.60,
        "default_slots": 5,
        "default_same_dir": 5,
        "default_cooldown": 2,
        "default_spike_guard": 0.0,
        "default_direction": "BOTH",
        "partial_tp_r": 0.0,
        "partial_frac": 0.0,
        "partial_tp2_r": 0.0,
        "partial_tp2_frac": 0.0,
        "be_lock_r": 1.5,
        "short_be_lock_r": 1.5,
        "be_plus_r": 0.12,
        "pyr_r": 1.8,
        "pyr_frac": 0.5,
        "pyr_sl_lock_r": 0.25,
        "short_pyr_r": 1.8,
        "short_pyr_frac": 0.5,
        "short_pyr_sl_lock_r": 0.25,
        "max_same_side_open_risk_pct": 10.0,
        "scale_open_risk_with_risk": True,
        "max_long_ext_atr": 3.5,
        "btc_vol_target": 0.55,
        "default_max_funding_rate_8h": 0.0003,
        "funding_rolling_periods": 9,
        "mr_long_rsi_th": 12.0,
        "mr_long_max_days": 10.0,
        "max_mr_slots": 2,
        "max_short_slots": 3,
        "trail_atr_mult": 4.0,
        "trail_after_partial_only": False,
        "short_partial_tp_r": 0.0,
        "short_partial_frac": 0.0,
        "short_trail_atr_mult": 3.5,
        "short_trail_after_partial_only": False,
        "universe": SCREENER_PRESET_UNIVERSES["CRYPTO_TOP15"],
        "dynamic_top30": True,
        "max_new_per_cycle": 2,
        "fee_maker": 0.0004,
        "fee_taker": 0.0006,
        "default_funding_8h": 0.0001,
        "backtest_win_rate": 62.6,
        "backtest_pf": 4.29,
        "backtest_ann_pct": 142.3,
        "backtest_max_dd": -43.7,
        "summary": "TOP 2 Crypto 2 Chiều (Giữ x2/x1.5 = 0 Thanh lý · Cân bằng SHORT=LONG 3.0% · 60D Beta-Norm vs BTC [0.70×..1.25×] · Yang-Zhang Vol Floor · Van Tharp House-Money Equity · StepSL +1R→-0.4R · Short TP4R+MFE60%): 6Y LIVE $1,520 tăng vọt +129.5%→+142.3%/năm, Calmar 3.08→3.26, Sharpe 1.91→1.96, Worst 1-lệnh giảm -3.4%→-3.3%!",
    },
    "us_mega15_1d_rsi2": {
        "id": "us_mega15_1d_rsi2",
        "rank": 3,
        "name": "🥉 TOP 3 · Cổ phiếu Mỹ Top-120 (Slot2× + Prado Meta + Breadth + YZ Blend + Thoát >High[-1] · x2 · R3%)",
        "market": "US_STOCK",
        "timeframe": "1D",
        "htf_timeframe": "",
        "bar_ms": 24 * 3600 * 1000,
        "default_leverage": 2.0,
        "recommended_max_leverage": 3.0,
        "hard_max_leverage": 3.0,
        "default_risk_pct": 3.0,
        "short_risk_pct": 1.8,
        "slot_notional_mult": 2.0,
        "prado_meta_amp": 0.30,
        "use_us_breadth_scale": True,
        "use_yz_vol_blend": True,
        "long_min_wilder_adx": 22.0,
        "long_max_atr_pct": 0.05,
        "long_exit_mode": "PREV_HIGH",
        "default_slots": 5,
        "default_same_dir": 5,
        "max_short_slots": 2,
        "default_cooldown": 1,
        "default_spike_guard": 0.0,
        "gap_up_cap_pct": 0.01,
        "gap_down_cap_pct": 0.05,
        "short_gap_down_cap_pct": 0.02,
        "short_gap_up_cap_pct": 0.04,
        "default_direction": "LONG",
        "partial_tp_r": 0.0,
        "be_lock_r": 0.0,
        "short_be_lock_r": 1.5,
        "be_plus_r": 0.15,
        "mr_long_max_days": 16.0,
        "spy_vol_target": 0.16,
        "trail_atr_mult": 0.0,
        "short_trail_atr_mult": 3.0,
        "trail_after_partial_only": False,
        "short_trail_after_partial_only": False,
        "universe": list(SCREENER_PRESET_UNIVERSES["US_ALL"]),
        "dynamic_us": True,
        "max_new_per_cycle": 5,
        "fee_maker": 0.0004,
        "fee_taker": 0.0004,
        "default_funding_8h": 0.00006,
        "backtest_win_rate": 68.3,
        "backtest_pf": 2.43,
        "backtest_ann_pct": 49.5,
        "backtest_max_dd": -19.5,
        "summary": "TOP 3 Cổ phiếu Mỹ 104+ mã Exness thật (KHÔNG tăng đòn bẩy, giữ x2 · R3.0% · Mở trần Blue-chip SlotCap 2.0× + López de Prado Meta-Bet-Sizing ±30% + Market Breadth >65% EMA50 + Yang-Zhang 50/50 Gap-Vol Blend + Thoát >High[-1]): $10k vọt +43.4%→+49.5%/năm, DD giảm -19.6%→-19.5%, Calmar 2.21→2.54, Sharpe 1.76→1.81 (LIVE $771 +37.6%→+47.1%/năm, PF 2.48, DD -19.2%)!",
    },
    "vn_sniper_1d": {
        "id": "vn_sniper_1d",
        "rank": 4,
        "name": "🏅 TOP 4 (PF 3.68) · Cổ phiếu VN Bắn Tỉa (BE@+5% + Chandelier 2.0×ATR)",
        "market": "VN_STOCK",
        "timeframe": "1D",
        "htf_timeframe": "",
        "bar_ms": 24 * 3600 * 1000,
        "default_leverage": 1.0,
        "recommended_max_leverage": 1.0,
        "hard_max_leverage": 1.0,
        "default_risk_pct": 2.0,
        "default_slots": 5,
        "default_same_dir": 5,
        "default_cooldown": 2,
        "default_spike_guard": 3.0,
        "default_direction": "LONG",
        "partial_tp_r": 0.0,
        "trail_atr_mult": 2.0,
        "trail_after_partial_only": False,
        "vn_close_sl_pct": 7.0,
        "vn_be_trigger_pct": 5.0,
        "vn_be_lock_pct": 0.5,
        "universe": list(SCREENER_PRESET_UNIVERSES["VN30"]),
        "dynamic_vn": True,
        "fee_maker": 0.0015,
        "fee_taker": 0.0025,
        "default_funding_8h": 0.0,
        "backtest_win_rate": 48.0,
        "backtest_pf": 3.68,
        "backtest_ann_pct": 13.1,
        "backtest_max_dd": -11.0,
        "summary": "TOP 4 Cổ phiếu VN (49 mã 6Y · Tiền mặt 0% Margin · T+2.5): Vào VNI>MA50 + 5CB(20p)≥3 + MA100 + OBV + Z≤-1.5 · Thoát Hòa vốn @+5% (+0.5%) + Chandelier Trail 2.0×ATR (bỏ trần TP +20%, SL đóng cửa -7%) → +13.1%/năm, PF 3.68 (IS 3.68 / OOS 3.67), DD -11.0%, tương quan ~0 với Vàng/Crypto/Mỹ!",
    },
    "bot_crypto_4h1d_2way": {
        "id": "bot_crypto_4h1d_2way",
        "rank": 5,
        "name": "⚠️ Thử nghiệm · Crypto 4h+1D Mean-Rev (Biên mỏng)",
        "market": "CRYPTO",
        "timeframe": "4h",
        "htf_timeframe": "1D",
        "bar_ms": 4 * 3600 * 1000,
        "default_leverage": 2.0,
        "recommended_max_leverage": 2.0,
        "hard_max_leverage": 3.0,
        "default_risk_pct": 1.5,
        "default_slots": 5,
        "default_same_dir": 3,
        "default_cooldown": 3,
        "default_spike_guard": 2.8,
        "default_direction": "BOTH",
        "partial_tp_r": 0.0,
        "trail_atr_mult": 0.0,
        "trail_after_partial_only": False,
        "universe": SCREENER_PRESET_UNIVERSES["CRYPTO_TOP15"],
        "fee_maker": 0.0004,
        "fee_taker": 0.0006,
        "default_funding_8h": 0.0001,
        "backtest_win_rate": 46.0,
        "backtest_pf": 1.08,
        "backtest_ann_pct": 6.5,
        "backtest_max_dd": -26.0,
        "summary": "Chỉ dùng tham khảo/Paper — 4h Crypto chịu trượt giá & Funding cao hơn nhiều so với TOP 1 & TOP 2",
    },
}


_REGIME_LOCK = threading.RLock()
_BTC_FETCH_LOCK = threading.Lock()
_SPY_FETCH_LOCK = threading.Lock()
_GOLD_MACRO_FETCH_LOCK = threading.Lock()
_PILLAR_VOL_FETCH_LOCK = threading.Lock()

_SPY_REGIME_CACHE: Dict[str, Any] = {"ts": 0.0, "is_bull": True, "ema50_up": True, "ann_vol_20": 0.14, "is_death_cross": False}
_BTC_REGIME_CACHE: Dict[str, Any] = {"ts": 0.0, "is_bull": True, "ret20": 0.0, "st_dir": 1, "ann_vol_20": 0.50, "ann_vol_10": 0.50, "daily_log_rets": {}}
_GOLD_MACRO_CACHE: Dict[str, Any] = {"ts": 0.0, "is_hawkish": False, "dxy_bull": False, "tnx_bull": False, "ok": False}
_PILLAR_VOL_CACHE: Dict[str, Any] = {
    "ts": 0.0,
    "vols": {"gold": 0.18, "crypto": 0.55, "us": 0.16},
    "downside_vols": {"gold": 0.12, "crypto": 0.36, "us": 0.11},
    "live": False,
}
_CRYPTO_TOP30_CACHE: Dict[str, Any] = {"ts": 0.0, "symbols": []}
_US_DYNAMIC_CACHE: Dict[str, Any] = {"ts": 0.0, "symbols": []}
_VN_DYNAMIC_CACHE: Dict[str, Any] = {"ts": 0.0, "symbols": []}
_YAHOO_CRUMB_CACHE: Dict[str, Any] = {"ts": 0.0, "opener": None, "crumb": ""}
_US_EARNINGS_CACHE: Dict[str, Tuple[float, List[str]]] = {}
_MAX_EARNINGS_CACHE_ENTRIES = 512


def _get_yahoo_crumb_opener() -> Tuple[Any, str]:
    """Fetches & caches Yahoo Finance cookie+crumb session (6h) for earnings calendar lookups."""
    import http.cookiejar
    with _REGIME_LOCK:
        now_ts = time.time()
        if _YAHOO_CRUMB_CACHE["opener"] and _YAHOO_CRUMB_CACHE["crumb"] and (now_ts - float(_YAHOO_CRUMB_CACHE["ts"])) < 6 * 3600.0:
            return _YAHOO_CRUMB_CACHE["opener"], str(_YAHOO_CRUMB_CACHE["crumb"])
        try:
            cj = http.cookiejar.CookieJar()
            op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
            op.addheaders = [("User-Agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0.0.0 Safari/537.36")]
            try:
                op.open("https://fc.yahoo.com", timeout=5).read()
            except Exception:
                pass
            crumb = op.open("https://query1.finance.yahoo.com/v1/test/getcrumb", timeout=5).read().decode("utf-8", "ignore").strip()
            if crumb and len(crumb) >= 4:
                _YAHOO_CRUMB_CACHE["ts"] = now_ts
                _YAHOO_CRUMB_CACHE["opener"] = op
                _YAHOO_CRUMB_CACHE["crumb"] = crumb
                return op, crumb
        except Exception:
            pass
        return None, ""


def _check_us_earnings_blackout(symbol: str, days_before: int = 3, days_after: int = 1) -> Tuple[bool, str]:
    """
    Protects US Stock RSI(2)<10 trades from overnight Earnings Gaps (±10% to ±25%).
    Queries Yahoo quoteSummary calendarEvents lazily (ONLY when an entry signal fires) & caches 24h!
    Fail-open on API hiccup so a Yahoo auth change never freezes all US trading.
    """
    sym = str(symbol or "").upper().strip()
    if not sym:
        return False, ""
    now_ts = time.time()
    with _REGIME_LOCK:
        cached = _US_EARNINGS_CACHE.get(sym)
    earn_dates: List[str] = []
    if cached and (now_ts - cached[0]) < 24 * 3600.0:
        earn_dates = cached[1]
    else:
        try:
            import urllib.parse as _up
            op, crumb = _get_yahoo_crumb_opener()
            if not op or not crumb:
                return False, ""
            url = f"https://query1.finance.yahoo.com/v10/finance/quoteSummary/{_up.quote(sym)}?modules=calendarEvents&crumb={_up.quote(crumb)}"
            raw = op.open(url, timeout=6).read().decode("utf-8", "ignore")
            payload = json.loads(raw)
            res = (payload.get("quoteSummary") or {}).get("result") or []
            if res:
                cal = ((res[0].get("calendarEvents") or {}).get("earnings") or {}).get("earningsDate") or []
                earn_dates = [str(x.get("fmt")) for x in cal if isinstance(x, dict) and x.get("fmt")]
            with _REGIME_LOCK:
                _US_EARNINGS_CACHE[sym] = (now_ts, earn_dates)
                if len(_US_EARNINGS_CACHE) > _MAX_EARNINGS_CACHE_ENTRIES:
                    oldest_keys = sorted(_US_EARNINGS_CACHE.items(), key=lambda kv: kv[1][0])[:64]
                    for ok_k, _ in oldest_keys:
                        _US_EARNINGS_CACHE.pop(ok_k, None)
        except Exception:
            return False, ""

    today = _utc_now().date()
    for ds in earn_dates:
        try:
            ed = datetime.strptime(ds[:10], "%Y-%m-%d").date()
            delta_days = (ed - today).days
            if -days_after <= delta_days <= days_before:
                return True, f"Sát ngày công bố BCTC (Earnings {ds[:10]}) — né gap qua đêm ±10–25%!"
        except Exception:
            continue
    return False, ""

_CRYPTO_STABLE_SKIP = {
    "USDCUSDT", "FDUSDUSDT", "TUSDUSDT", "USDPUSDT", "DAIUSDT",
    "BUSDUSDT", "EURUSDT", "USDEUSDT", "USD1USDT", "XUSDUSDT",
}
_CRYPTO_CORE_5 = ["BTCUSDT", "ETHUSDT", "BNBUSDT", "SOLUSDT", "XRPUSDT"]
_CRYPTO_CORE_15 = [
    "BTCUSDT", "ETHUSDT", "BNBUSDT", "SOLUSDT", "XRPUSDT", "DOGEUSDT",
    "ADAUSDT", "AVAXUSDT", "LINKUSDT", "SUIUSDT", "DOTUSDT", "NEARUSDT",
    "LTCUSDT", "TONUSDT", "TRXUSDT",
]
_CRYPTO_BLUECHIP_ANCHORS = list(dict.fromkeys(list(SCREENER_PRESET_UNIVERSES["CRYPTO_TOP15"]) + ["BCHUSDT", "XLMUSDT"]))
_CRYPTO_EXTRA_15_FALLBACK = [
    "UNIUSDT", "AAVEUSDT", "ATOMUSDT", "APTUSDT", "ARBUSDT",
    "OPUSDT", "INJUSDT", "RENDERUSDT", "FETUSDT", "TAOUSDT",
    "FILUSDT", "HBARUSDT", "XLMUSDT", "BCHUSDT", "ETCUSDT",
]


_CRYPTO_TRADFI_SKIP = {
    "XAUUSDT", "XAGUSDT", "PAXGUSDT", "SOXLUSDT", "SOXSUSDT", "NVDAUSDT",
    "MSTRUSDT", "TSLAUSDT", "AAPLUSDT", "AMZNUSDT", "MSFTUSDT", "GOOGLUSDT",
    "METAUSDT", "SNDKUSDT", "MUUSDT", "KORUUSDT", "COINUSDT", "HOODUSDT",
    "INTCUSDT", "AMDUSDT", "NFLXUSDT", "SPXUSDT", "NDXUSDT", "GBPUSDT", "JPYUSDT",
}


def _get_crypto_dynamic_universe() -> List[str]:
    """
    Returns dynamic high-liquidity Binance Futures USDT Crypto universe (capped at 50):
    - Anchors ALL 17 Blue-Chip coins (_CRYPTO_BLUECHIP_ANCHORS == _CRYPTO_MR_BLUECHIP_15)
      so clean Blue-Chips are NEVER dropped on quiet low-volume weekends/holidays!
    - Dynamically appends ALL liquid Futures ∩ Spot pairs (quoteVolume >= $15M/day,
      excluding stablecoins & TradFi stock/commodity perpetuals):
      Top-30 by 24h QuoteVolume + Top-20 by |priceChangePercent| (catches surging movers!)
    - Supports BOT_BINANCE_PROXY_URL automatically when configured.
    - Falls back cleanly to Blue-Chip-17 + Extra-15 if Binance Futures ticker is unreachable.
    """
    now_ts = _utc_now().timestamp()
    with _REGIME_LOCK:
        cached = list(_CRYPTO_TOP30_CACHE.get("symbols") or [])
        cached_ts = float(_CRYPTO_TOP30_CACHE.get("ts", 0.0))
    if cached and (now_ts - cached_ts) < 6 * 3600.0:
        return cached

    merged: List[str] = list(_CRYPTO_BLUECHIP_ANCHORS)
    live_ok = False
    try:
        proxy_url = bot_binance._get_binance_proxy_url()
        opener = (
            urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy_url, "https": proxy_url}))
            if proxy_url
            else None
        )

        def _fetch_json(url: str) -> Any:
            r = urllib.request.Request(url, headers={"User-Agent": "VNStockProBot/3.0"})
            ctx_r = opener.open(r, timeout=8) if opener else urllib.request.urlopen(r, timeout=8)
            with ctx_r as resp:
                return json.loads(resp.read().decode("utf-8", errors="ignore"))

        spot_liquid: set[str] = set()
        for spot_url in (
            "https://data-api.binance.vision/api/v3/ticker/24hr",
            "https://api.binance.com/api/v3/ticker/24hr",
        ):
            try:
                srows = _fetch_json(spot_url)
                if isinstance(srows, list) and len(srows) > 50:
                    spot_liquid = {
                        str(r.get("symbol", "")).upper()
                        for r in srows
                        if str(r.get("symbol", "")).upper().endswith("USDT")
                        and float(r.get("quoteVolume") or 0.0) >= 3_000_000.0
                    }
                    break
            except Exception:
                continue

        rows = _fetch_json("https://fapi.binance.com/fapi/v1/ticker/24hr")
        cands: List[Tuple[str, float, float]] = []
        for r in rows:
            s = str(r.get("symbol", "")).upper()
            if not s.endswith("USDT") or s in _CRYPTO_STABLE_SKIP or s in _CRYPTO_TRADFI_SKIP or "_" in s:
                continue
            if s.startswith(("BTCDOM", "DEFI")) or s in merged:
                continue
            if spot_liquid and s not in spot_liquid:
                continue
            qv = float(r.get("quoteVolume") or 0.0)
            if qv >= 15_000_000.0:
                chg_abs = abs(float(r.get("priceChangePercent") or 0.0))
                cands.append((s, qv, chg_abs))

        if cands:
            live_ok = True
            by_vol = sorted(cands, key=lambda x: x[1], reverse=True)
            for s, _, _ in by_vol[:30]:
                if s not in merged and len(merged) < 50:
                    merged.append(s)
            by_mom = sorted(cands, key=lambda x: x[2], reverse=True)
            added_mom = 0
            for s, _, _ in by_mom:
                if added_mom >= 20 or len(merged) >= 50:
                    break
                if s not in merged:
                    merged.append(s)
                    added_mom += 1
    except Exception:
        pass

    if not live_ok:
        for s in list(_CRYPTO_CORE_15) + list(_CRYPTO_EXTRA_15_FALLBACK):
            if len(merged) >= 32:
                break
            if s not in merged:
                merged.append(s)

    # Retry in 5 minutes if live fetch failed; cache 6h on live success (write symbols BEFORE ts under lock!)
    with _REGIME_LOCK:
        _CRYPTO_TOP30_CACHE["symbols"] = list(merged)
        _CRYPTO_TOP30_CACHE["ts"] = now_ts if live_ok else (now_ts - 6 * 3600.0 + 300.0)
    return merged


# Backwards-compatible alias
_get_crypto_top30_universe = _get_crypto_dynamic_universe


def _get_us_dynamic_universe() -> List[str]:
    """
    Returns dynamic US equities & ETF universe:
    - Keeps core 120 liquid US stocks/ETFs (US_ALL)
    - Dynamically appends up to +25 surging institutional leaders from Yahoo Finance
      predefined screeners (most_actives + day_gainers; EQUITY, price >= $10, volume >= 2M).
    - Cached 6h on success (retries in 5m if Yahoo screener is transiently unreachable).
    """
    now_ts = _utc_now().timestamp()
    with _REGIME_LOCK:
        cached = list(_US_DYNAMIC_CACHE.get("symbols") or [])
        cached_ts = float(_US_DYNAMIC_CACHE.get("ts", 0.0))
    if cached and (now_ts - cached_ts) < 6 * 3600.0:
        return cached

    base = list(SCREENER_PRESET_UNIVERSES["US_ALL"])
    seen = set(base)
    extras: List[str] = []
    live_ok = False

    for scr_id in ("most_actives", "day_gainers"):
        try:
            url = (
                "https://query1.finance.yahoo.com/v1/finance/screener/predefined/saved"
                f"?formatted=false&scrIds={scr_id}&count=25"
            )
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 VNStockProBot/3.0"})
            with urllib.request.urlopen(req, timeout=8) as resp:
                payload = json.loads(resp.read().decode("utf-8", errors="ignore"))
            quotes = (
                payload.get("finance", {}).get("result", [{}])[0].get("quotes", [])
                if isinstance(payload, dict)
                else []
            )
            if quotes:
                live_ok = True
            for q in quotes:
                if len(extras) >= 25:
                    break
                sym = str(q.get("symbol") or "").upper().strip()
                qt = str(q.get("quoteType") or "").upper().strip()
                px = float(q.get("regularMarketPrice") or 0.0)
                vol = float(q.get("regularMarketVolume") or 0.0)
                if (
                    qt == "EQUITY"
                    and sym.isalpha()
                    and 1 <= len(sym) <= 5
                    and px >= 10.0
                    and vol >= 2_000_000.0
                    and sym not in seen
                ):
                    seen.add(sym)
                    extras.append(sym)
        except Exception:
            continue

    merged = base + extras
    with _REGIME_LOCK:
        _US_DYNAMIC_CACHE["symbols"] = list(merged)
        _US_DYNAMIC_CACHE["ts"] = now_ts if live_ok else (now_ts - 6 * 3600.0 + 300.0)
    return merged


def _get_vn_dynamic_universe() -> List[str]:
    """Dynamic VN100 universe via SSI iBoard (cached 6h), falling back to full VN30 (all 30 stocks)."""
    now_ts = _utc_now().timestamp()
    with _REGIME_LOCK:
        cached = list(_VN_DYNAMIC_CACHE.get("symbols") or [])
        cached_ts = float(_VN_DYNAMIC_CACHE.get("ts", 0.0))
    if cached and (now_ts - cached_ts) < 6 * 3600.0:
        return cached

    live_ok = False
    vn_syms: List[str] = []
    try:
        dyn, _, _ = fetch_vn_exchange_universe("VN100")
        if dyn and len(dyn) >= 30:
            vn_syms = [str(s).upper() for s in dyn]
            live_ok = True
    except Exception:
        pass

    if not vn_syms:
        vn_syms = list(SCREENER_PRESET_UNIVERSES["VN30"])

    with _REGIME_LOCK:
        _VN_DYNAMIC_CACHE["symbols"] = list(vn_syms)
        _VN_DYNAMIC_CACHE["ts"] = now_ts if live_ok else (now_ts - 6 * 3600.0 + 300.0)
    return vn_syms


def _get_btc_regime_data() -> Dict[str, Any]:
    """Cached 5-minute BTCUSDT 1D regime (single-flight lock eliminates 12x cold-start thundering herd)."""
    now_ts = _utc_now().timestamp()
    with _REGIME_LOCK:
        if (now_ts - float(_BTC_REGIME_CACHE.get("ts", 0.0))) < 300.0:
            return {
                "is_bull": bool(_BTC_REGIME_CACHE["is_bull"]),
                "ret20": float(_BTC_REGIME_CACHE["ret20"]),
                "st_dir": int(_BTC_REGIME_CACHE.get("st_dir", 1)),
                "ann_vol_20": float(_BTC_REGIME_CACHE.get("ann_vol_20", 0.50)),
                "ann_vol_10": float(_BTC_REGIME_CACHE.get("ann_vol_10", 0.50)),
                "daily_log_rets": dict(_BTC_REGIME_CACHE.get("daily_log_rets") or {}),
            }
    with _BTC_FETCH_LOCK:
        now_ts = _utc_now().timestamp()
        with _REGIME_LOCK:
            if (now_ts - float(_BTC_REGIME_CACHE.get("ts", 0.0))) < 300.0:
                return {
                    "is_bull": bool(_BTC_REGIME_CACHE["is_bull"]),
                    "ret20": float(_BTC_REGIME_CACHE["ret20"]),
                    "st_dir": int(_BTC_REGIME_CACHE.get("st_dir", 1)),
                    "ann_vol_20": float(_BTC_REGIME_CACHE.get("ann_vol_20", 0.50)),
                    "ann_vol_10": float(_BTC_REGIME_CACHE.get("ann_vol_10", 0.50)),
                    "daily_log_rets": dict(_BTC_REGIME_CACHE.get("daily_log_rets") or {}),
                }
        return _fetch_btc_regime_data_uncached(now_ts)


def _fetch_btc_regime_data_uncached(now_ts: float) -> Dict[str, Any]:
    try:
        end_dt = (_utc_now() + timedelta(days=1)).strftime("%Y-%m-%d")
        start_dt = (_utc_now() - timedelta(days=180)).strftime("%Y-%m-%d")
        bdf, b_origin = fetch_ohlcv(
            "BTCUSDT",
            start_date=start_dt,
            end_date=end_dt,
            interval="1D",
            market_source="BINANCE_FUTURES",
            bypass_cache=True,
            allow_spot_fallback=False,
        )
        if b_origin == "binance:futures" and bdf is not None and len(bdf) >= 55:
            bc = bdf["close"].astype(float)
            e50 = bc.ewm(span=50, adjust=False).mean()
            now_ms = int(_utc_now().timestamp() * 1000)
            if "timestamp" in bdf.columns and (int(bdf["timestamp"].iloc[-1]) + 86_400_000) <= now_ms:
                idx = len(bc) - 1
            else:
                idx = len(bc) - 2
            is_bull = bool(float(bc.iloc[idx]) > float(e50.iloc[idx]))
            r20 = float((bc.iloc[idx] / bc.iloc[max(0, idx - 20)]) - 1.0) if idx >= 20 else 0.0
            ann_vol_20 = 0.50
            if idx >= 20:
                bc_win = bc.iloc[idx - 20: idx + 1].to_numpy(dtype=float)
                if np.all(bc_win > 0):
                    log_rets = np.diff(np.log(bc_win))
                    if len(log_rets) >= 10:
                        vol_val = float(np.std(log_rets) * np.sqrt(365.0))
                        if np.isfinite(vol_val) and vol_val > 0.0:
                            ann_vol_20 = vol_val
            ann_vol_10 = ann_vol_20
            if idx >= 10:
                bc_win10 = bc.iloc[idx - 10: idx + 1].to_numpy(dtype=float)
                if np.all(bc_win10 > 0):
                    log_rets10 = np.diff(np.log(bc_win10))
                    if len(log_rets10) >= 6:
                        vol_val10 = float(np.std(log_rets10) * np.sqrt(365.0))
                        if np.isfinite(vol_val10) and vol_val10 > 0.0:
                            ann_vol_10 = vol_val10
            daily_log_rets: Dict[str, float] = {}
            if "timestamp" in bdf.columns and idx >= 1:
                ts_b = bdf["timestamp"].to_numpy(dtype=np.int64)
                c_b = bc.to_numpy(dtype=float)
                s_k = max(1, idx - 90)
                for k in range(s_k, idx + 1):
                    if c_b[k] > 0 and c_b[k - 1] > 0:
                        dstr_k = datetime.fromtimestamp(int(ts_b[k]) / 1000.0, tz=timezone.utc).strftime("%Y-%m-%d")
                        lr_k = float(math.log(c_b[k] / c_b[k - 1]))
                        if math.isfinite(lr_k):
                            daily_log_rets[dstr_k] = lr_k
            bdf_ind = attach_all_indicators(bdf.reset_index(drop=True))
            raw_st = bdf_ind["st_trend"].iloc[idx] if "st_trend" in bdf_ind.columns else np.nan
            st_dir = int(raw_st) if np.isfinite(float(raw_st)) else 0
            with _REGIME_LOCK:
                _BTC_REGIME_CACHE["ts"] = now_ts
                _BTC_REGIME_CACHE["is_bull"] = is_bull
                _BTC_REGIME_CACHE["ret20"] = r20
                _BTC_REGIME_CACHE["st_dir"] = st_dir
                _BTC_REGIME_CACHE["ann_vol_20"] = ann_vol_20
                _BTC_REGIME_CACHE["ann_vol_10"] = ann_vol_10
                _BTC_REGIME_CACHE["daily_log_rets"] = daily_log_rets
            return {
                "is_bull": is_bull,
                "ret20": r20,
                "st_dir": st_dir,
                "ann_vol_20": ann_vol_20,
                "ann_vol_10": ann_vol_10,
                "daily_log_rets": dict(daily_log_rets),
            }
    except Exception:
        pass
    with _REGIME_LOCK:
        return {
            "is_bull": bool(_BTC_REGIME_CACHE["is_bull"]),
            "ret20": float(_BTC_REGIME_CACHE["ret20"]),
            "st_dir": int(_BTC_REGIME_CACHE.get("st_dir", 1)),
            "ann_vol_20": float(_BTC_REGIME_CACHE.get("ann_vol_20", 0.50)),
            "ann_vol_10": float(_BTC_REGIME_CACHE.get("ann_vol_10", 0.50)),
            "daily_log_rets": dict(_BTC_REGIME_CACHE.get("daily_log_rets") or {}),
        }


def _get_spy_regime_data() -> Dict[str, Any]:
    """Cached 10-minute SPY 1D macro regime (single-flight lock eliminates 12x cold-start thundering herd)."""
    now_ts = _utc_now().timestamp()
    with _REGIME_LOCK:
        if (now_ts - float(_SPY_REGIME_CACHE.get("ts", 0.0))) < 600.0:
            return {
                "is_bull": bool(_SPY_REGIME_CACHE.get("is_bull", True)),
                "ema50_up": bool(_SPY_REGIME_CACHE.get("ema50_up", True)),
                "ann_vol_20": float(_SPY_REGIME_CACHE.get("ann_vol_20", 0.14)),
                "is_death_cross": bool(_SPY_REGIME_CACHE.get("is_death_cross", False)),
            }
    with _SPY_FETCH_LOCK:
        now_ts = _utc_now().timestamp()
        with _REGIME_LOCK:
            if (now_ts - float(_SPY_REGIME_CACHE.get("ts", 0.0))) < 600.0:
                return {
                    "is_bull": bool(_SPY_REGIME_CACHE.get("is_bull", True)),
                    "ema50_up": bool(_SPY_REGIME_CACHE.get("ema50_up", True)),
                    "ann_vol_20": float(_SPY_REGIME_CACHE.get("ann_vol_20", 0.14)),
                    "is_death_cross": bool(_SPY_REGIME_CACHE.get("is_death_cross", False)),
                }
        return _fetch_spy_regime_data_uncached(now_ts)


def _fetch_spy_regime_data_uncached(now_ts: float) -> Dict[str, Any]:
    try:
        end_dt = (_utc_now() + timedelta(days=1)).strftime("%Y-%m-%d")
        start_dt = (_utc_now() - timedelta(days=365)).strftime("%Y-%m-%d")
        sdf, _ = fetch_ohlcv("SPY", start_date=start_dt, end_date=end_dt, interval="1D", bypass_cache=True)
        if sdf is not None and len(sdf) >= 55:
            sc = sdf["close"].astype(float)
            e50 = sc.ewm(span=50, adjust=False).mean()
            ma200 = sc.rolling(200, min_periods=120).mean()
            now_ms = int(_utc_now().timestamp() * 1000)
            if "timestamp" in sdf.columns and (int(sdf["timestamp"].iloc[-1]) + 7 * 3600 * 1000) <= now_ms:
                idx = len(sc) - 1
            else:
                idx = max(0, len(sc) - 2)
            c_v = float(sc.iloc[idx])
            e50_v = float(e50.iloc[idx])
            is_bull = bool(c_v > e50_v)
            ema50_up = bool(idx >= 5 and e50_v > float(e50.iloc[idx - 5]))
            ma200_v = float(ma200.iloc[idx]) if not np.isnan(ma200.iloc[idx]) else float("nan")
            is_death_cross = bool(np.isfinite(ma200_v) and c_v < ma200_v and e50_v < ma200_v)
            ann_vol_20 = 0.14
            if idx >= 20:
                w = sc.iloc[idx - 20: idx + 1].to_numpy(dtype=float)
                if np.all(w > 0):
                    lr = np.diff(np.log(w))
                    if len(lr) >= 10:
                        vv = float(np.std(lr) * np.sqrt(252.0))
                        if np.isfinite(vv) and vv > 0.0:
                            ann_vol_20 = vv
            with _REGIME_LOCK:
                _SPY_REGIME_CACHE["ts"] = now_ts
                _SPY_REGIME_CACHE["is_bull"] = is_bull
                _SPY_REGIME_CACHE["ema50_up"] = ema50_up
                _SPY_REGIME_CACHE["ann_vol_20"] = ann_vol_20
                _SPY_REGIME_CACHE["is_death_cross"] = is_death_cross
            return {
                "is_bull": is_bull,
                "ema50_up": ema50_up,
                "ann_vol_20": ann_vol_20,
                "is_death_cross": is_death_cross,
            }
    except Exception:
        pass
    with _REGIME_LOCK:
        return {
            "is_bull": bool(_SPY_REGIME_CACHE.get("is_bull", True)),
            "ema50_up": bool(_SPY_REGIME_CACHE.get("ema50_up", True)),
            "ann_vol_20": float(_SPY_REGIME_CACHE.get("ann_vol_20", 0.14)),
            "is_death_cross": bool(_SPY_REGIME_CACHE.get("is_death_cross", False)),
        }


def _is_spy_bullish() -> bool:
    """Backwards-compatible boolean wrapper around _get_spy_regime_data()."""
    return bool(_get_spy_regime_data().get("is_bull", True))


def _get_gold_macro_regime_data() -> Dict[str, Any]:
    """V3 Gold Hawkish Macro Headwind Shield (cached 15 min, single-flight lock prevents duplicate Yahoo fetches)."""
    now_ts = _utc_now().timestamp()
    with _REGIME_LOCK:
        ttl = 900.0 if _GOLD_MACRO_CACHE.get("ok") else 300.0
        if float(_GOLD_MACRO_CACHE.get("ts", 0.0)) > 0.0 and (now_ts - float(_GOLD_MACRO_CACHE["ts"])) < ttl:
            return {
                "is_hawkish": bool(_GOLD_MACRO_CACHE["is_hawkish"]),
                "dxy_bull": bool(_GOLD_MACRO_CACHE["dxy_bull"]),
                "tnx_bull": bool(_GOLD_MACRO_CACHE["tnx_bull"]),
                "ok": bool(_GOLD_MACRO_CACHE["ok"]),
            }
    with _GOLD_MACRO_FETCH_LOCK:
        now_ts = _utc_now().timestamp()
        with _REGIME_LOCK:
            ttl = 900.0 if _GOLD_MACRO_CACHE.get("ok") else 300.0
            if float(_GOLD_MACRO_CACHE.get("ts", 0.0)) > 0.0 and (now_ts - float(_GOLD_MACRO_CACHE["ts"])) < ttl:
                return {
                    "is_hawkish": bool(_GOLD_MACRO_CACHE["is_hawkish"]),
                    "dxy_bull": bool(_GOLD_MACRO_CACHE["dxy_bull"]),
                    "tnx_bull": bool(_GOLD_MACRO_CACHE["tnx_bull"]),
                    "ok": bool(_GOLD_MACRO_CACHE["ok"]),
                }
        return _fetch_gold_macro_regime_uncached(now_ts)


def _fetch_gold_macro_regime_uncached(now_ts: float) -> Dict[str, Any]:
    try:
        to_ts = int(now_ts)
        from_ts = to_ts - 220 * 86400
        dxy_df = fetch_yahoo_ohlcv("DXY", "DX-Y.NYB", "1D", from_ts, to_ts, lambda df, _: df)
        tnx_df = fetch_yahoo_ohlcv("TNX", "^TNX", "1D", from_ts, to_ts, lambda df, _: df)
        if dxy_df is not None and len(dxy_df) >= 60 and tnx_df is not None and len(tnx_df) >= 60:
            now_ms = int(now_ts * 1000)

            def _closed_idx(frame: pd.DataFrame) -> int:
                if "timestamp" in frame.columns and (int(frame["timestamp"].iloc[-1]) + 86_400_000) <= now_ms:
                    return len(frame) - 1
                return max(0, len(frame) - 2)

            dc = dxy_df["close"].astype(float)
            de50 = dc.ewm(span=50, adjust=False).mean()
            di = _closed_idx(dxy_df)
            dxy_bull = bool(
                di >= 5
                and float(dc.iloc[di]) > float(de50.iloc[di])
                and float(de50.iloc[di]) > float(de50.iloc[di - 5])
            )

            tc = tnx_df["close"].astype(float)
            te50 = tc.ewm(span=50, adjust=False).mean()
            ti = _closed_idx(tnx_df)
            tnx_bull = bool(float(tc.iloc[ti]) > float(te50.iloc[ti]))

            is_hawk = bool(dxy_bull and tnx_bull)
            with _REGIME_LOCK:
                _GOLD_MACRO_CACHE.update({
                    "ts": now_ts,
                    "is_hawkish": is_hawk,
                    "dxy_bull": dxy_bull,
                    "tnx_bull": tnx_bull,
                    "ok": True,
                })
            return {"is_hawkish": is_hawk, "dxy_bull": dxy_bull, "tnx_bull": tnx_bull, "ok": True}
    except Exception:
        pass

    with _REGIME_LOCK:
        _GOLD_MACRO_CACHE["ts"] = now_ts
        _GOLD_MACRO_CACHE["ok"] = False
        return {
            "is_hawkish": bool(_GOLD_MACRO_CACHE.get("is_hawkish", False)),
            "dxy_bull": bool(_GOLD_MACRO_CACHE.get("dxy_bull", False)),
            "tnx_bull": bool(_GOLD_MACRO_CACHE.get("tnx_bull", False)),
            "ok": False,
        }


def _get_pillar_realized_vols_60d() -> Dict[str, Any]:
    """Computes live 60-day realized annualized volatility & downside semi-dev (single-flight lock)."""
    now_ts = _utc_now().timestamp()
    with _REGIME_LOCK:
        ttl = 3600.0 if _PILLAR_VOL_CACHE.get("live") else 300.0
        if float(_PILLAR_VOL_CACHE.get("ts", 0.0)) > 0.0 and (now_ts - float(_PILLAR_VOL_CACHE["ts"])) < ttl:
            return {
                "vols": dict(_PILLAR_VOL_CACHE["vols"]),
                "downside_vols": dict(_PILLAR_VOL_CACHE.get("downside_vols") or {"gold": 0.12, "crypto": 0.36, "us": 0.11}),
                "live": bool(_PILLAR_VOL_CACHE["live"]),
            }
    with _PILLAR_VOL_FETCH_LOCK:
        now_ts = _utc_now().timestamp()
        with _REGIME_LOCK:
            ttl = 3600.0 if _PILLAR_VOL_CACHE.get("live") else 300.0
            if float(_PILLAR_VOL_CACHE.get("ts", 0.0)) > 0.0 and (now_ts - float(_PILLAR_VOL_CACHE["ts"])) < ttl:
                return {
                    "vols": dict(_PILLAR_VOL_CACHE["vols"]),
                    "downside_vols": dict(_PILLAR_VOL_CACHE.get("downside_vols") or {"gold": 0.12, "crypto": 0.36, "us": 0.11}),
                    "live": bool(_PILLAR_VOL_CACHE["live"]),
                }
            vols = dict(_PILLAR_VOL_CACHE["vols"])
            d_vols = dict(_PILLAR_VOL_CACHE.get("downside_vols") or {"gold": 0.12, "crypto": 0.36, "us": 0.11})
        return _fetch_pillar_realized_vols_uncached(now_ts, vols, d_vols)


def _fetch_pillar_realized_vols_uncached(now_ts: float, vols: Dict[str, float], d_vols: Dict[str, float]) -> Dict[str, Any]:

    ok_cnt = 0
    to_ts = int(now_ts)
    from_ts = to_ts - 140 * 86400
    end_dt = (_utc_now() + timedelta(days=1)).strftime("%Y-%m-%d")
    start_dt = (_utc_now() - timedelta(days=140)).strftime("%Y-%m-%d")

    def _vols_from_df(frame: Optional[pd.DataFrame], ann_days: float) -> Tuple[Optional[float], Optional[float]]:
        if frame is None or len(frame) < 25:
            return None, None
        c = frame["close"].astype(float).to_numpy(dtype=float)
        win = c[-61:] if len(c) >= 61 else c
        if np.any(win <= 0):
            return None, None
        lr = np.diff(np.log(win))
        if len(lr) < 15:
            return None, None
        vv = float(np.std(lr) * np.sqrt(ann_days))
        neg = np.minimum(lr, 0.0)
        dv = float(np.sqrt(np.mean(neg * neg)) * np.sqrt(ann_days))
        v_ok = round(vv, 4) if (np.isfinite(vv) and 0.04 <= vv <= 3.0) else None
        d_ok = round(dv, 4) if (np.isfinite(dv) and 0.02 <= dv <= 2.5) else None
        return v_ok, d_ok

    try:
        gdf = fetch_yahoo_ohlcv("XAUUSD", "GC=F", "1D", from_ts, to_ts, lambda df, _: df)
        vg, dg = _vols_from_df(gdf, 252.0)
        if vg is not None:
            vols["gold"] = vg
            if dg is not None:
                d_vols["gold"] = dg
            ok_cnt += 1
    except Exception:
        pass
    try:
        bdf, b_origin_pv = fetch_ohlcv(
            "BTCUSDT",
            start_date=start_dt,
            end_date=end_dt,
            interval="1D",
            market_source="BINANCE_FUTURES",
            bypass_cache=True,
            allow_spot_fallback=False,
        )
        vc, dc = _vols_from_df(bdf, 365.0) if b_origin_pv == "binance:futures" else (None, None)
        if vc is not None:
            vols["crypto"] = vc
            if dc is not None:
                d_vols["crypto"] = dc
            ok_cnt += 1
    except Exception:
        pass
    try:
        sdf = fetch_yahoo_ohlcv("SPY", "SPY", "1D", from_ts, to_ts, lambda df, _: df)
        vu, du = _vols_from_df(sdf, 252.0)
        if vu is not None:
            vols["us"] = vu
            if du is not None:
                d_vols["us"] = du
            ok_cnt += 1
    except Exception:
        pass

    is_live = ok_cnt >= 2
    with _REGIME_LOCK:
        _PILLAR_VOL_CACHE["ts"] = now_ts
        _PILLAR_VOL_CACHE["vols"] = dict(vols)
        _PILLAR_VOL_CACHE["downside_vols"] = dict(d_vols)
        _PILLAR_VOL_CACHE["live"] = is_live
    return {"vols": dict(vols), "downside_vols": dict(d_vols), "live": is_live}


_CRYPTO_MR_BLUECHIP_15 = frozenset(SCREENER_PRESET_UNIVERSES["CRYPTO_TOP15"]) | {"BCHUSDT", "XLMUSDT"}
_EXNESS_UNSUPPORTED_US_ETFS = frozenset(SCREENER_PRESET_UNIVERSES.get("US_ETF", ()))


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _utc_iso() -> str:
    return _utc_now().strftime("%Y-%m-%dT%H:%M:%SZ")


def _today_utc() -> str:
    return _utc_now().strftime("%Y-%m-%d")


def _parse_iso(ts: str) -> datetime:
    try:
        return datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except Exception:
        return _utc_now()


def _resolve_symbols_for_account(account: Dict[str, Any]) -> List[str]:
    strat = STRATEGY_CATALOG.get(account.get("strategy", ""), STRATEGY_CATALOG["bot_gold_4h1d_keltner"])
    custom = account.get("custom_symbols") or []
    if custom:
        base = [s.upper() for s in custom]
    elif strat.get("dynamic_top30"):
        base = _get_crypto_dynamic_universe()
    elif strat.get("dynamic_us"):
        base = _get_us_dynamic_universe()
    elif strat.get("dynamic_vn"):
        base = _get_vn_dynamic_universe()
    else:
        base = list(strat["universe"])
    blacklist = {s.upper() for s in (account.get("symbol_blacklist") or [])}
    # Exness MT5 does NOT list standalone US ETF CFDs (SPY, QQQ, XLK, GLD, etc.):
    # automatically skip them on Exness/MT5 US Stock wallets (unless explicitly put in custom_symbols)
    # so the bot never wastes slots or triggers MT5 "Symbol not found" errors!
    is_exness_us = (
        not custom
        and str(strat.get("market") or "").upper() == "US_STOCK"
        and (
            "EXNESS" in str(account.get("exchange") or "").upper()
            or _is_mt5_bridge_account(account)
        )
    )
    if is_exness_us:
        blacklist = blacklist | _EXNESS_UNSUPPORTED_US_ETFS
    return [s for s in base if s not in blacklist]


def _get_bar_lock(account_id: str, symbol: str) -> Tuple[int, int]:
    """Returns (last_bar_ts, cooldown_until_ts) for idempotency & SL cooldown enforcement."""
    with db_conn() as conn:
        row = conn.execute(
            "SELECT last_bar_ts, cooldown_until_ts FROM bot_bar_locks WHERE account_id = ? AND symbol = ?",
            (account_id, symbol),
        ).fetchone()
    if not row:
        return 0, 0
    return int(row["last_bar_ts"] or 0), int(row["cooldown_until_ts"] or 0)


def _update_bar_lock(account_id: str, symbol: str, last_bar_ts: Optional[int] = None, cooldown_until_ts: Optional[int] = None) -> None:
    cur_last, cur_cd = _get_bar_lock(account_id, symbol)
    new_last = max(cur_last, int(last_bar_ts)) if last_bar_ts is not None else cur_last
    new_cd = max(cur_cd, int(cooldown_until_ts)) if cooldown_until_ts is not None else cur_cd
    with db_conn() as conn:
        conn.execute(
            """
            INSERT INTO bot_bar_locks (account_id, symbol, last_bar_ts, cooldown_until_ts, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(account_id, symbol) DO UPDATE SET
                last_bar_ts = excluded.last_bar_ts,
                cooldown_until_ts = excluded.cooldown_until_ts,
                updated_at = excluded.updated_at
            """,
            (account_id, symbol, new_last, new_cd, _utc_iso()),
        )


def _calc_choppiness_index_at(high_arr: np.ndarray, low_arr: np.ndarray, close_arr: np.ndarray, eval_idx: int, period: int = 14) -> float:
    """Strictly causal Choppiness Index (0..100) at eval_idx. >61.8 choppy sideways, <38.2 strong trend."""
    if eval_idx < period or eval_idx >= len(close_arr):
        return 50.0
    h_w = high_arr[eval_idx - period + 1: eval_idx + 1]
    l_w = low_arr[eval_idx - period + 1: eval_idx + 1]
    pc_w = close_arr[eval_idx - period: eval_idx]
    tr_w = np.maximum(h_w - l_w, np.maximum(np.abs(h_w - pc_w), np.abs(l_w - pc_w)))
    sum_tr = float(np.sum(tr_w))
    hl_rng = float(np.max(h_w) - np.min(l_w))
    if hl_rng <= 1e-12 or sum_tr <= 1e-12:
        return 50.0
    val = 100.0 * np.log10(sum_tr / hl_rng) / np.log10(float(period))
    return float(np.clip(val, 0.0, 100.0)) if np.isfinite(val) else 50.0


def _calc_kaufman_er_at(close_arr: np.ndarray, eval_idx: int, period: int = 10) -> float:
    """Strictly causal Kaufman Efficiency Ratio (0..1) at eval_idx. 0 = pure chop, 1 = straight trend."""
    if eval_idx < period or eval_idx >= len(close_arr):
        return 0.5
    net_move = abs(float(close_arr[eval_idx] - close_arr[eval_idx - period]))
    path_sum = float(np.sum(np.abs(np.diff(close_arr[eval_idx - period: eval_idx + 1]))))
    if path_sum <= 1e-12:
        return 0.0
    er = net_move / path_sum
    return float(np.clip(er, 0.0, 1.0)) if np.isfinite(er) else 0.5


def _calc_wilder_adx_at(
    high_arr: np.ndarray,
    low_arr: np.ndarray,
    close_arr: np.ndarray,
    eval_idx: int,
    period: int = 14,
) -> float:
    """
    Strictly causal institutional Wilder RMA ADX(14) at eval_idx (ewm alpha=1/14).
    Measures persistent multi-week trend strength cleanly without 14-bar SMA cliff noise.
    Exact 0.0-diff parity with study_entry_points.py V3.2 US Stocks Entry Filter.
    """
    if eval_idx < period or eval_idx >= len(close_arr):
        return 20.0
    h = np.asarray(high_arr[: eval_idx + 1], dtype=float)
    l = np.asarray(low_arr[: eval_idx + 1], dtype=float)
    c = np.asarray(close_arr[: eval_idx + 1], dtype=float)
    pc = np.empty_like(c)
    pc[0] = c[0]
    pc[1:] = c[:-1]
    tr = np.maximum(h - l, np.maximum(np.abs(h - pc), np.abs(l - pc)))
    tr[0] = h[0] - l[0]
    up_m = np.diff(h, prepend=h[0])
    dn_m = -np.diff(l, prepend=l[0])
    pdm = np.where((up_m > dn_m) & (up_m > 0.0), up_m, 0.0)
    mdm = np.where((dn_m > up_m) & (dn_m > 0.0), dn_m, 0.0)
    alpha = 1.0 / float(period)
    atr_w = pd.Series(tr).ewm(alpha=alpha, adjust=False).mean().to_numpy(dtype=float)
    pdi = 100.0 * pd.Series(pdm).ewm(alpha=alpha, adjust=False).mean().to_numpy(dtype=float) / np.maximum(atr_w, 1e-9)
    mdi = 100.0 * pd.Series(mdm).ewm(alpha=alpha, adjust=False).mean().to_numpy(dtype=float) / np.maximum(atr_w, 1e-9)
    dx = 100.0 * np.abs(pdi - mdi) / np.maximum(pdi + mdi, 1e-9)
    val = float(pd.Series(dx).ewm(alpha=alpha, adjust=False).mean().iloc[-1])
    return val if np.isfinite(val) else 20.0


def _calc_wilder_atr_at(
    high_arr: np.ndarray,
    low_arr: np.ndarray,
    close_arr: np.ndarray,
    eval_idx: int,
    period: int = 50,
) -> float:
    """Strictly causal Wilder ATR(period) at eval_idx for Rob Carver Volatility Floor sizing."""
    if eval_idx < 1 or eval_idx >= len(close_arr):
        return 0.0
    h = np.asarray(high_arr[: eval_idx + 1], dtype=float)
    l = np.asarray(low_arr[: eval_idx + 1], dtype=float)
    c = np.asarray(close_arr[: eval_idx + 1], dtype=float)
    pc = np.empty_like(c)
    pc[0] = c[0]
    pc[1:] = c[:-1]
    tr = np.maximum(h - l, np.maximum(np.abs(h - pc), np.abs(l - pc)))
    if len(tr) <= period:
        v = float(np.mean(tr))
        return v if (math.isfinite(v) and v > 0.0) else 0.0
    atr_v = float(np.mean(tr[:period]))
    alpha = 1.0 / float(period)
    for k in range(period, len(tr)):
        atr_v = atr_v * (1.0 - alpha) + float(tr[k]) * alpha
    return atr_v if (math.isfinite(atr_v) and atr_v > 0.0) else 0.0


def _calc_yang_zhang_px_at(
    open_arr: np.ndarray,
    high_arr: np.ndarray,
    low_arr: np.ndarray,
    close_arr: np.ndarray,
    eval_idx: int,
    win: int = 20,
    scale: float = 1.25,
) -> float:
    """
    Strictly causal Yang-Zhang (2000) minimum-variance gap-aware volatility at eval_idx,
    converted to ATR-comparable price units (`scale * close * sigma_yz`).
    - Crypto Vol Floor: scale=1.25 (`max(ATR14, yz_px)`)
    - US Stocks Scale-Neutral Blend: scale=1.40 (`median(YZ/ATR14) = 0.997`)
    """
    if eval_idx < win or eval_idx >= len(close_arr):
        return 0.0
    eps = 1e-12
    o = np.maximum(np.asarray(open_arr[eval_idx - win : eval_idx + 1], dtype=float), eps)
    h = np.maximum(np.asarray(high_arr[eval_idx - win : eval_idx + 1], dtype=float), eps)
    l = np.maximum(np.asarray(low_arr[eval_idx - win : eval_idx + 1], dtype=float), eps)
    c = np.maximum(np.asarray(close_arr[eval_idx - win : eval_idx + 1], dtype=float), eps)
    if len(c) < win + 1:
        return 0.0
    # Slice indices 1..win correspond to the last `win` bars using bar 0's close as prior close
    log_oc = np.log(o[1:] / c[:-1])
    log_co = np.log(c[1:] / o[1:])
    rs = np.log(h[1:] / c[1:]) * np.log(h[1:] / o[1:]) + np.log(l[1:] / c[1:]) * np.log(l[1:] / o[1:])
    k = 0.34 / (1.34 + float(win + 1) / float(win - 1))
    vo = float(np.var(log_oc, ddof=1))
    vc = float(np.var(log_co, ddof=1))
    vrs = float(np.mean(rs))
    var_yz = max(0.0, vo + k * vc + (1.0 - k) * max(0.0, vrs))
    px = float(scale) * float(c[-1]) * math.sqrt(var_yz)
    return px if (math.isfinite(px) and px > 0.0) else 0.0


def _calc_btc_beta_60d_at(
    ts_arr: np.ndarray,
    close_arr: np.ndarray,
    eval_idx: int,
    btc_daily_log_rets: Optional[Dict[str, float]],
    win: int = 60,
) -> float:
    """
    Strictly causal 60-day rolling Beta vs BTCUSDT at eval_idx (`Cov(r_sym, r_btc) / Var(r_btc)`).
    Clamped to [0.25, 3.0]; returns 1.0 (neutral fail-open) if < 30 overlapping daily bars exist.
    """
    if not btc_daily_log_rets or eval_idx < 30 or eval_idx >= len(close_arr):
        return 1.0
    xs: List[float] = []
    ys: List[float] = []
    start_k = max(1, eval_idx - win + 1)
    for k in range(start_k, eval_idx + 1):
        c_now = float(close_arr[k])
        c_prev = float(close_arr[k - 1])
        if c_now <= 0.0 or c_prev <= 0.0:
            continue
        dstr = datetime.fromtimestamp(int(ts_arr[k]) / 1000.0, tz=timezone.utc).strftime("%Y-%m-%d")
        bx = btc_daily_log_rets.get(dstr)
        if bx is None or not math.isfinite(float(bx)):
            continue
        sy = math.log(c_now / c_prev)
        if math.isfinite(sy):
            xs.append(float(bx))
            ys.append(float(sy))
    if len(xs) < 30:
        return 1.0
    xm = np.asarray(xs, dtype=float)
    ym = np.asarray(ys, dtype=float)
    vx = float(np.var(xm))
    if vx <= 1e-12:
        return 1.0
    cv = float(np.mean((xm - np.mean(xm)) * (ym - np.mean(ym))))
    beta = cv / vx
    return max(0.25, min(3.0, float(beta))) if math.isfinite(beta) else 1.0


def _calc_connors_rsi_at(close_arr: np.ndarray, eval_idx: int) -> float:
    """Strictly causal Larry Connors RSI = (RSI(3) + StreakRSI(2) + PercentRank(100)) / 3 at eval_idx."""
    if eval_idx < 10 or eval_idx >= len(close_arr):
        return 50.0
    c = close_arr[: eval_idx + 1]
    n = len(c)

    def _wilder_rsi_last(arr: np.ndarray, period: int) -> float:
        d = np.diff(arr, prepend=arr[0])
        g = np.where(d > 0.0, d, 0.0)
        lo = np.where(d < 0.0, -d, 0.0)
        ag = 0.0
        al = 0.0
        alpha = 1.0 / float(period)
        for k in range(1, len(arr)):
            ag = alpha * float(g[k]) + (1.0 - alpha) * ag
            al = alpha * float(lo[k]) + (1.0 - alpha) * al
        if al <= 1e-12:
            return 100.0 if ag > 1e-12 else 50.0
        return float(100.0 - 100.0 / (1.0 + ag / al))

    rsi3 = _wilder_rsi_last(c, 3)
    streak = np.zeros(n, dtype=float)
    for k in range(1, n):
        if c[k] > c[k - 1]:
            streak[k] = streak[k - 1] + 1.0 if streak[k - 1] > 0.0 else 1.0
        elif c[k] < c[k - 1]:
            streak[k] = streak[k - 1] - 1.0 if streak[k - 1] < 0.0 else -1.0
        else:
            streak[k] = 0.0
    srsi2 = _wilder_rsi_last(streak, 2)

    rets = np.zeros(n, dtype=float)
    rets[1:] = (c[1:] / np.maximum(c[:-1], 1e-12)) - 1.0
    lb = min(100, n - 2)
    if lb >= 5:
        win = rets[n - 1 - lb: n - 1]
        prank = float(100.0 * np.mean(win < rets[-1]))
    else:
        prank = 50.0
    crsi = (rsi3 + srsi2 + prank) / 3.0
    return float(np.clip(crsi, 0.0, 100.0)) if np.isfinite(crsi) else 50.0


def _round_px(px: float) -> float:
    """Precision-preserving price rounding so sub-$0.001 meme coins never quantize/zero out SL/TP."""
    v = float(px or 0.0)
    if v <= 0.0:
        return 0.0
    if v >= 0.01:
        return round(v, 6)
    if v >= 0.0001:
        return round(v, 8)
    return round(v, 10)


def _evaluate_symbol_live(
    symbol: str,
    strategy_id: str,
    direction: str = "BOTH",
    preloaded_mt5_bars: Optional[Dict[Tuple[str, str], Tuple[List[Dict[str, Any]], bool]]] = None,
) -> Optional[Dict[str, Any]]:
    """
    Fetches live OHLCV + warmed-up 1D HTF dataframe and evaluates the latest CLOSED bar.
    FAIL-CLOSED guarantee: if HTF is required and cannot be computed accurately, returns None
    instead of silently disabling the HTF filter!
    """
    strat = STRATEGY_CATALOG.get(strategy_id, STRATEGY_CATALOG["bot_gold_4h1d_keltner"])
    tf = strat["timeframe"]
    htf = strat["htf_timeframe"]
    lookback_days = 60 if tf == "1h" else (180 if tf == "4h" else 520)
    end_date = (_utc_now() + timedelta(days=1)).strftime("%Y-%m-%d")
    start_date = (_utc_now() - timedelta(days=lookback_days)).strftime("%Y-%m-%d")

    mkt = str(strat.get("market") or "").upper()
    market_src = "BINANCE_FUTURES" if mkt == "CRYPTO" else None
    df = None
    origin = ""

    # Prefer Exness MT5 native CopyRates() OHLCV when fresh (< 15 min) for Gold/Silver/Forex ONLY!
    # US Stocks are never streamed to bot_mt5_bars by MT5 EA; skipping load_mt5_bars() avoids
    # 104-129 serialized DB/Supabase roundtrips inside the ThreadPoolExecutor (saves 30-50s + Vercel CPU!).
    if mkt in ("GOLD", "FOREX"):
        try:
            tf_norm = tf.upper() if tf.upper() in ("1D", "1W") else tf.lower()
            if preloaded_mt5_bars is not None:
                mt5_rows, is_fresh = preloaded_mt5_bars.get((symbol.upper(), tf_norm), ([], False))
            else:
                mt5_rows, _, is_fresh = load_mt5_bars(symbol, tf, max_quote_age_sec=900.0)
            if is_fresh and len(mt5_rows) >= 120:
                df = pd.DataFrame(mt5_rows)
                origin = "mt5:exness_live"
        except Exception:
            df = None

    if df is None:
        try:
            df, origin = fetch_ohlcv(
                symbol,
                start_date=start_date,
                end_date=end_date,
                interval=tf,
                market_source=market_src,
                bypass_cache=True,
                allow_spot_fallback=(mkt != "CRYPTO"),
            )
        except Exception:
            return None
    if str(origin or "").endswith("_stale"):
        return None
    # STRICT FAIL-CLOSED BINANCE FUTURES PARITY:
    # Never calculate signals, ATR, SL, TP, or trailing stops for Crypto Futures off SPOT fallback candles!
    if mkt == "CRYPTO" and str(origin or "") != "binance:futures":
        import sys
        print(f"[BotEngine] Blocked {symbol} ({tf}) non-Futures candle origin='{origin}'", file=sys.stderr)
        return None
    if df is None or len(df) < 65:
        return None

    df = df.reset_index(drop=True)
    df = attach_all_indicators(df)

    # Causal closed-bar detection (prevents 1-day lag on US/VN 1D after close & 4h lag on Gold weekends,
    # while NEVER evaluating a still-forming candle!).
    ts_arr = df["timestamp"].to_numpy(dtype=np.int64)
    now_ms = int(_utc_now().timestamp() * 1000)
    bar_ms = int(strat.get("bar_ms") or 24 * 3600 * 1000)
    if mkt in ("US_STOCK", "US_STOCKS") and tf.upper() == "1D":
        # MT5 1D bars stamp broker midnight (00:00 -> full 24h bar); Yahoo 1D stamps session open (+7h is 30m post-close).
        close_offset_ms = bar_ms if origin == "mt5:exness_live" else (7 * 3600 * 1000)
    elif mkt == "VN_STOCK" and tf.upper() == "1D":
        # VNDIRECT 1D stamps 00:00 UTC; HOSE/HNX closes 15:00 VN = 08:00 UTC (+8h15m safety margin)
        close_offset_ms = 8 * 3600 * 1000 + 15 * 60 * 1000
    else:
        close_offset_ms = bar_ms
    is_last_bar_closed = (int(ts_arr[-1]) + close_offset_ms) <= now_ms
    eval_idx = (len(df) - 1) if (is_last_bar_closed and len(df) >= 65) else max(0, len(df) - 2)
    live_idx = len(df) - 1

    eval_bar_ts = int(ts_arr[eval_idx])
    eval_bar_close_ms = eval_bar_ts + close_offset_ms
    live_bar_ts = int(ts_arr[live_idx])

    close_s = df["close"].astype(float)
    open_s = df["open"].astype(float) if "open" in df.columns else close_s
    high_s = df["high"].astype(float)
    low_s = df["low"].astype(float)
    live_price = float(close_s.iloc[live_idx])
    eval_close = float(close_s.iloc[eval_idx])
    eval_high = float(high_s.iloc[eval_idx])
    eval_low = float(low_s.iloc[eval_idx])
    if not (
        np.isfinite(live_price) and live_price > 0
        and np.isfinite(eval_close) and eval_close > 0
        and np.isfinite(eval_high) and np.isfinite(eval_low)
        and eval_high >= eval_low
    ):
        return None

    # ATR(14) & bar volatility ratio (for Spike Guard)
    prev_c = close_s.shift(1).fillna(close_s)
    tr = pd.concat([(high_s - low_s).abs(), (high_s - prev_c).abs(), (low_s - prev_c).abs()], axis=1).max(axis=1)
    atr_s = tr.ewm(alpha=1.0 / 14.0, adjust=False).mean()
    atr_val = float(atr_s.iloc[eval_idx]) if not np.isnan(atr_s.iloc[eval_idx]) else max(eval_close * 0.01, 1e-6)
    atr_val = max(atr_val, eval_close * 0.001)
    bar_range_atr = (eval_high - eval_low) / atr_val

    # FIXED BUG #1: Strictly causal HTF 1D alignment + 1W Weekly HTF (EMA140 on 1D) with real warmed-up htf_df!
    htf_bull = True
    htf_bear = True
    htf_wk_bull = True
    htf_wk_bear = True
    if htf and htf.upper() != "1W":
        try:
            htf_df = None
            if mkt in ("GOLD", "FOREX"):
                try:
                    htf_norm = htf.upper() if htf.upper() in ("1D", "1W") else htf.lower()
                    if preloaded_mt5_bars is not None:
                        htf_rows, htf_fresh = preloaded_mt5_bars.get((symbol.upper(), htf_norm), ([], False))
                    else:
                        htf_rows, _, htf_fresh = load_mt5_bars(symbol, htf, max_quote_age_sec=900.0)
                    if htf_fresh and len(htf_rows) >= 180:
                        htf_df = pd.DataFrame(htf_rows)
                except Exception:
                    htf_df = None
            if htf_df is None:
                htf_start = (_utc_now() - timedelta(days=lookback_days + 260)).strftime("%Y-%m-%d")
                htf_df, htf_origin = fetch_ohlcv(
                    symbol,
                    start_date=htf_start,
                    end_date=end_date,
                    interval=htf,
                    market_source=market_src,
                    bypass_cache=True,
                    allow_spot_fallback=(mkt != "CRYPTO"),
                )
                if mkt == "CRYPTO" and str(htf_origin or "") != "binance:futures":
                    return None  # FAIL-CLOSED: never mix Spot HTF with Futures LTF!
            hb_arr, hs_arr = _build_htf_trend_masks(df, ts_arr, htf, htf_df=htf_df)
            if hb_arr is None or hs_arr is None or len(hb_arr) != len(df):
                return None  # FAIL-CLOSED: never trade without verified HTF trend!
            htf_bull = bool(hb_arr[eval_idx])
            htf_bear = bool(hs_arr[eval_idx])
            # Causal Weekly HTF (1W EMA20 ~ 140-day EMA on closed 1D bar prior to eval_bar_ts)
            if htf_df is not None and len(htf_df) >= 60:
                hc = htf_df["close"].astype(float)
                he140 = hc.ewm(span=140, adjust=False).mean()
                hts = htf_df["timestamp"].to_numpy(dtype=np.int64)
                # Strictly use prior CLOSED daily bar (avoid intra-day look-ahead on forming 1D bar!)
                pos_w = int(np.searchsorted(hts, eval_bar_ts - 86_400_000, side="right")) - 1
                if pos_w >= 0:
                    htf_wk_bull = bool(float(hc.iloc[pos_w]) > float(he140.iloc[pos_w]))
                    htf_wk_bear = bool(float(hc.iloc[pos_w]) < float(he140.iloc[pos_w]))
        except Exception:
            return None  # FAIL-CLOSED

    extra = compute_extra_indicator_signals(df, ["BOLL", "SAR", "TSI", "OBV", "ZSCORE", "KELTNER_BO"])
    z_buy_arr = extra.get("ZSCORE", (None, None))[0]
    z_sell_arr = extra.get("ZSCORE", (None, None))[1]
    obv_buy_arr = extra.get("OBV", (None, None))[0]
    obv_sell_arr = extra.get("OBV", (None, None))[1]
    kelt_buy_arr = extra.get("KELTNER_BO", (None, None))[0]
    kelt_sell_arr = extra.get("KELTNER_BO", (None, None))[1]

    # Exact 5 Core Indicators (BB + SAR + CM MACD MTF + Weis Wave + TSI) — identical to Screener!
    g_boll_b, g_boll_s = extra["BOLL"]
    g_sar_b, g_sar_s = extra["SAR"]
    g_tsi_b, g_tsi_s = extra["TSI"]
    g_macd_b = ((df["cm_macd"] > df["cm_signal"]) & (df["cm_hist"] >= df["cm_hist"].shift(1))).fillna(False).to_numpy(dtype=bool)
    g_macd_s = ((df["cm_macd"] < df["cm_signal"]) & (df["cm_hist"] <= df["cm_hist"].shift(1))).fillna(False).to_numpy(dtype=bool)
    g_ww_b = (df["ww_wave"].to_numpy(dtype=int) == 1)
    g_ww_s = (df["ww_wave"].to_numpy(dtype=int) == -1)
    c5_bull_arr = g_boll_b.astype(int) + g_sar_b.astype(int) + g_tsi_b.astype(int) + g_macd_b.astype(int) + g_ww_b.astype(int)
    c5_bear_arr = g_boll_s.astype(int) + g_sar_s.astype(int) + g_tsi_s.astype(int) + g_macd_s.astype(int) + g_ww_s.astype(int)
    c5_b_now = int(c5_bull_arr[eval_idx])
    c5_b_prev = int(c5_bull_arr[eval_idx - 1]) if eval_idx > 0 else 0
    c5_s_now = int(c5_bear_arr[eval_idx])
    c5_b20_max = int(np.max(c5_bull_arr[max(0, eval_idx - 19): eval_idx + 1]))

    sma20 = close_s.rolling(20, min_periods=10).mean()
    std20 = close_s.rolling(20, min_periods=10).std().replace(0, np.nan)
    z_val = float(((close_s - sma20) / std20).iloc[eval_idx]) if not np.isnan(((close_s - sma20) / std20).iloc[eval_idx]) else 0.0

    signal_side: Optional[str] = None
    entry_kind = "TR"
    exit_long_signal = False
    mr_exit_long = False
    exit_short_signal = False
    profit_protect_long = False
    profit_protect_short = False
    profit_protect_min_r = 0.0
    profit_protect_min_pct = 0.0
    profit_protect_reason = ""
    vol_risk_mult = 1.0
    sizing_mult = 1.0
    above_ema50: Optional[bool] = None
    panic_cover_short = False
    climax_lock_long = False
    stop_loss = 0.0
    hard_stop = 0.0
    sizing_stop = 0.0
    take_profit = 0.0
    score_text = ""

    # Precompute Multi-Factor Quality Metrics (ADX + Volume Surge + TSI + Weekly EMA140 + RS vs BTC + EMA5 + RSI(2))
    adx_val = float(df["adx"].iloc[eval_idx]) if "adx" in df.columns and not np.isnan(df["adx"].iloc[eval_idx]) else 20.0
    pc_all = close_s.diff().fillna(0.0)
    ds_pc_all = pc_all.ewm(span=25, adjust=False).mean().ewm(span=13, adjust=False).mean()
    ds_abs_all = pc_all.abs().ewm(span=25, adjust=False).mean().ewm(span=13, adjust=False).mean().replace(0, 1e-12)
    tsi_all = 100.0 * ds_pc_all / ds_abs_all
    tsi_sig_all = tsi_all.ewm(span=13, adjust=False).mean()
    tsi_v_raw = float(tsi_all.iloc[eval_idx])
    tsi_sig_raw = float(tsi_sig_all.iloc[eval_idx])
    tsi_v = tsi_v_raw if np.isfinite(tsi_v_raw) else 0.0
    tsi_sig_v = tsi_sig_raw if np.isfinite(tsi_sig_raw) else 0.0
    ema140_s = close_s.ewm(span=140, adjust=False).mean()
    ema140_v = float(ema140_s.iloc[eval_idx]) if not np.isnan(ema140_s.iloc[eval_idx]) else eval_close
    delta_r2 = close_s.diff()
    gain2_r2 = delta_r2.clip(lower=0).ewm(alpha=0.5, adjust=False).mean()
    loss2_r2 = (-delta_r2.clip(upper=0)).ewm(alpha=0.5, adjust=False).mean().replace(0, 1e-12)
    rsi2_s = (100.0 - 100.0 / (1.0 + gain2_r2 / loss2_r2)).fillna(50.0)
    rsi2_v = float(rsi2_s.iloc[eval_idx])
    vol_s = df["volume"].astype(float) if "volume" in df.columns else pd.Series(np.ones(len(df)))
    vol_ma20_s = vol_s.rolling(20, min_periods=10).mean().replace(0, 1e-9)
    vol_ratio_v = float(vol_s.iloc[eval_idx] / vol_ma20_s.iloc[eval_idx]) if not np.isnan(vol_ma20_s.iloc[eval_idx]) else 1.0
    hl_rng_s = (high_s - low_s).replace(0, np.nan)
    mfv_s = (((close_s - low_s) - (high_s - close_s)) / hl_rng_s).fillna(0.0) * vol_s
    cmf_s = (mfv_s.rolling(20, min_periods=10).sum() / vol_s.rolling(20, min_periods=10).sum().replace(0, np.nan)).fillna(0.0)
    cmf_v = float(cmf_s.iloc[eval_idx]) if not np.isnan(cmf_s.iloc[eval_idx]) else 0.0
    ret20_v = float((close_s.iloc[eval_idx] / close_s.iloc[max(0, eval_idx - 20)]) - 1.0) if eval_idx >= 20 else 0.0
    signal_score = 50.0

    def _calc_priority_score(side_str: str, btc_ret20: float = 0.0, crypto_vol_rank: bool = False) -> float:
        is_l = side_str == "LONG"
        adx_pts = min(max(adx_val, 0.0), 50.0) * 0.6  # 0..30
        tsi_pts = 15.0 if ((tsi_v > tsi_sig_v) if is_l else (tsi_v < tsi_sig_v)) else 0.0  # 0..15
        wk_pts = 15.0 if ((eval_close > ema140_v) if is_l else (eval_close < ema140_v)) else 0.0  # 0..15
        if crypto_vol_rank:
            # V40_A30: drop RS20 chasing penalty (weakest leg on 5Y Futures) -> boost Volume Surge breakout weight 20->40!
            vol_pts = min(max(vol_ratio_v, 0.0), 4.0) * 10.0  # 0..40
            return round(max(0.0, min(100.0, adx_pts + vol_pts + tsi_pts + wk_pts)), 1)
        vol_pts = min(max(vol_ratio_v, 0.0), 4.0) * 5.0  # 0..20
        rs_pct = ((ret20_v - btc_ret20) * 100.0) if is_l else ((btc_ret20 - ret20_v) * 100.0)
        rs_pts = max(0.0, min(20.0, 10.0 + rs_pct * 0.4))  # 0..20
        return round(max(0.0, min(100.0, adx_pts + vol_pts + rs_pts + tsi_pts + wk_pts)), 1)

    if strategy_id == "bot_gold_4h1d_keltner":
        # TOP 1 V2 (DUAL88 + BullMR + Trail5@4R + PYR 1.0x + IBS Quality):
        # 1) LONG (TR): 1W+1D Bull + 5CB >= 4/5 crossover + CHOP14 < 58, SL 2.0xATR, BE+0.15R@1.5R, PYR+1.0x@2.0R (SL+0.25R),
        #    Asymmetric Chandelier Trail 5.0xATR activated ONLY after >= +4.0R, exit 1D Bear.
        # 2) LONG (MR - Man AHL Bull Pullback): 1W+1D Bull + RSI2<15 + CRSI<22 + IBS<=0.30, SL 2.5xATR, exit EMA4 / RSI2>75 / 3d!
        # 3) SHORT (MR - Quantpedia IBS Bear Fade): 1W+1D Bear + RSI2>88 + IBS>=0.70, SL 2.5xATR, exit EMA4 / RSI2<25 / 3d!
        ema4_g_s = close_s.ewm(span=4, adjust=False).mean()
        ema4_g_v = float(ema4_g_s.iloc[eval_idx]) if not np.isnan(ema4_g_s.iloc[eval_idx]) else eval_close
        ema20_g_s = close_s.ewm(span=20, adjust=False).mean()
        ema20_g_v = float(ema20_g_s.iloc[eval_idx]) if not np.isnan(ema20_g_s.iloc[eval_idx]) else eval_close
        chop14_v = _calc_choppiness_index_at(
            high_s.to_numpy(dtype=float), low_s.to_numpy(dtype=float), close_s.to_numpy(dtype=float), eval_idx, period=14
        )
        crsi_g_v = _calc_connors_rsi_at(close_s.to_numpy(dtype=float), eval_idx)
        ibs_g_v = (eval_close - eval_low) / max(eval_high - eval_low, 1e-9)
        bull_mr_rsi_th = float(strat.get("bull_mr_rsi_th") or 15.0)
        bull_mr_crsi_th = float(strat.get("bull_mr_crsi_th") or 22.0)
        bull_mr_ibs_max = float(strat.get("bull_mr_ibs_max") or 0.30)
        mr_short_th = float(strat.get("mr_short_rsi_th") or 88.0)
        short_ibs_min = float(strat.get("short_ibs_min") or 0.70)
        max_tr_ext_e20 = float(strat.get("max_tr_ext_e20_atr") or 2.5)
        ext_e20_g = (eval_close - ema20_g_v) / max(atr_val, 1e-9)
        gold_not_chasing = (max_tr_ext_e20 <= 0.0) or (ext_e20_g <= max_tr_ext_e20)

        long_tr_ok = htf_bull and htf_wk_bull and (c5_b_now >= 4) and (c5_b_prev < 4) and (chop14_v < 58.0) and gold_not_chasing
        long_mr_ok = htf_bull and htf_wk_bull and (rsi2_v < bull_mr_rsi_th) and (crsi_g_v < bull_mr_crsi_th) and (ibs_g_v <= bull_mr_ibs_max)
        short_ok = htf_bear and htf_wk_bear and (rsi2_v > mr_short_th) and (ibs_g_v >= short_ibs_min)
        exit_long_signal = bool(htf_bear)
        mr_exit_long = bool(eval_close > ema4_g_v or rsi2_v > 75.0)
        exit_short_signal = bool(eval_close < ema4_g_v or rsi2_v < 25.0)

        if long_tr_ok and direction in ("BOTH", "LONG"):
            signal_side = "LONG"
            entry_kind = "TR"
            signal_score = round(100.0 + min(max(adx_val, 0.0), 60.0), 1)
            stop_loss = round(live_price - 2.0 * atr_val, 4)
            hard_stop = stop_loss
            c_floor_m = float(strat.get("carver_vol_floor_mult") or 0.0)
            atr50_g = _calc_wilder_atr_at(high_s.to_numpy(dtype=float), low_s.to_numpy(dtype=float), close_s.to_numpy(dtype=float), eval_idx, 50) if c_floor_m > 0.0 else 0.0
            sizing_atr_g = max(atr_val, c_floor_m * atr50_g) if c_floor_m > 0.0 else atr_val
            sizing_stop = round(live_price - 2.0 * sizing_atr_g, 4)
            take_profit = 0.0  # Uncapped HTF trend hold + BE+0.15R@1.5R + PYR+1.0x@2.0R + Trail 5xATR@+4R
            gold_macro = _get_gold_macro_regime_data()
            if gold_macro.get("is_hawkish", False):
                vol_risk_mult = float(strat.get("hawkish_long_risk_mult") or 0.40)
            hawk_note = f" · 🛡 DXY+TNX↑ (×{vol_risk_mult:.2f})" if vol_risk_mult < 0.999 else ""
            cv_note = " · CarverVol" if sizing_atr_g > atr_val * 1.02 else ""
            score_text = f"V3.5 1W+1D Bull + 5CB ({c5_b_now}/5) + CHOP={chop14_v:.0f}<58 + ExtE20={ext_e20_g:.1f}ATR · BE+PYR1× + Trail5×@4R{hawk_note}{cv_note} · Điểm {signal_score:.0f}"
        elif long_mr_ok and direction in ("BOTH", "LONG"):
            signal_side = "LONG"
            entry_kind = "MR"
            signal_score = round(min(99.9, 80.0 + max(0.0, bull_mr_rsi_th - rsi2_v)), 1)
            stop_loss = round(live_price - 2.5 * atr_val, 4)
            hard_stop = stop_loss
            c_floor_m = float(strat.get("carver_vol_floor_mult") or 0.0)
            atr50_g = _calc_wilder_atr_at(high_s.to_numpy(dtype=float), low_s.to_numpy(dtype=float), close_s.to_numpy(dtype=float), eval_idx, 50) if c_floor_m > 0.0 else 0.0
            sizing_atr_g = max(atr_val, c_floor_m * atr50_g) if c_floor_m > 0.0 else atr_val
            sizing_stop = round(live_price - 2.5 * sizing_atr_g, 4)
            take_profit = 0.0  # BullMR LONG: exit Close>EMA4 / RSI2>75 / 3d (no pyramid, no trail)
            gold_macro = _get_gold_macro_regime_data()
            if gold_macro.get("is_hawkish", False):
                vol_risk_mult = float(strat.get("hawkish_long_risk_mult") or 0.40)
            hawk_note = f" · 🛡 DXY+TNX↑ (×{vol_risk_mult:.2f})" if vol_risk_mult < 0.999 else ""
            score_text = f"V3.5 BullMR LONG: 1W+1D Bull + RSI2={rsi2_v:.1f}<{bull_mr_rsi_th:g} + CRSI={crsi_g_v:.1f}<{bull_mr_crsi_th:g} + IBS={ibs_g_v:.2f}≤{bull_mr_ibs_max:g}{hawk_note} · Thoát EMA4/3d"
        elif short_ok and direction in ("BOTH", "SHORT"):
            signal_side = "SHORT"
            entry_kind = "MR"
            signal_score = round(max(0.0, min(99.9, rsi2_v)), 1)
            stop_loss = round(live_price + 2.5 * atr_val, 4)
            hard_stop = stop_loss
            c_floor_m = float(strat.get("carver_vol_floor_mult") or 0.0)
            atr50_g = _calc_wilder_atr_at(high_s.to_numpy(dtype=float), low_s.to_numpy(dtype=float), close_s.to_numpy(dtype=float), eval_idx, 50) if c_floor_m > 0.0 else 0.0
            sizing_atr_g = max(atr_val, c_floor_m * atr50_g) if c_floor_m > 0.0 else atr_val
            sizing_stop = round(live_price + 2.5 * sizing_atr_g, 4)
            take_profit = 0.0  # BearMR SHORT: exit Close<EMA4 / RSI2<25 / 3d (no pyramid)
            score_text = f"V3.5 BearMR SHORT: 1W+1D Bear + RSI2={rsi2_v:.1f}>{mr_short_th:g} + IBS={ibs_g_v:.2f}≥{short_ibs_min:g} · Thoát EMA4/3d"

    elif strategy_id == "bot_gold_1h_supertrend_tsi":
        # TOP 1B UPGRADED: Keltner/SuperTrend + User's 5 Core Indicators Filter (>= 3/5) + 1D + 1W!
        # Stress-tested 2.4y: 2.5/wk, WR 47.5%, PF 1.34, +57.0%/yr, MaxDD -18.8%, WF 8/10, MC 99.2%!
        kb = bool(kelt_buy_arr[eval_idx]) if kelt_buy_arr is not None else False
        ks = bool(kelt_sell_arr[eval_idx]) if kelt_sell_arr is not None else False
        raw_st_g1 = df["st_trend"].iloc[eval_idx] if "st_trend" in df.columns else np.nan
        raw_st_g0 = df["st_trend"].iloc[eval_idx - 1] if "st_trend" in df.columns and eval_idx > 0 else np.nan
        st_now = int(raw_st_g1) if np.isfinite(float(raw_st_g1)) else 0
        st_prev = int(raw_st_g0) if np.isfinite(float(raw_st_g0)) else 0

        long_ok = htf_bull and htf_wk_bull and (kb or (st_now == 1 and st_prev == -1)) and (c5_b_now >= 3)
        short_ok = htf_bear and htf_wk_bear and (ks or (st_now == -1 and st_prev == 1)) and (c5_s_now >= 3)

        if long_ok and direction in ("BOTH", "LONG"):
            signal_side = "LONG"
            signal_score = _calc_priority_score("LONG")
            stop_loss = round(live_price - 2.0 * atr_val, 4)
            hard_stop = stop_loss
            take_profit = round(live_price + 3.0 * atr_val, 4)  # +1.5R TP1 anchor
            score_text = f"1h Keltner/ST↑ + 5CB ({c5_b_now}/5) + 1D+1W Bull · Điểm {signal_score:.0f}/100"
        elif short_ok and direction in ("BOTH", "SHORT"):
            signal_side = "SHORT"
            signal_score = _calc_priority_score("SHORT")
            stop_loss = round(live_price + 2.0 * atr_val, 4)
            hard_stop = stop_loss
            take_profit = round(live_price - 3.0 * atr_val, 4)
            score_text = f"1h Keltner/ST↓ + 5CB ({c5_s_now}/5) + 1D+1W Bear · Điểm {signal_score:.0f}/100"

    elif strategy_id == "bot_crypto_1d_supertrend":
        ema20 = close_s.ewm(span=20, adjust=False).mean()
        ema50 = close_s.ewm(span=50, adjust=False).mean()
        e20_v = float(ema20.iloc[eval_idx]) if not np.isnan(ema20.iloc[eval_idx]) else eval_close
        prev_e20_v = float(ema20.iloc[eval_idx - 1]) if eval_idx > 0 and not np.isnan(ema20.iloc[eval_idx - 1]) else e20_v
        e50_v = float(ema50.iloc[eval_idx]) if not np.isnan(ema50.iloc[eval_idx]) else eval_close
        raw_st_now = df["st_trend"].iloc[eval_idx] if "st_trend" in df.columns else np.nan
        raw_st_prev = df["st_trend"].iloc[eval_idx - 1] if "st_trend" in df.columns and eval_idx > 0 else np.nan
        st_now = int(raw_st_now) if np.isfinite(float(raw_st_now)) else 0
        st_prev = int(raw_st_prev) if np.isfinite(float(raw_st_prev)) else 0
        btc_reg = _get_btc_regime_data()
        weekly_bull_ok = bool(eval_close > ema140_v)  # 1W HTF EMA20 equivalent
        btc_regime_ok = True if symbol.upper() in ("BTCUSDT", "ETHUSDT") else bool(btc_reg["is_bull"])
        # Upgraded Bear Regime: require BOTH BTC < EMA50 AND BTC SuperTrend == -1 (blocks bull-dip short traps!)
        btc_bear_ok = (not bool(btc_reg["is_bull"])) and (int(btc_reg.get("st_dir", 0)) == -1)

        prev_close_v = float(close_s.iloc[eval_idx - 1]) if eval_idx > 0 else eval_close
        mr_long_th = float(strat.get("mr_long_rsi_th") or 12.0)
        panic_cover_short = False
        climax_lock_long = False

        exit_long_signal = bool(st_now == -1)
        mr_exit_long = bool((eval_idx > 0 and eval_close > prev_close_v) or rsi2_v > 75.0)
        exit_short_signal = bool(st_now == 1)
        profit_protect_long = bool(eval_close < e50_v)
        profit_protect_short = bool(eval_close > e50_v)
        profit_protect_min_r = 0.3
        profit_protect_reason = "PROFIT_PROTECT_EMA50"

        # V2 Institutional: KER10 >= 0.25 + Rob Carver Blended Fast/Slow BTC Vol-Targeting (55%) + Anti-Chase (<= 3.5 ATR)
        ker10_v = _calc_kaufman_er_at(close_s.to_numpy(dtype=float), eval_idx, period=10)
        ker_trend_ok = bool(ker10_v >= 0.25)
        btc_vt = float(strat.get("btc_vol_target") or 0.55)
        btc_eff_vol = max(
            float(btc_reg.get("ann_vol_20", 0.50) or 0.50),
            float(btc_reg.get("ann_vol_10", 0.50) or 0.50),
        )
        vol_risk_mult = max(0.45, btc_vt / btc_eff_vol) if btc_eff_vol > btc_vt else 1.0
        max_ext_atr = float(strat.get("max_long_ext_atr") or 3.5)
        ext_atr = (eval_close - e50_v) / max(atr_val, 1e-9)
        not_overextended = (max_ext_atr <= 0.0) or (ext_atr <= max_ext_atr)

        long_sl_mult = float(strat.get("long_sl_atr_mult") or 2.5)
        short_sl_mult = float(strat.get("short_sl_atr_mult") or 2.0)
        long_min_vol = float(strat.get("long_tr_min_vol_ratio") or 1.0)
        long_vol_ok = (long_min_vol <= 0.0) or (vol_ratio_v >= long_min_vol)

        # V3.5 Institutional Sizing on Crypto:
        # 1) 60D Causal Beta-Normalization vs BTC (`1 / sqrt(max(0.5, beta60))` clamped [0.70, 1.25])
        # 2) Yang-Zhang 20D Gap-Vol Floor (`max(ATR14, 1.25 * C * sigma_yz)` — sizing ONLY, hard SL untouched!)
        beta_tag = ""
        if bool(strat.get("use_btc_beta_norm", False)) and symbol.upper() != "BTCUSDT":
            beta60_c = _calc_btc_beta_60d_at(
                ts_arr, close_s.to_numpy(dtype=float), eval_idx, btc_reg.get("daily_log_rets")
            )
            sizing_mult = max(0.70, min(1.25, 1.0 / math.sqrt(max(0.50, beta60_c))))
            beta_tag = f" + β60={beta60_c:.2f}(×{sizing_mult:.2f})"
        yz_c_px = (
            _calc_yang_zhang_px_at(
                open_s.to_numpy(dtype=float), high_s.to_numpy(dtype=float),
                low_s.to_numpy(dtype=float), close_s.to_numpy(dtype=float),
                eval_idx, win=20, scale=1.25,
            )
            if bool(strat.get("use_yz_vol_floor", False))
            else 0.0
        )
        sizing_atr_c = max(atr_val, yz_c_px) if yz_c_px > 0.0 else atr_val
        yz_tag = " + YZFloor" if sizing_atr_c > atr_val * 1.02 else ""

        if (
            ker_trend_ok
            and not_overextended
            and long_vol_ok
            and st_now == 1
            and st_prev == -1
            and eval_close > e50_v
            and weekly_bull_ok
            and btc_regime_ok
            and direction in ("BOTH", "LONG")
        ):
            signal_side = "LONG"
            entry_kind = "TR"
            atr_pct_c = atr_val / max(eval_close, 1e-9)
            low_atr_pts = max(0.0, min(50.0, 50.0 - atr_pct_c * 500.0))
            signal_score = round(100.0 + low_atr_pts, 1)
            stop_loss = _round_px(live_price - long_sl_mult * atr_val)
            hard_stop = stop_loss
            sizing_stop = _round_px(live_price - long_sl_mult * sizing_atr_c)
            take_profit = 0.0
            score_text = f"V3.5 ST_RAW↑ + Vol×{vol_ratio_v:.2f} + SL{long_sl_mult:g}× + KER={ker10_v:.2f} + Ext={ext_atr:.1f}ATR + VolT×{vol_risk_mult:.2f}{beta_tag}{yz_tag} + 1W↑ + BTC↑ · Điểm {low_atr_pts*2:.0f}/100"
        elif (
            symbol.upper() in _CRYPTO_MR_BLUECHIP_15
            and eval_close > e50_v
            and weekly_bull_ok
            and btc_regime_ok
            and rsi2_v < mr_long_th
            and direction in ("BOTH", "LONG")
        ):
            signal_side = "LONG"
            entry_kind = "MR"
            atr_pct_c = atr_val / max(eval_close, 1e-9)
            low_atr_pts = max(0.0, min(50.0, 50.0 - atr_pct_c * 500.0))
            signal_score = round(min(99.9, 50.0 + low_atr_pts * 0.5 + max(0.0, mr_long_th - rsi2_v)), 1)
            mr_sl_mult = float(strat.get("mr_long_sl_atr_mult") or long_sl_mult)
            stop_loss = _round_px(live_price - mr_sl_mult * atr_val)
            hard_stop = stop_loss
            sizing_stop = _round_px(live_price - mr_sl_mult * sizing_atr_c)
            take_profit = 0.0
            score_text = f"V3.5 Blue-Chip MR: SL{mr_sl_mult:g}× · RSI2={rsi2_v:.1f}<{mr_long_th:g} + Vol×{vol_risk_mult:.2f}{beta_tag}{yz_tag} + EMA50/140 + BTC↑ · Điểm {signal_score:.0f}/100"
        elif (
            ker_trend_ok
            and btc_bear_ok
            and eval_close < e50_v
            and e50_v < ema140_v
            and direction in ("BOTH", "SHORT")
        ):
            # V3.5 Bear SHORT Engine: Equalized SHORT 3.0% + Beta60 + YZ Floor + Tighter SL 2.0x ATR + Limit TP +4R + MFE60%!
            is_st_flip_short = (st_now == -1 and st_prev == 1)
            is_e20_rej_short = (
                st_now == -1
                and eval_idx > 0
                and eval_high >= e20_v
                and eval_close < e20_v
                and prev_close_v >= prev_e20_v
            )
            if is_st_flip_short or is_e20_rej_short:
                signal_side = "SHORT"
                entry_kind = "TR"
                atr_pct_c = atr_val / max(eval_close, 1e-9)
                low_atr_pts = max(0.0, min(50.0, 50.0 - atr_pct_c * 500.0))
                base_prio = 105.0 if is_st_flip_short else 102.0
                signal_score = round(base_prio + low_atr_pts, 1)
                stop_loss = _round_px(live_price + short_sl_mult * atr_val)
                hard_stop = stop_loss
                sizing_stop = _round_px(live_price + short_sl_mult * sizing_atr_c)
                s_htp_r = float(strat.get("short_hard_tp_r") or 0.0)
                raw_s_tp = (live_price - s_htp_r * short_sl_mult * atr_val) if s_htp_r > 0.0 else 0.0
                take_profit = _round_px(raw_s_tp) if raw_s_tp > 0.0 else 0.0
                tag_s = "Bear ST_RAW↓" if is_st_flip_short else "Bear EMA20 Reject↓"
                tp_tag_s = f" + TP{s_htp_r:g}R/MFE60%" if s_htp_r > 0.0 else ""
                score_text = f"V3.5 {tag_s} + SL{short_sl_mult:g}×{tp_tag_s} + ShPYR0.5× + KER={ker10_v:.2f} + Vol×{vol_risk_mult:.2f}{beta_tag}{yz_tag} + BTC<50/ST↓ · Điểm {low_atr_pts*2:.0f}/100"

    elif strategy_id == "bot_crypto_4h1d_2way":
        ma100 = close_s.rolling(100, min_periods=50).mean()
        ma100_v = float(ma100.iloc[eval_idx]) if not np.isnan(ma100.iloc[eval_idx]) else eval_close
        obv_b = bool(obv_buy_arr[eval_idx]) if obv_buy_arr is not None else False
        obv_s = bool(obv_sell_arr[eval_idx]) if obv_sell_arr is not None else False
        z_b = bool(z_buy_arr[eval_idx]) if z_buy_arr is not None else (z_val <= -1.5)
        z_s = bool(z_sell_arr[eval_idx]) if z_sell_arr is not None else (z_val >= 1.5)

        long_ok = htf_bull and (eval_close > ma100_v) and obv_b and z_b
        short_ok = htf_bear and (eval_close < ma100_v) and obv_s and z_s

        exit_long_signal = bool(z_val >= 1.5)
        exit_short_signal = bool(z_val <= -1.5)

        if long_ok and direction in ("BOTH", "LONG"):
            signal_side = "LONG"
            stop_loss = _round_px(live_price - 2.5 * atr_val)
            hard_stop = _round_px(live_price - 4.0 * atr_val)
            take_profit = 0.0
            score_text = f"1D Bull + MA100↑ + OBV↑ + Z={z_val:.2f}"
        elif short_ok and direction in ("BOTH", "SHORT"):
            signal_side = "SHORT"
            stop_loss = _round_px(live_price + 2.5 * atr_val)
            hard_stop = _round_px(live_price + 4.0 * atr_val)
            take_profit = 0.0
            score_text = f"1D Bear + MA100↓ + OBV↓ + Z={z_val:.2f}"

    elif strategy_id == "us_mega15_1d_rsi2":
        ema4_s = close_s.ewm(span=4, adjust=False).mean()
        ema4_v = float(ema4_s.iloc[eval_idx]) if not np.isnan(ema4_s.iloc[eval_idx]) else eval_close
        ema50 = close_s.ewm(span=50, adjust=False).mean()
        ma200 = close_s.rolling(200, min_periods=100).mean()
        h252_s = high_s.rolling(252, min_periods=100).max()
        ema50_raw = float(ema50.iloc[eval_idx])
        ema50_v = ema50_raw if np.isfinite(ema50_raw) else eval_close
        ma200_v = float(ma200.iloc[eval_idx]) if not np.isnan(ma200.iloc[eval_idx]) else eval_close
        h252_raw = float(h252_s.iloc[eval_idx]) if not np.isnan(h252_s.iloc[eval_idx]) else eval_close
        h252_v = h252_raw if h252_raw > 0 else max(eval_close, 1e-6)
        near_52w_ratio = max(0.0, min(1.0, eval_close / h252_v))

        # V2 Institutional: Close > EMA50 + SPY EMA50 Rising (5D) + Moreira-Muir SPY Vol-Targeting (16%)
        # + Optional Structural Death-Cross Core Index SHORT (QQQ/SPY/IWM) when account direction == BOTH!
        spy_reg = _get_spy_regime_data()
        spy_vt = float(strat.get("spy_vol_target") or 0.16)
        spy_vol = float(spy_reg.get("ann_vol_20", 0.14) or 0.14)
        vol_risk_mult = max(0.45, spy_vt / spy_vol) if (spy_vt > 0.0 and spy_vol > spy_vt) else 1.0

        crsi_v = _calc_connors_rsi_at(close_s.to_numpy(dtype=float), eval_idx)
        wilder_adx_u = _calc_wilder_adx_at(
            high_s.to_numpy(dtype=float), low_s.to_numpy(dtype=float), close_s.to_numpy(dtype=float), eval_idx, period=14
        )
        atr_pct_u = atr_val / max(eval_close, 1e-9)
        min_wadx_u = float(strat.get("long_min_wilder_adx") or 22.0)
        max_atrp_u = float(strat.get("long_max_atr_pct") or 0.05)
        us_entry_qual_ok = (
            (min_wadx_u <= 0.0 or wilder_adx_u >= min_wadx_u)
            and (max_atrp_u <= 0.0 or atr_pct_u <= max_atrp_u)
        )
        # V3.3 Exit Pro (Larry Williams Parameter-Free Price-Action Exit: Close > High[t-1]!)
        # 6Y Exness-104 LIVE $771: +37.1%->+43.2%/yr, MaxDD -19.5%->-17.6%, PF 2.38->2.55, Calmar 1.90->2.45, Sharpe 1.72->1.88!
        prev_high_u = float(high_s.iloc[eval_idx - 1]) if eval_idx > 0 else eval_close
        us_exit_mode = str(strat.get("long_exit_mode") or "PREV_HIGH").upper()
        if us_exit_mode == "PREV_HIGH":
            exit_long_signal = bool(eval_idx > 0 and eval_close > prev_high_u)
        else:
            exit_long_signal = bool(eval_close > ema4_v or rsi2_v > 75.0)
        mr_exit_long = exit_long_signal
        exit_short_signal = bool(not spy_reg.get("is_death_cross", False))

        uptrend_ok = bool(
            symbol.upper() != "SPY"
            and eval_close > ma200_v
            and ema50_v > ma200_v
            and eval_close > ema50_v
            and spy_reg.get("is_bull", False)
            and spy_reg.get("ema50_up", True)
        )
        above_ema50 = bool(eval_close > ema50_v) if (eval_idx >= 200 and not np.isnan(ma200.iloc[eval_idx])) else None
        if uptrend_ok and us_entry_qual_ok and rsi2_v < 20.0 and crsi_v < 18.0 and cmf_v > 0.0 and direction in ("BOTH", "LONG"):
            signal_side = "LONG"
            entry_kind = "MR"
            signal_score = round(near_52w_ratio * 100.0, 2)
            # V3.5 Institutional US Sizing:
            # 1) Scale-neutral Yang-Zhang 50/50 Gap-Vol Blend (`1.40*C*sigma_yz` median==1.00*ATR14) for sizing ONLY
            # 2) Marcos Lopez de Prado Continuous Meta-Bet-Sizing (`±30%` across 5 orthogonal signal features)
            yz_u_px = (
                _calc_yang_zhang_px_at(
                    open_s.to_numpy(dtype=float), high_s.to_numpy(dtype=float),
                    low_s.to_numpy(dtype=float), close_s.to_numpy(dtype=float),
                    eval_idx, win=20, scale=1.40,
                )
                if bool(strat.get("use_yz_vol_blend", False))
                else 0.0
            )
            sizing_atr_u = (0.50 * atr_val + 0.50 * yz_u_px) if yz_u_px > 0.0 else atr_val
            prado_amp = float(strat.get("prado_meta_amp") or 0.0)
            if prado_amp > 0.0:
                z_rsi = max(-2.0, min(2.0, (11.0 - rsi2_v) / 5.0))
                z_crsi = max(-2.0, min(2.0, (11.0 - crsi_v) / 5.0))
                z_adx = max(-2.0, min(2.0, (wilder_adx_u - 28.0) / 8.0))
                z_cmf = max(-2.0, min(2.0, (cmf_v - 0.10) / 0.08))
                z_nh = max(-2.0, min(2.0, (near_52w_ratio - 0.85) / 0.10))
                z_avg = (z_rsi + z_crsi + z_adx + z_cmf + z_nh) / 5.0
                sizing_mult = max(1.0 - prado_amp, min(1.0 + prado_amp, 1.0 + prado_amp * math.tanh(z_avg)))
            sizing_stop = round(live_price - 2.5 * sizing_atr_u, 2)
            hard_stop = round(live_price - 4.5 * atr_val, 2)
            stop_loss = hard_stop
            take_profit = 0.0
            meta_tag_u = f" · Meta×{sizing_mult:.2f}" if prado_amp > 0.0 else ""
            score_text = f"V3.5 US120 >EMA50 + ADX={wilder_adx_u:.1f}≥{min_wadx_u:g} + ATR={atr_pct_u*100:.1f}%≤{max_atrp_u*100:g}% + Thoát >High[-1]{meta_tag_u} · RSI2={rsi2_v:.1f}<20 + CRSI={crsi_v:.1f}<18 + CMF={cmf_v:+.2f} + Đỉnh52W={near_52w_ratio*100:.1f}%"
        elif (
            spy_reg.get("is_death_cross", False)
            and (not spy_reg.get("is_bull", True))
            and symbol.upper() in ("QQQ", "SPY", "IWM")
            and direction in ("BOTH", "SHORT")
        ):
            raw_st_u = df["st_trend"].iloc[eval_idx] if "st_trend" in df.columns else np.nan
            st_u_now = int(raw_st_u) if np.isfinite(float(raw_st_u)) else 0
            ker10_u = _calc_kaufman_er_at(close_s.to_numpy(dtype=float), eval_idx, period=10)
            if st_u_now == -1 and eval_close < ema50_v and ker10_u >= 0.25:
                signal_side = "SHORT"
                entry_kind = "TR"
                signal_score = 120.0
                sizing_stop = round(live_price + 2.5 * atr_val, 2)
                hard_stop = sizing_stop
                stop_loss = sizing_stop
                take_profit = 0.0
                score_text = f"V2 Death-Cross Bear Core SHORT ({symbol.upper()}): ST↓ + <EMA50 + KER={ker10_u:.2f} + Vol×{vol_risk_mult:.2f} · Trail 3×ATR"

    elif strategy_id == "vn_sniper_1d":
        # TOP 4 V3.6 VN Bắn Tỉa (49 mã 6Y 2021-2026, T+2.5, 0% Margin):
        # Vào: VNI>MA50 + 5CB(20p >=3/5) + MA100 + OBV + Z-Score <= -1.5
        # Thoát V3.6: Bỏ chốt non EMA20/MACD & bỏ trần TP +20% -> Hòa vốn @+5% (+0.5%) + Chandelier Trail 2.0xATR + SL đóng cửa -7%
        # (CAGR +2.5% -> +13.1%/yr, PF 1.50 -> 3.68 [IS 3.68 / OOS 3.67], Calmar 1.19, Sharpe 1.53, DD -11.0%)
        ma100 = close_s.rolling(100, min_periods=50).mean()
        ma100_ok = bool(not np.isnan(ma100.iloc[eval_idx]) and eval_close > float(ma100.iloc[eval_idx]))
        _, vni_status = get_vni_regime_data()
        vni_ok = bool(vni_status.get("is_bullish", True))
        obv_b = bool(obv_buy_arr[eval_idx]) if obv_buy_arr is not None else False
        z_b = bool(z_buy_arr[eval_idx]) if z_buy_arr is not None else (z_val <= -1.5)
        exit_long_signal = False
        if ma100_ok and vni_ok and (c5_b20_max >= 3) and obv_b and z_b and direction in ("BOTH", "LONG"):
            signal_side = "LONG"
            stop_loss = round(live_price * 0.93, 2)
            hard_stop = 0.0  # EOD Close SL -7% & Chandelier 2.0xATR after T+2.5 (avoid intrabar wick shakeout)
            sizing_stop = stop_loss
            take_profit = 0.0  # No +20% cap: ride VN super-waves with BE@+5% + Chandelier 2.0xATR!
            score_text = f"V3.6 Bắn Tỉa 5CB ({c5_b20_max}/5 trong 20p) + VNI↑ + MA100↑ + OBV↑ + Z={z_val:.2f} · BE@+5% + Chand 2×ATR"

    # Previous bar close & liquidity/volume stats (for accurate 1D % change & VN screener quality filters)
    prev_close = float(close_s.iloc[live_idx - 1]) if live_idx >= 1 and np.isfinite(close_s.iloc[live_idx - 1]) else eval_close
    vol_s = pd.to_numeric(df["volume"], errors="coerce").fillna(0.0) if "volume" in df.columns else pd.Series(np.zeros(len(df)))
    tail20_vol = vol_s.iloc[max(0, live_idx - 19):live_idx + 1]
    avg_vol20 = float(tail20_vol.mean()) if len(tail20_vol) > 0 else 0.0
    cur_vol = float(vol_s.iloc[live_idx]) if len(vol_s) > live_idx else 0.0
    vol_ratio = round(cur_vol / avg_vol20, 2) if avg_vol20 > 0 else 1.0
    active_days_20 = int((tail20_vol > 0).sum()) if len(tail20_vol) > 0 else 0
    vn_px_mult = 1000.0 if (mkt == "VN_STOCK" and live_price < 500.0) else 1.0
    tail20_close = close_s.iloc[max(0, live_idx - 19):live_idx + 1]
    avg_val_bn = float((tail20_close * vn_px_mult * tail20_vol).mean() / 1e9) if len(tail20_vol) > 0 else 0.0
    adx_val_out = float(df["adx"].iloc[eval_idx]) if ("adx" in df.columns and np.isfinite(df["adx"].iloc[eval_idx])) else 0.0

    return {
        "symbol": symbol,
        "origin": origin,
        "eval_bar_ts": eval_bar_ts,
        "eval_bar_close_ms": eval_bar_close_ms,
        "live_bar_ts": live_bar_ts,
        "live_price": live_price,
        "prev_close": prev_close,
        "eval_close": eval_close,
        "eval_high": eval_high,
        "eval_low": eval_low,
        "avg_vol20": round(avg_vol20, 2),
        "vol_ratio": vol_ratio,
        "avg_val_bn": round(avg_val_bn, 3),
        "active_days_20": active_days_20,
        "adx": round(adx_val_out, 2),
        "atr": atr_val,
        "bar_range_atr": round(float(bar_range_atr), 2),
        "zscore": round(z_val, 2),
        "htf_bull": htf_bull,
        "htf_bear": htf_bear,
        "signal_side": signal_side,
        "entry_kind": entry_kind,
        "exit_long_signal": exit_long_signal,
        "mr_exit_long": mr_exit_long,
        "exit_short_signal": exit_short_signal,
        "profit_protect_long": profit_protect_long,
        "profit_protect_short": profit_protect_short,
        "profit_protect_min_r": profit_protect_min_r,
        "profit_protect_min_pct": profit_protect_min_pct,
        "profit_protect_reason": profit_protect_reason,
        "vol_risk_mult": round(float(vol_risk_mult), 4),
        "sizing_mult": round(float(sizing_mult), 4),
        "above_ema50": above_ema50,
        "panic_cover_short": panic_cover_short,
        "climax_lock_long": climax_lock_long,
        "stop_loss": stop_loss,
        "hard_stop": hard_stop,
        "sizing_stop": sizing_stop,
        "take_profit": take_profit,
        "funding_rate_8h": strat["default_funding_8h"],
        "score_text": score_text,
        "signal_score": float(signal_score),
        "data_origin": str(origin or ""),
    }


def _strat_side_exit_cfg(strat_cfg: Dict[str, Any], side_str: str) -> tuple[float, float, float, float, float, bool]:
    """Return side-specific (tp1_r, tp1_frac, tp2_r, tp2_frac, trail_atr_mult, trail_after_partial_only)."""
    is_s = str(side_str).upper() == "SHORT"
    p1_r = float((strat_cfg.get("short_partial_tp_r") if is_s else None) or strat_cfg.get("partial_tp_r") or 0.0)
    p1_frac = float((strat_cfg.get("short_partial_frac") if is_s else None) or strat_cfg.get("partial_frac") or 0.5)
    p2_r = float((strat_cfg.get("short_partial_tp2_r") if is_s else None) or (0.0 if is_s else strat_cfg.get("partial_tp2_r") or 0.0))
    p2_frac = float((strat_cfg.get("short_partial_tp2_frac") if is_s else None) or (0.0 if is_s else strat_cfg.get("partial_tp2_frac") or 0.0))
    tr_m = float((strat_cfg.get("short_trail_atr_mult") if is_s else None) or strat_cfg.get("trail_atr_mult") or 0.0)
    if is_s and "short_trail_after_partial_only" in strat_cfg:
        tr_after = bool(strat_cfg.get("short_trail_after_partial_only"))
    else:
        tr_after = bool(strat_cfg.get("trail_after_partial_only", False))
    return p1_r, p1_frac, p2_r, p2_frac, tr_m, tr_after


def _is_live_binance_account(account: Dict[str, Any], symbol: str = "") -> bool:
    mode = str(account.get("mode") or "").upper()
    ex = str(account.get("exchange") or "").upper()
    if mode not in ("TESTNET", "LIVE") or "BINANCE" not in ex:
        return False
    if symbol and not bot_binance.is_binance_futures_symbol(symbol):
        return False
    return bool(account.get("credentials", {}).get("configured"))


def _is_mt5_bridge_account(account: Dict[str, Any]) -> bool:
    mode = str(account.get("mode") or "").upper()
    ex = str(account.get("exchange") or "").upper()
    if mode not in ("TESTNET", "LIVE") or "BINANCE" in ex:
        return False
    return bool((account.get("mt5_bridge") or {}).get("configured"))


def _format_lot_hint_for_market(symbol: str, qty: float, market: str) -> str:
    m = str(market or "").upper()
    if m in ("GOLD", "FOREX", "US_STOCK", "US_STOCKS"):
        return bot_mt5_bridge.compute_mt5_lots(symbol, qty, m)["lot_hint"]
    return ""


def _calc_slippage_bps(side: str, action: str, expected_price: float, fill_price: float) -> float:
    """Signed adverse slippage in basis points (+ = worse fill, - = price improvement)."""
    exp_p = float(expected_price or 0.0)
    fil_p = float(fill_price or 0.0)
    if exp_p <= 0 or fil_p <= 0:
        return 0.0
    is_long = str(side or "").upper() == "LONG"
    act = str(action or "").upper()
    is_buy = (act in ("OPEN", "PYRAMID_ADD") and is_long) or (act in ("CLOSE", "PARTIAL_TP", "PARTIAL_TP1", "PARTIAL_TP2") and not is_long)
    raw = ((fil_p - exp_p) / exp_p) * 10000.0 if is_buy else ((exp_p - fil_p) / exp_p) * 10000.0
    return round(max(-500.0, min(500.0, raw)), 2)


def _close_position_internal(
    account: Dict[str, Any],
    pos: Dict[str, Any],
    exit_price: float,
    reason: str,
    bar_ts_for_cooldown: Optional[int] = None,
    skip_exchange_close: bool = False,
    override_realized_pnl: Optional[float] = None,
    override_exit_fee: Optional[float] = None,
) -> Dict[str, Any]:
    expected_close_price = float(exit_price or 0.0)
    if (not skip_exchange_close) and _is_live_binance_account(account, pos["symbol"]):
        ex_res = bot_binance.close_futures_position(
            account["id"], account["mode"], pos["symbol"], pos["side"], float(pos["qty"])
        )
        if (not ex_res.get("ok")) and str(reason).upper() != "PANIC_CLOSE_ALL":
            err_msg = str(ex_res.get("error") or "Binance close failed")
            append_audit_log(
                user_id=account["user_id"],
                account_id=account["id"],
                event_type="EXCHANGE_CLOSE_FAILED",
                severity="CRITICAL",
                summary=f"Chưa đóng được vị thế {pos['side']} {pos['symbol']} trên Binance ({err_msg}) — giữ nguyên trạng thái OPEN trong DB để thử lại!",
            )
            notify_security_event(
                account["user_id"],
                f"🚨 LỖI ĐÓNG LỆNH BINANCE · {pos['symbol']}",
                f"Lý do: {reason}\nLỗi sàn: {err_msg}\nBot vẫn giữ vị thế OPEN để thử đóng lại nhịp sau — bạn nên kiểm tra app Binance nếu khẩn cấp!",
            )
            return {
                "position_id": pos["id"],
                "symbol": pos["symbol"],
                "side": pos["side"],
                "exchange_close_failed": True,
                "error": err_msg,
                "realized_pnl_usd": 0.0,
                "realized_pnl_pct": 0.0,
                "reason": reason,
            }
        if ex_res.get("ok") and float(ex_res.get("fill_price") or 0.0) > 0:
            exit_price = float(ex_res["fill_price"])
    elif (not skip_exchange_close) and _is_mt5_bridge_account(account):
        cancel_pending_mt5_commands_for_position(account["id"], pos["id"])
        enqueue_mt5_command(
            account_id=account["id"],
            action="CLOSE",
            symbol=pos["symbol"],
            side=pos["side"],
            position_id=pos["id"],
        )

    strat = STRATEGY_CATALOG.get(account["strategy"], STRATEGY_CATALOG["bot_gold_4h1d_keltner"])
    fee_rate = strat["fee_taker"] if any(k in reason.upper() for k in ("HARD", "PANIC", "SL", "TRAIL")) else strat["fee_maker"]
    qty = float(pos["qty"])
    entry_price = float(pos["entry_price"])
    margin = max(float(pos["margin_usd"]), 1e-6)
    notional_exit = abs(qty * exit_price)
    exit_fee = float(override_exit_fee) if override_exit_fee is not None else (notional_exit * fee_rate)
    total_fee = float(pos.get("fee_paid_usd") or 0.0) + exit_fee
    funding = float(pos.get("funding_paid_usd") or 0.0)

    if override_realized_pnl is not None:
        net_pnl = float(override_realized_pnl) - exit_fee
    else:
        if pos["side"].upper() == "LONG":
            gross_pnl = (exit_price - entry_price) * qty
        else:
            gross_pnl = (entry_price - exit_price) * qty
        net_pnl = gross_pnl - total_fee - funding
        # Isolated margin loss cannot exceed margin
        if net_pnl < -margin:
            net_pnl = -margin
    prior_partial = float(pos.get("realized_partial_usd") or 0.0)
    total_trade_pnl = net_pnl + prior_partial
    strat_close = STRATEGY_CATALOG.get(pos.get("strategy", ""), STRATEGY_CATALOG["bot_gold_4h1d_keltner"])
    _, p1_f_c, p2_r_c, p2_f_c, _, _ = _strat_side_exit_cfg(strat_close, pos["side"])
    rem_frac_c = 1.0
    if bool(pos.get("partial_tp2_done")) and float(pos.get("partial_tp2_price") or 0.0) > 0:
        rem_frac_c = max(0.05, 1.0 - p1_f_c - p2_f_c)
    elif bool(pos.get("partial_tp_done")):
        rem_frac_c = max(0.1, 1.0 - p1_f_c)
    orig_margin = margin / rem_frac_c
    net_pnl_pct = (total_trade_pnl / max(orig_margin, 1e-6)) * 100.0
    now = _utc_iso()

    with db_conn() as conn:
        conn.execute(
            """
            UPDATE bot_positions
            SET status = 'CLOSED', current_price = ?, exit_price = ?, exit_reason = ?,
                fee_paid_usd = ?, unrealized_pnl_usd = 0.0, unrealized_pnl_pct = 0.0,
                realized_pnl_usd = ?, realized_pnl_pct = ?, closed_at = ?
            WHERE id = ?
            """,
            (exit_price, exit_price, reason, round(total_fee, 4), round(total_trade_pnl, 2), round(net_pnl_pct, 2), now, pos["id"]),
        )
        close_slip_bps = _calc_slippage_bps(pos["side"], "CLOSE", expected_close_price, exit_price)
        conn.execute(
            """
            INSERT INTO bot_orders (id, account_id, position_id, symbol, side, action, order_type, mode, price, expected_price, slippage_bps, qty, notional_usd, fee_usd, reason, created_at)
            VALUES (?, ?, ?, ?, ?, 'CLOSE', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                account["id"],
                pos["id"],
                pos["symbol"],
                pos["side"],
                "MARKET" if any(k in reason.upper() for k in ("PANIC", "HARD", "SL")) else account["order_type"],
                account["mode"],
                exit_price,
                round(expected_close_price, 6),
                close_slip_bps,
                qty,
                round(notional_exit, 2),
                round(exit_fee, 4),
                reason,
                now,
            ),
        )
        row = conn.execute("SELECT equity_usd, peak_equity_usd FROM bot_accounts WHERE id = ?", (account["id"],)).fetchone()
        new_eq = max(0.0, float(row["equity_usd"]) + net_pnl)
        new_peak = max(float(row["peak_equity_usd"]), new_eq)
        conn.execute(
            "UPDATE bot_accounts SET equity_usd = ?, peak_equity_usd = ?, updated_at = ? WHERE id = ?",
            (round(new_eq, 2), round(new_peak, 2), now, account["id"]),
        )

    # FIXED BUG #2: Set persistent SL Cooldown in bot_bar_locks to prevent immediate Re-entry Loop!
    cd_bars = int(account.get("cooldown_bars") or 0)
    if cd_bars > 0 and total_trade_pnl < 0 and any(k in reason.upper() for k in ("SL", "STOP", "TRAIL")):
        base_ts = int(bar_ts_for_cooldown or int(_utc_now().timestamp() * 1000))
        cd_until = base_ts + cd_bars * int(strat["bar_ms"])
        _update_bar_lock(account["id"], pos["symbol"], cooldown_until_ts=cd_until)

    notify_trade_execution(
        user_id=account["user_id"],
        account_name=account["name"],
        mode=account["mode"],
        action="CLOSE",
        symbol=pos["symbol"],
        side=pos["side"],
        price=exit_price,
        qty=qty,
        leverage=float(pos["leverage"]),
        pnl_usd=total_trade_pnl,
        pnl_pct=net_pnl_pct,
        reason=reason,
        lot_hint=_format_lot_hint_for_market(pos["symbol"], qty, strat.get("market", "")),
    )
    return {
        "position_id": pos["id"],
        "symbol": pos["symbol"],
        "side": pos["side"],
        "exit_price": exit_price,
        "realized_pnl_usd": round(total_trade_pnl, 2),
        "realized_pnl_pct": round(net_pnl_pct, 2),
        "reason": reason,
    }


def close_position_manual(user_id: str, position_id: str, reason: str = "Đóng lệnh thủ công") -> Optional[Dict[str, Any]]:
    init_bot_db()
    acquired = _CYCLE_RUN_LOCK.acquire(timeout=5.0)
    try:
        with db_conn() as conn:
            row = conn.execute(
                """
                SELECT p.*, a.user_id AS owner_id
                FROM bot_positions p
                JOIN bot_accounts a ON a.id = p.account_id
                WHERE p.id = ? AND a.user_id = ? AND p.status = 'OPEN'
                """,
                (position_id, user_id),
            ).fetchone()
        if not row:
            return None
        pos = dict(row)
        account = get_account(pos["account_id"], user_id)
        if not account:
            return None
        live_price = float(pos["current_price"] or pos["entry_price"])
        try:
            eval_res = _evaluate_symbol_live(pos["symbol"], account["strategy"], account["direction"])
            if eval_res and eval_res.get("live_price", 0) > 0:
                live_price = float(eval_res["live_price"])
        except Exception:
            pass
        closed = _close_position_internal(account, pos, live_price, reason)
        if closed.get("exchange_close_failed"):
            append_audit_log(
                user_id=user_id,
                account_id=account["id"],
                event_type="MANUAL_CLOSE_FAILED",
                severity="CRITICAL",
                summary=f"Đóng lệnh tay THẤT BẠI trên sàn {pos['side']} {pos['symbol']}: {closed.get('error', 'unknown')}",
                detail=closed,
            )
        else:
            append_audit_log(
                user_id=user_id,
                account_id=account["id"],
                event_type="MANUAL_CLOSE_POSITION",
                severity="WARN",
                summary=f"Đóng lệnh tay {pos['side']} {pos['symbol']} @ {live_price:,.4f} ({closed['realized_pnl_usd']:+.2f}$)",
                detail=closed,
            )
        return closed
    finally:
        if acquired:
            _CYCLE_RUN_LOCK.release()


def panic_close_accounts(user_id: str, account_id: Optional[str] = None, ip_address: str = "") -> Dict[str, Any]:
    init_bot_db()
    acquired = _CYCLE_RUN_LOCK.acquire(timeout=3.0)
    try:
        accounts = [get_account(account_id, user_id)] if account_id else list_accounts(user_id)
        accounts = [a for a in accounts if a is not None]
        closed_list = []
        panic_errors: List[str] = []

        for acct in accounts:
            with db_conn() as conn:
                open_rows = conn.execute(
                    "SELECT * FROM bot_positions WHERE account_id = ? AND status = 'OPEN'",
                    (acct["id"],),
                ).fetchall()
            for r in open_rows:
                pos = dict(r)
                exit_p = float(pos["current_price"] or pos["entry_price"])
                closed_list.append(_close_position_internal(acct, pos, exit_p, "PANIC_CLOSE_ALL"))

            exchange_panic_err = ""
            if _is_live_binance_account(acct):
                pan_res = bot_binance.panic_close_all_on_exchange(acct["id"], acct["mode"])
                if not pan_res.get("ok"):
                    exchange_panic_err = str(pan_res.get("error") or "Không đóng hết được trên Binance!")
            elif _is_mt5_bridge_account(acct):
                enqueue_mt5_command(account_id=acct["id"], action="PANIC_CLOSE_ALL", symbol="ALL")

            with db_conn() as conn:
                conn.execute(
                    """
                    UPDATE bot_accounts
                    SET mode = 'ALERT_ONLY', is_locked = 1, is_paused = 1,
                        circuit_breaker_reason = 'PANIC CLOSE ALL kích hoạt bởi chủ tài khoản',
                        updated_at = ?
                    WHERE id = ? AND user_id = ?
                    """,
                    (_utc_iso(), acct["id"], user_id),
                )
            if exchange_panic_err:
                panic_errors.append(f"{acct['name']}: {exchange_panic_err}")
                append_audit_log(
                    user_id=user_id,
                    account_id=acct["id"],
                    event_type="PANIC_CLOSE_EXCHANGE_ERROR",
                    severity="CRITICAL",
                    ip_address=ip_address,
                    summary=f"PANIC CLOSE LỖI TRÊN SÀN BINANCE ({acct['name']}): {exchange_panic_err} — hãy mở app Binance đóng tay NGAY!",
                )
                notify_security_event(
                    user_id,
                    f"🚨 PANIC CLOSE CHƯA ĐÓNG HẾT TRÊN BINANCE · {acct['name']}",
                    f"Lỗi: {exchange_panic_err}\nHãy mở app Binance Futures kiểm tra & đóng thủ công NGAY!",
                    ip_address=ip_address,
                )

        summary = f"🚨 PANIC CLOSE ALL: Đã đóng {len(closed_list)} vị thế và khóa {len(accounts)} tài khoản về ALERT_ONLY."
        if panic_errors:
            summary += f" ⚠️ CẢNH BÁO LỖI SÀN: {'; '.join(panic_errors)} — mở app Binance đóng tay NGAY!"
        append_audit_log(
            user_id=user_id,
            account_id=account_id or "",
            event_type="PANIC_CLOSE_ALL",
            severity="CRITICAL",
            ip_address=ip_address,
            summary=summary,
            detail={"closed_count": len(closed_list), "locked_accounts": [a["id"] for a in accounts], "exchange_errors": panic_errors},
        )
        notify_security_event(user_id, "🚨 PANIC CLOSE ALL ĐÃ KÍCH HOẠT", summary, ip_address=ip_address)
        return {
            "closed_positions": closed_list,
            "closed_count": len(closed_list),
            "locked_accounts_count": len(accounts),
            "exchange_errors": panic_errors,
            "message": summary,
        }
    finally:
        if acquired:
            _CYCLE_RUN_LOCK.release()


def _check_and_apply_circuit_breakers(account: Dict[str, Any], live_equity: float) -> Optional[str]:
    today = _today_utc()
    daily_date = account.get("daily_date") or today
    raw_cap = float(account.get("capital_usd") if account.get("capital_usd") is not None else 0.0)
    raw_daily = account.get("daily_start_equity_usd")
    raw_peak = account.get("peak_equity_usd")
    daily_start = float(raw_daily) if raw_daily is not None else raw_cap
    peak_eq = max(float(raw_peak) if raw_peak is not None else raw_cap, live_equity)

    if daily_date != today:
        daily_start = live_equity
        with db_conn() as conn:
            conn.execute(
                "UPDATE bot_accounts SET daily_date = ?, daily_start_equity_usd = ?, peak_equity_usd = ? WHERE id = ?",
                (today, round(daily_start, 2), round(peak_eq, 2), account["id"]),
            )
    elif raw_peak is None or peak_eq > float(raw_peak) + 0.005:
        with db_conn() as conn:
            conn.execute("UPDATE bot_accounts SET peak_equity_usd = ? WHERE id = ?", (round(peak_eq, 2), account["id"]))

    # Never trigger false -100% Daily Loss / Max DD on an unfunded ($0 / <$10) exchange wallet!
    if live_equity < 10.0 and raw_cap < 10.0:
        return None
    daily_loss_pct = ((daily_start - live_equity) / daily_start) * 100.0 if daily_start >= 10.0 else 0.0
    dd_pct = ((peak_eq - live_equity) / peak_eq) * 100.0 if peak_eq >= 10.0 else 0.0

    reason = None
    if daily_loss_pct >= float(account.get("daily_max_loss_pct") or 5.0):
        reason = f"Ngắt mạch Lỗ Ngày -{daily_loss_pct:.2f}% (ngưỡng -{account['daily_max_loss_pct']}%)"
    elif dd_pct >= float(account.get("max_dd_pct") or 18.0):
        reason = f"Ngắt mạch Max Drawdown -{dd_pct:.2f}% (ngưỡng -{account['max_dd_pct']}%)"

    if reason and account["mode"] != "ALERT_ONLY":
        with db_conn() as conn:
            conn.execute(
                "UPDATE bot_accounts SET mode = 'ALERT_ONLY', is_paused = 1, circuit_breaker_reason = ?, updated_at = ? WHERE id = ?",
                (reason, _utc_iso(), account["id"]),
            )
        append_audit_log(
            user_id=account["user_id"],
            account_id=account["id"],
            event_type="CIRCUIT_BREAKER_TRIGGERED",
            severity="CRITICAL",
            summary=f"{account['name']}: {reason} → Đã chuyển sang ALERT_ONLY (vẫn gửi tín hiệu Telegram).",
        )
        notify_security_event(
            account["user_id"],
            f"🛑 NGẮT MẠCH BẢO VỆ · {account['name']}",
            f"{reason}\nBot đã tự động chuyển tài khoản sang ALERT_ONLY (không mở lệnh mới, vẫn gửi tín hiệu).",
        )
    return reason


def _resolve_effective_side_risk(strat: Dict[str, Any], sig_side: str, risk_pct: float) -> float:
    """
    Computes effective per-trade Risk % for LONG vs SHORT cleanly across strategies:
    - Crypto V3.5 (`short_risk_delta_pct=0.0`, `short_risk_pct=3.0`): equalized SHORT = LONG (capped <= 3.0% if fixed).
    - US Stocks (`short_risk_pct=1.8`): caps rare Death-Cross Index SHORT at 1.8%.
    - Gold: symmetric LONG/SHORT risk_pct.
    """
    r = max(0.25, float(risk_pct or 2.0))
    if str(sig_side or "").upper() != "SHORT":
        return r
    delta = float(strat.get("short_risk_delta_pct") or 0.0)
    if delta > 0.0:
        return max(0.5, round(r - delta, 4))
    fixed_s = float(strat.get("short_risk_pct") or 0.0)
    if fixed_s > 0.0:
        return min(r, fixed_s)
    return r


def _resolve_same_side_open_risk_cap(strat: Dict[str, Any], risk_pct: float) -> float:
    """
    Computes same-side un-hedged open-risk heat cap (% of equity):
    - Scales dynamically on Crypto (`scale_open_risk_with_risk=True`) so exactly 3 un-hedged slots fit
      before requiring a BE-Lock to unlock slot #4: R2.5% -> 8.0%, R3.0% -> 10.0%, R3.5% -> 12.0% (capped 14.0%).
    """
    base_cap = float(strat.get("max_same_side_open_risk_pct") or 0.0)
    if base_cap <= 0.0:
        return 0.0
    if bool(strat.get("scale_open_risk_with_risk", False)):
        r = max(0.25, float(risk_pct or 2.5))
        return min(14.0, round(max(r * 3.2, r * 4.0 - 2.0), 1))
    return base_cap


def compute_risk_sized_order(
    equity: float,
    entry_price: float,
    stop_loss: float,
    risk_per_trade_pct: float,
    max_leverage: float,
    max_slots: int,
    existing_total_notional: float,
    vol_scale: float = 1.0,
    slot_notional_mult: float = 1.5,
    sizing_mult: float = 1.0,
    port_equity_cap: Optional[float] = None,
) -> Tuple[float, float, float, float]:
    """
    V3.5 Institutional Volatility-Adjusted Risk Sizing (Hedge-Fund Standard):
    - `vol_scale` [0.35..1.0]: Defensive macro/volatility targeting (BTC Vol-Target, SPY Vol-Target, Gold DXY/TNX Shield)
      — scales BOTH risk budget and per-slot notional cap conservatively.
    - `sizing_mult` [0.50..1.50]: Cross-sectional quality sizing (Crypto 60D Beta-Norm, US Lopez de Prado Meta-Bet-Sizing
      & Market Breadth) — scales risk cleanly inside the hard slot/portfolio leverage ceiling.
    - `slot_notional_mult`: Per-slot notional cap multiple (`1.5x` Crypto/Gold; `2.0x` US Stocks to avoid under-sizing low-ATR blue chips).
    Returns (qty, notional_usd, margin_usd, effective_leverage).
    """
    sl_dist = abs(entry_price - stop_loss)
    if entry_price <= 0 or sl_dist <= 0 or equity < 10.0:
        return 0.0, 0.0, 0.0, 1.0

    v_mult = max(0.35, min(1.0, float(vol_scale or 1.0)))
    s_mult = max(0.50, min(1.50, float(sizing_mult or 1.0)))
    eff_r_pct = max(0.25, min(float(risk_per_trade_pct) * s_mult, 12.0))
    risk_usd = equity * (eff_r_pct / 100.0) * v_mult
    raw_qty = risk_usd / sl_dist
    raw_notional = raw_qty * entry_price

    slot_cap_m = max(1.0, min(3.0, float(slot_notional_mult or 1.5)))
    port_eq = float(port_equity_cap) if (port_equity_cap is not None and float(port_equity_cap) > 0.0) else equity
    max_slot_notional = (equity / max(1, int(max_slots))) * float(max_leverage) * slot_cap_m * v_mult
    max_port_notional = port_eq * float(max_leverage) * 1.25
    rem_port_notional = max(0.0, max_port_notional - float(existing_total_notional))

    notional = min(raw_notional, max_slot_notional, rem_port_notional)
    if notional < equity * 0.03:
        return 0.0, 0.0, 0.0, 1.0

    qty = notional / entry_price
    margin = notional / max(1.0, float(max_leverage))
    eff_lev = min(float(max_leverage), notional / max(margin, 1e-6))
    return qty, notional, margin, eff_lev


def _resolve_effective_trading_equity(acct: Dict[str, Any], sym: str = "") -> float:
    """
    Computes exact safe equity for order sizing:
    - Full-Wallet Compounding (sync_exchange_balance=True): 100% live exchange wallet when connected.
    - Fixed Capital Cap (sync_exchange_balance=False): capped at user's fixed capital_usd AND
      clamped by actual real wallet balance so Bot NEVER over-allocates beyond real funds.
    """
    sync_on = bool(acct.get("sync_exchange_balance", True))
    raw_eq = max(0.0, float(acct.get("equity_usd") or 0.0))
    cap_usd = max(0.0, float(acct.get("capital_usd") or 0.0))
    real_wallet = float(acct.get("exchange_wallet_usd") or 0.0)
    has_sync = bool(acct.get("last_exchange_sync_at")) and (
        _is_live_binance_account(acct, sym) or _is_mt5_bridge_account(acct)
    )
    if sync_on:
        return real_wallet if (has_sync and real_wallet >= 0.0) else raw_eq
    base_cap = min(raw_eq, cap_usd) if (cap_usd > 0.0 and raw_eq > cap_usd) else raw_eq
    return min(base_cap, real_wallet) if (has_sync and real_wallet >= 0.0) else base_cap


def _calc_position_open_risk_usd(pos: Dict[str, Any]) -> float:
    """
    Returns remaining downside dollar risk of an OPEN position to its protective SL.
    Drops automatically to $0.0 once BE-Lock moves SL past entry into profit!
    """
    side = str(pos.get("side") or "LONG").upper()
    entry_p = float(pos.get("entry_price") or 0.0)
    qty = abs(float(pos.get("qty") or 0.0))
    sl = float(pos.get("hard_stop_price") or pos.get("stop_loss_price") or 0.0)
    if not (math.isfinite(entry_p) and math.isfinite(qty) and math.isfinite(sl)):
        return 0.0
    if entry_p <= 0 or qty <= 0 or sl <= 0:
        return 0.0
    if side == "LONG":
        return max(0.0, (entry_p - sl) * qty)
    return max(0.0, (sl - entry_p) * qty)


def _calc_position_locked_profit_usd(pos: Dict[str, Any]) -> float:
    """
    Van Tharp House-Money Locked Profit: returns guaranteed profit locked strictly past entry
    once BE-Lock / Chandelier Trailing Stop moves SL into profit (0.0 while un-hedged).
    """
    side = str(pos.get("side") or "LONG").upper()
    entry_p = float(pos.get("entry_price") or 0.0)
    qty = abs(float(pos.get("qty") or 0.0))
    sl = float(pos.get("hard_stop_price") or pos.get("stop_loss_price") or 0.0)
    if not (math.isfinite(entry_p) and math.isfinite(qty) and math.isfinite(sl)):
        return 0.0
    if entry_p <= 0 or qty <= 0 or sl <= 0:
        return 0.0
    if side == "LONG":
        return max(0.0, (sl - entry_p) * qty)
    return max(0.0, (entry_p - sl) * qty)


def _apply_exchange_minimum_guard(
    acct: Dict[str, Any],
    exec_mode: str,
    sym: str,
    strat_market: str,
    live_p: float,
    sl_ref: float,
    eq_now: float,
    risk_pct: float,
    max_lev: float,
    usable_margin: Optional[float],
    qty: float,
    notional_usd: float,
    margin_usd: float,
    current_open_risk_pct: float = 0.0,
    existing_notional: float = 0.0,
    daily_max_loss_pct: float = 6.0,
    max_slots: int = 2,
) -> Tuple[bool, float, float, float, str]:
    """
    Enforces exchange minimum order size (Binance minNotional/stepSize & Exness 0.01 lot)
    WITHOUT breaking strategy risk discipline, Win Rate, or Max DD on smaller wallets:
    - Standard band: allows bumping to exchange min if risk <= min(1.35x target risk, 6.5%) & fits margin.
    - MT5 Portfolio-Risk-Preserving Min-Lot Corridor (for Exness 0.01 Lot on Gold/Silver/US Stocks):
      when idle risk budget exists (e.g. $1,250 Gold wallet with 0 open risk), allows 0.01 Lot up to
      min(2.0x target risk, 70% daily_max_loss, 4.5%) ONLY IF:
        1) Total simultaneous open portfolio risk stays <= portfolio risk budget (e.g. 2 slots * 2% = 4.0%),
        2) Total portfolio notional stays inside account leverage cap (x6 Gold / x2 US),
        3) Strategy SL stays 100% untouched (zero Win Rate / PF distortion!).
      Automatically becomes a no-op once equity grows so 0.01 Lot fits <= target risk naturally.
    """
    sl_dist = abs(live_p - sl_ref)
    if live_p <= 0 or sl_dist <= 0 or qty <= 0 or eq_now < 10.0:
        return False, 0.0, 0.0, 0.0, ""

    max_safe_risk_pct = min(float(risk_pct) * 1.35, 6.5)

    if _is_live_binance_account(acct, sym):
        from decimal import Decimal, ROUND_CEILING
        flt = bot_binance._get_symbol_filters(exec_mode, sym)
        step_str = str(flt.get("stepSize") or "0.001")
        min_qty = float(flt.get("minQty") or 0.001)
        mkt_max_qty = float(flt.get("marketMaxQty") or flt.get("maxQty") or 1e12)
        min_notional = float(flt.get("minNotional") or 5.0)
        eff_qty_cap = min(qty, mkt_max_qty) if mkt_max_qty > 0 else qty
        q_round = float(bot_binance.round_to_step(eff_qty_cap, step_str))
        n_round = q_round * live_p
        if q_round >= min_qty and n_round >= (min_notional * 1.02):
            m_round = n_round / max(1.0, max_lev)
            return True, q_round, n_round, m_round, ""

        raw_req = max(min_qty, (min_notional * 1.05) / live_p)
        try:
            d_step = Decimal(step_str).normalize()
            req_qty = float(((Decimal(str(raw_req)) / d_step).to_integral_value(rounding=ROUND_CEILING)) * d_step)
        except Exception:
            req_qty = raw_req
        req_notional = req_qty * live_p
        req_margin = req_notional / max(1.0, max_lev)
        req_risk_pct = (req_qty * sl_dist / max(eq_now, 1e-6)) * 100.0
        margin_ok = True if usable_margin is None else (req_margin <= usable_margin)
        if margin_ok and req_risk_pct <= max_safe_risk_pct:
            return True, req_qty, req_notional, req_margin, ""
        need_eq = round((req_qty * sl_dist) / max(float(risk_pct) / 100.0, 1e-4), 0)
        return (
            False, 0.0, 0.0, 0.0,
            f"Vốn hiện tại (${eq_now:,.2f}) chưa đủ lệnh tối thiểu sàn Binance cho {sym} (~${min_notional:,.0f} USDT; "
            f"ép vào sẽ đẩy rủi ro lên {req_risk_pct:.1f}% > chuẩn {risk_pct:g}% — cần ~${need_eq:,.0f}). Bot bỏ qua an toàn theo đúng kỷ luật chiến lược.",
        )

    if _is_mt5_bridge_account(acct):
        mt5_info = bot_mt5_bridge.compute_mt5_lots(sym, qty, strat_market)
        min_lot = float(mt5_info["min_lot"])
        cs = float(mt5_info["contract_size"])
        if float(mt5_info["raw_lots"]) >= min_lot:
            adj_qty = float(mt5_info["rounded_lots"]) * cs
            adj_notional = adj_qty * live_p
            adj_margin = adj_notional / max(1.0, max_lev)
            return True, adj_qty, adj_notional, adj_margin, ""

        min_units = min_lot * cs
        req_notional = min_units * live_p
        req_margin = req_notional / max(1.0, max_lev)
        broker_lev = bot_mt5_bridge.get_mt5_conservative_leverage(strat_market, max_lev)
        broker_req_margin = req_notional / max(1.0, broker_lev)
        req_risk_pct = (min_units * sl_dist / max(eq_now, 1e-6)) * 100.0
        margin_ok = True if usable_margin is None else (broker_req_margin <= usable_margin)
        is_gold_m = str(strat_market or "").upper() in ("GOLD", "FOREX")
        port_lev_mult = 1.05 if is_gold_m else 1.25
        port_notional_ok = (float(existing_notional) + req_notional) <= (eq_now * max(1.0, max_lev) * port_lev_mult)

        if margin_ok and port_notional_ok and req_risk_pct <= max_safe_risk_pct:
            return True, min_units, req_notional, req_margin, ""

        # Portfolio-Risk-Preserving Min-Lot Corridor:
        # Keeps total simultaneous open risk <= strategy portfolio risk budget & single trade <= 70% daily_max_loss!
        slots_n = max(1, int(max_slots or 1))
        dml = max(1.0, float(daily_max_loss_pct or 6.0))
        single_corridor_cap = min(float(risk_pct) * 2.0, dml * 0.70, 4.5)
        port_risk_budget = (
            min(slots_n * float(risk_pct), dml * 0.85)
            if slots_n <= 3
            else min(slots_n * float(risk_pct), 10.0)
        )
        if (
            margin_ok
            and port_notional_ok
            and req_risk_pct <= single_corridor_cap
            and (float(current_open_risk_pct) + req_risk_pct) <= (port_risk_budget + 1e-6)
        ):
            return True, min_units, req_notional, req_margin, ""

        need_eq = round((min_units * sl_dist) / max(float(risk_pct) / 100.0, 1e-4), 0)
        if (not port_notional_ok) or (float(current_open_risk_pct) + req_risk_pct > port_risk_budget + 1e-6):
            return (
                False, 0.0, 0.0, 0.0,
                f"Đang có rủi ro mở {current_open_risk_pct:.1f}% — thêm {min_lot:.2f} Lot {sym} (+{req_risk_pct:.1f}%) "
                f"sẽ vượt trần rủi ro danh mục {port_risk_budget:.1f}% (hoặc đòn bẩy x{max_lev:g}). Chờ lệnh đang mở khóa Hòa vốn BE để giữ DD chuẩn!",
            )
        return (
            False, 0.0, 0.0, 0.0,
            f"Vốn hiện tại (${eq_now:,.2f}) chưa đủ mức tối thiểu {min_lot:.2f} Lot Exness cho {sym} "
            f"(nếu ép vào sẽ đẩy rủi ro SL lên {req_risk_pct:.1f}% > trần an toàn {single_corridor_cap:.1f}% — cần ~${need_eq:,.0f}). Bot bỏ qua để bảo vệ lãi kép!",
        )

    return True, qty, notional_usd, margin_usd, ""


_LAST_EXCHANGE_ERR_ALERT_TS: Dict[str, float] = {}


def _notify_security_throttled(user_id: str, throttle_key: str, title: str, detail: str, cooldown_sec: float = 1800.0) -> bool:
    if not user_id:
        return False
    now_t = time.time()
    last_t = float(_LAST_EXCHANGE_ERR_ALERT_TS.get(throttle_key, 0.0))
    db_key = f"alert_ts:{throttle_key}"[:160]
    if last_t <= 0.0:
        try:
            raw_db_t = get_runtime_setting(db_key, "")
            if raw_db_t:
                last_t = float(raw_db_t)
                _LAST_EXCHANGE_ERR_ALERT_TS[throttle_key] = last_t
        except Exception:
            pass
    if (now_t - last_t) >= cooldown_sec:
        sent_ok = False
        try:
            res = notify_security_event(user_id, title, detail)
            sent_ok = (res is not False)
        except Exception:
            sent_ok = False
        if sent_ok:
            _LAST_EXCHANGE_ERR_ALERT_TS[throttle_key] = now_t
            try:
                set_runtime_setting(db_key, f"{now_t:.0f}")
            except Exception:
                pass
        return sent_ok
    return False


def reconcile_binance_account(
    account: Dict[str, Any],
    snapshot: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Production Real-Money Exchange Reconciliation Engine for Binance TESTNET & LIVE:
    1. Reconciles Ghost Positions (closed on Binance by server STOP_MARKET / liquidation / manual app close)
    2. Reconciles Manual Partial Closes on Binance app (syncs remaining qty & margin)
    3. Missing Server STOP_MARKET Watchdog (auto-reattaches SL if missing on any open Bot position)
    4. Auto-Syncs Real USDT Wallet Balance & Detects Deposits / Withdrawals WITHOUT false Circuit Breakers
    5. Protects External Manual Positions opened by user on Binance app (prevents collision / double-entry)
    6. Sends rate-limited Telegram alerts on API Key / IP / Geo auth failures
    """
    aid = account["id"]
    uid = account["user_id"]
    mode = str(account.get("mode") or "").upper()
    if not _is_live_binance_account(account):
        return {
            "ok": True,
            "skipped": True,
            "reason": "not_live_binance",
            "external_positions": {},
            "closed_externally": 0,
            "sl_restored": 0,
            "balance_delta": 0.0,
        }

    snap = snapshot if snapshot is not None else bot_binance.get_exchange_snapshot(aid, mode, include_open_orders=True)
    now_iso = _utc_iso()

    if not snap.get("ok"):
        err_msg = str(snap.get("error") or "Không thể đồng bộ sàn Binance.")
        code = snap.get("code")
        with db_conn() as conn:
            conn.execute(
                "UPDATE bot_accounts SET last_exchange_error = ?, updated_at = ? WHERE id = ?",
                (err_msg[:300], now_iso, aid),
            )
        low = err_msg.lower()
        is_critical_auth = (
            code in (-2015, -2014, -1022, 451, 401, 403)
            or any(k in low for k in ("invalid api-key", "permissions", "signature", "451", "restricted", "ip"))
        )
        if is_critical_auth:
            auth_key = f"ex_auth_err:{aid}"
            now_t = time.time()
            last_ts = float(_LAST_EXCHANGE_ERR_ALERT_TS.get(auth_key, 0.0))
            if last_ts <= 0.0:
                try:
                    raw_t = get_runtime_setting(f"alert_ts:{auth_key}"[:160], "")
                    if raw_t:
                        last_ts = float(raw_t)
                        _LAST_EXCHANGE_ERR_ALERT_TS[auth_key] = last_ts
                except Exception:
                    pass
            if (now_t - last_ts) >= 3600.0:
                append_audit_log(
                    user_id=uid,
                    account_id=aid,
                    event_type="EXCHANGE_AUTH_ERROR",
                    severity="CRITICAL",
                    summary=f"Lỗi đồng bộ Binance ({account['name']}): {err_msg}",
                )
                _notify_security_throttled(
                    uid,
                    auth_key,
                    f"⚠️ LỖI KẾT NỐI SÀN BINANCE · {account['name']}",
                    f"{err_msg}\nHãy kiểm tra API Key, hạn 90 ngày, quyền Enable Futures hoặc IP Whitelist trên Binance!",
                    3600.0,
                )
        return {
            "ok": False,
            "error": err_msg,
            "external_positions": {},
            "closed_externally": 0,
            "sl_restored": 0,
            "balance_delta": 0.0,
        }

    wallet_bal = float(snap.get("usdt_wallet_balance") or 0.0)
    avail_bal = float(snap.get("usdt_available_balance") or 0.0)
    ex_positions: Dict[str, Dict[str, Any]] = snap.get("positions") or {}
    ex_orders: Dict[str, List[Dict[str, Any]]] = snap.get("open_orders") or {}

    # STEP A: Reconcile Bot DB OPEN positions against live Binance positions FIRST
    # (So realized trade PnL updates equity_usd before Step B detects Deposit/Withdrawal!)
    with db_conn() as conn:
        db_open_rows = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM bot_positions WHERE account_id = ? AND status = 'OPEN'",
                (aid,),
            ).fetchall()
        ]

    closed_externally = 0
    partial_synced = 0
    sl_restored = 0
    bot_open_syms = set()

    for pos in db_open_rows:
        sym = str(pos["symbol"]).upper()
        ex_p = ex_positions.get(sym)
        ex_side = str(ex_p.get("side") or "").upper() if ex_p else ""
        if not ex_p or abs(float(ex_p.get("positionAmt") or 0.0)) <= 0 or (ex_side and ex_side != str(pos["side"]).upper()):
            # Ghost position: closed (or manually reversed!) on Binance
            if not ex_p or abs(float(ex_p.get("positionAmt") or 0.0)) <= 0:
                bot_binance._cancel_symbol_orders(aid, mode, sym)
            opened_ms = int(_parse_iso(pos.get("opened_at") or now_iso).timestamp() * 1000)
            # Exclude already-booked PARTIAL_TP fills so realized_pnl is NEVER double-counted!
            exact_start = False
            since_ms = opened_ms
            with db_conn() as conn:
                pt_row = conn.execute(
                    "SELECT MAX(created_at) AS last_pt FROM bot_orders WHERE account_id = ? AND position_id = ? AND action LIKE 'PARTIAL_TP%'",
                    (aid, pos["id"]),
                ).fetchone()
            if pt_row and pt_row["last_pt"]:
                last_pt_ms = int(_parse_iso(str(pt_row["last_pt"])).timestamp() * 1000)
                if last_pt_ms >= opened_ms:
                    since_ms = last_pt_ms + 1000
                    exact_start = True
            fill_info = bot_binance.get_recent_close_fill(aid, mode, sym, since_ms=since_ms, exact_start=exact_start)
            exit_px = (
                float(fill_info["exit_price"])
                if (fill_info and float(fill_info.get("exit_price") or 0.0) > 0)
                else float(pos.get("hard_stop_price") or pos.get("current_price") or pos["entry_price"])
            )
            override_rpnl = float(fill_info["realized_pnl"]) if (fill_info and "realized_pnl" in fill_info) else None
            override_fee = float(fill_info["commission"]) if (fill_info and "commission" in fill_info) else None
            tp_ref_rec = float(pos.get("take_profit_price") or 0.0)
            is_tp_rec = tp_ref_rec > 0 and (
                (str(pos["side"]).upper() == "SHORT" and exit_px <= tp_ref_rec * 1.015)
                or (str(pos["side"]).upper() == "LONG" and exit_px >= tp_ref_rec * 0.985)
            )
            rec_reason = "EXCHANGE_HARD_TAKE_PROFIT" if is_tp_rec else "EXCHANGE_SL_OR_MANUAL_CLOSE"
            _close_position_internal(
                account,
                pos,
                exit_px,
                rec_reason,
                skip_exchange_close=True,
                override_realized_pnl=override_rpnl,
                override_exit_fee=override_fee,
            )
            append_audit_log(
                user_id=uid,
                account_id=aid,
                event_type="EXCHANGE_POSITION_RECONCILED_CLOSED",
                severity="INFO",
                summary=(
                    f"Đối soát sàn {sym}: ĐÃ KHỚP TAKE-PROFIT trên Binance @ {exit_px:,.4f}!"
                    if is_tp_rec
                    else f"Đối soát sàn {sym}: vị thế đã đóng trên Binance (SL sàn hoặc đóng tay) @ {exit_px:,.4f}."
                ),
            )
            closed_externally += 1
            continue

        bot_open_syms.add(sym)
        ex_qty = float(ex_p.get("qty") or abs(float(ex_p.get("positionAmt") or 0.0)))
        db_qty = float(pos["qty"] or 0.0)

        # Case B: Resting LIMIT reduceOnly TP1 filled mid-bar OR user manually partial-closed on Binance app
        # ONLY interpret missing tp1_oid as filled/cancelled when openOrders endpoint actually succeeded!
        tp1_oid = str(pos.get("tp1_order_id") or "")
        sym_orders = ex_orders.get(sym, [])
        if snap.get("open_orders_ok", True) and tp1_oid and not bool(pos.get("partial_tp_done")) and not any(str(o.get("orderId", "")) == tp1_oid for o in sym_orders):
            if db_qty > 0 and ex_qty > 0 and ex_qty < db_qty * 0.96:
                # Resting LIMIT reduceOnly TP1 filled on Binance! Book real Maker profit + move remaining SL to Breakeven!
                strat_r = STRATEGY_CATALOG.get(pos.get("strategy") or account["strategy"], STRATEGY_CATALOG["bot_crypto_1d_supertrend"])
                entry_pr = float(pos["entry_price"])
                side_r = str(pos["side"]).upper()
                opened_ms = int(_parse_iso(pos.get("opened_at") or now_iso).timestamp() * 1000)
                fill_pt = bot_binance.get_recent_close_fill(aid, mode, sym, since_ms=opened_ms)
                part_qty = max(0.0, db_qty - ex_qty)
                part_px = float(fill_pt["exit_price"]) if (fill_pt and float(fill_pt.get("exit_price") or 0.0) > 0) else float(pos.get("partial_tp_price") or entry_pr)
                part_fee = float(fill_pt["commission"]) if (fill_pt and "commission" in fill_pt) else abs(part_qty * part_px) * float(strat_r["fee_maker"])
                raw_rpnl = float(fill_pt["realized_pnl"]) if (fill_pt and "realized_pnl" in fill_pt) else (
                    ((part_px - entry_pr) if side_r == "LONG" else (entry_pr - part_px)) * part_qty
                )
                net_part = raw_rpnl - part_fee
                ratio = ex_qty / db_qty
                new_margin = round(float(pos["margin_usd"]) * ratio, 2)
                new_notional = round(ex_qty * float(pos.get("current_price") or entry_pr), 2)
                be_sl = _round_px(
                    entry_pr * (1.0 + float(strat_r["fee_maker"]) * 2.5)
                    if side_r == "LONG"
                    else entry_pr * (1.0 - float(strat_r["fee_maker"]) * 2.5)
                )
                be_ok = bot_binance.update_server_stop_loss(aid, mode, sym, side_r, be_sl)
                new_sl_db = be_sl if be_ok else float(pos.get("hard_stop_price") or 0.0)
                with db_conn() as conn:
                    conn.execute(
                        """
                        UPDATE bot_positions
                        SET qty = ?, margin_usd = ?, notional_usd = ?,
                            partial_tp_done = 1, realized_partial_usd = ?,
                            stop_loss_price = ?, hard_stop_price = ?, tp1_order_id = ''
                        WHERE id = ?
                        """,
                        (ex_qty, new_margin, new_notional, round(float(pos.get("realized_partial_usd") or 0.0) + net_part, 2), new_sl_db, new_sl_db, pos["id"]),
                    )
                    conn.execute(
                        """
                        INSERT INTO bot_orders (id, account_id, position_id, symbol, side, action, order_type, mode, price, qty, notional_usd, fee_usd, reason, created_at)
                        VALUES (?, ?, ?, ?, ?, 'PARTIAL_TP_LIMIT', 'LIMIT_REDUCE_ONLY', ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (str(uuid.uuid4()), aid, pos["id"], sym, side_r, mode, part_px, part_qty, round(abs(part_qty * part_px), 2), round(part_fee, 4), f"Khớp TP1 Limit Maker trên Binance · {'Đã kéo SL Hòa vốn' if be_ok else 'Chưa dời được SL HV'}", now_iso),
                    )
                    eq_row = conn.execute("SELECT equity_usd, peak_equity_usd FROM bot_accounts WHERE id = ?", (aid,)).fetchone()
                    eq_after = max(0.0, float(eq_row["equity_usd"]) + net_part)
                    pk_after = max(float(eq_row["peak_equity_usd"]), eq_after)
                    conn.execute("UPDATE bot_accounts SET equity_usd = ?, peak_equity_usd = ?, updated_at = ? WHERE id = ?", (round(eq_after, 2), round(pk_after, 2), now_iso, aid))
                notify_trade_execution(
                    user_id=uid,
                    account_name=account["name"],
                    mode=mode,
                    action="PARTIAL_TP_LIMIT",
                    symbol=sym,
                    side=side_r,
                    price=part_px,
                    qty=part_qty,
                    leverage=float(pos["leverage"]),
                    pnl_usd=net_part,
                    reason=f"Khớp sẵn LIMIT reduceOnly Maker · {'SL đã dời Hòa vốn!' if be_ok else 'Cảnh báo: chưa dời được SL HV!'}",
                )
                if not be_ok:
                    notify_security_event(
                        uid,
                        f"🚨 CHƯA DỜI ĐƯỢC SL HÒA VỐN SAU TP1 LIMIT · {sym}",
                        f"TP1 Limit Maker của {side_r} {sym} đã khớp trên Binance nhưng chưa dời được SL về Hòa vốn @ {be_sl:,.4f}. Bot đang giữ SL cũ — hãy kiểm tra app Binance!",
                    )
                partial_synced += 1
            else:
                # Resting TP1 order was manually canceled on Binance app while position stayed full -> clear flag so software TP1 takes over!
                with db_conn() as conn:
                    conn.execute("UPDATE bot_positions SET tp1_order_id = '' WHERE id = ?", (pos["id"],))
        elif db_qty > 0 and ex_qty > 0 and ex_qty < db_qty * 0.98:
            ratio = ex_qty / db_qty
            new_margin = round(float(pos["margin_usd"]) * ratio, 2)
            ref_px = float(pos["current_price"] or pos["entry_price"])
            new_notional = round(ex_qty * ref_px, 2)
            with db_conn() as conn:
                conn.execute(
                    "UPDATE bot_positions SET qty = ?, margin_usd = ?, notional_usd = ? WHERE id = ?",
                    (ex_qty, new_margin, new_notional, pos["id"]),
                )
            append_audit_log(
                user_id=uid,
                account_id=aid,
                event_type="EXCHANGE_PARTIAL_SYNC",
                severity="INFO",
                summary=f"Đồng bộ khối lượng {sym} từ Binance: {db_qty:g} → {ex_qty:g} (chốt bớt / khớp 1 phần trên sàn).",
            )
            partial_synced += 1
        elif db_qty > 0 and ex_qty > db_qty * 1.02:
            # Exchange qty grew larger than DB (e.g. Pyramid filled right before serverless crash/timeout, or manual add-on)!
            # Sync real qty/entry/margin AND mark pyr_done=1 so Bot NEVER fires a duplicate 2x Pyramid on the next scan!
            ex_entry = float(ex_p.get("entryPrice") or 0.0) or float(pos["entry_price"])
            ref_px = float(pos["current_price"] or ex_entry)
            new_notional = round(ex_qty * ref_px, 2)
            ex_margin = float(ex_p.get("isolatedMargin") or 0.0)
            new_margin = round(ex_margin if ex_margin > 0 else (float(pos["margin_usd"]) * (ex_qty / db_qty)), 2)
            with db_conn() as conn:
                conn.execute(
                    "UPDATE bot_positions SET qty = ?, entry_price = ?, margin_usd = ?, notional_usd = ?, pyr_done = 1 WHERE id = ?",
                    (ex_qty, ex_entry, new_margin, new_notional, pos["id"]),
                )
            msg_inc = f"Đồng bộ tăng khối lượng {sym} từ Binance: {db_qty:g} → {ex_qty:g} (giá TB {ex_entry:,.4f}) — đã khóa pyr_done tránh nhồi trùng!"
            append_audit_log(
                user_id=uid,
                account_id=aid,
                event_type="EXCHANGE_QTY_INCREASE_SYNC",
                severity="WARN",
                summary=msg_inc,
            )
            _notify_security_throttled(uid, f"ex_inc:{aid}:{sym}", f"📈 ĐỒNG BỘ TĂNG KHỐI LƯỢNG BINANCE · {sym}", msg_inc, 900.0)
            partial_synced += 1

        # Sync live Binance Futures mark price & net unrealized PnL directly from /fapi/v2/account (zero extra API call!)
        ex_notl_live = abs(float(ex_p.get("notional") or 0.0))
        if "markPrice" in ex_p:
            ex_mark_px = float(ex_p.get("markPrice") or 0.0)
        else:
            ex_mark_px = (ex_notl_live / ex_qty) if (ex_qty > 0 and ex_notl_live > 0) else 0.0
        if ex_qty > 0 and ex_mark_px > 0:
            ex_notl_eff = ex_qty * ex_mark_px
            ex_upnl_gross = float(ex_p.get("unrealizedProfit") or 0.0)
            ex_fee_paid = float(pos.get("fee_paid_usd") or 0.0)
            ex_fund_paid = float(pos.get("funding_paid_usd") or 0.0)
            ex_margin_live = float(ex_p.get("isolatedMargin") or 0.0) or float(pos.get("margin_usd") or 0.0)
            ex_upnl_net = ex_upnl_gross - ex_fee_paid - ex_fund_paid
            if ex_margin_live > 0 and bool(ex_p.get("isolated", True)):
                ex_upnl_net = max(-ex_margin_live, ex_upnl_net)
            ex_upnl_pct = (ex_upnl_net / ex_margin_live * 100.0) if ex_margin_live > 0 else 0.0
            prev_px_db = float(pos.get("current_price") or 0.0)
            prev_upnl_db = float(pos.get("unrealized_pnl_usd") or 0.0)
            px_moved = prev_px_db <= 0.0 or (abs(ex_mark_px - prev_px_db) / prev_px_db) >= 0.0005
            pnl_moved = abs(ex_upnl_net - prev_upnl_db) >= 0.10
            if px_moved or pnl_moved:
                with db_conn() as conn:
                    conn.execute(
                        "UPDATE bot_positions SET current_price = ?, notional_usd = ?, unrealized_pnl_usd = ?, unrealized_pnl_pct = ? WHERE id = ?",
                        (_round_px(ex_mark_px), round(ex_notl_eff, 2), round(ex_upnl_net, 2), round(ex_upnl_pct, 2), pos["id"]),
                    )
                pos["current_price"] = _round_px(ex_mark_px)
                pos["notional_usd"] = round(ex_notl_eff, 2)
                pos["unrealized_pnl_usd"] = round(ex_upnl_net, 2)
                pos["unrealized_pnl_pct"] = round(ex_upnl_pct, 2)

        # Case C: Missing Server STOP_MARKET Watchdog (auto-reattach SL if missing on Binance!)
        # Checks live markPrice first: if SL is already breached -> close immediately; otherwise clamp 0.2% from markPrice
        # so Binance never rejects restoration with -2021 ("Order would immediately trigger")!
        hard_sl = float(pos.get("hard_stop_price") or 0.0)
        if hard_sl > 0 and snap.get("open_orders_ok", True) and snap.get("open_algo_orders_ok", True):
            sym_orders = ex_orders.get(sym, [])
            has_sl = any(
                str(o.get("type", "")).upper() in ("STOP_MARKET", "STOP")
                and (bool(o.get("closePosition")) or bool(o.get("reduceOnly")))
                for o in sym_orders
            )
            if not has_sl:
                side_u = str(pos["side"]).upper()
                restore_sl = hard_sl
                mk_px = 0.0
                mk_ok, mk_data = bot_binance._http_request(
                    f"{bot_binance._base_url_for_mode(mode, aid)}/fapi/v1/premiumIndex?symbol={sym}",
                    method="GET",
                    timeout=4,
                )
                if mk_ok and isinstance(mk_data, dict):
                    mk_px = float(mk_data.get("markPrice") or 0.0)
                sl_already_breached = mk_px > 0 and (
                    (side_u == "LONG" and mk_px <= hard_sl) or (side_u == "SHORT" and mk_px >= hard_sl)
                )
                if sl_already_breached:
                    c_breach = _close_position_internal(account, pos, mk_px, "WATCHDOG_SL_BREACHED")
                    if not c_breach.get("exchange_close_failed"):
                        closed_externally += 1
                        bot_open_syms.discard(sym)
                        continue
                if mk_px > 0:
                    if side_u == "LONG" and restore_sl >= mk_px * 0.998:
                        restore_sl = _round_px(mk_px * 0.998)
                    elif side_u == "SHORT" and restore_sl <= mk_px * 1.002:
                        restore_sl = _round_px(mk_px * 1.002)
                re_ok, _ = bot_binance._place_server_stop_loss(aid, mode, sym, pos["side"], restore_sl)
                if re_ok:
                    sl_restored += 1
                    msg = f"Phát hiện vị thế {pos['side']} {sym} bị thiếu lệnh STOP_MARKET trên sàn Binance — Bot đã TỰ ĐỘNG gắn lại SL @ {restore_sl:,.4f}!"
                    append_audit_log(
                        user_id=uid,
                        account_id=aid,
                        event_type="EXCHANGE_SL_RESTORED",
                        severity="WARN",
                        summary=msg,
                    )
                    notify_security_event(uid, f"🛡️ TỰ KHÔI PHỤC STOP LOSS · {sym}", msg)
                else:
                    msg = f"CẢNH BÁO: Vị thế {pos['side']} {sym} trên sàn Binance KHÔNG có lệnh STOP_MARKET và Bot không gắn lại được @ {restore_sl:,.4f}. Hãy kiểm tra app Binance ngay!"
                    append_audit_log(
                        user_id=uid,
                        account_id=aid,
                        event_type="EXCHANGE_SL_MISSING_CRITICAL",
                        severity="CRITICAL",
                        summary=msg,
                    )
                    notify_security_event(uid, f"🚨 THIẾU STOP LOSS TRÊN SÀN · {sym}", msg)

    # STEP B: Auto-Sync Real USDT Wallet Balance & Detect Deposits / Withdrawals cleanly
    balance_delta = 0.0
    flow_event = ""
    try:
        with defer_telegram_notifications():
            with vault_batch(raise_on_occ=True):
                fresh = get_account(aid, uid) or account
                prev_sync_at = str(fresh.get("last_exchange_sync_at") or "").strip()
                sync_balance_enabled = bool(fresh.get("sync_exchange_balance", True))
                cur_capital = float(fresh["capital_usd"] if fresh.get("capital_usd") is not None else 0.0)
                cur_equity = float(fresh["equity_usd"] if fresh.get("equity_usd") is not None else cur_capital)
                cur_peak = float(fresh["peak_equity_usd"] if fresh.get("peak_equity_usd") is not None else cur_equity)
                cur_day_start = float(fresh["daily_start_equity_usd"] if fresh.get("daily_start_equity_usd") is not None else cur_equity)

                with db_conn() as conn:
                    if sync_balance_enabled and wallet_bal >= 0:
                        if not prev_sync_at:
                            # First-ever real exchange sync: adopt real Binance Futures wallet as clean baseline!
                            base_val = max(wallet_bal, 0.0)
                            conn.execute(
                                """
                                UPDATE bot_accounts
                                SET capital_usd = ?, equity_usd = ?, peak_equity_usd = ?, daily_start_equity_usd = ?,
                                    exchange_wallet_usd = ?, exchange_available_usd = ?,
                                    last_exchange_sync_at = ?, last_exchange_error = '', updated_at = ?
                                WHERE id = ?
                                """,
                                (
                                    round(base_val, 2),
                                    round(base_val, 2),
                                    round(base_val, 2),
                                    round(base_val, 2),
                                    round(wallet_bal, 2),
                                    round(avail_bal, 2),
                                    now_iso,
                                    now_iso,
                                    aid,
                                ),
                            )
                            balance_delta = round(base_val - cur_equity, 2)
                            flow_event = "INITIAL_EXCHANGE_SYNC"
                        else:
                            delta = round(wallet_bal - cur_equity, 2)
                            # Treat >= $2 and >= 0.5% unexplained difference (after trade sync) as Deposit or Withdrawal!
                            # Guard against mistaking residual SL/TP fill / funding / rebate for WITHDRAWAL (which would disable breakers!)
                            flow_threshold = max(2.0, cur_equity * 0.005)
                            recent_cutoff = (_utc_now() - timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%SZ")
                            rec_row = conn.execute(
                                "SELECT COALESCE(SUM(realized_pnl_usd), 0.0) AS rpnl, COUNT(*) AS cnt FROM bot_positions WHERE account_id = ? AND status = 'CLOSED' AND closed_at >= ?",
                                (aid, recent_cutoff),
                            ).fetchone()
                            recent_cnt = int(rec_row["cnt"] or 0) if rec_row else 0
                            recent_rpnl = float(rec_row["rpnl"] or 0.0) if rec_row else 0.0
                            likely_trading_pnl = (closed_externally > 0) or (
                                recent_cnt > 0
                                and (
                                    abs(delta - recent_rpnl) < max(flow_threshold, abs(recent_rpnl) * 0.35)
                                    or abs(delta) <= max(flow_threshold * 3.0, abs(recent_rpnl) * 0.45)
                                )
                            )
                            if abs(delta) >= flow_threshold and not likely_trading_pnl:
                                balance_delta = delta
                                realized_so_far = float(fresh.get("realized_pnl_usd") or 0.0)
                                new_cap = max(0.0, round(wallet_bal - realized_so_far, 2))
                                new_peak = max(wallet_bal, round(cur_peak + delta, 2))
                                new_day_start = max(10.0, round(cur_day_start + delta, 2)) if delta > 0 else max(0.0, round(cur_day_start + delta, 2))
                                clear_false_zero_pause = (
                                    delta > 0 and wallet_bal >= 10.0 and cur_equity < 10.0
                                    and "100.00%" in str(fresh.get("circuit_breaker_reason") or "")
                                )
                                conn.execute(
                                    """
                                    UPDATE bot_accounts
                                    SET capital_usd = ?, equity_usd = ?, peak_equity_usd = ?, daily_start_equity_usd = ?,
                                        exchange_wallet_usd = ?, exchange_available_usd = ?,
                                        last_exchange_sync_at = ?, last_exchange_error = '', updated_at = ?
                                    WHERE id = ?
                                    """,
                                    (
                                        new_cap,
                                        round(wallet_bal, 2),
                                        round(new_peak, 2),
                                        round(new_day_start, 2),
                                        round(wallet_bal, 2),
                                        round(avail_bal, 2),
                                        now_iso,
                                        now_iso,
                                        aid,
                                    ),
                                )
                                if clear_false_zero_pause:
                                    conn.execute(
                                        "UPDATE bot_accounts SET is_paused = 0, circuit_breaker_reason = '' WHERE id = ?",
                                        (aid,),
                                    )
                                flow_event = "DEPOSIT" if delta > 0 else "WITHDRAWAL"
                            else:
                                # Minor funding/fee drift: gently sync exact exchange wallet without touching capital_usd
                                conn.execute(
                                    """
                                    UPDATE bot_accounts
                                    SET equity_usd = ?, peak_equity_usd = ?,
                                        exchange_wallet_usd = ?, exchange_available_usd = ?,
                                        last_exchange_sync_at = ?, last_exchange_error = '', updated_at = ?
                                    WHERE id = ?
                                    """,
                                    (
                                        round(wallet_bal, 2),
                                        round(max(cur_peak, wallet_bal), 2),
                                        round(wallet_bal, 2),
                                        round(avail_bal, 2),
                                        now_iso,
                                        now_iso,
                                        aid,
                                    ),
                                )
                    else:
                        conn.execute(
                            """
                            UPDATE bot_accounts
                            SET exchange_wallet_usd = ?, exchange_available_usd = ?,
                                last_exchange_sync_at = ?, last_exchange_error = '', updated_at = ?
                            WHERE id = ?
                            """,
                            (round(wallet_bal, 2), round(avail_bal, 2), now_iso, now_iso, aid),
                        )

                if flow_event == "DEPOSIT":
                    msg = (
                        f"💰 Phát hiện NẠP THÊM +${balance_delta:,.2f} USDT vào ví Binance Futures ({fresh['name']})! "
                        f"Số dư mới: ${wallet_bal:,.2f} USDT (Khả dụng: ${avail_bal:,.2f}) — Bot đã tự động nâng vốn tính khối lượng các lệnh tiếp theo."
                    )
                    append_audit_log(
                        user_id=uid, account_id=aid, event_type="EXCHANGE_DEPOSIT_DETECTED", severity="INFO", summary=msg,
                        detail={"delta_usd": round(float(balance_delta), 2)},
                    )
                    notify_security_event(uid, f"💰 ĐÃ ĐỒNG BỘ TIỀN NẠP · {fresh['name']}", msg)
                elif flow_event == "WITHDRAWAL":
                    msg = (
                        f"💸 Phát hiện RÚT BỚT -${abs(balance_delta):,.2f} USDT khỏi ví Binance Futures ({fresh['name']})! "
                        f"Số dư mới: ${wallet_bal:,.2f} USDT — Đã tự điều chỉnh mốc Peak/Ngày để KHÔNG báo lỗi Drawdown giả."
                    )
                    append_audit_log(
                        user_id=uid, account_id=aid, event_type="EXCHANGE_WITHDRAWAL_DETECTED", severity="INFO", summary=msg,
                        detail={"delta_usd": round(-abs(float(balance_delta)), 2)},
                    )
                    notify_security_event(uid, f"💸 ĐÃ ĐỒNG BỘ TIỀN RÚT · {fresh['name']}", msg)
    except VaultOccConflictError:
        balance_delta = 0.0
        flow_event = ""

    # STEP C: Collect external manual positions on Binance that Bot doesn't own (so Bot never collides with them)
    external_positions = {
        sym: p for sym, p in ex_positions.items() if sym not in bot_open_syms
    }

    return {
        "ok": True,
        "environment": snap.get("environment", "BINANCE FUTURES"),
        "usdt_wallet_balance": round(wallet_bal, 2),
        "usdt_available_balance": round(avail_bal, 2),
        "closed_externally": closed_externally,
        "partial_synced": partial_synced,
        "sl_restored": sl_restored,
        "balance_delta": balance_delta,
        "flow_event": flow_event,
        "external_positions": external_positions,
        "open_exchange_count": len(ex_positions),
        "synced_at": now_iso,
    }


def reconcile_mt5_heartbeat(
    account: Dict[str, Any],
    balance: float,
    equity: float,
    free_margin: float,
    mt5_positions: List[Dict[str, Any]],
    broker_info: str = "",
    emit_notifications: bool = True,
) -> Dict[str, Any]:
    """
    Universal Real-Money Exchange Reconciliation for Exness & ALL MT5 Brokers (Gold, Silver, US Stocks):
    - Reconciles Ghost Positions (SL/TP hit on Exness server or manual close on Exness Trade app)
    - Reconciles Manual Partial Closes on Exness app
    - Auto-queues missing server SL restoration if an open Bot position has sl == 0
    - Auto-syncs real MT5 Balance & Free Margin, detects Deposits (+$) & Withdrawals (-$) WITHOUT false Circuit Breakers
    """
    aid = account["id"]
    uid = account["user_id"]
    now_iso = _utc_iso()
    now_dt = _utc_now()
    strat = STRATEGY_CATALOG.get(account["strategy"], STRATEGY_CATALOG["bot_gold_4h1d_keltner"])
    market = str(strat.get("market") or account.get("market") or "GOLD").upper()

    # Map live MT5 positions by normalized canonical symbol (e.g. XAUUSDm -> XAUUSD, AAPLm -> AAPL)
    pos_by_sym: Dict[str, Dict[str, Any]] = {}
    for p in mt5_positions or []:
        canon = bot_mt5_bridge.normalize_mt5_symbol(str(p.get("symbol") or ""))
        if not canon:
            continue
        lots = abs(float(p.get("lots") or 0.0))
        if lots <= 0:
            continue
        prev = pos_by_sym.get(canon)
        is_bot = bool(p.get("is_bot", True))
        if not is_bot:
            # Never collide with or modify the user's manual MT5 trades during Bot reconciliation!
            continue
        tkt_sl = float(p.get("sl") or 0.0)
        if not prev:
            pos_by_sym[canon] = {
                "symbol": canon,
                "side": str(p.get("side") or "LONG").upper(),
                "lots": lots,
                "entry_price": float(p.get("entry_price") or 0.0),
                "sl": tkt_sl,
                "profit": float(p.get("profit") or 0.0),
                "is_bot": is_bot,
            }
        elif is_bot == prev["is_bot"]:
            # Aggregate multiple bot tickets (e.g. base + PYRAMID_ADD) on the same symbol!
            tot_lots = prev["lots"] + lots
            w_entry = ((prev["entry_price"] * prev["lots"]) + (float(p.get("entry_price") or 0.0) * lots)) / max(tot_lots, 1e-9)
            prev["lots"] = tot_lots
            prev["entry_price"] = w_entry
            prev["profit"] = prev["profit"] + float(p.get("profit") or 0.0)
            if prev["sl"] <= 0 or tkt_sl <= 0:
                prev["sl"] = 0.0

    # STEP A: Reconcile Bot DB OPEN positions against live MT5 positions FIRST
    with db_conn() as conn:
        db_open_rows = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM bot_positions WHERE account_id = ? AND status = 'OPEN'",
                (aid,),
            ).fetchall()
        ]
        inflight_cutoff = datetime.fromtimestamp(now_dt.timestamp() - 180.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        pending_open_syms = {
            str(r["symbol"]).upper()
            for r in conn.execute(
                """
                SELECT DISTINCT symbol FROM bot_mt5_commands
                WHERE account_id = ? AND action = 'OPEN' AND (
                    status = 'PENDING' OR (status = 'DISPATCHED' AND dispatched_at >= ?)
                )
                """,
                (aid, inflight_cutoff),
            ).fetchall()
        }
        pending_pyr_syms = {
            str(r["symbol"]).upper()
            for r in conn.execute(
                """
                SELECT DISTINCT symbol FROM bot_mt5_commands
                WHERE account_id = ? AND action = 'PYRAMID_ADD' AND (
                    status = 'PENDING' OR (status = 'DISPATCHED' AND dispatched_at >= ?)
                )
                """,
                (aid, inflight_cutoff),
            ).fetchall()
        }
        pending_partial_syms = {
            str(r["symbol"]).upper()
            for r in conn.execute(
                """
                SELECT DISTINCT symbol FROM bot_mt5_commands
                WHERE account_id = ? AND action = 'PARTIAL_CLOSE' AND (
                    status = 'PENDING' OR (status = 'DISPATCHED' AND dispatched_at >= ?)
                )
                """,
                (aid, inflight_cutoff),
            ).fetchall()
        }

    closed_externally = 0
    partial_synced = 0
    sl_queued = 0

    for pos in db_open_rows:
        sym = str(pos["symbol"]).upper()
        if sym in pending_open_syms:
            continue  # Open command hasn't been picked up by EA yet
        opened_age_sec = (now_dt - _parse_iso(pos.get("opened_at") or now_iso)).total_seconds()
        ex_p = pos_by_sym.get(sym)

        if not ex_p:
            if opened_age_sec < 30.0:
                continue  # Grace period for in-flight MT5 fill
            # Check if the OPEN command itself was NEVER confirmed EXECUTED (stuck DISPATCHED / EXPIRED / FAILED):
            # Cancel cleanly with $0 PnL instead of booking a fake -1R EXNESS_SL_OR_MANUAL_CLOSE!
            with db_conn() as conn:
                open_cmd_row = conn.execute(
                    """
                    SELECT id, status FROM bot_mt5_commands
                    WHERE account_id = ? AND position_id = ? AND action = 'OPEN'
                    ORDER BY created_at DESC LIMIT 1
                    """,
                    (aid, pos["id"]),
                ).fetchone()
            if open_cmd_row and str(open_cmd_row["status"] or "").upper() != "EXECUTED":
                with db_conn() as conn:
                    conn.execute(
                        "UPDATE bot_mt5_commands SET status = 'EXPIRED', error_msg = 'MT5 OPEN unacked >180s (không thấy vị thế trên sàn)', updated_at = ? WHERE id = ? AND status IN ('PENDING', 'DISPATCHED')",
                        (now_iso, open_cmd_row["id"]),
                    )
                cancel_pending_mt5_commands_for_position(aid, pos["id"])
                cancel_rejected_mt5_open_position(aid, pos["id"], "MT5_OPEN_UNACKED_EXPIRED")
                release_bar_lock_for_retry(aid, sym)
                append_audit_log(
                    user_id=uid,
                    account_id=aid,
                    event_type="MT5_OPEN_UNACKED_EXPIRED",
                    severity="WARN",
                    summary=f"Hủy dòng vị thế chờ {sym} ($0 PnL): lệnh OPEN không nhận được xác nhận từ MT5 EA sau 3 phút và không tồn tại trên sàn.",
                )
                closed_externally += 1
                continue
            cancel_pending_mt5_commands_for_position(aid, pos["id"])
            exit_px = float(pos.get("hard_stop_price") or pos.get("current_price") or pos["entry_price"])
            _close_position_internal(
                account,
                pos,
                exit_px,
                "EXNESS_SL_OR_MANUAL_CLOSE",
                skip_exchange_close=True,
            )
            append_audit_log(
                user_id=uid,
                account_id=aid,
                event_type="MT5_POSITION_RECONCILED_CLOSED",
                severity="INFO",
                summary=f"Đối soát Exness/MT5 {sym}: vị thế đã đóng trên sàn (SL/TP sàn hoặc đóng tay trên app).",
            )
            closed_externally += 1
            continue

        # Check stale unacked DISPATCHED PYRAMID_ADD (>180s) before partial-close diff runs!
        spec = bot_mt5_bridge.get_mt5_contract_spec(sym, market)
        db_lots = abs(float(pos["qty"] or 0.0)) / max(float(spec["contract_size"]), 1e-9)
        init_lots = abs(float(pos.get("init_qty") or pos["qty"] or 0.0)) / max(float(spec["contract_size"]), 1e-9)
        ex_lots = float(ex_p["lots"])
        if sym not in pending_pyr_syms:
            with db_conn() as conn:
                stale_pyr = conn.execute(
                    """
                    SELECT id FROM bot_mt5_commands
                    WHERE account_id = ? AND position_id = ? AND action = 'PYRAMID_ADD' AND status = 'DISPATCHED'
                    ORDER BY created_at DESC LIMIT 1
                    """,
                    (aid, pos["id"]),
                ).fetchone()
            if stale_pyr:
                if init_lots > 0 and ex_lots <= init_lots * 1.08:
                    with db_conn() as conn:
                        conn.execute(
                            "UPDATE bot_mt5_commands SET status = 'EXPIRED', error_msg = 'MT5 PYRAMID_ADD unacked >180s (Lot không tăng)', updated_at = ? WHERE id = ?",
                            (now_iso, stale_pyr["id"]),
                        )
                    rollback_rejected_mt5_pyramid(aid, pos["id"])
                    append_audit_log(
                        user_id=uid,
                        account_id=aid,
                        event_type="MT5_PYRAMID_UNACKED_ROLLED_BACK",
                        severity="WARN",
                        summary=f"Hoàn tác PYRAMID_ADD chưa xác nhận trên Exness/MT5 {sym}: Lot thực tế ({ex_lots:.2f}) vẫn bằng vị thế gốc.",
                    )
                    db_lots = init_lots
                else:
                    # Pyramid DID execute on MT5 (only /ack packet was lost): mark EXECUTED & sync exact lot/entry!
                    new_qty_p = ex_lots * float(spec["contract_size"])
                    ex_entry_p = float(ex_p.get("entry_price") or 0.0) or float(pos["entry_price"])
                    new_margin_p = round((new_qty_p * ex_entry_p) / max(1.0, float(pos.get("leverage") or 1.0)), 2)
                    with db_conn() as conn:
                        conn.execute(
                            "UPDATE bot_mt5_commands SET status = 'EXECUTED', fill_price = ?, fill_lots = ?, updated_at = ? WHERE id = ?",
                            (ex_entry_p, round(max(0.0, ex_lots - init_lots), 2), now_iso, stale_pyr["id"]),
                        )
                        conn.execute(
                            "UPDATE bot_positions SET entry_price = ?, qty = ?, margin_usd = ?, notional_usd = ?, pyr_done = 1 WHERE id = ?",
                            (round(ex_entry_p, 5), round(new_qty_p, 6), new_margin_p, round(new_qty_p * ex_entry_p, 2), pos["id"]),
                        )
                    db_lots = ex_lots

        # Check stale unacked DISPATCHED PARTIAL_CLOSE (>180s) so failed/dropped partial closes never stay desynced!
        if sym not in pending_partial_syms:
            with db_conn() as conn:
                stale_part = conn.execute(
                    """
                    SELECT id, lots FROM bot_mt5_commands
                    WHERE account_id = ? AND position_id = ? AND action = 'PARTIAL_CLOSE' AND status = 'DISPATCHED'
                    ORDER BY created_at DESC LIMIT 1
                    """,
                    (aid, pos["id"]),
                ).fetchone()
            if stale_part:
                if db_lots > 0 and ex_lots >= db_lots * 1.15:
                    with db_conn() as conn:
                        conn.execute(
                            "UPDATE bot_mt5_commands SET status = 'EXPIRED', error_msg = 'MT5 PARTIAL_CLOSE unacked >180s (Lot không giảm)', updated_at = ? WHERE id = ?",
                            (now_iso, stale_part["id"]),
                        )
                    if rollback_rejected_mt5_partial_close(aid, pos["id"]):
                        append_audit_log(
                            user_id=uid,
                            account_id=aid,
                            event_type="MT5_PARTIAL_UNACKED_ROLLED_BACK",
                            severity="WARN",
                            summary=f"Hoàn tác PARTIAL_CLOSE chưa xác nhận trên Exness/MT5 {sym}: Lot thực tế ({ex_lots:.2f}) vẫn giữ nguyên chưa giảm.",
                        )
                        db_lots = ex_lots
                else:
                    with db_conn() as conn:
                        conn.execute(
                            "UPDATE bot_mt5_commands SET status = 'EXECUTED', fill_lots = ?, updated_at = ? WHERE id = ?",
                            (round(float(stale_part["lots"] or 0.0), 2), now_iso, stale_part["id"]),
                        )

        # Check manual partial close on Exness app
        if db_lots > 0 and ex_lots > 0 and ex_lots < db_lots * 0.94 and sym not in pending_pyr_syms:
            ratio = ex_lots / db_lots
            new_qty = ex_lots * float(spec["contract_size"])
            new_margin = round(float(pos["margin_usd"]) * ratio, 2)
            ref_px = float(pos["current_price"] or pos["entry_price"])
            with db_conn() as conn:
                conn.execute(
                    "UPDATE bot_positions SET qty = ?, margin_usd = ?, notional_usd = ? WHERE id = ?",
                    (round(new_qty, 6), new_margin, round(new_qty * ref_px, 2), pos["id"]),
                )
            msg_pt = f"Đồng bộ chốt tay một phần trên Exness/MT5 {sym}: {db_lots:.2f} → {ex_lots:.2f} lot."
            append_audit_log(
                user_id=uid,
                account_id=aid,
                event_type="MT5_PARTIAL_SYNC",
                severity="INFO",
                summary=msg_pt,
            )
            _notify_security_throttled(uid, f"mt5_pt:{aid}:{sym}", f"📦 ĐỒNG BỘ CHỐT BỚT EXNESS/MT5 · {sym}", msg_pt, 600.0)
            partial_synced += 1

        # Missing server SL Watchdog on MT5!
        hard_sl = float(pos.get("hard_stop_price") or 0.0)
        if hard_sl > 0 and float(ex_p.get("sl") or 0.0) <= 0:
            enqueue_mt5_command(
                account_id=aid,
                action="UPDATE_SL",
                symbol=sym,
                side=pos["side"],
                stop_loss=hard_sl,
                position_id=pos["id"],
            )
            msg_sl = f"Phát hiện vị thế {pos['side']} {sym} trên Exness/MT5 KHÔNG có Stop Loss — Bot đã tự xếp lệnh gắn lại SL @ {hard_sl:,.4f}!"
            append_audit_log(
                user_id=uid,
                account_id=aid,
                event_type="MT5_SL_RESTORE_QUEUED",
                severity="WARN",
                summary=msg_sl,
            )
            _notify_security_throttled(uid, f"mt5_sl:{aid}:{sym}", f"🛡️ TỰ KHÔI PHỤC STOP LOSS EXNESS/MT5 · {sym}", msg_sl, 900.0)
            sl_queued += 1

    # STEP B: Auto-Sync Real MT5 Balance & Detect Deposits / Withdrawals (ZERO false Circuit Breakers!)
    fresh = get_account(aid, uid) or account
    prev_sync_at = str(fresh.get("last_exchange_sync_at") or "").strip()
    sync_balance_enabled = bool(fresh.get("sync_exchange_balance", True))
    cur_capital = float(fresh["capital_usd"] if fresh.get("capital_usd") is not None else 0.0)
    cur_equity = float(fresh["equity_usd"] if fresh.get("equity_usd") is not None else cur_capital)
    cur_peak = float(fresh["peak_equity_usd"] if fresh.get("peak_equity_usd") is not None else cur_equity)
    cur_day_start = float(fresh["daily_start_equity_usd"] if fresh.get("daily_start_equity_usd") is not None else cur_equity)

    wallet_bal = round(float(balance or 0.0), 2)
    avail_bal = round(float(free_margin or 0.0), 2)
    prev_ex_wallet = round(float(fresh.get("exchange_wallet_usd") or 0.0), 2)
    prev_ex_avail = round(float(fresh.get("exchange_available_usd") or 0.0), 2)
    prev_sync_age = (now_dt - _parse_iso(prev_sync_at)).total_seconds() if prev_sync_at else 9e9
    balance_delta = 0.0
    flow_event = ""

    # Skip redundant DB write on unchanged 10s heartbeats to prevent hammering Cloud Vault!
    # Also ensure cur_equity matches wallet_bal so any post-transfer/OCC drift heals immediately!
    unchanged_hb = (
        bool(prev_sync_at)
        and prev_sync_age < 55.0
        and closed_externally == 0
        and partial_synced == 0
        and sl_queued == 0
        and abs(wallet_bal - prev_ex_wallet) < 0.01
        and abs(avail_bal - prev_ex_avail) < 0.01
        and ((not sync_balance_enabled) or abs(wallet_bal - cur_equity) < 0.01)
    )

    with db_conn() as conn:
        if unchanged_hb:
            pass
        elif sync_balance_enabled and wallet_bal >= 0:
            if not prev_sync_at:
                conn.execute(
                    """
                    UPDATE bot_accounts
                    SET capital_usd = ?, equity_usd = ?, peak_equity_usd = ?, daily_start_equity_usd = ?,
                        exchange_wallet_usd = ?, exchange_available_usd = ?,
                        last_exchange_sync_at = ?, last_exchange_error = '',
                        mt5_connected_at = ?, mt5_broker_info = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        wallet_bal, wallet_bal, wallet_bal, wallet_bal,
                        wallet_bal, avail_bal, now_iso, now_iso, broker_info[:140], now_iso, aid,
                    ),
                )
                balance_delta = round(wallet_bal - cur_equity, 2)
                flow_event = "INITIAL_EXCHANGE_SYNC"
            else:
                delta = round(wallet_bal - cur_equity, 2)
                flow_threshold = max(2.0, cur_equity * 0.005)
                # Guard against mistaking a real SL/TP trading loss/profit for a WITHDRAWAL/DEPOSIT
                # (which would wrongly reset Peak/Daily circuit-breaker baselines!).
                recent_cutoff = (now_dt - timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%SZ")
                rec_row = conn.execute(
                    "SELECT COALESCE(SUM(realized_pnl_usd), 0.0) AS rpnl, COUNT(*) AS cnt FROM bot_positions WHERE account_id = ? AND status = 'CLOSED' AND closed_at >= ?",
                    (aid, recent_cutoff),
                ).fetchone()
                recent_cnt = int(rec_row["cnt"] or 0) if rec_row else 0
                recent_rpnl = float(rec_row["rpnl"] or 0.0) if rec_row else 0.0
                likely_trading_pnl = (closed_externally > 0) or (
                    recent_cnt > 0
                    and (
                        abs(delta - recent_rpnl) < max(flow_threshold, abs(recent_rpnl) * 0.35)
                        or abs(delta) <= max(flow_threshold * 3.0, abs(recent_rpnl) * 0.45)
                    )
                )
                if abs(delta) >= flow_threshold and not likely_trading_pnl:
                    balance_delta = delta
                    realized_so_far = float(fresh.get("realized_pnl_usd") or 0.0)
                    new_cap = max(0.0, round(wallet_bal - realized_so_far, 2))
                    new_peak = max(wallet_bal, round(cur_peak + delta, 2))
                    new_day_start = max(10.0, round(cur_day_start + delta, 2)) if delta > 0 else max(0.0, round(cur_day_start + delta, 2))
                    clear_false_zero_pause = (
                        delta > 0 and wallet_bal >= 10.0 and cur_equity < 10.0
                        and "100.00%" in str(fresh.get("circuit_breaker_reason") or "")
                    )
                    conn.execute(
                        """
                        UPDATE bot_accounts
                        SET capital_usd = ?, equity_usd = ?, peak_equity_usd = ?, daily_start_equity_usd = ?,
                            exchange_wallet_usd = ?, exchange_available_usd = ?,
                            last_exchange_sync_at = ?, last_exchange_error = '',
                            mt5_connected_at = ?, mt5_broker_info = ?, updated_at = ?
                        WHERE id = ?
                        """,
                        (
                            new_cap, wallet_bal, new_peak, new_day_start,
                            wallet_bal, avail_bal, now_iso, now_iso, broker_info[:140], now_iso, aid,
                        ),
                    )
                    if clear_false_zero_pause:
                        conn.execute(
                            "UPDATE bot_accounts SET is_paused = 0, circuit_breaker_reason = '' WHERE id = ?",
                            (aid,),
                        )
                    flow_event = "DEPOSIT" if delta > 0 else "WITHDRAWAL"
                else:
                    prev_conn_iso = str(fresh.get("mt5_connected_at") or "").strip()
                    prev_conn_age = (now_dt - _parse_iso(prev_conn_iso)).total_seconds() if prev_conn_iso else 9e9
                    unchanged_quiet = (
                        bool(prev_conn_iso)
                        and prev_conn_age < 150.0
                        and closed_externally == 0
                        and partial_synced == 0
                        and sl_queued == 0
                        and str(fresh.get("last_exchange_error") or "") == ""
                        and str(fresh.get("mt5_broker_info") or "") == broker_info[:140]
                        and abs(wallet_bal - cur_equity) < 0.01
                        and abs(wallet_bal - float(fresh.get("exchange_wallet_usd") or 0.0)) < 0.01
                        and abs(avail_bal - float(fresh.get("exchange_available_usd") or 0.0)) < 0.01
                    )
                    if not unchanged_quiet:
                        conn.execute(
                            """
                            UPDATE bot_accounts
                            SET equity_usd = ?, peak_equity_usd = ?,
                                exchange_wallet_usd = ?, exchange_available_usd = ?,
                                last_exchange_sync_at = ?, last_exchange_error = '',
                                mt5_connected_at = ?, mt5_broker_info = ?, updated_at = ?
                            WHERE id = ?
                            """,
                            (
                                wallet_bal, round(max(cur_peak, wallet_bal), 2),
                                wallet_bal, avail_bal, now_iso, now_iso, broker_info[:140], now_iso, aid,
                            ),
                        )
        else:
            prev_conn_iso = str(fresh.get("mt5_connected_at") or "").strip()
            prev_conn_age = (now_dt - _parse_iso(prev_conn_iso)).total_seconds() if prev_conn_iso else 9e9
            unchanged_quiet = (
                bool(prev_conn_iso)
                and prev_conn_age < 150.0
                and closed_externally == 0
                and partial_synced == 0
                and sl_queued == 0
                and str(fresh.get("last_exchange_error") or "") == ""
                and str(fresh.get("mt5_broker_info") or "") == broker_info[:140]
                and abs(wallet_bal - float(fresh.get("exchange_wallet_usd") or 0.0)) < 0.01
                and abs(avail_bal - float(fresh.get("exchange_available_usd") or 0.0)) < 0.01
            )
            if not unchanged_quiet:
                conn.execute(
                    """
                    UPDATE bot_accounts
                    SET exchange_wallet_usd = ?, exchange_available_usd = ?,
                        last_exchange_sync_at = ?, last_exchange_error = '',
                        mt5_connected_at = ?, mt5_broker_info = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (wallet_bal, avail_bal, now_iso, now_iso, broker_info[:140], now_iso, aid),
                )

    pending_notifications: List[Tuple[str, str, str]] = []
    if flow_event == "DEPOSIT":
        msg = (
            f"💰 Phát hiện NẠP THÊM +${balance_delta:,.2f} vào tài khoản Exness/MT5 ({fresh['name']})! "
            f"Số dư mới: ${wallet_bal:,.2f} (Free Margin: ${avail_bal:,.2f}) — Bot đã tự nâng Lot cho các lệnh tiếp theo."
        )
        append_audit_log(
            user_id=uid, account_id=aid, event_type="MT5_DEPOSIT_DETECTED", severity="INFO", summary=msg,
            detail={"delta_usd": round(float(balance_delta), 2)},
        )
        if emit_notifications:
            notify_security_event(uid, f"💰 ĐỒNG BỘ TIỀN NẠP EXNESS/MT5 · {fresh['name']}", msg)
        else:
            pending_notifications.append((uid, f"💰 ĐỒNG BỘ TIỀN NẠP EXNESS/MT5 · {fresh['name']}", msg))
    elif flow_event == "WITHDRAWAL":
        msg = (
            f"💸 Phát hiện RÚT BỚT -${abs(balance_delta):,.2f} khỏi tài khoản Exness/MT5 ({fresh['name']})! "
            f"Số dư mới: ${wallet_bal:,.2f} — Đã tự điều chỉnh mốc Peak/Ngày để KHÔNG báo lỗi Drawdown giả."
        )
        append_audit_log(
            user_id=uid, account_id=aid, event_type="MT5_WITHDRAWAL_DETECTED", severity="INFO", summary=msg,
            detail={"delta_usd": round(-abs(float(balance_delta)), 2)},
        )
        if emit_notifications:
            notify_security_event(uid, f"💸 ĐỒNG BỘ TIỀN RÚT EXNESS/MT5 · {fresh['name']}", msg)
        else:
            pending_notifications.append((uid, f"💸 ĐỒNG BỘ TIỀN RÚT EXNESS/MT5 · {fresh['name']}", msg))

    return {
        "ok": True,
        "balance": wallet_bal,
        "equity": round(float(equity or wallet_bal), 2),
        "free_margin": avail_bal,
        "closed_externally": closed_externally,
        "partial_synced": partial_synced,
        "sl_queued": sl_queued,
        "balance_delta": balance_delta,
        "flow_event": flow_event,
        "synced_at": now_iso,
        "pending_notifications": pending_notifications,
    }


_CYCLE_RUN_LOCK = threading.Lock()


def run_bot_cycle(
    user_id: Optional[str] = None,
    account_id: Optional[str] = None,
    inject_evaluations: Optional[Dict[str, Dict[str, Any]]] = None,
    scan_mode: str = "full",
    on_before_lease_release: Optional[Any] = None,
) -> Dict[str, Any]:
    """
    Runs one complete audited scan & Risk-Sized Paper/Live Execution cycle.
    `scan_mode`:
    - "full" (default): full universe scan + open-position management (manual/local/tests).
    - "auto": Vercel-safe candle-gated scan — full universe ONLY when a timeframe's new
      4h/1D candle closes (persisted in runtime_settings so delayed crons never miss a bar),
      and lightweight open-position monitoring in between.
    - "positions": lightweight open-position management only (skips new-entry universe scans).
    """
    eff_scan_mode = str(scan_mode or "full").strip().lower()
    if eff_scan_mode not in ("full", "auto", "positions"):
        eff_scan_mode = "full"
    init_bot_db()
    acquired_local = False
    lease_key = "bot_cycle_lease_until_ts"
    lease_acquired = False
    my_lease_val = ""
    cron_buckets_snap: Dict[str, Any] = {}
    if inject_evaluations is None:
        acquired_local = _CYCLE_RUN_LOCK.acquire(blocking=False)
        if not acquired_local:
            return {
                "scanned_symbols": 0, "target_symbols": 0, "signals_found": 0,
                "opened": 0, "closed": 0, "accounts_processed": 0,
                "skipped": True, "reason": "cycle_already_running",
            }
        lease_reason = ""
        # Retry transient Cloud Vault OCC conflicts (e.g. concurrent MT5 heartbeat or UI snapshot) up to 3x
        # so an entire 20-30 min cron cycle is never dropped by a 200ms revision race!
        for _lease_try in range(3):
            now_lease = time.time()
            try:
                with vault_batch(force_pull=True, raise_on_occ=True):
                    try:
                        raw_lease = str(get_runtime_setting(lease_key, "0") or "0")
                        existing_until = float(raw_lease.split(":", 1)[0] or 0.0)
                    except Exception:
                        existing_until = 0.0
                    if existing_until > now_lease:
                        lease_reason = "cycle_lease_active"
                    else:
                        my_lease_val = f"{int(now_lease + 180)}:{uuid.uuid4().hex[:8]}"
                        set_runtime_setting(lease_key, my_lease_val)
                        lease_acquired = True
                        cron_buckets_snap.clear()
                        # Snapshot persisted candle buckets inside the same single pull!
                        for _bk in (
                            "cron_last_4h_bucket",
                            "cron_last_1h_bucket",
                            "cron_last_1d_crypto_bucket",
                            "cron_last_1d_vn_bucket",
                            "cron_last_us_open_date",
                            "cron_last_us_close_date",
                            "cron_last_post_ops_ts",
                        ):
                            cron_buckets_snap[_bk] = str(get_runtime_setting(_bk, "") or "")
                break
            except VaultOccConflictError:
                lease_acquired = False
                lease_reason = "cycle_lease_conflict"
                if _lease_try < 2:
                    time.sleep(0.18 * (_lease_try + 1))
                    continue
        if not lease_acquired:
            _CYCLE_RUN_LOCK.release()
            return {
                "scanned_symbols": 0, "target_symbols": 0, "signals_found": 0,
                "opened": 0, "closed": 0, "accounts_processed": 0,
                "skipped": True, "reason": lease_reason or "cycle_lease_active",
            }
    cycle_res: Optional[Dict[str, Any]] = None
    try:
        cycle_res = _run_bot_cycle_impl(
            user_id=user_id,
            account_id=account_id,
            inject_evaluations=inject_evaluations,
            scan_mode=eff_scan_mode,
            cron_buckets_snap=cron_buckets_snap,
        )
        return cycle_res
    finally:
        if lease_acquired:
            def _release_and_finalize() -> None:
                if (not my_lease_val) or str(get_runtime_setting(lease_key, "") or "") == my_lease_val:
                    set_runtime_setting(lease_key, "0")
                if callable(on_before_lease_release) and cycle_res is not None and not cycle_res.get("skipped"):
                    on_before_lease_release(cycle_res)
            try:
                with defer_telegram_notifications():
                    run_vault_atomic(_release_and_finalize, max_retries=3)
            except Exception:
                pass
        if acquired_local:
            _CYCLE_RUN_LOCK.release()


def _run_bot_cycle_impl(
    user_id: Optional[str] = None,
    account_id: Optional[str] = None,
    inject_evaluations: Optional[Dict[str, Dict[str, Any]]] = None,
    scan_mode: str = "full",
    cron_buckets_snap: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    # Batch initial account + open-position reads + Gold/Forex MT5 bar preload in ONE single read pass
    # (0 redundant Supabase pulls inside the setup loop or inside the 12-worker ThreadPoolExecutor!).
    preloaded_mt5_bars: Dict[Tuple[str, str], Tuple[List[Dict[str, Any]], bool]] = {}
    with vault_batch(force_pull=False):
        if account_id:
            acct = get_account(account_id, user_id)
            accounts = [acct] if acct else []
        else:
            accounts = list_accounts(user_id)

        if not accounts:
            if inject_evaluations is None:
                try:
                    now_empty = _utc_now()
                    with db_conn() as conn:
                        vn_uids = [str(r["user_id"]) for r in conn.execute("SELECT DISTINCT user_id FROM vn_holdings WHERE status = 'OPEN'").fetchall()]
                    if user_id:
                        vn_uids = [u for u in vn_uids if u == user_id]
                    for u_vn in vn_uids:
                        try:
                            maybe_send_vn_holdings_eod_alert(u_vn, now_dt=now_empty, force_send=False)
                        except Exception:
                            pass
                except Exception:
                    pass
            return {"scanned_symbols": 0, "target_symbols": 0, "signals_found": 0, "opened": 0, "closed": 0, "accounts_processed": 0, "scan_mode": scan_mode}

        acct_open_syms_map: Dict[str, List[str]] = {}
        with db_conn() as conn:
            for r_op in conn.execute("SELECT DISTINCT account_id, symbol FROM bot_positions WHERE status = 'OPEN'").fetchall():
                acct_open_syms_map.setdefault(str(r_op["account_id"]), []).append(str(r_op["symbol"]))

        for acct_m in accounts:
            strat_m = STRATEGY_CATALOG.get(acct_m["strategy"], STRATEGY_CATALOG["bot_gold_4h1d_keltner"])
            if str(strat_m.get("market") or "").upper() in ("GOLD", "FOREX"):
                mtf = str(strat_m.get("timeframe") or "4h").strip()
                mhtf = str(strat_m.get("htf_timeframe") or "").strip()
                mt5_cand_syms = list(dict.fromkeys(
                    list(strat_m.get("universe") or [])
                    + list(acct_m.get("custom_symbols") or [])
                    + acct_open_syms_map.get(acct_m["id"], [])
                ))
                for ms in mt5_cand_syms:
                    ms_u = str(ms).upper().strip()
                    if not ms_u:
                        continue
                    for tf_k in (mtf, mhtf):
                        if not tf_k or tf_k.upper() == "1W":
                            continue
                        tf_n = tf_k.upper() if tf_k.upper() in ("1D", "1W") else tf_k.lower()
                        if (ms_u, tf_n) not in preloaded_mt5_bars:
                            try:
                                r_bars, _, r_fresh = load_mt5_bars(ms_u, tf_k, max_quote_age_sec=900.0)
                                preloaded_mt5_bars[(ms_u, tf_n)] = (r_bars, r_fresh)
                            except Exception:
                                preloaded_mt5_bars[(ms_u, tf_n)] = ([], False)

    now_dt_pre = _utc_now()
    now_ts_pre = time.time()
    today_utc_pre = now_dt_pre.strftime("%Y-%m-%d")
    utc_hour_pre = now_dt_pre.hour
    utc_min_pre = now_dt_pre.minute
    utc_wd_pre = now_dt_pre.weekday()  # Mon=0 .. Sun=6
    us_close_ready_pre = (
        (utc_hour_pre > 20 or (utc_hour_pre == 20 and utc_min_pre >= 30))
        if bot_mt5_bridge._is_us_dst(now_dt_pre)
        else (utc_hour_pre > 21 or (utc_hour_pre == 21 and utc_min_pre >= 30))
    )
    cur_4h_bucket = int((now_ts_pre - 60) // (4 * 3600))
    cur_1h_bucket = int((now_ts_pre - 60) // 3600)
    cur_1d_bucket = int((now_ts_pre - 60) // (24 * 3600))
    buckets = dict(cron_buckets_snap or {})

    def _b_int(k: str) -> int:
        try:
            return int(float(buckets.get(k) or 0))
        except Exception:
            return 0

    full_scan_accts: set[str] = set()
    bucket_updates_by_acct: Dict[str, Dict[str, str]] = {}
    us_sess_open_cached: Optional[bool] = None
    gold_sess_open_cached: Optional[bool] = None

    scan_jobs: Dict[Tuple[str, str], str] = {}
    acct_symbols_map: Dict[str, List[str]] = {}
    acct_open_counts: Dict[str, int] = {}
    for acct in accounts:
        aid_i = acct["id"]
        strat_i = STRATEGY_CATALOG.get(acct["strategy"], STRATEGY_CATALOG["bot_gold_4h1d_keltner"])
        mkt_i = str(strat_i.get("market") or "").upper()
        tf_i = str(acct.get("timeframe") or strat_i.get("timeframe") or "1D").strip()
        need_full = True
        upd_b: Dict[str, str] = {}
        if inject_evaluations is None and scan_mode == "positions":
            need_full = False
        elif inject_evaluations is None and scan_mode == "auto":
            need_full = False
            if tf_i == "4h":
                if cur_4h_bucket > _b_int("cron_last_4h_bucket"):
                    if mkt_i == "CRYPTO":
                        sess_ok_i = True
                    else:
                        if gold_sess_open_cached is None:
                            gold_sess_open_cached, _ = bot_mt5_bridge.check_market_session_open(mkt_i or "GOLD")
                        sess_ok_i = gold_sess_open_cached
                    if sess_ok_i:
                        need_full = True
                        upd_b["cron_last_4h_bucket"] = str(cur_4h_bucket)
            elif tf_i == "1h":
                if cur_1h_bucket > _b_int("cron_last_1h_bucket"):
                    need_full = True
                    upd_b["cron_last_1h_bucket"] = str(cur_1h_bucket)
            elif mkt_i == "CRYPTO":
                if cur_1d_bucket > _b_int("cron_last_1d_crypto_bucket"):
                    need_full = True
                    upd_b["cron_last_1d_crypto_bucket"] = str(cur_1d_bucket)
            elif mkt_i == "US_STOCK":
                if us_sess_open_cached is None:
                    us_sess_open_cached, _ = bot_mt5_bridge.check_market_session_open("US_STOCK")
                if us_sess_open_cached and buckets.get("cron_last_us_open_date") != today_utc_pre:
                    need_full = True
                    upd_b["cron_last_us_open_date"] = today_utc_pre
                elif utc_wd_pre < 5 and us_close_ready_pre and buckets.get("cron_last_us_close_date") != today_utc_pre:
                    need_full = True
                    upd_b["cron_last_us_close_date"] = today_utc_pre
            elif mkt_i == "VN_STOCK":
                if utc_wd_pre < 5 and utc_hour_pre >= 8 and cur_1d_bucket > _b_int("cron_last_1d_vn_bucket"):
                    need_full = True
                    upd_b["cron_last_1d_vn_bucket"] = str(cur_1d_bucket)
            else:
                if cur_4h_bucket > _b_int("cron_last_4h_bucket"):
                    need_full = True
                    upd_b["cron_last_4h_bucket"] = str(cur_4h_bucket)
        if need_full:
            full_scan_accts.add(aid_i)
            if upd_b:
                bucket_updates_by_acct[aid_i] = upd_b

        open_syms = list(acct_open_syms_map.get(aid_i, []))
        acct_open_counts[aid_i] = len(open_syms)
        if need_full:
            syms = _resolve_symbols_for_account(acct)
            merged = list(dict.fromkeys(syms + open_syms))
        else:
            merged = list(dict.fromkeys(open_syms))
        acct_symbols_map[aid_i] = merged
        for s in merged:
            scan_jobs[(s, acct["strategy"])] = acct["direction"]

    eval_results: Dict[Tuple[str, str], Dict[str, Any]] = {}
    if inject_evaluations is not None:
        for (sym, strat_id) in scan_jobs:
            if sym in inject_evaluations:
                eval_results[(sym, strat_id)] = inject_evaluations[sym]
    elif scan_jobs:
        # Pre-warm macro/regime caches ONCE before launching 12 scan workers (eliminates 12x cold-start herd!)
        active_strats = {st_id for (_, st_id) in scan_jobs}
        warm_fns = []
        if "bot_crypto_1d_supertrend" in active_strats:
            warm_fns.append(_get_btc_regime_data)
        if "us_mega15_1d_rsi2" in active_strats:
            warm_fns.append(_get_spy_regime_data)
        if "bot_gold_4h1d_keltner" in active_strats:
            warm_fns.append(_get_gold_macro_regime_data)
        if warm_fns:
            with ThreadPoolExecutor(max_workers=len(warm_fns)) as wpool:
                for wf in [wpool.submit(fn) for fn in warm_fns]:
                    try:
                        wf.result()
                    except Exception:
                        pass

        # Keep high I/O concurrency (network fetches wait on Binance/Yahoo, NOT CPU!):
        # 4 workers caused 50-156 symbol scans to exceed 55s timeouts & freeze last_run_at!
        scan_workers = 12 if os.environ.get("VERCEL") == "1" else 16
        with ThreadPoolExecutor(max_workers=min(scan_workers, max(1, len(scan_jobs)))) as pool:
            fut_map = {
                pool.submit(_evaluate_symbol_live, sym, strat_id, "BOTH", preloaded_mt5_bars): (sym, strat_id)
                for (sym, strat_id) in scan_jobs
            }
            for fut in as_completed(fut_map):
                key = fut_map[fut]
                try:
                    res = fut.result()
                    if res:
                        eval_results[key] = res
                except Exception:
                    continue

    total_signals = 0
    total_opened = 0
    total_closed = 0
    account_errors: List[str] = []
    pending_bucket_updates: Dict[str, str] = {}
    now_dt = _utc_now()
    now_iso = _utc_iso()

    has_any_4h_acct = any(
        str(a.get("timeframe") or STRATEGY_CATALOG.get(a["strategy"], {}).get("timeframe") or "").strip() == "4h"
        for a in accounts
    )
    quiet_4h_ok = (not has_any_4h_acct) or (cur_4h_bucket <= _b_int("cron_last_4h_bucket"))

    for acct in accounts:
     acct_is_pos_only = (inject_evaluations is None and acct["id"] not in full_scan_accts)
     is_binance_live_acct = _is_live_binance_account(acct)
     # On quiet positions-only ticks with 0 open positions (outside 4h boundary), skip redundant DB/exchange churn!
     if (
         acct_is_pos_only
         and acct_open_counts.get(acct["id"], 0) == 0
         and quiet_4h_ok
         and not is_binance_live_acct
     ):
         continue
     _occ_max = 1 if is_binance_live_acct else 3
     for _occ_try in range(_occ_max):
      tg_defer_ctx = None
      acct_batch_ctx = None
      deferred_mtm_rows: List[Tuple[Any, ...]] = []
      _snap_counters = (total_signals, total_opened, total_closed)
      try:
        aid = acct["id"]
        uid = acct["user_id"]
        strat_id = acct["strategy"]
        strat = STRATEGY_CATALOG.get(strat_id, STRATEGY_CATALOG["bot_gold_4h1d_keltner"])

        # Coalesce fast local/MT5/Paper account DB mutations into ONE atomic Cloud Vault pull+push
        # AFTER the slow parallel market scan finishes, deferring Telegram HTTP until AFTER push!
        # On OCC conflict, abort without sending fake Telegram fill alerts, re-pull fresh state, and retry!
        if not is_binance_live_acct:
            tg_defer_ctx = defer_telegram_notifications()
            tg_defer_ctx.__enter__()
            acct_batch_ctx = vault_batch(force_pull=(inject_evaluations is None or _occ_try > 0), raise_on_occ=True)
            acct_batch_ctx.__enter__()
            acct = get_account(aid, uid) or acct

        # 0. Real-Money Exchange Reconciliation (Sync real balance, deposits/withdrawals, ghost SL closes, missing SL watchdog!)
        # FAIL-CLOSED: If live Binance reconciliation fails (network/503/451/auth), skip trading this account on this tick
        # rather than firing blind orders or Pyramid/Trail updates against stale DB state!
        external_ex_positions: Dict[str, Dict[str, Any]] = {}
        if is_binance_live_acct:
            if acct_is_pos_only and acct_open_counts.get(aid, 0) == 0 and quiet_4h_ok:
                break
            rec = reconcile_binance_account(acct)
            if rec.get("ok"):
                total_closed += int(rec.get("closed_externally") or 0)
                external_ex_positions = rec.get("external_positions") or {}
                acct = get_account(aid, uid) or acct
            elif inject_evaluations is None:
                account_errors.append(f"{acct.get('name', aid)}: {rec.get('error', 'Reconciliation failed')}")
                continue

        # Surface alert if a Crypto Futures account received ZERO verified Futures candles (e.g. fapi blocked / spot fallback rejected)
        if inject_evaluations is None and str(strat.get("market") or "").upper() == "CRYPTO":
            _acct_syms = acct_symbols_map.get(aid, [])
            if _acct_syms and not any((s, strat_id) in eval_results for s in _acct_syms):
                _notify_security_throttled(
                    uid,
                    f"fut_kline_fail:{aid}",
                    f"⚠️ KHÔNG LẤY ĐƯỢC NẾN BINANCE FUTURES · {acct['name']}",
                    f"Tất cả {len(_acct_syms)} mã Crypto đều không lấy được nến trực tiếp từ fapi.binance.com (đã chặn fallback Spot để tránh lệch giá basis). SL/TP gốc trên Binance vẫn bảo vệ lệnh 24/7 — hãy kiểm tra Region Vercel / BOT_BINANCE_PROXY_URL!",
                    3600.0,
                )

        # 1. Manage existing OPEN positions
        with db_conn() as conn:
            open_rows = [dict(r) for r in conn.execute("SELECT * FROM bot_positions WHERE account_id = ? AND status = 'OPEN'", (aid,)).fetchall()]

        open_symbols: Dict[str, str] = {}  # sym -> side
        open_kinds: Dict[str, str] = {}  # sym -> 'TR' / 'MR'
        existing_notional = 0.0
        current_open_risk_usd = 0.0
        current_locked_profit_usd = 0.0
        same_side_open_risk_usd: Dict[str, float] = {"LONG": 0.0, "SHORT": 0.0}
        total_upnl = 0.0
        pyr_margin_used = 0.0
        total_open_notional_live = sum(float(p.get("notional_usd") or 0.0) for p in open_rows)
        # Include user's manual external positions on Binance so Bot NEVER collides or over-leverages!
        for ext_sym, ext_p in external_ex_positions.items():
            open_symbols[ext_sym] = str(ext_p.get("side") or "LONG").upper()
            ext_not = float(ext_p.get("notional") or 0.0)
            existing_notional += ext_not
            total_open_notional_live += ext_not
        mt5_sess_open_for_acct = True
        if _is_mt5_bridge_account(acct) and inject_evaluations is None:
            mt5_sess_open_for_acct, _ = bot_mt5_bridge.check_market_session_open(strat.get("market", ""))
        for pos in open_rows:
          try:
            sym = pos["symbol"]
            pos_kind = str(pos.get("entry_kind") or "TR").upper()
            ev = eval_results.get((sym, strat_id))
            if not ev:
                pos_sd_fb = pos["side"].upper()
                open_symbols[sym] = pos_sd_fb
                open_kinds[sym] = pos_kind
                existing_notional += float(pos.get("notional_usd") or 0.0)
                r_fb = _calc_position_open_risk_usd(pos)
                current_open_risk_usd += r_fb
                current_locked_profit_usd += _calc_position_locked_profit_usd(pos)
                same_side_open_risk_usd[pos_sd_fb] = same_side_open_risk_usd.get(pos_sd_fb, 0.0) + r_fb
                total_upnl += float(pos.get("unrealized_pnl_usd") or 0.0)
                continue

            live_p = float(ev["live_price"])
            # Cross-market Spot vs Futures Guard: Yahoo GC=F/SI=F futures often trade $20-$50 away from Exness Spot XAUUSD/XAGUSD!
            # When MT5 EA bars are unavailable and Yahoo fallback kicked in (either "yahoo:live" or "exness_fallback:yahoo"),
            # skip software price-level triggers (SL/BE/StepSL/Pyr/Trail) while server-side Exness Hard SL remains active 24/7!
            ev_origin_l = str(ev.get("origin") or "").lower()
            canon_metal_sym = bot_mt5_bridge.normalize_mt5_symbol(str(sym))
            if (
                _is_mt5_bridge_account(acct)
                and (not ev_origin_l.startswith("mt5:"))
                and ("yahoo" in ev_origin_l)
                and canon_metal_sym in ("XAUUSD", "XAGUSD")
            ):
                pos_sd_yh = pos["side"].upper()
                open_symbols[sym] = pos_sd_yh
                open_kinds[sym] = pos_kind
                existing_notional += float(pos.get("notional_usd") or 0.0)
                r_yh = _calc_position_open_risk_usd(pos)
                current_open_risk_usd += r_yh
                current_locked_profit_usd += _calc_position_locked_profit_usd(pos)
                same_side_open_risk_usd[pos_sd_yh] = same_side_open_risk_usd.get(pos_sd_yh, 0.0) + r_yh
                total_upnl += float(pos.get("unrealized_pnl_usd") or 0.0)
                _notify_security_throttled(
                    uid,
                    f"mt5_yh_fb:{aid}:{sym}",
                    f"⚠️ TẠM DÙNG NGUỒN GIÁ YAHOO CHO {sym}",
                    f"Mất nến trực tiếp Exness MT5 cho {sym} (tạm fallback Futures Yahoo GC=F/SI=F chênh Spot). Bot tạm giữ nguyên SL gốc trên Exness và bỏ qua dời SL/BE phần mềm tới khi EA kết nối lại.",
                    1800.0,
                )
                continue

            # Bad-Tick / Data-Glitch Circuit Breaker (>35% single-cycle price jump on unverified feed):
            # Confirm genuine crashes via independent Binance markPrice or a different closed bar before overriding!
            last_ref_p = float(pos.get("current_price") or pos.get("entry_price") or 0.0)
            if last_ref_p > 0 and live_p > 0 and (abs(live_p - last_ref_p) / last_ref_p) > 0.35:
                move_confirmed = False
                if _is_live_binance_account(acct, sym):
                    mk_ok_bt, mk_data_bt = bot_binance._http_request(
                        f"{bot_binance._base_url_for_mode(acct['mode'], aid)}/fapi/v1/premiumIndex?symbol={sym}",
                        method="GET",
                        timeout=4,
                    )
                    if mk_ok_bt and isinstance(mk_data_bt, dict):
                        mk_px_bt = float(mk_data_bt.get("markPrice") or 0.0)
                        if mk_px_bt > 0 and (abs(live_p - mk_px_bt) / mk_px_bt) <= 0.10:
                            move_confirmed = True
                else:
                    ev_c_bt = float(ev.get("eval_close") or 0.0)
                    ev_bt_ts = int(ev.get("eval_bar_ts") or 0)
                    ev_lt_ts = int(ev.get("live_bar_ts") or 0)
                    if ev_c_bt > 0 and ev_bt_ts > 0 and ev_lt_ts > 0 and ev_bt_ts != ev_lt_ts:
                        if (abs(live_p - ev_c_bt) / max(ev_c_bt, 1e-9)) <= 0.15:
                            move_confirmed = True
                if not move_confirmed:
                    msg_bt = f"Bỏ qua giá bất thường {sym}: {last_ref_p:,.4f} → {live_p:,.4f} (>35% trong 1 chu kỳ) — chờ tick chuẩn tiếp theo."
                    append_audit_log(
                        user_id=uid,
                        account_id=aid,
                        event_type="BAD_TICK_SKIPPED",
                        severity="WARN",
                        summary=msg_bt,
                    )
                    _notify_security_throttled(uid, f"bad_tick:{aid}:{sym}", f"⚠️ LỌC GIÁ BẤT THƯỜNG · {sym}", msg_bt, 1800.0)
                    pos_sd_bt = pos["side"].upper()
                    open_symbols[sym] = pos_sd_bt
                    open_kinds[sym] = pos_kind
                    existing_notional += float(pos.get("notional_usd") or 0.0)
                    r_bt = _calc_position_open_risk_usd(pos)
                    current_open_risk_usd += r_bt
                    current_locked_profit_usd += _calc_position_locked_profit_usd(pos)
                    same_side_open_risk_usd[pos_sd_bt] = same_side_open_risk_usd.get(pos_sd_bt, 0.0) + r_bt
                    total_upnl += float(pos.get("unrealized_pnl_usd") or 0.0)
                    continue
            eval_c = float(ev["eval_close"])
            eval_h = float(ev["eval_high"])
            eval_l = float(ev["eval_low"])
            cur_atr = float(ev.get("atr") or pos.get("atr_at_entry") or 0.0)
            eval_bar_ts = int(ev.get("eval_bar_ts") or int(now_dt.timestamp() * 1000))
            side = pos["side"].upper()
            qty = float(pos["qty"])
            entry_p = float(pos["entry_price"])
            init_entry_p = float(pos.get("init_entry_price") or 0.0) or entry_p
            init_qty_p = float(pos.get("init_qty") or 0.0) or qty
            pyr_done = bool(pos.get("pyr_done"))
            fee_paid = float(pos.get("fee_paid_usd") or 0.0)
            margin = max(float(pos["margin_usd"]), 1e-6)

            # Accrue 8h Funding
            funding_paid = float(pos.get("funding_paid_usd") or 0.0)
            last_f_dt = _parse_iso(pos.get("last_funding_at") or pos["opened_at"])
            hours_elapsed = (now_dt - last_f_dt).total_seconds() / 3600.0
            last_f_iso = pos.get("last_funding_at") or pos["opened_at"]
            if hours_elapsed >= 8.0 and strat["default_funding_8h"] > 0:
                periods = int(hours_elapsed // 8)
                funding_paid += abs(qty * live_p) * strat["default_funding_8h"] * periods
                last_f_iso = (last_f_dt + timedelta(hours=8 * periods)).strftime("%Y-%m-%dT%H:%M:%SZ")

            exit_reason = None
            exit_p = live_p
            hard_sl = float(pos["hard_stop_price"] or 0.0)
            close_sl = float(pos["stop_loss_price"] or 0.0)
            tp = float(pos["take_profit_price"] or 0.0)
            # V3.3 Auto-Upgrade Backfill: attach SHORT TR Hard TP (+4.0R) to already-open pre-V3.3 SHORT positions seamlessly!
            s_htp_cfg = float(strat.get("short_hard_tp_r") or 0.0)
            sl_d_bf = float(pos.get("init_sl_dist") or 0.0) or abs(init_entry_p - hard_sl)
            if side == "SHORT" and pos_kind == "TR" and s_htp_cfg > 0.0 and tp <= 0.0 and init_entry_p > 0.0 and sl_d_bf > 0.0:
                bf_tp = _round_px(init_entry_p - s_htp_cfg * sl_d_bf)
                if bf_tp > 0.0:
                    tp = bf_tp
                    with db_conn() as conn:
                        conn.execute("UPDATE bot_positions SET take_profit_price = ? WHERE id = ?", (tp, pos["id"]))
                    if _is_live_binance_account(acct, sym) and live_p > tp:
                        bot_binance.place_reduce_only_limit_tp(acct["id"], acct["mode"], sym, side, qty, tp)
            opened_dt = _parse_iso(pos.get("opened_at") or now_iso)
            opened_ms = int(opened_dt.timestamp() * 1000)
            bar_close_ms = int(ev.get("eval_bar_close_ms") or (eval_bar_ts + int(strat.get("bar_ms") or (4 * 3600 * 1000))))
            # BUG FIX #1: Only use closed-bar extremes (eval_l/eval_h/eval_c) if that closed bar
            # finished strictly AFTER the position was opened! Otherwise check live_p only.
            bar_after_open = bar_close_ms > (opened_ms + 60_000)
            days_held = (now_dt - opened_dt).total_seconds() / 86400.0

            is_live_managed = _is_live_binance_account(acct, sym) or _is_mt5_bridge_account(acct)

            def _confirm_live_binance_sl_backstop(is_long_side: bool, sl_level: float, cur_last: float) -> Tuple[bool, float]:
                """
                On LIVE Binance, server holds STOP_MARKET(workingType=MARK_PRICE).
                If Last Price briefly wicks below/above hard_sl while MARK_PRICE is still safe,
                NEVER panic-close at market and defeat wick protection!
                Conversely, if MARK_PRICE ALSO breached hard_sl (meaning server STOP_MARKET failed to trigger!),
                fire software MARKET backstop immediately!
                """
                if not _is_live_binance_account(acct, sym):
                    return True, (min(sl_level, cur_last) if is_long_side else max(sl_level, cur_last))
                mk_ok, mk_data = bot_binance._http_request(
                    f"{bot_binance._base_url_for_mode(acct['mode'], aid)}/fapi/v1/premiumIndex?symbol={sym}",
                    method="GET",
                    timeout=4,
                )
                if mk_ok and isinstance(mk_data, dict):
                    mk_px = float(mk_data.get("markPrice") or 0.0)
                    if mk_px > 0:
                        if is_long_side:
                            return (mk_px <= sl_level), min(sl_level, mk_px)
                        return (mk_px >= sl_level), max(sl_level, mk_px)
                # If premiumIndex unreachable, only fire software backstop if Last Price is >=0.5% past SL
                if is_long_side:
                    return (cur_last <= sl_level * 0.995), cur_last
                return (cur_last >= sl_level * 1.005), cur_last

            if side == "LONG" and strat_id == "vn_sniper_1d":
                # V3.6 VN Sniper Exit Engine: exact VN trading-session T+2.5 + closed-bar peak ONLY (never intraday live_p!)
                vn_now_dt = now_dt + timedelta(hours=7)
                vn_open_d = (opened_dt + timedelta(hours=7)).date()
                vn_cur_d = vn_now_dt.date()
                vn_sess_held = sum(
                    1 for k in range(1, max(0, (vn_cur_d - vn_open_d).days) + 1)
                    if (vn_open_d + timedelta(days=k)).weekday() < 5
                )
                vn_t25_ok = (vn_sess_held >= 3) or (vn_sess_held == 2 and vn_now_dt.hour >= 13)
                vn_best = max(float(pos.get("best_price") or entry_p), eval_h if bar_after_open else entry_p)
                vn_be_locked = (close_sl > entry_p) or (bar_after_open and vn_t25_ok and eval_c >= entry_p * 1.05)
                vn_base_sl = round(entry_p * 0.93, 2)
                vn_be_sl = round(entry_p * 1.005, 2) if vn_be_locked else 0.0
                vn_chand_sl = round(vn_best - 2.0 * cur_atr, 2) if cur_atr > 0 else 0.0
                vn_eff_sl = max(vn_base_sl, vn_be_sl, vn_chand_sl)
                if bar_after_open and vn_t25_ok and vn_eff_sl > 0 and eval_c <= vn_eff_sl:
                    if vn_chand_sl >= max(vn_base_sl, vn_be_sl):
                        exit_reason = "VN_CHANDELIER_2ATR"
                    elif vn_be_locked and vn_be_sl >= vn_base_sl:
                        exit_reason = "VN_BE_LOCK_05"
                    else:
                        exit_reason = "VN_CLOSE_SL_7PCT"
                    exit_p = eval_c
            elif side == "LONG":
                # On LIVE Binance/MT5, server holds STOP_MARKET (MARK_PRICE) — do NOT defeat wick-hunt
                # protection using an old Last-Price eval_l/eval_h wick! Use MARK_PRICE confirmation before backstop close.
                raw_sl_hit = (hard_sl > 0) and (live_p <= hard_sl or ((not is_live_managed) and bar_after_open and eval_l <= hard_sl))
                sl_hit = False
                sl_exec_px = hard_sl
                if raw_sl_hit:
                    if is_live_managed and _is_live_binance_account(acct, sym):
                        sl_hit, sl_exec_px = _confirm_live_binance_sl_backstop(True, hard_sl, live_p)
                    else:
                        sl_hit = True
                        sl_exec_px = min(hard_sl, live_p) if live_p <= hard_sl else hard_sl
                tp_hit = (tp > 0) and (live_p >= tp or ((not is_live_managed) and bar_after_open and eval_h >= tp))
                if sl_hit:
                    exit_reason = "HARD_STOP_LOSS_BACKSTOP" if _is_live_binance_account(acct, sym) else "HARD_STOP_LOSS"
                    exit_p = sl_exec_px
                elif tp_hit:
                    exit_reason, exit_p = "HARD_TAKE_PROFIT", max(tp, live_p) if live_p >= tp else tp
                elif (
                    close_sl > 0
                    and bar_after_open
                    and eval_c <= close_sl
                    and (hard_sl <= 0 or close_sl > hard_sl * 1.0001)
                    and live_p <= close_sl * 1.002
                ):
                    exit_reason, exit_p = "CLOSE_SL_ATR", eval_c
                elif pos_kind == "MR":
                    # MR Dip-Buyer / BullMR exits independently from Trend rules (Gold 3D / Crypto 10D / US 16D)!
                    mr_max_d = float(strat.get("mr_long_max_days") or 10.0)
                    if bar_after_open and ev.get("mr_exit_long"):
                        exit_reason, exit_p = "MR_SIGNAL_EXIT", live_p
                    elif days_held >= mr_max_d:
                        exit_reason, exit_p = f"MR_TIME_EXIT_{int(round(mr_max_d))}D", live_p
                elif bar_after_open and ev.get("exit_long_signal"):
                    exit_reason, exit_p = "SIGNAL_EXIT", live_p
                else:
                    pp_min_r = float(ev.get("profit_protect_min_r") or 0.0)
                    pp_min_pct = float(ev.get("profit_protect_min_pct") or 0.0)
                    pp_sl_d = float(pos.get("init_sl_dist") or 0.0)
                    pp_long_ok = bool(bar_after_open and ev.get("profit_protect_long") and live_p > entry_p)
                    pp_hit_r = (
                        pp_long_ok
                        and pp_min_r > 0.0
                        and pos_kind == "TR"
                        and pp_sl_d > 0.0
                        and ((eval_c - entry_p) / pp_sl_d) >= pp_min_r
                    )
                    pp_hit_pct = (
                        pp_long_ok
                        and pp_min_pct > 0.0
                        and entry_p > 0.0
                        and (((eval_c / entry_p) - 1.0) * 100.0) >= pp_min_pct
                        and (strat_id != "vn_sniper_1d" or days_held >= 2.0)
                    )
                    if pp_hit_r or pp_hit_pct:
                        exit_reason = str(ev.get("profit_protect_reason") or "PROFIT_PROTECT_EXHAUST")
                        exit_p = live_p
                    elif (
                        bar_after_open
                        and ev.get("climax_lock_long")
                        and live_p > entry_p
                        and float(pos.get("init_sl_dist") or 0.0) > 0
                        and (max(float(pos.get("best_price") or entry_p), eval_h) - entry_p) / float(pos["init_sl_dist"]) >= 3.0
                    ):
                        exit_reason, exit_p = "CLIMAX_LOCK_RSI2", live_p
                    elif strat_id == "us_mega15_1d_rsi2" and days_held >= 16.0:
                        exit_reason, exit_p = "TIME_EXIT_12D", live_p
            else:
                raw_sl_hit = (hard_sl > 0) and (live_p >= hard_sl or ((not is_live_managed) and bar_after_open and eval_h >= hard_sl))
                sl_hit = False
                sl_exec_px = hard_sl
                if raw_sl_hit:
                    if is_live_managed and _is_live_binance_account(acct, sym):
                        sl_hit, sl_exec_px = _confirm_live_binance_sl_backstop(False, hard_sl, live_p)
                    else:
                        sl_hit = True
                        sl_exec_px = max(hard_sl, live_p) if live_p >= hard_sl else hard_sl
                tp_hit = (tp > 0) and (live_p <= tp or ((not is_live_managed) and bar_after_open and eval_l <= tp))
                if sl_hit:
                    exit_reason = "HARD_STOP_LOSS_BACKSTOP" if _is_live_binance_account(acct, sym) else "HARD_STOP_LOSS"
                    exit_p = sl_exec_px
                elif tp_hit:
                    exit_reason, exit_p = "HARD_TAKE_PROFIT", min(tp, live_p) if live_p <= tp else tp
                elif (
                    close_sl > 0
                    and bar_after_open
                    and eval_c >= close_sl
                    and (hard_sl <= 0 or close_sl < hard_sl * 0.9999)
                    and live_p >= close_sl * 0.998
                ):
                    exit_reason, exit_p = "CLOSE_SL_ATR", eval_c
                elif bar_after_open and ev.get("exit_short_signal"):
                    exit_reason, exit_p = "SIGNAL_EXIT", live_p
                else:
                    pp_min_r = float(ev.get("profit_protect_min_r") or 0.0)
                    pp_sl_d = float(pos.get("init_sl_dist") or 0.0)
                    pp_short_hit = (
                        bar_after_open
                        and bool(ev.get("profit_protect_short"))
                        and pos_kind == "TR"
                        and live_p < entry_p
                        and pp_min_r > 0.0
                        and pp_sl_d > 0.0
                        and ((entry_p - eval_c) / pp_sl_d) >= pp_min_r
                    )
                    if pp_short_hit:
                        exit_reason = str(ev.get("profit_protect_reason") or "PROFIT_PROTECT_EXHAUST")
                        exit_p = live_p
                    elif pos_kind == "MR" and strat_id == "bot_gold_4h1d_keltner" and days_held >= float(strat.get("mr_short_max_days") or 3.0):
                        exit_reason, exit_p = "MR_TIME_EXIT_3D", live_p
                    elif bar_after_open and ev.get("panic_cover_short") and days_held >= 1.5 and live_p < entry_p:
                        exit_reason, exit_p = "PANIC_COVER_RSI2", live_p

            # On Exness MT5 non-24/7 markets (US Stocks / Gold weekend & rollover), never fire a software CLOSE
            # while Exness market is closed (would get rejected with 10018 while prematurely closing the DB row!).
            # Server-side Hard SL remains active on Exness; software exit fires right when session opens (NEXT_OPEN_MARKET!).
            if exit_reason and _is_mt5_bridge_account(acct) and (not mt5_sess_open_for_acct):
                exit_reason = None

            if exit_reason:
                pos["funding_paid_usd"] = funding_paid
                c_res = _close_position_internal(acct, pos, exit_p, exit_reason, bar_ts_for_cooldown=eval_bar_ts)
                if not c_res.get("exchange_close_failed"):
                    total_closed += 1
                    total_open_notional_live = max(0.0, total_open_notional_live - float(pos.get("notional_usd") or 0.0))
                else:
                    open_symbols[sym] = side
                    open_kinds[sym] = pos_kind
                    existing_notional += float(pos.get("notional_usd") or 0.0)
                    r_fail = _calc_position_open_risk_usd(pos)
                    current_open_risk_usd += r_fail
                    same_side_open_risk_usd[side] = same_side_open_risk_usd.get(side, 0.0) + r_fail
                    total_upnl += float(pos.get("unrealized_pnl_usd") or 0.0)
            else:
                # 2-Tier / 3-Tier Asymmetric Scale-Out + SL Lock + Chandelier Runner
                partial_r_cfg, partial_frac, partial2_r_cfg, partial2_frac, side_trail_mult, side_trail_after_partial = _strat_side_exit_cfg(strat, side)
                use_partial = bool(acct.get("use_partial_tp_runner", True)) and partial_r_cfg > 0
                partial_done = bool(pos.get("partial_tp_done"))
                partial_tp_p = float(pos.get("partial_tp_price") or 0.0)
                partial2_done = bool(pos.get("partial_tp2_done"))
                partial2_tp_p = float(pos.get("partial_tp2_price") or 0.0)
                realized_part = float(pos.get("realized_partial_usd") or 0.0)
                notional_now = float(pos.get("notional_usd") or 0.0)
                new_hard_sl = hard_sl
                new_close_sl = close_sl
                sl_dist_pos = float(pos.get("init_sl_dist") or 0.0) or abs(entry_p - hard_sl)

                def _execute_partial_tier(tp_price_target: float, slice_ratio_of_cur: float, init_pct_display: int, r_mult_disp: float, new_sl_floor: float, rem_note: str) -> bool:
                    nonlocal qty, margin, notional_now, realized_part, new_hard_sl, new_close_sl
                    part_qty = qty * slice_ratio_of_cur
                    part_margin = margin * slice_ratio_of_cur
                    sl_target = max(new_hard_sl, new_sl_floor) if side == "LONG" else (min(new_hard_sl, new_sl_floor) if new_hard_sl > 0 else new_sl_floor)
                    actual_exec_part = True

                    be_sl_synced = True
                    if _is_live_binance_account(acct, sym):
                        pt_res = bot_binance.execute_partial_tp_and_breakeven(
                            acct["id"], acct["mode"], sym, side, part_qty, sl_target
                        )
                        if not pt_res.get("ok"):
                            msg_ptr = f"Chưa chốt từng phần {sym} trên Binance ({pt_res.get('error', '')}) — giữ nguyên vị thế & thử lại nhịp sau."
                            append_audit_log(
                                user_id=uid,
                                account_id=aid,
                                event_type="PARTIAL_TP_RETRY_LATER",
                                severity="WARN",
                                summary=msg_ptr,
                            )
                            _notify_security_throttled(uid, f"pt_retry:{aid}:{sym}", f"⚠️ CHƯA CHỐT ĐƯỢC TP TỪNG PHẦN · {sym}", msg_ptr, 1800.0)
                            return False
                        if float(pt_res.get("fill_price") or 0.0) > 0:
                            tp_price_target = float(pt_res["fill_price"])
                        if float(pt_res.get("executed_qty") or 0.0) > 0:
                            exec_pt_q = min(qty, float(pt_res["executed_qty"]))
                            part_qty = exec_pt_q
                            slice_ratio_of_cur = part_qty / max(qty, 1e-12)
                            part_margin = margin * slice_ratio_of_cur
                        if pt_res.get("server_be_sl_attached") is False:
                            be_sl_synced = False
                            msg_sl_fail = f"{sym}: Đã chốt {init_pct_display}% trên Binance nhưng CHƯA cập nhật được SL mới @ {sl_target:,.4f} — giữ mốc SL cũ trong DB để đồng bộ lại!"
                            append_audit_log(
                                user_id=uid,
                                account_id=aid,
                                event_type="PARTIAL_TP_SL_SYNC_FAILED",
                                severity="CRITICAL",
                                summary=msg_sl_fail,
                            )
                            notify_security_event(uid, f"🚨 LỖI DỜI SL SAU CHỐT TP · {sym}", msg_sl_fail)
                    elif _is_mt5_bridge_account(acct):
                        if not mt5_sess_open_for_acct:
                            return False
                        mt5_part = bot_mt5_bridge.compute_mt5_lots(sym, part_qty, strat.get("market", ""))
                        mt5_rem = bot_mt5_bridge.compute_mt5_lots(sym, max(0.0, qty - part_qty), strat.get("market", ""))
                        min_l = float(mt5_part["min_lot"])
                        if float(mt5_part["rounded_lots"]) >= min_l and float(mt5_rem["rounded_lots"]) >= min_l:
                            enqueue_mt5_command(
                                account_id=aid, action="PARTIAL_CLOSE", symbol=sym, side=side,
                                lots=float(mt5_part["rounded_lots"]), stop_loss=sl_target, position_id=pos["id"],
                            )
                        else:
                            # Non-splittable minimum lot (e.g. 0.01 lot Gold): lock SL only, NEVER close 100% by mistake!
                            enqueue_mt5_command(
                                account_id=aid, action="UPDATE_SL", symbol=sym, side=side,
                                stop_loss=sl_target, position_id=pos["id"],
                            )
                            actual_exec_part = False

                    if be_sl_synced:
                        if side == "LONG":
                            new_hard_sl = max(new_hard_sl, new_sl_floor)
                            new_close_sl = max(new_close_sl, new_sl_floor)
                        else:
                            new_hard_sl = min(new_hard_sl, new_sl_floor) if new_hard_sl > 0 else new_sl_floor
                            new_close_sl = min(new_close_sl, new_sl_floor) if new_close_sl > 0 else new_sl_floor

                    if not actual_exec_part:
                        append_audit_log(
                            user_id=uid,
                            account_id=aid,
                            event_type="PARTIAL_TP_SL_LOCK_ONLY",
                            severity="INFO",
                            summary=f"{sym}: Khối lượng tối thiểu MT5 không tách đôi được — đã khóa SL bảo vệ @ {new_hard_sl:,.4f} thay vì đóng 100% lệnh.",
                        )
                        return True

                    gross_part = (tp_price_target - entry_p) * part_qty if side == "LONG" else (entry_p - tp_price_target) * part_qty
                    part_fee = abs(part_qty * tp_price_target) * strat["fee_maker"]
                    net_part = gross_part - part_fee
                    realized_part += net_part
                    qty -= part_qty
                    margin = margin * (1.0 - slice_ratio_of_cur)
                    notional_now = abs(qty * live_p)
                    part_action = f"PARTIAL_TP_{init_pct_display}"

                    with db_conn() as conn:
                        conn.execute(
                            """
                            INSERT INTO bot_orders (id, account_id, position_id, symbol, side, action, order_type, mode, price, qty, notional_usd, fee_usd, reason, created_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                str(uuid.uuid4()), aid, pos["id"], sym, side, part_action, acct["order_type"], acct["mode"],
                                tp_price_target, part_qty, round(abs(part_qty * tp_price_target), 2), round(part_fee, 4),
                                f"Chốt {init_pct_display}% @ +{r_mult_disp:g}R · {rem_note}", now_iso,
                            ),
                        )
                        eq_row = conn.execute("SELECT equity_usd, peak_equity_usd FROM bot_accounts WHERE id = ?", (aid,)).fetchone()
                        eq_after = max(0.0, float(eq_row["equity_usd"]) + net_part)
                        pk_after = max(float(eq_row["peak_equity_usd"]), eq_after)
                        conn.execute(
                            "UPDATE bot_accounts SET equity_usd = ?, peak_equity_usd = ?, updated_at = ? WHERE id = ?",
                            (round(eq_after, 2), round(pk_after, 2), now_iso, aid),
                        )
                    notify_trade_execution(
                        user_id=uid,
                        account_name=acct["name"],
                        mode=acct["mode"],
                        action=part_action,
                        symbol=sym,
                        side=side,
                        price=tp_price_target,
                        qty=part_qty,
                        leverage=float(pos["leverage"]),
                        pnl_usd=net_part,
                        pnl_pct=(net_part / max(part_margin, 1e-6)) * 100.0,
                        reason=f"Đã chốt {init_pct_display}% @ +{r_mult_disp:g}R · {rem_note}",
                        lot_hint=_format_lot_hint_for_market(sym, part_qty, strat.get("market", "")),
                    )
                    return True

                has_resting_tp1 = is_live_managed and bool(pos.get("tp1_order_id"))
                # Unfilled Resting TP1 Fallback: if live price already pushed >=0.3% past TP1 without
                # the resting LIMIT order filling (stale order / queue miss), take over cleanly via MARKET!
                if has_resting_tp1 and use_partial and not partial_done and partial_tp_p > 0:
                    past_tp1 = (
                        (side == "LONG" and live_p >= partial_tp_p * 1.003)
                        or (side == "SHORT" and live_p <= partial_tp_p * 0.997)
                    )
                    if past_tp1:
                        if _is_live_binance_account(acct, sym):
                            bot_binance._cancel_non_stop_reduce_only_orders(acct["id"], acct["mode"], sym)
                        with db_conn() as conn:
                            conn.execute("UPDATE bot_positions SET tp1_order_id = '' WHERE id = ?", (pos["id"],))
                        has_resting_tp1 = False
                pos_state_mutated = False
                if use_partial and not partial_done and partial_tp_p > 0 and not has_resting_tp1:
                    # On LIVE Binance/MT5, trigger MARKET partial TP ONLY when live_p is actually at target
                    # (never fire a MARKET sell at a loss from an old reversal wick eval_h/eval_l!).
                    hit_tp1 = (
                        (side == "LONG" and (live_p >= partial_tp_p or ((not is_live_managed) and bar_after_open and eval_h >= partial_tp_p and live_p > entry_p)))
                        or (side == "SHORT" and (live_p <= partial_tp_p or ((not is_live_managed) and bar_after_open and eval_l <= partial_tp_p and live_p < entry_p)))
                    )
                    if hit_tp1:
                        raw_be_sl = (
                            entry_p * (1.0 + strat["fee_maker"] * 2.5)
                            if side == "LONG"
                            else entry_p * (1.0 - strat["fee_maker"] * 2.5)
                        )
                        be_sl = _round_px(
                            min(raw_be_sl, live_p * 0.998) if side == "LONG" else max(raw_be_sl, live_p * 1.002)
                        )
                        p1_pct = int(round(partial_frac * 100))
                        rem1_pct = 100 - p1_pct
                        tp1_exec_p = live_p if (is_live_managed or live_p < partial_tp_p and side == "LONG" or live_p > partial_tp_p and side == "SHORT") else partial_tp_p
                        if _execute_partial_tier(
                            tp1_exec_p, partial_frac, p1_pct, partial_r_cfg, be_sl,
                            f"Kéo SL Hòa vốn · Giữ {rem1_pct}% đi tiếp"
                        ):
                            partial_done = True
                            pos_state_mutated = True

                if use_partial and partial_done and not partial2_done and partial2_tp_p > 0 and partial2_frac > 0 and qty > 0:
                    hit_tp2 = (
                        (side == "LONG" and (live_p >= partial2_tp_p or ((not is_live_managed) and bar_after_open and eval_h >= partial2_tp_p and live_p > entry_p)))
                        or (side == "SHORT" and (live_p <= partial2_tp_p or ((not is_live_managed) and bar_after_open and eval_l <= partial2_tp_p and live_p < entry_p)))
                    )
                    if hit_tp2:
                        slice_2_of_cur = min(0.95, partial2_frac / max(1.0 - partial_frac, 1e-6))
                        raw_lock_1r = (entry_p + sl_dist_pos) if side == "LONG" else (entry_p - sl_dist_pos)
                        lock_1r_sl = _round_px(
                            min(raw_lock_1r, live_p * 0.998) if side == "LONG" else max(raw_lock_1r, live_p * 1.002)
                        )
                        p2_pct = int(round(partial2_frac * 100))
                        rem2_pct = max(0, 100 - int(round(partial_frac * 100)) - p2_pct)
                        tp2_exec_p = live_p if (is_live_managed or live_p < partial2_tp_p and side == "LONG" or live_p > partial2_tp_p and side == "SHORT") else partial2_tp_p
                        if _execute_partial_tier(
                            tp2_exec_p, slice_2_of_cur, p2_pct, partial2_r_cfg, lock_1r_sl,
                            f"Khóa SL +1.0R · {rem2_pct}% gồng Runner!"
                        ):
                            partial2_done = True
                            pos_state_mutated = True

                # Pareto Profit-Lock (NO partial sell — keeps 100% size for monster waves; Trend LONG, or Trend SHORT when short_be_lock_r > 0!)
                be_lock_r_cfg = (
                    float(strat.get("be_lock_r") or 0.0)
                    if (side == "LONG" and pos_kind == "TR")
                    else (float(strat.get("short_be_lock_r") or 0.0) if (side == "SHORT" and pos_kind == "TR") else 0.0)
                )
                be_plus_r_cfg = float(strat.get("be_plus_r") or 0.0)
                if be_lock_r_cfg > 0 and sl_dist_pos > 0 and not partial_done:
                    if side == "LONG":
                        be_trigger_p = init_entry_p + be_lock_r_cfg * sl_dist_pos
                        be_lock_sl = _round_px(min(init_entry_p + be_plus_r_cfg * sl_dist_pos, live_p * 0.998))
                        be_hit = live_p >= be_trigger_p or (
                            bar_after_open
                            and eval_h >= be_trigger_p
                            and ((not is_live_managed) or live_p > be_lock_sl * 1.005)
                        )
                        be_better = be_lock_sl > new_hard_sl
                    else:
                        be_trigger_p = init_entry_p - be_lock_r_cfg * sl_dist_pos
                        be_lock_sl = _round_px(max(init_entry_p - be_plus_r_cfg * sl_dist_pos, live_p * 1.002))
                        be_hit = live_p <= be_trigger_p or (
                            bar_after_open
                            and eval_l <= be_trigger_p
                            and ((not is_live_managed) or live_p < be_lock_sl * 0.995)
                        )
                        be_better = (new_hard_sl <= 0) or (be_lock_sl < new_hard_sl)
                    if be_hit and be_better:
                        if _is_live_binance_account(acct, sym):
                            if bot_binance.update_server_stop_loss(acct["id"], acct["mode"], sym, side, be_lock_sl):
                                new_hard_sl = be_lock_sl
                                new_close_sl = max(new_close_sl, be_lock_sl) if side == "LONG" else (min(new_close_sl, be_lock_sl) if new_close_sl > 0 else be_lock_sl)
                                pos_state_mutated = True
                                _notify_security_throttled(
                                    uid,
                                    f"be_lock:{aid}:{pos['id']}",
                                    f"🔒 ĐÃ KHÓA LÃI +{be_plus_r_cfg:g}R · {sym}",
                                    f"{sym} ({side}) đạt +{be_lock_r_cfg:g}R — Bot đã dời SL về {be_lock_sl:,.4f} (khóa lãi +{be_plus_r_cfg:g}R, giữ 100% vị thế gồng sóng lớn!).",
                                    86400.0,
                                )
                            else:
                                _notify_security_throttled(
                                    uid,
                                    f"be_lock_fail:{aid}:{pos['id']}",
                                    f"⚠️ CHƯA DỜI ĐƯỢC SL KHÓA LÃI · {sym}",
                                    f"Binance từ chối cập nhật STOP_MARKET ({side}) về {be_lock_sl:,.4f} cho {sym}. SL cũ vẫn đang được giữ — hãy kiểm tra trực tiếp trên app Binance!",
                                    3600.0,
                                )
                        elif _is_mt5_bridge_account(acct):
                            # MT5 LIVE: ONLY advance DB SL & fire BE alert when session is open and UPDATE_SL is queued!
                            if mt5_sess_open_for_acct:
                                new_hard_sl = be_lock_sl
                                new_close_sl = max(new_close_sl, be_lock_sl) if side == "LONG" else (min(new_close_sl, be_lock_sl) if new_close_sl > 0 else be_lock_sl)
                                enqueue_mt5_command(account_id=aid, action="UPDATE_SL", symbol=sym, side=side, stop_loss=new_hard_sl, position_id=pos["id"])
                                _notify_security_throttled(
                                    uid,
                                    f"be_lock:{aid}:{pos['id']}",
                                    f"🔒 ĐÃ KHÓA LÃI +{be_plus_r_cfg:g}R · {sym}",
                                    f"{sym} ({side}) đạt +{be_lock_r_cfg:g}R — Bot đã dời SL về {be_lock_sl:,.4f} (khóa lãi +{be_plus_r_cfg:g}R, giữ 100% vị thế gồng sóng lớn!).",
                                    86400.0,
                                )
                        else:
                            new_hard_sl = be_lock_sl
                            new_close_sl = max(new_close_sl, be_lock_sl) if side == "LONG" else (min(new_close_sl, be_lock_sl) if new_close_sl > 0 else be_lock_sl)
                            _notify_security_throttled(
                                uid,
                                f"be_lock:{aid}:{pos['id']}",
                                f"🔒 ĐÃ KHÓA LÃI +{be_plus_r_cfg:g}R · {sym}",
                                f"{sym} ({side}) đạt +{be_lock_r_cfg:g}R — Bot đã dời SL về {be_lock_sl:,.4f} (khóa lãi +{be_plus_r_cfg:g}R, giữ 100% vị thế gồng sóng lớn!).",
                                86400.0,
                            )

                # V3.4 Stepping-Stone Risk-Halving SL (at +1.0R slide SL from -1.0R -> -0.40R WITHOUT choking winners at BE!)
                # Runs strictly AFTER BE-Lock so gaps past +1.5R make only 1 server SL call (BE-Lock directly).
                step_trig_cfg = (
                    float(strat.get("step_sl_trigger_r") or 0.0)
                    if (side == "LONG" and pos_kind == "TR")
                    else (float(strat.get("short_step_sl_trigger_r") or 0.0) if (side == "SHORT" and pos_kind == "TR") else 0.0)
                )
                step_loss_cfg = (
                    float(strat.get("step_sl_loss_r") or 0.40)
                    if side == "LONG"
                    else float(strat.get("short_step_sl_loss_r") or 0.40)
                )
                if step_trig_cfg > 0 and sl_dist_pos > 0 and not partial_done:
                    if side == "LONG":
                        step_trigger_p = init_entry_p + step_trig_cfg * sl_dist_pos
                        step_sl = _round_px(min(init_entry_p - step_loss_cfg * sl_dist_pos, live_p * 0.998))
                        step_hit = live_p >= step_trigger_p or (
                            bar_after_open
                            and eval_h >= step_trigger_p
                            and ((not is_live_managed) or live_p > step_sl * 1.005)
                        )
                        step_better = step_sl > new_hard_sl
                    else:
                        step_trigger_p = init_entry_p - step_trig_cfg * sl_dist_pos
                        step_sl = _round_px(max(init_entry_p + step_loss_cfg * sl_dist_pos, live_p * 1.002))
                        step_hit = live_p <= step_trigger_p or (
                            bar_after_open
                            and eval_l <= step_trigger_p
                            and ((not is_live_managed) or live_p < step_sl * 0.995)
                        )
                        step_better = (new_hard_sl <= 0) or (step_sl < new_hard_sl)
                    if step_hit and step_better:
                        cut_pct_disp = int(round((1.0 - step_loss_cfg) * 100))
                        if _is_live_binance_account(acct, sym):
                            if bot_binance.update_server_stop_loss(acct["id"], acct["mode"], sym, side, step_sl):
                                new_hard_sl = step_sl
                                new_close_sl = max(new_close_sl, step_sl) if side == "LONG" else (min(new_close_sl, step_sl) if new_close_sl > 0 else step_sl)
                                pos_state_mutated = True
                                _notify_security_throttled(
                                    uid,
                                    f"step_sl:{aid}:{pos['id']}",
                                    f"🛡️ GIẢM {cut_pct_disp}% RỦI RO SL (-{step_loss_cfg:g}R) · {sym}",
                                    f"{sym} ({side}) đạt +{step_trig_cfg:g}R — Bot đã kéo SL về {step_sl:,.4f} (giảm rủi ro còn -{step_loss_cfg:g}R mà vẫn chừa đệm retest trước mốc Hòa vốn +{be_lock_r_cfg:g}R!).",
                                    86400.0,
                                )
                        elif _is_mt5_bridge_account(acct):
                            # MT5 LIVE: ONLY advance DB SL & fire Step-SL alert when session is open and UPDATE_SL is queued!
                            if mt5_sess_open_for_acct:
                                new_hard_sl = step_sl
                                new_close_sl = max(new_close_sl, step_sl) if side == "LONG" else (min(new_close_sl, step_sl) if new_close_sl > 0 else step_sl)
                                enqueue_mt5_command(account_id=aid, action="UPDATE_SL", symbol=sym, side=side, stop_loss=new_hard_sl, position_id=pos["id"])
                                _notify_security_throttled(
                                    uid,
                                    f"step_sl:{aid}:{pos['id']}",
                                    f"🛡️ GIẢM {cut_pct_disp}% RỦI RO SL (-{step_loss_cfg:g}R) · {sym}",
                                    f"{sym} ({side}) đạt +{step_trig_cfg:g}R — Bot đã kéo SL về {step_sl:,.4f} (giảm rủi ro còn -{step_loss_cfg:g}R mà vẫn chừa đệm retest trước mốc Hòa vốn +{be_lock_r_cfg:g}R!).",
                                    86400.0,
                                )
                        else:
                            new_hard_sl = step_sl
                            new_close_sl = max(new_close_sl, step_sl) if side == "LONG" else (min(new_close_sl, step_sl) if new_close_sl > 0 else step_sl)
                            _notify_security_throttled(
                                uid,
                                f"step_sl:{aid}:{pos['id']}",
                                f"🛡️ GIẢM {cut_pct_disp}% RỦI RO SL (-{step_loss_cfg:g}R) · {sym}",
                                f"{sym} ({side}) đạt +{step_trig_cfg:g}R — Bot đã kéo SL về {step_sl:,.4f} (giảm rủi ro còn -{step_loss_cfg:g}R mà vẫn chừa đệm retest trước mốc Hòa vốn +{be_lock_r_cfg:g}R!).",
                                86400.0,
                            )

                # Risk-Free Pyramid Add-On (Trend LONG, or symmetric Trend SHORT when short_pyr_frac > 0, AFTER BE-Lock!)
                is_long_tr_pyr = (side == "LONG" and pos_kind == "TR")
                is_short_tr_pyr = (side == "SHORT" and pos_kind == "TR")
                pyr_r_cfg = (
                    float(strat.get("pyr_r") or 0.0)
                    if is_long_tr_pyr
                    else (float(strat.get("short_pyr_r") or 0.0) if is_short_tr_pyr else 0.0)
                )
                pyr_frac_cfg = (
                    float(strat.get("pyr_frac") or 0.0)
                    if is_long_tr_pyr
                    else (float(strat.get("short_pyr_frac") or 0.0) if is_short_tr_pyr else 0.0)
                )
                pyr_sl_lock_r = (
                    float(strat.get("pyr_sl_lock_r") or 0.25)
                    if is_long_tr_pyr
                    else float(strat.get("short_pyr_sl_lock_r") or 0.25)
                )
                be_already_locked = (
                    (new_hard_sl >= (init_entry_p + max(0.0, be_plus_r_cfg - 0.01) * sl_dist_pos))
                    if side == "LONG"
                    else (new_hard_sl > 0 and new_hard_sl <= (init_entry_p - max(0.0, be_plus_r_cfg - 0.01) * sl_dist_pos))
                )
                if pyr_frac_cfg > 0 and pyr_r_cfg > 0 and not pyr_done and be_already_locked and sl_dist_pos > 0 and live_p > 0 and ((not _is_mt5_bridge_account(acct)) or mt5_sess_open_for_acct):
                    # NOTE: pyr_sl_lock_r (+0.25R) is intentionally anchored to init_entry_p (matches backtest/test parity).
                    # Blended avg-entry stop after filling pyramid leg is ~-1.50R (Gold +1.0x@+2R) / -0.525R (Crypto +0.5x@+1.8R).
                    if side == "LONG":
                        pyr_trigger_p = init_entry_p + pyr_r_cfg * sl_dist_pos
                        pyr_hit = live_p >= pyr_trigger_p or ((not is_live_managed) and bar_after_open and eval_h >= pyr_trigger_p)
                        pyr_sl_target = _round_px(min(init_entry_p + pyr_sl_lock_r * sl_dist_pos, live_p * 0.998))
                    else:
                        pyr_trigger_p = init_entry_p - pyr_r_cfg * sl_dist_pos
                        pyr_hit = live_p <= pyr_trigger_p or ((not is_live_managed) and bar_after_open and eval_l <= pyr_trigger_p)
                        pyr_sl_target = _round_px(max(init_entry_p - pyr_sl_lock_r * sl_dist_pos, live_p * 1.002))
                    if pyr_hit:
                        eq_pyr = _resolve_effective_trading_equity(acct, sym)
                        slots_pyr = max(1, int(acct.get("max_slots") or strat.get("default_slots") or 2))
                        lev_pyr = float(acct.get("leverage") or strat.get("default_leverage") or 2.0)
                        if strat.get("market") == "CRYPTO" and sym.upper() not in ("BTCUSDT", "ETHUSDT"):
                            lev_pyr = min(lev_pyr, 1.5)
                        is_gold_pyr = str(strat.get("market") or "").upper() == "GOLD"
                        cap_mult = 0.9 if is_gold_pyr else 1.1
                        base_slot_add_cap = max(0.0, (eq_pyr / slots_pyr) * lev_pyr * cap_mult)
                        if is_gold_pyr:
                            port_cap_pyr = eq_pyr * lev_pyr * 1.05
                            rem_port_pyr = max(0.0, port_cap_pyr - total_open_notional_live)
                            desired_add_not = init_qty_p * pyr_frac_cfg * live_p
                            max_add_not = max(base_slot_add_cap, min(desired_add_not, rem_port_pyr))
                            raw_add_not = min(desired_add_not, max_add_not, rem_port_pyr)
                        else:
                            max_add_not = base_slot_add_cap
                            raw_add_not = min(init_qty_p * pyr_frac_cfg * live_p, max_add_not)
                        pyr_broker_lev = (
                            bot_mt5_bridge.get_mt5_conservative_leverage(strat.get("market", ""), lev_pyr)
                            if _is_mt5_bridge_account(acct)
                            else max(1.0, lev_pyr)
                        )
                        if is_live_managed and acct.get("last_exchange_sync_at"):
                            avail_pyr = max(0.0, float(acct.get("exchange_available_usd") or 0.0) - pyr_margin_used) * 0.90
                            raw_add_not = min(raw_add_not, avail_pyr * pyr_broker_lev)
                        add_qty = raw_add_not / live_p
                        if raw_add_not > eq_pyr * 0.03 and add_qty > 0:
                            pyr_exec_ok = True
                            pyr_sl_synced = True
                            pyr_fill_p = live_p
                            if _is_live_binance_account(acct, sym):
                                pyr_res = bot_binance.add_to_futures_position(
                                    acct["id"], acct["mode"], sym, side, add_qty, pyr_sl_target, current_price=live_p, full_tp_price=tp
                                )
                                if not pyr_res.get("ok"):
                                    pyr_exec_ok = False
                                    msg_pf = f"Chưa nhồi được lệnh PYR {sym} trên Binance ({pyr_res.get('error', '')}) — giữ nguyên vị thế gốc & thử lại nhịp sau."
                                    append_audit_log(user_id=uid, account_id=aid, event_type="PYRAMID_RETRY_LATER", severity="WARN", summary=msg_pf)
                                    _notify_security_throttled(uid, f"pyr_retry:{aid}:{sym}", f"⚠️ CHƯA NHỒI ĐƯỢC PYR · {sym}", msg_pf, 1800.0)
                                else:
                                    if float(pyr_res.get("fill_price") or 0.0) > 0:
                                        pyr_fill_p = float(pyr_res["fill_price"])
                                    if float(pyr_res.get("added_qty") or 0.0) > 0:
                                        add_qty = float(pyr_res["added_qty"])
                                    if pyr_res.get("server_sl_updated") is False:
                                        pyr_sl_synced = False
                                        msg_psl = f"{sym}: Đã nhồi lệnh PYR trên Binance nhưng CHƯA dời được SL lên {pyr_sl_target:,.4f} — giữ SL cũ để Watchdog thử lại!"
                                        append_audit_log(user_id=uid, account_id=aid, event_type="PYRAMID_SL_SYNC_FAILED", severity="CRITICAL", summary=msg_psl)
                                        notify_security_event(uid, f"🚨 LỖI DỜI SL SAU PYRAMID · {sym}", msg_psl)
                            elif _is_mt5_bridge_account(acct):
                                mt5_add = bot_mt5_bridge.compute_mt5_lots(sym, add_qty, strat.get("market", ""))
                                add_lots = float(mt5_add["rounded_lots"])
                                if add_lots >= float(mt5_add["min_lot"]):
                                    add_qty = add_lots * float(mt5_add["contract_size"])
                                    enqueue_mt5_command(
                                        account_id=aid,
                                        action="PYRAMID_ADD",
                                        symbol=sym,
                                        side=side,
                                        lots=add_lots,
                                        stop_loss=pyr_sl_target,
                                        take_profit=0.0,
                                        position_id=pos["id"],
                                        sl_dist=abs(live_p - pyr_sl_target),
                                    )
                                else:
                                    pyr_exec_ok = False
                            if pyr_exec_ok and add_qty > 0:
                                add_not_actual = add_qty * pyr_fill_p
                                add_margin = add_not_actual / max(1.0, float(pos.get("leverage") or lev_pyr))
                                pyr_fee = add_not_actual * float(strat["fee_taker"])
                                new_qty_tot = qty + add_qty
                                entry_p = (entry_p * qty + pyr_fill_p * add_qty) / max(new_qty_tot, 1e-12)
                                qty = new_qty_tot
                                margin += add_margin
                                fee_paid += pyr_fee
                                notional_now = abs(qty * live_p)
                                total_open_notional_live += add_not_actual
                                pyr_margin_used += (add_not_actual / pyr_broker_lev) if _is_mt5_bridge_account(acct) else add_margin
                                if pyr_sl_synced:
                                    if side == "LONG":
                                        new_hard_sl = max(new_hard_sl, pyr_sl_target)
                                        new_close_sl = max(new_close_sl, pyr_sl_target)
                                    else:
                                        new_hard_sl = min(new_hard_sl, pyr_sl_target) if new_hard_sl > 0 else pyr_sl_target
                                        new_close_sl = min(new_close_sl, pyr_sl_target) if new_close_sl > 0 else pyr_sl_target
                                pyr_done = True
                                pos_state_mutated = True
                                pyr_reason = f"Nhồi miễn phí {side} +{pyr_frac_cfg:g}× @ +{pyr_r_cfg:g}R · SL khóa +{pyr_sl_lock_r:g}R ({new_hard_sl:,.4f})"
                                pyr_slip_bps = _calc_slippage_bps(side, "PYRAMID_ADD", live_p, pyr_fill_p)
                                with db_conn() as conn:
                                    conn.execute(
                                        """
                                        INSERT INTO bot_orders (id, account_id, position_id, symbol, side, action, order_type, mode, price, expected_price, slippage_bps, qty, notional_usd, fee_usd, reason, created_at)
                                        VALUES (?, ?, ?, ?, ?, 'PYRAMID_ADD', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                                        """,
                                        (
                                            str(uuid.uuid4()), aid, pos["id"], sym, side,
                                            "MT5_EA_BRIDGE" if _is_mt5_bridge_account(acct) else "MARKET",
                                            acct["mode"], pyr_fill_p, round(live_p, 6), pyr_slip_bps, add_qty, round(add_not_actual, 2), round(pyr_fee, 4),
                                            pyr_reason, now_iso,
                                        ),
                                    )
                                notify_trade_execution(
                                    user_id=uid,
                                    account_name=acct["name"],
                                    mode=acct["mode"],
                                    action="PYRAMID_ADD",
                                    symbol=sym,
                                    side=side,
                                    price=pyr_fill_p,
                                    qty=add_qty,
                                    leverage=float(pos["leverage"]),
                                    reason=pyr_reason,
                                    lot_hint=_format_lot_hint_for_market(sym, add_qty, strat.get("market", "")),
                                )

                # Causal Chandelier Trailing Stop update (after exit check; Trend positions only, optional +R profit gate!)
                # Clamped >=0.2% from live price to prevent Binance -2021 ("Order would immediately trigger"),
                # and DB SL only advances on live Binance accounts if update_server_stop_loss() succeeds!
                best_p = float(pos.get("best_price") or entry_p)
                if side == "LONG":
                    best_p = max(best_p, eval_h if bar_after_open else live_p, live_p)
                else:
                    best_p = min(best_p, eval_l if bar_after_open else live_p, live_p)
                trail_after_r_cfg = (
                    float(strat.get("short_trail_after_r") or 0.0)
                    if side == "SHORT"
                    else float(strat.get("trail_after_r") or 0.0)
                )
                trail_r_ready = True
                if trail_after_r_cfg > 0.0:
                    gain_from_init = (best_p - init_entry_p) if side == "LONG" else (init_entry_p - best_p)
                    trail_r_ready = bool(sl_dist_pos > 0 and gain_from_init >= trail_after_r_cfg * sl_dist_pos)
                trail_allowed = (
                    side_trail_mult > 0
                    and cur_atr > 0
                    and pos_kind != "MR"
                    and ((not side_trail_after_partial) or partial_done)
                    and trail_r_ready
                )
                if side == "LONG" and strat_id == "vn_sniper_1d":
                    # V3.6 VN Sniper: persist closed-bar peak, BE@+5% (+0.5%) in stop_loss_price & live Chandelier 2.0xATR floor
                    vn_now_u = now_dt + timedelta(hours=7)
                    vn_od_u = (opened_dt + timedelta(hours=7)).date()
                    vn_cd_u = vn_now_u.date()
                    vn_s_u = sum(
                        1 for k in range(1, max(0, (vn_cd_u - vn_od_u).days) + 1)
                        if (vn_od_u + timedelta(days=k)).weekday() < 5
                    )
                    vn_t25_u = (vn_s_u >= 3) or (vn_s_u == 2 and vn_now_u.hour >= 13)
                    best_p = max(float(pos.get("best_price") or entry_p), eval_h if bar_after_open else entry_p)
                    vn_base_sl_u = round(entry_p * 0.93, 2)
                    vn_be_now = (new_close_sl > entry_p) or (bar_after_open and vn_t25_u and eval_c >= entry_p * 1.05)
                    vn_be_sl_u = round(entry_p * 1.005, 2) if vn_be_now else 0.0
                    vn_chand_u = round(best_p - 2.0 * cur_atr, 2) if cur_atr > 0 else 0.0
                    new_close_sl = max(new_close_sl, vn_base_sl_u, vn_be_sl_u)
                    new_hard_sl = max(new_close_sl, vn_chand_u)
                elif side == "LONG":
                    if trail_allowed:
                        cand_sl = _round_px(min(best_p - side_trail_mult * cur_atr, live_p * 0.998))
                        if cand_sl > new_hard_sl:
                            prev_sl = new_hard_sl
                            step_ok = prev_sl <= 0 or (cand_sl - prev_sl) / prev_sl >= 0.0025
                            if _is_live_binance_account(acct, sym):
                                if step_ok:
                                    if bot_binance.update_server_stop_loss(acct["id"], acct["mode"], sym, side, cand_sl):
                                        new_hard_sl = cand_sl
                                        new_close_sl = cand_sl
                                        pos_state_mutated = True
                                    else:
                                        _notify_security_throttled(
                                            uid,
                                            f"trail_sl_fail:{aid}:{pos['id']}",
                                            f"⚠️ CHƯA DỜI ĐƯỢC TRAILING SL · {sym}",
                                            f"Binance từ chối dời STOP_MARKET ({side}) về {cand_sl:,.4f} cho {sym}. SL cũ vẫn được giữ — vui lòng kiểm tra sàn!",
                                            3600.0,
                                        )
                            elif _is_mt5_bridge_account(acct):
                                # MT5 LIVE: ONLY advance DB SL when step_ok (>=0.25%) AND session is open so smooth trends never silently skip UPDATE_SL!
                                if step_ok and mt5_sess_open_for_acct:
                                    new_hard_sl = cand_sl
                                    new_close_sl = cand_sl
                                    enqueue_mt5_command(account_id=aid, action="UPDATE_SL", symbol=sym, side=side, stop_loss=new_hard_sl, position_id=pos["id"])
                            else:
                                new_hard_sl = cand_sl
                                new_close_sl = cand_sl
                else:
                    # V3.3 SHORT Adaptive Trail + MFE Profit-Lock Floor (locks 60% of peak open profit once MFE >= +2.5R!)
                    mfe_s_minr = float(strat.get("short_mfe_lock_min_r") or 0.0)
                    mfe_s_keep = float(strat.get("short_mfe_lock_keep") or 0.60)
                    mfe_s_r = ((init_entry_p - best_p) / sl_dist_pos) if (sl_dist_pos > 0 and init_entry_p > 0) else 0.0
                    mfe_sl_s = (
                        _round_px(max(init_entry_p - (init_entry_p - best_p) * mfe_s_keep, live_p * 1.002))
                        if (pos_kind != "MR" and mfe_s_minr > 0.0 and mfe_s_r >= mfe_s_minr and best_p < init_entry_p)
                        else 0.0
                    )
                    cand_sl = 0.0
                    if trail_allowed:
                        cand_sl = _round_px(max(best_p + side_trail_mult * cur_atr, live_p * 1.002))
                    if mfe_sl_s > 0.0:
                        cand_sl = min(cand_sl, mfe_sl_s) if cand_sl > 0.0 else mfe_sl_s
                    if cand_sl > 0.0:
                        if new_hard_sl <= 0 or cand_sl < new_hard_sl:
                            prev_sl = new_hard_sl
                            step_ok = prev_sl <= 0 or (prev_sl - cand_sl) / prev_sl >= 0.0025
                            if _is_live_binance_account(acct, sym):
                                if step_ok:
                                    if bot_binance.update_server_stop_loss(acct["id"], acct["mode"], sym, side, cand_sl):
                                        new_hard_sl = cand_sl
                                        new_close_sl = cand_sl
                                        pos_state_mutated = True
                                    else:
                                        _notify_security_throttled(
                                            uid,
                                            f"trail_sl_fail:{aid}:{pos['id']}",
                                            f"⚠️ CHƯA DỜI ĐƯỢC TRAILING SL · {sym}",
                                            f"Binance từ chối dời STOP_MARKET ({side}) về {cand_sl:,.4f} cho {sym}. SL cũ vẫn được giữ — vui lòng kiểm tra sàn!",
                                            3600.0,
                                        )
                            elif _is_mt5_bridge_account(acct):
                                # MT5 LIVE: ONLY advance DB SL when step_ok (>=0.25%) AND session is open so smooth trends never silently skip UPDATE_SL!
                                if step_ok and mt5_sess_open_for_acct:
                                    new_hard_sl = cand_sl
                                    new_close_sl = cand_sl
                                    enqueue_mt5_command(account_id=aid, action="UPDATE_SL", symbol=sym, side=side, stop_loss=new_hard_sl, position_id=pos["id"])
                            else:
                                new_hard_sl = cand_sl
                                new_close_sl = cand_sl

                open_symbols[sym] = side
                open_kinds[sym] = pos_kind
                existing_notional += notional_now
                rem_sl_pos = new_hard_sl if new_hard_sl > 0 else new_close_sl
                if rem_sl_pos > 0 and entry_p > 0 and qty > 0:
                    pos_rem_r = max(0.0, ((entry_p - rem_sl_pos) if side == "LONG" else (rem_sl_pos - entry_p)) * qty)
                    pos_locked_p = max(0.0, ((rem_sl_pos - entry_p) if side == "LONG" else (entry_p - rem_sl_pos)) * qty)
                    current_open_risk_usd += pos_rem_r
                    current_locked_profit_usd += pos_locked_p
                    same_side_open_risk_usd[side] = same_side_open_risk_usd.get(side, 0.0) + pos_rem_r
                gross = (live_p - entry_p) * qty if side == "LONG" else (entry_p - live_p) * qty
                upnl = gross - fee_paid - funding_paid
                upnl_pct = (upnl / max(margin, 1e-6)) * 100.0
                total_upnl += upnl
                mtm_params = (
                    entry_p, live_p, best_p, qty, round(notional_now, 2), round(margin, 2),
                    new_close_sl, new_hard_sl,
                    1 if partial_done else 0, 1 if partial2_done else 0, round(realized_part, 2),
                    1 if pyr_done else 0, round(fee_paid, 4), round(funding_paid, 4), last_f_iso,
                    round(upnl, 2), round(upnl_pct, 2), pos["id"],
                )
                if is_binance_live_acct and not pos_state_mutated:
                    deferred_mtm_rows.append(mtm_params)
                else:
                    with db_conn() as conn:
                        conn.execute(
                            """
                            UPDATE bot_positions
                            SET entry_price = ?, current_price = ?, best_price = ?, qty = ?, notional_usd = ?, margin_usd = ?,
                                stop_loss_price = ?, hard_stop_price = ?,
                                partial_tp_done = ?, partial_tp2_done = ?, realized_partial_usd = ?,
                                pyr_done = ?, fee_paid_usd = ?, funding_paid_usd = ?, last_funding_at = ?,
                                unrealized_pnl_usd = ?, unrealized_pnl_pct = ?
                            WHERE id = ?
                            """,
                            mtm_params,
                        )
          except Exception as pos_exc:
            pos_sd_ex = str(pos.get("side") or "LONG").upper()
            open_symbols[str(pos.get("symbol") or "").upper()] = pos_sd_ex
            open_kinds[str(pos.get("symbol") or "").upper()] = str(pos.get("entry_kind") or "TR").upper()
            existing_notional += float(pos.get("notional_usd") or 0.0)
            r_ex = _calc_position_open_risk_usd(pos)
            current_open_risk_usd += r_ex
            current_locked_profit_usd += _calc_position_locked_profit_usd(pos)
            same_side_open_risk_usd[pos_sd_ex] = same_side_open_risk_usd.get(pos_sd_ex, 0.0) + r_ex
            msg_pe = f"Lỗi xử lý vị thế {pos.get('symbol', '?')} ({pos_exc}) — bỏ qua an toàn để tiếp tục giám sát các lệnh khác."
            append_audit_log(
                user_id=uid,
                account_id=aid,
                event_type="POSITION_CYCLE_ERROR",
                severity="CRITICAL",
                summary=msg_pe,
            )
            _notify_security_throttled(uid, f"pos_err:{aid}:{pos.get('symbol', '?')}", f"🚨 LỖI XỬ LÝ VỊ THẾ · {pos.get('symbol', '?')}", msg_pe, 1800.0)

        # Check Circuit Breakers
        fresh_acct = get_account(aid, uid) or acct
        breaker = _check_and_apply_circuit_breakers(fresh_acct, float(fresh_acct["equity_usd"]) + total_upnl)
        if breaker:
            fresh_acct = get_account(aid, uid) or fresh_acct

        # 2. Two-Phase Collect -> ScoreRank (Strongest Leaders First!) -> Execute Risk-Sized Entries
        can_auto_trade = (
            fresh_acct["mode"] in ("PAPER", "TESTNET", "LIVE")
            and not fresh_acct["is_locked"]
            and not fresh_acct["is_paused"]
        )
        max_slots = max(1, int(fresh_acct["max_slots"]))
        max_same_dir = max(1, int(fresh_acct.get("max_same_dir_slots") or max_slots))
        max_new_per_cycle = int(strat.get("max_new_per_cycle") or max_slots)
        risk_pct = float(fresh_acct.get("risk_per_trade_pct") or strat.get("default_risk_pct") or 2.0)
        spike_cap = float(fresh_acct.get("spike_guard_atr") if fresh_acct.get("spike_guard_atr") is not None else strat.get("default_spike_guard", 2.8))
        entry_style = str(fresh_acct.get("entry_style") or "LIMIT_RETEST_CLOSE").upper()
        direction_cfg = str(fresh_acct["direction"] or "BOTH").upper()

        # V3.5 Causal US Market Breadth Scaling (ZERO extra API calls — uses already-evaluated US universe!)
        # Activates cleanly only when >= 20 US stocks are evaluated so small custom watchlists stay neutral (1.0x).
        us_breadth_mult = 1.0
        if (not acct_is_pos_only) and bool(strat.get("use_us_breadth_scale", False)) and str(strat.get("market") or "").upper() == "US_STOCK":
            n_br_tot = 0
            n_br_gt50 = 0
            for b_sym in acct_symbols_map.get(aid, []):
                if b_sym == "SPY" or b_sym in _EXNESS_UNSUPPORTED_US_ETFS:
                    continue
                b_ev = eval_results.get((b_sym, strat_id))
                if b_ev is not None and b_ev.get("above_ema50") is not None:
                    n_br_tot += 1
                    if bool(b_ev.get("above_ema50")):
                        n_br_gt50 += 1
            if n_br_tot >= 20:
                br_ratio = n_br_gt50 / float(n_br_tot)
                if br_ratio >= 0.65:
                    us_breadth_mult = 1.15
                elif br_ratio < 0.40:
                    us_breadth_mult = 0.75

        slot_not_mult_strat = float(strat.get("slot_notional_mult") or 1.5)

        # Phase A: Collect all NEW candidate signals on this closed bar (skipped in positions-only mode!)
        ranked_candidates: List[Tuple[float, str, Dict[str, Any], str, int, int]] = []
        for sym in ([] if acct_is_pos_only else acct_symbols_map.get(aid, [])):
            ev = eval_results.get((sym, strat_id))
            if not ev or not ev.get("signal_side"):
                continue
            sig_side = str(ev["signal_side"]).upper()
            if direction_cfg != "BOTH" and sig_side != direction_cfg:
                continue
            eval_bar_ts = int(ev.get("eval_bar_ts") or int(now_dt.timestamp() * 1000))
            last_bar_ts, cd_until_ts = _get_bar_lock(aid, sym)
            # FIXED BUG #2: Skip if this exact closed bar was ALREADY processed!
            if eval_bar_ts <= last_bar_ts:
                continue
            sig_score = float(ev.get("signal_score") if ev.get("signal_score") is not None else 50.0)
            ranked_candidates.append((sig_score, sym, ev, sig_side, eval_bar_ts, cd_until_ts))

        # Phase B: Sort simultaneous signals strictly by Multi-Factor ScoreRank (HIGHEST -> LOWEST!)
        ranked_candidates.sort(key=lambda x: x[0], reverse=True)
        opened_this_account = 0
        avail_margin_remaining = max(0.0, float(fresh_acct.get("exchange_available_usd") or 0.0) - pyr_margin_used)
        max_mr_slots = int(strat.get("max_mr_slots") or 0)
        max_short_slots = int(strat.get("max_short_slots") or 0)

        for rank_idx, (sig_score, sym, ev, sig_side, eval_bar_ts, cd_until_ts) in enumerate(ranked_candidates, start=1):
            # Defer locking bar_ts until we know whether block is transient (market closed / network error)!
            total_signals += 1

            sig_kind = str(ev.get("entry_kind") or "TR").upper()
            mr_open_now = sum(1 for kd in open_kinds.values() if kd == "MR")
            short_open_now = sum(1 for sd_o in open_symbols.values() if sd_o == "SHORT")
            funding_8h = float(ev.get("funding_rate_8h") or 0.0)
            latest_funding_8h = funding_8h
            if inject_evaluations is None and str(strat.get("market") or "").upper() == "CRYPTO":
                funding_8h, latest_funding_8h = bot_binance.get_rolling_funding_rate(
                    str(fresh_acct.get("mode") or "PAPER"),
                    sym,
                    periods=int(strat.get("funding_rolling_periods") or 9),
                    fallback=funding_8h,
                    account_id=aid,
                )
            raw_acct_fund = abs(float(fresh_acct.get("max_funding_rate_8h") or 0.0))
            strat_def_fund = abs(float(strat.get("default_max_funding_rate_8h") or 0.0))
            # Auto-upgrade legacy 0.0005 default on existing LIVE Crypto accounts to V3 0.0003 (3D-Avg cap)
            if strat_def_fund > 0.0 and (raw_acct_fund <= 0.0 or abs(raw_acct_fund - 0.0005) < 1e-9):
                max_fund = strat_def_fund
            else:
                max_fund = raw_acct_fund if raw_acct_fund > 0.0 else 0.0005
            # Side-aware Funding Guard (3D-Avg): LONG blocked when overcrowded > +0.03%/8h; SHORT blocked when < -0.03%/8h
            funding_blocked = (funding_8h > max_fund) if sig_side == "LONG" else (funding_8h < -max_fund)
            bar_range_atr = float(ev.get("bar_range_atr") or 0.0)
            spike_blocked = spike_cap > 0 and bar_range_atr > spike_cap
            gap_up_cap = float(strat.get("gap_up_cap_pct") or 0.0) if sig_side == "LONG" else float(strat.get("short_gap_up_cap_pct") or 0.0)
            gap_down_cap = float(strat.get("gap_down_cap_pct") or 0.0) if sig_side == "LONG" else float(strat.get("short_gap_down_cap_pct") or 0.0)
            eval_c_ref = float(ev.get("eval_close") or 0.0)
            live_p_ref = float(ev.get("live_price") or 0.0)
            gap_up_blocked = (
                gap_up_cap > 0.0
                and eval_c_ref > 0.0
                and live_p_ref > eval_c_ref * (1.0 + gap_up_cap)
            )
            gap_down_blocked = (
                gap_down_cap > 0.0
                and eval_c_ref > 0.0
                and live_p_ref < eval_c_ref * (1.0 - gap_down_cap)
            )
            gap_up_pct_val = ((live_p_ref / eval_c_ref) - 1.0) * 100.0 if (eval_c_ref > 0.0 and live_p_ref > 0.0) else 0.0
            cooldown_blocked = cd_until_ts > 0 and eval_bar_ts < cd_until_ts
            same_dir_open = sum(1 for sd in open_symbols.values() if sd == sig_side)
            rank_tag = f"[Top #{rank_idx}/{len(ranked_candidates)} · {sig_score:.0f}/100] " if len(ranked_candidates) > 1 else ""

            # Same-side portfolio open-risk heat cap (scales cleanly: R2.5%->8%, R3.0%->10%, R3.5%->12%!)
            max_same_side_risk_cap = _resolve_same_side_open_risk_cap(strat, risk_pct)
            eq_for_rcap = _resolve_effective_trading_equity(fresh_acct, sym)
            eff_r_base_chk = _resolve_effective_side_risk(strat, sig_side, risk_pct)
            vol_scale_chk = float(ev.get("vol_risk_mult") or 1.0)
            raw_sm = ev.get("sizing_mult")
            try:
                ev_s_mult = float(raw_sm) if raw_sm is not None else 1.0
                if not math.isfinite(ev_s_mult):
                    ev_s_mult = 1.0
            except Exception:
                ev_s_mult = 1.0
            eff_sizing_mult_chk = max(0.50, min(1.50, ev_s_mult * (us_breadth_mult if sig_side == "LONG" else 1.0)))
            sizing_eq_for_rcap = eq_for_rcap
            if bool(strat.get("use_locked_profit_equity", False)) and current_locked_profit_usd > 0.0:
                sizing_eq_for_rcap = min(eq_for_rcap * 1.75, eq_for_rcap + current_locked_profit_usd)
            hm_risk_scale = sizing_eq_for_rcap / max(eq_for_rcap, 1e-6)
            cur_side_risk_pct = (same_side_open_risk_usd.get(sig_side, 0.0) / max(eq_for_rcap, 1e-6)) * 100.0
            new_side_risk_pct = eff_r_base_chk * vol_scale_chk * eff_sizing_mult_chk * hm_risk_scale
            port_risk_cap_blocked = (
                max_same_side_risk_cap > 0.0
                and eq_for_rcap >= 10.0
                and (cur_side_risk_pct + new_side_risk_pct) > max_same_side_risk_cap
            )

            # Market Session & Rollover Spread-Spike Guard (Gold/Silver Weekend & 04:50-05:10 VN Rollover, US Stocks Weekend)
            session_ok, session_reason = (
                bot_mt5_bridge.check_market_session_open(strat.get("market", ""))
                if inject_evaluations is None
                else (True, "")
            )
            sig_lot_hint = ""
            if strat.get("market") in ("GOLD", "FOREX", "US_STOCK", "US_STOCKS"):
                est_qty, _, _, _ = compute_risk_sized_order(
                    equity=max(float(fresh_acct["equity_usd"]), 50.0),
                    entry_price=float(ev["live_price"]),
                    stop_loss=float(ev.get("sizing_stop") or ev["hard_stop"] or ev["stop_loss"]),
                    risk_per_trade_pct=eff_r_base_chk,
                    max_leverage=float(fresh_acct["leverage"]),
                    max_slots=max_slots,
                    existing_total_notional=existing_notional,
                    vol_scale=vol_scale_chk,
                    slot_notional_mult=slot_not_mult_strat,
                    sizing_mult=eff_sizing_mult_chk,
                )
                if est_qty > 0:
                    sig_lot_hint = _format_lot_hint_for_market(sym, est_qty, strat.get("market", ""))

            earnings_blocked = False
            earnings_reason = ""
            if (
                strat.get("market") == "US_STOCK"
                and inject_evaluations is None
                and session_ok
                and sym not in open_symbols
                and not cooldown_blocked
                and not spike_blocked
                and opened_this_account < max_new_per_cycle
                and len(open_symbols) < max_slots
                and same_dir_open < max_same_dir
                and can_auto_trade
            ):
                earnings_blocked, earnings_reason = _check_us_earnings_blackout(sym)

            if fresh_acct["is_locked"]:
                sig_status = "ALERT_ONLY_LOCKED"
                note = f"{rank_tag}Tài khoản đang KHÓA an toàn — chỉ gửi thông báo, không đặt lệnh."
            elif fresh_acct["is_paused"]:
                sig_status = "ALERT_ONLY_PAUSED"
                note = f"{rank_tag}Tài khoản đang TẠM DỪNG — chỉ gửi thông báo."
            elif fresh_acct["mode"] == "ALERT_ONLY":
                sig_status = "ALERT_ONLY"
                note = f"{rank_tag}Chế độ chỉ cảnh báo (Alert-Only)."
            elif fresh_acct["mode"] in ("TESTNET", "LIVE") and not _is_live_binance_account(fresh_acct, sym) and not _is_mt5_bridge_account(fresh_acct):
                sig_status = "ALERT_ONLY_NO_CONNECTOR"
                note = f"{rank_tag}Chế độ {fresh_acct['mode']} cần gắn API Key Binance (Crypto) hoặc Cầu nối Exness MT5 EA (Vàng/CP Mỹ)."
            elif not session_ok:
                sig_status = "SKIPPED_MARKET_CLOSED"
                note = f"{rank_tag}{session_reason}"
            elif earnings_blocked:
                sig_status = "SKIPPED_EARNINGS_RISK"
                note = f"{rank_tag}{earnings_reason}"
            elif sym in open_symbols:
                sig_status = "SKIPPED_ALREADY_OPEN"
                note = f"{rank_tag}Đang có vị thế mở trên {sym}."
            elif cooldown_blocked:
                sig_status = "SKIPPED_SL_COOLDOWN"
                note = f"{rank_tag}Đang trong thời gian nghỉ Cooldown sau SL ({fresh_acct.get('cooldown_bars', 2)} nến) để tránh quét liên hoàn."
            elif spike_blocked:
                sig_status = "SKIPPED_SPIKE_GUARD"
                note = f"{rank_tag}Nến giật bất thường ({bar_range_atr:.1f}×ATR > ngưỡng {spike_cap:.1f}×ATR) — né bẫy tin ra."
            elif gap_up_blocked:
                sig_status = "SKIPPED_GAP_UP_CHASE"
                note = (
                    f"{rank_tag}Mở cửa gap tăng +{gap_up_pct_val:.2f}% vượt trần +{gap_up_cap*100:.1f}% "
                    f"so với giá đóng nến tín hiệu ({eval_c_ref:,.2f} → {live_p_ref:,.2f}) — không mua đuổi."
                )
            elif gap_down_blocked:
                sig_status = "SKIPPED_GAP_DOWN_KNIFE"
                note = (
                    f"{rank_tag}Mở cửa gap giảm {gap_up_pct_val:.2f}% vượt ngưỡng -{gap_down_cap*100:.1f}% "
                    f"so với giá đóng nến tín hiệu ({eval_c_ref:,.2f} → {live_p_ref:,.2f}) — né bắt dao rơi tin xấu."
                )
            elif opened_this_account >= max_new_per_cycle:
                sig_status = "SKIPPED_LOWER_SCORE"
                note = f"{rank_tag}Ưu tiên {max_new_per_cycle} mã có điểm ScoreRank cao hơn trong phiên này."
            elif len(open_symbols) >= max_slots:
                sig_status = "SKIPPED_MAX_SLOTS"
                note = f"{rank_tag}Đã đủ {max_slots} slot đồng thời."
            elif sig_kind == "MR" and max_mr_slots > 0 and mr_open_now >= max_mr_slots:
                sig_status = "SKIPPED_MAX_MR_SLOTS"
                note = f"{rank_tag}Đã đủ {max_mr_slots} slot Mean-Rev bắt đáy (giữ chỗ ưu tiên cho Trend ST_RAW)."
            elif sig_side == "SHORT" and max_short_slots > 0 and short_open_now >= max_short_slots:
                sig_status = "SKIPPED_MAX_SHORT_SLOTS"
                note = f"{rank_tag}Đã đủ {max_short_slots} slot SHORT tối đa (kiểm soát rủi ro bear rally)."
            elif same_dir_open >= max_same_dir:
                sig_status = "SKIPPED_CORRELATION_CAP"
                note = f"{rank_tag}Đã đủ {max_same_dir} lệnh cùng chiều {sig_side} (chống rủi ro đồng pha)."
            elif port_risk_cap_blocked:
                sig_status = "SKIPPED_PORTFOLIO_RISK_CAP"
                note = (
                    f"{rank_tag}Trần rủi ro mở cùng chiều {sig_side}: đang mở {cur_side_risk_pct:.1f}% + mới {new_side_risk_pct:.1f}% "
                    f"> ngưỡng {max_same_side_risk_cap:g}% — chờ lệnh đang chạy khóa Hòa vốn để mở khóa slot."
                )
            elif funding_blocked:
                sig_status = "SKIPPED_HIGH_FUNDING"
                last_f_suffix = f" (kỳ gần nhất {latest_funding_8h*100:+.3f}%)" if abs(latest_funding_8h - funding_8h) >= 1e-6 else ""
                note = (
                    f"V3 Funding TB 3 ngày {funding_8h*100:+.3f}%/8h{last_f_suffix} bất lợi cho {sig_side} "
                    f"(ngưỡng ±{max_fund*100:.3f}%/8h — né FOMO quá nóng / bẫy squeeze)."
                )
            elif can_auto_trade:
                live_p = float(ev["live_price"])
                sl_ref = float(ev["hard_stop"] or ev["stop_loss"])
                sizing_sl_ref = float(ev.get("sizing_stop") or sl_ref)
                eq_now = _resolve_effective_trading_equity(fresh_acct, sym)
                max_lev = float(fresh_acct["leverage"])
                # Safety cap: limit non-BTC/ETH altcoins to max 1.5x isolated to prevent flash-crash liquidation!
                if strat["market"] == "CRYPTO" and sym.upper() not in ("BTCUSDT", "ETHUSDT"):
                    max_lev = min(max_lev, 1.5)

                eff_risk_pct = _resolve_effective_side_risk(strat, sig_side, risk_pct)
                vol_scale_ev = float(ev.get("vol_risk_mult") or 1.0)
                sizing_eq_now = eq_now
                if bool(strat.get("use_locked_profit_equity", False)) and current_locked_profit_usd > 0.0:
                    # Van Tharp House Money: compound early using profit ALREADY locked strictly past entry by BE/Trailing SL!
                    sizing_eq_now = min(eq_now * 1.75, eq_now + current_locked_profit_usd)
                qty, notional_usd, margin_usd, eff_lev = compute_risk_sized_order(
                    equity=sizing_eq_now,
                    entry_price=live_p,
                    stop_loss=sizing_sl_ref,
                    risk_per_trade_pct=eff_risk_pct,
                    max_leverage=max_lev,
                    max_slots=max_slots,
                    existing_total_notional=existing_notional,
                    vol_scale=vol_scale_ev,
                    slot_notional_mult=slot_not_mult_strat,
                    sizing_mult=eff_sizing_mult_chk,
                    port_equity_cap=eq_now,
                )
                # Real-Money Available-Margin Safety Guard (Binance & Exness MT5 Bridge!)
                # On Exness MT5, compare against conservative real broker margin (1:20 Gold / 1:5 US Stocks)
                # while keeping strategy leverage cap (`max_lev`) & `margin_usd` 100% unchanged!
                margin_insufficient = False
                usable_margin_cap: Optional[float] = None
                is_mt5_open = _is_mt5_bridge_account(fresh_acct)
                open_broker_lev = (
                    bot_mt5_bridge.get_mt5_conservative_leverage(str(strat.get("market") or ""), max_lev)
                    if is_mt5_open
                    else max(1.0, max_lev)
                )
                if (_is_live_binance_account(fresh_acct, sym) or is_mt5_open) and fresh_acct.get("last_exchange_sync_at"):
                    usable_margin_cap = max(0.0, avail_margin_remaining) * 0.92  # Keep 8% safety cushion for fees & slippage
                    broker_margin_req = notional_usd / open_broker_lev
                    if qty > 0 and broker_margin_req > usable_margin_cap:
                        if usable_margin_cap < 3.5:
                            qty = 0.0
                            margin_insufficient = True
                        else:
                            scale = usable_margin_cap / max(broker_margin_req, 1e-6)
                            qty = qty * scale
                            notional_usd = notional_usd * scale
                            margin_usd = notional_usd / max(1.0, max_lev)

                min_guard_reason = ""
                if qty > 0 and not margin_insufficient:
                    cur_open_risk_pct = (current_open_risk_usd / max(eq_now, 1e-6)) * 100.0
                    min_ok, qty, notional_usd, margin_usd, min_guard_reason = _apply_exchange_minimum_guard(
                        fresh_acct,
                        str(fresh_acct["mode"]),
                        sym,
                        str(strat.get("market") or ""),
                        live_p,
                        sl_ref,
                        eq_now,
                        eff_risk_pct,
                        max_lev,
                        usable_margin_cap,
                        qty,
                        notional_usd,
                        margin_usd,
                        current_open_risk_pct=cur_open_risk_pct,
                        existing_notional=existing_notional,
                        daily_max_loss_pct=float(fresh_acct.get("daily_max_loss_pct") or 6.0),
                        max_slots=max_slots,
                    )
                    if not min_ok:
                        qty = 0.0

                if margin_insufficient:
                    sig_status = "SKIPPED_INSUFFICIENT_MARGIN"
                    note = f"{rank_tag}Số dư khả dụng trên sàn (${avail_margin_remaining:,.2f}) không đủ ký quỹ tối thiểu cho lệnh mới."
                elif min_guard_reason:
                    sig_status = "SKIPPED_BELOW_EXCHANGE_MIN"
                    note = f"{rank_tag}{min_guard_reason}"
                elif qty <= 0:
                    sig_status = "SKIPPED_RISK_CAP"
                    note = "Vốn khả dụng (<$10) hoặc đã chạm trần tổng đòn bẩy danh mục / khoảng SL không hợp lệ."
                else:
                    exec_mode = fresh_acct["mode"]
                    exec_order_type = entry_style
                    expected_open_price = live_p
                    exchange_ok = True
                    exchange_err = ""
                    mt5_open_lots = 0.0
                    tp1_order_id_open = ""
                    tp1_placed_p = 0.0
                    hard_tp_placed_p = 0.0
                    partial_r_pre, partial_frac_pre, _, _, _, _ = _strat_side_exit_cfg(strat, sig_side)
                    use_partial_pre = bool(fresh_acct.get("use_partial_tp_runner", True)) and partial_r_pre > 0
                    hard_tp_r_open = float(strat.get("short_hard_tp_r") or 0.0) if (sig_side == "SHORT" and sig_kind == "TR") else 0.0
                    is_naked_emergency = False
                    if _is_live_binance_account(fresh_acct, sym):
                        pre_sl_dist = abs(live_p - sl_ref)
                        ex_open = bot_binance.open_futures_position(
                            account_id=aid,
                            mode=exec_mode,
                            symbol=sym,
                            side=sig_side,
                            qty=qty,
                            leverage=max_lev,
                            entry_style=entry_style,
                            limit_price=float(ev.get("eval_close") or live_p),
                            stop_loss_price=sl_ref,
                            current_price=live_p,
                            sl_distance=pre_sl_dist,
                            tp1_r=partial_r_pre if use_partial_pre else 0.0,
                            tp1_frac=partial_frac_pre if use_partial_pre else 0.0,
                            hard_tp_r=hard_tp_r_open if (not use_partial_pre) else 0.0,
                        )
                        if not ex_open.get("ok"):
                            exchange_ok = False
                            exchange_err = str(ex_open.get("error") or "Binance execution error")
                            if ex_open.get("emergency_close_failed"):
                                is_naked_emergency = True
                                if float(ex_open.get("fill_price") or 0.0) > 0:
                                    live_p = float(ex_open["fill_price"])
                                if float(ex_open.get("server_sl_price") or 0.0) > 0:
                                    sl_ref = float(ex_open["server_sl_price"])
                                if float(ex_open.get("qty") or 0.0) > 0:
                                    qty = float(ex_open["qty"])
                                    notional_usd = qty * live_p
                                    margin_usd = notional_usd / max(1.0, max_lev)
                        else:
                            if float(ex_open.get("fill_price") or 0.0) > 0:
                                live_p = float(ex_open["fill_price"])
                            if float(ex_open.get("server_sl_price") or 0.0) > 0:
                                sl_ref = float(ex_open["server_sl_price"])
                            if float(ex_open.get("qty") or 0.0) > 0:
                                qty = float(ex_open["qty"])
                                notional_usd = qty * live_p
                                margin_usd = notional_usd / max(1.0, max_lev)
                            tp1_order_id_open = str(ex_open.get("tp1_order_id") or "")
                            tp1_placed_p = float(ex_open.get("tp1_price") or 0.0)
                            hard_tp_placed_p = float(ex_open.get("hard_tp_price") or 0.0)
                            exec_order_type = str(ex_open.get("order_type") or entry_style)
                    elif _is_mt5_bridge_account(fresh_acct):
                        mt5_open_lots = bot_mt5_bridge.compute_mt5_lots(sym, qty, strat.get("market", ""))["lots"]
                        exec_order_type = "MT5_EA_BRIDGE"

                    if (not exchange_ok) and (not is_naked_emergency):
                        sig_status = "EXCHANGE_ORDER_FAILED"
                        note = f"Lỗi đặt lệnh {exec_mode}: {exchange_err}"
                        append_audit_log(
                            user_id=uid,
                            account_id=aid,
                            event_type="EXCHANGE_ORDER_FAILED",
                            severity="CRITICAL",
                            summary=f"Lỗi đặt lệnh {exec_mode} {sig_side} {sym}: {exchange_err}",
                        )
                        _notify_security_throttled(
                            uid,
                            f"ord_fail:{aid}:{sym}",
                            f"🚨 LỖI ĐẶT LỆNH {exec_mode} · {sym}",
                            f"Ví: {fresh_acct['name']}\nChiều: {sig_side}\nLý do: {exchange_err}\nVui lòng kiểm tra API Key / số dư / vùng IP / Position Mode!",
                            900.0,
                        )
                    else:
                        if is_naked_emergency:
                            append_audit_log(
                                user_id=uid,
                                account_id=aid,
                                event_type="EXCHANGE_EMERGENCY_CLOSE_FAILED",
                                severity="CRITICAL",
                                summary=exchange_err,
                            )
                            notify_security_event(
                                uid,
                                f"🚨 KHẨN CẤP: VỊ THẾ CHƯA CÓ SL · {sym}",
                                f"Ví: {fresh_acct['name']}\n{exchange_err}\nBot đã ghi nhận vị thế để Watchdog tự gắn lại SL / đóng khẩn cấp — hãy kiểm tra app Binance NGAY!",
                            )
                        fee_rate = strat["fee_maker"] if (entry_style == "LIMIT_RETEST_CLOSE" or fresh_acct["order_type"] == "LIMIT_MAKER") else strat["fee_taker"]
                        open_fee = notional_usd * fee_rate
                        pos_id = str(uuid.uuid4())
                        partial_r, _, partial2_r, _, _, _ = _strat_side_exit_cfg(strat, sig_side)
                        use_partial_open = bool(fresh_acct.get("use_partial_tp_runner", True)) and partial_r > 0
                        if _is_live_binance_account(fresh_acct, sym):
                            ev_c_sl = float(ev["stop_loss"] or 0.0)
                            ev_h_sl = float(ev["hard_stop"] or 0.0)
                            if ev_c_sl > 0 and ev_h_sl > 0 and abs(ev_c_sl - ev_h_sl) > 1e-9:
                                close_sl_dist = abs(expected_open_price - ev_c_sl)
                                db_close_sl = _round_px(live_p - close_sl_dist) if sig_side == "LONG" else _round_px(live_p + close_sl_dist)
                            else:
                                db_close_sl = sl_ref
                            db_hard_sl = sl_ref
                        else:
                            db_close_sl = float(ev["stop_loss"])
                            db_hard_sl = float(ev["hard_stop"])
                        sl_dist_open = abs(live_p - sl_ref)
                        if (sig_side == "LONG" and sl_ref >= live_p) or (sig_side == "SHORT" and sl_ref <= live_p) or sl_dist_open <= 0:
                            atr_fb = max(float(ev.get("atr") or 0.0), live_p * 0.01)
                            sl_ref = _round_px(live_p - 2.0 * atr_fb) if sig_side == "LONG" else _round_px(live_p + 2.0 * atr_fb)
                            db_close_sl = sl_ref
                            db_hard_sl = sl_ref
                            sl_dist_open = abs(live_p - sl_ref)
                        partial_tp_p = (
                            tp1_placed_p
                            if tp1_placed_p > 0
                            else (
                                _round_px(live_p + partial_r * sl_dist_open)
                                if sig_side == "LONG"
                                else _round_px(live_p - partial_r * sl_dist_open)
                            )
                        ) if use_partial_open else 0.0
                        partial2_tp_p = (
                            _round_px(live_p + partial2_r * sl_dist_open)
                            if sig_side == "LONG"
                            else _round_px(live_p - partial2_r * sl_dist_open)
                        ) if (use_partial_open and partial2_r > 0) else 0.0
                        if hard_tp_r_open > 0.0 and not use_partial_open:
                            raw_final_htp = (
                                hard_tp_placed_p
                                if hard_tp_placed_p > 0.0
                                else (
                                    _round_px(live_p + hard_tp_r_open * sl_dist_open)
                                    if sig_side == "LONG"
                                    else _round_px(live_p - hard_tp_r_open * sl_dist_open)
                                )
                            )
                            final_tp_p = raw_final_htp if raw_final_htp > 0.0 else 0.0
                        else:
                            final_tp_p = (
                                0.0
                                if (
                                    use_partial_open
                                    or float(strat.get("be_lock_r") or 0.0) > 0
                                    or strat_id == "us_mega15_1d_rsi2"
                                )
                                else float(ev["take_profit"])
                            )
                        tp_dist_open = abs(final_tp_p - live_p) if final_tp_p > 0 else 0.0
                        if _is_mt5_bridge_account(fresh_acct) and mt5_open_lots > 0:
                            enqueue_mt5_command(
                                account_id=aid,
                                action="OPEN",
                                symbol=sym,
                                side=sig_side,
                                lots=mt5_open_lots,
                                stop_loss=sl_ref,
                                take_profit=final_tp_p,
                                position_id=pos_id,
                                sl_dist=sl_dist_open,
                                tp_dist=tp_dist_open,
                            )
                        with db_conn() as conn:
                            conn.execute(
                                """
                                INSERT INTO bot_positions (
                                    id, account_id, symbol, side, strategy, status,
                                    entry_price, current_price, best_price, qty, notional_usd, margin_usd, leverage,
                                    stop_loss_price, hard_stop_price, take_profit_price, atr_at_entry,
                                    init_sl_dist, partial_tp_price, partial_tp_done, partial_tp2_price, partial_tp2_done, realized_partial_usd,
                                    tp1_order_id, entry_kind, init_entry_price, init_qty, pyr_done,
                                    funding_paid_usd, fee_paid_usd, unrealized_pnl_usd, unrealized_pnl_pct,
                                    opened_at, last_funding_at
                                ) VALUES (?, ?, ?, ?, ?, 'OPEN', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, 0, 0.0, ?, ?, ?, ?, 0, 0.0, ?, ?, ?, ?, ?)
                                """,
                                (
                                    pos_id, aid, sym, sig_side, strat_id,
                                    live_p, live_p, live_p, qty, round(notional_usd, 2), round(margin_usd, 2), round(eff_lev, 2),
                                    db_close_sl, db_hard_sl, final_tp_p, float(ev["atr"]),
                                    round(sl_dist_open, 6), partial_tp_p, partial2_tp_p, tp1_order_id_open,
                                    sig_kind, live_p, qty,
                                    round(open_fee, 4), round(-open_fee, 2), round((-open_fee / max(margin_usd, 1e-6)) * 100.0, 2),
                                    now_iso, now_iso,
                                ),
                            )
                            open_slip_bps = _calc_slippage_bps(sig_side, "OPEN", expected_open_price, live_p)
                            conn.execute(
                                """
                                INSERT INTO bot_orders (id, account_id, position_id, symbol, side, action, order_type, mode, price, expected_price, slippage_bps, qty, notional_usd, fee_usd, reason, created_at)
                                VALUES (?, ?, ?, ?, ?, 'OPEN', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                                """,
                                (
                                    str(uuid.uuid4()), aid, pos_id, sym, sig_side, exec_order_type, exec_mode,
                                    live_p, _round_px(expected_open_price), open_slip_bps, qty, round(notional_usd, 2), round(open_fee, 4),
                                    f"Risk {eff_risk_pct:g}% | {ev.get('score_text', '')}", now_iso,
                                ),
                            )
                        open_symbols[sym] = sig_side
                        open_kinds[sym] = sig_kind
                        existing_notional += notional_usd
                        opened_r_usd = abs(live_p - sl_ref) * qty
                        current_open_risk_usd += opened_r_usd
                        same_side_open_risk_usd[sig_side] = same_side_open_risk_usd.get(sig_side, 0.0) + opened_r_usd
                        exec_broker_margin_deduct = (notional_usd / open_broker_lev) if is_mt5_open else margin_usd
                        avail_margin_remaining = max(0.0, avail_margin_remaining - exec_broker_margin_deduct)
                        total_opened += 1
                        opened_this_account += 1
                        if is_naked_emergency:
                            sig_status = "EXCHANGE_SL_MISSING_NAKED"
                            note = f"{rank_tag}CẢNH BÁO: Khớp {exec_mode} {sig_side} nhưng thiếu SL & đóng khẩn cấp thất bại — Watchdog đang bám sát!"
                        else:
                            sig_status = f"EXECUTED_{exec_mode}"
                            note = f"{rank_tag}Khớp {exec_mode} {sig_side} · Risk {eff_risk_pct:g}% · Notional ${notional_usd:,.0f} (Ký quỹ ${margin_usd:,.0f})"
                        sig_lot_hint = _format_lot_hint_for_market(sym, qty, strat.get("market", ""))
                        notify_trade_execution(
                            user_id=uid,
                            account_name=fresh_acct["name"],
                            mode=exec_mode,
                            action="OPEN",
                            symbol=sym,
                            side=sig_side,
                            price=live_p,
                            qty=qty,
                            leverage=eff_lev,
                            reason=f"Risk {eff_risk_pct:g}% · {ev.get('score_text', '')}",
                            lot_hint=sig_lot_hint,
                        )
            else:
                sig_status = "ALERT_ONLY"
                note = "Chỉ ghi nhận tín hiệu."

            # Lock bar permanently EXCEPT on transient states (market rollover/pre-open or transient exchange error)
            should_lock_bar = sig_status not in ("SKIPPED_MARKET_CLOSED", "EXCHANGE_ORDER_FAILED")
            if should_lock_bar:
                _update_bar_lock(aid, sym, last_bar_ts=eval_bar_ts)

            should_notify = True
            if not should_lock_bar:
                with db_conn() as conn:
                    dup_row = conn.execute(
                        "SELECT 1 FROM bot_signals WHERE account_id = ? AND symbol = ? AND status = ? AND created_at >= ? LIMIT 1",
                        (aid, sym, sig_status, (_utc_now() - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")),
                    ).fetchone()
                if dup_row:
                    should_notify = False

            if should_notify:
                record_signal(
                    user_id=uid,
                    account_id=aid,
                    symbol=sym,
                    strategy=strat_id,
                    timeframe=strat["timeframe"],
                    htf_timeframe=strat["htf_timeframe"],
                    side=sig_side,
                    price=float(ev["live_price"]),
                    stop_loss=float(ev["stop_loss"]),
                    hard_stop=float(ev["hard_stop"]),
                    take_profit=float(ev["take_profit"]),
                    atr=float(ev["atr"]),
                    funding_rate_8h=funding_8h,
                    score_text=ev.get("score_text", ""),
                    status=sig_status,
                    note=note,
                )
                notify_signal(
                    user_id=uid,
                    account_name=fresh_acct["name"],
                    symbol=sym,
                    side=sig_side,
                    timeframe=strat["timeframe"],
                    htf_timeframe=strat["htf_timeframe"],
                    price=float(ev["live_price"]),
                    stop_loss=float(ev["stop_loss"]),
                    hard_stop=float(ev["hard_stop"]),
                    take_profit=float(ev["take_profit"]),
                    status_label=sig_status,
                    note=note,
                    lot_hint=sig_lot_hint,
                )

        with db_conn() as conn:
            if deferred_mtm_rows:
                conn.executemany(
                    """
                    UPDATE bot_positions
                    SET entry_price = ?, current_price = ?, best_price = ?, qty = ?, notional_usd = ?, margin_usd = ?,
                        stop_loss_price = ?, hard_stop_price = ?,
                        partial_tp_done = ?, partial_tp2_done = ?, realized_partial_usd = ?,
                        pyr_done = ?, fee_paid_usd = ?, funding_paid_usd = ?, last_funding_at = ?,
                        unrealized_pnl_usd = ?, unrealized_pnl_pct = ?
                    WHERE id = ?
                    """,
                    deferred_mtm_rows,
                )
            conn.execute("UPDATE bot_accounts SET last_scan_at = ? WHERE id = ?", (now_iso, aid))
        if aid in bucket_updates_by_acct:
            _acct_syms_done = acct_symbols_map.get(aid, [])
            if (not _acct_syms_done) or any((s, strat_id) in eval_results for s in _acct_syms_done):
                pending_bucket_updates.update(bucket_updates_by_acct[aid])
        # Commit Cloud Vault FIRST (raises VaultOccConflictError on OCC before flushing Telegram!)
        if acct_batch_ctx is not None:
            _b_ctx = acct_batch_ctx
            acct_batch_ctx = None
            _b_ctx.__exit__(None, None, None)
        if tg_defer_ctx is not None:
            _t_ctx = tg_defer_ctx
            tg_defer_ctx = None
            _t_ctx.__exit__(None, None, None)
        break
      except VaultOccConflictError as occ_exc:
        total_signals, total_opened, total_closed = _snap_counters
        if acct_batch_ctx is not None:
            try:
                acct_batch_ctx.__exit__(type(occ_exc), occ_exc, occ_exc.__traceback__)
            except BaseException:
                pass
            acct_batch_ctx = None
        if tg_defer_ctx is not None:
            try:
                tg_defer_ctx.__exit__(type(occ_exc), occ_exc, occ_exc.__traceback__)
            except BaseException:
                pass
            tg_defer_ctx = None
        if _occ_try < _occ_max - 1:
            time.sleep(0.15 * (_occ_try + 1))
            continue
        account_errors.append(f"{acct.get('name', acct.get('id', '?'))}: Cloud Vault OCC conflict after {_occ_max} attempts")
        break
      except Exception as acct_exc:
        if acct_batch_ctx is not None:
            try:
                acct_batch_ctx.__exit__(type(acct_exc), acct_exc, acct_exc.__traceback__)
            except BaseException:
                pass
            acct_batch_ctx = None
        if tg_defer_ctx is not None:
            try:
                tg_defer_ctx.__exit__(type(acct_exc), acct_exc, acct_exc.__traceback__)
            except BaseException:
                pass
            tg_defer_ctx = None
        err_lbl = f"{acct.get('name', acct.get('id', '?'))}: {acct_exc}"
        account_errors.append(err_lbl)
        try:
            msg_ae = f"Lỗi bất ngờ chu kỳ tài khoản {err_lbl} — Bot đã cách ly lỗi và tiếp tục quét các ví còn lại!"
            append_audit_log(
                user_id=str(acct.get("user_id") or ""),
                account_id=str(acct.get("id") or ""),
                event_type="BOT_ACCOUNT_CYCLE_ERROR",
                severity="CRITICAL",
                summary=msg_ae,
            )
            _notify_security_throttled(
                str(acct.get("user_id") or ""),
                f"acct_err:{acct.get('id', '?')}",
                f"🚨 LỖI CHU KỲ VÍ BOT · {acct.get('name', '?')}",
                msg_ae,
                1800.0,
            )
        except Exception:
            pass
        break
      finally:
        if acct_batch_ctx is not None:
            try:
                acct_batch_ctx.__exit__(None, None, None)
            except BaseException:
                pass
        if tg_defer_ctx is not None:
            try:
                tg_defer_ctx.__exit__(None, None, None)
            except BaseException:
                pass

    if inject_evaluations is None:
        seen_uids = {str(a.get("user_id") or "") for a in accounts if a.get("user_id")}
        if user_id is None and account_id is None:
            try:
                with db_conn() as conn:
                    for r_vn_u in conn.execute("SELECT DISTINCT user_id FROM vn_holdings WHERE status = 'OPEN'").fetchall():
                        if r_vn_u["user_id"]:
                            seen_uids.add(str(r_vn_u["user_id"]))
            except Exception:
                pass
        elif user_id:
            seen_uids.add(str(user_id))

        last_post_ops_ts = 0.0
        try:
            last_post_ops_ts = float(buckets.get("cron_last_post_ops_ts") or 0.0)
        except Exception:
            last_post_ops_ts = 0.0
        run_post_ops = (
            scan_mode == "full"
            or bool(full_scan_accts)
            or bool(pending_bucket_updates)
            or (total_opened + total_closed) > 0
            or (now_ts_pre - last_post_ops_ts) >= 1500.0
        )

        def _post_cycle_snapshots_and_digests() -> None:
            for bk_k, bk_v in pending_bucket_updates.items():
                try:
                    set_runtime_setting(bk_k, bk_v)
                except Exception:
                    pass
            if not run_post_ops:
                return
            try:
                set_runtime_setting("cron_last_post_ops_ts", str(int(now_ts_pre)))
            except Exception:
                pass
            for uid_rem in seen_uids:
                try:
                    record_user_equity_snapshots(uid_rem, now_dt=now_dt)
                except Exception:
                    pass
                try:
                    check_mt5_ea_watchdog(uid_rem, now_dt=now_dt)
                except Exception:
                    pass
                try:
                    check_exness_vps_inactivity(uid_rem, now_dt=now_dt)
                except Exception:
                    pass
                try:
                    maybe_send_monthly_rebalance_reminder(uid_rem, now_dt=now_dt)
                except Exception:
                    pass
                try:
                    maybe_send_drift_rebalance_alert(uid_rem, now_dt=now_dt)
                except Exception:
                    pass
                try:
                    maybe_send_weekly_report(uid_rem, now_dt=now_dt)
                except Exception:
                    pass
                try:
                    maybe_send_daily_digest(uid_rem, now_dt=now_dt)
                except Exception:
                    pass
                try:
                    maybe_send_vn_holdings_eod_alert(uid_rem, now_dt=now_dt, force_send=False)
                except Exception:
                    pass

        if run_post_ops or pending_bucket_updates:
            with defer_telegram_notifications():
                run_vault_atomic(_post_cycle_snapshots_and_digests, max_retries=2)

    return {
        "scanned_symbols": len(eval_results),
        "target_symbols": len(scan_jobs),
        "signals_found": total_signals,
        "opened": total_opened,
        "closed": total_closed,
        "accounts_processed": len(accounts),
        "full_scan_accounts": len(full_scan_accts),
        "scan_mode": scan_mode,
        "errors_count": len(account_errors),
        "account_errors": account_errors,
        "scanned_at": now_iso,
    }


# ---------------------------------------------------------------------------
# V3.5 Standard Zero-Liquidation Sizing & Leverage Default (6Y 2021-2026 Verified)
# Single unified production standard:
#   - Gold & Silver: Risk 3.0% · Leverage x8 · Hawkish 0.40x · Carver ATR50x0.85
#   - Crypto Top-50: Risk 3.0% LONG / 3.0% SHORT · x2 BTC/ETH · x1.5 Altcoin (0 Liq) · SL Short 2.0x · Cap 10%
#   - US Stocks 120: Risk 3.0% · Leverage x2 · SlotCap 2.0x · Exness ETF Auto-Filter
# ---------------------------------------------------------------------------

DEFAULT_SIZING_PROFILE = "V31_STANDARD"

SIZING_PROFILES: Dict[str, Dict[str, Any]] = {
    "V31_STANDARD": {
        "id": "V31_STANDARD",
        "short_label": "🏆 Chuẩn Tối ưu (0 Thanh lý)",
        "label": "Cấu hình Chuẩn Tối ưu (0 Thanh lý)",
        "badge": "6Y LIVE $3.54k→$179.5k (+92.5%/năm, DD -14.6%, Cal 6.35, PF 4.29) · No-Rebal $320.2k",
        "description": "Chuẩn mặc định tối ưu (KHÔNG tăng đòn bẩy rủi ro): Vàng R3.0%·x8 (Khiên DXY/TNX 0.40× + Carver VolFloor) | Crypto R3.0%/S3.0%·x2/x1.5 (Beta60 + Yang-Zhang Floor + Van Tharp HouseMoney) | CP Mỹ R3.0%·x2 (SlotCap 2.0× + López de Prado Meta ±30% + Market Breadth + YZ Blend).",
        "recommended": True,
        "pillars": {
            "bot_gold_4h1d_keltner": {
                "risk_per_trade_pct": 3.0,
                "leverage": 8.0,
                "daily_max_loss_pct": 6.0,
                "max_dd_pct": 26.0,
                "default_name_live": "💰 LIVE · Exness Vàng & Bạc",
                "default_name_test": "🏆 TOP 1 · Vàng & Bạc (x8 · R3%)",
            },
            "bot_crypto_1d_supertrend": {
                "risk_per_trade_pct": 3.0,
                "leverage": 2.0,
                "daily_max_loss_pct": 7.0,
                "max_dd_pct": 38.0,
                "max_funding_rate_8h": 0.0003,
                "default_name_live": "💰 LIVE · Binance Crypto Top-50",
                "default_name_test": "🥈 TOP 2 · Crypto Top-50 (x2/x1.5 · R3%)",
            },
            "us_mega15_1d_rsi2": {
                "risk_per_trade_pct": 3.0,
                "leverage": 2.0,
                "daily_max_loss_pct": 6.0,
                "max_dd_pct": 25.0,
                "default_name_live": "💰 LIVE · Exness Cổ phiếu Mỹ Top-120",
                "default_name_test": "🥉 TOP 3 · Cổ phiếu Mỹ Top-120 (x2 · R3%)",
            },
        },
    },
}

# ---------------------------------------------------------------------------
# V3.5 Monthly Portfolio Rebalance & Sortino Downside-Vol Risk Parity Engine
# Supports 5 Institutional Profiles (verified 6Y 2021-2026 on LIVE $3,541 & $30k smooth):
#   1) GROWTH_30_40_30 (V3.5 Default): 30% Gold / 40% Crypto / 30% US (+92.5%/yr, $179.5k, DD -14.6%, Cal 6.35, PF 4.29)
#   2) SORTINO_PARITY_60D (V3.5 Pro):  Dynamic 60D Downside Semi-Deviation Parity (+88.4%/yr, $157.5k, DD -10.8%, Cal 8.16, Sh 2.82, So 4.80)
#   3) MAX_PROFIT_25_50_25:            25% Gold / 50% Crypto / 25% US (Max compounding, 0 Liq)
#   4) DEFENSIVE_25_35_40:             25% Gold / 35% Crypto / 40% US (+88.0%/yr, $155.7k, DD -13.3%, Cal 6.63, Sh 2.61)
#   5) RISK_PARITY_INVVOL:             Dynamic 60D Inverse-Vol (Bridgewater)
# ---------------------------------------------------------------------------

DEFAULT_REBALANCE_PROFILE = "GROWTH_30_40_30"

REBALANCE_PROFILES: Dict[str, Dict[str, Any]] = {
    "GROWTH_30_40_30": {
        "id": "GROWTH_30_40_30",
        "short_label": "30 / 40 / 30",
        "label": "Cân bằng Tăng trưởng (30% Vàng · 40% Crypto · 30% CP Mỹ)",
        "badge": "+92.5%/năm ($179.5k) · DD -14.6% · Cal 6.35 · PF 4.29",
        "weights": {
            "bot_gold_4h1d_keltner": 0.30,
            "bot_crypto_1d_supertrend": 0.40,
            "us_mega15_1d_rsi2": 0.30,
        },
        "dynamic": False,
    },
    "SORTINO_PARITY_60D": {
        "id": "SORTINO_PARITY_60D",
        "short_label": "🏆 Sortino Parity 60D",
        "label": "Sortino Risk Parity 60D (Chỉ đo Biến động Âm — Riskfolio · Calmar 8.16)",
        "badge": "Đỉnh Lãi/DD: +88.4%/năm ($157.5k) · DD -10.8% · Cal 8.16 · Sh 2.82 · So 4.80",
        "weights": {
            "bot_gold_4h1d_keltner": 0.35,
            "bot_crypto_1d_supertrend": 0.25,
            "us_mega15_1d_rsi2": 0.40,
        },
        "dynamic": True,
        "vol_metric": "downside",
    },
    "MAX_PROFIT_25_50_25": {
        "id": "MAX_PROFIT_25_50_25",
        "short_label": "25 / 50 / 25 (Tối đa Lãi)",
        "label": "Tối đa hóa Lợi nhuận (25% Vàng · 50% Crypto · 25% CP Mỹ)",
        "badge": "Tăng tốc lãi kép tối đa · 0 Thanh lý",
        "weights": {
            "bot_gold_4h1d_keltner": 0.25,
            "bot_crypto_1d_supertrend": 0.50,
            "us_mega15_1d_rsi2": 0.25,
        },
        "dynamic": False,
    },
    "DEFENSIVE_25_35_40": {
        "id": "DEFENSIVE_25_35_40",
        "short_label": "25 / 35 / 40 (Phòng thủ)",
        "label": "Phòng thủ Truyền thống (25% Vàng · 35% Crypto · 40% CP Mỹ)",
        "badge": "+88.0%/năm ($155.7k) · DD -13.3% · Cal 6.63 · Sh 2.61",
        "weights": {
            "bot_gold_4h1d_keltner": 0.25,
            "bot_crypto_1d_supertrend": 0.35,
            "us_mega15_1d_rsi2": 0.40,
        },
        "dynamic": False,
    },
    "RISK_PARITY_INVVOL": {
        "id": "RISK_PARITY_INVVOL",
        "short_label": "⚖️ Risk Parity 60D",
        "label": "Risk Parity Động 60D (Tự chia theo 1/Biến động — Bridgewater)",
        "badge": "DD thấp (~-11.5%) · Calmar 6.8+ · Sh 2.64+",
        "weights": {
            "bot_gold_4h1d_keltner": 0.35,
            "bot_crypto_1d_supertrend": 0.20,
            "us_mega15_1d_rsi2": 0.45,
        },
        "dynamic": True,
        "vol_metric": "total",
    },
}

REBALANCE_TARGET_WEIGHTS: Dict[str, float] = dict(REBALANCE_PROFILES[DEFAULT_REBALANCE_PROFILE]["weights"])

_REBALANCE_PILLAR_META: List[Dict[str, Any]] = [
    {
        "strategy": "bot_gold_4h1d_keltner",
        "vol_key": "gold",
        "rank": "🏆 TOP 1",
        "label": "Vàng & Bạc (Exness)",
        "exchange": "EXNESS_CFD",
        "weight": 0.30,
    },
    {
        "strategy": "bot_crypto_1d_supertrend",
        "vol_key": "crypto",
        "rank": "🥈 TOP 2",
        "label": "Crypto Top-50 (Binance)",
        "exchange": "BINANCE_FUTURES",
        "weight": 0.40,
    },
    {
        "strategy": "us_mega15_1d_rsi2",
        "vol_key": "us",
        "rank": "🥉 TOP 3",
        "label": "Cổ phiếu Mỹ Top-120 (Exness)",
        "exchange": "EXNESS_CFD",
        "weight": 0.30,
    },
]


def get_user_rebalance_profile(user_id: str) -> str:
    raw = str(get_runtime_setting(f"rebal_profile:{user_id}", DEFAULT_REBALANCE_PROFILE) or "").upper().strip()
    return raw if raw in REBALANCE_PROFILES else DEFAULT_REBALANCE_PROFILE


def set_user_rebalance_profile(user_id: str, profile: str) -> str:
    p = str(profile or "").upper().strip()
    if p not in REBALANCE_PROFILES:
        p = DEFAULT_REBALANCE_PROFILE
    set_runtime_setting(f"rebal_profile:{user_id}", p)
    return p


def _resolve_profile_weights(
    profile_id: str,
    vols_override: Optional[Dict[str, float]] = None,
    downside_vols_override: Optional[Dict[str, float]] = None,
) -> Tuple[Dict[str, float], Dict[str, float], Dict[str, float], bool]:
    """Returns (strategy_weights, pillar_vols_60d, pillar_downside_vols_60d, vols_live)."""
    pdef = REBALANCE_PROFILES.get(profile_id, REBALANCE_PROFILES[DEFAULT_REBALANCE_PROFILE])
    if (not pdef.get("dynamic")) and vols_override is None and downside_vols_override is None:
        # Fixed target weights (e.g. GROWTH_30_40_30): return immediately with cached/default vols
        # without burning 3 sequential Yahoo+Binance HTTP fetches on every cold Vercel UI refresh!
        with _REGIME_LOCK:
            vols_c = dict(_PILLAR_VOL_CACHE["vols"])
            d_vols_c = dict(_PILLAR_VOL_CACHE.get("downside_vols") or {"gold": 0.12, "crypto": 0.36, "us": 0.11})
            live_c = bool(_PILLAR_VOL_CACHE.get("live", False))
        return dict(pdef["weights"]), vols_c, d_vols_c, live_c

    if vols_override is not None or downside_vols_override is not None:
        v_src = vols_override or {}
        vols = {
            "gold": max(0.05, float(v_src.get("gold", 0.18))),
            "crypto": max(0.05, float(v_src.get("crypto", 0.55))),
            "us": max(0.05, float(v_src.get("us", 0.16))),
        }
        d_src = downside_vols_override if downside_vols_override is not None else {
            k: round(v * 0.68, 4) for k, v in vols.items()
        }
        d_vols = {
            "gold": max(0.03, float(d_src.get("gold", 0.12))),
            "crypto": max(0.03, float(d_src.get("crypto", 0.36))),
            "us": max(0.03, float(d_src.get("us", 0.11))),
        }
        vols_live = True
    else:
        vinfo = _get_pillar_realized_vols_60d()
        vols = dict(vinfo["vols"])
        d_vols = dict(vinfo.get("downside_vols") or {"gold": 0.12, "crypto": 0.36, "us": 0.11})
        vols_live = bool(vinfo["live"])

    if not pdef.get("dynamic"):
        return dict(pdef["weights"]), vols, d_vols, vols_live

    # Sortino Downside-Vol Parity (penalizes ONLY downside semi-deviation!) vs Bridgewater Total-Vol Risk Parity
    use_downside = str(pdef.get("vol_metric") or "total") == "downside"
    src_v = d_vols if use_downside else vols
    fl_g = 0.04 if use_downside else 0.06
    fl_c = 0.06 if use_downside else 0.10
    fl_u = 0.04 if use_downside else 0.06
    inv_g = 1.0 / max(src_v["gold"], fl_g)
    inv_c = 1.0 / max(src_v["crypto"], fl_c)
    inv_u = 1.0 / max(src_v["us"], fl_u)
    tot_inv = inv_g + inv_c + inv_u
    raw_w = [inv_g / tot_inv, inv_c / tot_inv, inv_u / tot_inv]
    clamped = [max(0.15, min(0.55, w)) for w in raw_w]
    s_clamped = sum(clamped)
    norm_w = [round(w / s_clamped, 4) for w in clamped]
    norm_w[2] = round(max(0.0, 1.0 - norm_w[0] - norm_w[1]), 4)
    return {
        "bot_gold_4h1d_keltner": norm_w[0],
        "bot_crypto_1d_supertrend": norm_w[1],
        "us_mega15_1d_rsi2": norm_w[2],
    }, vols, d_vols, vols_live


def _is_live_zone_account(a: Dict[str, Any]) -> bool:
    return (
        str(a.get("mode") or "").upper() == "LIVE"
        or "LIVE" in str(a.get("name") or "").upper()
        or "LIVE" in str((a.get("credentials") or {}).get("permissions_note") or "").upper()
    )


def compute_rebalance_plan(
    user_id: str,
    zone: str = "TEST",
    profile: Optional[str] = None,
    vols_override: Optional[Dict[str, float]] = None,
    downside_vols_override: Optional[Dict[str, float]] = None,
) -> Dict[str, Any]:
    """
    Compare current balances of the 3 core pillars against the user's selected institutional target profile
    (30/40/30 V3.5 Default · Sortino Parity 60D · 25/50/25 Max Profit · 25/35/40 Defensive · Risk Parity 60D).
    Triggers transfer suggestions when any pillar drifts >= max($25, 4% of total portfolio).
    """
    z = "LIVE" if str(zone or "").upper() == "LIVE" else "TEST"
    req_p = str(profile or "").upper().strip()
    prof_id = req_p if req_p in REBALANCE_PROFILES else get_user_rebalance_profile(user_id)
    pdef = REBALANCE_PROFILES[prof_id]
    target_weights, pillar_vols, pillar_dvols, vols_live = _resolve_profile_weights(
        prof_id, vols_override=vols_override, downside_vols_override=downside_vols_override
    )

    all_accts = list_accounts(user_id)
    zone_accts = [a for a in all_accts if (_is_live_zone_account(a) if z == "LIVE" else not _is_live_zone_account(a))]

    primary_by_strat: Dict[str, Dict[str, Any]] = {}
    for meta in _REBALANCE_PILLAR_META:
        cands = [a for a in zone_accts if a.get("strategy") == meta["strategy"]]
        if cands:
            cands.sort(
                key=lambda x: (
                    1 if x.get("last_exchange_sync_at") else 0,
                    float(x.get("exchange_wallet_usd") or x.get("equity_usd") or 0.0),
                ),
                reverse=True,
            )
            primary_by_strat[meta["strategy"]] = cands[0]

    def _obs_balance(a: Optional[Dict[str, Any]]) -> Tuple[float, bool]:
        if not a:
            return 0.0, False
        if a.get("last_exchange_sync_at") and float(a.get("exchange_wallet_usd") or 0.0) > 0:
            return round(float(a["exchange_wallet_usd"]), 2), True
        return round(float(a.get("equity_usd") or a.get("capital_usd") or 0.0), 2), False

    raw_items: List[Dict[str, Any]] = []
    # Deduplicate shared Exness MT5 logins (avoid double-counting when Gold & US share 1 MT5 account!)
    gold_a = primary_by_strat.get("bot_gold_4h1d_keltner")
    us_a = primary_by_strat.get("us_mega15_1d_rsi2")
    shared_exness_login = False
    if gold_a and us_a and gold_a.get("last_exchange_sync_at") and us_a.get("last_exchange_sync_at"):
        gb = str(gold_a.get("mt5_broker_info") or "").strip()
        ub = str(us_a.get("mt5_broker_info") or "").strip()
        if gb and ub and gb == ub and float(gold_a.get("exchange_wallet_usd") or 0.0) > 0:
            shared_exness_login = True

    exness_w_sum = max(1e-6, target_weights["bot_gold_4h1d_keltner"] + target_weights["us_mega15_1d_rsi2"])
    binance_w_sum = target_weights["bot_crypto_1d_supertrend"]

    total_usd = 0.0
    for meta in _REBALANCE_PILLAR_META:
        sid = meta["strategy"]
        w_eff = float(target_weights[sid])
        acct = primary_by_strat.get(sid)
        cur_usd, synced = _obs_balance(acct)
        if shared_exness_login and sid in ("bot_gold_4h1d_keltner", "us_mega15_1d_rsi2"):
            cur_usd = round(cur_usd * (w_eff / exness_w_sum), 2)
        total_usd += max(0.0, cur_usd)
        raw_items.append({**meta, "weight": w_eff, "account": acct, "current_usd": max(0.0, cur_usd), "synced": synced})
    total_usd = round(total_usd, 2)

    drift_threshold_usd = round(max(25.0, total_usd * 0.04), 2)
    pillars: List[Dict[str, Any]] = []
    surpluses: List[Dict[str, Any]] = []
    deficits: List[Dict[str, Any]] = []
    max_abs_drift_usd = 0.0
    exness_current = 0.0
    binance_current = 0.0

    for item in raw_items:
        w = float(item["weight"])
        cur = float(item["current_usd"])
        target = round(total_usd * w, 2)
        diff = round(cur - target, 2)  # >0: over-weight (source), <0: under-weight (dest)
        cur_pct = round((cur / total_usd) * 100.0, 2) if total_usd > 0 else 0.0
        target_pct = round(w * 100.0, 1)
        drift_pct = round(cur_pct - target_pct, 2) if total_usd > 0 else 0.0
        max_abs_drift_usd = max(max_abs_drift_usd, abs(diff))
        if item["exchange"] == "EXNESS_CFD":
            exness_current += cur
        else:
            binance_current += cur

        acct = item["account"]
        pillars.append({
            "strategy": item["strategy"],
            "rank": item["rank"],
            "label": item["label"],
            "exchange": item["exchange"],
            "account_id": acct["id"] if acct else "",
            "account_name": acct["name"] if acct else "",
            "exists": bool(acct),
            "synced_from_exchange": bool(item["synced"]),
            "current_usd": round(cur, 2),
            "target_usd": target,
            "diff_usd": diff,
            "current_pct": cur_pct,
            "target_pct": target_pct,
            "drift_pct": drift_pct,
            "realized_vol_60d_pct": round(pillar_vols.get(item["vol_key"], 0.2) * 100.0, 1),
            "downside_vol_60d_pct": round(pillar_dvols.get(item["vol_key"], 0.12) * 100.0, 1),
        })
        if diff > 0:
            surpluses.append({"meta": item, "rem": diff})
        elif diff < 0:
            deficits.append({"meta": item, "rem": abs(diff)})

    needs_rebalance = bool(total_usd >= 100.0 and max_abs_drift_usd >= drift_threshold_usd)
    transfers: List[Dict[str, Any]] = []
    if needs_rebalance:
        surpluses.sort(key=lambda x: x["rem"], reverse=True)
        deficits.sort(key=lambda x: x["rem"], reverse=True)
        i = 0
        j = 0
        while i < len(surpluses) and j < len(deficits):
            amt = round(min(surpluses[i]["rem"], deficits[j]["rem"]), 2)
            if amt >= 10.0:
                src = surpluses[i]["meta"]
                dst = deficits[j]["meta"]
                internal = src["exchange"] == dst["exchange"]
                transfers.append({
                    "from_strategy": src["strategy"],
                    "from_label": src["label"],
                    "from_exchange": src["exchange"],
                    "to_strategy": dst["strategy"],
                    "to_label": dst["label"],
                    "to_exchange": dst["exchange"],
                    "amount_usd": amt,
                    "internal": internal,
                    "note": "Nội bộ Exness (không mất phí rút)" if internal else "Chuyển liên sàn Exness ↔ Binance",
                })
            surpluses[i]["rem"] = round(surpluses[i]["rem"] - amt, 2)
            deficits[j]["rem"] = round(deficits[j]["rem"] - amt, 2)
            if surpluses[i]["rem"] < 1.0:
                i += 1
            if deficits[j]["rem"] < 1.0:
                j += 1

    exness_current = round(exness_current, 2)
    binance_current = round(binance_current, 2)
    exness_target_pct = round(exness_w_sum * 100.0, 1)
    binance_target_pct = round(binance_w_sum * 100.0, 1)
    exness_target = round(total_usd * exness_w_sum, 2)
    binance_target = round(total_usd * binance_w_sum, 2)
    w_str = f"{target_weights['bot_gold_4h1d_keltner']*100:.0f}/{target_weights['bot_crypto_1d_supertrend']*100:.0f}/{target_weights['us_mega15_1d_rsi2']*100:.0f}"

    if total_usd < 100.0:
        summary = f"Chưa đủ số dư tối thiểu ($100) để lập kế hoạch tái cân bằng {w_str}."
    elif not needs_rebalance:
        summary = (
            f"Danh mục {z} (${total_usd:,.2f}) đang bám chuẩn {w_str} "
            f"(độ lệch lớn nhất ${max_abs_drift_usd:,.2f} < ngưỡng ${drift_threshold_usd:,.2f}) — chưa cần điều chuyển."
        )
    else:
        ex_diff = round(exness_current - exness_target, 2)
        if abs(ex_diff) >= 25.0:
            if ex_diff > 0:
                summary = f"Cần tái cân bằng {z} ({w_str}): Exness dư ${ex_diff:,.2f} so với chuẩn {exness_target_pct:.0f}% → đề xuất chuyển sang Binance (chuẩn {binance_target_pct:.0f}%)."
            else:
                summary = f"Cần tái cân bằng {z} ({w_str}): Binance dư ${abs(ex_diff):,.2f} so với chuẩn {binance_target_pct:.0f}% → đề xuất chuyển sang Exness (chuẩn {exness_target_pct:.0f}%)."
        else:
            summary = f"Tỷ trọng sàn Exness {exness_target_pct:.0f}% / Binance {binance_target_pct:.0f}% đã chuẩn ({w_str}) — chỉ cần điều chỉnh nội bộ giữa Vàng & Cổ phiếu Mỹ trên Exness."

    available_profiles = [
        {
            "id": p["id"],
            "short_label": p["short_label"],
            "label": p["label"],
            "badge": p["badge"],
            "dynamic": bool(p["dynamic"]),
        }
        for p in REBALANCE_PROFILES.values()
    ]

    return {
        "ok": True,
        "zone": z,
        "profile": prof_id,
        "profile_label": pdef["label"],
        "profile_short_label": pdef["short_label"],
        "profile_badge": pdef["badge"],
        "weights_label": w_str,
        "available_profiles": available_profiles,
        "pillar_vols_60d": {k: round(v * 100.0, 1) for k, v in pillar_vols.items()},
        "pillar_downside_vols_60d": {k: round(v * 100.0, 1) for k, v in pillar_dvols.items()},
        "pillar_vols_live": vols_live,
        "target_weights": dict(target_weights),
        "total_usd": total_usd,
        "exness_current_usd": exness_current,
        "exness_target_usd": exness_target,
        "exness_target_pct": exness_target_pct,
        "binance_current_usd": binance_current,
        "binance_target_usd": binance_target,
        "binance_target_pct": binance_target_pct,
        "drift_threshold_usd": drift_threshold_usd,
        "max_abs_drift_usd": round(max_abs_drift_usd, 2),
        "needs_rebalance": needs_rebalance,
        "pillars": pillars,
        "transfers": transfers,
        "summary": summary,
    }


def maybe_send_monthly_rebalance_reminder(
    user_id: str,
    now_dt: Optional[datetime] = None,
) -> List[Dict[str, Any]]:
    """
    Send at most ONE monthly Telegram rebalance reminder per (user_id, zone)
    during UTC calendar days 1–3 when portfolio drift exceeds max($25, 4%).
    """
    dt = now_dt or _utc_now()
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    if dt.day not in (1, 2, 3):
        return []
    ym = dt.strftime("%Y-%m")
    sent_results: List[Dict[str, Any]] = []
    for zone in ("LIVE", "TEST"):
        setting_key = f"rebal_reminded:{user_id}:{zone}"
        if get_runtime_setting(setting_key, "") == ym:
            continue
        plan = compute_rebalance_plan(user_id, zone=zone)
        if not plan["needs_rebalance"]:
            continue
        lines = [
            f"Tổng vốn {zone}: ${plan['total_usd']:,.2f} · Ngưỡng lệch: ${plan['drift_threshold_usd']:,.2f}",
            f"Chế độ đang chọn: {plan['profile_short_label']} ({plan['weights_label']} · Exness {plan['exness_target_pct']:.0f}% / Binance {plan['binance_target_pct']:.0f}%)",
            "",
        ]
        for p in plan["pillars"]:
            lines.append(
                f"• {p['rank']} {p['label']}: ${p['current_usd']:,.2f} ({p['current_pct']:.1f}%) "
                f"→ Chuẩn ${p['target_usd']:,.2f} ({p['target_pct']:.1f}%)"
            )
        if plan["transfers"]:
            lines.append("")
            lines.append("Đề xuất chuyển:")
            for t in plan["transfers"]:
                lines.append(f"→ ${t['amount_usd']:,.2f}: {t['from_label']} ⟶ {t['to_label']} ({t['note']})")
        detail = "\n".join(lines)
        ok, msg = notify_security_event(
            user_id,
            f"⚖️ NHẮC TÁI CÂN BẰNG THÁNG {ym} ({zone})",
            detail,
        )
        if ok:
            set_runtime_setting(setting_key, ym)
            append_audit_log(
                user_id=user_id,
                event_type="MONTHLY_REBALANCE_REMINDER_SENT",
                severity="INFO",
                summary=f"Đã gửi nhắc tái cân bằng tháng {ym} ({zone} · {plan['weights_label']}) qua Telegram.",
                detail={"zone": zone, "month": ym, "profile": plan["profile"], "total_usd": plan["total_usd"], "transfers": plan["transfers"]},
            )
        sent_results.append({"zone": zone, "month": ym, "sent": bool(ok), "message": msg})
    return sent_results


def maybe_send_weekly_report(
    user_id: str,
    now_dt: Optional[datetime] = None,
) -> Dict[str, Any]:
    """
    Send at most ONE weekly performance & slippage Telegram report per user
    every Monday (UTC weekday == 0), idempotently tracked in bot_runtime_settings.
    """
    dt = now_dt or _utc_now()
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    if dt.weekday() != 0:
        return {"sent": False, "reason": "not_monday"}
    iso_y, iso_w, _ = dt.isocalendar()
    week_key = f"{iso_y}-W{iso_w:02d}"
    setting_key = f"weekly_report_iso:{user_id}"
    if get_runtime_setting(setting_key, "") == week_key:
        return {"sent": False, "reason": "already_sent"}

    accts = list_accounts(user_id)
    if not accts:
        return {"sent": False, "reason": "no_accounts"}

    cutoff_7d = (dt - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
    with db_conn() as conn:
        closed_7d = [
            dict(r)
            for r in conn.execute(
                """
                SELECT p.realized_pnl_usd, p.fee_paid_usd, p.funding_paid_usd
                FROM bot_positions p
                JOIN bot_accounts a ON a.id = p.account_id
                WHERE a.user_id = ? AND p.status = 'CLOSED' AND p.closed_at >= ?
                """,
                (user_id, cutoff_7d),
            ).fetchall()
        ]
        open_rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT p.unrealized_pnl_usd
                FROM bot_positions p
                JOIN bot_accounts a ON a.id = p.account_id
                WHERE a.user_id = ? AND p.status = 'OPEN'
                """,
                (user_id,),
            ).fetchall()
        ]

    n_closed = len(closed_7d)
    wins = sum(1 for r in closed_7d if float(r.get("realized_pnl_usd") or 0.0) > 0)
    wr = (wins / n_closed * 100.0) if n_closed else 0.0
    rpnl_7d = sum(float(r.get("realized_pnl_usd") or 0.0) for r in closed_7d)
    fee_7d = sum(float(r.get("fee_paid_usd") or 0.0) for r in closed_7d)
    fund_7d = sum(float(r.get("funding_paid_usd") or 0.0) for r in closed_7d)
    upnl_open = sum(float(r.get("unrealized_pnl_usd") or 0.0) for r in open_rows)
    slip = get_slippage_summary(user_id, days=7)

    lines = [
        f"Tuần: {week_key} (7 ngày gần nhất)",
        f"• Lệnh chốt: {n_closed} lệnh · Win Rate: {wr:.1f}%",
        f"• Lãi/lỗ đã chốt: {rpnl_7d:+,.2f} USD",
        f"• Phí / Funding: -${fee_7d:,.2f} / -${fund_7d:,.2f}",
        f"• Vị thế đang mở: {len(open_rows)} (uPnL {upnl_open:+,.2f} USD)",
    ]
    if slip["samples_count"] > 0:
        lines.append(
            f"• Trượt giá TB: {slip['avg_slippage_bps']:+.1f} bps (max {slip['max_slippage_bps']:+.1f} bps · "
            f"Maker {slip['maker_count']} / Market {slip['market_count']})"
        )
    lines.append("")
    lines.append("Tài sản từng ví:")
    for a in accts:
        eq_v = float(a.get("live_equity_usd") if a.get("live_equity_usd") is not None else a.get("equity_usd") or 0.0)
        pk_v = max(eq_v, float(a.get("peak_equity_usd") or eq_v))
        dd_v = ((eq_v - pk_v) / pk_v * 100.0) if pk_v > 0 else 0.0
        lines.append(f"• {a['name']} [{a['mode']}]: ${eq_v:,.2f} (DD {dd_v:.1f}%)")

    ok, msg = notify_security_event(user_id, f"📊 BÁO CÁO TUẦN BOT ({week_key})", "\n".join(lines))
    if ok:
        set_runtime_setting(setting_key, week_key)
        append_audit_log(
            user_id=user_id,
            event_type="WEEKLY_REPORT_SENT",
            severity="INFO",
            summary=f"Đã gửi báo cáo tuần {week_key} qua Telegram ({n_closed} lệnh chốt, PnL {rpnl_7d:+,.2f} USD).",
        )
    return {"sent": bool(ok), "week": week_key, "closed_7d": n_closed, "realized_pnl_7d": round(rpnl_7d, 2), "message": msg}


def _fmt_vn_time(dt_or_iso: Any) -> str:
    """Formats a UTC datetime or ISO-8601 string into human-readable Vietnam time (GMT+7)."""
    try:
        if isinstance(dt_or_iso, datetime):
            dt = dt_or_iso if dt_or_iso.tzinfo is not None else dt_or_iso.replace(tzinfo=timezone.utc)
        else:
            raw = str(dt_or_iso or "").strip()
            if not raw:
                return ""
            dt = datetime.strptime(raw, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        vn_dt = dt.astimezone(timezone(timedelta(hours=7)))
        return vn_dt.strftime("%H:%M:%S %d/%m/%Y (GMT+7)")
    except Exception:
        return str(dt_or_iso or "")


def check_and_alert_cron_gap(
    prev_last_run_at: str,
    now_dt: Optional[datetime] = None,
    threshold_sec: Optional[int] = None,
) -> Dict[str, Any]:
    """Alerts users via Telegram if the auto-scan cron experienced a gap > `threshold_sec` (90m on Vercel 30m cron, 30m locally)."""
    if threshold_sec is None:
        threshold_sec = 5400 if os.environ.get("VERCEL") == "1" else 1800
    raw_prev = str(prev_last_run_at or "").strip()
    if not raw_prev:
        return {"alerted": False, "gap_sec": 0}
    dt = now_dt or _utc_now()
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    try:
        prev_dt = datetime.strptime(raw_prev, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except Exception:
        return {"alerted": False, "gap_sec": 0}
    gap_sec = int((dt - prev_dt).total_seconds())
    if gap_sec <= int(threshold_sec):
        return {"alerted": False, "gap_sec": gap_sec}
    gap_min = max(1, gap_sec // 60)
    prev_vn = _fmt_vn_time(prev_dt)
    with db_conn() as conn:
        uids = [str(r["id"]) for r in conn.execute("SELECT id FROM bot_users").fetchall()]
    for uid in uids:
        _notify_security_throttled(
            uid,
            "cron_gap_recovered",
            f"⏱️ NHỊP QUÉT VỪA GIÁN ĐOẠN {gap_min} PHÚT",
            f"Lần quét trước đó: {prev_vn}\nBot đã tự động chạy lại và đồng bộ với sàn. Nếu lặp lại thường xuyên, hãy kiểm tra GitHub Actions / Vercel!",
            7200.0,
        )
    append_audit_log(
        user_id="",
        event_type="CRON_GAP_RECOVERED",
        severity="WARN",
        summary=f"Nhịp quét tự động bị gián đoạn {gap_min} phút (từ {prev_vn}) — đã tự chạy lại.",
    )
    return {"alerted": True, "gap_sec": gap_sec, "gap_min": gap_min}


def record_user_equity_snapshots(
    user_id: Optional[str] = None,
    now_dt: Optional[datetime] = None,
) -> int:
    """Safely records today's compact daily equity snapshot for each account (1 row/account/day)."""
    dt = now_dt or _utc_now()
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    day_str = dt.strftime("%Y-%m-%d")
    if user_id:
        uids = [str(user_id)]
    else:
        with db_conn() as conn:
            uids = [str(r["id"]) for r in conn.execute("SELECT id FROM bot_users").fetchall()]
    saved = 0
    for uid in uids:
        accts = list_accounts(uid)
        if not accts:
            continue
        with db_conn() as conn:
            open_rows = conn.execute(
                """
                SELECT p.account_id, COUNT(*) AS cnt
                FROM bot_positions p
                JOIN bot_accounts a ON a.id = p.account_id
                WHERE a.user_id = ? AND p.status = 'OPEN'
                GROUP BY p.account_id
                """,
                (uid,),
            ).fetchall()
        open_map = {str(r["account_id"]): int(r["cnt"] or 0) for r in open_rows}
        for a in accts:
            eq_v = float(a.get("live_equity_usd") if a.get("live_equity_usd") is not None else a.get("equity_usd") or 0.0)
            pk_v = max(eq_v, float(a.get("peak_equity_usd") or eq_v))
            record_equity_snapshot(
                account_id=str(a["id"]),
                equity_usd=eq_v,
                peak_equity_usd=pk_v,
                open_positions_count=open_map.get(str(a["id"]), 0),
                snap_date=day_str,
            )
            saved += 1
    return saved


def build_equity_curve(
    user_id: str,
    days: int = 90,
    zone: str = "ALL",
    account_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Returns zone-isolated daily equity & drawdown curve for charting."""
    z = str(zone or "ALL").upper()
    if z not in ("LIVE", "TEST", "ALL"):
        z = "ALL"
    accts = list_accounts(user_id)
    if account_id:
        selected = [a for a in accts if str(a["id"]) == str(account_id)]
    elif z == "LIVE":
        selected = [a for a in accts if _is_live_zone_account(a)]
    elif z == "TEST":
        selected = [a for a in accts if not _is_live_zone_account(a)]
    else:
        selected = accts

    aids = [str(a["id"]) for a in selected]
    clean_days = max(7, min(int(days or 90), 365))
    points = list_equity_snapshots(user_id, days=clean_days, account_ids=aids)
    cf_by_date: Dict[str, float] = {}
    if aids and points:
        ph = ",".join("?" for _ in aids)
        ev_ph = ",".join("?" for _ in _CASHFLOW_AUDIT_EVENTS)
        cutoff_iso = (_utc_now() - timedelta(days=clean_days + 2)).strftime("%Y-%m-%dT%H:%M:%SZ")
        with db_conn() as conn:
            cf_rows = conn.execute(
                f"""
                SELECT event_type, summary, detail_json, created_at
                FROM bot_audit_logs
                WHERE user_id = ? AND account_id IN ({ph})
                  AND event_type IN ({ev_ph}) AND created_at >= ?
                ORDER BY created_at ASC
                """,
                (user_id, *aids, *_CASHFLOW_AUDIT_EVENTS, cutoff_iso),
            ).fetchall()
            for r in cf_rows:
                delta = _extract_cashflow_delta(r["event_type"], r["summary"], r["detail_json"])
                if abs(delta) >= 0.01:
                    d_key = str(r["created_at"] or "")[:10]
                    if len(d_key) == 10:
                        cf_by_date[d_key] = cf_by_date.get(d_key, 0.0) + delta
    twr_points, twr_pct, twr_max_dd_pct, net_cashflow_usd = _compute_twr_series(points, cf_by_date)
    latest_eq = float(twr_points[-1]["equity_usd"]) if twr_points else round(
        sum(float(a.get("live_equity_usd") if a.get("live_equity_usd") is not None else a.get("equity_usd") or 0.0) for a in selected),
        2,
    )
    first_eq = float(twr_points[0]["equity_usd"]) if twr_points else latest_eq
    change_usd = round(latest_eq - first_eq - net_cashflow_usd, 2)
    change_pct = twr_pct if abs(net_cashflow_usd) >= 0.01 else (
        round(((latest_eq - first_eq) / first_eq) * 100.0, 2) if first_eq > 0 else 0.0
    )
    max_dd = twr_max_dd_pct if abs(net_cashflow_usd) >= 0.01 else round(
        min((float(p.get("dd_pct") or 0.0) for p in twr_points), default=0.0), 2
    )
    return {
        "zone": z,
        "days": clean_days,
        "accounts_count": len(selected),
        "points": twr_points,
        "latest_equity_usd": latest_eq,
        "first_equity_usd": first_eq,
        "change_usd": change_usd,
        "change_pct": change_pct,
        "twr_pct": twr_pct,
        "net_cashflow_usd": net_cashflow_usd,
        "max_dd_pct": max_dd,
    }


def maybe_send_daily_digest(
    user_id: str,
    now_dt: Optional[datetime] = None,
) -> Dict[str, Any]:
    """
    Sends at most ONE compact daily Telegram digest per user around 07:00 GMT+7 (>= 00:00 UTC),
    idempotently tracked in bot_runtime_settings.
    """
    dt = now_dt or _utc_now()
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    today_utc = dt.strftime("%Y-%m-%d")
    vn_now_dt = dt.astimezone(timezone(timedelta(hours=7)))
    vn_date_label = vn_now_dt.strftime("%d/%m/%Y")
    vn_header_label = vn_now_dt.strftime("%d/%m/%Y · %H:%M GMT+7")
    setting_key = f"daily_digest_date:{user_id}"
    if get_runtime_setting(setting_key, "") == today_utc:
        return {"sent": False, "reason": "already_sent"}

    accts = list_accounts(user_id)
    if not accts:
        return {"sent": False, "reason": "no_accounts"}

    live_accts = [a for a in accts if _is_live_zone_account(a)]
    test_accts = [a for a in accts if not _is_live_zone_account(a)]
    live_eq = sum(float(a.get("live_equity_usd") if a.get("live_equity_usd") is not None else a.get("equity_usd") or 0.0) for a in live_accts)
    test_eq = sum(float(a.get("live_equity_usd") if a.get("live_equity_usd") is not None else a.get("equity_usd") or 0.0) for a in test_accts)

    with db_conn() as conn:
        open_rows = conn.execute(
            """
            SELECT p.symbol, p.side, p.unrealized_pnl_usd, p.hard_stop_price, p.stop_loss_price
            FROM bot_positions p
            JOIN bot_accounts a ON a.id = p.account_id
            WHERE a.user_id = ? AND p.status = 'OPEN'
            """,
            (user_id,),
        ).fetchall()

    upnl = sum(float(r["unrealized_pnl_usd"] or 0.0) for r in open_rows)
    no_sl_cnt = sum(1 for r in open_rows if float(r["hard_stop_price"] or r["stop_loss_price"] or 0.0) <= 0)

    lines: List[str] = []
    if live_accts:
        delta_txt = ""
        pts = list_equity_snapshots(user_id, days=7, account_ids=[str(a["id"]) for a in live_accts])
        if len(pts) >= 2:
            prev_eq = float(pts[-2]["equity_usd"] or 0.0)
            if prev_eq > 0:
                d_usd = live_eq - prev_eq
                delta_txt = f" ({d_usd:+,.2f} USD / {d_usd / prev_eq * 100.0:+.2f}%)"
        lines.append(f"💰 LIVE Equity: ${live_eq:,.2f}{delta_txt}")
    if test_accts:
        lines.append(f"🧪 TEST Equity: ${test_eq:,.2f} ({len(test_accts)} ví)")
    lines.append(f"📌 Vị thế đang mở: {len(open_rows)} (uPnL {upnl:+,.2f} USD)")
    if no_sl_cnt > 0:
        lines.append(f"⚠️ CẢNH BÁO: Có {no_sl_cnt} lệnh mở chưa có giá SL bảo vệ!")
    else:
        lines.append("🛡 SL bảo vệ: Đầy đủ 100%")

    last_run_at = get_runtime_setting("auto_scan_last_run_at", "")
    cron_display_dt = dt
    if last_run_at:
        try:
            prev_cron_dt = datetime.strptime(str(last_run_at).strip(), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            if prev_cron_dt > cron_display_dt:
                cron_display_dt = prev_cron_dt
        except Exception:
            pass
    lines.append(f"⏱ Cron gần nhất: {_fmt_vn_time(cron_display_dt)}")

    ok, msg = notify_daily_digest(user_id, vn_header_label, lines)
    if ok:
        set_runtime_setting(setting_key, today_utc)
        append_audit_log(
            user_id=user_id,
            event_type="DAILY_DIGEST_SENT",
            severity="INFO",
            summary=f"Đã gửi báo cáo ngày {vn_date_label} qua Telegram (LIVE ${live_eq:,.2f}, mở {len(open_rows)} lệnh).",
        )
    return {"sent": bool(ok), "date": today_utc, "message": msg}


def check_and_alert_cron_stale(
    threshold_sec: int = 7200,
    now_dt: Optional[datetime] = None,
) -> Dict[str, Any]:
    """
    Active dead-man's switch: alerts via Telegram if Auto 24/7 is ENABLED
    but no cron scan has completed within `threshold_sec` (default 90 min).
    Called from /health, /scheduler, and /overview (6h Telegram cooldown).
    """
    from bot_storage import get_auto_scan_config

    cfg = get_auto_scan_config()
    if not cfg.get("enabled", True):
        return {"stale": False, "alerted": False, "reason": "paused_by_user"}
    raw_last = str(cfg.get("last_run_at") or "").strip()
    if not raw_last:
        return {"stale": False, "alerted": False, "reason": "never_ran"}
    dt = now_dt or _utc_now()
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    try:
        last_dt = datetime.strptime(raw_last, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except Exception:
        return {"stale": False, "alerted": False, "reason": "invalid_ts"}
    age_sec = max(0, int((dt - last_dt).total_seconds()))
    if age_sec <= int(threshold_sec):
        return {"stale": False, "alerted": False, "age_sec": age_sec}

    age_min = max(1, age_sec // 60)
    last_vn = _fmt_vn_time(last_dt)
    with db_conn() as conn:
        uids = [str(r["id"]) for r in conn.execute("SELECT id FROM bot_users").fetchall()]
    alerted_any = False
    for uid in uids:
        sent = _notify_security_throttled(
            uid,
            "cron_stale_deadman",
            f"🚨 CRON 24/7 ĐÃ NGỪNG {age_min} PHÚT",
            (
                f"Lần quét gần nhất: {last_vn} (cách đây {age_min} phút).\n"
                "Hãy kiểm tra GitHub Actions (coi chừng tự tạm dừng sau 60 ngày không có commit) hoặc lịch cron-job.org / Vercel!"
            ),
            21600.0,
        )
        if sent:
            alerted_any = True
    if alerted_any:
        append_audit_log(
            user_id="",
            event_type="CRON_STALE_ALERT",
            severity="CRITICAL",
            summary=f"Cảnh báo dead-man's switch: Cron 24/7 đã ngừng {age_min} phút (từ {last_vn}).",
        )
    return {"stale": True, "alerted": alerted_any, "age_sec": age_sec, "age_min": age_min}


# ---------------------------------------------------------------------------
# V3.5 PRODUCTION OPS: MT5 EA WATCHDOG, EXNESS VPS GUARD, DRIFT REBALANCE,
# CASHFLOW-ADJUSTED LIVE TWR ANALYTICS & 2-WAY INTERACTIVE TELEGRAM COMMANDS
# ---------------------------------------------------------------------------

_CASHFLOW_AUDIT_EVENTS = (
    "EXCHANGE_DEPOSIT_DETECTED",
    "EXCHANGE_WITHDRAWAL_DETECTED",
    "MT5_DEPOSIT_DETECTED",
    "MT5_WITHDRAWAL_DETECTED",
    "BALANCE_DEPOSIT",
    "BALANCE_WITHDRAWAL",
    "BALANCE_SET_BALANCE",
)


def _extract_cashflow_delta(event_type: str, summary: str, detail_json: str) -> float:
    """Extracts signed external cashflow delta (+deposit / -withdrawal) from audit detail or summary."""
    try:
        d = json.loads(detail_json or "{}")
        if isinstance(d, dict) and d.get("delta_usd") is not None:
            return float(d["delta_usd"])
    except Exception:
        pass
    m = re.search(r"([+-])\$([0-9,]+(?:\.[0-9]+)?)", str(summary or ""))
    if m:
        val = float(m.group(2).replace(",", ""))
        return val if m.group(1) == "+" else -val
    if "WITHDRAW" in str(event_type or "").upper():
        m2 = re.search(r"\$([0-9,]+(?:\.[0-9]+)?)", str(summary or ""))
        if m2:
            return -float(m2.group(1).replace(",", ""))
    if "DEPOSIT" in str(event_type or "").upper():
        m2 = re.search(r"\$([0-9,]+(?:\.[0-9]+)?)", str(summary or ""))
        if m2:
            return float(m2.group(1).replace(",", ""))
    return 0.0


def _compute_twr_series(
    points: List[Dict[str, Any]],
    cashflows_by_date: Dict[str, float],
) -> Tuple[List[Dict[str, Any]], float, float, float]:
    """
    Computes institutional Cashflow-Adjusted Time-Weighted Return (TWR) across daily snapshots.
    Strips external deposits/withdrawals so depositing +$500 NEVER inflates return or fakes drawdown!
    Returns (enriched_points, twr_pct, max_twr_dd_pct, net_cashflow_usd).
    """
    if not points:
        return [], 0.0, 0.0, 0.0
    out: List[Dict[str, Any]] = []
    cum_factor = 1.0
    peak_factor = 1.0
    max_twr_dd = 0.0
    net_cf = 0.0
    prev_eq: Optional[float] = None
    for idx, p in enumerate(points):
        d_str = str(p.get("date") or "")
        eq_v = float(p.get("equity_usd") or 0.0)
        cf_v = float(cashflows_by_date.get(d_str, 0.0)) if idx > 0 else 0.0
        net_cf += cf_v
        if prev_eq is not None and prev_eq > 1.0:
            # Modified Dietz / start-of-day cashflow adjustment: (E_t - CF_t) / E_{t-1}
            adj_end = eq_v - cf_v
            if adj_end > 0.0:
                daily_r = (adj_end - prev_eq) / prev_eq
                daily_r = max(-0.95, min(5.0, daily_r))
                cum_factor *= (1.0 + daily_r)
        if cum_factor > peak_factor:
            peak_factor = cum_factor
        twr_dd = ((cum_factor - peak_factor) / peak_factor) * 100.0 if peak_factor > 0 else 0.0
        if twr_dd < max_twr_dd:
            max_twr_dd = twr_dd
        row = dict(p)
        row["cashflow_usd"] = round(cf_v, 2)
        row["twr_pct"] = round((cum_factor - 1.0) * 100.0, 2)
        row["twr_dd_pct"] = round(twr_dd, 2)
        out.append(row)
        prev_eq = eq_v
    return out, round((cum_factor - 1.0) * 100.0, 2), round(max_twr_dd, 2), round(net_cf, 2)


def check_mt5_ea_watchdog(
    user_id: str,
    offline_threshold_sec: int = 900,
    re_alert_cooldown_sec: float = 14400.0,
    now_dt: Optional[datetime] = None,
) -> Dict[str, Any]:
    """
    Active Dead-Man Switch for Exness MT5 EA / VPS connectivity:
    - Alerts Telegram immediately if any active MT5-configured LIVE/TESTNET account stops heartbeating >= 15 min
    - Automatically sends a recovery notification the moment EA reconnects!
    """
    dt = now_dt or _utc_now()
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    accts = list_accounts(user_id)
    mt5_accts = [
        a for a in accts
        if (a.get("mt5_bridge") or {}).get("configured")
        and str(a.get("mode") or "").upper() in ("LIVE", "TESTNET")
        and not bool(a.get("is_paused"))
        and not bool(a.get("is_locked"))
    ]
    online_cnt = 0
    offline_items: List[Dict[str, Any]] = []
    alerted: List[str] = []
    recovered: List[str] = []

    for a in mt5_accts:
        aid = str(a["id"])
        mb = a.get("mt5_bridge") or {}
        raw_conn = str(mb.get("connected_at") or "").strip()
        if not raw_conn:
            continue
        try:
            conn_dt = datetime.fromisoformat(raw_conn.replace("Z", "+00:00"))
            if conn_dt.tzinfo is None:
                conn_dt = conn_dt.replace(tzinfo=timezone.utc)
        except Exception:
            continue
        age_sec = max(0, int((dt - conn_dt).total_seconds()))
        state_key = f"mt5_ea_offline_since:{aid}"
        prev_outage_ts = get_runtime_setting(state_key, "")

        if age_sec <= 420:
            online_cnt += 1
            if prev_outage_ts:
                set_runtime_setting(state_key, "")
                outage_min = max(1, int((dt - datetime.fromisoformat(prev_outage_ts.replace("Z", "+00:00"))).total_seconds() // 60)) if "T" in prev_outage_ts else 0
                dur_txt = f" (gián đoạn ~{outage_min} phút)" if outage_min > 0 else ""
                msg = f"MT5 EA của ví '{a['name']}' đã kết nối lại và đang đồng bộ bình thường{dur_txt}."
                notify_security_event(user_id, f"✅ VPS EXNESS / MT5 EA ONLINE LẠI · {a['name']}", msg)
                append_audit_log(user_id=user_id, account_id=aid, event_type="MT5_EA_RECOVERED", severity="INFO", summary=msg)
                recovered.append(aid)
        elif age_sec >= int(offline_threshold_sec):
            age_min = max(1, age_sec // 60)
            open_cnt = int(a.get("open_positions_count") or 0)
            offline_items.append({
                "account_id": aid,
                "name": a["name"],
                "mode": a["mode"],
                "offline_min": age_min,
                "open_positions": open_cnt,
                "last_seen_vn": _fmt_vn_time(conn_dt),
            })
            if not prev_outage_ts:
                set_runtime_setting(state_key, conn_dt.strftime("%Y-%m-%dT%H:%M:%SZ"))
            sent = _notify_security_throttled(
                user_id,
                f"mt5_ea_offline:{aid}",
                f"🚨 VPS EXNESS / MT5 EA MẤT KẾT NỐI ({age_min} PHÚT) · {a['name']}",
                (
                    f"Lần nhận nhịp cuối: {_fmt_vn_time(conn_dt)} (cách đây {age_min} phút).\n"
                    f"Số vị thế đang mở: {open_cnt} lệnh.\n"
                    "Hãy kiểm tra ngay VPS Exness (Windows Update tự khởi động lại, mất mạng hoặc nút Algo Trading bị tắt)!"
                ),
                float(re_alert_cooldown_sec),
            )
            if sent:
                alerted.append(aid)
                append_audit_log(
                    user_id=user_id,
                    account_id=aid,
                    event_type="MT5_EA_OFFLINE_ALERT",
                    severity="CRITICAL",
                    summary=f"Cảnh báo MT5 EA mất kết nối {age_min} phút trên ví '{a['name']}' ({open_cnt} vị thế mở).",
                )
        else:
            # Between 3m and 15m: soft-stale, count as pending/not yet dead
            pass

    return {
        "mt5_total": len(mt5_accts),
        "mt5_online": online_cnt,
        "offline_accounts": offline_items,
        "alerted_ids": alerted,
        "recovered_ids": recovered,
    }


def check_exness_vps_inactivity(
    user_id: str,
    warn_days: int = 20,
    urgent_days: int = 25,
    now_dt: Optional[datetime] = None,
) -> Dict[str, Any]:
    """
    Monitors trading activity across ALL LIVE Exness MT5 accounts of the user so Exness's
    30-day VPS inactivity rule NEVER catches the user off guard!
    Sends 1 warning at >= 20 days and 1 urgent alert at >= 25 days (auto-resets on any new fill).
    """
    dt = now_dt or _utc_now()
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    accts = list_accounts(user_id)
    ex_live = [
        a for a in accts
        if (a.get("mt5_bridge") or {}).get("configured")
        and str(a.get("mode") or "").upper() == "LIVE"
    ]
    if not ex_live:
        return {"monitored": False, "days_since_last_trade": None, "status": "no_exness_live"}

    aids = [str(a["id"]) for a in ex_live]
    placeholders = ",".join("?" for _ in aids)
    with db_conn() as conn:
        row_ord = conn.execute(
            f"SELECT MAX(created_at) AS ts FROM bot_orders WHERE account_id IN ({placeholders})",
            tuple(aids),
        ).fetchone()
        row_pos = conn.execute(
            f"SELECT MAX(CASE WHEN closed_at != '' THEN closed_at ELSE opened_at END) AS ts FROM bot_positions WHERE account_id IN ({placeholders})",
            tuple(aids),
        ).fetchone()

    candidates: List[str] = []
    if row_ord and row_ord["ts"]:
        candidates.append(str(row_ord["ts"]))
    if row_pos and row_pos["ts"]:
        candidates.append(str(row_pos["ts"]))
    if not candidates:
        for a in ex_live:
            if a.get("created_at"):
                candidates.append(str(a["created_at"]))

    last_ts = max(candidates) if candidates else ""
    if not last_ts:
        return {"monitored": True, "days_since_last_trade": 0, "status": "ok"}

    try:
        last_dt = datetime.fromisoformat(last_ts.replace("Z", "+00:00"))
        if last_dt.tzinfo is None:
            last_dt = last_dt.replace(tzinfo=timezone.utc)
    except Exception:
        return {"monitored": True, "days_since_last_trade": 0, "status": "ok"}

    days_idle = max(0, int((dt - last_dt).total_seconds() // 86400))
    milestone = 0
    if days_idle >= int(urgent_days):
        milestone = int(urgent_days)
    elif days_idle >= int(warn_days):
        milestone = int(warn_days)

    state_key = f"exness_vps_idle_warn:{user_id}"
    last_warn_token = get_runtime_setting(state_key, "")
    alerted = False
    if milestone > 0:
        cur_token = f"{last_ts[:10]}:{milestone}"
        if last_warn_token != cur_token:
            rem_days = max(0, 30 - days_idle)
            sev_icon = "🚨 KHẨN CẤP" if milestone >= int(urgent_days) else "⏰ LƯU Ý"
            total_ex_bal = sum(float(a.get("live_equity_usd") or a.get("equity_usd") or 0.0) for a in ex_live)
            msg = (
                f"Các tài khoản LIVE Exness của bạn đã {days_idle} ngày chưa phát sinh lệnh khớp mới "
                f"(lần cuối: {_fmt_vn_time(last_dt)}).\n"
                f"Còn khoảng ~{rem_days} ngày trước mốc 30 ngày không hoạt động của VPS miễn phí Exness.\n"
                f"Tổng số dư Exness hiện tại: ${total_ex_bal:,.2f}."
            )
            ok, _ = notify_security_event(
                user_id,
                f"{sev_icon} DUY TRÌ VPS EXNESS ({days_idle}/30 NGÀY)",
                msg,
            )
            if ok:
                set_runtime_setting(state_key, cur_token)
                append_audit_log(
                    user_id=user_id,
                    event_type="EXNESS_VPS_INACTIVITY_ALERT",
                    severity="WARN" if milestone < int(urgent_days) else "CRITICAL",
                    summary=f"Cảnh báo trống lệnh Exness {days_idle}/30 ngày (lần cuối {last_ts[:10]}).",
                )
                alerted = True
    elif last_warn_token:
        set_runtime_setting(state_key, "")

    status = "urgent" if days_idle >= int(urgent_days) else ("warn" if days_idle >= int(warn_days) else "ok")
    return {
        "monitored": True,
        "exness_live_accounts": len(ex_live),
        "days_since_last_trade": days_idle,
        "last_trade_at": last_ts,
        "last_trade_vn": _fmt_vn_time(last_dt),
        "days_remaining_30d": max(0, 30 - days_idle),
        "status": status,
        "alerted": alerted,
    }


def maybe_send_drift_rebalance_alert(
    user_id: str,
    drift_pct_threshold: float = 12.0,
    now_dt: Optional[datetime] = None,
) -> Dict[str, Any]:
    """
    Intra-month rebalance heads-up: if any LIVE pillar drifts >= 12% away from its target weight
    (e.g. Crypto surges mid-month), sends at most 1 Telegram alert per 7 days with exact transfer plan.
    """
    plan = compute_rebalance_plan(user_id, zone="LIVE")
    if float(plan.get("total_usd") or 0.0) < 200.0 or not plan.get("needs_rebalance"):
        return {"alerted": False, "max_drift_pct": 0.0}
    max_drift_pct = max(
        (abs(float(p.get("current_pct") or 0.0) - float(p.get("target_pct") or 0.0)) for p in (plan.get("pillars") or [])),
        default=0.0,
    )
    if max_drift_pct < float(drift_pct_threshold):
        return {"alerted": False, "max_drift_pct": round(max_drift_pct, 1)}

    lines = [
        f"Một trụ LIVE đang lệch {max_drift_pct:.1f}% so với mục tiêu {plan['weights_label']} (vượt ngưỡng ±{drift_pct_threshold:g}%).",
        f"Tổng vốn LIVE: ${plan['total_usd']:,.2f}",
        "",
    ]
    for p in plan["pillars"]:
        lines.append(f"• {p['rank']} {p['label']}: ${p['current_usd']:,.2f} ({p['current_pct']:.1f}% vs chuẩn {p['target_pct']:.1f}%)")
    if plan.get("transfers"):
        lines.append("")
        lines.append("Gợi ý cân bằng để khóa lãi & giữ DD ≤ 13%:")
        for t in plan["transfers"]:
            lines.append(f"→ ${t['amount_usd']:,.2f}: {t['from_label']} ⟶ {t['to_label']}")
    sent = _notify_security_throttled(
        user_id,
        "live_rebal_drift_alert",
        f"⚖️ LỆCH TỶ TRỌNG LIVE ({max_drift_pct:.1f}%) — GỢI Ý REBALANCE",
        "\n".join(lines),
        7 * 86400.0,
    )
    return {"alerted": bool(sent), "max_drift_pct": round(max_drift_pct, 1)}


def build_live_analytics(
    user_id: str,
    days: int = 90,
    zone: str = "ALL",
    now_dt: Optional[datetime] = None,
) -> Dict[str, Any]:
    """
    Comprehensive Live vs Backtest Performance Analytics & Cashflow-Adjusted Time-Weighted Return (TWR):
    - Immune to Deposits & Withdrawals (strips external cashflows from equity return)
    - Realized Win Rate, Profit Factor, Expectancy, Avg Win/Loss, LONG vs SHORT breakdown
    - Monthly PnL table, Per-Account breakdown, Execution Slippage & Exness VPS Health status
    """
    dt = now_dt or _utc_now()
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    z = str(zone or "ALL").upper()
    if z not in ("LIVE", "TEST", "ALL"):
        z = "ALL"
    clean_days = max(7, min(int(days or 90), 365))

    accts = list_accounts(user_id)
    if z == "LIVE":
        selected = [a for a in accts if _is_live_zone_account(a)]
    elif z == "TEST":
        selected = [a for a in accts if not _is_live_zone_account(a)]
    else:
        selected = accts

    aids = [str(a["id"]) for a in selected]
    acct_map = {str(a["id"]): a for a in selected}
    points = list_equity_snapshots(user_id, days=clean_days, account_ids=aids)

    # Fetch external cashflows from bot_audit_logs for selected accounts
    cf_by_date: Dict[str, float] = {}
    closed_positions: List[Dict[str, Any]] = []
    open_positions: List[Dict[str, Any]] = []
    if aids:
        ph = ",".join("?" for _ in aids)
        ev_ph = ",".join("?" for _ in _CASHFLOW_AUDIT_EVENTS)
        cutoff_iso = (dt - timedelta(days=clean_days + 2)).strftime("%Y-%m-%dT%H:%M:%SZ")
        with db_conn() as conn:
            cf_rows = conn.execute(
                f"""
                SELECT event_type, summary, detail_json, created_at
                FROM bot_audit_logs
                WHERE user_id = ? AND account_id IN ({ph})
                  AND event_type IN ({ev_ph}) AND created_at >= ?
                ORDER BY created_at ASC
                """,
                (user_id, *aids, *_CASHFLOW_AUDIT_EVENTS, cutoff_iso),
            ).fetchall()
            for r in cf_rows:
                delta = _extract_cashflow_delta(r["event_type"], r["summary"], r["detail_json"])
                if abs(delta) >= 0.01:
                    d_key = str(r["created_at"] or "")[:10]
                    if len(d_key) == 10:
                        cf_by_date[d_key] = cf_by_date.get(d_key, 0.0) + delta

            closed_positions = [
                dict(r)
                for r in conn.execute(
                    f"""
                    SELECT p.*
                    FROM bot_positions p
                    WHERE p.account_id IN ({ph}) AND p.status = 'CLOSED'
                      AND COALESCE(NULLIF(p.closed_at, ''), p.opened_at) >= ?
                      AND COALESCE(p.exit_reason, '') NOT IN ('MT5_OPEN_REJECTED', 'MT5_OPEN_EXPIRED_TTL', 'MT5_OPEN_UNACKED_EXPIRED')
                    ORDER BY p.closed_at DESC
                    """,
                    (*aids, cutoff_iso),
                ).fetchall()
            ]
            open_positions = [
                dict(r)
                for r in conn.execute(
                    f"""
                    SELECT p.*
                    FROM bot_positions p
                    WHERE p.account_id IN ({ph}) AND p.status = 'OPEN'
                    ORDER BY p.opened_at DESC
                    """,
                    tuple(aids),
                ).fetchall()
            ]

    twr_points, twr_pct, twr_max_dd_pct, net_cashflow_usd = _compute_twr_series(points, cf_by_date)

    def _agg_trades(rows_in: List[Dict[str, Any]]) -> Dict[str, Any]:
        n = len(rows_in)
        wins = [r for r in rows_in if float(r.get("realized_pnl_usd") or 0.0) > 0]
        losses = [r for r in rows_in if float(r.get("realized_pnl_usd") or 0.0) < 0]
        gp = sum(float(r.get("realized_pnl_usd") or 0.0) for r in wins)
        gl = abs(sum(float(r.get("realized_pnl_usd") or 0.0) for r in losses))
        net = sum(float(r.get("realized_pnl_usd") or 0.0) for r in rows_in)
        fees = sum(float(r.get("fee_paid_usd") or 0.0) for r in rows_in)
        funding = sum(float(r.get("funding_paid_usd") or 0.0) for r in rows_in)
        wr = (len(wins) / n * 100.0) if n else 0.0
        pf = (gp / gl) if gl > 1e-9 else (99.0 if gp > 0 else 0.0)
        return {
            "trades": n,
            "wins": len(wins),
            "losses": len(losses),
            "wr_pct": round(wr, 1),
            "pf": round(min(pf, 99.0), 2),
            "net_pnl_usd": round(net, 2),
            "gross_profit_usd": round(gp, 2),
            "gross_loss_usd": round(-gl, 2),
            "avg_win_usd": round(gp / len(wins), 2) if wins else 0.0,
            "avg_loss_usd": round(-gl / len(losses), 2) if losses else 0.0,
            "expectancy_usd": round(net / n, 2) if n else 0.0,
            "fees_usd": round(fees, 2),
            "funding_usd": round(funding, 2),
            "best_trade_usd": round(max((float(r.get("realized_pnl_usd") or 0.0) for r in rows_in), default=0.0), 2),
            "worst_trade_usd": round(min((float(r.get("realized_pnl_usd") or 0.0) for r in rows_in), default=0.0), 2),
        }

    overall = _agg_trades(closed_positions)
    long_stats = _agg_trades([r for r in closed_positions if str(r.get("side") or "").upper() == "LONG"])
    short_stats = _agg_trades([r for r in closed_positions if str(r.get("side") or "").upper() == "SHORT"])
    upnl_total = round(sum(float(r.get("unrealized_pnl_usd") or 0.0) for r in open_positions), 2)
    live_equity_total = round(
        sum(float(a.get("live_equity_usd") if a.get("live_equity_usd") is not None else a.get("equity_usd") or 0.0) for a in selected),
        2,
    )

    # Monthly PnL table
    by_month: Dict[str, List[Dict[str, Any]]] = {}
    for r in closed_positions:
        ym = str(r.get("closed_at") or r.get("opened_at") or "")[:7]
        if len(ym) == 7:
            by_month.setdefault(ym, []).append(r)
    monthly = []
    for ym in sorted(by_month.keys(), reverse=True)[:12]:
        ms = _agg_trades(by_month[ym])
        monthly.append({"month": ym, **ms})

    # Per-account summary
    by_acct: Dict[str, List[Dict[str, Any]]] = {}
    for r in closed_positions:
        by_acct.setdefault(str(r.get("account_id") or ""), []).append(r)
    per_account = []
    for a in selected:
        aid = str(a["id"])
        st = _agg_trades(by_acct.get(aid, []))
        per_account.append({
            "account_id": aid,
            "name": a["name"],
            "strategy": a["strategy"],
            "mode": a["mode"],
            "exchange": a["exchange"],
            "live_equity_usd": float(a.get("live_equity_usd") or a.get("equity_usd") or 0.0),
            "current_dd_pct": float(a.get("current_dd_pct") or 0.0),
            "open_positions": int(a.get("open_positions_count") or 0),
            **st,
        })

    slippage = get_slippage_summary(user_id, days=clean_days)
    # Read-only Exness VPS status (does NOT fire alerts on dashboard read)
    ex_live = [
        a for a in accts
        if (a.get("mt5_bridge") or {}).get("configured")
        and str(a.get("mode") or "").upper() == "LIVE"
    ]
    mt5_online_cnt = sum(1 for a in ex_live if (a.get("mt5_bridge") or {}).get("online"))
    ex_days_idle: Optional[int] = None
    if ex_live:
        ex_ids = [str(a["id"]) for a in ex_live]
        ph_e = ",".join("?" for _ in ex_ids)
        with db_conn() as conn:
            r_o = conn.execute(f"SELECT MAX(created_at) AS ts FROM bot_orders WHERE account_id IN ({ph_e})", tuple(ex_ids)).fetchone()
            r_p = conn.execute(
                f"SELECT MAX(CASE WHEN closed_at != '' THEN closed_at ELSE opened_at END) AS ts FROM bot_positions WHERE account_id IN ({ph_e})",
                tuple(ex_ids),
            ).fetchone()
        cands = [str(x["ts"]) for x in (r_o, r_p) if x and x["ts"]]
        if not cands:
            cands = [str(a["created_at"]) for a in ex_live if a.get("created_at")]
        if cands:
            try:
                l_dt = datetime.fromisoformat(max(cands).replace("Z", "+00:00"))
                if l_dt.tzinfo is None:
                    l_dt = l_dt.replace(tzinfo=timezone.utc)
                ex_days_idle = max(0, int((dt - l_dt).total_seconds() // 86400))
            except Exception:
                ex_days_idle = 0

    return {
        "zone": z,
        "days": clean_days,
        "live_equity_usd": live_equity_total,
        "unrealized_pnl_usd": upnl_total,
        "total_pnl_usd": round(overall["net_pnl_usd"] + upnl_total, 2),
        "twr_pct": twr_pct,
        "twr_max_dd_pct": twr_max_dd_pct,
        "net_cashflow_usd": net_cashflow_usd,
        "summary": overall,
        "by_side": {"LONG": long_stats, "SHORT": short_stats},
        "monthly": monthly,
        "per_account": per_account,
        "slippage": slippage,
        "twr_points": twr_points,
        "vps_health": {
            "exness_live_total": len(ex_live),
            "exness_live_online": mt5_online_cnt,
            "days_since_last_trade": ex_days_idle,
            "days_remaining_30d": max(0, 30 - ex_days_idle) if ex_days_idle is not None else None,
            "status": (
                "offline" if (len(ex_live) > 0 and mt5_online_cnt < len(ex_live))
                else ("urgent" if (ex_days_idle is not None and ex_days_idle >= 25)
                      else ("warn" if (ex_days_idle is not None and ex_days_idle >= 20) else "ok"))
            ),
        },
        "journal_rows": [
            {
                "id": str(r.get("id") or ""),
                "account_name": str((acct_map.get(str(r.get("account_id") or "")) or {}).get("name") or ""),
                "mode": str((acct_map.get(str(r.get("account_id") or "")) or {}).get("mode") or ""),
                "strategy": str(r.get("strategy") or ""),
                "symbol": str(r.get("symbol") or ""),
                "side": str(r.get("side") or ""),
                "entry_price": float(r.get("entry_price") or 0.0),
                "exit_price": float(r.get("exit_price") or 0.0),
                "qty": float(r.get("qty") or 0.0),
                "leverage": float(r.get("leverage") or 1.0),
                "realized_pnl_usd": round(float(r.get("realized_pnl_usd") or 0.0), 2),
                "realized_pnl_pct": round(float(r.get("realized_pnl_pct") or 0.0), 2),
                "fee_paid_usd": round(float(r.get("fee_paid_usd") or 0.0), 4),
                "funding_paid_usd": round(float(r.get("funding_paid_usd") or 0.0), 4),
                "opened_at": str(r.get("opened_at") or ""),
                "closed_at": str(r.get("closed_at") or ""),
                "exit_reason": str(r.get("exit_reason") or ""),
            }
            for r in closed_positions[:250]
        ],
    }


def handle_telegram_command(
    user_id: str,
    chat_id: str,
    text: str,
    now_dt: Optional[datetime] = None,
) -> Dict[str, Any]:
    """
    Zero-Trust 2-Way Telegram Bot Command Handler.
    Strictly enforces `str(chat_id) == saved_chat_id`; rejects all other senders silently.
    Supported commands: /help, /start, /status, /pos, /pnl, /vn, /rebal, /pause, /resume
    """
    from bot_scheduler import get_scheduler_status, set_scheduler_enabled
    from bot_storage import get_user_telegram_credentials

    creds = get_user_telegram_credentials(user_id)
    tok = str(creds.get("bot_token") or "").strip()
    saved_cid = str(creds.get("chat_id") or "").strip()
    if not tok or not saved_cid:
        return {"ok": False, "handled": False, "reason": "telegram_not_configured"}
    if str(chat_id or "").strip() != saved_cid:
        append_audit_log(
            user_id=user_id,
            event_type="TELEGRAM_UNAUTHORIZED_CMD",
            severity="WARN",
            summary=f"Từ chối lệnh Telegram từ chat_id lạ ({str(chat_id)[:24]}).",
        )
        return {"ok": False, "handled": False, "reason": "unauthorized_chat_id"}

    raw_cmd = str(text or "").strip()
    if not raw_cmd.startswith("/"):
        return {"ok": True, "handled": False, "reason": "not_a_command"}
    cmd = raw_cmd.split()[0].split("@")[0].lower()
    dt = now_dt or _utc_now()
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)

    reply = ""
    if cmd in ("/start", "/help"):
        reply = (
            "<b>🤖 ĐIỀU KHIỂN BOT TRADE V3.6 (2 CHIỀU)</b>\n"
            "• <code>/status</code> — Số dư 3 ví LIVE, trạng thái VPS Exness &amp; pha thị trường\n"
            "• <code>/pos</code> — Toàn bộ vị thế đang mở, PnL nổi, SL/StepSL/TP\n"
            "• <code>/pnl</code> — Lãi/lỗ thực tế, TWR%, Win Rate, PF, Slippage\n"
            "• <code>/vn</code> — Trợ lý Cổ phiếu VN: T+2.5, Hòa vốn @+5%, Chandelier 2.0×ATR\n"
            "• <code>/rebal</code> — Tính số tiền cân bằng vốn 3 ví (Rebalance V3.5 / Sortino Parity)\n"
            "• <code>/pause</code> — Tạm dừng quét tự động 24/7\n"
            "• <code>/resume</code> — Bật lại quét tự động 24/7"
        )
    elif cmd == "/status":
        accts = list_accounts(user_id)
        live_a = [a for a in accts if _is_live_zone_account(a)]
        sched = get_scheduler_status()
        an = build_live_analytics(user_id, days=30, zone="LIVE" if live_a else "ALL", now_dt=dt)
        vps = an["vps_health"]
        lines = [
            f"<b>📡 TRẠNG THÁI HỆ THỐNG BOT V3.6</b>",
            f"⏱ Giờ VN: <code>{_fmt_vn_time(dt)}</code>",
            f"⚙️ Auto 24/7: <b>{'🟢 ĐANG BẬT' if sched.get('enabled') else '⏸ ĐANG TẠM DỪNG'}</b>",
        ]
        if live_a:
            tot_eq = sum(float(a.get("live_equity_usd") or a.get("equity_usd") or 0.0) for a in live_a)
            lines.append(f"💰 Tổng vốn LIVE: <b>${tot_eq:,.2f}</b> ({len(live_a)} ví)")
            for a in live_a:
                eq_v = float(a.get("live_equity_usd") or a.get("equity_usd") or 0.0)
                mb = a.get("mt5_bridge") or {}
                ea_tag = (" · 🟢 EA" if mb.get("online") else " · 🔴 EA OFFLINE") if mb.get("configured") else ""
                lines.append(f"  • {html.escape(str(a['name']), quote=False)}: <code>${eq_v:,.2f}</code> (DD {float(a.get('current_dd_pct') or 0.0):.1f}%{ea_tag})")
        if vps["exness_live_total"] > 0:
            idle_d = vps["days_since_last_trade"]
            idle_txt = f"{idle_d}/30 ngày trống lệnh" if idle_d is not None else "chưa có dữ liệu"
            lines.append(f"🖥 VPS Exness: <b>{vps['exness_live_online']}/{vps['exness_live_total']} EA Online</b> · {idle_txt}")
        reply = "\n".join(lines)
    elif cmd == "/pos":
        with db_conn() as conn:
            rows = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT p.*, a.name AS account_name, a.mode AS account_mode
                    FROM bot_positions p
                    JOIN bot_accounts a ON a.id = p.account_id
                    WHERE a.user_id = ? AND p.status = 'OPEN'
                    ORDER BY p.opened_at DESC
                    """,
                    (user_id,),
                ).fetchall()
            ]
        if not rows:
            reply = "<b>📌 VỊ THẾ ĐANG MỞ (0)</b>\nHiện chưa có vị thế nào đang mở — Bot đang giữ tiền mặt bảo toàn vốn."
        else:
            tot_u = sum(float(r.get("unrealized_pnl_usd") or 0.0) for r in rows)
            lines = [f"<b>📌 VỊ THẾ ĐANG MỞ ({len(rows)} lệnh · uPnL {tot_u:+,.2f} USD)</b>"]
            for r in rows[:15]:
                side_ic = "🟢" if str(r.get("side") or "").upper() == "LONG" else "🔴"
                up = float(r.get("unrealized_pnl_usd") or 0.0)
                up_p = float(r.get("unrealized_pnl_pct") or 0.0)
                sl_p = float(r.get("hard_stop_price") or r.get("stop_loss_price") or 0.0)
                tp_p = float(r.get("take_profit_price") or 0.0)
                tp_s = f" | TP <code>{tp_p:,.4f}</code>" if tp_p > 0 else ""
                lines.append(
                    f"{side_ic} <b>{html.escape(str(r['symbol']), quote=False)}</b> [{html.escape(str(r['account_mode']), quote=False)}] · {html.escape(str(r['side']), quote=False)} x{float(r.get('leverage') or 1):g}\n"
                    f"   Vào <code>{float(r['entry_price']):,.4f}</code> → <code>{float(r['current_price']):,.4f}</code> · "
                    f"<b>{up:+,.2f}$ ({up_p:+.2f}%)</b>\n"
                    f"   SL <code>{sl_p:,.4f}</code>{tp_s}"
                )
            reply = "\n".join(lines)
    elif cmd == "/pnl":
        accts = list_accounts(user_id)
        z = "LIVE" if any(_is_live_zone_account(a) for a in accts) else "ALL"
        an = build_live_analytics(user_id, days=90, zone=z, now_dt=dt)
        sm = an["summary"]
        ls = an["by_side"]["LONG"]
        ss = an["by_side"]["SHORT"]
        slp = an["slippage"]
        lines = [
            f"<b>📊 HIỆU SUẤT THỰC CHIẾN ({z} · 90 ngày)</b>",
            f"💰 Equity: <b>${an['live_equity_usd']:,.2f}</b> · TWR (tách nạp/rút): <b>{an['twr_pct']:+.2f}%</b>",
            f"💵 Lãi đã chốt: <b>{sm['net_pnl_usd']:+,.2f}$</b> · uPnL nổi: <b>{an['unrealized_pnl_usd']:+,.2f}$</b>",
            f"🎯 Lệnh đóng: <b>{sm['trades']}</b> · Win Rate: <b>{sm['wr_pct']:.1f}%</b> · PF: <b>{sm['pf']:.2f}</b>",
            f"   • LONG: {ls['trades']}L · WR {ls['wr_pct']:.1f}% · {ls['net_pnl_usd']:+,.2f}$",
            f"   • SHORT: {ss['trades']}L · WR {ss['wr_pct']:.1f}% · {ss['net_pnl_usd']:+,.2f}$",
            f"📉 TWR Max DD: <b>{an['twr_max_dd_pct']:.2f}%</b> · Phí+Fund: -${sm['fees_usd'] + sm['funding_usd']:,.2f}",
        ]
        if slp.get("samples_count", 0) > 0:
            lines.append(f"⚡ Trượt giá TB: <b>{slp['avg_slippage_bps']:+.1f} bps</b> ({slp['samples_count']} mẫu)")
        reply = "\n".join(lines)
    elif cmd == "/vn":
        vn_eval = evaluate_vn_holdings(user_id, now_dt=dt)
        reply = format_vn_holdings_telegram_html(vn_eval)
    elif cmd == "/rebal":
        accts = list_accounts(user_id)
        z = "LIVE" if any(_is_live_zone_account(a) for a in accts) else "TEST"
        plan = compute_rebalance_plan(user_id, zone=z)
        lines = [
            f"<b>⚖️ KẾ HOẠCH REBALANCE V3.5 ({html.escape(str(z), quote=False)} · {html.escape(str(plan['weights_label']), quote=False)})</b>",
            f"Tổng vốn: <b>${plan['total_usd']:,.2f}</b> · Chế độ: {html.escape(str(plan['profile_short_label']), quote=False)}",
        ]
        for p in plan.get("pillars") or []:
            lines.append(f"• {html.escape(str(p['rank']), quote=False)} {html.escape(str(p['label']), quote=False)}: <code>${p['current_usd']:,.2f}</code> ({p['current_pct']:.1f}% → {p['target_pct']:.1f}%)")
        if plan.get("transfers"):
            lines.append("<b>Đề xuất chuyển:</b>")
            for t in plan["transfers"]:
                lines.append(f"→ <code>${t['amount_usd']:,.2f}</code>: {html.escape(str(t['from_label']), quote=False)} ⟶ {html.escape(str(t['to_label']), quote=False)}")
        else:
            lines.append("✅ Danh mục đang bám sát tỷ trọng chuẩn — chưa cần điều chuyển.")
        reply = "\n".join(lines)
    elif cmd == "/pause":
        set_scheduler_enabled(False)
        append_audit_log(user_id=user_id, event_type="TELEGRAM_CMD_PAUSE", severity="WARN", summary="Đã TẠM DỪNG Auto 24/7 qua lệnh /pause trên Telegram.")
        reply = "<b>⏸ ĐÃ TẠM DỪNG BOT AUTO 24/7</b>\nCác lệnh đang mở vẫn giữ SL/TP đã đặt trên sàn. Nhắn <code>/resume</code> bất kỳ lúc nào để bật lại!"
    elif cmd == "/resume":
        set_scheduler_enabled(True)
        append_audit_log(user_id=user_id, event_type="TELEGRAM_CMD_RESUME", severity="INFO", summary="Đã BẬT LẠI Auto 24/7 qua lệnh /resume trên Telegram.")
        reply = "<b>▶️ ĐÃ BẬT LẠI BOT AUTO 24/7</b>\nBot sẽ tự động quét nến và giám sát vị thế ở chu kỳ tiếp theo!"
    else:
        reply = f"Không nhận diện được lệnh <code>{html.escape(cmd, quote=False)}</code>. Nhắn <code>/help</code> để xem danh sách lệnh."

    ok, msg = send_telegram_raw(tok, saved_cid, reply)
    return {"ok": bool(ok), "handled": True, "command": cmd, "message": msg}


def poll_telegram_commands_all_users(now_dt: Optional[datetime] = None) -> Dict[str, Any]:
    """
    Polls incoming 2-way Telegram commands for all users with Telegram configured
    (silently skips users whose bot uses instant Webhook mode on HTTP 409).
    Safe to run even when Auto 24/7 is PAUSED so /resume & /status always work!
    """
    from bot_storage import get_user_telegram_credentials

    with db_conn() as conn:
        uids = [str(r["id"]) for r in conn.execute("SELECT id FROM bot_users").fetchall()]

    processed = 0
    for uid in uids:
        creds = get_user_telegram_credentials(uid)
        tok = str(creds.get("bot_token") or "").strip()
        cid = str(creds.get("chat_id") or "").strip()
        if not tok or not cid:
            continue
        offset_key = f"tg_last_update_id:{uid}"
        raw_off = get_runtime_setting(offset_key, "0")
        try:
            next_off = int(raw_off) + 1 if int(raw_off) > 0 else 0
        except Exception:
            next_off = 0

        ok, updates, status = fetch_telegram_updates(tok, offset=next_off, limit=20)
        if not ok or not updates:
            continue

        max_uid = 0
        for upd in updates:
            uid_num = int(upd.get("update_id") or 0)
            if uid_num > max_uid:
                max_uid = uid_num
            msg_obj = upd.get("message") or {}
            txt = str(msg_obj.get("text") or "").strip()
            from_cid = str((msg_obj.get("chat") or {}).get("id") or "").strip()
            if txt.startswith("/") and from_cid:
                try:
                    handle_telegram_command(uid, from_cid, txt, now_dt=now_dt)
                    processed += 1
                except Exception:
                    pass
        if max_uid > 0:
            set_runtime_setting(offset_key, str(max_uid))
    return {"ok": True, "processed": processed}


# ---------------------------------------------------------------------------
# V3.6 VN Stock Holding Exit Assistant (T+2.5 + BE@+5% + Chandelier 2.0xATR)
# ---------------------------------------------------------------------------

def _fmt_vnd_short(vnd: float) -> str:
    val = float(vnd or 0.0)
    sign = "+" if val > 0 else ("-" if val < 0 else "")
    av = abs(val)
    if av >= 1_000_000_000:
        return f"{sign}{av / 1_000_000_000:.2f} tỷ"
    if av >= 1_000_000:
        return f"{sign}{av / 1_000_000:.2f} tr"
    return f"{sign}{av:,.0f}đ"


def evaluate_vn_holdings(
    user_id: str,
    now_dt: Optional[datetime] = None,
    inject_ohlcv: Optional[Dict[str, pd.DataFrame]] = None,
    inject_vni: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Evaluates all VN stock holdings for `user_id` under V3.6 verified rules:
    - Exact T+2.5 settlement countdown from real VN trading dates
    - Peak price tracked automatically from buy_date forward
    - Break-Even Lock: once EOD close >= entry * (1 + be_trigger_pct/100) [default +5%],
      locks BE stop at entry * (1 + be_lock_pct/100) [default +0.5%]
    - Chandelier Trail: peak_price - trail_atr_mult * WilderATR(14) [default 2.0xATR], no TP cap!
    - EOD Close SL: entry * (1 - sl_pct/100) [default -7%]
    - Net PnL strictly deducts 0.15% buy fee + 0.15% sell fee + 0.10% VN sell tax (0.40% RT)
    """
    dt = now_dt or _utc_now()
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    vn_now = dt + timedelta(hours=7)
    vn_today = vn_now.strftime("%Y-%m-%d")

    all_rows = list_vn_holdings(user_id)
    open_rows = [r for r in all_rows if str(r.get("status") or "").upper() == "OPEN"]
    closed_rows = [r for r in all_rows if str(r.get("status") or "").upper() == "CLOSED"]

    if inject_vni is not None:
        vni_status = dict(inject_vni)
    else:
        try:
            _, vni_status = get_vni_regime_data()
        except Exception:
            vni_status = {"is_bullish": True, "close": 0.0, "ma50": 0.0, "diff_pct": 0.0}

    # Fetch 1D OHLCV concurrently for all unique OPEN VN symbols
    uniq_syms = sorted({str(r["symbol"]).upper().strip() for r in open_rows if r.get("symbol")})
    dfs: Dict[str, pd.DataFrame] = {}
    if inject_ohlcv is not None:
        for s in uniq_syms:
            if s in inject_ohlcv and inject_ohlcv[s] is not None:
                dfs[s] = inject_ohlcv[s].copy()
    elif uniq_syms:
        start_str = (vn_now - timedelta(days=260)).strftime("%Y-%m-%d")
        end_str = (vn_now + timedelta(days=1)).strftime("%Y-%m-%d")

        def _fetch_one(sym_s: str) -> Tuple[str, Optional[pd.DataFrame]]:
            try:
                df_i, orig_i = fetch_ohlcv(sym_s, start_date=start_str, end_date=end_str, interval="1D")
                if df_i is not None and len(df_i) >= 15 and "demo" not in str(orig_i or "").lower():
                    return sym_s, df_i
            except Exception:
                pass
            return sym_s, None

        with ThreadPoolExecutor(max_workers=min(6, len(uniq_syms))) as ex:
            for sym_s, df_i in ex.map(_fetch_one, uniq_syms):
                if df_i is not None:
                    dfs[sym_s] = df_i

    evaluated_open: List[Dict[str, Any]] = []
    total_cost_vnd = 0.0
    total_market_vnd = 0.0
    total_net_pnl_vnd = 0.0
    sell_count = 0
    warn_count = 0
    newly_be_locked_ids: List[str] = []

    for r in open_rows:
        hid = str(r["id"])
        sym = str(r["symbol"]).upper().strip()
        ep = float(r.get("entry_price") or 0.0)
        qty = float(r.get("qty") or 0.0)
        buy_date = str(r.get("buy_date") or vn_today)[:10]
        stored_peak = float(r.get("peak_price") or ep)
        stored_be = bool(int(r.get("be_locked") or 0))
        sl_pct = float(r.get("sl_pct") or 7.0)
        be_trig_pct = float(r.get("be_trigger_pct") or 5.0)
        be_lock_pct = float(r.get("be_lock_pct") or 0.5)
        trail_mult = float(r.get("trail_atr_mult") or 2.0)

        df = dfs.get(sym)
        cur_price = ep
        cur_close = ep
        last_bar_date = buy_date
        atr14 = round(ep * 0.025, 3)
        peak_price = max(ep, stored_peak)
        be_locked = stored_be
        sessions_after_buy = 0
        data_ok = False

        if df is not None and len(df) >= 15:
            d = df.sort_values("timestamp").drop_duplicates("timestamp").reset_index(drop=True)
            # CRITICAL UNIT PARITY: data_provider.fetch_ohlcv ALWAYS multiplies non-index VN stock OHLC by 1000
            # (full VND, including penny stocks < 1,000 VND!), whereas vn_holdings stores chart scale (thousands VND).
            from_live_fetch = (inject_ohlcv is None)
            med_c = float(pd.to_numeric(d["close"], errors="coerce").median() or 0.0)
            if from_live_fetch or med_c >= 500.0:
                for col_px in ("open", "high", "low", "close"):
                    if col_px in d.columns:
                        d[col_px] = pd.to_numeric(d[col_px], errors="coerce") / 1000.0
            d["dstr"] = (pd.to_datetime(d["timestamp"], unit="ms", utc=True) + pd.Timedelta(hours=7)).dt.strftime("%Y-%m-%d")
            d = d.drop_duplicates("dstr", keep="last").reset_index(drop=True)
            c = d["close"].to_numpy(dtype=float)
            h = d["high"].to_numpy(dtype=float)
            l = d["low"].to_numpy(dtype=float)
            tr = np.maximum(h - l, np.maximum(np.abs(h - np.roll(c, 1)), np.abs(l - np.roll(c, 1))))
            tr[0] = h[0] - l[0]
            atr_s = pd.Series(tr).ewm(alpha=1.0 / 14.0, adjust=False).mean().to_numpy(dtype=float)
            atr14 = round(float(atr_s[-1]), 3) if np.isfinite(atr_s[-1]) and atr_s[-1] > 0 else round(ep * 0.025, 3)
            cur_price = round(float(c[-1]), 3)
            cur_close = cur_price
            last_bar_date = str(d["dstr"].iloc[-1])
            data_ok = True

            # Closed-bar view excludes today's still-forming bar before HOSE/HNX ATC settles (14:45 VN)
            is_today_eod_closed = (vn_now.hour * 60 + vn_now.minute) >= (14 * 60 + 45)
            d_closed = d if is_today_eod_closed else d[d["dstr"] < vn_today]

            since_df = d_closed[d_closed["dstr"] >= buy_date] if (inject_ohlcv is None and len(d_closed) > 0) else d[d["dstr"] >= buy_date]
            after_df = d[d["dstr"] > buy_date]
            sessions_after_buy = int(len(after_df))
            if len(since_df) > 0:
                hist_peak = float(since_df["high"].max())
                peak_price = round(max(peak_price, hist_peak, cur_price if (inject_ohlcv is not None or is_today_eod_closed) else peak_price), 3)
            else:
                peak_price = round(max(peak_price, cur_price), 3)

            # Lock BE strictly from CLOSED eligible bars (>= T+2) so intraday UI reads never prematurely lock BE!
            after_closed = d_closed[d_closed["dstr"] > buy_date]
            if len(after_closed) >= 2:
                be_bar_closes = after_closed["close"].iloc[1:]
                if len(be_bar_closes) > 0 and float(be_bar_closes.max()) >= ep * (1.0 + be_trig_pct / 100.0):
                    be_locked = True
        else:
            # Fallback calendar weekday estimate if API briefly offline
            try:
                bd_dt = datetime.strptime(buy_date, "%Y-%m-%d").date()
                cur_d = vn_now.date()
                if cur_d > bd_dt:
                    days_delta = (cur_d - bd_dt).days
                    sessions_after_buy = sum(
                        1 for k in range(1, days_delta + 1)
                        if (bd_dt + timedelta(days=k)).weekday() < 5
                    )
            except Exception:
                sessions_after_buy = 0

        # T+2.5 settlement check: buy T+0 -> shares arrive afternoon of T+2 (13:00 VN) -> sellable T+2 >=13:00 or T+3+
        if sessions_after_buy >= 3:
            t25_ready = True
            t25_label = f"T+{sessions_after_buy} · Sẵn sàng bán"
        elif sessions_after_buy == 2:
            if (last_bar_date < vn_today) or (vn_now.hour >= 13):
                t25_ready = True
                t25_label = "T+2.5 · Đã về hàng (Sẵn sàng bán)"
            else:
                t25_ready = False
                t25_label = "T+2 · Chờ 13:00 chiều nay về hàng"
        else:
            t25_ready = False
            rem_s = max(1, 2 - sessions_after_buy)
            t25_label = f"T+{sessions_after_buy} · Đang khóa T+2.5 (còn ~{rem_s} phiên)"

        if data_ok and t25_ready and (not be_locked) and (
            (last_bar_date < vn_today) or ((vn_now.hour * 60 + vn_now.minute) >= (14 * 60 + 45))
        ) and cur_close >= ep * (1.0 + be_trig_pct / 100.0):
            be_locked = True

        # Persist peak/BE state upgrades cleanly ONLY if data_ok and values actually changed
        patch: Dict[str, Any] = {}
        if data_ok and peak_price > stored_peak + 1e-4:
            patch["peak_price"] = peak_price
        if data_ok and be_locked and (not stored_be):
            patch["be_locked"] = True
            newly_be_locked_ids.append(hid)
        if patch:
            try:
                update_vn_holding(hid, user_id, patch)
            except Exception:
                pass

        hard_close_sl = round(ep * (1.0 - sl_pct / 100.0), 2)
        be_trigger_price = round(ep * (1.0 + be_trig_pct / 100.0), 2)
        be_sl_price = round(ep * (1.0 + be_lock_pct / 100.0), 2)
        chandelier_sl = round(max(0.0, peak_price - trail_mult * atr14), 2)
        active_be_floor = be_sl_price if be_locked else 0.0
        effective_stop = round(max(hard_close_sl, active_be_floor, chandelier_sl), 2)

        if chandelier_sl >= max(hard_close_sl, active_be_floor):
            stop_source = "CHANDELIER"
            stop_source_label = f"Chandelier {trail_mult:g}×ATR"
        elif be_locked and active_be_floor >= hard_close_sl:
            stop_source = "BE_LOCK"
            stop_source_label = f"Hòa vốn BE (+{be_lock_pct:g}%)"
        else:
            stop_source = "CLOSE_SL"
            stop_source_label = f"SL đóng cửa (-{sl_pct:g}%)"

        dist_to_stop_pct = round(((cur_price - effective_stop) / max(cur_price, 1e-9)) * 100.0, 2) if cur_price > 0 else 0.0
        locked_profit_pct = round(((effective_stop / max(ep, 1e-9)) - 1.0) * 100.0, 2) if ep > 0 else 0.0

        cost_vnd = round(ep * 1000.0 * qty * 1.0015, 0)
        market_vnd = round(cur_price * 1000.0 * qty, 0)
        net_sell_vnd = round(market_vnd * (1.0 - 0.0025), 0)
        net_pnl_vnd = round(net_sell_vnd - cost_vnd, 0)
        net_pnl_pct = round(((net_sell_vnd / max(cost_vnd, 1.0)) - 1.0) * 100.0, 2)
        gross_pnl_pct = round(((cur_price / max(ep, 1e-9)) - 1.0) * 100.0, 2)

        total_cost_vnd += cost_vnd
        total_market_vnd += market_vnd
        total_net_pnl_vnd += net_pnl_vnd

        if not data_ok:
            signal_code = "DATA_UNAVAILABLE"
            signal_label = "⚠️ Tạm mất dữ liệu giá"
            signal_action = "Không tải được dữ liệu VNDIRECT lúc này — tạm giữ nguyên trạng thái, không phát cảnh báo bán giả."
            severity = "info"
        elif not t25_ready:
            signal_code = "LOCKED_T25"
            signal_label = f"⏳ {t25_label}"
            signal_action = "Chờ hàng về T+2.5; theo dõi mốc SL đóng cửa."
            severity = "info"
        elif cur_close <= effective_stop:
            sell_count += 1
            severity = "danger"
            if stop_source == "CHANDELIER":
                signal_code = "SELL_CHANDELIER"
                signal_label = f"🔥 CHỐT SÓNG CHANDELIER ({effective_stop:.2f})"
                signal_action = f"Giá đóng cửa ({cur_close:.2f}) ≤ Chandelier {trail_mult:g}×ATR ({effective_stop:.2f}) — Đặt bán ATO/LO phiên sáng mai!"
            elif stop_source == "BE_LOCK":
                signal_code = "SELL_BE_STOP"
                signal_label = f"🛡️ CHẠM HÒA VỐN BE ({effective_stop:.2f})"
                signal_action = f"Giá đóng cửa ({cur_close:.2f}) ≤ Chặn hòa vốn +{be_lock_pct:g}% ({effective_stop:.2f}) — Bán bảo toàn gốc phiên sáng mai!"
            else:
                signal_code = "SELL_CLOSE_SL"
                signal_label = f"🚨 CẮT LỖ -{sl_pct:g}% ({effective_stop:.2f})"
                signal_action = f"Giá đóng cửa ({cur_close:.2f}) ≤ SL -{sl_pct:g}% ({effective_stop:.2f}) — Kỷ luật cắt lỗ phiên sáng mai!"
        elif dist_to_stop_pct <= 2.0:
            warn_count += 1
            severity = "warn"
            signal_code = "WARN_NEAR_STOP"
            signal_label = f"⚠️ SÁT ĐƯỜNG CHẶN ({dist_to_stop_pct:+.1f}%)"
            signal_action = f"Chỉ còn cách {stop_source_label} ({effective_stop:.2f}) đúng {dist_to_stop_pct:.1f}% — Theo dõi sát phiên ATC 14:30!"
        elif be_locked:
            severity = "success"
            signal_code = "HOLD_TRAILING"
            signal_label = f"🚀 GỒNG SÓNG (Khóa {locked_profit_pct:+.1f}%)"
            signal_action = f"Lệnh đã an toàn (BE khóa ≥+{be_lock_pct:g}%) · Tiếp tục thả gồng theo {stop_source_label} ({effective_stop:.2f}), không chặn trần TP!"
        else:
            severity = "neutral"
            signal_code = "HOLD_SAFE"
            signal_label = "🟢 GIỮ LỆNH (VNI↑)" if vni_status.get("is_bullish", True) else "🟡 GIỮ · LƯU Ý VNI<MA50"
            signal_action = f"Tiếp tục giữ · Chạm {be_trigger_price:.2f} (+{be_trig_pct:g}%) sẽ tự khóa Hòa vốn +{be_lock_pct:g}%."

        evaluated_open.append({
            "id": hid,
            "symbol": sym,
            "entry_price": ep,
            "current_price": cur_price,
            "peak_price": peak_price,
            "qty": qty,
            "buy_date": buy_date,
            "last_bar_date": last_bar_date,
            "data_ok": data_ok,
            "sessions_after_buy": sessions_after_buy,
            "t25_ready": t25_ready,
            "t25_label": t25_label,
            "atr14": atr14,
            "sl_pct": sl_pct,
            "be_trigger_pct": be_trig_pct,
            "be_lock_pct": be_lock_pct,
            "trail_atr_mult": trail_mult,
            "be_locked": be_locked,
            "be_alerted": bool(int(r.get("be_alerted") or 0)),
            "newly_be_locked": hid in newly_be_locked_ids,
            "hard_close_sl": hard_close_sl,
            "be_trigger_price": be_trigger_price,
            "be_sl_price": be_sl_price,
            "chandelier_sl": chandelier_sl,
            "effective_stop": effective_stop,
            "stop_source": stop_source,
            "stop_source_label": stop_source_label,
            "dist_to_stop_pct": dist_to_stop_pct,
            "locked_profit_pct": locked_profit_pct,
            "cost_vnd": cost_vnd,
            "market_vnd": market_vnd,
            "net_pnl_vnd": net_pnl_vnd,
            "net_pnl_pct": net_pnl_pct,
            "gross_pnl_pct": gross_pnl_pct,
            "signal_code": signal_code,
            "signal_label": signal_label,
            "signal_action": signal_action,
            "severity": severity,
            "note": str(r.get("note") or ""),
            "last_alert_date": str(r.get("last_alert_date") or ""),
            "last_alert_type": str(r.get("last_alert_type") or ""),
        })

    # Sort urgent SELL/WARN first, then highest PnL
    prio_map = {"danger": 0, "warn": 1, "success": 2, "neutral": 3, "info": 4}
    evaluated_open.sort(key=lambda x: (prio_map.get(x["severity"], 9), -float(x["net_pnl_pct"])))

    evaluated_closed: List[Dict[str, Any]] = []
    realized_vnd_total = 0.0
    for r in closed_rows[:50]:
        ep = float(r.get("entry_price") or 0.0)
        xp = float(r.get("exit_price") or ep)
        qty = float(r.get("qty") or 0.0)
        cost_c = round(ep * 1000.0 * qty * 1.0015, 0)
        proc_c = round(xp * 1000.0 * qty * (1.0 - 0.0025), 0)
        pnl_c = round(proc_c - cost_c, 0)
        pnl_p = round(((proc_c / max(cost_c, 1.0)) - 1.0) * 100.0, 2)
        realized_vnd_total += pnl_c
        evaluated_closed.append({
            "id": str(r["id"]),
            "symbol": str(r["symbol"]).upper(),
            "entry_price": ep,
            "exit_price": xp,
            "peak_price": float(r.get("peak_price") or max(ep, xp)),
            "qty": qty,
            "buy_date": str(r.get("buy_date") or ""),
            "exit_date": str(r.get("exit_date") or ""),
            "exit_reason": str(r.get("exit_reason") or "Chốt tay"),
            "net_pnl_vnd": pnl_c,
            "net_pnl_pct": pnl_p,
            "note": str(r.get("note") or ""),
        })

    vni_diff = vni_status.get("diff_ma50_pct")
    if vni_diff is None:
        vni_diff = vni_status.get("diff_pct") or 0.0
    total_net_pnl_pct = round((total_net_pnl_vnd / max(total_cost_vnd, 1.0)) * 100.0, 2) if total_cost_vnd > 0 else 0.0
    return {
        "vn_today": vn_today,
        "vn_time_str": vn_now.strftime("%d/%m/%Y %H:%M"),
        "vni_regime": {
            "is_bullish": bool(vni_status.get("is_bullish", True)),
            "close": round(float(vni_status.get("close") or 0.0), 2),
            "ma50": round(float(vni_status.get("ma50") or 0.0), 2),
            "diff_pct": round(float(vni_diff), 2),
        },
        "summary": {
            "open_count": len(evaluated_open),
            "closed_count": len(evaluated_closed),
            "sell_count": sell_count,
            "warn_count": warn_count,
            "action_count": sell_count + warn_count,
            "total_cost_vnd": round(total_cost_vnd, 0),
            "total_market_vnd": round(total_market_vnd, 0),
            "total_net_pnl_vnd": round(total_net_pnl_vnd, 0),
            "total_net_pnl_pct": total_net_pnl_pct,
            "realized_pnl_vnd": round(realized_vnd_total, 0),
        },
        "open_holdings": evaluated_open,
        "closed_holdings": evaluated_closed,
    }


def format_vn_holdings_telegram_html(eval_res: Dict[str, Any], only_actionable: bool = False) -> str:
    """Formats the VN Stock Exit Assistant report cleanly for Telegram HTML (strictly HTML-escaped!)."""
    _html = html
    vni = eval_res.get("vni_regime") or {}
    sm = eval_res.get("summary") or {}
    holdings = eval_res.get("open_holdings") or []
    if only_actionable:
        holdings = [
            h for h in holdings
            if h["signal_code"].startswith("SELL_")
            or h["signal_code"] == "WARN_NEAR_STOP"
            or (h.get("be_locked") and not h.get("be_alerted"))
        ]
    vni_ic = "🟢 TĂNG (&gt;MA50)" if vni.get("is_bullish", True) else "🔴 PHÒNG THỦ (&lt;MA50)"
    vni_px = f" · {float(vni.get('close') or 0):,.1f} ({float(vni.get('diff_pct') or 0):+.1f}%)" if float(vni.get("close") or 0) > 0 else ""

    if not eval_res.get("open_holdings"):
        return (
            "<b>🇻🇳 TRỢ LÝ THOÁT LỆNH CỔ PHIẾU VN (V3.6)</b>\n"
            f"📈 VN-Index: <b>{vni_ic}</b>{vni_px}\n\n"
            "Chưa có mã cổ phiếu VN nào đang theo dõi.\n"
            "Vào tab <b>🇻🇳 Trợ lý VN</b> trong Bot Workspace để thêm mã bạn đang nắm giữ (giá vốn, khối lượng, ngày mua)."
        )

    hdr = "🚨 CẢNH BÁO THOÁT LỆNH / DỜI CHẶN LÃI VN (V3.6)" if only_actionable else "🇻🇳 TRỢ LÝ NẮM GIỮ CỔ PHIẾU VN (V3.6)"
    lines = [
        f"<b>{hdr}</b>",
        f"⏱ <code>{_html.escape(str(eval_res.get('vn_time_str', '')))} VN</code> · VNI: <b>{vni_ic}</b>{vni_px}",
        f"💼 Đang cầm: <b>{sm.get('open_count', 0)} mã</b> · Giá trị: <code>{_fmt_vnd_short(sm.get('total_market_vnd', 0))}</code> · "
        f"Ròng (sau 0.4%): <b>{_fmt_vnd_short(sm.get('total_net_pnl_vnd', 0))} ({float(sm.get('total_net_pnl_pct') or 0):+.2f}%)</b>",
        "",
    ]
    for h in holdings[:15]:
        be_tag = " · 🔒BE" if h.get("be_locked") else ""
        lines.append(
            f"<b>{_html.escape(str(h['symbol']))}</b> · {_html.escape(str(h['signal_label']))}\n"
            f"   Vốn <code>{h['entry_price']:.2f}</code> → <code>{h['current_price']:.2f}</code> (Đỉnh <code>{h['peak_price']:.2f}</code>) · "
            f"<b>{h['net_pnl_pct']:+.2f}%</b> ({_fmt_vnd_short(h['net_pnl_vnd'])})\n"
            f"   Chặn hiệu lực: <code>{h['effective_stop']:.2f}</code> ({_html.escape(str(h['stop_source_label']))}{be_tag} · cách {h['dist_to_stop_pct']:+.1f}%) · {_html.escape(str(h['t25_label']))}\n"
            f"   👉 {_html.escape(str(h['signal_action']))}"
        )
    lines.append("")
    lines.append("<i>Chuẩn V3.6 (49 mã VN 6Y): BE@+5% (+0.5%) + Chandelier 2.0×ATR · Không trần TP · SL đóng cửa -7% · PF 3.68.</i>")
    return "\n".join(lines)


def maybe_send_vn_holdings_eod_alert(
    user_id: str,
    now_dt: Optional[datetime] = None,
    force_send: bool = False,
    inject_ohlcv: Optional[Dict[str, pd.DataFrame]] = None,
    inject_vni: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Sends automated VN EOD Exit / BE-Lock Telegram alert after 14:50 VN (Mon–Fri, post-ATC) when any open
    VN holding triggers SELL (SL -7% / BE +0.5% / Chandelier 2.0xATR), WARN (<2% to stop), or
    newly crosses the +5% Break-Even Lock milestone. Deduplicated per (holding, date, alert_type).
    """
    from bot_storage import get_user_telegram_credentials

    open_raw = list_vn_holdings(user_id, status="OPEN")
    if not open_raw:
        return {"ok": True, "alerted": False, "reason": "no_open_vn_holdings"}

    dt = now_dt or _utc_now()
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    vn_now = dt + timedelta(hours=7)
    vn_today = vn_now.strftime("%Y-%m-%d")

    if not force_send:
        # Only run automatic EOD check on VN weekdays from 14:50 VN onward (after 14:45 HOSE/HNX ATC settles!)
        if vn_now.weekday() >= 5 or (vn_now.hour * 60 + vn_now.minute) < (14 * 60 + 50):
            return {"ok": True, "alerted": False, "reason": "outside_vn_eod_window"}

    creds = get_user_telegram_credentials(user_id)
    tok = str(creds.get("bot_token") or "").strip()
    cid = str(creds.get("chat_id") or "").strip()
    if not tok or not cid:
        return {"ok": False, "alerted": False, "reason": "telegram_not_configured"}

    eval_res = evaluate_vn_holdings(user_id, now_dt=dt, inject_ohlcv=inject_ohlcv, inject_vni=inject_vni)
    actionable = []
    for h in eval_res.get("open_holdings") or []:
        if not force_send:
            # Never fire stale/holiday EOD alerts when today's bar is missing or API failed
            if (not h.get("data_ok")) or h.get("last_bar_date") != vn_today:
                continue
        ev_type = ""
        if h["signal_code"].startswith("SELL_"):
            ev_type = h["signal_code"]
        elif h["signal_code"] == "WARN_NEAR_STOP":
            ev_type = "WARN_NEAR_STOP"
        elif h.get("be_locked") and not h.get("be_alerted"):
            ev_type = "BE_UNLOCKED"
        if not ev_type:
            continue
        if (not force_send) and h.get("last_alert_date") == vn_today and h.get("last_alert_type") == ev_type:
            continue
        actionable.append((h, ev_type))

    if (not force_send) and not actionable:
        return {"ok": True, "alerted": False, "reason": "no_new_vn_alerts", "eval": eval_res}

    msg_html = format_vn_holdings_telegram_html(eval_res, only_actionable=(not force_send))
    ok, msg = send_telegram_raw(tok, cid, msg_html)
    if ok and actionable:
        for h, ev_type in actionable:
            try:
                upd_al: Dict[str, Any] = {"last_alert_date": vn_today, "last_alert_type": ev_type}
                if h.get("be_locked") and not h.get("be_alerted"):
                    upd_al["be_alerted"] = True
                update_vn_holding(h["id"], user_id, upd_al)
            except Exception:
                pass
        append_audit_log(
            user_id=user_id,
            event_type="VN_HOLDING_EXIT_ALERT",
            severity="WARN" if any(t.startswith("SELL_") for _, t in actionable) else "INFO",
            summary=f"Trợ lý VN gửi cảnh báo Telegram ({len(actionable)} mã: {', '.join(h['symbol'] for h, _ in actionable)}).",
        )
    return {"ok": bool(ok), "alerted": bool(ok), "alert_count": len(actionable), "message": msg, "eval": eval_res}
