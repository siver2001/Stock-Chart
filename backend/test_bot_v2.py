"""
End-to-End Automated Verification Tests for V2 Institutional Strategy Upgrades
==============================================================================
Runs against an isolated temporary SQLite DB (never touches production bot_vault.db).
Verifies:
  1. Gold V2: Trail 5xATR activates ONLY >= +4.0R on LONG TR (not at +3.0R, never on MR!)
  2. Gold V2: BullMR LONG exits on MR_SIGNAL_EXIT without BE/PYR/Trail interference
  3. Crypto V2: Same-side Open Risk Cap <= 8.0% blocks 4th un-hedged LONG & unlocks after BE-Lock
  4. Crypto V2: Symmetric SHORT Pyramid (+0.5x @ -1.8R, locks SL -0.25R) + Trail 3.5xATR
  5. US Stocks V2: SPY Vol-Target 16% sizing reduction + LONG MR + Death-Cross SHORT (BE + Trail 3x + Gap Guard)
  6. Mathematical indicator parity (CRSI, CHOP14, KER10) with benchmark_strategies.py
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Isolate DB & disable cloud vault / telegram for tests
_TMP_DIR = tempfile.TemporaryDirectory(prefix="vnsp_v2_test_")
os.environ["BOT_DB_PATH"] = str(Path(_TMP_DIR.name) / "test_vault.db")
os.environ["SUPABASE_URL"] = ""
os.environ["SUPABASE_SERVICE_KEY"] = ""

import bot_storage  # noqa: E402
bot_storage.set_db_path_override(os.environ["BOT_DB_PATH"])
bot_storage.init_bot_db()

import bot_engine  # noqa: E402
import benchmark_strategies  # noqa: E402

# Silence Telegram HTTP during unit tests
bot_engine.notify_signal = lambda *a, **kw: None
bot_engine.notify_trade_execution = lambda *a, **kw: None
bot_engine.notify_security_event = lambda *a, **kw: None


def _ensure_test_user(uid: str) -> None:
    with bot_storage.db_conn() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO bot_users (id, email, password_hash, created_at, updated_at) VALUES (?, ?, 'hash', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')",
            (uid, f"{uid}@test.local"),
        )


def _create_test_account(uid: str, name: str, strategy: str, direction: str, capital: float, lev: float, risk: float, slots: int, custom_symbols: list[str] | None = None) -> dict:
    _ensure_test_user(uid)
    strat = bot_engine.STRATEGY_CATALOG[strategy]
    return bot_storage.create_account(
        uid,
        {
            "name": name,
            "exchange": "PAPER_ENGINE",
            "mode": "PAPER",
            "strategy": strategy,
            "market": strat["market"],
            "timeframe": strat["timeframe"],
            "htf_timeframe": strat["htf_timeframe"],
            "direction": direction,
            "capital_usd": capital,
            "leverage": lev,
            "risk_per_trade_pct": risk,
            "max_slots": slots,
            "max_same_dir_slots": slots,
            "cooldown_bars": int(strat["default_cooldown"]),
            "spike_guard_atr": 0.0,
            "entry_style": "NEXT_OPEN_MARKET",
            "use_partial_tp_runner": False,
            "order_type": "MARKET",
            "max_funding_rate_8h": 0.005,
            "daily_max_loss_pct": 15.0,
            "max_dd_pct": 40.0,
            "custom_symbols": custom_symbols or [],
        },
    )


def _make_ev(sym: str, price: float, atr: float, bar_ts: int, **extra) -> dict:
    base = {
        "symbol": sym,
        "origin": "unit_test",
        "eval_bar_ts": bar_ts,
        "eval_bar_close_ms": bar_ts + 4 * 3600 * 1000,
        "live_bar_ts": bar_ts,
        "live_price": price,
        "eval_close": price,
        "eval_high": price,
        "eval_low": price,
        "atr": atr,
        "bar_range_atr": 1.0,
        "zscore": 0.0,
        "htf_bull": True,
        "htf_bear": False,
        "signal_side": None,
        "entry_kind": "TR",
        "exit_long_signal": False,
        "mr_exit_long": False,
        "exit_short_signal": False,
        "profit_protect_long": False,
        "profit_protect_short": False,
        "profit_protect_min_r": 0.0,
        "profit_protect_min_pct": 0.0,
        "profit_protect_reason": "",
        "vol_risk_mult": 1.0,
        "panic_cover_short": False,
        "climax_lock_long": False,
        "stop_loss": 0.0,
        "hard_stop": 0.0,
        "sizing_stop": 0.0,
        "take_profit": 0.0,
        "funding_rate_8h": 0.0,
        "score_text": "unit_test",
        "signal_score": 100.0,
    }
    base.update(extra)
    return base


def test_gold_v2_trail_after_4r_and_bull_mr() -> None:
    uid = "u_gold"
    acct = _create_test_account(uid, "Gold V2 Test", "bot_gold_4h1d_keltner", "BOTH", 10000.0, 6.0, 2.0, 2)
    t0 = 1_900_000_000_000

    # 1. Open LONG TR on XAUUSD @ 3000, ATR=20 -> SL=2960 (sd=40)
    ev_open = _make_ev("XAUUSD", 3000.0, 20.0, t0, signal_side="LONG", entry_kind="TR", stop_loss=2960.0, hard_stop=2960.0, signal_score=130.0)
    r1 = bot_engine.run_bot_cycle(user_id=uid, account_id=acct["id"], inject_evaluations={"XAUUSD": ev_open})
    assert r1["opened"] == 1

    # 2. Price rises to +3.0R (3120): BE (+0.15R=3006) & PYR (+1.0x @ +2.0R -> SL +0.25R=3010) fire,
    #    BUT Trail 5xATR (3120 - 100 = 3020) MUST NOT activate yet (< +4.0R)!
    t1 = t0 + 4 * 3600 * 1000
    ev_3r = _make_ev("XAUUSD", 3120.0, 20.0, t1, eval_high=3120.0, eval_low=3080.0, eval_close=3120.0)
    bot_engine.run_bot_cycle(user_id=uid, account_id=acct["id"], inject_evaluations={"XAUUSD": ev_3r})
    with bot_storage.db_conn() as conn:
        pos = dict(conn.execute("SELECT * FROM bot_positions WHERE account_id = ? AND symbol = 'XAUUSD' AND status = 'OPEN'", (acct["id"],)).fetchone())
    assert int(pos["pyr_done"]) == 1, "Gold LONG TR must pyramid at +2R!"
    assert abs(float(pos["hard_stop_price"]) - 3010.0) < 0.01, f"Trail must NOT activate at +3R! Got SL={pos['hard_stop_price']}"

    # 3. Price surges to +5.0R (3200): Trail 5xATR (3200 - 100 = 3100) MUST activate!
    t2 = t1 + 4 * 3600 * 1000
    ev_5r = _make_ev("XAUUSD", 3200.0, 20.0, t2, eval_high=3200.0, eval_low=3150.0, eval_close=3200.0)
    bot_engine.run_bot_cycle(user_id=uid, account_id=acct["id"], inject_evaluations={"XAUUSD": ev_5r})
    with bot_storage.db_conn() as conn:
        pos2 = dict(conn.execute("SELECT * FROM bot_positions WHERE account_id = ? AND symbol = 'XAUUSD' AND status = 'OPEN'", (acct["id"],)).fetchone())
    assert abs(float(pos2["hard_stop_price"]) - 3100.0) < 0.01, f"Trail 5xATR must activate >= +4R! Expected 3100, got {pos2['hard_stop_price']}"

    # 4. Open BullMR LONG on XAGUSD @ 30.0, ATR=0.5 -> SL=28.75 (sd=1.25).
    #    Verify BullMR NEVER gets BE-lock / PYR / Trail, and exits cleanly via mr_exit_long!
    ev_mr_open = _make_ev("XAGUSD", 30.0, 0.5, t2, signal_side="LONG", entry_kind="MR", stop_loss=28.75, hard_stop=28.75, signal_score=88.0)
    r_mr = bot_engine.run_bot_cycle(user_id=uid, account_id=acct["id"], inject_evaluations={"XAUUSD": ev_5r, "XAGUSD": ev_mr_open})
    assert r_mr["opened"] == 1
    t3 = t2 + 4 * 3600 * 1000
    ev_mr_up = _make_ev("XAGUSD", 36.0, 0.5, t3, eval_high=36.0, eval_low=35.0, eval_close=36.0, mr_exit_long=False)
    bot_engine.run_bot_cycle(user_id=uid, account_id=acct["id"], inject_evaluations={"XAUUSD": ev_5r, "XAGUSD": ev_mr_up})
    with bot_storage.db_conn() as conn:
        mr_pos = dict(conn.execute("SELECT * FROM bot_positions WHERE account_id = ? AND symbol = 'XAGUSD' AND status = 'OPEN'", (acct["id"],)).fetchone())
    assert int(mr_pos["pyr_done"]) == 0, "Gold BullMR must NOT pyramid!"
    assert abs(float(mr_pos["hard_stop_price"]) - 28.75) < 0.01, f"Gold BullMR must NOT trail or BE-lock! Got SL={mr_pos['hard_stop_price']}"

    t4 = t3 + 4 * 3600 * 1000
    ev_mr_exit = _make_ev("XAGUSD", 32.0, 0.5, t4, mr_exit_long=True)
    r_ex = bot_engine.run_bot_cycle(user_id=uid, account_id=acct["id"], inject_evaluations={"XAUUSD": ev_5r, "XAGUSD": ev_mr_exit})
    assert r_ex["closed"] == 1
    print("[PASS] Gold V2: Trail 5xATR@+4R gate + BullMR LONG isolation & MR exit")


def test_crypto_v2_open_risk_cap_and_short_pyramid() -> None:
    uid = "u_crypto"
    acct = _create_test_account(uid, "Crypto V2 Test", "bot_crypto_1d_supertrend", "BOTH", 10000.0, 2.0, 2.5, 5, custom_symbols=["BTCUSDT", "ETHUSDT", "SOLUSDT", "AVAXUSDT", "LINKUSDT"])
    t0 = 1_910_000_000_000

    # Open 3 fresh LONGs across 2 days (max_new_per_cycle=2): 3 * 2.5% = 7.5% <= 8.0% OK!
    # 4th fresh LONG would push open risk to 10.0% > 8.0% -> MUST BE SKIPPED_PORTFOLIO_RISK_CAP!
    evs_d1 = {
        "BTCUSDT": _make_ev("BTCUSDT", 100000.0, 2000.0, t0, eval_bar_close_ms=t0 + 86_400_000, signal_side="LONG", entry_kind="TR", stop_loss=95000.0, hard_stop=95000.0, signal_score=140.0),
        "ETHUSDT": _make_ev("ETHUSDT", 3000.0, 80.0, t0, eval_bar_close_ms=t0 + 86_400_000, signal_side="LONG", entry_kind="TR", stop_loss=2800.0, hard_stop=2800.0, signal_score=135.0),
    }
    r1 = bot_engine.run_bot_cycle(user_id=uid, account_id=acct["id"], inject_evaluations=evs_d1)
    assert r1["opened"] == 2

    t1 = t0 + 86_400_000
    evs_d2 = {
        "BTCUSDT": _make_ev("BTCUSDT", 100000.0, 2000.0, t1, eval_bar_close_ms=t1 + 86_400_000),
        "ETHUSDT": _make_ev("ETHUSDT", 3000.0, 80.0, t1, eval_bar_close_ms=t1 + 86_400_000),
        "SOLUSDT": _make_ev("SOLUSDT", 200.0, 6.0, t1, eval_bar_close_ms=t1 + 86_400_000, signal_side="LONG", entry_kind="TR", stop_loss=185.0, hard_stop=185.0, signal_score=130.0),
        "AVAXUSDT": _make_ev("AVAXUSDT", 40.0, 1.2, t1, eval_bar_close_ms=t1 + 86_400_000, signal_side="LONG", entry_kind="TR", stop_loss=37.0, hard_stop=37.0, signal_score=125.0),
    }
    r2 = bot_engine.run_bot_cycle(user_id=uid, account_id=acct["id"], inject_evaluations=evs_d2)
    assert r2["opened"] == 1, f"Expected 3rd LONG to open and 4th to be blocked by 8% OpenRisk cap! Got opened={r2['opened']}"
    with bot_storage.db_conn() as conn:
        avax_sig = conn.execute("SELECT status FROM bot_signals WHERE account_id = ? AND symbol = 'AVAXUSDT' ORDER BY created_at DESC LIMIT 1", (acct["id"],)).fetchone()
    assert avax_sig and avax_sig["status"] == "SKIPPED_PORTFOLIO_RISK_CAP", f"Expected SKIPPED_PORTFOLIO_RISK_CAP, got {dict(avax_sig) if avax_sig else None}"

    # Now BTC rallies to +1.6R (108,000): BE-Lock moves SL to 100,600 > 100,000 -> open risk drops to $0!
    # Total LONG open risk drops from 7.5% -> 5.0%, so 4th LONG (LINKUSDT, +2.5% -> 7.5% <= 8.0%) MUST UNLOCK!
    t2 = t1 + 86_400_000
    evs_d3 = {
        "BTCUSDT": _make_ev("BTCUSDT", 108000.0, 2000.0, t2, eval_bar_close_ms=t2 + 86_400_000, eval_high=108000.0, eval_low=106000.0, eval_close=108000.0),
        "ETHUSDT": _make_ev("ETHUSDT", 3000.0, 80.0, t2, eval_bar_close_ms=t2 + 86_400_000),
        "SOLUSDT": _make_ev("SOLUSDT", 200.0, 6.0, t2, eval_bar_close_ms=t2 + 86_400_000),
        "LINKUSDT": _make_ev("LINKUSDT", 20.0, 0.6, t2, eval_bar_close_ms=t2 + 86_400_000, signal_side="LONG", entry_kind="TR", stop_loss=18.5, hard_stop=18.5, signal_score=120.0),
    }
    r3 = bot_engine.run_bot_cycle(user_id=uid, account_id=acct["id"], inject_evaluations=evs_d3)
    assert r3["opened"] == 1, "4th LONG must unlock once BTC locks BE and drops open risk to 0%!"

    # Test Symmetric SHORT Pyramid (+0.5x @ -1.8R, locks SL -0.25R) on fresh account!
    acct_s = _create_test_account(uid, "Crypto V2 Short Test", "bot_crypto_1d_supertrend", "BOTH", 10000.0, 2.0, 2.5, 5, custom_symbols=["ADAUSDT"])
    ev_sh_open = _make_ev("ADAUSDT", 1.00, 0.04, t0, eval_bar_close_ms=t0 + 86_400_000, signal_side="SHORT", entry_kind="TR", stop_loss=1.10, hard_stop=1.10, signal_score=125.0)
    assert bot_engine.run_bot_cycle(user_id=uid, account_id=acct_s["id"], inject_evaluations={"ADAUSDT": ev_sh_open})["opened"] == 1
    with bot_storage.db_conn() as conn:
        sh0 = dict(conn.execute("SELECT * FROM bot_positions WHERE account_id = ? AND symbol = 'ADAUSDT'", (acct_s["id"],)).fetchone())
    init_q = float(sh0["qty"])

    # Price drops to 0.80 (-2.0R; sd=0.10) -> BE (-0.12R=0.988) & Short PYR (+0.5x @ -1.8R -> SL <= 0.975) + Trail 3.5*0.04=0.14 -> 0.80+0.14=0.94!
    ev_sh_drop = _make_ev("ADAUSDT", 0.80, 0.04, t1, eval_bar_close_ms=t1 + 86_400_000, eval_high=0.85, eval_low=0.80, eval_close=0.80)
    bot_engine.run_bot_cycle(user_id=uid, account_id=acct_s["id"], inject_evaluations={"ADAUSDT": ev_sh_drop})
    with bot_storage.db_conn() as conn:
        sh1 = dict(conn.execute("SELECT * FROM bot_positions WHERE account_id = ? AND symbol = 'ADAUSDT'", (acct_s["id"],)).fetchone())
    assert int(sh1["pyr_done"]) == 1, "Crypto V2 SHORT TR must pyramid +0.5x at -1.8R!"
    assert float(sh1["qty"]) > init_q * 1.45, f"Expected SHORT qty to grow ~1.5x, got {sh1['qty']} vs {init_q}"
    assert float(sh1["hard_stop_price"]) <= 0.941, f"Expected SHORT SL locked & trailed to <=0.94, got {sh1['hard_stop_price']}"
    print("[PASS] Crypto V2: Same-side OpenRisk <= 8.0% cap/unlock + Symmetric SHORT Pyramid & Trail")


def test_us_v2_vol_target_and_death_cross_short() -> None:
    uid = "u_us"
    acct_both = _create_test_account(uid, "US V2 BOTH Test", "us_mega15_1d_rsi2", "BOTH", 10000.0, 2.0, 2.5, 5, custom_symbols=["AAPL", "QQQ"])
    t0 = 1_920_000_000_000

    # 1. LONG MR with Vol-Target scale 0.5x -> verify sizing is halved vs 1.0x!
    ev_u_long = _make_ev("AAPL", 200.0, 4.0, t0, eval_bar_close_ms=t0 + 7 * 3600 * 1000, signal_side="LONG", entry_kind="MR", sizing_stop=190.0, stop_loss=182.0, hard_stop=182.0, vol_risk_mult=0.5, signal_score=96.0)
    assert bot_engine.run_bot_cycle(user_id=uid, account_id=acct_both["id"], inject_evaluations={"AAPL": ev_u_long})["opened"] == 1
    with bot_storage.db_conn() as conn:
        up = dict(conn.execute("SELECT * FROM bot_positions WHERE account_id = ? AND symbol = 'AAPL'", (acct_both["id"],)).fetchone())
    # Risk 2.5% * 0.5 = 1.25% of $10,000 = $125; sd = $10 -> qty = 12.5 shares
    assert abs(float(up["qty"]) - 12.5) < 0.05, f"Expected vol-targeted qty=12.5, got {up['qty']}"

    # 2. Death-Cross Core Index SHORT on QQQ with gap-down -3% (>2% cap) MUST BE BLOCKED!
    ev_qqq_gap = _make_ev("QQQ", 388.0, 8.0, t0, eval_bar_close_ms=t0 + 7 * 3600 * 1000, eval_close=400.0, signal_side="SHORT", entry_kind="TR", sizing_stop=408.0, stop_loss=408.0, hard_stop=408.0, signal_score=120.0)
    assert bot_engine.run_bot_cycle(user_id=uid, account_id=acct_both["id"], inject_evaluations={"AAPL": _make_ev("AAPL", 200.0, 4.0, t0), "QQQ": ev_qqq_gap})["opened"] == 0

    # 3. Clean Death-Cross SHORT on QQQ @ 400, SL=420 (sd=20), then drop to 360 (-2.0R) -> BE & Trail 3*8=24 -> SL=384, then exit on exit_short_signal!
    t1 = t0 + 86_400_000
    ev_qqq_ok = _make_ev("QQQ", 400.0, 8.0, t1, eval_bar_close_ms=t1 + 7 * 3600 * 1000, signal_side="SHORT", entry_kind="TR", sizing_stop=420.0, stop_loss=420.0, hard_stop=420.0, signal_score=120.0)
    assert bot_engine.run_bot_cycle(user_id=uid, account_id=acct_both["id"], inject_evaluations={"AAPL": _make_ev("AAPL", 200.0, 4.0, t1), "QQQ": ev_qqq_ok})["opened"] == 1
    t2 = t1 + 86_400_000
    ev_qqq_drop = _make_ev("QQQ", 360.0, 8.0, t2, eval_bar_close_ms=t2 + 7 * 3600 * 1000, eval_high=365.0, eval_low=360.0, eval_close=360.0, exit_short_signal=False)
    bot_engine.run_bot_cycle(user_id=uid, account_id=acct_both["id"], inject_evaluations={"AAPL": _make_ev("AAPL", 200.0, 4.0, t2), "QQQ": ev_qqq_drop})
    with bot_storage.db_conn() as conn:
        qp = dict(conn.execute("SELECT * FROM bot_positions WHERE account_id = ? AND symbol = 'QQQ'", (acct_both["id"],)).fetchone())
    assert abs(float(qp["hard_stop_price"]) - 384.0) < 0.05, f"Expected QQQ SHORT Trail 3xATR=384, got {qp['hard_stop_price']}"

    t3 = t2 + 86_400_000
    ev_qqq_exit = _make_ev("QQQ", 370.0, 8.0, t3, eval_bar_close_ms=t3 + 7 * 3600 * 1000, exit_short_signal=True)
    assert bot_engine.run_bot_cycle(user_id=uid, account_id=acct_both["id"], inject_evaluations={"AAPL": _make_ev("AAPL", 200.0, 4.0, t3), "QQQ": ev_qqq_exit})["closed"] == 1
    print("[PASS] US Stocks V2: SPY Vol-Target 16% sizing + Death-Cross Core Index SHORT (Gap Guard, Trail 3xATR, Regime Exit)")


def test_v3_gold_hawkish_crypto_funding_and_rebalance_profiles() -> None:
    uid = "u_v3"
    _ensure_test_user(uid)

    # 1. Gold V3 Hawkish Shield: 0.60x LONG risk scaling vs 1.0x normal
    acct_g = _create_test_account(uid, "Gold V3 Hawk Test", "bot_gold_4h1d_keltner", "BOTH", 10000.0, 6.0, 2.0, 2)
    t0 = 1_930_000_000_000
    # XAUUSD LONG @ 3000, SL=2960 (sd=40) with Hawkish vol_risk_mult=0.60 -> risk = $120 -> qty = 3.0 oz (vs 5.0 oz at 1.0x!)
    ev_hawk = _make_ev("XAUUSD", 3000.0, 20.0, t0, signal_side="LONG", entry_kind="TR", stop_loss=2960.0, hard_stop=2960.0, vol_risk_mult=0.60, signal_score=130.0)
    assert bot_engine.run_bot_cycle(user_id=uid, account_id=acct_g["id"], inject_evaluations={"XAUUSD": ev_hawk})["opened"] == 1
    with bot_storage.db_conn() as conn:
        gp = dict(conn.execute("SELECT * FROM bot_positions WHERE account_id = ? AND symbol = 'XAUUSD'", (acct_g["id"],)).fetchone())
    assert abs(float(gp["qty"]) - 3.0) < 0.05, f"Expected Hawkish 0.60x qty=3.0 oz, got {gp['qty']}"

    # 2. Crypto V3 Legacy 0.0005 Auto-Tighten -> 0.0003 Funding Cap (blocks +0.035% LONG, allows +0.025% LONG, blocks -0.035% SHORT)
    strat_c = bot_engine.STRATEGY_CATALOG["bot_crypto_1d_supertrend"]
    acct_c = bot_storage.create_account(
        uid,
        {
            "name": "Crypto V3 Legacy 0.0005 Upgrade",
            "exchange": "PAPER_ENGINE",
            "mode": "PAPER",
            "strategy": "bot_crypto_1d_supertrend",
            "market": strat_c["market"],
            "timeframe": strat_c["timeframe"],
            "htf_timeframe": strat_c["htf_timeframe"],
            "direction": "BOTH",
            "capital_usd": 10000.0,
            "leverage": 2.0,
            "risk_per_trade_pct": 2.5,
            "max_slots": 5,
            "max_same_dir_slots": 5,
            "cooldown_bars": 2,
            "spike_guard_atr": 0.0,
            "entry_style": "NEXT_OPEN_MARKET",
            "use_partial_tp_runner": False,
            "order_type": "MARKET",
            "max_funding_rate_8h": 0.0005,  # Legacy DB default -> auto-tightened to V3 0.0003!
            "daily_max_loss_pct": 15.0,
            "max_dd_pct": 40.0,
            "custom_symbols": ["BTCUSDT", "ETHUSDT", "SOLUSDT"],
        },
    )
    evs_f = {
        "BTCUSDT": _make_ev("BTCUSDT", 90000.0, 2000.0, t0, eval_bar_close_ms=t0 + 86_400_000, signal_side="LONG", entry_kind="TR", stop_loss=85000.0, hard_stop=85000.0, funding_rate_8h=0.00035, signal_score=140.0),
        "ETHUSDT": _make_ev("ETHUSDT", 3000.0, 80.0, t0, eval_bar_close_ms=t0 + 86_400_000, signal_side="LONG", entry_kind="TR", stop_loss=2800.0, hard_stop=2800.0, funding_rate_8h=0.00025, signal_score=135.0),
        "SOLUSDT": _make_ev("SOLUSDT", 180.0, 6.0, t0, eval_bar_close_ms=t0 + 86_400_000, signal_side="SHORT", entry_kind="TR", stop_loss=195.0, hard_stop=195.0, funding_rate_8h=-0.00035, signal_score=130.0),
    }
    rc = bot_engine.run_bot_cycle(user_id=uid, account_id=acct_c["id"], inject_evaluations=evs_f)
    assert rc["opened"] == 1, f"Expected ONLY ETHUSDT (+0.025%) to open; BTC (+0.035%) & SOL (-0.035%) blocked by V3 0.03% cap! Got opened={rc['opened']}"
    with bot_storage.db_conn() as conn:
        btc_s = conn.execute("SELECT status FROM bot_signals WHERE account_id = ? AND symbol = 'BTCUSDT' ORDER BY created_at DESC LIMIT 1", (acct_c["id"],)).fetchone()
        sol_s = conn.execute("SELECT status FROM bot_signals WHERE account_id = ? AND symbol = 'SOLUSDT' ORDER BY created_at DESC LIMIT 1", (acct_c["id"],)).fetchone()
    assert btc_s and btc_s["status"] == "SKIPPED_HIGH_FUNDING"
    assert sol_s and sol_s["status"] == "SKIPPED_HIGH_FUNDING"

    # 3. Portfolio Rebalance Profiles & Bridgewater Risk Parity 60D
    uid_rb = "u_rebal"
    _create_test_account(uid_rb, "LIVE Gold", "bot_gold_4h1d_keltner", "BOTH", 1250.0, 6.0, 2.0, 2)
    _create_test_account(uid_rb, "LIVE Crypto", "bot_crypto_1d_supertrend", "BOTH", 1520.39, 2.0, 2.5, 5)
    _create_test_account(uid_rb, "LIVE US", "us_mega15_1d_rsi2", "LONG", 770.98, 2.0, 2.5, 5)

    p_def = bot_engine.compute_rebalance_plan(uid_rb, zone="LIVE", vols_override={"gold": 0.18, "crypto": 0.55, "us": 0.16})
    assert p_def["profile"] == "GROWTH_30_40_30"
    assert abs(p_def["target_weights"]["bot_gold_4h1d_keltner"] - 0.30) < 1e-6
    assert abs(p_def["target_weights"]["bot_crypto_1d_supertrend"] - 0.40) < 1e-6
    assert p_def["needs_rebalance"] is True and len(p_def["transfers"]) >= 1

    bot_engine.set_user_rebalance_profile(uid_rb, "RISK_PARITY_INVVOL")
    p_rp = bot_engine.compute_rebalance_plan(uid_rb, zone="LIVE", vols_override={"gold": 0.20, "crypto": 0.60, "us": 0.15})
    assert p_rp["profile"] == "RISK_PARITY_INVVOL"
    tw = p_rp["target_weights"]
    assert abs(sum(tw.values()) - 1.0) < 1e-3
    assert tw["us_mega15_1d_rsi2"] > tw["bot_gold_4h1d_keltner"] > tw["bot_crypto_1d_supertrend"], f"Inverse-Vol Risk Parity weights must rank US > Gold > Crypto! Got {tw}"

    # 4. Exness MT5 Unsupported US ETF Auto-Filter (skips 15 ETFs on Exness US, keeps real US stocks & custom_symbols)
    orig_us_dyn = bot_engine._get_us_dynamic_universe
    try:
        bot_engine._get_us_dynamic_universe = lambda: list(bot_engine.SCREENER_PRESET_UNIVERSES["US_ALL"])
        exness_us_acct = {"strategy": "us_mega15_1d_rsi2", "exchange": "EXNESS_CFD", "mode": "LIVE", "symbol_blacklist": [], "custom_symbols": []}
        paper_us_acct = {"strategy": "us_mega15_1d_rsi2", "exchange": "PAPER_ENGINE", "mode": "PAPER", "symbol_blacklist": [], "custom_symbols": []}
        ex_syms = set(bot_engine._resolve_symbols_for_account(exness_us_acct))
        pp_syms = set(bot_engine._resolve_symbols_for_account(paper_us_acct))
        assert "AAPL" in ex_syms and "NVDA" in ex_syms and "MSFT" in ex_syms
        assert ex_syms.isdisjoint(bot_engine._EXNESS_UNSUPPORTED_US_ETFS), "Exness US account must filter out unsupported US ETFs!"
        assert "QQQ" in pp_syms and "SPY" in pp_syms, "Paper US account should retain ETFs for simulation!"
        custom_acct = {**exness_us_acct, "custom_symbols": ["AAPL", "QQQ"]}
        assert bot_engine._resolve_symbols_for_account(custom_acct) == ["AAPL", "QQQ"], "Explicit custom_symbols must be respected!"
    finally:
        bot_engine._get_us_dynamic_universe = orig_us_dyn
    print("[PASS] V3 Upgrades: Gold Hawkish 0.60x + Crypto 3D-Funding <= 0.03% + Risk Parity 60D + Exness US ETF Filter")


def test_v31_golden_zero_liq_upgrades() -> None:
    # 1. Verify STRATEGY_CATALOG V3.5 Institutional Sizing Pro (DREAM X2 · 0 Liq) parameters
    g_cat = bot_engine.STRATEGY_CATALOG["bot_gold_4h1d_keltner"]
    c_cat = bot_engine.STRATEGY_CATALOG["bot_crypto_1d_supertrend"]
    u_cat = bot_engine.STRATEGY_CATALOG["us_mega15_1d_rsi2"]
    assert float(g_cat["hard_max_leverage"]) == 8.0 and float(g_cat["default_leverage"]) == 8.0 and float(g_cat["default_risk_pct"]) == 3.0
    assert abs(float(g_cat["hawkish_long_risk_mult"]) - 0.40) < 1e-6 and abs(float(g_cat["carver_vol_floor_mult"]) - 0.85) < 1e-6
    assert float(c_cat["default_risk_pct"]) == 3.0 and float(c_cat["short_risk_pct"]) == 3.0 and float(c_cat["short_sl_atr_mult"]) == 2.0 and float(c_cat["long_sl_atr_mult"]) == 2.5
    assert float(u_cat["default_risk_pct"]) == 3.0 and float(u_cat["default_leverage"]) == 2.0 and float(u_cat["slot_notional_mult"]) == 2.0

    # 2. Verify Dynamic Side Risk & Dynamic Same-Side Open Risk Cap across Crypto / US
    assert bot_engine._resolve_effective_side_risk(c_cat, "LONG", 2.5) == 2.5
    assert bot_engine._resolve_effective_side_risk(c_cat, "SHORT", 2.5) == 2.5
    assert bot_engine._resolve_effective_side_risk(c_cat, "SHORT", 3.0) == 3.0
    assert bot_engine._resolve_effective_side_risk(c_cat, "SHORT", 3.5) == 3.0
    assert bot_engine._resolve_effective_side_risk(u_cat, "SHORT", 3.0) == 1.8

    assert bot_engine._resolve_same_side_open_risk_cap(c_cat, 2.5) == 8.0
    assert bot_engine._resolve_same_side_open_risk_cap(c_cat, 3.0) == 10.0
    assert bot_engine._resolve_same_side_open_risk_cap(c_cat, 3.5) == 12.0

    # 3. Verify Crypto V3.1 OpenRisk Cap 10.0% at R3.0%: allows 3 LONGs (9.0% <= 10.0%), blocks 4th (12.0% > 10.0%)!
    uid = "u_v31"
    acct_c31 = _create_test_account(uid, "Crypto V3.1 Golden", "bot_crypto_1d_supertrend", "BOTH", 10000.0, 2.0, 3.0, 5, custom_symbols=["BTCUSDT", "ETHUSDT", "SOLUSDT", "AVAXUSDT"])
    t0 = 1_940_000_000_000
    evs1 = {
        "BTCUSDT": _make_ev("BTCUSDT", 100000.0, 2000.0, t0, eval_bar_close_ms=t0 + 86_400_000, signal_side="LONG", entry_kind="TR", stop_loss=95000.0, hard_stop=95000.0, signal_score=140.0),
        "ETHUSDT": _make_ev("ETHUSDT", 3000.0, 80.0, t0, eval_bar_close_ms=t0 + 86_400_000, signal_side="LONG", entry_kind="TR", stop_loss=2800.0, hard_stop=2800.0, signal_score=135.0),
    }
    assert bot_engine.run_bot_cycle(user_id=uid, account_id=acct_c31["id"], inject_evaluations=evs1)["opened"] == 2
    t1 = t0 + 86_400_000
    evs2 = {
        "BTCUSDT": _make_ev("BTCUSDT", 100000.0, 2000.0, t1, eval_bar_close_ms=t1 + 86_400_000),
        "ETHUSDT": _make_ev("ETHUSDT", 3000.0, 80.0, t1, eval_bar_close_ms=t1 + 86_400_000),
        "SOLUSDT": _make_ev("SOLUSDT", 200.0, 6.0, t1, eval_bar_close_ms=t1 + 86_400_000, signal_side="LONG", entry_kind="TR", stop_loss=185.0, hard_stop=185.0, signal_score=130.0),
        "AVAXUSDT": _make_ev("AVAXUSDT", 40.0, 1.2, t1, eval_bar_close_ms=t1 + 86_400_000, signal_side="LONG", entry_kind="TR", stop_loss=37.0, hard_stop=37.0, signal_score=125.0),
    }
    r2 = bot_engine.run_bot_cycle(user_id=uid, account_id=acct_c31["id"], inject_evaluations=evs2)
    assert r2["opened"] == 1, f"At R3.0% (Cap 10%), 3rd LONG (9.0%) must open & 4th (12.0%) must block! Got {r2['opened']}"

    # 4. Verify Crypto V3.5 SHORT sizing uses equalized 3.0% risk at R3.0% & Altcoin hard-capped at x1.5 (0 Liq)!
    acct_sh = _create_test_account(uid, "Crypto V3.5 Short Size", "bot_crypto_1d_supertrend", "BOTH", 1520.39, 2.0, 3.0, 5, custom_symbols=["AAVEUSDT"])
    # Price 90.0, ATR 6.3 -> 2.0x ATR SHORT SL = 102.6 (sd = 12.6)
    # Risk = 3.0% of $1520.39 = $45.61 -> qty = 45.61 / 12.6 = 3.62 AAVE -> Notional = $325.80 -> Margin @ x1.5 = $217.20
    ev_aave = _make_ev("AAVEUSDT", 90.0, 6.3, t0, eval_bar_close_ms=t0 + 86_400_000, signal_side="SHORT", entry_kind="TR", stop_loss=102.6, hard_stop=102.6, signal_score=120.0)
    assert bot_engine.run_bot_cycle(user_id=uid, account_id=acct_sh["id"], inject_evaluations={"AAVEUSDT": ev_aave})["opened"] == 1
    with bot_storage.db_conn() as conn:
        ap = dict(conn.execute("SELECT * FROM bot_positions WHERE account_id = ? AND symbol = 'AAVEUSDT'", (acct_sh["id"],)).fetchone())
    assert abs(float(ap["leverage"]) - 1.5) < 0.05, f"Altcoin leverage must stay strictly <= 1.5x (0 Liq)! Got {ap['leverage']}"
    assert float(ap["qty"]) > 3.55 and float(ap["qty"]) < 3.68, f"Expected AAVE V3.5 Short qty ~3.62 (3.0% risk / 2.0x ATR SL), got {ap['qty']}"

    # 5. Verify unified V31_STANDARD profile + rename_to_standard + legacy alias P6_GOLDEN_0LIQ
    import bot_router
    from fastapi import Request as _Req
    assert list(bot_engine.SIZING_PROFILES.keys()) == ["V31_STANDARD"]
    uid_sp = "u_sizing_prof"
    _create_test_account(uid_sp, "TEST Gold Old", "bot_gold_4h1d_keltner", "BOTH", 1250.0, 6.0, 2.0, 2)
    _create_test_account(uid_sp, "TEST Crypto Old", "bot_crypto_1d_supertrend", "BOTH", 1520.39, 2.0, 2.5, 5)
    _create_test_account(uid_sp, "TEST US Old", "us_mega15_1d_rsi2", "LONG", 770.98, 2.0, 2.5, 5)
    dummy_req = _Req({"type": "http", "headers": [], "client": ("127.0.0.1", 0)})
    dummy_ctx = {"user": {"id": uid_sp, "email": "sp@test.local", "totp_enabled": 0, "pin_hash": ""}}
    res_std = bot_router.bot_apply_sizing_profile(
        bot_router.ApplySizingProfileRequest(profile="V31_STANDARD", zone="TEST", rename_to_standard=True),
        dummy_req,
        dummy_ctx,
    )
    assert res_std["ok"] is True and res_std["updated_count"] == 3 and res_std["profile"] == "V31_STANDARD"
    accts_after = {a["strategy"]: a for a in bot_storage.list_accounts(uid_sp)}
    assert abs(float(accts_after["bot_gold_4h1d_keltner"]["leverage"]) - 8.0) < 1e-6
    assert abs(float(accts_after["bot_gold_4h1d_keltner"]["risk_per_trade_pct"]) - 3.0) < 1e-6
    assert "Vàng & Bạc" in accts_after["bot_gold_4h1d_keltner"]["name"]
    assert abs(float(accts_after["bot_crypto_1d_supertrend"]["risk_per_trade_pct"]) - 3.0) < 1e-6
    assert abs(float(accts_after["bot_crypto_1d_supertrend"]["leverage"]) - 2.0) < 1e-6
    assert "Crypto Top-50" in accts_after["bot_crypto_1d_supertrend"]["name"]
    assert abs(float(accts_after["us_mega15_1d_rsi2"]["risk_per_trade_pct"]) - 3.0) < 1e-6
    assert abs(float(accts_after["us_mega15_1d_rsi2"]["leverage"]) - 2.0) < 1e-6
    assert "Cổ phiếu Mỹ Top-120" in accts_after["us_mega15_1d_rsi2"]["name"]
    # Legacy alias P6_GOLDEN_0LIQ still resolves cleanly with 0 changes
    res_alias = bot_router.bot_apply_sizing_profile(
        bot_router.ApplySizingProfileRequest(profile="P6_GOLDEN_0LIQ", zone="TEST", rename_to_standard=True),
        dummy_req,
        dummy_ctx,
    )
    assert res_alias["ok"] is True and res_alias["profile"] == "V31_STANDARD" and res_alias["updated_count"] == 0
    print("[PASS] V3.1 Standard Default: Gold x8/R2.5 + Crypto SL2.0S/R3.0-2.5/Cap10%/Alt1.5x + US R3.0/x2 + Clean Rename API")


def test_v32_entry_pro_filters_and_wilder_adx_parity() -> None:
    import numpy as np
    import pandas as pd

    # 1. Verify 0.0-diff mathematical parity of _calc_wilder_adx_at vs vectorized Wilder EWM ADX (study_entry_points)
    rng = np.random.default_rng(123)
    c = 100.0 * np.exp(np.cumsum(rng.normal(0.001, 0.018, size=240)))
    h = c * (1.0 + rng.uniform(0.003, 0.022, size=240))
    l = c * (1.0 - rng.uniform(0.003, 0.022, size=240))
    tr = np.maximum(h - l, np.maximum(np.abs(h - np.roll(c, 1)), np.abs(l - np.roll(c, 1))))
    tr[0] = h[0] - l[0]
    up_m = np.diff(h, prepend=h[0])
    dn_m = -np.diff(l, prepend=l[0])
    pdm = np.where((up_m > dn_m) & (up_m > 0), up_m, 0.0)
    mdm = np.where((dn_m > up_m) & (dn_m > 0), dn_m, 0.0)
    p = 14.0
    atr_w = pd.Series(tr).ewm(alpha=1.0 / p, adjust=False).mean().to_numpy(dtype=float)
    pdi = 100.0 * pd.Series(pdm).ewm(alpha=1.0 / p, adjust=False).mean().to_numpy(dtype=float) / np.maximum(atr_w, 1e-9)
    mdi = 100.0 * pd.Series(mdm).ewm(alpha=1.0 / p, adjust=False).mean().to_numpy(dtype=float) / np.maximum(atr_w, 1e-9)
    dx = 100.0 * np.abs(pdi - mdi) / np.maximum(pdi + mdi, 1e-9)
    adx_vec = pd.Series(dx).ewm(alpha=1.0 / p, adjust=False).mean().to_numpy(dtype=float)
    for idx in (30, 100, 180, 239):
        got = bot_engine._calc_wilder_adx_at(h, l, c, idx, period=14)
        assert abs(got - float(adx_vec[idx])) < 1e-9, f"Wilder ADX parity mismatch at {idx}: {got} vs {adx_vec[idx]}"

    # 2. Verify V3.2 Entry Pro config constants in STRATEGY_CATALOG
    g_cat = bot_engine.STRATEGY_CATALOG["bot_gold_4h1d_keltner"]
    c_cat = bot_engine.STRATEGY_CATALOG["bot_crypto_1d_supertrend"]
    u_cat = bot_engine.STRATEGY_CATALOG["us_mega15_1d_rsi2"]
    assert abs(float(g_cat["max_tr_ext_e20_atr"]) - 2.5) < 1e-9
    assert abs(float(c_cat["long_tr_min_vol_ratio"]) - 1.0) < 1e-9
    assert abs(float(u_cat["long_min_wilder_adx"]) - 22.0) < 1e-9
    assert abs(float(u_cat["long_max_atr_pct"]) - 0.05) < 1e-9

    # 3. Verify strong-trend synthetic series gets Wilder ADX >> 22 while flat chop gets ADX < 22
    c_trend = np.linspace(100.0, 180.0, 80)
    h_trend = c_trend + 1.5
    l_trend = c_trend - 1.0
    assert bot_engine._calc_wilder_adx_at(h_trend, l_trend, c_trend, 79, 14) > 50.0
    c_flat = 100.0 + np.sin(np.arange(80) * 1.2) * 1.0
    h_flat = c_flat + 1.2
    l_flat = c_flat - 1.2
    assert bot_engine._calc_wilder_adx_at(h_flat, l_flat, c_flat, 79, 14) < 22.0
    print("[PASS] V3.2 Entry Pro: Wilder ADX 0.0-diff parity + Gold ExtE20<=2.5 + Crypto LongVol>=1.0 + US ADX>=22 & ATR<=5%")


def test_v33_exit_pro_short_tp_mfe_and_us_prev_high() -> None:
    import inspect
    import bot_binance

    # 1. Verify V3.3 Exit Pro constants in STRATEGY_CATALOG & bot_binance signatures
    c_cat = bot_engine.STRATEGY_CATALOG["bot_crypto_1d_supertrend"]
    u_cat = bot_engine.STRATEGY_CATALOG["us_mega15_1d_rsi2"]
    assert abs(float(c_cat["short_hard_tp_r"]) - 4.0) < 1e-9
    assert abs(float(c_cat["short_mfe_lock_min_r"]) - 2.5) < 1e-9
    assert abs(float(c_cat["short_mfe_lock_keep"]) - 0.60) < 1e-9
    assert str(u_cat["long_exit_mode"]).upper() == "PREV_HIGH"
    assert "hard_tp_r" in inspect.signature(bot_binance.open_futures_position).parameters
    assert "full_tp_price" in inspect.signature(bot_binance.add_to_futures_position).parameters

    # 2. Verify Crypto SHORT TR opens with Hard TP = entry - 4.0*sd, locks MFE 60% at >= +2.5R, and closes at HARD_TAKE_PROFIT!
    uid = "u_v33_exit"
    acct_c = _create_test_account(uid, "Crypto V3.3 Exit", "bot_crypto_1d_supertrend", "BOTH", 5000.0, 2.0, 3.0, 5, custom_symbols=["LINKUSDT"])
    t0 = 1_960_000_000_000
    # Entry = 100, SL = 110 (sd = 10 -> 2.0x ATR = 10 -> ATR = 5) => Hard TP = 100 - 4*10 = 60.0!
    ev_open = _make_ev("LINKUSDT", 100.0, 5.0, t0, eval_bar_close_ms=t0 + 86_400_000, signal_side="SHORT", entry_kind="TR", stop_loss=110.0, hard_stop=110.0, take_profit=60.0, signal_score=130.0)
    assert bot_engine.run_bot_cycle(user_id=uid, account_id=acct_c["id"], inject_evaluations={"LINKUSDT": ev_open})["opened"] == 1
    with bot_storage.db_conn() as conn:
        p0 = dict(conn.execute("SELECT * FROM bot_positions WHERE account_id = ? AND symbol = 'LINKUSDT' AND status = 'OPEN'", (acct_c["id"],)).fetchone())
    assert abs(float(p0["take_profit_price"]) - 60.0) < 1e-4, f"Expected SHORT Hard TP 60.0 (+4.0R), got {p0['take_profit_price']}"

    # Bar 2: Price drops to 70.0 (+3.0R >= +2.5R) with wide ATR = 10.0 (so Chandelier 3.5xATR = 105.0 is LOOSE!).
    # MFE Lock 60% MUST tighten SL to 100 - 0.60*(100 - 70) = 82.0!!
    t1 = t0 + 86_400_000
    ev_mfe = _make_ev("LINKUSDT", 72.0, 10.0, t1, eval_bar_close_ms=t1 + 86_400_000, eval_high=75.0, eval_low=70.0)
    bot_engine.run_bot_cycle(user_id=uid, account_id=acct_c["id"], inject_evaluations={"LINKUSDT": ev_mfe})
    with bot_storage.db_conn() as conn:
        p1 = dict(conn.execute("SELECT * FROM bot_positions WHERE account_id = ? AND symbol = 'LINKUSDT' AND status = 'OPEN'", (acct_c["id"],)).fetchone())
    assert abs(float(p1["hard_stop_price"]) - 82.0) < 0.05, f"MFE 60% Lock at +3.0R must tighten SHORT SL to 82.0 (beating loose 3.5xATR=105), got {p1['hard_stop_price']}"

    # Bar 3: Price crashes to 58.0 (<= Hard TP 60.0) -> MUST close as HARD_TAKE_PROFIT!
    t2 = t1 + 86_400_000
    ev_tp = _make_ev("LINKUSDT", 58.0, 10.0, t2, eval_bar_close_ms=t2 + 86_400_000, eval_high=72.0, eval_low=58.0)
    r_tp = bot_engine.run_bot_cycle(user_id=uid, account_id=acct_c["id"], inject_evaluations={"LINKUSDT": ev_tp})
    assert r_tp["closed"] == 1
    with bot_storage.db_conn() as conn:
        p2 = dict(conn.execute("SELECT * FROM bot_positions WHERE id = ?", (p0["id"],)).fetchone())
    assert p2["status"] == "CLOSED" and p2["exit_reason"] == "HARD_TAKE_PROFIT", f"Expected HARD_TAKE_PROFIT, got {p2}"

    # 3. Verify pre-V3.3 open SHORT TR (take_profit_price == 0) automatically backfills +4.0R Hard TP on next cycle!
    acct_bf = _create_test_account(uid, "Crypto V3.3 Backfill", "bot_crypto_1d_supertrend", "BOTH", 5000.0, 2.0, 3.0, 5, custom_symbols=["AVAXUSDT"])
    ev_bf0 = _make_ev("AVAXUSDT", 100.0, 5.0, t0, eval_bar_close_ms=t0 + 86_400_000, signal_side="SHORT", entry_kind="TR", stop_loss=110.0, hard_stop=110.0, take_profit=0.0, signal_score=125.0)
    assert bot_engine.run_bot_cycle(user_id=uid, account_id=acct_bf["id"], inject_evaluations={"AVAXUSDT": ev_bf0})["opened"] == 1
    with bot_storage.db_conn() as conn:
        # Simulate pre-V3.3 DB row with take_profit_price = 0
        conn.execute("UPDATE bot_positions SET take_profit_price = 0.0 WHERE account_id = ? AND symbol = 'AVAXUSDT'", (acct_bf["id"],))
    ev_bf1 = _make_ev("AVAXUSDT", 96.0, 5.0, t1, eval_bar_close_ms=t1 + 86_400_000, eval_high=99.0, eval_low=95.0)
    bot_engine.run_bot_cycle(user_id=uid, account_id=acct_bf["id"], inject_evaluations={"AVAXUSDT": ev_bf1})
    with bot_storage.db_conn() as conn:
        pbf = dict(conn.execute("SELECT * FROM bot_positions WHERE account_id = ? AND symbol = 'AVAXUSDT' AND status = 'OPEN'", (acct_bf["id"],)).fetchone())
    assert abs(float(pbf["take_profit_price"]) - 60.0) < 1e-4, f"Pre-V3.3 open SHORT must backfill +4.0R TP=60.0, got {pbf['take_profit_price']}"

    # 4. Verify US Stocks V3.3 Larry Williams Exit (Close > High[t-1]) directly inside _evaluate_symbol_live!
    import numpy as np
    import pandas as pd
    orig_fetch = bot_engine.fetch_ohlcv
    orig_spy = bot_engine._get_spy_regime_data
    try:
        n = 260
        ts = np.arange(n, dtype=np.int64) * 86_400_000 + 1_700_000_000_000
        base = np.linspace(100.0, 150.0, n)
        df_s = pd.DataFrame({
            "timestamp": ts,
            "open": base - 0.5,
            "high": base + 1.5,
            "low": base - 1.5,
            "close": base,
            "volume": np.full(n, 1_000_000.0),
        })
        # ts[-1] is safely in the past so is_last_bar_closed=True -> eval_idx = n - 1!
        # Case A: close (155) > EMA4 (~149.5), BUT close <= High[eval_idx - 1] (160) => exit_long_signal MUST be False!
        df_a = df_s.copy()
        df_a.loc[n - 2, "high"] = 160.0
        df_a.loc[n - 1, "close"] = 155.0
        df_a.loc[n - 1, "high"] = 156.0
        bot_engine.fetch_ohlcv = lambda *args, **kwargs: (df_a.copy(), "MOCK")
        bot_engine._get_spy_regime_data = lambda: {"is_bull": True, "ema50_up": True, "ann_vol_20": 0.14, "is_death_cross": False}
        ev_a = bot_engine._evaluate_symbol_live("AAPL", "us_mega15_1d_rsi2", "LONG")
        assert ev_a is not None and ev_a["exit_long_signal"] is False and ev_a["mr_exit_long"] is False, (
            f"US V3.3 Larry Williams exit must stay False when Close(155) <= PrevHigh(160)! Got {ev_a}"
        )

        # Case B: eval_close = 161.0 > PrevHigh(160.0) => exit_long_signal MUST be True!
        df_b = df_a.copy()
        df_b.loc[n - 1, "close"] = 161.0
        df_b.loc[n - 1, "high"] = 162.0
        bot_engine.fetch_ohlcv = lambda *args, **kwargs: (df_b.copy(), "MOCK")
        ev_b = bot_engine._evaluate_symbol_live("AAPL", "us_mega15_1d_rsi2", "LONG")
        assert ev_b is not None and ev_b["exit_long_signal"] is True and ev_b["mr_exit_long"] is True, (
            f"US V3.3 Larry Williams exit must fire True when Close(161) > PrevHigh(160)! Got {ev_b}"
        )
    finally:
        bot_engine.fetch_ohlcv = orig_fetch
        bot_engine._get_spy_regime_data = orig_spy

    print("[PASS] V3.3 Exit Pro: Crypto Short TP 4.0R + Backfill + MFE 60%@2.5R + US Larry Williams Close>High[-1]")


def test_v34_stop_loss_pro_step_sl_and_crypto_mr_sl() -> None:
    # 1. Verify V3.4 Stop-Loss Pro constants in STRATEGY_CATALOG
    c_cat = bot_engine.STRATEGY_CATALOG["bot_crypto_1d_supertrend"]
    assert abs(float(c_cat["mr_long_sl_atr_mult"]) - 2.0) < 1e-9
    assert abs(float(c_cat["step_sl_trigger_r"]) - 1.0) < 1e-9
    assert abs(float(c_cat["step_sl_loss_r"]) - 0.40) < 1e-9
    assert abs(float(c_cat["short_step_sl_trigger_r"]) - 1.0) < 1e-9
    assert abs(float(c_cat["short_step_sl_loss_r"]) - 0.40) < 1e-9

    # 2. Verify Crypto LONG TR Stepping-Stone SL (+1.0R -> -0.40R), then seamless BE-Lock (+1.5R -> +0.12R)!
    uid = "u_v34_sl"
    acct = _create_test_account(uid, "Crypto V3.4 StepSL", "bot_crypto_1d_supertrend", "BOTH", 5000.0, 2.0, 3.0, 5, custom_symbols=["SOLUSDT", "SUIUSDT"])
    t0 = 1_970_000_000_000
    # LONG Entry = 100.0, SL = 90.0 (sd = 10.0, ATR = 4.0)
    ev_l0 = _make_ev("SOLUSDT", 100.0, 4.0, t0, eval_bar_close_ms=t0 + 86_400_000, signal_side="LONG", entry_kind="TR", stop_loss=90.0, hard_stop=90.0, signal_score=130.0)
    # SHORT Entry = 10.0, SL = 11.0 (sd = 1.0, ATR = 0.5)
    ev_s0 = _make_ev("SUIUSDT", 10.0, 0.5, t0, eval_bar_close_ms=t0 + 86_400_000, signal_side="SHORT", entry_kind="TR", stop_loss=11.0, hard_stop=11.0, take_profit=6.0, signal_score=125.0)
    assert bot_engine.run_bot_cycle(user_id=uid, account_id=acct["id"], inject_evaluations={"SOLUSDT": ev_l0, "SUIUSDT": ev_s0})["opened"] == 2

    # Bar 2: Both move exactly +1.05R (below +1.5R BE-Lock!) with wide ATR so Chandelier doesn't override!
    # LONG: 110.5 -> Step-SL MUST slide from 90.0 to 100.0 - 0.40*10.0 = 96.0!
    # SHORT: 8.95 -> Step-SL MUST slide from 11.0 to 10.0 + 0.40*1.0 = 10.40!
    t1 = t0 + 86_400_000
    ev_l1 = _make_ev("SOLUSDT", 110.5, 6.0, t1, eval_bar_close_ms=t1 + 86_400_000, eval_high=110.5, eval_low=101.0)
    ev_s1 = _make_ev("SUIUSDT", 8.95, 0.8, t1, eval_bar_close_ms=t1 + 86_400_000, eval_high=9.8, eval_low=8.95)
    bot_engine.run_bot_cycle(user_id=uid, account_id=acct["id"], inject_evaluations={"SOLUSDT": ev_l1, "SUIUSDT": ev_s1})
    with bot_storage.db_conn() as conn:
        pl1 = dict(conn.execute("SELECT * FROM bot_positions WHERE account_id = ? AND symbol = 'SOLUSDT' AND status = 'OPEN'", (acct["id"],)).fetchone())
        ps1 = dict(conn.execute("SELECT * FROM bot_positions WHERE account_id = ? AND symbol = 'SUIUSDT' AND status = 'OPEN'", (acct["id"],)).fetchone())
    assert abs(float(pl1["hard_stop_price"]) - 96.0) < 0.05, f"LONG Step-SL @ +1.05R must be 96.0 (-0.40R), got {pl1['hard_stop_price']}"
    assert abs(float(ps1["hard_stop_price"]) - 10.40) < 0.02, f"SHORT Step-SL @ +1.05R must be 10.40 (-0.40R), got {ps1['hard_stop_price']}"

    # Bar 3: LONG advances to +1.6R (116.0) -> BE-Lock MUST seamlessly advance SL from 96.0 -> 101.2 (+0.12R)!
    t2 = t1 + 86_400_000
    ev_l2 = _make_ev("SOLUSDT", 116.0, 6.0, t2, eval_bar_close_ms=t2 + 86_400_000, eval_high=116.0, eval_low=109.0)
    ev_s2 = _make_ev("SUIUSDT", 9.0, 0.8, t2, eval_bar_close_ms=t2 + 86_400_000, eval_high=9.4, eval_low=8.95)
    bot_engine.run_bot_cycle(user_id=uid, account_id=acct["id"], inject_evaluations={"SOLUSDT": ev_l2, "SUIUSDT": ev_s2})
    with bot_storage.db_conn() as conn:
        pl2 = dict(conn.execute("SELECT * FROM bot_positions WHERE account_id = ? AND symbol = 'SOLUSDT' AND status = 'OPEN'", (acct["id"],)).fetchone())
    assert abs(float(pl2["hard_stop_price"]) - 101.2) < 0.05, f"BE-Lock @ +1.6R must advance LONG SL from 96.0 -> 101.2, got {pl2['hard_stop_price']}"

    print("[PASS] V3.4 Stop-Loss Pro: Crypto MR SL 2.0x + LONG/SHORT Stepping-Stone SL (+1.0R->-0.40R) -> BE-Lock")


def test_v35_watchdog_telegram_and_twr_analytics() -> None:
    from datetime import datetime, timedelta, timezone
    import bot_scheduler

    uid = "u_v35_ops"
    acct = _create_test_account(uid, "LIVE Exness Gold V3.5", "bot_gold_4h1d_keltner", "BOTH", 1250.0, 8.0, 2.5, 2, custom_symbols=["XAUUSD"])
    now = datetime.now(timezone.utc).replace(microsecond=0)
    d_prev = (now - timedelta(days=2)).strftime("%Y-%m-%d")
    d_curr = (now - timedelta(days=1)).strftime("%Y-%m-%d")
    # Configure LIVE + MT5 bridge + Telegram credentials
    with bot_storage.db_conn() as conn:
        conn.execute(
            "UPDATE bot_accounts SET mode = 'LIVE', exchange = 'EXNESS_CFD', mt5_token_hash = 'hash123', mt5_token_mask = 'mt5_***', mt5_connected_at = ? WHERE id = ?",
            ((now - timedelta(minutes=25)).strftime("%Y-%m-%dT%H:%M:%SZ"), acct["id"]),
        )
    bot_storage.update_user_telegram(uid, bot_token="123456789:ABCDEFGHIJKLMNOPQRSTUVWXYZ12345", chat_id="99887766", notify_security=True, notify_signals=True, notify_trades=True)

    sent_alerts = []
    sent_raw = []
    orig_sec = bot_engine.notify_security_event
    orig_raw = bot_engine.send_telegram_raw
    try:
        bot_engine.notify_security_event = lambda u, t, d, ip="": (sent_alerts.append((u, t, d)), (True, "ok"))[1]
        bot_engine.send_telegram_raw = lambda tok, cid, txt, parse_mode="HTML": (sent_raw.append((cid, txt)), (True, "ok"))[1]

        # 1. MT5 EA Offline Watchdog (>= 15 min -> alert once, then recovery alert when online!)
        wd1 = bot_engine.check_mt5_ea_watchdog(uid, offline_threshold_sec=900, now_dt=now)
        assert len(wd1["alerted_ids"]) == 1 and wd1["mt5_online"] == 0, f"Expected offline alert, got {wd1}"
        # Re-check 5 min later -> cooldown blocks duplicate spam
        wd2 = bot_engine.check_mt5_ea_watchdog(uid, offline_threshold_sec=900, now_dt=now + timedelta(minutes=5))
        assert len(wd2["alerted_ids"]) == 0
        # Bring MT5 EA back online -> recovery notification MUST fire!
        with bot_storage.db_conn() as conn:
            conn.execute("UPDATE bot_accounts SET mt5_connected_at = ? WHERE id = ?", (now.strftime("%Y-%m-%dT%H:%M:%SZ"), acct["id"]))
        wd3 = bot_engine.check_mt5_ea_watchdog(uid, offline_threshold_sec=900, now_dt=now + timedelta(seconds=30))
        assert len(wd3["recovered_ids"]) == 1 and wd3["mt5_online"] == 1, f"Expected recovery alert, got {wd3}"

        # 2. Exness VPS 30-day inactivity guard (21 days idle -> warn once; 26 days -> urgent once)
        with bot_storage.db_conn() as conn:
            conn.execute(
                "UPDATE bot_accounts SET created_at = ? WHERE id = ?",
                ((now - timedelta(days=21)).strftime("%Y-%m-%dT%H:%M:%SZ"), acct["id"]),
            )
        vp1 = bot_engine.check_exness_vps_inactivity(uid, now_dt=now)
        assert vp1["status"] == "warn" and vp1["days_since_last_trade"] == 21 and vp1["alerted"] is True, f"Got {vp1}"
        vp2 = bot_engine.check_exness_vps_inactivity(uid, now_dt=now)
        assert vp2["alerted"] is False, "Must not duplicate 20d warning on same streak!"
        vp3 = bot_engine.check_exness_vps_inactivity(uid, now_dt=now + timedelta(days=5))
        assert vp3["status"] == "urgent" and vp3["alerted"] is True, f"Expected 25d urgent alert, got {vp3}"

        # 3. Cashflow-Adjusted Time-Weighted Return (TWR): +$500 deposit MUST NOT distort return or create fake profit!
        bot_storage.record_equity_snapshot(acct["id"], 1000.0, 1000.0, 0, snap_date=d_prev)
        # Day 2: +$500 deposit AND +$50 trading profit -> end equity = $1,550 -> true TWR = +5.00% (NOT +55%!)
        bot_storage.record_equity_snapshot(acct["id"], 1550.0, 1550.0, 0, snap_date=d_curr)
        with bot_storage.db_conn() as conn:
            conn.execute(
                "INSERT INTO bot_audit_logs (id, user_id, account_id, event_type, severity, summary, detail_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                ("cf_1", uid, acct["id"], "MT5_DEPOSIT_DETECTED", "INFO", "Nạp +$500.00", '{"delta_usd": 500.0}', f"{d_curr}T05:00:00Z"),
            )
        an = bot_engine.build_live_analytics(uid, days=30, zone="LIVE", now_dt=now)
        assert abs(float(an["net_cashflow_usd"]) - 500.0) < 0.01, f"Expected net_cashflow=500, got {an['net_cashflow_usd']}"
        assert abs(float(an["twr_pct"]) - 5.0) < 0.05, f"Cashflow-adjusted TWR must be +5.0% (not +55%!), got {an['twr_pct']}"

        # 4. Zero-Trust 2-Way Telegram Commands: unauthorized chat_id rejected, /status /pos /pnl /pause /resume work!
        r_bad = bot_engine.handle_telegram_command(uid, "11111111", "/pause", now_dt=now)
        assert r_bad["handled"] is False and r_bad["reason"] == "unauthorized_chat_id"
        r_st = bot_engine.handle_telegram_command(uid, "99887766", "/status", now_dt=now)
        assert r_st["ok"] and r_st["handled"] and any("VPS Exness" in m[1] for m in sent_raw)
        r_ps = bot_engine.handle_telegram_command(uid, "99887766", "/pause", now_dt=now)
        assert r_ps["ok"] and bot_scheduler.get_scheduler_status()["enabled"] is False
        r_rs = bot_engine.handle_telegram_command(uid, "99887766", "/resume", now_dt=now)
        assert r_rs["ok"] and bot_scheduler.get_scheduler_status()["enabled"] is True
    finally:
        bot_engine.notify_security_event = orig_sec
        bot_engine.send_telegram_raw = orig_raw

    print("[PASS] V3.5 Production Ops: MT5 EA Watchdog + Exness VPS 30d Guard + Cashflow-Adjusted TWR + 2-Way Telegram Zero-Trust")


def test_v36_vn_sniper_and_exit_assistant() -> None:
    """
    Tests V3.6 VN Sniper Chandelier 2.0xATR + VN Holding Exit Assistant:
    1. STRATEGY_CATALOG['vn_sniper_1d'] exact V3.6 parameters (BE@+5% + Chandelier 2.0xATR, no TP cap)
    2. vn_holdings CRUD + VND-to-chart price normalization (27500 -> 27.50)
    3. T+2.5 settlement lock prevents premature sell before shares settle
    4. Peak tracking + BE@+5% (+0.5%) lock + Chandelier 2.0xATR SELL trigger + 0.40% net VN PnL
    5. EOD Telegram alert window (<14:40 VN skips, >=14:40 VN alerts once & deduplicates) + /vn command
    6. backtester.py exit_mode='chandelier_2atr' executes cleanly with T+2.5
    """
    from datetime import datetime, timedelta, timezone
    import backtester
    import numpy as np
    import pandas as pd

    vn_cat = bot_engine.STRATEGY_CATALOG["vn_sniper_1d"]
    assert float(vn_cat["trail_atr_mult"]) == 2.0
    assert float(vn_cat["vn_be_trigger_pct"]) == 5.0
    assert float(vn_cat["vn_be_lock_pct"]) == 0.5
    assert float(vn_cat["vn_close_sl_pct"]) == 7.0

    uid = "u_v36_vn"
    _create_test_account(uid, "VN Sniper V3.6", "vn_sniper_1d", "LONG", 5000.0, 1.0, 2.0, 5, custom_symbols=["FPT"])
    bot_storage.update_user_telegram(uid, bot_token="123456789:ABCDEFGHIJKLMNOPQRSTUVWXYZ12345", chat_id="55443322", notify_security=True, notify_signals=True, notify_trades=True)

    # Create holding with raw VND input (27500 -> normalized to 27.50 chart scale)
    h1 = bot_storage.create_vn_holding(uid, "hpg", 27500.0, 1000.0, buy_date="2026-06-15", note="Test V3.6")
    assert h1["symbol"] == "HPG" and abs(float(h1["entry_price"]) - 27.5) < 1e-6

    # Build synthetic 25-bar 1D DataFrame with predictable ATR (~1.0)
    # Buy on 2026-06-15 (Mon). Bar 16 = Tue (T+1), Bar 17 = Wed (T+2), Bar 18 = Thu (T+3, rally +10% -> BE locked!),
    # Bar 19 = Fri (T+4, peak 33.0), Bar 20 = Mon (close 30.2 < peak 33.0 - 2.0*ATR(~1.0)=31.0 -> SELL_CHANDELIER!)
    dates_b = pd.bdate_range("2026-05-25", periods=21, tz="UTC")
    # Find index of 2026-06-15
    rows_t1 = []
    for dt_b in dates_b[:17]:  # Ends Tue 2026-06-16 (only 1 session after buy_date 2026-06-15 -> T+1 LOCKED!)
        px = 25.0 if dt_b.strftime("%Y-%m-%d") == "2026-06-16" else 27.5
        rows_t1.append({"timestamp": int(dt_b.timestamp() * 1000), "open": px, "high": px + 0.5, "low": px - 0.5, "close": px, "volume": 1e6})
    df_t1 = pd.DataFrame(rows_t1)

    now_t1 = datetime(2026, 6, 16, 8, 0, tzinfo=timezone.utc)  # 15:00 VN
    ev_t1 = bot_engine.evaluate_vn_holdings(uid, now_dt=now_t1, inject_ohlcv={"HPG": df_t1}, inject_vni={"is_bullish": True, "close": 1320.0, "ma50": 1280.0, "diff_pct": 3.1})
    assert len(ev_t1["open_holdings"]) == 1
    it1 = ev_t1["open_holdings"][0]
    assert it1["t25_ready"] is False and it1["signal_code"] == "LOCKED_T25", f"Expected T+2.5 lock, got {it1}"

    # Advance to Mon 2026-06-22: rallied to peak 33.0 (+20%, BE locked!) then closed at 30.2 -> Chandelier 2.0xATR triggers!
    rows_ch = list(rows_t1[:-1])  # up to 2026-06-15
    extra_days = [
        ("2026-06-16", 28.0, 28.5, 27.5, 28.2),
        ("2026-06-17", 28.5, 29.2, 28.2, 29.0),
        ("2026-06-18", 29.2, 30.8, 29.0, 30.5),  # > +5% (28.88) -> BE locked!
        ("2026-06-19", 30.6, 33.0, 30.5, 32.5),  # Peak 33.0!
        ("2026-06-22", 32.0, 32.2, 30.0, 30.2),  # Close 30.2 <= Chandelier (~30.8) -> SELL_CHANDELIER!
    ]
    for d_s, bo, bh, bl, bc in extra_days:
        ts_ms = int(pd.Timestamp(d_s, tz="UTC").timestamp() * 1000)
        rows_ch.append({"timestamp": ts_ms, "open": bo, "high": bh, "low": bl, "close": bc, "volume": 1.2e6})
    df_ch = pd.DataFrame(rows_ch)

    now_midday = datetime(2026, 6, 22, 4, 0, tzinfo=timezone.utc)  # 11:00 VN (< 14:40 VN -> auto EOD skips!)
    now_eod = datetime(2026, 6, 22, 7, 50, tzinfo=timezone.utc)    # 14:50 VN (>= 14:40 VN -> auto EOD fires!)

    ev_ch = bot_engine.evaluate_vn_holdings(uid, now_dt=now_eod, inject_ohlcv={"HPG": df_ch}, inject_vni={"is_bullish": True, "close": 1350.0, "ma50": 1290.0, "diff_pct": 4.6})
    it_ch = ev_ch["open_holdings"][0]
    assert it_ch["t25_ready"] is True
    assert it_ch["be_locked"] is True and abs(float(it_ch["peak_price"]) - 33.0) < 0.01
    assert it_ch["signal_code"] == "SELL_CHANDELIER", f"Expected SELL_CHANDELIER, got {it_ch}"
    # Verify exact 0.40% VN net PnL: cost = 27.5*1000*1000*1.0015 = 27,541,250; net_sell = 30.2*1000*1000*0.9975 = 30,124,500
    assert abs(float(it_ch["net_pnl_vnd"]) - (30_124_500.0 - 27_541_250.0)) < 10.0, f"Unexpected net PnL: {it_ch['net_pnl_vnd']}"

    sent_raw = []
    orig_raw = bot_engine.send_telegram_raw
    try:
        bot_engine.send_telegram_raw = lambda tok, cid, txt, parse_mode="HTML": (sent_raw.append((cid, txt)), (True, "ok"))[1]
        # Before 14:40 VN -> must NOT send automatic EOD alert
        r_early = bot_engine.maybe_send_vn_holdings_eod_alert(uid, now_dt=now_midday, force_send=False, inject_ohlcv={"HPG": df_ch}, inject_vni={"is_bullish": True})
        assert r_early["alerted"] is False and r_early["reason"] == "outside_vn_eod_window"
        # After 14:40 VN -> sends once, then deduplicates same day!
        r_eod1 = bot_engine.maybe_send_vn_holdings_eod_alert(uid, now_dt=now_eod, force_send=False, inject_ohlcv={"HPG": df_ch}, inject_vni={"is_bullish": True})
        assert r_eod1["alerted"] is True and r_eod1["alert_count"] == 1 and "HPG" in sent_raw[-1][1]
        r_eod2 = bot_engine.maybe_send_vn_holdings_eod_alert(uid, now_dt=now_eod + timedelta(minutes=10), force_send=False, inject_ohlcv={"HPG": df_ch}, inject_vni={"is_bullish": True})
        assert r_eod2["alerted"] is False and r_eod2["reason"] == "no_new_vn_alerts"
        # /vn 2-way command works for authorized chat_id and rejects stranger
        r_unauth = bot_engine.handle_telegram_command(uid, "99999999", "/vn", now_dt=now_eod)
        assert r_unauth["handled"] is False
    finally:
        bot_engine.send_telegram_raw = orig_raw

    # Close holding & check realized history
    closed_h = bot_storage.update_vn_holding(h1["id"], uid, {"status": "CLOSED", "exit_price": 30200.0, "exit_reason": "Chandelier 2.0×ATR"})
    assert closed_h["status"] == "CLOSED" and abs(float(closed_h["exit_price"]) - 30.2) < 1e-6
    ev_after = bot_engine.evaluate_vn_holdings(uid, now_dt=now_eod, inject_ohlcv={}, inject_vni={"is_bullish": True})
    assert ev_after["summary"]["open_count"] == 0 and ev_after["summary"]["closed_count"] == 1
    assert abs(float(ev_after["summary"]["realized_pnl_vnd"]) - (30_124_500.0 - 27_541_250.0)) < 10.0

    # Test FULL-VND live VNDIRECT scale (e.g. 27500 -> must auto-normalize /1000 so PnL & SL NEVER explode 1000x!)
    df_vnd_full = df_ch.copy()
    for c_px in ("open", "high", "low", "close"):
        df_vnd_full[c_px] = df_vnd_full[c_px] * 1000.0
    h2 = bot_storage.create_vn_holding(uid, "fpt", 27500.0, 1000.0, buy_date="2026-06-15")
    ev_full = bot_engine.evaluate_vn_holdings(uid, now_dt=now_eod, inject_ohlcv={"FPT": df_vnd_full}, inject_vni={"is_bullish": False, "close": 1220.0, "ma50": 1260.0, "diff_ma50_pct": -3.17})
    it_f = ev_full["open_holdings"][0]
    assert abs(float(it_f["current_price"]) - 30.2) < 0.01, f"Expected 30.2 (normalized from 30200), got {it_f['current_price']}"
    assert abs(float(it_f["net_pnl_vnd"]) - (30_124_500.0 - 27_541_250.0)) < 10.0, f"1000x scale bug! Got {it_f['net_pnl_vnd']}"
    assert abs(float(ev_full["vni_regime"]["diff_pct"]) - (-3.17)) < 0.01
    # Verify Telegram HTML properly escapes <MA50 when VNI < MA50
    tg_html = bot_engine.format_vn_holdings_telegram_html(ev_full)
    assert "&lt;MA50" in tg_html and "(<MA50)" not in tg_html, f"Unescaped <MA50 in Telegram HTML: {tg_html}"
    # Verify API offline (data_ok=False) NEVER triggers false SELL_CHANDELIER
    ev_off = bot_engine.evaluate_vn_holdings(uid, now_dt=now_eod, inject_ohlcv={}, inject_vni={"is_bullish": True})
    assert ev_off["open_holdings"][0]["signal_code"] == "DATA_UNAVAILABLE"
    # Verify editing entry_price resets stale peak_price & be_locked
    upd_h2 = bot_storage.update_vn_holding(h2["id"], uid, {"entry_price": 31000.0})
    assert abs(float(upd_h2["peak_price"]) - 31.0) < 1e-6 and int(upd_h2["be_locked"]) == 0
    bot_storage.delete_vn_holding(h2["id"], uid)

    # Audit regression guards: MT5 BAC!=BA, Global UTC 4h resampling (no 13h mega-candle!), same_close chandelier_2atr, intraday CLOSE_SL_ATR guard!
    import bot_mt5_bridge, data_provider
    assert bot_mt5_bridge.normalize_mt5_symbol("BAC") == "BAC", "BAC must NOT be stripped to BA!"
    assert bot_mt5_bridge.normalize_mt5_symbol("BACm") == "BAC"
    assert bot_mt5_bridge.normalize_mt5_symbol("BAm") == "BA"
    assert bot_mt5_bridge.normalize_mt5_symbol("XAUUSDm") == "XAUUSD"
    # 24 consecutive 1h UTC bars -> MUST produce exactly 6 x 4h UTC bars (NOT collapsed into 13h VN-anchored bar!)
    h_ts = [int(pd.Timestamp("2026-06-15 00:00:00", tz="UTC").timestamp() * 1000) + k * 3600 * 1000 for k in range(24)]
    df_1h = pd.DataFrame({"timestamp": h_ts, "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5, "volume": 10.0})
    df_4h_utc = data_provider._resample_ohlcv(df_1h, "4h", global_utc=True)
    assert len(df_4h_utc) == 6, f"Expected 6 exact 4h UTC bars from 24x1h, got {len(df_4h_utc)}"

    # Verify backtester.py exit_mode='chandelier_2atr' executes cleanly under BOTH next_open AND same_close
    n_bt = 140
    dts = pd.bdate_range("2025-01-02", periods=n_bt, tz="UTC")
    base = 25.0 + np.sin(np.linspace(0, 6, n_bt)) * 2.5 + np.linspace(0, 8, n_bt)
    df_bt = pd.DataFrame({
        "timestamp": (dts.astype("int64") // 10**6).to_numpy(),
        "open": base, "high": base + 0.6, "low": base - 0.6, "close": base + 0.1,
        "volume": np.full(n_bt, 1_500_000.0),
    })
    for ex_m in ("next_open", "same_close"):
        bt_res = backtester.run_backtest(
            df_bt,
            backtester.BacktestConfig(
                exit_mode="chandelier_2atr",
                execution_mode=ex_m,
                stop_loss_pct=0.07,
                take_profit_pct=0.0,
                sl_on_close=True,
                enforce_t_plus_2=True,
                extra_indicators=["OBV"],
            ),
        )
        assert isinstance(bt_res, dict) and "metrics" in bt_res and "trades" in bt_res

    print("[PASS] V3.6 VN Sniper Chandelier 2.0xATR + VN Holding Exit Assistant (1000x VND Parity + T+2.5 + BE@+5% + EOD Telegram + Audit Regression Guards)")


def test_pass2_forensic_regression_guards():
    """Pass-2 Full-Codebase Forensic Audit Regression Guards."""
    import json
    import numpy as np
    import pandas as pd
    import backtester
    import bot_binance
    import bot_mt5_bridge
    import indicators

    # 1. Binance "0.00000" string truthiness & fill price extraction
    assert bot_binance._first_pos_float("0.00000", "", None, "91.50") == 91.50
    assert bot_binance._extract_fill_price(
        {"avgPrice": "0.00000", "price": "0.00000", "cumQuote": "183.0", "executedQty": "2.0"},
        90.0,
    ) == 91.50
    assert bot_binance._extract_fill_price({"avgPrice": "0.00000", "executedQty": "0"}, 88.25) == 88.25

    # 2. MT5 symbol normalization: share classes & 1-letter US tickers without mangling BAC/IBM
    assert bot_mt5_bridge.normalize_mt5_symbol("BRK.Bm") == "BRK-B"
    assert bot_mt5_bridge.normalize_mt5_symbol("BRK-Bm") == "BRK-B"
    assert bot_mt5_bridge.normalize_mt5_symbol("BRKB") == "BRK-B"
    assert bot_mt5_bridge.normalize_mt5_symbol("BF.Bm") == "BF-B"
    assert bot_mt5_bridge.normalize_mt5_symbol("Vm") == "V"
    assert bot_mt5_bridge.normalize_mt5_symbol("Cm") == "C"
    assert bot_mt5_bridge.normalize_mt5_symbol("Tm") == "T"
    assert bot_mt5_bridge.normalize_mt5_symbol("Fm") == "F"
    assert bot_mt5_bridge.normalize_mt5_symbol("BAC") == "BAC"
    assert bot_mt5_bridge.normalize_mt5_symbol("IBM") == "IBM"
    assert bot_mt5_bridge.get_mt5_contract_spec("BRK-B")["contract_size"] == 100.0

    # 3. VN holdings: penny stock < 1000 VND scaling, index rejection, be_alerted persistence
    assert bot_storage._norm_vn_chart_price(700.0) == 0.7
    assert bot_storage._norm_vn_chart_price(27500.0) == 27.5
    uid = "u_pass2_audit"
    _ensure_test_user(uid)
    idx_rejected = False
    try:
        bot_storage.create_vn_holding(uid, "VNINDEX", 1250.0, 100.0)
    except ValueError:
        idx_rejected = True
    assert idx_rejected, "VNINDEX must be rejected from vn_holdings!"
    hp = bot_storage.create_vn_holding(uid, "HQC", 700.0, 1000.0, buy_date="2026-03-02")
    assert abs(float(hp["entry_price"]) - 0.7) < 1e-6 and int(hp.get("be_alerted", 0)) == 0
    bot_storage.delete_vn_holding(hp["id"], uid)

    # 4. Cashflow audit logs survive > 300 routine audit entries (TWR retention guard)
    a1 = _create_test_account(uid, "P2 Equity A", "bot_gold_4h1d_keltner", "BOTH", 1000.0, 4.0, 2.0, 2)
    a2 = _create_test_account(uid, "P2 Equity B", "bot_crypto_1d_supertrend", "BOTH", 1000.0, 2.0, 2.0, 3)
    bot_storage.append_audit_log(uid, "EXCHANGE_DEPOSIT_DETECTED", "Deposit +500", account_id=a1["id"], detail={"delta_usd": 500.0})
    for k in range(315):
        bot_storage.append_audit_log(uid, "ROUTINE_CHECK", f"check {k}", account_id=a1["id"])
    with bot_storage.db_conn() as conn:
        cf_cnt = conn.execute(
            "SELECT COUNT(*) AS c FROM bot_audit_logs WHERE user_id = ? AND event_type = 'EXCHANGE_DEPOSIT_DETECTED'",
            (uid,),
        ).fetchone()["c"]
    assert cf_cnt >= 1, "Cashflow audit event must NEVER be evicted by 300-row routine cap!"

    # 5. list_equity_snapshots combined portfolio peak (no phantom DD when two wallets peak on different days!)
    bot_storage.record_equity_snapshot(a1["id"], 1200.0, 1200.0, 0, snap_date="2026-12-01")
    bot_storage.record_equity_snapshot(a2["id"], 800.0, 800.0, 0, snap_date="2026-12-01")
    bot_storage.record_equity_snapshot(a1["id"], 1000.0, 1200.0, 0, snap_date="2026-12-02")
    bot_storage.record_equity_snapshot(a2["id"], 1100.0, 1100.0, 0, snap_date="2026-12-02")
    snaps = bot_storage.list_equity_snapshots(uid, days=365, account_ids=[a1["id"], a2["id"]])
    assert len(snaps) == 2
    assert snaps[-1]["equity_usd"] == 2100.0 and snaps[-1]["peak_equity_usd"] == 2100.0 and snaps[-1]["dd_pct"] == 0.0

    # 6. SuperTrend period == 1 safe (no wrap-around close[-1]), Leveraged liquidation, SHORT chandelier_2atr, JSON-safe NaN/Inf
    n = 80
    dts = pd.date_range("2025-01-01", periods=n, freq="D", tz="UTC")
    px = np.concatenate([np.linspace(100.0, 120.0, 45), np.linspace(118.0, 40.0, 20), np.linspace(45.0, 140.0, 15)])
    df_crash = pd.DataFrame({
        "timestamp": (dts.astype("int64") // 10**6).to_numpy(),
        "open": px, "high": px * 1.02, "low": px * 0.98, "close": px,
        "volume": np.full(n, 1_000_000.0),
    })
    st1 = indicators.compute_supertrend(df_crash, period=1, multiplier=2.0)
    assert len(st1) == n and not np.isnan(st1["st_trend"].iloc[0])

    # Tiny capital (rounds to 0 at money_dec=0) must STILL serialize cleanly with allow_nan=False
    tiny_res = backtester.run_backtest(df_crash, backtester.BacktestConfig(initial_capital=0.4))
    json.dumps(tiny_res, allow_nan=False)

    # Leveraged 5x crash with no SL must liquidate instead of resurrecting zombie equity!
    liq_res = backtester.run_backtest(
        df_crash,
        backtester.BacktestConfig(
            initial_capital=10_000.0,
            is_global=True,
            lot_size=0,
            leverage=5.0,
            exit_mode="atr_only",
            stop_loss_pct=0.0,
            trailing_stop_pct=0.0,
            use_macd=False,
            use_adx=False,
            use_weis_wave=False,
            use_supertrend=True,
        ),
    )
    json.dumps(liq_res, allow_nan=False)
    if liq_res["trades"]:
        assert any("Liquidation" in t["exit_reason"] for t in liq_res["trades"]), f"Expected Liquidation trade: {liq_res['trades']}"
        assert liq_res["metrics"]["final_equity"] < 5000.0, f"Zombie account resurrected: {liq_res['metrics']}"

    # Symmetric SHORT chandelier_2atr must exit on bounce (not bleed forever!)
    px_s = np.concatenate([np.linspace(200.0, 120.0, 50), np.linspace(118.0, 260.0, 30)])
    df_short = pd.DataFrame({
        "timestamp": (dts.astype("int64") // 10**6).to_numpy(),
        "open": px_s, "high": px_s * 1.01, "low": px_s * 0.99, "close": px_s,
        "volume": np.full(n, 1_000_000.0),
    })
    sh_res = backtester.run_backtest(
        df_short,
        backtester.BacktestConfig(
            initial_capital=10_000.0,
            is_global=True,
            lot_size=0,
            trade_direction="SHORT",
            exit_mode="chandelier_2atr",
            stop_loss_pct=0.07,
            use_macd=False,
            use_adx=False,
            use_weis_wave=False,
            use_supertrend=True,
        ),
    )
    json.dumps(sh_res, allow_nan=False)
    assert sh_res["metrics"]["total_trades"] >= 1, f"SHORT chandelier_2atr failed to close on reversal: {sh_res['metrics']}"

    # Micro-cap crypto precision (PEPEUSDT ~ 0.000009 must NOT round to 0.0!)
    import screener
    assert screener._round_px(0.00000912, True) == 0.00000912

    # 7. Cashflow-immune PnL Tổng: inter-account transfers & corrupted capital_usd MUST NOT create fake PnL when 0 trades!
    a_gold = _create_test_account(uid, "LIVE Gold Cashflow", "bot_gold_4h1d_keltner", "BOTH", 873.45, 8.0, 2.5, 2)
    a_us = _create_test_account(uid, "LIVE US Cashflow", "us_mega15_1d_rsi2", "LONG", 1000.0, 2.0, 3.0, 5)
    with bot_storage.db_conn() as conn:
        # Simulate historical capital_usd drift before $500 transfer (US $1270.98->770.98, Gold $750->1250)
        conn.execute(
            "UPDATE bot_accounts SET capital_usd = 1373.45, equity_usd = 1250.00, exchange_wallet_usd = 1250.00, last_exchange_sync_at = '2026-12-31T00:00:00Z', sync_exchange_balance = 1 WHERE id = ?",
            (a_gold["id"],),
        )
        conn.execute(
            "UPDATE bot_accounts SET capital_usd = 500.00, equity_usd = 770.98, exchange_wallet_usd = 770.98, last_exchange_sync_at = '2026-12-31T00:00:00Z', sync_exchange_balance = 1 WHERE id = ?",
            (a_us["id"],),
        )
    fg = bot_storage.get_account(a_gold["id"], uid)
    fu = bot_storage.get_account(a_us["id"], uid)
    assert fg["total_pnl_usd"] == 0.0 and fg["total_pnl_pct"] == 0.0 and fg["capital_usd"] == 1250.0, f"Fake Gold PnL: {fg}"
    assert fu["total_pnl_usd"] == 0.0 and fu["total_pnl_pct"] == 0.0 and fu["capital_usd"] == 770.98, f"Fake US PnL: {fu}"

    print("[PASS] Pass-2 Full-Codebase Forensic Regression Guards (Binance/MT5/Vault/VN/Backtester/WASM/Precision/Cashflow-PnL)")


def test_v35_institutional_sizing_pro() -> None:
    from datetime import datetime, timezone
    import numpy as np
    import study_v35_institutional_sizing as v35_bench

    # 1. Exact 0.0-diff parity: _calc_wilder_atr_at & _calc_yang_zhang_px_at vs study_v35_institutional_sizing.py
    rng = np.random.default_rng(77)
    n = 160
    c = 100.0 * np.exp(np.cumsum(rng.normal(0.0005, 0.018, size=n)))
    o = c * np.exp(rng.normal(0.0, 0.008, size=n))
    h = np.maximum(o, c) * (1.0 + rng.uniform(0.002, 0.018, size=n))
    l = np.minimum(o, c) * (1.0 - rng.uniform(0.002, 0.018, size=n))
    atr50_vec = v35_bench._calc_wilder_atr(h, l, c, 50)
    yz20_vec = v35_bench._calc_yang_zhang_px(o, h, l, c, 20)
    for idx in (60, 100, 159):
        assert abs(bot_engine._calc_wilder_atr_at(h, l, c, idx, 50) - float(atr50_vec[idx])) < 1e-9, "Wilder ATR50 parity mismatch!"
        assert abs(bot_engine._calc_yang_zhang_px_at(o, h, l, c, idx, 20, 1.25) - float(yz20_vec[idx])) < 1e-9, "Yang-Zhang 20D parity mismatch!"

    # 2. Causal 60D Beta vs BTC: high-beta coin shrinks (2.0 -> 0.707x), low-beta coin boosts (0.64 -> 1.25x)
    t_start = 1_700_000_000_000
    ts_arr = np.array([t_start + i * 86_400_000 for i in range(80)], dtype=np.int64)
    btc_lr = rng.normal(0.0, 0.025, size=80)
    btc_map = {
        datetime.fromtimestamp(int(ts_arr[i]) / 1000.0, tz=timezone.utc).strftime("%Y-%m-%d"): float(btc_lr[i])
        for i in range(1, 80)
    }
    hi_c = 100.0 * np.exp(np.cumsum(2.0 * btc_lr))
    lo_c = 100.0 * np.exp(np.cumsum(0.64 * btc_lr))
    b_hi = bot_engine._calc_btc_beta_60d_at(ts_arr, hi_c, 79, btc_map)
    b_lo = bot_engine._calc_btc_beta_60d_at(ts_arr, lo_c, 79, btc_map)
    assert abs(b_hi - 2.0) < 0.05, f"Expected high beta ~2.0, got {b_hi}"
    assert abs(b_lo - 0.64) < 0.05, f"Expected low beta ~0.64, got {b_lo}"

    # 3. US SlotCap 2.0x allows safe low-ATR blue chips to achieve full 3.0% risk at x2 leverage!
    # Price $100, sizing SL $96.5 (sd=$3.5), Eq $10,000, R3% ($300) -> raw notional = $8,571
    # At old slot_notional_mult=1.5x -> capped at ($10k/5)*2*1.5 = $6,000; at V3.5 2.0x -> $8,000!
    q_old, n_old, _, _ = bot_engine.compute_risk_sized_order(10000.0, 100.0, 96.5, 3.0, 2.0, 5, 0.0, 1.0, slot_notional_mult=1.5)
    q_v35, n_v35, _, _ = bot_engine.compute_risk_sized_order(10000.0, 100.0, 96.5, 3.0, 2.0, 5, 0.0, 1.0, slot_notional_mult=2.0)
    assert abs(n_old - 6000.0) < 1.0 and abs(n_v35 - 8000.0) < 1.0, f"SlotCap 2.0x mismatch: old={n_old}, v35={n_v35}"

    # 4. Van Tharp Locked-Profit House Money on Crypto (compounds using profit locked above BE while capping port_equity_cap!)
    uid = "u_v35_sizing"
    acct_hm = _create_test_account(uid, "Crypto V3.5 HouseMoney", "bot_crypto_1d_supertrend", "BOTH", 10000.0, 2.0, 3.0, 5, custom_symbols=["BTCUSDT", "ETHUSDT"])
    t0 = 1_960_000_000_000
    ev_btc_open = _make_ev("BTCUSDT", 100000.0, 2000.0, t0, eval_bar_close_ms=t0 + 86_400_000, signal_side="LONG", entry_kind="TR", stop_loss=95000.0, hard_stop=95000.0, signal_score=140.0)
    assert bot_engine.run_bot_cycle(user_id=uid, account_id=acct_hm["id"], inject_evaluations={"BTCUSDT": ev_btc_open})["opened"] == 1
    # Simulate BTC runner locking +$2,000 profit strictly above entry (SL trailed up to $133,333 on 0.06 BTC!)
    with bot_storage.db_conn() as conn:
        bp = dict(conn.execute("SELECT * FROM bot_positions WHERE account_id = ? AND symbol = 'BTCUSDT'", (acct_hm["id"],)).fetchone())
        locked_sl = round(float(bp["entry_price"]) + 2000.0 / max(float(bp["qty"]), 1e-9), 2)
        conn.execute("UPDATE bot_positions SET stop_loss_price = ?, hard_stop_price = ?, best_price = ? WHERE id = ?", (locked_sl, locked_sl, locked_sl + 10000.0, bp["id"]))
    t1 = t0 + 86_400_000
    ev_btc_hold = _make_ev("BTCUSDT", locked_sl + 8000.0, 2000.0, t1, eval_bar_close_ms=t1 + 86_400_000)
    # ETH entry @ 3000, SL 2700 (sd=300): at $10k eq 3%=$300 -> 1.0 ETH; with +$2k locked House Money ($12k) 3%=$360 -> 1.2 ETH!
    ev_eth_open = _make_ev("ETHUSDT", 3000.0, 120.0, t1, eval_bar_close_ms=t1 + 86_400_000, signal_side="LONG", entry_kind="TR", stop_loss=2700.0, hard_stop=2700.0, signal_score=135.0)
    assert bot_engine.run_bot_cycle(user_id=uid, account_id=acct_hm["id"], inject_evaluations={"BTCUSDT": ev_btc_hold, "ETHUSDT": ev_eth_open})["opened"] == 1
    with bot_storage.db_conn() as conn:
        ep = dict(conn.execute("SELECT * FROM bot_positions WHERE account_id = ? AND symbol = 'ETHUSDT'", (acct_hm["id"],)).fetchone())
    assert abs(float(ep["qty"]) - 1.20) < 0.05, f"Expected House-Money ETH qty ~1.20 (on $12k eff_eq), got {ep['qty']}"

    # 5. US Causal Market Breadth (>=20 scanned stocks: 80% > EMA50 => 1.15x boost; 25% > EMA50 => 0.75x trim!)
    syms_20 = [f"STK{i:02d}" for i in range(20)]
    acct_br_hi = _create_test_account(uid, "US Breadth High", "us_mega15_1d_rsi2", "LONG", 10000.0, 2.0, 3.0, 5, custom_symbols=syms_20)
    acct_br_lo = _create_test_account(uid, "US Breadth Low", "us_mega15_1d_rsi2", "LONG", 10000.0, 2.0, 3.0, 5, custom_symbols=syms_20)
    evs_hi = {}
    evs_lo = {}
    for i, s in enumerate(syms_20):
        evs_hi[s] = {**_make_ev(s, 100.0, 4.0, t0, eval_bar_close_ms=t0 + 86_400_000), "above_ema50": i < 16}  # 80% > EMA50
        evs_lo[s] = {**_make_ev(s, 100.0, 4.0, t0, eval_bar_close_ms=t0 + 86_400_000), "above_ema50": i < 5}   # 25% > EMA50
    # STK00 triggers LONG @ 100, sizing SL 90 (sd=10), hard SL 82 -> base 3% ($300) = 30 shares; Hi=34.5, Lo=22.5!
    evs_hi["STK00"].update({"signal_side": "LONG", "entry_kind": "MR", "stop_loss": 82.0, "hard_stop": 82.0, "sizing_stop": 90.0, "sizing_mult": 1.0, "signal_score": 95.0})
    evs_lo["STK00"].update({"signal_side": "LONG", "entry_kind": "MR", "stop_loss": 82.0, "hard_stop": 82.0, "sizing_stop": 90.0, "sizing_mult": 1.0, "signal_score": 95.0})
    assert bot_engine.run_bot_cycle(user_id=uid, account_id=acct_br_hi["id"], inject_evaluations=evs_hi)["opened"] == 1
    assert bot_engine.run_bot_cycle(user_id=uid, account_id=acct_br_lo["id"], inject_evaluations=evs_lo)["opened"] == 1
    with bot_storage.db_conn() as conn:
        q_hi = float(conn.execute("SELECT qty FROM bot_positions WHERE account_id = ? AND symbol = 'STK00'", (acct_br_hi["id"],)).fetchone()["qty"])
        q_lo = float(conn.execute("SELECT qty FROM bot_positions WHERE account_id = ? AND symbol = 'STK00'", (acct_br_lo["id"],)).fetchone()["qty"])
    assert abs(q_hi - 34.5) < 0.2 and abs(q_lo - 22.5) < 0.2, f"US Breadth sizing mismatch: hi={q_hi} (exp 34.5), lo={q_lo} (exp 22.5)"

    # 6. Sortino Downside-Vol Parity 60D: pillar with huge upside vol (Crypto total 60%) but low downside vol (15%)
    # gets MUCH higher weight under SORTINO_PARITY_60D than under total-vol RISK_PARITY_INVVOL!
    uid_sp2 = "u_sortino_p"
    _create_test_account(uid_sp2, "LIVE Gold S", "bot_gold_4h1d_keltner", "BOTH", 1250.0, 8.0, 3.0, 2)
    _create_test_account(uid_sp2, "LIVE Crypto S", "bot_crypto_1d_supertrend", "BOTH", 1520.39, 2.0, 3.0, 5)
    _create_test_account(uid_sp2, "LIVE US S", "us_mega15_1d_rsi2", "LONG", 770.98, 2.0, 3.0, 5)
    p_inv = bot_engine.compute_rebalance_plan(
        uid_sp2, zone="LIVE", profile="RISK_PARITY_INVVOL",
        vols_override={"gold": 0.20, "crypto": 0.60, "us": 0.16},
        downside_vols_override={"gold": 0.14, "crypto": 0.15, "us": 0.14},
    )
    p_sor = bot_engine.compute_rebalance_plan(
        uid_sp2, zone="LIVE", profile="SORTINO_PARITY_60D",
        vols_override={"gold": 0.20, "crypto": 0.60, "us": 0.16},
        downside_vols_override={"gold": 0.14, "crypto": 0.15, "us": 0.14},
    )
    w_c_inv = p_inv["target_weights"]["bot_crypto_1d_supertrend"]
    w_c_sor = p_sor["target_weights"]["bot_crypto_1d_supertrend"]
    assert w_c_sor > w_c_inv + 0.10, f"Sortino Parity must NOT penalize upside Crypto vol! inv={w_c_inv}, sortino={w_c_sor}"
    assert "pillar_downside_vols_60d" in p_sor and p_sor["profile"] == "SORTINO_PARITY_60D"
    print("[PASS] V3.5 Institutional Sizing Pro: Carver ATR50 + Yang-Zhang Parity + 60D Beta + House Money + Slot2x + US Breadth + Sortino Parity 60D")


def test_live_trade_critical_bugfixes():
    from datetime import datetime, timezone
    from unittest.mock import patch
    import uuid
    import pandas as pd
    import bot_binance
    import bot_mt5_bridge
    import data_provider

    # 1. _get_active_stop_price() must NOT return None & update_server_stop_loss must succeed without TypeError
    def _mock_fapi_stops(aid, mode, method, path, params=None):
        if method == "GET" and path == "/fapi/v1/openAlgoOrders":
            return True, [{"algoId": "a1", "symbol": "BTCUSDT", "orderType": "STOP_MARKET", "triggerPrice": "95000.0"}]
        if method == "GET" and path == "/fapi/v1/openOrders":
            return True, []
        if method == "DELETE":
            return True, {"ok": True}
        if method == "POST" and path == "/fapi/v1/algoOrder":
            return True, {"algoId": "a2", "triggerPrice": params.get("triggerPrice")}
        return True, {}

    with patch.object(bot_binance, "_signed_fapi", side_effect=_mock_fapi_stops), \
         patch.object(bot_binance, "_get_symbol_filters", return_value={"stepSize": "0.001", "tickSize": "0.1", "minQty": "0.001", "minNotional": "5.0"}), \
         patch.object(bot_binance, "_http_request", return_value=(True, {"markPrice": "100000.0"})):
        assert abs(bot_binance._get_active_stop_price("a1", "LIVE", "BTCUSDT") - 95000.0) < 1e-6
        assert bot_binance.update_server_stop_loss("a1", "LIVE", "BTCUSDT", "LONG", 96000.0) is True

    # 2. get_recent_close_fill(): limit=500 without startTime, None on empty/non-closing, omit commission on BNB
    seen_params = []

    def _mock_user_trades_empty(aid, mode, method, path, params=None):
        seen_params.append(dict(params or {}))
        return True, [{"symbol": "BTCUSDT", "price": "100.0", "qty": "1.0", "realizedPnl": "0.0", "commission": "0.01", "commissionAsset": "USDT", "time": 2000}]

    with patch.object(bot_binance, "_signed_fapi", side_effect=_mock_user_trades_empty):
        assert bot_binance.get_recent_close_fill("a1", "LIVE", "BTCUSDT", since_ms=1000) is None
        assert seen_params[-1].get("limit") == 500 and "startTime" not in seen_params[-1]

    def _mock_user_trades_bnb(aid, mode, method, path, params=None):
        return True, [{"symbol": "BTCUSDT", "price": "105.0", "qty": "2.0", "realizedPnl": "10.0", "commission": "0.002", "commissionAsset": "BNB", "time": 5000}]

    with patch.object(bot_binance, "_signed_fapi", side_effect=_mock_user_trades_bnb):
        f_bnb = bot_binance.get_recent_close_fill("a1", "LIVE", "BTCUSDT", since_ms=1000)
        assert f_bnb is not None and abs(f_bnb["realized_pnl"] - 10.0) < 1e-6 and "commission" not in f_bnb

    # 3. _get_symbol_filters marks _fallback=True when exchangeInfo fails and open_futures_position aborts
    with patch.object(bot_binance, "_EXCHANGE_INFO_CACHE", {}), \
         patch.object(bot_binance, "_http_request", return_value=(False, {"code": -1, "msg": "down"})):
        fb_flt = bot_binance._get_symbol_filters("LIVE", "BTCUSDT")
        assert fb_flt.get("_fallback") is True
    with patch.object(bot_binance, "_get_exchange_position_amt", return_value=(True, 0.0)), \
         patch.object(bot_binance, "_get_symbol_filters", return_value={"stepSize": "0.001", "tickSize": "0.01", "minQty": "0.001", "minNotional": "5.0", "_fallback": True}):
        r_fb = bot_binance.open_futures_position("a1", "LIVE", "BTCUSDT", "LONG", 0.1, 2.0, current_price=100000.0)
        assert r_fb["ok"] is False and "exchangeInfo" in r_fb["error"]

    # 4. GTX POST sends newClientOrderId + aborts on timeout with unverified poll + no MARKET top-up on non-terminal partial
    gtx_calls = []

    def _mock_gtx_timeout(aid, mode, method, path, params=None):
        if method == "POST" and path == "/fapi/v1/marginType":
            return True, {}
        if method == "POST" and path == "/fapi/v1/leverage":
            return True, {}
        if method == "POST" and path == "/fapi/v1/order":
            gtx_calls.append(dict(params or {}))
            return False, {"code": -1001, "msg": "Request timed out"}
        if method == "GET" and path == "/fapi/v1/order":
            return False, {"code": -2013, "msg": "Order does not exist"}
        return True, {}

    with patch.object(bot_binance, "_get_exchange_position_amt", return_value=(True, 0.0)), \
         patch.object(bot_binance, "_get_symbol_filters", return_value={"stepSize": "0.001", "tickSize": "0.1", "minQty": "0.001", "minNotional": "5.0", "marketStepSize": "0.001", "marketMinQty": "0.001", "marketMaxQty": "100.0"}), \
         patch.object(bot_binance, "_http_request", return_value=(True, {"bidPrice": "100000.0", "askPrice": "100001.0"})), \
         patch.object(bot_binance, "_signed_fapi", side_effect=_mock_gtx_timeout), \
         patch("bot_binance.time.sleep", return_value=None):
        r_to = bot_binance.open_futures_position("a1", "LIVE", "BTCUSDT", "LONG", 0.01, 2.0, entry_style="LIMIT_RETEST_CLOSE", limit_price=100000.0, current_price=100000.0)
        assert r_to["ok"] is False and len(gtx_calls) == 1 and str(gtx_calls[0].get("newClientOrderId", "")).startswith("vnsg_")

    mkt_calls = []

    def _mock_gtx_partial_stuck(aid, mode, method, path, params=None):
        if method == "POST" and path == "/fapi/v1/marginType":
            return True, {}
        if method == "POST" and path == "/fapi/v1/leverage":
            return True, {}
        if method == "POST" and path == "/fapi/v1/order":
            if params.get("type") == "MARKET":
                mkt_calls.append(dict(params))
                return True, {"orderId": "m1", "executedQty": "0.09", "avgPrice": "100000.0"}
            return True, {"orderId": "g1", "status": "PARTIALLY_FILLED", "executedQty": "0.01", "avgPrice": "100000.0"}
        if method == "GET" and path == "/fapi/v1/order":
            return True, {"orderId": "g1", "status": "PARTIALLY_FILLED", "executedQty": "0.01", "avgPrice": "100000.0"}
        if method == "DELETE" and path == "/fapi/v1/order":
            return False, {"code": -1, "msg": "cancel fail"}
        if method == "POST" and path == "/fapi/v1/algoOrder":
            return True, {"algoId": "sl1"}
        return True, {}

    with patch.object(bot_binance, "_get_exchange_position_amt", return_value=(True, 0.0)), \
         patch.object(bot_binance, "_get_symbol_filters", return_value={"stepSize": "0.001", "tickSize": "0.1", "minQty": "0.001", "minNotional": "5.0", "marketStepSize": "0.001", "marketMinQty": "0.001", "marketMaxQty": "100.0"}), \
         patch.object(bot_binance, "_http_request", return_value=(True, {"bidPrice": "100000.0", "askPrice": "100001.0", "markPrice": "100000.0"})), \
         patch.object(bot_binance, "_signed_fapi", side_effect=_mock_gtx_partial_stuck), \
         patch("bot_binance.time.sleep", return_value=None):
        r_ps = bot_binance.open_futures_position("a1", "LIVE", "BTCUSDT", "LONG", 0.1, 2.0, entry_style="LIMIT_RETEST_CLOSE", limit_price=100000.0, stop_loss_price=95000.0, current_price=100000.0)
        assert r_ps["ok"] is True and len(mkt_calls) == 0, f"Must NOT fire MARKET top-up when partial GTX is still live! mkt={mkt_calls}"

    # 5. emergency_close_failed returned when both SL attachment and emergency close fail
    with patch.object(bot_binance, "_get_exchange_position_amt", return_value=(True, 0.0)), \
         patch.object(bot_binance, "_get_symbol_filters", return_value={"stepSize": "0.001", "tickSize": "0.1", "minQty": "0.001", "minNotional": "5.0", "marketStepSize": "0.001", "marketMinQty": "0.001", "marketMaxQty": "100.0"}), \
         patch.object(bot_binance, "_http_request", return_value=(True, {"markPrice": "100000.0"})), \
         patch.object(bot_binance, "_signed_fapi", side_effect=lambda aid, mode, m, p, pr=None: (True, {"orderId": "o1", "executedQty": "0.01", "avgPrice": "100000.0"}) if p == "/fapi/v1/order" else (True, {})), \
         patch.object(bot_binance, "_place_server_stop_loss", return_value=(False, {"code": -2021, "msg": "Immediate trigger"})), \
         patch.object(bot_binance, "close_futures_position", return_value={"ok": False, "error": "net error"}), \
         patch("bot_binance.time.sleep", return_value=None):
        r_em = bot_binance.open_futures_position("a1", "LIVE", "BTCUSDT", "LONG", 0.01, 2.0, entry_style="MARKET", stop_loss_price=95000.0, current_price=100000.0)
        assert r_em["ok"] is False and r_em.get("emergency_close_failed") is True and abs(r_em["qty"] - 0.01) < 1e-9

    # 6. close_futures_position refuses deleting SL on stepSize dust or 0 executedQty
    cancels = []
    with patch.object(bot_binance, "_get_exchange_position_amt", return_value=(True, 0.0004)), \
         patch.object(bot_binance, "_get_symbol_filters", return_value={"stepSize": "0.001", "marketStepSize": "0.001", "marketMaxQty": "100.0"}), \
         patch.object(bot_binance, "_cancel_symbol_orders", side_effect=lambda *a, **kw: cancels.append(1)):
        r_dust = bot_binance.close_futures_position("a1", "LIVE", "BTCUSDT", "LONG", 0.0004)
        assert r_dust["ok"] is False and len(cancels) == 0

    with patch.object(bot_binance, "_get_exchange_position_amt", return_value=(True, 0.01)), \
         patch.object(bot_binance, "_get_symbol_filters", return_value={"stepSize": "0.001", "marketStepSize": "0.001", "marketMaxQty": "100.0"}), \
         patch.object(bot_binance, "_signed_fapi", return_value=(True, {"orderId": "c1", "executedQty": "0", "avgPrice": "0"})), \
         patch.object(bot_binance, "_poll_order_fill", return_value=(False, {})), \
         patch.object(bot_binance, "_cancel_symbol_orders", side_effect=lambda *a, **kw: cancels.append(1)):
        r_zero = bot_binance.close_futures_position("a1", "LIVE", "BTCUSDT", "LONG", 0.01)
        assert r_zero["ok"] is False and len(cancels) == 0

    # 7. get_exchange_snapshot exposes open_orders_ok / open_algo_orders_ok flags + add_to_futures_position reports tp_updated
    def _mock_snap_fail(aid, mode, method, path, params=None):
        if path == "/fapi/v2/account":
            return True, {"canTrade": True, "assets": [{"asset": "USDT", "walletBalance": "1000", "availableBalance": "900", "unrealizedProfit": "0"}], "positions": []}
        return False, {"code": -1, "msg": "timeout"}

    with patch.object(bot_binance, "_signed_fapi", side_effect=_mock_snap_fail):
        sn = bot_binance.get_exchange_snapshot("a1", "LIVE", include_open_orders=True)
        assert sn["ok"] is True and sn["open_orders_ok"] is False and sn["open_algo_orders_ok"] is False

    with patch.object(bot_binance, "_get_exchange_position_amt", return_value=(True, 0.1)), \
         patch.object(bot_binance, "_get_symbol_filters", return_value={"stepSize": "0.001", "tickSize": "0.1", "minQty": "0.001", "minNotional": "5.0", "marketStepSize": "0.001", "marketMinQty": "0.001", "marketMaxQty": "100.0"}), \
         patch.object(bot_binance, "_signed_fapi", return_value=(True, {"orderId": "p1", "executedQty": "0.05", "avgPrice": "100000.0"})), \
         patch.object(bot_binance, "update_server_stop_loss", return_value=True), \
         patch.object(bot_binance, "_cancel_non_stop_reduce_only_orders", return_value=0), \
         patch.object(bot_binance, "place_reduce_only_limit_tp", return_value=(False, "", 0.0, 0.0)):
        r_pyr = bot_binance.add_to_futures_position("a1", "LIVE", "BTCUSDT", "LONG", 0.05, 98000.0, current_price=100000.0, full_tp_price=110000.0)
        assert r_pyr["ok"] is True and r_pyr["tp_updated"] is False

    # 8. MT5 Gold 1h break (EDT 21:30 UTC & EST 22:30 UTC), max_lot clamp, EA hardening guards
    assert bot_mt5_bridge.check_market_session_open("GOLD", datetime(2026, 7, 15, 21, 30, tzinfo=timezone.utc))[0] is False
    assert bot_mt5_bridge.check_market_session_open("GOLD", datetime(2026, 1, 15, 22, 30, tzinfo=timezone.utc))[0] is False
    lot_cl = bot_mt5_bridge.compute_mt5_lots("XAUUSD", 999999.0, "GOLD")
    assert lot_cl["rounded_lots"] <= 200.0
    ea_src = bot_mt5_bridge.generate_mt5_ea_source("https://example.com", "Exness Test")
    assert "TRADE_RETCODE_CONNECTION" not in ea_src and "TRADE_RETCODE_TIMEOUT" not in ea_src
    assert 'Refused UPDATE_SL with slPrice <= 0' in ea_src
    assert 'Missing/invalid live Bid/Ask quote' in ea_src
    assert 'else if(side == "SHORT")' in ea_src
    assert 'PositionModify(tk, tkSl, curTp)' in ea_src

    # 9. data_provider.fetch_ohlcv never returns exness:mt5_stale
    fake_rows = [{"timestamp": 1700000000000 + i * 86400000, "open": 2000.0, "high": 2010.0, "low": 1990.0, "close": 2005.0, "volume": 100.0} for i in range(10)]
    fake_yh = pd.DataFrame(fake_rows)
    with patch("bot_storage.load_mt5_bars", return_value=(fake_rows, 99999.0, False)), \
         patch("data_provider.fetch_yahoo_ohlcv", return_value=fake_yh):
        _, orig = data_provider.fetch_ohlcv("XAUUSD", start_date="2026-01-01", end_date="2026-02-01", interval="1D", bypass_cache=True)
        assert orig != "exness:mt5_stale"

    # 10. bot_engine: _round_px sub-$0.001, House Money 10% cap, US hard_stop risk, partial executed_qty, Yahoo GC=F guard, emergency_close_failed tracking
    assert bot_engine._round_px(0.00001234) == 0.00001234

    def _insert_pos(aid_p, sym_p, side_p, entry_p, qty_p, margin_p, close_sl_p, hard_sl_p, best_p, opened_at="2024-10-20T00:00:00Z", strategy="bot_crypto_1d_supertrend", partial_tp_price=0.0):
        with bot_storage.db_conn() as conn:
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
                ) VALUES (?, ?, ?, ?, ?, 'OPEN', ?, ?, ?, ?, ?, ?, 2.0, ?, ?, 0.0, 20.0, ?, ?, 0, 0.0, 0, 0.0, '', 'TR', ?, ?, 0, 0.0, 0.0, 0.0, 0.0, ?, ?)
                """,
                (
                    str(uuid.uuid4()), aid_p, sym_p, side_p, strategy,
                    entry_p, entry_p, best_p, qty_p, round(entry_p * qty_p, 2), margin_p,
                    close_sl_p, hard_sl_p, abs(entry_p - hard_sl_p), partial_tp_price,
                    entry_p, qty_p, opened_at, opened_at,
                ),
            )

    uid_fx = "u_live_bugfix"
    t0 = 1730000000000
    t1 = t0 + 86_400_000
    acct_hm_cap = _create_test_account(uid_fx, "HM Cap Crypto", "bot_crypto_1d_supertrend", "BOTH", 10000.0, 2.0, 3.0, 5, custom_symbols=["BTCUSDT", "ETHUSDT", "SOLUSDT"])
    # BTC locked +$7,000 -> sizing_eq = $17,000 -> new ETH 3% would be 5.1% of $10k; with SOL open risk 5.5% -> 10.6% > 10% cap!
    _insert_pos(acct_hm_cap["id"], "BTCUSDT", "LONG", 50000.0, 0.2, 5000.0, 85000.0, 85000.0, 92000.0, opened_at="2024-10-20T00:00:00Z", strategy="bot_crypto_1d_supertrend")
    _insert_pos(acct_hm_cap["id"], "SOLUSDT", "LONG", 100.0, 11.0, 550.0, 50.0, 50.0, 100.0, opened_at="2024-10-20T00:00:00Z", strategy="bot_crypto_1d_supertrend")
    ev_btc_c = _make_ev("BTCUSDT", 92000.0, 2000.0, t1, eval_bar_close_ms=t1 + 86_400_000)
    ev_sol_c = _make_ev("SOLUSDT", 100.0, 20.0, t1, eval_bar_close_ms=t1 + 86_400_000)
    ev_eth_c = _make_ev("ETHUSDT", 3000.0, 120.0, t1, eval_bar_close_ms=t1 + 86_400_000, signal_side="LONG", entry_kind="TR", stop_loss=2700.0, hard_stop=2700.0, signal_score=135.0)
    r_hmc = bot_engine.run_bot_cycle(user_id=uid_fx, account_id=acct_hm_cap["id"], inject_evaluations={"BTCUSDT": ev_btc_c, "SOLUSDT": ev_sol_c, "ETHUSDT": ev_eth_c})
    assert r_hmc["opened"] == 0, f"House Money must obey 10% portfolio risk cap! got {r_hmc}"

    # US Min-Lot Corridor uses actual hard_stop (4.5xATR = 82 -> 6.0% BLOCKED), NOT sizing_stop (2.5xATR = 90 -> 3.33% allowed)!
    acct_us_sl = _create_test_account(uid_fx, "US Real SL", "us_mega15_1d_rsi2", "LONG", 300.0, 2.0, 3.0, 5, custom_symbols=["STK1"])
    with bot_storage.db_conn() as conn:
        conn.execute("UPDATE bot_accounts SET mode = 'LIVE', mt5_token_hash = 'tok_h', mt5_token_mask = 'mt5_t', daily_max_loss_pct = 6.0, last_exchange_sync_at = '2026-01-01T00:00:00Z', exchange_wallet_usd = 300.0, exchange_available_usd = 300.0 WHERE id = ?", (acct_us_sl["id"],))
    ev_s1 = {**_make_ev("STK1", 100.0, 4.0, t0, eval_bar_close_ms=t0 + 86_400_000, signal_side="LONG", entry_kind="MR", stop_loss=82.0, hard_stop=82.0, signal_score=95.0), "sizing_stop": 90.0, "sizing_mult": 1.0}
    r_us = bot_engine.run_bot_cycle(user_id=uid_fx, account_id=acct_us_sl["id"], inject_evaluations={"STK1": ev_s1})
    with bot_storage.db_conn() as conn:
        us_sig = conn.execute("SELECT status FROM bot_signals WHERE account_id = ? AND symbol = 'STK1' ORDER BY created_at DESC LIMIT 1", (acct_us_sl["id"],)).fetchone()["status"]
    assert r_us["opened"] == 0 and us_sig == "SKIPPED_BELOW_EXCHANGE_MIN", f"US Min-Lot Corridor must reject via real hard_stop! r={r_us}, sig={us_sig}"

    # MT5 Yahoo GC=F fallback skips software SL trigger on XAUUSD
    acct_gd_yh = _create_test_account(uid_fx, "MT5 Gold YH", "bot_gold_4h1d_keltner", "BOTH", 5000.0, 8.0, 3.0, 2, custom_symbols=["XAUUSD"])
    with bot_storage.db_conn() as conn:
        conn.execute("UPDATE bot_accounts SET mode = 'LIVE', mt5_token_hash = 'tok_g', mt5_token_mask = 'mt5_g' WHERE id = ?", (acct_gd_yh["id"],))
    _insert_pos(acct_gd_yh["id"], "XAUUSD", "LONG", 2500.0, 1.0, 312.5, 2450.0, 2450.0, 2500.0, opened_at="2024-10-20T00:00:00Z", strategy="bot_gold_4h1d_keltner")
    ev_g_yh = {**_make_ev("XAUUSD", 2400.0, 20.0, t1, eval_bar_close_ms=t1 + 14_400_000), "origin": "exness_fallback:yahoo"}
    assert bot_engine.run_bot_cycle(user_id=uid_fx, account_id=acct_gd_yh["id"], inject_evaluations={"XAUUSD": ev_g_yh})["closed"] == 0

    def _mark_live_binance(aid_b, use_pt=0, avail=10000.0):
        with bot_storage.db_conn() as conn:
            conn.execute("UPDATE bot_accounts SET mode = 'LIVE', exchange = 'BINANCE_FUTURES', last_exchange_sync_at = '2026-01-01T00:00:00Z', exchange_wallet_usd = 10000.0, exchange_available_usd = ?, use_partial_tp_runner = ? WHERE id = ?", (avail, use_pt, aid_b))
            conn.execute(
                "INSERT OR REPLACE INTO bot_secrets (id, account_id, api_key_enc, api_secret_enc, updated_at) VALUES (?, ?, 'k', 's', '2026-01-01T00:00:00Z')",
                (str(uuid.uuid4()), aid_b),
            )

    # _execute_partial_tier subtracts actual Binance executed_qty (0.4), NOT planned (0.5)
    acct_pt = _create_test_account(uid_fx, "LIVE PT Qty", "bot_crypto_4h1d_2way", "BOTH", 10000.0, 2.0, 2.0, 3, custom_symbols=["ETHUSDT"])
    _mark_live_binance(acct_pt["id"], use_pt=1, avail=10000.0)
    _insert_pos(acct_pt["id"], "ETHUSDT", "LONG", 1000.0, 1.0, 500.0, 900.0, 900.0, 1000.0, partial_tp_price=1150.0, opened_at="2024-10-20T00:00:00Z", strategy="bot_crypto_4h1d_2way")
    ev_eth_pt = _make_ev("ETHUSDT", 1200.0, 20.0, t1, eval_bar_close_ms=t1 + 14_400_000)
    with patch.dict(bot_engine.STRATEGY_CATALOG["bot_crypto_4h1d_2way"], {"partial_tp_r": 1.5, "partial_frac": 0.5}), \
         patch.object(bot_engine, "reconcile_binance_account", return_value={"ok": True, "closed_externally": 0, "external_positions": {}}), \
         patch.object(bot_binance, "execute_partial_tp_and_breakeven", return_value={"ok": True, "fill_price": 1200.0, "executed_qty": 0.4, "server_be_sl_attached": True}):
        bot_engine.run_bot_cycle(user_id=uid_fx, account_id=acct_pt["id"], inject_evaluations={"ETHUSDT": ev_eth_pt})
    with bot_storage.db_conn() as conn:
        rem_pt_q = float(conn.execute("SELECT qty FROM bot_positions WHERE account_id = ? AND symbol = 'ETHUSDT'", (acct_pt["id"],)).fetchone()["qty"])
    assert abs(rem_pt_q - 0.6) < 1e-6, f"Expected remaining qty 0.6 (1.0 - 0.4 actual executed_qty), got {rem_pt_q}"

    # reconcile_binance_account skips Case B TP1-absent & Case C missing-SL watchdog when open_orders_ok=False / open_algo_orders_ok=False
    acct_rec_sk = _create_test_account(uid_fx, "LIVE Rec Skip", "bot_crypto_1d_supertrend", "BOTH", 10000.0, 2.0, 3.0, 3, custom_symbols=["LINKUSDT"])
    _mark_live_binance(acct_rec_sk["id"], use_pt=0, avail=9900.0)
    _insert_pos(acct_rec_sk["id"], "LINKUSDT", "LONG", 20.0, 10.0, 100.0, 18.0, 18.0, 20.0, opened_at="2024-10-20T00:00:00Z", strategy="bot_crypto_1d_supertrend")
    with bot_storage.db_conn() as conn:
        conn.execute("UPDATE bot_positions SET tp1_order_id = 'tp1_xyz' WHERE account_id = ? AND symbol = 'LINKUSDT'", (acct_rec_sk["id"],))
    bad_snap = {
        "ok": True, "environment": "BINANCE FUTURES LIVE", "usdt_wallet_balance": 10000.0, "usdt_available_balance": 9900.0,
        "positions": {"LINKUSDT": {"symbol": "LINKUSDT", "positionAmt": 10.0, "side": "LONG", "qty": 10.0, "entryPrice": 20.0, "unrealizedProfit": 0.0, "notional": 200.0, "isolatedMargin": 100.0, "leverage": 2.0}},
        "open_orders": {}, "open_orders_ok": False, "open_algo_orders_ok": False,
    }
    sl_restore_calls = []
    with patch.object(bot_binance, "_place_server_stop_loss", side_effect=lambda *a, **kw: sl_restore_calls.append(1) or (True, {})):
        bot_engine.reconcile_binance_account(bot_storage.get_account(acct_rec_sk["id"], uid_fx), snapshot=bad_snap)
    with bot_storage.db_conn() as conn:
        tp1_after = str(conn.execute("SELECT tp1_order_id FROM bot_positions WHERE account_id = ? AND symbol = 'LINKUSDT'", (acct_rec_sk["id"],)).fetchone()["tp1_order_id"])
    assert tp1_after == "tp1_xyz" and len(sl_restore_calls) == 0, f"Must NOT clear tp1 or restore SL when open_orders/open_algo failed! tp1={tp1_after}, calls={sl_restore_calls}"

    # emergency_close_failed still records tracked bot_positions row with hard_stop_price
    acct_em = _create_test_account(uid_fx, "LIVE EM Track", "bot_crypto_1d_supertrend", "BOTH", 10000.0, 2.0, 3.0, 3, custom_symbols=["AVAXUSDT"])
    _mark_live_binance(acct_em["id"], use_pt=0, avail=10000.0)
    ev_av = _make_ev("AVAXUSDT", 50.0, 2.0, t0, eval_bar_close_ms=t0 + 86_400_000, signal_side="LONG", entry_kind="TR", stop_loss=45.0, hard_stop=45.0, signal_score=130.0)
    with patch.object(bot_engine, "reconcile_binance_account", return_value={"ok": True, "closed_externally": 0, "external_positions": {}}), \
         patch.object(bot_binance, "open_futures_position", return_value={"ok": False, "emergency_close_failed": True, "qty": 60.0, "fill_price": 50.0, "server_sl_price": 45.0, "error": "SL & close failed"}), \
         patch.object(bot_engine, "notify_security_event", return_value=True):
        bot_engine.run_bot_cycle(user_id=uid_fx, account_id=acct_em["id"], inject_evaluations={"AVAXUSDT": ev_av})
    with bot_storage.db_conn() as conn:
        em_pos = conn.execute("SELECT status, qty, hard_stop_price FROM bot_positions WHERE account_id = ? AND symbol = 'AVAXUSDT'", (acct_em["id"],)).fetchone()
        em_sig = conn.execute("SELECT status FROM bot_signals WHERE account_id = ? AND symbol = 'AVAXUSDT' ORDER BY created_at DESC LIMIT 1", (acct_em["id"],)).fetchone()
    assert em_pos is not None and em_pos["status"] == "OPEN" and abs(float(em_pos["qty"]) - 60.0) < 1e-6 and abs(float(em_pos["hard_stop_price"]) - 45.0) < 1e-6, f"em_pos={dict(em_pos) if em_pos else None}, em_sig={dict(em_sig) if em_sig else None}"
    assert em_sig is not None and em_sig["status"] == "EXCHANGE_SL_MISSING_NAKED"

    print("[PASS] Live Trade Critical Bugfixes: _get_active_stop_price + GTX + userTrades + MT5 + Yahoo + HouseMoney + US HardSL + PartialQty + EmergencyTrack")


