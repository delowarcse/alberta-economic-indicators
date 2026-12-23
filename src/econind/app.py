"""Streamlit dashboard over a run's output folder.

    econ app --outputs outputs/alberta

It only reads the files the pipeline wrote, so it starts instantly and shows
exactly the numbers in the briefing note.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

# Okabe-Ito colours: distinguishable with the common forms of colour blindness.
ACTUAL = "#0072B2"
FORECAST = "#D55E00"
BENCH = "#7f7f7f"
GOOD = "#009E73"
BAD = "#CC3311"
MODEL_NAMES = {
    "seasonal_naive": "Seasonal naive",
    "naive": "Naive (last value)",
    "ets": "Exponential smoothing",
    "sarima": "SARIMA",
    "regression": "Regression with drivers",
}


def outputs_dir() -> Path:
    # A hosted copy or a headless test cannot pass arguments, so an
    # environment variable is accepted too.
    p = argparse.ArgumentParser()
    p.add_argument("--outputs", default=os.environ.get("ECON_OUTPUTS", "outputs/demo"))
    args, _ = p.parse_known_args(sys.argv[1:])
    return Path(args.outputs)


@st.cache_data
def load(out: str) -> dict:
    o = Path(out)

    def csv(rel, **kw):
        p = o / rel
        return pd.read_csv(p, **kw) if p.exists() and p.stat().st_size > 1 else pd.DataFrame()

    def js(rel):
        p = o / rel
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}

    return {
        "manifest": js("manifest.json"),
        "obs": csv("data/observations.csv"),
        "latest": csv("indicators/latest.csv"),
        "ind": csv("indicators/indicators.csv"),
        "comp": csv("composite/index.csv"),
        "comp_summary": js("composite/summary.json"),
        "quality": csv("quality/summary.csv"),
        "issues": csv("quality/issues.csv"),
        "board": csv("backtest/scoreboard.csv"),
        "selection": csv("backtest/selection.csv"),
        "beats": csv("backtest/beat_table.csv"),
        "forecasts": csv("forecast/forecasts.csv"),
        "now_eval": csv("nowcast/evaluation.csv"),
        "now_scores": csv("nowcast/scores.csv"),
        "now_current": csv("nowcast/current.csv"),
        "brief": (o / "brief.md").read_text(encoding="utf-8") if (o / "brief.md").exists() else "",
    }


def month(p: str) -> str:
    return pd.Period(p, "M").strftime("%b %Y")


def fmt(x: float) -> str:
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "n/a"
    return f"{x:,.0f}" if abs(x) >= 10000 else f"{x:,.1f}"


def chg(x: float, unit: str) -> str:
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "n/a"
    return f"{x:+.1f}{'%' if unit == '%' else ' pts'}"


def layout(fig: go.Figure, title: str, height: int = 380) -> go.Figure:
    fig.update_layout(
        title=title,
        height=height,
        margin=dict(l=10, r=10, t=50, b=10),
        legend=dict(orientation="h", yanchor="bottom", y=1.0, x=0),
        hovermode="x unified",
        template="plotly_white",
    )
    return fig


def cards(d: dict) -> None:
    latest = d["latest"]
    cols = st.columns(4)
    for i, r in enumerate(latest.itertuples()):
        with cols[i % 4]:
            delta = r.yoy
            # Streamlit colours a positive delta green; flip it where a rise is bad news.
            color = "normal" if r.rise_means == "good" else "inverse" if r.rise_means == "bad" else "off"
            st.metric(
                f"{r.name} ({month(r.period)})",
                fmt(r.value),
                f"{chg(delta, r.change_unit)} y/y",
                delta_color=color,
                help=r.summary,
            )


def tab_overview(d: dict) -> None:
    cs = d["comp_summary"]
    st.subheader("Composite activity index")
    comp = d["comp"]
    names = dict(zip(d["latest"]["series_id"], d["latest"]["name"], strict=True))
    if not comp.empty:
        comp = comp.assign(period=pd.to_datetime(comp["period"])).dropna(subset=["equal"])
        fig = go.Figure()
        fig.add_trace(
            go.Scatter(
                x=comp["period"],
                y=comp["equal"],
                name="Equal weights (headline)",
                line=dict(color=ACTUAL, width=2),
            )
        )
        fig.add_trace(
            go.Scatter(
                x=comp["period"],
                y=comp["pc1"],
                name="First principal component",
                line=dict(color=BENCH, dash="dot"),
            )
        )
        fig.add_hline(y=0, line_color="#bbbbbb")
        st.plotly_chart(
            layout(fig, "Standard deviations from each series' long-run average growth"), width="stretch"
        )
    if cs:
        from econind.brief import composite_sentence

        st.markdown(composite_sentence(cs, names))
        st.caption(
            f"Built from year-over-year changes of {cs['smoothing_months']}-month averages of "
            f"{len(cs['series'])} activity series, signed so that higher is better and standardized. "
            f"The equal-weight and principal-component versions correlate at {cs['equal_pc1_correlation']:.2f} "
            f"since {cs['pc1_first_period']}."
        )
        contrib = pd.Series(cs["latest_contributions"]).sort_values()
        fig = go.Figure(
            go.Bar(
                x=contrib.values,
                y=[names.get(c, c) for c in contrib.index],
                orientation="h",
                marker_color=[GOOD if v > 0 else BAD for v in contrib.values],
            )
        )
        st.plotly_chart(
            layout(fig, f"Contributions to the index, {month(cs['latest_period'])}", 320), width="stretch"
        )
    st.subheader("Latest readings")
    cards(d)


def series_chart(d: dict, sid: str, name: str) -> None:
    obs = d["obs"]
    o = obs[obs.series_id == sid].assign(period=lambda x: pd.to_datetime(x["period"]))
    years = st.slider("Years shown", 3, 30, 10, key=f"years_{sid}")
    start = o["period"].max() - pd.DateOffset(years=years)
    o = o[o["period"] >= start]
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=o["period"], y=o["value"], name="Actual", line=dict(color=ACTUAL, width=2)))
    fc = d["forecasts"]
    if not fc.empty:
        f = fc[(fc.series_id == sid) & fc["selected"]].assign(period=lambda x: pd.to_datetime(x["period"]))
        if len(f):
            # Join the fan to the last actual so the line is continuous.
            last = o.iloc[-1]
            x = [last["period"], *f["period"]]
            fig.add_trace(
                go.Scatter(
                    x=x + x[::-1],
                    y=[last["value"], *f["hi"]] + [last["value"], *f["lo"]][::-1],
                    fill="toself",
                    fillcolor="rgba(213,94,0,0.15)",
                    line=dict(width=0),
                    name=f"{int(f['coverage'].iloc[0] * 100)}% interval",
                    hoverinfo="skip",
                )
            )
            fig.add_trace(
                go.Scatter(
                    x=x,
                    y=[last["value"], *f["forecast"]],
                    name=f"Forecast ({MODEL_NAMES.get(f['model'].iloc[0])})",
                    line=dict(color=FORECAST, dash="dash"),
                )
            )
    st.plotly_chart(layout(fig, name), width="stretch")


def tab_indicators(d: dict) -> None:
    latest = d["latest"]
    names = dict(zip(latest["name"], latest["series_id"], strict=True))
    name = st.selectbox("Indicator", list(names))
    sid = names[name]
    row = latest.set_index("series_id").loc[sid]
    st.markdown(row["summary"])
    series_chart(d, sid, f"{name} ({row['units']})")
    ind = d["ind"]
    i = ind[ind.series_id == sid].assign(period=lambda x: pd.to_datetime(x["period"])).dropna(subset=["yoy"])
    fig = go.Figure(
        go.Bar(x=i["period"], y=i["yoy"], marker_color=[GOOD if v >= 0 else BAD for v in i["yoy"]])
    )
    unit = "percent" if row["change_unit"] == "%" else "percentage points"
    st.plotly_chart(layout(fig, f"Year-over-year change ({unit})", 300), width="stretch")
    sel = d["selection"]
    if not sel.empty and sid in set(sel["series_id"]):
        r = sel.set_index("series_id").loc[sid]
        verdict = "beat" if r["beats_benchmark"] else "did not beat"
        st.caption(
            f"The forecast uses {MODEL_NAMES.get(r['model'], r['model']).lower()}, the model with the lowest backtest error "
            f"(mean MASE {r['mean_mase']:.2f}); it {verdict} the seasonal naive benchmark (mean MASE {r['benchmark_mase']:.2f})."
        )


def tab_backtest(d: dict) -> None:
    board = d["board"]
    if board.empty:
        st.info("No backtest results in this folder. Run `econ backtest`.")
        return
    sample = st.radio(
        "Targets",
        ["all", "excluding_window"],
        horizontal=True,
        format_func=lambda s: "All months" if s == "all" else "Excluding March 2020 to December 2021",
    )
    b = board[board["sample"] == sample]
    metric = st.radio(
        "Score",
        ["rel_mae", "mase", "coverage"],
        horizontal=True,
        format_func={
            "rel_mae": "MAE relative to seasonal naive",
            "mase": "MASE",
            "coverage": "Interval coverage",
        }.get,
    )
    horizon = st.select_slider(
        "Horizon (months)", sorted(b["horizon"].unique()), value=sorted(b["horizon"].unique())[0]
    )
    hb = b[b.horizon == horizon]
    if metric == "rel_mae":
        # The benchmark is 1 by definition, so its column says nothing.
        hb = hb[hb.model != "seasonal_naive"]
    names = dict(zip(d["latest"]["series_id"], d["latest"]["name"], strict=True))
    h = hb.pivot_table(index="series_id", columns="model", values=metric)
    h.index = [names.get(i, i) for i in h.index]
    h.columns = [MODEL_NAMES.get(c, c) for c in h.columns]
    mid = 0.8 if metric == "coverage" else 1.0
    fig = go.Figure(
        go.Heatmap(
            z=h.values,
            x=h.columns,
            y=[s.replace("_", " ") for s in h.index],
            zmid=mid,
            colorscale="RdBu" if metric == "coverage" else "RdBu_r",
            text=np.round(h.values, 2),
            texttemplate="%{text}",
            hovertemplate="%{y}, %{x}: %{z:.2f}<extra></extra>",
        )
    )
    st.plotly_chart(layout(fig, f"{horizon}-month-ahead scores", 460), width="stretch")
    if metric == "rel_mae":
        st.caption(
            "Below 1 (blue) means the model's average error was smaller than the seasonal naive forecast's on the same months."
        )
    elif metric == "mase":
        st.caption(
            "Mean absolute error scaled by the in-sample error of a seasonal naive forecast. Below 1 is better than that yardstick."
        )
    else:
        st.caption(
            "Share of actual values inside the 80% prediction interval. Well-calibrated intervals sit near 0.80."
        )
    beats = d["beats"]
    if not beats.empty:
        bb = beats[beats["sample"] == sample]
        n_beat = int(bb["beats_seasonal_naive"].sum())
        st.markdown(
            f"The best model beat seasonal naive in **{n_beat} of {len(bb)}** series and horizon pairs."
        )
        show = bb.assign(best_model=bb["best_model"].map(MODEL_NAMES)).rename(
            columns={"best_rel_mae": "relative MAE"}
        )
        st.dataframe(
            show[["series_id", "horizon", "best_model", "relative MAE", "n", "beats_seasonal_naive"]],
            hide_index=True,
            width="stretch",
        )


def tab_nowcast(d: dict) -> None:
    ev, sc, cur = d["now_eval"], d["now_scores"], d["now_current"]
    if ev.empty:
        st.info("No nowcast targets in this run.")
        return
    names = dict(zip(d["latest"]["series_id"], d["latest"]["name"], strict=True))
    tgt = st.selectbox("Target", sorted(ev["target"].unique()), format_func=lambda t: names.get(t, t))
    e = ev[ev.target == tgt].assign(period=lambda x: pd.to_datetime(x["period"]))
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(x=e["period"], y=e["actual_growth"] * 100, name="Actual", line=dict(color=ACTUAL, width=2))
    )
    fig.add_trace(
        go.Scatter(
            x=e["period"], y=e["bridge_growth"] * 100, name="Bridge nowcast", line=dict(color=FORECAST)
        )
    )
    fig.add_trace(
        go.Scatter(
            x=e["period"], y=e["benchmark_growth"] * 100, name="Benchmark", line=dict(color=BENCH, dash="dot")
        )
    )
    st.plotly_chart(
        layout(fig, "Monthly growth, percent: the nowcast made before release vs what was published"),
        width="stretch",
    )
    s = sc[(sc.target == tgt) & (sc["sample"] == "all")]
    if len(s):
        r = s.iloc[0]
        st.markdown(
            f"Over {int(r['n'])} months ({r['first']} to {r['last']}), the bridge regression on "
            f"{', '.join(names.get(i, i) for i in r['indicators_used'].split(','))} had a root mean squared error of "
            f"{r['rmse_bridge']:.2f} points against {r['rmse_benchmark']:.2f} for the benchmark "
            f"(ratio {r['relative_rmse']:.2f}; below 1 means the indicators helped)."
        )
    c = cur[cur.target == tgt] if not cur.empty else cur
    if len(c):
        st.markdown("**Nowcasts for months not yet published**")
        show = pd.DataFrame(
            {
                "Month": c["period"],
                "Based on published data through": c["based_on_target_through"],
                "Monthly change, %": c["growth"].round(1),
                "80% range, %": [
                    f"{lo:+.1f} to {hi:+.1f}" for lo, hi in zip(c["growth_lo"], c["growth_hi"], strict=True)
                ],
                "Nowcast level": c["nowcast"].map(fmt),
                "80% range": [f"{fmt(lo)} to {fmt(hi)}" for lo, hi in zip(c["lo"], c["hi"], strict=True)],
            }
        )
        st.dataframe(show, hide_index=True, width="stretch")


def tab_quality(d: dict) -> None:
    q = d["quality"]
    st.markdown(
        f"{(q['status'] == 'ok').sum()} of {len(q)} series passed every check "
        f"(freshness judged as of {q['checked_as_of'].iloc[0]})."
    )
    st.dataframe(q, hide_index=True, width="stretch")
    iss = d["issues"]
    if not iss.empty:
        level = st.multiselect("Severity", ["fail", "warn", "info"], default=["fail", "warn", "info"])
        st.dataframe(iss[iss["severity"].isin(level)], hide_index=True, width="stretch")
        st.caption(
            "Outliers are listed for information: most are real events, such as April 2020, not data errors."
        )


def tab_sources(d: dict) -> None:
    m = d["manifest"]
    if not m:
        return
    st.markdown(f"Fetched {m['fetched_at']} ({m.get('origin', '')}).")
    st.dataframe(pd.DataFrame(m["series"]), hide_index=True, width="stretch")
    st.markdown(
        "Statistics Canada data: [Statistics Canada Open Licence](https://www.statcan.gc.ca/en/reference/licence). "
        "EIA data: public domain."
    )


def main() -> None:
    st.set_page_config(page_title="Economic indicators", layout="wide")
    out = outputs_dir()
    if not (out / "indicators" / "latest.csv").exists():
        st.error(f"No results in {out}. Run `econ demo` or `econ run --config ...` first.")
        return
    d = load(str(out))
    name = d["manifest"].get("series", [{}])
    st.title("Economic indicators dashboard")
    st.caption(
        f"Results folder: {out}. Data fetched {d['manifest'].get('fetched_at', '')[:10]}; {len(name)} series."
    )
    tabs = st.tabs(
        [
            "Overview",
            "Indicators",
            "Forecast accuracy",
            "Nowcasts",
            "Data quality",
            "Sources",
            "Briefing note",
        ]
    )
    with tabs[0]:
        tab_overview(d)
    with tabs[1]:
        tab_indicators(d)
    with tabs[2]:
        tab_backtest(d)
    with tabs[3]:
        tab_nowcast(d)
    with tabs[4]:
        tab_quality(d)
    with tabs[5]:
        tab_sources(d)
    with tabs[6]:
        st.markdown(d["brief"])


main()
