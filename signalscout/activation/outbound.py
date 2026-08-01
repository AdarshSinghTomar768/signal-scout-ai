"""Layer 4: outbound activation.

Generates a personalized LinkedIn message + follow-up email per account, grounded in
the specific captured signals (no generic copy). Two modes:

  * template   - deterministic, signal-grounded copy built from the taxonomy hooks.
                 Always works offline; this is the default and what ships in outputs/.
  * llm        - uses an LLM (OpenAI-compatible) to rewrite the same grounded draft
                 for tone/fluency while being constrained to reference only captured
                 signals. Activated by SIGNALSCOUT_LLM=1 and OPENAI_API_KEY.

The rule we never violate in either mode: every message must name a concrete captured
signal and connect it to the prospect's own operation.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

from ..models import Account, Signal
from ..taxonomy import Taxonomy

# --------------------------------------------------------------------------- #
# Prospect-line generators: signal_type -> 1-2 natural sentences an SDR would  #
# actually say, built from the concrete facts in the signal.                   #
# --------------------------------------------------------------------------- #

_VENDORS = re.compile(
    r"(Loop Returns|Loop\b|AfterShip Returns Center|AfterShip\b|Happy Returns|Returnly\b|"
    r"Narvar\b|Redo\b|Onward\b|Corso\b|CustomerDesk|Frare Returns)",
    re.IGNORECASE,
)
_CHANNELS = re.compile(
    r"(Walmart|Target|Costco|Whole Foods|Kroger|Amazon|Selfridges|David Jones|Albertsons|"
    r"\d+ stores|\d+,?\d* stores|retail stores|new stores|UK|EU|Canada|Australia)",
    re.IGNORECASE,
)


def _role(sig: Signal) -> str:
    """Extract just the job title from research titles like
    \"Open 'Warranty + Support Manager, CX' role owning warranty claims...\"."""
    t = sig.title or sig.detail or ""
    t = re.sub(r"^(open|hiring)\s*['\"]*\s*", "", t, flags=re.I)
    t = re.split(r"\s+role\s+(?:own\w*|that|which|covering|for|to|with)\b", t, flags=re.I)[0]
    t = re.split(r"\s+open:", t, flags=re.I)[0]
    t = t.split("' (")[0].split(" (")[0].split(" —")[0]
    t = re.sub(r"['\"]+$", "", t)
    return t.strip().strip('"').strip()


def _vendor(sig: Signal) -> str | None:
    text = f"{sig.title} {sig.detail}"
    m = _VENDORS.search(text)
    if m:
        return m.group(1).strip()
    return None


def _channel(sig: Signal) -> str | None:
    text = f"{sig.title} {sig.detail}"
    m = _CHANNELS.search(text)
    if m:
        return m.group(1).strip()
    return None


