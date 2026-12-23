# Data sources

| Series | Source | Table or key | Coordinate | Vector | Licence |
|---|---|---|---|---|---|
| Employment | Statistics Canada, Labour Force Survey | [14-10-0287-01](https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=1410028701) | 10.3.1.1.1.1 | v2064512 | Statistics Canada Open Licence |
| Unemployment rate | Statistics Canada, Labour Force Survey | [14-10-0287-01](https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=1410028701) | 10.7.1.1.1.1 | v2064516 | Statistics Canada Open Licence |
| Consumer Price Index | Statistics Canada | [18-10-0004-01](https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=1810000401) | 23.2 | v41692327 | Statistics Canada Open Licence |
| Average weekly earnings | Statistics Canada, Survey of Employment, Payrolls and Hours | [14-10-0223-01](https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=1410022301) | 10.2.2 | v79311387 | Statistics Canada Open Licence |
| Retail trade sales | Statistics Canada | [20-10-0056-01](https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=2010005601) | 16.1.1.2 | v1446859973 | Statistics Canada Open Licence |
| Manufacturing sales | Statistics Canada | [16-10-0048-01](https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=1610004801) | 9.1.2.1 | v807466 | Statistics Canada Open Licence |
| Housing starts | Canada Mortgage and Housing Corporation, via Statistics Canada | [34-10-0158-01](https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=3410015801) | 12 | v52300168 | Statistics Canada Open Licence |
| Building permits | Statistics Canada | [34-10-0292-01](https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=3410029201) | 10.1.1.1.2 | v1675119717 | Statistics Canada Open Licence |
| EI regular beneficiaries | Statistics Canada | [14-10-0011-01](https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=1410001101) | 10.2.1.1 | v64549467 | Statistics Canada Open Licence |
| Crude oil production | Statistics Canada | [25-10-0063-01](https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=2510006301) | 10.2.1 | v107757710 | Statistics Canada Open Licence |
| Merchandise exports | Statistics Canada, customs basis | [12-10-0175-01](https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=1210017501) | 10.2.1.1 | v1567090443 | Statistics Canada Open Licence |
| WTI crude oil price | U.S. Energy Information Administration | [RWTC](https://www.eia.gov/dnav/pet/hist/LeafHandler.ashx?n=PET&s=RWTC&f=M) | | | Public domain |

All twelve were downloaded on 2026-12-23 through the [Statistics Canada Web Data Service](https://www.statcan.gc.ca/en/developers/wds) and [EIA's published workbook](https://www.eia.gov/dnav/pet/hist_xls/RWTCm.xls). The exact requests, response hashes and release times are in [`outputs/alberta/manifest.json`](https://github.com/delowarcse/alberta-economic-indicators/blob/main/outputs/alberta/manifest.json).

## Notes on the series

- **Exports**: the brief named table 12-10-0119-01, which Statistics Canada has made inactive (it ends in September 2023). Its replacement, 12-10-0175-01, is used.
- **Building permits**: table 34-10-0066-01 is inactive; 34-10-0292-01 replaces it and starts in January 2018.
- **Retail trade**: 20-10-0056-01 starts in January 2017 (the earlier table 20-10-0008-01 ended in 2022 on a different classification and is not spliced on).
- **Crude oil production**: 25-10-0063-01 starts in January 2016 and includes bitumen and synthetic crude. It is not seasonally adjusted.
- **Housing starts** are seasonally adjusted at annual rates, so a monthly value of 64.3 means starts were running at 64,300 a year.
- **EI regular beneficiaries** fell sharply in 2020 while the Canada Emergency Response Benefit took their place, then rose when CERB ended. Treat 2020 and 2021 with care.

## Licences

Statistics Canada data are used and redistributed under the [Statistics Canada Open Licence](https://www.statcan.gc.ca/en/reference/licence): "Source: Statistics Canada, tables as listed above." This does not constitute an endorsement by Statistics Canada of this product. U.S. Energy Information Administration data are in the public domain ([EIA copyright and reuse](https://www.eia.gov/about/copyrights_reuse.php)).

The bundled sample (`data/sample/`) holds the full history of the twelve series as fetched on 2026-12-23, about 28 KB compressed, so the demo runs on the same real data as the full run. The examples in `examples/csv/` are all-items CPI for Calgary and Edmonton from table 18-10-0004-01.

## Privacy

All the series are published aggregates for a province or the world oil market. The project holds no personal information and makes no call to any service other than Statistics Canada and the EIA, and those only in `econ fetch` and `econ lookup`.
