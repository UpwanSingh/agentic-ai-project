"""Rule-based risk register. Thresholds are deliberately simple and stated in each item."""

from app.analysis import trend as trend_rules
from app.analysis.trend import TREND_THRESHOLD

SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


def _fid(financial: dict, key: str) -> list[str]:
    fact = next((f for f in financial.get("facts", []) if f["key"] == key), None)
    return [fact["id"]] if fact else []


def build_register(financial: dict, news: dict, trend: dict | None = None) -> list[dict]:
    m = financial.get("metrics", {})
    trend = trend or {}
    items: list[dict] = []

    def add(category, severity, title, detail, evidence):
        items.append({"category": category, "severity": severity, "title": title, "detail": detail, "evidence": evidence})

    de = m.get("debt_to_equity")
    if de is not None and de > 0.5:
        add("Debt", "high" if de > 1.0 else "medium", "Leverage is elevated",
            f"Debt is {de:.2f}x equity (flag above 0.5x, high above 1.0x).", _fid(financial, "debt_to_equity"))

    nde = m.get("net_debt_to_ebitda")
    if nde is not None and nde > 2.5:
        add("Debt", "high" if nde > 4 else "medium", "Net debt is large relative to earnings",
            f"Net debt is {nde:.1f}x EBITDA (flag above 2.5x, high above 4x).", _fid(financial, "net_debt_to_ebitda"))

    ic = m.get("interest_coverage")
    if ic is not None and ic < 4:
        add("Debt", "high" if ic < 2 else "medium", "Thin interest cover",
            f"Operating profit covers interest {ic:.1f} times (flag below 4x, high below 2x).", _fid(financial, "interest_coverage"))

    cr = m.get("current_ratio")
    if cr is not None and cr < 1.0:
        add("Liquidity", "high" if cr < 0.75 else "medium", "Short-term obligations exceed short-term assets",
            f"Current ratio is {cr:.2f} (flag below 1.0).", _fid(financial, "current_ratio"))

    neg_fcf = m.get("negative_fcf_years") or 0
    if neg_fcf:
        add("Cash flow", "high" if neg_fcf >= 2 else "medium", "Free cash flow has been negative",
            f"Free cash flow was negative in {neg_fcf} of the last 3 reported years.", _fid(financial, "free_cash_flow"))

    rg = m.get("revenue_growth")
    if rg is not None and rg < 0:
        add("Operating", "medium", "Revenue is shrinking",
            f"Revenue fell {abs(rg):.1%} year on year.", _fid(financial, "revenue_growth"))

    om, om_prev = m.get("operating_margin"), m.get("operating_margin_prev")
    if om is not None and om_prev is not None and om_prev - om > 0.02:
        add("Operating", "medium", "Operating margin is compressing",
            f"Operating margin fell from {om_prev:.1%} to {om:.1%}.",
            _fid(financial, "operating_margin") + _fid(financial, "operating_margin_prev"))

    pe = m.get("pe")
    if pe is not None and pe > 40:
        add("Valuation", "medium", "Valuation leaves little room for error",
            f"Shares trade at {pe:.0f}x trailing earnings (flag above 40x).", _fid(financial, "pe"))

    price = financial.get("price", {})
    vol = price.get("volatility")
    if vol is not None and vol > 0.28:
        add("Market", "high" if vol > 0.40 else "medium", "Share price is volatile",
            f"Annualised volatility is {vol:.0%} (flag above 28%, high above 40%).", _fid(financial, "volatility"))

    fh = price.get("from_high")
    if fh is not None and fh < -0.25:
        add("Market", "medium", "Shares are well below their 52-week high",
            f"The last close is {abs(fh):.0%} below the 52-week high.", _fid(financial, "from_high"))

    tone = news.get("tone", {})
    if tone.get("total", 0) >= 5 and tone.get("negative_share", 0) >= 0.4:
        negatives = [n["id"] for n in news.get("items", []) if n.get("sentiment") == "negative"][:4]
        add("Sentiment", "medium", "Coverage is running negative",
            f"{tone['negative']} of {tone['total']} recent headlines read negative.", negatives)

    brk = m.get("structural_break")
    if brk:
        add("Data", "medium", "Reported history has a structural break",
            f"Revenue changes by more than 2.5x between {brk}, which usually reflects a demerger, merger or restatement. "
            "Multi-year comparisons across that point may not be like for like.", _fid(financial, "revenue"))

    if trend.get("label") == "downtrend" and trend.get("strength") in ("moderate", "strong"):
        tm = trend.get("metrics", {})
        add("Market", "medium", "Shares are in a six-month downtrend",
            f"Prices moved {tm['window_return']:+.1%} over the window and the fitted trend is {tm['trend_annualised']:+.0%} a year "
            f"(flag when the trend is below -{TREND_THRESHOLD:.0%} a year, the price is under its 50-day average and that average is falling).",
            [i for k in ("window_return", "trend_annualised", "price_vs_sma_50", "sma_50_slope") for i in trend_rules.fid(trend, k)])
    if trend.get("status") == "partial" and (trend.get("gaps") or trend.get("anomalies") or trend.get("rejected")):
        add("Data", "low", "Six-month price history is incomplete",
            " ".join(trend.get("notes", [])[:2]), [])

    items.sort(key=lambda r: SEVERITY_ORDER[r["severity"]])
    for i, item in enumerate(items, 1):
        item["id"] = f"R{i}"
    return items
