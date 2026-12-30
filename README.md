# Insight-Invest 📊

> 개인 시장분석·백테스팅 플랫폼 — 미국(NYSE/NASDAQ)·한국(KOSPI/KOSDAQ) 주식과 FRED 매크로 지표

시장 브리핑 → 시장·경제 분석 → 뉴스·리서치 원문 탐색을 중심으로,
한국 시장의 지수·수급·섹터·팩터, 미국·한국 경제 지표, 종목 검색·비교와 실적 일정을 제공한다.
포트폴리오·판단 기록·백테스트·최적화는 개인 투자 도구에서 사용할 수 있다.

화면 구성과 후속 우선순위는 [시장·경제·리서치 중심 개선 검토](docs/reviews/2026-09-07-market-research.md)를 참고한다.

홈은 한국 증시 장중·마감의 대표 해설에서 현재 장세와 비교가 되는 시점, 수급·정책 등 해석에 영향을 준
근거, 다음에 확인할 조건을 읽을 수 있다. 마감판은 실제 마감 보도, 장중판은 신선한 KRX 관측과 시황 원문이
있을 때 기존 구독 작성 한도에서 발행된다. 각 문단에서 근거 원문을 열 수 있다.
대표 해설 아래 `지금 시장`은 10분 KRX 스냅샷으로 지수를 움직인 종목, 오르고 내린 종목 수, 같이 움직인 테마, 평소보다
거래가 몰린 종목을 모델 없이 계산해 보여주고(`app/kr_intraday_map.json`), 종목 옆에 그날 기사 수를 잇는다.
ai-company가 이 지도를 근거로 정시·급변 시 쓰는 장중 노트가 홈 맨 위에서 대표 해설을 대신하고(2026-11-30부터), 그날 노트 전체는 `/notes`에서 본다
([ADR-0037](docs/adr/0037-intraday-market-map-notes-and-alerts.md)).
기존 10분 KRX 폴러가 같은 시각의 자료로 해설을 만들어 `app/market_desk/input.json`에 저장한다.
홈은 `GET /market-desk`로 저장된 글을 읽는다. 지수 배경을 다룬 보도는 원문과 보도 시각을 표시하고,
편집기가 특정 구간의 원인을 확인한 해설에는 해당 관측 시각과 근거를 표시한다. ai-company 편집기가 아침·마감
브리핑, 원문을 확인한 뉴스, 새 해설을 `app/market_desk/board.json`에 게시한다. 시세 수집, 원문 발표,
글 발행 시각은 각각 KST로 표시한다. 공모주 신호는 같은 홈에서 기존 배치 판정을 확인한다.
[편집기 운영 절차](https://github.com/JJongAchii/quant-ai-company/blob/main/docs/runbooks/insight-market-desk.md)

뉴스는 이 발행본 하나만 읽는다. `주요 뉴스`(`/news`)는 날짜별 목록에서 분야, 긴급 여부, 핵심 사실,
왜 중요한지를 근거 원문과 함께 보여주고, 기업 공시와 정책 발표 해설도 같은 목록에 둔다. 거래일에 30분 넘게 공시를
받지 못하면 목록 위에 언제부터인지 적는다. 홈은 최신 5건을 같은 형식으로 미리 보여준다. 뉴스 화면을 열면 마지막으로 본
시각을 기록해 기기 간에 공유하고, 그 뒤에 발행된 글 수를 탐색에 표시한다. 장중 노트가 인용한 시황 원문은 `시장` 분야로
실린다. 편집기가 긴급으로 분류한 뉴스와 시장 급변(사이드카·서킷브레이커 보도, 코스피 ±2%·코스닥 ±3% 첫 돌파, 하루
3건)만 Web Push로 알린다.

같은 화면의 `테크 피드` 탭(`/news?tab=tech`)은 기술 블로그와 커뮤니티 12곳의 최근 7일 글을 받은 순서로 보여주고 원문을 연다.
ai-company가 모아 `app/market_desk/tech.json`으로 넘긴 제목과 설명을 그대로 쓰며, `주요 뉴스` 목록·새 소식 수·알림과 섞지 않는다.
24시간 넘게 받지 못한 소스는 이름과 끊긴 시각을 적는다([ADR-0044](docs/adr/0044-tech-feed-tab.md)).

운영 편집기는 전용 인증서로 1시간짜리 AWS 자격을 받아 시세 파일을 읽고 해설 파일을 게시한다. 공개 인증서를 등록할 때 사용할 정책 이름은 CloudFormation `insight-invest-api` 스택의 `MarketDeskCertificatePolicy` 출력에서 확인한다.

`Action Center`는 기존 Attention·Watchlist·Holdings·Journal·Strategy·Data Trust를
공통 Event 계약으로 묶는다. 가격 기준 교차, Thesis 검토일, 리밸런싱, 데이터 이상을
한 Inbox/Calendar에 표시하고 판단 근거를 Decision Journal 초안으로 넘길 수 있다.

`Earnings Hub`는 시가총액 상위 미국 기업 50개와 내 보유·관심 종목의 일정·EPS·매출
컨센서스와 발표 결과를 누적한다. 같은 기업의 복수 클래스는 CIK로 축약하고, 미래
일정은 공급자가 회사 확정 여부를 주지 않으므로 Estimated로 표시한다. 정확한 어닝콜
시각·웹캐스트·전문은 검증된 공급원이 없을 때 추정하지 않는다.

`Research Radar`는 승인된 공개 출처의 퀀트 논문·자료를 개인 서재로 투영한다.
전체·안 읽음·읽음·보관함 보기, 제목·요약·저자·출처 검색, 모두 읽음과 기기간 중복
방지 Web Push를 제공한다. 새 자료는 Research를 확인할 때까지 데스크톱 Sidebar와 iPhone
하단 탐색에 빨간 미확인 배지로 남는다. 읽음·보관·미확인 상태만 앱에 저장하고 수집기의
canonical record는 변경하지 않는다.

## 아키텍처 (2026-07 재구조)

**"무거운 일은 배치로, 서빙은 요청 시에만"** — 상시 가동 자원이 0개다.
배치 EC2는 각 수집 회차에만 켜지고 완료 후 스스로 꺼진다.

```
[배치 — 평일 09:00·15:40·21:00 KST, 토 10:00]              [서빙 — 요청 시에만]

EventBridge Scheduler                      S3  insight-invest-datalake/
 qdata-collector-start (시작 4개, 토요일은 예정)├─ qdata/      clean 미러 (KR·US·매크로)
   평일 09:00·15:40·21:00 + 토 10:00(승인 후 생성 예정) ├─ qdata-raw/  raw 증분 + 파이프라인 로그
      │ ec2:startInstances                     └─ app/        meta·인사이트·포트폴리오 parquet
      ▼                                             ▲│ 읽기/저장 (pyarrow 푸시다운)
EC2  qdata-collector (t4g.large, ARM)              ││
 systemd qdata-pipeline.service (부팅 시)     Lambda  insight-invest-api
   1. SSM SecureString → .env                        (컨테이너, 요청 시에만 실행)
   2. quant-data·Insight-Invest git pull              ▲ Function URL + X-API-Key
   3. qdata KRX·Massive US·macro/FRED 갱신             │
   4. clean 재빌드 → S3 발행 ──────────────────────────┘
   5. build_insights.py (US 앱 가격 + 파생 인사이트)
   6. send_briefing.py (텔레그램 시황 보고)     Vercel  Next.js 클라이언트
 ExecStopPost: 로그 S3 업로드 + shutdown

 qdata-collector-failsafe-stop
   10:40·16:20·22:40 KST(+토 11:40 예정) — 파이프라인이 죽어도 인스턴스가 방치되지 않게 하는 보험
```

디버깅용으로 EC2에 `touch /data/NOAUTO` 해두면 부팅해도 파이프라인·종료를 건너뛴다.

홈과 Data Trust는 기준일뿐 아니라 마지막 예약 회차의 파일 생성 여부도 확인한다.
평일 US 09:00·21:00, KR·국면 모델 21:00 회차가 100분(22:40 failsafe) 안에 반영되지 않으면
`예약 갱신 미확인`을 표시한다 (토 10:00 재구축은 이 평일 판정에 넣지 않는다). 휴장일에도 배치는 최신 자료를 확인하며, 유지보수 종료 시 NOAUTO 해제와
일일 수집 재개를 확인해야 한다.

⚠️ `run_pipeline.sh`는 quant-data 레포에 있고, 스크립트가 **자기 자신을 pull**한다.
따라서 그 스크립트의 변경은 **다음 실행부터** 적용된다 (실행 중인 bash는 이미 구 버전을 읽은 상태).
Insight-Invest 쪽 변경은 pull 이후 서브프로세스로 새로 호출되므로 같은 실행에 반영된다.

| 계층 | 구성 | 비고 |
|------|------|------|
| API | FastAPI + Mangum → **Lambda 컨테이너** (x86_64, 2GB, 120s) + Function URL | 유휴 비용 $0, 콜드스타트 2~4초 |
| 데이터 | **[quant-data](https://github.com/JJongAchii/quant-data)** S3 미러 + `app/` parquet | DB 없음 — RDS·Iceberg·Glue·Athena 제거됨 |
| 저장 | 포트폴리오 기록 = `app/portfolio/*.parquet` read-modify-write | 단일 사용자 전제 |
| 인증 | 앱 레벨 `X-API-Key` 미들웨어 (`API_TOKEN` 환경변수) | `/`·`/health`만 공개 |
| 배포 | GitHub Actions → ECR → CloudFormation (`infra/template.yaml`) | 서빙 스택. 배치 EC2는 CFN 밖 (콘솔 생성) |
| 배치 | EC2 `qdata-collector` + EventBridge Scheduler (평일 시작·failsafe 정지 쌍 3개, 토요일 1쌍은 승인 후 생성 예정) | 코드 갱신은 `git pull` — 배포 절차 없음 |
| 프론트 | Next.js 16 (Vercel) | PWA·iOS Home Screen·Web Push |
| 리서치 피드 | Research Radar canonical S3 → 10분 투영 Lambda → `app/research_feed.json` | 원문은 공개 URL, 읽음·보관·미확인 상태만 별도 저장 |

EC2 기동 일정(모두 Asia/Seoul):

| 일정 | 시각 | 회차(mode) | failsafe 정지 |
|------|------|-----------|---------------|
| 평일 아침 | 09:00 | `us_morning` | 10:40 |
| 평일 장 마감 | 15:40 | `krx_close` | 16:20 |
| 평일 저녁 | 21:00 | `full` | 22:40 |
| 토요일 국면 재구축 | 10:00 | `regime_rebuild` | 11:40 |

토요일 두 일정(`qdata-collector-start-sat-regime`, `qdata-collector-failsafe-stop-sat-regime`)은
승인 후 생성 예정이다 (quant-data `docs/requests/2026-11-30-regime-rebuild-schedule.md`).

### Web Push

iOS/iPadOS 16.4+의 홈 화면 PWA와 데스크톱 브라우저에 표준 Web Push를 보낸다.
`WEB_PUSH_PUBLIC_KEY`와 `WEB_PUSH_PRIVATE_KEY`는 P-256 raw key의 base64url(no padding),
`WEB_PUSH_SUBJECT`는 Apple도 검증할 수 있는 공개 HTTPS URL 또는 실제 `mailto:` 연락처다
(`.local` 주소 금지). 키가 없으면 API·화면은 정상 동작하고 Push만
fail-closed로 비활성화된다. GitHub Actions 배포에는 같은 이름의 repository secret을 둔다.

EventBridge의 `insight-invest-action-poller`가 데이터 배치 뒤 09:46·20:30 KST에 실행된다.
동일 event/subscription 조합은 delivery receipt로 한 번만 보내며, 여러 건은 한 알림으로
묶어 과도한 알림을 방지한다.

`insight-invest-news-poller`는 2분마다 저장된 발행본을 읽어 긴급으로 분류된 새 뉴스를 보내고, 발행본의 시장 조치
보도와 `market_desk/input.json`의 지수 첫 돌파를 "시장 급변"으로 하루 3사건까지 보낸다. 같은 글·사건은 delivery receipt로
기기마다 한 번만 보내고, 3시간이 지난 것은 뒤늦게 알리지 않는다. 한쪽 입력을 읽지 못해도 다른 쪽 알림은 나간다.

`insight-invest-research-poller`는 UTC `:02/:12/...`에 Research 피드를 갱신하고
durable pending을 같은 delivery receipt로 발행한다. 일시 실패는 pending을 남겨 해당
기기만 재시도하고, 404/410 구독은 비활성화한다. 활성 구독이 없을 때는 피드만
갱신하며 나중에 과거 알림을 몰아 보내지 않는다.

`insight-invest-institutions-poller`는 UTC `:08/:18/...`(quant-data 기관 수집기 5분 뒤)에 수집기의
`institutions/docs/`를 읽어 '기관 리서치' 자료 목록(`app/institutions/documents.json`)과 수집 상태를 다시 쓰고,
새 판의 PDF·기사·팟캐스트 본문을 `app/institutions/text/`에 뽑는다(ADR-0038). 형식별 파서 버전이 바뀐 본문만
다시 뽑는다. 화면에서 켠 알림(수집 멈춤, 고른 시리즈의 새 호; 기본 꺼짐)은 같은 delivery receipt로 보낸다(ADR-0039).
마지막으로 남은 시간 안에서 GPT-5 mini로 문서별 요점·시각·전망을 뽑아 `app/institutions/views/`에 쓴다(이 탭의
월 상한 10달러 원장 안에서, 품질 인수 전에는 문서 화면에 '검증 중'으로만 보인다, ADR-0040).

### Pull to refresh

iPhone Safari와 홈 화면 PWA에서는 페이지 최상단에서 아래로 당기면 현재 URL을 유지한 채
화면을 다시 불러온다. `Pull to refresh`가 `Release to refresh`로 바뀐 뒤 손을 놓아야
실행되며, 짧은 당김·가로 스와이프·본문 중간 스크롤·입력 또는 내부 스크롤 영역에서는
작동하지 않는다.

### 데이터 소스

| 데이터 | 소스 | 갱신 |
|--------|------|------|
| KR 전 종목 (KOSPI+KOSDAQ, 상폐 포함, 2016~) | qdata KRX 패널 | 매일 (배치 EC2 → S3 sync) |
| US 종목·ETF (앱 meta 등록분, 2008~) | qdata Massive 전종목 가격 + 분할·배당 | 매일 09:00·21:00 KST 배치 → `app/us_prices.parquet` |
| FRED 매크로 (레짐 대시보드) | qdata FRED 단일 원천(필요 시계열 1980~ 직접 수집) | 매일 |
| 한국 금리·환율·CPI | qdata ECOS | 평일 21:00 KST 배치 초반 우선 발행 · 일간 관측일/월간 기준월 표시 |
| 통합 종목 마스터 | qdata KRX 주식·ETF + Massive 티커 참조 → `app/asset_master.parquet` | 매일 |
| US 실적 일정·발표 | Finnhub Earnings Calendar + qdata 활성 US 종목 참조 + SEC 공식 제출 페이지 | 평일 09:00·21:00 KST 우선 배치 · 주요 기업 50개 + 내 종목, 과거 결과 누적 |
| 앱 자산 ID / 포트폴리오 | `app/asset_id_registry.parquet` / `app/portfolio/` | 신규 상장·앱 저장 시 |
| 뉴스 | ai-company 편집 발행본 `app/market_desk/board.json` | 뉴스 게시 직후, 그 밖에는 5분(야간·주말 30분)마다 |
| 테크 피드 | ai-company가 모은 기술 블로그·커뮤니티 피드 `app/market_desk/tech.json` | 수집 10분, 게시 5분마다 |
| 장중 시장 지도 | KRX 장중 스냅샷 → `app/kr_intraday_map.json`(당일만), 거래대금 기준선 `insight/kr_value_baseline.parquet` | 장중 10분 · 기준선은 야간 배치 |
| 퀀트 문헌 피드 | qdata Research Radar 공개 출처 watchlist | 수집 10분, 앱 투영 최대 약 5분 후 |

## 로컬 개발

```bash
# 서버 — python 3.12
cd server
uv venv --python 3.12 .venv && source .venv/bin/activate
pip install -r requirements.txt && pip install -e "../../quant-data[s3]"
cp .env.example .env        # QDATA_LAKE/APP_DATA: s3:// 또는 로컬 경로 (오프라인 개발 가능)
uvicorn app.main:app --reload   # http://localhost:8000/docs

# 클라이언트
cd client
npm install
cp .env.example .env.local  # NEXT_PUBLIC_API_BASE_URL=http://localhost:8000
npm run dev                 # http://localhost:3000
```

`API_TOKEN`을 비우면 인증이 꺼진다(로컬 개발용). 데이터 위치는 환경변수가 전부라,
같은 코드가 로컬 레이크로도 S3 미러로도 돈다 — 개발 환경 = 운영 환경 − 환경변수.

## 배포

`main`에 `server/**`·`infra/**` 변경이 푸시되면 GitHub Actions(`deploy-api`)가
이미지 빌드 → ECR 푸시 → CloudFormation 배포 → Research 투영·Push 준비·API 스모크
테스트까지 수행한다.

필요한 repo secrets:

| Secret | 용도 |
|--------|------|
| `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` | ECR push + CFN deploy |
| `GH_PAT` | quant-data(private) 설치용 — Contents read-only면 충분 |
| `API_TOKEN` | X-API-Key 값 (Vercel `NEXT_PUBLIC_API_KEY`와 동일) |
| `OPENAI_API_KEY` | Research GPT-5 nano 요약 전용 — 미등록 시 원문 피드는 유지하고 요약은 대기 |

Research 키의 등록 위치·비용 상한·배포 전 인수 절차는
[Research OpenAI 설정](docs/runbooks/research-openai-setup.md)을 따른다.

수동 배포는 `infra/template.yaml` 헤더의 명령 참조. 참고: 2025-10부터 신규 Lambda
Function URL은 `lambda:InvokeFunctionUrl` + `lambda:InvokeFunction`(`InvokedViaFunctionUrl`
조건) 두 권한이 모두 필요하다 — 템플릿에 반영돼 있다.

## 저장소 구조

```
server/
├── app/
│   ├── main.py            # FastAPI + 인증 미들웨어 + Mangum 핸들러
│   ├── schemas.py
│   └── routers/           # meta / price / backtest / regime / insight / market_desk
│                          # optimization / watchlist / holdings / attention
├── datastore/             # 데이터 계층 (구 RDS·Iceberg 대체)
│   ├── storage.py         #   APP_DATA(s3://|로컬) parquet 읽기/쓰기
│   ├── meta.py            #   종목 메타·전략·매크로 정의 (캐시)
│   ├── prices.py          #   가격 조회 — qdata(KR/ETF) + Massive 기반 US 앱 패널
│   ├── portfolio.py       #   포트폴리오 CRUD (parquet upsert)
│   ├── watchlist.py       #   관심종목 / holdings.py 보유종목
│   └── fx.py              #   환율
├── module/                # 백테스트·최적화·지표·레짐 엔진
│   ├── desk_news.py      # 편집 발행본 → 뉴스 기사(분야·긴급 여부·핵심 사실)
│   ├── market_map.py     # 장중 시장 지도(지수 기여·시장 폭·테마·거래 쏠림·지수 돌파)
│   └── research_feed.py  # Radar canonical → 앱 투영
├── tests/                 # pytest (conftest가 server/를 import 루트로 설정)
├── Dockerfile             # Lambda 베이스 이미지 (BuildKit secret으로 qdata 설치)
├── requirements.txt       # 런타임 / requirements-dev.txt 개발 전용(pytest)
scripts/
├── build_insights.py      # 파생 인사이트·Earnings Hub 빌더 (배치 EC2에서 실행)
└── send_briefing.py       # 텔레그램 시황 보고 (배치 EC2에서 실행)
infra/template.yaml        # Lambda + Function URL + IAM (서빙 스택 전부)
.isort.cfg                 # known_first_party 고정 — isort 결과의 cwd 의존성 제거
client/                    # Next.js 16 + RTK Query
docs/archive/              # 구 ECS/Copilot 시절 문서 (참고용)
docs/superpowers/          # 설계·구현계획 기록 (폐기된 것 포함)
```

## 이력

- **v3.7 (2026-12-29)**: Slack `#tech-feeds`로 받던 기술 글을 뉴스 화면의 `테크 피드` 탭으로 옮김. 메뉴 이름은 `뉴스`로 바꿈.
- **v3.6 (2026-11-27)**: 장중해설을 `지금 시장` 지도로 바꾸고, ai-company 장중 노트(시험 운영 `/notes`),
  `노트 이후` 변화, 시장 급변 Web Push, 주요 뉴스 `시장` 분야와 지도 종목별 기사 수를 추가.
- **v3.5 (2026-11-27)**: 뉴스를 ai-company 편집 발행본으로 일원화. `주요 뉴스` 화면과 미확인 표시,
  긴급 뉴스 Web Push를 추가하고 Google News RSS 기반 `경제 뉴스 브리핑`(시간별 폴러·EC2 발행·
  텔레그램 뉴스 톱3)을 제거했다.
- **v3.4 (2026-09-02)**: Research Library의 전체·읽음·보관함·검색과 기기간 공유되는
  미확인 신규 탐색 배지 추가.
- **v3.3 (2026-09-02)**: Research Radar 전용 PWA 피드·읽음 상태·iPhone Web Push와
  10분 투영 Lambda 추가. Telegram 대신 durable S3 handoff를 소비하도록 이관.
- **v3.1 (2026-07-27)**: 배치를 맥 launchd에서 EC2 `qdata-collector` + EventBridge로 이관
  (README가 이관 전 구조를 그대로 담고 있던 것을 이때 정정). 종목별 팩터 백분위
  parquet 영속화 — `/factor-exposure`가 콜드스타트마다 520일치 전종목을 로드하던 것을 대체.
- **v3.2 (2026-08)**: RDS 덤프 기반 종목·매크로·전략 정의 의존 제거. qdata 단일 종목
  마스터와 append-only 앱 ID 레지스트리로 전환하고 신규 상장을 일일 자동 편입.
- **v3 (2026-07)**: qdata 소비자로 재구조. RDS·Iceberg·Athena·ECS/Copilot·자체 ETL 제거,
  Lambda+S3 parquet 전환. KR 데이터를 Yahoo `.KS`(KOSDAQ 미지원)에서 KRX 전 종목 패널로 교체.
  월 비용 ~$54 → $0.1 미만. 배경과 결정 기록: quant-data `docs/adr/0002-s3-mirror.md`
- v2 (2025): AWS Copilot 기반 ECS Fargate + RDS PostgreSQL + Iceberg 데이터 레이크 (`docs/archive/`)
- v1 (2025): 단일 서버 + MySQL
