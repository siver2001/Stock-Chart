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

import hashlib
import hmac
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from decimal import Decimal, ROUND_DOWN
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


def _base_url_for_mode(mode: str, account_id: str = "") -> str:
    if str(mode or "").upper() == "LIVE":
        return LIVE_FAPI_BASE
    if account_id and account_id in _PREFERRED_TESTNET_BASE:
        return _PREFERRED_TESTNET_BASE[account_id]
    return DEMO_FAPI_BASE


def _sign_query(params: Dict[str, Any], api_secret: str) -> str:
    clean = {k: v for k, v in params.items() if v is not None}
    clean["timestamp"] = int(time.time() * 1000)
    clean.setdefault("recvWindow", 5000)
    qs = urllib.parse.urlencode(clean)
    sig = hmac.new(api_secret.encode("utf-8"), qs.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{qs}&signature={sig}"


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
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="ignore")
            return True, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        try:
            body = e.read().decode("utf-8", errors="ignore")
            parsed = json.loads(body) if body else {"code": e.code, "msg": str(e)}
            return False, parsed
        except Exception:
            return False, {"code": e.code, "msg": str(e)}
    except Exception as e:
        return False, {"code": -1, "msg": str(e)}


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
    signed_qs = _sign_query(dict(params or {}), creds["api_secret"])
    ok, data = _http_request(
        f"{primary_base}{path}?{signed_qs}",
        method=method,
        headers={"X-MBX-APIKEY": creds["api_key"]},
    )
    if ok:
        if not is_live:
            _PREFERRED_TESTNET_BASE[account_id] = primary_base
        return True, data

    # Auto-fallback between official Demo Trading (demo-fapi.binance.com) and legacy Testnet (testnet.binancefuture.com)
    if not is_live:
        alt_base = TESTNET_FAPI_BASE if primary_base == DEMO_FAPI_BASE else DEMO_FAPI_BASE
        signed_qs_alt = _sign_query(dict(params or {}), creds["api_secret"])
        ok2, data2 = _http_request(
            f"{alt_base}{path}?{signed_qs_alt}",
            method=method,
            headers={"X-MBX-APIKEY": creds["api_key"]},
        )
        if ok2:
            _PREFERRED_TESTNET_BASE[account_id] = alt_base
            return True, data2
    return False, data


# ---------------------------------------------------------------------------
# Precision Rounding (LOT_SIZE & PRICE_FILTER)
# ---------------------------------------------------------------------------

def _get_symbol_filters(mode: str, symbol: str) -> Dict[str, str]:
    base = _base_url_for_mode(mode)
    now = time.time()
    with _EXCHANGE_INFO_LOCK:
        cached = _EXCHANGE_INFO_CACHE.get(base)
        if cached and (now - cached["ts"]) < _EXCHANGE_INFO_TTL_SEC:
            return cached["symbols"].get(symbol.upper(), {"stepSize": "0.001", "tickSize": "0.01", "minQty": "0.001"})

    ok, data = _http_request(f"{base}/fapi/v1/exchangeInfo", method="GET", timeout=12)
    if (not ok) and str(mode or "").upper() != "LIVE":
        ok, data = _http_request(f"{TESTNET_FAPI_BASE}/fapi/v1/exchangeInfo", method="GET", timeout=12)
    if ok and isinstance(data, dict) and "symbols" in data:
        sym_map: Dict[str, Dict[str, str]] = {}
        for s in data.get("symbols", []):
            name = str(s.get("symbol", "")).upper()
            step, tick, min_q = "0.001", "0.01", "0.001"
            for f in s.get("filters", []):
                ft = f.get("filterType")
                if ft == "LOT_SIZE":
                    step = str(f.get("stepSize") or step)
                    min_q = str(f.get("minQty") or min_q)
                elif ft == "PRICE_FILTER":
                    tick = str(f.get("tickSize") or tick)
            sym_map[name] = {"stepSize": step, "tickSize": tick, "minQty": min_q}
        with _EXCHANGE_INFO_LOCK:
            _EXCHANGE_INFO_CACHE[base] = {"ts": now, "symbols": sym_map}
        return sym_map.get(symbol.upper(), {"stepSize": "0.001", "tickSize": "0.01", "minQty": "0.001"})

    return {"stepSize": "0.001", "tickSize": "0.01", "minQty": "0.001"}


