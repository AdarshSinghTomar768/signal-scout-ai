# SignalScout AI

Intent capture & outbound activation for ClickPost. Scans 25 US D2C brands for post-purchase
"buying intent" signals, scores/ranks them with explainable reasoning, and drafts a personalized
LinkedIn + email sequence for the top 5.

Read `MEMO.md` for the Layer-1 intent model, methodology, and tradeoffs.

## Requirements

- Python 3.10+
- `pip install -r requirements.txt` (needs PyYAML; `openai` only if you use `--llm`)

## Quickstart

```bash
pip install -r requirements.txt

# Full pipeline: curated research + LIVE ATS (Greenhouse/Lever/Ashby) + Google News RSS
python -m signalscout

# Deterministic, no network: curated research signals only
python -m signalscout --offline

# Optional: LLM-polished outbound copy (needs OPENAI_API_KEY)
python -m signalscout --offline --llm

# Verbose per-source logging
python -m signalscout -v
```

## Outputs (`outputs/`)

| File | Contents |
|---|---|
| `scored_accounts.csv` | rank, brand, domain, status, score, raw_score, explanation, signal_count |
| `scored_accounts.json` | full per-signal detail (category, type, points, confidence, evidence URLs) |
| `outbound_sequences.md` | 1 LinkedIn message + 1 follow-up email per top-5 account, referencing captured signals |

## Project layout

```
config/taxonomy.yaml        # signal taxonomy: categories, weights, points, labels (single source of truth)
data/accounts.csv           # 25 ICP accounts + status (active/defunct)
data/research/*.json        # human-verified, sourced signals per brand (Layer 2)
data/signals/*.json         # cached merged signals (written on each network run)
signalscout/                # package: models, taxonomy, scoring, pipeline, collectors, activation
  collectors/ats.py         #   Greenhouse/Lever/Ashby public APIs (keyless, live)
  collectors/news.py        #   Google News RSS sweep w/ noise + recency + dedupe filters
  collectors/research.py    #   curated research JSON loader
  activation/outbound.py    #   template + LLM outbound engines
tests/test_scoring.py       # unit tests (no network): taxonomy, scoring, dedupe, outbound grounding
```

## Notes

- **Shipped `outputs/`** were produced by the full pipeline (research + live ATS/news) on 2026-08-01.
  Re-running any command above refreshes them.
- **Determinism:** `--offline` is fully reproducible from the shipped research data.
  Network runs add whatever is live on the ATS/RSS feeds at run time.
- **Intent = real signals only.** Accounts with nothing captured score 0 with an honest
  "under-researched" note, and defunct accounts (e.g. Parade Underwear) are forced to 0.0.
- **Top-5 messaging references real evidence** (an open req, a competitor migration, a returns-portal gap)
  with source links, so the signal → message connection is visible.

```bash
python -m pytest tests/ -q
```
