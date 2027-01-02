"""
24/7 Automated Candle-Close & Position-Monitor Scheduler for VN Stock Pro Bot.
- Runs as a lightweight daemon thread on local Windows / VPS deployments
- On Vercel serverless (VERCEL=1), persists the Auto 24/7 ON/OFF state & run history inside
  SQLite + Supabase Cloud Vault so `/api/bot/cron-tick` (GitHub Actions every 30 min, mode=auto) respects
  the user's live toggle button in real time!
"""

from __future__ import annotations

import os
import threading
import time
from datetime import datetime, timezone
from typing import Any, Dict, Optional

_SCHED_LOCK = threading.Lock()
_SCHED_THREAD: Optional[threading.Thread] = None
_SCHED_STATE: Dict[str, Any] = {
    "enabled": True,
    "running": False,
    "last_run_at": "",
    "last_run_reason": "",
    "last_summary": None,
    "runs_count": 0,
    "last_4h_bucket": -1,
    "last_1h_bucket": -1,
    "last_us_open_date": "",
    "last_pos_check_ts": 0.0,
}


def _utc_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def get_scheduler_status() -> Dict[str, Any]:
    from bot_cloud_vault import is_cloud_vault_configured
    from bot_storage import get_auto_scan_config

    is_vercel = os.environ.get("VERCEL") == "1"
    cloud_ok = is_cloud_vault_configured()
    cron_secret_ok = len((os.environ.get("BOT_CRON_SECRET") or os.environ.get("CRON_SECRET") or "").strip()) >= 12

    try:
        persisted = get_auto_scan_config()
    except Exception:
        persisted = {"enabled": True, "last_run_at": "", "last_run_reason": "", "runs_count": 0}

    with _SCHED_LOCK:
        st = dict(_SCHED_STATE)

    enabled = bool(persisted.get("enabled", st.get("enabled", True)))
    local_running = bool(st.get("running", False))
    running = bool(cloud_ok) if is_vercel else local_running
    active = bool(enabled and running)
    last_run_at = persisted.get("last_run_at") or st.get("last_run_at") or ""
    last_run_reason = persisted.get("last_run_reason") or st.get("last_run_reason") or ""
    last_summary = persisted.get("last_summary") or st.get("last_summary")
    runs_count = max(int(persisted.get("runs_count", 0) or 0), int(st.get("runs_count", 0) or 0))
    seconds_since_last_run: Optional[int] = None
    if last_run_at:
        try:
            dt = datetime.strptime(str(last_run_at), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            seconds_since_last_run = max(0, int((datetime.now(timezone.utc) - dt).total_seconds()))
        except Exception:
            seconds_since_last_run = None

    return {
        "enabled": enabled,
        "running": running,
        "active": active,
        "is_vercel": is_vercel,
        "mode": "vercel_cloud_cron" if is_vercel else "local_daemon",
        "mode_label": "Vercel Cloud Cron (30 phút · Nến 4h/1D)" if is_vercel else "Local Daemon (nến 4h / 5 phút)",
        "cron_secret_configured": cron_secret_ok,
        "last_run_at": last_run_at,
        "last_run_reason": last_run_reason,
        "last_summary": last_summary,
        "seconds_since_last_run": seconds_since_last_run,
        "runs_count": runs_count,
    }


def set_scheduler_enabled(enabled: bool) -> Dict[str, Any]:
    from bot_storage import set_auto_scan_enabled

    set_auto_scan_enabled(bool(enabled))
    with _SCHED_LOCK:
        _SCHED_STATE["enabled"] = bool(enabled)
    return get_scheduler_status()


def _scheduler_loop() -> None:
    import bot_mt5_bridge
    from bot_engine import poll_telegram_commands_all_users, run_bot_cycle
    from bot_storage import count_users, db_conn, get_auto_scan_config, init_bot_db, record_auto_scan_run

    # Initial grace wait so server boots instantly
    time.sleep(10)

    while True:
        try:
            init_bot_db()
            # Always poll 2-way Telegram commands EVEN when auto-scan is paused (so /resume & /status always work!)
            if count_users() > 0:
                try:
                    poll_telegram_commands_all_users()
                except Exception:
                    pass
            persisted = get_auto_scan_config()
            with _SCHED_LOCK:
                is_enabled = bool(persisted.get("enabled", True))
                _SCHED_STATE["enabled"] = is_enabled
                last_4h_bucket = int(_SCHED_STATE["last_4h_bucket"])
                last_1h_bucket = int(_SCHED_STATE.get("last_1h_bucket", -1))
                last_us_open_date = str(_SCHED_STATE.get("last_us_open_date", ""))
                last_pos_ts = float(_SCHED_STATE["last_pos_check_ts"])

            if is_enabled and count_users() > 0:
                now_ts = time.time()
                today_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d")
                # Current 4h / 1h candle bucket (wait 60s past boundary so exchange candles finalize!)
                bucket_4h = int((now_ts - 60) // (4 * 3600))
                bucket_1h = int((now_ts - 60) // 3600)
                reason = ""
                us_open_fired = False
                if bucket_4h > last_4h_bucket:
                    reason = "4h/1D Candle Close Auto-Scan"
                elif bucket_1h > last_1h_bucket:
                    with db_conn() as conn:
                        h1_row = conn.execute("SELECT COUNT(*) AS cnt FROM bot_accounts WHERE timeframe = '1h' AND is_paused = 0 AND is_locked = 0").fetchone()
                        h1_cnt = int(h1_row["cnt"]) if h1_row else 0
                    if h1_cnt > 0:
                        reason = f"1h Candle Close Auto-Scan ({h1_cnt} acct)"
                if not reason and last_us_open_date != today_utc and bot_mt5_bridge.check_market_session_open("US_STOCK")[0]:
                    with db_conn() as conn:
                        us_row = conn.execute("SELECT COUNT(*) AS cnt FROM bot_accounts WHERE market = 'US_STOCK' AND is_paused = 0 AND is_locked = 0").fetchone()
                        us_cnt = int(us_row["cnt"]) if us_row else 0
                    if us_cnt > 0:
                        reason = f"US Market Open Auto-Scan ({us_cnt} acct)"
                        us_open_fired = True
                if not reason and (now_ts - last_pos_ts) >= 300.0:
                    with db_conn() as conn:
                        row = conn.execute("SELECT COUNT(*) AS cnt FROM bot_positions WHERE status = 'OPEN'").fetchone()
                        open_cnt = int(row["cnt"]) if row else 0
                    if open_cnt > 0:
                        reason = f"5-Min Open Position Monitor ({open_cnt} open)"

                if reason:
                    res = run_bot_cycle(user_id=None)
                    if not res.get("skipped"):
                        record_auto_scan_run(reason, res)
                        with _SCHED_LOCK:
                            _SCHED_STATE["last_run_at"] = _utc_iso()
                            _SCHED_STATE["last_run_reason"] = reason
                            _SCHED_STATE["last_summary"] = res
                            _SCHED_STATE["runs_count"] = int(_SCHED_STATE["runs_count"]) + 1
                            if bucket_4h > last_4h_bucket:
                                _SCHED_STATE["last_4h_bucket"] = bucket_4h
                            if bucket_1h > last_1h_bucket:
                                _SCHED_STATE["last_1h_bucket"] = bucket_1h
                            if us_open_fired or bot_mt5_bridge.check_market_session_open("US_STOCK")[0]:
                                _SCHED_STATE["last_us_open_date"] = today_utc
                            _SCHED_STATE["last_pos_check_ts"] = now_ts
        except Exception:
            # Never crash daemon loop
            pass

        time.sleep(45)


def start_bot_scheduler() -> None:
    global _SCHED_THREAD
    if os.environ.get("VERCEL") == "1" or os.environ.get("BOT_DISABLE_SCHEDULER") == "1":
        return
    with _SCHED_LOCK:
        if _SCHED_THREAD is not None and _SCHED_THREAD.is_alive():
            return
        _SCHED_STATE["running"] = True
        _SCHED_THREAD = threading.Thread(target=_scheduler_loop, name="vn-stock-bot-scheduler", daemon=True)
        _SCHED_THREAD.start()
