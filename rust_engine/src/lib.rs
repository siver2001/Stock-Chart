use std::fmt::Write as FmtWrite;

// Global buffer storing the latest JSON result produced by run_backtest_json
static mut RESULT_BUF: Vec<u8> = Vec::new();

#[no_mangle]
pub extern "C" fn alloc_f64(len: usize) -> *mut f64 {
    let mut v = Vec::<f64>::with_capacity(len);
    let ptr = v.as_mut_ptr();
    std::mem::forget(v);
    ptr
}

#[no_mangle]
pub extern "C" fn free_f64(ptr: *mut f64, len: usize) {
    if !ptr.is_null() {
        unsafe {
            let _ = Vec::from_raw_parts(ptr, 0, len);
        }
    }
}

#[no_mangle]
pub extern "C" fn alloc_u8(len: usize) -> *mut u8 {
    let mut v = Vec::<u8>::with_capacity(len);
    let ptr = v.as_mut_ptr();
    std::mem::forget(v);
    ptr
}

#[no_mangle]
pub extern "C" fn free_u8(ptr: *mut u8, len: usize) {
    if !ptr.is_null() {
        unsafe {
            let _ = Vec::from_raw_parts(ptr, 0, len);
        }
    }
}

#[no_mangle]
pub extern "C" fn get_result_ptr() -> *const u8 {
    unsafe { (*std::ptr::addr_of!(RESULT_BUF)).as_ptr() }
}

#[no_mangle]
pub extern "C" fn get_result_len() -> usize {
    unsafe { (*std::ptr::addr_of!(RESULT_BUF)).len() }
}

// ============================================================================
// Math & Date Helpers (Exact Python / Pandas Parity)
// ============================================================================

#[inline]
fn round_np(val: f64, ndigits: i32) -> f64 {
    if !val.is_finite() {
        return 0.0;
    }
    let out = if ndigits <= 0 {
        val.round_ties_even()
    } else {
        let scale = 10_f64.powi(ndigits);
        (val * scale).round_ties_even() / scale
    };
    if out == 0.0 { 0.0 } else { out }
}

#[inline]
fn round_py(val: f64, ndigits: i32) -> f64 {
    if !val.is_finite() {
        return 0.0;
    }
    let out = if ndigits <= 0 {
        val.round_ties_even()
    } else {
        let s = format!("{:.*}", ndigits as usize, val);
        s.parse::<f64>().unwrap_or(val)
    };
    if out == 0.0 { 0.0 } else { out }
}

fn fmt_num(val: f64, ndigits: i32) -> String {
    if !val.is_finite() {
        return "0".to_string();
    }
    if ndigits <= 0 {
        let r = val.round_ties_even();
        let clean = if r == 0.0 { 0.0 } else { r };
        format!("{}", clean as i64)
    } else {
        let r = round_py(val, ndigits);
        format!("{:.*}", ndigits as usize, r)
    }
}

fn fmt_np(val: f64, ndigits: i32) -> String {
    if !val.is_finite() {
        return "0".to_string();
    }
    if ndigits <= 0 {
        let r = val.round_ties_even();
        let clean = if r == 0.0 { 0.0 } else { r };
        format!("{}", clean as i64)
    } else {
        let r = round_np(val, ndigits);
        format!("{:.*}", ndigits as usize, r)
    }
}

fn ts_ms_to_ymd(ts_ms: i64) -> String {
    // Howard Hinnant's exact civil_from_days algorithm (UTC, matching pandas.to_datetime(unit="ms"))
    let z = ts_ms.div_euclid(86_400_000) + 719_468;
    let era = if z >= 0 { z } else { z - 146_096 } / 146_097;
    let doe = (z - era * 146_097) as u64;
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365;
    let y = (yoe as i64) + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    let yr = if m <= 2 { y + 1 } else { y };
    format!("{:04}-{:02}-{:02}", yr, m, d)
}

fn ts_ms_to_ymd_hm(ts_ms: i64) -> String {
    let rem_ms = ts_ms.rem_euclid(86_400_000);
    let total_min = rem_ms / 60_000;
    let hh = total_min / 60;
    let mm = total_min % 60;
    format!("{} {:02}:{:02}", ts_ms_to_ymd(ts_ms), hh, mm)
}

fn calc_ema(vals: &[f64], length: usize, min_periods: usize) -> Vec<f64> {
    let n = vals.len();
    let mut out = vec![f64::NAN; n];
    if length == 0 || n == 0 {
        return out;
    }
    let alpha = 2.0 / (length as f64 + 1.0);
    let one_m = 1.0 - alpha;
    let mut has_state = false;
    let mut ema = 0.0;
    let mut nobs: usize = 0;

    for i in 0..n {
        let v = vals[i];
        if !v.is_nan() {
            if !has_state {
                ema = v;
                has_state = true;
            } else {
                ema = alpha * v + one_m * ema;
            }
            nobs += 1;
        }
        if has_state && nobs >= min_periods {
            out[i] = ema;
        }
    }
    out
}

fn calc_sma(vals: &[f64], length: usize, min_periods: usize) -> Vec<f64> {
    let n = vals.len();
    let mut out = vec![f64::NAN; n];
    if length == 0 || n == 0 {
        return out;
    }
    for i in 0..n {
        let start = if i + 1 >= length { i + 1 - length } else { 0 };
        let mut sum = 0.0;
        let mut cnt: usize = 0;
        for j in start..=i {
            let v = vals[j];
            if !v.is_nan() {
                sum += v;
                cnt += 1;
            }
        }
        if cnt >= min_periods {
            out[i] = sum / (cnt as f64);
        }
    }
    out
}

fn calc_rolling_std_ddof0(vals: &[f64], length: usize) -> Vec<f64> {
    let n = vals.len();
    let mut out = vec![f64::NAN; n];
    if length == 0 || n < length {
        return out;
    }
    for i in (length - 1)..n {
        let start = i + 1 - length;
        let mut sum = 0.0;
        let mut ok = true;
        for j in start..=i {
            if vals[j].is_nan() {
                ok = false;
                break;
            }
            sum += vals[j];
        }
        if !ok {
            continue;
        }
        let mean = sum / (length as f64);
        let mut var = 0.0;
        for j in start..=i {
            let d = vals[j] - mean;
            var += d * d;
        }
        out[i] = (var / (length as f64)).sqrt();
    }
    out
}

fn calc_rolling_max(vals: &[f64], length: usize) -> Vec<f64> {
    let n = vals.len();
    let mut out = vec![f64::NAN; n];
    if length == 0 || n < length {
        return out;
    }
    for i in (length - 1)..n {
        let start = i + 1 - length;
        let mut mx = f64::NEG_INFINITY;
        let mut ok = true;
        for j in start..=i {
            if vals[j].is_nan() {
                ok = false;
                break;
            }
            if vals[j] > mx {
                mx = vals[j];
            }
        }
        if ok {
            out[i] = mx;
        }
    }
    out
}

fn calc_rolling_min(vals: &[f64], length: usize) -> Vec<f64> {
    let n = vals.len();
    let mut out = vec![f64::NAN; n];
    if length == 0 || n < length {
        return out;
    }
    for i in (length - 1)..n {
        let start = i + 1 - length;
        let mut mn = f64::INFINITY;
        let mut ok = true;
        for j in start..=i {
            if vals[j].is_nan() {
                ok = false;
                break;
            }
            if vals[j] < mn {
                mn = vals[j];
            }
        }
        if ok {
            out[i] = mn;
        }
    }
    out
}

// ============================================================================
// Core 6 Indicators (Exact Parity with backend/indicators.py)
// ============================================================================

