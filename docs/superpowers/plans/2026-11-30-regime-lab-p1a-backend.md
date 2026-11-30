# 국면 모델 랩 P1a — 시장 국면 모델·평가·종합·API Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** P0 엔진 위에 P1a 모델을 올리고 화면이 읽을 결과를 만든다.
- **모델 9개:** 시장 국면 7개(`lt_filter`·`ps_dating`·`dd_proietti`·`jpm_hmm`·`tsmom`·`ghm_cycle`·`cgh_state`)와 Insight 자체 2개(`insight_phase`·`insight_gauge`). `dm_bear`는 P0에 있다.
- **평가:** E1·E2·E3·E6와 누수 감사 관문.
- **종합:** 보드·국면 지도·일간 상태(S1·S2·S3)와 실기록 원장.
- **API:** 읽기 전용 `/regimes`.
- **고칠 것:** Data Trust 등록, `regime_asset_perf` 귀속 시차와 `as_of` 결함.

**Architecture:**
- 모델은 `server/module/regimes/models/` 아래 순수 함수 묶음이다. P0 `RegimeModel` Protocol을 따르고, 등록과 같은 커밋에 누수 가드 케이스를 넣는다(P0 등록 관문).
- 평가는 `evaluate/`에서 토요일 재구축 회차에만 돈다. 종합은 매 회차(증분·재구축) 엔진 뒤에 돈다.
- API는 산출물만 읽는다(5분 캐시, 없으면 `available: false`).

**Tech Stack:** Python 3.12, pandas, numpy, scipy(기존 의존성), exchange_calendars(기존), FastAPI, pytest. 새 패키지는 넣지 않는다. HMM은 numpy로 직접 구현한다(설계 §13 허용, ARM64 문제 없음).

**Spec:** `docs/superpowers/specs/2026-11-27-regime-model-lab-design.md`. 이 계획이 구현하는 곳은 다음과 같다.
- 모델: §7.3 `insight_phase`, §7.4 P1a 행, §7.7 `insight_gauge`
- 평가: §8.4 (ADR-0039로 고정됨)
- 종합·산출물·API: §8.5 S1~S3, §8.6, §8.7
- 재현 목표: §10.1
- 단계 정의: §11 P1a

**선행:** `2026-11-30-regime-lab-p0-foundation.md` Part A·B 병합. 미국 모델의 1927년 이후 이력은 `2026-11-30-regime-lab-p0a-quant-data.md` 반영 뒤에 생긴다. 그 전에는 `input_missing`이거나 2006년부터다.

**계획 묶음:** 3/4이다. 화면은 4/4 `2026-11-30-regime-lab-p1a-ui.md`이고, 이 문서의 "API 계약" 절을 그대로 쓴다.

**Repo·브랜치:** Insight-Invest `feat/regime-lab-p1a`(P0 병합 뒤 origin/main에서).

## Global Constraints

- P0 Global Constraints 전부(시점 규칙·결정성·격리·예산·원장·출력 경계·도구)를 그대로 따른다.
- **입력 시점 규칙(P1a 추가):**

  | 로더 키 | 원천 | `available_at` | `quality` |
  |---|---|---|---|
  | `kospi_daily` | KRX 1001 종가 | `kr_close` | market |
  | `spx_daily` | `^GSPC` | `us_close` | market |
  | `tb3ms_monthly` | FRED TB3MS | `MonthlyLag(5)` | lag_rule |
  | `cd91_monthly` | ECOS `cd_91d_m` | `MonthlyLag(15)` | lag_rule |
  | `cli_usa_monthly` | `load_oecd_cli("USA")` | `MonthlyLag(20)` | lag_rule |
  | `cpi_us_monthly` | FRED CPIAUCSL | `MonthlyLag(20)` | lag_rule |
  | `unrate_monthly` | FRED UNRATE | `MonthlyLag(10)` | lag_rule |
  | `t10y2y_daily`·`vix_daily` | FRED | `fred_daily` = 미국 날짜 d + 2일 07:00 KST | market |
  | `hyg_daily`·`ief_daily` | `datastore.prices.us_adj_close_wide` | `us_close` | market |

- **무위험 수익(월):** 월 m의 무위험 수익 = **전월(m−1) 평균 금리 ÷ 1200**이다.
  - US는 TB3MS, KR은 `cd_91d_m`이다.
  - 근거: 판정 시점에 m월 평균은 아직 공표 전이다. 원문(Ken French RF, CRSP T-bill)도 월초에 알려진 수익을 쓴다.
- **미국 표본 시작:** `jpm_hmm`만 원문대로 1971-04-01이다. 다른 미국 모델은 `^GSPC` 전체(1927-12-30~)다. KR은 KOSPI 1990-01-03~(`launch_date` 컷 적용)이다.
- **질문 척도 대응(명세에 고정, 결과를 보고 바꾸지 않는다):**
  - Q4 모델의 강세·약세 상태는 `bull`·`bear`다.
    - `ghm_cycle`의 Correction·Rebound는 `uncertain`이다.
    - `tsmom`·`cgh_state`·`jpm_hmm`의 상승·하락(UP/DOWN, Up/Down)은 `bull`·`bear`다.
  - `insight_phase`는 Q3 네 사분면이다.
  - `insight_gauge`는 Q2다.
    - 낮음(<35)과 중립(35~65)은 `low`, 높음(>65)은 `high`다. `crisis`로는 대응시키지 않는다.
    - 근거: 게이지 경계는 상대 백분위이지 위기 정의가 아니다(설계 판단, 명세 `rule_ko`·`limitations_ko`에 적는다).
- **원문 우선:** 판정 규칙은 원문 정의를 따른다. 이 계획에 적은 식과 원문이 어긋나면 원문이 우선이다. 차이는 명세 `limitations_ko`와 PR 본문에 적는다.
  - 출처 링크는 조사 노트 카드의 원문 URL을 쓴다.
    - `ps_dating` 코드: http://qed.econ.queensu.ca/jae/datasets/pagan001/
    - `dd_proietti`: https://ceistorvergata.it/RePEc/rpaper/RP576.pdf
    - `ghm_cycle`: https://people.duke.edu/~charvey/Research/Published_Papers/P158_Momentum_turning_points.pdf
    - `tsmom`: https://pages.stern.nyu.edu/~lpederse/papers/TimeSeriesMomentum.pdf
    - `cgh_state`: https://doi.org/10.1111/j.1540-6261.2004.00665.x
    - `lt_filter`: https://doi.org/10.1198/073500104000000136 (+ 노트의 2002-07 WP archive 링크)
    - `jpm_hmm`: https://faculty.sites.uci.edu/pjorion/files/2018/05/JPM-2017-MachineLearningInvestments.pdf (pp.90–92, 증거 `원문(사본)`)
- **튜닝 금지:** 원문 값과 원문 변형만 쓴다. 원문이 정하지 않은 값(초기 상태 규칙, 첫 적합 최소 관측 수 등)은 이 계획이 정한 값을 명세 `limitations_ko`에 "설계 판단"으로 적는다.
- **수익형 수치 관문:** E2·E3와 `kind="performance"`인 E6 목표는 `audits/leak_audits.json`에 (id, version) `pass`가 있을 때만 계산한다. 그 전에는 `{"status": "unmeasured", "reason": "leak_audit_pending"}`이다.
- **API 계약**(UI 계획이 의존): 아래 "API 계약" 절이 정본이다. 필드 이름을 바꾸면 UI 계획도 같이 고친다.
- **테스트·형식:** `cd server && .venv-test/bin/python -m pytest tests/ -q`, pre-commit 통과, 커밋은 conventional commits + 한국어.

## Review Focus

1. **입력의 첫 구간이 짧을 때.**
   - KR 무위험 금리는 1991-03부터다. KOSPI 초과수익 모델은 1991-04 이전을 판정하지 않는다.
   - `jpm_hmm`은 관측 756개 전에는 적합하지 않는다.
   - 행이 없는 것이 맞고 0이나 기본 상태로 채우지 않는다.
   - 테스트: Task 5 `test_tsmom_waits_for_risk_free_history`, Task 6 `test_jpm_hmm_no_rows_before_min_obs`.
2. **모두 강세이거나 모두 약세인 표본.** 한 상태만 있는 구간에서 E1 전이행렬·E2 무조건 차이·E3가 0으로 나누지 않고 빈 칸(`null`)과 사유를 낸다. 테스트: Task 10·11·12의 `*_single_state_*`.
3. **두 레인 길이가 다를 때.** 사후 이력이 실시간보다 일찍 시작하는 모델(`lt_filter` 소급, `ps_dating`)에서 API `series`가 두 레인을 같은 시간축에 각자의 시작일로 돌려준다. 테스트: Task 17 `test_series_lanes_keep_own_start`.
4. **`revised_policy="same"` 모델의 사후 요청.** `mode=revised`가 실시간 행을 돌려주고 `revised_same_as_realtime: true`를 단다. 빈 응답이나 500이 아니다. 테스트: Task 17 `test_series_revised_same_policy`.
5. **산출물이 낡았을 때.** 모델 단위가 `failed`·`input_missing`·`rebuild_pending`이면 보드 행이 직전 상태를 보이되 상태 배지가 그 사유를 달고, S1 집계에서는 빠진다. 테스트: Task 15 `test_board_excludes_stale_units_from_summary`.

