"""Listings and item checks of the large asset managers' research series."""

import json
from xml.etree import ElementTree

import pytest
from bs4 import BeautifulSoup

from module import research_library_managers as managers


class FakeFetch:
    """Serves synthetic pages by URL, like the polite fetcher would."""

    def __init__(self, pages):
        self.pages = pages
        self.calls = []

    def get(self, url, mime=None):
        self.calls.append(url)
        return self.pages[url].encode()

    def soup(self, url):
        return BeautifulSoup(self.get(url), "html.parser")

    def xml(self, url, mime=None):
        return ElementTree.fromstring(self.get(url))


def urlset(*locs):
    items = "".join(f"<url><loc>{loc}</loc><lastmod>2026-12-04</lastmod></url>" for loc in locs)
    return f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{items}</urlset>'


SSA = "https://globalmarkets.statestreet.com/research/portal/insights/article/8480d852-b6a1-428f-9d29-7667c3521265"


def ssa_page(kind="Journal Articles", byline="Michael Guidi,  <!-- --> Marvin Loh,  <!-- --> Ronnie Sadka"):
    return f"""<html><body><div class="hidden"><div class="uppercase"> November 10, 2026 </div></div>
    <div class="flex-1"><div class="uppercase flex"><div>{kind}</div><div> Complimentary CONTENT </div></div>
    <h1> The Monetary Tones of Central Banks </h1>
    <div><div> November 10, 2026 </div><div> By: <span class="font-bold"> {byline} </span></div></div></div>
    <a href="/research/service/public/v1/article/insights/pdf/v2/e836/jfi_tones.pdf">Read the Full PDF</a>
    </body></html>"""


def test_state_street_sitemap_lists_only_article_pages():
    root = ElementTree.fromstring(urlset(
        "https://globalmarkets.statestreet.com/research/portal/insights/",
        SSA, SSA,
        "https://globalmarkets.statestreet.com/research/service/public/v1/article/insights/pdf/v2/x/a.pdf",
    ))
    rows = managers._ssa_list(root)
    assert [row["url"] for row in rows] == [SSA]
    with pytest.raises(ValueError):
        managers._ssa_list(ElementTree.fromstring(urlset("https://globalmarkets.statestreet.com/x")))


def test_state_street_detail_keeps_journal_articles_and_working_papers():
    fetch = FakeFetch({SSA: ssa_page()})
    paper = managers.ssa_paper({"title": "placeholder", "url": SSA, "authors": "", "issued": ""}, fetch)
    assert paper["title"] == "The Monetary Tones of Central Banks"
    assert paper["authors"] == "Michael Guidi · Marvin Loh · Ronnie Sadka"
    assert paper["issued"] == "2026-11-10"
    assert paper["pdf"].endswith("/article/insights/pdf/v2/e836/jfi_tones.pdf")
    assert paper["venue"] == "State Street Journal Article"
    working = managers.ssa_paper({"title": "", "url": SSA}, FakeFetch({SSA: ssa_page("Working Papers")}))
    assert working["venue"] == "State Street Working Paper"


def test_state_street_detail_drops_commentary_and_unsigned_items():
    row = {"title": "", "url": SSA}
    assert managers.ssa_paper(row, FakeFetch({SSA: ssa_page("Macro Strategy")})) is None
    assert managers.ssa_paper(row, FakeFetch({SSA: ssa_page(byline="")})) is None
    with pytest.raises(ValueError):
        managers.ssa_paper(row, FakeFetch({SSA: "<html><body><p>maintenance</p></body></html>"}))


def amundi_card(slug, title, topic, stamp="2026-11-04T12:37:06+01:00"):
    return f"""<article about="/article/{slug}" typeof="schema:Article">
    <span class="hidden" content="{title}" property="schema:name"></span>
    <a href="/article/{slug}"><div class="card-date"><time datetime="{stamp}">4/11/2026</time></div>
    <div class="card-topic">{topic}</div><h5 class="card-title">{title}</h5></a></article>"""


