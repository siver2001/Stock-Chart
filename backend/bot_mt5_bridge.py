"""
Universal MetaTrader 5 (MT5) Bridge for Exness, ICMarkets, XM, Tickmill, Pepperstone...
Supports: Gold (XAUUSD), Silver (XAGUSD), and US Stocks CFDs (AAPL, NVDA, MSFT...).

Zero-Trust Architecture:
- User NEVER enters their Exness/MT5 password on the web!
- Instead, the web generates a revocable Bridge Token (stored as SHA-256 hash).
- The lightweight `.mq5` Expert Advisor running inside the user's Exness MT5 (or Exness Free VPS)
  polls `/api/bot/mt5/heartbeat` adaptively (120s open / 300s weekend / 5s burst when busy) to:
    1) Sync real MT5 Balance, Equity, Free Margin & Deposits/Withdrawals automatically
    2) Reconcile Ghost Positions (SL hit on Exness or manual close on Exness Trade phone app)
    3) Protect manual Exness trades & auto-restore missing server Stop Loss orders
    4) Execute queued OPEN / PARTIAL_CLOSE / UPDATE_SL / CLOSE / PANIC_CLOSE_ALL commands!
"""

from __future__ import annotations

import hashlib
import math
import re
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
    _fx_ccys = {"EUR", "GBP", "USD", "JPY", "CHF", "AUD", "NZD", "CAD", "SGD", "HKD", "NOK", "SEK", "CNH"}
    if (
        m in ("FOREX", "FOREX_CFD")
        or (len(s) == 6 and s.isalpha() and s[:3] in _fx_ccys and s[3:] in _fx_ccys and s[:3] != s[3:])
    ):
        return {
            "mt5_base": s,
            "contract_size": 100000.0,  # Standard Forex Lot = 100,000 base units
            "unit_label": s[:3] if len(s) == 6 else "unit",
            "lot_step": 0.01,
            "min_lot": 0.01,
            "max_lot": 50.0,
        }
    if m in ("US_STOCK", "US_STOCKS") or (
        not s.endswith("USDT")
        and len(s) <= 6
        and s.replace("-", "").replace(".", "").isalpha()
    ):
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


def get_mt5_conservative_leverage(market: str, strategy_leverage: float = 1.0) -> float:
    """
    Conservative broker margin leverage used ONLY for checking Exness real Free Margin
    (never alters strategy leverage cap or position sizing!):
    - Exness Gold/Silver real leverage is 1:200..1:2000 -> use conservative 1:20 (5% margin)
    - Exness US Stock CFD real leverage is 1:20 (5% margin) -> use conservative 1:5 (20% margin)
    Prevents artificial 50% margin choke when opening Slots #3-#5 on US Stocks or Pyramid on Gold!
    """
    m = str(market or "").upper().strip()
    base = max(1.0, float(strategy_leverage or 1.0))
    if m in ("GOLD", "FOREX", "FOREX_CFD", "EXNESS_CFD"):
        return max(base, 20.0)
    if m in ("US_STOCK", "US_STOCKS"):
        return max(base, 5.0)
    return base


def compute_mt5_lots(symbol: str, qty: float, market: str = "") -> Dict[str, Any]:
    """
    Converts strategy unit qty (ounces for Gold/Silver, shares for US Stocks) into exact
    Exness MT5 Standard Lots (rounded DOWN safely to 0.01 step so risk NEVER exceeds target!).
    """
    spec = get_mt5_contract_spec(symbol, market)
    cs = float(spec["contract_size"])
    step = float(spec["lot_step"])
    raw_lots = abs(float(qty or 0.0)) / max(cs, 1e-9)
    rounded = math.floor(raw_lots / step + 1e-9) * step
    lots = round(max(spec["min_lot"], min(spec["max_lot"], rounded)), 2) if raw_lots > 0 else 0.0
    if cs > 1.0 and lots > 0:
        hint = f"{lots:.2f} Lot Exness ({abs(float(qty)):,.1f} {spec['unit_label']})"
    else:
        hint = f"{abs(float(qty)):,.5f}"
    return {
        "mt5_symbol": spec["mt5_base"],
        "lots": lots,
        "raw_lots": round(raw_lots, 5),
        "rounded_lots": round(min(float(spec["max_lot"]), rounded), 2),
        "min_lot": float(spec["min_lot"]),
        "contract_size": cs,
        "unit_label": spec["unit_label"],
        "lot_hint": hint,
    }


def normalize_mt5_symbol(broker_symbol: str) -> str:
    """Normalizes broker-suffixed MT5 symbols (e.g. XAUUSDm, XAUUSDc, XAUUSD.raw, AAPLm, Vm, BRK.Bm, BAC) -> canonical symbol."""
    raw = str(broker_symbol or "").strip()
    # Preserve US share-class tickers (BRK-B, BRK-A, BF-B, incl. BRKB/BRKA/BFB) BEFORE splitting on '.' or '-'!
    m_sc = re.match(r"^(BRK|BF)[.\-]?(B|A)(?:[mcz]|[._][A-Za-z0-9]+)?$", raw, flags=re.IGNORECASE)
    if m_sc and not (m_sc.group(1).upper() == "BF" and m_sc.group(2).upper() == "A"):
        return f"{m_sc.group(1).upper()}-{m_sc.group(2).upper()}"
    for sep in (".", "_", "-"):
        if sep in raw:
            raw = raw.split(sep, 1)[0]
    # Strip lowercase Exness mini/cent/zero suffix BEFORE uppercasing so 'BAC' stays 'BAC' while 'Vm' -> 'V'!
    if len(raw) >= 2 and raw[-1] in ("m", "c", "z") and (raw[:-1].isupper() or raw[-2].isdigit()):
        raw = raw[:-1]
    s = raw.upper()
    if s.startswith("XAUUSD"):
        return "XAUUSD"
    if s.startswith("XAGUSD"):
        return "XAGUSD"
    # Fallback for uppercase suffixes ONLY when `s` itself is NOT already a valid known US stock ticker (e.g., BAC, IBM, MMM)!
    if len(s) >= 2 and s.endswith(("M", "C", "Z")) and s[:-1].isalpha():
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
                "BAC", "BA", "IBM", "MMM",
            }
        if s in known_stocks:
            return s
        if s[:-1] in known_stocks:
            return s[:-1]
    return s


# ---------------------------------------------------------------------------
# Market Session & Daily Rollover Spread-Spike Guard (Gold/Silver & US Stocks)
# ---------------------------------------------------------------------------

