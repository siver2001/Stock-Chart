"""
2-Way Auto-Trading Signal Scanner & Paper-Trading Execution Engine.
Reuses exact zero-lookahead indicators & HTF alignment from backtester.py / indicators.py.

Champion Strategies Supported:
1. bot_crypto_4h1d_2way:
   - Universe: CRYPTO_TOP15 (15 deep-liquidity USDT pairs)
   - Entry: 4h + Closed 1D HTF (Close > EMA50 & SuperTrend == 1 for LONG; mirror for SHORT)
   - Signals: 4h MA100 + OBV + Z-Score (<= -1.5 LONG / >= +1.5 SHORT)
   - Exit: Z-Score reversal (>= +1.5 LONG / <= -1.5 SHORT), Close-SL 2.5*ATR, Disaster Hard-SL 4.0*ATR
   - Leverage: Default 2x (Recommended max 3x), Funding Guard 0.05%/8h, Limit Maker fee 0.04%
2. bot_gold_4h1d_keltner:
   - Universe: GOLD_METALS (XAUUSD, XAGUSD)
   - Entry: 4h + Closed 1D HTF (EMA50 + SuperTrend) + 4h KELTNER_BO + ADX > 22
   - Exit: Hard SL 1.5*ATR, Hard TP 3.0*ATR (R:R 1:2)
   - Leverage: Default 5x (up to 10x)
3. vn_sniper_1d:
   - Universe: VN30 (or custom VN symbols)
   - Entry: 1D Long-Only Golden Cross + VNINDEX > MA50 + OBV + Z-Score <= -1.5
   - Mode: Alert-Only / Paper Spot (1x)

Notification Isolation Guarantee:
- Even when an account is LOCKED, PAUSED, or in ALERT_ONLY mode, signals are STILL scanned,
  persisted to bot_signals, and pushed to Telegram — while strictly blocking any order execution.
"""

from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from backtester import _build_htf_trend_masks
from bot_storage import (
    append_audit_log,
    db_conn,
    get_account,
    init_bot_db,
    list_accounts,
    record_signal,
)
from bot_telegram import notify_security_event, notify_signal, notify_trade_execution
from data_provider import fetch_ohlcv
from indicators import attach_all_indicators, compute_extra_indicator_signals
from screener import SCREENER_PRESET_UNIVERSES, get_vni_regime_data

STRATEGY_CATALOG: Dict[str, Dict[str, Any]] = {
    "bot_crypto_4h1d_2way": {
        "id": "bot_crypto_4h1d_2way",
        "name": "Crypto Top-15 · 2 Chiều (4h + 1D)",
        "market": "CRYPTO",
        "timeframe": "4h",
        "htf_timeframe": "1D",
        "default_leverage": 2.0,
        "recommended_max_leverage": 3.0,
        "hard_max_leverage": 5.0,
        "default_slots": 6,
        "default_direction": "BOTH",
        "universe": SCREENER_PRESET_UNIVERSES["CRYPTO_TOP15"],
        "fee_maker": 0.0004,
        "fee_taker": 0.0006,
        "default_funding_8h": 0.0001,
        "summary": "4h MA100 + OBV + Z-Score đồng pha 1D EMA50+SuperTrend · SL 2.5×ATR / Hard SL 4×ATR · x2 an toàn",
    },
    "bot_gold_4h1d_keltner": {
        "id": "bot_gold_4h1d_keltner",
        "name": "Vàng / Bạc · 2 Chiều Keltner (4h + 1D)",
        "market": "GOLD",
        "timeframe": "4h",
        "htf_timeframe": "1D",
        "default_leverage": 5.0,
        "recommended_max_leverage": 5.0,
        "hard_max_leverage": 10.0,
        "default_slots": 2,
        "default_direction": "BOTH",
        "universe": ["XAUUSD", "XAGUSD"],
        "fee_maker": 0.0002,
        "fee_taker": 0.0004,
        "default_funding_8h": 0.00005,
        "summary": "4h Keltner Breakout + ADX>22 đồng pha 1D · Hard SL 1.5×ATR / TP 3×ATR (R:R 1:2) · x5 tối ưu",
    },
    "vn_sniper_1d": {
        "id": "vn_sniper_1d",
        "name": "Cổ phiếu VN · Sniper 1D (Long Only)",
        "market": "VN_STOCK",
        "timeframe": "1D",
        "htf_timeframe": "",
        "default_leverage": 1.0,
        "recommended_max_leverage": 1.0,
        "hard_max_leverage": 1.0,
        "default_slots": 5,
        "default_direction": "LONG",
        "universe": SCREENER_PRESET_UNIVERSES["VN30"][:15],
        "fee_maker": 0.0015,
        "fee_taker": 0.0015,
        "default_funding_8h": 0.0,
        "summary": "1D Golden Cross + VNINDEX>MA50 + OBV + Z-Score · Chỉ báo mua & cảnh báo Telegram",
    },
}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _utc_iso() -> str:
    return _utc_now().strftime("%Y-%m-%dT%H:%M:%SZ")


