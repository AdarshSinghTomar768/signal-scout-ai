"""Pipeline orchestration: accounts -> capture -> score -> rank -> activate."""
from __future__ import annotations

import csv
import json
import logging
from pathlib import Path

from .activation.outbound import OutboundSequence, generate_for_top
from .collectors import collect_ats, collect_news, collect_research
from .models import Account, IntentReport, Signal, utc_now
from .scoring import rank
from .taxonomy import Taxonomy

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
OUTPUTS_DIR = PROJECT_ROOT / "outputs"


def load_accounts(path: Path | None = None) -> list[Account]:
    path = path or DATA_DIR / "accounts.csv"
    accounts = []
    with open(path, newline="") as fh:
        for row in csv.DictReader(fh):
            accounts.append(Account(
                id=int(row["id"]),
                brand=row["brand"].strip(),
                domain=row["domain"].strip(),
                notes=row.get("notes", ""),
                gmv_band=row.get("gmv_band", "$5M-100M"),
                status=row.get("status", "active").strip() or "active",
            ))
    return accounts


def capture_signals(account: Account, include_network: bool = True) -> list[Signal]:
    """Run all collectors for one account; returns deduplicated signal list.

    Curated research signals (high precision, verified) take precedence: an auto-news
    headline of the same (category, signal_type) is dropped so one event is never
    scored twice.
    """
    research = collect_research(account.brand, account.domain)
    signals: list[Signal] = list(research)
    if include_network:
        signals += collect_ats(account.brand, account.domain)
        auto = collect_news(account.brand, account.domain)
        covered = {(s.category, s.signal_type) for s in research if s.confidence >= 0.6}
        signals += [s for s in auto if (s.category, s.signal_type) not in covered]
    return _dedupe(signals)


def _normalize_title(title: str) -> str:
    import re
    t = title.lower()
    # strip trailing source attribution BEFORE collapsing punctuation ("- Yahoo Finance")
    t = re.sub(r"(-|\|)\s*(yahoo finance|aol|retaildive|retail dive|business wire|pr newswire|retail touchpoints|business insider|modern retail|food business news|fashion network|drink retail|theindustry\.beauty|dailyvoice|fortune|cnbc|techcrunch|inc\.com|fooddive|brewbound|beverage industry|marketing dive|apparel resources|bizjournals).*$", "", t)
    t = re.sub(r"[\W_]+", " ", t)
    return " ".join(t.split())


def _dedupe(signals: list[Signal]) -> list[Signal]:
    seen: set[tuple] = set()
    out: list[Signal] = []
    for s in signals:
        key = (s.category, s.signal_type, _normalize_title(s.title)[:80])
        if key in seen:
            continue
        seen.add(key)
        out.append(s)
    return out


def run(
    accounts: list[Account] | None = None,
    taxonomy: Taxonomy | None = None,
    include_network: bool = True,
    cache_signals: bool = True,
    use_llm: bool = False,
) -> tuple[list[IntentReport], list[Signal], list[OutboundSequence]]:
    """End-to-end: capture -> score -> rank -> generate outbound for top 5."""
    tax = taxonomy or Taxonomy()
    accounts = accounts or load_accounts()
    all_signals: list[Signal] = []
    signals_by_brand: dict[str, list[Signal]] = {}
    for acc in accounts:
        sigs = capture_signals(acc, include_network=include_network)
        signals_by_brand[acc.brand] = sigs
        all_signals.extend(sigs)
        logger.info("%-18s -> %d signals", acc.brand, len(sigs))
        if cache_signals and sigs:
            _cache(acc.brand, sigs)

    reports = rank(accounts, signals_by_brand, tax)
    sequences = generate_for_top(reports, tax, top_n=5, use_llm=use_llm)
    return reports, all_signals, sequences


def _cache(brand: str, signals: list[Signal]) -> None:
    out = DATA_DIR / "signals" / f"{brand}.json"
    out.write_text(json.dumps([s.to_dict() for s in signals], indent=2, default=str))


def export(
    reports: list[IntentReport],
    sequences: list[OutboundSequence],
    out_dir: Path | None = None,
    as_of: str | None = None,
) -> dict[str, Path]:
    """Write scored list (csv+json) and the outbound sequences markdown."""
    out_dir = out_dir or OUTPUTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    as_of = as_of or utc_now()

    csv_path = out_dir / "scored_accounts.csv"
    with open(csv_path, "w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["rank", "brand", "domain", "status", "score", "raw_score", "explanation", "signal_count"])
        for i, r in enumerate(reports, start=1):
            writer.writerow([
                i, r.account.brand, r.account.domain, r.account.status,
                f"{r.score:.1f}", f"{r.raw_score:.1f}",
                r.explanation(), len(r.lines),
            ])

    json_path = out_dir / "scored_accounts.json"
    json_path.write_text(json.dumps(
        {
            "as_of": as_of,
            "taxonomy_version": "1.0",
            "accounts": [r.to_dict() for r in reports],
        },
        indent=2, default=str,
    ))

    md_path = out_dir / "outbound_sequences.md"
    parts = [f"# Outbound activation — top {len(sequences)} accounts\n",
             f"_Generated {as_of}_\n"]
    for i, seq in enumerate(sequences, start=1):
        parts.append(f"\n---\n\n## {i}. {seq.account.brand} (score {seq.score:.0f}/100)\n")
        parts.append(f"**Engine:** {seq.engine}\n")
        parts.append(f"\n**Signals referenced:**\n")
        for sig in seq.signals_referenced:
            parts.append(f"- *{sig['title']}* — {sig.get('detail','')} "
                         f"(source: {sig.get('source_url') or sig.get('source_name')})")
        parts.append(f"\n### LinkedIn message\n\n{seq.linkedin_message}\n")
        parts.append(f"\n### Follow-up email\n\n**Subject:** {seq.email_subject}\n\n{seq.email_body}\n")

    md_path.write_text("\n".join(parts))

    return {"csv": csv_path, "json": json_path, "markdown": md_path}
