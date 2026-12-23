# alberta-economic-indicators

A reproducible pipeline, honestly backtested forecasts, pseudo-real-time nowcasts and a dashboard for Alberta's monthly economic indicators, built on Statistics Canada open data.

[![CI](https://github.com/delowarcse/alberta-economic-indicators/actions/workflows/ci.yml/badge.svg)](https://github.com/delowarcse/alberta-economic-indicators/actions/workflows/ci.yml)
[![Docs](https://img.shields.io/badge/docs-GitHub%20Pages-blue)](https://delowarcse.github.io/alberta-economic-indicators/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)](pyproject.toml)

## Why this matters

Analysts who brief on the economy pull the same dozen series every month from different tables, recompute the same changes in spreadsheets, and often forecast with methods nobody has checked against what actually happened. Figures are revised after publication, series come out on different days, and a chart built last month quietly goes stale. This tool makes the monthly briefing one command: it fetches the data with a record of exactly what was received, checks it, computes the indicators and a composite index, and only reports a forecast method after scoring it on months it had not seen, against simple benchmarks.

## What it does

- **Fetches** twelve Alberta series (eleven Statistics Canada vectors and the EIA WTI oil price) through the Statistics Canada Web Data Service, with a manifest of URLs, vector ids, licences, release times and SHA-256 hashes. Every fetch is kept in DuckDB, and the data are exported to Parquet and CSV for Excel or Power BI.
- **Checks** the data: gaps, duplicates, source quality flags, freshness against each series' measured publication lag, robust outliers, and values revised since the last fetch.
- **Computes** monthly and yearly changes, 3-month averages, each series' position against its own history, and a composite activity index from standardized growth rates, with a principal-component check on its equal weights.
- **Forecasts** with seasonal naive, naive, ETS, SARIMA and a regression on leading drivers, scored by rolling-origin backtests at 1, 3, 6 and 12 months (MASE, MAE relative to the benchmark, interval coverage). Each series uses the model with the best backtest record, never the best in-sample fit.
- **Nowcasts** slow series (manufacturing and retail sales) from series released earlier, evaluated in pseudo-real time: nothing is used before its release date.
- **Writes** a Markdown briefing note and serves a Streamlit dashboard, both with plain-language summaries.
- **Runs on any province, any Statistics Canada vector or your own CSV files** through one YAML catalogue.

![Dashboard overview](docs/img/app-overview.png)

## Quick start

```bash
pip install "alberta-economic-indicators[app]"
econ demo                          # all steps on the bundled real data, offline, about a minute
econ app --outputs outputs/demo    # the dashboard
```

From a clone, with live data:

```bash
git clone https://github.com/delowarcse/alberta-economic-indicators
cd alberta-economic-indicators
pip install -e ".[dev,app]"
econ run --config configs/alberta.yaml    # fetch, validate, indicators, backtest, forecast, nowcast, brief
```

No Python? `docker build -t econ . && docker run --rm -p 8501:8501 econ` builds the demo and serves the dashboard on http://localhost:8501. The [getting started guide](https://delowarcse.github.io/alberta-economic-indicators/getting-started/) lists every command and output file.

## Method

1. **Catalogue.** Each series is defined in YAML: table, coordinate and vector, units, seasonal adjustment, model scale (log for quantities, level for rates) and what a rise means. `econ fetch` checks that each coordinate still resolves to its vector.
2. **Publication lags.** WDS stamps each value with the release that last revised it. The tool keeps only stamps that are still first releases (earlier than every later month's, and within 75 days of month end) and takes the largest lag over two years, so no backtest assumes data came out sooner than it did.
3. **Composite index.** Yearly changes of 3-month averages, signed so higher is better (unemployment and EI claims count against), standardized, and averaged with equal weights. Equal weights are easy to state and do not move with revisions; the first principal component is reported as a check.
4. **Backtests.** At up to 120 monthly origins every model is refit on data up to that month and forecasts 1 to 12 months ahead. Model orders are fixed, so the backtest measures one method rather than a different model each month. Scores are reported for all months and without March 2020 to December 2021.
5. **Two benchmarks.** Seasonal naive is the benchmark named in the brief, but for seasonally adjusted series it is easy to beat. The harder test, last month's value (naive), is reported alongside it.
6. **Nowcasts.** Made 20 days after month end, using only indicators published by then and only target months already released; scored against the same regression without the indicators.

Trade-offs: fixed model orders are not tuned per series; intervals assume normal errors (the coverage column shows where that fails); past revisions are not replayed, so backtests use today's vintage on the real release calendar. Details in [Methods](https://delowarcse.github.io/alberta-economic-indicators/methods/).

## Results

From `econ run --config configs/alberta.yaml` on data fetched 2026-12-23; full tables in [docs/results.md](docs/results.md).

- **Data:** 12 series, 4,532 monthly observations; all 12 passed every check (no gaps, duplicates or quality flags). Measured publication lags range from 4 days (Labour Force Survey) to 61 days (crude oil production).
- **Composite index:** +0.49 standard deviations in October 2026, higher than in 81% of months since 1993, led by manufacturing and retail sales. The equal-weight and principal-component versions correlate at 0.98.
- **Backtests:** 23,980 forecasts scored. The best model beat **seasonal naive** in 44 of 48 series-horizon pairs; the four exceptions are exact 12-month ties with naive. Against the harder **naive** benchmark, the best fitted model won in 31 of 48 pairs (38 of 48 outside the pandemic window). It won at every horizon for CPI, weekly earnings and crude oil production by wide margins, and for building permits, housing starts and retail sales by small ones. It did not beat naive for the unemployment rate, manufacturing sales or the oil price, where last month's value remains the forecast to beat. For EI beneficiaries every fitted model did worse than naive (on average 1.9 times its error), because the 2020 switch to the Canada Emergency Response Benefit broke the series.
- **Intervals:** 80% prediction intervals covered 81% to 84% of outcomes for the fitted models and naive, and 77% for seasonal naive.
- **Nowcasts:** the bridge regression cut error against its benchmark by 8% for manufacturing sales (72 months) and 3% for retail sales (68 months); the gains are real but modest.

![Backtest skill](docs/img/backtest_skill.png)

Reproduce: `econ run --config configs/alberta.yaml` then `python scripts/results.py`, which regenerates the results page and figures from the outputs. Numbers move slightly as Statistics Canada publishes and revises.

## Data

| Source | Series | Licence |
|---|---|---|
| [Statistics Canada](https://www150.statcan.gc.ca/n1/en/type/data) via the [Web Data Service](https://www.statcan.gc.ca/en/developers/wds) | Labour Force Survey employment and unemployment rate (14-10-0287-01), CPI (18-10-0004-01), average weekly earnings (14-10-0223-01), retail trade (20-10-0056-01), manufacturing sales (16-10-0048-01), housing starts (34-10-0158-01), building permits (34-10-0292-01), EI regular beneficiaries (14-10-0011-01), crude oil production (25-10-0063-01), merchandise exports (12-10-0175-01) | [Statistics Canada Open Licence](https://www.statcan.gc.ca/en/reference/licence) |
| [U.S. Energy Information Administration](https://www.eia.gov/dnav/pet/hist/LeafHandler.ashx?n=PET&s=RWTC&f=M) | WTI crude oil spot price, monthly (RWTC) | Public domain |

All downloaded on 2026-12-23. Vector ids, coordinates and notes on each series (two tables in the brief have been replaced by newer ones) are in [docs/data.md](docs/data.md). The bundled sample in `data/sample/` is the full history of the twelve series (28 KB), so the demo runs on real data. Source: Statistics Canada; this does not constitute an endorsement by Statistics Canada of this product.

## Governance and privacy

- **No personal information.** Every series is a published provincial or market aggregate.
- **Data minimization and offline by default.** Only `econ fetch` and `econ lookup` touch the network, and only Statistics Canada and the EIA. There are no API keys and no other services.
- **Provenance.** The manifest records every request, its hash and the licence of every series; raw responses are kept; every fetch stays in the store, so any number can be traced to what was received and when. This supports the documentation and accuracy expectations that Alberta's Access to Information Act (ATIA) and Protection of Privacy Act (POPA) set for public bodies' records, although this project makes no claim of compliance on anyone's behalf.
- **Honest reporting.** Forecast methods are reported only with their backtest record against benchmarks, including where they lose.

## Limitations and next steps

- Monthly series only; quarterly GDP and other quarterly data would need a frequency-aware model set.
- Revisions are tracked from the first fetch onward; replaying earlier vintages would make the nowcast evaluation fully real time.
- Model orders are fixed; an automatic order search scored inside the backtest is a natural extension.
- The composite index uses each series' full-history standardization, so past values shift slightly as data arrive.
- Next: a vintage archive, more nowcast targets, and catalogues for other provinces.

## Documentation and community

[Documentation](https://delowarcse.github.io/alberta-economic-indicators/) | [Use it on your own series](https://delowarcse.github.io/alberta-economic-indicators/own-data/) | [Configuration](https://delowarcse.github.io/alberta-economic-indicators/configuration/) | [FAQ](https://delowarcse.github.io/alberta-economic-indicators/faq/) | [Contributing](CONTRIBUTING.md) | [Code of conduct](CODE_OF_CONDUCT.md) | [Security](SECURITY.md) | [Changelog](CHANGELOG.md) | [Cite](CITATION.cff)

## Author

Delowar Hossain, PhD. [linkedin.com/in/delowar-hossain-phd-2bb479b9](https://www.linkedin.com/in/delowar-hossain-phd-2bb479b9)
