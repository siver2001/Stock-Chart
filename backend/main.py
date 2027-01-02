"""
FastAPI Backend for VN Stock KLineChart Pro + Backtest Engine
Run: uvicorn main:app --reload --port 8000
"""

from contextlib import asynccontextmanager
import logging
import os
import re
from typing import Optional, List
logger = logging.getLogger(__name__)
from concurrent.futures import ThreadPoolExecutor
from fastapi import FastAPI, APIRouter, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from pydantic import BaseModel, ConfigDict, Field
import math

from data_provider import search_symbols, fetch_ohlcv, fetch_live_quotes
from backtester import BacktestConfig, run_backtest
from screener import run_signal_screener, rank_strategies_for_symbol, get_vni_regime_data
from bot_router import bot_router
from bot_scheduler import start_bot_scheduler
from bot_storage import VaultOccConflictError

_IS_PROD = (
    os.environ.get("VERCEL") == "1"
    or os.environ.get("ENV", "").strip().lower() == "production"
)
_ENABLE_DOCS = (not _IS_PROD) or os.environ.get("ENABLE_API_DOCS", "").strip() == "1"


def _build_allowed_origins() -> List[str]:
    origins = {
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    }
    raw_extra = (os.environ.get("ALLOWED_ORIGINS") or "").strip()
    for item in raw_extra.split(","):
        cleaned = item.strip().rstrip("/")
        if cleaned and cleaned != "*":
            origins.add(cleaned)
    for env_key in ("VERCEL_URL", "VERCEL_PROJECT_PRODUCTION_URL"):
        host = (os.environ.get(env_key) or "").strip().strip("/")
        if host:
            if not host.startswith(("http://", "https://")):
                host = f"https://{host}"
            origins.add(host)
    return sorted(origins)


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    start_bot_scheduler()
    yield


app = FastAPI(
    title="VN Stock KLineChart Pro API",
    version="2.1.0",
    description="Vietnam & Global OHLCV Datafeed + 70 TradingView Indicators + Pro Screener + Accurate Backtest Engine",
    docs_url="/docs" if _ENABLE_DOCS else None,
    redoc_url="/redoc" if _ENABLE_DOCS else None,
    openapi_url="/openapi.json" if _ENABLE_DOCS else None,
    lifespan=_lifespan,
)

app.add_middleware(GZipMiddleware, minimum_size=1000)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_build_allowed_origins(),
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-MT5-Bridge-Token", "X-Bot-Cron-Secret"],
)


