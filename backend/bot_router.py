"""
FastAPI Router for Zero-Trust Multi-Account 2-Way Auto-Trading Bot (/api/bot/*).
Security Architecture:
- Separate Auth (Email + Password + Optional/Recommended TOTP 2FA Google Authenticator)
- Brute-force IP rate-limiting + instant Telegram alerts on suspicious login attempts
- Write-Only AES-256-GCM Encrypted API Key Vault (NEVER returns plaintext secrets in any endpoint)
- 2-step PIN / TOTP confirmation for destructive or high-risk actions (PANIC CLOSE ALL, LIVE mode)
- Immutable Audit Logs for every login, config change, key update, lock toggle, and trade
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple
from datetime import datetime, timezone
import hmac
import os
import secrets
import threading
import time

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field

from bot_engine import (
    REBALANCE_PROFILES,
    SIZING_PROFILES,
    STRATEGY_CATALOG,
    build_equity_curve,
    build_live_analytics,
    check_and_alert_cron_gap,
    check_and_alert_cron_stale,
    close_position_manual,
    compute_rebalance_plan,
    evaluate_vn_holdings,
    handle_telegram_command,
    maybe_send_vn_holdings_eod_alert,
    panic_close_accounts,
    poll_telegram_commands_all_users,
    reconcile_binance_account,
    reconcile_mt5_heartbeat,
    record_user_equity_snapshots,
    run_bot_cycle,
    set_user_rebalance_profile,
)
from bot_binance import ensure_one_way_mode, test_binance_connection
from bot_mt5_bridge import (
    generate_mt5_bridge_token,
    generate_mt5_ea_source,
    get_mt5_contract_spec,
    hash_mt5_token,
    normalize_mt5_symbol,
)
from bot_cloud_vault import (
    check_cloud_vault_ready_for_register,
    get_storage_status,
    is_cloud_vault_configured,
    pull_vault_if_needed,
    push_vault_snapshot,
)
from bot_mailer import is_gmail_recovery_configured, send_password_reset_otp_email
from bot_scheduler import get_scheduler_status, set_scheduler_enabled
from bot_security import (
    build_otpauth_uri,
    check_cooldown,
    check_login_rate_limit,
    clear_login_failures,
    create_session_token,
    generate_totp_secret,
    hash_password,
    hash_pin,
    mark_cooldown,
    record_login_failure,
    register_rate_limit_store,
    validate_password_strength,
    verify_password,
    verify_pin,
    verify_session_token,
    verify_totp_with_step,
)
from bot_storage import (
    ack_mt5_command,
    adjust_account_balance,
    anchor_mt5_position_fill,
    anchor_mt5_pyramid_fill,
    append_audit_log,
    attach_saved_key_to_account,
    cancel_rejected_mt5_open_position,
    rollback_rejected_mt5_partial_close,
    rollback_rejected_mt5_pyramid,
    count_users,
    create_account,
    create_password_reset_otp,
    create_session,
    create_user,
    create_vn_holding,
    db_conn,
    delete_account,
    delete_account_credentials,
    delete_saved_key,
    delete_vn_holding,
    fetch_pending_mt5_commands,
    get_account,
    get_account_by_mt5_token_hash,
    get_active_password_reset,
    get_auto_scan_config,
    get_db_path,
    get_runtime_setting,
    get_saved_key_meta,
    get_slippage_summary,
    get_user_by_email,
    get_user_by_id,
    get_user_telegram_credentials,
    get_user_totp_secret,
    get_vn_holding,
    init_bot_db,
    is_transient_mt5_market_error,
    list_accounts,
    list_audit_logs,
    list_mt5_bar_counts,
    list_orders,
    list_positions,
    list_saved_keys,
    list_sessions,
    list_signals,
    list_vn_holdings,
    record_auto_scan_run,
    record_password_reset_attempt,
    release_bar_lock_for_retry,
    revoke_all_sessions,
    revoke_mt5_bridge_token,
    revoke_other_sessions,
    revoke_session,
    run_vault_atomic,
    save_account_credentials,
    save_mt5_bridge_token,
    set_runtime_setting,
    should_log_auto_cron_audit,
    update_account,
    update_user_password,
    update_user_pin,
    update_user_telegram,
    update_user_totp,
    update_vn_holding,
    upsert_mt5_bars,
    upsert_mt5_quotes,
    validate_session,
    vault_batch,
    VaultOccConflictError,
)
from bot_telegram import (
    defer_telegram_notifications,
    delete_telegram_webhook,
    derive_webhook_secret,
    notify_security_event,
    send_telegram_raw,
    send_test_telegram,
    set_telegram_webhook,
)

register_rate_limit_store(get_runtime_setting, set_runtime_setting)

bot_router = APIRouter(prefix="/bot", tags=["Auto-Trading Bot"])


# ---------------------------------------------------------------------------
# Request Schemas
# ---------------------------------------------------------------------------

class RegisterRequest(BaseModel):
    email: str = Field(..., min_length=4, max_length=120)
    password: str = Field(..., min_length=8, max_length=128)
    action_pin: Optional[str] = Field(default=None, description="Optional 6-digit PIN for Panic Close")


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=4, max_length=120)
    password: str = Field(..., min_length=1, max_length=128)
    totp_code: Optional[str] = Field(default=None)


class TotpVerifyRequest(BaseModel):
    code: str = Field(..., min_length=6, max_length=8)


class PinUpdateRequest(BaseModel):
    current_password: str = Field(..., min_length=1)
    new_pin: str = Field(..., min_length=4, max_length=8)


class ForgotPasswordRequest(BaseModel):
    email: str = Field(..., min_length=4, max_length=120)
    channel: str = Field(default="gmail", description="gmail | telegram")


class ResetPasswordRequest(BaseModel):
    email: str = Field(..., min_length=4, max_length=120)
    otp_code: str = Field(..., min_length=6, max_length=8)
    new_password: str = Field(..., min_length=8, max_length=128)
    totp_code: Optional[str] = Field(default=None)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=8, max_length=128)


class AccountCreateRequest(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    name: str = Field(..., min_length=2, max_length=80)
    exchange: str = Field(default="FOREX_CFD")
    mode: str = Field(default="PAPER")
    strategy: str = Field(default="bot_gold_4h1d_keltner")
    direction: str = Field(default="BOTH")
    capital_usd: float = Field(default=7500.0, ge=10.0, le=10_000_000.0)
    sync_exchange_balance: bool = Field(default=True)
    leverage: float = Field(default=8.0, ge=1.0, le=10.0)
    risk_per_trade_pct: float = Field(default=2.5, ge=0.25, le=10.0)
    max_slots: int = Field(default=2, ge=1, le=15)
    max_same_dir_slots: int = Field(default=2, ge=1, le=15)
    cooldown_bars: int = Field(default=2, ge=0, le=20)
    spike_guard_atr: float = Field(default=0.0, ge=0.0, le=10.0)
    entry_style: str = Field(default="LIMIT_RETEST_CLOSE")
    use_partial_tp_runner: bool = Field(default=True)
    order_type: str = Field(default="LIMIT_MAKER")
    max_funding_rate_8h: float = Field(default=0.0005, ge=0.0, le=0.01)
    daily_max_loss_pct: float = Field(default=6.0, ge=1.0, le=50.0)
    max_dd_pct: float = Field(default=25.0, ge=3.0, le=60.0)
    symbol_blacklist: List[str] = Field(default_factory=list)
    custom_symbols: List[str] = Field(default_factory=list)
    saved_key_id: Optional[str] = Field(default=None, description="Optional reusable encrypted saved key to attach immediately")
    confirm_code: Optional[str] = Field(default=None, description="PIN or TOTP required when attaching a saved key")


class AccountUpdateRequest(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    name: Optional[str] = Field(default=None, min_length=2, max_length=80)
    exchange: Optional[str] = None
    mode: Optional[str] = None
    strategy: Optional[str] = None
    direction: Optional[str] = None
    capital_usd: Optional[float] = Field(default=None, ge=10.0, le=10_000_000.0)
    leverage: Optional[float] = Field(default=None, ge=1.0, le=10.0)
    risk_per_trade_pct: Optional[float] = Field(default=None, ge=0.25, le=10.0)
    max_slots: Optional[int] = Field(default=None, ge=1, le=15)
    max_same_dir_slots: Optional[int] = Field(default=None, ge=1, le=15)
    cooldown_bars: Optional[int] = Field(default=None, ge=0, le=20)
    spike_guard_atr: Optional[float] = Field(default=None, ge=0.0, le=10.0)
    entry_style: Optional[str] = None
    use_partial_tp_runner: Optional[bool] = None
    sync_exchange_balance: Optional[bool] = None
    order_type: Optional[str] = None
    max_funding_rate_8h: Optional[float] = Field(default=None, ge=0.0, le=0.01)
    daily_max_loss_pct: Optional[float] = Field(default=None, ge=1.0, le=50.0)
    max_dd_pct: Optional[float] = Field(default=None, ge=3.0, le=60.0)
    is_locked: Optional[bool] = None
    is_paused: Optional[bool] = None
    circuit_breaker_reason: Optional[str] = None
    symbol_blacklist: Optional[List[str]] = None
    custom_symbols: Optional[List[str]] = None
    confirm_code: Optional[str] = Field(default=None, description="PIN or TOTP when switching to LIVE")


class CredentialsRequest(BaseModel):
    api_key: str = Field(..., min_length=6, max_length=256)
    api_secret: str = Field(..., min_length=6, max_length=4096)
    passphrase: str = Field(default="", max_length=128)
    key_label: str = Field(default="", max_length=80)
    permissions_note: str = Field(default="Trade-Only (No Withdraw)", max_length=120)
    confirm_code: Optional[str] = Field(default=None)


class ReuseSavedKeyRequest(BaseModel):
    saved_key_id: str = Field(..., min_length=8, max_length=80)
    key_label: Optional[str] = Field(default=None, max_length=80)
    permissions_note: Optional[str] = Field(default=None, max_length=120)
    confirm_code: Optional[str] = Field(default=None)


class DeleteSavedKeyRequest(BaseModel):
    confirm_code: Optional[str] = Field(default=None)


class ToggleLockRequest(BaseModel):
    confirm_code: Optional[str] = Field(default=None)


class BalanceAdjustRequest(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    action: str = Field(..., description="DEPOSIT | WITHDRAWAL | SET_BALANCE")
    amount_usd: float = Field(..., gt=0.0, le=10_000_000.0)
    note: Optional[str] = Field(default="")
    confirm_code: Optional[str] = Field(default=None)


class AutoAllocateRequest(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    zone: str = Field(default="TEST", description="TEST | LIVE")
    allocation_mode: str = Field(default="SYNCED_PER_EXCHANGE", description="SYNCED_PER_EXCHANGE | CUSTOM_TOTAL")
    total_capital_usd: Optional[float] = Field(default=None, ge=0.0, le=10_000_000.0)
    exness_total_usd: Optional[float] = Field(default=None, ge=0.0, le=10_000_000.0)
    binance_total_usd: Optional[float] = Field(default=None, ge=0.0, le=10_000_000.0)
    sync_first: bool = Field(default=True)
    apply_changes: bool = Field(default=False)
    confirm_code: Optional[str] = Field(default=None)


class RebalanceProfileRequest(BaseModel):
    profile: str = Field(..., min_length=3, max_length=40)


class ApplySizingProfileRequest(BaseModel):
    profile: str = Field(default="V31_STANDARD", min_length=3, max_length=40)
    zone: str = Field(default="LIVE", description="LIVE | TEST | ALL")
    rename_to_standard: bool = Field(default=True, description="Rename wallets to clean V3.1 standard titles")
    confirm_code: Optional[str] = Field(default=None, description="PIN or TOTP required when updating LIVE accounts")


class Mt5TokenRequest(BaseModel):
    confirm_code: Optional[str] = Field(default=None)


class Mt5HeartbeatRequest(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    broker: str = Field(default="")
    login: int = Field(default=0)
    is_demo: bool = Field(default=True)
    balance: float = Field(default=0.0)
    equity: float = Field(default=0.0)
    free_margin: float = Field(default=0.0)
    profit: float = Field(default=0.0)
    server_time_offset_sec: int = Field(default=0)
    positions: List[Dict[str, Any]] = Field(default_factory=list)
    quotes: List[Dict[str, Any]] = Field(default_factory=list)
    bars: List[Dict[str, Any]] = Field(default_factory=list)


class Mt5AckRequest(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    command_id: str = Field(..., min_length=4)
    ok: bool = Field(default=True)
    fill_price: float = Field(default=0.0)
    fill_lots: float = Field(default=0.0)
    actual_sl: float = Field(default=0.0)
    actual_tp: float = Field(default=0.0)
    error: str = Field(default="")


class PanicCloseRequest(BaseModel):
    account_id: Optional[str] = None
    confirm_code: Optional[str] = Field(default=None, description="PIN or TOTP code if configured")
    confirm_text: Optional[str] = Field(default=None, description="Must be PANIC if PIN/TOTP not set")


class TelegramConfigRequest(BaseModel):
    bot_token: Optional[str] = None
    chat_id: Optional[str] = None
    notify_security: Optional[bool] = None
    notify_signals: Optional[bool] = None
    notify_trades: Optional[bool] = None
    confirm_code: Optional[str] = None


class TelegramTestRequest(BaseModel):
    bot_token: Optional[str] = None
    chat_id: Optional[str] = None


# ---------------------------------------------------------------------------
# Auth Helpers
# ---------------------------------------------------------------------------

def _client_ip(request: Request) -> str:
    if os.environ.get("VERCEL") == "1":
        vxff = request.headers.get("x-vercel-forwarded-for") or ""
        if vxff:
            return vxff.split(",")[0].strip()
    if os.environ.get("TRUST_PROXY_HEADERS", "").strip() == "1":
        x_real = (request.headers.get("x-real-ip") or "").strip()
        if x_real:
            return x_real
        xff = request.headers.get("x-forwarded-for") or ""
        if xff:
            return xff.split(",")[0].strip()
    if request.client and request.client.host:
        return request.client.host
    vxff_fallback = request.headers.get("x-vercel-forwarded-for") or ""
    if vxff_fallback:
        return vxff_fallback.split(",")[0].strip()
    return "local"


def _check_and_mark_totp_step(user_id: str, purpose: str, matched_step: int) -> bool:
    """Blocks reusing the exact same 30s TOTP code within the same auth purpose."""
    key = f"totp_last_step:{user_id}:{purpose}"
    raw_last = get_runtime_setting(key, "")
    if raw_last:
        try:
            if int(raw_last) >= int(matched_step):
                return False
        except Exception:
            pass
    set_runtime_setting(key, str(int(matched_step)))
    return True


def _sanitize_user(user: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": user["id"],
        "email": user["email"],
        "totp_enabled": bool(user.get("totp_enabled")),
        "pin_configured": bool(user.get("pin_hash")),
        "telegram": {
            "configured": bool(user.get("telegram_bot_token_enc") and user.get("telegram_chat_id")),
            "bot_token_mask": user.get("telegram_bot_token_mask") or "",
            "chat_id": user.get("telegram_chat_id") or "",
            "notify_security": bool(user.get("telegram_notify_security", 1)),
            "notify_signals": bool(user.get("telegram_notify_signals", 1)),
            "notify_trades": bool(user.get("telegram_notify_trades", 1)),
        },
        "created_at": user.get("created_at"),
    }


def _require_auth(
    authorization: Optional[str] = Header(default=None),
) -> Dict[str, Any]:
    init_bot_db()
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Phiên đăng nhập Bot chưa được xác thực.")
    token = authorization.split(" ", 1)[1].strip()
    payload = verify_session_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Phiên đăng nhập Bot đã hết hạn hoặc không hợp lệ.")
    sess = validate_session(payload["sid"], payload["uid"])
    if not sess:
        raise HTTPException(status_code=401, detail="Phiên đăng nhập Bot đã bị thu hồi.")
    user = get_user_by_id(payload["uid"])
    if not user:
        raise HTTPException(status_code=401, detail="Tài khoản Bot không tồn tại.")
    return {"user": user, "session": sess}


def _get_account_or_404(account_id: str, user_id: str) -> Dict[str, Any]:
    """Looks up account and forces a Cloud Vault pull on cache miss (fixes multi-lambda Vercel races)."""
    acct = get_account(account_id, user_id)
    if not acct:
        pull_vault_if_needed(get_db_path(), force=True)
        acct = get_account(account_id, user_id)
    if not acct:
        raise HTTPException(status_code=404, detail="Không tìm thấy tài khoản Bot.")
    return acct


@bot_router.get("/crypto/ed25519-keypair")
def bot_generate_ed25519_keypair(ctx: Dict[str, Any] = Depends(_require_auth)):
    """Generates a fresh Ed25519 keypair for Binance Self-generated API keys (allows Futures without static IP)."""
    from cryptography.hazmat.primitives.asymmetric import ed25519
    from cryptography.hazmat.primitives import serialization

    priv = ed25519.Ed25519PrivateKey.generate()
    priv_pem = priv.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("ascii")
    pub_pem = priv.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("ascii")
    return {"public_key_pem": pub_pem.strip(), "private_key_pem": priv_pem.strip()}


def _verify_sensitive_action(
    user: Dict[str, Any],
    confirm_code: Optional[str],
    confirm_text: Optional[str] = None,
    require_secret_configured: bool = False,
    ip_address: str = "",
    action_label: str = "thao tác nhạy cảm",
) -> None:
    """
    Requires valid TOTP or 6-digit PIN if either is configured.
    Enforces persistent brute-force lockout (5 attempts -> 15 min) + Telegram alert
    + TOTP replay protection.
    When `require_secret_configured=True` (e.g. enabling LIVE real-money trading),
    HARD-BLOCKS if user has neither 2FA nor PIN set up!
    """
    code = (confirm_code or "").strip()
    has_totp = bool(user.get("totp_enabled"))
    has_pin = bool(user.get("pin_hash"))

    if require_secret_configured and not (has_totp or has_pin):
        raise HTTPException(
            status_code=403,
            detail="Bắt buộc phải bật 2FA (Google Authenticator) hoặc đặt Mã PIN bảo vệ trước khi kích hoạt chế độ TIỀN THẬT (LIVE)!",
        )

    if has_totp or has_pin:
        rate_key = f"sensitive::{user['id']}"
        allowed, retry_after = check_login_rate_limit(rate_key)
        if not allowed:
            raise HTTPException(
                status_code=429,
                detail=f"Tạm khóa xác nhận bảo mật do nhập sai PIN/2FA quá nhiều lần. Vui lòng thử lại sau {retry_after} giây.",
            )
        if not code:
            raise HTTPException(status_code=403, detail="Hành động nhạy cảm yêu cầu nhập mã PIN hoặc mã 2FA (Google Authenticator).")
        pin_ok = has_pin and verify_pin(code, user.get("pin_hash"))
        totp_ok = False
        totp_step = -1
        if has_totp:
            totp_ok, totp_step = verify_totp_with_step(get_user_totp_secret(user), code)
        if totp_ok and not _check_and_mark_totp_step(user["id"], "action", totp_step):
            raise HTTPException(
                status_code=403,
                detail="Mã 2FA này vừa được sử dụng — hãy chờ mã 6 số mới (đổi mỗi 30 giây) rồi thử lại.",
            )
        if not (pin_ok or totp_ok):
            attempts, newly_locked, _ = record_login_failure(rate_key)
            append_audit_log(
                user_id=user["id"],
                event_type="SECURITY_CONFIRM_FAILED",
                severity="CRITICAL" if newly_locked else "WARN",
                ip_address=ip_address,
                summary=(
                    f"Nhập sai mã PIN/2FA lần {attempts}/5 khi thực hiện '{action_label}'."
                    + (" ĐÃ TẠM KHÓA 15 PHÚT!" if newly_locked else "")
                ),
            )
            if newly_locked or attempts >= 3:
                notify_security_event(
                    user["id"],
                    "🚨 Nhập sai mã PIN/2FA nhiều lần" + (" (ĐÃ KHÓA 15 PHÚT)" if newly_locked else ""),
                    f"Hành động: {action_label}\nSai mã xác nhận lần {attempts}/5.",
                    ip_address=ip_address,
                )
            if newly_locked:
                raise HTTPException(
                    status_code=429,
                    detail="Nhập sai mã PIN/2FA quá 5 lần — đã tạm khóa thao tác nhạy cảm trong 15 phút!",
                )
            raise HTTPException(status_code=403, detail=f"Mã PIN hoặc mã 2FA không chính xác (sai {attempts}/5 lần).")
        clear_login_failures(rate_key)
        return

    if confirm_text is not None and confirm_text.strip().upper() not in ("PANIC", "CONFIRM", "YES"):
        raise HTTPException(status_code=403, detail="Vui lòng xác nhận hành động.")


def _validate_strategy_leverage(strategy_id: str, leverage: float) -> None:
    strat = STRATEGY_CATALOG.get(strategy_id)
    if not strat:
        raise HTTPException(status_code=400, detail=f"Chiến lược '{strategy_id}' không hợp lệ.")
    hard_max = float(strat["hard_max_leverage"])
    if leverage > hard_max:
        raise HTTPException(
            status_code=400,
            detail=f"Đòn bẩy x{leverage:g} vượt giới hạn an toàn tối đa (x{hard_max:g}) cho {strat['name']}.",
        )


# ---------------------------------------------------------------------------
# 1. Authentication, 2FA TOTP, PIN & Sessions
# ---------------------------------------------------------------------------

@bot_router.get("/auth/status")
def bot_auth_status():
    init_bot_db()
    return {
        "initialized": count_users() > 0,
        "strategies": [s for s in STRATEGY_CATALOG.values() if not s.get("deprecated")],
        "storage": get_storage_status(),
        "gmail_recovery_configured": is_gmail_recovery_configured(),
    }


@bot_router.post("/auth/register")
def bot_register(req: RegisterRequest, request: Request):
    init_bot_db()
    if count_users() > 0:
        raise HTTPException(status_code=409, detail="Hệ thống Bot đã có tài khoản quản trị. Vui lòng đăng nhập.")
    # FAIL-CLOSED Cloud Vault check: NEVER allow registering a brand-new admin during a Supabase outage or cold-start race!
    cv_ok, cv_status, cv_msg = check_cloud_vault_ready_for_register()
    if not cv_ok:
        raise HTTPException(status_code=cv_status, detail=cv_msg)
    pwd_err = validate_password_strength(req.password)
    if pwd_err:
        raise HTTPException(status_code=400, detail=pwd_err)
    if "@" not in req.email or "." not in req.email:
        raise HTTPException(status_code=400, detail="Địa chỉ email không hợp lệ.")

    totp_secret = generate_totp_secret()
    user = create_user(req.email, hash_password(req.password), totp_secret)
    if req.action_pin and req.action_pin.strip().isdigit() and 4 <= len(req.action_pin.strip()) <= 8:
        update_user_pin(user["id"], hash_pin(req.action_pin.strip()))
        user = get_user_by_id(user["id"])

    ip = _client_ip(request)
    ua = request.headers.get("user-agent", "")
    token, exp = create_session_token(user["id"], "pending", ttl_seconds=3600)
    sid = create_session(user["id"], ip, ua, exp)
    token, exp = create_session_token(user["id"], sid, ttl_seconds=3600)

    append_audit_log(
        user_id=user["id"],
        event_type="AUTH_REGISTER",
        severity="INFO",
        ip_address=ip,
        summary=f"Khởi tạo tài khoản quản trị Bot ({user['email']}) + tạo sẵn 2 ví Paper chuẩn.",
    )
    return {
        "token": token,
        "expires_at": exp,
        "user": _sanitize_user(user),
        "totp_setup": {
            "secret": totp_secret,
            "otpauth_uri": build_otpauth_uri(user["email"], totp_secret),
        },
    }


@bot_router.post("/auth/login")
def bot_login(req: LoginRequest, request: Request):
    init_bot_db()
    ip = _client_ip(request)
    email_lower = req.email.strip().lower()
    rate_key = f"{ip}::{email_lower}"
    acct_rate_key = f"login_acct::{email_lower}"
    allowed, retry_after = check_login_rate_limit(rate_key)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail=f"Tạm khóa đăng nhập do nhập sai quá nhiều lần. Vui lòng thử lại sau {retry_after} giây.",
        )
    acct_allowed, acct_retry = check_login_rate_limit(acct_rate_key)
    if not acct_allowed:
        raise HTTPException(
            status_code=429,
            detail=f"Tài khoản đang tạm khóa chống dò mật khẩu đa IP. Vui lòng thử lại sau {acct_retry} giây.",
        )

    user = get_user_by_email(req.email)
    if not user or not verify_password(req.password, user["password_hash"]):
        attempts, newly_locked, lock_sec = record_login_failure(rate_key)
        _, acct_locked, _ = record_login_failure(acct_rate_key, max_attempts=10)
        any_locked = newly_locked or acct_locked
        if user:
            append_audit_log(
                user_id=user["id"],
                event_type="AUTH_LOGIN_FAILED",
                severity="CRITICAL" if any_locked else "WARN",
                ip_address=ip,
                summary=f"Đăng nhập sai mật khẩu lần {attempts}/5 từ IP {ip}." + (" ĐÃ TẠM KHÓA 15 PHÚT!" if any_locked else ""),
            )
            notify_security_event(
                user["id"],
                "🚨 Đăng nhập Bot thất bại" + (" (ĐÃ KHÓA 15 PHÚT)" if any_locked else ""),
                f"Email: {req.email}\nSai mật khẩu lần {attempts}/5.",
                ip_address=ip,
            )
        raise HTTPException(status_code=401, detail=f"Email hoặc mật khẩu không đúng (sai {attempts}/5 lần).")

    if bool(user.get("totp_enabled")):
        code = (req.totp_code or "").strip()
        if not code:
            return {"requires_totp": True, "message": "Vui lòng nhập mã 6 số Google Authenticator (2FA)."}
        secret = get_user_totp_secret(user)
        totp_ok, totp_step = verify_totp_with_step(secret, code)
        if not totp_ok:
            attempts, newly_locked, _ = record_login_failure(rate_key)
            record_login_failure(acct_rate_key, max_attempts=10)
            append_audit_log(
                user_id=user["id"],
                event_type="AUTH_TOTP_FAILED",
                severity="WARN",
                ip_address=ip,
                summary=f"Nhập sai mã 2FA (lần {attempts}/5) từ IP {ip}.",
            )
            notify_security_event(
                user["id"],
                "⚠️ Nhập sai mã 2FA Bot",
                f"Tài khoản {user['email']} có lượt nhập sai mã 2FA (lần {attempts}/5).",
                ip_address=ip,
            )
            raise HTTPException(status_code=401, detail="Mã 2FA (Google Authenticator) không chính xác.")
        if not _check_and_mark_totp_step(user["id"], "login", totp_step):
            raise HTTPException(
                status_code=401,
                detail="Mã 2FA này vừa được sử dụng — hãy chờ mã 6 số mới (mỗi 30 giây) rồi đăng nhập lại.",
            )

    clear_login_failures(rate_key)
    clear_login_failures(acct_rate_key)
    ua = request.headers.get("user-agent", "")
    _, exp = create_session_token(user["id"], "tmp", ttl_seconds=3600)
    sid = create_session(user["id"], ip, ua, exp)
    token, exp = create_session_token(user["id"], sid, ttl_seconds=3600)

    append_audit_log(
        user_id=user["id"],
        event_type="AUTH_LOGIN_SUCCESS",
        severity="INFO",
        ip_address=ip,
        summary=f"Đăng nhập Bot thành công từ IP {ip}.",
    )
    notify_security_event(
        user["id"],
        "🔐 Đăng nhập Bot Workspace thành công",
        f"Tài khoản: {user['email']}\nNếu không phải bạn, hãy bấm 'Đăng xuất mọi thiết bị' ngay!",
        ip_address=ip,
    )
    return {
        "requires_totp": False,
        "token": token,
        "expires_at": exp,
        "user": _sanitize_user(user),
    }


@bot_router.get("/auth/me")
def bot_auth_me(ctx: Dict[str, Any] = Depends(_require_auth)):
    return {
        "user": _sanitize_user(ctx["user"]),
        "session_id": ctx["session"]["id"],
        "strategies": [s for s in STRATEGY_CATALOG.values() if not s.get("deprecated")],
    }


@bot_router.post("/auth/totp/setup")
def bot_totp_setup(request: Request, ctx: Dict[str, Any] = Depends(_require_auth)):
    user = ctx["user"]
    if bool(user.get("totp_enabled")):
        append_audit_log(
            user_id=user["id"],
            event_type="SECURITY_2FA_SECRET_BLOCKED",
            severity="WARN",
            ip_address=_client_ip(request),
            summary="Từ chối xuất lại khóa bí mật 2FA vì tài khoản đã kích hoạt 2FA.",
        )
        raise HTTPException(
            status_code=403,
            detail="2FA Google Authenticator đã được bật — hệ thống từ chối xuất lại khóa bí mật 2FA để chống đánh cắp!",
        )
    secret = get_user_totp_secret(user)
    if not secret:
        secret = generate_totp_secret()
        update_user_totp(user["id"], totp_secret=secret, enabled=False)
    return {
        "totp_enabled": False,
        "secret": secret,
        "otpauth_uri": build_otpauth_uri(user["email"], secret),
    }


@bot_router.post("/auth/totp/enable")
def bot_totp_enable(req: TotpVerifyRequest, request: Request, ctx: Dict[str, Any] = Depends(_require_auth)):
    user = ctx["user"]
    ip = _client_ip(request)
    if bool(user.get("totp_enabled")):
        return {"totp_enabled": True, "message": "2FA Google Authenticator đã được bật trước đó!"}
    en_key = f"totp_en::{user['id']}"
    allowed, retry_after = check_login_rate_limit(en_key)
    if not allowed:
        raise HTTPException(status_code=429, detail=f"Tạm khóa kích hoạt 2FA do nhập sai nhiều lần. Thử lại sau {retry_after} giây.")
    secret = get_user_totp_secret(user)
    totp_ok, totp_step = verify_totp_with_step(secret, req.code) if secret else (False, -1)
    if not totp_ok:
        attempts, newly_locked, _ = record_login_failure(en_key)
        if newly_locked:
            raise HTTPException(status_code=429, detail="Nhập sai mã 2FA quá 5 lần — đã tạm khóa 15 phút!")
        raise HTTPException(status_code=400, detail=f"Mã 6 số 2FA không khớp (sai {attempts}/5 lần). Hãy kiểm tra đồng hồ điện thoại và nhập lại.")
    if not _check_and_mark_totp_step(user["id"], "enable", totp_step):
        raise HTTPException(status_code=400, detail="Mã 2FA này vừa được dùng — hãy chờ mã 6 số mới rồi thử lại.")
    clear_login_failures(en_key)
    update_user_totp(user["id"], enabled=True)
    append_audit_log(
        user_id=user["id"],
        event_type="SECURITY_2FA_ENABLED",
        severity="INFO",
        ip_address=ip,
        summary="Đã kích hoạt xác thực 2 lớp 2FA (Google Authenticator).",
    )
    notify_security_event(
        user["id"],
        "🛡 Đã kích hoạt 2FA Google Authenticator",
        f"Tài khoản {user['email']} đã bật bảo vệ 2 lớp 2FA thành công.",
        ip_address=ip,
    )
    return {"totp_enabled": True, "message": "Đã bật 2FA Google Authenticator thành công!"}


@bot_router.post("/auth/pin")
def bot_set_pin(req: PinUpdateRequest, request: Request, ctx: Dict[str, Any] = Depends(_require_auth)):
    user = ctx["user"]
    ip = _client_ip(request)
    pwd_key = f"pwd_chg::{user['id']}"
    allowed, retry_after = check_login_rate_limit(pwd_key)
    if not allowed:
        raise HTTPException(status_code=429, detail=f"Tạm khóa do nhập sai mật khẩu quá nhiều lần. Thử lại sau {retry_after} giây.")
    if not verify_password(req.current_password, user["password_hash"]):
        attempts, newly_locked, _ = record_login_failure(pwd_key)
        if newly_locked:
            append_audit_log(
                user_id=user["id"],
                event_type="SECURITY_PIN_PWD_LOCKED",
                severity="CRITICAL",
                ip_address=ip,
                summary="Tạm khóa 15 phút do nhập sai mật khẩu hiện tại 5 lần khi đổi mã PIN.",
            )
            notify_security_event(
                user["id"],
                "🚨 Khóa tạm do nhập sai mật khẩu đổi PIN",
                f"Tài khoản {user['email']} bị nhập sai mật khẩu hiện tại 5 lần liên tiếp.",
                ip_address=ip,
            )
            raise HTTPException(status_code=429, detail="Nhập sai mật khẩu quá 5 lần — đã tạm khóa 15 phút!")
        raise HTTPException(status_code=403, detail=f"Mật khẩu hiện tại không đúng (sai {attempts}/5 lần).")
    clear_login_failures(pwd_key)
    pin_clean = req.new_pin.strip()
    if not pin_clean.isdigit() or not (4 <= len(pin_clean) <= 8):
        raise HTTPException(status_code=400, detail="Mã PIN phải gồm 4 đến 8 chữ số.")
    update_user_pin(user["id"], hash_pin(pin_clean))
    append_audit_log(
        user_id=user["id"],
        event_type="SECURITY_PIN_UPDATED",
        severity="INFO",
        ip_address=ip,
        summary="Đã cập nhật mã PIN xác nhận hành động nhạy cảm (Panic Close / Live Mode).",
    )
    return {"pin_configured": True, "message": "Đã lưu mã PIN bảo vệ thành công!"}


@bot_router.post("/auth/forgot-password")
def bot_forgot_password(req: ForgotPasswordRequest, request: Request):
    """
    Sends a cryptographic 6-digit reset PIN (OTP) to the owner's Gmail (Google SMTP)
    or verified Telegram channel. Expires in 10 minutes, max 5 wrong guesses.
    Cooldown is persisted in DB/Cloud Vault to survive Vercel cold starts.
    """
    init_bot_db()
    ip = _client_ip(request)
    email_key = req.email.strip().lower()
    ip_ok, ip_wait = check_cooldown(f"otp_ip::{ip}", 15.0)
    if not ip_ok:
        raise HTTPException(status_code=429, detail=f"Vui lòng đợi {ip_wait} giây trước khi gửi yêu cầu khôi phục tiếp.")
    email_ok, wait_s = check_cooldown(f"otp_send::{email_key}", 45.0)
    if not email_ok:
        raise HTTPException(status_code=429, detail=f"Vui lòng đợi {wait_s} giây trước khi yêu cầu gửi lại mã PIN.")

    channel = str(req.channel or "gmail").strip().lower()
    if channel not in ("gmail", "telegram"):
        channel = "gmail"

    user = get_user_by_email(req.email)
    if not user:
        mark_cooldown(f"otp_ip::{ip}")
        mark_cooldown(f"otp_send::{email_key}")
        return {
            "ok": True,
            "channel": channel,
            "expires_in_seconds": 600,
            "requires_totp": False,
            "message": "Nếu email khớp với tài khoản quản trị, mã PIN khôi phục sẽ được gửi qua kênh đã chọn.",
        }

    otp_code = f"{secrets.randbelow(1_000_000):06d}"

    if channel == "gmail":
        if not is_gmail_recovery_configured():
            raise HTTPException(
                status_code=400,
                detail="Chưa cài biến môi trường BOT_SMTP_USER & BOT_SMTP_APP_PASSWORD (Google App Password) trên Vercel. Bạn có thể chọn kênh Telegram hoặc cài thêm 2 biến Gmail này trên Vercel!",
            )
        ok, msg = send_password_reset_otp_email(user["email"], otp_code, ip_address=ip)
        if not ok:
            raise HTTPException(status_code=500, detail=msg)
        # Also alert Telegram for Zero-Trust awareness!
        notify_security_event(
            user["id"],
            "📧 Yêu cầu khôi phục mật khẩu Bot",
            f"Đã gửi mã PIN 6 số về Gmail ({user['email']}). Nếu không phải bạn, đừng cung cấp mã này cho bất kỳ ai!",
            ip_address=ip,
        )
    else:
        tg = get_user_telegram_credentials(user["id"])
        if not tg.get("bot_token") or not tg.get("chat_id"):
            raise HTTPException(
                status_code=400,
                detail="Tài khoản chưa gắn Telegram Bot Token / Chat ID. Vui lòng chọn gửi mã về Gmail.",
            )
        tg_msg = (
            f"<b>🔑 MÃ PIN KHÔI PHỤC MẬT KHẨU BOT</b>\n"
            f"Email: <code>{user['email']}</code>\n"
            f"Mã xác nhận 6 số: <b><code>{otp_code}</code></b>\n"
            f"⏱ Hiệu lực: 10 phút · 🌐 IP: <code>{ip}</code>\n"
            f"<i>Tuyệt đối không chia sẻ mã này cho người khác!</i>"
        )
        ok, msg = send_telegram_raw(tg["bot_token"], tg["chat_id"], tg_msg)
        if not ok:
            raise HTTPException(status_code=500, detail=f"Không gửi được mã về Telegram: {msg}")
        msg = "Đã gửi mã PIN 6 số về Telegram của bạn thành công!"

    create_password_reset_otp(user["id"], hash_pin(otp_code), channel=channel, ttl_seconds=600, ip_address=ip)
    mark_cooldown(f"otp_ip::{ip}")
    mark_cooldown(f"otp_send::{email_key}")

    append_audit_log(
        user_id=user["id"],
        event_type="AUTH_RESET_REQUESTED",
        severity="WARN",
        ip_address=ip,
        summary=f"Gửi mã PIN khôi phục mật khẩu qua {channel.upper()} cho {user['email']}.",
    )
    return {
        "ok": True,
        "channel": channel,
        "expires_in_seconds": 600,
        "requires_totp": bool(user.get("totp_enabled")),
        "message": msg,
    }


@bot_router.post("/auth/reset-password")
def bot_reset_password(req: ResetPasswordRequest, request: Request):
    init_bot_db()
    ip = _client_ip(request)
    pwd_err = validate_password_strength(req.new_password)
    if pwd_err:
        raise HTTPException(status_code=400, detail=pwd_err)

    user = get_user_by_email(req.email)
    if not user:
        raise HTTPException(status_code=400, detail="Yêu cầu đặt lại mật khẩu không hợp lệ.")

    rec = get_active_password_reset(user["id"])
    if not rec:
        raise HTTPException(status_code=400, detail="Chưa có mã PIN khôi phục hoặc mã đã hết hiệu lực. Vui lòng bấm gửi lại mã.")
    if int(rec["expires_at"]) < int(time.time()):
        record_password_reset_attempt(rec["id"], mark_used=True)
        raise HTTPException(status_code=400, detail="Mã PIN khôi phục đã hết hạn (quá 10 phút). Vui lòng gửi mã mới.")

    otp_clean = "".join(ch for ch in str(req.otp_code or "") if ch.isdigit())
    if not verify_pin(otp_clean, rec["otp_hash"]):
        attempts = record_password_reset_attempt(rec["id"], mark_used=False)
        append_audit_log(
            user_id=user["id"],
            event_type="AUTH_RESET_OTP_FAILED",
            severity="WARN",
            ip_address=ip,
            summary=f"Nhập sai mã PIN khôi phục mật khẩu lần {attempts}/5 từ IP {ip}.",
        )
        if attempts >= 5:
            notify_security_event(
                user["id"],
                "🚨 Hủy mã khôi phục mật khẩu do nhập sai 5 lần",
                f"Có lượt nhập sai mã PIN khôi phục 5 lần liên tiếp cho {user['email']}.",
                ip_address=ip,
            )
            raise HTTPException(status_code=400, detail="Nhập sai mã PIN quá 5 lần — mã đã bị hủy! Vui lòng gửi lại mã mới.")
        raise HTTPException(status_code=400, detail=f"Mã PIN 6 số không đúng (sai {attempts}/5 lần).")

    # If 2FA is enabled, optionally verify TOTP as extra layer if user provides it;
    # note: if user lost password only (still has Google Authenticator), require TOTP when enabled!
    if bool(user.get("totp_enabled")):
        totp_clean = (req.totp_code or "").strip()
        if not totp_clean:
            raise HTTPException(status_code=403, detail="Tài khoản đang bật 2FA — vui lòng nhập thêm mã 6 số Google Authenticator.")
        totp_ok, totp_step = verify_totp_with_step(get_user_totp_secret(user), totp_clean)
        if not totp_ok:
            attempts = record_password_reset_attempt(rec["id"], mark_used=False)
            append_audit_log(
                user_id=user["id"],
                event_type="AUTH_RESET_TOTP_FAILED",
                severity="CRITICAL" if attempts >= 5 else "WARN",
                ip_address=ip,
                summary=f"Nhập sai mã 2FA khi đặt lại mật khẩu lần {attempts}/5 từ IP {ip}.",
            )
            if attempts >= 5:
                notify_security_event(
                    user["id"],
                    "🚨 Hủy mã khôi phục mật khẩu do nhập sai 2FA 5 lần",
                    f"Có lượt nhập sai mã 2FA liên tiếp khi khôi phục mật khẩu cho {user['email']}.",
                    ip_address=ip,
                )
                raise HTTPException(status_code=403, detail="Nhập sai mã xác thực quá 5 lần — mã khôi phục đã bị hủy! Vui lòng gửi mã mới.")
            raise HTTPException(status_code=403, detail=f"Mã 2FA Google Authenticator không đúng (sai {attempts}/5 lần).")
        if not _check_and_mark_totp_step(user["id"], "reset", totp_step):
            raise HTTPException(
                status_code=403,
                detail="Mã 2FA này vừa được sử dụng — hãy chờ mã 6 số mới (mỗi 30 giây) rồi thử lại.",
            )

    record_password_reset_attempt(rec["id"], mark_used=True)
    update_user_password(user["id"], hash_password(req.new_password))
    revoked = revoke_all_sessions(user["id"])
    clear_login_failures(f"{ip}::{user['email'].lower()}")
    clear_login_failures(f"login_acct::{user['email'].lower()}")

    append_audit_log(
        user_id=user["id"],
        event_type="AUTH_PASSWORD_RESET_SUCCESS",
        severity="CRITICAL",
        ip_address=ip,
        summary=f"Đặt lại mật khẩu thành công qua {rec['channel'].upper()} và thu hồi {revoked} phiên đăng nhập cũ.",
    )
    notify_security_event(
        user["id"],
        "✅ Mật khẩu Bot Workspace đã được đặt lại",
        f"Tài khoản {user['email']} vừa đổi mật khẩu thành công và đã đăng xuất toàn bộ {revoked} thiết bị cũ.",
        ip_address=ip,
    )
    return {
        "ok": True,
        "message": "Đã đặt lại mật khẩu thành công và đăng xuất mọi thiết bị cũ! Hãy đăng nhập bằng mật khẩu mới.",
    }


@bot_router.post("/auth/change-password")
def bot_change_password(req: ChangePasswordRequest, request: Request, ctx: Dict[str, Any] = Depends(_require_auth)):
    user = ctx["user"]
    ip = _client_ip(request)
    pwd_key = f"pwd_chg::{user['id']}"
    allowed, retry_after = check_login_rate_limit(pwd_key)
    if not allowed:
        raise HTTPException(status_code=429, detail=f"Tạm khóa do nhập sai mật khẩu quá nhiều lần. Thử lại sau {retry_after} giây.")
    if not verify_password(req.current_password, user["password_hash"]):
        attempts, newly_locked, _ = record_login_failure(pwd_key)
        if newly_locked:
            append_audit_log(
                user_id=user["id"],
                event_type="AUTH_CHANGE_PWD_LOCKED",
                severity="CRITICAL",
                ip_address=ip,
                summary="Tạm khóa 15 phút do nhập sai mật khẩu hiện tại 5 lần khi đổi mật khẩu.",
            )
            notify_security_event(
                user["id"],
                "🚨 Khóa tạm do nhập sai mật khẩu đổi mật khẩu",
                f"Tài khoản {user['email']} bị nhập sai mật khẩu hiện tại 5 lần liên tiếp.",
                ip_address=ip,
            )
            raise HTTPException(status_code=429, detail="Nhập sai mật khẩu quá 5 lần — đã tạm khóa 15 phút!")
        raise HTTPException(status_code=403, detail=f"Mật khẩu hiện tại không đúng (sai {attempts}/5 lần).")
    clear_login_failures(pwd_key)
    pwd_err = validate_password_strength(req.new_password)
    if pwd_err:
        raise HTTPException(status_code=400, detail=pwd_err)
    update_user_password(user["id"], hash_password(req.new_password))
    revoked_others = revoke_other_sessions(user["id"], ctx["session"]["id"])
    append_audit_log(
        user_id=user["id"],
        event_type="AUTH_PASSWORD_CHANGED",
        severity="WARN",
        ip_address=ip,
        summary=f"Đã đổi mật khẩu đăng nhập Bot Workspace và thu hồi {revoked_others} phiên khác.",
    )
    notify_security_event(
        user["id"],
        "🔐 Đổi mật khẩu Bot Workspace thành công",
        f"Tài khoản {user['email']} vừa đổi mật khẩu và đã đăng xuất {revoked_others} phiên khác.",
        ip_address=ip,
    )
    return {
        "ok": True,
        "revoked_other_sessions": revoked_others,
        "message": f"Đã đổi mật khẩu thành công và đăng xuất {revoked_others} phiên đăng nhập khác!",
    }


@bot_router.get("/auth/sessions")
def bot_list_sessions(ctx: Dict[str, Any] = Depends(_require_auth)):
    return {
        "current_session_id": ctx["session"]["id"],
        "sessions": list_sessions(ctx["user"]["id"]),
    }


@bot_router.post("/auth/logout")
def bot_logout(request: Request, ctx: Dict[str, Any] = Depends(_require_auth)):
    revoke_session(ctx["session"]["id"], ctx["user"]["id"])
    append_audit_log(
        user_id=ctx["user"]["id"],
        event_type="AUTH_LOGOUT",
        severity="INFO",
        ip_address=_client_ip(request),
        summary="Đã khóa / đăng xuất phiên Bot Workspace hiện tại.",
    )
    return {"ok": True}


@bot_router.post("/auth/logout-all")
def bot_logout_all(request: Request, ctx: Dict[str, Any] = Depends(_require_auth)):
    revoked_count = revoke_all_sessions(ctx["user"]["id"])
    append_audit_log(
        user_id=ctx["user"]["id"],
        event_type="AUTH_LOGOUT_ALL",
        severity="WARN",
        ip_address=_client_ip(request),
        summary=f"Đã thu hồi toàn bộ {revoked_count} phiên đăng nhập trên mọi thiết bị.",
    )
    notify_security_event(
        ctx["user"]["id"],
        "🔒 Đã đăng xuất toàn bộ thiết bị",
        f"Đã thu hồi {revoked_count} phiên đăng nhập Bot Workspace.",
        ip_address=_client_ip(request),
    )
    return {"ok": True, "revoked_count": revoked_count}


# ---------------------------------------------------------------------------
# 2. Multi-Account CRUD, Controls & Write-Only Encrypted API Key Vault
# ---------------------------------------------------------------------------

@bot_router.get("/accounts")
def bot_get_accounts(ctx: Dict[str, Any] = Depends(_require_auth)):
    return {"accounts": list_accounts(ctx["user"]["id"])}


@bot_router.post("/accounts")
def bot_create_account(req: AccountCreateRequest, request: Request, ctx: Dict[str, Any] = Depends(_require_auth)):
    _validate_strategy_leverage(req.strategy, req.leverage)
    mode = req.mode.upper()
    if mode not in ("ALERT_ONLY", "PAPER", "TESTNET", "LIVE"):
        raise HTTPException(status_code=400, detail="Chế độ không hợp lệ (ALERT_ONLY / PAPER / TESTNET / LIVE).")
    if mode == "LIVE":
        raise HTTPException(status_code=400, detail="Tài khoản mới phải tạo ở chế độ PAPER hoặc ALERT_ONLY trước khi nâng lên LIVE.")
    direction_u = str(req.direction or "BOTH").upper()
    if direction_u not in ("BOTH", "LONG", "SHORT"):
        raise HTTPException(status_code=400, detail="Chiều giao dịch không hợp lệ (BOTH / LONG / SHORT).")

    strat = STRATEGY_CATALOG[req.strategy]
    saved_key_id = (req.saved_key_id or "").strip()
    want_attach_saved = bool(saved_key_id) and (
        "BINANCE" in str(req.exchange or "").upper() or str(strat.get("market") or "").upper() == "CRYPTO"
    )
    if want_attach_saved:
        sk_meta = get_saved_key_meta(ctx["user"]["id"], saved_key_id)
        if not sk_meta:
            raise HTTPException(status_code=404, detail="Không tìm thấy API Key đã lưu trong két sắt của bạn.")
        if ctx["user"].get("totp_enabled") or ctx["user"].get("pin_hash"):
            _verify_sensitive_action(
                ctx["user"],
                req.confirm_code,
                ip_address=_client_ip(request),
                action_label=f"dùng lại API Key ({sk_meta['api_key_mask']}) khi tạo ví mới",
            )

    payload_dict = req.model_dump(exclude={"saved_key_id", "confirm_code"})
    acct = create_account(
        ctx["user"]["id"],
        {
            **payload_dict,
            "market": strat["market"],
            "timeframe": strat["timeframe"],
            "htf_timeframe": strat["htf_timeframe"],
        },
    )
    attached_meta = None
    if want_attach_saved:
        attached_meta = attach_saved_key_to_account(ctx["user"]["id"], acct["id"], saved_key_id)
        acct = get_account(acct["id"], ctx["user"]["id"]) or acct
        if attached_meta:
            append_audit_log(
                user_id=ctx["user"]["id"],
                account_id=acct["id"],
                event_type="VAULT_CREDENTIALS_REUSED",
                severity="WARN",
                ip_address=_client_ip(request),
                summary=f"Đã gắn lại API Key từ Kho Key ({attached_meta['api_key_mask']} · {attached_meta.get('env', 'LIVE')}) vào ví mới '{acct['name']}'.",
            )
            notify_security_event(
                ctx["user"]["id"],
                "🔑 Dùng lại API Key từ Kho Key",
                f"Ví mới: {acct['name']}\nKey mask: {attached_meta['api_key_mask']} ({attached_meta.get('env', 'LIVE')}) · AES-256-GCM.",
                ip_address=_client_ip(request),
            )
    append_audit_log(
        user_id=ctx["user"]["id"],
        account_id=acct["id"],
        event_type="ACCOUNT_CREATED",
        severity="INFO",
        ip_address=_client_ip(request),
        summary=f"Tạo tài khoản Bot '{acct['name']}' ({acct['mode']} · x{acct['leverage']:g} · ${acct['capital_usd']:,.0f}).",
    )
    return {"account": acct, "reused_key": attached_meta}


@bot_router.patch("/accounts/{account_id}")
def bot_update_account(account_id: str, req: AccountUpdateRequest, request: Request, ctx: Dict[str, Any] = Depends(_require_auth)):
    existing = _get_account_or_404(account_id, ctx["user"]["id"])

    updates = req.model_dump(exclude_none=True)
    confirm_code = updates.pop("confirm_code", None)

    target_strategy = updates.get("strategy", existing["strategy"])
    target_leverage = float(updates.get("leverage", existing["leverage"]))
    _validate_strategy_leverage(target_strategy, target_leverage)

    if "strategy" in updates and updates["strategy"] in STRATEGY_CATALOG:
        st = STRATEGY_CATALOG[updates["strategy"]]
        updates["market"] = st["market"]
        updates["timeframe"] = st["timeframe"]
        updates["htf_timeframe"] = st["htf_timeframe"]

    if "direction" in updates:
        dir_u = str(updates["direction"] or "").upper()
        if dir_u not in ("BOTH", "LONG", "SHORT"):
            raise HTTPException(status_code=400, detail="Chiều giao dịch không hợp lệ (BOTH / LONG / SHORT).")
        updates["direction"] = dir_u

    target_mode = str(updates.get("mode", existing["mode"])).upper()
    if "mode" in updates:
        new_mode = target_mode
        if new_mode not in ("ALERT_ONLY", "PAPER", "TESTNET", "LIVE"):
            raise HTTPException(status_code=400, detail="Chế độ không hợp lệ.")
        if new_mode in ("PAPER", "TESTNET", "LIVE") and existing["mode"] != new_mode:
            updates.setdefault("is_paused", False)
            updates.setdefault("circuit_breaker_reason", "")
    exchange_changed = (
        "exchange" in updates
        and str(updates["exchange"]).upper() != str(existing.get("exchange", "")).upper()
    )
    if target_mode == "LIVE" and (existing["mode"] != "LIVE" or exchange_changed):
        target_exchange = str(updates.get("exchange", existing.get("exchange", ""))).upper()
        is_binance = "BINANCE" in target_exchange
        if is_binance and not existing["credentials"]["configured"]:
            raise HTTPException(status_code=400, detail="Chưa lưu API Key sàn Binance mã hóa cho tài khoản này.")
        if (not is_binance) and not (existing.get("mt5_bridge") or {}).get("configured"):
            raise HTTPException(
                status_code=400,
                detail="Ví Exness / MT5 cần tạo Token Cầu nối MT5 EA (bấm 'Kết nối Exness MT5 EA') trước khi bật chế độ LIVE!",
            )
        # STRICT REAL-MONEY GATE #1: Must have 2FA or PIN configured & verified!
        _verify_sensitive_action(
            ctx["user"],
            confirm_code,
            require_secret_configured=True,
            ip_address=_client_ip(request),
            action_label="bật chế độ TIỀN THẬT (LIVE)",
        )
        # STRICT REAL-MONEY GATE #2: For Binance, MUST pass live connection check AND have Withdrawals DISABLED!
        if is_binance:
            live_check = test_binance_connection(account_id, "LIVE")
            if not live_check.get("ok"):
                detail_msg = (
                    live_check.get("message", "")
                    if live_check.get("geo_blocked")
                    else f"TỪ CHỐI BẬT LIVE: API Key không kết nối được Binance LIVE thật ({live_check.get('message', '')}). Kiểm tra xem bạn có gắn nhầm Key Testnet không!"
                )
                raise HTTPException(status_code=400, detail=detail_msg)
            if live_check.get("withdraw_warning"):
                raise HTTPException(
                    status_code=403,
                    detail="TỪ CHỐI BẬT LIVE: API Key Binance này đang BẬT quyền RÚT TIỀN (Enable Withdrawals)! Vào binance.com tắt quyền rút tiền trước để bảo vệ tài sản!",
                )
            if not live_check.get("can_trade", True):
                raise HTTPException(
                    status_code=400,
                    detail="TỪ CHỐI BẬT LIVE: API Key Binance này chưa bật quyền giao dịch Futures (Enable Futures).",
                )
            ow_ok, ow_msg = ensure_one_way_mode(account_id, "LIVE")
            if not ow_ok:
                raise HTTPException(status_code=400, detail=f"TỪ CHỐI BẬT LIVE: {ow_msg}")

    # STRICT REAL-MONEY GATE #3: Modifying trading/risk parameters or unlocking an ALREADY-LIVE wallet requires PIN/2FA!
    # Defensive safety stops (is_paused=True, is_locked=True, downgrading LIVE -> ALERT_ONLY/PAPER, renaming) stay 1-click!
    live_risk_changed_fields: List[str] = []
    if existing["mode"] == "LIVE" and target_mode == "LIVE" and (not exchange_changed):
        _RISK_FIELDS = (
            "strategy", "direction", "capital_usd", "leverage", "risk_per_trade_pct",
            "max_slots", "max_same_dir_slots", "cooldown_bars", "spike_guard_atr",
            "entry_style", "use_partial_tp_runner", "sync_exchange_balance", "order_type",
            "max_funding_rate_8h", "daily_max_loss_pct", "max_dd_pct",
            "symbol_blacklist", "custom_symbols",
        )
        for fk in _RISK_FIELDS:
            if fk in updates and updates[fk] != existing.get(fk):
                live_risk_changed_fields.append(fk)
        if updates.get("is_locked") is False and bool(existing.get("is_locked")):
            live_risk_changed_fields.append("is_locked")
        if updates.get("is_paused") is False and bool(existing.get("is_paused")):
            live_risk_changed_fields.append("is_paused")
        if (
            "circuit_breaker_reason" in updates
            and not str(updates.get("circuit_breaker_reason") or "").strip()
            and bool(str(existing.get("circuit_breaker_reason") or "").strip())
        ):
            live_risk_changed_fields.append("circuit_breaker_reason")
        if live_risk_changed_fields and (ctx["user"].get("totp_enabled") or ctx["user"].get("pin_hash")):
            _verify_sensitive_action(
                ctx["user"],
                confirm_code,
                ip_address=_client_ip(request),
                action_label=f"chỉnh tham số rủi ro ví LIVE '{existing['name']}'",
            )

    def _apply_update():
        eff_sync_preview = bool(updates.get("sync_exchange_balance", existing.get("sync_exchange_balance", True)))
        target_fixed = float(updates.get("capital_usd") or existing.get("capital_usd") or 0.0)
        will_set_fixed_balance = (
            (not eff_sync_preview)
            and ("capital_usd" in updates or "sync_exchange_balance" in updates)
            and target_fixed >= 10.0
            and int(existing.get("open_positions_count") or 0) == 0
        )
        # Prevent corrupting capital_usd on live-synced full-wallet accounts when editing other settings,
        # and prevent double-counting when adjust_account_balance(SET_BALANCE) sets fixed capital!
        ignore_synced_cap = eff_sync_preview and bool(existing.get("last_exchange_sync_at"))
        upd_payload = {k: v for k, v in updates.items() if not ((will_set_fixed_balance or ignore_synced_cap) and k == "capital_usd")}
        upd = update_account(account_id, ctx["user"]["id"], upd_payload) if upd_payload else existing
        eff_sync = bool(upd.get("sync_exchange_balance", True))
        if will_set_fixed_balance:
            adj = adjust_account_balance(account_id, ctx["user"]["id"], "SET_BALANCE", target_fixed)
            if adj and adj.get("account"):
                upd = adj["account"]
        elif eff_sync and ("sync_exchange_balance" in updates) and upd.get("last_exchange_sync_at"):
            ex_bal = float(upd.get("exchange_wallet_usd") or 0.0)
            if ex_bal >= 10.0 and int(upd.get("open_positions_count") or 0) == 0:
                adj = adjust_account_balance(account_id, ctx["user"]["id"], "SET_BALANCE", ex_bal)
                if adj and adj.get("account"):
                    upd = adj["account"]
        append_audit_log(
            user_id=ctx["user"]["id"],
            account_id=account_id,
            event_type="ACCOUNT_UPDATED",
            severity="INFO",
            ip_address=_client_ip(request),
            summary=f"Cập nhật cấu hình tài khoản '{upd['name']}': {', '.join(updates.keys())}.",
            detail=updates,
        )
        return upd

    updated = run_vault_atomic(_apply_update, max_retries=3)
    if live_risk_changed_fields:
        notify_security_event(
            ctx["user"]["id"],
            "⚙️ Thay đổi tham số ví TIỀN THẬT (LIVE)",
            f"Ví: {updated['name']}\nTham số thay đổi: {', '.join(live_risk_changed_fields)}",
            ip_address=_client_ip(request),
        )
    # Auto-sync real balance & positions immediately upon switching into TESTNET / LIVE!
    if "mode" in updates and str(updated.get("mode") or "").upper() in ("TESTNET", "LIVE"):
        try:
            run_vault_atomic(lambda: reconcile_binance_account(updated), max_retries=2)
            updated = get_account(account_id, ctx["user"]["id"]) or updated
        except Exception:
            pass
    return {"account": updated}


@bot_router.delete("/accounts/{account_id}")
def bot_delete_account(
    account_id: str,
    request: Request,
    confirm_code: Optional[str] = Query(default=None),
    ctx: Dict[str, Any] = Depends(_require_auth),
):
    existing = _get_account_or_404(account_id, ctx["user"]["id"])
    if existing["open_positions_count"] > 0:
        raise HTTPException(status_code=400, detail="Vui lòng đóng hết vị thế đang mở trước khi xóa tài khoản.")
    if _is_live_zone_acct(existing) and (ctx["user"].get("totp_enabled") or ctx["user"].get("pin_hash")):
        _verify_sensitive_action(
            ctx["user"],
            confirm_code,
            ip_address=_client_ip(request),
            action_label=f"xóa ví LIVE '{existing['name']}'",
        )
    delete_account(account_id, ctx["user"]["id"])
    append_audit_log(
        user_id=ctx["user"]["id"],
        account_id=account_id,
        event_type="ACCOUNT_DELETED",
        severity="WARN",
        ip_address=_client_ip(request),
        summary=f"Đã xóa tài khoản Bot '{existing['name']}'.",
    )
    if existing.get("mode") == "LIVE" or "LIVE" in str(existing.get("name") or "").upper():
        notify_security_event(
            ctx["user"]["id"],
            "🗑 Đã xóa ví Bot LIVE",
            f"Ví '{existing['name']}' vừa bị xóa khỏi danh sách (API Key trong Kho Key tái sử dụng vẫn được giữ an toàn).",
            ip_address=_client_ip(request),
        )
    return {"ok": True}


@bot_router.post("/accounts/{account_id}/credentials")
def bot_save_credentials(account_id: str, req: CredentialsRequest, request: Request, ctx: Dict[str, Any] = Depends(_require_auth)):
    existing = _get_account_or_404(account_id, ctx["user"]["id"])
    if "BINANCE" not in str(existing.get("exchange") or "").upper() and str(existing.get("market") or "").upper() != "CRYPTO":
        raise HTTPException(
            status_code=400,
            detail="Tài khoản này thuộc sàn Exness CFD / Cổ phiếu (không phải Binance Crypto) nên không dùng API Key Binance. Hãy gắn API Key Binance vào ví Crypto Top-15!",
        )
    if ctx["user"].get("totp_enabled") or ctx["user"].get("pin_hash"):
        _verify_sensitive_action(
            ctx["user"],
            req.confirm_code,
            ip_address=_client_ip(request),
            action_label=f"cập nhật API Key '{existing['name']}'",
        )

    meta = save_account_credentials(
        account_id=account_id,
        api_key=req.api_key,
        api_secret=req.api_secret,
        passphrase=req.passphrase,
        key_label=req.key_label,
        permissions_note=req.permissions_note,
    )
    append_audit_log(
        user_id=ctx["user"]["id"],
        account_id=account_id,
        event_type="VAULT_CREDENTIALS_SAVED",
        severity="WARN",
        ip_address=_client_ip(request),
        summary=f"Đã mã hóa AES-256-GCM và lưu Write-Only API Key ({meta['api_key_mask']}) cho '{existing['name']}'.",
    )
    notify_security_event(
        ctx["user"]["id"],
        "🔑 Cập nhật API Key Vault",
        f"Tài khoản: {existing['name']}\nKey mask: {meta['api_key_mask']} (Write-Only AES-256-GCM).",
        ip_address=_client_ip(request),
    )
    # STRICT ZERO-TRUST: Never return api_key or api_secret!
    return {"credentials": meta, "message": "Đã mã hóa AES-256-GCM thành công (Write-Only: không hiển thị lại khóa gốc)."}


@bot_router.delete("/accounts/{account_id}/credentials")
def bot_delete_credentials(
    account_id: str,
    request: Request,
    confirm_code: Optional[str] = Query(default=None),
    ctx: Dict[str, Any] = Depends(_require_auth),
):
    existing = _get_account_or_404(account_id, ctx["user"]["id"])
    if _is_live_zone_acct(existing) and (ctx["user"].get("totp_enabled") or ctx["user"].get("pin_hash")):
        _verify_sensitive_action(
            ctx["user"],
            confirm_code,
            ip_address=_client_ip(request),
            action_label=f"gỡ API Key ví LIVE '{existing['name']}'",
        )
    delete_account_credentials(account_id)
    append_audit_log(
        user_id=ctx["user"]["id"],
        account_id=account_id,
        event_type="VAULT_CREDENTIALS_DELETED",
        severity="WARN",
        ip_address=_client_ip(request),
        summary=f"Đã gỡ API Key khỏi ví '{existing['name']}' (bản sao trong Kho Key tái sử dụng vẫn được giữ an toàn).",
    )
    if existing.get("mode") == "LIVE" or "LIVE" in str(existing.get("name") or "").upper():
        notify_security_event(
            ctx["user"]["id"],
            "🔑 Đã gỡ API Key khỏi ví LIVE",
            f"Ví '{existing['name']}' vừa được gỡ API Key (bản sao mã hóa trong Kho Key vẫn được giữ an toàn).",
            ip_address=_client_ip(request),
        )
    return {"ok": True}


@bot_router.get("/saved-keys")
def bot_get_saved_keys(ctx: Dict[str, Any] = Depends(_require_auth)):
    return {"saved_keys": list_saved_keys(ctx["user"]["id"])}


@bot_router.post("/accounts/{account_id}/credentials/reuse")
def bot_reuse_saved_key(
    account_id: str,
    req: ReuseSavedKeyRequest,
    request: Request,
    ctx: Dict[str, Any] = Depends(_require_auth),
):
    existing = _get_account_or_404(account_id, ctx["user"]["id"])
    if "BINANCE" not in str(existing.get("exchange") or "").upper() and str(existing.get("market") or "").upper() != "CRYPTO":
        raise HTTPException(
            status_code=400,
            detail="Tài khoản này thuộc sàn Exness CFD / Cổ phiếu (không phải Binance Crypto) nên không dùng API Key Binance.",
        )
    sk_meta = get_saved_key_meta(ctx["user"]["id"], req.saved_key_id)
    if not sk_meta:
        raise HTTPException(status_code=404, detail="Không tìm thấy API Key đã lưu trong Kho Key của bạn.")
    if ctx["user"].get("totp_enabled") or ctx["user"].get("pin_hash"):
        _verify_sensitive_action(
            ctx["user"],
            req.confirm_code,
            ip_address=_client_ip(request),
            action_label=f"dùng lại API Key ({sk_meta['api_key_mask']}) cho '{existing['name']}'",
        )
    meta = attach_saved_key_to_account(
        user_id=ctx["user"]["id"],
        account_id=account_id,
        saved_key_id=req.saved_key_id,
        key_label=req.key_label,
        permissions_note=req.permissions_note,
    )
    if not meta:
        raise HTTPException(status_code=404, detail="Không thể gắn API Key đã lưu vào tài khoản này.")
    refreshed = get_account(account_id, ctx["user"]["id"]) or existing
    append_audit_log(
        user_id=ctx["user"]["id"],
        account_id=account_id,
        event_type="VAULT_CREDENTIALS_REUSED",
        severity="WARN",
        ip_address=_client_ip(request),
        summary=f"Đã gắn lại API Key ({meta['api_key_mask']} · {meta.get('env', 'LIVE')}) từ Kho Key cho '{existing['name']}'.",
    )
    notify_security_event(
        ctx["user"]["id"],
        "🔑 Dùng lại API Key từ Kho Key",
        f"Tài khoản: {existing['name']}\nKey mask: {meta['api_key_mask']} ({meta.get('env', 'LIVE')}) · Write-Only AES-256-GCM.",
        ip_address=_client_ip(request),
    )
    return {
        "credentials": meta,
        "account": refreshed,
        "message": f"Đã gắn lại API Key {meta['api_key_mask']} từ Kho Key thành công (không cần tạo lại API trên Binance)!",
    }


@bot_router.post("/saved-keys/{saved_key_id}/delete")
def bot_delete_saved_key_route(
    saved_key_id: str,
    req: DeleteSavedKeyRequest,
    request: Request,
    ctx: Dict[str, Any] = Depends(_require_auth),
):
    sk_meta = get_saved_key_meta(ctx["user"]["id"], saved_key_id)
    if not sk_meta:
        raise HTTPException(status_code=404, detail="Không tìm thấy API Key này trong Kho Key.")
    if ctx["user"].get("totp_enabled") or ctx["user"].get("pin_hash"):
        _verify_sensitive_action(
            ctx["user"],
            req.confirm_code,
            ip_address=_client_ip(request),
            action_label=f"xóa vĩnh viễn API Key ({sk_meta['api_key_mask']}) khỏi Kho Key",
        )
    deleted = delete_saved_key(ctx["user"]["id"], saved_key_id)
    append_audit_log(
        user_id=ctx["user"]["id"],
        event_type="SAVED_KEY_DELETED",
        severity="WARN",
        ip_address=_client_ip(request),
        summary=f"Đã xóa vĩnh viễn API Key ({sk_meta['api_key_mask']} · {sk_meta['env']}) khỏi Kho Key tái sử dụng.",
    )
    return {"ok": True, "deleted": deleted}


@bot_router.post("/accounts/{account_id}/toggle-lock")
def bot_toggle_lock(
    account_id: str,
    request: Request,
    req: Optional[ToggleLockRequest] = None,
    ctx: Dict[str, Any] = Depends(_require_auth),
):
    existing = _get_account_or_404(account_id, ctx["user"]["id"])
    new_locked = not existing["is_locked"]
    # Locking stays 1-click instant (emergency safety brake);
    # UNLOCKING an active LIVE wallet requires PIN/2FA so a hijacked tab cannot silently re-enable real-money trading!
    if (not new_locked) and existing.get("mode") == "LIVE" and (ctx["user"].get("totp_enabled") or ctx["user"].get("pin_hash")):
        _verify_sensitive_action(
            ctx["user"],
            req.confirm_code if req else None,
            ip_address=_client_ip(request),
            action_label=f"mở khóa ví LIVE '{existing['name']}'",
        )
    updated = update_account(account_id, ctx["user"]["id"], {"is_locked": new_locked})
    append_audit_log(
        user_id=ctx["user"]["id"],
        account_id=account_id,
        event_type="ACCOUNT_LOCK_TOGGLED",
        severity="WARN" if new_locked or existing.get("mode") == "LIVE" else "INFO",
        ip_address=_client_ip(request),
        summary=(
            f"Đã KHÓA giao dịch '{updated['name']}' (vẫn gửi thông báo tín hiệu 24/7)."
            if new_locked
            else f"Đã MỞ KHÓA giao dịch '{updated['name']}'."
        ),
    )
    if existing.get("mode") == "LIVE":
        notify_security_event(
            ctx["user"]["id"],
            "🔒 Đã KHÓA ví LIVE" if new_locked else "🔓 Đã MỞ KHÓA ví LIVE",
            f"Ví '{updated['name']}' vừa chuyển trạng thái sang {'KHÓA (chỉ cảnh báo)' if new_locked else 'MỞ KHÓA (cho phép khớp lệnh)'}.",
            ip_address=_client_ip(request),
        )
    return {"account": updated}


# ---------------------------------------------------------------------------
# 3. Overview, Paper Execution Cycle, Positions, Orders, Signals & Panic Close
# ---------------------------------------------------------------------------

_LAST_OV_SNAP_TS: Dict[str, float] = {}


@bot_router.get("/overview")
def bot_overview(ctx: Dict[str, Any] = Depends(_require_auth)):
    uid = ctx["user"]["id"]
    now_ov = time.time()
    # Coalesce all overview DB reads into ONE single vault_batch (1 Supabase check instead of 11-16!)
    # and throttle opportunistic daily equity snapshot writes to once/15 min so 60s UI auto-refresh
    # never spams Supabase PATCHes or causes OCC conflicts with the 24/7 Cron / MT5 EA!
    with vault_batch(force_pull=False):
        with _MT5_CACHE_LOCK:
            last_snap = float(_LAST_OV_SNAP_TS.get(uid, 0.0))
        if (now_ov - last_snap) >= 900.0:
            try:
                record_user_equity_snapshots(uid)
                with _MT5_CACHE_LOCK:
                    _LAST_OV_SNAP_TS[uid] = now_ov
            except Exception:
                pass
        try:
            check_and_alert_cron_stale()
        except Exception:
            pass
        accounts = list_accounts(uid)
        open_positions = list_positions(uid, status="OPEN")
        raw_closed_positions = list_positions(uid, status="CLOSED")
        closed_positions = [
            p for p in raw_closed_positions
            if str(p.get("exit_reason") or "") not in ("MT5_OPEN_REJECTED", "MT5_OPEN_EXPIRED_TTL", "MT5_OPEN_UNACKED_EXPIRED")
        ]
        recent_signals = list_signals(uid, limit=25)
        slippage_stats = get_slippage_summary(uid, days=30)

    def _summarize_zone(zone_accounts):
        acct_ids = {str(a.get("id") or "") for a in zone_accounts}
        z_open = [p for p in open_positions if str(p.get("account_id") or "") in acct_ids]
        z_closed = [p for p in closed_positions if str(p.get("account_id") or "") in acct_ids]
        z_cap = sum(float(a["capital_usd"]) for a in zone_accounts)
        z_eq = sum(float(a["live_equity_usd"]) for a in zone_accounts)
        z_unr = sum(float(a["unrealized_pnl_usd"]) for a in zone_accounts)
        z_real = sum(float(a.get("realized_pnl_usd") or 0.0) for a in zone_accounts)
        z_pnl = round(z_real + z_unr, 2)
        z_basis = sum(max(float(a["live_equity_usd"]) - float(a.get("total_pnl_usd") or 0.0), 0.0) for a in zone_accounts)
        if z_basis <= 0:
            z_basis = z_cap
        z_wins = sum(1 for p in z_closed if float(p.get("realized_pnl_usd") or 0.0) > 0)
        z_wr = round((z_wins / len(z_closed)) * 100.0, 1) if z_closed else 0.0
        z_long = sum(1 for p in z_open if p["side"] == "LONG")
        z_short = sum(1 for p in z_open if p["side"] == "SHORT")
        live_active = sum(1 for a in zone_accounts if a["mode"] == "LIVE" and not a["is_locked"] and not a["is_paused"])
        paper_active = sum(1 for a in zone_accounts if a["mode"] != "LIVE" and not a["is_locked"] and not a["is_paused"])
        return {
            "accounts_count": len(zone_accounts),
            "live_accounts_count": sum(1 for a in zone_accounts if a["mode"] == "LIVE"),
            "paper_accounts_count": sum(1 for a in zone_accounts if a["mode"] != "LIVE"),
            "active_live_count": live_active,
            "active_paper_count": paper_active,
            "active_total_count": live_active + paper_active,
            "locked_count": sum(1 for a in zone_accounts if a["is_locked"]),
            "total_capital_usd": round(z_cap, 2),
            "total_live_equity_usd": round(z_eq, 2),
            "total_pnl_usd": z_pnl,
            "total_pnl_pct": round((z_pnl / z_basis) * 100.0, 2) if z_basis > 0 else 0.0,
            "total_unrealized_pnl_usd": round(z_unr, 2),
            "total_realized_pnl_usd": round(z_real, 2),
            "open_positions_count": len(z_open),
            "open_long_count": z_long,
            "open_short_count": z_short,
            "closed_trades_count": len(z_closed),
            "win_rate_pct": z_wr,
        }

    live_accounts = [a for a in accounts if str(a.get("mode") or "").upper() == "LIVE"]
    test_accounts = [a for a in accounts if str(a.get("mode") or "").upper() != "LIVE"]
    summary_all = _summarize_zone(accounts)
    summary_live = _summarize_zone(live_accounts)
    summary_test = _summarize_zone(test_accounts)

    return {
        "summary": summary_all,
        "summary_by_zone": {
            "ALL": summary_all,
            "LIVE": summary_live,
            "TEST": summary_test,
        },
        "accounts": accounts,
        "sizing_profiles": list(SIZING_PROFILES.values()),
        "open_positions": open_positions,
        "recent_signals": recent_signals,
        "slippage_stats": slippage_stats,
        "telegram_configured": bool(ctx["user"].get("telegram_bot_token_enc") and ctx["user"].get("telegram_chat_id")),
        "storage": get_storage_status(),
    }


@bot_router.post("/run-cycle")
def bot_run_cycle(account_id: Optional[str] = Query(default=None), ctx: Dict[str, Any] = Depends(_require_auth)):
    def _record_manual_scan(cycle_res: Dict[str, Any]) -> None:
        tgt_n = int(cycle_res.get("target_symbols") or cycle_res.get("scanned_symbols") or 0)
        if not account_id:
            record_auto_scan_run("Manual Full Scan", cycle_res)
        append_audit_log(
            user_id=ctx["user"]["id"],
            account_id=account_id or "",
            event_type="BOT_SCAN_CYCLE",
            severity="INFO",
            summary=f"Quét live {cycle_res['scanned_symbols']}/{tgt_n} mã: {cycle_res['signals_found']} tín hiệu, mở {cycle_res['opened']} / đóng {cycle_res['closed']} lệnh.",
            detail=cycle_res,
        )

    res = run_bot_cycle(
        user_id=ctx["user"]["id"],
        account_id=account_id,
        on_before_lease_release=_record_manual_scan,
    )
    return res


@bot_router.get("/positions")
def bot_get_positions(
    account_id: Optional[str] = Query(default=None),
    status: str = Query(default="OPEN"),
    ctx: Dict[str, Any] = Depends(_require_auth),
):
    return {"positions": list_positions(ctx["user"]["id"], account_id=account_id, status=status)}


@bot_router.post("/positions/{position_id}/close")
def bot_close_position(
    position_id: str,
    request: Request,
    confirm_code: Optional[str] = Query(default=None),
    ctx: Dict[str, Any] = Depends(_require_auth),
):
    open_rows = list_positions(ctx["user"]["id"], status="OPEN")
    pos_row = next((p for p in open_rows if p.get("id") == position_id), None)
    if pos_row and pos_row.get("account_id"):
        acct_row = get_account(str(pos_row["account_id"]), ctx["user"]["id"])
        if acct_row and _is_live_zone_acct(acct_row) and (ctx["user"].get("totp_enabled") or ctx["user"].get("pin_hash")):
            _verify_sensitive_action(
                ctx["user"],
                confirm_code,
                ip_address=_client_ip(request),
                action_label=f"đóng tay lệnh LIVE {pos_row.get('symbol', '')}",
            )
    closed = close_position_manual(ctx["user"]["id"], position_id)
    if not closed:
        raise HTTPException(status_code=404, detail="Không tìm thấy vị thế đang mở.")
    if closed.get("exchange_close_failed"):
        raise HTTPException(
            status_code=502,
            detail=f"Chưa đóng được trên sàn Binance: {closed.get('error', '')}. Vị thế vẫn giữ OPEN để đảm bảo an toàn — hãy thử lại hoặc đóng tay trên app Binance!",
        )
    return {"closed": closed}


@bot_router.post("/panic-close")
def bot_panic_close(req: PanicCloseRequest, request: Request, ctx: Dict[str, Any] = Depends(_require_auth)):
    _verify_sensitive_action(
        ctx["user"],
        req.confirm_code,
        req.confirm_text,
        ip_address=_client_ip(request),
        action_label="PANIC CLOSE ALL",
    )
    return panic_close_accounts(ctx["user"]["id"], account_id=req.account_id, ip_address=_client_ip(request))


@bot_router.get("/orders")
def bot_get_orders(
    account_id: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=300),
    ctx: Dict[str, Any] = Depends(_require_auth),
):
    return {"orders": list_orders(ctx["user"]["id"], account_id=account_id, limit=limit)}


@bot_router.get("/signals")
def bot_get_signals(
    limit: int = Query(default=60, ge=1, le=250),
    ctx: Dict[str, Any] = Depends(_require_auth),
):
    return {"signals": list_signals(ctx["user"]["id"], limit=limit)}


@bot_router.get("/audit-logs")
def bot_get_audit_logs(
    limit: int = Query(default=80, ge=1, le=300),
    ctx: Dict[str, Any] = Depends(_require_auth),
):
    return {"logs": list_audit_logs(ctx["user"]["id"], limit=limit)}


# ---------------------------------------------------------------------------
# 4. Independent Telegram Notifier Endpoints
# ---------------------------------------------------------------------------

@bot_router.post("/telegram/config")
def bot_telegram_config(req: TelegramConfigRequest, request: Request, ctx: Dict[str, Any] = Depends(_require_auth)):
    user = ctx["user"]
    ip = _client_ip(request)
    if user.get("totp_enabled") or user.get("pin_hash"):
        _verify_sensitive_action(
            user,
            req.confirm_code,
            ip_address=ip,
            action_label="cập nhật cấu hình Telegram",
        )
    old_tg = get_user_telegram_credentials(user["id"])
    new_token_supplied = bool((req.bot_token or "").strip())
    new_chat_id = req.chat_id.strip() if req.chat_id is not None else old_tg.get("chat_id", "")
    chat_changed = (req.chat_id is not None) and (new_chat_id != (old_tg.get("chat_id") or ""))
    token_changed = new_token_supplied and ((req.bot_token or "").strip() != (old_tg.get("bot_token") or ""))
    sec_disabled = (req.notify_security is False) and bool(old_tg.get("notify_security", True))
    sensitive_tg_change = bool(token_changed or chat_changed or sec_disabled)

    if sensitive_tg_change and old_tg.get("bot_token") and old_tg.get("chat_id"):
        change_notes = []
        if token_changed:
            change_notes.append("đổi Bot Token")
        if chat_changed:
            change_notes.append(f"đổi Chat ID → {new_chat_id or '(trống)'}")
        if sec_disabled:
            change_notes.append("tắt Cảnh báo Bảo mật")
        send_telegram_raw(
            old_tg["bot_token"],
            old_tg["chat_id"],
            (
                "<b>🚨 CẢNH BÁO BẢO MẬT: CẤU HÌNH TELEGRAM VỪA THAY ĐỔI</b>\n"
                f"Thao tác: {', '.join(change_notes)}\n"
                f"🌐 IP: <code>{ip}</code>\n"
                "<i>Nếu không phải bạn, hãy đăng nhập ngay, bấm Đăng xuất mọi thiết bị và đổi mật khẩu + 2FA!</i>"
            ),
        )

    updated = update_user_telegram(
        user_id=user["id"],
        bot_token=req.bot_token,
        chat_id=req.chat_id,
        notify_security=req.notify_security,
        notify_signals=req.notify_signals,
        notify_trades=req.notify_trades,
    )
    append_audit_log(
        user_id=user["id"],
        event_type="TELEGRAM_CONFIG_UPDATED",
        severity="WARN" if sensitive_tg_change else "INFO",
        ip_address=ip,
        summary=f"Cập nhật kênh thông báo Telegram độc lập (Chat ID: {updated.get('telegram_chat_id') or 'chưa đặt'}).",
    )
    return {"user": _sanitize_user(updated), "message": "Đã lưu cấu hình Telegram (Bot Token được mã hóa AES-256-GCM)."}


@bot_router.post("/telegram/test")
def bot_telegram_test(req: TelegramTestRequest, ctx: Dict[str, Any] = Depends(_require_auth)):
    ok, msg = send_test_telegram(ctx["user"]["id"], req.bot_token, req.chat_id)
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    return {"ok": True, "message": msg}


class TelegramWebhookSetupRequest(BaseModel):
    enable: bool = Field(default=True)
    base_url: Optional[str] = Field(default=None, max_length=300)
    confirm_code: Optional[str] = Field(default=None)


@bot_router.post("/telegram/webhook-setup")
def bot_telegram_webhook_setup(
    req: TelegramWebhookSetupRequest,
    request: Request,
    ctx: Dict[str, Any] = Depends(_require_auth),
):
    """Enables or disables instant 2-way Telegram Webhook for the authenticated user (locked to server origin)."""
    uid = ctx["user"]["id"]
    if ctx["user"].get("totp_enabled") or ctx["user"].get("pin_hash"):
        _verify_sensitive_action(
            ctx["user"],
            req.confirm_code,
            ip_address=_client_ip(request),
            action_label="cấu hình Telegram Webhook",
        )
    creds = get_user_telegram_credentials(uid)
    tok = str(creds.get("bot_token") or "").strip()
    if not tok:
        raise HTTPException(status_code=400, detail="Vui lòng lưu Telegram Bot Token & Chat ID trước.")
    if not req.enable:
        ok, msg = delete_telegram_webhook(tok)
        if not ok:
            raise HTTPException(status_code=400, detail=msg)
        set_runtime_setting(f"tg_webhook_enabled:{uid}", "0")
        append_audit_log(user_id=uid, event_type="TELEGRAM_WEBHOOK_DISABLED", severity="INFO", ip_address=_client_ip(request), summary=msg)
        return {"ok": True, "enabled": False, "message": msg}

    # Security: NEVER trust an arbitrary attacker-supplied base_url (could hijack webhook + secret!).
    # Always resolve in strict priority order: VERCEL_PROJECT_PRODUCTION_URL -> ALLOWED_ORIGINS -> req_origin -> VERCEL_URL.
    trusted_ordered: List[str] = []
    def _add_trusted(u: str) -> None:
        cleaned = (u or "").strip().rstrip("/")
        if cleaned and not cleaned.startswith("https://"):
            cleaned = f"https://{cleaned.lstrip('/')}" if not cleaned.startswith("http://") else ""
        if cleaned.startswith("https://") and cleaned not in trusted_ordered:
            trusted_ordered.append(cleaned)

    _add_trusted(os.environ.get("VERCEL_PROJECT_PRODUCTION_URL") or "")
    for orig in (os.environ.get("ALLOWED_ORIGINS") or "").split(","):
        if orig.strip().startswith("https://"):
            _add_trusted(orig)
    req_origin = str(request.base_url).rstrip("/")
    if req_origin.startswith("https://"):
        _add_trusted(req_origin)
    _add_trusted(os.environ.get("VERCEL_URL") or "")
    trusted_hosts = set(trusted_ordered)

    cand_base = (req.base_url or "").strip().rstrip("/")
    if cand_base and trusted_hosts and cand_base not in trusted_hosts:
        raise HTTPException(status_code=400, detail="URL Webhook phải khớp tên miền HTTPS chính thức của máy chủ.")
    raw_base = cand_base if (cand_base and cand_base in trusted_hosts) else (trusted_ordered[0] if trusted_ordered else req_origin)
    if not raw_base.startswith("https://"):
        raise HTTPException(
            status_code=400,
            detail="Webhook tức thì cần URL HTTPS công khai (VD bản web Vercel). Trên máy local, Bot đã tự chạy chế độ polling 2 chiều không cần bật Webhook!",
        )
    webhook_url = f"{raw_base}/api/bot/telegram/webhook/{uid}"
    secret_tok = derive_webhook_secret(tok)
    ok, msg = set_telegram_webhook(tok, webhook_url, secret_token=secret_tok)
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    set_runtime_setting(f"tg_webhook_enabled:{uid}", "1")
    append_audit_log(user_id=uid, event_type="TELEGRAM_WEBHOOK_ENABLED", severity="INFO", ip_address=_client_ip(request), summary=f"Đã bật Telegram Webhook 2 chiều: {webhook_url}")
    return {"ok": True, "enabled": True, "webhook_url": webhook_url, "message": msg}


@bot_router.post("/telegram/webhook/{user_id}")
async def bot_telegram_webhook_receive(
    user_id: str,
    request: Request,
    x_telegram_bot_api_secret_token: Optional[str] = Header(default=None),
):
    """Receives instant 2-way Telegram commands via Webhook (HMAC secret checked BEFORE JSON body parse + atomic vault + deferred TG)."""
    provided = str(x_telegram_bot_api_secret_token or "").strip()

    def _verify_webhook_secret() -> None:
        pull_vault_if_needed(get_db_path(), force=False)
        init_bot_db()
        creds = get_user_telegram_credentials(user_id)
        tok = str(creds.get("bot_token") or "").strip()
        if not tok:
            raise HTTPException(status_code=404, detail="Telegram chưa cấu hình.")
        expected = derive_webhook_secret(tok)
        if not expected or not provided or not hmac.compare_digest(provided, expected):
            raise HTTPException(status_code=403, detail="Invalid Telegram webhook secret.")

    await run_in_threadpool(_verify_webhook_secret)
    try:
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError("body must be JSON object")
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid Telegram webhook JSON payload.")

    msg_obj = body.get("message") or {}
    txt = str(msg_obj.get("text") or "").strip()
    from_cid = str((msg_obj.get("chat") or {}).get("id") or "").strip()
    if not txt or not from_cid:
        return {"ok": True, "handled": False}

    def _exec_cmd() -> Dict[str, Any]:
        with defer_telegram_notifications():
            return run_vault_atomic(lambda: handle_telegram_command(user_id, from_cid, txt), max_retries=2)

    try:
        res = await run_in_threadpool(_exec_cmd)
    except VaultOccConflictError:
        return JSONResponse(status_code=503, content={"ok": False, "handled": False, "retryable": True})
    return {"ok": True, **res}


# ---------------------------------------------------------------------------
# 5. Binance Testnet / Live Connection Test & 24/7 Auto-Scheduler Control
# ---------------------------------------------------------------------------

@bot_router.post("/accounts/{account_id}/test-exchange")
def bot_test_exchange(
    account_id: str,
    request: Request,
    env: Optional[str] = Query(default=None),
    ctx: Dict[str, Any] = Depends(_require_auth),
):
    acct = _get_account_or_404(account_id, ctx["user"]["id"])
    if "BINANCE" not in str(acct.get("exchange") or "").upper() and str(acct.get("market") or "").upper() != "CRYPTO":
        raise HTTPException(
            status_code=400,
            detail="Ví này giao dịch Vàng/Bạc hoặc Cổ phiếu (Exness CFD), không hỗ trợ API Binance. Vàng/Bạc chạy Paper + gửi tín hiệu Telegram để khớp trên Exness!",
        )
    if not acct.get("credentials", {}).get("configured"):
        raise HTTPException(status_code=400, detail="Tài khoản chưa gắn API Key trong két sắt mã hóa.")
    is_live_tagged = (
        str(acct.get("mode") or "").upper() == "LIVE"
        or "LIVE" in str(acct.get("name") or "").upper()
        or "LIVE" in str(acct.get("credentials", {}).get("permissions_note") or "").upper()
    )
    test_mode = str(env).upper() if env and str(env).upper() in ("LIVE", "TESTNET") else ("LIVE" if is_live_tagged else "TESTNET")
    res = test_binance_connection(account_id, test_mode)
    append_audit_log(
        user_id=ctx["user"]["id"],
        account_id=account_id,
        event_type="EXCHANGE_CONNECTION_TEST",
        severity="WARN" if res.get("withdraw_warning") else ("INFO" if res.get("ok") else "WARN"),
        ip_address=_client_ip(request),
        summary=res.get("message", "Test kết nối sàn Binance"),
    )
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("message", "Lỗi kết nối Binance"))
    return res


@bot_router.post("/accounts/{account_id}/sync-exchange")
def bot_sync_exchange(
    account_id: str,
    request: Request,
    ctx: Dict[str, Any] = Depends(_require_auth),
):
    """
    On-demand Real-Money Exchange Reconciliation:
    Syncs real USDT wallet balance, detects deposits/withdrawals safely (no false Drawdown breaker),
    reconciles any positions closed externally on Binance, and restores missing server STOP_MARKET orders!
    """
    acct = _get_account_or_404(account_id, ctx["user"]["id"])
    if "BINANCE" not in str(acct.get("exchange") or "").upper() and str(acct.get("market") or "").upper() != "CRYPTO":
        raise HTTPException(
            status_code=400,
            detail="Ví này chạy Exness CFD / Cổ phiếu (không dùng API Binance).",
        )
    if not acct.get("credentials", {}).get("configured"):
        raise HTTPException(status_code=400, detail="Chưa gắn API Key Binance cho ví này.")
    if str(acct.get("mode") or "").upper() not in ("TESTNET", "LIVE"):
        raise HTTPException(
            status_code=400,
            detail="Hãy chuyển chế độ ví sang TESTNET (Demo) hoặc LIVE trước khi đồng bộ số dư trực tiếp từ sàn!",
        )

    def _apply_sync():
        a_cur = get_account(account_id, ctx["user"]["id"]) or acct
        r_sync = reconcile_binance_account(a_cur)
        if not r_sync.get("ok"):
            return {"ok": False, "rec": r_sync, "account": a_cur}
        ref = get_account(account_id, ctx["user"]["id"]) or a_cur
        append_audit_log(
            user_id=ctx["user"]["id"],
            account_id=account_id,
            event_type="EXCHANGE_MANUAL_SYNC",
            severity="INFO",
            ip_address=_client_ip(request),
            summary=(
                f"Đồng bộ sàn Binance ({ref['name']}): Số dư ${r_sync['usdt_wallet_balance']:,.2f} · "
                f"Khả dụng ${r_sync['usdt_available_balance']:,.2f} · Đóng ngoài: {r_sync['closed_externally']} · SL khôi phục: {r_sync['sl_restored']}."
            ),
        )
        return {"ok": True, "rec": r_sync, "account": ref}

    sync_out = run_vault_atomic(_apply_sync, max_retries=3)
    rec = sync_out["rec"]
    if not sync_out.get("ok"):
        raise HTTPException(status_code=400, detail=rec.get("error", "Không đồng bộ được sàn Binance."))
    return {"ok": True, "sync": rec, "account": sync_out["account"]}


# ---------------------------------------------------------------------------
# 5b. Universal Balance Adjust (Exness/Stocks/Paper) & Exness MT5 EA Bridge
# ---------------------------------------------------------------------------

@bot_router.post("/accounts/{account_id}/adjust-balance")
def bot_adjust_balance(
    account_id: str,
    req: BalanceAdjustRequest,
    request: Request,
    ctx: Dict[str, Any] = Depends(_require_auth),
):
    act = str(req.action or "").upper().strip()
    if act not in ("DEPOSIT", "WITHDRAWAL", "SET_BALANCE"):
        raise HTTPException(status_code=400, detail="Hành động không hợp lệ (DEPOSIT / WITHDRAWAL / SET_BALANCE).")
    existing_bal = _get_account_or_404(account_id, ctx["user"]["id"])
    if _is_live_zone_acct(existing_bal) and (ctx["user"].get("totp_enabled") or ctx["user"].get("pin_hash")):
        _verify_sensitive_action(
            ctx["user"],
            req.confirm_code,
            ip_address=_client_ip(request),
            action_label=f"điều chỉnh số dư ví LIVE '{existing_bal['name']}'",
        )
    res = adjust_account_balance(account_id, ctx["user"]["id"], act, req.amount_usd)
    if not res:
        raise HTTPException(status_code=404, detail="Không tìm thấy tài khoản Bot.")
    acct = res["account"]
    delta = float(res["delta_usd"])
    label = (
        f"Nạp thêm +${abs(delta):,.2f}"
        if act == "DEPOSIT"
        else (f"Rút bớt -${abs(delta):,.2f}" if act == "WITHDRAWAL" else f"Khớp số dư sàn = ${res['new_equity_usd']:,.2f} ({delta:+,.2f}$)")
    )
    note_suffix = f" ({req.note.strip()})" if req.note and req.note.strip() else ""
    summary = f"💵 {label} cho '{acct['name']}' → Vốn/Số dư mới: ${res['new_equity_usd']:,.2f} (không ảnh hưởng Drawdown){note_suffix}."
    append_audit_log(
        user_id=ctx["user"]["id"],
        account_id=account_id,
        event_type=f"BALANCE_{act}",
        severity="INFO",
        ip_address=_client_ip(request),
        summary=summary,
        detail={"delta_usd": round(delta, 2), "action": act, "new_equity_usd": float(res["new_equity_usd"])},
    )
    return {"ok": True, "account": acct, "delta_usd": delta, "message": summary}


_ALLOC_PILLARS = [
    {
        "strategy": "bot_gold_4h1d_keltner",
        "rank": "🏆 TOP 1",
        "title": "Vàng & Bạc (DUAL88 + BullMR + DXY/TNX 0.40× + Carver VolFloor · x8 · R3% · 0 Liq)",
        "exchange": "EXNESS_CFD",
        "market": "GOLD",
        "weight_global": 0.30,
        "default_name_test": "🏆 TOP 1 · Vàng & Bạc (x8 · R3%)",
        "default_name_live": "💰 LIVE · Exness Vàng & Bạc",
        "default_leverage": 8.0,
        "default_risk_pct": 3.0,
        "default_direction": "BOTH",
    },
    {
        "strategy": "bot_crypto_1d_supertrend",
        "rank": "🥈 TOP 2",
        "title": "Crypto Top-50 (2 Chiều · Beta60 + YZ Floor + HouseMoney · S3% · StepSL · TP4R · 0 Liq)",
        "exchange": "BINANCE_FUTURES",
        "market": "CRYPTO",
        "weight_global": 0.40,
        "default_name_test": "🥈 TOP 2 · Crypto Top-50 (x2/x1.5 · R3%)",
        "default_name_live": "💰 LIVE · Binance Crypto Top-50",
        "default_leverage": 2.0,
        "default_risk_pct": 3.0,
        "default_direction": "BOTH",
    },
    {
        "strategy": "us_mega15_1d_rsi2",
        "rank": "🥉 TOP 3",
        "title": "Cổ phiếu Mỹ Top-120 (Slot2× + Prado Meta ±30% + Breadth + YZ Blend + Thoát >High[-1] · x2 · R3%)",
        "exchange": "EXNESS_CFD",
        "market": "US_STOCK",
        "weight_global": 0.30,
        "default_name_test": "🥉 TOP 3 · Cổ phiếu Mỹ Top-120 (x2 · R3%)",
        "default_name_live": "💰 LIVE · Exness Cổ phiếu Mỹ Top-120",
        "default_leverage": 2.0,
        "default_risk_pct": 3.0,
        "default_direction": "LONG",
    },
]


@bot_router.post("/accounts/apply-sizing-profile")
def bot_apply_sizing_profile(
    req: ApplySizingProfileRequest,
    request: Request,
    ctx: Dict[str, Any] = Depends(_require_auth),
):
    """
    Atomically applies the unified V3.1 Zero-Liquidation default parameters (and optional clean V3.1 wallet titles)
    across all matching 3-pillar accounts in the requested zone (LIVE | TEST | ALL).
    Enforces PIN/2FA Zero-Trust confirmation whenever any target account is in LIVE mode.
    Never modifies open positions, API keys, MT5 bridge tokens, or trading mode/direction.
    """
    raw_pid = str(req.profile or "V31_STANDARD").upper().strip()
    prof_id = "V31_STANDARD" if raw_pid in ("V31_STANDARD", "P6_GOLDEN_0LIQ", "DEFAULT") else raw_pid
    if prof_id not in SIZING_PROFILES:
        raise HTTPException(
            status_code=400,
            detail=f"Hồ sơ cấu hình không hợp lệ ({', '.join(SIZING_PROFILES.keys())}).",
        )
    prof = SIZING_PROFILES[prof_id]
    zone = str(req.zone or "LIVE").upper().strip()
    if zone not in ("LIVE", "TEST", "ALL"):
        zone = "LIVE"

    uid = ctx["user"]["id"]
    ip = _client_ip(request)
    all_accts = list_accounts(uid)
    targets = [
        a for a in all_accts
        if (
            zone == "ALL"
            or (zone == "LIVE" and _is_live_zone_acct(a))
            or (zone == "TEST" and not _is_live_zone_acct(a))
        )
        and str(a.get("strategy") or "") in prof["pillars"]
    ]
    if not targets:
        raise HTTPException(
            status_code=404,
            detail=f"Không tìm thấy ví nào trong khu vực {zone} thuộc 3 trụ chính (Vàng/Crypto/CP Mỹ).",
        )

    touches_live = any(str(a.get("mode") or "").upper() == "LIVE" for a in targets)
    if touches_live and (ctx["user"].get("totp_enabled") or ctx["user"].get("pin_hash")):
        _verify_sensitive_action(
            ctx["user"],
            req.confirm_code,
            ip_address=ip,
            action_label=f"đồng bộ {prof['short_label']} cho ví LIVE",
        )

    changes: List[Dict[str, Any]] = []
    _NUMERIC_KEYS = ("risk_per_trade_pct", "leverage", "daily_max_loss_pct", "max_dd_pct", "max_funding_rate_8h")

    def _apply_all() -> List[Dict[str, Any]]:
        updated_accts: List[Dict[str, Any]] = []
        for a in targets:
            sid = str(a["strategy"])
            p_cfg = dict(prof["pillars"][sid])
            _validate_strategy_leverage(sid, float(p_cfg["leverage"]))
            diff_fields: Dict[str, Any] = {}
            for k in _NUMERIC_KEYS:
                if k not in p_cfg:
                    continue
                v = p_cfg[k]
                cur_v = a.get(k)
                if cur_v is None or abs(float(cur_v) - float(v)) > 1e-6:
                    diff_fields[k] = v
            if bool(req.rename_to_standard):
                std_name = str(p_cfg.get("default_name_live" if _is_live_zone_acct(a) else "default_name_test") or "").strip()
                if std_name and str(a.get("name") or "").strip() != std_name:
                    diff_fields["name"] = std_name
            if diff_fields:
                upd = update_account(a["id"], uid, diff_fields)
                updated_accts.append(upd)
                changes.append({
                    "account_id": a["id"],
                    "account_name": upd["name"],
                    "old_name": a["name"],
                    "strategy": sid,
                    "before": {k: a.get(k) for k in diff_fields},
                    "after": diff_fields,
                })
            else:
                updated_accts.append(a)
        if changes:
            summary_str = "; ".join(
                f"{c['account_name']}: R{c['after'].get('risk_per_trade_pct', c['before'].get('risk_per_trade_pct', '?'))}% / x{c['after'].get('leverage', c['before'].get('leverage', '?'))}"
                for c in changes
            )
            append_audit_log(
                user_id=uid,
                account_id=changes[0]["account_id"] if len(changes) == 1 else "",
                event_type="ACCOUNT_SIZING_PROFILE_APPLIED",
                severity="WARN" if touches_live else "INFO",
                ip_address=ip,
                summary=f"Đồng bộ {prof['short_label']} ({zone}) cho {len(changes)} ví: {summary_str}.",
                detail={"profile": prof_id, "zone": zone, "changes": changes},
            )
        return updated_accts

    updated_list = run_vault_atomic(_apply_all, max_retries=3)
    if touches_live and changes:
        lines = [
            f"Cấu hình mới: {prof['label']}",
            f"Khu vực: {zone} ({len(changes)} ví đã đồng bộ):",
        ]
        for c in changes:
            b_r = c["before"].get("risk_per_trade_pct")
            a_r = c["after"].get("risk_per_trade_pct")
            b_l = c["before"].get("leverage")
            a_l = c["after"].get("leverage")
            parts = []
            if a_r is not None:
                parts.append(f"Risk {b_r}% → {a_r}%")
            if a_l is not None:
                parts.append(f"Đòn bẩy x{b_l} → x{a_l}")
            if "max_dd_pct" in c["after"]:
                parts.append(f"MaxDD -{c['before'].get('max_dd_pct')}% → -{c['after']['max_dd_pct']}%")
            if "name" in c["after"]:
                parts.append(f"Đổi tên → {c['after']['name']}")
            lines.append(f"• {c['account_name']}: {', '.join(parts)}")
        lines.append("Các vị thế đang mở được giữ nguyên an toàn; các lệnh mới sẽ tự dùng cấu hình mới.")
        notify_security_event(uid, f"⚡ ĐÃ ĐỒNG BỘ {prof['short_label']} (LIVE)", "\n".join(lines), ip_address=ip)

    return {
        "ok": True,
        "profile": prof_id,
        "profile_label": prof["label"],
        "zone": zone,
        "updated_count": len(changes),
        "changes": changes,
        "accounts": updated_list,
        "message": (
            f"Đã đồng bộ {prof['short_label']} cho {len(changes)}/{len(targets)} ví ({zone})!"
            if changes
            else f"Tất cả {len(targets)} ví ({zone}) đã đang chạy đúng {prof['short_label']}!"
        ),
    }


def _is_live_zone_acct(a: Dict[str, Any]) -> bool:
    return (
        str(a.get("mode") or "").upper() == "LIVE"
        or "LIVE" in str(a.get("name") or "").upper()
        or "LIVE" in str((a.get("credentials") or {}).get("permissions_note") or "").upper()
    )


@bot_router.post("/accounts/auto-allocate")
def bot_auto_allocate(
    req: AutoAllocateRequest,
    request: Request,
    ctx: Dict[str, Any] = Depends(_require_auth),
):
    """
    Reads real synced balances from Binance & Exness MT5 (or custom total capital)
    and calculates / applies the optimal 3-pillar profit split:
      - 30% TOP 1 Gold & Silver (Exness)
      - 40% TOP 2 Crypto Top-50 (Binance Futures)
      - 30% TOP 3 US Stocks Top-120 (Exness)
    Uses compute_rebalance_plan() weights (default 30/40/30).
    """
    uid = ctx["user"]["id"]
    zone = "LIVE" if str(req.zone or "").upper() == "LIVE" else "TEST"
    if req.apply_changes and zone == "LIVE" and (ctx["user"].get("totp_enabled") or ctx["user"].get("pin_hash")):
        _verify_sensitive_action(
            ctx["user"],
            req.confirm_code,
            ip_address=_client_ip(request),
            action_label="áp dụng chia vốn lại cho khu vực LIVE",
        )
    mode = "CUSTOM_TOTAL" if str(req.allocation_mode or "").upper() == "CUSTOM_TOTAL" else "SYNCED_PER_EXCHANGE"

    all_accts = list_accounts(uid)
    zone_accts = [a for a in all_accts if (_is_live_zone_acct(a) if zone == "LIVE" else not _is_live_zone_acct(a))]

    # Sync real Binance balance first so observed numbers reflect live USDT wallet
    if req.sync_first:
        for a in zone_accts:
            ex = str(a.get("exchange") or "").upper()
            creds = a.get("credentials") or {}
            if "BINANCE" in ex and creds.get("configured") and str(a.get("mode") or "").upper() in ("TESTNET", "LIVE"):
                try:
                    reconcile_binance_account(a)
                except Exception:
                    pass
        all_accts = list_accounts(uid)
        zone_accts = [a for a in all_accts if (_is_live_zone_acct(a) if zone == "LIVE" else not _is_live_zone_acct(a))]

    # Pick one primary wallet per strategy in the zone (preferring live-synced & highest equity)
    primary_by_strat: Dict[str, Dict[str, Any]] = {}
    multi_warnings = []
    for p in _ALLOC_PILLARS:
        cands = [a for a in zone_accts if a.get("strategy") == p["strategy"]]
        if cands:
            cands.sort(
                key=lambda x: (
                    1 if x.get("last_exchange_sync_at") else 0,
                    float(x.get("exchange_wallet_usd") or x.get("equity_usd") or 0.0),
                ),
                reverse=True,
            )
            primary_by_strat[p["strategy"]] = cands[0]
            if len(cands) > 1:
                multi_warnings.append(f"{p['rank']} đang có {len(cands)} ví trùng chiến lược")

    # Observed Exness & Binance balances (from real exchange sync if available, else current bot equity)
    def _obs_bal(a: Optional[Dict[str, Any]]) -> Tuple[float, bool]:
        if not a:
            return 0.0, False
        if a.get("last_exchange_sync_at") and float(a.get("exchange_wallet_usd") or 0.0) > 0:
            return round(float(a["exchange_wallet_usd"]), 2), True
        return round(float(a.get("equity_usd") or a.get("capital_usd") or 0.0), 2), False

    gold_a = primary_by_strat.get("bot_gold_4h1d_keltner")
    us_a = primary_by_strat.get("us_mega15_1d_rsi2")
    gold_bal, gold_synced = _obs_bal(gold_a)
    us_bal, us_synced = _obs_bal(us_a)
    bin_bal, bin_synced = _obs_bal(primary_by_strat.get("bot_crypto_1d_supertrend"))
    # Avoid double-counting when Gold & US wallets connect to the exact same Exness MT5 login!
    shared_exness_info = (
        bool(gold_a and us_a and gold_synced and us_synced)
        and bool(str(gold_a.get("mt5_broker_info") or "").strip())
        and str(gold_a.get("mt5_broker_info") or "").strip() == str(us_a.get("mt5_broker_info") or "").strip()
    )
    exness_obs = round(max(gold_bal, us_bal), 2) if shared_exness_info else round(gold_bal + us_bal, 2)
    binance_obs = round(bin_bal, 2)

    exness_in = round(float(req.exness_total_usd), 2) if req.exness_total_usd is not None else exness_obs
    binance_in = round(float(req.binance_total_usd), 2) if req.binance_total_usd is not None else binance_obs
    total_in = (
        round(float(req.total_capital_usd), 2)
        if (mode == "CUSTOM_TOTAL" and req.total_capital_usd is not None and float(req.total_capital_usd) > 0)
        else round(exness_in + binance_in, 2)
    )

    rb_ref = compute_rebalance_plan(uid, zone=zone)
    tw_ref = rb_ref.get("target_weights") or {}
    w_gold = float(tw_ref.get("bot_gold_4h1d_keltner", 0.30))
    w_crypto = float(tw_ref.get("bot_crypto_1d_supertrend", 0.40))
    w_us = float(tw_ref.get("us_mega15_1d_rsi2", 0.30))
    w_exness = max(1e-6, w_gold + w_us)
    w_lbl = str(rb_ref.get("weights_label") or "30/40/30")
    ex_pct_lbl = round(w_exness * 100.0)
    bn_pct_lbl = round(w_crypto * 100.0)

    if mode == "CUSTOM_TOTAL":
        t_gold = round(total_in * w_gold, 2)
        t_crypto = round(total_in * w_crypto, 2)
        t_us = round(max(0.0, total_in - t_gold - t_crypto), 2)
        rebalance_advice = (
            f"Để đạt cấu trúc lợi nhuận mục tiêu {w_lbl} từ ${total_in:,.2f}: "
            f"nạp/giữ ${t_gold + t_us:,.2f} ({ex_pct_lbl}%) ở Exness và ${t_crypto:,.2f} ({bn_pct_lbl}%) ở Binance."
        )
    else:
        t_crypto = round(binance_in, 2)
        t_gold = round(exness_in * (w_gold / w_exness), 2)
        t_us = round(max(0.0, exness_in - t_gold), 2)
        ideal_exness = round(total_in * w_exness, 2)
        diff_ex = round(ideal_exness - exness_in, 2)
        if total_in <= 0:
            rebalance_advice = "Chưa có số dư sàn để chia — hãy nhập vốn hoặc bấm Test/Đồng bộ Binance & Exness."
        elif diff_ex > 100.0:
            rebalance_advice = (
                f"Binance đang chiếm {(binance_in/total_in)*100:.0f}% (cao hơn mục tiêu {bn_pct_lbl}%). "
                f"Để tối ưu Sharpe & giảm MaxDD ({w_lbl}), bạn có thể chuyển ~${diff_ex:,.0f} từ Binance sang Exness (hoặc nạp thêm vào Exness)."
            )
        elif diff_ex < -100.0:
            rebalance_advice = (
                f"Exness đang chiếm {(exness_in/total_in)*100:.0f}% (cao hơn mục tiêu {ex_pct_lbl}%). "
                f"Bạn có thể phân bổ thêm ~${abs(diff_ex):,.0f} sang Binance Futures để đạt tỷ trọng {w_lbl}."
            )
        else:
            rebalance_advice = f"Tuyệt vời! Tỷ trọng giữa Exness (~{ex_pct_lbl}%) & Binance (~{bn_pct_lbl}%) đang đúng vùng mục tiêu {w_lbl}."
    if multi_warnings:
        rebalance_advice = f"{rebalance_advice} (Lưu ý: {'; '.join(multi_warnings)} — Bot sẽ ưu tiên chia vốn vào ví chính; bạn nên xóa ví trùng để không chia đôi rủi ro)."

    targets = {
        "bot_gold_4h1d_keltner": t_gold,
        "bot_crypto_1d_supertrend": t_crypto,
        "us_mega15_1d_rsi2": t_us,
    }
    plan: List[Dict[str, Any]] = []
    updated_names: List[str] = []

    msg = f"Xem trước phân bổ vốn tối ưu ({w_lbl})."

    def _apply_auto_alloc() -> None:
        nonlocal plan, updated_names, msg
        plan = []
        updated_names = []
        for p in _ALLOC_PILLARS:
            sid = p["strategy"]
            target_usd = float(targets[sid])
            acct = primary_by_strat.get(sid)
            cur_usd = round(float(acct.get("equity_usd") or acct.get("capital_usd") or 0.0), 2) if acct else 0.0
            pct_of_total = round((target_usd / total_in) * 100.0, 1) if total_in > 0 else round(p["weight_global"] * 100.0, 1)
            synced_flag = bool(acct and acct.get("last_exchange_sync_at"))

            if req.apply_changes and target_usd >= 50.0:
                if not acct:
                    strat_cfg = STRATEGY_CATALOG[sid]
                    new_name = p["default_name_live"] if zone == "LIVE" else p["default_name_test"]
                    created = create_account(
                        uid,
                        {
                            "name": new_name,
                            "exchange": p["exchange"],
                            "mode": "PAPER",
                            "strategy": sid,
                            "market": p["market"],
                            "timeframe": strat_cfg["timeframe"],
                            "htf_timeframe": strat_cfg["htf_timeframe"],
                            "direction": p["default_direction"],
                            "capital_usd": round(target_usd, 2),
                            "leverage": float(p["default_leverage"]),
                            "max_slots": int(strat_cfg["default_slots"]),
                            "max_same_dir_slots": int(strat_cfg["default_same_dir"]),
                            "risk_per_trade_pct": float(p["default_risk_pct"]),
                            "cooldown_bars": int(strat_cfg["default_cooldown"]),
                            "spike_guard_atr": float(strat_cfg["default_spike_guard"]),
                        },
                    )
                    acct = created
                    updated_names.append(f"+Tạo {p['rank']} (${target_usd:,.0f})")
                else:
                    # If two wallets share ONE Exness login (or CUSTOM_TOTAL split), disable sync_exchange_balance
                    # so the next 10s MT5 heartbeat does NOT clobber the virtual split back to full shared equity!
                    need_virtual_split = (
                        (shared_exness_info and sid in ("bot_gold_4h1d_keltner", "us_mega15_1d_rsi2"))
                        or (mode == "CUSTOM_TOTAL" and bool(acct.get("sync_exchange_balance", True)))
                    )
                    if need_virtual_split and bool(acct.get("sync_exchange_balance", True)):
                        update_account(acct["id"], uid, {"sync_exchange_balance": False})
                    if abs(cur_usd - target_usd) >= 1.0:
                        adjust_account_balance(acct["id"], uid, "SET_BALANCE", round(target_usd, 2))
                    updated_names.append(f"{p['rank']} → ${target_usd:,.0f}")

            plan.append({
                "strategy": sid,
                "rank": p["rank"],
                "title": p["title"],
                "exchange": p["exchange"],
                "account_id": acct["id"] if acct else "",
                "account_name": acct["name"] if acct else (p["default_name_live"] if zone == "LIVE" else p["default_name_test"]),
                "exists": bool(acct),
                "synced_from_exchange": synced_flag,
                "current_usd": cur_usd,
                "target_usd": round(target_usd, 2),
                "pct_of_total": pct_of_total,
            })

        if req.apply_changes:
            msg = f"⚖️ Đã tự động phân bổ vốn tối ưu ({zone} · ${total_in:,.2f}): " + " · ".join(updated_names)
            append_audit_log(
                user_id=uid,
                event_type="AUTO_ALLOCATE_APPLIED",
                severity="INFO",
                ip_address=_client_ip(request),
                summary=msg,
                detail={"zone": zone, "mode": mode, "total_usd": total_in, "targets": targets},
            )

    if req.apply_changes:
        run_vault_atomic(_apply_auto_alloc, max_retries=3)
    else:
        _apply_auto_alloc()

    return {
        "ok": True,
        "zone": zone,
        "allocation_mode": mode,
        "applied": bool(req.apply_changes),
        "observed": {
            "exness_usd": exness_obs,
            "binance_usd": binance_obs,
            "exness_synced": bool(gold_synced or us_synced),
            "binance_synced": bool(bin_synced),
            "total_usd": round(exness_obs + binance_obs, 2),
        },
        "effective": {
            "exness_usd": round(t_gold + t_us, 2),
            "binance_usd": round(t_crypto, 2),
            "total_usd": round(t_gold + t_us + t_crypto, 2),
        },
        "plan": plan,
        "rebalance_advice": rebalance_advice,
        "message": msg,
    }


@bot_router.get("/rebalance-plan")
def bot_rebalance_plan(
    zone: str = Query("TEST"),
    profile: Optional[str] = Query(default=None),
    ctx: Dict[str, Any] = Depends(_require_auth),
):
    """Return monthly rebalance transfer plan against user's chosen institutional V3 profile (or Risk Parity 60D)."""
    return compute_rebalance_plan(ctx["user"]["id"], zone=zone, profile=profile)


