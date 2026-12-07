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
