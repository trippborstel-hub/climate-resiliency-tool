from __future__ import annotations

import warnings

import pandas as pd

from .fema_nri import load_nri_tracts
from .geocode import geocode_address, lookup_tract_geoid
from .sites import Site
from .taxonomy import (
    EAL_PROJECTION_BASELINE_FLOOR,
    EAL_PROJECTION_RATIO_CEIL,
    EAL_PROJECTION_RATIO_FLOOR,
    NRI_BUILDVALUE_COL,
    NRI_COMPOSITE_COL,
    NRI_EAL_BUILDING_TOTAL_COL,
    PERIL_PROJECTION_INDICATOR,
    PERIL_TO_NRI_EALB,
    PERIL_TO_NRI_SCORE,
)


def _resolve_coords(site: Site) -> tuple[float | None, float | None, bool]:
    """Return (lat, lon, was_geocoded). Geocodes from address if coords missing."""
    if site.lat is not None and site.lon is not None:
        return site.lat, site.lon, False
    if site.address:
        try:
            coords = geocode_address(site.address)
        except Exception as e:
            warnings.warn(f"geocoding failed for site {site.site_id}: {e}")
            return None, None, False
        if coords:
            return coords[0], coords[1], True
    return None, None, False


def _safe_lookup_tract(lat: float, lon: float, site_id: str) -> str | None:
    try:
        return lookup_tract_geoid(lat, lon)
    except Exception as e:
        warnings.warn(f"tract lookup failed for site {site_id}: {e}")
        return None


def score_sites(sites: list[Site], nri: pd.DataFrame | None = None) -> pd.DataFrame:
    nri = nri if nri is not None else load_nri_tracts()
    nri_by_tract = nri.set_index("TRACTFIPS")

    rows: list[dict] = []
    for s in sites:
        lat, lon, geocoded = _resolve_coords(s)
        geoid = _safe_lookup_tract(lat, lon, s.site_id) if (lat is not None and lon is not None) else None
        row: dict = {
            "site_id": s.site_id,
            "company": s.company,
            "name": s.name,
            "address": s.address,
            "lat": lat,
            "lon": lon,
            "asset_type": getattr(s, "asset_type", None),
            "replacement_value_usd": s.replacement_value_usd,
            "geocoded_from_address": geocoded,
            "tract_geoid": geoid,
        }
        if geoid and geoid in nri_by_tract.index:
            tract = nri_by_tract.loc[geoid]
            row["nri_composite"] = tract.get(NRI_COMPOSITE_COL)
            for peril, col in PERIL_TO_NRI_SCORE.items():
                row[f"score_{peril}"] = tract.get(col)

            # Expected annual loss in $: scale tract-level building EAL by the site's
            # share of tract building value. Requires replacement_value_usd on the site.
            build_value = tract.get(NRI_BUILDVALUE_COL)
            rv = s.replacement_value_usd
            if rv and build_value and build_value > 0:
                share = rv / build_value
                tract_total = tract.get(NRI_EAL_BUILDING_TOTAL_COL)
                if pd.notna(tract_total):
                    row["eal_total_usd"] = float(tract_total) * share
                for peril, col in PERIL_TO_NRI_EALB.items():
                    peril_eal = tract.get(col)
                    if pd.notna(peril_eal):
                        row[f"eal_{peril}_usd"] = float(peril_eal) * share
        rows.append(row)
    return pd.DataFrame(rows)


def add_forward_eal(df: pd.DataFrame, horizons: list[str] | None = None) -> pd.DataFrame:
    """Add forward-looking per-peril and total EAL columns for each future horizon.

    For perils with a climate-signal projection mapping (see PERIL_PROJECTION_INDICATOR),
    future_eal = baseline_eal × clip(future_indicator / max(baseline_indicator, floor)).
    Perils without a projection mapping (earthquake, tornado, hail, etc.) carry forward
    at baseline. Requires projection columns (e.g. `heat_days_above_35c_2050_ssp245`)
    to already be present on the DataFrame.

    Emits:
        eal_{peril}_usd_{horizon}      — per-peril future EAL
        eal_total_usd_{horizon}        — sum of all per-peril future EALs
        delta_eal_total_usd_{horizon}  — future total minus baseline total
    """
    if horizons is None:
        # Auto-detect: any horizon found on the rx1day column except baseline
        horizons = [
            c.replace("pr_rx1day_mm_", "")
            for c in df.columns
            if c.startswith("pr_rx1day_mm_") and not c.endswith(("_min", "_max"))
            and c != "pr_rx1day_mm_baseline"
        ]
    if not horizons:
        return df

    all_peril_eal_cols = [
        c for c in df.columns
        if c.startswith("eal_") and c.endswith("_usd") and c != "eal_total_usd"
    ]
    if not all_peril_eal_cols:
        return df

    out = df.copy()
    for horizon in horizons:
        total = pd.Series(0.0, index=df.index)
        for eal_col in all_peril_eal_cols:
            peril = eal_col.replace("eal_", "").replace("_usd", "")
            indicator = PERIL_PROJECTION_INDICATOR.get(peril)
            out_col = f"{eal_col}_{horizon}"

            if indicator is None:
                # Not climate-projected — hold at baseline
                out[out_col] = df[eal_col]
            else:
                base_ind_col = f"{indicator}_baseline"
                fut_ind_col = f"{indicator}_{horizon}"
                if base_ind_col in df.columns and fut_ind_col in df.columns:
                    base_ind = df[base_ind_col]
                    fut_ind = df[fut_ind_col]
                    denom = base_ind.clip(lower=EAL_PROJECTION_BASELINE_FLOOR)
                    ratio = (fut_ind / denom).clip(
                        EAL_PROJECTION_RATIO_FLOOR, EAL_PROJECTION_RATIO_CEIL
                    )
                    # Where baseline was sub-floor, treat ratio as 1.0 (keep baseline)
                    ratio = ratio.where(base_ind > EAL_PROJECTION_BASELINE_FLOOR, 1.0)
                    out[out_col] = df[eal_col] * ratio
                else:
                    out[out_col] = df[eal_col]

            total = total + out[out_col].fillna(0)

        out[f"eal_total_usd_{horizon}"] = total
        if "eal_total_usd" in df.columns:
            out[f"delta_eal_total_usd_{horizon}"] = total - df["eal_total_usd"].fillna(0)
    return out


def company_rollup(scored: pd.DataFrame) -> pd.DataFrame:
    """Aggregate per-company: means for 0–100 scores, sums for dollar columns."""
    score_cols = [c for c in scored.columns if c.startswith("score_")]
    if "nri_composite" in scored.columns:
        score_cols = ["nri_composite"] + score_cols
    eal_cols = [
        c for c in scored.columns
        if c.startswith("eal_") and (c.endswith("_usd") or "_usd_" in c)
    ]
    value_cols = [c for c in ("replacement_value_usd",) if c in scored.columns]

    grouped = scored.groupby("company", dropna=False)
    parts: list[pd.DataFrame] = [grouped.size().to_frame("n_sites")]
    if value_cols or eal_cols:
        parts.append(grouped[value_cols + eal_cols].sum(numeric_only=True))
    if score_cols:
        parts.append(grouped[score_cols].mean(numeric_only=True))
    return pd.concat(parts, axis=1).reset_index()
