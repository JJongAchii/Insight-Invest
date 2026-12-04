import json
from types import SimpleNamespace

from fastapi.testclient import TestClient
from qdata import api

from app.main import app
from datastore import lake_status


def test_lake_status_uses_producer_dates_and_lists_new_publications(monkeypatch):
    checked_at = "2026-12-04T08:00:00+00:00"
    published = [
        {"dataset": name, "last_modified": checked_at, "etag": name}
        for name in ("new_stream", "sec_fundamental", "us_prices", "krx_flows", "oecd_cli")
    ]
    monkeypatch.setattr(api, "dataset_catalog", lambda: {
        "observed_at": checked_at, "datasets": published,
    }, raising=False)

    inspected = []

    def inspect(dataset, *, sample_rows):
        inspected.append(dataset)
        assert sample_rows == 0
        if dataset == "us_prices":
            raise ValueError("Parquet footer exceeds inspection budget")
        bounds = {
            "krx_flows": {"date": {"max": "2026-12-03", "statistics_complete": False}},
            "oecd_cli": {"period": {"max": "2026-10-01", "statistics_complete": True}},
            "sec_fundamental": {
                "filed": {"max": "2026-03-31", "statistics_complete": True},
                "ddate": {"max": "2215-09-30", "statistics_complete": True},
            },
        }
        return {
            "source": next(item for item in published if item["dataset"] == dataset),
            "date_bounds": bounds[dataset],
            "row_count": 17,
        }

    monkeypatch.setattr(api, "inspect_dataset", inspect, raising=False)
    monkeypatch.setattr(lake_status.institutions, "load_status", lambda: {
        "checked_at": checked_at, "last_collected_at": checked_at,
        "series": {"total": 87, "ok": 78, "overdue": 4, "failed": 4, "stopped": 1},
        "failed": ["series-with-error"],
        "stopped": [{"series_id": "paused-series", "reason": "private collector detail"}],
    })
    lake_status._footer.cache_clear()
    try:
        client = TestClient(app)
        response = client.get("/overview/lake-status")
        assert inspected == []
        details = {}
        for group in ("한국 시장", "미국 시장", "거시 지표", "공시·IPO"):
            result = client.get("/overview/lake-status", params={"group": group})
            assert result.status_code == 200
            details.update({row["dataset"]: row for row in result.json()["datasets"]})
    finally:
        lake_status._footer.cache_clear()

    assert response.status_code == 200
    data = response.json()
    rows = {row["dataset"]: row for row in data["datasets"]}
    assert rows.keys() == {item["dataset"] for item in published}
    assert rows["new_stream"]["date_state"] == "unconfigured"
    assert rows["sec_fundamental"]["date_state"] == "unchecked"
    assert details["sec_fundamental"]["as_of"] == "2026-03-31"
    assert details["sec_fundamental"]["published_at"] == checked_at
    assert details["oecd_cli"]["as_of"] == "2026-10"
    for name in ("krx_flows", "us_prices"):
        assert details[name]["as_of"] is None
        assert details[name]["date_state"] == "unavailable"
    assert data["institutions"]["series"]["total"] == 87
    assert data["institutions"]["attention"] == [
        {"series_id": "series-with-error", "state": "failed"},
        {"series_id": "paused-series", "state": "stopped"},
    ]
    assert "private collector detail" not in response.text


def test_lake_status_reports_catalog_failure(monkeypatch):
    def unavailable():
        raise OSError("private catalog location")

    monkeypatch.setattr(api, "dataset_catalog", unavailable, raising=False)
    response = TestClient(app).get("/overview/lake-status")

    assert response.status_code == 503
    assert "private catalog location" not in response.text


def test_radar_status_exposes_only_source_state_and_timestamps():
    checked_at = "2026-12-04T08:00:00+00:00"
    health = {
        "source_id": "some-feed", "state": "partial", "last_attempt_at": checked_at,
        "last_success_at": checked_at, "item_errors": [{"message": "private upstream details"}],
    }
    fs = SimpleNamespace(cat_file=lambda path, end: json.dumps(health).encode())

    assert lake_status._radar_source(fs, "bucket/health/some-feed.json") == {
        "source_id": "some-feed", "state": "partial",
        "last_attempt_at": checked_at, "last_success_at": checked_at,
    }
    assert lake_status._radar_source(fs, "bucket/health/other-feed.json")["state"] == "unknown"
