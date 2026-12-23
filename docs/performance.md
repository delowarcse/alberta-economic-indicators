# Performance

Measured on a Windows 10 laptop with 8 logical processors, Python 3.12, on 2026-12-23.

| Run | Data | Time |
|---|---|---|
| `econ demo` | 12 series, 4,532 observations from the bundled snapshot; 12 backtest origins | about 63 seconds, 45 of them in the backtest |
| `econ run --config configs/alberta.yaml` | the same 12 series fetched live; 120 origins, 23,980 forecasts scored | 395 to 453 seconds, almost all in the backtest (4 processes) |
| `econ run --config examples/cities_csv.yaml` | 2 CSV series, 646 observations; 36 origins | about 2 minutes |
| `econ fetch` | 2 requests to Statistics Canada WDS (about 0.9 MB) and 1 EIA file | about 5 seconds |
| test suite | 66 tests | 30 to 60 seconds |

Every step except the backtest takes seconds. The backtest refits ETS and SARIMA at every origin; each series-origin costs about 0.7 seconds on one process, so the time grows with series x origins. Ways to shorten it:

- `--jobs N` runs series in parallel processes (default up to 4);
- `backtest.origins` sets how many months back to test (the demo uses 12, the Alberta run 120);
- `backtest.models` can drop ETS or SARIMA for a quick first look;
- `econ run --skip-backtest` reuses the last backtest when only the data or the brief changed.

Monthly series are small: the full history of 12 series is under 5,000 rows, and the DuckDB store keeps every fetch without becoming large (one fetch adds about 4,500 rows). The tool has not been tested on catalogues of more than about 20 series; a 100-series catalogue would need its backtest run with fewer origins or more processes.
