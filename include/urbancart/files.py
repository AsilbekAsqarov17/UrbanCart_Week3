"""T1-T2: find the POS files of a business day and decide whether enough stores have arrived."""
from __future__ import annotations

import csv
import datetime as dt
import re
from pathlib import Path

# <store_id>.csv or <store_id>_v<N>.csv in any letter case: S03.csv, S03_v2.csv, s05.csv.
# The whole name must match, so S04.csv.part, README.txt and .DS_Store are ignored.
FILE_NAME = re.compile(r"(?P<store>[A-Z]+[0-9]+)(?:_v(?P<version>[0-9]+))?\.csv", re.IGNORECASE)


def list_sales_files(landing_dir, business_date: dt.date) -> dict[str, Path]:
    """T1. {store_id: path} of the files that count for this business day (DATASET.md §2)."""
    folder = Path(landing_dir) / "sales" / business_date.isoformat()
    if not folder.is_dir():
        return {}

    best: dict[str, tuple[int, Path]] = {}          # store_id -> (version, path)
    for path in sorted(folder.iterdir()):           # sorted: the same result on every machine
        match = FILE_NAME.fullmatch(path.name)
        if not match or not path.is_file():
            continue
        if path.stat().st_size == 0:                # a failed upload: an older good version still counts
            continue
        store_id = match["store"].upper()
        version = int(match["version"] or 1)        # as a number: v10 beats v9
        if store_id not in best or version > best[store_id][0]:
            best[store_id] = (version, path)
    return {store_id: path for store_id, (_, path) in sorted(best.items())}


def _is_open(store: dict[str, str], business_date: dt.date) -> bool:
    """opened_on is the first open day; closed_on (may be empty) is the first CLOSED day."""
    opened_on = dt.date.fromisoformat(store["opened_on"].strip())
    closed_on = (store["closed_on"] or "").strip()
    return opened_on <= business_date and (
        not closed_on or business_date < dt.date.fromisoformat(closed_on)
    )


def expected_stores(landing_dir, business_date: dt.date) -> list[str]:
    """T2. Sorted ids of the stores that are open on this business day (landing/stores.csv)."""
    with open(Path(landing_dir) / "stores.csv", newline="", encoding="utf-8") as f:
        return sorted(
            store["store_id"].strip().upper()
            for store in csv.DictReader(f)
            if _is_open(store, business_date)
        )


def sales_ready(landing_dir, business_date: dt.date, min_share: float) -> bool:
    """T2. True when files from at least `min_share` of the expected stores have arrived."""
    expected = set(expected_stores(landing_dir, business_date))
    if not expected:
        return True
    arrived = expected & set(list_sales_files(landing_dir, business_date))
    # Divide, don't multiply: 0.07 * 100 is 7.000000000000001 in floating point, but 7 / 100 == 0.07.
    return len(arrived) / len(expected) >= min_share
