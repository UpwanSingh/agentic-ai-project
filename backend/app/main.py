import logging
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles
from langgraph.types import Command
from pydantic import BaseModel, Field

from app import config, llm, store
from app.graph import TIMEFRAME_DAYS, build_graph
from app.sources import market
from app.sources.market import normalise_ticker

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("researchdesk")

store.init()
graph = build_graph()
executor = ThreadPoolExecutor(max_workers=4)
_run_locks: dict[str, threading.Lock] = {}

app = FastAPI(title="ResearchDesk AI")
app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"])


class NewRun(BaseModel):
    ticker: str = Field(min_length=1, max_length=20)
    objective: str = Field(default="Understand the company's financial health and the main debates around it", max_length=400)
    timeframe: Literal["1 month", "3 months", "6 months", "1 year"] = "3 months"


class Flag(BaseModel):
    id: str = Field(pattern=r"^[FNR]\d{1,3}$")
    note: str = Field(default="", max_length=300)


class Review(BaseModel):
    decision: Literal["approve", "rerun", "reject"]
    note: str = Field(default="", max_length=1000)
    agents: list[Literal["financial", "news"]] = []
    news_query: str | None = Field(default=None, max_length=120)
    excluded_news: list[str] = Field(default=[], max_length=50)
    flags: list[Flag] = Field(default=[], max_length=50)


def _cfg(run_id: str) -> dict:
    return {"configurable": {"thread_id": run_id}}


def _advance(run_id: str, payload):
    """Run the graph until it pauses for review or finishes, then record the status."""
    lock = _run_locks.setdefault(run_id, threading.Lock())
    with lock:
        try:
            graph.invoke(payload, _cfg(run_id))
            snap = graph.get_state(_cfg(run_id))
            if "human_review" in (snap.next or ()):
                status = "awaiting_review"
            else:
                status = snap.values.get("outcome", "completed")
            outcome = {}
            if thesis := snap.values.get("thesis"):
                outcome = {"bull": thesis["balance"]["bull"], "bear": thesis["balance"]["bear"],
                           "conflicts": len(thesis["conflicts"])}
            store.update_run(run_id, status=status, error=None, **outcome)
        except Exception as exc:
            log.exception("run %s failed", run_id)
            store.log_event(run_id, "orchestrator", "error", str(exc))
            store.update_run(run_id, status="failed", error=str(exc))


@app.get("/api/health")
def health():
    return {"ok": True, "llm": llm.mode()}


@app.get("/api/search")
def search(q: str = Query(min_length=2, max_length=40)):
    return market.search_listings(q)


@app.get("/api/runs")
def list_runs():
    return store.list_runs()


@app.post("/api/runs", status_code=201)
def create_run(body: NewRun):
    try:
        ticker = normalise_ticker(body.ticker)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    run_id = uuid.uuid4().hex[:10]
    request = {"ticker": ticker, "objective": body.objective.strip() or NewRun.model_fields["objective"].default,
               "timeframe": body.timeframe}
    store.create_run(run_id, ticker, request["objective"], body.timeframe, llm.mode())
    executor.submit(_advance, run_id, {"request": request})
    return {"id": run_id}


@app.get("/api/runs/{run_id}")
def get_run(run_id: str):
    run = store.get_run(run_id)
    if not run:
        raise HTTPException(404, "No research run with that ID.")
    values = graph.get_state(_cfg(run_id)).values or {}
    report = values.get("report") or {}
    return {
        "run": run,
        "events": store.events(run_id),
        "company": values.get("company"),
        "plan": values.get("plan", []),
        "financial": values.get("financial"),
        "news": values.get("news"),
        "risk": values.get("risk"),
        "thesis": values.get("thesis"),
        "reviews": values.get("reviews", []),
        "report_ready": bool(report.get("markdown")),
        "report_generated_at": report.get("generated_at"),
    }


@app.post("/api/runs/{run_id}/review")
def review_run(run_id: str, body: Review):
    run = store.get_run(run_id)
    if not run:
        raise HTTPException(404, "No research run with that ID.")
    if run["status"] != "awaiting_review":
        raise HTTPException(409, f"This run is {run['status'].replace('_', ' ')}, so there is nothing to review.")
    store.update_run(run_id, status="running")
    executor.submit(_advance, run_id, Command(resume=body.model_dump()))
    return {"ok": True}


@app.post("/api/runs/{run_id}/approve")
def approve_report(run_id: str):
    run = store.get_run(run_id)
    if not run:
        raise HTTPException(404, "No research run with that ID.")
    if run["status"] != "completed":
        raise HTTPException(409, "Only a finished report can be approved.")
    store.update_run(run_id, status="approved")
    store.log_event(run_id, "human", "decision", "Approved the final report for export")
    return {"ok": True}


@app.get("/api/runs/{run_id}/report.md", response_class=PlainTextResponse)
def report_markdown(run_id: str):
    values = graph.get_state(_cfg(run_id)).values or {}
    md = (values.get("report") or {}).get("markdown")
    if not md:
        raise HTTPException(404, "The report for this run is not ready yet.")
    name = values["company"]["ticker"].replace(".", "-")
    return PlainTextResponse(md, headers={"Content-Disposition": f'attachment; filename="{name}-research.md"'})


@app.get("/api/options")
def options():
    return {"timeframes": list(TIMEFRAME_DAYS), "llm": llm.mode()}


if config.STATIC_DIR.exists():
    app.mount("/", StaticFiles(directory=config.STATIC_DIR, html=True), name="web")
