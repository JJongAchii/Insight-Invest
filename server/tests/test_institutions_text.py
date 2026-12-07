import json
import re

import pytest
from institutions_pdf import make_pdf, wrap_in_upload_envelope

from module.institutions_text import (
    PAGE_CHARS,
    display_title,
    extract,
    paginate,
    parser_version,
)


def test_extracts_pdf_pages_in_order():
    result = extract(make_pdf(["Alpha view", "Beta view"]), fmt="pdf")

    assert result.status == "ok"
    assert len(result.pages) == 2
    assert "Alpha" in result.pages[0]
    assert "Beta" in result.pages[1]
    assert parser_version("pdf").startswith("pypdf-")


def test_trims_the_upload_envelope_before_the_pdf_header():
    result = extract(wrap_in_upload_envelope(make_pdf(["Gamma"])), fmt="pdf")

    assert result.status == "ok"
    assert "Gamma" in result.pages[0]


def test_decrypts_an_aes_pdf_with_an_empty_password():
    result = extract(make_pdf(["Delta"], aes_password=""), fmt="pdf")

    assert result.status == "ok"
    assert "Delta" in result.pages[0]


def test_pdf_that_needs_a_real_password_is_encrypted():
    result = extract(make_pdf(["Secret"], aes_password="not-empty"), fmt="pdf")

    assert result.status == "encrypted"
    assert result.pages == ()


def test_pdf_without_text_is_empty_not_ok():
    result = extract(make_pdf([""]), fmt="pdf")

    assert result.status == "empty"
    assert result.pages == ()


def test_broken_pdf_is_failed_with_a_reason():
    result = extract(b"%PDF-1.7\nnot really a pdf", fmt="pdf")

    assert result.status == "failed"
    assert result.error != ""


def test_page_cap():
    result = extract(make_pdf(["one", "two", "three"]), fmt="pdf", max_pages=2)

    assert len(result.pages) == 2


def test_institutional_pdfs_have_no_page_cap():
    result = extract(make_pdf([f"page {n}" for n in range(301)]), fmt="pdf")

    assert result.status == "ok"
    assert len(result.pages) == 301 and result.source_pages == 301


def test_a_pdf_that_runs_out_of_time_fails_with_its_reason():
    left = iter([5.0, 5.0, 0.0])

    result = extract(
        make_pdf(["one", "two", "three", "four", "five"]),
        fmt="pdf",
        seconds_left=lambda: next(left),
    )

    assert result.status == "failed"
    assert result.error == "ran out of time after 2 of 5 pages"
    assert result.source_pages == 5


def test_csv_and_json_get_a_preview_page():
    csv = "\n".join(f"2026-11-{i % 28 + 1:02d},{i}" for i in range(300)).encode()
    csv_result = extract(b"\xef\xbb\xbfDate,Value\n" + csv, fmt="csv")
    assert csv_result.status == "ok"
    assert len(csv_result.pages) == 1
    assert csv_result.pages[0].splitlines()[0] == "Date,Value"
    assert len(csv_result.pages[0].splitlines()) == 200

    payload = {"rows": [{"n": i, "label": "x" * 50} for i in range(5000)]}
    json_result = extract(json.dumps(payload).encode(), fmt="json")
    assert json_result.status == "ok"
    assert len(json_result.pages) == 1
    assert json_result.pages[0].startswith('{\n  "rows"')
    assert len(json_result.pages[0]) == 100_000


def test_unknown_format_is_unsupported():
    assert extract(b"ID3...", fmt="mp3").status == "unsupported"


def test_title_from_pdf_metadata():
    result = extract(make_pdf(["x"], title="Q4 2026 Equity Market Outlook"), fmt="pdf")

    assert result.title_meta == "Q4 2026 Equity Market Outlook"


@pytest.mark.parametrize(
    "title_meta",
    [
        "Q4 2026 Equity Market Outlook",
        "The Short and Long | CIO Bulletin | November 24, 2026",
        "2027 Global Market Outlook: The great scramble for capital",
        "Market analysis | November 23, 2026",
    ],
)
def test_display_title_keeps_publisher_titles(title_meta):
    title, source = display_title(
        title_meta, series_title="Series", firm="J.P. Morgan", division="Asset Management"
    )

    assert (title, source) == (title_meta, "pdf_metadata")


