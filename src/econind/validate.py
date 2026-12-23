"""Data checks run on every fetch before anything is computed from it.

Checks, per series
  gaps        months missing between the first and last period
  duplicates  a month received more than once
  missing     rows with no value, or flagged not available by the source
  quality     source flags E (use with caution) and F (too unreliable)
  freshness   the latest month is older than the publication lag says it should be
  outliers    month-to-month changes (for unadjusted series, the monthly
              change in the year-over-year rate) far from the series' own
              typical change, by a robust z-score
  revisions   values that changed since the previous fetch
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .config import Config, Series
from .panel import dedupe, series_values, transform

# Statistics Canada WDS status codes (getCodeSets).
STATUS_CAUTION = {"7": "E (use with caution)", "8": "F (too unreliable to be published)"}
STATUS_MISSING = {"1": ".. (not available)", "9": "... (not applicable)"}

ISSUE_COLUMNS = ["series_id", "check", "severity", "period", "detail"]


def expected_latest(as_of: pd.Timestamp, lag_days: int, tolerance_days: int) -> pd.Timestamp:
    """The newest month that should be published by `as_of`, allowing `tolerance_days` of slack."""
    cutoff = as_of.normalize() - pd.Timedelta(days=lag_days + tolerance_days)
    # A month is due once its last day plus the lag has passed.
    month = cutoff.to_period("M")
    if not cutoff.is_month_end:
        month -= 1
    return month.to_timestamp()


def robust_z(x: pd.Series) -> pd.Series:
    x = x.dropna()
    med = x.median()
    mad = (x - med).abs().median() * 1.4826
    if not mad or np.isnan(mad):
        return pd.Series(0.0, index=x.index)
    return (x - med) / mad


def check_series(
    s: Series,
    obs: pd.DataFrame,
    lag_days: int,
    as_of: pd.Timestamp,
    config: Config,
    previous: pd.DataFrame | None = None,
) -> tuple[dict, list[dict]]:
    raw = obs[obs.series_id == s.id]
    issues: list[dict] = []

    def add(check: str, severity: str, detail: str, period=None) -> None:
        issues.append(
            {
                "series_id": s.id,
                "check": check,
                "severity": severity,
                "period": None if period is None else pd.Timestamp(period).strftime("%Y-%m"),
                "detail": detail,
            }
        )

    if raw.empty:
        add("missing", "fail", "no data received for this series")
        return {"series_id": s.id, "status": "fail", "n": 0}, issues

    dup = raw[raw.duplicated(["series_id", "period"], keep=False)]
    for p in sorted(dup["period"].unique()):
        add("duplicates", "warn", "month received more than once; the last row is used", p)

    missing_status = raw[raw["status"].isin(STATUS_MISSING) | raw["value"].isna()]
    for _, r in missing_status.iterrows():
        add("missing", "warn", f"no value ({STATUS_MISSING.get(r['status'], 'blank')})", r["period"])

    for _, r in raw[raw["status"].isin(STATUS_CAUTION)].iterrows():
        add("quality", "warn", f"source flag {STATUS_CAUTION[r['status']]}", r["period"])

    values = series_values(obs, s.id)
    gaps = values[values.isna()].index
    for p in gaps:
        add("gaps", "warn", "month missing between the first and last period", p)

    latest = values.dropna().index.max()
    expected = expected_latest(as_of, lag_days, config.freshness_tolerance_days)
    months_behind = (expected.to_period("M") - latest.to_period("M")).n if latest < expected else 0
    if months_behind:
        add(
            "freshness",
            "fail" if months_behind >= 3 else "warn",
            f"latest month {latest:%Y-%m}; with a {lag_days}-day publication lag "
            f"{expected:%Y-%m} was due by {as_of:%Y-%m-%d} ({months_behind} month(s) behind)",
        )

    z = transform(values, s)
    # For unadjusted series the month-to-month change of the year-over-year
    # change is used: the year-over-year change itself is persistent, so a
    # long run of high inflation would otherwise be flagged as outliers.
    step = z.diff(1) if s.seasonally_adjusted else z.diff(12).diff(1)
    rz = robust_z(step)
    flagged = rz[rz.abs() > config.outlier_threshold]
    for p, v in flagged.items():
        add(
            "outliers",
            "info",
            f"{'month-to-month change' if s.seasonally_adjusted else 'change in the year-over-year rate'} is {v:+.1f} "
            "robust standard deviations from typical",
            p,
        )

    n_revised = 0
    max_rev = np.nan
    if previous is not None and not previous.empty:
        prev = series_values(previous, s.id)
        both = pd.concat([prev.rename("before"), values.rename("after")], axis=1).dropna()
        tol = 1e-9 * both["before"].abs().clip(lower=1.0)
        changed = both[(both["after"] - both["before"]).abs() > tol]
        n_revised = len(changed)
        if n_revised:
            rel = (changed["after"] - changed["before"]) / changed["before"].abs().replace(0, np.nan) * 100
            max_rev = float(rel.abs().max())
            for p, r in changed.tail(24).iterrows():
                add("revisions", "info", f"revised from {r['before']:g} to {r['after']:g}", p)
        dropped = prev.dropna().index.difference(values.dropna().index)
        for p in dropped:
            add("revisions", "warn", "month present in the previous fetch is gone", p)

    severities = {i["severity"] for i in issues}
    status = "fail" if "fail" in severities else "warn" if "warn" in severities else "ok"
    summary = {
        "series_id": s.id,
        "status": status,
        "n": int(values.notna().sum()),
        "first": values.dropna().index.min().strftime("%Y-%m"),
        "latest": latest.strftime("%Y-%m"),
        "expected_latest": expected.strftime("%Y-%m"),
        "publication_lag_days": int(lag_days),
        "gaps": len(gaps),
        "duplicates": int(dup["period"].nunique()),
        "flagged_values": int(raw["status"].isin(STATUS_CAUTION).sum()),
        "outliers": len(flagged),
        "revised_since_previous": n_revised,
        "max_revision_pct": None if np.isnan(max_rev) else round(max_rev, 3),
    }
    return summary, issues


def validate(
    config: Config,
    obs: pd.DataFrame,
    meta: pd.DataFrame,
    as_of: pd.Timestamp,
    previous: pd.DataFrame | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    lags = dict(zip(meta["series_id"], meta["publication_lag_days"], strict=True))
    summaries, issues = [], []
    for s in config.series:
        summ, iss = check_series(s, obs, int(lags.get(s.id, 30)), as_of, config, previous)
        summaries.append(summ)
        issues += iss
    return pd.DataFrame(summaries), pd.DataFrame(issues, columns=ISSUE_COLUMNS)


def latest_clean(obs: pd.DataFrame) -> pd.DataFrame:
    """Observations with duplicates resolved and blanks dropped, for the analysis steps."""
    return dedupe(obs).dropna(subset=["value"])
