import json

import pytest

from module.regimes.evaluate.gate import AuditRecord, is_measured, load_audits


def rec(verdict, date="2026-01-01", version="1", model_id="m"):
    return AuditRecord(model_id, version, verdict, "abc123", date, "reports/x.md")


def test_unmeasured_without_record():
    assert is_measured("m", "1", []) is False
    assert is_measured("m", "1", [rec("pass", model_id="other")]) is False
    assert is_measured("m", "1", [rec("unverified")]) is False


def test_version_bump_requires_new_audit():
    audits = [rec("pass", version="1")]
    assert is_measured("m", "1", audits) is True
    assert is_measured("m", "2", audits) is False


def test_latest_record_wins_fail_after_pass():
    audits = [rec("pass", "2026-01-01"), rec("fail", "2026-02-01")]
    assert is_measured("m", "1", audits) is False
    assert is_measured("m", "1", list(reversed(audits))) is False


def test_latest_by_date_not_file_order_and_ties_take_later_entry():
    assert is_measured("m", "1", [rec("pass", "2026-03-01"), rec("fail", "2026-01-01")]) is True
    assert is_measured("m", "1", [rec("pass", "2026-01-01"), rec("fail", "2026-01-01")]) is False
    assert is_measured("m", "1", [rec("fail", "2026-01-01"), rec("pass", "2026-01-01")]) is True


def _write(tmp_path, audits):
    p = tmp_path / "a.json"
    p.write_text(json.dumps({"audits": audits}))
    return p


GOOD = {
    "model_id": "m",
    "model_version": "1",
    "verdict": "pass",
    "audited_commit": "abc",
    "date": "2026-01-01",
    "report": "r",
}


def test_load_audits_roundtrip(tmp_path):
    assert load_audits(_write(tmp_path, [GOOD])) == [AuditRecord(**GOOD)]


@pytest.mark.parametrize("missing", list(GOOD))
def test_missing_field_raises(tmp_path, missing):
    bad = {k: v for k, v in GOOD.items() if k != missing}
    with pytest.raises(ValueError, match=missing):
        load_audits(_write(tmp_path, [bad]))


def test_unknown_verdict_raises(tmp_path):
    with pytest.raises(ValueError, match="verdict"):
        load_audits(_write(tmp_path, [{**GOOD, "verdict": "passed"}]))


def test_bad_date_raises(tmp_path):
    with pytest.raises(ValueError, match="date"):
        load_audits(_write(tmp_path, [{**GOOD, "date": "01/01/2026"}]))


@pytest.mark.parametrize(
    "bad", ["20260101", "2026-W01-1", "2026-1-1", "2026-02-30", "2026-01-01\n"]
)
def test_non_strict_date_forms_rejected(tmp_path, bad):
    with pytest.raises(ValueError, match="date"):
        load_audits(_write(tmp_path, [{**GOOD, "date": bad}]))


def test_ordering_uses_calendar_dates():
    assert is_measured("m", "1", [rec("pass", "2026-01-09"), rec("fail", "2026-01-10")]) is False
    assert is_measured("m", "1", [rec("fail", "2026-01-10"), rec("pass", "2026-01-09")]) is False


def test_malformed_file_raises(tmp_path):
    p = tmp_path / "a.json"
    p.write_text("{not json")
    with pytest.raises(ValueError):
        load_audits(p)
    p.write_text(json.dumps({"nope": []}))
    with pytest.raises(ValueError, match="audits"):
        load_audits(p)


def test_default_path_reads_packaged_file_regardless_of_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    audits = load_audits()
    assert isinstance(audits, list)
    assert all(isinstance(a, AuditRecord) for a in audits)