## API 계약 (UI 계획 4/4가 그대로 쓴다)

모든 응답은 HTTP 200이다. 산출물이 없거나 쓸 수 없으면 `{"available": false, "reason": <code>, "detail": <ko 문장>}`이다. `reason` 값은 `missing`·`rebuild_pending`·`failed`·`input_missing`·`unknown_region`이다.
- 알 수 없는 모델 id는 404다.
- 지역 쿼리는 `kr`·`us`만 받는다(그 밖은 422).
- 날짜는 ISO 문자열이고, 판정일은 `"YYYY-MM-DDTHH:MM"`(KST)이다.

```ts
// GET /regimes/board?region=kr|us
type RegimeBoard = {
  available: true; region: "KR" | "US"; built_at: string; engine_version: string;
  summaries: Record<Question, QuestionSummary>;   // 질문별 S1 (모델이 없는 질문은 키 없음)
  scales: Record<Question, QuestionScaleJson>;     // summaries와 같은 키, spec.scale_json(question)
  rows: BoardRow[];                               // S2, 질문 → 모델 id 순
};
type QuestionScaleJson = { question: Question; levels: { code: string; label_ko: string; label_en: string; symbol: string }[];
                           risk_off: string | null; middle: string | null; risk_on: string | null };
type Question = "cycle" | "stress" | "growth_inflation" | "market" | "stock_bond" | "risk_appetite";
type QuestionSummary = {
  n_models: number;                               // 집계에 든 모델(상태 ok만)
  counts: Record<string, number>;                 // scale level code → 개수
  by_horizon: Record<"leading" | "coincident" | "confirming" | "market", { n: number; risk_off: number }>;
  latest_decision: string | null;                 // 집계 모델 중 가장 늦은 판정일
  excluded: { model_id: string; reason: string }[];
};
type BoardRow = {
  model_id: string; name_ko: string; question: Question; horizon: string; cadence: string;
  state: { code: string; label_ko: string; scale_value: string; symbol: string };
  score: { value: number | null; unit: string; decimals: number; label_ko: string } | null;
  decision_date: string; ref_period: string; vintage_quality: "vintage" | "lag_rule" | "market";
  last_change: { decision_date: string; from_state: string } | null;
  badge: { kind: "measured" | "unmeasured" | "no_record"; text_ko: string };
  fidelity: string; evidence: string; unit_status: string;   // ok | rebuild_pending | checkpoint | failed | input_missing | skipped_budget
};

// GET /regimes/catalog
type RegimeCatalog = {
  available: true;
  implemented: { spec: ModelSpecJson; regions: { region: "KR" | "US"; unit_status: string;
                 state: BoardRow["state"] | null; decision_date: string | null }[] }[];
  not_implemented: { group: string; name: string; reason: string }[];          // 설계 §7.8
  secondary_only: { name: string; institution: string; rule: string; source_type: string; blocked: string }[]; // §7.9
};

// GET /regimes/models/{id}?region=
type RegimeModelDetail = {
  available: true; spec: ModelSpecJson; region: "KR" | "US"; unit_status: string; unit_message: string | null;
  inputs_as_of: Record<string, string>;            // 입력별 마지막 관측일 (run.json 단위 기록)
  current: BoardRow | null; evaluation_summary: { e1: E1Summary | null; e3_badge: BoardRow["badge"] };
};

// GET /regimes/models/{id}/series?region=&mode=realtime|revised&from=&to=
type RegimeSeries = {
  available: true; mode: "realtime" | "revised"; revised_same_as_realtime: boolean; downsampled: "daily" | "weekly";
  price: { name_ko: string; points: [string, number][] };            // [date, close]
  lanes: { realtime: Lane[]; revised: Lane[] };                      // 둘 다 항상 담는다(같은 정책이면 동일)
  indicators: { id: string; name_ko: string; unit: string; points: [string, number][] }[];
  thresholds: { indicator: string; label_ko: string; value: number }[];
  official: { recessions: Span[]; bear_markets: Span[] };            // 사후 연표, 발표일 포함
  vintage_segments: { start: string; end: string; quality: string }[];
};
type Lane = { start: string; end: string; state: string; scale_value: string; flags: string[] };
type Span = { start: string; end: string | null; announced_start: string | null; announced_end: string | null };

// GET /regimes/models/{id}/evaluation?region=
type RegimeEvaluation = { available: true } & EvaluationJson;      // Task 14의 evaluation.json 그대로

// GET /regimes/map?region=&question=
type RegimeMap = {
  available: true; region: "KR" | "US"; question: Question; scale: QuestionScaleJson; months: string[];   // "YYYY-MM"
  models: { model_id: string; name_ko: string; values: (string | null)[] }[];   // months와 같은 길이, scale code
  shading: { recessions: Span[]; bear_markets: Span[] };
};
```

`ModelSpecJson`은 `ModelSpec.to_json()`이다(P0 Task 2). `E1Summary`와 `EvaluationJson`은 Task 10·14가 정의한다.

---

### Task 1: 입력 로더 확장 + 월간 수익률 공통부

**Files:**
- Modify: `server/module/regimes/pit/loaders.py`. 위 표의 키를 추가한다.
- Modify: `server/module/regimes/pit/calendar.py`. `fred_daily_available(dates) = dates + 2d + 7h`를 추가한다.
- Modify: `server/module/regimes/models/_monthly.py`
- Test: `server/tests/test_regimes_inputs.py`

**Interfaces:**
- Consumes: P0 `PitSeries`, `MonthlyLag`, `month_end_closes`
- Produces:
  - `QdataLoader.load(key)`가 위 표의 모든 키를 지원한다.
    - `hyg_daily`·`ief_daily`는 `datastore.prices.us_adj_close_wide(["HYG","IEF"])`의 열이다(앱 `us_prices.parquet`).
  - `_monthly.monthly_excess_returns(price: PitSeries, rf: PitSeries, region: str) -> pd.DataFrame`
    - 열: `ref_month`(Period), `ret`(월 수익, 소수), `rf`(= 전월 금리/1200), `excess`, `decision_date`(그 달 월말 종가의 `available_at`)
    - `rf`가 없는 달은 행을 만들지 않는다.

- [ ] **Step 1: 실패하는 테스트**

```python
def test_monthly_excess_uses_previous_month_rate():
    px = as_market_series("kospi_daily", pd.Series(
        [100.0, 102.0, 99.96], index=pd.to_datetime(["2001-01-31", "2001-02-28", "2001-03-30"])), "KR")
    ref = pd.date_range("2001-01-01", periods=3, freq="MS")
    rf = PitSeries("cd91_monthly", pd.DataFrame({"ref_period": ref, "available_at": MonthlyLag(15).available(ref),
                                                  "value": [6.0, 12.0, 24.0], "quality": "lag_rule"}))
    out = monthly_excess_returns(px, rf, "KR").set_index("ref_month")
    assert round(out.loc[pd.Period("2001-02", "M"), "rf"], 6) == 0.005      # 1월 6% ÷ 1200
    assert round(out.loc[pd.Period("2001-03", "M"), "excess"], 6) == round(99.96 / 102 - 1 - 0.01, 6)
    assert pd.Period("2001-01", "M") not in out.index                       # 전월 금리 없음
```

- [ ] **Step 2: 실패 확인 → 구현 → 통과 확인.** Run: `cd server && .venv-test/bin/python -m pytest tests/test_regimes_inputs.py -q`.
- [ ] **Step 3: 로더 키별 `InputMissing` 변환 테스트**(`qdata.api` 함수를 monkeypatch로 `KeyError`) **추가 후 커밋** — `feat(regimes): P1a 입력 로더와 월간 초과수익(전월 무위험 금리)`

### Task 2: `lt_filter` — Lunde–Timmermann 강세·약세 (변형 4개)

**Files:**
- Modify: `server/module/regimes/models/market.py`
- Modify: `server/tests/regimes/leakage/regime_guard_cases.py`
- Test: `server/tests/test_regimes_lt_filter.py`

**Interfaces:**
- Produces: `lt_filter` 등록.
  - `cadence=DAILY`, `kind=RULE`, `revised_policy="separate"`
  - `variants=("20-15", "20-10", "15-15", "15-10")`. 앞은 λ₁ 상승 %, 뒤는 λ₂ 하락 %다.
  - states: `bull`(강세), `bear`(약세)
  - score: 강세면 직전 고점 대비 낙폭 %, 약세면 직전 저점 대비 상승폭 %
  - 지표: `running_peak`, `running_trough`, `drawdown_pct`, `rise_pct`, 임계 `-λ₂`, `+λ₁`
  - fidelity_targets: `lt2002_table1`, kind `descriptive`. 내용은 설계 §10.1 `lt_filter` 줄이고 정성이다.
