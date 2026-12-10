"""Institutional house views, change history and comparable forecasts."""

from datetime import UTC, datetime
from typing import Literal

from datastore import institutions as store
from fastapi import APIRouter, HTTPException
from module import institutions_actuals as actuals
from module import institutions_briefing as briefing

router = APIRouter()
Horizon = Literal["tactical", "strategic"]
TOPIC_VARIABLES = {
    "us_equities": ("sp500_level", "sp500_eps"),
    "dm_ex_us_equities": ("euro_area_gdp",),
    "em_equities": ("kospi",),
    "us_10y": ("us_10y",),
    "fed_policy": ("fed_funds_upper",),
    "inflation": ("us_core_pce", "us_cpi"),
    "us_economy": ("us_real_gdp", "us_recession_prob"),
    "usd": ("usdkrw", "dxy", "eurusd", "usdjpy"),
    "gold": ("gold",),
    "oil": ("wti", "brent"),
    "china_economy": ("china_gdp",),
}


def _briefing(horizon: Horizon, korea: bool) -> dict:
    return briefing.build(
        store.load_documents()["documents"],
        store.load_briefing(),
        now=datetime.now(UTC),
        horizon=horizon,
        korea=korea,
    )


def _status(data: dict) -> dict:
    return {"state": data["state"], "generated_at": data["generated_at"]}


@router.get("/overview")
def get_overview(horizon: Horizon = "tactical", korea: bool = False) -> dict:
    data = _briefing(horizon, korea)
    return {
        **_status(data),
        "topics": data["topics"],
        "view_changes": sorted(
            data["week_views"], key=lambda event: event["before"] is None
        )[:12],
        "forecast_changes": data["week_forecasts"][:12],
        # Twelve of each are listed; the panel's title counts the whole week (spec 2026-12-10 §4).
        "view_change_count": len(data["week_views"]),
        "forecast_change_count": len(data["week_forecasts"]),
        "recent": data["recent"][:8],
        "korea": data["korea"][:8],
    }


@router.get("/topics")
def get_topics(horizon: Horizon = "tactical", korea: bool = False) -> dict:
    data = _briefing(horizon, korea)
    return {**_status(data), "topics": data["topics"]}


@router.get("/topics/{topic_id}")
def get_topic(
    topic_id: str, horizon: Horizon = "tactical", korea: bool = False
) -> dict:
    if topic_id not in briefing.TOPIC_BY_ID:
        raise HTTPException(status_code=404, detail="이 주제를 찾지 못했습니다.")
    data = _briefing(horizon, korea)
    variables = TOPIC_VARIABLES.get(topic_id, ())
    return {
        **_status(data),
        "topic": next(topic for topic in data["topics"] if topic["id"] == topic_id),
        "views": [view for view in data["views"] if view["topic"] == topic_id],
        "opinions": [view for view in data["opinions"] if view["topic"] == topic_id][
            :12
        ],
        "changes": [
            event
            for event in data["view_events"]
            if event["before"] and event["after"]["topic"] == topic_id
        ][:20],
        "forecasts": [
            forecast
            for forecast in data["representative_forecasts"]
            if forecast["variable"] in variables
        ],
        "recent": [doc for doc in data["documents"] if topic_id in doc["topics"]][:8],
    }


def _series_issues() -> dict[str, str]:
    status = store.load_status() or {}
    return {
        **{item["series_id"]: "수집 중단" for item in status.get("stopped", [])},
        **{item: "수집 지연" for item in status.get("overdue", [])},
        **{item: "수집 실패" for item in status.get("failed", [])},
        **{item: "상태 확인 중" for item in status.get("unreadable", [])},
    }


