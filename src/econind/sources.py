"""Readers for each kind of source, all returning the same long table.

Columns: series_id, period (first day of the month), value, release_time
(when that value was published, if the source says), status (source flag).
"""

from __future__ import annotations

import datetime as dt
import io
import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
import requests

from .config import CsvSource, EiaSource, Series, StatcanSource

WDS = "https://www150.statcan.gc.ca/t1/wds/rest"
EIA_XLS = "https://www.eia.gov/dnav/pet/hist_xls/{key}m.xls"
USER_AGENT = "alberta-economic-indicators (+https://github.com/delowarcse/alberta-economic-indicators)"

LICENCES = {
    "statcan": ("Statistics Canada Open Licence", "https://www.statcan.gc.ca/en/reference/licence"),
    "eia": (
        "Public domain, U.S. Energy Information Administration",
        "https://www.eia.gov/about/copyrights_reuse.php",
    ),
    "csv": ("Supplied by the user", ""),
}

COLUMNS = ["series_id", "period", "value", "release_time", "status"]


class SourceError(RuntimeError):
    """A source did not return what was asked for."""


@dataclass
class Fetched:
    """What one request returned, kept for the manifest."""

    name: str
    url: str
    content: bytes
    request: object = None
    meta: dict = field(default_factory=dict)


Poster = Callable[[str, object, float], bytes]
Getter = Callable[[str, float], bytes]


def _post(url: str, body: object, timeout: float) -> bytes:
    last = None
    for attempt in range(3):
        try:
            r = requests.post(url, json=body, timeout=timeout, headers={"User-Agent": USER_AGENT})
            if r.status_code == 200:
                return r.content
            last = f"HTTP {r.status_code}"
        except requests.RequestException as err:
            last = str(err)
        time.sleep(2 * (attempt + 1))
    raise SourceError(f"{url} failed after 3 attempts: {last}")


def _get(url: str, timeout: float) -> bytes:
    last = None
    for attempt in range(3):
        try:
            r = requests.get(url, timeout=timeout, headers={"User-Agent": USER_AGENT})
            if r.status_code == 200:
                return r.content
            last = f"HTTP {r.status_code}"
        except requests.RequestException as err:
            last = str(err)
        time.sleep(2 * (attempt + 1))
    raise SourceError(f"{url} failed after 3 attempts: {last}")


def month_start(values) -> pd.Series:
    return pd.to_datetime(pd.Series(values)).dt.to_period("M").dt.to_timestamp()


# Statistics Canada Web Data Service ------------------------------------------------


def statcan_series_info(series: list[Series], post: Poster = _post, timeout: float = 60) -> Fetched:
    """Resolve each table and coordinate to its vector and title."""
    body = [{"productId": s.source.product_id, "coordinate": s.source.padded_coordinate} for s in series]
    content = post(f"{WDS}/getSeriesInfoFromCubePidCoord", body, timeout)
    return Fetched("statcan_series_info", f"{WDS}/getSeriesInfoFromCubePidCoord", content, body)


def parse_series_info(series: list[Series], content: bytes) -> dict[str, dict]:
    items = json.loads(content)
    if len(items) != len(series):
        raise SourceError(f"WDS answered {len(items)} series for {len(series)} requested")
    # WDS sorts its answer by product id, so match on the request, not position.
    found = {}
    for item in items:
        o = item.get("object") or {}
        if item.get("status") == "SUCCESS":
            found[(int(o["productId"]), o["coordinate"])] = item
    out = {}
    for s in series:
        src: StatcanSource = s.source
        item = found.get((src.product_id, src.padded_coordinate), {})
        if item.get("status") != "SUCCESS":
            raise SourceError(
                f"series {s.id!r}: WDS could not find table {src.table} coordinate {src.coordinate}. "
                f"Check the member ids with `econ lookup {src.table}`."
            )
        o = item["object"]
        vector = int(o["vectorId"])
        if src.vector is not None and src.vector != vector:
            raise SourceError(
                f"series {s.id!r}: the catalogue says vector {src.vector} but table {src.table} "
                f"coordinate {src.coordinate} is vector {vector}. Fix one of them."
            )
        out[s.id] = {
            "vector": vector,
            "title": o.get("SeriesTitleEn", ""),
            "frequency_code": o.get("frequencyCode"),
            "scalar_factor_code": o.get("scalarFactorCode"),
            "terminated": o.get("terminated"),
        }
    return out


def statcan_vector_data(vectors: list[int], post: Poster = _post, timeout: float = 180) -> Fetched:
    """Full history of each vector, with the release time of every point."""
    # The range is on release date, so a wide window returns every period.
    end = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=2)).strftime("%Y-%m-%dT23:59")
    body = {
        "vectorIds": [str(v) for v in vectors],
        "startDataPointReleaseDate": "1900-01-01T00:00",
        "endDataPointReleaseDate": end,
    }
    content = post(f"{WDS}/getBulkVectorDataByRange", body, timeout)
    return Fetched("statcan_vectors", f"{WDS}/getBulkVectorDataByRange", content, body)


