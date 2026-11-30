# 국면 모델 랩 P0 — 엔진 기반과 EC2 실행 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 국면 모델 랩의 바닥을 만든다. 범위는 다음과 같다.
- 엔진: 명세·레지스트리·시점 데이터 층·기준 연표·엔진(증분·재구축·체크포인트·격리)·산출물 저장·실기록 원장.
- 실행: `build_insights.py`의 `regime_lab` 빌더, 그리고 EC2 야간 증분과 토요일 재구축 회차.
- 규약: 누수 가드 틀, 평가 규약 ADR, 산출물 경계 ADR.
- 시험 모델: `dm_bear` 하나로 전체 경로를 끝까지 통과시킨다.

**Architecture:**
- Insight-Invest에 `server/module/regimes/` 패키지를 만든다(순수 계산, FastAPI 의존 없음).
- 배치는 기존 `scripts/build_insights.py`의 빌더 한 개(`regime_lab`)로 붙는다.
- 산출물은 `datastore.storage`로 `APP_DATA/regimes/v1/` 아래에 쓴다.
- EC2 연결은 quant-data `scripts/server/run_pipeline.sh`에 두 가지를 더한다.
  - full 회차 맨 끝 단계 `6c-regime`(4분 상한)
  - 토요일 모드 `regime_rebuild`(60분 상한)
- API·화면은 P1a 계획에서 만든다.

**Tech Stack:** Python 3.12, pandas, numpy, pytest, bash(EC2), AWS EventBridge Scheduler(콘솔·CLI, CloudFormation 밖).

**Spec:** `docs/superpowers/specs/2026-11-27-regime-model-lab-design.md`. 이 계획이 구현하는 곳은 §6.2~6.5, §8.1~8.3, §8.4(ADR로 고정만), §8.6(일부), §8.8, §10.2, §11 P0, §14다.

**계획 묶음:**
- 1/4 `2026-11-30-regime-lab-p0a-quant-data.md`(독립)
- **2/4 이 문서**
- 3/4 `…-p1a-backend.md`
- 4/4 `…-p1a-ui.md`

이후 P0b·P1b·P2·P3 계획은 P1a가 EC2에서 5회 연속 정상으로 돈 뒤에 쓴다.

**Repo·브랜치·순서:**
- Part A (Task 1~9)
  - 레포: Insight-Invest, 브랜치 `feat/regime-lab-p0`(origin/main에서 시작)
  - PR 병합: **먼저**
- Part B (Task 10~12)
  - 레포: quant-data, 브랜치 `feat/regime-lab-pipeline`
  - PR 병합: Part A 병합 뒤. 그 전에 병합하면 EC2가 없는 `--only regime_lab` 선택지로 실패한다.

## Global Constraints

- **정직성:** 모든 판정 행은 `decision_date`·`ref_period`(참조기간)·`mode`·`vintage_quality`를 가진다. 사후 이력을 실시간 이력처럼 내보내는 경로를 만들지 않는다.
  - `decision_date`는 그 판정을 알 수 있게 된 **시각**이다(KST naive Timestamp, 예: 미국 종가 판정 `2008-11-01 07:00`). 화면은 날짜만 보인다.
  - 평가(E2)의 진입 시점이 이 시각으로 정해지므로 날짜로 자르지 않는다.
- **시점 규칙:** 숫자는 이 표대로 고정한다.

  | 원천 | `available_at` |
  |---|---|
  | KRX 일간 종가(거래일 d) | d 18:00 KST |
  | 미국 일간 종가(거래일 d, ET) | d+1일 07:00 KST |
  | 월간 시차 규칙 `MonthlyLag(day=N)` | 참조월 다음 달 N일 00:00 KST |

  - 월간 규칙의 N은 모델이 명세에 적는다. OECD CLI·CPI는 20, 실업률은 10이다.
  - KRX 지수는 `load_krx_index_master()`의 `launch_date` 이전 구간을 자른다.
- **데이터 접근:** `qdata.api`로만 읽는다. 모든 import는 함수 안에서 lazy하게 한다. 테스트는 레이크·네트워크 없이 `module.regimes.testing`의 합성 자료로만 돈다.
- **결정성:** 난수를 쓰면 시드를 `20261130`으로 고정한다. 산출물에 엔진·모델 버전, 입력별 마지막 관측일, 실행 호스트, git 커밋을 기록한다.
- **격리:** 한 모델·지역의 실패가 다른 단위를 막지 않는다. 실패한 단위는 직전 산출물을 그대로 두고 `run.json`에 사유를 남긴다. 낡은 값을 새 값처럼 쓰지 않는다.
- **시간 예산:**
  - 야간 증분: 모델 합계 240초.
  - 토요일 재구축: 3600초.
  - 예산이 끝나면 새 단위를 시작하지 않는다. 남은 단위는 `skipped_budget`(증분)이나 `checkpoint`(재구축)로 남긴다.
- **재구축 정책:** 버전이 바뀌었거나 산출물이 없는 단위는 야간 증분에서 계산하지 않는다(`rebuild_pending`, 화면은 "재계산 대기"). 재구축 모드는 대기 단위만 처리하고, 없으면 바로 끝난다.
- **원장:** `ledger/{yyyy}/{yyyy-mm-dd}.json`은 덧붙이기만 한다. 같은 날 파일이 있으면 쓰지 않는다. 재구축 모드는 원장을 쓰지 않는다.
- **의존성:** `server/requirements.txt`(API 이미지와 EC2 ii-venv가 공유)에 새 패키지를 넣지 않는다. P0는 pandas·numpy만 쓴다.
- **출력 경계:** 국면 산출물은 Insight-Invest 앱 안에만 둔다. `scripts/send_briefing.py`, ai-company, 뉴스레터, 매매 신호로 내보내지 않는다(ADR, Task 9).
- **도구:**
  - 테스트: `cd server && .venv-test/bin/python -m pytest tests/ -q` (CI: `python -m pytest -q -p no:cacheprovider tests`, `APP_DATA`=임시 경로)
  - pre-commit: black 100·isort profile black, `server/`만
  - 커밋: conventional commits + 한국어
- **ADR 번호:** 실행 시점 `docs/adr/`의 최대 번호 + 1, + 2를 쓴다. origin/main에 0038(기관 리서치 '자료' 화면)이 먼저 들어와 이 계획의 ADR은 0039·0040이다. 이 레포는 번호 중복 이력이 있으니 `ls docs/adr | sort`로 확인한다.

## Review Focus

1. **입력 자료가 없거나 짧을 때.**
   - P0a가 아직 배포되지 않아 `^GSPC`가 없으면 `load_prices`가 `KeyError`를 낸다. 그 단위는 `input_missing`이 되고 다른 단위는 계속 돈다.
   - 일부 구간만 있는 이력을 완전한 것처럼 쓰지 않는다.
   - 테스트: Task 6 `test_engine_input_missing_isolated`.
2. **예산이 회차 중간에 끝날 때.**
   - 쓰다 만 단위가 없어야 한다. 단위 파일을 먼저 쓰고 `run.json`을 마지막에 쓴다.
   - 남은 단위는 이전 산출물과 상태를 유지한다.
   - 테스트: Task 6 `test_engine_budget_stops_before_next_unit`.
3. **한 모델의 버전만 바뀔 때.**
   - 그 모델만 `rebuild_pending`이 되고 다른 모델은 정상으로 증분된다. 재구축 뒤 버전이 기록된다.
   - 테스트: Task 6 `test_engine_version_bump_marks_only_that_model`.
4. **같은 날 파이프라인이 두 번 돌 때(2b 재실행·수동 재시도).**
   - 원장이 덮어써지지 않는다. 증분 결과는 같은 입력이면 같다.
   - 테스트: Task 5 `test_ledger_never_overwrites`, Task 6 `test_engine_incremental_is_idempotent`.
5. **월말이 아직 끝나지 않은 달.**
   - 월간 모델은 진행 중인 달을 판정하지 않는다. 마지막 자료일이 11-27이면 마지막 `ref_period`는 10월이다.
   - 테스트: Task 7 `test_dm_bear_skips_incomplete_month`.

---

## Part A — Insight-Invest (`feat/regime-lab-p0`)

### Task 1: 평가 규약 ADR과 산출물 경계 ADR

결과를 보기 전에 고정해야 하는 문서라 코드보다 먼저 커밋한다.

**Files:**
- Create: `docs/adr/0039-regime-lab-evaluation-protocol.md`
- Create: `docs/adr/0040-regime-lab-output-boundary.md`

**Interfaces:**
- Produces: P1a `evaluate/`가 그대로 구현할 정의. 아래 수치는 ADR에 그대로 적는다.

