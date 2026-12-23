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
    use_golden_cross: bool = False          # True = chỉ mua khi Giá > MA200 và MA50 > MA200 (Golden Cross dài hạn)
    use_vni_regime: bool = False            # True = chỉ mua CP VN khi VN-Index > MA50 (thuận pha thị trường chung)
    core5_gate_window: int = 0              # >0: Lọc kép 2 tầng — yêu cầu bộ 5 chỉ báo (BOLL, SAR, MACD, WW, TSI) đạt ≥4/5 trong N phiên gần nhất (VD: 20)


def run_backtest(
    raw_df: pd.DataFrame,
    config: BacktestConfig,
    vni_regime_map: Optional[Dict[str, bool]] = None,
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
        core5_gate_mask = (
            pd.Series(core5_cnt >= 4)
            .rolling(core5_win, min_periods=1)
            .max()
            .fillna(0)
            .to_numpy(dtype=bool)
        )

    cash = float(config.initial_capital)
    shares: float = 0.0
    entry_price = 0.0
    entry_bar = -1
    entry_ts = 0
    entry_fee = 0.0
    peak_price = 0.0

    pending_buy = False
    pending_sell = False
    pending_sell_reason = ""
    wait_for_buy_reset = False  # Prevents immediate top re-entry right after Take Profit / Stop Loss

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
    price_dec = 4 if (config.is_global and med_close < 20.0) else (2 if (config.is_global or med_close < 5000.0) else 0)
    money_dec = 2 if config.is_global else 0

    def _price_scale(p: float) -> float:
        if config.is_global:
            return 1.0
        return 1000.0 if p < 500.0 else 1.0

    def _execute_buy(bar_idx: int, raw_price: float):
        nonlocal cash, shares, entry_price, entry_bar, entry_ts, entry_fee, peak_price
        exec_price = raw_price * (1.0 + config.slippage_rate)
        if exec_price <= 0:
            return
        scale = _price_scale(raw_price)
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
        shares = qty
        entry_price = exec_price
        entry_bar = bar_idx
        entry_ts = int(ts[bar_idx])
        entry_fee = fee
        peak_price = exec_price

    def _execute_sell(bar_idx: int, raw_price: float, reason: str):
        nonlocal cash, shares, entry_price, entry_bar, entry_ts, entry_fee, peak_price
        if shares <= 0:
            return
        exec_price = raw_price * (1.0 - config.slippage_rate)
        scale = _price_scale(raw_price)
        gross_sell = shares * (exec_price * scale)
        sell_fee = gross_sell * config.sell_fee_rate
        sell_tax = gross_sell * (0.0 if config.is_global else config.sell_tax_rate)
        net_proceeds = gross_sell - sell_fee - sell_tax

        buy_cost = shares * (entry_price * scale) + entry_fee
        net_pnl = net_proceeds - buy_cost
        pnl_pct = (net_pnl / buy_cost) * 100.0 if buy_cost > 0 else 0.0

        cash += net_proceeds
        trades.append({
            "entry_time": entry_ts,
            "exit_time": int(ts[bar_idx]),
            "entry_date": pd.to_datetime(entry_ts, unit="ms").strftime("%Y-%m-%d"),
            "exit_date": pd.to_datetime(int(ts[bar_idx]), unit="ms").strftime("%Y-%m-%d"),
            "shares": round(shares, 4) if config.is_global else int(shares),
            "entry_price": round(entry_price, price_dec),
            "exit_price": round(exec_price, price_dec),
            "fees_and_tax": round(entry_fee + sell_fee + sell_tax, money_dec),
            "net_pnl": round(net_pnl, money_dec),
            "pnl_pct": round(pnl_pct, 2),
            "holding_bars": int(bar_idx - entry_bar),
            "exit_reason": reason,
        })
        shares = 0.0
        entry_price = 0.0
        entry_bar = -1
        entry_ts = 0
        entry_fee = 0.0
        peak_price = 0.0

    for i in range(n):
        # 1. Execute pending orders from previous bar close at TODAY'S OPEN (zero lookahead!)
        if config.execution_mode == "next_open":
            if pending_sell and shares > 0 and (i - entry_bar) >= min_hold_bars:
                _execute_sell(i, opens[i], pending_sell_reason)
                pending_sell = False
                pending_sell_reason = ""
            elif pending_buy and shares == 0:
                _execute_buy(i, opens[i])
                pending_buy = False

        # 2. Check Stop-Loss / Trailing Stop / Take-Profit if holding & eligible to sell (T+2.5)
        if shares > 0:
            cur_peak_ref = closes[i] if config.sl_on_close else highs[i]
            if cur_peak_ref > peak_price:
                peak_price = cur_peak_ref

        if shares > 0 and (i - entry_bar) >= min_hold_bars:
            sl_price = entry_price * (1.0 - config.stop_loss_pct) if config.stop_loss_pct > 0 else 0.0
            is_trailing_active = False
            if config.trailing_stop_pct > 0 and peak_price >= entry_price * 1.06:
                trail_sl = max(entry_price * 1.01, peak_price * (1.0 - config.trailing_stop_pct))
                if trail_sl > sl_price:
                    sl_price = trail_sl
                    is_trailing_active = True
            tp_price = entry_price * (1.0 + config.take_profit_pct) if config.take_profit_pct > 0 else float("inf")

            stop_check_price = closes[i] if config.sl_on_close else lows[i]
            if sl_price > 0 and stop_check_price <= sl_price:
                reason_lbl = "Trailing Stop (Bảo vệ lãi)" if is_trailing_active else "Stop Loss"
                if config.sl_on_close:
                    # Queue exit at next bar open (avoids VN intraday wick shakeouts, zero lookahead)
                    pending_sell = True
                    pending_sell_reason = reason_lbl
                    wait_for_buy_reset = True
                else:
                    fill_p = min(opens[i], sl_price)
                    _execute_sell(i, fill_p, reason_lbl)
                    pending_sell = False
                    wait_for_buy_reset = True
            elif tp_price < float("inf") and highs[i] >= tp_price:
                fill_p = max(opens[i], tp_price)
                _execute_sell(i, fill_p, "Take Profit")
                pending_sell = False
                wait_for_buy_reset = True

        # 3. Record end-of-bar equity
        scale = _price_scale(closes[i])
        mtm_equity = cash + shares * closes[i] * scale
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

        # Never enter a SuperTrend-exit strategy while SuperTrend itself is bearish (prevents 1-bar whipsaw)
        if buy_signal and config.exit_mode == "supertrend" and config.use_supertrend and not cond_st_bull:
            buy_signal = False

        # Exit conditions (STRICTLY from indicators the user actually enabled!)
        macd_bear = cm_macd[i] < cm_signal[i]
        di_bear = di_minus[i] > di_plus[i]
        ww_bear = ww_wave[i] == -1
        st_bear = st_trend[i] == -1
        sqz_bear = (sqz_mom[i] < 0) or (sqz_color[i] == 2 and i > 0 and sqz_color[i - 1] == 2 and sqz_mom[i] > 0)
        wt_bear = (wt1[i] < wt2[i]) and (wt1[i] >= 40)

        active_bears: List[str] = []
        if config.use_supertrend and st_bear:
            active_bears.append("SuperTrend Bearish")
        if config.use_squeeze and sqz_bear:
            active_bears.append("Squeeze Bearish")
        if config.use_wavetrend and wt_bear:
            active_bears.append("WaveTrend Bearish")
        if config.use_macd and macd_bear:
            active_bears.append("MACD Bearish")
        if config.use_adx and di_bear:
            active_bears.append("DI- > DI+")
        if config.use_weis_wave and ww_bear:
            active_bears.append("Weis Wave Down")

        extra_bear_hits: List[str] = []
        for name in extra_list:
            sig_pair = extra_signals.get(name)
            if sig_pair is not None and bool(sig_pair[1][i]):
                extra_bear_hits.append(f"{name} Bearish")
                active_bears.append(f"{name} Bearish")
        extra_bear_hit = extra_bear_hits[0] if extra_bear_hits else None

        total_active_inds = len(active_bulls)
        consensus_needed = max(1, (total_active_inds + 1) // 2)  # >= 50% majority for multi-indicator strategies

        has_core_trend = config.use_macd or config.use_adx or config.use_supertrend or config.use_squeeze or config.use_wavetrend
        pullback_osc_exit = None
        for osc_name in ("WR", "CCI", "CONNORS_RSI", "ZSCORE", "RSI2"):
            if osc_name in extra_list:
                sp = extra_signals.get(osc_name)
                if sp is not None and bool(sp[1][i]):
                    pullback_osc_exit = f"{osc_name} Hồi phục (Chốt lời)"
                    break

        sell_signal = False
        sell_reason = ""
        if config.exit_mode == "sma5_rebound":
            if not np.isnan(sma5[i]) and closes[i] > sma5[i]:
                sell_signal, sell_reason = True, "Chốt nhanh hồi trên SMA(5)"
        elif config.exit_mode == "pullback_rebound":
            if pullback_osc_exit:
                sell_signal, sell_reason = True, pullback_osc_exit
        elif config.exit_mode == "selected_bearish" or (extra_list and not has_core_trend and config.exit_mode == "macd_or_di"):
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

        if wait_for_buy_reset and not buy_signal:
            wait_for_buy_reset = False

        if shares == 0 and buy_signal and not wait_for_buy_reset:
            if config.execution_mode == "same_close":
                _execute_buy(i, closes[i])
                equity_curve[-1]["equity"] = round(cash + shares * closes[i], 0)
            else:
                pending_buy = True
                pending_sell = False
        elif shares > 0 and sell_signal:
            if config.execution_mode == "same_close":
                if (i - entry_bar) >= min_hold_bars:
                    _execute_sell(i, closes[i], sell_reason)
                    equity_curve[-1]["equity"] = round(cash, 0)
            else:
                pending_sell = True
                pending_sell_reason = sell_reason
                pending_buy = False

    # Close any open position at last bar close for clean reporting
    open_position = None
    if shares > 0:
        last_scale = _price_scale(closes[-1])
        open_position = {
            "entry_date": pd.to_datetime(entry_ts, unit="ms").strftime("%Y-%m-%d"),
            "shares": round(shares, 4) if config.is_global else int(shares),
            "entry_price": round(entry_price, price_dec),
            "current_price": round(float(closes[-1]), price_dec),
            "unrealized_pnl": round((closes[-1] - entry_price) * shares * last_scale - entry_fee, money_dec),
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

    # Max Drawdown
    rolling_max = eq_series.cummax()
    drawdowns = (eq_series - rolling_max) / rolling_max
    max_drawdown_pct = abs(float(drawdowns.min())) * 100.0 if len(drawdowns) > 0 else 0.0

    # CAGR
    days_elapsed = max(1.0, (ts[-1] - ts[0]) / (1000.0 * 86400.0))
    years = days_elapsed / 365.25
    cagr_pct = ((final_equity / config.initial_capital) ** (1.0 / years) - 1.0) * 100.0 if years > 0.05 and final_equity > 0 else total_return_pct

    # Daily Returns & Sharpe Ratio (annualized, Rf = 0)
    daily_ret = eq_series.pct_change().dropna()
    sharpe = 0.0
    if len(daily_ret) > 1 and daily_ret.std() > 0:
        sharpe = float((daily_ret.mean() / daily_ret.std()) * math.sqrt(252))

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

    return {
        "config": asdict(config),
        "currency": config.currency,
        "is_global": config.is_global,
        "metrics": {
            "initial_capital": round(config.initial_capital, money_dec),
            "final_equity": round(final_equity, money_dec),
            "net_profit": round(net_profit, money_dec),
            "total_return_pct": round(total_return_pct, 2),
            "buy_hold_return_pct": round(buy_hold_return_pct, 2),
            "cagr_pct": round(cagr_pct, 2),
            "max_drawdown_pct": round(max_drawdown_pct, 2),
            "sharpe_ratio": round(sharpe, 2),
            "total_trades": total_trades,
            "win_rate_pct": round(win_rate_pct, 2),
            "profit_factor": round(profit_factor, 2),
            "avg_win_pct": round(avg_win_pct, 2),
            "avg_loss_pct": round(avg_loss_pct, 2),
        },
        "open_position": open_position,
        "trades": trades,
        "equity_curve": equity_curve,
    }
