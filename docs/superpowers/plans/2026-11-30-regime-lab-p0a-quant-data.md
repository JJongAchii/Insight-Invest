# 국면 모델 랩 P0a — quant-data 작은 데이터 PR Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 국면 모델 랩 P1a의 시장 국면 모델이 쓰는 데이터 세 가지를 quant-data 레이크에 넣고, 멈춰 있던 OECD CLI 한국 값을 복구한다. 세 가지는 S&P 500 장기 일간 이력, 미국·한국 무위험 금리, OECD CLI 한국이다.

**Architecture:** 이미 있는 수집 경로를 그대로 쓴다.
- OECD CLI는 국가 목록에 KOR를 더한다.
- yfinance 가격 수집에는 FRED의 `start_by_series`와 같은 모양으로 종목별 시작일을 붙이고 `^GSPC`를 넣는다.
- FRED는 시리즈 2개를 더한다.
- ECOS는 시리즈 2개를 더하고, 시리즈별 시작일을 지원한다.
- `qdata.api` 서명은 바꾸지 않는다. 소비자는 기존 `load_prices`·`load_fred`·`load_ecos`·`load_oecd_cli`로 읽는다.

**Tech Stack:** Python 3.12, uv, click, pytest, yfinance, fredapi, ECOS OpenAPI, OECD SDMX.

**Spec:** Insight-Invest `docs/superpowers/specs/2026-11-27-regime-model-lab-design.md` §3.4, §8.2 "가격 보강·`fred` 장기 시작일·`oecd_cli` 국가 추가", §11 P0a.

**Repo·브랜치:** quant-data (`JJongAchii/quant-data`). origin/main(2026-11-30 기준 `0835e90`)에서 `feat/regime-lab-p0a`를 만든다. 작업은 격리 worktree에서 한다(`~/Quant/quant-data` 정규 트리에서 하지 않는다).

**계획 묶음:**
- 1/4 이 문서
- 2/4 `2026-11-30-regime-lab-p0-foundation.md`
- 3/4 `2026-11-30-regime-lab-p1a-backend.md`
- 4/4 `2026-11-30-regime-lab-p1a-ui.md`

이 PR은 다른 계획과 독립적으로 병합할 수 있다. P1a의 미국 모델은 이 PR의 데이터가 EC2에 들어온 뒤에야 1927년부터 계산된다.

## Global Constraints

- `src/qdata/api.py`의 함수 서명은 계약이다. 이 PR은 새 함수를 만들지 않고 서명도 바꾸지 않는다.
- raw는 불변이고 clean은 재생성할 수 있어야 한다. 레이크 데이터 파일은 커밋하지 않는다.
- manifest에는 현재 소비자가 필요한 것만 넣는다. 이 PR이 넣는 것은 정확히 아래 여섯 가지다.

  | 원천 | 키 | 값 | 시작일 |
  |---|---|---|---|
  | OECD CLI | 국가 | `"KOR"` | — |
  | 가격 | 티커 | `"^GSPC"` | `"1927-12-30"` |
  | FRED | 시리즈 | `"TB3MS"` (월간) | `"1934-01-01"` |
  | FRED | 시리즈 | `"DTB3"` (일간) | `"1954-01-04"` |
  | ECOS | `"cd_91d"` | `("817Y002", "010502000", "D")` | `"1995-01-03"` |
  | ECOS | `"cd_91d_m"` | `("721Y001", "2010000", "M")` | `"1991-03-01"` |

- ECOS 코드는 2026-11-30 `StatisticItemList` 공개 sample 키 응답으로 확인했다.
  - 817Y002 `010502000` "CD(91일)" D, 19950103~
  - 721Y001 `2010000` "CD(91일)" M, 199103~
- 네트워크를 타는 테스트에는 `@pytest.mark.network`를 붙인다.
- 검증 명령은 `make test`(`uv run pytest -m "not network"`)와 `make lint`다.
- 문서 규약:
  - 소비자 요청 `docs/requests/2026-11-30-insight-regime-lab-p0a.md`를 추가한다.
  - 기존 요청 `docs/requests/2026-10-15-wrapmp-cd91.md`의 상태를 갱신한다.
  - ADR 하나를 추가한다. 번호는 실행 시점의 최대 번호 + 1이다(2026-11-30 기준 0038).
