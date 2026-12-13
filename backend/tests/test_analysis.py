from app.analysis import financials as fin
from app.analysis import risk, sentiment, thesis
from app.report import fmt_value
from app.sources.market import normalise_ticker


def _statements(**overrides):
    inc = {
        "2026-03-31": {"Total Revenue": 1200.0, "Operating Income": 240.0, "Net Income": 150.0, "EBITDA": 300.0, "EBIT": 240.0, "Interest Expense": 20.0},
        "2025-03-31": {"Total Revenue": 1000.0, "Operating Income": 180.0, "Net Income": 120.0, "EBITDA": 250.0},
        "2024-03-31": {"Total Revenue": 900.0, "Net Income": 100.0},
        "2023-03-31": {"Total Revenue": 800.0, "Net Income": 90.0},
    }
    bal = {"2026-03-31": {"Stockholders Equity": 1000.0, "Total Debt": 300.0, "Net Debt": 200.0,
                          "Current Assets": 500.0, "Current Liabilities": 400.0}}
    cf = {"2026-03-31": {"Free Cash Flow": 120.0}}
    data = {"income": inc, "balance": bal, "cashflow": cf, "retrieved_at": "2026-12-07T00:00:00+00:00"}
    data.update(overrides)
    return data


def _prices(market_cap=3000.0):
    closes = [{"date": f"2026-01-{i:02d}", "close": 100.0 + i} for i in range(1, 29)]
    return {"closes": closes, "market_cap": market_cap, "currency": "INR"}


def test_ratios_are_computed_from_line_items():
    result = fin.analyse("TEST.NS", _statements(), _prices())
    m = result["metrics"]
    assert round(m["revenue_growth"], 4) == 0.2
    assert round(m["revenue_cagr_3y"], 4) == round((1200 / 800) ** (1 / 3) - 1, 4)
    assert m["operating_margin"] == 0.2
    assert m["roe"] == 0.15
    assert m["debt_to_equity"] == 0.3
    assert m["current_ratio"] == 1.25
    assert m["interest_coverage"] == 12.0
    assert m["pe"] == 20.0
    assert m["ev_to_ebitda"] == (3000 + 200) / 300


def test_every_fact_has_a_source_and_unique_id():
    facts = fin.analyse("TEST.NS", _statements(), _prices())["facts"]
    assert len({f["id"] for f in facts}) == len(facts)
    assert all(f["source"] and f["url"] and f["retrieved_at"] for f in facts)


def test_missing_line_items_are_skipped_not_guessed():
    stmts = _statements(balance={}, cashflow={})
    result = fin.analyse("TEST.NS", stmts, _prices(market_cap=None))
    keys = {f["key"] for f in result["facts"]}
    assert "debt_to_equity" not in keys and "pe" not in keys
    assert result["metrics"]["roe"] is None


def test_risk_register_flags_leverage_and_orders_by_severity():
    financial = {"metrics": {"debt_to_equity": 1.4, "current_ratio": 0.9}, "facts": [], "price": {}}
    items = risk.build_register(financial, {"tone": {}})
    assert [i["severity"] for i in items] == ["high", "medium"]
    assert items[0]["id"] == "R1"


def test_conflict_surfaced_when_growth_meets_negative_news():
    financial = {"metrics": {"revenue_growth": 0.2}, "facts": [], "price": {}}
    news = {"tone": {"total": 6, "net": -0.5, "negative": 4, "positive": 1}, "items": []}
    conflicts = thesis.find_conflicts(financial, news, [])
    assert conflicts and conflicts[0]["a"]["agent"] == "financial" and conflicts[0]["b"]["agent"] == "news"


def test_headline_scoring():
    assert sentiment.score_headline("Profit surges to record high")[0] == "positive"
    assert sentiment.score_headline("Shares plunge after SEBI probe")[0] == "negative"
    assert sentiment.score_headline("Company to hold AGM on Friday")[0] == "neutral"


def test_ticker_normalisation_and_formatting():
    assert normalise_ticker(" tcs ") == "TCS.NS"
    assert normalise_ticker("RELIANCE.BO") == "RELIANCE.BO"
    assert fmt_value(1e11, "currency", "INR") == "₹10,000 cr"
    assert fmt_value(0.1234, "pct") == "12.3%"


def test_lender_metrics_are_dropped():
    result = fin.analyse("BANK.NS", _statements(), _prices())
    fin.drop_for_lenders(result)
    keys = {f["key"] for f in result["facts"]}
    assert "debt_to_equity" not in keys and "free_cash_flow" not in keys
    assert all(r["category"] not in ("Debt", "Liquidity", "Cash flow") for r in risk.build_register(result, {"tone": {}}))


