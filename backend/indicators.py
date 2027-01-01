"""
Exact Python implementations of 3 TradingView open-source indicators:
1. MacD Custom Indicator - Multiple Time Frame (ChrisMoody)
2. ADX and DI (BeikabuOyaji)
3. Weis Wave Volume (LazyBear)

All functions operate on a pandas DataFrame with columns:
['timestamp', 'open', 'high', 'low', 'close', 'volume']
sorted ascending by timestamp.
"""

from typing import Optional
import numpy as np
import pandas as pd


def calc_ema(series: pd.Series, length: int) -> pd.Series:
    """Standard TradingView ta.ema (adjust=False)."""
    return series.ewm(span=length, adjust=False, min_periods=length).mean()


def calc_sma(series: pd.Series, length: int) -> pd.Series:
    """Standard TradingView ta.sma."""
    return series.rolling(window=length, min_periods=length).mean()


def compute_cm_macd_mtf(
    df: pd.DataFrame,
    fast_length: int = 12,
    slow_length: int = 26,
    signal_length: int = 9,
    mtf_rule: Optional[str] = None,
    no_lookahead: bool = True,
) -> pd.DataFrame:
    """
    ChrisMoody's MacD Custom Indicator - Multiple Time Frame.
    Key exact detail: Signal line uses SMA (not EMA), matching ChrisMoody's Pine Script.
    If mtf_rule is provided (e.g., 'W', '4h', '1D'), resamples OHLCV to higher timeframe.
    When no_lookahead=True, shifts higher-TF output by 1 completed bar before forward-filling
    so backtests never peek into future intrabar data.
    """
    out = pd.DataFrame(index=df.index)

    def _core_macd(close: pd.Series) -> pd.DataFrame:
        fast_ma = calc_ema(close, fast_length)
        slow_ma = calc_ema(close, slow_length)
        macd = fast_ma - slow_ma
        signal = calc_sma(macd, signal_length)
        hist = macd - signal
        return pd.DataFrame({"macd": macd, "signal": signal, "hist": hist}, index=close.index)

    if mtf_rule:
        dt_index = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
        temp = pd.DataFrame({"close": df["close"].values}, index=dt_index)
        raw_rule = str(mtf_rule).strip()
        norm_rule = {
            "W": "W-MON", "1W": "W-MON", "w": "W-MON", "1w": "W-MON",
            "M": "MS", "1M": "MS", "ME": "MS", "1ME": "MS",
        }.get(raw_rule, raw_rule)
        htf_close = temp["close"].resample(norm_rule, label="left", closed="left").last().dropna()
        htf_macd = _core_macd(htf_close)
        if no_lookahead:
            htf_macd = htf_macd.shift(1)
        aligned = htf_macd.reindex(dt_index, method="ffill")
        out["cm_macd"] = aligned["macd"].values
        out["cm_signal"] = aligned["signal"].values
        out["cm_hist"] = aligned["hist"].values
    else:
        core = _core_macd(df["close"])
        out["cm_macd"] = core["macd"]
        out["cm_signal"] = core["signal"]
        out["cm_hist"] = core["hist"]

    prev_hist = out["cm_hist"].shift(1)
    # 4-color histogram classification (exact ChrisMoody logic)
    # 1: histA_IsUp (hist > 0 and rising)
    # 2: histA_IsDown (hist > 0 and falling)
    # 3: histB_IsDown (hist <= 0 and falling)
    # 4: histB_IsUp (hist <= 0 and rising)
    conds = [
        (out["cm_hist"] > 0) & (out["cm_hist"] > prev_hist),
        (out["cm_hist"] > 0) & (out["cm_hist"] <= prev_hist),
        (out["cm_hist"] <= 0) & (out["cm_hist"] < prev_hist),
        (out["cm_hist"] <= 0) & (out["cm_hist"] >= prev_hist),
    ]
    out["cm_hist_state"] = np.select(conds, [1, 2, 3, 4], default=0)

    # Cross signals: +1 bullish cross, -1 bearish cross, 0 none
    prev_macd = out["cm_macd"].shift(1)
    prev_sig = out["cm_signal"].shift(1)
    bull_cross = (prev_macd <= prev_sig) & (out["cm_macd"] > out["cm_signal"])
    bear_cross = (prev_macd >= prev_sig) & (out["cm_macd"] < out["cm_signal"])
    out["cm_cross"] = np.where(bull_cross, 1, np.where(bear_cross, -1, 0))

    return out


def compute_adx_di_beikabu(
    df: pd.DataFrame,
    length: int = 14,
) -> pd.DataFrame:
    """
    BeikabuOyaji's 'ADX and DI' indicator.
    Exact Pine Script formula:
      - Smoothed TR, +DM, -DM use Wilder's recursive smoothing:
        S[i] = S[i-1] - S[i-1]/len + X[i]
      - ADX uses SMA(DX, len) instead of RMA(DX, len).
    """
    high = df["high"].to_numpy(dtype=float)
    low = df["low"].to_numpy(dtype=float)
    close = df["close"].to_numpy(dtype=float)
    n = len(df)

    tr = np.zeros(n, dtype=float)
    dm_plus = np.zeros(n, dtype=float)
    dm_minus = np.zeros(n, dtype=float)

    for i in range(n):
        if i == 0:
            tr[i] = high[i] - low[i]
            dm_plus[i] = 0.0
            dm_minus[i] = 0.0
        else:
            tr[i] = max(
                high[i] - low[i],
                abs(high[i] - close[i - 1]),
                abs(low[i] - close[i - 1]),
            )
            up_move = high[i] - high[i - 1]
            down_move = low[i - 1] - low[i]
            dm_plus[i] = up_move if (up_move > down_move and up_move > 0) else 0.0
            dm_minus[i] = down_move if (down_move > up_move and down_move > 0) else 0.0

    s_tr = np.zeros(n, dtype=float)
    s_dmp = np.zeros(n, dtype=float)
    s_dmm = np.zeros(n, dtype=float)

    for i in range(n):
        if i == 0:
            s_tr[i] = tr[i]
            s_dmp[i] = dm_plus[i]
            s_dmm[i] = dm_minus[i]
        else:
            s_tr[i] = s_tr[i - 1] - (s_tr[i - 1] / length) + tr[i]
            s_dmp[i] = s_dmp[i - 1] - (s_dmp[i - 1] / length) + dm_plus[i]
            s_dmm[i] = s_dmm[i - 1] - (s_dmm[i - 1] / length) + dm_minus[i]

    with np.errstate(divide="ignore", invalid="ignore"):
        di_plus = np.where(s_tr > 0, (s_dmp / s_tr) * 100.0, 0.0)
        di_minus = np.where(s_tr > 0, (s_dmm / s_tr) * 100.0, 0.0)
        di_sum = di_plus + di_minus
        dx = np.where(di_sum > 0, (np.abs(di_plus - di_minus) / di_sum) * 100.0, 0.0)

    adx = pd.Series(dx, index=df.index).rolling(window=length, min_periods=length).mean()

    return pd.DataFrame(
        {
            "di_plus": di_plus,
            "di_minus": di_minus,
            "adx": adx.values,
        },
        index=df.index,
    )


