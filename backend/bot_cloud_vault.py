"""
Zero-Trust Encrypted Cloud Persistence for SQLite Bot Vault on Vercel Serverless.
Architecture:
- Compresses SQLite DB (zlib) + Encrypts with AES-256-GCM (using BOT_MASTER_KEY env var)
- Stores opaque ciphertext snapshot in Supabase table `public.bot_encrypted_vault`
  accessed STRICTLY via `SUPABASE_SERVICE_ROLE_KEY` (RLS blocks anon/authenticated 100%!)
- Zero external DB driver dependencies (uses Python stdlib urllib.request -> ultra-fast Vercel builds!)
- Automatically pulls latest snapshot on cold start / stale read on Vercel, and pushes after writes!
"""

from __future__ import annotations

import base64
import json
import os
import sqlite3
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zlib
from pathlib import Path
from typing import Any, Dict, Optional

from bot_security import decrypt_secret, encrypt_secret

_SYNC_LOCK = threading.RLock()
_LAST_PULL_TS = 0.0
_LOCAL_REVISION = 0
_PULL_TTL_SECONDS = 0.0 if os.environ.get("VERCEL") == "1" else 0.35
_VAULT_ROW_ID = "primary_bot_vault_v1"
_CLOUD_DISABLED_FOR_TESTS = False


def set_cloud_disabled_for_tests(disabled: bool) -> None:
    global _CLOUD_DISABLED_FOR_TESTS
    _CLOUD_DISABLED_FOR_TESTS = bool(disabled)


def _get_cloud_config() -> Dict[str, str]:
    url = (os.environ.get("BOT_SUPABASE_URL") or os.environ.get("SUPABASE_URL") or "").strip().rstrip("/")
    key = (os.environ.get("BOT_SUPABASE_SERVICE_KEY") or os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or "").strip()
    master = (os.environ.get("BOT_MASTER_KEY") or "").strip()
    return {"url": url, "service_key": key, "master_key": master}


def is_cloud_vault_configured() -> bool:
    if _CLOUD_DISABLED_FOR_TESTS:
        return False
    cfg = _get_cloud_config()
    return bool(cfg["url"] and cfg["service_key"] and len(cfg["master_key"]) >= 16)


def get_storage_status() -> Dict[str, Any]:
    is_vercel = os.environ.get("VERCEL") == "1"
    cloud_ok = is_cloud_vault_configured()
    if cloud_ok:
        return {
            "mode": "cloud_supabase_encrypted",
            "persistent": True,
            "label": "☁️ Cloud Vault AES-256 ✓ (Bền vững 24/7)",
            "is_vercel": is_vercel,
        }
    if is_vercel:
        return {
            "mode": "vercel_ephemeral_warning",
            "persistent": False,
            "label": "⚠️ Thiếu biến Cloud Vault trên Vercel (sẽ mất khi restart)",
            "is_vercel": True,
        }
    return {
        "mode": "local_sqlite",
        "persistent": True,
        "label": "💾 Local SQLite AES-256 ✓",
        "is_vercel": False,
    }


def _supabase_rest(method: str, path_qs: str, payload: Optional[Dict[str, Any]] = None, extra_headers: Optional[Dict[str, str]] = None):
    cfg = _get_cloud_config()
    url = f"{cfg['url']}/rest/v1/{path_qs}"
    skey = cfg["service_key"]
    headers = {
        "apikey": skey,
        "Content-Type": "application/json",
        "User-Agent": "VNStockProCloudVault/1.0",
    }
    # Legacy JWT service_role keys (eyJ...) require Authorization: Bearer;
    # New Supabase Secret keys (sb_secret_...) authenticate strictly via `apikey` header!
    if skey.count(".") == 2:
        headers["Authorization"] = f"Bearer {skey}"
    if extra_headers:
        headers.update(extra_headers)
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=10) as resp:
        raw = resp.read().decode("utf-8", errors="ignore")
        return json.loads(raw) if raw else None


def encode_db_bytes(raw_bytes: bytes) -> str:
    compressed = zlib.compress(raw_bytes, level=6)
    b64 = base64.b64encode(compressed).decode("ascii")
    return encrypt_secret(b64, aad=f"cloud_vault:{_VAULT_ROW_ID}")


def decode_db_bytes(ciphertext: str) -> bytes:
    b64 = decrypt_secret(ciphertext, aad=f"cloud_vault:{_VAULT_ROW_ID}")
    compressed = base64.b64decode(b64.encode("ascii"))
    return zlib.decompress(compressed)