- [ ] **Step 1: 평가 규약 ADR 작성.**
  - 머리: `# ADR-0039: 국면 모델 랩 평가 규약 (E0~E6)`, `- 날짜: 2026-11-30`, `- 상태: 채택`, `- 설계: docs/superpowers/specs/2026-11-27-regime-model-lab-design.md §8.4`.
  - 본문은 아래 정의를 빠짐없이 담는다.

  - **E0 공통**
    - 실시간 이력만 평가한다.
    - 평가 자산:
      - KR: KOSPI(가격지수, 배당 미포함 표시), CD 91일(`cd_91d`), 국고채 10년 근사 총수익
      - US: S&P 500 지수(`^GSPC`), 3개월 T-bill(`DTB3`), 10년 국채 근사 총수익
      - 국채 총수익 근사식은 P2에서 확정하고, P1a는 주식 자산만 쓴다.
    - 평가 시작일은 입력과 자산이 모두 있는 첫날이다.
    - 튜닝은 하지 않는다. 평가한 모델·지역·변형 수를 결과와 함께 기록한다.
    - 시점 품질별로 나눠 계산한다. 과거 성적 배지는 `vintage`·`market` 구간으로만 만든다.
    - **누수 감사 관문:** 수익형 수치(E2·E3·E4, 수익형 E6)는 `server/module/regimes/audits/leak_audits.json`에 (모델 id, 모델 버전)의 `pass` 기록이 있을 때만 계산·표시한다. 기록이 없으면 "미측정"이다.
  - **E1 국면 통계**
    - 지표: 국면별 시간 비중, 에피소드 평균 지속기간, 연간 전환 횟수, 경험적 전이행렬.
    - 일간 모델은 판정일 단위로, 월간 모델은 월 단위로 센다.
    - 2상태 확률 모형에는 RCM = 400 × mean(p × (1 − p))를 filtered 확률로 계산한다.
  - **E2 국면별 이후 수익률**
    - 진입 세션은 종가의 `available_at`이 `decision_date`보다 늦은 첫 세션이고, 그 세션 종가에 진입한다.
      - 예: KR 판정 d 18:00이면 진입은 d 다음 세션이다.
      - 예: US 판정 d+1 07:00이면 진입은 d 다음 미국 세션이다.
      - 같은 세션 종가 체결은 쓰지 않는다.
    - 기간은 21·63·126·252거래일(1·3·6·12개월)이다.
    - 통계: 평균, 중앙값, 상승 확률(r > 0), 표준편차, 무조건 평균과의 차이.
    - 90% 구간은 circular block bootstrap으로 낸다. 블록 = 기간 길이, 2,000회, 시드 20261130.
    - 독립 에피소드 수를 함께 싣는다. 에피소드가 3개 미만이면 "표본 부족"이다.
  - **E3 신호 성적**
    - 신호 에피소드: 실시간 이력에서 질문 척도의 risk-off 수준이 연속된 구간이다.
      - Q1: `signal`
      - Q2: `crisis`
      - Q4: `bear`
    - Q4 사건: 같은 지역 지수에 `ps_dating`의 사후 연표를 적용한 약세장(정점월 → 저점월).
      - 포착: 신호 에피소드가 [정점 − 3개월, 저점] 안에서 시작한다.
    - Q1 사건: NBER·기준순환일의 정점월 → 저점월(사후 연표, 발표일 무관).
      - 포착: 시작이 [정점 − 12개월, 저점] 안이다.
    - 지연 = 에피소드 시작월 − 정점월(개월, 음수 = 선행).
    - 오경보 = 어느 사건 창에도 시작하지 않은 에피소드. 놓침 = 포착이 없는 사건.
    - Q2의 사건 정의는 P2에서 이 ADR을 개정해 정하고, 그 전에는 Q2의 E3를 계산하지 않는다.
  - **E4 단순 규칙 검증**(P2에서 구현)
    - Q1·Q2·Q4: risk-off 수준 → 주식 0%, 중간 수준 → 50%, risk-on → 100%, 나머지는 국채.
    - Q5: 주식 60% 고정, 나머지 40%는 음의 상관 → 국채, 양의 상관 → 현금. 기준선은 국채를 쓰는 고정 60/40.
    - 비용: 편도 10bp, 민감도 0·25bp. 지연: 0·1·3기간.
    - 기준선: 주식 보유, 60/40, `tsmom`.
    - 지표: CAGR·변동성·Sharpe·최대낙폭·회전율, 절대값과 기준선 대비 초과 둘 다.
  - **E5 실시간 대 사후**(P2): 같은 날 국면 일치율, 확률 평균 절대차, 엇갈린 구간. `vintage` 구간에서만 계산한다.
  - **E6 재현 검증**: 명세의 `fidelity_targets`마다 상태를 매긴다.
    - `pass`·`mismatch`: 허용 오차가 있는 목표.
    - `qualitative`: 원문 표본·입력이 달라 계산값과 원문값을 나란히 보이기만 하는 목표.
    - `no_target`: 목표가 없는 모델.
    - `kind="performance"` 목표는 E0 관문을 따른다.

- [ ] **Step 2: 산출물 경계 ADR 작성.**
  - 머리: `# ADR-0040: 국면 모델 랩 산출물은 앱 안에만 둔다`.
  - 결정:
    - `app/regimes/` 산출물과 `module.regimes`는 Insight-Invest API·화면만 읽는다.
    - `scripts/send_briefing.py`, ai-company 보드·브리핑, 뉴스레터, 매매 신호, 외부 공개 경로로 내보내지 않는다.
    - 기존 `send_briefing._section_macro`의 `current_phase()`·`risk_gauge()` 사용은 그대로 둔다.
  - 근거: 메모 `analyst-brief-public-paths`, 설계 §2 비목표.

- [ ] **Step 3: 커밋**

```bash
git add docs/adr/0039-regime-lab-evaluation-protocol.md docs/adr/0040-regime-lab-output-boundary.md
git commit -m "docs(adr): 국면 모델 랩 평가 규약 E0~E6과 산출물 경계 고정 (결과 보기 전)"
```

### Task 2: 모델 명세·질문 척도·레지스트리

**Files:**
- Create: `server/module/regimes/__init__.py` (모듈 docstring만)
- Create: `server/module/regimes/spec.py`
- Create: `server/module/regimes/registry.py`
- Test: `server/tests/test_regimes_spec.py`

**Interfaces:**
- Produces (모든 이후 Task·P1a가 쓴다):
  - `class Question(str, Enum)`: `CYCLE="cycle"`, `STRESS="stress"`, `GROWTH_INFLATION="growth_inflation"`, `MARKET="market"`, `STOCK_BOND="stock_bond"`, `RISK_APPETITE="risk_appetite"`
  - `Horizon`(leading·coincident·confirming·market), `Cadence`(daily·weekly·monthly·quarterly), `Kind`(rule·published·estimated)
  - `Fidelity`(F1~F5)
  - `Evidence`: `ORIGINAL="원문"`, `ORIGINAL_COPY="원문(사본)"`, `SECONDARY="2차"`, `UNVERIFIED="미확인"`
  - `Mode`(realtime·revised·live), `VintageQuality`(vintage·lag_rule·market)
  - `@dataclass(frozen=True) ScaleLevel(code: str, label_ko: str, label_en: str, symbol: str)`
  - `@dataclass(frozen=True) QuestionScale(question: Question, levels: tuple[ScaleLevel, ...], risk_off: str | None, middle: str | None, risk_on: str | None)`
  - `QUESTION_SCALES: dict[Question, QuestionScale]`. 정확히 이 값:

    | 질문 | levels (code·label_ko·symbol) | risk_off | middle | risk_on |
    |---|---|---|---|---|
    | CYCLE | normal·정상·○ / watch·경계·◐ / signal·신호·● | signal | watch | normal |
    | STRESS | low·낮음·○ / high·높음·◐ / crisis·위기·● | crisis | high | low |
    | GROWTH_INFLATION | goldilocks·골디락스·G / reflation·리플레이션·R / stagflation·스태그플레이션·S / deflation·디플레이션·D | None | None | None |
    | MARKET | bull·강세·▲ / uncertain·불확실·◆ / bear·약세·▼ | bear | uncertain | bull |
    | STOCK_BOND | negative·음의 상관·− / positive·양의 상관·+ | None | None | None |
    | RISK_APPETITE | fear·공포·▽ / neutral·중립·○ / euphoria·과열·△ | None | None | None |

  - `SourceRef(title: str, url: str, evidence: Evidence)`
  - `StateDef(code: str, label_ko: str, label_en: str, scale_value: str, description_ko: str)`
  - `ScoreDef(name_ko: str, unit: str, decimals: int, thresholds: tuple[tuple[str, float], ...])`
  - `InputSpec(id: str, source: str, availability: str, transform_ko: str)`
    - `availability`는 `"kr_close"`·`"us_close"`·`"monthly_lag:<day>"`·`"vintage"` 중 하나다.
  - `FidelityTarget(id: str, description_ko: str, tolerance_ko: str, kind: Literal["descriptive", "performance"])`
  - `@dataclass(frozen=True) ModelSpec`. 필드는 설계 §8.3과 같다. 여기에 다음을 더한다.
    - `variants: tuple[str, ...] = ()`. 첫 원소가 기본 변형이다.
    - `revised_policy: Literal["same", "separate"] = "same"`. `same`이면 사후 이력이 실시간과 같아 모델이 realtime만 내고 API가 같은 행을 쓴다.
    - `def to_json(self) -> dict`: enum은 값, tuple은 list로 바꾼다.
      - 그 질문의 척도를 `"scale"` 키로 함께 넣는다: `{"question", "levels": [{"code","label_ko","label_en","symbol"}], "risk_off", "middle", "risk_on"}`. 화면이 척도 정의를 명세 하나로 받게 하려는 것이다.
  - `scale_json(question: Question) -> dict`: 위 `"scale"`과 같은 모양. API가 보드·지도에 척도를 실을 때 쓴다.
  - `registry.register(model) -> model`
    - 중복 id면 `ValueError`.
    - `validate_spec(spec)`을 부른다.
  - `registry.validate_spec(spec)`
    - 지역은 {"KR","US"}의 부분집합이어야 한다.
    - 모든 `StateDef.scale_value`가 그 질문 척도의 code여야 한다.
    - `fidelity_targets` id가 유일해야 한다.
    - `version`은 비어 있으면 안 된다.
  - `registry.all_models() -> list[RegimeModel]`: `module.regimes.models`를 import해 등록을 일으키고 id 순으로 돌려준다.
  - `registry.get_model(model_id: str)`: 없으면 `KeyError`.
  - `registry.model_ids() -> list[str]`

