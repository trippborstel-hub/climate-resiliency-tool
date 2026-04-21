from pathlib import Path

import pytest

from crt.sites import Site, load_sites_csv
from crt.taxonomy import PERIL_TO_NRI_SCORE

SAMPLE = Path(__file__).resolve().parents[1] / "data" / "samples" / "sites_example.csv"


def test_load_sample_sites() -> None:
    sites = load_sites_csv(SAMPLE)
    assert len(sites) >= 5
    with_coords = [s for s in sites if s.lat is not None]
    with_address = [s for s in sites if s.address]
    assert with_coords, "expected some coord-based rows"
    assert with_address, "expected some address-only rows"


def test_taxonomy_has_core_perils() -> None:
    for peril in ("flood_inland", "flood_coastal", "wildfire", "heat_extreme", "drought"):
        assert peril in PERIL_TO_NRI_SCORE


def test_site_rejects_empty_location() -> None:
    with pytest.raises(ValueError):
        Site(site_id="X")