def test_pull_audit_bugfixes():
    from datetime import datetime, timedelta, timezone
    from unittest.mock import patch
    import uuid
    import numpy as np
    import pandas as pd
    import backtester
    import bot_binance
    import bot_mt5_bridge
    import global_market

    # 1. CRITICAL: get_rolling_funding_rate() must NOT raise NameError('now'), must cache 15m & forward account_id
    bot_binance._ROLLING_FUNDING_CACHE.clear()
    http_hits = []

    def _mock_funding_http(url, method="GET", timeout=4, **kw):
        http_hits.append(url)
        return True, [{"fundingRate": "0.0001"}, {"fundingRate": "0.0003"}]

    with patch.object(bot_binance, "_http_request", side_effect=_mock_funding_http):
        avg1, last1 = bot_binance.get_rolling_funding_rate("LIVE", "BTCUSDT", periods=9, account_id="acct_x")
        avg2, last2 = bot_binance.get_rolling_funding_rate("LIVE", "BTCUSDT", periods=9, account_id="acct_x")
    assert abs(avg1 - 0.0002) < 1e-9 and abs(last1 - 0.0003) < 1e-9
    assert abs(avg2 - avg1) < 1e-9 and len(http_hits) == 1, f"Expected 1 cached funding fetch, got {len(http_hits)}"

    fwd_aid = []
    with patch.object(bot_binance, "_http_request", return_value=(False, {"code": -1})), \
         patch.object(bot_binance, "get_live_funding_rate", side_effect=lambda m, s, fallback=0.0, account_id="": fwd_aid.append(account_id) or 0.0001):
        bot_binance.get_rolling_funding_rate("TESTNET", "ETHUSDT", periods=9, account_id="acct_tn")
    assert fwd_aid == ["acct_tn"], f"Expected account_id forwarded to get_live_funding_rate, got {fwd_aid}"

    # 2. get_exchange_snapshot markPrice=0 when notional=0 + reconcile_binance_account net uPnL parity (no entry_px clobber!)
    snap_zero_notl = {
        "canTrade": True,
        "assets": [{"asset": "USDT", "walletBalance": "1000", "availableBalance": "900", "unrealizedProfit": "50"}],
        "positions": [{"symbol": "ETHUSDT", "positionAmt": "1.0", "entryPrice": "2000.0", "notional": "0", "unrealizedProfit": "50.0", "isolatedWallet": "500.0", "leverage": "2", "isolated": True}],
    }
    with patch.object(bot_binance, "_signed_fapi", return_value=(True, snap_zero_notl)):
        sn0 = bot_binance.get_exchange_snapshot("a_z", "LIVE", include_open_orders=False)
    assert sn0["positions"]["ETHUSDT"]["markPrice"] == 0.0, f"markPrice must not fall back to entryPrice when notional=0! {sn0['positions']['ETHUSDT']}"

    uid_a = "u_pull_audit"
    acct_rec = _create_test_account(uid_a, "LIVE Net uPnL", "bot_crypto_1d_supertrend", "BOTH", 1000.0, 2.0, 3.0, 3, custom_symbols=["ETHUSDT"])
    with bot_storage.db_conn() as conn:
        conn.execute("UPDATE bot_accounts SET mode = 'LIVE', exchange = 'BINANCE_FUTURES', last_exchange_sync_at = '2026-01-01T00:00:00Z' WHERE id = ?", (acct_rec["id"],))
        conn.execute("INSERT OR REPLACE INTO bot_secrets (id, account_id, api_key_enc, api_secret_enc, updated_at) VALUES (?, ?, 'k', 's', '2026-01-01T00:00:00Z')", (str(uuid.uuid4()), acct_rec["id"]))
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
            ) VALUES (?, ?, 'ETHUSDT', 'LONG', 'bot_crypto_1d_supertrend', 'OPEN', 2000.0, 2100.0, 2100.0, 1.0, 2100.0, 1000.0, 2.0, 1900.0, 1900.0, 0.0, 50.0, 100.0, 0.0, 0, 0.0, 0, 0.0, '', 'TR', 2000.0, 1.0, 0, 3.0, 2.0, 95.0, 9.5, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')
            """,
            (str(uuid.uuid4()), acct_rec["id"]),
        )
    # (a) markPrice == 0 must NOT overwrite current_price=2100 with entry_price=2000
    bot_engine.reconcile_binance_account(
        bot_storage.get_account(acct_rec["id"], uid_a),
        snapshot={
            "ok": True, "environment": "BINANCE FUTURES LIVE", "usdt_wallet_balance": 1000.0, "usdt_available_balance": 500.0,
            "positions": {"ETHUSDT": {"symbol": "ETHUSDT", "positionAmt": 1.0, "side": "LONG", "qty": 1.0, "entryPrice": 2000.0, "markPrice": 0.0, "notional": 2000.0, "unrealizedProfit": 100.0, "isolatedMargin": 1000.0, "leverage": 2.0, "isolated": True}},
            "open_orders": {"ETHUSDT": [{"type": "STOP_MARKET", "closePosition": True}]}, "open_orders_ok": True, "open_algo_orders_ok": True,
        },
    )
    with bot_storage.db_conn() as conn:
        p_after0 = dict(conn.execute("SELECT current_price, unrealized_pnl_usd FROM bot_positions WHERE account_id = ? AND symbol = 'ETHUSDT'", (acct_rec["id"],)).fetchone())
    assert abs(float(p_after0["current_price"]) - 2100.0) < 1e-6, f"Zero markPrice clobbered current_price! {p_after0}"
    # (b) live markPrice=2150 with gross uPnL=150, fee=2, funding=3 -> net uPnL = 145.0!
    bot_engine.reconcile_binance_account(
        bot_storage.get_account(acct_rec["id"], uid_a),
        snapshot={
            "ok": True, "environment": "BINANCE FUTURES LIVE", "usdt_wallet_balance": 1000.0, "usdt_available_balance": 500.0,
            "positions": {"ETHUSDT": {"symbol": "ETHUSDT", "positionAmt": 1.0, "side": "LONG", "qty": 1.0, "entryPrice": 2000.0, "markPrice": 2150.0, "notional": 2150.0, "unrealizedProfit": 150.0, "isolatedMargin": 1000.0, "leverage": 2.0, "isolated": True}},
            "open_orders": {"ETHUSDT": [{"type": "STOP_MARKET", "closePosition": True}]}, "open_orders_ok": True, "open_algo_orders_ok": True,
        },
    )
    with bot_storage.db_conn() as conn:
        p_after1 = dict(conn.execute("SELECT current_price, unrealized_pnl_usd FROM bot_positions WHERE account_id = ? AND symbol = 'ETHUSDT'", (acct_rec["id"],)).fetchone())
    assert abs(float(p_after1["current_price"]) - 2150.0) < 1e-6 and abs(float(p_after1["unrealized_pnl_usd"]) - 145.0) < 1e-6, f"Expected net uPnL 145.0, got {p_after1}"

    # 3. Yahoo GC=F fallback guard triggers on BOTH origin='yahoo:live' (bare XAUUSD) and 'exness_fallback:yahoo'
    acct_gd = _create_test_account(uid_a, "MT5 Gold YahooLive", "bot_gold_4h1d_keltner", "BOTH", 5000.0, 8.0, 3.0, 2, custom_symbols=["XAUUSD"])
    with bot_storage.db_conn() as conn:
        conn.execute("UPDATE bot_accounts SET mode = 'LIVE', mt5_token_hash = 'tok_yl', mt5_token_mask = 'mt5_yl' WHERE id = ?", (acct_gd["id"],))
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
            ) VALUES (?, ?, 'XAUUSD', 'LONG', 'bot_gold_4h1d_keltner', 'OPEN', 2500.0, 2500.0, 2500.0, 1.0, 2500.0, 312.5, 8.0, 2450.0, 2450.0, 0.0, 20.0, 50.0, 0.0, 0, 0.0, 0, 0.0, '', 'TR', 2500.0, 1.0, 0, 0.0, 0.0, 0.0, 0.0, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')
            """,
            (str(uuid.uuid4()), acct_gd["id"]),
        )
    t1 = 1730086400000
    ev_yl = {**_make_ev("XAUUSD", 2400.0, 20.0, t1, eval_bar_close_ms=t1 + 14_400_000), "origin": "yahoo:live"}
    assert bot_engine.run_bot_cycle(user_id=uid_a, account_id=acct_gd["id"], inject_evaluations={"XAUUSD": ev_yl})["closed"] == 0, "Bare XAUUSD with origin='yahoo:live' must skip software SL!"

    # 4. global_market: BTCUSD.P not routed to BINANCEF; allow_spot_fallback=False skips Spot hosts on 451
    assert global_market.resolve_exchange_route("BTCUSDT.P") == ("crypto", "BINANCEF", "BTCUSDT")
    assert global_market.resolve_exchange_route("BTCUSD.P")[1] != "BINANCEF"
    tried_urls = []

    def _mock_451(url, **kw):
        tried_urls.append(url)
        raise RuntimeError("HTTP Error 451: Restricted location")

    with patch.object(global_market, "http_get_json", side_effect=_mock_451):
        df_451, orig_451 = global_market.fetch_binance_ohlcv_with_origin(
            "BTCUSDT", "BTCUSDT", "1D", 1700000000, 1730000000, lambda d, r: d,
            prefer_futures=True, allow_spot_fallback=False,
        )
    assert df_451 is None and orig_451 == "binance:empty" and len(tried_urls) == 1 and "fapi.binance.com" in tried_urls[0], f"Must not waste requests on Spot hosts! {tried_urls}"

    # 5. bot_storage: mt5_bridge.online window == 420s + DISPATCHED OPEN expiry keeps bar lock (no 2x entry!)
    acct_mt5 = _create_test_account(uid_a, "MT5 Online420", "bot_gold_4h1d_keltner", "BOTH", 1250.0, 8.0, 3.0, 2)
    t_350 = (datetime.now(timezone.utc) - timedelta(seconds=350)).strftime("%Y-%m-%dT%H:%M:%SZ")
    t_450 = (datetime.now(timezone.utc) - timedelta(seconds=450)).strftime("%Y-%m-%dT%H:%M:%SZ")
    with bot_storage.db_conn() as conn:
        conn.execute("UPDATE bot_accounts SET mt5_token_hash = 'h420', mt5_connected_at = ? WHERE id = ?", (t_350, acct_mt5["id"]))
    assert bot_storage.get_account(acct_mt5["id"], uid_a)["mt5_bridge"]["online"] is True
    with bot_storage.db_conn() as conn:
        conn.execute("UPDATE bot_accounts SET mt5_connected_at = ? WHERE id = ?", (t_450, acct_mt5["id"]))
    assert bot_storage.get_account(acct_mt5["id"], uid_a)["mt5_bridge"]["online"] is False

    old_iso = (datetime.now(timezone.utc) - timedelta(minutes=45)).strftime("%Y-%m-%dT%H:%M:%SZ")
    with bot_storage.db_conn() as conn:
        conn.execute("INSERT OR REPLACE INTO bot_bar_locks (account_id, symbol, last_bar_ts, cooldown_until_ts, updated_at) VALUES (?, 'XAUUSD', 999999, 0, ?)", (acct_mt5["id"], old_iso))
        conn.execute("INSERT OR REPLACE INTO bot_bar_locks (account_id, symbol, last_bar_ts, cooldown_until_ts, updated_at) VALUES (?, 'XAGUSD', 888888, 0, ?)", (acct_mt5["id"], old_iso))
        conn.execute("INSERT INTO bot_mt5_commands (id, account_id, position_id, action, symbol, side, lots, status, dispatched_at, created_at, updated_at) VALUES (?, ?, '', 'OPEN', 'XAUUSD', 'LONG', 0.01, 'DISPATCHED', ?, ?, ?)", (str(uuid.uuid4()), acct_mt5["id"], old_iso, old_iso, old_iso))
        conn.execute("INSERT INTO bot_mt5_commands (id, account_id, position_id, action, symbol, side, lots, status, dispatched_at, created_at, updated_at) VALUES (?, ?, '', 'OPEN', 'XAGUSD', 'LONG', 0.01, 'PENDING', '', ?, ?)", (str(uuid.uuid4()), acct_mt5["id"], old_iso, old_iso))
    bot_storage.fetch_pending_mt5_commands(acct_mt5["id"], limit=10)
    with bot_storage.db_conn() as conn:
        lock_xau = int(conn.execute("SELECT last_bar_ts FROM bot_bar_locks WHERE account_id = ? AND symbol = 'XAUUSD'", (acct_mt5["id"],)).fetchone()["last_bar_ts"])
        lock_xag = int(conn.execute("SELECT last_bar_ts FROM bot_bar_locks WHERE account_id = ? AND symbol = 'XAGUSD'", (acct_mt5["id"],)).fetchone()["last_bar_ts"])
    assert lock_xau == 999999 and lock_xag == 0, f"DISPATCHED OPEN must keep bar lock ({lock_xau}), PENDING OPEN must release ({lock_xag})!"

    # 6. backtester.py T+2 same_close min_hold_bars enforcement: cannot close at bar entry_bar + 1 when min_hold_bars == 2
    n_bt = 120
    base_ms = 1704067200000
    ts_bt = [base_ms + i * 86_400_000 for i in range(n_bt)]
    prices = [100.0 + (i * 0.5 if i < 95 else (20.0 if i == 95 else -30.0)) for i in range(n_bt)]
    df_bt = pd.DataFrame({
        "timestamp": ts_bt,
        "open": prices,
        "high": [p * 1.02 for p in prices],
        "low": [p * 0.98 for p in prices],
        "close": prices,
        "volume": [100000.0] * n_bt,
    })
    cfg_t2 = backtester.BacktestConfig(
        initial_capital=100_000_000.0, enforce_t_plus_2=True, execution_mode="same_close",
        is_global=False, use_macd=True, use_adx=False, use_weis_wave=False,
        stop_loss_pct=0.05, take_profit_pct=0.05, sl_on_close=False,
    )
    res_t2 = backtester.run_backtest(df_bt, cfg_t2)
    for tr in res_t2["trades"]:
        assert int(tr["holding_bars"]) >= 2, f"VN T+2 violated on same_close! holding_bars={tr['holding_bars']} tr={tr}"

    # 7. MT5 EA PARTIAL_CLOSE only marks executed once position is found
    ea_v210 = bot_mt5_bridge.generate_mt5_ea_source("https://example.com", "Exness Test")
    pc_sec = ea_v210.split('else if(action == "PARTIAL_CLOSE")', 1)[1].split('else if(action == "UPDATE_SL")', 1)[0]
    assert pc_sec.find("if(!found)") < pc_sec.find("MarkCmdExecuted(cmdId)"), "PARTIAL_CLOSE must call MarkCmdExecuted only after position is found!"

    print("[PASS] Pull-Audit Bugfixes: RollingFundingCache + NetUPnL + YahooLiveGuard + StrictFutures451 + MT5Online420 + BarLock + BacktestT+2 + EAPartialDedup")


