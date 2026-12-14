"""The research workflow as a LangGraph state machine.

    plan -> [financial || news || trend] -> risk -> request_review -> human_review (pause)
                                                                       |-- approve -> thesis_report -> END
                                                                       |-- rerun   -> any of financial, news, trend
                                                                       '-- reject  -> END

Each parallel agent writes only its own state key, so no reducer is needed to merge them; LangGraph
would reject two parallel writes to one key, which keeps an agent from overwriting another's findings.
"""

import json
import logging
import sqlite3
from datetime import datetime, timezone
from typing import Literal, TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.config import get_config
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from app import config, llm, store
from app.analysis import financials as fin
from app.analysis import review as review_rules
from app.analysis import risk as risk_rules
from app.analysis import sentiment, thesis
from app.analysis import trend as trend_rules
from app.config import DATA_DIR
from app.report import fmt_value, render_markdown
from app.sources import market, news as news_source

log = logging.getLogger(__name__)
AGENTS = ("financial", "news", "trend")  # the analysts that run in parallel and can be re-run

TIMEFRAME_DAYS = {"1 month": 30, "3 months": 90, "6 months": 180, "1 year": 365}


class ResearchState(TypedDict, total=False):
    request: dict
    company: dict
    plan: list[dict]
    financial: dict
    news: dict
    trend: dict  # added with the technical-trend agent; absent in runs made before it
    risk: dict
    reviews: list[dict]
    rerun: list[str]
    news_query: str
    thesis: dict
    report: dict
    outcome: str


def short_name(name: str) -> str:
    return news_source.LEGAL_SUFFIX.sub("", name).strip()


def _run_id() -> str:
    return get_config()["configurable"]["thread_id"]


def _log(agent: str, kind: str, message: str, detail: dict | None = None):
    store.log_event(_run_id(), agent, kind, message, detail)


def _known_ids(state: ResearchState) -> set[str]:
    ids = {f["id"] for f in state.get("financial", {}).get("facts", [])}
    ids |= {n["id"] for n in state.get("news", {}).get("items", [])}
    ids |= {r["id"] for r in state.get("risk", {}).get("items", [])}
    ids |= {f["id"] for f in (state.get("trend") or {}).get("facts", [])}
    return ids


def _facts_for_prompt(financial: dict, currency: str | None = None) -> str:
    # Formatted values (9.6%, ₹1,057,219 cr) so the model quotes them as readers expect.
    cur = currency or financial.get("currency")
    return "\n".join(
        f"{f['id']}: {f['label']} = {fmt_value(f['value'], f['unit'], cur)} ({f['period']})" for f in financial.get("facts", [])
    )


# ---------------------------------------------------------------- agents


def plan(state: ResearchState) -> ResearchState:
    req = state["request"]
    _log("orchestrator", "started", f"Received request for {req['ticker']}")
    company = market.lookup_company(req["ticker"])
    steps = [
        {"agent": "financial", "task": "Read the last four annual statements, compute ratios and valuation multiples", "after": []},
        {"agent": "news", "task": f"Collect coverage from the last {req['timeframe']} and score its tone", "after": []},
        {"agent": "trend", "task": "Read six months of daily closes and describe the price trend", "after": []},
        {"agent": "risk", "task": "Build a risk register and challenge the other findings", "after": list(AGENTS)},
        {"agent": "human", "task": "Analyst validates findings before the thesis is written", "after": ["risk"]},
        {"agent": "thesis", "task": "Write bull, bear and neutral cases, surface conflicts, assemble the report", "after": ["human"]},
    ]
    store.update_run(_run_id(), company=company["name"])
    _log("orchestrator", "done", f"Planned research on {company['name']}; financial, news and trend agents run in parallel",
         {"company": company, "plan": steps})
    return {"company": company, "plan": steps, "reviews": [], "news_query": f"{short_name(company['name'])} share"}


