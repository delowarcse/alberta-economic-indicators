# Contributing

Thank you for considering a contribution. Bug reports, questions, documentation fixes, new series for the catalogue, catalogues for other provinces, and code are all welcome. You do not need to write code to help: telling us which indicators your briefing uses, or where a forecast misled you, is just as useful.

## Set up

```bash
git clone https://github.com/delowarcse/alberta-economic-indicators
cd alberta-economic-indicators
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev,app]"
```

## Check your change

```bash
make lint      # ruff check and format check
make test      # pytest with coverage, about a minute
make demo      # every step on the bundled sample, offline, a few minutes
make docs      # build the documentation site
```

On Windows without `make`, run the commands from the Makefile directly, for example `python -m pytest` or `econ demo`.

After changing a method, rebuild the Alberta results and the sample:

```bash
econ run --config configs/alberta.yaml      # about 7 minutes with 4 processes
python scripts/make_sample.py --from outputs/alberta
python scripts/results.py                    # regenerates docs/results.md and the figures
```

## Adding a series

Find the table on the Statistics Canada website, then list its dimensions and member ids:

```bash
econ lookup 14-10-0287-01 --find alberta
```

Add an entry to the catalogue with the table, the coordinate (quoted) and the vector, and say in `description` exactly what the series is. `econ fetch` checks that the coordinate still resolves to that vector.

## Submit

1. Open an issue first for anything larger than a small fix, so we can agree on the approach.
2. Create a branch, make focused commits with clear messages, and add or update tests.
3. Keep the rules of the project:
   - public data only, cited with URL and licence in `docs/data.md`;
   - every number in the README or docs comes from running the code;
   - every forecast method is scored by rolling-origin backtest against the benchmarks before it is reported;
   - nothing in a backtest or nowcast may use data that was not yet published at the time;
   - plain ASCII in documentation.
4. Open a pull request and fill in the template. CI must pass.

## Good first issues

Issues labelled `good first issue` are small and self-contained, with pointers to the files involved. Comment on one to claim it.

## Releasing (maintainers)

1. Update `CHANGELOG.md` and the version in `pyproject.toml`, `src/econind/__init__.py` and `CITATION.cff`.
2. Tag `vX.Y.Z` and publish a GitHub release. The release workflow builds the package and publishes it to PyPI through trusted publishing, and Zenodo archives the release with a DOI.