- 커밋은 conventional commits + 한국어 본문이다(기존 로그 관례).
- EC2 반영은 병합 뒤 평일 21:00 `full` 회차의 `git pull`로 된다. 수집 단계는 이미 있다.
  - OECD: `run_pipeline.sh` 329행 `macro update --source oecd_cli`
  - ^GSPC: 330행 `update --source yfinance`
  - TB3MS·DTB3: 2d FRED 단계
  - CD 91일: 2c ECOS 단계
  - 파이프라인 스크립트는 바꾸지 않는다.

## Review Focus

1. **Yahoo가 `^GSPC`에 빈 결과를 줄 때.**
   - `fetch_prices`는 첫 빈 결과에서 `RuntimeError`를 낸다. `update`는 nonzero로 끝나고 clean 재빌드를 건너뛴다.
   - `registry()`가 정렬하므로 `^GSPC`는 마지막이다(`^`는 대문자보다 뒤). 다른 ETF의 raw는 이미 저장돼 있다.
   - 이 PR은 이 동작을 바꾸지 않는다. 대신 조용히 삼키는 변경이 생기지 않게 테스트로 고정한다(Task 2).
2. **`^GSPC`가 기본 목록에 들어가는 영향.**
   - `load_prices(tickers=None)`을 부르는 소비자는 이제 `^GSPC`도 받는다. ETF만 가정한 소비자가 있으면 바뀐다.
   - Task 2의 ADR 단계에서 호출처를 grep해 목록으로 남긴다.
3. **ECOS 월간 시작일 형식.**
   - `_period("1991-03-01", "M")`는 `"199103"`이어야 한다.
   - 시리즈별 시작일이 없는 기존 시리즈는 `ECOS_START`(`"2000-01-01"`) 그대로여야 한다(Task 3 테스트).
4. **OECD KOR raw가 EC2에 없을 때.**
   - KOR raw는 지금 2026-07-19 스냅샷 하나뿐이다. 다음 full 회차가 전체 시계열(1990-01~)을 새 스냅샷으로 받으면 clean은 최신 raw만 쓴다.
   - 병합 뒤 확인 단계(Task 4)에서 `last ≥ 2026-10`을 본다.
5. **`qdata add --start`로 받은 과거 구간이 다음 update에서 덮어써지는 기존 문제.**
   - 이 PR의 종목별 시작일은 manifest에 등록된 티커에만 적용된다. `^GSPC`는 manifest로 넣는다(Task 2).

---

### Task 1: OECD CLI 한국 복구 + 소비자 요청 문서

**Files:**
- Modify: `src/qdata/manifest.py:68` (`OECD_CLI_COUNTRIES`)
- Create: `tests/test_regime_lab_manifest.py`
- Create: `docs/requests/2026-11-30-insight-regime-lab-p0a.md`

**Interfaces:**
- Consumes: 없음.
- Produces:
  - `manifest.OECD_CLI_COUNTRIES == ["USA", "KOR"]`
  - Insight-Invest `qdata_api.load_oecd_cli("KOR")`가 최신 스냅샷을 돌려준다.

- [ ] **Step 1: 실패하는 테스트** — `tests/test_regime_lab_manifest.py`

```python
"""Insight-Invest 국면 모델 랩(P0a)이 요구하는 manifest 항목을 고정한다."""

from qdata import manifest


def test_oecd_cli_countries_include_korea():
    assert manifest.OECD_CLI_COUNTRIES == ["USA", "KOR"]
```

- [ ] **Step 2: 실패 확인**
  - Run: `uv run pytest tests/test_regime_lab_manifest.py -q`
  - Expected: FAIL (`['USA'] != ['USA', 'KOR']`)

- [ ] **Step 3: `OECD_CLI_COUNTRIES = ["USA", "KOR"]`로 바꾼다**
  - 주석에 소비자를 적는다: `# KOR: Insight-Invest /regime/kr·국면 모델 랩 (docs/requests/2026-11-30-insight-regime-lab-p0a.md)`.

- [ ] **Step 4: 통과 확인**
  - Run: `uv run pytest tests/test_regime_lab_manifest.py tests/test_macro.py -q`
  - Expected: PASS

