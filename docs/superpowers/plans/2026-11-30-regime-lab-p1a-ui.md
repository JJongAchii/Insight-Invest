# 국면 모델 랩 P1a — 화면 (국면 종합 · 국면 모델 · 모델 상세) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `/regime` 화면에 세 가지를 더한다.
- **국면 종합:** 질문별 요약, 국면 보드, 국면 지도.
- **국면 모델:** 구현·미구현 모델 카탈로그.
- **모델 상세** `/regime/models/[modelId]`: 지금 국면, 국면의 변화, 판정 지표, 결과, 규칙과 한계.

P1a 백엔드의 `/regimes` API를 읽는다. 기존 경제 지표와 딥링크, 스모크 테스트 문자열은 깨지 않는다.

**Architecture:**
- 모든 페이지는 클라이언트 컴포넌트이고 데이터는 기존 RTK Query 한 슬라이스(`client/src/state/api.ts`)로 `/api/backend/regimes/*`를 부른다.
- 화면 코드는 모델마다 따로 쓰지 않는다. 명세(`spec`)와 API 응답만으로 그린다.
- 국면 띠는 새 차트 래퍼(Recharts 3 숫자형 시간축)로 그린다. 가격·두 레인·공식 음영이 같은 연속 시간축을 쓴다.
- 테스트 가능한 순수 로직은 `.mjs`로 두고 `node:test`로 시험한다(기존 `pullToRefresh` 패턴).
- 화면은 Playwright 스모크 스크립트로 검증한다(기존 `*.smoke.mjs` 패턴).

**Tech Stack:** Next 16.3.3, React 19.2.8, Recharts 3.10.1, RTK Query 2.12, @tanstack/react-table 8.21, Tailwind 3.4, Playwright 1.63(라이브러리), node:test.

**Spec:** `docs/superpowers/specs/2026-11-27-regime-model-lab-design.md`. 구현하는 곳은 다음과 같다.
- §9.1 정보 구조
- §9.2 국면 종합(S1·S2·S3. 시간 여행 S4는 P2)
- §9.3 국면 모델
- §9.4 모델 상세
- §9.5 문구
- §10.3 클라이언트 테스트

**API 계약:** `docs/superpowers/plans/2026-11-30-regime-lab-p1a-backend.md`의 "API 계약" 절이 정본이다. 이 계획의 타입은 그 절을 그대로 옮긴다.

**계획 묶음:** 4/4이고, 3/4 백엔드 병합 뒤에 진행한다. 스모크는 백엔드를 fixture로 가로채므로 3/4와 병렬로 만들 수 있다. 병합은 3/4 뒤에 한다.

**Repo·브랜치:** Insight-Invest `feat/regime-lab-p1a-ui`

## Global Constraints

- `client/AGENTS.md`의 경고대로 이 Next는 학습 자료와 다를 수 있다. 라우트·`use(params)`·`PageProps` 사용 전에 `client/node_modules/next/dist/docs/`에서 해당 항목을 읽는다.
- **화면 구조:**
  - 메뉴는 `경제 · 매크로`(`/regime`) 하나다. 모바일 하단 내비 5칸과 라벨(브리핑·공모주·뉴스·한국 시장·경제)을 바꾸지 않는다.
  - 새 화면은 모두 `/regime` 아래다. `isActiveRoute`가 접두어로 맞추므로 `/regime/models/...`도 경제로 강조된다.
- **구획 URL:**
  - `?section=indicators`(기본, 현행) · `phase`(**국면 종합**, 기존 링크 유지) · `models`(**국면 모델**)
  - 국면 종합·국면 모델·모델 상세의 지역은 `?region=kr|us`(기본 `us`)다. 경제 지표의 `?country=`는 그대로 둔다.
  - 모델 상세는 `?region=&mode=realtime|revised`(기본 realtime)다.
  - 모두 `history.pushState`로 바꾸고 뒤로가기가 동작한다.
- **문구(§9.5):**
  - 관찰형 한국어로 쓰고 판단·권고 문구를 금지한다("매수·회피·줄이세요" 등).
  - 모든 숫자에 기준일·단위·표본을 붙인다.
  - 사후 레인에는 "지금 데이터로 다시 그린 이력"을 붙인다.
  - F3·F4는 머리에 대체 내역 한 줄을 적는다.
  - `lag_rule` 구간은 빗금이고 "당시 공표값이 아니라 최신 수정값으로 재현"이라고 적는다.
