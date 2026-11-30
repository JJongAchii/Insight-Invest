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


@dataclass(frozen=True)
class Variable:
    id: str
    name_ko: str
    units: tuple[str, ...]


# §7.2 topic list v1, in order; each topic has its own three stance names.
TOPICS: tuple[Topic, ...] = (
    Topic("us_equities", "미국 주식", ("확대", "중립", "축소")),
    Topic("dm_ex_us_equities", "미국 외 선진국 주식(유럽·일본)", ("확대", "중립", "축소")),
    Topic("em_equities", "신흥국 주식(한국 포함)", ("확대", "중립", "축소")),
    Topic("us_10y", "미국 장기금리(10년)", ("상승", "횡보", "하락")),
    Topic("fed_policy", "연준 정책", ("인하 지속", "동결", "인상 쪽")),
    Topic("inflation", "인플레이션", ("상방 위험", "안정", "하방")),
    Topic("us_economy", "미국 경기", ("견조", "둔화", "침체 위험")),
    Topic("usd", "달러", ("강세", "중립", "약세")),
    Topic("credit", "크레딧", ("확대", "중립", "축소")),
    Topic("gold", "금", ("강세", "중립", "약세")),
    Topic("oil", "원유", ("강세", "중립", "약세")),
    Topic("ai_cycle", "AI 투자 사이클", ("지속", "불확실", "조정 위험")),
    Topic("china_economy", "중국 경제", ("개선", "정체", "악화")),
    Topic("alternatives", "대체투자·사모", ("확대", "중립", "축소")),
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
ACCEPTANCE_SAMPLE: tuple[str, ...] = ()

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
