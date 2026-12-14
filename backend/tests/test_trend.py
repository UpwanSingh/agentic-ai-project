"""Unit, negative and boundary tests for the technical-trend analysis. Deterministic: fixed dates, no network."""

import copy
import threading
import time
from datetime import timedelta

import pytest

from app.analysis import financials as fin
from app.analysis import review, risk, thesis
from app.analysis import trend
from app.report import fmt_value, render_markdown
from app.sources import market
from tests.prices import END, series, weekdays_back, without
from tests.test_analysis import _prices, _statements

URL = "https://finance.yahoo.com/quote/TEST.NS/history"


def run(closes, today=END, **kw):
    return trend.analyse(closes, ticker="TEST.NS", today=today, retrieved_at="2026-12-11T10:00:00+00:00", url=URL, **kw)


def fmt(f):
    return fmt_value(f["value"], f["unit"], "INR")


def facts(result):
    return {f["key"]: f for f in result["facts"]}


# ---------------------------------------------------------------- normal data


def test_steady_rise_reads_as_a_strong_uptrend_with_cited_figures():
    r = run(series(drift=0.001))
    assert r["status"] == "ok" and r["notes"] == []
    assert (r["label"], r["strength"]) == ("uptrend", "strong")
    assert [f["id"] for f in r["facts"]] == [f"T{i}" for i in range(1, len(r["facts"]) + 1)]
    assert all(f["source"] and f["url"] == URL and f["basis"] == "computed" for f in r["facts"])
    # Only closes inside the 182-day window are used.
    assert r["window"]["start"] >= (END - timedelta(days=182)).isoformat()
    assert r["window"]["sessions"] == len(r["series"]) < 135


def test_steady_fall_reads_as_a_downtrend_and_flat_prices_as_sideways():
    down = run(series(drift=-0.001))
    flat = run(series(drift=0.0, wiggle=0.03))
    assert (down["label"], down["strength"]) == ("downtrend", "strong")
    assert (flat["label"], flat["strength"]) == ("sideways", None)


def test_indicators_match_hand_calculations():
    closes = [{"date": d.isoformat(), "close": 100.0 + i} for i, d in enumerate(weekdays_back(120))]
    f = facts(run(closes))
    assert f["last_close"]["value"] == 219.0
    assert f["sma_20"]["value"] == pytest.approx(sum(range(200, 220)) / 20)
    assert f["sma_50"]["value"] == pytest.approx(sum(range(170, 220)) / 50)
    assert f["rsi_14"]["value"] == 100.0  # no down days
    assert f["max_drawdown"]["value"] == 0.0
    assert f["from_high"]["value"] == 0.0
    assert f["window_return"]["value"] == pytest.approx(219 / 100 - 1, abs=1e-4)


def test_analysis_is_deterministic_and_never_modifies_its_input():
    closes = series()
    before = copy.deepcopy(closes)
    assert run(closes) == run(closes)
    assert closes == before


def test_rule_summary_is_grounded_in_the_figures():
    r = run(series())
    text = trend.rule_summary(r, fmt)
    assert trend.check_summary({"summary": text}, r) == (text, None)
    assert "uptrend" in text and "[T2]" in text


# ---------------------------------------------------------------- gaps and partial data


def test_a_missing_stretch_is_reported_as_a_gap_and_never_filled():
    full = series()
    holed = without(full, 60, 8)
    r = run(holed)
    assert r["status"] == "partial"
    assert len(r["gaps"]) == 1 and r["gaps"][0]["missing_weekdays"] == 8
    gap = r["gaps"][0]
    dates = [p["date"] for p in r["series"]]
    assert not any(gap["after"] < d < gap["before"] for d in dates)  # no invented points
    assert len(r["series"]) == r["window"]["sessions"]
    assert any("gap" in n for n in r["notes"])


def test_a_single_market_holiday_is_not_a_gap_but_still_counts_against_coverage():
    r = run(without(series(), 60, 1))
    assert r["gaps"] == [] and r["status"] == "ok"
    assert r["window"]["coverage"] < 1


def test_low_coverage_is_reported():
    sparse = [p for i, p in enumerate(series()) if i % 4]  # every fourth session missing
    r = run(sparse)
    assert r["status"] == "partial"
    assert any("of weekdays" in n for n in r["notes"])


