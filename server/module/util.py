from datetime import date
from typing import Optional, Tuple, Union

import pandas as pd
import polars as pl

from . import metrics


def resample_data(price: pd.DataFrame, freq: str = "M", type: str = "head") -> pd.DataFrame:
    """
    Resample daily price data to monthly, quarterly or yearly frequency.

    Uses Polars internally for better performance on large datasets.

    Args:
        price: Daily price DataFrame (index: date, columns: tickers)
        freq: Frequency - "M" for monthly, "Q" for quarterly, "Y" for yearly
        type: "head" for first day of period, "tail" for last day

    Returns:
        Resampled DataFrame with first/last day of each period
    """
    # Convert pandas to polars (reset index to get date as column)
    df_reset = price.reset_index()
    date_col = df_reset.columns[0]  # Get the date column name (could be 'index' or other)
    pl_df = pl.from_pandas(df_reset)

    # Rename date column for consistency
    pl_df = pl_df.rename({date_col: "trade_date"})

    # Ensure trade_date is Date type
    if pl_df["trade_date"].dtype == pl.String:
        pl_df = pl_df.with_columns(pl.col("trade_date").str.to_date())
    elif pl_df["trade_date"].dtype == pl.Datetime:
        pl_df = pl_df.with_columns(pl.col("trade_date").dt.date())

    # Add year and month columns for grouping
    pl_df = pl_df.with_columns(
        [
            pl.col("trade_date").dt.year().alias("_year"),
            pl.col("trade_date").dt.month().alias("_month"),
        ]
    )

    # Get first or last row per year-month group
    if type == "head":
        res_df = pl_df.group_by(["_year", "_month"]).first().sort("trade_date")
    elif type == "tail":
        res_df = pl_df.group_by(["_year", "_month"]).last().sort("trade_date")
    else:
        raise ValueError(f"type must be 'head' or 'tail', got '{type}'")

    # Handle quarterly frequency: first/last row per year+quarter
    if freq == "Q":
        max_date_row = res_df.tail(1)  # Keep last row (analogous to "Y")
        if type == "head":
            res_df = res_df.filter(pl.col("_month").is_in([1, 4, 7, 10]))
        elif type == "tail":
            res_df = res_df.filter(pl.col("_month").is_in([3, 6, 9, 12]))
        # Concat max_date_row if not already included
        res_df = pl.concat([res_df, max_date_row]).unique(subset=["trade_date"]).sort("trade_date")

    # Handle yearly frequency
    if freq == "Y":
        max_date_row = res_df.tail(1)  # Keep last row
        if type == "head":
            res_df = res_df.filter(pl.col("_month") == 1)
        elif type == "tail":
            res_df = res_df.filter(pl.col("_month") == 12)
        # Concat max_date_row if not already included
        res_df = pl.concat([res_df, max_date_row]).unique(subset=["trade_date"]).sort("trade_date")

    res_df = res_df.drop(["_year", "_month"])

    # Convert back to pandas and restore original index structure
    res_pd = res_df.to_pandas()
    res_pd = res_pd.set_index("trade_date")
    res_pd.index = pd.to_datetime(res_pd.index)

    return res_pd


def truncate_to_common_history(price: pd.DataFrame) -> pd.DataFrame:
    """전 컬럼에 가격이 존재하는 마지막 날짜까지로 패널을 절단한다.

    일부 자산의 시세가 중간에 끊기면(US 아카이브 동결 등) calculate_nav의
    NaN-skip 합산(weighted_returns.sum(axis=1))이 그 자산 가치를 0으로 만들어,
    NAV가 단절 시점에 동결 비중만큼 거짓 급락한다 (2026-08 실측: 동결 3/4
    유니버스 -75.1%). 커브가 짧은 쪽에 맞춰 끝나는 것이 정직하다 — 호출부는
    절단된 as_of를 그대로 노출해 stale함이 보이게 한다.
    """
    ends = [col.last_valid_index() for _, col in price.items()]
    ends = [e for e in ends if e is not None]
    if not ends:
        return price.iloc[0:0]
    return price.loc[: min(ends)]