@bot_router.post("/rebalance-profile")
def bot_set_rebalance_profile(
    req: RebalanceProfileRequest,
    request: Request,
    ctx: Dict[str, Any] = Depends(_require_auth),
):
    """Persist user's preferred cross-pillar rebalance profile (30/40/30, 25/50/25, 25/35/40, or Risk Parity 60D)."""
    prof = str(req.profile or "").upper().strip()
    if prof not in REBALANCE_PROFILES:
        raise HTTPException(
            status_code=400,
            detail=f"Chế độ tái cân bằng không hợp lệ. Chọn một trong: {', '.join(REBALANCE_PROFILES.keys())}.",
        )
    uid = ctx["user"]["id"]

    def _save_prof() -> str:
        saved = set_user_rebalance_profile(uid, prof)
        append_audit_log(
            user_id=uid,
            event_type="REBALANCE_PROFILE_UPDATED",
            severity="INFO",
            ip_address=_client_ip(request),
            summary=f"Đổi chế độ tái cân bằng liên trụ sang '{REBALANCE_PROFILES[saved]['short_label']}'.",
            detail={"profile": saved},
        )
        return saved

    saved_prof = run_vault_atomic(_save_prof, max_retries=3)
    return {
        "ok": True,
        "profile": saved_prof,
        "LIVE": compute_rebalance_plan(uid, zone="LIVE", profile=saved_prof),
        "TEST": compute_rebalance_plan(uid, zone="TEST", profile=saved_prof),
        "message": f"Đã lưu chế độ tái cân bằng: {REBALANCE_PROFILES[saved_prof]['short_label']}.",
    }


