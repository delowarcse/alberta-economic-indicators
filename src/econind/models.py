"""Forecast models. Each takes a series on its model scale (log or level) and
returns point forecasts and a prediction interval for steps 1..h.

seasonal_naive  next year's month equals this year's: the benchmark every
                other model is scored against
naive           the last value carries forward (random walk); for a
                seasonally adjusted series this is often the harder benchmark
ets             exponential smoothing with a damped additive trend, plus
                additive seasonality for unadjusted series
sarima          ARIMA(1,1,1), with a seasonal (0,1,1) part for unadjusted
                series and a drift term for adjusted quantities
regression      direct regression of the year-over-year change h months ahead
                on the current year-over-year change, its latest monthly
                move, and the year-over-year change of each driver series

The orders are fixed rather than searched at each origin, so a backtest
measures one method, not a different model every month.
"""

from __future__ import annotations

import math
import warnings

import numpy as np
import pandas as pd
from scipy.stats import norm

from .config import Series

FORECAST_COLUMNS = ["step", "mean", "lo", "hi"]


def _frame(mean, lo, hi) -> pd.DataFrame:
    h = len(mean)
    return pd.DataFrame({"step": np.arange(1, h + 1), "mean": mean, "lo": lo, "hi": hi})[FORECAST_COLUMNS]


def seasonal_naive(z: pd.Series, h: int, coverage: float) -> pd.DataFrame:
    m = 12
    x = z.to_numpy()
    resid = x[m:] - x[:-m]
    sigma = np.std(resid, ddof=1)
    q = norm.ppf(0.5 + coverage / 2)
    mean = np.array([x[len(x) - m + (k - 1) % m] for k in range(1, h + 1)])
    se = np.array([sigma * math.sqrt((k - 1) // m + 1) for k in range(1, h + 1)])
    return _frame(mean, mean - q * se, mean + q * se)


def naive(z: pd.Series, h: int, coverage: float) -> pd.DataFrame:
    x = z.to_numpy()
    sigma = np.std(np.diff(x), ddof=1)
    q = norm.ppf(0.5 + coverage / 2)
    mean = np.full(h, x[-1])
    se = sigma * np.sqrt(np.arange(1, h + 1))
    return _frame(mean, mean - q * se, mean + q * se)


def ets(z: pd.Series, h: int, coverage: float, seasonal: bool) -> pd.DataFrame:
    from statsmodels.tsa.exponential_smoothing.ets import ETSModel

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        model = ETSModel(
            z,
            error="add",
            trend="add",
            damped_trend=True,
            seasonal="add" if seasonal else None,
            seasonal_periods=12 if seasonal else None,
        )
        res = model.fit(disp=False, maxiter=200)
        pred = res.get_prediction(start=len(z), end=len(z) + h - 1).summary_frame(alpha=1 - coverage)
    return _frame(pred["mean"].to_numpy(), pred["pi_lower"].to_numpy(), pred["pi_upper"].to_numpy())


def sarima(z: pd.Series, h: int, coverage: float, seasonal: bool, drift: bool) -> pd.DataFrame:
    from statsmodels.tsa.arima.model import ARIMA

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        model = ARIMA(
            z,
            order=(1, 1, 1),
            seasonal_order=(0, 1, 1, 12) if seasonal else (0, 0, 0, 0),
            # With a seasonal difference the drift is already absorbed.
            trend="t" if (drift and not seasonal) else "n",
        )
        res = model.fit()
        fc = res.get_forecast(h).summary_frame(alpha=1 - coverage)
    return _frame(fc["mean"].to_numpy(), fc["mean_ci_lower"].to_numpy(), fc["mean_ci_upper"].to_numpy())


def driver_shift(lag_target: int, lag_driver: int) -> int:
    """Months a driver must be held back so it was published by the time the target was.

    A forecast from origin T is made when month T of the target comes out.
    A driver published later than the target is used only up to the last
    month that was out by then.
    """
    return max(0, math.ceil((lag_driver - lag_target) / 30))


def regression_features(z: pd.Series, drivers: dict[str, pd.Series]) -> pd.DataFrame:
    g12 = z - z.shift(12)
    feats = {"g12": g12, "dg12": g12 - g12.shift(1)}
    for name, x in drivers.items():
        feats[f"x12_{name}"] = (x - x.shift(12)).reindex(z.index)
    return pd.DataFrame(feats)


def regression(
    z: pd.Series,
    h: int,
    coverage: float,
    drivers: dict[str, pd.Series] | None = None,
) -> pd.DataFrame:
    """Direct forecast of the year-over-year change at each step, mapped back to the level.

    z_{T+k} = z_{T+k-12} + predicted year-over-year change, which needs k <= 12.
    A separate least-squares fit per step avoids having to forecast the drivers.
    """
    if h > 12:
        raise ValueError("the regression model forecasts at most 12 months ahead")
    drivers = drivers or {}
    X = regression_features(z, drivers)
    g12 = z - z.shift(12)
    q = norm.ppf(0.5 + coverage / 2)
    x_now = X.iloc[-1]
    if x_now.isna().any():
        # A driver with no value at the origin cannot be used; fall back to own lags.
        X = X[["g12", "dg12"]]
        x_now = X.iloc[-1]
    zv = z.to_numpy()
    means, los, his = [], [], []
    for k in range(1, h + 1):
        target = g12.shift(-k)
        data = pd.concat([target.rename("y"), X], axis=1).dropna()
        A = np.column_stack([np.ones(len(data)), data.drop(columns="y").to_numpy()])
        y = data["y"].to_numpy()
        if len(y) < A.shape[1] + 12:
            raise ValueError("not enough history for the regression model")
        beta, *_ = np.linalg.lstsq(A, y, rcond=None)
        resid = y - A @ beta
        sigma = np.std(resid, ddof=A.shape[1])
        pred = float(np.r_[1.0, x_now.to_numpy()] @ beta)
        base = zv[len(zv) - 12 + k - 1]
        means.append(base + pred)
        los.append(base + pred - q * sigma)
        his.append(base + pred + q * sigma)
    return _frame(np.array(means), np.array(los), np.array(his))


def run_model(
    name: str,
    z: pd.Series,
    s: Series,
    h: int,
    coverage: float,
    drivers: dict[str, pd.Series] | None = None,
) -> pd.DataFrame:
    seasonal = not s.seasonally_adjusted
    if name == "seasonal_naive":
        return seasonal_naive(z, h, coverage)
    if name == "naive":
        return naive(z, h, coverage)
    if name == "ets":
        return ets(z, h, coverage, seasonal)
    if name == "sarima":
        return sarima(z, h, coverage, seasonal, drift=s.transform == "log")
    if name == "regression":
        return regression(z, h, coverage, drivers)
    raise ValueError(f"unknown model {name!r}")
