"""
V3.5 Institutional & Open-Source Position Sizing Research Study (Phase A: Single-Factor Ablation)
=================================================================================================
Tests 8 major institutional & GitHub open-source position sizing methodologies individually
(strictly zero-lookahead, 0.0-diff parity with V3.4 Full-Stack Pro, 0 liquidations) across:
  1. Rob Carver (pysystemtrade): Blended Fast/Slow ATR + 20th-percentile Volatility Floor
  2. Yang-Zhang (2000) / Garman-Klass Gap-Aware Volatility Sizing
  3. Van Tharp Equity Base: Core Equity (Reduced Total Equity), Locked-Profit House Money, Hybrid, MTM
  4. Markowitz / Riskfolio-Lib / Carver IDM: Pairwise 60D Correlation Penalty, Exact Covariance Heat,
     IDM Diversification Scaling, 60D Beta Normalization
  5. Marcos Lopez de Prado (mlfinlab): Zero-Centered Continuous Meta-Bet-Sizing (Causal Signal Quality)
  6. Market Breadth Regime Scaling (% of universe > EMA50)
  7. Grossman-Zhou (1993) Soft-Cushion CPPI & Recovery-Aware CPPI Drawdown Control
  8. Soft-Budget Heat Fitting, Slot-Cap Tuning & Empirical Sub-Strategy Kelly Weighting

Every candidate is tested on BOTH:
  - Smooth $10,000/pillar (Full 2021-2026 + IS 2021-2023 + OOS 2024-2026 — eliminates 0.01-lot luck!)
  - Exact LIVE capital ($1,250 Gold / $1,520.39 Crypto / $770.98 US)

Only factors that beat baseline cleanly in BOTH IS and OOS on smooth $10k capital advance to Phase B!
"""

from __future__ import annotations

import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

BACKEND_DIR = Path(__file__).resolve().parent
OUT_DIR = BACKEND_DIR / "benchmarks"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import bot_engine  # noqa: E402
import bot_mt5_bridge  # noqa: E402
import benchmark_strategies as bs  # noqa: E402
import study_entry_points as sep  # noqa: E402
import study_exit_points as sxp  # noqa: E402
import study_stop_loss as ssl  # noqa: E402
import study_v34_sizing_audit as ssa  # noqa: E402


# ---------------------------------------------------------------------------
# 1. Strictly Causal Institutional Sizing Feature Precomputation
# ---------------------------------------------------------------------------
def _calc_wilder_atr(h: np.ndarray, l: np.ndarray, c: np.ndarray, period: int) -> np.ndarray:
    n = len(c)
    pc = np.empty_like(c)
    pc[0] = c[0]
    pc[1:] = c[:-1]
    tr = np.maximum(h - l, np.maximum(np.abs(h - pc), np.abs(l - pc)))
    atr = np.full(n, np.nan, dtype=float)
    if n <= period:
        return np.where(np.isfinite(atr), atr, tr)
    atr[period - 1] = float(np.mean(tr[:period]))
    alpha = 1.0 / float(period)
    for i in range(period, n):
        atr[i] = atr[i - 1] * (1.0 - alpha) + tr[i] * alpha
    atr[: period - 1] = atr[period - 1]
    return atr


def _calc_yang_zhang_px(o: np.ndarray, h: np.ndarray, l: np.ndarray, c: np.ndarray, win: int = 20) -> np.ndarray:
    """Exact causal Yang-Zhang (2000) volatility converted to ATR-comparable price units (1.25 * C * sigma_yz)."""
    n = len(c)
    out = np.zeros(n, dtype=float)
    if n < win + 2:
        return out
    eps = 1e-12
    o_s = np.maximum(o, eps)
    h_s = np.maximum(h, eps)
    l_s = np.maximum(l, eps)
    c_s = np.maximum(c, eps)
    pc = np.empty_like(c_s)
    pc[0] = c_s[0]
    pc[1:] = c_s[:-1]

    log_oc = np.log(o_s / pc)          # overnight gap return
    log_co = np.log(c_s / o_s)         # open-to-close return
    rs = np.log(h_s / c_s) * np.log(h_s / o_s) + np.log(l_s / c_s) * np.log(l_s / o_s)

    k = 0.34 / (1.34 + float(win + 1) / float(win - 1))
    for i in range(win, n):
        vo = float(np.var(log_oc[i - win + 1 : i + 1], ddof=1))
        vc = float(np.var(log_co[i - win + 1 : i + 1], ddof=1))
        vrs = float(np.mean(rs[i - win + 1 : i + 1]))
        var_yz = max(0.0, vo + k * vc + (1.0 - k) * max(0.0, vrs))
        out[i] = 1.25 * c_s[i] * math.sqrt(var_yz)
    out[:win] = out[win]
    return out


def _calc_rolling_percentile(arr: np.ndarray, win: int = 100, q: float = 20.0) -> np.ndarray:
    n = len(arr)
    out = np.empty(n, dtype=float)
    for i in range(n):
        s = max(0, i - win + 1)
        out[i] = float(np.percentile(arr[s : i + 1], q))
    return out


def enrich_v35_sizing_features(
    prepped: Dict[str, Dict[str, Any]],
    bench_sym: Optional[str] = None,
    key_mode: str = "ts",  # "ts" for Crypto/Gold, "date" for US
) -> Tuple[Dict[Any, Dict[str, float]], None]:
    """Adds causal atr50, atr_p20_100, yz20_px, log_ret, beta60, and returns universe breadth map."""
    for sym, d in prepped.items():
        o, h, l, c = d["o"], d["h"], d["l"], d["c"]
        atr14 = d["atr"]
        d["atr50"] = _calc_wilder_atr(h, l, c, 50)
        d["atr_p20"] = _calc_rolling_percentile(atr14, win=100, q=20.0)
        d["atr_p35"] = _calc_rolling_percentile(atr14, win=100, q=35.0)
        d["yz20_px"] = _calc_yang_zhang_px(o, h, l, c, win=20)
        c_safe = np.maximum(c, 1e-12)
        lr = np.zeros_like(c_safe)
        lr[1:] = np.log(c_safe[1:] / c_safe[:-1])
        d["log_ret"] = lr
        d["beta60"] = np.ones(len(c), dtype=float)

    # Causal 60-bar rolling beta vs benchmark (BTCUSDT for Crypto, SPY for US)
    if bench_sym and bench_sym in prepped:
        bd = prepped[bench_sym]
        b_map = bd["ts_map"] if key_mode == "ts" else bd["date_map"]
        b_lr = bd["log_ret"]
        for sym, d in prepped.items():
            if sym == bench_sym:
                continue
            s_lr = d["log_ret"]
            n = len(s_lr)
            beta = np.ones(n, dtype=float)
            keys = d["ts"] if key_mode == "ts" else [bs._date_str(int(t)) for t in d["ts"]]
            b_aligned = np.full(n, np.nan, dtype=float)
            for i, k in enumerate(keys):
                bi = b_map.get(int(k) if key_mode == "ts" else k)
                if bi is not None:
                    b_aligned[i] = b_lr[bi]
            for i in range(60, n):
                x = b_aligned[i - 59 : i + 1]
                y = s_lr[i - 59 : i + 1]
                mask = np.isfinite(x) & np.isfinite(y)
                if int(np.sum(mask)) >= 30:
                    xm = x[mask]
                    ym = y[mask]
                    vx = float(np.var(xm))
                    if vx > 1e-12:
                        cv = float(np.mean((xm - np.mean(xm)) * (ym - np.mean(ym))))
                        beta[i] = max(0.25, min(3.0, cv / vx))
            d["beta60"] = beta

    # Causal Universe Breadth (fraction of universe with Close > EMA50, and ST==1 / Close > MA200)
    breadth_acc: Dict[Any, List[int]] = {}  # key -> [n_total, n_gt_ema50, n_extra]
    exness_skip = bot_engine._EXNESS_UNSUPPORTED_US_ETFS
    for sym, d in prepped.items():
        if key_mode == "date" and (sym == "SPY" or sym in exness_skip):
            continue
        c = d["c"]
        e50 = d.get("ema50")
        st = d.get("st")
        m200 = d.get("ma200")
        if e50 is None:
            continue
        keys = d["ts"] if key_mode == "ts" else [bs._date_str(int(t)) for t in d["ts"]]
        start_i = 60 if key_mode == "ts" else 205
        for i in range(start_i, len(c)):
            k = int(keys[i]) if key_mode == "ts" else keys[i]
            rec = breadth_acc.get(k)
            if rec is None:
                rec = [0, 0, 0]
                breadth_acc[k] = rec
            rec[0] += 1
            if c[i] > e50[i]:
                rec[1] += 1
            if st is not None and int(st[i]) == 1:
                rec[2] += 1
            elif m200 is not None and np.isfinite(m200[i]) and c[i] > m200[i]:
                rec[2] += 1

    breadth_map: Dict[Any, Dict[str, float]] = {}
    for k, (tot, gt50, ex) in breadth_acc.items():
        if tot > 0:
            breadth_map[k] = {"gt50": gt50 / float(tot), "extra": ex / float(tot), "n": float(tot)}
    return breadth_map, None


def _causal_corr_60(
    prepped: Dict[str, Dict[str, Any]],
    sym_a: str,
    sym_b: str,
    key_now: Any,
    key_mode: str = "ts",
    win: int = 60,
    default_corr: float = 0.55,
) -> float:
    """Strictly causal 60-bar Pearson return correlation between sym_a and sym_b up to key_now."""
    if sym_a == sym_b:
        return 1.0
    da = prepped.get(sym_a)
    db = prepped.get(sym_b)
    if da is None or db is None:
        return default_corr
    ma = da["ts_map"] if key_mode == "ts" else da["date_map"]
    mb = db["ts_map"] if key_mode == "ts" else db["date_map"]
    ia = ma.get(key_now)
    ib = mb.get(key_now)
    if ia is None or ib is None or ia < 30 or ib < 30:
        return default_corr
    # Fast aligned tail slice (timestamps/dates match tightly on daily bars; verify via last win bars)
    n_use = min(win, ia, ib)
    if n_use < 25:
        return default_corr
    xa = da["log_ret"][ia - n_use + 1 : ia + 1]
    xb = db["log_ret"][ib - n_use + 1 : ib + 1]
    sa = float(np.std(xa))
    sb = float(np.std(xb))
    if sa < 1e-12 or sb < 1e-12:
        return default_corr
    r = float(np.mean((xa - np.mean(xa)) * (xb - np.mean(xb))) / (sa * sb))
    return max(-0.95, min(0.95, r)) if math.isfinite(r) else default_corr