@pytest.mark.parametrize(
    "title_meta",
    [
        "",
        "Notebook",
        "Microsoft PowerPoint - Forecasts for Review_10-31-26.pptx",
        "Default title slide layout for 2-line title – 45 pt",
        "J.P. Morgan Asset Management",
    ],
)
def test_display_title_drops_tool_names_and_firm_names(title_meta):
    title, source = display_title(
        title_meta,
        series_title="Guide to the Markets",
        firm="J.P. Morgan",
        division="Asset Management",
    )

    assert (title, source) == ("Guide to the Markets", "series")


def test_one_unreadable_page_keeps_the_other_pages(monkeypatch):
    from pypdf import PageObject

    original = PageObject.extract_text

    def flaky(self, *args, **kwargs):
        text = original(self, *args, **kwargs)
        if "Broken" in text:
            raise ValueError("bad content stream")
        return text

    monkeypatch.setattr(PageObject, "extract_text", flaky)

    result = extract(make_pdf(["Alpha", "Broken", "Gamma"]), fmt="pdf")

    assert result.status == "ok"
    assert result.pages[0].startswith("Alpha") and result.pages[2].startswith("Gamma")
    assert result.pages[1] == ""
    assert "1 page" in result.error


def test_csv_preview_is_capped_in_characters_too():
    result = extract(("x" * 300_000).encode(), fmt="csv")

    assert result.status == "ok"
    assert len(result.pages[0]) == 100_000


ARTICLE = [
    "Real policy rates remain well above most estimates of neutral, and the gap has widened "
    "since the summer as inflation expectations eased faster than the policy rate itself.",
    "Credit spreads tell the same story: investment-grade spreads sit near their tightest "
    "levels of the cycle while default rates in leveraged loans keep drifting higher.",
    "We therefore keep a modest overweight in duration and prefer quality credit, adding "
    "to equities only on drawdowns of more than five percent from current levels.",
]


def _page(body: str) -> bytes:
    return f"""<!DOCTYPE html><html><head><title>Rates note</title></head><body>
<nav><a href="/">Home</a> <a href="/insights">Insights</a> Subscribe to our newsletter</nav>
<div class="cookie-banner">We use cookies to improve your experience. Accept all cookies</div>
<script>alert(1)</script>
{body}
<footer>Copyright 2026 Example Asset Management. All rights reserved. Privacy policy</footer>
</body></html>""".encode()


def test_html_article_text_without_navigation_or_scripts():
    article = (
        "<article><h1>Rates are still restrictive</h1>"
        + "".join(f"<p>{paragraph}</p>" for paragraph in ARTICLE)
        + "</article>"
    )

    result = extract(_page(article), fmt="html")

    assert result.status == "ok"
    text = "\n".join(result.pages)
    for paragraph in ARTICLE:
        assert paragraph in text
    for noise in ("Accept all cookies", "All rights reserved", "Subscribe to our newsletter"):
        assert noise not in text
    assert "alert(1)" not in text and "<" not in text
    assert result.source_pages == len(result.pages)
    assert parser_version("html") == "trafilatura-2.0.0+1"


def test_html_page_without_article_text_is_empty():
    shell = b'<!DOCTYPE html><html><body><div id="root"></div><script src="app.js"></script></body></html>'

    assert extract(shell, fmt="html").status == "empty"


def test_html_body_wrapped_in_a_span_is_kept():
    # HubSpot blogs wrap the post body in a span whose class names a "meta_field". trafilatura
    # prunes "meta" classes and recovers the body from an unpruned copy; precision mode prunes
    # that copy too, and once the disclaimer alone is long enough it kept only the disclaimer
    # (production FactSet pages)
    body = "".join(f"<p>{paragraph}</p>" for paragraph in ARTICLE)
    page = (
        '<!DOCTYPE html><html><head><title>Rates note</title></head><body><div class="post">'
        "<h1>Rates are still restrictive</h1>"
        '<span id="hs_cos_wrapper_post_body" class="hs_cos_wrapper hs_cos_wrapper_meta_field '
        f'hs_cos_wrapper_type_rich_text">{body}</span>'
        '<div class="disclaimer"><p>This blog post is for informational purposes only. The '
        "information contained in this blog post is not legal, tax, or investment advice.</p>"
        "</div></div></body></html>"
    ).encode()

    result = extract(page, fmt="html")

    assert result.status == "ok"
    text = "\n".join(result.pages)
    for paragraph in ARTICLE:
        assert paragraph in text