def test_amundi_lists_cards_and_filters_the_cma_topic():
    page = "<main>" + amundi_card("pure-momentum", "Pure momentum", "Asset Pricing & Behavioural Finance") + \
        amundi_card("asset-class-returns-forecasts-h2-2026", "Asset Class Returns Forecasts H2 2026",
                    "Capital Market Assumptions", "2026-08-19T14:26:08+02:00") + "</main>"
    rows = managers._amundi(page.encode(), managers.AMUNDI_WP)
    assert [(r["title"], r["issued"]) for r in rows] == [
        ("Pure momentum", "2026-11-04"), ("Asset Class Returns Forecasts H2 2026", "2026-08-19")]
    assert rows[0]["url"] == "https://research-center.amundi.com/article/pure-momentum"
    cma_source = managers.SOURCES["amundi-cma"]
    assert cma_source.listing.endswith("/topics/capital-market-assumptions")
    cma = cma_source.read(FakeFetch({cma_source.listing: page}))
    assert [r["title"] for r in cma] == ["Asset Class Returns Forecasts H2 2026"]
    with pytest.raises(ValueError):
        managers._amundi(b"<main><p>no cards</p></main>", managers.AMUNDI_WP)


AMUNDI_ITEM = "https://research-center.amundi.com/article/pure-momentum"


def amundi_item(kind="Working Paper", authors=("Roberto RENO", "Roméo TEDONGAP")):
    settings = {"dataLayer": {"page_properties": {"page_type": "article", "publication_type": kind,
                                                  "authors": list(authors)}}}
    return f"""<html><head><meta property="og:title" content="Pure momentum"/>
    <meta property="article:published_time" content="2026-03-25T09:00:00+0100"/></head><body>
    <a href="/files/nuxeo/dl/fr-1?inline=" data-pdf-language="FR">FR</a>
    <a href="/files/nuxeo/dl/en-1?inline=" data-pdf-language="EN">EN</a>
    <script type="application/json" data-drupal-selector="drupal-settings-json">{json.dumps(settings)}</script>
    </body></html>"""


def test_amundi_detail_reads_authors_type_and_english_pdf():
    row = {"title": "Pure momentum", "url": AMUNDI_ITEM, "authors": "", "issued": "2026-03-25"}
    paper = managers.amundi_paper(row, FakeFetch({AMUNDI_ITEM: amundi_item()}), "Working Paper")
    assert paper["authors"] == "Roberto Reno · Roméo Tedongap"
    assert paper["pdf"] == "https://research-center.amundi.com/files/nuxeo/dl/en-1?inline="
    assert paper["venue"] == "Amundi Working Paper"
    assert managers.amundi_paper(row, FakeFetch({AMUNDI_ITEM: amundi_item("Discussion Paper")}),
                                 "Working Paper") is None
    assert managers.amundi_paper(row, FakeFetch({AMUNDI_ITEM: amundi_item(authors=())}), "Working Paper") is None
    assert managers.amundi_paper(row, FakeFetch({AMUNDI_ITEM: amundi_item("Thematic Paper")}), None)["authors"]
    with pytest.raises(ValueError):
        managers.amundi_paper(row, FakeFetch({AMUNDI_ITEM: "<html><body>x</body></html>"}), "Working Paper")


def test_amundi_cma_prefers_annual_report_over_key_findings():
    row = {"title": "Capital Market Assumptions 2026", "url": AMUNDI_ITEM, "issued": "2026-04-21"}
    page = amundi_item("Asset Class Views").replace("</body>", """
    <a href="/files/nuxeo/dl/full-report?inline=" data-pdf-language="EN"
       data-pa-props-click="2026.04 - Capital Market Assumptions 2026 - EN">EN</a></body>""")
    paper = managers.amundi_paper(row, FakeFetch({AMUNDI_ITEM: page}), None)
    assert paper["pdf"].endswith("/full-report?inline=")


def vanguard_entry(kind, title, href, stamp="2026-12-02"):
    return f"""<section class="cmp-contentListEntry"><p data-result-contenttype="{kind}">{kind}</p>
    <p class="cmp-contentListEntry__date" data-result-date="{stamp}">December 02, 2026</p>
    <a class="cmp-contentListEntry__headlineLink" data-result-headline="{title}" href="{href}">{title}</a></section>"""