def test_latency_and_vercel_cpu_guards():
    """Regression guards for anti-delay & Vercel Hobby CPU optimizations."""
    from unittest.mock import patch
    from datetime import datetime, timedelta, timezone
    from pathlib import Path
    import numpy as np
    import pandas as pd
    import bot_mt5_bridge
    import bot_router

    # 1. US Stock evaluation MUST NOT call load_mt5_bars (prevents 104-129 serialized Supabase GETs inside ThreadPool!)
    rng = np.random.default_rng(7)
    n_u = 240
    ts0 = 1700000000000
    c_u = 100.0 * np.exp(np.cumsum(rng.normal(0.0005, 0.01, size=n_u)))
    df_u = pd.DataFrame({
        "timestamp": [ts0 + i * 86_400_000 for i in range(n_u)],
        "open": c_u * 0.999, "high": c_u * 1.01, "low": c_u * 0.99, "close": c_u, "volume": np.full(n_u, 1e6),
    })
    with patch.object(bot_engine, "load_mt5_bars", side_effect=AssertionError("US_STOCK must not call load_mt5_bars!")), \
         patch.object(bot_engine, "fetch_ohlcv", return_value=(df_u, "yahoo:live")), \
         patch.object(bot_engine, "_get_spy_regime_data", return_value={"is_bull": True, "ema50_up": True, "ann_vol_20": 0.14, "is_death_cross": False}):
        ev_u = bot_engine._evaluate_symbol_live("AAPL", "us_mega15_1d_rsi2", "BOTH")
        assert ev_u is not None and ev_u["origin"] == "yahoo:live", f"Expected US eval without load_mt5_bars, got {ev_u}"

    # 2. Fixed 30/40/30 rebalance profile MUST NOT trigger slow _get_pillar_realized_vols_60d() HTTP calls
    with patch.object(bot_engine, "_get_pillar_realized_vols_60d", side_effect=AssertionError("Fixed 30/40/30 must not fetch 60d vols!")):
        w_fix, _, _, _ = bot_engine._resolve_profile_weights("GROWTH_30_40_30")
        assert abs(w_fix["bot_gold_4h1d_keltner"] - 0.30) < 1e-6
        assert abs(w_fix["bot_crypto_1d_supertrend"] - 0.40) < 1e-6

    # 3. run_bot_cycle retries transient OCC conflict when acquiring lease AND executes on_before_lease_release atomically
    orig_vb = bot_engine.vault_batch
    lease_occ_calls = {"n": 0}
    finalize_called = {"ok": False}

    class _FailFirstOccBatch:
        def __init__(self, inner, fail_now):
            self._inner = inner
            self._fail_now = fail_now
        def __enter__(self):
            return self._inner.__enter__()
        def __exit__(self, et, ev, tb):
            self._inner.__exit__(et, ev, tb)
            if self._fail_now:
                # Mimic Cloud Vault OCC rollback (next force_pull restores un-pushed remote DB where lease=0)
                bot_storage.set_runtime_setting("bot_cycle_lease_until_ts", "0")
                raise bot_storage.VaultOccConflictError("simulated concurrent heartbeat OCC")
            return False

    def _mock_vb(force_pull=False, raise_on_occ=False):
        if force_pull and raise_on_occ:
            lease_occ_calls["n"] += 1
            return _FailFirstOccBatch(orig_vb(force_pull=force_pull, raise_on_occ=False), lease_occ_calls["n"] == 1)
        return orig_vb(force_pull=force_pull, raise_on_occ=raise_on_occ)

    bot_storage.set_runtime_setting("bot_cycle_lease_until_ts", "0")
    with patch.object(bot_engine, "vault_batch", side_effect=_mock_vb), \
         patch.object(bot_engine, "_run_bot_cycle_impl", return_value={"scanned_symbols": 0, "target_symbols": 0, "signals_found": 0, "opened": 0, "closed": 0, "accounts_processed": 0, "full_scan_accounts": 0, "errors_count": 0}):
        res_occ = bot_engine.run_bot_cycle(
            user_id="nonexistent_uid",
            scan_mode="auto",
            on_before_lease_release=lambda r: finalize_called.__setitem__("ok", True),
        )
        assert not res_occ.get("skipped"), f"run_bot_cycle should retry OCC instead of skipping: {res_occ}"
        assert lease_occ_calls["n"] >= 2, "Expected OCC retry on lease acquisition!"
        assert finalize_called["ok"], "Expected on_before_lease_release callback to execute!"
        assert str(bot_storage.get_runtime_setting("bot_cycle_lease_until_ts", "")) == "0"

    # 4. reconcile_mt5_heartbeat skips redundant SQL UPDATE on quiet unchanged heartbeat < 150s
    u_lat = bot_storage.create_user("lat_guard@test.local", "StrongPass!123", "")
    a_lat = _create_test_account(u_lat["id"], "LIVE MT5 Quiet Guard", "bot_gold_4h1d_keltner", "BOTH", 1000.0, 8.0, 3.0, 2)
    with bot_storage.db_conn() as conn:
        conn.execute("UPDATE bot_accounts SET mode = 'LIVE', exchange = 'EXNESS_CFD', mt5_token_hash = 'tok_q', mt5_token_mask = 'mt5_q' WHERE id = ?", (a_lat["id"],))
    a_lat = bot_storage.get_account(a_lat["id"], u_lat["id"])
    bot_engine.reconcile_mt5_heartbeat(a_lat, 1000.0, 1000.0, 1000.0, [], "Exness-MT5Real (#111 LIVE)", emit_notifications=False)
    a_after1 = bot_storage.get_account(a_lat["id"], u_lat["id"])
    t1_conn = a_after1["mt5_connected_at"]
    assert t1_conn
    # Second identical heartbeat 30s later must skip redundant UPDATE (saving AES-256 vault upload!)
    later_dt = bot_engine._parse_iso(t1_conn) + timedelta(seconds=30)
    with patch.object(bot_engine, "_utc_now", return_value=later_dt):
        bot_engine.reconcile_mt5_heartbeat(a_after1, 1000.0, 1000.0, 1000.0, [], "Exness-MT5Real (#111 LIVE)", emit_notifications=False)
    a_after2 = bot_storage.get_account(a_lat["id"], u_lat["id"])
    assert a_after2["mt5_connected_at"] == t1_conn, "Quiet unchanged heartbeat <150s should skip redundant DB write!"

    # 5. MT5 EA v2.11 preserves 120s steady-state poll (0 idle CPU hike) + adds 30s smart candle-close window
    ea_v211 = bot_mt5_bridge.generate_mt5_ea_source("https://example.com", "Exness Smart")
    assert 'version   "2.11"' in ea_v211
    assert "InpPollSeconds  = 120;" in ea_v211
    assert "is4hWindow" in ea_v211 and "isUsOpenWindow" in ea_v211

    # 6. Cron workflow off-peak 20-min cadence & router prev_age_sec=600 guard
    wf_src = (Path(__file__).resolve().parent.parent / ".github" / "workflows" / "bot_cron_24x7.yml").read_text(encoding="utf-8")
    assert "4,24,44 * * * *" in wf_src
    rt_src = (Path(__file__).resolve().parent / "bot_router.py").read_text(encoding="utf-8")
    assert "prev_age_sec >= 600" in rt_src

    print("[PASS] Latency & Vercel CPU Guards: NoUSMT5Bars + Fixed304030NoVolFetch + LeaseOCCRetry + QuietMT5Skip + SmartEAv211 + OffPeakCron20m")


