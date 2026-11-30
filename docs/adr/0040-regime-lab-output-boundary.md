# ADR-0040: 국면 모델 랩 산출물은 앱 안에만 둔다

- 날짜: 2026-11-30
- 상태: 채택
- 설계: `docs/superpowers/specs/2026-11-27-regime-model-lab-design.md` §2 비목표

## 맥락

Analyst 브리핑 본문은 유튜브 영상·외부 뉴스레터·매매 신호의 원천이다(메모 `analyst-brief-public-paths`). 국면 모델 랩의
판정과 성적이 그 경로로 흘러가면 검증 중인 모델 출력이 확인 없이 외부에 공개되거나 매매 신호처럼 쓰인다. 설계 §2도
브리핑·뉴스레터·영상 등 외부 경로로의 반출과 매매 신호를 비목표로 둔다.

## 결정

1. `app/regimes/` 산출물과 `module.regimes`는 Insight-Invest API·화면만 읽는다.
2. `scripts/send_briefing.py`, ai-company 보드·브리핑, 뉴스레터, 매매 신호, 외부 공개 경로로 내보내지 않는다.
3. 기존 `send_briefing._section_macro`의 `current_phase()`·`risk_gauge()` 사용은 그대로 둔다. 이 ADR은 랩 산출물에만
   적용한다.

## 결과

- 새 입력이나 소비자를 랩 산출물에 연결하려면 공개 노출 여부부터 검토하고 이 ADR을 개정한다.
- 랩의 단순 규칙(E4)은 모델 성적을 재는 측정 도구이며 신호가 아니다.
