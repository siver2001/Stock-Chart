"""
SQLite Persistent Storage for Multi-Account 2-Way Auto-Trading Bot Vault.
- WAL mode, thread-safe access, zero plaintext secrets stored in DB
- Supports multiple independent trading accounts per user
- Stores open/closed Paper & Testnet positions, order fills, signals, sessions, and immutable audit logs
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from bot_security import (
    decrypt_secret,
    encrypt_secret,
    mask_secret,
    resolve_bot_data_dir,
)
from bot_cloud_vault import (
    get_last_push_status,
    invalidate_local_vault_cache,
    pull_vault_if_needed,
    push_vault_snapshot,
)

_DB_LOCK = threading.RLock()
_CUSTOM_DB_PATH: Optional[Path] = None
_TLS = threading.local()


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def set_db_path_override(path: Optional[str]) -> None:
    """Used by automated tests to isolate test DB from user DB."""
    global _CUSTOM_DB_PATH
    _CUSTOM_DB_PATH = Path(path) if path else None


def get_db_path() -> Path:
    if _CUSTOM_DB_PATH is not None:
        _CUSTOM_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        return _CUSTOM_DB_PATH
    return resolve_bot_data_dir() / "bot_vault.db"


def _utc_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _today_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


@contextmanager
def db_conn():
    with _DB_LOCK:
        db_path = get_db_path()
        depth = int(getattr(_TLS, "depth", 0))
        if depth == 0 and _CUSTOM_DB_PATH is None:
            pull_vault_if_needed(db_path)
        _TLS.depth = depth + 1
        conn = None
        changed = False
        try:
            conn = sqlite3.connect(str(db_path), timeout=15.0, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA foreign_keys=ON;")
            before_changes = conn.total_changes
            yield conn
            conn.commit()
            changed = (conn.total_changes - before_changes) > 0
            if changed:
                _TLS.dirty = True
        except Exception:
            if conn is not None:
                try:
                    conn.rollback()
                except Exception:
                    pass
            raise
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
            _TLS.depth = max(0, int(getattr(_TLS, "depth", 1)) - 1)
            if _TLS.depth == 0 and getattr(_TLS, "dirty", False):
                _TLS.dirty = False
                if _CUSTOM_DB_PATH is None:
                    pushed_ok = push_vault_snapshot(db_path)
                    if not pushed_ok:
                        p_st = get_last_push_status()
                        if p_st not in ("skipped", "disabled", "ok"):
                            import logging
                            logging.getLogger(__name__).warning(
                                "Cloud Vault push did not complete (status=%s); wrap critical writes in run_vault_atomic().",
                                p_st,
                            )


class VaultOccConflictError(RuntimeError):
    """Raised by vault_batch(raise_on_occ=True) when a concurrent Lambda updated Cloud Vault first."""


@contextmanager
def vault_batch(force_pull: bool = False, raise_on_occ: bool = False):
    """
    Batches multiple SQLite db_conn() operations into ONE single Cloud Vault pull at entry
    and ONE atomic Cloud Vault push at exit under re-entrant _DB_LOCK.
    On exception, invalidates local revision cache so partial local commits are NEVER reused/pushed!
    """
    with _DB_LOCK:
        db_path = get_db_path()
        depth = int(getattr(_TLS, "depth", 0))
        if depth == 0 and _CUSTOM_DB_PATH is None:
            pull_vault_if_needed(db_path, force=force_pull)
        _TLS.depth = depth + 1
        raised_inner = False
        try:
            yield
        except Exception:
            raised_inner = True
            if depth == 0 and _CUSTOM_DB_PATH is None:
                invalidate_local_vault_cache()
            raise
        finally:
            _TLS.depth = max(0, int(getattr(_TLS, "depth", 1)) - 1)
            if _TLS.depth == 0 and getattr(_TLS, "dirty", False):
                _TLS.dirty = False
                if (not raised_inner) and _CUSTOM_DB_PATH is None:
                    pushed = push_vault_snapshot(db_path)
                    if (not pushed) and raise_on_occ and get_last_push_status() == "occ_conflict":
                        invalidate_local_vault_cache()
                        raise VaultOccConflictError("Concurrent Cloud Vault revision conflict")


def run_vault_atomic(fn, max_retries: int = 3):
    """
    Executes an idempotent multi-step DB workflow inside vault_batch(); if a concurrent
    MT5 EA / Cron bumps the Cloud Vault revision before push completes, forces a fresh
    pull and replays cleanly (up to max_retries) so balance/position updates are NEVER lost!
    """
    attempts = max(1, int(max_retries))
    last_err: Optional[Exception] = None
    for attempt in range(attempts):
        try:
            with vault_batch(force_pull=(attempt > 0), raise_on_occ=True):
                return fn()
        except VaultOccConflictError as exc:
            last_err = exc
            if attempt < attempts - 1:
                time.sleep(0.15 * (attempt + 1))
                continue
    if last_err is not None:
        raise last_err
    return fn()


def init_bot_db() -> None:
    with db_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS bot_users (
                id TEXT PRIMARY KEY,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                totp_secret_enc TEXT DEFAULT '',
                totp_enabled INTEGER DEFAULT 0,
                pin_hash TEXT DEFAULT '',
                telegram_bot_token_enc TEXT DEFAULT '',
                telegram_bot_token_mask TEXT DEFAULT '',
                telegram_chat_id TEXT DEFAULT '',
                telegram_notify_security INTEGER DEFAULT 1,
                telegram_notify_signals INTEGER DEFAULT 1,
                telegram_notify_trades INTEGER DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS bot_sessions (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                ip_address TEXT DEFAULT '',
                user_agent TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL,
                expires_at INTEGER NOT NULL,
                revoked INTEGER DEFAULT 0,
                FOREIGN KEY (user_id) REFERENCES bot_users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS bot_accounts (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                name TEXT NOT NULL,
                exchange TEXT NOT NULL DEFAULT 'PAPER_ENGINE',
                mode TEXT NOT NULL DEFAULT 'PAPER',
                strategy TEXT NOT NULL DEFAULT 'bot_crypto_4h1d_2way',
                market TEXT NOT NULL DEFAULT 'CRYPTO',
                timeframe TEXT NOT NULL DEFAULT '4h',
                htf_timeframe TEXT NOT NULL DEFAULT '1D',
                direction TEXT NOT NULL DEFAULT 'BOTH',
                capital_usd REAL NOT NULL DEFAULT 10000.0,
                equity_usd REAL NOT NULL DEFAULT 10000.0,
                peak_equity_usd REAL NOT NULL DEFAULT 10000.0,
                daily_start_equity_usd REAL NOT NULL DEFAULT 10000.0,
                daily_date TEXT NOT NULL DEFAULT '',
                leverage REAL NOT NULL DEFAULT 2.0,
                max_slots INTEGER NOT NULL DEFAULT 6,
                order_type TEXT NOT NULL DEFAULT 'LIMIT_MAKER',
                max_funding_rate_8h REAL NOT NULL DEFAULT 0.0005,
                daily_max_loss_pct REAL NOT NULL DEFAULT 5.0,
                max_dd_pct REAL NOT NULL DEFAULT 15.0,
                is_locked INTEGER NOT NULL DEFAULT 0,
                is_paused INTEGER NOT NULL DEFAULT 0,
                circuit_breaker_reason TEXT DEFAULT '',
                symbol_blacklist_json TEXT DEFAULT '[]',
                custom_symbols_json TEXT DEFAULT '[]',
                last_scan_at TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES bot_users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS bot_secrets (
                id TEXT PRIMARY KEY,
                account_id TEXT NOT NULL UNIQUE,
                api_key_enc TEXT DEFAULT '',
                api_secret_enc TEXT DEFAULT '',
                passphrase_enc TEXT DEFAULT '',
                api_key_mask TEXT DEFAULT '',
                key_label TEXT DEFAULT '',
                permissions_note TEXT DEFAULT 'Trade-Only (No Withdraw)',
                updated_at TEXT NOT NULL,
                FOREIGN KEY (account_id) REFERENCES bot_accounts(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS bot_positions (
                id TEXT PRIMARY KEY,
                account_id TEXT NOT NULL,
                symbol TEXT NOT NULL,
                side TEXT NOT NULL,
                strategy TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'OPEN',
                entry_price REAL NOT NULL,
                current_price REAL NOT NULL,
                qty REAL NOT NULL,
                notional_usd REAL NOT NULL,
                margin_usd REAL NOT NULL,
                leverage REAL NOT NULL DEFAULT 2.0,
                stop_loss_price REAL NOT NULL,
                hard_stop_price REAL NOT NULL,
                take_profit_price REAL DEFAULT 0.0,
                atr_at_entry REAL DEFAULT 0.0,
                funding_paid_usd REAL DEFAULT 0.0,
                fee_paid_usd REAL DEFAULT 0.0,
                unrealized_pnl_usd REAL DEFAULT 0.0,
                unrealized_pnl_pct REAL DEFAULT 0.0,
                opened_at TEXT NOT NULL,
                last_funding_at TEXT NOT NULL,
                closed_at TEXT DEFAULT '',
                exit_price REAL DEFAULT 0.0,
                exit_reason TEXT DEFAULT '',
                realized_pnl_usd REAL DEFAULT 0.0,
                realized_pnl_pct REAL DEFAULT 0.0,
                FOREIGN KEY (account_id) REFERENCES bot_accounts(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS bot_orders (
                id TEXT PRIMARY KEY,
                account_id TEXT NOT NULL,
                position_id TEXT DEFAULT '',
                symbol TEXT NOT NULL,
                side TEXT NOT NULL,
                action TEXT NOT NULL,
                order_type TEXT NOT NULL DEFAULT 'LIMIT_MAKER',
                mode TEXT NOT NULL DEFAULT 'PAPER',
                price REAL NOT NULL,
                qty REAL NOT NULL,
                notional_usd REAL NOT NULL,
                fee_usd REAL DEFAULT 0.0,
                reason TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                FOREIGN KEY (account_id) REFERENCES bot_accounts(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS bot_signals (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                account_id TEXT DEFAULT '',
                symbol TEXT NOT NULL,
                strategy TEXT NOT NULL,
                timeframe TEXT NOT NULL,
                htf_timeframe TEXT DEFAULT '1D',
                side TEXT NOT NULL,
                price REAL NOT NULL,
                stop_loss REAL NOT NULL,
                hard_stop REAL NOT NULL,
                take_profit REAL DEFAULT 0.0,
                atr REAL DEFAULT 0.0,
                funding_rate_8h REAL DEFAULT 0.0001,
                score_text TEXT DEFAULT '',
                status TEXT DEFAULT 'NEW',
                note TEXT DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS bot_audit_logs (
                id TEXT PRIMARY KEY,
                user_id TEXT DEFAULT '',
                account_id TEXT DEFAULT '',
                event_type TEXT NOT NULL,
                severity TEXT NOT NULL DEFAULT 'INFO',
                ip_address TEXT DEFAULT '',
                summary TEXT NOT NULL,
                detail_json TEXT DEFAULT '{}',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS bot_bar_locks (
                account_id TEXT NOT NULL,
                symbol TEXT NOT NULL,
                last_bar_ts INTEGER NOT NULL DEFAULT 0,
                cooldown_until_ts INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (account_id, symbol),
                FOREIGN KEY (account_id) REFERENCES bot_accounts(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS bot_password_resets (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                otp_hash TEXT NOT NULL,
                channel TEXT NOT NULL DEFAULT 'gmail',
                expires_at INTEGER NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0,
                used INTEGER NOT NULL DEFAULT 0,
                ip_address TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES bot_users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS bot_runtime_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS bot_mt5_commands (
                id TEXT PRIMARY KEY,
                account_id TEXT NOT NULL,
                position_id TEXT DEFAULT '',
                action TEXT NOT NULL,
                symbol TEXT NOT NULL,
                side TEXT DEFAULT '',
                lots REAL DEFAULT 0.0,
                stop_loss REAL DEFAULT 0.0,
                take_profit REAL DEFAULT 0.0,
                sl_dist REAL DEFAULT 0.0,
                tp_dist REAL DEFAULT 0.0,
                dispatched_at TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'PENDING',
                fill_price REAL DEFAULT 0.0,
                fill_lots REAL DEFAULT 0.0,
                error_msg TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (account_id) REFERENCES bot_accounts(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS bot_mt5_bars (
                symbol TEXT NOT NULL,
                timeframe TEXT NOT NULL,
                timestamp INTEGER NOT NULL,
                open REAL NOT NULL,
                high REAL NOT NULL,
                low REAL NOT NULL,
                close REAL NOT NULL,
                volume REAL DEFAULT 0.0,
                source_broker TEXT DEFAULT '',
                updated_at TEXT NOT NULL,
                PRIMARY KEY (symbol, timeframe, timestamp)
            );

            CREATE TABLE IF NOT EXISTS bot_mt5_quotes (
                symbol TEXT PRIMARY KEY,
                broker_symbol TEXT DEFAULT '',
                bid REAL NOT NULL,
                ask REAL NOT NULL,
                mid REAL NOT NULL,
                spread REAL DEFAULT 0.0,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS bot_equity_snapshots (
                account_id TEXT NOT NULL,
                snap_date TEXT NOT NULL,
                equity_usd REAL NOT NULL,
                peak_equity_usd REAL NOT NULL,
                dd_pct REAL NOT NULL DEFAULT 0.0,
                open_positions_count INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (account_id, snap_date),
                FOREIGN KEY (account_id) REFERENCES bot_accounts(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS bot_saved_keys (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                exchange TEXT NOT NULL DEFAULT 'BINANCE_FUTURES',
                env TEXT NOT NULL DEFAULT 'LIVE',
                key_label TEXT DEFAULT '',
                permissions_note TEXT DEFAULT 'Trade-Only (No Withdraw)',
                api_key_enc TEXT NOT NULL,
                api_secret_enc TEXT NOT NULL,
                passphrase_enc TEXT DEFAULT '',
                api_key_mask TEXT NOT NULL,
                key_fingerprint TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES bot_users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS vn_holdings (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                symbol TEXT NOT NULL,
                entry_price REAL NOT NULL,
                qty REAL NOT NULL DEFAULT 100.0,
                buy_date TEXT NOT NULL,
                peak_price REAL NOT NULL DEFAULT 0.0,
                be_locked INTEGER NOT NULL DEFAULT 0,
                be_alerted INTEGER NOT NULL DEFAULT 0,
                sl_pct REAL NOT NULL DEFAULT 7.0,
                be_trigger_pct REAL NOT NULL DEFAULT 5.0,
                be_lock_pct REAL NOT NULL DEFAULT 0.5,
                trail_atr_mult REAL NOT NULL DEFAULT 2.0,
                status TEXT NOT NULL DEFAULT 'OPEN',
                exit_price REAL DEFAULT 0.0,
                exit_date TEXT DEFAULT '',
                exit_reason TEXT DEFAULT '',
                note TEXT DEFAULT '',
                last_alert_date TEXT DEFAULT '',
                last_alert_type TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES bot_users(id) ON DELETE CASCADE
            );

            CREATE UNIQUE INDEX IF NOT EXISTS idx_bot_saved_keys_user_fp
                ON bot_saved_keys(user_id, key_fingerprint);

            CREATE INDEX IF NOT EXISTS idx_bot_accounts_user ON bot_accounts(user_id);
            CREATE INDEX IF NOT EXISTS idx_bot_positions_acct_status ON bot_positions(account_id, status);
            CREATE INDEX IF NOT EXISTS idx_bot_orders_acct ON bot_orders(account_id, created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_bot_signals_user ON bot_signals(user_id, created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_bot_audit_user ON bot_audit_logs(user_id, created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_bot_mt5_cmd_acct ON bot_mt5_commands(account_id, status, created_at ASC);
            CREATE INDEX IF NOT EXISTS idx_bot_mt5_bars_sym_tf ON bot_mt5_bars(symbol, timeframe, timestamp DESC);
            CREATE INDEX IF NOT EXISTS idx_bot_eq_snap_date ON bot_equity_snapshots(snap_date DESC);
            CREATE INDEX IF NOT EXISTS idx_vn_holdings_user_status ON vn_holdings(user_id, status, created_at DESC);
            """
        )
        # Safe idempotent schema migrations for Risk-Sizing & Anti-Whipsaw Guard columns
        acct_cols = {r["name"] for r in conn.execute("PRAGMA table_info(bot_accounts)").fetchall()}
        migrations_acct = [
            ("risk_per_trade_pct", "REAL NOT NULL DEFAULT 4.0"),
            ("max_same_dir_slots", "INTEGER NOT NULL DEFAULT 3"),
            ("cooldown_bars", "INTEGER NOT NULL DEFAULT 2"),
            ("spike_guard_atr", "REAL NOT NULL DEFAULT 0.0"),
            ("entry_style", "TEXT NOT NULL DEFAULT 'LIMIT_RETEST_CLOSE'"),
            ("use_partial_tp_runner", "INTEGER NOT NULL DEFAULT 1"),
            ("sync_exchange_balance", "INTEGER NOT NULL DEFAULT 1"),
            ("exchange_wallet_usd", "REAL DEFAULT 0.0"),
            ("exchange_available_usd", "REAL DEFAULT 0.0"),
            ("last_exchange_sync_at", "TEXT DEFAULT ''"),
            ("last_exchange_error", "TEXT DEFAULT ''"),
            ("mt5_token_hash", "TEXT DEFAULT ''"),
            ("mt5_token_mask", "TEXT DEFAULT ''"),
            ("mt5_connected_at", "TEXT DEFAULT ''"),
            ("mt5_broker_info", "TEXT DEFAULT ''"),
        ]
        for col_name, col_def in migrations_acct:
            if col_name not in acct_cols:
                conn.execute(f"ALTER TABLE bot_accounts ADD COLUMN {col_name} {col_def}")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_bot_accounts_mt5_tok ON bot_accounts(mt5_token_hash)")

        pos_cols = {r["name"] for r in conn.execute("PRAGMA table_info(bot_positions)").fetchall()}
        migrations_pos = [
            ("best_price", "REAL DEFAULT 0.0"),
            ("init_sl_dist", "REAL DEFAULT 0.0"),
            ("partial_tp_price", "REAL DEFAULT 0.0"),
            ("partial_tp_done", "INTEGER DEFAULT 0"),
            ("partial_tp2_price", "REAL DEFAULT 0.0"),
            ("partial_tp2_done", "INTEGER DEFAULT 0"),
            ("realized_partial_usd", "REAL DEFAULT 0.0"),
            ("tp1_order_id", "TEXT DEFAULT ''"),
            ("entry_kind", "TEXT DEFAULT 'TR'"),
            ("init_entry_price", "REAL DEFAULT 0.0"),
            ("init_qty", "REAL DEFAULT 0.0"),
            ("pyr_done", "INTEGER NOT NULL DEFAULT 0"),
        ]
        for col_name, col_def in migrations_pos:
            if col_name not in pos_cols:
                conn.execute(f"ALTER TABLE bot_positions ADD COLUMN {col_name} {col_def}")

        mt5_cmd_cols = {r["name"] for r in conn.execute("PRAGMA table_info(bot_mt5_commands)").fetchall()}
        for col_name, col_def in (
            ("sl_dist", "REAL DEFAULT 0.0"),
            ("tp_dist", "REAL DEFAULT 0.0"),
            ("dispatched_at", "TEXT DEFAULT ''"),
        ):
            if col_name not in mt5_cmd_cols:
                conn.execute(f"ALTER TABLE bot_mt5_commands ADD COLUMN {col_name} {col_def}")

        order_cols = {r["name"] for r in conn.execute("PRAGMA table_info(bot_orders)").fetchall()}
        for col_name, col_def in (
            ("expected_price", "REAL DEFAULT 0.0"),
            ("slippage_bps", "REAL DEFAULT 0.0"),
        ):
            if col_name not in order_cols:
                conn.execute(f"ALTER TABLE bot_orders ADD COLUMN {col_name} {col_def}")

        vn_cols = {r["name"] for r in conn.execute("PRAGMA table_info(vn_holdings)").fetchall()}
        if "be_alerted" not in vn_cols:
            conn.execute("ALTER TABLE vn_holdings ADD COLUMN be_alerted INTEGER NOT NULL DEFAULT 0")
            conn.execute("UPDATE vn_holdings SET be_alerted = be_locked")


