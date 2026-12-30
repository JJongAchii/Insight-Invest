"""업종 주가 변화를 이익과 PER로 나눈다 (설계: docs/superpowers/specs/2026-12-30-sector-earnings-design.md).

    1 + 주가 변화 = (1 + PER 변화) × (1 + 이익 변화),  이익 = 지수 종가 ÷ PER

근사가 아니라 항등식이다. 재료는 KRX가 발표하는 지수별 종가와 PER이고, 그 PER은 최근 네 분기 이익 기준이다(설계 §1).
발표일 전 값은 쓰지 않고, 다른 업종을 품는 업종은 세지 않으며, PER이 없는 업종을 적자라고 단정하지 않는다.
"""

import json

import pandas as pd

from module.index_position import _clean, _ns, _round, classify, display_name, percentile

CALCULATION_VERSION = "kr_sector_earnings_v1"
SOURCE = "KRX"
CADENCE = "매일 21시"
MASTER_COLUMNS = ("index_code", "index_name", "market_group", "launch_date", "n_constituents")
VALUE_COLUMNS = ("date", "index_code", "close", "per")

MARKETS = (("KOSPI", "코스피", "1001"), ("KOSDAQ", "코스닥", "2001"))
HORIZONS = (
    ("m3", "3개월", pd.DateOffset(months=3)),
    ("y1", "1년", pd.DateOffset(years=1)),
    ("y3", "3년", pd.DateOffset(years=3)),
)
TINY_PER = 200  # 이익이 시가총액의 0.5% 미만이면 이익 변화율이 뜻을 잃는다
WINDOW_YEARS = 10
LOAD_MARGIN_DAYS = 45  # 기준일은 레이크 마지막 날보다 앞선다 — 창 첫날이 잘리지 않게 넉넉히 읽는다
MIN_PER_DAYS = 720  # 약 3년치 거래일
NAMES_SHOWN = 3

AGGREGATE = "제조"  # 다른 업종을 품는 합계
PARENT = "금융"
PARTS = frozenset({"보험", "증권", "은행"})  # 코스피에서 '금융' 안에 들어가는 업종
ROLES = ("market", "aggregate", "industry", "part")

METHOD_NOTES = (
    "이익은 KRX가 발표한 지수 종가를 PER로 나눈 값입니다. 이 PER은 최근 네 분기 이익 기준이라 분기 실적이 반영되는 날 "
    "계단처럼 바뀝니다.",
    "(1 + PER 변화) × (1 + 이익 변화) = 1 + 주가 변화입니다. 두 변화를 더한 값은 주가 변화와 다릅니다.",
    "지수의 구성 종목이 바뀌어도 이익이 변합니다. 이 자료로는 둘을 가를 수 없습니다.",
    f"PER이 {TINY_PER}을 넘으면 이익이 시가총액의 0.5%도 안 돼 변화율이 뜻을 잃습니다. 이런 업종은 나누지 않습니다.",
    "거래소가 PER을 내지 않은 업종은 대개 네 분기 이익의 합이 적자입니다. 하루만 빈 날은 누락으로 보고 바로 앞 거래일 "
    "값을 씁니다.",
    "'제조'는 다른 업종을 품는 합계이고 코스피의 보험·증권은 '금융'에 들어 있어, 표에는 보이고 수를 셀 때는 뺍니다.",
    f"10년 중 위치는 발표일 뒤 최근 {WINDOW_YEARS}년에서 PER이 있는 날만 셉니다. 그런 날이 {MIN_PER_DAYS}일보다 적으면 "
    "내지 않습니다.",
    "KRX 지수는 가격 지수라 배당이 빠져 있습니다.",
    "PER이 오르내린 까닭은 이 자료로 알 수 없습니다. 앞으로의 이익 예상은 들어 있지 않습니다.",
)


def _pivot(values: pd.DataFrame):
    """(종가, PER) 두 표: 날짜 × 지수. 0 이하 PER은 없는 값이다. 하루만 빈 PER은 바로 앞 거래일의 행으로 읽는다."""
    frame = values[list(VALUE_COLUMNS)].copy()
    frame["date"], frame["index_code"] = _ns(frame["date"]), frame["index_code"].astype(str)
    if frame.duplicated(["date", "index_code"]).any():
        raise ValueError("지수 PER에 (date, index_code) 중복 행이 있습니다")
    close = frame.pivot(index="date", columns="index_code", values="close").astype("float64")
    per = frame.pivot(index="date", columns="index_code", values="per").astype("float64")
    return close.where(close > 0).sort_index(), per.where(per > 0).sort_index()