- **색:**
  - 상태는 색과 함께 기호·문자로 구분한다(명세 `symbol`, 색만으로 구분 금지).
  - `--gains`·`--losses`를 쓰지 않는다.
  - 순서형 척도는 단일 색상 강도(Task 2 토큰)로, 성장·물가는 기존 `PHASE_COLORS`로 그린다.
- **견고성:** 모든 새 컴포넌트는 `{}`·`available:false`·오류 응답에서 깨지지 않는다(스모크가 모르는 경로에 `{}`를 준다). 390·320px에서 가로 스크롤이 없어야 하고 국면 지도만 내부 가로 스크롤이다(`data-pull-refresh-ignore`).
- **결과 수치:** `evaluation.guard.status !== "measured"`면 E2·E3 칸에 숫자를 그리지 않고 "미측정 — 누수 감사 전"을 쓴다.
- **검증 명령**(모두 `client/`에서):
  - `npm run lint`
  - `npx next typegen && npx tsc --noEmit`
  - `node --test tests/regimeScale.test.mjs`
  - 스모크는 메모 `insight-invest-local-ui-check` 절차대로 격리 복사본에서 빌드한다. `SITE_ACCESS_HASH`를 build·start 양쪽에 주고 `PORT=3107`로 띄운다.
    - `UI_OUTPUT_DIR=<dir> node tests/regimeLab.smoke.mjs`
    - `node tests/marketExperience.smoke.mjs`
  - Orca 워크트리의 `client/.next`에서 직접 build하지 않는다(다른 세션의 `next start`가 쓸 수 있다).
- 커밋은 conventional commits + 한국어다.

## Review Focus

1. **`{}` 응답.**
   - 스모크의 기존 fixture는 `regimes/*`를 모르므로 `{}`를 준다. 국면 종합이 빈 상태로 그려지고 페이지 오류가 0이어야 한다.
   - 기존 marketExperience 스모크가 이 경로를 지나간다.
   - 테스트: Task 9 `"phase section survives {} responses"`.
2. **모바일 320px의 넓은 표.** 보드는 데스크톱 표와 모바일 카드로 갈린다. 국면 지도는 내부 스크롤이라 문서 가로 스크롤이 생기지 않는다. 테스트: Task 9 `noOverflow` 4곳.
3. **딥링크·새로고침·뒤로가기.** `/regime/models/lt_filter?region=kr&mode=revised`로 바로 들어가 새로고침하면 같은 상태다. 레인 토글 뒤 뒤로가기하면 이전 mode다. 테스트: Task 9.
4. **재계산 대기·실패 단위.** 보드 행이 직전 상태를 보이면서 "재계산 대기"나 "갱신 실패" 배지를 단다. 상세는 `available:false`의 `detail`을 보인다. 테스트: Task 9 stale 모드.
5. **기존 문자열 고정.** marketExperience 스모크의 "성장·물가와 위험 압력"은 국면 종합의 Insight 자체 모델 카드 제목으로 남는다. 버튼 이름은 "경기 국면 · 위험"에서 "국면 종합"으로 바뀌므로 그 스모크도 같은 커밋에서 고친다. 테스트: Task 3.

---

### Task 1: API 타입과 RTK 엔드포인트

**Files:**
- Modify: `client/src/state/api.ts`
  - 타입: 기존 regime 타입 근처(약 1538~1625행)에 둔다.
  - 엔드포인트: `endpoints` 블록(약 2100~)에 넣는다.
  - 훅: `export const { … } = api`(약 2691~2786행, regime 2705~2710 다음)에 더한다.

