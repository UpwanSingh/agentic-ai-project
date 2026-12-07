"""Headline tone scoring used when no language model is configured, and as a cross-check."""

import re

POSITIVE = {
    "beat", "beats", "surge", "surges", "soar", "soars", "jump", "jumps", "rally", "rallies", "gain", "gains",
    "record", "upgrade", "upgrades", "upgraded", "outperform", "strong", "robust", "growth", "grows", "rise",
    "rises", "expands", "expansion", "wins", "win", "order", "orders", "profit", "bullish", "buy", "approval",
    "approves", "partnership", "launch", "launches", "dividend", "buyback", "high", "boost", "boosts",
}
NEGATIVE = {
    "miss", "misses", "fall", "falls", "plunge", "plunges", "slump", "slumps", "drop", "drops", "decline",
    "declines", "downgrade", "downgrades", "downgraded", "loss", "losses", "weak", "probe", "penalty", "fine",
    "fined", "lawsuit", "fraud", "default", "debt", "cut", "cuts", "bearish", "sell", "selloff", "concern",
    "concerns", "risk", "risks", "slowdown", "pressure", "tumble", "tumbles", "crash", "low", "raid", "ban",
    "warning", "resigns", "exit", "layoffs", "delay", "delays",
}
_WORD = re.compile(r"[a-z]+")


def score_headline(text: str) -> tuple[str, float]:
    words = _WORD.findall(text.lower())
    pos = sum(w in POSITIVE for w in words)
    neg = sum(w in NEGATIVE for w in words)
    if pos == neg:
        return "neutral", 0.0
    score = (pos - neg) / (pos + neg)
    return ("positive" if score > 0 else "negative"), round(score, 2)


def tally(items: list[dict]) -> dict:
    counts = {"positive": 0, "negative": 0, "neutral": 0}
    for item in items:
        counts[item.get("sentiment", "neutral")] += 1
    total = sum(counts.values()) or 1
    return {
        **counts,
        "total": sum(counts.values()),
        "net": round((counts["positive"] - counts["negative"]) / total, 2),
        "negative_share": round(counts["negative"] / total, 2),
    }