- [ ] **Step 1: 실패하는 테스트** — `server/tests/test_regimes_spec.py`

```python
import pytest

from module.regimes import registry
from module.regimes.spec import QUESTION_SCALES, Question, StateDef


def test_market_scale_levels_and_polarity():
    scale = QUESTION_SCALES[Question.MARKET]
    assert [(lv.code, lv.label_ko, lv.symbol) for lv in scale.levels] == [
        ("bull", "강세", "▲"), ("uncertain", "불확실", "◆"), ("bear", "약세", "▼")]
    assert (scale.risk_off, scale.middle, scale.risk_on) == ("bear", "uncertain", "bull")


def test_growth_inflation_has_no_polarity():
    scale = QUESTION_SCALES[Question.GROWTH_INFLATION]
    assert scale.risk_off is None and len(scale.levels) == 4


def test_validate_spec_rejects_state_outside_question_scale(make_spec):
    bad = make_spec(states=(StateDef("x", "엑스", "x", "signal", "Q4에 없는 값"),))
    with pytest.raises(ValueError, match="scale_value"):
        registry.validate_spec(bad)


def test_to_json_round_trips_enums(make_spec):
    js = make_spec().to_json()
    assert js["question"] == "market" and isinstance(js["regions"], list)
```

  - `make_spec`은 같은 파일의 fixture로 둔다. `dm_bear`와 같은 필드를 가진 최소 `ModelSpec`을 만든다.

- [ ] **Step 2: 실패 확인.** Run: `cd server && .venv-test/bin/python -m pytest tests/test_regimes_spec.py -q`. Expected: FAIL (`ModuleNotFoundError: module.regimes`).
- [ ] **Step 3: `spec.py`·`registry.py` 구현.** 위 Interfaces 그대로다. `RegimeModel`은 Task 6 `engine.py`의 Protocol이므로 `registry.py`에서는 `TYPE_CHECKING` import로만 참조한다.
- [ ] **Step 4: 통과 확인.** 같은 명령. Expected: PASS.
- [ ] **Step 5: 커밋**

```bash
git add server/module/regimes/__init__.py server/module/regimes/spec.py server/module/regimes/registry.py server/tests/test_regimes_spec.py
git commit -m "feat(regimes): 모델 명세·질문 척도·레지스트리"
```

### Task 3: 시점 데이터 층 (`pit/`)과 합성 자료

**Files:**
- Create: `server/module/regimes/pit/__init__.py`
- Create: `server/module/regimes/pit/series.py`
- Create: `server/module/regimes/pit/calendar.py`
- Create: `server/module/regimes/pit/loaders.py`
- Create: `server/module/regimes/testing.py`
- Test: `server/tests/test_regimes_pit.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) PitSeries(series_id: str, obs: pd.DataFrame)`
    - `obs` 열: `ref_period`(datetime64), `available_at`(datetime64, KST naive), `value`(float64), `quality`(str: VintageQuality 값).
    - 생성 시 `ref_period, available_at` 순으로 정렬하고 같은 (ref_period, available_at) 중복이면 `ValueError`.
    - `asof(d: pd.Timestamp) -> pd.Series`: `available_at <= d`인 관측 가운데 ref_period마다 가장 늦게 공표된 값. index는 ref_period.
    - `latest() -> pd.Series`: ref_period마다 마지막 빈티지(사후 모드).
    - `truncate(d) -> PitSeries`: `available_at <= d`만 남긴다. 누수 가드가 쓴다.
    - `perturb_after(d, factor: float = 5.0, log: bool = True) -> PitSeries`
      - `available_at > d`인 값을 바꾼다.
      - `log=True`(가격)면 로그 수익률 꼬리를 뒤집고 `-factor`를 곱해 다시 쌓는다.
      - `log=False`(금리·지수 수준)면 꼬리를 뒤집고 `factor`를 곱한다.
    - `last_ref_period() -> pd.Timestamp | None`
  - `calendar.kr_close_available(dates: pd.DatetimeIndex) -> pd.DatetimeIndex` = `dates + 18h`
  - `calendar.us_close_available(dates) -> pd.DatetimeIndex` = `dates + 1d + 7h`
  - `@dataclass(frozen=True) calendar.MonthlyLag(day: int)`
    - `.available(ref_months: pd.DatetimeIndex) -> pd.DatetimeIndex` = 참조월 다음 달 `day`일 00:00.
  - `calendar.last_session_of_month(region: Literal["KR","US"], month: pd.Period) -> pd.Timestamp | None`
    - `exchange_calendars`의 `XKRX`·`XNYS`를 쓴다.
    - 달력 객체는 (지역, 연도)별로 그 해 1월 1일~12월 31일 범위로 만들어 캐시한다(`functools.lru_cache`).
    - 달력이 그 해를 지원하지 않으면(`ValueError`) None을 돌려준다. 그때 완료 판정은 "다음 달 관측이 있다"만 쓴다.
    - 마지막 달의 완료 판정에만 쓴다.
  - `class InputMissing(Exception)`
  - `class InputLoader(Protocol): def load(self, key: str) -> PitSeries`
  - `class QdataLoader`: 키 두 개를 지원하고 결과를 키별로 캐시한다.
    - `"kospi_daily"`: `qdata_api.load_krx_index_prices(codes=["1001"])`의 `close`. 마스터의 1001 `launch_date` 이전은 자른다. `kr_close`, `market`.
    - `"spx_daily"`: `qdata_api.load_prices(["^GSPC"], fields=("adj_close",))["adj_close"]["^GSPC"]`. `us_close`, `market`.
    - 레이크에 키가 없으면(`KeyError`, `FileNotFoundError`) `InputMissing`을 낸다.
  - `testing.synthetic_daily_prices(start="2000-01-03", end="2010-12-31", seed=20261130, drift=0.0003, vol=0.012, crash=("2008-09-01", "2009-03-09", -0.004)) -> pd.Series`
    - 영업일 기하 랜덤워크다. `crash` 구간에는 일간 drift를 더해 약세 구간을 만든다.
  - `testing.as_market_series(series_id, prices, region: Literal["KR","US"]) -> PitSeries`
  - `testing.synthetic_monthly(start, end, seed, level, vol) -> pd.Series`

- [ ] **Step 1: 실패하는 테스트** — `server/tests/test_regimes_pit.py`

```python
import pandas as pd

from module.regimes.pit.calendar import MonthlyLag, kr_close_available, us_close_available
from module.regimes.pit.series import PitSeries
from module.regimes.testing import as_market_series, synthetic_daily_prices


def _lagged_cpi():
    ref = pd.date_range("2024-01-01", periods=4, freq="MS")
    obs = pd.DataFrame({"ref_period": ref, "available_at": MonthlyLag(day=20).available(ref),
                        "value": [1.0, 2.0, 3.0, 4.0], "quality": "lag_rule"})
    return PitSeries("cpi", obs)


def test_availability_rules():
    d = pd.DatetimeIndex(["2024-08-02"])
    assert kr_close_available(d)[0] == pd.Timestamp("2024-08-02 18:00")
    assert us_close_available(d)[0] == pd.Timestamp("2024-08-03 07:00")
    assert MonthlyLag(day=20).available(pd.DatetimeIndex(["2024-07-01"]))[0] == pd.Timestamp("2024-08-20")


def test_last_session_of_month_uses_exchange_calendars():
    from module.regimes.pit.calendar import last_session_of_month
    assert last_session_of_month("KR", pd.Period("2025-12", "M")) == pd.Timestamp("2025-12-30")  # KRX 연말 휴장
    assert last_session_of_month("US", pd.Period("2026-11", "M")) == pd.Timestamp("2026-11-30")


def test_asof_never_returns_values_published_after_d():
    s = _lagged_cpi()
    assert list(s.asof(pd.Timestamp("2024-03-19 23:59")).values) == [1.0]   # 1월분은 2월 20일, 2월분은 3월 20일
    assert list(s.asof(pd.Timestamp("2024-03-20")).values) == [1.0, 2.0]


def test_asof_picks_latest_vintage_per_ref_period():
    obs = pd.DataFrame({"ref_period": pd.to_datetime(["2024-01-01", "2024-01-01"]),
                        "available_at": pd.to_datetime(["2024-02-20", "2024-03-20"]),
                        "value": [1.0, 1.5], "quality": "vintage"})
    s = PitSeries("x", obs)
    assert s.asof(pd.Timestamp("2024-03-01")).iloc[0] == 1.0
    assert s.asof(pd.Timestamp("2024-03-21")).iloc[0] == 1.5
    assert s.latest().iloc[0] == 1.5


def test_perturb_after_keeps_prefix_and_positive_prices():
    s = as_market_series("p", synthetic_daily_prices(), "KR")
    cut = pd.Timestamp("2005-06-30 18:00")
    p = s.perturb_after(cut, factor=5.0, log=True)
    keep = s.obs["available_at"] <= cut
    pd.testing.assert_series_equal(s.obs.loc[keep, "value"], p.obs.loc[keep, "value"])
    assert (p.obs["value"] > 0).all() and not p.obs.loc[~keep, "value"].equals(s.obs.loc[~keep, "value"])
```

