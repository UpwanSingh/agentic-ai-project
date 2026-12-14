"""Company statements and prices from Yahoo Finance (via yfinance).

This module only fetches and normalises data. It does no analysis.
"""

import logging
import math
import threading
import time
from datetime import datetime, timezone
from typing import Any

import yfinance as yf

from app.config import DATA_CACHE_SECONDS, DATA_DIR, SERVERLESS

log = logging.getLogger(__name__)

if SERVERLESS:
    # yfinance keeps small caches in the home directory, which is read-only on Vercel.
    (DATA_DIR / "yfinance").mkdir(parents=True, exist_ok=True)
    yf.set_tz_cache_location(str(DATA_DIR / "yfinance"))

_cache: dict[tuple[str, str], tuple[float, Any]] = {}
_cache_lock = threading.Lock()
_loading: dict[tuple[str, str], threading.Lock] = {}


def _cached(kind: str, ticker: str, loader):
    """Reuse fetched data. Agents running in parallel that ask for the same data wait for one fetch."""
    key = (kind, ticker)
    with _cache_lock:
        hit = _cache.get(key)
        if hit and time.time() - hit[0] < DATA_CACHE_SECONDS:
            return hit[1]
        key_lock = _loading.setdefault(key, threading.Lock())
    with key_lock:
        with _cache_lock:
            hit = _cache.get(key)
            if hit and time.time() - hit[0] < DATA_CACHE_SECONDS:
                return hit[1]
        value = loader()  # an exception leaves nothing cached, so the next caller tries again
        with _cache_lock:
            _cache[key] = (time.time(), value)
        return value


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def quote_url(ticker: str, page: str = "") -> str:
    suffix = f"/{page}" if page else ""
    return f"https://finance.yahoo.com/quote/{ticker}{suffix}"


def _clean(value) -> float | None:
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) else f


def normalise_ticker(raw: str) -> str:
    """Accept 'reliance', 'RELIANCE', 'RELIANCE.NS'. Bare symbols default to NSE."""
    t = raw.strip().upper().replace(" ", "")
    if not t:
        raise ValueError("Enter a ticker symbol, for example RELIANCE or TCS.")
    if "." not in t and "^" not in t:
        t = f"{t}.NS"
    return t


def lookup_company(ticker: str) -> dict:
    def load():
        profile = {
            "ticker": ticker,
            "name": ticker,
            "sector": None,
            "industry": None,
            "exchange": None,
        }
        try:
            quotes = yf.Search(ticker, max_results=5).quotes
        except Exception as exc:  # network or parsing failure
            log.warning("search failed for %s: %s", ticker, exc)
            quotes = []
        match = next((q for q in quotes if q.get("symbol", "").upper() == ticker), None)
        if match:
            profile.update(
                name=match.get("longname") or match.get("shortname") or ticker,
                sector=match.get("sector"),
                industry=match.get("industry"),
                exchange=match.get("exchDisp") or match.get("exchange"),
            )
        return profile

    return _cached("profile", ticker, load)


EXCHANGE_ORDER = {"NSI": 0, "BSE": 1}
EXCHANGE_LABEL = {"NSI": "NSE", "BSE": "BSE"}


def search_listings(query: str) -> list[dict]:
    """Equity listings matching a company name or symbol, Indian exchanges first."""
    q = query.strip()

    def load():
        try:
            quotes = yf.Search(q, max_results=10, news_count=0).quotes
        except Exception as exc:
            log.warning("search failed for %r: %s", q, exc)
            return []
        out = [
            {
                "symbol": x["symbol"],
                "name": x.get("longname") or x.get("shortname") or x["symbol"],
                "exchange": EXCHANGE_LABEL.get(x.get("exchange"), x.get("exchDisp") or x.get("exchange")),
                "sector": x.get("sector"),
                "_rank": EXCHANGE_ORDER.get(x.get("exchange"), 2),
            }
            for x in quotes
            if x.get("quoteType") == "EQUITY" and x.get("symbol")
        ]
        out.sort(key=lambda r: r["_rank"])
        for r in out:
            del r["_rank"]
        return out[:8]

    return _cached("search", q.lower(), load)


