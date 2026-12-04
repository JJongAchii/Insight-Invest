# 국면 판단 모델 랩 설계 (Regime Lab)

- 작성일: 2026-11-27 (3차 조사 반영 2026-11-30)
- 상태: 초안 — 사용자 승인 대기 (승인 전 구현 없음)
- 근거 조사: `reports/기관 및 학계 국면 판단 모델.md` (1차, 2026-11-27),
  `reports/국면 판단 모델 공백 보완.md` (보완 조사 — 결과에 따라 §7 카탈로그 갱신),
  `research_notes/국면 판단 모델 공백 보완/` (노트 6개: `academic_and_realtime_gaps.md`, `jpmorgan.md`,
  `other_sellside_banks.md`, `buyside_index_providers.md`, `official_indicators.md`, `korea_market_evidence.md`)
  `reports/국면 판단 모델 허가 범위 보완.md` (3차, 2026-11-28 — 1~3차 통합본, 허가 범위 안에서 실제 브라우저로 원문 확인,
  국내 학술지·국내 연구 보고서 제외), `research_notes/국면 판단 모델 허가 범위 보완/` (노트 6개: `jpmorgan_public_sites.md`,
  `goldman_sachs.md`, `citi_morganstanley_statestreet.md`, `blackrock_fidelity_apollo.md`, `public_institutions_browser.md`;
  2026-11-30 추가: `jpm_macro_quant_2020_conference.md` — 사용자가 제공한 J.P. Morgan 2020 컨퍼런스 요약, QMI 없음)
- 선행: ADR-0013(시장·리서치 우선 내비게이션), ADR-0014(ECOS 관측 신선도), ADR-0015(놓친 갱신 표시),
  `2026-08-20-return-valuation-integrity-design.md`(앱 평면·누수 원칙)
- 범위: Insight-Invest(엔진·API·화면) + quant-data(새 시리즈·빈티지 수집, 별도 PR)

## 1. 무엇을, 왜

사용자 요청(2026-11-27): "각 국면 판단 모델들을 직접 구현해서 insight-invest에서 각 국면 판단
모델별로 그 때의 국면도 파악하고 관련한 여러 지표들도 보여주고 결과들도 보여주고 종합해서 좀
보고 싶은데 최적으로 설계해봐봐."

이 설계가 이해한 요청은 네 가지다.

1. **그 때의 국면**: 조사로 원문이 확인된 기관·학계 모델을 원문 규칙대로 구현하고, 모델마다 과거
   각 시점에 그 모델이 어떤 국면을 말했는지 보여준다.
2. **관련 지표**: 판정에 쓰인 입력과 변환값, 임계선을 모델마다 보여준다.
3. **결과**: 모델이 과거에 얼마나 맞았고 얼마나 늦었는지, 그 국면 뒤에 자산이 어떻게 움직였는지를
   같은 잣대로 측정해 보여준다.
4. **종합**: 여러 모델이 지금(그리고 과거 어느 날) 무엇을 말하는지 한 화면에서 비교한다.

사용자는 한국·미국 시장을 함께 보는 단일 사용자(퀀트 실무자) 본인이다. 왜 원하는지는 직접 말하지
않았으므로 아래는 이 설계의 추론이다: 현재 화면의 자체 모델 하나(성장×물가 4국면)로는 국면을
판단하기에 부족하고, 출처가 분명한 여러 모델을 같은 조건에서 비교해 어느 모델을 얼마나 믿을지 알고
싶다.

조사에서 가져온 네 가지 사실이 설계 전체를 규정한다.

- **실시간 식별은 늦다.** 오경보 없는 규칙은 미국 경기 정점을 4~7.5개월 뒤에 확인하고, NBER 발표는
  정점 평균 6.7개월 뒤, 한국 기준순환일은 19~55개월 뒤에 나온다.
- **사후 이력은 당시 판정과 다르다.** 한국 OECD CLI의 최초 발표치와 최신치가 같은 사분면인 달은
  55%뿐이었다(조사진 계산). 지금 화면의 `/regime/phase`도 "역사 국면은 최신 빈티지 재구성"이라고
  경고한다.
- **선행 신호는 함께 틀릴 수 있다.** 2022~2024년 수익률곡선 probit, Conference Board LEI, Sahm rule이
  모두 침체를 가리켰지만 침체는 없었고 동행형 모델만 침묵했다. Conference Board 3Ds 규칙은 2025년에 다시
  발동했지만(2025-06-20 공표에서 5월 자료로 처음, 개정 뒤 기준 4~8월 자료) NBER 침체는 없었다.
- **비용 차감 뒤 남는 효익은 수익이 아니라 위험 축소다.**

그래서 이 기능의 가치는 "맞히는 모델 하나"가 아니라 **각 모델이 그때 무엇을 말했는지, 얼마나 믿을 만
했는지를 정직하게 보여주는 것**이다. 정직함이 깨지는 지점(사후 이력을 당시 판정처럼 보이게 하기)을
막는 것이 설계의 첫 번째 제약이다.

## 2. 목표 · 비목표 · 반목표

### 목표

- **G1 원형 충실**: 각 모델을 원문의 입력·규칙대로 구현하고, 공표된 수치를 재현해 구현이 맞음을
  확인한다(§10.1). 유료 입력의 대체, 한국 적용은 모델마다 표시한다.
- **G2 그 때의 국면**: 모든 모델의 이력을 "그 날짜에 실제로 알 수 있었던 데이터"로 다시 판정한
  **실시간 이력**으로 보여주고, 최신 데이터로 다시 그린 **사후 이력**을 나란히 둔다.
- **G3 지표**: 판정에 쓰인 입력·변환값·임계선을 모델마다 보여준다.
- **G4 결과**: 모든 모델을 같은 평가 규약(§8.4)으로 측정한다 — 국면 통계, 국면별 이후 수익률,
  경기 전환점·약세장 포착과 오경보·지연, 단순 규칙 검증, 실시간·사후 차이, 재현 검증.
- **G5 종합**: 질문별로 지금 몇 개 모델이 어떤 국면을 말하는지, 과거 어느 날짜에 무엇을 말했는지
  (시간 여행), 모델 간 일치·불일치를 보여준다.
- **G6 자동 갱신**: 기존 EC2 야간 파이프라인에서 증분 갱신하고, 신선도를 Data Trust에 등록한다.

### 비목표

- 매매 신호, 자동 리밸런싱, 주문 연결. §8.4의 단순 규칙은 모델 성적을 재는 측정 도구다.
- ai-company 브리핑·뉴스레터·영상 등 외부 경로로의 반출(메모 `analyst-brief-public-paths`).
- 전용 데이터 모델(J.P. Morgan QMI, BofA Bull & Bear 등)을 추정해 흉내 내기.
- 한국 데이터로 임계값을 다시 추정하는 튜닝. 필요하면 quant-lab의 PREREG 연구로 따로 한다.
- 새 국면 모델의 연구·개발. 예외는 질문별 확산지수(§8.5 S5)이며 그것도 같은 평가를 받는다.
- 기관 하우스 뷰(전망·서술형 침체 확률 등)의 수집·표시. 그것은 별도로 설계 중인 기관 리서치 탭의
  영역이고, 이 기능은 규칙이 공개된 계산 모델만 다룬다. 두 기능이 같은 기관을 다룰 때는 모델 상세에서
  해당 탭으로 링크만 건다.

### 반목표 (기술적으로 돌아가도 실패인 것)

- 사후(smoothed, 최신 빈티지) 국면을 당시 판정처럼 보이게 하는 것.
- 서로 다른 질문의 모델을 평균한 단일 점수가 검증 없이 정답처럼 보이는 것.
- 누수 감사 없이 성과 수치를 띄우는 것. 비용·지연·표본 수 없이 수익률을 보여주는 것.
- 낡은 데이터가 최신처럼 보이는 것. 빈 값을 0으로 채우는 것.
- 모델 수십 개가 나열만 된, 읽을 수 없는 화면.
- "매수·회피" 같은 권고 문구(기존 문구 규약: "'피하라'도 추천이다").

## 3. 지금 있는 것

### 3.1 화면과 서버

- `/regime` "경제 · 매크로": `?section=indicators|phase`(기본 indicators, ADR-0013),
  `?country=us|kr`. 경기 국면 · 위험 탭에 PhaseQuadrant(2×2), RiskGauge(반원 SVG), PhaseTimeline(최근
  60개월 띠 + CLI·CPI 선), 지연 로딩되는 PhasePerformance.
- `server/module/regime.py`
  - `phase_history()`: OECD CLI(US) 3개월 변화 × CPI YoY 3개월 변화의 부호로 4국면(Goldilocks,
    Reflation, Stagflation, Deflation), 두 입력 모두 1개월 발표시차, 1998-01~, 최신 빈티지.
  - `risk_gauge()`: 10Y−2Y, HYG−IEF 126일 상대수익, VIX, 실업률 12개월 저점 대비 상승폭의 **전체
    이력 백분위** 동일가중. 현재값에는 문제가 없지만 이 방식으로 과거 값을 그리면 미래가 섞인다.
  - `kr_macro()`: ECOS·OECD 시계열.
- `phase_history()`의 소비자: overview `_phase_evidence`, attention(Stagflation·Deflation → high),
  backtest analytics `phase_monthly_means`(PhaseCrisisCard), `send_briefing._section_macro`,
  `build_insights.build_regime_asset_perf`. **이 계약은 유지해야 한다.**
- `regime_asset_perf`: 국면이 그 달 중순에 공표되는데 그 달 전체 수익을 그 국면에 귀속하고, `as_of`가
  데이터일이 아니라 빌드일이다(기존 결함 — §11 P1에서 고친다).

### 3.2 배치·배포

- 배치는 EC2 `qdata-collector`(t4g.large ARM, 8GB)가 평일 09:00 `us_morning`, 15:40 `krx_close`,
  21:00 `full` 회차로 돌고, 회차당 90분 한도를 모든 작업이 공유한다. Insight 산출물은
  `scripts/build_insights.py --only …`가 만들고 S3 `app/`에 직접 쓴다. 빌더 실패는 빌더 단위로
  격리되고 `data_status` 사이드카가 기록된다. 호출 순서는 quant-data `run_pipeline.sh`와
  `tests/test_pipeline_contract.py`가 정한다.
- API Lambda는 2GB/120s이고, 브라우저는 Vercel 프록시(`maxDuration = 60`)를 거친다. API는 `app/*`를
  읽기만 하고 `app/insight/*`에 쓸 권한이 없다.
- `deploy.yml`은 main push 때 이미지를 배포하고 테스트는 돌리지 않는다. 테스트는 PR의 `test.yml`.
  `scripts/**`는 다음 EC2 회차의 `git pull`로 반영된다.

### 3.3 데이터 (quant-data origin/main, 2026-11-23 기준)

- FRED 14개 시리즈(VIXCLS, VXVCLS, T10Y2Y, T10Y3M, BAMLH0A0HYM2, DTWEXBGS, USRECD, UNRATE, PAYEMS,
  FEDFUNDS, CPIAUCSL, DGS1·5·10). **clean은 최신 확정값 뷰이며 point-in-time 빈티지 API가 없다**
  (quant-data ADR-0021). HY OAS는 ICE 라이선스 제한으로 최근 약 3년만 있다.
- OECD CLI는 `OECD_CLI_COUNTRIES = ["USA"]`만 수집하고, 다운로드일별 빈티지를
  `raw/oecd_cli/{country}/{asof}.parquet`에 보존한다.
- ECOS 7개(국고채 1·3·5·10년, 기준금리, 원/달러, CPI), 2000년부터.

### 3.4 레이크 커버리지와 이전 작업 (2026-11-27 조사)

- **빈티지가 사실상 없다.** FRED·ECOS·OECD 모두 다운로드일마다 전체 시계열을 raw에 저장하지만 그
  저장은 2026-07에 시작됐다. ALFRED 수집기, OECD 개정 이력 수집기, as-of 조회 API는 없다. 2026-07 이전
  구간의 실시간 재현은 새 수집(§8.2) 없이는 불가능하다.
- **미국 침체·스트레스 입력 대부분이 없다**: SAHMREALTIME, RECPROUSM156N, JHGDPBRINDX, CFNAI 계열,
  NFCI·ANFCI, STLFSI4, GS10·TB3MS(월평균), DGS2, DTB3, IURSA·ICSA, INDPRO, W875RX1, 실질 소매판매,
  근원 CPI, T10YIE, 유가. T10Y3M·DGS10·DTWEXBGS는 2006년부터.
- **신용 스프레드 장기 이력이 없다**: ICE OAS 두 시리즈는 약 3년. 대체는 HYG−IEF ETF 대용(hdrl-aa
  ADR-0007 선례) 또는 Moody's Baa 기반 FRED 시리즈.
- **한국 매크로 대부분이 없다**: 경기종합지수(901Y067), 경제심리지수, 뉴스심리지수, CD 91일, 통안채,
  회사채 AA-·BBB-, 수출. 공식 기준순환일도 레이크에 없다.
- **OECD CLI 한국 값이 멈춰 있다.** KOR은 manifest에 없어 2026-07-19 스냅샷 한 개(2026-06 자료까지)뿐인데
  현행 `/regime/kr`이 이 값을 최신처럼 보여준다(기존 결함 — P0에서 고친다). CHN·G20 집계는 없다.
- **KRX**: KOSPI(1001)·KOSPI200(1028) 일간 1990-01부터, 업종 지수 1990·2001·2008·2010년부터. 모든 지수가
  가격지수이고, `launch_date` 이전 구간은 나중에 정한 규칙으로 계산한 소급값이다(look-ahead — 지수
  마스터의 `launch_date`로 자른다). VKOSPI 없음. 채권 총수익은 채권 ETF 기초지수(2012~)로만 얻는다.
- **미국 주가**: Massive SPY 등 2003-09부터, yfinance 2006년부터. 그 이전 미국 시장 수익률은 새 원천이
  필요하다(§8.2).
- **이전 국면 작업**: 현행 Insight regime v2(§3.1); hdrl-aa의 Kritzman–Li turbulence 구현(평균·공분산을
  t−1까지만 추정, 인과 테스트 포함 — `hdrl-aa/docs/adr/0010-turbulence-index-feature.md`); hotrank의 이동평균
  추세 게이트(기각, `hotrank/docs/experiments/0014-regime-gate.md`); quant-lab `qlab.guards`의 절단·교란·
  as-of 가드(순위·부호 기반 라벨은 여러 절단점에서 시험해야 한다는 주의 포함). 회사 협업 레포의 관련
  작업은 영역 분리 원칙에 따라 이 설계에 코드·결과를 가져오지 않는다.

### 3.5 화면 기반

- Next 16.3.3, React 19.2.8, Recharts 3.10.1. 모든 페이지가 클라이언트 컴포넌트이고 데이터는 RTK
  Query 한 슬라이스로 `/api/backend/`를 부른다. 기존 regime 엔드포인트 일부는 타입이 없다.
- 모바일 하단 내비는 5칸 고정이고 스모크 테스트가 라벨을 고정한다 → **새 화면은 모두 `/regime`
  아래**에 둔다. `isActiveRoute`가 접두어로 맞추므로 `/regime/models/...`도 같은 메뉴로 강조된다.
- `TimeSeriesChart`는 범주형 x축이고 음영 투명도가 0.08로 고정이며 계단선·면적·이중 축·공유 툴팁이
  없다. 차트 색은 6개이고 다크 모드에서 두 개가 gains·losses와 같다.
- 재사용할 것: `PageHeader`, `Card`, `StatTile`+`.metric-strip`, 로딩·오류·빈 상태 3종, `.segmented-control`
  ·`.filter-chip`(aria-pressed), `InfoTip`+`INDICATOR_HELP`, 백테스트 상세의 `CaseSection`·앵커 목차·
  `renderAnalyticsGroup`, MacroChart의 음영 구간 빌더, data-trust의 `DatasetRow`, MarketReadout의 일치
  배지와 MarketOverview의 엇갈림 블록, tanstack 표 패턴.
- 스모크 테스트는 모든 `/api/backend/**`를 픽스처로 가로채고 모르는 경로에 `{}`를 준다 → 새 화면은
  `{}`에도 깨지지 않아야 한다. 390·320px에서 가로 스크롤 금지.
- 문구 규약: 관찰형 한국어, 기준일·단위·표본·빈티지 표시, 색만으로 상태 구분 금지, 판단 라벨 금지.

## 4. 제약

1. 데이터는 qdata API로만 읽는다. 새 시리즈·빈티지는 quant-data에 먼저 넣는다(별도 PR, §8.2).
2. 무거운 계산은 요청 경로에 두지 않는다. EC2 배치 산출물을 API가 읽는다.
3. EC2 야간 회차 90분을 다른 작업과 공유한다. 국면 엔진은 야간에 증분만 돌고(4분 상한), 재구축은 토요일
   재구축 회차에서 체크포인트로 나눠 진행한다(§8.3·§8.8).
4. 워크스페이스 규칙: 맥북에서 무거운 백테스트를 돌리지 않고, 정기 배치는 EC2에 둔다. 국면 엔진은
   EC2 배치다. 튜닝·민감도 스윕 같은 탐색 연구는 이 범위 밖(quant-lab, worker).
5. backtest-hygiene: 발표 시차, 빈티지, filtered 추론, 실행 지연, 비용. 누수 가드 테스트는 기능과 같은
   커밋에 들어간다.
6. 기존 `/regime/*` 응답과 `phase_history()` 계약, `?section=phase`·`?country=kr` 딥링크, 스모크
   테스트가 고정한 문자열을 깨지 않는다(바꿀 때는 테스트를 함께 고친다).
7. 라이선스: HY OAS 장기 이력 없음, Conference Board LEI·ISM PMI는 유료 → 공개 데이터로 대체하고
   충실도 F3으로 표시한다.
8. 출력은 Insight-Invest 단일 사용자 앱 안에만 둔다.
9. 배치 의존성은 EC2(ARM64)에서 휠로 설치되는 것만 쓴다. API 이미지에는 새 계산 의존성을 넣지 않는다.

## 5. 접근안

| | A. 시점 재현 엔진을 Insight 배치에 (선택) | B. quant-lab 전략 라인 + Insight는 표시만 | C. 요청 시 계산 (현행 확장) |
|---|---|---|---|
| 구성 | `server/module/regimes/` 패키지 + `build_insights.py`의 `regime_lab` 빌더 하나 + `app/regimes/v1/` 산출물 + 읽기 전용 `/regimes` 라우터 + `/regime` 화면 확장 | 모델마다 quant-lab 라인(PREREG·원장), frozen-commit 기록기가 S3에 기록, Insight가 읽음 | `module/regime.py`에 모델을 추가하고 5분 캐시로 요청 때 계산 |
| 장점 | 기존 배치·Data Trust·배포·문구 규약을 그대로 쓴다. 과거 이력과 매일의 판정이 **같은 코드 경로**다. API는 가볍다 | 감사·원장 체계를 그대로 쓴다 | 가장 단순하다 |
| 단점 | quant-data에 빈티지 수집이 먼저 필요하다. EC2 예산을 관리해야 한다 | 새 전략 연구가 아니라 공표 모델 재현이라 모델마다 PREREG 게이트가 과하다. 모델 추가마다 벤더 복사가 필요하다. 화면이 요구하는 지표·평가 산출물과 형태가 맞지 않는다 | 빈티지 재현, HMM·jump model 재추정, 평가가 60초 브라우저 경로에 들어가지 않는다. 시간 여행이 불가능하다 |

**A를 택한다.** B에서 좋은 두 가지는 A 안에 가져온다: 매일의 판정을 덧붙이기만 하는 **실기록 원장**
(§8.6)과, 성과 수치를 띄우기 전의 **누수 감사**(§10.2).

## 6. 핵심 개념

### 6.1 국면 질문 여섯 개

모델은 "무엇을 묻는가"로 묶는다. 종합은 질문 안에서만 하고, 질문을 섞지 않는다.

| 질문 | 묻는 것 | 상태 척도 | 대표 모델 |
|---|---|---|---|
| Q1 경기 순환·침체 | 경기가 확장인가, 침체·수축 신호가 있는가 | 순서형 3단계(정상 / 경계 / 신호) + 확률 | Sahm, NY Fed probit, CFNAI, Chauvet–Piger, 경기종합지수, OECD CLI, PIMCO stall speed |
| Q2 금융 스트레스 | 금융시스템의 긴장이 높은가 | 순서형 3단계(낮음 / 높음 / 위기) + 지수 | NFCI, STLFSI, 금융불안지수, Turbulence, Absorption Ratio, VIX 구간, Regime Shifts |
| Q3 성장·물가 | 성장과 물가가 어느 방향인가 | 범주형 4사분면 + 성장 방향·물가 방향 | Insight 4국면, Investment Clock, MSCI, S&P, GS Canopy, Robeco, Barclays |
| Q4 시장 국면 | 주식시장이 강세인가 약세인가 | 순서형 3단계(강세 / 불확실 / 약세) | Lunde–Timmermann, HMM, jump model, Daniel–Moskowitz, GHM, Proietti |
| Q5 주식–채권·물가 레짐 | 채권이 주식의 헤지 역할을 하는가 | 2단계(음의 상관 / 양의 상관) | rolling 상관, Man Fire & Ice, AQR 물가 뉴스 |
| Q6 위험선호·심리 | 시장 심리가 극단인가 | 3단계(공포 / 중립 / 과열) — 역발상 의미, risk-off 척도에 합치지 않음 | 경제심리·뉴스심리지수, RORO |

