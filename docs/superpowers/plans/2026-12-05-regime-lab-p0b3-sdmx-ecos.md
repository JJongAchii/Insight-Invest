# 국면 모델 랩 P0b-3 — OECD·BIS·ECOS·한국은행 금융불안지수 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 국면 모델 랩 P1b·P2의 한국·국제 입력을 quant-data에 넣는다.
- OECD: 중국 CLI, CLI 개정 이력(판별), Sahm 지표, CPI 전년비
- BIS: 신용/GDP 갭, 원리금상환비율(DSR)
- ECOS: 경기종합지수 순환변동치, 경제심리지수, 뉴스심리지수(월), 회사채 AA-·BBB- 3년. 원/달러는 1995년부터 받는다.
- 한국은행 금융불안지수(FSI): 금융안정보고서 판별

**Architecture:**
- 기존 경로에 항목만 더한다.
  - 중국 CLI는 `OECD_CLI_COUNTRIES`, ECOS 시리즈는 `ECOS_SERIES`에 넣는다.
  - 저녁 full 회차의 `macro update`가 그대로 받는다. 파이프라인은 바꾸지 않는다.
- OECD CPI·Sahm과 BIS 둘은 P0b-2 `public_files`의 키로 넣는다.
  - SDMX CSV 파서 넷을 더한다. 바뀐 날만 raw에 남기는 판정, robots, User-Agent는 P0b-2 것을 그대로 쓴다.
  - clean은 `file_series`, API는 `load_file_series`다.
- 새 원천 둘
  - `oecd_cli_revisions`
    - 판 목록(availableconstraint)을 받아 로컬에 없는 판만 받는다. raw에는 그날 새로 받은 판만 쓴다.
    - clean `oecd_cli_revisions`, 데이터셋 `oecd_cli_rev`(종류 `data_month`)다.
  - `bok_fsi`
    - 금융안정보고서 게시판에서 판을 찾아 첨부 "그림 데이터.xlsx"를 판마다 한 번 받는다.
    - clean `bok_fsi`, 데이터셋 `bok_fsi`(종류 `release`)이고, 빈티지는 등록일이다.
- API 함수는 늘지 않는다. P0b-2의 ADS 특례를 데이터셋 → clean 표(`manifest.FILE_DATASET_CLEAN`)로 바꿔 두 원천을 함께 싣는다.
- 운영: P0b-2 아침 단계 `# 4c-files)`의 `qdata files update`가 두 새 원천도 돈다. 발행 목록만 늘린다.

**Tech Stack:** Python 3.12, uv, click, pytest, pandas, openpyxl(P0b-2에서 추가), stdlib `urllib`·`re`.

