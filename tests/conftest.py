"""Shared fixtures: small seeded synthetic series for unit tests.

The synthetic data exist only to test the code against known answers; every
reported result comes from the real Statistics Canada and EIA data.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from econind.config import parse_config


def make_obs(series: dict[str, pd.Series], release_lag_days: dict[str, int] | None = None) -> pd.DataFrame:
    frames = []
    for sid, s in series.items():
        lag = (release_lag_days or {}).get(sid)
        rel = s.index + pd.offsets.MonthEnd(0) + pd.Timedelta(days=lag) if lag is not None else pd.NaT
        frames.append(
            pd.DataFrame(
                {"series_id": sid, "period": s.index, "value": s.values, "release_time": rel, "status": "0"}
            )
        )
    return pd.concat(frames, ignore_index=True)


def synthetic(n: int = 180, seed: int = 7) -> dict[str, pd.Series]:
    """A driver, a seasonally adjusted series that follows it, a seasonal series and a rate."""
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2008-01-01", periods=n, freq="MS")
    driver = np.exp(np.cumsum(rng.normal(0.002, 0.04, n)) + 4)
    g = 0.002 + 0.3 * np.r_[0, np.diff(np.log(driver))] + rng.normal(0, 0.004, n)
    follower = np.exp(np.cumsum(g) + 7)
    month = idx.month.to_numpy()
    seasonal = np.exp(
        5 + 0.003 * np.arange(n) + 0.1 * np.sin(2 * np.pi * month / 12) + rng.normal(0, 0.01, n)
    )
    rate = 6 + np.cumsum(rng.normal(0, 0.1, n)).clip(-4, 4)
    return {
        "driver": pd.Series(driver, idx),
        "follower": pd.Series(follower, idx),
        "seasonal": pd.Series(seasonal, idx),
        "rate": pd.Series(rate, idx),
    }


def base_config(tmp_path, **overrides) -> dict:
    cfg = {
        "name": "Test",
        "outputs": str(tmp_path / "out"),
        "series": [
            {
                "id": "driver",
                "name": "Driver",
                "source": {"type": "csv", "path": str(tmp_path / "driver.csv")},
                "units": "index",
                "seasonally_adjusted": False,
                "publication_lag_days": 5,
            },
            {
                "id": "follower",
                "name": "Follower",
                "source": {"type": "csv", "path": str(tmp_path / "follower.csv")},
                "units": "dollars",
                "seasonally_adjusted": True,
                "rise_means": "good",
                "activity": True,
                "drivers": ["driver"],
                "publication_lag_days": 45,
            },
            {
                "id": "seasonal",
                "name": "Seasonal",
                "source": {"type": "csv", "path": str(tmp_path / "seasonal.csv")},
                "units": "units",
                "seasonally_adjusted": False,
                "rise_means": "good",
                "activity": True,
                "publication_lag_days": 30,
            },
            {
                "id": "rate",
                "name": "Rate",
                "source": {"type": "csv", "path": str(tmp_path / "rate.csv")},
                "units": "percent",
                "seasonally_adjusted": True,
                "transform": "level",
                "rise_means": "bad",
                "activity": True,
                "publication_lag_days": 7,
            },
        ],
        "backtest": {
            "horizons": [1, 3, 12],
            "origins": 6,
            "min_train": 60,
            "models": ["seasonal_naive", "naive", "regression"],
        },
        "nowcast": {
            "targets": [{"target": "follower", "indicators": ["driver", "rate"], "days_after_month_end": 20}],
            "evaluate_months": 36,
            "min_train": 36,
        },
        "composite": {"min_series": 2},
    }
    cfg.update(overrides)
    return cfg


@pytest.fixture
def series_data():
    return synthetic()


@pytest.fixture
def config(tmp_path, series_data):
    for sid, s in series_data.items():
        pd.DataFrame({"date": s.index.strftime("%Y-%m-%d"), "value": s.values}).to_csv(
            tmp_path / f"{sid}.csv", index=False
        )
    return parse_config(base_config(tmp_path))


@pytest.fixture
def obs(series_data):
    return make_obs(series_data)