def test_vanguard_keeps_investment_research_pdfs_only():
    page = "".join([
        vanguard_entry("Portfolio considerations", "Lump sum versus cost averaging",
                       "/content/dam/corp/research/pdf/lump_sum_vs_cost_averaging.pdf"),
        vanguard_entry("Financial wellness &amp; planning", "Estimating college costs",
                       "/content/dam/corp/research/pdf/college.pdf"),
        vanguard_entry("Asset classes", "Integrating Private Equity",
                       "https://eprints.pm-research.com/17511/143832/index.html?43937"),
    ])
    rows = managers._vanguard(page.encode())
    url = "https://corporate.vanguard.com/content/dam/corp/research/pdf/lump_sum_vs_cost_averaging.pdf"
    assert rows == [{"title": "Lump sum versus cost averaging", "url": url, "authors": "",
                     "issued": "2026-12-02", "pdf": url}]
    with pytest.raises(ValueError):
        managers._vanguard(b"<main>redesigned</main>")


def br_card(title, link, authors, stamp=1787529600000, kind="text"):
    props = {"title": title, "link": link, "contentType": kind, "publicationDate": stamp,
             "authors": [{"label": a, "link": ""} for a in authors]}
    return f"<walrus-render-on-client componentkey=\"BagPageCard\" componentprops='{json.dumps(props)}'>" \
        "</walrus-render-on-client>"


BR = "https://www.blackrock.com/institutions/en-global/institutional-insights/thought-leadership/"


def test_blackrock_cards_drop_outlooks_webcasts_and_list_pages():
    page = "".join([
        br_card("Tailoring return estimates for taxable investors", BR + "research/tax-aware-cma",
                ["BlackRock Investment Institute", "Vivek Paul"]),
        br_card("Fixed Income Outlook", BR + "fixed-income-outlook", ["Systematic investing"]),
        br_card("Decoding the Markets: The State of AI", "https://event.webcasts.com/starthere.jsp?ei=1", []),
        br_card("Future of finance", "https://www.blackrock.com/corporate/insights/blackrock-investment-institute/"
                "publications/global-insights", ["BlackRock Investment Institute"]),
    ])
    rows = managers._blackrock(page.encode())
    assert rows == [{"title": "Tailoring return estimates for taxable investors", "url": BR + "research/tax-aware-cma",
                     "authors": "Vivek Paul", "issued": "2026-08-24"}]
    with pytest.raises(ValueError):
        managers._blackrock(b"<main>no cards</main>")


def br_item(experts=(), pdf=True):
    cards = "".join(
        f"<walrus-render-on-client componentkey=\"BagExpertCard\" componentprops='{json.dumps({'expertName': e})}'>"
        "</walrus-render-on-client>" for e in experts)
    paper = '<a href="/gls-download/literature/whitepaper/edge-en.pdf">Download full report</a>' if pdf else ""
    return f"<html><body><h1>The underestimated edge</h1>{cards}{paper}</body></html>"


def test_blackrock_detail_reads_experts_and_whitepaper():
    url = BR + "machine-learning-macro-investing"
    row = {"title": "The underestimated edge", "url": url, "authors": "", "issued": "2026-09-30"}
    paper = managers.blackrock_paper(row, FakeFetch({url: br_item(["Raffaele Savi", "Systematic investing"])}),
                                     institute=False)
    assert paper["authors"] == "Raffaele Savi"
    assert paper["pdf"] == "https://www.blackrock.com/gls-download/literature/whitepaper/edge-en.pdf"
    assert managers.blackrock_paper(row, FakeFetch({url: br_item(pdf=False)}), institute=False) is None
    signed = managers.blackrock_paper(row, FakeFetch({url: br_item(pdf=False)}), institute=True)
    assert signed["authors"] == "BlackRock Investment Institute"


PIMCO = "https://www.pimco.com/us/en/insights/"


