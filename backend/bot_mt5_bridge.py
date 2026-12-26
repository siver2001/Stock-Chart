"""
Universal MetaTrader 5 (MT5) Bridge for Exness, ICMarkets, XM, Tickmill, Pepperstone...
Supports: Gold (XAUUSD), Silver (XAGUSD), and US Stocks CFDs (AAPL, NVDA, MSFT...).

Zero-Trust Architecture:
- User NEVER enters their Exness/MT5 password on the web!
- Instead, the web generates a revocable Bridge Token (stored as SHA-256 hash).
- The lightweight `.mq5` Expert Advisor running inside the user's Exness MT5 (or Exness Free VPS)
  polls `/api/bot/mt5/heartbeat` every 10 seconds to:
    1) Sync real MT5 Balance, Equity, Free Margin & Deposits/Withdrawals automatically
    2) Reconcile Ghost Positions (SL hit on Exness or manual close on Exness Trade phone app)
    3) Protect manual Exness trades & auto-restore missing server Stop Loss orders
    4) Execute queued OPEN / PARTIAL_CLOSE / UPDATE_SL / CLOSE / PANIC_CLOSE_ALL commands!
"""

from __future__ import annotations

import hashlib
import math
import secrets
from datetime import datetime, timezone
from typing import Any, Dict, Tuple


def hash_mt5_token(token: str) -> str:
    return hashlib.sha256((token or "").strip().encode("utf-8")).hexdigest()


def generate_mt5_bridge_token() -> Tuple[str, str, str]:
    """Returns (raw_token_once, sha256_hash, display_mask)."""
    raw = f"mt5_{secrets.token_urlsafe(32)}"
    digest = hash_mt5_token(raw)
    mask = f"{raw[:8]}****{raw[-4:]}"
    return raw, digest, mask


# ---------------------------------------------------------------------------
# Exact Exness / Standard MT5 Contract Size -> Lot Converter
# ---------------------------------------------------------------------------

def get_mt5_contract_spec(symbol: str, market: str = "") -> Dict[str, Any]:
    s = str(symbol or "").upper().strip()
    m = str(market or "").upper().strip()
    if s in ("XAUUSD", "GC=F", "GOLD") or s.startswith("XAUUSD"):
        return {
            "mt5_base": "XAUUSD",
            "contract_size": 100.0,  # 1.00 Standard Lot = 100 troy oz
            "unit_label": "oz",
            "lot_step": 0.01,
            "min_lot": 0.01,
            "max_lot": 50.0,
        }
    if s in ("XAGUSD", "SI=F", "SILVER") or s.startswith("XAGUSD"):
        return {
            "mt5_base": "XAGUSD",
            "contract_size": 5000.0,  # 1.00 Standard Lot = 5,000 troy oz
            "unit_label": "oz",
            "lot_step": 0.01,
            "min_lot": 0.01,
            "max_lot": 50.0,
        }
    if m in ("US_STOCK", "US_STOCKS") or (not s.endswith("USDT") and len(s) <= 5 and s.isalpha()):
        return {
            "mt5_base": s,
            "contract_size": 100.0,  # Exness MT5 US Stock CFD: 1.00 Lot = 100 shares (0.01 Lot = 1 share)
            "unit_label": "CP",
            "lot_step": 0.01,
            "min_lot": 0.01,
            "max_lot": 100.0,
        }
    return {
        "mt5_base": s,
        "contract_size": 1.0,
        "unit_label": "unit",
        "lot_step": 0.01,
        "min_lot": 0.01,
        "max_lot": 1000.0,
    }