- 규칙(원문 정의 + 설계 판단의 초기 상태):
  - **초기 상태(설계 판단):** 첫 관측 뒤 처음으로 다음 중 하나가 일어나는 날 상태가 정해진다.
    - 첫 관측 이후 최저가 × (1+λ₁) 이상이면 강세.
    - 첫 관측 이후 최고가 × (1−λ₂) 이하이면 약세.
    - 그 전에는 행이 없다.
  - 강세 중 `P_t ≤ M × (1−λ₂)`이면 그날 약세로 바뀐다. M은 강세 구간의 최고가다.
  - 약세 중 `P_t ≥ m × (1+λ₁)`이면 그날 강세로 바뀐다. m은 약세 구간의 최저가다.
  - 실시간 이력은 발동일에 바뀐다. 사후 이력은 새 국면을 직전 극값(M 또는 m) **다음 날**부터로 소급한다.
  - `variants`의 비기본 변형 결과는 `ModelOutput.variants`(realtime 행)에만 담는다.

- [ ] **Step 1: 실패하는 테스트** — `server/tests/test_regimes_lt_filter.py`

```python
PX = pd.Series([100, 110, 121, 125, 110, 106, 100, 115, 121], dtype=float,
               index=pd.bdate_range("2001-01-01", periods=9))


def test_lt_filter_switches_on_trigger_and_backdates_revised():
    out = run_model("lt_filter", {"kospi_daily": PX}, "KR")          # 기본 20-15
    tl = out.timeline
    rt = tl[tl["mode"] == "realtime"]["state"].tolist()
    rv = tl[tl["mode"] == "revised"]["state"].tolist()
    assert rt == ["bull", "bull", "bull", "bear", "bear", "bear", "bull"]          # 01-03 ~ 01-11
    assert rv == ["bull", "bull", "bull", "bear", "bear", "bear", "bull", "bull"]  # 01-02 ~ 01-11
    assert tl[tl["mode"] == "realtime"]["ref_period"].iloc[0] == "2001-01-03"
    assert tl[tl["mode"] == "revised"]["ref_period"].iloc[0] == "2001-01-02"


def test_lt_filter_variant_15_10():
    states = run_model("lt_filter", {"kospi_daily": PX}, "KR").variants["15-10"]["state"].tolist()
    assert states == ["bull", "bull", "bear", "bear", "bear", "bull", "bull"]       # 01-03 ~ 01-11
```

  - `run_model(model_id, prices_by_key, region)`은 `module.regimes.testing`에 추가하는 helper다. 가격 Series를 해당 지역의 시장 `PitSeries`로 바꿔 `compute`를 부르고 `ModelOutput`을 돌려준다. 이후 Task에서도 쓴다.
- [ ] **Step 2: 실패 확인 → 구현 → 통과 확인.** Run: `cd server && .venv-test/bin/python -m pytest tests/test_regimes_lt_filter.py tests/regimes/leakage -q`.
  - 누수 가드 케이스(`warmup_rows=60`, KR·US)를 같은 커밋에 넣는다. 넣지 않으면 P0 등록 관문 테스트가 실패한다.
- [ ] **Step 3: 커밋** — `feat(regimes): lt_filter — 발동일 전환(실시간)·극값 다음 날 소급(사후)·원문 변형 4개`

### Task 3: `ps_dating` — Pagan–Sossounov 연표 (공용 함수)

**Files:**
- Create: `server/module/regimes/models/chronology.py`
- Modify: `server/tests/regimes/leakage/regime_guard_cases.py`
- Test: `server/tests/test_regimes_ps_dating.py`

**Interfaces:**
- Produces:
  - `ps_turning_points(log_level: pd.Series) -> list[tuple[Literal["peak","trough"], pd.Period]]`
    - 입력은 월 Period index 로그 지수다.
    - E3가 Q4 사건 연표로 다시 쓴다.
  - `ps_dating` 등록.
    - `cadence=MONTHLY`, `kind=RULE`, `revised_policy="separate"`
    - states: `bull`·`bear`
    - score 없음
    - 지표: `log_level`, 그리고 사후 전환점 `turning_point`(값 = 로그 지수, 정점·저점은 flags)
- 알고리즘(저자 GAUSS 코드 `bbstkjae.prg` 순서, 설계 §7.4). 창 8개월, 순환 16개월, 국면 4개월, 끝단 4개월, 큰 변동 0.20이다.
  1. t = 8 … T−9(0-based)에서 좌우 8개월 안의 최대(최소)인 달을 정점(저점) 후보로 둔다.
  2. 같은 종류가 연속이면 정점은 높은 쪽(동점이면 앞), 저점은 낮은 쪽(동점이면 뒤)만 남긴다. 정점–정점이나 저점–저점 간격이 16개월 미만이면 낮은 정점이나 높은 저점을 지우고 다시 교대시킨다.
  3. 첫 4개월·마지막 4개월 안의 전환점을 지운다.
  4. 첫 전환점이 정점인데 첫 관측보다 낮으면 지운다. 저점인데 첫 관측보다 높으면 지운다. 마지막 전환점도 마지막 관측과 같은 방식으로 본다.
  5. 2를 다시 한다.
  6. 4개월 미만 국면을 지운다. 단 그 국면의 |Δ ln P| > 0.20이면 남긴다.
- 상태: 정점 다음 달 ~ 저점은 약세, 저점 다음 달 ~ 다음 정점은 강세다.
  - 첫 전환점 이전은 그 전환점의 반대 국면이다(정점 이전 = 강세).
  - 마지막 전환점 이후는 이어지는 국면이고, 사후 이력의 마지막 8개월은 flags `unconfirmed`다.
- 실시간 이력: 매달 말 d마다 d까지의 자료로 1~6을 다시 돌린다. 마지막 전환점 이후 국면이 d의 상태다.
  - 전환점이 하나도 없으면 행이 없다.
  - flags는 `window_lag_8m`이다.

- [ ] **Step 1: 실패하는 테스트**
  - 손으로 만든 꺾은선 월간 로그 지수를 쓴다. 매달 같은 값의 일간 가격으로 바꿔 `run_model`에 넣는다.

```python
def _levels(knots, start="2000-01"):
    m = np.arange(knots[-1][0] + 1)
    y = np.interp(m, [k for k, _ in knots], [v for _, v in knots])
    return pd.Series(y, index=pd.period_range(start, periods=len(m), freq="M"))


def test_ps_turning_points_simple_cycle():
    lv = _levels([(0, 0.0), (30, 0.60), (45, 0.15), (70, 0.65)])
    assert ps_turning_points(lv) == [("peak", pd.Period("2002-07", "M")), ("trough", pd.Period("2003-10", "M"))]


def test_ps_short_cycle_and_end_rules():
    lv = _levels([(0, 0.0), (20, 0.40), (26, 0.30), (30, 0.45), (50, 0.0), (70, 0.40)])
    assert ps_turning_points(lv) == [("peak", pd.Period("2002-07", "M")), ("trough", pd.Period("2004-03", "M"))]


def test_ps_dating_realtime_lags_by_window():
    out = run_model("ps_dating", {"kospi_daily": monthly_to_daily(_levels([(0, 0.0), (30, 0.60), (45, 0.15), (70, 0.65)]))}, "KR")
    rt = out.timeline[out.timeline["mode"] == "realtime"].set_index("ref_period")["state"]
    assert rt.index[0] == "2003-03" and rt.iloc[0] == "bear"        # 정점 2002-07은 8개월 뒤에 보인다
    assert rt["2004-05"] == "bear" and rt["2004-06"] == "bull"     # 저점 2003-10 + 8개월
```

  - 두 번째 테스트에서 저점 2004-03은 50번째 달이다.
    - 20번째 달 정점은 30번째 달 정점과의 간격이 10개월(<16)이라 낮은 쪽으로 지워진다.
    - 26번째 달 저점은 4단계(첫 저점이 첫 관측보다 높음)에서 지워진다.
  - `monthly_to_daily`는 `testing`에 추가한다. 달마다 영업일 전체에 `exp(level) × 100`을 채운다.
- [ ] **Step 2: 실패 확인 → 구현 → 통과 확인**(누수 가드 케이스 `warmup_rows=24` 포함). Run: `cd server && .venv-test/bin/python -m pytest tests/test_regimes_ps_dating.py tests/regimes/leakage -q`.
- [ ] **Step 3: 커밋** — `feat(regimes): ps_dating — Pagan–Sossounov 연표(저자 코드 순서), 실시간은 판정일까지 자료로 재실행`

### Task 4: `dd_proietti` — 낙폭 기반 연표 (변형 5개)

**Files:**
- Modify: `server/module/regimes/models/chronology.py`
- Modify: `server/tests/regimes/leakage/regime_guard_cases.py`
- Test: `server/tests/test_regimes_dd_proietti.py`

**Interfaces:**
- Produces:
  - `proietti_turning_points(log_price: pd.Series, tau: int, k: int) -> list[tuple[str, pd.Timestamp, pd.Timestamp]]`
    - 원소는 (종류, 전환일, 확정일 = 전환일 + k 거래일)이다.
  - `dd_proietti` 등록.
    - `cadence=DAILY`, `revised_policy="separate"`
    - `variants=("65-22", "5-2", "10-3", "15-5", "22-7")`
    - states: `bull`·`bear`
    - 지표: `s_plus`, `s_minus`
