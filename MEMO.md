# SignalScout AI — Project Memo

_ClickPost · Intent Capture & Outbound Activation · take-home project_

## Layer 1: What "buying intent" means for ClickPost's ICP — and why

**ICP:** US D2C brands, $5M–100M GMV. **Buyer:** CX Head / CS Head / CTO / Founder.
**Product:** post-purchase + returns layer (RTO reduction, returns conversion, claims/CS automation).

Buying intent for a post-purchase platform is not "this company exists and is big." It is evidence that a
company's **post-purchase operation is currently a cost, is under stress, is changing hands, or is about to
change**. I scored five categories (config `taxonomy.yaml`), weighted by how predictive they are and how
directly they point to the buyer:

1. **Hiring (25 pts)** — post-purchase/fulfillment/CX roles with named ownership: Returns Manager, Warranty &
   Support Manager, Fulfillment Ops, CX Platform Lead. A titled hire = a budget line was opened for this problem.
   *Why:* a job req with ownership is the single most direct, dated, verifiable signal of a buyer taking the
   problem seriously. `hiring/cx_qa_role` (a CX/QA hire without the word "returns") scores less than a
   returns-named role — the role title is the intent.
2. **Complaints (25 pts)** — public returns/refund/shipping friction: BBB/Trustpilot/Reddit themes, warranty
   denials, restocking-fee rage, "contact us to return" manual flows. *Why:* pain is the emotional trigger for a
   buying committee; a complaint spike almost always precedes an RFI. (Confidence-capped — see tradeoffs.)
3. **Tech stack (20 pts)** — evidence of running a **competitor** (Loop, AfterShip, Happy Returns, Redo, Onward,
   Corso) *or* evidence of a **recent migration** (old Loop portal dead, new Corso/AfterShip portal live). *Why:*
   competitor usage is a contract we can win at renewal; recent migration is a budget in motion *right now*.
4. **Trigger events (15 pts)** — new CX/CS/CTO executive, or leadership churn. *Why:* new execs re-review the
   vendor stack within their first quarters; the org is at its most porous exactly when a leader is new.
5. **Growth (15 pts)** — retail/geographic expansion, scale inflection (store count, run-rate), funding, PE
   backing. *Why:* GMV inflection precedes logistics pain by 2–4 quarters — a leading indicator, so it scores
   *below* direct pain signals.

**Why not generic "raised funding"?** A Series B is only intent if it shows up as *spend* — new headcount, new
stores, a new return portal. Pure funding rounds score only a fraction of a complaints theme, because the
purchasing decision lives in the CX org, not the cap table. (I still capture funding as context.)

Each signal carries a **confidence** (0.5–1.0) from its source type and specificity; `points = base ×
confidence`, summed, capped at `max_total = 100`. The taxonomy is deliberately *exhaustive on types* (16+4
classes) so any captured signal maps to a number, and the scoring is explainable line-by-line for a sales leader.

## Layer 2: Capture — methodology and sources

Three free, keyless collectors feed one normalized pipeline (`signalscout/collectors/`):

- **ATS APIs (real-time):** Greenhouse, Lever, Ashby public job APIs — the only *actually*-real-time source. 8
  of 25 brands are on these ATSs; their live reqs are pulled directly. Titles are classified into taxonomy
  classes by keyword (returns/warranty/fulfillment/CX/QA…).
- **Google News RSS (real-time):** parallel sweep per brand, filtered by a brand-variant mention gate, a
  negative-noise regex (death/horoscope/nfl etc.), a 2025-cutoff recency window, and a per-type cap (max 2
  signals per category×type) to stop one event being scored twice across 6 outlets.
- **Curated research (human-verified, sourced JSON):** for every brand, an analyst pass over the return portal
  itself (`returns.<brand>.com`), the storefront FAQ/return policy page, Trustpilot/BBB/G2/Reddit themes,
  Linkedin/job boards, and press. Every signal stores a URL; portal fingerprints (Loop CNAME vs AfterShip CDN vs
  Corso Order Hub) were verified by hitting the portals directly.

**Coverage honesty:** the portal/FAQ/review evidence is strong for all 25 brands. The *live* ATS+news stream
only covers what's publicly indexable — and I say so in the data rather than padding with guesses. Accounts
where I found no real signal score 0 with a note that this reflects **under-research, not zero intent** (see
Caraway for the ceiling and Rothy's for an "earlier-stage" honest score).

**Dedupe:** same event across sources collapses to one signal (title normalization + source-suffix stripping),
so a Walmart launch doesn't get scored 6×.

## Layer 3: Score

`score_account()` → per-signal `ScoreLine` (base × confidence), sum, cap at 100. Every report ships an
`explanation()` string naming its top signals + points — the CSV has a human-readable `explanation` column.
**Defunct accounts** (e.g. Parade Underwear, shuttered Oct 2025) are force-scored 0.0 and flagged, because
selling a live ICP account that doesn't exist is worse than a false negative.

## Layer 4: Activate

`generate_for_top(reports, taxonomy, top_n=5)` emits a LinkedIn message + follow-up email per account. Two
engines:
- **`template` (default, deterministic):** signal-type → hook sentence; each message *must* reference at least
  one captured signal (hiring line, competitor usage, migration event, or manual-returns gap) — enforced by the
  `signals_referenced` list embedded in the output, with the exact source link.
- **`llm` (optional):** same captured signals are fed to OpenAI to rewrite, so grounding is preserved.

Outbound is a *starting draft* for an SDR, not spam-ready: `{{first_name}}`, `{{sender_first_name}}` placeholders
are left for enrichment, and copy follows "one useful teardown, no call required."

## Key tradeoffs & limitations

- **Review-site scraping is legally/technically fragile** (Trustpilot/G2 return 403). I treat them as
  research-with-citations and cap their confidence rather than scrape, and keep single-source themes out of the
  top points.
- **"Real-time" is per-source.** ATS reqs are genuinely live; news RSS lags hours; portal/FAQ research is a
  point-in-time snapshot (I timestamped captures). A production version needs scheduled capture + a diff layer.
- **Intelligence-gathering compliance:** this is *public-source* business research. I avoided any auth-gated
  content, personal data, or scraping terms violations; outbound remains human-sent. For real deployment,
  review per-source ToS and consider SOC2/DPA posture for stored signal data.
- **No LLM key shipped** — the default engine is deterministic so the demo runs offline anywhere.

## What I'd build next (with more time/data)

1. **Scheduled ingestion + delta detection** (Airflow/`cron` → a small SQLite layer): capture daily, emit
   "new this week" intent spikes.
2. **Buyer-persona resolution:** map each open role to a named person via LinkedIn enrichment (with consent and
   compliance guardrails) to personalize `{{first_name}}`.
3. **Complaint-vs-revenue modeling:** weight complaint signals by traffic/revenue (not just count) to separate
   a 100k-customer brand's noise from a 5k-customer brand's pain.
4. **LLM-as-judge fallback** where rules are ambiguous (e.g. classifying non-obvious job reqs), with the
   deterministic scorer as the guardrail.
5. **A thin "intent feed" UI** for SDRs: ranked accounts, signal evidence, and a one-click copy of the
   sequence.

---

*All numbers in `outputs/` generated 2026-08-01 by the full pipeline (research + live ATS/news).*
