"""Steps of a run, each reading the latest fetch from the store and writing to the outputs folder.

outputs/<name>/
  manifest.json            what was fetched, from where, with hashes and lags
  data/                    observations (Parquet and CSV, long), wide CSV for Excel or Power BI
  quality/                 summary.csv (one row per series), issues.csv
  indicators/              indicators.csv (every month), latest.csv (one row per series)
  composite/               index.csv, summary.json
  backtest/                errors.csv.gz, scoreboard.csv, selection.csv, beat_table.csv, failures.csv
  forecast/forecasts.csv   every model, with the backtest choice marked
  nowcast/                 evaluation.csv, scores.csv, current.csv
  brief.md                 the monthly briefing note
  run_summary.json         headline numbers from the run
"""

from __future__ import annotations

import json
import logging
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from . import backtest, composite, indicators, nowcast, store, validate
from .config import Config
from .models import run_model
from .panel import series_values, transform, untransform, wide

log = logging.getLogger(__name__)


class PipelineError(RuntimeError):
    pass


def _dir(config: Config, sub: str) -> Path:
    p = config.out_dir / sub
    p.mkdir(parents=True, exist_ok=True)
    return p


def _write_json(path: Path, obj: dict) -> None:
    path.write_text(json.dumps(obj, indent=2, default=_json_default) + "\n", encoding="utf-8")