fn compute_cm_macd(closes: &[f64], fast: usize, slow: usize, sig: usize) -> (Vec<f64>, Vec<f64>, Vec<f64>) {
    let n = closes.len();
    let fast_ma = calc_ema(closes, fast, fast);
    let slow_ma = calc_ema(closes, slow, slow);
    let mut macd = vec![f64::NAN; n];
    for i in 0..n {
        if !fast_ma[i].is_nan() && !slow_ma[i].is_nan() {
            macd[i] = fast_ma[i] - slow_ma[i];
        }
    }
    let signal = calc_sma(&macd, sig, sig);
    let mut hist = vec![f64::NAN; n];
    for i in 0..n {
        if !macd[i].is_nan() && !signal[i].is_nan() {
            hist[i] = macd[i] - signal[i];
        }
    }
    (macd, signal, hist)
}

fn compute_adx_di(highs: &[f64], lows: &[f64], closes: &[f64], length: usize) -> (Vec<f64>, Vec<f64>, Vec<f64>) {
    let n = closes.len();
    let mut tr = vec![0.0; n];
    let mut dmp = vec![0.0; n];
    let mut dmm = vec![0.0; n];
    for i in 0..n {
        if i == 0 {
            tr[i] = highs[i] - lows[i];
        } else {
            let hl = highs[i] - lows[i];
            let hc = (highs[i] - closes[i - 1]).abs();
            let lc = (lows[i] - closes[i - 1]).abs();
            tr[i] = hl.max(hc).max(lc);
            let up_move = highs[i] - highs[i - 1];
            let dn_move = lows[i - 1] - lows[i];
            if up_move > dn_move && up_move > 0.0 {
                dmp[i] = up_move;
            }
            if dn_move > up_move && dn_move > 0.0 {
                dmm[i] = dn_move;
            }
        }
    }
    let mut s_tr = vec![0.0; n];
    let mut s_dmp = vec![0.0; n];
    let mut s_dmm = vec![0.0; n];
    let len_f = length as f64;
    for i in 0..n {
        if i == 0 {
            s_tr[i] = tr[i];
            s_dmp[i] = dmp[i];
            s_dmm[i] = dmm[i];
        } else {
            s_tr[i] = s_tr[i - 1] - (s_tr[i - 1] / len_f) + tr[i];
            s_dmp[i] = s_dmp[i - 1] - (s_dmp[i - 1] / len_f) + dmp[i];
            s_dmm[i] = s_dmm[i - 1] - (s_dmm[i - 1] / len_f) + dmm[i];
        }
    }
    let mut di_plus = vec![0.0; n];
    let mut di_minus = vec![0.0; n];
    let mut dx = vec![0.0; n];
    for i in 0..n {
        if s_tr[i] > 0.0 {
            di_plus[i] = (s_dmp[i] / s_tr[i]) * 100.0;
            di_minus[i] = (s_dmm[i] / s_tr[i]) * 100.0;
        }
        let sum = di_plus[i] + di_minus[i];
        if sum > 0.0 {
            dx[i] = ((di_plus[i] - di_minus[i]).abs() / sum) * 100.0;
        }
    }
    let adx = calc_sma(&dx, length, length);
    (di_plus, di_minus, adx)
}

fn compute_weis_wave(closes: &[f64], trend_len: usize) -> Vec<i32> {
    let n = closes.len();
    let mut mov = vec![0i32; n];
    let mut trend = vec![0i32; n];
    let mut wave = vec![1i32; n];
    let l = trend_len.max(1);
    for i in 0..n {
        if i == 0 {
            mov[i] = 0;
            trend[i] = 0;
            wave[i] = 1;
        } else {
            mov[i] = if closes[i] > closes[i - 1] {
                1
            } else if closes[i] < closes[i - 1] {
                -1
            } else {
                0
            };
            trend[i] = if mov[i] != 0 && mov[i] != mov[i - 1] {
                mov[i]
            } else {
                trend[i - 1]
            };
            let mut is_trending = false;
            if i >= l {
                let mut mx = f64::NEG_INFINITY;
                let mut mn = f64::INFINITY;
                for j in (i - l)..i {
                    if closes[j] > mx { mx = closes[j]; }
                    if closes[j] < mn { mn = closes[j]; }
                }
                if closes[i] > mx || closes[i] < mn {
                    is_trending = true;
                }
            }
            if trend[i] != 0 && trend[i] != wave[i - 1] && is_trending {
                wave[i] = trend[i];
            } else {
                wave[i] = wave[i - 1];
            }
        }
    }
    wave
}

fn compute_supertrend(highs: &[f64], lows: &[f64], closes: &[f64], period: usize, mult: f64) -> Vec<i32> {
    let n = closes.len();
    let mut tr = vec![0.0; n];
    tr[0] = highs[0] - lows[0];
    for i in 1..n {
        let hl = highs[i] - lows[i];
        let hc = (highs[i] - closes[i - 1]).abs();
        let lc = (lows[i] - closes[i - 1]).abs();
        tr[i] = hl.max(hc).max(lc);
    }
    let mut atr = vec![0.0; n];
    if n >= period && period > 0 {
        let mut s = 0.0;
        for i in 0..period {
            s += tr[i];
        }
        atr[period - 1] = s / (period as f64);
        for i in period..n {
            atr[i] = (atr[i - 1] * ((period - 1) as f64) + tr[i]) / (period as f64);
        }
    }
    let mut upper_band = vec![0.0; n];
    let mut lower_band = vec![0.0; n];
    let mut trend = vec![1i32; n];
    for i in 0..n {
        if i == 0 || i + 1 < period {
            upper_band[i] = highs[i];
            lower_band[i] = lows[i];
            trend[i] = 1;
            continue;
        }
        let hl2 = (highs[i] + lows[i]) / 2.0;
        let basic_upper = hl2 + mult * atr[i];
        let basic_lower = hl2 - mult * atr[i];
        let prev_upper = upper_band[i - 1];
        let prev_lower = lower_band[i - 1];
        let prev_close = closes[i - 1];
        let prev_trend = trend[i - 1];

        let curr_upper = if basic_upper < prev_upper || prev_close > prev_upper {
            basic_upper
        } else {
            prev_upper
        };
        let curr_lower = if basic_lower > prev_lower || prev_close < prev_lower {
            basic_lower
        } else {
            prev_lower
        };
        let curr_trend = if prev_trend == 1 {
            if closes[i] < curr_lower { -1 } else { 1 }
        } else {
            if closes[i] > curr_upper { 1 } else { -1 }
        };
        upper_band[i] = curr_upper;
        lower_band[i] = curr_lower;
        trend[i] = curr_trend;
    }
    trend
}

fn compute_squeeze(highs: &[f64], lows: &[f64], closes: &[f64], length: usize) -> (Vec<f64>, Vec<i32>) {
    let n = closes.len();
    let basis = calc_sma(closes, length, length);
    let hh = calc_rolling_max(highs, length);
    let ll = calc_rolling_min(lows, length);

    let mut delta_vals = vec![0.0; n];
    for i in 0..n {
        if !hh[i].is_nan() && !ll[i].is_nan() && !basis[i].is_nan() {
            let donchian_mid = (hh[i] + ll[i]) / 2.0;
            delta_vals[i] = closes[i] - (donchian_mid + basis[i]) / 2.0;
        }
    }

    let len_f = length as f64;
    let mut sum_x = 0.0;
    let mut sum_x2 = 0.0;
    for k in 0..length {
        let kf = k as f64;
        sum_x += kf;
        sum_x2 += kf * kf;
    }
    let denom = len_f * sum_x2 - sum_x * sum_x;
    let mut weights = vec![0.0; length];
    for k in 0..length {
        let kf = k as f64;
        weights[k] = (1.0 / len_f) + ((len_f * kf - sum_x) * (len_f - 1.0) / (2.0 * denom));
    }

    let mut mom = vec![0.0; n];
    if n >= length {
        for i in (length - 1)..n {
            let start = i + 1 - length;
            let mut dot = 0.0;
            for k in 0..length {
                dot += weights[k] * delta_vals[start + k];
            }
            mom[i] = dot;
        }
    }

    let mut color = vec![0i32; n];
    for i in 0..n {
        let prev = if i > 0 { mom[i - 1] } else { 0.0 };
        if mom[i] > 0.0 {
            color[i] = if mom[i] >= prev { 1 } else { 2 };
        } else {
            color[i] = if mom[i] <= prev { 3 } else { 4 };
        }
    }
    (mom, color)
}

