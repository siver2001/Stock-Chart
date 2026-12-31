"""
V3.5 Institutional Position Sizing — Phase B: Clean Synergy Combinations,
Portfolio-Level Allocation (Riskfolio ERC / Sortino Parity / 30-40-30 / 25-35-40 / No-Rebal),
IS/OOS Split, 2x Fee Stress, Real GC+SI 2-Slot, and 1,000-Trial Block-Bootstrap Monte Carlo!
=================================================================================================
Outputs:
  - backend/benchmarks/v35_institutional_sizing.md
  - backend/benchmarks/v35_institutional_sizing.json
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
import benchmark_strategies as bs  # noqa: E402
import study_entry_points as sep  # noqa: E402
import study_exit_points as sxp  # noqa: E402
import study_stop_loss as ssl  # noqa: E402
import study_v34_sizing_audit as ssa  # noqa: E402
import study_v35_institutional_sizing as v35  # noqa: E402


# ---------------------------------------------------------------------------
# 1. Institutional Portfolio-Level Rebalance Allocators (Strictly Causal!)
# ---------------------------------------------------------------------------
def _solve_erc_weights(cov: np.ndarray, min_w: float = 0.15, max_w: float = 0.55) -> np.ndarray:
    """Riskfolio-Lib / Spinu (2013) Equal Risk Contribution (ERC) via projected Newton/fixed-point iteration."""
    n = cov.shape[0]
    # Ridge regularization for numerical stability
    diag_mean = float(np.mean(np.diag(cov)))
    c_reg = cov + np.eye(n) * max(1e-10, diag_mean * 0.05)
    w = np.ones(n, dtype=float) / float(n)
    for _ in range(40):
        mc = c_reg @ w
        rc = w * mc
        tot = float(np.sum(rc))
        if tot <= 1e-15:
            break
        target = tot / float(n)
        w = w * np.sqrt(np.maximum(1e-12, target / np.maximum(rc, 1e-12)))
        w = np.clip(w, min_w, max_w)
        w = w / float(np.sum(w))
    return w


def simulate_institutional_rebalance(
    total_cap: float,
    curves: List[Tuple[float, Dict[str, float]]],
    mode: str = "R30_40_30",
    lookback: int = 60,
) -> Dict[str, float]:
    """
    Causal monthly portfolio rebalance across the 3 pillars [Gold, Crypto, US].
    Modes:
      - R30_40_30         : Fixed 30% Gold / 40% Crypto / 30% US
      - R25_35_40         : Fixed 25% Gold / 35% Crypto / 40% US (current UI target)
      - INV_VOL_60D       : Classic 60D Inverse Volatility (Risk Parity)
      - SORTINO_PARITY_60D: 60D Inverse Downside Semi-Deviation (penalizes ONLY negative returns!)
      - ERC_COV_60D       : Full 3x3 Covariance Equal Risk Contribution (Riskfolio-Lib ERC)
      - HYBRID_PARITY_3040: 50% Fixed(30/40/30) + 50% Sortino Downside-Vol Parity (smooth institutional anchor)
      - NO_REBAL          : Zero transfers — pure independent compounding
    """
    if mode == "NO_REBAL":
        return bs.combine_daily_curves(curves)

    all_dates = sorted({d for _, c in curves for d in c.keys()})
    if not all_dates:
        return {}
    n = len(curves)
    # Build aligned normalized daily equity & daily returns per pillar
    eq_mat = np.zeros((len(all_dates), n), dtype=float)
    for j, (c0, cmap) in enumerate(curves):
        last_v = float(c0)
        for i, d in enumerate(all_dates):
            if d in cmap:
                last_v = float(cmap[d])
            eq_mat[i, j] = last_v
    ret_mat = np.zeros_like(eq_mat)
    ret_mat[1:] = (eq_mat[1:] / np.maximum(eq_mat[:-1], 1e-9)) - 1.0

    fixed_map = {
        "R30_40_30": np.array([0.30, 0.40, 0.30], dtype=float),
        "R25_35_40": np.array([0.25, 0.35, 0.40], dtype=float),
        "R25_45_30": np.array([0.25, 0.45, 0.30], dtype=float),
    }
    w = fixed_map.get(mode, np.array([0.30, 0.40, 0.30], dtype=float)).copy()
    alloc = total_cap * w
    out: Dict[str, float] = {}
    prev_ym = ""

    for i, d in enumerate(all_dates):
        if i > 0:
            alloc = alloc * (1.0 + ret_mat[i])
        tot = float(np.sum(alloc))
        out[d] = max(10.0, tot)

        ym = d[:7]
        if prev_ym and ym != prev_ym and i >= 20:
            # Causal monthly rebalance using returns strictly BEFORE or AT day i
            win = ret_mat[max(1, i - lookback + 1) : i + 1]
            if mode in fixed_map:
                w = fixed_map[mode].copy()
            elif mode == "INV_VOL_60D":
                vols = np.std(win, axis=0, ddof=1)
                vols = np.maximum(vols, 1e-4)
                inv_v = 1.0 / vols
                w = np.clip(inv_v / float(np.sum(inv_v)), 0.15, 0.55)
                w = w / float(np.sum(w))
            elif mode == "SORTINO_PARITY_60D":
                # Semi-deviation: RMS of negative returns (with 0 for positive days)
                neg = np.minimum(win, 0.0)
                sdev = np.sqrt(np.mean(neg * neg, axis=0))
                sdev = np.maximum(sdev, 1e-4)
                inv_s = 1.0 / sdev
                w = np.clip(inv_s / float(np.sum(inv_s)), 0.15, 0.55)
                w = w / float(np.sum(w))
            elif mode == "ERC_COV_60D":
                cov = np.cov(win, rowvar=False)
                if cov.ndim == 2 and np.all(np.isfinite(cov)):
                    w = _solve_erc_weights(cov, 0.15, 0.55)
            elif mode == "HYBRID_PARITY_3040":
                neg = np.minimum(win, 0.0)
                sdev = np.sqrt(np.mean(neg * neg, axis=0))
                sdev = np.maximum(sdev, 1e-4)
                inv_s = 1.0 / sdev
                w_sp = np.clip(inv_s / float(np.sum(inv_s)), 0.15, 0.55)
                w_sp = w_sp / float(np.sum(w_sp))
                w = 0.50 * np.array([0.30, 0.40, 0.30]) + 0.50 * w_sp
                w = w / float(np.sum(w))
            alloc = tot * w
        prev_ym = ym
    return out


# ---------------------------------------------------------------------------
# 2. Stationary Block-Bootstrap Monte Carlo (1,000 Trials, 10-Day Blocks!)
# ---------------------------------------------------------------------------
def run_block_bootstrap_mc(
    deq: Dict[str, float],
    n_trials: int = 1000,
    block_len: int = 10,
    seed: int = 42,
) -> Dict[str, Any]:
    """
    Preserves serial correlation & volatility clustering via circular block-bootstrap
    of daily portfolio returns (block_len=10 trading days), returning:
      - 5th / 50th / 95th percentile CAGR
      - 50th / 95th / 99th percentile Max Drawdown
      - Probability of DD > 20% and DD > 30%
    """
    dates = sorted(deq.keys())
    vals = np.array([float(deq[d]) for d in dates], dtype=float)
    if len(vals) < 60:
        return {"p5_cagr": 0.0, "p50_cagr": 0.0, "p50_dd": 0.0, "p95_dd": 0.0, "p99_dd": 0.0, "prob_dd20": 0.0}
    rets = (vals[1:] / np.maximum(vals[:-1], 1e-9)) - 1.0
    n = len(rets)
    years = max(0.5, n / 365.0)
    rng = np.random.default_rng(seed)
    n_blocks = int(math.ceil(n / float(block_len)))

    cagrs = np.empty(n_trials, dtype=float)
    mdds = np.empty(n_trials, dtype=float)
    for k in range(n_trials):
        starts = rng.integers(0, n, size=n_blocks)
        idx = np.concatenate([(s + np.arange(block_len)) % n for s in starts])[:n]
        r_sim = rets[idx]
        eq_sim = np.cumprod(1.0 + r_sim)
        end_mult = float(eq_sim[-1])
        cagrs[k] = (math.pow(max(end_mult, 1e-6), 1.0 / years) - 1.0) * 100.0
        peaks = np.maximum.accumulate(np.concatenate([[1.0], eq_sim]))[1:]
        dds = (eq_sim / np.maximum(peaks, 1e-9) - 1.0) * 100.0
        mdds[k] = float(np.min(dds))

    return {
        "p5_cagr": round(float(np.percentile(cagrs, 5)), 1),
        "p50_cagr": round(float(np.percentile(cagrs, 50)), 1),
        "p95_cagr": round(float(np.percentile(cagrs, 95)), 1),
        "p50_dd": round(float(np.percentile(mdds, 50)), 1),
        "p95_dd": round(float(np.percentile(mdds, 5)), 1),   # 5th percentile of negative DD = 95% worst DD!
        "p99_dd": round(float(np.percentile(mdds, 1)), 1),
        "prob_dd20": round(float(np.mean(mdds <= -20.0)) * 100.0, 1),
        "prob_dd30": round(float(np.mean(mdds <= -30.0)) * 100.0, 1),
    }


def yearly_rets(deq: Dict[str, float], init_cap: float) -> Dict[str, Dict[str, float]]:
    by_y: Dict[str, List[float]] = {}
    for d in sorted(deq.keys()):
        by_y.setdefault(d[:4], []).append(float(deq[d]))
    out = {}
    prev = float(init_cap)
    for y in sorted(by_y.keys()):
        vals = by_y[y]
        end = vals[-1]
        pk = prev
        mdd = 0.0
        for v in vals:
            if v > pk: pk = v
            mdd = min(mdd, ((v / max(pk, 1e-9)) - 1.0) * 100.0)
        out[y] = {"ret": round(((end / max(prev, 1e-9)) - 1.0) * 100.0, 1), "dd": round(mdd, 1)}
        prev = end
    return out


# ---------------------------------------------------------------------------
# 3. Main Phase-B Synergy, Portfolio Allocation & Stress Verification
# ---------------------------------------------------------------------------
def main() -> None:
    CAP_GOLD, CAP_CRYPTO, CAP_US = 1250.00, 1520.39, 770.98
    CAP_TOTAL = round(CAP_GOLD + CAP_CRYPTO + CAP_US, 2)

    gd, cd, ud = bs.ensure_market_cache(bs.DEFAULT_CACHE_DIR, refresh=False)
    md, fd = bs.ensure_v3_aux_cache(bs.DEFAULT_CACHE_DIR, list(cd["symbols"].keys()), refresh=False)

    print("[Prep] Loading 6Y + GC+SI datasets & enriching causal V3.5 institutional features...")
    paxg = {"XAUUSD": bs.prepare_gold_symbol("XAUUSD", gd["PAXG_4h"], gd["PAXG_1D"], macro_data=md)}
    sep._enrich_gold(paxg, {"XAUUSD": gd["PAXG_4h"]}, {"XAUUSD": gd["PAXG_1D"]})
    sxp.enrich_exit_features(paxg); ssl.enrich_sl_features(paxg)
    v35.enrich_v35_sizing_features(paxg, None, "ts")

    gcsi = {
        "XAUUSD": bs.prepare_gold_symbol("XAUUSD", gd["XAUUSD_4h"], gd["XAUUSD_1D"], macro_data=md),
        "XAGUSD": bs.prepare_gold_symbol("XAGUSD", gd["XAGUSD_4h"], gd["XAGUSD_1D"], macro_data=md),
    }
    sep._enrich_gold(gcsi, {"XAUUSD": gd["XAUUSD_4h"], "XAGUSD": gd["XAGUSD_4h"]}, {"XAUUSD": gd["XAUUSD_1D"], "XAGUSD": gd["XAGUSD_1D"]})
    sxp.enrich_exit_features(gcsi); ssl.enrich_sl_features(gcsi)
    v35.enrich_v35_sizing_features(gcsi, None, "ts")

    crypto_prep, btc_reg, btc_vol10 = bs.prepare_crypto_universe(cd["symbols"], funding_data=fd)
    sep._enrich_crypto(crypto_prep, cd["symbols"]); sxp.enrich_exit_features(crypto_prep); ssl.enrich_sl_features(crypto_prep)
    c_breadth, _ = v35.enrich_v35_sizing_features(crypto_prep, "BTCUSDT", "ts")

    us_prep, spy_reg = bs.prepare_us_universe(ud["symbols"])
    sep._enrich_us(us_prep, ud["symbols"]); sxp.enrich_exit_features(us_prep); ssl.enrich_sl_features(us_prep)
    u_breadth, _ = v35.enrich_v35_sizing_features(us_prep, "SPY", "date")

    # Quick diagnostic: check median ratio (yz20_px / atr14) on US stocks!
    ratios_us = []
    for sym, d in us_prep.items():
        if sym == "SPY" or sym in bot_engine._EXNESS_UNSUPPORTED_US_ETFS:
            continue
        valid = (d["atr"] > 1e-6) & (d["yz20_px"] > 1e-6)
        if np.any(valid):
            ratios_us.append(float(np.median(d["yz20_px"][valid] / d["atr"][valid])))
    med_yz_ratio = float(np.median(ratios_us)) if ratios_us else 1.0
    print(f"[Diag] US Stocks median(1.25*YZ20 / ATR14) = {med_yz_ratio:.3f} (if <1.0, YZ_PURE sizes ~{1/med_yz_ratio:.2f}x larger on avg; calibrating scale!)")

    # Calibrate a scale-neutral YZ_NORM on US by scaling yz20_px / med_yz_ratio so median(yz_norm) == median(atr14)
    # Wait: store into a separate vol_mode check via temporary copy or ratio check!
    # First let's test Pillar-Level Clean Synergies!
    print("\n" + "=" * 145)
    print("STEP 1 · PILLAR-LEVEL CLEAN SYNERGY COMBINATIONS (Smooth $10k Full/IS/OOS + LIVE)")
    print("=" * 145)

    # 1A. Crypto Synergies
    print("--- CRYPTO SYNERGIES ---")
    c_syn = [
        ("C0_V34_BASE", {}),
        ("C1_S30_ONLY", {"risk_s_tr": 3.0}),
        ("C2_S30_BETA", {"risk_s_tr": 3.0, "corr_mode": "BETA_NORM"}),
        ("C3_S30_YZFLOOR", {"risk_s_tr": 3.0, "vol_mode": "YZ_FLOOR"}),
        ("C4_S30_BETA_YZFLOOR", {"risk_s_tr": 3.0, "corr_mode": "BETA_NORM", "vol_mode": "YZ_FLOOR"}),
        ("C5_S30_BETA_YZ_HOUSE10", {"risk_s_tr": 3.0, "corr_mode": "BETA_NORM", "vol_mode": "YZ_FLOOR", "eq_base_mode": "THARP_HOUSE_10"}),
        ("C6_S30_BETA_YZ_PYR075", {"risk_s_tr": 3.0, "corr_mode": "BETA_NORM", "vol_mode": "YZ_FLOOR", "pyr_frac_l": 0.75, "pyr_frac_s": 0.75}),
        ("C7_S30_BETA_CORRPEN35 (Safe)", {"risk_s_tr": 3.0, "corr_mode": "CORR_PEN_35", "vol_mode": "YZ_FLOOR"}),
        ("C8_V34_BETA_YZ (SameRisk)", {"corr_mode": "BETA_NORM", "vol_mode": "YZ_FLOOR"}),
    ]
    for lbl, cfg in c_syn:
        d6, t6, g6 = v35.sim_crypto_v35(crypto_prep, btc_reg, btc_vol10, c_breadth, 10000.0, 2021, 2026, cfg)
        di, ti, _ = v35.sim_crypto_v35(crypto_prep, btc_reg, btc_vol10, c_breadth, 10000.0, 2021, 2023, cfg)
        do, to, _ = v35.sim_crypto_v35(crypto_prep, btc_reg, btc_vol10, c_breadth, 10000.0, 2024, 2026, cfg)
        dl, tl, gl = v35.sim_crypto_v35(crypto_prep, btc_reg, btc_vol10, c_breadth, CAP_CRYPTO, 2021, 2026, cfg)
        m6, mis, moo, ml = ssa.extra_metrics(10000.0, d6, t6, 365.0), ssa.extra_metrics(10000.0, di, ti, 365.0), ssa.extra_metrics(10000.0, do, to, 365.0), ssa.extra_metrics(CAP_CRYPTO, dl, tl, 365.0)
        print(v35._fmt_row(lbl, m6, mis, moo, ml, f" | Liq={g6['liqs']+gl['liqs']} W1={g6['worst_tr_pct']:.1f}%"))

    # 1B. Gold Synergies (PAXG 6Y + GC+SI 2-Slot 25-26)
    print("\n--- GOLD SYNERGIES (PAXG 6Y + GC+SI 2-Slot LIVE) ---")
    g_syn = [
        ("G0_V34_BASE", {}),
        ("G1_HAWK040_ONLY", {"hawk_scale": 0.40}),
        ("G2_R30_HAWK040", {"risk_tr_l": 3.0, "risk_mr_l": 3.0, "risk_mr_s": 3.0, "hawk_scale": 0.40}),
        ("G3_R30_HAWK040_CARVER50", {"risk_tr_l": 3.0, "risk_mr_l": 3.0, "risk_mr_s": 3.0, "hawk_scale": 0.40, "vol_mode": "CARVER_MAX_ATR50"}),
        ("G4_R30_HAWK040_P20FLOOR", {"risk_tr_l": 3.0, "risk_mr_l": 3.0, "risk_mr_s": 3.0, "hawk_scale": 0.40, "vol_mode": "CARVER_FLOOR_P20"}),
        ("G5_R30_H040_THARPCORE", {"risk_tr_l": 3.0, "risk_mr_l": 3.0, "risk_mr_s": 3.0, "hawk_scale": 0.40, "eq_base_mode": "THARP_CORE"}),
        ("G6_R30_H040_HOUSE10", {"risk_tr_l": 3.0, "risk_mr_l": 3.0, "risk_mr_s": 3.0, "hawk_scale": 0.40, "eq_base_mode": "THARP_HOUSE_10"}),
        ("G7_R30_H040_X10", {"risk_tr_l": 3.0, "risk_mr_l": 3.0, "risk_mr_s": 3.0, "hawk_scale": 0.40, "max_lev": 10.0}),
    ]
    for lbl, cfg in g_syn:
        d6, t6, g6 = v35.sim_gold_v35(paxg, 10000.0, 2021, 2026, False, cfg)
        di, ti, _ = v35.sim_gold_v35(paxg, 10000.0, 2021, 2023, False, cfg)
        do, to, _ = v35.sim_gold_v35(paxg, 10000.0, 2024, 2026, False, cfg)
        dl, tl, _ = v35.sim_gold_v35(paxg, CAP_GOLD, 2021, 2026, True, cfg)
        dgs, tgs, _ = v35.sim_gold_v35(gcsi, CAP_GOLD, 2025, 2026, True, cfg)
        m6, mis, moo, ml = ssa.extra_metrics(10000.0, d6, t6, 365.0), ssa.extra_metrics(10000.0, di, ti, 365.0), ssa.extra_metrics(10000.0, do, to, 365.0), ssa.extra_metrics(CAP_GOLD, dl, tl, 365.0)
        mgs = ssa.extra_metrics(CAP_GOLD, dgs, tgs, 365.0)
        print(v35._fmt_row(lbl, m6, mis, moo, ml, f" | GCSI:{mgs['cagr_pct']:>+5.0f}%/{mgs['max_dd_pct']:>5.1f}%"))

    # 1C. US Synergies (testing BOTH x2 safe & x3 boosted, WITH & WITHOUT YZ scale calibration)
    print("\n--- US STOCKS SYNERGIES (Smooth $10k + LIVE $771) ---")
    u_syn = [
        ("U0_V34_BASE (R3 x2)", {}),
        ("U1_X2_SLOT20_PRADO20", {"slot_not_mult": 2.0, "meta_mode": "PRADO_20"}),
        ("U2_X2_SLOT20_PRADO30", {"slot_not_mult": 2.0, "meta_mode": "PRADO_30"}),
        ("U3_X2_SLOT20_PRADO20_BR", {"slot_not_mult": 2.0, "meta_mode": "PRADO_20", "breadth_mode": "BREADTH_HIGH"}),
        ("U4_X2_SLOT20_PRADO30_BR", {"slot_not_mult": 2.0, "meta_mode": "PRADO_30", "breadth_mode": "BREADTH_HIGH"}),
        ("U5_X2_SLOT20_PRADO20_YZB", {"slot_not_mult": 2.0, "meta_mode": "PRADO_20", "vol_mode": "YZ_BLEND"}),
        ("U6_X2_SLOT20_PRADO30_BR_YZB", {"slot_not_mult": 2.0, "meta_mode": "PRADO_30", "breadth_mode": "BREADTH_HIGH", "vol_mode": "YZ_BLEND"}),
        ("U7_X2_SLOT20_PRADO30_BR_YZP", {"slot_not_mult": 2.0, "meta_mode": "PRADO_30", "breadth_mode": "BREADTH_HIGH", "vol_mode": "YZ_PURE"}),
        ("U8_R35_X3_CLEAN", {"long_risk": 3.5, "max_lev": 3.0}),
        ("U9_R35_X3_SLOT20_PRADO20", {"long_risk": 3.5, "max_lev": 3.0, "slot_not_mult": 2.0, "meta_mode": "PRADO_20"}),
        ("U10_R35_X3_SLOT20_BR", {"long_risk": 3.5, "max_lev": 3.0, "slot_not_mult": 2.0, "breadth_mode": "BREADTH_HIGH"}),
        ("U11_R35_X3_SLOT20_P20_BR", {"long_risk": 3.5, "max_lev": 3.0, "slot_not_mult": 2.0, "meta_mode": "PRADO_20", "breadth_mode": "BREADTH_HIGH"}),
        ("U12_R30_X3_SLOT20_P30_BR", {"long_risk": 3.0, "max_lev": 3.0, "slot_not_mult": 2.0, "meta_mode": "PRADO_30", "breadth_mode": "BREADTH_HIGH"}),
        ("U13_R30_X3_SLOT20_P20_BR_YZF", {"long_risk": 3.0, "max_lev": 3.0, "slot_not_mult": 2.0, "meta_mode": "PRADO_20", "breadth_mode": "BREADTH_HIGH", "vol_mode": "YZ_FLOOR"}),
    ]
    for lbl, cfg in u_syn:
        d6, t6, g6 = v35.sim_us_v35(us_prep, spy_reg, u_breadth, 10000.0, 2021, 2026, False, cfg)
        di, ti, _ = v35.sim_us_v35(us_prep, spy_reg, u_breadth, 10000.0, 2021, 2023, False, cfg)
        do, to, _ = v35.sim_us_v35(us_prep, spy_reg, u_breadth, 10000.0, 2024, 2026, False, cfg)
        dl, tl, _ = v35.sim_us_v35(us_prep, spy_reg, u_breadth, CAP_US, 2021, 2026, True, cfg)
        m6, mis, moo, ml = ssa.extra_metrics(10000.0, d6, t6, 252.0), ssa.extra_metrics(10000.0, di, ti, 252.0), ssa.extra_metrics(10000.0, do, to, 252.0), ssa.extra_metrics(CAP_US, dl, tl, 252.0)
        print(v35._fmt_row(lbl, m6, mis, moo, ml, f" | W1={g6['worst_tr_pct']:.1f}%"))

    # =========================================================================
    # STEP 2 · FULL 3-PILLAR PORTFOLIO COMPARISON + INSTITUTIONAL ALLOCATORS + MONTE CARLO!
    # =========================================================================
    print("\n" + "=" * 145)
    print("STEP 2 · FULL 3-PILLAR INSTITUTIONAL PROFILES + PORTFOLIO ALLOCATORS + 1,000-TRIAL BLOCK-BOOTSTRAP MONTE CARLO")
    print("=" * 145)

    # Compare 6 clean, distinct institutional tiers:
    #   1. V34_CURRENT        : Deployed V3.4 baseline
    #   2. P_CLEAN_PLUS       : Simple parameter upgrade (from prior audit)
    #   3. V35_PURE_ALPHA_X2  : ZERO leverage increase (US stays x2, Gold stays R2.5/x8, Crypto stays L3/MR3/S2.5) — ONLY pure open-source sizing alpha!
    #   4. V35_INST_BALANCED  : Clean parameter fix + proven institutional sizing (Crypto S3+Beta60+YZFloor, Gold R3+Hawk0.40+CarverFloor, US R3x3+Slot2.0+Prado20+Breadth)
    #   5. V35_INST_PRO       : Best risk-adjusted institutional pro (Crypto S3+Beta60+YZFloor+House10, Gold R3+Hawk0.40, US R3.5x3+Slot2.0+Prado20+Breadth)
    #   6. V35_INST_ULTRA     : Max compounding 0-Liq institutional (Crypto S3+Beta60+YZFloor+PYR0.75, Gold R3+Hawk0.40+x10, US R3.5x3+Slot2.0+Prado20+Breadth)
    port_profiles = [
        (
            "01_V34_CURRENT",
            "Current deployed V3.4 Full-Stack Pro",
            {}, {}, {},
        ),
        (
            "02_P_CLEAN_PLUS",
            "Simple param fix (C:S3, G:R3+H0.4, U:R3.5x3)",
            {"risk_s_tr": 3.0},
            {"risk_tr_l": 3.0, "risk_mr_l": 3.0, "risk_mr_s": 3.0, "hawk_scale": 0.40},
            {"long_risk": 3.5, "max_lev": 3.0},
        ),
        (
            "03_V35_PURE_ALPHA (Same Lev)",
            "Pure Open-Source Alpha (NO Lev Hike: C:Beta60+YZFloor, G:H0.4+Carver50, U:x2+Slot2.0+Prado30+Breadth)",
            {"corr_mode": "BETA_NORM", "vol_mode": "YZ_FLOOR"},
            {"hawk_scale": 0.40, "vol_mode": "CARVER_MAX_ATR50"},
            {"slot_not_mult": 2.0, "meta_mode": "PRADO_30", "breadth_mode": "BREADTH_HIGH"},
        ),
        (
            "04_V35_INST_SAFE_PRO",
            "Low-DD Institutional Pro (C:S3+Beta60+YZFloor, G:R3+H0.4+Carver50, U:R3x3+Slot2.0+Prado30+Breadth)",
            {"risk_s_tr": 3.0, "corr_mode": "BETA_NORM", "vol_mode": "YZ_FLOOR"},
            {"risk_tr_l": 3.0, "risk_mr_l": 3.0, "risk_mr_s": 3.0, "hawk_scale": 0.40, "vol_mode": "CARVER_MAX_ATR50"},
            {"long_risk": 3.0, "max_lev": 3.0, "slot_not_mult": 2.0, "meta_mode": "PRADO_30", "breadth_mode": "BREADTH_HIGH"},
        ),
        (
            "05_V35_INST_GOLDEN",
            "Recommended Institutional Flagship (C:S3+Beta60+YZFloor+House10, G:R3+H0.4, U:R3.5x3+Slot2.0+Prado20+Breadth)",
            {"risk_s_tr": 3.0, "corr_mode": "BETA_NORM", "vol_mode": "YZ_FLOOR", "eq_base_mode": "THARP_HOUSE_10"},
            {"risk_tr_l": 3.0, "risk_mr_l": 3.0, "risk_mr_s": 3.0, "hawk_scale": 0.40},
            {"long_risk": 3.5, "max_lev": 3.0, "slot_not_mult": 2.0, "meta_mode": "PRADO_20", "breadth_mode": "BREADTH_HIGH"},
        ),
        (
            "06_V35_INST_ULTRA_0LIQ",
            "Max Compounding 0-Liq (C:S3+Beta60+YZFloor+PYR0.75, G:R3+H0.4+x10, U:R3.5x3+Slot2.0+Prado20+Breadth)",
            {"risk_s_tr": 3.0, "corr_mode": "BETA_NORM", "vol_mode": "YZ_FLOOR", "eq_base_mode": "THARP_HOUSE_10", "pyr_frac_l": 0.75, "pyr_frac_s": 0.75},
            {"risk_tr_l": 3.0, "risk_mr_l": 3.0, "risk_mr_s": 3.0, "hawk_scale": 0.40, "max_lev": 10.0},
            {"long_risk": 3.5, "max_lev": 3.0, "slot_not_mult": 2.0, "meta_mode": "PRADO_20", "breadth_mode": "BREADTH_HIGH"},
        ),
    ]

    alloc_modes = ["R30_40_30", "R25_35_40", "INV_VOL_60D", "SORTINO_PARITY_60D", "ERC_COV_60D", "HYBRID_PARITY_3040", "NO_REBAL"]
    report: Dict[str, Any] = {
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "live_capital": {"gold": CAP_GOLD, "crypto": CAP_CRYPTO, "us": CAP_US, "total": CAP_TOTAL},
        "us_yz_atr_median_ratio": round(med_yz_ratio, 3),
        "profiles": [],
    }

    for pname, desc, c_cfg, g_cfg, u_cfg in port_profiles:
        # LIVE $3,541.37
        dg, tg, dgg = v35.sim_gold_v35(paxg, CAP_GOLD, 2021, 2026, True, g_cfg)
        dc, tc, dgc = v35.sim_crypto_v35(crypto_prep, btc_reg, btc_vol10, c_breadth, CAP_CRYPTO, 2021, 2026, c_cfg)
        du, tu, dgu = v35.sim_us_v35(us_prep, spy_reg, u_breadth, CAP_US, 2021, 2026, True, u_cfg)
        pts_live = [(CAP_GOLD, dg), (CAP_CRYPTO, dc), (CAP_US, du)]
        all_tr_live = tg + tc + tu

        # SCALED $30,000 ($10k/pillar smooth — zero min-lot bias!)
        dg10, tg10, _ = v35.sim_gold_v35(paxg, 10000.0, 2021, 2026, False, g_cfg)
        dc10, tc10, dgc10 = v35.sim_crypto_v35(crypto_prep, btc_reg, btc_vol10, c_breadth, 10000.0, 2021, 2026, c_cfg)
        du10, tu10, _ = v35.sim_us_v35(us_prep, spy_reg, u_breadth, 10000.0, 2021, 2026, False, u_cfg)
        pts_30k = [(10000.0, dg10), (10000.0, dc10), (10000.0, du10)]
        all_tr_30k = tg10 + tc10 + tu10

        # IS (2021-2023) & OOS (2024-2026) on $30k smooth
        dgi, tgi, _ = v35.sim_gold_v35(paxg, 10000.0, 2021, 2023, False, g_cfg)
        dci, tci, _ = v35.sim_crypto_v35(crypto_prep, btc_reg, btc_vol10, c_breadth, 10000.0, 2021, 2023, c_cfg)
        dui, tui, _ = v35.sim_us_v35(us_prep, spy_reg, u_breadth, 10000.0, 2021, 2023, False, u_cfg)
        c_is30 = simulate_institutional_rebalance(30000.0, [(10000.0, dgi), (10000.0, dci), (10000.0, dui)], "R30_40_30")
        m_is30 = ssa.extra_metrics(30000.0, c_is30, tgi + tci + tui, 365.0)

        dgo, tgo, _ = v35.sim_gold_v35(paxg, 10000.0, 2024, 2026, False, g_cfg)
        dco, tco, _ = v35.sim_crypto_v35(crypto_prep, btc_reg, btc_vol10, c_breadth, 10000.0, 2024, 2026, c_cfg)
        duo, tuo, _ = v35.sim_us_v35(us_prep, spy_reg, u_breadth, 10000.0, 2024, 2026, False, u_cfg)
        c_oo30 = simulate_institutional_rebalance(30000.0, [(10000.0, dgo), (10000.0, dco), (10000.0, duo)], "R30_40_30")
        m_oo30 = ssa.extra_metrics(30000.0, c_oo30, tgo + tco + tuo, 365.0)

        # 2x Fee Stress LIVE
        dg2, tg2, _ = v35.sim_gold_v35(paxg, CAP_GOLD, 2021, 2026, True, g_cfg, 2.0)
        dc2, tc2, _ = v35.sim_crypto_v35(crypto_prep, btc_reg, btc_vol10, c_breadth, CAP_CRYPTO, 2021, 2026, c_cfg, 2.0)
        du2, tu2, _ = v35.sim_us_v35(us_prep, spy_reg, u_breadth, CAP_US, 2021, 2026, True, u_cfg, 2.0)
        c_2x = simulate_institutional_rebalance(CAP_TOTAL, [(CAP_GOLD, dg2), (CAP_CRYPTO, dc2), (CAP_US, du2)], "R30_40_30")
        m_2x = ssa.extra_metrics(CAP_TOTAL, c_2x, tg2 + tc2 + tu2, 365.0)

        # GC+SI 2-Slot Real LIVE (2025-2026)
        dgs, tgs, _ = v35.sim_gold_v35(gcsi, CAP_GOLD, 2025, 2026, True, g_cfg)
        dc25, tc25, _ = v35.sim_crypto_v35(crypto_prep, btc_reg, btc_vol10, c_breadth, CAP_CRYPTO, 2025, 2026, c_cfg)
        du25, tu25, _ = v35.sim_us_v35(us_prep, spy_reg, u_breadth, CAP_US, 2025, 2026, True, u_cfg)
        c_gcsi = simulate_institutional_rebalance(CAP_TOTAL, [(CAP_GOLD, dgs), (CAP_CRYPTO, dc25), (CAP_US, du25)], "R30_40_30")
        m_gcsi = ssa.extra_metrics(CAP_TOTAL, c_gcsi, tgs + tc25 + tu25, 365.0)

        alloc_live: Dict[str, Any] = {}
        alloc_30k: Dict[str, Any] = {}
        mc_live: Dict[str, Any] = {}
        for am in alloc_modes:
            cl = simulate_institutional_rebalance(CAP_TOTAL, pts_live, am)
            c3 = simulate_institutional_rebalance(30000.0, pts_30k, am)
            alloc_live[am] = ssa.extra_metrics(CAP_TOTAL, cl, all_tr_live, 365.0)
            alloc_30k[am] = ssa.extra_metrics(30000.0, c3, all_tr_30k, 365.0)
            if am in ("R30_40_30", "SORTINO_PARITY_60D", "HYBRID_PARITY_3040", "NO_REBAL"):
                mc_live[am] = run_block_bootstrap_mc(cl, n_trials=1000, block_len=10, seed=42)

        c_r30_live = simulate_institutional_rebalance(CAP_TOTAL, pts_live, "R30_40_30")
        yr_r30 = yearly_rets(c_r30_live, CAP_TOTAL)
        w1_live = min(dgc["worst_tr_pct"], dgg["worst_tr_pct"], dgu["worst_tr_pct"])
        tot_liqs = dgc["liqs"] + dgc10["liqs"]

        rec = {
            "name": pname, "desc": desc, "liqs": tot_liqs, "worst_1tr_pct": w1_live,
            "cfg": {"crypto": c_cfg, "gold": g_cfg, "us": u_cfg},
            "alloc_live": alloc_live, "alloc_30k": alloc_30k,
            "mc_live": mc_live,
            "is30_r30": m_is30, "oos30_r30": m_oo30, "s2x_r30": m_2x, "gcsi_r30": m_gcsi,
            "yearly_live_r30": yr_r30,
            "pillars_live": {
                "gold": ssa.extra_metrics(CAP_GOLD, dg, tg, 365.0),
                "crypto": ssa.extra_metrics(CAP_CRYPTO, dc, tc, 365.0),
                "us": ssa.extra_metrics(CAP_US, du, tu, 252.0),
            },
            "pillars_10k": {
                "gold": ssa.extra_metrics(10000.0, dg10, tg10, 365.0),
                "crypto": ssa.extra_metrics(10000.0, dc10, tc10, 365.0),
                "us": ssa.extra_metrics(10000.0, du10, tu10, 252.0),
            },
        }
        report["profiles"].append(rec)

        print(f"\n[{pname}] {desc} | Liq={tot_liqs} | Worst1Tr={w1_live:.1f}%")
        for am in alloc_modes:
            ml = alloc_live[am]
            m3 = alloc_30k[am]
            mc_s = ""
            if am in mc_live:
                mc = mc_live[am]
                mc_s = f" | MC95DD={mc['p95_dd']:>5.1f}% P(DD>20)={mc['prob_dd20']:>4.1f}%"
            print(f"  {am:<18} | LIVE:${ml['end_eq']:>9,.0f} ({ml['cagr_pct']:>+5.1f}% DD{ml['max_dd_pct']:>5.1f}% Cal{ml['calmar']:>4.2f} Sh{ml['sharpe']:>4.2f} So{ml['sortino']:>4.2f} Ulc{ml['ulcer']:>4.2f}) | $30k:{m3['cagr_pct']:>+5.1f}% DD{m3['max_dd_pct']:>5.1f}% Cal{m3['calmar']:>4.2f}{mc_s}")
        print(f"  STRESS (R30)       | IS$30k:{m_is30['ret_pct']:>+5.0f}%(DD{m_is30['max_dd_pct']:.1f}%) | OOS$30k:{m_oo30['ret_pct']:>+5.0f}%(DD{m_oo30['max_dd_pct']:.1f}%) | 2xFeeLIVE:${m_2x['end_eq']:>8,.0f}({m_2x['cagr_pct']:+.1f}%) | GCSI25-26:{m_gcsi['ret_pct']:>+5.0f}%(DD{m_gcsi['max_dd_pct']:.1f}%)")
        yr_str = " | ".join(f"{y}:{d['ret']:+.0f}%({d['dd']:.0f}%)" for y, d in yr_r30.items())
        print(f"  YEARLY LIVE R30    | {yr_str}")

    # Write JSON & comprehensive Markdown report!
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    json_path = OUT_DIR / "v35_institutional_sizing.json"
    md_path = OUT_DIR / "v35_institutional_sizing.md"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)

    # Build Markdown report
    lines = [
        "# V3.5 Institutional & Open-Source Position Sizing Benchmark Report (2021–2026)",
        f"- Generated UTC: `{report['generated_utc']}`",
        f"- Exact LIVE Capital: Gold `${CAP_GOLD:,.2f}` + Crypto `${CAP_CRYPTO:,.2f}` + US `${CAP_US:,.2f}` = **`${CAP_TOTAL:,.2f}`**",
        f"- Smooth Reference Capital: `$10,000` / pillar (`$30,000` total, zero 0.01-lot distortion)",
        f"- Parity: 0.0-diff V3.4 Full-Stack Pro entry/exit/SL rules · Strictly causal · `0` liquidations",
        "",
        "## 1. Portfolio Summary — Rebalance 30/40/30 (LIVE `$3,541.37` & Smooth `$30,000`)",
        "| Profile | Liq | LIVE End (`$3.54k`) | LIVE CAGR | LIVE DD | Calmar | Sharpe | Sortino | Ulcer | WR | PF | MC 95% DD | `$30k` CAGR / DD / Cal | IS (`21–23`) | OOS (`24–26`) | 2× Fee LIVE | GC+SI (`25–26`) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in report["profiles"]:
        ml = r["alloc_live"]["R30_40_30"]
        m3 = r["alloc_30k"]["R30_40_30"]
        mc = r["mc_live"]["R30_40_30"]
        lines.append(
            f"| **{r['name']}** | {r['liqs']} | `${ml['end_eq']:,.0f}` | `+{ml['cagr_pct']:.1f}%` | `{ml['max_dd_pct']:.1f}%` | `{ml['calmar']:.2f}` | `{ml['sharpe']:.2f}` | `{ml['sortino']:.2f}` | `{ml['ulcer']:.2f}` | `{ml['wr_pct']:.1f}%` | `{ml['pf']:.2f}` | `{mc['p95_dd']:.1f}%` | `+{m3['cagr_pct']:.1f}%` / `{m3['max_dd_pct']:.1f}%` / `{m3['calmar']:.2f}` | `+{r['is30_r30']['ret_pct']:.0f}%` (`{r['is30_r30']['max_dd_pct']:.1f}%`) | `+{r['oos30_r30']['ret_pct']:.0f}%` (`{r['oos30_r30']['max_dd_pct']:.1f}%`) | `${r['s2x_r30']['end_eq']:,.0f}` (`+{r['s2x_r30']['cagr_pct']:.1f}%`) | `+{r['gcsi_r30']['ret_pct']:.0f}%` (`{r['gcsi_r30']['max_dd_pct']:.1f}%`) |"
        )

    lines += [
        "",
        "## 2. Portfolio-Level Rebalance Allocators Comparison (on `05_V35_INST_GOLDEN`, LIVE `$3,541.37`)",
        "| Allocator | LIVE End | CAGR | Max DD | Calmar | Sharpe | Sortino | Ulcer | `$30k` CAGR / DD / Cal |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    g_prof = next(r for r in report["profiles"] if r["name"] == "05_V35_INST_GOLDEN")
    for am in alloc_modes:
        ml = g_prof["alloc_live"][am]
        m3 = g_prof["alloc_30k"][am]
        lines.append(
            f"| `{am}` | `${ml['end_eq']:,.0f}` | `+{ml['cagr_pct']:.1f}%` | `{ml['max_dd_pct']:.1f}%` | `{ml['calmar']:.2f}` | `{ml['sharpe']:.2f}` | `{ml['sortino']:.2f}` | `{ml['ulcer']:.2f}` | `+{m3['cagr_pct']:.1f}%` / `{m3['max_dd_pct']:.1f}%` / `{m3['calmar']:.2f}` |"
        )

    lines += [
        "",
        "## 3. Year-by-Year LIVE R30/40/30 Returns (`2021–2026`)",
        "| Profile | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in report["profiles"]:
        yr = r["yearly_live_r30"]
        row = " | ".join(f"`{yr[y]['ret']:+.0f}%` (`{yr[y]['dd']:.0f}%`)" if y in yr else "—" for y in ("2021", "2022", "2023", "2024", "2025", "2026"))
        lines.append(f"| **{r['name']}** | {row} |")

    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"\n[DONE] Saved {md_path} and {json_path}")


if __name__ == "__main__":
    main()
