"""Turns agent findings into bull / bear signals and surfaces where agents disagree.

Conflicts are reported side by side rather than averaged into one view.
"""

from app.analysis import trend as trend_rules


def _fid(financial: dict, key: str) -> list[str]:
    fact = next((f for f in financial.get("facts", []) if f["key"] == key), None)
    return [fact["id"]] if fact else []


def build_signals(financial: dict, news: dict, risks: list[dict], trend: dict | None = None) -> list[dict]:
    m = financial.get("metrics", {})
    price = financial.get("price", {})
    tone = news.get("tone", {})
    out: list[dict] = []

    def add(stance, agent, text, evidence):
        out.append({"stance": stance, "agent": agent, "text": text, "evidence": evidence})

    rg = m.get("revenue_growth")
    if rg is not None:
        if rg >= 0.10:
            add("bull", "financial", f"Revenue grew {rg:.1%} last year.", _fid(financial, "revenue_growth"))
        elif rg < 0.03:
            add("bear", "financial", f"Revenue growth was weak at {rg:.1%}.", _fid(financial, "revenue_growth"))
        else:
            add("neutral", "financial", f"Revenue grew at a moderate {rg:.1%}.", _fid(financial, "revenue_growth"))
    ni_g = m.get("net_income_growth")
    if ni_g is not None:
        if ni_g >= 0.10:
            add("bull", "financial", f"Net profit rose {ni_g:.1%} year on year.", _fid(financial, "net_income_growth"))
        elif ni_g < 0:
            add("bear", "financial", f"Net profit fell {abs(ni_g):.1%} year on year.", _fid(financial, "net_income_growth"))
    roe = m.get("roe")
    if roe is not None:
        if roe >= 0.15:
            add("bull", "financial", f"Return on equity of {roe:.1%} points to efficient use of capital.", _fid(financial, "roe"))
        elif roe < 0.08:
            add("bear", "financial", f"Return on equity is low at {roe:.1%}.", _fid(financial, "roe"))
        else:
            add("neutral", "financial", f"Return on equity of {roe:.1%} is adequate rather than strong.", _fid(financial, "roe"))
    de, ic = m.get("debt_to_equity"), m.get("interest_coverage")
    if de is not None and ic is not None and de < 0.5 and ic > 5:
        add("bull", "financial", f"The balance sheet is conservatively financed: debt is {de:.2f}x equity and interest is covered {ic:.1f} times.",
            _fid(financial, "debt_to_equity") + _fid(financial, "interest_coverage"))
    om, om_prev = m.get("operating_margin"), m.get("operating_margin_prev")
    if om is not None and om_prev is not None:
        if om - om_prev > 0.01:
            add("bull", "financial", f"Operating margin widened from {om_prev:.1%} to {om:.1%}.",
                _fid(financial, "operating_margin") + _fid(financial, "operating_margin_prev"))
    fcf = m.get("fcf_margin")
    if fcf is not None and fcf > 0.08:
        add("bull", "financial", f"The business converts {fcf:.1%} of revenue into free cash.", _fid(financial, "fcf_margin"))

    pe = m.get("pe")
    if pe is not None:
        if pe < 15:
            add("bull", "financial", f"At {pe:.1f}x earnings the shares are not priced for perfection.", _fid(financial, "pe"))
        elif pe > 35:
            add("bear", "financial", f"At {pe:.1f}x earnings, a lot of growth is already priced in.", _fid(financial, "pe"))
        else:
            add("neutral", "financial", f"The shares trade at {pe:.1f}x earnings, neither cheap nor stretched.", _fid(financial, "pe"))

    r1 = price.get("return_1y")
    if r1 is not None:
        if r1 > 0.15:
            add("bull", "financial", f"Shares are up {r1:.0%} over the past year.", _fid(financial, "return_1y"))
        elif r1 < -0.10:
            add("bear", "financial", f"Shares are down {abs(r1):.0%} over the past year.", _fid(financial, "return_1y"))

    if tone.get("total", 0) >= 5:
        evidence = lambda s: [n["id"] for n in news.get("items", []) if n.get("sentiment") == s][:3]
        if tone["net"] >= 0.2:
            add("bull", "news", f"Recent coverage leans positive ({tone['positive']} of {tone['total']} headlines).", evidence("positive"))
        elif tone["net"] <= -0.2:
            add("bear", "news", f"Recent coverage leans negative ({tone['negative']} of {tone['total']} headlines).", evidence("negative"))
        else:
            add("neutral", "news", f"Coverage is mixed ({tone['positive']} positive, {tone['negative']} negative of {tone['total']}).", [])

    out += trend_signals(trend or {})

    for r in risks:
        if r["severity"] == "high":
            add("bear", "risk", f"{r['title']}. {r['detail']}", [r["id"], *r["evidence"]])
    return out


