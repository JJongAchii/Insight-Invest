"""가치사슬 — /insight 섹터·테마 탭 '가치사슬' 절의 계산.

스펙: docs/superpowers/specs/2026-12-11-value-chain-design.md §1·§2·§3·§7.
scripts/build_insights.py의 build_value_chain이 분류표와 레이크 두 원천(krx_prices의 수정주가·시가총액·거래대금,
krx_flows의 투자자별 순매수)을 읽어 build_report에 넘기고, 결과는 insight/value_chain.parquet 한 행(report_json)으로
나간다. API는 그 JSON을 그대로 돌려준다. 이 모듈은 분류표 JSON 말고는 아무것도 읽지 않는다.

분류표 (server/data/value_chains/v1.json) — 판정을 마친 결과로 만든다(§1.2). 공시 문장은 옮기지 않고 숫자와 우리 말
요약만 둔다(공개 저장소).

    {
      "classification_version": "v1",
      "basis_period": "2026년 3분기 보고서(1~3분기 누계)",
      "chains": [
        {"key": "semiconductor", "name": "반도체",
         "stages": [{"key": "S1", "name": "설계"}, {"key": "S2", "name": "소재·부품"}, ...]},
        ...
      ],
      "members": [
        {"ticker": "000000", "name": "...", "chain": "semiconductor", "stage": "S6",
         "chain_share_pct": 92.4, "bounds": null,
         "period": "2026년 1~3분기 누계", "rcept_no": "20261114000000",
         "basis": [{"item": "패키징·테스트", "share_pct": 78.0, "chain": "semiconductor", "stage": "S6"},
                   {"item": "공정 소모품", "share_pct": 14.4, "chain": "semiconductor", "stage": "S2"},
                   {"item": "기타", "share_pct": 7.6, "chain": null, "stage": null}],
         "reason": "매출의 78%가 패키징·테스트 서비스입니다."},
        ...
      ],
      "excluded": [
        {"ticker": "000000", "name": "...", "decision": "out", "reason": "...",
         "largest_chain": "battery", "largest_chain_upper_pct": 42.0},
        {"ticker": "000000", "name": "...", "decision": "insufficient", "reason": "..."},
        ...
      ]
    }

- 키: 체인 키는 화면 URL에 쓰는 낱말이고, 단계 키는 체인 안에서 겹치지 않는다(판정 규칙의 단계 코드 S1…·B1…·H1…·D1…를
  쓰면 된다). members의 chain·stage와 basis의 chain·stage는 이 키를 쓴다. basis에서 어느 체인에도 들지 않는 행은 chain과
  stage가 둘 다 null이다. 체인에는 들지만 공시가 단계를 적지 않은 행은 stage만 null이다 — 단계를 정한 종목이면 그 행을
  다른 단계에 모두 더해도 정한 단계가 가장 커야 한다. 화면의 체인·단계 순서는 chains와 stages의 순서다.
- ticker: 6자(숫자·대문자) 문자열. 숫자로 적으면 앞의 0이 사라지므로 문자열만 받는다.
- chain_share_pct: 체인 매출 비중(%) — 50 이상 100 이하(정확히 50도 넣는다, §1.1). 섞인 행 때문에 하한·상한을 따로
  구했으면 bounds에 {"lower", "upper"}로 적고(규칙 v1.1 §6.1: 둘 다 50 이상이어야 넣고 chain_share_pct는 하한이다),
  나눌 필요가 없었으면 null이다. bounds 칸은 빠뜨리지 않는다. 50 ≤ lower ≤ chain_share_pct ≤ upper ≤ 100.
- period는 그 회사 근거 보고서의 기간, rcept_no는 DART 접수번호(14자리), reason은 판정 이유 한두 문장이다.
- excluded: decision은 out(체인 밖) 또는 insufficient(판정 불가). 체인 관련 매출이 있으면 가장 큰 체인과 그 비중의
  상한을 largest_chain·largest_chain_upper_pct에 적는다(둘 다 적거나 둘 다 빼고, 상한은 0~100).
- validate_classification이 어긋난 분류표를 ValueError로 멈춘다: 형식이 틀린 종목코드, 편입·제외 목록 안에서 겹치는
  종목코드, 편입과 제외에 함께 있는 종목코드, 50 미만(또는 100 초과)인 편입 비중, 그 체인에 없는 단계, 모르는 체인,
  빠진 칸.

정의(§2):
- 기준일(as_of) = 넘겨받은 시세의 마지막 거래일이다(벽시계가 아니다). 거래일은 시세에 있는 날짜다.
- 기간 = 1일·1주(5거래일)·1개월(21거래일). 기간 시작일은 기준일에서 그 거래일 수만큼 앞의 거래일이다. 기간 수익률 =
  수정주가(adj_close) 기준일 ÷ 시작일 − 1이고, 두 날 모두 양수 시세가 있어야 낸다(현금배당은 빠진 가격 수익률이다).
- 집계 대상 = 기준일에 양수 시세(수정주가·시가총액)가 있고 20일 평균 거래대금이 1억 원 이상인 편입 종목이다. 20일 평균은
  기준일까지 마지막 20거래일 가운데 그 종목 행이 있는 날의 거래대금(value) 평균이다(거래정지일은 0원으로 실려 있다).
  시세는 있는데 평균이 1억 원 미만이면 '거래 적음'(thin, 목록에만 둔다), 기준일 시세가 없으면 '기준일 시세 없음'
  (missing)이다. missing은 빼지 않고 coverage.missing_members와 경고로 낸다(§1.3).
- 단계 시총가중 = 기간 시작일 시가총액 비중으로 가중한 기간 수익률, 동일가중 = 단순 평균, 상승 비율 = 수익률이 0보다
  큰 종목의 비율. 셋 다 집계 대상 가운데 그 기간 수익률과 시작일 시가총액이 있는 종목(n)으로 센다. n은 보통 집계 종목
  수와 같고, 시작일 뒤에 상장한 종목만큼 작아진다. n < 3이면 '종목 적음'(few)이다.
- 시총 1위와 비중 = 기간 시작일 시가총액 1위 종목과 단계 안 비중(시총가중의 가중치 그대로).
- 체인 시총가중 = Σ(단계 시총 비중 × 단계 시총가중). 단계 시총 비중은 기간 시작일 시가총액으로 잰다. 단계 기여도는 그
  곱이고, 기여도의 합이 체인 시총가중이다(= 체인 종목 전체의 시작일 시총가중 수익률). 체인 동일가중은 체인 종목 전체의
  단순 평균이다.
- 수급 = 기준일까지 마지막 5개 수급 세션(krx_flows에 있는 날짜)의 외국인·기관 순매수 합(원). 세션은 수급 브리프와 같게
  센다: 레이크가 비워 둔 날(정규장 스냅샷이 없던 날)은 0으로 채우지 않고 건너뛰며 flows.missing_sessions에 적는다.
  기록된 세션에 종목·투자자 행이 없으면 그날 그 투자자의 매매가 없던 것이다(0원으로 센다). 단계 합은 집계 대상만
  더하고, 단계 시가총액(기준일, 집계 대상 합) 대비 비율(분수)도 낸다.

문장(§2) — 숫자는 이 보고서에 실린 값(6자리로 반올림한 분수)을 화면 fmtSignedRatio(v, 1)과 같은 글자로 쓴다(값의 이진
표현 그대로 소수 첫째 자리 half-up). 양수에는 '+', 음수에는 '−'(U+2212)를 붙이고 0.0%에는 부호가 없다. 조사는 괄호
앞 낱말의 받침으로 고르고, '%'는 '퍼센트'로 읽는다(받침 없음).
- 체인 문장: '{체인} 체인 {기간} {±x%}(시총가중)는 {기여도 1위 단계}(체인 시총의 {w}, {±r%})가 좌우했습니다. 가장 많이
  오른 단계는 {단계}({±r%})입니다.' 체인이 내렸으면(시총가중 < 0) 기여도가 가장 작은(가장 크게 끌어내린) 단계와 '가장
  크게 내린 단계'를 쓴다. 두 단계가 같으면 둘째 문장은 '{단계}({±r%})가 가장 많이 오르며 체인을 이끌었습니다.'(내렸으면
  '가장 크게 내리며 체인 하락을 이끌었습니다.')다. 체인이 0이고 오른 단계도 없으면 둘째 문장을 쓰지 않는다.
- 괴리 문장: 문장에 찍히는 체인 시총가중과 동일가중(소수 첫째 자리)의 차가 3%p 이상이면 '시총가중 {±a%}와 동일가중
  {±b%}가 {d}%p 벌어집니다. 차이를 가장 크게 만든 종목은 {종목}({±r%})입니다. 이 종목의 비중은 시총가중에서 {w},
  동일가중에서 {1/n}입니다.' 차는 시총가중 − 동일가중 = Σ(wᵢ − 1/n)·rᵢ(wᵢ = 시작일 체인 시총 비중, n = 체인 집계 종목
  수)이고, 차와 같은 부호로 가장 큰 항의 종목을 밝힌다. 두 비중을 함께 적어, 시총이 작은 종목이 동일가중을 끌어올린
  경우에도 왜 그 종목인지 읽히게 한다.
- 비중 글자: 1% 이상은 정수(72%), 그 아래는 소수 첫째 자리(0.4%), 0.05% 아래는 '0.1% 미만'.

null이 되는 경우(화면은 '—'):
- 기간 수익률: 기준일이나 시작일 시세가 없을 때, 시세가 그 기간보다 짧을 때(periods[].start도 null).
- 단계 기간 값(cap_weighted·equal_weighted·up_ratio·chain_weight·contribution·top): 그 기간 n = 0일 때.
- 체인 기간 값과 문장: 그 기간 체인 n = 0일 때. divergence: 차가 3%p 미만일 때.
- 수급: 기준일까지 수급 세션이 5개가 안 될 때(flows.start·end도 null). 종목 수급: 기준일 시세가 없고 창 안에 그
  종목·투자자 행도 없을 때. 단계 수급: 집계 대상이 없을 때. 비율: 단계 시가총액이 없거나 0일 때.
- 종목 mktcap: 기준일 시세가 없을 때. value_20d: 마지막 20거래일에 그 종목 행이 없을 때.
"""

