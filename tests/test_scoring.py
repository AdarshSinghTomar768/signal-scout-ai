"""Unit tests for the SignalScout scoring + activation core (no network needed)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from signalscout.activation.outbound import _role, generate_for_top
from signalscout.models import Account, Signal
from signalscout.pipeline import _dedupe, load_accounts
from signalscout.scoring import rank, score_account
from signalscout.taxonomy import load_taxonomy

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def tax():
    return load_taxonomy()


@pytest.fixture(scope="module")
def accounts():
    return load_accounts()


# --------------------------------------------------------------------------- #
# Taxonomy                                                                    #
# --------------------------------------------------------------------------- #
def test_every_account_has_a_taxonomy_entry_for_its_signals(tax, accounts):
    valid = set(tax.all_signal_types())
    for acc in accounts:
        for sig in _signals_for(acc.brand):
            assert (sig.category, sig.signal_type) in valid, (
                f"{acc.brand}: unknown (category, signal_type) "
                f"({sig.category}, {sig.signal_type})"
            )


def _signals_for(brand: str):
    path = PROJECT_ROOT / "data" / "research" / f"{brand}.json"
    if not path.exists():
        return []
    data = json.loads(path.read_text())
    return [Signal(brand=brand, category=s["category"], signal_type=s["signal_type"],
                   title=s["title"], detail=s.get("detail", ""),
                   confidence=float(s.get("confidence", 0.8))) for s in data["signals"]]


def test_taxonomy_points_are_positive(tax):
    for cat, st in tax.all_signal_types():
        assert tax.points_for(cat, st) > 0


# --------------------------------------------------------------------------- #
# Scoring                                                                     #
# --------------------------------------------------------------------------- #
def test_single_strong_signal_scores_its_points(tax):
    acc = Account(1, "Test", "test.com")
    sig = Signal("Test", "hiring", "returns_logistics_ops_role",
                 "Returns Manager", "Open role", confidence=1.0)
    report = score_account(acc, [sig], tax)
    assert report.score == 28.0
    assert report.explanation() == "Returns Manager (+28)"


def test_confidence_discounts_points(tax):
    acc = Account(1, "Test", "test.com")
    sig = Signal("Test", "hiring", "returns_logistics_ops_role",
                 "Returns Manager", "Open role", confidence=0.5)
    report = score_account(acc, [sig], tax)
    assert report.score == 14.0
    assert report.raw_score == 14.0


def test_score_capped_at_max(tax):
    acc = Account(1, "Test", "test.com")
    sigs = [Signal("Test", c, st, f"{c}-{st}", "x", confidence=1.0)
            for c, st in tax.all_signal_types()]
    report = score_account(acc, sigs, tax)
    assert report.score <= tax.max_total


def test_defunct_account_scores_zero(tax):
    acc = Account(1, "Test", "test.com", status="defunct")
    sig = Signal("Test", "hiring", "returns_logistics_ops_role", "Returns Manager", "x", confidence=1.0)
    report = score_account(acc, [sig], tax)
    assert report.score == 0.0
    assert "DEFUNCT" in report.explanation()


def test_no_signals_scores_zero_with_honest_note(tax):
    acc = Account(1, "Test", "test.com")
    report = score_account(acc, [], tax)
    assert report.score == 0.0
    assert "under-researched" in report.explanation()


def test_rank_is_descending(tax, accounts):
    reports = rank(accounts, {a.brand: _signals_for(a.brand) for a in accounts}, tax)
    scores = [r.score for r in reports]
    assert scores == sorted(scores, reverse=True)


# --------------------------------------------------------------------------- #
# Dedupe                                                                      #
# --------------------------------------------------------------------------- #
def test_dedupe_normalizes_duplicate_titles():
    sigs = [
        Signal("A", "growth", "funding_round", "Caraway Raises $35M - Business Insider", "x"),
        Signal("A", "growth", "funding_round", "Caraway Raises $35M - CNBC", "x"),
        Signal("A", "growth", "funding_round", "Caraway Raises $35M", "x"),
    ]
    out = _dedupe(sigs)
    assert len(out) == 1


def test_dedupe_keeps_distinct_events():
    sigs = [
        Signal("A", "growth", "funding_round", "Caraway Raises $35M", "x"),
        Signal("A", "growth", "scale_inflection", "Caraway Hits 100k Subscribers", "x"),
    ]
    out = _dedupe(sigs)
    assert len(out) == 2


# --------------------------------------------------------------------------- #
# Activation                                                                  #
# --------------------------------------------------------------------------- #
def test_outbound_references_only_captured_signals(tax, accounts):
    reports = rank(accounts, {a.brand: _signals_for(a.brand) for a in accounts}, tax)
    seqs = generate_for_top(reports, tax, top_n=5)
    assert len(seqs) == 5
    for seq in seqs:
        for sig in seq.signals_referenced:
            # every referenced signal must be present in the account's research file
            src = _signals_for(seq.account.brand)
            assert any(s.title == sig["title"] for s in src), f"{seq.account.brand}: referenced signal not captured"


def test_outbound_is_not_generic(tax, accounts):
    reports = rank(accounts, {a.brand: _signals_for(a.brand) for a in accounts}, tax)
    seqs = generate_for_top(reports, tax, top_n=5)
    bodies = " ".join(s.linkedin_message + s.email_body for s in seqs)
    for brand in [s.account.brand for s in seqs]:
        assert brand.lower() in bodies.lower()
    # placeholders preserved for the SDR to fill
    assert "{{first_name}}" in bodies


def test_role_extraction():
    assert _role(Signal("X", "hiring", "returns_logistics_ops_role",
                        "Open 'Warranty + Support Manager, CX' role owning warranty claims, RMA", "")) \
        == "Warranty + Support Manager, CX"
    assert _role(Signal("X", "hiring", "returns_logistics_ops_role",
                        "Customer Logistics Manager open: 3PL, OTIF, EDI, $90-115k + bonus + equity", "")) \
        == "Customer Logistics Manager"
