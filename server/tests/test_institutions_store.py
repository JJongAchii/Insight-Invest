import json

import pandas as pd
import pytest

from datastore import institutions as store
from module import institutions_alerts


@pytest.fixture(autouse=True)
def app_data(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_DATA", str(tmp_path))
    return tmp_path


def test_missing_projection_reads_as_empty():
    assert store.load_documents() == {"schema_version": 1, "generated_at": None, "documents": []}
    assert store.load_status() is None
    assert store.load_text("a" * 64) is None


def test_wrong_schema_version_raises(app_data):
    (app_data / "institutions").mkdir()
    (app_data / "institutions/documents.json").write_text('{"schema_version": 2, "documents": []}')

    with pytest.raises(ValueError):
        store.load_documents()


def test_projection_status_and_text_are_read_from_app_data(app_data):
    (app_data / "institutions/text").mkdir(parents=True)
    documents = {"schema_version": 1, "generated_at": "2026-11-30T09:00:00+00:00", "documents": []}
    status = {"schema_version": 1, "series": {"total": 1}}
    text = {"schema_version": 1, "status": "ok", "pages": ["p1"]}
    (app_data / "institutions/documents.json").write_text(json.dumps(documents))
    (app_data / "institutions/status.json").write_text(json.dumps(status))
    (app_data / f"institutions/text/{'d' * 64}.json").write_text(json.dumps(text))

    assert store.load_documents() == documents
    assert store.load_status() == status
    assert store.load_text("d" * 64) == text


def test_read_and_saved_round_trip():
    doc_id = "b" * 64

    assert store.set_read(doc_id, read=True) == {"read": True, "saved": False}
    assert store.set_saved(doc_id, saved=True) == {"read": True, "saved": True}
    assert store.set_read(doc_id, read=False) == {"read": False, "saved": True}
    assert store.doc_states() == {doc_id: {"read": False, "saved": True}}


def test_corrupt_state_file_reads_as_empty_and_is_rewritten(app_data):
    (app_data / store.STATE_FILE).write_bytes(b"not parquet")

    assert store.doc_states() == {}
    store.set_read("c" * 64, read=True)

    frame = pd.read_parquet(app_data / store.STATE_FILE)
    assert list(frame["doc_id"]) == ["c" * 64]


def test_a_transient_read_error_does_not_wipe_saved_marks(app_data, monkeypatch):
    store.set_saved("a" * 64, saved=True)
    before = (app_data / store.STATE_FILE).read_bytes()

    def unreachable(*parts, **kwargs):
        raise OSError("S3 read timed out")

    monkeypatch.setattr(store.storage, "read_parquet", unreachable)

    assert store.doc_states() == {}  # the list still renders, without marks
    with pytest.raises(OSError):
        store.set_read("b" * 64, read=True)
    assert (app_data / store.STATE_FILE).read_bytes() == before


def test_alert_settings_live_in_one_file_and_a_damaged_one_reads_as_none(app_data):
    assert store.load_alert_settings() is None

    store.save_alert_settings({"schema_version": 1, "collection": True, "series": []})

    assert json.loads((app_data / "institutions_alerts.json").read_text())["collection"] is True
    assert store.load_alert_settings()["collection"] is True
    (app_data / "institutions_alerts.json").write_text("{not json")
    assert store.load_alert_settings() is None
    # the API and the poller reach the same object
    assert store.ALERTS_FILE == institutions_alerts.SETTINGS_FILE
    assert institutions_alerts.SETTINGS_KEY == f"app/{store.ALERTS_FILE}"


def test_views_files_are_read_from_app_data(app_data):
    (app_data / "institutions/views").mkdir(parents=True)
    result = {"schema_version": 1, "key": "k", "views": []}
    (app_data / f"institutions/views/{'e' * 64}.json").write_text(json.dumps(result))

    assert store.load_views("e" * 64) == result
    assert store.load_views("f" * 64) is None
