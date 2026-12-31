"""업종 주가를 이익과 PER로 나누는 계산 (설계 2026-12-30-sector-earnings-design.md). 입력은 모두 지어낸 값이다."""

import json
import os
import sys

import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers import insight, overview
from datastore import storage
from module import sector_earnings as se

_SCRIPTS_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "scripts")
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

import build_insights as bi  # noqa: E402

DAYS = pd.bdate_range("2016-01-04", "2026-06-30")
END = DAYS[-1]
YEAR_AGO = DAYS[DAYS <= END - pd.DateOffset(years=1)][-1]


def index(code, name, market="KOSPI", launch="1990-01-03"):
    return {
        "index_code": code,
        "index_name": name,
        "market_group": market,
        "launch_date": pd.Timestamp(launch),
        "n_constituents": 20,
    }


def path(code, then, now, days=DAYS, switch=YEAR_AGO):
    """switch까지는 then=(종가, PER), 그 뒤로는 now=(종가, PER)."""
    rows = [(day, code, *(then if day <= switch else now)) for day in days]
    return pd.DataFrame(rows, columns=["date", "index_code", "close", "per"])


MARKETS = [index("1001", "코스피"), index("2001", "코스닥", "KOSDAQ")]
MARKET_PATHS = [path("1001", (100, 10), (120, 8)), path("2001", (100, 40), (90, 30))]


def report(items, paths):
    return se.build_report(
        pd.DataFrame(MARKETS + items), pd.concat(MARKET_PATHS + paths, ignore_index=True)
    )


def row(rep, code):
    return next(r for r in rep["rows"] if r["code"] == code)


def group(rep, market, horizon="y1"):
    return next(g for g in rep["groups"] if g["market"] == market)["horizons"][horizon]


def test_price_change_is_exactly_the_product_of_the_two_parts():
    rep = report([index("1005", "화학")], [path("1005", (200, 20), (150, 5))])
    h = row(rep, "1005")["horizons"]["y1"]
    assert (h["state"], h["base_date"]) == ("ok", YEAR_AGO.date().isoformat())
    assert h["price_chg"] == pytest.approx(-0.25)
    assert h["per_chg"] == pytest.approx(-0.75)
    assert h["eps_chg"] == pytest.approx(2.0)  # 이익 10 → 30
    assert (1 + h["per_chg"]) * (1 + h["eps_chg"]) == pytest.approx(1 + h["price_chg"])


def test_the_date_is_the_last_day_both_markets_have_a_per():
    late = path("1005", (200, 20), (150, 5))
    paths = [p.copy() for p in MARKET_PATHS]
    paths[1].loc[paths[1].date == END, "per"] = float("nan")
    rep = se.build_report(
        pd.DataFrame(MARKETS + [index("1005", "화학")]), pd.concat(paths + [late])
    )
    assert rep["as_of"] == DAYS[-2].date().isoformat()


@pytest.mark.parametrize("then, now", [((100, 201), (90, 20)), ((100, 20), (90, 201))])
def test_tiny_earnings_are_not_split(then, now):
    rep = report([index("1005", "화학")], [path("1005", then, now)])
    h = row(rep, "1005")["horizons"]["y1"]
    assert (h["state"], h["eps_chg"]) == ("tiny", None)
    assert h["price_chg"] == pytest.approx(-0.1) and h["per_chg"] is not None
    assert group(rep, "KOSPI")["counted"] == 0


def test_two_hundred_itself_is_still_split():
    rep = report([index("1005", "화학")], [path("1005", (100, 200), (90, 20))])
    assert row(rep, "1005")["horizons"]["y1"]["state"] == "ok"


@pytest.mark.parametrize("then, now", [((100, None), (90, 20)), ((100, 20), (90, None))])
def test_no_published_per_keeps_only_the_price(then, now):
    rep = report([index("1005", "화학")], [path("1005", then, now)])
    h = row(rep, "1005")["horizons"]["y1"]
    assert (h["state"], h["per_chg"], h["eps_chg"]) == ("no_per", None, None)
    assert h["price_chg"] == pytest.approx(-0.1)


