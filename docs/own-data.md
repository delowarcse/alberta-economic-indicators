# Use it on your own series

Everything the pipeline knows about a series comes from the YAML catalogue, so there are three ways to point it at other data, and they can be mixed in one file.

## Another province

Copy `configs/alberta.yaml` and change the first member id of each coordinate, which is the geography. [`examples/saskatchewan.yaml`](https://github.com/delowarcse/alberta-economic-indicators/blob/main/examples/saskatchewan.yaml) does this for seven series. The geography id differs between tables (Alberta is 10 in the Labour Force Survey table, 23 in the CPI table, 16 in retail trade), so look each one up:

```bash
econ lookup 14-10-0287-01 --find saskatchewan
```

```text
14-10-0287-01: Labour force characteristics, monthly, seasonally adjusted and trend-cycle (1976-01 to 2026-11, released 2026-12-04T08:30)

Dimension 1: Geography
      9  Saskatchewan

Dimension 2: Labour force characteristics
  (no member matches 'saskatchewan'; 9 members)
...
```

You can leave out `vector`: `econ fetch` resolves each coordinate to its vector and records it in `manifest.json`. Add it once you know it, so a later fetch fails loudly if Statistics Canada ever changes what the coordinate points to.

## Any Statistics Canada table

Find the table number on its Statistics Canada page (for example 14-10-0287-01), then run `econ lookup` on it. A coordinate lists one member id per dimension, in the order the dimensions are printed, separated by dots. Put it in quotes in the YAML: `coordinate: "10.3.1.1.1.1"`. Unquoted, YAML reads `23.2` as a number and `10.20` as `10.2`, which would point at a different member, so the config refuses it.

```yaml
  - id: employment
    name: Employment
    source: {type: statcan, table: 14-10-0287-01, coordinate: "10.3.1.1.1.1", vector: 2064512}
    units: thousands of persons
    seasonally_adjusted: true
    rise_means: good
    activity: true
```

Only monthly series are supported.

## Your own CSV files

Each file needs a date column and a value column, one row per month. A column with the date each value was published is optional: when present it is used to measure the publication lag, as WDS release times are.

```text
month,cpi,released
2000-01,91.9,2007-06-19
2000-02,91.8,2007-06-19
```

```yaml
  - id: calgary_cpi
    name: Calgary CPI
    source: {type: csv, path: examples/csv/calgary_cpi.csv, date_column: month, value_column: cpi, release_column: released}
    units: index, 2002=100
    seasonally_adjusted: false
```

Without a release column, set `publication_lag_days` yourself; otherwise the pipeline assumes 30 days and says so. Paths are relative to the folder you run `econ` from. [`examples/cities_csv.yaml`](https://github.com/delowarcse/alberta-economic-indicators/blob/main/examples/cities_csv.yaml) reads two such files.

## Fields that change the analysis

- `seasonally_adjusted`: unadjusted series are compared year over year, modelled with seasonal terms, and checked for outliers on the change in their yearly rate.
- `transform`: `log` for quantities (changes in percent), `level` for rates already in percent (changes in points).
- `rise_means`: `good`, `bad` or `neutral`. A `bad` series (unemployment, claims) counts against the composite index, and the briefing note words its moves accordingly.
- `activity`: include it in the composite activity index. Leave prices and external drivers out.
- `drivers`: series the regression model may use. A driver published later than the target is held back so the model only sees what was out when the target month was.

Then run it the same way:

```bash
econ run --config my-catalogue.yaml
```

The config is checked before anything runs, and each error names the field to fix, for example `series.2.source.statcan.coordinate: put the coordinate in quotes, e.g. coordinate: "23.2"`.
