"""Systematic managers' research lists: listing formats, research filters and item checks."""

import json

import pytest
from bs4 import BeautifulSoup

from module import research_library_quant as quant


class Pages:
    """A fetch stand-in serving fixed bodies by URL."""

    def __init__(self, pages):
        self.pages = pages

    def get(self, url, mime=None):
        body = self.pages[url]
        return body.encode() if isinstance(body, str) else body

    def soup(self, url):
        return BeautifulSoup(self.get(url), "html.parser")


TS_FEED = """<rss xmlns:dc="http://purl.org/dc/elements/1.1/"><channel>
  <item><title>A Machine Learning Approach to Regime Modeling</title>
    <link>https://www.twosigma.com/articles/a-machine-learning-approach-to-regime-modeling/</link>
    <dc:creator><![CDATA[Emily Majewski]]></dc:creator><pubDate>Wed, 06 Oct 2021 14:49:15 +0000</pubDate></item>
  <item><title>Office Hours with Portfolio Manager Grace Gu</title>
    <link>https://www.twosigma.com/articles/office-hours/</link>
    <dc:creator><![CDATA[Emily Majewski]]></dc:creator><pubDate>Tue, 30 Sep 2025 14:25:12 +0000</pubDate></item>
</channel></rss>"""


def ts_page(byline):
    return f"""<header><div class="article-byline-author"><a href="/type/insights/">Insights</a> by {byline}</div></header>
    <main><a href="/wp-content/uploads/2021/10/Regime-Modeling.pdf">Download PDF</a>
      <div class="pb-sm__authors">by <span class="pb-sm__names">Related Author</span></div></main>"""


def test_two_sigma_never_uses_the_feed_editor_and_reads_the_byline():
    rows = quant._two_sigma(TS_FEED.encode())
    assert [(r["title"], r["authors"], r["issued"]) for r in rows] == [
        ("A Machine Learning Approach to Regime Modeling", "", "2021-10-06")]
    url = rows[0]["url"]
    paper = quant.two_sigma_paper(rows[0], Pages({url: ts_page("<b>Alex Botte&nbsp;&amp; </b><b>Doris Bao</b>")}))
    assert paper["authors"] == "Alex Botte · Doris Bao"
    assert paper["pdf"] == "https://www.twosigma.com/wp-content/uploads/2021/10/Regime-Modeling.pdf"
    # A firm byline names no researcher; an article without an original is not a paper.
    assert quant.two_sigma_paper(rows[0], Pages({url: ts_page("<b>Two Sigma</b>")})) is None
    no_pdf = "<div class='article-byline-author'><b>A. Writer</b></div><main><p>Text</p></main>"
    assert quant.two_sigma_paper(rows[0], Pages({url: no_pdf})) is None


def man_page(checked, cards):
    boxes = "".join(f'<input type="checkbox" value="{v}" {"checked" if v in checked else ""}>'
                    for v in (*quant.MAN_TOPICS, "1484", "1485"))
    links = "".join(f'<a href="{href}" aria-label="{label}"><h3>{title}</h3></a>' for href, label, title in cards)
    return f"""<div><form id="views-exposed-form-content-blocks-block-4"><input type="checkbox" value="1484" checked></form>
      <a href="/insights/outlook" aria-label="Article 38 min Global Outlook Dec 2026"><h3>Outlook</h3></a></div>
    <div><form id="views-exposed-form-content-blocks-block-1">{boxes}</form>{links}</div>"""


def test_man_reads_only_the_block_showing_the_systematic_filter():
    cards = [
        ("/insights/beyond-stock-selection", "Article 11 min Oct 2026 Beyond Stock Selection", "Beyond Stock Selection"),
        ("/insights/views-from-the-floor-2026-1-Dec", "Article 7 min Views From the Floor Dec 2026 X", "Commodities?"),
        ("/insights/podcast", "Article 30 min Nov 2026", "A Podcast about Trend"),
    ]
    rows = quant._man(man_page({*quant.MAN_TOPICS, "1484"}, cards).encode())
    assert rows == [{"title": "Beyond Stock Selection", "url": "https://www.man.com/insights/beyond-stock-selection",
                     "authors": "", "issued": "2026-10"}]
    assert "format%5B1484%5D=1484" in quant.MAN_URL and "1540" not in quant.MAN_URL
    with pytest.raises(ValueError):  # the page no longer shows our filter as applied
        quant._man(man_page({"field_flexible_topics:1482", "1484"}, cards).encode())


