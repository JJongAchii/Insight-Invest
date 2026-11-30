"""Vocabulary, numbered sentences and excerpts for institutional view extraction (ADR-0040).

Pure functions. The model chooses evidence by sentence number from `passages`, so every evidence
sentence on screen is the original text verbatim. The sentence rules follow Insight's research
reading notes but live here on purpose: research-radar's behaviour never moves with this tab.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Topic:
    id: str
    name_ko: str
    stances: tuple[str, str, str]
    scope: str  # what the topic covers and what it does not, for the model and its reviewer
    meanings: tuple[str, str, str]  # what each stance means, in the order of `stances`


@dataclass(frozen=True)
class Variable:
    id: str
    name_ko: str
    units: tuple[str, ...]


# §7.2 topic list v1, in order; each topic has its own three stance names. The scope and stance
# meanings are the builder's definitions (§7.2); acceptance v1 showed the names alone were read
# loosely (easing inflation as 안정, commodities as alternatives).
_ALLOCATION = ("favor, overweight or add", "neutral", "underweight, avoid or reduce")
TOPICS: tuple[Topic, ...] = (
    Topic(
        "us_equities",
        "미국 주식",
        ("확대", "중립", "축소"),
        "the US stock market, named as such (US, American, S&P 500) in the sentences or their section",
        _ALLOCATION,
    ),
    Topic(
        "dm_ex_us_equities",
        "미국 외 선진국 주식(유럽·일본)",
        ("확대", "중립", "축소"),
        "European, Japanese and other developed non-US stock markets, not their economies",
        _ALLOCATION,
    ),
    Topic(
        "em_equities",
        "신흥국 주식(한국 포함)",
        ("확대", "중립", "축소"),
        "emerging-market stock markets, Korea included, not EM bonds or currencies",
        _ALLOCATION,
    ),
    Topic(
        "us_10y",
        "미국 장기금리(10년)",
        ("상승", "횡보", "하락"),
        "the direction of US long-term Treasury yields; liking duration for its income is not a call"
        " that yields fall",
        ("yields rise", "yields stay in a range", "yields fall"),
    ),
    Topic(
        "fed_policy",
        "연준 정책",
        ("인하 지속", "동결", "인상 쪽"),
        "the Fed's policy-rate path over the horizon",
        ("further cuts", "on hold", "further hikes or a tightening bias"),
    ),
    Topic(
        "inflation",
        "인플레이션",
        ("상방 위험", "안정", "하방"),
        "the path of inflation, US unless the text names another region",
        (
            "rising, or upside risks dominate",
            "holding steady",
            "falling or easing, toward target included",
        ),
    ),
    Topic(
        "us_economy",
        "미국 경기",
        ("견조", "둔화", "침체 위험"),
        "US growth, jobs and consumers, not earnings, markets or the equity cycle",
        ("solid growth", "slowing growth", "recession risk"),
    ),
    Topic(
        "usd",
        "달러",
        ("강세", "중립", "약세"),
        "the US dollar's direction",
        ("stronger", "neutral or range-bound", "weaker"),
    ),
    Topic(
        "credit",
        "크레딧",
        ("확대", "중립", "축소"),
        "corporate credit as an asset class (investment grade, high yield, loans, private credit),"
        " not the credit quality of a lender's book",
        _ALLOCATION,
    ),
    Topic(
        "gold",
        "금",
        ("강세", "중립", "약세"),
        "the gold price, or holding gold",
        ("expects gold to rise, or favors it", "neutral", "expects gold to fall, or avoids it"),
    ),
    Topic(
        "oil",
        "원유",
        ("강세", "중립", "약세"),
        "the oil price's direction, not energy-driven inflation",
        ("expects oil to rise", "neutral or range-bound", "expects oil to fall"),
    ),
    Topic(
        "ai_cycle",
        "AI 투자 사이클",
        ("지속", "불확실", "조정 위험"),
        "AI capital spending and its payoff, as the speaker judges it",
        ("continues", "uncertain", "at risk of a correction"),
    ),
    Topic(
        "china_economy",
        "중국 경제",
        ("개선", "정체", "악화"),
        "China's growth and economy, not Chinese bonds or markets",
        ("improving", "stagnant", "worsening"),
    ),
    Topic(
        "alternatives",
        "대체투자·사모",
        ("확대", "중립", "축소"),
        "alternatives and private markets as a whole (private equity, real estate, infrastructure,"
        " hedge funds), not commodities or natural resources",
        _ALLOCATION,
    ),
)

# §7.3 ④ forecast variables v1. The basis (year-end, average, ...) is separate from the variable.
VARIABLES: tuple[Variable, ...] = (
    Variable("sp500_level", "S&P 500 지수", ("index",)),
    Variable("sp500_eps", "S&P 500 EPS", ("usd",)),
    Variable("us_real_gdp", "미국 실질 GDP", ("pct",)),
    Variable("us_core_pce", "미국 근원 PCE", ("pct",)),
    Variable("us_cpi", "미국 CPI", ("pct",)),
    Variable("fed_funds_upper", "연방기금금리 상단", ("pct",)),
    Variable("us_10y", "미국 10년 금리", ("pct",)),
    Variable("usdkrw", "원/달러 환율", ("krw",)),
    Variable("dxy", "달러지수", ("index",)),
    Variable("eurusd", "EUR/USD", ("usd",)),
    Variable("usdjpy", "USD/JPY", ("jpy",)),
    Variable("wti", "WTI", ("usd_per_bbl",)),
    Variable("brent", "브렌트유", ("usd_per_bbl",)),
    Variable("gold", "금", ("usd_per_oz",)),
    Variable("kospi", "KOSPI", ("index",)),
    Variable("china_gdp", "중국 GDP", ("pct",)),
    Variable("euro_area_gdp", "유로존 GDP", ("pct",)),
    Variable("us_recession_prob", "미국 경기침체 확률", ("pct",)),
)

BASES = ("year_end", "annual_average", "q4_over_q4", "next_12_months", "unclear")
PRIORITIES = ("flagship", "standard", "low")
# Fields the analysis step sets on a document-list item; the projection carries them across runs
# of the same revision. Kept here so the projection and the analysis step share it without a cycle.
ANALYSIS_FIELDS = (
    "analysis_status",
    "analysis_key",
    "analysis_attempts",
    "analysis_retry_at",
    "analysis_error",
    "analysis_contract",
    "topics",
    "korea",
    "view_count",
    "forecast_count",
)
# §9: about 12k input tokens for flagship documents and 6k for the rest.
INPUT_CHARS = {"flagship": 48_000, "standard": 24_000, "low": 12_000}
HEAD_SHARE = 0.6  # of an excerpt, read from the start; the rest goes to cue sentences
MIN_CITABLE = 15
MAX_CITABLE = 1_200
CUE = re.compile(
    r"forecast|target|expect|outlook|overweight|underweight|neutral|prefer|favor|recession"
    r"|Korea|KOSPI|\bwon\b|\d+(?:\.\d+)?\s?%",
    re.IGNORECASE,
)
# Filled by the acceptance sample (Task 2): analysed first, so a prompt change is re-checked early.
ACCEPTANCE_SAMPLE: tuple[str, ...] = (
    "b9299b7cc99f6373e4bb2a504bdc82006cf7ba6b3cefd1680daa4a20eec4ef27",  # J.P. Morgan · jpm-am-outlook-2027 · house view, 2027 outlook, excerpt
    "0a6bc7c8825b93dcc6726ab8eeb8f070ca2ea474f6b3e62797dc17c3669f3487",  # Franklin Templeton · franklin-global-investment-outlook-2027 · house view, 2027 outlook
    "761f4be3810a57f36b51a0f76695a688b1993dd1658d0bef404f2d75e7a4764b",  # T. Rowe Price · trowe-global-market-outlook-2027 · house view, 2027 outlook, excerpt
    "c58e68d05a76c83dae5eb8413996fbfd7af91e30a802ef9360b35ba8b87908f1",  # Citi · citi-macro-investment-view · house view, excerpt
    "62bd312656b9e99cf392c2fcd68a235daa96b5d5e260ecc1a4a3635c45180bdd",  # Bank of America · bofa-capital-market-outlook · house view
    "fc9dea6024769b84a5003b0783a1051ba437593d97c8b2f112c9f6e2ff6ddce9",  # BlackRock · blackrock-equity-market-outlook · house view
    "9948490cf8e2f416d08acaa81cf112475ade7f0bc5ef2b1c19770d9f8681fb9d",  # BlackRock · blackrock-fixed-income-outlook · house view
    "0f60d8418fcf6142903b16d367dfadc735a48512f9ac84b8e12f09277689c354",  # Wells Fargo · wf-investment-strategy · house view
    "ccc513e7ab7063a4ff9b3a80a2707aa2d9c1ab6c031addda796f4649ebf499ad",  # T. Rowe Price · trowe-gaa-viewpoints · house view, allocation table
    "702a1e2cc422b7ae5b2249dce967e4ace48face65e917b31953a5117b2dbcd94",  # State Street · ssga-weekly-economic-perspectives · weekly economics, forecasts
    "a399c35f1a4a3e9e46d6c696727aabfc31ee64b70dd727aa6c41030c4d506855",  # J.P. Morgan · jpm-am-weekly-market-recap · weekly recap
    "6588d2a306146c1f2165d0c4cbe53d47b9d25067d974bdb8fd007869f709eacc",  # FactSet · factset-earnings-insight · earnings estimates, excerpt
    "a322b3b13e15ff87ee7559e4955942bb6759356322ab32c39f782a34621ccea9",  # Goldman Sachs · gs-insights · article, forecasts
    "088b41ff27e3d9213fda2c356ab20055fffa6805f65baae3a46e59b8cedc1e4b",  # PIMCO · pimco-insights · article
    "d7e3b2cf230c89ebd117a53763e48e82867eca726312fce0cd1df3e85821ae3b",  # Oaktree · oaktree-memos · article, author memo, excerpt
    "761a75b872c3a3a8852876147c5a183fbb709690d441404f1153ae02d54e3048",  # J.P. Morgan · jpm-am-market-insights · article
    "ba50854897a9472922f2ec464e9ec97e33ef7e1a9e6e4af699563afb1d5ddab7",  # Morgan Stanley · ms-thoughts-on-the-market · podcast
    "dae559f6827ef460171198fc19d52d042a81c6a4f80fa89666aff1c21b1c7813",  # Goldman Sachs · gs-exchanges · podcast, 2027 outlook
    "c5fe8be4c8a28bfedbe428ef9c94b4b5a40d436d92f207dfce4c697e6d8ac931",  # BlackRock · blackrock-market-take · podcast
    "048077d3ad69c016cabc2285e5648fa055e0dfe4cb2abf4ace0205f76e88421b",  # Bank of America · bofa-research-unlocked · podcast
)

_SENTENCE_END = re.compile(r"""(?:\.(?!\d)|(?<!\d)\.\d{1,2}|[!?。！？])["'”’)\]]*(?=\s|$)""")
_ABBREVIATION = re.compile(
    r"(?:\b(?:Dr|Mr|Mrs|Ms|Prof|Fig|Eq|No|vs|e\.g|i\.e|et al|Inc|Corp|Co|Ltd|St|approx|est)\."
    r"|\b(?:[A-Za-z]\.){2,}|\b[A-Z]\.)$"
)
_BROKEN_NUMBER = re.compile(r"\d\s+\.\s*\d|\d\.\s+\d")


