"""
Zero-Trust Binance USD-M Futures Execution Connector (TESTNET & LIVE).
- Supports BOTH Binance Futures Testnet (https://testnet.binancefuture.com) and Live (https://fapi.binance.com)
- Decrypts API credentials strictly in-memory via bot_storage.decrypt_account_credentials_internal()
  and NEVER logs or returns plaintext secrets
- Auto-fetches & caches Binance exchangeInfo stepSize/tickSize for exact Decimal precision rounding
- Enforces ISOLATED margin + leverage cap BEFORE every entry
- Attaches a server-side STOP_MARKET (closePosition=true) directly on Binance after every entry
  so your position stays protected even if your PC/VPS loses power or internet!
- Supports Partial TP 50% (reduceOnly) + Breakeven SL replacement + Chandelier Trail SL updates + Panic Close
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from bot_storage import decrypt_account_credentials_internal

DEMO_FAPI_BASE = "https://demo-fapi.binance.com"
TESTNET_FAPI_BASE = "https://testnet.binancefuture.com"
LIVE_FAPI_BASE = "https://fapi.binance.com"
LIVE_SAPI_BASE = "https://api.binance.com"

_EXCHANGE_INFO_LOCK = threading.Lock()
_EXCHANGE_INFO_CACHE: Dict[str, Dict[str, Any]] = {}
_EXCHANGE_INFO_TTL_SEC = 3600.0
_PREFERRED_TESTNET_BASE: Dict[str, str] = {}
_TIME_OFFSET_MS: Dict[str, int] = {}
_STATE_LOCK = threading.Lock()


def _base_url_for_mode(mode: str, account_id: str = "") -> str:
    if str(mode or "").upper() == "LIVE":
        return LIVE_FAPI_BASE
    if account_id:
        with _STATE_LOCK:
            pref = _PREFERRED_TESTNET_BASE.get(account_id)
        if pref:
            return pref
    return DEMO_FAPI_BASE


def _normalize_pem_key(raw_secret: str) -> bytes:
    """Reconstructs clean PEM newlines even if pasted into a single-line input box."""
    s = str(raw_secret or "").strip()
    m = re.match(r"^(-----BEGIN [^-]+-----)\s*(.*?)\s*(-----END [^-]+-----)$", s, flags=re.DOTALL)
    if not m:
        return s.encode("utf-8")
    header, body, footer = m.group(1), re.sub(r"\s+", "", m.group(2)), m.group(3)
    wrapped = "\n".join(body[i:i + 64] for i in range(0, len(body), 64))
    return f"{header}\n{wrapped}\n{footer}\n".encode("utf-8")


def _sign_query(params: Dict[str, Any], api_secret: str, time_offset_ms: int = 0) -> str:
    clean = {k: v for k, v in params.items() if v is not None}
    clean["timestamp"] = int(time.time() * 1000) + int(time_offset_ms)
    clean.setdefault("recvWindow", 10000)
    qs = urllib.parse.urlencode(clean)
    sec_str = str(api_secret or "").strip()
    if "-----BEGIN" in sec_str and "PRIVATE KEY" in sec_str:
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ed25519, padding, rsa
        from cryptography.hazmat.primitives.serialization import load_pem_private_key

        priv = load_pem_private_key(_normalize_pem_key(sec_str), password=None)
        if isinstance(priv, ed25519.Ed25519PrivateKey):
            sig_bytes = priv.sign(qs.encode("ascii"))
        elif isinstance(priv, rsa.RSAPrivateKey):
            sig_bytes = priv.sign(qs.encode("ascii"), padding.PKCS1v15(), hashes.SHA256())
        else:
            raise ValueError("Unsupported asymmetric Binance private key type (use Ed25519 or RSA).")
        sig_b64 = base64.b64encode(sig_bytes).decode("ascii")
        sig = urllib.parse.quote(sig_b64, safe="")
    else:
        sig = hmac.new(sec_str.encode("utf-8"), qs.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{qs}&signature={sig}"


def _get_binance_proxy_url() -> str:
    return (
        os.environ.get("BOT_BINANCE_PROXY_URL")
        or os.environ.get("BINANCE_PROXY_URL")
        or ""
    ).strip()


def _as_bool(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    return str(val or "").strip().lower() in ("true", "1", "yes")


def _first_pos_float(*vals: Any) -> float:
    """Returns the first finite float > 0.0 (safely skips Binance string zeros like '0.00000' which are truthy in Python!)."""
    for v in vals:
        if v is None or v == "":
            continue
        try:
            f = float(v)
            if f > 0.0 and f == f and f != float("inf"):
                return f
        except (TypeError, ValueError):
            continue
    return 0.0


def _extract_fill_price(res: Any, *fallbacks: Any) -> float:
    if isinstance(res, dict):
        ap = _first_pos_float(res.get("avgPrice"))
        if ap > 0.0:
            return ap
        cq = _first_pos_float(res.get("cumQuote"))
        eq = _first_pos_float(res.get("executedQty"))
        if cq > 0.0 and eq > 0.0:
            return round(cq / eq, 8)
        px = _first_pos_float(res.get("price"))
        if px > 0.0:
            return px
    return _first_pos_float(*fallbacks)


def _is_protective_stop_order(o: Dict[str, Any]) -> bool:
    otype = str(o.get("orderType") or o.get("type") or "").upper()
    if "STOP" not in otype:
        return False
    has_cp = "closePosition" in o
    has_ro = "reduceOnly" in o
    if has_cp or has_ro:
        cp_true = str(o.get("closePosition", "")).lower() == "true"
        ro_true = str(o.get("reduceOnly", "")).lower() == "true"
        if not (cp_true or ro_true):
            return False
    return True


def _get_active_stop_price(account_id: str, mode: str, symbol: str) -> float:
    """Read-only lookup of current active protective STOP_MARKET price on Binance (Algo + classic) before cancelling."""
    sym = symbol.upper()
    a_ok, a_data = _signed_fapi(account_id, mode, "GET", "/fapi/v1/openAlgoOrders", {"symbol": sym})
    if a_ok:
        a_rows = a_data if isinstance(a_data, list) else (a_data.get("orders", []) if isinstance(a_data, dict) else [])
        for a in a_rows:
            if isinstance(a, dict) and _is_protective_stop_order(a):
                sp = _first_pos_float(a.get("triggerPrice"), a.get("stopPrice"))
                if sp > 0:
                    return sp
    o_ok, o_data = _signed_fapi(account_id, mode, "GET", "/fapi/v1/openOrders", {"symbol": sym})
    if o_ok and isinstance(o_data, list):
        for o in o_data:
            if isinstance(o, dict) and _is_protective_stop_order(o):
                sp = _first_pos_float(o.get("stopPrice"))
                if sp > 0:
                    return sp
    return 0.0


def _scrub_http_error(msg: str) -> str:
    s = re.sub(r"://[^/\s@]+@", "://***@", str(msg or ""))
    return re.sub(r"signature=[A-Za-z0-9%._-]+", "signature=***", s)


def _http_request(
    url: str,
    method: str = "GET",
    headers: Optional[Dict[str, str]] = None,
    timeout: int = 12,
) -> Tuple[bool, Any]:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "VNStockProBot/3.0", **(headers or {})},
        method=method,
    )
    proxy_url = _get_binance_proxy_url()
    opener = (
        urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy_url, "https": proxy_url}))
        if proxy_url
        else None
    )
    try:
        ctx_resp = opener.open(req, timeout=timeout) if opener else urllib.request.urlopen(req, timeout=timeout)
        with ctx_resp as resp:
            raw = resp.read().decode("utf-8", errors="ignore")
            return True, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        try:
            body = e.read().decode("utf-8", errors="ignore")
            parsed = json.loads(body) if body else {"code": e.code, "msg": _scrub_http_error(str(e))}
            return False, parsed
        except Exception:
            return False, {"code": e.code, "msg": _scrub_http_error(str(e))}
    except Exception as e:
        return False, {"code": -1, "msg": _scrub_http_error(str(e))}


def _signed_fapi(
    account_id: str,
    mode: str,
    method: str,
    path: str,
    params: Optional[Dict[str, Any]] = None,
) -> Tuple[bool, Any]:
    creds = decrypt_account_credentials_internal(account_id)
    if not creds or not creds.get("api_key") or not creds.get("api_secret"):
        return False, {"code": -401, "msg": "Tài khoản chưa gắn API Key Binance trong két sắt mã hóa."}

    is_live = str(mode or "").upper() == "LIVE"
    primary_base = _base_url_for_mode(mode, account_id)

    def _call_once(base_url: str, force_time_sync: bool = False) -> Tuple[bool, Any]:
        if force_time_sync:
            t_ok, t_data = _http_request(f"{base_url}/fapi/v1/time", method="GET", timeout=6)
            if t_ok and isinstance(t_data, dict) and t_data.get("serverTime"):
                with _STATE_LOCK:
                    _TIME_OFFSET_MS[base_url] = int(t_data["serverTime"]) - int(time.time() * 1000)
        with _STATE_LOCK:
            offset = _TIME_OFFSET_MS.get(base_url, 0)
        signed_qs = _sign_query(dict(params or {}), creds["api_secret"], time_offset_ms=offset)
        return _http_request(
            f"{base_url}{path}?{signed_qs}",
            method=method,
            headers={"X-MBX-APIKEY": creds["api_key"]},
        )

    ok, data = _call_once(primary_base)
    if (not ok) and isinstance(data, dict) and data.get("code") == -1021:
        ok, data = _call_once(primary_base, force_time_sync=True)
    if ok:
        if not is_live:
            with _STATE_LOCK:
                _PREFERRED_TESTNET_BASE[account_id] = primary_base
        return True, data

    # Auto-fallback between official Demo Trading (demo-fapi.binance.com) and legacy Testnet (testnet.binancefuture.com)
    if not is_live:
        alt_base = TESTNET_FAPI_BASE if primary_base == DEMO_FAPI_BASE else DEMO_FAPI_BASE
        ok2, data2 = _call_once(alt_base)
        if (not ok2) and isinstance(data2, dict) and data2.get("code") == -1021:
            ok2, data2 = _call_once(alt_base, force_time_sync=True)
        if ok2:
            with _STATE_LOCK:
                _PREFERRED_TESTNET_BASE[account_id] = alt_base
            return True, data2
    return False, data


# ---------------------------------------------------------------------------
# Precision Rounding (LOT_SIZE & PRICE_FILTER)
# ---------------------------------------------------------------------------

def _get_symbol_filters(mode: str, symbol: str, account_id: str = "") -> Dict[str, Any]:
    base = _base_url_for_mode(mode, account_id)
    sym_u = symbol.upper()
    now = time.time()
    fallback_flt: Dict[str, Any] = {
        "stepSize": "0.001", "tickSize": "0.01", "minQty": "0.001", "maxQty": "1000000000",
        "marketStepSize": "0.001", "marketMinQty": "0.001", "marketMaxQty": "1000000000",
        "minNotional": "5.0", "_fallback": True,
    }
    stale_cached: Optional[Dict[str, Any]] = None
    with _EXCHANGE_INFO_LOCK:
        cached = _EXCHANGE_INFO_CACHE.get(base)
        if cached:
            stale_cached = cached["symbols"].get(sym_u)
            if (now - cached["ts"]) < _EXCHANGE_INFO_TTL_SEC:
                return stale_cached if stale_cached is not None else fallback_flt

    ok, data = _http_request(f"{base}/fapi/v1/exchangeInfo", method="GET", timeout=12)
    if (not ok) and str(mode or "").upper() != "LIVE":
        ok, data = _http_request(f"{TESTNET_FAPI_BASE}/fapi/v1/exchangeInfo", method="GET", timeout=12)
    if ok and isinstance(data, dict) and "symbols" in data:
        sym_map: Dict[str, Dict[str, Any]] = {}
        for s in data.get("symbols", []):
            name = str(s.get("symbol", "")).upper()
            step, tick, min_q, max_q, min_notional = "0.001", "0.01", "0.001", "1000000000", "5.0"
            mkt_step, mkt_min_q, mkt_max_q = "", "", ""
            for f in s.get("filters", []):
                ft = f.get("filterType")
                if ft == "LOT_SIZE":
                    step = str(f.get("stepSize") or step)
                    min_q = str(f.get("minQty") or min_q)
                    max_q = str(f.get("maxQty") or max_q)
                elif ft == "MARKET_LOT_SIZE":
                    mkt_step = str(f.get("stepSize") or mkt_step)
                    mkt_min_q = str(f.get("minQty") or mkt_min_q)
                    mkt_max_q = str(f.get("maxQty") or mkt_max_q)
                elif ft == "PRICE_FILTER":
                    tick = str(f.get("tickSize") or tick)
                elif ft == "MIN_NOTIONAL":
                    min_notional = str(f.get("notional") or f.get("minNotional") or min_notional)
            sym_map[name] = {
                "stepSize": step,
                "tickSize": tick,
                "minQty": min_q,
                "maxQty": max_q,
                "marketStepSize": mkt_step or step,
                "marketMinQty": mkt_min_q or min_q,
                "marketMaxQty": mkt_max_q or max_q,
                "minNotional": min_notional,
            }
        with _EXCHANGE_INFO_LOCK:
            _EXCHANGE_INFO_CACHE[base] = {"ts": now, "symbols": sym_map}
        return sym_map.get(sym_u, fallback_flt)

    return stale_cached if stale_cached is not None else fallback_flt


def round_to_step(value: float, step_str: str, round_nearest: bool = False) -> str:
    """
    Rounds value cleanly to exact Binance stepSize / tickSize string (no scientific notation).
    - Default floors DOWN safely with 1e-9 IEEE-754 epsilon so `1.90 + 0.95 = 2.8499999999999996`
      becomes exact `"2.85"` instead of `"2.84"` (prevents 1-stepSize dust leftovers!).
    - `round_nearest=True` rounds to nearest step (ideal for 100% reduceOnly closes).
    """
    if value <= 0:
        return "0"
    try:
        from decimal import ROUND_HALF_UP
        step = Decimal(str(step_str)).normalize()
        if step <= 0:
            return f"{value:.4f}"
        d_val = Decimal(str(value))
        if round_nearest:
            quantized = (d_val / step).to_integral_value(rounding=ROUND_HALF_UP) * step
        else:
            eps = step * Decimal("1e-9")
            quantized = ((d_val + eps) // step) * step
        return format(quantized.normalize(), "f")
    except Exception:
        return f"{value:.4f}"


def is_binance_futures_symbol(symbol: str) -> bool:
    s = str(symbol or "").upper().strip()
    return s.endswith("USDT") and len(s) >= 5


# ---------------------------------------------------------------------------
# 1. Connection, Position Mode (One-Way vs Hedge) & Real-Time Account Snapshot
# ---------------------------------------------------------------------------

def get_position_mode(account_id: str, mode: str) -> Tuple[bool, bool]:
    """Returns (ok, is_hedge_mode). Binance Bot requires One-Way Mode (dualSidePosition == False)."""
    ok, data = _signed_fapi(account_id, mode, "GET", "/fapi/v1/positionSide/dual")
    if not ok or not isinstance(data, dict):
        return False, False
    return True, bool(data.get("dualSidePosition", False))


def ensure_one_way_mode(account_id: str, mode: str) -> Tuple[bool, str]:
    """Checks if account is in Hedge Mode; tries switching to One-Way Mode if safe (no open positions)."""
    ok, is_hedge = get_position_mode(account_id, mode)
    if not ok:
        return True, ""  # Don't false-block if endpoint temporarily unreachable
    if not is_hedge:
        return True, ""
    sw_ok, sw_res = _signed_fapi(account_id, mode, "POST", "/fapi/v1/positionSide/dual", {"dualSidePosition": "false"})
    if sw_ok:
        return True, "Đã tự động chuyển Binance Futures sang chế độ One-Way Mode (Một chiều)."
    msg = sw_res.get("msg") if isinstance(sw_res, dict) else str(sw_res)
    return False, (
        "⚠️ Tài khoản Binance Futures đang ở chế độ HEDGE MODE (2 chiều đồng thời) nên không thể tự đặt lệnh! "
        f"Hãy đóng hết lệnh đang mở rồi vào Binance Futures → Cài đặt → Position Mode → chọn One-Way Mode ({msg})."
    )


def get_exchange_snapshot(account_id: str, mode: str, include_open_orders: bool = True) -> Dict[str, Any]:
    """
    Single atomic exchange reconciliation snapshot:
    - Exact USDT walletBalance, availableBalance, totalUnrealizedProfit
    - All live open positions on Binance mapped by symbol
    - All live open orders (including STOP_MARKET protection orders) mapped by symbol
    """
    env_label = "BINANCE FUTURES LIVE" if str(mode).upper() == "LIVE" else "BINANCE FUTURES TESTNET"
    ok, data = _signed_fapi(account_id, mode, "GET", "/fapi/v2/account")
    if not ok or not isinstance(data, dict):
        code = data.get("code") if isinstance(data, dict) else -1
        msg = data.get("msg") if isinstance(data, dict) else str(data)
        return {
            "ok": False,
            "code": code,
            "environment": env_label,
            "error": f"Không đồng bộ được {env_label} (code={code}): {msg}",
        }

    usdt_wallet = 0.0
    usdt_avail = 0.0
    usdt_upnl = 0.0
    for asset in data.get("assets", []):
        if str(asset.get("asset", "")).upper() == "USDT":
            usdt_wallet = float(asset.get("walletBalance") or 0.0)
            usdt_avail = float(asset.get("availableBalance") or 0.0)
            usdt_upnl = float(asset.get("unrealizedProfit") or 0.0)
            break

    positions_map: Dict[str, Dict[str, Any]] = {}
    for p in data.get("positions", []):
        amt = float(p.get("positionAmt") or 0.0)
        if abs(amt) <= 0:
            continue
        sym = str(p.get("symbol", "")).upper()
        entry_px = float(p.get("entryPrice") or 0.0)
        raw_notl = abs(float(p.get("notional") or 0.0))
        notional_val = raw_notl or (abs(amt) * entry_px)
        live_mark_px = _first_pos_float(
            p.get("markPrice"),
            (raw_notl / abs(amt)) if (raw_notl > 0 and abs(amt) > 0) else 0.0,
        )
        positions_map[sym] = {
            "symbol": sym,
            "positionAmt": amt,
            "side": "LONG" if amt > 0 else "SHORT",
            "qty": abs(amt),
            "entryPrice": entry_px,
            "markPrice": live_mark_px,
            "unrealizedProfit": float(p.get("unrealizedProfit") or 0.0),
            "notional": round(notional_val, 4),
            "isolatedMargin": _first_pos_float(p.get("isolatedWallet"), p.get("initialMargin")),
            "leverage": float(p.get("leverage") or 1.0),
            "isolated": bool(p.get("isolated", True)),
        }

    open_orders_map: Dict[str, List[Dict[str, Any]]] = {}
    open_orders_ok = True
    open_algo_orders_ok = True
    if include_open_orders:
        ord_ok, ord_data = _signed_fapi(account_id, mode, "GET", "/fapi/v1/openOrders")
        open_orders_ok = bool(ord_ok and isinstance(ord_data, list))
        if open_orders_ok:
            for o in ord_data:
                sym = str(o.get("symbol", "")).upper()
                open_orders_map.setdefault(sym, []).append(
                    {
                        "orderId": str(o.get("orderId", "")),
                        "type": str(o.get("type", "")).upper(),
                        "side": str(o.get("side", "")).upper(),
                        "stopPrice": float(o.get("stopPrice") or 0.0),
                        "price": float(o.get("price") or 0.0),
                        "reduceOnly": _as_bool(o.get("reduceOnly", False)),
                        "closePosition": _as_bool(o.get("closePosition", False)),
                        "isAlgo": False,
                    }
                )
        # Also include Binance USD-M Futures Algo Conditional Orders (/fapi/v1/openAlgoOrders)
        algo_ok, algo_data = _signed_fapi(account_id, mode, "GET", "/fapi/v1/openAlgoOrders")
        open_algo_orders_ok = bool(algo_ok)
        if open_algo_orders_ok:
            algo_rows = algo_data if isinstance(algo_data, list) else (algo_data.get("orders", []) if isinstance(algo_data, dict) else [])
            for a in algo_rows:
                sym = str(a.get("symbol", "")).upper()
                if not sym:
                    continue
                open_orders_map.setdefault(sym, []).append(
                    {
                        "orderId": str(a.get("algoId") or a.get("orderId") or ""),
                        "type": str(a.get("orderType") or a.get("type") or "").upper(),
                        "side": str(a.get("side", "")).upper(),
                        "stopPrice": _first_pos_float(a.get("triggerPrice"), a.get("stopPrice")),
                        "price": float(a.get("price") or 0.0),
                        "reduceOnly": _as_bool(a.get("reduceOnly", False)),
                        "closePosition": _as_bool(a.get("closePosition", False)),
                        "isAlgo": True,
                    }
                )

    return {
        "ok": True,
        "environment": env_label,
        "can_trade": bool(data.get("canTrade", True)),
        "usdt_wallet_balance": round(usdt_wallet, 2),
        "usdt_available_balance": round(usdt_avail, 2),
        "usdt_unrealized_profit": round(usdt_upnl, 2),
        "positions": positions_map,
        "open_orders": open_orders_map,
        "open_orders_ok": open_orders_ok,
        "open_algo_orders_ok": open_algo_orders_ok,
    }


def get_recent_close_fill(
    account_id: str,
    mode: str,
    symbol: str,
    since_ms: int = 0,
    exact_start: bool = False,
) -> Optional[Dict[str, Any]]:
    """
    Fetches most recent closing trades on Binance for a symbol closed externally (server SL or manual close).
    Queries the newest 500 userTrades WITHOUT startTime (avoids both Binance's 7-day -1127 rejection
    AND oldest-first truncation when a position takes >20 partial fills!), never fabricates realized_pnl=0,
    and omits commission when non-stablecoin fee assets (e.g. BNB) are present so callers fall back safely.
    """
    sym = symbol.upper()
    eff_since = (int(since_ms) if exact_start else max(0, int(since_ms) - 60_000)) if since_ms > 0 else 0
    ok, data = _signed_fapi(account_id, mode, "GET", "/fapi/v1/userTrades", {"symbol": sym, "limit": 500})
    if not ok or not isinstance(data, list) or not data:
        return None
    if eff_since > 0:
        filtered = [t for t in data if int(t.get("time") or 0) >= eff_since]
        if not filtered:
            return None
        data = filtered
    # Aggregate realized closing fills (trades with non-zero realizedPnl)
    closing = [t for t in data if abs(float(t.get("realizedPnl") or 0.0)) > 0]
    if not closing:
        return None
    total_qty = sum(abs(float(t.get("qty") or 0.0)) for t in closing)
    vwap = (
        sum(abs(float(t.get("qty") or 0.0)) * float(t.get("price") or 0.0) for t in closing) / total_qty
        if total_qty > 0
        else float(closing[-1].get("price") or 0.0)
    )
    total_rpnl = sum(float(t.get("realizedPnl") or 0.0) for t in closing)
    stable_assets = ("USDT", "BUSD", "USDC", "")
    all_stable_fees = all(str(t.get("commissionAsset") or "").upper() in stable_assets for t in closing)
    result: Dict[str, Any] = {
        "exit_price": round(vwap, 6),
        "realized_pnl": round(total_rpnl, 4),
        "time_ms": int(closing[-1].get("time") or 0),
    }
    if all_stable_fees:
        total_fee = sum(abs(float(t.get("commission") or 0.0)) for t in closing)
        result["commission"] = round(total_fee, 4)
    return result


def test_binance_connection(account_id: str, mode: str) -> Dict[str, Any]:
    snap = get_exchange_snapshot(account_id, mode, include_open_orders=False)
    if not snap.get("ok"):
        raw_err = str(snap.get("error", "Không kết nối được Binance Futures."))
        low = raw_err.lower()
        is_geo = ("restricted location" in low) or ("451" in low) or ("eligibility" in low)
        friendly = (
            "🌐 Binance LIVE chặn IP máy chủ Vercel (HTTP 451 Restricted Location — vùng Mỹ). "
            "API Key của bạn hoàn toàn ĐÚNG! Để chạy Binance LIVE cần đổi Vercel Region sang Seoul/Tokyo (hoặc dùng BOT_BINANCE_PROXY_URL / VPS Việt Nam chung Cloud Vault)."
            if is_geo
            else raw_err
        )
        return {
            "ok": False,
            "geo_blocked": is_geo,
            "environment": snap.get("environment", "BINANCE FUTURES"),
            "message": friendly,
        }

    env_label = snap["environment"]
    usdt_wallet = snap["usdt_wallet_balance"]
    usdt_avail = snap["usdt_available_balance"]
    open_pos = [
        {
            "symbol": p["symbol"],
            "positionAmt": p["positionAmt"],
            "entryPrice": p["entryPrice"],
            "unrealizedProfit": p["unrealizedProfit"],
            "leverage": p["leverage"],
        }
        for p in snap["positions"].values()
    ]

    # Check Position Mode (One-Way vs Hedge Mode)
    hedge_mode_warning = ""
    pm_ok, is_hedge = get_position_mode(account_id, mode)
    if pm_ok and is_hedge:
        hedge_mode_warning = (
            "⚠️ Binance Futures đang bật HEDGE MODE (2 chiều)! "
            "Hãy vào Binance Futures → Preferences → Position Mode → đổi sang One-Way Mode để Bot đặt lệnh không bị lỗi -4061."
        )

    # Security audit on LIVE: verify Withdraw permission is DISABLED!
    withdraw_warning = ""
    withdraw_verified = True
    if str(mode).upper() == "LIVE":
        withdraw_verified = False
        creds = decrypt_account_credentials_internal(account_id)
        if creds:
            sapi_offset = _TIME_OFFSET_MS.get(LIVE_FAPI_BASE, 0)
            qs = _sign_query({}, creds["api_secret"], time_offset_ms=sapi_offset)
            ok_r, rdata = _http_request(
                f"{LIVE_SAPI_BASE}/sapi/v1/account/apiRestrictions?{qs}",
                method="GET",
                headers={"X-MBX-APIKEY": creds["api_key"]},
            )
            if (not ok_r) and isinstance(rdata, dict) and rdata.get("code") == -1021:
                t_ok, t_data = _http_request(f"{LIVE_SAPI_BASE}/api/v3/time", method="GET", timeout=5)
                if t_ok and isinstance(t_data, dict) and t_data.get("serverTime"):
                    sapi_offset = int(t_data["serverTime"]) - int(time.time() * 1000)
                    qs = _sign_query({}, creds["api_secret"], time_offset_ms=sapi_offset)
                    ok_r, rdata = _http_request(
                        f"{LIVE_SAPI_BASE}/sapi/v1/account/apiRestrictions?{qs}",
                        method="GET",
                        headers={"X-MBX-APIKEY": creds["api_key"]},
                    )
            if ok_r and isinstance(rdata, dict):
                withdraw_verified = True
                if rdata.get("enableWithdrawals"):
                    withdraw_warning = "🚨 CẢNH BÁO BẢO MẬT: API Key này đang BẬT quyền RÚT TIỀN (Enable Withdrawals)! Hãy vào Binance tắt ngay lập tức!"

    warn_suffix = ""
    if withdraw_warning:
        warn_suffix += f" {withdraw_warning}"
    elif str(mode).upper() == "LIVE" and not withdraw_verified:
        warn_suffix += " ⚠️ Chưa tự động đọc được trạng thái SAPI apiRestrictions — hãy tự kiểm tra chắc chắn đã TẮT Enable Withdrawals trên binance.com."
    if hedge_mode_warning:
        warn_suffix += f" {hedge_mode_warning}"
    if not warn_suffix:
        warn_suffix = " Quyền an toàn (không rút tiền) & One-Way Mode ✓"

    return {
        "ok": True,
        "environment": env_label,
        "can_trade": snap["can_trade"],
        "usdt_wallet_balance": usdt_wallet,
        "usdt_available_balance": usdt_avail,
        "open_exchange_positions": open_pos,
        "withdraw_warning": withdraw_warning,
        "hedge_mode_warning": hedge_mode_warning,
        "message": (
            f"Kết nối {env_label} thành công! Số dư ví Futures: ${usdt_wallet:,.2f} USDT (Khả dụng: ${usdt_avail:,.2f} USDT)."
            + warn_suffix
        ),
    }


# ---------------------------------------------------------------------------
# 2. Order Execution Primitives (Isolated + Server-Side STOP_MARKET)
# ---------------------------------------------------------------------------

def _cancel_symbol_orders(account_id: str, mode: str, symbol: str, keep_order_id: str = "") -> float:
    """
    Cancels open classic + Algo conditional orders on `symbol` (except keep_order_id).
    Returns previous active STOP_MARKET price (if any) so callers can roll back on failure!
    """
    sym = symbol.upper()
    prev_stop_price = 0.0

    # 1. Cancel Algo conditional orders (STOP_MARKET / TAKE_PROFIT_MARKET migrated to /fapi/v1/algoOrder)
    if not keep_order_id:
        _signed_fapi(account_id, mode, "DELETE", "/fapi/v1/algoOpenOrders", {"symbol": sym})
        _signed_fapi(account_id, mode, "DELETE", "/fapi/v1/allOpenOrders", {"symbol": sym})
        return prev_stop_price

    # CRITICAL: When keep_order_id == "__CANCEL_ALL_STOPS__" (SL trail / BE replacement),
    # ONLY cancel protective STOP orders on BOTH Algo & classic books so resting TP orders stay alive!
    stops_only = str(keep_order_id) == "__CANCEL_ALL_STOPS__"
    a_ok, a_data = _signed_fapi(account_id, mode, "GET", "/fapi/v1/openAlgoOrders", {"symbol": sym})
    if a_ok:
        a_rows = a_data if isinstance(a_data, list) else (a_data.get("orders", []) if isinstance(a_data, dict) else [])
        for a in a_rows:
            if not isinstance(a, dict):
                continue
            aid_str = str(a.get("algoId") or a.get("orderId") or "")
            a_type = str(a.get("orderType") or a.get("type") or "").upper()
            is_stop = _is_protective_stop_order(a)
            sp = _first_pos_float(a.get("triggerPrice"), a.get("stopPrice"))
            if is_stop and sp > 0 and prev_stop_price <= 0:
                prev_stop_price = sp
            if stops_only and a_type not in ("STOP_MARKET", "STOP", "TRAILING_STOP_MARKET"):
                continue
            if stops_only and not is_stop:
                continue
            if aid_str and aid_str != str(keep_order_id):
                d_ok, d_res = _signed_fapi(account_id, mode, "DELETE", "/fapi/v1/algoOrder", {"symbol": sym, "algoId": aid_str})
                if (not d_ok) and _is_transient_binance_error(d_res):
                    time.sleep(0.3)
                    _signed_fapi(account_id, mode, "DELETE", "/fapi/v1/algoOrder", {"symbol": sym, "algoId": aid_str})

    # 2. Cancel classic open orders (legacy stops / unfilled limits)
    ok, orders = _signed_fapi(account_id, mode, "GET", "/fapi/v1/openOrders", {"symbol": sym})
    if ok and isinstance(orders, list):
        for o in orders:
            if not isinstance(o, dict):
                continue
            oid = str(o.get("orderId", ""))
            otype = str(o.get("type", "")).upper()
            is_stop = _is_protective_stop_order(o)
            sp = _first_pos_float(o.get("stopPrice"))
            if is_stop and sp > 0 and prev_stop_price <= 0:
                prev_stop_price = sp
            if stops_only and otype not in ("STOP_MARKET", "STOP", "TRAILING_STOP_MARKET"):
                continue
            if stops_only and not is_stop:
                continue
            if oid and oid != str(keep_order_id):
                d_ok, d_res = _signed_fapi(account_id, mode, "DELETE", "/fapi/v1/order", {"symbol": sym, "orderId": oid})
                if (not d_ok) and _is_transient_binance_error(d_res):
                    time.sleep(0.3)
                    _signed_fapi(account_id, mode, "DELETE", "/fapi/v1/order", {"symbol": sym, "orderId": oid})
    return prev_stop_price


def _get_exchange_position_amt(account_id: str, mode: str, symbol: str) -> Tuple[bool, float]:
    """Queries live Binance Futures positionAmt for `symbol` (exchange-level idempotency lock!)."""
    sym = symbol.upper()
    ok, data = _signed_fapi(account_id, mode, "GET", "/fapi/v2/positionRisk", {"symbol": sym})
    if not ok or not isinstance(data, list):
        return False, 0.0
    for row in data:
        if str(row.get("symbol", "")).upper() == sym:
            return True, float(row.get("positionAmt") or 0.0)
    return True, 0.0


def _is_transient_binance_error(res: Any) -> bool:
    """True only for retryable network/5xx/rate-limit blips (never retries business/margin rejections)."""
    if not isinstance(res, dict):
        return False
    code = res.get("code")
    if code in (-1, 429, 500, 502, 503, 504, -1001, -1007, -1008):
        return True
    msg = str(res.get("msg") or "").lower()
    return any(tok in msg for tok in ("timed out", "timeout", "temporarily", "service unavailable", "bad gateway", "connection reset"))


def _poll_order_fill(
    account_id: str,
    mode: str,
    symbol: str,
    order_id: str = "",
    client_order_id: str = "",
    attempts: int = 3,
) -> Tuple[bool, Dict[str, Any]]:
    """
    Polls GET /fapi/v1/order when a MARKET order returns status=NEW / executedQty=0
    (Binance async matching congestion) or timed out on POST (recovers via origClientOrderId).
    Prevents BOTH naked positions (untracked fills without SL) AND duplicate retries!
    """
    sym = symbol.upper()
    params: Dict[str, Any] = {"symbol": sym}
    if order_id:
        params["orderId"] = str(order_id)
    elif client_order_id:
        params["origClientOrderId"] = str(client_order_id)
    else:
        return False, {}

    last_res: Dict[str, Any] = {}
    for i in range(max(1, int(attempts))):
        time.sleep(0.35 * (i + 1))
        q_ok, q_res = _signed_fapi(account_id, mode, "GET", "/fapi/v1/order", params)
        if q_ok and isinstance(q_res, dict):
            last_res = q_res
            ex_q = float(q_res.get("executedQty") or 0.0)
            st = str(q_res.get("status") or "").upper()
            if ex_q > 0 and st in ("FILLED", "PARTIALLY_FILLED", "CANCELED", "EXPIRED"):
                return True, q_res
            if st in ("CANCELED", "EXPIRED", "REJECTED"):
                return False, q_res
            if ex_q > 0:
                return True, q_res
    return (float(last_res.get("executedQty") or 0.0) > 0), last_res


def _has_active_stop_order(account_id: str, mode: str, symbol: str) -> Tuple[bool, str]:
    """Checks whether Binance already holds an active protective STOP_MARKET order on `symbol`."""
    sym = symbol.upper()
    a_ok, a_data = _signed_fapi(account_id, mode, "GET", "/fapi/v1/openAlgoOrders", {"symbol": sym})
    if a_ok:
        a_rows = a_data if isinstance(a_data, list) else (a_data.get("orders", []) if isinstance(a_data, dict) else [])
        for a in a_rows:
            if isinstance(a, dict) and _is_protective_stop_order(a):
                return True, str(a.get("algoId") or a.get("orderId") or "")
    o_ok, o_data = _signed_fapi(account_id, mode, "GET", "/fapi/v1/openOrders", {"symbol": sym})
    if o_ok and isinstance(o_data, list):
        for o in o_data:
            if isinstance(o, dict) and _is_protective_stop_order(o):
                return True, str(o.get("orderId") or "")
    return False, ""


def _cancel_non_stop_reduce_only_orders(account_id: str, mode: str, symbol: str) -> int:
    """
    Cancels ONLY non-stop LIMIT / resting TP orders on `symbol` while keeping server STOP_MARKET
    100% alive. Used to resolve Binance -2022 ('ReduceOnly Order is rejected') when an open
    resting TP order locks the position's reduceOnly capacity!
    """
    sym = symbol.upper()
    cancelled = 0
    ok, orders = _signed_fapi(account_id, mode, "GET", "/fapi/v1/openOrders", {"symbol": sym})
    if ok and isinstance(orders, list):
        for o in orders:
            oid = str(o.get("orderId", ""))
            otype = str(o.get("type", "")).upper()
            if otype in ("STOP_MARKET", "STOP", "TRAILING_STOP_MARKET"):
                continue
            if oid:
                d_ok, _ = _signed_fapi(account_id, mode, "DELETE", "/fapi/v1/order", {"symbol": sym, "orderId": oid})
                if d_ok:
                    cancelled += 1
    return cancelled


def _is_reduce_only_rejected(res: Any) -> bool:
    if not isinstance(res, dict):
        return False
    if res.get("code") == -2022:
        return True
    return "reduceonly" in str(res.get("msg") or "").lower()


def _place_server_stop_loss(
    account_id: str,
    mode: str,
    symbol: str,
    position_side: str,
    stop_price: float,
) -> Tuple[bool, Any]:
    """
    Places a server-side STOP_MARKET (closePosition=true) using Binance's mandatory
    Algo Order API (/fapi/v1/algoOrder, avoiding -4120). Retries up to 2x on transient
    network/429/5xx errors, and treats -4130 safely if an active stop is verified on exchange.
    Uses workingType=MARK_PRICE (blocks single-exchange Last-Price scam wicks) WITHOUT
    priceProtect=true (which could silently refuse to trigger STOP_MARKET during real flash crashes!).
    """
    if stop_price <= 0:
        return False, {"msg": "Invalid stop price"}
    sym = symbol.upper()
    flt = _get_symbol_filters(mode, sym, account_id=account_id)
    sl_str = round_to_step(stop_price, flt["tickSize"])
    close_side = "SELL" if position_side.upper() == "LONG" else "BUY"
    payload = {
        "algoType": "CONDITIONAL",
        "symbol": sym,
        "side": close_side,
        "type": "STOP_MARKET",
        "triggerPrice": sl_str,
        "closePosition": "true",
        "workingType": "MARK_PRICE",
    }

    ok, res = False, {}
    for attempt in range(3):
        ok, res = _signed_fapi(account_id, mode, "POST", "/fapi/v1/algoOrder", payload)
        if ok:
            if isinstance(res, dict) and "algoId" in res and "orderId" not in res:
                res = {**res, "orderId": str(res["algoId"])}
            return True, res
        err_code = res.get("code") if isinstance(res, dict) else None
        if err_code == -4130:
            # Duplicate closePosition stop order: ONLY treat as success if existing stop price MATCHES our target (<=0.2%)!
            # Otherwise the old loose SL survived a failed DELETE — MUST return False so caller never believes SL was tightened!
            cur_sl_px = _get_active_stop_price(account_id, mode, sym)
            tgt_sl_px = float(Decimal(sl_str))
            if cur_sl_px > 0 and tgt_sl_px > 0 and abs(cur_sl_px - tgt_sl_px) / cur_sl_px <= 0.002:
                _, ex_oid = _has_active_stop_order(account_id, mode, sym)
                return True, {"orderId": ex_oid, "verified_existing_sl": True, "triggerPrice": cur_sl_px}
            return False, res
        if attempt < 2 and _is_transient_binance_error(res):
            time.sleep(0.4 * (attempt + 1))
            continue
        break

    # Fallback to legacy /fapi/v1/order ONLY if /fapi/v1/algoOrder is unsupported (404 / unknown endpoint)
    err_code = res.get("code") if isinstance(res, dict) else None
    err_msg = str(res.get("msg") if isinstance(res, dict) else res).lower()
    if err_code == 404 or "unknown" in err_msg or "not found" in err_msg:
        legacy_payload = {
            "symbol": sym,
            "side": close_side,
            "type": "STOP_MARKET",
            "stopPrice": sl_str,
            "closePosition": "true",
            "workingType": "MARK_PRICE",
        }
        for attempt in range(3):
            ok_l, res_l = _signed_fapi(account_id, mode, "POST", "/fapi/v1/order", legacy_payload)
            if ok_l:
                return True, res_l
            if attempt < 2 and _is_transient_binance_error(res_l):
                time.sleep(0.4 * (attempt + 1))
                continue
            return False, res_l
    return False, res


def place_reduce_only_limit_tp(
    account_id: str,
    mode: str,
    symbol: str,
    position_side: str,
    tp_qty: float,
    tp_price: float,
) -> Tuple[bool, str, float, float]:
    """
    Places a resting GTC LIMIT reduceOnly TP1 order directly on Binance USD-M Futures:
    - Captures exact intra-bar spikes between 5-min Cron scans
    - Pays Maker fee (0.02%) instead of Taker (0.06%) with ZERO slippage!
    - Coexists cleanly alongside Algo STOP_MARKET (closePosition=true) without -4130!
    Returns (ok, order_id, rounded_tp_price, rounded_tp_qty).
    """
    sym = symbol.upper()
    if not is_binance_futures_symbol(sym) or tp_qty <= 0 or tp_price <= 0:
        return False, "", 0.0, 0.0
    flt = _get_symbol_filters(mode, sym, account_id=account_id)
    qty_str = round_to_step(tp_qty, flt["stepSize"])
    px_str = round_to_step(tp_price, flt["tickSize"])
    try:
        q_val = float(Decimal(qty_str))
        p_val = float(Decimal(px_str))
    except Exception:
        return False, "", 0.0, 0.0
    min_qty = float(flt.get("minQty") or 0.001)
    min_notional = float(flt.get("minNotional") or 5.0)
    if q_val < min_qty or (q_val * p_val) < (min_notional * 1.02):
        return False, "", 0.0, 0.0
    close_side = "SELL" if position_side.upper() == "LONG" else "BUY"
    ok, res = _signed_fapi(
        account_id,
        mode,
        "POST",
        "/fapi/v1/order",
        {
            "symbol": sym,
            "side": close_side,
            "type": "LIMIT",
            "timeInForce": "GTC",
            "quantity": qty_str,
            "price": px_str,
            "reduceOnly": "true",
        },
    )
    if ok and isinstance(res, dict):
        return True, str(res.get("orderId", "")), p_val, q_val
    return False, "", 0.0, 0.0


def open_futures_position(
    account_id: str,
    mode: str,
    symbol: str,
    side: str,
    qty: float,
    leverage: float,
    entry_style: str = "LIMIT_RETEST_CLOSE",
    limit_price: float = 0.0,
    stop_loss_price: float = 0.0,
    current_price: float = 0.0,
    sl_distance: float = 0.0,
    tp1_r: float = 0.0,
    tp1_frac: float = 0.0,
    hard_tp_r: float = 0.0,
) -> Dict[str, Any]:
    sym = symbol.upper()
    if not is_binance_futures_symbol(sym):
        return {"ok": False, "error": f"Mã {sym} không phải hợp đồng USD-M Futures trên Binance."}

    # GUARD #1 — Exchange-Level Double-Order Lock (prevents duplicate orders across concurrent serverless runs!)
    pos_ok, existing_amt = _get_exchange_position_amt(account_id, mode, sym)
    if not pos_ok:
        return {"ok": False, "error": f"Không đọc được trạng thái vị thế hiện tại của {sym} trên Binance — hủy vào lệnh an toàn."}
    if abs(existing_amt) > 0:
        return {"ok": False, "error": f"Đã có vị thế mở sẵn ({existing_amt}) trên sàn Binance cho {sym} — chặn mở trùng lệnh!"}

    flt = _get_symbol_filters(mode, sym, account_id=account_id)
    if flt.get("_fallback"):
        return {"ok": False, "error": f"Không tải được exchangeInfo (stepSize/tickSize) cho {sym} — tạm dừng mở lệnh an toàn!"}
    mkt_max_q = float(flt.get("marketMaxQty") or flt.get("maxQty") or 1e12)
    eff_qty_in = min(float(qty), mkt_max_q) if mkt_max_q > 0 else float(qty)
    qty_str = round_to_step(eff_qty_in, flt["stepSize"])
    if Decimal(qty_str) < Decimal(flt["minQty"]):
        return {"ok": False, "error": f"Khối lượng {qty_str} nhỏ hơn minQty {flt['minQty']} của {sym}."}

    # GUARD #1b — Enforce Binance MIN_NOTIONAL filter (avoids -4164 rejections on small accounts!)
    ref_px = float(current_price or limit_price or 0.0)
    min_notional = float(flt.get("minNotional") or 5.0)
    if ref_px > 0 and (float(Decimal(qty_str)) * ref_px) < (min_notional * 1.02):
        return {
            "ok": False,
            "error": f"Giá trị lệnh ${float(Decimal(qty_str)) * ref_px:,.2f} nhỏ hơn mức tối thiểu ${min_notional:,.2f} USDT của sàn Binance cho {sym}.",
        }

    # GUARD #2 — Strictly enforce ISOLATED margin & Leverage BEFORE opening (NEVER proceed on Cross / wrong leverage!)
    m_ok, m_res = _signed_fapi(account_id, mode, "POST", "/fapi/v1/marginType", {"symbol": sym, "marginType": "ISOLATED"})
    m_code = m_res.get("code") if isinstance(m_res, dict) else None
    if not m_ok and m_code != -4046:  # -4046 = No need to change margin type (already ISOLATED)
        msg = m_res.get("msg") if isinstance(m_res, dict) else str(m_res)
        if m_code == -4168:
            msg = "Tài khoản Binance Futures đang bật Multi-Assets Mode — hãy chuyển về Single-Asset Mode để dùng ISOLATED!"
        return {"ok": False, "error": f"Không khóa được chế độ ISOLATED cho {sym} ({msg}) — hủy vào lệnh để tránh Cross Margin!"}

    lev_int = max(1, min(int(round(leverage)), 10))
    l_ok, l_res = _signed_fapi(account_id, mode, "POST", "/fapi/v1/leverage", {"symbol": sym, "leverage": lev_int})
    if not l_ok:
        msg = l_res.get("msg") if isinstance(l_res, dict) else str(l_res)
        return {"ok": False, "error": f"Không thiết lập được đòn bẩy x{lev_int} cho {sym} ({msg}) — hủy vào lệnh!"}

    # GUARD #3 — Verified-Fill Entry (NEVER record an unfilled LIMIT GTX order or attach naked STOP_MARKET!)
    order_side = "BUY" if side.upper() == "LONG" else "SELL"
    ok, res = False, {}
    used_type = "MARKET"
    skip_market_topup = False
    if str(entry_style).upper() == "LIMIT_RETEST_CLOSE" and limit_price > 0:
        # Smart Maker Chasing: peg Post-Only GTX at live bestBid (LONG) / bestAsk (SHORT) up to 2 attempts
        # to earn Maker fee (0.02% vs 0.06%) & save spread without missing valid signals!
        base_url = _base_url_for_mode(mode, account_id)
        for _attempt in range(2):
            maker_px = limit_price
            bt_ok, bt_data = _http_request(f"{base_url}/fapi/v1/ticker/bookTicker?symbol={sym}", method="GET", timeout=4)
            if bt_ok and isinstance(bt_data, dict):
                live_b = float(bt_data.get("bidPrice") or 0.0)
                live_a = float(bt_data.get("askPrice") or 0.0)
                if order_side == "BUY" and live_b > 0:
                    maker_px = live_b
                elif order_side == "SELL" and live_a > 0:
                    maker_px = live_a
            px_str = round_to_step(maker_px, flt["tickSize"])
            gtx_cid = f"vnsg_{sym[:7]}_{int(time.time() * 1000)}_{secrets.token_hex(2)}"[:32]
            l_ord_ok, l_ord_res = _signed_fapi(
                account_id,
                mode,
                "POST",
                "/fapi/v1/order",
                {
                    "symbol": sym,
                    "side": order_side,
                    "type": "LIMIT",
                    "timeInForce": "GTX",
                    "quantity": qty_str,
                    "price": px_str,
                    "newClientOrderId": gtx_cid,
                    "newOrderRespType": "RESULT",
                },
            )
            if not (l_ord_ok and isinstance(l_ord_res, dict)):
                if _is_transient_binance_error(l_ord_res):
                    p_g_ok, p_g_res = _poll_order_fill(account_id, mode, sym, client_order_id=gtx_cid, attempts=2)
                    if p_g_res and isinstance(p_g_res, dict) and (p_g_res.get("orderId") or p_g_res.get("status")):
                        l_ord_ok, l_ord_res = True, p_g_res
                    elif p_g_ok:
                        l_ord_ok, l_ord_res = True, p_g_res
                    else:
                        return {
                            "ok": False,
                            "error": f"Lệnh GTX {gtx_cid} ({sym}) bị timeout và chưa xác minh được trên Binance — dừng an toàn chống mở trùng 2×!",
                        }
                else:
                    continue
            oid = str(l_ord_res.get("orderId", ""))
            status = str(l_ord_res.get("status", "")).upper()
            if status != "FILLED" and oid:
                time.sleep(1.5)
                q_ok, q_res = _signed_fapi(account_id, mode, "GET", "/fapi/v1/order", {"symbol": sym, "orderId": oid})
                if q_ok and isinstance(q_res, dict):
                    l_ord_res = q_res
                    status = str(q_res.get("status", "")).upper()
            if status == "FILLED":
                ok, res, used_type = True, l_ord_res, "LIMIT_POST_ONLY"
                break
            if oid:
                # Cancel unfilled GTX order cleanly & strictly verify terminal status before retrying/MARKET fallback!
                _signed_fapi(account_id, mode, "DELETE", "/fapi/v1/order", {"symbol": sym, "orderId": oid})
                fq_ok, fq_res = _signed_fapi(account_id, mode, "GET", "/fapi/v1/order", {"symbol": sym, "orderId": oid})
                if fq_ok and isinstance(fq_res, dict):
                    l_ord_res = fq_res
                    f_status = str(l_ord_res.get("status") or "").upper()
                    exec_partial = float(l_ord_res.get("executedQty") or 0.0)
                    if exec_partial > 0 or f_status == "FILLED":
                        if f_status not in ("FILLED", "CANCELED", "EXPIRED", "REJECTED"):
                            # Partial remainder is STILL live on book — retry DELETE once and disable MARKET top-up if still live!
                            _signed_fapi(account_id, mode, "DELETE", "/fapi/v1/order", {"symbol": sym, "orderId": oid})
                            fq2_ok, fq2_res = _signed_fapi(account_id, mode, "GET", "/fapi/v1/order", {"symbol": sym, "orderId": oid})
                            if fq2_ok and isinstance(fq2_res, dict):
                                l_ord_res = fq2_res
                                f_status = str(fq2_res.get("status") or "").upper()
                            if f_status not in ("FILLED", "CANCELED", "EXPIRED", "REJECTED"):
                                skip_market_topup = True
                        ok, res, used_type = True, l_ord_res, "LIMIT_PARTIAL_FILLED" if f_status != "FILLED" else "LIMIT_POST_ONLY"
                        break
                    if f_status not in ("CANCELED", "EXPIRED", "REJECTED"):
                        # DELETE transiently failed & order is still live on book -> retry DELETE once and re-verify!
                        _signed_fapi(account_id, mode, "DELETE", "/fapi/v1/order", {"symbol": sym, "orderId": oid})
                        fq2_ok, fq2_res = _signed_fapi(account_id, mode, "GET", "/fapi/v1/order", {"symbol": sym, "orderId": oid})
                        f2_status = str(fq2_res.get("status") or "").upper() if (fq2_ok and isinstance(fq2_res, dict)) else ""
                        f2_exec = float(fq2_res.get("executedQty") or 0.0) if (fq2_ok and isinstance(fq2_res, dict)) else 0.0
                        if f2_exec > 0 or f2_status == "FILLED":
                            if f2_status not in ("FILLED", "CANCELED", "EXPIRED", "REJECTED"):
                                skip_market_topup = True
                            ok, res, used_type = True, fq2_res, "LIMIT_PARTIAL_FILLED" if f2_status != "FILLED" else "LIMIT_POST_ONLY"
                            break
                        if f2_status not in ("CANCELED", "EXPIRED", "REJECTED"):
                            return {
                                "ok": False,
                                "error": f"Lệnh GTX {oid} ({sym}) vẫn ở trạng thái {f2_status or f_status} sau 2 lần hủy — dừng an toàn để chống mở đúp 2×!",
                            }
                else:
                    # Cancel/final-query uncertain: NEVER fire a 2nd GTX or MARKET order blindly (prevents 2x double-entry!)
                    pr_ok, pr_data = _signed_fapi(account_id, mode, "GET", "/fapi/v2/positionRisk", {"symbol": sym})
                    if not pr_ok or not isinstance(pr_data, list):
                        return {
                            "ok": False,
                            "error": f"Không xác minh được trạng thái hủy lệnh GTX {oid} của {sym} — tạm dừng để tránh mở trùng lệnh 2×!",
                        }
                    amt_now = 0.0
                    pos_entry_px = 0.0
                    for row in pr_data:
                        if str(row.get("symbol", "")).upper() == sym:
                            amt_now = float(row.get("positionAmt") or 0.0)
                            pos_entry_px = _first_pos_float(row.get("entryPrice"))
                            break
                    if abs(amt_now) > 0:
                        skip_market_topup = True
                        patched_res = {**l_ord_res, "executedQty": str(abs(amt_now))}
                        if pos_entry_px > 0 and _first_pos_float(patched_res.get("avgPrice")) <= 0:
                            patched_res["avgPrice"] = str(pos_entry_px)
                        ok, res, used_type = True, patched_res, "LIMIT_PARTIAL_FILLED"
                        break
                    return {
                        "ok": False,
                        "error": f"Không xác nhận được lệnh GTX {oid} ({sym}) đã hủy trên sổ lệnh — tạm dừng an toàn chống mở trùng 2×!",
                    }

    if not ok:
        mkt_step_open = str(flt.get("marketStepSize") or flt["stepSize"])
        mkt_min_open = float(flt.get("marketMinQty") or flt["minQty"])
        mkt_qty_str = round_to_step(float(Decimal(qty_str)), mkt_step_open)
        if Decimal(mkt_qty_str) < Decimal(str(mkt_min_open)):
            return {"ok": False, "error": f"Khối lượng MARKET {mkt_qty_str} nhỏ hơn marketMinQty ({mkt_min_open}) của {sym}."}
        client_oid = f"vns_{sym[:8]}_{int(time.time() * 1000)}_{secrets.token_hex(2)}"[:32]
        ok, res = _signed_fapi(
            account_id,
            mode,
            "POST",
            "/fapi/v1/order",
            {
                "symbol": sym,
                "side": order_side,
                "type": "MARKET",
                "quantity": mkt_qty_str,
                "newClientOrderId": client_oid,
                "newOrderRespType": "RESULT",
            },
        )
        # Package C mini: if MARKET POST timed out, poll by origClientOrderId so filled orders are never lost!
        if (not ok) and _is_transient_binance_error(res):
            p_ok, p_res = _poll_order_fill(account_id, mode, sym, client_order_id=client_oid, attempts=3)
            if p_ok:
                ok, res = True, p_res
        used_type = "MARKET"

    if not ok:
        msg = res.get("msg") if isinstance(res, dict) else str(res)
        return {"ok": False, "error": f"Binance từ chối mở lệnh {sym}: {msg}"}

    # Handle Binance USD-M async matching response (HTTP 200 status=NEW, executedQty=0 before settling ~50ms later!)
    exec_qty = float(res.get("executedQty") or 0.0)
    if exec_qty <= 0 and isinstance(res, dict) and (res.get("orderId") or res.get("clientOrderId")):
        p_ok, p_res = _poll_order_fill(
            account_id,
            mode,
            sym,
            order_id=str(res.get("orderId") or ""),
            client_order_id=str(res.get("clientOrderId") or ""),
            attempts=3,
        )
        if p_ok and p_res:
            res = p_res
            exec_qty = float(res.get("executedQty") or 0.0)

    fill_price = _extract_fill_price(res, current_price, limit_price)
    if exec_qty <= 0:
        return {"ok": False, "error": f"Lệnh {sym} không khớp được khối lượng thực tế (executedQty=0)."}

    # If LIMIT GTX got a tiny stub partial fill (<50% of intended size), top up remainder via MARKET
    # so a 2% dust fill never under-sizes a valid 1D breakout trade!
    target_q_val = float(Decimal(qty_str))
    if (not skip_market_topup) and used_type == "LIMIT_PARTIAL_FILLED" and target_q_val > 0 and exec_qty < target_q_val * 0.50:
        rem_q = target_q_val - exec_qty
        rem_step = str(flt.get("marketStepSize") or flt["stepSize"])
        rem_str = round_to_step(rem_q, rem_step)
        rem_val = float(Decimal(rem_str))
        rem_ref_px = fill_price if fill_price > 0 else ref_px
        if (
            rem_val >= float(flt.get("marketMinQty") or flt["minQty"])
            and (rem_ref_px <= 0 or (rem_val * rem_ref_px) >= (min_notional * 1.02))
        ):
            top_cid = f"vnst_{sym[:7]}_{int(time.time() * 1000)}_{secrets.token_hex(2)}"[:32]
            t_ok, t_res = _signed_fapi(
                account_id,
                mode,
                "POST",
                "/fapi/v1/order",
                {
                    "symbol": sym,
                    "side": order_side,
                    "type": "MARKET",
                    "quantity": rem_str,
                    "newClientOrderId": top_cid,
                    "newOrderRespType": "RESULT",
                },
            )
            if (not t_ok) and _is_transient_binance_error(t_res):
                tp_ok, tp_res = _poll_order_fill(account_id, mode, sym, client_order_id=top_cid, attempts=3)
                if tp_ok:
                    t_ok, t_res = True, tp_res
            if t_ok and isinstance(t_res, dict):
                top_q = float(t_res.get("executedQty") or 0.0)
                if top_q <= 0 and (t_res.get("orderId") or top_cid):
                    tp_ok, tp_res = _poll_order_fill(
                        account_id, mode, sym, order_id=str(t_res.get("orderId") or ""), client_order_id=top_cid, attempts=2
                    )
                    if tp_ok and tp_res:
                        t_res = tp_res
                        top_q = float(t_res.get("executedQty") or 0.0)
                top_px = _extract_fill_price(t_res, fill_price, current_price)
                if top_q > 0:
                    comb_q = exec_qty + top_q
                    if fill_price > 0 and top_px > 0:
                        fill_price = (exec_qty * fill_price + top_q * top_px) / comb_q
                    elif top_px > 0:
                        fill_price = top_px
                    exec_qty = comb_q
                    used_type = "LIMIT_PARTIAL_TOPUP_MARKET"

    # GUARD #4 — Mandatory Server-Side Hard STOP_MARKET Protection (Emergency auto-close if SL cannot be attached!)
    # Re-anchor SL to actual Futures fill_price +/- sl_distance so 1R dollar risk is conserved after slippage!
    effective_sl = float(stop_loss_price or 0.0)
    if sl_distance > 0 and fill_price > 0:
        is_long = side.upper() == "LONG"
        effective_sl = (fill_price - sl_distance) if is_long else (fill_price + sl_distance)
        if effective_sl <= 0:
            effective_sl = float(stop_loss_price or 0.0)

    # Sanity-clamp against Binance Mark Price to avoid instant -2021 trigger when last fill spikes
    if effective_sl > 0:
        mk_ok, mk_data = _http_request(
            f"{_base_url_for_mode(mode, account_id)}/fapi/v1/premiumIndex?symbol={sym}",
            method="GET",
            timeout=5,
        )
        if mk_ok and isinstance(mk_data, dict):
            mk_px = float(mk_data.get("markPrice") or 0.0)
            if mk_px > 0:
                if side.upper() == "LONG" and effective_sl >= mk_px * 0.998:
                    effective_sl = mk_px * 0.998
                elif side.upper() == "SHORT" and effective_sl <= mk_px * 1.002:
                    effective_sl = mk_px * 1.002

    sl_ok, sl_res = False, {}
    if effective_sl > 0:
        sl_ok, sl_res = _place_server_stop_loss(account_id, mode, sym, side, effective_sl)
        if not sl_ok:
            # Retry once with 0.25% extra cushion in case price moved near stopPrice
            effective_sl = effective_sl * (0.9975 if side.upper() == "LONG" else 1.0025)
            sl_ok, sl_res = _place_server_stop_loss(account_id, mode, sym, side, effective_sl)
        if not sl_ok:
            # ZERO UNPROTECTED POSITIONS: immediately emergency-close the filled position (retry once)!
            em_res = close_futures_position(account_id, mode, sym, side, exec_qty)
            if not em_res.get("ok"):
                time.sleep(0.4)
                em_res = close_futures_position(account_id, mode, sym, side, exec_qty)
            sl_msg = sl_res.get("msg") if isinstance(sl_res, dict) else str(sl_res)
            if not em_res.get("ok"):
                em_err = em_res.get("error") if isinstance(em_res, dict) else str(em_res)
                return {
                    "ok": False,
                    "emergency_close_failed": True,
                    "qty": exec_qty,
                    "fill_price": fill_price,
                    "server_sl_price": round(effective_sl, 6),
                    "error": (
                        f"KHẨN CẤP: Không gắn được STOP_MARKET ({sl_msg}) VÀ đóng khẩn cấp THẤT BẠI ({em_err}) "
                        f"cho vị thế {side} {sym} (SL dự kiến {effective_sl:,.4f}, KL {exec_qty})!"
                    ),
                }
            return {
                "ok": False,
                "error": f"Không gắn được lệnh STOP_MARKET bảo vệ cho {sym} ({sl_msg}) — ĐÃ TỰ ĐỘNG ĐÓNG KHẨN CẤP để bảo vệ vốn!",
            }

    # Optional Profit Enhancement: place resting LIMIT reduceOnly TP1 (partial) OR full Hard TP directly on Binance
    # (Maker 0.02%, catches intra-bar panic/climax wicks!). NEVER emergency-close if optional resting TP fails.
    tp1_order_id = ""
    tp1_placed_price = 0.0
    hard_tp_order_id = ""
    hard_tp_placed_price = 0.0
    if tp1_r > 0 and tp1_frac > 0 and effective_sl > 0 and fill_price > 0:
        actual_sl_dist = abs(fill_price - effective_sl)
        if actual_sl_dist > 0:
            raw_tp1_p = (fill_price + tp1_r * actual_sl_dist) if side.upper() == "LONG" else (fill_price - tp1_r * actual_sl_dist)
            raw_tp1_q = exec_qty * min(0.9, max(0.1, tp1_frac))
            tp1_q_rounded = float(Decimal(round_to_step(raw_tp1_q, str(flt.get("stepSize") or "0.001"))))
            rem_after_tp1 = exec_qty - tp1_q_rounded
            min_not_tp1 = float(flt.get("minNotional") or 5.0)
            # Leave non-dust remainder >= minQty and >= minNotional for the Chandelier Runner
            if (
                raw_tp1_p > 0
                and tp1_q_rounded >= float(flt.get("minQty") or 0.001)
                and rem_after_tp1 >= float(flt.get("minQty") or 0.001)
                and (rem_after_tp1 * fill_price) >= (min_not_tp1 * 1.02)
            ):
                tp1_ok, tp1_oid, tp1_rp, _ = place_reduce_only_limit_tp(
                    account_id, mode, sym, side, tp1_q_rounded, raw_tp1_p
                )
                if tp1_ok:
                    tp1_order_id = tp1_oid
                    tp1_placed_price = tp1_rp
    elif hard_tp_r > 0 and effective_sl > 0 and fill_price > 0:
        actual_sl_dist = abs(fill_price - effective_sl)
        if actual_sl_dist > 0:
            raw_htp_p = (fill_price + hard_tp_r * actual_sl_dist) if side.upper() == "LONG" else (fill_price - hard_tp_r * actual_sl_dist)
            if raw_htp_p > 0:
                htp_ok, htp_oid, htp_rp, _ = place_reduce_only_limit_tp(
                    account_id, mode, sym, side, exec_qty, raw_htp_p
                )
                if htp_ok:
                    hard_tp_order_id = htp_oid
                    hard_tp_placed_price = htp_rp

    return {
        "ok": True,
        "order_id": str(res.get("orderId", "")),
        "order_type": used_type,
        "fill_price": fill_price,
        "qty": exec_qty,
        "server_sl_attached": sl_ok,
        "server_sl_price": round(effective_sl, 6) if sl_ok and effective_sl > 0 else 0.0,
        "server_sl_order_id": str(sl_res.get("orderId", "")) if sl_ok and isinstance(sl_res, dict) else "",
        "tp1_order_id": tp1_order_id,
        "tp1_price": tp1_placed_price,
        "hard_tp_order_id": hard_tp_order_id,
        "hard_tp_price": hard_tp_placed_price,
    }


def add_to_futures_position(
    account_id: str,
    mode: str,
    symbol: str,
    position_side: str,
    add_qty: float,
    new_sl_price: float,
    current_price: float = 0.0,
    full_tp_price: float = 0.0,
) -> Dict[str, Any]:
    """
    Risk-Free Pyramid Add-On (One-Way Mode merges automatically into existing Binance position):
    1. Confirms live position exists on the exact same side (never opens a fresh unguarded leg!)
    2. Checks stepSize / minQty / minNotional
    3. Fires MARKET add-on, then immediately updates protective STOP_MARKET to `new_sl_price`
       (Cancel-Old-Before-New + MarkPrice clamp + rollback!).
    """
    sym = symbol.upper()
    side_u = position_side.upper()
    if not is_binance_futures_symbol(sym) or add_qty <= 0:
        return {"ok": False, "error": "Invalid symbol or add_qty"}

    pos_ok, live_amt = _get_exchange_position_amt(account_id, mode, sym)
    if not pos_ok or abs(live_amt) <= 0:
        return {"ok": False, "error": f"Không tìm thấy vị thế {sym} đang mở trên Binance để nhồi lệnh."}
    if (side_u == "LONG" and live_amt < 0) or (side_u == "SHORT" and live_amt > 0):
        return {"ok": False, "error": f"Chiều vị thế {sym} trên sàn lệch DB — hủy nhồi lệnh an toàn!"}

    flt = _get_symbol_filters(mode, sym, account_id=account_id)
    if flt.get("_fallback"):
        return {"ok": False, "error": f"Không tải được exchangeInfo (stepSize/tickSize) cho {sym} — tạm dừng nhồi lệnh an toàn!"}
    mkt_max_q = float(flt.get("marketMaxQty") or flt.get("maxQty") or 1e12)
    eff_add = min(float(add_qty), mkt_max_q) if mkt_max_q > 0 else float(add_qty)
    qty_str = round_to_step(eff_add, str(flt.get("marketStepSize") or flt["stepSize"]))
    q_val = float(Decimal(qty_str))
    if q_val < float(flt.get("marketMinQty") or flt["minQty"]):
        return {"ok": False, "error": f"Khối lượng nhồi {qty_str} < minQty {flt['minQty']}"}
    min_not = float(flt.get("minNotional") or 5.0)
    if current_price > 0 and (q_val * current_price) < (min_not * 1.02):
        return {"ok": False, "error": f"Giá trị nhồi ${q_val * current_price:,.2f} < minNotional ${min_not:,.2f}"}

    order_side = "BUY" if side_u == "LONG" else "SELL"
    pyr_cid = f"vnsp_{sym[:7]}_{int(time.time() * 1000)}_{secrets.token_hex(2)}"[:32]
    ok, res = _signed_fapi(
        account_id,
        mode,
        "POST",
        "/fapi/v1/order",
        {
            "symbol": sym,
            "side": order_side,
            "type": "MARKET",
            "quantity": qty_str,
            "newClientOrderId": pyr_cid,
            "newOrderRespType": "RESULT",
        },
    )
    if (not ok) and _is_transient_binance_error(res):
        p_ok, p_res = _poll_order_fill(account_id, mode, sym, client_order_id=pyr_cid, attempts=3)
        if p_ok:
            ok, res = True, p_res
    if not ok:
        msg = res.get("msg") if isinstance(res, dict) else str(res)
        return {"ok": False, "error": f"Binance từ chối nhồi lệnh {sym}: {msg}"}

    exec_qty = float(res.get("executedQty") or 0.0)
    if exec_qty <= 0 and isinstance(res, dict) and (res.get("orderId") or pyr_cid):
        p_ok, p_res = _poll_order_fill(
            account_id, mode, sym, order_id=str(res.get("orderId") or ""), client_order_id=pyr_cid, attempts=3
        )
        if p_ok and p_res:
            res = p_res
            exec_qty = float(res.get("executedQty") or 0.0)
    fill_px = _extract_fill_price(res, current_price)
    if exec_qty <= 0:
        return {"ok": False, "error": f"Lệnh nhồi {sym} không khớp được khối lượng thực tế (executedQty=0)."}
    sl_ok = update_server_stop_loss(account_id, mode, sym, side_u, new_sl_price) if new_sl_price > 0 else True
    if not sl_ok and new_sl_price > 0:
        time.sleep(0.3)
        sl_ok = update_server_stop_loss(account_id, mode, sym, side_u, new_sl_price)
    tp_updated = True
    if full_tp_price > 0:
        # Refresh resting LIMIT reduceOnly full-position TP to cover the expanded pyramided size (keeps STOP_MARKET alive!)
        _cancel_non_stop_reduce_only_orders(account_id, mode, sym)
        p_after_ok, amt_after = _get_exchange_position_amt(account_id, mode, sym)
        tot_tp_qty = abs(amt_after) if (p_after_ok and abs(amt_after) > 0) else (abs(live_amt) + exec_qty)
        tp_updated = False
        if tot_tp_qty > 0:
            tp_ok, _, _, _ = place_reduce_only_limit_tp(account_id, mode, sym, side_u, tot_tp_qty, full_tp_price)
            tp_updated = bool(tp_ok)
    out_pyr: Dict[str, Any] = {
        "ok": True,
        "order_id": str(res.get("orderId", "")),
        "fill_price": fill_px,
        "added_qty": exec_qty,
        "server_sl_updated": sl_ok,
        "tp_updated": tp_updated,
    }
    if not sl_ok:
        out_pyr["sl_warning"] = f"Đã nhồi {sym} nhưng CHƯA cập nhật được STOP_MARKET mới ({new_sl_price})!"
    return out_pyr


def execute_partial_tp_and_breakeven(
    account_id: str,
    mode: str,
    symbol: str,
    position_side: str,
    close_qty: float,
    new_be_sl_price: float,
) -> Dict[str, Any]:
    sym = symbol.upper()
    if not is_binance_futures_symbol(sym):
        return {"ok": False, "error": "Not Binance symbol"}

    # Check live position first so we don't try to partial-close an already closed position
    pos_ok, live_amt = _get_exchange_position_amt(account_id, mode, sym)
    if pos_ok and abs(live_amt) <= 0:
        return {"ok": False, "error": f"Vị thế {sym} đã đóng sẵn trên sàn Binance."}

    flt = _get_symbol_filters(mode, sym, account_id=account_id)
    mkt_step = str(flt.get("marketStepSize") or flt["stepSize"])
    mkt_min = float(flt.get("marketMinQty") or flt["minQty"])
    mkt_max = float(flt.get("marketMaxQty") or flt.get("maxQty") or 1e12)
    target_qty = min(close_qty, abs(live_amt)) if (pos_ok and abs(live_amt) > 0) else close_qty
    if mkt_max > 0:
        target_qty = min(target_qty, mkt_max)
    qty_str = round_to_step(target_qty, mkt_step)
    if Decimal(qty_str) < Decimal(str(mkt_min)):
        return {"ok": False, "error": "Partial qty below minQty"}

    close_side = "SELL" if position_side.upper() == "LONG" else "BUY"
    pt_cid = f"vnspt_{sym[:6]}_{int(time.time() * 1000)}_{secrets.token_hex(2)}"[:32]
    ok, res = _signed_fapi(
        account_id,
        mode,
        "POST",
        "/fapi/v1/order",
        {
            "symbol": sym,
            "side": close_side,
            "type": "MARKET",
            "quantity": qty_str,
            "reduceOnly": "true",
            "newClientOrderId": pt_cid,
            "newOrderRespType": "RESULT",
        },
    )
    if (not ok) and _is_transient_binance_error(res):
        p_ok, p_res = _poll_order_fill(account_id, mode, sym, client_order_id=pt_cid, attempts=3)
        if p_ok:
            ok, res = True, p_res
    # Recover cleanly from Binance -2022 ('ReduceOnly Order is rejected' caused by resting LIMIT TP orders!)
    if (not ok) and _is_reduce_only_rejected(res):
        p2_ok, live_amt2 = _get_exchange_position_amt(account_id, mode, sym)
        if p2_ok and abs(live_amt2) <= 0:
            return {"ok": False, "error": f"Vị thế {sym} đã đóng sẵn trên sàn Binance."}
        _cancel_non_stop_reduce_only_orders(account_id, mode, sym)
        retry_qty = min(close_qty, abs(live_amt2)) if (p2_ok and abs(live_amt2) > 0) else target_qty
        if mkt_max > 0:
            retry_qty = min(retry_qty, mkt_max)
        qty_str2 = round_to_step(retry_qty, mkt_step)
        if Decimal(qty_str2) >= Decimal(str(mkt_min)):
            pt_cid2 = f"vnsp2_{sym[:6]}_{int(time.time() * 1000)}_{secrets.token_hex(2)}"[:32]
            ok, res = _signed_fapi(
                account_id,
                mode,
                "POST",
                "/fapi/v1/order",
                {
                    "symbol": sym,
                    "side": close_side,
                    "type": "MARKET",
                    "quantity": qty_str2,
                    "reduceOnly": "true",
                    "newClientOrderId": pt_cid2,
                    "newOrderRespType": "RESULT",
                },
            )
            if (not ok) and _is_transient_binance_error(res):
                p_ok, p_res = _poll_order_fill(account_id, mode, sym, client_order_id=pt_cid2, attempts=3)
                if p_ok:
                    ok, res = True, p_res
    if not ok:
        msg = res.get("msg") if isinstance(res, dict) else str(res)
        return {"ok": False, "error": f"Không chốt được 50% {sym}: {msg}"}
    if float(res.get("executedQty") or 0.0) <= 0 and isinstance(res, dict) and res.get("orderId"):
        p_ok, p_res = _poll_order_fill(account_id, mode, sym, order_id=str(res.get("orderId")), attempts=2)
        if p_ok and p_res:
            res = p_res
    pt_exec_qty = float(res.get("executedQty") or 0.0) if isinstance(res, dict) else 0.0
    if pt_exec_qty <= 0.0:
        return {"ok": False, "error": f"Lệnh chốt từng phần {sym} chưa khớp được khối lượng thực tế (executedQty=0)."}

    # GUARD #6 — Cancel-Old-Before-New (avoids Binance -4130 duplicate closePosition=true rejection!) + rollback old SL on failure
    sl_ok = update_server_stop_loss(account_id, mode, sym, position_side, new_be_sl_price)
    if not sl_ok and new_be_sl_price > 0:
        time.sleep(0.3)
        sl_ok = update_server_stop_loss(account_id, mode, sym, position_side, new_be_sl_price)
    out_pt: Dict[str, Any] = {
        "ok": True,
        "order_id": str(res.get("orderId", "")),
        "fill_price": _extract_fill_price(res),
        "executed_qty": pt_exec_qty,
        "server_be_sl_attached": sl_ok,
    }
    if not sl_ok:
        out_pt["sl_warning"] = f"Đã chốt từng phần {sym} nhưng CHƯA dời được STOP_MARKET về BE ({new_be_sl_price})!"
    return out_pt


def update_server_stop_loss(
    account_id: str,
    mode: str,
    symbol: str,
    position_side: str,
    new_sl_price: float,
) -> bool:
    """
    Replaces server-side STOP_MARKET cleanly without triggering Binance error -4130:
    1. Cancels existing closePosition stop orders (Algo + legacy), capturing prev_sl for rollback.
    2. Places new STOP_MARKET via /fapi/v1/algoOrder (avoiding -4120).
    3. If placement fails, retries restoring prev_sl immediately so position stays protected!
    """
    sym = symbol.upper()
    if not is_binance_futures_symbol(sym) or new_sl_price <= 0:
        return False
    # Clamp >=0.2% from live Mark Price when available to prevent unnecessary -2021 rejections on BE moves
    eff_sl = float(new_sl_price)
    mk_ok, mk_data = _http_request(
        f"{_base_url_for_mode(mode, account_id)}/fapi/v1/premiumIndex?symbol={sym}",
        method="GET",
        timeout=4,
    )
    mk_px = 0.0
    if mk_ok and isinstance(mk_data, dict):
        mk_px = float(mk_data.get("markPrice") or 0.0)
        if mk_px > 0:
            if position_side.upper() == "LONG" and eff_sl >= mk_px * 0.998:
                eff_sl = mk_px * 0.998
            elif position_side.upper() == "SHORT" and eff_sl <= mk_px * 1.002:
                eff_sl = mk_px * 1.002
    is_long = position_side.upper() == "LONG"
    # Read-only monotonic check BEFORE cancelling existing stop (ZERO unprotected window if existing SL is already tighter!)
    cur_ex_sl = _get_active_stop_price(account_id, mode, sym)
    cur_valid = cur_ex_sl > 0 and (
        (mk_px <= 0) or (is_long and cur_ex_sl < mk_px) or ((not is_long) and cur_ex_sl > mk_px)
    )
    if cur_valid:
        if (is_long and eff_sl <= cur_ex_sl) or ((not is_long) and eff_sl >= cur_ex_sl):
            return True
        if abs(eff_sl - cur_ex_sl) / max(cur_ex_sl, 1e-9) < 0.0015:
            return True

    prev_sl = _cancel_symbol_orders(account_id, mode, sym, keep_order_id="__CANCEL_ALL_STOPS__")
    # Secondary guard in case exchange stop moved between read and cancel
    prev_valid = prev_sl > 0 and (
        (mk_px <= 0) or (is_long and prev_sl < mk_px) or ((not is_long) and prev_sl > mk_px)
    )
    if prev_valid and ((is_long and eff_sl < prev_sl) or ((not is_long) and eff_sl > prev_sl)):
        rest_ok, _ = _place_server_stop_loss(account_id, mode, sym, position_side, prev_sl)
        return rest_ok
    sl_ok, _ = _place_server_stop_loss(account_id, mode, sym, position_side, eff_sl)
    if sl_ok:
        return True
    if prev_sl > 0:
        _place_server_stop_loss(account_id, mode, sym, position_side, prev_sl)
    return False


def close_futures_position(
    account_id: str,
    mode: str,
    symbol: str,
    position_side: str,
    qty: float,
) -> Dict[str, Any]:
    sym = symbol.upper()
    if not is_binance_futures_symbol(sym):
        return {"ok": False, "error": "Not Binance symbol"}

    # Check live position size first so closing an already-stopped position succeeds cleanly without error.
    # Execute MARKET reduceOnly close FIRST; only cancel leftover STOP_MARKET orders AFTER close succeeds
    # so a failed close NEVER leaves the position naked without SL on Binance!
    pos_ok, live_amt = _get_exchange_position_amt(account_id, mode, sym)
    if pos_ok and abs(live_amt) <= 0:
        _cancel_symbol_orders(account_id, mode, sym)
        return {"ok": True, "order_id": "", "fill_price": 0.0, "already_closed": True}

    flt = _get_symbol_filters(mode, sym, account_id=account_id)
    mkt_step = str(flt.get("marketStepSize") or flt["stepSize"])
    mkt_max = float(flt.get("marketMaxQty") or flt.get("maxQty") or 1e12)
    close_qty = abs(live_amt) if (pos_ok and abs(live_amt) > 0) else qty
    if close_qty <= 0:
        _cancel_symbol_orders(account_id, mode, sym)
        return {"ok": True, "order_id": "", "fill_price": 0.0, "already_closed": True}
    if Decimal(round_to_step(close_qty, mkt_step, round_nearest=True)) <= 0:
        return {
            "ok": False,
            "error": f"Khối lượng đóng {close_qty} nhỏ hơn marketStepSize ({mkt_step}) của {sym} — giữ nguyên SL bảo vệ để xử lý thủ công!",
        }

    close_side = "SELL" if position_side.upper() == "LONG" else "BUY"

    def _fire_reduce_close(slice_qty: float, retry_prefix: str = "vnsc") -> Tuple[bool, Any]:
        q_str = round_to_step(slice_qty, mkt_step, round_nearest=True)
        if Decimal(q_str) <= 0:
            return False, {"msg": f"Slice qty {slice_qty} rounded to 0 (step={mkt_step})"}
        cid = f"{retry_prefix}_{sym[:6]}_{int(time.time() * 1000)}_{secrets.token_hex(2)}"[:32]
        c_ok, c_res = _signed_fapi(
            account_id,
            mode,
            "POST",
            "/fapi/v1/order",
            {
                "symbol": sym,
                "side": close_side,
                "type": "MARKET",
                "quantity": q_str,
                "reduceOnly": "true",
                "newClientOrderId": cid,
                "newOrderRespType": "RESULT",
            },
        )
        if (not c_ok) and _is_transient_binance_error(c_res):
            p_ok, p_res = _poll_order_fill(account_id, mode, sym, client_order_id=cid, attempts=3)
            if p_ok:
                c_ok, c_res = True, p_res
        if c_ok and isinstance(c_res, dict) and float(c_res.get("executedQty") or 0.0) <= 0 and c_res.get("orderId"):
            p_ok, p_res = _poll_order_fill(account_id, mode, sym, order_id=str(c_res.get("orderId")), attempts=2)
            if p_ok and p_res:
                c_res = p_res
        return c_ok, c_res

    # Chunk across MARKET_LOT_SIZE.maxQty when closing large low-priced meme positions (avoids -4005!)
    remaining = float(close_qty)
    chunks: List[float] = []
    if mkt_max > 0 and remaining > mkt_max:
        while remaining > 0 and len(chunks) < 50:
            slc = min(remaining, mkt_max)
            chunks.append(slc)
            remaining = max(0.0, remaining - slc)
    else:
        chunks = [remaining]
        remaining = 0.0

    total_exec_q = 0.0
    total_priced_q = 0.0
    total_exec_val = 0.0
    last_oid = ""
    for idx_c, slc_q in enumerate(chunks):
        ok, res = _fire_reduce_close(slc_q, retry_prefix="vnsc")
        # Recover cleanly from Binance -2022 ('ReduceOnly Order is rejected' due to resting LIMIT TP orders!)
        if (not ok) and _is_reduce_only_rejected(res):
            p2_ok, live_amt2 = _get_exchange_position_amt(account_id, mode, sym)
            if p2_ok and abs(live_amt2) <= 0:
                _cancel_symbol_orders(account_id, mode, sym)
                return {
                    "ok": True,
                    "order_id": last_oid,
                    "fill_price": round(total_exec_val / total_priced_q, 8) if total_priced_q > 0 else 0.0,
                    "already_closed": total_exec_q <= 0,
                }
            # Cancel ONLY non-stop LIMIT orders so STOP_MARKET remains intact if retry still fails!
            _cancel_non_stop_reduce_only_orders(account_id, mode, sym)
            fresh_slc = min(abs(live_amt2), mkt_max) if (p2_ok and abs(live_amt2) > 0 and mkt_max > 0) else (abs(live_amt2) if (p2_ok and abs(live_amt2) > 0) else slc_q)
            ok, res = _fire_reduce_close(fresh_slc, retry_prefix="vnscr")
        if not ok:
            msg = res.get("msg") if isinstance(res, dict) else str(res)
            err_out: Dict[str, Any] = {"ok": False, "error": msg}
            if total_exec_q > 0:
                err_out["executed_qty"] = total_exec_q
                err_out["fill_price"] = round(total_exec_val / total_priced_q, 8) if total_priced_q > 0 else 0.0
                err_out["order_id"] = last_oid
            return err_out
        if isinstance(res, dict):
            last_oid = str(res.get("orderId") or last_oid)
            eq = float(res.get("executedQty") or 0.0)
            ap = _extract_fill_price(res)
            if eq > 0:
                total_exec_q += eq
                if ap > 0:
                    total_priced_q += eq
                    total_exec_val += eq * ap
        if idx_c + 1 < len(chunks):
            time.sleep(0.15)

    p_chk_ok, amt_rem = _get_exchange_position_amt(account_id, mode, sym)
    if (
        remaining > 0
        or (p_chk_ok and abs(amt_rem) > 0)
        or ((not p_chk_ok) and total_exec_q < float(close_qty) * 0.99)
    ):
        # Position NOT verified flat — keep STOP_MARKET alive to protect any remaining open quantity!
        rem_disp = abs(amt_rem) if p_chk_ok else max(remaining, float(close_qty) - total_exec_q)
        return {
            "ok": False,
            "error": (
                f"Đóng vị thế {sym} CHƯA XÁC NHẬN HẾT (còn lại ~{rem_disp:g}) — GIỮ NGUYÊN STOP_MARKET bảo vệ!"
            ),
            "executed_qty": total_exec_q,
            "fill_price": round(total_exec_val / total_priced_q, 8) if total_priced_q > 0 else 0.0,
            "order_id": last_oid,
        }
    if total_exec_q <= 0 and not (p_chk_ok and abs(amt_rem) <= 0):
        return {
            "ok": False,
            "error": f"Lệnh đóng {sym} không xác nhận được khối lượng khớp (executedQty=0) — giữ nguyên SL bảo vệ!",
        }

    _cancel_symbol_orders(account_id, mode, sym)
    return {
        "ok": True,
        "order_id": last_oid,
        "fill_price": round(total_exec_val / total_priced_q, 8) if total_priced_q > 0 else 0.0,
    }


def panic_close_all_on_exchange(account_id: str, mode: str) -> Dict[str, Any]:
    """Queries live positions on Binance, immediately closes ALL of them, and cancels any leftover orders."""
    ok, data = _signed_fapi(account_id, mode, "GET", "/fapi/v2/positionRisk")
    if not ok or not isinstance(data, list):
        return {"ok": False, "closed": 0, "failed_symbols": [], "error": str(data)}
    closed = 0
    failed_symbols: List[str] = []
    closed_syms = set()
    for p in data:
        amt = float(p.get("positionAmt") or 0.0)
        if abs(amt) <= 0:
            continue
        sym = str(p.get("symbol", "")).upper()
        side = "LONG" if amt > 0 else "SHORT"
        r = close_futures_position(account_id, mode, sym, side, abs(amt))
        if r.get("ok"):
            closed += 1
            closed_syms.add(sym)
        else:
            failed_symbols.append(f"{sym} ({r.get('error', 'unknown')})")
    # Also sweep any orphan open LIMIT + Algo conditional orders on symbols with zero position (never touches failed symbols' SLs!)
    failed_sym_names = {fs.split(" ", 1)[0] for fs in failed_symbols}
    orphan_syms = set()
    o_ok, o_rows = _signed_fapi(account_id, mode, "GET", "/fapi/v1/openOrders")
    if o_ok and isinstance(o_rows, list):
        for o in o_rows:
            if o.get("symbol"):
                orphan_syms.add(str(o.get("symbol")).upper())
    ao_ok, ao_data = _signed_fapi(account_id, mode, "GET", "/fapi/v1/openAlgoOrders")
    if ao_ok:
        ao_rows = ao_data if isinstance(ao_data, list) else (ao_data.get("orders", []) if isinstance(ao_data, dict) else [])
        for ao in ao_rows:
            if ao.get("symbol"):
                orphan_syms.add(str(ao.get("symbol")).upper())
    for sym_o in orphan_syms:
        if sym_o not in closed_syms and sym_o not in failed_sym_names:
            _cancel_symbol_orders(account_id, mode, sym_o)
    return {
        "ok": len(failed_symbols) == 0,
        "closed": closed,
        "failed_symbols": failed_symbols,
        "error": "; ".join(failed_symbols) if failed_symbols else "",
    }


def get_live_funding_rate(mode: str, symbol: str, fallback: float = 0.0, account_id: str = "") -> float:
    """Fetches live 8h Binance Futures lastFundingRate for `symbol` (public endpoint, zero auth)."""
    sym = str(symbol or "").upper()
    if not is_binance_futures_symbol(sym):
        return float(fallback)
    try:
        ok, data = _http_request(
            f"{_base_url_for_mode(mode, account_id)}/fapi/v1/premiumIndex?symbol={sym}",
            method="GET",
            timeout=4,
        )
        if ok and isinstance(data, dict) and data.get("lastFundingRate") is not None:
            rate = float(data["lastFundingRate"])
            if -0.05 <= rate <= 0.05:
                return rate
    except Exception:
        pass
    return float(fallback)


_ROLLING_FUNDING_LOCK = threading.Lock()
_ROLLING_FUNDING_CACHE: Dict[str, Tuple[float, float, float]] = {}


def get_rolling_funding_rate(
    mode: str,
    symbol: str,
    periods: int = 9,
    fallback: float = 0.0,
    account_id: str = "",
) -> Tuple[float, float]:
    """
    Fetches rolling N-period (default 9 × 8h = 3-day) Binance Futures funding rate average
    plus the latest 8h funding print via public /fapi/v1/fundingRate (zero auth, cached 15m).
    Returns (avg_funding_8h, latest_funding_8h). Falls back cleanly to get_live_funding_rate().
    """
    sym = str(symbol or "").upper()
    if not is_binance_futures_symbol(sym):
        fb = float(fallback)
        return fb, fb
    n_per = max(1, min(int(periods or 9), 30))
    base = _base_url_for_mode(mode, account_id)
    cache_key = f"{base}:{sym}:{n_per}"
    now = time.time()
    with _ROLLING_FUNDING_LOCK:
        cached = _ROLLING_FUNDING_CACHE.get(cache_key)
        if cached and (now - cached[0]) < 900.0:
            return cached[1], cached[2]

    urls = [f"{base}/fapi/v1/fundingRate?symbol={sym}&limit={n_per}"]
    if base != LIVE_FAPI_BASE:
        urls.append(f"{LIVE_FAPI_BASE}/fapi/v1/fundingRate?symbol={sym}&limit={n_per}")

    rates: List[float] = []
    for url in urls:
        try:
            ok, data = _http_request(url, method="GET", timeout=4)
            if ok and isinstance(data, list) and len(data) >= 1:
                parsed = []
                for row in data:
                    if isinstance(row, dict) and row.get("fundingRate") is not None:
                        v = float(row["fundingRate"])
                        if -0.05 <= v <= 0.05:
                            parsed.append(v)
                if parsed:
                    rates = parsed
                    break
        except Exception:
            continue

    if rates:
        avg_r = float(sum(rates) / len(rates))
        last_r = float(rates[-1])
        with _ROLLING_FUNDING_LOCK:
            _ROLLING_FUNDING_CACHE[cache_key] = (now, avg_r, last_r)
        return avg_r, last_r

    live_r = get_live_funding_rate(mode, sym, fallback=fallback, account_id=account_id)
    return live_r, live_r