def _day_used(per: pd.Series, position: int) -> int:
    """그날 PER만 비고 앞뒤 거래일에는 있으면 바로 앞 거래일, 아니면 그날."""
    if 0 < position < len(per) - 1 and pd.isna(per.iloc[position]):
        if pd.notna(per.iloc[position - 1]) and pd.notna(per.iloc[position + 1]):
            return position - 1
    return position


def _change(now, then):
    return None if pd.isna(now) or pd.isna(then) else float(now) / float(then) - 1


def split(close: pd.Series, per: pd.Series, launch, back) -> dict:
    """한 지수의 한 기간. close·per는 같은 거래일 색인이고 마지막 행이 기준일이다."""
    target = close.index[-1] - back
    position = close.index.searchsorted(target, side="right") - 1
    if position < 0 or close.index[position] < launch or pd.isna(close.iloc[position]):
        base = None if position < 0 else close.index[position]
        return dict(state="new", base_date=base, price_chg=None, per_then=None, per_chg=None,
                    eps_chg=None, quad=None)  # fmt: skip
    used = _day_used(per, position)
    if close.index[used] < launch:
        used = position
    then, now = per.iloc[used], per.iloc[-1]
    price = _change(close.iloc[-1], close.iloc[used])
    per_chg = _change(now, then)
    eps = quad = None
    if per_chg is None:
        state = "no_per"
    elif max(then, now) > TINY_PER:
        state = "tiny"
    else:
        state = "ok"
        eps = _change(close.iloc[-1] / now, close.iloc[used] / then)
        eps, price = _round(eps, 6), _round(price, 6)
        quad = "flat" if 0 in (eps, price) else f"{_way(eps)}_{_way(price)}"
    return {
        "state": state,
        "base_date": close.index[used],
        "price_chg": _round(price, 6),
        "per_then": _round(then, 2),
        "per_chg": _round(per_chg, 6),
        "eps_chg": eps,
        "quad": quad,
    }


def _way(change: float) -> str:
    return "up" if change > 0 else "down"


def position_stats(per: pd.Series, launch) -> dict:
    """10년 창에서 PER이 있는 날만으로 낸 위치와 중앙값."""
    as_of = per.index[-1]
    window = per[per.index >= max(launch, as_of - pd.DateOffset(years=WINDOW_YEARS))]
    have, now = window.dropna(), per.iloc[-1]
    short = len(have) < MIN_PER_DAYS
    return {
        "per": _round(now, 2),
        "per_days": int(len(have)),
        "blank_days": int(window.isna().sum()),
        "window_start": window.index[0],
        "short": short,
        "pctile": None if short or pd.isna(now) else percentile(have, float(now)),
        "median": None if short else _round(have.median(), 2),
    }


# ---------------------------------------------------------------- 문장


def _names(members: list) -> str:
    more = " 등" if len(members) > NAMES_SHOWN else ""
    return f"({', '.join(m['name'] for m in members[:NAMES_SHOWN])}{more})" if members else ""


def _summary(noun: str, label: str, rows: list, horizon: str) -> dict:
    """한 시장·한 기간의 사분면 수, 엇갈린 업종 이름, 결론 문장. rows는 셀 수 있는 업종만이다."""
    cells = [(row, row["horizons"][horizon]) for row in rows]
    counted = [(row, cell) for row, cell in cells if cell["quad"]]
    left_out = len(cells) - len(counted)

    def members(quad, key, reverse):
        chosen = [(row, cell) for row, cell in counted if cell["quad"] == quad]
        chosen.sort(key=lambda pair: ((-1 if reverse else 1) * pair[1][key], pair[0]["code"]))
        return [
            {"code": r["code"], "name": r["name"], "eps_chg": c["eps_chg"],
             "price_chg": c["price_chg"]} for r, c in chosen
        ]  # fmt: skip

    up_down, down_up = members("up_down", "eps_chg", True), members("down_up", "price_chg", True)
    counts = {
        quad: sum(cell["quad"] == quad for _, cell in counted)
        for quad in ("up_up", "up_down", "down_up", "down_down")
    }
    flat = sum(cell["quad"] == "flat" for _, cell in counted)
    if counted:
        sentence = (
            f"{noun} 업종 {len(counted)}곳 가운데 최근 {label} 동안 이익이 늘고 주가도 오른 곳은 {counts['up_up']}곳, "
            f"이익은 늘었는데 주가가 내린 곳은 {counts['up_down']}곳{_names(up_down)}, "
            f"이익이 줄었는데 주가가 오른 곳은 {counts['down_up']}곳{_names(down_up)}, "
            f"이익이 줄고 주가도 내린 곳은 {counts['down_down']}곳입니다."
        )
        sentence += f" 어느 한쪽이 그대로인 곳은 {flat}곳입니다." if flat else ""
        sentence += f" 나누지 못한 {left_out}곳은 세지 않았습니다." if left_out else ""
    else:
        sentence = (
            f"{noun} 업종 가운데 최근 {label}의 주가를 이익과 PER로 나눌 수 있는 곳이 없습니다."
            if cells
            else None
        )
    return {"counted": len(counted), "left_out": left_out, "flat": flat, "counts": counts,
            "up_down": up_down, "down_up": down_up, "sentence": sentence}  # fmt: skip


