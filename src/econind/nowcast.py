"""Bridge-regression nowcasts of a slow series from series released earlier,
evaluated in pseudo-real time.

The nowcast for month m is made `days_after_month_end` days after m ends.
On that day:
  - an indicator is used for month m only if its publication lag is no
    longer than that many days; slower indicators are left out of the model;
  - the target's own latest known month is m-k, the most recent month whose
    release (month end plus the target's lag) had already happened, counting
    every month as 28 days so February never makes data look earlier than it was;
  - the regression is fitted only on months whose target value was already
    published.

Growth is the monthly change of the model-scale series (log difference for a
quantity) when the target is seasonally adjusted, or the year-over-year change
when it is not; indicators use the same kind of change as their target. The benchmark is an autoregression on the target's own latest known
growth, fitted on the same months, so the score shows what the indicators
add.

Pseudo-real time means today's published values arranged on the real
release calendar. Statistics Canada revises figures after release and the
earlier vintages are not replayed here, so scores may be a little better than
a forecaster would have seen at the time.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import norm

from .config import Config, NowcastTarget
from .panel import series_values, transform, untransform

CURRENT_COLUMNS = [
    "target",
    "period",
    "based_on_target_through",
    "indicators_used",
    "growth",
    "growth_lo",
    "growth_hi",
    "nowcast",
    "lo",
    "hi",
]

EVAL_COLUMNS = [
    "target",
    "period",
    "own_lag_months",
    "indicators_used",
    "actual_growth",
    "bridge_growth",
    "benchmark_growth",
]


def growth(config: Config, obs: pd.DataFrame, series_id: str, monthly: bool) -> pd.Series:
    """Monthly or year-over-year change on the model scale.

    Indicators take the same kind of change as their target, so a monthly
    move in the target is explained by monthly moves in the indicators.
    """
    s = config.get(series_id)
    z = transform(series_values(obs, series_id), s)
    return (z.diff(1) if monthly else z.diff(12)).rename(series_id)


def _inputs(
    config: Config, obs: pd.DataFrame, t: NowcastTarget, inds: list[str]
) -> tuple[pd.Series, pd.DataFrame]:
    monthly = config.get(t.target).seasonally_adjusted
    g_y = growth(config, obs, t.target, monthly)
    if not inds:
        return g_y, pd.DataFrame(index=g_y.index)
    return g_y, pd.concat([growth(config, obs, i, monthly) for i in inds], axis=1)


def own_lag_months(target_lag_days: int, days_after: int) -> int:
    """How many months back the target's latest published value is on nowcast day."""
    # Month m-k ended at least 28*k days before month m ended, plus the nowcast delay.
    k = 1
    while target_lag_days > days_after + 28 * k:
        k += 1
    return k


def usable_indicators(t: NowcastTarget, lags: dict[str, int]) -> list[str]:
    return [i for i in t.indicators if lags[i] <= t.days_after_month_end]


def _ols(X: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, float]:
    A = np.column_stack([np.ones(len(y)), X]) if X.size else np.ones((len(y), 1))
    beta, *_ = np.linalg.lstsq(A, y, rcond=None)
    resid = y - A @ beta
    dof = max(len(y) - A.shape[1], 1)
    return beta, float(np.sqrt(resid @ resid / dof))


def design(g_y: pd.Series, g_x: pd.DataFrame, k: int) -> pd.DataFrame:
    """Rows t: target growth at t, own growth at t-k, indicator growth at t."""
    return pd.concat([g_y.rename("y"), g_y.shift(k).rename("own"), g_x], axis=1, sort=True)


def fit_predict(
    d: pd.DataFrame, month: pd.Timestamp, k: int, indicators: list[str], min_train: int
) -> tuple[float, float, float, float] | None:
    """Bridge and benchmark nowcasts for `month`, trained only on months published by then."""
    known_until = month - pd.DateOffset(months=k)
    train = d.loc[:known_until].dropna(subset=["y", "own", *indicators])
    if len(train) < min_train or month not in d.index:
        return None
    row = d.loc[month]
    if pd.isna(row["own"]) or row[indicators].isna().any():
        return None
    y = train["y"].to_numpy()
    beta_b, sd_b = _ols(train[["own", *indicators]].to_numpy(), y)
    beta_a, sd_a = _ols(train[["own"]].to_numpy(), y)
    bridge = float(np.r_[1.0, row[["own", *indicators]].to_numpy(dtype=float)] @ beta_b)
    bench = float(np.r_[1.0, float(row["own"])] @ beta_a)
    return bridge, bench, sd_b, sd_a


