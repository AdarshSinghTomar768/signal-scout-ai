"""Curated research collector.

Reads per-brand JSON files under data/research/. These files encode signals found by
human-in-the-loop web research (job boards without public APIs, review sites that block
scraping like Trustpilot/G2, Reddit/X threads, company press pages). Each entry must
carry a source URL so every score point can be traced. This is where the higher-
precision signals (complaints, tech stack, trigger events) live.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

from ..models import Signal

logger = logging.getLogger(__name__)
RESEARCH_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "research"


def collect(brand: str, domain: str, research_dir: Path | None = None) -> list[Signal]:
    path = (research_dir or RESEARCH_DIR) / f"{brand}.json"
    if not path.exists():
        return []
    data = json.loads(path.read_text())
    signals = []
    for item in data.get("signals", []):
        try:
            signals.append(Signal(
                brand=brand,
                category=item["category"],
                signal_type=item["signal_type"],
                title=item["title"],
                detail=item.get("detail", ""),
                source_url=item.get("source_url", ""),
                source_name=item.get("source_name", ""),
                source_kind=item.get("source_kind", "research"),
                occurred_at=item.get("occurred_at", ""),
                confidence=float(item.get("confidence", 0.8)),
                evidence=item.get("evidence", []),
                raw=item,
            ))
        except KeyError as exc:
            logger.warning("Skipping malformed research signal for %s: missing %s", brand, exc)
    return signals