def test_pimco_sitemap_lists_insight_pages_with_slug_titles():
    root = ElementTree.fromstring(urlset(
        PIMCO + "optimal-asset-allocation-asset-location-and-drawdown-in-retirement",
        PIMCO + "podcasts/accrued-interest/charting-the-year-ahead",
        "https://www.pimco.com/us/en/our-firm",
    ))
    rows = managers._pimco(root)
    assert [r["url"] for r in rows] == [PIMCO + "optimal-asset-allocation-asset-location-and-drawdown-in-retirement"]
    assert rows[0]["title"] == "Optimal asset allocation asset location and drawdown in retirement"
    with pytest.raises(ValueError):
        managers._pimco(ElementTree.fromstring(urlset()))


def pimco_page(image, authors="sean klein, Tiffany Wilding"):
    return f"""<html><head><meta property="og:title" content="Optimal Asset Allocation | PIMCO"/>
    <meta name="author" content="{authors}"/><meta property="article:published_time" content="2020-03-03"/>
    <meta property="og:image" content="https://www.pimco.com/us/en/-/media/global-assets/insights/{image}"/>
    </head><body></body></html>"""


def test_pimco_detail_keeps_signed_research_collection_only():
    url = PIMCO + "optimal-asset-allocation"
    row = {"title": "Optimal asset allocation", "url": url, "authors": "", "issued": ""}
    paper = managers.pimco_paper(row, FakeFetch({url: pimco_page("research/2020/03/hero.webp")}))
    assert (paper["title"], paper["authors"], paper["issued"]) == (
        "Optimal Asset Allocation", "Sean Klein · Tiffany Wilding", "2020-03-03")
    commentary = pimco_page("economic-and-market-commentary/macro-signposts/2026/11/x.webp")
    assert managers.pimco_paper(row, FakeFetch({url: commentary})) is None
    unsigned = pimco_page("research/2020/03/hero.webp", authors="")
    assert managers.pimco_paper(row, FakeFetch({url: unsigned})) is None


SCH = "https://www.schroders.com/en-gb/uk/institutional/insights/"


def test_schroders_sitemap_keeps_return_forecast_editions():
    root = ElementTree.fromstring(urlset(
        SCH + "10-year-public-markets-return-forecasts-2026%E2%80%9335/",
        SCH + "long-run-asset-class-performance-30-year-return-forecasts-2026-55-/",
        SCH + "10-year-forecasts-what-returns-do-we-expect-from-major-asset-classes-/",
        SCH + "10-year-forecasts-what-returns-do-we-expect-from-major-asset-classes-/",
        SCH + "30-year-return-forecast-2018-update/",
        SCH + "how-climate-change-and-higher-inflation-have-affected-our-30-year-return-forecasts/",
        SCH + "30-year-index-linked-yields-above-1-amidst-uk-specific-pressures-in-the-gilt-market/",
        SCH + "the-most-severe-global-risks-over-two-and-10-years-wef/",
    ))
    urls = [r["url"] for r in managers._schroders(root)]
    assert urls == [SCH + "10-year-public-markets-return-forecasts-2026%E2%80%9335/",
                    SCH + "long-run-asset-class-performance-30-year-return-forecasts-2026-55-/",
                    SCH + "10-year-forecasts-what-returns-do-we-expect-from-major-asset-classes-/",
                    SCH + "30-year-return-forecast-2018-update/"]


def test_schroders_detail_reads_page_metadata():
    url = SCH + "10-year-public-markets-return-forecasts-2026%E2%80%9335/"
    page = """<html><head><meta property="og:title" content="10-year public markets return forecasts (2026-35)"/>
    <meta name="author" content="Riaz Fidahusein"/><meta property="article:published_time" content="2026-07-09"/>
    </head><body><h1>10-year public markets return forecasts</h1></body></html>"""
    paper = managers.schroders_paper({"title": "slug", "url": url}, FakeFetch({url: page}))
    assert (paper["authors"], paper["issued"]) == ("Riaz Fidahusein", "2026-07-09")
    assert paper["title"].startswith("10-year public markets return forecasts")
