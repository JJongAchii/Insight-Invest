"""Polite public fetching and page metadata shared by every research library source.

Every request honours the publisher's robots.txt (RFC 9309) for our product token, waits its
turn per host (at least one second apart, or the publisher's Crawl-delay), and is bounded by
the scheduled run's time budget. Technical refusals (robots, 403, 429, challenges) are never
retried another way.
"""

import http.client
import json
import re
import socket
import ssl
import zlib
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
import threading
from threading import Lock
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit, urlunsplit
from xml.etree import ElementTree

from bs4 import BeautifulSoup
from qdata.radar_http import MAX_BYTES, fetch_public as _fetch_raw, public_address

ROBOTS_TOKEN = "researchradar"
ROBOTS_TTL = 6 * 3600
MIN_INTERVAL = 1.0
MAX_CRAWL_DELAY = 30.0
MAX_INFLATED = 40_000_000
HTML = frozenset({"text/html", "application/xhtml+xml"})
XML = frozenset({"application/xml", "text/xml", "application/rss+xml", "application/atom+xml",
                 "application/rdf+xml", "application/x-gzip", "application/gzip", "application/octet-stream"})
JSON = frozenset({"application/json", "application/ld+json", "text/json"})
PDF = frozenset({"application/pdf"})
RSS_MIME = frozenset({"application/rss+xml", "application/xml", "text/xml"})

_ROBOTS: dict[str, tuple[float, str]] = {}
_ROBOTS_LOCK = Lock()
_HOSTS: dict[str, Lock] = {}
_LAST: dict[str, float] = {}
_HOSTS_LOCK = Lock()
ROBOTS_RETRY = 600
_RUN = threading.local()  # each scan thread carries its own run's deadline


class RobotsDisallowed(PermissionError):
    """The publisher's robots.txt excludes this path for our client. Never retried another way."""


class Deferred(Exception):
    """Not attempted in this run (time budget). The item is tried again on the next run."""


def bind_deadline(deadline):
    """Requests from this thread that cannot start before the deadline wait for the next run.

    A thread left behind by a finished run keeps its expired deadline and stops early.
    """
    _RUN.deadline = deadline


@contextmanager
def time_budget(seconds):
    previous = getattr(_RUN, "deadline", None)
    bind_deadline(monotonic() + seconds)
    try:
        yield
    finally:
        bind_deadline(previous)


def _robots_text(host):
    with _ROBOTS_LOCK:
        cached = _ROBOTS.get(host)
        if cached and cached[0] > monotonic():
            if cached[1] is None:
                raise ConnectionError(f"robots.txt unavailable for {host}")
            return cached[1]
    try:
        raw, _ = _fetch_raw(f"https://{host}/robots.txt", allowed_hosts={host},
                            mime_types={"text/plain", "text/html", "application/octet-stream"})
        text = raw.decode("utf-8", "replace")
    except HTTPError as exc:
        if not 400 <= exc.code < 500:
            _unreachable(host)
            raise
        text = ""  # RFC 9309: an unavailable (4xx) robots.txt places no restriction.
    except (OSError, ValueError):
        _unreachable(host)  # RFC 9309: unreachable means disallowed; don't ask again per item
        raise
    with _ROBOTS_LOCK:
        _ROBOTS[host] = (monotonic() + ROBOTS_TTL, text)
    return text


def _unreachable(host):
    with _ROBOTS_LOCK:
        _ROBOTS[host] = (monotonic() + ROBOTS_RETRY, None)


def _robots_group(text):
    """Rules and Crawl-delay of our product token's group, else the "*" group."""
    groups, delays, agents, open_group = {}, {}, [], False
    for line in text.splitlines():
        key, sep, value = line.split("#", 1)[0].partition(":")
        key, value = key.strip().lower(), value.strip()
        if not sep:
            continue
        if key == "user-agent":
            if open_group:
                agents, open_group = [], False
            agents.append(value.split("/", 1)[0].strip().lower())
        elif key in {"allow", "disallow", "crawl-delay"} and agents:
            open_group = True
            for agent in agents:
                groups.setdefault(agent, [])
                if key == "crawl-delay":
                    try:
                        delays[agent] = float(value)
                    except ValueError:
                        pass
                elif value:
                    groups[agent].append((key == "allow", value))
    agent = ROBOTS_TOKEN if ROBOTS_TOKEN in groups else "*"
    return groups.get(agent, []), delays.get(agent, 0.0)


def robots_allows(text, path):
    """RFC 9309: our product token's group, else "*"; longest pattern wins; Allow wins a tie."""
    best = None
    for allow, pattern in _robots_group(text)[0]:
        anchored = pattern.endswith("$")
        regex = "".join(".*" if ch == "*" else re.escape(ch) for ch in pattern.rstrip("$"))
        if re.match(regex + (r"\Z" if anchored else ""), path):
            rank = (len(pattern), allow)
            if best is None or rank > best:
                best = rank
    return best is None or best[1]


def crawl_delay(text):
    return min(max(_robots_group(text)[1], MIN_INTERVAL), MAX_CRAWL_DELAY)


