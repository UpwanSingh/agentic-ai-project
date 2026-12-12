"""Run registry and the agent activity log (the audit trail)."""

import json
import sqlite3
import threading
from contextlib import contextmanager

from app.config import DATA_DIR
from app.sources.market import now_iso

DB_PATH = DATA_DIR / "researchdesk.db"
_lock = threading.Lock()

SCHEMA = """
create table if not exists runs (
    id text primary key,
    ticker text not null,
    company text,
    objective text,
    timeframe text,
    status text not null,
    llm_mode text,
    error text,
    created_at text not null,
    updated_at text not null
);
create table if not exists events (
    seq integer primary key autoincrement,
    run_id text not null references runs(id),
    at text not null,
    agent text not null,
    kind text not null,
    message text not null,
    detail text
);
create index if not exists events_run on events(run_id, seq);
"""


@contextmanager
def connect():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        with _lock:
            yield conn
            conn.commit()
    finally:
        conn.close()


# Columns added after the first release; applied to existing databases on start.
MIGRATIONS = {
    "bull": "integer",
    "bear": "integer",
    "conflicts": "integer",
}


def init():
    with connect() as c:
        c.executescript(SCHEMA)
        existing = {row["name"] for row in c.execute("pragma table_info(runs)")}
        for column, kind in MIGRATIONS.items():
            if column not in existing:
                c.execute(f"alter table runs add column {column} {kind}")


def create_run(run_id: str, ticker: str, objective: str, timeframe: str, llm_mode: str):
    ts = now_iso()
    with connect() as c:
        c.execute(
            "insert into runs (id, ticker, objective, timeframe, status, llm_mode, created_at, updated_at)"
            " values (?, ?, ?, ?, 'running', ?, ?, ?)",
            (run_id, ticker, objective, timeframe, llm_mode, ts, ts),
        )


def update_run(run_id: str, **fields):
    if not fields:
        return
    fields["updated_at"] = now_iso()
    cols = ", ".join(f"{k} = ?" for k in fields)
    with connect() as c:
        c.execute(f"update runs set {cols} where id = ?", (*fields.values(), run_id))


def get_run(run_id: str) -> dict | None:
    with connect() as c:
        row = c.execute("select * from runs where id = ?", (run_id,)).fetchone()
    return dict(row) if row else None


def list_runs(limit: int = 50) -> list[dict]:
    with connect() as c:
        rows = c.execute("select * from runs order by created_at desc limit ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def log_event(run_id: str, agent: str, kind: str, message: str, detail: dict | None = None):
    with connect() as c:
        c.execute(
            "insert into events (run_id, at, agent, kind, message, detail) values (?, ?, ?, ?, ?, ?)",
            (run_id, now_iso(), agent, kind, message, json.dumps(detail) if detail else None),
        )


def events(run_id: str) -> list[dict]:
    with connect() as c:
        rows = c.execute("select * from events where run_id = ? order by seq", (run_id,)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["detail"] = json.loads(d["detail"]) if d["detail"] else None
        out.append(d)
    return out