def _effective_sizing_atr(d: Dict[str, Any], idx: int, vol_mode: str) -> float:
    """Computes Carver / Yang-Zhang effective ATR for SIZING ONLY (hard SL stays untouched)."""
    atr14 = float(d["atr"][idx])
    if not vol_mode or vol_mode == "ATR14":
        return atr14
    atr50 = float(d["atr50"][idx])
    atr_p20 = float(d["atr_p20"][idx])
    atr_p35 = float(d["atr_p35"][idx])
    yz = float(d["yz20_px"][idx])
    if vol_mode == "CARVER_BLEND_70_30":
        return 0.70 * atr14 + 0.30 * atr50
    if vol_mode == "CARVER_FLOOR_P20":
        return max(atr14, atr_p20)
    if vol_mode == "CARVER_FLOOR_P35":
        return max(atr14, atr_p35)
    if vol_mode == "CARVER_MAX_BLEND":
        return max(atr14, 0.70 * atr14 + 0.30 * atr50)
    if vol_mode == "CARVER_MAX_ATR50":
        return max(atr14, 0.85 * atr50)
    if vol_mode == "YZ_FLOOR":
        return max(atr14, yz) if yz > 0 else atr14
    if vol_mode == "YZ_BLEND":
        return (0.50 * atr14 + 0.50 * yz) if yz > 0 else atr14
    if vol_mode == "YZ_PURE":
        return yz if yz > 0 else atr14
    return atr14


def _grossman_zhou_mult(
    cur_dd_pct: float,
    eq_hist: List[float],
    cur_eq: float,
    gz_mode: str,
) -> float:
    """Grossman-Zhou (1993) continuous CPPI drawdown cushion + recovery-aware variant."""
    if not gz_mode:
        return 1.0
    dd = abs(min(0.0, cur_dd_pct))
    if gz_mode == "GZ_SOFT_35":
        # Linear cushion from 6% DD down to 35% DD, floor 0.55x
        if dd <= 6.0:
            return 1.0
        return max(0.55, min(1.0, (35.0 - dd) / (35.0 - 6.0)))
    if gz_mode == "GZ_SOFT_45":
        if dd <= 8.0:
            return 1.0
        return max(0.50, min(1.0, (45.0 - dd) / (45.0 - 8.0)))
    if gz_mode == "GZ_RECOV_35":
        # Soft cushion, BUT if 10-bar equity trend turned positive, release 50% of brake to catch V-recovery!
        if dd <= 6.0:
            return 1.0
        base = max(0.55, min(1.0, (35.0 - dd) / (35.0 - 6.0)))
        if len(eq_hist) >= 10 and cur_eq > float(np.mean(eq_hist[-10:])):
            return 0.5 * (base + 1.0)
        return base
    if gz_mode == "GZ_TIGHT_25":
        if dd <= 4.0:
            return 1.0
        return max(0.50, min(1.0, (25.0 - dd) / (25.0 - 4.0)))
    if gz_mode == "GZ_RECOV_25":
        if dd <= 4.0:
            return 1.0
        base = max(0.50, min(1.0, (25.0 - dd) / (25.0 - 4.0)))
        if len(eq_hist) >= 10 and cur_eq > float(np.mean(eq_hist[-10:])):
            return 0.5 * (base + 1.0)
        return base
    return 1.0


def _tharp_equity_base(
    eq: float,
    open_pos: Dict[str, Dict[str, Any]],
    mode: str,
    sl_key: str = "sl",
) -> float:
    """Van Tharp Equity Bases: Realized, Core (Reduced Total), Locked House Money, Hybrid, MTM."""
    if not mode or mode == "REALIZED":
        return eq
    open_risk = 0.0
    locked_profit = 0.0
    upnl = 0.0
    for op in open_pos.values():
        side = op.get("side", "LONG")
        entry = float(op["entry"])
        qty = float(op["qty"])
        sl = float(op[sl_key])
        last = float(op["last"])
        fee = float(op.get("fee", 0.0)) + float(op.get("funding", 0.0))
        if side == "LONG":
            r = (entry - sl) * qty
            u = (last - entry) * qty - fee
        else:
            r = (sl - entry) * qty
            u = (entry - last) * qty - fee
        upnl += u
        if r > 0:
            open_risk += r
        else:
            locked_profit += (-r)
    if mode == "THARP_CORE":
        return max(eq * 0.40, eq - open_risk)
    if mode == "THARP_HOUSE_05":
        return min(eq * 1.50, eq + 0.50 * locked_profit)
    if mode == "THARP_HOUSE_10":
        return min(eq * 1.75, eq + 1.00 * locked_profit)
    if mode == "THARP_HYBRID_05":
        return max(eq * 0.45, min(eq * 1.50, eq - open_risk + 0.50 * locked_profit))
    if mode == "THARP_HYBRID_10":
        return max(eq * 0.45, min(eq * 1.75, eq - open_risk + 1.00 * locked_profit))
    if mode == "THARP_MTM":
        return max(eq * 0.45, min(eq * 1.75, eq + upnl))
    return eq