**Interfaces:**
- Produces:
  - 타입: 백엔드 계획 "API 계약"의 `RegimeBoard`·`QuestionSummary`·`QuestionScaleJson`·`BoardRow`·`RegimeCatalog`·`RegimeModelDetail`·`RegimeSeries`·`Lane`·`Span`·`RegimeEvaluation`·`RegimeMap`과 `RegimeUnavailable = { available: false; reason: string; detail: string }`.
    - 모델 상세의 척도 정의는 `spec.scale`(P0 `ModelSpec.to_json`)이다.
  - 각 응답 타입은 `X | RegimeUnavailable`이다.
  - 엔드포인트 6개:
    - `fetchRegimesBoard: builder.query<RegimeBoard | RegimeUnavailable, { region: "kr" | "us" }>` → `regimes/board?region=`
    - `fetchRegimesCatalog: builder.query<RegimeCatalog | RegimeUnavailable, void>`
    - `fetchRegimeModel: builder.query<RegimeModelDetail | RegimeUnavailable, { id: string; region: "kr" | "us" }>`
    - `fetchRegimeModelSeries: builder.query<RegimeSeries | RegimeUnavailable, { id: string; region: "kr" | "us"; mode: "realtime" | "revised"; from?: string; to?: string }>`
    - `fetchRegimeModelEvaluation: builder.query<RegimeEvaluation | RegimeUnavailable, { id: string; region: "kr" | "us" }>`
    - `fetchRegimesMap: builder.query<RegimeMap | RegimeUnavailable, { region: "kr" | "us"; question: string }>`
  - 훅은 `useFetchRegimesBoardQuery` 등이다. 기존 명명 규칙을 따른다.
  - 타입 가드 `isAvailable<T extends { available: true }>(x: T | RegimeUnavailable | object | undefined): x is T`. 위치는 `client/src/lib/regimeScale.mjs`가 아니라 `api.ts` 아래 타입 영역이다. `{}`도 false로 판정한다.
- [ ] **Step 1: 작성.**
- [ ] **Step 2: 확인.** Run: `cd client && npm run lint && npx next typegen && npx tsc --noEmit`. Expected: 오류 없음.
- [ ] **Step 3: 커밋** — `feat(client): /regimes API 타입과 RTK 엔드포인트`

### Task 2: 상태 토큰과 척도·레인 순수 함수

**Files:**
- Modify: `client/src/app/globals.css`
  - `:root`(26~82행)와 `.light`(84~131행)에 토큰을 더한다.
  - 사용처 클래스 `.regime-level-0/1/2`, `.regime-hatch`를 추가한다.
- Create: `client/src/lib/regimeScale.mjs`
- Create: `client/tests/regimeScale.test.mjs`
- Modify: `client/package.json` — `"test:regime-scale": "node --test tests/regimeScale.test.mjs"`

**Interfaces:**
- Produces:
  - 토큰:
    - `--regime-hue`: 다크 `#f97316`, 라이트 `#c2410c`
    - `--regime-level-0`: `color-mix(in srgb, var(--regime-hue) 30%, var(--surface))`
    - `--regime-level-1`: 60%
    - `--regime-level-2`: 100%
    - `--surface` 토큰 이름은 `globals.css`의 실제 표면 토큰으로 맞춘다.
  - 순서형 척도(Q1·Q2·Q4·Q5·Q6)의 색은 level-0 = risk_on, level-1 = middle, level-2 = risk_off다. 성장·물가(Q3)는 `client/src/app/regime/phases.ts`의 `PHASE_COLORS`이고 code를 소문자로 맞춘다.
  - `regimeScale.mjs` exports:
    - `levelIndex(scale /* QuestionScale json */, scaleValue) -> 0 | 1 | 2 | null`
    - `stateStyle(question, scale, scaleValue) -> { className: string, symbol: string, label: string }`
    - `lanesToAreas(lanes, { from, to }) -> { x1: number, x2: number, scaleValue: string, hatched: boolean }[]`
      - 날짜 → epoch ms다.
      - 구간을 [from, to]로 자른다.
      - `flags`에 `lag_rule`이 있거나 `vintage_segments`가 lag_rule이면 hatched다.
    - `decisionDay(iso) -> "YYYY-MM-DD"`(KST 판정 시각에서 날짜만)
    - `unitStatusLabel(status) -> string`
      - `rebuild_pending` → "재계산 대기"
      - `checkpoint` → "재계산 중 — 이어서 진행"
      - `failed` → "갱신 실패 — 이전 판정"
      - `input_missing` → "입력 자료 없음"
      - `skipped_budget` → "예약 갱신 미확인"(ADR-0015 문구)
      - `ok` → ""
