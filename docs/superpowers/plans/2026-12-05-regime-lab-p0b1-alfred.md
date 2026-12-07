# 국면 모델 랩 P0b-1 — FRED 추가와 ALFRED 실시간 빈티지 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 국면 모델 랩 P1b·P2가 쓰는 미국 거시 시리즈 37개를 FRED 최신 뷰에 더한다. 또 미국 거시 21개 시리즈의 ALFRED 실시간 빈티지와 그 조회 API(그날 알려진 값, 관측별 첫 발표일)를 quant-data에 새로 만든다. P1b는 이 API로 감사 F3(b)(CPI·실업률 발표 시각)를 고친다.

**Architecture:**
- FRED 최신 뷰는 manifest에 시리즈와 시작일만 더한다. 기존 2d 단계(21:00 full)가 받는다.
- ALFRED는 새 원천 `fred_vintages`다. raw는 `raw/fred_vintages/{SERIES}/{asof}.parquet` 조각이다.
  - 시리즈의 첫 조각은 전체 실시간 이력이다.
  - 그 뒤에는 새 빈티지가 생긴 시리즈만, 마지막으로 본 빈티지 날짜부터 다시 받는다.
  - fredapi 0.5.2는 `realtime_end`를 버리고 페이지를 넘기지 못한다. 그래서 FRED JSON API를 `urllib`으로 직접 부른다.
- clean `fred_vintages.parquet`은 조각을 받은 순서대로 덮어 만든 구간표다. 각 조각은 자기 요청 시작일부터 그 시리즈의 진실이다.
- API 세 개를 더한다: `load_fred_vintages`, `load_fred_asof`, `load_fred_first_release`.
  - 시프트는 하지 않는다. 날짜는 미국 발표일이다.
  - 한국 시각 사용 규칙(발표일 다음 날 07:00 KST)은 소비자(Insight pit 층)가 붙인다.
- 운영은 평일 09:00 `us_morning` 회차의 새 단계 `# 4c-alfred)`다. Earnings 우선 발행 바로 뒤에 둔다. 저녁 full 회차의 시간 예산은 쓰지 않는다.

**Tech Stack:** Python 3.12, uv, click, pytest, pandas, FRED API(`fred/series/observations`, `fred/series/vintagedates`), stdlib `urllib`.

