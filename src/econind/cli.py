"""Command line: econ fetch | validate | indicators | backtest | forecast | nowcast | brief | run | app | demo | lookup | snapshot."""

from __future__ import annotations

import argparse
import json
import logging
import subprocess
import sys
import time
from pathlib import Path

import pandas as pd

from . import __version__
from .config import ConfigError, demo_config_path, load_config
from .sources import SourceError

log = logging.getLogger("econind")


def _config(args):
    cfg = load_config(args.config)
    if getattr(args, "outputs", None):
        cfg.outputs = args.outputs
    return cfg


def cmd_fetch(args) -> int:
    from .fetch import run_fetch
    from .pipeline import step_export

    cfg = _config(args)
    fid = run_fetch(cfg, raw_root=Path(args.raw_dir))
    info = step_export(cfg)
    print(f"fetch {fid}: {info['rows']} observations for {info['series']} series -> {cfg.out_dir}")
    return 0


def cmd_validate(args) -> int:
    from .pipeline import step_validate

    cfg = _config(args)
    as_of = pd.Timestamp(args.as_of) if args.as_of else None
    summary, issues = step_validate(cfg, as_of)
    cols = [
        "series_id",
        "status",
        "first",
        "latest",
        "expected_latest",
        "gaps",
        "outliers",
        "revised_since_previous",
    ]
    print(summary[cols].to_string(index=False))
    serious = issues[issues["severity"].isin(["warn", "fail"])]
    if len(serious):
        print(f"\n{len(serious)} warnings or failures; see {cfg.out_dir / 'quality' / 'issues.csv'}")
    return 1 if (summary["status"] == "fail").any() and args.strict else 0


def cmd_indicators(args) -> int:
    from .pipeline import step_indicators

    cfg = _config(args)
    latest, comp = step_indicators(cfg)
    for r in latest.itertuples():
        print(f"- {r.summary}")
    if not comp:
        print("\nNo series is marked activity: true, so no composite index was built.")
        return 0
    print(
        f"\nComposite activity index {comp['latest_period']}: {comp['latest_value']:+.2f} "
        f"(higher than {comp['latest_percentile']:.0f}% of months since {comp['first_period'][:4]})"
    )
    return 0


def cmd_backtest(args) -> int:
    from .backtest import select_models
    from .pipeline import step_backtest

    cfg = _config(args)
    if args.origins:
        cfg.backtest.origins = args.origins
    t0 = time.perf_counter()
    board = step_backtest(cfg, jobs=args.jobs, series_ids=args.series)
    sel = select_models(board)
    print(sel.to_string(index=False))
    print(f"\nbacktest finished in {time.perf_counter() - t0:.0f}s -> {cfg.out_dir / 'backtest'}")
    return 0


def cmd_forecast(args) -> int:
    from .pipeline import step_forecast

    cfg = _config(args)
    fc = step_forecast(cfg)
    sel = fc[fc["selected"] & fc["step"].isin([1, cfg.forecast_horizon])]
    print(sel[["series_id", "model", "period", "forecast", "lo", "hi"]].to_string(index=False))
    return 0


def cmd_nowcast(args) -> int:
    from .pipeline import step_nowcast

    cfg = _config(args)
    scores, cur = step_nowcast(cfg)
    if scores.empty:
        print("no nowcast targets in the config")
        return 0
    print(
        scores[["sample", "target", "n", "rmse_bridge", "rmse_benchmark", "relative_rmse"]].to_string(
            index=False
        )
    )
    if len(cur):
        print()
        print(cur[["target", "period", "growth", "growth_lo", "growth_hi", "nowcast"]].to_string(index=False))
    return 0


def cmd_brief(args) -> int:
    from .brief import write

    cfg = _config(args)
    p = write(cfg, Path(args.output) if args.output else None)
    print(f"briefing note -> {p}")
    return 0


