"""Composite activity index from standardized growth rates.

Each activity series is smoothed with a short moving average, turned into a
year-over-year change (percent, or points for rates), and signed so that a
higher number is always better news for activity: unemployment and EI
claims count against it. Each signed change is standardized by its own mean
and standard deviation, so a series with large swings (crude oil, permits)
does not dominate one with small swings (employment).

Two weightings are reported:
  equal  the mean of the standardized changes available that month. This is
         the headline index: the weights are easy to state and do not move
         when the data are revised.
  pc1    the first principal component over the months where every series
         is present, as a check on whether the equal weights hide a
         different common factor.

Year-over-year changes of smoothed series are used rather than month-to-month
changes because three series are not seasonally adjusted and monthly noise
would swamp the common signal.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .config import Config
from .panel import change, series_values


def components(config: Config, obs: pd.DataFrame) -> pd.DataFrame:
    """Signed, standardized year-over-year change of each activity series (columns), by month."""
    out = {}
    for s in config.series:
        if not s.activity:
            continue
        v = series_values(obs, s.id)
        smooth = v.rolling(config.composite.smoothing).mean()
        g = change(smooth, s, 12)
        if s.rise_means == "bad":
            g = -g
        sd = g.std()
        out[s.id] = (g - g.mean()) / sd if sd and not np.isnan(sd) else g * np.nan
    if not out:
        raise ValueError("no series has activity: true, so there is no composite index to build")
    return pd.DataFrame(out).asfreq("MS")


def principal_component(z: pd.DataFrame) -> tuple[pd.Series, pd.Series, float]:
    """First principal component of the balanced panel: scores, loadings, share of variance."""
    bal = z.dropna()
    if len(bal) < 12 or bal.shape[1] < 2:
        return pd.Series(dtype=float), pd.Series(dtype=float), float("nan")
    x = bal - bal.mean()
    _, sv, vt = np.linalg.svd(x.to_numpy(), full_matrices=False)
    load = pd.Series(vt[0], index=bal.columns)
    # The sign of a component is arbitrary; point it the same way as the
    # equal-weight index so the two can be compared directly.
    if load.sum() < 0:
        load = -load
    scores = x @ load
    scores = (scores - scores.mean()) / scores.std()
    share = float(sv[0] ** 2 / (sv**2).sum())
    return scores, load, share


def build(config: Config, obs: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    z = components(config, obs)
    n = z.notna().sum(axis=1)
    equal = z.mean(axis=1).where(n >= config.composite.min_series)
    pc, load, share = principal_component(z)
    index = pd.DataFrame({"equal": equal, "pc1": pc.reindex(z.index), "n_series": n}).join(z.add_prefix("z_"))
    index = index[index["n_series"] > 0]
    index.index.name = "period"
    both = index[["equal", "pc1"]].dropna()
    latest = index.dropna(subset=["equal"]).iloc[-1]
    contrib = {
        c[2:]: float(latest[c]) / latest["n_series"]
        for c in index.columns
        if c.startswith("z_") and not np.isnan(latest[c])
    }
    summary = {
        "method": "equal-weight mean of standardized year-over-year changes of 3-month averages",
        "smoothing_months": config.composite.smoothing,
        "min_series": config.composite.min_series,
        "series": list(z.columns),
        "first_period": index.dropna(subset=["equal"]).index.min().strftime("%Y-%m"),
        "latest_period": latest.name.strftime("%Y-%m"),
        "latest_value": float(latest["equal"]),
        "latest_n_series": int(latest["n_series"]),
        "latest_percentile": float((index["equal"].dropna() < latest["equal"]).mean() * 100),
        "latest_contributions": dict(sorted(contrib.items(), key=lambda kv: kv[1])),
        "pc1_loadings": {k: round(float(v), 4) for k, v in load.items()},
        "pc1_variance_share": share,
        "pc1_first_period": both.index.min().strftime("%Y-%m") if len(both) else None,
        "equal_pc1_correlation": float(both["equal"].corr(both["pc1"])) if len(both) > 2 else None,
    }
    return index, summary
