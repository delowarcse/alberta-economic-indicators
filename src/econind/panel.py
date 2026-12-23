"""Turn the long observation table into monthly series ready for analysis."""

from __future__ import annotations

import numpy as np
import pandas as pd

from .config import Config, Series


def dedupe(obs: pd.DataFrame) -> pd.DataFrame:
    """One value per series and month. Where a source repeats a month, keep the last row received."""
    return obs.drop_duplicates(["series_id", "period"], keep="last").sort_values(["series_id", "period"])


def series_values(obs: pd.DataFrame, series_id: str) -> pd.Series:
    """A monthly series with a regular month-start index; months missing in the source become NaN."""
    o = dedupe(obs[obs.series_id == series_id]).dropna(subset=["value"])
    if o.empty:
        return pd.Series(dtype=float, name=series_id)
    s = pd.Series(o["value"].to_numpy(dtype=float), index=pd.DatetimeIndex(o["period"]), name=series_id)
    return s.asfreq("MS")


def wide(obs: pd.DataFrame, config: Config) -> pd.DataFrame:
    return pd.concat([series_values(obs, s.id) for s in config.series], axis=1).asfreq("MS")


def transform(values: pd.Series, s: Series) -> pd.Series:
    """The scale models work on: log for positive quantities, the level for rates."""
    if s.transform == "log":
        if (values.dropna() <= 0).any():
            raise ValueError(
                f"series {s.id!r} has zero or negative values; set transform: level in the catalogue"
            )
        return np.log(values)
    return values.astype(float)


def untransform(z, s: Series):
    return np.exp(z) if s.transform == "log" else z


def change(values: pd.Series, s: Series, lag: int) -> pd.Series:
    """Percent change for log series, change in points for level series (rates)."""
    if s.transform == "log":
        return (values / values.shift(lag) - 1.0) * 100.0
    return values - values.shift(lag)


def change_unit(s: Series) -> str:
    return "%" if s.transform == "log" else " pts"
