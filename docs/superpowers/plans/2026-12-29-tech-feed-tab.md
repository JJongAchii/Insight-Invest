# 테크 피드 탭 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Slack `#tech-feeds`로 가던 기술 글을 뉴스 화면의 `테크 피드` 탭에서 읽는다.

**Architecture:** ai-company 수집기는 그대로 두고 `news-worker`가 PostgreSQL에 모인 글을 `app/market_desk/tech.json`으로 5분마다 쓴다.
Insight API가 그 파일을 읽어 검증하고, 뉴스 화면이 `주요 뉴스`와 `테크 피드` 두 탭으로 나뉜다.

**Tech Stack:** Insight — Python 3.12 FastAPI, CloudFormation, Next.js 16 + RTK Query. ai-company — Python 3.12, PostgreSQL, botocore.

**Spec:** `docs/superpowers/specs/2026-12-29-tech-feed-tab-design.md`

## Global Constraints

- 모델 호출, 푸시 알림, 본문 수집이 없다. 제목과 설명은 피드의 원문 그대로 보인다.
- 테크 글은 `주요 뉴스` 목록, 홈 미리보기, 메뉴의 새 소식 숫자에 들어가지 않는다.
- 담는 글: 받은 지 7일 이내, 받을 때 발행 72시간 이내, 최대 600건, 받은 시각 내림차순.
- `갱신 지연` 60분, 끊긴 소스 24시간.
- ai-company의 렌더 입력(`video.remote`가 읽는 모듈, `pyproject.toml`, `uv.lock`)은 고치지 않는다. 고치면 자동 릴리스가 멈춘다.
- 운영 변경은 리뷰된 PR의 main 병합으로만 한다. 병합과 `runtime.env` 값은 소유자·릴리스 운영자가 한다.
- 글자 크기는 12px 이상이며 새 색을 만들지 않는다.

## Review Focus

- 파일이 아직 없음(첫 게시 전)이거나 게시가 멈춤: 오류가 아니라 "아직 받은 글이 없습니다"와 `갱신 지연`을 보인다 — Task 1·2.
- 형식이 틀린 글 한 건, `http(s)`가 아닌 주소, 목록에 없는 소스: 그 글만 빠지고 나머지는 보인다 — Task 1.
- 발행 시각이 몇 시간 전이거나 미래인 글: 받은 때(미래면 그 시각)에 새 글로 맨 위에 나타난다 — Task 5.
- 읽는 동안 새 글이 도착: 화면에 나온 글까지만 본 것으로 적어, 그 뒤 글은 다음 방문에 새 글로 남는다 — Task 2.
- 띄어쓰기 없는 긴 제목과 주소, 320px 화면: 가로로 넘치지 않는다 — Task 2.

---

### Task 1: 권한과 API (Insight)

**Files:**
- Modify: `infra/template.yaml` (`MarketDeskObjectAccess`, `ApiRole`), `server/app/routers/market_desk.py`, `server/datastore/desk_news.py`,
  `.github/workflows/deploy.yml` (운영 확인)
- Test: `server/tests/test_tech_feed_api.py`(새 파일), `server/tests/test_news_infra.py`

**Interfaces:**
- Consumes: 설계 §3의 `tech.json`
- Produces: `GET /market-desk/tech` → `{state: "ready"|"stale"|"awaiting", checked_at, items: [{source, title, summary, url, published_at,
  received_at}], sources: [{id, publisher, last_success, stopped}], seen_through}`
- Produces: `PUT /market-desk/tech/seen {through}` → `{seen_through}`
- Produces: `desk_news.load_seen_through(file=SEEN_FILE)`, `save_seen_through(through, file=SEEN_FILE)`, `TECH_SEEN_FILE = ("market_desk", "tech_seen.json")`

- [ ] **Step 1: 실패 테스트** — 임시 `APP_DATA`에 `tech.json`을 써 놓고 확인한다.
  - 파일 없음 → 200, `state == "awaiting"`, `items == [] == sources`, `checked_at is None`
  - 받은 시각 내림차순으로 정렬돼 나오고, `checked_at` 61분 전이면 `stale`, 59분 전이면 `ready`
  - 틀린 글(`url: "javascript:alert(1)"`, `received_at` 없음, 문자열, 목록에 없는 `source`)만 빠진다
  - `last_success`가 `checked_at`보다 25시간 앞서거나 `null`인 소스만 `stopped: true`. 파일 전체가 이틀 전이어도 소스끼리 같으면 `false`
  - 깨진 파일 → 503
  - `PUT tech/seen` 뒤 `GET tech`의 `seen_through`만 바뀌고 `GET news/status`의 `seen_through`는 `None` 그대로. 뒤로 가지 않고 현재 시각을 넘지 않는다
  - infra: 게시 역할 PutObject가 `board.json`·`tech.json` 두 개뿐, API 쓰기에 `tech_seen.json`이 있고 `tech.json`은 없다
- [ ] **Step 2: 실패 확인** `cd server && APP_DATA=<tmp> python -m pytest -q -p no:cacheprovider tests/test_tech_feed_api.py tests/test_news_infra.py`
- [ ] **Step 3: 구현** 후 같은 명령과 전체 `tests` 통과
- [ ] **Step 4: 커밋**

### Task 2: 뉴스 화면의 두 탭 (Insight)

**Files:**
- Create: `client/src/app/news/TechFeed.tsx`
- Modify: `client/src/app/news/page.tsx`, `client/src/app/news/news.module.css`, `client/src/state/api.ts`, `client/src/lib/navigation.ts`,
  `client/src/app/(components)/Navbar/index.tsx`
- Test: `client/tests/techFeed.smoke.mjs`·`client/tests/techFeed.fixtures.mjs`(새 파일), `client/tests/marketExperience.smoke.mjs`