- 규칙(원문 WP §2의 정의를 우선; 아래는 설계 §7.4 요약):
  - `S⁺_t` = 마지막 τ-최고가(P_t가 직전 τ일 최대)로부터 지난 거래일 수이고, `S⁻_t`도 대칭이다.
  - 정점 후보 t는 세 조건을 모두 만족한다.
    - 직전 k일 동안 `S⁻ > 0`
    - `S⁺_t = 0`
    - 다음 k일 동안 `S⁺_{t+j} = j`(j = 1…k)
  - 저점은 대칭이다.
  - 교대를 강제한다(연속 정점은 높은 쪽, 연속 저점은 낮은 쪽).
  - 실시간: 전환점은 확정일(t + k거래일)부터 보인다. 판정일 d의 상태는 d까지 확정된 마지막 전환점 이후 국면이다.
  - 사후: 전환일 다음 날로 소급한다.
- [ ] **Step 1: 실패하는 테스트** — `server/tests/test_regimes_dd_proietti.py`

```python
def _zigzag():
    # 0~10일 상승, 11~20일 하락, 21~30일 상승 (일 1%) — 원문 WP §2 정의의 최소 예
    r = [0.0] + [0.01] * 10 + [-0.01] * 10 + [0.01] * 10
    lp = pd.Series(np.cumsum(r), index=pd.bdate_range("2001-01-01", periods=31))
    return lp


def test_proietti_confirms_after_k_days():
    tps = proietti_turning_points(_zigzag(), tau=5, k=2)
    days = _zigzag().index
    assert tps == [("peak", days[10], days[12]), ("trough", days[20], days[22])]


def test_dd_proietti_realtime_is_confirmation_date():
    px = np.exp(_zigzag()) * 100
    out = run_model("dd_proietti", {"kospi_daily": px}, "KR").variants["5-2"]   # 비기본 변형(τ5·k2)
    rt = out.set_index("ref_period")["state"]
    days = px.index.strftime("%Y-%m-%d")
    assert days[11] not in rt.index          # 확정(12번째 날) 전에는 행이 없다
    assert rt[days[12]] == "bear" and rt[days[21]] == "bear" and rt[days[22]] == "bull"
```

  - 추가 테스트 `test_proietti_alternation_keeps_higher_peak`: 정점 후보 두 개 사이에 저점 후보가 없으면 높은 쪽만 남는다.
  - 변형 결과의 사후 행은 `variants`에 담지 않는다(실시간만). 사후 소급 확인은 기본 변형(τ65·k22)으로 긴 합성 자료에서 한다. 이름은 `test_dd_proietti_revised_backdates_to_day_after_turning_point`다.
- [ ] **Step 2: 실패 확인 → 구현 → 통과 확인**(가드 케이스 `warmup_rows=130`).
- [ ] **Step 3: 커밋** — `feat(regimes): dd_proietti — τ·k 사슬 전환점, 확정일 기준 실시간`

### Task 5: 월간 규칙 3개 — `tsmom`·`ghm_cycle`·`cgh_state`

**Files:**
- Modify: `server/module/regimes/models/market.py`
- Modify: `server/tests/regimes/leakage/regime_guard_cases.py`
- Test: `server/tests/test_regimes_monthly_rules.py`

**Interfaces:**
- Consumes: Task 1 `monthly_excess_returns`, P0 `month_end_closes`
- Produces(세 모델 모두 `cadence=MONTHLY`·`kind=RULE`·`revised_policy="same"`, 입력은 지역별 지수 + 무위험 금리):
  - `tsmom`: 과거 12개월(m−11 … m) 누적 초과수익 `∏(1 + excess) − 1`의 부호다. `> 0`이면 `up`(→bull), 아니면 `down`(→bear).
    - 구현 전 원문(MOP 2012 §4)으로 "과거 12개월 초과수익" 정의를 확인한다.
    - 확인 결과를 명세 sources 증거 등급(`원문(사본)`)과 `rule_ko`에 적는다.
  - `ghm_cycle`
    - SLOW = 최근 12개월(m−11 … m) 월 초과수익 평균의 부호, FAST = m월 초과수익의 부호.
    - 상태: 둘 다 ≥ 0이면 `bull_phase`, SLOW ≥ 0이고 FAST < 0이면 `correction`, 둘 다 < 0이면 `bear_phase`, SLOW < 0이고 FAST ≥ 0이면 `rebound`.
    - scale 대응: bull, uncertain, bear, uncertain.
  - `cgh_state`: 과거 36개월(m−35 … m) 누적수익(가격, 무위험 차감 없음) ≥ 0이면 `up`(→bull), 아니면 `down`(→bear). 변형 `("36", "12")`.
  - fidelity_targets(설계 §10.1):
    - `ghm2023_shares`(descriptive): Bull 48.3%·Bear 16.7%·Correction+Rebound 35.0%, 유지 Bull→Bull 63.0%·Bear→Bear 55.0%
    - `ghm2023_sharpe`(performance): MED Sharpe 0.51 대 시장 0.38
    - `cgh2004_down_months`(descriptive)
    - `tsmom`: 없음

- [ ] **Step 1: 실패하는 테스트**

```python
def test_ghm_cycle_four_states_hand():
    # 12개월 평균 초과수익 부호 × 당월 부호 — 손으로 만든 월 초과수익 열
    ex = [0.01] * 12 + [-0.02] + [-0.05] * 12 + [0.03]
    states = ghm_states(pd.Series(ex, index=pd.period_range("2001-01", periods=len(ex), freq="M")))
    assert states[pd.Period("2001-12", "M")] == "bull_phase"
    assert states[pd.Period("2002-01", "M")] == "correction"      # 12개월 평균 (0.11-0.02)/12 > 0, 당월 < 0
    assert states[pd.Period("2003-01", "M")] == "bear_phase"
    assert states[pd.Period("2003-02", "M")] == "rebound"


def test_tsmom_waits_for_risk_free_history():
    out = run_monthly("tsmom", region="KR", px_start="1990-01-03", rf_start="1991-03-01")
    assert out.timeline["ref_period"].iloc[0] == "1992-03"   # 첫 초과수익 1991-04, 12개월 누적은 1992-03부터
```

  - `ghm_states(excess: pd.Series) -> pd.Series`는 `market.py`의 순수 함수로 노출한다.
  - `run_monthly`는 `testing`에 추가한다. 합성 지수와 합성 월 금리로 모델을 돌린다.
  - 그 밖의 테스트 이름:
    - `test_cgh_state_uses_36_month_price_return_ge_zero`(경계 0은 up)
    - `test_tsmom_sign_zero_is_down`
- [ ] **Step 2: 실패 확인 → 구현 → 통과 확인**(가드 케이스 세 개 `warmup_rows=36`).
- [ ] **Step 3: 커밋** — `feat(regimes): tsmom·ghm_cycle·cgh_state 월간 규칙 — 전월 무위험 금리로 초과수익`

### Task 6: `jpm_hmm` — 2상태 Gaussian HMM (추정형, 체크포인트)

**Files:**
- Create: `server/module/regimes/models/hmm.py`
- Modify: `server/tests/regimes/leakage/regime_guard_cases.py`
- Test: `server/tests/test_regimes_jpm_hmm.py`

**Interfaces:**
- Produces:
  - `fit_gaussian_hmm(x: np.ndarray, init: HmmParams | None, max_iter: int = 500, tol: float = 1e-8) -> HmmParams`
    - `HmmParams`는 dataclass(mu_up, mu_down, sigma_up, sigma_down, p_uu, p_dd, pi_up, loglik, iterations, n_obs)다.
    - 정렬: Up = 평균이 큰 상태, 같으면 표준편차가 작은 상태.
    - 분산 하한은 1e-10이다.
  - `filter_prob_up(x: np.ndarray, params: HmmParams) -> np.ndarray`: scaled forward만 쓴다(미래 행 불사용).
  - `smooth_prob_up(x, params) -> np.ndarray`: forward–backward이고 사후 모드 전용이다.
  - `jpm_hmm` 등록.
    - `cadence=DAILY`, `kind=ESTIMATED`, `revised_policy="separate"`
    - states: `up`(→bull)·`down`(→bear)
    - score = P(Up)(0~1, decimals 3)
    - 지표 `p_up`
    - fidelity_targets: `jpm2017_risk`(performance) = S&P 500 변동성 16.8% → 11%, 최대낙폭 56.8% → 38.4%. 정성 비교다.
- 규칙:
  - 입력: 일간 로그 수익률. US는 1971-04-01부터, KR은 1990-01-03부터.
  - 재추정: 매달 마지막 거래일에 표본 시작부터 그날까지 전부(확장창) 적합한다.
    - 첫 적합은 관측 756개 이상일 때부터다(설계 판단).
    - 첫 적합 초기값은 21일 실현변동성 하위 절반과 상위 절반의 평균·표준편차다. 전이 [[0.98,0.02],[0.05,0.95]], π_up 0.5.
    - 이후는 직전 적합값으로 warm start한다.
  - 실시간: 재추정일 r_k 이후 다음 재추정일까지(r_k 포함 ~ r_{k+1} 전) 각 날의 상태를 θ_k의 filtered P(Up) > 0.5로 정한다. filter는 표본 시작부터 돌린다. 행 flags에 `refit=YYYY-MM-DD`를 적는다.
  - 사후: 전 표본 적합 + smoothed P(Up) > 0.5.
  - 체크포인트: 재구축에서 재추정일을 시간순으로 처리하다가 `ctx.deadline`에 닿으면 `BudgetExceeded(partial)`을 낸다. partial의 params는 처리한 재추정일까지다.
  - 증분: `ctx.prior.params`에 없는 재추정일만 적합한다. 보통 월말 1회다.

