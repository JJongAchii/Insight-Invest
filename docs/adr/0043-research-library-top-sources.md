# ADR-0043: 연구 서재는 최상위 기관 연구와 참고 논문만 두 칸으로 받는다

- 날짜: 2026-12-05
- 상태: 채택

## 맥락

연구 서재(`/research/library`)는 6시간마다 공개 발행 목록을 읽어 새 원문을 알린다. 학술지·워킹페이퍼 목록이 넓은 제목
규칙으로 들어오면서 기업재무·가계·거시 정책 논문이 섞였고, JPMorgan·BlackRock 같은 기관이 직접 낸 연구와 같은 칸에서
같은 알림을 보냈다. 반대로 Morgan Stanley Counterpoint, State Street Associates, GSAM QIS, Bridgewater AIA Labs 같은
최상위 기관의 연구 목록은 빠져 있었다. 소유자 결정: 최상위 기관이나 최상위 자료만 다루고, 학술지는 별도 칸에 둔다.

## 결정

1. 소스는 두 칸이다.
   - `institution`(기관 연구): 최상위 은행·운용사·퀀트 운용사·연구소가 직접 낸 기명 연구, 장기 자본시장 가정. 새 발행만
     푸시한다.
   - `reference`(참고 논문): 최상위 금융 학술지(RFS·JF·JFE·JFEC·JFQA·RAPS·Management Science 재무 분과·FAJ)와 공식
     워킹페이퍼(NBER 자산가격, Fed in Print JEL G1x, BIS, ECB). 투자 연구만 두며 푸시하지 않는다.
2. 참고 칸은 제목 규칙과 OpenAlex 주제 분류로 투자 연구만 보인다. 규칙은 저장된 항목에도 적용해, 지금 규칙에 맞지 않는
   항목은 지우지 않고 숨긴다. 숨긴 항목은 분석하지 않는다.
3. 모든 요청은 `research_library_web`을 거친다: robots.txt(RFC 9309, 토큰 `researchradar`)를 먼저 확인하고, 호스트마다
   한 번에 하나씩 최소 1초 또는 Crawl-delay 간격으로 보내며, 실행 예산(200초)을 넘는 요청은 다음 실행으로 미룬다.
   robots 차단·403·429·챌린지는 우회하지 않는다. 요청 헤더와 다르게 gzip으로 오는 응답은 받아서 푼다.
4. 목록 주소가 바뀐 소스는 첫 실행처럼 기준선을 다시 잡는다. 지금 보이는 항목은 본 것으로 두고 최근 2건만 조용히
   가져오므로 과거 목록이 새 글로 쏟아지지 않는다.
5. PDF가 없는 웹 연구 글은 발행처 페이지 본문으로 AI 노트를 만든다(`page_text`).
6. 한 발행처가 응답을 늦춰도 실행은 예산(200초+30초) 안에 상태를 저장한다. 늦은 소스는 `응답 지연`으로 남기고 다음
   실행에 다시 읽는다.
7. 한 번에 25건 넘게 처음 보는 항목이 생기면 목록이 개편된 것으로 보고 기준선을 다시 잡는다. 날짜가 없거나 기준선
   이전 날짜인 새 항목은 서재에만 두고 알리지 않는다. 상세 확인이 하루(4회) 연속 실패한 항목은 포기해 소스 전체가 오류로
   남지 않게 한다.
8. 이 변경 전에 저장된 상태에는 목록 주소가 없다. 이번에 목록이 바뀐 소스(`RELISTED_BEFORE_RECORDING`)만 한 번 기준선을
   다시 잡고, 나머지는 주소만 기록해 새 글 알림을 그대로 보낸다.
9. Deutsche Bank Research 보고서 주소는 PDF 뷰어로 넘어간다. 읽을 때 뷰어 페이지가 알려주는 같은 보고서의 내려받기
   주소로 PDF를 받고, 노트에는 보고서의 고정 주소를 남긴다(내려받기 주소는 잠시만 유효하다).
10. 발행처가 본문을 보여주지 않는 논문(로그인이 필요한 학술지에 실린 Research Affiliates 논문, 초록 없는 학술지 메타데이터)은
    OpenAlex가 색인한 초록을 쓴다. 제목이 같고 저자 성이 하나 이상 겹칠 때만 쓰며, 화면에는 `학술 색인 초록`으로 따로 표시한다.
11. 원문을 못 읽어 `source_unavailable`로 끝난 항목은 읽기 로직 버전(`research_library_text.VERSION`)이 오르면 한 번 더 시도한다.

## 결과

- 소스 정의는 그룹 모듈(`research_library_quant`·`_banks`·`_managers`·`_reference`)에 있고 `research_library_sources`가
  합친다. 새 소스는 목록 파싱·필터·상세 확인 테스트와 실제 요청 확인을 함께 둔다.
- 넣지 않은 곳: MSCI(목록 챌린지, PDF robots 차단), S&P DJI·Bloomberg Indices·Dimensional·Northern Trust·Nuveen·
  Morgan Stanley IM·BNP Paribas·Nomura·Bloomberg AI 연구 페이지(기술적 차단), IMF·BIS Quarterly Review·Liberty Street(투자 연구 비중 낮음),
  Journal of Portfolio Management(로그인), JFE의 Elsevier RSS(robots 차단 → Crossref로 대체).
- JPMorganChase AI 연구 서지(.bib)는 2025년 7월 이후 갱신이 없다. 더 새로운 공개 목록은 찾지 못했다.