@bot_router.post("/accounts/{account_id}/mt5-token")
def bot_generate_mt5_token(
    account_id: str,
    req: Mt5TokenRequest,
    request: Request,
    ctx: Dict[str, Any] = Depends(_require_auth),
):
    existing = _get_account_or_404(account_id, ctx["user"]["id"])
    if ctx["user"].get("totp_enabled") or ctx["user"].get("pin_hash"):
        _verify_sensitive_action(
            ctx["user"],
            req.confirm_code,
            ip_address=_client_ip(request),
            action_label=f"tạo Token MT5 '{existing['name']}'",
        )

    raw_token, token_hash, token_mask = generate_mt5_bridge_token()
    updated = save_mt5_bridge_token(account_id, ctx["user"]["id"], token_hash, token_mask)
    append_audit_log(
        user_id=ctx["user"]["id"],
        account_id=account_id,
        event_type="MT5_BRIDGE_TOKEN_GENERATED",
        severity="WARN",
        ip_address=_client_ip(request),
        summary=f"Tạo Token Cầu nối Exness MT5 EA ({token_mask}) cho '{existing['name']}'.",
    )
    return {
        "ok": True,
        "bridge_token": raw_token,
        "token_mask": token_mask,
        "account": updated,
        "message": "Đã tạo Token Cầu nối MT5! Hãy copy ngay vì Token gốc chỉ hiển thị duy nhất 1 lần này.",
    }


