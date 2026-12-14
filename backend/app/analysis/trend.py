"""Technical trend over the last six months of daily closes.

Every rule is deterministic and stated in the figure it produces. Nothing is repaired or invented:
indicators use only the closes the provider returned, malformed points are dropped and counted with
a reason, missing stretches are reported as gaps, and an indicator without enough history is listed
as missing instead of being estimated.
"""

import math
import re
from datetime import date, timedelta

WINDOW_DAYS = 182  # calendar days ending at the last close: about six months
MIN_POINTS = 20  # fewer valid closes than this and no indicator is computed
SMA_SHORT, SMA_LONG = 20, 50
SLOPE_LOOKBACK = 20  # sessions over which the 50-day average must rise or fall
RSI_PERIOD = 14
GAP_WEEKDAYS = 3  # a run of missing weekdays this long is a data gap, not a market holiday
MIN_COVERAGE = 0.90  # share of weekdays with a close; Indian market holidays keep this near 0.95
STALE_DAYS = 7  # last close older than this, relative to today, is reported as stale
JUMP = 0.40  # a single-session move larger than this is reported as a possible data error
TREND_THRESHOLD = 0.10  # annualised fitted trend needed to call a direction
LABELS = ("uptrend", "downtrend", "sideways")

SOURCE = "Yahoo Finance daily closes, adjusted for splits and dividends"


# ---------------------------------------------------------------- input validation