각 모델 상태는 자기 질문의 척도에 **원문 정의대로** 대응시킨다(예: Sahm 신호 = Q1 "신호",
금융불안지수 "위험" = Q2 "위기"). 대응표는 ModelSpec에 고정하고 결과를 보고 바꾸지 않는다.

### 6.2 이력 세 가지

| 이력 | 뜻 | 쓰임 |
|---|---|---|
| **실시간 재현** (`realtime`) | 각 판정일에 그날까지 공표된 값(빈티지)만으로 오늘의 코드가 다시 판정한 이력 | 화면의 기본 이력, 모든 평가 |
| **사후 재구성** (`revised`) | 최신 빈티지(추정형은 전 표본 smoothed)로 그린 이력 | "지금 보면 이랬다" 비교, 실시간과의 차이 측정 |
| **실기록** (`live`) | 출시일부터 매일 앱이 실제로 보여준 판정을 덧붙이기만 한 원장 | 코드 변경·재구축에도 바뀌지 않는 전진 기록 |

실시간 재현도 "오늘 고른 모델과 오늘의 코드"라는 사후 선택을 포함한다. 그래서 출시 이후 구간은
실기록을 따로 표시한다.

### 6.3 날짜 두 개

모든 판정 행은 **판정일**(`decision_date`: 그 판정을 알 수 있었던 날)과 **참조기간**(`ref_period`:
데이터가 가리키는 기간)을 함께 가진다. 예: 2024년 7월 실업률로 켜진 Sahm 신호의 참조기간은 2024-07,
판정일은 고용보고서 공표일인 2024-08-02다. 화면의 시간축과 평가는 판정일을 쓴다.

### 6.4 충실도 등급

| 등급 | 뜻 |
|---|---|
| F1 원형 재현 | 원문 입력과 규칙 그대로 |
| F2 공표값 사용 | 기관이 공표한 모델 산출물(확률·지수)에 원문 판정 규칙을 적용 |
| F3 대체 입력 | 원문 규칙, 유료 입력을 공개 데이터로 대체(대체 내역 표시) |
| F4 한국 적용 | 원문 규칙을 한국 데이터에 이전(원문 또는 OECD 제공 모수, 재추정 없음) |
| F5 Insight 자체 | 현행 자체 모델과 질문별 확산지수 |

### 6.5 증거 등급과 시점 품질

- 증거 등급은 조사 보고서의 태그를 그대로 옮긴다: 원문 / 원문(WP판·사본·추출) / 2차 / 미확인.
  **핵심 규칙이 미확인인 모델은 구현하지 않는다**(§7.8). 규칙을 언론·초록 같은 2차 자료로만 아는 모델도
  원문을 확인하기 전에는 구현하지 않는다(§7.9).
- **국내 학술지(KCI)와 국내 연구 논문·보고서는 근거로 쓰지 않는다**(사용자 결정, 2026-11-27: 품질이 낮은
  자료는 다루지 말 것, 국내는 꼭 다루지 않아도 됨). 한국 시장은 계속 다룬다. 한국에 관한 근거는 국가데이터처·
  한국은행이 공식 발표하는 지표, 국제기구(OECD·BIS·IMF) 자료, 유명 기관(J.P. Morgan·Goldman Sachs 등)이
  한국을 다룬 내용, 표본에 한국이 들어간 국제 학술지·NBER 연구에서 가져온다.
- 판정 행마다 시점 품질(`vintage_quality`)을 기록한다: `vintage`(실제 빈티지), `lag_rule`(빈티지가
  없어 발표 시차 규칙만 적용 — 값은 최신 수정본), `market`(수정 없는 시장 가격). 화면은 `lag_rule`
  구간을 빗금으로 구분한다.

## 7. 모델 카탈로그와 단계

열 설명: **충실도** F1 원형 재현 · F2 공표값 + 공표 판정 규칙 · F3 유료 입력을 공개 데이터로 대체 · F4 한국 적용(규칙 이전) · F5 Insight 자체. **증거**는 조사 보고서의 원문 확인 수준을 그대로 옮긴다. **재현 목표**는 구현이 맞는지 확인할 공표 수치다(§10.1). 단계 P1a·P1b·P2·P3은 §11.

### 7.1 경기 순환·침체 (질문 Q1)

| 단계 | id | 모델 | 출처 | 지역 | 국면 상태 | 입력 (공개) | 판정 규칙 | 충실도 | 증거 | 재현 목표 |
|---|---|---|---|---|---|---|---|---|---|---|
| P1b | `us_sahm` | Sahm rule | Sahm (2019, Hamilton Project) | US | 신호 / 무신호 | UNRATE (ALFRED vintage — 판정일까지 공표된 빈티지, 빈티지 규칙은 명세에 고정. ALFRED UNRATE 빈티지는 늦어도 1961-01-15부터) | 3개월 평균 실업률 − 직전 12개월 3개월 평균의 최저 ≥ 0.50%p. 소수 한 자리 실업률이면 지표가 1/30%p 단위로 움직여 0.50 = 15/30이 정확히 통과하므로 경계값은 정확 산술로 비교 | F1 | 원문 | FRED SAHMREALTIME: 2024-07 0.53, 2024-08 0.57. 첫 발표 ALFRED: 1976-11 0.5000, 1976-12 0.5333 |
| P1b | `us_nyfed_probit` | NY Fed 수익률곡선 probit | Estrella & Trubin (2006), NY Fed | US | 12개월 뒤 침체 확률 + 역전 여부 | 10년 CMT 월평균, 3개월 T-bill 채권환산 월평균 | P = Φ(−0.5333 − 0.6330 × spread) (현행 계수) | F1 | 원문 | NY Fed allmonth.xls (예: 대상월 2024-05의 70.85%) |
| P1b | `us_cfnai` | CFNAI-MA3·Diffusion | Chicago Fed | US | 확장 / 침체 시작 가능 / 침체 종료 가능 / 확장 재개 | CFNAIMA3, CFNAIDIFF (ALFRED) | 확장 뒤 MA3 < −0.70 → 침체 시작 가능, 수축 뒤 MA3 > −0.70 → 종료 가능, > +0.20 → 종료 가능성 큼; Diffusion −0.35 | F1 | 원문 | Chicago Fed background 문서의 사례 |
| P1b | `us_chauvet_piger` | Chauvet–Piger 침체 확률 | Chauvet & Piger (2008, JBES) | US | 확장 / 침체 (+확률) | RECPROUSM156N, Piger 실시간 발표 이력(2006~) | 80% 초과 3개월 → 침체(시작월 = 그 전 첫 50% 초과), 20% 미만 → 종료 | F2 (모형 재추정 P3) | 원문 | Piger 실시간 이력 파일과 일치 |
| P1b | `us_hamilton_gdp` | GDP 기반 침체 지표 | Chauvet & Hamilton (2005) | US | 확장 / 침체 | JHGDPBRINDX (발표 후 미수정) | 67% 초과 → 직전 분기 침체, 33% 미만 → 종료 | F2 | 원문 | FRED 값 일치 |
| P1b | `us_sos` | SOS indicator | Richmond Fed (2025) | US | 신호 / 무신호 | IURSA (주간) | 26주 이동평균 − 직전 52주 26주 평균의 최저 > 0.2%p | F1 | 원문 | Richmond Fed EB 25-07 사례 |
| P2 | `us_kkt` | KKT 경기순환지수 | Kinlaw, Kritzman & Turkington (2021, JOIM) | US | 0~100% (침체 대 견조성장) | INDPRO, PAYEMS, S&P 500 1년 수익률, 10년 − FF (ALFRED) | 침체월·견조성장월 표본까지의 Mahalanobis 거리 → 정규 우도비; 상승 중 70% 초과 → 경보 | F1 | 원문 | 논문 out-of-sample 결과(70% 초과 후 6개월 내 침체 77%) |
| P2 | `us_ebp` | Excess bond premium 침체 확률 | Gilchrist & Zakrajšek (2012); Favara et al. (2016) | US | 12개월 내 침체 확률 | Fed 공개 CSV (gz_spread, ebp, est_prob) | 공표 probit | F2 | 원문 | CSV 값 |
| P2 | `jpm_gtm_monitor` | 경제 모니터 (침체 위험 깃발) | J.P. Morgan AM, Guide to the Markets (Asia 2Q 2024 등; 4Q 2025 뒤 삭제) | US | 지표별 깃발 / 무깃발 (6개) | NBER 6개 계열: W875RX1, PAYEMS, CE16OV, PCEC96, CMRMTSPL, INDPRO (ALFRED) | 각 지표의 3개월 이동평균을 1990년 이후 이력 안 백분위로 놓고, 1990·2001·2007년 침체 시작 때 수준의 평균 이하면 깃발. 변환(전월비 vs 전년비)과 '시작월'(정점 다음 달 vs 정점월)은 원문이 정하지 않아 둘 다 시험(설계 판단); 깃발 개수 합산은 원문에 없음 | F1 | 원문 | 2024-03-31: 소득·가계 고용·실질 도소매 판매·산업생산 4개 깃발, 고용·실질 소비는 무깃발(침체 없음) |
| P2 | `jpm_mkt_implied_spx` | 시장 내재 침체 반영률 (S&P 500) | J.P. Morgan GMS·Eye on the Market (2022-05) | US | 연속 0~100% — 확률이 아니라 "전형적 침체 하락폭 중 반영된 비율" | S&P 500 지수 | min(1, 기준점 대비 하락폭 ÷ 26%) — 26%는 과거 11번 침체의 평균 하락(J.P. Morgan). 기준점은 원문이 정하지 않아 직전 12개월 고점(설계 판단). 다른 자산의 기준값·결합 방식은 미공개라 S&P 500만 | F1 | 원문 | 2022-05: −18% ≈ 70% |
| P2 | `us_pimco_stall` | Stall speed 규칙 | PIMCO, Macro Signposts (2024-08) | US | 발동 / 미발동 | 실질 GDP (GDPC1, ALFRED); 변형: 실질 GDI, 실질 최종 국내수요 | g = 전기 대비 연율 성장률, 기준선 = 직전 5년(20분기) 평균 연율 성장의 ½. 두 분기 연속 기준선 아래면 발동 — 원문 "평균" 문구가 모호해 (a) 두 분기 모두 아래, (b) 두 분기 평균이 아래를 변형으로 둔다; 원문 예시는 "양수지만" 낮은 성장 | F1 | 원문 | 1960년 이후 미국 침체 9개 중 5개 포착; 8분기 안 침체 적중 약 55%(GDP)·약 70%(GDI·최종 국내수요); 2022Q2 최종 국내수요 기준 발동(오경보) |
| P2 | `us_moench_stein` | 기간 스프레드 침체 확률(실시간 추정) | Mönch & Stein (2025, JFQA) — Bundesbank DP 25/2021 | US | h개월 안 침체 확률 (원문 판정 임계 없음) | 10년 − 3개월 국채 스프레드 TMS (GS10 − TB3MS, 월간)와 그 36개월 이동평균 MA-TMS; NBER 침체(정적 표) | probit P(t+1…t+h 안 침체) = Φ(a + b·TMS_t + c·MA-TMS_t). 계수는 t−24까지의 자료로만 추정(NBER 발표 지연), 1980-01부터 표본 외, h = 1·3·6·12. 변형: 6개월 시차 TMS, 1982년 평균 구조변화 처리 네 가지 | F1 (재추정) | 원문(WP) | 1개월 앞 AUROC: TMS만 0.47 → +시차 TMS 0.81 → +MA-TMS 0.92 |
| P2 | `ssa_ms_growth` | Regime Shifts — 성장 | Kritzman, Page & Turkington (2012, FAJ) | US | 정상 / 사건(약성장) | 실질 GNP 분기 성장률 (GNPC96, ALFRED) | 2상태 가우시안 Markov-switching(평균·분산 전환), 최대우도, 매월 초 그때까지의 자료(늘어나는 창)로 재추정, filtered P(사건) > 0.5 = 사건(0.5는 설계 판단 — 원문 슬라이드는 '높은 확률'만 적고 수치가 없다; 0.7 민감도 함께 표시) | F1 | 원문(저자 슬라이드) | 2009-12까지 추정: 정상 유지 90%·μ 1.09%·σ 0.84%, 사건 68%·−0.14%·0.96% |
| P3 | `us_forward_spread` | Near-term forward spread | Engstrom & Sharpe (2018) | US | 침체 확률 | 국채 선도금리 | probit | F1 | 원문 | 논문 계수 |
| P1b | `kr_composite` | 경기종합지수 국면 | 국가데이터처 | KR | 확장 / 수축 + 전환 신호 | ECOS 901Y067 (선행·동행 순환변동치) | 동행 순환변동치가 2분기 이상 한 방향 → 국면; 선행 순환변동치가 2분기 이상 연속 반전 → 전환 신호 | F1 | 원문 | 공식 기준순환일과의 대조 |
| P1b | `oecd_cli_phase` | OECD CLI 4국면 | OECD, "Interpreting OECD Composite Leading Indicators" (2020-10) | KR, US, CN | 확장 Expansion (100 이상·상승) / 둔화 Downturn (100 이상·하락) / 하강 Slowdown (100 미만·하락) / 회복 Recovery (100 미만·상승) + 새 국면 "잠정" | DF_CLI (진폭조정 LI·AA), DF_STES_REVISIONS (LI_AA; KOR 빈티지 2006-04~) | 100 위·아래 × 전월 대비 상승·하락(정확히 100·변화 0의 처리는 OECD가 정하지 않음 — 설계 판단으로 고정). 새 국면의 처음 두 달(크게 뛰면 첫 달만)은 "잠정". OECD 월간 CLI 보도가 2022-12에 끝나 국면 문구가 더는 나오지 않으므로 잠정 표시는 직접 계산한다. 한국 구성 6개: LOCOBS·LOCOSP·LOCOSK·LOCOIS·LOCOSI·LOCOTT. 변형: OECD 보도 관행인 3개월 변화 부호 | F1 | 원문 (OECD 원 호스트) | 2026-11-27 빈티지: KOR 2026-07 102.528 → 2026-10 101.978 (2026-08부터 Downturn), USA 2026-10 100.957 (Expansion); 개정 DB edition 202611: KOR 101.98, USA 100.96. OECD 공식 전환점 연표는 2019판이 마지막(KOR 마지막 저점 2018M7) — 이후 전환점은 OECD가 2008-12 이중 HP 도입 뒤 쓰는 단순화 BB(국면 ≥ 9개월·순환 ≥ 24개월, `bb_dating`의 `oecd_simplified` 변형)로 계산. 빈티지 공표 시점은 §8.2 시점 규칙(CLI 공표 시점)을 따른다 |
| P1b | `oecd_sahm` | OECD Sahm rule 지표 | OECD (Miyahara & Betschka, Statistics WP 2026/01) | KR, US | 경보 / 무경보 + 초기 경보월 | DF_SAHM (`LORTRESA` 지표, `LORTRESG` 거리, `LORTRERS` 신호; 최신 빈티지 — US 지표는 FRED SAHMCURRENT와 같음) | 3개월 평균 실업률 − 직전 12개월 3개월 평균의 최저 ≥ θ (KR 0.9, US 0.4 — 나라별 표본 앞 절반에서 F-score 최대, 0.1 단위). 초기 경보월 = 6개월 이상 경보가 없던 뒤의 첫 경보. 공표 0/1은 θ에서 부동소수점 잔차로 뒤집히므로 0/1은 공표 지표로 다시 계산(정확 유리수 또는 1e−9 반올림 뒤 비교) | F2 | 원문 (OECD 원 호스트·API) | US 2024-08 0.5667, 2025-11 0.35; KR 2026-02 0.3667(2026년 최고), 2026-10 −0.10, 신호 없음; US 공표 신호 2024-04~09. 한국 기록: 기술적 침체 2회, 시험 표본 F-score 0 |
| P2 | `bb_dating` | Bry–Boschan 전환점 연표 | Bry & Boschan (1971, NBER) 2장 | KR, US | 정점·저점 → 확장 / 수축 (사후 전용) | 월간 수준 계열: 동행지수 순환변동치 (ECOS 901Y067), OECD CLI (KR·US, 빈티지별) | ① 15개월 Spencer 곡선 대비 비율이 평균에서 3.5σ 밖인 값은 대체 ② 12개월 이동평균에서 앞뒤 5개월보다 높은(낮은) 달 = 잠정 정점(저점), 교대(정점 동점은 늦은 달) ③ Spencer 곡선 ±5개월(저점이 정점보다 앞서면 두 전환을 모두 버린다 — 교차 제거) ④ MCD 곡선(MCD에 따라 3~6개월 이동평균) ±5개월 ⑤ 원계열 ±max(4, MCD)개월. 순환 ≥ 15개월, 국면 ≥ 5개월, 양 끝 6개월 안 전환 없음, 첫·마지막 정점(저점)은 끝까지의 값 이상(이하). 계산 세부: Spencer 15항 (−3,−6,−5,3,21,46,67,74,67,46,21,3,−5,−6,−3)/320, 양 끝은 처음(마지막) 4개 관측 평균으로 7개월 연장; 12개월 이동평균은 t−6..t+5 정렬, 양 끝은 있는 값만 평균; 짝수 항 k 이동평균은 t−k/2..t+k/2−1 정렬. 변형 `oecd_simplified`: ①·③·④ 단계 없이 국면 ≥ 9개월·순환 ≥ 24개월(OECD 용어집 2018) — OECD 연표를 잇거나 비교할 때 | F1 (사후 라벨; 계산 세부는 원문 출력표 2-1~2-8을 소수 첫째 자리까지 재현해 확인 — 4차 조사, MCD 세부는 Shiskin 1957 정의) | 원문 | 원문 1947~67 BCD 49개 계열: 직원 판정 국면 384개 중 346개(90%), 대응 전환점 411개 중 394개가 같은 날 — 자료가 없어 정성; 출력표 기준값(역청탄 생산): 1938 12개월 이동평균 끝 292.7·294.3·300.1, 1938-10 4개월 이동평균 310.2; OECD CLI: US 정점 2007-06은 2008-01 빈티지, 저점 2009-03은 2009-09 빈티지에서 공식 식별 |
| 기준 | `ref_nber` | NBER 기준일 | NBER | US | 정점·저점 + 발표일 | 정적 표 | — | 평가 기준 | 원문 | — |
| 기준 | `ref_kr_cycle` | 기준순환일 | 국가데이터처 | KR | 정점·저점(잠정·확정) + 발표일 | 정적 표 | — | 평가 기준 | 원문 | — |

### 7.2 금융 스트레스·여건 (질문 Q2)

