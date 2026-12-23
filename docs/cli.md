# Command line

Every command that works on a catalogue takes `--config` (default `configs/alberta.yaml`) and `--outputs` to override the outputs folder. Exit code 2 means a config or source problem, with a message saying what to fix.

| Command | What it does |
|---|---|
| `econ fetch` | Fetch every series (or load the configured snapshot), store it as a new fetch, write `manifest.json` and the data exports. `--raw-dir` sets where raw responses go (default `data/raw`). |
| `econ validate` | Run the data checks on the latest fetch against the previous one. `--as-of DATE` judges freshness at that date instead of the fetch time; `--strict` exits 1 if any series fails. |
| `econ indicators` | Changes, position against history, plain-language summaries and the composite index. |
| `econ backtest` | Rolling-origin backtests of every model. `--origins N` overrides the config, `--jobs N` sets parallel processes (default up to 4), `--series a b` limits it to some series. |
| `econ forecast` | Forecasts from every model, with each series' backtest choice marked. Needs `econ backtest` first. |
| `econ nowcast` | Evaluate the nowcast targets in pseudo-real time and nowcast the months not yet published. |
| `econ brief` | Write the Markdown briefing note (`--output` to choose the path). |
| `econ run` | All of the above in order. `--skip-backtest` reuses the last backtest, `--as-of` as for validate. |
| `econ demo` | Everything on the bundled sample, offline, into `outputs/demo` (`--outputs` to change). |
| `econ app` | Open the dashboard on an outputs folder (`--outputs`, `--port`, `--address`, `--headless`). |
| `econ lookup TABLE` | List a Statistics Canada table's dimensions and member ids. `--find TEXT` filters members, `--limit N` caps the list. |
| `econ snapshot FOLDER` | Save the latest fetch as a snapshot that `sample:` can load. |
| `econ --version` | Print the version. |

`python -m econind` works the same as `econ`.