def _prospect_line(sig: Signal, tax: Taxonomy) -> str:
    cat, st = sig.category, sig.signal_type
    role, vendor, channel = _role(sig), _vendor(sig), _channel(sig)

    if cat == "hiring":
        if st == "returns_logistics_ops_role":
            return (f"You're hiring for a {role} role — usually the moment returns/fulfillment "
                    f"moves from a side task to a real P&L line.")
        if st == "cx_leadership_role":
            return (f"With a new {role} on board, you're clearly investing in the post-purchase "
                    f"experience.")
        if st == "cx_support_role":
            return (f"Your {role} posting suggests support volume is outgrowing the current setup.")
        if st == "cx_qa_role":
            return (f"Your {role} role tells me CX quality is becoming a priority as volume scales.")
        if st == "ecommerce_engineering_role":
            return (f"Your {role} posting shows the store/platform is getting real engineering "
                    f"attention.")
        if st == "operations_role":
            return f"Your {role} opening points to a growing operations function."
    elif cat == "complaints":
        if st == "return_friction":
            return ("Recent customer reviews keep circling return friction — customers describing "
                    "how hard the returns process is.")
        if st == "shipping_delay":
            return ("A thread of recent reviews complains about slow shipping, which usually lands "
                    "on the CX team's dashboard first.")
        if st == "refund_issue":
            return ("Customers have been publicly frustrated with refunds, and that frustration "
                    "lands squarely on CX.")
        if st == "support_friction":
            return "Reviewers are calling out slow, sometimes unhelpful support."
        if st == "product_quality_noise":
            return "There's some quality-related noise in recent reviews."
    elif cat == "tech_stack":
        if st == "uses_competitor" and vendor:
            return (f"You run returns on {vendor} today — and at your current scale, the "
                    f"post-purchase stack usually comes up for re-review.")
        if st == "uses_competitor":
            return ("You run returns on a third-party platform today — and at your current scale, "
                    "the post-purchase stack usually comes up for re-review.")
        if st == "vendor_migration":
            return ("You recently migrated your returns platform — right in the window where teams "
                    "step back and re-pick the whole post-purchase layer.")
        if st == "no_returns_solution":
            return ("There's no self-serve returns platform on your stack — returns look like they "
                    "run through manual email and CS time.")
        if st == "stack_fit":
            return ("Your stack (Shopify plus your CX tools) is exactly where a returns layer drops "
                    "in cleanly.")
    elif cat == "trigger_event":
        if st == "new_cx_cs_exec":
            return (f"A new {role} just landed — and new leaders in CX almost always re-evaluate "
                    f"the post-purchase stack in their first quarters.")
        if st == "new_tech_exec":
            return f"With a new {role}, platform decisions are being re-opened."
        if st == "founder_ceo_activity":
            return ("There's fresh founder/CEO-driven momentum — typically when operating decisions "
                    "get re-examined.")
        if st == "pe_acquisition_reorg":
            return ("You're coming off an ownership/reorg change — the period when the vendor stack "
                    "gets consolidated.")
        if st == "policy_change":
            return ("You recently changed your returns or warranty policy — mid-flight on exactly "
                    "the process a post-purchase platform replaces.")
    elif cat == "growth":
        if st == "channel_expansion" and channel:
            return (f"You're expanding into {channel} — new channels multiply the returns surface "
                    f"before ops can catch up.")
        if st == "channel_expansion":
            return ("You're expanding into new retail channels — which multiplies the returns "
                    "surface before ops can catch up.")
        if st == "scale_inflection":
            return "You've hit a real growth inflection, and return volume scales with it."
        if st == "new_product_line":
            return "You just launched a new product line, and each new SKU adds return complexity."
        if st == "funding_round":
            return "You just raised — the moment back-office capacity tends to get a hard look."
        if st == "pe_backing":
            return "With private-equity ownership, the whole stack tends to get reviewed for efficiency."

def _clean_title(sig: Signal) -> str:
    t = sig.title or sig.detail or ""
    t = re.sub(r"^(open|hiring)\s*['\"]*\s*", "", t, flags=re.I)
    t = re.sub(r"\s{2,}", " ", t)
    return t.strip(" .\"'")


def _subject_phrase(sig: Signal) -> str:
    """Short, specific subject-line phrase referencing the lead signal."""
    cat, st = sig.category, sig.signal_type
    if st == "uses_competitor" and _vendor(sig):
        return f"your {_vendor(sig)} returns setup"
    if st == "vendor_migration":
        return "your returns platform migration"
    if st == "no_returns_solution":
        return "returns still running on email"
    if cat == "complaints":
        return "what your reviews are telling you about returns"
    if st.startswith("new_"):
        return f"the new {_role(sig)}"
    if st == "channel_expansion":
        return "returns across your new channels"
    return "your returns operations"


# --------------------------------------------------------------------------- #
# Composition                                                                #
# --------------------------------------------------------------------------- #
@dataclass
class OutboundSequence:
    account: Account
    score: float
    linkedin_message: str
    email_subject: str
    email_body: str
    signals_referenced: list[dict] = field(default_factory=list)
    engine: str = "template"


def _pick_signals(report, tax: Taxonomy, n: int = 2) -> list[Signal]:
    """Strongest signals first, but never lead with raw complaint screenshots."""
    preferred_order = [
        ("hiring", "returns_logistics_ops_role"),
        ("hiring", "cx_leadership_role"),
        ("trigger_event", "new_cx_cs_exec"),
        ("trigger_event", "new_tech_exec"),
        ("tech_stack", "vendor_migration"),
        ("tech_stack", "uses_competitor"),
        ("tech_stack", "no_returns_solution"),
        ("trigger_event", "policy_change"),
        ("growth", "channel_expansion"),
        ("growth", "scale_inflection"),
        ("growth", "funding_round"),
        ("growth", "pe_backing"),
        ("complaints", "return_friction"),
        ("complaints", "shipping_delay"),
        ("complaints", "refund_issue"),
    ]
    by_key = {(l.signal.category, l.signal.signal_type): l.signal for l in report.lines}
    ordered = [by_key[k] for k in preferred_order if k in by_key]
    for sig in by_key.values():
        if sig not in ordered:
            ordered.append(sig)
    return ordered[:n]