def _today_utc() -> str:
    return _utc_now().strftime("%Y-%m-%d")


def _parse_iso(ts: str) -> datetime:
    try:
        return datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except Exception:
        return _utc_now()


def _resolve_symbols_for_account(account: Dict[str, Any]) -> List[str]:
    strat = STRATEGY_CATALOG.get(account.get("strategy", ""), STRATEGY_CATALOG["bot_crypto_4h1d_2way"])
    custom = account.get("custom_symbols") or []
    base = [s.upper() for s in custom] if custom else list(strat["universe"])
    blacklist = {s.upper() for s in (account.get("symbol_blacklist") or [])}
    return [s for s in base if s not in blacklist]


def _evaluate_symbol_live(symbol: str, strategy_id: str, direction: str = "BOTH") -> Optional[Dict[str, Any]]:
    """
    Fetches live OHLCV (with HTF 1D alignment if applicable) and evaluates the latest CLOSED bar.
    Returns live price, ATR, signal side ('LONG'/'SHORT'/None), exit flags, SL/HardSL/TP levels.
    """
    strat = STRATEGY_CATALOG.get(strategy_id, STRATEGY_CATALOG["bot_crypto_4h1d_2way"])
    tf = strat["timeframe"]
    htf = strat["htf_timeframe"]
    lookback_days = 180 if tf == "4h" else 520
    end_date = (_utc_now() + timedelta(days=1)).strftime("%Y-%m-%d")
    start_date = (_utc_now() - timedelta(days=lookback_days)).strftime("%Y-%m-%d")

    try:
        df, origin = fetch_ohlcv(symbol, start_date=start_date, end_date=end_date, interval=tf)
    except Exception:
        return None
    if df is None or len(df) < 60:
        return None

    df = df.reset_index(drop=True)
    df = attach_all_indicators(df)

    # Use last fully formed bar (-2 if latest is live forming, fallback -1 if daily)
    eval_idx = len(df) - 2 if (tf == "4h" and len(df) >= 62) else len(df) - 1
    live_idx = len(df) - 1

    close_s = df["close"].astype(float)
    high_s = df["high"].astype(float)
    low_s = df["low"].astype(float)
    live_price = float(close_s.iloc[live_idx])
    eval_close = float(close_s.iloc[eval_idx])
    eval_high = float(high_s.iloc[eval_idx])
    eval_low = float(low_s.iloc[eval_idx])

    # ATR(14)
    prev_c = close_s.shift(1).fillna(close_s)
    tr = pd.concat([(high_s - low_s).abs(), (high_s - prev_c).abs(), (low_s - prev_c).abs()], axis=1).max(axis=1)
    atr_s = tr.ewm(alpha=1.0 / 14.0, adjust=False).mean()
    atr_val = float(atr_s.iloc[eval_idx]) if not np.isnan(atr_s.iloc[eval_idx]) else max(eval_close * 0.01, 1e-6)
    atr_val = max(atr_val, eval_close * 0.001)

    # Zero-lookahead HTF trend mask
    htf_bull = True
    htf_bear = True
    if htf:
        try:
            hb_arr, hs_arr = _build_htf_trend_masks(df, symbol, htf)
            htf_bull = bool(hb_arr[eval_idx])
            htf_bear = bool(hs_arr[eval_idx])
        except Exception:
            htf_bull = True
            htf_bear = True

    extra = compute_extra_indicator_signals(df, ["OBV", "ZSCORE", "KELTNER_BO"])
    z_buy_arr = extra.get("ZSCORE", (None, None))[0]
    z_sell_arr = extra.get("ZSCORE", (None, None))[1]
    obv_buy_arr = extra.get("OBV", (None, None))[0]
    obv_sell_arr = extra.get("OBV", (None, None))[1]
    kelt_buy_arr = extra.get("KELTNER_BO", (None, None))[0]
    kelt_sell_arr = extra.get("KELTNER_BO", (None, None))[1]

    # Compute raw Z-Score for crisp UI telemetry
    sma20 = close_s.rolling(20, min_periods=10).mean()
    std20 = close_s.rolling(20, min_periods=10).std().replace(0, np.nan)
    z_val = float(((close_s - sma20) / std20).iloc[eval_idx]) if not np.isnan(((close_s - sma20) / std20).iloc[eval_idx]) else 0.0

    signal_side: Optional[str] = None
    exit_long_signal = False
    exit_short_signal = False
    stop_loss = 0.0
    hard_stop = 0.0
    take_profit = 0.0
    score_text = ""

    if strategy_id == "bot_crypto_4h1d_2way":
        ma100 = close_s.rolling(100, min_periods=50).mean()
        ma100_v = float(ma100.iloc[eval_idx]) if not np.isnan(ma100.iloc[eval_idx]) else eval_close
        obv_b = bool(obv_buy_arr[eval_idx]) if obv_buy_arr is not None else False
        obv_s = bool(obv_sell_arr[eval_idx]) if obv_sell_arr is not None else False
        z_b = bool(z_buy_arr[eval_idx]) if z_buy_arr is not None else (z_val <= -1.5)
        z_s = bool(z_sell_arr[eval_idx]) if z_sell_arr is not None else (z_val >= 1.5)

        long_ok = htf_bull and (eval_close > ma100_v) and obv_b and z_b
        short_ok = htf_bear and (eval_close < ma100_v) and obv_s and z_s

        exit_long_signal = bool(z_val >= 1.5)
        exit_short_signal = bool(z_val <= -1.5)

        if long_ok and direction in ("BOTH", "LONG"):
            signal_side = "LONG"
            stop_loss = round(live_price - 2.5 * atr_val, 6)
            hard_stop = round(live_price - 4.0 * atr_val, 6)
            take_profit = 0.0  # Dynamic Z-Score >= +1.5 exit
            score_text = f"1D Bull + MA100↑ + OBV↑ + Z={z_val:.2f}"
        elif short_ok and direction in ("BOTH", "SHORT"):
            signal_side = "SHORT"
            stop_loss = round(live_price + 2.5 * atr_val, 6)
            hard_stop = round(live_price + 4.0 * atr_val, 6)
            take_profit = 0.0  # Dynamic Z-Score <= -1.5 exit
            score_text = f"1D Bear + MA100↓ + OBV↓ + Z={z_val:.2f}"

    elif strategy_id == "bot_gold_4h1d_keltner":
        adx_val = float(df["adx"].iloc[eval_idx]) if "adx" in df.columns and not np.isnan(df["adx"].iloc[eval_idx]) else 0.0
        kb = bool(kelt_buy_arr[eval_idx]) if kelt_buy_arr is not None else False
        ks = bool(kelt_sell_arr[eval_idx]) if kelt_sell_arr is not None else False
        long_ok = htf_bull and kb and (adx_val > 22.0)
        short_ok = htf_bear and ks and (adx_val > 22.0)

        if long_ok and direction in ("BOTH", "LONG"):
            signal_side = "LONG"
            stop_loss = round(live_price - 1.5 * atr_val, 4)
            hard_stop = stop_loss
            take_profit = round(live_price + 3.0 * atr_val, 4)
            score_text = f"1D Bull + Keltner BO↑ + ADX={adx_val:.1f}"
        elif short_ok and direction in ("BOTH", "SHORT"):
            signal_side = "SHORT"
            stop_loss = round(live_price + 1.5 * atr_val, 4)
            hard_stop = stop_loss
            take_profit = round(live_price - 3.0 * atr_val, 4)
            score_text = f"1D Bear + Keltner BO↓ + ADX={adx_val:.1f}"

    elif strategy_id == "vn_sniper_1d":
        ma50 = close_s.rolling(50, min_periods=30).mean()
        ma200 = close_s.rolling(200, min_periods=100).mean()
        gc_ok = bool(
            not np.isnan(ma200.iloc[eval_idx])
            and eval_close > float(ma200.iloc[eval_idx])
            and float(ma50.iloc[eval_idx]) > float(ma200.iloc[eval_idx])
        )
        _, vni_status = get_vni_regime_data()
        vni_ok = bool(vni_status.get("is_bullish", True))
        obv_b = bool(obv_buy_arr[eval_idx]) if obv_buy_arr is not None else False
        z_b = bool(z_buy_arr[eval_idx]) if z_buy_arr is not None else (z_val <= -1.5)
        exit_long_signal = bool(z_val >= 1.5)
        if gc_ok and vni_ok and obv_b and z_b and direction in ("BOTH", "LONG"):
            signal_side = "LONG"
            stop_loss = round(live_price * 0.93, 2)
            hard_stop = round(live_price * 0.91, 2)
            take_profit = round(live_price * 1.20, 2)
            score_text = f"GoldenCross + VNI↑ + OBV↑ + Z={z_val:.2f}"

    return {
        "symbol": symbol,
        "origin": origin,
        "live_price": live_price,
        "eval_close": eval_close,
        "eval_high": eval_high,
        "eval_low": eval_low,
        "atr": atr_val,
        "zscore": round(z_val, 2),
        "htf_bull": htf_bull,
        "htf_bear": htf_bear,
        "signal_side": signal_side,
        "exit_long_signal": exit_long_signal,
        "exit_short_signal": exit_short_signal,
        "stop_loss": stop_loss,
        "hard_stop": hard_stop,
        "take_profit": take_profit,
        "funding_rate_8h": strat["default_funding_8h"],
        "score_text": score_text,
    }