def run_all(cfg, jobs: int | None = None, as_of=None, skip_backtest: bool = False) -> dict:
    from .brief import write
    from .fetch import run_fetch
    from .pipeline import (
        run_summary,
        step_backtest,
        step_export,
        step_forecast,
        step_indicators,
        step_nowcast,
        step_validate,
    )

    steps = [
        ("fetch", lambda: run_fetch(cfg)),
        ("export", lambda: step_export(cfg)),
        ("validate", lambda: step_validate(cfg, as_of)),
        ("indicators", lambda: step_indicators(cfg)),
        ("backtest", None if skip_backtest else (lambda: step_backtest(cfg, jobs=jobs))),
        ("forecast", lambda: step_forecast(cfg)),
        ("nowcast", lambda: step_nowcast(cfg)),
        ("brief", lambda: write(cfg)),
    ]
    for name, fn in steps:
        if fn is None:
            continue
        t0 = time.perf_counter()
        fn()
        print(f"  {name:<11} {time.perf_counter() - t0:6.1f}s", flush=True)
    return run_summary(cfg)


def cmd_run(args) -> int:
    cfg = _config(args)
    as_of = pd.Timestamp(args.as_of) if args.as_of else None
    summary = run_all(cfg, jobs=args.jobs, as_of=as_of, skip_backtest=args.skip_backtest)
    print(json.dumps(summary, indent=2, default=str))
    return 0


def cmd_demo(args) -> int:
    cfg = load_config(demo_config_path())
    cfg.outputs = args.outputs
    print(
        f"Demo: {len(cfg.series)} Alberta series from the bundled Statistics Canada and EIA snapshot (no network)."
    )
    summary = run_all(cfg, jobs=args.jobs)
    print()
    print((cfg.out_dir / "brief.md").read_text(encoding="utf-8").split("## What the indicators say")[0])
    print(f"Outputs in {cfg.out_dir}; open the dashboard with: econ app --outputs {cfg.out_dir}")
    bt = summary.get("backtest", {})
    if bt:
        print(
            f"Backtest: the best model beat seasonal naive in {bt['best_model_beats_seasonal_naive']} of "
            f"{bt['series_horizons']} series-horizon pairs ({bt['forecasts_scored']} forecasts scored)."
        )
    return 0


def cmd_app(args) -> int:
    try:
        import streamlit  # noqa: F401
    except ImportError:
        print(
            'The dashboard needs the app extra: pip install "alberta-economic-indicators[app]"',
            file=sys.stderr,
        )
        return 2
    app = Path(__file__).with_name("app.py")
    cmd = [sys.executable, "-m", "streamlit", "run", str(app), "--server.port", str(args.port)]
    if args.address:
        cmd += ["--server.address", args.address]
    if args.headless:
        cmd += ["--server.headless", "true"]
    cmd += ["--", "--outputs", args.outputs]
    return subprocess.call(cmd)


def cmd_lookup(args) -> int:
    from .sources import WDS, _post

    pid = int(args.table.replace("-", "")[:8])
    data = json.loads(_post(f"{WDS}/getCubeMetadata", [{"productId": pid}], 60))
    if not data or data[0].get("status") != "SUCCESS":
        print(f"table {args.table} not found in WDS", file=sys.stderr)
        return 1
    o = data[0]["object"]
    print(
        f"{args.table}: {o['cubeTitleEn']} ({o['cubeStartDate'][:7]} to {o['cubeEndDate'][:7]}, released {o['releaseTime']})"
    )
    find = (args.find or "").lower()
    for dim in o["dimension"]:
        print(f"\nDimension {dim['dimensionPositionId']}: {dim['dimensionNameEn']}")
        members = dim["member"]
        shown = [m for m in members if find in m["memberNameEn"].lower()] if find else members
        if find and not shown:
            print(f"  (no member matches {args.find!r}; {len(members)} members)")
        for m in shown[: args.limit]:
            print(f"  {m['memberId']:>5}  {m['memberNameEn']}")
        if len(shown) > args.limit:
            print(f"  ... {len(shown) - args.limit} more (use --find or --limit)")
    print('\nA coordinate lists one member id per dimension in this order, e.g. coordinate: "10.3.1".')
    return 0