@app.middleware("http")
async def _security_headers_middleware(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "").lower()
    if proto == "https" or _IS_PROD:
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    path = request.url.path or ""
    if path.startswith("/api/bot") or path.startswith("/bot/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
        response.headers["Pragma"] = "no-cache"
    return response

@app.exception_handler(VaultOccConflictError)
async def _vault_occ_conflict_handler(request: Request, exc: VaultOccConflictError):
    return JSONResponse(
        status_code=409,
        content={
            "detail": "Xung đột đồng bộ Cloud Vault tạm thời, vui lòng thử lại sau vài giây.",
            "retryable": True,
        },
    )


def _sanitize_json_value(obj):
    if isinstance(obj, float):
        return str(obj) if not math.isfinite(obj) else obj
    if isinstance(obj, dict):
        return {k: _sanitize_json_value(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_sanitize_json_value(v) for v in obj]
    return obj


@app.exception_handler(RequestValidationError)
async def _safe_validation_exception_handler(request: Request, exc: RequestValidationError):
    # Prevent FastAPI's default handler from crashing with HTTP 500 when echoing Infinity/NaN inputs!
    safe_errors = _sanitize_json_value(jsonable_encoder(exc.errors()))
    return JSONResponse(status_code=422, content={"detail": safe_errors})


router = APIRouter()

_VALID_SYMBOL_RE = re.compile(r"^[A-Za-z0-9._^=:/-]{1,36}$")


def _clean_symbol_param(raw: str, default: str = "VNINDEX") -> str:
    s = (raw if isinstance(raw, str) else getattr(raw, "default", default)).strip()
    if not s:
        s = default
    if ".." in s or not _VALID_SYMBOL_RE.fullmatch(s):
        raise HTTPException(status_code=400, detail="Mã chứng khoán không hợp lệ.")
    return s


class BacktestRequest(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    symbol: str = Field(default="MWG", description="Mã cổ phiếu VN (VD: MWG, FPT, VCB)")
    start_date: str = Field(default="2023-01-01")
    end_date: str = Field(default="2026-11-01")
    interval: str = Field(default="1D")

    initial_capital: float = Field(default=100_000_000.0, gt=0)
    buy_fee_rate: float = Field(default=0.0015, ge=0, le=0.05)
    sell_fee_rate: float = Field(default=0.0015, ge=0, le=0.05)
    sell_tax_rate: float = Field(default=0.0010, ge=0, le=0.05)
    slippage_rate: float = Field(default=0.0010, ge=0, le=0.05)
    enforce_t_plus_2: bool = Field(default=True)
    execution_mode: str = Field(default="next_open")

    macd_fast: int = Field(default=12, ge=2)
    macd_slow: int = Field(default=26, ge=3)
    macd_signal: int = Field(default=9, ge=2)
    macd_mtf: Optional[str] = Field(default=None)
    adx_length: int = Field(default=14, ge=2)
    adx_threshold: float = Field(default=20.0, ge=0)
    ww_trend_len: int = Field(default=2, ge=1)
    st_period: int = Field(default=10, ge=1)
    st_mult: float = Field(default=3.0, ge=0.5)
    sqz_length: int = Field(default=20, ge=5)
    wt_chlen: int = Field(default=10, ge=2)
    wt_avglen: int = Field(default=21, ge=2)

    use_macd: bool = Field(default=True)
    use_adx: bool = Field(default=True)
    use_weis_wave: bool = Field(default=True)
    use_supertrend: bool = Field(default=False)
    use_squeeze: bool = Field(default=False)
    use_wavetrend: bool = Field(default=False)
    extra_indicators: List[str] = Field(default_factory=list, max_length=30)
    combine_mode: str = Field(default="AND")
    exit_mode: str = Field(default="macd_or_di")

    stop_loss_pct: float = Field(default=0.05, ge=0, le=0.5)
    take_profit_pct: float = Field(default=0.0, ge=0, le=5.0)
    trailing_stop_pct: float = Field(default=0.08, ge=0, le=0.5)
    sl_on_close: bool = Field(default=True)
    use_ma100_filter: bool = Field(default=False)
    use_golden_cross: bool = Field(default=False)
    use_vni_regime: bool = Field(default=False)
    core5_gate_window: int = Field(default=0, ge=0, le=60)
    trade_direction: str = Field(default="LONG")
    htf_trend_filter: Optional[str] = Field(default=None)
    atr_sl_mult: float = Field(default=0.0, ge=0.0, le=10.0)
    atr_tp_mult: float = Field(default=0.0, ge=0.0, le=20.0)
    leverage: float = Field(default=1.0, ge=1.0, le=10.0)
    funding_rate_8h: float = Field(default=0.0, ge=0.0, le=0.01)


@router.get("/health")
def health():
    return {"status": "ok", "service": "vn-stock-klinechart-pro"}


@router.get("/market/regime")
def get_market_regime(response: Response):
    """Returns live VN-Index Market Regime traffic light (VNINDEX vs MA50 / MA100)."""
    response.headers["Cache-Control"] = "public, max-age=60, s-maxage=120, stale-while-revalidate=300"
    _, status = get_vni_regime_data()
    return status


@router.get("/symbols")
def get_symbols(
    response: Response,
    q: str = Query(default="", description="Search ticker or company name"),
    category: str = Query(default="", description="Market category filter"),
):
    """Returns multi-market symbol list matching TradingView Symbol Search."""
    response.headers["Cache-Control"] = "public, max-age=300, s-maxage=3600, stale-while-revalidate=86400"
    query_val = q if isinstance(q, str) else getattr(q, "default", "")
    cat_val = category if isinstance(category, str) else getattr(category, "default", "")
    return search_symbols(query_val, cat_val)


@router.get("/history")
def get_history(
    response: Response,
    symbol: str = Query(default="VNINDEX"),
    interval: str = Query(default="1D"),
    from_time: Optional[int] = Query(default=None, alias="from"),
    to_time: Optional[int] = Query(default=None, alias="to"),
):
    """
    Returns historical OHLCV data array in KLineData format:
    [{ "timestamp": 1728432000000, "open": ..., "high": ..., "low": ..., "close": ..., "volume": ... }]
    """
    try:
        from datetime import datetime, timezone
        sym_str = _clean_symbol_param(symbol, "VNINDEX")
        int_str = interval if isinstance(interval, str) else getattr(interval, "default", "1D")
        is_dwm = int_str.upper() in ("1D", "D", "2D", "3D", "1W", "W", "1M")
        response.headers["Cache-Control"] = (
            "public, max-age=5, s-maxage=5, stale-while-revalidate=15"
            if is_dwm
            else "public, max-age=2, s-maxage=2, stale-while-revalidate=5"
        )
        f_val = from_time if isinstance(from_time, (int, float)) else getattr(from_time, "default", None)
        t_val = to_time if isinstance(to_time, (int, float)) else getattr(to_time, "default", None)

        start_date = None
        end_date = None
        f_ms = None
        t_ms = None
        if f_val is not None:
            sec = f_val / 1000.0 if f_val > 10_000_000_000 else float(f_val)
            f_ms = int(round(sec * 1000.0))
            start_date = datetime.fromtimestamp(sec, tz=timezone.utc).strftime("%Y-%m-%d")
        if t_val is not None:
            sec = t_val / 1000.0 if t_val > 10_000_000_000 else float(t_val)
            t_ms = int(round(sec * 1000.0))
            end_date = datetime.fromtimestamp(sec, tz=timezone.utc).strftime("%Y-%m-%d")

        df, _ = fetch_ohlcv(symbol=sym_str, start_date=start_date, end_date=end_date, interval=int_str)
        if not df.empty and not is_dwm:
            if f_ms is not None:
                df = df[df["timestamp"] >= f_ms]
            if t_ms is not None:
                df = df[df["timestamp"] <= t_ms]
        return df.to_dict(orient="records")
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Unhandled error in /history: %s", exc)
        raise HTTPException(status_code=500, detail="Không thể tải dữ liệu lịch sử lúc này.")


@router.get("/latest")
def get_latest(
    response: Response,
    symbol: str = Query(default="VNINDEX"),
    interval: str = Query(default="1D"),
):
    """
    Returns the latest OHLCV bar for polling in intraday / real-time updates.
    Includes reference price (yesterday's close) and accurate day change / pct_change.
    """
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    try:
        from datetime import datetime, timedelta, timezone
        import re
        sym_str = _clean_symbol_param(symbol, "VNINDEX").upper()
        int_str = (interval if isinstance(interval, str) else getattr(interval, "default", "1D")).strip()

        # Only use the fast 1D quote shortcut for true 1D resolution (never overwrite 1W/1M/2D/3D bars with a 1D candle!)
        # Also keep XAUUSD/XAGUSD/EXNESS metals on candle-consistent fetch_ohlcv so Spot Watchlist quotes never spike onto GC=F/SI=F chart candles.
        is_spot_metal_sym = sym_str in ("XAUUSD", "XAGUSD", "EXNESS:XAUUSD", "EXNESS:XAGUSD")
        is_1d_only = int_str.upper() in ("1D", "D") and not is_spot_metal_sym
        if is_1d_only:
            q_map = fetch_live_quotes([sym_str])
            if sym_str in q_map:
                q = q_map[sym_str]
                return {
                    "timestamp": q["timestamp"],
                    "open": q["open"],
                    "high": q["high"],
                    "low": q["low"],
                    "close": q["close"],
                    "volume": q["volume"],
                    "ref_price": q["ref_price"],
                    "change": q["change"],
                    "pct_change": q["pct_change"],
                }

        # For intraday & multi-day/weekly/monthly, bypass 30s RAM cache so live ticks never freeze
        # (Except spot metals which cache 30s/60s to keep Vercel CPU low and match GC=F/SI=F/MT5 history cleanly)
        if int_str.endswith("M") and not int_str.endswith("min"):
            lookback_days = 120
        elif int_str.upper().endswith("W"):
            lookback_days = 45
        elif int_str.upper().endswith("D"):
            lookback_days = 14
        else:
            lookback_days = 5 if int_str.lower().endswith("h") else 2
        start_date = (datetime.now(timezone.utc) - timedelta(days=lookback_days)).strftime("%Y-%m-%d")
        use_bypass = not is_spot_metal_sym
        df, _ = fetch_ohlcv(symbol=sym_str, interval=int_str, start_date=start_date, bypass_cache=use_bypass)
        if df.empty:
            df, _ = fetch_ohlcv(symbol=sym_str, interval=int_str, bypass_cache=use_bypass)
        if df.empty:
            raise HTTPException(status_code=404, detail="No bar available")

        last_bar = df.iloc[-1].to_dict()
        c = float(last_bar.get("close", 0.0))
        o = float(last_bar.get("open", c))

        ref_price = o
        if len(df) >= 2:
            prev_bar = df.iloc[-2].to_dict()
            ref_price = float(prev_bar.get("close", o))

        diff = c - ref_price
        pct = (diff / ref_price * 100.0) if ref_price != 0 else 0.0
        abs_c = abs(c)
        chg_dec = 8 if abs_c < 0.001 else (6 if abs_c < 0.1 else (5 if abs_c < 20 else 2))

        last_bar["ref_price"] = ref_price
        last_bar["change"] = round(diff, chg_dec)
        last_bar["pct_change"] = round(pct, 2)
        return last_bar
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=500, detail="Không thể tải dữ liệu giá mới nhất lúc này.")


@router.get("/quotes")
def get_quotes(
    response: Response,
    symbols: str = Query(default="VNINDEX,VN30,FPT,HPG,VCB,SSI,MWG,TCB"),
):
    """
    Returns latest price, open, high, low, volume, change, and pct_change
    relative to reference price (yesterday's close) for multiple symbols in parallel.
    Ultra-fast (<0.8s) and synchronized across all watchlist tickers.
    """
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    sym_list = [
        s.strip().upper()
        for s in symbols.split(",")
        if s.strip() and ".." not in s and _VALID_SYMBOL_RE.fullmatch(s.strip())
    ][:120]
    if not sym_list:
        return {}
    return fetch_live_quotes(sym_list)


@router.get("/klines")
def get_klines(
    response: Response,
    symbol: str = Query(default="MWG"),
    interval: str = Query(default="1D"),
    start_date: Optional[str] = Query(default=None),
    end_date: Optional[str] = Query(default=None),
):
    try:
        from data_provider import _VN_KNOWN_TICKERS
        from global_market import classify_symbol

        symbol = _clean_symbol_param(symbol, "MWG")

        is_dwm = interval.upper() in ("1D", "D", "2D", "3D", "1W", "W", "1M")
        response.headers["Cache-Control"] = (
            "public, max-age=5, s-maxage=5, stale-while-revalidate=15"
            if is_dwm
            else "public, max-age=2, s-maxage=2, stale-while-revalidate=5"
        )
        route, _ = classify_symbol(symbol, _VN_KNOWN_TICKERS)
        is_global = route != "vn"
        currency = "USDT" if route == "crypto" else ("USD" if is_global else "VND")

        df, origin = fetch_ohlcv(symbol=symbol, start_date=start_date, end_date=end_date, interval=interval)
        records = df.to_dict(orient="records")
        return {
            "symbol": symbol.upper(),
            "interval": interval,
            "data_origin": origin,
            "is_global": is_global,
            "currency": currency,
            "count": len(records),
            "data": records,
        }
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=500, detail="Không thể tải dữ liệu nến lúc này.")


@router.post("/backtest")
def post_backtest(req: BacktestRequest):
    try:
        from data_provider import _VN_KNOWN_TICKERS
        from global_market import classify_symbol

        clean_sym = _clean_symbol_param(req.symbol, "MWG")
        route, _ = classify_symbol(clean_sym, _VN_KNOWN_TICKERS)
        is_global = route != "vn"
        currency = "USDT" if route == "crypto" else ("USD" if is_global else "VND")

        df, origin = fetch_ohlcv(
            symbol=clean_sym,
            start_date=req.start_date,
            end_date=req.end_date,
            interval=req.interval,
        )
        # Only default global fee to 0.10% if caller left default VN 0.15% untouched; respect explicit custom rates
        eff_buy_fee = (0.0010 if abs(req.buy_fee_rate - 0.0015) < 1e-9 else req.buy_fee_rate) if is_global else req.buy_fee_rate
        eff_sell_fee = (0.0010 if abs(req.sell_fee_rate - 0.0015) < 1e-9 else req.sell_fee_rate) if is_global else req.sell_fee_rate
        cfg = BacktestConfig(
            initial_capital=req.initial_capital,
            lot_size=0 if is_global else 100,
            buy_fee_rate=eff_buy_fee,
            sell_fee_rate=eff_sell_fee,
            sell_tax_rate=0.0 if is_global else req.sell_tax_rate,
            slippage_rate=req.slippage_rate,
            enforce_t_plus_2=False if is_global else req.enforce_t_plus_2,
            execution_mode=req.execution_mode,
            is_global=is_global,
            currency=currency,
            macd_fast=req.macd_fast,
            macd_slow=req.macd_slow,
            macd_signal=req.macd_signal,
            macd_mtf=req.macd_mtf or None,
            adx_length=req.adx_length,
            adx_threshold=req.adx_threshold,
            ww_trend_len=req.ww_trend_len,
            st_period=req.st_period,
            st_mult=req.st_mult,
            sqz_length=req.sqz_length,
            wt_chlen=req.wt_chlen,
            wt_avglen=req.wt_avglen,
            use_macd=req.use_macd,
            use_adx=req.use_adx,
            use_weis_wave=req.use_weis_wave,
            use_supertrend=req.use_supertrend,
            use_squeeze=req.use_squeeze,
            use_wavetrend=req.use_wavetrend,
            extra_indicators=req.extra_indicators,
            combine_mode=req.combine_mode,
            exit_mode=req.exit_mode,
            stop_loss_pct=req.stop_loss_pct,
            take_profit_pct=req.take_profit_pct,
            trailing_stop_pct=req.trailing_stop_pct,
            sl_on_close=req.sl_on_close,
            use_ma100_filter=req.use_ma100_filter,
            use_golden_cross=req.use_golden_cross,
            use_vni_regime=req.use_vni_regime,
            core5_gate_window=req.core5_gate_window,
            trade_direction=req.trade_direction if is_global else "LONG",
            htf_trend_filter=req.htf_trend_filter or None,
            atr_sl_mult=req.atr_sl_mult,
            atr_tp_mult=req.atr_tp_mult,
            leverage=req.leverage if is_global else 1.0,
            funding_rate_8h=req.funding_rate_8h if is_global else 0.0,
        )
        vni_map = get_vni_regime_data()[0] if (req.use_vni_regime and not is_global) else None
        htf_df = None
        if req.htf_trend_filter:
            try:
                from datetime import datetime, timedelta, timezone
                htf_pad_days = 420 if str(req.htf_trend_filter).upper().endswith("W") else 140
                sd_dt = datetime.strptime(req.start_date[:10], "%Y-%m-%d") - timedelta(days=htf_pad_days)
                htf_df, _ = fetch_ohlcv(
                    symbol=clean_sym,
                    start_date=sd_dt.strftime("%Y-%m-%d"),
                    end_date=req.end_date,
                    interval=req.htf_trend_filter,
                )
            except Exception:
                htf_df = None
        result = run_backtest(df, cfg, vni_regime_map=vni_map, htf_df=htf_df)
        result["symbol"] = clean_sym.upper()
        result["interval"] = req.interval
        result["data_origin"] = origin
        return result
    except HTTPException:
        raise
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception:
        raise HTTPException(status_code=500, detail="Không thể chạy backtest lúc này.")


class ScreenerRequest(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    symbols: List[str] = Field(default_factory=list, max_length=500)
    universe: str = Field(default="VN_ALL")
    indicators: List[str] = Field(default_factory=lambda: ["OBV", "WR"])
    interval: str = Field(default="1D")
    intervals: Optional[List[str]] = Field(default=None)
    min_match_pct: float = Field(default=60.0, ge=0, le=100)
    min_liquidity_bn: float = Field(default=15.0, ge=0)
    min_price_vnd: float = Field(default=10000.0, ge=0)
    min_avg_vol: float = Field(default=300000.0, ge=0)
    quality_only: bool = Field(default=True)
    include_backtest: bool = Field(default=True)
    use_ma100_filter: bool = Field(default=False)
    use_golden_cross: bool = Field(default=False)
    use_vni_regime: bool = Field(default=False)
    core5_gate_window: int = Field(default=0, ge=0, le=60)
    trade_direction: str = Field(default="LONG")
    htf_trend_filter: Optional[str] = Field(default=None)
    atr_sl_mult: float = Field(default=0.0, ge=0.0, le=10.0)
    atr_tp_mult: float = Field(default=0.0, ge=0.0, le=20.0)
    exit_mode: str = Field(default="auto")
    min_win_rate_pct: float = Field(default=0.0, ge=0, le=100)
    profitable_only: bool = Field(default=False)
    fresh_only: bool = Field(default=False)
    sort_by: str = Field(default="score")
    bot_strategy_id: Optional[str] = Field(default=None)


class RankStrategiesRequest(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    symbol: str = Field(default="VNINDEX")
    start_date: str = Field(default="2024-01-01")
    end_date: str = Field(default="2026-12-01")
    interval: str = Field(default="1D")
    initial_capital: Optional[float] = Field(default=None, gt=0.0)


@router.post("/screener")
def post_screener(req: ScreenerRequest):
    try:
        return run_signal_screener(
            symbols=req.symbols,
            universe=req.universe,
            indicators=req.indicators,
            interval=req.interval,
            intervals=req.intervals,
            min_match_pct=req.min_match_pct,
            min_liquidity_bn=req.min_liquidity_bn,
            min_price_vnd=req.min_price_vnd,
            min_avg_vol=req.min_avg_vol,
            quality_only=req.quality_only,
            include_backtest=req.include_backtest,
            use_ma100_filter=req.use_ma100_filter,
            use_golden_cross=req.use_golden_cross,
            use_vni_regime=req.use_vni_regime,
            core5_gate_window=req.core5_gate_window,
            trade_direction=req.trade_direction,
            htf_trend_filter=req.htf_trend_filter or None,
            atr_sl_mult=req.atr_sl_mult,
            atr_tp_mult=req.atr_tp_mult,
            exit_mode=req.exit_mode,
            min_win_rate_pct=req.min_win_rate_pct,
            profitable_only=req.profitable_only,
            fresh_only=req.fresh_only,
            sort_by=req.sort_by,
            bot_strategy_id=req.bot_strategy_id or None,
        )
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=500, detail="Không thể quét bộ lọc tín hiệu lúc này.")


@router.post("/backtest/rank")
def post_backtest_rank(req: RankStrategiesRequest):
    try:
        clean_sym = _clean_symbol_param(req.symbol, "VNINDEX")
        return rank_strategies_for_symbol(
            symbol=clean_sym,
            start_date=req.start_date,
            end_date=req.end_date,
            interval=req.interval,
            initial_capital=req.initial_capital,
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Unhandled error in /backtest/rank: %s", exc)
        raise HTTPException(status_code=500, detail="Không thể xếp hạng chiến lược lúc này.")


# Include router both with prefix "/api" and at root level
app.include_router(router, prefix="/api")
app.include_router(router)
app.include_router(bot_router, prefix="/api")
app.include_router(bot_router)


@app.get("/")
def root():
    return {"status": "ok", "service": "vn-stock-klinechart-pro", "version": "2.1.0"}