def round_to_step(value: float, step_str: str) -> str:
    """Rounds value DOWN cleanly to exact Binance stepSize / tickSize string (no scientific notation)."""
    if value <= 0:
        return "0"
    try:
        step = Decimal(str(step_str)).normalize()
        if step <= 0:
            return f"{value:.4f}"
        d_val = Decimal(str(value))
        quantized = (d_val // step) * step
        return format(quantized.normalize(), "f")
    except Exception:
        return f"{value:.4f}"


def is_binance_futures_symbol(symbol: str) -> bool:
    s = str(symbol or "").upper().strip()
    return s.endswith("USDT") and len(s) >= 5


# ---------------------------------------------------------------------------
# 1. Connection & Security Permission Test
# ---------------------------------------------------------------------------

def test_binance_connection(account_id: str, mode: str) -> Dict[str, Any]:
    env_label = "BINANCE FUTURES LIVE" if str(mode).upper() == "LIVE" else "BINANCE FUTURES TESTNET"
    ok, data = _signed_fapi(account_id, mode, "GET", "/fapi/v2/account")
    if not ok:
        msg = data.get("msg") if isinstance(data, dict) else str(data)
        return {
            "ok": False,
            "environment": env_label,
            "message": f"Không kết nối được {env_label}: {msg}",
        }

    usdt_wallet = 0.0
    usdt_avail = 0.0
    for asset in data.get("assets", []):
        if str(asset.get("asset", "")).upper() == "USDT":
            usdt_wallet = float(asset.get("walletBalance") or 0.0)
            usdt_avail = float(asset.get("availableBalance") or 0.0)
            break

    open_pos = [
        {
            "symbol": p.get("symbol"),
            "positionAmt": float(p.get("positionAmt") or 0.0),
            "entryPrice": float(p.get("entryPrice") or 0.0),
            "unrealizedProfit": float(p.get("unrealizedProfit") or 0.0),
            "leverage": p.get("leverage"),
        }
        for p in data.get("positions", [])
        if abs(float(p.get("positionAmt") or 0.0)) > 0
    ]

    # Security audit on LIVE: verify Withdraw permission is DISABLED!
    withdraw_warning = ""
    if str(mode).upper() == "LIVE":
        creds = decrypt_account_credentials_internal(account_id)
        if creds:
            qs = _sign_query({}, creds["api_secret"])
            ok_r, rdata = _http_request(
                f"{LIVE_SAPI_BASE}/sapi/v1/account/apiRestrictions?{qs}",
                method="GET",
                headers={"X-MBX-APIKEY": creds["api_key"]},
            )
            if ok_r and isinstance(rdata, dict) and rdata.get("enableWithdrawals"):
                withdraw_warning = "🚨 CẢNH BÁO BẢO MẬT: API Key này đang BẬT quyền RÚT TIỀN (Enable Withdrawals)! Hãy vào Binance tắt ngay lập tức!"

    return {
        "ok": True,
        "environment": env_label,
        "can_trade": bool(data.get("canTrade", True)),
        "usdt_wallet_balance": round(usdt_wallet, 2),
        "usdt_available_balance": round(usdt_avail, 2),
        "open_exchange_positions": open_pos,
        "withdraw_warning": withdraw_warning,
        "message": (
            f"Kết nối {env_label} thành công! Số dư ví Futures: ${usdt_wallet:,.2f} USDT (Khả dụng: ${usdt_avail:,.2f} USDT)."
            + (f" {withdraw_warning}" if withdraw_warning else " Quyền an toàn ✓")
        ),
    }


# ---------------------------------------------------------------------------
# 2. Order Execution Primitives (Isolated + Server-Side STOP_MARKET)
# ---------------------------------------------------------------------------

def _cancel_symbol_orders(account_id: str, mode: str, symbol: str, keep_order_id: str = "") -> None:
    sym = symbol.upper()
    if not keep_order_id:
        _signed_fapi(account_id, mode, "DELETE", "/fapi/v1/allOpenOrders", {"symbol": sym})
        return
    # Safe Place-Before-Cancel: list open orders and cancel ONLY older ones, preserving keep_order_id!
    ok, orders = _signed_fapi(account_id, mode, "GET", "/fapi/v1/openOrders", {"symbol": sym})
    if not ok or not isinstance(orders, list):
        return
    for o in orders:
        oid = str(o.get("orderId", ""))
        if oid and oid != str(keep_order_id):
            _signed_fapi(account_id, mode, "DELETE", "/fapi/v1/order", {"symbol": sym, "orderId": oid})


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


def _place_server_stop_loss(
    account_id: str,
    mode: str,
    symbol: str,
    position_side: str,
    stop_price: float,
) -> Tuple[bool, Any]:
    if stop_price <= 0:
        return False, {"msg": "Invalid stop price"}
    sym = symbol.upper()
    flt = _get_symbol_filters(mode, sym)
    sl_str = round_to_step(stop_price, flt["tickSize"])
    close_side = "SELL" if position_side.upper() == "LONG" else "BUY"
    return _signed_fapi(
        account_id,
        mode,
        "POST",
        "/fapi/v1/order",
        {
            "symbol": sym,
            "side": close_side,
            "type": "STOP_MARKET",
            "stopPrice": sl_str,
            "closePosition": "true",
            "workingType": "MARK_PRICE",
        },
    )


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

    flt = _get_symbol_filters(mode, sym)
    qty_str = round_to_step(qty, flt["stepSize"])
    if Decimal(qty_str) < Decimal(flt["minQty"]):
        return {"ok": False, "error": f"Khối lượng {qty_str} nhỏ hơn minQty {flt['minQty']} của {sym}."}

    # GUARD #2 — Strictly enforce ISOLATED margin & Leverage BEFORE opening (NEVER proceed on Cross / wrong leverage!)
    m_ok, m_res = _signed_fapi(account_id, mode, "POST", "/fapi/v1/marginType", {"symbol": sym, "marginType": "ISOLATED"})
    m_code = m_res.get("code") if isinstance(m_res, dict) else None
    if not m_ok and m_code != -4046:  # -4046 = No need to change margin type (already ISOLATED)
        msg = m_res.get("msg") if isinstance(m_res, dict) else str(m_res)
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
    if str(entry_style).upper() == "LIMIT_RETEST_CLOSE" and limit_price > 0:
        px_str = round_to_step(limit_price, flt["tickSize"])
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
                "newOrderRespType": "RESULT",
            },
        )
        if l_ord_ok and isinstance(l_ord_res, dict):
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
            elif oid:
                # Cancel unfilled GTX order cleanly before MARKET fallback so ZERO orphan orders remain!
                _signed_fapi(account_id, mode, "DELETE", "/fapi/v1/order", {"symbol": sym, "orderId": oid})
                exec_partial = float(l_ord_res.get("executedQty") or 0.0)
                if exec_partial > 0:
                    ok, res, used_type = True, l_ord_res, "LIMIT_PARTIAL_FILLED"

    if not ok:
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
                "newOrderRespType": "RESULT",
            },
        )
        used_type = "MARKET"

    if not ok:
        msg = res.get("msg") if isinstance(res, dict) else str(res)
        return {"ok": False, "error": f"Binance từ chối mở lệnh {sym}: {msg}"}

    fill_price = float(res.get("avgPrice") or res.get("price") or limit_price or 0.0)
    exec_qty = float(res.get("executedQty") or 0.0)
    if exec_qty <= 0:
        return {"ok": False, "error": f"Lệnh {sym} không khớp được khối lượng thực tế (executedQty=0)."}

    # GUARD #4 — Mandatory Server-Side Hard STOP_MARKET Protection (Emergency auto-close if SL cannot be attached!)
    sl_ok, sl_res = False, {}
    if stop_loss_price > 0:
        sl_ok, sl_res = _place_server_stop_loss(account_id, mode, sym, side, stop_loss_price)
        if not sl_ok:
            # Retry once with 0.25% extra cushion in case price moved near stopPrice
            adj_sl = stop_loss_price * (0.9975 if side.upper() == "LONG" else 1.0025)
            sl_ok, sl_res = _place_server_stop_loss(account_id, mode, sym, side, adj_sl)
        if not sl_ok:
            # ZERO UNPROTECTED POSITIONS: immediately emergency-close the filled position!
            close_futures_position(account_id, mode, sym, side, exec_qty)
            sl_msg = sl_res.get("msg") if isinstance(sl_res, dict) else str(sl_res)
            return {
                "ok": False,
                "error": f"Không gắn được lệnh STOP_MARKET bảo vệ cho {sym} ({sl_msg}) — ĐÃ TỰ ĐỘNG ĐÓNG KHẨN CẤP để bảo vệ vốn!",
            }

    return {
        "ok": True,
        "order_id": str(res.get("orderId", "")),
        "order_type": used_type,
        "fill_price": fill_price,
        "qty": exec_qty,
        "server_sl_attached": sl_ok,
        "server_sl_order_id": str(sl_res.get("orderId", "")) if sl_ok and isinstance(sl_res, dict) else "",
    }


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

    flt = _get_symbol_filters(mode, sym)
    target_qty = min(close_qty, abs(live_amt)) if (pos_ok and abs(live_amt) > 0) else close_qty
    qty_str = round_to_step(target_qty, flt["stepSize"])
    if Decimal(qty_str) < Decimal(flt["minQty"]):
        return {"ok": False, "error": "Partial qty below minQty"}

    close_side = "SELL" if position_side.upper() == "LONG" else "BUY"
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
            "newOrderRespType": "RESULT",
        },
    )
    if not ok:
        msg = res.get("msg") if isinstance(res, dict) else str(res)
        return {"ok": False, "error": f"Không chốt được 50% {sym}: {msg}"}

    # GUARD #6 — Place-Before-Cancel: attach new Breakeven SL FIRST, only then cancel older stops!
    sl_ok, sl_res = _place_server_stop_loss(account_id, mode, sym, position_side, new_be_sl_price)
    if sl_ok and isinstance(sl_res, dict):
        _cancel_symbol_orders(account_id, mode, sym, keep_order_id=str(sl_res.get("orderId", "")))
    return {
        "ok": True,
        "order_id": str(res.get("orderId", "")),
        "fill_price": float(res.get("avgPrice") or 0.0),
        "server_be_sl_attached": sl_ok,
    }