def _remaining():
    deadline = getattr(_RUN, "deadline", None)
    return None if deadline is None else deadline - monotonic()


def fetch_public(url, *, allowed_hosts, mime_types):
    """Robots first, then one request at a time per host, spaced by the publisher's delay."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    if host not in allowed_hosts:
        return _fetch_raw(url, allowed_hosts=allowed_hosts, mime_types=mime_types)  # rejects it
    left = _remaining()
    if left is not None and left <= 0:
        raise Deferred(url)
    text = _robots_text(host)
    path = (parts.path or "/") + ("?" + parts.query if parts.query else "")
    if not robots_allows(text, path):
        raise RobotsDisallowed(url)
    delay = crawl_delay(text)
    with _HOSTS_LOCK:
        lock = _HOSTS.setdefault(host, Lock())
    left = _remaining()
    if not lock.acquire(timeout=-1 if left is None else max(left, 0)):
        raise Deferred(url)
    try:
        wait = _LAST.get(host, -1e9) + delay - monotonic()
        left = _remaining()
        if left is not None and (left <= 0 or wait >= left):
            raise Deferred(url)
        if wait > 0:
            sleep(wait)
        try:
            return _fetch_or_gzip(url, allowed_hosts=allowed_hosts, mime_types=mime_types, delay=delay)
        finally:
            _LAST[host] = monotonic()
    finally:
        lock.release()


class _Pinned(http.client.HTTPSConnection):
    def __init__(self, host, address, timeout):
        super().__init__(host, timeout=timeout, context=ssl.create_default_context())
        self.address = address

    def connect(self):
        sock = socket.create_connection((self.address, 443), self.timeout)
        try:
            self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
        except Exception:
            sock.close()
            raise


def _fetch_or_gzip(url, *, allowed_hosts, mime_types, delay=MIN_INTERVAL):
    """Some publishers send gzip even when asked for identity. Accept that body, nothing else."""
    try:
        return _fetch_raw(url, allowed_hosts=allowed_hosts, mime_types=mime_types)
    except ValueError as exc:
        if "encoded research response" not in str(exc):
            raise
    left = _remaining()
    if left is not None and left <= delay:
        raise Deferred(url)
    sleep(delay)  # the second request keeps the publisher's spacing
    deadline = monotonic() + 20
    host, address = public_address(url, allowed_hosts)
    parts = urlsplit(url)
    connection = _Pinned(host, address, 20)
    try:
        connection.request("GET", parts.path + ("?" + parts.query if parts.query else ""), headers={
            "User-Agent": "ResearchRadar/1.0 (+https://github.com/JJongAchii/quant-data)",
            "Accept": ", ".join(sorted(mime_types)), "Accept-Encoding": "gzip",
        })
        response = connection.getresponse()
        headers = {k.casefold(): v for k, v in response.getheaders()}
        if response.status != 200:
            raise HTTPError(url, response.status, "research endpoint failed", headers, None)
        if headers.get("content-type", "").split(";", 1)[0].strip() not in mime_types:
            raise ValueError("unexpected research response MIME type")
        if headers.get("content-encoding") != "gzip":
            raise ValueError("encoded research response is not accepted")
        chunks, count = [], 0
        while True:
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise TimeoutError("research response deadline exceeded")
            connection.sock.settimeout(remaining)
            chunk = response.read1(65_536)
            if not chunk:
                break
            chunks.append(chunk)
            count += len(chunk)
            if count > MAX_BYTES:
                raise ValueError("research response exceeds byte limit")
        return _inflate(b"".join(chunks)), headers
    finally:
        connection.close()


def _inflate(raw):
    """Some sitemaps are gzip files served without a Content-Encoding header."""
    if raw[:2] != b"\x1f\x8b":
        return raw
    inflater = zlib.decompressobj(wbits=31)
    body = inflater.decompress(raw, MAX_INFLATED)
    if inflater.unconsumed_tail:
        raise ValueError("research response exceeds inflated size limit")
    return body


class Fetcher:
    """A source's requests, limited to the hosts that publish its listing, pages and files."""

    def __init__(self, hosts):
        self.hosts = frozenset(hosts)

    def get(self, url, mime=HTML):
        raw, _ = fetch_public(url, allowed_hosts=self.hosts, mime_types=set(mime))
        return _inflate(raw)

    def soup(self, url):
        return BeautifulSoup(self.get(url, HTML), "html.parser")

    def json(self, url):
        return json.loads(self.get(url, JSON))

    def xml(self, url, mime=XML):
        return ElementTree.fromstring(self.get(url, mime))


def local(tag):
    return tag.rsplit("}", 1)[-1]


def sitemap_entries(root):
    """(loc, lastmod) of a urlset, or of the child sitemaps of a sitemap index."""
    rows = []
    for node in root:
        if local(node.tag) not in {"url", "sitemap"}:
            continue
        fields = {local(child.tag): (child.text or "").strip() for child in node}
        if fields.get("loc"):
            rows.append((fields["loc"], fields.get("lastmod", "")))
    return rows


def link(value, base=""):
    value = str(value or "").strip()
    if not value or value.startswith("#"):
        return ""
    url = urljoin(base, value)
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        return ""
    return urlunsplit((parts.scheme, parts.netloc, parts.path, parts.query, ""))