- [ ] **Step 1: 실패하는 테스트** — `client/tests/regimeScale.test.mjs`

```js
import test from "node:test";
import assert from "node:assert/strict";
import { decisionDay, lanesToAreas, levelIndex, unitStatusLabel } from "../src/lib/regimeScale.mjs";

const market = { levels: [{ code: "bull" }, { code: "uncertain" }, { code: "bear" }],
                 risk_off: "bear", middle: "uncertain", risk_on: "bull" };

test("level index follows polarity", () => {
  assert.equal(levelIndex(market, "bull"), 0);
  assert.equal(levelIndex(market, "bear"), 2);
  assert.equal(levelIndex({ levels: [], risk_off: null }, "goldilocks"), null);
});

test("lanes clip to window and keep hatch", () => {
  const areas = lanesToAreas(
    [{ start: "2020-01-01", end: "2020-03-31", state: "bear", scale_value: "bear", flags: ["lag_rule"] }],
    { from: "2020-02-01", to: "2020-12-31" });
  assert.equal(areas.length, 1);
  assert.equal(areas[0].x1, Date.parse("2020-02-01"));
  assert.equal(areas[0].hatched, true);
});

test("decision day drops time and status labels are observational", () => {
  assert.equal(decisionDay("2008-11-01T07:00"), "2008-11-01");
  assert.equal(unitStatusLabel("rebuild_pending"), "재계산 대기");
});
```

- [ ] **Step 2: 실패 확인 → 구현 → 통과 확인.** Run: `cd client && npm run test:regime-scale`.
- [ ] **Step 3: 커밋** — `feat(client): 국면 상태 토큰(단일 색상 강도)·척도·레인 순수 함수`

### Task 3: `/regime` 구획 세 개와 기존 스모크 갱신

**Files:**
- Modify: `client/src/app/regime/page.tsx`
  - 15~17행 `section` 해석에 `models`를 더한다.
  - 33~70행 구획 버튼을 세 개로 늘린다.
  - 국면 종합 구획은 기존 phase 구획 내용(Insight 자체 모델)과 Task 4의 `RegimeSynthesis`를 함께 담는다.
- Create: `client/src/lib/urlQuery.ts`
  - `pushQuery(values: Record<string, string | null>): void`
  - `null`이면 키를 지우고 바뀐 경우에만 `pushState`한다(`insight/page.tsx:82-88` 가드와 같다).
- Modify: `client/tests/marketExperience.smoke.mjs`(약 351행): `"경기 국면 · 위험"` 클릭을 `"국면 종합"`으로 바꾼다.

**Interfaces:**
- Produces:
  - 구획 버튼: `<div className="segmented-control" aria-label="경제 분석 항목">` 안의 `aria-pressed` 버튼 세 개, 라벨 `경제 지표` · `국면 종합` · `국면 모델`.
  - `section`: `indicators`(기본) | `phase` | `models`
  - `region`: `kr` | `us`(기본 `us`). 국면 종합·국면 모델에서 `filter-chip` 두 개 "한국" · "미국"(`aria-pressed`)으로 바꾼다.
  - 기존 phase 구획의 카드 제목 **"성장·물가와 위험 압력"**은 국면 종합 안 "Insight 자체 모델" 카드로 그대로 남긴다.
- [ ] **Step 1: 구현.**
- [ ] **Step 2: 확인.** 아래를 실행한다.
  - `npm run lint && npx next typegen && npx tsc --noEmit`
  - 격리 빌드
  - `UI_OUTPUT_DIR=/tmp/regime-ui node tests/marketExperience.smoke.mjs`
  - Expected: `/regime` 케이스를 포함해 모두 통과하고 nav 라벨 단언도 통과한다.
- [ ] **Step 3: 커밋** — `feat(regime): 경제 화면 구획에 국면 종합·국면 모델 추가 (section=phase 링크 유지)`

### Task 4: 국면 종합 — 질문별 요약(S1)·보드(S2)·지도(S3)

**Files:**
- Create: `client/src/app/regime/synthesis/RegimeSynthesis.tsx`
- Create: `client/src/app/regime/synthesis/QuestionSummaryStrip.tsx`
- Create: `client/src/app/regime/synthesis/RegimeBoardTable.tsx`
- Create: `client/src/app/regime/synthesis/RegimeBoardCards.tsx`
- Create: `client/src/app/regime/synthesis/RegimeMap.tsx`
- Modify: `client/src/content/indicatorHelp.ts`. 키 `regime.synthesis`, `regime.board`, `regime.map`을 추가한다.

