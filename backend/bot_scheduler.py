"""
24/7 Automated Candle-Close & Position-Monitor Scheduler for VN Stock Pro Bot.
- Runs as a lightweight daemon thread on local Windows / VPS deployments
- Auto-disabled on Vercel serverless (VERCEL=1) where persistent background threads are unsupported
- Triggers full signal scan right after every 4h candle close (00:01, 04:01, 08:01, 12:01, 16:01, 20:01 UTC)
  AND monitors OPEN positions every 5 minutes for Partial TP +2R, Breakeven SL, and Chandelier Trailing Stop!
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
    "last_pos_check_ts": 0.0,
}


def _utc_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def get_scheduler_status() -> Dict[str, Any]:
    with _SCHED_LOCK:
        return dict(_SCHED_STATE)


def set_scheduler_enabled(enabled: bool) -> Dict[str, Any]:
    with _SCHED_LOCK:
        _SCHED_STATE["enabled"] = bool(enabled)
        return dict(_SCHED_STATE)


def _scheduler_loop() -> None:
    from bot_engine import run_bot_cycle
    from bot_storage import count_users, db_conn, init_bot_db

    # Initial grace wait so server boots instantly
    time.sleep(10)

    while True:
        try:
            with _SCHED_LOCK:
                is_enabled = bool(_SCHED_STATE["enabled"])
                last_4h_bucket = int(_SCHED_STATE["last_4h_bucket"])
                last_pos_ts = float(_SCHED_STATE["last_pos_check_ts"])

            if is_enabled:
                init_bot_db()
                if count_users() > 0:
                    now_ts = time.time()
                    # Current 4h candle bucket (wait 60s past the 4h boundary so exchange candles finalize!)
                    bucket_4h = int((now_ts - 60) // (4 * 3600))
                    reason = ""
                    if bucket_4h > last_4h_bucket:
                        reason = "4h/1D Candle Close Auto-Scan"
                    elif (now_ts - last_pos_ts) >= 300.0:
                        # Check if there are any OPEN positions needing 5-min Trailing/Partial-TP monitoring
                        with db_conn() as conn:
                            row = conn.execute("SELECT COUNT(*) AS cnt FROM bot_positions WHERE status = 'OPEN'").fetchone()
                            open_cnt = int(row["cnt"]) if row else 0
                        if open_cnt > 0:
                            reason = f"5-Min Open Position Monitor ({open_cnt} open)"

                    if reason:
                        res = run_bot_cycle(user_id=None)
                        with _SCHED_LOCK:
                            _SCHED_STATE["last_run_at"] = _utc_iso()
                            _SCHED_STATE["last_run_reason"] = reason
                            _SCHED_STATE["last_summary"] = res
                            _SCHED_STATE["runs_count"] = int(_SCHED_STATE["runs_count"]) + 1
                            if bucket_4h > last_4h_bucket:
                                _SCHED_STATE["last_4h_bucket"] = bucket_4h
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
