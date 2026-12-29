"""
Zero-Trust Security Layer for Multi-Account 2-Way Auto-Trading Bot.
- scrypt password & 6-digit action PIN hashing (salted, constant-time verify)
- Pure RFC-6238 TOTP 2FA (100% compatible with Google Authenticator / Authy)
- Write-Only AES-256-GCM Encrypted API Key Vault with per-account AAD binding
- Short-lived HMAC-SHA256 signed session tokens (revocable via DB sessions)
- IP-based Brute-Force Rate Limiter with automatic lockout & alert trigger
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import struct
import tempfile
import threading
import time
import urllib.parse
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_MASTER_KEY_LOCK = threading.Lock()
_CACHED_MASTER_KEY: Optional[bytes] = None

# Brute-force rate limiter & cooldowns (persisted via DB/Cloud Vault store when registered)
_RATE_LOCK = threading.Lock()
_FAILED_LOGINS: Dict[str, Dict[str, Any]] = {}
_COOLDOWNS: Dict[str, float] = {}
_RL_GETTER: Optional[Callable[[str, str], str]] = None
_RL_SETTER: Optional[Callable[[str, str], None]] = None
_RL_STORE_KEY = "security_rate_limits_v1"
_CD_STORE_KEY = "security_cooldowns_v1"
_MAX_TRACKED_KEYS = 200
MAX_FAILED_ATTEMPTS = 5
LOCKOUT_SECONDS = 15 * 60  # 15 minutes


def register_rate_limit_store(
    getter: Optional[Callable[[str, str], str]],
    setter: Optional[Callable[[str, str], None]],
) -> None:
    """Wires persistent DB/Cloud Vault storage so rate limits survive Vercel cold starts."""
    global _RL_GETTER, _RL_SETTER
    with _RATE_LOCK:
        _RL_GETTER = getter
        _RL_SETTER = setter


def _hash_rl_key(raw_key: str) -> str:
    return hashlib.sha256(str(raw_key or "").encode("utf-8")).hexdigest()[:24]


def _load_json_dict(store_key: str, fallback: Dict[str, Any]) -> Dict[str, Any]:
    if _RL_GETTER is not None:
        try:
            raw = _RL_GETTER(store_key, "")
            if raw:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    return parsed
            return {}
        except Exception:
            pass
    return dict(fallback)


def _save_json_dict(store_key: str, data: Dict[str, Any], target_fallback: Dict[str, Any]) -> None:
    target_fallback.clear()
    target_fallback.update(data)
    if _RL_SETTER is not None:
        try:
            _RL_SETTER(store_key, json.dumps(data, separators=(",", ":")))
        except Exception:
            pass


def resolve_bot_data_dir() -> Path:
    """
    Returns writable local data directory for bot vault DB & master key.
    Uses backend/data locally; falls back to system temp (/tmp) on read-only serverless (e.g. Vercel).
    """
    env_dir = (os.environ.get("BOT_DATA_DIR") or "").strip()
    candidates = []
    if env_dir:
        candidates.append(Path(env_dir))
    candidates.append(Path(__file__).resolve().parent / "data")
    candidates.append(Path(tempfile.gettempdir()) / "vn_stock_bot_data")

    for cand in candidates:
        try:
            cand.mkdir(parents=True, exist_ok=True)
            probe = cand / ".write_probe"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink(missing_ok=True)
            return cand
        except Exception:
            continue
    return Path(tempfile.gettempdir())


def _parse_master_key(raw: str) -> Optional[bytes]:
    s = (raw or "").strip()
    if not s:
        return None
    # Try hex (64 chars = 32 bytes)
    if len(s) == 64:
        try:
            b = bytes.fromhex(s)
            if len(b) == 32:
                return b
        except Exception:
            pass
    # Try urlsafe/standard base64
    for decoder in (base64.urlsafe_b64decode, base64.b64decode):
        try:
            padded = s + "=" * ((4 - len(s) % 4) % 4)
            b = decoder(padded.encode("ascii"))
            if len(b) == 32:
                return b
        except Exception:
            pass
    # Deterministic 32-byte key derivation from long passphrase if user provided custom string
    if len(s) >= 16:
        return hashlib.sha256(s.encode("utf-8")).digest()
    return None


def get_master_key() -> bytes:
    """
    Loads the 32-byte AES-256 master key from:
      1. BOT_MASTER_KEY environment variable (recommended for VPS / production)
      2. Local gitignored file <data_dir>/.bot_master.key (auto-generated on first run)
    """
    global _CACHED_MASTER_KEY
    if _CACHED_MASTER_KEY is not None:
        return _CACHED_MASTER_KEY

    with _MASTER_KEY_LOCK:
        if _CACHED_MASTER_KEY is not None:
            return _CACHED_MASTER_KEY

        env_key = _parse_master_key(os.environ.get("BOT_MASTER_KEY", ""))
        if env_key is not None:
            _CACHED_MASTER_KEY = env_key
            return _CACHED_MASTER_KEY

        if os.environ.get("VERCEL") == "1":
            raise RuntimeError(
                "CRITICAL: BOT_MASTER_KEY thiếu hoặc ngắn hơn 16 ký tự trên Vercel — "
                "từ chối tự sinh khóa tạm trong /tmp để tránh mất vĩnh viễn toàn bộ API Key mã hóa!"
            )

        key_file = resolve_bot_data_dir() / ".bot_master.key"
        if key_file.exists():
            parsed = _parse_master_key(key_file.read_text(encoding="utf-8"))
            if parsed is not None:
                _CACHED_MASTER_KEY = parsed
                return _CACHED_MASTER_KEY

        new_key = secrets.token_bytes(32)
        b64 = base64.urlsafe_b64encode(new_key).decode("ascii")
        try:
            key_file.write_text(b64, encoding="utf-8")
            try:
                os.chmod(key_file, 0o600)
            except Exception:
                pass
        except Exception:
            pass
        _CACHED_MASTER_KEY = new_key
        return _CACHED_MASTER_KEY


def _derive_subkey(purpose: str) -> bytes:
    """Domain-separated 32-byte key derived from master key via HMAC-SHA256."""
    return hmac.new(get_master_key(), f"vn-stock-bot::{purpose}".encode("utf-8"), hashlib.sha256).digest()


# ---------------------------------------------------------------------------
# 1. Password & Action PIN Hashing (scrypt)
# ---------------------------------------------------------------------------

def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return "scrypt$16384$8$1$" + base64.urlsafe_b64encode(salt).decode("ascii") + "$" + base64.urlsafe_b64encode(dk).decode("ascii")


def verify_password(password: str, stored_hash: str) -> bool:
    if not password or not stored_hash:
        return False
    try:
        parts = stored_hash.split("$")
        if len(parts) != 6 or parts[0] != "scrypt":
            return False
        n, r, p = int(parts[1]), int(parts[2]), int(parts[3])
        salt = base64.urlsafe_b64decode(parts[4].encode("ascii"))
        expected = base64.urlsafe_b64decode(parts[5].encode("ascii"))
        actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=len(expected))
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def validate_password_strength(password: str) -> Optional[str]:
    if not password or len(password) < 8:
        return "Mật khẩu phải có ít nhất 8 ký tự."
    has_letter = any(c.isalpha() for c in password)
    has_digit = any(c.isdigit() for c in password)
    if not (has_letter and has_digit):
        return "Mật khẩu phải chứa cả chữ cái và chữ số."
    return None


def hash_pin(pin: str) -> str:
    return hash_password(f"pin::{pin.strip()}")


def verify_pin(pin: str, stored_hash: Optional[str]) -> bool:
    if not stored_hash or not pin:
        return False
    return verify_password(f"pin::{pin.strip()}", stored_hash)


# ---------------------------------------------------------------------------
# 2. Write-Only AES-256-GCM Secret Vault (Per-Account AAD Binding)
# ---------------------------------------------------------------------------

def encrypt_secret(plaintext: str, aad: str) -> str:
    """
    Encrypts a secret string with AES-256-GCM using a fresh 96-bit nonce and AAD.
    AAD binds ciphertext to a specific (account_id / user_id + field), preventing swap attacks.
    """
    if plaintext is None:
        return ""
    key = _derive_subkey("vault-aes256gcm")
    aes = AESGCM(key)
    nonce = secrets.token_bytes(12)
    ct = aes.encrypt(nonce, plaintext.encode("utf-8"), aad.encode("utf-8"))
    payload = nonce + ct
    return "v1$" + base64.urlsafe_b64encode(payload).decode("ascii")


def decrypt_secret(blob: str, aad: str) -> str:
    """Decrypts an AES-256-GCM ciphertext created by encrypt_secret()."""
    if not blob:
        return ""
    if not blob.startswith("v1$"):
        raise ValueError("Unsupported ciphertext format")
    raw = base64.urlsafe_b64decode(blob[3:].encode("ascii"))
    if len(raw) < 28:  # 12 nonce + 16 tag minimum
        raise ValueError("Corrupted ciphertext")
    nonce, ct = raw[:12], raw[12:]
    key = _derive_subkey("vault-aes256gcm")
    aes = AESGCM(key)
    pt = aes.decrypt(nonce, ct, aad.encode("utf-8"))
    return pt.decode("utf-8")


def mask_secret(secret: str) -> str:
    """Returns a safe write-only UI mask like '****a9f2' (never exposes full key)."""
    s = (secret or "").strip()
    if not s:
        return ""
    if len(s) <= 4:
        return "****"
    if len(s) <= 8:
        return f"****{s[-2:]}"
    return f"{s[:3]}****{s[-4:]}"


# ---------------------------------------------------------------------------
# 3. Pure RFC-6238 TOTP 2FA (Google Authenticator / Authy Compatible)
# ---------------------------------------------------------------------------

def generate_totp_secret(num_bytes: int = 20) -> str:
    """Generates a standard Base32 secret (160-bit) without padding."""
    raw = secrets.token_bytes(num_bytes)
    return base64.b32encode(raw).decode("ascii").rstrip("=")


def _b32_decode_secret(secret: str) -> bytes:
    cleaned = "".join(ch for ch in (secret or "").upper() if ch.isalnum())
    pad_len = (8 - len(cleaned) % 8) % 8
    return base64.b32decode(cleaned + ("=" * pad_len))


def generate_totp_code(secret: str, for_time: Optional[float] = None, step: int = 30, digits: int = 6) -> str:
    ts = time.time() if for_time is None else float(for_time)
    counter = int(ts // step)
    key = _b32_decode_secret(secret)
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(code_int % (10**digits)).zfill(digits)


def verify_totp_with_step(secret: str, code: str, window: int = 1, step: int = 30) -> Tuple[bool, int]:
    """Verifies a 6-digit TOTP code allowing +/- `window` drift steps. Returns (ok, matched_counter)."""
    cleaned = "".join(ch for ch in str(code or "") if ch.isdigit())
    if len(cleaned) != 6 or not secret:
        return False, -1
    now = time.time()
    for delta in range(-window, window + 1):
        ts = now + delta * step
        expected = generate_totp_code(secret, for_time=ts, step=step)
        if hmac.compare_digest(cleaned, expected):
            return True, int(ts // step)
    return False, -1


def verify_totp(secret: str, code: str, window: int = 1, step: int = 30) -> bool:
    """Verifies a 6-digit TOTP code allowing +/- `window` 30-second drift steps."""
    ok, _ = verify_totp_with_step(secret, code, window=window, step=step)
    return ok


def build_otpauth_uri(email: str, secret: str, issuer: str = "VNStockPro Bot") -> str:
    label = urllib.parse.quote(f"{issuer}:{email}")
    iss_q = urllib.parse.quote(issuer)
    return f"otpauth://totp/{label}?secret={secret}&issuer={iss_q}&algorithm=SHA1&digits=6&period=30"


# ---------------------------------------------------------------------------
# 4. Signed Revocable Session Tokens (HMAC-SHA256)
# ---------------------------------------------------------------------------

def create_session_token(user_id: str, session_id: str, ttl_seconds: int = 3600) -> Tuple[str, int]:
    now = int(time.time())
    exp = now + int(ttl_seconds)
    payload = {
        "uid": user_id,
        "sid": session_id,
        "iat": now,
        "exp": exp,
        "v": 1,
    }
    body_b64 = base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":")).encode("utf-8")
    ).decode("ascii").rstrip("=")
    sig = hmac.new(_derive_subkey("session-jwt"), body_b64.encode("ascii"), hashlib.sha256).digest()
    sig_b64 = base64.urlsafe_b64encode(sig).decode("ascii").rstrip("=")
    return f"{body_b64}.{sig_b64}", exp


def verify_session_token(token: str) -> Optional[Dict[str, Any]]:
    if not token or "." not in token:
        return None
    try:
        body_b64, sig_b64 = token.strip().split(".", 1)
        expected_sig = hmac.new(_derive_subkey("session-jwt"), body_b64.encode("ascii"), hashlib.sha256).digest()
        expected_b64 = base64.urlsafe_b64encode(expected_sig).decode("ascii").rstrip("=")
        if not hmac.compare_digest(sig_b64, expected_b64):
            return None
        padded = body_b64 + "=" * ((4 - len(body_b64) % 4) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        if not payload.get("uid") or not payload.get("sid"):
            return None
        return payload
    except Exception:
        return None


# ---------------------------------------------------------------------------
# 5. Persistent Brute-Force Rate Limiter & Cooldowns
# ---------------------------------------------------------------------------

def _prune_rl_map(data: Dict[str, Any], now: float) -> Dict[str, Any]:
    cleaned: Dict[str, Any] = {}
    for k, rec in data.items():
        if not isinstance(rec, dict):
            continue
        locked_until = float(rec.get("locked_until", 0.0))
        last_ts = float(rec.get("last_ts", rec.get("first_ts", 0.0)))
        if locked_until > now or (now - last_ts) <= LOCKOUT_SECONDS:
            cleaned[k] = rec
    if len(cleaned) > _MAX_TRACKED_KEYS:
        ordered = sorted(
            cleaned.items(),
            key=lambda kv: float(kv[1].get("last_ts", 0.0)),
            reverse=True,
        )[:_MAX_TRACKED_KEYS]
        cleaned = dict(ordered)
    return cleaned


def check_login_rate_limit(client_key: str) -> Tuple[bool, int]:
    """
    Returns (is_allowed, retry_after_seconds). Read-only on store to avoid write spam.
    """
    now = time.time()
    hk = _hash_rl_key(client_key)
    with _RATE_LOCK:
        data = _load_json_dict(_RL_STORE_KEY, _FAILED_LOGINS)
        rec = data.get(hk)
        if not isinstance(rec, dict):
            return True, 0
        locked_until = float(rec.get("locked_until", 0.0))
        if locked_until > now:
            return False, max(1, int(locked_until - now))
        return True, 0


def record_login_failure(client_key: str, max_attempts: int = MAX_FAILED_ATTEMPTS) -> Tuple[int, bool, int]:
    """
    Records a failed authentication attempt (persistent across Vercel cold starts).
    Returns (attempts_count, newly_locked, lockout_seconds).
    """
    now = time.time()
    hk = _hash_rl_key(client_key)
    limit = max(1, int(max_attempts or MAX_FAILED_ATTEMPTS))
    with _RATE_LOCK:
        data = _prune_rl_map(_load_json_dict(_RL_STORE_KEY, _FAILED_LOGINS), now)
        rec = data.get(hk)
        if not isinstance(rec, dict) or (now - float(rec.get("first_ts", now))) > LOCKOUT_SECONDS:
            rec = {"count": 0, "first_ts": now, "locked_until": 0.0}
        rec["count"] = int(rec.get("count", 0)) + 1
        rec["last_ts"] = now
        newly_locked = False
        if rec["count"] >= limit:
            rec["locked_until"] = now + LOCKOUT_SECONDS
            newly_locked = True
        data[hk] = rec
        _save_json_dict(_RL_STORE_KEY, data, _FAILED_LOGINS)
        return int(rec["count"]), newly_locked, LOCKOUT_SECONDS if newly_locked else 0


def clear_login_failures(client_key: str) -> None:
    hk = _hash_rl_key(client_key)
    with _RATE_LOCK:
        data = _load_json_dict(_RL_STORE_KEY, _FAILED_LOGINS)
        if hk not in data:
            return
        data.pop(hk, None)
        _save_json_dict(_RL_STORE_KEY, _prune_rl_map(data, time.time()), _FAILED_LOGINS)


def check_cooldown(bucket_key: str, cooldown_seconds: float) -> Tuple[bool, int]:
    """Returns (is_allowed, wait_seconds) using persistent cooldown store."""
    now = time.time()
    hk = _hash_rl_key(bucket_key)
    with _RATE_LOCK:
        data = _load_json_dict(_CD_STORE_KEY, _COOLDOWNS)
        last_ts = float(data.get(hk, 0.0) or 0.0)
        elapsed = now - last_ts
        if last_ts > 0 and elapsed < cooldown_seconds:
            return False, max(1, int(cooldown_seconds - elapsed) + 1)
        return True, 0


def mark_cooldown(bucket_key: str, keep_seconds: float = 3600.0) -> None:
    now = time.time()
    hk = _hash_rl_key(bucket_key)
    with _RATE_LOCK:
        raw = _load_json_dict(_CD_STORE_KEY, _COOLDOWNS)
        cleaned: Dict[str, float] = {}
        for k, ts in raw.items():
            try:
                fts = float(ts)
            except Exception:
                continue
            if (now - fts) <= keep_seconds:
                cleaned[k] = fts
        cleaned[hk] = now
        if len(cleaned) > _MAX_TRACKED_KEYS:
            ordered = sorted(cleaned.items(), key=lambda kv: kv[1], reverse=True)[:_MAX_TRACKED_KEYS]
            cleaned = dict(ordered)
        _save_json_dict(_CD_STORE_KEY, cleaned, _COOLDOWNS)


def reset_rate_limiter_for_tests(clear_store: bool = False) -> None:
    with _RATE_LOCK:
        _FAILED_LOGINS.clear()
        _COOLDOWNS.clear()
        if clear_store and _RL_SETTER is not None:
            try:
                _RL_SETTER(_RL_STORE_KEY, "{}")
                _RL_SETTER(_CD_STORE_KEY, "{}")
            except Exception:
                pass