def financial_agent(state: ResearchState) -> ResearchState:
    ticker = state["request"]["ticker"]
    _log("financial", "started", "Fetching income statement, balance sheet, cash flow and prices")
    statements = market.fetch_financials(ticker)
    prices = market.fetch_prices(ticker)
    if not statements["income"]:
        raise ValueError(f"No financial statements were found for {ticker}. Check the symbol, for example TCS or INFY.")
    reported, shown = statements.get("currency"), prices.get("currency")
    fx = market.fetch_fx_rate(reported, shown) if reported and shown and reported != shown else None
    result = fin.analyse(ticker, statements, prices, fx)
    if state["company"].get("sector") == "Financial Services":
        fin.drop_for_lenders(result)
    m = result["metrics"]

    summary = None
    reply = llm.complete_json(
        "Write a short financial summary (3-4 sentences) for an analyst, citing fact IDs in square brackets.\n"
        f"Company: {state['company']['name']} ({ticker}), currency {result.get('currency')}.\n"
        f"Facts:\n{_facts_for_prompt(result)}\n"
        'Return {"summary": "..."}',
        purpose="financial",
    )
    if reply and isinstance(reply.get("summary"), str):
        summary = reply["summary"].strip()
    if not summary:
        parts = []
        if m.get("revenue_growth") is not None:
            parts.append(f"Revenue changed {m['revenue_growth']:+.1%} year on year")
        if m.get("operating_margin") is not None:
            parts.append(f"operating margin was {m['operating_margin']:.1%}")
        if m.get("roe") is not None:
            parts.append(f"return on equity {m['roe']:.1%}")
        if m.get("debt_to_equity") is not None:
            parts.append(f"debt stood at {m['debt_to_equity']:.2f}x equity")
        summary = (", ".join(parts) + ".") if parts else "Statements were retrieved but key line items were not reported."
        summary = summary[0].upper() + summary[1:]

    result["summary"] = summary
    closes = prices.get("closes", [])
    result["series"] = closes[::3] + closes[-1:] if closes else []
    converted = ""
    if result.get("fx"):
        converted = f"; statements filed in {reported}, converted at {result['fx']['rate']:.2f} {shown} per {reported}"
    elif reported and shown and reported != shown:
        converted = f"; statements filed in {reported} and no exchange rate was available, so amounts and valuation ratios are left out"
    _log("financial", "done",
         f"Computed {len(result['facts'])} figures from {len(result['years'])} annual reports{converted}",
         {"event": "financial_analysis_done"})
    return {"financial": result}


def news_agent(state: ResearchState) -> ResearchState:
    req, company = state["request"], state["company"]
    days = TIMEFRAME_DAYS.get(req["timeframe"], 90)
    query = state.get("news_query") or company["name"]
    _log("news", "started", f"Searching Google News and Yahoo Finance for “{query}”")

    raw = news_source.fetch_google_news(query, days=days, limit=30) + market.fetch_yahoo_news(req["ticker"])
    keywords = news_source.keywords(company["name"], req["ticker"], query)
    seen, items = set(), []
    for item in raw:
        key = item["title"].lower()[:80]
        if key in seen or not news_source.is_relevant(item, keywords):
            continue
        seen.add(key)
        items.append(item)
    items.sort(key=lambda n: n.get("published") or "", reverse=True)
    items = items[:16]
    for i, item in enumerate(items, 1):
        item["id"] = f"N{i}"
        item["sentiment"], item["score"] = sentiment.score_headline(f"{item['title']} {item['summary']}")
        item["scored_by"] = "lexicon"

    summary, themes = None, []
    if items:
        listing = "\n".join(f"{n['id']}: {llm.untrusted(n['title'])}" for n in items)
        reply = llm.complete_json(
            f"Classify the tone of each headline about {company['name']} for its shareholders as positive, negative or neutral, "
            "then summarise the coverage in 2-3 sentences citing headline IDs in square brackets and list up to 4 recurring themes.\n"
            f"{listing}\n"
            'Return {"items": [{"id": "N1", "sentiment": "positive"}], "summary": "...", "themes": ["..."]}',
            purpose="news",
            fast=True,
        )
        if reply:
            labels = {
                x.get("id"): x.get("sentiment")
                for x in reply.get("items", [])
                if isinstance(x, dict) and x.get("sentiment") in {"positive", "negative", "neutral"}
            }
            for item in items:
                if item["id"] in labels:
                    item["sentiment"], item["scored_by"] = labels[item["id"]], "model"
            if isinstance(reply.get("summary"), str):
                summary = reply["summary"].strip()
            themes = [t for t in reply.get("themes", []) if isinstance(t, str)][:4]

    tone = sentiment.tally(items)
    if not summary:
        summary = (
            f"Found {tone['total']} recent stories: {tone['positive']} positive, {tone['negative']} negative and "
            f"{tone['neutral']} neutral by headline tone." if items else "No recent coverage was found for this period."
        )
    _log("news", "done", f"Scored {tone['total']} stories; net tone {tone['net']:+.2f}", {"event": "news_analysis_done"})
    return {"news": {"items": items, "tone": tone, "summary": summary, "themes": themes, "query": query, "days": days}}


