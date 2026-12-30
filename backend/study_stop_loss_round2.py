"""
Round 2 Deep Verification: Stop-Loss Stability Plateaus, $10k/$30k Scaled Audit,
2x Fees Stress Test & Full 3-Pillar Portfolio Showdown (V3.3 vs V3.4 Stop-Loss Candidates).

Saves permanent reproducible outputs:
  - backend/benchmarks/stop_loss_round2.md
  - backend/benchmarks/stop_loss_round2.json
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

BACKEND_DIR = Path(__file__).resolve().parent
OUT_DIR = BACKEND_DIR / "benchmarks"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import benchmark_strategies as bs  # noqa: E402
import study_entry_points as sep  # noqa: E402
import study_exit_points as sxp  # noqa: E402
import study_stop_loss as ssl  # noqa: E402


def main() -> None:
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

    out: Dict[str, Any] = {
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "crypto_plateaus": [],
        "final_showdown": [],
    }

    # =========================================================================
    # 1. CRYPTO STOP-LOSS STABILITY PLATEAUS ($1,520 LIVE & $10k SCALED)
    # =========================================================================
    print("=== 1. CRYPTO STOP-LOSS STABILITY PLATEAUS ($1,520 LIVE & $10k SCALED) ===")
    c_r2 = [
        ("C_V33_BASE (Current)", {}),
        # A. Long MR SL Plateau
        ("C_MR_SL_1.5", {"sl_l_mr": 1.5}),
        ("C_MR_SL_1.75", {"sl_l_mr": 1.75}),
        ("C_MR_SL_2.0", {"sl_l_mr": 2.0}),
        ("C_MR_SL_2.25", {"sl_l_mr": 2.25}),
        ("C_MR_SL_2.5 (Base)", {"sl_l_mr": 2.5}),
        # B. Stepping-Stone Risk-Halving SL Plateau (Zero extra tail risk!)
        ("C_STEP_0.9R->-0.50R", {"step_trig_l": 0.9, "step_new_loss_l": 0.50, "step_trig_s": 0.9, "step_new_loss_s": 0.50}),
        ("C_STEP_1.0R->-0.50R", {"step_trig_l": 1.0, "step_new_loss_l": 0.50, "step_trig_s": 1.0, "step_new_loss_s": 0.50}),
        ("C_STEP_1.0R->-0.40R", {"step_trig_l": 1.0, "step_new_loss_l": 0.40, "step_trig_s": 1.0, "step_new_loss_s": 0.40}),
        ("C_STEP_1.0R->-0.30R", {"step_trig_l": 1.0, "step_new_loss_l": 0.30, "step_trig_s": 1.0, "step_new_loss_s": 0.30}),
        ("C_STEP_1.1R->-0.45R", {"step_trig_l": 1.1, "step_new_loss_l": 0.45, "step_trig_s": 1.1, "step_new_loss_s": 0.45}),
        ("C_STEP_1.2R->-0.40R", {"step_trig_l": 1.2, "step_new_loss_l": 0.40, "step_trig_s": 1.2, "step_new_loss_s": 0.40}),
        # C. Close-Based Anti-Stop-Hunt Long SL Plateau
        ("C_CLOSE_L_1.8C_3.2H", {"close_sl_l": 1.8, "hard_sl_l": 3.2}),
        ("C_CLOSE_L_2.0C_3.5H", {"close_sl_l": 2.0, "hard_sl_l": 3.5}),
        ("C_CLOSE_L_2.2C_3.5H", {"close_sl_l": 2.2, "hard_sl_l": 3.5}),
        ("C_CLOSE_L_2.2C_3.8H", {"close_sl_l": 2.2, "hard_sl_l": 3.8}),
        # D. Clean Combos
        ("C_COMBO_A (MR2.0 + Step 1.0R->-0.40R)", {"sl_l_mr": 2.0, "step_trig_l": 1.0, "step_new_loss_l": 0.40, "step_trig_s": 1.0, "step_new_loss_s": 0.40}),
        ("C_COMBO_B (MR2.0 + Step 1.0R->-0.50R)", {"sl_l_mr": 2.0, "step_trig_l": 1.0, "step_new_loss_l": 0.50, "step_trig_s": 1.0, "step_new_loss_s": 0.50}),
        ("C_COMBO_C (MR1.75 + Step 1.0R->-0.40R)", {"sl_l_mr": 1.75, "step_trig_l": 1.0, "step_new_loss_l": 0.40, "step_trig_s": 1.0, "step_new_loss_s": 0.40}),
        ("C_COMBO_D (MR2.0 + Step + CloseL 2.0C/3.5H)", {"sl_l_mr": 2.0, "step_trig_l": 1.0, "step_new_loss_l": 0.40, "step_trig_s": 1.0, "step_new_loss_s": 0.40, "close_sl_l": 2.0, "hard_sl_l": 3.5}),
    ]
    for nm, cfg in c_r2:
        d1, t1, dg1 = ssl.sim_crypto_sl(crypto_prep, btc_reg, btc_vol10, 1520.39, 2021, 2026, cfg)
        m1 = bs.summarize_curve(1520.39, d1, t1, None, 365.0)
        d10, t10, dg10 = ssl.sim_crypto_sl(crypto_prep, btc_reg, btc_vol10, 10000.0, 2021, 2026, cfg)
        m10 = bs.summarize_curve(10000.0, d10, t10, None, 365.0)
        di, ti, _ = ssl.sim_crypto_sl(crypto_prep, btc_reg, btc_vol10, 1520.39, 2021, 2023, cfg)
        mi = bs.summarize_curve(1520.39, di, ti, None, 365.0)
        do, to, _ = ssl.sim_crypto_sl(crypto_prep, btc_reg, btc_vol10, 1520.39, 2024, 2026, cfg)
        mo = bs.summarize_curve(1520.39, do, to, None, 365.0)
        yr = sxp._yearly_returns(d1)
        rec = {
            "name": nm, "cfg": cfg, "c_1520": m1, "c_10k": m10, "liqs": dg1["liqs"],
            "worst_tr_pct": dg1["worst_tr_pct"], "is_ret": mi["ret_pct"], "oos_ret": mo["ret_pct"], "yearly": yr,
        }
        out["crypto_plateaus"].append(rec)
        ys = " ".join(f"{k}:{v:+.0f}%" for k, v in yr.items())
        print(f"  {nm:43s} | WR{m1['wr_pct']:4.1f}% PF{m1['pf']:4.2f} | $1.5k ${m1['end_eq']:>7,.0f} ({m1['cagr_pct']:+6.1f}% DD{m1['max_dd_pct']:5.1f}% Cal{m1['calmar']:4.2f} Sh{m1['sharpe']:4.2f}) | $10k {m10['cagr_pct']:+6.1f}% Cal{m10['calmar']:4.2f} | MaxL{dg1['worst_tr_pct']:5.1f}% | IS{mi['ret_pct']:+5.0f}/OO{mo['ret_pct']:+5.0f} | {ys}")

    # =========================================================================
    # 2. FULL 3-PILLAR PORTFOLIO SHOWDOWN ($3,541.37 LIVE & $30,000 SCALED)
    # =========================================================================
    print("\n=== 2. FULL 3-PILLAR SHOWDOWN ($3,541.37 LIVE & $30k SCALED — V3.3 vs V3.4 SL) ===")
    # Precompute Gold & US once (already confirmed optimal in Round 1!)
    dg_base, tg_base, _ = ssl.sim_gold_sl(paxg, 1250.0, 2021, 2026, True, {})
    du_base, tu_base, _ = ssl.sim_us_sl(us_prep, spy_reg, 770.98, 2021, 2026, True, {})
    dg2, tg2, _ = ssl.sim_gold_sl(paxg, 1250.0, 2021, 2026, True, {}, 2.0)
    du2, tu2, _ = ssl.sim_us_sl(us_prep, spy_reg, 770.98, 2021, 2026, True, {}, 2.0)
    dgi, tgi, _ = ssl.sim_gold_sl(paxg, 1250.0, 2021, 2023, True, {})
    dui, tui, _ = ssl.sim_us_sl(us_prep, spy_reg, 770.98, 2021, 2023, True, {})
    dgo, tgo, _ = ssl.sim_gold_sl(paxg, 1250.0, 2024, 2026, True, {})
    duo, tuo, _ = ssl.sim_us_sl(us_prep, spy_reg, 770.98, 2024, 2026, True, {})
    dgs, tgs, _ = ssl.sim_gold_sl(gcsi, 1250.0, 2025, 2026, True, {})
    du25, tu25, _ = ssl.sim_us_sl(us_prep, spy_reg, 770.98, 2025, 2026, True, {})
    dg10, tg10, _ = ssl.sim_gold_sl(paxg, 10000.0, 2021, 2026, False, {})
    du10, tu10, _ = ssl.sim_us_sl(us_prep, spy_reg, 10000.0, 2021, 2026, False, {})

    showdown = [
        ("V3.3_BASE (Current Production)", {}),
        ("V3.4A_STEP_ONLY (Crypto Step-SL +1.0R -> -0.40R)", {"step_trig_l": 1.0, "step_new_loss_l": 0.40, "step_trig_s": 1.0, "step_new_loss_s": 0.40}),
        ("V3.4B_MR20_ONLY (Crypto Long MR SL 2.0x ATR)", {"sl_l_mr": 2.0}),
        ("V3.4C_CLEAN (Crypto MR SL 2.0x + Step-SL +1R -> -0.4R)", {"sl_l_mr": 2.0, "step_trig_l": 1.0, "step_new_loss_l": 0.40, "step_trig_s": 1.0, "step_new_loss_s": 0.40}),
        ("V3.4D_CLEAN_50 (Crypto MR SL 2.0x + Step-SL +1R -> -0.5R)", {"sl_l_mr": 2.0, "step_trig_l": 1.0, "step_new_loss_l": 0.50, "step_trig_s": 1.0, "step_new_loss_s": 0.50}),
        ("V3.4E_WITH_CLOSEL (+CloseL 2.0C/3.5H, MaxL -4.1%)", {"sl_l_mr": 2.0, "step_trig_l": 1.0, "step_new_loss_l": 0.40, "step_trig_s": 1.0, "step_new_loss_s": 0.40, "close_sl_l": 2.0, "hard_sl_l": 3.5}),
    ]
    for nm, cc in showdown:
        dc, tc, dgc = ssl.sim_crypto_sl(crypto_prep, btc_reg, btc_vol10, 1520.39, 2021, 2026, cc)
        pts = [(1250.0, dg_base), (1520.39, dc), (770.98, du_base)]
        m_nr = bs.summarize_curve(3541.37, bs.combine_daily_curves(pts), tg_base + tc + tu_base, None, 365.0)
        r30_c = bs.simulate_monthly_rebalance(3541.37, pts, (0.30, 0.40, 0.30))
        m_r30 = bs.summarize_curve(3541.37, r30_c, tg_base + tc + tu_base, None, 365.0)
        m_r50 = bs.summarize_curve(3541.37, bs.simulate_monthly_rebalance(3541.37, pts, (0.25, 0.50, 0.25)), tg_base + tc + tu_base, None, 365.0)
        m_rp = bs.summarize_curve(3541.37, bs.simulate_monthly_rebalance(3541.37, pts, None, inv_vol_60d=True), tg_base + tc + tu_base, None, 365.0)

        dc2, tc2, _ = ssl.sim_crypto_sl(crypto_prep, btc_reg, btc_vol10, 1520.39, 2021, 2026, cc, 2.0)
        m_2x = bs.summarize_curve(3541.37, bs.simulate_monthly_rebalance(3541.37, [(1250.0, dg2), (1520.39, dc2), (770.98, du2)], (0.30, 0.40, 0.30)), tg2 + tc2 + tu2, None, 365.0)

        dci, tci, _ = ssl.sim_crypto_sl(crypto_prep, btc_reg, btc_vol10, 1520.39, 2021, 2023, cc)
        m_is = bs.summarize_curve(3541.37, bs.simulate_monthly_rebalance(3541.37, [(1250.0, dgi), (1520.39, dci), (770.98, dui)], (0.30, 0.40, 0.30)), tgi + tci + tui, None, 365.0)

        dco, tco, _ = ssl.sim_crypto_sl(crypto_prep, btc_reg, btc_vol10, 1520.39, 2024, 2026, cc)
        m_oo = bs.summarize_curve(3541.37, bs.simulate_monthly_rebalance(3541.37, [(1250.0, dgo), (1520.39, dco), (770.98, duo)], (0.30, 0.40, 0.30)), tgo + tco + tuo, None, 365.0)

        dc25, tc25, _ = ssl.sim_crypto_sl(crypto_prep, btc_reg, btc_vol10, 1520.39, 2025, 2026, cc)
        m_gs = bs.summarize_curve(3541.37, bs.simulate_monthly_rebalance(3541.37, [(1250.0, dgs), (1520.39, dc25), (770.98, du25)], (0.30, 0.40, 0.30)), tgs + tc25 + tu25, None, 365.0)

        dc10, tc10, _ = ssl.sim_crypto_sl(crypto_prep, btc_reg, btc_vol10, 10000.0, 2021, 2026, cc)
        m_30k = bs.summarize_curve(30000.0, bs.simulate_monthly_rebalance(30000.0, [(10000.0, dg10), (10000.0, dc10), (10000.0, du10)], (0.30, 0.40, 0.30)), tg10 + tc10 + tu10, None, 365.0)

        yr = sxp._yearly_returns(r30_c)
        out["final_showdown"].append({
            "name": nm, "cfg": cc, "liqs": dgc["liqs"], "worst_tr_pct": dgc["worst_tr_pct"],
            "no_rebal": m_nr, "rebal_30_40_30": m_r30, "rebal_25_50_25": m_r50, "risk_parity_60d": m_rp,
            "stress_2x_r30": m_2x, "is_21_23": m_is, "oos_24_26": m_oo, "gcsi_25_26": m_gs,
            "scaled_30k_r30": m_30k, "yearly_r30": yr,
        })
        print(f"  {nm}")
        print(f"    NoReb  : ${m_nr['end_eq']:,.0f} ({m_nr['cagr_pct']:+.1f}% DD{m_nr['max_dd_pct']:.1f}% Sh{m_nr['sharpe']:.2f}) | MaxL={dgc['worst_tr_pct']:.1f}% | Liq={dgc['liqs']}")
        print(f"    R30/40 : ${m_r30['end_eq']:,.0f} ({m_r30['cagr_pct']:+.1f}% DD{m_r30['max_dd_pct']:.1f}% Cal{m_r30['calmar']:.2f} Sh{m_r30['sharpe']:.2f}) | R25/50: ${m_r50['end_eq']:,.0f} | RP60D: ${m_rp['end_eq']:,.0f} (DD{m_rp['max_dd_pct']:.1f}% Cal{m_rp['calmar']:.2f})")
        print(f"    IS/OOS : IS {m_is['ret_pct']:+.0f}% (DD{m_is['max_dd_pct']:.1f}%) · OOS {m_oo['ret_pct']:+.0f}% (DD{m_oo['max_dd_pct']:.1f}%) | 2xFee: ${m_2x['end_eq']:,.0f} | GCSI: ${m_gs['end_eq']:,.0f} (Cal{m_gs['calmar']:.2f})")
        print(f"    $30kR30: ${m_30k['end_eq']:,.0f} ({m_30k['cagr_pct']:+.1f}% DD{m_30k['max_dd_pct']:.1f}% Cal{m_30k['calmar']:.2f} Sh{m_30k['sharpe']:.2f})")
        print(f"    Years  : " + " ".join(f"{k}:{v:+.1f}%" for k, v in yr.items()))

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with open(OUT_DIR / "stop_loss_round2.json", "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)

    md: List[str] = [
        "# Kiểm chứng Vòng 2: Vùng ổn định Cắt lỗ Crypto & Chung kết 3 Trụ (V3.3 vs V3.4)",
        "",
        f"- **Thời điểm chạy (UTC)**: `{out['generated_utc']}`",
        "",
        "## 1. Crypto 1D — Vùng ổn định `MR SL`, `Stepping-Stone SL` & `Close SL` (`$1,520` LIVE & `$10k`)",
        "",
        "| Phương án | WR | PF | `$1.5k` End / CAGR / DD / Cal / Sh | `$10k` CAGR / Cal | Max 1L | IS / OOS |",
        "|---|---:|---:|---|---|---:|---|",
    ]
    for r in out["crypto_plateaus"]:
        m1, m10 = r["c_1520"], r["c_10k"]
        md.append(f"| {r['name']} | `{m1['wr_pct']:.1f}%` | `{m1['pf']:.2f}` | `${m1['end_eq']:,.0f}` / `{m1['cagr_pct']:+.1f}%` / `{m1['max_dd_pct']:.1f}%` / `{m1['calmar']:.2f}` / `{m1['sharpe']:.2f}` | `{m10['cagr_pct']:+.1f}%` / `{m10['calmar']:.2f}` | `{r['worst_tr_pct']:.1f}%` | `{r['is_ret']:+.0f}%` / `{r['oos_ret']:+.0f}%` |")

    md.extend([
        "",
        "## 2. Chung kết Danh mục 3 Trụ (`$3,541.37` LIVE & `$30k` Scaled · `0` Thanh lý)",
        "",
        "| Phương án | Max 1L | Không Rebal (End / CAGR / DD / Sh) | Rebal `30/40/30` (End / CAGR / DD / Cal / Sh) | Risk Parity `60D` | IS / OOS `R30` | Stress 2× Phí | 2-Slot `GC+SI` | Scaled `$30k R30` |",
        "|---|---:|---|---|---|---|---|---|---|",
    ])
    for p in out["final_showdown"]:
        nr, r30, rp, is_, oo_, s2, gs, s30 = p["no_rebal"], p["rebal_30_40_30"], p["risk_parity_60d"], p["is_21_23"], p["oos_24_26"], p["stress_2x_r30"], p["gcsi_25_26"], p["scaled_30k_r30"]
        md.append(f"| **{p['name']}** | `{p['worst_tr_pct']:.1f}%` | `${nr['end_eq']:,.0f}` / `{nr['cagr_pct']:+.1f}%` / `{nr['max_dd_pct']:.1f}%` / `{nr['sharpe']:.2f}` | `${r30['end_eq']:,.0f}` / `{r30['cagr_pct']:+.1f}%` / `{r30['max_dd_pct']:.1f}%` / `{r30['calmar']:.2f}` / `{r30['sharpe']:.2f}` | `${rp['end_eq']:,.0f}` (`Cal {rp['calmar']:.2f}`) | `{is_['ret_pct']:+.0f}%` / `{oo_['ret_pct']:+.0f}%` | `${s2['end_eq']:,.0f}` | `${gs['end_eq']:,.0f}` (`Cal {gs['calmar']:.2f}`) | `${s30['end_eq']:,.0f}` (`Cal {s30['calmar']:.2f}`) |")

    md.extend(["", "### Đối chiếu lợi nhuận từng năm `2021 → 2026` (`Rebal 30/40/30` · `$3,541.37` LIVE)", "", "| Phương án | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |", "|---|---:|---:|---:|---:|---:|---:|"])
    for p in out["final_showdown"]:
        y = p["yearly_r30"]
        md.append(f"| **{p['name']}** | `{y.get('2021', 0):+.1f}%` | `{y.get('2022', 0):+.1f}%` | `{y.get('2023', 0):+.1f}%` | `{y.get('2024', 0):+.1f}%` | `{y.get('2025', 0):+.1f}%` | `{y.get('2026', 0):+.1f}%` |")

    with open(OUT_DIR / "stop_loss_round2.md", "w", encoding="utf-8") as f:
        f.write("\n".join(md))
    print("\nSaved permanent Round 2 stop-loss report to backend/benchmarks/stop_loss_round2.{md,json}")


if __name__ == "__main__":
    main()