fn compute_wavetrend(highs: &[f64], lows: &[f64], closes: &[f64], chlen: usize, avglen: usize) -> (Vec<f64>, Vec<f64>) {
    let n = closes.len();
    let mut ap = vec![0.0; n];
    for i in 0..n {
        ap[i] = (highs[i] + lows[i] + closes[i]) / 3.0;
    }
    let esa = calc_ema(&ap, chlen, 1);
    let mut diff_abs = vec![0.0; n];
    for i in 0..n {
        diff_abs[i] = (ap[i] - esa[i]).abs();
    }
    let d = calc_ema(&diff_abs, chlen, 1);
    let mut ci = vec![0.0; n];
    for i in 0..n {
        let dc = if d[i] == 0.0 { 1e-9 } else { d[i] };
        ci[i] = (ap[i] - esa[i]) / (0.015 * dc);
    }
    let wt1 = calc_ema(&ci, avglen, 1);
    let wt2 = calc_sma(&wt1, 4, 4);
    (wt1, wt2)
}

// ============================================================================
// Extra 10 Verified Indicators (Exact Parity with compute_extra_indicator_signals)
// ID mapping:
//  0 = BOLL, 1 = SAR, 2 = TSI, 3 = OBV, 4 = WR,
//  5 = CCI, 6 = RSI, 7 = MA, 8 = EMA, 9 = ICHIMOKU
// ============================================================================

fn extra_id_name(id: u8) -> &'static str {
    match id {
        0 => "BOLL",
        1 => "SAR",
        2 => "TSI",
        3 => "OBV",
        4 => "WR",
        5 => "CCI",
        6 => "RSI",
        7 => "MA",
        8 => "EMA",
        9 => "ICHIMOKU",
        _ => "",
    }
}

