import numpy as np
import pandas as pd
import pytest

from econind import composite, indicators, validate
from econind.panel import change, series_values, transform


def meta_for(config):
    return pd.DataFrame(
        [{"series_id": s.id, "publication_lag_days": s.publication_lag_days or 30} for s in config.series]
    )


@pytest.mark.parametrize(
    ("as_of", "lag", "expected"),
    [
        ("2026-12-23", 4, "2026-11"),  # Nov 30 + 4 + 10 = Dec 14, before Dec 23
        ("2026-12-10", 4, "2026-10"),  # Dec 10 - 14 days = Nov 26, November not yet due
        ("2026-12-23", 48, "2026-09"),  # October is due Nov 30 + 48 + 10 days, in January
        ("2026-12-14", 4, "2026-11"),  # cut-off falls exactly on Nov 30
    ],
)
def test_expected_latest(as_of, lag, expected):
    got = validate.expected_latest(pd.Timestamp(as_of), lag, 10)
    assert got.strftime("%Y-%m") == expected


def test_clean_series_passes(config, obs):
    # 20 days after the last month ends, nothing newer is due yet for any series.
    as_of = obs["period"].max() + pd.offsets.MonthEnd(0) + pd.Timedelta(days=20)
    summary, issues = validate.validate(config, obs, meta_for(config), as_of)
    assert set(summary["status"]) == {"ok"}
    assert (issues["severity"].isin(["warn", "fail"])).sum() == 0


def test_problems_are_reported(config, obs):
    bad = obs.copy()
    f = bad[bad.series_id == "follower"]
    # A duplicate, a gap, a flagged value, a blank, and a spike.
    bad = pd.concat([bad, f.iloc[[10]]], ignore_index=True)
    bad = bad.drop(index=f.index[20])
    bad.loc[f.index[30], "status"] = "8"
    bad.loc[f.index[40], ["value", "status"]] = [np.nan, "1"]
    bad.loc[f.index[50], "value"] = f["value"].iloc[50] * 1.8
    as_of = obs["period"].max() + pd.offsets.MonthEnd(0) + pd.Timedelta(days=200)
    summary, issues = validate.validate(config, bad, meta_for(config), as_of)
    checks = set(issues.loc[issues.series_id == "follower", "check"])
    assert {"duplicates", "gaps", "quality", "missing", "outliers", "freshness"} <= checks
    row = summary.set_index("series_id").loc["follower"]
    assert row["status"] == "fail"  # six months behind
    assert row["duplicates"] == 1 and row["gaps"] >= 1 and row["flagged_values"] == 1


def test_revisions_between_fetches(config, obs):
    newer = obs.copy()
    sel = (newer.series_id == "rate") & (newer.period >= "2018-01-01") & (newer.period < "2018-04-01")
    newer.loc[sel, "value"] += 0.1
    newer = newer[~((newer.series_id == "seasonal") & (newer.period == newer.period.min()))]
    as_of = obs["period"].max() + pd.offsets.MonthEnd(0) + pd.Timedelta(days=50)
    summary, issues = validate.validate(config, newer, meta_for(config), as_of, previous=obs)
    s = summary.set_index("series_id")
    assert s.loc["rate", "revised_since_previous"] == 3
    assert s.loc["rate", "max_revision_pct"] > 0
    assert "gone" in issues.loc[issues.series_id == "seasonal", "detail"].str.cat()


def test_missing_series_fails(config, obs):
    summary, issues = validate.validate(
        config, obs[obs.series_id != "rate"], meta_for(config), pd.Timestamp("2030-01-01")
    )
    assert summary.set_index("series_id").loc["rate", "status"] == "fail"


def test_changes_percent_and_points(config, series_data, obs):
    rate = config.get("rate")
    v = series_values(obs, "rate")
    pts = change(v, rate, 12)
    assert pts.iloc[-1] == pytest.approx(v.iloc[-1] - v.iloc[-13])
    fol = config.get("follower")
    vf = series_values(obs, "follower")
    assert change(vf, fol, 1).iloc[-1] == pytest.approx((vf.iloc[-1] / vf.iloc[-2] - 1) * 100)
    with pytest.raises(ValueError, match="transform: level"):
        transform(pd.Series([1.0, 0.0, 2.0]), fol)


def test_indicator_tables_and_text(config, obs):
    long, latest = indicators.compute(config, obs)
    assert set(latest["series_id"]) == {"driver", "follower", "seasonal", "rate"}
    rate = latest.set_index("series_id").loc["rate"]
    assert "points" in rate["summary"] and rate["change_unit"] == "pts"
    seasonal = latest.set_index("series_id").loc["seasonal"]
    assert "not seasonally adjusted" in seasonal["summary"]
    assert long["yoy_percentile"].dropna().between(0, 100).all()


def test_composite_signs_and_pca(config, obs):
    z = composite.components(config, obs)
    assert list(z.columns) == ["follower", "seasonal", "rate"]
    # Rate counts against activity: its component is the negative of its own standardized change.
    v = series_values(obs, "rate").rolling(3).mean()
    g = v - v.shift(12)
    expected = -(g - g.mean()) / g.std()
    pd.testing.assert_series_equal(z["rate"], (-g - (-g).mean()) / (-g).std(), check_names=False)
    assert np.allclose(z["rate"].dropna(), expected.dropna())
    index, summary = composite.build(config, obs)
    assert summary["latest_n_series"] == 3
    assert summary["pc1_loadings"] and sum(summary["pc1_loadings"].values()) > 0
    assert -1 <= summary["equal_pc1_correlation"] <= 1


def test_composite_needs_activity_series(config, obs):
    for s in config.series:
        s.activity = False
    with pytest.raises(ValueError, match="activity"):
        composite.components(config, obs)


def test_pca_too_short():
    scores, load, share = composite.principal_component(pd.DataFrame({"a": [1.0, 2.0], "b": [2.0, 1.0]}))
    assert scores.empty and np.isnan(share)