| 단계 | id | 모델 | 출처 | 지역 | 국면 상태 | 입력 | 판정 규칙 | 충실도 | 증거 | 재현 목표 |
|---|---|---|---|---|---|---|---|---|---|---|
| P1b | `us_nfci` | NFCI·ANFCI | Chicago Fed | US | 평균보다 긴축 / 완화 | NFCI, ANFCI (ALFRED) | 0 초과 = 평균보다 긴축 | F2 | 원문 | 공표값 |
| P1b | `us_stlfsi` | St. Louis Fed FSI (v4) | Kliesen & Smith (2010, St. Louis Fed); v4 (2022-11) | US | 평균 이상 / 이하 | STLFSI4 (ALFRED) | 0 = 평균(정상 금융시장 여건), 수치 위기 임계 없음. 공표 이력은 매주 전 구간이 다시 추정되므로 실시간은 빈티지로. v1~v4는 정의가 달라(v2 금리·주가 수준 → 일간 변화, v3 90일 평균 SOFR, v4 90일 선도 SOFR) 잇지 않는다 | F2 | 원문 | 공표값 (예: STLFSI4 2026-11-20 −0.0697) |
| P1b | `kr_bok_fsi` | 금융불안지수 | 한국은행 | KR | 정상 / 주의 / 위험 | 금융안정보고서 첨부 엑셀(월간) | 12 이상 주의, 24 이상 위험 (2023-12 개편 전 8·22) | F2 | 원문 | 위험 구간 2008.7~2009.8, 2020.4, 2022.11~2023.1 |
| P2 | `turbulence` | Financial Turbulence | Kritzman & Li (2010); Kinlaw & Turkington (2014) | US, KR | 평온 / 난기류 | 묶음별 일간 수익률, 묶음마다 따로 계산: 미국 주식 업종(원문 S&P 500 GICS 10업종 → Ken French 10업종 일간), G10 통화 9개 대 USD(FRED H.10), 글로벌 자산(주식·채권·원자재); KR은 KRX 업종(F4) | d_t = (y_t − μ̂_{t−1}) Σ̂_{t−1}⁻¹ (y_t − μ̂_{t−1})′, μ·Σ는 동일가중 — 주식 묶음은 3년 창에서 10년까지 늘린 뒤 10년 롤링, 통화 묶음은 3년 롤링(2014 표 1; t−1까지 쓰는 것은 설계 판단). 확장창 d 분포의 90번째 백분위 이상 = 난기류. 원문(1999·2001·2008·2014)은 모두 전 표본 분위(사후)라 확장창 분위는 실시간 변형(설계 판단) | F3 (미국 업종 자료 대체), KR F4 | 원문(사본)(Windham 1999·2008, State Street 2001·2014 게시본), 2010 FAJ 본문은 CFA 회원 전용이라 미열람 | Windham 2008-10 Exhibit 2 일간 임계(10%·15%·20%): 미국 업종 15.99·14.53·13.44, 통화 14.68·13.29·12.24; 2008 월간 지수 1987-10 45.62, 중앙값 3.50, 2007-08 3.49 |
| P3 | `ss_quiet_turbulent` | 평온·난기류 국면 예측 | Kritzman, Lowry & Van Royen (2001, Journal of Derivatives; State Street 게시) | 글로벌 (KR은 F4) | 평온 / 난기류 + 다음 달 난기류 확률 | 월간 주식·국채 총수익 k개 (원문: 미국·영국·독일·일본, k = 8, 1986~1999) — 국가별 총수익은 새 원천 필요 | D_t = (y_t − μ)Σ⁻¹(y_t − μ)′가 χ²_k(0.90)를 넘으면 난기류(k = 8이면 13.36). d_t = ln D_t − ln D_{t−1}에 2상태 전환 AR(1)(상태별 c·φ, 공통 σ², 고정 전이행렬, EM) → filtered 확률로 다음 달 D 예측 → χ²_k CDF = 난기류 확률. 원문 μ·Σ는 전 표본이라 실시간은 확장창(최소 60개월, 설계 판단) | F1 (KR F4) | 원문 | 원문 표 10: c1 0.935, φ1 −0.342, c2 −0.265, φ2 −0.513, σ² 0.653, R² 0.675, p11 0.174, p22 0.768, 무조건 난기류 확률 0.219 |
| P2 | `spdji_veqtor_vol` | VEQTOR 변동성 국면 | S&P DJI, S&P 500 Dynamic VEQTOR 방법서 (2024-05) | US | 실현변동성 5구간 × VIX 추세 3상태 → 변동성 배분 2.5~40% + 손절(현금) | S&P 500 지수, VIX (VIXCLS) | RV = √(252 × 최근 22일 로그수익률 제곱 평균); DIVT = VIX 5일 평균 ≥ 20일 평균이면 +1 아니면 −1; IVT = 최근 10개 DIVT가 모두 +1이면 +1, 모두 −1이면 −1, 그 밖 0. 배분(IVT −1/0/+1): RV < 10% 2.5/2.5/10, 10~20% 2.5/10/15, 20~35% 10/15/25, 35~45% 15/25/40, > 45% 25/40/40 (%). 직전 5일 초과수익 ≤ −2%면 전액 현금. t−1 값으로 매일 판정 | F1 | 원문 (S&P 원 호스트) | 방법서 표(국면 판정만; 지수 수준은 VIX 선물 지수 필요) |
| P2 | `absorption` | Absorption Ratio | Kritzman, Li, Page & Rigobon (2011) | US, KR | 취약성 상승 / 하락 신호 | 업종 일간 수익률 — US: 원문 MSCI USA 51업종 → Ken French 49업종 일간, KR: KRX 업종(F4) | 상위 N/5 고유벡터 분산 비중(500일 창, 분산은 반감기 250일 지수가중); ΔAR = (15일 평균 − 1년 평균)/1년 σ가 ±1을 넘으면 신호, 다음 날 적용. 원문 배분: −1σ ≤ ΔAR ≤ +1σ 주식/채권 50/50, +1σ 초과 0/100, −1σ 미만 100/0. 워밍업 3년(공분산 2년 + σ 1년) | F3 (미국 업종 자료 대체), KR F4 | 원문(State Street 게시 출판사 PDF) | 1998~2010: 수익/위험 0.47 → 0.83; 최악 1% 월간 낙폭은 모두 +1σ 급등 뒤 |
| P2 | `msci_risk` | MSCI risk-on / risk-off | MSCI (2018) | US | risk-on / risk-off | VIX/VIX3M(VXVCLS 2007-12~), BBB OAS 대신 BAA10Y | VIX/VIX3M < 0.975 등 원문 조건 | F3 | 원문 | — |
| P2 | `us_ofr_fsi` | OFR FSI | OFR (2017) | US·글로벌 | 평균 이상 / 이하 | OFR 공개 CSV | 0 = 평균 | F2 | 원문 | 공표값 |
| P2 | `bis_credit_gap` | 신용/GDP 갭 | BIS, Basel III | KR, US | 2 미만 / 2~10 / 10 초과 | BIS WS_CREDIT_GAP | 임계 2·10%p | F2 | 원문 | KR 2026Q1 −15.1%p |
| P2 | `kr_bok_fvi` | 금융취약성지수 | 한국은행 | KR | 장기평균 대비 | 보고서 첨부 | 임계 없음(설계상) | F2 | 원문 | 공표값 |
| P2 | `ssa_ms_eqturb` · `ssa_ms_fxturb` | Regime Shifts — 주식·통화 난기류 | Kritzman, Page & Turkington (2012, FAJ) | US | 변수마다 정상 / 사건(난기류) | 주식 난기류(Kritzman–Li 거리의 월평균), 통화 난기류(G10 통화 9개 대 USD). 구성 기본값은 Kinlaw–Turkington 2014(S&P 500 GICS 10업종 → `turbulence`와 같은 대체 자료, G10 통화 9개) — 슬라이드의 시작 월(주식 1975-12, 통화 1977-12)이 2014 자료 시작일(1975-11-26, 1977-11-24)과 맞아 같은 구성으로 추정 | 변수마다 2상태 가우시안 MS, 최대우도, 늘어나는 창으로 매월 재추정, filtered P(사건) > 0.5(설계 판단, `ssa_ms_growth`와 같음) | F3 (난기류 구성은 원문 미기재 — 2014 구성으로 추정) | 원문(저자 슬라이드) | 2009-12까지 추정: 주식 정상 92%·μ 0.65·σ 0.28 / 사건 90%·1.89·1.13; 통화 정상 92%·0.88·0.33 / 사건 68%·2.14·1.22 |
| P2 | `barclays_roro` | MAC risk-on / risk-off | Barclays Private Bank (Lafargue, Vasiljevic & Gehrig, CMA 백서 2023) | US (글로벌), KR | risk-on / risk-off | 자산군 월간 수익률 (원문: CMA 유니버스 전체, Bloomberg·Preqin, 2000-01~ — 공개 지수·ETF로 대체) | Mahalanobis 거리 d_t = (r_t − μ)′Σ⁻¹(r_t − μ), 중앙값 이상 = risk-off(두 표본 크기를 같게). 원문은 2000-01 이후 전 표본 μ·Σ·중앙값(사후 모드) → 실시간은 판정일까지의 확장창 | F3 (자산 대체, 실시간 확장창) | 원문 | 정성: 2023 백서 차트의 risk-off 구간(닷컴 버블, GFC, 유럽 재정위기, 스위스 프랑 하한 폐지, COVID-19, 최근 인플레이션 급등) |
| P2 | `jpm_vix_bands` | VIX 구간 규칙 | Kolanovic & Wei (2015, J.P. Morgan QDS, "Momentum Strategies Across Asset Classes") | US | 낮음 (VIX < 25) / 높음 (25~35) / 위기 (> 35) | VIXCLS 월말 종가 | 매월 말 VIX < 25 → 모멘텀 노출 100%, 25 초과 → 50%, 35 초과 → 0% (롱 온리) 또는 −50% (롱숏). 국면 이름은 Q2 척도에 맞춘 대응(원문은 노출 규칙) | F1 | 원문 (CME 원 호스트, 3차에서 사본과 바이트 일치 확인) | 1991~2014 Carhart 모멘텀(표 27): 초과수익 4.6%·Sharpe 0.27·최대낙폭 −57.6% → VIX 롱숏 9.9%·0.79·−21.7%, 롱 온리 8.7%·0.73·−21.7% |
| P2 (`jpm_qds_mktliq`는 P3) | `jpm_qds_vol` · `jpm_qds_funding` · `jpm_qds_mktliq` | J.P. Morgan 시장 기술 3분위 | Kolanovic & Wei (2013, J.P. Morgan QDS, "Systematic Strategies Across Asset Classes"); 2015판 | US | 차원마다 Low / Mid / High (결합 국면 없음) | 변동성: S&P 500 1개월 실현변동성 (^GSPC); 자금 유동성: 3개월 T-bill − 3개월 USD Libor (FRED TEDRATE 부호 반전), Libor 종료 뒤 T-bill − 3개월 AA 금융 CP (FRED DTB3, CPF3M); 시장 유동성: Pástor–Stambaugh 지표 (저자 웹사이트) | 차원마다 1/3·2/3 분위. 원문은 1972~2012 전 표본 분위(사후 모드에서 재현) → 실시간 이력은 판정일까지 공표된 자료의 확장창 분위. 2015판 변형: 변동성 = VIX, 유동성 = TED 하나, 1992~2014 분위 | F3 (Libor 대체, 실시간 확장창) | 원문 (CME 원 호스트, 3차에서 사본과 바이트 일치 확인) | 2013-12 원문 상태: 낮은 변동성, 높은 자금·시장 유동성; 표 2 상관(전 표본) 변동성–시장유동성 −43, 자금–시장유동성 28 |

### 7.3 성장·물가 국면 (질문 Q3)

| 단계 | id | 모델 | 출처 | 지역 | 국면 상태 | 입력 | 판정 규칙 | 충실도 | 증거 | 재현 목표 |
|---|---|---|---|---|---|---|---|---|---|---|
| P1a | `insight_phase` | 성장×물가 4국면 (현행) | Insight 자체 | US | Goldilocks / Reflation / Stagflation / Deflation | OECD CLI US 3개월 변화, CPI YoY 3개월 변화 | 부호 × 부호 | F5 | — | 현행 `/regime/phase`와 같은 판정(사후 모드) |
| P2 | `ml_clock` | Investment Clock | Merrill Lynch (2004) | US (KR 적용) | Reflation / Recovery / Overheat / Stagflation | 성장: OECD CLI 방향(원문 실시간 대용인 ISM은 유료), 물가: CPI YoY vs 12개월 이동평균 | 방향 × 방향 | F3 | 원문·사본 | 1973~2004 국면 표 |
| P2 | `msci_cycle` | MSCI 매크로 사이클 | MSCI (2018) | US | recovery / expansion / slowdown / contraction | CFNAI, ADS (PMI는 유료라 제외). ADS는 필라델피아 연은 빈티지 파일로 2008-12-05부터 `vintage`, 그 전은 `lag_rule` | sign(3개월 평균) × sign(3개월 − 12개월 평균). 일간 ADS의 월 값은 판정일 직전 빈티지 안의 완결된 달 평균(원문에 없어 설계 판단 — 필라델피아 연은 정확도 노트(2011)에서 완결 월평균이 최신 값과 상관 0.956으로 가장 높았다). 2009-09~2026-11 월말 207회에서 빈티지 판정과 최신본 판정의 일치는 72.9%뿐이라(4차 조사 계산) 사후 이력과 실시간 이력을 꼭 나눈다 | F3 | 원문 | — |
| P2 | `spdji_cycle` | S&P Economic Cycle Factor Rotator | S&P DJI (방법서 2026-11; J.P. Morgan Securities와 공동 개발 — J.P. Morgan SEC 공시) | US, KR | expansion / recovery / slowdown / contraction | US: CFNAI; KR: OECD CLI KOR (유럽판 규칙: 중심 100, 6개월 시차) | 3개월 평균 수준 × 3개월 변화 부호. US 사분면: (≥ 0, ≥ 0) Momentum, (< 0, ≥ 0) Value, (≥ 0, < 0) Buyback, (< 0, < 0) Low Volatility High Dividend. 원 신호가 LVHD이고 **직전 달 원 신호**가 Value면 그 달만 Value(LVHD가 두 달 이어지면 둘째 달에 LVHD) — 직전 '배분'과 비교하면 Value가 끝없이 이어지는 오류가 난다(2026-11판 7~8쪽·2023판·J.P. Morgan 424B2 모두 원 신호, 4차 확인). 유럽판(KR 적용 근거)은 시차 6이라 Signal(k+1…k+6)이 k−5…k월 자료로 이미 계산되는데, 그 6개 가운데 직전 재조정의 배분이 있으면 유지한다(미래 참조가 아니다). 단위 시험: 원 신호 [Value, LVHD, LVHD] → 배분 [Value, Value, LVHD], [Value, LVHD, Value] → [Value, Value, Value]. 사분면 경계값은 위·상승 쪽. 과거 신호는 수정하지 않는다. 월말 3영업일 전 발표, 다음 달 첫 영업일 종가 뒤 거래. 2026-11판에서 일본판·3지역 결합 지수는 빠짐. S&P는 CLI를 t+2로 가정하나 OECD는 지금 t+1 발표 — 구현은 실제 발표일을 쓴다(설계 판단) | F1 (US) · F4 (KR) | 원문 (S&P 원 호스트) | 국면 신호만 재현 대상(지수 수준은 6% 목표변동성 overlay 필요) |
| P2 | `blk_dynfactor_cycle` | BlackRock 경제 국면 신호 (Economic Regime Signal) | BlackRock Index Services, "BlackRock Dynamic Factor Index Series Methodology" (2021-01판·2021-12-28판 11~12쪽, 정의 4~9쪽 — 두 판의 규칙이 같다). iShares DYNF 펀드와는 다른 지수 상품이다 | US | 둔화 slowdown / 수축 contraction / 회복 recovery / 확장 expansion | 발표 당시 CFNAI(원문: "as-released", 1967-03~). 2011-05-23 이후 ALFRED 빈티지, 2001~2011은 시카고 연은 실시간 XLSX(`fed_files`), 그 전은 `lag_rule` | CFNAI3M = 3개월 평균(처음 두 달은 있는 만큼). PREC = +1 if CFNAI3M ≤ −0.7, 아니면 −1. D = CFNAI3M의 전월 차(1967-07부터) → 반감기 3 EWMA를 두 번 → 반감기 12 시계열 z-score(TSS: 첫 값 0, (X − EWMA)/√EWMC) = GS. GS < −0.1이면 GM = −1, > +0.1이면 +1, 그 사이는 직전 값(GM₀ = 0). 첫 0 아닌 GM 이전 구간은 그 값으로 채운다 — 사후 채움이므로 그 구간은 사후 이력에만 둔다. (PREC, GM): (−1, −1) 둔화, (+1, −1) 수축, (+1, +1) 회복, (−1, +1) 확장. 매월 마지막 영업일 판정. 원문은 반감기 단위를 영업일(월 22일)로 정의하지만 입력이 월간 계열이라 3·12기간으로 읽는다(설계 판단, 22일 환산판은 민감도로 보고). 국면별 ETF 점수표·IC 0.10 알파는 쓰지 않는다 | F1 | 원문(사본) — BlackRock 방법서의 인터넷 아카이브 보관본 두 판(최신 판 URL은 접속 지역에서 404, 보관본 없음) | — (방법서에 국면 이력이 없다. 규칙은 단위 시험으로 고정하고, 같은 CFNAI를 읽는 `spdji_cycle`·`us_cfnai`와 판정이 갈리는 달을 보여 준다) |
| P2 | `gs_canopy` | GS Canopy 국면 | Goldman Sachs (2024) | US | Growth 0/1 × Inflation 0/1 | 성장: OECD CLI US(원문 LEI는 유료), 물가: NY Fed MCT, 10년 breakeven | 24개월 EWMA ≥ 0; MCT ≥ 2.5 이고 (ΔMCT EWMA ≥ 0 또는 breakeven 500일 EWMA ≥ 0) | F3 | 원문 | — |
| P2 | `verdad_hy` | 신용 스프레드 사분면 | Verdad (2021) | US | Recovery / Growth / Overheating / Recession | 원문 HY OAS(BAMLH0A0HYM2)는 약 3년만 있어 BAA10Y로 대체, Fed GZ 스프레드로 교차 확인 | 10년 중앙값 대비 수준 × 3개월 변화 | F3 | 원문 | — |
| P2 | `cfm_inflation` | 물가 z-score | CFM (2021) | US, KR | 고 / 중 / 저 | CPI YoY와 그 변화 | rolling 7년 z가 ±1.5 밖 | F1 (US) · F4 (KR) | 원문 | — |
| P2 | `man_inflation` | 물가 국면 | Man Group (2021) | US (KR 적용) | 고물가 국면 / 평시 | CPI YoY | 2% 상향 돌파 후 5% 도달 → 국면, 정점에서 종료 (정점은 사후에만 확정 — 실시간 모드에서는 "진행 중"으로 표시) | F1 | 원문 | 1926년 이후 8개 국면 |
| P2 | `ssa_ms_inflation` | Regime Shifts — 물가 | Kritzman, Page & Turkington (2012, FAJ) | US | 정상 / 사건(고물가) | CPI-U (CPIAUCSL, ALFRED; 변환은 원문 미기재 — 전년비) | 2상태 가우시안 MS(평균·분산 전환), 최대우도, 늘어나는 창으로 매월 재추정, filtered P(사건) > 0.5(설계 판단, `ssa_ms_growth`와 같음) | F1 | 원문(저자 슬라이드) | 2009-12까지 추정: 정상 유지 98%·μ 2.62%·σ 0.70%, 사건 95%·6.66%·1.81% |
| P2 | `jpm_qds_growth` · `jpm_qds_infl` | J.P. Morgan 성장·물가 3분위 | Kolanovic & Wei (2013, J.P. Morgan QDS); 2015판 | US (글로벌) | 차원마다 Low / Mid / High (결합 국면 없음) | 성장: OECD CLI 전년 대비 변화 (원문 "글로벌" 집계 미기재 → G7 CLI, FRED G7LOLITOAASTSAM); 물가: OECD 전체 CPI 전년비 (OECD 물가 데이터플로, 식별자 미확인) | 차원마다 1/3·2/3 분위. 원문은 전 표본(2013판 1972~2012, 2015판 1992~2014) → 실시간은 판정일까지의 확장창(OECD 공표 시차 반영) | F3 (집계 가정, 실시간 확장창) | 원문(사본) | 2013-12 원문 상태: 낮은 성장·매우 낮은 물가; 2015판 2014-12: 중간 성장·중간 물가; 표 2 상관 성장–물가 4 |
| P2 | `barclays_gi` | 성장 × 물가 4국면 | Barclays Private Bank (Bielstein & Vasiljevic, 2025-05) | US | 물가 하락 / 물가 안정 / 과열 / 스태그플레이션 | CPI 전년비 (CPIAUCSL), 산업생산 전년비 (INDPRO) — ALFRED | Δπ < −0.5σ → 물가 하락, \|Δπ\| ≤ 0.5σ → 물가 안정, Δπ > 0.5σ이면서 성장 > 0 → 과열, ≤ 0 → 스태그플레이션. 가정: Δπ = 전년비의 12개월 변화, σ = 확장창, 성장 = IP 전년비 > 0 (원문 미기재) | F1 (가정 모수 3개) | 원문 | — (원문은 국면별 중앙값 차트뿐) |
| P2 | `man_stagflation` | 침체기 물가 분류 | Neville (2026-04, Man Group, "A Brief History of Seven Stagflations") | US (KR 적용) | 디플레 (< 0%) / 저물가 (0~3%) / 스태그플레이션 (≥ 3%) — NBER 침체 안에서만 | NBER 정점·저점(정적 표), CPI-U NSA (CPIAUCNS, 1913~) | 침체(정점 P → 저점 T) 동안의 연율 물가 (CPI_T / CPI_P)^(12/(T−P)) − 1을 0%·3%(연준 목표 + 1%p)와 비교. 시작·끝 관례는 노트 추론 — 7개 에피소드 값으로 확정. 저점 발표 전에는 "진행 중" | F1 (사후 라벨) | 원문 | 원문 7개 스태그플레이션: 1918–19 11.4%, 1957–58 3.2%, 1969–70 5.6%, 1973–75 10.8%, 1980 13.8%, 1981–82 5.7%, 1990–91 5.3% |
| P3 | `invesco_cycle` | Invesco 거시 국면 (US LEI × GRACI) | Invesco — FTSE Russell "FTSE Invesco Dynamic Multifactor Index Series Ground Rules" v3.2 (2026-03) §6.1이 알고리즘 문서로 지정한 Polk, Haghbin & de Longis (2020, JOIM 18(1)) §4.2·부록 II; TAA 노트(2026-11) | US (지역판은 유료 PMI 신규주문을 써서 제외) | recovery / expansion / slowdown / contraction | US LEI: OECD 미국 CLI와 같은 변수 패널(ALFRED 첫 빈티지), 변수마다 장기 이동평균 대비 z를 짧은 이동평균으로 평활해 동일가중. GRACI: 선진·신흥국 국가별 주식·국채·회사채 총수익지수(약 80개, 달러 기준)의 지난 1년 현금 대비 초과수익을 변동성에 횡단면 회귀한 기울기 | t월 말 판정, t+1월 적용. LEI_t ≥ 장기 추세(위) × GRACI_t ≥ 단기 이동평균(가속): (위, 가속) Expansion, (위, 감속) Slowdown, (아래, 가속) Recovery, (아래, 감속) Contraction. 경계값은 '위'·'가속' 쪽. '가속'은 GRACI 부호가 아니라 자기 단기 이동평균 대비다(2026-11 TAA: GRACI > 0인데 감속이라 Slowdown). 창: GRACI 수익 1년(원문), LEI 탈추세 7~10년(원문은 범위만). σ 창·z 평활·GRACI 이동평균 길이는 미공개라 공표 이력으로 고정한다(설계 판단: 1989~2009 월별 일치율 최대화, 2010~2022와 2023-06 이후로 표본 밖 확인) | F3 (LEI·GRACI 공개 대체, 세 창은 공표 이력에 맞춤) | 원문(FTSE 규칙서) + 원문(사본)(JOIM 게재본, 공저자 페이지) + 원문(Invesco 공개 페이지 차트 데이터 — 공표 이력, 4차 확인) | Invesco 공표 미국 국면 1989-01~2022-12 월별 408개월(Expansion 34.6%·Slowdown 36.0%·Recovery 13.7%·Contraction 15.7%, 전환 66회)과 2023-06~2026-11 TAA 그림 판독(2023-01~05 빈칸); Invesco 글의 NBER 대조 8개 달(Contraction 1990-04·2001-02·2007-12·2020-02, Recovery 1991-04·2001-06·2009-02·2020-06). 공표 이력은 Invesco 고유 LEI로 낸 것이라 공개 입력 재현과 완전히 같지는 않다 |
| P3 | `robeco_dsaa` | DSAA 경기 국면 | van Vliet & Blitz (2011, JAM) — Blitz 학위논문(2011-01) 6장 | US | 확장 / 둔화 / 침체 / 회복 | Baa − Aaa 스프레드 (FRED BAA·AAA), S&P 500 E/P (Shiller 월간), 실업률 (UNRATE, ALFRED); 원문의 ISM 생산지수(유료)는 제외 | 지표마다 z = (x − 중앙값)/σ(스프레드·E/P·실업률은 부호 반전 — 높을수록 좋음), ±3 절단, 합 ÷ √4(원문 4입력; 3입력판은 √3 — 설계 판단). 수준 L × 12개월 변화 D의 부호로 국면, \|L\| < 0.10 또는 \|D\| < 0.10이면 직전 국면 유지, 국면은 다음 달에 적용. 원문은 전 표본 중앙값·σ(사후 모드) → 실시간은 확장창(최소 10년, 노트 추론) | F3 (ISM 제외, 실시간 확장창) | 원문(학위논문판) | 원문 1948~2007(전 표본, ISM 포함): 국면 230/95/238/144개월, NBER 수축 114개월 중 101개월이 침체 국면, 2007년 말 침체; 입력 평균(σ) Baa−Aaa 96.1bp(42.5), E/P 7.2%(3.1), 실업률 5.6%(1.5) |

