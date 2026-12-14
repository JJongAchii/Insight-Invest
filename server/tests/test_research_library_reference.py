"""Reference shelf sources: journal listings, topic classification and working-paper series."""

import json
from datetime import date
from urllib.error import HTTPError

import pytest
from bs4 import BeautifulSoup

from module import research_library_reference as ref
from module import research_library_sources as sources
from module.research_library_web import Deferred


class Fetch:
    def __init__(self, pages):
        self.pages, self.seen = pages, []

    def _page(self, url):
        self.seen.append(url)
        for key, body in self.pages.items():
            if key in url:
                if isinstance(body, Exception):
                    raise body
                return body
        raise HTTPError(url, 404, "missing", {}, None)

    def get(self, url, mime=None):
        body = self._page(url)
        return body if isinstance(body, bytes) else json.dumps(body).encode()

    def json(self, url):
        return self._page(url)

    def soup(self, url):
        return BeautifulSoup(self._page(url), "html.parser")


def work(title, doi, **extra):
    return {"type": "journal-article", "DOI": doi, "ISSN": [extra.pop("issn", "0304-405X")], "title": [title],
            "author": [{"given": "A.", "family": "Writer"}], **extra}


def test_jfe_from_crossref_uses_created_date_and_drops_front_matter():
    created = {"date-parts": [[2026, 11, 28]]}
    raw = json.dumps({"message": {"items": [
        work("Time-series efficient factors", "10.1016/j.jfineco.2026.104395", created=created,
             published={"date-parts": [[2027, 1]]}),
        work("Issue Information", "10.1016/j.jfineco.2026.1", created=created),
        work("Corrigendum to “Momentum”", "10.1016/j.jfineco.2026.2", created=created),
        work("Board Dynamics over the Startup Life Cycle", "10.1016/j.jfineco.2026.3", created=created),
        work("Other journal factors", "10.1016/j.other.2026.4", created=created),
    ]}}).encode()
    rows = ref._journal(raw, "jfe")
    assert [(r["title"], r["issued"], r["url"], r["topic"]) for r in rows] == [(
        "Time-series efficient factors", "2026-11-28", "https://doi.org/10.1016/j.jfineco.2026.104395", "pending")]
    assert "sort=created" in ref.journal_listing("jfec") and "filter=type%3Ajournal-article" in ref.journal_listing("jfe")
    with pytest.raises(ValueError):
        ref._journal(json.dumps({"message": {"items": []}}).encode(), "jfe")


def test_front_matter_and_obituaries_are_never_papers():
    for title in ("ISSUE INFORMATION", "Announcements", "In Memoriam: A. Writer", "Report of the Editor of The Journal of Finance",
                  "Jay R. Ritter", "The 2026 Smith Breeden Prize"):
        assert not ref.journal_article({"title": title, "topic": "T10047"}), title


def test_management_science_keeps_only_finance_department_papers():
    raw = json.dumps({"message": {"items": [
        work("Deep Tangency Portfolio", "10.1287/mnsc.2024.1", issn="0025-1909", created={"date-parts": [[2026, 11, 23]]},
             abstract="<jats:p>This paper was accepted by Lukas Schmid, finance.</jats:p>"),
        work("Dynamic Pricing with Random Utility", "10.1287/mnsc.2024.2", issn="0025-1909",
             created={"date-parts": [[2026, 11, 30]]}, abstract="<jats:p>accepted by J. Song, operations management.</jats:p>"),
    ]}}).encode()
    assert [r["title"] for r in ref._journal(raw, "ms")] == ["Deep Tangency Portfolio"]
    assert "abstract" in ref.journal_listing("ms") and set(sources.SOURCES) >= {"jfqa", "raps", "ms", "faj", "ecb"}


def test_openalex_topic_decides_journal_papers_and_waits_for_indexing():
    row = {"title": "China Walls", "url": "https://doi.org/10.1016/j.jfineco.2026.1", "doi": "10.1016/j.jfineco.2026.1",
           "issued": "2026-12-01", "topic": "pending", "authors": "A. Writer"}
    fetch = Fetch({"api.openalex.org/works/doi:10.1016/j.jfineco.2026.1": {"primary_topic": {"id": "https://openalex.org/T10047"}}})
    classified = ref.classify(row, fetch, today=date(2026, 12, 5))
    assert classified["topic"] == "T10047" and ref.journal_article(classified) and "mailto" not in fetch.seen[0]
    assert not ref.journal_article({**row, "topic": "T10019"})  # corporate finance topic, title not investment
    assert ref.journal_article({**row, "title": "Factor Timing and Regimes", "topic": "T10019"})
    assert not ref.journal_article({**row, "title": "Managerial Learning", "topic": "T10047"})
    with pytest.raises(Deferred):  # not indexed yet: retried next run
        ref.classify(row, Fetch({}), today=date(2026, 12, 5))
    assert ref.classify(row, Fetch({}), today=date(2026, 12, 30))["topic"] == ""