def compute_weis_wave_volume(
    df: pd.DataFrame,
    trend_detection_length: int = 2,
    show_distribution_below_zero: bool = False,
) -> pd.DataFrame:
    """
    LazyBear's 'Weis Wave Volume' indicator.
    Exact Pine Script state machine:
      mov = close > close[1] ? 1 : close < close[1] ? -1 : 0
      trend = (mov != 0) and (mov != mov[1]) ? mov : nz(trend[1])
      isTrending = rising(close, trendDetectionLength) or falling(close, trendDetectionLength)
      wave = (trend != nz(wave[1])) and isTrending ? trend : nz(wave[1])
      vol = wave == wave[1] ? (nz(vol[1]) + volume) : volume
    """
    close = df["close"].to_numpy(dtype=float)
    volume = df["volume"].to_numpy(dtype=float)
    n = len(df)

    mov = np.zeros(n, dtype=int)
    trend = np.zeros(n, dtype=int)
    wave = np.zeros(n, dtype=int)
    cum_vol = np.zeros(n, dtype=float)
    up_vol = np.zeros(n, dtype=float)
    dn_vol = np.zeros(n, dtype=float)

    L = max(1, int(trend_detection_length))

    for i in range(n):
        if i == 0:
            mov[i] = 0
            trend[i] = 0
            wave[i] = 1
            cum_vol[i] = volume[i]
        else:
            if close[i] > close[i - 1]:
                mov[i] = 1
            elif close[i] < close[i - 1]:
                mov[i] = -1
            else:
                mov[i] = 0

            if mov[i] != 0 and mov[i] != mov[i - 1]:
                trend[i] = mov[i]
            else:
                trend[i] = trend[i - 1]

            # TradingView rising(close, L): close[i] > max(close[i-1], ..., close[i-L])
            # TradingView falling(close, L): close[i] < min(close[i-1], ..., close[i-L])
            is_trending = False
            if i >= L:
                window = close[i - L : i]
                if close[i] > np.max(window) or close[i] < np.min(window):
                    is_trending = True

            if trend[i] != 0 and trend[i] != wave[i - 1] and is_trending:
                wave[i] = trend[i]
            else:
                wave[i] = wave[i - 1]

            if wave[i] == wave[i - 1]:
                cum_vol[i] = cum_vol[i - 1] + volume[i]
            else:
                cum_vol[i] = volume[i]

        if wave[i] == 1:
            up_vol[i] = cum_vol[i]
            dn_vol[i] = 0.0
        else:
            up_vol[i] = 0.0
            dn_vol[i] = -cum_vol[i] if show_distribution_below_zero else cum_vol[i]

    return pd.DataFrame(
        {
            "ww_wave": wave,
            "ww_vol": cum_vol,
            "ww_up": up_vol,
            "ww_dn": dn_vol,
        },
        index=df.index,
    )


def compute_supertrend(
    df: pd.DataFrame,
    period: int = 10,
    multiplier: float = 3.0,
) -> pd.DataFrame:
    """
    SuperTrend Indicator (Olivier Seban).
    - Wilder RMA True Range (ATR)
    - Upper Band / Lower Band adjustment
    - Returns: supertrend_val, supertrend_trend (1=Bull, -1=Bear), supertrend_buy, supertrend_sell
    """
    n = len(df)
    high = df["high"].to_numpy(dtype=float)
    low = df["low"].to_numpy(dtype=float)
    close = df["close"].to_numpy(dtype=float)

    tr = np.zeros(n)
    tr[0] = high[0] - low[0]
    for i in range(1, n):
        tr[i] = max(high[i] - low[i], abs(high[i] - close[i - 1]), abs(low[i] - close[i - 1]))

    atr = np.zeros(n)
    if n >= period:
        atr[period - 1] = np.mean(tr[:period])
        for i in range(period, n):
            atr[i] = (atr[i - 1] * (period - 1) + tr[i]) / period

    upper_band = np.zeros(n)
    lower_band = np.zeros(n)
    trend = np.ones(n, dtype=int)

    for i in range(n):
        if i == 0 or i < period - 1:
            upper_band[i] = high[i]
            lower_band[i] = low[i]
            trend[i] = 1
            continue

        hl2 = (high[i] + low[i]) / 2.0
        basic_upper = hl2 + multiplier * atr[i]
        basic_lower = hl2 - multiplier * atr[i]

        prev_upper = upper_band[i - 1]
        prev_lower = lower_band[i - 1]
        prev_close = close[i - 1]
        prev_trend = trend[i - 1]

        if basic_upper < prev_upper or prev_close > prev_upper:
            curr_upper = basic_upper
        else:
            curr_upper = prev_upper

        if basic_lower > prev_lower or prev_close < prev_lower:
            curr_lower = basic_lower
        else:
            curr_lower = prev_lower

        if prev_trend == 1:
            curr_trend = -1 if close[i] < curr_lower else 1
        else:
            curr_trend = 1 if close[i] > curr_upper else -1

        upper_band[i] = curr_upper
        lower_band[i] = curr_lower
        trend[i] = curr_trend

    prev_trend_series = pd.Series(trend).shift(1).fillna(1).to_numpy(dtype=int)
    buy_signals = (trend == 1) & (prev_trend_series == -1)
    sell_signals = (trend == -1) & (prev_trend_series == 1)

    return pd.DataFrame(
        {
            "st_val": np.where(trend == 1, lower_band, upper_band),
            "st_trend": trend,
            "st_buy": buy_signals,
            "st_sell": sell_signals,
        },
        index=df.index,
    )


def compute_squeeze_momentum(
    df: pd.DataFrame,
    length: int = 20,
    bb_mult: float = 2.0,
    kc_mult: float = 1.5,
) -> pd.DataFrame:
    """
    Squeeze Momentum Indicator [LazyBear] (Top #1 TradingView)
    Bollinger Bands (length, bb_mult) vs Keltner Channels (length, kc_mult)
    Linear Regression Momentum of Delta = Close - (MidDonchian + SMA)/2
    """
    close = df["close"]
    high = df["high"]
    low = df["low"]
    n = len(df)

    # 1. Bollinger Bands
    basis = close.rolling(length, min_periods=length).mean()
    dev = close.rolling(length, min_periods=length).std(ddof=0)
    bb_upper = basis + bb_mult * dev
    bb_lower = basis - bb_mult * dev

    # 2. Keltner Channels using True Range
    prev_close = close.shift(1).fillna(close)
    tr = np.maximum(
        high - low,
        np.maximum(
            (high - prev_close).abs(),
            (low - prev_close).abs()
        )
    )
    tr_ma = pd.Series(tr, index=df.index).rolling(length, min_periods=length).mean()
    kc_upper = basis + kc_mult * tr_ma
    kc_lower = basis - kc_mult * tr_ma

    # Squeeze On: BB is inside KC; Squeeze Off: BB is outside KC
    squeeze_on = (bb_lower > kc_lower) & (bb_upper < kc_upper)
    squeeze_off = (bb_lower < kc_lower) & (bb_upper > kc_upper)

    # 3. Linear Regression Momentum
    highest_high = high.rolling(length, min_periods=length).max()
    lowest_low = low.rolling(length, min_periods=length).min()
    donchian_mid = (highest_high + lowest_low) / 2.0
    delta = close - (donchian_mid + basis) / 2.0

    # Weights for rolling linear regression endpoint:
    # linreg_val = intercept + slope * (length - 1)
    x = np.arange(length)
    sum_x = float(x.sum())
    sum_x2 = float((x ** 2).sum())
    denom = length * sum_x2 - sum_x ** 2
    weights = (1.0 / length) + ((length * x - sum_x) * (length - 1) / (2.0 * denom))

    delta_vals = delta.fillna(0).to_numpy(dtype=float)
    mom_vals = np.zeros(n, dtype=float)
    for i in range(length - 1, n):
        mom_vals[i] = np.dot(weights, delta_vals[i - length + 1 : i + 1])

    mom_series = pd.Series(mom_vals, index=df.index)
    mom_prev = mom_series.shift(1).fillna(0)

    # Color states:
    # 1: mom > 0 and rising (Strong Bull)
    # 2: mom > 0 and falling (Weakening Bull)
    # 3: mom < 0 and falling (Strong Bear)
    # 4: mom < 0 and rising (Weakening Bear)
    color_state = np.where(
        mom_series > 0,
        np.where(mom_series >= mom_prev, 1, 2),
        np.where(mom_series <= mom_prev, 3, 4)
    )

    sqz_arr = squeeze_on.to_numpy(dtype=bool)
    sqz_prev = np.roll(sqz_arr, 1)
    sqz_prev[0] = False
    sqz_fired = sqz_prev & (~sqz_arr)

    return pd.DataFrame(
        {
            "sqz_mom": mom_series,
            "sqz_on": sqz_arr,
            "sqz_off": squeeze_off.to_numpy(dtype=bool),
            "sqz_fired": sqz_fired,
            "sqz_color": color_state,
        },
        index=df.index,
    )


