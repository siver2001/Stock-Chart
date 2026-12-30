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
bot_storage.DB_PATH = Path(os.environ["BOT_DB_PATH"])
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


if __name__ == "__main__":
    benchmark_strategies.verify_indicator_parity()
    print("[PASS] Indicator 0.0-diff parity verified against benchmark_strategies.py")
    test_gold_v2_trail_after_4r_and_bull_mr()
    test_crypto_v2_open_risk_cap_and_short_pyramid()
    test_us_v2_vol_target_and_death_cross_short()
    _TMP_DIR.cleanup()
    print("\nALL V2 BOT ENGINE TESTS PASSED!")