**Interfaces:**
- Consumes: `useFetchRegimesBoardQuery`(척도 정의는 응답의 `scales`), `useFetchRegimesMapQuery`(`scale`), `regimeScale.mjs`, `Card`, `StatTile`, `.metric-strip`, `LoadingState`·`ErrorState`·`EmptyState`, `InfoTip`
- Produces:
  - `RegimeSynthesis({ region }: { region: "kr" | "us" })`
  - **S1:** `.metric-strip` 안 질문별 타일. 백엔드 `summaries`의 질문만 그린다.
    - Q4: `"강세 {bull} · 불확실 {uncertain} · 약세 {bear} / {n_models}"`, 아래 줄 `기준 {latest_decision 날짜}`
    - Q2: `"높음 {high} / {n_models}"`
    - Q3: 사분면별 개수
    - `excluded`가 있으면 `"집계 제외 {n}개"`와 InfoTip에 사유를 단다.
  - **S2:**
    - md 이상은 tanstack 표다(`PortfolioTable.tsx` 패턴). 열: 모델 · 성격 · 현재 국면(기호+라벨) · 점수 · 판정일·참조 · 과거 성적 · 등급.
    - md 미만은 질문별 카드 목록이다.
    - 행·카드는 `/regime/models/{id}?region=` 링크다.
    - `unit_status`가 ok가 아니면 `unitStatusLabel`을 배지로 단다.
    - `vintage_quality === "lag_rule"`이면 `.regime-hatch` 배경과 "최신 수정값 재현" 문구를 단다.
  - **S3:**
    - 국면 지도는 질문 선택 `segmented-control`(보드에 있는 질문만)과 SVG 격자다. 행 = 모델, 열 = 월, 칸 = 척도 강도 클래스 + 기호(칸이 12px 이상일 때만 기호).
    - 공식 침체와 약세장은 열 배경 음영이다.
    - 컨테이너는 `overflow-x-auto data-pull-refresh-ignore`다.
    - 칸 `title` 형식은 `"{모델} {YYYY-MM} {라벨}"`이다.
    - 열 클릭(시간 여행)은 P2라 이번엔 없다.
  - 빈 상태:
    - 보드가 `available:false`면 `EmptyState title="국면 보드를 아직 만들지 않았습니다" hint={detail}`
    - `{}`이면 같은 빈 상태다.
  - 관찰형 요약 문장: `"시장 국면 모델 {n_models}개 가운데 {bear}개가 약세"`. 판단 문구는 쓰지 않는다.
- [ ] **Step 1: 구현.** 표·카드 분기는 CSS(`hidden md:block` / `md:hidden`)로 한다.
- [ ] **Step 2: 확인.** lint·tsc를 돌리고, Task 9 스모크의 "국면 종합" 케이스를 먼저 작성해 실행한다. 이 Task는 스모크가 주 검증이다.
- [ ] **Step 3: 커밋** — `feat(regime): 국면 종합 — 질문별 요약·국면 보드(표/카드)·국면 지도`

### Task 5: 국면 모델 — 카탈로그

**Files:**
- Create: `client/src/app/regime/catalog/RegimeCatalog.tsx`

**Interfaces:**
- Consumes: `useFetchRegimesCatalogQuery`
- Produces:
  - `RegimeCatalog({ region }: { region: "kr" | "us" })`
  - 필터 칩(`filter-chip`, `aria-pressed`): 질문 · 충실도(F1~F5) · 증거 등급. 필터 상태는 URL이 아니라 컴포넌트 상태다.
  - 묶음 세 개:
    - **구현된 모델:** 카드에 이름·기관·연도·질문·충실도·증거, 지역별 현재 상태(기호+라벨+판정일)를 보이고 상세로 링크한다.
    - **구현하지 않는 모델(§7.8):** 묶음별 표에 이름·이유를 보인다.
    - **2차 자료로만 확인된 규칙(§7.9):** 표에 이름·기관·규칙·출처 유형·막힌 것을 보인다.
  - 머리 문장: `"구현 {n}개 · 구현하지 않음 {m}개 · 원문 확인 전 {k}개"`