### 7.4 시장 국면 (질문 Q4)

| 단계 | id | 모델 | 출처 | 지역 | 국면 상태 | 입력 | 판정 규칙 | 충실도 | 증거 | 재현 목표 |
|---|---|---|---|---|---|---|---|---|---|---|
| P1a | `lt_filter` | Lunde–Timmermann bull/bear | Lunde & Timmermann (2004, JBES; 2002-07판) | KR, US | 강세 / 약세 | KOSPI, S&P 500 일간 (원문은 배당 포함 지수) | 강세 중 직전 최고가 대비 λ₂ 하락 → 약세, 약세 중 직전 최저가 대비 λ₁ 상승 → 강세. (λ₁, λ₂) = (20%, 15%) 기본, (20, 10)·(15, 15)·(15, 10)은 원문 변형. 최소 지속기간 없음, 시작 상태는 지정. 사후 이력은 새 국면을 마지막 극값 다음 날로 소급, 실시간 이력은 발동일에 전환 | F1 | 원문(WP, archive — 저자 현행 공개본과 같음, 4차 확인; JBES 게재본은 접근이 막혀 미대조) | 원문 표 1(명목, 1885~1997 일간): (20,15) 38구간·강세 평균 119.8주·약세 42.63주; (20,10) 66구간; (15,15) 48; (15,10) 86 — 표본·배당 차이로 정성 비교 |
| P1a | `ps_dating` | Pagan–Sossounov 연표 | Pagan & Sossounov (2003, JAE) — 저자 GAUSS 코드 `bbstkjae.prg` | KR, US | 강세 / 약세 (사후 전용) | 월간 로그 지수 | 저자 코드 순서대로: ① 좌우 8개월 최대·최소(t = 9…T−8에서만 탐색) ② 순환(정점–정점·저점–저점) < 16개월이면 낮은 정점·높은 저점을 빼고 교대(정점 동점은 앞, 저점 동점은 뒤) ③ 첫·마지막 4개월 안 전환점 삭제 ④ 첫(마지막) 정점이 첫(마지막) 관측보다 낮거나 저점이 높으면 삭제 ⑤ ② 반복 ⑥ 4개월 미만 국면 삭제, 단 \|Δ ln P\| > 0.20(약 +22.1% / −18.1%)이면 유지. 끝단 실효 제외 8개월. 게재본 부록 B는 끝 검열을 6개월, 20% 예외를 '국면의 하락·상승 20% 초과'로, 본문은 '한 달에 20% 하락'으로 적는다 — 저자 코드를 따르며, 끝 검열은 좌우 8개월 창이 다 차야 후보가 되므로 4개월과 6개월의 결과가 같다 | F1 (사후 라벨) | 원문(코드·자료·JAE 게재본 부록 B — 4차 확인) | Edwards et al. (2003, USD S&P/IFC 1975~2001): KR 강세 18.4·약세 18.1개월, US 31.9·8.7개월 |
| P1a | `jpm_hmm` | 2상태 Gaussian HMM | J.P. Morgan (2017) | KR, US | Up / Down | 일간 수익률 | 매월 말 재추정, filtered P(Up) > 0.5 | F1 | 원문·사본 | S&P 500 변동성 16.8% → 11%, 최대낙폭 56.8% → 38.4% |
| P1a | `dm_bear` | 약세 상태 | Daniel & Moskowitz (2016, JFE) | KR, US | 약세 / 평시 | 월간 지수 | 과거 24개월 누적수익 < 0 | F1 | 원문(저자 페이지 게재본, CC BY — 4차 확인) | Cooper et al. (2004) 표 IV 24개월 규칙: 1929~1995 CRSP VW에서 DOWN 131개월·UP 667개월; D&M 각주 6: 1927-01~2013-03 1,035개월 중 약세 183개월(Ken French 자료 뒤 대조) |
| P1a | `tsmom` | 시계열 모멘텀 (비교 기준) | Moskowitz, Ooi & Pedersen (2012, JFE) | KR, US | 상승 추세 / 하락 추세 | 월간 초과수익 (무위험: US TB3MS, KR CD 91일 — P0a) | 과거 12개월 초과수익 부호 | F1 | 원문(저자 페이지 게재본) | — |
| P1a | `ghm_cycle` | 모멘텀 전환점 4국면 | Goulding, Harvey & Mazzoleni (2023, JFE) | KR, US | Bull / Correction / Bear / Rebound | 월간 초과수익 (US: 원문 Mkt-RF — Ken French(P0b), P1a는 ^GSPC − TB3MS; KR: KOSPI − CD 91일) | 최근 12개월 평균 월수익의 부호(SLOW) × 최근 1개월 수익의 부호(FAST): 둘 다 ≥ 0 Bull, 12개월 ≥ 0·1개월 < 0 Correction, 둘 다 < 0 Bear, 12개월 < 0·1개월 ≥ 0 Rebound | F1 | 원문 | 1969~2018 Mkt-RF: Bull 48.3%·Bear 16.7%·Correction+Rebound 35.0%; 다음 달 유지 Bull 63.0%·Bear 55.0%; MED Sharpe 0.51 대 시장 0.38 (비용 전) |
| P1a | `cgh_state` | 시장 상태 UP / DOWN | Cooper, Gutierrez & Hameed (2004, JF) | KR, US | UP / DOWN | 월간 시장 총수익 (원문 CRSP VW 배당 포함 — Ken French(P0b); P1a는 ^GSPC·KOSPI 가격지수) | t−36 ~ t−1개월 누적수익 ≥ 0 → UP, 아니면 DOWN. 변형: 12개월(원문 강건성). 24개월판은 `dm_bear`와 같은 창이라 따로 등록하지 않는다 | F1 | 원문(저자 페이지 게재본 — 현행 URL이 아카이브 사본과 바이트까지 같음, 4차 확인) | 1929~1995: 36개월 규칙 DOWN 124개월(전체 798개월), 12개월 규칙 DOWN 219개월(27%) |
| P1a | `dd_proietti` | 낙폭 기반 강세·약세 연표 | Proietti (2026, IJF 42(2)) — CEIS RP 576 (2024-05) | KR, US | 강세 / 약세 (k일 뒤 확정) | 일간 로그 가격 | τ-최고가·τ-최저가와 그 뒤 경과일 사슬 S⁺·S⁻. 정점 후보 = 직전 k일 동안 S⁻ > 0, 당일 S⁺ = 0, 다음 k일 S⁺ = 1…k(다음 k개 가격보다 높음); 저점은 대칭; 교대(높은 정점·낮은 저점 유지). τ = 65·k = 22 기본(k ≈ τ/3), τ = 5·10·15·22는 원문 변형 | F1 | 원문(WP; IJF 게재본은 CC BY 공개이나 출판사 사이트의 사람 확인 때문에 본문 미대조 — 규칙·(τ, k)가 다르면 게재본을 따라 버전을 올린다) | S&P 500 2000-01-03~2023-08-30/31, τ = 65·k = 22: 약세 비중 31.66%, P(상승폭 > 0 \| 약세) 90.34%, P(낙폭 > 0 \| 강세) 80.91% |
| P2 | `jump_model` | Statistical jump model | Shu, Yu & Mulvey (2024); Nystrup et al. (2020) | KR, US | bull / bear | 일간 수익률 feature(지수가중 하방편차 반감기 10일, Sortino 반감기 20·60일) | 6개월마다 3000일 창 재적합, λ는 직전 8년 0/1 전략 Sharpe로 매월 선택, 1일 지연. 상태 추론은 `predict_online()`·`predict_proba_online()`(판정일까지 자료의 forward DP)만 쓴다 — `predict()`·`predict_proba()`는 전 구간 DP를 역추적해 미래 행을 쓰므로 실시간 이력·평가에 금지. 상태 정렬 `sort_by="cumret"`(0 = bull) | F1 | 원문(arXiv) | S&P 500 1990~2023 Sharpe 0.68 (편도 10bp, `predict_online` 기준) |
| P2 | `citi_das_regime` | Dynamic Asset Selector 시장 국면 | Citi, "CIS Dynamic Asset Selector 5 Excess Return Index Conditions" (SEC 424B2 지수 보충서 2017-12-11, Part D §2.1~2.2.3; 지수 출시 2016-06-13) | US (KR은 F4: KOSPI) | Regime 1 상승·안정 / Regime 2 혼합 / Regime 3 하락·불안정 | S&P 500 일간 종가(원문 S&P 500 선물 초과수익 지수 → ^GSPC 가격지수로 대체) | 매 영업일. 추세 = 최근 21개 ln 종가를 시간에 OLS 회귀한 기울기 ÷ 그 표준오차, 변동성 = √(252/63 × Σ 최근 63개 ln 수익²)(평균을 빼지 않음). \|추세\| < 2.0930240544(양측 5%, 자유도 19)이면 직전 국면 유지; 유의하면 추세 양·변동성 ≤ 15% → 1, 추세 음·변동성 > 15% → 3, 그 밖 → 2. 원문 배분(주식 2/3·1/3·0, 나머지 미국 국채 선물)은 E4 참고로만 | F3 (선물 초과수익 → 가격지수; KR F4) | 원문 (SEC 지수 보충서 — 4차 확인) | — (공표 국면 이력 없음; 규칙은 단위 시험으로 고정) |
| P3 | `gsadf` | GSADF 버블 검정 | Phillips, Shi & Yu (2015) | US, KR | explosive / normal | 주가/배당 | BSADF가 임계 수열 초과 | F1 | 원문 | GSADF 8.59 (S&P 1871~2010) |
| P3 | `sparse_jm` | Sparse JM + Black–Litterman | Shu & Mulvey (2025) | US | 팩터별 2상태 | 팩터 초과수익 feature | sparse jump model | F1 | 원문(arXiv) | 논문 IR |

### 7.5 주식–채권 관계·물가 레짐 (질문 Q5)

| 단계 | id | 모델 | 출처 | 지역 | 국면 상태 | 입력 | 판정 규칙 | 충실도 | 증거 | 재현 목표 |
|---|---|---|---|---|---|---|---|---|---|---|
| P2 | `sb_corr` | 주식–채권 상관 국면 | AQR (2023), Fed Notes (2026) | US, KR | 음(채권 헤지 유효) / 양(헤지 약화) | S&P 500 vs 미국 10년, KOSPI vs 국고채 10년 | rolling 상관 부호 (창은 원문 기준) | F1 (KR은 F4) | 원문 | Fed 측정치 구간 평균 |
| P2 | `man_fire_ice` | Fire & Ice | Man Group (2022) | US, KR | 양의 상관 위험 / 평시 | CPI YoY | CPI가 2.7% 위에서 지속되면 양의 상관 국면 | F1 (KR은 F4) | 원문 | — |
| P2 | `barclays_sb_infl` | 물가 연동 주식–채권 상관 국면 | Barclays Private Bank (2025-03) | US | 양의 상관 예상(헤지 약화) / 판정 없음 + 관측 상관 부호 | 미국 주식·10년 국채 월간 총수익 (Ken French 시장 또는 S&P 500 TR, GS10으로 만든 10년 국채 TR), CPI | 36개월 연율 CPI > 5% → 양의 상관 국면. 원문은 2~3%에서 "어느 부호든 길게 이어짐"이라 그 밖 구간은 판정 없음. 36개월 이동 상관 부호를 함께 표시 | F1 | 원문 | 정성: 상관은 2022년 양으로 바뀐 뒤 2025-02 자료까지 양 |
| P2 | `aqr_infl_news` | 물가 뉴스 국면 | Thapar, Maloney & Brixton (AQR, 2021-10, "When Stock-Bond Diversification Fails") | US | 물가 뉴스 우위 / 성장 뉴스 우위 + 하방 서프라이즈 / 안정 / 상방 서프라이즈 | CPI 전년비(분기), Philadelphia Fed SPF 1년 앞 CPI 예측 중앙값; 같은 구성의 실질 GDP·SPF 성장 예측 | 변화 = π_t − π_{t−4}, 서프라이즈 = π_t − F_{t−4}(π_t); 두 항을 같은 σ로 맞춰 평균 → z; z < −1 하방, > +1 상방, 그 사이 안정. \|성장 서프라이즈\| > \|물가 서프라이즈\|면 성장 뉴스 우위. 가정: z 표준화 창(실시간은 확장창), SPF 이전 초기 연도의 예측 채움(원문 미기재) | F1 (가정 모수 2개) | 원문 | 원문 1972~2021: 물가 뉴스 지표에 대한 베타 주식 −2.2·채권 −1.3; 60/40과 지표의 상관 −0.27 |
| P3 | `man_similarity` | 유사 국면(analog) | Mulliner et al. (2026, JPM) | US | 유사월 / anti-regime | 월간 7개 시계열 | 12개월 변화 ÷ 10년 σ, ±3 winsorize, Euclidean, 최근 36개월 제외 | F1 | 원문 | 유사 분위 Sharpe 0.95, 반대 분위 0.17 |

### 7.6 위험선호·심리 (질문 Q6)

| 단계 | id | 모델 | 출처 | 지역 | 국면 상태 | 입력 | 판정 규칙 | 충실도 | 증거 | 재현 목표 |
|---|---|---|---|---|---|---|---|---|---|---|
| P2 | `kr_sentiment` | 경제심리지수·뉴스심리지수 | 한국은행 | KR | 장기평균(100) 위 / 아래 | ECOS 513Y001, 523Y001 | 임계 없음(100 기준) | F2 | 원문 | 공표값 |
| P2 | `blk_rti` | Risk Tolerance Index | BlackRock Investment Institute, Market risk monitor (2021-10) | 글로벌 (KR은 F4) | 위험선호 양(위험자산 우위) / 음 | 자산군 12개 일간 총수익(물가연동채, 선진국 국채 7~10년, 글로벌 IG, EM 국채, US HY, MSCI World, 선진국 소형주, MSCI EM, 상장 PE, 글로벌 인프라, 선진국 리츠, 원자재) — 공개 ETF로 대체 | 각 자산의 연율 변동성과 최근 40일 가중이동평균 수익률의 순위상관(Spearman)이 RTI; 양수면 위험자산 우위. 가중 방식과 변동성 창은 원문에 없어 설계 판단(민감도와 함께 고정). 상관 축(MAC)은 공식 미공개라 쓰지 않는다 | F3 | 원문 | 원문 지도: 2020-04 극단적 음, 2020-12 높은 양, 2021-10 높은 양 |
| P3 | `hsbc_roro` | RORO 지수 | HSBC (2012) | 글로벌 | 연속(동조화 강도, 방향 아님) | cross-asset 일간 수익률 | rolling 상관행렬 제1주성분 분산 비중 | F1 | 원문(사본) | — |
| P3 | `kp_risk_appetite_rank` | 위험선호지수(순위상관) | Kumar & Persaud, IMF WP/01/134 (2001-09; International Finance 5(3), 2002) — IMF GFSR 2003-03과 J.P. Morgan이 같은 방법을 썼다 | 글로벌 (KR은 F4: 원화를 횡단면에 추가) | 위험회피 / 중립 / 위험선호 | 통화별 1개월 초과수익(현물환 − 1개월 전 1개월 선물환, 엔·유로·달러 기준 평균; 원문 17개 통화). 선물환 일간 이력이 공개되지 않아 FRED H.10 현물환 14개 통화 + 단기금리 차로 만든 무위험 이자율 평형(CIP) 내재 선물환으로 대체 | 매일, 현재 초과수익의 순위와 직전 250영업일 변동성(수익 기간 앞까지만)의 순위로 Spearman 상관 ρ. ρ ≤ −0.34 위험회피, ≥ +0.34 위험선호, 그 사이 중립(±0.49 = 원문 1% 경계). 원문의 유의수준 표기(±0.34 = 5%)는 n = 17 순열 분포(5% 임계 0.485)와 한 단계 어긋나, 정확한 검정 값을 진단으로 함께 기록한다 | F3 (선물환 → CIP, 통화 17 → 14) | 원문 (IMF 작업논문 — 4차 확인) | 원문 표 1·2: 2000-10-02 −0.69, 2000-12-06 +0.78 (원 선물환 자료가 없어 정성 비교) |
| P3 | `bbk_risk_appetite` | 위험선호 지수(횡단면 회귀) | Deutsche Bundesbank, Monthly Report 2005-10 "Risk appetite in a dynamic financial market environment" pp. 93–97 — Credit Suisse 방식을 분데스방크가 재구성(§7.9 `risk_appetite_slope`의 원문 대안) | 글로벌 | 극단 위험회피 / 평시 / 극단 위험선호 | 국채 16·회사채 17·주가 10개 지수 일간 수익(원문 Thomson Financial — 공개 지수로 대체, 구성은 미정: ICE BofA의 FRED 이력은 약 3년뿐), 신용등급 변화 | 매일 횡단면 회귀 ER_i = b0 + b1·vol_i + b2·Drating_i (ER = 6개월 수익 − 미국 단기국채, vol = 지난 360일 변동성, Drating = 등급 변경 60일 전~30일 뒤의 등급 변화); 지수 = b1. 평균 ± 2σ 밖 = 극단. 원문은 전 표본 평균·σ이고 ±2σ 접근을 '추세 반전이 자주 나타남'으로 서술한다 — 실시간은 확장창, 국면 이름은 Q6 척도에 맞춘 대응. 등급 자료가 없으면 b2를 뺀 변형 | F3 (입력 대체, 실시간 확장창) | 원문 (중앙은행 — 4차 확인) | 원문 CSFB 지수와의 월간 상관 0.92(국채+회사채+주가판)·0.49(채권판), 1995~2005 — 정성 |

### 7.7 Insight 자체와 합성

| 단계 | id | 모델 | 설명 | 충실도 |
|---|---|---|---|---|
| P1a | `insight_gauge` | 리스크오프 게이지 (현행) | 10Y−2Y, HYG−IEF 126일, VIX, 실업률 모멘텀의 백분위 평균. 현행은 전체 이력 백분위라 과거 값을 계산할 때 미래가 섞인다 — 이력은 확장창 백분위로 다시 계산한다 | F5 |
| P3 | `insight_breadth_*` | 질문별 확산지수 | 질문 Q1·Q2·Q4마다 risk-off 상태인 모델의 비율. 그 자체를 하나의 모델로 등록하고 같은 평가를 받는다 | F5 |

