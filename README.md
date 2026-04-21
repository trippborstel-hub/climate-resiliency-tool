# Climate Resiliency Tool (`crt`)

Assesses physical climate risk for a portfolio of company sites by joining
FEMA's National Risk Index (current hazards) with NASA NEX-GDDP-CMIP6
(forward-looking climate projections).

Given a CSV of sites — with lat/lon *or* US addresses — it returns, per site:

- 17 FEMA hazard scores (flood, wildfire, heat, hurricane, earthquake, …)
- Baseline vs 2050 heat indicators (days >35°C, p99 tasmax, …) under SSP2-4.5
- Multi-model ensemble (GFDL-ESM4, MPI-ESM1-2-LR, ACCESS-CM2) with min/max spread
- Company-level rollups

## Install

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

Python 3.11+ required.

## Usage

Cache the FEMA National Risk Index (one-time, ~30 s, 24 MB):

```bash
crt ingest-nri
```

Score sites against FEMA NRI only (fast):

```bash
crt score data/samples/sites_example.csv -o scored.csv --rollup company.csv
```

Score with forward climate projections (slow on first run):

```bash
crt score data/samples/sites_example.csv -o scored.csv --projections
```

## Input format

CSV with `site_id` required, and either `lat`+`lon` or `address`:

```csv
site_id,name,company,address,lat,lon,asset_type,replacement_value_usd
MIA-01,Miami HQ,Example Corp,,25.7617,-80.1918,office,45000000
DC-01,DC Office,Peer Inc,"1600 Pennsylvania Ave NW, Washington, DC 20500",,,office,40000000
```

Address rows are geocoded via the free Census geocoder.

## First-run expectations

- `crt ingest-nri`: ~30 s, 24 MB → `~/Library/Caches/crt/`
- `crt score --projections`: ~10 min, ~7 GB of NetCDF to `~/Library/Caches/crt/nex/`
- Re-runs hit cache; second run is ~1 min

## Data sources

- **FEMA National Risk Index** (ArcGIS FeatureServer, census-tract level)
- **NASA NEX-GDDP-CMIP6 v2.0** (AWS Open Data, `s3://nex-gddp-cmip6/`)
- **US Census Geocoder** (free, for address → lat/lon)

## Known limitations

- **US-only** (FEMA NRI is US-only; Census geocoder is US-only). Global coverage requires WRI Aqueduct.
- **Heat only** for projections — precipitation and SSP5-8.5 high-emission scenario not yet wired in.
- **Grid resolution** is ~25 km (NEX-GDDP native). Not parcel-scale like First Street.
- **Single scenario** (SSP2-4.5 "middle of the road"). No policy-pathway comparison yet.
- Forward-looking damage functions and expected-annual-loss (EAL) calculations are not implemented.
