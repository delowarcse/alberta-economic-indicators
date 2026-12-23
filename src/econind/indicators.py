"""Standard monthly indicators and each series' position against its own history.

For a quantity (log transform) changes are percent; for a rate (level
transform) they are percentage points, because "unemployment rose 3 percent"
is ambiguous and "rose 0.2 points" is not.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .config import Config, Series
from .panel import change, change_unit, series_values

MONTH = "%B %Y"


def series_indicators(values: pd.Series, s: Series) -> pd.DataFrame:
    v = values.dropna().asfreq("MS")
    avg3 = v.rolling(3).mean()
    df = pd.DataFrame(
        {
            "value": v,
            "mom": change(v, s, 1),
            "yoy": change(v, s, 12),
            "avg3": avg3,
            "yoy_avg3": change(avg3, s, 12),
        }
    )
    # Position of each month's year-over-year change among all months so far.
    yoy = df["yoy"]
    df["yoy_percentile"] = yoy.expanding().apply(
        lambda x: (x[:-1] < x[-1]).mean() * 100 if len(x) > 1 else np.nan, raw=True
    )
    mu, sd = yoy.expanding(24).mean(), yoy.expanding(24).std()
    df["yoy_z"] = (yoy - mu) / sd
    df.index.name = "period"
    return df


def _fmt(x: float, s: Series) -> str:
    if abs(x) >= 10000:
        return f"{x:,.0f}"
    return f"{x:,.1f}" if s.transform == "log" or abs(x) >= 10 else f"{x:.1f}"


def _direction(x: float, unit: str) -> str:
    if np.isnan(x):
        return "no comparison available"
    if abs(x) < 0.05:
        return "unchanged"
    word = "up" if x > 0 else "down"
    return f"{word} {abs(x):.1f}{'%' if unit == '%' else ' points'}"


def describe_latest(row: pd.Series, s: Series, start: pd.Timestamp) -> str:
    unit = change_unit(s).strip()
    period = pd.Timestamp(row.name)
    prev = period - pd.DateOffset(months=1)
    parts = [
        f"{s.name} was {_fmt(row['value'], s)} ({s.units}) in {period:{MONTH}}",
        f"{_direction(row['mom'], unit)} from {prev:%B}" if s.seasonally_adjusted else None,
        f"{_direction(row['yoy'], unit)} from a year earlier",
    ]
    text = ", ".join(p for p in parts if p) + "."
    if not s.seasonally_adjusted:
        text += " The series is not seasonally adjusted, so the year-over-year change is the one to read."
    pct = row.get("yoy_percentile")
    if pct is not None and not np.isnan(pct):
        text += f" That yearly change is larger than in {pct:.0f}% of months since {start + pd.DateOffset(months=12):%Y}."
    if s.rise_means != "neutral" and not np.isnan(row["yoy"]) and abs(row["yoy"]) >= 0.05:
        good = (row["yoy"] > 0) == (s.rise_means == "good")
        text += " Over the year this is " + ("a favourable" if good else "an unfavourable") + " move."
    return text


def compute(config: Config, obs: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Long table of indicators for every series and month, and a one-row-per-series latest table."""
    long, latest = [], []
    for s in config.series:
        values = series_values(obs, s.id)
        if values.dropna().empty:
            continue
        ind = series_indicators(values, s)
        long.append(ind.reset_index().assign(series_id=s.id))
        last = ind.dropna(subset=["value"]).iloc[-1]
        latest.append(
            {
                "series_id": s.id,
                "name": s.name,
                "period": last.name.strftime("%Y-%m"),
                "value": last["value"],
                "units": s.units,
                "change_unit": change_unit(s).strip(),
                "mom": last["mom"],
                "yoy": last["yoy"],
                "yoy_avg3": last["yoy_avg3"],
                "yoy_percentile": last["yoy_percentile"],
                "yoy_z": last["yoy_z"],
                "seasonally_adjusted": s.seasonally_adjusted,
                "rise_means": s.rise_means,
                "history_start": ind.index.min().strftime("%Y-%m"),
                "summary": describe_latest(last, s, ind.index.min()),
            }
        )
    cols = ["series_id", "period", "value", "mom", "yoy", "avg3", "yoy_avg3", "yoy_percentile", "yoy_z"]
    return pd.concat(long, ignore_index=True)[cols], pd.DataFrame(latest)
