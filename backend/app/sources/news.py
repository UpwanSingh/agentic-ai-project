"""Recent coverage from the Google News RSS feed. No API key needed."""

import logging
import re
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from html import unescape

import httpx

log = logging.getLogger(__name__)

FEED = "https://news.google.com/rss/search"
_TAG = re.compile(r"<[^>]+>")
LEGAL_SUFFIX = re.compile(r"\b(limited|ltd\.?|inc\.?|corporation|corp\.?|plc)\s*$", re.I)
# Market round-ups mention dozens of stocks and say little about any one company.
ROUNDUP = re.compile(r"gainers|losers|stocks to (watch|buy)|market (live|today|wrap)|sensex today|nifty today|share price today live", re.I)
_STOP = {"share", "shares", "stock", "stocks", "the", "and", "of", "india", "limited", "ltd", "company", "industries", "services"}


def keywords(company: str, ticker: str, query: str) -> set[str]:
    """Terms that a relevant story should mention: ticker root, distinctive name words, custom search words."""
    words = {ticker.split(".")[0].lower()}
    name = LEGAL_SUFFIX.sub("", company).strip()
    words |= {w.lower() for w in re.findall(r"[A-Za-z]{3,}", name) if w.lower() not in _STOP}
    words |= {w.lower() for w in re.findall(r"[A-Za-z]{3,}", query) if w.lower() not in _STOP}
    return words


def is_relevant(item: dict, words: set[str]) -> bool:
    if ROUNDUP.search(item["title"]):
        return False
    text = re.findall(r"[a-z]+", f"{item['title']} {item.get('summary', '')}".lower())
    return any(w in words for w in text)


def fetch_google_news(query: str, days: int = 30, limit: int = 20) -> list[dict]:
    params = {"q": f"{query} when:{days}d", "hl": "en-IN", "gl": "IN", "ceid": "IN:en"}
    try:
        resp = httpx.get(FEED, params=params, timeout=15, follow_redirects=True)
        resp.raise_for_status()
        root = ET.fromstring(resp.content)
    except Exception as exc:
        log.warning("google news failed for %r: %s", query, exc)
        return []

    items = []
    for node in root.iterfind("./channel/item"):
        title = unescape(node.findtext("title") or "").strip()
        source = node.find("source")
        publisher = source.text.strip() if source is not None and source.text else "Google News"
        # Google appends " - Publisher" to every headline.
        if title.endswith(f" - {publisher}"):
            title = title[: -len(publisher) - 3].strip()
        published = node.findtext("pubDate")
        try:
            published = parsedate_to_datetime(published).isoformat() if published else None
        except (TypeError, ValueError):
            published = None
        items.append(
            {
                "title": title,
                "summary": _TAG.sub("", unescape(node.findtext("description") or ""))[:400].strip(),
                "url": node.findtext("link"),
                "publisher": publisher,
                "published": published,
                "via": "Google News",
            }
        )
        if len(items) >= limit:
            break
    return items
