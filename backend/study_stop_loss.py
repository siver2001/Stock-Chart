"""
Deep Quant Study: Stop-Loss Architecture Optimization (V3.3 Exit Pro Baseline)
==============================================================================
Systematically tests BOTH LONG and SHORT stop-loss architectures across 6 full years
(2021-2026) on the exact deployed V3.3 Exit Pro LIVE baseline:
  - Gold & Silver 4h+1D : $1,250 LIVE (R2.5% x8 · ExtE20<=2.5 · DXY/TNX Shield)
  - Crypto Top-48 1D    : $1,520.39 LIVE (LongVol>=1.0 · SL2.5L/2.0S · Short TP4R+MFE60%@2.5R · R3/2.5 x2/1.5 Cap10%)
  - US Stocks Exness-104: $770.98 LIVE (Wilder ADX>=22 · ATR<=5% · Larry Williams Close>High[-1] · R3.0% x2)

Stop-Loss Families Tested (Zero Lookahead, Liquidation/HardSL Checked FIRST!):
  1. Partial Stop-Loss (Cut 50% early at Soft SL, keep 50% with wider Catastrophe Hard SL — exact 0.01 lot / Binance constraints)
  2. Anti-Stop-Hunt Close-Based Soft SL + Wider Server Catastrophe Hard SL (separate Sizing SL vs Hard SL!)
  3. Wait-for-Bounce Stop-Loss ("Đợi sóng hồi mới cắt": after Soft SL breach, place 1-2 bar bounce limit while Catastrophe Hard SL protects downside!)
  4. Stepping-Stone / Risk-Halving SL (slide SL from -1.0R -> -0.5R at +0.8R/+1.0R without choking winners at BE!)
  5. Structural / Price-Action SL (Swing Low/High LL(5/7/10), Entry-Bar Low/High, EMA50/MA200 Thesis Invalidation)
  6. Asymmetric LONG vs SHORT ATR SL Width Sweep (TR & MR separately!)
  7. Time-Tightening SL (gradually shrink SL on stale losing trades) & Post-SL Cooldown Tuning

Saves permanent reproducible outputs:
  - backend/benchmarks/stop_loss_study.md
  - backend/benchmarks/stop_loss_study.json
"""

from __future__ import annotations

import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

BACKEND_DIR = Path(__file__).resolve().parent
OUT_DIR = BACKEND_DIR / "benchmarks"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import bot_engine  # noqa: E402
import bot_mt5_bridge  # noqa: E402
import benchmark_strategies as bs  # noqa: E402
import study_entry_points as sep  # noqa: E402
import study_exit_points as sxp  # noqa: E402


# ---------------------------------------------------------------------------
# Extra Causal Structural SL Features (Swing Low/High LL5/7/10, HH5/7/10)
# ---------------------------------------------------------------------------
def enrich_sl_features(prepped: Dict[str, Dict[str, Any]]) -> None:
    for sym, d in prepped.items():
        h_s = pd.Series(d["h"])
        l_s = pd.Series(d["l"])
        for n in (5, 7, 10):
            d[f"ll{n}"] = l_s.rolling(n, min_periods=max(2, n - 2)).min().bfill().to_numpy(dtype=float)
            d[f"hh{n}"] = h_s.rolling(n, min_periods=max(2, n - 2)).max().bfill().to_numpy(dtype=float)