def test_stored_rows_without_topic_use_the_title_rule():
    keep = sources.qualifies
    assert keep("rfs", {"title": "Factor Returns and Volatility"})
    assert not keep("rfs", {"title": "Corporate Investment and Disclosure"})
    assert not keep("jfe", {"title": "The rise of anti-activist poison pills"})
    assert keep("jfe", {"title": "Bond funds and credit risk", "topic": "T10047"})


def nber_item(title, number, kind="working_paper"):
    return {"title": title, "url": f"/papers/w{number}", "type": kind, "displaydate": "November 2026",
            "authors": [f'<a href="/people/a">Ann Writer</a>', '<a href="/people/b">Bo Author</a>']}


def test_nber_topic_listing_and_program_supplement():
    fetch = Fetch({
        "itm_topics_term_id/526": {"results": [nber_item("The Hidden Sharpe Ratio", 35988),
                                               nber_item("Financial Advisors and Retirees' Risk-taking", 35990)]},
        "nid/11546": {"results": [nber_item("The Hidden Sharpe Ratio", 35988), nber_item("CFOs Meet LLMs", 36057),
                                  nber_item("Industry Distress Anomaly", 35513), nber_item("A Book", 1, "book")]},
    })
    rows = sources.SOURCES["nber"].read(fetch)
    assert [(r["title"], r["authors"], r["issued"]) for r in rows] == [
        ("The Hidden Sharpe Ratio", "Ann Writer · Bo Author", "2026-11"),
        ("Financial Advisors and Retirees' Risk-taking", "Ann Writer · Bo Author", "2026-11"),
        ("Industry Distress Anomaly", "Ann Writer · Bo Author", "2026-11"),
    ]
    assert [r["title"] for r in rows if sources.qualifies("nber", r)] == ["The Hidden Sharpe Ratio", "Industry Distress Anomaly"]
    page = """<meta name="citation_doi" content="10.3386/w35988"><meta name="citation_publication_date" content="2026/11/09">
      <meta name="citation_pdf_url" content="https://www.nber.org/system/files/working_papers/w35988/w35988.pdf">"""
    paper = ref.nber_paper(rows[0], Fetch({"/papers/w35988": page}))
    assert paper["issued"] == "2026-11-09" and paper["pdf"].endswith("/w35988.pdf")
    with pytest.raises(ValueError):
        ref._nber_listing({"results": []})


FIP = """<div class="search-result-detail"><p><span class="content-type">Working Paper</span><br/>
  <a class="title" href="/item/fedhwp/103966/original">Monetary-Policy Risk and Equilibrium Asset Prices</a><br/>
  <span class="byline">Feldman, Corey; King, Thomas B.
        (2026-10-14)</span><br/><span class="description">We study ...</span></p></div>
  <div class="search-result-detail"><p><a class="title" href="/item/fedhwp/104140/original">
  Dynamic Relationship Banking and the Equilibrium Cross-Section of Bank Markups</a><br/>
  <span class="byline">Writer, Ann (2026-11-20)</span></p></div>"""


def test_fed_in_print_reads_each_jel_listing_and_drops_banking():
    fetch = Fetch({"fedinprint.org/search": FIP})
    rows = ref._fip_read(fetch)
    assert fetch.seen == [ref.FIP_SEARCH.format(code) for code in
                          ("G11", "G12", "G13", "G14", "G17", "E43", "E44", "C58")]
    assert rows[0]["authors"] == "Corey Feldman · Thomas B. King" and rows[0]["issued"] == "2026-10-14"
    assert rows[0]["url"] == "https://www.fedinprint.org/item/fedhwp/103966/original"
    assert rows[0]["jel"] == "G11 G12 G13 G14 G17 E43 E44 C58"
    assert [r["title"] for r in rows if sources.qualifies("feds", r)] == ["Monetary-Policy Risk and Equilibrium Asset Prices"]
    with pytest.raises(ValueError):
        ref._fip(BeautifulSoup("<html><body>Maintenance</body></html>", "html.parser"), "G12")


