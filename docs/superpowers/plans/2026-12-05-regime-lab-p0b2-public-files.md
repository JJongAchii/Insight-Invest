# 국면 모델 랩 P0b-2 — 기관 공개 파일·Ken French·ADS 빈티지 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 국면 모델 랩 P1b·P2가 쓰는 공개 파일을 quant-data의 새 원천으로 받는다.
- 기관 공개 파일 12개: Fed EBP, NY Fed probit·MCT, OFR FSI, Piger 실시간 이력, SPF 3개, 시카고 연은 CFNAI 실시간 3개, SF Fed PCE 분해.
- Ken French 자료 6개.
- 필라델피아 연은 ADS 빈티지 1,585개.

최신 값, 빈티지, 그날 알려진 값을 읽는 API도 함께 만든다.

**Architecture:**
- 새 원천 `public_files`. 파일 하나가 raw 키 하나다.
  - raw는 원본 바이트를 그대로 담은 한 행짜리 parquet이다. 내용이 바뀐 날만 남긴다.
  - 바뀜 판정은 세 단계다: 조건부 GET(ETag·Last-Modified) → 바이트 sha256 → 파싱한 표의 해시. 다시 생성돼 바이트만 바뀐 xlsx는 새 raw가 아니다.
  - 파서는 키마다 하나다. 수집할 때 한 번 돌려 형식을 검사하고, clean을 만들 때 raw 바이트에서 다시 돌린다. 파서를 고치면 raw만으로 clean을 다시 만들 수 있다.
- clean 셋:
  - `file_series`: 빈티지가 없는 파일의 최신 값. EBP, NY Fed probit, OFR FSI, SF Fed PCE.
  - `file_vintages`: 파일 안에 빈티지가 있는 자료. Piger 실시간 이력, CFNAI 실시간, SPF 설문, NY Fed MCT.
  - `ken_french`: Ken French 표 6개의 최신 값.
- 새 원천 `ads_vintages`.
  - 전체 빈티지 zip(약 172MB, 안의 시트 XML 1.48GB)을 흐름으로 읽어 빈티지별 일간 값을 raw에 넣는다.
  - 매 회차에는 최신 빈티지 파일(786KB)만 받아 저장된 마지막 빈티지와 비교한다. 다를 때만 zip을 받는다.
  - clean은 `ads_vintages`다.
- API 넷: `load_file_series`, `load_file_vintages`, `load_file_asof`, `load_ken_french`. 시프트는 하지 않는다. 날짜는 발표 기관의 날짜다.
- 운영: 평일 09:00 `us_morning` 회차의 새 단계 `# 4c-files)`. P0b-1의 `# 4c-alfred)` 바로 뒤에 둔다.

**Tech Stack:** Python 3.12, uv, click, pytest, pandas, openpyxl·xlrd(새 의존성), stdlib `urllib`·`zipfile`·`hashlib`·`re`.

