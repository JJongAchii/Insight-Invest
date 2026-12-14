"""Global banks' and their asset managers' research series on the research library's shelves."""

from xml.etree import ElementTree

import pytest
from bs4 import BeautifulSoup

from module import research_library_banks as banks
from module import research_library_sources as sources


class Pages:
    """A fetch object serving fixed bodies by URL."""

    def __init__(self, pages):
        self.pages = {url: body.encode() if isinstance(body, str) else body for url, body in pages.items()}

    def get(self, url, mime=None):
        return self.pages[url]

    def soup(self, url):
        return BeautifulSoup(self.get(url), "html.parser")

    def xml(self, url, mime=None):
        return ElementTree.fromstring(self.get(url))


def sitemap(*locs):
    urls = "".join(f"<url><loc>{loc}</loc><lastmod>2026-08-03T16:30:57Z</lastmod></url>" for loc in locs)
    return f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>'


def test_bank_sources_are_registered_on_the_institution_shelf():
    ids = {"ms-consilient", "ubs-yearbook", "jpmam-portfolio-insights", "jpmam-ltcma",
           "jpmam-research-edge", "gs-research", "gs-top-of-mind", "gsam-qis", "db-research"}
    assert ids <= sources.SOURCES.keys()
    assert all(sources.SOURCES[i].shelf == "institution" for i in ids)
    assert "cdn.jpmorganfunds.com" in sources.SOURCES["jpmam-portfolio-insights"].allowed


def test_sitemap_listing_keeps_series_items_without_lastmod_dates():
    ev = "https://www.eatonvance.com/insights/"
    fetch = Pages({banks.EV_SITEMAP: sitemap(ev + "series/consilient-observer.html",
                                             ev + "consilient-observer/to-free-or-not-to-free.html",
                                             ev + "fixed-income/weekly-note.html")})
    rows = banks._sitemap_rows(fetch, banks.EV_SITEMAP, banks.EV_ITEM, "Eaton Vance")
    assert [r["url"] for r in rows] == [ev + "consilient-observer/to-free-or-not-to-free.html"]
    assert rows[0]["issued"] == "" and rows[0]["title"] == "To free or not to free"
    assert rows[0]["_listing_date_hint"] == "2026-08-03"
    with pytest.raises(ValueError):
        banks._sitemap_rows(Pages({banks.EV_SITEMAP: sitemap()}), banks.EV_SITEMAP, banks.EV_ITEM, "Eaton Vance")


EV_ITEM = "https://www.eatonvance.com/insights/consilient-observer/to-free-or-not-to-free.html"
EV_PDF = "/content/dam/im/assets/publication/thought-leadership/consilient-observer/"
EV_PAGE = f"""<html><body>
<pagedata id="pageTitle-data" style="display:none;">To Free or Not to Free (Cash Flow)</pagedata>
<pagedata id="author-data" style="display:none;">Michael Mauboussin,Dan Callahan</pagedata>
<pagedata id="publish_date-data" style="display:none;">2026-09-17T04:00:00Z</pagedata>
<div class="cmp-actionmenu_item download"><a href="{EV_PDF}article_tofreeornottofree_ltr.pdf">PDF</a></div>
<p>Disclosures: <a href="{EV_PDF}article_thewisdomofcrowds_ltr.pdf">article pdf</a></p>
</body></html>"""


def test_consilient_observer_reads_the_hidden_page_data():
    paper = banks.consilient_paper({"title": "x", "url": EV_ITEM}, Pages({EV_ITEM: EV_PAGE}))
    assert paper["title"] == "To Free or Not to Free (Cash Flow)"
    assert paper["authors"] == "Michael Mauboussin · Dan Callahan"
    assert paper["issued"] == "2026-09-17"
    assert paper["pdf"] == "https://www.eatonvance.com" + EV_PDF + "article_tofreeornottofree_ltr.pdf"
    with pytest.raises(ValueError):
        banks.consilient_paper({"title": "x", "url": EV_ITEM}, Pages({EV_ITEM: "<html><body></body></html>"}))


UBS = "https://www.ubs.com/global/en/"
UBS_WM = UBS + "wealthmanagement/insights/2026/global-investment-returns-yearbook.html"
UBS_ASSET = "PS9jb250ZW50L2RhbS9hc3NldHMvd20vc3RhdGljL2Npby9kb2N1bWVudHMvZ2lyeTIwMjYtc3VtbWFyeS1wdWJsaWMucGRm"


