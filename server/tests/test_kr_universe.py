"""스팩 판정 공용 규칙 — 현재 이름(is_spac)과 시점별 패널(spac_panel)."""

import numpy as np
import pandas as pd

from module.kr_universe import is_spac, spac_panel


def test_is_spac_flags_real_shaped_spac_names():
    names = pd.Series(["하나29호스팩", "엔에이치스팩30호", "메리츠제2호스팩", "IBKS제23호스팩"])
    assert is_spac(names).tolist() == [True, True, True, True]


def test_is_spac_leaves_look_alikes_and_missing_names_alone():
    # 스팩을 만든 증권사·금융지주 이름, '스펙' 철자, 결측은 스팩이 아니다
    names = pd.Series(
        ["하나금융지주", "엔에이치투자증권", "메리츠금융지주", "스펙트라", None, np.nan],
        index=[10, 11, 12, 13, 14, 15],
    )
    out = is_spac(names)
    assert out.dtype == bool
    assert out.index.tolist() == [10, 11, 12, 13, 14, 15]
    assert not out.any()


def _sector(rows) -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=["date", "ticker", "name"])
    df["date"] = pd.to_datetime(df["date"])
    df["market"] = "KOSDAQ"
    return df


def test_spac_panel_follows_the_name_of_each_date_after_a_merger():
    # 440790은 3월 스냅샷부터 합병 회사 이름 — 같은 티커라도 그 전 날짜만 스팩이다
    sector = _sector(
        [
            ("2024-01-02", "440790", "하나29호스팩"),
            ("2024-01-02", "005930", "삼성전자"),
            ("2024-02-01", "440790", "하나29호스팩"),
            ("2024-02-01", "005930", "삼성전자"),
            ("2024-02-01", "450050", "엔에이치스팩30호"),  # 2월 신규 상장 스팩
            ("2024-03-04", "440790", "알에프바이오"),
            ("2024-03-04", "005930", "삼성전자"),
            ("2024-03-04", "450050", "엔에이치스팩30호"),
        ]
    )
    index = pd.bdate_range("2023-12-28", "2024-03-29")
    columns = pd.Index(["005930", "440790", "450050", "999999"])

    panel = spac_panel(sector, index, columns)

    assert panel.shape == (len(index), len(columns))
    assert (panel.dtypes == bool).all()
    merged = panel["440790"]
    assert not merged[:"2023-12-29"].any()  # 첫 스냅샷 전 — 이름을 모른다
    assert merged["2024-01-02":"2024-03-01"].all()
    assert not merged["2024-03-04":].any()
    assert not panel["450050"][:"2024-01-31"].any()
    assert panel["450050"]["2024-02-01":].all()
    assert not panel["005930"].any()
    assert not panel["999999"].any()  # 스냅샷에 없는 종목