def parse_vector_data(content: bytes, vector_to_id: dict[int, str]) -> pd.DataFrame:
    items = json.loads(content)
    frames = []
    for item in items:
        if item.get("status") != "SUCCESS":
            continue
        o = item["object"]
        sid = vector_to_id.get(int(o["vectorId"]))
        if sid is None or not o.get("vectorDataPoint"):
            continue
        pts = pd.DataFrame(o["vectorDataPoint"])
        frames.append(
            pd.DataFrame(
                {
                    "series_id": sid,
                    "period": month_start(pts["refPer"]).values,
                    "value": pd.to_numeric(pts["value"], errors="coerce").values,
                    "release_time": pd.to_datetime(pts["releaseTime"], errors="coerce").values,
                    "status": pts["statusCode"].astype(str).values,
                }
            )
        )
    missing = sorted(set(vector_to_id.values()) - {f["series_id"].iloc[0] for f in frames})
    if missing:
        raise SourceError(f"WDS returned no data points for {missing}")
    return pd.concat(frames, ignore_index=True)[COLUMNS]


def first_releases(obs: pd.DataFrame) -> pd.DataFrame:
    """The points whose release time is still their first release.

    WDS stamps each point with the release that last revised it. A month that
    was revised carries a release time no earlier than some later month's
    (they were published together, or it was redone afterwards). A month whose
    release time is earlier than that of every later month cannot have been
    revised after those months came out, so its stamp is its first release.
    """
    o = obs.dropna(subset=["release_time"]).sort_values("period")
    if o.empty:
        return o
    later_min = o["release_time"][::-1].cummin()[::-1].shift(-1)
    keep = later_min.isna() | (o["release_time"] < later_min)
    return o[keep]


def first_release_lag(obs: pd.DataFrame, recent: int = 24, ceiling: int = 75) -> int | None:
    """Days from month end to first publication.

    Seasonally adjusted series are re-estimated for several months after
    release, and every re-estimate moves the stamp, so a stamp more than
    `ceiling` days after month end is a revision even when the test in
    `first_releases` passes. A monthly series always has its newest month at
    first release, so at least one lag is found. The largest lag over the
    last `recent` months is used, so a backtest never assumes data arrived
    sooner than it did.
    """
    recent_periods = obs.sort_values("period")["period"].drop_duplicates().tail(recent)
    first = first_releases(obs)
    first = first[first["period"].isin(recent_periods)]
    if first.empty:
        return None
    month_end = first["period"] + pd.offsets.MonthEnd(0)
    lag = (first["release_time"].dt.normalize() - month_end).dt.days
    lag = lag[(lag >= 0) & (lag <= ceiling)]
    return int(lag.max()) if len(lag) else None


# U.S. Energy Information Administration ------------------------------------------


def eia_monthly(src: EiaSource, get: Getter = _get, timeout: float = 60) -> Fetched:
    url = EIA_XLS.format(key=src.series)
    return Fetched(f"eia_{src.series}", url, get(url, timeout))


def parse_eia_xls(content: bytes, series_id: str) -> pd.DataFrame:
    import xlrd

    try:
        book = xlrd.open_workbook(file_contents=content)
    except xlrd.biffh.XLRDError as err:
        raise SourceError(
            f"EIA file for {series_id!r} is not a workbook ({err}); the URL may have moved"
        ) from None
    sheet = book.sheet_by_name("Data 1")
    rows = []
    # Three header rows, then one row per month dated the 15th.
    for r in range(3, sheet.nrows):
        d, v = sheet.cell_value(r, 0), sheet.cell_value(r, 1)
        if d in ("", None) or v in ("", None):
            continue
        rows.append((xlrd.xldate_as_datetime(d, book.datemode), float(v)))
    if not rows:
        raise SourceError(f"EIA file for {series_id!r} has no data rows")
    df = pd.DataFrame(rows, columns=["period", "value"])
    return pd.DataFrame(
        {
            "series_id": series_id,
            "period": month_start(df["period"]).values,
            "value": df["value"].values,
            "release_time": pd.NaT,
            "status": "0",
        }
    )[COLUMNS]


# User CSV ------------------------------------------------------------------------


def read_csv_source(series_id: str, src: CsvSource) -> tuple[pd.DataFrame, bytes]:
    try:
        with open(src.path, "rb") as fh:
            content = fh.read()
    except OSError as err:
        raise SourceError(f"series {series_id!r}: cannot read {src.path}: {err}") from None
    df = pd.read_csv(io.BytesIO(content))
    for col in [src.date_column, src.value_column] + ([src.release_column] if src.release_column else []):
        if col not in df.columns:
            raise SourceError(
                f"series {series_id!r}: column {col!r} not in {src.path}; columns are {list(df.columns)}"
            )
    periods = pd.to_datetime(df[src.date_column], errors="coerce")
    if periods.isna().any():
        bad = df.loc[periods.isna(), src.date_column].head(3).tolist()
        raise SourceError(f"series {series_id!r}: dates that could not be read in {src.path}: {bad}")
    release = (
        pd.to_datetime(df[src.release_column], errors="coerce").values
        if src.release_column
        else np.full(len(df), np.datetime64("NaT"), dtype="datetime64[ns]")
    )
    out = pd.DataFrame(
        {
            "series_id": series_id,
            "period": month_start(periods).values,
            "value": pd.to_numeric(df[src.value_column], errors="coerce").values,
            "release_time": release,
            "status": "0",
        }
    )
    return out[COLUMNS], content
