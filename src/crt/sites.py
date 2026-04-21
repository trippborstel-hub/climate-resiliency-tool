from __future__ import annotations

import math
from pathlib import Path

import pandas as pd
from pydantic import BaseModel, Field, model_validator


class Site(BaseModel):
    site_id: str
    name: str | None = None
    company: str | None = None
    address: str | None = None
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    asset_type: str | None = None
    replacement_value_usd: float | None = None

    @model_validator(mode="after")
    def _has_location(self) -> "Site":
        has_coords = self.lat is not None and self.lon is not None
        has_address = bool(self.address and self.address.strip())
        if not (has_coords or has_address):
            raise ValueError(f"site {self.site_id!r} needs lat+lon or address")
        return self


REQUIRED = {"site_id"}


def _drop_nan(row: dict) -> dict:
    return {k: v for k, v in row.items() if not (isinstance(v, float) and math.isnan(v))}


def load_sites_csv(path: str | Path) -> list[Site]:
    df = pd.read_csv(path)
    missing = REQUIRED - set(df.columns)
    if missing:
        raise ValueError(f"sites CSV missing required columns: {sorted(missing)}")
    return [Site(**_drop_nan(row)) for row in df.to_dict(orient="records")]
