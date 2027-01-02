"""
Vietnam Stock Market Backtest Engine
Designed for accuracy and realism:
- ZERO lookahead bias: signals computed on bar i close execute at bar i+1 Open (default)
- Vietnam stock market rules:
  * Lot size = 100 shares
  * T+2.5 settlement enforcement (cannot sell until >= 2 trading bars after buy on 1D)
  * Buy fee (default 0.15%), Sell fee (default 0.15%), Sell PIT tax (default 0.10%)
  * Slippage (default 0.10%)
- Realistic Stop-Loss & Take-Profit checked against bar Open/Low/High
- Full performance metrics + Benchmark (Buy & Hold) comparison + Equity Curve + Trade Log
"""

from dataclasses import dataclass, asdict, field
from typing import List, Dict, Any, Optional
import math
import numpy as np
import pandas as pd

from indicators import attach_all_indicators, compute_extra_indicator_signals


@dataclass
class BacktestConfig:
    initial_capital: float = 100_000_000.0  # 100 triệu VND (hoặc USD/USDT cho mã quốc tế)
    lot_size: int = 100
    buy_fee_rate: float = 0.0015            # 0.15%
    sell_fee_rate: float = 0.0015           # 0.15%
    sell_tax_rate: float = 0.0010           # 0.10% thuế TNCN bán CK VN
    slippage_rate: float = 0.0010           # 0.10% trượt giá
    enforce_t_plus_2: bool = True           # Quy định T+2.5 TTCK Việt Nam (khung ngày)
    execution_mode: str = "next_open"       # "next_open" (chuẩn không lookahead) hoặc "same_close"
    is_global: bool = False                 # True cho Cổ phiếu Quốc tế, Crypto, Forex, Futures
    currency: str = "VND"                   # "VND" | "USD" | "USDT"

    # Indicator parameters
    macd_fast: int = 12
    macd_slow: int = 26
    macd_signal: int = 9
    macd_mtf: Optional[str] = None          # e.g., None, "W"
    adx_length: int = 14
    adx_threshold: float = 20.0
    ww_trend_len: int = 2
    st_period: int = 10
    st_mult: float = 3.0
    sqz_length: int = 20
    wt_chlen: int = 10
    wt_avglen: int = 21

    # Strategy toggles
    use_macd: bool = True
    use_adx: bool = True
    use_weis_wave: bool = True
    use_supertrend: bool = False
    use_squeeze: bool = False
    use_wavetrend: bool = False
    extra_indicators: List[str] = field(default_factory=list)
    combine_mode: str = "AND"               # "AND" | "OR"
    exit_mode: str = "macd_or_di"           # "macd_cross", "macd_or_di", "any_bearish", "supertrend", "squeeze", "wavetrend", "selected_bearish"

    # Risk management (0 = disabled)
    stop_loss_pct: float = 0.06             # 6% cắt lỗ chặt (tránh lỗ sâu)
    take_profit_pct: float = 0.20           # 20% chốt lời (0 = không giới hạn, để Trailing Stop gồng sóng)
    trailing_stop_pct: float = 0.0          # VD: 0.08 = 8% trailing stop bám đỉnh sau khi lãi >= 6% (0 = tắt)
    sl_on_close: bool = False               # True = cắt lỗ theo giá đóng cửa (chống quét râu nến VN)
    use_ma100_filter: bool = False          # True = chỉ mua khi Giá > MA100 (lọc xu hướng lớn, nâng mạnh Win Rate)
    use_golden_cross: bool = False          # True = chỉ mua khi Giá > MA200 và MA50 > MA200 (Golden Cross dài hạn; Short: Death Cross)
    use_vni_regime: bool = False            # True = chỉ mua CP VN khi VN-Index > MA50 (thuận pha thị trường chung)
    core5_gate_window: int = 0              # >0: Lọc kép 2 tầng — yêu cầu bộ 5 chỉ báo (BOLL, SAR, MACD, WW, TSI) đạt ≥core5_gate_min/5 trong N phiên gần nhất (VD: 20)
    core5_gate_min: int = 3                 # Ngưỡng tối thiểu (3/5 cho VN Sniper, 4/5 cho Vàng/Bạc)

    # 2-Way Futures & Multi-Timeframe Bot Parameters (Global / Crypto / Gold / US)
    trade_direction: str = "LONG"           # "LONG" | "SHORT" | "BOTH"
    htf_trend_filter: Optional[str] = None  # e.g., "1D" (for 4h/2h/1h) or "4h" (for 1h/30m) — strict zero-lookahead closed-bar HTF gate
    atr_sl_mult: float = 0.0                # >0: dynamic SL = atr_sl_mult * ATR(14) (e.g. 2.5 for Crypto 4h, 1.5 for Gold Keltner)
    atr_tp_mult: float = 0.0                # >0: dynamic TP = atr_tp_mult * ATR(14) (e.g. 3.0 for Gold Keltner 1:2 R:R)
    leverage: float = 1.0                   # 1.0 = spot/unleveraged; 2.0-3.0 = isolated futures leverage
    funding_rate_8h: float = 0.0            # e.g. 0.0001 = 0.01% per 8h funding drag on Crypto Futures