**Spec:** Insight-Invest `docs/superpowers/specs/2026-11-27-regime-model-lab-design.md`(PR #99 반영본)
- §8.2 "`fred` 시리즈 추가", "`fred_vintages`", "`fred` 장기 시작일", "시점 규칙"
- §11 P0b·P1b, §12 "미국 거시 빈티지 수집" 행, §13
- 감사 `docs/reviews/2026-12-02-regime-lab-p1a-leak-audit.md` §10 F3(b)

**Repo·브랜치:** quant-data (`JJongAchii/quant-data`). origin/main(2026-12-04 기준 `72278e5`)에서 `feat/regime-lab-p0b-alfred`를 만든다. 작업은 격리 worktree에서 한다(`~/Quant/quant-data` 정규 트리에서 하지 않는다).

**계획 묶음 (P0b):** 1 → 2 → 3 순서로 실행·병합한다.
- 1/3 이 문서 — FRED 추가 + ALFRED 빈티지 (ADR-0039). `_http.PUBLIC_AGENT`와 `get_bytes(..., agent=)`, 아침 단계 `# 4c-alfred)`를 만든다.
- 2/3 `2026-12-05-regime-lab-p0b2-public-files.md` — 기관 공개 파일 + Ken French + ADS 빈티지 (ADR-0040). 1의 `PUBLIC_AGENT`를 쓰고, `_http.get_conditional`과 robots 검사, 아침 단계 `# 4c-files)`를 만든다. 이 문서 Task 6의 단계 테스트 구간 끝 표지를 `# 4c-files)`로 바꾼다.
- 3/3 `2026-12-05-regime-lab-p0b3-sdmx-ecos.md` — OECD·ECOS·BIS·한국은행 금융불안지수 (ADR-0041). 2의 두 기능을 쓴다.

ADR 번호는 실행 시점의 최대 번호 + 1이다. 2는 1의 첫 아침 회차가 `ALFRED priority publish complete`를 찍은 뒤 병합한다(첫 백필 둘이 같은 아침에 겹치지 않게). 3은 2의 첫 아침 회차가 `Public files priority publish complete`와 `ADS vintages publish complete`를 찍은 뒤 병합한다.

## Global Constraints

- `src/qdata/api.py`의 기존 함수 서명은 바꾸지 않는다. 새 함수는 아래 세 개뿐이다.

  | 함수 | 서명 | 반환 |
  |---|---|---|
  | `load_fred_vintages` | `(series: list[str], start: str \| None = None, end: str \| None = None) -> pd.DataFrame` | long `[series, date, realtime_start, realtime_end, value]` |
  | `load_fred_asof` | `(series: list[str], asof: str, start: str \| None = None, end: str \| None = None) -> pd.DataFrame` | wide T×S, `asof`에 유효했던 값 |
  | `load_fred_first_release` | `(series: list[str], start: str \| None = None, end: str \| None = None) -> pd.DataFrame` | long `[series, date, first_release, value, in_first_vintage]` |

  - `start`·`end`는 관측일(`date`)을 자른다.
  - `realtime_end`의 `NaT`는 "아직 유효"(ALFRED `9999-12-31`)다. pandas 날짜 범위가 2262년까지라 날짜로 두지 않는다.
  - 레이크에 없는 시리즈는 세 함수 모두 `KeyError`다(`load_fred`와 같다).
- raw는 불변이다. 같은 asof 재실행만 덮어쓴다. clean은 raw만으로 다시 만들 수 있어야 한다. 레이크 데이터 파일은 커밋하지 않는다.
- 새 원천 디렉터리는 `raw/fred_vintages/`다. `raw/fred/` 아래에 두지 않는다. raw 디렉터리가 곧 등록부라, `raw/fred/` 안의 디렉터리는 FRED 시리즈로 읽혀 2d 단계를 깨뜨린다.
- 새 HTTP 요청에는 연락처 없는 User-Agent `qdata/0.3`만 보낸다(2026-12-05 FRED API가 이 값으로 응답함을 확인).
  - `_http.user_agent()`는 소유자 이메일을 싣는다. SEC 밖의 원천에는 쓰지 않는다.
- FRED 키는 요청 URL 쿼리에만 들어간다.
  - 예외·로그에 나가는 URL은 모두 `_http.redact()`를 거친다.
  - CLI 오류 메시지에는 URL을 넣지 않는다(`macro` 명령과 같은 방식).
- 새 의존성은 없다(stdlib `urllib`·`json`만 쓴다). EC2 `ii-venv`는 의존성을 다시 풀지 않으므로 이 조건이 중요하다.
- Insight-Invest `QDATA_REF`(API 이미지의 고정 SHA)는 바꾸지 않는다. 엔진은 EC2 `ii-venv`의 편집 설치로 새 함수를 읽는다.
- manifest에 넣는 값은 정확히 아래와 같다. 시작일은 2026-12-04 FRED `series` 응답의 `observation_start`다.

  | 구분 | 시리즈 | `FRED_SERIES_STARTS` |
  |---|---|---|
  | 침체·활동 | `SAHMREALTIME` | `"1959-12-01"` |
  | | `RECPROUSM156N` | `"1967-06-01"` |
  | | `JHGDPBRINDX` | `"1967-10-01"` |
  | | `CFNAI` | `"1967-03-01"` |
  | | `CFNAIMA3` | `"1967-05-01"` |
  | | `CFNAIDIFF` | `"1967-05-01"` |
  | | `IURSA` | `"1971-01-02"` |
  | | `INDPRO` | `"1919-01-01"` |
  | 금융 여건 | `NFCI` | `"1971-01-08"` |
  | | `ANFCI` | `"1971-01-08"` |
  | | `STLFSI4` | `"1993-12-31"` |
  | 금리·스프레드 | `GS10` | `"1953-04-01"` |
  | | `T10YIE` | `"2003-01-02"` |
  | | `BAA10Y` | `"1986-01-02"` |
  | | `BAA` | `"1919-01-01"` |
  | | `AAA` | `"1919-01-01"` |
  | | `CPF3M` | `"1997-01-01"` |
  | | `TEDRATE` (2022-01-21 종료 계열) | `"1986-01-02"` |
  | 생산·소득 | `GDPC1` | `"1947-01-01"` |
  | | `A261RX1Q020SBEA` (실질 GDI) | `"1947-01-01"` |
  | | `A713RX1Q020SBEA` (실질 최종 국내수요) | `"1947-01-01"` |
  | | `GNPC96` | `"1947-01-01"` |
  | | `W875RX1` | `"1959-01-01"` |
  | | `CE16OV` | `"1948-01-01"` |
  | | `PCEC96` | `"2007-01-01"` |
  | | `CMRMTSPL` | `"1967-01-01"` |
  | 물가·선행 | `CPIAUCNS` | `"1913-01-01"` |
  | | `G7LOLITOAASTSAM` (G7 CLI) | `"1959-01-01"` |
  | G10 환율 (H.10) | `DEXJPUS`, `DEXUSUK`, `DEXCAUS`, `DEXSZUS`, `DEXUSAL`, `DEXUSNZ`, `DEXSDUS`, `DEXNOUS` | 각 `"1971-01-04"` |
  | | `DEXUSEU` | `"1999-01-04"` |
  | 기존 시리즈 시작 앞당김 | `T10Y3M` | `"1982-01-04"` |
  | | `DGS10` | `"1962-01-02"` |

  - 새 시리즈는 37개다. `TB3MS`는 P0a에 이미 있다.
  - `W875RX1`·`CE16OV`·`PCEC96`·`CMRMTSPL`은 설계 §8.2 목록에 없다. 카탈로그 `jpm_gtm_monitor`(P2)가 이 넷의 빈티지를 입력으로 적고 있어 더한다(§13: FRED 목록 확정은 빌더 몫).
  - 새 상수 `FRED_VINTAGE_SERIES`(21개, 이 순서 — F3(b)에 쓰는 시리즈가 앞이다):
    `UNRATE, PAYEMS, CE16OV, INDPRO, W875RX1, PCEC96, CMRMTSPL, CPIAUCSL, CPIAUCNS, CFNAI, CFNAIMA3, CFNAIDIFF, NFCI, ANFCI, STLFSI4, RECPROUSM156N, IURSA, GDPC1, GNPC96, A261RX1Q020SBEA, A713RX1Q020SBEA`
- ALFRED 요청 상수 (`src/qdata/ingest/alfred.py`):
  - `BASE = "https://api.stlouisfed.org/fred"`
  - `FULL_HISTORY = "1776-07-04"` (ALFRED의 최소 실시간 날짜)
  - `OPEN_END = "9999-12-31"`
  - `PAGE_LIMIT = 100_000` (FRED 최대값)
  - `PAUSE_SEC = 0.5` (FRED 한도 분당 120회의 절반)
  - 요청은 `file_type=json`, `realtime_end=9999-12-31`, 기본 정렬(관측일 오름차순)이다.
- 2026-12-04~05 확인한 ALFRED 동작 (테스트의 근거):
  - 응답의 `realtime_start`는 요청한 `realtime_start`로 잘린다. 그 날짜에 이미 유효하던 값도 시작이 요청일로 나온다.
  - 값 `"."`은 결측이다. CPIAUCSL 2025-10분은 2025-12-18부터 `"."`이다(셧다운으로 미수집).
  - `series/vintagedates?realtime_start=X`는 X를 포함해 그 뒤의 빈티지 날짜를 준다.
  - (2026-12-07 확인) X 뒤에 빈티지가 하나도 없으면 빈 목록이 아니라 HTTP 500(`Internal Server Error`)을 준다. 다시 물어도 같다.
  - (2026-12-07 확인) X가 FRED 기준 오늘(미국 중부 날짜)보다 뒤면 HTTP 400이다. `series/observations`도 같다.
  - 그래서 새 빈티지 확인은 늘 이미 본 빈티지 L부터 묻는다(L+1일이 아니다). L은 FRED가 그 시리즈에 이미 낸 날짜라 범위가 비거나 미래가 되지 않는다.
  - 첫 빈티지와 전체 실시간 이력 행 수:

    | 시리즈 | 첫 빈티지 | 행 | 시리즈 | 첫 빈티지 | 행 |
    |---|---|---|---|---|---|
    | UNRATE | 1960-03-15 | 2,200 | CFNAIMA3 | 2011-05-23 | 18,966 |
    | PAYEMS | 1955-05-06 | 13,694 | CFNAIDIFF | 2012-06-25 | 25,103 |
    | CE16OV | 1961-02-09 | 5,812 | NFCI | 2011-05-25 | 942,576 |
    | INDPRO | 1927-01-26 | 40,668 | ANFCI | 2011-05-25 | 1,062,268 |
    | W875RX1 | 2010-05-28 | 6,292 | STLFSI4 | 2022-11-10 | 326,227 |
    | PCEC96 | 1979-11-19 | 8,595 | RECPROUSM156N | 2012-09-04 | 91,788 |
    | CMRMTSPL | 2013-06-14 | 4,085 | IURSA | 2009-09-10 | 3,792 |
    | CPIAUCSL | 1972-07-21 | 3,364 | GDPC1 | 1991-12-04 | 4,427 |
    | CPIAUCNS | 1949-03-24 | 2,527 | GNPC96 | 1958-12-21 | 5,976 |
    | CFNAI | 2011-05-23 | 24,528 | A261RX1Q020SBEA | 2013-02-28 | 2,336 |
    | | | | A713RX1Q020SBEA | 2013-02-28 | 2,221 |

    합계 약 2.6백만 행이다.
- 네트워크를 타는 테스트에는 `@pytest.mark.network`를 붙이고, 키가 없으면 `pytest.skip`한다.
- 검증 명령은 `make test`(`uv run pytest -m "not network"`)와 `make lint`다.
- 문서:
  - 소비자 요청 `docs/requests/2026-12-05-insight-regime-lab-p0b-fred.md`
  - ADR-0039 `docs/adr/0039-alfred-realtime-vintages.md`. 2026-12-04 기준 다음 번호가 0039다. 0027은 미병합 브랜치에만 있으니 쓰지 않는다.
  - CLAUDE.md·README의 명령·API·레이아웃 절
- 커밋은 conventional commits + 한국어 본문이다.
- EC2 반영은 병합 뒤 회차의 `git pull`로 된다. 수동 EC2 명령, 새 스케줄, 새 SSM 키는 없다(FRED 키는 이미 SSM에 있다).
- 저녁 bulk clean sync 명령(`qdata sync --exclude ecos --exclude fred ...`)은 바꾸지 않는다. 여러 테스트가 그 문자열을 고정한다. 저녁 회차가 아침에 만든 `fred_vintages.parquet`을 한 번 더 올리지만 내용은 같다.
- 21:00 full 회차의 2d 단계는 시리즈가 37개 늘어 약 1분 길어진다(시리즈당 요청 1회). 회차 여유는 7~14분이다.

## Review Focus

1. **같은 날 두 번 돌 때.** 회차 재시작이나 수동 재실행이 같은 asof 파일을 덮는다.
   - 마지막으로 본 빈티지는 **오늘보다 앞선 raw 파일**에서만 계산한다. 그래서 재실행은 같은 시작일로 다시 받고, 덮어쓴 파일은 앞 파일의 상위 집합이다.
   - Task 2에 테스트를 둔다.
2. **페이지를 넘기는 사이에 시리즈가 갱신될 때.** 첫 페이지와 뒤 페이지의 `count`가 다르면 조각이 섞인다.
   - 조각 전체를 한 번 다시 받고, 또 다르면 실패로 올린다(Task 2).
3. **결측 `"."`과 너무 이른 asof.**
   - `"."`은 NaN으로 남긴다. 앞 값으로 채우지 않는다.
   - `load_fred_asof`는 asof가 시리즈 첫 빈티지보다 이르면 `KeyError`를 낸다. 빈 열을 "아직 발표 전"으로 오해하게 두지 않는다.
   - `load_fred_first_release`는 NaN 구간을 건너뛴다(Task 4).
4. **첫 백필이 15분 상한에 걸릴 때.**
   - 시리즈마다 raw를 따로 쓰므로 끝낸 시리즈는 남는다. raw가 없는 시리즈는 다음 회차가 백필한다.
   - Task 2에 "raw 없는 시리즈는 백필, 있는 시리즈는 증분" 테스트를 둔다. Task 7에서 로컬 백필 시간을 잰다.
5. **최신 뷰 시작일 앞당김(`T10Y3M`·`DGS10`)이 다른 소비자에게 주는 영향.**
   - 2026-12-05 grep: Insight-Invest 코드는 두 시리즈를 읽지 않는다. hdrl-aa는 `load_fred(..., start=base["data_start"])`로 잘라 읽는다. quant-lab 코드에는 없다.
   - Task 1에서 다시 grep해 요청 문서에 남긴다.

---

### Task 1: FRED 최신 뷰 37개 + 장기 시작일 + 소비자 요청 문서

**Files:**
- Modify: `src/qdata/manifest.py` (`FRED_SERIES` 28-52, `FRED_SERIES_STARTS` 59-71)
- Modify: `tests/test_regime_lab_manifest.py`
- Create: `docs/requests/2026-12-05-insight-regime-lab-p0b-fred.md`

**Interfaces:**
- Consumes: 없음.
- Produces: `manifest.FRED_SERIES`(기존 18 + 37 = 55개), `manifest.FRED_SERIES_STARTS`(Global Constraints 표). 다음 full 회차부터 기존 2d 단계가 받는다.

- [ ] **Step 1: 실패하는 테스트** — `tests/test_regime_lab_manifest.py`에 더한다.

```python
P0B_FRED_STARTS = {
    "SAHMREALTIME": "1959-12-01", "RECPROUSM156N": "1967-06-01", "JHGDPBRINDX": "1967-10-01",
    "CFNAI": "1967-03-01", "CFNAIMA3": "1967-05-01", "CFNAIDIFF": "1967-05-01",
    "IURSA": "1971-01-02", "INDPRO": "1919-01-01", "NFCI": "1971-01-08", "ANFCI": "1971-01-08",
    "STLFSI4": "1993-12-31", "GS10": "1953-04-01", "T10YIE": "2003-01-02", "BAA10Y": "1986-01-02",
    "BAA": "1919-01-01", "AAA": "1919-01-01", "CPF3M": "1997-01-01", "TEDRATE": "1986-01-02",
    "GDPC1": "1947-01-01", "A261RX1Q020SBEA": "1947-01-01", "A713RX1Q020SBEA": "1947-01-01",
    "GNPC96": "1947-01-01", "W875RX1": "1959-01-01", "CE16OV": "1948-01-01",
    "PCEC96": "2007-01-01", "CMRMTSPL": "1967-01-01", "CPIAUCNS": "1913-01-01",
    "G7LOLITOAASTSAM": "1959-01-01",
    "DEXJPUS": "1971-01-04", "DEXUSUK": "1971-01-04", "DEXCAUS": "1971-01-04",
    "DEXSZUS": "1971-01-04", "DEXUSAL": "1971-01-04", "DEXUSNZ": "1971-01-04",
    "DEXSDUS": "1971-01-04", "DEXNOUS": "1971-01-04", "DEXUSEU": "1999-01-04",
}


def test_p0b_fred_series_and_starts():
    assert len(P0B_FRED_STARTS) == 37
    assert set(P0B_FRED_STARTS) <= set(manifest.FRED_SERIES)
    for sid, start in P0B_FRED_STARTS.items():
        assert manifest.FRED_SERIES_STARTS[sid] == start, sid
    assert manifest.FRED_SERIES_STARTS["T10Y3M"] == "1982-01-04"
    assert manifest.FRED_SERIES_STARTS["DGS10"] == "1962-01-02"
    assert len(manifest.FRED_SERIES) == len(set(manifest.FRED_SERIES)) == 55
```

- [ ] **Step 2: 실패 확인**
  - Run: `uv run pytest tests/test_regime_lab_manifest.py -q`
  - Expected: FAIL (`KeyError` 또는 assertion)

- [ ] **Step 3: manifest에 더한다**
  - `FRED_SERIES` 끝에 Global Constraints 표의 구분 순서대로 더한다. 묶음마다 한 줄 주석으로 쓰는 모델과 요청 문서를 적는다(예: `# 국면 모델 랩 P1b 침체·활동 — docs/requests/2026-12-05-insight-regime-lab-p0b-fred.md`).
  - `FRED_SERIES_STARTS`에 37개와 `T10Y3M`·`DGS10`을 더한다.
  - 주석에 이렇게 적는다: 사후 수정되는 시리즈(CFNAI·NFCI·GDP 등)도 `fred`는 "최신 확정값 뷰"(ADR-0021)이고, 발표 당시 값은 `fred_vintages`(ADR-0039)가 맡는다. ADR-0033의 "사후 수정 없는 시리즈만 이른 시작" 문장과 어긋나 보이지 않게 하는 주석이다.

- [ ] **Step 4: 통과 확인**
  - Run: `uv run pytest tests/test_regime_lab_manifest.py tests/test_fred_starts.py tests/test_fred_priority.py -q`
  - Expected: PASS

- [ ] **Step 5: 다른 소비자 확인**

```bash
grep -rn --include=*.py -e T10Y3M -e DGS10 ~/Quant/Insight-Invest/server ~/Quant/Insight-Invest/scripts ~/Quant/hdrl-aa/src ~/Quant/quant-lab | grep -v -e /tests/ -e /.venv/
```

  - Expected: hdrl-aa `dataset.py`의 `load_fred(..., start=...)` 호출 말고는 결과가 없다.
  - 다른 결과가 나오면 요청 문서 `## 영향`에 적고 PR 본문에도 올린다.

- [ ] **Step 6: 소비자 요청 문서**
  - `docs/requests/2026-11-30-insight-regime-lab-p0a.md`의 머리 형식을 따른다.
  - 머리:
    - `# 소비자 요청: Insight-Invest 국면 모델 랩 P0b-1 (FRED 37개 · ALFRED 빈티지 21개)`
    - `- 날짜: 2026-12-05`
    - `- 요청 소비자: Insight-Invest 국면 모델 랩 (docs/superpowers/specs/2026-11-27-regime-model-lab-design.md)`
    - `- 상태: 구현 (이 브랜치)`
    - `- 근거: 설계 §8.2·§11 P0b, 감사 F3(b)`
  - `## 왜 필요한가`:
    - P1b 침체·스트레스 모델의 입력 대부분이 레이크에 없다(설계 §3.4).
    - 감사 F3(b): CPI '다음 달 20일'·실업률 '다음 달 12일' 규칙보다 실제 발표가 늦은 달이 많다. BLS 보도자료 원본 393개월과 ALFRED 첫 발표일이 모두 일치함을 확인했다. 그래서 발표 당시 값과 첫 발표일이 필요하다.
  - `## 요청 내용`: Global Constraints의 manifest 표와 `FRED_VINTAGE_SERIES`.
  - `## 수집 경로`: 최신 뷰는 full 2d, 빈티지는 us_morning `# 4c-alfred)`(Task 6).
  - `## 영향`: Step 5 결과.

- [ ] **Step 7: 커밋**

```bash
git add src/qdata/manifest.py tests/test_regime_lab_manifest.py docs/requests/2026-12-05-insight-regime-lab-p0b-fred.md
git commit -m "feat(fred): 국면 모델 랩 P1b·P2 입력 37개 시리즈와 장기 시작일"
```

### Task 2: ALFRED 조각 수집기

**Files:**
- Modify: `src/qdata/ingest/_http.py`
- Create: `src/qdata/ingest/alfred.py`
- Modify: `src/qdata/ingest/__init__.py` (import + `__all__`)
- Test: `tests/test_alfred_ingest.py`

**Interfaces:**
- Consumes: `settings.fred_api_key()`, `store.write_raw_snapshot(root, source, key, df, asof)`.
- Produces:
  - `_http.PUBLIC_AGENT = "qdata/0.3"`
  - `_http.get_bytes(url: str, timeout: int = 300, missing_codes: tuple[int, ...] = (404,), *, agent: str | None = None) -> bytes` — `agent`가 None이면 지금처럼 `user_agent()`를 쓴다.
  - `alfred.SOURCE = "fred_vintages"`
  - `alfred.parse_observations(rows: list[dict], requested: str) -> pd.DataFrame`
    - 열: `date, realtime_start, realtime_end, value, requested_realtime_start`
    - 날짜 열은 datetime64[ns], `value`는 float64다.
    - `"."` → NaN, `"9999-12-31"` → NaT.
  - `alfred.last_seen_vintage(root: Path, series_id: str, today: str) -> pd.Timestamp | None` — stem이 `today`보다 앞선 raw 파일들의 `realtime_start` 최댓값. 그런 파일이 없으면 None.
  - `alfred.vintage_dates_since(series_id: str, since: str) -> list[str]`
  - `alfred.fetch_slice(series_id: str, realtime_start: str) -> pd.DataFrame` — 페이지를 모두 받아 `parse_observations` 결과를 돌려준다.
  - `alfred.fetch_fred_vintages(root: Path, series_ids: list[str], today: str | None = None) -> dict[str, Path | None]`
    - 시리즈별 새 조각 경로를 돌려준다. 새 빈티지가 없으면 None이다.
    - 실패한 시리즈가 있으면 나머지를 다 돈 뒤 `RuntimeError("ALFRED 실패: [...]")`를 낸다. 메시지에는 시리즈 이름만 넣는다.
  - 요청은 모듈 안의 `_get_json(path: str, **params) -> dict` 하나로만 나간다. 테스트는 이 함수를 바꿔 끼운다.

시리즈마다 이렇게 정한다(서명만으로 정해지지 않는 부분):

```text
L = last_seen_vintage(root, sid, today)        # 오늘 파일은 보지 않는다
if L is None:
    R = FULL_HISTORY                           # 첫 조각: 전체 실시간 이력
else:
    if not [d for d in vintage_dates_since(sid, L) if d > L]:  # 새 빈티지 없음 — L부터 묻는다(빈 범위 500·미래 400 회피)
        return None
    R = L                                      # 마지막으로 본 빈티지 날짜부터 다시 — 그날 늦게 들어온 정정도 잡는다
write_raw_snapshot(root, SOURCE, sid, fetch_slice(sid, R), today)
```

- `fetch_slice`는 `offset=0`부터 `PAGE_LIMIT`씩 받는다. 페이지마다 `count`가 첫 페이지와 같아야 하고, 끝에 행 수가 `count`와 같아야 한다.
  - 어긋나면 조각 전체를 한 번 다시 받는다. 또 어긋나면 `RuntimeError`다.
- `_get_json`은 `get_bytes(url, timeout=120, agent=PUBLIC_AGENT)`로 받은 뒤 `PAUSE_SEC`만큼 쉰다.

- [ ] **Step 1: 실패하는 테스트** — `tests/test_alfred_ingest.py`
  - 가짜 FRED: `_get_json`을 `(path, params)`로 응답을 고르고 호출을 기록하는 함수로 바꿔 끼운다.
  - 조각 raw는 `write_raw_snapshot(lake_env, "fred_vintages", sid, parse_observations(...), asof)`로 심는다.

```python
def _obs(date, rs, re, value):
    return {"date": date, "realtime_start": rs, "realtime_end": re, "value": value}


def test_parse_observations_keeps_missing_and_open_end():
    df = alfred.parse_observations(
        [_obs("2025-10-01", "2025-12-18", "9999-12-31", "."),
         _obs("2025-09-01", "2025-10-24", "9999-12-31", "100.5")],
        requested="2025-10-01",
    )
    assert list(df.columns) == [
        "date", "realtime_start", "realtime_end", "value", "requested_realtime_start"]
    assert np.isnan(df.loc[0, "value"]) and pd.isna(df.loc[0, "realtime_end"])
    assert df.loc[1, "value"] == 100.5
    assert (df["requested_realtime_start"] == pd.Timestamp("2025-10-01")).all()


def test_first_run_backfills_full_history_across_pages(lake_env, monkeypatch, fake_fred):
    monkeypatch.setattr(alfred, "PAGE_LIMIT", 2)
    fake_fred.observations("UNRATE", count=3)                     # 3행, 2쪽
    out = alfred.fetch_fred_vintages(lake_env, ["UNRATE"], today="2026-12-05")
    calls = fake_fred.calls("series/observations")
    assert [c["offset"] for c in calls] == [0, 2]
    assert all(c["realtime_start"] == "1776-07-04" and c["realtime_end"] == "9999-12-31"
               for c in calls)
    assert fake_fred.calls("series/vintagedates") == []
    df = pd.read_parquet(out["UNRATE"])
    assert len(df) == 3 and out["UNRATE"].name == "2026-12-05.parquet"
    assert (df["requested_realtime_start"] == pd.Timestamp("1776-07-04")).all()


def test_incremental_refetches_from_last_seen_vintage(lake_env, fake_fred):
    seed_slice(lake_env, "UNRATE", asof="2026-12-01", max_realtime_start="2026-11-06")
    fake_fred.vintage_dates("UNRATE", since="2026-11-06", dates=["2026-11-06", "2026-12-04"])
    fake_fred.observations("UNRATE", count=2)
    out = alfred.fetch_fred_vintages(lake_env, ["UNRATE"], today="2026-12-05")
    assert fake_fred.calls("series/observations")[0]["realtime_start"] == "2026-11-06"
    assert out["UNRATE"].name == "2026-12-05.parquet"


def test_no_new_vintage_writes_nothing(lake_env, fake_fred):
    seed_slice(lake_env, "UNRATE", asof="2026-12-01", max_realtime_start="2026-11-06")
    fake_fred.vintage_dates("UNRATE", since="2026-11-06", dates=["2026-11-06"])
    assert alfred.fetch_fred_vintages(lake_env, ["UNRATE"], today="2026-12-05") == {"UNRATE": None}
    assert fake_fred.calls("series/observations") == []
    assert not (lake_env / "raw/fred_vintages/UNRATE/2026-12-05.parquet").exists()


def test_same_day_rerun_uses_only_files_before_today(lake_env, fake_fred):
    seed_slice(lake_env, "UNRATE", asof="2026-12-01", max_realtime_start="2026-11-06")
    seed_slice(lake_env, "UNRATE", asof="2026-12-05", max_realtime_start="2026-12-04")
    fake_fred.vintage_dates("UNRATE", since="2026-11-06", dates=["2026-11-06", "2026-12-04"])
    fake_fred.observations("UNRATE", count=2)
    alfred.fetch_fred_vintages(lake_env, ["UNRATE"], today="2026-12-05")
    assert fake_fred.calls("series/observations")[0]["realtime_start"] == "2026-11-06"


def test_new_series_backfills_while_others_increment(lake_env, fake_fred):
    seed_slice(lake_env, "UNRATE", asof="2026-12-01", max_realtime_start="2026-11-06")
    fake_fred.vintage_dates("UNRATE", since="2026-11-06", dates=["2026-11-06"])
    fake_fred.observations("NFCI", count=2)
    out = alfred.fetch_fred_vintages(lake_env, ["UNRATE", "NFCI"], today="2026-12-05")
    assert out["UNRATE"] is None and out["NFCI"] is not None
    assert fake_fred.calls("series/observations")[0]["realtime_start"] == "1776-07-04"


def test_page_count_change_retries_once_then_fails(lake_env, monkeypatch, fake_fred):
    monkeypatch.setattr(alfred, "PAGE_LIMIT", 2)
    fake_fred.observations("UNRATE", count=3, count_on_later_pages=4)
    with pytest.raises(RuntimeError, match="UNRATE"):
        alfred.fetch_fred_vintages(lake_env, ["UNRATE"], today="2026-12-05")
    assert [c["offset"] for c in fake_fred.calls("series/observations")].count(0) == 2


def test_one_failed_series_keeps_the_others(lake_env, fake_fred):
    fake_fred.fail("UNRATE", HttpError(400, "https://x?series_id=UNRATE&api_key=SECRET"))
    fake_fred.observations("PAYEMS", count=2)
    with pytest.raises(RuntimeError) as e:
        alfred.fetch_fred_vintages(lake_env, ["UNRATE", "PAYEMS"], today="2026-12-05")
    assert "UNRATE" in str(e.value) and "SECRET" not in str(e.value)
    assert (lake_env / "raw/fred_vintages/PAYEMS/2026-12-05.parquet").exists()


def test_get_bytes_sends_the_given_agent_without_contact(monkeypatch):
    seen = {}

    def fake_urlopen(req, timeout):
        seen["ua"] = req.get_header("User-agent")
        return io.BytesIO(b"{}")   # 컨텍스트 매니저로 쓰이므로 필요하면 감싼다

    monkeypatch.setattr(_http.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(_http, "contact_email", lambda: pytest.fail("이메일을 읽으면 안 된다"))
    monkeypatch.setattr(_http, "THROTTLE_SEC", 0)
    _http.get_bytes("https://api.stlouisfed.org/fred/x", agent=_http.PUBLIC_AGENT)
    assert seen["ua"] == "qdata/0.3"
```

  - `fake_fred`·`seed_slice`는 이 파일의 픽스처·도우미다. `seed_slice`는 `realtime_start` 최댓값이 주어진 날짜인 조각 두세 행을 심는다.

- [ ] **Step 2: 실패 확인**
  - Run: `uv run pytest tests/test_alfred_ingest.py -q`
  - Expected: FAIL (`ModuleNotFoundError: qdata.ingest.alfred`)

- [ ] **Step 3: `_http.get_bytes`에 `agent`를 더하고 `PUBLIC_AGENT`를 둔다**
  - 헤더는 `{"User-Agent": agent or user_agent()}`다. 기존 호출자(SEC·FINRA·Nasdaq·Massive)는 바뀌지 않는다.
  - 모듈 독스트링에 한 줄을 더한다: SEC 밖의 새 원천은 연락처 없는 `PUBLIC_AGENT`를 쓴다(개인 정보를 보내지 않는다).

- [ ] **Step 4: `ingest/alfred.py`를 Interfaces대로 만든다**
  - URL은 `f"{BASE}/{path}?{urlencode(params | {'api_key': key, 'file_type': 'json'})}"`다.
  - 예외를 다시 올릴 때 URL이 필요하면 `redact()`만 쓴다.
  - 실패 목록에는 시리즈 이름과 예외 종류만 남긴다.

- [ ] **Step 5: 통과 확인**
  - Run: `uv run pytest tests/test_alfred_ingest.py tests/test_public_api.py -q`
  - Expected: PASS

- [ ] **Step 6: 커밋**

```bash
git add src/qdata/ingest/_http.py src/qdata/ingest/alfred.py src/qdata/ingest/__init__.py tests/test_alfred_ingest.py
git commit -m "feat(alfred): FRED 실시간 빈티지 조각 수집기 — 첫 회 전체 이력, 이후 마지막 빈티지부터"
```

### Task 3: clean 구간표

**Files:**
- Create: `src/qdata/store/fred_vintages.py`
- Modify: `src/qdata/store/__init__.py`
- Test: `tests/test_fred_vintages_store.py`

**Interfaces:**
- Consumes: raw 조각 스키마(Task 2 `parse_observations`), `lake.list_keys`, `lake.write_clean`.
- Produces:
  - `merge_vintage_slices(slices: list[pd.DataFrame]) -> pd.DataFrame` — 한 시리즈의 조각(asof 오름차순)을 받아 `[date, realtime_start, realtime_end, value]`를 `[date, realtime_start]` 순으로 돌려준다.
  - `build_clean_fred_vintages(root: Path) -> Path`
    - 출력: `clean/fred_vintages.parquet`, 열 `[series, date, realtime_start, realtime_end, value]`, `[series, date, realtime_start]` 정렬.
    - 시리즈마다 raw 파일 전부를 stem 순으로 읽어 합친다.
    - raw가 없으면 `FileNotFoundError`다(hydrate가 건너뛸 수 있게).
    - 모듈 최상단에서 pandas·pyarrow 밖의 서드파티를 import하지 않는다.

합치는 규칙(서명만으로 정해지지 않는 알고리즘):

```text
acc = 빈 표
for s in slices:                                       # asof 오름차순
    R = s.requested_realtime_start (조각 안에서 하나)
    s.realtime_start < R 인 행이 있으면 ValueError      # API 계약 위반
    acc = acc[acc.realtime_start < R]                   # R부터는 새 조각이 진실
    acc.realtime_end = min(acc.realtime_end, R - 1일)   # 열린 구간(NaT)도 R - 1일로 닫는다
    acc = acc + s
(date, realtime_start)로 정렬
같은 date에서 앞 행과 값이 같고(NaN끼리도 같다) 앞 행 realtime_end + 1일 == realtime_start 이면 한 구간으로 합친다
같은 date에서 앞 행 realtime_end가 NaT이거나 다음 행 realtime_start 이상이면 ValueError("겹치는 구간")
```

- [ ] **Step 1: 실패하는 테스트** — `tests/test_fred_vintages_store.py`
  - `slice_(R, rows)`는 `[(date, realtime_start, realtime_end, value), ...]`로 조각 DataFrame을 만드는 도우미다. `None`은 NaT다.

```python
FULL = "1776-07-04"


def test_unchanged_value_continues_across_slices():
    out = merge_vintage_slices([
        slice_(FULL, [("2020-01-01", "2020-02-07", None, 3.6)]),
        slice_("2020-03-06", [("2020-01-01", "2020-03-06", None, 3.6)]),
    ])
    assert rows(out) == [("2020-01-01", "2020-02-07", None, 3.6)]


def test_revision_closes_the_old_interval():
    out = merge_vintage_slices([
        slice_(FULL, [("2020-01-01", "2020-02-07", None, 3.6)]),
        slice_("2020-03-06", [("2020-01-01", "2020-03-06", None, 3.5)]),
    ])
    assert rows(out) == [("2020-01-01", "2020-02-07", "2020-03-05", 3.6),
                         ("2020-01-01", "2020-03-06", None, 3.5)]


def test_date_missing_from_later_slice_is_closed_before_it():
    out = merge_vintage_slices([
        slice_(FULL, [("2020-01-01", "2020-02-07", None, 3.6),
                      ("2020-02-01", "2020-03-06", None, 3.5)]),
        slice_("2020-04-03", [("2020-01-01", "2020-04-03", None, 3.6)]),
    ])
    assert ("2020-02-01", "2020-03-06", "2020-04-02", 3.5) in rows(out)


def test_full_history_refresh_replaces_everything():
    refreshed = [("2020-01-01", "2020-02-10", None, 3.7)]
    out = merge_vintage_slices([
        slice_(FULL, [("2020-01-01", "2020-02-07", None, 3.6)]),
        slice_(FULL, refreshed),
    ])
    assert rows(out) == refreshed


def test_missing_values_are_kept_and_merged():
    out = merge_vintage_slices([
        slice_(FULL, [("2025-10-01", "2025-12-18", None, np.nan)]),
        slice_("2026-01-13", [("2025-10-01", "2026-01-13", None, np.nan)]),
    ])
    assert len(out) == 1 and np.isnan(out["value"].iloc[0])
    assert out["realtime_start"].iloc[0] == pd.Timestamp("2025-12-18")


def test_rows_before_the_requested_start_are_rejected():
    with pytest.raises(ValueError):
        merge_vintage_slices([slice_("2020-03-06", [("2020-01-01", "2020-02-07", None, 3.6)])])


def test_build_writes_sorted_long_table(lake_env):
    seed_raw(lake_env, "UNRATE", "2026-12-01", FULL, [("2020-01-01", "2020-02-07", None, 3.6)])
    seed_raw(lake_env, "CPIAUCSL", "2026-12-01", FULL, [("2025-10-01", "2025-12-18", None, np.nan)])
    path = build_clean_fred_vintages(lake_env)
    df = pd.read_parquet(path)
    assert list(df.columns) == ["series", "date", "realtime_start", "realtime_end", "value"]
    assert list(df["series"]) == ["CPIAUCSL", "UNRATE"]
    assert df["realtime_end"].isna().all()
```

- [ ] **Step 2: 실패 확인**
  - Run: `uv run pytest tests/test_fred_vintages_store.py -q`
  - Expected: FAIL (import 오류)

- [ ] **Step 3: `store/fred_vintages.py`를 만들고 `store/__init__.py`에서 내보낸다**
  - 합치기는 벡터 연산으로 한다(시리즈 하나가 백만 행이다). 같은 date 안의 비교는 정렬 뒤 `shift`로 한다.

- [ ] **Step 4: 통과 확인**
  - Run: `uv run pytest tests/test_fred_vintages_store.py tests/test_public_api.py -q`
  - Expected: PASS

- [ ] **Step 5: 커밋**

```bash
git add src/qdata/store/fred_vintages.py src/qdata/store/__init__.py tests/test_fred_vintages_store.py
git commit -m "feat(alfred): 빈티지 조각을 구간표로 합치는 clean 빌더"
```

### Task 4: 조회 API 3개 + coverage + DuckDB 뷰

**Files:**
- Modify: `src/qdata/api.py` (새 함수 3개, `coverage()` 튜플 1022-1033)
- Modify: `src/qdata/__init__.py` (import + `__all__`)
- Modify: `src/qdata/store/lake.py` (`connect()`의 `views`에 `"fred_vintages"`)
- Test: `tests/test_api_fred_vintages.py`

**Interfaces:**
- Consumes: `clean/fred_vintages.parquet`(Task 3).
- Produces: Global Constraints의 세 서명. 그리고 `coverage()`의 `("fred_vintages", "fred_vintages", "series", "value", "realtime_start")` 행. 이 행의 first·last는 관측일이 아니라 빈티지 날짜 범위다.

동작:
- 세 함수 모두 `_read_clean(lake_root(), "fred_vintages", "qdata alfred update", filters=[("series", "in", series)])`로 읽는다.
- `load_fred_asof`:
  - `realtime_start <= asof`이고 (`realtime_end`가 NaT이거나 `>= asof`)인 행을 고른다.
  - 결과를 date × series로 펼친다. 열 순서는 호출자 순서다.
  - asof가 어느 시리즈의 첫 빈티지보다 이르면 `KeyError(f"{sid}: {asof} 이전 빈티지 없음 — 첫 빈티지 {first:%Y-%m-%d}")`다.
  - 독스트링에 적는다: 날짜는 미국 발표일이다. 미국 지표는 08:30 ET(한국 시각 같은 날 밤)에 나온다. 한국 판정에는 소비자가 발표일 다음 날 07:00 KST 규칙을 붙인다(Insight 설계 §8.2).
- `load_fred_first_release`:
  - (series, date)마다 값이 NaN이 아닌 첫 구간의 `realtime_start`와 값을 고른다.
  - 끝내 값이 없으면 `first_release`는 NaT, `value`는 NaN이다.
  - `in_first_vintage`는 `first_release`가 그 시리즈의 `realtime_start` 최솟값과 같은지다. ALFRED 첫 빈티지가 과거 전체를 한꺼번에 실은 관측이라 진짜 발표일이 아니다.

- [ ] **Step 1: 실패하는 테스트** — `tests/test_api_fred_vintages.py`
  - 픽스처 `vintage_lake(lake_env)`: Task 3의 `seed_raw`로 아래 조각을 심고 `build_clean_fred_vintages`를 부른다.
    - UNRATE(R=`1776-07-04`):
      - `("1955-01-01", "1960-03-15", None, 4.9)`
      - `("2020-01-01", "2020-02-07", "2020-03-05", 3.6)`
      - `("2020-01-01", "2020-03-06", None, 3.5)`
      - `("2020-02-01", "2020-03-06", None, 3.5)`
    - CPIAUCSL(R=`1776-07-04`):
      - `("2025-09-01", "2025-10-24", None, 100.5)`
      - `("2025-10-01", "2025-12-18", None, nan)`

```python
def test_asof_returns_values_known_that_day(vintage_lake):
    w = api.load_fred_asof(["UNRATE"], "2020-02-07")
    assert w.loc["2020-01-01", "UNRATE"] == 3.6
    assert pd.Timestamp("2020-02-01") not in w.index
    w = api.load_fred_asof(["UNRATE"], "2020-03-06")
    assert w.loc["2020-01-01", "UNRATE"] == 3.5 and w.loc["2020-02-01", "UNRATE"] == 3.5


def test_asof_before_first_vintage_raises(vintage_lake):
    with pytest.raises(KeyError, match="1960-03-15"):
        api.load_fred_asof(["UNRATE"], "1960-03-14")


def test_asof_keeps_missing_as_nan(vintage_lake):
    w = api.load_fred_asof(["CPIAUCSL"], "2025-12-18")
    assert np.isnan(w.loc["2025-10-01", "CPIAUCSL"])


def test_first_release_skips_missing_and_flags_first_vintage(vintage_lake):
    fr = api.load_fred_first_release(["UNRATE", "CPIAUCSL"]).set_index(["series", "date"])
    jan = fr.loc[("UNRATE", pd.Timestamp("2020-01-01"))]
    assert jan["first_release"] == pd.Timestamp("2020-02-07") and jan["value"] == 3.6
    assert not jan["in_first_vintage"]
    assert fr.loc[("UNRATE", pd.Timestamp("1955-01-01")), "in_first_vintage"]
    assert pd.isna(fr.loc[("CPIAUCSL", pd.Timestamp("2025-10-01")), "first_release"])
    assert fr.loc[("CPIAUCSL", pd.Timestamp("2025-09-01")), "first_release"] == pd.Timestamp("2025-10-24")


def test_vintages_filter_by_observation_date_and_reject_unknown(vintage_lake):
    v = api.load_fred_vintages(["UNRATE"], start="2020-01-01")
    assert v["date"].min() == pd.Timestamp("2020-01-01") and len(v) == 3
    with pytest.raises(KeyError):
        api.load_fred_vintages(["NOPE"])


def test_coverage_reports_vintage_range(vintage_lake):
    c = api.coverage()
    row = c[c["source"] == "fred_vintages"].loc["UNRATE"]
    assert row["first"] == pd.Timestamp("1960-03-15") and row["last"] == pd.Timestamp("2020-03-06")


def test_duckdb_view_lists_fred_vintages(vintage_lake):
    con = lake.connect(vintage_lake)
    assert con.execute("select count(*) from fred_vintages").fetchone()[0] == 6
```

- [ ] **Step 2: 실패 확인**
  - Run: `uv run pytest tests/test_api_fred_vintages.py -q`
  - Expected: FAIL (`AttributeError: module 'qdata.api' has no attribute 'load_fred_asof'`)

- [ ] **Step 3: 세 함수, `coverage()` 행, 재내보내기, DuckDB 뷰를 더한다**

- [ ] **Step 4: 통과 확인**
  - Run: `uv run pytest tests/test_api_fred_vintages.py tests/test_api.py tests/test_public_api.py -q`
  - Expected: PASS

- [ ] **Step 5: 커밋**

```bash
git add src/qdata/api.py src/qdata/__init__.py src/qdata/store/lake.py tests/test_api_fred_vintages.py
git commit -m "feat(api): ALFRED 빈티지·그날 알려진 값·첫 발표일 조회"
```

### Task 5: CLI `qdata alfred update|rebuild` + `FRED_VINTAGE_SERIES`

**Files:**
- Modify: `src/qdata/manifest.py` (`FRED_VINTAGE_SERIES`)
- Modify: `src/qdata/cli.py` (새 그룹 `alfred`)
- Modify: `tests/test_regime_lab_manifest.py`
- Test: `tests/test_alfred_cli.py`

**Interfaces:**
- Consumes: `fetch_fred_vintages`(Task 2), `build_clean_fred_vintages`(Task 3).
- Produces:
  - `qdata alfred update [--series SID]...`
    - 기본 대상은 `FRED_VINTAGE_SERIES` 순서 뒤에 `raw/fred_vintages/`의 나머지 디렉터리(정렬)를 붙인 목록이다. FRED 등록부(manifest ∪ 레이크)와 같은 규칙이다.
    - 모두 성공하면 clean을 다시 만든다. 시리즈별로 한 줄(`UNRATE: 새 조각 2026-11-06~` 또는 `UNRATE: 변화 없음`)과 `built: fred_vintages.parquet`을 찍는다.
    - 하나라도 실패하면 clean을 건드리지 않고 `ClickException("alfred update failed: UNRATE, ...")`로 끝난다(0이 아닌 종료).
  - `qdata alfred rebuild` — raw만으로 clean을 다시 만든다.
  - 둘 다 원격 레이크를 거부한다(`_local_root()`).

- [ ] **Step 1: 실패하는 테스트**

```python
# tests/test_regime_lab_manifest.py
def test_fred_vintage_series_are_pinned():
    assert manifest.FRED_VINTAGE_SERIES == [
        "UNRATE", "PAYEMS", "CE16OV", "INDPRO", "W875RX1", "PCEC96", "CMRMTSPL",
        "CPIAUCSL", "CPIAUCNS", "CFNAI", "CFNAIMA3", "CFNAIDIFF", "NFCI", "ANFCI",
        "STLFSI4", "RECPROUSM156N", "IURSA", "GDPC1", "GNPC96",
        "A261RX1Q020SBEA", "A713RX1Q020SBEA",
    ]
    assert set(manifest.FRED_VINTAGE_SERIES) <= set(manifest.FRED_SERIES)
```

```python
# tests/test_alfred_cli.py — fetch_fred_vintages는 cli가 부르는 이름을 monkeypatch로 바꾼다
def test_update_builds_clean_when_all_series_succeed(lake_env, fake_fetch):
    r = CliRunner().invoke(main, ["alfred", "update", "--series", "UNRATE"])
    assert r.exit_code == 0, r.output
    assert (lake_env / "clean/fred_vintages.parquet").exists()
    assert fake_fetch.series == ["UNRATE"]


def test_update_failure_keeps_previous_clean(lake_env, fake_fetch):
    before = seed_clean(lake_env)                      # 이전 clean의 바이트
    fake_fetch.raise_(RuntimeError("ALFRED 실패: ['UNRATE']"))
    r = CliRunner().invoke(main, ["alfred", "update"])
    assert r.exit_code != 0 and "UNRATE" in r.output and "api_key" not in r.output
    assert (lake_env / "clean/fred_vintages.parquet").read_bytes() == before


def test_default_series_add_lake_keys_after_manifest(lake_env, fake_fetch):
    (lake_env / "raw/fred_vintages/EXTRA").mkdir(parents=True)
    CliRunner().invoke(main, ["alfred", "update"])
    assert fake_fetch.series[:21] == manifest.FRED_VINTAGE_SERIES
    assert fake_fetch.series[-1] == "EXTRA"
```

- [ ] **Step 2: 실패 확인**
  - Run: `uv run pytest tests/test_regime_lab_manifest.py tests/test_alfred_cli.py -q`
  - Expected: FAIL

- [ ] **Step 3: manifest 상수와 CLI 그룹을 만든다**
  - manifest 주석: `# ALFRED 실시간 빈티지 (ADR-0039) — 국면 모델 랩 P1b 발표 시각(감사 F3(b))·P2 실시간 입력`.
  - CLI 안의 import는 함수 안에서 한다(기존 `macro` 명령과 같다).

- [ ] **Step 4: 통과 확인**
  - Run: `uv run pytest tests/test_regime_lab_manifest.py tests/test_alfred_cli.py tests/test_cli.py -q`
  - Expected: PASS

- [ ] **Step 5: 커밋**

```bash
git add src/qdata/manifest.py src/qdata/cli.py tests/test_regime_lab_manifest.py tests/test_alfred_cli.py
git commit -m "feat(cli): qdata alfred update·rebuild — 실패 시 이전 clean 유지"
```

### Task 6: 아침 회차 단계 + hydrate + ADR-0039 + 문서

**Files:**
- Modify: `scripts/server/run_pipeline.sh` (`# 4c)` 블록 끝(아침 Earnings 우선 발행 뒤)과 `# 4c-fwd)` 사이)
- Modify: `scripts/hydrate.sh` (빌더 목록)
- Create: `tests/test_pipeline_alfred.py`
- Create: `docs/adr/0039-alfred-realtime-vintages.md`
- Modify: `CLAUDE.md`, `README.md`

**Interfaces:**
- Consumes: `qdata alfred update`(Task 5), 기존 `qdata sync --raw --source <이름>`·`qdata sync --only <이름>`(임의 이름을 받는다).
- Produces: 아침 회차 로그 줄 `ALFRED priority publish complete` 또는 `[warn] ALFRED 빈티지 수집·발행 실패`.

단계 본문은 테스트가 고정하므로 그대로 쓴다:

```bash
  # 4c-alfred) ALFRED 실시간 빈티지 (ADR-0039) — 아침 us_morning 회차, Earnings 우선 발행 뒤.
  # 미국 지표는 08:30 ET(한국 밤)에 나오므로 다음 날 아침에 받는다. 저녁 full 회차의 예산은 쓰지 않는다.
  # 첫 회차는 시리즈별 전체 실시간 이력(약 2.6백만 행)을 받고, 그 뒤는 새 빈티지가 생긴 시리즈만 받는다.
  # 상한에 걸려도 끝낸 시리즈의 raw는 남고, 다음 회차가 나머지를 잇는다.
  if [ "$PIPELINE_MODE" = "us_morning" ]; then
    if aws s3 sync $BUCKET/qdata-raw/raw/fred_vintages /data/lake/raw/fred_vintages --only-show-errors \
      && timeout 15m uv run qdata alfred update \
      && uv run qdata sync --raw --source fred_vintages \
      && uv run qdata sync --only fred_vintages; then
      echo "ALFRED priority publish complete"
    else
      echo "[warn] ALFRED 빈티지 수집·발행 실패"
      OK=0
    fi
  fi
```

- 이 자리는 기존 테스트들이 잘라 실행하는 구간(`2d→3`, `4c-fwd→4c-ipo`, `4c-ipo→4d`, `4d→끝`) 밖이다.

- [ ] **Step 1: 실패하는 테스트** — `tests/test_pipeline_alfred.py`
  - 하네스는 `tests/test_fred_priority.py`의 `call`·`aws`·`uv`를 그대로 쓰고, `timeout() { printf 'timeout %s\n' "$1" >> "$CALLS"; shift; "$@"; }`를 더한다(`tests/test_pipeline_ipo_stage.py`와 같은 방식).
  - 구간은 `body.split("  # 4c-alfred)", 1)[1].split("  # 4c-fwd)", 1)[0]`이다.

```python
EXPECTED = [
    "aws s3 sync s3://test/qdata-raw/raw/fred_vintages /data/lake/raw/fred_vintages --only-show-errors",
    "timeout 15m",
    "run qdata alfred update",
    "run qdata sync --raw --source fred_vintages",
    "run qdata sync --only fred_vintages",
]


@pytest.mark.parametrize("fail_at", ["", "aws", "alfred update", "sync --raw", "sync --only"])
def test_alfred_stage_stops_at_failed_dependency(tmp_path, fail_at):
    calls, rc = run_stage(tmp_path, mode="us_morning", fail_at=fail_at)
    expected = EXPECTED
    if fail_at:
        expected = EXPECTED[: next(i for i, c in enumerate(EXPECTED) if fail_at in c) + 1]
    assert calls == expected
    assert rc == (1 if fail_at else 0)


def test_alfred_stage_runs_only_in_the_morning(tmp_path):
    calls, rc = run_stage(tmp_path, mode="full", fail_at="")
    assert calls == [] and rc == 0


def test_alfred_stage_sits_after_morning_earnings_and_before_forward_records():
    body = SCRIPT.read_text()
    assert (body.index("Earnings priority publish complete")
            < body.index("  # 4c-alfred)") < body.index("  # 4c-fwd)"))
    assert "qdata sync --exclude ecos --exclude fred $WEEKLY_EXCLUDE" in body
```

- [ ] **Step 2: 실패 확인**
  - Run: `uv run pytest tests/test_pipeline_alfred.py -q`
  - Expected: FAIL (`ValueError: substring not found`)

- [ ] **Step 3: 단계를 넣고 `hydrate.sh`에 `build_clean_fred_vintages`를 더한다**
  - `hydrate.sh`는 import 목록과 `for fn in (...)` 튜플 두 곳을 고친다.

- [ ] **Step 4: 통과 확인 (파이프라인 계약 전체)**
  - Run: `uv run pytest tests/test_pipeline_alfred.py tests/test_pipeline_contract.py tests/test_fred_priority.py tests/test_pipeline_ecos.py tests/test_pipeline_us_failure.py tests/test_pipeline_forward.py tests/test_pipeline_ipo_stage.py tests/test_pipeline_forward_etp.py tests/test_pipeline_krx_catchup.py -q`
  - Expected: PASS

- [ ] **Step 5: ADR-0039** — `docs/adr/0039-alfred-realtime-vintages.md`
  - 제목 `# ADR-0039: ALFRED 실시간 빈티지와 as-of 조회`, `- 날짜: <실행일>`, `- 상태: 채택`. 맥락·결정·결과 절.
  - 맥락: ADR-0021은 PIT 빈티지 API를 범위 밖으로 두었다. 국면 모델 랩 감사 F3(b)가 고정 시차 규칙의 누수를 확인했다(BLS 원본 393개월 = ALFRED 첫 발표일).
  - 결정:
    - D1 새 원천 `fred_vintages`. raw 디렉터리가 등록부라 `raw/fred` 밖에 둔다.
    - D2 조각 수집. 첫 조각은 전체 이력, 그 뒤는 새 빈티지가 있을 때 마지막으로 본 빈티지 날짜부터 받는다. 새 빈티지 확인도 마지막으로 본 빈티지 L부터 묻고 L보다 뒤 날짜가 있는지 본다 — FRED `series/vintagedates`는 빈 범위에 500, FRED 기준 오늘보다 뒤인 시작일에 400을 준다(2026-12-07 확인). 오늘 파일은 계산에서 뺀다. 페이지 `count`를 검사한다. `"."`는 NaN으로 남긴다. 같은 날 덮인 파일을 S3 복원이 옛 사본으로 되돌려도 다음 날 같은 규칙이 빠진 빈티지를 다시 받는다.
    - D3 clean 구간표. 조각은 요청 시작일부터 진실이고, 앞 구간을 그 전날로 닫는다. 같은 값의 이웃 구간은 합친다. 열린 끝은 NaT다. 겹침은 오류다.
    - D4 API 세 개. 시프트하지 않는다. 날짜는 미국 발표일이고 한국 시각 규칙은 소비자 몫이다. ALFRED 첫 빈티지가 과거를 한꺼번에 실은 관측은 `in_first_vintage`로 표시한다.
    - D5 HTTP. fredapi는 `realtime_end`와 페이지를 다루지 못해 FRED JSON API를 직접 부른다. User-Agent는 연락처 없는 `qdata/0.3`이다. 키는 `redact()`로 가린다. 요청 간격은 0.5초다.
    - D6 운영. us_morning `# 4c-alfred)`, 상한 15분. 설계 §12는 "일회성 수동 백필"을 말했지만, 여기서는 첫 아침 회차가 시리즈별로 스스로 백필한다. 사람 손과 수동 EC2 명령이 들지 않고, 21:00 회차를 피한다는 설계의 뜻은 지킨다. 저녁 bulk sync 문자열은 그대로 두며, 같은 clean을 한 번 더 올리는 것은 해가 없다.
  - 결과: 첫 백필 약 2.6백만 행(Task 7 실측 시간 기록). 빈티지당 평균 행 수로 어림하면 연 약 25만 행씩 는다(대부분 NFCI·ANFCI·STLFSI4 주간 재추정). ADR-0021의 `fred` 최신 뷰 규칙은 바뀌지 않는다.

- [ ] **Step 6: CLAUDE.md·README**
  - CLAUDE.md: 탐색표에 `ingest/alfred.py`·`store/fred_vintages.py`, Common Commands에 `qdata alfred update`·`qdata alfred rebuild`, 수집·발행 규칙에 us_morning `4c-alfred`.
  - README: §2 CLI, §3 API(세 함수), §4 레이아웃(`raw/fred_vintages/{SERIES}/{asof}.parquet`, `clean/fred_vintages.parquet`).

- [ ] **Step 7: 커밋**

```bash
git add scripts/server/run_pipeline.sh scripts/hydrate.sh tests/test_pipeline_alfred.py docs/adr/0039-alfred-realtime-vintages.md CLAUDE.md README.md
git commit -m "feat(pipeline): 아침 회차에 ALFRED 빈티지 단계 — ADR-0039"
```

### Task 7: 실제 응답 확인 + 로컬 백필 측정 + PR + 병합 뒤 확인

**Files:**
- Create: `tests/test_alfred_live.py`

**Interfaces:**
- Produces: PR 본문의 백필 측정값, 병합 뒤 커버리지 기록. P1b 계획이 이 값을 전제로 한다.

- [ ] **Step 1: 네트워크 테스트**

```python
pytestmark = pytest.mark.network


@pytest.fixture(autouse=True)
def _key():
    try:
        fred_api_key()
    except RuntimeError:
        pytest.skip("FRED_API_KEY 없음")


def test_slice_is_clipped_and_marks_missing_live():
    df = alfred.fetch_slice("CPIAUCSL", "2025-12-18")
    assert (df["realtime_start"] >= pd.Timestamp("2025-12-18")).all()
    assert df.loc[df["date"] == pd.Timestamp("2025-10-01"), "value"].isna().all()


def test_vintage_dates_include_the_start_live():
    assert alfred.vintage_dates_since("UNRATE", "2026-11-06")[0] == "2026-11-06"
```

  - Run: `uv run pytest tests/test_alfred_live.py -m network -q`
  - Expected: PASS

- [ ] **Step 2: 로컬 임시 레이크 백필 측정** (키는 `.env`에서 읽고 출력하지 않는다)

```bash
TMP=$(mktemp -d)
QDATA_LAKE=$TMP /usr/bin/time -p uv run qdata alfred update 2>&1 | tail -30
QDATA_LAKE=$TMP uv run python -c "from qdata import api; c=api.coverage(); print(c[c.source=='fred_vintages'])"
# 다음 날 아침 흉내: 오늘 조각을 어제 asof로 옮기고 다시 돈다(임시 레이크라 옮겨도 된다)
TODAY=$(date +%F); YESTERDAY=$(date -v-1d +%F)
for d in $TMP/raw/fred_vintages/*/; do mv "$d$TODAY.parquet" "$d$YESTERDAY.parquet"; done
QDATA_LAKE=$TMP /usr/bin/time -p uv run qdata alfred update 2>&1 | tail -25
```

  - Expected:
    - 21개 시리즈의 first가 Global Constraints 표의 첫 빈티지와 같다.
    - `n_obs` 합계가 약 2.6백만 이하다.
    - 다음 날 흉내 실행은 시리즈마다 `변화 없음`이거나, 그 시리즈의 마지막 빈티지 L부터인 `새 조각 <L>~`이다. 걸린 시간이 매일 아침의 평상 비용이다.
    - 같은 날 그대로 다시 돌리면 `변화 없음`이 아니다. 오늘 파일은 L 계산에서 빠지므로 첫 실행과 같은 범위를 다시 받아 오늘 파일을 덮는다(설계대로 — 같은 날 재실행이 오늘의 넓은 조각을 좁은 조각으로 덮지 않게 한다).
  - `real` 초를 PR 본문에 적는다. 600초를 넘으면 단계 상한을 `timeout 25m`으로 올리고 Task 6 테스트의 `"timeout 15m"`도 같이 고친다(us_morning 여유 약 50분).

- [ ] **Step 3: 전체 검증**
  - Run: `make test && make lint`
  - Expected: PASS, ruff 경고 없음

- [ ] **Step 4: 커밋**

```bash
git add tests/test_alfred_live.py
git commit -m "test(alfred): 실제 ALFRED 응답의 잘린 시작일과 결측 표시 확인"
```

- [ ] **Step 5: PR 생성** (사용자가 push·PR을 요청했을 때만)
  - 제목: `feat: 국면 모델 랩 P0b-1 — FRED 37개 · ALFRED 실시간 빈티지와 as-of 조회 (ADR-0039)`
  - 본문: 요청 문서·ADR 링크, Global Constraints의 manifest 표, Step 2 측정값.

- [ ] **Step 6: 병합 뒤 첫 평일 아침 회차 로그 확인** (읽기 전용)

```bash
aws s3 ls s3://insight-invest-datalake/qdata-raw/logs/ | tail -3
```

  - 최신 us_morning 로그에서 `ALFRED priority publish complete`와 `pipeline done ... mode=us_morning OK=1`을 본다.
  - 다음 full 로그에서 `FRED priority publish complete`를 본다.
  - 첫 아침이 15분 상한에 걸렸으면 `[warn] ALFRED 빈티지 수집·발행 실패`가 한 번 나온다. 다음 아침에 complete면 정상이다.

- [ ] **Step 7: S3 미러 커버리지 확인** (읽기 전용)

```bash
QDATA_LAKE=s3://insight-invest-datalake/qdata uv run python -c "
from qdata import api
c = api.coverage()
print(c[c.source == 'fred_vintages'])
print(c[(c.source == 'fred') & c.index.isin(['CPIAUCNS', 'SAHMREALTIME', 'DEXUSEU', 'DGS10'])])"
```

  - Expected:
    - `fred_vintages`: UNRATE first 1960-03-15, CPIAUCNS 1949-03-24, NFCI 2011-05-25.
    - `fred`: CPIAUCNS first 1913-01-01, SAHMREALTIME 1959-12-01, DEXUSEU 1999-01-04, DGS10 1962-01-02.
  - 결과를 PR 코멘트에 남긴다. 사용자가 요청했을 때만 남긴다.
