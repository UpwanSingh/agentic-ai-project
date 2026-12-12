"""Shared Postgres connection pool, used when DATABASE_URL is set."""

from functools import cache

from app import config


@cache
def pool():
    from psycopg.rows import dict_row
    from psycopg_pool import ConnectionPool

    # prepare_threshold=0 keeps it compatible with pgbouncer-style poolers such as Neon's.
    return ConnectionPool(
        config.DATABASE_URL,
        min_size=1,
        max_size=6,
        kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
        open=True,
    )