def _json_default(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return None if np.isnan(o) else float(o)
    if isinstance(o, (pd.Timestamp,)):
        return o.isoformat()
    return str(o)


def load_latest(config: Config) -> tuple[pd.DataFrame, pd.DataFrame, dict, pd.DataFrame | None]:
    """Observations and meta of the newest fetch, its info, and the previous fetch's observations."""
    if not config.store_path.exists():
        raise PipelineError(f"no data yet in {config.store_path}; run `econ fetch --config ...` first")
    con = store.connect(config.store_path)
    try:
        ids = store.fetch_ids(con)
        if not ids:
            raise PipelineError(f"{config.store_path} holds no fetches; run `econ fetch` first")
        obs = store.observations(con, ids[-1])
        meta = store.meta(con, ids[-1])
        info = store.fetch_info(con, ids[-1])
        prev = store.observations(con, ids[-2]) if len(ids) > 1 else None
    finally:
        con.close()
    known = {s.id for s in config.series}
    missing = sorted(known - set(obs["series_id"]))
    if missing:
        raise PipelineError(f"the latest fetch has no data for {missing}; run `econ fetch` again")
    return obs, meta, info, prev


def lags_of(meta: pd.DataFrame) -> dict[str, int]:
    return {r.series_id: int(r.publication_lag_days) for r in meta.itertuples()}


def step_export(config: Config) -> dict:
    obs, _, info, _ = load_latest(config)
    d = _dir(config, "data")
    clean = validate.latest_clean(obs)
    clean.to_parquet(d / "observations.parquet", index=False)
    out = clean.copy()
    out["period"] = out["period"].dt.strftime("%Y-%m")
    out.to_csv(d / "observations.csv", index=False)
    w = wide(clean, config)
    w.index = w.index.strftime("%Y-%m")
    w.index.name = "period"
    w.to_csv(d / "wide.csv")
    return {"rows": len(clean), "series": clean["series_id"].nunique(), "fetch_id": info["fetch_id"]}


def step_validate(config: Config, as_of: pd.Timestamp | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    obs, meta, info, prev = load_latest(config)
    when = as_of if as_of is not None else info["fetched_at"]
    summary, issues = validate.validate(config, obs, meta, when, prev)
    d = _dir(config, "quality")
    summary.insert(1, "checked_as_of", when.strftime("%Y-%m-%d"))
    summary.to_csv(d / "summary.csv", index=False)
    issues.to_csv(d / "issues.csv", index=False)
    return summary, issues


def step_indicators(config: Config) -> tuple[pd.DataFrame, dict]:
    obs, _, _, _ = load_latest(config)
    clean = validate.latest_clean(obs)
    long, latest = indicators.compute(config, clean)
    d = _dir(config, "indicators")
    long.assign(period=long["period"].dt.strftime("%Y-%m")).to_csv(d / "indicators.csv", index=False)
    latest.to_csv(d / "latest.csv", index=False)
    c = _dir(config, "composite")
    if not any(s.activity for s in config.series):
        # Nothing is marked as an activity measure, so there is no index to
        # build; remove any left from an earlier run so nothing reads it.
        for f in ("index.csv", "summary.json"):
            (c / f).unlink(missing_ok=True)
        return latest, {}
    index, summary = composite.build(config, clean)
    out = index.copy()
    out.index = out.index.strftime("%Y-%m")
    out.to_csv(c / "index.csv")
    _write_json(c / "summary.json", summary)
    return latest, summary


def _bt_worker(args):
    config, obs, lags, sid = args
    return backtest.backtest_series(config, obs, sid, lags)


def step_backtest(
    config: Config, jobs: int | None = None, series_ids: list[str] | None = None
) -> pd.DataFrame:
    obs, meta, _, _ = load_latest(config)
    clean = validate.latest_clean(obs)
    lags = lags_of(meta)
    ids = [s.id for s in config.series if not series_ids or s.id in series_ids]
    jobs = jobs or min(4, os.cpu_count() or 1)
    if jobs > 1 and len(ids) > 1:
        with ProcessPoolExecutor(max_workers=jobs) as ex:
            results = list(ex.map(_bt_worker, [(config, clean, lags, sid) for sid in ids]))
    else:
        results = [_bt_worker((config, clean, lags, sid)) for sid in ids]
    errors = pd.concat([r[0] for r in results], ignore_index=True)
    failures = pd.DataFrame(
        [f for r in results for f in r[1]], columns=["series_id", "model", "origin", "error"]
    )
    board = backtest.scoreboard(errors, config)
    selection = backtest.select_models(board)
    beats = backtest.beat_table(board)
    d = _dir(config, "backtest")
    e = errors.copy()
    for col in ("origin", "target_period"):
        e[col] = pd.to_datetime(e[col]).dt.strftime("%Y-%m")
    e.to_csv(
        d / "errors.csv.gz", index=False, compression={"method": "gzip", "mtime": 0}, float_format="%.6g"
    )
    board.to_csv(d / "scoreboard.csv", index=False, float_format="%.4f")
    selection.to_csv(d / "selection.csv", index=False, float_format="%.4f")
    beats.to_csv(d / "beat_table.csv", index=False, float_format="%.4f")
    failures.to_csv(d / "failures.csv", index=False)
    return board


def step_forecast(config: Config) -> pd.DataFrame:
    obs, meta, _, _ = load_latest(config)
    clean = validate.latest_clean(obs)
    lags = lags_of(meta)
    sel_path = config.out_dir / "backtest" / "selection.csv"
    if not sel_path.exists():
        raise PipelineError(
            "no backtest results yet; run `econ backtest` first so each series' model is chosen by its record"
        )
    chosen = dict(pd.read_csv(sel_path)[["series_id", "model"]].itertuples(index=False))
    rows = []
    h = config.forecast_horizon
    for s in config.series:
        values = series_values(clean, s.id).dropna().asfreq("MS").interpolate(limit_area="inside")
        z = transform(values, s).tail(config.backtest.max_train)
        drivers = backtest.driver_inputs(config, clean, s.id, lags)
        for model in config.backtest.models:
            try:
                fc = run_model(model, z, s, h, config.backtest.coverage, drivers)
            except Exception as err:  # noqa: BLE001
                log.warning("forecast %s %s failed: %s", s.id, model, err)
                continue
            for r in fc.itertuples():
                rows.append(
                    {
                        "series_id": s.id,
                        "model": model,
                        "selected": model == chosen.get(s.id),
                        "origin": values.index.max().strftime("%Y-%m"),
                        "period": (values.index.max() + pd.DateOffset(months=int(r.step))).strftime("%Y-%m"),
                        "step": int(r.step),
                        "forecast": float(untransform(r.mean, s)),
                        "lo": float(untransform(r.lo, s)),
                        "hi": float(untransform(r.hi, s)),
                        "coverage": config.backtest.coverage,
                    }
                )
    out = pd.DataFrame(rows)
    out.to_csv(_dir(config, "forecast") / "forecasts.csv", index=False, float_format="%.6g")
    return out


def step_nowcast(config: Config) -> tuple[pd.DataFrame, pd.DataFrame]:
    obs, meta, _, _ = load_latest(config)
    clean = validate.latest_clean(obs)
    lags = lags_of(meta)
    if not config.nowcast.targets:
        return pd.DataFrame(), pd.DataFrame()
    evs = [nowcast.evaluate(config, clean, lags, t) for t in config.nowcast.targets]
    ev = pd.concat(evs, ignore_index=True)
    scores = nowcast.score(ev, config.backtest.exclude)
    cur = pd.concat(
        [nowcast.current(config, clean, lags, t, config.backtest.coverage) for t in config.nowcast.targets],
        ignore_index=True,
    )
    d = _dir(config, "nowcast")
    ev.assign(period=ev["period"].dt.strftime("%Y-%m")).to_csv(
        d / "evaluation.csv", index=False, float_format="%.6g"
    )
    scores.to_csv(d / "scores.csv", index=False, float_format="%.4f")
    cur.to_csv(d / "current.csv", index=False, float_format="%.6g")
    return scores, cur


def run_summary(config: Config) -> dict:
    """Headline numbers, read back from the files the steps wrote."""
    out = config.out_dir
    q = pd.read_csv(out / "quality" / "summary.csv")
    comp_path = out / "composite" / "summary.json"
    comp = json.loads(comp_path.read_text(encoding="utf-8")) if comp_path.exists() else {}
    summary = {
        "name": config.name,
        "series": len(config.series),
        "observations": int(q["n"].sum()),
        "quality_status": q["status"].value_counts().to_dict(),
    }
    if comp:
        summary["composite_latest"] = {
            k: comp[k] for k in ("latest_period", "latest_value", "latest_percentile", "latest_n_series")
        }
        summary["composite_equal_pc1_correlation"] = comp["equal_pc1_correlation"]
    if (out / "backtest" / "beat_table.csv").exists():
        bt = pd.read_csv(out / "backtest" / "beat_table.csv")
        allb = bt[bt["sample"] == "all"]
        sel = pd.read_csv(out / "backtest" / "selection.csv")
        summary["backtest"] = {
            "series_horizons": len(allb),
            "best_model_beats_seasonal_naive": int(allb["beats_seasonal_naive"].sum()),
            "selected_models": dict(sel[["series_id", "model"]].itertuples(index=False)),
            "forecasts_scored": int(len(pd.read_csv(out / "backtest" / "errors.csv.gz"))),
        }
    if (out / "nowcast" / "scores.csv").exists() and (out / "nowcast" / "scores.csv").stat().st_size > 1:
        ns = pd.read_csv(out / "nowcast" / "scores.csv")
        summary["nowcast"] = {
            r.target: {"relative_rmse": round(r.relative_rmse, 3), "n": int(r.n)}
            for r in ns[ns["sample"] == "all"].itertuples()
        }
    _write_json(out / "run_summary.json", summary)
    return summary
