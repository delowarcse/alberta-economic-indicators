"""Write docs/results.md and the figures in docs/img from outputs/alberta.

    python scripts/results.py [outputs/alberta]

Every number on the results page is read from the run's output files, so the
page can be regenerated after each run and never drifts from the code.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from econind.config import load_config  # noqa: E402

MODEL = {
    "seasonal_naive": "seasonal naive",
    "naive": "naive",
    "ets": "ETS",
    "sarima": "SARIMA",
    "regression": "regression",
}
BLUE, ORANGE, GREY, GREEN, RED = "#0072B2", "#D55E00", "#7f7f7f", "#009E73", "#CC3311"


def fig_composite(comp: pd.DataFrame, out: Path) -> None:
    c = comp.assign(period=pd.to_datetime(comp["period"]))
    fig, ax = plt.subplots(figsize=(10, 3.6))
    ax.axhline(0, color="#bbbbbb", lw=0.8)
    ax.plot(c["period"], c["equal"], color=BLUE, lw=1.6, label="Equal weights (headline)")
    ax.plot(c["period"], c["pc1"], color=GREY, lw=1.0, ls=":", label="First principal component")
    ax.set_ylabel("standard deviations")
    ax.set_title("Alberta composite activity index")
    ax.legend(frameon=False, loc="lower left")
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(out, dpi=130)
    plt.close(fig)


def fig_skill(board: pd.DataFrame, names: dict[str, str], out: Path) -> None:
    b = board[(board["sample"] == "all") & (board["model"] != "seasonal_naive")]
    piv = b.pivot_table(index="series_id", columns="model", values="rel_mae", aggfunc="mean")
    piv = piv[[m for m in ("naive", "ets", "sarima", "regression") if m in piv.columns]]
    fig, ax = plt.subplots(figsize=(8.5, 5.2))
    im = ax.imshow(np.log2(piv.values), cmap="RdBu_r", vmin=-2, vmax=2, aspect="auto")
    ax.set_xticks(range(piv.shape[1]), [MODEL[m] for m in piv.columns])
    ax.set_yticks(range(piv.shape[0]), [names[s] for s in piv.index])
    for i in range(piv.shape[0]):
        for j in range(piv.shape[1]):
            ax.text(j, i, f"{piv.values[i, j]:.2f}", ha="center", va="center", fontsize=8)
    ax.set_title(
        "Backtest MAE relative to seasonal naive\n(mean over 1, 3, 6 and 12 months; below 1 is better)"
    )
    cb = fig.colorbar(im, ax=ax, ticks=[-2, -1, 0, 1, 2])
    cb.ax.set_yticklabels(["0.25", "0.5", "1", "2", "4"])
    fig.tight_layout()
    fig.savefig(out, dpi=130)
    plt.close(fig)


def fig_nowcast(ev: pd.DataFrame, target: str, name: str, out: Path) -> None:
    e = ev[ev.target == target].assign(period=lambda x: pd.to_datetime(x["period"]))
    fig, ax = plt.subplots(figsize=(10, 3.4))
    ax.axhline(0, color="#bbbbbb", lw=0.8)
    ax.plot(e["period"], e["actual_growth"] * 100, color=BLUE, lw=1.6, label="Published")
    ax.plot(e["period"], e["bridge_growth"] * 100, color=ORANGE, lw=1.2, label="Bridge nowcast")
    ax.plot(e["period"], e["benchmark_growth"] * 100, color=GREY, lw=1.0, ls=":", label="Benchmark")
    ax.set_ylabel("monthly change, %")
    ax.set_title(f"{name}: nowcast made 20 days after month end vs published figure")
    ax.legend(frameon=False, ncol=3, loc="upper left")
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(out, dpi=130)
    plt.close(fig)


def table(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    lines = ["| " + " | ".join(cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    for r in df.itertuples(index=False):
        lines.append("| " + " | ".join(str(v) for v in r) + " |")
    return "\n".join(lines)


def main() -> None:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "outputs" / "alberta"
    cfg = load_config(ROOT / "configs" / "alberta.yaml")
    names = {s.id: s.name for s in cfg.series}
    img = ROOT / "docs" / "img"
    img.mkdir(parents=True, exist_ok=True)

    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    summary = json.loads((out / "run_summary.json").read_text(encoding="utf-8"))
    comp = json.loads((out / "composite" / "summary.json").read_text(encoding="utf-8"))
    quality = pd.read_csv(out / "quality" / "summary.csv")
    issues = pd.read_csv(out / "quality" / "issues.csv")
    board = pd.read_csv(out / "backtest" / "scoreboard.csv")
    beats = pd.read_csv(out / "backtest" / "beat_table.csv")
    sel = pd.read_csv(out / "backtest" / "selection.csv")
    ns = pd.read_csv(out / "nowcast" / "scores.csv")
    ev = pd.read_csv(out / "nowcast" / "evaluation.csv")
    errors = pd.read_csv(out / "backtest" / "errors.csv.gz")

    fig_composite(pd.read_csv(out / "composite" / "index.csv"), img / "composite.png")
    fig_skill(board, names, img / "backtest_skill.png")
    fig_nowcast(ev, "manufacturing_sales", names["manufacturing_sales"], img / "nowcast_manufacturing.png")

    allb = beats[beats["sample"] == "all"]
    exb = beats[beats["sample"] == "excluding_window"]
    n_pairs = len(allb)
    sn_all, sn_ex = int(allb["beats_seasonal_naive"].sum()), int(exb["beats_seasonal_naive"].sum())
    nv_all, nv_ex = int(allb["fitted_beats_naive"].sum()), int(exb["fitted_beats_naive"].sum())
    origins = errors.groupby("series_id")["origin"].agg(["min", "max", "nunique"])

    # Per series: chosen model, mean relative MAE vs seasonal naive and best fitted vs naive.
    rows = []
    for s in cfg.series:
        b = allb[allb.series_id == s.id].set_index("horizon")
        chosen = sel.set_index("series_id").loc[s.id]
        o = origins.loc[s.id]
        rows.append(
            {
                "Series": s.name,
                "Origins": f"{int(o['nunique'])} ({o['min']} to {o['max']})",
                "Chosen model": MODEL[chosen["model"]],
                "Best vs seasonal naive, h=1/3/6/12": " / ".join(
                    f"{b.loc[h, 'best_rel_mae']:.2f}" for h in b.index
                ),
                "Best fitted vs naive, h=1/3/6/12": " / ".join(
                    f"{b.loc[h, 'fitted_vs_naive']:.2f}" for h in b.index
                ),
            }
        )
    per_series = pd.DataFrame(rows)

    cov = board[(board["sample"] == "all")].groupby("model")["coverage"].mean()
    cov_tbl = pd.DataFrame(
        {
            "Model": [MODEL[m] for m in cov.index],
            "Mean 80% interval coverage": [f"{v:.2f}" for v in cov.values],
        }
    )

    nrows = []
    for r in ns.itertuples():
        nrows.append(
            {
                "Target": names[r.target],
                "Sample": "all months" if r.sample == "all" else "excl. Mar 2020 to Dec 2021",
                "Months": f"{r.n} ({r.first} to {r.last})",
                "RMSE bridge (pts)": f"{r.rmse_bridge:.2f}",
                "RMSE benchmark (pts)": f"{r.rmse_benchmark:.2f}",
                "Relative RMSE": f"{r.relative_rmse:.3f}",
                "Direction right, bridge / benchmark": f"{r.direction_hit_bridge:.0%} / {r.direction_hit_benchmark:.0%}",
            }
        )

    lags = pd.DataFrame(
        [
            {
                "Series": names[m["series_id"]],
                "Table or source": m.get("table_id") or "EIA RWTC",
                "Vector": f"v{m['vector']}" if m.get("vector") else "",
                "History": f"{m['first_period']} to {m['last_period']}",
                "Publication lag (days)": m["publication_lag_days"],
                "Lag measured from WDS": "yes" if m.get("lag_measured") else "no (set in catalogue)",
            }
            for m in manifest["series"]
        ]
    )

    # Sentences about the backtest, computed so they stay true after a rerun.
    def listing(xs: list[str]) -> str:
        # Lower-case ordinary names inside a sentence, keep acronyms and proper names.
        xs = [
            x if x.split()[0].isupper() or x == "Consumer Price Index" else x[0].lower() + x[1:] for x in xs
        ]
        return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]

    misses = allb[~allb["beats_seasonal_naive"]]
    if misses.empty:
        miss_text = "There were no misses."
    elif ((misses["horizon"] == 12) & np.isclose(misses["best_rel_mae"], 1.0, atol=5e-4)).all():
        miss_text = (
            "Every miss is a 12-month forecast ("
            + listing([names[x] for x in misses["series_id"]])
            + ") where the best model was naive; 12 months ahead, naive and seasonal naive both repeat the latest "
            "value, so the forecasts are identical and the ratio is exactly 1: a tie, not a loss."
        )
    else:
        miss_text = (
            "The misses were: "
            + "; ".join(
                f"{names[r.series_id].lower()} at {r.horizon} months ({r.best_rel_mae:.2f})"
                for r in misses.itertuples()
            )
            + "."
        )
    ratio = allb.pivot_table(index="series_id", columns="horizon", values="fitted_vs_naive")
    always = [names[x] for x in ratio.index if (ratio.loc[x] < 1).all()]
    rarely = [names[x] for x in ratio.index if (ratio.loc[x] >= 1).sum() >= 3 and ratio.loc[x].mean() < 1.3]
    much_worse = [names[x] for x in ratio.index if ratio.loc[x].mean() >= 1.3]

    naive_text = ""
    if always:
        naive_text += (
            f" The fitted models were more accurate than naive at every horizon for {listing(always)}."
        )
    if rarely:
        naive_text += f" They did not beat naive at three or more of the four horizons for {listing(rarely)}."
    if much_worse:
        naive_text += (
            f" They were much worse than naive for {listing(much_worse)} (on average {ratio.loc[[k for k, v in names.items() if v in much_worse]].mean(axis=1).mean():.1f} times its error)"
            + (
                ", whose 2020 to 2021 swings (the Canada Emergency Response Benefit replaced regular claims,"
                " then ended) broke every model fitted on earlier years"
                if much_worse == ["EI regular beneficiaries"]
                else ""
            )
            + "."
        )
    ns_all = ns[ns["sample"] == "all"].set_index("target")
    gains = {t: (1 - r) * 100 for t, r in ns_all["relative_rmse"].items()}
    if all(g > 0 for g in gains.values()):
        now_text = (
            "The indicators improved on the benchmark for every target: "
            + ", ".join(f"{g:.0f} percent lower error for {names[t].lower()}" for t, g in gains.items())
            + " over all months."
        )
    else:
        now_text = (
            "Relative to the benchmark: "
            + ", ".join(f"{names[t].lower()} {ns_all.loc[t, 'relative_rmse']:.2f}" for t in gains)
            + " (below 1 means the indicators helped)."
        )
    raw_checks = quality[["gaps", "duplicates", "flagged_values"]].sum()
    clean_text = (
        "There were no gaps, duplicates or source quality flags."
        if raw_checks.sum() == 0
        else f"Gaps: {int(raw_checks['gaps'])}, duplicated months: {int(raw_checks['duplicates'])}, flagged values: {int(raw_checks['flagged_values'])}."
    )

    outliers = issues[issues["check"] == "outliers"]
    years = outliers["period"].astype(str).str[:4]
    n2020 = int((years == "2020").sum())
    others = outliers[years != "2020"]
    other_text = "; ".join(
        f"{listing(sorted({names[x] for x in g['series_id']}))} in {y}"
        for y, g in others.groupby(others["period"].astype(str).str[:4])
    )
    outlier_text = (
        f"The outlier check listed {len(outliers)} months for review, {n2020} of them in 2020 (the spring shutdowns and "
        f"the recovery that followed). The others: {other_text}. They are left in the data; each is listed in "
        "`quality/issues.csv` with its robust z-score."
    )

    q_counts = quality["status"].value_counts().to_dict()
    revision_text = (
        "No values changed between the last two fetches, which were made on the same day; run `econ fetch` again "
        "after the next Statistics Canada release to see revisions."
        if int(quality["revised_since_previous"].sum()) == 0
        else f"{int(quality['revised_since_previous'].sum())} values changed between the last two fetches; see `quality/issues.csv`."
    )

    ei_load = comp["pc1_loadings"].get("ei_beneficiaries")
    ei_text = (
        f"Its loading on EI beneficiaries is {ei_load:+.2f}, the only negative one: during 2020 regular EI claims "
        "fell while the Canada Emergency Response Benefit replaced them, so that series moved against the others."
        if ei_load is not None and ei_load < 0 and min(comp["pc1_loadings"].values()) == ei_load
        else ""
    )
    contrib = comp["latest_contributions"]
    top = sorted(contrib.items(), key=lambda kv: -kv[1])
    text = f"""# Results: Alberta

