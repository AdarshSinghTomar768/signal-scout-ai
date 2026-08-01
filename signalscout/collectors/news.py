"""Google News RSS collector (free, no key).

Searches Google News RSS for per-brand operational keywords and classifies hits into
growth / trigger / complaints signal types. This is a low-precision sweep: news items
are hints that get verified and given real context in the curated `research` JSON
collector. We keep them but mark confidence accordingly.
"""
from __future__ import annotations

import logging
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed

from ..models import Signal

logger = logging.getLogger(__name__)

UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) SignalScout/1.0"}
TIMEOUT = 15

QUERIES = [
    "{brand} funding raised",
    "{brand} stores retail expansion",
    "{brand} customer experience OR returns OR shipping",
    '{brand} new CEO OR CTO OR "customer experience officer"',
]

# (regex, category, signal_type)
_RULES: list[tuple[re.Pattern, str, str]] = [
    (re.compile(r"raise[ds]|series [abc]|seed round|valuation", re.I), "growth", "funding_round"),
    (re.compile(r"acqui|merger|takeover|bought by|private equity|restructuring", re.I), "trigger_event", "pe_acquisition_reorg"),
    (re.compile(r"new store|stores|retail partn|wholesale|target|walmart|amazon|opening|expansion", re.I), "growth", "channel_expansion"),
    (re.compile(r'new (ceo|cto|chief)|appoints|hires|named (head|director|vp)|"customer experience"', re.I), "trigger_event", "founder_ceo_activity"),
    (re.compile(r"return friction|returns policy|refund|shipping delay|long shipping|delivery delay", re.I), "complaints", "shipping_delay"),
]

# Brand-token gate: a headline must mention the brand (or an obvious variant) to be
# counted. This removes the classic Google-News false positives (e.g. "Ridge
# Biotechnologies" for Ridge Wallet, "The Souled Store" for Olipop).
BRAND_VARIANTS: dict[str, list[str]] = {
    "Chubbies": ["chubbies"],
    "Rothy's": ["rothy"],
    "Brooklinen": ["brooklinen", "marlow"],
    "Solo Stove": ["solo stove", "solo brands", "solostove"],
    "Vuori": ["vuori"],
    "Outdoor Voices": ["outdoor voices", "outdoorvoices"],
    "Blueland": ["blueland"],
    "True Classic": ["true classic", "trueclassic"],
    "Feastables": ["feastables"],
    "Kosas": ["kosas"],
    "Olipop": ["olipop", "oli pop", "pop sips"],
    "Magic Spoon": ["magic spoon", "magicspoon"],
    "Liquid Death": ["liquid death", "liquiddeath"],
    "Poppi": ["poppi"],
    "Graza": ["graza"],
    "Ridge Wallet": ["ridge wallet", "ridge.com"],
    "Manscaped": ["manscaped", "manscaped"],
    "Native Deodorant": ["native"],
    "Beardbrand": ["beardbrand"],
    "Caraway": ["caraway"],
    "Our Place": ["our place", "fromourplace"],
    "Jones Road Beauty": ["jones road", "jonesroad"],
    "Tushy": ["tushy"],
    "Momofuku Goods": ["momofuku"],
    "Parade Underwear": ["parade", "yourparade"],
}


def _mentions_brand(brand: str, title: str) -> bool:
    variants = BRAND_VARIANTS.get(brand, [brand.lower()])
    lower = title.lower()
    return any(re.search(r"\b" + re.escape(v) + r"\b", lower) for v in variants)


# Headlines about a *different* company that happens to share the brand name
# (Caraway the healthcare startup, Caraway Therapeutics, Ridge Biotechnologies...),
# or pure marketing/agency pieces that are not operational signals.
_NEGATIVE = re.compile(
    r"healthcare|virtual care|therapeutics|biotech|pharma|clinical|medtech|diagnostics|"
    r"agency|advertising|media agency|influencer|pr boxes|marketing campaign",
    re.I,
)


def _is_noise(brand: str, title: str) -> bool:
    return bool(_NEGATIVE.search(title))


def _get_rss(url: str) -> str:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return resp.read().decode("utf-8", "ignore")


def _parse_items(xml_text: str) -> list[tuple[str, str, str]]:
    root = ET.fromstring(xml_text)
    out = []
    for item in root.iter("item"):
        title = item.findtext("title") or ""
        link = item.findtext("link") or ""
        date = item.findtext("pubDate") or ""
        if title and link:
            out.append((title, link, date))
    return out


def collect(brand: str, domain: str) -> list[Signal]:
    signals: list[Signal] = []
    urls = [
        "https://news.google.com/rss/search?" + urllib.parse.urlencode({"q": q.format(brand=brand)})
        for q in QUERIES
    ]

    def fetch_one(url: str) -> list[tuple[str, str, str]]:
        try:
            return _parse_items(_get_rss(url))
        except Exception as exc:
            logger.warning("News RSS failed for %s (%s): %s", brand, url, exc)
            return []

    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(fetch_one, u) for u in urls]
        for fut in as_completed(futures):
            items = fut.result()
            for title, link, date in items[:8]:
                if not _mentions_brand(brand, title) or _is_noise(brand, title):
                    continue
                if not _recent(date):
                    continue
                for pattern, cat, sig_type in _RULES:
                    if pattern.search(title):
                        signals.append(Signal(
                            brand=brand,
                            category=cat,
                            signal_type=sig_type,
                            title=title,
                            detail=f"News headline: “{title}”",
                            source_url=link,
                            source_name="Google News",
                            source_kind="news_rss",
                            occurred_at=date,
                            confidence=0.4,  # headline-level, unverified detail
                            evidence=[title],
                        ))
                        break
    return _cap_per_type(signals)


# A news sweep must not let one event be scored multiple times (e.g. six headlines
# about the same funding round). Cap at 2 items per (category, signal_type) per brand.
def _cap_per_type(signals: list[Signal], max_per_type: int = 2) -> list[Signal]:
    from collections import defaultdict
    buckets: dict[tuple, list[Signal]] = defaultdict(list)
    for s in signals:
        buckets[(s.category, s.signal_type)].append(s)
    out = []
    for bucket in buckets.values():
        bucket.sort(key=lambda s: s.occurred_at, reverse=True)
        out.extend(bucket[:max_per_type])
    return out


_RECENT_CUTOFF = (2025, 1, 1)


def _recent(pubdate: str, cutoff: tuple[int, int, int] = _RECENT_CUTOFF) -> bool:
    """Keep headlines published on/after the cutoff. Unparseable dates are kept."""
    if not pubdate:
        return True
    try:
        from email.utils import parsedate_to_datetime
        year, month, _ = parsedate_to_datetime(pubdate).timetuple()[:3]
        return (year, month) >= cutoff[:2]
    except Exception:
        return True