def trend_agent(state: ResearchState) -> ResearchState:
    """Technical trend over six months of the daily closes the financial agent also uses (fetched once, then cached)."""
    ticker = state["request"]["ticker"]
    days = config.TREND_WINDOW_DAYS
    _log("trend", "started", f"Reading the last {days} days of daily closes")
    try:
        prices = market.fetch_prices(ticker)
    except Exception:
        # The provider's error can carry request details; keep it in the server log, not in the run.
        log.warning("trend: price history failed for %s", ticker, exc_info=True)
        prices = None
    if prices is None:
        result = trend_rules.unavailable("the price history could not be loaded from Yahoo Finance")
    else:
        result = trend_rules.analyse(
            prices.get("closes") if isinstance(prices, dict) else None, ticker=ticker,
            today=datetime.now(timezone.utc).date(), retrieved_at=(prices.get("retrieved_at") if isinstance(prices, dict) else None) or market.now_iso(),
            url=market.quote_url(ticker, "history"), window_days=days, min_points=config.TREND_MIN_POINTS,
        )
    currency = prices.get("currency") if isinstance(prices, dict) else None
    result["currency"] = currency
    fmt = lambda f: fmt_value(f["value"], f["unit"], currency)
    source = "rules"
    if result["status"] == "unavailable":
        _log("trend", "alert", f"Trend analysis unavailable: {result['reason']}", {"event": "trend_unavailable"})
    else:
        reply = llm.complete_json(
            "You are the technical-trend reviewer. In 2 sentences, describe what the share price of "
            f"{llm.untrusted(state['company']['name'])} did over the window below, for an analyst. Cite figure IDs in square brackets, "
            "for example [T2]. Quote only numbers that appear in the figures. Describe; do not forecast prices or recommend any action.\n"
            f"Rule-based reading: {result['label']}" + (f", {result['strength']}" if result["strength"] else "") + "\n"
            f"Data notes: {' '.join(result['notes']) or 'none'}\n"
            f"Figures:\n{_facts_for_prompt(result, currency)}\n"
            'Return {"summary": "..."}',
            purpose="trend",
            fast=True,
        )
        summary, why = trend_rules.check_summary(reply, result) if reply is not None else (None, None)
        if summary:
            result["summary"], source = summary, "model"
        else:
            result["summary"] = trend_rules.rule_summary(result, fmt)
            if why:
                _log("trend", "alert", f"Model summary rejected ({why}); used the rule-based summary", {"event": "trend_summary_rejected"})
        if result["status"] == "partial":
            _log("trend", "alert", "Trend is based on partial data: " + " ".join(result["notes"]), {"event": "trend_partial"})
    result["summary_by"] = source
    reading = "no reading" if not result["label"] else result["label"] if result["label"] == "sideways" else f"{result['strength']} {result['label']}"
    sessions = (result.get("window") or {}).get("sessions", 0)
    _log("trend", "done", f"Six-month trend: {reading} from {sessions} daily closes ({result['status']})",
         {"event": "trend_analysis_done", "status": result["status"], "label": result["label"]})
    return {"trend": result}


