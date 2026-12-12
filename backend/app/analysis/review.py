"""Applies an analyst's evidence-level review decisions before the thesis is written."""

from app.analysis import sentiment


def exclude_news(news: dict, excluded: list[str]) -> dict:
    """Mark excluded headlines and recompute tone from the rest. IDs stay stable for citations."""
    drop = set(excluded)
    items = [{**n, "excluded": n["id"] in drop} for n in news.get("items", [])]
    kept = [n for n in items if not n["excluded"]]
    return {**news, "items": items, "tone": sentiment.tally(kept), "excluded": sorted(drop & {n["id"] for n in items})}


def active_news(news: dict) -> dict:
    """The news view agents should reason over: excluded headlines removed."""
    return {**news, "items": [n for n in news.get("items", []) if not n.get("excluded")]}


def drop_flagged(signals: list[dict], conflicts: list[dict], flagged: set[str]) -> tuple[list[dict], list[dict]]:
    """Remove thesis points and conflicts that rely on evidence the analyst flagged as unreliable."""
    if not flagged:
        return signals, conflicts
    kept_signals = [s for s in signals if not flagged & set(s["evidence"])]
    kept_conflicts = [
        c for c in conflicts if not flagged & (set(c["a"]["evidence"]) | set(c["b"]["evidence"]))
    ]
    return kept_signals, kept_conflicts