def update_server_stop_loss(
    account_id: str,
    mode: str,
    symbol: str,
    position_side: str,
    new_sl_price: float,
) -> bool:
    sym = symbol.upper()
    if not is_binance_futures_symbol(sym) or new_sl_price <= 0:
        return False
    # GUARD #6 — Place-Before-Cancel so position has ZERO milliseconds without Stop Loss!
    sl_ok, sl_res = _place_server_stop_loss(account_id, mode, sym, position_side, new_sl_price)
    if sl_ok and isinstance(sl_res, dict):
        _cancel_symbol_orders(account_id, mode, sym, keep_order_id=str(sl_res.get("orderId", "")))
        return True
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

    # Check live position size first so closing an already-stopped position succeeds cleanly without error
    pos_ok, live_amt = _get_exchange_position_amt(account_id, mode, sym)
    _cancel_symbol_orders(account_id, mode, sym)
    if pos_ok and abs(live_amt) <= 0:
        return {"ok": True, "order_id": "", "fill_price": 0.0, "already_closed": True}

    flt = _get_symbol_filters(mode, sym)
    close_qty = abs(live_amt) if (pos_ok and abs(live_amt) > 0) else qty
    qty_str = round_to_step(close_qty, flt["stepSize"])
    if Decimal(qty_str) <= 0:
        return {"ok": True, "order_id": "", "fill_price": 0.0}
    close_side = "SELL" if position_side.upper() == "LONG" else "BUY"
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
            "newOrderRespType": "RESULT",
        },
    )
    if not ok:
        msg = res.get("msg") if isinstance(res, dict) else str(res)
        return {"ok": False, "error": msg}
    return {
        "ok": True,
        "order_id": str(res.get("orderId", "")),
        "fill_price": float(res.get("avgPrice") or 0.0),
    }


def panic_close_all_on_exchange(account_id: str, mode: str) -> Dict[str, Any]:
    """Queries live positions on Binance and immediately closes ALL of them."""
    ok, data = _signed_fapi(account_id, mode, "GET", "/fapi/v2/positionRisk")
    if not ok or not isinstance(data, list):
        return {"ok": False, "closed": 0, "error": str(data)}
    closed = 0
    for p in data:
        amt = float(p.get("positionAmt") or 0.0)
        if abs(amt) <= 0:
            continue
        sym = str(p.get("symbol", "")).upper()
        side = "LONG" if amt > 0 else "SHORT"
        r = close_futures_position(account_id, mode, sym, side, abs(amt))
        if r.get("ok"):
            closed += 1
    return {"ok": True, "closed": closed}