def _statement(frame) -> dict[str, dict[str, float | None]]:
    """DataFrame (rows=line items, cols=period ends) -> {period: {item: value}}, newest first."""
    out: dict[str, dict[str, float | None]] = {}
    if frame is None or getattr(frame, "empty", True):
        return out
    for col in frame.columns:
        period = col.strftime("%Y-%m-%d") if hasattr(col, "strftime") else str(col)
        out[period] = {str(idx): _clean(frame.at[idx, col]) for idx in frame.index}
    return dict(sorted(out.items(), reverse=True))


def _reporting_currency(t) -> str | None:
    """The currency the statements are filed in, which can differ from the trading currency:
    Infosys trades in rupees on the NSE but Yahoo carries its statements in US dollars."""
    try:
        return t.get_info().get("financialCurrency")
    except Exception as exc:
        log.warning("reporting currency unavailable for %s: %s", t.ticker, exc)
        return None


def fetch_financials(ticker: str) -> dict:
    def load():
        t = yf.Ticker(ticker)
        data = {
            "income": _statement(t.income_stmt),
            "balance": _statement(t.balance_sheet),
            "cashflow": _statement(t.cashflow),
            "currency": _reporting_currency(t),
            "retrieved_at": now_iso(),
        }
        return data

    return _cached("financials", ticker, load)


def fetch_fx_rate(base: str, quote: str) -> dict | None:
    """Latest close of the base/quote exchange rate, e.g. USD to INR, or None if unavailable."""
    pair = f"{base}{quote}=X"

    def load():
        try:
            hist = yf.Ticker(pair).history(period="5d")
        except Exception as exc:
            log.warning("exchange rate %s failed: %s", pair, exc)
            return None
        closes = hist["Close"].dropna() if not hist.empty else []
        if len(closes) == 0 or not _clean(closes.iloc[-1]):
            return None
        return {"from": base, "to": quote, "rate": float(closes.iloc[-1]), "date": closes.index[-1].strftime("%Y-%m-%d")}

    return _cached("fx", pair, load)


def fetch_prices(ticker: str) -> dict:
    def load():
        t = yf.Ticker(ticker)
        hist = t.history(period="1y", auto_adjust=True)
        closes = [
            {"date": idx.strftime("%Y-%m-%d"), "close": round(float(v), 2)}
            for idx, v in hist["Close"].items()
            if _clean(v) is not None
        ] if not hist.empty else []
        market_cap = currency = shares = None
        try:
            fi = t.fast_info
            market_cap = _clean(fi.get("marketCap"))
            currency = fi.get("currency")
            shares = _clean(fi.get("shares"))
        except Exception as exc:
            log.warning("fast_info failed for %s: %s", ticker, exc)
        return {
            "closes": closes,
            "market_cap": market_cap,
            "currency": currency,
            "shares": shares,
            "retrieved_at": now_iso(),
        }

    return _cached("prices", ticker, load)


def fetch_yahoo_news(ticker: str) -> list[dict]:
    def load():
        items = []
        try:
            raw = yf.Ticker(ticker).news or []
        except Exception as exc:
            log.warning("yahoo news failed for %s: %s", ticker, exc)
            raw = []
        for entry in raw:
            c = entry.get("content") or entry
            url = (c.get("canonicalUrl") or {}).get("url") or (c.get("clickThroughUrl") or {}).get("url")
            title = c.get("title")
            if not title or not url:
                continue
            items.append(
                {
                    "title": title.strip(),
                    "summary": (c.get("summary") or "").strip()[:400],
                    "url": url,
                    "publisher": (c.get("provider") or {}).get("displayName") or "Yahoo Finance",
                    "published": c.get("pubDate"),
                    "via": "Yahoo Finance",
                }
            )
        return items

    return _cached("ynews", ticker, load)
