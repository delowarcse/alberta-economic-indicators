"""Fetch every catalogue series and record exactly what was received.

Each fetch writes the raw responses to data/raw/<timestamp>/, a manifest
(URLs, request bodies, licences, vector ids, SHA-256 hashes, release times,
publication lags) next to the outputs, and a new fetch in the DuckDB store.
A saved snapshot (the bundled sample, or one written by `econ snapshot`) can
be loaded in place of a live fetch, so the demo needs no network.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
from pathlib import Path

import pandas as pd

from . import sources, store
from .config import Config, CsvSource, EiaSource, StatcanSource
from .sources import COLUMNS, LICENCES, Fetched, SourceError

log = logging.getLogger(__name__)

DEFAULT_LAG_DAYS = 30


def _sha(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def fetch_live(
    config: Config,
    raw_root: Path = Path("data/raw"),
    post: sources.Poster = sources._post,
    get: sources.Getter = sources._get,
) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Fetch all series from their sources. Returns observations, meta and manifest."""
    fetched_at = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    raw_dir = raw_root / fetched_at.strftime("%Y%m%dT%H%M%SZ")
    raw_dir.mkdir(parents=True, exist_ok=True)
    responses: list[Fetched] = []
    frames: list[pd.DataFrame] = []
    meta_rows: list[dict] = []

    statcan = [s for s in config.series if isinstance(s.source, StatcanSource)]
    if statcan:
        info_resp = sources.statcan_series_info(statcan, post=post)
        info = sources.parse_series_info(statcan, info_resp.content)
        data_resp = sources.statcan_vector_data([info[s.id]["vector"] for s in statcan], post=post)
        responses += [info_resp, data_resp]
        obs = sources.parse_vector_data(data_resp.content, {info[s.id]["vector"]: s.id for s in statcan})
        frames.append(obs)
        digest = _sha(data_resp.content)
        for s in statcan:
            measured = sources.first_release_lag(obs[obs.series_id == s.id])
            meta_rows.append(
                {
                    "series_id": s.id,
                    "source": "statcan",
                    "title": info[s.id]["title"],
                    "vector": info[s.id]["vector"],
                    "table_id": s.source.table,
                    "coordinate": s.source.coordinate,
                    "url": f"https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid={s.source.product_id}01",
                    "licence": LICENCES["statcan"][0],
                    "sha256": digest,
                    "publication_lag_days": s.publication_lag_days
                    if s.publication_lag_days is not None
                    else measured,
                    "lag_measured": s.publication_lag_days is None and measured is not None,
                }
            )

    for s in config.series:
        if isinstance(s.source, EiaSource):
            resp = sources.eia_monthly(s.source, get=get)
            responses.append(resp)
            frames.append(sources.parse_eia_xls(resp.content, s.id))
            meta_rows.append(
                {
                    "series_id": s.id,
                    "source": "eia",
                    "title": f"EIA series {s.source.series}",
                    "url": resp.url,
                    "licence": LICENCES["eia"][0],
                    "sha256": _sha(resp.content),
                    "publication_lag_days": s.publication_lag_days,
                    "lag_measured": False,
                }
            )
        elif isinstance(s.source, CsvSource):
            df, content = sources.read_csv_source(s.id, s.source)
            frames.append(df)
            measured = sources.first_release_lag(df)
            meta_rows.append(
                {
                    "series_id": s.id,
                    "source": "csv",
                    "title": s.name,
                    "url": str(Path(s.source.path).resolve()),
                    "licence": LICENCES["csv"][0],
                    "sha256": _sha(content),
                    "publication_lag_days": s.publication_lag_days
                    if s.publication_lag_days is not None
                    else measured,
                    "lag_measured": s.publication_lag_days is None and measured is not None,
                }
            )

    for r in responses:
        (raw_dir / f"{r.name}.{'xls' if r.name.startswith('eia') else 'json'}").write_bytes(r.content)

    obs = pd.concat(frames, ignore_index=True)[COLUMNS]
    meta = _fill_lags(pd.DataFrame(meta_rows))
    manifest = {
        "fetched_at": fetched_at.isoformat(),
        "origin": "live",
        "raw_dir": raw_dir.as_posix(),
        "requests": [
            {
                "name": r.name,
                "url": r.url,
                "body": r.request,
                "bytes": len(r.content),
                "sha256": _sha(r.content),
            }
            for r in responses
        ],
        "series": _meta_records(meta, obs),
    }
    return obs, meta, manifest


