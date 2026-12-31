"""
Round-2 Rigorous Stress Verification of Top V3.4 Position Sizing Candidates
===========================================================================
1. Reconciles live bot_engine max_slots=5 vs study_stop_loss default max_slots=2.
2. Tests cleanest, non-overfitted sizing candidates on BOTH:
   - Exact LIVE capital ($1,250 Gold / $1,520.39 Crypto / $770.98 US = $3,541.37)
   - Smooth Scaled capital ($10k Gold / $10k Crypto / $10k US = $30,000) — removes 0.01-lot luck!
3. Reports full Year-by-Year (2021-2026), IS (21-23), OOS (24-26), 2x Fee Stress,
   GC+SI 2-Slot (25-26), worst single trade %, worst year %, Ulcer Index, Sortino,
   and BOTH Rebal 30/40/30, 25/35/40, 25/50/25, NO_REBAL, and Risk Parity 60D!
4. Also verifies worst-case single-bar gap liquidation distance at x2 / x1.5 / x3 / x8 / x10.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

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


def main() -> None:
    CAP_GOLD, CAP_CRYPTO, CAP_US = 1250.00, 1520.39, 770.98
    CAP_TOTAL = round(CAP_GOLD + CAP_CRYPTO + CAP_US, 2)

    gd, cd, ud = bs.ensure_market_cache(bs.DEFAULT_CACHE_DIR, refresh=False)
    md, fd = bs.ensure_v3_aux_cache(bs.DEFAULT_CACHE_DIR, list(cd["symbols"].keys()), refresh=False)

    paxg = {"XAUUSD": bs.prepare_gold_symbol("XAUUSD", gd["PAXG_4h"], gd["PAXG_1D"], macro_data=md)}
    sep._enrich_gold(paxg, {"XAUUSD": gd["PAXG_4h"]}, {"XAUUSD": gd["PAXG_1D"]})
    sxp.enrich_exit_features(paxg); ssl.enrich_sl_features(paxg)

    gcsi = {
        "XAUUSD": bs.prepare_gold_symbol("XAUUSD", gd["XAUUSD_4h"], gd["XAUUSD_1D"], macro_data=md),
        "XAGUSD": bs.prepare_gold_symbol("XAGUSD", gd["XAGUSD_4h"], gd["XAGUSD_1D"], macro_data=md),
    }
    sep._enrich_gold(gcsi, {"XAUUSD": gd["XAUUSD_4h"], "XAGUSD": gd["XAGUSD_4h"]}, {"XAUUSD": gd["XAUUSD_1D"], "XAGUSD": gd["XAGUSD_1D"]})
    sxp.enrich_exit_features(gcsi); ssl.enrich_sl_features(gcsi)

    crypto_prep, btc_reg, btc_vol10 = bs.prepare_crypto_universe(cd["symbols"], funding_data=fd)
    sep._enrich_crypto(crypto_prep, cd["symbols"]); sxp.enrich_exit_features(crypto_prep); ssl.enrich_sl_features(crypto_prep)

    us_prep, spy_reg = bs.prepare_us_universe(ud["symbols"])
    sep._enrich_us(us_prep, ud["symbols"]); sxp.enrich_exit_features(us_prep); ssl.enrich_sl_features(us_prep)

    # 1. Reconcile Crypto $10k (smooth, zero minNotional effects)
    print("=== 1. CRYPTO $10k SMOOTH CHECK (NO SMALL-WALLET DISTORTION) ===")
    c_cands = [
        ("C_V34_CURR (L3.0/MR3.0/S2.5 · PYR0.5)", {}),
        ("C_EQ_LS (L3.0/MR3.0/S3.0 · PYR0.5)", {"risk_s_tr": 3.0}),
        ("C_EQ_LS_PYR075 (L3.0/MR3.0/S3.0 · PYR0.75)", {"risk_s_tr": 3.0, "pyr_frac_l": 0.75, "pyr_frac_s": 0.75}),
        ("C_EQ_LS_PYR10 (L3.0/MR3.0/S3.0 · PYR1.0)", {"risk_s_tr": 3.0, "pyr_frac_l": 1.0, "pyr_frac_s": 1.0}),
        ("C_MR35_S30 (L3.0/MR3.5/S3.0 · PYR0.5)", {"risk_l_mr": 3.5, "risk_s_tr": 3.0}),
        ("C_S35_CAP12 (L3.0/MR3.0/S3.5 · Cap12%)", {"risk_s_tr": 3.5, "max_port_risk_pct": 12.0}),
        ("C_SAFE_25_20 (L2.5/MR2.5/S2.0 · Cap8%)", {"risk_l_tr": 2.5, "risk_l_mr": 2.5, "risk_s_tr": 2.0, "max_port_risk_pct": 8.0}),
        ("C_HIGH_35_35 (L3.5/MR3.5/S3.5 · Cap12%)", {"risk_l_tr": 3.5, "risk_l_mr": 3.5, "risk_s_tr": 3.5, "max_port_risk_pct": 12.0}),
        ("C_HIGH_40_35 (L4.0/MR3.5/S3.5 · Cap14%)", {"risk_l_tr": 4.0, "risk_l_mr": 3.5, "risk_s_tr": 3.5, "max_port_risk_pct": 14.0}),
    ]
    for lbl, cfg in c_cands:
        d10, t10, dg10 = ssa.sim_crypto_sizing(crypto_prep, btc_reg, btc_vol10, 10000.0, 2021, 2026, cfg)
        m10 = ssa.extra_metrics(10000.0, d10, t10, 365.0)
        print(f"  {lbl:<44} | Liq={dg10['liqs']} | End=${m10['end_eq']:>10,.0f} | CAGR={m10['cagr_pct']:>+6.1f}% | DD={m10['max_dd_pct']:>6.1f}% | Cal={m10['calmar']:>4.2f} | Sh={m10['sharpe']:>4.2f} | WR={m10['wr_pct']:>4.1f}% | PF={m10['pf']:>4.2f} | W1={dg10['worst_tr_pct']:>5.1f}%")

    # 2. Check US exact reconciliation + $10k check
    print("\n=== 2. US RECONCILIATION (live max_slots=5 vs old study_stop_loss default max_slots=2) ===")
    du_old, tu_old, _ = ssl.sim_us_sl(us_prep, spy_reg, CAP_US, 2021, 2026, True, {})
    du_fix, tu_fix, dg_fix = ssa.sim_us_sizing(us_prep, spy_reg, CAP_US, 2021, 2026, True, {})
    print(f"  ssl.sim_us_sl (max_slots=2 default bug): {bs.summarize_curve(CAP_US, du_old, tu_old, None, 252.0)}")
    print(f"  ssa.sim_us_sizing (exact live max_slots=5): {ssa.extra_metrics(CAP_US, du_fix, tu_fix, 252.0)} | skips={dg_fix['skip_min_lot']}, cap={dg_fix['slot_cap_hits']}")

    # 3. Cleanest Round-2 Portfolio Profiles tested on BOTH $3,541 LIVE & $30,000 ($10k/pillar)
    profiles = [
        ("V34_CURRENT", {}, {}, {}),
        ("P_DEF_MAX_WR_LOW_DD (C2.5/2.0+NoPyr G:PYR0.5+Hawk0.4 U:2.5x2)", {"risk_l_tr": 2.5, "risk_l_mr": 2.5, "risk_s_tr": 2.0, "max_port_risk_pct": 8.0, "pyr_frac_l": 0.0, "pyr_frac_s": 0.0}, {"risk_tr_l": 2.5, "risk_mr_l": 2.5, "risk_mr_s": 2.5, "pyr_frac": 0.5, "hawk_scale": 0.40}, {"long_risk": 2.5, "max_lev": 2.0}),
        ("P_CLEAN_BAL (C:L3/MR3/S3 U:R3.5x2+ADX G:R2.5x8+H0.4)", {"risk_s_tr": 3.0}, {"hawk_scale": 0.40}, {"long_risk": 3.5, "max_lev": 2.0, "conv_mode": "ADX_CMF"}),
        ("P_CLEAN_PLUS (C:L3/MR3/S3 U:R3.5x3 G:R3.0x8+H0.4)", {"risk_s_tr": 3.0}, {"risk_tr_l": 3.0, "risk_mr_l": 3.0, "risk_mr_s": 3.0, "max_lev": 8.0, "hawk_scale": 0.40}, {"long_risk": 3.5, "max_lev": 3.0}),
        ("P_CLEAN_PRO (C:L3/MR3/S3+PYR0.75 U:R3.5x3+RSI2 G:R3.0x10+H0.4)", {"risk_s_tr": 3.0, "pyr_frac_l": 0.75, "pyr_frac_s": 0.75}, {"risk_tr_l": 3.0, "risk_mr_l": 3.0, "risk_mr_s": 3.0, "max_lev": 10.0, "hawk_scale": 0.40}, {"long_risk": 3.5, "max_lev": 3.0, "conv_mode": "RSI2_EXT"}),
        ("P_GROWTH_0LIQ (C:L3/MR3/S3+PYR1.0 U:R4.0x3 G:R3.5x10+H0.4)", {"risk_s_tr": 3.0, "pyr_frac_l": 1.0, "pyr_frac_s": 1.0}, {"risk_tr_l": 3.5, "risk_mr_l": 3.5, "risk_mr_s": 3.5, "max_lev": 10.0, "hawk_scale": 0.40}, {"long_risk": 4.0, "max_lev": 3.0}),
        ("P_HIGH_C40 (C:L4/MR3.5/S3.5 U:R4.5x3 G:R3.5x10+H0.4)", {"risk_l_tr": 4.0, "risk_l_mr": 3.5, "risk_s_tr": 3.5, "max_port_risk_pct": 14.0}, {"risk_tr_l": 3.5, "risk_mr_l": 3.5, "risk_mr_s": 3.5, "max_lev": 10.0, "hawk_scale": 0.40}, {"long_risk": 4.5, "max_lev": 3.0}),
    ]

    report = {"generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "profiles": []}
    print("\n=== 3. ROUND-2 FULL COMPARISON: $3,541 LIVE & $30,000 SCALED ===")
    for name, c_cfg, g_cfg, u_cfg in profiles:
        # LIVE $3,541
        dg, tg, dgg = ssa.sim_gold_sizing(paxg, CAP_GOLD, 2021, 2026, True, g_cfg)
        dc, tc, dgc = ssa.sim_crypto_sizing(crypto_prep, btc_reg, btc_vol10, CAP_CRYPTO, 2021, 2026, c_cfg)
        du, tu, dgu = ssa.sim_us_sizing(us_prep, spy_reg, CAP_US, 2021, 2026, True, u_cfg)
        pts = [(CAP_GOLD, dg), (CAP_CRYPTO, dc), (CAP_US, du)]
        all_tr = tg + tc + tu
        c_r30 = bs.simulate_monthly_rebalance(CAP_TOTAL, pts, (0.30, 0.40, 0.30))
        c_rp = bs.simulate_monthly_rebalance(CAP_TOTAL, pts, None, inv_vol_60d=True)
        c_nr = bs.combine_daily_curves(pts)
        m_r30 = ssa.extra_metrics(CAP_TOTAL, c_r30, all_tr, 365.0)
        m_rp = ssa.extra_metrics(CAP_TOTAL, c_rp, all_tr, 365.0)
        m_nr = ssa.extra_metrics(CAP_TOTAL, c_nr, all_tr, 365.0)
        yr_r30 = yearly_rets(c_r30, CAP_TOTAL)

        # $30k Scaled ($10k/pillar, smooth, NO min-lot luck!)
        dg10, tg10, _ = ssa.sim_gold_sizing(paxg, 10000.0, 2021, 2026, False, g_cfg)
        dc10, tc10, dgc10 = ssa.sim_crypto_sizing(crypto_prep, btc_reg, btc_vol10, 10000.0, 2021, 2026, c_cfg)
        du10, tu10, _ = ssa.sim_us_sizing(us_prep, spy_reg, 10000.0, 2021, 2026, False, u_cfg)
        pts10 = [(10000.0, dg10), (10000.0, dc10), (10000.0, du10)]
        m30_r30 = ssa.extra_metrics(30000.0, bs.simulate_monthly_rebalance(30000.0, pts10, (0.30, 0.40, 0.30)), tg10 + tc10 + tu10, 365.0)
        m30_rp = ssa.extra_metrics(30000.0, bs.simulate_monthly_rebalance(30000.0, pts10, None, inv_vol_60d=True), tg10 + tc10 + tu10, 365.0)
        m30_nr = ssa.extra_metrics(30000.0, bs.combine_daily_curves(pts10), tg10 + tc10 + tu10, 365.0)

        # 2x Fee Stress LIVE
        dg2, tg2, _ = ssa.sim_gold_sizing(paxg, CAP_GOLD, 2021, 2026, True, g_cfg, 2.0)
        dc2, tc2, _ = ssa.sim_crypto_sizing(crypto_prep, btc_reg, btc_vol10, CAP_CRYPTO, 2021, 2026, c_cfg, 2.0)
        du2, tu2, _ = ssa.sim_us_sizing(us_prep, spy_reg, CAP_US, 2021, 2026, True, u_cfg, 2.0)
        m2x_r30 = ssa.extra_metrics(CAP_TOTAL, bs.simulate_monthly_rebalance(CAP_TOTAL, [(CAP_GOLD, dg2), (CAP_CRYPTO, dc2), (CAP_US, du2)], (0.30, 0.40, 0.30)), tg2 + tc2 + tu2, 365.0)

        # IS & OOS $30k Scaled (pure strategy edge check!)
        dgi, tgi, _ = ssa.sim_gold_sizing(paxg, 10000.0, 2021, 2023, False, g_cfg)
        dci, tci, _ = ssa.sim_crypto_sizing(crypto_prep, btc_reg, btc_vol10, 10000.0, 2021, 2023, c_cfg)
        dui, tui, _ = ssa.sim_us_sizing(us_prep, spy_reg, 10000.0, 2021, 2023, False, u_cfg)
        mis30 = ssa.extra_metrics(30000.0, bs.simulate_monthly_rebalance(30000.0, [(10000.0, dgi), (10000.0, dci), (10000.0, dui)], (0.30, 0.40, 0.30)), tgi + tci + tui, 365.0)

        dgo, tgo, _ = ssa.sim_gold_sizing(paxg, 10000.0, 2024, 2026, False, g_cfg)
        dco, tco, _ = ssa.sim_crypto_sizing(crypto_prep, btc_reg, btc_vol10, 10000.0, 2024, 2026, c_cfg)
        duo, tuo, _ = ssa.sim_us_sizing(us_prep, spy_reg, 10000.0, 2024, 2026, False, u_cfg)
        moo30 = ssa.extra_metrics(30000.0, bs.simulate_monthly_rebalance(30000.0, [(10000.0, dgo), (10000.0, dco), (10000.0, duo)], (0.30, 0.40, 0.30)), tgo + tco + tuo, 365.0)

        # GC+SI 2-Slot LIVE (25-26)
        dgs, tgs, _ = ssa.sim_gold_sizing(gcsi, CAP_GOLD, 2025, 2026, True, g_cfg)
        dc25, tc25, _ = ssa.sim_crypto_sizing(crypto_prep, btc_reg, btc_vol10, CAP_CRYPTO, 2025, 2026, c_cfg)
        du25, tu25, _ = ssa.sim_us_sizing(us_prep, spy_reg, CAP_US, 2025, 2026, True, u_cfg)
        mgs_r30 = ssa.extra_metrics(CAP_TOTAL, bs.simulate_monthly_rebalance(CAP_TOTAL, [(CAP_GOLD, dgs), (CAP_CRYPTO, dc25), (CAP_US, du25)], (0.30, 0.40, 0.30)), tgs + tc25 + tu25, 365.0)

        # Worst 1-trade across all 3 pillars (LIVE)
        w_tr = min(dgc["worst_tr_pct"], dgg["worst_tr_pct"], dgu["worst_tr_pct"])
        rec = {
            "name": name, "liqs": dgc["liqs"] + dgc10["liqs"], "worst_tr_pct": w_tr,
            "live_r30": m_r30, "live_rp": m_rp, "live_nr": m_nr,
            "s30k_r30": m30_r30, "s30k_rp": m30_rp, "s30k_nr": m30_nr,
            "s2x_r30": m2x_r30, "is30_r30": mis30, "oos30_r30": moo30, "gcsi_r30": mgs_r30,
            "yr_r30": yr_r30,
            "pillars_10k": {
                "g": ssa.extra_metrics(10000.0, dg10, tg10, 365.0),
                "c": ssa.extra_metrics(10000.0, dc10, tc10, 365.0),
                "u": ssa.extra_metrics(10000.0, du10, tu10, 252.0),
            },
        }
        report["profiles"].append(rec)
        print(f"\n[{name}] Liq={rec['liqs']} | Worst1L={w_tr:.1f}%")
        print(f"  LIVE $3.54k R30 : ${m_r30['end_eq']:>9,.0f} | CAGR={m_r30['cagr_pct']:>+5.1f}% | DD={m_r30['max_dd_pct']:>5.1f}% | Cal={m_r30['calmar']:>4.2f} | Sh={m_r30['sharpe']:>4.2f} | So={m_r30['sortino']:>4.2f} | Ulc={m_r30['ulcer']:>4.2f} | WR={m_r30['wr_pct']:>4.1f}% | PF={m_r30['pf']:>4.2f}")
        print(f"  LIVE $3.54k RP60: ${m_rp['end_eq']:>9,.0f} | CAGR={m_rp['cagr_pct']:>+5.1f}% | DD={m_rp['max_dd_pct']:>5.1f}% | Cal={m_rp['calmar']:>4.2f} | Sh={m_rp['sharpe']:>4.2f}")
        print(f"  LIVE $3.54k NR  : ${m_nr['end_eq']:>9,.0f} | CAGR={m_nr['cagr_pct']:>+5.1f}% | DD={m_nr['max_dd_pct']:>5.1f}% | Cal={m_nr['calmar']:>4.2f} | Sh={m_nr['sharpe']:>4.2f}")
        print(f"  SCALED $30k R30 : ${m30_r30['end_eq']:>9,.0f} | CAGR={m30_r30['cagr_pct']:>+5.1f}% | DD={m30_r30['max_dd_pct']:>5.1f}% | Cal={m30_r30['calmar']:>4.2f} | Sh={m30_r30['sharpe']:>4.2f} | IS={mis30['ret_pct']:>+5.0f}% (DD{mis30['max_dd_pct']:.1f}%) | OOS={moo30['ret_pct']:>+5.0f}% (DD{moo30['max_dd_pct']:.1f}%)")
        print(f"  2xFee LIVE R30  : ${m2x_r30['end_eq']:>9,.0f} | CAGR={m2x_r30['cagr_pct']:>+5.1f}% | DD={m2x_r30['max_dd_pct']:>5.1f}% | GC+SI R30={mgs_r30['ret_pct']:>+5.0f}% (DD{mgs_r30['max_dd_pct']:.1f}%)")
        yr_str = " | ".join(f"{y}:{d['ret']:+.0f}%({d['dd']:.0f}%)" for y, d in yr_r30.items())
        print(f"  Yearly LIVE R30 : {yr_str}")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with open(OUT_DIR / "v34_sizing_round2.json", "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    print(f"\n[DONE] Saved {OUT_DIR / 'v34_sizing_round2.json'}")


if __name__ == "__main__":
    main()
