from __future__ import annotations

from pathlib import Path

from platformdirs import user_cache_dir

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
SAMPLES_DIR = DATA_DIR / "samples"
CACHE_DIR = Path(user_cache_dir("crt"))


def ensure_dirs() -> None:
    for d in (DATA_DIR, RAW_DIR, CACHE_DIR):
        d.mkdir(parents=True, exist_ok=True)
