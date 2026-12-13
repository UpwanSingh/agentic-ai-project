"""Ratio and valuation arithmetic. All numbers the report relies on are computed here,
never by the language model."""

import math
from statistics import pstdev

from app.sources.market import quote_url


def pick(row: dict | None, *names: str) -> float | None:
    if not row:
        return None
    for name in names:
        value = row.get(name)
        if value is not None:
            return value
    return None


def safe_div(a: float | None, b: float | None) -> float | None:
    if a is None or b is None or b == 0:
        return None
    return a / b


def growth(curr: float | None, prev: float | None) -> float | None:
    if curr is None or prev is None or prev <= 0:
        return None
    return curr / prev - 1


def cagr(curr: float | None, base: float | None, years: int) -> float | None:
    if curr is None or base is None or base <= 0 or curr <= 0 or years <= 0:
        return None
    return (curr / base) ** (1 / years) - 1


class FactBook:
    """Collects facts with stable IDs so later agents and the report can cite them."""

    def __init__(self, prefix: str, retrieved_at: str):
        self.prefix = prefix
        self.retrieved_at = retrieved_at
        self.facts: list[dict] = []
        self.by_key: dict[str, dict] = {}

    def add(self, key, label, value, unit, *, period=None, basis="computed", source, url, formula=None):
        if value is None:
            return None
        fact = {
            "id": f"{self.prefix}{len(self.facts) + 1}",
            "key": key,
            "label": label,
            "value": round(value, 6) if isinstance(value, float) else value,
            "unit": unit,
            "period": period,
            "basis": basis,
            "formula": formula,
            "source": source,
            "url": url,
            "retrieved_at": self.retrieved_at,
        }
        self.facts.append(fact)
        self.by_key[key] = fact
        return fact


def fiscal_label(period: str) -> str:
    # Indian companies mostly close on 31 March; label by the year the period ends.
    return f"FY{period[:4]}" if period else "latest"


def price_stats(closes: list[dict]) -> dict:
    values = [c["close"] for c in closes]
    if len(values) < 20:
        return {}
    last = values[-1]
    returns = [values[i] / values[i - 1] - 1 for i in range(1, len(values)) if values[i - 1] > 0]
    peak, max_dd = values[0], 0.0
    for v in values:
        peak = max(peak, v)
        max_dd = min(max_dd, v / peak - 1)
    return {
        "last": last,
        "return_1y": last / values[0] - 1 if values[0] else None,
        "volatility": pstdev(returns) * math.sqrt(252) if len(returns) > 1 else None,
        "high_52w": max(values),
        "low_52w": min(values),
        "from_high": last / max(values) - 1,
        "max_drawdown": max_dd,
        "as_of": closes[-1]["date"],
    }


AMOUNTS = ("revenue", "operating_income", "net_income", "ebitda", "free_cash_flow", "equity", "total_debt")