- [ ] **Step 1: 구현 → 확인(lint·tsc, 스모크 "국면 모델" 케이스) → 커밋** — `feat(regime): 국면 모델 카탈로그 — 구현·미구현·2차 자료 묶음`

### Task 6: 공용 `CaseSection` 추출

**Files:**
- Create: `client/src/components/ui/CaseSection.tsx`
  - 백테스트 상세 `client/src/app/backtest/strategy_list/[port_id]/page.tsx:39-74`의 지역 컴포넌트를 그대로 옮긴다.
  - props `{ id; index; eyebrow; title; description: string; children: ReactNode }`
- Modify: 같은 백테스트 페이지. 지역 정의를 지우고 import한다.

**Interfaces:**
- Produces: `export default function CaseSection(props)`. 마크업·클래스는 원본과 같다(`section.scroll-mt-24`, `aria-labelledby`).
- [ ] **Step 1: 옮기기 → lint·tsc → 백테스트 상세 화면 육안 확인**(격리 빌드에서 `/backtest/strategy_list/<fixture id>`가 전과 같다) **→ 커밋** — `refactor(client): CaseSection 공용화 (동작 동일)`

### Task 7: 국면 차트 래퍼 `RegimeTimelineChart`

**Files:**
- Create: `client/src/components/charts/RegimeTimelineChart.tsx`

**Interfaces:**
- Consumes: `RegimeSeries`(Task 1), `lanesToAreas`·`stateStyle`(Task 2)
- Produces:
  - `RegimeTimelineChart({ series, scale, question, height = 320 }: { series: RegimeSeries; scale: QuestionScaleJson; question: string; height?: number })`
  - 세 단을 같은 숫자형 시간축으로 쌓는다. 셋 다 `XAxis type="number" scale="time" dataKey="t" domain={[from, to]}`이다.
    - **가격(로그):** `YAxis scale="log"`. 공식 침체·약세장은 `ReferenceArea` 음영이다. 발표일은 `ReferenceLine` 점선과 라벨 "발표"다.
    - **실시간 레인:** 높이 28px. `ReferenceArea` 구간이고 fill은 척도 강도다. hatched 구간은 `<defs>`의 `pattern#regime-hatch`다. 구간 시작에 기호 텍스트를 단다.
    - **사후 레인:** 같은 모양이다. 레인 제목 옆에 "지금 데이터로 다시 그린 이력"을 단다.
  - 공유 툴팁(`syncId="regime"`): 날짜 · 가격 · 실시간 상태 · 사후 상태.
  - 범례: 기호 + 라벨이다(색만 쓰지 않는다).
  - `series.downsampled === "weekly"`면 축 아래에 "5년 초과 구간은 주간 값"을 적는다.
- [ ] **Step 1: 구현.** Recharts 3의 `ReferenceArea`·`ReferenceLine`·`<defs>`·`syncId` 사용법은 context7(Recharts 3.x) 문서로 확인한다.
- [ ] **Step 2: 확인.**
  - lint·tsc를 돌린다.
  - 스모크 "모델 상세" 케이스의 다크·라이트 캡처를 본다. 가격 선, 두 레인, 음영, 빗금이 같은 시간축에 맞아야 한다.
  - 320px에서 문서 가로 스크롤이 없어야 한다.
- [ ] **Step 3: 커밋** — `feat(client): RegimeTimelineChart — 연속 시간축 가격·실시간/사후 레인·공식 음영`

### Task 8: 모델 상세 `/regime/models/[modelId]`

**Files:**
- Create: `client/src/app/regime/models/[modelId]/page.tsx`
  - `"use client"`, `use(params)`. 백테스트 상세처럼 `params: Promise<{ modelId: string }>`다.
- Create: `client/src/app/regime/models/[modelId]/ResultTabs.tsx`
- Create: `client/src/app/regime/models/[modelId]/IndicatorPanels.tsx`