def _template_sequence(report, tax: Taxonomy) -> OutboundSequence:
    account = report.account
    signals = _pick_signals(report, tax)
    referenced = [s.to_dict() for s in signals]

    lines = [_sentence(_prospect_line(s, tax)) for s in signals]

    lead = lines[0] if lines else f"You're scaling {account.brand} faster than most D2C brands I track."
    support = lines[1] if len(lines) > 1 else None

    linkedin = (
        f"Hi {{{{first_name}}}} — I'll keep this short.\n\n"
        f"I've been following {account.brand}. {lead} "
        f"{support + ' ' if support else ''}"
        f"We're ClickPost — the post-purchase and returns layer for US D2C brands in the "
        f"{account.gmv_band} band. We help those brands turn returns from a cost center into a "
        f"retention channel.\n\n"
        f"Happy to send you 2-3 pages on how brands your size handle returns conversion — you can "
        f"decide if it's relevant. Worth a quick look?"
    )

    subject = (
        f"{account.brand} — a thought on {_subject_phrase(signals[0])}"
        if signals else f"{account.brand} — a thought on returns"
    )

    support_para = f"\n\n{support}" if support else ""

    email_body = (
        f"Hi {{{{first_name}}}},\n\n"
        f"Spotted something this week worth flagging: {lead}{support_para}\n\n"
        f"Why it connects to us: ClickPost is the post-purchase/returns layer for US D2C brands "
        f"between {account.gmv_band} GMV. At your stage, returns stop being a side process and "
        f"become a P&L line — brands that fix it early hold onto both customers and margin.\n\n"
        f"If it's useful, I'll send you a one-page teardown of how a brand your size turned its "
        f"returns flow into a repeat-purchase channel (real numbers). No call required.\n\n"
        f"Best,\n{{{{sender_first_name}}}}"
    )

    return OutboundSequence(
        account=account,
        score=round(report.score, 1),
        linkedin_message=linkedin,
        email_subject=subject,
        email_body=email_body,
        signals_referenced=referenced,
        engine="template",
    )


def _sentence(text: str) -> str:
    """Normalize a hook fragment into a clean sentence: capital start, single period."""
    text = re.sub(r"\s{2,}", " ", text).strip()
    if text and not text[0].isupper():
        text = text[0].upper() + text[1:]
    if text and not text.endswith((".", "?", "!")):
        text += "."
    return text


def _llm_sequence(report, tax: Taxonomy, draft: OutboundSequence) -> OutboundSequence:
    """Rewrite the grounded draft for tone via an OpenAI-compatible endpoint."""
    try:
        from openai import OpenAI
    except ImportError:
        return draft
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        return draft
    client = OpenAI(api_key=api_key)
    context = {
        "brand": report.account.brand,
        "gmv_band": report.account.gmv_band,
        "signals": [s.signal.to_dict() for s in report.lines[:5]],
    }
    sys = (
        "You write outbound sequences for an SDR at ClickPost (post-purchase/returns platform "
        "for US D2C brands $5-100M GMV). RULES: (1) only reference facts present in the provided "
        "signals — never invent specifics; (2) keep it human, no buzzwords, under 180 words each; "
        "(3) end with a low-pressure CTA; (4) keep {first_name}/{sender_first_name} placeholders."
    )
    user = (
        f"Rewrite these two messages for {report.account.brand} grounded ONLY in these signals: "
        f"{context}. LinkedIn:\n{draft.linkedin_message}\n\nEmail:\n{draft.email_body}"
    )
    try:
        resp = client.chat.completions.create(
            model=os.getenv("SIGNALSCOUT_LLM_MODEL", "gpt-4o-mini"),
            messages=[
                {"role": "system", "content": sys},
                {"role": "user", "content": user},
            ],
            temperature=0.7,
        )
        text = resp.choices[0].message.content or ""
        li, _, email = text.partition("Email:")
        draft.linkedin_message = li.strip()
        draft.email_body = email.strip()
        draft.engine = "llm"
    except Exception:
        pass
    return draft


def generate_for_top(reports, tax: Taxonomy, top_n: int = 5, use_llm: bool = False) -> list[OutboundSequence]:
    sequences = []
    for report in reports[:top_n]:
        seq = _template_sequence(report, tax)
        if use_llm:
            seq = _llm_sequence(report, tax, seq)
        sequences.append(seq)
    return sequences