def entry(title, url, authors="", issued="", **extra):
    return dict(title=" ".join(str(title).split()), url=url, authors=authors, issued=issued, **extra)


_FORMATS = ("%B %d, %Y", "%b %d, %Y", "%b. %d, %Y", "%d %B %Y", "%d %b %Y", "%B %d %Y",
            "%Y/%m/%d", "%m/%d/%Y", "%B %Y", "%b %Y")


def iso_date(text):
    """A publication date as YYYY-MM-DD or YYYY-MM; "" when the text holds no date."""
    text = " ".join(str(text or "").replace("Sept ", "Sep ").split())
    if match := re.match(r"(\d{4})-(\d{2})(?:-(\d{2}))?", text):
        return "-".join(part for part in match.groups() if part)
    for fmt in _FORMATS:
        try:
            date = datetime.strptime(text, fmt)
            return date.strftime("%Y-%m-%d" if "%d" in fmt else "%Y-%m")
        except ValueError:
            pass
    return ""


def _json_ld(soup):
    found = []

    def walk(node):
        if isinstance(node, list):
            for item in node:
                walk(item)
        elif isinstance(node, dict):
            found.append(node)
            walk(node.get("@graph", []))

    for tag in soup.select('script[type="application/ld+json"]'):
        try:
            walk(json.loads(tag.string or tag.get_text() or "null"))
        except ValueError:
            continue
    return found


def _names(value):
    values = value if isinstance(value, list) else [value]
    names = []
    for item in values:
        name = item.get("name") if isinstance(item, dict) else item
        if isinstance(name, str) and name.strip():
            names.append(" ".join(name.split()))
    return names


ARTICLE_TYPES = {"article", "scholarlyarticle", "report", "newsarticle", "blogposting", "techarticle",
                 "analysisnewsarticle", "creativework"}


def page_meta(soup, url):
    """Title, authors, date, PDF and DOI an official page declares about itself."""
    meta = {}
    for tag in soup.select("meta[content]"):
        key = (tag.get("name") or tag.get("property") or tag.get("itemprop") or "").strip().lower()
        if key:
            meta.setdefault(key, []).append(" ".join(tag["content"].split()))
    first = lambda *keys: next((meta[k][0] for k in keys if meta.get(k) and meta[k][0]), "")  # noqa: E731
    article = next((node for node in _json_ld(soup)
                    if {str(t).lower() for t in (node.get("@type") if isinstance(node.get("@type"), list)
                                                  else [node.get("@type")])} & ARTICLE_TYPES), {})
    h1 = soup.find("h1")
    title = (first("citation_title") or str(article.get("headline") or "") or first("og:title")
             or (h1.get_text(" ", strip=True) if h1 else "") or (soup.title.get_text(" ", strip=True) if soup.title else ""))
    authors = meta.get("citation_author") or _names(article.get("author")) or [
        name for key in ("author", "article:author", "parsely-author", "dc.creator") for name in meta.get(key, [])
        if not name.startswith("http")
    ]
    issued = ""
    for value in (first("citation_publication_date", "citation_date", "citation_online_date"),
                  first("article:published_time", "og:article:published_time"),
                  str(article.get("datePublished") or ""), first("dc.date", "date", "publish_date", "publication_date")):
        if issued := iso_date(value):
            break
    return {
        "title": " ".join(title.split()),
        "authors": " · ".join(dict.fromkeys(a.strip() for a in authors if a.strip())),
        "issued": issued,
        "pdf": link(first("citation_pdf_url"), url),
        "doi": first("citation_doi", "dc.identifier").removeprefix("doi:").removeprefix("https://doi.org/"),
        "description": first("description", "og:description", "citation_abstract"),
        "keywords": first("keywords", "citation_keywords"),
    }


def pdf_links(soup, base, hosts):
    """PDF files linked from a page, on the publisher's own hosts, in page order."""
    found = []
    for a in soup.select("a[href]"):
        url = link(a["href"], base)
        parts = urlsplit(url)
        if parts.hostname in hosts and parts.path.lower().endswith(".pdf") and url not in found:
            found.append(url)
    return found


@dataclass(frozen=True)
class Source:
    """A named publication series. `read(fetch)` lists it; `detail(row, fetch)` confirms one item.

    `listing` identifies what is read: when it changes, the source is re-baselined so the
    publisher's back catalogue does not arrive as new. `keep(row)` is the shelf's current rule
    for listed and stored items; `hosts` are the publisher's other hosts for pages and files.
    """

    name: str
    url: str
    listing: str
    scope: str
    read: Callable = field(compare=False)
    detail: Callable | None = field(default=None, compare=False)
    shelf: str = "institution"
    hosts: tuple[str, ...] = ()
    keep: Callable | None = field(default=None, compare=False)
    revision: int = 1  # Advance when coverage changes while the listing URL stays the same.

    @property
    def allowed(self):
        return frozenset({urlsplit(self.url).hostname, urlsplit(self.listing).hostname, *self.hosts} - {None})

    def fetcher(self):
        return Fetcher(self.allowed)