# ---------------------------------------------------------------------------
# 1. CRYPTO 1D STOP-LOSS SIMULATOR (Exact V3.3 Exit Pro Baseline!)
# ---------------------------------------------------------------------------
def sim_crypto_sl(
    prepped: Dict[str, Dict[str, Any]],
    btc_reg: Dict[int, Dict[str, Any]],
    btc_vol10: Dict[int, float],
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

    # V3.3 Sizing & Exit Constants
    long_risk, short_risk = 3.0, 2.5
    lev_major, lev_alt = 2.0, 1.5
    max_slots, max_short_slots, max_port_risk_pct = 5, 3, 10.0
    short_hard_tp_r = 4.0
    short_mfe_minr = 2.5
    short_mfe_keep = 0.60

    # --- Stop-Loss Levers (default = exact V3.3!) ---
    # A. ATR Sizing SL & Separate Catastrophe Hard SL (for Close-SL anti-stop-hunt!)
    sl_l_tr = float(cfg.get("sl_l_tr", 2.5))
    sl_l_mr = float(cfg.get("sl_l_mr", 2.5))
    sl_s_tr = float(cfg.get("sl_s_tr", 2.0))
    # If hard_sl_mult_* > 0: server Hard SL sits at hard_sl_mult_* * ATR, while close_sl sits at close_sl_mult_* * ATR!
    # Position sizing STILL uses sl_l_tr / sl_s_tr (or hard_sl if size_by_hard=True) for exact risk control!
    close_sl_l = float(cfg.get("close_sl_l", 0.0))
    hard_sl_l = float(cfg.get("hard_sl_l", 0.0))
    close_sl_s = float(cfg.get("close_sl_s", 0.0))
    hard_sl_s = float(cfg.get("hard_sl_s", 0.0))
    size_by_hard = bool(cfg.get("size_by_hard", False))
    apply_close_sl_to_mr = bool(cfg.get("apply_close_sl_to_mr", False))

    # B. Partial Stop-Loss (Cut psl_frac at psl_r_cut * sd, keep remainder at psl_hard_mult * ATR!)
    psl_r_l = float(cfg.get("psl_r_l", 0.0))       # e.g. 0.65 (cut 50% at -0.65R) or 1.0 (at -1.0R)
    psl_frac_l = float(cfg.get("psl_frac_l", 0.50))
    psl_hard_l = float(cfg.get("psl_hard_l", 3.5)) # remaining 50% sits at 3.5x ATR
    psl_r_s = float(cfg.get("psl_r_s", 0.0))
    psl_frac_s = float(cfg.get("psl_frac_s", 0.50))
    psl_hard_s = float(cfg.get("psl_hard_s", 3.0))
    psl_on_close = bool(cfg.get("psl_on_close", False))  # Trigger partial cut on bar close vs intrabar

    # C. Wait-for-Bounce Stop-Loss (After Close breaches Soft SL, wait up to bounce_ttl bars for bounce_atr recovery!)
    bounce_sl_l = float(cfg.get("bounce_sl_l", 0.0))  # Soft close trigger in ATR (e.g. 2.0)
    bounce_sl_s = float(cfg.get("bounce_sl_s", 0.0))
    bounce_hard_l = float(cfg.get("bounce_hard_l", 3.5))
    bounce_hard_s = float(cfg.get("bounce_hard_s", 3.0))
    bounce_rebound_atr = float(cfg.get("bounce_rebound_atr", 0.5))  # Limit bounce target = trigger_close +/- k*ATR
    bounce_ttl = int(cfg.get("bounce_ttl", 2))

    # D. Stepping-Stone / Risk-Halving SL (At +step_trig_r, slide SL from -1.0R up to -step_new_loss_r!)
    step_trig_l = float(cfg.get("step_trig_l", 0.0))        # e.g. 0.8 / 1.0
    step_new_loss_l = float(cfg.get("step_new_loss_l", 0.5))  # e.g. 0.5 -> SL moves to entry - 0.5*sd!
    step_trig_s = float(cfg.get("step_trig_s", 0.0))
    step_new_loss_s = float(cfg.get("step_new_loss_s", 0.5))

    # E. Structural Stops (Swing Low/High, Entry Bar Low/High, Early EMA50 Invalidation)
    struct_mode = str(cfg.get("struct_mode", ""))  # SWING_5 | SWING_7 | SWING_10 | ENTRY_BAR | EMA50_CUT
    struct_buf_atr = float(cfg.get("struct_buf_atr", 0.5))
    early_ema50_cut = bool(cfg.get("early_ema50_cut", False))  # Exit losing LONG TR if Close < EMA50 - 0.5*ATR (or SHORT > EMA50 + 0.5*ATR)

    # F. Time-Tightening SL & Post-SL Cooldown
    time_tight_days = int(cfg.get("time_tight_days", 0))      # After N days if still < +0.5R, tighten SL to time_tight_r * sd
    time_tight_r = float(cfg.get("time_tight_r", 0.5))
    cooldown_days = int(cfg.get("cooldown_days", 2))

    all_ts = sorted({int(t) for t in prepped["BTCUSDT"]["ts"] if sy <= bs._year_of(int(t)) <= ey})
    eq = float(cap)
    open_pos: Dict[str, Dict[str, Any]] = {}
    cd_until: Dict[str, int] = {}
    trades: List[Dict[str, Any]] = []
    deq: Dict[str, float] = {}
    liqs = 0
    worst_trade_pct = 0.0

    def _book_partial_cut(p: Dict[str, Any], frac: float, px: float) -> bool:
        nonlocal eq
        part_q = p["qty"] * frac
        rem_q = p["qty"] - part_q
        if part_q <= 0 or (part_q * px) < 10.0 or (rem_q * px) < 10.0:
            return False
        gross_p = ((px - p["entry"]) * part_q) if p["side"] == "LONG" else ((p["entry"] - px) * part_q)
        net_p = gross_p - abs(part_q * px) * fee_close
        eq = max(10.0, eq + net_p)
        p["realized_part"] += net_p
        p["qty"] = rem_q
        return True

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
            # 1. STRICTLY CHECK LIQUIDATION & CATASTROPHE HARD SL FIRST!
            if is_liq:
                ex = liq_px; rsn = "LIQUIDATION"; liqs += 1
            elif side == "LONG" and bl <= p["sl"]:
                ex = min(bo, p["sl"]); rsn = "HARD_SL"
            elif side == "SHORT" and bh >= p["sl"]:
                ex = max(bo, p["sl"]); rsn = "HARD_SL"

            # 2. Wait-for-Bounce Limit Exit (ONLY after surviving Catastrophe Hard SL!)
            if ex is None and p["bounce_px"] > 0:
                if side == "LONG" and bh >= p["bounce_px"]:
                    ex = max(bo, p["bounce_px"]); rsn = "BOUNCE_SL_FILL"; ex_fee_r = fee_maker
                elif side == "SHORT" and bl <= p["bounce_px"]:
                    ex = min(bo, p["bounce_px"]); rsn = "BOUNCE_SL_FILL"; ex_fee_r = fee_maker
                else:
                    p["bounce_ttl"] -= 1
                    if p["bounce_ttl"] <= 0:
                        ex = bc; rsn = "BOUNCE_SL_EXPIRED"

            # 3. Partial Stop-Loss Intrabar Trigger (ONLY after surviving Hard SL!)
            if ex is None and p["psl_px"] > 0 and not p["psl_done"] and not psl_on_close:
                hit_psl = (side == "LONG" and bl <= p["psl_px"]) or (side == "SHORT" and bh >= p["psl_px"])
                if hit_psl:
                    cut_px = min(bo, p["psl_px"]) if side == "LONG" else max(bo, p["psl_px"])
                    frac_u = psl_frac_l if side == "LONG" else psl_frac_s
                    if _book_partial_cut(p, frac_u, cut_px):
                        p["psl_done"] = True

            # 4. V3.3 SHORT Hard TP (+4.0R resting Limit Maker — checked AFTER SL!)
            if ex is None and side == "SHORT" and kind == "TR" and p["tp"] > 0 and bl <= p["tp"]:
                ex = min(bo, p["tp"]); rsn = "HARD_TP"; ex_fee_r = fee_maker

            # 5. Close-Based Soft SL / Partial Close SL / Bounce Trigger / Early Invalidation / Regular Exits
            if ex is None:
                # Close-based Partial SL
                if p["psl_px"] > 0 and not p["psl_done"] and psl_on_close:
                    if (side == "LONG" and bc <= p["psl_px"]) or (side == "SHORT" and bc >= p["psl_px"]):
                        frac_u = psl_frac_l if side == "LONG" else psl_frac_s
                        if _book_partial_cut(p, frac_u, bc):
                            p["psl_done"] = True

                # Close-based Soft SL (Anti-Stop-Hunt!)
                if p["close_sl"] > 0 and not p["be"]:
                    if (side == "LONG" and bc <= p["close_sl"]) or (side == "SHORT" and bc >= p["close_sl"]):
                        ex = bc; rsn = "CLOSE_SOFT_SL"

                # Bounce-Wait Soft SL Trigger (sets bounce limit for next 1..TTL bars!)
                if ex is None and p["bounce_trig"] > 0 and p["bounce_px"] <= 0 and not p["be"]:
                    if side == "LONG" and bc <= p["bounce_trig"]:
                        p["bounce_px"] = min(p["ie"], bc + bounce_rebound_atr * atr_v)
                        p["bounce_ttl"] = bounce_ttl
                    elif side == "SHORT" and bc >= p["bounce_trig"]:
                        p["bounce_px"] = max(p["ie"], bc - bounce_rebound_atr * atr_v)
                        p["bounce_ttl"] = bounce_ttl

            if ex is None and side == "LONG" and kind == "MR":
                if (idx > 0 and bc > d["c"][idx - 1]) or d["rsi2"][idx] > 75.0 or days_h >= 10.0:
                    ex = bc; rsn = "MR_EXIT"
            elif ex is None and side == "LONG" and kind == "TR":
                cur_r = (bc - p["ie"]) / max(p["sd"], 1e-9)
                if d["st"][idx] == -1:
                    ex = bc; rsn = "ST_FLIP"
                elif early_ema50_cut and bc < d["ema50"][idx] - 0.5 * atr_v and bc < p["entry"]:
                    ex = bc; rsn = "EARLY_EMA50_CUT"
                elif bc < d["ema50"][idx] and bc > p["entry"] and cur_r >= 0.3:
                    ex = bc; rsn = "PP_EMA50"
            elif ex is None and side == "SHORT" and kind == "TR":
                cur_r = (p["ie"] - bc) / max(p["sd"], 1e-9)
                if d["st"][idx] == 1:
                    ex = bc; rsn = "ST_FLIP"
                elif early_ema50_cut and bc > d["ema50"][idx] + 0.5 * atr_v and bc > p["entry"]:
                    ex = bc; rsn = "EARLY_EMA50_CUT"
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
                tot_pnl = net_rem + p["realized_part"]
                tr_pct = (tot_pnl / max(eq_before, 10.0)) * 100.0
                if tr_pct < worst_trade_pct:
                    worst_trade_pct = tr_pct
                trades.append({"sym": sym, "side": side, "kind": kind, "close_year": bs._year_of(t), "pnl_usd": tot_pnl, "reason": rsn})
                if rsn in ("HARD_SL", "CLOSE_SOFT_SL", "BOUNCE_SL_EXPIRED", "BOUNCE_SL_FILL", "LIQUIDATION", "EARLY_EMA50_CUT") and tot_pnl < 0 and cooldown_days > 0:
                    cd_until[sym] = t + cooldown_days * day_ms
                del open_pos[sym]
                closed_syms.add(sym)
                continue

            # 6. Causal Post-Bar SL Management (Stepping-Stone, BE, Pyramid, Trail, MFE Lock, Time-Tightening)
            if kind == "TR":
                # Stepping-Stone / Risk-Halving SL (at +step_trig, cut remaining SL risk in half without choking at BE!)
                if not p["be"] and not p["stepped"]:
                    if side == "LONG" and step_trig_l > 0 and bh >= p["ie"] + step_trig_l * p["sd"]:
                        s_sl = min(p["ie"] - step_new_loss_l * p["sd"], bc * 0.998)
                        if s_sl > p["sl"]:
                            p["sl"] = s_sl
                        p["stepped"] = True
                    elif side == "SHORT" and step_trig_s > 0 and bl <= p["ie"] - step_trig_s * p["sd"]:
                        s_sl = max(p["ie"] + step_new_loss_s * p["sd"], bc * 1.002)
                        if s_sl < p["sl"]:
                            p["sl"] = s_sl
                        p["stepped"] = True

                # Time-Tightening SL on stale trades
                if time_tight_days > 0 and not p["be"] and days_h >= time_tight_days:
                    if side == "LONG":
                        t_sl = min(p["ie"] - time_tight_r * p["sd"], bc * 0.998)
                        if t_sl > p["sl"]:
                            p["sl"] = t_sl
                    else:
                        t_sl = max(p["ie"] + time_tight_r * p["sd"], bc * 1.002)
                        if t_sl < p["sl"]:
                            p["sl"] = t_sl

                if not p["be"]:
                    if side == "LONG" and bh >= p["ie"] + 1.5 * p["sd"]:
                        p["sl"] = max(p["sl"], min(p["ie"] + 0.12 * p["sd"], bc * 0.998))
                        p["be"] = True
                    elif side == "SHORT" and bl <= p["ie"] - 1.5 * p["sd"]:
                        p["sl"] = min(p["sl"], max(p["ie"] - 0.12 * p["sd"], bc * 1.002))
                        p["be"] = True
                if p["be"] and not p["pyr"] and not p["psl_done"]:
                    if side == "LONG" and bh >= p["ie"] + 1.8 * p["sd"]:
                        ppx = max(bo, p["ie"] + 1.8 * p["sd"])
                        lev_p = lev_major if sym in ("BTCUSDT", "ETHUSDT") else lev_alt
                        add_q = min(p["iq"] * 0.5, ((eq / max_slots) * lev_p * 0.90) / max(ppx, 1e-9))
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
                        add_q = min(p["iq"] * 0.5, ((eq / max_slots) * lev_p * 0.90) / max(ppx, 1e-9))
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
                    if csl > p["sl"]:
                        p["sl"] = csl
                else:
                    p["best"] = min(p["best"], bl, bc)
                    csl = max(p["best"] + 3.5 * atr_v, bc * 1.002)
                    mfe_r = (p["ie"] - p["best"]) / max(p["sd"], 1e-9)
                    if mfe_r >= short_mfe_minr:
                        fsl = max(p["ie"] - (p["ie"] - p["best"]) * short_mfe_keep, bc * 1.002)
                        csl = min(csl, fsl)
                    if csl < p["sl"]:
                        p["sl"] = csl
            p["last"] = bc

        # Scan EXACT V3.3 Entry Pro Signals
        breg = btc_reg.get(t, {"is_bull": True, "st_dir": 1, "ann_vol": 0.50})
        btc_bull = bool(breg["is_bull"])
        btc_bear = (not btc_bull) and (int(breg["st_dir"]) == -1)
        eff_vol = max(breg["ann_vol"], btc_vol10.get(t, 0.50))
        vol_mult = max(0.45, 0.55 / eff_vol) if eff_vol > 0.55 else 1.0

        cands = []
        for sym, d in prepped.items():
            if sym in open_pos or sym in closed_syms:
                continue
            idx = d["ts_map"].get(t)
            if idx is None or idx < 150 or cd_until.get(sym, 0) > t:
                continue
            bh, bl, bc = d["h"][idx], d["l"][idx], d["c"][idx]
            atr_v = d["atr"][idx]
            e20, e50, e140 = d["ema20"][idx], d["ema50"][idx], d["ema140"][idx]
            st_now, st_prev = int(d["st"][idx]), int(d["st"][idx - 1])
            ker_ok = bool(d["ker10"][idx] >= 0.25)
            vr_v = float(d["vol_ratio"][idx])
            fv = float(d["f_3d"][idx])
            wk_bull = bool(bc > e140)
            btc_ok = True if sym in ("BTCUSDT", "ETHUSDT") else btc_bull
            ext_l = (bc - e50) / max(atr_v, 1e-9)
            low_atr_pts = max(0.0, min(50.0, 50.0 - (atr_v / max(bc, 1e-9)) * 500.0))

            def _calc_struct_sd(side_s: str, default_mult: float) -> float:
                base_sd = default_mult * atr_v
                if struct_mode in ("SWING_5", "SWING_7", "SWING_10"):
                    k = int(struct_mode.split("_")[1])
                    ref_px = (d[f"ll{k}"][idx] - struct_buf_atr * atr_v) if side_s == "LONG" else (d[f"hh{k}"][idx] + struct_buf_atr * atr_v)
                    raw_sd = (bc - ref_px) if side_s == "LONG" else (ref_px - bc)
                    # Clamp within [1.2*ATR, 4.0*ATR] so sizing stays disciplined
                    return float(max(1.2 * atr_v, min(4.0 * atr_v, raw_sd)))
                if struct_mode == "ENTRY_BAR":
                    ref_px = (bl - struct_buf_atr * atr_v) if side_s == "LONG" else (bh + struct_buf_atr * atr_v)
                    raw_sd = (bc - ref_px) if side_s == "LONG" else (ref_px - bc)
                    return float(max(1.2 * atr_v, min(3.5 * atr_v, raw_sd)))
                return base_sd

            if ker_ok and vr_v >= 1.0 and st_now == 1 and st_prev == -1 and bc > e50 and wk_bull and btc_ok and ext_l <= 3.5 and fv <= 0.0003:
                cands.append((105.0 + low_atr_pts, sym, "LONG", "TR", bc, _calc_struct_sd("LONG", sl_l_tr), atr_v, long_risk * vol_mult))
            elif sym in bluechips and bc > e50 and wk_bull and btc_ok and d["rsi2"][idx] < 12.0 and fv <= 0.0003:
                cands.append((min(99.9, 50.0 + low_atr_pts * 0.5 + (12.0 - d["rsi2"][idx])), sym, "LONG", "MR", bc, sl_l_mr * atr_v, atr_v, long_risk * vol_mult))
            elif ker_ok and btc_bear and bc < e50 and e50 < e140 and fv >= -0.0003:
                if st_now == -1 and st_prev == 1:
                    cands.append((105.0 + low_atr_pts, sym, "SHORT", "TR", bc, _calc_struct_sd("SHORT", sl_s_tr), atr_v, short_risk * vol_mult))
                elif st_now == -1 and bh >= e20 and bc < e20 and d["c"][idx - 1] >= d["ema20"][idx - 1]:
                    cands.append((102.0 + low_atr_pts, sym, "SHORT", "TR", bc, _calc_struct_sd("SHORT", sl_s_tr), atr_v, short_risk * vol_mult))

        cands.sort(key=lambda x: x[0], reverse=True)
        opened_today = 0
        for _, sym, side, kind, ep, sd_base, atr_v, eff_r in cands:
            if len(open_pos) >= max_slots or opened_today >= 2:
                break
            if kind == "MR" and sum(1 for op in open_pos.values() if op["kind"] == "MR") >= 2:
                continue
            if side == "SHORT" and sum(1 for op in open_pos.values() if op["side"] == "SHORT") >= max_short_slots:
                continue

            # Resolve Hard SL, Close SL, Partial SL, Bounce Trigger
            c_sl_px = 0.0
            psl_px = 0.0
            b_trig = 0.0
            hard_sd = sd_base
            allow_adv = (kind == "TR") or apply_close_sl_to_mr

            if allow_adv and side == "LONG":
                if close_sl_l > 0 and hard_sl_l > 0:
                    c_sl_px = ep - close_sl_l * atr_v
                    hard_sd = hard_sl_l * atr_v
                elif psl_r_l > 0:
                    psl_px = ep - psl_r_l * sd_base
                    hard_sd = psl_hard_l * atr_v
                elif bounce_sl_l > 0:
                    b_trig = ep - bounce_sl_l * atr_v
                    hard_sd = bounce_hard_l * atr_v
            elif allow_adv and side == "SHORT":
                if close_sl_s > 0 and hard_sl_s > 0:
                    c_sl_px = ep + close_sl_s * atr_v
                    hard_sd = hard_sl_s * atr_v
                elif psl_r_s > 0:
                    psl_px = ep + psl_r_s * sd_base
                    hard_sd = psl_hard_s * atr_v
                elif bounce_sl_s > 0:
                    b_trig = ep + bounce_sl_s * atr_v
                    hard_sd = bounce_hard_s * atr_v

            sizing_sd = hard_sd if size_by_hard else sd_base
            sizing_sl = (ep - sizing_sd) if side == "LONG" else (ep + sizing_sd)
            hard_sl_px = (ep - hard_sd) if side == "LONG" else (ep + hard_sd)
            if hard_sl_px <= 0 or sizing_sl <= 0:
                continue

            cur_open_r = sum(max(0.0, ((op["entry"] - op["sl"]) if op["side"] == "LONG" else (op["sl"] - op["entry"])) * op["qty"]) for op in open_pos.values() if op["side"] == side) / max(eq, 1e-9) * 100.0
            if cur_open_r + eff_r > max_port_risk_pct:
                continue
            lev = lev_major if sym in ("BTCUSDT", "ETHUSDT") else lev_alt
            ex_not = sum(abs(op["qty"] * op["last"]) for op in open_pos.values())
            avail_m = max(0.0, eq - sum(abs(op["qty"] * op["last"]) / op["lev"] for op in open_pos.values()))
            qty, notl, mrg, _ = bot_engine.compute_risk_sized_order(eq, ep, sizing_sl, eff_r, lev, max_slots, ex_not)
            min_not = 100.0 if sym in ("BTCUSDT", "ETHUSDT") else 20.0
            if notl < min_not:
                rq = min_not / ep
                if (sizing_sd * rq / max(eq, 1e-9)) * 100.0 <= min(eff_r * 1.35, 6.5) and (min_not / lev) <= avail_m * 0.92:
                    qty, notl, mrg = rq, min_not, min_not / lev
                else:
                    continue
            if mrg > avail_m * 0.92:
                mrg = avail_m * 0.90; notl = mrg * lev; qty = notl / ep
                if notl < min_not:
                    continue
            tp_px = max(0.0, ep - short_hard_tp_r * sd_base) if (side == "SHORT" and kind == "TR") else 0.0
            open_pos[sym] = {
                "sym": sym, "side": side, "kind": kind, "lev": lev, "entry": ep, "ie": ep, "qty": qty, "iq": qty,
                "sl": hard_sl_px, "sd": sd_base, "close_sl": c_sl_px, "psl_px": psl_px, "psl_done": False,
                "bounce_trig": b_trig, "bounce_px": 0.0, "bounce_ttl": 0, "tp": tp_px,
                "be": False, "stepped": False, "pyr": False, "realized_part": 0.0,
                "best": ep, "fee": notl * fee_open, "funding": 0.0, "open_ts": t, "last": ep,
            }
            opened_today += 1

        upnl = sum((((op["last"] - op["entry"]) if op["side"] == "LONG" else (op["entry"] - op["last"])) * op["qty"] - op["fee"] - op["funding"]) for op in open_pos.values())
        deq[bs._date_str(t)] = max(10.0, eq + upnl)

    return deq, trades, {"liqs": liqs, "worst_tr_pct": round(worst_trade_pct, 2), **sxp._side_pnl_breakdown(trades)}


# ---------------------------------------------------------------------------
# 2. GOLD & SILVER 4h+1D STOP-LOSS SIMULATOR (Exact V3.3 Baseline!)
# ---------------------------------------------------------------------------
def sim_gold_sl(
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
    eq = float(cap)
    open_pos: Dict[str, Dict[str, Any]] = {}
    cd_until: Dict[str, int] = {}
    trades: List[Dict[str, Any]] = []
    deq: Dict[str, float] = {}

    base_risk, max_lev, hawk_scale = 2.5, 8.0, 0.60

    # --- Stop-Loss Levers (default = exact V3.3!) ---
    sl_tr = float(cfg.get("sl_tr", 2.0))
    sl_mr_l = float(cfg.get("sl_mr_l", 2.5))
    sl_mr_s = float(cfg.get("sl_mr_s", 2.5))
    close_sl_tr = float(cfg.get("close_sl_tr", 0.0))
    hard_sl_tr = float(cfg.get("hard_sl_tr", 0.0))
    close_sl_mr = float(cfg.get("close_sl_mr", 0.0))
    hard_sl_mr = float(cfg.get("hard_sl_mr", 0.0))
    size_by_hard = bool(cfg.get("size_by_hard", False))
    psl_r_tr = float(cfg.get("psl_r_tr", 0.0))
    psl_hard_tr = float(cfg.get("psl_hard_tr", 3.2))
    bounce_sl_tr = float(cfg.get("bounce_sl_tr", 0.0))
    bounce_hard_tr = float(cfg.get("bounce_hard_tr", 3.2))
    bounce_rebound_atr = float(cfg.get("bounce_rebound_atr", 0.5))
    bounce_ttl = int(cfg.get("bounce_ttl", 3))
    step_trig = float(cfg.get("step_trig", 0.0))
    step_new_loss = float(cfg.get("step_new_loss", 0.5))
    struct_mode = str(cfg.get("struct_mode", ""))  # SWING_5 | SWING_10 | ENTRY_BAR
    struct_buf_atr = float(cfg.get("struct_buf_atr", 0.4))
    time_tight_days = float(cfg.get("time_tight_days", 0.0))
    time_tight_r = float(cfg.get("time_tight_r", 0.5))
    cooldown_bars = int(cfg.get("cooldown_bars", 2))

    worst_trade_pct = 0.0

    def _book_gold_partial_cut(sym: str, p: Dict[str, Any], frac: float, px: float) -> bool:
        nonlocal eq
        part_q = p["qty"] * frac
        if use_min_lot:
            spec = bot_mt5_bridge.get_mt5_contract_spec(sym, "GOLD")
            su = float(spec["lot_step"]) * float(spec["contract_size"])
            mu = float(spec["min_lot"]) * float(spec["contract_size"])
            part_q = math.floor((part_q + 1e-9) / su) * su
            rem_q = p["qty"] - part_q
            if part_q < mu - 1e-9 or rem_q < mu - 1e-9:
                return False
        else:
            rem_q = p["qty"] - part_q
            if part_q <= 0 or rem_q <= 0:
                return False
        gross_p = ((px - p["entry"]) * part_q) if p["side"] == "LONG" else ((p["entry"] - px) * part_q)
        net_p = gross_p - abs(part_q * px) * fee_side
        eq = max(10.0, eq + net_p)
        p["realized_part"] += net_p
        p["qty"] = rem_q
        return True

    for t in all_ts:
        closed_syms = set()
        for sym in list(open_pos.keys()):
            d = prepped[sym]; idx = d["ts_map"].get(t)
            if idx is None or idx < 65: continue
            p = open_pos[sym]; bo, bh, bl, bc = d["o"][idx], d["h"][idx], d["l"][idx], d["c"][idx]
            atr_v = d["atr"][idx]; side, kind = p["side"], p["kind"]
            days_h = (t - p["open_ts"]) / 86_400_000.0
            ex = None; rsn = None

            # 1. HARD SL FIRST!
            if side == "LONG" and bl <= p["sl"]:
                ex = min(bo, p["sl"]); rsn = "HARD_SL"
            elif side == "SHORT" and bh >= p["sl"]:
                ex = max(bo, p["sl"]); rsn = "HARD_SL"

            # 2. Bounce-Wait Limit Exit
            if ex is None and p["bounce_px"] > 0:
                if side == "LONG" and bh >= p["bounce_px"]:
                    ex = max(bo, p["bounce_px"]); rsn = "BOUNCE_SL_FILL"
                else:
                    p["bounce_ttl"] -= 1
                    if p["bounce_ttl"] <= 0:
                        ex = bc; rsn = "BOUNCE_SL_EXPIRED"

            # 3. Partial SL Cut
            if ex is None and p["psl_px"] > 0 and not p["psl_done"]:
                if side == "LONG" and bl <= p["psl_px"]:
                    if _book_gold_partial_cut(sym, p, 0.50, min(bo, p["psl_px"])):
                        p["psl_done"] = True

            # 4. Close-Based Soft SL / Bounce Trigger / Regular Signal Exits
            if ex is None and p["close_sl"] > 0 and not p["be"]:
                if (side == "LONG" and bc <= p["close_sl"]) or (side == "SHORT" and bc >= p["close_sl"]):
                    ex = bc; rsn = "CLOSE_SOFT_SL"
            if ex is None and p["bounce_trig"] > 0 and p["bounce_px"] <= 0 and not p["be"]:
                if side == "LONG" and bc <= p["bounce_trig"]:
                    p["bounce_px"] = min(p["ie"], bc + bounce_rebound_atr * atr_v)
                    p["bounce_ttl"] = bounce_ttl

            if ex is None:
                if side == "LONG" and kind == "TR" and d["htf_bear"][idx]:
                    ex = bc; rsn = "1D_BEAR"
                elif side == "LONG" and kind == "MR" and (bc > d["ema4"][idx] or d["rsi2"][idx] > 75.0 or days_h >= 3.0):
                    ex = bc; rsn = "MR_LONG_EXIT"
                elif side == "SHORT" and kind == "MR" and (bc < d["ema4"][idx] or d["rsi2"][idx] < 25.0 or days_h >= 3.0):
                    ex = bc; rsn = "MR_SHORT_EXIT"

            if ex is not None:
                eq_before = eq
                gross = ((ex - p["entry"]) * p["qty"]) if side == "LONG" else ((p["entry"] - ex) * p["qty"])
                net_rem = gross - p["fee"] - abs(p["qty"] * ex) * fee_side
                eq = max(10.0, eq + net_rem)
                tot_pnl = net_rem + p["realized_part"]
                tr_pct = (tot_pnl / max(eq_before, 10.0)) * 100.0
                if tr_pct < worst_trade_pct:
                    worst_trade_pct = tr_pct
                trades.append({"sym": sym, "side": side, "kind": kind, "close_year": bs._year_of(t), "pnl_usd": tot_pnl, "reason": rsn})
                if rsn in ("HARD_SL", "CLOSE_SOFT_SL", "BOUNCE_SL_EXPIRED", "BOUNCE_SL_FILL") and tot_pnl < 0 and cooldown_bars > 0:
                    cd_until[sym] = t + cooldown_bars * bar_ms
                del open_pos[sym]; closed_syms.add(sym); continue

            # 5. Causal Post-Bar SL Management
            if kind == "TR" and side == "LONG":
                p["best"] = max(p["best"], bh, bc)
                if not p["be"] and not p["stepped"] and step_trig > 0 and bh >= p["ie"] + step_trig * p["sd"]:
                    s_sl = min(p["ie"] - step_new_loss * p["sd"], bc * 0.998)
                    if s_sl > p["sl"]: p["sl"] = s_sl
                    p["stepped"] = True
                if not p["be"] and time_tight_days > 0 and days_h >= time_tight_days:
                    t_sl = min(p["ie"] - time_tight_r * p["sd"], bc * 0.998)
                    if t_sl > p["sl"]: p["sl"] = t_sl
                if not p["be"] and bh >= p["ie"] + 1.5 * p["sd"]:
                    p["sl"] = max(p["sl"], p["ie"] + 0.15 * p["sd"]); p["be"] = True
                if p["be"] and not p["pyr"] and not p["psl_done"] and bh >= p["ie"] + 2.0 * p["sd"]:
                    ppx = max(bo, p["ie"] + 2.0 * p["sd"])
                    tot_not = sum(abs(op["qty"] * op["last"]) for op in open_pos.values())
                    add_q = min(p["iq"] * 1.0, max(0.0, eq * max_lev * 1.05 - tot_not) / max(ppx, 1e-9))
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

        cands = []
        for sym, d in prepped.items():
            if sym in open_pos or sym in closed_syms: continue
            idx = d["ts_map"].get(t)
            if idx is None or idx < 65 or cd_until.get(sym, 0) > t: continue
            bh, bl, bc = d["h"][idx], d["l"][idx], d["c"][idx]
            atr_v = d["atr"][idx]; c5_now, c5_prev = int(d["c5_b"][idx]), int(d["c5_b"][idx - 1])
            lm = hawk_scale if (d.get("hawkish") is not None and d["hawkish"][idx]) else 1.0
            ext_e20_g = (bc - d["ema20"][idx]) / max(atr_v, 1e-9)
            if d["htf_bull"][idx] and d["wk_bull"][idx] and c5_now >= 4 and c5_prev < 4 and d["chop14"][idx] < 58.0 and ext_e20_g <= 2.5:
                sd_g = sl_tr * atr_v
                if struct_mode in ("SWING_5", "SWING_10"):
                    k = int(struct_mode.split("_")[1])
                    sd_g = float(max(1.2 * atr_v, min(3.5 * atr_v, bc - (d[f"ll{k}"][idx] - struct_buf_atr * atr_v))))
                elif struct_mode == "ENTRY_BAR":
                    sd_g = float(max(1.2 * atr_v, min(3.2 * atr_v, bc - (bl - struct_buf_atr * atr_v))))
                cands.append((100.0 + float(d["adx"][idx]), sym, "LONG", "TR", bc, sd_g, atr_v, base_risk, lm))
            elif d["htf_bull"][idx] and d["wk_bull"][idx] and d["rsi2"][idx] < 15.0 and d["crsi"][idx] < 22.0 and d["ibs"][idx] <= 0.30:
                cands.append((80.0 + (15.0 - d["rsi2"][idx]), sym, "LONG", "MR", bc, sl_mr_l * atr_v, atr_v, base_risk, lm))
            elif d["htf_bear"][idx] and d["wk_bear"][idx] and d["rsi2"][idx] > 88.0 and d["ibs"][idx] >= 0.70:
                cands.append((float(d["rsi2"][idx]), sym, "SHORT", "MR", bc, sl_mr_s * atr_v, atr_v, base_risk, 1.0))

        cands.sort(key=lambda x: x[0], reverse=True)
        for _, sym, side, kind, ep, sd_base, atr_v, eff_r, lm in cands:
            if sym in open_pos or len(open_pos) >= 2: continue
            c_sl_px = 0.0; psl_px = 0.0; b_trig = 0.0; hard_sd = sd_base
            if kind == "TR" and side == "LONG":
                if close_sl_tr > 0 and hard_sl_tr > 0:
                    c_sl_px = ep - close_sl_tr * atr_v; hard_sd = hard_sl_tr * atr_v
                elif psl_r_tr > 0:
                    psl_px = ep - psl_r_tr * sd_base; hard_sd = psl_hard_tr * atr_v
                elif bounce_sl_tr > 0:
                    b_trig = ep - bounce_sl_tr * atr_v; hard_sd = bounce_hard_tr * atr_v
            elif kind == "MR" and close_sl_mr > 0 and hard_sl_mr > 0:
                c_sl_px = (ep - close_sl_mr * atr_v) if side == "LONG" else (ep + close_sl_mr * atr_v)
                hard_sd = hard_sl_mr * atr_v

            sizing_sd = hard_sd if size_by_hard else sd_base
            sizing_sl = (ep - sizing_sd) if side == "LONG" else (ep + sizing_sd)
            hard_sl_px = (ep - hard_sd) if side == "LONG" else (ep + hard_sd)
            ex_not = sum(abs(op["qty"] * op["last"]) for op in open_pos.values())
            cur_r = sum(max(0.0, ((op["entry"] - op["sl"]) if op["side"] == "LONG" else (op["sl"] - op["entry"])) * op["qty"]) for op in open_pos.values())
            avail_m = max(0.0, eq - sum(abs(op["qty"] * op["last"]) / 20.0 for op in open_pos.values()))
            qty, notl, mrg, _ = bot_engine.compute_risk_sized_order(eq, ep, sizing_sl, eff_r, max_lev, 2, ex_not, vol_scale=lm)
            if use_min_lot:
                acct_s = {"mode": "LIVE", "exchange": "EXNESS_CFD", "mt5_bridge": {"configured": True}, "daily_max_loss_pct": 6.0, "max_slots": 2}
                ok_g, qty, notl, mrg, _ = bot_engine._apply_exchange_minimum_guard(
                    acct=acct_s, exec_mode="LIVE", sym=sym, strat_market="GOLD",
                    live_p=ep, sl_ref=sizing_sl, eq_now=eq, risk_pct=eff_r, max_lev=max_lev, usable_margin=avail_m * 0.92,
                    qty=qty, notional_usd=notl, margin_usd=mrg,
                    current_open_risk_pct=(cur_r / max(eq, 1e-9)) * 100.0, existing_notional=ex_not, daily_max_loss_pct=6.0,
                )
                if not ok_g: continue
            if qty <= 0: continue
            open_pos[sym] = {
                "sym": sym, "side": side, "kind": kind, "entry": ep, "ie": ep, "qty": qty, "iq": qty,
                "sl": hard_sl_px, "sd": sd_base, "close_sl": c_sl_px, "psl_px": psl_px, "psl_done": False,
                "bounce_trig": b_trig, "bounce_px": 0.0, "bounce_ttl": 0,
                "be": False, "stepped": False, "pyr": False, "realized_part": 0.0, "best": ep, "fee": notl * fee_side, "open_ts": t, "last": ep,
            }
        upnl = sum((((op["last"] - op["entry"]) if op["side"] == "LONG" else (op["entry"] - op["last"])) * op["qty"] - op["fee"]) for op in open_pos.values())
        deq[bs._date_str(t)] = max(10.0, eq + upnl)
    return deq, trades, {"worst_tr_pct": round(worst_trade_pct, 2), **sxp._side_pnl_breakdown(trades)}


# ---------------------------------------------------------------------------
# 3. US STOCKS 1D STOP-LOSS SIMULATOR (Exness 104 · Exact V3.3 PrevHigh Baseline!)
# ---------------------------------------------------------------------------
def sim_us_sl(
    prepped: Dict[str, Dict[str, Any]],
    spy_reg: Dict[int, Dict[str, Any]],
    cap: float,
    sy: int,
    ey: int,
    use_min_lot: bool = True,
    cfg: Optional[Dict[str, Any]] = None,
    fee_mult: float = 1.0,
) -> Tuple[Dict[str, float], List[Dict[str, Any]], Dict[str, Any]]:
    cfg = cfg or {}
    fee_side = 0.0001 * fee_mult
    max_slots, long_risk, max_lev = 5, 3.0, 2.0

    # --- Stop-Loss Levers (default = exact V3.3: sizing 2.5x, hard 4.5x, PrevHigh exit, cd 1d!) ---
    sizing_sl_atr = float(cfg.get("sizing_sl_atr", 2.5))
    hard_sl_atr = float(cfg.get("hard_sl_atr", 4.5))
    close_sl_atr = float(cfg.get("close_sl_atr", 0.0))      # Soft Close SL -> exit NEXT_OPEN!
    psl_atr = float(cfg.get("psl_atr", 0.0))                # Partial SL: cut 50% at -psl_atr (intrabar or close)
    psl_on_close = bool(cfg.get("psl_on_close", False))
    bounce_sl_atr = float(cfg.get("bounce_sl_atr", 0.0))    # After Close < entry - k*ATR, wait 1-2d for rebound limit!
    bounce_rebound_atr = float(cfg.get("bounce_rebound_atr", 0.5))
    bounce_ttl = int(cfg.get("bounce_ttl", 2))
    cut_below_ma200 = bool(cfg.get("cut_below_ma200", False))
    cut_below_ema50_atr = float(cfg.get("cut_below_ema50_atr", 0.0))  # Cut if Close < EMA50 - k*ATR
    time_tight_days = int(cfg.get("time_tight_days", 0))
    time_tight_atr = float(cfg.get("time_tight_atr", 2.5))
    step_trig_atr = float(cfg.get("step_trig_atr", 0.0))    # When High >= entry + k*ATR, move Hard SL up to entry - step_new_atr*ATR
    step_new_atr = float(cfg.get("step_new_atr", 2.0))
    cooldown_days = int(cfg.get("cooldown_days", 1))
    use_sma5_exit = bool(cfg.get("use_sma5_exit", False))   # Optional check alongside SMA5 too

    exness_skip_etfs = bot_engine._EXNESS_UNSUPPORTED_US_ETFS
    spy = prepped["SPY"]
    spy_dates = [(bs._date_str(int(t)), int(t)) for t in spy["ts"] if sy <= bs._year_of(int(t)) <= ey]
    eq = float(cap); open_pos = {}; cd_idx = {}; p_in = []; p_out = {}; p_part_cut = {}
    trades = []; deq = {}; worst_trade_pct = 0.0

    def _book_us_partial_cut(sym: str, p: Dict[str, Any], px: float) -> bool:
        nonlocal eq
        part_q = p["qty"] * 0.50
        if use_min_lot:
            part_q = math.floor(part_q + 1e-9)
            rem_q = p["qty"] - part_q
            if part_q < 1.0 - 1e-9 or rem_q < 1.0 - 1e-9:
                return False
        else:
            rem_q = p["qty"] - part_q
            if part_q <= 0 or rem_q <= 0:
                return False
        net_p = (px - p["entry"]) * part_q - abs(part_q * px) * fee_side
        eq = max(10.0, eq + net_p)
        p["realized_part"] += net_p
        p["qty"] = rem_q
        return True

    def _is_win_exit(d, idx, bc) -> bool:
        if use_sma5_exit:
            return bool(bc > d["sma5"][idx])
        return bool(idx > 0 and bc > d["h"][idx - 1])

    for day_i, (dstr, t) in enumerate(spy_dates):
        # 1. Process NEXT_OPEN exits & close-triggered partial cuts
        for sym, rsn in list(p_out.items()):
            if sym not in open_pos: continue
            d = prepped[sym]; idx = d["date_map"].get(dstr)
            if idx is None: continue
            p = open_pos[sym]; ex = d["o"][idx]; eq_b = eq
            net_rem = (ex - p["entry"]) * p["qty"] - p["fee"] - abs(p["qty"] * ex) * fee_side
            eq = max(10.0, eq + net_rem); tot = net_rem + p["realized_part"]
            worst_trade_pct = min(worst_trade_pct, (tot / max(eq_b, 10.0)) * 100.0)
            trades.append({"sym": sym, "side": "LONG", "kind": "MR", "close_year": bs._year_of(t), "pnl_usd": tot, "reason": rsn})
            if tot < 0 and cooldown_days > 0 and "SL" in rsn:
                cd_idx[sym] = day_i + cooldown_days
            del open_pos[sym]
        p_out.clear()

        for sym in list(p_part_cut.keys()):
            if sym not in open_pos: continue
            d = prepped[sym]; idx = d["date_map"].get(dstr)
            if idx is None: continue
            p = open_pos[sym]; bo = d["o"][idx]
            if _book_us_partial_cut(sym, p, bo):
                p["psl_done"] = True
        p_part_cut.clear()

        # 2. Process NEXT_OPEN entries
        p_in.sort(key=lambda x: x["score"], reverse=True)
        opened_today = set()
        for po in p_in:
            sym = po["sym"]
            if sym in open_pos or len(open_pos) >= max_slots: continue
            d = prepped[sym]; idx = d["date_map"].get(dstr)
            if idx is None: continue
            bo, bh, bl, bc = d["o"][idx], d["h"][idx], d["l"][idx], d["c"][idx]
            if bo <= 0 or po["sig_c"] <= 0: continue
            gap = (bo / po["sig_c"]) - 1.0
            if gap < -0.05 or gap > 0.01: continue
            ssl = round(bo - sizing_sl_atr * po["sig_atr"], 2)
            hsl = round(bo - hard_sl_atr * po["sig_atr"], 2)
            if ssl <= 0 or hsl <= 0: continue
            ex_not = sum(abs(o["qty"] * o["last"]) for o in open_pos.values())
            cur_r = sum(max(0.0, (o["entry"] - o["ssl"]) * o["qty"]) for o in open_pos.values())
            avail_m = max(0.0, eq - ex_not / 5.0)
            qty, notl, mrg, _ = bot_engine.compute_risk_sized_order(eq, bo, ssl, po["eff_r"], max_lev, max_slots, ex_not)
            if use_min_lot:
                acct_s = {"mode": "LIVE", "exchange": "EXNESS_CFD", "mt5_bridge": {"configured": True}, "daily_max_loss_pct": 6.0, "max_slots": max_slots}
                ok_g, qty, notl, mrg, _ = bot_engine._apply_exchange_minimum_guard(
                    acct=acct_s, exec_mode="LIVE", sym=sym, strat_market="US_STOCK", live_p=bo, sl_ref=ssl, eq_now=eq, risk_pct=po["eff_r"], max_lev=max_lev, usable_margin=avail_m * 0.92,
                    qty=qty, notional_usd=notl, margin_usd=mrg, current_open_risk_pct=(cur_r / max(eq, 1e-9)) * 100.0, existing_notional=ex_not, daily_max_loss_pct=6.0,
                )
                if not ok_g: continue
            if qty <= 0: continue
            open_pos[sym] = {
                "sym": sym, "entry": bo, "ie": bo, "qty": qty, "ssl": ssl, "hsl": hsl, "sig_atr": po["sig_atr"],
                "csl": (bo - close_sl_atr * po["sig_atr"]) if close_sl_atr > 0 else 0.0,
                "psl_px": (bo - psl_atr * po["sig_atr"]) if psl_atr > 0 else 0.0, "psl_done": False,
                "bounce_trig": (bo - bounce_sl_atr * po["sig_atr"]) if bounce_sl_atr > 0 else 0.0, "bounce_px": 0.0, "bounce_ttl": 0,
                "stepped": False, "realized_part": 0.0, "fee": notl * fee_side, "open_ts": t, "last": bc,
            }
            opened_today.add(sym)
            if bl <= hsl:
                eq_b = eq; net = (hsl - bo) * qty - open_pos[sym]["fee"] - abs(qty * hsl) * fee_side
                eq = max(10.0, eq + net); worst_trade_pct = min(worst_trade_pct, (net / max(eq_b, 10.0)) * 100.0)
                trades.append({"sym": sym, "side": "LONG", "kind": "MR", "close_year": bs._year_of(t), "pnl_usd": net, "reason": "SAME_BAR_SL"})
                if cooldown_days > 0: cd_idx[sym] = day_i + cooldown_days
                del open_pos[sym]; continue
            if _is_win_exit(d, idx, bc):
                p_out[sym] = "MR_EXIT"
        p_in = []

        # 3. Manage existing open positions
        for sym in list(open_pos.keys()):
            if sym in opened_today: continue
            d = prepped[sym]; idx = d["date_map"].get(dstr)
            if idx is None: continue
            p = open_pos[sym]; bo, bh, bl, bc = d["o"][idx], d["h"][idx], d["l"][idx], d["c"][idx]
            days_h = (t - p["open_ts"]) / 86_400_000.0

            # 1. HARD SL FIRST!
            if bl <= p["hsl"]:
                ex = min(bo, p["hsl"]); eq_b = eq
                net_rem = (ex - p["entry"]) * p["qty"] - p["fee"] - abs(p["qty"] * ex) * fee_side
                eq = max(10.0, eq + net_rem); tot = net_rem + p["realized_part"]
                worst_trade_pct = min(worst_trade_pct, (tot / max(eq_b, 10.0)) * 100.0)
                trades.append({"sym": sym, "side": "LONG", "kind": "MR", "close_year": bs._year_of(t), "pnl_usd": tot, "reason": "HARD_SL"})
                if tot < 0 and cooldown_days > 0: cd_idx[sym] = day_i + cooldown_days
                del open_pos[sym]; continue

            # 2. Bounce-Wait Limit Exit
            if p["bounce_px"] > 0:
                if bh >= p["bounce_px"]:
                    ex = max(bo, p["bounce_px"]); eq_b = eq
                    net_rem = (ex - p["entry"]) * p["qty"] - p["fee"] - abs(p["qty"] * ex) * fee_side
                    eq = max(10.0, eq + net_rem); tot = net_rem + p["realized_part"]
                    worst_trade_pct = min(worst_trade_pct, (tot / max(eq_b, 10.0)) * 100.0)
                    trades.append({"sym": sym, "side": "LONG", "kind": "MR", "close_year": bs._year_of(t), "pnl_usd": tot, "reason": "BOUNCE_SL_FILL"})
                    del open_pos[sym]; continue
                else:
                    p["bounce_ttl"] -= 1
                    if p["bounce_ttl"] <= 0:
                        p_out[sym] = "BOUNCE_SL_EXPIRED"
                        p["last"] = bc; continue

            # 3. Intrabar Partial SL Cut
            if p["psl_px"] > 0 and not p["psl_done"] and not psl_on_close and bl <= p["psl_px"]:
                if _book_us_partial_cut(sym, p, min(bo, p["psl_px"])):
                    p["psl_done"] = True

            p["last"] = bc
            # 4. End-of-day Exits & Soft SL (executed NEXT_OPEN!)
            if _is_win_exit(d, idx, bc):
                p_out[sym] = "MR_EXIT"
            elif p["csl"] > 0 and bc <= p["csl"]:
                p_out[sym] = "CLOSE_SOFT_SL"
            elif p["psl_px"] > 0 and not p["psl_done"] and psl_on_close and bc <= p["psl_px"]:
                p_part_cut[sym] = True
            elif p["bounce_trig"] > 0 and p["bounce_px"] <= 0 and bc <= p["bounce_trig"]:
                p["bounce_px"] = min(p["ie"], bc + bounce_rebound_atr * p["sig_atr"])
                p["bounce_ttl"] = bounce_ttl
            elif cut_below_ma200 and np.isfinite(d["ma200"][idx]) and bc < d["ma200"][idx]:
                p_out[sym] = "SL_MA200_BREAK"
            elif cut_below_ema50_atr > 0 and bc < d["ema50"][idx] - cut_below_ema50_atr * p["sig_atr"]:
                p_out[sym] = "SL_EMA50_BREAK"
            elif days_h >= 16.0:
                p_out[sym] = "TIME_EXIT"

            # 5. Causal Post-Bar SL Tightening (Stepping-Stone / Time-Tightening)
            if step_trig_atr > 0 and not p["stepped"] and bh >= p["ie"] + step_trig_atr * p["sig_atr"]:
                p["hsl"] = max(p["hsl"], min(p["ie"] - step_new_atr * p["sig_atr"], bc * 0.998))
                p["stepped"] = True
            if time_tight_days > 0 and days_h >= time_tight_days:
                p["hsl"] = max(p["hsl"], min(p["ie"] - time_tight_atr * p["sig_atr"], bc * 0.998))

        # 4. Scan EXACT V3.3 Entry Signals (Wilder ADX >= 22, ATR <= 5%)
        sreg = spy_reg.get(t, {"is_bull": False, "ema50_up": True, "ann_vol_20": 0.14})
        svol = float(sreg["ann_vol_20"]); vol_mult = min(1.0, max(0.45, 0.16 / svol)) if svol > 0.16 else 1.0
        if sreg["is_bull"] and sreg["ema50_up"]:
            for sym, d in prepped.items():
                if sym == "SPY" or sym in exness_skip_etfs or sym in open_pos or cd_idx.get(sym, -1) >= day_i: continue
                idx = d["date_map"].get(dstr)
                if idx is None or idx < 205: continue
                bc, m2 = d["c"][idx], d["ma200"][idx]
                if not np.isfinite(m2) or bc <= m2 or d["ema50"][idx] <= m2 or bc <= d["ema50"][idx]: continue
                if d["rsi2"][idx] < 20.0 and d["crsi"][idx] < 18.0 and d["cmf"][idx] > 0.0 and d["adx"][idx] >= 22.0 and d["atr_pct"][idx] <= 0.050:
                    h252 = d["h252"][idx] if np.isfinite(d["h252"][idx]) and d["h252"][idx] > 0 else bc
                    p_in.append({"score": 100.0 + max(0.0, min(1.0, bc / h252)) * 50.0, "sym": sym, "sig_c": bc, "sig_atr": d["atr"][idx], "eff_r": long_risk * vol_mult})
        upnl = sum(((o["last"] - o["entry"]) * o["qty"] - o["fee"]) for o in open_pos.values())
        deq[dstr] = max(10.0, eq + upnl)
    return deq, trades, {"worst_tr_pct": round(worst_trade_pct, 2)}


# ---------------------------------------------------------------------------
# MAIN ROUND-1 STOP-LOSS STUDY (~125+ EXPERIMENTS)
# ---------------------------------------------------------------------------
def main() -> None:
    gd, cd, ud = bs.ensure_market_cache(bs.DEFAULT_CACHE_DIR, refresh=False)
    md, fd = bs.ensure_v3_aux_cache(bs.DEFAULT_CACHE_DIR, list(cd["symbols"].keys()), refresh=False)

    print("[Prep] Loading 6Y market data & enriching causal V3.3 + structural SL features...")
    paxg = {"XAUUSD": bs.prepare_gold_symbol("XAUUSD", gd["PAXG_4h"], gd["PAXG_1D"], macro_data=md)}
    sep._enrich_gold(paxg, {"XAUUSD": gd["PAXG_4h"]}, {"XAUUSD": gd["PAXG_1D"]})
    sxp.enrich_exit_features(paxg); enrich_sl_features(paxg)

    gcsi = {
        "XAUUSD": bs.prepare_gold_symbol("XAUUSD", gd["XAUUSD_4h"], gd["XAUUSD_1D"], macro_data=md),
        "XAGUSD": bs.prepare_gold_symbol("XAGUSD", gd["XAGUSD_4h"], gd["XAGUSD_1D"], macro_data=md),
    }
    sep._enrich_gold(gcsi, {"XAUUSD": gd["XAUUSD_4h"], "XAGUSD": gd["XAGUSD_4h"]}, {"XAUUSD": gd["XAUUSD_1D"], "XAGUSD": gd["XAGUSD_1D"]})
    sxp.enrich_exit_features(gcsi); enrich_sl_features(gcsi)

    crypto_prep, btc_reg, btc_vol10 = bs.prepare_crypto_universe(cd["symbols"], funding_data=fd)
    sep._enrich_crypto(crypto_prep, cd["symbols"]); sxp.enrich_exit_features(crypto_prep); enrich_sl_features(crypto_prep)

    us_prep, spy_reg = bs.prepare_us_universe(ud["symbols"])
    sep._enrich_us(us_prep, ud["symbols"]); sxp.enrich_exit_features(us_prep); enrich_sl_features(us_prep)

    out: Dict[str, Any] = {
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "baseline": "V3.3 Exit Pro (Gold Ext<=2.5 · Crypto LongVol>=1 + Short TP4R/MFE60% · US ADX>=22 ATR<=5% PrevHigh)",
        "crypto_sl": [],
        "gold_sl": [],
        "us_sl": [],
    }

    # =========================================================================
    # 1. CRYPTO 1D STOP-LOSS STUDY ($1,520.39 LIVE · BOTH LONG & SHORT)
    # =========================================================================
    print("\n=== 1. CRYPTO 1D STOP-LOSS STUDY ($1,520.39 LIVE · V3.3 BASE) ===")
    crypto_tests = [
        ("C_V33_BASE (Current: L2.5 / MR2.5 / S2.0 Hard)", {}),
        # A. Asymmetric ATR SL Width Sweep (LONG TR, LONG MR, SHORT TR)
        ("C_SL_L_1.8 (Long TR SL 1.8x ATR)", {"sl_l_tr": 1.8}),
        ("C_SL_L_2.0 (Long TR SL 2.0x ATR)", {"sl_l_tr": 2.0}),
        ("C_SL_L_2.25 (Long TR SL 2.25x ATR)", {"sl_l_tr": 2.25}),
        ("C_SL_L_3.0 (Long TR SL 3.0x ATR)", {"sl_l_tr": 3.0}),
        ("C_SL_L_3.5 (Long TR SL 3.5x ATR)", {"sl_l_tr": 3.5}),
        ("C_SL_MR_2.0 (Long MR SL 2.0x ATR)", {"sl_l_mr": 2.0}),
        ("C_SL_MR_3.0 (Long MR SL 3.0x ATR)", {"sl_l_mr": 3.0}),
        ("C_SL_MR_3.5 (Long MR SL 3.5x ATR)", {"sl_l_mr": 3.5}),
        ("C_SL_S_1.5 (Short TR SL 1.5x ATR)", {"sl_s_tr": 1.5}),
        ("C_SL_S_1.75 (Short TR SL 1.75x ATR)", {"sl_s_tr": 1.75}),
        ("C_SL_S_2.25 (Short TR SL 2.25x ATR)", {"sl_s_tr": 2.25}),
        ("C_SL_S_2.5 (Short TR SL 2.5x ATR)", {"sl_s_tr": 2.5}),
        # B. Anti-Stop-Hunt Close-Based Soft SL + Wider Server Catastrophe Hard SL
        ("C_CLOSE_SL_BOTH_A (L:2.2C/3.5H · S:1.8C/3.0H)", {"close_sl_l": 2.2, "hard_sl_l": 3.5, "close_sl_s": 1.8, "hard_sl_s": 3.0}),
        ("C_CLOSE_SL_BOTH_B (L:2.5C/4.0H · S:2.0C/3.2H)", {"close_sl_l": 2.5, "hard_sl_l": 4.0, "close_sl_s": 2.0, "hard_sl_s": 3.2}),
        ("C_CLOSE_SL_BOTH_B_SIZED (Size by HardSL!)", {"close_sl_l": 2.5, "hard_sl_l": 4.0, "close_sl_s": 2.0, "hard_sl_s": 3.2, "size_by_hard": True}),
        ("C_CLOSE_SL_LONG_ONLY (L:2.5C/4.0H)", {"close_sl_l": 2.5, "hard_sl_l": 4.0}),
        ("C_CLOSE_SL_LONG_TIGHT (L:2.0C/3.5H)", {"close_sl_l": 2.0, "hard_sl_l": 3.5}),
        ("C_CLOSE_SL_SHORT_ONLY (S:2.0C/3.2H)", {"close_sl_s": 2.0, "hard_sl_s": 3.2}),
        ("C_CLOSE_SL_SHORT_TIGHT (S:1.6C/2.8H)", {"close_sl_s": 1.6, "hard_sl_s": 2.8}),
        ("C_CLOSE_SL_ALL_INC_MR (L/MR:2.5C/4H · S:2C/3.2H)", {"close_sl_l": 2.5, "hard_sl_l": 4.0, "close_sl_s": 2.0, "hard_sl_s": 3.2, "apply_close_sl_to_mr": True}),
        # C. Partial Stop-Loss ("Cắt lỗ từng phần" — 50% early + 50% wider Hard SL!)
        ("C_PART_SL_BOTH_65R (Cut 50%@-0.65R, 50%@3.5/3H)", {"psl_r_l": 0.65, "psl_hard_l": 3.5, "psl_r_s": 0.65, "psl_hard_s": 3.0}),
        ("C_PART_SL_BOTH_80R (Cut 50%@-0.80R, 50%@3.5/3H)", {"psl_r_l": 0.80, "psl_hard_l": 3.5, "psl_r_s": 0.80, "psl_hard_s": 3.0}),
        ("C_PART_SL_BOTH_100R (Cut 50%@-1.0R, 50%@4/3.2H)", {"psl_r_l": 1.00, "psl_hard_l": 4.0, "psl_r_s": 1.00, "psl_hard_s": 3.2}),
        ("C_PART_SL_CLOSE_80R (Cut 50% Close@-0.8R, 50%@3.5H)", {"psl_r_l": 0.80, "psl_hard_l": 3.5, "psl_r_s": 0.80, "psl_hard_s": 3.0, "psl_on_close": True}),
        ("C_PART_SL_LONG_ONLY (L:50%@-0.8R + 50%@3.5H)", {"psl_r_l": 0.80, "psl_hard_l": 3.5}),
        ("C_PART_SL_SHORT_ONLY (S:50%@-0.8R + 50%@3.0H)", {"psl_r_s": 0.80, "psl_hard_s": 3.0}),
        # D. Wait-for-Bounce Stop-Loss ("Đợi sóng hồi mới cắt"!)
        ("C_BOUNCE_SL_BOTH_2D (Soft 2.2L/1.8S -> Rebound 0.5ATR 2d)", {"bounce_sl_l": 2.2, "bounce_hard_l": 3.8, "bounce_sl_s": 1.8, "bounce_hard_s": 3.2, "bounce_rebound_atr": 0.5, "bounce_ttl": 2}),
        ("C_BOUNCE_SL_BOTH_1D (Soft 2.2L/1.8S -> Rebound 0.4ATR 1d)", {"bounce_sl_l": 2.2, "bounce_hard_l": 3.8, "bounce_sl_s": 1.8, "bounce_hard_s": 3.2, "bounce_rebound_atr": 0.4, "bounce_ttl": 1}),
        ("C_BOUNCE_SL_BOTH_3D (Soft 2.0L/1.6S -> Rebound 0.6ATR 3d)", {"bounce_sl_l": 2.0, "bounce_hard_l": 3.8, "bounce_sl_s": 1.6, "bounce_hard_s": 3.2, "bounce_rebound_atr": 0.6, "bounce_ttl": 3}),
        ("C_BOUNCE_SL_LONG_ONLY (L Soft 2.2 -> Rebound 0.5ATR 2d)", {"bounce_sl_l": 2.2, "bounce_hard_l": 3.8, "bounce_rebound_atr": 0.5, "bounce_ttl": 2}),
        ("C_BOUNCE_SL_SHORT_ONLY (S Soft 1.8 -> Rebound 0.5ATR 2d)", {"bounce_sl_s": 1.8, "bounce_hard_s": 3.2, "bounce_rebound_atr": 0.5, "bounce_ttl": 2}),
        # E. Stepping-Stone / Risk-Halving SL (Cut risk in HALF at +0.8R/+1.0R without choking at BE!)
        ("C_STEP_SL_BOTH_08R_50% (At +0.8R -> SL -0.5R)", {"step_trig_l": 0.8, "step_new_loss_l": 0.5, "step_trig_s": 0.8, "step_new_loss_s": 0.5}),
        ("C_STEP_SL_BOTH_10R_50% (At +1.0R -> SL -0.5R)", {"step_trig_l": 1.0, "step_new_loss_l": 0.5, "step_trig_s": 1.0, "step_new_loss_s": 0.5}),
        ("C_STEP_SL_BOTH_10R_35% (At +1.0R -> SL -0.35R)", {"step_trig_l": 1.0, "step_new_loss_l": 0.35, "step_trig_s": 1.0, "step_new_loss_s": 0.35}),
        ("C_STEP_SL_LONG_10R_50% (Long-only +1.0R -> -0.5R)", {"step_trig_l": 1.0, "step_new_loss_l": 0.5}),
        ("C_STEP_SL_SHORT_08R_50% (Short-only +0.8R -> -0.5R)", {"step_trig_s": 0.8, "step_new_loss_s": 0.5}),
        # F. Structural Stops & Early Invalidation
        ("C_STRUCT_SWING5 (LL5/HH5 ± 0.5x ATR)", {"struct_mode": "SWING_5", "struct_buf_atr": 0.5}),
        ("C_STRUCT_SWING7 (LL7/HH7 ± 0.5x ATR)", {"struct_mode": "SWING_7", "struct_buf_atr": 0.5}),
        ("C_STRUCT_SWING10 (LL10/HH10 ± 0.5x ATR)", {"struct_mode": "SWING_10", "struct_buf_atr": 0.5}),
        ("C_STRUCT_ENTRY_BAR (Entry Bar Low/High ± 0.5x ATR)", {"struct_mode": "ENTRY_BAR", "struct_buf_atr": 0.5}),
        ("C_EARLY_EMA50_CUT (Exit losing TR >0.5ATR past EMA50)", {"early_ema50_cut": True}),
        # G. Time-Tightening SL & Post-SL Cooldown
        ("C_TIME_TIGHT_7D_50% (After 7d tighten SL -> -0.5R)", {"time_tight_days": 7, "time_tight_r": 0.5}),
        ("C_TIME_TIGHT_10D_50% (After 10d tighten SL -> -0.5R)", {"time_tight_days": 10, "time_tight_r": 0.5}),
        ("C_CD_0D (Post-SL Cooldown 0 days)", {"cooldown_days": 0}),
        ("C_CD_1D (Post-SL Cooldown 1 day)", {"cooldown_days": 1}),
        ("C_CD_4D (Post-SL Cooldown 4 days)", {"cooldown_days": 4}),
        ("C_CD_6D (Post-SL Cooldown 6 days)", {"cooldown_days": 6}),
    ]
    for nm, cfg in crypto_tests:
        d, tr, dg = sim_crypto_sl(crypto_prep, btc_reg, btc_vol10, 1520.39, 2021, 2026, cfg)
        m = bs.summarize_curve(1520.39, d, tr, None, 365.0)
        di, ti, _ = sim_crypto_sl(crypto_prep, btc_reg, btc_vol10, 1520.39, 2021, 2023, cfg)
        mi = bs.summarize_curve(1520.39, di, ti, None, 365.0)
        do, to, _ = sim_crypto_sl(crypto_prep, btc_reg, btc_vol10, 1520.39, 2024, 2026, cfg)
        mo = bs.summarize_curve(1520.39, do, to, None, 365.0)
        rec = {
            "name": nm, "cfg": cfg, **m, "liqs": dg["liqs"], "worst_tr_pct": dg["worst_tr_pct"],
            "long_pnl": dg["long"]["pnl"], "short_pnl": dg["short"]["pnl"],
            "is_ret": mi["ret_pct"], "oos_ret": mo["ret_pct"],
        }
        out["crypto_sl"].append(rec)
        print(f"  {nm:51s} | WR{m['wr_pct']:4.1f}% PF{m['pf']:4.2f} | CAGR{m['cagr_pct']:+6.1f}% DD{m['max_dd_pct']:5.1f}% Cal{m['calmar']:4.2f} Sh{m['sharpe']:4.2f} | MaxL{dg['worst_tr_pct']:5.1f}% | IS{mi['ret_pct']:+5.0f}% OOS{mo['ret_pct']:+5.0f}% | Liq={dg['liqs']}")

    # =========================================================================
    # 2. GOLD & SILVER 4h+1D STOP-LOSS STUDY (PAXG $1.25k, $10k & GC+SI)
    # =========================================================================
    print("\n=== 2. GOLD & SILVER 4h+1D STOP-LOSS STUDY (V3.3 BASE) ===")
    gold_tests = [
        ("G_V33_BASE (Current: TR 2.0x / MR 2.5x Hard)", {}),
        # A. ATR SL Width Sweep (TR & MR)
        ("G_SL_TR_1.5 (TR SL 1.5x ATR)", {"sl_tr": 1.5}),
        ("G_SL_TR_1.75 (TR SL 1.75x ATR)", {"sl_tr": 1.75}),
        ("G_SL_TR_2.25 (TR SL 2.25x ATR)", {"sl_tr": 2.25}),
        ("G_SL_TR_2.5 (TR SL 2.5x ATR)", {"sl_tr": 2.5}),
        ("G_SL_TR_3.0 (TR SL 3.0x ATR)", {"sl_tr": 3.0}),
        ("G_SL_MR_2.0 (MR SL 2.0x ATR)", {"sl_mr_l": 2.0, "sl_mr_s": 2.0}),
        ("G_SL_MR_3.0 (MR SL 3.0x ATR)", {"sl_mr_l": 3.0, "sl_mr_s": 3.0}),
        ("G_SL_MR_3.5 (MR SL 3.5x ATR)", {"sl_mr_l": 3.5, "sl_mr_s": 3.5}),
        ("G_SL_MR_4.0 (MR SL 4.0x ATR)", {"sl_mr_l": 4.0, "sl_mr_s": 4.0}),
        # B. Anti-Stop-Hunt Close-Based Soft SL + Wider Hard SL
        ("G_CLOSE_TR_18_30 (TR 1.8C / 3.0H)", {"close_sl_tr": 1.8, "hard_sl_tr": 3.0}),
        ("G_CLOSE_TR_20_32 (TR 2.0C / 3.2H)", {"close_sl_tr": 2.0, "hard_sl_tr": 3.2}),
        ("G_CLOSE_TR_20_35 (TR 2.0C / 3.5H)", {"close_sl_tr": 2.0, "hard_sl_tr": 3.5}),
        ("G_CLOSE_TR_20_35_SIZED (Size by HardSL 3.5x)", {"close_sl_tr": 2.0, "hard_sl_tr": 3.5, "size_by_hard": True}),
        ("G_CLOSE_MR_25_40 (MR 2.5C / 4.0H)", {"close_sl_mr": 2.5, "hard_sl_mr": 4.0}),
        ("G_CLOSE_ALL (TR 2C/3.2H + MR 2.5C/4H)", {"close_sl_tr": 2.0, "hard_sl_tr": 3.2, "close_sl_mr": 2.5, "hard_sl_mr": 4.0}),
        # C. Partial SL & Wait-for-Bounce SL
        ("G_PART_SL_TR_75R (Cut 50%@-0.75R, 50%@3.2H)", {"psl_r_tr": 0.75, "psl_hard_tr": 3.2}),
        ("G_PART_SL_TR_100R (Cut 50%@-1.0R, 50%@3.5H)", {"psl_r_tr": 1.00, "psl_hard_tr": 3.5}),
        ("G_BOUNCE_TR_3B (Soft 1.8C -> Rebound 0.5ATR 3 bars)", {"bounce_sl_tr": 1.8, "bounce_hard_tr": 3.2, "bounce_rebound_atr": 0.5, "bounce_ttl": 3}),
        ("G_BOUNCE_TR_2B (Soft 2.0C -> Rebound 0.4ATR 2 bars)", {"bounce_sl_tr": 2.0, "bounce_hard_tr": 3.5, "bounce_rebound_atr": 0.4, "bounce_ttl": 2}),
        # D. Stepping-Stone / Risk-Halving SL
        ("G_STEP_SL_08R_50% (At +0.8R -> SL -0.5R)", {"step_trig": 0.8, "step_new_loss": 0.5}),
        ("G_STEP_SL_10R_50% (At +1.0R -> SL -0.5R)", {"step_trig": 1.0, "step_new_loss": 0.5}),
        ("G_STEP_SL_10R_35% (At +1.0R -> SL -0.35R)", {"step_trig": 1.0, "step_new_loss": 0.35}),
        # E. Structural Stops & Time-Tightening & Cooldown
        ("G_STRUCT_SWING5 (LL5 - 0.4x ATR)", {"struct_mode": "SWING_5", "struct_buf_atr": 0.4}),
        ("G_STRUCT_SWING10 (LL10 - 0.4x ATR)", {"struct_mode": "SWING_10", "struct_buf_atr": 0.4}),
        ("G_STRUCT_ENTRY_BAR (Entry Bar Low - 0.4x ATR)", {"struct_mode": "ENTRY_BAR", "struct_buf_atr": 0.4}),
        ("G_TIME_TIGHT_3D_50% (After 3d tighten SL -> -0.5R)", {"time_tight_days": 3.0, "time_tight_r": 0.5}),
        ("G_TIME_TIGHT_5D_50% (After 5d tighten SL -> -0.5R)", {"time_tight_days": 5.0, "time_tight_r": 0.5}),
        ("G_CD_0B (Cooldown 0 bars)", {"cooldown_bars": 0}),
        ("G_CD_1B (Cooldown 1 bar)", {"cooldown_bars": 1}),
        ("G_CD_4B (Cooldown 4 bars)", {"cooldown_bars": 4}),
        ("G_CD_6B (Cooldown 6 bars)", {"cooldown_bars": 6}),
    ]
    for nm, cfg in gold_tests:
        d1, t1, dg1 = sim_gold_sl(paxg, 1250.0, 2021, 2026, True, cfg)
        m1 = bs.summarize_curve(1250.0, d1, t1, None, 365.0)
        d10, t10, dg10 = sim_gold_sl(paxg, 10000.0, 2021, 2026, False, cfg)
        m10 = bs.summarize_curve(10000.0, d10, t10, None, 365.0)
        d10i, t10i, _ = sim_gold_sl(paxg, 10000.0, 2021, 2023, False, cfg)
        m10i = bs.summarize_curve(10000.0, d10i, t10i, None, 365.0)
        d10o, t10o, _ = sim_gold_sl(paxg, 10000.0, 2024, 2026, False, cfg)
        m10o = bs.summarize_curve(10000.0, d10o, t10o, None, 365.0)
        dgs, tgs, _ = sim_gold_sl(gcsi, 1250.0, 2025, 2026, True, cfg)
        mgs = bs.summarize_curve(1250.0, dgs, tgs, None, 365.0)
        out["gold_sl"].append({
            "name": nm, "cfg": cfg, "paxg_1250": m1, "paxg_10k": m10, "gcsi_1250": mgs,
            "p10_is": m10i["ret_pct"], "p10_oos": m10o["ret_pct"], "worst_tr_10k": dg10["worst_tr_pct"],
        })
        print(f"  {nm:47s} | $1.25k {m1['cagr_pct']:+5.1f}% DD{m1['max_dd_pct']:5.1f}% Cal{m1['calmar']:4.2f} | $10k {m10['cagr_pct']:+5.1f}% DD{m10['max_dd_pct']:5.1f}% Cal{m10['calmar']:4.2f} (IS{m10i['ret_pct']:+4.0f}/OO{m10o['ret_pct']:+4.0f}) | GC+SI {mgs['cagr_pct']:+6.1f}% Cal{mgs['calmar']:4.2f} | MaxL{dg10['worst_tr_pct']:5.1f}%")

    # =========================================================================
    # 3. US STOCKS 1D STOP-LOSS STUDY (EXNESS 104 · V3.3 PrevHigh BASE)
    # =========================================================================
    print("\n=== 3. US STOCKS 1D STOP-LOSS STUDY (EXNESS 104 · V3.3 PrevHigh BASE) ===")
    us_tests = [
        ("U_V33_BASE (Current: Sz 2.5x / HardSL 4.5x · PrevH)", {}),
        # A. Catastrophe Hard SL Width Sweep
        ("U_HSL_3.0 (HardSL 3.0x ATR)", {"hard_sl_atr": 3.0}),
        ("U_HSL_3.5 (HardSL 3.5x ATR)", {"hard_sl_atr": 3.5}),
        ("U_HSL_4.0 (HardSL 4.0x ATR)", {"hard_sl_atr": 4.0}),
        ("U_HSL_5.0 (HardSL 5.0x ATR)", {"hard_sl_atr": 5.0}),
        ("U_HSL_5.5 (HardSL 5.5x ATR)", {"hard_sl_atr": 5.5}),
        ("U_HSL_6.0 (HardSL 6.0x ATR)", {"hard_sl_atr": 6.0}),
        ("U_HSL_6.5 (HardSL 6.5x ATR)", {"hard_sl_atr": 6.5}),
        ("U_HSL_8.0 (HardSL 8.0x Catastrophe Only)", {"hard_sl_atr": 8.0}),
        # B. Close-Based Soft SL + Wider Hard SL (Anti-Stop-Hunt!)
        ("U_CLOSE_SL_25_55 (Close 2.5x / Hard 5.5x)", {"close_sl_atr": 2.5, "hard_sl_atr": 5.5}),
        ("U_CLOSE_SL_30_55 (Close 3.0x / Hard 5.5x)", {"close_sl_atr": 3.0, "hard_sl_atr": 5.5}),
        ("U_CLOSE_SL_35_60 (Close 3.5x / Hard 6.0x)", {"close_sl_atr": 3.5, "hard_sl_atr": 6.0}),
        ("U_CLOSE_SL_40_65 (Close 4.0x / Hard 6.5x)", {"close_sl_atr": 4.0, "hard_sl_atr": 6.5}),
        # C. Partial Stop-Loss ("Cắt lỗ từng phần")
        ("U_PART_SL_25_55 (Cut 50%@-2.5ATR, 50%@-5.5ATR)", {"psl_atr": 2.5, "hard_sl_atr": 5.5}),
        ("U_PART_SL_30_60 (Cut 50%@-3.0ATR, 50%@-6.0ATR)", {"psl_atr": 3.0, "hard_sl_atr": 6.0}),
        ("U_PART_SL_35_60 (Cut 50%@-3.5ATR, 50%@-6.0ATR)", {"psl_atr": 3.5, "hard_sl_atr": 6.0}),
        ("U_PART_SL_CLOSE_30 (Cut 50% Close@-3ATR, 50%@-6ATR)", {"psl_atr": 3.0, "hard_sl_atr": 6.0, "psl_on_close": True}),
        # D. Wait-for-Bounce Stop-Loss ("Đợi sóng hồi mới cắt")
        ("U_BOUNCE_SL_25_2D (Soft 2.5C -> Rebound 0.5ATR 2d)", {"bounce_sl_atr": 2.5, "hard_sl_atr": 5.5, "bounce_rebound_atr": 0.5, "bounce_ttl": 2}),
        ("U_BOUNCE_SL_30_2D (Soft 3.0C -> Rebound 0.5ATR 2d)", {"bounce_sl_atr": 3.0, "hard_sl_atr": 6.0, "bounce_rebound_atr": 0.5, "bounce_ttl": 2}),
        ("U_BOUNCE_SL_35_2D (Soft 3.5C -> Rebound 0.5ATR 2d)", {"bounce_sl_atr": 3.5, "hard_sl_atr": 6.0, "bounce_rebound_atr": 0.5, "bounce_ttl": 2}),
        # E. Structural Thesis-Invalidation Cut (MA200 / EMA50 Break!)
        ("U_CUT_MA200 (Exit NEXT_OPEN if Close < MA200)", {"cut_below_ma200": True}),
        ("U_CUT_MA200_HSL60 (Close<MA200 + HardSL 6.0x)", {"cut_below_ma200": True, "hard_sl_atr": 6.0}),
        ("U_CUT_EMA50_15 (Exit if Close < EMA50 - 1.5ATR)", {"cut_below_ema50_atr": 1.5}),
        ("U_CUT_EMA50_20 (Exit if Close < EMA50 - 2.0ATR)", {"cut_below_ema50_atr": 2.0}),
        ("U_CUT_EMA50_20_HSL60 (EMA50-2ATR + HardSL 6.0x)", {"cut_below_ema50_atr": 2.0, "hard_sl_atr": 6.0}),
        # F. Stepping-Stone SL, Time-Tightening SL & Cooldown
        ("U_STEP_SL_10_20 (At +1ATR -> HardSL -2.0ATR)", {"step_trig_atr": 1.0, "step_new_atr": 2.0}),
        ("U_STEP_SL_10_25 (At +1ATR -> HardSL -2.5ATR)", {"step_trig_atr": 1.0, "step_new_atr": 2.5}),
        ("U_TIME_TIGHT_5D_25 (After 5d tighten SL -> -2.5ATR)", {"time_tight_days": 5, "time_tight_atr": 2.5}),
        ("U_TIME_TIGHT_7D_25 (After 7d tighten SL -> -2.5ATR)", {"time_tight_days": 7, "time_tight_atr": 2.5}),
        ("U_CD_0D (Cooldown 0d)", {"cooldown_days": 0}),
        ("U_CD_3D (Cooldown 3d)", {"cooldown_days": 3}),
        ("U_CD_5D (Cooldown 5d)", {"cooldown_days": 5}),
    ]
    for nm, cfg in us_tests:
        d7, t7, dg7 = sim_us_sl(us_prep, spy_reg, 770.98, 2021, 2026, True, cfg)
        m7 = bs.summarize_curve(770.98, d7, t7, None, 252.0)
        d10, t10, dg10 = sim_us_sl(us_prep, spy_reg, 10000.0, 2021, 2026, False, cfg)
        m10 = bs.summarize_curve(10000.0, d10, t10, None, 252.0)
        di, ti, _ = sim_us_sl(us_prep, spy_reg, 770.98, 2021, 2023, True, cfg)
        mi = bs.summarize_curve(770.98, di, ti, None, 252.0)
        do, to, _ = sim_us_sl(us_prep, spy_reg, 770.98, 2024, 2026, True, cfg)
        mo = bs.summarize_curve(770.98, do, to, None, 252.0)
        out["us_sl"].append({
            "name": nm, "cfg": cfg, "us_771": m7, "us_10k": m10,
            "is_ret": mi["ret_pct"], "oos_ret": mo["ret_pct"],
            "worst_tr_771": dg7["worst_tr_pct"], "worst_tr_10k": dg10["worst_tr_pct"],
        })
        print(f"  {nm:49s} | WR{m7['wr_pct']:4.1f}% PF{m7['pf']:4.2f} | $771 {m7['cagr_pct']:+5.1f}% DD{m7['max_dd_pct']:5.1f}% Cal{m7['calmar']:4.2f} Sh{m7['sharpe']:4.2f} | $10k {m10['cagr_pct']:+5.1f}% DD{m10['max_dd_pct']:5.1f}% Cal{m10['calmar']:4.2f} | IS{mi['ret_pct']:+3.0f}/OO{mo['ret_pct']:+4.0f} | MaxL{dg10['worst_tr_pct']:5.1f}%")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with open(OUT_DIR / "stop_loss_study.json", "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)

    md: List[str] = [
        "# Nghiên cứu Định lượng Sâu: Kiến trúc Cắt Lỗ (Cắt từng phần, Chống quét râu, Đợi sóng hồi & Cấu trúc — Nền V3.3)",
        "",
        f"- **Thời điểm chạy (UTC)**: `{out['generated_utc']}`",
        f"- **Nền chuẩn so sánh**: `{out['baseline']}`",
        "- **Nguyên tắc an toàn tuyệt đối**: Luôn kiểm tra Thanh lý & `HARD_SL` TRƯỚC mọi mốc hồi/TP trong cùng 1 nến; theo dõi cả `Max Single-Trade Loss (%)` để đảm bảo không vượt ngưỡng ngắt mạch lỗ ngày.",
        "",
        "## 1. Crypto Top-48 1D (`$1,520.39` LIVE — Cả LONG & SHORT)",
        "",
        "| Phương án | WR | PF | CAGR | Max DD | Calmar | Sharpe | Lỗ 1 lệnh lớn nhất | IS `21–23` | OOS `24–26` | Liq |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in out["crypto_sl"]:
        md.append(f"| {r['name']} | `{r['wr_pct']:.1f}%` | `{r['pf']:.2f}` | `{r['cagr_pct']:+.1f}%` | `{r['max_dd_pct']:.1f}%` | `{r['calmar']:.2f}` | `{r['sharpe']:.2f}` | `{r['worst_tr_pct']:.1f}%` | `{r['is_ret']:+.0f}%` | `{r['oos_ret']:+.0f}%` | `{r['liqs']}` |")

    md.extend([
        "",
        "## 2. Vàng & Bạc 4h+1D (`PAXG $1,250`, `PAXG $10k`, 2-Slot `GC+SI $1,250`)",
        "",
        "| Phương án | PAXG `$1.25k` CAGR / DD / Cal | PAXG `$10k` CAGR / DD / Cal | IS / OOS (`$10k`) | 2-Slot `GC+SI` CAGR / Cal | Max 1L (`$10k`) |",
        "|---|---|---|---|---|---:|",
    ])
    for r in out["gold_sl"]:
        m1, m10, mgs = r["paxg_1250"], r["paxg_10k"], r["gcsi_1250"]
        md.append(f"| {r['name']} | `{m1['cagr_pct']:+.1f}%` / `{m1['max_dd_pct']:.1f}%` / `{m1['calmar']:.2f}` | `{m10['cagr_pct']:+.1f}%` / `{m10['max_dd_pct']:.1f}%` / `{m10['calmar']:.2f}` | `{r['p10_is']:+.0f}%` / `{r['p10_oos']:+.0f}%` | `{mgs['cagr_pct']:+.1f}%` / `{mgs['calmar']:.2f}` | `{r['worst_tr_10k']:.1f}%` |")

    md.extend([
        "",
        "## 3. Cổ phiếu Mỹ 1D (104 mã Exness thật — `$771` LIVE & `$10k` · Nền V3.3 `PrevHigh`)",
        "",
        "| Phương án | WR | PF | `$771` CAGR / DD / Cal / Sh | `$10k` CAGR / DD / Cal | IS / OOS (`$771`) | Max 1L (`$10k`) |",
        "|---|---:|---:|---|---|---|---:|",
    ])
    for r in out["us_sl"]:
        m7, m10 = r["us_771"], r["us_10k"]
        md.append(f"| {r['name']} | `{m7['wr_pct']:.1f}%` | `{m7['pf']:.2f}` | `{m7['cagr_pct']:+.1f}%` / `{m7['max_dd_pct']:.1f}%` / `{m7['calmar']:.2f}` / `{m7['sharpe']:.2f}` | `{m10['cagr_pct']:+.1f}%` / `{m10['max_dd_pct']:.1f}%` / `{m10['calmar']:.2f}` | `{r['is_ret']:+.0f}%` / `{r['oos_ret']:+.0f}%` | `{r['worst_tr_10k']:.1f}%` |")

    with open(OUT_DIR / "stop_loss_study.md", "w", encoding="utf-8") as f:
        f.write("\n".join(md))
    print("\nSaved permanent Round 1 stop-loss study to backend/benchmarks/stop_loss_study.{md,json}")


if __name__ == "__main__":
    main()