@router.get("/firms")
def get_firms(horizon: Horizon = "tactical", korea: bool = False) -> dict:
    data = _briefing(horizon, korea)
    issues = _series_issues()
    firms = {}
    for doc in data["documents"]:
        firm = doc["firm"]
        entry = firms.setdefault(
            firm,
            {
                "name": firm,
                "latest": doc["date"],
                "view_count": 0,
                "issue_count": 0,
            },
        )
        entry["latest"] = max(entry["latest"], doc["date"])
    for view in data["views"]:
        firms[view["doc"]["firm"]]["view_count"] += 1
    for series, firm in {(doc["series_id"], doc["firm"]) for doc in data["documents"]}:
        firms[firm]["issue_count"] += series in issues
    return {
        **_status(data),
        "firms": sorted(firms.values(), key=lambda firm: firm["name"]),
    }


@router.get("/firms/{firm}")
def get_firm(firm: str, horizon: Horizon = "tactical", korea: bool = False) -> dict:
    data = _briefing(horizon, korea)
    docs = [doc for doc in data["documents"] if doc["firm"] == firm]
    if not docs:
        raise HTTPException(
            status_code=404, detail="이 조건에 해당하는 기관 자료를 찾지 못했습니다."
        )
    issues = _series_issues()
    series = {}
    for doc in docs:
        series.setdefault(
            doc["series_id"],
            {
                "id": doc["series_id"],
                "title": doc["series_title"],
                "division": doc["division"],
                "latest": doc["first_seen_at"],
                "status": issues.get(doc["series_id"]),
                "channel": doc["channel"],
            },
        )
    return {
        **_status(data),
        "name": firm,
        "primary_division": data["primary"].get(firm),
        "views": [view for view in data["views"] if view["doc"]["firm"] == firm],
        "changes": [
            e
            for e in data["view_events"]
            if e["before"] and e["after"]["doc"]["firm"] == firm
        ][:20],
        "forecasts": [
            forecast
            for forecast in data["forecasts"] + data["other_forecasts"]
            if forecast["doc"]["firm"] == firm
        ],
        "recent": docs[:8],
        "series": list(series.values()),
    }


@router.get("/forecasts")
def get_forecasts(variable: str | None = None, korea: bool = False) -> dict:
    if variable is not None and variable not in briefing.VARIABLE_BY_ID:
        raise HTTPException(status_code=404, detail="이 전망 변수를 찾지 못했습니다.")
    data = _briefing("tactical", korea)
    representative = data["representative_forecasts"]
    compared = {
        (f["doc"]["doc_id"], f["variable"], f["period"], f["basis"], f["unit"])
        for f in representative
    }
    other = [
        f
        for f in data["forecasts"]
        if (f["doc"]["doc_id"], f["variable"], f["period"], f["basis"], f["unit"])
        not in compared
    ] + data["other_forecasts"]
    available = {f["variable"] for f in representative + other}
    if variable is None:
        variable = next((v.id for v in briefing.VARIABLES if v.id in available), None)
    compared = [f for f in representative if f["variable"] == variable]
    others = [f for f in other if f["variable"] == variable][:25]
    # Our own value of the variable beside each forecast (spec 2026-12-10 §2); a source that
    # cannot be read leaves kind "none" and the screen still opens. Without a forecast there is
    # nothing to compare, and the source is not read.
    actual = actuals.load(variable) if compared or others else actuals.Actual.missing(variable)
    today = actuals.kst_today()

    def checked(forecasts: list[dict]) -> list[dict]:
        return [{**f, "check": actuals.check(f, actual, today=today)} for f in forecasts]

    groups = briefing.forecast_groups(compared)
    return {
        **_status(data),
        "variable": variable,
        "variables": [
            {"id": v.id, "name": v.name_ko, "available": v.id in available}
            for v in briefing.VARIABLES
        ],
        "groups": [{**group, "items": checked(group["items"])} for group in groups],
        "other": checked(others),
        "changes": [
            e for e in data["forecast_events"] if e["after"]["variable"] == variable
        ][:20],
        "actual": actuals.payload(actual),
    }
