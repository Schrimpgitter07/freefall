"""Well-known sites an instant `open <name>` may mean when no app has that
name ("open YouTube" for the website), and fixed URL templates for instant
web commands (#3507: google, search YouTube/Wikipedia/GitHub/Google, maps,
directions).

`SITES` is a fixed, curated table: a name maps to the https root of its site,
and nothing else. Used only after an instant open found no app or folder by
that name (Session.run_instant); a planner's own `open` after a name not found
keeps the full link block (SessionBrain.refuses_link_after_not_found).

`quick_web_url` uses separate fixed https templates (`SEARCH_SITES`,
`MAPS_SEARCH_URL`, `DIRECTIONS_URL`). The host is never derived from user
input, user text is only URL-encoded into the single query parameter, and
every returned URL is checked against `MAX_LINK_CHARS` and `link_error`.

Client note: the macOS client executes `open "https://..."`. The Linux and
Windows Rust clients currently plan `open` only in dry-run and refuse it in
acting modes (`clients/core/src/session.rs`: "this client cannot open apps or
folders yet", or `off_target_app` in Private mode). This module only produces
Python-side `open` lines; Rust clients are unchanged.
"""

from __future__ import annotations

import re
from urllib.parse import quote_plus

from .open_links import MAX_LINK_CHARS, link_error

# Keep it short: each entry is a name people say for the site itself.
SITES = {
    "youtube": "https://youtube.com",
    "github": "https://github.com",
    "gmail": "https://mail.google.com",
    "google drive": "https://drive.google.com",
    "google docs": "https://docs.google.com",
    "google maps": "https://maps.google.com",
    "wikipedia": "https://wikipedia.org",
    "reddit": "https://reddit.com",
    "linkedin": "https://linkedin.com",
    "amazon": "https://amazon.com",
    "aliexpress": "https://aliexpress.com",
}

# Fixed https templates for instant web commands (#3507).
SEARCH_SITES = {
    "google": "https://www.google.com/search?q={q}",
    "youtube": "https://www.youtube.com/results?search_query={q}",
    "wikipedia": "https://en.wikipedia.org/wiki/Special:Search?search={q}",
    "github": "https://github.com/search?q={q}",
}
MAPS_SEARCH_URL = "https://www.google.com/maps/search/?api=1&query={q}"
DIRECTIONS_URL = "https://www.google.com/maps/dir/?api=1&destination={q}"

# Product names after "google" that are more likely an app/site name than a query.
_GOOGLE_APPS = frozenset(
    {
        "chrome",
        "calendar",
        "translate",
        "meet",
        "photos",
        "keep",
        "earth",
        "cloud",
        "classroom",
        "sheets",
        "slides",
        "forms",
        "mail",
    }
)

_LEAD = re.compile(r"^(?:the\s+)")
_TAIL = re.compile(r"\s+(?:website|web\s+site|site)$")
# Multi-step phrases stay on the planner path; plain noun pairs ("cats and dogs") match.
_MULTI_STEP = re.compile(
    r";|\bthen\b|\band\s+(?:then|play|open|click|press|book|buy|compare|pick|choose|save|send|"
    r"download|install|scroll|read|tell|summarize|find|list|show|check|share|add|put|type|write|"
    r"close|bookmark|subscribe|like|comment|copy|paste|message|email|call|watch|listen|filter|sort)\b",
    re.I,
)
_QUICK_GOOGLE = re.compile(r"^google\s+(.+)$", re.I)
_QUICK_SEARCH = re.compile(r"^search\s+(?:on\s+)?([a-z]+)\s+for\s+(.+)$", re.I)
_QUICK_MAPS = re.compile(r"^show\s+(.+?)\s+on\s+(?:google\s+)?maps$", re.I)
_QUICK_DIRECTIONS = re.compile(r"^(?:get\s+)?directions\s+to\s+(.+)$", re.I)


def site_for(name: str) -> str | None:
    """The https root for `name` when the table lists it ("YouTube",
    "the GitHub website"), else None."""
    if not isinstance(name, str):
        return None
    key = " ".join(name.strip().strip("\"'“”‘’").lower().split())
    key = _TAIL.sub("", _LEAD.sub("", key))
    return SITES.get(key)


def _build_url(template: str, query: str) -> str | None:
    if _MULTI_STEP.search(query):
        return None
    q = " ".join(query.strip().split())
    if not q or not q.isprintable():
        return None
    url = template.format(q=quote_plus(q))
    if len(url) > MAX_LINK_CHARS or link_error(url):
        return None
    return url


def quick_web_url(text: str) -> str | None:
    """Return a validated https URL for a curated quick-web command (#3507),
    or None when the phrase is unknown, multi-step, ambiguous, or unsafe."""
    if not isinstance(text, str) or "\n" in text or "\r" in text:
        return None
    # Collapse inline whitespace (tabs, nonbreaking spaces) before the
    # printability check, which still rejects control and bidi characters.
    cleaned = " ".join(text.strip().split())
    if not cleaned or not cleaned.isprintable():
        return None
    if m := _QUICK_SEARCH.match(cleaned):
        template = SEARCH_SITES.get(m.group(1).lower())
        return _build_url(template, m.group(2)) if template else None
    if m := _QUICK_MAPS.match(cleaned):
        return _build_url(MAPS_SEARCH_URL, m.group(1))
    if m := _QUICK_DIRECTIONS.match(cleaned):
        return _build_url(DIRECTIONS_URL, m.group(1))
    if m := _QUICK_GOOGLE.match(cleaned):
        query = m.group(1)
        qkey = " ".join(query.lower().split())
        if f"google {qkey}" in SITES or qkey in _GOOGLE_APPS:
            return None
        return _build_url(SEARCH_SITES["google"], query)
    return None