**Interfaces:**
- Consumes: `useFetchRegimeModelQuery`, `useFetchRegimeModelSeriesQuery`, `useFetchRegimeModelEvaluationQuery`(탭을 처음 열 때만 호출: `skip` 옵션), `CaseSection`, `RegimeTimelineChart`, `pushQuery`
- Produces(CaseSection 다섯 개, 앵커 목차 `nav aria-label="모델 상세 목차"`):
  - **머리**
    - `{name_ko} · {institution} ({year})`
    - 충실도·증거 배지
    - 원문 링크(`sources`)
    - 지역 칩(명세 `regions`만)
    - 갱신 주기
    - F3·F4면 `substitutions` 첫 줄
  - **01 지금 국면:** 기호+라벨, 점수(단위·자릿수·임계), 판정일, 참조기간, `vintage_quality` 설명, `unit_status` 배지. `available:false`면 `detail`이다.
  - **02 국면의 변화**
    - `RegimeTimelineChart`
    - 레인 토글 `segmented-control` "실시간 | 사후" → `?mode=`
    - 기간 칩 "5년 | 10년 | 전체" → 요청 `from`
    - `revised_same_as_realtime`이면 토글 옆에 "시장 가격 모델이라 사후 수정이 없어 두 이력이 같습니다"를 적는다.
  - **03 판정 지표:** `IndicatorPanels`. 지표별 작은 선 차트(숫자형 시간축)와 임계선이다.
  - **04 결과:** `ResultTabs`. 탭은 국면 통계(E1) · 국면별 이후 수익률(E2) · 신호 성적(E3) · 재현 검증(E6)이다.
    - 탭을 처음 열 때 evaluation을 요청한다.
    - E2 표: 상태 × 기간(1·3·6·12개월). 칸에 평균·중앙값·상승 확률·90% 구간·표본·에피소드를 담는다. `insufficient`면 흐리게 하고 "표본 부족"을 붙인다.
    - 표 아래 고정 문구: `"진입: 판정 다음 세션 종가 · 지수 가격수익률(배당 미포함) · 비용 미차감"`
    - `guard.status !== "measured"`면 E2·E3 탭 본문은 "미측정 — 누수 감사 전" 한 줄이다.
    - E6: 목표별 상태(통과·불일치·정성 비교·목표 없음·미측정)와 계산값·원문값·허용 오차다.
  - **05 규칙과 한계:** `rule_ko`, `substitutions`, `limitations_ko`, `sources`(제목·증거 등급·링크).
  - 알 수 없는 모델(404): `EmptyState title="없는 모델입니다"`, 카탈로그로 가는 링크.
- [ ] **Step 1: Next 문서 확인.** `node_modules/next/dist/docs/`에서 동적 세그먼트와 클라이언트 페이지의 `use(params)`를 확인한다.
- [ ] **Step 2: 구현 → lint·`npx next typegen && npx tsc --noEmit`**
- [ ] **Step 3: 커밋** — `feat(regime): 모델 상세 — 지금·변화·지표·결과(지연 로딩)·규칙과 한계`

### Task 9: 스모크 테스트 — 국면 화면 전 경로

**Files:**
- Create: `client/tests/regimeLab.fixtures.mjs`
- Create: `client/tests/regimeLab.smoke.mjs`
  - `marketExperience.smoke.mjs`의 `contextFor`·`visible`·`noOverflow`·`capture`를 옮기거나 import한다.
  - 기본 포트 3107, `UI_BASE_URL`은 localhost만 받는다.
- Modify: `client/package.json` — `"test:regime-lab": "node tests/regimeLab.smoke.mjs"`

**Interfaces:**
- Produces:
  - `fixtureFor(path, params, mode)`
    - `regimes/board`·`catalog`·`models/lt_filter`·`models/lt_filter/series`·`models/lt_filter/evaluation`·`map`, 그리고 기존 `regime/*`(phase·gauge·kr·info·data)를 담는다.
    - mode는 `normal`·`empty`(`available:false`)·`stale`(보드 행 하나 `unit_status:"failed"`, 상세 `rebuild_pending`)·`error`(regimes 경로 503)·`blank`(모든 regimes 경로 `{}`)다.
    - 그 밖의 경로는 `{}`다.
  - fixture 값은 계약 형태를 따르는 합성 값이다. 숫자는 자리표시이고 화면 단언은 문자열·구조만 본다.