# ---------------------------------------------------------------------------
# 2. Institutional Crypto 1D V3.4+ Sizing Simulator
# ---------------------------------------------------------------------------
def sim_crypto_v35(
    prepped: Dict[str, Dict[str, Any]],
    btc_reg: Dict[int, Dict[str, Any]],
    btc_vol10: Dict[int, float],
    breadth_map: Dict[int, Dict[str, float]],
    cap: float,
    sy: int,
    ey: int,
    cfg: Optional[Dict[str, Any]] = None,
    fee_mult: float = 1.0,
) -> Tuple[Dict[str, float], List[Dict[str, Any]], Dict[str, Any]]:
    cfg = cfg or {}
    bluechips = bot_engine._CRYPTO_MR_BLUECHIP_15
    fee_maker = 0.0002 * fee_mult
    fee_open = 0.0004 * fee_mult
    fee_close = 0.0006 * fee_mult
    fund_per_day = 0.0003 * fee_mult
    day_ms = 86_400_000

    # Exact V3.4 rules
    sl_l_tr, sl_l_mr, sl_s_tr = 2.5, 2.0, 2.0
    step_trig, step_new_loss = 1.0, 0.40
    short_hard_tp_r, short_mfe_minr, short_mfe_keep = 4.0, 2.5, 0.60
    cooldown_days = 2

    # Base sizing params
    risk_l_tr = float(cfg.get("risk_l_tr", 3.0))
    risk_l_mr = float(cfg.get("risk_l_mr", 3.0))
    risk_s_tr = float(cfg.get("risk_s_tr", 2.5))
    lev_major = float(cfg.get("lev_major", 2.0))
    lev_alt = float(cfg.get("lev_alt", 1.5))
    max_slots = int(cfg.get("max_slots", 5))
    max_mr_slots = int(cfg.get("max_mr_slots", 2))
    max_short_slots = int(cfg.get("max_short_slots", 3))
    max_new_per_day = int(cfg.get("max_new_per_day", 2))
    max_port_risk_pct = float(cfg.get("max_port_risk_pct", 10.0))
    slot_not_mult = float(cfg.get("slot_not_mult", 1.5))
    port_lev_cap_mult = float(cfg.get("port_lev_cap_mult", 1.25))
    btc_vt = float(cfg.get("btc_vt", 0.55))
    pyr_frac_l = float(cfg.get("pyr_frac_l", 0.5))
    pyr_frac_s = float(cfg.get("pyr_frac_s", 0.5))

    # Institutional Sizing Levers
    vol_mode = str(cfg.get("vol_mode", "ATR14"))
    eq_base_mode = str(cfg.get("eq_base_mode", "REALIZED"))
    corr_mode = str(cfg.get("corr_mode", ""))          # CORR_PEN_35 | CORR_PEN_50 | IDM_CARVER | COV_HEAT_8 | COV_HEAT_10 | BETA_NORM
    meta_mode = str(cfg.get("meta_mode", ""))          # PRADO_20 | PRADO_30
    breadth_mode = str(cfg.get("breadth_mode", ""))    # BREADTH_REGIME | BREADTH_CONTRA
    gz_mode = str(cfg.get("gz_mode", ""))              # GZ_SOFT_35 | GZ_SOFT_45 | GZ_RECOV_35
    soft_heat_fit = bool(cfg.get("soft_heat_fit", False))
    min_soft_risk = float(cfg.get("min_soft_risk", 1.0))

    all_ts = sorted({int(t) for t in prepped["BTCUSDT"]["ts"] if sy <= bs._year_of(int(t)) <= ey})
    eq = float(cap)
    peak_eq = float(cap)
    eq_hist: List[float] = []
    open_pos: Dict[str, Dict[str, Any]] = {}
    cd_until: Dict[str, int] = {}
    trades: List[Dict[str, Any]] = []
    deq: Dict[str, float] = {}
    liqs = 0
    worst_trade_pct = 0.0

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

            liq_px = p["entry"] * (1.0 - 0.95 / max(1.0, p["lev"])) if side == "LONG" else p["entry"] * (1.0 + 0.95 / max(1.0, p["lev"]))
            is_liq = (side == "LONG" and bl <= liq_px and p["sl"] <= liq_px) or (side == "SHORT" and bh >= liq_px and p["sl"] >= liq_px)

            ex = None; rsn = None; ex_fee_r = fee_close
            if is_liq:
                ex = liq_px; rsn = "LIQUIDATION"; liqs += 1
            elif side == "LONG" and bl <= p["sl"]:
                ex = min(bo, p["sl"]); rsn = "HARD_SL"
            elif side == "SHORT" and bh >= p["sl"]:
                ex = max(bo, p["sl"]); rsn = "HARD_SL"

            if ex is None and side == "SHORT" and kind == "TR" and p["tp"] > 0 and bl <= p["tp"]:
                ex = min(bo, p["tp"]); rsn = "HARD_TP"; ex_fee_r = fee_maker

            if ex is None and side == "LONG" and kind == "MR":
                if (idx > 0 and bc > d["c"][idx - 1]) or d["rsi2"][idx] > 75.0 or days_h >= 10.0:
                    ex = bc; rsn = "MR_EXIT"
            elif ex is None and side == "LONG" and kind == "TR":
                cur_r = (bc - p["ie"]) / max(p["sd"], 1e-9)
                if d["st"][idx] == -1:
                    ex = bc; rsn = "ST_FLIP"
                elif bc < d["ema50"][idx] and bc > p["entry"] and cur_r >= 0.3:
                    ex = bc; rsn = "PP_EMA50"
            elif ex is None and side == "SHORT" and kind == "TR":
                cur_r = (p["ie"] - bc) / max(p["sd"], 1e-9)
                if d["st"][idx] == 1:
                    ex = bc; rsn = "ST_FLIP"
                elif bc > d["ema50"][idx] and bc < p["entry"] and cur_r >= 0.3:
                    ex = bc; rsn = "PP_EMA50"

            if ex is not None:
                eq_before = eq
                gross = ((ex - p["entry"]) * p["qty"]) if side == "LONG" else ((p["entry"] - ex) * p["qty"])
                net_rem = gross - p["fee"] - abs(p["qty"] * ex) * ex_fee_r - p["funding"]
                margin_pos = abs(p["entry"] * p["qty"]) / max(1.0, p["lev"])
                if net_rem < -margin_pos:
                    net_rem = -margin_pos
                eq = max(10.0, eq + net_rem)
                worst_trade_pct = min(worst_trade_pct, (net_rem / max(eq_before, 10.0)) * 100.0)
                trades.append({
                    "sym": sym, "side": side, "kind": kind,
                    "close_year": bs._year_of(t), "pnl_usd": net_rem, "reason": rsn,
                })
                if rsn in ("HARD_SL", "LIQUIDATION") and net_rem < 0 and cooldown_days > 0:
                    cd_until[sym] = t + cooldown_days * day_ms
                del open_pos[sym]
                closed_syms.add(sym)
                continue

            if kind == "TR":
                if not p["be"] and not p["stepped"]:
                    if side == "LONG" and bh >= p["ie"] + step_trig * p["sd"]:
                        s_sl = min(p["ie"] - step_new_loss * p["sd"], bc * 0.998)
                        if s_sl > p["sl"]: p["sl"] = s_sl
                        p["stepped"] = True
                    elif side == "SHORT" and bl <= p["ie"] - step_trig * p["sd"]:
                        s_sl = max(p["ie"] + step_new_loss * p["sd"], bc * 1.002)
                        if s_sl < p["sl"]: p["sl"] = s_sl
                        p["stepped"] = True

                if not p["be"]:
                    if side == "LONG" and bh >= p["ie"] + 1.5 * p["sd"]:
                        p["sl"] = max(p["sl"], min(p["ie"] + 0.12 * p["sd"], bc * 0.998))
                        p["be"] = True
                    elif side == "SHORT" and bl <= p["ie"] - 1.5 * p["sd"]:
                        p["sl"] = min(p["sl"], max(p["ie"] - 0.12 * p["sd"], bc * 1.002))
                        p["be"] = True

                pf_use = pyr_frac_l if side == "LONG" else pyr_frac_s
                if p["be"] and not p["pyr"] and pf_use > 0.0:
                    if side == "LONG" and bh >= p["ie"] + 1.8 * p["sd"]:
                        ppx = max(bo, p["ie"] + 1.8 * p["sd"])
                        lev_p = lev_major if sym in ("BTCUSDT", "ETHUSDT") else lev_alt
                        add_q = min(p["iq"] * pf_use, ((eq / max_slots) * lev_p * 0.90) / max(ppx, 1e-9))
                        if add_q * ppx >= (100.0 if sym in ("BTCUSDT", "ETHUSDT") else 20.0):
                            nq = p["qty"] + add_q
                            p["entry"] = (p["entry"] * p["qty"] + ppx * add_q) / nq
                            p["qty"] = nq
                            p["fee"] += add_q * ppx * fee_close
                            p["sl"] = max(p["sl"], p["ie"] + 0.25 * p["sd"])
                            p["pyr"] = True
                    elif side == "SHORT" and bl <= p["ie"] - 1.8 * p["sd"]:
                        ppx = min(bo, p["ie"] - 1.8 * p["sd"])
                        lev_p = lev_major if sym in ("BTCUSDT", "ETHUSDT") else lev_alt
                        add_q = min(p["iq"] * pf_use, ((eq / max_slots) * lev_p * 0.90) / max(ppx, 1e-9))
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
                    if csl > p["sl"]: p["sl"] = csl
                else:
                    p["best"] = min(p["best"], bl, bc)
                    csl = max(p["best"] + 3.5 * atr_v, bc * 1.002)
                    mfe_r = (p["ie"] - p["best"]) / max(p["sd"], 1e-9)
                    if mfe_r >= short_mfe_minr:
                        fsl = max(p["ie"] - (p["ie"] - p["best"]) * short_mfe_keep, bc * 1.002)
                        csl = min(csl, fsl)
                    if csl < p["sl"]: p["sl"] = csl
            p["last"] = bc

        cur_eq_mtm = max(10.0, eq + sum((((op["last"] - op["entry"]) if op["side"] == "LONG" else (op["entry"] - op["last"])) * op["qty"] - op["fee"] - op["funding"]) for op in open_pos.values()))
        if cur_eq_mtm > peak_eq:
            peak_eq = cur_eq_mtm
        cur_dd_pct = ((cur_eq_mtm / max(peak_eq, 1e-9)) - 1.0) * 100.0
        gz_mult = _grossman_zhou_mult(cur_dd_pct, eq_hist, cur_eq_mtm, gz_mode)

        breg = btc_reg.get(t, {"is_bull": True, "st_dir": 1, "ann_vol": 0.50})
        btc_bull = bool(breg["is_bull"])
        btc_bear = (not btc_bull) and (int(breg["st_dir"]) == -1)
        eff_vol = max(breg["ann_vol"], btc_vol10.get(t, 0.50))
        vol_mult = (max(0.45, btc_vt / eff_vol) if eff_vol > btc_vt else 1.0) if btc_vt > 0.0 else 1.0
        br_gt50 = float(breadth_map.get(t, {}).get("gt50", 0.50))

        cands = []
        for sym, d in prepped.items():
            if sym in open_pos or sym in closed_syms:
                continue
            idx = d["ts_map"].get(t)
            if idx is None or idx < 150 or cd_until.get(sym, 0) > t:
                continue
            bh, bl, bc = d["h"][idx], d["l"][idx], d["c"][idx]
            atr_v = float(d["atr"][idx])
            eff_atr = _effective_sizing_atr(d, idx, vol_mode)
            e20, e50, e140 = d["ema20"][idx], d["ema50"][idx], d["ema140"][idx]
            st_now, st_prev = int(d["st"][idx]), int(d["st"][idx - 1])
            ker_v = float(d["ker10"][idx])
            ker_ok = ker_v >= 0.25
            vr_v = float(d["vol_ratio"][idx])
            fv = float(d["f_3d"][idx])
            wk_bull = bool(bc > e140)
            btc_ok = True if sym in ("BTCUSDT", "ETHUSDT") else btc_bull
            ext_l = (bc - e50) / max(atr_v, 1e-9)
            atr_pct = atr_v / max(bc, 1e-9)
            low_atr_pts = max(0.0, min(50.0, 50.0 - atr_pct * 500.0))

            # Causal Lopez de Prado Meta-Bet-Sizing (zero-centered continuous score)
            def _meta_mult(side_s: str, kind_s: str) -> float:
                if not meta_mode:
                    return 1.0
                amp = 0.20 if meta_mode == "PRADO_20" else 0.30
                z_ker = max(-2.0, min(2.0, (ker_v - 0.38) / 0.15))
                z_vr = max(-2.0, min(2.0, (min(vr_v, 3.0) - 1.45) / 0.65))
                z_latr = max(-2.0, min(2.0, (0.055 - atr_pct) / 0.025))
                z_f = max(-2.0, min(2.0, ((-fv if side_s == "LONG" else fv) - 0.00005) / 0.00018))
                if kind_s == "MR":
                    z_rsi = max(-2.0, min(2.0, (7.0 - float(d["rsi2"][idx])) / 4.0))
                    z_avg = (z_rsi + z_latr + z_f) / 3.0
                else:
                    z_avg = (z_ker + z_vr + z_latr + z_f) / 4.0
                return max(1.0 - amp, min(1.0 + amp, 1.0 + amp * math.tanh(z_avg)))

            # Causal Breadth Regime Scaling
            def _breadth_mult(side_s: str) -> float:
                if not breadth_mode:
                    return 1.0
                if breadth_mode == "BREADTH_REGIME":
                    if side_s == "LONG":
                        if br_gt50 >= 0.65: return 1.15
                        if br_gt50 < 0.35: return 0.75
                    else:
                        if br_gt50 <= 0.25: return 1.15
                        if br_gt50 > 0.50: return 0.75
                elif breadth_mode == "BREADTH_CONTRA":
                    if side_s == "LONG" and br_gt50 <= 0.35: return 1.15
                    if side_s == "LONG" and br_gt50 >= 0.80: return 0.80
                return 1.0

            # Causal Beta Normalization
            beta_m = 1.0
            if corr_mode == "BETA_NORM":
                b60 = float(d["beta60"][idx])
                beta_m = max(0.70, min(1.25, 1.0 / math.sqrt(max(0.50, b60))))

            if ker_ok and vr_v >= 1.0 and st_now == 1 and st_prev == -1 and bc > e50 and wk_bull and btc_ok and ext_l <= 3.5 and fv <= 0.0003:
                eff_r = risk_l_tr * vol_mult * gz_mult * _meta_mult("LONG", "TR") * _breadth_mult("LONG") * beta_m
                cands.append((105.0 + low_atr_pts, sym, "LONG", "TR", bc, sl_l_tr * atr_v, sl_l_tr * eff_atr, eff_r))
            elif sym in bluechips and bc > e50 and wk_bull and btc_ok and d["rsi2"][idx] < 12.0 and fv <= 0.0003:
                eff_r = risk_l_mr * vol_mult * gz_mult * _meta_mult("LONG", "MR") * _breadth_mult("LONG") * beta_m
                cands.append((min(99.9, 50.0 + low_atr_pts * 0.5 + (12.0 - d["rsi2"][idx])), sym, "LONG", "MR", bc, sl_l_mr * atr_v, sl_l_mr * eff_atr, eff_r))
            elif ker_ok and btc_bear and bc < e50 and e50 < e140 and fv >= -0.0003:
                eff_r = risk_s_tr * vol_mult * gz_mult * _meta_mult("SHORT", "TR") * _breadth_mult("SHORT") * beta_m
                if st_now == -1 and st_prev == 1:
                    cands.append((105.0 + low_atr_pts, sym, "SHORT", "TR", bc, sl_s_tr * atr_v, sl_s_tr * eff_atr, eff_r))
                elif st_now == -1 and bh >= e20 and bc < e20 and d["c"][idx - 1] >= d["ema20"][idx - 1]:
                    cands.append((102.0 + low_atr_pts, sym, "SHORT", "TR", bc, sl_s_tr * atr_v, sl_s_tr * eff_atr, eff_r))

        cands.sort(key=lambda x: x[0], reverse=True)
        opened_today = 0
        for _, sym, side, kind, ep, sd_hard, sd_sizing, eff_r in cands:
            if len(open_pos) >= max_slots or opened_today >= max_new_per_day:
                break
            if kind == "MR" and sum(1 for op in open_pos.values() if op["kind"] == "MR") >= max_mr_slots:
                continue
            if side == "SHORT" and sum(1 for op in open_pos.values() if op["side"] == "SHORT") >= max_short_slots:
                continue

            sizing_sl = (ep - sd_hard) if side == "LONG" else (ep + sd_hard)
            if sizing_sl <= 0:
                continue

            # Correlation / Markowitz Covariance / Carver IDM adjustment
            if corr_mode in ("CORR_PEN_35", "CORR_PEN_50", "IDM_CARVER") and open_pos:
                s_new = 1.0 if side == "LONG" else -1.0
                sum_pos_corr = 0.0
                sum_signed_corr = 0.0
                for osym, op in open_pos.items():
                    # Only count un-hedged open positions (risk > 0)
                    op_r = ((op["entry"] - op["sl"]) if op["side"] == "LONG" else (op["sl"] - op["entry"])) * op["qty"]
                    if op_r <= 0:
                        continue
                    s_op = 1.0 if op["side"] == "LONG" else -1.0
                    rho = _causal_corr_60(prepped, sym, osym, t, "ts", 60, 0.60)
                    signed_rho = s_new * s_op * rho
                    sum_signed_corr += signed_rho
                    if signed_rho > 0:
                        sum_pos_corr += signed_rho
                if corr_mode == "CORR_PEN_35":
                    eff_r *= max(0.55, 1.0 / math.sqrt(1.0 + 0.35 * sum_pos_corr))
                elif corr_mode == "CORR_PEN_50":
                    eff_r *= max(0.50, 1.0 / math.sqrt(1.0 + 0.50 * sum_pos_corr))
                elif corr_mode == "IDM_CARVER":
                    # Carver IDM: boost if diversifying / hedged, penalize if stacking correlated positions
                    eff_r *= max(0.65, min(1.25, 1.0 / math.sqrt(max(0.55, 1.0 + 0.30 * sum_signed_corr))))

            # Portfolio heat check (Linear vs Markowitz Covariance Heat vs Soft-Fit)
            if corr_mode in ("COV_HEAT_8", "COV_HEAT_10"):
                cov_cap = 8.0 if corr_mode == "COV_HEAT_8" else 10.0
                # Compute exact portfolio 1-SL variance heat sqrt(r^T Sigma r)
                active_items = []
                for osym, op in open_pos.items():
                    r_usd = max(0.0, ((op["entry"] - op["sl"]) if op["side"] == "LONG" else (op["sl"] - op["entry"])) * op["qty"])
                    if r_usd > 0:
                        active_items.append((osym, 1.0 if op["side"] == "LONG" else -1.0, (r_usd / max(eq, 1e-9)) * 100.0))
                s_new = 1.0 if side == "LONG" else -1.0
                # Existing variance + cross-terms with candidate
                var_old = 0.0
                for i in range(len(active_items)):
                    var_old += active_items[i][2] ** 2
                    for j in range(i + 1, len(active_items)):
                        rho_ij = _causal_corr_60(prepped, active_items[i][0], active_items[j][0], t, "ts", 60, 0.60)
                        var_old += 2.0 * active_items[i][1] * active_items[j][1] * rho_ij * active_items[i][2] * active_items[j][2]
                b_cross = 0.0
                for osym, s_op, r_op in active_items:
                    rho_c = _causal_corr_60(prepped, sym, osym, t, "ts", 60, 0.60)
                    b_cross += 2.0 * s_new * s_op * rho_c * r_op
                # Solve r^2 + b_cross*r + (var_old - cov_cap^2) <= 0
                rem_var = cov_cap * cov_cap - var_old
                if rem_var <= 0:
                    continue
                disc = b_cross * b_cross + 4.0 * rem_var
                r_max_cov = max(0.0, (-b_cross + math.sqrt(max(0.0, disc))) / 2.0)
                if r_max_cov < min_soft_risk:
                    continue
                eff_r = min(eff_r, r_max_cov)
            else:
                cur_open_r = sum(max(0.0, ((op["entry"] - op["sl"]) if op["side"] == "LONG" else (op["sl"] - op["entry"])) * op["qty"]) for op in open_pos.values() if op["side"] == side) / max(eq, 1e-9) * 100.0
                if max_port_risk_pct > 0 and (cur_open_r + eff_r > max_port_risk_pct):
                    if soft_heat_fit:
                        rem_r = max_port_risk_pct - cur_open_r
                        if rem_r < min_soft_risk:
                            continue
                        eff_r = rem_r
                    else:
                        continue

            lev = lev_major if sym in ("BTCUSDT", "ETHUSDT") else lev_alt
            ex_not = sum(abs(op["qty"] * op["last"]) for op in open_pos.values())
            avail_m = max(0.0, eq - sum(abs(op["qty"] * op["last"]) / op["lev"] for op in open_pos.values()))
            min_not = 100.0 if sym in ("BTCUSDT", "ETHUSDT") else 20.0

            eff_eq = _tharp_equity_base(eq, open_pos, eq_base_mode, "sl")
            risk_usd = eff_eq * (max(0.25, min(eff_r, 12.0)) / 100.0)
            raw_not = (risk_usd / max(sd_sizing, 1e-9)) * ep
            max_slot_not = (eff_eq / max(1, max_slots)) * lev * slot_not_mult
            max_port_not = eq * lev * port_lev_cap_mult
            rem_not = max(0.0, max_port_not - ex_not)
            notl = min(raw_not, max_slot_not, rem_not)
            if notl < eq * 0.03:
                continue
            qty = notl / ep
            mrg = notl / max(1.0, lev)

            if notl < min_not:
                rq = min_not / ep
                if (sd_hard * rq / max(eq, 1e-9)) * 100.0 <= min(eff_r * 1.35, 6.5) and (min_not / lev) <= avail_m * 0.92:
                    qty, notl, mrg = rq, min_not, min_not / lev
                else:
                    continue
            if mrg > avail_m * 0.92:
                mrg = avail_m * 0.90; notl = mrg * lev; qty = notl / ep
                if notl < min_not:
                    continue

            tp_px = max(0.0, ep - short_hard_tp_r * sd_hard) if (side == "SHORT" and kind == "TR") else 0.0
            open_pos[sym] = {
                "sym": sym, "side": side, "kind": kind, "lev": lev, "entry": ep, "ie": ep, "qty": qty, "iq": qty,
                "sl": sizing_sl, "sd": sd_hard, "tp": tp_px,
                "be": False, "stepped": False, "pyr": False,
                "best": ep, "fee": notl * fee_open, "funding": 0.0, "open_ts": t, "last": ep,
            }
            opened_today += 1

        upnl = sum((((op["last"] - op["entry"]) if op["side"] == "LONG" else (op["entry"] - op["last"])) * op["qty"] - op["fee"] - op["funding"]) for op in open_pos.values())
        day_eq = max(10.0, eq + upnl)
        deq[bs._date_str(t)] = day_eq
        eq_hist.append(day_eq)

    return deq, trades, {"liqs": liqs, "worst_tr_pct": round(worst_trade_pct, 2), **sxp._side_pnl_breakdown(trades)}