- [ ] **Step 5: 소비자 요청 문서**
  - `docs/requests/2026-10-15-wrapmp-cd91.md`의 머리 형식을 따른다.
  - 머리:
    - `# 소비자 요청: Insight-Invest 국면 모델 랩 P0a (OECD CLI KOR · S&P 500 장기 · 무위험 금리)`
    - `- 날짜: 2026-11-30`
    - `- 요청 소비자: Insight-Invest 국면 모델 랩 (docs/superpowers/specs/2026-11-27-regime-model-lab-design.md)`
    - `- 상태: 구현 (이 브랜치)`
    - `- 근거: 설계 §3.4·§8.2·§11 P0a`
  - 본문 `## 왜 필요한가`: KOR CLI가 2026-07-19 스냅샷에 멈춰 있는데 `/regime/kr`이 최신처럼 보인다. 시장 국면 모델의 원문 표본과 초과수익 계산에 S&P 500 1927~와 무위험 금리가 필요하다.
  - 본문 `## 요청 내용`: Global Constraints 표를 그대로 옮긴다.
  - 본문 `## 수집 경로`: 위 EC2 단계 4개를 적는다.

- [ ] **Step 6: 커밋**

```bash
git add src/qdata/manifest.py tests/test_regime_lab_manifest.py docs/requests/2026-11-30-insight-regime-lab-p0a.md
git commit -m "fix(oecd): CLI 수집 국가에 KOR 추가 — 2026-07-19 스냅샷에 멈춘 한국 값 복구"
```

### Task 2: 가격 종목별 시작일 + `^GSPC` 1927~ + ADR

**Files:**
- Modify: `src/qdata/manifest.py`
  - `TICKERS` 끝에 `"^GSPC"`를 추가한다.
  - `FRED_SERIES_STARTS` 아래에 `PRICE_TICKER_STARTS`를 새로 둔다.
- Modify: `src/qdata/ingest/yfinance.py` (`fetch_prices`)
- Modify: `src/qdata/cli.py:62-77` (`backfill`), `src/qdata/cli.py:100-119` (`update`)
- Create: `tests/test_price_ticker_starts.py`
- Modify: `tests/test_regime_lab_manifest.py`
- Create: `docs/adr/0038-price-ticker-starts.md` (번호는 실행 시점 최대+1)

**Interfaces:**
- Consumes: Task 1의 테스트 파일.
- Produces:
  - `manifest.PRICE_TICKER_STARTS: dict[str, str] = {"^GSPC": "1927-12-30"}`
  - `fetch_prices(root: Path, tickers: list[str], start: str, end: str | None = None, start_by_ticker: dict[str, str] | None = None) -> dict[str, Path]` — 티커마다 `(start_by_ticker or {}).get(ticker, start)`로 받는다.
  - 소비자는 `qdata_api.load_prices(["^GSPC"], fields=("adj_close",))["adj_close"]["^GSPC"]`로 지수 수준을 읽는다(`auto_adjust=True`라 지수의 Close와 같다).

- [ ] **Step 1: 실패하는 테스트** — `tests/test_price_ticker_starts.py`

```python
"""가격 수집의 종목별 시작일 — FRED start_by_series와 같은 계약."""

import pandas as pd
from click.testing import CliRunner

from qdata import cli, manifest
from qdata.ingest import yfinance as yf_ingest


class _FakeDownload:
    def __init__(self, empty=()):
        self.calls, self.empty = [], set(empty)

    def __call__(self, ticker, start=None, end=None, **_):
        self.calls.append((ticker, start))
        if ticker in self.empty:
            return pd.DataFrame()
        idx = pd.to_datetime(["2026-11-26"])
        return pd.DataFrame({"Close": [1.0], "Volume": [1]}, index=idx)


def test_fetch_prices_uses_ticker_specific_start(monkeypatch, lake_env):
    fake = _FakeDownload()
    monkeypatch.setattr(yf_ingest.yf, "download", fake)
    yf_ingest.fetch_prices(
        lake_env, ["SPY", "^GSPC"], start=manifest.START,
        start_by_ticker=manifest.PRICE_TICKER_STARTS,
    )
    assert fake.calls == [("SPY", "2006-01-01"), ("^GSPC", "1927-12-30")]


def test_update_and_backfill_pass_ticker_starts(monkeypatch, lake_env):
    seen = []
    monkeypatch.setattr(cli, "fetch_prices", lambda root, tickers, start, **kw: seen.append(kw) or {})
    monkeypatch.setattr(cli, "_rebuild_clean", lambda *a, **k: None)
    result = CliRunner().invoke(cli.main, ["update", "--source", "yfinance"])
    assert result.exit_code == 0, result.output
    assert seen[-1]["start_by_ticker"] == manifest.PRICE_TICKER_STARTS


def test_update_fails_loudly_when_index_download_is_empty(monkeypatch, lake_env):
    fake = _FakeDownload(empty={"^GSPC"})
    monkeypatch.setattr(yf_ingest.yf, "download", fake)
    result = CliRunner().invoke(cli.main, ["update", "--source", "yfinance"])
    assert result.exit_code != 0
    assert (lake_env / "raw" / "yfinance" / "SPY").is_dir()  # 앞 종목 raw는 보존된다
```