def test_ubs_yearbook_lists_one_edition_per_year_and_reads_the_public_summary():
    fetch = Pages({banks.UBS_SITEMAP: sitemap(
        UBS + "investment-bank/insights-and-data/articles/global-investment-returns-yearbook-2026.html",
        UBS_WM,
        UBS + "investment-bank/insights-and-data/2025/global-investment-returns-yearbook-2025.html",
        UBS + "wealthmanagement/insights/2026/house-view-monthly.html",
    )})
    rows = banks._ubs(fetch)
    assert [r["url"] for r in rows] == [
        UBS_WM, UBS + "investment-bank/insights-and-data/2025/global-investment-returns-yearbook-2025.html"]
    assert rows[0]["title"] == "Global Investment Returns Yearbook 2026"
    assert rows[0]["authors"] == banks.UBS_AUTHORS

    page = f"""<html><head><meta property="og:title" content="Global Investment Returns Yearbook 2026"/>
    <script type="application/ld+json">{{"@type":"Article","headline":"Global Investment Returns Yearbook 2026",
    "datePublished":"2026-04-22T17:40:29.448+02:00"}}</script></head><body>
    <p>Paul Marsh and Mike Staunton, together with Elroy Dimson</p>
    <a href="/global/en/x/_jcr_content/actionbutton.1.file/{UBS_ASSET}/giry2026-summary-public.pdf">Download</a>
    </body></html>"""
    paper = banks.ubs_yearbook(rows[0], Pages({UBS_WM: page}))
    assert paper["issued"] == "2026-04-22"
    assert paper["pdf"] == "https://www.ubs.com/content/dam/assets/wm/static/cio/documents/giry2026-summary-public.pdf"
    other = page.replace("together with Elroy Dimson", "")
    assert banks.ubs_yearbook(rows[0], Pages({UBS_WM: other})) is None


JPM_SIAG = banks.JPMAM_BASE + "strategic-investment-advisory-group/ai-conscious-asset-allocation/"
JPM_CDN = "https://cdn.jpmorganfunds.com/content/dam/jpm-am-aem/global/en/institutional/"


def test_jpmam_lists_research_series_and_keeps_only_public_report_pdfs():
    fetch = Pages({banks.JPMAM_SITEMAP: sitemap(
        JPM_SIAG,
        banks.JPMAM_BASE + "strategic-investment-advisory-group/the-post-covid-world-comes-into-focus-paid-media/",
        banks.JPMAM_BASE + "ltcma/interactive-assumptions-matrices/",
        banks.JPMAM_BASE + "ltcma/",
        banks.JPMAM_BASE + "fixed-income/weekly-bond-bulletin/",
    )})
    rows = banks._sitemap_rows(fetch, banks.JPMAM_SITEMAP, banks.JPMAM_ITEM, "JPM", banks.JPMAM_EXCLUDE)
    assert [r["url"] for r in rows] == [JPM_SIAG]

    def page(destination, authors=""):
        return f"""<html><head><script type="application/ld+json">{{"@type":"Article",
        "headline":"AI-conscious asset allocation","articleSection":"Strategic investment advisory group",
        "datePublished":"2026-09-15T07:35:00Z"{authors}}}</script></head>
        <body><div data-props="{{&#34;reportDestination&#34;:&#34;{destination}&#34;}}"></div></body></html>"""

    paper = banks.jpmam_paper(rows[0], Pages({JPM_SIAG: page(JPM_CDN + "insights/siag-ai.pdf")}))
    assert paper["issued"] == "2026-09-15" and paper["pdf"] == JPM_CDN + "insights/siag-ai.pdf"
    assert paper["venue"] == "J.P. Morgan Asset Management · Strategic investment advisory group"
    named = ',"author":[{"@type":"Person","name":"David Kelly"}]'
    locked = banks.jpmam_paper(rows[0], Pages({JPM_SIAG: page(JPM_CDN + "protected/ltcma-report.pdf", named)}))
    assert locked["pdf"] == "" and locked["authors"] == "David Kelly"
    with pytest.raises(ValueError):
        banks.jpmam_paper(rows[0], Pages({JPM_SIAG: "<html><body>Moved</body></html>"}))


