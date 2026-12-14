"""Integration tests: the real LangGraph workflow behind the real API, with providers and the model stubbed.

Runs use the serverless path (queued, then /advance runs the agents inside the request), so every step
finishes before the call returns and the tests need no sleeps or polling.
"""

import inspect
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app import config, llm, main
from app.sources import market
from app.sources import news as news_source
from tests.prices import series, without
from tests.test_analysis import _statements

OLD_KEYS = {"run", "events", "company", "plan", "financial", "news", "risk", "thesis", "reviews", "report_ready", "report_generated_at"}


class Stubs:
    """What the providers and the model return; tests change these fields."""

    def __init__(self):
        self.closes = {"TEST.NS": series(drift=0.001), "FALL.NS": series(drift=-0.0015)}
        self.prices_error_for_trend: Exception | None = None
        self.replies: dict[str, object] = {}
        self.delay = 0.0
        self.calls: list[str] = []

    def prices(self, ticker):
        self.calls.append(f"prices:{ticker}")
        if self.prices_error_for_trend and any(f.function == "trend_agent" for f in inspect.stack()):
            raise self.prices_error_for_trend
        return {"closes": self.closes.get(ticker, []), "market_cap": 3000.0, "currency": "INR", "shares": None,
                "retrieved_at": "2026-12-11T10:00:00+00:00"}

    def complete_json(self, prompt, *, purpose, **kw):
        self.calls.append(f"llm:{purpose}")
        time.sleep(self.delay)
        return self.replies.get(purpose)


@pytest.fixture
def stubs(monkeypatch):
    s = Stubs()
    monkeypatch.setattr(config, "SERVERLESS", True)
    monkeypatch.setattr(main, "STREAM_POLL_SECONDS", 0.02)
    monkeypatch.setattr(market, "lookup_company", lambda t: {"ticker": t, "name": "Test Industries Limited",
                                                              "sector": "Industrials", "industry": "Machinery", "exchange": "NSE"})
    monkeypatch.setattr(market, "fetch_financials", lambda t: {**_statements(), "currency": "INR"})
    monkeypatch.setattr(market, "fetch_prices", s.prices)
    monkeypatch.setattr(market, "fetch_fx_rate", lambda a, b: None)
    monkeypatch.setattr(market, "fetch_yahoo_news", lambda t: [])
    monkeypatch.setattr(news_source, "fetch_google_news", lambda q, days=30, limit=20: [
        {"title": f"Test Industries {w}", "summary": "", "url": f"https://example.com/{i}", "publisher": "Wire",
         "published": f"2026-12-0{i + 1}T09:00:00+00:00", "via": "Google News"}
        for i, w in enumerate(["wins a large order", "opens a new plant", "reports record growth", "names a new CEO", "expands exports"])
    ])
    monkeypatch.setattr(llm, "complete_json", s.complete_json)
    return s


@pytest.fixture
def client(stubs):
    with TestClient(main.app) as c:
        yield c


def start(client, ticker="TEST"):
    rid = client.post("/api/runs", json={"ticker": ticker}).json()["id"]
    assert client.post(f"/api/runs/{rid}/advance").json() == {"ok": True}
    return rid


def trace(detail):
    return [(e["agent"], e["kind"]) for e in detail["events"]]


# ---------------------------------------------------------------- success path


def test_trend_runs_in_parallel_and_its_findings_reach_the_report(client):
    rid = start(client)
    d = client.get(f"/api/runs/{rid}").json()
    assert OLD_KEYS <= d.keys() and "trend" in d
    assert d["run"]["status"] == "awaiting_review"

    t = d["trend"]
    assert t["status"] == "ok" and (t["label"], t["strength"]) == ("uptrend", "strong")
    assert [f["id"] for f in t["facts"]][:2] == ["T1", "T2"] and t["summary_by"] == "rules"
    assert d["financial"]["facts"] and d["news"]["items"] and d["risk"] is not None  # other agents unaffected

    # Event trace: plan, then the three analysts (any order), then risk, then the review pause.
    steps = trace(d)
    assert steps[:2] == [("orchestrator", "started"), ("orchestrator", "done")]
    risk_start = steps.index(("risk", "started"))
    for agent in ("financial", "news", "trend"):
        assert steps.index((agent, "started")) < steps.index((agent, "done")) < risk_start
    assert steps[-1] == ("orchestrator", "review")
    done = next(e for e in d["events"] if e["agent"] == "trend" and e["kind"] == "done")
    assert done["detail"] == {"event": "trend_analysis_done", "status": "ok", "label": "uptrend"}
    assert [s["agent"] for s in d["plan"]] == ["financial", "news", "trend", "risk", "human", "thesis"]

    r = client.post(f"/api/runs/{rid}/review", json={"decision": "approve", "flags": [{"id": "T9", "note": "RSI is noisy"}]})
    assert r.status_code == 200
    d = client.get(f"/api/runs/{rid}").json()
    assert d["run"]["status"] == "completed"
    trend_points = [s for s in d["thesis"]["signals"] if s["agent"] == "trend"]
    assert trend_points and all("T9" not in s["evidence"] for s in d["thesis"]["signals"])
    md = client.get(f"/api/runs/{rid}/report.md").text
    assert "## Price trend, six months" in md and "Flagged T9 as unreliable" in md
    assert client.get(f"/api/runs/{rid}/report.pdf").content.startswith(b"%PDF")


