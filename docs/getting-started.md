# Getting started

## Install

Python 3.10 or newer.

```bash
pip install alberta-economic-indicators            # the pipeline
pip install "alberta-economic-indicators[app]"     # plus the dashboard
```

Or from a clone:

```bash
git clone https://github.com/delowarcse/alberta-economic-indicators
cd alberta-economic-indicators
pip install -e ".[dev,app]"
```

If you cannot install Python packages, use Docker:

```bash
docker build -t econ .
docker run --rm -p 8501:8501 econ        # builds the demo, then serves the dashboard on http://localhost:8501
```

## Run the demo

```bash
econ demo
```

The demo reads the twelve Alberta series from a snapshot bundled with the package, so it needs no network and no credentials. It runs every step (validation, indicators, composite index, backtests with 12 origins, forecasts, nowcasts, briefing note) into `outputs/demo/` in a few minutes, and prints the headline and the latest readings.

Open the dashboard on the result:

```bash
econ app --outputs outputs/demo
```

## Run on live data

```bash
econ run --config configs/alberta.yaml
```

This fetches the current data from Statistics Canada and the EIA, then runs every step with 120 backtest origins. With four processes it takes about seven minutes, almost all of it in the backtests. Results go to `outputs/alberta/`, and the briefing note to `outputs/alberta/brief.md`.

Each step can also be run on its own, in this order:

```bash
econ fetch      --config configs/alberta.yaml
econ validate   --config configs/alberta.yaml
econ indicators --config configs/alberta.yaml
econ backtest   --config configs/alberta.yaml
econ forecast   --config configs/alberta.yaml
econ nowcast    --config configs/alberta.yaml
econ brief      --config configs/alberta.yaml
```

Run `econ fetch` again next month: the store keeps every fetch, and `econ validate` reports the values Statistics Canada revised in between.

## What you get

| File | What it holds |
|---|---|
| `manifest.json` | every request, its SHA-256 hash, licences, vector ids, release times and publication lags |
| `data/observations.parquet`, `.csv`, `wide.csv` | the tidy long table, and one column per series for Excel or Power BI |
| `quality/summary.csv`, `issues.csv` | one row per series with its check results; every issue found |
| `indicators/latest.csv` | latest value, monthly and yearly change, position against history, a plain-language summary |
| `composite/index.csv`, `summary.json` | the composite activity index, its components and contributions |
| `backtest/scoreboard.csv`, `beat_table.csv`, `selection.csv` | backtest scores by series, model and horizon; whether models beat the benchmarks; the model chosen for each series |
| `forecast/forecasts.csv` | 12-month forecasts with prediction intervals from every model, with the chosen one marked |
| `nowcast/scores.csv`, `current.csv` | the nowcast record against its benchmark, and nowcasts for months not yet published |
| `brief.md` | the monthly briefing note |