@bot_router.delete("/accounts/{account_id}/mt5-token")
def bot_revoke_mt5_token(
    account_id: str,
    request: Request,
    confirm_code: Optional[str] = Query(default=None),
    ctx: Dict[str, Any] = Depends(_require_auth),
):
    existing = _get_account_or_404(account_id, ctx["user"]["id"])
    if _is_live_zone_acct(existing) and (ctx["user"].get("totp_enabled") or ctx["user"].get("pin_hash")):
        _verify_sensitive_action(
            ctx["user"],
            confirm_code,
            ip_address=_client_ip(request),
            action_label=f"thu hồi Token MT5 ví LIVE '{existing['name']}'",
        )
    updated = revoke_mt5_bridge_token(account_id, ctx["user"]["id"])
    append_audit_log(
        user_id=ctx["user"]["id"],
        account_id=account_id,
        event_type="MT5_BRIDGE_TOKEN_REVOKED",
        severity="WARN",
        ip_address=_client_ip(request),
        summary=f"Đã thu hồi Token Cầu nối Exness MT5 EA của '{existing['name']}'.",
    )
    notify_security_event(
        ctx["user"]["id"],
        "🔌 Thu hồi Token Cầu nối MT5 EA",
        f"Ví '{existing['name']}' vừa thu hồi Token Cầu nối MT5.",
        ip_address=_client_ip(request),
    )
    return {"ok": True, "account": updated}


