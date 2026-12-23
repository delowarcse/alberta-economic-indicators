# Using it in your organization

## Who it is for

| Users | Use cases |
|---|---|
| Ministry economic and policy analysts (for example Treasury Board and Finance; Jobs, Economy and Trade) | Produce the monthly indicators briefing from one command instead of a dozen downloads; check whether a forecast method has beaten a simple benchmark before quoting it; flag revisions since last month's briefing. |
| Municipal and regional economic development agencies, chambers of commerce | Track the provincial indicators that matter for their region, with a dashboard they can share; add their own local series (permits, business licences) from CSV files next to the provincial ones. |
| Students and researchers | Learn forecast evaluation on real data with honest backtests; extend the model set and compare it against the same benchmarks; study how revisions change early estimates. |

## Getting started at work

1. Run `econ demo` to see the outputs on the bundled data.
2. Copy `configs/alberta.yaml`, keep the series you brief on, and add your own (another table, or a CSV).
3. Schedule `econ run --config your.yaml` monthly, for example the day after the Labour Force Survey release, and circulate `brief.md` or the dashboard.
4. Keep the outputs folder: it is the record of what was known when.

## Plan after release

- Announce on LinkedIn with a short screen recording of the dashboard, and share in Alberta open data, Canadian public-sector data and economics communities.
- Offer it to one or two organizations, for example a municipal economic development office or a university economics course, and record their feedback as GitHub issues.
- Write a short post on the backtest findings: where simple benchmarks win, and why that matters for monthly briefings.
- Track adoption: PyPI downloads, stars, forks, issues opened by others, and citations through the Zenodo DOI.