def test_aqr_white_papers_use_the_listing_parser():
    html = """<div class="search-list__item"><h2><a href="/Insights/Research/White-Papers/Academic-Alpha">Academic Alpha</a></h2>
      <div class="article__date">August 19, 2026</div>
      <div class="article__author"><a>Thomas Maloney</a><a>Tobias J. Moskowitz</a></div></div>
    <div class="search-list__item"><h2><a href="/Insights/Research/Journal-Article/Other">Other</a></h2>
      <div class="article__author"><a>A. Writer</a></div></div>"""
    rows = quant._aqr(html.encode(), quant.AQR_WHITE, category="/white-papers/")
    assert [(r["title"], r["authors"], r["issued"]) for r in rows] == [
        ("Academic Alpha", "Thomas Maloney · Tobias J. Moskowitz", "2026-08-19")]


def test_aqr_alternative_thinking_uses_its_own_category_and_report_pdf():
    html = """<div class="search-list-v2__item"><h2>
      <a href="/Insights/Research/Alternative-Thinking/Inflation-Redux">Inflation Redux?</a></h2>
      <p class="article__date">September 15, 2026<span class="article__author">
      <a>Portfolio Solutions Group</a></span></p></div>
      <div class="search-list-v2__item"><h2><a href="/Insights/Research/White-Papers/Other">Other</a></h2>
      <span class="article__author"><a>A. Writer</a></span></div>"""
    source = quant.SOURCES["aqr-alternative-thinking"]
    rows = source.read(Pages({source.listing: html}))
    row, = rows
    assert row["title"] == "Inflation Redux?" and row["issued"] == "2026-09-15"
    page = """<a href="/-/media/AQR/Documents/Global-Footer/Legal.pdf">Legal</a>
      <a href="/-/media/AQR/Documents/Alternative-Thinking/Inflation-Redux.pdf?sc_lang=en">Original</a>"""
    paper = source.detail(row, Pages({row["url"]: page}))
    assert paper["pdf"].endswith("/Alternative-Thinking/Inflation-Redux.pdf?sc_lang=en")
    assert source.detail(row, Pages({row["url"]: page.replace("Alternative-Thinking", "Global-Footer")})) is None


def test_aqr_working_paper_also_uses_the_listings_research_summary():
    html = """<div class="search-list-v2__item"><h2>
      <a href="/Insights/Research/Working-Paper/How-Global">How Global is Predictability?</a></h2>
      <span class="article__author"><a>A. Researcher</a></span>
      <p class="article__summary">A common asset pricing model predicts stock returns.</p></div>"""
    rows = quant._aqr(html.encode(), quant.AQR_WORKING, working=True)
    assert [r["title"] for r in rows] == ["How Global is Predictability?"]


def test_man_detail_keeps_names_without_rating_badges():
    url = "https://www.man.com/insights/beyond-stock-selection"
    page = """<main><div id="article-authors">
      <a><span class="fw-600">Mickael Nouvellon <span class="manager-rating">| <img alt="AAA"></span></span></a>
      <a><span class="fw-600">Dawei Zhou</span></a></div><figure></figure>
      <a aria-label="Open article as PDF" href="/documents/download/x.pdf?type=view"></a></main>"""
    paper = quant.article_paper({"url": url, "title": "T"}, Pages({url: page}), man=True)
    assert paper["authors"] == "Mickael Nouvellon · Dawei Zhou" and paper["pdf"].endswith("x.pdf?type=view")


def test_bridgewater_aia_feed_and_named_page():
    feed = b"""<rss><channel><item><title>Noisy Data Breaks RLVR</title>
      <link>https://www.bridgewater.com/aia-labs/noisy-data-breaks-rlvr</link>
      <pubDate>Mon, 03 Aug 2026 13:20:47 GMT</pubDate></item>
      <item><title>Elsewhere</title><link>https://example.org/x</link></item></channel></rss>"""
    rows = quant._rss_items(feed, "www.bridgewater.com", "AIA")
    assert [(r["title"], r["issued"]) for r in rows] == [("Noisy Data Breaks RLVR", "2026-08-03")]
    url = rows[0]["url"]
    page = """<meta property="article:author" content=""><script type="application/ld+json">
      {"@type": "Article", "headline": "Noisy Data Breaks RLVR",
       "author": [{"@type": "Person", "name": "Daniel Kang"}, {"@type": "Person", "name": "Yuxuan Zhu"}]}</script>"""
    assert quant.named_page(rows[0], Pages({url: page}))["authors"] == "Daniel Kang · Yuxuan Zhu"
    assert quant.named_page(rows[0], Pages({url: "<h1>Noisy Data Breaks RLVR</h1>"})) is None


