"""
Independent Telegram Notification Channel for VN Stock Pro Bot.
Architectural guarantee:
- Runs independently of account Lock / Pause / Alert-Only / Exchange API key states.
- Even when an account is LOCKED or has ZERO exchange API keys, signals & security alerts
  are still delivered to the user's configured Telegram Chat ID.
- Strictly sends ONLY to the user's saved chat_id; never leaks secrets or raw API keys.
"""

from __future__ import annotations

import hashlib
import hmac
import html
import json
import re
import threading
import urllib.error
import urllib.request
from contextlib import contextmanager
from typing import Any, Dict, List, Optional, Tuple

from bot_storage import get_user_telegram_credentials


_TG_TOKEN_RE = re.compile(r"^\d{5,15}:[A-Za-z0-9_-]{20,100}$")
_TG_CHAT_RE = re.compile(r"^(-?\d{4,20}|@[A-Za-z0-9_]{4,64})$")
_DEFER_TLS = threading.local()


@contextmanager
def defer_telegram_notifications():
    """
    Buffers outgoing Telegram notifications on the current thread until the outer context
    exits cleanly (NO network wait inside a SQLite / Cloud Vault batch!).
    If an exception is raised (e.g. VaultOccConflictError), buffered alerts are discarded
    so retried transactions NEVER send duplicate Telegram messages.
    """
    depth = int(getattr(_DEFER_TLS, "depth", 0))
    if depth == 0:
        _DEFER_TLS.queue = []
    _DEFER_TLS.depth = depth + 1
    raised = False
    try:
        yield
    except Exception:
        raised = True
        raise
    finally:
        _DEFER_TLS.depth = max(0, int(getattr(_DEFER_TLS, "depth", 1)) - 1)
        if _DEFER_TLS.depth == 0:
            queued: List[Tuple[str, str, str, str]] = list(getattr(_DEFER_TLS, "queue", []) or [])
            _DEFER_TLS.queue = []
            if not raised and queued:
                for tok, cid, body_txt, pm in queued:
                    try:
                        send_telegram_raw(tok, cid, body_txt, parse_mode=pm)
                    except Exception:
                        pass


def _scrub_tg_secret(text: str, tok: str = "") -> str:
    s = str(text or "")
    if tok:
        s = s.replace(tok, "***")
    return re.sub(r"bot\d{5,15}:[A-Za-z0-9_-]{10,}", "bot***", s)