def _fill_lags(meta: pd.DataFrame) -> pd.DataFrame:
    missing = meta["publication_lag_days"].isna()
    if missing.any():
        log.warning(
            "No publication lag for %s; assuming %d days. Set publication_lag_days in the catalogue.",
            ", ".join(meta.loc[missing, "series_id"]),
            DEFAULT_LAG_DAYS,
        )
        meta.loc[missing, "publication_lag_days"] = DEFAULT_LAG_DAYS
    meta["publication_lag_days"] = meta["publication_lag_days"].astype(int)
    meta["lag_measured"] = meta["lag_measured"].fillna(False).astype(bool)
    return meta


def _meta_records(meta: pd.DataFrame, obs: pd.DataFrame) -> list[dict]:
    out = []
    for row in meta.to_dict("records"):
        o = obs[obs.series_id == row["series_id"]]
        rel = o["release_time"].dropna()
        rec = {k: (None if pd.isna(v) else v) for k, v in row.items()}
        if rec.get("vector") is not None:
            rec["vector"] = int(rec["vector"])
        rec.update(
            {
                "n_points": int(len(o)),
                "first_period": o["period"].min().strftime("%Y-%m"),
                "last_period": o["period"].max().strftime("%Y-%m"),
                "latest_release": rel.max().isoformat() if len(rel) else None,
            }
        )
        out.append(rec)
    return out


def save_snapshot(obs: pd.DataFrame, manifest: dict, folder: Path) -> None:
    """Write a snapshot that `load_snapshot` (and the demo) can read without a network."""
    folder.mkdir(parents=True, exist_ok=True)
    o = obs.copy()
    o["period"] = pd.to_datetime(o["period"]).dt.strftime("%Y-%m-%d")
    o["release_time"] = pd.to_datetime(o["release_time"]).dt.strftime("%Y-%m-%dT%H:%M")
    # Fixed gzip mtime keeps the file byte-identical when the data is unchanged.
    o.to_csv(folder / "observations.csv.gz", index=False, compression={"method": "gzip", "mtime": 0})
    snap = {k: v for k, v in manifest.items() if k != "raw_dir"}
    (folder / "manifest.json").write_text(json.dumps(snap, indent=2, default=str) + "\n", encoding="utf-8")


def load_snapshot(folder: Path) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    obs_path, man_path = folder / "observations.csv.gz", folder / "manifest.json"
    if not obs_path.exists() or not man_path.exists():
        raise SourceError(f"{folder} is not a snapshot: it needs observations.csv.gz and manifest.json")
    obs = pd.read_csv(obs_path, dtype={"status": str})
    obs["period"] = pd.to_datetime(obs["period"])
    obs["release_time"] = pd.to_datetime(obs["release_time"])
    manifest = json.loads(man_path.read_text(encoding="utf-8"))
    meta = pd.DataFrame(manifest["series"]).reindex(columns=store.META_COLUMNS)
    return obs[COLUMNS], _fill_lags(meta), manifest


def restrict_to_catalogue(
    config: Config, obs: pd.DataFrame, meta: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame]:
    ids = [s.id for s in config.series]
    missing = sorted(set(ids) - set(obs["series_id"]))
    if missing:
        raise SourceError(f"the snapshot has no data for catalogue series {missing}")
    for s in config.series:
        if s.publication_lag_days is not None:
            meta.loc[meta.series_id == s.id, "publication_lag_days"] = s.publication_lag_days
    return obs[obs.series_id.isin(ids)].reset_index(drop=True), meta[meta.series_id.isin(ids)].reset_index(
        drop=True
    )


def run_fetch(config: Config, raw_root: Path = Path("data/raw"), **kw) -> int:
    """Fetch (or load the configured snapshot), store it, write the manifest. Returns the fetch id."""
    if config.sample:
        from .config import bundled_sample_dir

        folder = bundled_sample_dir() if config.sample == "bundled" else Path(config.sample)
        obs, meta, manifest = load_snapshot(folder)
        manifest = {**manifest, "origin": f"snapshot:{folder}"}
    else:
        obs, meta, manifest = fetch_live(config, raw_root=raw_root, **kw)
    obs, meta = restrict_to_catalogue(config, obs, meta)
    config.out_dir.mkdir(parents=True, exist_ok=True)
    con = store.connect(config.store_path)
    try:
        fetched_at = pd.Timestamp(manifest["fetched_at"])
        if fetched_at.tzinfo is not None:
            fetched_at = fetched_at.tz_convert(None)
        fid = store.add_fetch(con, obs, meta, fetched_at, manifest.get("origin", "live"))
    finally:
        con.close()
    manifest = {**manifest, "fetch_id": fid, "series": _meta_records(meta, obs)}
    (config.out_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, default=str) + "\n", encoding="utf-8"
    )
    return fid