# ---------------------------------------------------------------------------
# 3. Institutional Gold & Silver 4h+1D V3.4+ Sizing Simulator
# ---------------------------------------------------------------------------
def sim_gold_v35(
    prepped: Dict[str, Dict[str, Any]],
    cap: float,
    sy: int,
    ey: int,
    use_min_lot: bool = True,
    cfg: Optional[Dict[str, Any]] = None,
    fee_mult: float = 1.0,
) -> Tuple[Dict[str, float], List[Dict[str, Any]], Dict[str, Any]]:
    cfg = cfg or {}
    fee_side = 0.00008 * fee_mult
    bar_ms = 4 * 3600 * 1000
    all_ts = sorted({int(t) for d in prepped.values() for t in d["ts"] if sy <= bs._year_of(int(t)) <= ey})
    eq = float(cap); peak_eq = float(cap); eq_hist: List[float] = []
    open_pos: Dict[str, Dict[str, Any]] = {}; cd_until: Dict[str, int] = {}
    trades: List[Dict[str, Any]] = []; deq: Dict[str, float] = {}

    risk_tr_l = float(cfg.get("risk_tr_l", 2.5))
    risk_mr_l = float(cfg.get("risk_mr_l", 2.5))
    risk_mr_s = float(cfg.get("risk_mr_s", 2.5))
    max_lev = float(cfg.get("max_lev", 8.0))
    hawk_scale = float(cfg.get("hawk_scale", 0.60))
    pyr_frac = float(cfg.get("pyr_frac", 1.0))
    slot_not_mult = float(cfg.get("slot_not_mult", 1.5))
    port_lev_mult = float(cfg.get("port_lev_mult", 1.05))
    dml_cap = float(cfg.get("dml_cap", 6.0))

    vol_mode = str(cfg.get("vol_mode", "ATR14"))
    eq_base_mode = str(cfg.get("eq_base_mode", "REALIZED"))
    meta_mode = str(cfg.get("meta_mode", ""))
    gz_mode = str(cfg.get("gz_mode", ""))
    worst_trade_pct = 0.0

    for t in all_ts:
        closed_syms = set()
        for sym in list(open_pos.keys()):
            d = prepped[sym]; idx = d["ts_map"].get(t)
            if idx is None or idx < 65: continue
            p = open_pos[sym]; bo, bh, bl, bc = d["o"][idx], d["h"][idx], d["l"][idx], d["c"][idx]
            atr_v = d["atr"][idx]; side, kind = p["side"], p["kind"]
            days_h = (t - p["open_ts"]) / 86_400_000.0
            ex = None; rsn = None

            if side == "LONG" and bl <= p["sl"]: ex = min(bo, p["sl"]); rsn = "HARD_SL"
            elif side == "SHORT" and bh >= p["sl"]: ex = max(bo, p["sl"]); rsn = "HARD_SL"
            elif side == "LONG" and kind == "TR" and d["htf_bear"][idx]: ex = bc; rsn = "1D_BEAR"
            elif side == "LONG" and kind == "MR" and (bc > d["ema4"][idx] or d["rsi2"][idx] > 75.0 or days_h >= 3.0): ex = bc; rsn = "MR_LONG_EXIT"
            elif side == "SHORT" and kind == "MR" and (bc < d["ema4"][idx] or d["rsi2"][idx] < 25.0 or days_h >= 3.0): ex = bc; rsn = "MR_SHORT_EXIT"

            if ex is not None:
                eq_before = eq
                gross = ((ex - p["entry"]) * p["qty"]) if side == "LONG" else ((p["entry"] - ex) * p["qty"])
                net_rem = gross - p["fee"] - abs(p["qty"] * ex) * fee_side
                eq = max(10.0, eq + net_rem)
                worst_trade_pct = min(worst_trade_pct, (net_rem / max(eq_before, 10.0)) * 100.0)
                trades.append({"sym": sym, "side": side, "kind": kind, "close_year": bs._year_of(t), "pnl_usd": net_rem, "reason": rsn})
                if rsn == "HARD_SL" and net_rem < 0: cd_until[sym] = t + 2 * bar_ms
                del open_pos[sym]; closed_syms.add(sym); continue

            if kind == "TR" and side == "LONG":
                p["best"] = max(p["best"], bh, bc)
                if not p["be"] and bh >= p["ie"] + 1.5 * p["sd"]:
                    p["sl"] = max(p["sl"], p["ie"] + 0.15 * p["sd"]); p["be"] = True
                if p["be"] and not p["pyr"] and pyr_frac > 0.0 and bh >= p["ie"] + 2.0 * p["sd"]:
                    ppx = max(bo, p["ie"] + 2.0 * p["sd"])
                    tot_not = sum(abs(op["qty"] * op["last"]) for op in open_pos.values())
                    add_q = min(p["iq"] * pyr_frac, max(0.0, eq * max_lev * port_lev_mult - tot_not) / max(ppx, 1e-9))
                    if use_min_lot:
                        spec = bot_mt5_bridge.get_mt5_contract_spec(sym, "GOLD")
                        su = float(spec["lot_step"]) * float(spec["contract_size"])
                        mu = float(spec["min_lot"]) * float(spec["contract_size"])
                        add_q = math.floor((add_q + 1e-9) / su) * su
                        if add_q < mu: add_q = 0.0
                    if add_q > 0:
                        used_bm = sum(abs(op["qty"] * op["last"]) / 20.0 for op in open_pos.values())
                        if (add_q * ppx / 20.0) <= max(0.0, (eq - used_bm) * 0.92):
                            nq = p["qty"] + add_q; p["entry"] = (p["entry"] * p["qty"] + ppx * add_q) / nq
                            p["qty"] = nq; p["fee"] += add_q * ppx * fee_side
                            p["sl"] = max(p["sl"], p["ie"] + 0.25 * p["sd"]); p["pyr"] = True
                if (p["best"] - p["ie"]) >= 4.0 * p["sd"]:
                    csl = min(p["best"] - 5.0 * atr_v, bc * 0.998)
                    if csl > p["sl"]: p["sl"] = csl
            p["last"] = bc

        cur_eq_mtm = max(10.0, eq + sum((((op["last"] - op["entry"]) if op["side"] == "LONG" else (op["entry"] - op["last"])) * op["qty"] - op["fee"]) for op in open_pos.values()))
        if cur_eq_mtm > peak_eq: peak_eq = cur_eq_mtm
        cur_dd_pct = ((cur_eq_mtm / max(peak_eq, 1e-9)) - 1.0) * 100.0
        gz_mult = _grossman_zhou_mult(cur_dd_pct, eq_hist, cur_eq_mtm, gz_mode)

        cands = []
        for sym, d in prepped.items():
            if sym in open_pos or sym in closed_syms: continue
            idx = d["ts_map"].get(t)
            if idx is None or idx < 65 or cd_until.get(sym, 0) > t: continue
            bh, bl, bc = d["h"][idx], d["l"][idx], d["c"][idx]
            atr_v = float(d["atr"][idx])
            eff_atr = _effective_sizing_atr(d, idx, vol_mode)
            c5_now, c5_prev = int(d["c5_b"][idx]), int(d["c5_b"][idx - 1])
            lm = hawk_scale if (d.get("hawkish") is not None and d["hawkish"][idx]) else 1.0
            ext_e20_g = (bc - d["ema20"][idx]) / max(atr_v, 1e-9)
            chop_v = float(d["chop14"][idx])
            adx_v = float(d["adx"][idx])

            def _gold_meta(kind_s: str) -> float:
                if not meta_mode:
                    return 1.0
                amp = 0.20 if meta_mode == "PRADO_20" else 0.30
                if kind_s == "TR":
                    z_c5 = 1.0 if c5_now >= 5 else -0.5
                    z_chop = max(-2.0, min(2.0, (48.0 - chop_v) / 8.0))
                    z_adx = max(-2.0, min(2.0, (adx_v - 24.0) / 8.0))
                    z_avg = (z_c5 + z_chop + z_adx) / 3.0
                else:
                    z_ibs = max(-2.0, min(2.0, (0.15 - float(d["ibs"][idx])) / 0.12)) if kind_s == "MR_L" else max(-2.0, min(2.0, (float(d["ibs"][idx]) - 0.85) / 0.12))
                    z_avg = z_ibs
                return max(1.0 - amp, min(1.0 + amp, 1.0 + amp * math.tanh(z_avg)))

            if d["htf_bull"][idx] and d["wk_bull"][idx] and c5_now >= 4 and c5_prev < 4 and chop_v < 58.0 and ext_e20_g <= 2.5:
                cands.append((100.0 + adx_v, sym, "LONG", "TR", bc, 2.0 * atr_v, 2.0 * eff_atr, risk_tr_l * gz_mult * _gold_meta("TR"), lm))
            elif d["htf_bull"][idx] and d["wk_bull"][idx] and d["rsi2"][idx] < 15.0 and d["crsi"][idx] < 22.0 and d["ibs"][idx] <= 0.30:
                cands.append((80.0 + (15.0 - d["rsi2"][idx]), sym, "LONG", "MR", bc, 2.5 * atr_v, 2.5 * eff_atr, risk_mr_l * gz_mult * _gold_meta("MR_L"), lm))
            elif d["htf_bear"][idx] and d["wk_bear"][idx] and d["rsi2"][idx] > 88.0 and d["ibs"][idx] >= 0.70:
                cands.append((float(d["rsi2"][idx]), sym, "SHORT", "MR", bc, 2.5 * atr_v, 2.5 * eff_atr, risk_mr_s * gz_mult * _gold_meta("MR_S"), 1.0))

        cands.sort(key=lambda x: x[0], reverse=True)
        for _, sym, side, kind, ep, sd_hard, sd_sizing, eff_r, lm in cands:
            if sym in open_pos or len(open_pos) >= 2: continue
            sizing_sl = (ep - sd_hard) if side == "LONG" else (ep + sd_hard)
            ex_not = sum(abs(op["qty"] * op["last"]) for op in open_pos.values())
            cur_r = sum(max(0.0, ((op["entry"] - op["sl"]) if op["side"] == "LONG" else (op["sl"] - op["entry"])) * op["qty"]) for op in open_pos.values())
            avail_m = max(0.0, eq - sum(abs(op["qty"] * op["last"]) / 20.0 for op in open_pos.values()))

            eff_eq = _tharp_equity_base(eq, open_pos, eq_base_mode, "sl")
            risk_usd = eff_eq * (max(0.25, min(eff_r, 10.0)) / 100.0) * lm
            raw_not = (risk_usd / max(sd_sizing, 1e-9)) * ep
            max_slot_not = (eff_eq / 2.0) * max_lev * slot_not_mult * lm
            rem_not = max(0.0, eq * max_lev * port_lev_mult - ex_not)
            notl = min(raw_not, max_slot_not, rem_not)
            if notl < eq * 0.03: continue
            qty = notl / ep; mrg = notl / max(1.0, max_lev)

            if use_min_lot:
                acct_s = {"mode": "LIVE", "exchange": "EXNESS_CFD", "mt5_bridge": {"configured": True}, "daily_max_loss_pct": dml_cap, "max_slots": 2}
                ok_g, qty, notl, mrg, _ = bot_engine._apply_exchange_minimum_guard(
                    acct=acct_s, exec_mode="LIVE", sym=sym, strat_market="GOLD",
                    live_p=ep, sl_ref=sizing_sl, eq_now=eq, risk_pct=eff_r, max_lev=max_lev, usable_margin=avail_m * 0.92,
                    qty=qty, notional_usd=notl, margin_usd=mrg,
                    current_open_risk_pct=(cur_r / max(eq, 1e-9)) * 100.0, existing_notional=ex_not, daily_max_loss_pct=dml_cap, max_slots=2,
                )
                if not ok_g: continue
            if qty <= 0: continue
            open_pos[sym] = {
                "sym": sym, "side": side, "kind": kind, "entry": ep, "ie": ep, "qty": qty, "iq": qty,
                "sl": sizing_sl, "sd": sd_hard, "be": False, "pyr": False, "best": ep, "fee": notl * fee_side, "open_ts": t, "last": ep,
            }

        upnl = sum((((op["last"] - op["entry"]) if op["side"] == "LONG" else (op["entry"] - op["last"])) * op["qty"] - op["fee"]) for op in open_pos.values())
        day_eq = max(10.0, eq + upnl)
        deq[bs._date_str(t)] = day_eq
        eq_hist.append(day_eq)
    return deq, trades, {"worst_tr_pct": round(worst_trade_pct, 2), **sxp._side_pnl_breakdown(trades)}