### 7.8 구현하지 않는 모델 (카탈로그에만 표시)

판정 규칙이 원문에도 공개되지 않았거나, 입력이 전용·유료라 공개 대체가 없는 모델은 구현하지 않고 이유와 함께 목록에만 남긴다. 규칙이 원문으로 확인되면 F1·F3 후보로, 입력 라이선스가 생기면 F2 후보로 옮긴다. 2차 자료로만 규칙을 아는 모델은 §7.9에 둔다.

| 묶음 | 모델 (기관) | 구현하지 않는 이유 |
|---|---|---|
| 규칙 미공개 | J.P. Morgan Quant Macro Index | 국면 규칙 미확인 — 2차 조사에서도 공개 자료 없음(7개 지표·50개 신호만). 사용자가 제공한 2020-06 Macro Quant 컨퍼런스 요약(32쪽 전체 확인)에도 없고, 구성의 출처 문서("Framework for style investing")는 고객 전용. J.P. Morgan 고유 지수의 SEC 공시(424B2·FWP) 전문 검색에서도 국면 규칙은 `spdji_cycle` 말고 없다(4차, 2026-12) |
| 규칙 미공개 | J.P. Morgan Private Bank 5요인 침체 확률 | 다섯 벡터의 입력은 원문에 다 있다: 곡선(2s10s·5s30s·3m3m18m 선도 스프레드, probit), 민간 부채상환비율(BIS), 경기 모멘텀(실질 민간 국내 최종판매 전년비와 주별 동행지수 3개월 확산), 비금융 기업 이윤율, 위험자산 가격·심리. 벡터별 모형을 동등 평균(약 150개 분기)한다는 것도 원문이다. 곡선 말고는 모형 형태가 없고, 계수·시계·시장 벡터의 임계가 미공개이며, 공표 수치는 주관 조정값(2024-12 자료: 모형 30% 미만, 곡선 제외 12%, 주관 20%) |
| 규칙 미공개 | J.P. Morgan Asia ex-Japan 섹터 로테이터 (2015) | 거시 Up/Down 규칙 비공개("salesperson 문의") — 추세 창(Up 12개월·Down 3개월)만 공개 |
| 규칙 미공개 | J.P. Morgan 변동성 위기 규칙 (2013) | 실현변동성 30% 또는 z > 2 중 z-score 창과, 내재변동성 곡선 "역전"의 만기가 미기재 |
| 규칙 미공개 | J.P. Morgan LCPI·LCVI | risk-seeking·neutral 경계 미공개(구성은 1차 조사의 중앙은행 서술) |
| 규칙 미공개 | BlackRock DYNF 경제 국면 판정 | 입력(12개월 앞 GDP 컨센서스 나우캐스트·침체 확률, 주식 수익률·Risk Tolerance Index, 금리·변동성)과 국면→팩터 지도(Recovery → 가치·소형, Expansion → 모멘텀·성장, Slowdown·Contraction → 퀄리티·저변동)는 BlackRock 원문(2026-06), 국면을 정하는 규칙은 "assessment"로만 서술. 다른 상품인 BlackRock Dynamic Factor Index(지수)의 경제 국면 신호는 방법서에 규칙이 공개되어 `blk_dynfactor_cycle`(§7.3)로 구현한다 — 펀드가 같은 규칙을 쓰는지는 확인되지 않는다 |
| 규칙 미공개 | BlackRock BII 6국면 거시 프레임워크·미국 침체 확률 (2020-01) | 국면 정의(Goldilocks, Hawkish squeeze, Reflation, Running hot, Slowdown, Stagflation, Recession)는 원문, 분류 규칙 미공개; 침체 확률은 4분기 평균 성장률·FCI·금융취약성지수를 쓰나 임계와 추정식 미공개(2020-01 약 25%) |
| 규칙 미공개 | BlackRock 조건부 수익률곡선 규칙 (BII 2018) | "정책금리가 중립금리보다 크게 높을 때만 역전이 침체 신호" — '크게'의 수준 미정의 |
| 규칙 미공개 | Fidelity 경기 국면 모형 | "확률적·모형 기반"이라고만 공개, 변수·식 미공개; 국면별 지표 표와 자산·섹터 지도는 원문(편집판마다 크기가 달라 부호만 쓸 것) |
| 규칙 미공개 | Amundi 하우스 프레임워크 | 판정 규칙 미공개 |
| 규칙 미공개 | Nomura Damocles | 가중 미공개(2차 조사에서 갱신 없음) |
| 규칙 미공개 | Morgan Stanley Cycle Indicator | 정의(지표마다 자기 이력 안 백분위의 가중평균; 고용·실업, 산업생산, 소비자신뢰, 2s10s, 대출 증가, M&A 발표, 가동률)와 2019-06 Downturn·2020-04 Repair 판정은 MS 원문, 가중치와 국면 전환 규칙(60% 초과·3개월 연속)은 미공개·2차 |
| 규칙 미공개 | Morgan Stanley Global Risk Demand Index | 구성 10개(위험·안전 자산 7쌍 — 주식 대 G10 국채, Russell 성장 대 가치, 산업금속 대 귀금속, EM 대 G10 국채, BBB 대 AAA 회사채, AAA 회사채 대 국채, 미국 스왑 스프레드 — 와 주식·채권·FX 변동성)와 하루 늦은 공표는 MS 원문(2010 SEC FWP), 결합식·가중·표준화 창은 미공개. 같은 문서의 '표준화 I-GRDI < −1.6이면 캐리 전략 중단'은 MS 판매 전략의 필터이지 공식 국면 경계가 아니다. 값을 Bloomberg로 받게 되면 F2 후보 |
| 규칙 미공개 | SSGA Market Regime Indicator | 입력(주식·통화 내재변동성, 위험채권 스프레드), 5국면(Euphoria~Crisis), 0~100% 척도, 분기말 판정은 원문. 결합 공식·가중·정규화 미공개(10/33/66/90% 경계는 SSGA 원문 여러 판(2020-11, 2022-12~2024-06)의 축 눈금과 '평균 위·아래' 정의 문구에서 읽은 추론; SEC 경로에도 공식이 없고 2015 계약서가 MRI를 SSGA 고유 자산으로 규정). 2017 SEC 제출 문서: 입력 3개·5국면, Euphoria는 "10% 미만의 시간"; 2026 월간 노트는 입력이 더 넓고 "신호 강도에 비례"해 배분 |
| 규칙 미공개 | Vanguard K-means 5국면 | 군집 대상이 VCMM 모의 1만 경로(비공개 엔진)이고 VLEI 비공개 — 역사 자료 K-means는 원문과 다른 절차 |
| 규칙 미공개 | Man Numeric MacroScope | 입력 목록·거리·기간 미공개(공개 재현판은 `man_similarity`) |
| 규칙 미공개 | Windham 위험 환경 (fragile / neutral / resilient) | Absorption Ratio와 과거 손실기와의 통계적 거리를 쓰나 임계 미공개 |
| 규칙 미공개 | Syzygy(구 Research Affiliates) 적응형 거시 국면 (2026) | 초록만 공개 |
| 규칙 미공개 | UBS 침체 확률 묶음 | 16개 실물 변수는 일부만, 요인 → 확률 변환은 미공개 |
| 규칙 미공개 | Goldman Sachs 시장 내재 침체 확률 | 입력(신용 스프레드, VIX, 곡선, 연준 인하 가격)만 보도되고 결합 방식 미공개 |
| 규칙 미공개 | Goldman Sachs GLI·Swirlogram | 4국면 규칙(GLI 성장률 × 가속도, 둘 다 0 기준)과 구성 10개(한국 수출 포함)는 GS 원문, 합성 방식(이중 HP 평활·동일가중)은 ECB 서술(2차), 구성 중 GSCI 산업금속·PMI·Baltic Dry는 유료; 2014 차트 뒤 공개 판독 없음 |
| 규칙 미공개 | Goldman Sachs Current Activity Indicator | 2011년 시작, 전월비 연율, 넓은 지표 패널의 제1주성분을 GDP 성장 단위로 바꾼다는 방식만 공개, 입력·가중 미공개 |
| 규칙 미공개 | Goldman Sachs Risk Appetite Indicator | 27개 계열의 1년 롤링 z-score, 모멘텀 = 3개월 변화의 z-score, 매수 구간 ≤ −2, 주성분 "Global growth"·"Monetary policy"는 GS 원문(AI 입력 금지 문서, 사용자 허락으로 사용), 합성 방식 미공개 |
| 규칙 미공개 | Goldman Sachs Bull/Bear Market Indicator | 6개 입력의 역사적 백분위 평균(2020-03·2022-09 GS 원문 두 판의 판독으로 평균식 검산), 70% = 위험 구간은 GS 원문, 백분위 창과 곡선 정의 미공개 |
| 입력 전용·유료 | Goldman Sachs 침체 확률 모형 (2018) | 국가 패널 OLS(국가 더미, 직전 침체 상태, 시계 h = 0·4·8·12분기, 2.5~97.5%로 절단)는 GS 원문, 입력에 GS CAI(비공개)가 들어감 |
| 입력 전용·유료 | Goldman Sachs 주가 낙폭 위험 모형 (GOAL) | 목표(3개월 −10%·12개월 −20% 최대낙폭), 변수 목록, 경보 30%·강한 경보 45%는 GS 원문, 입력에 Conference Board LEI·ISM(유료)과 GS RAI(비공개)가 들어감 |
| 규칙 미공개 | Citi Macro Risk Index | 구성(EM 국채 스프레드, 미국 신용·스왑 스프레드, FX·주식·스왑금리 내재변동성의 동일가중)은 SSGA가 SEC에 낸 문서의 용어 설명(2차), 정규화·창·임계 미공개(20일·100일 이동평균 교차 규칙은 Bloomberg 보도) |
| 규칙 미공개 | Citi Bear Market Checklist | 18개 항목 비공개; 점수 규칙(빨강 1·주황 0.5), 10 미만 = 저가 매수·10 초과 = 경계, 2026-05 글로벌 8.5/18은 Citi 원문(대담 기록) |
| 규칙 미공개 | Citi Global Quant Macro 국면 모형·POLLS | 성장·물가·금융여건을 쓴다는 것과 2026-10-13 POLLS 발동만 Citi 원문(대담 기록), 규칙 미공개 |
| 규칙 미공개 | 한국 공식 침체 확률 (한국은행 2022-12 통화신용정책보고서 참고 상자, NABO 2024 위탁 연구) | 한국은행은 NY Fed probit을 원용했고 값은 그림뿐; NABO 결과는 공식 견해가 아니며 표본 외 RMSE 약 0.48; 정기 공표 시리즈 없음 |
| 입력 전용·유료 | BofA Bull & Bear · US Regime Indicator · FMS 현금 규칙 | 전용 포지셔닝·EPS 수정·FMS 설문(현금 ≤ 4.0% 매도, ≥ 5.0% 매수); US Regime Indicator 판독은 하위 통신 보도뿐 |
| 입력 전용·유료 | Two Sigma GMM | 전용 Factor Lens; 2021-10 이후 갱신 없음 |
| 입력 전용·유료 | Conference Board LEI 3Ds | 규칙은 원문 확인(2001 Handbook: 6개월 연율 < −3.5%·확산 < 50; 2026: 확산 ≤ 50·연율 < −4.3%), LEI·구성 자료가 유료(연 $2,460)이고 빈티지 비공개 → 라이선스가 생기면 F2 후보 |
| 입력 전용·유료 | J.P. Morgan PMI 4국면 (Guide to the Markets – Asia 3Q 2021·1Q 2026) | 규칙(Turnaround = PMI 50 미만·상승, Expansion = 50 초과·상승, Cooling = 50 초과·하락, Contraction = 50 미만·하락)과 1998-02~2025-12 국면별 자산 수익표(335개월: 35/128/119/53)는 J.P. Morgan 원문. 입력인 J.P.Morgan 글로벌 제조업 PMI(S&P Global) 이력이 유료라 라이선스가 생기면 F2 후보. 공개 대체(OECD CLI 100 기준)로 바꾸면 같은 논리의 `oecd_cli_phase`와 겹쳐 따로 만들지 않는다 |
| 입력 전용·유료 | J.P. Morgan 글로벌 PMI 회전 규칙 (Investment Strategies No. 58 등) | PMI 하위지수(신규주문·재고) 유료 |
| 입력 전용·유료 | Citi Earnings Revision Index | 정의(순상향 ÷ 전체 수정, −60% "침체 수준")는 Citi 원문, 입력이 유료 애널리스트 컨센서스 |
| 입력 전용·유료 | Morgan Stanley Business Conditions Index | MS 북미 주식 애널리스트 월간 설문(MS 원문 정의), 33 = 양의 실질 성장 임계는 Bloomberg 보도 |
| 입력 전용·유료 | Morgan Stanley MSRISK·MSRISKVOL | Conference Board LEI(유료)에 국면전환 모형; 신호 임계 95%·변동성 신호 300%는 MS 원문, 모형 사양 미공개 |
| 입력 전용·유료 | State Street Behavioral Risk Scorecard·Risk Appetite Indicator | 규칙은 원문이나 입력이 State Street 수탁 자금 흐름(전용) |
| 모형 없음 | Apollo 침체 확률·지표 묶음 | 이코노미스트 판단과 컨센서스(Bloomberg 설문) 추적뿐, 규칙 기반 모형 없음 → 기관 리서치 탭 영역 |
| 모형 없음 | J.P. Morgan·Goldman Sachs 판단형 침체 확률, J.P. Morgan AM GFICC 시나리오 확률·MAS 국면 판단 | 위원회 판단, 정의·임계 없음 → 기관 리서치 탭 영역(§2 비목표) |

**보류한 후보.** 근거는 있으나 카탈로그에 넣지 않은 후보와 이유(설계 판단): NY Fed CMDI — 국면 상태가 없다(0~1 지수와 백분위, 공식 임계 없음 — 75·90번째 백분위는 논문의 분석 기준일 뿐 공표 판정 규칙이 아니다). 백분위 기준은 논문·FAQ가 2020년 이전 분포, 현행 공표 파일·월간 해설은 그 날짜까지의 확장 분포다. 구성은 실시간(확장창)이지만 공표 이력은 2022-09~2023-03 사이에 한 번 전면 재계산됐고 2005–06년은 초기 표본이다. 원하면 F2로 P2(`fed_files`에 xlsx 추가, 매달 마지막 수요일 공표); 필라델피아 연은 ADS 단독 — 공식 해석은 '0 = 평균'뿐이고 임계·국면이 없으며 확장기에도 음수가 잦다(2010–2019 확장기 날짜의 61%). `msci_cycle` 입력으로만 쓴다; 샌프란시스코 연은 PCE 물가 수요·공급 분해(Shapiro) — 국면 상태가 없는 분해다. 성장·물가(Q3) 화면 옆 설명용 표시(F2 공표값) 후보로 두고, 사이트가 과거 공표본을 보관하지 않아 `fed_files` 월간 스냅샷부터 빈티지가 쌓인다(그 전은 인터넷 아카이브 사본 4개뿐); Fama–French (2019) 역전 규칙 — 상태가 `us_nyfed_probit`의 "역전 여부"와 겹치고, 72개 전략 중 67개가 수익을 낮췄다는 결과는 E4 해석 참고로; J.P. Morgan LTCMA AR(1) 침체 빈도 — 현재 국면을 판정하지 않는 무조건 기준률(분기당 약 4.3%); Tu (2010) 베이지안 2상태 — 28개 자산 다변량·사후 모의라 무겁고, 월간 유지확률 0.924·0.837은 HMM 점검 참고값; Hamilton–Susmel (1994) SWARCH — 공표 추정치 미확인(배포 코드의 시작값만); Kaminsky–Schmukler 호황·폭락 연표 — USD 지수, 1999년까지, 국면 ≥ 12개월로 `ps_dating`과 겹친다; AQR Economic Trend — 경제 전체 국면이 아니라 자산별 방향 신호; J.P. Morgan Guide to the Markets 열지도 — 모니터링 표시이지 국면 규칙이 아니고, PMI는 유료; GS FCI — 방법(가중 = 영구 충격 4분기 뒤 GDP 효과, 미국 4.4/45.1/39.6/4.9/6.0, 2000년 이후 평균 = 100)은 GS 원문이지만 국면 상태가 없는 연속 지수; Bloomberg FCI — 국면 상태가 없고 서술은 2차; Nomura 라틴아메리카 probit·유로 경기 시계 — 지역 밖, 사양 비공개; Continuous jump model (CJM) — 논문 본문·수치 미확인; FRBSF LMSI (2025) — 노트에 판정 규칙 전체가 없다; J.P. Morgan 2020 Macro Quant 컨퍼런스 요약(사용자 제공)의 고·저 변동성 국면별 옵션 평가와 하락 유형 3가지(추세 하락·공포·갭 하락) — 발표자 미기재이고 규칙·임계가 없다.

### 7.9 2차 자료로만 확인된 규칙 (P3 후보, 원문 확인 전 구현하지 않음)

언론 보도, 중앙은행의 서술, 학술지 초록처럼 2차 자료로만 규칙을 아는 모델이다. 원문(기관 문서나 그 충실한 사본)으로 핵심 규칙이 확인되면 P3 후보로 옮기고, 그 전에는 카탈로그에만 둔다. 수치는 2차 자료가 전한 그대로다. 원문을 확인해도 공개되지 않은 부분이 남는 모델은 "막힌 것"에 적었다. 4차 조사(2026-12-04)에서 이 표의 원문을 다시 찾았다. 원문으로 규칙이 확인된 것은 위험선호 계열의 Kumar–Persaud 지수(IMF)와 분데스방크 지수뿐이라 §7.6 P3(`kp_risk_appetite_rank`·`bbk_risk_appetite`)로 옮겼고, 나머지는 고객 전용 원문이라 여기 남는다.

| 모델 | 기관 | 2차 자료가 전하는 규칙 | 출처 유형 | 막힌 것 |
|---|---|---|---|---|
| Panic/Euphoria Model ("Levkovich Index") | Citi US 주식 전략 | 주간 9개 시장 심리 입력(NYSE 공매도 비율, 신용융자, Nasdaq/NYSE 거래량, II·AAII 강세 비율, 개인 MMF, 풋/콜, CRB 선물, 휘발유 가격, 풋/콜 프리미엄 비율)의 합성. Panic < −0.17(Citi 원문 차트 2012-09·2013-02 판독 −0.173·−0.168, 4차 확인). Euphoria는 시기별로 나눈다: 2012~13년 약 +0.46(같은 차트 +0.455·+0.465), 2016년 이후 언론의 0.38(Citi 원문에서는 못 찾음 — 2013~2016 사이 선이 바뀌었을 수 있다). 2008년 차트의 선은 +0.6/−0.3 부근에서 휘어 있었다는 2차 서술도 있다. 역발상: Euphoria 뒤 12개월 하락 확률 80~83%, Panic 뒤 상승 확률 95% 이상(2012~2019 백테스트) | Citi 원문 차트(2012-09·2013-02, "The Other PE", 1987-01부터)와 언론(CNBC 2016·2019, Yahoo Finance 2025 — fetch 도구 추출), 보관 기사(Business Insider 2013 archive) | 집계·가중·정규화(Citi 원문에도 공개 안 됨 — 4차 조사에서 Citi 블로그·공개 저장소·팟캐스트 대본·SEC 전문 검색 모두 없음), 주간 이력(Citi가 지난주 값을 고친 사례가 있어 빈티지 재현 불가), 유료 입력 둘(Investors Intelligence, CRB) |
| 침체 트리거 4개 | Deutsche Bank Research (Jim Reid 팀, 2023-09) | 단기금리 24개월 +2.5%p (3년 안 침체 적중 69%; 다른 보도는 '1년 +1.5%p 또는 2년 +2.5%p'), 물가 24개월 +3%p (77%), 수익률곡선 역전 (74.1%, 1953년 침체 이후 79.9%), 유가 12개월 +25%·24개월 +50% (45.9%·48.2%); 1854년 이후 미국 침체 34회; 2023-09 네 개 모두 발동 | 언론(Fortune 2023-09-28, fetch 도구). DB 원문은 고객 전용 | 원문 제목, 곡선의 만기 정의, 적중률 계산법, 사건의 셈 단위(월마다 발동인지 첫 발동만인지)와 중복 처리 |
| 4국면 신용/주식 사이클 | Citigroup Investment Research (2007-10) | 스프레드 방향 × 주가 방향: 국면 1 스프레드↓·주가↓, 2 둘 다 ↑(미성숙 강세), 3 스프레드↑·주가↑(성숙 강세), 4 둘 다 ↓. 국면 2는 2003-03, 국면 3은 2007-06-12(HY 스프레드 바닥)부터 | 언론(MoneyWeek 2007-11-07, Citi 논문 직접 인용) | 전환점 판정 알고리즘(원 논문도 사후 날짜만 — 노트의 필터는 추론), 원 논문과 저자(2007-10, 미상). 이후 같은 틀은 Robert Buckland(주식 전략)·Matt King(신용 전략)의 것으로 언론 재게시본만 있다(2차: HY 약 600bp·IG 약 175bp가 침체 신호 수준) |
| 약세장 신호(signposts) | BofA Global Research (Savita Subramanian) | 2020년 19개 항목(연준 인상 ≥ 75bp, 신용 긴축, 12개월 ≥ 11%·24개월 ≥ 30% 수익, 저품질·모멘텀·성장 우위, Rule of 20, 최근 3개월 VIX > 20 등) — 1968년 이후 80% 발동 시 약세장. 2024년 10개 항목(Fortune 2024-06-17, 임계 포함: 소비자신뢰 정점 6개월 안 110 이상, 소비자 주식 순강세 > 20%, Sell Side Indicator 'sell', 장기성장 기대 5년 평균 + 1σ, M&A 10년 평균 + 1σ, 밸류에이션 + 물가 10년 평균 + 1σ, 저PER가 고PER에 2.5%p 이상 뒤처짐, 곡선 역전, Credit Stress Indicator < 0.25, SLOOS 대기업 C&I 기준 강화) — 1990년 이후 정점 전 평균 70%(7개) | 언론(CNBC 2020·2026, Fortune 2025, Bloomberg 2026) | BofA 원문(고객 전용), 19 → 10 변경, 2024 → 2025 사이 변경 가능성(2025-10 보도의 '신용 여건 완화'는 2024년 'SLOOS 긴축'과 방향이 반대)으로 일관된 이력 없음, Sell Side Indicator·Credit Stress Indicator는 BofA 전용 |
| 위험선호 횡단면 기울기 (`risk_appetite_slope`, §7.6에서 이동) | Credit Suisse GRAI (Wilmot·Mielczarski·Sweeney, CSFB 2004) | 선진국·신흥국 주식·채권 지수 64개의 6개월 현금 대비 초과수익을 12개월 변동성에 회귀한 기울기, 일간 → panic / euphoria(언론: euphoria는 +5 아래로 내려가면 벗어남·고점 7.3, panic −3 부근) | 중앙은행 서술 3건이 같은 사양(ECB FSR 2007-06 표 D.2, 분데스방크 월보 2005-10, BoC FSR 2005-06 — 2차 상위), CS 원문 차트(2011, 제3자 사본, 경계 표시 없음), 언론 | CSFB 원 방법서(고객 전용, CS는 2023년 UBS에 합병), 가중 방식('weighted' 회귀로만 보도), 64개 자산 목록, panic·euphoria 경계. 원문이 있는 같은 방식의 지수는 `bbk_risk_appetite`(§7.6 P3)로 옮겼다 |

