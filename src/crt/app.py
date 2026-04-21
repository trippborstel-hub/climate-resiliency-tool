from __future__ import annotations

from pathlib import Path

import pandas as pd
import pydeck as pdk
import streamlit as st

st.set_page_config(page_title="Climate Resiliency Tool", layout="wide")

HORIZON_NAMES = ["baseline", "2050_ssp245", "2050_ssp585"]
PERIL_LABEL = {
    "flood_inland": "Inland flood",
    "flood_coastal": "Coastal flood",
    "wildfire": "Wildfire",
    "heat_extreme": "Heat wave",
    "cold_wave": "Cold wave",
    "drought": "Drought",
    "tropical_cyclone": "Tropical cyclone",
    "tornado": "Tornado",
    "hail": "Hail",
    "strong_wind": "Strong wind",
    "winter_weather": "Winter weather",
    "ice_storm": "Ice storm",
    "lightning": "Lightning",
    "earthquake": "Earthquake",
    "landslide": "Landslide",
    "avalanche": "Avalanche",
    "tsunami": "Tsunami",
    "volcanic": "Volcanic",
}


def _load_scored() -> pd.DataFrame | None:
    st.sidebar.header("Data source")
    candidates = sorted(Path(".").glob("*scored*.csv"), key=lambda p: p.stat().st_mtime, reverse=True)
    if candidates:
        chosen = st.sidebar.selectbox(
            "Scored CSV in workspace",
            candidates,
            format_func=lambda p: f"{p.name}  ({p.stat().st_size // 1024} KB)",
        )
        return pd.read_csv(chosen)
    uploaded = st.sidebar.file_uploader("Upload scored.csv", type=["csv"])
    if uploaded is not None:
        return pd.read_csv(uploaded)
    return None


def _composite_to_color(score: float) -> list[int]:
    """Red-yellow-green gradient based on NRI composite score 0–100."""
    if pd.isna(score):
        return [160, 160, 160, 120]
    s = max(0, min(100, float(score))) / 100
    r = int(255 * s)
    g = int(220 * (1 - s))
    return [r, g, 40, 180]


def _render_map(df: pd.DataFrame) -> None:
    m = df.dropna(subset=["lat", "lon"]).copy()
    if m.empty:
        st.info("No sites have coordinates to map.")
        return
    if "nri_composite" in m.columns:
        m["color"] = m["nri_composite"].apply(_composite_to_color)
    else:
        m["color"] = [[200, 30, 30, 180]] * len(m)
    layer = pdk.Layer(
        "ScatterplotLayer",
        data=m,
        get_position="[lon, lat]",
        get_fill_color="color",
        get_radius=50000,
        radius_min_pixels=8,
        radius_max_pixels=40,
        pickable=True,
        opacity=0.9,
        stroked=True,
        get_line_color=[255, 255, 255, 220],
        line_width_min_pixels=1,
    )
    # Fit view to data extent, with a floor so 1-site or tight clusters still show context.
    lat_span = max(float(m["lat"].max() - m["lat"].min()), 2.0)
    lon_span = max(float(m["lon"].max() - m["lon"].min()), 2.0)
    span = max(lat_span, lon_span)
    zoom = 3.5 if span > 30 else 4.5 if span > 10 else 6
    view = pdk.ViewState(
        latitude=float(m["lat"].mean()),
        longitude=float(m["lon"].mean()),
        zoom=zoom,
    )
    tooltip = {
        "html": (
            "<b>{name}</b><br/>"
            "{company}<br/>"
            "Composite risk: {nri_composite}"
        ),
        "style": {"backgroundColor": "rgba(0,0,0,0.8)", "color": "white"},
    }
    st.pydeck_chart(pdk.Deck(layers=[layer], initial_view_state=view, tooltip=tooltip))