def cmd_snapshot(args) -> int:
    from .fetch import save_snapshot
    from .pipeline import load_latest

    cfg = _config(args)
    obs, _, _, _ = load_latest(cfg)
    manifest = json.loads((cfg.out_dir / "manifest.json").read_text(encoding="utf-8"))
    save_snapshot(obs, manifest, Path(args.folder))
    print(f"snapshot of fetch {manifest.get('fetch_id')} -> {args.folder}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="econ", description="Monthly economic indicator pipeline.")
    p.add_argument("--version", action="version", version=f"econ {__version__}")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="command", required=True)

    def with_config(sp):
        sp.add_argument("--config", "-c", default="configs/alberta.yaml", help="YAML catalogue and settings")
        sp.add_argument("--outputs", help="override the outputs folder from the config")
        return sp

    sp = with_config(sub.add_parser("fetch", help="fetch every series and store it with a manifest"))
    sp.add_argument("--raw-dir", default="data/raw")
    sp.set_defaults(func=cmd_fetch)

    sp = with_config(
        sub.add_parser("validate", help="check gaps, duplicates, freshness, outliers, revisions")
    )
    sp.add_argument("--as-of", help="judge freshness at this date instead of the fetch time")
    sp.add_argument("--strict", action="store_true", help="exit 1 if any series fails")
    sp.set_defaults(func=cmd_validate)

    with_config(
        sub.add_parser("indicators", help="changes, history position and the composite index")
    ).set_defaults(func=cmd_indicators)

    sp = with_config(sub.add_parser("backtest", help="rolling-origin backtests of every model"))
    sp.add_argument("--origins", type=int, help="override the number of origins")
    sp.add_argument("--jobs", type=int, help="parallel processes (default up to 4)")
    sp.add_argument("--series", nargs="+", help="only these series ids")
    sp.set_defaults(func=cmd_backtest)

    with_config(
        sub.add_parser("forecast", help="forecast with each series' backtest-chosen model")
    ).set_defaults(func=cmd_forecast)
    with_config(
        sub.add_parser("nowcast", help="evaluate and produce bridge-regression nowcasts")
    ).set_defaults(func=cmd_nowcast)

    sp = with_config(sub.add_parser("brief", help="write the monthly briefing note"))
    sp.add_argument("--output", help="path for the Markdown note")
    sp.set_defaults(func=cmd_brief)

    sp = with_config(sub.add_parser("run", help="every step in order"))
    sp.add_argument("--jobs", type=int)
    sp.add_argument("--as-of")
    sp.add_argument("--skip-backtest", action="store_true", help="reuse the previous backtest results")
    sp.set_defaults(func=cmd_run)

    sp = sub.add_parser("demo", help="run everything on the bundled sample, offline")
    sp.add_argument("--outputs", default="outputs/demo")
    sp.add_argument("--jobs", type=int)
    sp.set_defaults(func=cmd_demo)

    sp = sub.add_parser("app", help="open the dashboard")
    sp.add_argument("--outputs", default="outputs/demo")
    sp.add_argument("--port", type=int, default=8501)
    sp.add_argument("--address")
    sp.add_argument("--headless", action="store_true")
    sp.set_defaults(func=cmd_app)

    sp = sub.add_parser("lookup", help="list a Statistics Canada table's dimensions and member ids")
    sp.add_argument("table", help="e.g. 14-10-0287-01")
    sp.add_argument("--find", help="only members whose name contains this text")
    sp.add_argument("--limit", type=int, default=40)
    sp.set_defaults(func=cmd_lookup)

    sp = with_config(sub.add_parser("snapshot", help="save the latest fetch as a snapshot folder"))
    sp.add_argument("folder")
    sp.set_defaults(func=cmd_snapshot)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING, format="%(levelname)s %(message)s"
    )
    try:
        return args.func(args)
    except (ConfigError, SourceError) as err:
        print(f"error: {err}", file=sys.stderr)
        return 2
    except RuntimeError as err:
        print(f"error: {err}", file=sys.stderr)
        return 2
