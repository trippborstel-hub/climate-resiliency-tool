from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import warnings

import numpy as np
import pandas as pd
import s3fs
import xarray as xr

from . import config

NEX_BUCKET_PREFIX = "nex-gddp-cmip6/NEX-GDDP-CMIP6"
V2_SUFFIX = "_v2.0"

MODEL_GRIDS: dict[str, str] = {
    "GFDL-ESM4": "gr1",
    "MPI-ESM1-2-LR": "gn",
    "ACCESS-CM2": "gn",
    "MRI-ESM2-0": "gn",
    "INM-CM5-0": "gr1",
    "EC-Earth3": "gr",
}

DEFAULT_MODELS: tuple[str, ...] = ("GFDL-ESM4", "MPI-ESM1-2-LR", "ACCESS-CM2")
DEFAULT_VARIANT = "r1i1p1f1"


@dataclass(frozen=True)
class Horizon:
    name: str
    scenario: str
    years: tuple[int, ...]


DEFAULT_HORIZONS: tuple[Horizon, ...] = (
    Horizon("baseline", "historical", tuple(range(2010, 2015))),
    Horizon("2050_ssp245", "ssp245", tuple(range(2048, 2053))),
    Horizon("2050_ssp585", "ssp585", tuple(range(2048, 2053))),
)

DEFAULT_VARIABLES: tuple[str, ...] = ("tasmax", "pr")


def _nex_key(model: str, scenario: str, variable: str, year: int) -> str:
    grid = MODEL_GRIDS[model]
    fname = f"{variable}_day_{model}_{scenario}_{DEFAULT_VARIANT}_{grid}_{year}{V2_SUFFIX}.nc"
    return f"{NEX_BUCKET_PREFIX}/{model}/{scenario}/{DEFAULT_VARIANT}/{variable}/{fname}"


def download_nex_file(
    model: str,
    scenario: str,
    variable: str,
    year: int,
    fs: s3fs.S3FileSystem | None = None,
) -> Path:
    config.ensure_dirs()
    (config.CACHE_DIR / "nex").mkdir(parents=True, exist_ok=True)
    key = _nex_key(model, scenario, variable, year)
    local = config.CACHE_DIR / "nex" / Path(key).name
    if local.exists():
        return local
    fs = fs or s3fs.S3FileSystem(anon=True)
    fs.get(key, str(local))
    return local


def _sample_timeseries(ds: xr.Dataset, var: str, lat: float, lon: float) -> np.ndarray:
    pt = ds[var].sel(lat=lat, lon=lon % 360, method="nearest")
    return np.asarray(pt.values)


def _indicators(var: str, daily: np.ndarray) -> dict[str, float]:
    if var == "tasmax":
        celsius = daily - 273.15
        return {
            "tasmax_mean_c": float(np.mean(celsius)),
            "tasmax_p99_c": float(np.percentile(celsius, 99)),
            "heat_days_above_35c": float(np.sum(celsius > 35)),
            "heat_days_above_40c": float(np.sum(celsius > 40)),
        }
    if var == "pr":
        mm_per_day = daily * 86400.0
        return {
            "pr_annual_total_mm": float(np.sum(mm_per_day)),
            "pr_rx1day_mm": float(np.max(mm_per_day)),
            "pr_wet_days_above_20mm": float(np.sum(mm_per_day > 20)),
        }
    raise ValueError(f"no indicators defined for variable {var!r}")


def precomputed_indicators_path() -> Path:
    return config.CACHE_DIR / "nex_indicators.zarr"


def _yearly_indicator_grids(variable: str, daily: np.ndarray) -> dict[str, np.ndarray]:
    """Compute whole-grid indicator arrays from a year of daily (time, lat, lon) data."""
    if variable == "tasmax":
        c = daily - 273.15
        return {
            "tasmax_mean_c": c.mean(axis=0, dtype=np.float32),
            "tasmax_p99_c": np.percentile(c, 99, axis=0).astype(np.float32),
            "heat_days_above_35c": (c > 35).sum(axis=0).astype(np.float32),
            "heat_days_above_40c": (c > 40).sum(axis=0).astype(np.float32),
        }
    if variable == "pr":
        mm = daily * 86400.0
        return {
            "pr_annual_total_mm": mm.sum(axis=0, dtype=np.float32),
            "pr_rx1day_mm": mm.max(axis=0).astype(np.float32),
            "pr_wet_days_above_20mm": (mm > 20).sum(axis=0).astype(np.float32),
        }
    raise ValueError(f"no indicators defined for variable {variable!r}")