## 8. 아키텍처

### 8.1 흐름

```text
quant-data (EC2 21:00 full 회차 전반부)
  FRED + ALFRED 빈티지 · OECD CLI(KOR·USA·CHN) + 개정 이력 · ECOS 추가 표 · BIS · Fed/NY Fed/OFR 파일
  · 한국은행 금융불안지수 · KRX 지수 · US 가격
        │  qdata API (clean + raw 빈티지)
        ▼
Insight-Invest  build_insights.py --only regime_lab   (같은 회차 late tier, 증분)
  server/module/regimes/
    pit/        시점 데이터 층: 판정일 d에 알 수 있던 값만 돌려준다
    models/     모델 구현 (순수 함수, 질문별 파일)
    engine.py   재현 루프: 실시간·사후 이력, 증분, 버전 기반 재구축, 체크포인트
    evaluate/   평가 규약 E1~E6
    synthesis.py 보드 · 질문별 요약 · 국면 지도 · 시간 여행 행렬
        │  S3 app/regimes/v1/ (산출물 + data_status 행)
        ▼
API Lambda  /regimes/*  (읽기 전용, 서버 다운샘플)  ──  기존 /regime/* 유지
        ▼
Vercel 프록시 → /regime 화면 (국면 종합 · 국면 모델 · 모델 상세)
```

### 8.2 데이터 층

#### quant-data에 추가할 것 (별도 PR, P0)

| 데이터셋 | 내용 | 원천 | 빈티지 | 쓰는 모델 |
|---|---|---|---|---|
| `fred` 시리즈 추가 | SAHMREALTIME, RECPROUSM156N, JHGDPBRINDX, CFNAI, CFNAIMA3, CFNAIDIFF, NFCI, ANFCI, STLFSI4, IURSA, GS10, TB3MS, INDPRO, T10YIE, BAA10Y, GDPC1, A261RX1Q020SBEA(실질 GDI), 실질 최종 국내수요(BEA 표 1.4.6 'Final sales to domestic purchasers' — A713RX1Q020SBEA, 빈티지 2013-02-28~), GNPC96, CPIAUCNS (1913~), G7LOLITOAASTSAM (G7 CLI), CPF3M (3개월 AA 금융 CP), TEDRATE (종료 계열의 이력), H.10 G10 환율 (식별자는 빌더 확정), BAA, AAA 등 | FRED API(기존 키) | 최신 뷰 | 공표값형 모델, 재현 검증 |
| `fred_vintages` (신규) | 관측일 × `realtime_start`/`realtime_end` × 값 | FRED API의 ALFRED 기능(`realtime_start`·`realtime_end`) | 실제 빈티지 | UNRATE, PAYEMS, INDPRO, CPIAUCSL, CPIAUCNS(CPI 발표일을 1949-03분까지), CFNAI·MA3·DIFF, NFCI·ANFCI, STLFSI4, RECPROUSM156N, IURSA, GDPC1, GNPC96, A261RX1Q020SBEA, A713RX1Q020SBEA |
| `oecd_cli` 국가 추가 | KOR(멈춘 값 복구), CHN (USA 유지); CLI 수집기 옆에 OECD 전체 CPI 전년비 (물가 데이터플로 — 식별자 미확인) | OECD SDMX `DF_CLI` | 다운로드일 raw 스냅샷(기존 방식) | OECD CLI 4국면, S&P 한국 적용, 현행 `/regime/kr` |
| `oecd_cli_revisions` (신규) | 발표판(EDITION) × 참조월 × 값 — 판은 USA 2001-01, KOR 2006-04부터 매달(1999·2000 판은 모든 나라가 빈 응답; 빠진 판 2016-07·08, 2020-03, 2024-08, 2025-08, 2026-08). 판의 공표 시점은 판 월이 아니라 그 판의 최신 참조월이 처음 공표된 날이다(§8.2 시점 규칙) | OECD SDMX `DF_STES_REVISIONS` (2026-11-27 KOR 응답 확인) | 실제 빈티지 | 같은 모델의 실시간 이력 |
| `oecd_sahm` (신규) | 국가별 Sahm-type 신호 | OECD SDMX `DF_SAHM` | 최신 뷰 | OECD Sahm |
| `ecos` 시리즈 추가 | 901Y067 선행·동행 순환변동치, 513Y001 경제심리지수, 523Y001 뉴스심리지수, CD 91일, 회사채 AA-·BBB- 3년; 901Y067의 I16B(동행종합지수 수준)·I16D(동행지수 순환변동치)를 항목으로 명시; 원/달러 시작을 1995년으로 | ECOS(기존 키) | 다운로드일 스냅샷을 raw에 보존 | 경기종합지수 국면, 심리, 스트레스 입력 |
| `bis` (신규) | WS_CREDIT_GAP, WS_DSR (KR, US) | BIS SDMX API (2026-11-27 응답 확인) | 최신 뷰 | 신용/GDP 갭 |
| `fed_files` (신규) | EBP CSV(gz_spread, ebp, est_prob), NY Fed probit `allmonth.xls`, NY Fed MCT, Philadelphia Fed ADS 전 빈티지 zip(약 172MB, xlsx 1개에 빈티지 1,584열 — 2008-12-05~, 주 2~3회 갱신이라 변한 날만 받는다), OFR FSI, Piger 실시간 발표 이력, Philadelphia Fed SPF (1년 앞 CPI·실질 GDP 예측 중앙값), 시카고 연은 CFNAI 실시간 XLSX 3개(2001–2011·2012–2018·2019–현재, 열 = 자료월별 발표 당시 CFNAI·MA3·확산·구성 4개; 링크는 페이지 스크립트가 만들어 주소 확정이 필요), 샌프란시스코 연은 PCE 수요·공급 분해 xlsx(설명용, 월간 스냅샷) | 각 기관 공개 파일 (EBP·NY Fed 파일 2026-11-27 응답 확인) | 다운로드일 스냅샷. ADS·CFNAI 파일은 파일 안에 실제 빈티지가 있다 | 공표값형 모델, 재현 검증, GZ 스프레드(HY OAS 대체), `msci_cycle`·`blk_dynfactor_cycle`의 실시간 입력 |
| `bok_fsi` (신규) | 금융불안지수 월간 값 | 한국은행 금융안정보고서 첨부 엑셀 | 보고서 발간일 스냅샷 | 금융불안지수 |
| 가격 보강 | S&P 500 지수 장기 일간 이력(yfinance `^GSPC`), 미국 시장 총수익·무위험 수익률·모멘텀 요인 UMD, 10·49 업종 포트폴리오 일간(Ken French 데이터 라이브러리 — 업종은 `turbulence`·`absorption`의 미국 업종 대체 입력), 미국 업종 ETF. 한국은 기존 KRX 지수(1990~)와 채권 ETF 기초지수(2012~)를 쓴다 | yfinance, Dartmouth Tuck | 수정 없음 | 시장 국면 모델(미국 1990년 이전 구간), 난기류·흡수비율, 평가 자산 |
| `fred` 장기 시작일 | T10Y3M·DGS10·DTWEXBGS 등의 시작을 `FRED_SERIES_STARTS`로 앞당김, BAA10Y(HY OAS 대체) | FRED API | 최신 뷰 | probit, 신용 대체 입력 |

기준 연표 두 개는 레이크가 아니라 Insight 레포의 정적 표로 둔다(출처 URL 포함): NBER 정점·저점과
발표일, 국가데이터처 기준순환일(잠정·확정)과 발표일.

quant-data 규약을 따른다: raw는 다운로드일 스냅샷으로 불변, clean은 원자적 재빌드, `api.py` 서명이 계약,
`coverage()`·품질 보고서 등록, 네트워크 테스트 표시, `docs/requests/`의 소비자 요청과 ADR. ALFRED 빈티지와
as-of 조회는 quant-data ADR-0021이 일부러 넣지 않은 기능이므로 새 ADR이 필요하다. as-of 조회는 기존
`load_sec_tickers`·`load_krx_stock_master`의 "asof 이전 최신 스냅샷" 방식을 따른다. 새 원천 중 KOSIS
수집기는 아직 없다 — 이 설계는 KOSIS 없이 ECOS·OECD·BIS로 시작한다. 수집 요청은 일반 클라이언트로
보낸다(2026-11-27 OECD SDMX·BIS·Fed·NY Fed 파일이 모두 응답).

#### 시점 규칙 (pit 층의 계약)

- **빈티지가 있는 원천**: 판정일 d의 값 = 쓸 수 있게 된 시각 ≤ d인 관측(ALFRED는 `realtime_start` 다음 날
  07:00 KST — 아래 발표 시각), 공표 시점 ≤ d인 발표판(OECD 개정 이력 — 아래 CLI 공표 시점, 판 월 20일이
  아니다), 다운로드일 ≤ d인 raw 스냅샷.
- **빈티지가 있는 미국 거시 계열의 발표 시각**: 고정 시차 규칙이 아니라 ALFRED 첫 `realtime_start`(그 관측이
  처음 나온 날)를 발표일로 쓴다. 4차 조사에서 CPI '다음 달 20일'·실업률 '다음 달 12일' 규칙보다 실제 발표가
  같거나 늦은 달이 많았다(CPI는 1978~1985년 매달, 1972~1988년 해마다 6~12개월, 그 뒤에도 1월분(계절 요인
  재추정)·셧다운 달·2013~2015년 몇 달, 가장 늦게는 12일; 실업률은 1960년대 9개월, 1976-12, 1978-12, 1995-12,
  2013-09, 2025-09(39일), 2025-11). ALFRED 첫 발표일은 BLS 원본 발표일과 같다(4차 조사: BLS 보도자료 보관
  1994-01~2026-10 393개월 모두, FRASER 1980년대 표본 5개 모두 같은 날). CPI 발표일은 계절조정 전 계열
  CPIAUCNS 빈티지로 1949-03분까지 정한다(CPIAUCSL과 겹치는 651개월의 첫 발표일이 모두 같다; 1949~1988년은
  거의 매달 다음 달 20일 이후). 미국 지표는 발표일 08:30 ET(한국 시각 같은 날 밤)에 나오므로 발표 당일은
  쓸 수 없고 다음 날 07:00 KST부터 쓴다. ALFRED 빈티지 이전 구간(CPI 1949-03 전, 실업률 1960-03 전)은 그
  구간에서 관측된 가장 늦은 시차보다 보수적인 규칙을 두거나 레인 시작을 늦춘다. 필라델피아 연은
  ADS는 빈티지 날짜 D의 값을 D+1 07:00 KST부터 쓴다(갱신은 ET 11:00~12:30).
- **OECD CLI 공표 시점**: 참조월 m은 2020-02분까지 m+2월 5~16일(파리 12:00, 2001년은 18:00)에, 2020-03분부터
  m+1월 4~17일에 처음 공표됐다(4차 조사: 개정 DB 판과 OECD 보도·일정표 사본 대조). 그래서 '다음 달 20일'
  규칙은 2020-02분까지 13~26일 이르다. 규칙: 참조월 ≤ 2020-02는 m+2월 20일, 그 뒤는 m+1월 20일(00:00 KST).
  예외표 — 2016-05·06분은 2016-09-08 공표(중단 뒤 재개), 2020-01분은 2020-04-08 공표(3월 취소), 8월 공표가
  없는 해(2024·2025·2026 확인)의 7월분은 9월 공표 → 각각 그 공표일 다음 날로 둔다. 2001-01 이전(1981~2000)은
  1차 공표일 기록이 없어 m+2월 20일을 추정 규칙으로 쓰고 `lag_rule`로 표시한다. 한국 CLI는 2006-04에 처음
  공표됐고 그 전 값은 사후 재구성이다. 개정 DB 판의 공표 시점은 그 판의 최신 참조월이 처음 공표된 날이다 —
  2010-02판(2010-01분)과 2011-10판(2011-09분)은 다음 달에야 공표된 값을 담고 있어(첫 공표 2010-03-05,
  2011-11-14) 판 월 20일로 두면 13·25일 이르다.
- **빈티지가 없는 원천**: 시리즈별 발표 시차 규칙(예: 산업활동동향은 참조월+1개월 말 영업일, ECOS CPI는
  참조월+1개월 초)을 보수적으로 적용하고 `vintage_quality = lag_rule`로 기록한다. 레이크가 스냅샷을
  쌓기 시작한 날부터는 스냅샷을 쓴다.
- **시장 가격**: KRX 종가는 당일 18:00 KST 이후, 미국 종가는 다음 날 KST 아침 이후 사용 가능.
  평가의 실행은 판정 다음 거래일(시장 모델) 또는 다음 달 첫 거래일(월간 모델).
- **공식 연표 라벨**: 발표일 이전에는 존재하지 않는 것으로 다룬다. 실시간 화면에 "당시 공식 판정"을
  그릴 때와, 라벨을 쓰는 모든 계산에서 같다.
- pit 층은 판정일 이후의 값을 돌려줄 방법이 없게 만든다(API 수준에서 `asof` 필수). 누수 가드(§10.2)가
  이 계약을 검사한다.

### 8.3 엔진

#### 모델 명세 (ModelSpec)

```python
@dataclass(frozen=True)
class ModelSpec:
    id: str                    # "us_sahm"
    version: str               # 규칙·모수가 바뀌면 올린다 → 해당 모델만 재구축
    question: Question         # cycle | stress | growth_inflation | market | stock_bond | risk_appetite
    regions: tuple[str, ...]   # ("US",) | ("KR", "US")
    horizon: Horizon           # leading | coincident | confirming | market
    cadence: Cadence           # daily | weekly | monthly | quarterly
    kind: Kind                 # rule | published | estimated
    name_ko: str; name_en: str; institution: str; authors: str; year: int
    sources: tuple[SourceRef, ...]      # url, 제목, 증거 등급
    fidelity: Fidelity                  # F1..F5
    substitutions: tuple[str, ...]      # F3·F4 대체 내역
    states: tuple[StateDef, ...]        # code, 라벨(ko/en), 질문 척도 값, 설명
    score: ScoreDef | None              # 확률·지수 의미, 단위, 표시 임계선
    inputs: tuple[InputSpec, ...]       # 원천, 시점 규칙, 변환 설명
    rule_ko: str                        # 평이한 한국어 규칙
    limitations_ko: tuple[str, ...]
    fidelity_targets: tuple[FidelityTarget, ...]  # §10.1
```

명세는 화면·API·평가가 모두 읽는 단일 원천이다. 모델별 화면 코드를 따로 쓰지 않고 명세로 그린다.

#### 모델 유형 세 가지

- **규칙형**(`rule`): 판정일마다 그날의 빈티지에 원문 규칙을 적용한다. 빈티지가 바뀌는 날에만 다시
  계산하면 되므로 가볍다(예: UNRATE 빈티지 수백 개).
- **공표값형**(`published`): 기관이 공표한 확률·지수를 그날의 빈티지로 읽고 원문 판정 규칙을 적용한다.
- **추정형**(`estimated`): 원문의 재추정 일정(예: HMM 매월 말, jump model 6개월마다)에 따라 판정일까지의
  자료로만 적합하고, 다음 재추정일까지는 고정 모수로 **filtered**(실시간) 추론만 한다. 재추정 결과(모수,
  선택된 λ 등)는 재추정일별로 저장해 증분 실행이 이어받는다. 사후 이력은 전 표본 적합의 smoothed 값이다.

#### 실행 방식

- **증분**: 모델·지역별로 마지막 처리 판정일 이후만 계산한다. 추정형 모델은 재추정일에만 적합하고 그 사이에는
  저장된 모수로 filtered 추론만 하므로, 야간 증분은 전체 모델 합계 4분 이내가 목표다.
- **버전 기반 재구축**: `ModelSpec.version` 또는 엔진 버전이 바뀐 모델만 전체 이력을 다시 만든다. 첫 구축과
  재구축은 야간 회차가 아니라 **토요일 재구축 회차**에서만 한다(§8.8). 체크포인트 단위로 나눠 중단돼도 이어서
  끝낼 수 있게 한다. 재구축을 기다리는 모델은 이전 버전 산출물을 계속 보여주고 "재계산 대기"를 표시한다.
- **결정성**: 난수 시드 고정, 라이브러리 버전·레이크 asof·엔진·모델 버전을 산출물에 기록한다.
- **격리**: 한 모델의 실패가 다른 모델을 막지 않는다. 실패한 모델은 직전 산출물을 유지하고 `run.json`에
  사유를 남긴다(기존 빌더 실패 격리와 같은 원칙). 오래된 값을 새 값처럼 내보내지 않는다.

### 8.4 평가 규약 (결과를 보기 전에 ADR로 고정)

**E0 공통**

- 실시간 이력만 평가한다. 사후 이력은 E5에서만 쓴다.
- 평가 자산(지역별): KR — KOSPI(1990~, 가격지수라 배당 미포함으로 표시), 국고채 10년 근사 총수익(ECOS
  금리의 듀레이션 근사, 2012년 이후 채권 ETF 기초지수와 교차 확인), CD 91일, 원/달러. US — 미국
  주식시장 총수익(Ken French 시장 수익률, 일간 평가는 S&P 500 지수와 SPY), 미국 10년 국채 근사 총수익,
  3개월 T-bill. 평가 시작일은 입력과 자산이 모두 있는 첫날이며 모델마다 화면에 표시한다.
- 매개변수 튜닝 없음. 원문 값과 원문 규칙만 쓴다. 평가한 모델·지역·변형의 수를 결과와 함께 기록한다.
- 누수 가드(§10.2)를 통과하지 않은 모델은 수치 대신 "미측정"을 보여준다.
- **시점 품질별로 나눠 계산한다** (설계 판단): 실제 빈티지 구간(`vintage`)과 시장 가격 구간(`market`)이
  머리 수치와 보드의 과거 성적 배지의 근거다. `lag_rule` 구간(빈티지가 없어 최신 수정값에 발표 시차만
  적용한 구간)은 "사후값 기반"으로 따로 계산해 별도 표로만 보여주고 배지에 섞지 않는다. 배지에는 그
  근거 구간의 기간과 에피소드 수를 함께 적는다. 근거 구간에 에피소드가 없으면 배지 대신 "실시간 기록
  없음"을 쓴다.

**E1 국면 통계**: 국면별 시간 비중, 평균 지속기간, 연간 전환 횟수, 경험적 전이행렬. 2상태 확률 모형
(`jpm_hmm`, `jump_model`, `ssa_ms_*`)에는 Ang–Bekaert RCM = 400 × 평균 p(1 − p)를 filtered 확률로 계산해 분류
선명도를 싣는다(설계 판단). 원문은 smoothed 확률로 계산해 실시간 사용을 과대평가한다(원문 값: 미국 단변량
RS1 10.44, 기간 스프레드 모형 RSM2 6.68).