- [ ] **Step 1: 실패하는 테스트**
  - `test_fit_recovers_two_regimes`
    - 합성 2상태 자료(시드 20261130, 4,000일)를 쓴다. μ_up .0006·σ_up .0078, μ_down −.0008·σ_down .0174, 유지확률 0.9979·0.9880(Nystrup et al. 2020 표 1)이다.
    - 단언: μ_up > μ_down, σ_down > σ_up, 참 상태 대비 filtered 분류 정확도 ≥ 0.85.
  - `test_filter_ignores_future`: `filter_prob_up(x[:t], θ)`와 `filter_prob_up(x, θ)[:t]`가 rtol 1e-12로 같다.
  - `test_jpm_hmm_no_rows_before_min_obs`: 첫 실시간 행의 판정일이 756번째 관측 이후 첫 월말 이후다.
  - `test_jpm_hmm_rows_use_params_fitted_on_or_before_decision`: 모든 실시간 행의 `refit=` 날짜가 그 행의 ref 날짜 이하다.
  - `test_jpm_hmm_checkpoint_then_resume_equals_single_run`
    - 가짜 clock으로 첫 실행을 중간에 끊고 prior로 이어 돌린다.
    - 그 params·timeline이 한 번에 돈 결과와 rtol 1e-12로 같아야 한다.
- [ ] **Step 2: 실패 확인 → 구현 → 통과 확인.**
  - 가드 케이스(`warmup_rows=800`)는 합성 1,200일·KR만 쓴다. 추정형이라 무겁다.
  - 성능 기준: 합성 4,000일 전체 재구축이 맥북에서 60초 안이어야 한다. 넘으면 EM 루프를 벡터화한다.
- [ ] **Step 3: 커밋** — `feat(regimes): jpm_hmm — 월말 확장창 EM 재추정·filtered 판정·체크포인트 이어받기`

### Task 7: `insight_phase` — 현행 성장×물가 4국면을 엔진으로 (계약 유지)

**Files:**
- Modify: `server/module/regime.py`
  - 순수 함수 `phase_frame(cli: pd.Series, cpi: pd.Series) -> pd.DataFrame`를 뽑는다. index는 **참조월** Period이고 시프트하지 않는다.
  - `phase_history()`는 `phase_frame(...)`의 index를 +1하고 `PHASE_START`로 자른 결과를 돌려준다. 동작은 바뀌지 않는다.
- Create: `server/module/regimes/models/insight.py`
- Modify: `server/tests/regimes/leakage/regime_guard_cases.py`
- Test: `server/tests/test_regimes_insight_phase.py`

**Interfaces:**
- Produces: `insight_phase` 등록.
  - `question=GROWTH_INFLATION`, `regions=("US",)`, `cadence=MONTHLY`, `kind=RULE`, `fidelity=F5`
  - `revised_policy="same"`. 빈티지가 P1b 전에는 없어 두 이력의 값이 같다. `vintage_quality="lag_rule"`이다.
  - 행:
    - `ref_period` = 참조월(두 입력 모두 있는 달)
    - `decision_date` = 두 입력 `MonthlyLag(20)` 중 늦은 것. 결과적으로 참조월 다음 달 20일이다.
    - state = 현행 국면명의 소문자. score 없음.
    - 지표: `cli_delta`, `cpi_yoy_delta`
  - fidelity_targets: `current_regime_phase`(descriptive). 같은 입력에서 `phase_history()`와 국면이 모두 같아야 한다.

- [ ] **Step 1: 실패하는 테스트**

```python
def test_phase_history_unchanged_by_refactor(monkeypatch):
    # 리팩터링 전 구현을 테스트 안에 그대로 복사한 _old_phase_history와 비교
    monkeypatch.setattr(regime, "_cli", lambda country="USA": CLI)
    monkeypatch.setattr(regime, "_cpi", lambda: CPI)
    pd.testing.assert_frame_equal(regime.phase_history(), _old_phase_history(CLI, CPI))


def test_insight_phase_matches_current_screen():
    out = run_model("insight_phase", {"cli_usa_monthly": CLI, "cpi_us_monthly": CPI}, "US")
    ours = out.timeline.set_index("ref_period")["state"]
    theirs = regime.phase_frame(CLI, CPI)["phase"].str.lower()
    assert (ours == theirs.rename(index=str).reindex(ours.index)).all()
    assert out.timeline["decision_date"].iloc[0].day == 20
```

  - `CLI`·`CPI`는 파일 안의 합성 월간 Series다(`testing.synthetic_monthly`).
  - 기존 `server/tests/test_regime_lag.py`도 그대로 통과해야 한다.
- [ ] **Step 2: 실패 확인 → 구현 → 통과 확인.**
  - Run: `cd server && .venv-test/bin/python -m pytest tests/test_regimes_insight_phase.py tests/test_regime_lag.py tests/test_overview_api.py tests/test_strategy_analytics_api.py -q`
  - `phase_history` 소비자 테스트도 함께 돌린다.
- [ ] **Step 3: 커밋** — `refactor(regime): phase_frame 추출(동작 동일) + insight_phase 모델`

### Task 8: `insight_gauge` — 리스크오프 게이지의 시점 이력

**Files:**
- Modify: `server/module/regimes/models/insight.py`
- Modify: `server/tests/regimes/leakage/regime_guard_cases.py`
- Test: `server/tests/test_regimes_insight_gauge.py`

**Interfaces:**
- Produces: `insight_gauge` 등록.
  - `question=STRESS`, `regions=("US",)`, `cadence=DAILY`, `kind=RULE`, `fidelity=F5`, `revised_policy="separate"`
  - 입력: `t10y2y_daily`, `hyg_daily`, `ief_daily`, `vix_daily`, `unrate_monthly`
  - 구성요소 4개는 현행 `risk_gauge()`와 같은 정의다.
    - 10Y−2Y: 낮을수록 위험이다(점수 = 100 − 백분위).
    - HYG−IEF 126거래일 상대수익: 낮을수록 위험이다.
    - VIX: 높을수록 위험이다.
    - 실업률 − 12개월 최저: 높을수록 위험이다.
  - 동일가중 평균이 score다(decimals 1).
  - states: `low`(<35, 낮음), `neutral`(35~65, 중립), `high`(>65, 높음). scale은 low, low, high다.
- 규칙:
  - 판정일은 구성요소 중 하나라도 새 값이 공표된 KST 날짜(07:00 기준)다.
  - 각 구성요소는 판정일의 asof 값을 쓴다.
  - 실시간 백분위 = 그 구성요소의 판정일까지 공표된 관측 가운데 현재값보다 작은 비율 × 100(확장창)이다.
  - 사후 백분위 = 전체 이력 기준(현행 화면 방식)이다.
  - 행 시작: 모든 구성요소가 252개 이상(실업률 갭은 24개월 이상) 공표된 첫 판정일이다(설계 판단). 사후도 같은 날부터다.
- [ ] **Step 1: 실패하는 테스트**
  - `test_gauge_realtime_percentile_is_expanding`: 손계산 4개 관측이다. 값 [3, 1, 2, 4]의 실시간 백분위는 [0, 0, 33.33, 75.0]이다(자기 자신 포함 이전 관측 중 작은 비율).
  - `test_gauge_revised_matches_current_risk_gauge_last_value`
    - 합성 입력에서 사후 이력의 마지막 score가 같은 입력의 `regime.risk_gauge()["score"]`와 rtol 1e-9로 같아야 한다.
    - monkeypatch 대상은 `_fred`·`_hyg_ief`다.
  - `test_gauge_never_maps_to_crisis`
- [ ] **Step 2: 실패 확인 → 구현 → 통과 확인**(가드 케이스 `warmup_rows=300`).
- [ ] **Step 3: 커밋** — `feat(regimes): insight_gauge — 확장창 백분위 실시간 이력, 사후는 현행 방식`

### Task 9: 누수 감사 관문 (`audits/`)

**Files:**
- Create: `server/module/regimes/audits/leak_audits.json` — 내용 `{"audits": []}`
- Create: `server/module/regimes/evaluate/__init__.py`
- Create: `server/module/regimes/evaluate/gate.py`
- Test: `server/tests/test_regimes_gate.py`

**Interfaces:**
- Produces:
  - `AuditRecord(model_id: str, model_version: str, verdict: Literal["pass","fail","unverified"], audited_commit: str, date: str, report: str)`
  - `load_audits(path: Path | None = None) -> list[AuditRecord]`
  - `is_measured(model_id: str, model_version: str, audits: list[AuditRecord]) -> bool`
    - 같은 (id, version)의 **가장 최근** 기록이 `pass`일 때만 True다.
    - 버전이 바뀌면 다시 감사해야 한다.