def precompute_global_indicators(
    horizons: tuple[Horizon, ...] = DEFAULT_HORIZONS,
    variables: tuple[str, ...] = DEFAULT_VARIABLES,
    models: tuple[str, ...] = DEFAULT_MODELS,
    output: Path | None = None,
    progress: bool = True,
) -> Path:
    """Compute per-grid-cell indicators across all (model, horizon, variable, year) files
    and store as a single Zarr with dims (model, horizon, lat, lon) per indicator.

    Drops the need to keep the 19 GB NEX cache around for subsequent site lookups.
    """
    import shutil

    output = output or precomputed_indicators_path()
    fs = s3fs.S3FileSystem(anon=True)

    # acc[(model, horizon_name, indicator)] = list of (lat, lon) yearly grids
    acc: dict[tuple[str, str, str], list[np.ndarray]] = {}

    total = sum(len(h.years) for h in horizons) * len(variables) * len(models)
    i = 0
    lat_coord = lon_coord = None
    for h in horizons:
        for var in variables:
            for model in models:
                for year in h.years:
                    i += 1
                    if progress:
                        print(f"  [{i:>3}/{total}] {model} {var} {h.scenario} {year}", flush=True)
                    path = download_nex_file(model, h.scenario, var, year, fs=fs)
                    with xr.open_dataset(path, engine="h5netcdf") as ds:
                        if lat_coord is None:
                            lat_coord = ds["lat"].values
                            lon_coord = ds["lon"].values
                        daily = ds[var].values  # (time, lat, lon)
                    for ind, grid in _yearly_indicator_grids(var, daily).items():
                        acc.setdefault((model, h.name, ind), []).append(grid)

    indicator_names = sorted({k[2] for k in acc.keys()})
    model_names = list(models)
    horizon_names = [h.name for h in horizons]

    data_vars = {}
    for ind in indicator_names:
        arr = np.full(
            (len(model_names), len(horizon_names), len(lat_coord), len(lon_coord)),
            np.nan,
            dtype=np.float32,
        )
        for mi, m in enumerate(model_names):
            for hi, hn in enumerate(horizon_names):
                grids = acc.get((m, hn, ind))
                if grids:
                    arr[mi, hi] = np.mean(grids, axis=0, dtype=np.float32)
        data_vars[ind] = (("model", "horizon", "lat", "lon"), arr)

    out_ds = xr.Dataset(
        data_vars,
        coords={
            "model": model_names,
            "horizon": horizon_names,
            "lat": lat_coord,
            "lon": lon_coord,
        },
    )
    if output.exists():
        shutil.rmtree(output)
    # Explicit zarr encoding: chunk spatially for fast point lookups (no dask needed)
    encoding = {
        var: {"chunks": (len(model_names), len(horizon_names), 60, 144)}
        for var in data_vars
    }
    out_ds.to_zarr(output, mode="w", encoding=encoding)
    return output


def _open_precomputed(path: Path | None = None) -> xr.Dataset | None:
    p = path or precomputed_indicators_path()
    if not p.exists():
        return None
    return xr.open_zarr(p)


def _project_sites_fast(
    sites_df: pd.DataFrame,
    ds: xr.Dataset,
    horizons: tuple[Horizon, ...],
    progress: bool,
) -> pd.DataFrame:
    """Sample the pre-aggregated Zarr at each site's lat/lon. Matches slow-path schema."""
    has_coords = sites_df["lat"].notna() & sites_df["lon"].notna()
    valid = sites_df.loc[has_coords].copy()
    out = sites_df.copy()

    # Batch lookup: build a DataArray of sample points and sel once per indicator
    site_lats = xr.DataArray(valid["lat"].to_numpy(), dims=["site"])
    site_lons = xr.DataArray(valid["lon"].to_numpy() % 360, dims=["site"])

    indicator_names = list(ds.data_vars)
    horizon_names = [h.name for h in horizons]
    available_horizons = [h for h in horizon_names if h in ds.coords["horizon"].values.tolist()]

    for ind in indicator_names:
        if progress:
            print(f"  sampling {ind}", flush=True)
        sampled = (
            ds[ind]
            .sel(horizon=available_horizons)
            .sel(lat=site_lats, lon=site_lons, method="nearest")
            .compute()
        )
        # shape: (model, horizon, site)
        per_model = sampled.values  # np.ndarray
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", r"(Mean of empty slice|All-NaN slice encountered)")
            ens_mean = np.nanmean(per_model, axis=0)  # (horizon, site)
            ens_min = np.nanmin(per_model, axis=0)
            ens_max = np.nanmax(per_model, axis=0)
        for hi, hn in enumerate(available_horizons):
            col_mean = dict(zip(valid["site_id"].to_numpy(), ens_mean[hi]))
            col_min = dict(zip(valid["site_id"].to_numpy(), ens_min[hi]))
            col_max = dict(zip(valid["site_id"].to_numpy(), ens_max[hi]))
            out[f"{ind}_{hn}"] = out["site_id"].map(col_mean)
            out[f"{ind}_{hn}_min"] = out["site_id"].map(col_min)
            out[f"{ind}_{hn}_max"] = out["site_id"].map(col_max)

    baseline_name = horizons[0].name
    for h in horizons[1:]:
        for ind in indicator_names:
            base_col = f"{ind}_{baseline_name}"
            fut_col = f"{ind}_{h.name}"
            if base_col in out.columns and fut_col in out.columns:
                out[f"delta_{ind}_{h.name}"] = out[fut_col] - out[base_col]
    return out


