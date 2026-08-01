"""CLI: run the full SignalScout pipeline.

Usage:
    python -m signalscout                 # capture (network) -> score -> rank -> activate
    python -m signalscout --offline       # use cached/curated signals only, no network
    python -m signalscout --llm           # rewrite outbound with LLM (needs OPENAI_API_KEY)
"""
from __future__ import annotations

import argparse
import logging
import sys

from .pipeline import export, run


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SignalScout intent-capture pipeline")
    parser.add_argument("--offline", action="store_true",
                        help="Skip network collectors (ATS + news RSS); use cached/curated only")
    parser.add_argument("--llm", action="store_true",
                        help="Enhance outbound copy with an LLM (requires OPENAI_API_KEY)")
    parser.add_argument("-v", "--verbose", action="store_true", help="Debug logging")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(levelname)s %(message)s")

    reports, signals, sequences = run(
        include_network=not args.offline,
        use_llm=args.llm,
    )
    files = export(reports, sequences)

    print(f"\nCaptured {len(signals)} signals across {len(reports)} accounts")
    print("\nTop accounts:")
    for i, r in enumerate(reports[:5], start=1):
        print(f"  {i}. {r.account.brand:18s} score={r.score:5.1f}  {r.explanation()}")
    print("\nWrote:")
    for k, p in files.items():
        print(f"  {k:9s} {p}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