- [ ] **Step 2: 실패 확인.** Run: `cd server && .venv-test/bin/python -m pytest tests/test_regimes_pit.py -q`. Expected: FAIL.
- [ ] **Step 3: 구현.**
  - `QdataLoader`는 레이크를 직접 경로로 읽지 않는다. `from qdata import api as qdata_api`를 메서드 안에서 import한다.
  - 마스터 열 이름은 `qdata_api.load_krx_index_master()`의 실제 열로 확인한다(`index_code`·`launch_date` 예상). 1001 행이 없으면 자르지 않고 `logging.warning`을 남긴다.
- [ ] **Step 4: 통과 확인.** 같은 명령. Expected: PASS.
- [ ] **Step 5: `QdataLoader`의 실패 변환 테스트 추가 후 커밋.**
  - 테스트는 `monkeypatch`로 `qdata.api.load_prices`가 `KeyError("^GSPC")`를 내게 하고, `QdataLoader().load("spx_daily")`가 `InputMissing`을 내는지 본다.

```bash
git add server/module/regimes/pit server/module/regimes/testing.py server/tests/test_regimes_pit.py
git commit -m "feat(regimes): 시점 데이터 층 — 공표시각 기준 asof·시차 규칙·합성 자료"
```

### Task 4: 기준 연표 (NBER·국가데이터처 기준순환일)

**Files:**
- Create: `server/module/regimes/reference/__init__.py`
- Create: `server/module/regimes/reference/nber.csv`
- Create: `server/module/regimes/reference/kr_cycle.csv`
- Test: `server/tests/test_regimes_reference.py`

**Interfaces:**
- Produces:
  - CSV 열: `event`(peak|trough), `month`(YYYY-MM), `status`(confirmed|provisional), `announced`(YYYY-MM-DD 또는 빈칸), `source`(URL).
  - `load_cycles(region: Literal["US","KR"]) -> pd.DataFrame`. 위 열에 `month`는 Period, `announced`는 Timestamp/NaT다.
  - `recession_spans(region, asof: pd.Timestamp | None = None) -> list[tuple[pd.Period, pd.Period | None]]`
    - `asof=None`이면 사후 연표 전체다.
    - `asof`가 있으면 `announced <= asof`인 사건만 쓴다. 정점만 발표된 침체는 `(peak, None)`이다.
    - 발표일이 빈 사건은 실시간 질의에서 제외한다.

- [ ] **Step 1: 연표 채우기.**
  - `nber.csv`는 https://www.nber.org/research/data/us-business-cycle-expansions-and-contractions 표의 1854년 이후 정점·저점 전부다.
  - 발표일은 https://www.nber.org/research/business-cycle-dating/business-cycle-dating-committee-announcements 의 12건이다(2026-11-30 확인).

    | 사건 | 발표일 |
    |---|---|
    | 1980-01 정점 | 1980-06-03 |
    | 1980-07 저점 | 1981-07-08 |
    | 1981-07 정점 | 1982-01-06 |
    | 1982-11 저점 | 1983-07-08 |
    | 1990-07 정점 | 1991-04-25 |
    | 1991-03 저점 | 1992-12-22 |
    | 2001-03 정점 | 2001-11-26 |
    | 2001-11 저점 | 2003-07-17 |
    | 2007-12 정점 | 2008-12-01 |
    | 2009-06 저점 | 2010-09-20 |
    | 2020-02 정점 | 2020-06-08 |
    | 2020-04 저점 | 2021-07-19 |

    그 이전 사건의 `announced`는 빈칸이다.
  - `kr_cycle.csv`는 국가데이터처 기준순환일 표 전체(1972-03 저점부터)다. 출처는 국가데이터처 경기순환시계(KOSIS) 또는 보도자료다.
    - 확인된 발표일: 2017-09 정점 = 2019-09-20 확정, 2020-05 저점 = 2023-03-02 잠정(`status=provisional`).
    - 다른 사건은 보도자료에서 찾은 날만 채우고 나머지는 빈칸이다.

- [ ] **Step 2: 실패하는 테스트** — `server/tests/test_regimes_reference.py`

```python
import pandas as pd

from module.regimes.reference import load_cycles, recession_spans


def test_nber_known_rows():
    us = load_cycles("US")
    row = lambda e, m: us[(us["event"] == e) & (us["month"] == pd.Period(m, "M"))].iloc[0]
    assert row("peak", "2020-02")["announced"] == pd.Timestamp("2020-06-08")
    assert row("trough", "2009-06")["announced"] == pd.Timestamp("2010-09-20")
    assert pd.isna(row("peak", "1973-11")["announced"])
    assert (us["event"] == "peak").sum() == 34          # 1857-06 ~ 2020-02


def test_realtime_spans_respect_announcement():
    spans = recession_spans("US", asof=pd.Timestamp("2008-11-30"))
    assert (pd.Period("2007-12", "M"), None) not in spans      # 2008-12-01 발표 전
    spans = recession_spans("US", asof=pd.Timestamp("2008-12-01"))
    assert (pd.Period("2007-12", "M"), None) in spans          # 저점 발표 전이라 열린 구간


def test_kr_cycle_known_rows():
    kr = load_cycles("KR")
    peak = kr[(kr["event"] == "peak") & (kr["month"] == pd.Period("2017-09", "M"))].iloc[0]
    trough = kr[(kr["event"] == "trough") & (kr["month"] == pd.Period("2020-05", "M"))].iloc[0]
    assert peak["announced"] == pd.Timestamp("2019-09-20")
    assert (trough["status"], trough["announced"]) == ("provisional", pd.Timestamp("2023-03-02"))
    assert {pd.Period("2008-01", "M"), pd.Period("2009-02", "M")} <= set(kr["month"])
```

- [ ] **Step 3: 실패 확인 → 구현 → 통과 확인.** Run: `cd server && .venv-test/bin/python -m pytest tests/test_regimes_reference.py -q`. Expected: 구현 전 FAIL, 구현 후 PASS.
- [ ] **Step 4: 커밋**

```bash
git add server/module/regimes/reference server/tests/test_regimes_reference.py
git commit -m "feat(regimes): NBER·기준순환일 연표 — 발표일 전에는 존재하지 않는 라벨"
```

### Task 5: 산출물 저장소 (`store.py`)

**Files:**
- Create: `server/module/regimes/store.py`
- Test: `server/tests/test_regimes_store.py`

**Interfaces:**
- Consumes: `datastore.storage` (`read_json`, `write_json`, `read_parquet`, `write_parquet`, `exists`)
- Produces:
  - `ROOT = ("regimes", "v1")`
  - `TIMELINE_COLUMNS = ["decision_date", "ref_period", "mode", "state", "score", "flags", "vintage_quality"]`
  - `INDICATOR_COLUMNS = ["date", "mode", "indicator", "value"]`
  - `class RegimeStore`(무상태; 모든 경로는 `storage.*(*ROOT, ...)`)
    - `read_run() -> dict | None`
    - `write_run(run: dict) -> None`
    - `write_registry(specs: Sequence[ModelSpec]) -> None` → `registry.json` = `{"version": 1, "models": [spec.to_json()...]}`
    - `read_timeline(model_id, region) -> pd.DataFrame | None`
    - `write_unit(model_id, region, output: ModelOutput) -> None`
      - 쓰는 파일: `models/{id}/{region}/timeline.parquet`, `indicators.parquet`, `variants/{v}.parquet`, `params/{refit_date}.json`
      - `output.complete=False`면 params만 쓴다.
    - `read_params(model_id, region) -> dict[str, dict]`
    - `write_ledger(day: date, snapshot: dict) -> bool` → `ledger/{yyyy}/{yyyy-mm-dd}.json`. 이미 있으면 쓰지 않고 `False`를 돌려준다.

- [ ] **Step 1: 실패하는 테스트** — `server/tests/test_regimes_store.py`
  - `monkeypatch.setenv("APP_DATA", str(tmp_path))`를 쓴다(기존 `test_ipo_api.py` 패턴).
  - `test_write_unit_then_read_timeline_round_trips`: 열·dtype이 같아야 한다. `decision_date`는 datetime64, `score` NaN은 보존된다.
  - `test_incomplete_output_writes_params_only`: `complete=False`면 timeline 파일이 생기지 않고 `params/2009-01-30.json`만 있다.
  - `test_ledger_never_overwrites`:

```python
def test_ledger_never_overwrites(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_DATA", str(tmp_path))
    store = RegimeStore()
    assert store.write_ledger(date(2026, 12, 1), {"rows": [1]}) is True
    assert store.write_ledger(date(2026, 12, 1), {"rows": [2]}) is False
    assert json.loads((tmp_path / "regimes/v1/ledger/2026/2026-12-01.json").read_text())["rows"] == [1]
```

- [ ] **Step 2: 실패 확인 → 구현 → 통과 확인.** Run: `cd server && .venv-test/bin/python -m pytest tests/test_regimes_store.py -q`.
- [ ] **Step 3: 커밋** — `feat(regimes): 산출물 저장소 — 단위 파일·원장(덮어쓰기 금지)`

### Task 6: 엔진 — 증분·버전 재구축·체크포인트·예산·격리

**Files:**
- Create: `server/module/regimes/engine.py`
- Test: `server/tests/test_regimes_engine.py`

