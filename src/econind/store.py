"""DuckDB store: every fetch is kept, so revisions between fetches can be measured.

Tables
  fetches       one row per fetch: id, time, where it came from
  observations  every value from every fetch, as received (duplicates kept,
                so validation can report them)
  series_meta   per fetch and series: vector, title, licence, URL, hash,
                publication lag
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd

SCHEMA = """
CREATE TABLE IF NOT EXISTS fetches (
    fetch_id INTEGER PRIMARY KEY,
    fetched_at TIMESTAMP,
    origin VARCHAR
);
CREATE TABLE IF NOT EXISTS observations (
    fetch_id INTEGER,
    series_id VARCHAR,
    period DATE,
    value DOUBLE,
    release_time TIMESTAMP,
    status VARCHAR
);
CREATE TABLE IF NOT EXISTS series_meta (
    fetch_id INTEGER,
    series_id VARCHAR,
    source VARCHAR,
    title VARCHAR,
    vector BIGINT,
    table_id VARCHAR,
    coordinate VARCHAR,
    url VARCHAR,
    licence VARCHAR,
    sha256 VARCHAR,
    publication_lag_days INTEGER,
    lag_measured BOOLEAN
);
"""

META_COLUMNS = [
    "series_id",
    "source",
    "title",
    "vector",
    "table_id",
    "coordinate",
    "url",
    "licence",
    "sha256",
    "publication_lag_days",
    "lag_measured",
]


def connect(path: Path) -> duckdb.DuckDBPyConnection:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(path))
    con.execute(SCHEMA)
    return con


def add_fetch(
    con: duckdb.DuckDBPyConnection,
    obs: pd.DataFrame,
    meta: pd.DataFrame,
    fetched_at: pd.Timestamp,
    origin: str,
) -> int:
    fetch_id = con.execute("SELECT coalesce(max(fetch_id), 0) + 1 FROM fetches").fetchone()[0]
    con.execute("INSERT INTO fetches VALUES (?, ?, ?)", [fetch_id, fetched_at.to_pydatetime(), origin])
    o = obs.copy()
    o.insert(0, "fetch_id", fetch_id)
    o["period"] = pd.to_datetime(o["period"]).dt.date
    con.register("o_new", o)
    con.execute(
        "INSERT INTO observations SELECT fetch_id, series_id, period, value, release_time, status FROM o_new"
    )
    con.unregister("o_new")
    m = meta.reindex(columns=META_COLUMNS).copy()
    m.insert(0, "fetch_id", fetch_id)
    con.register("m_new", m)
    con.execute("INSERT INTO series_meta SELECT * FROM m_new")
    con.unregister("m_new")
    return fetch_id


def fetch_ids(con: duckdb.DuckDBPyConnection) -> list[int]:
    return [r[0] for r in con.execute("SELECT fetch_id FROM fetches ORDER BY fetch_id").fetchall()]


def fetch_info(con: duckdb.DuckDBPyConnection, fetch_id: int) -> dict:
    row = con.execute("SELECT fetched_at, origin FROM fetches WHERE fetch_id = ?", [fetch_id]).fetchone()
    return {"fetch_id": fetch_id, "fetched_at": pd.Timestamp(row[0]), "origin": row[1]}


def observations(con: duckdb.DuckDBPyConnection, fetch_id: int) -> pd.DataFrame:
    df = con.execute(
        "SELECT series_id, period, value, release_time, status FROM observations WHERE fetch_id = ? "
        "ORDER BY series_id, period",
        [fetch_id],
    ).df()
    df["period"] = pd.to_datetime(df["period"])
    return df


def meta(con: duckdb.DuckDBPyConnection, fetch_id: int) -> pd.DataFrame:
    return con.execute("SELECT * EXCLUDE (fetch_id) FROM series_meta WHERE fetch_id = ?", [fetch_id]).df()
