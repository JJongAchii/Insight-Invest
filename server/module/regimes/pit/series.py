"""PitSeries — 참조기간·공표시각·값·품질을 가진 시점 시계열."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from module.regimes.spec import VintageQuality

_COLUMNS = ["ref_period", "available_at", "value", "quality"]


@dataclass(frozen=True, eq=False)
class PitSeries:
    series_id: str
    obs: pd.DataFrame

    def __post_init__(self) -> None:
        missing = [c for c in _COLUMNS if c not in self.obs.columns]
        if missing:
            raise ValueError(f"obs 열 누락: {missing}")
        obs = self.obs[_COLUMNS].copy()
        obs["ref_period"] = pd.to_datetime(obs["ref_period"])
        obs["available_at"] = pd.to_datetime(obs["available_at"])
        obs["value"] = obs["value"].astype("float64")
        obs["quality"] = obs["quality"].astype(str)
        for col in ("ref_period", "available_at"):
            if obs[col].isna().any():
                raise ValueError(f"{self.series_id}: {col}에 NaT가 있다")
            if obs[col].dt.tz is not None:
                raise ValueError(f"{self.series_id}: {col}는 KST naive여야 한다(tz-aware 불가)")
        if obs["value"].isna().any():
            raise ValueError(f"{self.series_id}: value에 NaN이 있다(원천에서 제거해야 한다)")
        bad = set(obs["quality"]) - {q.value for q in VintageQuality}
        if bad:
            raise ValueError(f"{self.series_id}: 알 수 없는 quality {sorted(bad)}")
        obs = obs.sort_values(["ref_period", "available_at"], kind="mergesort").reset_index(
            drop=True
        )
        if obs.duplicated(["ref_period", "available_at"]).any():
            raise ValueError(f"{self.series_id}: (ref_period, available_at) 중복")
        object.__setattr__(self, "obs", obs)

    def asof(self, d: pd.Timestamp) -> pd.Series:
        """d 시각까지 공표된 값 중 ref_period마다 가장 늦게 공표된 것."""
        known = self.obs[self.obs["available_at"] <= pd.Timestamp(d)]
        return self._latest_per_ref(known)

    def latest(self) -> pd.Series:
        """ref_period마다 마지막 빈티지(사후 모드)."""
        return self._latest_per_ref(self.obs)

    @staticmethod
    def _latest_per_ref(obs: pd.DataFrame) -> pd.Series:
        last = obs.sort_values(["ref_period", "available_at"]).drop_duplicates(
            "ref_period", keep="last"
        )
        return pd.Series(
            last["value"].to_numpy(), index=pd.DatetimeIndex(last["ref_period"], name="ref_period")
        )

    def truncate(self, d: pd.Timestamp) -> PitSeries:
        return PitSeries(self.series_id, self.obs[self.obs["available_at"] <= pd.Timestamp(d)])

    def perturb_after(
        self, d: pd.Timestamp, factor: float = 5.0, log: bool = True, reflect: bool = False
    ) -> PitSeries:
        """available_at > d 값을 반드시 바꾼다. d 이하 관측은 그대로 둔다(누수 가드용).

        M = max(1, max|tail|), a = 행 순서로 마지막 유지값(유지값이 없으면 꼬리 첫 값)이다.
        - 수준(log=False): new = reversed_tail * factor + M — 뒤집고 배율을 곱하고 위로 민다.
        - 수준 반전(log=False, reflect=True): new = a − (reversed_tail − a) * factor − M — a를 축으로
          부호를 뒤집고 배율을 곱하고 아래로 민다. 방향(다음 변화의 부호)에 기대는 누수를 드러낸다.
        - 로그(log=True, 기본값): 로그 수익률 new = -factor * reversed_ret + 0.05, 마지막 유지값에서 다시
          쌓는다. 수익률 부호가 이미 뒤집히므로 reflect=True와 함께 쓰면 ValueError다 — 반전은 log=False를
          명시해 쓴다. 행 순서가 곧 공표 순서여야 한다(다중 빈티지 시계열은 log=False).
        꼬리가 바뀌지 않으면 ValueError다.
        """
        if log and reflect:
            raise ValueError(f"{self.series_id}: reflect=True는 수준 교란(log=False)에서만 쓴다")
        obs = self.obs.copy()
        tail = (obs["available_at"] > pd.Timestamp(d)).to_numpy()
        if not tail.any():
            return PitSeries(self.series_id, obs)
        values = obs["value"].to_numpy(copy=True)
        tail_vals = values[tail]
        head_n = int((~tail).sum())
        if log:
            if not obs["available_at"].is_monotonic_increasing:
                raise ValueError(f"{self.series_id}: log=True는 available_at이 비감소여야 한다")
            if (tail_vals <= 0).any() or (head_n and values[head_n - 1] <= 0):
                raise ValueError("log=True는 양수 값만 다룬다")
            base = values[head_n - 1] if head_n else tail_vals[0]
            seq = np.concatenate([[base], tail_vals]) if head_n else tail_vals
            rets = np.diff(np.log(seq))
            if not head_n:
                rets = np.concatenate([[0.0], rets])
            new_rets = -factor * rets[::-1] + 0.05
            new_tail = base * np.exp(np.cumsum(new_rets))
        else:
            shift = max(1.0, float(np.abs(tail_vals).max()))
            if reflect:
                # 다중 빈티지는 행 순서에서 유지 행과 꼬리 행이 섞일 수 있다 — 유지 행 가운데 마지막 값
                anchor = values[~tail][-1] if head_n else tail_vals[0]
                new_tail = anchor - (tail_vals[::-1] - anchor) * factor - shift
            else:
                new_tail = tail_vals[::-1] * factor + shift
        if np.array_equal(new_tail, tail_vals):
            raise ValueError(f"{self.series_id}: 교란이 꼬리를 바꾸지 못했다")
        values[tail] = new_tail
        obs["value"] = values
        return PitSeries(self.series_id, obs)

    def last_ref_period(self) -> pd.Timestamp | None:
        if self.obs.empty:
            return None
        return pd.Timestamp(self.obs["ref_period"].max())


def single_vintage_obs(series: PitSeries) -> pd.DataFrame:
    """ref_period마다 빈티지가 하나인 관측(시장 종가 등)을 (ref_period, available_at) 순으로 돌려준다.

    빈티지가 둘 이상인 ref_period가 있으면 ValueError다 — 마지막 빈티지를 고르면 판정 시각(첫 빈티지의
    available_at) 뒤에 나온 값을 그 판정에 쓰게 된다.
    """
    obs = series.obs.sort_values(["ref_period", "available_at"], kind="mergesort")
    repeated = obs["ref_period"].duplicated()
    if repeated.any():
        first = pd.Timestamp(obs.loc[repeated, "ref_period"].iloc[0]).date()
        raise ValueError(
            f"{series.series_id}: 시장 종가는 ref_period마다 빈티지 하나여야 한다 — "
            f"빈티지가 둘 이상인 ref_period {int(repeated.sum())}개(첫 {first})"
        )
    return obs
