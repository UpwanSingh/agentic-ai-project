import asyncio
import logging
import threading
import uuid
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from langgraph.types import Command
from pydantic import BaseModel, Field

from app import config, llm, store
from app.graph import AGENTS, TIMEFRAME_DAYS, build_graph
from app.report_pdf import render_pdf
from app.sources import market
from app.sources.market import normalise_ticker

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("researchdesk")

store.init()
graph = build_graph()
executor = ThreadPoolExecutor(max_workers=4)
_run_locks: dict[str, threading.Lock] = {}

# On Vercel a function may be stopped after its time limit; a run still "running" past
# this age was cut off and is reported as failed rather than spinning forever.
STALE_AFTER = timedelta(minutes=6)


class ApiPrefix:
    """Accept requests whether or not the platform's router strips the /api prefix."""

    def __init__(self, app):
        self.app = app
        self.api_only = config.SERVERLESS and not config.STATIC_DIR.exists()

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and self.api_only and not scope["path"].startswith("/api"):
            scope = {**scope, "path": "/api" + scope["path"], "raw_path": b"/api" + scope.get("raw_path", b"")}
        await self.app(scope, receive, send)


app = FastAPI(title="ResearchDesk AI")
app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"])
app.add_middleware(ApiPrefix)


def _dispatch(run_id: str, payload):
    """Containers run the graph in a background thread; serverless runs it inside the request."""
    if config.SERVERLESS:
        _advance(run_id, payload)
    else:
        executor.submit(_advance, run_id, payload)


class NewRun(BaseModel):
    ticker: str = Field(min_length=1, max_length=20)
    objective: str = Field(default="Understand the company's financial health and the main debates around it", max_length=400)
    timeframe: Literal["1 month", "3 months", "6 months", "1 year"] = "3 months"


class Flag(BaseModel):
    id: str = Field(pattern=r"^[FNRT]\d{1,3}$")  # figure, headline, risk or trend figure
    note: str = Field(default="", max_length=300)


class Review(BaseModel):
    decision: Literal["approve", "rerun", "reject"]
    note: str = Field(default="", max_length=1000)
    agents: list[Literal["financial", "news", "trend"]] = []
    news_query: str | None = Field(default=None, max_length=120)
    excluded_news: list[str] = Field(default=[], max_length=50)
    flags: list[Flag] = Field(default=[], max_length=50)


def _age(iso: str) -> timedelta:
    return datetime.now(timezone.utc) - datetime.fromisoformat(iso)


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
    if config.SERVERLESS:
        # The run page starts it through /advance, so this request returns at once.
        store.create_run(run_id, ticker, request["objective"], body.timeframe, llm.mode(), status="queued")
    else:
        store.create_run(run_id, ticker, request["objective"], body.timeframe, llm.mode())
        executor.submit(_advance, run_id, {"request": request})
    return {"id": run_id}


@app.post("/api/runs/{run_id}/advance")
def advance_run(run_id: str):
    """Start a queued run. Blocks until the agents pause for review (serverless only)."""
    run = store.get_run(run_id)
    if not run:
        raise HTTPException(404, "No research run with that ID.")
    if not store.claim_run(run_id, "queued", "running"):
        return {"ok": False, "status": run["status"]}
    request = {"ticker": run["ticker"], "objective": run["objective"], "timeframe": run["timeframe"]}
    _advance(run_id, {"request": request})
    return {"ok": True}


@app.get("/api/runs/{run_id}")
def get_run(run_id: str):
    run = store.get_run(run_id)
    if not run:
        raise HTTPException(404, "No research run with that ID.")
    if config.SERVERLESS and run["status"] == "running" and _age(run["updated_at"]) > STALE_AFTER:
        message = "The run took longer than the hosting time limit and was stopped. Try again."
        store.log_event(run_id, "orchestrator", "error", message)
        store.update_run(run_id, status="failed", error=message)
        run = store.get_run(run_id)
    values = graph.get_state(_cfg(run_id)).values or {}
    report = values.get("report") or {}
    return {
        "run": run,
        "events": store.events(run_id),
        "company": values.get("company"),
        "plan": values.get("plan", []),
        "financial": values.get("financial"),
        "news": values.get("news"),
        "trend": values.get("trend"),  # null for runs made before the trend agent existed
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
    if not store.claim_run(run_id, "awaiting_review", "running"):
        raise HTTPException(409, f"This run is {run['status'].replace('_', ' ')}, so there is nothing to review.")
    _dispatch(run_id, Command(resume=body.model_dump()))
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


@app.get("/api/runs/{run_id}/report.pdf")
def report_pdf(run_id: str):
    values = graph.get_state(_cfg(run_id)).values or {}
    if not (values.get("report") or {}).get("markdown"):
        raise HTTPException(404, "The report for this run is not ready yet.")
    name = values["company"]["ticker"].replace(".", "-")
    return Response(render_pdf(values), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{name}-research.pdf"'})


STREAM_POLL_SECONDS = 1.0
LIVE = ("queued", "running")


@app.websocket("/api/runs/{run_id}/stream")
async def stream_run(ws: WebSocket, run_id: str, after: int = 0):
    """Push a run's activity events as they are logged, then its status once it stops working.

    Messages: {"type": "event", ...same fields as GET /api/runs/{id} events}, then
    {"type": "status", "status": ...}; or {"type": "error", "message": ...} for an unknown run.
    Works in the container deployment; Vercel Functions cannot hold a WebSocket open, so the web
    app polls GET /api/runs/{id}, which returns the same events.
    """
    await ws.accept()
    run = await asyncio.to_thread(store.get_run, run_id)
    if not run:
        await ws.send_json({"type": "error", "message": "No research run with that ID."})
        await ws.close(code=4404)
        return
    last = after
    try:
        while True:
            for e in await asyncio.to_thread(store.events, run_id):
                if e["seq"] > last:
                    await ws.send_json({"type": "event", **e})
                    last = e["seq"]
            run = await asyncio.to_thread(store.get_run, run_id)
            if run["status"] not in LIVE:
                await ws.send_json({"type": "status", "status": run["status"], "last_seq": last})
                await ws.close()
                return
            await asyncio.sleep(STREAM_POLL_SECONDS)
    except WebSocketDisconnect:
        return


@app.get("/api/options")
def options():
    return {"timeframes": list(TIMEFRAME_DAYS), "llm": llm.mode(), "agents": list(AGENTS)}


if config.STATIC_DIR.exists():
    app.mount("/", StaticFiles(directory=config.STATIC_DIR, html=True), name="web")