**E2 국면별 이후 수익률**: 판정일 다음 거래일부터 1·3·6·12개월 수익률의 평균·중앙값·상승 확률·
변동성, 무조건 대비 차이, 블록 부트스트랩 90% 구간(블록 = 기간), **독립 에피소드 수**. 에피소드가 3개
미만인 칸은 수치를 흐리게 하고 "표본 부족"을 붙인다.

**E3 신호 성적**: Q1은 공식 전환점(NBER, 기준순환일), Q4는 사후 약세장(Pagan–Sossounov 연표)을 기준
사건으로 삼아 포착·놓침·오경보·지연(개월)을 센다. 사건 정의와 허용 창(예: 정점 전후 12개월)은 ADR에
먼저 적는다.

**E4 단순 규칙 검증** (Q1·Q2·Q4는 주식 비중 규칙, Q5는 방어 자산 규칙; 극성이 없는 Q3·Q6은 E2만)

- Q1·Q2·Q4의 모든 모델에 같은 규칙: 질문 척도의 risk-off 상태 → 주식 0%, 중간 → 50%, risk-on → 100%,
  나머지는 국채. 판정 다음 기간에 실행.
- Q5는 위험 극성이 아니라 "채권이 헤지 역할을 하는가"를 말하므로 다른 규칙을 쓴다(설계 판단): 주식
  60%는 고정하고, 나머지 40%를 음의 상관 국면에는 국채, 양의 상관 국면에는 현금에 둔다. 기준선은 국채를
  쓰는 고정 60/40. 양의 상관 국면에 주식을 줄이는 규칙은 2022년처럼 채권이 같이 빠질 때 채권에 몰아
  넣게 되므로 쓰지 않는다.
- 비용 편도 10bp, 민감도 0·25bp. 실행 지연 0·1·3기간 민감도.
- 기준선: 주식 보유, 고정 60/40, 시계열 모멘텀(§7.4 `tsmom`).
- 지표: CAGR, 변동성, Sharpe, 최대낙폭, 회전율. 절대 수치와 기준선 대비 초과를 둘 다 싣는다.

**E5 실시간 대 사후**: 같은 날 국면 일치율, 확률 평균 절대차, 실시간과 사후가 엇갈린 구간 목록. 실제
빈티지 구간에서만 계산한다(`lag_rule` 구간은 두 이력이 같은 데이터라 일치율이 의미 없다).

**E6 재현 검증**: §10.1 공표 수치 재현 결과(통과·불일치·대상 없음).

첫 결과를 화면에 올리기 전에 leak audit을 거치고, 결과는 `strategy-report`로 따로 보고한다.

### 8.5 종합

- **S1 질문별 현재 요약**: 지역마다 "침체 신호를 내는 모델 n/N (선행 a/A · 동행 b/B)"처럼 개수와 모델
  칩. 시장 국면은 강세·불확실·약세 개수, 성장·물가는 사분면별 표 분포와 성장 방향·물가 방향 표.
- **S2 국면 보드**: 질문별로 묶은 모델 목록 — 현재 상태, 점수·확률, 판정일과 참조기간, 최근 변화,
  과거 성적 배지(E3 요약: 예 "침체 7/7 포착 · 오경보 2 · 평균 지연 3.4개월"), 충실도, 증거 등급.
- **S3 국면 지도**: 행 = 모델, 열 = 월, 칸 = 질문 척도 값(색 + 기호). 공식 침체와 약세장 음영, 주요
  에피소드 표시. 열을 누르면 S4로 간다.
- **S4 시간 여행**: 날짜를 고르면 그날의 실시간 이력 기준으로 S1·S2를 다시 그린다. "2008년 1월, 2020년
  3월, 2022년 10월에 모델들이 무엇을 말했나"를 바로 본다.
- **S5 질문별 확산지수** (P3): risk-off 상태 모델의 비율. 모델로 등록해 E1~E5를 똑같이 받는다.
- **S6 유사 시기** (P3): Man Group 방식의 유사월 분석과, 현재 보드 상태 벡터와 가까운 과거 날짜.

질문을 섞은 단일 점수는 만들지 않는다. 불일치는 숨기지 않고 MarketOverview의 엇갈림 블록 방식으로
보여준다.

### 8.6 산출물 (`app/regimes/v1/`)

| 경로 | 내용 |
|---|---|
| `registry.json` | 모든 ModelSpec (화면·API의 단일 원천) |
| `run.json` | 엔진·모델 버전, 입력별 asof, 모델별 상태(정상·재계산 중·실패와 사유) |
| `models/{id}/{region}/timeline.parquet` | `decision_date, ref_period, mode, state, score, flags, vintage_quality` |
| `models/{id}/{region}/indicators.parquet` | `date, mode, indicator, value` (변환값·임계선 포함) |
| `models/{id}/{region}/evaluation.json` | E1~E6 결과, 평가 규약 버전, 표본 정보, 가드 상태 |
| `models/{id}/{region}/params/` | 추정형 모델의 재추정일별 모수 |
| `board/{region}.json` | 현재 보드 (S1·S2) |
| `states_daily/{region}.parquet` | 날짜 × 모델 → 상태·점수 (S3·S4용 단일 파일) |
| `ledger/{yyyy}/{yyyy-mm-dd}.json` | 실기록 원장 — 그날 보드 스냅샷, 덧붙이기만 하고 덮어쓰지 않음 |

`data_status`에 `regime_lab` 행을 남기고, `as_of`는 가장 느린 입력의 관측일로 한다(기존 게이지 규칙과
같다). 산출물 경로에 스키마 버전(`v1`)을 둔다.

### 8.7 API (`/regimes`, 읽기 전용)

| 엔드포인트 | 내용 |
|---|---|
| `GET /regimes/board?region=&date=` | 보드와 질문별 요약. `date`를 주면 시간 여행 |
| `GET /regimes/catalog` | 모델 목록(구현·미구현, 충실도·증거) |
| `GET /regimes/models/{id}?region=` | 명세 + 현재 상태 + 평가 요약 |
| `GET /regimes/models/{id}/series?region=&mode=&from=&to=` | 국면 띠 + 지표 + 가격 겹침. 서버에서 다운샘플(5년 넘으면 주간) |
| `GET /regimes/models/{id}/evaluation?region=` | E1~E6 상세 |
| `GET /regimes/map?region=&question=` | 국면 지도(월간) |

- 확률·통계는 기존 `_round2`(소수 둘째 자리)를 쓰지 않고 지표별 자릿수를 명세에서 받는다.
- 산출물이 없거나 낡았으면 500이 아니라 빈 응답 + `available: false` + 사유를 준다.
- 모든 응답에 판정일·참조기간·asof·`vintage_quality`를 싣는다.
- 기존 `/regime/*`는 그대로 둔다. `insight_phase`를 엔진으로 옮긴 뒤에도 `phase_history()`는 같은
  형태(월 PeriodIndex + `phase` 열)를 돌려주는 어댑터로 남긴다.

### 8.8 실행과 배포

- **야간 증분**: EC2 21:00 `full` 회차 late tier에서 FRED·ECOS·OECD 발행 뒤, 기존 quant-lab forward
  recorder **다음에** `build_insights.py --only regime_lab --incremental`을 4분 상한으로 실행한다. 최근 회차는
  90분 한도 중 68~76분을 쓰고(2026-11-20~26 로그) forward recorder가 최대 10분을 쓴다. 남은 시간이 상한보다
  적으면 국면 엔진을 건너뛰고 `data_status`에 미갱신을 남긴다 — 다른 전략의 전진 기록을 국면 화면 때문에
  잃지 않는다. quant-data `run_pipeline.sh`의 `--only` 목록과 `test_pipeline_contract.py`를 함께 고친다
  (`market_groups`처럼 BUILDERS에만 있고 파이프라인에서 빠지는 일이 없도록 계약 테스트에 넣는다).
- 09:00 `us_morning` 회차는 KRX 따라잡기·공모 공시·월요일 주간 작업으로 여유가 없어 쓰지 않는다.
- **재구축 실행**(첫 구축, 모델 추가, 버전 변경): 야간과 분리해 **토요일 EC2 재구축 회차**에서 돌린다(사용자
  결정 2026-11-30, §14). 60분 상한으로 재구축 대기 모델만 처리하고, 대기 모델이 없으면 바로 끝난다. 60분 안에
  못 끝내면 체크포인트에서 멈추고 다음 회차가 이어받는다. 첫 전체 구축처럼 일주일을 기다리기 어려울 때는 같은
  명령을 EC2에서 수동으로 한 번 더 실행해 이어 할 수 있다. 일정(EventBridge, CloudFormation 밖 설정)은 재구축
  명령과 함께 P0에서 만들고, 시각은 다른 회차와 겹치지 않게 계획 단계에서 정한다. 커밋된 코드로 돌고, 실행
  호스트·커밋·레이크 asof를 `run.json`에 남긴다.
- 배치 전용 의존성(jump model 구현, scikit-learn 등)은 EC2 배치 환경에만 설치한다. API 이미지에는
  넣지 않는다. ARM64 휠이 없는 패키지는 쓰지 않는다.

## 9. 화면

### 9.1 정보 구조

- 메뉴는 그대로 `경제 · 매크로`(`/regime`) 하나다. 모바일 5칸과 스모크 테스트 라벨을 유지한다.
- `/regime`의 구획 버튼을 세 개로 늘린다: **경제 지표**(기본, 현행) · **국면 종합**(신규) ·
  **국면 모델**(신규). 기존 `?section=phase` 링크는 국면 종합으로 연결하고, 현행 성장×물가 4국면과
  리스크 게이지는 국면 종합 안의 Insight 자체 모델 두 개로 들어간다.
- 모델 상세: `/regime/models/[modelId]?region=kr|us&mode=realtime|revised`.
- 지역(`?region=`)과 날짜(`?date=`)는 URL에 둔다(현행 regime 화면처럼 `pushState`, 뒤로가기 동작).

### 9.2 국면 종합

자리표시 값(n, x.xx, YYYY-MM)은 배치를 보이기 위한 것이며 실제 수치가 아니다.

```text
┌ 경제 · 매크로 ──────────────────────────────────────────────────────────┐
│ [경제 지표] [국면 종합] [국면 모델]        지역 (한국) (미국)  기준일 2026-11-27 ▾ │
├───────────────────────────────────────────────────────────────────────┤
│ 경기 순환·침체      금융 스트레스     성장·물가        시장 국면      주식–채권     │
│ 신호 n / N          높음 n / N        사분면별 표 분포   강세 n / N     상관 부호     │
│ 선행 a/A · 동행 b/B  기준 YYYY-MM     기준 YYYY-MM      기준 MM-DD     기준 MM-DD     │
├───────────────────────────────────────────────────────────────────────┤
│ 국면 보드 (질문별)                                                       │
│ 모델              성격   현재 국면      점수     판정일·참조   과거 성적       등급  │
│ Sahm rule         동행   ○ 무신호      x.xx%p   MM-DD · M월   n/N · 오경보 n  F1 원문 │
│ NY Fed probit     선행   ◐ 경계        xx%     MM-DD · M월   ...            F1 원문 │
│ 경기종합지수       동행   ▼ 수축        —       MM-DD · M월   ...            F1 원문 │
│ ...                                                                    │
├───────────────────────────────────────────────────────────────────────┤
│ 국면 지도  1990 ─────────────────────────────────────────── 2026          │
│ Sahm            ··········██········█··········██······█·······          │
│ NY Fed probit   ·····▒▒▒██·····▒▒██······▒██·········▒▒▒▒▒▒▒·····        │
│ ... (열 클릭 → 그 날짜의 보드)                                             │
└───────────────────────────────────────────────────────────────────────┘
```

- 데스크톱은 tanstack 표, 모바일은 질문별 카드 목록. 국면 지도는 가로 스크롤 영역
  (`data-pull-refresh-ignore`).
- 상태는 색과 함께 기호·문자로 구분한다(○ ◐ ● ▲ ▼ 등, 색만으로 구분 금지).
- 낡은 모델은 판정일 옆에 `예약 갱신 미확인`·`기준일 미확인` 표시(ADR-0015 문구).
- 시간 여행 중에는 상단에 "2008-01-31 기준 실시간 재현 — 그때까지 공표된 값만 사용" 띠를 둔다. 그날
  `lag_rule`로 재현된 모델이 있으면 띠에 "n개 모델은 당시 공표값이 아니라 최신 수정값으로 재현"을 덧붙이고,
  해당 행을 빗금으로 표시한다.

### 9.3 국면 모델 (카탈로그)

질문·지역·충실도·증거 등급으로 거르는 카드 목록. 구현하지 않은 모델(§7.8)과 2차 자료로만 확인된 모델(§7.9)도 이유와 함께 별도 묶음으로
보여 조사 범위 전체가 보이게 한다.

### 9.4 모델 상세

백테스트 상세의 `CaseSection` 구조를 따른다.

```text
[머리] Sahm rule · Claudia Sahm (2019, Hamilton Project)   F1 원형 재현 · 원문 확인
       원문 링크 · 지역 (미국) · 갱신 월간(고용보고서 공표일)
01 지금 국면     ○ 무신호 · 0.23%p (임계 0.50) · 판정일 2026-11-07 · 참조 2026-10
02 국면의 변화   [가격(S&P 500, 로그) ──────────────]
                [실시간 ▬▬▬▬▬██▬▬▬▬▬▬█▬▬▬]   ← 판정일 기준
                [사후   ▬▬▬▬▬███▬▬▬▬▬▬▬▬▬]
                [공식   NBER 침체 음영 · 발표일 표시]     (실시간 | 사후) 토글, 기간 선택
03 판정 지표     3개월 평균 실업률, 직전 12개월 저점, 차이와 0.50 임계선 (소형 다중 차트)
04 결과          [국면별 이후 수익률] [신호 성적] [단순 규칙 검증] [실시간 대 사후] [재현 검증]
05 규칙과 한계   평이한 규칙 · 수식 · 원문 대비 차이(대체·적용) · 한계 · 출처
```

- 국면 띠와 가격·지표는 **같은 연속 시간축**을 써야 한다. 현행 `TimeSeriesChart`는 범주형 축과 고정
  투명도라 맞지 않으므로 국면 전용 차트 래퍼를 새로 만든다(가격 선 + 상태 띠 레인 + 임계선 + 공식
  음영). 구현 방식은 빌더 몫(§13)이지만 요구 조건은 이것이다: 연속 시간축 공유, 실시간·사후 두 레인,
  공식 연표 음영과 발표일 표시, 색 외 구분, 5년 초과 구간 주간 다운샘플.
- 결과 탭은 첫 화면에 숫자를 쏟지 않는다. 탭을 열 때 해당 평가만 요청하고(현행 PhasePerformance의
  지연 로딩 방식), 모든 수치 옆에 표본·기간·비용·지연을 붙인다.
- 상태 색은 질문 척도별 전용 토큰을 새로 정의한다(예: 정상·경계·신호 세 단계, `:root`와 `.light` 둘
  다). 가격 등락 의미의 `--gains`·`--losses`는 쓰지 않는다(한국 상승·하락 색 관례 결정과 얽히지 않게).
  성장·물가 사분면은 현행 `PHASE_COLORS`를 확장한다.

### 9.5 문구

- 관찰형으로 쓴다: "Sahm rule은 현재 신호를 내지 않습니다", "9개 모델 가운데 1개가 침체 신호".
  "위험하니 줄이세요" 같은 판단·권고 금지.
- 모든 숫자에 기준일·단위·표본을 붙인다. 사후 이력에는 "지금 데이터로 다시 그린 이력" 경고를 붙인다.
- 충실도 F3·F4는 머리에 대체 내역을 한 줄로 적는다(예: "원문 LEI 대신 OECD CLI 사용").

## 10. 검증

### 10.1 재현 검증 (공표 수치)

