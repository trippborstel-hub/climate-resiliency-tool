from __future__ import annotations

from pathlib import Path

import pandas as pd
import requests

from . import config
from .taxonomy import (
    NRI_BUILDVALUE_COL,
    NRI_COMPOSITE_COL,
    NRI_EAL_BUILDING_TOTAL_COL,
    NRI_EAL_TOTAL_COL,
    PERIL_TO_NRI_EALB,
    PERIL_TO_NRI_SCORE,
)

NRI_FEATURESERVER = (
    "https://services.arcgis.com/XG15cJAlne2vxtgt/ArcGIS/rest/services/"
    "National_Risk_Index_Census_Tracts/FeatureServer/0/query"
)

ID_FIELDS = ["TRACTFIPS", "STATE", "COUNTY", "POPULATION", NRI_BUILDVALUE_COL]
EAL_FIELDS = [NRI_EAL_TOTAL_COL, NRI_EAL_BUILDING_TOTAL_COL]
PAGE_SIZE = 2000


def _query_page(offset: int, fields: list[str]) -> list[dict]:
    params = {
        "where": "1=1",
        "outFields": ",".join(fields),
        "returnGeometry": "false",
        "resultOffset": offset,
        "resultRecordCount": PAGE_SIZE,
        "orderByFields": "OBJECTID",
        "f": "json",
    }
    r = requests.get(NRI_FEATURESERVER, params=params, timeout=120)
    r.raise_for_status()
    payload = r.json()
    if "error" in payload:
        raise RuntimeError(f"ArcGIS query failed: {payload['error']}")
    return [f["attributes"] for f in payload.get("features", [])]


def download_nri_tracts(force: bool = False, progress: bool = True) -> Path:
    """Paginate the FEMA NRI ArcGIS FeatureServer and cache a slim CSV."""
    config.ensure_dirs()
    target = config.CACHE_DIR / "NRI_CensusTracts.csv"
    if target.exists() and not force:
        return target

    fields = (
        ID_FIELDS
        + [NRI_COMPOSITE_COL]
        + list(PERIL_TO_NRI_SCORE.values())
        + EAL_FIELDS
        + list(PERIL_TO_NRI_EALB.values())
    )
    offset = 0
    batches: list[list[dict]] = []
    while True:
        page = _query_page(offset, fields)
        if not page:
            break
        batches.append(page)
        if progress:
            print(f"  fetched {offset + len(page):>6} tracts", flush=True)
        if len(page) < PAGE_SIZE:
            break
        offset += PAGE_SIZE

    rows = [r for batch in batches for r in batch]
    df = pd.DataFrame(rows)
    df.to_csv(target, index=False)
    return target


def load_nri_tracts(path: Path | None = None) -> pd.DataFrame:
    path = path or download_nri_tracts()
    return pd.read_csv(path, dtype={"TRACTFIPS": str}, low_memory=False)
