# Alberta economic indicators

A reproducible pipeline for monthly economic indicators: it fetches the series from Statistics Canada and other sources with a manifest, checks the data, computes the usual changes and a composite activity index, forecasts each series with the model that has the best rolling-origin backtest record, nowcasts slow series from faster ones without using data that was not yet published, and writes a briefing note and a dashboard.

It ships with a catalogue of twelve Alberta series, and runs on any province, any Statistics Canada vector or your own CSV files through one YAML file.

- [Getting started](getting-started.md): install and run the demo in a few minutes.
- [Use it on your own series](own-data.md): another province, other tables, or your own spreadsheets.
- [Results for Alberta](results.md): what the backtests and nowcasts found on the real data.
- [Methods](methods.md): how each step works and why.

![Composite index](img/composite.png)