def test_short_history_lists_missing_indicators_instead_of_guessing():
    r = run(series(n=40))
    assert r["status"] == "partial"
    missing = {m["key"] for m in r["missing"]}
    assert missing == {"sma_50", "sma_50_slope"}
    assert "sma_50" not in facts(r) and "price_vs_sma_50" not in facts(r)
    assert all(p["sma_50"] is None for p in r["series"])
    assert any("History starts on" in n for n in r["notes"])


def test_stale_prices_are_reported():
    r = run(series(), today=END + timedelta(days=20))
    assert r["status"] == "partial"
    assert any("20 days ago" in n for n in r["notes"])


def test_an_implausible_jump_is_kept_and_reported_not_silently_removed():
    closes = series()
    closes[100] = {**closes[100], "close": closes[100]["close"] * 1.6}
    r = run(closes)
    assert r["status"] == "partial"
    assert [a["date"] for a in r["anomalies"]] == [closes[100]["date"]]
    assert closes[100]["date"] in [p["date"] for p in r["series"]]


# ---------------------------------------------------------------- malformed provider data


def test_malformed_points_are_dropped_and_counted_by_reason():
    good = series()
    d = good[50]["date"]
    bad = [
        "not a record",
        {"date": None, "close": 101},
        {"date": "2026-13-45", "close": 101},
        {"date": (END + timedelta(days=3)).isoformat(), "close": 101},
        {"date": "2026-09-01", "close": None},
        {"date": "2026-09-02", "close": "abc"},
        {"date": "2026-09-03", "close": float("nan")},
        {"date": "2026-09-04", "close": True},
        {"date": "2026-09-07", "close": -5},
        {"date": "2026-09-08", "close": 0},
        dict(good[10]),  # exact duplicate
        {"date": d, "close": good[50]["close"] + 7},  # disagrees with the existing point for that date
    ]
    r = run(good + bad)
    assert r["rejected"] == {
        "not a price record": 1,
        "missing or unreadable date": 2,
        "dated in the future": 1,
        "missing or non-numeric close": 4,
        "zero or negative close": 2,
        "duplicate of another point": 1,
        "conflicting closes for one date": 2,
    }
    assert d not in [p["date"] for p in r["series"]]  # neither conflicting value is trusted
    assert r["status"] == "partial" and any("dropped as malformed" in n for n in r["notes"])


def test_unordered_input_is_sorted_without_changing_values():
    closes = series()
    assert run(closes[::-1])["facts"] == run(closes)["facts"]


@pytest.mark.parametrize("raw", [None, [], "prices", {"closes": []}, [{"date": "x", "close": "y"}]])
def test_unusable_input_is_unavailable_with_a_reason_and_no_figures(raw):
    r = run(raw)
    assert r["status"] == "unavailable" and r["reason"]
    assert r["facts"] == [] and r["series"] == [] and r["label"] is None
    assert r["summary"].startswith("Trend analysis is unavailable")


# ---------------------------------------------------------------- boundaries


def test_one_close_short_of_the_minimum_is_unavailable_and_the_minimum_is_analysed():
    assert run(series(n=trend.MIN_POINTS - 1))["status"] == "unavailable"
    r = run(series(n=trend.MIN_POINTS))
    assert r["status"] == "partial" and r["label"] is not None


def test_moving_average_boundaries():
    at_50 = facts(run(series(n=50)))
    assert "sma_50" in at_50 and "sma_50_slope" not in at_50
    at_70 = run(series(n=70))
    assert "sma_50_slope" in facts(at_70) and at_70["missing"] == []


def test_window_includes_a_close_exactly_on_its_start_and_excludes_the_day_before():
    closes = [
        {"date": (END - timedelta(days=183)).isoformat(), "close": 50.0},
        {"date": (END - timedelta(days=182)).isoformat(), "close": 60.0},
    ] + series(n=60)
    r = run(closes)
    assert r["window"]["start"] == (END - timedelta(days=182)).isoformat()
    assert r["series"][0]["close"] == 60.0


# ---------------------------------------------------------------- model output


def test_model_summary_checks():
    r = run(series())
    t2 = facts(r)["window_return"]["value"] * 100
    ok, why = trend.check_summary({"summary": f"The shares rose {t2:.0f}% over the window [T2]."}, r)
    assert ok and why is None
    cases = {
        "not a JSON object": ["a list"],
        "no summary text": {"summary": 5},
        "cited no figures": {"summary": "The shares rose."},
        "do not exist": {"summary": "The shares rose [T99]."},
        "not one of the computed figures": {"summary": "The shares rose 87.3% [T2]."},
        "contradicts": {"summary": "The chart shows a clear downtrend [T2]."},
        "too long": {"summary": "Rose [T2]. " * 100},
    }
    for expected, reply in cases.items():
        text, why = trend.check_summary(reply, r)
        assert text is None and expected in why, (expected, why)
    assert trend.check_summary({"summary": "   "}, r)[0] is None