- [ ] **Step 1: 테스트**
  - `test_unmeasured_without_record`
  - `test_version_bump_requires_new_audit`
  - `test_latest_record_wins_fail_after_pass`
- [ ] **Step 2: 실패 확인 → 구현 → 통과 확인 → 커밋** — `feat(regimes): 누수 감사 관문 — (모델, 버전)별 pass 기록 없으면 미측정`

### Task 10: E1 국면 통계

**Files:**
- Create: `server/module/regimes/evaluate/stats.py`
- Test: `server/tests/test_regimes_e1.py`

**Interfaces:**
- Produces:
  - `state_stats(realtime: pd.DataFrame, cadence: str, prob: pd.Series | None = None) -> E1Summary`(dict)
  - 키:
    - `time_share`: {state: %}
    - `mean_duration`: {state: 단위 수}
    - `duration_unit`: "days"|"months"
    - `transitions_per_year`
    - `transition_matrix`: {from: {to: p}}
    - `rcm`: 0~100 | None
    - `n`
    - `start`, `end`
  - 한 상태뿐이면 `transition_matrix`의 다른 상태 칸은 None이고 `note="single_state"`다.
- [ ] **Step 1: 실패하는 테스트**

```python
def test_e1_hand_monthly():
    tl = _monthly_states(["bull", "bull", "bear", "bear", "bear", "bull"])
    s = state_stats(tl, "monthly")
    assert s["time_share"] == {"bull": 50.0, "bear": 50.0}
    assert s["mean_duration"] == {"bull": 1.5, "bear": 3.0}
    assert s["transitions_per_year"] == 4.0
    assert s["transition_matrix"]["bull"] == {"bull": 0.5, "bear": 0.5}
    assert round(s["transition_matrix"]["bear"]["bear"], 4) == 0.6667


def test_rcm_bounds():
    assert state_stats(_monthly_states(["bull"] * 2), "monthly", prob=pd.Series([0.5, 0.5]))["rcm"] == 100.0
    assert state_stats(_monthly_states(["bull"] * 2), "monthly", prob=pd.Series([1.0, 0.0]))["rcm"] == 0.0
```

  - 추가: `test_e1_single_state_no_division`
- [ ] **Step 2: 실패 확인 → 구현 → 통과 확인 → 커밋** — `feat(regimes): E1 국면 통계·RCM`

### Task 11: E2 국면별 이후 수익률 (블록 부트스트랩)

**Files:**
- Create: `server/module/regimes/evaluate/forward.py`
- Test: `server/tests/test_regimes_e2.py`

**Interfaces:**
- Produces:
  - `forward_returns(realtime: pd.DataFrame, price: PitSeries, horizons: tuple[int, ...] = (21, 63, 126, 252), n_boot: int = 2000, seed: int = 20261130) -> dict`
  - 반환:
    - `{state: {h: {"mean", "median", "hit_rate", "std", "diff_vs_all", "ci90": [lo, hi], "n_obs", "n_episodes", "insufficient"}}}`
    - `"all": {h: ...}`
    - `"entry_rule": "next_session_close"`, `"price_kind": "price_index"`
  - 단위: 수익률은 %다.
  - 진입 세션: `price.obs.available_at > decision_date`인 첫 관측이다(ADR-0039 E2). 청산은 진입 세션에서 h세션 뒤 종가다.
  - 부트스트랩: 상태별 수익 열을 판정일 순으로 놓고 circular block을 뽑는다.
    - 블록 = 일간 모델이면 h관측, 월간이면 ceil(h/21)관측.
    - `numpy.random.default_rng(seed)`를 쓴다.
  - `insufficient = n_episodes < 3`이다.
- [ ] **Step 1: 실패하는 테스트**

```python
def test_e2_entry_is_next_session_and_hand_means():
    px = _kr_prices([100, 101, 103, 102, 105, 106, 108])                 # d0..d6
    tl = _daily_states(px, ["bull", "bull", "bear", "bear", "bull"])     # d0..d4 18:00 판정
    r = forward_returns(tl, px, horizons=(1,), n_boot=200)
    assert round(r["bull"][1]["mean"], 4) == 0.9654                     # (103/101, 102/103, 108/106) − 1 평균
    assert round(r["bear"][1]["mean"], 4) == 1.9468                     # (105/102, 106/105) − 1 평균
    assert r["bull"][1]["n_episodes"] == 2 and r["bull"][1]["insufficient"] is True


def test_e2_us_decision_waits_for_us_session():
    # 미국 d 종가 판정은 d+1 07:00 KST → 진입은 d 다음 미국 세션 종가
    px = _us_prices([100, 110, 121], ["2008-10-30", "2008-10-31", "2008-11-03"])
    tl = _decisions([("2008-10-31 07:00", "bull")])                      # d0 = 10-30 종가 판정
    r = forward_returns(tl, px, horizons=(1,), n_boot=50)
    assert round(r["bull"][1]["mean"], 4) == 10.0                         # 진입 10-31(110) → 청산 11-03(121)


def test_e2_bootstrap_is_deterministic():
    a = forward_returns(TL, PX, horizons=(21,), n_boot=300)
    b = forward_returns(TL, PX, horizons=(21,), n_boot=300)
    assert a["bull"][21]["ci90"] == b["bull"][21]["ci90"]
```

  - helper(테스트 파일 안):
    - `_kr_prices(values)`: 2001-01-01부터 영업일, `kr_close` 시장 `PitSeries`
    - `_us_prices(values, dates)`: `us_close`
    - `_daily_states(px, states)`: 앞 len(states)개 날짜의 18:00 판정
    - `_decisions([(ts, state)])`: realtime 행
  - 추가: `test_e2_single_state_diff_is_null`
- [ ] **Step 2: 실패 확인 → 구현 → 통과 확인 → 커밋** — `feat(regimes): E2 이후 수익률 — 다음 세션 종가 진입·블록 부트스트랩·에피소드 수`
  - 이 함수는 결과 수치를 만드는 경로다. 테스트 자료는 합성뿐이고, 실제 수치는 Task 19 감사 뒤에만 계산된다.

### Task 12: E3 신호 성적 (Q4 사건 = `ps_dating` 사후 약세장)

**Files:**
- Create: `server/module/regimes/evaluate/signals.py`
- Test: `server/tests/test_regimes_e3.py`

**Interfaces:**
- Produces:
  - `signal_episodes(realtime: pd.DataFrame, risk_off: str, scale_of: Callable[[str], str]) -> list[tuple[pd.Period, pd.Period]]`
    - 실시간 행을 척도 값으로 바꾼 뒤 risk-off 연속 구간을 월 단위 (시작, 끝)으로 묶는다.
  - `score_signals(episodes, events: list[tuple[pd.Period, pd.Period]], pre_months: int) -> dict`
    - 키: `n_events`, `caught`, `missed`, `false_alarms`, `delays`(개월 list), `mean_delay`, `median_delay`, `per_event`
    - `per_event` 원소: `{peak, trough, caught, first_signal, delay}`
  - `q4_events(region_price: PitSeries) -> list[tuple[pd.Period, pd.Period]]`
    - 같은 지역 지수의 월말 로그 종가에 `ps_turning_points`를 적용한 사후 약세장(정점 → 저점)이다.
  - 배지 문구 `badge_text(result) -> str`
    - 형식: `"약세장 {caught}/{n_events} 포착 · 오경보 {false_alarms} · 평균 지연 {mean_delay:.1f}개월"`
    - 사건이 없으면 `"실시간 기록 없음"`이다.
- [ ] **Step 1: 실패하는 테스트**

```python
def test_score_signals_catch_lead_and_false_alarm():
    events = [(pd.Period("2002-07", "M"), pd.Period("2003-10", "M"))]
    eps = [(pd.Period("2002-05", "M"), pd.Period("2002-12", "M")), (pd.Period("2004-08", "M"), pd.Period("2004-09", "M"))]
    r = score_signals(eps, events, pre_months=3)
    assert (r["caught"], r["missed"], r["false_alarms"], r["delays"]) == (1, 0, 1, [-2])
    assert badge_text(r) == "약세장 1/1 포착 · 오경보 1 · 평균 지연 -2.0개월"
```

  - 추가:
    - `test_score_signals_window_edges`: 정점 − 3개월 시작은 포착이고 정점 − 4개월은 오경보다.
    - `test_e3_single_state_no_events`
- [ ] **Step 2: 실패 확인 → 구현 → 통과 확인 → 커밋** — `feat(regimes): E3 신호 성적 — PS 사후 약세장 기준 포착·오경보·지연`

### Task 13: E6 재현 검증

**Files:**
- Create: `server/module/regimes/evaluate/reproduce.py`
- Test: `server/tests/test_regimes_e6.py`