`tests/test_regime_lab_manifest.py`에 추가:

```python
def test_sp500_history_starts_in_1927():
    assert "^GSPC" in manifest.TICKERS
    assert manifest.PRICE_TICKER_STARTS == {"^GSPC": "1927-12-30"}
```

- [ ] **Step 2: 실패 확인**
  - Run: `uv run pytest tests/test_price_ticker_starts.py tests/test_regime_lab_manifest.py -q`
  - Expected: FAIL (`unexpected keyword argument 'start_by_ticker'`, `AttributeError: PRICE_TICKER_STARTS`)
  - `lake_env` fixture와 CLI `_local_root` 동작은 기존 `tests/test_cli.py`를 따른다. fixture 이름이 다르면 기존 이름으로 맞춘다.

- [ ] **Step 3: 구현**
  - `fetch_prices`에 `start_by_ticker`를 더하고 `yf.download(ticker, start=(start_by_ticker or {}).get(ticker, start), ...)`로 넘긴다.
  - `backfill`과 `update`는 `fetch_prices(root, ..., start=manifest.START, start_by_ticker=manifest.PRICE_TICKER_STARTS)`로 부른다.
  - `add`는 그대로 둔다. 사용자가 준 `--start`가 우선이다.
  - manifest 주석은 FRED 블록처럼 쓴다. 소비자와 요청 문서를 적고, 지수라 사후 수정이 없어 이른 구간을 늦게 받아도 빈티지가 섞이지 않는다고 적는다.

- [ ] **Step 4: 통과 확인**
  - Run: `uv run pytest tests/test_price_ticker_starts.py tests/test_regime_lab_manifest.py tests/test_cli.py -q`
  - Expected: PASS

- [ ] **Step 5: ADR 작성** — `docs/adr/0038-price-ticker-starts.md`
  - 형식: `# ADR-0038: 가격 수집의 종목별 시작일과 지수 티커`, `- 날짜: 2026-11-30`, `- 상태: 채택`.
  - 맥락:
    - `update`가 모든 티커를 `START`(2006)부터 다시 받는다.
    - clean은 최신 raw만 쓰므로 `qdata add --start`로 받은 과거 구간이 다음 update에서 사라진다.
  - 결정:
    - `PRICE_TICKER_STARTS`를 둔다(FRED ADR-0033과 같은 모양).
    - `^GSPC`를 manifest 티커로 넣는다.
  - 결과:
    - 일간 갱신 1콜과 약 25,000행이 늘어난다.
    - 빈 결과면 update가 실패한다(Review Focus 1).
    - `load_prices(None)` 호출처 목록을 남긴다. 아래 명령 결과를 적고, 인자 없이 부르는 곳마다 영향 여부를 쓴다.

```bash
grep -rn "load_prices(" ~/Quant/quant-data/src ~/Quant/quant-lab ~/Quant/hdrl-aa ~/Quant/Insight-Invest/server ~/Quant/Insight-Invest/scripts 2>/dev/null
```

- [ ] **Step 6: 커밋**

```bash
git add src/qdata/manifest.py src/qdata/ingest/yfinance.py src/qdata/cli.py tests/test_price_ticker_starts.py tests/test_regime_lab_manifest.py docs/adr/0038-price-ticker-starts.md
git commit -m "feat(prices): 종목별 시작일 PRICE_TICKER_STARTS + ^GSPC 1927~ (ADR-0038)"
```