**Interfaces:**
- Consumes: Task 1의 응답
- Produces: `useFetchTechFeedQuery`, `useAcknowledgeTechFeedSeenMutation`, `TechFeedResponse`; 주소 `/news?tab=tech`

- [ ] **Step 1: 실패 스모크** — `newSmokeContext`로 응답을 채운다.
  - `/news`: 제목 1단계 `뉴스`, `뉴스 화면` 탐색에 `주요 뉴스`(현재)·`테크 피드`. 눌러서 `/news?tab=tech`로 가고 뒤로 가기로 돌아온다
  - 테크 탭을 여는 동안 `market-desk/news/seen`은 불리지 않는다
  - 줄의 순서, 받은 시각, 발행처가 적은 날짜가 다른 날이면 `12월 28일 글`, 원문 주소와 `target="_blank"`
  - 새 글 점은 지난번에 본 뒤 받은 글에만, `새 글 2건`. 모두 새 글이면 점이 0개이고 건수만 있다
  - 본 시각은 화면에 나온 가장 최근 `received_at`으로 한 번만 기록된다
  - 소스 칩을 누르면 그 소스 글만 남는다
  - 끊긴 소스 문장, `갱신 지연`, 첫 게시 전 문장, 오류와 `다시 불러오기`
  - 320·390·1440px에서 가로 넘침이 없다
- [ ] **Step 2: 실패 확인** (격리 복사본에서 빌드·기동 후 `node tests/techFeed.smoke.mjs`)
- [ ] **Step 3: 구현** 후 `npx tsc --noEmit`, `npx eslint .`, 새 스모크와 `marketExperience`·`marketTicker`·`homeDevices` 스모크 통과
- [ ] **Step 4: 커밋**

### Task 3: 기록 (Insight)

**Files:** Create `docs/adr/0044-tech-feed-tab.md`; Modify `README.md`

- [ ] ADR(맥락·결정·잃는 것·확인), README의 뉴스 설명·데이터 표·변경 이력 → 커밋

### Task 4: 끊긴 소스 수리 (ai-company)

**Files:**
- Modify: `src/quant_company/news/feeds.py` (`fetch_feed`), `src/quant_company/tech_feed/sources.json`
- Test: `tests/test_tech_feed.py`

- [ ] **Step 1: 실패 테스트**
  - `Content-Encoding: gzip` 응답을 풀어 글을 읽는다. 끝이 잘린 gzip, 푼 크기가 `max_bytes`를 넘는 gzip, `br`은 `ok: False`
  - `geeknews`는 `feeds.feedburner.com`에서 읽고 글 주소는 `news.hada.io`만, `github-engineering`은 `blog.github.com` 글 중 `Engineering` 분류만 받는다
- [ ] **Step 2: 실패 확인** `TEST_DATABASE_URL=<일회용> pytest -q tests/test_tech_feed.py tests/test_news.py`
- [ ] **Step 3: 구현** 후 통과, 실제 피드 12곳을 `tech-feed probe`로 확인
- [ ] **Step 4: 커밋**

### Task 5: `tech.json` 게시 (ai-company)

**Files:**
- Create: `src/quant_company/tech_feed/insight.py`
- Modify: `src/quant_company/market_desk/runner.py` (`BoardStorage.write`, `MarketDesk`), `src/quant_company/runtime.py` (`news_loops`)
- Test: `tests/test_tech_feed_insight.py`(새 파일), `tests/test_news_loops.py`

**Interfaces:**
- Produces: `insight.edition(db, at) -> dict | None` (설계 §3의 모양, 성공한 수집이 없으면 `None`)
- Produces: `BoardStorage.write(board, name="board.json")`, `MarketDesk.publish_tech()`, 루프 `insight-tech-publication`(300초)

- [ ] **Step 1: 실패 테스트**
  - `preview`·`queued`·첫 연결(`baseline`) 글이 모두 실리고, 받을 때 72시간이 넘은 글·7일 전에 받은 글·꺼진 소스의 글은 빠진다
  - 5시간 전 발행 글을 지금 받으면 맨 위, 미래 발행 글은 그 시각이 된 뒤에만 실리고 `received_at`이 그 시각이다
  - `checked_at`은 가장 최근 성공, 실패한 소스는 자기 `last_success`를 유지한다. 성공이 하나도 없으면 쓰지 않는다
  - `board.json`과 다른 이름으로 쓴다. 쓰기가 거절돼도 `board.json` 게시 루프는 영향이 없다
  - 버킷과 `TECH_FEED_ENABLED`가 둘 다 있을 때만 루프가 있고 모델 레인을 쓰지 않는다
- [ ] **Step 2: 실패 확인 → Step 3: 구현 → 전체 `pytest`·`ruff check .` 통과 → Step 4: 커밋**

### Task 6: 기록 (ai-company)

**Files:** Create `docs/adr/0056-tech-feed-read-in-insight.md`; Modify `docs/tech-feed.md`, `docs/runbooks/insight-market-desk.md`

- [ ] 게시 경로, IAM 표의 `tech.json`, 끊긴 소스 확인법, Slack 끄기(`TECH_FEED_PUBLISH_ENABLED=false`)와 되돌리기 → 커밋

### Task 7: 이어 붙여 확인

- [ ] 일회용 PostgreSQL에서 실제 피드를 모아 `tech.json`을 만들고, 그 파일로 Insight API와 화면을 띄워 데스크톱·휴대폰 폭에서 읽는다
- [ ] 브랜치 전체를 새 눈으로 한 번 검토한 뒤 PR 두 개를 연다. 순서는 Insight → ai-company
- [ ] 병합·배포 뒤 운영 `tech.json`과 화면을 확인하고 Slack 끄는 값을 릴리스 운영자에게 넘긴다