def trend_signals(trend: dict) -> list[dict]:
    """Signals from the technical-trend agent. A weak or incomplete reading is reported as mixed, not as a direction."""
    if trend.get("status") not in ("ok", "partial") or not trend.get("label"):
        return []
    tm, label, strength = trend.get("metrics", {}), trend["label"], trend.get("strength")
    ev = [i for k in ("window_return", "trend_annualised", "price_vs_sma_50", "sma_50_slope") for i in trend_rules.fid(trend, k)]
    out = []
    if label != "sideways" and strength in ("moderate", "strong"):
        stance = "bull" if label == "uptrend" else "bear"
        where = "above a rising" if label == "uptrend" else "below a falling"
        text = f"The shares are in a {strength} six-month {label}: {tm['window_return']:+.1%} over the window"
        text += f", trading {where} 50-day average." if "sma_50_slope" in tm else "."
        out.append({"stance": stance, "agent": "trend", "text": text, "evidence": ev})
    else:
        what = "has no clear direction" if label == "sideways" else f"leans to a {label}, but prices follow the line only loosely"
        out.append({"stance": "neutral", "agent": "trend", "text": f"Six-month price action {what} ({tm['window_return']:+.1%} over the window).",
                    "evidence": ev[:2]})
    r = tm.get("rsi_14")
    if r is not None and (r >= 70 or r <= 30):
        side = "stretched after a run-up" if r >= 70 else "depressed after a sell-off"
        out.append({"stance": "neutral", "agent": "trend", "text": f"An RSI of {r:.0f} suggests the price is {side}; such readings often fade.",
                    "evidence": trend_rules.fid(trend, "rsi_14")})
    return out


def find_conflicts(financial: dict, news: dict, risks: list[dict], trend: dict | None = None) -> list[dict]:
    m = financial.get("metrics", {})
    price = financial.get("price", {})
    tone = news.get("tone", {})
    out: list[dict] = []

    def add(title, a_agent, a_claim, a_ev, b_agent, b_claim, b_ev):
        out.append({
            "title": title,
            "a": {"agent": a_agent, "claim": a_claim, "evidence": a_ev},
            "b": {"agent": b_agent, "claim": b_claim, "evidence": b_ev},
        })

    rg, roe, pe = m.get("revenue_growth"), m.get("roe"), m.get("pe")
    r1 = price.get("return_1y")
    neg_news = [n["id"] for n in news.get("items", []) if n.get("sentiment") == "negative"][:3]
    pos_news = [n["id"] for n in news.get("items", []) if n.get("sentiment") == "positive"][:3]
    high_risks = [r for r in risks if r["severity"] == "high"]

    if rg is not None and rg > 0.08 and tone.get("total", 0) >= 5 and tone.get("net", 0) <= -0.15:
        add("Results are growing, but the news is not",
            "financial", f"Revenue grew {rg:.1%} last year.", _fid(financial, "revenue_growth"),
            "news", f"{tone['negative']} of {tone['total']} recent headlines are negative.", neg_news)
    if roe is not None and roe > 0.15 and r1 is not None and r1 < -0.10:
        add("Strong returns on capital, falling share price",
            "financial", f"Return on equity is {roe:.1%}.", _fid(financial, "roe"),
            "financial", f"The share price fell {abs(r1):.0%} over the year.", _fid(financial, "return_1y"))
    if pe is not None and pe > 35 and rg is not None and rg < 0.10:
        add("Priced for growth that is not showing up yet",
            "financial", f"The market pays {pe:.0f}x earnings.", _fid(financial, "pe"),
            "financial", f"Revenue grew only {rg:.1%}.", _fid(financial, "revenue_growth"))
    ni_g, fcf = m.get("net_income_growth"), m.get("free_cash_flow")
    if ni_g is not None and ni_g > 0.10 and fcf is not None and fcf < 0:
        add("Profits rising while cash is going out",
            "financial", f"Net profit grew {ni_g:.1%}.", _fid(financial, "net_income_growth"),
            "risk", "Free cash flow was negative in the same year.", _fid(financial, "free_cash_flow"))
    if tone.get("total", 0) >= 5 and tone.get("net", 0) >= 0.2 and high_risks:
        add("Upbeat coverage despite high-severity risks",
            "news", f"{tone['positive']} of {tone['total']} headlines are positive.", pos_news,
            "risk", f"{len(high_risks)} high-severity {'risk' if len(high_risks) == 1 else 'risks'}: {', '.join(r['title'].lower() for r in high_risks)}.",
            [r["id"] for r in high_risks])

    trend = trend or {}
    if trend.get("label") in ("uptrend", "downtrend") and trend.get("strength") in ("moderate", "strong"):
        tm = trend["metrics"]
        t_ev = trend_rules.fid(trend, "window_return") + trend_rules.fid(trend, "trend_annualised")
        t_claim = f"Prices moved {tm['window_return']:+.1%} over six months in a {trend['strength']} {trend['label']}."
        down = trend["label"] == "downtrend"
        if down and rg is not None and rg > 0.08:
            add("The business is growing, but the share price is trending down",
                "financial", f"Revenue grew {rg:.1%} last year.", _fid(financial, "revenue_growth"), "trend", t_claim, t_ev)
        if down and tone.get("total", 0) >= 5 and tone.get("net", 0) >= 0.2:
            add("Upbeat coverage, falling prices",
                "news", f"{tone['positive']} of {tone['total']} headlines are positive.", pos_news, "trend", t_claim, t_ev)
        if not down and tone.get("total", 0) >= 5 and tone.get("net", 0) <= -0.2:
            add("Prices rising despite negative coverage",
                "news", f"{tone['negative']} of {tone['total']} headlines are negative.", neg_news, "trend", t_claim, t_ev)
    return out


def stance_balance(signals: list[dict]) -> dict:
    bull = sum(s["stance"] == "bull" for s in signals)
    bear = sum(s["stance"] == "bear" for s in signals)
    neutral = sum(s["stance"] == "neutral" for s in signals)
    return {"bull": bull, "bear": bear, "neutral": neutral}