def test_a_single_missing_day_uses_the_day_before_but_the_last_day_is_never_filled():
    one = path("1005", (200, 20), (150, 5))
    one.loc[one.date == YEAR_AGO, "per"] = float("nan")
    one.loc[one.date == DAYS[DAYS > YEAR_AGO][0], ["close", "per"]] = (200, 20)
    assert row(report([index("1005", "화학")], [one]), "1005")["horizons"]["y1"]["state"] == "ok"
    last = path("1005", (200, 20), (150, 5))
    last.loc[last.date == END, "per"] = float("nan")
    r = row(report([index("1005", "화학")], [last]), "1005")
    assert (r["per"], r["horizons"]["y1"]["state"]) == (None, "no_per")


def test_days_before_launch_are_never_used():
    rep = report(
        [index("1046", "IT 서비스", launch="2026-01-02")], [path("1046", (100, 20), (90, 10))]
    )
    r = row(rep, "1046")
    assert (r["horizons"]["y1"]["state"], r["horizons"]["y1"]["price_chg"]) == ("new", None)
    assert r["horizons"]["m3"]["state"] == "ok"
    assert (r["short"], r["pctile"], r["median"]) == (True, None, None)


def test_overlapping_industries_are_shown_but_not_counted():
    items = [
        index("1027", "제조"),
        index("1021", "금융"),
        index("1024", "증권"),
        index("1025", "보험"),
    ]
    items += [index("2015", "금융", "KOSDAQ"), index("2024", "제조", "KOSDAQ")]
    rep = report(items, [path(i["index_code"], (100, 10), (120, 8)) for i in items])
    assert {r["code"]: r["role"] for r in rep["rows"]} == {
        "1001": "market", "2001": "market", "1027": "aggregate", "2024": "aggregate",
        "1021": "industry", "1024": "part", "1025": "part", "2015": "industry",
    }  # fmt: skip
    assert group(rep, "KOSPI")["counted"] == 1 and group(rep, "KOSDAQ")["counted"] == 1


def test_the_sentence_counts_four_groups_and_names_the_ones_that_diverge():
    items = [index("1005", "음식료·담배"), index("1006", "섬유·의류"), index("1008", "화학"),
             index("1009", "제약"), index("1011", "금속")]  # fmt: skip
    paths = [
        path("1005", (100, 10), (120, 8)),  # 이익 +50%, 주가 +20%
        path("1006", (100, 10), (90, 6)),  # 이익 +50%, 주가 -10%
        path("1008", (100, 10), (80, 4)),  # 이익 +100%, 주가 -20%
        path("1009", (100, 10), (110, 20)),  # 이익 -45%, 주가 +10%
        path("1011", (100, 10), (70, 10)),  # 둘 다 -30%
    ]
    g = group(report(items, paths), "KOSPI")
    assert g["counts"] == {"up_up": 1, "up_down": 2, "down_up": 1, "down_down": 1}
    assert [m["name"] for m in g["up_down"]] == ["화학", "섬유·의류"]  # 이익이 많이 는 순
    assert g["sentence"] == (
        "코스피 업종 5곳 가운데 최근 1년 동안 이익이 늘고 주가도 오른 곳은 1곳, 이익은 늘었는데 주가가 내린 곳은 2곳"
        "(화학, 섬유·의류), 이익이 줄었는데 주가가 오른 곳은 1곳(제약), 이익이 줄고 주가도 내린 곳은 1곳입니다."
    )


def test_the_sentence_says_how_many_could_not_be_split():
    items = [index("1005", "화학"), index("1006", "종이·목재")]
    g = group(
        report(items, [path("1005", (100, 10), (120, 8)), path("1006", (9, None), (8, None))]),
        "KOSPI",
    )
    assert (g["counted"], g["left_out"]) == (1, 1)
    assert g["sentence"].endswith("나누지 못한 1곳은 세지 않았습니다.")


