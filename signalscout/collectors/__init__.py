"""Collectors: each returns a list of Signal objects from one public source family."""
from .ats import collect as collect_ats
from .news import collect as collect_news
from .research import collect as collect_research

__all__ = ["collect_ats", "collect_news", "collect_research"]