@dataclass(frozen=True)
class Passage:
    id: int
    page: int  # PDF page, or the part number of an article or episode
    text: str
    citable: bool


def _citable(sentence: str) -> bool:
    return MIN_CITABLE <= len(sentence) <= MAX_CITABLE and not _BROKEN_NUMBER.search(sentence)


def _sentences(page: str) -> list[tuple[str, bool]]:
    """(sentence, finished) pairs of one page, verbatim after whitespace normalisation."""
    text = " ".join(page.split())
    found: list[tuple[str, bool]] = []
    start = 0
    for match in _SENTENCE_END.finditer(text):
        end = match.end()
        # PDF kerning can turn 1.76 into '1 .76' or '1. 76': not a sentence boundary.
        if re.search(r"\d\s*\.$", text[:end]) and re.match(r"\s+\d", text[end:]):
            continue
        if match.group() == "." and _ABBREVIATION.search(text[:end]):
            continue
        if re.search(r"(?:^|:\s)\d+\.$", text[start:end].strip()):
            continue  # a numbered list item such as "1."
        sentence = text[start:end].strip()
        if sentence:
            found.append((sentence, True))
        start = end
    if tail := text[start:].strip():
        found.append((tail, False))  # an unfinished tail is context, never evidence
    return found


def passages(pages: list[str]) -> list[Passage]:
    numbered: list[Passage] = []
    for page_number, page in enumerate(pages, start=1):
        for sentence, finished in _sentences(page):
            numbered.append(
                Passage(
                    id=len(numbered),
                    page=page_number,
                    text=sentence,
                    citable=finished and _citable(sentence),
                )
            )
    return numbered