def test_excluding_headlines_recomputes_tone():
    from app.analysis import review
    news = {"items": [{"id": "N1", "sentiment": "negative"}, {"id": "N2", "sentiment": "positive"}, {"id": "N3", "sentiment": "negative"}]}
    out = review.exclude_news(news, ["N1", "N3", "N9"])
    assert out["excluded"] == ["N1", "N3"]
    assert out["tone"]["negative"] == 0 and out["tone"]["positive"] == 1
    assert [n["id"] for n in review.active_news(out)["items"]] == ["N2"]


def test_flagged_evidence_removes_dependent_points():
    from app.analysis import review
    signals = [{"evidence": ["F1"]}, {"evidence": ["F2", "N1"]}, {"evidence": []}]
    conflicts = [{"a": {"evidence": ["F2"]}, "b": {"evidence": ["N1"]}}]
    kept, kept_conflicts = review.drop_flagged(signals, conflicts, {"F2"})
    assert kept == [{"evidence": ["F1"]}, {"evidence": []}] and kept_conflicts == []


def test_structural_break_is_flagged_and_skips_cagr():
    stmts = _statements()
    stmts["income"]["2024-03-31"]["Total Revenue"] = 9000.0  # demerger-sized drop afterwards
    result = fin.analyse("TEST.NS", stmts, _prices())
    assert result["metrics"]["structural_break"] == "FY2024 to FY2025"
    assert "revenue_cagr_3y" not in {f["key"] for f in result["facts"]}
    assert any(r["category"] == "Data" for r in risk.build_register(result, {"tone": {}}))
    assert fmt_value(-1.284e10, "currency", "INR") == "-₹1,284 cr"


def test_statements_filed_in_dollars_are_converted_before_valuation():
    # Infosys trades in rupees, but Yahoo carries its statements in US dollars.
    usd = _statements(currency="USD")
    fx = {"from": "USD", "to": "INR", "rate": 90.0, "date": "2026-12-11"}
    result = fin.analyse("INFY.NS", usd, _prices(market_cap=3000.0 * 90), fx)
    m, facts = result["metrics"], {f["key"]: f for f in result["facts"]}
    assert m["revenue"] == 1200.0 * 90 and result["years"][0]["revenue"] == 1200.0 * 90
    assert m["operating_margin"] == 0.2 and m["roe"] == 0.15  # ratios are unchanged
    assert m["pe"] == 20.0  # same as a rupee filer, not 90 times too high
    assert "converted from USD at 90.00 INR per USD" in facts["revenue"]["source"]

    # Without an exchange rate, amounts and valuation ratios are left out instead of mislabelled.
    result = fin.analyse("INFY.NS", usd, _prices(market_cap=3000.0 * 90), None)
    keys = {f["key"] for f in result["facts"]}
    assert not keys & {"revenue", "net_income", "net_debt", "free_cash_flow", "pe", "pb", "ev_to_ebitda"}
    assert {"operating_margin", "roe", "revenue_growth"} <= keys


def test_llm_falls_back_to_fast_model_when_busy(monkeypatch):
    import httpx
    from app import config, llm

    monkeypatch.setattr(config, "LLM_DISABLED", False)
    monkeypatch.setattr(config, "LLM_PURPOSES", {"thesis"})
    monkeypatch.setattr(config, "LLM_MIN_INTERVAL", 0)
    monkeypatch.setattr(config, "LLM_MODEL", "main")
    monkeypatch.setattr(config, "LLM_MODEL_FAST", "fast")
    calls = []

    def fake_post(url, headers, json, timeout):
        calls.append(json["model"])
        request = httpx.Request("POST", url)
        if json["model"] == "main":
            return httpx.Response(503, request=request)
        return httpx.Response(200, request=request, json={"choices": [{"message": {"content": '{"summary": "ok"}'}}]})

    monkeypatch.setattr(llm.httpx, "post", fake_post)
    monkeypatch.setattr(llm, "RETRY_DELAY", 0)
    assert llm.complete_json("x", purpose="thesis") == {"summary": "ok"}
    assert calls == ["main", "main", "fast"]  # one retry on the main model, then the fast one