### Task 3: 무위험 금리 — FRED TB3MS·DTB3, ECOS CD 91일(일·월) + ECOS 시리즈별 시작일

**Files:**
- Modify: `src/qdata/manifest.py`
  - `FRED_SERIES`에 `"TB3MS"`, `"DTB3"`를 추가한다.
  - `FRED_SERIES_STARTS`에 두 시작일을 넣는다.
  - `ECOS_SERIES`에 `cd_91d`·`cd_91d_m`을 넣는다.
  - `ECOS_SERIES_STARTS`를 새로 둔다.
- Modify: `src/qdata/ingest/ecos.py:69-89` (`fetch_ecos`)
- Modify: `src/qdata/cli.py` (`_macro_fetch_and_build`의 `fetch_ecos(root)` 호출)
- Create: `tests/test_ecos_series_starts.py`
- Modify: `tests/test_regime_lab_manifest.py`
- Modify: `docs/requests/2026-10-15-wrapmp-cd91.md` (상태 줄)

**Interfaces:**
- Consumes: 없음.
- Produces:
  - `manifest.ECOS_SERIES_STARTS: dict[str, str] = {"cd_91d": "1995-01-03", "cd_91d_m": "1991-03-01"}`
  - `fetch_ecos(root: Path, series: dict[str, tuple[str, str, str]] | None = None, start: str = manifest.ECOS_START, end: str | None = None, start_by_series: dict[str, str] | None = None) -> dict[str, Path]`
  - 소비자는 다음처럼 읽는다. 단위는 연%다.
    - `qdata_api.load_ecos(["cd_91d_m"])`
    - `qdata_api.load_fred(["TB3MS"])`
    - `qdata_api.load_fred(["DTB3"])`

- [ ] **Step 1: 실패하는 테스트** — `tests/test_ecos_series_starts.py`

```python
"""ECOS 시리즈별 시작일 — 없는 시리즈는 ECOS_START 그대로."""

from qdata import manifest
from qdata.ingest import ecos as ecos_ingest


def test_fetch_ecos_uses_series_specific_start(monkeypatch, lake_env):
    calls = []

    def fake(key, stat, item, cycle, start, end):
        import pandas as pd
        calls.append((stat, item, cycle, start))
        return pd.DataFrame({"TIME": ["199103"], "DATA_VALUE": ["1.0"]})

    monkeypatch.setattr(ecos_ingest, "ecos_api_key", lambda: "test")
    monkeypatch.setattr(ecos_ingest, "fetch_ecos_series", fake)
    series = {k: manifest.ECOS_SERIES[k] for k in ("cd_91d", "cd_91d_m", "cpi")}
    ecos_ingest.fetch_ecos(lake_env, series=series, start_by_series=manifest.ECOS_SERIES_STARTS)
    assert calls == [
        ("817Y002", "010502000", "D", "19950103"),
        ("721Y001", "2010000", "M", "199103"),
        ("901Y009", "0", "M", "200001"),
    ]
```

`tests/test_regime_lab_manifest.py`에 추가:

```python
def test_risk_free_rates_for_regime_lab():
    assert {"TB3MS", "DTB3"} <= set(manifest.FRED_SERIES)
    assert manifest.FRED_SERIES_STARTS["TB3MS"] == "1934-01-01"
    assert manifest.FRED_SERIES_STARTS["DTB3"] == "1954-01-04"
    assert manifest.ECOS_SERIES["cd_91d"] == ("817Y002", "010502000", "D")
    assert manifest.ECOS_SERIES["cd_91d_m"] == ("721Y001", "2010000", "M")
    assert manifest.ECOS_SERIES_STARTS == {"cd_91d": "1995-01-03", "cd_91d_m": "1991-03-01"}
```

CLI 경로 테스트(`tests/test_ecos_series_starts.py`에 추가): 기존 `tests/test_macro_update_cli.py`의 `fetch_ecos` 가짜 패턴으로 `macro update --source ecos`를 부르고, 넘겨진 `start_by_series`가 `manifest.ECOS_SERIES_STARTS`인지 단언한다.

- [ ] **Step 2: 실패 확인**
  - Run: `uv run pytest tests/test_ecos_series_starts.py tests/test_regime_lab_manifest.py -q`
  - Expected: FAIL

