"""Core data model for SignalScout.

The pipeline moves through four object types:
  Account   -> the 25 D2C brands we are prospecting
  Signal    -> one sourced, time-stamped observation about an account
  IntentReport -> account + captured signals + explainable score
"""
from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass, field


def utc_now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")


@dataclass
class Account:
    id: int
    brand: str
    domain: str
    notes: str = ""
    gmv_band: str = ""  # "$5-100M" assumed unless research shows otherwise
    status: str = "active"  # active | defunct | inactive


@dataclass
class Signal:
    brand: str
    category: str            # hiring | complaints | tech_stack | trigger_event | growth
    signal_type: str         # key inside taxonomy.categories[category].signal_types
    title: str
    detail: str
    source_url: str = ""
    source_name: str = ""
    source_kind: str = ""    # job_board | news_rss | research | review_site | company_page
    captured_at: str = field(default_factory=utc_now)
    occurred_at: str = ""    # when the underlying event happened, if known
    confidence: float = 0.8  # 0..1, how sure we are the signal is real & current
    evidence: list[str] = field(default_factory=list)
    raw: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "brand": self.brand,
            "category": self.category,
            "signal_type": self.signal_type,
            "title": self.title,
            "detail": self.detail,
            "source_url": self.source_url,
            "source_name": self.source_name,
            "source_kind": self.source_kind,
            "captured_at": self.captured_at,
            "occurred_at": self.occurred_at,
            "confidence": self.confidence,
            "evidence": self.evidence,
            "raw": self.raw,
        }


@dataclass
class ScoreLine:
    signal: Signal
    points: float
    explanation: str


@dataclass
class IntentReport:
    account: Account
    score: float           # 0..100, capped
    raw_score: float       # uncapped sum of confidence-weighted points
    lines: list[ScoreLine] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def explanation(self) -> str:
        if self.account.status == "defunct":
            return "Account DEFUNCT (shuttered / domain repurposed) — no live buying intent."
        if not self.lines:
            return "No captured signals — score 0. Likely under-researched, not necessarily low intent."
        top = sorted(self.lines, key=lambda l: l.points, reverse=True)
        return "; ".join(
            f"{l.signal.title} (+{l.points:.0f})" for l in top[:4]
        )

    def to_dict(self) -> dict:
        return {
            "account": {
                "id": self.account.id,
                "brand": self.account.brand,
                "domain": self.account.domain,
                "gmv_band": self.account.gmv_band,
                "status": self.account.status,
            },
            "score": round(self.score, 1),
            "raw_score": round(self.raw_score, 1),
            "explanation": self.explanation(),
            "signals": [l.signal.to_dict() for l in self.lines],
            "notes": self.notes,
        }
