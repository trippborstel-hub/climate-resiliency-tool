from __future__ import annotations

# Maps our internal peril taxonomy to FEMA NRI per-hazard risk score columns (0–100).
PERIL_TO_NRI_SCORE: dict[str, str] = {
    "flood_inland": "IFLD_RISKS",
    "flood_coastal": "CFLD_RISKS",
    "wildfire": "WFIR_RISKS",
    "heat_extreme": "HWAV_RISKS",
    "cold_wave": "CWAV_RISKS",
    "drought": "DRGT_RISKS",
    "tropical_cyclone": "HRCN_RISKS",
    "tornado": "TRND_RISKS",
    "hail": "HAIL_RISKS",
    "strong_wind": "SWND_RISKS",
    "winter_weather": "WNTW_RISKS",
    "ice_storm": "ISTM_RISKS",
    "lightning": "LTNG_RISKS",
    "earthquake": "ERQK_RISKS",
    "landslide": "LNDS_RISKS",
    "avalanche": "AVLN_RISKS",
    "tsunami": "TSUN_RISKS",
    "volcanic": "VLCN_RISKS",
}

NRI_COMPOSITE_COL = "RISK_SCORE"

# Per-peril building-EAL columns (dollars/year of expected loss to buildings).
# Drought is omitted intentionally — NRI scores it against agriculture, not buildings.
PERIL_TO_NRI_EALB: dict[str, str] = {
    "flood_inland": "IFLD_EALB",
    "flood_coastal": "CFLD_EALB",
    "wildfire": "WFIR_EALB",
    "heat_extreme": "HWAV_EALB",
    "cold_wave": "CWAV_EALB",
    "tropical_cyclone": "HRCN_EALB",
    "tornado": "TRND_EALB",
    "hail": "HAIL_EALB",
    "strong_wind": "SWND_EALB",
    "winter_weather": "WNTW_EALB",
    "ice_storm": "ISTM_EALB",
    "lightning": "LTNG_EALB",
    "earthquake": "ERQK_EALB",
    "landslide": "LNDS_EALB",
    "avalanche": "AVLN_EALB",
    "tsunami": "TSUN_EALB",
    "volcanic": "VLCN_EALB",
}

NRI_EAL_BUILDING_TOTAL_COL = "EAL_VALB"  # tract-level total building EAL $
NRI_EAL_TOTAL_COL = "EAL_VALT"  # tract-level total EAL $ across all asset classes
NRI_BUILDVALUE_COL = "BUILDVALUE"  # tract-level total replacement value of buildings

# For forward-looking EAL: scale baseline per-peril EAL by the ratio of a future
# projection indicator to its baseline value. Only perils with a defensible climate
# signal appear here; others hold at baseline (earthquake, tornado, hail, etc.).
PERIL_PROJECTION_INDICATOR: dict[str, str] = {
    "heat_extreme": "heat_days_above_35c",
    "flood_inland": "pr_rx1day_mm",
    "flood_coastal": "pr_rx1day_mm",
    "tropical_cyclone": "pr_rx1day_mm",
}

# Clipping to prevent blow-ups from near-zero baselines (e.g., Seattle heat days).
EAL_PROJECTION_RATIO_FLOOR = 0.3
EAL_PROJECTION_RATIO_CEIL = 5.0
EAL_PROJECTION_BASELINE_FLOOR = 0.1  # minimum baseline indicator value used in the ratio
