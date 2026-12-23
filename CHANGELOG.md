# Changelog

All notable changes are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.0] - 2026-12-23

### Added

- A YAML series catalogue with Statistics Canada (table and coordinate, vector checked), EIA and CSV sources; twelve Alberta series, a Saskatchewan example and a CSV example.
- `econ fetch`: Statistics Canada Web Data Service and EIA downloads with a manifest of requests, SHA-256 hashes, licences, vector ids, release times and measured publication lags; every fetch kept in DuckDB; Parquet and CSV exports.
- `econ validate`: gaps, duplicates, source quality flags, freshness, robust outliers and revisions between fetches.
- `econ indicators`: monthly and yearly changes, 3-month averages, position against history, plain-language summaries, and a composite activity index with a principal-component check.
- `econ backtest` and `econ forecast`: seasonal naive, naive, ETS, SARIMA and regression with drivers, scored by rolling-origin backtests against seasonal naive and naive; each series forecast with its best model.
- `econ nowcast`: bridge-regression nowcasts evaluated in pseudo-real time.
- `econ brief`, `econ app`, `econ demo`, `econ lookup`, `econ snapshot` and `econ run`.
- Results for Alberta on data fetched 2026-12-23; a bundled snapshot of the twelve series; a documentation site; Docker image and CI.