import json
import math
import re
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import numpy as np
import pandas as pd

# 받침으로 은/는·이/가를 고르고 끝의 괄호 설명은 건너뛰는 서버 규칙(ETF 자금흐름 문장과 같은 함수)
from module.etf_flows import _josa as _josa_by_batchim

CALCULATION_VERSION = "kr_value_chain_v1"
SOURCE = "KRX"
CADENCE = "매일 21시"
CLASSIFICATION_PATH = Path(__file__).resolve().parent.parent / "data" / "value_chains" / "v1.json"
PRICE_FIELDS = ("adj_close", "mktcap", "value")
PRICE_COLUMNS = ("date", "ticker", *PRICE_FIELDS)
FLOW_COLUMNS = ("date", "ticker", "investor", "net_value")

# (id, 화면 이름, 거래일 수) — 화면의 기간 칩 순서다(§4).
PERIODS = (("1d", "1일", 1), ("1w", "1주", 5), ("1m", "1개월", 21))
PERIOD_IDS = tuple(period for period, _, _ in PERIODS)
VALUE_SESSIONS = 20  # 20일 평균 거래대금
MIN_VALUE = 1e8  # 집계 문턱 — 20일 평균 거래대금 1억 원 이상
FLOW_SESSIONS = 5
FLOW_INVESTORS = ("frgn", "inst")
FEW = 3  # 집계 종목이 이보다 적은 단계는 '종목 적음'
GAP_PP = Decimal("3.0")  # 괴리 문장 문턱(%p)
MIN_SHARE = 50.0  # 편입 문턱(체인 매출 비중 %)
# 단계 미정 — 체인 편입은 확실하지만 공시에 단계별 금액이 없어 가장 큰 몫의 단계를 정할 수 없는 종목(stage=null).
# 단계를 단정하지 않고 체인의 따로 칸에 두며, 체인 합계에는 넣고 단계 집계에서는 뺀다.
UNSTAGED = "unstaged"
UNSTAGED_NAME = "단계 미정"
UNSTAGED_SENTENCE_NAME = "단계 미정 종목"  # 체인 문장에서 부르는 이름
# 빌더가 읽을 거래일 수 — 1개월 수익률의 시작일(기준일 앞 21거래일)부터. 20일 평균 거래대금 창도 그 안에 든다.
LOAD_SESSIONS = max(VALUE_SESSIONS, max(count for *_, count in PERIODS)) + 1