def _parse_date(value) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _parse_close(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        f = float(value)
    except ValueError:
        return None
    return f if math.isfinite(f) else None


def validate(raw, today: date) -> tuple[list[tuple[date, float]], dict[str, int]]:
    """Return valid (date, close) pairs sorted by date, plus a count of rejected points by reason."""
    rejected: dict[str, int] = {}

    def reject(reason: str, n: int = 1):
        rejected[reason] = rejected.get(reason, 0) + n

    if not isinstance(raw, list):
        return [], ({"not a list of prices": 1} if raw is not None else {})
    by_date: dict[date, list[float]] = {}
    for item in raw:
        if not isinstance(item, dict):
            reject("not a price record")
            continue
        d = _parse_date(item.get("date"))
        if d is None:
            reject("missing or unreadable date")
            continue
        if d > today:
            reject("dated in the future")
            continue
        close = _parse_close(item.get("close"))
        if close is None:
            reject("missing or non-numeric close")
            continue
        if close <= 0:
            reject("zero or negative close")
            continue
        by_date.setdefault(d, []).append(close)

    points = []
    for d, closes in sorted(by_date.items()):
        if len(set(closes)) > 1:
            reject("conflicting closes for one date", len(closes))  # no way to tell which is right
            continue
        if len(closes) > 1:
            reject("duplicate of another point", len(closes) - 1)
        points.append((d, closes[0]))
    return points, rejected


def weekdays_between(a: date, b: date) -> int:
    """Weekdays strictly between two dates."""
    n, d = 0, a + timedelta(days=1)
    while d < b:
        n += d.weekday() < 5
        d += timedelta(days=1)
    return n


def weekdays_in(a: date, b: date) -> int:
    """Weekdays from a to b inclusive."""
    return weekdays_between(a - timedelta(days=1), b + timedelta(days=1))


# ---------------------------------------------------------------- indicators


def sma(values: list[float], n: int) -> float | None:
    return sum(values[-n:]) / n if len(values) >= n else None


def rsi(values: list[float], n: int = RSI_PERIOD) -> float | None:
    """Wilder's relative strength index over the closes given."""
    if len(values) < n + 1:
        return None
    deltas = [b - a for a, b in zip(values, values[1:])]
    gain = sum(max(d, 0) for d in deltas[:n]) / n
    loss = sum(max(-d, 0) for d in deltas[:n]) / n
    for d in deltas[n:]:
        gain = (gain * (n - 1) + max(d, 0)) / n
        loss = (loss * (n - 1) + max(-d, 0)) / n
    if loss == 0:
        return 100.0 if gain > 0 else 50.0
    return 100 - 100 / (1 + gain / loss)


def log_fit(points: list[tuple[date, float]]) -> tuple[float, float]:
    """Least-squares line through log price against calendar days. Returns (annualised trend, R squared).

    Calendar days, not row numbers, so a gap stretches the x axis instead of being squeezed out.
    """
    x0 = points[0][0]
    xs = [(d - x0).days for d, _ in points]
    ys = [math.log(c) for _, c in points]
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    syy = sum((y - my) ** 2 for y in ys)
    if sxx == 0:
        return 0.0, 0.0
    slope = sxy / sxx
    r2 = (sxy * sxy) / (sxx * syy) if syy > 0 else 0.0
    return math.exp(slope * 365) - 1, r2


def max_drawdown(values: list[float]) -> float:
    peak, worst = values[0], 0.0
    for v in values:
        peak = max(peak, v)
        worst = min(worst, v / peak - 1)
    return worst


def _rolling(values: list[float], n: int) -> list[float | None]:
    out, total = [], 0.0
    for i, v in enumerate(values):
        total += v
        if i >= n:
            total -= values[i - n]
        out.append(round(total / n, 2) if i >= n - 1 else None)
    return out


# ---------------------------------------------------------------- analysis


def unavailable(reason: str, *, rejected: dict | None = None, window: dict | None = None) -> dict:
    return {
        "status": "unavailable", "reason": reason, "label": None, "strength": None,
        "window": window, "gaps": [], "rejected": rejected or {}, "anomalies": [], "missing": [], "notes": [],
        "facts": [], "metrics": {}, "series": [], "summary": f"Trend analysis is unavailable: {reason}",
    }


def _fmt_day(d: date) -> str:
    return f"{d.day} {d.strftime('%b %Y')}"


def analyse(raw_closes, *, ticker: str, today: date, retrieved_at: str, url: str,
            window_days: int = WINDOW_DAYS, min_points: int = MIN_POINTS) -> dict:
    """Six-month technical trend from daily closes. Pure: the input list is never modified."""
    points, rejected = validate(raw_closes, today)
    if not points:
        why = "the provider returned no usable daily closes" if not rejected else "every price point the provider returned was malformed"
        return unavailable(why, rejected=rejected)

    end = points[-1][0]
    start = end - timedelta(days=window_days)
    window = [(d, c) for d, c in points if d >= start]
    first = window[0][0]
    expected = weekdays_in(first, end)
    info = {"start": first.isoformat(), "end": end.isoformat(), "days": window_days, "sessions": len(window),
            "expected_sessions": expected, "coverage": round(len(window) / expected, 3) if expected else 0.0}
    if len(window) < min_points:
        return unavailable(f"only {len(window)} daily closes in the last {window_days} days; at least {min_points} are needed",
                           rejected=rejected, window=info)

    dates = [d for d, _ in window]
    closes = [c for _, c in window]
    notes: list[str] = []
    gaps = []
    for (a, _), (b, _) in zip(window, window[1:]):
        missing = weekdays_between(a, b)
        if missing >= GAP_WEEKDAYS:
            gaps.append({"after": a.isoformat(), "before": b.isoformat(), "missing_weekdays": missing})
    if gaps:
        total = sum(g["missing_weekdays"] for g in gaps)
        notes.append(f"{len(gaps)} {'gap' if len(gaps) == 1 else 'gaps'} in the price history ({total} weekdays with no close). "
                     "Indicators use only the closes that exist; nothing is filled in.")
    if info["coverage"] < MIN_COVERAGE:
        notes.append(f"Closes exist for {info['coverage']:.0%} of weekdays in the window (below {MIN_COVERAGE:.0%}).")
    if first > start + timedelta(days=14):
        notes.append(f"History starts on {_fmt_day(first)}, so the window covers {(end - first).days} days, not {window_days}.")
    if rejected:
        n = sum(rejected.values())
        reasons = "; ".join(f"{k} ({v})" for k, v in sorted(rejected.items()))
        notes.append(f"{n} price {'point was' if n == 1 else 'points were'} dropped as malformed: {reasons}.")
    if (today - end).days > STALE_DAYS:
        notes.append(f"The latest close is from {_fmt_day(end)}, {(today - end).days} days ago; trading may be suspended or the feed is late.")

    anomalies = []
    for (a, ca), (b, cb) in zip(window, window[1:]):
        move = cb / ca - 1
        if abs(move) > JUMP:
            anomalies.append({"date": b.isoformat(), "move": round(move, 4)})
    if anomalies:
        notes.append(f"{len(anomalies)} single-session {'move' if len(anomalies) == 1 else 'moves'} larger than {JUMP:.0%}; "
                     "this can be a data error or an unadjusted corporate action, so check before relying on the trend.")

    # ---- indicators; any that lack history are listed as missing, never estimated
    last = closes[-1]
    m: dict[str, float] = {"last_close": last, "window_return": last / closes[0] - 1}
    missing: list[dict] = []
    s20, s50 = sma(closes, SMA_SHORT), sma(closes, SMA_LONG)
    if s20 is not None:
        m["sma_20"] = s20
    else:
        missing.append({"key": "sma_20", "label": "20-day average", "reason": f"needs {SMA_SHORT} closes, {len(closes)} available"})
    if s50 is not None:
        m["sma_50"] = s50
        m["price_vs_sma_50"] = last / s50 - 1
    else:
        missing.append({"key": "sma_50", "label": "50-day average", "reason": f"needs {SMA_LONG} closes, {len(closes)} available"})
    if len(closes) >= SMA_LONG + SLOPE_LOOKBACK:
        m["sma_50_slope"] = s50 / sma(closes[:-SLOPE_LOOKBACK], SMA_LONG) - 1
    else:
        missing.append({"key": "sma_50_slope", "label": "Change in the 50-day average",
                        "reason": f"needs {SMA_LONG + SLOPE_LOOKBACK} closes, {len(closes)} available"})
    m["trend_annualised"], m["trend_fit"] = log_fit(window)
    r = rsi(closes)
    if r is not None:
        m["rsi_14"] = r
    m["max_drawdown"] = max_drawdown(closes)
    high = max(closes)
    m["window_high"] = high
    m["from_high"] = last / high - 1
    if missing:
        notes.append("Not enough history for: " + "; ".join(f"{x['label'].lower()} ({x['reason']})" for x in missing) + ".")

    # ---- classification: each confirmation is used only when it could be computed
    t = m["trend_annualised"]
    above = m.get("price_vs_sma_50")
    rising = m.get("sma_50_slope")
    if t > TREND_THRESHOLD and (above is None or above > 0) and (rising is None or rising > 0):
        label = "uptrend"
    elif t < -TREND_THRESHOLD and (above is None or above < 0) and (rising is None or rising < 0):
        label = "downtrend"
    else:
        label = "sideways"
    fit = m["trend_fit"]
    strength = None if label == "sideways" else "strong" if fit >= 0.6 else "moderate" if fit >= 0.3 else "weak"

    # ---- citable figures
    period = f"{_fmt_day(first)} to {_fmt_day(end)}"
    spec = [
        ("last_close", "Last close", "price", None),
        ("window_return", "Price change over the window", "pct", "last close / first close in the window - 1"),
        ("sma_20", "20-day average close", "price", "mean of the last 20 closes"),
        ("sma_50", "50-day average close", "price", "mean of the last 50 closes"),
        ("price_vs_sma_50", "Last close against the 50-day average", "pct", "last close / 50-day average - 1"),
        ("sma_50_slope", "Change in the 50-day average, last 20 sessions", "pct", "50-day average now / 50-day average 20 sessions ago - 1"),
        ("trend_annualised", "Fitted trend, annualised", "pct", "least-squares line through log price against calendar days, scaled to a year"),
        ("trend_fit", "How closely prices follow the trend line (R squared)", "number", "share of log-price variance the fitted line explains, 0 to 1"),
        ("rsi_14", "Relative strength index, 14 sessions", "number", "Wilder's RSI: 100 - 100 / (1 + average gain / average loss)"),
        ("max_drawdown", "Largest fall from a peak in the window", "pct", "lowest close / highest earlier close - 1"),
        ("from_high", "Distance from the window's high", "pct", "last close / highest close in the window - 1"),
    ]
    facts = []
    for key, lbl, unit, formula in spec:
        if key not in m:
            continue
        value = round(m[key], 1 if key == "rsi_14" else 2 if unit in ("price", "number") else 4)
        facts.append({
            "id": f"T{len(facts) + 1}", "key": key, "label": lbl, "value": value, "unit": unit, "period": period,
            "basis": "computed", "formula": formula, "source": SOURCE, "url": url, "retrieved_at": retrieved_at,
        })

    s20s, s50s = _rolling(closes, SMA_SHORT), _rolling(closes, SMA_LONG)
    series = [{"date": d.isoformat(), "close": round(c, 2), "sma_20": a, "sma_50": b}
              for d, c, a, b in zip(dates, closes, s20s, s50s)]

    status = "partial" if notes else "ok"
    return {
        "status": status, "reason": None, "label": label, "strength": strength, "window": info, "gaps": gaps,
        "rejected": rejected, "anomalies": anomalies, "missing": missing, "notes": notes, "facts": facts,
        "metrics": {k: round(v, 6) for k, v in m.items()}, "series": series, "summary": "",
    }


def fid(trend: dict, key: str) -> list[str]:
    fact = next((f for f in trend.get("facts", []) if f["key"] == key), None)
    return [fact["id"]] if fact else []


# ---------------------------------------------------------------- written summary


def rule_summary(trend: dict, fmt) -> str:
    """Plain-language summary built only from computed figures. fmt(fact) formats a value for display."""
    if trend["status"] == "unavailable":
        return trend["summary"]
    facts = {f["key"]: f for f in trend["facts"]}

    def cite(key, size=False):
        f = facts[key]
        shown = fmt({**f, "value": abs(f["value"])}) if size else fmt(f)
        return f"{shown} [{f['id']}]"

    ret = facts["window_return"]["value"]
    parts = [f"Over the window the shares {'rose' if ret >= 0 else 'fell'} {cite('window_return', size=True)}"]
    if "price_vs_sma_50" in facts:
        rel = "above" if facts["price_vs_sma_50"]["value"] >= 0 else "below"
        parts.append(f"the last close is {cite('price_vs_sma_50', size=True)} {rel} its 50-day average")
    if "sma_50_slope" in facts:
        way = "rose" if facts["sma_50_slope"]["value"] >= 0 else "fell"
        parts.append(f"and that average {way} {cite('sma_50_slope', size=True)} over the last 20 sessions")
    reading = "sideways, with no clear direction" if trend["label"] == "sideways" else f"a {trend['strength']} {trend['label']}"
    text = ", ".join(parts[:-1]) + (" " if len(parts) > 1 else "") + parts[-1] if len(parts) > 1 else parts[0]
    text += f". By the stated rules this reads as {reading}; the fitted trend is {cite('trend_annualised')} a year"
    if "rsi_14" in facts:
        text += f", and the 14-session RSI is {cite('rsi_14')}"
    text += "."
    if trend["status"] == "partial":
        text += " Parts of the price history are incomplete; see the notes before relying on it."
    return text


_CITE = re.compile(r"\[([^\]]*)\]")
_NUMBER = re.compile(r"(?<![\w.])-?\d[\d,]*(?:\.\d+)?")
_OPPOSITE = {"uptrend": ("downtrend", "downward trend", "falling trend"), "downtrend": ("uptrend", "upward trend", "rising trend")}


def allowed_numbers(trend: dict) -> list[float]:
    """Numbers a written summary may quote: the figures as displayed, and the rule constants."""
    out = [6.0, float(SMA_SHORT), float(SMA_LONG), float(SLOPE_LOOKBACK), float(RSI_PERIOD), 30.0, 70.0, 100.0]
    for f in trend.get("facts", []):
        v = f["value"]
        out.append(v * 100 if f["unit"] == "pct" else v)
    w = trend.get("window") or {}
    for key in ("start", "end"):
        if w.get(key):
            d = date.fromisoformat(w[key])
            out += [float(d.day), float(d.year)]
    for key in ("sessions", "days"):
        if w.get(key):
            out.append(float(w[key]))
    return out


def check_summary(reply, trend: dict) -> tuple[str | None, str | None]:
    """Accept a model-written summary only if it is grounded. Returns (summary, None) or (None, reason)."""
    if not isinstance(reply, dict):
        return None, "reply was not a JSON object"
    text = reply.get("summary")
    if not isinstance(text, str) or not text.strip():
        return None, "reply had no summary text"
    text = text.strip()
    if len(text) > 700:
        return None, "summary was too long"
    known = {f["id"] for f in trend.get("facts", [])}
    cited = [i.strip() for group in _CITE.findall(text) for i in group.split(",")]
    if not cited:
        return None, "summary cited no figures"
    unknown = [i for i in cited if i not in known]
    if unknown:
        return None, f"summary cited figures that do not exist ({', '.join(unknown[:3])})"
    allowed = allowed_numbers(trend)
    for token in _NUMBER.findall(_CITE.sub(" ", text)):
        v = abs(float(token.replace(",", "")))
        if not any(abs(v - abs(a)) <= max(0.6, abs(a) * 0.01) for a in allowed):
            return None, f"summary quoted {token}, which is not one of the computed figures"
    lower = text.lower()
    if any(word in lower for word in _OPPOSITE.get(trend.get("label") or "", ())):
        return None, f"summary contradicts the rule-based reading ({trend['label']})"
    return text, None