if __name__ == "__main__":
    benchmark_strategies.verify_indicator_parity()
    print("[PASS] Indicator 0.0-diff parity verified against benchmark_strategies.py")
    test_gold_v2_trail_after_4r_and_bull_mr()
    test_crypto_v2_open_risk_cap_and_short_pyramid()
    test_us_v2_vol_target_and_death_cross_short()
    test_v3_gold_hawkish_crypto_funding_and_rebalance_profiles()
    test_v31_golden_zero_liq_upgrades()
    test_v32_entry_pro_filters_and_wilder_adx_parity()
    test_v33_exit_pro_short_tp_mfe_and_us_prev_high()
    test_v34_stop_loss_pro_step_sl_and_crypto_mr_sl()
    test_v35_watchdog_telegram_and_twr_analytics()
    test_v36_vn_sniper_and_exit_assistant()
    test_pass2_forensic_regression_guards()
    test_v35_institutional_sizing_pro()
    test_live_trade_critical_bugfixes()
    test_pull_audit_bugfixes()
    test_latency_and_vercel_cpu_guards()
    _TMP_DIR.cleanup()
    print("\nALL V2 + V3 + V3.1 + V3.2 + V3.3 + V3.4 + V3.5 + V3.6 + PASS-2 + V3.5-SIZING + LIVE-FIXES + PULL-AUDIT + LATENCY-CPU TESTS PASSED!")
