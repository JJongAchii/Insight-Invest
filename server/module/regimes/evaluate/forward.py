"""E2 국면별 이후 수익률: 다음 세션 종가 진입, 원형 블록 부트스트랩 90% 구간, 에피소드 수 (ADR-0041 E2).

실시간 행만 받는다(E0.1). 판정 행마다 다음과 같이 진입한다.
- 진입: 종가의 available_at이 decision_date보다 늦은(>) 첫 세션의 종가. 판정 시각에 이미 공표된 종가(판정
  세션 종가 포함)로는 체결하지 않는다.
- 청산: 진입 세션에서 h세션 뒤 종가. 수익률은 단순 수익률(%)이다.
- 유효한 진입: 판정 시각에 공표된 종가가 하나 이상 있고(가격 이력 시작 전 판정은 다음 세션을 알 수 없어 평가
  표본 밖이다 — E0.3), 진입 세션 뒤 h세션이 가격에 있다(부분 기간은 쓰지 않는다 — R41).

상태마다, 그리고 모든 상태의 유효한 진입 전체("all")에 같은 통계를 낸다.
- mean·median, hit_rate(r > 0 비율, %), std(ddof=1, 진입 2개 미만이면 None).
- diff_vs_all = 상태 평균 − all 평균. 그 기간에 유효한 진입이 있는 상태가 둘 미만이면 None이고 all 칸은 늘 None.
- ci90 = 판정일 순 진입 수익률을 원형 블록(일간 h관측, 월간 ceil(h/21)관측)으로 n_boot번 재표집한 평균의 5·95
  백분위. 칸마다 default_rng(seed)를 새로 만들어 블록 시작점 (n_boot, ceil(n/블록)) 개를 뽑는다 — 한 칸의 구간은
  그 칸의 수익 열에만 기대고 함께 구한 다른 상태·기간에 기대지 않는다. 진입 수가 블록 길이 이하이면 모든 재표집이
  같은 진입의 회전이라 평균이 변하지 않으므로 구간을 내지 않는다(None).
- n_episodes = 그 칸의 유효한 진입이 속한 에피소드 수. 에피소드는 판정 순으로 같은 상태가 이어진 최대 구간이고,
  월간은 빠진 달이 구간을 끊는다(R19). insufficient = n_episodes < 3.

cadence를 주지 않으면 ref_period 형식(일간 YYYY-MM-DD, 월간 YYYY-MM)으로 정한다. 주면 형식과 같아야 한다.
"""

from typing import Optional

import numpy as np
import pandas as pd

from module.regimes.pit.series import PitSeries, single_vintage_obs

HORIZONS = (21, 63, 126, 252)
N_BOOT = 2000
SEED = 20261130
ENTRY_RULE = "next_session_close"
PRICE_KIND = "price_index"
# 월간 모델의 블록 = ceil(h / 21)관측 — 월간 진입은 약 21세션 간격이다
SESSIONS_PER_MONTH = 21
_REF_PERIOD_PATTERNS = {"daily": r"\d{4}-\d{2}-\d{2}", "monthly": r"\d{4}-\d{2}"}
# 상태 코드와 같은 층에 놓이는 키
_RESERVED = ("all", "entry_rule", "price_kind", "note")
# 한 번에 뽑는 블록 시작점 수 상한(메모리) — 기본 기간에서는 한 칸을 한 번에 뽑는다
_MAX_DRAWS = 1 << 22