@bot_router.get("/accounts/{account_id}/mt5-ea")
def bot_download_mt5_ea(
    account_id: str,
    request: Request,
    ctx: Dict[str, Any] = Depends(_require_auth),
):
    existing = _get_account_or_404(account_id, ctx["user"]["id"])
    prod_host = (os.environ.get("VERCEL_PROJECT_PRODUCTION_URL") or os.environ.get("VERCEL_URL") or "").strip().strip("/")
    if prod_host:
        origin = prod_host if prod_host.startswith(("http://", "https://")) else f"https://{prod_host}"
    else:
        origin = str(request.base_url).rstrip("/")
    bridge_url = f"{origin}/api/bot/mt5"
    src = generate_mt5_ea_source(bridge_url, existing.get("name") or "Exness MT5")
    return PlainTextResponse(
        content=src,
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="VNStockPro_Exness_Bridge.mq5"'},
    )


_MT5_CACHE_LOCK = threading.Lock()
_LAST_MT5_MISMATCH_ALERT_TS: Dict[str, float] = {}
_LAST_MT5_BAR_CHECK_TS: Dict[str, float] = {}
_MT5_HIST_NEEDED_CACHE: Dict[str, List[str]] = {}


def _require_mt5_account(
    x_mt5_bridge_token: Optional[str],
    request: Optional[Request] = None,
    skip_pull: bool = False,
) -> Dict[str, Any]:
    ip = _client_ip(request) if request is not None else "mt5"
    mt5_rl_key = f"mt5_tok::{ip}"
    allowed, retry_after = check_login_rate_limit(mt5_rl_key)
    if not allowed:
        raise HTTPException(status_code=429, detail=f"Tạm khóa kết nối MT5 do gửi sai Token quá nhiều lần ({retry_after}s).")
    tok = (x_mt5_bridge_token or "").strip()
    if len(tok) < 12:
        record_login_failure(mt5_rl_key, max_attempts=10)
        raise HTTPException(status_code=401, detail="Thiếu header X-MT5-Bridge-Token hợp lệ.")
    if not skip_pull:
        pull_vault_if_needed(get_db_path())
    acct = get_account_by_mt5_token_hash(hash_mt5_token(tok))
    if not acct:
        record_login_failure(mt5_rl_key, max_attempts=10)
        raise HTTPException(status_code=401, detail="MT5 Bridge Token không hợp lệ hoặc đã bị thu hồi.")
    clear_login_failures(mt5_rl_key)
    return acct