def _is_us_dst(dt_utc: datetime) -> bool:
    """Pure-stdlib US Daylight Saving Time check (2nd Sun in Mar 07:00 UTC -> 1st Sun in Nov 06:00 UTC)."""
    y = dt_utc.year
    # 2nd Sunday in March
    mar1_wd = datetime(y, 3, 1, tzinfo=timezone.utc).weekday()  # Mon=0 .. Sun=6
    dst_start_day = 8 + ((6 - mar1_wd) % 7)
    dst_start = datetime(y, 3, dst_start_day, 7, 0, tzinfo=timezone.utc)
    # 1st Sunday in November
    nov1_wd = datetime(y, 11, 1, tzinfo=timezone.utc).weekday()
    dst_end_day = 1 + ((6 - nov1_wd) % 7)
    dst_end = datetime(y, 11, dst_end_day, 6, 0, tzinfo=timezone.utc)
    return dst_start <= dt_utc < dst_end


def check_market_session_open(market: str, now_utc: datetime | None = None) -> Tuple[bool, str]:
    """
    DST-exact market session & daily rollover spread-spike guard (Gold/Silver & US Stocks):
    - Summer (EDT): NY close 21:00 UTC -> Fri close 20:55, Sun open 21:05, rollover 20:50-21:10 UTC
    - Winter (EST): NY close 22:00 UTC -> Fri close 21:55, Sun open 22:05, rollover 21:50-22:10 UTC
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
        ny_close_hour = 21 if _is_us_dst(dt) else 22
        is_metal = m in ("GOLD", "EXNESS_CFD")
        fri_close_min = (ny_close_hour - 1) * 60 + 55
        # Exness XAUUSD/XAGUSD daily maintenance break is ~1h (20:58-22:01 UTC EDT / 21:58-23:01 UTC EST)
        sun_open_min = (ny_close_hour + (1 if is_metal else 0)) * 60 + 5
        roll_start = (ny_close_hour - 1) * 60 + 50
        roll_end = (ny_close_hour + (1 if is_metal else 0)) * 60 + (5 if is_metal else 10)
        vn_open_str = ("05:05" if is_metal else "04:05") if ny_close_hour == 21 else ("06:05" if is_metal else "05:05")
        vn_roll_str = ("03:50–05:05" if is_metal else "03:50–04:10") if ny_close_hour == 21 else ("04:50–06:05" if is_metal else "04:50–05:10")
        if wd == 5:
            return False, "Thị trường Vàng/Bạc CFD đóng cửa cuối tuần (Thứ 7)."
        if wd == 4 and mins >= fri_close_min:
            return False, "Thị trường Vàng/Bạc CFD chuẩn bị đóng cửa cuối tuần (né gap cuối tuần)."
        if wd == 6 and mins < sun_open_min:
            return False, f"Thị trường Vàng/Bạc CFD chưa mở cửa đầu tuần (mở lúc {vn_open_str} Thứ 2 giờ VN)."
        if roll_start <= mins <= roll_end:
            return False, f"Đang trong khung nghỉ ngày / Rollover Exness ({vn_roll_str} VN) — tạm hoãn mở lệnh mới."
        return True, ""

    if m in ("US_STOCK", "US_STOCKS"):
        if wd in (5, 6):
            return False, "Thị trường Cổ phiếu Mỹ đóng cửa cuối tuần (Thứ 7 / Chủ Nhật)."
        # DST-exact Exness MT5 US Stock CFD trading window (2–3 min safety buffer inside Exness hours):
        # Summer EDT: Exness 13:40–19:45 UTC -> allow 13:42–19:42 UTC (20:42–02:42 giờ VN)
        # Winter EST: Exness 14:40–20:45 UTC -> allow 14:42–20:42 UTC (21:42–03:42 giờ VN)
        # Prevents firing NEXT_OPEN_MARKET orders at 20:30/21:30 UTC after Exness has already closed!
        is_dst = _is_us_dst(dt)
        open_min = (13 * 60 + 42) if is_dst else (14 * 60 + 42)
        close_min = (19 * 60 + 42) if is_dst else (20 * 60 + 42)
        vn_window = "20:42–02:42" if is_dst else "21:42–03:42"
        if mins < open_min or mins > close_min:
            return False, f"Ngoài khung giờ khớp lệnh Exness CP Mỹ ({vn_window} giờ VN) — đợi phiên mở để khớp chuẩn NEXT_OPEN_MARKET."
        return True, ""

    if m == "VN_STOCK":
        if wd in (5, 6):
            return False, "Thị trường chứng khoán Việt Nam đóng cửa cuối tuần."
        return True, ""

    return True, ""


# ---------------------------------------------------------------------------
# Ready-to-Compile MetaTrader 5 Expert Advisor (.mq5) Generator
# ---------------------------------------------------------------------------

_SAFE_BRIDGE_URL_RE = re.compile(
    r"^(?:https://[A-Za-z0-9._:-]{1,120}|http://(?:127\.0\.0\.1|localhost)(?::[0-9]{1,5})?)(/[A-Za-z0-9._/-]{1,80})?$"
)


def generate_mt5_ea_source(bridge_base_url: str, account_name: str = "Exness Gold & US Stocks") -> str:
    raw_url = (bridge_base_url or "").strip().rstrip("/")
    clean_url = (
        raw_url
        if _SAFE_BRIDGE_URL_RE.fullmatch(raw_url)
        else "https://stock-chart-c3m6.vercel.app/api/bot/mt5"
    )
    safe_name = re.sub(r'[\r\n"\\;{}/*]+', " ", str(account_name or "Exness MT5")).strip()[:80] or "Exness MT5"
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
#property version   "2.11"
#property strict

#include <Trade/Trade.mqh>

input string InpBridgeUrl    = "{clean_url}"; // Bridge Base URL
input string InpBridgeToken  = "";            // Paste your MT5 Bridge Token from Bot Workspace
input string InpSymbolSuffix = "";            // Optional suffix (leave empty for auto-detect: m / c / raw)
input int    InpPollSeconds  = 120;           // Heartbeat interval when market open (seconds; auto 300s weekend, 5s burst)
input long   InpMagicNumber  = 20260888;      // Unique Bot Magic Number (protects manual trades!)
input int    InpSlippagePts  = 35;            // Max Slippage (points)
input double InpMaxSpreadMult = 1.0;          // Spread-spike guard multiplier (1.0=default, >1=looser)

CTrade   g_trade;
datetime g_lastQuoteUpload = 0;
datetime g_lastBarUpload   = 0;
datetime g_lastHistPush    = 0;
string   g_lastHistKey     = "";
int      g_currentTimerSec = 0;
bool     g_lastHadCmds     = false;
datetime g_lastH4Bar[12];
datetime g_lastD1Bar[12];
string   g_barSlotSyms[12];
int      g_barSlotCount    = 0;
string   g_needHistKey     = "";
string   g_feedSyms[12];
int      g_feedSymCount    = 0;
string   g_seenCmdIds[32];
int      g_seenCmdCursor   = 0;

int FindOrAddBarSlot(string canon) {{
   for(int i = 0; i < g_barSlotCount; i++) {{
      if(g_barSlotSyms[i] == canon) return i;
   }}
   if(g_barSlotCount < 12) {{
      int idx = g_barSlotCount;
      g_barSlotSyms[idx] = canon;
      g_lastH4Bar[idx] = 0;
      g_lastD1Bar[idx] = 0;
      g_barSlotCount++;
      return idx;
   }}
   return -1;
}}

bool HasExecutedCmd(string cmdId) {{
   for(int i = 0; i < 32; i++) {{
      if(g_seenCmdIds[i] == cmdId) return true;
   }}
   return false;
}}

void MarkCmdExecuted(string cmdId) {{
   g_seenCmdIds[g_seenCmdCursor] = cmdId;
   g_seenCmdCursor = (g_seenCmdCursor + 1) % 32;
}}

int GetAdaptivePollSeconds() {{
   if(g_lastHadCmds || StringLen(g_needHistKey) > 0) return 5;
   MqlDateTime dt;
   TimeGMT(dt);
   bool isWeekend = (dt.day_of_week == 6) || (dt.day_of_week == 0 && dt.hour < 22) || (dt.day_of_week == 5 && dt.hour >= 22);
   if(isWeekend) return MathMax(300, InpPollSeconds);
   // Smart Candle-Close Fast-Poll Window (zero idle CPU hike!):
   // Poll every 30s ONLY during the 12-min window right after 4h candle closes (00/04/08/12/16/20 UTC :02..:14)
   // or US Market Open (13:42..13:54 EDT / 14:42..14:54 EST) when Cron dispatches new OPEN/CLOSE orders!
   bool is4hWindow = ((dt.hour % 4) == 0 && dt.min >= 2 && dt.min <= 14);
   bool isUsOpenWindow = ((dt.hour == 13 || dt.hour == 14) && dt.min >= 42 && dt.min <= 54);
   if(is4hWindow || isUsOpenWindow) return MathMin(30, MathMax(15, InpPollSeconds));
   return MathMax(30, InpPollSeconds);
}}

void ApplyAdaptiveTimer() {{
   int target = GetAdaptivePollSeconds();
   if(target != g_currentTimerSec) {{
      EventSetTimer(target);
      g_currentTimerSec = target;
   }}
}}

int OnInit() {{
   if(StringLen(InpBridgeToken) < 12) {{
      Alert("VNStockPro Bridge: Hay dan InpBridgeToken lay tu Bot Workspace!");
      return(INIT_PARAMETERS_INCORRECT);
   }}
   g_trade.SetExpertMagicNumber(InpMagicNumber);
   g_trade.SetDeviationInPoints(InpSlippagePts);
   ArrayInitialize(g_lastH4Bar, 0);
   ArrayInitialize(g_lastD1Bar, 0);
   g_barSlotCount = 0;
   g_lastHadCmds = false;
   g_currentTimerSec = 0;
   ApplyAdaptiveTimer();
   Print("VNStockPro Exness MT5 Bridge v2.11 STARTED (AutoFill + SmartWindow Poll + Relative SL/TP + Native CopyRates) -> ", InpBridgeUrl);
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
   StringReplace(s, "\\r", " ");
   StringReplace(s, "\\n", " ");
   return s;
}}

string ResolveBrokerSymbol(string canonical) {{
   string bases[3];
   int baseCount = 1;
   bases[0] = canonical;
   if(StringFind(canonical, "-") > 0) {{
      string dotVar = canonical;
      StringReplace(dotVar, "-", ".");
      string flatVar = canonical;
      StringReplace(flatVar, "-", "");
      bases[1] = dotVar;
      bases[2] = flatVar;
      baseCount = 3;
   }}
   if(StringLen(InpSymbolSuffix) > 0) {{
      for(int b = 0; b < baseCount; b++) {{
         string explicitSym = bases[b] + InpSymbolSuffix;
         if(SymbolSelect(explicitSym, true)) return explicitSym;
      }}
   }}
   string suffixes[6];
   suffixes[0] = "";
   suffixes[1] = "m";
   suffixes[2] = "c";
   suffixes[3] = ".raw";
   suffixes[4] = "z";
   suffixes[5] = "_i";
   for(int b = 0; b < baseCount; b++) {{
      for(int i = 0; i < 6; i++) {{
         string cand = bases[b] + suffixes[i];
         if(SymbolSelect(cand, true)) return cand;
      }}
   }}
   return canonical;
}}

string StripBrokerSuffix(string brokerSym) {{
   string s = brokerSym;
   // Preserve share-class tickers (BRK.B / BRK-B / BRKB / BF.B / BF-B / BFB) before splitting on '.'
   string up = s;
   StringToUpper(up);
   if(StringFind(up, "BRK.B") == 0 || StringFind(up, "BRK-B") == 0 || StringFind(up, "BRKB") == 0) return "BRK-B";
   if(StringFind(up, "BRK.A") == 0 || StringFind(up, "BRK-A") == 0 || StringFind(up, "BRKA") == 0) return "BRK-A";
   if(StringFind(up, "BF.B") == 0 || StringFind(up, "BF-B") == 0 || StringFind(up, "BFB") == 0) return "BF-B";
   int posDot = StringFind(s, ".");
   if(posDot > 0) s = StringSubstr(s, 0, posDot);
   int posUnd = StringFind(s, "_");
   if(posUnd > 0) s = StringSubstr(s, 0, posUnd);
   // Strip lowercase Exness suffix 'm' / 'c' / 'z' (e.g. AAPLm -> AAPL, Vm -> V, XAUUSDm -> XAUUSD) BEFORE uppercasing
   // so uppercase tickers ending in M/C like IBM or BAC stay intact!
   int n = StringLen(s);
   if(n >= 2) {{
      ushort lastCh = StringGetCharacter(s, n - 1);
      ushort prevCh = StringGetCharacter(s, n - 2);
      if((lastCh == 'm' || lastCh == 'c' || lastCh == 'z') && ((prevCh >= 'A' && prevCh <= 'Z') || (prevCh >= '0' && prevCh <= '9'))) {{
         s = StringSubstr(s, 0, n - 1);
      }}
   }}
   StringToUpper(s);
   if(StringFind(s, "XAUUSD") == 0) return "XAUUSD";
   if(StringFind(s, "XAGUSD") == 0) return "XAGUSD";
   return s;
}}

bool IsTransientTradeRetcode(uint rc) {{
   // NEVER retry Buy/Sell/PartialClose on CONNECTION/TIMEOUT (ambiguous server fill causes 2x-3x lot duplication!)
   return (
      rc == TRADE_RETCODE_REQUOTE
      || rc == TRADE_RETCODE_PRICE_CHANGED
      || rc == TRADE_RETCODE_PRICE_OFF
      || rc == TRADE_RETCODE_TOO_MANY_REQUESTS
   );
}}

double NormalizeLot(string sym, double rawLot) {{
   double minLot  = SymbolInfoDouble(sym, SYMBOL_VOLUME_MIN);
   double maxLot  = SymbolInfoDouble(sym, SYMBOL_VOLUME_MAX);
   double stepLot = SymbolInfoDouble(sym, SYMBOL_VOLUME_STEP);
   if(stepLot <= 0) stepLot = 0.01;
   double lots = MathFloor(rawLot / stepLot + 1e-9) * stepLot;
   if(minLot > 0.0 && lots < minLot) lots = minLot;
   if(maxLot > 0.0 && lots > maxLot) lots = maxLot;
   int lotDigits = (stepLot < 1.0) ? MathMax(1, (int)MathRound(-MathLog10(stepLot))) : 0;
   return NormalizeDouble(lots, lotDigits);
}}

double GetMinStopDistance(string sym, double bid, double ask) {{
   double pt = SymbolInfoDouble(sym, SYMBOL_POINT);
   double stopsPts = (double)SymbolInfoInteger(sym, SYMBOL_TRADE_STOPS_LEVEL) * pt;
   double spread = MathMax(0.0, ask - bid);
   double minGap = MathMax(stopsPts + pt * 5.0, spread * 1.5);
   return minGap;
}}

int PostJsonUtf8(string url, string headers, string body, int timeoutMs, string &respOut) {{
   char data[];
   int len = StringToCharArray(body, data, 0, WHOLE_ARRAY, CP_UTF8);
   if(len > 0) ArrayResize(data, len - 1); // Strip trailing NUL for clean HTTP Content-Length
   char result[];
   string resHeaders;
   int code = WebRequest("POST", url, headers, timeoutMs, data, result, resHeaders);
   if(code == 200) respOut = CharArrayToString(result, 0, WHOLE_ARRAY, CP_UTF8);
   else {{
      respOut = "";
      Print("VNStockPro Bridge HTTP error code=", code, " url=", url, " lastErr=", GetLastError());
   }}
   return code;
}}

void RegisterFeedSymbol(string canon) {{
   if(StringLen(canon) == 0) return;
   for(int i = 0; i < g_feedSymCount; i++) {{
      if(g_feedSyms[i] == canon) return;
   }}
   if(g_feedSymCount < 10) {{
      g_feedSyms[g_feedSymCount] = canon;
      g_feedSymCount++;
   }}
}}

string BuildPositionsJson() {{
   g_feedSymCount = 0;
   RegisterFeedSymbol("XAUUSD");
   RegisterFeedSymbol("XAGUSD");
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
      if(magic == InpMagicNumber) RegisterFeedSymbol(StripBrokerSuffix(sym));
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

string BuildQuotesJson() {{
   datetime nowGmt = TimeGMT();
   if(g_lastQuoteUpload > 0 && (nowGmt - g_lastQuoteUpload) < 180) return "[]";
   string arr = "[";
   bool first = true;
   for(int i = 0; i < g_feedSymCount; i++) {{
      string canon = g_feedSyms[i];
      string bsym = ResolveBrokerSymbol(canon);
      double bid = SymbolInfoDouble(bsym, SYMBOL_BID);
      double ask = SymbolInfoDouble(bsym, SYMBOL_ASK);
      if(bid <= 0 || ask <= 0 || ask < bid) continue;
      if(!first) arr += ",";
      first = false;
      arr += StringFormat(
         "{{\\"symbol\\":\\"%s\\",\\"broker_symbol\\":\\"%s\\",\\"bid\\":%.5f,\\"ask\\":%.5f}}",
         JsonEscape(canon), JsonEscape(bsym), bid, ask
      );
   }}
   arr += "]";
   if(!first) g_lastQuoteUpload = nowGmt;
   return arr;
}}

string PackRatesJson(string canon, string tfLabel, ENUM_TIMEFRAMES tf, int barCount) {{
   string bsym = ResolveBrokerSymbol(canon);
   MqlRates rates[];
   ArraySetAsSeries(rates, false); // Oldest -> Newest
   int copied = CopyRates(bsym, tf, 0, barCount, rates);
   if(copied < 2) return "";
   string rows = "[";
   for(int i = 0; i < copied; i++) {{
      if(i > 0) rows += ",";
      rows += StringFormat(
         "[%I64d,%.5f,%.5f,%.5f,%.5f,%.0f]",
         (long)rates[i].time, rates[i].open, rates[i].high, rates[i].low, rates[i].close, (double)rates[i].tick_volume
      );
   }}
   rows += "]";
   return StringFormat("{{\\"symbol\\":\\"%s\\",\\"timeframe\\":\\"%s\\",\\"rows\\":%s}}", JsonEscape(canon), tfLabel, rows);
}}

// Streams at most ONE (symbol, timeframe) batch per heartbeat so HTTP payload stays tiny!
string BuildBarsJson() {{
   // Priority 1: server requested initial history bootstrap via need_history (throttle same key 60s; distinct keys bootstrap in 10s steps!)
   datetime nowGmt = TimeGMT();
   bool histCooldown = (g_needHistKey == g_lastHistKey && g_lastHistPush > 0 && (nowGmt - g_lastHistPush) < 60);
   if(StringLen(g_needHistKey) > 0 && !histCooldown) {{
      int sep = StringFind(g_needHistKey, ":");
      if(sep > 0) {{
         string canon = StringSubstr(g_needHistKey, 0, sep);
         string tfStr = StringSubstr(g_needHistKey, sep + 1);
         ENUM_TIMEFRAMES tf = (tfStr == "1D") ? PERIOD_D1 : PERIOD_H4;
         int needCnt = (tfStr == "1D") ? 260 : 220;
         string pack = PackRatesJson(canon, tfStr, tf, needCnt);
         g_lastHistKey = g_needHistKey;
         g_needHistKey = "";
         g_lastHistPush = nowGmt;
         if(StringLen(pack) > 0) return "[" + pack + "]";
      }}
      g_needHistKey = "";
   }}

   // Priority 2: lightweight incremental update (4 latest bars) on new candle or every 15 min
   bool timeDue = (g_lastBarUpload == 0 || (nowGmt - g_lastBarUpload) >= 900);
   string out = "[";
   bool first = true;
   for(int i = 0; i < g_feedSymCount; i++) {{
      string canon = g_feedSyms[i];
      if(canon != "XAUUSD" && canon != "XAGUSD") continue; // Auto-stream Metals natively
      string bsym = ResolveBrokerSymbol(canon);
      int bSlot = FindOrAddBarSlot(canon);
      if(bSlot < 0) continue;
      datetime h4t = iTime(bsym, PERIOD_H4, 0);
      datetime d1t = iTime(bsym, PERIOD_D1, 0);
      if(h4t > 0 && (h4t != g_lastH4Bar[bSlot] || timeDue)) {{
         string p4 = PackRatesJson(canon, "4h", PERIOD_H4, 4);
         if(StringLen(p4) > 0) {{
            if(!first) out += ",";
            out += p4; first = false; g_lastH4Bar[bSlot] = h4t;
         }}
      }}
      if(d1t > 0 && (d1t != g_lastD1Bar[bSlot] || timeDue)) {{
         string pd = PackRatesJson(canon, "1D", PERIOD_D1, 4);
         if(StringLen(pd) > 0) {{
            if(!first) out += ",";
            out += pd; first = false; g_lastD1Bar[bSlot] = d1t;
         }}
      }}
   }}
   out += "]";
   if(!first) g_lastBarUpload = nowGmt;
   return out;
}}

string ExtractJsonString(string obj, string key) {{
   string pat = "\\"" + key + "\\":\\"";
   int pos = StringFind(obj, pat);
   if(pos < 0) return "";
   int i = pos + StringLen(pat);
   int n = StringLen(obj);
   string out = "";
   while(i < n) {{
      ushort ch = StringGetCharacter(obj, i);
      if(ch == '\\\\' && i + 1 < n) {{
         ushort nxt = StringGetCharacter(obj, i + 1);
         if(nxt == '"' || nxt == '\\\\' || nxt == '/') out += ShortToString(nxt);
         else if(nxt == 'n') out += "\\n";
         else if(nxt == 'r') out += "\\r";
         else if(nxt == 't') out += "\\t";
         else out += ShortToString(nxt);
         i += 2;
         continue;
      }}
      if(ch == '"') break;
      out += ShortToString(ch);
      i++;
   }}
   return out;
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

void ParseNeedHistory(string resp) {{
   int idx = StringFind(resp, "\\"need_history\\":[");
   if(idx < 0) return;
   int startQ = StringFind(resp, "\\"", idx + 15);
   int arrEnd = StringFind(resp, "]", idx + 15);
   if(startQ < 0 || arrEnd < 0 || startQ > arrEnd) return;
   int endQ = StringFind(resp, "\\"", startQ + 1);
   if(endQ > startQ && endQ < arrEnd) g_needHistKey = StringSubstr(resp, startQ + 1, endQ - startQ - 1);
}}

void SendAck(string cmdId, bool ok, double fillPx, double fillLots, double actualSl, double actualTp, string errMsg) {{
   string url = InpBridgeUrl + "/ack";
   string headers = "Content-Type: application/json\\r\\nX-MT5-Bridge-Token: " + InpBridgeToken + "\\r\\n";
   string body = StringFormat(
      "{{\\"command_id\\":\\"%s\\",\\"ok\\":%s,\\"fill_price\\":%.5f,\\"fill_lots\\":%.2f,\\"actual_sl\\":%.5f,\\"actual_tp\\":%.5f,\\"error\\":\\"%s\\"}}",
      JsonEscape(cmdId), (ok ? "true" : "false"), fillPx, fillLots, actualSl, actualTp, JsonEscape(errMsg)
   );
   string dummyResp;
   for(int ackTry = 0; ackTry < 3; ackTry++) {{
      int code = PostJsonUtf8(url, headers, body, 8000, dummyResp);
      if(code == 200) break;
      if(ackTry < 2) Sleep(500 * (ackTry + 1));
   }}
}}

void ExecuteCommandObject(string cmdObj) {{
   string cmdId   = ExtractJsonString(cmdObj, "id");
   string action  = ExtractJsonString(cmdObj, "action");
   string canon   = ExtractJsonString(cmdObj, "symbol");
   string side    = ExtractJsonString(cmdObj, "side");
   double lots    = ExtractJsonDouble(cmdObj, "lots");
   double slPrice = ExtractJsonDouble(cmdObj, "stop_loss");
   double tpPrice = ExtractJsonDouble(cmdObj, "take_profit");
   double slDist  = ExtractJsonDouble(cmdObj, "sl_dist");
   double tpDist  = ExtractJsonDouble(cmdObj, "tp_dist");
   if(StringLen(cmdId) == 0 || StringLen(action) == 0) return;
   // Strict local dedup for OPEN, PYRAMID_ADD & PARTIAL_CLOSE so HTTP retries NEVER double-execute!
   // NOTE: MarkCmdExecuted runs ONLY right before sending a live trade order (after quote & spread guards pass!)
   if((action == "OPEN" || action == "PYRAMID_ADD" || action == "PARTIAL_CLOSE") && HasExecutedCmd(cmdId)) return;

   string sym = ResolveBrokerSymbol(canon);
   int digits = (int)SymbolInfoInteger(sym, SYMBOL_DIGITS);
   double bid = SymbolInfoDouble(sym, SYMBOL_BID);
   double ask = SymbolInfoDouble(sym, SYMBOL_ASK);
   double minGap = GetMinStopDistance(sym, bid, ask);
   if(slPrice > 0) slPrice = NormalizeDouble(slPrice, digits);
   if(tpPrice > 0) tpPrice = NormalizeDouble(tpPrice, digits);

   bool ok = false;
   double fillPx = 0.0;
   double fillLots = 0.0;
   double outSl = 0.0;
   double outTp = 0.0;
   string err = "";

   if(action == "OPEN" || action == "PYRAMID_ADD") {{
      // Abort safely if live Bid/Ask quote is missing (retry up to 3x for freshly subscribed Exness US stock CFDs!)
      for(int qTry = 0; qTry < 3 && (bid <= 0.0 || ask <= 0.0 || ask < bid); qTry++) {{
         Sleep(300);
         bid = SymbolInfoDouble(sym, SYMBOL_BID);
         ask = SymbolInfoDouble(sym, SYMBOL_ASK);
         minGap = GetMinStopDistance(sym, bid, ask);
      }}
      if(bid <= 0.0 || ask <= 0.0 || ask < bid) {{
         SendAck(cmdId, false, 0.0, 0.0, 0.0, 0.0, "Missing/invalid live Bid/Ask quote for " + sym);
         return;
      }}
      // Real-time Spread-Spike Guard (blocks abnormal CPI/NFP/FOMC or thin-liquidity spreads!)
      if(bid > 0 && ask >= bid) {{
         double spread = ask - bid;
         double mid = (ask + bid) * 0.5;
         double maxRatio = 0.0030; // US Stocks CFD default: 30 bps
         if(StringFind(canon, "XAUUSD") == 0) maxRatio = 0.0012;      // Gold: 12 bps (~$4.3/oz)
         else if(StringFind(canon, "XAGUSD") == 0) maxRatio = 0.0020; // Silver: 20 bps
         maxRatio *= MathMax(0.25, InpMaxSpreadMult);
         if((mid > 0 && (spread / mid) > maxRatio) || (slDist > 0 && spread > slDist * 0.18 * MathMax(0.25, InpMaxSpreadMult))) {{
            err = StringFormat("Spread-Spike Guard blocked %s: spread=%.5f (%.2f bps) too wide vs limit/SL!", action, spread, (mid > 0 ? spread / mid * 10000.0 : 0.0));
            SendAck(cmdId, false, 0.0, 0.0, 0.0, 0.0, err);
            return;
         }}
      }}
      // Orphan-Pyramid Guard: NEVER fire PYRAMID_ADD if base ticket was already stopped out / closed!
      if(action == "PYRAMID_ADD") {{
         bool hasBase = false;
         long wantType = (side == "LONG") ? POSITION_TYPE_BUY : POSITION_TYPE_SELL;
         for(int b = PositionsTotal() - 1; b >= 0; b--) {{
            ulong btk = PositionGetTicket(b);
            if(btk == 0) continue;
            if(PositionGetString(POSITION_SYMBOL) == sym && PositionGetInteger(POSITION_MAGIC) == InpMagicNumber && PositionGetInteger(POSITION_TYPE) == wantType) {{
               hasBase = true;
               break;
            }}
         }}
         if(!hasBase) {{
            SendAck(cmdId, false, 0.0, 0.0, 0.0, 0.0, "Base position already closed; refused orphan PYRAMID_ADD");
            return;
         }}
      }}
      // Anchor SL/TP directly to real Exness Bid/Ask using relative sl_dist/tp_dist (eliminates GC=F vs Spot gap!)
      if(side == "LONG" && ask > 0) {{
         if(slDist > 0) slPrice = ask - MathMax(slDist, minGap);
         if(slPrice > 0 && slPrice >= bid - minGap) slPrice = bid - minGap;
         if(tpDist > 0) tpPrice = ask + MathMax(tpDist, minGap);
         if(tpPrice > 0 && tpPrice <= ask + minGap) tpPrice = ask + minGap;
      }} else if(side == "SHORT" && bid > 0) {{
         if(slDist > 0) slPrice = bid + MathMax(slDist, minGap);
         if(slPrice > 0 && slPrice <= ask + minGap) slPrice = ask + minGap;
         if(tpDist > 0) tpPrice = bid - MathMax(tpDist, minGap);
         if(tpPrice > 0 && tpPrice >= bid - minGap) tpPrice = bid - minGap;
      }}
      if(slPrice > 0) slPrice = NormalizeDouble(slPrice, digits);
      if(tpPrice > 0) tpPrice = NormalizeDouble(tpPrice, digits);
      // Never open a PYRAMID_ADD ticket with a looser SL than an already-protected base ticket (still clamped by minGap)!
      if(action == "PYRAMID_ADD" && slPrice > 0) {{
         long wantPyrType = (side == "LONG") ? POSITION_TYPE_BUY : POSITION_TYPE_SELL;
         for(int p0 = PositionsTotal() - 1; p0 >= 0; p0--) {{
            ulong tk0 = PositionGetTicket(p0);
            if(tk0 == 0) continue;
            if(PositionGetString(POSITION_SYMBOL) == sym && PositionGetInteger(POSITION_MAGIC) == InpMagicNumber && PositionGetInteger(POSITION_TYPE) == wantPyrType) {{
               double curSl0 = PositionGetDouble(POSITION_SL);
               if(curSl0 > 0.0 && ((side == "LONG" && curSl0 > slPrice) || (side == "SHORT" && curSl0 < slPrice))) slPrice = curSl0;
            }}
         }}
         if(side == "LONG" && bid > 0 && slPrice >= bid - minGap) slPrice = bid - minGap;
         if(side == "SHORT" && ask > 0 && slPrice <= ask + minGap) slPrice = ask + minGap;
         slPrice = NormalizeDouble(slPrice, digits);
      }}
      double vol = NormalizeLot(sym, lots);
      double pyrFloorSl = slPrice;
      string cmt = (action == "PYRAMID_ADD") ? "VNStockProBot_PYR" : "VNStockProBot";
      // Auto-select Exness broker filling mode per symbol (avoids retcode 10030 Unsupported filling mode on US Stocks/Raw/Zero!)
      g_trade.SetTypeFillingBySymbol(sym);
      MarkCmdExecuted(cmdId);
      for(int attempt = 0; attempt < 3; attempt++) {{
         if(attempt > 0) {{
            Sleep(350);
            bid = SymbolInfoDouble(sym, SYMBOL_BID);
            ask = SymbolInfoDouble(sym, SYMBOL_ASK);
            minGap = GetMinStopDistance(sym, bid, ask);
            if(side == "LONG" && ask > 0) {{
               if(slDist > 0) {{
                  slPrice = NormalizeDouble(MathMin(ask - MathMax(slDist, minGap), bid - minGap), digits);
                  if(action == "PYRAMID_ADD" && pyrFloorSl > 0 && pyrFloorSl < bid - minGap) slPrice = MathMax(slPrice, pyrFloorSl);
               }} else if(slPrice > 0 && bid > 0 && slPrice >= bid - minGap) {{
                  slPrice = NormalizeDouble(bid - minGap, digits);
               }}
               if(tpDist > 0) tpPrice = NormalizeDouble(MathMax(ask + MathMax(tpDist, minGap), ask + minGap), digits);
            }} else if(side == "SHORT" && bid > 0) {{
               if(slDist > 0) {{
                  slPrice = NormalizeDouble(MathMax(bid + MathMax(slDist, minGap), ask + minGap), digits);
                  if(action == "PYRAMID_ADD" && pyrFloorSl > 0 && pyrFloorSl > ask + minGap) slPrice = MathMin(slPrice, pyrFloorSl);
               }} else if(slPrice > 0 && ask > 0 && slPrice <= ask + minGap) {{
                  slPrice = NormalizeDouble(ask + minGap, digits);
               }}
               if(tpDist > 0) tpPrice = NormalizeDouble(MathMin(bid - MathMax(tpDist, minGap), bid - minGap), digits);
            }}
         }}
         if(side == "LONG") ok = g_trade.Buy(vol, sym, 0.0, slPrice, tpPrice, cmt);
         else if(side == "SHORT") ok = g_trade.Sell(vol, sym, 0.0, slPrice, tpPrice, cmt);
         else {{ err = "Invalid order side: " + side; ok = false; break; }}
         if(ok || !IsTransientTradeRetcode(g_trade.ResultRetcode())) break;
      }}
      fillPx = g_trade.ResultPrice();
      if(ok && fillPx <= 0.0) fillPx = (side == "LONG") ? ask : bid;
      fillLots = g_trade.ResultVolume();
      if(ok && fillLots <= 0.0) fillLots = vol;
      outSl = slPrice;
      outTp = tpPrice;
      if(!ok) err = StringFormat("%s [retcode=%u]", g_trade.ResultRetcodeDescription(), g_trade.ResultRetcode());
      // For PYRAMID_ADD, unify protective SL across ALL bot tickets on this symbol (NEVER lower an existing SL!)
      if(ok && action == "PYRAMID_ADD" && slPrice > 0) {{
         for(int j = PositionsTotal() - 1; j >= 0; j--) {{
            ulong tk2 = PositionGetTicket(j);
            if(tk2 == 0) continue;
            if(PositionGetString(POSITION_SYMBOL) == sym && PositionGetInteger(POSITION_MAGIC) == InpMagicNumber) {{
               double curSl2 = PositionGetDouble(POSITION_SL);
               double curTp2 = PositionGetDouble(POSITION_TP);
               bool improve = (curSl2 <= 0.0) || (side == "LONG" && slPrice > curSl2) || (side == "SHORT" && slPrice < curSl2);
               if(improve) {{
                  for(int mTry = 0; mTry < 3; mTry++) {{
                     if(g_trade.PositionModify(tk2, slPrice, curTp2) || !IsTransientTradeRetcode(g_trade.ResultRetcode())) break;
                     Sleep(300);
                  }}
               }}
            }}
         }}
      }}
   }}
   else if(action == "PARTIAL_CLOSE") {{
      bool found = false;
      double remainingClose = NormalizeLot(sym, lots);
      double totalFillVol = 0.0;
      double totalFillVal = 0.0;
      double lastOutSl = 0.0;
      bool anyOk = false;
      for(int i = PositionsTotal() - 1; i >= 0; i--) {{
         ulong tk = PositionGetTicket(i);
         if(tk == 0) continue;
         if(PositionGetString(POSITION_SYMBOL) == sym && PositionGetInteger(POSITION_MAGIC) == InpMagicNumber) {{
            if(!found) {{
               found = true;
               MarkCmdExecuted(cmdId);
            }}
            double curVol = PositionGetDouble(POSITION_VOLUME);
            double curSl = PositionGetDouble(POSITION_SL);
            double curTp = PositionGetDouble(POSITION_TP);
            double minLot = SymbolInfoDouble(sym, SYMBOL_VOLUME_MIN);
            double closeVol = (remainingClose > 0.0) ? MathMin(remainingClose, curVol) : 0.0;
            long ptype = PositionGetInteger(POSITION_TYPE);
            double tkSl = slPrice;
            if(tkSl > 0 && bid > 0 && ask > 0) {{
               if(ptype == POSITION_TYPE_BUY && tkSl >= bid - minGap) tkSl = NormalizeDouble(bid - minGap, digits);
               if(ptype == POSITION_TYPE_SELL && tkSl <= ask + minGap) tkSl = NormalizeDouble(ask + minGap, digits);
            }}
            bool slImproves = (tkSl > 0.0) && ((curSl <= 0.0) || (ptype == POSITION_TYPE_BUY && tkSl > curSl) || (ptype == POSITION_TYPE_SELL && tkSl < curSl));
            if(closeVol <= 0.0 || closeVol >= curVol - 0.0001 || (curVol - closeVol) < minLot - 0.0001) {{
               bool modOnlyOk = true;
               if(slImproves) {{
                  for(int ptTry = 0; ptTry < 3; ptTry++) {{
                     modOnlyOk = g_trade.PositionModify(tk, tkSl, curTp);
                     if(modOnlyOk || g_trade.ResultRetcode() == 10025) {{ modOnlyOk = true; break; }}
                     if(!IsTransientTradeRetcode(g_trade.ResultRetcode())) break;
                     Sleep(300);
                  }}
                  lastOutSl = modOnlyOk ? tkSl : curSl;
               }} else {{ lastOutSl = curSl; }}
               if(modOnlyOk) anyOk = true;
               else if(StringLen(err) == 0) err = StringFormat("%s [retcode=%u]", g_trade.ResultRetcodeDescription(), g_trade.ResultRetcode());
               if(remainingClose <= 0.0) continue;
            }} else {{
               bool pcOk = false;
               g_trade.SetTypeFillingBySymbol(sym);
               for(int pcTry = 0; pcTry < 3; pcTry++) {{
                  pcOk = g_trade.PositionClosePartial(tk, closeVol);
                  if(pcOk || !IsTransientTradeRetcode(g_trade.ResultRetcode())) break;
                  Sleep(350);
               }}
               double rPx = g_trade.ResultPrice();
               double rVol = g_trade.ResultVolume();
               double filledNow = (pcOk && rVol > 0.0) ? rVol : (pcOk ? closeVol : 0.0);
               if(pcOk) {{
                  anyOk = true;
                  totalFillVol += filledNow;
                  if(rPx > 0.0 && filledNow > 0.0) totalFillVal += rPx * filledNow;
                  remainingClose = MathMax(0.0, remainingClose - filledNow);
                  if(slImproves) {{
                     bool modOk = false;
                     for(int pmTry = 0; pmTry < 3; pmTry++) {{
                        modOk = g_trade.PositionModify(tk, tkSl, curTp);
                        if(modOk || g_trade.ResultRetcode() == 10025) {{ modOk = true; break; }}
                        if(!IsTransientTradeRetcode(g_trade.ResultRetcode())) break;
                        Sleep(300);
                     }}
                     lastOutSl = modOk ? tkSl : curSl;
                  }} else {{
                     lastOutSl = curSl;
                  }}
               }} else {{
                  lastOutSl = curSl;
                  if(StringLen(err) == 0) err = StringFormat("%s [retcode=%u]", g_trade.ResultRetcodeDescription(), g_trade.ResultRetcode());
               }}
            }}
         }}
      }}
      if(!found) {{ ok = false; err = "Position not found for PARTIAL_CLOSE"; }}
      else {{
         ok = anyOk;
         fillLots = totalFillVol;
         fillPx = (totalFillVol > 0.0 && totalFillVal > 0.0) ? (totalFillVal / totalFillVol) : 0.0;
         outSl = lastOutSl;
      }}
   }}
   else if(action == "UPDATE_SL") {{
      // Never accept zero/negative SL (on SHORT positions, worse=false would strip existing SL!)
      if(slPrice <= 0.0) {{
         SendAck(cmdId, false, 0.0, 0.0, 0.0, 0.0, "Refused UPDATE_SL with slPrice <= 0");
         return;
      }}
      // Update SL across ALL bot tickets on this symbol (supports risk-free Pyramiding!)
      // Monotonic guard: NEVER loosen an existing protective SL & accept no-op retcode 10025!
      bool anyFound = false;
      bool allOk = true;
      double pt = SymbolInfoDouble(sym, SYMBOL_POINT);
      for(int i = PositionsTotal() - 1; i >= 0; i--) {{
         ulong tk = PositionGetTicket(i);
         if(tk == 0) continue;
         if(PositionGetString(POSITION_SYMBOL) == sym && PositionGetInteger(POSITION_MAGIC) == InpMagicNumber) {{
            anyFound = true;
            double curSl = PositionGetDouble(POSITION_SL);
            double curTp = PositionGetDouble(POSITION_TP);
            long ptype = PositionGetInteger(POSITION_TYPE);
            double tkSl = slPrice;
            if(tkSl > 0 && bid > 0 && ask > 0) {{
               if(ptype == POSITION_TYPE_BUY && tkSl >= bid - minGap) tkSl = NormalizeDouble(bid - minGap, digits);
               if(ptype == POSITION_TYPE_SELL && tkSl <= ask + minGap) tkSl = NormalizeDouble(ask + minGap, digits);
            }}
            bool worse = (curSl > 0.0) && ((ptype == POSITION_TYPE_BUY && tkSl < curSl) || (ptype == POSITION_TYPE_SELL && tkSl > curSl));
            bool sameSl = (curSl > 0.0) && (MathAbs(tkSl - curSl) < MathMax(pt * 2.0, 1e-6));
            if(worse || sameSl) {{
               outSl = curSl;
               outTp = curTp;
               continue;
            }}
            bool modOk = false;
            for(int slTry = 0; slTry < 3; slTry++) {{
               modOk = g_trade.PositionModify(tk, tkSl, curTp);
               if(modOk || g_trade.ResultRetcode() == 10025) {{ modOk = true; break; }}
               if(!IsTransientTradeRetcode(g_trade.ResultRetcode())) break;
               Sleep(300);
            }}
            if(modOk) {{ outSl = tkSl; outTp = curTp; }}
            else {{
               allOk = false;
               if(StringLen(err) == 0) err = StringFormat("%s [retcode=%u]", g_trade.ResultRetcodeDescription(), g_trade.ResultRetcode());
            }}
         }}
      }}
      if(!anyFound) {{ ok = true; err = "Already closed on MT5"; }}
      else ok = allOk;
   }}
   else if(action == "CLOSE") {{
      // Close ALL bot tickets on this symbol (base + pyramid tickets!) with transient requote retry & VWAP fill price!
      bool anyFound = false;
      bool allOk = true;
      double clsVolSum = 0.0;
      double clsValSum = 0.0;
      for(int i = PositionsTotal() - 1; i >= 0; i--) {{
         ulong tk = PositionGetTicket(i);
         if(tk == 0) continue;
         if(PositionGetString(POSITION_SYMBOL) == sym && PositionGetInteger(POSITION_MAGIC) == InpMagicNumber) {{
            anyFound = true;
            double tkVol = PositionGetDouble(POSITION_VOLUME);
            bool clsOk = false;
            g_trade.SetTypeFillingBySymbol(sym);
            for(int clTry = 0; clTry < 3; clTry++) {{
               clsOk = g_trade.PositionClose(tk);
               if(clsOk || !IsTransientTradeRetcode(g_trade.ResultRetcode())) break;
               Sleep(350);
            }}
            if(!clsOk) {{ allOk = false; err = StringFormat("%s [retcode=%u]", g_trade.ResultRetcodeDescription(), g_trade.ResultRetcode()); }}
            else {{
               double cPx = g_trade.ResultPrice();
               double cVol = g_trade.ResultVolume();
               if(cVol <= 0.0) cVol = tkVol;
               if(cPx > 0.0 && cVol > 0.0) {{
                  clsVolSum += cVol;
                  clsValSum += cPx * cVol;
               }}
            }}
         }}
      }}
      if(!anyFound) {{ ok = true; err = "Already closed on MT5"; }}
      else {{
         ok = allOk;
         fillLots = clsVolSum;
         fillPx = (clsVolSum > 0.0 && clsValSum > 0.0) ? (clsValSum / clsVolSum) : 0.0;
      }}
   }}
   else if(action == "PANIC_CLOSE_ALL") {{
      ok = true;
      for(int i = PositionsTotal() - 1; i >= 0; i--) {{
         ulong tk = PositionGetTicket(i);
         if(tk == 0) continue;
         if(PositionGetInteger(POSITION_MAGIC) == InpMagicNumber) {{
            string tkSym = PositionGetString(POSITION_SYMBOL);
            if(StringLen(tkSym) > 0) g_trade.SetTypeFillingBySymbol(tkSym);
            bool pOk = false;
            for(int pnTry = 0; pnTry < 3; pnTry++) {{
               pOk = g_trade.PositionClose(tk);
               if(pOk || !IsTransientTradeRetcode(g_trade.ResultRetcode())) break;
               Sleep(350);
            }}
            if(!pOk) {{ ok = false; if(StringLen(err) == 0) err = StringFormat("%s [retcode=%u]", g_trade.ResultRetcodeDescription(), g_trade.ResultRetcode()); }}
         }}
      }}
   }}

   SendAck(cmdId, ok, fillPx, fillLots, outSl, outTp, err);
}}

void ProcessCommands(string resp) {{
   g_lastHadCmds = false;
   int startArr = StringFind(resp, "\\"commands\\":[");
   if(startArr < 0) return;
   int n = StringLen(resp);
   int cursor = startArr + 12;
   bool inStr = false;
   bool esc = false;
   int depth = 0;
   int objStart = -1;
   while(cursor < n) {{
      ushort ch = StringGetCharacter(resp, cursor);
      if(inStr) {{
         if(esc) esc = false;
         else if(ch == '\\\\') esc = true;
         else if(ch == '"') inStr = false;
      }} else {{
         if(ch == '"') inStr = true;
         else if(ch == '{{') {{
            if(depth == 0) objStart = cursor;
            depth++;
         }} else if(ch == '}}') {{
            if(depth > 0) depth--;
            if(depth == 0 && objStart >= 0) {{
               string cmdObj = StringSubstr(resp, objStart, cursor - objStart + 1);
               g_lastHadCmds = true;
               ExecuteCommandObject(cmdObj);
               objStart = -1;
            }}
         }} else if(ch == ']' && depth == 0) {{
            break;
         }}
      }}
      cursor++;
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
   long srvOffsetSec = (long)(MathRound((double)(TimeTradeServer() - TimeGMT()) / 900.0) * 900.0);
   string posJson = BuildPositionsJson();
   string quotesJson = BuildQuotesJson();
   string barsJson = BuildBarsJson();

   string body = StringFormat(
      "{{\\"broker\\":\\"%s\\",\\"login\\":%I64d,\\"is_demo\\":%s,\\"balance\\":%.2f,\\"equity\\":%.2f,\\"free_margin\\":%.2f,\\"profit\\":%.2f,\\"server_time_offset_sec\\":%I64d,\\"positions\\":%s,\\"quotes\\":%s,\\"bars\\":%s}}",
      broker, login, (isDemo ? "true" : "false"), bal, eq, freeM, prof, srvOffsetSec, posJson, quotesJson, barsJson
   );

   string resp;
   int code = PostJsonUtf8(url, headers, body, 12000, resp);
   if(code == 200) {{
      ParseNeedHistory(resp);
      ProcessCommands(resp);
      ApplyAdaptiveTimer();
   }} else if(code == -1) {{
      g_lastHadCmds = false;
      ApplyAdaptiveTimer();
      Print("VNStockPro Bridge WebRequest error=", GetLastError(), " -> Hay them URL vao Tools->Options->Expert Advisors!");
   }} else {{
      g_lastHadCmds = false;
      ApplyAdaptiveTimer();
   }}
}}
'''