**Interfaces:**
- Consumes: Task 2~5.
- Produces:
  - `ENGINE_VERSION = "1"`
  - `class RegimeModel(Protocol)`: `spec: ModelSpec`, `def inputs(self, region: str) -> tuple[str, ...]`(로더 키), `def compute(self, data: Mapping[str, PitSeries], ctx: ComputeContext) -> ModelOutput`
  - `@dataclass(frozen=True) ComputeContext(region: str, prior: ModelOutput | None, deadline: float | None, clock: Callable[[], float])`
  - `@dataclass ModelOutput(timeline: pd.DataFrame, indicators: pd.DataFrame, params: dict[str, dict] = {}, variants: dict[str, pd.DataFrame] = {}, complete: bool = True)` (`field(default_factory=...)`)
  - `class BudgetExceeded(Exception)`: `partial: ModelOutput` 속성. 추정형 모델이 deadline에 닿으면 낸다.
  - `validate_timeline(df: pd.DataFrame, spec: ModelSpec) -> None`
    - 열이 `TIMELINE_COLUMNS`와 같아야 한다.
    - `state`가 명세 states code 안에 있어야 한다.
    - `mode`가 realtime/revised여야 하고, `revised_policy="same"`이면 realtime만 있어야 한다.
    - (mode, decision_date)가 오름차순이고 중복이 없어야 한다.
    - 어긋나면 `ValueError`.
  - `@dataclass(frozen=True) RunOptions(mode: Literal["incremental","rebuild","skip"], budget_s: float = 240.0, reason: str | None = None, now: pd.Timestamp | None = None, host: str | None = None, commit: str | None = None, write_ledger: bool = True)`
    - `write_ledger=False`면 엔진이 원장을 쓰지 않는다. P1a에서는 보드를 만든 뒤 빌더가 보드 스냅샷을 원장으로 쓴다.
  - `@dataclass UnitResult(model_id: str, region: str, model_version: str, cadence: str, status: str, message: str | None, last_decision_date: str | None, last_ref_period: str | None, history_changed_rows: int, inputs_as_of: dict[str, str])`
    - `cadence`는 `spec.cadence.value`다. 빌더가 Data Trust용 `as_of`를 고를 때 쓴다.
    - status 값: `ok`, `rebuild_pending`, `checkpoint`, `failed`, `skipped_budget`, `input_missing`.
  - `run_engine(models: Sequence[RegimeModel], loader: InputLoader, store: RegimeStore, options: RunOptions, clock: Callable[[], float] = time.monotonic) -> list[UnitResult]`
- 동작 규칙(테스트가 고정한다):
  - **단위:** (모델, 지역)이다. 순서는 모델 id → 지역 순이다.
  - **증분:** 이전 `run.json`의 단위 기록을 본다. `model_version`·`engine_version`이 현재와 다르거나 timeline이 없으면 계산하지 않고 `rebuild_pending`으로 둔다.
  - **재구축:** `rebuild_pending`·`checkpoint`·기록 없음인 단위만 계산한다. 계산하지 않은 단위는 이전 기록을 그대로 옮긴다. 대기 단위가 없으면 아무것도 쓰지 않고 `[]`를 돌려준다.
  - **예산:** `deadline = clock() + budget_s`. 각 단위를 시작하기 전에 `clock() >= deadline`이면 그 단위와 이후 단위는 `skipped_budget`(증분)이고, 재구축이면 대기 상태를 유지한다.
  - **입력:** 로더가 `InputMissing`을 내면 `input_missing`으로 두고 이전 파일은 건드리지 않는다. 같은 키는 한 실행에서 한 번만 로드한다.
  - **계산:** `compute`가 일반 예외를 내면 `failed`이고 메시지는 `"{type}: {exc}"`다. `BudgetExceeded`면 `partial`을 `write_unit`(params만)하고 `checkpoint`로 두며 메시지에 진행률을 적는다.
  - **이력 변경 계수:** 새 realtime 행과 이전 realtime 행을 같은 `decision_date`에서 비교한다. `state`가 다르거나 `score`가 1e-12보다 크게 다른 행 수다. `ok`일 때 기록한다.
  - **쓰기 순서:** 단위 파일 → `registry.json` → `run.json` → (증분에서만) 원장이다.
    - `run.json` = `{"engine_version", "mode", "started_at", "finished_at", "host", "commit", "reason", "units": {"{id}/{region}": {...UnitResult..., "engine_version", "built_at"}}}`
  - **원장 스냅샷:** 증분에서 `options.now`의 KST 날짜로 쓴다. 각 단위 timeline의 마지막 realtime 행에서 `model_id, region, model_version, decision_date, ref_period, state, score, vintage_quality`를 담는다.
  - **skip 모드:** 계산하지 않는다. `run.json`의 `mode="skip"`·`reason`만 갱신하고 단위 기록은 보존한 채 `[]`를 돌려준다.

- [ ] **Step 1: 실패하는 테스트** — `server/tests/test_regimes_engine.py`
  - 테스트 안에 두 가짜 모델을 정의한다.
    - `_FakeRule`: 입력 하나를 받아 "값 > 0 → bull, 아니면 bear"로 판정하는 일간 규칙.
    - `_FakeEstimated`: `prior.params`에 없는 월말마다 "적합" 1회를 하고, 호출할 때마다 가짜 clock을 10초 전진시킨다.
  - 로더는 `testing.as_market_series`로 만든 사전이다.
  - 테스트 이름과 핵심 단언:
    - `test_engine_first_run_marks_new_units_rebuild_pending`: 증분 첫 실행이면 모든 단위가 `rebuild_pending`이고 timeline 파일이 없다.
    - `test_engine_rebuild_then_incremental_ok`: rebuild 뒤 증분이 `ok`이고 `last_decision_date`가 입력 마지막 날 기준이다.
    - `test_engine_version_bump_marks_only_that_model`: 버전을 올린 모델만 `rebuild_pending`이고 다른 모델은 `ok`다.
    - `test_engine_budget_stops_before_next_unit`: budget 15초, 가짜 clock이 단위당 10초면 두 번째 단위는 계산하고 세 번째는 `skipped_budget`이다.
    - `test_engine_checkpoint_resumes`: `_FakeEstimated`에 budget 25초면 첫 rebuild가 `checkpoint`이고 params가 일부 저장된다. 두 번째 rebuild가 `ok`이고, 적합 횟수 합이 월말 수와 같다(중복 적합 없음).
    - `test_engine_input_missing_isolated`: 한 단위는 `input_missing`이고 다른 단위는 `ok`이며 이전 파일이 보존된다.
    - `test_engine_failure_keeps_previous_files`: `compute`가 예외를 내는 단위는 `failed`이고 이전 timeline이 그대로다.
    - `test_engine_incremental_is_idempotent`: 같은 입력으로 증분을 두 번 돌리면 `history_changed_rows == 0`이고 원장 파일은 1개다.
    - `test_engine_skip_mode_records_reason`: `run.json["mode"] == "skip"`이고 `["reason"] == "time_budget"`이며 단위 기록이 보존된다.
    - `test_validate_timeline_rejects_revised_rows_when_policy_same`
- [ ] **Step 2: 실패 확인.** Run: `cd server && .venv-test/bin/python -m pytest tests/test_regimes_engine.py -q`. Expected: FAIL.
- [ ] **Step 3: `engine.py` 구현.** 위 규칙 그대로다. `time.monotonic`은 인자로 주입한다. 실행 시각 문자열은 `pd.Timestamp.now(tz="Asia/Seoul").isoformat()`이다.
- [ ] **Step 4: 통과 확인.** 같은 명령. Expected: PASS.
- [ ] **Step 5: 커밋** — `feat(regimes): 엔진 — 증분·버전 기반 재구축·체크포인트·예산·단위 격리`

### Task 7: 시험 모델 `dm_bear` (Daniel & Moskowitz 2016)

**Files:**
- Create: `server/module/regimes/models/__init__.py` (`from . import market  # noqa: F401`)
- Create: `server/module/regimes/models/market.py`
- Create: `server/module/regimes/models/_monthly.py`
  - `month_end_closes(series: PitSeries, region: str) -> pd.DataFrame`
  - 열: `ref_month`(Period M), `close`, `close_date`, `available_at`
  - 월말 종가는 그 달 마지막 관측이다.
  - 완료된 달만 포함하고 진행 중인 달은 뺀다. P1a 월간 모델이 공유한다.
  - 완료된 달의 조건은 둘 중 하나다.
    - 다음 달 관측이 있다.
    - 마지막 관측일 ≥ 그 달의 마지막 거래 세션이다. 세션은 `exchange_calendars`(이미 `server/requirements.txt`에 있음)로 정한다. KR은 `XKRX`, US는 `XNYS`이고 `pit.calendar.last_session_of_month(region, month) -> pd.Timestamp`가 돌려준다.
- Test: `server/tests/test_regimes_dm_bear.py`

**Interfaces:**
- Consumes: `registry.register`, `engine.ModelOutput`, `pit`
- Produces: `market.DM_BEAR` 등록. 명세 값은 다음과 같다.
  - `id="dm_bear"`, `version="1"`, `question=MARKET`, `regions=("KR","US")`, `horizon=MARKET`, `cadence=MONTHLY`, `kind=RULE`
  - `name_ko="약세 상태 (과거 24개월 누적수익)"`, `institution="Daniel & Moskowitz (2016, JFE)"`, `year=2016`
  - sources: `SourceRef("Momentum crashes", "https://doi.org/10.1016/j.jfineco.2015.12.002", Evidence.ORIGINAL)`
  - `fidelity=F1`
  - substitutions: `("미국: 원문 CRSP VW 총수익 대신 S&P 500 가격지수(^GSPC)", "한국: KOSPI 가격지수(배당 미포함)")`
  - states: `bear`(약세 → scale `bear`), `normal`(평시 → scale `bull`)
  - score: `ScoreDef("과거 24개월 누적수익", "%", 2, (("기준", 0.0),))`
  - inputs: 지역별 `kospi_daily` / `spx_daily`
  - `rule_ko="판정월 말 종가 기준으로 과거 24개월 누적수익이 0보다 작으면 약세, 아니면 평시"`
  - fidelity_targets: `FidelityTarget("cooper2004_down_months", "Cooper et al. (2004) 표 IV 24개월 규칙, 1929~1995: DOWN 131개월·UP 667개월", "Ken French 시장 수익으로 ±1개월(P0b 뒤); ^GSPC는 정성", "descriptive")`
  - `revised_policy="same"`
