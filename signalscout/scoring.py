"""Explainable, rule-based intent scorer.

Every captured signal is mapped through the taxonomy to a point value, discounted by
the researcher's confidence in that observation (0..1), summed, and capped at 100.
The breakdown produced here is exactly what a sales leader should be able to read and
push back on: each "+N points" traces to a concrete sourced observation.

Design notes (why this is defensible, not a black box):
  * Points are category-level weights made concrete per signal type. The taxonomy file
    is the single source of truth, so changing judgment = editing one YAML, not code.
  * Confidence discounting means a Reddit anecdote contributes less than a job board
    posting, without us having to defend arbitrary fudge factors in code.
  * We report raw_score too, so nobody can claim we hid "cap" behavior.
  * An account with zero captured signals scores 0 and is flagged as under-researched,
    not "low intent" - the score is a measurement of *captured* intent.
"""
from __future__ import annotations

from .models import Account, IntentReport, ScoreLine, Signal
from .taxonomy import Taxonomy


def score_account(account: Account, signals: list[Signal], tax: Taxonomy) -> IntentReport:
    lines: list[ScoreLine] = []
    raw = 0.0
    for s in signals:
        pts = tax.points_for(s.category, s.signal_type)
        weighted = pts * s.confidence
        raw += weighted
        label = tax.label_for(s.category, s.signal_type)
        lines.append(ScoreLine(
            signal=s,
            points=weighted,
            explanation=(
                f"{label} ({s.title}) -> base {pts:.0f} pts "
                f"x confidence {s.confidence:.2f} = {weighted:.1f}"
            ),
        ))
    if account.status == "defunct":
        report = IntentReport(
            account=account,
            score=0.0,
            raw_score=0.0,
            lines=sorted(lines, key=lambda l: l.points, reverse=True),
        )
        report.notes.append(
            "Account marked DEFUNCT (brand shuttered / domain repurposed) — no live buying "
            "intent. Signals below are the historical record only."
        )
        return report
    report = IntentReport(
        account=account,
        score=min(tax.max_total, raw),
        raw_score=raw,
        lines=sorted(lines, key=lambda l: l.points, reverse=True),
    )
    if not signals:
        report.notes.append(
            "No signals captured for this account. Coverage gap, not evidence of low intent."
        )
    return report


def rank(accounts: list[Account], signals_by_brand: dict[str, list[Signal]], tax: Taxonomy) -> list[IntentReport]:
    reports = [score_account(a, signals_by_brand.get(a.brand, []), tax) for a in accounts]
    return sorted(reports, key=lambda r: r.score, reverse=True)