def test_llm_uses_extra_fallback_models(monkeypatch):
    import httpx
    from app import config, llm

    monkeypatch.setattr(config, "LLM_DISABLED", False)
    monkeypatch.setattr(config, "LLM_PURPOSES", {"news"})
    monkeypatch.setattr(config, "LLM_MIN_INTERVAL", 0)
    monkeypatch.setattr(config, "LLM_MODEL_FAST", "fast")
    monkeypatch.setattr(config, "LLM_FALLBACK_MODELS", ["spare"])
    monkeypatch.setattr(llm, "RETRY_DELAY", 0)
    calls = []

    def fake_post(url, headers, json, timeout):
        calls.append(json["model"])
        request = httpx.Request("POST", url)
        if json["model"] != "spare":
            return httpx.Response(503, request=request)
        return httpx.Response(200, request=request, json={"choices": [{"message": {"content": '{"items": []}'}}]})

    monkeypatch.setattr(llm.httpx, "post", fake_post)
    assert llm.complete_json("x", purpose="news", fast=True) == {"items": []}
    assert calls == ["fast", "fast", "spare"]


def test_timeouts_move_on_and_backup_provider_answers_last(monkeypatch):
    import httpx
    from app import config, llm

    monkeypatch.setattr(config, "LLM_DISABLED", False)
    monkeypatch.setattr(config, "LLM_PURPOSES", {"thesis"})
    monkeypatch.setattr(config, "LLM_MIN_INTERVAL", 0)
    monkeypatch.setattr(config, "LLM_MODEL", "main")
    monkeypatch.setattr(config, "LLM_MODEL_FAST", "fast")
    monkeypatch.setattr(config, "LLM_FALLBACK_MODELS", [])
    monkeypatch.setattr(config, "LLM_BASE_URL", "https://primary")
    monkeypatch.setattr(config, "LLM_BACKUP_BASE_URL", "https://backup")
    monkeypatch.setattr(llm, "RETRY_DELAY", 0)
    monkeypatch.setattr(llm, "_backup_last", float("-inf"))
    calls = []

    def fake_post(url, headers, json, timeout):
        calls.append((url.split("/")[2], json["model"]))
        request = httpx.Request("POST", url)
        if url.startswith("https://primary"):
            raise httpx.ReadTimeout("slow", request=request)
        assert "reasoning_effort" not in json and not headers
        return httpx.Response(200, request=request, json={"choices": [{"message": {"content": '{"summary": "backup"}'}}]})

    monkeypatch.setattr(llm.httpx, "post", fake_post)
    assert llm.complete_json("x", purpose="thesis") == {"summary": "backup"}
    assert calls[-1] == ("backup", config.LLM_BACKUP_MODEL)
    assert [c for c in calls if c[0] == "primary"] == [("primary", "main")] * 2 + [("primary", "fast")] * 2
    # Used again within 45 seconds: skipped, so the caller falls back to rules.
    assert llm.complete_json("x", purpose="thesis") is None


def test_postgres_pool_checks_connections_before_use(monkeypatch):
    # Neon drops idle connections; a pooled one must be checked before use or the next request fails.
    import psycopg_pool
    from app import config, db

    seen = {}

    class FakePool:
        check_connection = psycopg_pool.ConnectionPool.check_connection

        def __init__(self, conninfo, **kwargs):
            seen.update(kwargs)

    monkeypatch.setattr(psycopg_pool, "ConnectionPool", FakePool)
    monkeypatch.setattr(config, "DATABASE_URL", "postgresql://example/db")
    db.pool.cache_clear()
    try:
        db.pool()
    finally:
        db.pool.cache_clear()
    assert seen["check"] is psycopg_pool.ConnectionPool.check_connection
    assert seen["max_idle"] < 300  # retire idle connections before Neon's 5-minute suspend


def test_report_downloads_as_a_pdf_with_rupee_figures():
    from app.report_pdf import render_pdf

    financial = fin.analyse("TEST.NS", _statements(), _prices())
    state = {
        "request": {"objective": "understand its financial health", "timeframe": "3 months"},
        "company": {"name": "Test Industries", "ticker": "TEST.NS", "sector": "Industrials"},
        "financial": {**financial, "summary": "Revenue grew 20% [F3]."},
        "news": {"items": [{"id": "N1", "title": "Test wins an order", "url": "https://example.com", "publisher": "Wire",
                            "sentiment": "positive", "excluded": True}], "summary": ""},
        "risk": {"items": [], "summary": "", "challenges": []},
        "thesis": {"summary": "A steady business.", "signals": [{"stance": "bull", "text": "Revenue grew.", "evidence": ["F3"]}]},
        "reviews": [{"at": "2026-12-13T10:00:00", "decision": "approve", "note": "Checked.", "excluded_news": ["N1"],
                     "flags": [{"id": "F18", "note": "Looks wrong."}]}],
    }
    pdf = render_pdf(state)
    assert pdf.startswith(b"%PDF") and len(pdf) > 5000
