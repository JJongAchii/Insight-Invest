"""Title vocabulary shared by the library's source rules."""

import re

# Mixed bibliographies include computer vision, watermarking and general NLP. Scope the
# investment question at the title, independently of the authors' employer.
JPM_FINANCE = re.compile(
    r"\b(?:portfolios?|asset pric(?:es?|ing)|market mak(?:ers?|ing)|"
    r"hedg(?:e|es|ing)|invest(?:ing|ment|ments|ors?)|stocks?|equit(?:y|ies)|"
    r"market liquidity|order books?|(?:trade|order|optimal) execution|derivative pric(?:e|ing)|"
    r"trading (?:strategies|agents|networks|via)|volatility|risk premi\w*|"
    r"credit risk|financial markets?|option pric(?:e|ing)|fixed income)\b", re.I,
)
QUANT_METHODS = re.compile(
    r"\b(?:machine learning|deep learning|artificial intelligence|neural networks?|large language models?|"
    r"return predict\w*|factor (?:model\w*|loadings?|investing)|momentum|term structure|"
    r"regimes?|trend following|capital market assumptions|systematic strateg\w*|inflation|"
    r"risk premi\w*|volatility|VIX|asset allocation|portfolio (?:construction|optimization))\b", re.I,
)
NON_PAPERS = re.compile(r"\b(?:interview|podcast|webinar|office hours|over coffee)\b", re.I)
INVESTMENT_RESEARCH = re.compile(
    r"\b(?:asset pric(?:e|es|ing)|financial markets?|financial conditions|macro[- ]?finance|"
    r"risk premi\w*|factor (?:model\w*|loadings?|investing)|"
    r"(?:systematic|efficient|equity|stock|return) factors?|factor (?:timing|replication|zoo)|"
    r"(?:stock|equity|bond|option) returns?|equities|stocks?|stock market|"
    r"volatility|VIX|order flow|order books?|market microstructure|market makers?|"
    r"portfolios?|asset allocation|yield curves?|term spreads?|term structure|"
    r"recessions?|business cycles?|monetary policy|inflation|financial crises|"
    r"market (?:regimes?|liquidity)|hedge funds?|(?:trading|transaction) costs?|"
    r"return predict\w*|investment strateg\w*|momentum|credit risk|"
    r"asset management|algorithmic trading|time[- ]series|alpha|virtue of complexity)\b", re.I,
)
CORRECTION = re.compile(r"^(?:corrigendum|erratum|correction|retraction|editorial board)\b", re.I)


def dashes(text):
    return re.sub(r"[‐-―]", "-", text or "")