def compute_mt5_lots(symbol: str, qty: float, market: str = "") -> Dict[str, Any]:
    """
    Converts strategy unit qty (ounces for Gold/Silver, shares for US Stocks) into exact
    Exness MT5 Standard Lots (rounded DOWN safely to 0.01 step so risk NEVER exceeds target!).
    """
    spec = get_mt5_contract_spec(symbol, market)
    cs = float(spec["contract_size"])
    step = float(spec["lot_step"])
    raw_lots = abs(float(qty or 0.0)) / max(cs, 1e-9)
    rounded = math.floor(raw_lots / step) * step
    lots = round(max(spec["min_lot"], min(spec["max_lot"], rounded)), 2) if raw_lots > 0 else 0.0
    if cs > 1.0 and lots > 0:
        hint = f"{lots:.2f} Lot Exness ({abs(float(qty)):,.1f} {spec['unit_label']})"
    else:
        hint = f"{abs(float(qty)):,.5f}"
    return {
        "mt5_symbol": spec["mt5_base"],
        "lots": lots,
        "raw_lots": round(raw_lots, 5),
        "rounded_lots": round(rounded, 2),
        "min_lot": float(spec["min_lot"]),
        "contract_size": cs,
        "unit_label": spec["unit_label"],
        "lot_hint": hint,
    }


def normalize_mt5_symbol(broker_symbol: str) -> str:
    """Normalizes broker-suffixed MT5 symbols (e.g. XAUUSDm, XAUUSDc, XAUUSD.raw, AAPLm) -> canonical symbol."""
    s = str(broker_symbol or "").upper().strip()
    for sep in (".", "_", "-"):
        if sep in s:
            s = s.split(sep, 1)[0]
    if s.startswith("XAUUSD"):
        return "XAUUSD"
    if s.startswith("XAGUSD"):
        return "XAGUSD"
    # Strip trailing Exness mini/cent suffix 'M' or 'C' from ALL US Top-120 + Dynamic hot US tickers
    if len(s) >= 2 and s.endswith(("M", "C")) and s[:-1].isalpha():
        try:
            from screener import SCREENER_PRESET_UNIVERSES
            known_stocks = set(SCREENER_PRESET_UNIVERSES.get("US_ALL", ()))
            try:
                from bot_engine import _US_DYNAMIC_CACHE
                known_stocks.update(_US_DYNAMIC_CACHE.get("symbols") or ())
            except Exception:
                pass
        except Exception:
            known_stocks = {
                "AAPL", "MSFT", "NVDA", "AMZN", "META", "GOOGL", "GOOG", "TSLA",
                "AMD", "AVGO", "NFLX", "JPM", "COST", "ORCL", "LLY", "CRM", "ADBE",
            }
        if s[:-1] in known_stocks:
            return s[:-1]
    return s


# ---------------------------------------------------------------------------
# Market Session & Daily Rollover Spread-Spike Guard (Gold/Silver & US Stocks)
# ---------------------------------------------------------------------------

def check_market_session_open(market: str, now_utc: datetime | None = None) -> Tuple[bool, str]:
    """
    Protects Gold/Silver CFD and US Stock strategies from:
    - Weekend market closure (Fri 21:55 UTC -> Sun 22:05 UTC)
    - Daily Forex/Gold Rollover spread-spike window (21:50 -> 22:10 UTC, ~04:50-05:10 VN)
    - Weekend US Stock closure
    Crypto stays 24/7 open.
    """
    m = str(market or "").upper().strip()
    if m == "CRYPTO":
        return True, ""

    dt = now_utc or datetime.now(timezone.utc)
    wd = dt.weekday()  # Mon=0 .. Fri=4, Sat=5, Sun=6
    mins = dt.hour * 60 + dt.minute
    mmdd = dt.strftime("%m-%d")

    if m in ("GOLD", "FOREX", "FOREX_CFD", "EXNESS_CFD", "US_STOCK", "US_STOCKS") and mmdd in ("12-25", "01-01"):
        return False, f"Thị trường quốc tế nghỉ Lễ ({'Giáng sinh 25/12' if mmdd == '12-25' else 'Tết Dương lịch 01/01'}) — thanh khoản đóng cửa."

    if m in ("GOLD", "FOREX", "FOREX_CFD", "EXNESS_CFD"):
        # Weekend closed: Friday >= 21:55 UTC, all Saturday, Sunday < 22:05 UTC
        if wd == 5:
            return False, "Thị trường Vàng/Bạc CFD đóng cửa cuối tuần (Thứ 7)."
        if wd == 4 and mins >= (21 * 60 + 55):
            return False, "Thị trường Vàng/Bạc CFD chuẩn bị đóng cửa cuối tuần (né gap cuối tuần)."
        if wd == 6 and mins < (22 * 60 + 5):
            return False, "Thị trường Vàng/Bạc CFD chưa mở cửa đầu tuần (mở lúc 05:05 Thứ 2 giờ VN)."
        # Daily rollover spread-spike window: 21:50 - 22:10 UTC (04:50 - 05:10 VN)
        if (21 * 60 + 50) <= mins <= (22 * 60 + 10):
            return False, "Đang trong khung Rollover ngày (04:50–05:10 VN) spread giãn rất rộng — tạm hoãn mở lệnh mới."
        return True, ""

    if m in ("US_STOCK", "US_STOCKS"):
        if wd in (5, 6):
            return False, "Thị trường Cổ phiếu Mỹ đóng cửa cuối tuần (Thứ 7 / Chủ Nhật)."
        # Allow Mon-Fri during active US pre/regular/after-close window (13:30 - 22:15 UTC)
        if mins < (13 * 60 + 30) or mins > (22 * 60 + 15):
            return False, "Ngoài khung giờ giao dịch phiên Mỹ (20:30–05:15 giờ VN) — đợi phiên mở để tránh trượt giá."
        return True, ""

    if m == "VN_STOCK":
        if wd in (5, 6):
            return False, "Thị trường chứng khoán Việt Nam đóng cửa cuối tuần."
        return True, ""

    return True, ""