# ---------------------------------------------------------------------------
# Audit Logging (Append-Only Trail)
# ---------------------------------------------------------------------------

_MAX_AUDIT_LOGS = 300
_MAX_CRON_AUDIT_LOGS = 60
_MAX_CASHFLOW_AUDIT_LOGS = 500
_CASHFLOW_AUDIT_EVENTS = (
    "EXCHANGE_DEPOSIT_DETECTED",
    "EXCHANGE_WITHDRAWAL_DETECTED",
    "MT5_DEPOSIT_DETECTED",
    "MT5_WITHDRAWAL_DETECTED",
    "BALANCE_DEPOSIT",
    "BALANCE_WITHDRAWAL",
    "BALANCE_SET_BALANCE",
)
_MAX_SIGNALS = 300


def append_audit_log(
    user_id: str,
    event_type: str,
    summary: str,
    severity: str = "INFO",
    account_id: str = "",
    ip_address: str = "",
    detail: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    init_bot_db()
    log_id = str(uuid.uuid4())
    now = _utc_iso()
    detail_str = json.dumps(detail or {}, ensure_ascii=False)
    with db_conn() as conn:
        conn.execute(
            """
            INSERT INTO bot_audit_logs (id, user_id, account_id, event_type, severity, ip_address, summary, detail_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (log_id, user_id or "", account_id or "", event_type, severity, ip_address or "", summary, detail_str, now),
        )
        # Keep routine cron logs capped separately so they never crowd out security/trade audit events
        if event_type == "BOT_AUTO_CRON_TICK":
            conn.execute(
                """
                DELETE FROM bot_audit_logs
                WHERE event_type = 'BOT_AUTO_CRON_TICK'
                  AND id NOT IN (
                      SELECT id FROM bot_audit_logs
                      WHERE event_type = 'BOT_AUTO_CRON_TICK'
                      ORDER BY created_at DESC, rowid DESC LIMIT ?
                  )
                """,
                (_MAX_CRON_AUDIT_LOGS,),
            )
        # Global retention cap keeps SQLite + Supabase Free Tier tiny permanently (~100 KB),
        # while exempting cashflow events so TWR Deposit/Withdrawal analytics survive >12 days!
        cf_ph = ",".join("?" for _ in _CASHFLOW_AUDIT_EVENTS)
        conn.execute(
            f"""
            DELETE FROM bot_audit_logs
            WHERE event_type NOT IN ({cf_ph})
              AND id NOT IN (
                SELECT id FROM bot_audit_logs
                WHERE event_type NOT IN ({cf_ph})
                ORDER BY created_at DESC, rowid DESC LIMIT ?
            )
            """,
            (*_CASHFLOW_AUDIT_EVENTS, *_CASHFLOW_AUDIT_EVENTS, _MAX_AUDIT_LOGS),
        )
        if event_type in _CASHFLOW_AUDIT_EVENTS:
            conn.execute(
                f"""
                DELETE FROM bot_audit_logs
                WHERE event_type IN ({cf_ph})
                  AND id NOT IN (
                    SELECT id FROM bot_audit_logs
                    WHERE event_type IN ({cf_ph})
                    ORDER BY created_at DESC, rowid DESC LIMIT ?
                )
                """,
                (*_CASHFLOW_AUDIT_EVENTS, *_CASHFLOW_AUDIT_EVENTS, _MAX_CASHFLOW_AUDIT_LOGS),
            )
    return {
        "id": log_id,
        "user_id": user_id,
        "account_id": account_id,
        "event_type": event_type,
        "severity": severity,
        "ip_address": ip_address,
        "summary": summary,
        "detail": detail or {},
        "created_at": now,
    }


def list_audit_logs(user_id: str, limit: int = 80) -> List[Dict[str, Any]]:
    init_bot_db()
    with db_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM bot_audit_logs WHERE user_id = ? OR user_id = '' ORDER BY created_at DESC LIMIT ?",
            (user_id, max(1, min(int(limit), 300))),
        ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        try:
            d["detail"] = json.loads(d.pop("detail_json", "{}") or "{}")
        except Exception:
            d["detail"] = {}
        out.append(d)
    return out


# ---------------------------------------------------------------------------
# User & Session Helpers
# ---------------------------------------------------------------------------

def count_users() -> int:
    init_bot_db()
    with db_conn() as conn:
        row = conn.execute("SELECT COUNT(*) AS cnt FROM bot_users").fetchone()
        return int(row["cnt"]) if row else 0


def get_user_by_email(email: str) -> Optional[Dict[str, Any]]:
    init_bot_db()
    with db_conn() as conn:
        row = conn.execute("SELECT * FROM bot_users WHERE lower(email) = lower(?)", (email.strip(),)).fetchone()
        return dict(row) if row else None


def get_user_by_id(user_id: str) -> Optional[Dict[str, Any]]:
    init_bot_db()
    with db_conn() as conn:
        row = conn.execute("SELECT * FROM bot_users WHERE id = ?", (user_id,)).fetchone()
        return dict(row) if row else None


def create_user(email: str, password_hash: str, totp_secret: str) -> Dict[str, Any]:
    init_bot_db()
    user_id = str(uuid.uuid4())
    now = _utc_iso()
    totp_enc = encrypt_secret(totp_secret, aad=f"user:{user_id}:totp")
    with db_conn() as conn:
        conn.execute(
            """
            INSERT INTO bot_users (
                id, email, password_hash, totp_secret_enc, totp_enabled, pin_hash,
                telegram_bot_token_enc, telegram_bot_token_mask, telegram_chat_id,
                telegram_notify_security, telegram_notify_signals, telegram_notify_trades,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, 0, '', '', '', '', 1, 1, 1, ?, ?)
            """,
            (user_id, email.strip().lower(), password_hash, totp_enc, now, now),
        )
    # Seed 2 verified champion Paper accounts so user can test immediately without API keys
    seed_default_accounts_for_user(user_id)
    return get_user_by_id(user_id)


def get_user_totp_secret(user: Dict[str, Any]) -> str:
    enc = user.get("totp_secret_enc") or ""
    if not enc:
        return ""
    return decrypt_secret(enc, aad=f"user:{user['id']}:totp")


def update_user_totp(user_id: str, totp_secret: Optional[str] = None, enabled: Optional[bool] = None) -> None:
    init_bot_db()
    now = _utc_iso()
    with db_conn() as conn:
        if totp_secret is not None:
            enc = encrypt_secret(totp_secret, aad=f"user:{user_id}:totp")
            conn.execute("UPDATE bot_users SET totp_secret_enc = ?, updated_at = ? WHERE id = ?", (enc, now, user_id))
        if enabled is not None:
            conn.execute("UPDATE bot_users SET totp_enabled = ?, updated_at = ? WHERE id = ?", (1 if enabled else 0, now, user_id))


def update_user_pin(user_id: str, pin_hash: str) -> None:
    init_bot_db()
    with db_conn() as conn:
        conn.execute("UPDATE bot_users SET pin_hash = ?, updated_at = ? WHERE id = ?", (pin_hash, _utc_iso(), user_id))


def update_user_password(user_id: str, password_hash: str) -> None:
    init_bot_db()
    with db_conn() as conn:
        conn.execute("UPDATE bot_users SET password_hash = ?, updated_at = ? WHERE id = ?", (password_hash, _utc_iso(), user_id))


def create_password_reset_otp(
    user_id: str,
    otp_hash: str,
    channel: str = "gmail",
    ttl_seconds: int = 600,
    ip_address: str = "",
) -> Dict[str, Any]:
    init_bot_db()
    rid = str(uuid.uuid4())
    now = _utc_iso()
    exp = int(time.time()) + int(ttl_seconds)
    with db_conn() as conn:
        # Invalidate any prior unused reset codes for this user
        conn.execute("UPDATE bot_password_resets SET used = 1 WHERE user_id = ? AND used = 0", (user_id,))
        conn.execute(
            """
            INSERT INTO bot_password_resets (id, user_id, otp_hash, channel, expires_at, attempts, used, ip_address, created_at)
            VALUES (?, ?, ?, ?, ?, 0, 0, ?, ?)
            """,
            (rid, user_id, otp_hash, channel, exp, ip_address or "", now),
        )
        # Auto-prune stale OTP records older than 24h
        conn.execute(
            "DELETE FROM bot_password_resets WHERE expires_at < ?",
            (int(time.time()) - 86400,),
        )
    return {"id": rid, "expires_at": exp, "channel": channel}


def get_active_password_reset(user_id: str) -> Optional[Dict[str, Any]]:
    init_bot_db()
    with db_conn() as conn:
        row = conn.execute(
            """
            SELECT * FROM bot_password_resets
            WHERE user_id = ? AND used = 0
            ORDER BY created_at DESC LIMIT 1
            """,
            (user_id,),
        ).fetchone()
        return dict(row) if row else None


def record_password_reset_attempt(reset_id: str, mark_used: bool = False) -> int:
    init_bot_db()
    with db_conn() as conn:
        if mark_used:
            conn.execute("UPDATE bot_password_resets SET used = 1 WHERE id = ?", (reset_id,))
            return 0
        conn.execute("UPDATE bot_password_resets SET attempts = attempts + 1 WHERE id = ?", (reset_id,))
        row = conn.execute("SELECT attempts FROM bot_password_resets WHERE id = ?", (reset_id,)).fetchone()
        attempts = int(row["attempts"]) if row else 5
        if attempts >= 5:
            conn.execute("UPDATE bot_password_resets SET used = 1 WHERE id = ?", (reset_id,))
        return attempts


def update_user_telegram(
    user_id: str,
    bot_token: Optional[str],
    chat_id: Optional[str],
    notify_security: Optional[bool] = None,
    notify_signals: Optional[bool] = None,
    notify_trades: Optional[bool] = None,
) -> Dict[str, Any]:
    init_bot_db()
    now = _utc_iso()
    with db_conn() as conn:
        if bot_token is not None and bot_token.strip():
            tok = bot_token.strip()
            enc = encrypt_secret(tok, aad=f"user:{user_id}:tg_token")
            mask = mask_secret(tok)
            conn.execute(
                "UPDATE bot_users SET telegram_bot_token_enc = ?, telegram_bot_token_mask = ?, updated_at = ? WHERE id = ?",
                (enc, mask, now, user_id),
            )
        if chat_id is not None:
            conn.execute("UPDATE bot_users SET telegram_chat_id = ?, updated_at = ? WHERE id = ?", (chat_id.strip(), now, user_id))
        if notify_security is not None:
            conn.execute("UPDATE bot_users SET telegram_notify_security = ?, updated_at = ? WHERE id = ?", (1 if notify_security else 0, now, user_id))
        if notify_signals is not None:
            conn.execute("UPDATE bot_users SET telegram_notify_signals = ?, updated_at = ? WHERE id = ?", (1 if notify_signals else 0, now, user_id))
        if notify_trades is not None:
            conn.execute("UPDATE bot_users SET telegram_notify_trades = ?, updated_at = ? WHERE id = ?", (1 if notify_trades else 0, now, user_id))
    return get_user_by_id(user_id)


def get_user_telegram_credentials(user_id: str) -> Dict[str, Any]:
    """Internal server-only helper. NEVER expose bot_token in API responses."""
    user = get_user_by_id(user_id)
    if not user:
        return {"bot_token": "", "chat_id": "", "notify_security": False, "notify_signals": False, "notify_trades": False}
    enc = user.get("telegram_bot_token_enc") or ""
    token = ""
    if enc:
        try:
            token = decrypt_secret(enc, aad=f"user:{user_id}:tg_token")
        except Exception:
            token = ""
    return {
        "bot_token": token,
        "chat_id": user.get("telegram_chat_id") or "",
        "notify_security": bool(user.get("telegram_notify_security", 1)),
        "notify_signals": bool(user.get("telegram_notify_signals", 1)),
        "notify_trades": bool(user.get("telegram_notify_trades", 1)),
    }


def create_session(user_id: str, ip_address: str, user_agent: str, expires_at: int) -> str:
    init_bot_db()
    sid = str(uuid.uuid4())
    now = _utc_iso()
    with db_conn() as conn:
        conn.execute(
            """
            INSERT INTO bot_sessions (id, user_id, ip_address, user_agent, created_at, last_seen_at, expires_at, revoked)
            VALUES (?, ?, ?, ?, ?, ?, ?, 0)
            """,
            (sid, user_id, ip_address or "", (user_agent or "")[:180], now, now, int(expires_at)),
        )
        # Auto-prune expired/revoked sessions older than 7 days
        conn.execute(
            "DELETE FROM bot_sessions WHERE expires_at < ?",
            (int(time.time()) - 7 * 86400,),
        )
    return sid


def validate_session(session_id: str, user_id: str) -> Optional[Dict[str, Any]]:
    init_bot_db()
    now_ts = int(time.time())
    with db_conn() as conn:
        row = conn.execute(
            "SELECT * FROM bot_sessions WHERE id = ? AND user_id = ? AND revoked = 0 AND expires_at >= ?",
            (session_id, user_id, now_ts),
        ).fetchone()
        if not row:
            return None
        rec = dict(row)
        # Only touch last_seen_at if >5 minutes stale — avoids unnecessary Cloud Vault pushes on every read!
        should_touch = True
        try:
            prev_dt = datetime.strptime(str(rec.get("last_seen_at") or ""), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            if (now_ts - int(prev_dt.timestamp())) < 300:
                should_touch = False
        except Exception:
            should_touch = True
        if should_touch:
            conn.execute("UPDATE bot_sessions SET last_seen_at = ? WHERE id = ?", (_utc_iso(), session_id))
        return rec


def list_sessions(user_id: str) -> List[Dict[str, Any]]:
    init_bot_db()
    now_ts = int(time.time())
    with db_conn() as conn:
        rows = conn.execute(
            "SELECT id, ip_address, user_agent, created_at, last_seen_at, expires_at, revoked FROM bot_sessions WHERE user_id = ? AND revoked = 0 AND expires_at >= ? ORDER BY last_seen_at DESC",
            (user_id, now_ts),
        ).fetchall()
        return [dict(r) for r in rows]


def revoke_session(session_id: str, user_id: str) -> None:
    init_bot_db()
    with db_conn() as conn:
        conn.execute("UPDATE bot_sessions SET revoked = 1 WHERE id = ? AND user_id = ?", (session_id, user_id))


def revoke_all_sessions(user_id: str) -> int:
    init_bot_db()
    with db_conn() as conn:
        cur = conn.execute("UPDATE bot_sessions SET revoked = 1 WHERE user_id = ? AND revoked = 0", (user_id,))
        return int(cur.rowcount or 0)


def revoke_other_sessions(user_id: str, keep_session_id: str) -> int:
    init_bot_db()
    with db_conn() as conn:
        cur = conn.execute(
            "UPDATE bot_sessions SET revoked = 1 WHERE user_id = ? AND id != ? AND revoked = 0",
            (user_id, keep_session_id),
        )
        return int(cur.rowcount or 0)


# ---------------------------------------------------------------------------
# Multi-Account Management & Write-Only Encrypted Vault
# ---------------------------------------------------------------------------

def seed_default_accounts_for_user(user_id: str) -> None:
    today = _today_utc()
    defaults = [
        {
            "name": "🏆 TOP 1 · Vàng & Bạc V3.5 (x8 · R3%)",
            "exchange": "EXNESS_CFD",
            "mode": "PAPER",
            "strategy": "bot_gold_4h1d_keltner",
            "market": "GOLD",
            "timeframe": "4h",
            "htf_timeframe": "1D",
            "direction": "BOTH",
            "capital_usd": 7500.0,
            "leverage": 8.0,
            "risk_per_trade_pct": 3.0,
            "max_slots": 2,
            "max_same_dir_slots": 2,
            "cooldown_bars": 2,
            "spike_guard_atr": 0.0,
            "entry_style": "LIMIT_RETEST_CLOSE",
            "use_partial_tp_runner": True,
            "order_type": "LIMIT_MAKER",
            "max_funding_rate_8h": 0.0005,
            "daily_max_loss_pct": 6.0,
            "max_dd_pct": 26.0,
        },
        {
            "name": "🥈 TOP 2 · Crypto Top-50 V3.5 (x2/x1.5 · R3%)",
            "exchange": "BINANCE_FUTURES",
            "mode": "PAPER",
            "strategy": "bot_crypto_1d_supertrend",
            "market": "CRYPTO",
            "timeframe": "1D",
            "htf_timeframe": "1W",
            "direction": "BOTH",
            "capital_usd": 2500.0,
            "leverage": 2.0,
            "risk_per_trade_pct": 3.0,
            "max_slots": 5,
            "max_same_dir_slots": 5,
            "cooldown_bars": 2,
            "spike_guard_atr": 0.0,
            "entry_style": "LIMIT_RETEST_CLOSE",
            "use_partial_tp_runner": True,
            "order_type": "LIMIT_MAKER",
            "max_funding_rate_8h": 0.0003,
            "daily_max_loss_pct": 7.0,
            "max_dd_pct": 38.0,
        },
    ]
    for cfg in defaults:
        create_account(user_id, cfg, daily_date=today)


_EXCLUDED_MT5_EXIT_REASONS = ("MT5_OPEN_REJECTED", "MT5_OPEN_EXPIRED_TTL", "MT5_OPEN_UNACKED_EXPIRED")


def _format_account_row(
    row: sqlite3.Row,
    secret_row: Optional[sqlite3.Row] = None,
    open_positions_count: int = 0,
    unrealized_pnl: float = 0.0,
    realized_pnl: float = 0.0,
    closed_trades_count: int = 0,
) -> Dict[str, Any]:
    d = dict(row)
    try:
        d["symbol_blacklist"] = json.loads(d.pop("symbol_blacklist_json", "[]") or "[]")
    except Exception:
        d["symbol_blacklist"] = []
    try:
        d["custom_symbols"] = json.loads(d.pop("custom_symbols_json", "[]") or "[]")
    except Exception:
        d["custom_symbols"] = []
    d["is_locked"] = bool(d.get("is_locked"))
    d["is_paused"] = bool(d.get("is_paused"))
    d["use_partial_tp_runner"] = bool(d.get("use_partial_tp_runner", 1))
    d["sync_exchange_balance"] = bool(d.get("sync_exchange_balance", 1))
    d["exchange_wallet_usd"] = round(float(d.get("exchange_wallet_usd") or 0.0), 2)
    d["exchange_available_usd"] = round(float(d.get("exchange_available_usd") or 0.0), 2)
    d["last_exchange_sync_at"] = str(d.get("last_exchange_sync_at") or "")
    d["last_exchange_error"] = str(d.get("last_exchange_error") or "")
    mt5_hash = str(d.pop("mt5_token_hash", "") or "")
    mt5_conn = str(d.get("mt5_connected_at") or "")
    mt5_online = False
    if mt5_conn:
        try:
            dt_conn = datetime.fromisoformat(mt5_conn.replace("Z", "+00:00"))
            mt5_online = (datetime.now(timezone.utc) - dt_conn).total_seconds() <= 420.0
        except Exception:
            mt5_online = False
    d["mt5_bridge"] = {
        "configured": bool(mt5_hash),
        "token_mask": str(d.get("mt5_token_mask") or ""),
        "connected_at": mt5_conn,
        "online": mt5_online,
        "broker_info": str(d.get("mt5_broker_info") or ""),
    }
    d["open_positions_count"] = int(open_positions_count)
    d["closed_trades_count"] = int(closed_trades_count)
    d["unrealized_pnl_usd"] = round(float(unrealized_pnl), 2)
    d["realized_pnl_usd"] = round(float(realized_pnl), 2)
    cap = float(d.get("capital_usd") if d.get("capital_usd") is not None else 0.0)
    raw_eq = d.get("equity_usd") if d.get("equity_usd") is not None else cap
    eq = float(raw_eq) + float(unrealized_pnl)
    d["live_equity_usd"] = round(eq, 2)
    # Pure real Bot trading PnL (closed realized + open partial realized + live unrealized),
    # completely immune to deposits, withdrawals, inter-account transfers, or capital_usd form edits!
    trade_pnl = round(float(realized_pnl) + float(unrealized_pnl), 2)
    net_contributed_cap = round(max(float(raw_eq) - float(realized_pnl), 0.0), 2)
    pnl_basis = net_contributed_cap if net_contributed_cap > 0 else cap
    if bool(d.get("sync_exchange_balance", True)) and bool(d.get("last_exchange_sync_at")) and net_contributed_cap > 0:
        d["capital_usd"] = net_contributed_cap
    d["total_pnl_usd"] = trade_pnl
    d["total_pnl_pct"] = round((trade_pnl / pnl_basis) * 100.0, 2) if pnl_basis > 0 else 0.0
    raw_peak = d.get("peak_equity_usd") if d.get("peak_equity_usd") is not None else cap
    peak = max(float(raw_peak), eq, 0.0)
    d["current_dd_pct"] = round(max(0.0, ((peak - eq) / peak) * 100.0), 2) if peak >= 10.0 else 0.0
    # Write-Only Vault metadata (NEVER exposes raw API key or secret!)
    if secret_row:
        d["credentials"] = {
            "configured": bool(secret_row["api_key_enc"] and secret_row["api_secret_enc"]),
            "api_key_mask": secret_row["api_key_mask"] or "",
            "key_label": secret_row["key_label"] or "",
            "permissions_note": secret_row["permissions_note"] or "Trade-Only (No Withdraw)",
            "updated_at": secret_row["updated_at"] or "",
        }
    else:
        d["credentials"] = {
            "configured": False,
            "api_key_mask": "",
            "key_label": "",
            "permissions_note": "Chưa gắn API Key (Chạy Paper / Alert-Only an toàn)",
            "updated_at": "",
        }
    return d


def create_account(user_id: str, data: Dict[str, Any], daily_date: Optional[str] = None) -> Dict[str, Any]:
    init_bot_db()
    acct_id = str(uuid.uuid4())
    now = _utc_iso()
    cap = max(10.0, float(data.get("capital_usd", 10000.0)))
    strategy = str(data.get("strategy") or "bot_gold_4h1d_keltner")
    market = str(data.get("market") or ("GOLD" if "gold" in strategy else ("VN_STOCK" if "vn_" in strategy else "CRYPTO")))
    timeframe = str(data.get("timeframe") or ("1D" if ("1d" in strategy and "4h" not in strategy) else "4h"))
    htf = str(data.get("htf_timeframe") if data.get("htf_timeframe") is not None else ("1D" if timeframe != "1D" else ""))
    bl = json.dumps(data.get("symbol_blacklist") or [], ensure_ascii=False)
    cs = json.dumps(data.get("custom_symbols") or [], ensure_ascii=False)

    with db_conn() as conn:
        conn.execute(
            """
            INSERT INTO bot_accounts (
                id, user_id, name, exchange, mode, strategy, market, timeframe, htf_timeframe, direction,
                capital_usd, equity_usd, peak_equity_usd, daily_start_equity_usd, daily_date,
                leverage, max_slots, order_type, max_funding_rate_8h, daily_max_loss_pct, max_dd_pct,
                risk_per_trade_pct, max_same_dir_slots, cooldown_bars, spike_guard_atr, entry_style, use_partial_tp_runner,
                sync_exchange_balance,
                is_locked, is_paused, circuit_breaker_reason, symbol_blacklist_json, custom_symbols_json,
                last_scan_at, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, '', ?, ?, '', ?, ?)
            """,
            (
                acct_id,
                user_id,
                str(data.get("name") or "Tài khoản Bot mới").strip()[:80],
                str(data.get("exchange") or "FOREX_CFD"),
                str(data.get("mode") or "PAPER").upper(),
                strategy,
                market,
                timeframe,
                htf,
                str(data.get("direction") or "BOTH").upper(),
                cap,
                cap,
                cap,
                cap,
                daily_date or _today_utc(),
                float(data.get("leverage", 5.0)),
                int(data.get("max_slots", 2)),
                str(data.get("order_type") or "LIMIT_MAKER").upper(),
                float(data.get("max_funding_rate_8h", 0.0005)),
                float(data.get("daily_max_loss_pct", 5.0)),
                float(data.get("max_dd_pct", 20.0)),
                float(data.get("risk_per_trade_pct", 3.0)),
                int(data.get("max_same_dir_slots", 2)),
                int(data.get("cooldown_bars", 2)),
                float(data.get("spike_guard_atr", 0.0)),
                str(data.get("entry_style") or "LIMIT_RETEST_CLOSE").upper(),
                1 if data.get("use_partial_tp_runner", True) else 0,
                1 if data.get("sync_exchange_balance", True) else 0,
                bl,
                cs,
                now,
                now,
            ),
        )
    return get_account(acct_id, user_id)


def list_accounts(user_id: Optional[str] = None) -> List[Dict[str, Any]]:
    init_bot_db()
    ex_ph = ",".join("?" for _ in _EXCLUDED_MT5_EXIT_REASONS)
    with db_conn() as conn:
        if user_id:
            rows = conn.execute("SELECT * FROM bot_accounts WHERE user_id = ? ORDER BY created_at ASC", (user_id,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM bot_accounts ORDER BY created_at ASC").fetchall()
        out = []
        for r in rows:
            aid = r["id"]
            sec = conn.execute("SELECT * FROM bot_secrets WHERE account_id = ?", (aid,)).fetchone()
            pos_agg = conn.execute(
                "SELECT COUNT(*) AS cnt, COALESCE(SUM(unrealized_pnl_usd), 0.0) AS upnl, COALESCE(SUM(realized_partial_usd), 0.0) AS part_rpnl FROM bot_positions WHERE account_id = ? AND status = 'OPEN'",
                (aid,),
            ).fetchone()
            cls_agg = conn.execute(
                f"SELECT COUNT(*) AS cnt, COALESCE(SUM(realized_pnl_usd), 0.0) AS rpnl FROM bot_positions WHERE account_id = ? AND status = 'CLOSED' AND COALESCE(exit_reason, '') NOT IN ({ex_ph})",
                (aid, *_EXCLUDED_MT5_EXIT_REASONS),
            ).fetchone()
            tot_realized = float(cls_agg["rpnl"]) + float(pos_agg["part_rpnl"])
            out.append(_format_account_row(r, sec, int(pos_agg["cnt"]), float(pos_agg["upnl"]), tot_realized, int(cls_agg["cnt"])))
        return out


def get_account(account_id: str, user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    init_bot_db()
    ex_ph = ",".join("?" for _ in _EXCLUDED_MT5_EXIT_REASONS)
    with db_conn() as conn:
        if user_id:
            r = conn.execute("SELECT * FROM bot_accounts WHERE id = ? AND user_id = ?", (account_id, user_id)).fetchone()
        else:
            r = conn.execute("SELECT * FROM bot_accounts WHERE id = ?", (account_id,)).fetchone()
        if not r:
            return None
        sec = conn.execute("SELECT * FROM bot_secrets WHERE account_id = ?", (account_id,)).fetchone()
        pos_agg = conn.execute(
            "SELECT COUNT(*) AS cnt, COALESCE(SUM(unrealized_pnl_usd), 0.0) AS upnl, COALESCE(SUM(realized_partial_usd), 0.0) AS part_rpnl FROM bot_positions WHERE account_id = ? AND status = 'OPEN'",
            (account_id,),
        ).fetchone()
        cls_agg = conn.execute(
            f"SELECT COUNT(*) AS cnt, COALESCE(SUM(realized_pnl_usd), 0.0) AS rpnl FROM bot_positions WHERE account_id = ? AND status = 'CLOSED' AND COALESCE(exit_reason, '') NOT IN ({ex_ph})",
            (account_id, *_EXCLUDED_MT5_EXIT_REASONS),
        ).fetchone()
        tot_realized = float(cls_agg["rpnl"]) + float(pos_agg["part_rpnl"])
        return _format_account_row(r, sec, int(pos_agg["cnt"]), float(pos_agg["upnl"]), tot_realized, int(cls_agg["cnt"]))


def update_account(account_id: str, user_id: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    init_bot_db()
    allowed = {
        "name", "exchange", "mode", "strategy", "market", "timeframe", "htf_timeframe", "direction",
        "capital_usd", "leverage", "max_slots", "order_type", "max_funding_rate_8h",
        "daily_max_loss_pct", "max_dd_pct", "risk_per_trade_pct", "max_same_dir_slots",
        "cooldown_bars", "spike_guard_atr", "entry_style", "use_partial_tp_runner",
        "sync_exchange_balance", "is_locked", "is_paused", "circuit_breaker_reason",
    }
    sets = []
    vals = []
    for k, v in updates.items():
        if k == "symbol_blacklist" and isinstance(v, list):
            sets.append("symbol_blacklist_json = ?")
            vals.append(json.dumps([str(x).upper().strip() for x in v if str(x).strip()], ensure_ascii=False))
        elif k == "custom_symbols" and isinstance(v, list):
            sets.append("custom_symbols_json = ?")
            vals.append(json.dumps([str(x).upper().strip() for x in v if str(x).strip()], ensure_ascii=False))
        elif k in allowed and v is not None:
            if k in ("is_locked", "is_paused", "use_partial_tp_runner", "sync_exchange_balance"):
                vals.append(1 if v else 0)
            elif k in ("mode", "direction", "order_type", "entry_style"):
                vals.append(str(v).upper())
            else:
                vals.append(v)
            sets.append(f"{k} = ?")
    if not sets:
        return get_account(account_id, user_id)

    sets.append("updated_at = ?")
    vals.append(_utc_iso())
    vals.extend([account_id, user_id])
    with db_conn() as conn:
        conn.execute(f"UPDATE bot_accounts SET {', '.join(sets)} WHERE id = ? AND user_id = ?", vals)
    return get_account(account_id, user_id)


def delete_account(account_id: str, user_id: str) -> bool:
    init_bot_db()
    # Preserve any legacy per-account API Key in user-level bot_saved_keys BEFORE cascade-deleting!
    try:
        sync_account_secrets_to_saved_keys(user_id)
    except Exception:
        pass
    with db_conn() as conn:
        cur = conn.execute("DELETE FROM bot_accounts WHERE id = ? AND user_id = ?", (account_id, user_id))
        return (cur.rowcount or 0) > 0


def _saved_key_fingerprint(user_id: str, env: str, api_key: str) -> str:
    raw = f"{str(user_id).strip()}:{str(env or 'LIVE').upper().strip()}:{str(api_key).strip()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _infer_key_env(acct_row: Optional[Dict[str, Any]], permissions_note: str = "") -> str:
    note_u = str(permissions_note or "").upper()
    if "TESTNET" in note_u or "DEMO" in note_u:
        return "TESTNET"
    if "LIVE" in note_u:
        return "LIVE"
    if acct_row:
        if str(acct_row.get("mode") or "").upper() == "LIVE":
            return "LIVE"
        if "LIVE" in str(acct_row.get("name") or "").upper():
            return "LIVE"
    return "TESTNET"


def _upsert_saved_key_in_conn(
    conn: sqlite3.Connection,
    user_id: str,
    api_key: str,
    api_secret: str,
    passphrase: str = "",
    exchange: str = "BINANCE_FUTURES",
    env: str = "LIVE",
    key_label: str = "",
    permissions_note: str = "Trade-Only (No Withdraw)",
    now: Optional[str] = None,
) -> Dict[str, Any]:
    now_iso = now or _utc_iso()
    env_clean = "LIVE" if str(env or "").upper() == "LIVE" else "TESTNET"
    ex_clean = str(exchange or "BINANCE_FUTURES").upper().strip()
    key_clean = api_key.strip()
    sec_clean = api_secret.strip()
    pass_clean = passphrase.strip()
    key_mask = mask_secret(key_clean)
    fp = _saved_key_fingerprint(user_id, env_clean, key_clean)

    existing = conn.execute(
        "SELECT id, key_label, permissions_note, created_at FROM bot_saved_keys WHERE user_id = ? AND key_fingerprint = ?",
        (user_id, fp),
    ).fetchone()
    saved_id = str(existing["id"]) if existing else str(uuid.uuid4())
    final_label = (
        key_label.strip()
        or (str(existing["key_label"] or "").strip() if existing else "")
        or ("Binance LIVE" if env_clean == "LIVE" else "Binance Testnet")
    )
    final_note = (
        permissions_note.strip()
        or (str(existing["permissions_note"] or "").strip() if existing else "")
        or ("LIVE Futures Only (No Withdraw)" if env_clean == "LIVE" else "Testnet Futures (Demo)")
    )
    key_enc = encrypt_secret(key_clean, aad=f"saved_key:{saved_id}:api_key")
    sec_enc = encrypt_secret(sec_clean, aad=f"saved_key:{saved_id}:api_secret")
    pass_enc = encrypt_secret(pass_clean, aad=f"saved_key:{saved_id}:passphrase") if pass_clean else ""

    if existing:
        conn.execute(
            """
            UPDATE bot_saved_keys
            SET exchange = ?, env = ?, key_label = ?, permissions_note = ?,
                api_key_enc = ?, api_secret_enc = ?, passphrase_enc = ?,
                api_key_mask = ?, updated_at = ?
            WHERE id = ?
            """,
            (ex_clean, env_clean, final_label, final_note, key_enc, sec_enc, pass_enc, key_mask, now_iso, saved_id),
        )
        created_at = str(existing["created_at"])
    else:
        conn.execute(
            """
            INSERT INTO bot_saved_keys (
                id, user_id, exchange, env, key_label, permissions_note,
                api_key_enc, api_secret_enc, passphrase_enc, api_key_mask,
                key_fingerprint, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                saved_id, user_id, ex_clean, env_clean, final_label, final_note,
                key_enc, sec_enc, pass_enc, key_mask, fp, now_iso, now_iso,
            ),
        )
        created_at = now_iso
    return {
        "id": saved_id,
        "exchange": ex_clean,
        "env": env_clean,
        "key_label": final_label,
        "permissions_note": final_note,
        "api_key_mask": key_mask,
        "has_passphrase": bool(pass_enc),
        "created_at": created_at,
        "updated_at": now_iso,
    }


def save_account_credentials(
    account_id: str,
    api_key: str,
    api_secret: str,
    passphrase: str = "",
    key_label: str = "",
    permissions_note: str = "Trade-Only (No Withdraw)",
    archive_to_vault: bool = True,
) -> Dict[str, Any]:
    """
    Write-Only Encrypted API Key Vault.
    Encrypts api_key, api_secret, passphrase with AES-256-GCM bound to account_id AAD.
    Also archives an encrypted copy into user-level bot_saved_keys so keys can be reused
    across wallet recreations without regenerating on Binance.
    Returns ONLY safe masked metadata.
    """
    init_bot_db()
    now = _utc_iso()
    key_clean = api_key.strip()
    sec_clean = api_secret.strip()
    pass_clean = passphrase.strip()
    key_enc = encrypt_secret(key_clean, aad=f"acct:{account_id}:api_key")
    sec_enc = encrypt_secret(sec_clean, aad=f"acct:{account_id}:api_secret")
    pass_enc = encrypt_secret(pass_clean, aad=f"acct:{account_id}:passphrase") if pass_clean else ""
    key_mask = mask_secret(key_clean)

    saved_key_meta: Optional[Dict[str, Any]] = None
    with db_conn() as conn:
        existing = conn.execute("SELECT id FROM bot_secrets WHERE account_id = ?", (account_id,)).fetchone()
        if existing:
            conn.execute(
                """
                UPDATE bot_secrets
                SET api_key_enc = ?, api_secret_enc = ?, passphrase_enc = ?, api_key_mask = ?,
                    key_label = ?, permissions_note = ?, updated_at = ?
                WHERE account_id = ?
                """,
                (key_enc, sec_enc, pass_enc, key_mask, key_label.strip(), permissions_note.strip(), now, account_id),
            )
        else:
            conn.execute(
                """
                INSERT INTO bot_secrets (id, account_id, api_key_enc, api_secret_enc, passphrase_enc, api_key_mask, key_label, permissions_note, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (str(uuid.uuid4()), account_id, key_enc, sec_enc, pass_enc, key_mask, key_label.strip(), permissions_note.strip(), now),
            )
        if archive_to_vault:
            acct_row = conn.execute(
                "SELECT user_id, name, exchange, mode FROM bot_accounts WHERE id = ?",
                (account_id,),
            ).fetchone()
            if acct_row:
                acct_dict = dict(acct_row)
                env = _infer_key_env(acct_dict, permissions_note)
                saved_key_meta = _upsert_saved_key_in_conn(
                    conn,
                    user_id=str(acct_dict["user_id"]),
                    api_key=key_clean,
                    api_secret=sec_clean,
                    passphrase=pass_clean,
                    exchange=str(acct_dict.get("exchange") or "BINANCE_FUTURES"),
                    env=env,
                    key_label=key_label.strip(),
                    permissions_note=permissions_note.strip(),
                    now=now,
                )
    return {
        "configured": True,
        "api_key_mask": key_mask,
        "key_label": key_label.strip(),
        "permissions_note": permissions_note.strip(),
        "updated_at": now,
        "saved_key_id": saved_key_meta["id"] if saved_key_meta else None,
    }


def sync_account_secrets_to_saved_keys(user_id: str) -> int:
    """
    Auto-backfills any pre-existing per-account bot_secrets into user-level bot_saved_keys
    so users keep their already-configured Binance LIVE/Testnet keys for 1-click reuse.
    Performs ZERO SQL writes when everything is already archived!
    """
    init_bot_db()
    inserted = 0
    with db_conn() as conn:
        sec_rows = conn.execute(
            """
            SELECT s.account_id, s.api_key_enc, s.api_secret_enc, s.passphrase_enc,
                   s.key_label, s.permissions_note, a.name, a.exchange, a.mode
            FROM bot_secrets s
            JOIN bot_accounts a ON a.id = s.account_id
            WHERE a.user_id = ? AND s.api_key_enc != '' AND s.api_secret_enc != ''
            """,
            (user_id,),
        ).fetchall()
        if not sec_rows:
            return 0
        existing_fps = {
            str(r["key_fingerprint"])
            for r in conn.execute("SELECT key_fingerprint FROM bot_saved_keys WHERE user_id = ?", (user_id,)).fetchall()
        }
        now = _utc_iso()
        for r in sec_rows:
            rd = dict(r)
            aid = str(rd["account_id"])
            try:
                api_k = decrypt_secret(rd["api_key_enc"], aad=f"acct:{aid}:api_key").strip()
                if not api_k:
                    continue
                env = _infer_key_env(rd, str(rd.get("permissions_note") or ""))
                fp = _saved_key_fingerprint(user_id, env, api_k)
                if fp in existing_fps:
                    continue
                api_s = decrypt_secret(rd["api_secret_enc"], aad=f"acct:{aid}:api_secret").strip()
                if not api_s:
                    continue
                pass_p = (
                    decrypt_secret(rd["passphrase_enc"], aad=f"acct:{aid}:passphrase").strip()
                    if rd.get("passphrase_enc")
                    else ""
                )
                _upsert_saved_key_in_conn(
                    conn,
                    user_id=user_id,
                    api_key=api_k,
                    api_secret=api_s,
                    passphrase=pass_p,
                    exchange=str(rd.get("exchange") or "BINANCE_FUTURES"),
                    env=env,
                    key_label=str(rd.get("key_label") or ""),
                    permissions_note=str(rd.get("permissions_note") or "Trade-Only (No Withdraw)"),
                    now=now,
                )
                existing_fps.add(fp)
                inserted += 1
            except Exception:
                continue
    return inserted


def list_saved_keys(user_id: str) -> List[Dict[str, Any]]:
    """
    Lists user-level reusable encrypted API keys (STRICT WRITE-ONLY metadata only — never plaintext/ciphertext!).
    """
    init_bot_db()
    sync_account_secrets_to_saved_keys(user_id)
    with db_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, exchange, env, key_label, permissions_note, api_key_mask,
                   passphrase_enc, key_fingerprint, created_at, updated_at
            FROM bot_saved_keys
            WHERE user_id = ?
            ORDER BY CASE WHEN env = 'LIVE' THEN 0 ELSE 1 END ASC, updated_at DESC
            """,
            (user_id,),
        ).fetchall()
        # Map which live accounts currently use each key fingerprint (read-only)
        used_map: Dict[str, List[Dict[str, Any]]] = {}
        sec_rows = conn.execute(
            """
            SELECT s.account_id, s.api_key_enc, s.permissions_note, a.name, a.mode
            FROM bot_secrets s
            JOIN bot_accounts a ON a.id = s.account_id
            WHERE a.user_id = ? AND s.api_key_enc != ''
            """,
            (user_id,),
        ).fetchall()
        for sr in sec_rows:
            srd = dict(sr)
            aid = str(srd["account_id"])
            try:
                api_k = decrypt_secret(srd["api_key_enc"], aad=f"acct:{aid}:api_key").strip()
                if not api_k:
                    continue
                acct_mode_u = str(srd.get("mode") or "").upper()
                acct_live_hint = (
                    acct_mode_u == "LIVE"
                    or "LIVE" in str(srd.get("name") or "").upper()
                    or "LIVE" in str(srd.get("permissions_note") or "").upper()
                )
                acct_test_hint = (
                    acct_mode_u == "TESTNET"
                    or "TEST" in str(srd.get("name") or "").upper()
                    or "DEMO" in str(srd.get("name") or "").upper()
                )
                if acct_mode_u == "LIVE" or (acct_mode_u != "TESTNET" and acct_live_hint and not acct_test_hint):
                    cand_envs = ("LIVE",)
                elif acct_mode_u == "TESTNET" or (acct_test_hint and not acct_live_hint):
                    cand_envs = ("TESTNET",)
                else:
                    # PAPER / ALERT_ONLY without explicit LIVE/TEST hint: match against either saved key bucket
                    cand_envs = ("LIVE", "TESTNET")
                for env_c in cand_envs:
                    fp_cand = _saved_key_fingerprint(user_id, env_c, api_k)
                    used_map.setdefault(fp_cand, []).append(
                        {"id": aid, "name": srd["name"], "mode": srd["mode"]}
                    )
            except Exception:
                continue
        out = []
        for r in rows:
            rd = dict(r)
            out.append(
                {
                    "id": rd["id"],
                    "exchange": rd["exchange"],
                    "env": rd["env"],
                    "key_label": rd["key_label"] or ("Binance LIVE" if rd["env"] == "LIVE" else "Binance Testnet"),
                    "permissions_note": rd["permissions_note"] or "Trade-Only (No Withdraw)",
                    "api_key_mask": rd["api_key_mask"],
                    "has_passphrase": bool(rd["passphrase_enc"]),
                    "used_by_accounts": used_map.get(str(rd["key_fingerprint"]), []),
                    "created_at": rd["created_at"],
                    "updated_at": rd["updated_at"],
                }
            )
        return out


def get_saved_key_meta(user_id: str, saved_key_id: str) -> Optional[Dict[str, Any]]:
    init_bot_db()
    with db_conn() as conn:
        row = conn.execute(
            """
            SELECT id, exchange, env, key_label, permissions_note, api_key_mask, created_at, updated_at
            FROM bot_saved_keys
            WHERE id = ? AND user_id = ?
            """,
            (saved_key_id, user_id),
        ).fetchone()
        return dict(row) if row else None


def attach_saved_key_to_account(
    user_id: str,
    account_id: str,
    saved_key_id: str,
    key_label: Optional[str] = None,
    permissions_note: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    Server-side Zero-Trust Key Reuse:
    Decrypts saved_key inside Python memory and immediately re-encrypts under acct:{account_id} AAD.
    NEVER exposes plaintext key/secret over HTTP.
    """
    init_bot_db()
    with db_conn() as conn:
        acct = conn.execute(
            "SELECT id FROM bot_accounts WHERE id = ? AND user_id = ?",
            (account_id, user_id),
        ).fetchone()
        if not acct:
            return None
        row = conn.execute(
            "SELECT * FROM bot_saved_keys WHERE id = ? AND user_id = ?",
            (saved_key_id, user_id),
        ).fetchone()
        if not row:
            return None
        rd = dict(row)
        api_k = decrypt_secret(rd["api_key_enc"], aad=f"saved_key:{saved_key_id}:api_key").strip()
        api_s = decrypt_secret(rd["api_secret_enc"], aad=f"saved_key:{saved_key_id}:api_secret").strip()
        pass_p = (
            decrypt_secret(rd["passphrase_enc"], aad=f"saved_key:{saved_key_id}:passphrase").strip()
            if rd.get("passphrase_enc")
            else ""
        )
        final_label = (key_label or "").strip() or str(rd.get("key_label") or "")
        final_note = (permissions_note or "").strip() or str(rd.get("permissions_note") or "Trade-Only (No Withdraw)")
        now = _utc_iso()
        conn.execute("UPDATE bot_saved_keys SET updated_at = ? WHERE id = ?", (now, saved_key_id))

    meta = save_account_credentials(
        account_id=account_id,
        api_key=api_k,
        api_secret=api_s,
        passphrase=pass_p,
        key_label=final_label,
        permissions_note=final_note,
        archive_to_vault=False,
    )
    meta["saved_key_id"] = saved_key_id
    meta["env"] = rd["env"]
    return meta


def delete_saved_key(user_id: str, saved_key_id: str) -> Optional[Dict[str, Any]]:
    init_bot_db()
    with db_conn() as conn:
        row = conn.execute(
            "SELECT id, env, key_label, api_key_mask FROM bot_saved_keys WHERE id = ? AND user_id = ?",
            (saved_key_id, user_id),
        ).fetchone()
        if not row:
            return None
        meta = dict(row)
        conn.execute("DELETE FROM bot_saved_keys WHERE id = ? AND user_id = ?", (saved_key_id, user_id))
        return meta


def decrypt_account_credentials_internal(account_id: str) -> Optional[Dict[str, str]]:
    """
    INTERNAL EXECUTION-WORKER ONLY.
    NEVER expose this output to any HTTP route or log!
    """
    init_bot_db()
    with db_conn() as conn:
        row = conn.execute("SELECT * FROM bot_secrets WHERE account_id = ?", (account_id,)).fetchone()
        if not row or not row["api_key_enc"] or not row["api_secret_enc"]:
            return None
        return {
            "api_key": decrypt_secret(row["api_key_enc"], aad=f"acct:{account_id}:api_key"),
            "api_secret": decrypt_secret(row["api_secret_enc"], aad=f"acct:{account_id}:api_secret"),
            "passphrase": decrypt_secret(row["passphrase_enc"], aad=f"acct:{account_id}:passphrase") if row["passphrase_enc"] else "",
        }


def delete_account_credentials(account_id: str) -> None:
    init_bot_db()
    with db_conn() as conn:
        row = conn.execute("SELECT user_id FROM bot_accounts WHERE id = ?", (account_id,)).fetchone()
    if row and row["user_id"]:
        try:
            sync_account_secrets_to_saved_keys(str(row["user_id"]))
        except Exception:
            pass
    with db_conn() as conn:
        conn.execute("DELETE FROM bot_secrets WHERE account_id = ?", (account_id,))


# ---------------------------------------------------------------------------
# Positions, Orders & Signals Storage
# ---------------------------------------------------------------------------

def list_positions(user_id: str, account_id: Optional[str] = None, status: str = "OPEN") -> List[Dict[str, Any]]:
    init_bot_db()
    with db_conn() as conn:
        params: List[Any] = [user_id]
        sql = """
            SELECT p.*, a.name AS account_name, a.mode AS account_mode, a.market AS account_market
            FROM bot_positions p
            JOIN bot_accounts a ON a.id = p.account_id
            WHERE a.user_id = ?
        """
        if account_id:
            sql += " AND p.account_id = ?"
            params.append(account_id)
        if status and status.upper() != "ALL":
            sql += " AND p.status = ?"
            params.append(status.upper())
        sql += " ORDER BY p.opened_at DESC LIMIT 200"
        return [dict(r) for r in conn.execute(sql, params).fetchall()]


def list_orders(user_id: str, account_id: Optional[str] = None, limit: int = 120) -> List[Dict[str, Any]]:
    init_bot_db()
    with db_conn() as conn:
        params: List[Any] = [user_id]
        sql = """
            SELECT o.*, a.name AS account_name
            FROM bot_orders o
            JOIN bot_accounts a ON a.id = o.account_id
            WHERE a.user_id = ?
        """
        if account_id:
            sql += " AND o.account_id = ?"
            params.append(account_id)
        sql += " ORDER BY o.created_at DESC, o.rowid DESC LIMIT ?"
        params.append(max(1, min(int(limit), 300)))
        return [dict(r) for r in conn.execute(sql, params).fetchall()]


def list_signals(user_id: str, limit: int = 80) -> List[Dict[str, Any]]:
    init_bot_db()
    with db_conn() as conn:
        rows = conn.execute(
            """
            SELECT s.*, COALESCE(a.name, '') AS account_name
            FROM bot_signals s
            LEFT JOIN bot_accounts a ON a.id = s.account_id
            WHERE s.user_id = ?
            ORDER BY s.created_at DESC, s.rowid DESC
            LIMIT ?
            """,
            (user_id, max(1, min(int(limit), 250))),
        ).fetchall()
        return [dict(r) for r in rows]


def record_signal(
    user_id: str,
    account_id: str,
    symbol: str,
    strategy: str,
    timeframe: str,
    htf_timeframe: str,
    side: str,
    price: float,
    stop_loss: float,
    hard_stop: float,
    take_profit: float,
    atr: float,
    funding_rate_8h: float,
    score_text: str,
    status: str,
    note: str = "",
) -> Dict[str, Any]:
    init_bot_db()
    sig_id = str(uuid.uuid4())
    now = _utc_iso()
    with db_conn() as conn:
        conn.execute(
            """
            INSERT INTO bot_signals (
                id, user_id, account_id, symbol, strategy, timeframe, htf_timeframe, side,
                price, stop_loss, hard_stop, take_profit, atr, funding_rate_8h, score_text, status, note, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                sig_id, user_id, account_id or "", symbol, strategy, timeframe, htf_timeframe, side,
                float(price), float(stop_loss), float(hard_stop), float(take_profit), float(atr),
                float(funding_rate_8h), score_text, status, note, now,
            ),
        )
        # Keep signal log compact so Supabase Free Tier never grows unbounded
        conn.execute(
            """
            DELETE FROM bot_signals
            WHERE id NOT IN (
                SELECT id FROM bot_signals
                ORDER BY created_at DESC, rowid DESC LIMIT ?
            )
            """,
            (_MAX_SIGNALS,),
        )
    return {
        "id": sig_id,
        "user_id": user_id,
        "account_id": account_id,
        "symbol": symbol,
        "strategy": strategy,
        "timeframe": timeframe,
        "htf_timeframe": htf_timeframe,
        "side": side,
        "price": price,
        "stop_loss": stop_loss,
        "hard_stop": hard_stop,
        "take_profit": take_profit,
        "atr": atr,
        "funding_rate_8h": funding_rate_8h,
        "score_text": score_text,
        "status": status,
        "note": note,
        "created_at": now,
    }


# ---------------------------------------------------------------------------
# Persistent Runtime Settings (Synced via Cloud Vault across Vercel & Cron)
# ---------------------------------------------------------------------------

def get_runtime_setting(key: str, default: str = "") -> str:
    init_bot_db()
    with db_conn() as conn:
        row = conn.execute(
            "SELECT value FROM bot_runtime_settings WHERE key = ?",
            (str(key),),
        ).fetchone()
    return str(row["value"]) if row else default


def set_runtime_setting(key: str, value: str) -> None:
    init_bot_db()
    now = _utc_iso()
    with db_conn() as conn:
        conn.execute(
            """
            INSERT INTO bot_runtime_settings (key, value, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (str(key), str(value), now),
        )


def delete_runtime_setting(key: str) -> None:
    init_bot_db()
    with db_conn() as conn:
        conn.execute("DELETE FROM bot_runtime_settings WHERE key = ?", (str(key),))


def get_auto_scan_config() -> Dict[str, Any]:
    init_bot_db()
    with db_conn() as conn:
        rows = conn.execute(
            "SELECT key, value FROM bot_runtime_settings WHERE key LIKE 'auto_scan_%'"
        ).fetchall()
    kv = {str(r["key"]): str(r["value"]) for r in rows}
    enabled_raw = kv.get("auto_scan_enabled", "1").strip().lower()
    enabled = enabled_raw not in ("0", "false", "off", "no")
    try:
        runs_count = int(kv.get("auto_scan_runs_count", "0") or 0)
    except Exception:
        runs_count = 0
    last_summary = None
    raw_sum = kv.get("auto_scan_last_summary", "")
    if raw_sum:
        try:
            last_summary = json.loads(raw_sum)
        except Exception:
            last_summary = None
    return {
        "enabled": enabled,
        "last_run_at": kv.get("auto_scan_last_run_at", ""),
        "last_run_reason": kv.get("auto_scan_last_run_reason", ""),
        "runs_count": runs_count,
        "last_summary": last_summary,
    }


def set_auto_scan_enabled(enabled: bool) -> Dict[str, Any]:
    set_runtime_setting("auto_scan_enabled", "1" if enabled else "0")
    return get_auto_scan_config()


def record_auto_scan_run(reason: str, summary: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    init_bot_db()
    now = _utc_iso()
    with _DB_LOCK:
        cfg = get_auto_scan_config()
        next_count = int(cfg.get("runs_count", 0)) + 1
        compact_sum = {
            "scanned_symbols": int((summary or {}).get("scanned_symbols") or 0),
            "target_symbols": int((summary or {}).get("target_symbols") or 0),
            "signals_found": int((summary or {}).get("signals_found") or 0),
            "opened": int((summary or {}).get("opened") or 0),
            "closed": int((summary or {}).get("closed") or 0),
            "accounts_processed": int((summary or {}).get("accounts_processed") or 0),
        }
        with db_conn() as conn:
            for k, v in [
                ("auto_scan_last_run_at", now),
                ("auto_scan_last_run_reason", str(reason or "Auto Scan")),
                ("auto_scan_runs_count", str(next_count)),
                ("auto_scan_last_summary", json.dumps(compact_sum, ensure_ascii=False)),
            ]:
                conn.execute(
                    """
                    INSERT INTO bot_runtime_settings (key, value, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                    """,
                    (k, v, now),
                )
    return get_auto_scan_config()


def should_log_auto_cron_audit(min_interval_seconds: int = 3300) -> bool:
    """Throttle routine 0-signal cron audit logs to ~1 entry/hour so DB stays compact."""
    init_bot_db()
    with db_conn() as conn:
        row = conn.execute(
            "SELECT created_at FROM bot_audit_logs WHERE event_type = 'BOT_AUTO_CRON_TICK' ORDER BY created_at DESC LIMIT 1"
        ).fetchone()
    if not row or not row["created_at"]:
        return True
    try:
        prev_dt = datetime.strptime(str(row["created_at"]), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - prev_dt).total_seconds() >= float(min_interval_seconds)
    except Exception:
        return True


# ---------------------------------------------------------------------------
# Universal Deposit / Withdrawal / Exact Balance Sync (Exness, Stocks, Paper...)
# ---------------------------------------------------------------------------

def adjust_account_balance(
    account_id: str,
    user_id: str,
    action: str,
    amount_usd: float,
) -> Optional[Dict[str, Any]]:
    """
    Safely adjusts capital_usd, equity_usd, peak_equity_usd, and daily_start_equity_usd
    in lockstep so:
    - DEPOSIT (+$): compounds future Lot sizing without creating fake trading PnL!
    - WITHDRAWAL (-$): reduces capital/equity WITHOUT triggering false MaxDD / Daily Loss Circuit Breakers!
    - SET_BALANCE (=$): aligns Bot equity to exact real Exness MT5 / Broker balance cleanly!
    """
    init_bot_db()
    with _DB_LOCK:
        acct = get_account(account_id, user_id)
        if not acct:
            return None
        act = str(action or "").upper().strip()
        amt = float(amount_usd or 0.0)
        import math
        if not math.isfinite(amt) or amt < 0.0:
            return None
        cur_cap = float(acct.get("capital_usd") or 0.0)
        cur_eq = float(acct.get("equity_usd") or cur_cap)
        cur_peak = float(acct.get("peak_equity_usd") or cur_eq)
        cur_day = float(acct.get("daily_start_equity_usd") or cur_eq)

        if act == "DEPOSIT":
            delta = max(0.0, amt)
            new_eq = round(cur_eq + delta, 2)
        elif act == "WITHDRAWAL":
            delta = -min(max(0.0, amt), max(0.0, cur_eq - 10.0))
            new_eq = round(max(10.0, cur_eq + delta), 2)
        elif act == "SET_BALANCE":
            new_eq = round(max(10.0, amt), 2)
            delta = round(new_eq - cur_eq, 2)
        else:
            return None

        new_cap = round(max(10.0, cur_cap + delta), 2)
        new_peak = round(max(new_eq, cur_peak + delta), 2)
        new_day = round(max(10.0, cur_day + delta), 2)
        now = _utc_iso()

        with db_conn() as conn:
            conn.execute(
                """
                UPDATE bot_accounts
                SET capital_usd = ?, equity_usd = ?, peak_equity_usd = ?, daily_start_equity_usd = ?, updated_at = ?
                WHERE id = ? AND user_id = ?
            """,
            (new_cap, new_eq, new_peak, new_day, now, account_id, user_id),
        )
    refreshed = get_account(account_id, user_id)
    return {"account": refreshed, "action": act, "delta_usd": round(delta, 2), "new_equity_usd": new_eq}


# ---------------------------------------------------------------------------
# Universal MT5 Bridge Token & Command Queue (Exness / ICMarkets / XM...)
# ---------------------------------------------------------------------------

def save_mt5_bridge_token(account_id: str, user_id: str, token_hash: str, token_mask: str) -> Optional[Dict[str, Any]]:
    init_bot_db()
    now = _utc_iso()
    with db_conn() as conn:
        conn.execute(
            """
            UPDATE bot_accounts
            SET mt5_token_hash = ?, mt5_token_mask = ?, updated_at = ?
            WHERE id = ? AND user_id = ?
            """,
            (token_hash, token_mask, now, account_id, user_id),
        )
    return get_account(account_id, user_id)


def revoke_mt5_bridge_token(account_id: str, user_id: str) -> Optional[Dict[str, Any]]:
    init_bot_db()
    now = _utc_iso()
    with db_conn() as conn:
        conn.execute(
            """
            UPDATE bot_accounts
            SET mt5_token_hash = '', mt5_token_mask = '', mt5_connected_at = '', mt5_broker_info = '', updated_at = ?
            WHERE id = ? AND user_id = ?
            """,
            (now, account_id, user_id),
        )
        conn.execute(
            "UPDATE bot_mt5_commands SET status = 'CANCELLED', updated_at = ? WHERE account_id = ? AND status = 'PENDING'",
            (now, account_id),
        )
    return get_account(account_id, user_id)


def get_account_by_mt5_token_hash(token_hash: str) -> Optional[Dict[str, Any]]:
    if not token_hash:
        return None
    init_bot_db()
    with db_conn() as conn:
        row = conn.execute(
            "SELECT id, user_id FROM bot_accounts WHERE mt5_token_hash = ?",
            (token_hash,),
        ).fetchone()
    if not row:
        return None
    return get_account(row["id"], row["user_id"])


def enqueue_mt5_command(
    account_id: str,
    action: str,
    symbol: str,
    side: str = "",
    lots: float = 0.0,
    stop_loss: float = 0.0,
    take_profit: float = 0.0,
    position_id: str = "",
    sl_dist: float = 0.0,
    tp_dist: float = 0.0,
) -> Dict[str, Any]:
    init_bot_db()
    cmd_id = str(uuid.uuid4())
    now = _utc_iso()
    act_u = str(action).upper()
    sym_u = str(symbol).upper()
    with db_conn() as conn:
        # Cross-Lambda duplicate-OPEN guard: refuse queueing a second OPEN for same (account, symbol) within 180s
        if act_u == "OPEN":
            cutoff_dup = datetime.fromtimestamp(_utc_now().timestamp() - 180.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            dup = conn.execute(
                """
                SELECT id FROM bot_mt5_commands
                WHERE account_id = ? AND symbol = ? AND action = 'OPEN'
                  AND status IN ('PENDING', 'DISPATCHED') AND created_at >= ?
                LIMIT 1
                """,
                (account_id, sym_u, cutoff_dup),
            ).fetchone()
            if dup:
                return {"id": str(dup["id"]), "action": act_u, "symbol": sym_u, "lots": round(float(lots or 0.0), 2), "deduped": True}
        conn.execute(
            """
            INSERT INTO bot_mt5_commands (
                id, account_id, position_id, action, symbol, side, lots, stop_loss, take_profit,
                sl_dist, tp_dist, dispatched_at, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', 'PENDING', ?, ?)
            """,
            (
                cmd_id,
                account_id,
                position_id or "",
                act_u,
                sym_u,
                str(side or "").upper(),
                round(float(lots or 0.0), 2),
                round(float(stop_loss or 0.0), 5),
                round(float(take_profit or 0.0), 5),
                round(max(0.0, float(sl_dist or 0.0)), 5),
                round(max(0.0, float(tp_dist or 0.0)), 5),
                now,
                now,
            ),
        )
    return {
        "id": cmd_id,
        "action": act_u,
        "symbol": sym_u,
        "lots": round(float(lots or 0.0), 2),
        "sl_dist": round(max(0.0, float(sl_dist or 0.0)), 5),
        "tp_dist": round(max(0.0, float(tp_dist or 0.0)), 5),
    }


def fetch_pending_mt5_commands(
    account_id: str,
    limit: int = 10,
    open_ttl_sec: int = 900,
    safety_retry_sec: int = 120,
) -> List[Dict[str, Any]]:
    """
    At-most-once dispatcher for Exness MT5 commands:
    - Expires stale PENDING 'OPEN' commands older than open_ttl_sec (default 15 min) so turning
      an offline MT5 terminal back on NEVER enters ancient trades at stale prices!
    - Marks dispatched commands as 'DISPATCHED' atomically so slow executions (>10s) NEVER
      double-open a 2x position on the next 10s heartbeat!
    - Safely re-dispatches unacked safety commands (CLOSE / UPDATE_SL / PANIC_CLOSE_ALL) after safety_retry_sec.
    """
    init_bot_db()
    now_dt = _utc_now()
    now_iso = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    open_cutoff = datetime.fromtimestamp(now_dt.timestamp() - max(60, int(open_ttl_sec)), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    retry_cutoff = datetime.fromtimestamp(now_dt.timestamp() - max(30, int(safety_retry_sec)), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    stale_partial_cutoff = datetime.fromtimestamp(now_dt.timestamp() - 1800, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    safety_max_age_cutoff = datetime.fromtimestamp(now_dt.timestamp() - 86400, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with db_conn() as conn:
        # 1. Expire stale OPEN & PYRAMID_ADD commands (clean phantom OPEN rows & rollback stale optimistic PYRAMID_ADD!)
        exp_open_rows = conn.execute(
            """
            SELECT id, position_id, symbol, status FROM bot_mt5_commands
            WHERE account_id = ? AND action = 'OPEN' AND (
                (status = 'PENDING' AND created_at < ?)
                OR (status = 'DISPATCHED' AND dispatched_at != '' AND dispatched_at < ?)
            )
            """,
            (account_id, open_cutoff, stale_partial_cutoff),
        ).fetchall()
        expired_open_syms: List[str] = []
        for er in exp_open_rows:
            was_pending = str(er["status"] or "").upper() == "PENDING"
            err_open_txt = "Hết hạn TTL (MT5 offline > 15p)" if was_pending else "Hết hạn TTL (MT5 không xác nhận > 30p)"
            conn.execute(
                "UPDATE bot_mt5_commands SET status = 'EXPIRED', error_msg = ?, updated_at = ? WHERE id = ?",
                (err_open_txt, now_iso, er["id"]),
            )
            if er["position_id"]:
                conn.execute(
                    "UPDATE bot_positions SET status = 'CLOSED', closed_at = ?, exit_reason = 'MT5_OPEN_EXPIRED_TTL', realized_pnl_usd = 0.0, realized_pnl_pct = 0.0 WHERE id = ? AND account_id = ? AND status = 'OPEN'",
                    (now_iso, er["position_id"], account_id),
                )
            # Only release bar lock if command was never dispatched (prevents 2x entry if MT5 filled a DISPATCHED OPEN!)
            if was_pending and er["symbol"]:
                expired_open_syms.append(str(er["symbol"]).upper())
        exp_pyr_rows = conn.execute(
            """
            SELECT id, position_id, status FROM bot_mt5_commands
            WHERE account_id = ? AND action = 'PYRAMID_ADD' AND (
                (status = 'PENDING' AND created_at < ?)
                OR (status = 'DISPATCHED' AND dispatched_at != '' AND dispatched_at < ?)
            )
            """,
            (account_id, open_cutoff, stale_partial_cutoff),
        ).fetchall()
        expired_pyr_pos_ids: List[str] = []
        for er in exp_pyr_rows:
            err_pyr_txt = (
                "Hết hạn TTL nhồi lệnh PYR (MT5 offline > 15p)"
                if str(er["status"] or "").upper() == "PENDING"
                else "Hết hạn TTL nhồi lệnh PYR (MT5 không xác nhận > 30p)"
            )
            conn.execute(
                "UPDATE bot_mt5_commands SET status = 'EXPIRED', error_msg = ?, updated_at = ? WHERE id = ?",
                (err_pyr_txt, now_iso, er["id"]),
            )
            if er["position_id"]:
                expired_pyr_pos_ids.append(str(er["position_id"]))

        # Expire stale PENDING or unacked DISPATCHED PARTIAL_CLOSE (>30m) and rollback optimistic DB partial-close state!
        exp_part_rows = conn.execute(
            """
            SELECT id, position_id FROM bot_mt5_commands
            WHERE account_id = ? AND action = 'PARTIAL_CLOSE' AND (
                (status = 'DISPATCHED' AND dispatched_at != '' AND dispatched_at < ?)
                OR (status = 'PENDING' AND created_at < ?)
            )
            """,
            (account_id, stale_partial_cutoff, stale_partial_cutoff),
        ).fetchall()
        expired_part_pos_ids: List[str] = []
        for er in exp_part_rows:
            conn.execute(
                "UPDATE bot_mt5_commands SET status = 'EXPIRED', error_msg = 'Hết hạn unacked PARTIAL_CLOSE (>30p)', updated_at = ? WHERE id = ?",
                (now_iso, er["id"]),
            )
            if er["position_id"]:
                expired_part_pos_ids.append(str(er["position_id"]))
        conn.execute(
            """
            UPDATE bot_mt5_commands
            SET status = 'EXPIRED', error_msg = 'Hết hạn lệnh bảo vệ quá 24h không phản hồi', updated_at = ?
            WHERE account_id = ? AND action IN ('CLOSE', 'UPDATE_SL', 'PANIC_CLOSE_ALL')
              AND status IN ('PENDING', 'DISPATCHED') AND created_at < ?
            """,
            (now_iso, account_id, safety_max_age_cutoff),
        )

        # 2. Fetch fresh PENDING commands + unacked safety commands past retry_cutoff (within 24h)
        rows = conn.execute(
            """
            SELECT id, position_id, action, symbol, side, lots, stop_loss, take_profit, sl_dist, tp_dist, created_at
            FROM bot_mt5_commands
            WHERE account_id = ? AND (
                status = 'PENDING'
                OR (status = 'DISPATCHED' AND action IN ('CLOSE', 'UPDATE_SL', 'PANIC_CLOSE_ALL') AND dispatched_at != '' AND dispatched_at <= ? AND created_at >= ?)
            )
            ORDER BY created_at ASC, rowid ASC
            LIMIT ?
            """,
            (account_id, retry_cutoff, safety_max_age_cutoff, max(1, min(int(limit), 25))),
        ).fetchall()
        out = [dict(r) for r in rows]
        if out:
            ids = [r["id"] for r in out]
            placeholders = ",".join("?" for _ in ids)
            conn.execute(
                f"UPDATE bot_mt5_commands SET status = 'DISPATCHED', dispatched_at = ?, updated_at = ? WHERE id IN ({placeholders})",
                [now_iso, now_iso, *ids],
            )
    for sym_exp in expired_open_syms:
        release_bar_lock_for_retry(account_id, sym_exp)
    for pid in expired_pyr_pos_ids:
        rollback_rejected_mt5_pyramid(account_id, pid)
    for pid in expired_part_pos_ids:
        rollback_rejected_mt5_partial_close(account_id, pid)
    return out


def is_transient_mt5_market_error(err_msg: str) -> bool:
    """True when MT5 EA rejected a command due to closed market / off-quotes / connection blip (retryable)."""
    low = str(err_msg or "").lower()
    return any(
        tok in low
        for tok in (
            "market closed",
            "market is closed",
            "10018",
            "off quotes",
            "no prices",
            "10021",
            "trade disabled",
            "10017",
            "connection",
            "10031",
            "timeout",
            "10012",
            "requote",
            "10004",
        )
    )


def release_bar_lock_for_retry(account_id: str, symbol: str) -> bool:
    """
    Clears last_bar_ts (while keeping cooldown_until_ts intact!) when an MT5 OPEN failed
    due to Market Closed / Off-Quotes / TTL expiry so the trade retries cleanly at session open.
    Refuses to unlock if an OPEN position already exists on (account_id, symbol).
    """
    sym_u = str(symbol or "").upper().strip()
    if not account_id or not sym_u:
        return False
    init_bot_db()
    with db_conn() as conn:
        has_open = conn.execute(
            "SELECT 1 FROM bot_positions WHERE account_id = ? AND symbol = ? AND status = 'OPEN' LIMIT 1",
            (account_id, sym_u),
        ).fetchone()
        if has_open:
            return False
        cur = conn.execute(
            "UPDATE bot_bar_locks SET last_bar_ts = 0, updated_at = ? WHERE account_id = ? AND symbol = ? AND last_bar_ts > 0",
            (_utc_iso(), account_id, sym_u),
        )
    return int(cur.rowcount or 0) > 0


def cancel_pending_mt5_commands_for_position(account_id: str, position_id: str) -> int:
    """Cancels stale PENDING PYRAMID_ADD / UPDATE_SL / PARTIAL_CLOSE commands once a position is closed."""
    if not position_id:
        return 0
    init_bot_db()
    now_iso = _utc_iso()
    with db_conn() as conn:
        cur = conn.execute(
            """
            UPDATE bot_mt5_commands
            SET status = 'CANCELLED', error_msg = 'Position already closed', updated_at = ?
            WHERE account_id = ? AND position_id = ? AND status = 'PENDING'
              AND action IN ('PYRAMID_ADD', 'UPDATE_SL', 'PARTIAL_CLOSE')
            """,
            (now_iso, account_id, position_id),
        )
    return int(cur.rowcount or 0)


def cancel_rejected_mt5_open_position(account_id: str, position_id: str, reason: str = "MT5_OPEN_REJECTED") -> bool:
    """Marks an unexecuted MT5 OPEN DB row CLOSED with $0 fake PnL when EA rejects OPEN."""
    if not position_id:
        return False
    init_bot_db()
    now_iso = _utc_iso()
    with db_conn() as conn:
        cur = conn.execute(
            """
            UPDATE bot_positions
            SET status = 'CLOSED', closed_at = ?, exit_reason = ?, exit_price = entry_price,
                realized_pnl_usd = 0.0, realized_pnl_pct = 0.0
            WHERE id = ? AND account_id = ? AND status = 'OPEN'
            """,
            (now_iso, str(reason)[:64], position_id, account_id),
        )
    return cur.rowcount > 0


def anchor_mt5_position_fill(
    account_id: str,
    position_id: str,
    fill_price: float,
    fill_lots: float = 0.0,
    actual_sl: float = 0.0,
    actual_tp: float = 0.0,
    contract_size: float = 0.0,
) -> Optional[Dict[str, Any]]:
    """
    Re-anchors an OPEN Bot DB position to the real Exness MT5 execution fill_price & server SL/TP.
    Eliminates phantom PnL & SL/TP offset caused by any gap between public feed and Exness Spot.
    """
    if not position_id or float(fill_price or 0.0) <= 0:
        return None
    init_bot_db()
    fp = float(fill_price)
    with db_conn() as conn:
        pos = conn.execute(
            "SELECT * FROM bot_positions WHERE id = ? AND account_id = ? AND status = 'OPEN'",
            (position_id, account_id),
        ).fetchone()
        if not pos:
            return None
        side = str(pos["side"]).upper()
        sl_dist = float(pos["init_sl_dist"] or 0.0) or abs(float(pos["entry_price"]) - float(pos["hard_stop_price"] or 0.0))
        old_entry = float(pos["entry_price"] or fp)
        new_qty = float(pos["qty"])
        if fill_lots > 0 and contract_size > 0:
            new_qty = float(fill_lots) * float(contract_size)
        new_notional = abs(new_qty * fp)
        new_margin = round(new_notional / max(1.0, float(pos["leverage"] or 1.0)), 2)

        if actual_sl > 0 and ((side == "LONG" and actual_sl < fp) or (side == "SHORT" and actual_sl > fp)):
            new_sl = round(float(actual_sl), 5)
            sl_dist = abs(fp - new_sl)
        elif sl_dist > 0:
            new_sl = round((fp - sl_dist) if side == "LONG" else (fp + sl_dist), 5)
        else:
            new_sl = float(pos["hard_stop_price"] or 0.0)

        new_tp = float(pos["take_profit_price"] or 0.0)
        if actual_tp > 0 and ((side == "LONG" and actual_tp > fp) or (side == "SHORT" and actual_tp < fp)):
            new_tp = round(float(actual_tp), 5)
        elif new_tp > 0 and old_entry > 0:
            tp_dist = abs(new_tp - old_entry)
            new_tp = round((fp + tp_dist) if side == "LONG" else (fp - tp_dist), 5)

        # Shift partial TP levels proportionally from real fill_price preserving exact R-multiples!
        old_p1 = float(pos["partial_tp_price"] or 0.0)
        new_p1 = old_p1
        if old_p1 > 0 and old_entry > 0:
            d1 = abs(old_p1 - old_entry)
            new_p1 = round((fp + d1) if side == "LONG" else (fp - d1), 5)
        old_p2 = float(pos["partial_tp2_price"] or 0.0)
        new_p2 = old_p2
        if old_p2 > 0 and old_entry > 0:
            d2 = abs(old_p2 - old_entry)
            new_p2 = round((fp + d2) if side == "LONG" else (fp - d2), 5)

        conn.execute(
            """
            UPDATE bot_positions
            SET entry_price = ?, init_entry_price = ?, current_price = ?, best_price = ?,
                qty = ?, init_qty = ?, notional_usd = ?, margin_usd = ?,
                stop_loss_price = ?, hard_stop_price = ?, take_profit_price = ?,
                init_sl_dist = ?, partial_tp_price = ?, partial_tp2_price = ?
            WHERE id = ? AND account_id = ?
            """,
            (
                round(fp, 5), round(fp, 5), round(fp, 5), round(fp, 5),
                round(new_qty, 6), round(new_qty, 6), round(new_notional, 2), new_margin,
                new_sl, new_sl, new_tp, round(sl_dist, 5), new_p1, new_p2, position_id, account_id,
            ),
        )
    return {"position_id": position_id, "entry_price": round(fp, 5), "hard_stop_price": new_sl, "take_profit_price": new_tp}


def anchor_mt5_pyramid_fill(
    account_id: str,
    position_id: str,
    fill_price: float,
    fill_lots: float = 0.0,
    actual_sl: float = 0.0,
    contract_size: float = 0.0,
) -> Optional[Dict[str, Any]]:
    """
    Re-anchors an OPEN position's combined weighted-average entry, qty, margin & SL
    to the real Exness MT5 execution fill of a PYRAMID_ADD ticket!
    """
    if not position_id or float(fill_price or 0.0) <= 0:
        return None
    init_bot_db()
    fp = float(fill_price)
    with db_conn() as conn:
        pos = conn.execute(
            "SELECT * FROM bot_positions WHERE id = ? AND account_id = ? AND status = 'OPEN'",
            (position_id, account_id),
        ).fetchone()
        if not pos:
            return None
        init_entry = float(pos["init_entry_price"] or pos["entry_price"] or fp)
        init_qty = float(pos["init_qty"] or pos["qty"] or 0.0)
        cur_qty = float(pos["qty"] or init_qty)
        add_qty = (float(fill_lots) * float(contract_size)) if (fill_lots > 0 and contract_size > 0) else max(0.0, cur_qty - init_qty)
        if init_qty <= 0 or add_qty <= 0:
            return None
        tot_qty = init_qty + add_qty
        avg_entry = ((init_entry * init_qty) + (fp * add_qty)) / max(tot_qty, 1e-12)
        lev = max(1.0, float(pos["leverage"] or 1.0))
        new_margin = ((init_qty * init_entry) + (add_qty * fp)) / lev
        new_sl = float(pos["hard_stop_price"] or 0.0)
        new_close_sl = float(pos["stop_loss_price"] or 0.0)
        side = str(pos["side"]).upper()
        # Validate actual_sl against actual pyramid fill price `fp` (current_price may lag behind a fast breakout!)
        if actual_sl > 0 and ((side == "LONG" and actual_sl < fp) or (side == "SHORT" and actual_sl > fp)):
            new_sl = round(float(actual_sl), 5)
            new_close_sl = new_sl
        conn.execute(
            """
            UPDATE bot_positions
            SET entry_price = ?, current_price = ?, qty = ?, notional_usd = ?, margin_usd = ?,
                stop_loss_price = ?, hard_stop_price = ?, pyr_done = 1
            WHERE id = ? AND account_id = ?
            """,
            (
                round(avg_entry, 5), round(fp, 5), round(tot_qty, 6), round(abs(tot_qty * fp), 2), round(new_margin, 2),
                new_close_sl, new_sl, position_id, account_id,
            ),
        )
    return {"position_id": position_id, "entry_price": round(avg_entry, 5), "qty": round(tot_qty, 6), "hard_stop_price": new_sl}


def rollback_rejected_mt5_pyramid(account_id: str, position_id: str) -> bool:
    """
    Rolls back an optimistic MT5 PYRAMID_ADD if the EA rejects it (e.g. Spread-Spike Guard),
    preventing polluted weighted-average entry_price, margin, fees, or stuck pyr_done=1!
    """
    if not position_id:
        return False
    init_bot_db()
    with db_conn() as conn:
        pos = conn.execute(
            "SELECT * FROM bot_positions WHERE id = ? AND account_id = ? AND status = 'OPEN'",
            (position_id, account_id),
        ).fetchone()
        if not pos:
            return False
        init_entry = float(pos["init_entry_price"] or pos["entry_price"] or 0.0)
        init_qty = float(pos["init_qty"] or 0.0)
        if init_entry <= 0 or init_qty <= 0:
            return False
        ord_row = conn.execute(
            """
            SELECT id, fee_usd, reason FROM bot_orders
            WHERE account_id = ? AND position_id = ? AND action = 'PYRAMID_ADD'
              AND reason NOT LIKE '%[REJECTED_ROLLED_BACK]%'
            ORDER BY created_at DESC LIMIT 1
            """,
            (account_id, position_id),
        ).fetchone()
        refund_fee = float(ord_row["fee_usd"] or 0.0) if ord_row else 0.0
        lev = max(1.0, float(pos["leverage"] or 1.0))
        cur_px = float(pos["current_price"] or init_entry)
        orig_notional = abs(init_qty * cur_px)
        orig_margin = abs(init_qty * init_entry) / lev
        new_fee_paid = max(0.0, float(pos["fee_paid_usd"] or 0.0) - refund_fee)
        cur_sl = float(pos["hard_stop_price"] or 0.0)
        cur_csl = float(pos["stop_loss_price"] or 0.0)
        sl_dist = float(pos["init_sl_dist"] or 0.0)
        if sl_dist > 0 and str(pos["side"]).upper() == "LONG":
            pyr_sl_est = init_entry + 0.25 * sl_dist
            be_sl_est = round(init_entry + 0.15 * sl_dist, 5)
            tol = max(1e-5, abs(pyr_sl_est) * 0.002)
            if cur_sl > be_sl_est and abs(cur_sl - pyr_sl_est) <= tol:
                cur_sl = be_sl_est
                cur_csl = be_sl_est
        elif sl_dist > 0 and str(pos["side"]).upper() == "SHORT":
            pyr_sl_est = init_entry - 0.25 * sl_dist
            be_sl_est = round(init_entry - 0.15 * sl_dist, 5)
            tol = max(1e-5, abs(pyr_sl_est) * 0.002)
            if cur_sl > 0 and cur_sl < be_sl_est and abs(cur_sl - pyr_sl_est) <= tol:
                cur_sl = be_sl_est
                cur_csl = be_sl_est
        conn.execute(
            """
            UPDATE bot_positions
            SET entry_price = ?, qty = ?, notional_usd = ?, margin_usd = ?,
                stop_loss_price = ?, hard_stop_price = ?,
                fee_paid_usd = ?, pyr_done = 0
            WHERE id = ? AND account_id = ?
            """,
            (
                round(init_entry, 5), round(init_qty, 6), round(orig_notional, 2), round(orig_margin, 2),
                cur_csl, cur_sl,
                round(new_fee_paid, 4), position_id, account_id,
            ),
        )
        if ord_row:
            conn.execute(
                "UPDATE bot_orders SET reason = ? WHERE id = ?",
                (f"{ord_row['reason']} [REJECTED_ROLLED_BACK]", ord_row["id"]),
            )
    return True


def rollback_rejected_mt5_partial_close(account_id: str, position_id: str) -> bool:
    """
    Rolls back an optimistic MT5 PARTIAL_CLOSE if the EA rejects it or it expires unacked,
    restoring exact pre-partial qty, margin, notional, partial_tp flag, realized_partial_usd,
    and reversing the optimistically booked partial PnL on bot_accounts.equity_usd (idempotent!).
    """
    if not position_id:
        return False
    init_bot_db()
    now_iso = _utc_iso()
    with db_conn() as conn:
        pos = conn.execute(
            "SELECT * FROM bot_positions WHERE id = ? AND account_id = ? AND status = 'OPEN'",
            (position_id, account_id),
        ).fetchone()
        if not pos:
            return False
        ord_row = conn.execute(
            """
            SELECT id, price, qty, fee_usd, reason FROM bot_orders
            WHERE account_id = ? AND position_id = ? AND action LIKE 'PARTIAL_TP_%'
              AND reason NOT LIKE '%[REJECTED_ROLLED_BACK]%'
            ORDER BY created_at DESC LIMIT 1
            """,
            (account_id, position_id),
        ).fetchone()
        if not ord_row:
            return False
        part_qty = max(0.0, float(ord_row["qty"] or 0.0))
        part_px = float(ord_row["price"] or 0.0)
        part_fee = max(0.0, float(ord_row["fee_usd"] or 0.0))
        if part_qty <= 0:
            return False

        side = str(pos["side"]).upper()
        entry_p = float(pos["entry_price"] or 0.0)
        cur_px = float(pos["current_price"] or entry_p)
        lev = max(1.0, float(pos["leverage"] or 1.0))
        new_qty = float(pos["qty"] or 0.0) + part_qty
        # Never exceed original init_qty if position was not pyramided
        init_qty = float(pos["init_qty"] or 0.0)
        if init_qty > 0 and not int(pos["pyr_done"] or 0) and new_qty > init_qty * 1.001:
            new_qty = init_qty
        orig_notional = abs(new_qty * cur_px)
        orig_margin = abs(new_qty * entry_p) / lev

        gross_part = ((part_px - entry_p) * part_qty) if side == "LONG" else ((entry_p - part_px) * part_qty)
        net_part = gross_part - part_fee
        new_realized_part = float(pos["realized_partial_usd"] or 0.0) - net_part
        if abs(new_realized_part) < 0.02:
            new_realized_part = 0.0

        p1_done = int(pos["partial_tp_done"] or 0)
        p2_done = int(pos["partial_tp2_done"] or 0)
        if p2_done == 1:
            p2_done = 0
        else:
            p1_done = 0

        conn.execute(
            """
            UPDATE bot_positions
            SET qty = ?, notional_usd = ?, margin_usd = ?,
                partial_tp_done = ?, partial_tp2_done = ?, realized_partial_usd = ?
            WHERE id = ? AND account_id = ?
            """,
            (
                round(new_qty, 6), round(orig_notional, 2), round(orig_margin, 2),
                p1_done, p2_done, round(new_realized_part, 2),
                position_id, account_id,
            ),
        )
        conn.execute(
            "UPDATE bot_orders SET reason = ? WHERE id = ?",
            (f"{ord_row['reason']} [REJECTED_ROLLED_BACK]", ord_row["id"]),
        )
        acct_row = conn.execute(
            "SELECT equity_usd FROM bot_accounts WHERE id = ?",
            (account_id,),
        ).fetchone()
        if acct_row:
            eq_reverted = max(0.0, round(float(acct_row["equity_usd"] or 0.0) - net_part, 2))
            conn.execute(
                "UPDATE bot_accounts SET equity_usd = ?, updated_at = ? WHERE id = ?",
                (eq_reverted, now_iso, account_id),
            )
    return True


def _parse_iso_epoch_sec(ts_str: str) -> float:
    try:
        dt = datetime.strptime(str(ts_str), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except Exception:
        return 0.0


def upsert_mt5_quotes(quotes: List[Dict[str, Any]]) -> int:
    """Stores live MT5 Bid/Ask quotes, throttling unchanged writes to avoid Cloud Vault churn."""
    if not quotes:
        return 0
    import math
    init_bot_db()
    now_iso = _utc_iso()
    now_sec = _utc_now().timestamp()
    written = 0
    with db_conn() as conn:
        for q in quotes:
            sym = str(q.get("symbol") or "").upper().strip()
            if not sym:
                continue
            try:
                bid = float(q.get("bid") or 0.0)
                ask = float(q.get("ask") or 0.0)
            except Exception:
                continue
            if not (math.isfinite(bid) and math.isfinite(ask) and bid > 0 and ask >= bid):
                continue
            mid = round((bid + ask) * 0.5, 5)
            spread = round(ask - bid, 5)
            broker_sym = str(q.get("broker_symbol") or sym)[:32]
            prev = conn.execute("SELECT bid, updated_at FROM bot_mt5_quotes WHERE symbol = ?", (sym,)).fetchone()
            if prev:
                prev_bid = float(prev["bid"] or 0.0)
                prev_age = now_sec - _parse_iso_epoch_sec(prev["updated_at"])
                if prev_bid > 0 and abs(bid - prev_bid) / prev_bid < 0.0005 and prev_age < 120.0:
                    continue
            conn.execute(
                """
                INSERT INTO bot_mt5_quotes (symbol, broker_symbol, bid, ask, mid, spread, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(symbol) DO UPDATE SET
                    broker_symbol = excluded.broker_symbol,
                    bid = excluded.bid,
                    ask = excluded.ask,
                    mid = excluded.mid,
                    spread = excluded.spread,
                    updated_at = excluded.updated_at
                """,
                (sym, broker_sym, round(bid, 5), round(ask, 5), mid, spread, now_iso),
            )
            written += 1
    return written


def get_mt5_quote(symbol: str, max_age_sec: float = 300.0) -> Optional[Dict[str, Any]]:
    init_bot_db()
    sym = str(symbol or "").upper().strip()
    if not sym:
        return None
    with db_conn() as conn:
        row = conn.execute("SELECT * FROM bot_mt5_quotes WHERE symbol = ?", (sym,)).fetchone()
    if not row:
        return None
    age = _utc_now().timestamp() - _parse_iso_epoch_sec(row["updated_at"])
    out = dict(row)
    out["age_sec"] = round(max(0.0, age), 1)
    out["is_fresh"] = age <= max_age_sec
    return out


def upsert_mt5_bars(
    symbol: str,
    timeframe: str,
    bars_rows: List[Any],
    server_time_offset_sec: int = 0,
    broker_info: str = "",
    keep_max: int = 700,
) -> int:
    """
    Stores OHLCV bars streamed directly from Exness MT5 EA CopyRates().
    Converts broker server time -> exact UTC milliseconds using server_time_offset_sec.
    Skips unchanged rows so Cloud Vault is only updated when candle values actually change.
    """
    sym = str(symbol or "").upper().strip()
    tf = str(timeframe or "").strip()
    if tf.upper() in ("1D", "1W"):
        tf = tf.upper()
    elif tf.lower() == "4h":
        tf = "4h"
    elif tf.lower() == "1h":
        tf = "1h"
    if not sym or not tf or not bars_rows:
        return 0
    import math
    init_bot_db()
    now_iso = _utc_iso()
    offset_sec = int(server_time_offset_sec or 0)
    # Clamp offset to sane broker timezone range (-12h .. +14h)
    if abs(offset_sec) > 14 * 3600:
        offset_sec = 0

    parsed: List[Tuple[int, float, float, float, float, float]] = []
    for r in bars_rows:
        try:
            if isinstance(r, (list, tuple)) and len(r) >= 5:
                raw_ts = int(r[0])
                o, h, l, c = float(r[1]), float(r[2]), float(r[3]), float(r[4])
                v = float(r[5]) if len(r) >= 6 else 0.0
            elif isinstance(r, dict):
                raw_ts = int(r.get("time") or r.get("timestamp") or 0)
                o = float(r.get("open") or 0.0)
                h = float(r.get("high") or 0.0)
                l = float(r.get("low") or 0.0)
                c = float(r.get("close") or 0.0)
                v = float(r.get("volume") or 0.0)
            else:
                continue
        except Exception:
            continue
        if raw_ts < 1_000_000_000:
            continue
        ts_ms = (raw_ts - offset_sec * 1000) if raw_ts > 10_000_000_000 else ((raw_ts - offset_sec) * 1000)
        if not (
            math.isfinite(o) and math.isfinite(h) and math.isfinite(l) and math.isfinite(c)
            and o > 0 and h > 0 and l > 0 and c > 0 and h >= l
        ):
            continue
        if not math.isfinite(v) or v < 0:
            v = 0.0
        parsed.append((ts_ms, round(o, 5), round(h, 5), round(l, 5), round(c, 5), round(v, 2)))

    if not parsed:
        return 0

    changed = 0
    with db_conn() as conn:
        existing_map = {
            int(row["timestamp"]): (
                float(row["open"]), float(row["high"]), float(row["low"]), float(row["close"]), float(row["volume"])
            )
            for row in conn.execute(
                "SELECT timestamp, open, high, low, close, volume FROM bot_mt5_bars WHERE symbol = ? AND timeframe = ? AND timestamp >= ?",
                (sym, tf, min(p[0] for p in parsed)),
            ).fetchall()
        }
        to_write = []
        for ts_ms, o, h, l, c, v in parsed:
            prev = existing_map.get(ts_ms)
            if (
                prev is None
                or abs(prev[3] - c) > 1e-6
                or abs(prev[1] - h) > 1e-6
                or abs(prev[2] - l) > 1e-6
                or abs(prev[0] - o) > 1e-6
                or abs(prev[4] - v) > 1e-6
            ):
                to_write.append((sym, tf, ts_ms, o, h, l, c, v, broker_info[:80], now_iso))
        if to_write:
            conn.executemany(
                """
                INSERT INTO bot_mt5_bars (symbol, timeframe, timestamp, open, high, low, close, volume, source_broker, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(symbol, timeframe, timestamp) DO UPDATE SET
                    open = excluded.open,
                    high = excluded.high,
                    low = excluded.low,
                    close = excluded.close,
                    volume = excluded.volume,
                    source_broker = excluded.source_broker,
                    updated_at = excluded.updated_at
                """,
                to_write,
            )
            changed = len(to_write)
            # Prune older history beyond keep_max so Cloud Vault stays lean
            conn.execute(
                """
                DELETE FROM bot_mt5_bars
                WHERE symbol = ? AND timeframe = ? AND timestamp NOT IN (
                    SELECT timestamp FROM bot_mt5_bars
                    WHERE symbol = ? AND timeframe = ?
                    ORDER BY timestamp DESC LIMIT ?
                )
                """,
                (sym, tf, sym, tf, max(200, int(keep_max))),
            )
    return changed


def load_mt5_bars(
    symbol: str,
    timeframe: str,
    max_quote_age_sec: float = 900.0,
) -> Tuple[List[Dict[str, Any]], float, bool]:
    """
    Returns (bars_asc, age_sec, is_fresh) from Exness MT5 local feed.
    Freshness uses bot_mt5_quotes.updated_at when available (since bars only change per candle/2m),
    falling back to max(bot_mt5_bars.updated_at).
    """
    init_bot_db()
    sym = str(symbol or "").upper().strip()
    tf_raw = str(timeframe or "").strip()
    tf = tf_raw.upper() if tf_raw.upper() in ("1D", "1W") else tf_raw.lower()
    if not sym or not tf:
        return [], 9e9, False
    with db_conn() as conn:
        rows = conn.execute(
            """
            SELECT timestamp, open, high, low, close, volume, updated_at
            FROM bot_mt5_bars
            WHERE symbol = ? AND timeframe = ?
            ORDER BY timestamp ASC
            """,
            (sym, tf),
        ).fetchall()
        qrow = conn.execute("SELECT updated_at FROM bot_mt5_quotes WHERE symbol = ?", (sym,)).fetchone()
    if not rows:
        return [], 9e9, False
    now_sec = _utc_now().timestamp()
    ref_iso = qrow["updated_at"] if qrow else rows[-1]["updated_at"]
    age_sec = max(0.0, now_sec - _parse_iso_epoch_sec(ref_iso))
    bars = [
        {
            "timestamp": int(r["timestamp"]),
            "open": float(r["open"]),
            "high": float(r["high"]),
            "low": float(r["low"]),
            "close": float(r["close"]),
            "volume": float(r["volume"]),
        }
        for r in rows
    ]
    return bars, round(age_sec, 1), (age_sec <= max_quote_age_sec)


def list_mt5_bar_counts() -> Dict[str, int]:
    """Returns {'XAUUSD:4h': 220, 'XAUUSD:1D': 260, ...} for EA history bootstrapping."""
    init_bot_db()
    with db_conn() as conn:
        rows = conn.execute(
            "SELECT symbol, timeframe, COUNT(*) AS cnt FROM bot_mt5_bars GROUP BY symbol, timeframe"
        ).fetchall()
    return {f"{r['symbol']}:{r['timeframe']}": int(r["cnt"]) for r in rows}


def ack_mt5_command(
    account_id: str,
    command_id: str,
    ok: bool,
    fill_price: float = 0.0,
    fill_lots: float = 0.0,
    error_msg: str = "",
) -> Optional[Dict[str, Any]]:
    init_bot_db()
    now = _utc_iso()
    with db_conn() as conn:
        row = conn.execute(
            "SELECT * FROM bot_mt5_commands WHERE id = ? AND account_id = ?",
            (command_id, account_id),
        ).fetchone()
        if not row:
            return None
        if str(row["status"] or "").upper() in ("EXECUTED", "FAILED", "CANCELLED", "EXPIRED"):
            dup = dict(row)
            dup["already_acked"] = True
            return dup
        act_u = str(row["action"] or "").upper()
        requeued = False
        if ok:
            status = "EXECUTED"
        elif act_u in ("CLOSE", "UPDATE_SL", "PANIC_CLOSE_ALL") and is_transient_mt5_market_error(error_msg):
            # Never permanently drop a safety CLOSE / UPDATE_SL / PANIC_CLOSE_ALL due to Market Closed:
            # keep status='DISPATCHED' with refreshed dispatched_at so fetch_pending_mt5_commands retries every 120s
            # until Exness session opens (up to 24h) without hammering MT5 every 10s!
            status = "DISPATCHED"
            requeued = True
        else:
            status = "FAILED"
        if requeued:
            conn.execute(
                """
                UPDATE bot_mt5_commands
                SET status = 'DISPATCHED', dispatched_at = ?, error_msg = ?, updated_at = ?
                WHERE id = ? AND account_id = ?
                """,
                (now, str(error_msg or "")[:240], now, command_id, account_id),
            )
        else:
            conn.execute(
                """
                UPDATE bot_mt5_commands
                SET status = ?, fill_price = ?, fill_lots = ?, error_msg = ?, updated_at = ?
                WHERE id = ? AND account_id = ?
                """,
                (status, float(fill_price or 0.0), float(fill_lots or 0.0), str(error_msg or "")[:240], now, command_id, account_id),
            )
    out = dict(row)
    out["status"] = status
    out["requeued"] = requeued
    out["fill_price"] = float(fill_price or 0.0)
    out["fill_lots"] = float(fill_lots or 0.0)
    out["error_msg"] = str(error_msg or "")
    return out


def get_slippage_summary(user_id: str, days: int = 30) -> Dict[str, Any]:
    """Aggregates real execution slippage (bps) & Maker/Market fill mix over the last `days`."""
    init_bot_db()
    cutoff = (datetime.now(timezone.utc) - timedelta(days=max(1, int(days)))).strftime("%Y-%m-%dT%H:%M:%SZ")
    with db_conn() as conn:
        rows = conn.execute(
            """
            SELECT o.order_type, o.expected_price, o.slippage_bps, o.fee_usd
            FROM bot_orders o
            JOIN bot_accounts a ON a.id = o.account_id
            WHERE a.user_id = ? AND o.created_at >= ?
            """,
            (user_id, cutoff),
        ).fetchall()
    bps_vals: List[float] = []
    maker_cnt = 0
    market_cnt = 0
    total_fee = 0.0
    for r in rows:
        ot = str(r["order_type"] or "").upper()
        if "LIMIT" in ot:
            maker_cnt += 1
        elif ot == "MARKET":
            market_cnt += 1
        total_fee += float(r["fee_usd"] or 0.0)
        if float(r["expected_price"] or 0.0) > 0:
            bps_vals.append(float(r["slippage_bps"] or 0.0))
    return {
        "days": int(days),
        "samples_count": len(bps_vals),
        "avg_slippage_bps": round(sum(bps_vals) / len(bps_vals), 2) if bps_vals else 0.0,
        "max_slippage_bps": round(max(bps_vals), 2) if bps_vals else 0.0,
        "maker_count": maker_cnt,
        "market_count": market_cnt,
        "total_fee_usd": round(total_fee, 4),
    }


def record_equity_snapshot(
    account_id: str,
    equity_usd: float,
    peak_equity_usd: float,
    open_positions_count: int = 0,
    snap_date: Optional[str] = None,
    keep_days: int = 365,
) -> bool:
    """
    Upserts ONE compact daily equity snapshot per account (Free Tier friendly, <=365 rows/account).
    Skips SQL write completely when today's row already matches so read endpoints never trigger redundant Cloud Vault uploads!
    """
    init_bot_db()
    now_dt = datetime.now(timezone.utc)
    day_str = str(snap_date or now_dt.strftime("%Y-%m-%d"))[:10]
    eq = round(max(0.0, float(equity_usd or 0.0)), 2)
    pk = round(max(eq, float(peak_equity_usd or eq)), 2)
    open_cnt = int(open_positions_count or 0)
    dd_pct = round(((eq - pk) / pk) * 100.0, 2) if pk > 0 else 0.0
    cutoff_day = (now_dt - timedelta(days=max(30, int(keep_days)))).strftime("%Y-%m-%d")
    with db_conn() as conn:
        existing = conn.execute(
            """
            SELECT equity_usd, peak_equity_usd, open_positions_count
            FROM bot_equity_snapshots
            WHERE account_id = ? AND snap_date = ?
            """,
            (str(account_id), day_str),
        ).fetchone()
        if existing is not None:
            ex_eq = round(float(existing["equity_usd"] or 0.0), 2)
            ex_pk = round(float(existing["peak_equity_usd"] or 0.0), 2)
            ex_open = int(existing["open_positions_count"] or 0)
            if abs(ex_eq - eq) < 0.01 and ex_pk >= pk and ex_open == open_cnt:
                return False
        conn.execute(
            """
            INSERT INTO bot_equity_snapshots
                (account_id, snap_date, equity_usd, peak_equity_usd, dd_pct, open_positions_count, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(account_id, snap_date) DO UPDATE SET
                equity_usd = excluded.equity_usd,
                peak_equity_usd = MAX(bot_equity_snapshots.peak_equity_usd, excluded.peak_equity_usd),
                dd_pct = CASE
                    WHEN MAX(bot_equity_snapshots.peak_equity_usd, excluded.peak_equity_usd) > 0
                    THEN ROUND(((excluded.equity_usd - MAX(bot_equity_snapshots.peak_equity_usd, excluded.peak_equity_usd)) / MAX(bot_equity_snapshots.peak_equity_usd, excluded.peak_equity_usd)) * 100.0, 2)
                    ELSE 0.0
                END,
                open_positions_count = excluded.open_positions_count,
                updated_at = excluded.updated_at
            """,
            (str(account_id), day_str, eq, pk, dd_pct, open_cnt, _utc_iso()),
        )
        conn.execute(
            "DELETE FROM bot_equity_snapshots WHERE account_id = ? AND snap_date < ?",
            (str(account_id), cutoff_day),
        )
    return True


def list_equity_snapshots(
    user_id: str,
    days: int = 90,
    account_ids: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """Returns daily aggregated equity & drawdown series across the selected user accounts."""
    init_bot_db()
    safe_days = max(7, min(int(days or 90), 365))
    cutoff_day = (datetime.now(timezone.utc) - timedelta(days=safe_days)).strftime("%Y-%m-%d")
    if account_ids is not None and len(account_ids) == 0:
        return []
    with db_conn() as conn:
        if account_ids:
            placeholders = ",".join("?" for _ in account_ids)
            rows = conn.execute(
                f"""
                SELECT s.snap_date, s.account_id, s.equity_usd, s.peak_equity_usd, s.open_positions_count
                FROM bot_equity_snapshots s
                JOIN bot_accounts a ON a.id = s.account_id
                WHERE a.user_id = ? AND s.snap_date >= ? AND s.account_id IN ({placeholders})
                ORDER BY s.snap_date ASC
                """,
                [user_id, cutoff_day, *account_ids],
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT s.snap_date, s.account_id, s.equity_usd, s.peak_equity_usd, s.open_positions_count
                FROM bot_equity_snapshots s
                JOIN bot_accounts a ON a.id = s.account_id
                WHERE a.user_id = ? AND s.snap_date >= ?
                ORDER BY s.snap_date ASC
                """,
                (user_id, cutoff_day),
            ).fetchall()

    # Carry forward last known balance per account across dates present in the snapshot set
    dates = sorted({str(r["snap_date"]) for r in rows})
    by_date_acct: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for r in rows:
        d = str(r["snap_date"])
        by_date_acct.setdefault(d, {})[str(r["account_id"])] = {
            "equity_usd": float(r["equity_usd"] or 0.0),
            "peak_equity_usd": float(r["peak_equity_usd"] or r["equity_usd"] or 0.0),
            "open_positions_count": int(r["open_positions_count"] or 0),
        }

    latest_by_acct: Dict[str, Dict[str, Any]] = {}
    running_peak = 0.0
    points: List[Dict[str, Any]] = []
    for d in dates:
        for aid, vals in by_date_acct.get(d, {}).items():
            latest_by_acct[aid] = vals
        total_eq = round(sum(v["equity_usd"] for v in latest_by_acct.values()), 2)
        total_open = sum(v["open_positions_count"] for v in latest_by_acct.values())
        running_peak = max(running_peak, total_eq)
        dd_pct = round(((total_eq - running_peak) / running_peak) * 100.0, 2) if running_peak > 0 else 0.0
        points.append({
            "date": d,
            "equity_usd": total_eq,
            "peak_equity_usd": round(running_peak, 2),
            "dd_pct": dd_pct,
            "open_positions_count": total_open,
        })
    return points


# ---------------------------------------------------------------------------
# V3.6 VN Stock Holding Exit Assistant CRUD (Chandelier 2.0xATR + BE@+5% + T+2.5)
# ---------------------------------------------------------------------------

_VN_INDEX_BLACKLIST = {"VNINDEX", "VN30", "HNXINDEX", "HNX30", "UPCOMINDEX"}


def _norm_vn_chart_price(price: float) -> float:
    """Normalizes VND input (e.g. 27500 -> 27.50, 700 -> 0.70) to VNDIRECT chart scale (thousands VND)."""
    p = float(price or 0.0)
    if p >= 500.0:
        p = p / 1000.0
    return round(max(0.0, p), 3)


def list_vn_holdings(user_id: str, status: Optional[str] = None) -> List[Dict[str, Any]]:
    init_bot_db()
    st = str(status or "").upper().strip()
    with db_conn() as conn:
        if st in ("OPEN", "CLOSED"):
            rows = conn.execute(
                "SELECT * FROM vn_holdings WHERE user_id = ? AND status = ? ORDER BY created_at DESC",
                (user_id, st),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM vn_holdings WHERE user_id = ? ORDER BY CASE WHEN status='OPEN' THEN 0 ELSE 1 END, created_at DESC",
                (user_id,),
            ).fetchall()
    return [dict(r) for r in rows]


def get_vn_holding(holding_id: str, user_id: str) -> Optional[Dict[str, Any]]:
    init_bot_db()
    with db_conn() as conn:
        row = conn.execute(
            "SELECT * FROM vn_holdings WHERE id = ? AND user_id = ?",
            (holding_id, user_id),
        ).fetchone()
    return dict(row) if row else None


def create_vn_holding(
    user_id: str,
    symbol: str,
    entry_price: float,
    qty: float,
    buy_date: Optional[str] = None,
    sl_pct: float = 7.0,
    be_trigger_pct: float = 5.0,
    be_lock_pct: float = 0.5,
    trail_atr_mult: float = 2.0,
    note: str = "",
) -> Dict[str, Any]:
    init_bot_db()
    sym = str(symbol or "").upper().strip()
    if sym in _VN_INDEX_BLACKLIST:
        raise ValueError(f"{sym} là chỉ số thị trường, không phải mã cổ phiếu giao dịch.")
    ep = _norm_vn_chart_price(entry_price)
    if not sym or ep <= 0 or float(qty or 0) <= 0:
        raise ValueError("Mã cổ phiếu, giá vốn và khối lượng phải hợp lệ (> 0).")
    vn_today = (datetime.now(timezone.utc) + timedelta(hours=7)).strftime("%Y-%m-%d")
    bdate = str(buy_date or vn_today).strip()[:10]
    try:
        datetime.strptime(bdate, "%Y-%m-%d")
    except Exception:
        bdate = vn_today
    hid = str(uuid.uuid4())
    now = _utc_iso()
    with db_conn() as conn:
        conn.execute(
            """
            INSERT INTO vn_holdings (
                id, user_id, symbol, entry_price, qty, buy_date, peak_price, be_locked, be_alerted,
                sl_pct, be_trigger_pct, be_lock_pct, trail_atr_mult, status,
                exit_price, exit_date, exit_reason, note, last_alert_date, last_alert_type,
                created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?, ?, ?, 'OPEN', 0.0, '', '', ?, '', '', ?, ?)
            """,
            (
                hid, user_id, sym, ep, float(qty), bdate, ep,
                max(1.0, min(float(sl_pct or 7.0), 30.0)),
                max(1.0, min(float(be_trigger_pct or 5.0), 30.0)),
                max(0.0, min(float(be_lock_pct or 0.5), 10.0)),
                max(0.5, min(float(trail_atr_mult or 2.0), 6.0)),
                str(note or "").strip()[:240],
                now, now,
            ),
        )
    return get_vn_holding(hid, user_id) or {}


def update_vn_holding(
    holding_id: str,
    user_id: str,
    fields: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    init_bot_db()
    with _DB_LOCK:
        cur = get_vn_holding(holding_id, user_id)
        if not cur:
            return None
        updates: Dict[str, Any] = {}
        if "symbol" in fields and fields["symbol"]:
            sym_u = str(fields["symbol"]).upper().strip()
            if sym_u in _VN_INDEX_BLACKLIST:
                raise ValueError(f"{sym_u} là chỉ số thị trường, không phải mã cổ phiếu giao dịch.")
            updates["symbol"] = sym_u
        if "entry_price" in fields and fields["entry_price"] is not None:
            ep = _norm_vn_chart_price(float(fields["entry_price"]))
            if ep <= 0:
                raise ValueError("Giá mua phải lớn hơn 0.")
            updates["entry_price"] = ep
        if "qty" in fields and fields["qty"] is not None:
            q = float(fields["qty"])
            if q <= 0:
                raise ValueError("Số lượng phải lớn hơn 0.")
            updates["qty"] = q
        if "buy_date" in fields and fields["buy_date"]:
            bd = str(fields["buy_date"]).strip()[:10]
            try:
                datetime.strptime(bd, "%Y-%m-%d")
                updates["buy_date"] = bd
            except Exception:
                raise ValueError("Ngày mua không hợp lệ (định dạng YYYY-MM-DD).")
        if "exit_date" in fields and fields["exit_date"]:
            ed = str(fields["exit_date"]).strip()[:10]
            try:
                datetime.strptime(ed, "%Y-%m-%d")
                updates["exit_date"] = ed
            except Exception:
                raise ValueError("Ngày bán không hợp lệ (định dạng YYYY-MM-DD).")
        # Reset stale peak/BE/alert state if core position identity (symbol, entry_price, buy_date) was edited
        core_edited = (
            ("symbol" in updates and updates["symbol"] != cur.get("symbol"))
            or ("entry_price" in updates and abs(float(updates["entry_price"]) - float(cur.get("entry_price") or 0.0)) > 1e-6)
            or ("buy_date" in updates and updates["buy_date"] != cur.get("buy_date"))
        )
        if core_edited:
            if "peak_price" not in fields:
                updates["peak_price"] = float(updates.get("entry_price") or cur.get("entry_price") or 0.0)
            if "be_locked" not in fields:
                updates["be_locked"] = 0
            if "be_alerted" not in fields:
                updates["be_alerted"] = 0
            if "last_alert_date" not in fields:
                updates["last_alert_date"] = ""
            if "last_alert_type" not in fields:
                updates["last_alert_type"] = ""
        if "peak_price" in fields and fields["peak_price"] is not None:
            pk = _norm_vn_chart_price(float(fields["peak_price"]))
            if pk > 0:
                updates["peak_price"] = pk
        if "be_locked" in fields and fields["be_locked"] is not None:
            updates["be_locked"] = 1 if bool(fields["be_locked"]) else 0
        if "be_alerted" in fields and fields["be_alerted"] is not None:
            updates["be_alerted"] = 1 if bool(fields["be_alerted"]) else 0
        if "sl_pct" in fields and fields["sl_pct"] is not None:
            updates["sl_pct"] = max(1.0, min(float(fields["sl_pct"]), 30.0))
        if "be_trigger_pct" in fields and fields["be_trigger_pct"] is not None:
            updates["be_trigger_pct"] = max(1.0, min(float(fields["be_trigger_pct"]), 30.0))
        if "be_lock_pct" in fields and fields["be_lock_pct"] is not None:
            updates["be_lock_pct"] = max(0.0, min(float(fields["be_lock_pct"]), 10.0))
        if "trail_atr_mult" in fields and fields["trail_atr_mult"] is not None:
            updates["trail_atr_mult"] = max(0.5, min(float(fields["trail_atr_mult"]), 6.0))
        if "note" in fields and fields["note"] is not None:
            updates["note"] = str(fields["note"]).strip()[:240]
        if "status" in fields and str(fields["status"]).upper() in ("OPEN", "CLOSED"):
            st = str(fields["status"]).upper()
            updates["status"] = st
            if st == "CLOSED" and not fields.get("exit_date"):
                updates["exit_date"] = (datetime.now(timezone.utc) + timedelta(hours=7)).strftime("%Y-%m-%d")
        if "exit_price" in fields and fields["exit_price"] is not None:
            xp = _norm_vn_chart_price(float(fields["exit_price"]))
            if xp >= 0:
                updates["exit_price"] = xp
        if "exit_date" in fields and fields["exit_date"] is not None:
            updates["exit_date"] = str(fields["exit_date"]).strip()[:10]
        if "exit_reason" in fields and fields["exit_reason"] is not None:
            updates["exit_reason"] = str(fields["exit_reason"]).strip()[:120]
        if "last_alert_date" in fields and fields["last_alert_date"] is not None:
            updates["last_alert_date"] = str(fields["last_alert_date"]).strip()[:10]
        if "last_alert_type" in fields and fields["last_alert_type"] is not None:
            updates["last_alert_type"] = str(fields["last_alert_type"]).strip()[:60]

        if not updates:
            return cur
        updates["updated_at"] = _utc_iso()
        set_clause = ", ".join(f"{k} = ?" for k in updates.keys())
        with db_conn() as conn:
            conn.execute(
                f"UPDATE vn_holdings SET {set_clause} WHERE id = ? AND user_id = ?",
                (*updates.values(), holding_id, user_id),
            )
        return get_vn_holding(holding_id, user_id)


def delete_vn_holding(holding_id: str, user_id: str) -> bool:
    init_bot_db()
    with db_conn() as conn:
        cur = conn.execute(
            "DELETE FROM vn_holdings WHERE id = ? AND user_id = ?",
            (holding_id, user_id),
        )
        return int(cur.rowcount or 0) > 0