def test_bridgewater_ai_topic_uses_written_research_from_the_topic_page():
    url = "https://www.bridgewater.com/research-and-insights/the-macro-implications-of-the-ai-capex-boom"
    source = quant.SOURCES["bridgewater-ai-research"]
    page = f"""<main><div class="PromoC-text">
      <div class="PromoC-title"><a href="{url}">The Macro Implications of the AI Capex Boom</a></div>
      <div class="PromoC-date">January 7, 2026</div>
    </div></main>"""
    row, = source.read(Pages({source.listing: page}))
    assert row["url"] == url
    report = """<meta name="author" content="Greg Jensen"/><main>
      <div class="ArticlePage-pdfDownload"><a href="/_document/the-macro-implications?id=1">Download PDF</a></div>
    </main>"""
    paper = source.detail(row, Pages({url: report}))
    assert paper["authors"] == "Greg Jensen" and paper["issued"] == "2026-01-07"
    assert paper["pdf"].endswith("/_document/the-macro-implications?id=1")
    assert source.detail(row, Pages({url: report.replace("ArticlePage-pdfDownload", "ArticlePage-video")})) is None


def test_deshaw_keeps_market_insights_and_briefings_with_own_pages():
    articles = [
        {"type": "Market Insights", "linkText": "The Elephant", "text": ": America&rsquo;s Weight",
         "linkUrl": "/library/elephant-in-the-market", "video": False},
        {"type": "Market Briefing", "linkText": "Tunnel Vision", "text": "", "linkUrl": "/library/tunnel-vision"},
        {"type": "Market Insights", "linkText": "Floor It", "text": "", "linkUrl": "/assets/articles/DESCO_Floor_It.pdf"},
        {"type": "Quansight Labs", "linkText": "Pyflyby", "text": "", "linkUrl": "/library/pyflyby"},
        {"type": "Video Presentation", "linkText": "A Conversation", "text": "", "linkUrl": "/library/conversation"},
    ]
    data = {"props": {"pageProps": {"articles": articles}}}
    page = f'<script id="__NEXT_DATA__" type="application/json">{json.dumps(data)}</script>'
    rows = quant._deshaw(page.encode())
    assert [(r["title"], r["url"]) for r in rows] == [
        ("The Elephant: America’s Weight", "https://www.deshaw.com/library/elephant-in-the-market"),
        ("Tunnel Vision", "https://www.deshaw.com/library/tunnel-vision")]
    with pytest.raises(ValueError):
        quant._deshaw(b"<html><body>No data</body></html>")
    item = """<meta property="article:published_time" content="2026-11-10"><h1>The Elephant in the Market</h1>
      <a href="/assets/articles/DESCO_The_Elephant_in_the_Market_20261110.pdf">PDF</a>
      <a href="/assets/important-disclosure/Terms.pdf">Terms</a>"""
    paper = quant.deshaw_paper(rows[0], Pages({rows[0]["url"]: item}))
    assert paper["issued"] == "2026-11-10" and paper["authors"] == ""
    assert paper["pdf"].endswith("/assets/articles/DESCO_The_Elephant_in_the_Market_20261110.pdf")


def flight(*objects):
    payload = json.dumps(["$", "div", None, {"items": list(objects)}])
    half = len(payload) // 2  # objects may be split across stream chunks
    return "".join(f"<script>self.__next_f.push([1,{json.dumps(part)}])</script>"
                   for part in (payload[:half], payload[half:]))


def ra_item(title, kind, path, tags=(), outlets=()):
    return {"documentId": path, "title": title, "authors": ["Rob Arnott", "Lillian Wu"], "tags": list(tags),
            "published_date": "2026-05-07T00:00:00.000Z", "content_types": [kind],
            "journal_outlets": list(outlets), "relative_page_path": path}


def test_research_affiliates_keeps_journal_papers_and_investment_articles():
    page = flight(
        ra_item("The Active Side of Indexing", "Journal Papers", "/insights/journal-papers/indexing", outlets=["FAJ"]),
        ra_item("Why Value, Quality, and Momentum Belong Together", "Articles", "/insights/publications/articles/vqm"),
        ra_item("Reading Between the Lines", "Articles", "/insights/publications/articles/nlp",
                tags=["AI & Machine Learning"]),
        ra_item("When Will AI Be Profitable?", "Articles", "/insights/publications/articles/ai"),
        ra_item("Interview with Rob Arnott", "Journal Papers", "/insights/journal-papers/interview"),
        ra_item("Smart Beta Explained", "RA Videos", "/insights/videos/smart-beta"),
    )
    rows = quant._research_affiliates(page.encode())
    assert [r["title"] for r in rows] == [
        "The Active Side of Indexing", "Why Value, Quality, and Momentum Belong Together", "Reading Between the Lines"]
    assert rows[0]["url"] == "https://www.syzygyassetmanagement.com/insights/journal-papers/indexing"
    assert (rows[0]["authors"], rows[0]["issued"], rows[0]["venue"]) == ("Rob Arnott · Lillian Wu", "2026-05-07", "FAJ")
    with pytest.raises(ValueError):
        quant._research_affiliates(b"<html>moved</html>")
    item = '<a href="https://media.syzygyassetmanagement.com/1117_nlp.pdf">Download</a><a href="/terms.pdf">T</a>'
    paper = quant.research_affiliates_paper(rows[2], Pages({rows[2]["url"]: item}))
    assert paper["pdf"] == "https://media.syzygyassetmanagement.com/1117_nlp.pdf"