def test_ltcma_uses_dated_releases_for_editions_of_one_landing_page():
    base = banks.JPMAM_BASE.split("/insights/")[0] + "/about-us/media/press-releases/"
    current = base + "jp-morgan-releases-2027-long-term-capital-market-assumptions/"
    previous = base + "jp-morgan-unveils-2026-long-term-capital-market-assumptions/"
    source = sources.SOURCES["jpmam-ltcma"]
    fetch = Pages({source.listing: sitemap(banks.JPMAM_LTCMA, current, previous, base + "fund-launch/")})
    rows = source.read(fetch)
    assert [r["url"] for r in rows] == [current, previous]
    for row, date in zip(rows, ("2026-10-19", "2025-10-20"), strict=True):
        url = row["url"]
        page = f"""<meta property="og:title" content="Long-Term Capital Market Assumptions"/>
        <meta property="article:published_time" content="{date}"/>
        <a href="{banks.JPMAM_LTCMA}">Portfolio Insights</a>"""
        paper = source.detail(row, Pages({url: page}))
        assert paper["url"] == url and paper["issued"] == date
        assert paper.get("original") is None
        assert source.detail(row, Pages({url: page.replace(banks.JPMAM_LTCMA, base)})) is None


def test_research_edge_requires_the_declared_series_and_research_topic():
    url = banks.JPMAM_UK_EQUITY + "systematic-active-research-on-ai-driven-markets/"
    source = sources.SOURCES["jpmam-research-edge"]
    rows = source.read(Pages({source.listing: sitemap(url, banks.JPMAM_UK_EQUITY, JPM_SIAG)}))
    assert [row["url"] for row in rows] == [url]
    page = """<script type="application/ld+json">{"@type":"Article","headline":"Systematic Active Research",
    "articleSection":"Research Edge","datePublished":"2026-12-07","author":{"name":"Nick Horne"}}</script>"""
    assert source.detail(rows[0], Pages({url: page}))["issued"] == "2026-12-07"
    for unrelated in (page.replace("Research Edge", "Equity Views"),
                      page.replace("Systematic Active Research", "Introducing our new fund")):
        assert source.detail(rows[0], Pages({url: unrelated})) is None


GS = "https://www.goldmansachs.com/insights/goldman-sachs-research/"


def gs_page(title, slug, keywords='["Macroeconomics","Artificial Intelligence"]'):
    return f"""<html><head><meta property="og:title" content="{title}"/>
    <script type="application/ld+json">{{"@type":"NewsArticle","headline":"{title}",
    "datePublished":"2026-03-24T00:00:00","keywords":{keywords}}}</script></head><body>
    <script>{{"publishDate":"2026-03-24T00:00:00","pageType":"article"}}</script>
    <a title="Read the Report" href="/pdfs/insights/goldman-sachs-research/{slug}/report-redacted.pdf">Read</a>
    <a href="/pdfs/insights/goldman-sachs-research/india-womenomics/India-Womenomics-redacted.pdf">Related</a>
    </body></html>"""


def test_top_of_mind_reads_its_own_series_and_rejects_transcripts():
    slug = "is-the-ai-investment-cycle-durable"
    url = banks.GS_TOP + "/" + slug
    source = sources.SOURCES["gs-top-of-mind"]
    rows = source.read(Pages({source.listing: sitemap(url, GS + slug, banks.GS_TOP)}))
    assert [row["url"] for row in rows] == [url]
    page = gs_page("Is the AI Investment Cycle Durable?", slug)
    paper = source.detail(rows[0], Pages({url: page}))
    assert paper["pdf"].endswith("/" + slug + "/report-redacted.pdf")
    assert paper["venue"].endswith("Top of Mind")
    transcript = page.replace("/goldman-sachs-research/" + slug, "/goldman-sachs-exchanges/" + slug)
    assert source.detail(rows[0], Pages({url: transcript})) is None


