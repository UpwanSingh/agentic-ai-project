"""Deterministic daily-close series for trend tests. No randomness, no network."""

import math
from datetime import date, timedelta

END = date(2026, 12, 11)  # a Friday


def weekdays_back(n: int, end: date = END) -> list[date]:
    out, d = [], end
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d -= timedelta(days=1)
    return out[::-1]


def series(n: int = 135, drift: float = 0.001, wiggle: float = 0.004, end: date = END) -> list[dict]:
    """n weekday closes ending at `end`: compound drift per session plus a small fixed oscillation."""
    return [
        {"date": d.isoformat(), "close": round(100 * math.exp(drift * i) * (1 + wiggle * math.sin(i)), 2)}
        for i, d in enumerate(weekdays_back(n, end))
    ]


def without(closes: list[dict], start: int, count: int) -> list[dict]:
    """Drop `count` consecutive sessions starting at index `start`: a gap in the provider's data."""
    return closes[:start] + closes[start + count:]