def analyse(ticker: str, statements: dict, prices: dict, fx: dict | None = None) -> dict:
    """fx converts statements filed in another currency into the trading currency, e.g. USD to INR."""
    retrieved = statements.get("retrieved_at") or prices.get("retrieved_at")
    book = FactBook("F", retrieved)
    inc, bal, cf = statements["income"], statements["balance"], statements["cashflow"]
    periods = list(inc.keys())
    fin_url = quote_url(ticker, "financials")
    bs_url = quote_url(ticker, "balance-sheet")
    cf_url = quote_url(ticker, "cash-flow")
    reported, shown = statements.get("currency"), prices.get("currency")
    mismatch = bool(reported and shown and reported != shown)
    rate = fx["rate"] if mismatch and fx and fx.get("rate") else None
    note = f"; converted from {reported} at {rate:.2f} {shown} per {reported} ({fx['date']})" if rate else ""
    src_inc = "Yahoo Finance, annual income statement" + note
    src_bs = "Yahoo Finance, annual balance sheet" + note
    src_cf = "Yahoo Finance, annual cash-flow statement" + note

    def money(value: float | None) -> float | None:
        # Ratios within one statement hold in any currency; amounts are shown in the trading
        # currency, and are left out rather than mislabelled when no exchange rate is available.
        if value is None or not mismatch:
            return value
        return value * rate if rate else None

    years = []
    for p in periods[:4]:
        row, b, c = inc.get(p), bal.get(p), cf.get(p)
        revenue = pick(row, "Total Revenue", "Operating Revenue")
        op_income = pick(row, "Operating Income", "EBIT")
        net_income = pick(row, "Net Income Common Stockholders", "Net Income")
        fcf = pick(c, "Free Cash Flow")
        if fcf is None:
            ocf, capex = pick(c, "Operating Cash Flow"), pick(c, "Capital Expenditure")
            fcf = ocf + capex if ocf is not None and capex is not None else None
        years.append(
            {
                "period": p,
                "label": fiscal_label(p),
                "revenue": revenue,
                "operating_income": op_income,
                "net_income": net_income,
                "ebitda": pick(row, "EBITDA", "Normalized EBITDA"),
                "operating_margin": safe_div(op_income, revenue),
                "net_margin": safe_div(net_income, revenue),
                "free_cash_flow": fcf,
                "equity": pick(b, "Stockholders Equity", "Common Stock Equity"),
                "total_debt": pick(b, "Total Debt"),
            }
        )

    if not years:
        return {"facts": [], "metrics": {}, "years": [], "price": price_stats(prices.get("closes", []))}

    y0 = years[0]
    y1 = years[1] if len(years) > 1 else {}
    p0 = y0["period"]
    fy0 = fiscal_label(p0)
    row0, bal0, cf0 = inc.get(p0), bal.get(p0), cf.get(p0)

    m: dict[str, float | None] = {}
    m["revenue"] = y0["revenue"]
    m["net_income"] = y0["net_income"]
    m["revenue_growth"] = growth(y0["revenue"], y1.get("revenue"))
    m["net_income_growth"] = growth(y0["net_income"], y1.get("net_income"))
    # A revenue jump this size between adjacent years signals a demerger, merger or restatement.
    m["structural_break"] = None
    for newer, older in zip(years, years[1:]):
        ratio = safe_div(newer["revenue"], older["revenue"])
        if ratio is not None and (ratio > 2.5 or ratio < 0.4):
            m["structural_break"] = f"{older['label']} to {newer['label']}"
            break
    if len(years) >= 4 and not m["structural_break"]:
        m["revenue_cagr_3y"] = cagr(y0["revenue"], years[3]["revenue"], 3)
    m["operating_margin"] = y0["operating_margin"]
    m["operating_margin_prev"] = y1.get("operating_margin")
    m["net_margin"] = y0["net_margin"]
    m["roe"] = safe_div(y0["net_income"], y0["equity"])
    m["debt_to_equity"] = safe_div(y0["total_debt"], y0["equity"])
    cash = pick(bal0, "Cash And Cash Equivalents", "Cash Cash Equivalents And Short Term Investments")
    net_debt = pick(bal0, "Net Debt")
    if net_debt is None and y0["total_debt"] is not None and cash is not None:
        net_debt = y0["total_debt"] - cash
    m["net_debt"] = net_debt
    m["net_debt_to_ebitda"] = safe_div(net_debt, y0["ebitda"])
    m["current_ratio"] = safe_div(pick(bal0, "Current Assets"), pick(bal0, "Current Liabilities"))
    interest = pick(row0, "Interest Expense", "Interest Expense Non Operating")
    m["interest_coverage"] = safe_div(pick(row0, "EBIT", "Operating Income"), abs(interest) if interest else None)
    m["free_cash_flow"] = y0["free_cash_flow"]
    m["fcf_margin"] = safe_div(y0["free_cash_flow"], y0["revenue"])
    m["negative_fcf_years"] = sum(1 for y in years[:3] if y["free_cash_flow"] is not None and y["free_cash_flow"] < 0)

    # Everything above is a ratio or a sign; from here on amounts meet the market price,
    # so they must be in the trading currency.
    for y in years:
        for key in AMOUNTS:
            y[key] = money(y[key])
    for key in ("revenue", "net_income", "net_debt", "free_cash_flow"):
        m[key] = money(m[key])
    net_debt = m["net_debt"]
    m["reported_currency"] = reported
    m["fx_rate"] = rate

    mcap = prices.get("market_cap")
    m["market_cap"] = mcap
    m["pe"] = safe_div(mcap, y0["net_income"]) if (y0["net_income"] or 0) > 0 else None
    m["pb"] = safe_div(mcap, y0["equity"]) if (y0["equity"] or 0) > 0 else None
    ev = mcap + net_debt if mcap is not None and net_debt is not None else None
    m["ev_to_ebitda"] = safe_div(ev, y0["ebitda"]) if (y0["ebitda"] or 0) > 0 else None

    price = price_stats(prices.get("closes", []))

    add = book.add
    add("revenue", "Revenue", m["revenue"], "currency", period=fy0, basis="reported", source=src_inc, url=fin_url)
    add("net_income", "Net profit", m["net_income"], "currency", period=fy0, basis="reported", source=src_inc, url=fin_url)
    add("revenue_growth", "Revenue growth, year on year", m["revenue_growth"], "pct", period=fy0, source=src_inc, url=fin_url,
        formula="revenue this year / revenue last year - 1")
    add("revenue_cagr_3y", "Revenue growth, 3-year compound", m.get("revenue_cagr_3y"), "pct", period=fy0, source=src_inc, url=fin_url,
        formula="(revenue now / revenue 3 years ago)^(1/3) - 1")
    add("net_income_growth", "Net profit growth, year on year", m["net_income_growth"], "pct", period=fy0, source=src_inc, url=fin_url,
        formula="net profit this year / last year - 1")
    add("operating_margin", "Operating margin", m["operating_margin"], "pct", period=fy0, source=src_inc, url=fin_url,
        formula="operating income / revenue")
    add("operating_margin_prev", "Operating margin, prior year", m["operating_margin_prev"], "pct",
        period=y1.get("label"), source=src_inc, url=fin_url, formula="operating income / revenue")
    add("net_margin", "Net margin", m["net_margin"], "pct", period=fy0, source=src_inc, url=fin_url, formula="net profit / revenue")
    add("roe", "Return on equity", m["roe"], "pct", period=fy0, source=f"{src_inc}; {src_bs}", url=fin_url,
        formula="net profit / shareholders' equity")
    add("debt_to_equity", "Debt to equity", m["debt_to_equity"], "x", period=fy0, source=src_bs, url=bs_url,
        formula="total debt / shareholders' equity")
    add("net_debt", "Net debt", m["net_debt"], "currency", period=fy0, basis="reported" if pick(bal0, "Net Debt") is not None else "computed",
        source=src_bs, url=bs_url, formula="total debt - cash")
    add("net_debt_to_ebitda", "Net debt to EBITDA", m["net_debt_to_ebitda"], "x", period=fy0, source=f"{src_bs}; {src_inc}", url=bs_url,
        formula="net debt / EBITDA")
    add("current_ratio", "Current ratio", m["current_ratio"], "x", period=fy0, source=src_bs, url=bs_url,
        formula="current assets / current liabilities")
    add("interest_coverage", "Interest coverage", m["interest_coverage"], "x", period=fy0, source=src_inc, url=fin_url,
        formula="EBIT / interest expense")
    add("free_cash_flow", "Free cash flow", m["free_cash_flow"], "currency", period=fy0, basis="reported", source=src_cf, url=cf_url)
    add("fcf_margin", "Free cash flow margin", m["fcf_margin"], "pct", period=fy0, source=f"{src_cf}; {src_inc}", url=cf_url,
        formula="free cash flow / revenue")

    px_src, px_url = "Yahoo Finance, daily prices (adjusted)", quote_url(ticker, "history")
    as_of = price.get("as_of")
    add("market_cap", "Market capitalisation", mcap, "currency", period=as_of, basis="reported", source="Yahoo Finance, quote", url=quote_url(ticker))
    add("pe", "Price to earnings", m["pe"], "x", period=as_of, source="Market cap and annual net profit", url=quote_url(ticker),
        formula="market cap / latest annual net profit")
    add("pb", "Price to book", m["pb"], "x", period=as_of, source="Market cap and annual balance sheet", url=quote_url(ticker),
        formula="market cap / shareholders' equity")
    add("ev_to_ebitda", "EV to EBITDA", m["ev_to_ebitda"], "x", period=as_of, source="Market cap, net debt and EBITDA", url=quote_url(ticker),
        formula="(market cap + net debt) / EBITDA")
    add("last_price", "Last close", price.get("last"), "price", period=as_of, basis="reported", source=px_src, url=px_url)
    add("return_1y", "Price return, 1 year", price.get("return_1y"), "pct", period=as_of, source=px_src, url=px_url,
        formula="last close / close one year ago - 1")
    add("volatility", "Volatility, annualised", price.get("volatility"), "pct", period=as_of, source=px_src, url=px_url,
        formula="stdev of daily returns x sqrt(252)")
    add("from_high", "Distance from 52-week high", price.get("from_high"), "pct", period=as_of, source=px_src, url=px_url,
        formula="last close / 52-week high - 1")
    add("max_drawdown", "Largest fall from a peak, 1 year", price.get("max_drawdown"), "pct", period=as_of, source=px_src, url=px_url)

    return {"facts": book.facts, "metrics": m, "years": years, "price": price, "currency": shown,
            "fx": {**fx, "rate": rate} if rate else None}


# Debt is a bank's raw material and it has no meaningful current ratio or free cash flow,
# so these measures mislead for lenders and insurers.
LENDER_SKIP = {"debt_to_equity", "net_debt", "net_debt_to_ebitda", "current_ratio", "interest_coverage",
               "free_cash_flow", "fcf_margin", "ev_to_ebitda", "operating_margin", "operating_margin_prev"}


def drop_for_lenders(result: dict) -> None:
    result["facts"] = [f for f in result["facts"] if f["key"] not in LENDER_SKIP]
    for key in LENDER_SKIP:
        result["metrics"][key] = None
    result["metrics"]["negative_fcf_years"] = 0
    result["lender"] = True