def forward_returns(
    realtime: pd.DataFrame,
    price: PitSeries,
    horizons: tuple[int, ...] = HORIZONS,
    n_boot: int = N_BOOT,
    seed: int = SEED,
    cadence: Optional[str] = None,
) -> dict:
    """{상태: {h: 칸}, "all": {h: 칸}, "entry_rule", "price_kind", "note"} — JSON으로 바로 쓸 수 있다.

    칸 = {"mean", "median", "hit_rate", "std", "diff_vs_all", "ci90": [lo, hi] | None, "n_obs",
    "n_episodes", "insufficient"}. 상태는 판정 순으로 처음 나온 차례다. note는 행에 상태가 하나뿐이면
    "single_state"다.
    """
    horizons = _horizons(horizons)
    if isinstance(n_boot, bool) or not isinstance(n_boot, (int, np.integer)) or n_boot < 1:
        raise ValueError(f"n_boot는 1 이상 정수여야 한다: {n_boot!r}")
    rows = _rows(realtime)
    cadence = _cadence(rows["ref_period"], cadence)
    close, available = _sessions(price)

    state = rows["state"].to_numpy(dtype=object)
    names = list(dict.fromkeys(state.tolist()))
    clash = [name for name in names if name in _RESERVED]
    if clash:
        raise ValueError(f"상태 코드 {clash}가 결과 키 {list(_RESERVED)}와 겹친다")
    episode = _episodes(state, rows["ref_period"], cadence)
    # available_at > decision_date인 첫 세션 — 판정 시각에 공표된 종가 수와 같다
    entry = np.searchsorted(available, rows["decision_date"].to_numpy("datetime64[ns]"), "right")

    out: dict = {name: {} for name in names}
    out["all"] = {}
    for h in horizons:
        valid = (entry >= 1) & (entry + h < len(close))
        ret = np.full(len(rows), np.nan)
        ret[valid] = (close[entry[valid] + h] / close[entry[valid]] - 1.0) * 100.0
        block = h if cadence == "daily" else -(-h // SESSIONS_PER_MONTH)
        out["all"][h] = _cell(ret[valid], episode[valid], block, None, n_boot, seed)
        # 무조건 평균과의 차이는 유효한 진입이 있는 상태가 둘 이상일 때만 뜻이 있다
        base = out["all"][h]["mean"] if len(set(state[valid].tolist())) >= 2 else None
        for name in names:
            pick = valid & (state == name)
            out[name][h] = _cell(ret[pick], episode[pick], block, base, n_boot, seed)
    out["entry_rule"] = ENTRY_RULE
    out["price_kind"] = PRICE_KIND
    out["note"] = "single_state" if len(names) == 1 else None
    return out


def _horizons(horizons) -> tuple[int, ...]:
    for h in horizons:
        if isinstance(h, bool) or not isinstance(h, (int, np.integer)) or h < 1:
            raise ValueError(f"기간은 1 이상 정수 세션 수여야 한다: {h!r}")
    return tuple(int(h) for h in horizons)


def _rows(realtime: pd.DataFrame) -> pd.DataFrame:
    """판정 순(decision_date 오름차순)으로 정렬한 (decision_date, ref_period, state)."""
    missing = [c for c in ("decision_date", "ref_period", "state") if c not in realtime.columns]
    if missing:
        raise ValueError(f"realtime 열 누락: {missing}")
    if "mode" in realtime.columns and (realtime["mode"] != "realtime").any():
        raise ValueError("E2는 realtime 행만 받는다(ADR-0041 E0.1) — 다른 mode 행이 섞였다")
    if realtime["state"].isna().any():
        raise ValueError("state에 빈 값이 있다")
    decided = pd.to_datetime(realtime["decision_date"])
    if decided.dt.tz is not None:
        raise ValueError("decision_date는 KST naive여야 한다(tz-aware 불가)")
    if decided.isna().any():
        raise ValueError("decision_date에 NaT가 있다")
    rows = pd.DataFrame(
        {
            "decision_date": decided.to_numpy(),
            "ref_period": realtime["ref_period"].to_numpy(dtype=object),
            "state": realtime["state"].astype(str).to_numpy(dtype=object),
        }
    )
    rows = rows.sort_values("decision_date", kind="mergesort").reset_index(drop=True)
    if rows["decision_date"].duplicated().any():
        raise ValueError("decision_date가 중복된다 — 한 판정 시각에 상태는 하나다")
    return rows


def _cadence(refs: pd.Series, cadence: Optional[str]) -> str:
    """ref_period 형식으로 정한 cadence. 주어진 cadence(문자열 또는 spec.Cadence)는 형식과 같아야 한다(행이 없으면
    주어진 값 또는 daily)."""
    cadence = getattr(cadence, "value", cadence)
    if cadence is not None and cadence not in _REF_PERIOD_PATTERNS:
        raise ValueError(f"cadence는 daily 또는 monthly여야 한다: {cadence!r}")
    if refs.empty:
        return cadence or "daily"
    text = refs.where(refs.map(lambda v: isinstance(v, str)), "")
    found = [
        name for name, pattern in _REF_PERIOD_PATTERNS.items() if text.str.fullmatch(pattern).all()
    ]
    if not found:
        raise ValueError(
            f"ref_period가 일간 YYYY-MM-DD나 월간 YYYY-MM 하나로 맞지 않는다(첫 {refs.iloc[0]!r})"
        )
    if cadence is not None and cadence != found[0]:
        raise ValueError(f"cadence {cadence!r}와 ref_period 형식({found[0]})이 다르다")
    return found[0]


def _sessions(price: PitSeries) -> tuple[np.ndarray, np.ndarray]:
    """세션 순 종가와 공표 시각. 공표 시각은 세션 순으로 늘어야 한다(시장 종가)."""
    obs = single_vintage_obs(price)
    close = obs["value"].to_numpy(dtype="float64")
    available = obs["available_at"].to_numpy(dtype="datetime64[ns]")
    if (close <= 0).any():
        raise ValueError(f"{price.series_id}: 종가는 양수여야 한다")
    if (np.diff(available) <= np.timedelta64(0, "ns")).any():
        raise ValueError(f"{price.series_id}: 세션 순서와 공표 시각 순서가 다르다")
    return close, available


def _episodes(state: np.ndarray, refs: pd.Series, cadence: str) -> np.ndarray:
    """판정 순 행마다 에피소드 번호 — 같은 상태가 이어지면 같은 번호다. 월간은 빠진 달이 끊는다(R19)."""
    if len(state) == 0:
        return np.zeros(0, dtype=np.int64)
    link = state[1:] == state[:-1]
    if cadence == "monthly":
        month = pd.PeriodIndex(refs.astype(str), freq="M")
        number = (month.year * 12 + month.month).to_numpy(dtype=np.int64)
        link &= np.diff(number) <= 1
    return np.concatenate(([0], np.cumsum(~link)))


def _cell(
    ret: np.ndarray,
    episode: np.ndarray,
    block: int,
    base: Optional[float],
    n_boot: int,
    seed: int,
) -> dict:
    n = int(ret.size)
    n_episodes = int(np.unique(episode).size)
    if n == 0:
        return {
            "mean": None,
            "median": None,
            "hit_rate": None,
            "std": None,
            "diff_vs_all": None,
            "ci90": None,
            "n_obs": 0,
            "n_episodes": 0,
            "insufficient": True,
        }
    mean = float(ret.mean())
    return {
        "mean": mean,
        "median": float(np.median(ret)),
        "hit_rate": float(100.0 * np.count_nonzero(ret > 0) / n),
        "std": float(ret.std(ddof=1)) if n >= 2 else None,
        "diff_vs_all": None if base is None else mean - base,
        "ci90": _ci90(ret, block, n_boot, seed),
        "n_obs": n,
        "n_episodes": n_episodes,
        "insufficient": n_episodes < 3,
    }


def _ci90(ret: np.ndarray, block: int, n_boot: int, seed: int) -> Optional[list[float]]:
    """원형 블록 부트스트랩 평균의 5·95 백분위. 재표집 하나 = 시작점이 고른 k = ceil(n/block)개 블록을 이어 붙인
    앞 n개(마지막 블록은 n − (k−1)·block개). 블록 합은 두 번 이은 수익 열의 누적합 차로 구한다."""
    n = int(ret.size)
    if n <= block:
        return None
    k = -(-n // block)
    tail = n - (k - 1) * block
    prefix = np.concatenate(([0.0], np.cumsum(np.concatenate((ret, ret)))))
    start = np.arange(n)
    full = prefix[start + block] - prefix[start]
    last = prefix[start + tail] - prefix[start]
    rng = np.random.default_rng(seed)
    means = np.empty(n_boot)
    step = max(1, _MAX_DRAWS // k)
    for lo in range(0, n_boot, step):
        hi = min(n_boot, lo + step)
        pick = rng.integers(0, n, size=(hi - lo, k))
        means[lo:hi] = (full[pick[:, :-1]].sum(axis=1) + last[pick[:, -1]]) / n
    low, high = np.percentile(means, [5.0, 95.0])
    return [float(low), float(high)]