- 판정 행:
  - `ref_period`=그 달(`YYYY-MM`)
  - `decision_date`=그 달 마지막 거래일 종가의 `available_at`(KR 같은 날 18:00, US 다음 날 07:00)
  - `score`=24개월 누적수익(%)
  - `vintage_quality="market"`
- 지표 행: `indicator ∈ {"cum_return_24m", "threshold"}`, `mode="realtime"`.

- [ ] **Step 1: 실패하는 테스트** — `server/tests/test_regimes_dm_bear.py`

```python
import pandas as pd

from module.regimes import registry
from module.regimes.engine import ComputeContext
from module.regimes.testing import as_market_series, synthetic_daily_prices


def _run(region="KR", prices=None):
    model = registry.get_model("dm_bear")
    s = as_market_series("kospi_daily" if region == "KR" else "spx_daily",
                         prices if prices is not None else synthetic_daily_prices(), region)
    ctx = ComputeContext(region=region, prior=None, deadline=None, clock=lambda: 0.0)
    return model.compute({s.series_id: s}, ctx)


def test_dm_bear_rule_on_hand_series():
    idx = pd.bdate_range("2000-01-03", "2003-03-31")
    px = pd.Series(100.0, index=idx)
    px.loc["2002-01-01":] = 90.0                  # 2002-01 이후 24개월 전보다 낮다
    tl = _run(prices=px).timeline.set_index("ref_period")
    assert "2001-12" not in tl.index              # 24개월 전(1999-12) 종가가 없어 첫 판정은 2002-01
    assert tl.loc["2002-01", "state"] == "bear" and round(tl.loc["2002-01", "score"], 2) == -10.0


def test_dm_bear_us_decision_is_next_kst_day():
    tl = _run(region="US").timeline
    last_dec = tl[tl["ref_period"] == "2008-10"]["decision_date"].iloc[0]
    assert last_dec == pd.Timestamp("2008-11-01 07:00")   # 2008-10-31(금) 미국 종가 → KST 11-01 07:00


def test_dm_bear_skips_incomplete_month():
    px = synthetic_daily_prices(end="2010-11-26")
    assert _run(prices=px).timeline["ref_period"].iloc[-1] == "2010-10"
```

  - 첫 판정 월 규칙: 24개월 전 월말 종가가 있어야 판정한다. 위 손계산에서 첫 판정은 2002-01(기준 2000-01)이다.
- [ ] **Step 2: 실패 확인 → 구현 → 통과 확인.** Run: `cd server && .venv-test/bin/python -m pytest tests/test_regimes_dm_bear.py -q`.
- [ ] **Step 3: 커밋** — `feat(regimes): 시험 모델 dm_bear — 월말 24개월 누적수익 약세 상태`

### Task 8: 누수 가드 틀 + 등록 관문

**Files:**
- Create: `server/tests/regimes/leakage/regime_guard.py`
- Create: `server/tests/regimes/leakage/regime_guard_cases.py`
- Create: `server/tests/regimes/leakage/test_regimes_leakage.py`
- Create: `server/tests/regimes/leakage/test_regimes_guard_registration.py`
- 디렉토리에는 `__init__.py`를 두지 않는다. 기존 tests처럼 rootdir 방식으로 수집되고, 같은 디렉토리의 helper를 `import regime_guard`로 읽는다. 모든 파일 basename은 레포 전체에서 유일하다.

**Interfaces:**
- Consumes: `registry.all_models()`, `PitSeries.truncate/perturb_after`, `testing`
- Produces:
  - `regime_guard.decision_cuts(timeline: pd.DataFrame, warmup_rows: int) -> list[pd.Timestamp]`
    - 실시간 판정일 가운데 `[warmup_rows // 2, warmup_rows, warmup_rows + 1, n // 3, n // 2, 2n // 3, n - 2]` 위치를 고른다(유일·정렬).
    - 워밍업 안의 절단을 반드시 포함한다(backtest-hygiene `references/guards.md`).
  - `regime_guard.assert_truncation_invariant(model, data: dict[str, PitSeries], region, cuts) -> None`
    - 각 절단 c에서 모든 입력을 `truncate(c)`해 다시 계산한다.
    - `decision_date <= c`인 realtime 행의 `state`는 정확히 같아야 하고 `score`는 rtol·atol 1e-12 안이어야 한다.
    - 같은 범위의 realtime 지표도 비교한다.
  - `regime_guard.assert_perturbation_invariant(model, data, region, cuts, factor=5.0) -> None`
    - 가격 입력은 `log=True`, 금리·지수 수준은 `log=False`로 꼬리를 바꾼다. 꼬리는 뒤집고 부호를 바꾸고 배율을 곱한다.
    - 같은 비교를 한다.
  - `regime_guard_cases.GUARD_CASES: dict[str, GuardCase]`
    - `GuardCase(build_inputs: Callable[[str], dict[str, PitSeries]], regions: tuple[str, ...], warmup_rows: int)`
    - P0 항목은 `"dm_bear"` 하나다(`warmup_rows=24`).
- 가드 범위 메모를 `regime_guard.py` 머리 docstring에 적는다.
  - 순위·부호·argmax 판정은 절단과 교란 둘 다로 시험하고, 여러 절단점을 쓴다.
  - 연표 규칙(`ps_dating` 등)의 사후 소급 행은 가드 대상이 아니다. 실시간 행만 본다.

- [ ] **Step 1: 테스트 작성** — `test_regimes_leakage.py`

```python
import pytest
import regime_guard as g
from regime_guard_cases import GUARD_CASES

from module.regimes import registry
from module.regimes.engine import ComputeContext

CASES = [(m.spec.id, r) for m in registry.all_models() for r in GUARD_CASES[m.spec.id].regions]


def _ctx(region):
    return ComputeContext(region=region, prior=None, deadline=None, clock=lambda: 0.0)


@pytest.mark.parametrize("model_id,region", CASES)
def test_truncation_invariant(model_id, region):
    model, case = registry.get_model(model_id), GUARD_CASES[model_id]
    data = case.build_inputs(region)
    full = model.compute(data, _ctx(region)).timeline
    g.assert_truncation_invariant(model, data, region, g.decision_cuts(full, case.warmup_rows))


@pytest.mark.parametrize("model_id,region", CASES)
def test_perturbation_invariant(model_id, region):
    model, case = registry.get_model(model_id), GUARD_CASES[model_id]
    data = case.build_inputs(region)
    full = model.compute(data, _ctx(region)).timeline
    g.assert_perturbation_invariant(model, data, region, g.decision_cuts(full, case.warmup_rows))
```

`test_regimes_guard_registration.py`:

```python
from regime_guard_cases import GUARD_CASES

from module.regimes import registry


def test_every_registered_model_has_a_guard_case():
    assert set(GUARD_CASES) == set(registry.model_ids())
```

- [ ] **Step 2: 가드가 실제로 잡는지 확인.**
  - 일부러 누수를 만든 가짜 모델로 두 assert가 `AssertionError`를 내는지 본다. 가짜 모델은 전체 표본 평균으로 기준선을 잡는다.
  - 이 확인은 `test_regimes_leakage.py`의 `test_guard_catches_full_sample_threshold`로 남긴다.
  - Run: `cd server && .venv-test/bin/python -m pytest tests/regimes/leakage -q`. Expected: PASS. 누수 가짜 모델 테스트는 `pytest.raises(AssertionError)`로 통과한다.
- [ ] **Step 3: 커밋** — `test(regimes): 누수 가드 틀 — 절단·교란 다중 절단점, 가드 없는 모델 등록 차단`

### Task 9: `regime_lab` 빌더와 CLI 옵션 + 경계 계약 테스트

**Files:**
- Modify: `scripts/build_insights.py`
  - `build_regime_lab()`을 추가한다.
  - `BUILDERS`(L2210~)에 `("regimes/v1/regime_lab.parquet", build_regime_lab, {})`를 넣는다.
  - `_parse_args`(L2272)에 옵션 3개를 더한다.
  - `main`(L2299)에서 옵션을 전달한다.
- Test: `server/tests/test_regimes_builder.py`
- Test: `server/tests/test_regimes_boundary.py`