def _close_position_internal(
    account: Dict[str, Any],
    pos: Dict[str, Any],
    exit_price: float,
    reason: str,
) -> Dict[str, Any]:
    strat = STRATEGY_CATALOG.get(account["strategy"], STRATEGY_CATALOG["bot_crypto_4h1d_2way"])
    fee_rate = strat["fee_taker"] if "HARD" in reason.upper() or "PANIC" in reason.upper() else strat["fee_maker"]
    qty = float(pos["qty"])
    entry_price = float(pos["entry_price"])
    margin = max(float(pos["margin_usd"]), 1e-6)
    notional_exit = abs(qty * exit_price)
    exit_fee = notional_exit * fee_rate
    total_fee = float(pos.get("fee_paid_usd") or 0.0) + exit_fee
    funding = float(pos.get("funding_paid_usd") or 0.0)

    if pos["side"].upper() == "LONG":
        gross_pnl = (exit_price - entry_price) * qty
    else:
        gross_pnl = (entry_price - exit_price) * qty

    net_pnl = gross_pnl - total_fee - funding
    net_pnl_pct = (net_pnl / margin) * 100.0
    now = _utc_iso()

    with db_conn() as conn:
        conn.execute(
            """
            UPDATE bot_positions
            SET status = 'CLOSED', current_price = ?, exit_price = ?, exit_reason = ?,
                fee_paid_usd = ?, unrealized_pnl_usd = 0.0, unrealized_pnl_pct = 0.0,
                realized_pnl_usd = ?, realized_pnl_pct = ?, closed_at = ?
            WHERE id = ?
            """,
            (exit_price, exit_price, reason, round(total_fee, 4), round(net_pnl, 2), round(net_pnl_pct, 2), now, pos["id"]),
        )
        conn.execute(
            """
            INSERT INTO bot_orders (id, account_id, position_id, symbol, side, action, order_type, mode, price, qty, notional_usd, fee_usd, reason, created_at)
            VALUES (?, ?, ?, ?, ?, 'CLOSE', ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                account["id"],
                pos["id"],
                pos["symbol"],
                pos["side"],
                "MARKET" if "PANIC" in reason.upper() or "HARD" in reason.upper() else account["order_type"],
                account["mode"],
                exit_price,
                qty,
                round(notional_exit, 2),
                round(exit_fee, 4),
                reason,
                now,
            ),
        )
        row = conn.execute("SELECT equity_usd, peak_equity_usd FROM bot_accounts WHERE id = ?", (account["id"],)).fetchone()
        new_eq = max(0.0, float(row["equity_usd"]) + net_pnl)
        new_peak = max(float(row["peak_equity_usd"]), new_eq)
        conn.execute(
            "UPDATE bot_accounts SET equity_usd = ?, peak_equity_usd = ?, updated_at = ? WHERE id = ?",
            (round(new_eq, 2), round(new_peak, 2), now, account["id"]),
        )

    notify_trade_execution(
        user_id=account["user_id"],
        account_name=account["name"],
        mode=account["mode"],
        action="CLOSE",
        symbol=pos["symbol"],
        side=pos["side"],
        price=exit_price,
        qty=qty,
        leverage=float(pos["leverage"]),
        pnl_usd=net_pnl,
        pnl_pct=net_pnl_pct,
        reason=reason,
    )
    return {
        "position_id": pos["id"],
        "symbol": pos["symbol"],
        "side": pos["side"],
        "exit_price": exit_price,
        "realized_pnl_usd": round(net_pnl, 2),
        "realized_pnl_pct": round(net_pnl_pct, 2),
        "reason": reason,
    }


def close_position_manual(user_id: str, position_id: str, reason: str = "Đóng lệnh thủ công") -> Optional[Dict[str, Any]]:
    init_bot_db()
    with db_conn() as conn:
        row = conn.execute(
            """
            SELECT p.*, a.user_id AS owner_id
            FROM bot_positions p
            JOIN bot_accounts a ON a.id = p.account_id
            WHERE p.id = ? AND a.user_id = ? AND p.status = 'OPEN'
            """,
            (position_id, user_id),
        ).fetchone()
    if not row:
        return None
    pos = dict(row)
    account = get_account(pos["account_id"], user_id)
    if not account:
        return None
    live_price = float(pos["current_price"] or pos["entry_price"])
    # Refresh live quote quickly
    try:
        eval_res = _evaluate_symbol_live(pos["symbol"], account["strategy"], account["direction"])
        if eval_res and eval_res.get("live_price", 0) > 0:
            live_price = float(eval_res["live_price"])
    except Exception:
        pass
    closed = _close_position_internal(account, pos, live_price, reason)
    append_audit_log(
        user_id=user_id,
        account_id=account["id"],
        event_type="MANUAL_CLOSE_POSITION",
        severity="WARN",
        summary=f"Đóng lệnh tay {pos['side']} {pos['symbol']} @ {live_price:,.4f} ({closed['realized_pnl_usd']:+.2f}$)",
        detail=closed,
    )
    return closed


def panic_close_accounts(user_id: str, account_id: Optional[str] = None, ip_address: str = "") -> Dict[str, Any]:
    """
    Emergency Kill-Switch:
    - Immediately closes all OPEN positions (for target account or ALL accounts)
    - Locks & switches targeted accounts to ALERT_ONLY so no new orders can be fired
    - Keeps Telegram notifications alive and sends high-priority security alert!
    """
    init_bot_db()
    accounts = [get_account(account_id, user_id)] if account_id else list_accounts(user_id)
    accounts = [a for a in accounts if a is not None]
    closed_list = []

    for acct in accounts:
        with db_conn() as conn:
            open_rows = conn.execute(
                "SELECT * FROM bot_positions WHERE account_id = ? AND status = 'OPEN'",
                (acct["id"],),
            ).fetchall()
        for r in open_rows:
            pos = dict(r)
            exit_p = float(pos["current_price"] or pos["entry_price"])
            closed_list.append(_close_position_internal(acct, pos, exit_p, "PANIC_CLOSE_ALL"))

        with db_conn() as conn:
            conn.execute(
                """
                UPDATE bot_accounts
                SET mode = 'ALERT_ONLY', is_locked = 1, is_paused = 1,
                    circuit_breaker_reason = 'PANIC CLOSE ALL kích hoạt bởi chủ tài khoản',
                    updated_at = ?
                WHERE id = ? AND user_id = ?
                """,
                (_utc_iso(), acct["id"], user_id),
            )

    summary = f"🚨 PANIC CLOSE ALL: Đã đóng {len(closed_list)} vị thế và khóa {len(accounts)} tài khoản về ALERT_ONLY."
    append_audit_log(
        user_id=user_id,
        account_id=account_id or "",
        event_type="PANIC_CLOSE_ALL",
        severity="CRITICAL",
        ip_address=ip_address,
        summary=summary,
        detail={"closed_count": len(closed_list), "locked_accounts": [a["id"] for a in accounts]},
    )
    notify_security_event(user_id, "🚨 PANIC CLOSE ALL ĐÃ KÍCH HOẠT", summary, ip_address=ip_address)
    return {
        "closed_positions": closed_list,
        "closed_count": len(closed_list),
        "locked_accounts_count": len(accounts),
        "message": summary,
    }


def _check_and_apply_circuit_breakers(account: Dict[str, Any], live_equity: float) -> Optional[str]:
    today = _today_utc()
    daily_date = account.get("daily_date") or today
    daily_start = float(account.get("daily_start_equity_usd") or account.get("capital_usd") or 1.0)
    peak_eq = max(float(account.get("peak_equity_usd") or account.get("capital_usd") or 1.0), live_equity)

    if daily_date != today:
        daily_start = live_equity
        with db_conn() as conn:
            conn.execute(
                "UPDATE bot_accounts SET daily_date = ?, daily_start_equity_usd = ?, peak_equity_usd = ? WHERE id = ?",
                (today, round(daily_start, 2), round(peak_eq, 2), account["id"]),
            )
    else:
        with db_conn() as conn:
            conn.execute("UPDATE bot_accounts SET peak_equity_usd = ? WHERE id = ?", (round(peak_eq, 2), account["id"]))

    daily_loss_pct = ((daily_start - live_equity) / max(daily_start, 1.0)) * 100.0
    dd_pct = ((peak_eq - live_equity) / max(peak_eq, 1.0)) * 100.0

    reason = None
    if daily_loss_pct >= float(account.get("daily_max_loss_pct") or 5.0):
        reason = f"Ngắt mạch Lỗ Ngày -{daily_loss_pct:.2f}% (ngưỡng -{account['daily_max_loss_pct']}%)"
    elif dd_pct >= float(account.get("max_dd_pct") or 15.0):
        reason = f"Ngắt mạch Max Drawdown -{dd_pct:.2f}% (ngưỡng -{account['max_dd_pct']}%)"

    if reason and account["mode"] != "ALERT_ONLY":
        with db_conn() as conn:
            conn.execute(
                "UPDATE bot_accounts SET mode = 'ALERT_ONLY', is_paused = 1, circuit_breaker_reason = ?, updated_at = ? WHERE id = ?",
                (reason, _utc_iso(), account["id"]),
            )
        append_audit_log(
            user_id=account["user_id"],
            account_id=account["id"],
            event_type="CIRCUIT_BREAKER_TRIGGERED",
            severity="CRITICAL",
            summary=f"{account['name']}: {reason} → Đã chuyển sang ALERT_ONLY (vẫn gửi tín hiệu Telegram).",
        )
        notify_security_event(
            account["user_id"],
            f"🛑 NGẮT MẠCH BẢO VỆ · {account['name']}",
            f"{reason}\nBot đã tự động chuyển tài khoản sang ALERT_ONLY (không mở lệnh mới, vẫn gửi tín hiệu).",
        )
    return reason


def run_bot_cycle(
    user_id: Optional[str] = None,
    account_id: Optional[str] = None,
    inject_evaluations: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Runs one complete live scan & Paper-Trading execution cycle for user's accounts.
    - Scans unique symbols in parallel (thread pool)
    - Updates open positions (MTM PnL, 8h Funding, SL/Hard-SL/TP/Z-Score Exits)
    - Enforces Daily Loss & Max Drawdown Circuit Breakers
    - Records signals & sends Telegram alerts EVEN IF account is LOCKED/PAUSED/ALERT_ONLY
    - Opens new Paper positions ONLY for unlocked, unpaused PAPER accounts with free slots
    """
    init_bot_db()
    if account_id:
        acct = get_account(account_id, user_id)
        accounts = [acct] if acct else []
    else:
        accounts = list_accounts(user_id)

    if not accounts:
        return {"scanned_symbols": 0, "signals_found": 0, "opened": 0, "closed": 0, "accounts_processed": 0}

    # Build unique (symbol, strategy) scan jobs
    scan_jobs: Dict[Tuple[str, str], str] = {}
    acct_symbols_map: Dict[str, List[str]] = {}
    for acct in accounts:
        syms = _resolve_symbols_for_account(acct)
        # Also include any currently open position symbols so they always get marked-to-market
        with db_conn() as conn:
            open_syms = [r["symbol"] for r in conn.execute("SELECT DISTINCT symbol FROM bot_positions WHERE account_id = ? AND status = 'OPEN'", (acct["id"],)).fetchall()]
        merged = list(dict.fromkeys(syms + open_syms))
        acct_symbols_map[acct["id"]] = merged
        for s in merged:
            scan_jobs[(s, acct["strategy"])] = acct["direction"]

    # Fetch & evaluate in parallel (or use injected test fixture if provided)
    eval_results: Dict[Tuple[str, str], Dict[str, Any]] = {}
    if inject_evaluations is not None:
        for (sym, strat_id) in scan_jobs:
            if sym in inject_evaluations:
                eval_results[(sym, strat_id)] = inject_evaluations[sym]
    else:
        with ThreadPoolExecutor(max_workers=6) as pool:
            fut_map = {
                pool.submit(_evaluate_symbol_live, sym, strat_id, "BOTH"): (sym, strat_id)
                for (sym, strat_id) in scan_jobs
            }
            for fut in as_completed(fut_map):
                key = fut_map[fut]
                try:
                    res = fut.result()
                    if res:
                        eval_results[key] = res
                except Exception:
                    continue

    total_signals = 0
    total_opened = 0
    total_closed = 0
    now_dt = _utc_now()
    now_iso = _utc_iso()

    for acct in accounts:
        aid = acct["id"]
        uid = acct["user_id"]
        strat_id = acct["strategy"]
        strat = STRATEGY_CATALOG.get(strat_id, STRATEGY_CATALOG["bot_crypto_4h1d_2way"])

        # 1. Manage existing OPEN positions (Mark-to-Market + Funding + SL/TP/Exit)
        with db_conn() as conn:
            open_rows = [dict(r) for r in conn.execute("SELECT * FROM bot_positions WHERE account_id = ? AND status = 'OPEN'", (aid,)).fetchall()]

        open_symbols = set()
        total_upnl = 0.0
        for pos in open_rows:
            sym = pos["symbol"]
            ev = eval_results.get((sym, strat_id))
            if not ev:
                open_symbols.add(sym)
                total_upnl += float(pos.get("unrealized_pnl_usd") or 0.0)
                continue

            live_p = float(ev["live_price"])
            eval_c = float(ev["eval_close"])
            eval_h = float(ev["eval_high"])
            eval_l = float(ev["eval_low"])
            side = pos["side"].upper()
            qty = float(pos["qty"])
            entry_p = float(pos["entry_price"])
            margin = max(float(pos["margin_usd"]), 1e-6)

            # Accrue 8h Funding for leveraged perpetuals
            funding_paid = float(pos.get("funding_paid_usd") or 0.0)
            last_f_dt = _parse_iso(pos.get("last_funding_at") or pos["opened_at"])
            hours_elapsed = (now_dt - last_f_dt).total_seconds() / 3600.0
            last_f_iso = pos.get("last_funding_at") or pos["opened_at"]
            if hours_elapsed >= 8.0 and strat["default_funding_8h"] > 0:
                periods = int(hours_elapsed // 8)
                funding_paid += abs(qty * live_p) * strat["default_funding_8h"] * periods
                last_f_iso = now_iso

            # Check Hard Stop / Hard TP / Close-SL / Signal Exit
            exit_reason = None
            exit_p = live_p
            hard_sl = float(pos["hard_stop_price"] or 0.0)
            close_sl = float(pos["stop_loss_price"] or 0.0)
            tp = float(pos["take_profit_price"] or 0.0)

            if side == "LONG":
                if hard_sl > 0 and (live_p <= hard_sl or eval_l <= hard_sl):
                    exit_reason, exit_p = "HARD_STOP_LOSS", hard_sl
                elif tp > 0 and (live_p >= tp or eval_h >= tp):
                    exit_reason, exit_p = "HARD_TAKE_PROFIT", tp
                elif close_sl > 0 and eval_c <= close_sl:
                    exit_reason, exit_p = "CLOSE_SL_ATR", eval_c
                elif ev.get("exit_long_signal"):
                    exit_reason, exit_p = "ZSCORE_TP_EXIT", live_p
            else:
                if hard_sl > 0 and (live_p >= hard_sl or eval_h >= hard_sl):
                    exit_reason, exit_p = "HARD_STOP_LOSS", hard_sl
                elif tp > 0 and (live_p <= tp or eval_l <= tp):
                    exit_reason, exit_p = "HARD_TAKE_PROFIT", tp
                elif close_sl > 0 and eval_c >= close_sl:
                    exit_reason, exit_p = "CLOSE_SL_ATR", eval_c
                elif ev.get("exit_short_signal"):
                    exit_reason, exit_p = "ZSCORE_TP_EXIT", live_p

            if exit_reason:
                pos["funding_paid_usd"] = funding_paid
                _close_position_internal(acct, pos, exit_p, exit_reason)
                total_closed += 1
            else:
                open_symbols.add(sym)
                gross = (live_p - entry_p) * qty if side == "LONG" else (entry_p - live_p) * qty
                upnl = gross - float(pos.get("fee_paid_usd") or 0.0) - funding_paid
                upnl_pct = (upnl / margin) * 100.0
                total_upnl += upnl
                with db_conn() as conn:
                    conn.execute(
                        """
                        UPDATE bot_positions
                        SET current_price = ?, funding_paid_usd = ?, last_funding_at = ?,
                            unrealized_pnl_usd = ?, unrealized_pnl_pct = ?
                        WHERE id = ?
                        """,
                        (live_p, round(funding_paid, 4), last_f_iso, round(upnl, 2), round(upnl_pct, 2), pos["id"]),
                    )

        # Refresh account state & check Circuit Breakers
        fresh_acct = get_account(aid, uid) or acct
        breaker = _check_and_apply_circuit_breakers(fresh_acct, float(fresh_acct["equity_usd"]) + total_upnl)
        if breaker:
            fresh_acct = get_account(aid, uid) or fresh_acct

        # 2. Scan signals & optionally execute new PAPER entries
        can_auto_trade = (
            fresh_acct["mode"] == "PAPER"
            and not fresh_acct["is_locked"]
            and not fresh_acct["is_paused"]
        )
        max_slots = max(1, int(fresh_acct["max_slots"]))
        direction_cfg = str(fresh_acct["direction"] or "BOTH").upper()

        for sym in acct_symbols_map.get(aid, []):
            ev = eval_results.get((sym, strat_id))
            if not ev or not ev.get("signal_side"):
                continue
            sig_side = str(ev["signal_side"]).upper()
            if direction_cfg != "BOTH" and sig_side != direction_cfg:
                continue

            total_signals += 1
            funding_8h = float(ev.get("funding_rate_8h") or 0.0)
            funding_blocked = funding_8h > float(fresh_acct.get("max_funding_rate_8h") or 0.0005)

            # Determine execution status (Notification Isolation: ALWAYS record + notify!)
            if fresh_acct["is_locked"]:
                sig_status = "ALERT_ONLY_LOCKED"
                note = "Tài khoản đang KHÓA an toàn — chỉ gửi thông báo, không đặt lệnh."
            elif fresh_acct["is_paused"]:
                sig_status = "ALERT_ONLY_PAUSED"
                note = "Tài khoản đang TẠM DỪNG — chỉ gửi thông báo."
            elif fresh_acct["mode"] == "ALERT_ONLY":
                sig_status = "ALERT_ONLY"
                note = "Chế độ chỉ cảnh báo (Alert-Only)."
            elif fresh_acct["mode"] in ("TESTNET", "LIVE"):
                sig_status = "PENDING_EXECUTION_PHASE3"
                note = f"Chế độ {fresh_acct['mode']} chờ kích hoạt Executor Phase 3 (đã gửi tín hiệu)."
            elif sym in open_symbols:
                sig_status = "SKIPPED_ALREADY_OPEN"
                note = f"Đang có vị thế mở trên {sym}."
            elif len(open_symbols) >= max_slots:
                sig_status = "SKIPPED_MAX_SLOTS"
                note = f"Đã đủ {max_slots} slot đồng thời."
            elif funding_blocked:
                sig_status = "SKIPPED_HIGH_FUNDING"
                note = f"Funding {funding_8h*100:.3f}%/8h vượt trần {float(fresh_acct['max_funding_rate_8h'])*100:.3f}%."
            elif can_auto_trade:
                # Execute Paper-Trading Order!
                live_p = float(ev["live_price"])
                lev = float(fresh_acct["leverage"])
                eq_now = max(float(fresh_acct["equity_usd"]), 50.0)
                margin_usd = eq_now / max_slots
                notional_usd = margin_usd * lev
                qty = notional_usd / max(live_p, 1e-8)
                fee_rate = strat["fee_maker"] if fresh_acct["order_type"] == "LIMIT_MAKER" else strat["fee_taker"]
                open_fee = notional_usd * fee_rate
                pos_id = str(uuid.uuid4())
                with db_conn() as conn:
                    conn.execute(
                        """
                        INSERT INTO bot_positions (
                            id, account_id, symbol, side, strategy, status,
                            entry_price, current_price, qty, notional_usd, margin_usd, leverage,
                            stop_loss_price, hard_stop_price, take_profit_price, atr_at_entry,
                            funding_paid_usd, fee_paid_usd, unrealized_pnl_usd, unrealized_pnl_pct,
                            opened_at, last_funding_at
                        ) VALUES (?, ?, ?, ?, ?, 'OPEN', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0.0, ?, ?, ?, ?, ?)
                        """,
                        (
                            pos_id, aid, sym, sig_side, strat_id,
                            live_p, live_p, qty, round(notional_usd, 2), round(margin_usd, 2), lev,
                            float(ev["stop_loss"]), float(ev["hard_stop"]), float(ev["take_profit"]), float(ev["atr"]),
                            round(open_fee, 4), round(-open_fee, 2), round((-open_fee / margin_usd) * 100.0, 2),
                            now_iso, now_iso,
                        ),
                    )
                    conn.execute(
                        """
                        INSERT INTO bot_orders (id, account_id, position_id, symbol, side, action, order_type, mode, price, qty, notional_usd, fee_usd, reason, created_at)
                        VALUES (?, ?, ?, ?, ?, 'OPEN', ?, 'PAPER', ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            str(uuid.uuid4()), aid, pos_id, sym, sig_side, fresh_acct["order_type"],
                            live_p, qty, round(notional_usd, 2), round(open_fee, 4), ev.get("score_text", ""), now_iso,
                        ),
                    )
                open_symbols.add(sym)
                total_opened += 1
                sig_status = "EXECUTED_PAPER"
                note = f"Đã khớp PAPER {sig_side} x{lev:g} · Ký quỹ ${margin_usd:,.0f}"
                notify_trade_execution(
                    user_id=uid,
                    account_name=fresh_acct["name"],
                    mode="PAPER",
                    action="OPEN",
                    symbol=sym,
                    side=sig_side,
                    price=live_p,
                    qty=qty,
                    leverage=lev,
                    reason=ev.get("score_text", ""),
                )
            else:
                sig_status = "ALERT_ONLY"
                note = "Chỉ ghi nhận tín hiệu."

            record_signal(
                user_id=uid,
                account_id=aid,
                symbol=sym,
                strategy=strat_id,
                timeframe=strat["timeframe"],
                htf_timeframe=strat["htf_timeframe"],
                side=sig_side,
                price=float(ev["live_price"]),
                stop_loss=float(ev["stop_loss"]),
                hard_stop=float(ev["hard_stop"]),
                take_profit=float(ev["take_profit"]),
                atr=float(ev["atr"]),
                funding_rate_8h=funding_8h,
                score_text=ev.get("score_text", ""),
                status=sig_status,
                note=note,
            )
            notify_signal(
                user_id=uid,
                account_name=fresh_acct["name"],
                symbol=sym,
                side=sig_side,
                timeframe=strat["timeframe"],
                htf_timeframe=strat["htf_timeframe"],
                price=float(ev["live_price"]),
                stop_loss=float(ev["stop_loss"]),
                hard_stop=float(ev["hard_stop"]),
                take_profit=float(ev["take_profit"]),
                status_label=sig_status,
                note=note,
            )

        with db_conn() as conn:
            conn.execute("UPDATE bot_accounts SET last_scan_at = ? WHERE id = ?", (now_iso, aid))

    return {
        "scanned_symbols": len(eval_results),
        "signals_found": total_signals,
        "opened": total_opened,
        "closed": total_closed,
        "accounts_processed": len(accounts),
        "scanned_at": now_iso,
    }
