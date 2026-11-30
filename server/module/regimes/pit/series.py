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

    def perturb_after(self, d: pd.Timestamp, factor: float = 5.0, log: bool = True) -> PitSeries:
        """available_at > d 값을 반드시 바꾼다. d 이하 관측은 그대로 둔다(누수 가드용).

        level(log=False): new = reversed_tail * factor + max(1, max|tail|)
        log=True: 로그 수익률 new = -factor * reversed_ret + 0.05, 마지막 유지값에서 다시 쌓는다.
        log=True는 행 순서가 곧 공표 순서여야 한다(다중 빈티지 시계열은 log=False).
        """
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
            new_tail = tail_vals[::-1] * factor + max(1.0, float(np.abs(tail_vals).max()))
        if np.array_equal(new_tail, tail_vals):
            raise ValueError(f"{self.series_id}: 교란이 꼬리를 바꾸지 못했다")
        values[tail] = new_tail
        obs["value"] = values
        return PitSeries(self.series_id, obs)

    def last_ref_period(self) -> pd.Timestamp | None:
        if self.obs.empty:
            return None
        return pd.Timestamp(self.obs["ref_period"].max())
