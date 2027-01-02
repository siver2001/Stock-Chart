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
_LAST_PULL_FAILED = False
_LAST_PUSH_STATUS = "idle"
# 1.0s TTL for non-forced reads collapses simultaneous UI GET bursts (7-10 parallel requests on loadAllData)
# into ONE Supabase revision check without ever weakening write safety (writes always use force=True + CAS OCC).
_PULL_TTL_SECONDS = 1.0 if os.environ.get("VERCEL") == "1" else 0.35
_VAULT_ROW_ID = "primary_bot_vault_v1"
_CLOUD_DISABLED_FOR_TESTS = False


def get_last_push_status() -> str:
    return _LAST_PUSH_STATUS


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
            "last_pull_failed": bool(_LAST_PULL_FAILED),
        }
    if is_vercel:
        return {
            "mode": "vercel_ephemeral_warning",
            "persistent": False,
            "label": "⚠️ Thiếu biến Cloud Vault trên Vercel (sẽ mất khi restart)",
            "is_vercel": True,
            "last_pull_failed": bool(_LAST_PULL_FAILED),
        }
    return {
        "mode": "local_sqlite",
        "persistent": True,
        "label": "💾 Local SQLite AES-256 ✓",
        "is_vercel": False,
        "last_pull_failed": False,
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
    Tracks `_LAST_PULL_FAILED` so a transient Supabase outage can NEVER trigger a blank-DB overwrite!
    """
    global _LAST_PULL_TS, _LOCAL_REVISION, _LAST_PULL_FAILED
    if not is_cloud_vault_configured():
        _LAST_PULL_FAILED = False
        return False

    now = time.time()
    with _SYNC_LOCK:
        if not force and db_path.exists() and (now - _LAST_PULL_TS) < _PULL_TTL_SECONDS and not _LAST_PULL_FAILED:
            return False
        try:
            # Fast lightweight revision check first (20 bytes) so warm Vercel Lambdas NEVER serve stale data!
            if db_path.exists() and not force and _LOCAL_REVISION > 0:
                rev_rows = _supabase_rest(
                    "GET",
                    f"bot_encrypted_vault?vault_id=eq.{_VAULT_ROW_ID}&select=revision",
                )
                _LAST_PULL_TS = time.time()
                _LAST_PULL_FAILED = False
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
            _LAST_PULL_FAILED = False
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
            _LAST_PULL_FAILED = True
            import sys
            print(f"[CloudVault] Pull failed: {exc}", file=sys.stderr)
            return False


def check_cloud_vault_ready_for_register() -> tuple[bool, int, str]:
    """
    Fail-closed guard for /auth/register on Serverless Cloud Vault:
    Verifies directly with Supabase that NO existing vault row exists before allowing
    initial admin registration (prevents cold-start outage vault takeover/overwrite!).
    Returns (allowed, http_status_if_blocked, detail_message).
    """
    if not is_cloud_vault_configured():
        return True, 200, ""
    with _SYNC_LOCK:
        try:
            rows = _supabase_rest(
                "GET",
                f"bot_encrypted_vault?vault_id=eq.{_VAULT_ROW_ID}&select=revision",
            )
            if rows and isinstance(rows, list) and len(rows) > 0 and int(rows[0].get("revision") or 0) > 0:
                return (
                    False,
                    409,
                    "Cloud Vault trên Supabase đã có tài khoản quản trị. Vui lòng tải lại trang và đăng nhập!",
                )
            return True, 200, ""
        except Exception:
            return (
                False,
                503,
                "Không kết nối được Cloud Vault trên Supabase — tạm chặn tạo tài khoản mới để bảo vệ dữ liệu hiện có!",
            )


def invalidate_local_vault_cache() -> None:
    """Forces the next pull_vault_if_needed() to refresh from Supabase (used after aborted local batches)."""
    global _LAST_PULL_TS, _LOCAL_REVISION
    with _SYNC_LOCK:
        _LAST_PULL_TS = 0.0
        _LOCAL_REVISION = 0


def push_vault_snapshot(db_path: Path) -> bool:
    """
    Creates a consistent SQLite backup snapshot, compresses + AES-256-GCM encrypts it,
    and atomically updates Supabase `public.bot_encrypted_vault` with true Compare-And-Swap (CAS) OCC:
    - When _LOCAL_REVISION > 0: uses conditional `PATCH ?vault_id=eq.{id}&revision=eq.{_LOCAL_REVISION}`
      with `Prefer: return=representation`. If another Lambda updated first, PostgREST updates 0 rows
      and returns `[]` -> true atomic `occ_conflict` (ZERO TOCTOU overwrite!).
    - When _LOCAL_REVISION == 0: verifies remote is empty and inserts with `resolution=ignore-duplicates`.
    """
    global _LAST_PULL_TS, _LOCAL_REVISION, _LAST_PUSH_STATUS
    if not is_cloud_vault_configured() or not db_path.exists():
        _LAST_PUSH_STATUS = "skipped"
        return False

    with _SYNC_LOCK:
        if _LAST_PULL_FAILED:
            _LAST_PUSH_STATUS = "error"
            import sys
            print("[CloudVault] Safety abort: refusing push after failed pull!", file=sys.stderr)
            return False
        snap_path = Path(tempfile.gettempdir()) / f"bot_snap_{os.getpid()}_{int(time.time()*1000)}.db"
        try:
            expected_rev = int(_LOCAL_REVISION)
            if expected_rev == 0:
                chk_rows = _supabase_rest(
                    "GET",
                    f"bot_encrypted_vault?vault_id=eq.{_VAULT_ROW_ID}&select=revision",
                )
                if chk_rows and isinstance(chk_rows, list) and len(chk_rows) > 0:
                    remote_now = int(chk_rows[0].get("revision") or 0)
                    if remote_now > 0:
                        _LAST_PUSH_STATUS = "occ_conflict"
                        _LAST_PULL_TS = 0.0
                        import sys
                        print(
                            f"[CloudVault] OCC safety abort: skipped cold push (local=0 < remote={remote_now})",
                            file=sys.stderr,
                        )
                        return False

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
            # Monotonic millisecond revision so concurrent Vercel Lambdas NEVER regress revision numbers!
            next_rev = max(expected_rev + 1, int(time.time() * 1000))
            updated_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            last_exc: Optional[Exception] = None
            cas_result: Any = None
            for attempt in range(3):
                try:
                    if expected_rev > 0:
                        cas_result = _supabase_rest(
                            "PATCH",
                            f"bot_encrypted_vault?vault_id=eq.{_VAULT_ROW_ID}&revision=eq.{expected_rev}",
                            payload={
                                "ciphertext": ct,
                                "revision": next_rev,
                                "updated_at": updated_iso,
                            },
                            extra_headers={"Prefer": "return=representation"},
                        )
                    else:
                        cas_result = _supabase_rest(
                            "POST",
                            "bot_encrypted_vault?on_conflict=vault_id",
                            payload={
                                "vault_id": _VAULT_ROW_ID,
                                "ciphertext": ct,
                                "revision": next_rev,
                                "updated_at": updated_iso,
                            },
                            extra_headers={"Prefer": "resolution=ignore-duplicates,return=representation"},
                        )
                    last_exc = None
                    break
                except urllib.error.HTTPError as he:
                    last_exc = he
                    if he.code in (429, 500, 502, 503, 504) and attempt < 2:
                        time.sleep(0.4 * (attempt + 1))
                        continue
                    raise
                except Exception as ne:
                    last_exc = ne
                    if attempt < 2:
                        time.sleep(0.4 * (attempt + 1))
                        continue
                    raise
            if last_exc is not None:
                raise last_exc
            if not (isinstance(cas_result, list) and len(cas_result) > 0):
                # Atomic CAS updated/inserted 0 rows -> another Lambda committed first!
                _LAST_PUSH_STATUS = "occ_conflict"
                _LAST_PULL_TS = 0.0
                import sys
                print(
                    f"[CloudVault] Atomic CAS OCC conflict (expected_rev={expected_rev}) — aborting overwrite cleanly.",
                    file=sys.stderr,
                )
                return False
            _LOCAL_REVISION = next_rev
            _LAST_PULL_TS = time.time()
            _LAST_PUSH_STATUS = "ok"
            return True
        except Exception as exc:
            _LAST_PUSH_STATUS = "error"
            if expected_rev > 0:
                _LOCAL_REVISION = 0
                _LAST_PULL_TS = 0.0
            import sys
            print(f"[CloudVault] Push failed: {exc}", file=sys.stderr)
            return False
        finally:
            try:
                snap_path.unlink(missing_ok=True)
            except Exception:
                pass