**Interfaces:**
- Consumes: `engine.run_engine`, `registry.all_models`, `pit.loaders.QdataLoader`, `store.RegimeStore`
- Produces:
  - CLI 옵션 세 개:
    - `--regime-mode {incremental,rebuild,skip}`(기본 incremental)
    - `--regime-budget-seconds INT`(기본 240)
    - `--regime-reason STR`(기본 None)
  - `main`은 빌더 루프 전에 모듈 전역 `_REGIME_OPTIONS = RunOptions(mode, budget_s, reason, now=None, host=socket.gethostname(), commit=_git_head())`를 설정한다.
    - `_git_head()`는 레포 루트에서 `git rev-parse HEAD`를 실행하고, 실패하면 None이다.
  - `build_regime_lab() -> pd.DataFrame | None`
    - skip이면 엔진만 호출하고 None을 돌려준다. 상태는 기존 규칙대로 `preserved`가 된다.
    - 그 밖에는 UnitResult 행에 `as_of` 열을 붙여 돌려준다.
      - `as_of` = 일간 명세 단위 가운데 `ok`인 것들의 `last_ref_period` 최솟값.
      - 일간 단위가 없으면 모든 `ok` 단위의 최댓값, 그것도 없으면 None.
    - 근거: Data Trust의 세션 경과 판정에 월간 입력의 기준월을 쓰면 상시 경고가 된다. 월간 입력의 기준월은 `run.json`·API가 단위별로 보인다.
    - 설계 §8.6 as_of 문구에서 이렇게 좁혔다는 사실을 docstring에 적는다.
  - rebuild에서 대기 단위가 없어 엔진이 `[]`를 돌려주면, 이전 `run.json`의 단위 기록으로 같은 모양의 DataFrame을 만들어 돌려준다.
    - 상태 `ok`와 `as_of`가 유지된다.
    - 토요일 회차가 Data Trust에 "이전 파일 보존" 경고를 남기지 않게 하기 위해서다.
    - 테스트: `test_build_regime_lab_rebuild_without_pending_keeps_status`.

- [ ] **Step 1: 실패하는 테스트** — `server/tests/test_regimes_builder.py`

```python
# bi import는 기존 server/tests/test_build_insights_cli.py와 같은 방식을 그대로 쓴다.
from module.regimes.engine import UnitResult


def _unit(model_id, cadence, last_ref):
    return UnitResult(model_id=model_id, region="KR", model_version="1", cadence=cadence, status="ok",
                      message=None, last_decision_date=last_ref, last_ref_period=last_ref,
                      history_changed_rows=0, inputs_as_of={})


def test_regime_lab_is_a_builder_choice():
    assert "regime_lab" in [bi._builder_name(p) for p, _, _ in bi.BUILDERS]


def test_regime_cli_defaults_and_overrides():
    a = bi._parse_args(["--only", "regime_lab"])
    assert (a.regime_mode, a.regime_budget_seconds, a.regime_reason) == ("incremental", 240, None)
    a = bi._parse_args(["--only", "regime_lab", "--regime-mode", "rebuild", "--regime-budget-seconds", "3600"])
    assert (a.regime_mode, a.regime_budget_seconds) == ("rebuild", 3600)


def test_build_regime_lab_passes_options_and_sets_as_of(monkeypatch):
    seen = {}

    def fake_run(models, loader, store, options, **_):
        seen["options"] = options
        return [_unit("dm_bear", "monthly", "2026-10"), _unit("x_daily", "daily", "2026-11-27")]

    monkeypatch.setattr(bi, "_regime_run_engine", fake_run)
    monkeypatch.setattr(bi, "_REGIME_OPTIONS", bi._regime_options("incremental", 240, None))
    df = bi.build_regime_lab()
    assert seen["options"].mode == "incremental"
    assert set(df["as_of"]) == {"2026-11-27"}
```

  - 구현이 노출하는 helper 두 개:
    - `_regime_run_engine = engine.run_engine`: 모듈 수준 별칭이고, 테스트가 바꿔 끼운다.
    - `_regime_options(mode: str, budget_s: int, reason: str | None) -> RunOptions`
  - 추가 테스트:
    - `test_build_regime_lab_skip_returns_none`
    - `test_main_records_regime_lab_status_row`: 기존 `test_build_insights_cli.py` 패턴을 따른다. `bi._write_status`를 가로채 `dataset="regime_lab"`·`status="ok"`를 본다.

`server/tests/test_regimes_boundary.py` (ADR-0040 계약):

```python
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]


def test_briefing_and_external_paths_do_not_read_regime_lab():
    for rel in ("scripts/send_briefing.py",):
        body = (ROOT / rel).read_text(encoding="utf-8")
        assert "module.regimes" not in body and "regimes/v1" not in body
```

- [ ] **Step 2: 실패 확인 → 구현 → 통과 확인.**
  - Run: `cd server && .venv-test/bin/python -m pytest tests/test_regimes_builder.py tests/test_regimes_boundary.py tests/test_build_insights_cli.py -q`
  - Expected: PASS.
- [ ] **Step 3: 로컬 엔드투엔드 1회.**
  - 레이크가 있는 맥북에서, 빌드 산출물은 임시 경로에 쓴다.

```bash
APP_DATA=/tmp/regime-p0-check QDATA_LAKE=~/Quant/data-lake server/.venv-test/bin/python scripts/build_insights.py --only regime_lab --regime-mode rebuild --regime-budget-seconds 600
APP_DATA=/tmp/regime-p0-check QDATA_LAKE=~/Quant/data-lake server/.venv-test/bin/python scripts/build_insights.py --only regime_lab
```

  - Expected:
    - 첫 실행에서 `dm_bear/KR`가 `ok`이고, `dm_bear/US`는 `^GSPC`가 없으면 `input_missing`이다.
    - 둘째 실행은 증분 `ok`이고 원장 1개가 생긴다.
    - `/tmp/regime-p0-check/regimes/v1/run.json`을 열어 버전·커밋·호스트를 확인한다.
  - dm_bear 하나라 무거운 계산이 아니다. 맥북 실행이 허용되는 범위다.
- [ ] **Step 4: 전체 테스트·pre-commit.**
  - Run: `cd server && .venv-test/bin/python -m pytest tests/ -q && cd .. && pre-commit run --all-files`
  - Expected: 전부 통과.
- [ ] **Step 5: 커밋** — `feat(batch): regime_lab 빌더 — 증분·재구축·skip 모드와 예산 옵션`
- [ ] **Step 6: PR** (사용자가 push·PR을 요청했을 때만). 본문에 이 계획 경로와 Part B 순서 제약을 적는다.

## Part B — quant-data (`feat/regime-lab-pipeline`, Part A 병합 뒤)

### Task 10: 토요일 `regime_rebuild` 모드

**Files:**
- Modify: `scripts/server/run_pipeline.sh`
  - 모드 선택 블록(37~53행)
  - 모드 검사 `case`(49~52행)
  - `OK=1`(약 124행) 뒤에 새 단계 `# 2b-2) regime_rebuild`
- Modify: `tests/test_pipeline_contract.py`
  - `test_pipeline_mode_rejects_unknown_override`(175~179행): 문자열을 갱신한다.
  - 새 테스트를 추가한다.

**Interfaces:**
- Produces:
  - `QDATA_PIPELINE_MODE`가 비어 있고 `TZ=Asia/Seoul date +%u`가 `6`(토요일)이면 `PIPELINE_MODE=regime_rebuild`다. 그 밖에는 기존 시각 규칙이다.
  - `case`는 `us_morning|full|krx_close|regime_rebuild) ;;`이고, 오류 문구는 `QDATA_PIPELINE_MODE must be us_morning, full, krx_close or regime_rebuild`다.
  - `2b-2` 블록은 `krx_close` 블록과 같은 모양으로 회차를 일찍 끝낸다. 본문은 다음과 같다.

```bash
  # 2b-2) 토요일 국면 모델 재구축 회차 — 수집·발행 없이 재구축 대기 모델만 처리하고 끝낸다
  # (Insight-Invest 설계 2026-11-27 §8.8, 사용자 결정 2026-11-30). 상한 3600초, 마무리 몫 REGIME_RESERVE 제외.
  REGIME_RESERVE=120
  if [ "$PIPELINE_MODE" = "regime_rebuild" ]; then
    if [ "$RESTORE_LAKE" -eq 1 ]; then
      echo "[warn] 레이크 raw 가 비어 있음 — regime_rebuild 는 빈 레이크에서 돌지 않는다"; OK=0
    else
      REBUILD_LEFT=$(( RUN_START + RUN_LIMIT - REGIME_RESERVE - $(date +%s) ))
      [ "$REBUILD_LEFT" -gt 3600 ] && REBUILD_LEFT=3600
      QDATA_LAKE=/data/lake timeout "$(( REBUILD_LEFT + 60 ))s" $BASE/ii-venv/bin/python \
        $BASE/Insight-Invest/scripts/build_insights.py --only regime_lab \
        --regime-mode rebuild --regime-budget-seconds "$REBUILD_LEFT" \
        || { echo "[warn] regime_lab 재구축 실패"; OK=0; }
    fi
    printf '===== pipeline done %s mode=%s OK=%s\n' "$(date '+%F %T')" "$PIPELINE_MODE" "$OK"
    [ "$OK" -eq 1 ] || exit 1
    exit 0
  fi
```

- [ ] **Step 1: 실패하는 테스트** — `tests/test_pipeline_contract.py`
  - 기존 `_mode_block` harness를 재사용한다. 요일과 시각을 따로 흉내 낸다.