def test_html_text_is_the_same_on_every_extraction():
    # trafilatura's deduplicate keeps one cache for the whole process, so a warm poller that
    # read the same page again lost paragraphs it had already seen
    paragraphs = [
        "Earnings revisions for small caps turned positive in October for the first time in "
        "two years, led by industrials and regional banks rather than technology.",
        "Small-cap valuations remain near a twenty-year discount to large caps even after the "
        "rally, which leaves room for further gains if rates keep easing next year.",
    ]
    page = _page(
        "<article><h1>Small caps are waking up</h1>"
        + "".join(f"<p>{paragraph}</p>" for paragraph in paragraphs)
        + "</article>"
    )

    first = extract(page, fmt="html")

    assert first.status == "ok"
    for _ in range(5):
        assert extract(page, fmt="html").pages == first.pages


def test_long_text_is_paged_at_paragraph_and_sentence_boundaries():
    words = [f"w{n:04d}" for n in range(1800)]
    paragraphs = [" ".join(words[i : i + 60]) + "." for i in range(0, 1200, 60)]
    long_paragraph = " ".join(f"{word}." for word in words[1200:])  # one paragraph of sentences
    text = "\n\n".join([*paragraphs, long_paragraph])

    pages = paginate(text)

    assert len(pages) > 1
    assert all(len(page) <= PAGE_CHARS for page in pages)
    assert [w for page in pages for w in re.findall(r"w\d{4}", page)] == words  # no word cut
    assert "".join("".join(pages).split()) == "".join(text.split())


def _episode(summary: str, media_url: str = "https://cdn.example.com/ep-1.mp3") -> bytes:
    return json.dumps(
        {
            "schema_version": 1,
            "title": "Giving Thanks After a Bumpy Year in Markets",
            "url": "",
            "published_at": "2026-11-27T15:00:00+00:00",
            "media_url": media_url,
            "media_type": "audio/mpeg",
            "summary": summary,
        }
    ).encode()


def test_podcast_metadata_becomes_pages_and_audio():
    summary = " ".join(f"Sentence number {n} talks about the outlook." for n in range(140))

    result = extract(_episode(summary), fmt="podcast")

    assert result.status == "ok"
    assert len(result.pages) == 2 and len(summary) > PAGE_CHARS
    assert result.media_url == "https://cdn.example.com/ep-1.mp3"
    assert result.media_type == "audio/mpeg"
    assert result.source_pages == 2


def test_podcast_without_notes_is_empty_but_keeps_audio():
    result = extract(_episode(""), fmt="podcast")

    assert result.status == "empty"
    assert result.media_url == "https://cdn.example.com/ep-1.mp3"
    assert extract(b"not json", fmt="podcast").status == "failed"


@pytest.mark.parametrize(
    "media_url", ["javascript:alert(1)", "data:audio/mpeg;base64,AAAA", "//cdn.example.com/a.mp3"]
)
def test_podcast_audio_must_be_a_web_address(media_url):
    # the address comes from someone else's feed and ends up in the page's audio player
    result = extract(_episode("Notes.", media_url=media_url), fmt="podcast")

    assert result.status == "ok"
    assert (result.media_url, result.media_type) == ("", "")


def test_pdf_reports_its_own_page_count_when_cut():
    result = extract(make_pdf(["a1", "b2", "c3", "d4", "e5"]), fmt="pdf", max_pages=2)

    assert (len(result.pages), result.source_pages) == (2, 5)


def test_parser_versions_per_format():
    assert parser_version("pdf") == "pypdf-6.18.0+1"  # PDF text already extracted stays
    assert parser_version("podcast") == "podcast+1"
    assert parser_version("xlsx") == "none"