fn compute_extra_signal(
    id: u8,
    opens: &[f64],
    highs: &[f64],
    lows: &[f64],
    closes: &[f64],
    vols: &[f64],
) -> (Vec<bool>, Vec<bool>) {
    let n = closes.len();
    let mut bull = vec![false; n];
    let mut bear = vec![false; n];

    match id {
        // 0: BOLL
        0 => {
            let mid = calc_sma(closes, 20, 20);
            let sd = calc_rolling_std_ddof0(closes, 20);
            for i in 0..n {
                if !mid[i].is_nan() && !sd[i].is_nan() {
                    let lower = mid[i] - 2.0 * sd[i];
                    let mid_prev = if i > 0 { mid[i - 1] } else { f64::NAN };
                    let c_prev = if i > 0 { closes[i - 1] } else { f64::NAN };
                    let b1 = (closes[i] > mid[i]) && (!mid_prev.is_nan() && mid[i] >= mid_prev);
                    let b2 = (lows[i] <= lower) && (closes[i] > opens[i]) && (!c_prev.is_nan() && closes[i] > c_prev);
                    bull[i] = b1 || b2;
                    bear[i] = (closes[i] < mid[i]) && (!c_prev.is_nan() && !mid_prev.is_nan() && c_prev < mid_prev);
                }
            }
        }
        // 1: SAR
        1 => {
            if n >= 3 {
                let mut up = true;
                let mut af = 0.02_f64;
                let af_step = 0.02_f64;
                let af_max = 0.20_f64;
                let mut ep = highs[0];
                let mut sar = lows[0];
                for i in 1..n {
                    let prev_sar = sar;
                    sar = prev_sar + af * (ep - prev_sar);
                    if up {
                        let l2 = if i >= 2 { lows[i - 2] } else { lows[i - 1] };
                        sar = sar.min(lows[i - 1]).min(l2);
                        if lows[i] < sar {
                            up = false;
                            sar = ep;
                            ep = lows[i];
                            af = af_step;
                        } else if highs[i] > ep {
                            ep = highs[i];
                            af = (af + af_step).min(af_max);
                        }
                    } else {
                        let h2 = if i >= 2 { highs[i - 2] } else { highs[i - 1] };
                        sar = sar.max(highs[i - 1]).max(h2);
                        if highs[i] > sar {
                            up = true;
                            sar = ep;
                            ep = highs[i];
                            af = af_step;
                        } else if lows[i] < ep {
                            ep = lows[i];
                            af = (af + af_step).min(af_max);
                        }
                    }
                    bull[i] = up;
                    bear[i] = !up;
                }
            }
        }
        // 2: TSI
        2 => {
            let mut pc = vec![0.0; n];
            let mut apc = vec![0.0; n];
            for i in 0..n {
                let prev = if i > 0 { closes[i - 1] } else { closes[0] };
                pc[i] = closes[i] - prev;
                apc[i] = pc[i].abs();
            }
            let ds_pc = calc_ema(&calc_ema(&pc, 25, 25), 13, 13);
            let ds_apc = calc_ema(&calc_ema(&apc, 25, 25), 13, 13);
            let mut tsi = vec![f64::NAN; n];
            for i in 0..n {
                if !ds_pc[i].is_nan() && !ds_apc[i].is_nan() && ds_apc[i] != 0.0 {
                    tsi[i] = 100.0 * ds_pc[i] / ds_apc[i];
                }
            }
            let tsi_sig = calc_ema(&tsi, 13, 13);
            for i in 0..n {
                if !tsi[i].is_nan() && !tsi_sig[i].is_nan() {
                    bull[i] = tsi[i] > tsi_sig[i];
                    bear[i] = tsi[i] < tsi_sig[i];
                }
            }
        }
        // 3: OBV
        3 => {
            let mut obv = vec![0.0; n];
            let mut acc = 0.0;
            for i in 0..n {
                let prev = if i > 0 { closes[i - 1] } else { closes[0] };
                let step = if closes[i] > prev {
                    vols[i]
                } else if closes[i] < prev {
                    -vols[i]
                } else {
                    0.0
                };
                acc += step;
                obv[i] = acc;
            }
            let obv_ma = calc_sma(&obv, 20, 20);
            for i in 0..n {
                if !obv_ma[i].is_nan() {
                    bull[i] = obv[i] > obv_ma[i];
                    bear[i] = obv[i] < obv_ma[i];
                }
            }
        }
        // 4: WR (Williams %R 14)
        4 => {
            let hh14 = calc_rolling_max(highs, 14);
            let ll14 = calc_rolling_min(lows, 14);
            for i in 0..n {
                if !hh14[i].is_nan() && !ll14[i].is_nan() {
                    let denom = hh14[i] - ll14[i];
                    if denom != 0.0 {
                        let wr = -100.0 * (hh14[i] - closes[i]) / denom;
                        bull[i] = wr <= -80.0;
                        bear[i] = wr >= -20.0;
                    }
                }
            }
        }
        // 5: CCI (20)
        5 => {
            let mut tp = vec![0.0; n];
            for i in 0..n {
                tp[i] = (highs[i] + lows[i] + closes[i]) / 3.0;
            }
            let tp_sma = calc_sma(&tp, 20, 20);
            for i in 19..n {
                let start = i + 1 - 20;
                let mean = tp_sma[i];
                let mut mad = 0.0;
                for j in start..=i {
                    mad += (tp[j] - mean).abs();
                }
                mad /= 20.0;
                if mad != 0.0 {
                    let cci = (tp[i] - mean) / (0.015 * mad);
                    bull[i] = cci <= -100.0;
                    bear[i] = cci >= 80.0;
                }
            }
        }
        // 6: RSI (Wilder 14)
        6 => {
            let mut rsi = vec![f64::NAN; n];
            let mut avg_g = 0.0;
            let mut avg_l = 0.0;
            let period = 14usize;
            for i in 1..n {
                let diff = closes[i] - closes[i - 1];
                let g = if diff > 0.0 { diff } else { 0.0 };
                let l = if diff < 0.0 { -diff } else { 0.0 };
                if i <= period {
                    avg_g += g;
                    avg_l += l;
                    if i == period {
                        avg_g /= period as f64;
                        avg_l /= period as f64;
                        rsi[i] = if avg_l == 0.0 { 100.0 } else { 100.0 - 100.0 / (1.0 + avg_g / avg_l) };
                    }
                } else {
                    avg_g = (avg_g * ((period - 1) as f64) + g) / (period as f64);
                    avg_l = (avg_l * ((period - 1) as f64) + l) / (period as f64);
                    rsi[i] = if avg_l == 0.0 { 100.0 } else { 100.0 - 100.0 / (1.0 + avg_g / avg_l) };
                }
            }
            for i in 0..n {
                if !rsi[i].is_nan() {
                    let prev = if i > 0 { rsi[i - 1] } else { f64::NAN };
                    bull[i] = (rsi[i] > 50.0 && rsi[i] < 75.0)
                        || (rsi[i] > 30.0 && !prev.is_nan() && prev <= 30.0);
                    bear[i] = (rsi[i] < 70.0 && !prev.is_nan() && prev >= 70.0)
                        || (rsi[i] < 45.0);
                }
            }
        }
        // 7: MA (20 / 50)
        7 => {
            let sma20 = calc_sma(closes, 20, 20);
            let sma50 = calc_sma(closes, 50, 50);
            for i in 0..n {
                if !sma20[i].is_nan() && !sma50[i].is_nan() {
                    bull[i] = closes[i] > sma20[i] && sma20[i] > sma50[i];
                    bear[i] = closes[i] < sma20[i] || sma20[i] < sma50[i];
                }
            }
        }
        // 8: EMA (12 / 26)
        8 => {
            let ema12 = calc_ema(closes, 12, 12);
            let ema26 = calc_ema(closes, 26, 26);
            for i in 0..n {
                if !ema12[i].is_nan() && !ema26[i].is_nan() {
                    bull[i] = ema12[i] > ema26[i] && closes[i] > ema12[i];
                    bear[i] = ema12[i] < ema26[i];
                }
            }
        }
        // 9: ICHIMOKU
        9 => {
            let h9 = calc_rolling_max(highs, 9);
            let l9 = calc_rolling_min(lows, 9);
            let h26 = calc_rolling_max(highs, 26);
            let l26 = calc_rolling_min(lows, 26);
            let h52 = calc_rolling_max(highs, 52);
            let l52 = calc_rolling_min(lows, 52);
            let mut tenkan = vec![f64::NAN; n];
            let mut kijun = vec![f64::NAN; n];
            let mut raw_a = vec![f64::NAN; n];
            let mut raw_b = vec![f64::NAN; n];
            for i in 0..n {
                if !h9[i].is_nan() && !l9[i].is_nan() {
                    tenkan[i] = (h9[i] + l9[i]) / 2.0;
                }
                if !h26[i].is_nan() && !l26[i].is_nan() {
                    kijun[i] = (h26[i] + l26[i]) / 2.0;
                }
                if !tenkan[i].is_nan() && !kijun[i].is_nan() {
                    raw_a[i] = (tenkan[i] + kijun[i]) / 2.0;
                }
                if !h52[i].is_nan() && !l52[i].is_nan() {
                    raw_b[i] = (h52[i] + l52[i]) / 2.0;
                }
            }
            for i in 0..n {
                let sa = if i >= 26 { raw_a[i - 26] } else { f64::NAN };
                let sb = if i >= 26 { raw_b[i - 26] } else { f64::NAN };
                let c_top = if !sa.is_nan() && !sb.is_nan() { sa.max(sb) } else { f64::NAN };
                let c_bot = if !sa.is_nan() && !sb.is_nan() { sa.min(sb) } else { f64::NAN };
                if !c_top.is_nan() && !tenkan[i].is_nan() && !kijun[i].is_nan() {
                    bull[i] = closes[i] > c_top && tenkan[i] >= kijun[i];
                }
                let b1 = !kijun[i].is_nan() && closes[i] < kijun[i];
                let b2 = !c_bot.is_nan() && closes[i] < c_bot;
                bear[i] = b1 || b2;
            }
        }
        _ => {}
    }

    (bull, bear)
}

struct TradeRec {
    entry_time: i64,
    exit_time: i64,
    shares: f64,
    entry_price: f64,
    exit_price: f64,
    fees_and_tax: f64,
    net_pnl: f64,
    pnl_pct: f64,
    holding_bars: i32,
    exit_reason: String,
}

