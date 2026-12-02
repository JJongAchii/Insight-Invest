"""기준 연표: NBER(미국)·국가데이터처(한국) 기준순환일과 공표일.

평가의 정답이자 실시간 음영의 근거다. 발표일(`announced`)이 없는 사건은 실시간 질의에서 빠진다.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal, Optional

import pandas as pd

_DIR = Path(__file__).parent
_FILES = {"US": "nber.csv", "KR": "kr_cycle.csv"}


def load_cycles(region: Literal["US", "KR"]) -> pd.DataFrame:
    """열: event, month(Period M), status, announced(Timestamp/NaT), source. month 순."""
    if region not in _FILES:
        raise ValueError(f"unknown region: {region!r}")
    df = pd.read_csv(_DIR / _FILES[region], dtype=str, keep_default_na=False)
    df["month"] = df["month"].map(lambda s: pd.Period(s, freq="M"))
    df["announced"] = pd.to_datetime(df["announced"].replace("", None))
    return df.sort_values("month", kind="stable").reset_index(drop=True)


def recession_spans(
    region: Literal["US", "KR"], asof: Optional[pd.Timestamp] = None
) -> list[tuple[pd.Period, Optional[pd.Period]]]:
    """정점→저점 침체 구간. asof가 있으면 그 시각까지 발표된 사건만 쓴다.

    정점만 발표된 침체는 (peak, None)이다. 발표일이 빈 사건은 실시간 질의에서 제외한다.
    """
    df = load_cycles(region)
    if asof is not None:
        df = df[df["announced"].notna() & (df["announced"] <= pd.Timestamp(asof))]
    spans: list[tuple[pd.Period, Optional[pd.Period]]] = []
    open_peak: Optional[pd.Period] = None
    for event, month in zip(df["event"], df["month"]):
        if event == "peak":
            if open_peak is not None:
                spans.append((open_peak, None))
            open_peak = month
        elif open_peak is not None:
            spans.append((open_peak, month))
            open_peak = None
    if open_peak is not None:
        spans.append((open_peak, None))
    return spans
