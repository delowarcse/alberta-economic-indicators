# FAQ

**Does it need an API key or an account?**
No. Statistics Canada's Web Data Service and EIA's published files are open. Nothing else is contacted, and everything after `econ fetch` runs offline.

**Why is seasonal naive the benchmark, and why also naive?**
A forecast is only useful if it beats something simple. Seasonal naive (same month last year) is the standard benchmark for monthly data and the one in the project brief. For a seasonally adjusted series it is easy to beat, because the seasonality is already gone; repeating last month's value (naive) is the harder test, so both are reported. Where no fitted model beats naive, the tool uses naive for that series and says so.

**Why not pick the model with the best fit?**
In-sample fit rewards complexity and says little about the next month. Every model is scored on months it had not seen when it was fitted, and the forecast uses the model with the best record.

**Can the nowcast cheat by using data that came out later?**
No: indicators are used only if their publication lag is within the nowcast date, the target's own history stops at the last month already released, and every fit uses only those months. A test checks that changing data after a month leaves that month's nowcast unchanged. What is not replayed is revisions: today's published values are used for past months, so a forecaster at the time saw slightly different numbers. See [Methods](methods.md#nowcasting).

**How are revisions tracked?**
Every fetch is kept in the store. `econ validate` compares the latest fetch with the one before and lists every value that changed. Run `econ fetch` once a month and the revision history builds up.

**Why are some outliers flagged in 2020? Should I remove them?**
They are real: employment, retail sales and EI claims moved more in spring 2020 than in any other months on record. The check lists them for review; nothing is removed. The backtest scores are also reported without March 2020 to December 2021 so the shock does not decide every comparison.

**The publication lag for the Labour Force Survey is 4 days. Is that right?**
It is what the latest first release shows (the November 2026 survey came out on December 4). The LFS is usually released on the first or second Friday after the month, so the lag varies between months. Set `publication_lag_days` in the catalogue if you want a more cautious value.

**Can I use it for another province?**
Yes: copy the catalogue and change the geography member id in each coordinate; `econ lookup` lists them. See [Use it on your own series](own-data.md).

**Can I use quarterly data?**
Not yet: every step assumes monthly data.

**Is any personal information involved?**
No. All the series are published aggregates.

**How do I cite it?**
Use the citation on the repository page (from `CITATION.cff`). Each release is archived on Zenodo with a DOI.