def calculate_nav(
    weight: pd.DataFrame,
    price: Optional[pd.DataFrame] = None,
    start_date: Optional[Union[str, pd.Timestamp]] = None,
    end_date: Optional[Union[str, pd.Timestamp]] = None,
    cost_bps: float = 0.0,
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """
    Calculate the net asset value (NAV) and portfolio holdings
    based on the provided weight DataFrame and price data.

    Transaction costs:
        At each rebalance, turnover is measured as Σ|target_w − drifted_w| over the
        union of old/new tickers (drifted weights come from letting the previous
        target weights drift with prices; 0 for newly added tickers, target 0 for
        dropped tickers). The very first rebalance starts from all-cash, so
        turnover = Σ|target_w|. The cost fraction applied is
        turnover × cost_bps / 10_000 — i.e. `cost_bps` is charged per traded leg,
        and both buys and sells are counted inside Σ|Δw| (a full switch from one
        asset to another has turnover 2). NAV is reduced at the rebalance point
        BEFORE the new interval compounds, so the NAV series point at the
        rebalance date reflects the post-cost value.

    With cost_bps=0 the result is identical to the legacy cost-free loop.

    Args:
        weight (pd.DataFrame): DataFrame containing the portfolio weights with tickers as columns and dates as index.
        price (Optional[pd.DataFrame], optional): DataFrame containing the price data. Must be provided.
        start_date (Optional[Union[str, pd.Timestamp]], optional): Start date of the analysis. Defaults to the earliest date in the weight DataFrame.
        end_date (Optional[Union[str, pd.Timestamp]], optional): End date of the analysis. Defaults to the latest date in the price data.
        cost_bps (float, optional): Transaction cost in basis points per traded leg. Defaults to 0.

    Returns:
        Tuple[pd.DataFrame, pd.DataFrame]: A tuple containing the portfolio holdings (book) DataFrame and the NAV (nav) DataFrame.
    """
    if price is None:
        raise ValueError("Price data must be provided.")

    # Ensure the ticker symbols are strings with leading zeros if necessary
    weight.columns = [
        str(column).zfill(6) if isinstance(column, int) else str(column)
        for column in weight.columns
    ]

    # Convert indices to datetime
    weight.index = pd.to_datetime(weight.index)
    price.index = pd.to_datetime(price.index)

    # Determine start and end dates
    start_date = pd.to_datetime(start_date or weight.index.min())
    end_date = pd.to_datetime(end_date or price.index.max())

    # Filter data based on the date range
    weight = weight.loc[start_date:end_date]
    price = price.loc[start_date:end_date]

    if weight.empty:
        raise ValueError("No weight data after filtering by dates.")
    if price.empty:
        raise ValueError("No price data after filtering by dates.")

    # Initialize NAV and book lists
    nav_list = [{"Date": start_date, "value": 1000}]
    book_list = []

    # Get sorted unique rebalancing dates
    rebal_dates = sorted(weight.index.unique())

    nav_value = 1000  # Initial NAV
    drifted_weights = pd.Series(dtype=float)  # All-cash before the first rebalance

    for i, rebal_date in enumerate(rebal_dates):
        # Get weights for the rebalancing date
        rebal_weights = weight.loc[rebal_date]
        if isinstance(rebal_weights, pd.DataFrame):
            rebal_weights = rebal_weights.mean()  # Average weights if multiple entries
        rebal_weights = rebal_weights.dropna()

        # Determine the next rebalancing date
        next_rebal = rebal_dates[i + 1] if i + 1 < len(rebal_dates) else end_date

        # Slice price data between rebalancing dates
        price_slice = price.loc[rebal_date:next_rebal, rebal_weights.index]
        if price_slice.empty:
            continue

        # 보유 자산의 시세가 구간 중간에 끊기면(US 아카이브 동결 등) 커브를
        # 거기서 끝낸다 — 아래 NaN-skip 합산(weighted_returns.sum)이 그 자산
        # 가치를 0으로 만들어 NAV가 동결 비중만큼 거짓 급락하기 때문
        # (2026-08 실측: 동결 3/4 유니버스 -75.1%). 미보유 자산의 단절은
        # rebal_weights.index 슬라이스 밖이라 커브에 영향이 없다.
        clipped = truncate_to_common_history(price_slice)
        stop_early = len(clipped) < len(price_slice)
        # 중간에 빠진 날은 앞날 값으로 잇는다 — 두면 그날 그 종목의 값이 0이 된다
        price_slice = clipped.ffill()
        if price_slice.empty:
            break

        # Transaction cost: turnover over the union of old/new tickers
        if cost_bps:
            union = rebal_weights.index.union(drifted_weights.index)
            turnover = (
                (
                    rebal_weights.reindex(union, fill_value=0.0)
                    - drifted_weights.reindex(union, fill_value=0.0)
                )
                .abs()
                .sum()
            )
            cost_fraction = turnover * cost_bps / 10_000
            if cost_fraction:
                nav_value = nav_value * (1 - cost_fraction)
                # The NAV point at the rebalance date reflects the post-cost value
                if nav_list and nav_list[-1]["Date"] == rebal_date:
                    nav_list[-1]["value"] = nav_value
                else:
                    nav_list.append({"Date": rebal_date, "value": nav_value})

        # Calculate price relatives
        price_returns = price_slice.div(price_slice.iloc[0])

        # Calculate weighted returns
        weighted_returns = price_returns.multiply(rebal_weights, axis=1)

        # Calculate cash position
        cash = nav_value * (1 - rebal_weights.sum())

        # Calculate portfolio values
        portfolio_values = nav_value * weighted_returns.sum(axis=1) + cash

        # Drifted weights at the interval end (0 for tickers not held):
        # asset_values_i = nav_start * w_i * price_rel_end_i; drifted_w_i = asset_values_i / nav_end
        nav_end = portfolio_values.iloc[-1]
        if nav_end != 0:
            drifted_weights = nav_value * weighted_returns.iloc[-1] / nav_end
        else:
            drifted_weights = pd.Series(dtype=float)

        # Update NAV list
        nav_value = nav_end
        nav_list.extend(
            [{"Date": date, "value": val} for date, val in portfolio_values.iloc[1:].items()]
        )

        # Calculate weights over time
        weights_over_time = weighted_returns.div(weighted_returns.sum(axis=1), axis=0).iloc[:-1]
        weights_stacked = weights_over_time.stack().reset_index()
        weights_stacked.columns = ["Date", "ticker", "weights"]
        book_list.append(weights_stacked)

        if stop_early:
            break  # 이후 구간은 보유 자산 시세 부재로 계산 불가 — 정직하게 종료

    # Combine all weights and NAV data
    book = pd.concat(book_list, ignore_index=True).set_index("Date")
    nav = pd.DataFrame(nav_list).drop_duplicates("Date").set_index("Date")

    return book, nav


def result_metrics(nav: Union[pd.DataFrame, pd.Series]) -> pd.Series:
    """
    Display the performance metrics calculated from the provided DataFrame.

    Args:
        nav (pd.DataFrame | pd.Series): The net asset values (NAV) data.
    """
    if isinstance(nav, pd.Series):
        nav = nav.to_frame(name="value")

    ann_returns = metrics.ann_returns(nav)
    ann_volatilities = metrics.ann_volatilities(nav)
    sharpe_ratios = metrics.sharpe_ratios(nav)
    max_drawdowns = metrics.max_drawdowns(nav)
    skewness = metrics.skewness(nav)
    kurtosis = metrics.kurtosis(nav)
    value_at_risk = metrics.value_at_risk(nav)
    conditional_value_at_risk = metrics.conditional_value_at_risk(nav)
    sortino_ratios = metrics.sortino_ratios(nav)
    calmar_ratio = metrics.calmar_ratio(nav)
    omega_ratios = metrics.omega_ratios(nav)

    # Prepare the data as a dict with numeric values (formatting done on frontend)
    data = {
        "ann_returns": round(ann_returns.values[0] * 100, 2),
        "ann_volatilities": round(ann_volatilities.values[0] * 100, 2),
        "sharpe_ratios": round(sharpe_ratios.values[0], 2),
        "max_drawdowns": round(max_drawdowns.values[0] * 100, 2),
        "skewness": round(skewness.values[0], 2),
        "kurtosis": round(kurtosis.values[0], 2),
        "value_at_risk": round(value_at_risk.values[0] * 100, 2),
        "conditional_value_at_risk": round(conditional_value_at_risk.values[0] * 100, 2),
        "sortino_ratios": round(sortino_ratios.values[0], 2),
        "calmar_ratio": round(calmar_ratio.values[0], 2),
        "omega_ratios": round(omega_ratios.values[0], 2),
    }

    # Convert to Series
    metrics_series = pd.Series(data)

    return metrics_series


def backtest_result(
    weight: pd.DataFrame,
    price: pd.DataFrame,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    cost_bps: float = 0.0,
) -> Tuple[pd.DataFrame, pd.Series, pd.Series]:
    """
    Run the NAV engine for a single strategy.

    Returns:
        book: drifted holdings over time (index Date, columns ticker/weights long form)
        nav: pd.Series named "value" indexed by date
        metrics: pd.Series of performance metrics
    """
    book, nav = calculate_nav(
        weight=weight, price=price, start_date=start_date, end_date=end_date, cost_bps=cost_bps
    )

    nav_series = nav["value"]
    nav_series.name = "value"

    metrics = result_metrics(nav=nav_series)

    return book, nav_series, metrics