def _render_perils(df: pd.DataFrame) -> None:
    peril_cols = [c for c in df.columns if c.startswith("score_")]
    if not peril_cols:
        st.info("No FEMA NRI peril columns found.")
        return
    peril_df = df.set_index("name")[peril_cols].copy()
    peril_df.columns = [PERIL_LABEL.get(c.replace("score_", ""), c) for c in peril_cols]
    if "nri_composite" in df.columns:
        peril_df.insert(0, "Composite", df.set_index("name")["nri_composite"])
    styled = peril_df.style.background_gradient(cmap="Reds", vmin=0, vmax=100).format("{:.0f}")
    st.dataframe(styled, use_container_width=True)
    st.caption("0–100 scale. FEMA National Risk Index, census-tract level.")


def _render_projections(df: pd.DataFrame) -> None:
    indicator_bases = [
        "heat_days_above_35c",
        "heat_days_above_40c",
        "tasmax_mean_c",
        "tasmax_p99_c",
        "pr_annual_total_mm",
        "pr_rx1day_mm",
        "pr_wet_days_above_20mm",
    ]
    available = [i for i in indicator_bases if f"{i}_baseline" in df.columns]
    if not available:
        st.info("No projection columns found. Run `crt score --projections` first.")
        return
    indicator = st.selectbox("Indicator", available, format_func=lambda s: s.replace("_", " "))

    horizon_cols = [f"{indicator}_{h}" for h in HORIZON_NAMES if f"{indicator}_{h}" in df.columns]
    view = df.set_index("name")[horizon_cols].copy()
    view.columns = [h.replace("_", " ") for h in HORIZON_NAMES if f"{indicator}_{h}" in df.columns]
    st.dataframe(view.style.background_gradient(cmap="YlOrRd").format("{:.1f}"), use_container_width=True)

    delta_cols = [f"delta_{indicator}_{h}" for h in HORIZON_NAMES[1:] if f"delta_{indicator}_{h}" in df.columns]
    if delta_cols:
        st.subheader("Change vs baseline")
        deltas = df.set_index("name")[delta_cols].copy()
        deltas.columns = [c.replace(f"delta_{indicator}_", "").replace("_", " ") for c in delta_cols]
        st.dataframe(
            deltas.style.background_gradient(cmap="RdBu_r", vmin=-deltas.abs().max().max(), vmax=deltas.abs().max().max()).format("{:+.1f}"),
            use_container_width=True,
        )
        st.caption("Blue = cooler/drier than baseline; red = hotter/wetter.")