# ---------------------------------------------------------------------------
# 4. Institutional US Stocks 1D V3.4+ Sizing Simulator
# ---------------------------------------------------------------------------
def sim_us_v35(
    prepped: Dict[str, Dict[str, Any]],
    spy_reg: Dict[int, Dict[str, Any]],
    breadth_map: Dict[str, Dict[str, float]],
    cap: float,
    sy: int,
    ey: int,
    use_min_lot: bool = True,
    cfg: Optional[Dict[str, Any]] = None,
    fee_mult: float = 1.0,
) -> Tuple[Dict[str, float], List[Dict[str, Any]], Dict[str, Any]]:
    cfg = cfg or {}
    fee_side = 0.0001 * fee_mult
    exness_skip_etfs = bot_engine._EXNESS_UNSUPPORTED_US_ETFS

    long_risk = float(cfg.get("long_risk", 3.0))
    max_lev = float(cfg.get("max_lev", 2.0))
    max_slots = int(cfg.get("max_slots", 5))
    sizing_sl_atr = float(cfg.get("sizing_sl_atr", 2.5))
    hard_sl_atr = float(cfg.get("hard_sl_atr", 4.5))
    spy_vt = float(cfg.get("spy_vt", 0.16))
    slot_not_mult = float(cfg.get("slot_not_mult", 1.5))
    port_lev_mult = float(cfg.get("port_lev_mult", 1.25))
    dml_cap = float(cfg.get("dml_cap", 6.0))

    vol_mode = str(cfg.get("vol_mode", "ATR14"))
    eq_base_mode = str(cfg.get("eq_base_mode", "REALIZED"))
    corr_mode = str(cfg.get("corr_mode", ""))          # CORR_PEN_35 | CORR_PEN_50 | IDM_CARVER | BETA_NORM
    meta_mode = str(cfg.get("meta_mode", ""))          # PRADO_20 | PRADO_30
    breadth_mode = str(cfg.get("breadth_mode", ""))    # BREADTH_HIGH | BREADTH_DIP
    gz_mode = str(cfg.get("gz_mode", ""))              # GZ_TIGHT_25 | GZ_RECOV_25

    spy = prepped["SPY"]
    spy_dates = [(bs._date_str(int(t)), int(t)) for t in spy["ts"] if sy <= bs._year_of(int(t)) <= ey]
    eq = float(cap); peak_eq = float(cap); eq_hist: List[float] = []
    open_pos: Dict[str, Dict[str, Any]] = {}; cd_idx: Dict[str, int] = {}; p_in = []; p_out = {}
    trades = []; deq = {}; worst_trade_pct = 0.0

    for day_i, (dstr, t) in enumerate(spy_dates):
        for sym, rsn in list(p_out.items()):
            if sym not in open_pos: continue
            d = prepped[sym]; idx = d["date_map"].get(dstr)
            if idx is None: continue
            p = open_pos[sym]; ex = d["o"][idx]; eq_b = eq
            net = (ex - p["entry"]) * p["qty"] - p["fee"] - abs(p["qty"] * ex) * fee_side
            eq = max(10.0, eq + net)
            worst_trade_pct = min(worst_trade_pct, (net / max(eq_b, 10.0)) * 100.0)
            trades.append({"sym": sym, "side": "LONG", "kind": "MR", "close_year": bs._year_of(t), "pnl_usd": net, "reason": rsn})
            if net < 0 and "SL" in rsn: cd_idx[sym] = day_i + 1
            del open_pos[sym]
        p_out.clear()

        p_in.sort(key=lambda x: x["score"], reverse=True)
        opened_today = set()
        for po in p_in:
            sym = po["sym"]
            if sym in open_pos or len(open_pos) >= max_slots:
                continue
            d = prepped[sym]; idx = d["date_map"].get(dstr)
            if idx is None: continue
            bo, bh, bl, bc = d["o"][idx], d["h"][idx], d["l"][idx], d["c"][idx]
            if bo <= 0 or po["sig_c"] <= 0: continue
            gap = (bo / po["sig_c"]) - 1.0
            if gap < -0.05 or gap > 0.01: continue
            ssl_px = round(bo - sizing_sl_atr * po["sig_atr"], 2)
            hsl_px = round(bo - hard_sl_atr * po["sig_atr"], 2)
            sd_sizing = max(0.01, sizing_sl_atr * po["sig_eff_atr"])
            if ssl_px <= 0 or hsl_px <= 0: continue

            eff_r = po["eff_r"]
            if corr_mode in ("CORR_PEN_35", "CORR_PEN_50", "IDM_CARVER") and open_pos:
                sum_pos_corr = 0.0
                for osym in open_pos.keys():
                    rho = _causal_corr_60(prepped, sym, osym, po["sig_dstr"], "date", 60, 0.35)
                    if rho > 0:
                        sum_pos_corr += rho
                if corr_mode == "CORR_PEN_35":
                    eff_r *= max(0.55, 1.0 / math.sqrt(1.0 + 0.35 * sum_pos_corr))
                elif corr_mode == "CORR_PEN_50":
                    eff_r *= max(0.50, 1.0 / math.sqrt(1.0 + 0.50 * sum_pos_corr))
                elif corr_mode == "IDM_CARVER":
                    # Diversifying across low-corr US stocks: compare actual sum_pos_corr vs average 0.45*n
                    avg_exp = 0.45 * len(open_pos)
                    ratio = (1.0 + 0.40 * avg_exp) / (1.0 + 0.40 * sum_pos_corr)
                    eff_r *= max(0.70, min(1.25, math.sqrt(ratio)))

            ex_not = sum(abs(o["qty"] * o["last"]) for o in open_pos.values())
            cur_r_pct = sum(max(0.0, (o["entry"] - o["ssl"]) * o["qty"]) for o in open_pos.values()) / max(eq, 1e-9) * 100.0
            avail_m = max(0.0, eq - ex_not / 5.0)

            eff_eq = _tharp_equity_base(eq, open_pos, eq_base_mode, "ssl")
            risk_usd = eff_eq * (max(0.25, min(eff_r, 12.0)) / 100.0)
            raw_not = (risk_usd / max(sd_sizing, 1e-9)) * bo
            max_slot_not = (eff_eq / max(1, max_slots)) * max_lev * slot_not_mult
            rem_not = max(0.0, eq * max_lev * port_lev_mult - ex_not)
            notl = min(raw_not, max_slot_not, rem_not)
            if notl < eq * 0.03: continue
            qty = notl / bo; mrg = notl / max(1.0, max_lev)

            if use_min_lot:
                acct_s = {"mode": "LIVE", "exchange": "EXNESS_CFD", "mt5_bridge": {"configured": True}, "daily_max_loss_pct": dml_cap, "max_slots": max_slots}
                ok_g, qty, notl, mrg, _ = bot_engine._apply_exchange_minimum_guard(
                    acct=acct_s, exec_mode="LIVE", sym=sym, strat_market="US_STOCK",
                    live_p=bo, sl_ref=ssl_px, eq_now=eq, risk_pct=eff_r, max_lev=max_lev, usable_margin=avail_m * 0.92,
                    qty=qty, notional_usd=notl, margin_usd=mrg,
                    current_open_risk_pct=cur_r_pct, existing_notional=ex_not, daily_max_loss_pct=dml_cap, max_slots=max_slots,
                )
                if not ok_g: continue
            if qty <= 0: continue
            open_pos[sym] = {"sym": sym, "side": "LONG", "entry": bo, "qty": qty, "ssl": ssl_px, "hsl": hsl_px, "fee": notl * fee_side, "open_ts": t, "last": bc}
            opened_today.add(sym)
            if bl <= hsl_px:
                eq_b = eq; net = (hsl_px - bo) * qty - open_pos[sym]["fee"] - abs(qty * hsl_px) * fee_side
                eq = max(10.0, eq + net); worst_trade_pct = min(worst_trade_pct, (net / max(eq_b, 10.0)) * 100.0)
                trades.append({"sym": sym, "side": "LONG", "kind": "MR", "close_year": bs._year_of(t), "pnl_usd": net, "reason": "SAME_BAR_SL"})
                cd_idx[sym] = day_i + 1; del open_pos[sym]; continue
            if idx > 0 and bc > d["h"][idx - 1]:
                p_out[sym] = "MR_EXIT"
        p_in = []

        for sym in list(open_pos.keys()):
            if sym in opened_today: continue
            d = prepped[sym]; idx = d["date_map"].get(dstr)
            if idx is None: continue
            p = open_pos[sym]; bo, bh, bl, bc = d["o"][idx], d["h"][idx], d["l"][idx], d["c"][idx]
            days_h = (t - p["open_ts"]) / 86_400_000.0
            if bl <= p["hsl"]:
                ex = min(bo, p["hsl"]); eq_b = eq
                net = (ex - p["entry"]) * p["qty"] - p["fee"] - abs(p["qty"] * ex) * fee_side
                eq = max(10.0, eq + net); worst_trade_pct = min(worst_trade_pct, (net / max(eq_b, 10.0)) * 100.0)
                trades.append({"sym": sym, "side": "LONG", "kind": "MR", "close_year": bs._year_of(t), "pnl_usd": net, "reason": "HARD_SL"})
                if net < 0: cd_idx[sym] = day_i + 1
                del open_pos[sym]; continue
            p["last"] = bc
            if idx > 0 and bc > d["h"][idx - 1]: p_out[sym] = "MR_EXIT"
            elif days_h >= 16.0: p_out[sym] = "TIME_EXIT"

        cur_eq_mtm = max(10.0, eq + sum(((o["last"] - o["entry"]) * o["qty"] - o["fee"]) for o in open_pos.values()))
        if cur_eq_mtm > peak_eq: peak_eq = cur_eq_mtm
        cur_dd_pct = ((cur_eq_mtm / max(peak_eq, 1e-9)) - 1.0) * 100.0
        gz_mult = _grossman_zhou_mult(cur_dd_pct, eq_hist, cur_eq_mtm, gz_mode)

        sreg = spy_reg.get(t, {"is_bull": False, "ema50_up": True, "ann_vol_20": 0.14})
        svol = float(sreg["ann_vol_20"])
        vol_mult = (min(1.0, max(0.45, spy_vt / svol)) if svol > spy_vt else 1.0) if spy_vt > 0.0 else 1.0
        br_gt50 = float(breadth_map.get(dstr, {}).get("gt50", 0.60))

        br_mult = 1.0
        if breadth_mode == "BREADTH_HIGH":
            if br_gt50 >= 0.65: br_mult = 1.15
            elif br_gt50 < 0.40: br_mult = 0.75
        elif breadth_mode == "BREADTH_DIP":
            # In a SPY bull market, washed-out breadth (0.30..0.55) = deep oversold bounce!
            if 0.30 <= br_gt50 <= 0.55: br_mult = 1.20
            elif br_gt50 >= 0.80: br_mult = 0.85

        if sreg["is_bull"] and sreg["ema50_up"]:
            for sym, d in prepped.items():
                if sym == "SPY" or sym in exness_skip_etfs or sym in open_pos or cd_idx.get(sym, -1) >= day_i: continue
                idx = d["date_map"].get(dstr)
                if idx is None or idx < 205: continue
                bc, m2 = d["c"][idx], d["ma200"][idx]
                if not np.isfinite(m2) or bc <= m2 or d["ema50"][idx] <= m2 or bc <= d["ema50"][idx]: continue
                rsi2_v, crsi_v, cmf_v, adx_v = float(d["rsi2"][idx]), float(d["crsi"][idx]), float(d["cmf"][idx]), float(d["adx"][idx])
                if rsi2_v < 20.0 and crsi_v < 18.0 and cmf_v > 0.0 and adx_v >= 22.0 and d["atr_pct"][idx] <= 0.050:
                    h252 = d["h252"][idx] if np.isfinite(d["h252"][idx]) and d["h252"][idx] > 0 else bc
                    near_h = max(0.0, min(1.0, bc / h252))

                    mm = 1.0
                    if meta_mode:
                        amp = 0.20 if meta_mode == "PRADO_20" else 0.30
                        z_rsi = max(-2.0, min(2.0, (11.0 - rsi2_v) / 5.0))
                        z_crsi = max(-2.0, min(2.0, (11.0 - crsi_v) / 5.0))
                        z_adx = max(-2.0, min(2.0, (adx_v - 28.0) / 8.0))
                        z_cmf = max(-2.0, min(2.0, (cmf_v - 0.10) / 0.08))
                        z_nh = max(-2.0, min(2.0, (near_h - 0.85) / 0.10))
                        z_avg = (z_rsi + z_crsi + z_adx + z_cmf + z_nh) / 5.0
                        mm = max(1.0 - amp, min(1.0 + amp, 1.0 + amp * math.tanh(z_avg)))

                    bm = 1.0
                    if corr_mode == "BETA_NORM":
                        b60 = float(d["beta60"][idx])
                        bm = max(0.70, min(1.25, 1.0 / math.sqrt(max(0.50, b60))))

                    eff_atr = _effective_sizing_atr(d, idx, vol_mode)
                    p_in.append({
                        "score": 100.0 + near_h * 50.0, "sym": sym, "sig_c": bc, "sig_dstr": dstr,
                        "sig_atr": float(d["atr"][idx]), "sig_eff_atr": eff_atr,
                        "eff_r": long_risk * vol_mult * gz_mult * br_mult * mm * bm,
                    })

        upnl = sum(((o["last"] - o["entry"]) * o["qty"] - o["fee"]) for o in open_pos.values())
        day_eq = max(10.0, eq + upnl)
        deq[dstr] = day_eq
        eq_hist.append(day_eq)
    return deq, trades, {"worst_tr_pct": round(worst_trade_pct, 2)}


