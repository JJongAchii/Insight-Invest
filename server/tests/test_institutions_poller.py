import json

import pytest

from app import institutions_poller


def _summary(**overrides):
    summary = {
        "documents": 40,
        "refetched": 2,
        "extracted": 2,
        "text_failed": [],
        "backlog": 0,
        "invalid": [],
        "wrote_documents": True,
        "wrote_status": False,
    }
    summary.update(overrides)
    return summary


def test_handler_prints_one_summary_line(monkeypatch, capsys):
    monkeypatch.setattr(institutions_poller, "_client", lambda: object())
    monkeypatch.setattr(
        institutions_poller.institutions_projection, "reconcile", lambda **kwargs: _summary()
    )

    result = institutions_poller.handler({}, None)

    (line,) = capsys.readouterr().out.strip().splitlines()
    assert json.loads(line) == result
    assert result["ok"] is True and result["documents"] == 40


def test_handler_raises_when_records_are_invalid(monkeypatch, capsys):
    monkeypatch.setattr(institutions_poller, "_client", lambda: object())
    invalid = [{"key": "institutions/docs/x.json", "error": "schema_version 2 is not 1"}]
    monkeypatch.setattr(
        institutions_poller.institutions_projection,
        "reconcile",
        lambda **kwargs: _summary(invalid=invalid),
    )

    with pytest.raises(RuntimeError, match="invalid institutions records"):
        institutions_poller.handler({}, None)
    assert json.loads(capsys.readouterr().out)["ok"] is False


def test_run_reads_the_bucket_from_the_environment(monkeypatch):
    seen = {}

    def reconcile(**kwargs):
        seen.update(kwargs)
        return _summary()

    monkeypatch.setenv("INSTITUTIONS_BUCKET", "other-bucket")
    monkeypatch.setattr(institutions_poller.institutions_projection, "reconcile", reconcile)

    institutions_poller.run(s3=object())

    assert seen["bucket"] == "other-bucket"
