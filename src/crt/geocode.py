from __future__ import annotations

import time

import requests

CENSUS_REVERSE = "https://geocoding.geo.census.gov/geocoder/geographies/coordinates"
CENSUS_FORWARD = "https://geocoding.geo.census.gov/geocoder/locations/onelineaddress"

DEFAULT_TIMEOUT = 60
DEFAULT_RETRIES = 3


def _get_with_retries(url: str, params: dict, timeout: int, retries: int) -> dict:
    last_exc: Exception | None = None
    for attempt in range(retries):
        try:
            r = requests.get(url, params=params, timeout=timeout)
            r.raise_for_status()
            return r.json()
        except (requests.Timeout, requests.ConnectionError, requests.HTTPError) as e:
            last_exc = e
            if attempt < retries - 1:
                time.sleep(2**attempt)
    raise last_exc  # type: ignore[misc]


def lookup_tract_geoid(
    lat: float,
    lon: float,
    timeout: int = DEFAULT_TIMEOUT,
    retries: int = DEFAULT_RETRIES,
) -> str | None:
    """Return the 11-digit census tract GEOID for a point, or None if outside the US."""
    params = {
        "x": lon,
        "y": lat,
        "benchmark": "Public_AR_Current",
        "vintage": "Current_Current",
        "layers": "Census Tracts",
        "format": "json",
    }
    payload = _get_with_retries(CENSUS_REVERSE, params, timeout, retries)
    tracts = payload.get("result", {}).get("geographies", {}).get("Census Tracts", [])
    return tracts[0]["GEOID"] if tracts else None


def geocode_address(
    address: str,
    timeout: int = DEFAULT_TIMEOUT,
    retries: int = DEFAULT_RETRIES,
) -> tuple[float, float] | None:
    """Return (lat, lon) for a US address, or None if no match."""
    params = {
        "address": address,
        "benchmark": "Public_AR_Current",
        "format": "json",
    }
    payload = _get_with_retries(CENSUS_FORWARD, params, timeout, retries)
    matches = payload.get("result", {}).get("addressMatches", [])
    if not matches:
        return None
    coords = matches[0]["coordinates"]
    return (coords["y"], coords["x"])
