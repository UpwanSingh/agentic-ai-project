"""Shared Postgres connection pool, used when DATABASE_URL is set."""

from functools import cache

from app import config


@cache
def pool():
    from psycopg.rows import dict_row
    from psycopg_pool import ConnectionPool

    # prepare_threshold=0 keeps it compatible with pgbouncer-style poolers such as Neon's.
    # Neon closes idle connections (and suspends idle compute), and a warm Vercel function keeps its pool
    # between requests, so a pooled connection can be dead by the next request. `check` tests each
    # connection before handing it out and replaces a broken one; `max_idle` retires idle ones first.
    return ConnectionPool(
        config.DATABASE_URL,
        min_size=1,
        max_size=6,
        max_idle=120,
        check=ConnectionPool.check_connection,
        kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
        open=True,
    )
