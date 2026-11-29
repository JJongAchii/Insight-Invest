# ADR-0038: 기관 리서치 '자료' 화면 (1단계 1-A)

- 날짜: 2026-11-30
- 상태: 구현 중, 운영 반영 전
- 설계: `docs/superpowers/specs/2026-11-27-institutional-research-intake-design.md`(§7.3 ⑤자료, §8.6~8.9, §10 1단계)
- 원천: quant-data ADR-0037 기관 정기물 스냅샷 수집기(운영 중, 2026-11-27)
- 요청: "기관 자료는 별도로 탭 하나 만들어서 제대로 한번 만들어 보고 싶어. 내용 구성이며 UI/UX며 디자인이며 전반적으로
  모두", "응 진행해"

## 문제

quant-data 수집기가 미국 금융사 정기물 원본을 `institutions/raw/`에, 문서 레코드를 `institutions/docs/{doc_id}.json`에
쌓고 있다. 하지만 Insight에서 볼 곳이 없다. research-radar와 섞지 않고, 모델 없이도 원문을 찾고 열고 읽을 수 있는 첫
화면이 필요하다.

## 결정

1. **폴러가 투영을 만든다.** 새 Lambda `insight-invest-institutions-poller`(같은 이미지, `app.institutions_poller.handler`,
   `cron(8/10 * * * ? *)`)가 하는 일:
   - `institutions/docs/`를 ETag로 증분 반영해 `app/institutions/documents.json`과 `status.json`(출처 health 요약)을 쓴다.
   - 바뀐 것이 없으면 쓰지 않는다. 레코드 형식이 틀리면 실행을 실패로 끝낸다(빈 성공 금지).
2. **본문 추출은 Insight 폴러가 한다(설계 §8.6과 다름).** 새 판의 원본에서 pypdf 6.18.0으로 쪽별 본문을 뽑아
   `app/institutions/text/{sha256}.json`에 둔다. 이렇게 정한 근거:
   - Wells Fargo PDF 4종이 AES 암호화(빈 암호)라 `cryptography`가 필요하다.
   - quant-data Lambda는 순수 파이썬 의존성만 넣는다.
   - 이 이미지에는 둘 다 있다.
   - PDF 앞뒤의 업로드 봉투는 `%PDF-`부터 마지막 `%%EOF`까지 잘라 낸다.
   - 시간 예산(200초)을 넘기면 남은 추출은 다음 실행으로 넘기고, 그동안은 `pending`으로 보인다.
3. **제목.** 목록 첫 줄에는 PDF 메타데이터의 발행처 제목을 쓴다. 도구·서식 이름("Microsoft PowerPoint - …pptx",
   "Notebook")이나 회사 이름뿐인 값은 버리고 시리즈 제목을 쓴다. 모델이 만든 제목은 없다.
4. **API.** `/institutions/status`, `/institutions/docs`(거르기·제목 검색·50건씩), `/institutions/docs/{doc_id}`,
   `…/archive`(수집본 서명 링크), `…/text`(10쪽 묶음), `PUT …/read`, `PUT …/saved`.
   - 인증은 기존 전역 미들웨어가 맡는다.
   - 수집본은 API 역할로 서명한 300초짜리 S3 링크(JSON으로 반환)다. 파일 바이트는 API·프록시를 지나지 않는다.
5. **상태.** 읽음·보관은 `app/institutions_read_state.parquet` 하나에 둔다. 폴러의 쓰기 접두사(`app/institutions/*`) 밖이라
   API 쓰기 권한을 객체 하나로 좁힐 수 있다.
6. **이름.** 사용자 표시 '보관'은 research 탭과 같은 뜻이다. 수집 당시 파일을 여는 버튼은 '수집본'이다(설계의 '보관본'은
   같은 화면의 '보관'과 헷갈린다). 덮어쓰기 주소(fixed snapshot)의 지난 호는 원문 주소가 지금 더 새 호를 보여 주므로
   수집본을 기본으로 안내한다.
7. **범위.** 1-A는 '자료'만 연다. '한눈에·주제·기관·전망'은 막대에 '준비 중'으로만 보인다. 검색은 제목·시리즈·기관과
   기관 한글 별칭이고, 본문 검색은 2단계다. CSV·JSON 같은 데이터 파일은 목록 기본값에서 빼고 '데이터 파일 포함'으로 본다.
8. **권한.**
   - 폴러 역할: `institutions/docs/*`·`raw/*`·`health/*`와 `app/institutions/*`를 읽고, `app/institutions/*`에만 쓴다. 삭제는 없다.
   - API 역할: `institutions/raw/*` 읽기(서명용)와 상태 파일 쓰기만 더한다.

## 결과

- 새 상시 자원은 없다(ADR-0016). Lambda 하나와 스케줄 하나가 는다.
- research-radar의 파일·상태·라우터·폴러는 바뀌지 않는다.
- 2단계(요점·시각 추출)는 이 투영과 본문 파일을 입력으로 쓴다.

## 검증

- `server/tests/test_institutions_*.py`: 본문 추출(봉투·AES·빈 PDF·쪽 상한), 투영 증분·예산·실패 격리, 권한 계약,
  API 거르기·검색·서명 링크·쪽 묶음·상태 왕복.
- `client/tests/institutions.smoke.mjs`: 목록·문서·본문 화면, 390px 폭, 라이트 모드.