@bot_router.post("/mt5/heartbeat")
def bot_mt5_heartbeat(
    req: Mt5HeartbeatRequest,
    request: Request,
    x_mt5_bridge_token: Optional[str] = Header(default=None),
):
    """
    Polled by Exness / MT5 EA (.mq5) (default 120s open / 300s closed, 5s burst when busy).
    Validates the MT5 token and applies updates inside ONE single run_vault_atomic()
    (1 Supabase pull instead of 2 + automatic OCC retry).
    """
    ip = _client_ip(request)
    mt5_rl_key = f"mt5_tok::{ip}"
    allowed, retry_after = check_login_rate_limit(mt5_rl_key)
    if not allowed:
        raise HTTPException(status_code=429, detail=f"Tạm khóa kết nối MT5 do gửi sai Token quá nhiều lần ({retry_after}s).")
    tok = (x_mt5_bridge_token or "").strip()
    if len(tok) < 12:
        record_login_failure(mt5_rl_key, max_attempts=10)
        raise HTTPException(status_code=401, detail="Thiếu header X-MT5-Bridge-Token hợp lệ.")
    tok_hash = hash_mt5_token(tok)
    broker_label = f"{req.broker} (#{req.login}{' Demo' if req.is_demo else ' LIVE'})".strip()

    def _apply_heartbeat() -> Dict[str, Any]:
        acct = get_account_by_mt5_token_hash(tok_hash)
        if not acct:
            return {"__auth_fail": True}

        # Hard Demo vs LIVE Environment-Match Guard FIRST (BEFORE reconciling balance/positions or dispatching commands!):
        # Prevents a mis-pasted Demo/LIVE token from wiping live DB positions or overwriting real balances!
        acct_mode = str(acct.get("mode") or "").upper()
        env_warning = ""
        env_blocked = False
        if acct_mode not in ("TESTNET", "LIVE"):
            env_blocked = True
            env_warning = f"CHẶN AN TOÀN: Ví Bot đang ở chế độ {acct_mode or 'PAPER'} — chỉ chế độ TESTNET hoặc LIVE mới được phép đồng bộ & nhận lệnh từ MT5 EA!"
        elif acct_mode == "TESTNET" and not req.is_demo:
            env_blocked = True
            env_warning = "CHẶN AN TOÀN: Ví Bot đang đặt TESTNET (Demo) nhưng MT5 đang đăng nhập tài khoản TIỀN THẬT (LIVE)! Đã khóa đồng bộ & phát lệnh để bảo vệ tiền."
        elif acct_mode == "LIVE" and req.is_demo:
            env_blocked = True
            env_warning = "CHẶN AN TOÀN: Ví Bot đang đặt LIVE nhưng MT5 đang đăng nhập tài khoản DEMO! Đã chặn ghi đè số dư/vị thế — hãy kiểm tra đúng BridgeToken."

        env_alerts: List[Tuple[str, str, str]] = []
        if env_blocked:
            last_ts = _LAST_MT5_MISMATCH_ALERT_TS.get(acct["id"], 0.0)
            if (time.time() - last_ts) >= 3600.0:
                _LAST_MT5_MISMATCH_ALERT_TS[acct["id"]] = time.time()
                append_audit_log(
                    user_id=acct["user_id"],
                    account_id=acct["id"],
                    event_type="MT5_ENV_MISMATCH",
                    severity="CRITICAL",
                    summary=env_warning,
                )
                env_alerts.append((acct["user_id"], "🚨 LỆCH MÔI TRƯỜNG DEMO / LIVE TRÊN EXNESS MT5", env_warning))
            return {
                "sync": {"ok": False, "blocked": True, "reason": "mt5_env_mismatch"},
                "quotes_saved": 0,
                "bars_saved": 0,
                "need_history": [],
                "env_warning": env_warning,
                "env_blocked": True,
                "commands": [],
                "alerts": env_alerts,
            }

        sync_res = reconcile_mt5_heartbeat(
            account=acct,
            balance=req.balance,
            equity=req.equity,
            free_margin=req.free_margin,
            mt5_positions=req.positions,
            broker_info=broker_label,
            emit_notifications=False,
        )
        acct_market = str(acct.get("market") or "").upper()
        is_gold_wallet = acct_market in ("GOLD", "FOREX")
        # Only stream XAUUSD/XAGUSD quotes & bars from Gold/Forex EAs (or non-XAU symbols for US Stocks),
        # eliminating duplicate 2x Cloud Vault writes when running both Gold MT5 & US Stocks MT5!
        norm_quotes: List[Dict[str, Any]] = []
        for q in (req.quotes or [])[:12]:
            canon = normalize_mt5_symbol(str(q.get("symbol") or q.get("broker_symbol") or ""))
            if not canon:
                continue
            if (not is_gold_wallet) and canon in ("XAUUSD", "XAGUSD"):
                continue
            norm_quotes.append({**q, "symbol": canon})
        quotes_saved = upsert_mt5_quotes(norm_quotes) if norm_quotes else 0

        bars_saved = 0
        for b in (req.bars or [])[:6]:
            canon = normalize_mt5_symbol(str(b.get("symbol") or ""))
            if (not is_gold_wallet) and canon in ("XAUUSD", "XAGUSD"):
                continue
            tf_str = str(b.get("timeframe") or "").strip()
            rows = b.get("rows") or []
            if canon and tf_str and isinstance(rows, list) and rows:
                bars_saved += upsert_mt5_bars(
                    symbol=canon,
                    timeframe=tf_str,
                    bars_rows=rows[:400],
                    server_time_offset_sec=req.server_time_offset_sec,
                    broker_info=broker_label,
                    keep_max=650 if tf_str.lower() == "4h" else 450,
                )

        need_history: List[str] = []
        if is_gold_wallet:
            now_hc = time.time()
            with _MT5_CACHE_LOCK:
                cached_need = _MT5_HIST_NEEDED_CACHE.get(acct["id"])
                last_hc = _LAST_MT5_BAR_CHECK_TS.get(acct["id"], 0.0)
            if bars_saved > 0 or cached_need is None or len(cached_need) > 0 or (now_hc - last_hc) >= 1800.0:
                bar_counts = list_mt5_bar_counts()
                for sym_h in ("XAUUSD", "XAGUSD"):
                    if int(bar_counts.get(f"{sym_h}:4h") or 0) < 190:
                        need_history.append(f"{sym_h}:4h")
                    if int(bar_counts.get(f"{sym_h}:1D") or 0) < 220:
                        need_history.append(f"{sym_h}:1D")
                with _MT5_CACHE_LOCK:
                    _MT5_HIST_NEEDED_CACHE[acct["id"]] = list(need_history)
                    _LAST_MT5_BAR_CHECK_TS[acct["id"]] = now_hc

        commands = fetch_pending_mt5_commands(acct["id"], limit=10)
        return {
            "sync": sync_res,
            "quotes_saved": quotes_saved,
            "bars_saved": bars_saved,
            "need_history": need_history,
            "env_warning": env_warning,
            "env_blocked": False,
            "commands": commands,
            "alerts": list(sync_res.pop("pending_notifications", [])),
        }

    out = run_vault_atomic(_apply_heartbeat, max_retries=3)
    if out.get("__auth_fail"):
        record_login_failure(mt5_rl_key, max_attempts=10)
        raise HTTPException(status_code=401, detail="MT5 Bridge Token không hợp lệ hoặc đã bị thu hồi.")
    clear_login_failures(mt5_rl_key)
    for n_uid, n_title, n_body in out.pop("alerts", []):
        try:
            notify_security_event(n_uid, n_title, n_body)
        except Exception:
            pass
    return {"ok": True, **out}