// Config array layout (28 f64 values):
//  0: initial_capital
//  1: lot_size
//  2: buy_fee_rate
//  3: sell_fee_rate
//  4: sell_tax_rate
//  5: slippage_rate
//  6: enforce_t_plus_2 (0/1)
//  7: execution_mode (0 = next_open, 1 = same_close)
//  8: is_global (0/1)
//  9: macd_fast
// 10: macd_slow
// 11: macd_signal
// 12: adx_length
// 13: adx_threshold
// 14: ww_trend_len
// 15: st_period
// 16: st_mult
// 17: sqz_length
// 18: wt_chlen
// 19: wt_avglen
// 20: toggles_mask (bit0=macd, bit1=adx, bit2=ww, bit3=st, bit4=sqz, bit5=wt)
// 21: combine_mode (0=AND, 1=OR, 2=MAJORITY)
// 22: exit_mode (0=macd_or_di, 1=macd_cross, 2=any_bearish, 3=supertrend, 4=squeeze, 5=wavetrend, 6=selected_bearish, 7=pullback_rebound)
// 23: stop_loss_pct
// 24: take_profit_pct
// 25: trailing_stop_pct
// 26: sl_on_close (0/1)
// 27: use_ma100_filter (0/1)
#[no_mangle]
pub extern "C" fn run_backtest_json(
    n: usize,
    ts_ptr: *const f64,
    open_ptr: *const f64,
    high_ptr: *const f64,
    low_ptr: *const f64,
    close_ptr: *const f64,
    vol_ptr: *const f64,
    cfg_ptr: *const f64,
    extra_ids_ptr: *const u8,
    extra_len: usize,
) -> i32 {
    if n < 40
        || ts_ptr.is_null()
        || open_ptr.is_null()
        || high_ptr.is_null()
        || low_ptr.is_null()
        || close_ptr.is_null()
        || vol_ptr.is_null()
        || cfg_ptr.is_null()
    {
        return -1;
    }

    let (ts_f, opens, highs, lows, closes, vols, cfg, extra_ids) = unsafe {
        (
            std::slice::from_raw_parts(ts_ptr, n),
            std::slice::from_raw_parts(open_ptr, n),
            std::slice::from_raw_parts(high_ptr, n),
            std::slice::from_raw_parts(low_ptr, n),
            std::slice::from_raw_parts(close_ptr, n),
            std::slice::from_raw_parts(vol_ptr, n),
            std::slice::from_raw_parts(cfg_ptr, 28),
            if extra_len > 0 && !extra_ids_ptr.is_null() {
                std::slice::from_raw_parts(extra_ids_ptr, extra_len)
            } else {
                &[]
            },
        )
    };

    let initial_capital = cfg[0];
    let lot_size = cfg[1] as i64;
    let buy_fee_rate = cfg[2];
    let sell_fee_rate = cfg[3];
    let sell_tax_rate = cfg[4];
    let slippage_rate = cfg[5];
    let enforce_t_plus_2 = cfg[6] >= 0.5;
    let same_close = cfg[7] >= 0.5;
    let is_global = cfg[8] >= 0.5;

    let macd_fast = cfg[9].max(2.0) as usize;
    let macd_slow = cfg[10].max(3.0) as usize;
    let macd_signal = cfg[11].max(2.0) as usize;
    let adx_length = cfg[12].max(2.0) as usize;
    let adx_threshold = cfg[13];
    let ww_trend_len = cfg[14].max(1.0) as usize;
    let st_period = cfg[15].max(1.0) as usize;
    let st_mult = cfg[16];
    let sqz_length = cfg[17].max(5.0) as usize;
    let wt_chlen = cfg[18].max(2.0) as usize;
    let wt_avglen = cfg[19].max(2.0) as usize;

    let toggles = cfg[20] as u32;
    let use_macd = (toggles & 1) != 0;
    let use_adx = (toggles & 2) != 0;
    let use_weis_wave = (toggles & 4) != 0;
    let use_supertrend = (toggles & 8) != 0;
    let use_squeeze = (toggles & 16) != 0;
    let use_wavetrend = (toggles & 32) != 0;

    let combine_mode = cfg[21] as i32; // 0=AND, 1=OR, 2=MAJORITY
    let exit_mode = cfg[22] as i32;
    let stop_loss_pct = cfg[23];
    let take_profit_pct = cfg[24];
    let trailing_stop_pct = cfg[25];
    let sl_on_close = cfg[26] >= 0.5;
    let use_ma100_filter = cfg[27] >= 0.5;

    let (cm_macd, cm_signal, cm_hist) = compute_cm_macd(closes, macd_fast, macd_slow, macd_signal);
    let (di_plus, di_minus, adx) = compute_adx_di(highs, lows, closes, adx_length);
    let ww_wave = compute_weis_wave(closes, ww_trend_len);
    let st_trend = compute_supertrend(highs, lows, closes, st_period, st_mult);
    let (sqz_mom, sqz_color) = compute_squeeze(highs, lows, closes, sqz_length);
    let (wt1, wt2) = compute_wavetrend(highs, lows, closes, wt_chlen, wt_avglen);

    // Compute requested extra indicators preserving exact order
    let mut extra_sigs: Vec<(u8, Vec<bool>, Vec<bool>)> = Vec::with_capacity(extra_ids.len());
    for &eid in extra_ids {
        let (b, s) = compute_extra_signal(eid, opens, highs, lows, closes, vols);
        extra_sigs.push((eid, b, s));
    }

    let sma100 = calc_sma(closes, 100, 50);

    // Warmup (exact parity with backtester.py:130-139)
    let needs_long_warmup = extra_ids.iter().any(|&id| id == 2 || id == 7 || id == 9); // TSI, MA, ICHIMOKU
    let warmup = (macd_slow + macd_signal)
        .max(adx_length * 2)
        .max(sqz_length + 5)
        .max(if needs_long_warmup { 52 } else { 35 });

    let min_hold_bars: i32 = if enforce_t_plus_2 && !is_global { 2 } else { 0 };

    // Median close for price_dec (exact np.nanmedian)
    let mut valid_closes: Vec<f64> = closes.iter().copied().filter(|x| !x.is_nan()).collect();
    valid_closes.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
    let med_close = if valid_closes.is_empty() {
        1000.0
    } else if valid_closes.len() % 2 == 0 {
        let m = valid_closes.len() / 2;
        (valid_closes[m - 1] + valid_closes[m]) / 2.0
    } else {
        valid_closes[valid_closes.len() / 2]
    };

    let price_dec: i32 = if is_global {
        if med_close < 0.001 {
            8
        } else if med_close < 0.1 {
            6
        } else if med_close < 20.0 {
            4
        } else {
            2
        }
    } else if med_close < 5000.0 {
        2
    } else {
        0
    };
    let money_dec: i32 = if is_global { 2 } else { 0 };

    let fixed_price_scale: f64 = if is_global {
        1.0
    } else if med_close < 500.0 {
        1000.0
    } else {
        1.0
    };
    let price_scale = |_p: f64| -> f64 { fixed_price_scale };

    let mut cash = initial_capital;
    let mut shares = 0.0_f64;
    let mut entry_price = 0.0_f64;
    let mut entry_bar: i32 = -1;
    let mut entry_ts: i64 = 0;
    let mut entry_fee = 0.0_f64;
    let mut peak_price = 0.0_f64;

    let mut pending_buy = false;
    let mut pending_sell = false;
    let mut pending_sell_reason = String::new();
    let mut wait_for_buy_reset = false;

    let mut trades: Vec<TradeRec> = Vec::new();
    let mut eq_vals: Vec<f64> = Vec::with_capacity(n);

    let execute_buy = |bar_idx: usize,
                       raw_price: f64,
                       cash: &mut f64,
                       shares: &mut f64,
                       entry_price: &mut f64,
                       entry_bar: &mut i32,
                       entry_ts: &mut i64,
                       entry_fee: &mut f64,
                       peak_price: &mut f64| {
        let exec_price = raw_price * (1.0 + slippage_rate);
        if exec_price <= 0.0 {
            return;
        }
        let scale = price_scale(raw_price);
        let cost_per_unit = (exec_price * scale) * (1.0 + buy_fee_rate);
        if cost_per_unit <= 0.0 {
            return;
        }
        let qty = if is_global || lot_size <= 0 {
            round_np((*cash / cost_per_unit) * 0.999999, 6)
        } else {
            let max_lots = (*cash / (cost_per_unit * (lot_size as f64))).floor() as i64;
            (max_lots * lot_size) as f64
        };
        if qty <= 0.0 {
            return;
        }
        let gross = qty * (exec_price * scale);
        let fee = gross * buy_fee_rate;
        *cash -= gross + fee;
        *shares = qty;
        *entry_price = exec_price;
        *entry_bar = bar_idx as i32;
        *entry_ts = ts_f[bar_idx] as i64;
        *entry_fee = fee;
        *peak_price = exec_price;
    };

    let execute_sell = |bar_idx: usize,
                        raw_price: f64,
                        reason: &str,
                        cash: &mut f64,
                        shares: &mut f64,
                        entry_price: &mut f64,
                        entry_bar: &mut i32,
                        entry_ts: &mut i64,
                        entry_fee: &mut f64,
                        peak_price: &mut f64,
                        trades: &mut Vec<TradeRec>| {
        if *shares <= 0.0 {
            return;
        }
        let exec_price = raw_price * (1.0 - slippage_rate);
        let scale = price_scale(raw_price);
        let gross_sell = *shares * (exec_price * scale);
        let sell_fee = gross_sell * sell_fee_rate;
        let sell_tax = gross_sell * (if is_global { 0.0 } else { sell_tax_rate });
        let net_proceeds = gross_sell - sell_fee - sell_tax;

        let buy_cost = *shares * (*entry_price * scale) + *entry_fee;
        let net_pnl = net_proceeds - buy_cost;
        let pnl_pct = if buy_cost > 0.0 {
            (net_pnl / buy_cost) * 100.0
        } else {
            0.0
        };

        *cash += net_proceeds;
        trades.push(TradeRec {
            entry_time: *entry_ts,
            exit_time: ts_f[bar_idx] as i64,
            shares: if is_global { round_np(*shares, 4) } else { (*shares as i64) as f64 },
            entry_price: round_np(*entry_price, price_dec),
            exit_price: round_np(exec_price, price_dec),
            fees_and_tax: round_np(*entry_fee + sell_fee + sell_tax, money_dec),
            net_pnl: round_np(net_pnl, money_dec),
            pnl_pct: round_np(pnl_pct, 2),
            holding_bars: (bar_idx as i32) - *entry_bar,
            exit_reason: reason.to_string(),
        });

        *shares = 0.0;
        *entry_price = 0.0;
        *entry_bar = -1;
        *entry_ts = 0;
        *entry_fee = 0.0;
        *peak_price = 0.0;
    };

    for i in 0..n {
        let i_i32 = i as i32;
        // 1. Execute pending orders at TODAY'S OPEN
        if !same_close {
            if pending_sell && shares > 0.0 && (i_i32 - entry_bar) >= min_hold_bars {
                let rsn = pending_sell_reason.clone();
                execute_sell(
                    i, opens[i], &rsn,
                    &mut cash, &mut shares, &mut entry_price, &mut entry_bar, &mut entry_ts, &mut entry_fee, &mut peak_price,
                    &mut trades,
                );
                pending_sell = false;
                pending_sell_reason.clear();
            } else if pending_buy && shares == 0.0 {
                execute_buy(
                    i, opens[i],
                    &mut cash, &mut shares, &mut entry_price, &mut entry_bar, &mut entry_ts, &mut entry_fee, &mut peak_price,
                );
                pending_buy = false;
            }
        }

        // 2. Check Stop-Loss / Trailing Stop / Take-Profit
        if shares > 0.0 {
            let cur_peak_ref = if sl_on_close { closes[i] } else { highs[i] };
            if cur_peak_ref > peak_price {
                peak_price = cur_peak_ref;
            }
        }

        let can_sell_now = (i_i32 - entry_bar) >= min_hold_bars;
        let can_queue_next = (i_i32 - entry_bar + 1) >= min_hold_bars;
        if shares > 0.0 && (can_sell_now || (sl_on_close && !same_close && can_queue_next)) {
            let mut sl_price = if stop_loss_pct > 0.0 {
                entry_price * (1.0 - stop_loss_pct)
            } else {
                0.0
            };
            let mut is_trailing_active = false;
            if trailing_stop_pct > 0.0 && peak_price >= entry_price * 1.06 {
                let trail_sl = (entry_price * 1.01).max(peak_price * (1.0 - trailing_stop_pct));
                if trail_sl > sl_price {
                    sl_price = trail_sl;
                    is_trailing_active = true;
                }
            }
            let tp_price = if take_profit_pct > 0.0 {
                entry_price * (1.0 + take_profit_pct)
            } else {
                f64::INFINITY
            };

            let stop_check_price = if sl_on_close { closes[i] } else { lows[i] };
            if sl_price > 0.0 && stop_check_price <= sl_price {
                let reason_lbl = if is_trailing_active {
                    "Trailing Stop (Bảo vệ lãi)"
                } else {
                    "Stop Loss"
                };
                if sl_on_close && !same_close {
                    pending_sell = true;
                    pending_sell_reason = reason_lbl.to_string();
                    wait_for_buy_reset = true;
                } else if can_sell_now {
                    let fill_p = if sl_on_close { closes[i] } else { opens[i].min(sl_price) };
                    execute_sell(
                        i, fill_p, reason_lbl,
                        &mut cash, &mut shares, &mut entry_price, &mut entry_bar, &mut entry_ts, &mut entry_fee, &mut peak_price,
                        &mut trades,
                    );
                    pending_sell = false;
                    wait_for_buy_reset = true;
                }
            } else if can_sell_now && tp_price < f64::INFINITY && highs[i] >= tp_price {
                let fill_p = opens[i].max(tp_price);
                execute_sell(
                    i, fill_p, "Take Profit",
                    &mut cash, &mut shares, &mut entry_price, &mut entry_bar, &mut entry_ts, &mut entry_fee, &mut peak_price,
                    &mut trades,
                );
                pending_sell = false;
                wait_for_buy_reset = true;
            }
        }

        // 3. Record end-of-bar equity (rounded identically to Python!)
        let scale = price_scale(closes[i]);
        let mtm_equity = round_np(cash + shares * closes[i] * scale, money_dec);
        eq_vals.push(mtm_equity);

        // 4. Evaluate indicator signals after warmup
        if i < warmup || cm_macd[i].is_nan() || cm_signal[i].is_nan() || adx[i].is_nan() {
            continue;
        }

        let cond_macd_bull = (cm_macd[i] > cm_signal[i]) && (cm_hist[i] >= cm_hist[i - 1]);
        let cond_adx_bull = (di_plus[i] > di_minus[i]) && (adx[i] >= adx_threshold);
        let cond_ww_bull = ww_wave[i] == 1;
        let cond_st_bull = st_trend[i] == 1;
        let cond_sqz_bull = (sqz_mom[i] > 0.0) && (sqz_color[i] == 1);
        let cond_wt_bull = !wt1[i].is_nan() && !wt2[i].is_nan() && (wt1[i] > wt2[i]) && (wt1[i] <= 0.0);

        let mut active_bulls: Vec<bool> = Vec::with_capacity(16);
        if use_supertrend { active_bulls.push(cond_st_bull); }
        if use_squeeze { active_bulls.push(cond_sqz_bull); }
        if use_wavetrend { active_bulls.push(cond_wt_bull); }
        if use_macd { active_bulls.push(cond_macd_bull); }
        if use_adx { active_bulls.push(cond_adx_bull); }
        if use_weis_wave { active_bulls.push(cond_ww_bull); }

        for (_, b_vec, _) in &extra_sigs {
            active_bulls.push(b_vec[i]);
        }

        let mut buy_signal = if active_bulls.is_empty() {
            false
        } else if combine_mode == 1 {
            active_bulls.iter().any(|&b| b)
        } else if combine_mode == 2 {
            let req_cnt = ((active_bulls.len() * 2 + 2) / 3).max(1);
            active_bulls.iter().filter(|&&b| b).count() >= req_cnt
        } else {
            active_bulls.iter().all(|&b| b)
        };

        if buy_signal && use_ma100_filter {
            if sma100[i].is_nan() || closes[i] <= sma100[i] {
                buy_signal = false;
            }
        }

        let macd_bear = cm_macd[i] < cm_signal[i];
        let di_bear = di_minus[i] > di_plus[i];
        let ww_bear = ww_wave[i] == -1;
        let st_bear = st_trend[i] == -1;
        let sqz_bear = (sqz_mom[i] < 0.0)
            || (sqz_color[i] == 2 && i > 0 && sqz_color[i - 1] == 2 && sqz_mom[i] > 0.0);
        let wt_bear = !wt1[i].is_nan() && !wt2[i].is_nan() && (wt1[i] < wt2[i]) && (wt1[i] >= 40.0);

        let mut active_bears: Vec<String> = Vec::with_capacity(16);
        if use_supertrend && st_bear { active_bears.push("SuperTrend Bearish".to_string()); }
        if use_squeeze && sqz_bear { active_bears.push("Squeeze Bearish".to_string()); }
        if use_wavetrend && wt_bear { active_bears.push("WaveTrend Bearish".to_string()); }
        if use_macd && macd_bear { active_bears.push("MACD Bearish".to_string()); }
        if use_adx && di_bear { active_bears.push("DI- > DI+".to_string()); }
        if use_weis_wave && ww_bear { active_bears.push("Weis Wave Down".to_string()); }

        for (eid, _, s_vec) in &extra_sigs {
            if s_vec[i] {
                active_bears.push(format!("{} Bearish", extra_id_name(*eid)));
            }
        }

        let total_active_inds = active_bulls.len();
        let consensus_needed = ((total_active_inds + 1) / 2).max(1);
        let has_core_trend = use_macd || use_adx || use_supertrend || use_squeeze || use_wavetrend;

        // Check pullback oscillators in exact Python order: WR (4), CCI (5)
        let mut pullback_osc_exit: Option<String> = None;
        for osc_id in [4u8, 5u8] {
            if let Some((_, _, s_vec)) = extra_sigs.iter().find(|(id, _, _)| *id == osc_id) {
                if s_vec[i] {
                    pullback_osc_exit = Some(format!("{} Quá mua (Chốt lời hồi)", extra_id_name(osc_id)));
                    break;
                }
            }
        }

        let mut sell_signal = false;
        let mut sell_reason = String::new();
        if exit_mode == 7 {
            // pullback_rebound
            if let Some(ref r) = pullback_osc_exit {
                sell_signal = true;
                sell_reason = r.clone();
            }
        } else if exit_mode == 6 || (!extra_ids.is_empty() && !has_core_trend && exit_mode == 0) {
            // selected_bearish
            if let Some(ref r) = pullback_osc_exit {
                sell_signal = true;
                sell_reason = r.clone();
            } else if active_bears.len() >= consensus_needed {
                sell_signal = true;
                sell_reason = active_bears.iter().take(2).cloned().collect::<Vec<_>>().join(" + ");
            }
        } else if exit_mode == 3 {
            // supertrend (exact parity with Python backtester.py: st_bear only)
            if st_bear {
                sell_signal = true;
                sell_reason = "SuperTrend Bearish (Đảo chiều)".to_string();
            }
        } else if exit_mode == 4 {
            // squeeze
            if sqz_bear {
                sell_signal = true;
                sell_reason = "Squeeze Momentum Bearish (Suy yếu)".to_string();
            } else if use_macd && macd_bear {
                sell_signal = true;
                sell_reason = "MACD Bearish Cross".to_string();
            }
        } else if exit_mode == 5 {
            // wavetrend
            if wt_bear {
                sell_signal = true;
                sell_reason = "WaveTrend Death Cross (Quá mua)".to_string();
            } else if use_macd && macd_bear {
                sell_signal = true;
                sell_reason = "MACD Bearish Cross".to_string();
            }
        } else if exit_mode == 1 {
            // macd_cross
            if macd_bear {
                sell_signal = true;
                sell_reason = "MACD Bearish Cross".to_string();
            }
        } else if exit_mode == 2 {
            // any_bearish
            if !active_bears.is_empty() {
                sell_signal = true;
                sell_reason = active_bears[0].clone();
            }
        } else {
            // macd_or_di (0)
            if total_active_inds >= 3 {
                if active_bears.len() >= consensus_needed {
                    sell_signal = true;
                    sell_reason = active_bears.iter().take(2).cloned().collect::<Vec<_>>().join(" + ");
                }
            } else if total_active_inds == 2 {
                if (use_supertrend && st_bear) || (use_macd && macd_bear) || (use_adx && di_bear) || active_bears.len() >= 2 {
                    sell_signal = true;
                    sell_reason = if !active_bears.is_empty() {
                        active_bears.iter().take(2).cloned().collect::<Vec<_>>().join(" + ")
                    } else {
                        "Trend Bearish".to_string()
                    };
                }
            } else if !active_bears.is_empty() {
                sell_signal = true;
                sell_reason = active_bears[0].clone();
            }
        }

        if wait_for_buy_reset && !buy_signal {
            wait_for_buy_reset = false;
        }

        if shares == 0.0 && buy_signal && !wait_for_buy_reset {
            if same_close {
                execute_buy(
                    i, closes[i],
                    &mut cash, &mut shares, &mut entry_price, &mut entry_bar, &mut entry_ts, &mut entry_fee, &mut peak_price,
                );
                if let Some(last_eq) = eq_vals.last_mut() {
                    *last_eq = round_np(cash + shares * closes[i] * fixed_price_scale, money_dec);
                }
            } else {
                pending_buy = true;
                pending_sell = false;
            }
        } else if shares > 0.0 && sell_signal {
            if same_close {
                if (i_i32 - entry_bar) >= min_hold_bars {
                    execute_sell(
                        i, closes[i], &sell_reason,
                        &mut cash, &mut shares, &mut entry_price, &mut entry_bar, &mut entry_ts, &mut entry_fee, &mut peak_price,
                        &mut trades,
                    );
                    if let Some(last_eq) = eq_vals.last_mut() {
                        *last_eq = round_np(cash, money_dec);
                    }
                }
            } else if !pending_sell && (i_i32 - entry_bar + 1) >= min_hold_bars {
                pending_sell = true;
                pending_sell_reason = sell_reason;
                pending_buy = false;
            }
        }
    }

    // Performance Metrics (Exact parity with backtester.py:436-492)
    let final_equity = *eq_vals.last().unwrap_or(&initial_capital);
    let net_profit = final_equity - initial_capital;
    let total_return_pct = (net_profit / initial_capital) * 100.0;

    let bh_start = if warmup < n { closes[warmup] } else { closes[0] };
    let bh_end = closes[n - 1];
    let buy_hold_return_pct = if bh_start > 0.0 {
        ((bh_end - bh_start) / bh_start) * 100.0
    } else {
        0.0
    };

    let mut run_max = f64::NEG_INFINITY;
    let mut min_dd = 0.0_f64;
    for &eq in &eq_vals {
        if eq > run_max {
            run_max = eq;
        }
        if run_max > 0.0 {
            let dd = (eq - run_max) / run_max;
            if dd < min_dd {
                min_dd = dd;
            }
        }
    }
    let max_drawdown_pct = min_dd.abs() * 100.0;

    let days_elapsed = ((ts_f[n - 1] - ts_f[0]) / (1000.0 * 86400.0)).max(1.0);
    let years = days_elapsed / 365.25;
    let cagr_pct = if years > 0.05 && final_equity > 0.0 && initial_capital > 0.0 {
        let raw_c = (((final_equity / initial_capital).ln() / years).exp() - 1.0) * 100.0;
        if raw_c.is_finite() { raw_c } else { total_return_pct }
    } else {
        total_return_pct
    };

    // Annualized Sharpe matching backtester.py (dynamic bar cadence & market calendar)
    let mut rets: Vec<f64> = Vec::with_capacity(n);
    for i in 1..n {
        if eq_vals[i - 1] != 0.0 {
            let r = (eq_vals[i] - eq_vals[i - 1]) / eq_vals[i - 1];
            if r.is_finite() {
                rets.push(r);
            }
        }
    }
    let mut sharpe = 0.0;
    if rets.len() > 1 {
        let mean_r = rets.iter().sum::<f64>() / (rets.len() as f64);
        let var_r = rets.iter().map(|r| (r - mean_r) * (r - mean_r)).sum::<f64>() / ((rets.len() - 1) as f64);
        let std_r = var_r.sqrt();
        if std_r > 0.0 {
            let mut days_per_year: f64 = 252.0;
            let slice_start = if warmup < n { warmup } else { 0 };
            let slice_len = n - slice_start;
            if is_global && slice_len >= 5 {
                let mut wknd_cnt = 0usize;
                for i in slice_start..n {
                    let day_num = (ts_f[i] / 86_400_000.0).floor() as i64;
                    if (day_num + 3).rem_euclid(7) >= 5 {
                        wknd_cnt += 1;
                    }
                }
                if (wknd_cnt as f64) / (slice_len as f64) >= 0.05 {
                    days_per_year = 365.0;
                }
            }
            let mut ann_bars: f64 = days_per_year;
            if slice_len >= 3 {
                let mut diffs: Vec<f64> = Vec::with_capacity(slice_len);
                for i in (slice_start + 1)..n {
                    let d = ts_f[i] - ts_f[i - 1];
                    if d > 0.0 { diffs.push(d); }
                }
                if !diffs.is_empty() {
                    diffs.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
                    let mid = diffs.len() / 2;
                    let med_ms = if diffs.len() % 2 == 1 {
                        diffs[mid]
                    } else {
                        0.5 * (diffs[mid - 1] + diffs[mid])
                    };
                    let med_days = med_ms / 86_400_000.0;
                    if med_days > 0.0 {
                        if med_days < 0.8 {
                            let bpd = (1.0 / med_days).min(1440.0);
                            ann_bars = days_per_year * bpd;
                        } else if med_days >= 5.0 {
                            ann_bars = (365.25 / med_days).max(12.0);
                        } else {
                            ann_bars = days_per_year;
                        }
                    }
                }
            }
            let raw_sh = (mean_r / std_r) * ann_bars.sqrt();
            if raw_sh.is_finite() {
                sharpe = raw_sh;
            }
        }
    }

    let total_trades = trades.len();
    let mut win_cnt = 0usize;
    let mut gross_profit = 0.0;
    let mut gross_loss = 0.0;
    let mut sum_win_pct = 0.0;
    let mut sum_loss_pct = 0.0;
    let mut loss_cnt = 0usize;
    for t in &trades {
        if t.net_pnl > 0.0 {
            win_cnt += 1;
            gross_profit += t.net_pnl;
            sum_win_pct += t.pnl_pct;
        } else {
            loss_cnt += 1;
            gross_loss += t.net_pnl;
            sum_loss_pct += t.pnl_pct;
        }
    }
    let gross_loss_abs = gross_loss.abs();
    let win_rate_pct = if total_trades > 0 {
        (win_cnt as f64 / total_trades as f64) * 100.0
    } else {
        0.0
    };
    let profit_factor = if gross_loss_abs > 0.0 {
        gross_profit / gross_loss_abs
    } else if gross_profit > 0.0 {
        99.99
    } else {
        0.0
    };
    let avg_win_pct = if win_cnt > 0 { sum_win_pct / (win_cnt as f64) } else { 0.0 };
    let avg_loss_pct = if loss_cnt > 0 { sum_loss_pct / (loss_cnt as f64) } else { 0.0 };

    // Build exact JSON response
    let mut out = String::with_capacity(n * 64 + trades.len() * 180 + 512);
    let _ = write!(
        out,
        "{{\"engine\":\"rust_wasm\",\"metrics\":{{\"initial_capital\":{},\"final_equity\":{},\"net_profit\":{},\"total_return_pct\":{},\"buy_hold_return_pct\":{},\"cagr_pct\":{},\"max_drawdown_pct\":{},\"sharpe_ratio\":{},\"total_trades\":{},\"win_rate_pct\":{},\"profit_factor\":{},\"avg_win_pct\":{},\"avg_loss_pct\":{}}},\"open_position\":",
        fmt_num(initial_capital, money_dec),
        fmt_num(final_equity, money_dec),
        fmt_num(net_profit, money_dec),
        fmt_num(total_return_pct, 2),
        fmt_num(buy_hold_return_pct, 2),
        fmt_num(cagr_pct, 2),
        fmt_num(max_drawdown_pct, 2),
        fmt_num(sharpe, 2),
        total_trades,
        fmt_num(win_rate_pct, 2),
        fmt_num(profit_factor, 2),
        fmt_num(avg_win_pct, 2),
        fmt_num(avg_loss_pct, 2),
    );

    if shares > 0.0 {
        let last_scale = price_scale(closes[n - 1]);
        let unreal = (closes[n - 1] - entry_price) * shares * last_scale - entry_fee;
        let _ = write!(
            out,
            "{{\"side\":\"LONG\",\"entry_date\":\"{}\",\"shares\":{},\"entry_price\":{},\"current_price\":{},\"unrealized_pnl\":{}}}",
            if is_global { ts_ms_to_ymd_hm(entry_ts) } else { ts_ms_to_ymd(entry_ts) },
            if is_global { fmt_num(shares, 4) } else { format!("{}", shares as i64) },
            fmt_num(entry_price, price_dec),
            fmt_num(closes[n - 1], price_dec),
            fmt_num(unreal, money_dec),
        );
    } else {
        out.push_str("null");
    }

    out.push_str(",\"trades\":[");
    for (idx, t) in trades.iter().enumerate() {
        if idx > 0 {
            out.push(',');
        }
        let mut escaped_reason = String::with_capacity(t.exit_reason.len() + 8);
        for ch in t.exit_reason.chars() {
            match ch {
                '\\' => escaped_reason.push_str("\\\\"),
                '"' => escaped_reason.push_str("\\\""),
                '\n' => escaped_reason.push_str("\\n"),
                '\r' => escaped_reason.push_str("\\r"),
                '\t' => escaped_reason.push_str("\\t"),
                c if (c as u32) < 0x20 => { let _ = write!(escaped_reason, "\\u{:04x}", c as u32); }
                c => escaped_reason.push(c),
            }
        }
        let _ = write!(
            out,
            "{{\"side\":\"LONG\",\"entry_time\":{},\"exit_time\":{},\"entry_date\":\"{}\",\"exit_date\":\"{}\",\"shares\":{},\"entry_price\":{},\"exit_price\":{},\"fees_and_tax\":{},\"net_pnl\":{},\"pnl_pct\":{},\"holding_bars\":{},\"exit_reason\":\"{}\"}}",
            t.entry_time,
            t.exit_time,
            if is_global { ts_ms_to_ymd_hm(t.entry_time) } else { ts_ms_to_ymd(t.entry_time) },
            if is_global { ts_ms_to_ymd_hm(t.exit_time) } else { ts_ms_to_ymd(t.exit_time) },
            if is_global { fmt_np(t.shares, 4) } else { format!("{}", t.shares as i64) },
            fmt_np(t.entry_price, price_dec),
            fmt_np(t.exit_price, price_dec),
            fmt_np(t.fees_and_tax, money_dec),
            fmt_np(t.net_pnl, money_dec),
            fmt_np(t.pnl_pct, 2),
            t.holding_bars,
            escaped_reason,
        );
    }

    out.push_str("],\"equity_curve\":[");
    for i in 0..n {
        if i > 0 {
            out.push(',');
        }
        let t_ms = ts_f[i] as i64;
        let _ = write!(
            out,
            "{{\"timestamp\":{},\"date\":\"{}\",\"equity\":{},\"close\":{}}}",
            t_ms,
            ts_ms_to_ymd(t_ms),
            fmt_num(eq_vals[i], money_dec),
            fmt_num(closes[i], price_dec),
        );
    }
    out.push_str("],\"is_global\":");
    out.push_str(if is_global { "true" } else { "false" });
    out.push_str(",\"currency\":\"");
    out.push_str(if is_global { "USD" } else { "VND" });
    out.push_str("\"}");

    unsafe {
        RESULT_BUF = out.into_bytes();
    }
    0
}
