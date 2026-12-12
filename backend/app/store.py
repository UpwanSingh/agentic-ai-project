"""Run registry and the agent activity log (the audit trail).

Uses Postgres when DATABASE_URL is set (serverless deployments) and SQLite otherwise.
"""

import json
import sqlite3
import threading
from contextlib import contextmanager

from app import config
from app.sources.market import now_iso

DB_PATH = config.DATA_DIR / "researchdesk.db"
POSTGRES = bool(config.DATABASE_URL)
_lock = threading.Lock()

COLUMNS = """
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
"""
SCHEMA_SQLITE = f"""
create table if not exists runs ({COLUMNS});
create table if not exists events (
    seq integer primary key autoincrement,
    run_id text not null references runs(id),
    at text not null, agent text not null, kind text not null, message text not null, detail text
);
create index if not exists events_run on events(run_id, seq);
"""
SCHEMA_POSTGRES = [
    f"create table if not exists runs ({COLUMNS})",
    """create table if not exists events (
        seq bigserial primary key,
        run_id text not null references runs(id),
        at text not null, agent text not null, kind text not null, message text not null, detail text
    )""",
    "create index if not exists events_run on events(run_id, seq)",
]

# Columns added after the first release; applied to existing databases on start.
MIGRATIONS = {
    "bull": "integer",
    "bear": "integer",
    "conflicts": "integer",
}


@contextmanager
def _sqlite():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        with _lock:
            yield conn
            conn.commit()
    finally:
        conn.close()


def _run(sql: str, params: tuple = (), fetch: str | None = None):
    """Execute one statement written with ? placeholders; fetch is None, 'one' or 'all'."""
    if POSTGRES:
        from app.db import pool

        with pool().connection() as conn:
            cur = conn.execute(sql.replace("?", "%s"), params)
            if fetch == "one":
                return cur.fetchone()
            if fetch == "all":
                return cur.fetchall()
            return cur.rowcount
    with _sqlite() as conn:
        cur = conn.execute(sql, params)
        if fetch == "one":
            row = cur.fetchone()
            return dict(row) if row else None
        if fetch == "all":
            return [dict(r) for r in cur.fetchall()]
        return cur.rowcount


def init():
    if POSTGRES:
        for stmt in SCHEMA_POSTGRES:
            _run(stmt)
        for column, kind in MIGRATIONS.items():
            _run(f"alter table runs add column if not exists {column} {kind}")
        return
    with _sqlite() as c:
        c.executescript(SCHEMA_SQLITE)
        existing = {row["name"] for row in c.execute("pragma table_info(runs)")}
        for column, kind in MIGRATIONS.items():
            if column not in existing:
                c.execute(f"alter table runs add column {column} {kind}")


def create_run(run_id: str, ticker: str, objective: str, timeframe: str, llm_mode: str, status: str = "running"):
    ts = now_iso()
    _run(
        "insert into runs (id, ticker, objective, timeframe, status, llm_mode, created_at, updated_at)"
        " values (?, ?, ?, ?, ?, ?, ?, ?)",
        (run_id, ticker, objective, timeframe, status, llm_mode, ts, ts),
    )


def update_run(run_id: str, **fields):
    if not fields:
        return
    fields["updated_at"] = now_iso()
    cols = ", ".join(f"{k} = ?" for k in fields)
    _run(f"update runs set {cols} where id = ?", (*fields.values(), run_id))


def claim_run(run_id: str, from_status: str, to_status: str) -> bool:
    """Atomically move a run between statuses; False if another request got there first."""
    return _run(
        "update runs set status = ?, updated_at = ? where id = ? and status = ?",
        (to_status, now_iso(), run_id, from_status),
    ) == 1


def get_run(run_id: str) -> dict | None:
    return _run("select * from runs where id = ?", (run_id,), fetch="one")


def list_runs(limit: int = 50) -> list[dict]:
    return _run("select * from runs order by created_at desc limit ?", (limit,), fetch="all")


def log_event(run_id: str, agent: str, kind: str, message: str, detail: dict | None = None):
    _run(
        "insert into events (run_id, at, agent, kind, message, detail) values (?, ?, ?, ?, ?, ?)",
        (run_id, now_iso(), agent, kind, message, json.dumps(detail) if detail else None),
    )


def events(run_id: str) -> list[dict]:
    rows = _run("select * from events where run_id = ? order by seq", (run_id,), fetch="all")
    return [{**r, "detail": json.loads(r["detail"]) if r["detail"] else None} for r in rows]
