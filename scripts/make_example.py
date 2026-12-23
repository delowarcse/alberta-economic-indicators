"""Write the CSV example in examples/csv/ from public Statistics Canada data.

    python scripts/make_example.py

Two series, all-items CPI for Calgary and for Edmonton (table 18-10-0004-01),
are saved the way an analyst might keep them in a spreadsheet: a month
column, a value column and the date each value was released. The example
config examples/cities_csv.yaml then reads them as user CSV files.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from econind.sources import WDS, _post  # noqa: E402

SERIES = {"calgary_cpi": "25.2.0.0.0.0.0.0.0.0", "edmonton_cpi": "24.2.0.0.0.0.0.0.0.0"}


def main() -> None:
    out = ROOT / "examples" / "csv"
    out.mkdir(parents=True, exist_ok=True)
    info = json.loads(
        _post(
            f"{WDS}/getSeriesInfoFromCubePidCoord",
            [{"productId": 18100004, "coordinate": c} for c in SERIES.values()],
            60,
        )
    )
    vectors = {o["object"]["coordinate"]: o["object"]["vectorId"] for o in info}
    body = {
        "vectorIds": [str(vectors[c]) for c in SERIES.values()],
        "startDataPointReleaseDate": "1900-01-01T00:00",
        "endDataPointReleaseDate": "2100-01-01T00:00",
    }
    data = json.loads(_post(f"{WDS}/getBulkVectorDataByRange", body, 120))
    by_vec = {d["object"]["vectorId"]: d["object"]["vectorDataPoint"] for d in data}
    for name, coord in SERIES.items():
        rows = ["month,cpi,released"]
        for p in by_vec[vectors[coord]]:
            if p["refPer"] >= "2000-01-01":
                rows.append(f"{p['refPer'][:7]},{p['value']},{p['releaseTime'][:10]}")
        (out / f"{name}.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")
        print(f"{name}: v{vectors[coord]}, {len(rows) - 1} months -> {out / (name + '.csv')}")


if __name__ == "__main__":
    main()