**Interfaces:**
- Produces:
  - `REPRODUCERS: dict[str, Callable[[ReproContext], TargetResult]]`. 키는 `FidelityTarget.id`다.
    - `ReproContext`는 모델·지역·timeline·입력 `PitSeries`·연표를 담는다.
    - `TargetResult`는 `{"target_id", "status", "computed", "expected", "tolerance_ko", "note"}`다.
    - status는 `pass|mismatch|qualitative|no_target|unmeasured`다.
  - P1a 목표(설계 §10.1 값 그대로)와 판정 방식:

    | 목표 | 판정 |
    |---|---|
    | `lt2002_table1` | ^GSPC 1928~1997 (20,15)·(20,10)·(15,15)·(15,10) 구간 수·평균 지속(주)을 계산, `qualitative` |
    | `ps_edwards2003` | 기간 평균 지속 계산 + KOSPI 사후 전환점과 P 1991-07·T 1992-07·P 1994-10·T 1998-09·P 1999-12 일치 여부, `qualitative` |
    | `jpm2017_risk` | performance → 관문 뒤 `qualitative` |
    | `cooper2004_down_months` | ^GSPC 1929~1995, `qualitative` |
    | `ghm2023_shares` | `qualitative` |
    | `ghm2023_sharpe` | performance → 관문 뒤 `qualitative` |
    | `cgh2004_down_months` | `qualitative` |
    | `proietti2024_sp500` | ^GSPC 2000-01-03~2023-08-31, τ65·k22: 약세 비중 31.66%, P(상승폭>0 \| 약세) 90.34%, P(낙폭>0 \| 강세) 80.91% — ±0.5%p면 `pass`, 아니면 `mismatch` |
    | `current_regime_phase` | 국면 전부 일치면 `pass` |

  - `compare_numeric(computed: float, expected: float, tol: float) -> Literal["pass","mismatch"]`
- [ ] **Step 1: 테스트**
  - `test_compare_numeric_tolerance_edges`: |차| = tol이면 pass, tol + 1e-9면 mismatch.
  - `test_performance_target_unmeasured_without_audit`
  - `test_proietti_target_computes_three_shares_on_synthetic`: 합성 자료에서 세 값이 0~100 범위이고 키가 맞다.
- [ ] **Step 2: 실패 확인 → 구현 → 통과 확인 → 커밋** — `feat(regimes): E6 재현 검증 — 원문 수치 대조(정량·정성)`

### Task 14: 평가 실행기와 `evaluation.json`

**Files:**
- Create: `server/module/regimes/evaluate/runner.py`
- Modify: `server/module/regimes/store.py` — `write_evaluation`/`read_evaluation`
- Test: `server/tests/test_regimes_eval_runner.py`

**Interfaces:**
- Produces:
  - `evaluate_all(models, loader, store, audits, deadline: float, clock) -> list[dict]`
    - 대상: `run.json`에서 `ok`인 단위.
    - deadline에 닿으면 멈춘다. 남은 단위의 이전 evaluation은 보존한다.
  - `models/{id}/{region}/evaluation.json`(= `EvaluationJson`)

```json
{"protocol": "ADR-0039", "protocol_version": 1, "model_version": "1", "computed_at": "…",
 "guard": {"status": "measured" | "unmeasured", "reason": null | "leak_audit_pending"},
 "sample": {"start": "…", "end": "…", "n_decisions": 0, "quality_segments": [{"quality": "market", "start": "…", "end": "…"}]},
 "counts": {"models": 10, "regions": 2, "variants": 4},
 "e1": {}, "e2": null, "e3": null, "e6": []}
```

  - 관문: `guard.status`가 `unmeasured`면 `e2`·`e3`는 `{"status": "unmeasured", "reason": "leak_audit_pending"}`다. `e6`의 performance 목표는 `unmeasured`다.
  - E3는 Q4 모델에만 계산한다. 다른 질문은 `{"status": "not_applicable"}`다(Q1은 P1b, Q2는 ADR 개정 뒤).
  - E2 평가 자산은 같은 지역 지수다(KR `kospi_daily`, US `spx_daily`).
- [ ] **Step 1: 테스트**
  - `test_runner_writes_unmeasured_without_audit`
  - `test_runner_measured_after_audit_record`: 감사 기록을 넣은 임시 json을 쓴다.
  - `test_runner_stops_at_deadline_keeps_old`
  - `test_runner_counts_models_regions_variants`
- [ ] **Step 2: 실패 확인 → 구현 → 통과 확인 → 커밋** — `feat(regimes): 평가 실행기 — 관문 적용 evaluation.json, 예산 내 처리`

### Task 15: 종합 — 보드(S1·S2)·일간 상태·국면 지도(S3)·원장

**Files:**
- Create: `server/module/regimes/synthesis.py`
- Modify: `scripts/build_insights.py`
  - `build_regime_lab` 순서: 엔진(`write_ledger=False`) → (rebuild 모드면) 평가 → 종합 → (증분이면) 원장
  - 보드 배지가 방금 계산한 평가를 읽게 하려고 평가를 종합 앞에 둔다.
  - 원장은 증분에서만, 보드 스냅샷으로 쓴다.
- Modify: `server/module/regimes/store.py` — `write_board`, `write_states_daily`, `write_map` / `read_*`
- Test: `server/tests/test_regimes_synthesis.py`

**Interfaces:**
- Produces(API 계약의 형태 그대로):
  - `build_board(region, specs, run, timelines: dict[str, pd.DataFrame], evaluations: dict[str, dict]) -> RegimeBoard`
    - 출력 경로: `board/{kr|us}.json`
  - `build_states_daily(region, specs, timelines) -> pd.DataFrame`
    - 열: `date, model_id, state, scale_value, score`
    - 판정일 다음 날짜부터 다음 판정 전까지 상태를 유지한다(앞으로만 채움).
    - 출력 경로: `states_daily/{kr|us}.parquet`
  - `build_map(region, states_daily, specs, official: dict) -> dict[Question, RegimeMap]`
    - 월말 상태다.
    - `official`은 NBER·기준순환일 사후 침체(`reference.recession_spans(region)`)와 `q4_events` 약세장이다.
    - 출력 경로: `map/{kr|us}.json`
- 규칙:
  - S1 집계에는 `unit_status == "ok"`인 단위만 넣는다. 나머지는 `excluded`에 사유와 함께 둔다.
  - 보드 행은 단위 상태와 관계없이 직전 timeline의 마지막 실시간 행을 보이고, `unit_status`를 단다.
  - `last_change`: 마지막 상태가 시작된 판정일과 그 전 상태.
  - `badge`
    - E3가 measured면 `kind="measured"`, `badge_text`
    - unmeasured면 `kind="unmeasured"`, `"누수 감사 전 — 미측정"`
    - E3 대상이 아니면 `kind="no_record"`, `"실시간 기록 없음"`
- [ ] **Step 1: 실패하는 테스트**
  - `test_board_summary_counts_market_question`: 가짜 timeline 3개(bull·bear·bear)면 `counts == {"bull": 1, "bear": 2}`, `by_horizon["market"] == {"n": 3, "risk_off": 2}`.
  - `test_board_excludes_stale_units_from_summary`: `failed` 단위는 행에는 있고 집계에서는 빠지며 `excluded`에 사유가 있다.
  - `test_states_daily_forward_fills_only_forward`: 판정 전 날짜에 상태가 없다.
  - `test_map_uses_month_end_state_and_null_before_start`
  - `test_build_regime_lab_writes_ledger_from_board_only_incremental`: 빌더 수준 테스트이고 rebuild 모드는 원장 0개다.
- [ ] **Step 2: 실패 확인 → 구현 → 통과 확인 → 커밋** — `feat(regimes): 종합 — 보드·일간 상태·국면 지도, 원장은 보드 스냅샷`

### Task 16: 미구현·2차 자료 모델 카탈로그

**Files:**
- Create: `server/module/regimes/catalog/unimplemented.json`
- Create: `server/module/regimes/catalog/__init__.py` — `load_unimplemented() -> dict`
- Test: `server/tests/test_regimes_catalog.py`

**Interfaces:**
- Produces:
  - `{"not_implemented": [{"group", "name", "reason"}], "secondary_only": [{"name", "institution", "rule", "source_type", "blocked"}]}`
  - 내용은 설계 문서 §7.8 표 41행과 §7.9 표 5행을 **글자 그대로** 옮긴다. §7.8 "보류한 후보" 문단은 넣지 않는다.
- [ ] **Step 1: 테스트**
  - `test_catalog_counts_match_spec`: 41·5행이어야 한다.
  - `test_catalog_has_no_empty_reason`
  - `test_catalog_names_unique_within_group`
  - 행 수는 설계 문서에서 직접 세어 확인한다:

```bash
python3 -I - <<'PY'
t = open("docs/superpowers/specs/2026-11-27-regime-model-lab-design.md", encoding="utf-8").read()
s = t[t.index("### 7.8"):t.index("### 7.9")]; u = t[t.index("### 7.9"):t.index("## 8.")]
print(sum(l.startswith("| ") and not l.startswith(("| 묶음", "|---")) for l in s.splitlines()),
      sum(l.startswith("| ") and not l.startswith(("| 모델", "|---")) for l in u.splitlines()))
PY
```

    Expected: `41 5`.
- [ ] **Step 2: 실패 확인 → 작성 → 통과 확인 → 커밋** — `feat(regimes): 미구현·2차 자료 모델 카탈로그(설계 §7.8·§7.9)`