# ---------------------------------------------------------------- 보고서


def _role(name: str, market: str, names: set) -> str:
    if name == AGGREGATE:
        return "aggregate"
    if market == "KOSPI" and name in PARTS and (market, PARENT) in names:
        return "part"
    return "industry"


def build_report(master: pd.DataFrame, values: pd.DataFrame) -> dict:
    """지수 마스터 한 스냅샷 + 지수별 [date, index_code, close, per] → 화면의 모든 숫자와 문장."""
    items = master[list(MASTER_COLUMNS)].copy()
    items["index_code"] = items["index_code"].astype(str)
    if items["index_code"].duplicated().any():
        raise ValueError("지수 마스터에 index_code 중복 행이 있습니다")
    items["launch_date"] = _ns(items["launch_date"])
    close, per = _pivot(values)
    heads = [code for _, _, code in MARKETS]
    both = per.reindex(columns=heads).notna().all(axis=1)
    if not both.any():
        raise ValueError("코스피와 코스닥의 PER이 모두 있는 날이 없습니다")
    as_of = both[both].index[-1]
    # 거래일은 시장 PER이 나온 날이다. 거래소가 하루치를 통째로 늦게 낸 날을 업종의 '빈 날'로 세지 않는다.
    days = both[both].index
    close, per = close.reindex(days), per.reindex(days)

    kinds = {
        r.index_code: "market" if r.index_code in heads else classify(r.index_name, r.market_group)
        for r in items.itertuples(index=False)
    }
    items = items[items["index_code"].map(kinds).isin(["market", "kospi", "kosdaq"])]
    items = items[items["index_code"].isin(heads) | items["index_code"].map(kinds).ne("market")]
    names = {(r.market_group, str(r.index_name).strip()) for r in items.itertuples(index=False)}

    rows, missing = [], []
    for item in items.sort_values("index_code").itertuples(index=False):
        code, name, market = item.index_code, str(item.index_name).strip(), str(item.market_group)
        if code not in close or pd.isna(close[code].iloc[-1]) or pd.isna(item.launch_date):
            missing.append({"code": code, "name": name, "market": market})
            continue
        role = "market" if code in heads else _role(name, market, names)
        rows.append(
            {
                "code": code,
                "name": name,
                "display_name": display_name(name, market),
                "market": market,
                "role": role,
                "launch": item.launch_date,
                **position_stats(per[code], item.launch_date),
                "horizons": {
                    key: split(close[code], per[code], item.launch_date, back)
                    for key, _, back in HORIZONS
                },
            }
        )
    order = [market for market, _, _ in MARKETS]
    rows.sort(key=lambda r: (order.index(r["market"]), ROLES.index(r["role"]), r["code"]))

    groups = []
    for market, noun, _ in MARKETS:
        countable = [r for r in rows if r["market"] == market and r["role"] == "industry"]
        groups.append(
            {
                "market": market,
                "label": noun,
                "horizons": {
                    key: _summary(noun, label, countable, key) for key, label, _ in HORIZONS
                },
            }
        )
    return _clean(
        {
            "as_of": as_of,
            "data_state": {"status": "confirmed", "source": SOURCE, "cadence": CADENCE},
            "horizons": [{"id": key, "label": label} for key, label, _ in HORIZONS],
            "groups": groups,
            "rows": rows,
            "missing": missing,
            "method": {
                "tiny_per": TINY_PER,
                "window_years": WINDOW_YEARS,
                "min_per_days": MIN_PER_DAYS,
                "notes": list(METHOD_NOTES),
            },
        }
    )


def report_json(report: dict) -> str:
    return json.dumps(report, ensure_ascii=False, allow_nan=False)