def test_a_grounded_model_summary_is_used(client, stubs):
    stubs.replies["trend"] = {"summary": "The shares climbed through the window and sit above their averages [T2, T5]."}
    d = client.get(f"/api/runs/{start(client)}").json()
    assert d["trend"]["summary_by"] == "model"
    assert d["trend"]["summary"].startswith("The shares climbed")
    assert "llm:trend" in stubs.calls


# ---------------------------------------------------------------- partial, failed and malformed


def test_partial_price_history_is_labelled_and_alerted(client, stubs):
    stubs.closes["TEST.NS"] = without(series(), 60, 8)
    d = client.get(f"/api/runs/{start(client)}").json()
    t = d["trend"]
    assert t["status"] == "partial" and len(t["gaps"]) == 1
    assert any(e["agent"] == "trend" and e["kind"] == "alert" and "partial data" in e["message"] for e in d["events"])
    assert any(r["title"] == "Six-month price history is incomplete" for r in d["risk"]["items"])


def test_a_price_failure_leaves_the_trend_unavailable_without_leaking_the_error(client, stubs):
    stubs.prices_error_for_trend = RuntimeError("upstream said token=SECRET123")
    rid = start(client)
    raw = client.get(f"/api/runs/{rid}").text
    d = json.loads(raw)
    assert d["run"]["status"] == "awaiting_review"  # the rest of the run still completes
    assert d["trend"]["status"] == "unavailable" and d["trend"]["facts"] == []
    assert "could not be loaded" in d["trend"]["reason"]
    assert "SECRET123" not in raw
    assert ("trend", "alert") in trace(d) and "llm:trend" not in stubs.calls  # no model call without data

    client.post(f"/api/runs/{rid}/review", json={"decision": "approve"})
    d = client.get(f"/api/runs/{rid}").json()
    assert not any(s["agent"] == "trend" for s in d["thesis"]["signals"])


def test_empty_price_history_is_unavailable_not_invented(client, stubs):
    stubs.closes["TEST.NS"] = []
    d = client.get(f"/api/runs/{start(client)}").json()
    assert d["trend"]["status"] == "unavailable" and d["trend"]["series"] == []
    assert d["financial"]["facts"]  # statements still analysed


@pytest.mark.parametrize("reply, reason", [
    ({"summary": "Shares soared 87.3% [T2]."}, "not one of the computed figures"),
    ({"summary": "Up strongly [T99]."}, "do not exist"),
    ({"summary": "A downtrend is forming [T2]."}, "contradicts"),
    ({"text": "wrong key"}, "no summary text"),
])
def test_malformed_model_output_falls_back_to_the_rules_and_is_logged(client, stubs, reply, reason):
    stubs.replies["trend"] = reply
    d = client.get(f"/api/runs/{start(client)}").json()
    assert d["trend"]["summary_by"] == "rules"
    assert any(e["agent"] == "trend" and "Model summary rejected" in e["message"] and reason in e["message"] for e in d["events"])


# ---------------------------------------------------------------- review contract


def test_rerunning_only_the_trend_agent(client, stubs):
    rid = start(client)
    before = len(client.get(f"/api/runs/{rid}").json()["events"])
    stubs.closes["TEST.NS"] = series(drift=-0.0015)  # prices changed since the first pass
    assert client.post(f"/api/runs/{rid}/review", json={"decision": "rerun", "agents": ["trend"]}).status_code == 200
    d = client.get(f"/api/runs/{rid}").json()
    rerun = trace({"events": d["events"][before:]})
    assert ("trend", "started") in rerun and ("risk", "started") in rerun
    assert ("financial", "started") not in rerun and ("news", "started") not in rerun
    assert d["run"]["status"] == "awaiting_review" and d["trend"]["label"] == "downtrend"


@pytest.mark.parametrize("body", [
    {"decision": "rerun", "agents": ["bogus"]},
    {"decision": "approve", "flags": [{"id": "X1"}]},
    {"decision": "approve", "flags": [{"id": "T1234"}]},
])
def test_invalid_review_payloads_are_rejected(client, body):
    rid = start(client)
    assert client.post(f"/api/runs/{rid}/review", json=body).status_code == 422
    assert client.get(f"/api/runs/{rid}").json()["run"]["status"] == "awaiting_review"


