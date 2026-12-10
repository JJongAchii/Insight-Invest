"""KR 종목 유니버스 규칙 — 스팩 판정을 한 곳에서 한다.

스팩은 공모가(청산가치) 부근에 묶여 있어 52주 신고가 근접·연속 순매수 같은 신호와
순위를 구조적으로 오염시킨다. KRX 스팩은 종목명에 반드시 '스팩'이 들어간다.
합병하면 같은 티커로 사명만 바뀌므로, 과거 날짜를 세는 곳은 '그 시점에 스팩'
(spac_panel)으로, 오늘 스냅샷은 현재 이름(is_spac)으로 거른다.
"""

import pandas as pd

SPAC_MARK = "스팩"


def is_spac(names: pd.Series) -> pd.Series:
    """종목명에 '스팩'이 들어가면 True. 결측·문자열 아닌 값은 False, index는 그대로."""
    return names.astype(str).str.contains(SPAC_MARK, regex=False, na=False).astype(bool)


def spac_panel(sector_df: pd.DataFrame, index: pd.Index, columns: pd.Index) -> pd.DataFrame:
    """일자×종목 '그 날 스팩이었나' bool 패널.

    sector_df는 load_krx_sector() 형태의 [date, ticker, name] 월초 스냅샷이다. 스냅샷을
    피벗해 index(가격 패널의 거래일)·columns에 맞춘 뒤 앞값으로 채운다 — 각 거래일은
    그 이전 가장 최근 스냅샷의 이름을 따른다. index에 없는 날짜의 스냅샷은 채우기 전에
    버려지므로, 첫 스냅샷 전의 날짜와 스냅샷에 없는 종목은 False다.
    """
    # float로 피벗해야 NaN 섞인 bool이 object dtype이 되며 내는 FutureWarning이 없다
    flags = sector_df[["date", "ticker"]].assign(
        is_spac=is_spac(sector_df["name"]).astype("float64")
    )
    return (
        flags.pivot_table(index="date", columns="ticker", values="is_spac", aggfunc="last")
        .reindex(index=index, columns=columns)
        .ffill()
        .fillna(0.0)
        .astype(bool)
    )
