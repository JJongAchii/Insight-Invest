import numpy as np
import pandas as pd


def to_pri_return(price_df: pd.DataFrame) -> pd.DataFrame:
    """calculate price return of asset price dataframe

    Args:
        price_df (pd.DataFrame): _description_

    Returns:
        pd.DataFrame: price return of asset
    """
    return price_df.pct_change()


def to_log_return(price_df: pd.DataFrame) -> pd.DataFrame:
    """calculate logrithmic return of asset price dataframe

    Args:
        price_df (pd.DataFrame): _description_

    Returns:
        pd.DataFrame: logrithmic return of asset
    """
    return to_pri_return(price_df=price_df).apply(np.log1p)


def numofyears(price_df: pd.DataFrame) -> pd.Series:
    """_summary_

    Args:
        price_df (pd.DataFrame): _description_

    Returns:
        pd.Series: _description_
    """

    return price_df.count() / 252


def ann_factor(price_df: pd.DataFrame) -> pd.Series:
    """calculate annualization factor for price dataframe.

    Args:
        price_df (pd.DataFrame): _description_

    Returns:
        pd.Series: annualization factor.
    """
    return price_df.count() / numofyears(price_df=price_df)


def cum_returns(price_df: pd.DataFrame) -> pd.Series:
    """calculate cumulative returns of price dataframe.

    Args:
        price_df (pd.DataFrame): _description_

    Returns:
        pd.Series: cumulative return
    """
    return to_pri_return(price_df=price_df).add(1).prod()


def ann_returns(price_df: pd.DataFrame) -> pd.Series:
    return cum_returns(price_df=price_df) ** (1 / numofyears(price_df=price_df)) - 1


def ann_variances(price_df: pd.DataFrame) -> pd.Series:
    return to_pri_return(price_df=price_df).var() * ann_factor(price_df=price_df)


def ann_volatilities(price_df: pd.DataFrame) -> pd.Series:
    return ann_variances(price_df=price_df) ** 0.5


def ann_semi_variances(price_df: pd.DataFrame) -> pd.Series:
    """연환산 하방 분산 — 기준 0(sharpe_ratios와 같은 무위험 0) 아래로 벗어난 몫만 제곱해 평균한다.

    0 이상인 날은 버리지 않고 0으로 넣어 전체 관측 수로 나눈다(하방 편차의 정의).
    연환산은 ann_variances와 같은 ann_factor를 쓴다.
    """
    pri_return_df = to_pri_return(price_df=price_df)
    shortfall = pri_return_df.clip(upper=0.0)
    return (shortfall**2).mean() * ann_factor(price_df=price_df)


def ann_semi_volatilies(price_df: pd.DataFrame) -> pd.Series:
    return ann_semi_variances(price_df=price_df) ** 0.5


def to_drawdown(price_df: pd.DataFrame) -> pd.DataFrame:
    return price_df / price_df.expanding().max() - 1


def max_drawdowns(price_df: pd.DataFrame) -> pd.Series:
    return to_drawdown(price_df=price_df).min()


def expected_returns(price_df: pd.DataFrame, method: str = "empirical") -> pd.Series:

    if method.lower() == "empirical":
        return ann_returns(price_df=price_df)
    raise ValueError(f"method {method} is not supported.")


def covariance_matrix(price_df: pd.DataFrame, method: str = "empirical", **kwargs) -> pd.DataFrame:

    if method.lower() == "empirical":
        return to_pri_return(price_df=price_df).cov() * ann_factor(price_df=price_df)
    if method.lower() == "exponential":
        return to_pri_return(price_df=price_df).ewm(**kwargs).cov().unstack().iloc[
            -1
        ].unstack() * ann_factor(price_df=price_df)
    raise ValueError(f"method {method} is not supported.")


def sharpe_ratios(price_df: pd.DataFrame, risk_free: float = 0.0) -> pd.Series:

    # return (ann_returns(price_df=price_df) - risk_free) / ann_volatilities(
    #     price_df=price_df
    # )
    return (
        to_pri_return(price_df=price_df).mean()
        / to_pri_return(price_df=price_df).std()
        * (252**0.5)
    )


def sortino_ratios(price_df: pd.DataFrame) -> pd.Series:
    """sharpe_ratios와 같은 분자(일평균 수익, 무위험 0)·같은 연환산(√252)에 분모만 하방 편차(기준 0).

    두 비율의 차이가 분모(전체 변동 대 하방 변동)에서만 나오게 한다 — 분자를 연복리(CAGR)로 두면
    같은 전략의 샤프와 소르티노 차이에 수익 정의 차이가 섞인다.
    """
    pri_return_df = to_pri_return(price_df=price_df)
    downside = (pri_return_df.clip(upper=0.0) ** 2).mean() ** 0.5
    return pri_return_df.mean() / downside * (252**0.5)


def omega_ratios(price_df: pd.DataFrame, required_retrun: float = 0.0) -> pd.Series:

    period_rr = (1 + required_retrun) ** (1 / numofyears(price_df=price_df)) - 1
    pri_return_df = to_pri_return(price_df=price_df)
    # 분모는 하방 편차의 절대값 — abs 없이는 오메가가 음수로 나온다
    return (
        pri_return_df[pri_return_df >= period_rr].sum()
        / pri_return_df[pri_return_df < period_rr].sum().abs()
    )


def calmar_ratio(price_df: pd.DataFrame) -> pd.Series:

    return ann_returns(price_df=price_df) / abs(max_drawdowns(price_df=price_df))


def tail_ratio(price_df: pd.DataFrame, alpha: float = 0.05) -> pd.Series:

    pri_return_df = to_pri_return(price_df=price_df)
    return pri_return_df.quantile(q=alpha) / pri_return_df.quantile(q=1 - alpha)


def skewness(price_df: pd.DataFrame) -> pd.Series:
    return to_pri_return(price_df=price_df).skew()


def kurtosis(price_df: pd.DataFrame) -> pd.Series:
    return to_pri_return(price_df=price_df).kurt()


def value_at_risk(price_df: pd.DataFrame, alpha: float = 0.05) -> pd.Series:
    return to_pri_return(price_df=price_df).quantile(q=alpha)


def expected_shortfall(price_df: pd.DataFrame, alpha: float = 0.05) -> pd.Series:

    var = value_at_risk(price_df=price_df, alpha=alpha)
    pri_return_df = to_pri_return(price_df=price_df)
    return pri_return_df[pri_return_df <= var].mean()


def conditional_value_at_risk(price_df: pd.DataFrame, alpha: float = 0.05) -> pd.Series:
    return expected_shortfall(price_df=price_df, alpha=alpha)