def test_unknown_trend_flags_are_ignored(client):
    rid = start(client)
    client.post(f"/api/runs/{rid}/review", json={"decision": "approve", "flags": [{"id": "T99", "note": "x"}]})
    assert client.get(f"/api/runs/{rid}").json()["reviews"][-1]["flags"] == []


# ---------------------------------------------------------------- backward compatibility


def test_a_run_paused_before_the_upgrade_still_completes(client):
    rid = start(client)
    main.graph.update_state(main._cfg(rid), {"trend": None})  # what an older checkpoint looks like
    assert client.get(f"/api/runs/{rid}").json()["trend"] is None
    client.post(f"/api/runs/{rid}/review", json={"decision": "approve", "note": "old run"})
    d = client.get(f"/api/runs/{rid}").json()
    assert d["run"]["status"] == "completed"
    assert not any(s["agent"] == "trend" for s in d["thesis"]["signals"])
    assert "Price trend" not in client.get(f"/api/runs/{rid}/report.md").text


def test_unknown_runs_and_old_review_payloads(client):
    assert client.get("/api/runs/nope").status_code == 404
    rid = start(client)
    # The body older clients send: no agents, flags or exclusions.
    assert client.post(f"/api/runs/{rid}/review", json={"decision": "approve", "note": ""}).status_code == 200
    assert client.get("/api/options").json()["agents"] == ["financial", "news", "trend"]


# ---------------------------------------------------------------- concurrency


def test_two_reviews_at_once_resume_the_run_only_once(client, stubs):
    rid = start(client)
    stubs.delay = 0.3  # keep the first review's thesis step running while the second arrives
    with ThreadPoolExecutor(2) as pool:
        codes = sorted(pool.map(lambda _: client.post(f"/api/runs/{rid}/review", json={"decision": "approve"}).status_code, range(2)))
    assert codes == [200, 409]
    d = client.get(f"/api/runs/{rid}").json()
    assert len(d["reviews"]) == 1 and d["run"]["status"] == "completed"


def test_concurrent_runs_keep_their_own_trends(client):
    with ThreadPoolExecutor(2) as pool:
        ids = list(pool.map(lambda t: start(client, t), ["TEST", "FALL"]))
    up, down = (client.get(f"/api/runs/{i}").json()["trend"] for i in ids)
    assert up["label"] == "uptrend" and down["label"] == "downtrend"
    assert up["facts"] != down["facts"]


def test_advance_starts_a_queued_run_only_once(client):
    rid = client.post("/api/runs", json={"ticker": "TEST"}).json()["id"]
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: client.post(f"/api/runs/{rid}/advance").json()["ok"], range(2)))
    assert sorted(results) == [False, True]
    assert sum(1 for e in client.get(f"/api/runs/{rid}").json()["events"] if e["agent"] == "trend" and e["kind"] == "started") == 1


# ---------------------------------------------------------------- WebSocket stream


def test_stream_pushes_events_live_and_ends_with_the_status(client, stubs):
    stubs.delay = 0.1  # spread the run out so events arrive while the socket is open
    rid = client.post("/api/runs", json={"ticker": "TEST"}).json()["id"]
    runner = threading.Thread(target=lambda: client.post(f"/api/runs/{rid}/advance"))
    runner.start()
    messages = []
    with client.websocket_connect(f"/api/runs/{rid}/stream") as ws:
        while True:
            m = ws.receive_json()
            messages.append(m)
            if m["type"] != "event":
                break
    runner.join()
    events = [m for m in messages if m["type"] == "event"]
    seqs = [e["seq"] for e in events]
    assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs)
    assert {"agent": "trend", "kind": "done"}.items() <= next(e for e in events if e["agent"] == "trend" and e["kind"] == "done").items()
    assert messages[-1] == {"type": "status", "status": "awaiting_review", "last_seq": seqs[-1]}
    # Same events as the polling API.
    assert [e["seq"] for e in client.get(f"/api/runs/{rid}").json()["events"]] == seqs


def test_stream_resumes_after_a_given_event(client):
    rid = start(client)
    last = client.get(f"/api/runs/{rid}").json()["events"][-1]["seq"]
    with client.websocket_connect(f"/api/runs/{rid}/stream?after={last}") as ws:
        assert ws.receive_json() == {"type": "status", "status": "awaiting_review", "last_seq": last}


def test_stream_for_an_unknown_run_reports_an_error_and_closes(client):
    with client.websocket_connect("/api/runs/nope/stream") as ws:
        assert ws.receive_json() == {"type": "error", "message": "No research run with that ID."}
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
    assert closed.value.code == 4404