### Task 17: 읽기 전용 `/regimes` API

**Files:**
- Create: `server/app/routers/regimes.py`
- Modify: `server/app/main.py` — import와 `app.include_router(regimes.router)`(L82~101 블록)
- Test: `server/tests/test_regimes_api.py`

**Interfaces:**
- Consumes: Task 14~16의 산출물 경로, `store.read_*`
- Produces:
  - 위 "API 계약"의 엔드포인트 6개.
  - `APIRouter(prefix="/regimes", tags=["Regimes"])`
  - 읽기 캐시: `module/regime.py`처럼 5분 버킷 `lru_cache`다. 키는 (경로, `int(time.time() // 300)`)이다.
  - `series` 다운샘플: 요청 구간이 5년을 넘으면 가격·지표를 주(W-FRI) 마지막 값으로 줄이고 `downsampled="weekly"`다. 레인은 구간 압축(run-length)이라 줄이지 않는다.
  - 반올림: score는 명세 `decimals`, 지표는 4자리, 수익률은 2자리다.
  - `mode=revised` + `revised_policy="same"`이면 실시간 행을 쓰고 `revised_same_as_realtime: true`다.
- [ ] **Step 1: 실패하는 테스트**
  - `monkeypatch.setenv("APP_DATA", tmp)` 후 store로 산출물을 쓰고, 기존 테스트처럼 라우터 함수를 직접 호출한다.
  - 테스트 이름:
    - `test_board_missing_returns_available_false`: 200이고 `reason == "missing"`.
    - `test_board_ok_shape_matches_contract`: 키 집합을 계약과 비교한다.
    - `test_model_unknown_id_404`
    - `test_series_lanes_keep_own_start`: lt_filter 가짜 timeline이면 revised 첫 start가 realtime보다 하루 이르다.
    - `test_series_revised_same_policy`
    - `test_series_downsamples_over_five_years`: 7년 일간 입력이면 `downsampled == "weekly"`이고 점 수가 ~365개 이하.
    - `test_series_rebuild_pending_returns_available_false_with_reason`
    - `test_catalog_includes_unimplemented_groups`
    - `test_map_filters_question`
    - `test_region_must_be_kr_or_us`(422)
- [ ] **Step 2: 실패 확인 → 구현 → 통과 확인.** Run: `cd server && .venv-test/bin/python -m pytest tests/test_regimes_api.py -q`.
- [ ] **Step 3: 커밋** — `feat(api): /regimes 읽기 전용 — 보드·카탈로그·모델·시계열·평가·지도`

### Task 18: Data Trust 등록

**Files:**
- Modify: `server/app/routers/overview.py:23-37`
  - `CORE_DATASETS["regime_lab"] = "국면 모델"`
  - `EXPECTED_LAG_SESSIONS["regime_lab"] = 2`
- Modify: `.github/workflows/deploy.yml:275` — `'.data_status | length == 5'` → `== 6`
- Test: `server/tests/test_overview_api.py`. 기존 `storage.read_parquet` 디스패처 패턴에 `regime_lab` 행을 넣는다.

**Interfaces:**
- Produces: Data Trust에 "국면 모델" 행이 생긴다.
  - `as_of` = 일간 모델 단위의 마지막 `ref_period` 최솟값이다(P0 Task 9 규칙).
  - 토요일 재구축 회차의 `built_at`은 평일 예약 판정(`_required_batch_start`)에 영향을 주지 않는다.
- [ ] **Step 1: 테스트**
  - `test_overview_lists_regime_lab`: label "국면 모델", level `ok`(as_of가 1세션 전, built_at이 21:00 회차 뒤).
  - `test_overview_regime_lab_preserved_is_warn`: skip 모드가 남긴 `preserved` 행이면 "이전 파일 보존".
- [ ] **Step 2: 실패 확인 → 구현 → 통과 확인 → 커밋** — `feat(data-trust): 국면 모델 신선도 등록 (deploy 스모크 5→6)`

### Task 19: `regime_asset_perf` 귀속 시차·`as_of` 수정

**Files:**
- Modify: `scripts/build_insights.py:370-407` (`_monthly_returns`, `build_regime_asset_perf`)
- Test: `server/tests/test_regime_asset_perf.py`(새 파일). bi import는 `test_build_insights_cli.py`와 같은 방식이다.

**Interfaces:**
- Produces:
  - **귀속:** 월 r의 수익을 `phase_history()`의 **r−1** 라벨에 귀속한다.
    - 라벨 M은 M월 중순에 알려지므로, M월 초에 알려져 있던 것은 M−1 라벨이다.
    - 구현은 `phases.index + 1`로 옮긴 Series로 `map`한다.
  - **`as_of`:** 귀속된 마지막 수익 달의 말일(`YYYY-MM-DD`)이다. 빌드일이 아니다.
  - 출력 열은 그대로이고 화면 `PhasePerformance`의 계약도 그대로다.
- [ ] **Step 1: 실패하는 테스트**

```python
def test_regime_asset_perf_attributes_next_month_return(monkeypatch):
    phases = pd.Series(["Goldilocks", "Stagflation"], index=pd.PeriodIndex(["2024-01", "2024-02"], freq="M"))
    rets = pd.DataFrame({"SPY": [1.0, 2.0, 3.0]}, index=pd.PeriodIndex(["2024-01", "2024-02", "2024-03"], freq="M"))
    monkeypatch.setattr(bi.regime, "phase_history", lambda: pd.DataFrame({"phase": phases}))
    monkeypatch.setattr(bi, "_monthly_returns", lambda: rets)
    df = bi.build_regime_asset_perf().set_index("phase")
    assert df.loc["Goldilocks", "mean_monthly_ret"] == 2.0     # 2024-02 수익 ← 2024-01 라벨
    assert df.loc["Stagflation", "mean_monthly_ret"] == 3.0    # 2024-03 수익 ← 2024-02 라벨
    assert set(df["as_of"]) == {"2024-03-31"}
```

- [ ] **Step 2: 실패 확인 → 구현 → 통과 확인 → 커밋** — `fix(batch): regime_asset_perf — 다음 달 수익 귀속, as_of는 마지막 자료월`

### Task 20: 첫 재구축 → 누수 감사 → 결과 보고 (운영, 사용자 확인 단계 포함)

**Files:**
- Create: `docs/reviews/2026-12-XX-regime-lab-p1a-leak-audit.md` (날짜는 실행일)
- Modify: `server/module/regimes/audits/leak_audits.json`

**Interfaces:**
- Produces: 감사 기록. 그 뒤 재구축에서 E2·E3가 계산되고 strategy-report가 나간다.

- [ ] **Step 1: 병합·배포 뒤 첫 토요일 재구축 로그 확인**(읽기 전용)
  - 확인할 것: 단위별 `ok`·`checkpoint`, 소요 시간, `run.json`.
  - checkpoint가 남으면 다음 토요일이 잇는다. 기다리기 어려우면 P0 Task 12의 수동 절차를 쓰되, 실행 전에 사용자에게 확인한다.
- [ ] **Step 2: 누수 감사**
  - 새 리뷰어 subagent에게 `backtest-hygiene` 스킬과 감사 표 15항목으로 다음을 감사하게 한다.
    - P1a diff 전체: `models/`, `evaluate/`, `pit/loaders.py`, `synthesis.py`
    - P0 엔진의 실시간 경로
  - 수익 수치는 리뷰어에게 보이지 않는다(evaluation.json의 E2·E3가 아직 unmeasured).
  - 모델마다 `pass|fail|unverified`와 근거(파일:줄, 실행한 가드)를 보고서에 적는다.
- [ ] **Step 3: 감사 기록 커밋**
  - `pass`인 모델만 `leak_audits.json`에 (id, version, audited_commit, date, report)로 추가한다.
  - `fail`이면 고친 뒤 버전을 올리고 다시 감사한다.
  - 커밋 메시지: `chore(regimes): P1a 누수 감사 기록 — pass N개`
- [ ] **Step 3b: 평가 재계산**
  - 기록이 배포되면 다음 토요일 재구축이 evaluation.json을 measured로 다시 쓴다(평가는 rebuild 회차마다 모든 ok 단위에 돈다).
- [ ] **Step 4: 결과 보고**
  - `strategy-report` 스킬로 첫 E2·E3·E6 결과 리포트를 낸다.
  - 수치는 커밋된 스크립트가 S3 `regimes/v1/models/*/*/evaluation.json`을 읽어 박는다.
  - 절대값·무조건 대비 차이·표본 수·에피소드 수·비용(E2는 비용 없음 표시)을 싣는다.
  - 화면에 수치가 보이기 시작하는 것은 이 보고 뒤다. UI는 evaluation이 measured일 때만 수치를 그린다.
- [ ] **Step 5: 운영 완료 기준(설계 §11 P1a)**
  - 재현 검증 결과가 기록돼 있다(`pass`/`qualitative`/`mismatch` 사유 포함).
  - 가드가 통과한다.
  - EC2 야간 5회 연속 정상이다(`6c-regime` 로그와 Data Trust "국면 모델" ok).
  - UI 계획의 스모크가 통과한다.
