import json
from pathlib import Path

import pandas as pd
import pytest

from econind import fetch, sources, store
from econind.config import parse_config
from econind.sources import SourceError
from tests.conftest import base_config, make_obs

DATA = Path(__file__).parent / "data"


def statcan_config(tmp_path):
    raw = base_config(tmp_path)
    raw["series"] = [
        {
            "id": "emp",
            "name": "Employment",
            "source": {
                "type": "statcan",
                "table": "14-10-0287-01",
                "coordinate": "10.3.1.1.1.1",
                "vector": 2064512,
            },
            "units": "thousands",
            "seasonally_adjusted": True,
        },
        {
            "id": "cpi",
            "name": "CPI",
            "source": {"type": "statcan", "table": "18-10-0004-01", "coordinate": "23.2"},
            "units": "index",
            "seasonally_adjusted": False,
        },
        {
            "id": "wti",
            "name": "WTI",
            "source": {"type": "eia", "series": "RWTC"},
            "units": "USD",
            "seasonally_adjusted": False,
            "publication_lag_days": 5,
        },
    ]
    raw["nowcast"] = {"targets": []}
    return parse_config(raw)


def info_payload(order_reversed=True, emp_vector=2064512):
    items = [
        {
            "status": "SUCCESS",
            "object": {
                "productId": 14100287,
                "coordinate": "10.3.1.1.1.1.0.0.0.0",
                "vectorId": emp_vector,
                "SeriesTitleEn": "Alberta;Employment",
            },
        },
        {
            "status": "SUCCESS",
            "object": {
                "productId": 18100004,
                "coordinate": "23.2.0.0.0.0.0.0.0.0",
                "vectorId": 41692327,
                "SeriesTitleEn": "Alberta;All-items",
            },
        },
    ]
    return json.dumps(items[::-1] if order_reversed else items).encode()


def points(start, n, lag_days):
    out = []
    for i, p in enumerate(pd.date_range(start, periods=n, freq="MS")):
        rel = p + pd.offsets.MonthEnd(0) + pd.Timedelta(days=lag_days)
        out.append(
            {
                "refPer": p.strftime("%Y-%m-%d"),
                "value": 100 + i,
                "releaseTime": rel.strftime("%Y-%m-%dT08:30"),
                "statusCode": 0,
            }
        )
    return out


def data_payload():
    return json.dumps(
        [
            {
                "status": "SUCCESS",
                "object": {"vectorId": 2064512, "vectorDataPoint": points("2020-01-01", 30, 6)},
            },
            {
                "status": "SUCCESS",
                "object": {"vectorId": 41692327, "vectorDataPoint": points("2020-01-01", 30, 18)},
            },
        ]
    ).encode()


def fake_post(url, body, timeout):
    if url.endswith("getSeriesInfoFromCubePidCoord"):
        return info_payload()
    if url.endswith("getBulkVectorDataByRange"):
        return data_payload()
    raise AssertionError(url)


def fake_get(url, timeout):
    assert url.endswith("RWTCm.xls")
    return (DATA / "RWTCm.xls").read_bytes()


def test_series_info_matches_on_coordinate_not_position(tmp_path):
    cfg = statcan_config(tmp_path)
    info = sources.parse_series_info(cfg.series[:2], info_payload(order_reversed=True))
    assert info["emp"]["vector"] == 2064512
    assert info["cpi"]["vector"] == 41692327


def test_series_info_rejects_wrong_vector_and_missing(tmp_path):
    cfg = statcan_config(tmp_path)
    with pytest.raises(SourceError, match="Fix one of them"):
        sources.parse_series_info(cfg.series[:2], info_payload(emp_vector=999))
    bad = json.dumps([{"status": "FAILED", "object": "x"}, {"status": "FAILED", "object": "y"}]).encode()
    with pytest.raises(SourceError, match="econ lookup"):
        sources.parse_series_info(cfg.series[:2], bad)
    with pytest.raises(SourceError, match="2 requested"):
        sources.parse_series_info(cfg.series[:2], json.dumps([]).encode())


def test_first_release_lag_ignores_revision_stamps():
    idx = pd.date_range("2024-01-01", periods=12, freq="MS")
    # Older months carry the stamp of a later revision; only the last three are first releases.
    rel = [pd.Timestamp("2024-12-06")] * 9 + [
        idx[i] + pd.offsets.MonthEnd(0) + pd.Timedelta(days=d)
        for i, d in zip((9, 10, 11), (5, 9, 6), strict=True)
    ]
    obs = pd.DataFrame({"series_id": "x", "period": idx, "value": 1.0, "release_time": rel, "status": "0"})
    first = sources.first_releases(obs)
    assert list(first["period"].dt.month) == [10, 11, 12]
    assert sources.first_release_lag(obs) == 9


