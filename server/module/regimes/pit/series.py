"""PitSeries — 참조기간·공표시각·값·품질을 가진 시점 시계열."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

_COLUMNS = ["ref_period", "available_at", "value", "quality"]


@dataclass(frozen=True)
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
        """available_at > d 값을 바꾼다. d 이하 관측은 그대로 둔다(누수 가드용)."""
        obs = self.obs.copy()
        tail = (obs["available_at"] > pd.Timestamp(d)).to_numpy()
        if not tail.any():
            return PitSeries(self.series_id, obs)
        values = obs["value"].to_numpy(copy=True)
        tail_vals = values[tail]
        head_n = int((~tail).sum())
        if log:
            if (tail_vals <= 0).any() or (head_n and values[head_n - 1] <= 0):
                raise ValueError("log=True는 양수 값만 다룬다")
            base = values[head_n - 1] if head_n else tail_vals[0]
            seq = np.concatenate([[base], tail_vals]) if head_n else tail_vals
            rets = np.diff(np.log(seq))
            if not head_n:
                rets = np.concatenate([[0.0], rets])
            new_rets = rets[::-1] * -factor
            values[tail] = base * np.exp(np.cumsum(new_rets))
        else:
            values[tail] = tail_vals[::-1] * factor
        obs["value"] = values
        return PitSeries(self.series_id, obs)

    def last_ref_period(self) -> pd.Timestamp | None:
        if self.obs.empty:
            return None
        return pd.Timestamp(self.obs["ref_period"].max())