def bis_item(n, title, codes):
    jel = "".join(f"<cb:JELCode>{c}</cb:JELCode>" for c in codes)
    url = f"https://www.bis.org/publications/working-paper-{n}-x"
    return (f'<item rdf:about="{url}"><title>{title}</title><link>{url}</link><dc:creator>Ann Writer</dc:creator>'
            f"<dc:date>2026-10-06T00:00:00Z</dc:date><cb:paper><cb:resource><cb:link>{url}.pdf</cb:link></cb:resource>"
            f"{jel}</cb:paper></item>")


def test_bis_working_papers_need_core_jel_and_title():
    feed = ('<rdf:RDF xmlns="http://purl.org/rss/1.0/" xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:cb="http://www.cbwiki.net/wiki/index.php/Specification_1.1">'
            + bis_item(1390, "Gold returns and volatility under geopolitical risk", ["G15", "E44"])
            + bis_item(1391, "Volatility of inflation expectations", ["E31", "E52"])
            + bis_item(1392, "Liquidity stress tests for banks", ["G17", "G21"]) + "</rdf:RDF>").encode()
    rows = ref._bis(feed)
    assert [(r["title"], r["jel"], r["issued"]) for r in rows] == [
        ("Gold returns and volatility under geopolitical risk", "G15 E44", "2026-10-06")]
    assert rows[0]["pdf"].endswith("-x.pdf")
    assert not sources.qualifies("bis", {"title": "Factor returns", "jel": "E31"})
    assert sources.qualifies("bis", {"title": "Factor returns"})  # stored before JEL codes were kept


def ecb_paper(iso, n, title, codes):
    jel = "".join(f"<strong>{c}</strong> : text<br/>" for c in codes)
    return (f'<dt isoDate="{iso}"><div class="date">x</div></dt><dd><div class="title">'
            f'<a href="/pub/pdf/scpwps/ecb.wp{n}~abc.en.pdf?123">{title}</a></div><div class="authors"><ul>'
            f'<li><a href="/a.html">Ann Writer</a></li></ul></div><div class="accordion"><dl><dt>Keywords</dt>'
            f"<dd>k</dd><dt>JEL Code</dt><dd>{jel}</dd></dl></div></dd>")


def test_ecb_year_files_follow_the_calendar_and_reach_back_in_january():
    current = ecb_paper("2027-01-08", 3330, "Inflation narratives and risk premia", ["C53", "E44", "G12"])
    previous = "".join(ecb_paper("2026-11-30", 3314 - i, f"Scenario simulator {i}", ["C15", "G21"]) for i in range(20))
    fetch = Fetch({"papers-2027": current, "papers-2026": previous + ecb_paper("2026-10-01", 3200, "Bond risk premia", ["G12"])})
    rows = ref._ecb_read(fetch, today=date(2027, 1, 10))
    assert [r["title"] for r in rows] == ["Inflation narratives and risk premia", "Bond risk premia"]
    assert rows[0]["url"] == rows[0]["pdf"] == "https://www.ecb.europa.eu/pub/pdf/scpwps/ecb.wp3330~abc.en.pdf"
    assert rows[0]["issued"] == "2027-01-08" and rows[0]["authors"] == "Ann Writer"
    fetch = Fetch({"papers-2026": previous})  # the new year's file does not exist yet
    assert ref._ecb_read(fetch, today=date(2027, 1, 2)) == [] and len(fetch.seen) == 2
    full = Fetch({"papers-2026": previous})
    ref._ecb_read(full, today=date(2026, 12, 5))
    assert len(full.seen) == 1
    with pytest.raises(ValueError):
        ref._ecb(BeautifulSoup("<p>moved</p>", "html.parser"))


def test_ecb_discussion_papers_use_their_own_pdfs_and_keep_market_research():
    ai = ecb_paper("2026-09-22", 32, "Artificial intelligence and financial markets", ["G1", "G14"])
    trade = ecb_paper("2026-07-14", 31, "Geoeconomics and trade", ["F1"])
    page = (ai + trade).replace("/scpwps/ecb.wp", "/scpdps/ecb.dp")
    fetch = Fetch({"/discussion-papers/html/papers-2026": page})
    rows = ref._ecb_read(fetch, today=date(2026, 12, 14), discussion=True)
    assert fetch.seen == [ref.ECB_DISCUSSION_YEAR.format(2026)]
    row, = rows
    assert row["title"] == "Artificial intelligence and financial markets"
    assert row["pdf"].endswith("/scpdps/ecb.dp32~abc.en.pdf")
    assert row["venue"] == "ECB Discussion Paper"
    assert sources.SOURCES["ecb-discussion"].shelf == "reference"
