# Methods

## Fetching and the manifest

`econ fetch` makes two requests to the Statistics Canada Web Data Service for all catalogue series at once: `getSeriesInfoFromCubePidCoord` turns each table and coordinate into a vector id (and fails if it differs from the catalogue), and `getBulkVectorDataByRange` returns the full history of every vector with the release time of each point. EIA series come from EIA's published workbook for the series. Raw responses are kept under `data/raw/<timestamp>/`, and `manifest.json` records each request's URL, body, size and SHA-256 hash, with the licence, vector, title, history and publication lag of every series.

Every fetch is appended to a DuckDB file (`econ.duckdb` in the outputs folder) rather than replacing the last one, so revisions between fetches can be measured.

## Publication lags

A nowcast or backtest has to know when each month's value became public. WDS stamps each point with the release that last changed it, not the one that first published it: seasonally adjusted series are re-estimated for months after release, and every re-estimate moves the stamp. A month counts as a first release only if its stamp is earlier than every later month's (it cannot have been revised after they came out) and within 75 days of month end (every monthly Statistics Canada series is first released well within that). The newest month always qualifies. The lag used is the largest such gap over the last 24 months, so no step assumes data arrived sooner than it did. A catalogue value in `publication_lag_days` overrides the measurement.

## Data checks

| Check | What fails it | Severity |
|---|---|---|
| gaps | a month missing between the first and last period | warn |
| duplicates | a month received more than once (the last row is used) | warn |
| missing | a row with no value, or flagged not available | warn |
| quality | source flag E (use with caution) or F (too unreliable to be published) | warn |
| freshness | the latest month is older than the publication lag says it should be, with 10 days of slack | warn, fail at 3 months behind |
| outliers | a monthly change (for unadjusted series, the monthly change in the yearly rate) more than 5 robust standard deviations from typical, using the median absolute deviation | info |
| revisions | a value changed, or a month disappeared, since the previous fetch | info, warn for a lost month |

Outliers are information, not errors: in this data they are real events, mostly spring 2020.

## Indicators

For each series and month: the value, the monthly change, the yearly change, the 3-month average and its yearly change. Changes are percent for quantities and percentage points for rates. Each month's yearly change is placed against all earlier months as a percentile and as a z-score (over at least 24 months). For unadjusted series the monthly change is computed but the briefing note reads only the yearly one.

## Composite activity index

Each series marked `activity: true` is smoothed with a 3-month average, turned into a yearly change, signed so that a higher number is better news (unemployment and EI beneficiaries are flipped), and standardized by its own mean and standard deviation. The headline index is the equal-weight mean of the standardized changes available in a month, left blank when fewer than 4 are available.

Equal weights are a choice that is easy to state and does not move when data are revised. As a check, the first principal component of the same components is computed over the months where every series exists; if it correlates highly with the equal-weight index, the simple weights are not hiding a different common factor. Yearly changes of smoothed series are used rather than monthly changes because three of the nine series are not seasonally adjusted.

The standardization uses each series' full history, so the index for past months changes slightly as new months arrive. The index starts in different years for different series, and the ragged edge (slow series not yet out for the latest month) means the latest value rests on fewer series; the number used is reported with it.

## Forecast models

All models work on the log of quantities and the level of rates, and forecast up to 12 months.

| Model | Seasonally adjusted series | Unadjusted series |
|---|---|---|
| seasonal naive | the value 12 months earlier | same |
| naive | the last value | same |
| ETS | additive errors, damped additive trend | plus additive seasonality |
| SARIMA | ARIMA(1,1,1) with drift for quantities | ARIMA(1,1,1)(0,1,1)12 |
| regression | direct regression, one per horizon, of the yearly change h months ahead on the current yearly change, its latest monthly move, and each driver's current yearly change | same |

Orders are fixed rather than searched at each origin, so a backtest measures one method, not a different model every month. The regression model forecasts the change directly at each horizon, so it never has to forecast its drivers.

## Rolling-origin backtests

For each series, the last 120 months (or fewer, once each model has 60 months of training data) are forecast origins. At each origin every model is refit on data up to that month only (at most the last 240 months), and forecasts 1, 3, 6 and 12 months ahead are compared with what was later published.

- **MASE**: mean absolute error over the in-sample mean absolute error of the seasonal naive method on the same training window (Hyndman and Koehler, 2006).
- **Relative MAE**: the model's MAE over the seasonal naive MAE on exactly the same target months: the out-of-sample skill against the benchmark.
- **Coverage**: the share of actual values inside the 80% prediction interval.

Scores are reported for all target months and again without March 2020 to December 2021, so the pandemic shock does not decide every comparison. The model used for each series' forecast is the one with the lowest backtest MASE averaged over the four horizons: never in-sample fit.

Seasonal naive is the benchmark named in the project brief, but for a seasonally adjusted series it is easy to beat, since the seasonality has already been removed. The beat table therefore also reports the best fitted model against naive (last month's value), which is the harder test.

## Nowcasting

A slow series (manufacturing sales out about 44 days after month end, retail sales about 48) is estimated for the latest month from series that come out sooner. The nowcast for month m is made a fixed number of days after m ends (20 by default). On that day:

- an indicator is used for month m only if its publication lag is no longer than that, so CPI (24 days) is left out of a 20-day nowcast;
- the target's own latest known month is m-k, the most recent month already released, counting each month as 28 days so February never makes data look earlier than it was;
- the bridge regression of the target's monthly growth on its own latest known growth and the indicators' growth in month m is fitted only on months whose target value was already published.

The benchmark is the same regression without the indicators. Both are evaluated month by month over the last 72 months. This is pseudo-real time: today's published values arranged on the real release calendar. Earlier vintages are not replayed, so a forecaster at the time would have seen slightly different numbers, and the scores may be a little better than they would have been then.

## Limits of the method

- Fixed model orders keep the backtest honest but are not tuned for each series.
- Intervals assume normally distributed errors on the model scale; the coverage column shows where that fails.
- Revisions are measured between fetches from now on; history before the first fetch is today's vintage.
