"""Rolling-origin backtests: every model is refit at each origin on data up to
that month only, and scored on what happened next.

Scores, per series, model and horizon
  MASE      mean absolute error divided by the in-sample mean absolute error
            of the seasonal naive method on the same training window
            (Hyndman and Koehler 2006). Below 1 means better than a seasonal
            naive forecast would have been in-sample.
  rel_mae   the model's MAE over the seasonal naive MAE on the same targets:
            the out-of-sample skill against the benchmark. Below 1 beats it.
  coverage  share of actuals inside the prediction interval; compare with
            the nominal level (80 percent by default).

The model for each series is chosen by backtest MASE averaged over the
horizons, never by in-sample fit.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable

import numpy as np
import pandas as pd

from .config import Config
from .models import driver_shift, run_model
from .panel import series_values, transform, untransform

log = logging.getLogger(__name__)

ERROR_COLUMNS = [
    "series_id",
    "model",
    "origin",
    "horizon",
    "target_period",
    "actual",
    "forecast",
    "lo",
    "hi",
    "scale",
    "abs_error",
    "scaled_error",
    "covered",
]


def driver_inputs(
    config: Config, obs: pd.DataFrame, series_id: str, lags: dict[str, int]
) -> dict[str, pd.Series]:
    """Driver series on their model scale, shifted so each value was public when the target month was."""
    s = config.get(series_id)
    out = {}
    for d in s.drivers:
        ds = config.get(d)
        x = transform(series_values(obs, d), ds)
        out[d] = x.shift(driver_shift(lags[series_id], lags[d]))
    return out


def origins_for(z: pd.Series, n_origins: int, min_train: int) -> list[pd.Timestamp]:
    idx = z.index
    # The last origin is the month before the latest, so it has at least a 1-step actual.
    cands = idx[min_train - 1 : len(idx) - 1]
    return list(cands[-n_origins:])


def backtest_series(
    config: Config,
    obs: pd.DataFrame,
    series_id: str,
    lags: dict[str, int],
    progress: Callable[[str], None] | None = None,
) -> tuple[pd.DataFrame, list[dict]]:
    s = config.get(series_id)
    bt = config.backtest
    values = series_values(obs, series_id).dropna()
    values = values.asfreq("MS").interpolate(limit_area="inside")
    z = transform(values, s)
    drivers = driver_inputs(config, obs, series_id, lags)
    hmax = max(bt.horizons)
    rows, failures = [], []
    origins = origins_for(z, bt.origins, bt.min_train)
    for origin in origins:
        train = z.loc[:origin].tail(bt.max_train)
        y_train = values.loc[train.index]
        # Seasonal naive in-sample MAE on the original scale: the MASE denominator.
        scale = float(np.mean(np.abs(y_train.to_numpy()[12:] - y_train.to_numpy()[:-12])))
        drv = {k: v.loc[:origin] for k, v in drivers.items()}
        for model in bt.models:
            try:
                fc = run_model(model, train, s, hmax, bt.coverage, drv)
            except Exception as err:  # noqa: BLE001 - a failed fit is recorded, not fatal
                failures.append(
                    {
                        "series_id": series_id,
                        "model": model,
                        "origin": origin.strftime("%Y-%m"),
                        "error": str(err)[:200],
                    }
                )
                continue
            for h in bt.horizons:
                target = origin + pd.DateOffset(months=h)
                if target not in values.index:
                    continue
                f = fc.iloc[h - 1]
                actual = float(values.loc[target])
                point = float(untransform(f["mean"], s))
                lo, hi = float(untransform(f["lo"], s)), float(untransform(f["hi"], s))
                err = abs(actual - point)
                rows.append(
                    {
                        "series_id": series_id,
                        "model": model,
                        "origin": origin,
                        "horizon": h,
                        "target_period": target,
                        "actual": actual,
                        "forecast": point,
                        "lo": lo,
                        "hi": hi,
                        "scale": scale,
                        "abs_error": err,
                        "scaled_error": err / scale if scale > 0 else np.nan,
                        "covered": bool(lo <= actual <= hi),
                    }
                )
        if progress:
            progress(f"{series_id} {origin:%Y-%m}")
    return pd.DataFrame(rows, columns=ERROR_COLUMNS), failures


def run_backtests(
    config: Config,
    obs: pd.DataFrame,
    lags: dict[str, int],
    series_ids: list[str] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    frames, failures = [], []
    for s in config.series:
        if series_ids and s.id not in series_ids:
            continue
        t0 = time.perf_counter()
        errs, fails = backtest_series(config, obs, s.id, lags)
        log.info("backtest %s: %d forecasts in %.0fs", s.id, len(errs), time.perf_counter() - t0)
        frames.append(errs)
        failures += fails
    errors = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=ERROR_COLUMNS)
    return errors, pd.DataFrame(failures, columns=["series_id", "model", "origin", "error"])


def in_window(periods: pd.Series, window: tuple[str, str] | None) -> pd.Series:
    if window is None:
        return pd.Series(False, index=periods.index)
    lo, hi = pd.Period(window[0], "M").to_timestamp(), pd.Period(window[1], "M").to_timestamp()
    return (periods >= lo) & (periods <= hi)


def scoreboard(errors: pd.DataFrame, config: Config) -> pd.DataFrame:
    """One row per series, model, horizon and sample (all targets, or outside the excluded window)."""
    if errors.empty:
        return pd.DataFrame()
    e = errors.copy()
    e["excluded"] = in_window(e["target_period"], config.backtest.exclude)
    samples = {"all": e}
    if config.backtest.exclude:
        samples["excluding_window"] = e[~e["excluded"]]
    out = []
    for name, df in samples.items():
        g = df.groupby(["series_id", "model", "horizon"])
        sc = g.agg(
            n=("abs_error", "size"),
            mae=("abs_error", "mean"),
            mase=("scaled_error", "mean"),
            coverage=("covered", "mean"),
        ).reset_index()
        # Relative MAE on exactly the targets the benchmark also forecast.
        bench = df[df.model == "seasonal_naive"][["series_id", "horizon", "target_period", "abs_error"]]
        bench = bench.rename(columns={"abs_error": "bench_error"})
        paired = df.merge(bench, on=["series_id", "horizon", "target_period"])
        rel = paired.groupby(["series_id", "model", "horizon"]).apply(
            lambda x: (
                x["abs_error"].mean() / x["bench_error"].mean() if x["bench_error"].mean() > 0 else np.nan
            ),
            include_groups=False,
        )
        sc = sc.merge(rel.rename("rel_mae").reset_index(), on=["series_id", "model", "horizon"], how="left")
        sc.insert(0, "sample", name)
        out.append(sc)
    return pd.concat(out, ignore_index=True)


def select_models(board: pd.DataFrame) -> pd.DataFrame:
    """The model with the lowest MASE averaged over horizons, per series, on all targets."""
    if board.empty:
        return pd.DataFrame(columns=["series_id", "model", "mean_mase", "benchmark_mase", "beats_benchmark"])
    allb = board[board["sample"] == "all"]
    avg = allb.groupby(["series_id", "model"])["mase"].mean().reset_index(name="mean_mase")
    # A model must have been scored at every horizon to be chosen.
    full = allb.groupby(["series_id", "model"])["horizon"].nunique().reset_index(name="nh")
    avg = avg.merge(full, on=["series_id", "model"])
    avg = avg[avg["nh"] == avg.groupby("series_id")["nh"].transform("max")]
    best = avg.loc[avg.groupby("series_id")["mean_mase"].idxmin()][["series_id", "model", "mean_mase"]]
    bench = avg[avg.model == "seasonal_naive"][["series_id", "mean_mase"]].rename(
        columns={"mean_mase": "benchmark_mase"}
    )
    best = best.merge(bench, on="series_id", how="left")
    best["beats_benchmark"] = best["mean_mase"] < best["benchmark_mase"]
    return best.reset_index(drop=True)


FITTED = ("ets", "sarima", "regression")


def beat_table(board: pd.DataFrame) -> pd.DataFrame:
    """For each series and horizon: the best model and whether it beat the benchmarks out of sample.

    Seasonal naive is the benchmark named in the brief, but for a seasonally
    adjusted series it is easy to beat: last month's value (naive) is the
    harder test. So the table also reports the best fitted model (ETS, SARIMA
    or regression) against naive. At 12 months, naive and seasonal naive give
    the same forecast for an adjusted series, so a ratio of exactly 1 is a tie.
    """
    rows = []
    for sample, b in board.groupby("sample"):
        for (sid, h), g in b.groupby(["series_id", "horizon"]):
            others = g[g.model != "seasonal_naive"].dropna(subset=["rel_mae"])
            if others.empty:
                continue
            best = others.loc[others["rel_mae"].idxmin()]
            row = {
                "sample": sample,
                "series_id": sid,
                "horizon": h,
                "best_model": best["model"],
                "best_rel_mae": best["rel_mae"],
                "n": int(best["n"]),
                "beats_seasonal_naive": bool(best["rel_mae"] < 1),
                "models_beating": int((others["rel_mae"] < 1).sum()),
                "models_scored": len(others),
                "best_fitted_model": None,
                "fitted_vs_naive": np.nan,
                "fitted_beats_naive": None,
            }
            fitted = others[others.model.isin(FITTED)]
            naive = others[others.model == "naive"]
            if len(fitted) and len(naive) and naive["rel_mae"].iloc[0] > 0:
                bf = fitted.loc[fitted["rel_mae"].idxmin()]
                ratio = bf["rel_mae"] / naive["rel_mae"].iloc[0]
                row.update(
                    best_fitted_model=bf["model"], fitted_vs_naive=ratio, fitted_beats_naive=bool(ratio < 1)
                )
            rows.append(row)
    return pd.DataFrame(rows)