# ---------------------------------------------------------------------------
# 5. Phase A Runner: Single-Factor Institutional Ablation (Smooth $10k IS/OOS/6Y + LIVE)
# ---------------------------------------------------------------------------
def _fmt_row(lbl: str, m6: Dict[str, Any], mis: Dict[str, Any], moo: Dict[str, Any], mlive: Dict[str, Any], extra: str = "") -> str:
    return (
        f"  {lbl:<30} | 6Y$10k: {m6['cagr_pct']:>+5.1f}% DD{m6['max_dd_pct']:>5.1f}% Cal{m6['calmar']:>4.2f} Sh{m6['sharpe']:>4.2f} Ulc{m6['ulcer']:>4.1f} WR{m6['wr_pct']:>4.1f}%"
        f" | IS:{mis['cagr_pct']:>+5.1f}%/{mis['max_dd_pct']:>5.1f}% | OOS:{moo['cagr_pct']:>+5.1f}%/{moo['max_dd_pct']:>5.1f}%"
        f" | LIVE:{mlive['cagr_pct']:>+5.1f}%/{mlive['max_dd_pct']:>5.1f}%{extra}"
    )


def main() -> None:
    CAP_GOLD, CAP_CRYPTO, CAP_US = 1250.00, 1520.39, 770.98
    gd, cd, ud = bs.ensure_market_cache(bs.DEFAULT_CACHE_DIR, refresh=False)
    md, fd = bs.ensure_v3_aux_cache(bs.DEFAULT_CACHE_DIR, list(cd["symbols"].keys()), refresh=False)

    print("[Prep] Enriching causal institutional sizing features (Carver ATR50/P20, Yang-Zhang, 60D Beta, Universe Breadth)...")
    paxg = {"XAUUSD": bs.prepare_gold_symbol("XAUUSD", gd["PAXG_4h"], gd["PAXG_1D"], macro_data=md)}
    sep._enrich_gold(paxg, {"XAUUSD": gd["PAXG_4h"]}, {"XAUUSD": gd["PAXG_1D"]})
    sxp.enrich_exit_features(paxg); ssl.enrich_sl_features(paxg)
    enrich_v35_sizing_features(paxg, None, "ts")

    crypto_prep, btc_reg, btc_vol10 = bs.prepare_crypto_universe(cd["symbols"], funding_data=fd)
    sep._enrich_crypto(crypto_prep, cd["symbols"]); sxp.enrich_exit_features(crypto_prep); ssl.enrich_sl_features(crypto_prep)
    c_breadth, _ = enrich_v35_sizing_features(crypto_prep, "BTCUSDT", "ts")

    us_prep, spy_reg = bs.prepare_us_universe(ud["symbols"])
    sep._enrich_us(us_prep, ud["symbols"]); sxp.enrich_exit_features(us_prep); ssl.enrich_sl_features(us_prep)
    u_breadth, _ = enrich_v35_sizing_features(us_prep, "SPY", "date")

    out: Dict[str, Any] = {"generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "crypto": [], "gold": [], "us": []}

    # ==================== A. CRYPTO SINGLE-FACTOR ABLATION ====================
    print("\n" + "=" * 145)
    print("PHASE A1 · CRYPTO 1D (48 COINS) — INSTITUTIONAL SIZING ABLATION (Base = V3.4 Current; Smooth $10k Full/IS/OOS + LIVE $1,520)")
    print("=" * 145)
    c_tests = [
        ("00_V34_BASE", {}),
        ("01_CLEAN_S30 (S2.5->3.0)", {"risk_s_tr": 3.0}),
        ("02_CARVER_BLEND_70_30", {"vol_mode": "CARVER_BLEND_70_30"}),
        ("03_CARVER_FLOOR_P20", {"vol_mode": "CARVER_FLOOR_P20"}),
        ("04_CARVER_FLOOR_P35", {"vol_mode": "CARVER_FLOOR_P35"}),
        ("05_CARVER_MAX_BLEND", {"vol_mode": "CARVER_MAX_BLEND"}),
        ("06_YZ_FLOOR (Gap-Aware)", {"vol_mode": "YZ_FLOOR"}),
        ("07_YZ_BLEND (50/50 ATR+YZ)", {"vol_mode": "YZ_BLEND"}),
        ("08_THARP_CORE (Eq-OpenRisk)", {"eq_base_mode": "THARP_CORE"}),
        ("09_THARP_HOUSE_05 (+0.5Lock)", {"eq_base_mode": "THARP_HOUSE_05"}),
        ("10_THARP_HOUSE_10 (+1.0Lock)", {"eq_base_mode": "THARP_HOUSE_10"}),
        ("11_THARP_HYBRID_05", {"eq_base_mode": "THARP_HYBRID_05"}),
        ("12_THARP_HYBRID_10", {"eq_base_mode": "THARP_HYBRID_10"}),
        ("13_THARP_MTM_EQUITY", {"eq_base_mode": "THARP_MTM"}),
        ("14_CORR_PEN_35 (Riskfolio)", {"corr_mode": "CORR_PEN_35"}),
        ("15_CORR_PEN_50 (Riskfolio)", {"corr_mode": "CORR_PEN_50"}),
        ("16_IDM_CARVER (Signed Corr)", {"corr_mode": "IDM_CARVER"}),
        ("17_COV_HEAT_8 (Markowitz)", {"corr_mode": "COV_HEAT_8"}),
        ("18_COV_HEAT_10 (Markowitz)", {"corr_mode": "COV_HEAT_10"}),
        ("19_BETA_NORM (60D vs BTC)", {"corr_mode": "BETA_NORM"}),
        ("20_PRADO_META_20 (mlfinlab)", {"meta_mode": "PRADO_20"}),
        ("21_PRADO_META_30 (mlfinlab)", {"meta_mode": "PRADO_30"}),
        ("22_BREADTH_REGIME (>EMA50)", {"breadth_mode": "BREADTH_REGIME"}),
        ("23_BREADTH_CONTRA", {"breadth_mode": "BREADTH_CONTRA"}),
        ("24_GZ_SOFT_35 (CPPI)", {"gz_mode": "GZ_SOFT_35"}),
        ("25_GZ_RECOV_35 (CPPI+Recov)", {"gz_mode": "GZ_RECOV_35"}),
        ("26_SOFT_HEAT_FIT (NoSkip)", {"soft_heat_fit": True}),
        ("27_SLOT_CAP_2.0x (vs 1.5x)", {"slot_not_mult": 2.0}),
        ("28_KELLY_ASYM (L3/MR2.5/S3.5)", {"risk_l_tr": 3.0, "risk_l_mr": 2.5, "risk_s_tr": 3.5}),
    ]
    for lbl, cfg in c_tests:
        d6, t6, g6 = sim_crypto_v35(crypto_prep, btc_reg, btc_vol10, c_breadth, 10000.0, 2021, 2026, cfg)
        di, ti, _ = sim_crypto_v35(crypto_prep, btc_reg, btc_vol10, c_breadth, 10000.0, 2021, 2023, cfg)
        do, to, _ = sim_crypto_v35(crypto_prep, btc_reg, btc_vol10, c_breadth, 10000.0, 2024, 2026, cfg)
        dl, tl, gl = sim_crypto_v35(crypto_prep, btc_reg, btc_vol10, c_breadth, CAP_CRYPTO, 2021, 2026, cfg)
        m6, mis, moo, ml = ssa.extra_metrics(10000.0, d6, t6, 365.0), ssa.extra_metrics(10000.0, di, ti, 365.0), ssa.extra_metrics(10000.0, do, to, 365.0), ssa.extra_metrics(CAP_CRYPTO, dl, tl, 365.0)
        print(_fmt_row(lbl, m6, mis, moo, ml, f" | Liq={g6['liqs']+gl['liqs']} W1={g6['worst_tr_pct']:.1f}%"))
        out["crypto"].append({"label": lbl, "cfg": cfg, "s10k": m6, "is": mis, "oos": moo, "live": ml, "liqs": g6["liqs"] + gl["liqs"], "w1": g6["worst_tr_pct"]})

    # ==================== B. GOLD SINGLE-FACTOR ABLATION ====================
    print("\n" + "=" * 145)
    print("PHASE A2 · GOLD 4h+1D (PAXG 6Y) — INSTITUTIONAL SIZING ABLATION (Base = V3.4 Current; Smooth $10k Full/IS/OOS + LIVE $1,250)")
    print("=" * 145)
    g_tests = [
        ("00_V34_BASE", {}),
        ("01_CLEAN_R30_H040", {"risk_tr_l": 3.0, "risk_mr_l": 3.0, "risk_mr_s": 3.0, "hawk_scale": 0.40}),
        ("02_CARVER_BLEND_70_30", {"vol_mode": "CARVER_BLEND_70_30"}),
        ("03_CARVER_FLOOR_P20", {"vol_mode": "CARVER_FLOOR_P20"}),
        ("04_CARVER_FLOOR_P35", {"vol_mode": "CARVER_FLOOR_P35"}),
        ("05_CARVER_MAX_BLEND", {"vol_mode": "CARVER_MAX_BLEND"}),
        ("06_CARVER_MAX_ATR50", {"vol_mode": "CARVER_MAX_ATR50"}),
        ("07_YZ_FLOOR (Gap-Aware)", {"vol_mode": "YZ_FLOOR"}),
        ("08_YZ_BLEND (50/50 ATR+YZ)", {"vol_mode": "YZ_BLEND"}),
        ("09_THARP_CORE", {"eq_base_mode": "THARP_CORE"}),
        ("10_THARP_HOUSE_10", {"eq_base_mode": "THARP_HOUSE_10"}),
        ("11_THARP_HYBRID_10", {"eq_base_mode": "THARP_HYBRID_10"}),
        ("12_THARP_MTM", {"eq_base_mode": "THARP_MTM"}),
        ("13_PRADO_META_20 (mlfinlab)", {"meta_mode": "PRADO_20"}),
        ("14_PRADO_META_30 (mlfinlab)", {"meta_mode": "PRADO_30"}),
        ("15_GZ_TIGHT_25 (CPPI)", {"gz_mode": "GZ_TIGHT_25"}),
        ("16_GZ_RECOV_25 (CPPI+Recov)", {"gz_mode": "GZ_RECOV_25"}),
        ("17_KELLY_TR30_MR20", {"risk_tr_l": 3.0, "risk_mr_l": 2.0, "risk_mr_s": 2.0}),
        ("18_HAWK_040_ONLY", {"hawk_scale": 0.40}),
    ]
    for lbl, cfg in g_tests:
        d6, t6, g6 = sim_gold_v35(paxg, 10000.0, 2021, 2026, False, cfg)
        di, ti, _ = sim_gold_v35(paxg, 10000.0, 2021, 2023, False, cfg)
        do, to, _ = sim_gold_v35(paxg, 10000.0, 2024, 2026, False, cfg)
        dl, tl, _ = sim_gold_v35(paxg, CAP_GOLD, 2021, 2026, True, cfg)
        m6, mis, moo, ml = ssa.extra_metrics(10000.0, d6, t6, 365.0), ssa.extra_metrics(10000.0, di, ti, 365.0), ssa.extra_metrics(10000.0, do, to, 365.0), ssa.extra_metrics(CAP_GOLD, dl, tl, 365.0)
        print(_fmt_row(lbl, m6, mis, moo, ml, f" | W1={g6['worst_tr_pct']:.1f}%"))
        out["gold"].append({"label": lbl, "cfg": cfg, "s10k": m6, "is": mis, "oos": moo, "live": ml, "w1": g6["worst_tr_pct"]})

    # ==================== C. US STOCKS SINGLE-FACTOR ABLATION ====================
    print("\n" + "=" * 145)
    print("PHASE A3 · US STOCKS 1D (EXNESS-104) — INSTITUTIONAL SIZING ABLATION (Base = V3.4 Current; Smooth $10k Full/IS/OOS + LIVE $771)")
    print("=" * 145)
    u_tests = [
        ("00_V34_BASE (R3 x2)", {}),
        ("01_CLEAN_R35_X3", {"long_risk": 3.5, "max_lev": 3.0}),
        ("02_CARVER_BLEND_70_30", {"vol_mode": "CARVER_BLEND_70_30"}),
        ("03_CARVER_FLOOR_P20", {"vol_mode": "CARVER_FLOOR_P20"}),
        ("04_CARVER_FLOOR_P35", {"vol_mode": "CARVER_FLOOR_P35"}),
        ("05_CARVER_MAX_BLEND", {"vol_mode": "CARVER_MAX_BLEND"}),
        ("06_YZ_FLOOR (Overnight Gap!)", {"vol_mode": "YZ_FLOOR"}),
        ("07_YZ_BLEND (50/50 ATR+YZ)", {"vol_mode": "YZ_BLEND"}),
        ("08_YZ_PURE (Pure YangZhang)", {"vol_mode": "YZ_PURE"}),
        ("09_THARP_CORE (Eq-OpenRisk)", {"eq_base_mode": "THARP_CORE"}),
        ("10_THARP_MTM", {"eq_base_mode": "THARP_MTM"}),
        ("11_CORR_PEN_35 (Riskfolio)", {"corr_mode": "CORR_PEN_35"}),
        ("12_CORR_PEN_50 (Riskfolio)", {"corr_mode": "CORR_PEN_50"}),
        ("13_IDM_CARVER (Rel Corr)", {"corr_mode": "IDM_CARVER"}),
        ("14_BETA_NORM (60D vs SPY)", {"corr_mode": "BETA_NORM"}),
        ("15_PRADO_META_20 (mlfinlab)", {"meta_mode": "PRADO_20"}),
        ("16_PRADO_META_30 (mlfinlab)", {"meta_mode": "PRADO_30"}),
        ("17_BREADTH_HIGH (>65% bull)", {"breadth_mode": "BREADTH_HIGH"}),
        ("18_BREADTH_DIP (30-55% dip)", {"breadth_mode": "BREADTH_DIP"}),
        ("19_GZ_TIGHT_25 (CPPI)", {"gz_mode": "GZ_TIGHT_25"}),
        ("20_GZ_RECOV_25 (CPPI+Recov)", {"gz_mode": "GZ_RECOV_25"}),
        ("21_SLOT_CAP_2.0x (at x2)", {"slot_not_mult": 2.0}),
        ("22_SLOT_CAP_2.5x (at x2)", {"slot_not_mult": 2.5}),
        ("23_R35_X3 + YZ_FLOOR", {"long_risk": 3.5, "max_lev": 3.0, "vol_mode": "YZ_FLOOR"}),
        ("24_R35_X3 + BETA_NORM", {"long_risk": 3.5, "max_lev": 3.0, "corr_mode": "BETA_NORM"}),
        ("25_R35_X3 + PRADO_20", {"long_risk": 3.5, "max_lev": 3.0, "meta_mode": "PRADO_20"}),
    ]
    for lbl, cfg in u_tests:
        d6, t6, g6 = sim_us_v35(us_prep, spy_reg, u_breadth, 10000.0, 2021, 2026, False, cfg)
        di, ti, _ = sim_us_v35(us_prep, spy_reg, u_breadth, 10000.0, 2021, 2023, False, cfg)
        do, to, _ = sim_us_v35(us_prep, spy_reg, u_breadth, 10000.0, 2024, 2026, False, cfg)
        dl, tl, _ = sim_us_v35(us_prep, spy_reg, u_breadth, CAP_US, 2021, 2026, True, cfg)
        m6, mis, moo, ml = ssa.extra_metrics(10000.0, d6, t6, 252.0), ssa.extra_metrics(10000.0, di, ti, 252.0), ssa.extra_metrics(10000.0, do, to, 252.0), ssa.extra_metrics(CAP_US, dl, tl, 252.0)
        print(_fmt_row(lbl, m6, mis, moo, ml, f" | W1={g6['worst_tr_pct']:.1f}%"))
        out["us"].append({"label": lbl, "cfg": cfg, "s10k": m6, "is": mis, "oos": moo, "live": ml, "w1": g6["worst_tr_pct"]})

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with open(OUT_DIR / "v35_phase_a_ablation.json", "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)
    print(f"\n[DONE] Saved {OUT_DIR / 'v35_phase_a_ablation.json'}")


if __name__ == "__main__":
    main()
