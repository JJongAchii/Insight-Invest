"""배포 점검의 미국 지표 결과 확인 — 워크플로에 적힌 jq를 그대로 돌려 본다."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

DEPLOY = Path(__file__).parents[2] / ".github/workflows/deploy.yml"

pytestmark = pytest.mark.skipif(shutil.which("jq") is None, reason="jq가 없다")


def _smoke() -> str:
    """action-results.json을 받은 뒤부터 다음 요청 전까지의 셸 조각."""
    steps = yaml.safe_load(DEPLOY.read_text(encoding="utf-8"))["jobs"]["deploy"]["steps"]
    run = next(step["run"] for step in steps if step.get("name") == "Smoke test")
    after = run.split(">/tmp/action-results.json\n", 1)[1]
    return after.split("\ncurl ", 1)[0]


def _passes(tmp_path, items) -> bool:
    (tmp_path / "action-results.json").write_text(json.dumps({"items": items}))
    script = re.sub(r"/tmp/", f"{tmp_path}/", _smoke())
    done = subprocess.run(["bash", "-e", "-c", script], capture_output=True, text=True)
    assert done.returncode in (0, 1), done.stderr
    return done.returncode == 0


def _fred(summary) -> dict:
    return {
        "source": "fred",
        "title": "US CPI",
        "scheduled_for": "2027-01-13",
        "result_summary": summary,
    }


def _summary(**change) -> dict:
    metric = {"actual": 2.5, "estimate": None, "comparison": "previous", "status": "released"}
    return {"metrics": [{**metric, **change}]}


FOMC = {"source": "federal_reserve", "title": "FOMC Rate Decision", "result_summary": None}


def test_no_us_release_on_the_calendar_is_not_a_failed_deploy(tmp_path):
    assert _passes(tmp_path, [FOMC])
    assert json.loads((tmp_path / "action-results-snapshot.json").read_text()) == []


def test_releases_with_dated_results_pass(tmp_path):
    waiting = _summary(actual=None, status="scheduled")
    assert _passes(tmp_path, [FOMC, _fred(_summary()), _fred(waiting)])


@pytest.mark.parametrize(
    "summary",
    [
        None,
        {"metrics": []},
        _summary(actual=None),
        _summary(actual="2.5"),
        _summary(estimate=2.4),
    ],
)
def test_a_release_without_a_usable_result_still_fails(tmp_path, summary):
    assert not _passes(tmp_path, [FOMC, _fred(summary)])


def test_items_without_the_result_field_fail(tmp_path):
    assert not _passes(tmp_path, [{"source": "federal_reserve", "title": "FOMC"}])
