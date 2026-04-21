#!/usr/bin/env python3
"""Generate a synthetic US site portfolio mimicking a major food manufacturer.

Usage:
    python scripts/generate_mondelez.py -n 300 -o data/samples/synthetic_mondelez.csv
"""
from __future__ import annotations

import argparse
import csv
import math
import random
from pathlib import Path

# (city_label, lat, lon, weight) — weights roughly reflect food-industry concentration
HUBS: list[tuple[str, float, float, int]] = [
    ("Deerfield, IL", 42.171, -87.845, 10),         # Mondelez HQ area
    ("Chicago, IL", 41.881, -87.632, 8),
    ("East Hanover, NJ", 40.822, -74.372, 6),       # Real Mondelez R&D
    ("Richmond, VA", 37.541, -77.436, 5),
    ("Winchester, VA", 39.185, -78.163, 3),
    ("Fair Lawn, NJ", 40.940, -74.116, 3),
    ("Naperville, IL", 41.785, -88.147, 4),
    ("Portland, OR", 45.515, -122.679, 3),
    ("Memphis, TN", 35.149, -90.049, 5),
    ("Atlanta, GA", 33.749, -84.388, 6),
    ("Dallas, TX", 32.776, -96.797, 6),
    ("Houston, TX", 29.760, -95.370, 5),
    ("Los Angeles, CA", 34.053, -118.244, 7),
    ("Phoenix, AZ", 33.449, -112.074, 4),
    ("Denver, CO", 39.743, -104.987, 3),
    ("Minneapolis, MN", 44.977, -93.265, 5),
    ("St. Louis, MO", 38.627, -90.198, 4),
    ("Cincinnati, OH", 39.103, -84.512, 4),
    ("Cleveland, OH", 41.497, -81.695, 4),
    ("Columbus, OH", 39.961, -82.999, 3),
    ("Louisville, KY", 38.253, -85.760, 3),
    ("Nashville, TN", 36.162, -86.781, 4),
    ("Birmingham, AL", 33.521, -86.802, 3),
    ("Jacksonville, FL", 30.332, -81.656, 3),
    ("Miami, FL", 25.762, -80.192, 4),
    ("Tampa, FL", 27.951, -82.457, 3),
    ("Charlotte, NC", 35.227, -80.843, 4),
    ("Philadelphia, PA", 39.953, -75.165, 5),
    ("Pittsburgh, PA", 40.440, -79.996, 3),
    ("Boston, MA", 42.360, -71.059, 3),
    ("Buffalo, NY", 42.886, -78.879, 3),
    ("Detroit, MI", 42.331, -83.046, 5),
    ("Grand Rapids, MI", 42.963, -85.668, 3),
    ("Milwaukee, WI", 43.039, -87.906, 4),
    ("Kansas City, MO", 39.100, -94.579, 5),
    ("Omaha, NE", 41.257, -95.934, 3),
    ("Des Moines, IA", 41.591, -93.604, 3),
    ("Oklahoma City, OK", 35.467, -97.516, 2),
    ("San Antonio, TX", 29.424, -98.494, 3),
    ("Salt Lake City, UT", 40.761, -111.891, 3),
    ("Sacramento, CA", 38.582, -121.494, 3),
    ("Fresno, CA", 36.748, -119.772, 3),
    ("Salinas, CA", 36.678, -121.656, 2),            # Ag/food hub
    ("San Francisco, CA", 37.775, -122.419, 3),
    ("Seattle, WA", 47.606, -122.332, 3),
    ("Las Vegas, NV", 36.170, -115.140, 3),
    ("Henderson, NV", 36.034, -114.982, 2),
    ("Baltimore, MD", 39.291, -76.613, 3),
    ("New Orleans, LA", 29.951, -90.072, 3),
    ("Orlando, FL", 28.538, -81.379, 3),
]

# (asset_type, share, (low_value_usd, high_value_usd), code)
ASSETS: list[tuple[str, float, tuple[int, int], str]] = [
    ("manufacturing",         0.18, (50_000_000, 500_000_000), "MFG"),
    ("distribution_warehouse", 0.55, (3_000_000,  60_000_000), "DC"),
    ("office",                0.15, (10_000_000, 100_000_000), "OFF"),
    ("bakery",                0.08, (20_000_000, 150_000_000), "BAK"),
    ("r_and_d",               0.03, (50_000_000, 200_000_000), "RND"),
    ("cold_storage",          0.01, (15_000_000,  80_000_000), "CLD"),
]


def lognormal_between(lo: float, hi: float, rng: random.Random) -> float:
    mu = (math.log(lo) + math.log(hi)) / 2
    sigma = (math.log(hi) - math.log(lo)) / 4
    v = math.exp(rng.gauss(mu, sigma))
    return max(lo, min(hi, v))


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("-n", "--count", type=int, default=300)
    p.add_argument("-o", "--output", type=Path, default=Path("data/samples/synthetic_mondelez.csv"))
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--company", default="Mondelez International (synthetic)")
    args = p.parse_args()

    rng = random.Random(args.seed)
    args.output.parent.mkdir(parents=True, exist_ok=True)

    hub_weights = [h[3] for h in HUBS]
    asset_shares = [a[1] for a in ASSETS]
    type_counters: dict[str, int] = {a[3]: 0 for a in ASSETS}

    with args.output.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["site_id", "name", "company", "address", "lat", "lon",
                    "asset_type", "replacement_value_usd"])

        # Anchor sites: HQ and R&D at real Mondelez locations
        w.writerow(["MDLZ-HQ-0001", "Mondelez HQ", args.company, "",
                    42.171, -87.845, "office", 250_000_000])
        w.writerow(["MDLZ-RND-0001", "Mondelez Global Technical Center", args.company, "",
                    40.822, -74.372, "r_and_d", 180_000_000])

        for _ in range(args.count - 2):
            hub = rng.choices(HUBS, weights=hub_weights, k=1)[0]
            _, h_lat, h_lon, _ = hub
            lat = h_lat + rng.gauss(0, 0.15)
            lon = h_lon + rng.gauss(0, 0.20)

            asset = rng.choices(ASSETS, weights=asset_shares, k=1)[0]
            atype, _, (lo, hi), code = asset
            value = int(lognormal_between(lo, hi, rng))

            type_counters[code] += 1
            site_id = f"MDLZ-{code}-{type_counters[code]:04d}"
            name = f"{hub[0].split(',')[0]} {atype.replace('_',' ').title()}"
            w.writerow([site_id, name, args.company, "", round(lat, 4), round(lon, 4),
                        atype, value])

    print(f"wrote {args.count} sites → {args.output}")


if __name__ == "__main__":
    main()