def _render_loss(df: pd.DataFrame) -> None:
    baseline_peril_cols = [
        c for c in df.columns
        if c.startswith("eal_") and c.endswith("_usd")
        and c != "eal_total_usd" and "_usd_" not in c
    ]
    if not baseline_peril_cols and "eal_total_usd" not in df.columns:
        st.info(
            "No expected-annual-loss (EAL) columns. "
            "Run `crt ingest-nri --force` to refresh FEMA data with EAL fields, then re-score with a CSV that includes `replacement_value_usd`."
        )
        return

    # Detect which horizons have forward EAL columns
    future_horizons = sorted({
        c.split("eal_total_usd_", 1)[1]
        for c in df.columns if c.startswith("eal_total_usd_") and not c.startswith("delta_")
    })
    rv_col = "replacement_value_usd" if "replacement_value_usd" in df.columns else None

    # Top metric row: baseline + each future horizon
    metric_cols = st.columns(1 + len(future_horizons) + (1 if rv_col else 0))
    idx = 0
    if "eal_total_usd" in df.columns:
        base_total = df["eal_total_usd"].sum()
        metric_cols[idx].metric("Baseline EAL", f"${base_total:,.0f}")
        idx += 1
        for h in future_horizons:
            fut_total = df[f"eal_total_usd_{h}"].sum()
            delta = fut_total - base_total
            label = h.replace("_", " ").replace("ssp245", "SSP2-4.5").replace("ssp585", "SSP5-8.5")
            metric_cols[idx].metric(
                f"{label} EAL",
                f"${fut_total:,.0f}",
                delta=f"{(fut_total/base_total - 1)*100:+.1f}%" if base_total > 0 else None,
            )
            idx += 1
    if rv_col:
        metric_cols[idx].metric("Total replacement value", f"${df[rv_col].sum():,.0f}")

    # Horizon-aware top-sites table
    st.subheader("Top 20 sites by expected annual loss")
    horizon_choices = ["baseline"] + future_horizons
    chosen = st.selectbox(
        "Rank by horizon",
        horizon_choices,
        format_func=lambda h: (h.replace("_", " ")
                               .replace("ssp245", "SSP2-4.5")
                               .replace("ssp585", "SSP5-8.5")),
    )
    eal_col = "eal_total_usd" if chosen == "baseline" else f"eal_total_usd_{chosen}"
    if eal_col in df.columns:
        show_cols = ["name", "company", "asset_type", "replacement_value_usd", "eal_total_usd"]
        show_cols += [f"eal_total_usd_{h}" for h in future_horizons]
        show_cols = [c for c in show_cols if c in df.columns]
        top = df.sort_values(eal_col, ascending=False).head(20)[show_cols].copy()
        fmt = {c: "${:,.0f}" for c in top.columns if c.startswith("eal_") or c == "replacement_value_usd"}
        st.dataframe(top.style.format(fmt), use_container_width=True)

    # Peril × horizon breakdown
    st.subheader("Portfolio EAL by peril × horizon")
    if baseline_peril_cols:
        peril_names = [c.replace("eal_", "").replace("_usd", "") for c in baseline_peril_cols]
        rows = []
        for base_col, peril in zip(baseline_peril_cols, peril_names):
            row = {"Peril": peril, "Baseline": df[base_col].sum()}
            for h in future_horizons:
                fut_col = f"eal_{peril}_usd_{h}"
                if fut_col in df.columns:
                    row[h.replace("_", " ").replace("ssp245", "SSP2-4.5").replace("ssp585", "SSP5-8.5")] = df[fut_col].sum()
            rows.append(row)
        pv = pd.DataFrame(rows).sort_values("Baseline", ascending=False).set_index("Peril")
        money_fmt = {c: "${:,.0f}" for c in pv.columns}
        st.dataframe(pv.style.format(money_fmt).background_gradient(cmap="Reds", axis=None), use_container_width=True)

    st.caption(
        "Baseline EAL = (tract building EAL from FEMA NRI) × (site replacement value / tract total building value). "
        "Forward EAL scales baseline by the ratio of a climate-signal indicator (e.g. `pr_rx1day_mm` for floods, `heat_days_above_35c` for heat). "
        "Non-climate perils (earthquake, tornado, hail, etc.) carry forward at baseline. "
        "Ratios clipped to [0.3, 5.0] to prevent blow-ups from near-zero baselines. "
        "Drought EAL omitted — NRI scores it against agriculture, not buildings."
    )