All figures on this page are generated by `python scripts/results.py` from `outputs/alberta`, which `econ run --config configs/alberta.yaml` writes. Data were fetched {manifest["fetched_at"][:16].replace("T", " ")} UTC.

## Data

{len(cfg.series)} monthly series, {summary["observations"]:,} observations: eleven Statistics Canada vectors and the EIA WTI spot price. Each Statistics Canada coordinate was resolved through the Web Data Service and checked against the vector in the catalogue.

{table(lags)}

Publication lags are the largest gap between month end and first release over the last 24 months, using only release stamps that are still first releases (see [Methods](methods.md#publication-lags)).

## Data quality

{q_counts.get("ok", 0)} of {len(quality)} series passed every check (warnings: {q_counts.get("warn", 0)}, failures: {q_counts.get("fail", 0)}), judged as of the fetch date. {clean_text} {outlier_text} {revision_text}

## Composite activity index

![Composite index](img/composite.png)

In {pd.Period(comp["latest_period"], "M").strftime("%B %Y")} the index was {comp["latest_value"]:+.2f} standard deviations, higher than in {comp["latest_percentile"]:.0f}% of months since {comp["first_period"][:4]}, built from {comp["latest_n_series"]} of {len(comp["series"])} activity series (the latest month of a slower series was not yet out). The largest positive contributions were {listing([names[top[0][0]]])} ({top[0][1]:+.2f}) and {listing([names[top[1][0]]])} ({top[1][1]:+.2f}); the largest drags {listing([names[top[-1][0]]])} ({top[-1][1]:+.2f}) and {listing([names[top[-2][0]]])} ({top[-2][1]:+.2f}).

The first principal component over the months where all {len(comp["series"])} series exist (from {comp["pc1_first_period"]}) explains {comp["pc1_variance_share"]:.0%} of their variance and correlates {comp["equal_pc1_correlation"]:.2f} with the equal-weight index, so the simple weights do not hide a different common factor. {ei_text}

## Forecast backtests

{summary["backtest"]["forecasts_scored"]:,} forecasts were scored: five models, horizons of 1, 3, 6 and 12 months, and up to {int(origins["nunique"].max())} monthly origins per series (fewer for series whose tables start after 2015, since each model needs 60 months of history first). Every model was refit at every origin on data up to that month only.

![Backtest skill](img/backtest_skill.png)

**Against seasonal naive** (the benchmark named in the brief), the best model per series and horizon was more accurate in {sn_all} of {n_pairs} pairs ({sn_ex} of {n_pairs} outside March 2020 to December 2021). {miss_text}

**Against naive** (last month's value carried forward, the harder test for adjusted series), the best fitted model (ETS, SARIMA or regression) was more accurate in {nv_all} of {n_pairs} pairs ({nv_ex} of {n_pairs} outside the pandemic window).{naive_text}

{table(per_series)}

The chosen model is the one with the lowest backtest MASE averaged over the four horizons. Where it is "naive", no fitted model did better on average.

Prediction interval calibration, averaged over series and horizons (nominal 0.80):

{table(cov_tbl)}

## Nowcasts

![Manufacturing nowcast](img/nowcast_manufacturing.png)

Each nowcast is made 20 days after the end of the target month, using only indicators published by then (employment, housing starts and the WTI price; CPI comes out about 24 days after month end and is not used) and only target months already published. The benchmark is an autoregression on the target's own latest published growth.

{table(pd.DataFrame(nrows))}

{now_text} Monthly growth in these series is noisy, and the indicators explain only a small part of it.

## How to reproduce

```bash
pip install -e ".[dev,app]"
econ run --config configs/alberta.yaml     # fetch, validate, indicators, backtest, forecast, nowcast, brief
python scripts/results.py                   # this page and its figures
```

Numbers will differ slightly on a later date, because Statistics Canada publishes new months and revises recent ones.
"""
    (ROOT / "docs" / "results.md").write_text(text, encoding="utf-8")
    print(f"wrote {ROOT / 'docs' / 'results.md'}")


if __name__ == "__main__":
    main()
