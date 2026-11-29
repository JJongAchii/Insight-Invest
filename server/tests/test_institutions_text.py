import json

import pytest
from institutions_pdf import make_pdf, wrap_in_upload_envelope

from module.institutions_text import PARSER_VERSION, display_title, extract


def test_extracts_pdf_pages_in_order():
    result = extract(make_pdf(["Alpha view", "Beta view"]), fmt="pdf")

    assert result.status == "ok"
    assert len(result.pages) == 2
    assert "Alpha" in result.pages[0]
    assert "Beta" in result.pages[1]
    assert PARSER_VERSION.startswith("pypdf-")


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