def test_first_release_lag_without_times():
    obs = pd.DataFrame(
        {
            "series_id": "x",
            "period": pd.date_range("2024-01-01", periods=3, freq="MS"),
            "value": 1.0,
            "release_time": pd.NaT,
            "status": "0",
        }
    )
    assert sources.first_release_lag(obs) is None


def test_parse_eia_workbook():
    df = sources.parse_eia_xls((DATA / "RWTCm.xls").read_bytes(), "wti")
    assert df["period"].min() == pd.Timestamp("1986-01-01")
    assert (df["period"].dt.day == 1).all()
    assert df["value"].between(5, 200).all()
    with pytest.raises(SourceError, match="not a workbook"):
        sources.parse_eia_xls(b"<html>moved</html>", "wti")


def test_csv_source_errors(tmp_path):
    from econind.config import CsvSource

    p = tmp_path / "x.csv"
    p.write_text("month,amount\n2024-01-01,1\nnot a date,2\n", encoding="utf-8")
    with pytest.raises(SourceError, match="column 'date'"):
        sources.read_csv_source("x", CsvSource(type="csv", path=str(p)))
    with pytest.raises(SourceError, match="could not be read"):
        sources.read_csv_source(
            "x", CsvSource(type="csv", path=str(p), date_column="month", value_column="amount")
        )
    with pytest.raises(SourceError, match="cannot read"):
        sources.read_csv_source("x", CsvSource(type="csv", path=str(tmp_path / "none.csv")))
    p.write_text("d,v,r\n2024-01-01,1,2024-02-10\n2024-02-01,2,2024-03-12\n", encoding="utf-8")
    df, _ = sources.read_csv_source(
        "x", CsvSource(type="csv", path=str(p), date_column="d", value_column="v", release_column="r")
    )
    assert sources.first_release_lag(df) == 12


def test_fetch_live_writes_raw_files_and_manifest(tmp_path):
    cfg = statcan_config(tmp_path)
    obs, meta, manifest = fetch.fetch_live(cfg, raw_root=tmp_path / "raw", post=fake_post, get=fake_get)
    assert set(obs["series_id"]) == {"emp", "cpi", "wti"}
    lags = dict(zip(meta["series_id"], meta["publication_lag_days"], strict=True))
    assert lags == {"emp": 6, "cpi": 18, "wti": 5}
    raw = list((tmp_path / "raw").iterdir())[0]
    assert {p.name for p in raw.iterdir()} == {
        "statcan_series_info.json",
        "statcan_vectors.json",
        "eia_RWTC.xls",
    }
    assert all(len(r["sha256"]) == 64 for r in manifest["requests"])
    emp = next(s for s in manifest["series"] if s["series_id"] == "emp")
    assert emp["vector"] == 2064512 and emp["licence"].startswith("Statistics Canada")


def test_snapshot_roundtrip_and_store(tmp_path):
    cfg = statcan_config(tmp_path)
    obs, meta, manifest = fetch.fetch_live(cfg, raw_root=tmp_path / "raw", post=fake_post, get=fake_get)
    fetch.save_snapshot(obs, manifest, tmp_path / "snap")
    first = (tmp_path / "snap" / "observations.csv.gz").read_bytes()
    fetch.save_snapshot(obs, manifest, tmp_path / "snap")
    assert (tmp_path / "snap" / "observations.csv.gz").read_bytes() == first
    obs2, meta2, _ = fetch.load_snapshot(tmp_path / "snap")
    assert len(obs2) == len(obs)
    assert (
        meta2.set_index("series_id")["publication_lag_days"].to_dict()
        == meta.set_index("series_id")["publication_lag_days"].to_dict()
    )
    cfg.sample = str(tmp_path / "snap")
    fid1 = fetch.run_fetch(cfg)
    fid2 = fetch.run_fetch(cfg)
    assert (fid1, fid2) == (1, 2)
    con = store.connect(cfg.store_path)
    assert store.fetch_ids(con) == [1, 2]
    assert len(store.observations(con, 2)) == len(obs)
    con.close()
    with pytest.raises(SourceError, match="not a snapshot"):
        fetch.load_snapshot(tmp_path)


def test_snapshot_missing_series(tmp_path, series_data):
    cfg = statcan_config(tmp_path)
    obs = make_obs({"emp": series_data["follower"]}, {"emp": 6})
    meta = pd.DataFrame([{"series_id": "emp", "publication_lag_days": 6, "lag_measured": True}])
    with pytest.raises(SourceError, match="no data for catalogue series"):
        fetch.restrict_to_catalogue(cfg, obs, meta)


def test_bundled_sample_matches_catalogue():
    obs, meta, manifest = fetch.load_snapshot(Path(__file__).resolve().parents[1] / "data" / "sample")
    assert obs["series_id"].nunique() == 12
    assert set(meta["publication_lag_days"]) and meta["publication_lag_days"].min() >= 0
    assert manifest["origin"] == "live"