def _render_sources() -> None:
    from crt.projections import DEFAULT_HORIZONS, DEFAULT_MODELS, DEFAULT_VARIABLES
    from crt.taxonomy import PERIL_TO_NRI_SCORE

    st.subheader("Current hazard scores — FEMA National Risk Index")
    st.markdown(
        "- **Source**: FEMA NRI v1.20\n"
        "- **Access**: ArcGIS FeatureServer  \n"
        "  `services.arcgis.com/XG15cJAlne2vxtgt/.../National_Risk_Index_Census_Tracts/FeatureServer/0`\n"
        "- **Unit of analysis**: US census tract (11-digit GEOID)\n"
        "- **Coverage**: 50 states + DC + US territories (~85,154 tracts)\n"
        "- **Update cadence**: ~annual\n"
        f"- **Perils scored ({len(PERIL_TO_NRI_SCORE)})**: "
        + ", ".join(sorted(PERIL_TO_NRI_SCORE.keys()))
    )

    st.subheader("Forward-looking projections — NASA NEX-GDDP-CMIP6")
    st.markdown(
        "- **Source**: NASA NEX-GDDP-CMIP6 v2.0 (bias-corrected downscaled CMIP6)\n"
        "- **Access**: `s3://nex-gddp-cmip6/` (AWS Open Data, anonymous)\n"
        "- **Resolution**: ~25 km (0.25°), daily timestep\n"
        f"- **Models in ensemble**: {', '.join(DEFAULT_MODELS)}\n"
        f"- **Variables**: {', '.join(DEFAULT_VARIABLES)} (tasmax in K; pr in kg m⁻² s⁻¹)\n"
        "- **Horizons**:\n"
        + "\n".join(
            f"  - *{h.name}* — scenario `{h.scenario}`, years {h.years[0]}–{h.years[-1]}"
            for h in DEFAULT_HORIZONS
        )
    )

    st.subheader("Geocoding")
    st.markdown(
        "- **Source**: US Census Bureau Geocoder (free, no API key)  \n"
        "  Forward: `geocoding.geo.census.gov/geocoder/locations/onelineaddress`  \n"
        "  Reverse (→ tract): `geocoding.geo.census.gov/geocoder/geographies/coordinates`\n"
        "- **Coverage**: US addresses only"
    )

    st.subheader("Known limitations")
    st.markdown(
        "- **US-only** — FEMA NRI and the Census geocoder are US-scoped. "
        "Global coverage would require WRI Aqueduct (water/flood) and non-US geocoders.\n"
        "- **Grid resolution ~25 km** — not parcel-scale like First Street (~30 m).\n"
        "- **5-year averaging windows** — smoother than single-year but still noisy for "
        "extreme precipitation indicators (e.g. rx1day).\n"
        "- **No damage functions yet** — scores and physical indicators only, "
        "no expected-annual-loss (EAL) in dollars.\n"
        "- **Model uncertainty is real** — min/max columns bracket the 3-model ensemble spread; "
        "wider brackets = more disagreement across GCMs."
    )


def _render_rollup(df: pd.DataFrame) -> None:
    if "company" not in df.columns:
        return
    peril_cols = [c for c in df.columns if c.startswith("score_")]
    cols = (["nri_composite"] if "nri_composite" in df.columns else []) + peril_cols
    roll = df.groupby("company", dropna=False)[cols].mean(numeric_only=True)
    roll = roll.rename(columns={
        "nri_composite": "Composite",
        **{f"score_{k}": v for k, v in PERIL_LABEL.items()},
    })
    st.dataframe(roll.style.background_gradient(cmap="Reds", vmin=0, vmax=100).format("{:.0f}"), use_container_width=True)


def main() -> None:
    st.title("Climate Resiliency Tool")
    st.caption("Physical climate risk: FEMA NRI (current) + NEX-GDDP-CMIP6 (2050 projections, SSP2-4.5 & SSP5-8.5)")

    df = _load_scored()
    if df is None:
        st.info("Run `crt score data/samples/sites_example.csv -o scored.csv --projections` then reload, or upload a scored CSV in the sidebar.")
        return

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Sites", len(df))
    c2.metric("Companies", int(df["company"].nunique()) if "company" in df.columns else 0)
    if "nri_composite" in df.columns:
        c3.metric("Avg composite risk", f"{df['nri_composite'].mean():.1f}")
        c4.metric("Max composite risk", f"{df['nri_composite'].max():.1f}")

    st.subheader("Map")
    _render_map(df)

    tab_perils, tab_proj, tab_loss, tab_rollup, tab_raw, tab_src = st.tabs(
        ["Perils", "Projections", "Loss ($)", "Company rollup", "Raw data", "Data sources"]
    )
    with tab_perils:
        _render_perils(df)
    with tab_proj:
        _render_projections(df)
    with tab_loss:
        _render_loss(df)
    with tab_rollup:
        _render_rollup(df)
    with tab_raw:
        st.dataframe(df, use_container_width=True)
    with tab_src:
        _render_sources()


if __name__ == "__main__":
    main()
