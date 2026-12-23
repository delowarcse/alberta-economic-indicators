import numpy as np
import pandas as pd
import pytest

from econind import nowcast


@pytest.mark.parametrize(
    ("lag", "days", "k"), [(48, 20, 1), (49, 20, 2), (4, 20, 1), (61, 20, 2), (110, 20, 4)]
)
def test_own_lag_months(lag, days, k):
    assert nowcast.own_lag_months(lag, days) == k


def lags_for(config):
    return {s.id: s.publication_lag_days for s in config.series}


def test_slow_indicators_are_left_out(config):
    t = config.nowcast.targets[0]
    lags = lags_for(config)
    assert nowcast.usable_indicators(t, lags) == ["driver", "rate"]
    lags["rate"] = 25
    assert nowcast.usable_indicators(t, lags) == ["driver"]


def test_bridge_beats_benchmark_when_indicator_explains_target(config, obs):
    ev = nowcast.evaluate(config, obs, lags_for(config), config.nowcast.targets[0])
    assert len(ev) == 36
    sc = nowcast.score(ev, ("2020-03", "2021-12"))
    allrow = sc[sc["sample"] == "all"].iloc[0]
    # The follower's growth is 0.3 x the driver's growth plus small noise.
    assert allrow["relative_rmse"] < 0.5
    assert allrow["direction_hit_bridge"] > allrow["direction_hit_benchmark"]


def test_nowcast_for_a_month_ignores_later_data(config, obs):
    t = config.nowcast.targets[0]
    lags = lags_for(config)
    ev = nowcast.evaluate(config, obs, lags, t)
    month = ev["period"].iloc[10]
    changed = obs.copy()
    later = changed["period"] > month
    changed.loc[later & (changed.series_id == "follower"), "value"] *= 2.0
    changed.loc[later & (changed.series_id == "driver"), "value"] *= 0.5
    ev2 = nowcast.evaluate(config, changed, lags, t)
    a = ev.set_index("period").loc[month]
    b = ev2.set_index("period").loc[month]
    assert a["bridge_growth"] == pytest.approx(b["bridge_growth"])
    assert a["benchmark_growth"] == pytest.approx(b["benchmark_growth"])


def test_current_nowcast_extends_past_target(config, obs):
    t = config.nowcast.targets[0]
    cut = obs["period"].max() - pd.DateOffset(months=2)
    o = obs[~((obs.series_id == "follower") & (obs.period > cut))]
    cur = nowcast.current(config, o, lags_for(config), t)
    assert list(cur["period"]) == [
        (cut + pd.DateOffset(months=1)).strftime("%Y-%m"),
        (cut + pd.DateOffset(months=2)).strftime("%Y-%m"),
    ]
    actual = obs[(obs.series_id == "follower") & (obs.period > cut)]["value"].to_numpy()
    assert np.all(np.abs(cur["nowcast"].to_numpy() / actual - 1) < 0.03)
    # The second month builds on the first, so its range is wider.
    widths = (np.log(cur["hi"]) - np.log(cur["lo"])).to_numpy()
    assert widths[1] > widths[0]
    assert (cur["based_on_target_through"] == cut.strftime("%Y-%m")).all()


def test_score_empty():
    assert nowcast.score(pd.DataFrame(columns=nowcast.EVAL_COLUMNS), None).empty