def test_robeco_theme_cards_and_signed_research():
    html = """<li><div class="card"><div class="text">03-02-2026 · Research
      <a class="link stretched" href="/en-int/insights/2026/02/3d-investing">3D investing</a></div></div></li>"""
    rows = quant._robeco(html.encode())
    assert rows == [{"title": "3D investing", "url": "https://www.robeco.com/en-int/insights/2026/02/3d-investing",
                     "authors": "", "issued": "2026-02-03"}]
    with pytest.raises(ValueError):
        quant._robeco(b"<main>No cards</main>")
    item = """<div class="authors"><div data-testid="person-insight-list-item">
      <button class="btn title">Matthias Hanauer</button><span>Researcher</span></div></div>
      <a href="https://papers.ssrn.com/sol3/papers.cfm?abstract_id=5031755">SSRN</a>"""
    paper = quant.robeco_paper(rows[0], Pages({rows[0]["url"]: item}))
    assert paper["authors"] == "Matthias Hanauer" and "abstract_id=5031755" in paper["original"]
    assert quant.robeco_paper(rows[0], Pages({rows[0]["url"]: "<main>Unsigned</main>"})) is None


def test_robeco_quant_insights_ignores_carousels_and_requires_research():
    slug = "beyond-the-ai-giants"
    url = quant.ROBECO_SITE + "/en-int/insights/2026/11/" + slug
    source = quant.SOURCES["robeco-quant-insights"]
    card = f"""<div class="card"><p><time>26-11-2026</time> · Insight</p>
        <a class="stretched" href="{url}">Beyond the AI giants</a></div>"""
    page = f'<div data-testid="insights-list">{card}</div>' + card.replace(slug, "recommended")
    rows = source.read(Pages({source.listing: page}))
    assert [r["url"] for r in rows] == [url]
    original = """<main><div class="authors"><div data-testid="person-insight-list-item">
        <span class="title">Mike Chen</span><p>Head of Next Gen Research</p></div></div>
        <div data-testid="block-insights-image"><h4>Figure 1 | Analyst coverage</h4></div></main>"""
    assert source.detail(rows[0], Pages({url: original}))["authors"] == "Mike Chen"
    for weaker in (original.replace("Figure 1", "Read more"),
                   original.replace("Head of Next Gen Research", "Product Sales")):
        assert source.detail(rows[0], Pages({url: weaker})) is None


def test_gmo_white_papers_exclude_the_forecast_series_and_read_the_banner():
    from xml.etree import ElementTree

    base = "https://www.gmo.com/americas/research-library/"
    root = ElementTree.fromstring(f"""<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <url><loc>{base}what-can-ai-tell-us-about-central-bank-policy_whitepaper/</loc><lastmod>2026-12-02</lastmod></url>
      <url><loc>{base}7-year-asset-class-forecast-4q-2026_whitepaper/</loc></url>
      <url><loc>{base}gmo-7-year-forecast_gmo7yearassetclassforecast/</loc></url>
      <url><loc>{base}quarterly-letter_gmoquarterlyletter/</loc></url></urlset>""")
    rows = quant._gmo(root)
    assert [r["url"] for r in rows] == [base + "what-can-ai-tell-us-about-central-bank-policy_whitepaper/"]
    assert rows[0]["issued"] == ""  # lastmod is an edit time, the page gives the date
    page = """<main><div id="article-metadata"><p class="article-banner__caption">White Papers | December 02, 2026</p>
      <h1 class="article-banner__title">What Can AI Tell Us About Central Bank Policy?</h1>
      <p class="banner-subtitle">By Martin Emery</p></div>
      <a href="/globalassets/articles/white-paper/2026/gmo_what-can-ai_11-26.pdf">Download</a></main>"""
    paper = quant.gmo_paper(rows[0], Pages({rows[0]["url"]: page}))
    assert (paper["title"], paper["authors"], paper["issued"]) == (
        "What Can AI Tell Us About Central Bank Policy?", "Martin Emery", "2026-12-02")
    assert paper["pdf"].endswith("/globalassets/articles/white-paper/2026/gmo_what-can-ai_11-26.pdf")
    video = page.replace("White Papers |", "Video |")
    assert quant.gmo_paper(rows[0], Pages({rows[0]["url"]: video})) is None
    with pytest.raises(ValueError):
        quant.gmo_paper(rows[0], Pages({rows[0]["url"]: "<main>Maintenance</main>"}))