- [ ] **Step 3: 구현**
  - `fetch_ecos` 루프에서 시작일을 시리즈마다 정한다: `s = (start_by_series or {}).get(name, start)`, 그리고 `_period(s, cycle)`.
  - `_macro_fetch_and_build`는 `fetch_ecos(root, start_by_series=mf.ECOS_SERIES_STARTS)`로 부른다.
  - manifest 주석에 2026-11-30 StatisticItemList 확인과 두 요청 문서를 적는다.
  - `docs/requests/2026-10-15-wrapmp-cd91.md`의 상태를 `- 상태: 구현 (feat/regime-lab-p0a — cd_91d 일간 1995-01-03~)`으로 바꾼다.

- [ ] **Step 4: 통과 확인**
  - Run: `make test && make lint`
  - Expected: 전체 PASS, ruff 경고 없음.
  - `test_fred_starts.py`는 시리즈 3개만 부르므로 영향이 없어야 한다.

- [ ] **Step 5: (네트워크) 실측 확인 테스트** — `tests/test_ecos_series_starts.py`에 `@pytest.mark.network`를 붙인다.
  - 이름: `test_cd91_codes_return_rows_live`
  - 내용: `fetch_ecos_series(key, "817Y002", "010502000", "D", "20261101", "20261127")`와 `("721Y001", "2010000", "M", "202609", "202610")`이 둘 다 행을 돌려준다.
  - `ECOS_API_KEY`가 없으면 skip한다.
  - Run (로컬, 키 있을 때만): `uv run pytest -m network tests/test_ecos_series_starts.py -q` → PASS

- [ ] **Step 6: 커밋**

```bash
git add src/qdata/manifest.py src/qdata/ingest/ecos.py src/qdata/cli.py tests/test_ecos_series_starts.py tests/test_regime_lab_manifest.py docs/requests/2026-10-15-wrapmp-cd91.md
git commit -m "feat(rates): FRED TB3MS·DTB3 장기 시작 + ECOS CD 91일 일·월 + 시리즈별 시작일"
```

### Task 4: PR·병합 뒤 EC2 반영 확인

**Files:** 없음(확인만).

**Interfaces:**
- Produces: 아래 커버리지 기록. P0·P1a 계획이 이 값을 전제로 한다.

- [ ] **Step 1: PR 생성** (사용자가 push·PR을 요청했을 때만)
  - `gh pr create`로 연다. 제목은 `feat: 국면 모델 랩 P0a — OECD CLI KOR · S&P 500 1927~ · 무위험 금리`.
  - 본문에 요청 문서·ADR 링크와 Global Constraints 표를 넣는다.

- [ ] **Step 2: 병합 뒤 첫 평일 21:00 full 회차 로그 확인** (읽기 전용)

```bash
aws s3 ls s3://insight-invest-datalake/qdata-raw/logs/ | tail -3
```

  - 최신 로그를 받아 아래 줄을 확인한다.
    - `oecd_cli: 2 countries`
    - `prices: ... tickers`(17개 — EC2 레이크에는 manifest 밖 키 ACWI·EFA·SHY·VWEHX도 있다)
    - FRED·ECOS 우선 발행 `complete`
    - `pipeline done ... OK=1`

- [ ] **Step 3: S3 미러 커버리지 확인** (읽기 전용)

```bash
QDATA_LAKE=s3://insight-invest-datalake/qdata uv run python -c "from qdata import api; c=api.coverage(); print(c.loc[[i for i in c.index if str(i) in {'KOR','^GSPC','TB3MS','DTB3','cd_91d','cd_91d_m'}]])"
```

  - Expected:
    - `KOR` last ≥ 2026-10-01
    - `^GSPC` first 1927-12-30
    - `TB3MS` first 1934-01-01
    - `DTB3` first 1954-01-04
    - `cd_91d` first 1995-01-03
    - `cd_91d_m` first 1991-03-01
  - `coverage()`의 key가 이름이 아니라 raw 키(`817Y002_010502000`)로 나오면 그 키로 확인한다.

- [ ] **Step 4: Insight-Invest `/regime/kr` 확인**
  - 로그인한 앱에서 한국 경제 지표의 OECD CLI 카드를 본다. 기준월이 2026-07보다 최신이면 완료다.
  - 확인 결과(날짜·값)를 PR 코멘트에 남긴다. 사용자가 요청했을 때만 남긴다.
