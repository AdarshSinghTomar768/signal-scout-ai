"""ATS job-board collector.

Uses the three large public, key-free job-board APIs that D2C brands typically embed
on their careers pages: Greenhouse, Lever, and Ashby. These endpoints are designed to
be consumed by third parties (they power embedded job widgets), so querying them is
within their intended use and ToS.

Coverage is intentionally partial: many brands run a custom or Workday careers page
that has no public machine-readable feed, and we prefer honest zero-coverage over
guessing a slug.
"""
from __future__ import annotations

import json
import logging
import re
import urllib.parse
import urllib.request
from dataclasses import dataclass, field

from ..models import Signal

logger = logging.getLogger(__name__)

TIMEOUT = 15
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) SignalScout/1.0"}

# slug -> (system, display board name) for boards that answered 200 in testing.
# Keys are the exact brand names used in data/accounts.csv. An absent entry means
# "no public machine-readable feed found for this brand on this system".
KNOWN_SLUGS: dict[str, dict[str, str]] = {
    "Vuori": {"gh": "vuori"},
    "Feastables": {"gh": "feastables"},
    "Olipop": {"gh": "olipop"},
    "Liquid Death": {"gh": "liquiddeath"},
    "Manscaped": {"gh": "manscaped"},
    "Brooklinen": {"gh": "brooklinen", "ash": "brooklinen"},
    "Rothy's": {"ash": "rothys"},
    "Blueland": {"lev": "blueland"},
    "Our Place": {"lev": "our-place"},
}

# Role keyword -> hiring signal type. Ordered, most specific first.
_HIRING_PATTERNS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"return(s|s operations)?\b|reverse logistics|returns specialist|returns manager", re.I), "returns_logistics_ops_role"),
    (re.compile(r"cx platform|customer experience platform|post.purchase|experience platform", re.I), "returns_logistics_ops_role"),
    (re.compile(r"logistics|fulfillment|supply chain|warehouse ops|distribution", re.I), "returns_logistics_ops_role"),
    (re.compile(r"head of (customer|cx)|director of (customer|cx)|vp.?customer|customer experience lead|director of service", re.I), "cx_leadership_role"),
    (re.compile(r"customer support|customer service|cx associate|support specialist|care associate|client success", re.I), "cx_support_role"),
    (re.compile(r"ecommerce? engineer|shopify|platform engineer|head of (engineering|technology)|software engineer|front.?end engineer", re.I), "ecommerce_engineering_role"),
    (re.compile(r"operations manager|director of operations|vp operations|head of operations|supply chain|growth manager|general manager", re.I), "operations_role"),
]


@dataclass
class _Board:
    brand: str
    domain: str
    system: str
    slug: str
    board_name: str = ""


def _get_json(url: str) -> dict | None:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _classify(title: str) -> str | None:
    for pattern, signal_type in _HIRING_PATTERNS:
        if pattern.search(title):
            return signal_type
    return None


def _boards_for(brand: str, domain: str) -> list[_Board]:
    boards = []
    slug_map = KNOWN_SLUGS.get(brand, {})
    for system, slug in slug_map.items():
        boards.append(_Board(brand=brand, domain=domain, system=system, slug=slug))
    return boards


def _fetch_greenhouse(board: _Board) -> list[dict]:
    url = f"https://boards-api.greenhouse.io/v1/boards/{board.slug}/jobs"
    data = _get_json(url)
    jobs = []
    for j in data.get("jobs", []):
        loc = (j.get("location") or {}).get("name", "")
        is_flex = isinstance(j.get("location"), dict) and bool(j["location"].get("flexible"))
        jobs.append({
            "title": j["title"],
            "url": j.get("absolute_url", ""),
            "location": loc,
            "updated_at": j.get("updated_at", ""),
            "department": (j.get("metadata") or [{}])[0].get("value", "") if j.get("metadata") else "",
            "internal": j.get("internal", False),
        })
    return jobs


def _get_dict(value, default=None):
    return value if isinstance(value, dict) else (default or {})


def _fetch_lever(board: _Board) -> list[dict]:
    url = f"https://api.lever.co/v0/postings/{board.slug}?mode=json"
    data = _get_json(url)
    if not isinstance(data, list):
        return []
    jobs = []
    for j in data:
        if j.get("deadline") and j.get("deadline") != "2999-12-31T23:59:59.999Z":
            continue  # expired posting
        text = j.get("text", "")
        if isinstance(text, list):
            text = " ".join(str(part) for part in text)
        elif not isinstance(text, str):
            text = str(text)
        lists = j.get("lists") or []
        if lists and isinstance(lists[0], dict):
            for a in lists[0].get("content", []) if isinstance(lists[0].get("content"), list) else []:
                text += " " + a.get("title", "")
        text = text.lower()
        cats = _get_dict(j.get("categories"))
        jobs.append({
            "title": j.get("text", "") if isinstance(j.get("text"), str) else (j.get("text") or [""])[0],
            "url": j.get("hostedUrl", ""),
            "location": cats.get("location", ""),
            "updated_at": j.get("createdAt", ""),
            "department": cats.get("team", ""),
            "internal": False,
        })
    return jobs


def _fetch_ashby(board: _Board) -> list[dict]:
    url = f"https://api.ashbyhq.com/posting-api/job-board/{board.slug}"
    data = _get_json(url)
    jobs = []
    for j in data.get("jobs", []):
        jobs.append({
            "title": j.get("title", ""),
            "url": j.get("jobUrl", ""),
            "location": j.get("location", ""),
            "updated_at": j.get("publishedAt", ""),
            "department": j.get("department", "") or j.get("team", ""),
            "internal": False,
        })
    return jobs


_FETCHERS = {"gh": _fetch_greenhouse, "lev": _fetch_lever, "ash": _fetch_ashby}
_SYSTEM_NAME = {"gh": "Greenhouse", "lev": "Lever", "ash": "Ashby"}


def _to_signal(board: _Board, job: dict) -> Signal | None:
    title = job.get("title", "")
    sig_type = _classify(title)
    if not sig_type:
        return None
    loc = job.get("location", "")
    detail = f"Open role on {_SYSTEM_NAME[board.system]}: “{title}”"
    if loc:
        detail += f" ({loc})"
    detail += "."
    return Signal(
        brand=board.brand,
        category="hiring",
        signal_type=sig_type,
        title=title,
        detail=detail,
        source_url=job.get("url", ""),
        source_name=f"{board.domain} careers ({_SYSTEM_NAME[board.system]})",
        source_kind="job_board",
        occurred_at=job.get("updated_at", ""),
        confidence=0.9,
        evidence=[detail],
        raw=job,
    )


def collect(brand: str, domain: str) -> list[Signal]:
    """Collect hiring signals for one brand from its known public ATS feeds."""
    signals: list[Signal] = []
    for board in _boards_for(brand, domain):
        try:
            jobs = _FETCHERS[board.system](board)
        except Exception as exc:  # network errors -> honest zero coverage
            logger.warning("ATS fetch failed for %s (%s): %s", brand, board.system, exc)
            continue
        open_jobs = [j for j in jobs if not j.get("internal")]
        for job in open_jobs:
            sig = _to_signal(board, job)
            if sig:
                signals.append(sig)
    return signals