def test_graham_quant_posts_skip_reading_lists_and_take_the_article_byline():
    feed = b"""<rss><channel>
      <item><title>Decision Making Under Uncertainty</title>
        <link>https://www.grahamcapital.com/quant-post/decision-making-under-uncertainty/</link>
        <pubDate>Thu, 13 Feb 2025 15:49:18 +0000</pubDate></item>
      <item><title>2026 Summer Reading List</title>
        <link>https://www.grahamcapital.com/quant-post/2026-summer-reading-list/</link></item></channel></rss>"""
    rows = quant._graham(feed)
    assert [(r["title"], r["issued"]) for r in rows] == [("Decision Making Under Uncertainty", "2025-02-13")]
    page = """<h1>Decision Making Under Uncertainty</h1>
      <div class="post-authors"><div class="post-author"><span class="fn">Thomas Feng, Head of Research</span></div></div>
      <a href="/wp-content/uploads/2025/02/Decision.pdf">PDF</a>
      <aside><div class="post-authors"><div class="post-author"><span class="fn">Other Writer, Analyst</span></div></div></aside>"""
    paper = quant.graham_paper(rows[0], Pages({rows[0]["url"]: page}))
    assert paper["authors"] == "Thomas Feng"
    assert paper["pdf"] == "https://www.grahamcapital.com/wp-content/uploads/2025/02/Decision.pdf"
    assert quant.graham_paper(rows[0], Pages({rows[0]["url"]: "<h1>Untitled</h1>"})) is None


def ftse_result(title, author="Tom Chan, Matt Monach & Sergiy Lesyk", topics="Equities|Quant Research", **extra):
    return {"title": title, "author": author, "topics": topics, "isGated": False,
            "path": "https://www.lseg.com/en/ftse-russell/research/" + title.lower().replace(" ", "-"),
            "publishedDate": "2026-11-09T00:00:00.000Z", **extra}


def test_ftse_russell_keeps_signed_index_and_factor_research_only():
    data = {"searchResults": [
        ftse_result("Quality still works"),
        ftse_result("Russell 2000 Index Quarterly Chartbook"),
        ftse_result("Emerging Asia government bonds monthly"),
        ftse_result("Why WMR FX Benchmarks matter for global index returns"),
        ftse_result("FTSE GDP-Adjusted World Government Bond Index"),
        ftse_result("Direct indexing joins the mainstream", author=None),
        ftse_result("Gated factor study", isGated=True),
        ftse_result("Japan governance progress", topics="Governance|ESG"),
    ]}
    rows = quant._ftse(data)
    assert [(r["title"], r["authors"], r["issued"]) for r in rows] == [
        ("Quality still works", "Tom Chan · Matt Monach · Sergiy Lesyk", "2026-11-09")]
    with pytest.raises(ValueError):
        quant._ftse({"results": []})
    pdf = "/content/dam/ftse-russell/en_us/documents/research/quality-still-works.pdf"
    paper = quant.ftse_paper(rows[0], Pages({rows[0]["url"]: f'<a href="{pdf}">Read</a>'}))
    assert paper["pdf"] == "https://www.lseg.com" + pdf


def test_aia_labs_keeps_only_posts_about_markets_and_investing():
    from module import research_library_quant as q

    feed = b"""<rss><channel>
      <item><title>Noisy Data Breaks RLVR</title><link>https://www.bridgewater.com/aia-labs/noisy</link>
        <description>Reinforcement learning with verifiable rewards.</description><pubDate>Mon, 03 Aug 2026 00:00:00 GMT</pubDate></item>
      <item><title>Learning to Replicate Expert Judgment</title><link>https://www.bridgewater.com/aia-labs/judgment</link>
        <description>Models that reason about financial tasks like an investor.</description><pubDate>Mon, 03 Aug 2026 00:00:00 GMT</pubDate></item>
    </channel></rss>"""
    assert [r["title"] for r in q._aia(feed)] == ["Learning to Replicate Expert Judgment"]