| 모델 | 재현 대상 | 허용 오차 |
|---|---|---|
| `us_sahm` | 실시간: 첫 발표 ALFRED 빈티지로 계산한 값(예: 1969-10 0.5000, 1976-11 0.5000, 1976-12 0.5333, 2024-07 0.5333, 2024-08 0.5667, 2024-09 0.5000). 대조: FRED SAHMREALTIME(예: 2024-07 0.53, 2024-08 0.57) — 연간 개정 뒤 빈티지를 쓴 달(예: 1976-12 0.47)은 사유와 함께 불일치 목록에 둔다 | 첫 발표값 소수 넷째 자리 일치, 경계값은 정확 산술; SAHMREALTIME 대조 0.01%p(목록 밖) |
| `us_nyfed_probit` | NY Fed `allmonth.xls` 확률 (예: 대상월 2024-05 70.85%) | 0.5%p |
| `us_cfnai` | Chicago Fed 공표 MA3·Diffusion과 문서의 국면 사례 | 일치 |
| `us_chauvet_piger` | Piger 실시간 발표 이력 파일 | 일치 |
| `us_kkt` | 논문의 out-of-sample 표(70% 초과 후 6개월 내 침체 77%) | 정성 일치 |
| `oecd_cli_phase` | OECD 공표 CLI 값(빈티지별) + 국면 점검: 2026-11-27 빈티지 KOR 2026-07 102.528 → 2026-10 101.978 (2026-08부터 Downturn), USA 2026-10 100.957 (Expansion). 3개월 변화 변형: US는 2007-10 빈티지에서 음으로 바뀜(OECD 비공식 정점 발표 2007-11) | 일치 |
| `kr_composite` | ECOS 순환변동치와 공식 기준순환일 대조 | 일치 |
| `kr_bok_fsi` | 보고서의 위험 구간(2008.7~2009.8, 2020.4, 2022.11~2023.1) | 일치 |
| `jpm_hmm` | J.P. Morgan 2017 보고 통계(변동성 16.8% → 11%, 최대낙폭 56.8% → 38.4%) | 정성 일치(표본 끝 미기재) |
| `jump_model` | Shu, Yu & Mulvey (2024) S&P 500 Sharpe 0.68 (1990~2023, 10bp, 1일 지연), `predict_online` 실행 기준(`predict`로 얻은 값은 비교 금지) | ±0.05 |
| `insight_phase` | 현행 `/regime/phase` 판정 (사후 모드) | 일치 |
| `oecd_sahm` | DF_SAHM 지표: US 2024-08 0.5667, KR 2026-10 −0.10. US 공표 신호 2024-04~09 — 정확 비교로 다시 계산하면 지표가 θ와 같은 2024-10·11도 경보 → 사유 "공표 0/1의 부동소수점 잔차"로 기록 | 지표 소수 넷째 자리 일치; 0/1은 사유 목록 밖 일치 |
| `lt_filter` | Lunde & Timmermann (2002판) 표 1, 명목 1885~1997 일간: (20,15) 38구간·강세 평균 119.8주·약세 42.63주; (20,10) 66; (15,15) 48; (15,10) 86 | 정성 비교(^GSPC는 1927년부터·배당 제외라 표본·입력이 다름) |
| `ps_dating` | Edwards et al. (2003, USD S&P/IFC 1975:12~2001:01): KR 강세 18.4·약세 18.1개월, US(1975~2000) 31.9·8.7개월; 레이크 범위 안 한국 전환점 P 1991:07, T 1992:07, P 1994:10, T 1998:09, P 1999:12 (T 1990:08은 첫 8개월 탐색 제외로 재현 불가) | 정성 일치(원화 KOSPI 대 USD IFC 지수; USD 대조에는 2000년 이전 원/달러 필요) |
| `dm_bear` | Cooper et al. (2004) 표 IV 24개월 규칙: 1929~1995 DOWN 131개월·UP 667개월 | Ken French 시장 수익으로 ±1개월; P1a의 ^GSPC는 정성 |
| `ghm_cycle` | 1969-01~2018-12 Mkt-RF: Bull 48.3%, Bear 16.7%, Correction+Rebound 35.0%; 다음 달 Bull→Bull 63.0%, Bear→Bear 55.0%; 시장 Sharpe 0.38, MED 0.51 (비용 전) | Ken French 자료로 소수 첫째 자리 일치(자료 개정 차이는 사유 기록); P1a의 ^GSPC 기준은 정성 |
| `cgh_state` | 1929~1995 CRSP VW: 36개월 규칙 DOWN 124개월(전체 798), 12개월 규칙 DOWN 219개월(27%) | Ken French로 ±2개월 |
| `dd_proietti` | S&P 500 2000-01-03~2023-08-30/31, τ = 65·k = 22: 약세 비중 31.66%, P(상승폭 > 0 \| 약세) 90.34%, P(낙폭 > 0 \| 강세) 80.91% | ±0.5%p (WP판 수치 — 게재본과 다르면 게재본 우선) |
| `bb_dating` | 원형: 원문 출력표 기준값(역청탄 생산 1938 12개월 이동평균 끝 292.7·294.3·300.1, 1938-10 4개월 이동평균 310.2). `oecd_simplified` 변형: OECD 공식 전환점(2019판까지)과 날짜 비교, US 정점 2007-06은 2008-01 빈티지·저점 2009-03은 2009-09 빈티지에서 처음 공식 식별. 원문 1947~67 검증치(직원 판정 국면의 90%, 대응 전환점 411개 중 394개 같은 날)는 자료 없음 | 원형 출력표 소수 첫째 자리 일치; 변형은 OECD 전환점 날짜 일치율을 보고(목표 ±2개월) |
| `us_pimco_stall` | 1960년 이후 미국 침체 9개 중 5개 포착, 8분기 안 침체 적중 약 55%(GDP)·약 70%(GDI·최종 국내수요), 2022Q2 최종 국내수요 기준 발동 | 정성 일치(PIMCO의 빈티지와 "두 분기" 해석 미기재) |
| `us_moench_stein` | 1개월 앞 AUROC: TMS 0.47, +6개월 시차 TMS 0.81, +MA-TMS 0.92 | 표본 구간을 원문에서 확인한 뒤 ±0.02; 그 전에는 정성 |
| `ssa_ms_*` | 2009-12까지 추정: 물가 정상 98%·2.62%·0.70% / 사건 95%·6.66%·1.81%; 성장 정상 90%·1.09%·0.84% / 사건 68%·−0.14%·0.96%; 주식 난기류 92%·0.65·0.28 / 90%·1.89·1.13; 통화 난기류 92%·0.88·0.33 / 68%·2.14·1.22. 사건 국면 유지확률은 고정 임계(상위 4분위)보다 높아야 함(주식 60 → 90%, 통화 47 → 68%, 물가 62 → 95%, 성장 46 → 68%) | 정성 일치(물가·성장 변환과 난기류 자산 구성 미기재) |
| `jpm_qds_*` | 2013판(1972~2012 전 표본 분위, 사후 모드): 2013-12 = 낮은 성장·매우 낮은 물가·낮은 변동성·높은 자금·시장 유동성; 표 2 상관 성장–물가 4, 성장–변동성 −38, 물가–자금유동성 −71, 변동성–시장유동성 −43, 자금–시장유동성 28. 2015판(1992~2014): 2014-12 = 중간 성장·중간 물가·낮은 변동성·높은 유동성; 표 80 상관 성장–변동성 −39, 변동성–유동성 −47, 성장–유동성 38, 물가–유동성 −28 | 정성 일치(집계·창 미기재) |
| `jpm_vix_bands` | 1991~2014 표 27: Carhart 모멘텀 초과수익 4.6%·Sharpe 0.27·최대낙폭 −57.6% → VIX 롱숏 9.9%·0.79·−21.7%, 롱 온리 8.7%·0.73·−21.7% | Sharpe ±0.05 (Ken French UMD 필요) |
| `barclays_roro` | 2023 백서 차트의 risk-off 구간(닷컴, GFC, 유럽 재정위기, 스위스 프랑 하한 폐지, COVID-19, 최근 인플레이션) | 정성 일치 |
| `robeco_dsaa` | 원문(1948~2007, 전 표본·ISM 포함): 국면 230/95/238/144개월, NBER 수축 114개월 중 101개월이 침체 국면, 합성 지표 범위 +1.8(1965)~−5.0(1982), 2007년 말 수준·변화 모두 음(침체); 입력 평균(σ) Baa−Aaa 96.1bp(42.5), E/P 7.2%(3.1), 실업률 5.6%(1.5) | 입력 통계는 소수 첫째 자리 일치; 국면 수는 정성(ISM 없는 3입력판) |
| `man_stagflation` | 7개 에피소드 연율 물가: 1918-08~1919-03 11.4%, 1957-08~1958-04 3.2%, 1969-12~1970-11 5.6%, 1973-11~1975-03 10.8%, 1980-01~1980-07 13.8%, 1981-07~1982-11 5.7%, 1990-07~1991-03 5.3% | ±0.1%p — 시작·끝 관례를 이 값으로 고정 |
| `barclays_sb_infl` | 미국 주식–채권 36개월 상관이 2022년 양으로 바뀐 뒤 2025-02 자료까지 양 | 정성 일치 |
| `aqr_infl_news` | 1972~2021: 물가 뉴스 지표에 대한 베타 주식 −2.2·채권 −1.3; 60/40과 지표의 상관 −0.27(실질수익 바구니 20% 편입 시 −0.05) | 정성 일치(z 창·초기 예측 채움 미기재) |
| `invesco_cycle` | 2026-10-31 자료: 글로벌 Slowdown 7개월째, 글로벌 LEI 추세 위 10개월째, EM·중국 Contraction | 정성 일치(후원사 판독, 대체 입력) |
| `ss_quiet_turbulent` | 원문 표 10 계수(c1 0.935, φ1 −0.342, c2 −0.265, φ2 −0.513, σ² 0.653, p11 0.174, p22 0.768)와 Merton 점수 1.28 — 원문과 같은 1986~1999 주식·국채 8개 자료로 | 정성 일치(자료 출처 차이) |
| `spdji_veqtor_vol` | 방법서의 RV 5구간 × IVT 3상태 배분표와 손절 규칙(단위 테스트로 표 그대로 재현) | 일치 |
| `blk_rti` | 원문 지도의 2020-04(극단적 음)·2020-12(높은 양)·2021-10(높은 양) 위치 | 부호·상대 순서 일치 |
| `turbulence` | Windham 2008 월간 지수: 1987-10 45.62, 중앙값 3.50, 2007-08 3.49; 2008-10 일간 임계(10%·15%·20%) 미국 업종 15.99·14.53·13.44, 통화 14.68·13.29·12.24 | 정성 일치(자산 구성 차이 — Ken French 업종·FRED 환율) |
| `jpm_gtm_monitor` | Guide to the Markets – Asia 2Q 2024(2024-03-31 자료): 소득·가계 고용·실질 도소매 판매·산업생산 4개 깃발, 비농업 고용·실질 소비는 무깃발 | 깃발 6개 일치(변환·시작월 두 해석 중 하나 이상); 불일치 해석은 사유와 함께 기록 |
| `jpm_mkt_implied_spx` | J.P. Morgan 2022-05: S&P 500 −18% ≈ 반영률 70% | ±3%p(기준점 해석 차이) |

재현 픽스처는 작은 발췌만 레포에 커밋한다. 원문 표본 끝이 불명확하거나 데이터가 달라 정확 재현이
불가능한 모델은 "정성 일치"로 두고 그 이유를 명세에 적는다.

### 10.2 누수 가드 (`server/tests/regimes/leakage/`)

레지스트리의 모든 모델에 같은 테스트를 파라미터로 돌린다.

1. **절단**: 여러 절단일 t마다 t 이후 자료를 지운 실행과 전체 실행의 t 이전 판정이 같다.
2. **교란**: t 이후 자료를 무작위로 바꿔도 t 이전 판정이 같다. 순위·부호·argmax 기반 판정도 포함한다.
3. **빈티지 선택**: 실시간 모드가 판정일보다 늦은 `realtime_start`를 읽지 않는다.
4. **발표 시차**: `lag_rule` 시리즈가 규칙보다 이른 날에 쓰이지 않는다.
5. **라벨 발표일**: 공식 연표 라벨이 발표일 전에 쓰이지 않는다.
6. **평가 정렬**: 이후 수익률이 판정 다음 거래일부터 시작한다(같은 날 종가 체결 금지).
7. **실시간 추론**: 추정형 모델의 추론 함수가 판정일 이후 행을 읽지 않는다(예: `jumpmodels`의 `predict()`
   금지, `predict_online()`만). 양쪽 자료를 쓰는 연표 규칙(`ps_dating`, `bb_dating`, `dd_proietti`,
   `lt_filter`의 소급)은 실시간 이력에서 판정일까지의 자료로 다시 돌린 결과만 쓴다.

`server/tests/test_return_integrity.py`의 미래 꼬리 교란 방식을 확장해 쓴다. 가드가 없는 모델은
레지스트리에 등록할 수 없다(등록 테스트가 막는다).

### 10.3 그 밖의 테스트

- 모델 규칙 단위 테스트(합성 입력, 경계값), 엔진 증분·재구축·체크포인트 테스트, 평가 계산 테스트(비용·
  지연 적용, 부트스트랩 결정성).
- 라우터 테스트(빈 산출물·낡은 산출물·정상), 템플릿 계약 테스트(IAM 범위).
- 클라이언트: 스모크 픽스처에 `/regimes/*` 경로와 empty·stale·error 모드 추가, 딥링크·새로고침·
  뒤로가기, 390·320px 가로 스크롤 없음, 다크·라이트 캡처, `{}` 응답에도 렌더링.
- 운영 확인: EC2 야간 5회 연속 정상, `data_status`·Data Trust 표시, 회차 시간 사용량.

## 11. 단계와 완료 기준

| 단계 | 내용 | 완료 기준 |
|---|---|---|
| **P0 기반** | Insight: 기준 연표, pit 층, 레지스트리 골격, 엔진 증분·재구축, 누수 가드 틀, 평가 규약 ADR, 비공개 원칙 ADR | 가드 틀이 시험 모델 하나로 통과, ADR 확정 |
| **P0a 작은 데이터 PR** (quant-data) | OECD CLI KOR 복구(즉시), `^GSPC` 장기 일간 이력(현재 update가 모든 종목을 2006년부터 다시 받고 최신 스냅샷만 남기므로 **종목별 시작일 지원 코드 변경**이 필요), 무위험 금리(TB3MS·DTB3 장기 시작, ECOS CD 91일) | `/regime/kr`의 CLI KOR가 최신, `^GSPC` 1927년~·CD 91일 커버리지 확인 |
| **P0b 큰 데이터 PR** (quant-data, 병행) | FRED 시리즈·장기 시작일, ALFRED 빈티지와 as-of 조회(새 ADR — 관측별 첫 발표일 조회 포함, 감사 F3(b)), OECD 개정 이력, ECOS 추가 표(다중 항목 표 지원 확장 포함), BIS, 기관 공개 파일, 금융불안지수, Ken French | 커버리지 보고서 |
| **P1a 시장 국면 먼저** | P0a 뒤: `lt_filter`(원문 변형 4개), `ps_dating`, `jpm_hmm`, `dm_bear`, `tsmom`, `ghm_cycle`, `cgh_state`, `dd_proietti`(KOSPI 1990~·S&P 500), `insight_phase`·`insight_gauge` 이전 + 국면 종합(S1·S2·S3) + 국면 모델 + 모델 상세(지금·변화·지표·규칙) + 평가 E1·E2·E3·E6 + `regime_asset_perf` 귀속 시차 수정 | P1a 모델 재현 검증 통과(`ps_dating`의 한국 비교는 1990-09 이후 전환점만, 원화 KOSPI와 USD 지수 차이로 정성 비교; `ghm_cycle`·`cgh_state`·`dm_bear`의 원문 수치 재현은 Ken French 자료(P0b) 뒤 — P1a에서는 ^GSPC·TB3MS 기준 정성 비교), 가드 통과, EC2 야간 5회 연속 정상, 스모크 통과 |
| **P1b 경기·스트레스** | quant-data P0 데이터가 들어온 뒤: 미국 규칙·공표값형(Sahm, probit, CFNAI, Chauvet–Piger, GDP 지표, SOS, NFCI, STLFSI), 한국(경기종합지수, 금융불안지수), OECD CLI 4국면(실제 빈티지, 잠정 표시·3개월 변화 변형), OECD Sahm(공표 지표로 정확 비교). 함께: `insight_phase`·`insight_gauge`의 CPI·실업률 발표 시각을 ALFRED 첫 발표일로(감사 F3(b)), CLI 공표 시점을 시기별 규칙과 예외표로(감사 F3(a)) 바꾸고 버전을 올려 재구축(§8.2 시점 규칙) | 같은 기준 |
| **P2 결과와 시간 여행** | P2 모델 42개 + E4·E5 + 시간 여행(S4) + 실기록 원장 화면 표시. 경기: KKT, EBP, `jpm_gtm_monitor`, `jpm_mkt_implied_spx`, `us_pimco_stall`, `us_moench_stein`, `ssa_ms_growth`, `bb_dating`. 스트레스: Turbulence·Absorption·MSCI risk·OFR·BIS 갭·`kr_bok_fvi`, `ssa_ms_eqturb`·`fxturb`, `barclays_roro`, `jpm_vix_bands`, `spdji_veqtor_vol`, `jpm_qds_vol`·`funding`. 성장·물가: `ml_clock`, `msci_cycle`, `spdji_cycle`, `blk_dynfactor_cycle`, `gs_canopy`, `verdad_hy`, `cfm_inflation`, `man_inflation`, `ssa_ms_inflation`, `jpm_qds_growth`·`infl`, `barclays_gi`, `man_stagflation`. 주식–채권: `sb_corr`, `man_fire_ice`, `barclays_sb_infl`, `aqr_infl_news`. 시장: jump model, `citi_das_regime`. 심리: `kr_sentiment`, `blk_rti`. 붙이는 순서는 규칙형 → 공표값형 → 추정형 | 같은 기준 + 첫 성과 수치 leak audit 통과와 `strategy-report` 보고 |
| **P3 종합 심화** | 확산지수(S5), 유사 시기(S6), 공표 모델 재추정(Chauvet–Piger MS 동적요인), 새 원천이 필요한 모델(`robeco_dsaa` — Shiller E/P, `jpm_qds_mktliq` — Pástor–Stambaugh), `us_forward_spread`, `invesco_cycle`, `ss_quiet_turbulent`, 위험선호 계열(`hsbc_roro`, `kp_risk_appetite_rank`, `bbk_risk_appetite`), GSADF·sparse JM, §7.9 후보 가운데 원문으로 규칙이 확인된 것 | 같은 기준 |

## 12. 위험과 미결

| 위험 | 대응 |
|---|---|
| 한국 공식 지표에 빈티지가 없다 (경기종합지수·금융불안지수·심리지수) | 실시간 재현은 `lag_rule`로 표시하고, 레이크 스냅샷 시작일(2026-07)부터 진짜 빈티지로 바뀐다. OECD CLI만 2006년부터 진짜 빈티지 |
| 미국 거시 빈티지 수집(ALFRED)이 quant-data의 새 기능이다 | P1a를 먼저 내 기다리는 동안에도 쓸 수 있게 하고, ALFRED 수집은 시리즈 목록을 좁혀(§8.2) 한 번 백필 후 매일 덧붙인다 |
| 회차가 몰린 21:00에 새 수집과 엔진이 더해진다 | ALFRED·OECD 개정 백필은 일회성 수동 실행으로 분리하고, 야간에는 증분만 돈다 |
| 뉴스심리지수 이력이 2026-09에 새 모형으로 통째로 교체됐다 | 교체 전 구간은 사후 값으로만 표시 |
| 라이선스 입력(HY OAS 장기, LEI, ISM) | GZ 스프레드·OECD CLI 등으로 대체하고 F3 표시 |
| 모델 수가 많아 화면이 무거워진다 | 질문별 묶음, 지역 필터, 결과는 탭을 열 때 요청, 서버 다운샘플 |
| 보드를 매매 신호로 읽는 오해 | 관찰형 문구, 권고 금지, E4를 "측정 도구"로 명시 |
| EC2 회차 예산이 이미 빠듯하다 (90분 중 68~76분 사용) | 야간은 4분 상한 증분만, 시간이 없으면 건너뛰고 미갱신 표시, 재구축은 토요일 재구축 회차(§8.8) |
| 과거 공표 일정이 지금의 고정 시차 규칙보다 늦은 달이 많다 (미국 CPI·실업률 — ALFRED 첫 발표일·BLS 원본과 대조; OECD CLI — 2020-02분까지 두 달 뒤 공표, 4차 조사) | 빈티지 구간은 ALFRED 첫 발표일, CLI는 시기별 규칙과 예외표, 그 전 구간은 보수 규칙 또는 레인 시작 늦춤(§8.2 시점 규칙). 고치기 전(P1b 전)의 `insight_phase`·`insight_gauge` 실시간 이력에서 그 달들은 누수 구간으로 보고 성과 수치에 쓰지 않는다 |
| 4차 조사 뒤에도 남은 열린 항목으로 카탈로그가 바뀐다 (Kritzman–Li 2010·KPT 2012 FAJ 본문 — CFA 회원 전용, 단순화 BB의 끝 처리, Invesco 세 창 길이 — 공표 이력에 맞춤, CLI 2000·2002~2004년 공표일). Kritzman–Li 분위·창, Bry–Boschan 계산 세부, OECD 검열(원 BB 5/15와 단순화 BB 9/24는 다른 절차), State Street 임계는 4차 조사로 확인해 반영 | 남은 값은 설계 판단으로 표시해 명세에 두고, 확인되면 버전을 올려 재구축 |
| quant-data와 Insight의 qdata 버전이 셋(Lambda 고정본, CI main, EC2 main)으로 갈린다 | 엔진은 EC2에서만 돌고 API는 산출물만 읽으므로 새 loader는 EC2 경로에만 필요. Lambda 고정본 갱신은 별도 판단 |

## 13. 빌더에게 맡기는 것

- 모델별 파일 분할, 내부 함수 구조, 캐시 방식.
- HMM 구현 선택(검증된 라이브러리 또는 자체 EM), jump model은 저자 공개 구현을 쓸지 이식할지 — 단
  ARM64 설치 가능성과 §10.1 재현을 만족해야 한다.
- 국면 차트 래퍼의 구현 방식(Recharts 확장 또는 SVG), 표 컴포넌트 세부.
- 산출물 파티션 세부와 다운샘플 방법.
- ECOS 시리즈 코드·FRED 시리즈 목록의 최종 확정(§8.2는 출발점).

## 14. 결정 필요와 이 설계의 판단

### 결정 필요 (사용자)

없음. 남아 있던 재구축 실행 위치는 2026-11-30에 정했다(아래).

### 사용자가 정한 것

- (2026-11-27) 국내 학술지(KCI)와 국내 연구 논문·보고서는 다루지 않는다. 한국 시장은 계속 다루며, 근거는
  공식 지표(국가데이터처·한국은행), 국제기구(OECD·BIS·IMF), 한국을 다룬 유명 기관 자료, 한국이 표본에 든 국제
  학술지·NBER 연구에서 가져온다(§6.5).
- (2026-11-27) 접근 허용 범위: 계정(로그인)이 필요한 자료를 빼고는 브라우저 접근과 AI 분석이 허용된다.
  사용자는 고객 포털·학술지 계정이 없다.
- (2026-11-30) **재구축은 토요일 EC2 재구축 회차에서 돌린다.** 첫 전체 구축과, 모델을 붙이거나 규칙을 고칠 때의
  재구축(예상 30~60분, 대부분 추정형 모델의 walk-forward 재추정)은 야간 회차(90분 중 68~76분 사용)에 넣지 않는다.
  토요일 1회, 60분 상한으로 재구축 대기 모델만 처리하고, 대기 모델이 없으면 바로 끝난다(§8.8). 고르지 않은 안:
  필요할 때 EC2 수동 실행(모델을 붙일 때마다 사람이 실행), worker 계산 후 맥북 검증·발행(`app/` 발행 경로 신설 필요).

### 이 설계의 판단

아래는 모두 이 설계의 판단이다.

1. 국면 정보는 Insight-Invest 안에만 두고 ai-company 브리핑·뉴스레터·매매 신호로 내보내지 않는다.
2. 평가용 단순 규칙(E4)은 측정 도구이고, 포트폴리오·리밸런싱에 연결하지 않는다.
3. 한국 적용(F4)은 원문 모수 그대로 이전만 하고, 한국 데이터로 다시 추정하지 않는다.
4. 엔진은 Insight-Invest에, 수집은 quant-data에 둔다(두 레포 PR).
5. 기존 `/regime` 화면의 기본 구획(경제 지표)과 딥링크를 유지하고, 경기 국면 · 위험 구획은 국면 종합으로
   흡수한다.
6. 첫 화면은 새 데이터가 필요 없는 시장 국면 모델과 현행 자체 모델로 먼저 내고(P1a), 경기·스트레스
   모델은 quant-data 수집이 들어오는 대로 붙인다(P1b). 한국·미국을 처음부터 함께 낸다.
7. 멈춰 있는 OECD CLI 한국 값 복구는 이 기능과 별개로 바로 고칠 가치가 있다(P0a 첫 작업).
8. 빈티지가 없는 구간(`lag_rule`)은 평가를 따로 계산해 별도 표로만 보이고, 과거 성적 배지에는 실제 빈티지·
   시장 가격 구간만 쓴다(§8.4 E0). 한국 공식 지표의 진짜 빈티지는 국가데이터처 월간 보도자료의 최초
   발표치로 복원할 수 있지만 수집 작업이 커서 P3 후보로 둔다.
9. P1a는 새 데이터가 전혀 없이는 재현 검증을 할 수 없어(S&P 500 장기 이력, 무위험 금리) 작은 quant-data
   PR(P0a)을 먼저 받는다. 대용 데이터로 먼저 내지 않는다.
10. 주식–채권 상관(Q5) 모델의 단순 규칙 검증은 주식 비중이 아니라 방어 자산(국채 ↔ 현금)을 바꾸는 규칙으로
    한다(§8.4 E4).