def pull_vault_if_needed(db_path: Path, force: bool = False) -> bool:
    """
    Downloads & decrypts latest encrypted SQLite snapshot from Supabase if running in Cloud mode.
    Returns True if a remote snapshot was restored locally.
    """
    global _LAST_PULL_TS, _LOCAL_REVISION
    if not is_cloud_vault_configured():
        return False

    now = time.time()
    with _SYNC_LOCK:
        if not force and db_path.exists() and (now - _LAST_PULL_TS) < _PULL_TTL_SECONDS:
            return False
        try:
            # Fast lightweight revision check first (20 bytes) so warm Vercel Lambdas NEVER serve stale data!
            if db_path.exists() and not force and _LOCAL_REVISION > 0:
                rev_rows = _supabase_rest(
                    "GET",
                    f"bot_encrypted_vault?vault_id=eq.{_VAULT_ROW_ID}&select=revision",
                )
                _LAST_PULL_TS = time.time()
                if not rev_rows or not isinstance(rev_rows, list) or len(rev_rows) == 0:
                    return False
                remote_rev_only = int(rev_rows[0].get("revision") or 0)
                if remote_rev_only <= _LOCAL_REVISION:
                    return False

            rows = _supabase_rest(
                "GET",
                f"bot_encrypted_vault?vault_id=eq.{_VAULT_ROW_ID}&select=ciphertext,revision",
            )
            _LAST_PULL_TS = time.time()
            if not rows or not isinstance(rows, list) or len(rows) == 0:
                return False
            row = rows[0]
            remote_rev = int(row.get("revision") or 0)
            ct = str(row.get("ciphertext") or "")
            if not ct:
                return False
            if db_path.exists() and remote_rev <= _LOCAL_REVISION and not force:
                return False

            raw_db = decode_db_bytes(ct)
            # Validate SQLite header magic bytes before replacing local DB (blocks corrupt snapshots!)
            if not raw_db or len(raw_db) < 100 or raw_db[:16] != b"SQLite format 3\x00":
                return False
            db_path.parent.mkdir(parents=True, exist_ok=True)
            # Clean stale WAL/SHM before atomic swap
            for suffix in ("-wal", "-shm"):
                p = Path(str(db_path) + suffix)
                if p.exists():
                    try:
                        p.unlink()
                    except Exception:
                        pass
            tmp_file = db_path.parent / f".restore_{os.getpid()}_{int(time.time()*1000)}.db"
            tmp_file.write_bytes(raw_db)
            os.replace(str(tmp_file), str(db_path))
            _LOCAL_REVISION = remote_rev
            return True
        except Exception as exc:
            import sys
            print(f"[CloudVault] Push failed: {exc}", file=sys.stderr)
            return False


def push_vault_snapshot(db_path: Path) -> bool:
    """
    Creates a consistent SQLite backup snapshot, compresses + AES-256-GCM encrypts it,
    and upserts it to Supabase `public.bot_encrypted_vault`.
    """
    global _LAST_PULL_TS, _LOCAL_REVISION
    if not is_cloud_vault_configured() or not db_path.exists():
        return False

    with _SYNC_LOCK:
        snap_path = Path(tempfile.gettempdir()) / f"bot_snap_{os.getpid()}_{int(time.time()*1000)}.db"
        try:
            # Use SQLite online backup API to produce a 100% consistent single-file DB (flushes WAL!)
            src = sqlite3.connect(str(db_path), timeout=15.0)
            dst = sqlite3.connect(str(snap_path))
            try:
                src.backup(dst)
            finally:
                dst.close()
                src.close()

            raw_bytes = snap_path.read_bytes()
            ct = encode_db_bytes(raw_bytes)
            # Optimistic concurrency guard: abort push if another Lambda saved a newer revision mid-flight
            if _LOCAL_REVISION > 0:
                chk_rows = _supabase_rest(
                    "GET",
                    f"bot_encrypted_vault?vault_id=eq.{_VAULT_ROW_ID}&select=revision",
                )
                if chk_rows and isinstance(chk_rows, list) and len(chk_rows) > 0:
                    remote_now = int(chk_rows[0].get("revision") or 0)
                    if remote_now > _LOCAL_REVISION:
                        import sys
                        print(f"[CloudVault] OCC conflict: skipped push (local={_LOCAL_REVISION} < remote={remote_now})", file=sys.stderr)
                        return False
            # Monotonic millisecond revision so concurrent Vercel Lambdas NEVER regress revision numbers!
            next_rev = max(_LOCAL_REVISION + 1, int(time.time() * 1000))
            _supabase_rest(
                "POST",
                "bot_encrypted_vault?on_conflict=vault_id",
                payload={
                    "vault_id": _VAULT_ROW_ID,
                    "ciphertext": ct,
                    "revision": next_rev,
                    "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                },
                extra_headers={"Prefer": "resolution=merge-duplicates,return=minimal"},
            )
            _LOCAL_REVISION = next_rev
            _LAST_PULL_TS = time.time()
            return True
        except Exception as exc:
            import sys
            print(f"[CloudVault] Push failed: {exc}", file=sys.stderr)
            return False
        finally:
            try:
                snap_path.unlink(missing_ok=True)
            except Exception:
                pass
