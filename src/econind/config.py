"""The series catalogue and run settings, read from one YAML file.

Everything the pipeline knows about a series comes from here: where to fetch
it, what units it is in, whether it is seasonally adjusted, how to transform
it before modelling, and whether a rise is good or bad news. The code has no
built-in list of series, so the same pipeline runs on another province, any
Statistics Canada vector, or a user's own CSV.
"""

from __future__ import annotations

import re
from importlib import resources
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

SERIES_ID = re.compile(r"^[a-z][a-z0-9_]*$")
TABLE_ID = re.compile(r"^\d{2}-\d{2}-\d{4}(-\d{2})?$")
COORDINATE = re.compile(r"^\d+(\.\d+){0,9}$")

MODELS = ("seasonal_naive", "naive", "ets", "sarima", "regression")


class ConfigError(ValueError):
    """A config problem, worded so the user knows what to change."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StatcanSource(_Strict):
    type: Literal["statcan"]
    table: str = Field(description="Table number as printed on the table page, e.g. 14-10-0287-01.")
    coordinate: str = Field(description="Member ids for each dimension, dot separated, e.g. 10.3.1.1.1.1.")
    vector: int | None = Field(None, description="Vector id. Checked against the coordinate when fetched.")

    @field_validator("table")
    @classmethod
    def _table(cls, v: str) -> str:
        if not TABLE_ID.match(v):
            raise ValueError(f"table {v!r} should look like 14-10-0287-01")
        return v

    @field_validator("coordinate", mode="before")
    @classmethod
    def _quoted(cls, v: object) -> object:
        # YAML reads 23.2 as a number and 10.20 as 10.2, which would point at
        # the wrong member, so a coordinate has to be written as a string.
        if not isinstance(v, str):
            raise ValueError(f'put the coordinate in quotes, e.g. coordinate: "{v}"')
        return v

    @field_validator("coordinate")
    @classmethod
    def _coordinate(cls, v: str) -> str:
        if not COORDINATE.match(v):
            raise ValueError(f"coordinate {v!r} should be member ids separated by dots, e.g. 10.3.1.1.1.1")
        return v

    @property
    def product_id(self) -> int:
        # WDS wants the first eight digits; the last two are the view number.
        return int(self.table.replace("-", "")[:8])

    @property
    def padded_coordinate(self) -> str:
        parts = self.coordinate.split(".")
        return ".".join(parts + ["0"] * (10 - len(parts)))


class EiaSource(_Strict):
    type: Literal["eia"]
    series: str = Field(description="EIA petroleum series key, e.g. RWTC for WTI spot price.")


class CsvSource(_Strict):
    type: Literal["csv"]
    path: str
    date_column: str = "date"
    value_column: str = "value"
    release_column: str | None = Field(
        None, description="Optional column with the date each value was published."
    )


Source = Annotated[StatcanSource | EiaSource | CsvSource, Field(discriminator="type")]


class Series(_Strict):
    id: str
    name: str
    source: Source
    units: str
    seasonally_adjusted: bool
    transform: Literal["log", "level"] = Field(
        "log", description="log for positive quantities; level for rates already in percent."
    )
    rise_means: Literal["good", "bad", "neutral"] = "neutral"
    activity: bool = Field(False, description="Include in the composite activity index.")
    drivers: list[str] = Field(default_factory=list, description="Series ids used by the regression model.")
    publication_lag_days: int | None = Field(
        None,
        ge=0,
        le=400,
        description="Days from the end of a month to its first release. Measured from WDS if unset.",
    )
    description: str = ""

    @field_validator("id")
    @classmethod
    def _id(cls, v: str) -> str:
        if not SERIES_ID.match(v):
            raise ValueError(f"series id {v!r} must be lower case letters, digits and underscores")
        return v


class BacktestConfig(_Strict):
    horizons: list[int] = Field(default_factory=lambda: [1, 3, 6, 12])
    origins: int = Field(
        60, ge=1, description="Number of monthly forecast origins, counted back from the end."
    )
    min_train: int = Field(96, ge=36, description="Months of history a model needs before its first origin.")
    max_train: int = Field(240, ge=36, description="Training window cap, in months, to keep fits fast.")
    coverage: float = Field(0.8, gt=0, lt=1, description="Nominal coverage of prediction intervals.")
    models: list[str] = Field(default_factory=lambda: list(MODELS))
    exclude: tuple[str, str] | None = Field(
        ("2020-03", "2021-12"), description="Target months reported separately, e.g. the pandemic shock."
    )

    @field_validator("horizons")
    @classmethod
    def _horizons(cls, v: list[int]) -> list[int]:
        if not v or any(h < 1 or h > 12 for h in v):
            raise ValueError("horizons must be between 1 and 12 months")
        return sorted(set(v))

    @field_validator("models")
    @classmethod
    def _models(cls, v: list[str]) -> list[str]:
        bad = [m for m in v if m not in MODELS]
        if bad:
            raise ValueError(f"unknown model(s) {bad}; choose from {list(MODELS)}")
        if "seasonal_naive" not in v:
            # Every score is reported relative to this benchmark.
            v = ["seasonal_naive", *v]
        return v


class NowcastTarget(_Strict):
    target: str
    indicators: list[str]
    days_after_month_end: int = Field(
        20, ge=0, le=120, description="When the nowcast is made, in days after the end of the target month."
    )


class NowcastConfig(_Strict):
    targets: list[NowcastTarget] = Field(default_factory=list)
    evaluate_months: int = Field(72, ge=12)
    min_train: int = Field(48, ge=24)


class CompositeConfig(_Strict):
    min_series: int = Field(
        4, ge=1, description="Months with fewer activity series than this are left blank."
    )
    smoothing: int = Field(3, ge=1, le=12, description="Months in the moving average applied before growth.")


class Config(_Strict):
    name: str
    outputs: str = "outputs/run"
    sample: Literal["bundled"] | str | None = Field(
        None, description="Load a saved snapshot instead of fetching: 'bundled' or a folder path."
    )
    series: list[Series]
    backtest: BacktestConfig = Field(default_factory=BacktestConfig)
    forecast_horizon: int = Field(12, ge=1, le=12)
    nowcast: NowcastConfig = Field(default_factory=NowcastConfig)
    composite: CompositeConfig = Field(default_factory=CompositeConfig)
    freshness_tolerance_days: int = Field(10, ge=0)
    outlier_threshold: float = Field(5.0, gt=0)

    @model_validator(mode="after")
    def _references(self) -> Config:
        ids = [s.id for s in self.series]
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        if dupes:
            raise ValueError(f"series ids must be unique; repeated: {dupes}")
        known = set(ids)
        for s in self.series:
            missing = [d for d in s.drivers if d not in known]
            if missing:
                raise ValueError(f"series {s.id!r} lists drivers {missing} that are not in the catalogue")
            if s.id in s.drivers:
                raise ValueError(f"series {s.id!r} lists itself as a driver")
        for t in self.nowcast.targets:
            missing = [i for i in [t.target, *t.indicators] if i not in known]
            if missing:
                raise ValueError(f"nowcast target {t.target!r} refers to unknown series {missing}")
        return self

    def get(self, series_id: str) -> Series:
        for s in self.series:
            if s.id == series_id:
                return s
        raise KeyError(series_id)

    @property
    def out_dir(self) -> Path:
        return Path(self.outputs)

    @property
    def store_path(self) -> Path:
        return self.out_dir / "econ.duckdb"


def _format_error(err: ValidationError) -> str:
    lines = []
    for e in err.errors():
        where = ".".join(str(p) for p in e["loc"])
        lines.append(f"  {where}: {e['msg']}")
    return "\n".join(lines)


def parse_config(data: dict, origin: str = "config") -> Config:
    if not isinstance(data, dict):
        raise ConfigError(f"{origin}: expected a mapping at the top level")
    try:
        return Config.model_validate(data)
    except ValidationError as err:
        raise ConfigError(f"{origin} has problems:\n{_format_error(err)}") from None


def load_config(path: str | Path) -> Config:
    p = Path(path)
    if not p.exists():
        raise ConfigError(f"config file {p} not found")
    try:
        data = yaml.safe_load(p.read_text(encoding="utf-8"))
    except yaml.YAMLError as err:
        raise ConfigError(f"{p} is not valid YAML: {err}") from None
    return parse_config(data, str(p))


def bundled_sample_dir() -> Path:
    """Folder holding the sample snapshot, from the wheel or the source tree."""
    pkg = resources.files("econind") / "sample"
    if pkg.is_dir() and (pkg / "observations.csv.gz").is_file():
        return Path(str(pkg))
    return Path(__file__).resolve().parents[2] / "data" / "sample"


def demo_config_path() -> Path:
    pkg = resources.files("econind") / "sample" / "demo.yaml"
    if pkg.is_file():
        return Path(str(pkg))
    return Path(__file__).resolve().parents[2] / "configs" / "demo.yaml"