def test_same_name_in_two_markets_stays_apart():
    items = [index("1008", "화학"), index("2066", "화학", "KOSDAQ")]
    rep = report(items, [path("1008", (100, 10), (120, 8)), path("2066", (100, 10), (50, 10))])
    assert row(rep, "1008")["display_name"] == "코스피 화학"
    assert row(rep, "2066")["horizons"]["y1"]["price_chg"] == pytest.approx(-0.5)


def test_position_counts_only_days_with_a_per():
    p = path("1005", (100, 10), (120, 8))
    p.loc[p.date < "2020-01-01", "per"] = float("nan")
    r = row(report([index("1005", "화학")], [p]), "1005")
    window = p[(p.date >= END - pd.DateOffset(years=10)) & p.per.notna()]
    assert r["per_days"] == len(window)
    assert r["pctile"] == pytest.approx(round(100 * (window.per <= 8).mean(), 1))
    assert r["median"] == 10 and r["blank_days"] > 0


def test_duplicate_rows_are_an_error_and_the_report_is_plain_json():
    p = path("1005", (100, 10), (120, 8))
    with pytest.raises(ValueError, match="중복"):
        report([index("1005", "화학")], [p, p.tail(1)])
    text = se.report_json(report([index("1005", "화학")], [p]))
    assert "NaN" not in text and json.loads(text)["method"]["tiny_per"] == 200


# ---------------------------------------------------------------- 빌더·API·데이터 상태


@pytest.fixture
def lake(monkeypatch):
    items = pd.DataFrame(MARKETS + [index("1005", "화학")])
    values = pd.concat(MARKET_PATHS + [path("1005", (200, 20), (150, 5))], ignore_index=True)
    values.loc[values.date == END, "per"] = float("nan")  # 거래소가 아직 내지 않은 마지막 날
    seen = {"master": [], "values": []}

    def master(asof=None):
        seen["master"].append(asof)
        return items.assign(asof=pd.Timestamp(asof))

    def fundamental(start=None, end=None, codes=None):
        seen["values"].append((start, codes))
        rows = values if codes is None else values[values.index_code.isin(codes)]
        rows = rows if start is None else rows[rows.date >= pd.Timestamp(start)]
        return rows.assign(pbr=1.0, div_yield=1.0).reset_index(drop=True)

    monkeypatch.setattr(bi.qdata_api, "load_krx_index_master", master)
    monkeypatch.setattr(bi.qdata_api, "load_krx_index_fundamental", fundamental)
    return seen


def test_builder_writes_one_row_dated_by_the_last_published_per(lake, capsys):
    df = bi.build_sector_earnings()
    assert list(df.columns) == ["as_of", "calculation_version", "report_json"] and len(df) == 1
    assert df["as_of"].iloc[0] == DAYS[-2].date().isoformat()
    assert df["calculation_version"].iloc[0] == "kr_sector_earnings_v1"
    assert lake["master"] == [END.date().isoformat()]
    # PER이 나온 마지막 날(6월 29일)에서 10년을 거꾸로 세므로, 레이크 마지막 날이 아니라 그보다 넉넉히 앞에서 읽는다
    assert lake["values"] == [(None, ["1001"]), ("2016-05-16", None)]
    assert f"[sector_earnings] {DAYS[-2].date()} 지수 3개" in capsys.readouterr().out


def test_builder_api_and_data_trust_are_wired(lake, monkeypatch, tmp_path):
    assert ("insight/sector_earnings.parquet", bi.build_sector_earnings, {}) in bi.BUILDERS
    assert "sector_earnings" not in bi._EXPLICIT_ONLY
    assert overview.APP_DATASETS["sector_earnings"]["label"] == "업종 이익·PER 분해"
    monkeypatch.setenv("APP_DATA", str(tmp_path))
    app = FastAPI()
    app.include_router(insight.router)
    client = TestClient(app)
    assert client.get("/insight/sector-earnings").json() == {"as_of": None}
    df = bi.build_sector_earnings()
    storage.write_parquet(df, "insight", "sector_earnings.parquet")
    assert client.get("/insight/sector-earnings").json() == json.loads(df["report_json"].iloc[0])
