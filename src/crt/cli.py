from __future__ import annotations

from pathlib import Path

import typer

import subprocess
import sys

from .fema_nri import download_nri_tracts
from .projections import precompute_global_indicators, precomputed_indicators_path, project_sites
from .report import generate_report
from .score import add_forward_eal, company_rollup, score_sites
from .sites import load_sites_csv

app = typer.Typer(help="Climate resiliency tool")


@app.command("ingest-nri")
def ingest_nri(force: bool = typer.Option(False, help="Re-download even if cached")) -> None:
    """Download the FEMA National Risk Index tract CSV into the local cache."""
    path = download_nri_tracts(force=force)
    typer.echo(f"NRI cached at: {path}")


@app.command("score")
def score(
    sites_csv: Path = typer.Argument(..., exists=True, readable=True),
    output: Path = typer.Option(Path("scored.csv"), "--output", "-o"),
    rollup: Path | None = typer.Option(None, "--rollup", help="Optional company rollup CSV"),
    projections: bool = typer.Option(
        False,
        "--projections",
        help=(
            "Add NEX-GDDP-CMIP6 projections: baseline + 2050 (SSP2-4.5 & SSP5-8.5) "
            "heat + precip indicators, 3-model ensemble. First run downloads ~15 GB."
        ),
    ),
) -> None:
    """Score sites from a CSV against FEMA NRI, optionally with forward climate projections."""
    sites = load_sites_csv(sites_csv)
    typer.echo(f"Loaded {len(sites)} sites")
    df = score_sites(sites)
    if projections:
        typer.echo("Computing NEX-GDDP projections (this downloads ~2.5 GB on first run)...")
        df = project_sites(df)
        df = add_forward_eal(df)
    df.to_csv(output, index=False)
    typer.echo(f"Wrote {len(df)} site rows → {output}")
    if rollup is not None:
        roll = company_rollup(df)
        roll.to_csv(rollup, index=False)
        typer.echo(f"Wrote {len(roll)} company rows → {rollup}")


@app.command("report")
def report(
    scored_csv: Path = typer.Argument(..., exists=True, readable=True),
    output_dir: Path = typer.Option(Path("docs"), "--output-dir", "-o"),
    title: str = typer.Option("Climate Resiliency Tool — Portfolio Report", "--title"),
) -> None:
    """Generate a static HTML report (index.html + map.html) from a scored CSV.
    Designed for GitHub Pages hosting — point Pages at the output directory."""
    path = generate_report(scored_csv, output_dir, title=title)
    typer.echo(f"Report written to: {path}")


@app.command("precompute-nex")
def precompute_nex() -> None:
    """Aggregate all cached NEX-GDDP daily files into a single Zarr of per-grid-cell indicators.
    After running, `crt score --projections` uses the Zarr (seconds) instead of re-opening 90 daily files."""
    path = precompute_global_indicators()
    typer.echo(f"Pre-aggregated indicators written to: {path}")


@app.command("dashboard")
def dashboard(
    port: int = typer.Option(8501, "--port", "-p"),
) -> None:
    """Launch the Streamlit dashboard."""
    from . import app as crt_app
    app_file = Path(crt_app.__file__)

    creds = Path.home() / ".streamlit" / "credentials.toml"
    if not creds.exists():
        creds.parent.mkdir(parents=True, exist_ok=True)
        creds.write_text('[general]\nemail = ""\n')

    subprocess.run(
        [
            sys.executable, "-m", "streamlit", "run", str(app_file),
            "--server.port", str(port),
            "--server.headless", "true",
            "--browser.gatherUsageStats", "false",
        ],
        check=False,
    )


if __name__ == "__main__":
    app()