**Spec:** Insight-Invest `docs/superpowers/specs/2026-11-27-regime-model-lab-design.md` (PR #99 반영본)
- §8.2 `fed_files` 행, "가격 보강" 행(Ken French), 시점 규칙의 ADS 문장
- §11 P0b, §13
- 이 자료를 쓰는 카탈로그 행:
  - 경기: `us_nyfed_probit`, `us_chauvet_piger`, `blk_dynfactor_cycle`, `msci_cycle`, `us_ebp`
  - 스트레스: `us_ofr_fsi`, `turbulence`, `absorption`
  - 성장·물가: `gs_canopy`, `aqr_infl_news`, `barclays_sb_infl`
  - 시장: `dm_bear`, `ghm_cycle`, `cgh_state`, `jpm_vix_bands`

**Repo·브랜치:** quant-data (`JJongAchii/quant-data`). P0b-1을 병합한 뒤의 origin/main에서 `feat/regime-lab-p0b-files`를 만든다. 작업은 격리 worktree에서 한다.

**계획 묶음 (P0b):** 1 → 2 → 3 순서로 실행·병합한다.
- 1/3 `2026-12-05-regime-lab-p0b1-alfred.md`: `_http.PUBLIC_AGENT`와 `# 4c-alfred)` 단계를 만든다.
- 2/3 이 문서: `_http.get_conditional`과 robots 검사를 만든다.
- 3/3 `2026-12-05-regime-lab-p0b3-sdmx-ecos.md`: 2의 두 기능을 쓴다.

ADR 번호는 실행 시점의 최대 번호 + 1이다. 1이 0039를 쓰면 이 문서는 0040이다. 3은 이 문서의 첫 아침 회차가 `Public files priority publish complete`와 `ADS vintages publish complete`를 찍은 뒤 병합한다.

## Global Constraints

- `src/qdata/api.py`의 기존 함수 서명은 바꾸지 않는다. 새 함수는 아래 넷뿐이다.

  | 함수 | 서명 | 반환 |
  |---|---|---|
  | `load_file_series` | `(dataset: str, series: list[str] \| None = None, start: str \| None = None, end: str \| None = None) -> pd.DataFrame` | wide T×S, 최신 값 |
  | `load_file_vintages` | `(dataset: str, series: list[str] \| None = None, start: str \| None = None, end: str \| None = None) -> pd.DataFrame` | long `[series, date, vintage, value]` |
  | `load_file_asof` | `(dataset: str, asof: str, series: list[str] \| None = None, start: str \| None = None, end: str \| None = None) -> pd.DataFrame` | wide T×S, `asof`에 알려져 있던 값 |
  | `load_ken_french` | `(table: str, series: list[str] \| None = None, start: str \| None = None, end: str \| None = None) -> pd.DataFrame` | wide T×S, 최신 값 |

  - `start`·`end`는 관측일(`date`)을 자른다.
  - `series=None`이면 그 데이터셋의 모든 시리즈다. 열 순서는 이름순이다. `series`를 주면 그 순서다.
  - 없는 데이터셋·표·시리즈는 `KeyError`다.
  - 데이터셋의 종류에 맞지 않는 함수를 부르면 `ValueError`다. 예: 빈티지 원천에 `load_file_series`.
- 데이터셋과 종류 (`manifest.FILE_DATASETS`). 시리즈 이름은 원본 열 이름을 앞뒤 공백만 지워 그대로 쓴다. 바꾼 이름은 표에 적은 것뿐이다.

  | 데이터셋 | 종류 | raw 키 | 시리즈 | `vintage`의 뜻 |
  |---|---|---|---|---|
  | `ebp` | `series` | `ebp` | `gz_spread`, `ebp`, `est_prob` | — |
  | `nyfed_probit` | `series` | `nyfed_probit` | `10 Year Treasury Yield`, `3 Month Treasury Yield`, `3 Month Treasury Yield (Bond Equivalent Basis)`, `Spread`, `Rec_prob`, `NBER_Rec` | — |
  | `ofr_fsi` | `series` | `ofr_fsi` | `OFR FSI`, `Credit`, `Equity valuation`, `Safe assets`, `Funding`, `Volatility`, `United States`, `Other advanced economies`, `Emerging markets` | — |
  | `sffed_pce` | `series` | `sffed_pce` | 원본 12열 (예: `Demand-driven Inflation (core, y/y)`) | — |
  | `piger_rt` | `release` | `piger_rt` | `rec_prob` (열 머리가 발표일이라 이름을 붙인다) | 발표일(열 머리) |
  | `cfnai_rt` | `release` | `cfnai_rt_1`, `cfnai_rt_2`, `cfnai_rt_3` | `CFNAI`, `CFNAI_MA3`, `PI`, `EUH`, `CH`, `SOI`, `DIFF` | `release_dates` 시트의 발표일 |
  | `ads` | `release` | (원천 `ads_vintages`) | `ADS_Index` | 빈티지 날짜(zip 열 머리) |
  | `spf` | `survey` | `spf_inflation`, `spf_median_level`, `spf_release_dates` | `INFPGDP1YR`, `INFCPI1YR`, `INFCPI10YR`, 그리고 `CPI`·`RGDP` 시트의 원본 열(`CPI1`~`CPI6`, `CPIA`~`CPIC`, `RGDP1`~`RGDP6`, `RGDPA`~`RGDPD`) | 그 설문의 News Release Date. 1990Q2 전은 NaT |
  | `nyfed_mct` | `data_month` | `nyfed_mct` | 원본 15열 (`Headline (12m)`, `Core (12m)` 등) | 시트 이름의 자료월(`ChartsYYYYMM` → 그 달 1일). 발표일이 아니다 |

  - Ken French 표 (`manifest.KEN_FRENCH_TABLES`, 표 → raw 키). 모두 첫 표만 쓴다. 산업 파일의 첫 표는 시가총액 가중(VW)이다.

    | 표 | raw 키 | 시리즈 |
    |---|---|---|
    | `factors_m` | `ff_factors_m` | `Mkt-RF`, `SMB`, `HML`, `RF` |
    | `factors_d` | `ff_factors_d` | 같음 |
    | `mom_m` | `ff_mom_m` | `Mom` |
    | `mom_d` | `ff_mom_d` | `Mom` |
    | `ind10_vw_d` | `ff_ind10_vw_d` | 10개 산업 (`NoDur` …) |
    | `ind49_vw_d` | `ff_ind49_vw_d` | 49개 산업 (`Agric` …) |

  - 값은 원본 단위 그대로다. EBP는 %p와 0~1 분수다. NY Fed `Rec_prob`와 Piger는 0~1 분수다. Ken French는 % 수익률이다.
- 종류별 as-of 규칙 (`load_file_asof`):
  - `release`
    - 시리즈마다 `vintage <= asof`인 빈티지 가운데 가장 늦은 것 하나의 행만 돌려준다.
    - 그 빈티지에 없는 관측일은 NaN이다. 앞 빈티지 값으로 채우지 않는다.
    - `vintage`가 NaT인 행은 쓰지 않는다.
  - `survey`: `vintage <= asof`인 행 전부다. NaT는 빠진다.
  - `data_month`·`series`: `ValueError`다. MCT는 `load_file_vintages`로 읽고 발표 시차를 소비자가 붙인다.
  - 요청한 시리즈에 `vintage <= asof`인 행이 하나도 없으면 `KeyError`다. 메시지 형식은 `f"{dataset}/{series}: {asof} 이전 빈티지 없음 — 첫 빈티지 {first:%Y-%m-%d}"`다.
  - 독스트링에 적는다: 한국 시각 사용 규칙은 소비자 몫이다. 예: ADS는 빈티지 날짜 D의 값을 D+1 07:00 KST부터 쓴다(Insight 설계 §8.2).
- raw 레이아웃
  - `raw/public_files/{key}/{asof}.parquet`: 한 행이다. 열은 `url, sha256, data_sha256, etag, last_modified, content`다.
    - `content`는 원본 바이트(binary)다.
    - `data_sha256`은 파싱한 표의 해시다. 파싱에 실패하면 None이다.
    - `asof`는 다운로드일(KST)이다.
  - `raw/ads_vintages/ADS_Index/{asof}.parquet`: 그날 새로 찾은 빈티지만 담은 long `[vintage, date, value]`다. 첫 회차 파일 하나에 1,585개 빈티지가 다 들어간다(약 190MB).
  - 하루에 한 파일만 둔다. 오늘 파일이 이미 있으면 그 키는 요청하지 않고 건너뛴다. 그래서 로컬 raw와 S3 미러가 같은 내용을 갖는다. `publish_raw`는 이미 있는 키를 다시 올리지 않는다.
- clean 레이아웃

  | 파일 | 열 | 정렬 |
  |---|---|---|
  | `clean/file_series.parquet` | `[dataset, series, date, value, asof]` | `[dataset, series, date]` |
  | `clean/file_vintages.parquet` | `[dataset, series, date, vintage, value]` | `[dataset, series, vintage, date]` |
  | `clean/ads_vintages.parquet` | `[series, date, vintage, value]` | `[vintage, date]`. `compression="zstd"`, `row_group_size=1_000_000` |
  | `clean/ken_french.parquet` | `[table, series, date, value, asof]` | `[table, series, date]` |

  - 값이 NaN인 행은 clean에 넣지 않는다. 빈 셀과 `#N/A`, Ken French의 −99.99·−999가 여기에 든다.
  - 2026-12-06 측정: ADS 33,226,869행은 zstd·1M 행 그룹에서 180.2MB다. 빈티지 하나를 거른 읽기는 0.01초 안팎이다. 10만 행 그룹은 255.7MB로 커지기만 하고 더 빠르지 않다.
- HTTP
  - 요청은 robots.txt 조회까지 모두 연락처 없는 User-Agent `qdata/0.3`(`_http.PUBLIC_AGENT`)로 보낸다.
    - 2026-12-04~06에 모든 호스트가 이 값에 정상 응답했다: federalreserve.gov, newyorkfed.org, philadelphiafed.org, financialresearch.gov, jeremypiger.com, frbsf.org, api.data.chicagofed.org, mba.tuck.dartmouth.edu.
  - 요청 뒤 1.0초 쉰다(`_http.PUBLIC_PAUSE_SEC = 1.0`).
- robots
  - RFC 9309로 판정한다. `qdata.institutions.robots.RobotsRules.parse(text).allowed(path, "qdata")`를 쓴다.
  - robots.txt가 4xx면 모두 허용한다. 5xx와 네트워크 오류면 이번 회차에 그 호스트의 키를 실패로 둔다.
  - `urllib.robotparser`는 쓰지 않는다(경로 와일드카드를 글자로 읽는다).
- 의존성
  - `uv add "openpyxl>=3.1.5" "xlrd>=2.0.2"`로 pyproject와 uv.lock에 넣는다. EC2 수집 venv는 회차 시작의 `uv sync --extra s3`로 받는다.
  - Insight 엔진의 `ii-venv`에는 이 둘이 없다. 그래서 `qdata.api`·`qdata.store`·`qdata.ingest`를 import할 때 openpyxl·xlrd를 불러오면 안 된다.
    - Excel 엔진은 파서 함수 안에서만 쓴다. `pd.read_excel`은 부를 때 엔진을 import한다. openpyxl을 직접 쓰는 곳은 함수 안에서 import한다.
    - Task 1에 이것을 고정하는 테스트를 둔다.
- 날짜 파싱은 형식을 명시한다. `format="mixed"`·`dayfirst=True`는 쓰지 않는다(pandas 3.x에서 ISO 날짜를 뒤집는다).
- Insight-Invest `QDATA_REF`는 바꾸지 않는다. 새 SSM 키, 새 일정, 수동 EC2 명령은 없다.
- 저녁 bulk clean sync 문자열(`qdata sync --exclude ecos --exclude fred $WEEKLY_EXCLUDE`)은 바꾸지 않는다.
  - 저녁 회차는 아침에 만든 clean 넷을 한 번 더 올린다. 내용은 같다.
  - `ads_vintages`(약 180MB)가 저녁 업로드에 몇 초를 더한다.
- 설계 §8.2의 이름 `fed_files`는 `public_files`로 바꾼다. OFR(재무부)·Piger(대학)·Dartmouth가 Fed가 아니기 때문이다(§13: 빌더 몫). ADR과 요청 문서에 적는다.
- 설계 §8.2 "가격 보강" 행의 "미국 업종 ETF"는 이 계획에서 뺀다.
  - 카탈로그 모델 입력에 없다. `turbulence`·`absorption`은 Ken French 업종으로 대체했다.
  - 필요해지면 `qdata add`로 즉석 추가한다. 요청 문서에 적는다.
- 확인한 파일 사실 (2026-12-04~06, 테스트와 파서의 근거):

  | 키 | URL | 형식 | 확인한 범위 | 변경 감지 |
  |---|---|---|---|---|
  | `ebp` | `https://www.federalreserve.gov/econres/notes/feds-notes/ebp_csv.csv` | CSV, `parse_dates=["date"]` | 646행 1973-01~2026-10. 매달 전체 이력이 바뀔 수 있다 | ETag 304 |
  | `nyfed_probit` | `https://www.newyorkfed.org/medialibrary/media/research/capital_markets/allmonth.xls` | BIFF xls(xlrd), 시트 `rec_prob` | 826행 1959-01~2027-10. `Rec_prob`는 목표월 행에 있다. 윤년 2월은 02-28로 적혀 있다 | 없음 |
  | `nyfed_mct` | `https://www.newyorkfed.org/medialibrary/Research/Interactives/mct/downloads/NYFed_MCT-Inflation_data` | xlsx, `header=5` | 시트 `Charts202305`~`Charts202610` 41개(202510 없음). Date는 텍스트이고 형식이 둘이다(`01-Jan-1960`, `1960-01-01`) | 없음 |
  | `ofr_fsi` | `https://www.financialresearch.gov/financial-stress-index/data/fsi.csv` | CSV, `parse_dates=["Date"]` | 6,815행 2000-01-03~2026-12-02 | ETag 304 |
  | `piger_rt` | `https://jeremypiger.com/assets/files/History_of_Real_Time_Recession_Probabilities.xlsx` | xlsx `Sheet1`, `index_col=0` | 발표 열 242개(2006-08-01~2026-11-25) × 관측월 713개. 2025-12-29와 2026-03-02 사이에 `2025-01-30` 열이 있다(2026-01-30의 오타) | ETag가 사이트 빌드 시각이다 |
  | `spf_inflation` | `…/survey-of-professional-forecasters/historical-data/Inflation.xlsx` | xlsx 시트 `INFLATION`, `na_values=["#N/A"]` | 228행 1970Q1~2026Q4 | 없음 |
  | `spf_median_level` | `…/historical-data/medianLevel.xlsx` | xlsx 시트 `CPI`·`RGDP` | 각 233행 1968Q4~2026Q4 | 없음 |
  | `spf_release_dates` | `…/survey-of-professional-forecasters/spf-release-dates.txt` | 고정폭 텍스트 | 1990Q2~2026Q4. 연도는 Q1 줄에만 있다. 각주 표시 `*`·`**`·`***`이 붙는다 | 없음 |
  | `cfnai_rt_1`·`_2`·`_3` | `https://api.data.chicagofed.org/CFNAI/cfnai-realtime-{1,2,3}-xlsx.xlsx` | xlsx(openpyxl `read_only`) | 자료월 2001-01~2011-12(132개), 2012-01~2018-12(84개), 2019-01~2026-10(93개). 아래 세부 | ETag. 세 파일이 매달 다시 올라간다(LM 2026-11-23) |
  | `sffed_pce` | `https://www.frbsf.org/wp-content/uploads/supply-demand-pce-inflation.xlsx` | xlsx 시트 `Data` | 694행 1969-01~2026-10. `time_month`는 `1969m1` 형식이고 55개 값이 앞 공백을 갖는다 | ETag 304. 같은 내용을 다시 올린다 |
  | `ff_*` | `https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/` + `F-F_Research_Data_Factors_CSV.zip`, `F-F_Research_Data_Factors_daily_CSV.zip`, `F-F_Momentum_Factor_CSV.zip`, `F-F_Momentum_Factor_daily_CSV.zip`, `10_Industry_Portfolios_daily_CSV.zip`, `49_Industry_Portfolios_daily_CSV.zip` | zip 안 CSV 하나, latin-1 | 월간 팩터 1926-07~2026-09, 일간 1926-07-01~2026-09-30. 49산업에만 −99.99·−999가 있다 | etag 304(헤더 이름이 소문자) |
  | ADS 최신 | `https://www.philadelphiafed.org/-/media/FRBP/Assets/Surveys-And-Data/ads/ADS_Index_Most_Current_Vintage.xlsx` | xlsx `Sheet1`, Date 텍스트 `YYYY:MM:DD` | 24,381일 1960-03-01~2026-11-30 | 없음 |
  | ADS 전체 | `https://www.philadelphiafed.org/-/media/FRBP/Assets/Surveys-And-Data/ads/ADS_All_Vintages-zip.zip` | zip 안 xlsx 하나, 시트 XML 1.48GB | 빈티지 열 `ADS_INDEX_MMDDYY` 1,585개(2008-12-05~2026-12-04). 2009년 8월 빈티지 6개는 1995-02-28부터만 값이 있다 | 없음. 받기 13.5초, 흐름 파싱 183초·0.6GB(부하 없는 맥) |

  - 위 표의 `…`는 `https://www.philadelphiafed.org/-/media/FRBP/Assets/Surveys-And-Data`다.
  - CFNAI 실시간 파일 세부
    - 시트는 `cfnai_realtime`, `P&I`, `EU&H`, `C&H`, `SO&I`, `Diffusion`, `release_dates`다. 1번 파일에는 `Diffusion`이 없다.
    - 열 머리는 `^(CF3|CF|PI|EUH|CH|SOI|DIFF)(1[0-2]|[1-9])(\d{4})$`에 맞는다(앞뒤 공백을 지운 뒤). 열의 달은 발표 대상 자료월(`cfnai_month`)이다.
    - 1번 파일의 구성 지수 열 몇 개는 머리 끝에 공백이 있다(예: `PI32001  `).
    - `release_dates`에서는 앞 16행이 설명이다. `release_date`, `cfnai_month`, …으로 시작하는 행이 머리이고 그 아래가 자료다.
    - 3번 파일의 자료월 2025-12 열에는 `release_dates` 행이 없다.
    - 1번 파일의 구성 지수에는 2011-09가 없다(`SOI`는 2010-11도 없다). `DIFF`는 2012-03부터다.
    - 첫 열의 관측일 형식이 파일마다 다르다: 1번은 날짜(1967-03-01), 2번은 날짜(1967-03-31), 3번은 텍스트(`31-Mar-1967`).
- 네트워크를 타는 테스트에는 `@pytest.mark.network`를 붙인다.
- 검증 명령은 `make test`(`uv run pytest -m "not network"`)와 `make lint`다.
- 문서
  - 소비자 요청: `docs/requests/2026-12-06-insight-regime-lab-p0b-files.md`
  - ADR: `docs/adr/0040-public-files-and-ads-vintages.md` (번호는 실행 시점에 다시 확인)
  - CLAUDE.md·README의 명령·API·레이아웃 절
- 커밋은 conventional commits + 한국어 본문이다.
- 아침 회차 예산
  - 상한: ALFRED 15분, 공개 파일 10분, ADS 20분이다.
  - 아침 회차는 지금 09:36~09:40에 끝나고, systemd 한도(5400초)까지 여유가 약 50분이다.
  - 첫 백필 둘(ALFRED와 ADS)이 같은 아침에 겹치지 않게, P0b-1의 첫 아침 로그에서 `ALFRED priority publish complete`를 확인한 뒤 이 PR을 병합한다.

## Review Focus

1. **다시 생성돼 바이트만 바뀐 파일.**
   - CFNAI 실시간 세 파일은 매달 모두 다시 올라간다. SF Fed는 같은 내용을 다시 올린다. xlsx 안의 작성 시각만 바뀌어도 sha256이 달라진다.
   - 파싱한 표의 해시가 같으면 새 raw를 쓰지 않는다(Task 4 테스트).
2. **파일을 받지 못하거나 읽지 못할 때 조용히 낡는 것.**
   - robots 금지, 4xx, 재시도를 다 쓴 5xx는 그 키만 실패로 둔다. 다른 키는 계속한다.
   - 형식이 바뀌어 파싱에 실패하면 원본 바이트는 raw에 남긴다(`data_sha256=None`).
   - 그 키는 고칠 때까지 **매 회차** 실패로 보고한다. clean은 마지막으로 읽힌 스냅샷을 쓴다(Task 4·5 테스트).
3. **발표일이 틀린 빈티지.**
   - Piger 열 머리는 단조 증가를 검사한다. 알려진 오타 하나만 고정표로 고치고, 다른 역순은 `ValueError`다(Task 3).
   - CFNAI 자료월에 발표일 행이 없으면 vintage는 NaT이고 as-of에서 빠진다(Task 3·5).
   - SPF 1990Q2 전 설문은 vintage가 NaT다(Task 3·5).
4. **종류마다 다른 as-of 뜻.**
   - `release`: 그날의 마지막 빈티지 하나다. 빠진 날은 NaN이다.
   - `survey`: 그날까지 나온 설문 전부다.
   - `data_month`: 거부한다(Task 5 테스트).
5. **ADS 첫 백필과 매일 172MB.**
   - 첫 회차는 zip을 흐름 파싱한다(맥 183초, EC2는 더 느릴 수 있다). 상한은 20분이다.
   - 그 뒤에는 최신 파일 비교로 zip을 받지 않는다(Task 6 테스트).
   - EC2 시간은 병합 뒤 첫 아침 로그로 확인한다. 넘으면 Task 8의 대안으로 간다.

---

### Task 1: 의존성 + 조건부 GET + 등록부 + 소비자 요청 문서

**Files:**
- Modify: `pyproject.toml`, `uv.lock` (`uv add "openpyxl>=3.1.5" "xlrd>=2.0.2"`)
- Modify: `src/qdata/ingest/_http.py`
- Modify: `src/qdata/manifest.py`
- Test: `tests/test_http_conditional.py`, `tests/test_public_files_manifest.py`
- Create: `docs/requests/2026-12-06-insight-regime-lab-p0b-files.md`

**Interfaces:**
- Consumes: `_http.PUBLIC_AGENT = "qdata/0.3"` (P0b-1 Task 2).
- Produces:
  - `_http.PUBLIC_PAUSE_SEC = 1.0`
  - `_http.Fetched(NamedTuple)`: `status: int`(200 또는 304), `content: bytes`(304면 `b""`), `etag: str | None`, `last_modified: str | None`
  - `_http.get_conditional(url: str, *, etag: str | None = None, last_modified: str | None = None, timeout: int = 120) -> Fetched`
    - 헤더: `User-Agent: PUBLIC_AGENT`, 값이 있으면 `If-None-Match`·`If-Modified-Since`.
    - urllib는 304를 `HTTPError`로 올린다. 그것을 `Fetched(304, b"", etag, last_modified)`로 바꾼다.
    - 재시도와 오류는 `get_bytes`와 같다: 5xx·429·네트워크 오류는 `RETRY_BACKOFF`로 재시도하고, 다른 4xx는 `HttpError`다. 404도 `HttpError`다.
    - 응답 헤더 이름은 대소문자를 가리지 않고 읽는다(Dartmouth는 소문자로 보낸다).
    - 성공한 요청 뒤 `PUBLIC_PAUSE_SEC`만큼 쉰다.
  - `manifest.PUBLIC_FILES: dict[str, str]`: Global Constraints 표의 키 18개 → URL.
  - `manifest.ADS_LATEST_URL`, `manifest.ADS_ALL_VINTAGES_URL`
  - `manifest.FILE_DATASETS: dict[str, tuple[str, tuple[str, ...]]]`: 데이터셋 → (종류, raw 키들). `"ads": ("release", ())`.
  - `manifest.KEN_FRENCH_TABLES: dict[str, str]`: 표 → raw 키.

- [ ] **Step 1: 실패하는 테스트**

```python
# tests/test_public_files_manifest.py
KEYS = {
    "ebp", "nyfed_probit", "nyfed_mct", "ofr_fsi", "piger_rt",
    "spf_inflation", "spf_median_level", "spf_release_dates",
    "cfnai_rt_1", "cfnai_rt_2", "cfnai_rt_3", "sffed_pce",
    "ff_factors_m", "ff_factors_d", "ff_mom_m", "ff_mom_d", "ff_ind10_vw_d", "ff_ind49_vw_d",
}


def test_public_file_registry_is_pinned():
    assert set(manifest.PUBLIC_FILES) == KEYS
    assert all(u.startswith("https://") for u in manifest.PUBLIC_FILES.values())
    assert manifest.PUBLIC_FILES["cfnai_rt_2"] == (
        "https://api.data.chicagofed.org/CFNAI/cfnai-realtime-2-xlsx.xlsx")
    assert manifest.PUBLIC_FILES["ff_ind49_vw_d"].endswith("/ftp/49_Industry_Portfolios_daily_CSV.zip")
    assert manifest.FILE_DATASETS["cfnai_rt"] == ("release", ("cfnai_rt_1", "cfnai_rt_2", "cfnai_rt_3"))
    assert manifest.FILE_DATASETS["spf"][0] == "survey"
    assert manifest.FILE_DATASETS["nyfed_mct"] == ("data_month", ("nyfed_mct",))
    used = {k for _, ks in manifest.FILE_DATASETS.values() for k in ks}
    assert used | set(manifest.KEN_FRENCH_TABLES.values()) == KEYS


def test_package_imports_without_excel_engines():
    code = ("import sys; sys.modules['openpyxl'] = None; sys.modules['xlrd'] = None; "
            "import qdata, qdata.api, qdata.store, qdata.ingest")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
```

```python
# tests/test_http_conditional.py — urlopen을 바꿔 끼운다. THROTTLE·PAUSE는 0으로 둔다
def test_sends_public_agent_and_validators(fake_urlopen):
    fake_urlopen.respond(200, b"abc", {"etag": '"new"', "Last-Modified": "Fri, 04 Dec 2026 15:00:15 GMT"})
    r = _http.get_conditional("https://example.org/f.csv", etag='"old"',
                              last_modified="Thu, 03 Dec 2026 15:00:00 GMT")
    req = fake_urlopen.requests[0]
    assert req.get_header("User-agent") == "qdata/0.3"
    assert req.get_header("If-none-match") == '"old"'
    assert req.get_header("If-modified-since") == "Thu, 03 Dec 2026 15:00:00 GMT"
    assert r == _http.Fetched(200, b"abc", '"new"', "Fri, 04 Dec 2026 15:00:15 GMT")


def test_not_modified_returns_304_without_body(fake_urlopen):
    fake_urlopen.raise_http(304)
    r = _http.get_conditional("https://example.org/f.csv", etag='"old"')
    assert (r.status, r.content) == (304, b"")


def test_404_is_an_error_not_missing(fake_urlopen):
    fake_urlopen.raise_http(404)
    with pytest.raises(_http.HttpError):
        _http.get_conditional("https://example.org/gone.csv")


def test_no_contact_email_is_read(fake_urlopen, monkeypatch):
    monkeypatch.setattr(_http, "contact_email", lambda: pytest.fail("이메일을 읽으면 안 된다"))
    fake_urlopen.respond(200, b"x", {})
    _http.get_conditional("https://example.org/f.csv")
```

  - `fake_urlopen`은 이 파일의 픽스처다. 받은 `Request`를 기록한다. 응답 객체는 `read()`, `headers`(`email.message.Message`), 컨텍스트 매니저를 갖는다.

- [ ] **Step 2: 실패 확인**
  - Run: `uv run pytest tests/test_http_conditional.py tests/test_public_files_manifest.py -q`
  - Expected: FAIL (`AttributeError: ... get_conditional`, `PUBLIC_FILES`)

- [ ] **Step 3: 의존성을 더하고, `_http`와 manifest를 Interfaces대로 고친다**
  - `uv add "openpyxl>=3.1.5" "xlrd>=2.0.2"`
  - manifest의 묶음 주석:
    - `# 국면 모델 랩 P1b·P2 기관 공개 파일 (ADR-0040) — docs/requests/2026-12-06-insight-regime-lab-p0b-files.md`
    - Ken French 묶음에는 "첫 표만 쓴다(산업은 VW)"를 적는다.

- [ ] **Step 4: 통과 확인**
  - Run: `uv run pytest tests/test_http_conditional.py tests/test_public_files_manifest.py tests/test_public_api.py -q`
  - Expected: PASS

- [ ] **Step 5: 소비자 요청 문서**
  - 머리는 `docs/requests/2026-12-05-insight-regime-lab-p0b-fred.md`와 같은 형식이다.
    - 제목: `# 소비자 요청: Insight-Invest 국면 모델 랩 P0b-2 (기관 공개 파일 · Ken French · ADS 빈티지)`
  - `## 왜 필요한가`: 카탈로그 행별로 쓰는 파일을 적는다(Spec 머리의 모델 목록).
  - `## 요청 내용`: Global Constraints의 데이터셋 표와 Ken French 표.
  - `## 설계와 다른 점`: `fed_files` → `public_files`, 미국 업종 ETF 제외(이유 포함).
  - `## 수집 경로`: us_morning `# 4c-files)`(Task 7).

- [ ] **Step 6: 커밋**

```bash
git add pyproject.toml uv.lock src/qdata/ingest/_http.py src/qdata/manifest.py tests/test_http_conditional.py tests/test_public_files_manifest.py docs/requests/2026-12-06-insight-regime-lab-p0b-files.md
git commit -m "feat(files): 공개 파일 등록부와 조건부 GET — openpyxl·xlrd 추가"
```

### Task 2: 최신 값 파일 파서 + Ken French 파서

**Files:**
- Create: `src/qdata/store/file_parsers.py`
- Create: `tests/files_samples.py`
- Test: `tests/test_file_parsers_snapshot.py`

**Interfaces:**
- Consumes: 없음 (바이트만 받는다).
- Produces (`store/file_parsers.py`):
  - 파서는 모두 `(content: bytes) -> pd.DataFrame`이다. 반환은 long `[series, date, vintage, value]`이다.
    - `date`·`vintage`는 datetime64[ns], `value`는 float64다.
    - 이 Task의 파서는 `vintage`가 모두 NaT다.
    - NaN 값 행은 뺀다. `[series, vintage, date]` 순으로 정렬한다.
  - `parse_ebp`, `parse_nyfed_probit`, `parse_ofr_fsi`, `parse_sffed_pce`, `parse_ken_french`
  - `data_hash(df: pd.DataFrame) -> str`: `hashlib.sha256(pd.util.hash_pandas_object(df, index=False).to_numpy().tobytes()).hexdigest()`
  - `PARSERS: dict[str, Callable[[bytes], pd.DataFrame]]`: 이 Task의 키 10개를 넣는다(`ebp`, `nyfed_probit`, `ofr_fsi`, `sffed_pce`, `ff_*` 6개). Task 3이 나머지를 더한다.
  - 형식이 기대와 다르면 `ValueError(f"{키}: …")`다. 필요한 열이 없을 때, 날짜를 읽지 못할 때, 행이 0개일 때가 여기에 든다.

파서별 규칙 (서명만으로 정해지지 않는 부분):
- `parse_ebp`: `pd.read_csv(BytesIO, parse_dates=["date"])`. 필요한 열은 `date, gz_spread, ebp, est_prob`이다.
- `parse_ofr_fsi`: `pd.read_csv(BytesIO, parse_dates=["Date"])`. `Date` 밖의 모든 열을 녹인다.
- `parse_nyfed_probit`
  - `pd.read_excel(BytesIO, sheet_name="rec_prob", engine="xlrd")`. 필요한 열은 Global Constraints 표의 6개와 `Date`다.
  - `date = Date.dt.to_period("M").dt.to_timestamp()`: 월말 날짜를 그달 1일로 바꾼다. 윤년 2월 02-28도 같은 달이 된다.
- `parse_sffed_pce`
  - `pd.read_excel(BytesIO, sheet_name="Data", engine="openpyxl")`
  - `date = pd.to_datetime(time_month.astype(str).str.strip(), format="%Ym%m")`. 나머지 열을 녹인다.
- `parse_ken_french`
  - zip 안 파일은 정확히 하나여야 한다. `latin-1`로 읽어 줄로 나눈다.
  - 첫 머리 줄은 `,`로 시작하는 첫 줄이다. 머리 줄의 둘째 칸부터가 시리즈이고, 이름의 앞뒤 공백을 지운다.
  - 그 아래 행을 빈 줄(공백만 있는 줄 포함)이 나올 때까지 읽는다. 뒤의 연간 표와 EW 표는 읽지 않는다.
  - 행 키를 strip한다. 6자리는 `%Y%m`, 8자리는 `%Y%m%d`다. 다른 길이는 `ValueError`다.
  - 값은 앞뒤 공백을 지운 float다. `-99.99`·`-999`는 NaN이다.

- [ ] **Step 1: 실패하는 테스트** — `tests/test_file_parsers_snapshot.py`
  - 표본 바이트 도우미는 새 공용 모듈 `tests/files_samples.py`에 둔다(`tests/institutions_fakes.py`와 같은 방식). 이 Task가 만들고 뒤 Task들이 `from tests.files_samples import ...`로 쓴다.
    - `xlsx(sheets: dict[str, list[list]]) -> bytes`: openpyxl로 시트별 행을 쓴 xlsx
    - `zipped(name: str, text: str) -> bytes`: latin-1로 인코딩한 파일 하나를 담은 zip
    - `FF_MONTHLY`(아래 문자열), `CSV1 = b"date,gz_spread,ebp,est_prob\n1973-01-01,1.0,2.0,0.5\n"`
  - xls는 쓸 방법이 없으니 `pd.read_excel`을 바꿔 끼워 후처리만 검사한다. 엔진 호출은 Task 8의 실제 파일 테스트가 확인한다.

```python
def test_ebp_melts_three_series():
    df = file_parsers.parse_ebp(
        b"date,gz_spread,ebp,est_prob\n1973-01-01,1.130771,-0.047659,0.182758\n"
        b"1973-02-01,1.2,0.01,0.2\n")
    assert sorted(df["series"].unique()) == ["ebp", "est_prob", "gz_spread"]
    assert df["vintage"].isna().all() and len(df) == 6
    assert df.loc[df["series"] == "ebp", "value"].tolist() == [-0.047659, 0.01]


def test_ebp_missing_column_raises():
    with pytest.raises(ValueError, match="ebp"):
        file_parsers.parse_ebp(b"date,gz_spread\n1973-01-01,1.1\n")


def test_nyfed_probit_month_start_and_drops_empty(monkeypatch):
    frame = pd.DataFrame({
        "Date": pd.to_datetime(["2024-02-28", "2027-10-31"]),
        "10 Year Treasury Yield": [4.2, np.nan], "3 Month Treasury Yield": [5.2, np.nan],
        "3 Month Treasury Yield (Bond Equivalent Basis)": [5.3, np.nan],
        "Spread": [-1.1, np.nan], "Rec_prob": [0.6, 0.12], "NBER_Rec": [0.0, np.nan]})
    monkeypatch.setattr(file_parsers.pd, "read_excel", lambda *a, **k: frame)
    df = file_parsers.parse_nyfed_probit(b"ignored")
    assert set(df["date"]) == {pd.Timestamp("2024-02-01"), pd.Timestamp("2027-10-01")}
    assert df.loc[df["date"] == "2027-10-01", "series"].tolist() == ["Rec_prob"]


def test_sffed_month_with_leading_space():
    content = xlsx({"Data": [["time_month", "Demand-driven Inflation (core, y/y)"],
                              [" 2020m9", 1.27], ["1969m1", None]]})
    df = file_parsers.parse_sffed_pce(content)
    assert df["date"].tolist() == [pd.Timestamp("2020-09-01")]


FF_MONTHLY = (
    "This file was created using the 202609 CRSP database.\r\n\r\n"
    ",Mkt-RF,SMB,HML,RF\r\n"
    "192607,   2.89,  -2.42,  -2.75,   0.22\r\n"
    "192608, -99.99,   1.00,   2.00,   0.25\r\n"
    "\r\n Annual Factors: January-December \r\n"
    ",Mkt-RF,SMB,HML,RF\r\n  1927,  29.47,  -2.04,  -3.79,   3.12\r\n"
    "\r\nCopyright 2026 Eugene F. Fama and Kenneth R. French\r\n")


def test_ken_french_first_block_only_and_missing_codes():
    df = file_parsers.parse_ken_french(zipped("F-F_Research_Data_Factors.CSV", FF_MONTHLY))
    assert sorted(df["series"].unique()) == ["HML", "Mkt-RF", "RF", "SMB"]
    assert df["date"].max() == pd.Timestamp("1926-08-01")             # 연간 1927 행 없음
    mkt = df[df["series"] == "Mkt-RF"]
    assert mkt["date"].tolist() == [pd.Timestamp("1926-07-01")]       # −99.99 → 빠짐


def test_ken_french_daily_keys_and_header_spaces():
    text = "desc\r\n\r\n,Mom   \r\n19261103,   0.56\r\n19261104,  -0.50\r\n\r\n"
    df = file_parsers.parse_ken_french(zipped("F-F_Momentum_Factor_daily.CSV", text))
    assert df["series"].unique().tolist() == ["Mom"]
    assert df["date"].tolist() == [pd.Timestamp("1926-11-03"), pd.Timestamp("1926-11-04")]


def test_data_hash_ignores_nothing_but_index():
    a = file_parsers.parse_ebp(b"date,gz_spread,ebp,est_prob\n1973-01-01,1,2,0.5\n")
    b = file_parsers.parse_ebp(b"date,gz_spread,ebp,est_prob\n1973-01-01,1,2,0.6\n")
    assert file_parsers.data_hash(a) == file_parsers.data_hash(a.copy())
    assert file_parsers.data_hash(a) != file_parsers.data_hash(b)
```

- [ ] **Step 2: 실패 확인**
  - Run: `uv run pytest tests/test_file_parsers_snapshot.py -q`
  - Expected: FAIL (`ModuleNotFoundError: qdata.store.file_parsers`)

- [ ] **Step 3: `store/file_parsers.py`를 Interfaces와 파서 규칙대로 만든다**
  - 모듈 최상단에서는 pandas·numpy·stdlib만 import한다.

- [ ] **Step 4: 통과 확인**
  - Run: `uv run pytest tests/test_file_parsers_snapshot.py tests/test_public_files_manifest.py -q`
  - Expected: PASS

- [ ] **Step 5: 커밋**

```bash
git add src/qdata/store/file_parsers.py tests/files_samples.py tests/test_file_parsers_snapshot.py
git commit -m "feat(files): EBP·NY Fed probit·OFR·SF Fed·Ken French 파서"
```

### Task 3: 빈티지 파일 파서 (Piger·CFNAI 실시간·SPF·MCT)

**Files:**
- Create: `src/qdata/store/file_vintage_parsers.py`
- Modify: `src/qdata/store/file_parsers.py` (`PARSERS`에 키 8개를 더한다)
- Test: `tests/test_file_parsers_vintage.py`

**Interfaces:**
- Consumes: Task 2의 반환 규약.
- Produces (`store/file_vintage_parsers.py`):
  - `PIGER_HEADER_FIXES: dict[pd.Timestamp, pd.Timestamp] = {pd.Timestamp("2025-01-30"): pd.Timestamp("2026-01-30")}`
  - `parse_piger_rt(content: bytes) -> pd.DataFrame`
    - `series="rec_prob"`, `date`는 관측월 1일, `vintage`는 열 머리 날짜다.
  - `parse_cfnai_rt(content: bytes) -> pd.DataFrame`
    - `series`는 `CFNAI`, `CFNAI_MA3`, `PI`, `EUH`, `CH`, `SOI`, `DIFF` 가운데 하나다.
    - `date`는 관측월 1일, `vintage`는 발표일 또는 NaT다.
  - `parse_spf_inflation(content: bytes) -> pd.DataFrame`, `parse_spf_median_level(content: bytes) -> pd.DataFrame`
    - `date`는 설문 분기의 첫날이다. `vintage`는 NaT이고, Task 5가 채운다.
  - `parse_spf_release_dates(content: bytes) -> pd.DataFrame`: 이 파서만 반환 모양이 다르다. `[date, release]`이고 `date`는 설문 분기의 첫날이다.
  - `parse_nyfed_mct(content: bytes) -> pd.DataFrame`: `vintage`는 시트 자료월의 1일이다.

파서별 규칙:
- `parse_piger_rt`
  - `pd.read_excel(BytesIO, sheet_name="Sheet1", header=0, index_col=0, engine="openpyxl")`
  - 열 머리는 모두 날짜여야 한다(아니면 `ValueError`).
  - 왼쪽부터 보며 앞 열보다 이른 머리를 찾는다. 그 날짜가 `PIGER_HEADER_FIXES`에 있으면 고친 날짜로 바꾸고, 없으면 `ValueError("piger_rt: 발표일 열이 단조 증가하지 않는다: …")`다.
  - 고친 뒤 머리는 엄격히 증가해야 한다.
  - 인덱스는 `to_period("M")`로 1일로 맞춘다.
- `parse_cfnai_rt`
  - `openpyxl.load_workbook(BytesIO, read_only=True, data_only=True)`를 함수 안에서 import해 쓴다.
  - `release_dates` 시트
    - 첫 칸이 `release_date`, 둘째 칸이 `cfnai_month`인 행을 머리로 찾는다(위치는 고정하지 않는다).
    - 그 아래의 비지 않은 행으로 `(연, 월) → release_date` 표를 만든다.
  - 값 시트와 접두어
    - `cfnai_realtime` → `CF`·`CF3`
    - `P&I` → `PI`, `EU&H` → `EUH`, `C&H` → `CH`, `SO&I` → `SOI`
    - `Diffusion` → `DIFF`. 이 시트가 없으면 건너뛴다.
  - 열 머리 처리
    - 앞뒤 공백을 지운 머리가 `^(CF3|CF|PI|EUH|CH|SOI|DIFF)(1[0-2]|[1-9])(\d{4})$`에 맞아야 한다. 비지 않은 머리가 안 맞으면 `ValueError`다.
    - 시리즈 이름: `CF` → `CFNAI`, `CF3` → `CFNAI_MA3`, 나머지는 접두어 그대로다.
    - 머리의 (연, 월)로 `release_date`를 찾는다. 없으면 NaT다.
  - 첫 열(관측일)
    - datetime이면 그달 1일로 바꾼다.
    - 문자열이면 `%d-%b-%Y`로 읽어 그달 1일로 바꾼다.
    - 비어 있으면 그 행을 건너뛴다. 다른 값이면 `ValueError`다.
- `parse_spf_inflation`
  - `pd.read_excel(BytesIO, sheet_name="INFLATION", engine="openpyxl", na_values=["#N/A"])`
  - `YEAR`·`QUARTER`로 분기 첫날을 만든다: `pd.PeriodIndex.from_fields(year=…, quarter=…, freq="Q").to_timestamp()`.
  - 나머지 열을 녹인다.
- `parse_spf_median_level`
  - `sheet_name=["CPI", "RGDP"]`로 한 번에 읽는다. 시트마다 `parse_spf_inflation`과 같게 처리하고 합친다.
  - 두 시트에 같은 시리즈 이름이 있으면 `ValueError`다.
- `parse_spf_release_dates`
  - latin-1로 읽고 줄마다 `^\s*(?:(\d{4})\s+)?Q([1-4])\s+(\d{1,2})/(\d{1,2})/(\d{2})\**\s+(\d{1,2})/(\d{1,2})/(\d{2})\**\s*$`에 맞춘다.
  - 연도가 없는 줄은 바로 앞 연도를 잇는다. 연도 없이 시작하는 첫 자료 줄은 `ValueError`다.
  - 둘째 날짜가 News Release Date다. 두 자리 연도는 90 이상이면 19xx, 아니면 20xx다.
  - 결과 `date`는 엄격히 증가해야 한다. 맞는 줄이 하나도 없으면 `ValueError`다.
- `parse_nyfed_mct`
  - `pd.read_excel(BytesIO, sheet_name=None, header=5, engine="openpyxl")`로 모든 시트를 한 번에 읽는다. 시트마다 따로 부르면 수 분이 걸린다.
  - `^Charts(\d{4})(\d{2})$` 시트만 쓰고, 표지는 건너뛴다. 하나도 없으면 `ValueError`다.
  - `Date` 열 처리
    - datetime 형이면 그대로 쓴다.
    - 아니면 `s = Date.astype(str).str.strip()`로 만든다. `%Y-%m-%d`로 읽고, 못 읽은 것만 `%d-%b-%Y`로 다시 읽는다.
    - 비지 않은 칸 가운데 끝내 못 읽은 것이 있으면 `ValueError`다.
  - `Date` 밖의 열을 녹인다.

- [ ] **Step 1: 실패하는 테스트** — `tests/test_file_parsers_vintage.py` (xlsx는 `tests.files_samples.xlsx`로 만든다)

```python
def test_piger_fixes_known_typo_and_flags_others():
    head = [None, dt(2025, 12, 29), dt(2025, 1, 30), dt(2026, 3, 2)]
    rows = [head, [dt(2025, 11, 1), 0.01, 0.01, 0.01], [dt(2025, 12, 1), None, 0.02, 0.02]]
    df = vp.parse_piger_rt(xlsx({"Sheet1": rows}))
    assert sorted(df["vintage"].unique()) == [pd.Timestamp(d) for d in
                                              ("2025-12-29", "2026-01-30", "2026-03-02")]
    bad = [None, dt(2025, 12, 29), dt(2024, 5, 1)]
    with pytest.raises(ValueError, match="단조"):
        vp.parse_piger_rt(xlsx({"Sheet1": [bad, [dt(2025, 11, 1), 0.01, 0.01]]}))


def _cfnai_book(release_rows, extra_header=()):
    key = [["Key"], ["release_date", "Date of CFNAI release"], [None]]
    rel = key + [["release_date", "cfnai_month", "as_of_date"], *release_rows]
    return xlsx({
        "cfnai_realtime": [[None, "CF12019", "CF312019", "CF22019", *extra_header],
                           ["31-Mar-1967", -0.49, None, -0.5],
                           [dt(1967, 4, 30), 0.1, 0.2, 0.11]],
        "P&I": [[None, "PI12019  "], [dt(1967, 3, 1), -0.1]],
        "release_dates": rel,
    })


def test_cfnai_series_vintages_and_missing_release():
    content = _cfnai_book([[dt(2019, 2, 21), dt(2019, 1, 1), dt(2019, 2, 19)]])
    df = vp.parse_cfnai_rt(content)
    assert set(df["series"]) == {"CFNAI", "CFNAI_MA3", "PI"}
    jan = df[(df["series"] == "CFNAI") & (df["date"] == "1967-03-01")]
    assert jan["vintage"].tolist() == [pd.Timestamp("2019-02-21"), pd.NaT]   # 2019-02 발표일 없음
    assert df[df["series"] == "PI"]["date"].tolist() == [pd.Timestamp("1967-03-01")]


def test_cfnai_unknown_header_raises():
    with pytest.raises(ValueError, match="cfnai"):
        vp.parse_cfnai_rt(_cfnai_book([[dt(2019, 2, 21), dt(2019, 1, 1), None]],
                                      extra_header=("XYZ12019",)))


RELEASE_TXT = (
    "Deadline and Release Dates\r\n\r\nSurvey   True Deadline Date   News Release Date\r\n\r\n"
    "1990 Q2             8/23/90*            8/31/90*\r\n"
    "     Q3             8/23/90             8/31/90\r\n\r\n"
    "1996 Q1             3/2/96**            3/11/96**\r\n\r\n"
    "2025 Q4             11/11/25***         11/17/25***\r\n\r\n*The 1990Q2 survey ...\r\n")


def test_spf_release_dates_carry_year_and_strip_marks():
    df = vp.parse_spf_release_dates(RELEASE_TXT.encode("latin-1"))
    got = dict(zip(df["date"], df["release"]))
    assert got[pd.Timestamp("1990-04-01")] == pd.Timestamp("1990-08-31")
    assert got[pd.Timestamp("1990-07-01")] == pd.Timestamp("1990-08-31")
    assert got[pd.Timestamp("1996-01-01")] == pd.Timestamp("1996-03-11")
    assert got[pd.Timestamp("2025-10-01")] == pd.Timestamp("2025-11-17")


def test_spf_inflation_quarters_and_na():
    rows = [["YEAR", "QUARTER", "INFCPI1YR"], [1981, 3, 7.5], [1981, 4, "#N/A"]]
    df = vp.parse_spf_inflation(xlsx({"INFLATION": rows}))
    assert df["date"].tolist() == [pd.Timestamp("1981-07-01")]


def test_mct_two_date_formats_and_vintage_from_sheet():
    pad = [[None]] * 5
    book = {"MCT Inflation": [["Updated on Nov 25"]],
            "Charts202509": pad + [["Date", "Core (12m)"], ["01-Jan-1960", 2.07]],
            "Charts202511": pad + [["Date", "Core (12m)"], ["1960-01-01", 2.05]]}
    df = vp.parse_nyfed_mct(xlsx(book))
    assert sorted(df["vintage"].unique()) == [pd.Timestamp("2025-09-01"), pd.Timestamp("2025-11-01")]
    assert (df["date"] == pd.Timestamp("1960-01-01")).all()
    book["Charts202512"] = pad + [["Date", "Core (12m)"], ["2025/12/01", 2.0]]
    with pytest.raises(ValueError, match="nyfed_mct"):
        vp.parse_nyfed_mct(xlsx(book))
```

  - `dt`는 `datetime.datetime`이다.

- [ ] **Step 2: 실패 확인**
  - Run: `uv run pytest tests/test_file_parsers_vintage.py -q`
  - Expected: FAIL (`ModuleNotFoundError`)

- [ ] **Step 3: `store/file_vintage_parsers.py`를 만들고 `PARSERS`에 키 8개를 더한다**
  - 더할 키: `piger_rt`, `cfnai_rt_1`, `cfnai_rt_2`, `cfnai_rt_3`(셋 다 `parse_cfnai_rt`), `spf_inflation`, `spf_median_level`, `spf_release_dates`, `nyfed_mct`.
  - 그 뒤 `set(PARSERS) == set(manifest.PUBLIC_FILES)`를 `tests/test_public_files_manifest.py`에 더한다.

- [ ] **Step 4: 통과 확인**
  - Run: `uv run pytest tests/test_file_parsers_vintage.py tests/test_file_parsers_snapshot.py tests/test_public_files_manifest.py -q`
  - Expected: PASS

- [ ] **Step 5: 커밋**

```bash
git add src/qdata/store/file_vintage_parsers.py src/qdata/store/file_parsers.py tests/test_file_parsers_vintage.py tests/test_public_files_manifest.py
git commit -m "feat(files): Piger·CFNAI 실시간·SPF·MCT 빈티지 파서 — 발표일 단조 검사"
```

### Task 4: 공개 파일 수집기 (`public_files` raw)

**Files:**
- Create: `src/qdata/ingest/public_files.py`
- Create: `tests/http_fakes.py`
- Test: `tests/test_public_files_ingest.py`

**Interfaces:**
- Consumes:
  - `_http.get_conditional`·`Fetched`·`HttpError` (Task 1)
  - `manifest.PUBLIC_FILES` (Task 1)
  - `file_parsers.PARSERS`·`data_hash` (Task 2·3)
  - `lake.write_raw_snapshot`
  - `qdata.institutions.robots.RobotsRules`
- Produces (`ingest/public_files.py`):
  - `SOURCE = "public_files"`
  - `RAW_COLUMNS = ("url", "sha256", "data_sha256", "etag", "last_modified", "content")`
  - `class RobotsUnavailable(Exception)`
  - `class RobotsCheck`: 회차마다 하나 만든다. `allowed(url: str) -> bool`.
    - 호스트마다 `https://{host}/robots.txt`를 `_http.get_conditional(..., timeout=30)`로 한 번만 받는다.
    - 200이면 `RobotsRules.parse(content.decode("utf-8", errors="replace"))`다. `HttpError`(4xx)면 `RobotsRules.allow_all()`이다. 그 밖의 예외는 기억해 두고, 그 호스트의 모든 호출에서 `RobotsUnavailable`을 올린다.
    - 판정 경로는 `urlsplit(url).path`에 쿼리가 있으면 `?query`를 붙인 것이다. 토큰은 `"qdata"`다.
  - `snapshots(root: Path, key: str) -> list[tuple[str, pd.Series]]`: `(asof, 행)`을 asof 오름차순으로 준다. Task 5가 쓴다.
  - `fetch_public_files(root: Path, keys: Iterable[str] | None = None, today: str | None = None) -> dict[str, str]`
    - 키 → 상태. 상태는 `new`, `unchanged`, `failed:unparsed`, `failed:robots`, `failed:<예외 클래스 이름>`이다.
    - 예외를 올리지 않는다. 실패 이유는 `[warn] {key}: {예외 종류}: {메시지}` 한 줄로 출력한다.
    - `keys=None`이면 `PUBLIC_FILES`의 모든 키다. 없는 키는 `KeyError`다(호출 전 인자 검사라 예외다).
    - `today` 기본값은 `pd.Timestamp.now(tz="Asia/Seoul").date().isoformat()`이다.

키 하나의 처리 순서. "최신"은 raw의 가장 늦은 스냅샷 하나이고, 파싱 성공 여부는 따지지 않는다.

1. 최신이 `today`면 요청하지 않는다. 최신의 `data_sha256`이 있으면 `unchanged`, 없으면 `failed:unparsed`다.
2. `RobotsCheck.allowed(url)`가 False면 `failed:robots`다.
3. 조건부 헤더는 최신의 `data_sha256`이 있을 때만 보낸다(최신의 `etag`·`last_modified`).
   - 최신이 파싱 실패 스냅샷이면 헤더 없이 다시 받는다. 파서를 고친 다음 회차가 같은 바이트로 새 스냅샷을 쓰게 하려는 것이다.
4. 304면 `unchanged`다.
5. 최신이 파싱된 스냅샷이고 바이트 sha256이 같으면 `unchanged`다.
6. 파서를 돌린다. 어떤 예외든 파싱 실패다.
   - 실패: 바이트가 최신과 같으면 쓰지 않는다. 다르면 `data_sha256=None`으로 쓴다. 상태는 둘 다 `failed:unparsed`다.
   - 성공: `data_hash`가 최신의 `data_sha256`과 같으면 `unchanged`다. 아니면 새 스냅샷을 쓰고 `new`다.
7. raw는 `write_raw_snapshot(root, SOURCE, key, 한 행 DataFrame, today)`로 쓴다. 열 순서는 `RAW_COLUMNS`다.

- [ ] **Step 1: 실패하는 테스트** — `tests/test_public_files_ingest.py`
  - `fake_get`은 새 공용 모듈 `tests/http_fakes.py`의 픽스처다(Task 6도 쓴다). `_http.get_conditional`을 바꿔 끼우고, URL별 응답 목록을 차례로 내준다. 호출마다 `(url, etag, last_modified)`를 기록한다. robots.txt URL도 같은 표에 둔다. 기본값은 404(`HttpError`)다.
  - `EBP_URL = manifest.PUBLIC_FILES["ebp"]`

```python
# CSV1은 tests.files_samples에서 가져온다: b"date,gz_spread,ebp,est_prob\n1973-01-01,1.0,2.0,0.5\n"
CSV1_REGEN = b"date,gz_spread,ebp,est_prob\r\n1973-01-01,1.00,2.00,0.50\r\n"  # 바이트만 다르다
CSV2 = b"date,gz_spread,ebp,est_prob\n1973-01-01,1.0,2.0,0.6\n"


def raw_rows(root):
    return public_files.snapshots(root, "ebp")


def test_first_fetch_writes_bytes_and_hashes(tmp_path, fake_get):
    fake_get.add(EBP_URL, Fetched(200, CSV1, '"e1"', "Fri, 04 Dec 2026 15:00:15 GMT"))
    assert public_files.fetch_public_files(tmp_path, ["ebp"], today="2026-12-07") == {"ebp": "new"}
    (asof, row), = raw_rows(tmp_path)
    assert asof == "2026-12-07" and row["content"] == CSV1 and row["etag"] == '"e1"'
    assert row["sha256"] == hashlib.sha256(CSV1).hexdigest()
    assert row["data_sha256"] == file_parsers.data_hash(file_parsers.parse_ebp(CSV1))


def test_not_modified_sends_stored_validators_and_writes_nothing(tmp_path, fake_get):
    fake_get.add(EBP_URL, Fetched(200, CSV1, '"e1"', None), Fetched(304, b"", None, None))
    public_files.fetch_public_files(tmp_path, ["ebp"], today="2026-12-07")
    assert public_files.fetch_public_files(tmp_path, ["ebp"], today="2026-12-08") == {"ebp": "unchanged"}
    assert fake_get.calls_for(EBP_URL)[-1] == (EBP_URL, '"e1"', None)
    assert len(raw_rows(tmp_path)) == 1


def test_regenerated_bytes_with_same_table_are_not_a_new_snapshot(tmp_path, fake_get):
    fake_get.add(EBP_URL, Fetched(200, CSV1, None, None), Fetched(200, CSV1_REGEN, None, None),
                 Fetched(200, CSV2, None, None))
    public_files.fetch_public_files(tmp_path, ["ebp"], today="2026-12-07")
    assert public_files.fetch_public_files(tmp_path, ["ebp"], today="2026-12-08") == {"ebp": "unchanged"}
    assert public_files.fetch_public_files(tmp_path, ["ebp"], today="2026-12-09") == {"ebp": "new"}
    assert [a for a, _ in raw_rows(tmp_path)] == ["2026-12-07", "2026-12-09"]


def test_todays_snapshot_means_no_request(tmp_path, fake_get):
    fake_get.add(EBP_URL, Fetched(200, CSV1, None, None))
    public_files.fetch_public_files(tmp_path, ["ebp"], today="2026-12-07")
    n = len(fake_get.calls)
    assert public_files.fetch_public_files(tmp_path, ["ebp"], today="2026-12-07") == {"ebp": "unchanged"}
    assert len(fake_get.calls) == n


def test_unparsed_bytes_are_kept_and_fail_every_run_until_fixed(tmp_path, fake_get, monkeypatch):
    fake_get.add(EBP_URL, Fetched(200, CSV1, '"e1"', None), Fetched(200, b"garbage", '"e2"', None),
                 Fetched(200, b"garbage", '"e2"', None), Fetched(200, b"garbage", '"e2"', None))
    public_files.fetch_public_files(tmp_path, ["ebp"], today="2026-12-07")
    assert public_files.fetch_public_files(tmp_path, ["ebp"], today="2026-12-08") == {"ebp": "failed:unparsed"}
    assert raw_rows(tmp_path)[-1][1]["data_sha256"] is None
    assert public_files.fetch_public_files(tmp_path, ["ebp"], today="2026-12-09") == {"ebp": "failed:unparsed"}
    assert fake_get.calls_for(EBP_URL)[-1] == (EBP_URL, None, None)      # 헤더 없이 다시 받는다
    assert len(raw_rows(tmp_path)) == 2                                  # 같은 실패 바이트는 다시 쓰지 않는다
    monkeypatch.setitem(file_parsers.PARSERS, "ebp", lambda b: pd.DataFrame({"x": [1.0]}))  # 파서 수정
    assert public_files.fetch_public_files(tmp_path, ["ebp"], today="2026-12-10") == {"ebp": "new"}


def test_robots_disallow_blocks_download(tmp_path, fake_get):
    fake_get.add("https://www.federalreserve.gov/robots.txt",
                 Fetched(200, b"User-agent: *\nDisallow: /econres/notes/\n", None, None))
    assert public_files.fetch_public_files(tmp_path, ["ebp"], today="2026-12-07") == {"ebp": "failed:robots"}
    assert fake_get.calls_for(EBP_URL) == []


def test_robots_server_error_fails_that_host_only(tmp_path, fake_get):
    fake_get.fail("https://www.federalreserve.gov/robots.txt", RuntimeError("다운로드 실패"))
    fake_get.add(manifest.PUBLIC_FILES["ofr_fsi"], Fetched(200, b"Date,OFR FSI\n2000-01-03,1.0\n", None, None))
    got = public_files.fetch_public_files(tmp_path, ["ebp", "ofr_fsi"], today="2026-12-07")
    assert got == {"ebp": "failed:RobotsUnavailable", "ofr_fsi": "new"}


def test_one_failed_key_keeps_the_others(tmp_path, fake_get):
    fake_get.fail(EBP_URL, _http.HttpError(403, EBP_URL))
    fake_get.add(manifest.PUBLIC_FILES["ofr_fsi"], Fetched(200, b"Date,OFR FSI\n2000-01-03,1.0\n", None, None))
    got = public_files.fetch_public_files(tmp_path, ["ebp", "ofr_fsi"], today="2026-12-07")
    assert got == {"ebp": "failed:HttpError", "ofr_fsi": "new"}
```

- [ ] **Step 2: 실패 확인**
  - Run: `uv run pytest tests/test_public_files_ingest.py -q`
  - Expected: FAIL (`ModuleNotFoundError: qdata.ingest.public_files`)

- [ ] **Step 3: `ingest/public_files.py`를 Interfaces와 처리 순서대로 만든다**

- [ ] **Step 4: 통과 확인**
  - Run: `uv run pytest tests/test_public_files_ingest.py tests/test_public_files_manifest.py -q`
  - Expected: PASS

- [ ] **Step 5: 커밋**

```bash
git add src/qdata/ingest/public_files.py tests/http_fakes.py tests/test_public_files_ingest.py
git commit -m "feat(files): 공개 파일 수집기 — 조건부 GET·표 해시·robots, 파싱 실패 바이트 보존"
```

### Task 5: clean 빌더 + API 넷 + 커버리지·DuckDB 뷰

**Files:**
- Create: `src/qdata/store/public_files.py`
- Modify: `src/qdata/store/__init__.py` (`build_clean_public_files` 재수출)
- Modify: `src/qdata/api.py` (함수 넷, `coverage()`)
- Modify: `src/qdata/store/lake.py` (`connect()` 뷰 목록)
- Test: `tests/test_public_files_store.py`, `tests/test_api_public_files.py`

**Interfaces:**
- Consumes:
  - `ingest.public_files.SOURCE`·`RAW_COLUMNS`·`snapshots` (Task 4)
  - `file_parsers.PARSERS` (Task 2·3)
  - `manifest.FILE_DATASETS`·`KEN_FRENCH_TABLES` (Task 1)
- Produces:
  - `store.public_files.build_clean_public_files(root: Path, progress: Callable[[str], None] = print) -> dict[str, Path]`
    - 쓴 clean 파일만 이름 → 경로로 돌려준다: `file_series`, `file_vintages`, `ken_french`.
  - API 넷. 서명과 규칙은 Global Constraints 그대로다.
  - `coverage()`에 넷을 더한다: `("file_series", "file_series", "dataset", "value", "date")`, `("file_vintages", "file_vintages", "dataset", "value", "vintage")`, `("ads_vintages", "ads_vintages", "series", "value", "vintage")`, `("ken_french", "ken_french", "table", "value", "date")`.
  - `lake.connect()` 뷰에 `file_series`, `file_vintages`, `ads_vintages`, `ken_french`를 더한다.

빌더 규칙:
- 키마다 "읽을 수 있는 최신 스냅샷"을 쓴다. 스냅샷을 최신부터 거슬러 올라가며 지금의 `PARSERS[key]`로 파싱하고, 처음 성공한 것을 쓴다.
  - raw의 `data_sha256`은 보지 않는다. 그래서 파서를 고치면 `files rebuild`만으로 clean이 바뀐다.
  - 최신이 실패해 더 이른 것을 쓰면 `progress(f"[warn] {key}: {실패 asof} 파싱 실패 — {쓴 asof} 사용")`.
- raw 키가 없는 데이터셋(`ads`)은 이 빌더가 건너뛴다. 그 clean은 자기 빌더가 만든다(Task 6).
- 데이터셋은 키가 모두 읽혀야 만든다.
  - 하나라도 스냅샷이 없거나 모두 실패하면 그 데이터셋을 빼고 `progress(f"[warn] {dataset}: {key} 없음 — 제외")`를 낸다. 나머지 데이터셋은 계속 만든다.
  - 일부 파일만으로 만든 이력은 조용히 짧아지므로 만들지 않는다.
- 종류별 조립
  - `series`: 파서 결과에 `dataset`과 `asof`(쓴 스냅샷의 날짜, datetime64)를 붙인다.
  - `release`
    - 여러 파일은 이어 붙인다. CFNAI 2번과 3번은 자료월 2018-12 열이 겹친다.
    - `[series, date, vintage, value]`가 같은 중복 행은 하나만 남긴다.
    - `[series, date, vintage]`가 같은데 값이 다르면 `ValueError`다. 메시지에 데이터셋과 첫 충돌 행을 넣는다.
  - `survey`
    - `spf_release_dates`의 `[date, release]`로 설문 분기마다 `vintage`를 채운다.
    - 1990-04-01 전 분기는 NaT다. 1990-04-01 이후인데 발표일이 없으면 NaT로 두고 `[warn]`을 낸다.
    - 두 파일에 같은 `[series, date]`가 있으면 `ValueError`다.
  - `data_month`: 파서 결과 그대로다.
- Ken French: 표마다 `table`과 `asof`를 붙인다.
- 출력 정렬과 열은 Global Constraints의 clean 표대로 하고, `lake.write_clean`으로 쓴다.
- 만들 데이터셋이 하나도 없는 clean은 쓰지 않는다. 그 이름은 반환 dict에서 빠진다.

API 규칙 (Global Constraints에 없는 것):
- 데이터셋 종류는 `manifest.FILE_DATASETS[dataset][0]`이다. 없는 이름은 `KeyError`다.
- `ads`는 `ads_vintages` clean을 읽는다(Task 6). 다른 `release`·`survey`·`data_month`는 `file_vintages`를 `dataset`으로 걸러 읽는다.
- `load_file_asof`의 `release`는 시리즈마다 따로 정한다.
  - `v = max(vintage <= asof)`를 찾는다.
  - 그 시리즈의 `vintage == v` 행만 남긴다.
  - 시리즈들을 관측일 합집합으로 펼친다.
- ADS는 v를 찾을 때 `vintage` 열만 `[("vintage", "<=", asof), ("vintage", ">", asof - 120일)]`로 읽는다.
  - 비어 있으면 `("vintage", "<=", asof)`만으로 다시 찾는다.
  - 그다음 `("vintage", "==", v)`로 값을 읽는다. 33백만 행 전체를 읽지 않으려는 것이다.
- `start`·`end`는 시리즈 선택과 as-of 판정 뒤 관측일에 적용한다.

- [ ] **Step 1: 실패하는 테스트**
  - 도우미 `put_raw(root, key, content: bytes, asof: str, data_sha256="x")`는 `RAW_COLUMNS` 한 행을 `write_raw_snapshot`으로 쓴다.
  - 빈티지 테스트는 `monkeypatch.setitem(file_parsers.PARSERS, key, lambda b: FRAME)`으로 파서 출력을 정해 둔다.

```python
# tests/test_public_files_store.py
def test_builder_falls_back_to_latest_parseable_snapshot(tmp_path):
    put_raw(tmp_path, "ebp", CSV1, "2026-12-07")
    put_raw(tmp_path, "ebp", b"garbage", "2026-12-08", data_sha256=None)
    msgs = []
    out = store_files.build_clean_public_files(tmp_path, progress=msgs.append)
    fs = pd.read_parquet(out["file_series"])
    assert set(fs["asof"]) == {pd.Timestamp("2026-12-07")}
    assert any("2026-12-08 파싱 실패" in m for m in msgs)


def test_dataset_with_missing_file_is_left_out(tmp_path, monkeypatch):
    put_raw(tmp_path, "ebp", CSV1, "2026-12-07")
    for k in ("cfnai_rt_1", "cfnai_rt_2"):                    # 3번 파일 없음
        monkeypatch.setitem(file_parsers.PARSERS, k, lambda b: CFNAI_FRAME)
        put_raw(tmp_path, k, b"x", "2026-12-07")
    msgs = []
    out = store_files.build_clean_public_files(tmp_path, progress=msgs.append)
    assert "file_vintages" not in out
    assert "ebp" in set(pd.read_parquet(out["file_series"])["dataset"])
    assert any("cfnai_rt: cfnai_rt_3 없음" in m for m in msgs)


def test_cfnai_overlap_dedups_and_conflict_raises(tmp_path, monkeypatch):
    a = vintage_frame("CFNAI", [("1967-03-01", "2019-01-28", 0.1)])
    b = vintage_frame("CFNAI", [("1967-03-01", "2019-01-28", 0.1), ("1967-03-01", "2019-02-21", 0.2)])
    for k, fr in (("cfnai_rt_1", a), ("cfnai_rt_2", a), ("cfnai_rt_3", b)):
        monkeypatch.setitem(file_parsers.PARSERS, k, lambda _b, fr=fr: fr)
        put_raw(tmp_path, k, b"x", "2026-12-07")
    fv = pd.read_parquet(store_files.build_clean_public_files(tmp_path)["file_vintages"])
    assert len(fv[fv["dataset"] == "cfnai_rt"]) == 2
    bad = vintage_frame("CFNAI", [("1967-03-01", "2019-01-28", 0.15)])
    monkeypatch.setitem(file_parsers.PARSERS, "cfnai_rt_3", lambda _b: bad)
    with pytest.raises(ValueError, match="cfnai_rt"):
        store_files.build_clean_public_files(tmp_path)
```

  - `vintage_frame(series, rows)`는 `[(date, vintage, value)]`로 long 표를 만드는 테스트 도우미다. `CFNAI_FRAME = vintage_frame("CFNAI", [("1967-03-01", "2019-02-21", 0.1)])`.

```python
# tests/test_api_public_files.py — lake_env 픽스처 위에서 빌더를 돌린 뒤 api를 부른다
PIGER = vintage_frame("rec_prob", [("2025-11-01", "2026-01-30", 0.1), ("2025-12-01", "2026-01-30", 0.2),
                                   ("2025-12-01", "2026-03-02", 0.25), ("2026-01-01", "2026-03-02", 0.3)])


def test_release_asof_takes_one_vintage_without_carrying_old_dates(lake_env, piger_built):
    a = api.load_file_asof("piger_rt", "2026-02-15")
    assert a["rec_prob"].tolist() == [0.1, 0.2]
    b = api.load_file_asof("piger_rt", "2026-03-02")
    assert list(b.index) == [pd.Timestamp("2025-12-01"), pd.Timestamp("2026-01-01")]   # 2025-11 없음


def test_release_asof_per_series_gaps_are_nan_and_nat_is_ignored(lake_env, cfnai_built):
    # CFNAI: 2019-02-21 빈티지 1967-03·1967-04, NaT 빈티지 1967-05.  PI: 2019-02-21 빈티지 1967-03만
    w = api.load_file_asof("cfnai_rt", "2030-01-01", series=["PI", "CFNAI"])
    assert list(w.columns) == ["PI", "CFNAI"]
    assert pd.isna(w.loc["1967-04-01", "PI"]) and "1967-05-01" not in w.index.strftime("%Y-%m-%d")


def test_survey_asof_includes_released_surveys_only(lake_env, spf_built):
    # INFCPI1YR: 1981Q3(발표일 없음 → NaT), 1990Q2(1990-08-31), 1996Q1(1996-03-11)
    assert list(api.load_file_asof("spf", "1996-03-10", series=["INFCPI1YR"]).index) == [pd.Timestamp("1990-04-01")]
    assert len(api.load_file_asof("spf", "1996-03-11", series=["INFCPI1YR"])) == 2
    v = api.load_file_vintages("spf", series=["INFCPI1YR"])
    assert v.loc[v["date"] == "1981-07-01", "vintage"].isna().all()


def test_kind_mismatch_is_value_error(lake_env, piger_built):
    with pytest.raises(ValueError):
        api.load_file_asof("nyfed_mct", "2026-01-01")
    with pytest.raises(ValueError):
        api.load_file_asof("ebp", "2026-01-01")
    with pytest.raises(ValueError):
        api.load_file_series("piger_rt")
    with pytest.raises(ValueError):
        api.load_file_vintages("ebp")


def test_unknown_names_and_early_asof_are_key_errors(lake_env, piger_built):
    with pytest.raises(KeyError):
        api.load_file_series("nope")
    with pytest.raises(KeyError):
        api.load_ken_french("nope")
    with pytest.raises(KeyError, match="piger_rt/rec_prob: 2000-01-01 이전 빈티지 없음 — 첫 빈티지 2026-01-30"):
        api.load_file_asof("piger_rt", "2000-01-01")


def test_series_and_ken_french_are_wide_in_requested_order(lake_env, ebp_and_ff_built):
    assert list(api.load_file_series("ebp").columns) == ["ebp", "est_prob", "gz_spread"]
    k = api.load_ken_french("factors_m", series=["RF", "Mkt-RF"], start="1926-08-01")
    assert list(k.columns) == ["RF", "Mkt-RF"] and k.index.min() == pd.Timestamp("1926-08-01")
    with pytest.raises(KeyError):
        api.load_file_series("ebp", series=["nope"])


def test_coverage_and_duckdb_views(lake_env, ebp_and_ff_built):
    cov = api.coverage()
    assert {"file_series", "ken_french"} <= set(cov["source"])
    assert lake.connect(lake_env).execute("select count(*) from ken_french").fetchone()[0] > 0
```

  - `*_built` 픽스처는 위 프레임으로 raw를 쓰고 `build_clean_public_files(lake_env)`를 돌린다.
  - `ebp_and_ff_built`는 `tests.files_samples`의 `CSV1`과 `zipped(..., FF_MONTHLY)`를 실제 파서로 쓴다.

- [ ] **Step 2: 실패 확인**
  - Run: `uv run pytest tests/test_public_files_store.py tests/test_api_public_files.py -q`
  - Expected: FAIL (`ModuleNotFoundError: qdata.store.public_files`)

- [ ] **Step 3: 빌더, API 넷, `coverage()`·`connect()`를 규칙대로 만든다**
  - API 독스트링 첫 줄에 종류별 as-of 뜻을 적는다. 끝에 "한국 시각 사용 규칙은 소비자 몫(예: ADS D → D+1 07:00 KST)"을 적는다.

- [ ] **Step 4: 통과 확인**
  - Run: `uv run pytest tests/test_public_files_store.py tests/test_api_public_files.py tests/test_api.py tests/test_macro.py -q`
  - Expected: PASS

- [ ] **Step 5: 커밋**

```bash
git add src/qdata/store/public_files.py src/qdata/store/__init__.py src/qdata/store/lake.py src/qdata/api.py tests/test_public_files_store.py tests/test_api_public_files.py
git commit -m "feat(files): 공개 파일 clean 셋과 as-of API — 종류별 빈티지 규칙"
```

### Task 6: ADS 빈티지 수집 + clean

**Files:**
- Create: `src/qdata/ingest/ads.py`, `src/qdata/store/ads.py`
- Modify: `src/qdata/store/__init__.py` (`build_clean_ads_vintages` 재수출)
- Test: `tests/test_ads_vintages.py`

**Interfaces:**
- Consumes:
  - `_http.get_conditional` (Task 1)
  - `manifest.ADS_LATEST_URL`·`ADS_ALL_VINTAGES_URL` (Task 1)
  - `public_files.RobotsCheck` (Task 4)
  - `lake.write_raw_snapshot`·`write_clean`
  - API의 `ads` 경로 (Task 5)
- Produces:
  - `ingest/ads.py`
    - `SOURCE = "ads_vintages"`, `KEY = "ADS_Index"`
    - `parse_ads_latest(content: bytes) -> pd.DataFrame`
      - `[date, value]`이다. `Sheet1`의 `Date`(텍스트 `%Y:%m:%d`)와 `ADS_Index` 열을 쓴다. `RECBARS`는 버린다.
      - 2026-12-07 확인: 열은 `Date, ADS_Index, RECBARS`다. 이 파일은 zip의 마지막 빈티지(2026-12-04)와 24,381일 모두 차이가 0.0이다.
    - `parse_ads_zip(content: bytes, only_after: pd.Timestamp | None = None) -> pd.DataFrame`
      - long `[vintage, date, value]`이다. `(vintage, date)`로 정렬하고 NaN은 뺀다.
      - `only_after`가 있으면 그보다 늦은 빈티지 열만 읽는다.
    - `fetch_ads_vintages(root: Path, today: str | None = None) -> list[pd.Timestamp]`: 새로 쓴 빈티지를 돌려준다.
      - 받기·robots·파싱 실패는 예외로 올린다. CLI가 0이 아닌 종료 코드로 바꾼다.
  - `store/ads.py`: `build_clean_ads_vintages(root: Path) -> Path`. raw가 없으면 `FileNotFoundError`다(hydrate가 건너뛴다).

`parse_ads_zip` 알고리즘 (2026-12-06 `ads_fast.py`로 실측한 방식. `read_excel`은 1.48GB 시트에서 쓸 수 없다):
1. 바깥 zip에는 `.xlsx` 하나만 있어야 한다. 그 바이트를 메모리에 올려 다시 `zipfile`로 연다.
2. `xl/sharedStrings.xml`의 `<si>(.*?)</si>`(re.S)에서 태그를 지운 텍스트가 공유 문자열 표다.
3. `xl/worksheets/sheet1.xml`을 64MB씩 읽는다. 조각마다 마지막 `</row>` 뒤를 다음 조각으로 넘긴다.
4. 정규식:
   - `ROW = rb'<row r="(\d+)"[^>]*>(.*?)</row>'` (re.S)
   - `CELL = rb'<c r="([A-Z]+)\d+"((?: [a-z]+="[^"]*")*)\s*(?:/>|>(?:<f>[^<]*</f>)?(?:<v>([^<]*)</v>)?</c>)'`
   - 속성에 `t="s"`가 있으면 `<v>`는 공유 문자열 번호다.
5. 1행이 머리다.
   - A1은 `Date`여야 한다.
   - 나머지 머리는 `^ADS_INDEX_(\d{6})$`에 맞아야 하고, `%m%d%y`로 읽은 날짜가 엄격히 증가해야 한다.
   - 어긋나면 `ValueError`다.
6. 2행부터 A열은 `%Y:%m:%d` 날짜다. 못 읽으면 `ValueError`다. 다른 열은 float다. 셀이 없거나 비면 결측이다.
7. 열 문자를 빈티지로 바꾸는 표는 머리에서 만든다. 결과는 값 배열을 빈티지별로 모아 만든다. 행마다 dict를 만들면 33백만 개가 되어 메모리가 넘친다.

`fetch_ads_vintages` 순서:
1. `today` 파일이 이미 있으면 요청 없이 `[]`다.
2. robots 확인은 `RobotsCheck`다.
3. raw가 없으면(첫 회차) 최신 파일 없이 zip을 받아 전부 쓴다.
4. raw가 있으면 저장된 마지막 빈티지 `v_last`를 구한다. 가장 늦은 raw 파일의 `vintage` 열 최댓값이다.
   - 최신 파일을 받아 `v_last` 행과 비교한다. 날짜 집합이 같고 `max|Δ| ≤ 1e-9`면 `print("ADS: 변화 없음")` 뒤 `[]`다.
   - 다르면 zip을 받아 `parse_ads_zip(content, only_after=v_last)`를 돈다.
   - 새 빈티지가 없으면 `print("[warn] ADS 최신 파일은 바뀌었는데 zip에 새 빈티지가 없다 — 다음 회차에 다시 본다")` 뒤 `[]`다. 실패가 아니다.
5. 새 빈티지는 `write_raw_snapshot(root, SOURCE, KEY, df, today)`로 쓴다. 열 순서는 `[vintage, date, value]`다.
6. `get_conditional` 시간 상한: 최신 파일 120초, zip 300초.

`build_clean_ads_vintages` 규칙:
- `raw/ads_vintages/ADS_Index/*.parquet`를 모두 읽어 잇는다.
- `[vintage, date, value]`가 같은 중복은 하나만 남긴다. `[vintage, date]`가 같은데 값이 다르면 `ValueError`다.
- `series="ADS_Index"`를 붙인다. `[vintage, date]`로 정렬하고 `lake.write_clean(df, path, compression="zstd", row_group_size=1_000_000)`로 쓴다.

- [ ] **Step 1: 실패하는 테스트** — `tests/test_ads_vintages.py`
  - `_ads_zip(header, rows) -> bytes`는 openpyxl로 xlsx를 만들고 바깥 zip에 넣는다. openpyxl은 문자열을 공유 문자열로 쓰므로 실제 파일과 같은 경로를 탄다.
  - `_latest(rows) -> bytes`는 `Date, ADS_Index, RECBARS` xlsx를 만든다.
  - `fake_get`은 `tests/http_fakes.py`(Task 4)의 픽스처다.

```python
H = ["Date", "ADS_INDEX_120508", "ADS_INDEX_121108"]
ROWS = [["1960:03:01", -0.58, -0.57], ["1960:03:02", None, -0.63]]


def test_zip_parse_reads_vintages_and_skips_empty_cells():
    df = ads.parse_ads_zip(_ads_zip(H, ROWS))
    assert sorted(df["vintage"].unique()) == [pd.Timestamp("2008-12-05"), pd.Timestamp("2008-12-11")]
    first = df[df["vintage"] == "2008-12-05"]
    assert first["date"].tolist() == [pd.Timestamp("1960-03-01")]


def test_zip_parse_only_after_reads_newer_columns():
    df = ads.parse_ads_zip(_ads_zip(H, ROWS), only_after=pd.Timestamp("2008-12-05"))
    assert df["vintage"].unique().tolist() == [pd.Timestamp("2008-12-11")]


@pytest.mark.parametrize("header", [
    ["Day", "ADS_INDEX_120508"],
    ["Date", "ADS_INDEX_1205"],
    ["Date", "ADS_INDEX_121108", "ADS_INDEX_120508"],
])
def test_zip_header_is_validated(header):
    with pytest.raises(ValueError):
        ads.parse_ads_zip(_ads_zip(header, [["1960:03:01"] + [0.1] * (len(header) - 1)]))


def test_daily_check_skips_zip_when_latest_matches(tmp_path, fake_get):
    fake_get.add(manifest.ADS_ALL_VINTAGES_URL, Fetched(200, _ads_zip(H, ROWS), None, None))
    assert len(ads.fetch_ads_vintages(tmp_path, today="2026-12-07")) == 2
    fake_get.add(manifest.ADS_LATEST_URL,
                 Fetched(200, _latest([["1960:03:01", -0.57, 0], ["1960:03:02", -0.63, 0]]), None, None))
    assert ads.fetch_ads_vintages(tmp_path, today="2026-12-08") == []
    assert len(fake_get.calls_for(manifest.ADS_ALL_VINTAGES_URL)) == 1


def test_new_vintage_writes_only_the_new_columns(tmp_path, fake_get):
    fake_get.add(manifest.ADS_ALL_VINTAGES_URL, Fetched(200, _ads_zip(H, ROWS), None, None),
                 Fetched(200, _ads_zip(H + ["ADS_INDEX_121808"], [r + [-0.5] for r in ROWS]), None, None))
    ads.fetch_ads_vintages(tmp_path, today="2026-12-07")
    fake_get.add(manifest.ADS_LATEST_URL,
                 Fetched(200, _latest([["1960:03:01", -0.5, 0], ["1960:03:02", -0.5, 0]]), None, None))
    assert ads.fetch_ads_vintages(tmp_path, today="2026-12-08") == [pd.Timestamp("2008-12-18")]
    day2 = pd.read_parquet(tmp_path / "raw/ads_vintages/ADS_Index/2026-12-08.parquet")
    assert day2["vintage"].unique().tolist() == [pd.Timestamp("2008-12-18")]


def test_changed_latest_without_new_zip_vintage_is_a_warning(tmp_path, fake_get, capsys):
    fake_get.add(manifest.ADS_ALL_VINTAGES_URL, Fetched(200, _ads_zip(H, ROWS), None, None),
                 Fetched(200, _ads_zip(H, ROWS), None, None))
    ads.fetch_ads_vintages(tmp_path, today="2026-12-07")
    fake_get.add(manifest.ADS_LATEST_URL, Fetched(200, _latest([["1960:03:01", 9.9, 0]]), None, None))
    assert ads.fetch_ads_vintages(tmp_path, today="2026-12-08") == []
    assert "zip에 새 빈티지가 없다" in capsys.readouterr().out


def test_clean_merges_raw_files_and_flags_conflicts(lake_env):
    write_raw_snapshot(lake_env, "ads_vintages", "ADS_Index", long_rows([("2008-12-05", "1960-03-01", -0.58)]), "2026-12-07")
    write_raw_snapshot(lake_env, "ads_vintages", "ADS_Index", long_rows([("2008-12-11", "1960-03-01", -0.57)]), "2026-12-08")
    store_ads.build_clean_ads_vintages(lake_env)
    assert api.load_file_asof("ads", "2008-12-10")["ADS_Index"].tolist() == [-0.58]
    assert api.load_file_asof("ads", "2008-12-11")["ADS_Index"].tolist() == [-0.57]
    assert set(api.load_file_vintages("ads")["series"]) == {"ADS_Index"}
    write_raw_snapshot(lake_env, "ads_vintages", "ADS_Index", long_rows([("2008-12-11", "1960-03-01", 0.0)]), "2026-12-09")
    with pytest.raises(ValueError):
        store_ads.build_clean_ads_vintages(lake_env)
```

  - `long_rows([(vintage, date, value)])`는 `[vintage, date, value]` 표를 만드는 도우미다.

- [ ] **Step 2: 실패 확인**
  - Run: `uv run pytest tests/test_ads_vintages.py -q`
  - Expected: FAIL (`ModuleNotFoundError: qdata.ingest.ads`)

- [ ] **Step 3: `ingest/ads.py`·`store/ads.py`를 알고리즘과 순서대로 만든다**
  - openpyxl은 `parse_ads_latest` 안에서만 쓴다(`pd.read_excel(engine="openpyxl")`). zip 파서는 stdlib만 쓴다.

- [ ] **Step 4: 통과 확인**
  - Run: `uv run pytest tests/test_ads_vintages.py tests/test_api_public_files.py tests/test_public_files_ingest.py tests/test_public_files_manifest.py -q`
  - Expected: PASS

- [ ] **Step 5: 커밋**

```bash
git add src/qdata/ingest/ads.py src/qdata/store/ads.py src/qdata/store/__init__.py tests/test_ads_vintages.py
git commit -m "feat(ads): ADS 빈티지 흐름 파싱과 매일 최신 파일 비교 — 새 빈티지만 raw에"
```

### Task 7: CLI + 아침 회차 단계 + hydrate + ADR-0040 + 문서

**Files:**
- Modify: `src/qdata/cli.py` (`files` 그룹)
- Modify: `scripts/server/run_pipeline.sh` (`# 4c-alfred)` 블록 뒤, `# 4c-fwd)` 앞)
- Modify: `scripts/hydrate.sh` (빌더 목록)
- Modify: `tests/test_pipeline_alfred.py` (구간 끝 표지)
- Create: `tests/test_cli_files.py`, `tests/test_pipeline_files.py`
- Create: `docs/adr/0040-public-files-and-ads-vintages.md`
- Modify: `CLAUDE.md`, `README.md`

**Interfaces:**
- Consumes:
  - `fetch_public_files`(Task 4), `build_clean_public_files`(Task 5)
  - `fetch_ads_vintages`·`build_clean_ads_vintages`(Task 6)
  - `_local_root()`
- Produces:
  - `qdata files update [--key KEY]...`
    - 키마다 `{key}: {status}`를 출력한다. 그 뒤 항상 `build_clean_public_files(root, progress=click.echo)`를 돈다.
    - 종료 코드: 모두 `new`·`unchanged`면 0, 실패한 키가 있으면 3, 예외면 1.
    - 없는 `--key`는 `click.BadParameter`(종료 코드 2)다.
  - `qdata files ads`
    - 새 빈티지 수와 범위를 출력한다.
    - clean은 셋 중 하나일 때만 다시 만든다:
      - 새 빈티지가 있다.
      - clean이 없다.
      - clean의 마지막 빈티지가 raw의 마지막 빈티지와 다르다. clean 쪽은 parquet 메타데이터(마지막 행 그룹의 `vintage` 통계)로 읽는다. 다른 호스트가 raw를 올린 경우를 잡는다.
    - 예외는 종료 코드 1이다.
  - `qdata files rebuild`: 네트워크 없이 두 빌더를 돈다. ADS raw가 없으면 그 빌더만 건너뛰고 알린다.
  - 아침 회차 로그 줄:
    - 공개 파일: `Public files priority publish complete` / `[warn] 기관 공개 파일 일부 실패 — 받은 파일은 발행` / `[warn] 기관 공개 파일 수집·발행 실패`
    - ADS: `ADS vintages publish complete` / `[warn] ADS 빈티지 수집·발행 실패`

단계 본문은 테스트가 고정하므로 그대로 쓴다:

```bash
  # 4c-files) 기관 공개 파일·Ken French·ADS 빈티지 (ADR-0040) — 아침 us_morning 회차, ALFRED 뒤.
  # 공개 파일은 내용이 바뀐 날만 raw에 남는다. 일부 파일만 실패하면(종료 코드 3) 받은 것은 발행하고 경고한다.
  # ADS는 최신 파일(786KB)을 저장된 마지막 빈티지와 비교해 다를 때만 전체 zip(172MB)을 받는다.
  # 첫 ADS 회차는 빈티지 1,585개를 모두 읽는다. 상한에 걸리면 raw를 쓰지 않으므로 다음 회차가 처음부터 다시 한다.
  if [ "$PIPELINE_MODE" = "us_morning" ]; then
    FILES_RC=1
    if aws s3 sync $BUCKET/qdata-raw/raw/public_files /data/lake/raw/public_files --only-show-errors; then
      timeout 10m uv run qdata files update
      FILES_RC=$?
    fi
    if { [ "$FILES_RC" -eq 0 ] || [ "$FILES_RC" -eq 3 ]; } \
      && uv run qdata sync --raw --source public_files \
      && uv run qdata sync --only file_series --only file_vintages --only ken_french; then
      if [ "$FILES_RC" -eq 0 ]; then
        echo "Public files priority publish complete"
      else
        echo "[warn] 기관 공개 파일 일부 실패 — 받은 파일은 발행"
        OK=0
      fi
    else
      echo "[warn] 기관 공개 파일 수집·발행 실패"
      OK=0
    fi
    if aws s3 sync $BUCKET/qdata-raw/raw/ads_vintages /data/lake/raw/ads_vintages --only-show-errors \
      && timeout 20m uv run qdata files ads \
      && uv run qdata sync --raw --source ads_vintages \
      && uv run qdata sync --only ads_vintages; then
      echo "ADS vintages publish complete"
    else
      echo "[warn] ADS 빈티지 수집·발행 실패"
      OK=0
    fi
  fi
```

- 저녁 full 회차의 `qdata sync --raw`와 bulk clean sync가 같은 파일을 한 번 더 올린다. 아침 사슬이 끊긴 날도 저녁에는 발행된다.

- [ ] **Step 1: 실패하는 테스트**
  - `tests/test_cli_files.py`: `CliRunner`를 쓰고, `fetch_*`·`build_*`를 바꿔 끼운다. `QDATA_LAKE`는 `lake_env`다.

```python
def test_update_exit_codes_and_always_rebuilds(lake_env, monkeypatch):
    built = []
    monkeypatch.setattr(cli_files, "build_clean_public_files", lambda root, progress: built.append(1) or {})
    monkeypatch.setattr(cli_files, "fetch_public_files", lambda root, keys: {"ebp": "new", "ofr_fsi": "unchanged"})
    assert CliRunner().invoke(main, ["files", "update"]).exit_code == 0
    monkeypatch.setattr(cli_files, "fetch_public_files", lambda root, keys: {"ebp": "failed:HttpError", "ofr_fsi": "new"})
    r = CliRunner().invoke(main, ["files", "update"])
    assert r.exit_code == 3 and "ebp: failed:HttpError" in r.output and len(built) == 2


def test_update_rejects_unknown_key(lake_env):
    assert CliRunner().invoke(main, ["files", "update", "--key", "nope"]).exit_code == 2


def test_ads_rebuilds_only_when_needed(lake_env, monkeypatch):
    built = []
    monkeypatch.setattr(cli_files, "build_clean_ads_vintages", lambda root: built.append(1))
    monkeypatch.setattr(cli_files, "fetch_ads_vintages", lambda root: [])
    monkeypatch.setattr(cli_files, "_ads_clean_is_current", lambda root: True)
    assert CliRunner().invoke(main, ["files", "ads"]).exit_code == 0 and built == []
    monkeypatch.setattr(cli_files, "_ads_clean_is_current", lambda root: False)
    assert CliRunner().invoke(main, ["files", "ads"]).exit_code == 0 and built == [1]
```

  - `cli_files`는 `files` 그룹을 둔 모듈이다(`cli.py`에 두므로 `qdata.cli`). CLI는 `fetch_public_files(root, keys)`·`build_clean_public_files(root, progress=…)`·`fetch_ads_vintages(root)`처럼 부른다. `_ads_clean_is_current(root) -> bool`은 "clean이 있고 마지막 빈티지가 raw와 같다"를 판정한다.
  - `tests/test_pipeline_files.py`: 하네스는 `tests/test_pipeline_alfred.py`(P0b-1)와 같은 셸 함수(`aws`·`uv`·`timeout`)를 쓴다.
    - `run_stage(tmp_path, mode, fail_at="", partial_at="") -> (calls, stdout, ok)`. `ok`는 구간 끝의 `echo "OK=$OK"`에서 읽는다.
    - `uv` 함수는 명령에 `$FAIL_AT`이 들어 있으면 1을, `$PARTIAL_AT`이 들어 있으면 3을 돌려준다.
    - 구간은 `body.split("  # 4c-files)", 1)[1].split("  # 4c-fwd)", 1)[0]`이다.

```python
FILES = [
    "aws s3 sync s3://test/qdata-raw/raw/public_files /data/lake/raw/public_files --only-show-errors",
    "timeout 10m", "run qdata files update",
    "run qdata sync --raw --source public_files",
    "run qdata sync --only file_series --only file_vintages --only ken_french",
]
ADS = [
    "aws s3 sync s3://test/qdata-raw/raw/ads_vintages /data/lake/raw/ads_vintages --only-show-errors",
    "timeout 20m", "run qdata files ads",
    "run qdata sync --raw --source ads_vintages",
    "run qdata sync --only ads_vintages",
]


def test_both_blocks_publish_in_order(tmp_path):
    calls, out, ok = run_stage(tmp_path, mode="us_morning")
    assert calls == FILES + ADS and ok == 1
    assert "Public files priority publish complete" in out and "ADS vintages publish complete" in out


def test_partial_file_failure_still_publishes_and_warns(tmp_path):
    calls, out, ok = run_stage(tmp_path, mode="us_morning", partial_at="files update")
    assert calls == FILES + ADS and ok == 0
    assert "일부 실패 — 받은 파일은 발행" in out


def test_files_failure_does_not_stop_ads(tmp_path):
    calls, out, ok = run_stage(tmp_path, mode="us_morning", fail_at="files update")
    assert calls == FILES[:3] + ADS and ok == 0


def test_ads_failure_stops_its_own_chain(tmp_path):
    calls, out, ok = run_stage(tmp_path, mode="us_morning", fail_at="files ads")
    assert calls == FILES + ADS[:3] and ok == 0


def test_stage_runs_only_in_the_morning(tmp_path):
    assert run_stage(tmp_path, mode="full")[0] == []


def test_stage_sits_after_alfred_and_before_forward_records():
    body = SCRIPT.read_text()
    assert (body.index("ALFRED priority publish complete")
            < body.index("  # 4c-files)") < body.index("  # 4c-fwd)"))
    assert "qdata sync --exclude ecos --exclude fred $WEEKLY_EXCLUDE" in body
```

- [ ] **Step 2: 실패 확인**
  - Run: `uv run pytest tests/test_cli_files.py tests/test_pipeline_files.py -q`
  - Expected: FAIL (`No such command 'files'`, `ValueError: substring not found`)

- [ ] **Step 3: CLI 그룹과 단계를 넣는다**
  - `tests/test_pipeline_alfred.py`의 구간 끝 표지를 `"  # 4c-fwd)"`에서 `"  # 4c-files)"`로 바꾼다. ALFRED 구간에 새 블록이 섞이지 않게 하려는 것이다.
  - `hydrate.sh`는 import 목록과 `for fn in (...)` 튜플 두 곳에 `build_clean_public_files`·`build_clean_ads_vintages`를 더한다.

- [ ] **Step 4: 통과 확인 (파이프라인 계약 전체)**
  - Run: `uv run pytest tests/test_cli_files.py tests/test_pipeline_files.py tests/test_pipeline_alfred.py tests/test_pipeline_contract.py tests/test_fred_priority.py tests/test_pipeline_ecos.py tests/test_pipeline_us_failure.py tests/test_pipeline_forward.py tests/test_pipeline_ipo_stage.py tests/test_pipeline_forward_etp.py tests/test_pipeline_krx_catchup.py -q`
  - Expected: PASS

- [ ] **Step 5: ADR-0040** — `docs/adr/0040-public-files-and-ads-vintages.md`
  - 머리: 제목 `# ADR-0040: 기관 공개 파일·Ken French·ADS 빈티지`, `- 날짜: <실행일>`, `- 상태: 채택`. 맥락·결정·결과 절을 둔다.
  - 맥락: 국면 모델 랩 P1b·P2의 카탈로그 행(Spec 목록)이 이 파일들을 입력으로 쓴다. FRED에 없거나, FRED 판에는 빈티지가 없는 자료다.
  - 결정
    - D1 이름과 범위
      - `fed_files`를 `public_files`로 바꾼다(OFR·Piger·Dartmouth는 Fed가 아니다).
      - 미국 업종 ETF는 뺀다. 입력으로 쓰는 모델이 없고, 필요해지면 `qdata add`로 넣는다.
    - D2 raw는 원본 바이트다.
      - 한 행 parquet이고, 바뀐 날만 쓴다. 파서를 고치면 raw만으로 clean을 다시 만든다.
      - 오늘 파일이 있으면 요청하지 않는다. `publish_raw`가 같은 키를 다시 올리지 않기 때문이다.
    - D3 바뀜 판정은 세 단계다: 조건부 GET → 바이트 sha256 → 표 해시. 다시 생성된 xlsx(CFNAI·SF Fed)를 새 판으로 치지 않는다.
      - 파싱 실패 바이트는 남기고, 그 키를 고칠 때까지 매 회차 실패로 보고한다.
      - 파싱 실패 다음 회차는 조건부 헤더 없이 받는다. 파서를 고친 날 같은 바이트로 새 스냅샷을 쓰게 하려는 것이다.
    - D4 robots와 예의
      - robots는 RFC 9309 `RobotsRules`로 판정한다(`urllib.robotparser`는 와일드카드를 글자로 읽는다). robots.txt가 4xx면 허용, 5xx면 그 호스트를 실패로 둔다.
      - User-Agent는 연락처 없는 `qdata/0.3`, 요청 간격은 1초다.
    - D5 clean 셋과 종류별 as-of(Global Constraints 규칙 표)
      - MCT 시트는 자료월이지 발표일이 아니라서 as-of를 거부한다.
      - SPF 1990Q2 전 설문과 발표일 행이 없는 CFNAI 자료월은 NaT다.
      - Piger 열 머리 오타는 고정표로 고치고, 다른 역순은 오류다.
    - D6 ADS
      - 매일 최신 파일을 저장된 마지막 빈티지와 비교한다. 2026-12-07 확인으로 두 값은 24,381일 모두 같았다. 다를 때만 zip을 흐름 파싱한다.
      - raw에는 새 빈티지만 쓴다. clean은 zstd·100만 행 그룹이다(180MB, 빈티지 하나 0.01초).
    - D7 운영
      - us_morning `# 4c-files)`에 둔다. 상한은 공개 파일 10분, ADS 20분이다.
      - 종료 코드 3이면 받은 것은 발행한다.
      - P0b-1의 첫 아침이 끝난 뒤 병합한다. 저녁 bulk sync 문자열은 그대로다.
    - D8 미룬 것
      - `series` 종류(EBP·OFR)의 다운로드 스냅샷 기준 as-of는 미룬다. raw에 스냅샷이 남으므로 나중에 더할 수 있다.
      - OFR이 과거 값을 고치는지는 확인하지 못했다. 2026-12-04~06에 두 번 받은 파일이 같은 판이었다.
  - 결과: Task 8 실측(공개 파일 회차 시간, ADS 첫 백필 시간·최대 RSS, raw·clean 크기)을 적는다.

- [ ] **Step 6: CLAUDE.md·README**
  - CLAUDE.md
    - 탐색표: `ingest/public_files.py`, `ingest/ads.py`, `store/file_parsers.py`, `store/file_vintage_parsers.py`, `store/public_files.py`, `store/ads.py`
    - Common Commands: `qdata files update|ads|rebuild`
    - 수집·발행 규칙: us_morning `4c-files`
  - README
    - §2 CLI
    - §3 API(함수 넷과 종류 표)
    - §4 레이아웃: `raw/public_files/{key}/{asof}.parquet`, `raw/ads_vintages/ADS_Index/{asof}.parquet`, clean 넷

- [ ] **Step 7: 커밋**

```bash
git add src/qdata/cli.py scripts/server/run_pipeline.sh scripts/hydrate.sh tests/test_cli_files.py tests/test_pipeline_files.py tests/test_pipeline_alfred.py docs/adr/0040-public-files-and-ads-vintages.md CLAUDE.md README.md
git commit -m "feat(pipeline): 아침 회차에 기관 공개 파일·ADS 단계 — ADR-0040"
```

### Task 8: 실제 파일 확인 + 로컬 측정 + PR + 병합 뒤 확인

**Files:**
- Create: `tests/test_public_files_live.py`

**Interfaces:**
- Produces: PR 본문의 측정값. ADR-0040 결과 절에도 같은 값을 적는다. P1b·P2 계획이 이 커버리지를 전제로 한다.

- [ ] **Step 1: 네트워크 테스트** — 키마다 실제 파일을 받아 파싱하고, Global Constraints 사실 표의 값 하나 이상을 확인한다.

```python
pytestmark = pytest.mark.network

FACTS = {
    "ebp": lambda d: d["date"].min() == pd.Timestamp("1973-01-01"),
    "nyfed_probit": lambda d: "Rec_prob" in set(d["series"]) and d["date"].max() >= pd.Timestamp("2027-10-01"),
    "nyfed_mct": lambda d: d["vintage"].min() == pd.Timestamp("2023-05-01") and d["vintage"].nunique() >= 41,
    "ofr_fsi": lambda d: d["date"].min() == pd.Timestamp("2000-01-03"),
    "piger_rt": lambda d: d["vintage"].min() == pd.Timestamp("2006-08-01") and d["vintage"].nunique() >= 242,
    "spf_inflation": lambda d: {"INFPGDP1YR", "INFCPI1YR", "INFCPI10YR"} <= set(d["series"]),
    "spf_median_level": lambda d: {"CPI1", "RGDP6"} <= set(d["series"]) and d["date"].min() == pd.Timestamp("1968-10-01"),
    "spf_release_dates": lambda d: dict(zip(d["date"], d["release"]))[pd.Timestamp("1990-04-01")] == pd.Timestamp("1990-08-31"),
    "cfnai_rt_1": lambda d: d["vintage"].min() == pd.Timestamp("2001-03-05") and "DIFF" not in set(d["series"]),
    "cfnai_rt_2": lambda d: d["vintage"].min() == pd.Timestamp("2012-02-21"),
    "cfnai_rt_3": lambda d: d["vintage"].min() == pd.Timestamp("2019-01-28") and d["vintage"].isna().any(),
    "sffed_pce": lambda d: d["date"].max() >= pd.Timestamp("2026-10-01"),
    "ff_factors_m": lambda d: set(d["series"]) == {"Mkt-RF", "SMB", "HML", "RF"} and d["date"].min() == pd.Timestamp("1926-07-01"),
    "ff_factors_d": lambda d: d["date"].min() == pd.Timestamp("1926-07-01"),
    "ff_mom_m": lambda d: set(d["series"]) == {"Mom"},
    "ff_mom_d": lambda d: set(d["series"]) == {"Mom"},
    "ff_ind10_vw_d": lambda d: d["series"].nunique() == 10,
    "ff_ind49_vw_d": lambda d: d["series"].nunique() == 49,
}


def test_facts_cover_every_key():
    assert set(FACTS) == set(manifest.PUBLIC_FILES)


@pytest.mark.parametrize("key", sorted(FACTS))
def test_live_file_parses_and_matches_facts(key):
    url = manifest.PUBLIC_FILES[key]
    assert public_files.RobotsCheck().allowed(url)
    df = file_parsers.PARSERS[key](_http.get_conditional(url).content)
    assert len(df) > 0 and FACTS[key](df)


def test_live_ads_latest():
    df = ads.parse_ads_latest(_http.get_conditional(manifest.ADS_LATEST_URL).content)
    assert df["date"].min() == pd.Timestamp("1960-03-01") and len(df) >= 24_381
```

  - Run: `uv run pytest tests/test_public_files_live.py -m network -q`
  - Expected: PASS. 실패하면 파서를 고친다. 사실이 바뀐 것이면 Global Constraints 표와 이 테스트를 같이 고친다.

- [ ] **Step 2: 로컬 임시 레이크 측정** (맥, 부하가 낮을 때. `uptime`의 load average를 같이 적는다)

```bash
TMP=$(mktemp -d)
uptime
QDATA_LAKE=$TMP /usr/bin/time -l uv run qdata files update 2>&1 | tail -30
QDATA_LAKE=$TMP uv run qdata files update | tail -20          # 같은 날 두 번째
QDATA_LAKE=$TMP /usr/bin/time -l uv run qdata files ads 2>&1 | tail -10
QDATA_LAKE=$TMP uv run qdata files ads | tail -3              # 같은 날 두 번째
QDATA_LAKE=$TMP uv run python -c "
from qdata import api
c = api.coverage()
print(c[c.source.isin(['file_series', 'file_vintages', 'ads_vintages', 'ken_french'])])"
du -sh $TMP/raw/public_files $TMP/raw/ads_vintages $TMP/clean/file_*.parquet $TMP/clean/ken_french.parquet $TMP/clean/ads_vintages.parquet
```

  - Expected
    - 첫 `files update`: 18개 모두 `new`, 종료 코드 0. 두 번째: 모두 `unchanged`, 요청이 없어 몇 초 안에 끝난다.
    - 첫 `files ads`: 빈티지 1,585개 이상. 두 번째는 새 빈티지 0개이고 요청이 없다.
    - 커버리지
      - `file_series`: `ebp` first 1973-01-01, `ofr_fsi` 2000-01-03.
      - `file_vintages`: `piger_rt` first 2006-08-01, `cfnai_rt` 2001-03-05.
      - `ads_vintages`: `ADS_Index` first 2008-12-05.
      - `ken_french`: `factors_m` first 1926-07-01.
  - 기록: `files update`와 `files ads`의 `real` 초, 최대 RSS, raw·clean 크기. PR 본문과 ADR-0040 결과 절에 적는다.
  - 판단
    - 맥 ADS `real`이 600초를 넘으면 EC2에서 20분 상한에 걸릴 수 있다. 병합 전에 사용자에게 Step 7의 맥 백필 경로를 먼저 제안한다.
    - ADS 최대 RSS가 2GB를 넘으면 EC2 인스턴스 유형을 읽기 전용으로 확인해 PR에 같이 적는다: `aws ec2 describe-instances --filters Name=tag:Name,Values=qdata-collector --query 'Reservations[].Instances[].InstanceType'`.

- [ ] **Step 3: 전체 검증**
  - Run: `make test && make lint`
  - Expected: PASS, ruff 경고 없음

- [ ] **Step 4: 커밋**

```bash
git add tests/test_public_files_live.py docs/adr/0040-public-files-and-ads-vintages.md
git commit -m "test(files): 실제 기관 파일 18개와 ADS 최신 파일 확인 — 측정값 기록"
```

- [ ] **Step 5: PR 생성** (사용자가 push·PR을 요청했을 때만)
  - 제목: `feat: 국면 모델 랩 P0b-2 — 기관 공개 파일 · Ken French · ADS 빈티지 (ADR-0040)`
  - 본문
    - 요청 문서와 ADR 링크
    - Global Constraints의 데이터셋 표와 Ken French 표
    - Step 2 측정값
    - 병합 조건: P0b-1의 첫 아침 로그에 `ALFRED priority publish complete`가 찍힌 뒤에 병합한다.

- [ ] **Step 6: 병합 뒤 첫 평일 아침 회차 확인** (읽기 전용)

```bash
aws s3 ls s3://insight-invest-datalake/qdata-raw/logs/ | tail -3
QDATA_LAKE=s3://insight-invest-datalake/qdata uv run python -c "
from qdata import api
c = api.coverage()
print(c[c.source.isin(['file_series', 'file_vintages', 'ads_vintages', 'ken_french'])])
print(api.load_file_asof('cfnai_rt', '2020-05-31', series=['CFNAI']).loc['2020-03-01'])"
```

  - 로그에서 볼 것
    - `Public files priority publish complete`
    - `ADS vintages publish complete`
    - `pipeline done ... mode=us_morning OK=1`
    - 단계 앞뒤 시각으로 잰 ADS 첫 백필 시간
  - 커버리지는 Step 2와 같아야 한다.
  - as-of 확인값은 2020-05-31에 알려져 있던 2020년 3월 CFNAI다.
    - 그날의 마지막 빈티지는 자료월 2020-04 발표본이다(발표는 다음 달 셋째·넷째 주).
    - 그래서 실시간 3번 파일 `cfnai_realtime` 시트 `CF42020` 열의 2020-03 행 값과 같아야 한다.

- [ ] **Step 7: ADS 첫 백필 대안** (첫 아침 로그가 `[warn] ADS 빈티지 수집·발행 실패`이고 원인이 20분 상한일 때만)
  - S3에 쓰는 일이라 사용자 승인을 먼저 받는다.
  - 승인 뒤 맥에서 실행한다.

```bash
aws s3 sync s3://insight-invest-datalake/qdata-raw/raw/ads_vintages ~/Quant/data-lake/raw/ads_vintages --only-show-errors
uv run qdata files ads
uv run qdata sync --raw --source ads_vintages
```

  - clean은 맥에서 올리지 않는다. 다음 EC2 아침이 raw를 받아 같은 빈티지임을 확인하고(`_ads_clean_is_current`가 False) clean을 만들어 올린다.
  - 그 아침 로그에서 `ADS vintages publish complete`를 본다.
