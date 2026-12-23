# Dashboard

```bash
econ app --outputs outputs/alberta     # or outputs/demo after `econ demo`
```

The dashboard reads only the files a run wrote, so it opens instantly and shows exactly the numbers in the briefing note. It listens on localhost unless you pass `--address`.

| Tab | What it shows |
|---|---|
| Overview | The composite index with its principal-component check, each series' contribution to the latest month, and a card per indicator with its yearly change (green when the move is good news, red when bad). |
| Indicators | For a chosen series: its plain-language summary, history with the 12-month forecast and its 80% interval, yearly changes, and how its forecast model did in the backtest. |
| Forecast accuracy | A heatmap of every model's backtest score by series, for a chosen horizon, as MAE relative to seasonal naive, MASE or interval coverage; all months or without the pandemic window; and the table of where the best model beat the benchmark. |
| Nowcasts | Each target's nowcast against the published figure and the benchmark, month by month, with its error record and the current nowcasts. |
| Data quality | One row per series with every check, and the issues found, filterable by severity. |
| Sources | The manifest: table, vector, history, lag and licence of every series. |
| Briefing note | The note as written by `econ brief`. |

![Overview](img/app-overview.png)

![Indicators](img/app-indicators.png)

![Forecast accuracy](img/app-backtest.png)

![Nowcasts](img/app-nowcast.png)