def risk_agent(state: ResearchState) -> ResearchState:
    _log("risk", "started", "Checking leverage, liquidity, cash flow, valuation, market and sentiment risks")
    financial, news, trend = state.get("financial", {}), state.get("news", {}), state.get("trend") or {}
    items = risk_rules.build_register(financial, news, trend)
    challenges, summary = [], None
    reply = llm.complete_json(
        "You are the risk reviewer. Given the facts, the news summary and the rule-based risk register, write a 2-3 sentence "
        "risk summary and up to 3 challenges to assumptions an optimistic reader might make. Cite fact, news or risk IDs "
        "in square brackets, for example [F3] or [F3, N2].\n"
        f"Facts:\n{_facts_for_prompt(financial)}\n"
        f"Price trend facts:\n{_facts_for_prompt(trend, trend.get('currency')) or 'not available'}\n"
        f"News summary: {llm.untrusted(news.get('summary', ''))}\n"
        f"Risk register: {json.dumps([{k: r[k] for k in ('id', 'severity', 'title', 'detail')} for r in items])}\n"
        'Return {"summary": "...", "challenges": [{"text": "...", "evidence": ["F3"]}]}',
        purpose="risk",
    )
    known = _known_ids(state) | {r["id"] for r in items}
    if reply:
        summary = reply.get("summary") if isinstance(reply.get("summary"), str) else None
        for ch in reply.get("challenges", [])[:3]:
            if isinstance(ch, dict) and isinstance(ch.get("text"), str):
                challenges.append({"text": ch["text"], "evidence": [e for e in ch.get("evidence", []) if e in known]})
    high = [r for r in items if r["severity"] == "high"]
    if not summary:
        summary = (
            f"{len(items)} {'risk' if len(items) == 1 else 'risks'} flagged, {len(high)} high severity." if items else "No rule-based risk thresholds were breached."
        )
    if high:
        _log("risk", "alert", f"{len(high)} high-severity {'risk' if len(high) == 1 else 'risks'}: " + "; ".join(r["title"] for r in high),
             {"event": "risk_alert"})
    _log("risk", "done", f"Risk register has {len(items)} {'item' if len(items) == 1 else 'items'}")
    return {"risk": {"items": items, "summary": summary, "challenges": challenges}, "rerun": []}


def request_review(state: ResearchState) -> ResearchState:
    _log("orchestrator", "review", "Paused for analyst review of findings", {"event": "human_approval_needed"})
    return {}


def human_review(state: ResearchState) -> ResearchState:
    decision = interrupt({"kind": "findings_validation"})
    known = _known_ids(state)
    flags = [
        {"id": f["id"], "note": (f.get("note") or "").strip()[:300]}
        for f in decision.get("flags", [])
        if isinstance(f, dict) and f.get("id") in known
    ]
    news_ids = {n["id"] for n in state.get("news", {}).get("items", [])}
    excluded = [i for i in decision.get("excluded_news", []) if i in news_ids]
    review = {
        "decision": decision.get("decision"),
        "note": (decision.get("note") or "").strip(),
        "agents": [a for a in decision.get("agents", []) if a in AGENTS],
        "flags": flags,
        "excluded_news": excluded,
        "at": market.now_iso(),
    }
    reviews = [*state.get("reviews", []), review]
    update: ResearchState = {"reviews": reviews}
    note = f": {review['note']}" if review["note"] else ""
    if review["decision"] == "rerun":
        agents = review["agents"] or list(AGENTS)
        update["rerun"] = agents
        if decision.get("news_query"):
            update["news_query"] = decision["news_query"].strip()
        _log("human", "decision", f"Asked to re-run {', '.join(agents)}{note}")
    elif review["decision"] == "reject":
        update["outcome"] = "rejected"
        _log("human", "decision", f"Rejected the findings{note}")
    else:
        if excluded:
            news = review_rules.exclude_news(state["news"], excluded)
            risk = state.get("risk", {})
            items = risk_rules.build_register(state.get("financial", {}), review_rules.active_news(news), state.get("trend") or {})
            update["news"] = news
            update["risk"] = {**risk, "items": items}
            _log("human", "decision", f"Excluded {len(excluded)} {'headline' if len(excluded) == 1 else 'headlines'} "
                 f"({', '.join(excluded)}); tone and risks recomputed")
        for f in flags:
            _log("human", "decision", f"Flagged {f['id']} as unreliable" + (f": {f['note']}" if f["note"] else ""))
        _log("human", "decision", f"Approved the findings{note}")
    return update


def route_review(state: ResearchState) -> list[str] | Literal["thesis_report", "__end__"]:
    last = state["reviews"][-1]
    if last["decision"] == "rerun":
        return state["rerun"]
    if last["decision"] == "reject":
        return END
    return "thesis_report"