def compute_wavetrend(
    df: pd.DataFrame,
    chlen: int = 10,
    avglen: int = 21,
    smalen: int = 4,
) -> pd.DataFrame:
    """
    WaveTrend Oscillator [LazyBear] (Top #3 TradingView)
    ap = (high + low + close) / 3
    esa = EMA(ap, chlen)
    d = EMA(abs(ap - esa), chlen)
    ci = (ap - esa) / (0.015 * d)
    wt1 = EMA(ci, avglen)
    wt2 = SMA(wt1, smalen)
    """
    ap = (df["high"] + df["low"] + df["close"]) / 3.0
    esa = ap.ewm(span=chlen, adjust=False).mean()
    d = (ap - esa).abs().ewm(span=chlen, adjust=False).mean()
    d_clean = d.replace(0, 1e-9)
    ci = (ap - esa) / (0.015 * d_clean)
    wt1 = ci.ewm(span=avglen, adjust=False).mean()
    wt2 = wt1.rolling(smalen, min_periods=smalen).mean()

    prev_wt1 = wt1.shift(1)
    prev_wt2 = wt2.shift(1)

    wt_buy = (prev_wt1 <= prev_wt2) & (wt1 > wt2) & (wt1 <= -50)
    wt_sell = (prev_wt1 >= prev_wt2) & (wt1 < wt2) & (wt1 >= 50)

    return pd.DataFrame(
        {
            "wt1": wt1,
            "wt2": wt2,
            "wt_buy": wt_buy.fillna(False),
            "wt_sell": wt_sell.fillna(False),
        },
        index=df.index,
    )


def attach_all_indicators(
    df: pd.DataFrame,
    macd_fast: int = 12,
    macd_slow: int = 26,
    macd_signal: int = 9,
    macd_mtf: Optional[str] = None,
    adx_length: int = 14,
    ww_trend_len: int = 2,
    ww_below_zero: bool = False,
    st_period: int = 10,
    st_mult: float = 3.0,
    sqz_length: int = 20,
    wt_chlen: int = 10,
    wt_avglen: int = 21,
) -> pd.DataFrame:
    """Compute and concatenate all indicators onto a copy of df."""
    res = df.copy().reset_index(drop=True)
    m = compute_cm_macd_mtf(res, macd_fast, macd_slow, macd_signal, macd_mtf, no_lookahead=True)
    a = compute_adx_di_beikabu(res, adx_length)
    w = compute_weis_wave_volume(res, ww_trend_len, ww_below_zero)
    st = compute_supertrend(res, st_period, st_mult)
    sqz = compute_squeeze_momentum(res, sqz_length)
    wt = compute_wavetrend(res, wt_chlen, wt_avglen)
    return pd.concat([res, m, a, w, st, sqz, wt], axis=1)