@bot_router.post("/mt5/ack")
def bot_mt5_ack(
    req: Mt5AckRequest,
    request: Request,
    x_mt5_bridge_token: Optional[str] = Header(default=None),
):
    """Called by MT5 EA immediately after executing a queued command (OPEN / PARTIAL_CLOSE / UPDATE_SL / CLOSE)."""
    ip = _client_ip(request)
    mt5_rl_key = f"mt5_tok::{ip}"
    allowed, retry_after = check_login_rate_limit(mt5_rl_key)
    if not allowed:
        raise HTTPException(status_code=429, detail=f"Tạm khóa kết nối MT5 do gửi sai Token quá nhiều lần ({retry_after}s).")
    tok = (x_mt5_bridge_token or "").strip()
    if len(tok) < 12:
        record_login_failure(mt5_rl_key, max_attempts=10)
        raise HTTPException(status_code=401, detail="Thiếu header X-MT5-Bridge-Token hợp lệ.")
    tok_hash = hash_mt5_token(tok)

    def _apply_ack() -> Dict[str, Any]:
        acct = get_account_by_mt5_token_hash(tok_hash)
        if not acct:
            return {"__auth_fail": True}
        cmd = ack_mt5_command(
            account_id=acct["id"],
            command_id=req.command_id,
            ok=req.ok,
            fill_price=req.fill_price,
            fill_lots=req.fill_lots,
            error_msg=req.error,
        )
        if not cmd:
            return {"not_found": True}
        if cmd.get("already_acked"):
            return {"ok": True, "command": cmd, "anchored": None, "duplicate": True, "alerts": []}
        anchored = None
        alerts: List[Tuple[str, str, str]] = []
        act_u = str(cmd.get("action") or "").upper()
        if req.ok and act_u in ("OPEN", "PYRAMID_ADD") and req.fill_price > 0 and cmd.get("position_id"):
            strat_cfg = STRATEGY_CATALOG.get(acct.get("strategy", ""), {})
            spec = get_mt5_contract_spec(str(cmd.get("symbol") or ""), str(strat_cfg.get("market") or "GOLD"))
            if act_u == "OPEN":
                anchored = anchor_mt5_position_fill(
                    account_id=acct["id"],
                    position_id=str(cmd["position_id"]),
                    fill_price=req.fill_price,
                    fill_lots=req.fill_lots,
                    actual_sl=req.actual_sl,
                    actual_tp=req.actual_tp,
                    contract_size=float(spec["contract_size"]),
                )
            else:
                anchored = anchor_mt5_pyramid_fill(
                    account_id=acct["id"],
                    position_id=str(cmd["position_id"]),
                    fill_price=req.fill_price,
                    fill_lots=req.fill_lots,
                    actual_sl=req.actual_sl,
                    contract_size=float(spec["contract_size"]),
                )
        elif req.ok and act_u == "PARTIAL_CLOSE" and float(req.fill_lots or 0.0) <= 0.0 and cmd.get("position_id"):
            # EA skipped partial close because remaining lot < minLot (e.g. 0.01 lot -> SL-to-BE only):
            # Restore optimistic DB qty/margin/realized_partial so DB stays 100% synced with Exness, preserving actual_sl!
            pid_pc = str(cmd["position_id"])
            rollback_rejected_mt5_partial_close(acct["id"], pid_pc)
            if float(req.actual_sl or 0.0) > 0.0:
                new_sl_ack = round(float(req.actual_sl), 5)
                with db_conn() as conn:
                    prow = conn.execute(
                        "SELECT side, hard_stop_price, stop_loss_price FROM bot_positions WHERE id = ? AND account_id = ?",
                        (pid_pc, acct["id"]),
                    ).fetchone()
                    if prow:
                        cur_hs = float(prow["hard_stop_price"] or 0.0)
                        is_l_ack = str(prow["side"] or "").upper() == "LONG"
                        better_sl = (cur_hs <= 0.0) or (is_l_ack and new_sl_ack >= cur_hs) or ((not is_l_ack) and new_sl_ack <= cur_hs)
                        if better_sl:
                            conn.execute(
                                "UPDATE bot_positions SET hard_stop_price = ?, stop_loss_price = ? WHERE id = ? AND account_id = ?",
                                (new_sl_ack, new_sl_ack, pid_pc, acct["id"]),
                            )
        if not req.ok:
            if act_u == "OPEN" and cmd.get("position_id"):
                cancel_rejected_mt5_open_position(acct["id"], str(cmd["position_id"]), "MT5_OPEN_REJECTED")
                if is_transient_mt5_market_error(req.error):
                    release_bar_lock_for_retry(acct["id"], str(cmd.get("symbol") or ""))
            elif act_u == "PYRAMID_ADD" and cmd.get("position_id"):
                rollback_rejected_mt5_pyramid(acct["id"], str(cmd["position_id"]))
            elif act_u == "PARTIAL_CLOSE" and cmd.get("position_id"):
                rollback_rejected_mt5_partial_close(acct["id"], str(cmd["position_id"]))
            requeued_note = " (tự xếp hàng thử lại mỗi 120s cho tới khi mở phiên)" if cmd.get("requeued") else ""
            msg_mf = f"Lỗi thực thi MT5 EA ({cmd['action']} {cmd['symbol']}): {req.error}{requeued_note}"
            append_audit_log(
                user_id=acct["user_id"],
                account_id=acct["id"],
                event_type="MT5_ORDER_REQUEUED" if cmd.get("requeued") else "MT5_ORDER_FAILED",
                severity="WARN" if cmd.get("requeued") else "CRITICAL",
                summary=msg_mf,
            )
            m_key = f"{acct['id']}:{cmd['action']}:{cmd['symbol']}"
            if (time.time() - _LAST_MT5_MISMATCH_ALERT_TS.get(m_key, 0.0)) >= 900.0:
                _LAST_MT5_MISMATCH_ALERT_TS[m_key] = time.time()
                alerts.append((acct["user_id"], f"🚨 LỖI THỰC THI EXNESS MT5 · {cmd['symbol']}", msg_mf))
        return {"ok": True, "command": cmd, "anchored": anchored, "alerts": alerts}

    res_ack = run_vault_atomic(_apply_ack, max_retries=3)
    if res_ack.get("__auth_fail"):
        record_login_failure(mt5_rl_key, max_attempts=10)
        raise HTTPException(status_code=401, detail="MT5 Bridge Token không hợp lệ hoặc đã bị thu hồi.")
    clear_login_failures(mt5_rl_key)
    if res_ack.get("not_found"):
        raise HTTPException(status_code=404, detail="Không tìm thấy lệnh MT5 cần xác nhận.")
    for n_uid, n_title, n_body in res_ack.pop("alerts", []):
        try:
            notify_security_event(n_uid, n_title, n_body)
        except Exception:
            pass
    return res_ack


