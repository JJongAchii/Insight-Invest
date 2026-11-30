import re

from module.institutions_views import (
    ACCEPTANCE_SAMPLE,
    BASES,
    INPUT_CHARS,
    TOPICS,
    VARIABLES,
    analysis_priority,
    passages,
    select_passages,
)

SPEC_TOPICS = [  # §7.2, in order
    ("us_equities", "미국 주식", ("확대", "중립", "축소")),
    ("dm_ex_us_equities", "미국 외 선진국 주식(유럽·일본)", ("확대", "중립", "축소")),
    ("em_equities", "신흥국 주식(한국 포함)", ("확대", "중립", "축소")),
    ("us_10y", "미국 장기금리(10년)", ("상승", "횡보", "하락")),
    ("fed_policy", "연준 정책", ("인하 지속", "동결", "인상 쪽")),
    ("inflation", "인플레이션", ("상방 위험", "안정", "하방")),
    ("us_economy", "미국 경기", ("견조", "둔화", "침체 위험")),
    ("usd", "달러", ("강세", "중립", "약세")),
    ("credit", "크레딧", ("확대", "중립", "축소")),
    ("gold", "금", ("강세", "중립", "약세")),
    ("oil", "원유", ("강세", "중립", "약세")),
    ("ai_cycle", "AI 투자 사이클", ("지속", "불확실", "조정 위험")),
    ("china_economy", "중국 경제", ("개선", "정체", "악화")),
    ("alternatives", "대체투자·사모", ("확대", "중립", "축소")),
]
UNITS = {"index", "usd", "pct", "krw", "jpy", "usd_per_bbl", "usd_per_oz"}


def test_topics_and_variables_follow_the_spec():
    assert [(t.id, t.name_ko, t.stances) for t in TOPICS] == SPEC_TOPICS
    ids = [v.id for v in VARIABLES]
    assert len(ids) == len(set(ids)) == 18  # §7.3 ④ v1
    assert ids[:3] == ["sp500_level", "sp500_eps", "us_real_gdp"]
    assert all(v.units and set(v.units) <= UNITS and v.name_ko for v in VARIABLES)
    assert BASES == ("year_end", "annual_average", "q4_over_q4", "next_12_months", "unclear")
    assert INPUT_CHARS == {"flagship": 48_000, "standard": 24_000, "low": 12_000}


def test_sentences_keep_their_page_and_text_verbatim():
    pages = [
        "Real rates remain   restrictive.  Credit spreads are tight across the curve.",
        "We prefer quality credit over high yield. Equities in the U.S. look fully valued.",
    ]

    numbered = passages(pages)

    assert [p.id for p in numbered] == list(range(len(numbered)))
    assert [p.page for p in numbered] == [1, 1, 2, 2]
    assert numbered[0].text == "Real rates remain restrictive."
    assert numbered[3].text == "Equities in the U.S. look fully valued."  # no cut after "U.S."
    for p in numbered:
        assert p.text in " ".join(pages[p.page - 1].split())
        assert p.citable


def test_fragments_and_broken_numbers_are_not_citable():
    numbered = passages(
        [
            "Short one. The yield rose to 4 .25 percent after the meeting in December. "
            "Growth stayed solid across every region this year and the year before"
        ]
    )

    by_text = {p.text: p for p in numbered}
    assert by_text["Short one."].citable is False  # under 15 characters
    assert not any(p.citable for p in numbered if "4 .25" in p.text)  # kerning-split number
    tail = numbered[-1]
    assert tail.text.endswith("the year before") and tail.citable is False  # unfinished tail


def test_a_short_document_is_read_in_full():
    numbered = passages(["Real rates remain restrictive.", "We prefer quality credit."])

    chosen, scope = select_passages(numbered, 1_000)

    assert chosen == numbered
    assert scope == {
        "scope": "full",
        "source_chars": sum(len(p.text) for p in numbered),
        "analyzed_chars": sum(len(p.text) for p in numbered),
        "pages": [1, 2],
    }


def test_a_long_document_is_cut_to_its_head_and_cue_sentences():
    filler = [
        f"Paragraph {n} discusses the market backdrop in some detail for readers."
        for n in range(200)
    ]
    cue = "We expect the S&P 500 to end 2027 at 7,400."
    numbered = passages([" ".join(filler[:100]), " ".join(filler[100:]) + " " + cue])

    chosen, scope = select_passages(numbered, 6_000)

    texts = [p.text for p in chosen]
    assert scope["scope"] == "excerpt"
    assert cue in texts
    assert scope["analyzed_chars"] == sum(map(len, texts)) <= 6_000
    assert scope["source_chars"] == sum(len(p.text) for p in numbered)
    assert [p.id for p in chosen] == sorted(p.id for p in chosen)
    assert chosen[0].id == 0 and scope["pages"] == [1, 2]


def test_priority_comes_from_the_record_or_the_house_view():
    assert analysis_priority({"priority": "low", "house_view": True}) == "low"
    assert analysis_priority({"priority": None, "house_view": True}) == "flagship"
    assert analysis_priority({"house_view": False}) == "standard"
    assert analysis_priority({"priority": "urgent", "house_view": False}) == "standard"


def test_acceptance_sample_is_twenty_distinct_documents():
    assert len(ACCEPTANCE_SAMPLE) == len(set(ACCEPTANCE_SAMPLE)) == 20
    assert all(re.fullmatch(r"[0-9a-f]{64}", doc_id) for doc_id in ACCEPTANCE_SAMPLE)


def test_every_topic_defines_its_scope_and_what_each_stance_means():
    for topic in TOPICS:
        assert topic.scope and topic.scope == topic.scope.strip(), topic.id
        assert len(topic.meanings) == 3 and all(topic.meanings), topic.id
    meanings = {t.id: t.meanings for t in TOPICS}
    scopes = {t.id: t.scope for t in TOPICS}
    # Acceptance v1: easing inflation was read as '안정'; commodities as alternatives.
    assert "falling" in meanings["inflation"][2] and "steady" in meanings["inflation"][1]
    assert "not commodities" in scopes["alternatives"]