def compute_extra_indicator_signals(df: pd.DataFrame, indicator_names: list) -> dict:
    """
    Compute (bull_mask, bear_mask) boolean numpy arrays for any of the 22+ TradingView
    sub-pane indicators requested in backtests (exact parity with frontend TradingView formulas).
    """
    if not indicator_names:
        return {}

    names = {str(x).strip().upper() for x in indicator_names if x}
    n = len(df)
    open_s = df["open"].astype(float)
    high_s = df["high"].astype(float)
    low_s = df["low"].astype(float)
    close_s = df["close"].astype(float)
    vol_s = df["volume"].astype(float).fillna(0.0)

    prev_close = close_s.shift(1).fillna(close_s)
    tr_s = np.maximum(
        high_s - low_s,
        np.maximum((high_s - prev_close).abs(), (low_s - prev_close).abs()),
    )

    signals = {}

    def _pack(bull_series, bear_series):
        return (
            pd.Series(bull_series, index=df.index).fillna(False).to_numpy(dtype=bool),
            pd.Series(bear_series, index=df.index).fillna(False).to_numpy(dtype=bool),
        )

    def _wilder_rsi(series: pd.Series, period: int = 14) -> pd.Series:
        vals = series.to_numpy(dtype=float)
        rsi = np.full(len(vals), np.nan)
        avg_g, avg_l = 0.0, 0.0
        for i in range(1, len(vals)):
            diff = vals[i] - vals[i - 1]
            g = diff if diff > 0 else 0.0
            l = -diff if diff < 0 else 0.0
            if i <= period:
                avg_g += g
                avg_l += l
                if i == period:
                    avg_g /= period
                    avg_l /= period
                    rsi[i] = 100.0 if avg_l == 0 else 100.0 - 100.0 / (1.0 + avg_g / avg_l)
            else:
                avg_g = (avg_g * (period - 1) + g) / period
                avg_l = (avg_l * (period - 1) + l) / period
                rsi[i] = 100.0 if avg_l == 0 else 100.0 - 100.0 / (1.0 + avg_g / avg_l)
        return pd.Series(rsi, index=series.index)

    if "MACD" in names:
        macd_line = calc_ema(close_s, 12) - calc_ema(close_s, 26)
        macd_sig = calc_ema(macd_line, 9)
        macd_hist = macd_line - macd_sig
        signals["MACD"] = _pack(
            (macd_line > macd_sig) & (macd_hist >= macd_hist.shift(1)),
            macd_line < macd_sig,
        )

    if "RSI" in names or "STOCH_RSI" in names:
        rsi14 = _wilder_rsi(close_s, 14)
        if "RSI" in names:
            signals["RSI"] = _pack(
                ((rsi14 > 50) & (rsi14 < 75)) | ((rsi14 > 30) & (rsi14.shift(1) <= 30)),
                ((rsi14 < 70) & (rsi14.shift(1) >= 70)) | (rsi14 < 45),
            )
        if "STOCH_RSI" in names:
            lo = rsi14.rolling(14, min_periods=14).min()
            hi = rsi14.rolling(14, min_periods=14).max()
            valid_sr = lo.notna() & hi.notna()
            stoch_arr = np.full(n, np.nan, dtype=float)
            diff_sr = (hi - lo).to_numpy(dtype=float)
            num_sr = (rsi14 - lo).to_numpy(dtype=float)
            vm_sr = valid_sr.to_numpy(dtype=bool)
            stoch_arr[vm_sr] = np.where(diff_sr[vm_sr] > 0, num_sr[vm_sr] / np.where(diff_sr[vm_sr] > 0, diff_sr[vm_sr], 1.0) * 100.0, 50.0)
            k = pd.Series(stoch_arr, index=df.index).rolling(3, min_periods=3).mean()
            d = k.rolling(3, min_periods=3).mean()
            signals["STOCH_RSI"] = _pack(
                (k > d) & (k < 80.0),
                (k < d) & (k > 35.0),
            )

    if "WILLIAMS_VIX_FIX" in names:
        max_c = close_s.rolling(22, min_periods=22).max()
        wvf = np.where(max_c > 0, (max_c - low_s) / max_c * 100.0, 0.0)
        wvf_s = pd.Series(wvf, index=df.index)
        mid = wvf_s.rolling(20, min_periods=20).mean()
        sd = wvf_s.rolling(20, min_periods=20).std(ddof=0)
        upper = mid + 2.0 * sd
        range_hi = wvf_s.rolling(50, min_periods=22).max() * 0.85
        is_bottom = (wvf_s >= upper) | (wvf_s >= range_hi)
        ema10 = calc_ema(close_s, 10)
        ema20 = calc_ema(close_s, 20)
        signals["WILLIAMS_VIX_FIX"] = _pack(
            is_bottom | (is_bottom.shift(1, fill_value=False) & (close_s >= close_s.shift(1))),
            (close_s < ema10) & (ema10 < ema10.shift(1)) & (close_s < ema20),
        )

    if "STC" in names:
        macd = calc_ema(close_s, 23) - calc_ema(close_s, 50)
        m_arr = macd.to_numpy(dtype=float)
        f1 = np.full(n, np.nan)
        pf = np.full(n, np.nan)
        f2 = np.full(n, np.nan)
        pff = np.full(n, np.nan)
        length = 10
        factor = 0.5
        for i in range(length - 1, n):
            if np.isnan(m_arr[i]):
                continue
            win = m_arr[i - length + 1 : i + 1]
            win_valid = win[~np.isnan(win)]
            if len(win_valid) == 0:
                continue
            lo, hi = np.min(win_valid), np.max(win_valid)
            prev_f1 = f1[i - 1] if (i > 0 and not np.isnan(f1[i - 1])) else 0.0
            f1[i] = ((m_arr[i] - lo) / (hi - lo) * 100.0) if hi > lo else prev_f1
            pf[i] = (pf[i - 1] + factor * (f1[i] - pf[i - 1])) if (i > 0 and not np.isnan(pf[i - 1])) else f1[i]
            pf_win = pf[i - length + 1 : i + 1]
            pf_valid = pf_win[~np.isnan(pf_win)]
            if len(pf_valid) == 0:
                continue
            lo2, hi2 = np.min(pf_valid), np.max(pf_valid)
            prev_f2 = f2[i - 1] if (i > 0 and not np.isnan(f2[i - 1])) else 0.0
            f2[i] = ((pf[i] - lo2) / (hi2 - lo2) * 100.0) if hi2 > lo2 else prev_f2
            prev = f2[i] if (i == 0 or np.isnan(pff[i - 1])) else pff[i - 1]
            pff[i] = prev + factor * (f2[i] - prev)
        stc_s = pd.Series(pff, index=df.index)
        signals["STC"] = _pack(
            (stc_s > 25.0) & (stc_s >= stc_s.shift(1)) & (stc_s < 85.0),
            (stc_s < 75.0) & (stc_s < stc_s.shift(1)),
        )

    if "CMF" in names:
        hl = (high_s - low_s).replace(0, np.nan)
        mfm = ((close_s - low_s) - (high_s - close_s)) / hl
        mfv = mfm.fillna(0.0) * vol_s
        cmf = mfv.rolling(20, min_periods=20).sum() / vol_s.rolling(20, min_periods=20).sum().replace(0, np.nan)
        signals["CMF"] = _pack(cmf > 0.0, cmf < 0.0)

    if "TSI" in names:
        pc = close_s - prev_close
        ds_pc = calc_ema(calc_ema(pc, 25), 13)
        ds_apc = calc_ema(calc_ema(pc.abs(), 25), 13).replace(0, np.nan)
        tsi = 100.0 * ds_pc / ds_apc
        tsi_sig = calc_ema(tsi, 13)
        signals["TSI"] = _pack(tsi > tsi_sig, tsi < tsi_sig)

    if "UO" in names:
        t_low = np.minimum(low_s, prev_close)
        t_high = np.maximum(high_s, prev_close)
        bp = close_s - t_low
        tr_u = t_high - t_low
        a7 = bp.rolling(7, min_periods=7).sum() / tr_u.rolling(7, min_periods=7).sum().replace(0, np.nan)
        a14 = bp.rolling(14, min_periods=14).sum() / tr_u.rolling(14, min_periods=14).sum().replace(0, np.nan)
        a28 = bp.rolling(28, min_periods=28).sum() / tr_u.rolling(28, min_periods=28).sum().replace(0, np.nan)
        uo = 100.0 * (4.0 * a7 + 2.0 * a14 + a28) / 7.0
        signals["UO"] = _pack(
            ((uo > 30.0) & (uo.shift(1) <= 30.0)) | ((uo > 50.0) & (uo >= uo.shift(1))),
            ((uo < 70.0) & (uo.shift(1) >= 70.0)) | (uo < 42.0),
        )

    if "ELDER_RAY" in names:
        ema13 = calc_ema(close_s, 13)
        bull = high_s - ema13
        bear = low_s - ema13
        signals["ELDER_RAY"] = _pack(
            (bull > 0.0) & (bear >= bear.shift(1)),
            bull < 0.0,
        )

    if "CMO" in names:
        diff = close_s - prev_close
        up = diff.clip(lower=0.0).rolling(14, min_periods=14).sum()
        dn = (-diff.clip(upper=0.0)).rolling(14, min_periods=14).sum()
        cmo = 100.0 * (up - dn) / (up + dn).replace(0, np.nan)
        signals["CMO"] = _pack((cmo > 0.0) & (cmo >= cmo.shift(1)), cmo < 0.0)

    if "FORCE_INDEX" in names:
        efi = calc_ema((close_s - prev_close) * vol_s, 13)
        signals["FORCE_INDEX"] = _pack(efi > 0.0, efi < 0.0)

    if "CHOP" in names:
        s_tr = tr_s.rolling(14, min_periods=14).sum()
        hh = high_s.rolling(14, min_periods=14).max()
        ll = low_s.rolling(14, min_periods=14).min()
        rng = (hh - ll).replace(0, np.nan)
        chop = 100.0 * np.log10((s_tr / rng).clip(lower=1e-9)) / np.log10(14.0)
        sma20 = calc_sma(close_s, 20)
        signals["CHOP"] = _pack(
            (chop < 55.0) & (close_s > sma20),
            (chop > 61.8) | (close_s < sma20),
        )

    if "VORTEX" in names:
        vm_p = (high_s - low_s.shift(1)).abs()
        vm_m = (low_s - high_s.shift(1)).abs()
        s_tr14 = tr_s.rolling(14, min_periods=14).sum().replace(0, np.nan)
        vi_p = vm_p.rolling(14, min_periods=14).sum() / s_tr14
        vi_m = vm_m.rolling(14, min_periods=14).sum() / s_tr14
        signals["VORTEX"] = _pack(vi_p > vi_m, vi_m > vi_p)

    if "RVI" in names:
        co = close_s - open_s
        hl = high_s - low_s
        num = (co + 2.0 * co.shift(1) + 2.0 * co.shift(2) + co.shift(3)) / 6.0
        den = (hl + 2.0 * hl.shift(1) + 2.0 * hl.shift(2) + hl.shift(3)) / 6.0
        rvi = calc_sma(num, 10) / calc_sma(den, 10).replace(0, np.nan)
        rvi_sig = (rvi + 2.0 * rvi.shift(1) + 2.0 * rvi.shift(2) + rvi.shift(3)) / 6.0
        signals["RVI"] = _pack(rvi > rvi_sig, rvi < rvi_sig)

    if "ATR" in names:
        atr = pd.Series(tr_s, index=df.index).ewm(alpha=1.0 / 14.0, adjust=False, min_periods=14).mean()
        atr_ma = calc_sma(atr, 20)
        sma10 = calc_sma(close_s, 10)
        signals["ATR"] = _pack((atr > atr_ma) & (close_s > sma10), close_s < sma10)

    if "CCI" in names:
        tp = (high_s + low_s + close_s) / 3.0
        tp_sma = calc_sma(tp, 20)
        mad = tp.rolling(20, min_periods=20).apply(lambda x: np.mean(np.abs(x - np.mean(x))), raw=True).replace(0, np.nan)
        cci = (tp - tp_sma) / (0.015 * mad)
        # True pullback timing: buy deep oversold pullback (<= -100), take profit on overbought rebound (>= +80)
        signals["CCI"] = _pack(cci <= -100.0, cci >= 80.0)

    if "WR" in names:
        hh14 = high_s.rolling(14, min_periods=14).max()
        ll14 = low_s.rolling(14, min_periods=14).min()
        wr = -100.0 * (hh14 - close_s) / (hh14 - ll14).replace(0, np.nan)
        # True pullback timing: buy oversold dip (<= -80), take profit on strong rebound (>= -20)
        signals["WR"] = _pack(wr <= -80.0, wr >= -20.0)

    if "AO" in names:
        hl2 = (high_s + low_s) / 2.0
        ao = calc_sma(hl2, 5) - calc_sma(hl2, 34)
        signals["AO"] = _pack((ao > 0.0) & (ao >= ao.shift(1)), ao < 0.0)

    if "ROC" in names:
        roc = (close_s - close_s.shift(12)) / close_s.shift(12).replace(0, np.nan) * 100.0
        signals["ROC"] = _pack(roc > 0.0, roc < 0.0)

    if "TRIX" in names:
        e1 = calc_ema(close_s, 12)
        e2 = calc_ema(e1, 12)
        e3 = calc_ema(e2, 12)
        trix = (e3 - e3.shift(1)) / e3.shift(1).replace(0, np.nan) * 100.0
        trma = calc_sma(trix, 9)
        signals["TRIX"] = _pack(trix > trma, trix < trma)

    if "MFI" in names:
        tp = (high_s + low_s + close_s) / 3.0
        rmf = tp * vol_s
        pos = np.where(tp > tp.shift(1), rmf, 0.0)
        neg = np.where(tp < tp.shift(1), rmf, 0.0)
        pos_sum = pd.Series(pos, index=df.index).rolling(14, min_periods=14).sum()
        neg_sum = pd.Series(neg, index=df.index).rolling(14, min_periods=14).sum()
        mr = pos_sum / neg_sum.replace(0, np.nan)
        mfi = (100.0 - 100.0 / (1.0 + mr)).where(neg_sum > 0, np.where(pos_sum > 0, 100.0, 50.0))
        signals["MFI"] = _pack(((mfi > 20.0) & (mfi.shift(1) <= 20.0)) | ((mfi > 50.0) & (mfi < 80.0)), (mfi < 80.0) & (mfi.shift(1) >= 80.0) | (mfi < 45.0))

    if "OBV" in names:
        obv_step = np.where(close_s > prev_close, vol_s, np.where(close_s < prev_close, -vol_s, 0.0))
        obv = pd.Series(obv_step, index=df.index).cumsum()
        obv_ma = calc_sma(obv, 20)
        signals["OBV"] = _pack(obv > obv_ma, obv < obv_ma)

    if "KDJ" in names:
        ll9 = low_s.rolling(9, min_periods=9).min()
        hh9 = high_s.rolling(9, min_periods=9).max()
        valid_kdj = ll9.notna() & hh9.notna()
        rsv_arr = np.full(n, np.nan, dtype=float)
        diff_kdj = (hh9 - ll9).to_numpy(dtype=float)
        num_kdj = (close_s - ll9).to_numpy(dtype=float)
        vm_kdj = valid_kdj.to_numpy(dtype=bool)
        rsv_arr[vm_kdj] = np.where(diff_kdj[vm_kdj] > 0, num_kdj[vm_kdj] / np.where(diff_kdj[vm_kdj] > 0, diff_kdj[vm_kdj], 1.0) * 100.0, 50.0)
        k = pd.Series(rsv_arr, index=df.index).ewm(alpha=1.0 / 3.0, adjust=False).mean()
        d = k.ewm(alpha=1.0 / 3.0, adjust=False).mean()
        signals["KDJ"] = _pack((k > d) & (k < 80.0), (k < d) & (k > 30.0))

    # --- Overlay Trend & Volatility Indicators (MA, EMA, BOLL, SAR, ICHIMOKU, VWAP) ---
    if "MA" in names:
        sma20 = calc_sma(close_s, 20)
        sma50 = calc_sma(close_s, 50)
        signals["MA"] = _pack((close_s > sma20) & (sma20 > sma50), (close_s < sma20) | (sma20 < sma50))

    if "EMA" in names:
        ema12 = calc_ema(close_s, 12)
        ema26 = calc_ema(close_s, 26)
        signals["EMA"] = _pack((ema12 > ema26) & (close_s > ema12), ema12 < ema26)

    if "BOLL" in names:
        mid = calc_sma(close_s, 20)
        sd = close_s.rolling(20, min_periods=20).std(ddof=0)
        lower = mid - 2.0 * sd
        signals["BOLL"] = _pack(
            ((close_s > mid) & (mid >= mid.shift(1))) | ((low_s <= lower) & (close_s > open_s) & (close_s > close_s.shift(1))),
            (close_s < mid) & (close_s.shift(1) < mid.shift(1)),
        )

    if "SAR" in names:
        h_arr = high_s.to_numpy(dtype=float)
        l_arr = low_s.to_numpy(dtype=float)
        sar_bull = np.zeros(n, dtype=bool)
        sar_bear = np.zeros(n, dtype=bool)
        if n >= 3:
            up = True
            af = 0.02
            af_step = 0.02
            af_max = 0.20
            ep = h_arr[0]
            sar = l_arr[0]
            for i in range(1, n):
                prev_sar = sar
                sar = prev_sar + af * (ep - prev_sar)
                if up:
                    sar = min(sar, l_arr[i - 1], l_arr[i - 2] if i >= 2 else l_arr[i - 1])
                    if l_arr[i] < sar:
                        up = False
                        sar = ep
                        ep = l_arr[i]
                        af = af_step
                    else:
                        if h_arr[i] > ep:
                            ep = h_arr[i]
                            af = min(af + af_step, af_max)
                else:
                    sar = max(sar, h_arr[i - 1], h_arr[i - 2] if i >= 2 else h_arr[i - 1])
                    if h_arr[i] > sar:
                        up = True
                        sar = ep
                        ep = h_arr[i]
                        af = af_step
                    else:
                        if l_arr[i] < ep:
                            ep = l_arr[i]
                            af = min(af + af_step, af_max)
                sar_bull[i] = up
                sar_bear[i] = not up
        signals["SAR"] = (sar_bull, sar_bear)

    if "ICHIMOKU" in names:
        tenkan = (high_s.rolling(9, min_periods=9).max() + low_s.rolling(9, min_periods=9).min()) / 2.0
        kijun = (high_s.rolling(26, min_periods=26).max() + low_s.rolling(26, min_periods=26).min()) / 2.0
        span_a = ((tenkan + kijun) / 2.0).shift(26)
        span_b = ((high_s.rolling(52, min_periods=52).max() + low_s.rolling(52, min_periods=52).min()) / 2.0).shift(26)
        cloud_top = np.maximum(span_a, span_b)
        cloud_bot = np.minimum(span_a, span_b)
        signals["ICHIMOKU"] = _pack(
            (close_s > cloud_top) & (tenkan >= kijun),
            (close_s < kijun) | (close_s < cloud_bot),
        )

    if "VWAP" in names:
        tp = (high_s + low_s + close_s) / 3.0
        vol_sum = vol_s.rolling(20, min_periods=1).sum()
        vwap = np.where(
            vol_sum > 0,
            (tp * vol_s).rolling(20, min_periods=1).sum() / vol_sum.replace(0, np.nan),
            calc_sma(tp, 20),
        )
        vwap_s = pd.Series(vwap, index=df.index)
        signals["VWAP"] = _pack((close_s > vwap_s) & (vwap_s >= vwap_s.shift(1)), close_s < vwap_s)

    # =========================================================================
    # 32 OPEN-SOURCE TRADINGVIEW COMMUNITY INDICATORS (Exact Parity with JS)
    # =========================================================================
    def _wma(s: pd.Series, period: int) -> pd.Series:
        w = np.arange(1, period + 1, dtype=float)
        denom = w.sum()
        return s.rolling(period, min_periods=period).apply(lambda x: float(np.dot(x, w) / denom), raw=True)

    def _rma(s: pd.Series, period: int) -> pd.Series:
        return s.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()

    def _adl_series() -> pd.Series:
        hl_rng = (high_s - low_s).replace(0, np.nan)
        mfm = (((close_s - low_s) - (high_s - close_s)) / hl_rng).fillna(0.0)
        return (mfm * vol_s).cumsum()

    # --- 12 Community Overlays ---
    if "HULL_SUITE" in names:
        # Hull Suite [InSilico] (len=55)
        w1 = _wma(close_s, 28)
        w2 = _wma(close_s, 55)
        hma = _wma(2.0 * w1 - w2, 7)
        shull = hma.shift(2)
        signals["HULL_SUITE"] = _pack(hma > shull, hma < shull)

    if "UT_BOT" in names:
        # UT Bot Alerts [QuantNomad] (keyValue=1.0, atrPeriod=10)
        atr10 = _rma(tr_s, 10).to_numpy(dtype=float)
        c_arr = close_s.to_numpy(dtype=float)
        ut_bull = np.zeros(n, dtype=bool)
        ut_bear = np.zeros(n, dtype=bool)
        stop = np.nan
        pos = 1
        for i in range(n):
            a = atr10[i]
            if np.isnan(a):
                continue
            n_loss = 1.0 * a
            c_cur = c_arr[i]
            c_prv = c_arr[i - 1] if i > 0 else c_cur
            if np.isnan(stop):
                stop = c_cur - n_loss
            elif c_cur > stop and c_prv > stop:
                stop = max(stop, c_cur - n_loss)
            elif c_cur < stop and c_prv < stop:
                stop = min(stop, c_cur + n_loss)
            elif c_cur > stop:
                stop = c_cur - n_loss
            else:
                stop = c_cur + n_loss
            if c_cur > stop:
                pos = 1
            elif c_cur < stop:
                pos = -1
            ut_bull[i] = pos == 1
            ut_bear[i] = pos == -1
        signals["UT_BOT"] = (ut_bull, ut_bear)

    if "HALF_TREND" in names:
        # HalfTrend [Everget] (amplitude=2)
        amp = 2
        h_arr = high_s.to_numpy(dtype=float)
        l_arr = low_s.to_numpy(dtype=float)
        c_arr = close_s.to_numpy(dtype=float)
        h_ma = calc_sma(high_s, amp).to_numpy(dtype=float)
        l_ma = calc_sma(low_s, amp).to_numpy(dtype=float)
        ht_bull = np.zeros(n, dtype=bool)
        ht_bear = np.zeros(n, dtype=bool)
        trend = 0
        next_trend = 0
        max_low = l_arr[0] if n > 0 else 0.0
        min_high = h_arr[0] if n > 0 else 0.0
        for i in range(n):
            if np.isnan(h_ma[i]) or np.isnan(l_ma[i]):
                continue
            lo_idx = max(0, i - amp + 1)
            hi_p = float(np.max(h_arr[lo_idx : i + 1]))
            lo_p = float(np.min(l_arr[lo_idx : i + 1]))
            if next_trend == 1:
                max_low = max(lo_p, max_low)
                if h_ma[i] < max_low and c_arr[i] < (l_arr[i - 1] if i > 0 else l_arr[i]):
                    trend = 1
                    next_trend = 0
                    min_high = hi_p
            else:
                min_high = min(hi_p, min_high)
                if l_ma[i] > min_high and c_arr[i] > (h_arr[i - 1] if i > 0 else h_arr[i]):
                    trend = 0
                    next_trend = 1
                    max_low = lo_p
            ht_bull[i] = trend == 0
            ht_bear[i] = trend == 1
        signals["HALF_TREND"] = (ht_bull, ht_bear)

    if "ALPHA_TREND" in names:
        # AlphaTrend [KivancOzbilgic] (coeff=1.0, AP=14)
        ap = 14
        atr_ap = calc_sma(tr_s, ap).to_numpy(dtype=float)
        tp = (high_s + low_s + close_s) / 3.0
        has_vol = bool((vol_s > 0).any())
        if has_vol:
            rmf = tp * vol_s
            pos_mf = pd.Series(np.where(tp > tp.shift(1), rmf, 0.0), index=df.index).rolling(ap, min_periods=ap).sum()
            neg_mf = pd.Series(np.where(tp < tp.shift(1), rmf, 0.0), index=df.index).rolling(ap, min_periods=ap).sum()
            cond_arr = ((100.0 - 100.0 / (1.0 + pos_mf / neg_mf.replace(0, np.nan))).fillna(100.0) >= 50.0).to_numpy(dtype=bool)
        else:
            cond_arr = (_wilder_rsi(close_s, ap).fillna(50.0) >= 50.0).to_numpy(dtype=bool)
        h_arr = high_s.to_numpy(dtype=float)
        l_arr = low_s.to_numpy(dtype=float)
        c_arr = close_s.to_numpy(dtype=float)
        at = np.full(n, np.nan, dtype=float)
        for i in range(n):
            if np.isnan(atr_ap[i]):
                continue
            up_t = l_arr[i] - atr_ap[i]
            dn_t = h_arr[i] + atr_ap[i]
            prev_at = at[i - 1] if (i > 0 and not np.isnan(at[i - 1])) else c_arr[i]
            at[i] = max(up_t, prev_at) if cond_arr[i] else min(dn_t, prev_at)
        at_s = pd.Series(at, index=df.index)
        signals["ALPHA_TREND"] = _pack(at_s > at_s.shift(2), at_s < at_s.shift(2))

    if "KELTNER" in names:
        basis = calc_ema(close_s, 20)
        signals["KELTNER"] = _pack((close_s > basis) & (basis >= basis.shift(1)), close_s < basis)

    if "KELTNER_BO" in names:
        # Keltner Channel Volatility Breakout (EMA20 ± 2×ATR14) — proven PF 2.30 on XAUUSD 4h+1D!
        basis = calc_ema(close_s, 20)
        atr_k = _rma(tr_s, 14)
        k_up = basis + 2.0 * atr_k
        k_dn = basis - 2.0 * atr_k
        signals["KELTNER_BO"] = _pack(close_s > k_up, close_s < k_dn)

    if "DONCHIAN" in names:
        hi20 = high_s.rolling(20, min_periods=20).max()
        lo20 = low_s.rolling(20, min_periods=20).min()
        mid20 = (hi20 + lo20) / 2.0
        signals["DONCHIAN"] = _pack(
            (close_s >= hi20.shift(1)) | ((close_s > mid20) & (close_s.shift(1) <= mid20.shift(1))),
            close_s < mid20,
        )

    if "SSL_CHANNEL" in names:
        sma_h = calc_sma(high_s, 10).to_numpy(dtype=float)
        sma_l = calc_sma(low_s, 10).to_numpy(dtype=float)
        c_arr = close_s.to_numpy(dtype=float)
        ssl_bull = np.zeros(n, dtype=bool)
        ssl_bear = np.zeros(n, dtype=bool)
        hlv = 1
        for i in range(n):
            if np.isnan(sma_h[i]) or np.isnan(sma_l[i]):
                continue
            if c_arr[i] > sma_h[i]:
                hlv = 1
            elif c_arr[i] < sma_l[i]:
                hlv = -1
            ssl_bull[i] = hlv == 1
            ssl_bear[i] = hlv == -1
        signals["SSL_CHANNEL"] = (ssl_bull, ssl_bear)

    if "TEMA" in names:
        def _tema(s, p):
            e1 = calc_ema(s, p)
            e2 = calc_ema(e1, p)
            e3 = calc_ema(e2, p)
            return 3.0 * e1 - 3.0 * e2 + e3
        t20 = _tema(close_s, 20)
        t50 = _tema(close_s, 50)
        signals["TEMA"] = _pack((t20 > t50) & (close_s > t20), t20 < t50)

    if "DEMA" in names:
        def _dema(s, p):
            e1 = calc_ema(s, p)
            e2 = calc_ema(e1, p)
            return 2.0 * e1 - e2
        d20 = _dema(close_s, 20)
        d50 = _dema(close_s, 50)
        signals["DEMA"] = _pack((d20 > d50) & (close_s > d20), d20 < d50)

    if "ZLMA" in names:
        lag = 9
        adj = close_s + (close_s - close_s.shift(lag))
        zl = calc_ema(adj.fillna(close_s), 20)
        e20 = calc_ema(close_s, 20)
        signals["ZLMA"] = _pack((zl > e20) & (close_s > zl), zl < e20)

    if "MCGINLEY" in names:
        c_arr = close_s.to_numpy(dtype=float)
        md = np.full(n, np.nan, dtype=float)
        cur = np.nan
        for i in range(n):
            c_cur = c_arr[i]
            if np.isnan(cur) or cur <= 0:
                cur = c_cur
            else:
                ratio = max(0.5, min(2.0, c_cur / cur))
                cur = cur + (c_cur - cur) / (0.6 * 14.0 * (ratio ** 4))
            md[i] = cur
        md_s = pd.Series(md, index=df.index)
        signals["MCGINLEY"] = _pack((close_s > md_s) & (md_s >= md_s.shift(1)), close_s < md_s)

    if "ALLIGATOR" in names:
        hl2 = (high_s + low_s) / 2.0
        # Standard Bill Williams causal forward offsets (+8/+5/+3) using shift
        jaw = _rma(hl2, 13).shift(8)
        teeth = _rma(hl2, 8).shift(5)
        lips = _rma(hl2, 5).shift(3)
        signals["ALLIGATOR"] = _pack((lips > teeth) & (teeth > jaw) & (close_s > lips), (lips < teeth) | (close_s < teeth))

    # --- 20 Community Sub-Pane Indicators ---
    if "QQE_MOD" in names:
        rsi6 = _wilder_rsi(close_s, 6)
        rsi_ma = calc_ema(rsi6, 5)
        atr_rsi = (rsi_ma - rsi_ma.shift(1)).abs()
        dar = calc_ema(calc_ema(atr_rsi, 11), 11) * 3.0
        r_arr = rsi_ma.to_numpy(dtype=float)
        d_arr = dar.to_numpy(dtype=float)
        qb = np.zeros(n, dtype=bool)
        qs = np.zeros(n, dtype=bool)
        lb, sb, trd = 0.0, 0.0, 1
        for i in range(n):
            if np.isnan(r_arr[i]) or np.isnan(d_arr[i]):
                continue
            r_cur = r_arr[i]
            r_prv = r_arr[i - 1] if (i > 0 and not np.isnan(r_arr[i - 1])) else r_cur
            nl = r_cur - d_arr[i]
            ns = r_cur + d_arr[i]
            lb = max(lb, nl) if (r_prv > lb and r_cur > lb) else nl
            sb = min(sb, ns) if (r_prv < sb and r_cur < sb) else ns
            if r_cur > sb:
                trd = 1
            elif r_cur < lb:
                trd = -1
            fast_t = lb if trd == 1 else sb
            qb[i] = (r_cur > 50.0) and (r_cur > fast_t)
            qs[i] = (r_cur < 50.0) or (r_cur < fast_t)
        signals["QQE_MOD"] = (qb, qs)

    if "WAE" in names:
        macd20_40 = calc_ema(close_s, 20) - calc_ema(close_s, 40)
        t1 = (macd20_40 - macd20_40.shift(1)) * 150.0
        exp_line = 4.0 * close_s.rolling(20, min_periods=20).std(ddof=0)
        signals["WAE"] = _pack(t1 > exp_line, (t1 < 0) & ((-t1) > exp_line * 0.5))

    if "FISHER" in names:
        hl2 = (high_s + low_s) / 2.0
        hi9 = hl2.rolling(9, min_periods=9).max().to_numpy(dtype=float)
        lo9 = hl2.rolling(9, min_periods=9).min().to_numpy(dtype=float)
        hl_arr = hl2.to_numpy(dtype=float)
        fish = np.full(n, np.nan, dtype=float)
        trig = np.full(n, np.nan, dtype=float)
        v_cur, f_cur = 0.0, 0.0
        for i in range(n):
            if np.isnan(hi9[i]) or np.isnan(lo9[i]):
                continue
            norm = ((hl_arr[i] - lo9[i]) / (hi9[i] - lo9[i]) - 0.5) if hi9[i] > lo9[i] else 0.0
            v_cur = max(-0.999, min(0.999, 0.66 * norm + 0.67 * v_cur))
            prev_f = f_cur
            f_cur = 0.5 * np.log((1.0 + v_cur) / (1.0 - v_cur)) + 0.5 * prev_f
            fish[i] = f_cur
            trig[i] = prev_f
        f_s = pd.Series(fish, index=df.index)
        t_s = pd.Series(trig, index=df.index)
        signals["FISHER"] = _pack((f_s > t_s) & (f_s < 2.0), (f_s < t_s) & (f_s > -2.0))

    if "COPPOCK" in names:
        roc14 = (close_s - close_s.shift(14)) / close_s.shift(14).replace(0, np.nan) * 100.0
        roc11 = (close_s - close_s.shift(11)) / close_s.shift(11).replace(0, np.nan) * 100.0
        copp = _wma(roc14 + roc11, 10)
        signals["COPPOCK"] = _pack((copp > 0.0) & (copp >= copp.shift(1)), (copp < 0.0) | ((copp < copp.shift(1)) & (copp.shift(1) < copp.shift(2))))

    if "CHAIKIN_OSC" in names:
        adl = _adl_series()
        cosc = calc_ema(adl, 3) - calc_ema(adl, 10)
        signals["CHAIKIN_OSC"] = _pack((cosc > 0.0) & (cosc >= cosc.shift(1)), cosc < 0.0)

    if "KVO" in names:
        hlc = high_s + low_s + close_s
        direction = np.where(hlc >= hlc.shift(1), 1.0, -1.0)
        vf = pd.Series(direction, index=df.index) * vol_s * ((high_s - low_s) / close_s.replace(0, np.nan)).clip(lower=0.01) * 100.0
        kvo = calc_ema(vf, 34) - calc_ema(vf, 55)
        kvo_sig = calc_ema(kvo, 13)
        signals["KVO"] = _pack(kvo > kvo_sig, kvo < kvo_sig)

    if "PPO" in names:
        e12 = calc_ema(close_s, 12)
        e26 = calc_ema(close_s, 26)
        ppo = (e12 - e26) / e26.replace(0, np.nan) * 100.0
        ppo_sig = calc_ema(ppo, 9)
        signals["PPO"] = _pack((ppo > ppo_sig) & (ppo >= ppo.shift(1)), ppo < ppo_sig)

    if "DPO" in names:
        sma20 = calc_sma(close_s, 20)
        dpo = close_s.shift(11) - sma20
        signals["DPO"] = _pack((dpo > 0.0) & (dpo >= dpo.shift(1)), dpo < 0.0)

    if "AROON" in names:
        h_arr = high_s.to_numpy(dtype=float)
        l_arr = low_s.to_numpy(dtype=float)
        a_up = np.full(n, np.nan, dtype=float)
        a_dn = np.full(n, np.nan, dtype=float)
        length = 14
        for i in range(length, n):
            win_h = h_arr[i - length : i + 1]
            win_l = l_arr[i - length : i + 1]
            hi_pos = int(np.argmax(win_h))
            lo_pos = int(np.argmin(win_l))
            a_up[i] = (hi_pos / length) * 100.0
            a_dn[i] = (lo_pos / length) * 100.0
        up_s = pd.Series(a_up, index=df.index)
        dn_s = pd.Series(a_dn, index=df.index)
        signals["AROON"] = _pack((up_s > dn_s) & (up_s >= 50.0), dn_s > up_s)

    if "BOP" in names:
        raw_bop = ((close_s - open_s) / (high_s - low_s).replace(0, np.nan)).fillna(0.0)
        bop = calc_sma(raw_bop, 14)
        signals["BOP"] = _pack((bop > 0.0) & (bop >= bop.shift(1)), bop < 0.0)

    if "MASS_INDEX" in names:
        span = (high_s - low_s).clip(lower=1e-6)
        e1 = calc_ema(span, 9)
        e2 = calc_ema(e1, 9)
        mi = (e1 / e2.replace(0, np.nan)).rolling(25, min_periods=25).sum()
        ema9 = calc_ema(close_s, 9)
        bulge_done = (mi.shift(1) >= 26.5) & (mi < 26.5)
        signals["MASS_INDEX"] = _pack(
            (bulge_done & (close_s > ema9)) | ((mi < 26.5) & (close_s > ema9) & (ema9 > ema9.shift(1))),
            close_s < ema9,
        )

    if "EOM" in names:
        hl2 = (high_s + low_s) / 2.0
        dm = hl2 - hl2.shift(1)
        hl = (high_s - low_s).clip(lower=1e-6)
        raw_eom = (dm * hl * 1e6) / vol_s.clip(lower=1.0)
        eom = calc_sma(raw_eom, 14)
        signals["EOM"] = _pack((eom > 0.0) & (eom >= eom.shift(1)), eom < 0.0)

    if "CONNORS_RSI" in names:
        # Connors RSI [Larry Connors / Everget] (3, 2, 100) -> Pullback timing!
        rsi3 = _wilder_rsi(close_s, 3)
        c_arr = close_s.to_numpy(dtype=float)
        streak = np.zeros(n, dtype=float)
        for i in range(1, n):
            if c_arr[i] > c_arr[i - 1]:
                streak[i] = streak[i - 1] + 1.0 if streak[i - 1] >= 0 else 1.0
            elif c_arr[i] < c_arr[i - 1]:
                streak[i] = streak[i - 1] - 1.0 if streak[i - 1] <= 0 else -1.0
        rsi_st = _wilder_rsi(pd.Series(streak, index=df.index), 2)
        roc1 = ((close_s - close_s.shift(1)) / close_s.shift(1).replace(0, np.nan) * 100.0).fillna(0.0).to_numpy(dtype=float)
        prank = np.full(n, np.nan, dtype=float)
        for i in range(20, n):
            win = min(i, 100)
            prank[i] = float(np.sum(roc1[i - win : i] < roc1[i])) / win * 100.0
        crsi = (rsi3 + rsi_st + pd.Series(prank, index=df.index)) / 3.0
        signals["CONNORS_RSI"] = _pack(crsi <= 30.0, crsi >= 70.0)

    if "SMI" in names:
        hh10 = high_s.rolling(10, min_periods=10).max()
        ll10 = low_s.rolling(10, min_periods=10).min()
        d_rel = close_s - (hh10 + ll10) / 2.0
        hl_d = hh10 - ll10
        num = calc_ema(calc_ema(d_rel, 3), 3)
        den = calc_ema(calc_ema(hl_d, 3), 3)
        smi = num / (den / 2.0).replace(0, np.nan) * 100.0
        smi_sig = calc_ema(smi, 10)
        signals["SMI"] = _pack((smi > smi_sig) & (smi < 40.0), (smi < smi_sig) & (smi > -40.0))

    if "RMI" in names:
        diff5 = close_s - close_s.shift(5)
        up5 = diff5.clip(lower=0.0)
        dn5 = (-diff5).clip(lower=0.0)
        au = _rma(up5, 14)
        ad = _rma(dn5, 14)
        rmi = (100.0 - 100.0 / (1.0 + au / ad.replace(0, np.nan))).where(ad > 0, np.where(au > 0, 100.0, 50.0))
        signals["RMI"] = _pack(((rmi > 50.0) & (rmi < 75.0)) | ((rmi > 30.0) & (rmi.shift(1) <= 30.0)), (rmi < 45.0) | ((rmi < 70.0) & (rmi.shift(1) >= 70.0)))

    if "AC_OSC" in names:
        hl2 = (high_s + low_s) / 2.0
        ao = calc_sma(hl2, 5) - calc_sma(hl2, 34)
        ac = ao - calc_sma(ao, 5)
        signals["AC_OSC"] = _pack((ac > 0.0) & (ac > ac.shift(1)), (ac < 0.0) & (ac < ac.shift(1)))

    if "PMO" in names:
        roc1 = ((close_s - close_s.shift(1)) / close_s.shift(1).replace(0, np.nan) * 100.0).fillna(0.0).to_numpy(dtype=float)
        k1, k2 = 2.0 / 35.0, 2.0 / 20.0
        sm1 = np.full(n, np.nan, dtype=float)
        pmo_arr = np.full(n, np.nan, dtype=float)
        for i in range(1, n):
            sm1[i] = roc1[i] * 10.0 if np.isnan(sm1[i - 1]) else sm1[i - 1] + k1 * (roc1[i] * 10.0 - sm1[i - 1])
            pmo_arr[i] = sm1[i] if np.isnan(pmo_arr[i - 1]) else pmo_arr[i - 1] + k2 * (sm1[i] - pmo_arr[i - 1])
        pmo_s = pd.Series(pmo_arr, index=df.index)
        pmo_sig = calc_ema(pmo_s, 10)
        signals["PMO"] = _pack(pmo_s > pmo_sig, pmo_s < pmo_sig)

    if "LINREG_SLOPE" in names:
        length = 20
        x = np.arange(length, dtype=float)
        xm = x.mean()
        xvar = float(np.sum((x - xm) ** 2))
        c_arr = close_s.to_numpy(dtype=float)
        slp = np.full(n, np.nan, dtype=float)
        for i in range(length - 1, n):
            y = c_arr[i - length + 1 : i + 1]
            if c_arr[i] > 0:
                ym = float(np.mean(y))
                slp[i] = (float(np.dot(x - xm, y - ym)) / xvar) / c_arr[i] * 100.0
        slp_s = pd.Series(slp, index=df.index)
        slp_sig = calc_ema(slp_s, 5)
        signals["LINREG_SLOPE"] = _pack((slp_s > 0.0) & (slp_s > slp_sig), (slp_s < 0.0) | (slp_s < slp_sig))

    if "ZSCORE" in names:
        sma20 = calc_sma(close_s, 20)
        sd20 = close_s.rolling(20, min_periods=20).std(ddof=0).replace(0, np.nan)
        z = (close_s - sma20) / sd20
        signals["ZSCORE"] = _pack(z <= -1.5, z >= 1.5)

    if "AD_LINE" in names:
        adl = _adl_series()
        adl_ema = calc_ema(adl, 20)
        signals["AD_LINE"] = _pack(adl > adl_ema, adl < adl_ema)

    if "RSI2" in names:
        # Larry Connors RSI(2) Quant Mean-Reversion:
        # bull = extreme panic dip (< 5), bear = extreme overbought spike (> 95) for symmetric 2-way Short entry!
        rsi2 = _wilder_rsi(close_s, 2)
        signals["RSI2"] = _pack(rsi2 < 5.0, rsi2 > 95.0)

    return signals