```python
@pytest.mark.parametrize("dow,hour,mode", [("6", "10", "regime_rebuild"), ("5", "10", "us_morning"),
                                           ("6", "21", "regime_rebuild"), ("1", "21", "full")])
def test_saturday_selects_regime_rebuild(dow, hour, mode):
    harness = ('date() { case "$*" in *%u*) echo "$FAKE_DOW";; *) echo "$FAKE_HOUR";; esac; }\n'
               + _mode_block(SCRIPT.read_text()))
    env = {k: v for k, v in os.environ.items() if k != "QDATA_PIPELINE_MODE"}
    r = subprocess.run(["bash", "-c", harness], env={**env, "FAKE_DOW": dow, "FAKE_HOUR": hour},
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == mode


def test_regime_rebuild_block_ends_early_and_skips_collection():
    body = SCRIPT.read_text()
    block = body[body.index("  # 2b-2)"):body.index("  # 2c)")]
    assert "--only regime_lab" in block and "--regime-mode rebuild" in block
    assert "exit 0" in block and "qdata update" not in block and "qdata sync" not in block
    assert body.index("  # 2b-1)") < body.index("  # 2b-2)") < body.index("  # 2c)")
```

  - 기존 `test_pipeline_mode_is_selected_by_kst_hour`는 가짜 `date`가 `%u`에도 시각 문자열을 돌려주므로 요일이 `6`이 되지 않아 그대로 통과해야 한다. 바꾸지 않는다.
  - `test_pipeline_mode_override_accepts_krx_close_and_rejects_unknown`의 파라미터에 `("regime_rebuild", 0)`를 더한다.
- [ ] **Step 2: 실패 확인 → 구현 → 통과 확인.** Run: `uv run pytest tests/test_pipeline_contract.py tests/test_pipeline_ipo_stage.py -q && make lint`.
- [ ] **Step 3: 커밋** — `feat(pipeline): 토요일 regime_rebuild 모드 — 국면 모델 재구축만 하고 종료`

### Task 11: full 회차 맨 끝 `6c-regime` 증분

**Files:**
- Modify: `scripts/server/run_pipeline.sh`. 6b-fwd 블록(612행~) 끝과 `# 6b) KRX 밀린 거래일` 사이에 넣는다.
- Modify: `tests/test_pipeline_contract.py`

**Interfaces:**
- Produces:

```bash
  # 6c-regime) 국면 모델 랩 야간 증분 (Insight-Invest 설계 §8.8). 전향 기록(6b-fwd) 뒤 회차 맨 끝 — 다른 전략의
  # 정시 기록을 먼저 지킨다. 4분 상한, 마무리 몫 REGIME_RESERVE(120초) 제외. 60초 미만이면 계산 없이 상태만 남긴다.
  if [ "$PIPELINE_MODE" = "full" ]; then
    REGIME_LEFT=$(( RUN_START + RUN_LIMIT - REGIME_RESERVE - $(date +%s) ))
    [ "$REGIME_LEFT" -gt 240 ] && REGIME_LEFT=240
    if [ "$REGIME_LEFT" -lt 60 ]; then
      QDATA_LAKE=/data/lake $IIPY $BASE/Insight-Invest/scripts/build_insights.py --only regime_lab \
        --regime-mode skip --regime-reason time_budget || echo "[warn] regime_lab skip 상태 기록 실패"
    else
      QDATA_LAKE=/data/lake timeout "$(( REGIME_LEFT + 30 ))s" $IIPY \
        $BASE/Insight-Invest/scripts/build_insights.py --only regime_lab \
        --regime-mode incremental --regime-budget-seconds "$REGIME_LEFT" \
        || { echo "[warn] regime_lab 증분 실패"; OK=0; }
    fi
  fi
```

  - `REGIME_RESERVE=120`은 Task 10 블록에서 이미 정의했다. 한 곳에서만 정의한다(2b-2 블록 위).

- [ ] **Step 1: 실패하는 테스트**

```python
def test_regime_lab_runs_last_in_full_mode_with_budget():
    body = SCRIPT.read_text()
    fwd, regime, krx = body.index("  # 6b-fwd)"), body.index("  # 6c-regime)"), body.index("  # 6b) KRX 밀린 거래일")
    assert fwd < regime < krx
    block = body[regime:krx]
    assert '[ "$REGIME_LEFT" -gt 240 ] && REGIME_LEFT=240' in block
    assert "--regime-mode incremental" in block and "--regime-mode skip --regime-reason time_budget" in block
    assert body.count("--only regime_lab") == 3   # 2b-2 재구축 1 + 6c 증분 1 + 6c skip 1
```

- [ ] **Step 2: 실패 확인 → 구현 → 통과 확인.** Run: `uv run pytest tests/test_pipeline_contract.py -q && make lint`.
- [ ] **Step 3: 커밋** — `feat(pipeline): full 회차 맨 끝 regime_lab 증분 — 4분 상한·시간 부족 시 상태만 기록`
- [ ] **Step 4: PR** (사용자 요청 시). 본문 첫 줄에 "Insight-Invest feat/regime-lab-p0 병합 뒤에 병합"을 적는다.

### Task 12: 운영 연결 — 토요일 일정·IAM 확인·문서 (사용자 확인 필요)

**Files:**
- Create: quant-data `docs/requests/2026-11-30-regime-rebuild-schedule.md` (운영 요청)
- Modify: Insight-Invest `README.md`. EC2 일정 표(56~72행)와 92~93행의 "EventBridge Scheduler 2개" 문구를 현재 일정과 토요일 2개로 고친다.

**Interfaces:**
- Produces: AWS 일정 2개. **콘솔·CLI 변경이라 사용자가 이 Task를 명시적으로 승인한 뒤에만 실행한다.**

- [ ] **Step 1: 운영 요청 문서 작성.**
  - `# 운영 요청: 토요일 국면 모델 재구축 회차 (EventBridge Scheduler)` 형식이다.
  - `- 요청 대상: EC2 qdata-collector`, `- 관련: Insight-Invest 설계 §8.8·§14, 이 계획 Task 10~11`
  - 일정 두 개를 적는다. 타깃(Arn·RoleArn·Input)은 기존 일정에서 복사한다.
    - `qdata-collector-start-sat-regime`: `cron(0 10 ? * SAT *)`, 타깃은 `qdata-collector-start`에서 복사.
    - `qdata-collector-failsafe-stop-sat-regime`: `cron(40 11 ? * SAT *)`, 타깃은 `qdata-collector-failsafe-stop`에서 복사.
    - 둘 다 `--schedule-expression-timezone Asia/Seoul --flexible-time-window Mode=OFF`.
  - 생성 명령:

```bash
aws scheduler get-schedule --name qdata-collector-start --query Target > /tmp/start-target.json
aws scheduler create-schedule --name qdata-collector-start-sat-regime \
  --schedule-expression 'cron(0 10 ? * SAT *)' --schedule-expression-timezone Asia/Seoul \
  --flexible-time-window Mode=OFF --target file:///tmp/start-target.json
aws scheduler get-schedule --name qdata-collector-failsafe-stop --query Target > /tmp/stop-target.json
aws scheduler create-schedule --name qdata-collector-failsafe-stop-sat-regime \
  --schedule-expression 'cron(40 11 ? * SAT *)' --schedule-expression-timezone Asia/Seoul \
  --flexible-time-window Mode=OFF --target file:///tmp/stop-target.json
```

  - 수동 재구축 절차(첫 전체 구축을 일주일 기다리기 어려울 때)도 적는다.
    1. 평일 회차가 없는 시각에 `/data/NOAUTO`를 만든다.
    2. 인스턴스를 기동해 SSH로 접속한다.
    3. `QDATA_LAKE=/data/lake /opt/qdata/ii-venv/bin/python /opt/qdata/Insight-Invest/scripts/build_insights.py --only regime_lab --regime-mode rebuild --regime-budget-seconds 3600`을 실행한다.
    4. `/data/NOAUTO`를 지우고 종료한다.
  - 수동 절차도 실행 전에 사용자 확인이 필요하다고 적는다.
- [ ] **Step 2: IAM 쓰기 권한 확인(읽기 전용 시뮬레이션).**

```bash
PROFILE_ARN=$(aws ec2 describe-instances --instance-ids i-09340ef564f41eb42 --query 'Reservations[0].Instances[0].IamInstanceProfile.Arn' --output text)
ROLE=$(aws iam get-instance-profile --instance-profile-name "${PROFILE_ARN##*/}" --query 'InstanceProfile.Roles[0].Arn' --output text)
aws iam simulate-principal-policy --policy-source-arn "$ROLE" --action-names s3:PutObject \
  --resource-arns arn:aws:s3:::insight-invest-datalake/app/regimes/v1/run.json --query 'EvaluationResults[0].EvalDecision'
```

  - Expected: `"allowed"`.
  - `implicitDeny`면 운영 요청 문서에 필요한 문장을 적고 사용자에게 넘긴다. 문장은 `s3:PutObject` on `arn:aws:s3:::insight-invest-datalake/app/regimes/*`다.
- [ ] **Step 3: 사용자 승인 뒤 일정 생성**(Step 1 명령). 생성 결과(ARN)를 운영 요청 문서에 남긴다.
- [ ] **Step 4: 운영 확인.**
  - 병합 뒤 첫 평일 full 회차 로그에 다음이 보여야 한다.
    - `regime_lab → …/regimes/v1/regime_lab.parquet`
    - `6c-regime` 출력
    - `pipeline done … OK=1`
  - 첫 토요일 로그에 `mode=regime_rebuild`와 `dm_bear` 단위 `ok`(US는 P0a 뒤)가 보여야 한다.
  - 회차 시간 사용량(시작·종료 시각)을 기록한다.
- [ ] **Step 5: 커밋**
  - quant-data: `docs: 토요일 국면 재구축 일정 운영 요청`
  - Insight-Invest: `docs(readme): EC2 일정 표 갱신(토요일 재구축 포함)`