def evaluate(config: Config, obs: pd.DataFrame, lags: dict[str, int], t: NowcastTarget) -> pd.DataFrame:
    inds = usable_indicators(t, lags)
    k = own_lag_months(lags[t.target], t.days_after_month_end)
    g_y, g_x = _inputs(config, obs, t, inds)
    d = design(g_y, g_x, k)
    months = g_y.dropna().index[-config.nowcast.evaluate_months :]
    rows = []
    for m in months:
        res = fit_predict(d, m, k, inds, config.nowcast.min_train)
        if res is None:
            continue
        rows.append(
            {
                "target": t.target,
                "period": m,
                "own_lag_months": k,
                "indicators_used": ",".join(inds),
                "actual_growth": float(g_y.loc[m]),
                "bridge_growth": res[0],
                "benchmark_growth": res[1],
            }
        )
    return pd.DataFrame(rows, columns=EVAL_COLUMNS)


def score(ev: pd.DataFrame, window: tuple[str, str] | None) -> pd.DataFrame:
    from .backtest import in_window

    if ev.empty:
        return pd.DataFrame()
    ev = ev.assign(excluded=in_window(ev["period"], window))
    out = []
    for sample, df in [("all", ev), ("excluding_window", ev[~ev["excluded"]])]:
        if window is None and sample != "all":
            continue
        for tgt, g in df.groupby("target"):
            eb = g["bridge_growth"] - g["actual_growth"]
            ea = g["benchmark_growth"] - g["actual_growth"]
            rmse_b, rmse_a = float(np.sqrt((eb**2).mean())), float(np.sqrt((ea**2).mean()))
            out.append(
                {
                    "sample": sample,
                    "target": tgt,
                    "n": len(g),
                    "first": g["period"].min().strftime("%Y-%m"),
                    "last": g["period"].max().strftime("%Y-%m"),
                    "indicators_used": g["indicators_used"].iloc[0],
                    "own_lag_months": int(g["own_lag_months"].iloc[0]),
                    # Growth is a log or level difference; x100 reads as percent or points.
                    "rmse_bridge": rmse_b * 100,
                    "rmse_benchmark": rmse_a * 100,
                    "relative_rmse": rmse_b / rmse_a if rmse_a > 0 else np.nan,
                    "mae_bridge": float(eb.abs().mean()) * 100,
                    "mae_benchmark": float(ea.abs().mean()) * 100,
                    "direction_hit_bridge": float(
                        (np.sign(g["bridge_growth"]) == np.sign(g["actual_growth"])).mean()
                    ),
                    "direction_hit_benchmark": float(
                        (np.sign(g["benchmark_growth"]) == np.sign(g["actual_growth"])).mean()
                    ),
                }
            )
    return pd.DataFrame(out)


def current(
    config: Config, obs: pd.DataFrame, lags: dict[str, int], t: NowcastTarget, coverage: float = 0.8
) -> pd.DataFrame:
    """Nowcasts for the months after the target's latest release where every indicator is out."""
    s = config.get(t.target)
    inds = usable_indicators(t, lags)
    g_y, g_x = _inputs(config, obs, t, inds)
    z = transform(series_values(obs, t.target), s).dropna()
    last = z.index.max()
    ind_last = g_x.dropna().index.max() if inds else last
    q = norm.ppf(0.5 + coverage / 2)
    rows = []
    m = last + pd.DateOffset(months=1)
    zhat = z.copy()
    # A later month builds on the earlier nowcast, so its uncertainty adds up.
    var = 0.0
    while m <= ind_last:
        k = (m.to_period("M") - last.to_period("M")).n
        d = design(g_y.reindex(g_y.index.union([m])), g_x.reindex(g_x.index.union([m])), k)
        res = fit_predict(d, m, k, inds, config.nowcast.min_train)
        if res is None:
            break
        g, _, sd, _ = res
        var += sd**2
        band = q * np.sqrt(var)
        base = zhat.loc[m - pd.DateOffset(months=1 if s.seasonally_adjusted else 12)]
        zm = base + g
        zhat.loc[m] = zm
        rows.append(
            {
                "target": t.target,
                "period": m.strftime("%Y-%m"),
                "based_on_target_through": last.strftime("%Y-%m"),
                "indicators_used": ",".join(inds),
                "growth": g * 100,
                "growth_lo": (g - q * sd) * 100,
                "growth_hi": (g + q * sd) * 100,
                "nowcast": float(untransform(zm, s)),
                "lo": float(untransform(zm - band, s)),
                "hi": float(untransform(zm + band, s)),
            }
        )
        m = m + pd.DateOffset(months=1)
    return pd.DataFrame(rows, columns=CURRENT_COLUMNS)
