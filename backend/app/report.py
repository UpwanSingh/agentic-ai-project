"""Markdown export of a finished run. The web view renders the same structured data."""

DISCLAIMER = (
    "This report was produced by an automated research tool for decision support. It is not investment advice "
    "and is not a recommendation to buy, sell or hold any security. Figures come from third-party sources that may "
    "be incomplete or delayed; verify them against company filings before relying on them."
)


def fmt_value(value, unit: str, currency: str | None = None) -> str:
    if value is None:
        return "not reported"
    if unit == "pct":
        return f"{value:.1%}"
    if unit == "x":
        return f"{value:.2f}x"
    if unit == "price":
        return f"{_symbol(currency)}{value:,.2f}"
    if unit == "currency":
        sym, sign, mag = _symbol(currency), "-" if value < 0 else "", abs(value)
        if currency == "INR":
            return f"{sign}{sym}{mag / 1e7:,.0f} cr"
        for div, suffix in ((1e12, "T"), (1e9, "B"), (1e6, "M")):
            if mag >= div:
                return f"{sign}{sym}{mag / div:,.2f}{suffix}"
        return f"{sign}{sym}{mag:,.0f}"
    return f"{value}"


TREND_STATUS = {"ok": "complete data", "partial": "partial data", "unavailable": "unavailable"}


def trend_reading(trend: dict) -> str:
    if not trend.get("label"):
        return "no reading"
    return trend["label"] if trend["label"] == "sideways" else f"{trend['strength']} {trend['label']}"


def trend_markdown(trend: dict | None) -> list[str]:
    """The price-trend section, or nothing for runs made before the trend agent existed."""
    if not trend:
        return []
    cur = trend.get("currency")
    lines = ["## Price trend, six months", "", f"Reading: {trend_reading(trend)} ({TREND_STATUS.get(trend['status'], trend['status'])})", "",
             trend.get("summary", ""), ""]
    lines += [f"- Note: {n}" for n in trend.get("notes", [])]
    lines += [f"- Gap: no closes between {g['after']} and {g['before']} ({g['missing_weekdays']} weekdays)" for g in trend.get("gaps", [])]
    if trend.get("notes") or trend.get("gaps"):
        lines.append("")
    if trend.get("facts"):
        lines += ["| ID | Figure | Value | Period | Basis |", "|---|---|---|---|---|"]
        lines += [f"| {f['id']} | {f['label']} | {fmt_value(f['value'], f['unit'], cur)} | {f['period'] or ''} | {f['basis']} |"
                  for f in trend["facts"]]
        lines.append("")
    return lines


def _symbol(currency: str | None) -> str:
    return {"INR": "₹", "USD": "$", "EUR": "€", "GBP": "£"}.get(currency or "", "")


def render_markdown(state: dict) -> str:
    req, company = state["request"], state["company"]
    fin, news, risk, th = state.get("financial", {}), state.get("news", {}), state.get("risk", {}), state.get("thesis", {})
    cur = fin.get("currency")
    lines = [
        f"# {company['name']} ({company['ticker']})",
        "",
        f"Objective: {req['objective']}  ",
        f"Timeframe: {req['timeframe']}  ",
        f"Sector: {company.get('sector') or 'not available'}, {company.get('industry') or ''}".rstrip(", "),
        "",
        "## Overview",
        "",
        th.get("summary", ""),
        "",
    ]

    for stance, heading in (("bull", "Bull case"), ("bear", "Bear case"), ("neutral", "Neutral or mixed")):
        points = [s for s in th.get("signals", []) if s["stance"] == stance]
        if points:
            lines += [f"## {heading}", ""]
            lines += [f"- {s['text']} [{', '.join(s['evidence'])}]" if s["evidence"] else f"- {s['text']}" for s in points]
            lines.append("")

    if th.get("conflicts"):
        lines += ["## Where the agents disagree", ""]
        for c in th["conflicts"]:
            lines += [
                f"**{c['title']}**",
                f"- {c['a']['agent'].title()}: {c['a']['claim']} [{', '.join(c['a']['evidence'])}]",
                f"- {c['b']['agent'].title()}: {c['b']['claim']} [{', '.join(c['b']['evidence'])}]",
                "",
            ]

    if th.get("questions"):
        lines += ["## Open questions", ""] + [f"- {q}" for q in th["questions"]] + [""]

    lines += ["## Financial summary", "", fin.get("summary", ""), "", "| ID | Figure | Value | Period | Basis |", "|---|---|---|---|---|"]
    for f in fin.get("facts", []):
        lines.append(f"| {f['id']} | {f['label']} | {fmt_value(f['value'], f['unit'], cur)} | {f['period'] or ''} | {f['basis']} |")
    lines.append("")

    lines += trend_markdown(state.get("trend"))

    lines += ["## Risk register", "", risk.get("summary", ""), ""]
    for r in risk.get("items", []):
        ev = f" [{', '.join(r['evidence'])}]" if r["evidence"] else ""
        lines.append(f"- **{r['id']} {r['title']}** ({r['severity']}, {r['category'].lower()}): {r['detail']}{ev}")
    for ch in risk.get("challenges", []):
        lines.append(f"- Challenge: {ch['text']}")
    lines.append("")

    lines += ["## News and sentiment", "", news.get("summary", ""), ""]
    for n in news.get("items", []):
        status = "excluded by analyst" if n.get("excluded") else n["sentiment"]
        lines.append(f"- {n['id']} ({status}) [{n['title']}]({n['url']}), {n['publisher']}, {(n.get('published') or '')[:10]}")
    lines.append("")

    reviews = state.get("reviews", [])
    if reviews:
        lines += ["## Analyst review", ""]
        for r in reviews:
            lines.append(f"- {r['at'][:16].replace('T', ' ')} UTC: {r['decision']}" + (f", “{r['note']}”" if r["note"] else ""))
            if r.get("excluded_news"):
                lines.append(f"  - Excluded headlines: {', '.join(r['excluded_news'])}")
            for f in r.get("flags", []):
                lines.append(f"  - Flagged {f['id']} as unreliable" + (f": {f['note']}" if f["note"] else "") + "; points relying on it were left out")
        lines.append("")

    lines += [
        "## Sources and limitations",
        "",
        f"Financial statements and prices: Yahoo Finance, retrieved {fin.get('facts', [{}])[0].get('retrieved_at', 'n/a') if fin.get('facts') else 'n/a'}. "
        "Ratios are computed by the tool from reported line items; definitions are listed with each figure. "
        "News: Google News and Yahoo Finance; tone is classified from headlines only."
        + (" Price trend: Yahoo Finance daily closes; indicators use only the closes returned, with gaps reported, not filled."
           if state.get("trend") else ""),
        "",
        DISCLAIMER,
        "",
    ]
    return "\n".join(lines)