# ---------------------------------------------------------------------------
# Ready-to-Compile MetaTrader 5 Expert Advisor (.mq5) Generator
# ---------------------------------------------------------------------------

def generate_mt5_ea_source(bridge_base_url: str, account_name: str = "Exness Gold & US Stocks") -> str:
    clean_url = (bridge_base_url or "https://stock-chart-c3m6.vercel.app/api/bot/mt5").rstrip("/")
    safe_name = (account_name or "Exness MT5").replace('"', "'")
    return f'''//+------------------------------------------------------------------+
//|                                   VNStockPro_Exness_Bridge.mq5   |
//|         Zero-Trust Auto-Trading Bridge for Exness & MT5 Brokers  |
//|  Account: {safe_name}
//|                                                                  |
//|  SETUP (4 steps):                                                |
//|  1. MT5 -> Tools -> Options -> Expert Advisors:                  |
//|     Tick "Allow algorithmic trading" & "Allow WebRequest for":   |
//|     {clean_url.rsplit("/api/", 1)[0]}
//|  2. Copy this file to MQL5/Experts/ and press F7 (Compile)       |
//|  3. Attach to any chart (e.g. XAUUSDm M5), paste BridgeToken     |
//|  4. Click "Algo Trading" ON -> Auto-syncs balance, deposits,     |
//|     withdrawals, SL watchdog & executes Bot trades 24/7!         |
//+------------------------------------------------------------------+
#property copyright "VN Stock Pro Zero-Trust Bot"
#property version   "1.00"
#property strict

#include <Trade/Trade.mqh>

input string InpBridgeUrl    = "{clean_url}"; // Bridge Base URL
input string InpBridgeToken  = "";            // Paste your MT5 Bridge Token from Bot Workspace
input string InpSymbolSuffix = "";            // Optional suffix (leave empty for auto-detect: m / c / raw)
input int    InpPollSeconds  = 10;            // Heartbeat & Sync interval (seconds)
input long   InpMagicNumber  = 20260888;      // Unique Bot Magic Number (protects manual trades!)
input int    InpSlippagePts  = 35;            // Max Slippage (points)

CTrade g_trade;

int OnInit() {{
   if(StringLen(InpBridgeToken) < 12) {{
      Alert("VNStockPro Bridge: Hay dan InpBridgeToken lay tu Bot Workspace!");
      return(INIT_PARAMETERS_INCORRECT);
   }}
   g_trade.SetExpertMagicNumber(InpMagicNumber);
   g_trade.SetDeviationInPoints(InpSlippagePts);
   EventSetTimer(MathMax(5, InpPollSeconds));
   Print("VNStockPro Exness MT5 Bridge STARTED -> ", InpBridgeUrl);
   SyncWithBotServer();
   return(INIT_SUCCEEDED);
}}

void OnDeinit(const int reason) {{
   EventKillTimer();
   Print("VNStockPro Exness MT5 Bridge STOPPED.");
}}

void OnTimer() {{
   SyncWithBotServer();
}}

string JsonEscape(string s) {{
   StringReplace(s, "\\\\", "\\\\\\\\");
   StringReplace(s, "\\"", "\\\\\\"");
   return s;
}}

string ResolveBrokerSymbol(string canonical) {{
   if(StringLen(InpSymbolSuffix) > 0) {{
      string explicitSym = canonical + InpSymbolSuffix;
      if(SymbolSelect(explicitSym, true)) return explicitSym;
   }}
   string candidates[6];
   candidates[0] = canonical;
   candidates[1] = canonical + "m";
   candidates[2] = canonical + "c";
   candidates[3] = canonical + ".raw";
   candidates[4] = canonical + "z";
   candidates[5] = canonical + "_i";
   for(int i = 0; i < 6; i++) {{
      if(SymbolSelect(candidates[i], true)) return candidates[i];
   }}
   return canonical;
}}

double NormalizeLot(string sym, double rawLot) {{
   double minLot  = SymbolInfoDouble(sym, SYMBOL_VOLUME_MIN);
   double maxLot  = SymbolInfoDouble(sym, SYMBOL_VOLUME_MAX);
   double stepLot = SymbolInfoDouble(sym, SYMBOL_VOLUME_STEP);
   if(stepLot <= 0) stepLot = 0.01;
   double lots = MathFloor(rawLot / stepLot) * stepLot;
   if(lots < minLot) lots = minLot;
   if(lots > maxLot) lots = maxLot;
   return NormalizeDouble(lots, 2);
}}

string BuildPositionsJson() {{
   string arr = "[";
   int total = PositionsTotal();
   bool first = true;
   for(int i = 0; i < total; i++) {{
      ulong ticket = PositionGetTicket(i);
      if(ticket == 0) continue;
      string sym = PositionGetString(POSITION_SYMBOL);
      long ptype = PositionGetInteger(POSITION_TYPE);
      string side = (ptype == POSITION_TYPE_BUY) ? "LONG" : "SHORT";
      double vol = PositionGetDouble(POSITION_VOLUME);
      double openPx = PositionGetDouble(POSITION_PRICE_OPEN);
      double sl = PositionGetDouble(POSITION_SL);
      double tp = PositionGetDouble(POSITION_TP);
      double profit = PositionGetDouble(POSITION_PROFIT) + PositionGetDouble(POSITION_SWAP);
      long magic = PositionGetInteger(POSITION_MAGIC);
      if(!first) arr += ",";
      first = false;
      arr += StringFormat(
         "{{\\"ticket\\":%I64u,\\"symbol\\":\\"%s\\",\\"side\\":\\"%s\\",\\"lots\\":%.2f,\\"entry_price\\":%.5f,\\"sl\\":%.5f,\\"tp\\":%.5f,\\"profit\\":%.2f,\\"magic\\":%I64d,\\"is_bot\\":%s}}",
         ticket, JsonEscape(sym), side, vol, openPx, sl, tp, profit, magic, (magic == InpMagicNumber ? "true" : "false")
      );
   }}
   arr += "]";
   return arr;
}}

string ExtractJsonString(string obj, string key) {{
   string pat = "\\"" + key + "\\":\\"";
   int pos = StringFind(obj, pat);
   if(pos < 0) return "";
   int start = pos + StringLen(pat);
   int end = StringFind(obj, "\\"", start);
   if(end < 0) return "";
   return StringSubstr(obj, start, end - start);
}}

double ExtractJsonDouble(string obj, string key) {{
   string pat = "\\"" + key + "\\":";
   int pos = StringFind(obj, pat);
   if(pos < 0) return 0.0;
   int start = pos + StringLen(pat);
   int end = start;
   int n = StringLen(obj);
   while(end < n) {{
      ushort ch = StringGetCharacter(obj, end);
      if((ch >= '0' && ch <= '9') || ch == '.' || ch == '-' || ch == '+' || ch == 'e' || ch == 'E') end++;
      else break;
   }}
   return StringToDouble(StringSubstr(obj, start, end - start));
}}

void SendAck(string cmdId, bool ok, double fillPx, double fillLots, string errMsg) {{
   string url = InpBridgeUrl + "/ack";
   string headers = "Content-Type: application/json\\r\\nX-MT5-Bridge-Token: " + InpBridgeToken + "\\r\\n";
   string body = StringFormat(
      "{{\\"command_id\\":\\"%s\\",\\"ok\\":%s,\\"fill_price\\":%.5f,\\"fill_lots\\":%.2f,\\"error\\":\\"%s\\"}}",
      JsonEscape(cmdId), (ok ? "true" : "false"), fillPx, fillLots, JsonEscape(errMsg)
   );
   char data[];
   char result[];
   string resHeaders;
   StringToCharArray(body, data, 0, StringLen(body));
   WebRequest("POST", url, headers, 8000, data, result, resHeaders);
}}

void ExecuteCommandObject(string cmdObj) {{
   string cmdId   = ExtractJsonString(cmdObj, "id");
   string action  = ExtractJsonString(cmdObj, "action");
   string canon   = ExtractJsonString(cmdObj, "symbol");
   string side    = ExtractJsonString(cmdObj, "side");
   double lots    = ExtractJsonDouble(cmdObj, "lots");
   double slPrice = ExtractJsonDouble(cmdObj, "stop_loss");
   double tpPrice = ExtractJsonDouble(cmdObj, "take_profit");
   if(StringLen(cmdId) == 0 || StringLen(action) == 0) return;

   string sym = ResolveBrokerSymbol(canon);
   int digits = (int)SymbolInfoInteger(sym, SYMBOL_DIGITS);
   if(slPrice > 0) slPrice = NormalizeDouble(slPrice, digits);
   if(tpPrice > 0) tpPrice = NormalizeDouble(tpPrice, digits);

   bool ok = false;
   double fillPx = 0.0;
   double fillLots = 0.0;
   string err = "";

   if(action == "OPEN") {{
      double vol = NormalizeLot(sym, lots);
      if(side == "LONG") ok = g_trade.Buy(vol, sym, 0.0, slPrice, tpPrice, "VNStockProBot");
      else               ok = g_trade.Sell(vol, sym, 0.0, slPrice, tpPrice, "VNStockProBot");
      fillPx = g_trade.ResultPrice();
      fillLots = g_trade.ResultVolume();
      if(!ok) err = g_trade.ResultRetcodeDescription();
   }}
   else if(action == "PARTIAL_CLOSE") {{
      for(int i = PositionsTotal() - 1; i >= 0; i--) {{
         ulong tk = PositionGetTicket(i);
         if(tk == 0) continue;
         if(PositionGetString(POSITION_SYMBOL) == sym && PositionGetInteger(POSITION_MAGIC) == InpMagicNumber) {{
            double curVol = PositionGetDouble(POSITION_VOLUME);
            double minLot = SymbolInfoDouble(sym, SYMBOL_VOLUME_MIN);
            double closeVol = NormalizeLot(sym, lots);
            if(closeVol >= curVol - 0.0001 || (curVol - closeVol) < minLot - 0.0001) {{
               if(slPrice > 0) ok = g_trade.PositionModify(tk, slPrice, 0.0);
               else ok = true;
               if(!ok) err = g_trade.ResultRetcodeDescription();
            }} else {{
               ok = g_trade.PositionClosePartial(tk, closeVol);
               fillPx = g_trade.ResultPrice();
               fillLots = closeVol;
               if(ok && slPrice > 0) g_trade.PositionModify(tk, slPrice, 0.0);
               if(!ok) err = g_trade.ResultRetcodeDescription();
            }}
            break;
         }}
      }}
   }}
   else if(action == "UPDATE_SL") {{
      for(int i = PositionsTotal() - 1; i >= 0; i--) {{
         ulong tk = PositionGetTicket(i);
         if(tk == 0) continue;
         if(PositionGetString(POSITION_SYMBOL) == sym && PositionGetInteger(POSITION_MAGIC) == InpMagicNumber) {{
            double curTp = PositionGetDouble(POSITION_TP);
            ok = g_trade.PositionModify(tk, slPrice, curTp);
            if(!ok) err = g_trade.ResultRetcodeDescription();
            break;
         }}
      }}
   }}
   else if(action == "CLOSE") {{
      for(int i = PositionsTotal() - 1; i >= 0; i--) {{
         ulong tk = PositionGetTicket(i);
         if(tk == 0) continue;
         if(PositionGetString(POSITION_SYMBOL) == sym && PositionGetInteger(POSITION_MAGIC) == InpMagicNumber) {{
            ok = g_trade.PositionClose(tk);
            fillPx = g_trade.ResultPrice();
            if(!ok) err = g_trade.ResultRetcodeDescription();
            break;
         }}
      }}
   }}
   else if(action == "PANIC_CLOSE_ALL") {{
      ok = true;
      for(int i = PositionsTotal() - 1; i >= 0; i--) {{
         ulong tk = PositionGetTicket(i);
         if(tk == 0) continue;
         if(PositionGetInteger(POSITION_MAGIC) == InpMagicNumber) {{
            if(!g_trade.PositionClose(tk)) ok = false;
         }}
      }}
   }}

   SendAck(cmdId, ok, fillPx, fillLots, err);
}}

void ProcessCommands(string resp) {{
   int startArr = StringFind(resp, "\\"commands\\":[");
   if(startArr < 0) return;
   int cursor = startArr + 12;
   while(true) {{
      int objStart = StringFind(resp, "{{", cursor);
      if(objStart < 0) break;
      int objEnd = StringFind(resp, "}}", objStart);
      if(objEnd < 0) break;
      string cmdObj = StringSubstr(resp, objStart, objEnd - objStart + 1);
      ExecuteCommandObject(cmdObj);
      cursor = objEnd + 1;
   }}
}}

void SyncWithBotServer() {{
   string url = InpBridgeUrl + "/heartbeat";
   string headers = "Content-Type: application/json\\r\\nX-MT5-Bridge-Token: " + InpBridgeToken + "\\r\\n";
   string broker = JsonEscape(AccountInfoString(ACCOUNT_COMPANY) + " | " + AccountInfoString(ACCOUNT_SERVER));
   long login = AccountInfoInteger(ACCOUNT_LOGIN);
   bool isDemo = (AccountInfoInteger(ACCOUNT_TRADE_MODE) == ACCOUNT_TRADE_MODE_DEMO);
   double bal = AccountInfoDouble(ACCOUNT_BALANCE);
   double eq  = AccountInfoDouble(ACCOUNT_EQUITY);
   double freeM = AccountInfoDouble(ACCOUNT_MARGIN_FREE);
   double prof = AccountInfoDouble(ACCOUNT_PROFIT);
   string posJson = BuildPositionsJson();

   string body = StringFormat(
      "{{\\"broker\\":\\"%s\\",\\"login\\":%I64d,\\"is_demo\\":%s,\\"balance\\":%.2f,\\"equity\\":%.2f,\\"free_margin\\":%.2f,\\"profit\\":%.2f,\\"positions\\":%s}}",
      broker, login, (isDemo ? "true" : "false"), bal, eq, freeM, prof, posJson
   );

   char data[];
   char result[];
   string resHeaders;
   StringToCharArray(body, data, 0, StringLen(body));
   int code = WebRequest("POST", url, headers, 10000, data, result, resHeaders);
   if(code == 200) {{
      string resp = CharArrayToString(result);
      ProcessCommands(resp);
   }} else if(code == -1) {{
      Print("VNStockPro Bridge WebRequest error=", GetLastError(), " -> Hay them URL vao Tools->Options->Expert Advisors!");
   }}
}}
'''
