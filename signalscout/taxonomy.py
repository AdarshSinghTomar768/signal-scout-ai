"""Taxonomy loader. Turns config/taxonomy.yaml into a queryable object."""
from __future__ import annotations

from pathlib import Path

import yaml

from .models import Signal

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Taxonomy:
    def __init__(self, path: Path | None = None):
        path = path or PROJECT_ROOT / "config" / "taxonomy.yaml"
        self.data = yaml.safe_load(path.read_text())
        self.categories = self.data["categories"]
        self.max_total = float(self.data.get("max_total", 100))
        self.version = self.data.get("taxonomy_version", "?")

    def points_for(self, category: str, signal_type: str) -> float:
        try:
            return float(self.categories[category]["signal_types"][signal_type]["points"])
        except KeyError:
            return 0.0

    def label_for(self, category: str, signal_type: str) -> str:
        try:
            return self.categories[category]["signal_types"][signal_type]["label"]
        except KeyError:
            return signal_type.replace("_", " ")

    def all_signal_types(self) -> list[tuple[str, str]]:
        out = []
        for cat, meta in self.categories.items():
            for st in meta["signal_types"]:
                out.append((cat, st))
        return out

    def signal_label(self, s: Signal) -> str:
        """Human label for a signal, defaulting to the taxonomy label."""
        return self.label_for(s.category, s.signal_type)


def load_taxonomy(path: Path | None = None) -> Taxonomy:
    return Taxonomy(path)