**Spec:** Insight-Invest `docs/superpowers/specs/2026-11-27-regime-model-lab-design.md` (PR #99 반영본)
- §8.2 행: `oecd_cli` 국가 추가, `oecd_cli_revisions`, `oecd_sahm`, `ecos` 시리즈 추가, `bis`, `bok_fsi`
- §8.2 시점 규칙의 "OECD CLI 공표 시점"
- §11 P0b, §12 위험표의 "한국 공식 지표에 빈티지가 없다"·"뉴스심리지수 2026-09 교체", §13
- 쓰는 카탈로그 행:
  - `kr_composite`, `oecd_sahm`, `bb_dating`, OECD CLI 4국면
  - `kr_bok_fsi`, `bis_credit_gap`, `kr_sentiment`
  - `jpm_qds_infl`(OECD 전체 CPI 전년비)

**Repo·브랜치:** quant-data (`JJongAchii/quant-data`). P0b-2를 병합한 뒤의 origin/main에서 `feat/regime-lab-p0b-sdmx`를 만든다. 작업은 격리 worktree에서 한다.

**계획 묶음 (P0b):** 1 → 2 → 3 순서로 실행·병합한다.
- 1/3 `2026-12-05-regime-lab-p0b1-alfred.md`
- 2/3 `2026-12-05-regime-lab-p0b2-public-files.md`
- 3/3 이 문서. 2의 `_http.get_conditional`, `public_files.RobotsCheck`, `PUBLIC_FILES`·`FILE_DATASETS`, 아침 단계를 쓴다.

ADR 번호는 실행 시점의 최대 번호 + 1이다. 1·2가 0039·0040을 쓰면 이 문서는 0041이다. 3은 2의 첫 아침 회차가 `Public files priority publish complete`와 `ADS vintages publish complete`를 찍은 뒤 병합한다.

## Global Constraints

- `src/qdata/api.py`에 새 함수는 없다. P0b-2의 넷(`load_file_series`, `load_file_vintages`, `load_file_asof`, `load_ken_french`)과 기존 `load_oecd_cli`·`load_ecos`로 읽는다.
- 새 데이터셋 (`manifest.FILE_DATASETS`에 더한다)

  | 데이터셋 | 종류 | raw | 시리즈 | `vintage`의 뜻 |
  |---|---|---|---|---|
  | `oecd_cpi` | `series` | `public_files/oecd_cpi` | `USA`, `KOR`, `CHN`, `OECD` (REF_AREA) | — |
  | `oecd_sahm` | `series` | `public_files/oecd_sahm` | `{REF_AREA}_{MEASURE}`: `USA_LORTRESA`, `USA_LORTRESG`, `USA_LORTRERS`, `KOR_…` 셋 | — |
  | `bis_credit_gap` | `series` | `public_files/bis_credit_gap` | `{BORROWERS_CTY}_{CG_DTYPE}`: `KR_A`(신용/GDP), `KR_B`(추세), `KR_C`(갭), `US_…` 셋 | — |
  | `bis_dsr` | `series` | `public_files/bis_dsr` | `{BORROWERS_CTY}_{DSR_BORROWERS}`: `KR_P`, `KR_H`, `KR_N`, `US_…` 셋 | — |
  | `oecd_cli_rev` | `data_month` | 원천 `oecd_cli_revisions` | `USA`, `KOR`, `CHN` | 판 월(`EDITION` YYYYMM → 그달 1일). 공표일이 아니다 |
  | `bok_fsi` | `release` | 원천 `bok_fsi` | `FSI` | 보고서 등록일 |

  - `oecd_cli_rev`는 as-of를 거부한다(`data_month`).
    - 판의 공표 시점은 판 월이 아니라 그 판의 최신 참조월이 처음 공표된 날이다(설계 §8.2 시점 규칙).
    - 규칙과 예외표는 Insight pit 층이 붙인다. 독스트링에 적는다.
  - `manifest.FILE_DATASET_CLEAN = {"ads": "ads_vintages", "oecd_cli_rev": "oecd_cli_revisions", "bok_fsi": "bok_fsi"}`
    - 여기에 없는 데이터셋은 종류대로 `file_series` 또는 `file_vintages`를 읽는다.
    - P0b-2 API의 `ads` 특례(clean 이름)는 이 표로 옮긴다. ADS의 빈티지 창 조회는 그대로 둔다.
- 단위는 원본 그대로다.
  - OECD CPI: % 전년비(`PA`)
  - Sahm: `LORTRESA`·`LORTRESG`는 %p, `LORTRERS`는 0/1
  - BIS 갭: % of GDP(코드 770). DSR: %(코드 367)
  - FSI: 1998.1=100
- 날짜
  - SDMX 월 `YYYY-MM`과 분기 `YYYY-Qn`은 그 기간의 첫날로 바꾼다.
  - FSI 기간 `YYYY.M`은 그달 1일로 바꾼다.
  - 형식을 명시해 읽는다. `format="mixed"`·`dayfirst=True`는 쓰지 않는다.
- 기존 레지스트리 변경
  - `manifest.OECD_CLI_COUNTRIES = ["USA", "KOR", "CHN"]`
  - `manifest.ECOS_SERIES`에 더할 것 (2026-12-05 `StatisticItemList`·`StatisticSearch` 실측):

    | 이름 | stat | item | 주기 | ECOS 항목명 | 시작 |
    |---|---|---|---|---|---|
    | `kr_leading_cycle` | 901Y067 | I16E | M | 선행지수순환변동치 | 1970-01 |
    | `kr_coincident_cycle` | 901Y067 | I16D | M | 동행지수순환변동치 | 1970-01 |
    | `kr_coincident` | 901Y067 | I16B | M | 동행종합지수 | 1970-01 |
    | `esi` | 513Y001 | E1000 | M | 경제심리지수(원계열) | 2003-01 |
    | `esi_cycle` | 513Y001 | E2000 | M | 경제심리지수(순환변동치) | 2003-01 |
    | `nsi_m` | 523Y001 | A001 | M | 뉴스심리지수 | 2005-01 |
    | `corp_aa_3y` | 817Y002 | 010300000 | D | 회사채(3년, AA-) | 1995-01-03 |
    | `corp_bbb_3y` | 817Y002 | 010320000 | D | 회사채(3년, BBB-) | 2000-09-30 |
    | `corp_aa_3y_m` | 721Y001 | 7020000 | M | 회사채(3년, AA-) | 1987-01 |
    | `corp_bbb_3y_m` | 721Y001 | 7030000 | M | 회사채(3년, BBB-) | 2000-10 |

  - `manifest.ECOS_SERIES_STARTS`에 더할 것: `kr_leading_cycle`·`kr_coincident_cycle`·`kr_coincident` `"1970-01-01"`, `corp_aa_3y` `"1995-01-03"`, `corp_aa_3y_m` `"1987-01-01"`, `usdkrw` `"1995-01-03"`.
    - 2000-01-01 뒤에 시작하는 시리즈는 기본 시작일(`ECOS_START`)로 충분하다.
  - 901Y067의 `I16C`는 후행종합지수다. 넣지 않는다.
  - 뉴스심리지수는 일별(D)과 월별(M)이 같은 항목 코드다. ECOS raw 키 `{stat}_{item}`이 겹치므로 월별만 넣는다(`kr_sentiment`는 월 값을 100과 비교한다). 레지스트리의 `(stat, item)` 유일성을 테스트로 고정한다.
  - 뉴스심리지수 이력은 2026-09에 새 모형으로 통째로 바뀌었다(설계 §12). 그 전 구간은 사후 값이다. 이 계획은 받기만 하고, 표시 규칙은 Insight가 정한다. 이후 저녁 스냅샷이 raw에 쌓여 개정을 남긴다.
- raw 레이아웃
  - `raw/oecd_cli_revisions/{country}/{asof}.parquet`
    - 응답 CSV의 모든 열을 담는다(기존 `oecd_cli` raw 규약). 다만 모든 열을 문자열로 읽는다. `EDITION`이 int로 바뀌지 않게 하려는 것이다.
    - 그날 새로 받은 판만 담는다. 첫 파일은 전체 이력이다(USA 196,611행).
  - `raw/bok_fsi/{edition}/{asof}.parquet`
    - 한 행이다. 열은 `ntt_id, file_name, posted, url, sha256, content`다.
      - `file_name`은 첨부 이름, `posted`는 등록일 `YYYY-MM-DD`, `url`은 `fileDown.do` 주소다.
      - `content`는 xlsx 원본 바이트이고, `edition`은 `YYYY-MM`이다.
    - 판마다 한 번만 쓴다. 판 디렉터리가 있으면 다시 받지 않는다.
  - `asof`는 다운로드일(KST)이다. 오늘 파일이 이미 있으면 그 키는 요청하지 않는다(P0b-2와 같다).
- clean 레이아웃

  | 파일 | 열 | 정렬 |
  |---|---|---|
  | `clean/oecd_cli_revisions.parquet` | `[series, date, vintage, value]` | `[series, vintage, date]` |
  | `clean/bok_fsi.parquet` | `[series, date, vintage, value]` | `[series, vintage, date]` |

- HTTP
  - 모든 요청은 `_http.get_conditional`(User-Agent `qdata/0.3`)로 보낸다.
    - 2026-12-07 확인: sdmx.oecd.org, stats.bis.org, ecos.bok.or.kr, www.bok.or.kr가 이 값에 200으로 응답했다.
    - `fileDown.do`는 302로 file-cdn.bok.or.kr 서명 주소로 넘어가고, 같은 바이트가 왔다.
  - OECD 개정 이력 수집기는 OECD 요청 사이를 6초 띄운다(`OECD_PAUSE_SEC = 6.0`). 2026-12-05에 6초 간격으로 19건을 보냈을 때 429가 없었다.
  - 기존 OECD CLI·ECOS 수집기의 User-Agent와 요청 방식은 바꾸지 않는다.
- robots (`public_files.RobotsCheck`, RFC 9309). 2026-12-07 판정:
  - sdmx.oecd.org: robots.txt 404 → 모두 허용.
  - stats.bis.org: robots.txt가 data.bis.org 홈페이지(HTML)로 넘어간다. `RobotsRules`는 규칙 없음으로 읽어 허용한다.
  - www.bok.or.kr: `Disallow: /` + `Allow: /portal/`. `/portal/…`(contents.do, view.do, fileDown.do)는 허용, `/fileSrc/`와 `/`는 금지다.
  - 첨부 번호는 `/fileSrc/` 링크 경로에서 읽기만 하고, 요청은 `fileDown.do`로 보낸다.
- 확인한 원천 사실 (2026-12-05~07, 테스트와 파서의 근거). `{OECD}`는 `https://sdmx.oecd.org/public/rest`, `{BIS}`는 `https://stats.bis.org/api/v2/data/dataflow/BIS`다.

  | 키·원천 | URL | 형식 | 확인한 범위 |
  |---|---|---|---|
  | `oecd_cpi` | `{OECD}/data/OECD.SDD.TPS,DSD_PRICES@DF_PRICES_ALL,1.0/USA+KOR+CHN+OECD.M.N.CPI.PA._T.N.GY?format=csvfilewithlabels` | CSV 34열, 0.9MB | USA 1956-01~2026-09, KOR 1965-01~2026-10, CHN 1987-01~2026-10, OECD 1971-01~2026-09. USA·OECD는 2025-10이 없다(미국 2025-10 CPI 미발표) |
  | `oecd_sahm` | `{OECD}/data/OECD.SDD.STES,DSD_STES@DF_SAHM,1.0/USA+KOR.M.......?format=csvfilewithlabels` | CSV 34열, 1.2MB | USA 1955-02~, KOR 1991-03~(2026-10까지 결측 없음). `LORTRESA − LORTRESG`는 USA 0.4, KOR 0.9로 상수다. CHN은 없다. `NonProductionDataflow = true` |
  | `bis_credit_gap` | `{BIS}/WS_CREDIT_GAP/1.0/Q.KR+US.P.A.*?format=csv` | CSV 16열, 73KB, 행 순서 섞임 | 갭(C) KR 1972-Q4~, US 1957-Q4~(2026-Q1까지). A − B − C 최대 오차 9e-5 |
  | `bis_dsr` | `{BIS}/WS_DSR/1.0/Q.KR+US.*?format=csv` | CSV 13열, 47KB | P·H·N, 1999-Q1~2026-Q1 |
  | 개정 판 목록 | `{OECD}/availableconstraint/OECD.SDD.STES,DSD_STES_REVISIONS@DF_STES_REVISIONS,4.0/{country}.M.LI_AA.../all/EDITION` | SDMX-ML. `<common:KeyValue id="EDITION">` 아래 `<common:Value>YYYYMM</common:Value>` | USA 200101~, KOR·CHN 200604~(202611까지 305·242·242개). 세 나라 모두 201607, 201608, 202003, 202408, 202508, 202608이 없다 |
  | 개정 자료 | `{OECD}/data/OECD.SDD.STES,DSD_STES_REVISIONS@DF_STES_REVISIONS,4.0/{country}.M.LI_AA...{판들}?format=csvfilewithlabels` (판은 `+`로 잇는다. 비우면 전체 이력) | CSV 28열. `EDITION`은 문자열로 읽는다(기본은 int64) | 전체 이력 USA 58.5MB·13.8초, KOR 22.1MB, CHN 24.4MB. (EDITION, TIME_PERIOD) 중복 없음. `lastNObservations`는 413이다 |
  | 금융안정보고서 목록 | `https://www.bok.or.kr/portal/main/contents.do?menuNo=200068` | HTML(약 1MB) | 최근 4판(2026-06 `11062197`, 2025-12 `10095308`, 2025-06 `10092099`, 2024-12 `10088838`) |
  | 보고서 보기 | `https://www.bok.or.kr/portal/bbs/P0000593/view.do?nttId={ntt_id}&menuNo=200068` | HTML | `<dd class="date">2026.06.24</dd>`(등록일), `name="atchFileId" value="…"`, 첨부 `<a href="/fileSrc/portal/{atchFileId}/{fileSn}/…" title="…그림 데이터.xlsx">`. 관련 목록에 2023-12판(`10081414`, 2023.12.28)까지 보인다 |
  | 그림 데이터 | `https://www.bok.or.kr/portal/cmmn/file/fileDown.do?atchFileId={id}&fileSn={n}` | xlsx. 첨부 순번은 다섯 판 모두 2 | 아래 판별 표. 4행 B `금융불안지수(FSI)`, 5행 B `1998.1=100`, 6행부터 A 기간·B FSI. 판마다 과거 값이 다시 계산된다 |

  - 판별 그림 데이터 (2026-12-05~07에 다섯 판을 모두 받아 확인)

    | 판 | nttId | 등록일 | 크기 | FSI 시트 | 기간(개월) | 2008.1 | 2020.4 |
    |---|---|---|---|---|---|---|---|
    | 2023-12 | `10081414` | 2023.12.28 | 1.3MB | `<금융안정 주요 지표1>` | 2007.1~2023.11P (203) | 12.6 | 25.5 |
    | 2024-12 | `10088838` | 2024.12.24 | 2.0MB | `<개관 1>` | 2008.1~2024.11P (202) | 13 | 25.1 |
    | 2025-06 | `10092099` | 2025.06.25 | 3.9MB | `<개관 1>` | 2008.1~2025.5 (209) | 13.7 | 25.8 |
    | 2025-12 | `10095308` | 2025.12.23 | 1.5MB | `<개관 1>` | 2008.1~2025.11 (215) | 13.8 | 25.8 |
    | 2026-06 | `11062197` | 2026.06.24 | 19.4MB | `<개관 1>` | 2008.1~2026.5 (221) | 14.7 | 26.3 |

  - FSI A열은 숫자(`2008.1`)와 문자열(`"2008.10"`)이 섞여 있다. 10월은 숫자면 1월과 같아지므로 문자열로 적혀 있다. 2023-12판은 모두 문자열이다.
  - 마지막 달에 잠정치 표시 `P`가 붙는 판이 있다(`2024.11P`). 값은 그 판이 낸 값 그대로 쓴다.
  - 자료 아래에 빈 행과 `차례로 가기` 링크 행이 있다. B열 값에는 부동소수 꼬리가 붙는다(16.399999999999999).
  - 2023-12판 `<참고7>그림1`에는 신 FSI와 기존 FSI가 1996.1~2023.11P(335개월)로 함께 있다. 이 계획은 읽지 않는다. raw에 원본 바이트가 남으므로 P1b가 필요하면 파서만 더한다.
  - 2023-12 이전 판은 게시판 목록이 스크립트로 그려져 자동으로 찾지 못한다. 그 판들은 2023-12 개편 전 지수라 척도도 다르다. 수집하지 않는다(`FSI_FIRST_EDITION = "2023-12"`).
- 네트워크를 타는 테스트에는 `@pytest.mark.network`를 붙인다. ECOS 실제 키 테스트는 키가 없으면 건너뛴다. 키는 출력하지 않는다.
- 검증 명령은 `make test`와 `make lint`다.
- 문서
  - 소비자 요청: `docs/requests/2026-12-07-insight-regime-lab-p0b-sdmx.md`
  - ADR: `docs/adr/0041-oecd-bis-ecos-bok-fsi.md` (번호는 실행 시점에 다시 확인)
  - CLAUDE.md·README의 명령·API·레이아웃 절
- 커밋은 conventional commits + 한국어 본문이다.
- 저녁 bulk clean sync 문자열(`qdata sync --exclude ecos --exclude fred $WEEKLY_EXCLUDE`)은 바꾸지 않는다.

## Review Focus

1. **판 목록의 빈자리와 다시 올라온 판.**
   - availableconstraint에 없는 판(201607 등 6개)은 오류가 아니다. 로컬에 없고 목록에 있는 판만 받는다.
   - 요청한 판이 응답에 모두 와야 한다. 하나라도 빠지거나 더 오면 아무것도 쓰지 않고 실패한다(Task 3).
   - 이미 받은 판을 OECD가 고쳐 다시 올리면 알아채지 못한다. ADR에 적는다.
2. **문자열이어야 하는 코드.**
   - `EDITION`은 int로 읽히면 안 된다. raw는 모든 열을 문자열로 읽는다.
   - `TIME_PERIOD`가 빈 시리즈 속성 행은 버린다(Task 3).
3. **FSI 시트의 섞인 형식과 판 찾기.**
   - A열의 숫자·문자열과 잠정치 `P`를 같은 규칙으로 읽는다. 월이 겹치거나 빠지면 `ValueError`다.
   - 시트 이름은 판에 따라 다르다(2023-12판만 `<금융안정 주요 지표1>`). 후보 이름이 없거나 머리 글자가 다르면 `ValueError`다. 등록일을 못 읽으면 그 판은 실패다.
   - 게시판 목록 HTML이 바뀌어 판이 0개가 되면 실패로 보고한다(Task 4).
4. **ECOS raw 키 충돌과 시작일 변경.**
   - `(stat, item)`이 겹치면 clean에서 한 시리즈가 조용히 사라진다. 유일성 테스트로 막는다.
   - 원/달러 시작일이 1995로 바뀌면 다음 스냅샷이 전 구간을 다시 받는다(Task 1).
5. **SDMX CSV의 순서와 결측.**
   - 행 순서가 섞여 와도 표 해시가 같아야 한다. 파서는 정렬해서 돌려준다.
   - USA·OECD CPI의 2025-10 결측은 채우지 않는다(Task 2).

---

### Task 1: 기존 레지스트리 확장 (중국 CLI · ECOS 10개 · 원/달러 1995) + 소비자 요청 문서

**Files:**
- Modify: `src/qdata/manifest.py` (`OECD_CLI_COUNTRIES`, `ECOS_SERIES`, `ECOS_SERIES_STARTS`)
- Modify: `tests/test_regime_lab_manifest.py`
- Create: `docs/requests/2026-12-07-insight-regime-lab-p0b-sdmx.md`

**Interfaces:**
- Consumes: 기존 `fetch_oecd_cli`·`fetch_ecos`·`build_clean_*`. 바꾸지 않는다.
- Produces: `api.load_oecd_cli("CHN")`, `api.load_ecos([...새 이름])`. 저녁 full 회차의 `macro update`가 받는다.

- [ ] **Step 1: 실패하는 테스트** — `tests/test_regime_lab_manifest.py`
  - 기존 `test_oecd_cli_countries_include_korea`를 아래 `test_oecd_cli_countries_include_china`로 바꾼다.
  - `test_risk_free_rates_for_regime_lab`의 `ECOS_SERIES_STARTS ==` 단정은 지운다. 전체 사전은 아래 `test_ecos_starts_are_pinned`가 고정한다.

```python
def test_oecd_cli_countries_include_china():
    assert manifest.OECD_CLI_COUNTRIES == ["USA", "KOR", "CHN"]


def test_ecos_regime_series_codes():
    s = manifest.ECOS_SERIES
    assert s["kr_leading_cycle"] == ("901Y067", "I16E", "M")
    assert s["kr_coincident_cycle"] == ("901Y067", "I16D", "M")
    assert s["kr_coincident"] == ("901Y067", "I16B", "M")
    assert s["esi"] == ("513Y001", "E1000", "M")
    assert s["esi_cycle"] == ("513Y001", "E2000", "M")
    assert s["nsi_m"] == ("523Y001", "A001", "M")
    assert s["corp_aa_3y"] == ("817Y002", "010300000", "D")
    assert s["corp_bbb_3y"] == ("817Y002", "010320000", "D")
    assert s["corp_aa_3y_m"] == ("721Y001", "7020000", "M")
    assert s["corp_bbb_3y_m"] == ("721Y001", "7030000", "M")


ECOS_STARTS = {
    "cd_91d": "1995-01-03", "cd_91d_m": "1991-03-01",
    "kr_leading_cycle": "1970-01-01", "kr_coincident_cycle": "1970-01-01", "kr_coincident": "1970-01-01",
    "corp_aa_3y": "1995-01-03", "corp_aa_3y_m": "1987-01-01", "usdkrw": "1995-01-03",
}


def test_ecos_starts_are_pinned():
    assert manifest.ECOS_SERIES_STARTS == ECOS_STARTS


def test_ecos_raw_keys_are_unique():
    # raw 키는 {stat}_{item}이다. 겹치면 clean에서 한 시리즈가 조용히 사라진다(뉴스심리지수 D·M이 그 예).
    keys = [f"{stat}_{item}" for stat, item, _ in manifest.ECOS_SERIES.values()]
    assert len(keys) == len(set(keys))
```

- [ ] **Step 2: 실패 확인**
  - Run: `uv run pytest tests/test_regime_lab_manifest.py -q`
  - Expected: FAIL (`KeyError: 'kr_leading_cycle'`, `["USA", "KOR"] != [...]`)

- [ ] **Step 3: manifest를 Global Constraints 표대로 고친다**
  - 각 시리즈 옆 주석에 ECOS 항목명과 시작 월을 적는다.
  - 묶음 주석: `# 국면 모델 랩 P0b-3 (ADR-0041) — docs/requests/2026-12-07-insight-regime-lab-p0b-sdmx.md`

- [ ] **Step 4: 통과 확인**
  - Run: `uv run pytest tests/test_regime_lab_manifest.py tests/test_ecos_series_starts.py tests/test_macro.py -q`
  - Expected: PASS

- [ ] **Step 5: 소비자 요청 문서**
  - 머리는 P0b-2 요청 문서와 같은 형식이다.
    - 제목: `# 소비자 요청: Insight-Invest 국면 모델 랩 P0b-3 (OECD · BIS · ECOS · 한국은행 금융불안지수)`
  - `## 왜 필요한가`: Spec 머리의 카탈로그 행과, 행마다 쓰는 자료.
  - `## 요청 내용`: Global Constraints의 새 데이터셋 표, ECOS 표, 중국 CLI.
  - `## 설계와 다른 점`
    - `bis`를 `bis_credit_gap`·`bis_dsr`로 나눈다.
    - 뉴스심리지수는 월별만 받는다(raw 키 충돌).
    - 회사채는 일별·월별 둘 다 받는다(`cd_91d`·`cd_91d_m`과 같은 짝).
    - 금융불안지수는 2023-12판부터다.
  - `## 수집 경로`
    - 저녁 full `macro update`(CLI·ECOS)
    - 아침 `# 4c-files)`(OECD CPI·Sahm, BIS, OECD 개정 이력, 금융불안지수)

- [ ] **Step 6: 커밋**

```bash
git add src/qdata/manifest.py tests/test_regime_lab_manifest.py docs/requests/2026-12-07-insight-regime-lab-p0b-sdmx.md
git commit -m "feat(macro): 중국 CLI와 ECOS 국면 입력 10개 — 원/달러 1995년부터"
```

### Task 2: SDMX CSV 파서 넷 + 공개 파일 키 넷 (OECD CPI·Sahm, BIS 갭·DSR)

**Files:**
- Create: `src/qdata/store/sdmx_parsers.py`
- Modify: `src/qdata/store/file_parsers.py` (`PARSERS`에 키 넷)
- Modify: `src/qdata/manifest.py` (`PUBLIC_FILES`·`FILE_DATASETS`에 넷씩)
- Modify: `tests/test_public_files_manifest.py` (`KEYS`에 넷)
- Test: `tests/test_sdmx_parsers.py`

**Interfaces:**
- Consumes:
  - P0b-2 파서 반환 규약(long `[series, date, vintage, value]`, `vintage` NaT, `[series, vintage, date]` 정렬)
  - `file_parsers.data_hash`
- Produces (`store/sdmx_parsers.py`):
  - `sdmx_long(content: bytes, series_cols: tuple[str, ...], *, key: str) -> pd.DataFrame`
    - CSV를 `dtype=str`로 읽는다. 필요한 열은 `series_cols`와 `TIME_PERIOD`·`OBS_VALUE`다. 없으면 `ValueError(f"{key}: …")`다.
    - `TIME_PERIOD`가 빈 행(시리즈 속성 행)은 버린다.
    - 시리즈 이름은 `series_cols` 값을 `_`로 잇는다. 열이 하나면 그 값이다.
    - 기간
      - `^\d{4}-\d{2}$`는 `%Y-%m`으로 읽는다.
      - `^\d{4}-Q[1-4]$`는 `pd.Period(…, freq="Q").start_time`으로 읽는다.
      - 다른 형식은 `ValueError(f"{key}: …")`다.
    - 값은 `pd.to_numeric(errors="coerce")`이고, NaN 행은 뺀다.
    - `[series, date]`가 겹치면 `ValueError(f"{key}: …")`다.
  - `parse_oecd_cpi`(`("REF_AREA",)`), `parse_oecd_sahm`(`("REF_AREA", "MEASURE")`), `parse_bis_credit_gap`(`("BORROWERS_CTY", "CG_DTYPE")`), `parse_bis_dsr`(`("BORROWERS_CTY", "DSR_BORROWERS")`): 모두 `(content: bytes) -> pd.DataFrame`이다.
  - `manifest.PUBLIC_FILES`에 Global Constraints 사실 표의 URL 넷, `manifest.FILE_DATASETS`에 `"oecd_cpi": ("series", ("oecd_cpi",))` 꼴로 넷을 더한다.

- [ ] **Step 1: 실패하는 테스트** — `tests/test_sdmx_parsers.py` (`from qdata.store import file_parsers, sdmx_parsers as sdmx`)

```python
OECD_CSV = (
    "STRUCTURE,STRUCTURE_ID,ACTION,REF_AREA,Reference area,MEASURE,TIME_PERIOD,OBS_VALUE\n"
    "DATAFLOW,X,I,USA,United States,CPI,2025-11,2.7\n"
    "DATAFLOW,X,I,USA,United States,CPI,2025-09,3.0\n"
    "DATAFLOW,X,I,KOR,Korea,CPI,2025-09,2.1\n"
    "DATAFLOW,X,I,KOR,Korea,CPI,,\n"
)


def test_oecd_cpi_sorts_and_keeps_the_missing_month():
    df = sdmx.parse_oecd_cpi(OECD_CSV.encode())
    assert set(df["series"]) == {"USA", "KOR"} and df["vintage"].isna().all()
    usa = df[df["series"] == "USA"]
    assert usa["date"].tolist() == [pd.Timestamp("2025-09-01"), pd.Timestamp("2025-11-01")]   # 2025-10 없음


def test_row_order_does_not_change_the_table_hash():
    head, *rows = OECD_CSV.strip().split("\n")
    shuffled = "\n".join([head, rows[2], rows[0], rows[3], rows[1]]) + "\n"
    assert (file_parsers.data_hash(sdmx.parse_oecd_cpi(OECD_CSV.encode()))
            == file_parsers.data_hash(sdmx.parse_oecd_cpi(shuffled.encode())))


def test_sahm_series_join_area_and_measure():
    csv = ("REF_AREA,MEASURE,TIME_PERIOD,OBS_VALUE\n"
           "USA,LORTRESA,2024-08,0.5667\nUSA,LORTRERS,2024-08,1\nKOR,LORTRESA,2026-10,-0.1\n")
    assert set(sdmx.parse_oecd_sahm(csv.encode())["series"]) == {"USA_LORTRESA", "USA_LORTRERS", "KOR_LORTRESA"}


def test_bis_quarters_start_the_quarter():
    csv = ("FREQ,BORROWERS_CTY,TC_BORROWERS,TC_LENDERS,CG_DTYPE,TIME_PERIOD,OBS_VALUE\n"
           "Q,KR,P,A,C,2026-Q1,-15.1257\nQ,KR,P,A,C,2025-Q4,-8.6642\n")
    df = sdmx.parse_bis_credit_gap(csv.encode())
    assert df["series"].unique().tolist() == ["KR_C"]
    assert df["date"].tolist() == [pd.Timestamp("2025-10-01"), pd.Timestamp("2026-01-01")]


@pytest.mark.parametrize("body", [
    "BORROWERS_CTY,DSR_BORROWERS,TIME_PERIOD,OBS_VALUE\nKR,P,2026-Q1,19.3\nKR,P,2026-Q1,19.4\n",
    "BORROWERS_CTY,DSR_BORROWERS,TIME_PERIOD,OBS_VALUE\nKR,P,2026,19.3\n",
    "BORROWERS_CTY,TIME_PERIOD,OBS_VALUE\nKR,2026-Q1,19.3\n",
])
def test_duplicates_unknown_periods_and_missing_columns_raise(body):
    with pytest.raises(ValueError, match="bis_dsr"):
        sdmx.parse_bis_dsr(body.encode())
```

  - `tests/test_public_files_manifest.py`의 `KEYS`에 `oecd_cpi`, `oecd_sahm`, `bis_credit_gap`, `bis_dsr`를 더한다.
  - 같은 파일에 단정을 하나 더한다: `manifest.FILE_DATASETS["bis_credit_gap"] == ("series", ("bis_credit_gap",))`.

- [ ] **Step 2: 실패 확인**
  - Run: `uv run pytest tests/test_sdmx_parsers.py tests/test_public_files_manifest.py -q`
  - Expected: FAIL (`ModuleNotFoundError: qdata.store.sdmx_parsers`)

- [ ] **Step 3: `sdmx_parsers.py`를 만들고 `PARSERS`·manifest에 넷씩 더한다**

- [ ] **Step 4: 통과 확인**
  - Run: `uv run pytest tests/test_sdmx_parsers.py tests/test_public_files_manifest.py tests/test_public_files_ingest.py tests/test_public_files_store.py -q`
  - Expected: PASS. P0b-2 수집기·빌더는 키 목록만 따라가므로 코드 변경 없이 새 키를 받는다.

- [ ] **Step 5: 커밋**

```bash
git add src/qdata/store/sdmx_parsers.py src/qdata/store/file_parsers.py src/qdata/manifest.py tests/test_sdmx_parsers.py tests/test_public_files_manifest.py
git commit -m "feat(files): OECD CPI·Sahm과 BIS 신용갭·DSR을 공개 파일 키로 — SDMX CSV 파서"
```

### Task 3: OECD CLI 개정 이력 수집 + clean + 데이터셋 → clean 표

**Files:**
- Create: `src/qdata/ingest/oecd_revisions.py`, `src/qdata/store/oecd_revisions.py`
- Modify: `src/qdata/manifest.py` (`FILE_DATASETS["oecd_cli_rev"]`, `FILE_DATASET_CLEAN`)
- Modify: `src/qdata/store/__init__.py` (`build_clean_oecd_cli_revisions`를 import와 `__all__`에 더한다)
- Modify: `src/qdata/api.py` (`FILE_DATASET_CLEAN` 경로, `coverage()`), `src/qdata/store/lake.py` (`connect()` 뷰)
- Test: `tests/test_oecd_revisions.py`, `tests/test_api_public_files.py`(더함)

**Interfaces:**
- Consumes:
  - P0b-2의 `_http.get_conditional`·`Fetched`·`HttpError`, `public_files.RobotsCheck`·`RobotsUnavailable`
  - `lake.write_raw_snapshot`·`write_clean`
  - `tests/http_fakes.py`의 `fake_get`(`add(url, *responses)`, `calls`, `calls_for(url)`)
- Produces (`ingest/oecd_revisions.py`)
  - `SOURCE = "oecd_cli_revisions"`, `OECD_PAUSE_SEC = 6.0`, `EDITION_BATCH = 12`
  - `EDITIONS_URL`, `DATA_URL`: Global Constraints 사실 표의 두 주소. 자리표시자는 `{country}`와 `{editions}`이고, `editions=""`이면 전체 이력이다.
  - `parse_editions(xml: bytes) -> list[str]`
    - `<common:KeyValue id="EDITION">` 블록 안의 `<common:Value>` 값들을 정렬해 돌려준다(정규식, DOTALL).
    - 블록이 없거나, 값이 0개이거나, `^\d{6}$`에 맞지 않는 값이 있으면 `ValueError`다.
  - `parse_revisions_csv(content: bytes, country: str) -> pd.DataFrame`
    - `pd.read_csv(..., dtype=str, keep_default_na=False)`로 읽는다. 열은 원본 그대로이고, 값은 모두 문자열이다.
    - `TIME_PERIOD`가 빈 행(시리즈 속성 행)은 버린다.
    - 아래는 `ValueError(f"oecd_cli_rev/{country}: …")`다.
      - `REF_AREA`·`EDITION`·`TIME_PERIOD`·`OBS_VALUE` 열이 없다.
      - `REF_AREA`가 `country`가 아니다.
      - `EDITION`이 `^\d{6}$`, `TIME_PERIOD`가 `^\d{4}-\d{2}$`에 맞지 않는다.
      - `(EDITION, TIME_PERIOD)`가 겹친다.
  - `local_editions(root: Path, country: str) -> set[str]`: 그 나라 raw 파일 전부의 `EDITION` 열 합집합이다.
  - `fetch_oecd_cli_revisions(root: Path, countries: Sequence[str] | None = None, today: str | None = None, robots: RobotsCheck | None = None) -> dict[str, str]`
    - `countries=None`이면 `manifest.OECD_CLI_COUNTRIES`다.
    - 키는 `oecd_cli_rev/{country}`이고, 상태는 `new`·`unchanged`·`failed:robots`·`failed:<예외 이름>`이다.
    - 예외를 올리지 않는다. 실패는 `[warn] oecd_cli_rev/{country}: {예외 이름}: {메시지}`를 출력하고 다음 나라로 간다.
    - HTTP는 `_http.get_conditional`을 모듈 속성으로 부른다(`from qdata.ingest import _http`). `fake_get`이 바꿔 끼우는 지점이다.
    - 쉬기는 모듈 속성 `_sleep = time.sleep`으로 부른다. 테스트가 바꿔 끼운다.
- Produces (`store/oecd_revisions.py`): `build_clean_oecd_cli_revisions(root: Path) -> Path`. raw가 없으면 `FileNotFoundError`다(hydrate가 건너뛴다).
- manifest
  - `FILE_DATASETS["oecd_cli_rev"] = ("data_month", ())`
  - `FILE_DATASET_CLEAN = {"ads": "ads_vintages", "oecd_cli_rev": "oecd_cli_revisions"}`. `bok_fsi`는 Task 4가 더한다.

`fetch_oecd_cli_revisions` 순서 (나라마다):
1. `raw/oecd_cli_revisions/{country}/{today}.parquet`이 있으면 요청 없이 `unchanged`다.
2. `robots.allowed(판 목록 주소)`가 False면 `failed:robots`다.
3. 판 목록을 받는다(`timeout=60`). `missing`은 목록에 있고 `local_editions`에 없는 판이다. 비었으면 `unchanged`다.
4. 자료를 받는다.
   - 로컬 판이 하나도 없으면 전체 이력 한 번이다(`editions=""`, `timeout=300`). 기대 판은 목록 전체다.
   - 아니면 `missing`을 `EDITION_BATCH`개씩 `+`로 이어 요청한다(`timeout=120`). 기대 판은 그 묶음이다.
5. OECD 요청(판 목록과 자료)마다 앞에서 `_sleep(OECD_PAUSE_SEC)`를 부른다. robots.txt 조회는 세지 않는다. 같은 회차에 공개 파일 `oecd_cpi`·`oecd_sahm`이 같은 호스트에 막 요청했기 때문에 첫 요청 앞에서도 쉰다.
6. 응답마다 `parse_revisions_csv`를 돈다. 받은 판 집합이 기대 판과 다르면 그 나라는 `failed:ValueError`이고 아무것도 쓰지 않는다. 메시지에 빠진 판과 요청 밖 판을 넣는다.
   - 2026-12-05 표본에서 판 목록과 전체 이력의 판 집합은 세 나라 모두 같았다(USA 305, KOR·CHN 242).
7. 모은 행을 `write_raw_snapshot(root, SOURCE, country, df, today)`로 쓰고 `new`다.

`build_clean_oecd_cli_revisions` 규칙:
- 모든 나라·모든 raw 파일의 `REF_AREA, EDITION, TIME_PERIOD, OBS_VALUE`를 읽는다.
- `series = REF_AREA`, `date = to_datetime(TIME_PERIOD, format="%Y-%m")`, `vintage = to_datetime(EDITION, format="%Y%m")`, `value = to_numeric(OBS_VALUE, errors="coerce")`. 값이 NaN인 행은 뺀다.
- 같은 행은 하나만 남긴다. `[series, date, vintage]`가 같은데 값이 다르면 `ValueError`다. 메시지는 `oecd_cli_rev`로 시작하고 첫 충돌 행을 넣는다.
- 열 `[series, date, vintage, value]`, 정렬 `[series, vintage, date]`로 `write_clean(df, root / "clean" / "oecd_cli_revisions.parquet")`.

API 규칙 (P0b-2 Task 5의 ADS 특례를 바꾼다):
- `FILE_DATASET_CLEAN`에 있는 데이터셋은 그 clean을 읽는다. 열은 `[series, date, vintage, value]`이고 `dataset` 열이 없다. 나머지 빈티지 데이터셋은 지금처럼 `file_vintages`를 `dataset`으로 거른다.
- ADS의 빈티지 창 조회(120일)는 `ads`에만 둔다.
- `oecd_cli_rev`는 `data_month`라서 `load_file_asof`가 `ValueError`다. 독스트링에 적는다: `vintage`는 판 월이다. 공표 시점 규칙(Insight 설계 §8.2)은 소비자가 붙인다.
- `coverage()`에 `("oecd_cli_revisions", "oecd_cli_revisions", "series", "value", "vintage")`를, `connect()` 뷰에 `oecd_cli_revisions`를 더한다.
- P0b-2 빌더 `build_clean_public_files`는 raw 키가 없는 데이터셋을 건너뛴다(P0b-2 Task 5 규칙). 그래서 `oecd_cli_rev`·`bok_fsi`는 `file_vintages`에 들어가지 않는다.

- [ ] **Step 1: 실패하는 테스트** — `tests/test_oecd_revisions.py` (`from qdata.ingest import oecd_revisions as rev`, `from qdata.store import oecd_revisions as store_rev`, `from qdata.ingest._http import Fetched`, `from qdata.store import write_raw_snapshot`)

```python
def xml(*editions):
    vals = "".join(f"<common:Value>{e}</common:Value>\n" for e in editions)
    return (f'<structure:CubeRegion include="true">\n<common:KeyValue id="EDITION">\n{vals}'
            "</common:KeyValue>\n</structure:CubeRegion>").encode()


def rev_csv(rows, extra=""):
    head = "STRUCTURE,REF_AREA,FREQ,MEASURE,EDITION,TIME_PERIOD,OBS_VALUE\n"
    return (head + "".join(f"DATAFLOW,KOR,M,LI_AA,{e},{p},{v}\n" for e, p, v in rows) + extra).encode()


def put_rev(root, country, rows, asof):
    df = rev.parse_revisions_csv(rev_csv(rows).replace(b",KOR,", f",{country},".encode()), country)
    write_raw_snapshot(root, rev.SOURCE, country, df, asof)


@pytest.fixture
def pauses(monkeypatch):
    seen = []
    monkeypatch.setattr(rev, "_sleep", seen.append)
    return seen


def test_parse_editions_reads_the_edition_block():
    assert rev.parse_editions(xml("202611", "202610")) == ["202610", "202611"]


@pytest.mark.parametrize("body", [b"<x/>", xml(), xml("2026-11")])
def test_parse_editions_rejects_empty_or_malformed(body):
    with pytest.raises(ValueError):
        rev.parse_editions(body)


def test_csv_keeps_edition_as_text_and_drops_attribute_rows():
    df = rev.parse_revisions_csv(rev_csv([("202611", "2026-10", "100.1")],
                                         extra="DATAFLOW,KOR,M,LI_AA,202611,,\n"), "KOR")
    assert df["EDITION"].tolist() == ["202611"] and df["OBS_VALUE"].tolist() == ["100.1"]


@pytest.mark.parametrize("rows", [
    [("202611", "2026-10", "1"), ("202611", "2026-10", "2")],
    [("20261", "2026-10", "1")],
    [("202611", "2026-Q4", "1")],
])
def test_csv_rejects_duplicates_and_bad_codes(rows):
    with pytest.raises(ValueError, match="oecd_cli_rev/KOR"):
        rev.parse_revisions_csv(rev_csv(rows), "KOR")


def test_first_run_takes_full_history_then_only_new_editions(tmp_path, fake_get, pauses):
    fake_get.add(rev.EDITIONS_URL.format(country="KOR"),
                 Fetched(200, xml("202609", "202610"), None, None),
                 Fetched(200, xml("202609", "202610", "202611"), None, None))
    fake_get.add(rev.DATA_URL.format(country="KOR", editions=""),
                 Fetched(200, rev_csv([("202609", "2026-08", "1"), ("202610", "2026-09", "2")]), None, None))
    fake_get.add(rev.DATA_URL.format(country="KOR", editions="202611"),
                 Fetched(200, rev_csv([("202611", "2026-10", "3")]), None, None))
    assert rev.fetch_oecd_cli_revisions(tmp_path, ["KOR"], today="2026-12-07") == {"oecd_cli_rev/KOR": "new"}
    assert rev.fetch_oecd_cli_revisions(tmp_path, ["KOR"], today="2026-12-08") == {"oecd_cli_rev/KOR": "new"}
    day2 = pd.read_parquet(tmp_path / "raw/oecd_cli_revisions/KOR/2026-12-08.parquet")
    assert day2["EDITION"].unique().tolist() == ["202611"]
    assert pauses == [rev.OECD_PAUSE_SEC] * 4


def test_missing_editions_go_in_batches_of_twelve(tmp_path, fake_get, pauses):
    put_rev(tmp_path, "KOR", [("202412", "2024-11", "1")], "2026-12-01")
    new = [f"2025{m:02d}" for m in range(1, 13)] + ["202601"]
    fake_get.add(rev.EDITIONS_URL.format(country="KOR"), Fetched(200, xml("202412", *new), None, None))
    for chunk in (new[:12], new[12:]):
        fake_get.add(rev.DATA_URL.format(country="KOR", editions="+".join(chunk)),
                     Fetched(200, rev_csv([(e, "2024-11", "1") for e in chunk]), None, None))
    assert rev.fetch_oecd_cli_revisions(tmp_path, ["KOR"], today="2026-12-07") == {"oecd_cli_rev/KOR": "new"}
    assert len(pd.read_parquet(tmp_path / "raw/oecd_cli_revisions/KOR/2026-12-07.parquet")) == 13


def test_returned_editions_must_match_the_request(tmp_path, fake_get, pauses):
    put_rev(tmp_path, "KOR", [("202610", "2026-09", "1")], "2026-12-01")
    fake_get.add(rev.EDITIONS_URL.format(country="KOR"), Fetched(200, xml("202610", "202611"), None, None))
    fake_get.add(rev.DATA_URL.format(country="KOR", editions="202611"),
                 Fetched(200, rev_csv([("202610", "2026-09", "1")]), None, None))
    assert rev.fetch_oecd_cli_revisions(tmp_path, ["KOR"], today="2026-12-07") == {"oecd_cli_rev/KOR": "failed:ValueError"}
    assert not (tmp_path / "raw/oecd_cli_revisions/KOR/2026-12-07.parquet").exists()


def test_todays_file_skips_and_one_failure_does_not_stop_others(tmp_path, fake_get, pauses):
    put_rev(tmp_path, "KOR", [("202611", "2026-10", "1")], "2026-12-07")
    got = rev.fetch_oecd_cli_revisions(tmp_path, ["USA", "KOR"], today="2026-12-07")
    assert got == {"oecd_cli_rev/USA": "failed:HttpError", "oecd_cli_rev/KOR": "unchanged"}   # USA 판 목록은 기본 404
    assert fake_get.calls_for(rev.EDITIONS_URL.format(country="KOR")) == []


def test_clean_vintage_is_the_edition_month_and_conflicts_raise(tmp_path):
    put_rev(tmp_path, "KOR", [("202610", "2026-09", "1.5"), ("202611", "2026-09", "1.6")], "2026-12-07")
    out = pd.read_parquet(store_rev.build_clean_oecd_cli_revisions(tmp_path))
    assert out.columns.tolist() == ["series", "date", "vintage", "value"]
    assert out["vintage"].tolist() == [pd.Timestamp("2026-10-01"), pd.Timestamp("2026-11-01")]
    put_rev(tmp_path, "KOR", [("202611", "2026-09", "9.9")], "2026-12-08")
    with pytest.raises(ValueError, match="oecd_cli_rev"):
        store_rev.build_clean_oecd_cli_revisions(tmp_path)
```

  - `tests/test_api_public_files.py`에 더한다. `cli_rev_built`는 `put_rev`로 KOR 두 행을 쓰고 `build_clean_oecd_cli_revisions(lake_env)`를 돈다.

```python
def test_cli_revisions_are_vintages_without_asof(lake_env, cli_rev_built):
    v = api.load_file_vintages("oecd_cli_rev", series=["KOR"])
    assert v.columns.tolist() == ["series", "date", "vintage", "value"] and len(v) == 2
    with pytest.raises(ValueError):
        api.load_file_asof("oecd_cli_rev", "2026-12-01")
    assert "oecd_cli_revisions" in set(api.coverage()["source"])
    assert lake.connect(lake_env).execute("select count(*) from oecd_cli_revisions").fetchone()[0] == 2
```

- [ ] **Step 2: 실패 확인**
  - Run: `uv run pytest tests/test_oecd_revisions.py tests/test_api_public_files.py -q`
  - Expected: FAIL (`ModuleNotFoundError: qdata.ingest.oecd_revisions`)

- [ ] **Step 3: 두 모듈과 manifest·API·뷰를 위 규칙대로 만든다**

- [ ] **Step 4: 통과 확인** (ADS 경로가 표로 옮겨도 그대로인지 함께 본다)
  - Run: `uv run pytest tests/test_oecd_revisions.py tests/test_api_public_files.py tests/test_ads_vintages.py tests/test_public_files_store.py tests/test_public_files_manifest.py tests/test_public_api.py -q`
  - Expected: PASS

- [ ] **Step 5: 커밋**

```bash
git add src/qdata/ingest/oecd_revisions.py src/qdata/store/oecd_revisions.py src/qdata/store/__init__.py src/qdata/manifest.py src/qdata/api.py src/qdata/store/lake.py tests/test_oecd_revisions.py tests/test_api_public_files.py
git commit -m "feat(oecd): CLI 개정 이력 판별 수집 — 새 판만 받고 요청한 판이 모두 와야 쓴다"
```

### Task 4: 한국은행 금융불안지수 판별 수집 + clean

**Files:**
- Create: `src/qdata/ingest/bok_fsi.py`, `src/qdata/store/bok_fsi.py`
- Modify: `src/qdata/manifest.py` (`FILE_DATASETS["bok_fsi"]`, `FILE_DATASET_CLEAN["bok_fsi"]`)
- Modify: `src/qdata/store/__init__.py` (`build_clean_bok_fsi`를 import와 `__all__`에), `src/qdata/api.py` (`coverage()`), `src/qdata/store/lake.py` (`connect()`)
- Test: `tests/test_bok_fsi.py`, `tests/test_api_public_files.py`(더함)

**Interfaces:**
- Consumes: Task 3과 같은 HTTP·robots·raw 도구, `tests.files_samples.xlsx(sheets: dict[str, list[list]]) -> bytes`(P0b-2)
- Produces (`ingest/bok_fsi.py`)
  - `SOURCE = "bok_fsi"`, `FSI_FIRST_EDITION = "2023-12"`, `FSI_SHEETS = ("<개관 1>", "<금융안정 주요 지표1>")`
  - `CONTENTS_URL`, `VIEW_URL`(`{ntt_id}`), `DOWNLOAD_URL`(`{atch_file_id}`, `{file_sn}`): Global Constraints 사실 표의 주소
  - `class Report(NamedTuple)`: `ntt_id: str`, `edition: str`(`YYYY-MM`)
  - `find_reports(html: str) -> list[Report]`
    - 정규식 `href="/portal/bbs/P0000593/view\.do\?nttId=(\d+)[^"]*"\s*>\s*<span class="t">[^<]*</span>\s*<span class="title">금융안정보고서\((\d{4})년\s*(\d{1,2})월\)</span>`
    - 나온 순서를 지키고 `ntt_id`가 겹치면 하나만 둔다. 2026-12-07 실제 페이지에서 목록 4개, 보기 화면 관련 목록 4개가 이 식에 맞았다.
  - `class ViewInfo(NamedTuple)`: `posted: str`(`YYYY-MM-DD`), `atch_file_id: str`, `file_sn: str`, `file_name: str`, `related: list[Report]`
  - `parse_view(html: str) -> ViewInfo`
    - 등록일: `등록일</dt>\s*<dd class="date">(\d{4})\.(\d{2})\.(\d{2})</dd>`
    - 첨부: `href="/fileSrc/portal/([0-9a-f]+)/(\d+)/[^"]+"\s+title="([^"]*그림 데이터[^"]*\.xlsx)"`. 정확히 하나여야 한다.
    - `related`는 `find_reports(html)`이다.
    - 등록일이 없거나 첨부가 0개·2개 이상이면 `ValueError(f"bok_fsi: …")`다.
  - `parse_fsi(content: bytes) -> pd.DataFrame`: 열 `[date, value]`, `date` 오름차순
  - `fetch_bok_fsi(root: Path, today: str | None = None, robots: RobotsCheck | None = None) -> dict[str, str]`
    - 판마다 키 `bok_fsi/{edition}`이고 상태는 `new` 또는 `failed:<예외 이름>`이다.
    - 새 판이 없으면 `{"bok_fsi": "unchanged"}`다. 목록 단계가 실패하면 `{"bok_fsi": "failed:<…>"}`다(`failed:robots` 포함).
    - 예외를 올리지 않는다. HTTP·쉬기 규약은 Task 3과 같다(쉬기는 P0b-2 `get_conditional`의 1초만 쓴다).
- Produces (`store/bok_fsi.py`): `build_clean_bok_fsi(root: Path) -> Path`. raw가 없으면 `FileNotFoundError`다.
- manifest: `FILE_DATASETS["bok_fsi"] = ("release", ())`, `FILE_DATASET_CLEAN["bok_fsi"] = "bok_fsi"`

`parse_fsi` 규칙 (다섯 판 실측, Global Constraints 판별 표):
- 엔진은 함수 안에서만 쓴다(P0b-2 import 제약). 시트는 `FSI_SHEETS` 가운데 처음 있는 것이다. 없으면 `ValueError`다.
- `header=None, dtype=object`로 읽는다. 4행 B(strip)가 `금융불안지수(FSI)`, 5행 B가 `1998.1=100`이 아니면 `ValueError`다.
- 6행부터 A열을 읽는다.
  - 빈 칸은 건너뛴다. 문자열은 strip, 숫자는 `repr(float(a))`로 바꾼다.
  - `^(\d{4})\.(\d{1,2})P?$`에 맞으면 자료 행이다. `P`(잠정치)는 버리고 값은 그대로 쓴다.
  - 맞지 않는 값이 마지막 자료 행보다 앞에 있으면 `ValueError`다. 뒤에 있으면 꼬리(`차례로 가기`)라 무시한다.
- B는 int·float이고 NaN이 아니어야 한다. 값은 `round(float(b), 6)`이다.
- 달이 겹치거나 빠지면 `ValueError`다. 10월이 숫자로 적히면 1월과 겹쳐 여기서 잡힌다.
- 모든 `ValueError` 메시지는 `bok_fsi`로 시작한다.

`fetch_bok_fsi` 순서:
1. 요청하는 주소마다 `robots.allowed(url)`를 먼저 본다. 목록 주소가 막히면 `{"bok_fsi": "failed:robots"}`, 판 주소가 막히면 그 판이 `failed:robots`다.
2. 목록을 받아(`timeout=60`) `find_reports`를 돈다. 0개면 목록 단계 실패(`ValueError`, "금융안정보고서 목록을 찾지 못함")다.
3. 대기열은 `edition >= FSI_FIRST_EDITION`이고 `raw/bok_fsi/{edition}/`이 없는 판이다. 목록 순서대로 넣는다.
4. 대기열에서 하나씩 꺼낸다.
   - 보기 화면을 받아(`timeout=60`) `parse_view`를 돈다.
   - `related` 가운데 처음 보는 `ntt_id`이고 3의 조건에 맞는 판을 대기열 끝에 더한다. 첫 회차는 이 길로 2023-12판을 찾는다.
   - `file_name`에 `({연}년 {월}월)`(예: `(2026년 6월)`)이 없으면 `ValueError`다. 다른 판 첨부를 받지 않으려는 것이다.
   - `DOWNLOAD_URL`로 받는다(`timeout=300`). `parse_fsi`가 통과해야 raw에 쓴다.
   - `write_raw_snapshot(root, SOURCE, edition, 한 행 DataFrame, today)`. 열 순서는 Global Constraints raw 레이아웃이다.
5. 판 하나의 실패는 `[warn] bok_fsi/{edition}: {예외 이름}: {메시지}`를 내고 다음 판으로 간다.

`build_clean_bok_fsi` 규칙:
- 판 디렉터리마다 가장 이른 asof 파일 하나를 읽는다. 판은 한 번만 받으므로 보통 하나다.
- `parse_fsi(content)`에 `series="FSI"`, `vintage=to_datetime(posted, format="%Y-%m-%d")`를 붙인다. 파싱이 실패하면 판 이름을 넣은 `ValueError`다. 판 하나가 빈티지 하나이므로 건너뛰지 않는다.
- 열 `[series, date, vintage, value]`, 정렬 `[series, vintage, date]`로 `clean/bok_fsi.parquet`에 쓴다.
- API는 `release` 규칙 그대로다. `coverage()`에 `("bok_fsi", "bok_fsi", "series", "value", "vintage")`를, `connect()` 뷰에 `bok_fsi`를 더한다.

- [ ] **Step 1: 실패하는 테스트** — `tests/test_bok_fsi.py` (`from qdata.ingest import bok_fsi as bok`, `from tests.files_samples import xlsx`)

```python
def fsi_book(rows, sheet="<개관 1>", head="금융불안지수(FSI)"):
    top = [["<개관 1> 금융불안지수(FSI)"], ["자료 : 한국은행"], [None], ["항목", head], ["단위", "1998.1=100"]]
    return xlsx({"차례": [["차례"]], sheet: top + rows + [[None, None], ["차례로 가기", None]]})


def months(first, last, value=1.0):          # "2025.9" 꼴 문자열 행 (2023-12판 형식)
    out, d = [], pd.Timestamp(first)
    while d <= pd.Timestamp(last):
        out.append([f"{d.year}.{d.month}", value])
        d += pd.offsets.MonthBegin()
    return out


def list_html(*reports):
    return "".join(f'<a href="/portal/bbs/P0000593/view.do?nttId={n}&menuNo=200068&relate=Y">\n'
                   f'  <span class="t">금융안정보고서</span>\n  <span class="title">금융안정보고서({y}년 {m}월)</span>\n'
                   for n, y, m in reports)


def view_html(posted, atch, y, m, related=()):
    return (f'<dt>등록일</dt>\n<dd class="date">{posted}</dd>\n'
            f'<a href="/fileSrc/portal/{atch}/1/r.pdf" title="금융안정보고서({y}년 {m}월).pdf">'
            f'<a href="/fileSrc/portal/{atch}/2/f.xlsx" title="금융안정보고서({y}년 {m}월) 그림 데이터.xlsx">'
            + list_html(*related))


def test_fsi_reads_mixed_periods_and_the_preliminary_mark():
    df = bok.parse_fsi(fsi_book([[2008.9, 1.0], ["2008.10", 2.0], [2008.11, 3], ["2008.12P", 16.399999999999999]]))
    assert df["date"].tolist() == list(pd.date_range("2008-09-01", "2008-12-01", freq="MS"))
    assert df["value"].tolist() == [1.0, 2.0, 3.0, 16.4]


def test_fsi_reads_the_2023_sheet_name():
    assert len(bok.parse_fsi(fsi_book(months("2007-01-01", "2023-11-01"), sheet="<금융안정 주요 지표1>"))) == 203


@pytest.mark.parametrize("book", [
    fsi_book([[2008.9, 1.0], [2008.1, 2.0]]),                     # 10월이 숫자 → 1월과 겹침
    fsi_book([[2008.9, 1.0], [2008.11, 3.0]]),                    # 빠진 달
    fsi_book([[2008.9, 1.0], ["주석", None], ["2008.10", 2.0]]),  # 자료 사이의 다른 값
    fsi_book([[2008.9, None]]),                                    # 값 없음
    fsi_book([[2008.9, 1.0]], head="금융취약성지수(FVI)"),
    fsi_book([[2008.9, 1.0]], sheet="<기타>"),
])
def test_fsi_rejects_layout_changes(book):
    with pytest.raises(ValueError, match="bok_fsi"):
        bok.parse_fsi(book)


def test_first_run_reaches_older_editions_through_the_related_list(tmp_path, fake_get):
    page = Fetched(200, list_html(("11062197", 2026, 6)).encode(), None, None)
    fake_get.add(bok.CONTENTS_URL, page, page)
    fake_get.add(bok.VIEW_URL.format(ntt_id="11062197"), Fetched(200, view_html(
        "2026.06.24", "aa", 2026, 6, related=[("10081414", 2023, 12), ("9000001", 2023, 6)]).encode(), None, None))
    fake_get.add(bok.VIEW_URL.format(ntt_id="10081414"),
                 Fetched(200, view_html("2023.12.28", "bb", 2023, 12).encode(), None, None))
    fake_get.add(bok.DOWNLOAD_URL.format(atch_file_id="aa", file_sn="2"),
                 Fetched(200, fsi_book(months("2008-01-01", "2026-05-01")), None, None))
    fake_get.add(bok.DOWNLOAD_URL.format(atch_file_id="bb", file_sn="2"),
                 Fetched(200, fsi_book(months("2007-01-01", "2023-11-01"), sheet="<금융안정 주요 지표1>"), None, None))
    assert bok.fetch_bok_fsi(tmp_path, today="2026-12-07") == {"bok_fsi/2026-06": "new", "bok_fsi/2023-12": "new"}
    assert fake_get.calls_for(bok.VIEW_URL.format(ntt_id="9000001")) == []          # 2023-12 전 판은 받지 않는다
    row = pd.read_parquet(tmp_path / "raw/bok_fsi/2026-06/2026-12-07.parquet").iloc[0]
    assert (row["ntt_id"], row["posted"]) == ("11062197", "2026-06-24")
    assert bok.fetch_bok_fsi(tmp_path, today="2026-12-08") == {"bok_fsi": "unchanged"}


@pytest.mark.parametrize("y, m, book", [
    (2026, 5, fsi_book(months("2008-01-01", "2026-05-01"))),                          # 다른 판의 첨부
    (2026, 6, fsi_book(months("2008-01-01", "2026-05-01"), head="금융취약성지수(FVI)")),
])
def test_bad_edition_is_not_written_and_others_continue(tmp_path, fake_get, y, m, book):
    fake_get.add(bok.CONTENTS_URL, Fetched(200, list_html(("11062197", 2026, 6), ("10095308", 2025, 12)).encode(), None, None))
    fake_get.add(bok.VIEW_URL.format(ntt_id="11062197"), Fetched(200, view_html("2026.06.24", "aa", y, m).encode(), None, None))
    fake_get.add(bok.VIEW_URL.format(ntt_id="10095308"), Fetched(200, view_html("2025.12.23", "cc", 2025, 12).encode(), None, None))
    fake_get.add(bok.DOWNLOAD_URL.format(atch_file_id="aa", file_sn="2"), Fetched(200, book, None, None))
    fake_get.add(bok.DOWNLOAD_URL.format(atch_file_id="cc", file_sn="2"),
                 Fetched(200, fsi_book(months("2008-01-01", "2025-11-01")), None, None))
    got = bok.fetch_bok_fsi(tmp_path, today="2026-12-07")
    assert got == {"bok_fsi/2026-06": "failed:ValueError", "bok_fsi/2025-12": "new"}
    assert not (tmp_path / "raw/bok_fsi/2026-06").exists()


def test_empty_list_page_is_a_failure(tmp_path, fake_get):
    fake_get.add(bok.CONTENTS_URL, Fetched(200, b"<html></html>", None, None))
    assert bok.fetch_bok_fsi(tmp_path, today="2026-12-07") == {"bok_fsi": "failed:ValueError"}
```

  - `tests/test_api_public_files.py`에 더한다. `fsi_built`는 raw 한 행을 직접 쓰는 도우미로 두 판을 넣고 `build_clean_bok_fsi(lake_env)`를 돈다.
    - 2025-12판: 등록 `2025-12-23`, `months("2025-09-01", "2025-11-01")`
    - 2026-06판: 등록 `2026-06-24`, `months("2025-09-01", "2026-05-01")`

```python
def test_fsi_asof_takes_the_report_published_by_then(lake_env, fsi_built):
    assert api.load_file_asof("bok_fsi", "2026-06-23").index.max() == pd.Timestamp("2025-11-01")
    assert api.load_file_asof("bok_fsi", "2026-06-24").index.max() == pd.Timestamp("2026-05-01")
    with pytest.raises(KeyError, match="bok_fsi/FSI: 2023-01-01 이전 빈티지 없음 — 첫 빈티지 2025-12-23"):
        api.load_file_asof("bok_fsi", "2023-01-01")
    assert lake.connect(lake_env).execute("select count(distinct vintage) from bok_fsi").fetchone()[0] == 2
```

- [ ] **Step 2: 실패 확인**
  - Run: `uv run pytest tests/test_bok_fsi.py tests/test_api_public_files.py -q`
  - Expected: FAIL (`ModuleNotFoundError: qdata.ingest.bok_fsi`)

- [ ] **Step 3: 두 모듈과 manifest·API·뷰를 위 규칙대로 만든다**

- [ ] **Step 4: 통과 확인**
  - Run: `uv run pytest tests/test_bok_fsi.py tests/test_api_public_files.py tests/test_public_files_manifest.py tests/test_public_files_store.py tests/test_public_api.py -q`
  - Expected: PASS

- [ ] **Step 5: 커밋**

```bash
git add src/qdata/ingest/bok_fsi.py src/qdata/store/bok_fsi.py src/qdata/store/__init__.py src/qdata/manifest.py src/qdata/api.py src/qdata/store/lake.py tests/test_bok_fsi.py tests/test_api_public_files.py
git commit -m "feat(bok): 금융안정보고서 금융불안지수 판별 수집 — 등록일을 빈티지로"
```

### Task 5: `files update`에 두 원천 + 아침 단계 발행 목록 + hydrate + ADR-0041 + 문서

**Files:**
- Modify: `src/qdata/cli.py` (`files update`, `files rebuild`)
- Modify: `scripts/server/run_pipeline.sh` (`# 4c-files)` 블록), `scripts/hydrate.sh` (빌더 목록)
- Modify: `tests/test_cli_files.py`, `tests/test_pipeline_files.py`
- Create: `docs/adr/0041-oecd-bis-ecos-bok-fsi.md`
- Modify: `CLAUDE.md`, `README.md`

**Interfaces:**
- Consumes: `fetch_oecd_cli_revisions`·`build_clean_oecd_cli_revisions`(Task 3), `fetch_bok_fsi`·`build_clean_bok_fsi`(Task 4), P0b-2의 `files` 그룹
- Produces
  - `qdata files update`
    - `--key`가 없으면 공개 파일 다음에 `fetch_oecd_cli_revisions(root)`와 `fetch_bok_fsi(root)`를 돈다. 상태 줄 형식은 P0b-2와 같다(`{key}: {status}`).
    - `--key`를 주면 공개 파일만 받는다.
    - 빌더는 늘 넷 다 돈다. `build_clean_public_files`는 P0b-2 그대로다(예외면 종료 코드 1).
    - 새 빌더 둘은 따로 감싼다.
      - `FileNotFoundError`면 `{clean 이름}: raw 없음 — 건너뜀`을 출력한다. 실패가 아니다.
      - 다른 예외면 `[warn] {clean 이름}: {예외 이름}: {메시지}`를 출력하고 실패로 센다.
    - 종료 코드: 실패한 키나 새 빌더 실패가 있으면 3, 없으면 0이다.
  - `qdata files rebuild`: 새 빌더 둘도 돈다. raw가 없으면 그 빌더만 건너뛰고 알린다.
  - CLI가 부르는 넷은 `qdata.cli` 모듈 속성이다(P0b-2의 `cli_files` 규약). 테스트가 바꿔 끼운다.

단계 본문 (P0b-2 블록을 이것으로 바꾼다. 테스트가 고정한다):

```bash
  # 4c-files) 기관 공개 파일·Ken French·OECD 개정 이력·금융불안지수·ADS 빈티지 (ADR-0040, ADR-0041) — 아침 us_morning 회차, ALFRED 뒤.
  # 공개 파일은 내용이 바뀐 날만 raw에 남는다. 일부 파일만 실패하면(종료 코드 3) 받은 것은 발행하고 경고한다.
  # OECD 개정 이력과 금융불안지수는 로컬에 없는 판만 받는다. 두 clean은 따로 올려 공개 파일 발행을 막지 않는다.
  # ADS는 최신 파일(786KB)을 저장된 마지막 빈티지와 비교해 다를 때만 전체 zip(172MB)을 받는다.
  # 첫 ADS 회차는 빈티지 1,585개를 모두 읽는다. 상한에 걸리면 raw를 쓰지 않으므로 다음 회차가 처음부터 다시 한다.
  if [ "$PIPELINE_MODE" = "us_morning" ]; then
    FILES_RC=1
    if aws s3 sync $BUCKET/qdata-raw/raw/public_files /data/lake/raw/public_files --only-show-errors \
      && aws s3 sync $BUCKET/qdata-raw/raw/oecd_cli_revisions /data/lake/raw/oecd_cli_revisions --only-show-errors \
      && aws s3 sync $BUCKET/qdata-raw/raw/bok_fsi /data/lake/raw/bok_fsi --only-show-errors; then
      timeout 10m uv run qdata files update
      FILES_RC=$?
    fi
    if { [ "$FILES_RC" -eq 0 ] || [ "$FILES_RC" -eq 3 ]; } \
      && uv run qdata sync --raw --source public_files --source oecd_cli_revisions --source bok_fsi \
      && uv run qdata sync --only file_series --only file_vintages --only ken_french; then
      if [ "$FILES_RC" -eq 0 ]; then
        echo "Public files priority publish complete"
      else
        echo "[warn] 기관 공개 파일 일부 실패 — 받은 파일은 발행"
        OK=0
      fi
      if ! uv run qdata sync --only oecd_cli_revisions --only bok_fsi; then
        echo "[warn] OECD 개정 이력·금융불안지수 clean 발행 실패"
        OK=0
      fi
    else
      echo "[warn] 기관 공개 파일 수집·발행 실패"
      OK=0
    fi
    # (ADS 블록은 P0b-2 그대로)
  fi
```

- 원천 raw를 먼저 S3에서 내려받는다. 로컬 판 목록이 비면 OECD 개정 이력은 전체 이력을 다시 받고, 금융불안지수는 모든 판을 다시 받기 때문이다.
- `qdata sync --only`는 없는 clean이 하나라도 있으면 아무것도 올리지 않고 실패한다. 그래서 새 clean 둘은 따로 올린다.
  - 첫 회차에 한 원천이 통째로 실패하면 그 clean이 없어 이 명령이 실패하고 경고만 남는다. 다음 회차나 저녁 bulk sync가 채운다.

- [ ] **Step 1: 실패하는 테스트**
  - `tests/test_cli_files.py`
    - 기존 테스트가 네트워크를 타지 않게 `autouse` 픽스처를 둔다. 새 수집기 둘은 `{}`를 돌려주고, 새 빌더 둘은 `FileNotFoundError`를 올리게 바꿔 끼운다.

```python
def test_update_runs_new_sources_and_counts_their_failures(lake_env, monkeypatch):
    monkeypatch.setattr(cli_files, "fetch_public_files", lambda root, keys: {"ebp": "unchanged"})
    monkeypatch.setattr(cli_files, "build_clean_public_files", lambda root, progress: {})
    monkeypatch.setattr(cli_files, "fetch_oecd_cli_revisions", lambda root: {"oecd_cli_rev/KOR": "new"})
    monkeypatch.setattr(cli_files, "fetch_bok_fsi", lambda root: {"bok_fsi/2026-06": "failed:ValueError"})
    r = CliRunner().invoke(main, ["files", "update"])
    assert r.exit_code == 3
    assert "oecd_cli_rev/KOR: new" in r.output and "bok_fsi/2026-06: failed:ValueError" in r.output


def test_new_clean_failure_warns_without_blocking_public_files(lake_env, monkeypatch):
    built = []
    monkeypatch.setattr(cli_files, "fetch_public_files", lambda root, keys: {"ebp": "unchanged"})
    monkeypatch.setattr(cli_files, "build_clean_public_files", lambda root, progress: built.append(1) or {})

    def boom(root):
        raise ValueError("oecd_cli_rev: 충돌")

    monkeypatch.setattr(cli_files, "build_clean_oecd_cli_revisions", boom)
    r = CliRunner().invoke(main, ["files", "update"])
    assert r.exit_code == 3 and built == [1]
    assert "[warn] oecd_cli_revisions: ValueError: oecd_cli_rev: 충돌" in r.output
    assert "bok_fsi: raw 없음 — 건너뜀" in r.output


def test_key_option_fetches_public_files_only(lake_env, monkeypatch):
    called = []
    monkeypatch.setattr(cli_files, "fetch_public_files", lambda root, keys: {"ebp": "new"})
    monkeypatch.setattr(cli_files, "build_clean_public_files", lambda root, progress: {})
    monkeypatch.setattr(cli_files, "fetch_oecd_cli_revisions", lambda root: called.append(1) or {})
    monkeypatch.setattr(cli_files, "fetch_bok_fsi", lambda root: called.append(2) or {})
    assert CliRunner().invoke(main, ["files", "update", "--key", "ebp"]).exit_code == 0 and called == []
```

  - `tests/test_pipeline_files.py`
    - `FILES`를 아래로 바꾼다. `test_files_failure_does_not_stop_ads`의 기대값은 `FILES[:5] + ADS`가 된다.
    - 단계 위치 테스트(`test_stage_sits_after_alfred_and_before_forward_records`)는 그대로 통과해야 한다.

```python
FILES = [
    "aws s3 sync s3://test/qdata-raw/raw/public_files /data/lake/raw/public_files --only-show-errors",
    "aws s3 sync s3://test/qdata-raw/raw/oecd_cli_revisions /data/lake/raw/oecd_cli_revisions --only-show-errors",
    "aws s3 sync s3://test/qdata-raw/raw/bok_fsi /data/lake/raw/bok_fsi --only-show-errors",
    "timeout 10m", "run qdata files update",
    "run qdata sync --raw --source public_files --source oecd_cli_revisions --source bok_fsi",
    "run qdata sync --only file_series --only file_vintages --only ken_french",
    "run qdata sync --only oecd_cli_revisions --only bok_fsi",
]


def test_new_clean_sync_failure_keeps_public_files_published(tmp_path):
    calls, out, ok = run_stage(tmp_path, mode="us_morning", fail_at="sync --only oecd_cli_revisions")
    assert calls == FILES + ADS and ok == 0
    assert "Public files priority publish complete" in out
    assert "OECD 개정 이력·금융불안지수 clean 발행 실패" in out
```

- [ ] **Step 2: 실패 확인**
  - Run: `uv run pytest tests/test_cli_files.py tests/test_pipeline_files.py -q`
  - Expected: FAIL (`AttributeError: ... fetch_oecd_cli_revisions`, 호출 목록 불일치)

- [ ] **Step 3: CLI와 단계를 바꾼다**
  - `hydrate.sh`는 import 목록과 `for fn in (...)` 튜플 두 곳에 `build_clean_oecd_cli_revisions`·`build_clean_bok_fsi`를 더한다.

- [ ] **Step 4: 통과 확인 (파이프라인 계약 전체)**
  - Run: `uv run pytest tests/test_cli_files.py tests/test_pipeline_files.py tests/test_pipeline_alfred.py tests/test_pipeline_contract.py tests/test_fred_priority.py tests/test_pipeline_ecos.py tests/test_pipeline_us_failure.py tests/test_pipeline_forward.py tests/test_pipeline_ipo_stage.py tests/test_pipeline_forward_etp.py tests/test_pipeline_krx_catchup.py -q`
  - Expected: PASS

- [ ] **Step 5: ADR-0041** — `docs/adr/0041-oecd-bis-ecos-bok-fsi.md`
  - 머리: 제목 `# ADR-0041: OECD·BIS·ECOS 국면 입력과 한국은행 금융불안지수 판별 이력`, `- 날짜: <실행일>`, `- 상태: 채택`. 맥락·결정·결과 절을 둔다.
  - 맥락: 국면 모델 랩 P1b·P2의 한국·국제 카탈로그 행(Spec 목록)이 이 자료를 쓴다. 한국 공식 지표는 빈티지가 없다(설계 §12). 금융불안지수만 보고서 판으로 판별 이력을 만들 수 있다.
  - 결정
    - D1 범위
      - 중국 CLI와 ECOS 10개는 기존 레지스트리에 더한다. 원/달러는 1995년부터 받는다.
      - 뉴스심리지수는 월별만 받는다. 일별과 항목 코드가 같아 raw 키가 겹친다. 유일성 테스트로 막는다.
      - 뉴스심리지수 이력은 2026-09에 새 모형으로 바뀌었다. 그 전 구간은 사후 값이라는 점을 적는다(표시는 Insight 몫).
      - 회사채는 일별·월별을 둘 다 받는다. 월별이 1987년부터라 길다.
      - 설계의 `bis`는 `bis_credit_gap`·`bis_dsr` 두 키로 나눈다.
    - D2 OECD CPI·Sahm과 BIS는 공개 파일 키다.
      - P0b-2의 바뀜 판정(조건부 GET → 바이트 → 표 해시)을 그대로 쓴다. SDMX CSV는 행 순서가 섞여 오므로 파서가 정렬한다.
      - 미국 2025-10 CPI 결측(셧다운)은 채우지 않는다.
      - 중국 Sahm은 OECD에 없다.
    - D3 OECD CLI 개정 이력
      - 판 목록을 받아 로컬에 없는 판만 받는다. 요청한 판이 모두 와야 쓴다.
      - `vintage`는 판 월이고 공표일이 아니다. as-of는 거부하고, 공표 시점 규칙은 Insight pit 층이 붙인다.
      - 판이 없는 달(201607, 201608, 202003, 202408, 202508, 202608)은 정상이다.
      - 이미 받은 판을 OECD가 고쳐 다시 올리면 알아채지 못한다. 필요하면 `updatedAfter` 조회로 보강한다.
      - OECD 요청 사이는 6초다.
    - D4 금융불안지수
      - 판 찾기는 금융안정보고서 목록과 보기 화면의 관련 목록이다. 2023-12판(개편 뒤 첫 판)부터 받는다.
      - robots가 `/fileSrc/`를 막으므로 첨부 번호는 링크에서 읽기만 하고 `fileDown.do`로 받는다.
      - `vintage`는 보고서 등록일이다. 마지막 달 잠정치(`P`)는 그 판의 값 그대로 쓴다.
      - 판은 한 번만 받는다. 같은 판 파일을 한국은행이 바꿔 올리면 알아채지 못한다.
      - 2023-12판 `<참고7>그림1`의 신·기존 FSI(1996.1~)는 지금 읽지 않는다. raw에 원본이 남는다.
    - D5 운영
      - 같은 아침 단계 `# 4c-files)`에서 돈다. 두 원천 raw를 먼저 내려받는다.
      - 두 clean은 따로 올린다. 첫 회차에 한 원천이 통째로 실패하면 그 발행만 경고로 남는다.
      - 저녁 full 회차의 `macro update`가 중국 CLI·ECOS를 받는다. 파이프라인 문자열은 바꾸지 않는다.
    - D6 미룬 것
      - 2023-12 이전 금융안정보고서 판은 받지 않는다. 목록이 스크립트로 그려지고 지수 척도가 다르다.
      - 금융불안지수 주의·위기 문턱(12·24)의 출처 확인은 P1b 몫이다.
  - 결과: Task 6 실측(첫 회차 시간·최대 RSS, raw·clean 크기)을 적는다.

- [ ] **Step 6: CLAUDE.md·README**
  - CLAUDE.md
    - 탐색표: `store/sdmx_parsers.py`, `ingest/oecd_revisions.py`, `store/oecd_revisions.py`, `ingest/bok_fsi.py`, `store/bok_fsi.py`
    - 수집·발행 규칙: `4c-files`가 두 원천도 돈다.
  - README
    - §3 API 종류 표에 데이터셋 여섯
    - 레이아웃 절에 raw·clean 둘씩

- [ ] **Step 7: 커밋**

```bash
git add src/qdata/cli.py scripts/server/run_pipeline.sh scripts/hydrate.sh tests/test_cli_files.py tests/test_pipeline_files.py docs/adr/0041-oecd-bis-ecos-bok-fsi.md CLAUDE.md README.md
git commit -m "feat(files): 아침 단계에 OECD 개정 이력·금융불안지수 — 두 clean은 따로 발행"
```

### Task 6: 실제 원천 확인 + 로컬 측정 + PR + 병합 뒤 확인

**Files:**
- Create: `tests/test_regime_sdmx_live.py`
- Modify: `tests/test_public_files_live.py` (P0b-2 `FACTS`에 SDMX 키 넷)

**Interfaces:**
- Produces: PR 본문과 ADR-0041 결과 절의 측정값. P1b·P2 계획이 이 커버리지를 전제로 한다.

- [ ] **Step 1: 네트워크 테스트** — Global Constraints 사실 표의 값을 실제 원천으로 확인한다.
  - 모두 `pytestmark = pytest.mark.network`다. OECD 요청 사이는 6초 쉰다.
  - SDMX 넷은 P0b-2 `tests/test_public_files_live.py`의 `FACTS`에 더한다. 그 파일의 `test_facts_cover_every_key`가 `PUBLIC_FILES` 전체를 요구하기 때문이다.

    | 키 | 확인 |
    |---|---|
    | `oecd_cpi` | 첫 달 USA 1956-01, KOR 1965-01, CHN 1987-01, OECD 1971-01. 2025-10은 USA·OECD에 없고 KOR·CHN에 있다 |
    | `oecd_sahm` | 첫 달 `USA_LORTRESA` 1955-02, `KOR_LORTRESA` 1991-03. 같은 날짜에서 `LORTRESA − LORTRESG`가 USA 0.4, KOR 0.9(오차 1e-6) |
    | `bis_credit_gap` | 첫 분기 `KR_C` 1972-10-01, `US_C` 1957-10-01. 같은 날짜에서 A − B − C의 절댓값이 1e-3 이하 |
    | `bis_dsr` | 첫 분기 `KR_P` 1999-01-01 |

  - OECD 개정 이력
    - `parse_editions`: USA 첫 판 `200101`, KOR·CHN `200604`. 세 나라 모두 `201607`, `201608`, `202003`, `202408`, `202508`, `202608`이 없다.
    - USA 판 `202611` 한 개 요청: 행이 700개를 넘고 `EDITION`이 `202611` 하나다.
  - 금융불안지수
    - 목록 `find_reports`에 `Report("11062197", "2026-06")`가 있다.
    - 2025-12판(`10095308`) `parse_view`: 등록일 `2025-12-23`, `file_sn == "2"`.
    - 그 첨부 `parse_fsi`: 215개월, 2008-01 13.8, 2025-11 15.0.
  - ECOS(키가 없으면 건너뛴다. 키는 출력하지 않는다)
    - 새 시리즈마다 manifest가 쓰는 시작일(`ECOS_SERIES_STARTS`, 없으면 `ECOS_START`)부터 1년을 `fetch_ecos_series`로 받는다. 첫 날짜가 Global Constraints ECOS 표의 시작과 같다. 시작일이 자료보다 앞서도 ECOS가 오류 없이 답하는지가 여기서 확인된다.
    - `usdkrw` 첫 날짜 1995-01-03, 값 788.7.
  - 중국 CLI: `fetch_oecd_cli(tmp_path, ["CHN"])`의 raw에서 `TIME_PERIOD` 최솟값이 `1992-05`다.
  - Run: `uv run pytest tests/test_regime_sdmx_live.py -m network -q`
  - Expected: PASS. 사실이 바뀐 것이면 Global Constraints 표와 이 테스트를 같이 고친다.

- [ ] **Step 2: 로컬 임시 레이크 측정** (맥, 부하가 낮을 때. `uptime`을 같이 적는다)

```bash
TMP=$(mktemp -d)
uptime
QDATA_LAKE=$TMP /usr/bin/time -l uv run qdata files update 2>&1 | tail -40
QDATA_LAKE=$TMP uv run qdata files update | grep -E "oecd_cli_rev|bok_fsi"      # 같은 날 두 번째
QDATA_LAKE=$TMP uv run python -c "
from qdata import api
c = api.coverage()
print(c[c.source.isin(['file_series', 'oecd_cli_revisions', 'bok_fsi'])])
print(api.load_file_asof('bok_fsi', '2026-12-07').tail(3))"
du -sh $TMP/raw/oecd_cli_revisions/* $TMP/raw/bok_fsi $TMP/clean/oecd_cli_revisions.parquet $TMP/clean/bok_fsi.parquet
```

  - Expected
    - 첫 회차: `oecd_cli_rev/USA`·`KOR`·`CHN` 모두 `new`, 금융불안지수 다섯 판(2023-12~2026-06) 모두 `new`, SDMX 넷 `new`.
    - 두 번째: OECD 개정 이력은 요청 없이 `unchanged`, 금융불안지수는 목록 한 번만 받고 `unchanged`.
    - 커버리지: `oecd_cli_revisions` 첫 빈티지 2001-01-01, `bok_fsi` 첫 빈티지 2023-12-28·마지막 2026-06-24. `load_file_asof('bok_fsi', '2026-12-07')`의 마지막 달은 2026-05다.
  - 기록: 첫 회차 `real` 초, 최대 RSS, raw·clean 크기. PR 본문과 ADR-0041 결과 절에 적는다.
  - 판단: 첫 회차가 5분을 넘으면 10분 상한이 빠듯하다. 병합 전에 사용자에게 알리고 상한 조정을 제안한다.

- [ ] **Step 3: 전체 검증**
  - Run: `make test && make lint`
  - Expected: PASS, ruff 경고 없음

- [ ] **Step 4: 커밋**

```bash
git add tests/test_regime_sdmx_live.py tests/test_public_files_live.py docs/adr/0041-oecd-bis-ecos-bok-fsi.md
git commit -m "test(files): OECD·BIS·ECOS·금융불안지수 실제 원천 확인 — 측정값 기록"
```

- [ ] **Step 5: PR 생성** (사용자가 push·PR을 요청했을 때만)
  - 제목: `feat: 국면 모델 랩 P0b-3 — OECD · BIS · ECOS · 한국은행 금융불안지수 (ADR-0041)`
  - 본문: 요청 문서와 ADR 링크, Global Constraints의 데이터셋 표와 ECOS 표, Step 2 측정값
  - 병합 조건: P0b-2의 첫 아침 로그에 `Public files priority publish complete`와 `ADS vintages publish complete`가 찍힌 뒤에 병합한다.

- [ ] **Step 6: 병합 뒤 확인** (읽기 전용)
  - 첫 평일 아침 로그: `Public files priority publish complete`, `[warn] OECD 개정 이력·금융불안지수 clean 발행 실패`가 없을 것, `pipeline done ... mode=us_morning OK=1`
  - 그날 저녁 full 회차 뒤

```bash
QDATA_LAKE=s3://insight-invest-datalake/qdata uv run python -c "
from qdata import api
print(api.load_oecd_cli('CHN').index.min())
e = api.load_ecos(['kr_leading_cycle', 'corp_aa_3y_m', 'usdkrw'])
print(e.apply(lambda s: s.first_valid_index()))
print(api.load_file_vintages('oecd_cli_rev', series=['CHN'])['vintage'].min())
print(api.load_file_asof('bok_fsi', '2026-12-31').index.max())"
```

  - Expected: CHN CLI 1992-05, `kr_leading_cycle` 1970-01, `corp_aa_3y_m` 1987-01, `usdkrw` 1995-01-03, CHN 첫 판 2006-04-01, FSI 마지막 달 2026-05(2026-12판이 나오기 전).
