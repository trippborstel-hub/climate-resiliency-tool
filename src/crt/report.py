"""Generate a self-contained static HTML report from a scored CSV.

Intended for GitHub Pages hosting. Outputs two files:
  - index.html   — the report page (metrics, tables, sources)
  - map.html     — pydeck map embedded in the report via <iframe>
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd
import pydeck as pdk

from .taxonomy import (
    PERIL_PROJECTION_INDICATOR,
    PERIL_TO_NRI_EALB,
    PERIL_TO_NRI_SCORE,
)
from .projections import DEFAULT_HORIZONS, DEFAULT_MODELS, DEFAULT_VARIABLES


# ------------------------- map ------------------------- #

def _composite_color(score: float) -> list[int]:
    if pd.isna(score):
        return [160, 160, 160, 140]
    s = max(0.0, min(100.0, float(score))) / 100.0
    return [int(255 * s), int(220 * (1 - s)), 40, 200]


def _build_map(df: pd.DataFrame, output: Path) -> None:
    m = df.dropna(subset=["lat", "lon"]).copy()
    if "nri_composite" in m.columns:
        m["color"] = m["nri_composite"].apply(_composite_color)
    else:
        m["color"] = [[200, 30, 30, 200]] * len(m)
    m["name_short"] = m.get("name", pd.Series(m["site_id"])).fillna("").astype(str).str.slice(0, 60)
    # Pre-formatted display values so the tooltip template can render them cleanly
    if "eal_total_usd" in m.columns:
        m["eal_display"] = m["eal_total_usd"].apply(lambda v: f"${v:,.0f}" if pd.notna(v) else "—")
    else:
        m["eal_display"] = "—"
    m["composite_display"] = m.get("nri_composite", pd.Series([None] * len(m))).apply(
        lambda v: f"{v:.0f}" if pd.notna(v) else "—"
    )

    layer = pdk.Layer(
        "ScatterplotLayer",
        data=m,
        get_position="[lon, lat]",
        get_fill_color="color",
        get_radius=50000,
        radius_min_pixels=6,
        radius_max_pixels=30,
        pickable=True,
        opacity=0.85,
        stroked=True,
        get_line_color=[255, 255, 255, 220],
        line_width_min_pixels=1,
    )
    lat_span = max(float(m["lat"].max() - m["lat"].min()), 2.0)
    lon_span = max(float(m["lon"].max() - m["lon"].min()), 2.0)
    span = max(lat_span, lon_span)
    zoom = 3.5 if span > 30 else 4.5 if span > 10 else 6
    view = pdk.ViewState(
        latitude=float(m["lat"].mean()), longitude=float(m["lon"].mean()), zoom=zoom
    )
    tooltip = {
        "html": (
            "<b>{name_short}</b><br/>"
            "Composite risk: {composite_display}<br/>"
            "Expected annual loss: {eal_display}"
        ),
        "style": {"backgroundColor": "rgba(0,0,0,0.85)", "color": "white"},
    }
    deck = pdk.Deck(
        layers=[layer],
        initial_view_state=view,
        tooltip=tooltip,
        map_style=None,
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    deck.to_html(str(output))


# ------------------------- tables ------------------------- #

_MONEY = "${:,.0f}"

PERIL_LABELS = {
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

HORIZON_LABELS = {
    "baseline": "Baseline",
    "2050_ssp245": "2050 SSP2-4.5",
    "2050_ssp585": "2050 SSP5-8.5",
}


def _horizon_label(h: str) -> str:
    return HORIZON_LABELS.get(h, h.replace("_", " "))


def _detect_future_horizons(df: pd.DataFrame) -> list[str]:
    return sorted({
        c.split("eal_total_usd_", 1)[1]
        for c in df.columns
        if c.startswith("eal_total_usd_") and not c.startswith("delta_")
    })


def _metrics_block(df: pd.DataFrame, future_horizons: list[str]) -> str:
    items: list[tuple[str, str, str]] = []
    items.append(("Sites", f"{len(df):,}", ""))
    if "company" in df.columns:
        items.append(("Companies", f"{df['company'].nunique():,}", ""))
    if "replacement_value_usd" in df.columns:
        items.append(("Total replacement value", f"${df['replacement_value_usd'].sum():,.0f}", ""))
    if "eal_total_usd" in df.columns:
        base = df["eal_total_usd"].sum()
        items.append(("Baseline EAL", f"${base:,.0f}", "FEMA NRI, tract-level, scaled to site"))
        for h in future_horizons:
            fut = df[f"eal_total_usd_{h}"].sum()
            delta = (fut / base - 1) * 100 if base > 0 else 0
            items.append((
                f"{_horizon_label(h)} EAL",
                f"${fut:,.0f}",
                f"{delta:+.1f}% vs baseline",
            ))
    cards = "\n".join(
        f'<div class="metric-card"><div class="metric-label">{lab}</div>'
        f'<div class="metric-value">{val}</div>'
        f'<div class="metric-sub">{sub}</div></div>'
        for lab, val, sub in items
    )
    return f'<div class="metrics-grid">{cards}</div>'


def _top_sites_table(df: pd.DataFrame, future_horizons: list[str], n: int = 20) -> str:
    if "eal_total_usd" not in df.columns:
        return "<p><em>No EAL columns — skipping top-sites table.</em></p>"
    sort_by = f"eal_total_usd_{future_horizons[-1]}" if future_horizons else "eal_total_usd"
    cols = ["name", "company", "asset_type", "replacement_value_usd", "eal_total_usd"]
    cols += [f"eal_total_usd_{h}" for h in future_horizons]
    cols = [c for c in cols if c in df.columns]
    top = df.sort_values(sort_by, ascending=False).head(n)[cols].copy()
    money_cols = [c for c in top.columns if c.startswith("eal_") or c == "replacement_value_usd"]
    for c in money_cols:
        top[c] = top[c].apply(lambda v: f"${v:,.0f}" if pd.notna(v) else "—")
    renames = {
        "name": "Site",
        "company": "Company",
        "asset_type": "Asset type",
        "replacement_value_usd": "Replacement value",
        "eal_total_usd": "Baseline EAL",
    }
    for h in future_horizons:
        renames[f"eal_total_usd_{h}"] = f"{_horizon_label(h)} EAL"
    top = top.rename(columns=renames)
    return top.to_html(index=False, classes="data-table", border=0, escape=False)


def _peril_horizon_table(df: pd.DataFrame, future_horizons: list[str]) -> str:
    baseline_cols = [
        c for c in df.columns
        if c.startswith("eal_") and c.endswith("_usd")
        and c != "eal_total_usd" and "_usd_" not in c
    ]
    if not baseline_cols:
        return ""
    rows = []
    for bc in baseline_cols:
        peril = bc.replace("eal_", "").replace("_usd", "")
        row = {
            "Peril": PERIL_LABELS.get(peril, peril),
            "Baseline": df[bc].sum(),
            "Projected?": "yes" if peril in PERIL_PROJECTION_INDICATOR else "held",
        }
        for h in future_horizons:
            fc = f"eal_{peril}_usd_{h}"
            if fc in df.columns:
                row[_horizon_label(h)] = df[fc].sum()
        rows.append(row)
    tbl = pd.DataFrame(rows).sort_values("Baseline", ascending=False)
    money_cols = [c for c in tbl.columns if c not in ("Peril", "Projected?")]
    for c in money_cols:
        tbl[c] = tbl[c].apply(lambda v: f"${v:,.0f}" if pd.notna(v) else "—")
    return tbl.to_html(index=False, classes="data-table", border=0, escape=False)


def _sources_block() -> str:
    models_str = ", ".join(DEFAULT_MODELS)
    variables_str = ", ".join(DEFAULT_VARIABLES)
    horizons_lines = "".join(
        f"<li><code>{h.name}</code> — scenario <code>{h.scenario}</code>, "
        f"years {h.years[0]}–{h.years[-1]}</li>"
        for h in DEFAULT_HORIZONS
    )
    perils_str = ", ".join(sorted(PERIL_TO_NRI_SCORE.keys()))
    return f"""
    <h3>FEMA National Risk Index</h3>
    <ul>
      <li><strong>Source:</strong> FEMA NRI v1.20 (ArcGIS FeatureServer, census-tract level, ~85,154 tracts)</li>
      <li><strong>Perils ({len(PERIL_TO_NRI_SCORE)}):</strong> {perils_str}</li>
      <li><strong>EAL ({len(PERIL_TO_NRI_EALB)} perils):</strong> building-level expected annual loss $/yr
          scaled to each site by (site replacement value / tract total building value)</li>
    </ul>

    <h3>NASA NEX-GDDP-CMIP6 (projections)</h3>
    <ul>
      <li><strong>Source:</strong> NEX-GDDP-CMIP6 v2.0 bias-corrected, AWS Open Data
          (<code>s3://nex-gddp-cmip6/</code>)</li>
      <li><strong>Resolution:</strong> ~25 km (0.25°), daily</li>
      <li><strong>Models:</strong> {models_str}</li>
      <li><strong>Variables:</strong> {variables_str}</li>
      <li><strong>Horizons:</strong><ul>{horizons_lines}</ul></li>
      <li><strong>Pre-aggregation:</strong> yearly indicators averaged per horizon and stored
          as a ~40 MB Zarr; point lookup at any lat/lon is microseconds</li>
    </ul>

    <h3>Geocoding</h3>
    <ul>
      <li>US Census Bureau Geocoder (free, US-only)</li>
    </ul>

    <h3>Known limitations</h3>
    <ul>
      <li>US-only coverage (FEMA NRI + Census geocoder are US-scoped)</li>
      <li>Grid resolution ~25 km — not parcel-scale</li>
      <li>Forward EAL uses a simple ratio-of-indicator method; ratios clipped to [0.3, 5.0]</li>
      <li>Coastal flood projection does not yet incorporate sea-level rise</li>
      <li>Earthquake, tornado, hail, etc. held at baseline EAL (not climate-driven)</li>
      <li>3-model ensemble is modest; real products use 10+ models and 20–30 year windows</li>
    </ul>
    """


# ------------------------- assembly ------------------------- #

_PAGE_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1"/>
  <title>Climate Resiliency Tool — Portfolio Report</title>
  <style>
    :root {{
      --bg: #0f1419;
      --panel: #1a2028;
      --text: #e6e8eb;
      --muted: #8a94a3;
      --accent: #e85d6a;
      --accent-soft: rgba(232, 93, 106, 0.15);
      --border: rgba(255,255,255,0.08);
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0; padding: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg); color: var(--text); line-height: 1.55;
    }}
    header {{
      padding: 2rem 2rem 1rem;
      border-bottom: 1px solid var(--border);
      background: linear-gradient(180deg, #141a21 0%, #0f1419 100%);
    }}
    header h1 {{ margin: 0 0 0.25rem; font-size: 1.7rem; letter-spacing: -0.01em; }}
    header p {{ margin: 0; color: var(--muted); }}
    main {{ max-width: 1200px; margin: 0 auto; padding: 2rem; }}
    section {{ margin-bottom: 2.5rem; }}
    h2 {{ margin: 0 0 1rem; font-size: 1.2rem; color: var(--text); border-left: 3px solid var(--accent); padding-left: 0.75rem; }}
    h3 {{ margin: 1.5rem 0 0.5rem; font-size: 1rem; color: var(--muted); font-weight: 600; text-transform: uppercase; letter-spacing: 0.05em; }}
    .metrics-grid {{
      display: grid; gap: 1rem;
      grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
    }}
    .metric-card {{
      background: var(--panel); border: 1px solid var(--border);
      border-radius: 8px; padding: 1rem;
    }}
    .metric-label {{ color: var(--muted); font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.04em; }}
    .metric-value {{ font-size: 1.4rem; font-weight: 600; margin: 0.3rem 0 0.2rem; letter-spacing: -0.01em; }}
    .metric-sub {{ color: var(--muted); font-size: 0.8rem; }}
    iframe.map {{
      width: 100%; height: 520px; border: 1px solid var(--border); border-radius: 8px; background: #0a0d11;
    }}
    table.data-table {{
      width: 100%; border-collapse: collapse; font-size: 0.87rem;
      background: var(--panel); border: 1px solid var(--border); border-radius: 8px; overflow: hidden;
    }}
    table.data-table th {{
      text-align: left; padding: 0.65rem 0.8rem; background: #222a34;
      color: var(--muted); font-weight: 600; font-size: 0.75rem; text-transform: uppercase; letter-spacing: 0.04em;
      border-bottom: 1px solid var(--border);
    }}
    table.data-table td {{
      padding: 0.55rem 0.8rem; border-bottom: 1px solid var(--border);
    }}
    table.data-table tr:last-child td {{ border-bottom: none; }}
    table.data-table tr:hover {{ background: rgba(255,255,255,0.02); }}
    ul {{ padding-left: 1.25rem; }}
    ul li {{ margin: 0.25rem 0; }}
    code {{ background: rgba(255,255,255,0.07); padding: 0.1rem 0.35rem; border-radius: 3px; font-size: 0.85em; }}
    footer {{ padding: 1.5rem 2rem 2.5rem; color: var(--muted); font-size: 0.8rem; text-align: center; border-top: 1px solid var(--border); }}
    a {{ color: var(--accent); }}
  </style>
</head>
<body>
  <header>
    <h1>{title}</h1>
    <p>{subtitle} · Generated {generated_on}</p>
  </header>
  <main>
    <section>
      <h2>Portfolio metrics</h2>
      {metrics}
    </section>

    <section>
      <h2>Site map (hover for details)</h2>
      <iframe class="map" src="map.html" loading="lazy"></iframe>
    </section>

    <section>
      <h2>Top sites by expected annual loss</h2>
      {top_sites}
    </section>

    <section>
      <h2>Expected annual loss by peril × horizon</h2>
      {peril_horizon}
    </section>

    <section>
      <h2>Data sources &amp; method</h2>
      {sources}
    </section>
  </main>
  <footer>
    Built with <code>crt</code> — climate resiliency tool. Code: <a href="https://github.com/trippborstel-hub/climate-resiliency-tool">trippborstel-hub/climate-resiliency-tool</a>
  </footer>
</body>
</html>
"""


def generate_report(
    scored_csv: Path,
    output_dir: Path,
    title: str = "Climate Resiliency Tool — Portfolio Report",
    subtitle: str | None = None,
) -> Path:
    """Generate a static HTML report from a scored CSV. Writes index.html + map.html to output_dir."""
    df = pd.read_csv(scored_csv)
    output_dir.mkdir(parents=True, exist_ok=True)

    future_horizons = _detect_future_horizons(df)

    map_path = output_dir / "map.html"
    _build_map(df, map_path)

    if subtitle is None:
        companies = df["company"].dropna().unique() if "company" in df.columns else []
        subtitle = (f"{len(df)} sites across {len(companies)} "
                    f"{'company' if len(companies) == 1 else 'companies'}")

    html = _PAGE_TEMPLATE.format(
        title=title,
        subtitle=subtitle,
        generated_on=date.today().isoformat(),
        metrics=_metrics_block(df, future_horizons),
        top_sites=_top_sites_table(df, future_horizons),
        peril_horizon=_peril_horizon_table(df, future_horizons),
        sources=_sources_block(),
    )
    index_path = output_dir / "index.html"
    index_path.write_text(html)
    return index_path