@bot_router.get("/equity-curve")
def bot_equity_curve(
    days: int = Query(90, ge=7, le=365),
    zone: str = Query("ALL"),
    account_id: Optional[str] = Query(default=None),
    ctx: Dict[str, Any] = Depends(_require_auth),
):
    """Returns compact daily equity & drawdown snapshots scoped to the signed-in user (pure read)."""
    uid = ctx["user"]["id"]
    return build_equity_curve(uid, days=days, zone=zone, account_id=account_id)


@bot_router.get("/analytics")
def bot_live_analytics(
    days: int = Query(90, ge=7, le=365),
    zone: str = Query("ALL"),
    ctx: Dict[str, Any] = Depends(_require_auth),
):
    """Returns cashflow-adjusted TWR, live Win Rate/PF, LONG vs SHORT, Monthly PnL, Slippage & Exness VPS health."""
    return build_live_analytics(ctx["user"]["id"], days=days, zone=zone)


# ---------------------------------------------------------------------------
# V3.6 VN Stock Holding Exit Assistant Endpoints (/api/bot/vn-holdings)
# ---------------------------------------------------------------------------

class VnHoldingCreateRequest(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    symbol: str = Field(..., min_length=2, max_length=12)
    entry_price: float = Field(..., gt=0.0)
    qty: float = Field(..., gt=0.0)
    buy_date: Optional[str] = Field(default=None)
    sl_pct: float = Field(default=7.0, ge=1.0, le=30.0)
    be_trigger_pct: float = Field(default=5.0, ge=1.0, le=30.0)
    be_lock_pct: float = Field(default=0.5, ge=0.0, le=10.0)
    trail_atr_mult: float = Field(default=2.0, ge=0.5, le=6.0)
    note: str = Field(default="", max_length=240)


class VnHoldingUpdateRequest(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    symbol: Optional[str] = Field(default=None, min_length=2, max_length=12)
    entry_price: Optional[float] = Field(default=None, gt=0.0)
    qty: Optional[float] = Field(default=None, gt=0.0)
    buy_date: Optional[str] = Field(default=None)
    peak_price: Optional[float] = Field(default=None, gt=0.0)
    be_locked: Optional[bool] = Field(default=None)
    sl_pct: Optional[float] = Field(default=None, ge=1.0, le=30.0)
    be_trigger_pct: Optional[float] = Field(default=None, ge=1.0, le=30.0)
    be_lock_pct: Optional[float] = Field(default=None, ge=0.0, le=10.0)
    trail_atr_mult: Optional[float] = Field(default=None, ge=0.5, le=6.0)
    status: Optional[str] = Field(default=None)
    exit_price: Optional[float] = Field(default=None, ge=0.0)
    exit_date: Optional[str] = Field(default=None)
    exit_reason: Optional[str] = Field(default=None, max_length=120)
    note: Optional[str] = Field(default=None, max_length=240)


@bot_router.get("/vn-holdings")
def bot_list_vn_holdings(ctx: Dict[str, Any] = Depends(_require_auth)):
    """Evaluates all VN stock holdings live with T+2.5, BE@+5%, Chandelier 2.0xATR, and Net PnL."""
    return evaluate_vn_holdings(ctx["user"]["id"])


@bot_router.post("/vn-holdings")
def bot_create_vn_holding(
    req: VnHoldingCreateRequest,
    request: Request,
    ctx: Dict[str, Any] = Depends(_require_auth),
):
    uid = ctx["user"]["id"]
    try:
        row = create_vn_holding(
            user_id=uid,
            symbol=req.symbol,
            entry_price=req.entry_price,
            qty=req.qty,
            buy_date=req.buy_date,
            sl_pct=req.sl_pct,
            be_trigger_pct=req.be_trigger_pct,
            be_lock_pct=req.be_lock_pct,
            trail_atr_mult=req.trail_atr_mult,
            note=req.note,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    append_audit_log(
        user_id=uid,
        event_type="VN_HOLDING_CREATED",
        severity="INFO",
        ip_address=_client_ip(request),
        summary=f"Thêm theo dõi VN {row['symbol']} ({row['qty']:g} cp @ {row['entry_price']:.2f}, mua {row['buy_date']}).",
    )
    return {"ok": True, "holding": row, "data": evaluate_vn_holdings(uid)}


@bot_router.patch("/vn-holdings/{holding_id}")
def bot_update_vn_holding(
    holding_id: str,
    req: VnHoldingUpdateRequest,
    request: Request,
    ctx: Dict[str, Any] = Depends(_require_auth),
):
    uid = ctx["user"]["id"]
    fields = {k: v for k, v in req.model_dump().items() if v is not None}
    try:
        updated = update_vn_holding(holding_id, uid, fields)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not updated:
        raise HTTPException(status_code=404, detail="Không tìm thấy mã nắm giữ VN này.")
    if str(fields.get("status") or "").upper() == "CLOSED":
        append_audit_log(
            user_id=uid,
            event_type="VN_HOLDING_CLOSED",
            severity="INFO",
            ip_address=_client_ip(request),
            summary=f"Chốt vị thế VN {updated['symbol']} @ {float(updated.get('exit_price') or 0):.2f} ({updated.get('exit_reason') or 'Chốt tay'}).",
        )
    return {"ok": True, "holding": updated, "data": evaluate_vn_holdings(uid)}


@bot_router.delete("/vn-holdings/{holding_id}")
def bot_delete_vn_holding(
    holding_id: str,
    ctx: Dict[str, Any] = Depends(_require_auth),
):
    uid = ctx["user"]["id"]
    ok = delete_vn_holding(holding_id, uid)
    if not ok:
        raise HTTPException(status_code=404, detail="Không tìm thấy mã nắm giữ VN này.")
    return {"ok": True, "data": evaluate_vn_holdings(uid)}


@bot_router.post("/vn-holdings/send-telegram")
def bot_send_vn_holdings_telegram(
    ctx: Dict[str, Any] = Depends(_require_auth),
):
    """Manually sends the live V3.6 VN Holding Exit Assistant report to Telegram immediately."""
    res = maybe_send_vn_holdings_eod_alert(ctx["user"]["id"], force_send=True)
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("message") or res.get("reason") or "Chưa kết nối Telegram.")
    if not res.get("alerted"):
        return {
            "ok": True,
            "alerted": False,
            "message": "Chưa có mã cổ phiếu VN nào đang mở để gửi báo cáo Telegram.",
            "data": res.get("eval") or evaluate_vn_holdings(ctx["user"]["id"]),
        }
    return {"ok": True, "alerted": True, "message": "Đã gửi báo cáo Trợ lý Cổ phiếu VN sang Telegram!", "data": res.get("eval")}


@bot_router.get("/health")
def bot_health():
    """
    Minimal non-sensitive health check endpoint for uptime monitors (UptimeRobot / cron-job.org).
    Never returns emails, wallet balances, tokens, or account IDs.
    Also acts as an active dead-man's switch if Auto 24/7 cron stops firing (>90 min).
    """
    try:
        pull_vault_if_needed(get_db_path(), force=False)
    except Exception:
        pass
    init_bot_db()
    st = get_storage_status()
    sch = get_scheduler_status()
    stale_info = {"stale": False}
    try:
        stale_info = check_and_alert_cron_stale()
    except Exception:
        pass
    sec_since = sch.get("seconds_since_last_run")
    cron_healthy = (not sch.get("enabled", True)) or (sec_since is None) or (int(sec_since) <= 7200)
    return {
        "ok": True,
        "status": "healthy" if cron_healthy else "degraded_cron_stale",
        "storage_persistent": bool(st.get("persistent")),
        "storage_label": str(st.get("label") or ""),
        "scheduler_enabled": bool(sch.get("enabled")),
        "scheduler_mode": str(sch.get("mode") or ""),
        "cron_healthy": bool(cron_healthy),
        "cron_stale_alerted": bool(stale_info.get("alerted")),
        "last_cron_at": str(sch.get("last_run_at") or ""),
        "seconds_since_last_cron": sec_since,
    }


@bot_router.get("/scheduler")
def bot_get_scheduler(ctx: Dict[str, Any] = Depends(_require_auth)):
    try:
        check_and_alert_cron_stale()
    except Exception:
        pass
    return {"scheduler": get_scheduler_status()}


@bot_router.post("/scheduler/toggle")
def bot_toggle_scheduler(
    enabled: bool = Query(...),
    confirm_code: Optional[str] = Query(default=None),
    request: Request = None,
    ctx: Dict[str, Any] = Depends(_require_auth),
):
    if ctx["user"].get("totp_enabled") or ctx["user"].get("pin_hash"):
        _verify_sensitive_action(
            ctx["user"],
            confirm_code,
            ip_address=_client_ip(request) if request else "",
            action_label="bật/tắt bộ quét tự động 24/7",
        )
    st = set_scheduler_enabled(enabled)
    append_audit_log(
        user_id=ctx["user"]["id"],
        event_type="SCHEDULER_TOGGLED",
        severity="INFO",
        ip_address=_client_ip(request) if request else "",
        summary=f"{'Bật' if enabled else 'Tắt'} bộ quét tự động 24/7 theo giờ đóng nến.",
    )
    return {"scheduler": st}


# ---------------------------------------------------------------------------
# 6. Secure Serverless 24/7 Cron Tick (GitHub Actions / cron-job.org / Vercel Cron)
# ---------------------------------------------------------------------------

def _verify_cron_secret(x_bot_cron_secret: Optional[str], authorization: Optional[str]) -> None:
    expected = (os.environ.get("BOT_CRON_SECRET") or os.environ.get("CRON_SECRET") or "").strip()
    if not expected or len(expected) < 12:
        raise HTTPException(
            status_code=503,
            detail="Chưa cấu hình biến môi trường BOT_CRON_SECRET (tối thiểu 12 ký tự) trên Vercel.",
        )
    provided = (x_bot_cron_secret or "").strip()
    if not provided and authorization and authorization.lower().startswith("bearer "):
        provided = authorization.split(" ", 1)[1].strip()
    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=403, detail="Mã xác thực BOT_CRON_SECRET không hợp lệ.")


@bot_router.api_route("/cron-tick", methods=["GET", "POST"])
def bot_cron_tick(
    mode: str = Query(default="auto"),
    x_bot_cron_secret: Optional[str] = Header(default=None),
    authorization: Optional[str] = Header(default=None),
):
    """
    24/7 Serverless Cron Endpoint (Vercel Hobby CPU-safe):
    - `mode=auto` (default): full universe scan ONLY when a timeframe's 4h/1D candle closes;
      lightweight open-position monitoring in between (cuts Fluid Active CPU ~90-95%!).
    - `mode=full`: force full universe scan immediately.
    - `mode=positions`: force open-position monitoring only.
    """
    _verify_cron_secret(x_bot_cron_secret, authorization)
    eff_mode = str(mode or "auto").strip().lower()
    if eff_mode not in ("auto", "full", "positions"):
        eff_mode = "auto"
    pull_vault_if_needed(get_db_path(), force=True)
    st_after_pull = get_storage_status()
    if is_cloud_vault_configured() and st_after_pull.get("last_pull_failed"):
        raise HTTPException(status_code=503, detail="Không thể đồng bộ Cloud Vault từ Supabase lúc này — tạm hủy cron tick để tránh ghi đè dữ liệu.")
    init_bot_db()
    if count_users() == 0:
        return {"ok": True, "skipped": True, "reason": "no_users_initialized", "storage": get_storage_status()}
    # Always poll 2-way Telegram commands EVEN when Auto 24/7 is PAUSED so /resume & /status work anytime!
    tg_cmd_res = {"processed": 0}
    try:
        tg_cmd_res = poll_telegram_commands_all_users()
    except Exception:
        pass
    auto_cfg = get_auto_scan_config()
    if not auto_cfg.get("enabled", True):
        return {
            "ok": True,
            "skipped": True,
            "reason": "auto_scan_paused_by_user",
            "telegram_commands_processed": int(tg_cmd_res.get("processed") or 0),
            "scheduler": get_scheduler_status(),
            "storage": get_storage_status(),
        }
    prev_last_run_at = str(auto_cfg.get("last_run_at") or "")
    prev_age_sec = 999999
    if prev_last_run_at:
        try:
            _pdt = datetime.strptime(prev_last_run_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            prev_age_sec = max(0, int((datetime.now(timezone.utc) - _pdt).total_seconds()))
        except Exception:
            prev_age_sec = 999999

    def _finalize_cron_records(cycle_res: Dict[str, Any]) -> None:
        has_err = int(cycle_res.get("errors_count") or 0) > 0
        has_activity = (
            has_err
            or int(cycle_res.get("full_scan_accounts") or 0) > 0
            or int(cycle_res.get("signals_found") or 0) > 0
            or int(cycle_res.get("opened") or 0) > 0
            or int(cycle_res.get("closed") or 0) > 0
            or int(tg_cmd_res.get("processed") or 0) > 0
        )
        # Update auto_scan_last_run_at whenever >= 10 min elapsed (was 1700s = 28.3m, which caused
        # false 'Trễ 45-75p' UI warnings whenever GitHub Actions jittered one tick slightly late!).
        # Runs inside run_bot_cycle's lease-release vault_batch -> 0 extra Supabase pushes!
        if has_activity or prev_age_sec >= 600:
            record_auto_scan_run("Vercel 24/7 Cloud Cron", cycle_res)
            try:
                check_and_alert_cron_gap(prev_last_run_at)
            except Exception:
                pass
            if (
                has_err
                or int(cycle_res.get("signals_found") or 0) > 0
                or int(cycle_res.get("opened") or 0) > 0
                or int(cycle_res.get("closed") or 0) > 0
                or should_log_auto_cron_audit(3300)
            ):
                tgt_cron = int(cycle_res.get("target_symbols") or cycle_res.get("scanned_symbols") or 0)
                append_audit_log(
                    user_id="",
                    event_type="BOT_AUTO_CRON_TICK",
                    severity="CRITICAL" if has_err else "INFO",
                    summary=(
                        f"Auto Cron 24/7 ({eff_mode}) quét {cycle_res['scanned_symbols']}/{tgt_cron} mã: "
                        f"{cycle_res['signals_found']} tín hiệu, mở {cycle_res['opened']} / đóng {cycle_res['closed']} lệnh"
                        + (f" · ⚠️ {cycle_res['errors_count']} lỗi ví!" if has_err else ".")
                    ),
                    detail=cycle_res,
                )

    res = run_bot_cycle(
        user_id=None,
        scan_mode=eff_mode,
        on_before_lease_release=_finalize_cron_records,
    )
    if res.get("skipped"):
        return {
            "ok": True,
            "skipped": True,
            "reason": str(res.get("reason") or "cycle_already_running"),
            "scheduler": get_scheduler_status(),
            "storage": get_storage_status(),
        }
    return {"ok": True, **res, "scheduler": get_scheduler_status(), "storage": get_storage_status()}
