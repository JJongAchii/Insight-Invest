"""The research library's publication series and the rules that place items on its shelves.

Each group module owns its publishers' listings and item checks. This module joins them,
identifies works across aliases, and decides what the shelves show.
"""

import hashlib
import re
from time import monotonic  # noqa: F401  (the scan's run deadline)
from urllib.parse import urlsplit, urlunsplit

from module import (
    research_library_banks as banks,
    research_library_managers as managers,
    research_library_quant as quant,
    research_library_reference as reference,
)
from module.research_library_topics import QUANT_METHODS  # noqa: F401  (history ordering)
from module.research_library_web import (  # noqa: F401  (re-exported for the library and text loaders)
    Deferred, RobotsDisallowed, Source, bind_deadline, fetch_public, link as _link, robots_allows, time_budget,
)

SOURCES: dict[str, Source] = {}
for group in (quant.SOURCES, reference.SOURCES, banks.SOURCES, managers.SOURCES):
    overlap = SOURCES.keys() & group.keys()
    if overlap:
        raise RuntimeError(f"duplicate library source ids: {sorted(overlap)}")
    SOURCES.update(group)


def qualifies(source_id, row):
    """Whether a listed or stored item belongs on the library's shelves under the current rules."""
    source = SOURCES.get(source_id)
    if not source:
        return False
    return source.keep(row) if source.keep else True


def content_hosts():
    """Hosts whose pages and files the library may read for a stored item."""
    return frozenset().union(*(source.allowed for source in SOURCES.values()))


def identity(url):
    """Normalize only aliases that the publisher treats as the same work."""
    p = urlsplit(url)
    host = (p.hostname or "").lower()
    path = p.path.rstrip("/")
    if host in {"arxiv.org", "www.arxiv.org"}:
        match = re.fullmatch(r"/(?:abs|pdf)/(.+?)(?:v\d+)?(?:\.pdf)?", path)
        if match:
            return "arxiv:" + match[1]
    if host in {"doi.org", "dx.doi.org"}:
        return "doi:" + path.lstrip("/").lower()
    if host in {"aqr.com", "www.aqr.com"}:
        host, path = "www.aqr.com", path.lower()
    return urlunsplit(("https", host, path, p.query, ""))


def entry_id(url):
    return hashlib.sha256(identity(url).encode()).hexdigest()


def read_listing(source_id):
    source = SOURCES[source_id]
    return [row for row in source.read(source.fetcher()) if qualifies(source_id, row)]


def paper_from_article(source_id, row):
    """Confirm one listed item on its official page. None: not a paper for the shelves."""
    source = SOURCES[source_id]
    if not source.detail:
        return row
    try:
        paper = source.detail(row, source.fetcher())
    except RobotsDisallowed:
        return None
    return paper if paper is None or qualifies(source_id, paper) else None
