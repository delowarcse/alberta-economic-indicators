import numpy as np
import pandas as pd
import pytest

from econind import backtest, models
from econind.panel import series_values, transform


def test_seasonal_naive_repeats_last_year():
    idx = pd.date_range("2020-01-01", periods=36, freq="MS")
    z = pd.Series(np.tile(np.arange(12.0), 3), idx)
    fc = models.seasonal_naive(z, 14, 0.8)
    assert list(fc["mean"][:12]) == list(np.arange(12.0))
    assert fc["mean"].iloc[12] == 0.0
    # Residuals are zero for a perfectly seasonal series, so the interval collapses.
    assert np.allclose(fc["lo"], fc["mean"]) and np.allclose(fc["hi"], fc["mean"])


def test_naive_interval_widens():
    rng = np.random.default_rng(1)
    z = pd.Series(np.cumsum(rng.normal(0, 1, 100)), pd.date_range("2000-01-01", periods=100, freq="MS"))
    fc = models.naive(z, 6, 0.8)
    assert (fc["mean"] == z.iloc[-1]).all()
    width = fc["hi"] - fc["lo"]
    assert (np.diff(width) > 0).all()


def test_regression_uses_driver():
    rng = np.random.default_rng(3)
    n = 160
    idx = pd.date_range("2005-01-01", periods=n, freq="MS")
    x = pd.Series(np.cumsum(rng.normal(0, 0.05, n)), idx)
    # Year-over-year change of z three months ahead equals the driver's current one.
    g12x = (x - x.shift(12)).fillna(0)
    z = pd.Series(np.zeros(n), idx)
    for t in range(12, n):
        z.iloc[t] = z.iloc[t - 12] + (g12x.iloc[t - 3] if t >= 3 else 0) + rng.normal(0, 0.001)
    fc = models.regression(z, 3, 0.8, {"x": x})
    expected = z.iloc[-12 + 2] + g12x.iloc[-1]
    assert fc["mean"].iloc[2] == pytest.approx(expected, abs=0.01)
    with pytest.raises(ValueError, match="at most 12"):
        models.regression(z, 13, 0.8)
    with pytest.raises(ValueError, match="not enough history"):
        models.regression(z.iloc[:30], 3, 0.8)


def test_regression_drops_driver_missing_at_origin():
    rng = np.random.default_rng(4)
    idx = pd.date_range("2005-01-01", periods=120, freq="MS")
    z = pd.Series(np.cumsum(rng.normal(0, 0.01, 120)), idx)
    x = pd.Series(np.cumsum(rng.normal(0, 0.01, 120)), idx).iloc[:-2]
    fc = models.regression(z, 2, 0.8, {"x": x})
    assert fc["mean"].notna().all()


@pytest.mark.parametrize(("lt", "ld", "shift"), [(45, 5, 0), (5, 45, 2), (20, 50, 1), (10, 10, 0)])
def test_driver_shift(lt, ld, shift):
    assert models.driver_shift(lt, ld) == shift


def test_ets_and_sarima_run(config, obs):
    for sid in ("follower", "seasonal"):
        s = config.get(sid)
        z = transform(series_values(obs, sid), s)
        for name in ("ets", "sarima"):
            fc = models.run_model(name, z, s, 12, 0.8)
            assert len(fc) == 12 and fc["mean"].notna().all()
            assert (fc["lo"] <= fc["mean"]).all() and (fc["mean"] <= fc["hi"]).all()
    with pytest.raises(ValueError, match="unknown model"):
        models.run_model("prophet", z, s, 3, 0.8)


def test_origins_for():
    z = pd.Series(range(100), pd.date_range("2000-01-01", periods=100, freq="MS"))
    o = backtest.origins_for(z, 10, 60)
    assert len(o) == 10 and o[-1] == z.index[-2]
    assert len(backtest.origins_for(z, 80, 60)) == 40


def test_backtest_uses_only_past_data(config, obs):
    lags = {s.id: s.publication_lag_days for s in config.series}
    errs, fails = backtest.backtest_series(config, obs, "follower", lags)
    assert not fails
    # Changing data after the last origin must not change any forecast made from it.
    late = obs.copy()
    last_origin = errs["origin"].max()
    late.loc[(late.series_id == "follower") & (late.period > last_origin), "value"] *= 1.5
    errs2, _ = backtest.backtest_series(config, late, "follower", lags)
    key = ["model", "origin", "horizon"]
    a = errs.set_index(key)["forecast"]
    b = errs2.set_index(key)["forecast"]
    pd.testing.assert_series_equal(a, b)
    assert (errs2["abs_error"] != errs["abs_error"]).any()


def test_scoreboard_selection_and_beats(config, obs):
    config.backtest.origins = 15  # enough for some 12-month targets
    lags = {s.id: s.publication_lag_days for s in config.series}
    errs, _ = backtest.run_backtests(config, obs, lags, series_ids=["follower", "seasonal"])
    board = backtest.scoreboard(errs, config)
    bench = board[board.model == "seasonal_naive"]
    assert np.allclose(bench["rel_mae"], 1.0)
    assert set(board["sample"]) == {"all", "excluding_window"}
    assert board["coverage"].between(0, 1).all()
    sel = backtest.select_models(board)
    assert set(sel["series_id"]) == {"follower", "seasonal"}
    assert set(sel.columns) >= {"model", "mean_mase", "benchmark_mase", "beats_benchmark"}
    beats = backtest.beat_table(board)
    assert set(beats["horizon"]) == {1, 3, 12}
    assert beats["models_scored"].max() == 2
    assert set(beats["best_fitted_model"].dropna()) <= {"regression"}
    assert beats["fitted_vs_naive"].notna().all()


def test_empty_inputs():
    assert backtest.scoreboard(pd.DataFrame(), None).empty
    assert backtest.select_models(pd.DataFrame()).empty


def test_in_window():
    p = pd.Series(pd.to_datetime(["2020-02-01", "2020-03-01", "2021-12-01", "2022-01-01"]))
    assert list(backtest.in_window(p, ("2020-03", "2021-12"))) == [False, True, True, False]
    assert not backtest.in_window(p, None).any()