- 케이스(이름 그대로 `check("…")`):
  1. `"synthesis renders summary, board and map"`
     - 대상: `/regime?section=phase&region=kr`
     - 보일 것: "시장 국면 모델", 보드 행 "Lunde–Timmermann", 지도 컨테이너
     - 국면 종합 버튼 `aria-pressed="true"`
  2. `"region and section are shareable and back works"`
     - 미국 칩을 누르면 URL에 `region=us`가 생긴다.
     - 국면 모델 버튼을 누르면 `section=models`다.
     - `goBack()` 하면 `section=phase`다.
  3. `"catalog lists implemented, not implemented and secondary groups"`: 세 묶음 제목과 미구현 표 행이 1개 이상이다.
  4. `"model detail deep link with revised mode survives reload"`
     - 대상: `/regime/models/lt_filter?region=kr&mode=revised`
     - "지금 데이터로 다시 그린 이력"이 보인다.
     - `reload()` 뒤에도 사후 토글이 `aria-pressed`다.
  5. `"result tabs load lazily and show unmeasured"`
     - 결과 탭을 열기 전에는 `regimes/models/lt_filter/evaluation` 요청이 0건이다.
     - 연 뒤 1건이고 "미측정 — 누수 감사 전"이 보인다(fixture guard unmeasured).
  6. `"stale and failed units are labelled"`(mode stale): "갱신 실패 — 이전 판정", "재계산 대기".
  7. `"phase section survives {} responses"`(mode blank): "국면 보드를 아직 만들지 않았습니다"가 보이고 페이지 오류가 0이다.
  8. `"empty and error states"`(empty·error): 빈 상태 문구와 `ErrorState`의 "다시 시도".
  9. `"mobile 390 and 320 have no horizontal scroll"`
     - 국면 종합·국면 모델·모델 상세에서 `noOverflow`.
     - 국면 지도 컨테이너 자신은 `scrollWidth > clientWidth`여도 된다.
     - 하단 nav 라벨이 `["브리핑","공모주","뉴스","한국 시장","경제"]`다.
  10. `"dark and light captures"`
      - 캡처: `regime-synthesis-dark/light`, `regime-detail-dark/light`(데스크톱), `regime-synthesis-mobile-dark`
      - 기존 토글 버튼 "라이트 모드로 전환"을 쓴다.
  11. 마지막에 `errors` 배열(페이지 예외)이 비어 있음을 단언한다.
- [ ] **Step 1: 스모크 작성 → 격리 빌드·기동 → 실행.**
  - Run: `UI_OUTPUT_DIR=/tmp/regime-ui node tests/regimeLab.smoke.mjs && UI_OUTPUT_DIR=/tmp/regime-ui-market node tests/marketExperience.smoke.mjs`
  - Expected: 모든 check PASS, `results.json`이 생기고 스크린샷 5장 이상이 저장된다.
- [ ] **Step 2: 캡처 육안 검토.** 다크·라이트에서 기호와 강도로 상태가 구분돼야 한다. 빗금이 보여야 한다. 가격과 레인의 날짜가 맞아야 한다.
- [ ] **Step 3: 커밋** — `test(regime): 국면 화면 스모크 — 딥링크·지연 로딩·빈/낡음/오류·모바일·테마`

### Task 10: 마무리 — 문구 점검과 PR

**Files:**
- Modify: 새 컴포넌트의 문구(필요 시)

**Interfaces:** 없음.

- [ ] **Step 1: 금지 문구 grep.** 새 파일들에서 판단·권고 표현을 찾는다.

```bash
cd client && grep -rn -E "매수|매도|회피|피하|줄이세요|늘리세요|추천|위험하니" src/app/regime src/components/charts/RegimeTimelineChart.tsx src/lib/regimeScale.mjs
```

  - Expected: 출력 없음. 원문 인용이 꼭 필요하면 인용 부호와 출처를 붙인다.
- [ ] **Step 2: 전체 확인.** 아래를 다시 실행한다.
  - `npm run lint && npx next typegen && npx tsc --noEmit && npm run test:regime-scale`
  - 두 스모크
- [ ] **Step 3: PR**(사용자가 요청했을 때만). 본문에 스크린샷 경로, 스모크 결과, 3/4 백엔드 PR 링크와 병합 순서를 적는다.