def send_telegram_raw(bot_token: str, chat_id: str, text: str, parse_mode: str = "HTML") -> Tuple[bool, str]:
    tok = (bot_token or "").strip()
    cid = (chat_id or "").strip()
    if not tok or not cid:
        return False, "Chưa cấu hình Telegram Bot Token hoặc Chat ID."
    if not _TG_TOKEN_RE.fullmatch(tok):
        return False, "Định dạng Telegram Bot Token không hợp lệ (phải có dạng 123456789:ABCdef...)."
    if not _TG_CHAT_RE.fullmatch(cid):
        return False, "Định dạng Telegram Chat ID không hợp lệ (chỉ gồm số nguyên hoặc @channel)."

    if int(getattr(_DEFER_TLS, "depth", 0)) > 0:
        q = getattr(_DEFER_TLS, "queue", None)
        if isinstance(q, list):
            q.append((tok, cid, text, parse_mode))
            return True, "deferred"

    url = f"https://api.telegram.org/bot{tok}/sendMessage"

    def _post(body_text: str, pm: Optional[str]) -> Tuple[bool, str, int]:
        body_obj: Dict[str, Any] = {
            "chat_id": cid,
            "text": body_text[:3900],
            "disable_web_page_preview": True,
        }
        if pm:
            body_obj["parse_mode"] = pm
        req = urllib.request.Request(
            url,
            data=json.dumps(body_obj).encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": "VNStockProBot/1.0"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=8) as resp:
                body = json.loads(resp.read().decode("utf-8", errors="ignore"))
                if body.get("ok"):
                    return True, "Đã gửi thông báo Telegram thành công.", 200
                return False, _scrub_tg_secret(str(body.get("description") or "Telegram API trả về lỗi."), tok), 400
        except urllib.error.HTTPError as e:
            try:
                err_body = e.read().decode("utf-8", errors="ignore")
                return False, _scrub_tg_secret(f"HTTP {e.code}: {err_body[:180]}", tok), e.code
            except Exception:
                return False, f"HTTP {e.code}", e.code
        except Exception as e:
            return False, _scrub_tg_secret(f"Không kết nối được Telegram API: {e}", tok), 0

    ok, msg, code = _post(text, parse_mode)
    # Fallback to plain text if Telegram rejects HTML entities so NO critical alert is ever dropped!
    if (not ok) and code == 400 and parse_mode and "parse entities" in msg.lower():
        plain = html.unescape(re.sub(r"<[^>]+>", "", text))
        ok2, msg2, _ = _post(plain, None)
        return ok2, msg2
    return ok, msg


def send_test_telegram(user_id: str, bot_token_override: Optional[str] = None, chat_id_override: Optional[str] = None) -> Tuple[bool, str]:
    creds = get_user_telegram_credentials(user_id)
    tok = (bot_token_override or "").strip() or creds["bot_token"]
    cid = (chat_id_override or "").strip() or creds["chat_id"]
    msg = (
        "<b>✅ VN Stock Pro — Bot Trade 2 Chiều</b>\n"
        "Kênh cảnh báo Telegram đã kết nối thành công!\n\n"
        "🛡 <i>Kênh thông báo chạy độc lập 24/7: vẫn gửi tín hiệu Long/Short & cảnh báo đăng nhập kể cả khi bạn Khóa ví hoặc đặt chế độ Alert-Only.</i>"
    )
    return send_telegram_raw(tok, cid, msg)


def _esc(val: Any) -> str:
    return html.escape(str(val if val is not None else ""), quote=False)


def notify_security_event(user_id: str, title: str, detail: str, ip_address: str = "") -> Tuple[bool, str]:
    creds = get_user_telegram_credentials(user_id)
    if not creds["notify_security"] or not creds["bot_token"] or not creds["chat_id"]:
        return False, "skipped"
    ip_line = f"\n🌐 IP: <code>{_esc(ip_address)}</code>" if ip_address else ""
    msg = f"<b>🛡 CẢNH BÁO BẢO MẬT BOT</b>\n<b>{_esc(title)}</b>\n{_esc(detail)}{ip_line}"
    return send_telegram_raw(creds["bot_token"], creds["chat_id"], msg)


def notify_signal(
    user_id: str,
    account_name: str,
    symbol: str,
    side: str,
    timeframe: str,
    htf_timeframe: str,
    price: float,
    stop_loss: float,
    hard_stop: float,
    take_profit: float,
    status_label: str,
    note: str = "",
    lot_hint: str = "",
) -> Tuple[bool, str]:
    creds = get_user_telegram_credentials(user_id)
    if not creds["notify_signals"] or not creds["bot_token"] or not creds["chat_id"]:
        return False, "skipped"
    arrow = "🟢 LONG ↑" if side.upper() == "LONG" else "🔴 SHORT ↓"
    tp_line = f"\n🎯 TP1: <code>{take_profit:,.4f}</code>" if take_profit > 0 else "\n🎯 TP: <i>Dời SL Hòa vốn (BE-Lock) + Nhồi Pyramid / Gồng Chandelier Trail / Tín hiệu thoát</i>"
    lot_line = f"\n📦 Khối lượng chuẩn: <b>{_esc(lot_hint)}</b>" if lot_hint else ""
    note_line = f"\n📝 {_esc(note)}" if note else ""
    sl_line = (
        f"🛑 SL đóng nến: <code>{stop_loss:,.4f}</code> | Hard SL: <code>{hard_stop:,.4f}</code>"
        if hard_stop > 0
        else f"🛑 SL đóng nến: <code>{stop_loss:,.4f}</code> (Chandelier / EOD Close)"
    )
    msg = (
        f"<b>📡 TÍN HIỆU BOT 2 CHIỀU · {arrow}</b>\n"
        f"📌 Mã: <b>{_esc(symbol)}</b> ({_esc(timeframe)} + HTF {_esc(htf_timeframe or 'None')})\n"
        f"💼 Tài khoản: <i>{_esc(account_name)}</i>\n"
        f"💰 Giá tín hiệu: <code>{price:,.4f}</code>"
        f"{lot_line}\n"
        f"{sl_line}"
        f"{tp_line}\n"
        f"⚙️ Trạng thái: <b>{_esc(status_label)}</b>{note_line}"
    )
    return send_telegram_raw(creds["bot_token"], creds["chat_id"], msg)


def notify_trade_execution(
    user_id: str,
    account_name: str,
    mode: str,
    action: str,
    symbol: str,
    side: str,
    price: float,
    qty: float,
    leverage: float,
    pnl_usd: Optional[float] = None,
    pnl_pct: Optional[float] = None,
    reason: str = "",
    lot_hint: str = "",
) -> Tuple[bool, str]:
    creds = get_user_telegram_credentials(user_id)
    if not creds["notify_trades"] or not creds["bot_token"] or not creds["chat_id"]:
        return False, "skipped"
    emoji = "⚡" if action == "OPEN" else ("✅" if (pnl_usd or 0) >= 0 else "🛑")
    pnl_line = ""
    if pnl_usd is not None:
        sign = "+" if pnl_usd >= 0 else ""
        pct_str = f" ({sign}{pnl_pct:.2f}%)" if pnl_pct is not None else ""
        pnl_line = f"\n💵 PnL thực nhận: <b>{sign}${pnl_usd:,.2f}{pct_str}</b>"
    reason_line = f"\n📌 Lý do: {_esc(reason)}" if reason else ""
    kl_text = _esc(lot_hint) if lot_hint else f"{qty:,.5f}"
    msg = (
        f"<b>{emoji} [{_esc(mode)}] {_esc(action)} {_esc(side)} · {_esc(symbol)}</b>\n"
        f"💼 Tài khoản: <i>{_esc(account_name)}</i> (x{leverage:g})\n"
        f"💰 Giá khớp: <code>{price:,.4f}</code> · KL: <code>{kl_text}</code>"
        f"{pnl_line}{reason_line}"
    )
    return send_telegram_raw(creds["bot_token"], creds["chat_id"], msg)


def notify_daily_digest(user_id: str, date_label: str, body_lines: list[str]) -> Tuple[bool, str]:
    creds = get_user_telegram_credentials(user_id)
    if (not creds["notify_trades"] and not creds["notify_signals"]) or not creds["bot_token"] or not creds["chat_id"]:
        return False, "skipped"
    safe_body = "\n".join(_esc(line) for line in body_lines)
    msg = (
        f"<b>☀️ BÁO CÁO NGÀY BOT 2 CHIỀU · {_esc(date_label)}</b>\n"
        f"{safe_body}"
    )
    return send_telegram_raw(creds["bot_token"], creds["chat_id"], msg)


def derive_webhook_secret(bot_token: str) -> str:
    """Derives a deterministic Telegram-safe secret token (1-256 chars, [A-Za-z0-9_-]) from bot_token."""
    tok = (bot_token or "").strip()
    if not tok:
        return ""
    return hmac.new(
        b"vn_stock_bot_tg_webhook_v1",
        tok.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()[:48]


def fetch_telegram_updates(
    bot_token: str,
    offset: int = 0,
    limit: int = 20,
) -> Tuple[bool, List[Dict[str, Any]], str]:
    """
    Non-blocking getUpdates(timeout=0) poll for 2-way Telegram commands.
    Gracefully reports 'webhook_active' on HTTP 409 Conflict when a webhook is configured.
    """
    tok = (bot_token or "").strip()
    if not tok or not _TG_TOKEN_RE.fullmatch(tok):
        return False, [], "invalid_token"
    url = f"https://api.telegram.org/bot{tok}/getUpdates"
    payload = {
        "offset": max(0, int(offset)),
        "limit": max(1, min(int(limit), 50)),
        "timeout": 0,
        "allowed_updates": ["message"],
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "VNStockProBot/1.0"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=6) as resp:
            body = json.loads(resp.read().decode("utf-8", errors="ignore"))
            if body.get("ok"):
                return True, list(body.get("result") or []), "ok"
            return False, [], _scrub_tg_secret(str(body.get("description") or "error"), tok)
    except urllib.error.HTTPError as e:
        if e.code == 409:
            return False, [], "webhook_active"
        try:
            err_body = e.read().decode("utf-8", errors="ignore")
            return False, [], _scrub_tg_secret(f"HTTP {e.code}: {err_body[:140]}", tok)
        except Exception:
            return False, [], f"HTTP {e.code}"
    except Exception as e:
        return False, [], _scrub_tg_secret(str(e), tok)


def set_telegram_webhook(bot_token: str, webhook_url: str, secret_token: str = "") -> Tuple[bool, str]:
    tok = (bot_token or "").strip()
    if not tok or not _TG_TOKEN_RE.fullmatch(tok):
        return False, "Bot Token không hợp lệ."
    wurl = (webhook_url or "").strip()
    if not wurl.startswith("https://"):
        return False, "Telegram Webhook bắt buộc dùng địa chỉ HTTPS công khai."
    payload: Dict[str, Any] = {
        "url": wurl,
        "allowed_updates": ["message"],
        "drop_pending_updates": False,
    }
    if secret_token:
        payload["secret_token"] = secret_token
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{tok}/setWebhook",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "VNStockProBot/1.0"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            body = json.loads(resp.read().decode("utf-8", errors="ignore"))
            if body.get("ok"):
                return True, "Đã bật Telegram Webhook 2 chiều tức thì thành công!"
            return False, _scrub_tg_secret(str(body.get("description") or "Không bật được Webhook."), tok)
    except Exception as e:
        return False, _scrub_tg_secret(f"Lỗi gọi Telegram setWebhook: {e}", tok)


def delete_telegram_webhook(bot_token: str) -> Tuple[bool, str]:
    tok = (bot_token or "").strip()
    if not tok or not _TG_TOKEN_RE.fullmatch(tok):
        return False, "Bot Token không hợp lệ."
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{tok}/deleteWebhook",
        data=json.dumps({"drop_pending_updates": False}).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "VNStockProBot/1.0"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            body = json.loads(resp.read().decode("utf-8", errors="ignore"))
            if body.get("ok"):
                return True, "Đã tắt Webhook (chuyển sang chế độ tự động polling 2 chiều mỗi chu kỳ)."
            return False, _scrub_tg_secret(str(body.get("description") or "Không tắt được Webhook."), tok)
    except Exception as e:
        return False, _scrub_tg_secret(f"Lỗi gọi Telegram deleteWebhook: {e}", tok)