def test_goldman_sachs_research_drops_outlooks_and_non_market_themes():
    fetch = Pages({banks.GS_SITEMAP: sitemap(
        GS + "the-halo-effect", GS + "us-economics-outlook-end-of-the-inflation-shocks",
        GS + "equity-outlook-2026-tech-tonic", GS + "global-markets-daily-g4-net-bond-supply",
        GS + "gs-sustain-ai-data-centers", "https://www.goldmansachs.com/insights/articles/other",
    )})
    rows = banks._sitemap_rows(fetch, banks.GS_SITEMAP, banks.GS_ITEM, "GS", banks.GS_EXCLUDE)
    assert [r["url"] for r in rows] == [GS + "the-halo-effect"]

    halo = banks.gs_research(rows[0], Pages({GS + "the-halo-effect": gs_page("The HALO effect in the AI era",
                                                                             "the-halo-effect")}))
    assert halo["issued"] == "2026-03-24" and halo["venue"] == "Goldman Sachs Research"
    assert halo["pdf"] == ("https://www.goldmansachs.com/pdfs/insights/goldman-sachs-research/"
                           "the-halo-effect/report-redacted.pdf")
    music = {"title": "x", "url": GS + "music-in-the-air"}
    page = gs_page("Music in the Air: 10 years on", "music-in-the-air", '["Media"]')
    assert banks.gs_research(music, Pages({music["url"]: page})) is None
    esg = {"title": "x", "url": GS + "sustainable-esg-investing"}
    page = gs_page("Sustainable ESG investing", "sustainable-esg-investing")
    assert banks.gs_research(esg, Pages({esg["url"]: page})) is None


GSAM = "https://am.gs.com/en-us/advisors/insights/article/2026/"


def gsam_page(job, tag="Equity"):
    return f"""<html><head><meta property="og:title" content="Not All Quants Are Alike"/>
    <script type="application/ld+json">{{"@type":"Article","headline":"Not All Quants Are Alike",
    "datePublished":"2026-09-30T00:00:00.000Z","author":[{{"@type":"Person","name":"Laurene  Azoulay",
    "jobTitle":"{job}"}},{{"@type":"Person","name":"Nick Barker","jobTitle":"Portfolio Manager"}}]}}</script>
    </head><body><button data-cy="gs-tag__button" class="gs-tag__button">{tag}</button></body></html>"""


def test_gsam_keeps_articles_by_the_quantitative_investment_strategies_team():
    fetch = Pages({banks.GSAM_SITEMAP: sitemap(GSAM + "not-all-quants-are-alike", GSAM + "x/extra",
                                               "https://am.gs.com/en-us/advisors/funds/detail")})
    rows = banks._sitemap_rows(fetch, banks.GSAM_SITEMAP, banks.GSAM_ITEM, "GSAM")
    assert [r["url"] for r in rows] == [GSAM + "not-all-quants-are-alike"]
    url = rows[0]["url"]
    paper = banks.gsam_qis(rows[0], Pages({url: gsam_page("Co-Head, Quantitative Investment Strategies (QIS)")}))
    assert paper["authors"] == "Laurene Azoulay · Nick Barker" and paper["issued"] == "2026-09-30"
    tagged = banks.gsam_qis(rows[0], Pages({url: gsam_page("Strategist", "Quantitative Investing")}))
    assert tagged and tagged["venue"].endswith("Quantitative Investment Strategies")
    assert banks.gsam_qis(rows[0], Pages({url: gsam_page("Head of Municipal Credit")})) is None


def db_row(prodid, date, title, analysts="Jim Reid , Luke Templeman"):
    href = f"/PROD/IE-PROD/{prodid}/{title.replace(' ', '_')[:40]}.pdf?rwnode=IE-PROD$RI_FEA"
    return f"""<article class="RWTAB1-row" data-reweb-prodid="{prodid}">
    <div class="RWTAB1-date">{date}</div>
    <div class="RWTAB1-title"><header><h2><a href="{href}" title="{title}">{title}</a></h2></header></div>
    <div class="RWTAB1-showtopic2"><div class="rfrwd-topic-value">{analysts}</div></div></article>"""


def test_deutsche_bank_research_keeps_market_studies_with_analysts_and_pdf():
    page = "<html><body>" + "".join([
        db_row("PROD0000000000660330", "November 30, 2026", "Long-Term Asset Return Study: From Railways to AI"),
        db_row("PROD0000000000659872", "November 24, 2026", "World Outlook: 2027: Great Expectations"),
        db_row("PROD0000000000660510", "December 1, 2026", "This Month in Geopolitics: December 2026"),
        db_row("PROD0000000000659436", "November 19, 2026", "Who really wins from AI? Ask India"),
    ]) + "</body></html>"
    rows = banks._db(page.encode())
    assert len(rows) == 1
    row = rows[0]
    assert row["issued"] == "2026-11-30" and row["authors"] == "Jim Reid · Luke Templeman"
    assert row["url"] == row["pdf"] and "rwnode" not in row["url"]
    assert row["url"].startswith("https://www.dbresearch.com/PROD/IE-PROD/PROD0000000000660330/")
    with pytest.raises(ValueError):
        banks._db(b"<html><body><p>maintenance</p></body></html>")