def _build_htf_trend_masks(
    raw_df: pd.DataFrame,
    ltf_ts: np.ndarray,
    htf_interval: str,
    htf_df: Optional[pd.DataFrame] = None,
) -> tuple:
    """
    Build strictly causal (ZERO-LOOKAHEAD) higher-timeframe (htf_up, htf_dn) boolean masks
    aligned to ltf_ts. Only fully CLOSED HTF bars (htf_ts + htf_ms <= ltf_ts) are visible.
    HTF Up  = Close > EMA50 and SuperTrend(10, 3) == 1
    HTF Dn  = Close < EMA50 and SuperTrend(10, 3) == -1
    """
    from indicators import compute_supertrend

    htf_key = str(htf_interval or "").strip().upper()
    rule_map = {"1D": ("1D", 86400 * 1000), "D": ("1D", 86400 * 1000), "4H": ("4h", 4 * 3600 * 1000), "2H": ("2h", 2 * 3600 * 1000), "1W": ("W-MON", 7 * 86400 * 1000)}
    rule, htf_ms = rule_map.get(htf_key, ("1D", 86400 * 1000))

    if htf_df is not None and len(htf_df) >= 35:
        hdf = htf_df.copy().reset_index(drop=True)
    else:
        tmp = raw_df.copy()
        tmp["dt"] = pd.to_datetime(tmp["timestamp"], unit="ms", utc=True)
        agg = tmp.set_index("dt").resample(rule, label="left", closed="left").agg({
            "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum",
        }).dropna(subset=["open", "high", "low", "close"])
        agg["timestamp"] = (agg.index.astype("int64") // 10**6).astype(np.int64)
        hdf = agg.reset_index(drop=True)[["timestamp", "open", "high", "low", "close", "volume"]]

    if len(hdf) < 25:
        return None, None

    hc = hdf["close"].astype(float)
    hema50 = hc.ewm(span=50, adjust=False).mean().to_numpy(dtype=float)
    hst = compute_supertrend(hdf, 10, 3.0)["st_trend"].to_numpy(dtype=int)
    hc_arr = hc.to_numpy(dtype=float)
    hts = hdf["timestamp"].to_numpy(dtype=np.int64)

    h_up = (~np.isnan(hema50)) & (hc_arr > hema50) & (hst == 1)
    h_dn = (~np.isnan(hema50)) & (hc_arr < hema50) & (hst == -1)

    close_ts = hts + htf_ms
    idx = np.searchsorted(close_ts, ltf_ts, side="right") - 1
    out_up = np.zeros(len(ltf_ts), dtype=bool)
    out_dn = np.zeros(len(ltf_ts), dtype=bool)
    ok = idx >= 0
    out_up[ok] = h_up[idx[ok]]
    out_dn[ok] = h_dn[idx[ok]]
    return out_up, out_dn


def run_backtest(
    raw_df: pd.DataFrame,
    config: BacktestConfig,
    vni_regime_map: Optional[Dict[str, bool]] = None,
    htf_df: Optional[pd.DataFrame] = None,
) -> Dict[str, Any]:
    if raw_df is None or len(raw_df) < 40:
        raise ValueError("Cần tối thiểu 40 cây nến để chạy backtest chính xác.")

    df = attach_all_indicators(
        raw_df,
        macd_fast=config.macd_fast,
        macd_slow=config.macd_slow,
        macd_signal=config.macd_signal,
        macd_mtf=config.macd_mtf,
        adx_length=config.adx_length,
        ww_trend_len=config.ww_trend_len,
        st_period=config.st_period,
        st_mult=config.st_mult,
        sqz_length=config.sqz_length,
        wt_chlen=config.wt_chlen,
        wt_avglen=config.wt_avglen,
    )

    n = len(df)
    ts = df["timestamp"].to_numpy(dtype=np.int64)
    opens = df["open"].to_numpy(dtype=float)
    highs = df["high"].to_numpy(dtype=float)
    lows = df["low"].to_numpy(dtype=float)
    closes = df["close"].to_numpy(dtype=float)

    cm_macd = df["cm_macd"].to_numpy(dtype=float)
    cm_signal = df["cm_signal"].to_numpy(dtype=float)
    cm_hist = df["cm_hist"].to_numpy(dtype=float)
    di_plus = df["di_plus"].to_numpy(dtype=float)
    di_minus = df["di_minus"].to_numpy(dtype=float)
    adx = df["adx"].to_numpy(dtype=float)
    ww_wave = df["ww_wave"].to_numpy(dtype=int)
    st_trend = df["st_trend"].to_numpy(dtype=int)
    st_buy = df["st_buy"].to_numpy(dtype=bool)
    st_sell = df["st_sell"].to_numpy(dtype=bool)
    sqz_mom = df["sqz_mom"].to_numpy(dtype=float)
    sqz_color = df["sqz_color"].to_numpy(dtype=int)
    wt1 = df["wt1"].to_numpy(dtype=float)
    wt2 = df["wt2"].to_numpy(dtype=float)

    extra_list = [str(x).strip().upper() for x in (config.extra_indicators or []) if x]
    extra_signals = compute_extra_indicator_signals(df, extra_list)
    close_series = pd.Series(closes)
    sma5 = close_series.rolling(5, min_periods=5).mean().to_numpy(dtype=float)
    sma50 = close_series.rolling(50, min_periods=50).mean().to_numpy(dtype=float)
    sma100 = close_series.rolling(100, min_periods=50).mean().to_numpy(dtype=float)
    sma200 = close_series.rolling(200, min_periods=120).mean().to_numpy(dtype=float)

    # Wilder ATR(14) for dynamic ATR Stop-Loss / Take-Profit
    prev_c = np.roll(closes, 1)
    prev_c[0] = closes[0]
    tr_arr = np.maximum(highs - lows, np.maximum(np.abs(highs - prev_c), np.abs(lows - prev_c)))
    atr14 = pd.Series(tr_arr).ewm(alpha=1.0 / 14.0, adjust=False).mean().to_numpy(dtype=float)

    # Optional Higher-Timeframe Trend Gate (strict zero-lookahead closed-bar alignment)
    htf_up_mask, htf_dn_mask = None, None
    htf_iv = str(getattr(config, "htf_trend_filter", "") or "").strip()
    if htf_iv:
        try:
            htf_up_mask, htf_dn_mask = _build_htf_trend_masks(raw_df, ts, htf_iv, htf_df=htf_df)
        except Exception:
            htf_up_mask, htf_dn_mask = None, None

    trade_dir = str(getattr(config, "trade_direction", "LONG") or "LONG").strip().upper()
    if trade_dir not in ("LONG", "SHORT", "BOTH"):
        trade_dir = "LONG"
    allow_long = trade_dir in ("LONG", "BOTH")
    allow_short = trade_dir in ("SHORT", "BOTH")
    eff_leverage = max(1.0, min(10.0, float(getattr(config, "leverage", 1.0) or 1.0)))
    atr_sl_mult = max(0.0, float(getattr(config, "atr_sl_mult", 0.0) or 0.0))
    atr_tp_mult = max(0.0, float(getattr(config, "atr_tp_mult", 0.0) or 0.0))
    funding_rate_8h = max(0.0, float(getattr(config, "funding_rate_8h", 0.0) or 0.0))

    # Optional VN-Index Market Regime Filter (VNINDEX > MA50, causal by bar date, VN stocks only)
    vni_bull_mask = None
    if getattr(config, "use_vni_regime", False) and not config.is_global:
        rmap = vni_regime_map
        if rmap is None:
            try:
                from data_provider import fetch_ohlcv as _fetch_ohlcv
                d_start = (pd.to_datetime(int(ts[0]), unit="ms") - pd.Timedelta(days=120)).strftime("%Y-%m-%d")
                d_end = pd.to_datetime(int(ts[-1]), unit="ms").strftime("%Y-%m-%d")
                vdf, _ = _fetch_ohlcv("VNINDEX", start_date=d_start, end_date=d_end, interval="1D")
                if vdf is not None and len(vdf) >= 35:
                    vc = vdf["close"].astype(float)
                    vdates = pd.to_datetime(vdf["timestamp"], unit="ms").dt.strftime("%Y-%m-%d")
                    vbull = (vc > vc.rolling(50, min_periods=30).mean()).fillna(True)
                    rmap = dict(zip(vdates, vbull))
            except Exception:
                rmap = None
        if rmap:
            is_intraday_vn = len(ts) > 1 and float(np.median(np.diff(ts))) < 86400_000
            if is_intraday_vn:
                # Avoid same-day 15:00 VN-Index close lookahead on intraday VN bars: use prior trading day's regime
                sorted_d = sorted(rmap.keys())
                shifted_rmap = {sorted_d[k]: (bool(rmap[sorted_d[k - 1]]) if k > 0 else True) for k in range(len(sorted_d))}
                bar_dates = pd.to_datetime(ts, unit="ms").strftime("%Y-%m-%d")
                vni_bull_mask = np.array([bool(shifted_rmap.get(d, True)) for d in bar_dates], dtype=bool)
            else:
                bar_dates = pd.to_datetime(ts, unit="ms").strftime("%Y-%m-%d")
                vni_bull_mask = np.array([bool(rmap.get(d, True)) for d in bar_dates], dtype=bool)

    # Optional 2-Stage Core-5 Momentum Gate (100% causal rolling window, zero lookahead)
    core5_gate_mask = None
    core5_win = int(getattr(config, "core5_gate_window", 0) or 0)
    if core5_win > 0:
        gate_missing = [k for k in ("BOLL", "SAR", "TSI") if k not in extra_signals]
        gate_extra = compute_extra_indicator_signals(df, gate_missing) if gate_missing else {}
        g_boll = extra_signals["BOLL"][0] if "BOLL" in extra_signals else gate_extra["BOLL"][0]
        g_sar = extra_signals["SAR"][0] if "SAR" in extra_signals else gate_extra["SAR"][0]
        g_tsi = extra_signals["TSI"][0] if "TSI" in extra_signals else gate_extra["TSI"][0]
        g_macd = ((df["cm_macd"] > df["cm_signal"]) & (df["cm_hist"] >= df["cm_hist"].shift(1))).fillna(False).to_numpy(dtype=bool)
        g_ww = (ww_wave == 1)
        core5_cnt = g_macd.astype(int) + g_ww.astype(int) + g_boll.astype(int) + g_sar.astype(int) + g_tsi.astype(int)
        core5_min = max(1, min(5, int(getattr(config, "core5_gate_min", 3) or 3)))
        core5_gate_mask = (
            pd.Series(core5_cnt >= core5_min)
            .rolling(core5_win, min_periods=1)
            .max()
            .fillna(0)
            .to_numpy(dtype=bool)
        )

    cash = float(config.initial_capital)
    shares: float = 0.0
    pos_side: int = 0          # 0 = Flat, 1 = LONG, -1 = SHORT
    locked_margin: float = 0.0
    entry_price = 0.0
    entry_bar = -1
    entry_ts = 0
    entry_fee = 0.0
    entry_atr = 0.0
    peak_price = 0.0           # Highest favorable price for LONG
    trough_price = 0.0         # Lowest favorable price for SHORT
    vn_be_locked = False       # V3.6 BE@+5% (+0.5%) lock for chandelier_2atr mode

    pending_open_side = 0      # 0 = none, 1 = open LONG, -1 = open SHORT
    pending_close = False
    pending_close_reason = ""
    wait_for_buy_reset = False
    wait_for_short_reset = False

    trades: List[Dict[str, Any]] = []
    equity_curve: List[Dict[str, Any]] = []

    needs_long_warmup = any(
        x in extra_list
        for x in ("STC", "WILLIAMS_VIX_FIX", "TSI", "TRIX", "AO", "ICHIMOKU", "MA", "HULL_SUITE", "TEMA", "DEMA", "KVO", "PMO", "CONNORS_RSI", "AC_OSC", "MASS_INDEX")
    )
    warmup = max(
        config.macd_slow + config.macd_signal,
        config.adx_length * 2,
        config.sqz_length + 5,
        52 if needs_long_warmup else 35,
    )
    min_hold_bars = 2 if (config.enforce_t_plus_2 and not config.is_global) else 0
    med_close = float(np.nanmedian(closes)) if n > 0 else 1000.0
    if config.is_global:
        price_dec = 8 if med_close < 0.001 else (6 if med_close < 0.1 else (4 if med_close < 20.0 else 2))
    else:
        price_dec = 2 if med_close < 5000.0 else 0
    money_dec = 2 if config.is_global else 0

    fixed_price_scale = 1.0 if config.is_global else (1000.0 if med_close < 500.0 else 1.0)

    def _price_scale(p: float) -> float:
        return fixed_price_scale

    def _mtm_equity(close_px: float) -> float:
        if shares <= 0 or pos_side == 0:
            return cash
        sc = _price_scale(close_px)
        if pos_side == 1 and eff_leverage == 1.0 and locked_margin == 0.0:
            return cash + shares * close_px * sc
        unreal = shares * sc * ((close_px - entry_price) if pos_side == 1 else (entry_price - close_px))
        return max(0.0, cash + locked_margin + unreal)

    def _execute_open(bar_idx: int, raw_price: float, side: int):
        nonlocal cash, shares, pos_side, locked_margin, entry_price, entry_bar, entry_ts, entry_fee, entry_atr, peak_price, trough_price, vn_be_locked
        if cash <= 0 or raw_price <= 0:
            return
        exec_price = raw_price * (1.0 + config.slippage_rate) if side == 1 else raw_price * (1.0 - config.slippage_rate)
        if exec_price <= 0:
            return
        scale = _price_scale(raw_price)
        prev_a = atr14[bar_idx - 1] if (bar_idx > 0 and np.isfinite(atr14[bar_idx - 1])) else raw_price * 0.02

        if side == 1 and eff_leverage == 1.0:
            # Exact legacy LONG accounting (100% bit-identical to VN & Rust WASM!)
            cost_per_unit = (exec_price * scale) * (1.0 + config.buy_fee_rate)
            if cost_per_unit <= 0:
                return
            if config.is_global or config.lot_size <= 0:
                qty = round((cash / cost_per_unit) * 0.999999, 6)
            else:
                max_lots = int(cash // (cost_per_unit * config.lot_size))
                qty = float(max_lots * config.lot_size)
            if qty <= 0:
                return
            gross = qty * (exec_price * scale)
            fee = gross * config.buy_fee_rate
            cash -= (gross + fee)
            locked_margin = 0.0
        else:
            # 2-Way Short / Leveraged Futures Isolated Margin accounting
            notional_budget = cash * eff_leverage
            denom = (exec_price * scale) * (1.0 + config.buy_fee_rate * eff_leverage)
            if denom <= 0:
                return
            if config.is_global or config.lot_size <= 0:
                qty = round((notional_budget / denom) * 0.999999, 6)
            else:
                max_lots = int(notional_budget // (denom * config.lot_size))
                qty = float(max_lots * config.lot_size)
            if qty <= 0:
                return
            gross = qty * (exec_price * scale)
            fee = gross * config.buy_fee_rate
            margin_used = gross / eff_leverage
            if margin_used + fee > cash:
                margin_used = max(0.0, cash - fee)
            cash -= (margin_used + fee)
            locked_margin = margin_used

        shares = qty
        pos_side = side
        entry_price = exec_price
        entry_bar = bar_idx
        entry_ts = int(ts[bar_idx])
        entry_fee = fee
        entry_atr = float(prev_a)
        peak_price = exec_price
        trough_price = exec_price
        vn_be_locked = False

    def _execute_close(bar_idx: int, raw_price: float, reason: str):
        nonlocal cash, shares, pos_side, locked_margin, entry_price, entry_bar, entry_ts, entry_fee, entry_atr, peak_price, trough_price, vn_be_locked
        if shares <= 0 or pos_side == 0:
            return
        exec_price = raw_price * (1.0 - config.slippage_rate) if pos_side == 1 else raw_price * (1.0 + config.slippage_rate)
        scale = _price_scale(raw_price)
        entry_notional = shares * (entry_price * scale)
        exit_notional = shares * (exec_price * scale)
        exit_fee = exit_notional * config.sell_fee_rate
        sell_tax = exit_notional * (0.0 if config.is_global else config.sell_tax_rate)

        funding_cost = 0.0
        if funding_rate_8h > 0 and config.is_global:
            hold_hours = max(1.0, (int(ts[bar_idx]) - entry_ts) / 3_600_000.0)
            funding_cost = entry_notional * (hold_hours / 8.0) * funding_rate_8h

        if pos_side == 1 and eff_leverage == 1.0 and locked_margin == 0.0:
            net_proceeds = exit_notional - exit_fee - sell_tax - funding_cost
            buy_cost = entry_notional + entry_fee
            net_pnl = net_proceeds - buy_cost
            pnl_pct = (net_pnl / buy_cost) * 100.0 if buy_cost > 0 else 0.0
            cash += max(0.0, net_proceeds)
        else:
            gross_pnl = (exit_notional - entry_notional) if pos_side == 1 else (entry_notional - exit_notional)
            net_pnl = gross_pnl - entry_fee - exit_fee - sell_tax - funding_cost
            margin_basis = locked_margin + entry_fee
            if locked_margin + (gross_pnl - exit_fee - sell_tax - funding_cost) <= 0.0:
                # Isolated margin liquidation cap
                net_pnl = -margin_basis
                cash_return = 0.0
                reason = f"{reason} (Liquidation)"
            else:
                cash_return = locked_margin + gross_pnl - exit_fee - sell_tax - funding_cost
            pnl_pct = (net_pnl / margin_basis) * 100.0 if margin_basis > 0 else 0.0
            cash += max(0.0, cash_return)

        trades.append({
            "side": "LONG" if pos_side == 1 else "SHORT",
            "entry_time": entry_ts,
            "exit_time": int(ts[bar_idx]),
            "entry_date": pd.to_datetime(entry_ts, unit="ms").strftime("%Y-%m-%d %H:%M" if config.is_global else "%Y-%m-%d"),
            "exit_date": pd.to_datetime(int(ts[bar_idx]), unit="ms").strftime("%Y-%m-%d %H:%M" if config.is_global else "%Y-%m-%d"),
            "shares": round(shares, 4) if config.is_global else int(shares),
            "entry_price": round(entry_price, price_dec),
            "exit_price": round(exec_price, price_dec),
            "fees_and_tax": round(entry_fee + exit_fee + sell_tax + funding_cost, money_dec),
            "net_pnl": round(net_pnl, money_dec),
            "pnl_pct": round(pnl_pct, 2),
            "holding_bars": int(bar_idx - entry_bar),
            "exit_reason": reason,
        })
        shares = 0.0
        pos_side = 0
        locked_margin = 0.0
        entry_price = 0.0
        entry_bar = -1
        entry_ts = 0
        entry_fee = 0.0
        entry_atr = 0.0
        peak_price = 0.0
        trough_price = 0.0
        vn_be_locked = False

    for i in range(n):
        # 1. Execute pending orders from previous bar close at TODAY'S OPEN (zero lookahead!)
        if config.execution_mode == "next_open":
            if pending_close and shares > 0 and (i - entry_bar) >= min_hold_bars:
                _execute_close(i, opens[i], pending_close_reason)
                pending_close = False
                pending_close_reason = ""
            elif pending_open_side != 0 and shares == 0:
                _execute_open(i, opens[i], pending_open_side)
                pending_open_side = 0

        # 2. Check Liquidation, Stop-Loss / Trailing Stop / Take-Profit if holding & eligible to sell (T+2.5)
        if shares > 0 and pos_side == 1 and eff_leverage > 1.0:
            liq_px = entry_price * (1.0 - 1.0 / eff_leverage)
            if lows[i] <= liq_px:
                _execute_close(i, min(opens[i], liq_px), "Liquidation (Cháy ký quỹ)")
                pending_close = False
                wait_for_buy_reset = True
        elif shares > 0 and pos_side == -1:
            liq_px = entry_price * (1.0 + 1.0 / eff_leverage)
            if highs[i] >= liq_px:
                _execute_close(i, max(opens[i], liq_px), "Liquidation Short (Cháy ký quỹ)")
                pending_close = False
                wait_for_short_reset = True

        if shares > 0 and pos_side == 1:
            can_sell_now = (i - entry_bar) >= min_hold_bars
            can_queue_next = (i - entry_bar + 1) >= min_hold_bars
            if config.exit_mode == "chandelier_2atr":
                # V3.6 VN Sniper Exit: Peak High + BE@+5% (+0.5%) + Chandelier 2.0xATR + Close SL -7% (No TP cap)
                if highs[i] > peak_price:
                    peak_price = highs[i]
                ch_elig = can_sell_now if config.execution_mode == "same_close" else can_queue_next
                if ch_elig:
                    if closes[i] >= entry_price * 1.05:
                        vn_be_locked = True
                    base_sl = entry_price * (1.0 - (config.stop_loss_pct if config.stop_loss_pct > 0 else 0.07))
                    be_sl = (entry_price * 1.005) if vn_be_locked else 0.0
                    cur_a = float(atr14[i]) if (np.isfinite(atr14[i]) and atr14[i] > 0) else entry_atr
                    chand_sl = (peak_price - 2.0 * cur_a) if cur_a > 0 else 0.0
                    eff_sl = max(base_sl, be_sl, chand_sl)
                    if closes[i] <= eff_sl:
                        if chand_sl >= max(base_sl, be_sl):
                            reason_lbl = "Chandelier 2.0×ATR (Gồng sóng V3.6)"
                        elif vn_be_locked and be_sl >= base_sl:
                            reason_lbl = "Hòa vốn BE (+0.5%)"
                        else:
                            reason_lbl = "Stop Loss đóng cửa (-7%)"
                        if config.execution_mode == "same_close":
                            _execute_close(i, closes[i], reason_lbl)
                            pending_close = False
                        else:
                            pending_close = True
                            pending_close_reason = reason_lbl
                        wait_for_buy_reset = True
            else:
                cur_peak_ref = closes[i] if config.sl_on_close else highs[i]
                if cur_peak_ref > peak_price:
                    peak_price = cur_peak_ref

                if can_sell_now or (config.sl_on_close and config.execution_mode == "next_open" and can_queue_next):
                    if atr_sl_mult > 0 and entry_atr > 0:
                        sl_price = max(0.0, entry_price - atr_sl_mult * entry_atr)
                    else:
                        sl_price = entry_price * (1.0 - config.stop_loss_pct) if config.stop_loss_pct > 0 else 0.0

                    is_trailing_active = False
                    if config.trailing_stop_pct > 0 and peak_price >= entry_price * 1.06:
                        trail_sl = max(entry_price * 1.01, peak_price * (1.0 - config.trailing_stop_pct))
                        if trail_sl > sl_price:
                            sl_price = trail_sl
                            is_trailing_active = True

                    if atr_tp_mult > 0 and entry_atr > 0:
                        tp_price = entry_price + atr_tp_mult * entry_atr
                    else:
                        tp_price = entry_price * (1.0 + config.take_profit_pct) if config.take_profit_pct > 0 else float("inf")

                    # Disaster Hard Stop (4x ATR intrabar) when using Close-SL on leveraged/global ATR mode
                    dis_sl = max(0.0, entry_price - 4.0 * entry_atr) if (config.sl_on_close and atr_sl_mult > 0 and config.is_global and entry_atr > 0) else 0.0
                    stop_check_price = closes[i] if config.sl_on_close else lows[i]

                    if can_sell_now and dis_sl > 0 and lows[i] <= dis_sl:
                        _execute_close(i, min(opens[i], dis_sl), "Disaster Hard SL (4×ATR)")
                        pending_close = False
                        wait_for_buy_reset = True
                    elif sl_price > 0 and stop_check_price <= sl_price:
                        reason_lbl = "Trailing Stop (Bảo vệ lãi)" if is_trailing_active else "Stop Loss"
                        if config.sl_on_close and config.execution_mode == "next_open":
                            pending_close = True
                            pending_close_reason = reason_lbl
                            wait_for_buy_reset = True
                        elif can_sell_now:
                            _execute_close(i, closes[i] if config.sl_on_close else min(opens[i], sl_price), reason_lbl)
                            pending_close = False
                            wait_for_buy_reset = True
                    elif can_sell_now and tp_price < float("inf") and highs[i] >= tp_price:
                        _execute_close(i, max(opens[i], tp_price), "Take Profit")
                        pending_close = False
                        wait_for_buy_reset = True

        elif shares > 0 and pos_side == -1:
            can_sell_now = (i - entry_bar) >= min_hold_bars
            can_queue_next = (i - entry_bar + 1) >= min_hold_bars
            if config.exit_mode == "chandelier_2atr":
                if lows[i] < trough_price:
                    trough_price = lows[i]
                ch_elig = can_sell_now if config.execution_mode == "same_close" else can_queue_next
                if ch_elig:
                    if closes[i] <= entry_price * 0.95:
                        vn_be_locked = True
                    base_sl = entry_price * (1.0 + (config.stop_loss_pct if config.stop_loss_pct > 0 else 0.07))
                    be_sl = (entry_price * 0.995) if vn_be_locked else float("inf")
                    cur_a = float(atr14[i]) if (np.isfinite(atr14[i]) and atr14[i] > 0) else entry_atr
                    chand_sl = (trough_price + 2.0 * cur_a) if cur_a > 0 else float("inf")
                    eff_sl = min(base_sl, be_sl, chand_sl)
                    if closes[i] >= eff_sl:
                        if chand_sl <= min(base_sl, be_sl):
                            reason_lbl = "Chandelier 2.0×ATR Short"
                        elif vn_be_locked and be_sl <= base_sl:
                            reason_lbl = "Hòa vốn BE Short (+0.5%)"
                        else:
                            reason_lbl = "Stop Loss Short đóng cửa"
                        if config.execution_mode == "same_close":
                            _execute_close(i, closes[i], reason_lbl)
                            pending_close = False
                        else:
                            pending_close = True
                            pending_close_reason = reason_lbl
                        wait_for_short_reset = True
            else:
                cur_trough_ref = closes[i] if config.sl_on_close else lows[i]
                if cur_trough_ref < trough_price:
                    trough_price = cur_trough_ref

                if can_sell_now or (config.sl_on_close and config.execution_mode == "next_open" and can_queue_next):
                    if atr_sl_mult > 0 and entry_atr > 0:
                        sl_price = entry_price + atr_sl_mult * entry_atr
                    else:
                        sl_price = entry_price * (1.0 + config.stop_loss_pct) if config.stop_loss_pct > 0 else float("inf")

                    is_trailing_active = False
                    if config.trailing_stop_pct > 0 and trough_price <= entry_price * 0.94:
                        trail_sl = min(entry_price * 0.99, trough_price * (1.0 + config.trailing_stop_pct))
                        if trail_sl < sl_price:
                            sl_price = trail_sl
                            is_trailing_active = True

                    if atr_tp_mult > 0 and entry_atr > 0:
                        tp_price = max(0.0, entry_price - atr_tp_mult * entry_atr)
                    else:
                        tp_price = entry_price * (1.0 - config.take_profit_pct) if config.take_profit_pct > 0 else 0.0

                    dis_sl = (entry_price + 4.0 * entry_atr) if (config.sl_on_close and atr_sl_mult > 0 and config.is_global and entry_atr > 0) else float("inf")
                    stop_check_price = closes[i] if config.sl_on_close else highs[i]

                    if can_sell_now and dis_sl < float("inf") and highs[i] >= dis_sl:
                        _execute_close(i, max(opens[i], dis_sl), "Disaster Hard SL (4×ATR)")
                        pending_close = False
                        wait_for_short_reset = True
                    elif sl_price < float("inf") and stop_check_price >= sl_price:
                        reason_lbl = "Trailing Stop Short" if is_trailing_active else "Stop Loss Short"
                        if config.sl_on_close and config.execution_mode == "next_open":
                            pending_close = True
                            pending_close_reason = reason_lbl
                            wait_for_short_reset = True
                        elif can_sell_now:
                            _execute_close(i, closes[i] if config.sl_on_close else max(opens[i], sl_price), reason_lbl)
                            pending_close = False
                            wait_for_short_reset = True
                    elif can_sell_now and tp_price > 0.0 and lows[i] <= tp_price:
                        _execute_close(i, min(opens[i], tp_price), "Take Profit Short")
                        pending_close = False
                        wait_for_short_reset = True

        # 3. Record end-of-bar equity
        mtm_equity = _mtm_equity(closes[i])
        equity_curve.append({
            "timestamp": int(ts[i]),
            "date": pd.to_datetime(int(ts[i]), unit="ms").strftime("%Y-%m-%d"),
            "equity": round(mtm_equity, money_dec),
            "close": round(float(closes[i]), price_dec),
        })

        # 4. Evaluate indicator signals at bar i close (only after warmup)
        if i < warmup:
            continue
        if np.isnan(cm_macd[i]) or np.isnan(cm_signal[i]) or np.isnan(adx[i]):
            continue

        # Entry conditions
        cond_macd_bull = (cm_macd[i] > cm_signal[i]) and (cm_hist[i] >= cm_hist[i - 1])
        cond_adx_bull = (di_plus[i] > di_minus[i]) and (adx[i] >= config.adx_threshold)
        cond_ww_bull = (ww_wave[i] == 1)
        cond_st_bull = (st_trend[i] == 1)
        cond_sqz_bull = (sqz_mom[i] > 0) and (sqz_color[i] == 1)
        cond_wt_bull = (wt1[i] > wt2[i]) and (wt1[i] <= 0)

        active_bulls: List[bool] = []
        if config.use_supertrend:
            active_bulls.append(bool(cond_st_bull))
        if config.use_squeeze:
            active_bulls.append(bool(cond_sqz_bull))
        if config.use_wavetrend:
            active_bulls.append(bool(cond_wt_bull))
        if config.use_macd:
            active_bulls.append(bool(cond_macd_bull))
        if config.use_adx:
            active_bulls.append(bool(cond_adx_bull))
        if config.use_weis_wave:
            active_bulls.append(bool(cond_ww_bull))

        for name in extra_list:
            sig_pair = extra_signals.get(name)
            if sig_pair is not None:
                active_bulls.append(bool(sig_pair[0][i]))

        if not active_bulls:
            buy_signal = False
        elif str(config.combine_mode).upper() == "OR":
            buy_signal = any(active_bulls)
        elif str(config.combine_mode).upper() == "MAJORITY":
            # Consensus voting: >= 4/5 for 5 indicators, >= 3/4 for 4, >= 2/3 for 3, >= 2/2 for 2
            req_cnt = max(1, (len(active_bulls) * 2 + 2) // 3)
            buy_signal = sum(1 for b in active_bulls if b) >= req_cnt
        else:
            buy_signal = all(active_bulls)

        if buy_signal and config.use_ma100_filter:
            if np.isnan(sma100[i]) or closes[i] <= sma100[i]:
                buy_signal = False

        if buy_signal and getattr(config, "use_golden_cross", False):
            if np.isnan(sma200[i]) or np.isnan(sma50[i]) or closes[i] <= sma200[i] or sma50[i] <= sma200[i]:
                buy_signal = False

        if buy_signal and vni_bull_mask is not None and not bool(vni_bull_mask[i]):
            buy_signal = False

        if buy_signal and core5_gate_mask is not None and not bool(core5_gate_mask[i]):
            buy_signal = False

        if buy_signal and htf_up_mask is not None and not bool(htf_up_mask[i]):
            buy_signal = False

        # Never enter a SuperTrend-exit strategy while SuperTrend itself is bearish (prevents 1-bar whipsaw)
        if buy_signal and config.exit_mode == "supertrend" and config.use_supertrend and not cond_st_bull:
            buy_signal = False

        if not allow_long:
            buy_signal = False

        # Exit conditions (STRICTLY from indicators the user actually enabled!)
        macd_bear = cm_macd[i] < cm_signal[i]
        di_bear = di_minus[i] > di_plus[i]
        adx_bear_entry = (di_minus[i] > di_plus[i]) and (adx[i] >= config.adx_threshold)
        ww_bear = ww_wave[i] == -1
        st_bear = st_trend[i] == -1
        sqz_bear = (sqz_mom[i] < 0) or (sqz_color[i] == 2 and i > 0 and sqz_color[i - 1] == 2 and sqz_mom[i] > 0)
        wt_bear = (wt1[i] < wt2[i]) and (wt1[i] >= 40)

        active_bears: List[str] = []
        active_short_conds: List[bool] = []
        if config.use_supertrend:
            active_short_conds.append(bool(st_bear))
            if st_bear:
                active_bears.append("SuperTrend Bearish")
        if config.use_squeeze:
            active_short_conds.append(bool(sqz_bear))
            if sqz_bear:
                active_bears.append("Squeeze Bearish")
        if config.use_wavetrend:
            active_short_conds.append(bool(wt_bear))
            if wt_bear:
                active_bears.append("WaveTrend Bearish")
        if config.use_macd:
            active_short_conds.append(bool(macd_bear and (cm_hist[i] <= cm_hist[i - 1])))
            if macd_bear:
                active_bears.append("MACD Bearish")
        if config.use_adx:
            active_short_conds.append(bool(adx_bear_entry))
            if di_bear:
                active_bears.append("DI- > DI+")
        if config.use_weis_wave:
            active_short_conds.append(bool(ww_bear))
            if ww_bear:
                active_bears.append("Weis Wave Down")

        extra_bear_hits: List[str] = []
        for name in extra_list:
            sig_pair = extra_signals.get(name)
            if sig_pair is not None:
                is_b = bool(sig_pair[1][i])
                active_short_conds.append(is_b)
                if is_b:
                    extra_bear_hits.append(f"{name} Bearish")
                    active_bears.append(f"{name} Bearish")
        extra_bear_hit = extra_bear_hits[0] if extra_bear_hits else None

        # Symmetric SHORT Entry Signal (only evaluated when allow_short is True)
        short_signal = False
        if allow_short and active_short_conds:
            if str(config.combine_mode).upper() == "OR":
                short_signal = any(active_short_conds)
            elif str(config.combine_mode).upper() == "MAJORITY":
                req_cnt_s = max(1, (len(active_short_conds) * 2 + 2) // 3)
                short_signal = sum(1 for b in active_short_conds if b) >= req_cnt_s
            else:
                short_signal = all(active_short_conds)

            if short_signal and config.use_ma100_filter:
                if np.isnan(sma100[i]) or closes[i] >= sma100[i]:
                    short_signal = False
            if short_signal and getattr(config, "use_golden_cross", False):
                # Mirror Death Cross for Short: Close < MA200 and MA50 < MA200
                if np.isnan(sma200[i]) or np.isnan(sma50[i]) or closes[i] >= sma200[i] or sma50[i] >= sma200[i]:
                    short_signal = False
            if short_signal and htf_dn_mask is not None and not bool(htf_dn_mask[i]):
                short_signal = False
            if short_signal and config.exit_mode == "supertrend" and config.use_supertrend and not st_bear:
                short_signal = False

        total_active_inds = len(active_bulls)
        consensus_needed = max(1, (total_active_inds + 1) // 2)  # >= 50% majority for multi-indicator strategies

        has_core_trend = config.use_macd or config.use_adx or config.use_supertrend or config.use_squeeze or config.use_wavetrend
        pullback_osc_exit = None
        pullback_short_exit = None
        for osc_name in ("WR", "CCI", "CONNORS_RSI", "ZSCORE"):
            if osc_name in extra_list:
                sp = extra_signals.get(osc_name)
                if sp is not None:
                    if bool(sp[1][i]):
                        pullback_osc_exit = f"{osc_name} Hồi phục (Chốt lời)"
                    if bool(sp[0][i]):
                        pullback_short_exit = f"{osc_name} Quá bán (Chốt lời Short)"
                    if pullback_osc_exit and pullback_short_exit:
                        break
        if "RSI2" in extra_list and not np.isnan(sma5[i]):
            if closes[i] > sma5[i] and not pullback_osc_exit:
                pullback_osc_exit = "RSI2 Hồi vượt SMA5 (Chốt lời)"
            if closes[i] < sma5[i] and not pullback_short_exit:
                pullback_short_exit = "RSI2 Giảm dưới SMA5 (Chốt lời Short)"

        sell_signal = False
        sell_reason = ""
        if config.exit_mode == "sma5_rebound":
            if not np.isnan(sma5[i]) and closes[i] > sma5[i]:
                sell_signal, sell_reason = True, "Chốt nhanh hồi trên SMA(5)"
        elif config.exit_mode == "pullback_rebound":
            if pullback_osc_exit:
                sell_signal, sell_reason = True, pullback_osc_exit
        elif config.exit_mode in ("selected_bearish", "consensus") or (extra_list and not has_core_trend and config.exit_mode == "macd_or_di"):
            if pullback_osc_exit:
                sell_signal, sell_reason = True, pullback_osc_exit
            elif len(active_bears) >= consensus_needed:
                sell_signal = True
                sell_reason = " + ".join(active_bears[:2])
        elif config.exit_mode == "supertrend":
            if st_bear:
                sell_signal, sell_reason = True, "SuperTrend Bearish (Đảo chiều)"
        elif config.exit_mode == "squeeze":
            if sqz_bear:
                sell_signal, sell_reason = True, "Squeeze Momentum Bearish (Suy yếu)"
            elif config.use_macd and macd_bear:
                sell_signal, sell_reason = True, "MACD Bearish Cross"
        elif config.exit_mode == "wavetrend":
            if wt_bear:
                sell_signal, sell_reason = True, "WaveTrend Death Cross (Quá mua)"
            elif config.use_macd and macd_bear:
                sell_signal, sell_reason = True, "MACD Bearish Cross"
        elif config.exit_mode == "macd_cross":
            if macd_bear:
                sell_signal, sell_reason = True, "MACD Bearish Cross"
        elif config.exit_mode == "any_bearish":
            if active_bears:
                sell_signal, sell_reason = True, active_bears[0]
        else:  # macd_or_di (balanced consensus default: only enabled indicators, majority when >= 3 active)
            if total_active_inds >= 3:
                if len(active_bears) >= consensus_needed:
                    sell_signal = True
                    sell_reason = " + ".join(active_bears[:2])
            elif total_active_inds == 2:
                # Exit on primary trend break or both bearish
                if (config.use_supertrend and st_bear) or (config.use_macd and macd_bear) or (config.use_adx and di_bear) or len(active_bears) >= 2:
                    sell_signal = True
                    sell_reason = " + ".join(active_bears[:2]) if active_bears else "Trend Bearish"
            elif active_bears:
                sell_signal, sell_reason = True, active_bears[0]

        # Symmetric SHORT Exit Signal
        short_exit_signal = False
        short_exit_reason = ""
        if pos_side == -1:
            if config.exit_mode == "sma5_rebound":
                if not np.isnan(sma5[i]) and closes[i] < sma5[i]:
                    short_exit_signal, short_exit_reason = True, "Chốt nhanh giảm dưới SMA(5)"
            elif config.exit_mode == "pullback_rebound":
                if pullback_short_exit:
                    short_exit_signal, short_exit_reason = True, pullback_short_exit
            elif config.exit_mode == "supertrend":
                if cond_st_bull:
                    short_exit_signal, short_exit_reason = True, "SuperTrend Bullish (Đảo chiều)"
            elif config.exit_mode == "macd_cross":
                if cm_macd[i] > cm_signal[i]:
                    short_exit_signal, short_exit_reason = True, "MACD Bullish Cross"
            elif config.exit_mode == "any_bearish":
                if any(active_bulls):
                    short_exit_signal, short_exit_reason = True, "Đảo chiều Tăng (Cover Short)"
            elif config.exit_mode in ("atr_only", "chandelier_2atr"):
                pass  # Pure ATR / Chandelier SL / TP exit
            else:
                if pullback_short_exit:
                    short_exit_signal, short_exit_reason = True, pullback_short_exit
                elif sum(1 for b in active_bulls if b) >= consensus_needed:
                    short_exit_signal, short_exit_reason = True, "Đồng thuận Đảo chiều Tăng (Cover)"

        if config.exit_mode in ("atr_only", "chandelier_2atr"):
            sell_signal = False
            sell_reason = ""

        if wait_for_buy_reset and not buy_signal:
            wait_for_buy_reset = False
        if wait_for_short_reset and not short_signal:
            wait_for_short_reset = False

        if shares == 0:
            if buy_signal and not wait_for_buy_reset:
                if config.execution_mode == "same_close":
                    _execute_open(i, closes[i], 1)
                    equity_curve[-1]["equity"] = round(_mtm_equity(closes[i]), money_dec)
                else:
                    pending_open_side = 1
                    pending_close = False
            elif short_signal and not wait_for_short_reset:
                if config.execution_mode == "same_close":
                    _execute_open(i, closes[i], -1)
                    equity_curve[-1]["equity"] = round(_mtm_equity(closes[i]), money_dec)
                else:
                    pending_open_side = -1
                    pending_close = False
        elif pos_side == 1 and sell_signal:
            if config.execution_mode == "same_close":
                if (i - entry_bar) >= min_hold_bars:
                    _execute_close(i, closes[i], sell_reason)
                    equity_curve[-1]["equity"] = round(_mtm_equity(closes[i]), money_dec)
            elif (not pending_close) and (i - entry_bar + 1) >= min_hold_bars:
                pending_close = True
                pending_close_reason = sell_reason
                pending_open_side = 0
        elif pos_side == -1 and short_exit_signal:
            if config.execution_mode == "same_close":
                if (i - entry_bar) >= min_hold_bars:
                    _execute_close(i, closes[i], short_exit_reason)
                    equity_curve[-1]["equity"] = round(_mtm_equity(closes[i]), money_dec)
            elif (not pending_close) and (i - entry_bar + 1) >= min_hold_bars:
                pending_close = True
                pending_close_reason = short_exit_reason
                pending_open_side = 0

    # Open position summary at last bar close
    open_position = None
    if shares > 0 and pos_side != 0:
        last_scale = _price_scale(closes[-1])
        unreal = shares * last_scale * ((closes[-1] - entry_price) if pos_side == 1 else (entry_price - closes[-1])) - entry_fee
        open_position = {
            "side": "LONG" if pos_side == 1 else "SHORT",
            "entry_date": pd.to_datetime(entry_ts, unit="ms").strftime("%Y-%m-%d %H:%M" if config.is_global else "%Y-%m-%d"),
            "shares": round(shares, 4) if config.is_global else int(shares),
            "entry_price": round(entry_price, price_dec),
            "current_price": round(float(closes[-1]), price_dec),
            "unrealized_pnl": round(unreal, money_dec),
        }

    # Performance Metrics
    eq_series = pd.Series([e["equity"] for e in equity_curve], dtype=float)
    final_equity = float(eq_series.iloc[-1])
    net_profit = final_equity - config.initial_capital
    total_return_pct = (net_profit / config.initial_capital) * 100.0

    # Buy & Hold Benchmark (from warmup bar to end)
    bh_start = closes[warmup] if warmup < n else closes[0]
    bh_end = closes[-1]
    buy_hold_return_pct = ((bh_end - bh_start) / bh_start) * 100.0 if bh_start > 0 else 0.0

    def _safe_num(val: float, dec: int = 2, default: float = 0.0) -> float:
        try:
            f = float(val)
            return round(f, dec) if math.isfinite(f) else round(float(default), dec)
        except Exception:
            return round(float(default), dec)

    # Max Drawdown (guard 0.0 peak -> never NaN)
    rolling_max = eq_series.cummax().replace(0.0, np.nan)
    drawdowns = (eq_series - rolling_max) / rolling_max
    max_drawdown_pct = abs(float(drawdowns.min())) * 100.0 if drawdowns.notna().any() else 0.0

    # CAGR (guard OverflowError / inf on short high-return runs)
    days_elapsed = max(1.0, (ts[-1] - ts[0]) / (1000.0 * 86400.0))
    years = days_elapsed / 365.25
    try:
        if years > 0.05 and final_equity > 0 and config.initial_capital > 0:
            ratio = final_equity / config.initial_capital
            cagr_raw = (math.exp(math.log(ratio) / years) - 1.0) * 100.0
            cagr_pct = cagr_raw if math.isfinite(cagr_raw) else total_return_pct
        else:
            cagr_pct = total_return_pct
    except (OverflowError, ValueError):
        cagr_pct = total_return_pct

    # Annualized Sharpe Ratio (Rf = 0; dynamically scaled by actual bar cadence & 24/7 vs 252 trading-day calendar!)
    daily_ret = eq_series.pct_change().replace([np.inf, -np.inf], np.nan).dropna()
    sharpe = 0.0
    if len(daily_ret) > 1:
        ret_std = float(daily_ret.std())
        if math.isfinite(ret_std) and ret_std > 0:
            ts_slice = ts[warmup:] if len(ts) > warmup else ts
            # Detect true 24/7 calendar (Crypto) vs 5-day global markets (US Stocks / Gold / Forex) from UTC weekdays
            days_per_year = 252.0
            if config.is_global and len(ts_slice) >= 5:
                wknd_cnt = int(np.sum((((ts_slice // 86_400_000) + 3) % 7) >= 5))
                if (wknd_cnt / float(len(ts_slice))) >= 0.05:
                    days_per_year = 365.0
            ann_bars = days_per_year
            if len(ts_slice) >= 3:
                diffs_ms = np.diff(ts_slice)
                pos_diffs = diffs_ms[diffs_ms > 0]
                if len(pos_diffs) > 0:
                    med_days = float(np.median(pos_diffs)) / 86_400_000.0
                    if med_days > 0:
                        if med_days < 0.8:
                            bars_per_day = min(1440.0, 1.0 / med_days)
                            ann_bars = days_per_year * bars_per_day
                        elif med_days >= 5.0:
                            ann_bars = max(12.0, 365.25 / med_days)
                        else:
                            ann_bars = days_per_year
            sharpe_raw = float((daily_ret.mean() / ret_std) * math.sqrt(ann_bars))
            if math.isfinite(sharpe_raw):
                sharpe = sharpe_raw

    # Trade stats
    total_trades = len(trades)
    wins = [t for t in trades if t["net_pnl"] > 0]
    losses = [t for t in trades if t["net_pnl"] <= 0]
    win_rate_pct = (len(wins) / total_trades * 100.0) if total_trades > 0 else 0.0
    gross_profit = sum(t["net_pnl"] for t in wins)
    gross_loss = abs(sum(t["net_pnl"] for t in losses))
    profit_factor = (gross_profit / gross_loss) if gross_loss > 0 else (99.99 if gross_profit > 0 else 0.0)
    avg_win_pct = float(np.mean([t["pnl_pct"] for t in wins])) if wins else 0.0
    avg_loss_pct = float(np.mean([t["pnl_pct"] for t in losses])) if losses else 0.0

    # Long vs Short Breakdown
    def _side_stats(side_label: str):
        sub = [t for t in trades if t.get("side", "LONG") == side_label]
        if not sub:
            return 0, 0.0, 0.0, 0.0
        sw = [t for t in sub if t["net_pnl"] > 0]
        sl_ = [t for t in sub if t["net_pnl"] <= 0]
        sgp = sum(t["net_pnl"] for t in sw)
        sgl = abs(sum(t["net_pnl"] for t in sl_))
        spf = (sgp / sgl) if sgl > 0 else (99.99 if sgp > 0 else 0.0)
        return len(sub), round(len(sw) / len(sub) * 100.0, 2), round(spf, 2), round(sum(t["net_pnl"] for t in sub), money_dec)

    l_cnt, l_wr, l_pf, l_pnl = _side_stats("LONG")
    s_cnt, s_wr, s_pf, s_pnl = _side_stats("SHORT")

    return {
        "config": asdict(config),
        "currency": config.currency,
        "is_global": config.is_global,
        "metrics": {
            "initial_capital": _safe_num(config.initial_capital, money_dec),
            "final_equity": _safe_num(final_equity, money_dec),
            "net_profit": _safe_num(net_profit, money_dec),
            "total_return_pct": _safe_num(total_return_pct, 2),
            "buy_hold_return_pct": _safe_num(buy_hold_return_pct, 2),
            "cagr_pct": _safe_num(cagr_pct, 2),
            "max_drawdown_pct": _safe_num(max_drawdown_pct, 2),
            "sharpe_ratio": _safe_num(sharpe, 2),
            "total_trades": total_trades,
            "win_rate_pct": _safe_num(win_rate_pct, 2),
            "profit_factor": _safe_num(profit_factor, 2),
            "avg_win_pct": _safe_num(avg_win_pct, 2),
            "avg_loss_pct": _safe_num(avg_loss_pct, 2),
            "trade_direction": trade_dir,
            "htf_trend_filter": htf_iv or None,
            "leverage": eff_leverage,
            "long_trades": l_cnt,
            "long_win_rate_pct": l_wr,
            "long_profit_factor": l_pf,
            "long_pnl": l_pnl,
            "short_trades": s_cnt,
            "short_win_rate_pct": s_wr,
            "short_profit_factor": s_pf,
            "short_pnl": s_pnl,
        },
        "open_position": open_position,
        "trades": trades,
        "equity_curve": equity_curve,
    }