# ---------------------------------------------------------------- downstream use


def test_risk_register_adds_a_downtrend_risk_and_keeps_its_old_signature():
    financial = fin.analyse("TEST.NS", _statements(), _prices())
    down = run(series(drift=-0.0015))
    without_trend = risk.build_register(financial, {"tone": {}})
    with_trend = risk.build_register(financial, {"tone": {}}, down)
    added = [r for r in with_trend if r["title"] == "Shares are in a six-month downtrend"]
    assert len(with_trend) == len(without_trend) + 1 and added
    assert set(added[0]["evidence"]) <= {f["id"] for f in down["facts"]} and added[0]["evidence"]


def test_partial_price_data_appears_as_a_low_data_risk():
    holed = run(without(series(), 60, 8))
    items = risk.build_register({"metrics": {}}, {"tone": {}}, holed)
    assert [(r["category"], r["severity"]) for r in items] == [("Data", "low")]


def test_thesis_uses_the_trend_and_surfaces_a_conflict_with_growth():
    financial = fin.analyse("TEST.NS", _statements(), _prices())
    down = run(series(drift=-0.0015))
    base = thesis.build_signals(financial, {"tone": {}}, [])
    assert thesis.build_signals(financial, {"tone": {}}, [], None) == base  # old behaviour unchanged
    signals = thesis.build_signals(financial, {"tone": {}}, [], down)
    trend_points = [s for s in signals if s["agent"] == "trend"]
    assert trend_points and trend_points[0]["stance"] == "bear"
    conflicts = thesis.find_conflicts(financial, {"tone": {}}, [], down)
    assert any(c["b"]["agent"] == "trend" for c in conflicts)


def test_weak_or_unavailable_trends_never_become_a_bull_or_bear_point():
    weak = run(series(drift=0.001))
    weak = {**weak, "strength": "weak"}
    assert {s["stance"] for s in thesis.trend_signals(weak)} == {"neutral"}
    assert thesis.trend_signals(run([])) == []


def test_flagging_a_trend_figure_removes_points_that_rely_on_it():
    up = run(series())
    signals = thesis.trend_signals(up)
    kept, _ = review.drop_flagged(signals, [], {"T2"})
    assert any("T2" in s["evidence"] for s in signals)
    assert kept and not any("T2" in s["evidence"] for s in kept)


def test_reports_include_the_trend_section_only_when_the_run_has_one():
    from app.report_pdf import render_pdf

    financial = fin.analyse("TEST.NS", _statements(), _prices())
    state = {
        "request": {"objective": "o", "timeframe": "3 months"},
        "company": {"name": "Test Industries", "ticker": "TEST.NS"},
        "financial": {**financial, "summary": ""}, "news": {"items": [], "summary": ""},
        "risk": {"items": [], "summary": "", "challenges": []}, "thesis": {"summary": "", "signals": []},
    }
    assert "Price trend" not in render_markdown(state)
    holed = run(without(series(), 60, 8))
    holed["summary"] = trend.rule_summary(holed, fmt)
    md = render_markdown({**state, "trend": holed})
    assert "## Price trend, six months" in md and "| T2 |" in md and "Gap: no closes between" in md
    assert render_pdf({**state, "trend": holed}).startswith(b"%PDF")


# ---------------------------------------------------------------- concurrency


def test_parallel_agents_asking_for_the_same_prices_trigger_one_fetch(monkeypatch):
    monkeypatch.setattr(market, "_cache", {})
    monkeypatch.setattr(market, "_loading", {})
    calls = []

    def slow_loader():
        calls.append(1)
        time.sleep(0.2)
        return {"closes": series()}

    results = []
    threads = [threading.Thread(target=lambda: results.append(market._cached("prices", "TEST.NS", slow_loader))) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(calls) == 1 and len(results) == 8 and all(r is results[0] for r in results)


def test_a_failed_fetch_is_not_cached(monkeypatch):
    monkeypatch.setattr(market, "_cache", {})
    monkeypatch.setattr(market, "_loading", {})
    attempts = []

    def flaky():
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("provider down")
        return {"closes": []}

    with pytest.raises(RuntimeError):
        market._cached("prices", "TEST.NS", flaky)
    assert market._cached("prices", "TEST.NS", flaky) == {"closes": []}
    assert len(attempts) == 2
