import json

import pandas as pd
import pytest

from econind import cli, pipeline
from econind.config import demo_config_path, load_config


@pytest.fixture
def demo_cfg(tmp_path):
    cfg = load_config(demo_config_path())
    cfg.outputs = str(tmp_path / "demo")
    # Two origins and three models keep the end-to-end test quick.
    cfg.backtest.origins = 2
    cfg.backtest.models = ["seasonal_naive", "naive", "regression"]
    return cfg


def test_full_run_on_bundled_sample(demo_cfg):
    summary = cli.run_all(demo_cfg, jobs=1)
    out = demo_cfg.out_dir
    for rel in [
        "manifest.json",
        "data/observations.parquet",
        "data/wide.csv",
        "quality/summary.csv",
        "indicators/latest.csv",
        "composite/index.csv",
        "backtest/scoreboard.csv",
        "backtest/selection.csv",
        "forecast/forecasts.csv",
        "nowcast/scores.csv",
        "nowcast/current.csv",
        "brief.md",
        "run_summary.json",
    ]:
        assert (out / rel).exists(), rel
    assert summary["series"] == 12
    assert summary["quality_status"] == {"ok": 12}
    fc = pd.read_csv(out / "forecast" / "forecasts.csv")
    assert fc.groupby("series_id")["selected"].sum().eq(12).all()  # one model x 12 steps
    brief = (out / "brief.md").read_text(encoding="utf-8")
    assert "## Headline" in brief and "## Nowcasts" in brief and "v2064512" in brief
    # Plain ASCII in generated docs.
    assert all(ord(ch) < 128 for ch in brief)
    wide = pd.read_csv(out / "data" / "wide.csv")
    assert wide.columns[0] == "period" and wide.shape[1] == 13


def test_steps_explain_missing_inputs(tmp_path, demo_cfg):
    with pytest.raises(pipeline.PipelineError, match="econ fetch"):
        pipeline.load_latest(demo_cfg)
    from econind.fetch import run_fetch

    run_fetch(demo_cfg)
    with pytest.raises(pipeline.PipelineError, match="econ backtest"):
        pipeline.step_forecast(demo_cfg)


def test_cli_commands(tmp_path, capsys, monkeypatch):
    cfg_path = tmp_path / "demo.yaml"
    text = demo_config_path().read_text(encoding="utf-8")
    text = text.replace("outputs: outputs/demo", f"outputs: {(tmp_path / 'o').as_posix()}")
    text = text.replace("origins: 12", "origins: 1")
    cfg_path.write_text(text, encoding="utf-8")
    c = ["--config", str(cfg_path)]
    assert cli.main(["fetch", *c]) == 0
    assert cli.main(["validate", *c, "--as-of", "2026-12-23"]) == 0
    assert cli.main(["indicators", *c]) == 0
    assert cli.main(["backtest", *c, "--jobs", "1", "--series", "employment", "cpi"]) == 0
    assert cli.main(["forecast", *c]) == 0
    assert cli.main(["nowcast", *c]) == 0
    assert cli.main(["brief", *c, "--output", str(tmp_path / "b.md")]) == 0
    assert cli.main(["snapshot", *c, str(tmp_path / "snap")]) == 0
    out = capsys.readouterr().out
    assert "Composite activity index" in out and "briefing note" in out
    assert (tmp_path / "snap" / "manifest.json").exists()


def test_cli_reports_config_errors(tmp_path, capsys):
    bad = tmp_path / "bad.yaml"
    bad.write_text("name: x\nseries: []\nbacktest: {horizons: [24]}\n", encoding="utf-8")
    assert cli.main(["validate", "--config", str(bad)]) == 2
    assert "between 1 and 12" in capsys.readouterr().err


def test_lookup_prints_members(monkeypatch, capsys):
    payload = [
        {
            "status": "SUCCESS",
            "object": {
                "cubeTitleEn": "Labour force characteristics",
                "cubeStartDate": "1976-01-01",
                "cubeEndDate": "2026-11-01",
                "releaseTime": "2026-12-04T08:30",
                "dimension": [
                    {
                        "dimensionPositionId": 1,
                        "dimensionNameEn": "Geography",
                        "member": [
                            {"memberId": 1, "memberNameEn": "Canada"},
                            {"memberId": 10, "memberNameEn": "Alberta"},
                        ],
                    }
                ],
            },
        }
    ]
    monkeypatch.setattr("econind.sources._post", lambda url, body, timeout: json.dumps(payload).encode())
    assert cli.main(["lookup", "14-10-0287-01", "--find", "alb"]) == 0
    out = capsys.readouterr().out
    assert "Alberta" in out and "Canada" not in out.split("Dimension 1")[1]


def test_version(capsys):
    with pytest.raises(SystemExit):
        cli.main(["--version"])
    assert "econ" in capsys.readouterr().out


def test_run_without_activity_series(config):
    # CSV sources and no series marked as an activity measure: no composite, still a brief.
    for s in config.series:
        s.activity = False
    config.backtest.origins = 2
    summary = cli.run_all(config, jobs=1)
    assert "composite_latest" not in summary
    assert not (config.out_dir / "composite" / "summary.json").exists()
    brief = (config.out_dir / "brief.md").read_text(encoding="utf-8")
    assert "## Headline" not in brief and "user-supplied files" in brief