def project_sites(
    sites_df: pd.DataFrame,
    horizons: tuple[Horizon, ...] = DEFAULT_HORIZONS,
    variables: tuple[str, ...] = DEFAULT_VARIABLES,
    models: tuple[str, ...] = DEFAULT_MODELS,
    progress: bool = True,
) -> pd.DataFrame:
    """Attach multi-model ensemble climate indicators to a scored-sites DataFrame.

    For each (site, horizon, indicator) triple, emits:
      - ensemble mean (column `{ind}_{horizon}`)
      - ensemble min / max across model means (`_min`, `_max` suffixes)
    Plus per-horizon deltas vs. the baseline horizon.

    Prefers the pre-aggregated Zarr if present; falls back to the slow path otherwise.
    """
    pre = _open_precomputed()
    if pre is not None:
        if progress:
            print("Using pre-aggregated NEX-GDDP indicators (Zarr).", flush=True)
        try:
            return _project_sites_fast(sites_df, pre, horizons, progress)
        finally:
            pre.close()

    fs = s3fs.S3FileSystem(anon=True)
    has_coords = sites_df["lat"].notna() & sites_df["lon"].notna()
    lats = sites_df.loc[has_coords, "lat"].to_numpy()
    lons = sites_df.loc[has_coords, "lon"].to_numpy()
    ids = sites_df.loc[has_coords, "site_id"].to_numpy()

    # Per (site, horizon, model, indicator) → list of yearly values
    acc: dict[tuple[str, str, str, str], list[float]] = {}

    total_files = sum(len(h.years) for h in horizons) * len(variables) * len(models)
    i = 0
    for h in horizons:
        for var in variables:
            for model in models:
                for year in h.years:
                    i += 1
                    if progress:
                        print(f"  [{i:>3}/{total_files}] {model} {var} {h.scenario} {year}", flush=True)
                    path = download_nex_file(model, h.scenario, var, year, fs=fs)
                    with xr.open_dataset(path, engine="h5netcdf") as ds:
                        for sid, lat, lon in zip(ids, lats, lons):
                            daily = _sample_timeseries(ds, var, lat, lon)
                            for ind, val in _indicators(var, daily).items():
                                acc.setdefault((sid, h.name, model, ind), []).append(val)

    out = sites_df.copy()
    indicator_names = {k[3] for k in acc.keys()}

    for h in horizons:
        for ind in indicator_names:
            mean_col: dict[str, float] = {}
            min_col: dict[str, float] = {}
            max_col: dict[str, float] = {}
            for sid in ids:
                per_model_means = [
                    float(np.mean(acc[(sid, h.name, m, ind)]))
                    for m in models
                    if (sid, h.name, m, ind) in acc
                ]
                if per_model_means:
                    mean_col[sid] = float(np.mean(per_model_means))
                    min_col[sid] = float(np.min(per_model_means))
                    max_col[sid] = float(np.max(per_model_means))
            out[f"{ind}_{h.name}"] = out["site_id"].map(mean_col)
            out[f"{ind}_{h.name}_min"] = out["site_id"].map(min_col)
            out[f"{ind}_{h.name}_max"] = out["site_id"].map(max_col)

    baseline_name = horizons[0].name
    for h in horizons[1:]:
        for ind in indicator_names:
            base_col = f"{ind}_{baseline_name}"
            fut_col = f"{ind}_{h.name}"
            if base_col in out.columns and fut_col in out.columns:
                out[f"delta_{ind}_{h.name}"] = out[fut_col] - out[base_col]
    return out