STATUSES = (("aggregated", "집계"), ("thin", "거래 적음"), ("missing", "기준일 시세 없음"))
STATUS_IDS = tuple(status for status, _ in STATUSES)
DECISIONS = ("out", "insufficient")
TICKER = re.compile(r"[0-9A-Z]{6}")
RCEPT_NO = re.compile(r"\d{14}")
DART_URL = "https://dart.fss.or.kr/dsaf001/main.do?rcpNo={}"
MINUS = "−"

# ---------------------------------------------------------------- 분류표 (§1)


def _fail(where: str, problem: str):
    raise ValueError(f"가치사슬 분류표 {where}: {problem}")


def _object(value, where: str) -> dict:
    if not isinstance(value, dict):
        _fail(where, "객체가 아닙니다")
    return value


def _text(record: dict, key: str, where: str) -> str:
    value = record.get(key)
    if not isinstance(value, str) or not value.strip():
        _fail(where, f"'{key}' 칸이 비었거나 문자열이 아닙니다")
    return value


def _number(value, key: str, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        _fail(where, f"'{key}' 칸이 숫자가 아닙니다: {value!r}")
    return float(value)


def _ticker(record: dict, where: str) -> str:
    ticker = record.get("ticker")
    if not isinstance(ticker, str) or not TICKER.fullmatch(ticker):
        _fail(where, f"종목코드 {ticker!r}의 형식이 틀렸습니다(6자 숫자·대문자 문자열)")
    return ticker


def _chain_keys(chains) -> dict:
    """체인 키 → 단계 키 목록. 키가 겹치거나 빈 칸이 있으면 ValueError."""
    if not isinstance(chains, list) or not chains:
        _fail("chains", "체인이 없습니다")
    stages_of = {}
    for i, chain in enumerate(chains):
        where = f"chains[{i}]"
        key = _text(_object(chain, where), "key", where)
        _text(chain, "name", where)
        if key in stages_of:
            _fail(where, f"체인 키 {key} 중복")
        stages = chain.get("stages")
        if not isinstance(stages, list) or not stages:
            _fail(where, "단계가 없습니다")
        keys = []
        for j, stage in enumerate(stages):
            spot = f"{where}.stages[{j}]"
            stage_key = _text(_object(stage, spot), "key", spot)
            _text(stage, "name", spot)
            if stage_key == UNSTAGED:
                _fail(spot, f"단계 키 '{UNSTAGED}'는 '{UNSTAGED_NAME}' 칸에 씁니다")
            if stage_key in keys:
                _fail(spot, f"단계 키 {stage_key} 중복")
            keys.append(stage_key)
        stages_of[key] = keys
    return stages_of


def _chain_stage(chain, stage, stages_of: dict, where: str) -> None:
    """(체인, 단계) 짝 검사 — 모르는 체인이나 그 체인에 없는 단계면 ValueError."""
    if chain not in stages_of:
        _fail(where, f"모르는 체인 {chain!r}")
    if stage not in stages_of[chain]:
        _fail(where, f"단계 {stage!r}는 체인 {chain}에 없습니다")


def _check_candidates(member: dict, stages_of: dict, where: str) -> None:
    """단계 미정 종목: 체인을 알고, 공시가 가리키는 단계 후보가 그 체인의 서로 다른 단계 둘 이상이어야 한다."""
    chain = member.get("chain")
    if chain not in stages_of:
        _fail(where, f"모르는 체인 {chain!r}")
    candidates = member.get("stage_candidates")
    if candidates is None:
        _fail(where, "단계가 없으면 단계 후보(stage_candidates)가 있어야 합니다")
    if not isinstance(candidates, list) or len(set(map(str, candidates))) < 2:
        _fail(where, f"단계 후보가 둘 이상이어야 합니다: {candidates!r}")
    if len(set(candidates)) != len(candidates):
        _fail(where, f"단계 후보가 겹칩니다: {candidates!r}")
    for candidate in candidates:
        _chain_stage(chain, candidate, stages_of, where)


def _check_member(member: dict, stages_of: dict, where: str) -> None:
    _text(member, "name", where)
    unstaged = member.get("stage") is None
    if unstaged:
        _check_candidates(member, stages_of, where)
    else:
        _chain_stage(member.get("chain"), member.get("stage"), stages_of, where)
        if member.get("stage_candidates") is not None:
            _fail(where, "단계를 정한 종목에는 stage_candidates를 두지 않습니다")
    share = _number(member.get("chain_share_pct"), "chain_share_pct", where)
    if share < MIN_SHARE:
        _fail(where, f"체인 매출 비중 {share:g}%가 {MIN_SHARE:g} 미만입니다")
    if share > 100:
        _fail(where, f"체인 매출 비중 {share:g}%가 100을 넘습니다")
    if "bounds" not in member:
        _fail(where, "'bounds' 칸이 없습니다(나눌 필요가 없었으면 null)")
    if member["bounds"] is not None:
        bounds = _object(member["bounds"], f"{where}.bounds")
        lower = _number(bounds.get("lower"), "bounds.lower", where)
        upper = _number(bounds.get("upper"), "bounds.upper", where)
        if not MIN_SHARE <= lower <= share <= upper <= 100:
            _fail(
                where,
                f"하한 {lower:g}·비중 {share:g}·상한 {upper:g}가 "
                f"{MIN_SHARE:g} ≤ 하한 ≤ 비중 ≤ 상한 ≤ 100을 어깁니다",
            )
    _text(member, "period", where)
    if not RCEPT_NO.fullmatch(_text(member, "rcept_no", where)):
        _fail(where, f"접수번호 {member['rcept_no']!r}가 14자리 숫자가 아닙니다")
    _text(member, "reason", where)
    basis = member.get("basis")
    if not isinstance(basis, list) or not basis:
        _fail(where, "근거 행(basis)이 없습니다")
    unknown_rows, loose, shares = 0, 0.0, {}
    for k, row in enumerate(basis):
        spot = f"{where}.basis[{k}]"
        _text(_object(row, spot), "item", spot)
        row_share = _number(row.get("share_pct"), "share_pct", spot)
        if row.get("chain") == member["chain"] and row.get("stage") is None:
            unknown_rows += 1  # 여러 단계 품목이 섞였거나 단계를 적지 않아 단계를 모르는 행
            loose += row_share
            continue
        if row.get("chain") is not None or row.get("stage") is not None:
            _chain_stage(row.get("chain"), row.get("stage"), stages_of, spot)
        if row.get("chain") == member["chain"]:
            shares[row["stage"]] = shares.get(row["stage"], 0.0) + row_share
    if unstaged and not unknown_rows:
        _fail(where, "단계 미정인데 단계를 모르는 근거 행이 없습니다")
    if not unstaged and unknown_rows:
        # 모르는 행을 다른 단계에 모두 더해도 정한 단계가 가장 커야 단계가 금액으로 정해진 것이다.
        rival = max((share for stage, share in shares.items() if stage != member["stage"]), default=0.0)
        settled = shares.get(member["stage"], 0.0)
        if not settled > rival + loose:
            _fail(where, f"단계를 모르는 근거 행({loose:g}%) 때문에 단계 {member['stage']}가 가장 크다고 할 수 없습니다")


def _check_excluded(row: dict, stages_of: dict, where: str) -> None:
    _text(row, "name", where)
    if row.get("decision") not in DECISIONS:
        _fail(where, f"decision {row.get('decision')!r}는 out·insufficient가 아닙니다")
    _text(row, "reason", where)
    largest, upper = row.get("largest_chain"), row.get("largest_chain_upper_pct")
    if largest is None:
        if upper is not None:
            _fail(where, "largest_chain 없이 largest_chain_upper_pct만 있습니다")
        return
    if largest not in stages_of:
        _fail(where, f"모르는 체인 {largest!r}")
    upper = _number(upper, "largest_chain_upper_pct", where)
    if not 0 <= upper <= 100:
        _fail(where, f"상한 {upper:g}%가 0~100 밖입니다")


def validate_classification(data) -> dict:
    """§1 분류표 검사. 어긋나면 ValueError(어디서 무엇이 틀렸는지). 통과하면 data를 그대로 돌려준다."""
    data = _object(data, "최상위")
    _text(data, "classification_version", "최상위")
    _text(data, "basis_period", "최상위")
    stages_of = _chain_keys(data.get("chains"))
    members, excluded = data.get("members"), data.get("excluded")
    if not isinstance(members, list) or not members:
        _fail("members", "편입 종목이 없습니다")
    if not isinstance(excluded, list):
        _fail("excluded", "목록이 아닙니다")
    included = set()
    for i, member in enumerate(members):
        ticker = _ticker(_object(member, f"members[{i}]"), f"members[{i}]")
        where = f"members[{i}] {ticker}"
        if ticker in included:
            _fail(where, f"편입 목록에 종목코드 {ticker} 중복")
        included.add(ticker)
        _check_member(member, stages_of, where)
    dropped = set()
    for i, row in enumerate(excluded):
        ticker = _ticker(_object(row, f"excluded[{i}]"), f"excluded[{i}]")
        where = f"excluded[{i}] {ticker}"
        if ticker in dropped:
            _fail(where, f"제외 목록에 종목코드 {ticker} 중복")
        if ticker in included:
            _fail(where, f"종목코드 {ticker}가 편입과 제외에 함께 있습니다")
        dropped.add(ticker)
        _check_excluded(row, stages_of, where)
    return data


def load_classification(path=None) -> dict:
    """분류표를 읽어 검사한다. 파일이 없으면 FileNotFoundError — 분류표 없이 빈 보고서를 만들지 않는다."""
    path = Path(path) if path is not None else CLASSIFICATION_PATH
    if not path.is_file():
        raise FileNotFoundError(
            f"가치사슬 분류표가 없습니다: {path} — 판정을 마친 분류표(스펙 §1.2)를 넣은 뒤에 빌드한다"
        )
    return validate_classification(json.loads(path.read_text(encoding="utf-8")))


def member_tickers(classification: dict) -> list:
    """편입 종목코드(정렬) — 빌더가 레이크에서 읽을 종목."""
    return sorted(member["ticker"] for member in classification["members"])


# ---------------------------------------------------------------- 작은 도구


def _ns(values):
    """날짜를 datetime64[ns]로 맞춘다 — 레이크(ms)와 합성 입력(ns)이 섞여도 같은 날로 맞물린다."""
    if isinstance(values, pd.Series):
        return pd.to_datetime(values).astype("datetime64[ns]")
    return pd.DatetimeIndex(pd.to_datetime(values)).astype("datetime64[ns]")


def _round(value, digits: int = 6):
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return round(value, digits) if math.isfinite(value) else None


def _won(value):
    """원 금액 → 정수. 결측은 None (단위 환산은 화면 몫)."""
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return int(round(value)) if math.isfinite(value) else None


def _clean(value):
    """JSON으로 내보낼 트리 — numpy 값을 파이썬 값으로, NaN을 None으로, 날짜를 'YYYY-MM-DD'로."""
    if isinstance(value, dict):
        return {key: _clean(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(item) for item in value]
    if value is None or value is pd.NaT:
        return None
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        return float(value) if math.isfinite(value) else None
    if isinstance(value, (pd.Timestamp, np.datetime64)):
        return pd.Timestamp(value).strftime("%Y-%m-%d")
    return value


def _sessions(dates) -> pd.DatetimeIndex:
    """날짜들 → 겹치지 않는 거래일 오름차순(ns). 결측은 버린다."""
    return _ns(pd.Series(dates).dropna().unique()).unique().sort_values()


def load_start(dates) -> str:
    """빌더가 시세·수급을 읽기 시작할 날 — 시세 거래일 가운데 마지막에서 LOAD_SESSIONS번째(1개월 수익률 시작일)."""
    sessions = _sessions(dates)
    if sessions.empty:
        raise ValueError("편입 종목의 시세가 하나도 없습니다")
    return sessions[max(0, len(sessions) - LOAD_SESSIONS)].strftime("%Y-%m-%d")


def period_starts(sessions: pd.DatetimeIndex) -> dict:
    """기간 id → 시작일(기준일에서 그 거래일 수만큼 앞의 거래일). 시세가 그보다 짧으면 None."""
    return {
        period: sessions[-1 - count] if len(sessions) > count else None
        for period, _, count in PERIODS
    }


def flow_window(flow_dates, sessions: pd.DatetimeIndex) -> dict:
    """수급 창 — 기준일까지 마지막 FLOW_SESSIONS개 수급 세션. 모자라면 dates·start·end가 None.

    missing_sessions는 창 첫날부터 기준일까지의 거래일 가운데 수급이 없는 날이다(레이크가 비워 둔 날, 또는 수급이
    시세보다 늦게 들어와 아직 없는 날).
    """
    as_of = sessions[-1]
    observed = _sessions(flow_dates)
    observed = observed[observed <= as_of]
    if len(observed) < FLOW_SESSIONS:
        return {"dates": None, "start": None, "end": None, "missing_sessions": []}
    dates = observed[-FLOW_SESSIONS:]
    seen = set(dates)
    return {
        "dates": dates,
        "start": dates[0],
        "end": dates[-1],
        "missing_sessions": [day for day in sessions[sessions >= dates[0]] if day not in seen],
    }


# ---------------------------------------------------------------- 문장 (§2)


def _fixed(value: float, digits: int) -> Decimal:
    """|value|를 digits 자리로 — 화면 toFixed와 같다(값의 이진 표현 그대로 half-up)."""
    return Decimal(abs(value)).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)


def _signed(ratio: float) -> Decimal:
    """분수 → 문장에 찍히는 부호 있는 퍼센트 값(소수 첫째 자리)."""
    pct = ratio * 100
    text = _fixed(pct, 1)
    return -text if pct < 0 else text


def signed_pct(ratio: float) -> str:
    """분수 → '+13.4%'·'−2.0%'·'0.0%' (화면 fmtSignedRatio(v, 1)과 같은 글자, 음수는 U+2212)."""
    pct = ratio * 100
    text = _fixed(pct, 1)
    if text == 0:
        return f"{text}%"
    return f"{'+' if pct > 0 else MINUS}{text}%"


def share_text(weight: float) -> str:
    """시총 비중(분수) → '72%'. 1% 아래는 '0.4%', 0.05% 아래는 '0.1% 미만'."""
    pct = weight * 100
    whole = _fixed(pct, 0)
    if whole >= 1:
        return f"{whole}%"
    tenth = _fixed(pct, 1)
    return f"{tenth}%" if tenth > 0 else "0.1% 미만"


def josa(word: str, closed: str, open_: str) -> str:
    """조사 — 괄호 앞 낱말 끝 글자의 받침으로 고른다. 끝이 '%'면 '퍼센트'로 읽는다(받침 없음: 는·가·와)."""
    base = re.sub(r"\s*\([^()]*\)$", "", word)
    if base.endswith("%"):
        base = base[:-1] + "퍼센트"
    return _josa_by_batchim(base, closed, open_)


def _lead_and_top(stages: list, falling: bool) -> tuple:
    """(체인을 좌우한 단계, 가장 많이 오른 단계). 내린 체인이면 기여도·수익률이 가장 작은 쪽. 같으면 앞 단계.

    단계 미정 칸은 체인을 좌우할 수는 있어도 단계가 아니라서 '가장 많이 오른 단계'로는 고르지 않는다(없으면 None).
    """
    pick = min if falling else max
    lead = pick(stages, key=lambda stage: stage["contribution"])
    real = [stage for stage in stages if stage.get("key") != UNSTAGED]
    top = pick(real, key=lambda stage: stage["cap_weighted"]) if real else None
    return lead, top


def chain_sentence(chain: str, label: str, chain_return, stages: list):
    """§2 체인 문장. stages: 그 기간 값이 있는 단계 {name, chain_weight, cap_weighted, contribution}(단계 순서)."""
    if chain_return is None or not stages:
        return None
    # 판정은 문장에 찍히는 값으로 한다: (−0.05%, 0) 수익률은 '0.0%'로 찍히니 하락 문장을 쓰지 않는다.
    falling = _signed(chain_return) < 0
    lead, top = _lead_and_top(stages, falling)
    total = signed_pct(chain_return)
    lead_text = (
        f"{lead['name']}(체인 시총의 {share_text(lead['chain_weight'])}, "
        f"{signed_pct(lead['cap_weighted'])})"
    )
    first = (
        f"{chain} 체인 {label} {total}(시총가중){josa(total, '은', '는')} "
        f"{lead_text}{josa(lead_text, '이', '가')} 좌우했습니다."
    )
    if top is None:
        return first
    moved = _signed(top["cap_weighted"]) < 0 if falling else _signed(top["cap_weighted"]) > 0
    if not moved:
        return first
    top_text = f"{top['name']}({signed_pct(top['cap_weighted'])})"
    if top is lead:
        verb = (
            "가장 크게 내리며 체인 하락을 이끌었습니다"
            if falling
            else "가장 많이 오르며 체인을 이끌었습니다"
        )
        return f"{first} {top_text}{josa(top_text, '이', '가')} {verb}."
    word = "가장 크게 내린" if falling else "가장 많이 오른"
    return f"{first} {word} 단계는 {top_text}입니다."


def divergence_sentence(cap_weighted, equal_weighted, driver):
    """§2 괴리 문장 — 문장에 찍히는 두 값(소수 첫째 자리)의 차가 3%p 이상일 때만, 아니면 None.

    driver: 차를 가장 크게 만든 종목 {name, chain_weight, equal_weight, return}(gap_driver). 판정을 찍힌 값으로 하므로
    문장 속 두 값의 차는 언제나 3.0%p 이상이다.
    """
    if cap_weighted is None or equal_weighted is None or driver is None:
        return None
    gap = abs(_signed(cap_weighted) - _signed(equal_weighted))
    if gap < GAP_PP:
        return None
    cap_text, equal_text = signed_pct(cap_weighted), signed_pct(equal_weighted)
    return (
        f"시총가중 {cap_text}{josa(cap_text, '과', '와')} 동일가중 {equal_text}"
        f"{josa(equal_text, '이', '가')} {gap}%p 벌어집니다. 차이를 가장 크게 만든 종목은 "
        f"{driver['name']}({signed_pct(driver['return'])})입니다. 이 종목의 비중은 시총가중에서 "
        f"{share_text(driver['chain_weight'])}, 동일가중에서 {share_text(driver['equal_weight'])}입니다."
    )


def gap_driver(rows: pd.DataFrame, sign: int) -> dict:
    """시총가중 − 동일가중 = Σ(wᵢ − 1/n)·rᵢ의 항 가운데 sign 쪽으로 가장 큰 종목. 같은 값이면 종목코드 순.

    rows: 체인의 그 기간 집계 종목 [name, stage, ret, cap0](index=ticker).
    """
    weight = rows["cap0"] / rows["cap0"].sum()
    term = (weight - 1.0 / len(rows)) * rows["ret"]
    order = pd.DataFrame({"key": -sign * term, "ticker": rows.index}, index=rows.index)
    ticker = order.sort_values(["key", "ticker"]).index[0]
    return {
        "ticker": ticker,
        "name": rows.at[ticker, "name"],
        "stage": rows.at[ticker, "stage"],
        "chain_weight": _round(weight[ticker]),
        "equal_weight": _round(1.0 / len(rows)),
        "return": _round(rows.at[ticker, "ret"]),
        "term": _round(term[ticker]),
    }


# ---------------------------------------------------------------- 입력 정리


def _price_frame(prices: pd.DataFrame) -> pd.DataFrame:
    frame = prices[list(PRICE_COLUMNS)].copy()
    if frame.empty:
        raise ValueError("시세가 하나도 없습니다")
    frame["date"] = _ns(frame["date"])
    frame["ticker"] = frame["ticker"].astype(str)
    for column in PRICE_FIELDS:
        frame[column] = pd.to_numeric(frame[column], errors="coerce").astype("float64")
    if frame.duplicated(["date", "ticker"]).any():
        raise ValueError("시세에 (date, ticker) 중복 행이 있습니다")
    return frame


def _flow_frame(flows: pd.DataFrame, as_of: pd.Timestamp) -> pd.DataFrame:
    frame = flows[list(FLOW_COLUMNS)].copy()
    frame["date"] = _ns(frame["date"])
    frame["ticker"] = frame["ticker"].astype(str)
    frame["investor"] = frame["investor"].astype(str).str.lower()
    frame = frame[frame["investor"].isin(FLOW_INVESTORS) & frame["date"].le(as_of)]
    if frame.duplicated(["date", "ticker", "investor"]).any():
        raise ValueError("수급에 (date, ticker, investor) 중복 행이 있습니다")
    return frame.assign(net_value=pd.to_numeric(frame["net_value"], errors="coerce"))


# ---------------------------------------------------------------- 집계 (§2)

_EMPTY_STAGE = {
    "n": 0,
    "cap_weighted": None,
    "equal_weighted": None,
    "up_ratio": None,
    "few": True,
    "chain_weight": None,
    "contribution": None,
    "top": None,
}
_EMPTY_CHAIN = {
    "n": 0,
    "cap_weighted": None,
    "equal_weighted": None,
    "gap": None,
    "up_ratio": None,
    "lead_stage": None,
    "top_stage": None,
    "sentence": None,
    "divergence": None,
}


def _stage_period(rows: pd.DataFrame, chain_cap0: float) -> dict:
    """한 단계·한 기간(반올림 전) — rows는 그 기간에 셀 종목 [name, ret, cap0](index=ticker)."""
    if rows.empty:
        return dict(_EMPTY_STAGE)
    cap0 = rows["cap0"].sum()
    weight = rows["cap0"] / cap0
    cap_weighted = float((weight * rows["ret"]).sum())
    chain_weight = float(cap0 / chain_cap0)
    leader = (
        rows.assign(ticker=rows.index)
        .sort_values(["cap0", "ticker"], ascending=[False, True])
        .index[0]
    )
    return {
        "n": len(rows),
        "cap_weighted": cap_weighted,
        "equal_weighted": float(rows["ret"].mean()),
        "up_ratio": float(rows["ret"].gt(0).mean()),
        "few": len(rows) < FEW,
        "chain_weight": chain_weight,
        "contribution": chain_weight * cap_weighted,
        "top": {
            "ticker": leader,
            "name": rows.at[leader, "name"],
            "weight": _round(weight[leader]),
        },
    }


def _rounded(block: dict) -> dict:
    keys = ("cap_weighted", "equal_weighted", "up_ratio", "chain_weight", "contribution")
    return {**block, **{key: _round(block[key]) for key in keys}}


def _chain_period(chain: dict, label: str, rows: pd.DataFrame, unstaged: bool = False) -> tuple:
    """한 체인·한 기간 → (체인 기간 값, 단계 key → 단계 기간 값). rows: 체인의 그 기간 집계 종목.

    unstaged: 체인에 단계 미정 종목이 있으면 그 칸(UNSTAGED)도 단계처럼 셈해 체인 합계에 넣는다.
    """
    chain_cap0 = rows["cap0"].sum()
    raw = {
        stage["key"]: _stage_period(rows[rows["stage"].eq(stage["key"])], chain_cap0)
        for stage in chain["stages"]
    }
    if unstaged:
        raw[UNSTAGED] = _stage_period(rows[rows["stage"].isna()], chain_cap0)
    stages = {key: _rounded(block) for key, block in raw.items()}
    if rows.empty:
        return dict(_EMPTY_CHAIN), stages
    # 체인 시총가중 = Σ 단계 기여도(스펙 정의 그대로). 체인 종목 전체의 시작일 시총가중 수익률과 같다.
    cap_weighted = sum(block["contribution"] for block in raw.values() if block["n"])
    equal_weighted = float(rows["ret"].mean())
    cap_r, equal_r = _round(cap_weighted), _round(equal_weighted)
    shown = [
        {"key": stage["key"], "name": stage["name"], **stages[stage["key"]]}
        for stage in chain["stages"]
        if stages[stage["key"]]["n"]
    ]
    if unstaged and stages[UNSTAGED]["n"]:
        shown.append({"key": UNSTAGED, "name": UNSTAGED_SENTENCE_NAME, **stages[UNSTAGED]})
    lead, top = _lead_and_top(shown, cap_r < 0)
    gap = _signed(cap_r) - _signed(equal_r)
    divergence = None
    if abs(gap) >= GAP_PP:
        driver = gap_driver(rows, 1 if gap > 0 else -1)
        divergence = {"sentence": divergence_sentence(cap_r, equal_r, driver), "driver": driver}
    return {
        "n": len(rows),
        "cap_weighted": cap_r,
        "equal_weighted": equal_r,
        "gap": _round(cap_weighted - equal_weighted),
        "up_ratio": _round(rows["ret"].gt(0).mean()),
        "lead_stage": lead["key"],
        "top_stage": top["key"] if top else None,
        "sentence": chain_sentence(chain["name"], label, cap_r, shown),
        "divergence": divergence,
    }, stages


def _stage_flows(sums: pd.DataFrame, net: pd.Series, cap: float) -> dict:
    """단계 수급 — 집계 대상의 외국인·기관 5세션 순매수 합과 단계 시가총액(기준일) 대비 비율."""
    total = net.sum(min_count=1)
    return {
        "frgn": _won(sums["frgn"].sum(min_count=1)),
        "inst": _won(sums["inst"].sum(min_count=1)),
        "net": _won(total),
        "net_to_cap": _round(total / cap) if cap > 0 and pd.notna(total) else None,
        "covered": int(net.notna().sum()),
    }


def method_notes(basis_period: str, undecided: int = 0) -> list:
    """방법 설명. undecided = 판정 불가(insufficient) 회사 수 — 화면에 없는 회사라 몇 곳을 왜 뺐는지 여기서 말한다."""
    left_out = (
        f"제외: 공시가 용도별 매출을 나눠 적지 않아 체인 매출이 {MIN_SHARE:g}%를 넘는지 가릴 수 없는 회사 "
        f"{undecided}곳은 넣지 않았습니다. 체인 회사로 알려진 회사도 여기 들 수 있습니다."
    )
    return [
        f"편입: {basis_period}의 매출 구성으로 체인 관련 매출이 총매출의 {MIN_SHARE:g}% 이상인 회사만 넣고, "
        "한 회사는 한 체인·한 단계에만 둡니다. 단계는 체인 매출 가운데 가장 큰 몫이 속한 단계입니다.",
        *([left_out] if undecided else []),
        f"집계: 기준일에 시세가 있고 최근 {VALUE_SESSIONS}거래일 평균 거래대금이 1억 원 이상인 종목만 셉니다. "
        "나머지는 목록에만 두고 '거래 적음'으로 표시합니다. 기준일 시세가 없는 편입 종목은 빼지 않고 경고로 띄웁니다.",
        "기간: 1일·1주(5거래일)·1개월(21거래일)이고, 기준일은 데이터의 마지막 거래일입니다. 수익률은 수정주가로 잰 "
        "가격 수익률이라 현금배당이 빠져 있습니다.",
        "시총가중은 기간 시작일 시가총액 비중으로 가중하고, 동일가중은 단순 평균입니다. 시총 1위의 비중도 기간 시작일 "
        "시가총액으로 잽니다. 상승 비율은 기간 수익률이 0보다 큰 종목의 비율입니다.",
        f"수급은 기준일까지 마지막 {FLOW_SESSIONS}개 수급 세션의 외국인·기관 순매수 합계와, 그 값의 단계 시가총액"
        "(기준일) 대비 비율입니다. 수급이 통째로 비어 있는 날은 건너뛰고, 기록된 날 그 종목·투자자의 행이 없으면 0원으로 "
        "셉니다.",
        "체인 수익률은 단계 시총 비중 × 단계 시총가중 수익률의 합이고, 그 곱이 단계 기여도입니다. 기여도를 모두 "
        "더하면 체인 수익률입니다.",
        f"시총가중과 동일가중이 {float(GAP_PP):g}%p 이상 벌어지면 그 차를 가장 크게 만든 종목을 밝힙니다. 차는 "
        "종목마다 (체인 시총 비중 − 1/종목 수) × 수익률을 더한 값입니다.",
        f"집계 종목이 {FEW}개 미만인 단계에는 '종목 적음'을 붙입니다.",
        "체인 편입은 확실하지만 공시에 단계별 매출 금액이 없어 가장 큰 몫의 단계를 정할 수 없는 회사는 단계를 단정하지 "
        f"않고 '{UNSTAGED_NAME}'으로 따로 보입니다. 체인 수익률과 종목 수에는 넣고, 단계 집계에서는 뺍니다.",
    ]


def build_report(classification: dict, prices: pd.DataFrame, flows: pd.DataFrame) -> dict:
    """분류표·시세·수급 → 보고서 JSON 트리(§3·§4 화면의 모든 숫자와 문장).

    - classification: 분류표(load_classification). 여기서도 다시 검사한다.
    - prices: krx_prices [date, ticker, adj_close, mktcap, value]. (date, ticker)가 겹치면 ValueError.
    - flows: krx_flows [date, ticker, investor, net_value]. (date, ticker, investor)가 겹치면 ValueError.
    """
    validate_classification(classification)
    px = _price_frame(prices)
    sessions = _sessions(px["date"])
    as_of = sessions[-1]
    starts = period_starts(sessions)
    members = classification["members"]
    tickers = pd.Index([member["ticker"] for member in members])
    info = pd.DataFrame(
        {
            "name": [member["name"] for member in members],
            "chain": [member["chain"] for member in members],
            "stage": [member["stage"] for member in members],
        },
        index=tickers,
    )

    mine = px[px["ticker"].isin(tickers)]

    def panel(field: str) -> pd.DataFrame:
        wide = mine.pivot(index="date", columns="ticker", values=field)
        return wide.reindex(index=sessions, columns=tickers).astype("float64")

    adj, cap, value = (panel(field) for field in PRICE_FIELDS)
    last_adj, last_cap = adj.iloc[-1], cap.iloc[-1]
    priced = last_adj.gt(0) & last_cap.gt(0)
    value_20d = value.iloc[-VALUE_SESSIONS:].mean()
    status = pd.Series(
        np.where(~priced, "missing", np.where(value_20d.ge(MIN_VALUE), "aggregated", "thin")),
        index=tickers,
    )
    aggregated = status.eq("aggregated")

    returns, start_caps = {}, {}
    for period, _, _ in PERIODS:
        start = starts[period]
        if start is None:
            returns[period] = start_caps[period] = pd.Series(np.nan, index=tickers)
            continue
        first, first_cap = adj.loc[start], cap.loc[start]
        returns[period] = (last_adj / first - 1).where(first.gt(0) & last_adj.gt(0))
        start_caps[period] = first_cap.where(first_cap.gt(0))

    flow = _flow_frame(flows, as_of)
    window = flow_window(flow["date"], sessions)
    sums = pd.DataFrame(np.nan, index=tickers, columns=list(FLOW_INVESTORS))
    if window["dates"] is not None:
        recent = flow[flow["date"].isin(window["dates"]) & flow["ticker"].isin(tickers)]
        grouped = recent.groupby(["ticker", "investor"])["net_value"].sum(min_count=1)
        for investor in FLOW_INVESTORS:
            mine_flows = grouped[grouped.index.get_level_values("investor") == investor]
            sums[investor] = mine_flows.droplevel("investor").reindex(tickers)
        # 기록된 세션에 행이 없으면 그 투자자가 거래하지 않은 것이다 — 종목 화면(stock_position)과 같이 0원이다
        sums.loc[priced] = sums.loc[priced].fillna(0.0)
    net = sums.sum(axis=1, min_count=1)

    def stock(member: dict) -> dict:
        ticker = member["ticker"]
        return {
            "ticker": ticker,
            "name": member["name"],
            "status": status[ticker],
            "mktcap": _won(last_cap[ticker]) if priced[ticker] else None,
            "value_20d": _won(value_20d[ticker]),
            "returns": {period: _round(returns[period][ticker]) for period in PERIOD_IDS},
            "flows": {
                "frgn": _won(sums.at[ticker, "frgn"]),
                "inst": _won(sums.at[ticker, "inst"]),
                "net": _won(net[ticker]),
            },
            "chain_share_pct": member["chain_share_pct"],
            "bounds": member["bounds"],
            "period": member["period"],
            "rcept_no": member["rcept_no"],
            "source_url": DART_URL.format(member["rcept_no"]),
            "reason": member["reason"],
            "basis": member["basis"],
            "stage_candidates": member.get("stage_candidates"),
        }

    def stock_order(row: dict) -> tuple:
        return (
            STATUS_IDS.index(row["status"]),
            row["mktcap"] is None,
            -(row["mktcap"] or 0),
            row["ticker"],
        )

    def counts(index: pd.Index) -> dict:
        return {
            "members": len(index),
            "aggregated": int(aggregated[index].sum()),
            "thin": int(status[index].eq("thin").sum()),
            "missing": int(status[index].eq("missing").sum()),
        }

    period_rows = {}
    for period, _, _ in PERIODS:
        frame = info.assign(ret=returns[period], cap0=start_caps[period])
        period_rows[period] = frame[aggregated & frame["ret"].notna() & frame["cap0"].notna()]

    def block(key: str, name: str, here: pd.Index, periods: dict) -> dict:
        """단계(또는 단계 미정 칸) 하나 — 종목 수, 시총, 수급, 기간 값, 종목 목록."""
        pooled = here[aggregated[here].to_numpy()]
        stage_cap = float(last_cap[pooled].sum())
        stocks = [stock(member) for member in members if member["ticker"] in here]
        return {
            "key": key,
            "name": name,
            **counts(here),
            "cap": _won(stage_cap) if len(pooled) else None,
            "flows": _stage_flows(sums.loc[pooled], net[pooled], stage_cap),
            "periods": periods,
            "stocks": sorted(stocks, key=stock_order),
        }

    chains = []
    for chain in classification["chains"]:
        in_chain = info["chain"].eq(chain["key"])
        loose = info.index[in_chain & info["stage"].isna()]
        keys = [stage["key"] for stage in chain["stages"]] + ([UNSTAGED] if len(loose) else [])
        chain_periods, stage_periods = {}, {key: {} for key in keys}
        for period, label, _ in PERIODS:
            rows = period_rows[period][period_rows[period]["chain"].eq(chain["key"])]
            chain_periods[period], blocks = _chain_period(chain, label, rows, unstaged=bool(len(loose)))
            for key, values in blocks.items():
                stage_periods[key][period] = values
        stages = [
            block(
                stage["key"],
                stage["name"],
                info.index[in_chain & info["stage"].eq(stage["key"])],
                stage_periods[stage["key"]],
            )
            for stage in chain["stages"]
        ]
        chains.append(
            {
                "key": chain["key"],
                "name": chain["name"],
                **counts(info.index[in_chain]),
                "periods": chain_periods,
                "stages": stages,
                "unstaged": (
                    block(UNSTAGED, UNSTAGED_NAME, loose, stage_periods[UNSTAGED]) if len(loose) else None
                ),
            }
        )

    missing = [
        {
            "ticker": t,
            "name": info.at[t, "name"],
            "chain": info.at[t, "chain"],
            "stage": info.at[t, "stage"],
        }
        for t in tickers
        if status[t] == "missing"
    ]
    warnings = []
    if missing:
        names = ", ".join(f"{row['name']}({row['ticker']})" for row in missing)
        warnings.append(
            f"기준일 시세에 없는 편입 종목 {len(missing)}개: {names}. 빼지 않고 '기준일 시세 없음'으로 둡니다."
        )
    for period, label, count in PERIODS:
        if starts[period] is None:
            warnings.append(f"시세가 {count + 1}거래일보다 짧아 {label} 수익률을 내지 않았습니다.")
    if window["dates"] is None:
        warnings.append(f"기준일까지 수급 세션이 {FLOW_SESSIONS}개가 안 돼 수급을 내지 않았습니다.")
    elif window["end"] < as_of:
        warnings.append(
            f"수급 마지막 세션({window['end']:%Y-%m-%d})이 기준일({as_of:%Y-%m-%d})보다 앞섭니다."
        )
    excluded = classification["excluded"]
    excluded_counts = {
        decision: sum(row["decision"] == decision for row in excluded) for decision in DECISIONS
    }
    report = {
        "as_of": as_of,
        "calculation_version": CALCULATION_VERSION,
        "classification_version": classification["classification_version"],
        "basis_period": classification["basis_period"],
        "data_state": {"status": "confirmed", "source": SOURCE, "cadence": CADENCE},
        "periods": [
            {"key": period, "label": label, "sessions": count, "start": starts[period]}
            for period, label, count in PERIODS
        ],
        "flows": {
            "sessions": FLOW_SESSIONS,
            "start": window["start"],
            "end": window["end"],
            "missing_sessions": window["missing_sessions"],
        },
        "chains": chains,
        "coverage": {
            "classification_version": classification["classification_version"],
            "basis_period": classification["basis_period"],
            **counts(tickers),
            "missing_members": missing,
            "excluded": excluded_counts,
            "warnings": warnings,
        },
        "method": {
            "min_share_pct": MIN_SHARE,
            "min_value": MIN_VALUE,
            "value_sessions": VALUE_SESSIONS,
            "flow_sessions": FLOW_SESSIONS,
            "few": FEW,
            "gap_pp": float(GAP_PP),
            "statuses": [{"id": status, "label": label} for status, label in STATUSES],
            "notes": method_notes(classification["basis_period"], excluded_counts["insufficient"]),
        },
    }
    return _clean(report)


def report_json(report: dict) -> str:
    return json.dumps(report, ensure_ascii=False, allow_nan=False)