def select_passages(passages: list[Passage], max_chars: int) -> tuple[list[Passage], dict]:
    """The sentences a model reads: all of them, or the head of the document and then, in
    document order, the cue sentences where views and forecasts usually sit."""
    source = sum(len(p.text) for p in passages)
    if source <= max_chars:
        chosen, scope = list(passages), "full"
    else:
        picked: set[int] = set()
        total = 0
        for p in passages:
            if total + len(p.text) > max_chars * HEAD_SHARE:
                break
            picked.add(p.id)
            total += len(p.text)
        for p in passages:
            if p.id in picked or not p.citable or not CUE.search(p.text):
                continue
            if total + len(p.text) <= max_chars:
                picked.add(p.id)
                total += len(p.text)
        chosen, scope = [p for p in passages if p.id in picked], "excerpt"
    return chosen, {
        "scope": scope,
        "source_chars": source,
        "analyzed_chars": sum(len(p.text) for p in chosen),
        "pages": [chosen[0].page, chosen[-1].page] if chosen else [],
    }


def analysis_priority(item: dict) -> str:
    """The collector's priority when the record carries one; until it does, a house-view series
    counts as flagship (ADR-0040)."""
    priority = item.get("priority")
    if priority in PRIORITIES:
        return priority
    return "flagship" if item.get("house_view") else "standard"
