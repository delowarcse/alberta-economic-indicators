# Configuration reference

One YAML file holds the series catalogue and the run settings. It is validated before anything runs; unknown keys are refused, so a typo is reported rather than ignored.

## Top level

| Key | Default | Meaning |
|---|---|---|
| `name` | required | Shown in the briefing note and dashboard. |
| `outputs` | `outputs/run` | Folder for the store and all outputs, relative to where `econ` runs. |
| `sample` | none | Load a saved snapshot instead of fetching: `bundled` (the packaged sample) or a folder written by `econ snapshot`. |
| `series` | required | The catalogue: a list of series, below. |
| `backtest` | see below | Backtest settings. |
| `forecast_horizon` | 12 | Months forecast by `econ forecast`, 1 to 12. |
| `nowcast` | no targets | Nowcast settings. |
| `composite` | see below | Composite index settings. |
| `freshness_tolerance_days` | 10 | Slack added to each publication lag before a series counts as late. |
| `outlier_threshold` | 5.0 | Robust z-score above which a monthly change is listed as an outlier. |

## Series

| Key | Default | Meaning |
|---|---|---|
| `id` | required | Lower case letters, digits and underscores; unique. |
| `name` | required | Display name. |
| `source` | required | One of the three source types below. |
| `units` | required | Units as published, for example `thousands of dollars`. |
| `seasonally_adjusted` | required | `true` or `false`. |
| `transform` | `log` | `log` for positive quantities (changes in percent), `level` for rates (changes in points). |
| `rise_means` | `neutral` | `good`, `bad` or `neutral`: how to read a rise. |
| `activity` | `false` | Include in the composite activity index. |
| `drivers` | `[]` | Series ids the regression model may use. |
| `publication_lag_days` | measured | Days from month end to first release. Measured from release times when the source has them; required for sources that do not, or 30 days is assumed with a warning. |
| `description` | empty | What exactly the series is. |

### Source types

```yaml
source: {type: statcan, table: 14-10-0287-01, coordinate: "10.3.1.1.1.1", vector: 2064512}
source: {type: eia, series: RWTC}
source: {type: csv, path: data/my_series.csv, date_column: date, value_column: value, release_column: released}
```

- `statcan`: `table` as printed on the table page; `coordinate` in quotes, one member id per dimension (find them with `econ lookup`); `vector` optional and checked when given.
- `eia`: an EIA petroleum series key with a monthly history workbook at `https://www.eia.gov/dnav/pet/hist_xls/<key>m.xls`.
- `csv`: `date_column` and `value_column` default to `date` and `value`; `release_column` is optional.

## backtest

| Key | Default | Meaning |
|---|---|---|
| `horizons` | `[1, 3, 6, 12]` | Months ahead to score, each 1 to 12. |
| `origins` | 60 (Alberta config: 120) | Number of monthly forecast origins, counted back from the latest month. |
| `min_train` | 96 (Alberta config: 60) | Months of history before the first origin. |
| `max_train` | 240 | Training window cap, to keep fits fast. |
| `coverage` | 0.8 | Nominal coverage of prediction intervals. |
| `models` | all five | Any of `seasonal_naive`, `naive`, `ets`, `sarima`, `regression`. Seasonal naive is always added as the benchmark. |
| `exclude` | `["2020-03", "2021-12"]` | Target months also reported separately; `null` to turn off. |

## nowcast

```yaml
nowcast:
  evaluate_months: 72
  min_train: 48
  targets:
    - target: retail_sales
      indicators: [employment, housing_starts, wti]
      days_after_month_end: 20
```

Indicators with a publication lag longer than `days_after_month_end` are left out automatically.

## composite

| Key | Default | Meaning |
|---|---|---|
| `min_series` | 4 | Months with fewer activity series than this are left blank. |
| `smoothing` | 3 | Months in the moving average applied before the yearly change. |

If no series has `activity: true`, the composite index is skipped.