def thesis_report(state: ResearchState) -> ResearchState:
    _log("thesis", "started", "Weighing bull and bear evidence and checking for conflicts between agents")
    financial, risk, trend = state.get("financial", {}), state.get("risk", {}), state.get("trend") or {}
    news = review_rules.active_news(state.get("news", {}))
    reviews = state.get("reviews", [])
    flagged = {f["id"] for r in reviews for f in r.get("flags", [])}
    signals = thesis.build_signals(financial, news, risk.get("items", []), trend)
    conflicts = thesis.find_conflicts(financial, news, risk.get("items", []), trend)
    signals, conflicts = review_rules.drop_flagged(signals, conflicts, flagged)
    balance = thesis.stance_balance(signals)
    notes = [r["note"] for r in reviews if r.get("note")]
    notes += [f"{f['id']} flagged as unreliable: {f['note'] or 'no reason given'}" for r in reviews for f in r.get("flags", [])]

    summary, questions = None, []
    reply = llm.complete_json(
        f"Objective from the analyst: {llm.untrusted(state['request']['objective'])}\n"
        f"Analyst review notes: {llm.untrusted(' | '.join(notes) or 'none')}\n"
        f"Company: {state['company']['name']}\n"
        f"Signals: {json.dumps(signals)}\nConflicts: {json.dumps(conflicts)}\n"
        "Write a balanced 3-4 sentence overview that presents the competing views without picking a side, citing IDs in "
        "square brackets, and up to 3 open questions the analyst should investigate next.\n"
        'Return {"summary": "...", "questions": ["..."]}',
        purpose="thesis",
        max_wait=50,  # runs after human review, so a short wait for the rate limit is acceptable
    )
    if reply:
        summary = reply.get("summary") if isinstance(reply.get("summary"), str) else None
        questions = [q for q in reply.get("questions", []) if isinstance(q, str)][:3]
    if not summary:
        plural = lambda n, one, many: f"{n} {one if n == 1 else many}"
        summary = (
            f"The evidence splits {plural(balance['bull'], 'supporting point', 'supporting points')} against "
            f"{plural(balance['bear'], 'cautionary one', 'cautionary ones')}"
            + (f", with {plural(len(conflicts), 'place', 'places')} where the agents disagree." if conflicts else ".")
            + " Weigh these against the objective before drawing a conclusion."
        )
    result = {"signals": signals, "conflicts": conflicts, "balance": balance, "summary": summary, "questions": questions}
    state_for_report = {**state, "thesis": result}
    report = {"markdown": render_markdown(state_for_report), "generated_at": market.now_iso()}
    if conflicts:
        _log("thesis", "alert", f"{len(conflicts)} {'conflict' if len(conflicts) == 1 else 'conflicts'} between agents surfaced in the report")
    _log("thesis", "done", f"Report ready: {balance['bull']} bull, {balance['bear']} bear, {balance['neutral']} neutral points",
         {"event": "report_ready"})
    return {"thesis": result, "report": report, "outcome": "completed"}


# ---------------------------------------------------------------- wiring


def build_graph():
    g = StateGraph(ResearchState)
    g.add_node("plan", plan)
    g.add_node("financial", financial_agent)
    g.add_node("news", news_agent)
    g.add_node("trend", trend_agent)
    g.add_node("risk", risk_agent)
    g.add_node("request_review", request_review)
    g.add_node("human_review", human_review)
    g.add_node("thesis_report", thesis_report)

    g.add_edge(START, "plan")
    g.add_edge("plan", "financial")
    g.add_edge("plan", "news")
    g.add_edge("plan", "trend")
    # Separate edges so a re-run of just one agent still flows on to risk.
    g.add_edge("financial", "risk")
    g.add_edge("news", "risk")
    g.add_edge("trend", "risk")
    g.add_edge("risk", "request_review")
    g.add_edge("request_review", "human_review")
    g.add_conditional_edges("human_review", route_review, [*AGENTS, "thesis_report", END])
    g.add_edge("thesis_report", END)

    if config.DATABASE_URL:
        from langgraph.checkpoint.postgres import PostgresSaver

        from app.db import pool

        saver = PostgresSaver(pool())
        saver.setup()
    else:
        saver = SqliteSaver(sqlite3.connect(DATA_DIR / "checkpoints.db", check_same_thread=False))
    return g.compile(checkpointer=saver)
