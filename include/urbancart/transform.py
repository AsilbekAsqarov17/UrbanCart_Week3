"""T4: read one POS file into valid rows and rejects."""
from __future__ import annotations

import csv
import datetime as dt
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from . import parsing


@dataclass
class Batch:
    """The result of reading one POS file (given: don't change it)."""
    file_name: str
    rows: list[dict] = field(default_factory=list)       # valid, de-duplicated lines
    rejects: list[tuple[int, str]] = field(default_factory=list)   # (line_number, reason)
    rows_read: int = 0
    duplicates: int = 0


def load_catalog(landing_dir) -> dict[str, str]:
    """sku -> unit ('pcs' or 'kg'). Given."""
    with open(Path(landing_dir) / "catalog" / "products.csv", newline="", encoding="utf-8") as f:
        return {r["sku"].strip().upper(): r["unit"].strip() for r in csv.DictReader(f)}


def _parse_row(raw: dict, business_date: dt.date, catalog: dict[str, str]) -> tuple[dict | None, str | None]:
    """(row, None) for a valid line, (None, reason) for a reject.
    The checks are in the order of DATASET.md §2, so the first problem gives the reason."""
    try:
        sold_at = parsing.parse_sold_at(raw["sold_at"])
    except ValueError:
        return None, "BAD_TIMESTAMP"

    try:
        in_this_day = parsing.business_date_of(sold_at) == business_date
    except OverflowError:                       # "0001-01-01 00:00:00": there is no day before it
        in_this_day = False
    if not in_this_day:
        return None, "WRONG_DATE"

    sku = "".join(raw["sku"].split()).upper()   # " sku-10035 " -> "SKU-10035"
    if sku not in catalog:
        return None, "UNKNOWN_SKU"

    try:
        qty = parsing.parse_qty(raw["qty"], catalog[sku])
    except ValueError:
        return None, "BAD_QTY"

    try:
        unit_price = parsing.parse_price(raw["unit_price"])
    except ValueError:
        return None, "BAD_PRICE"

    try:
        discount = parsing.parse_discount(raw["discount"])
    except ValueError:
        return None, "BAD_DISCOUNT"

    amount = (qty * unit_price * (1 - discount)).quantize(Decimal("0.01"), ROUND_HALF_UP)
    return {
        "receipt_id": raw["receipt_id"],
        "line_no": int(raw["line_no"]),
        "sold_at": sold_at,
        "sku": sku,
        "qty": qty,
        "unit_price": unit_price,
        "discount": discount,
        "amount": amount,
        "payment": raw["payment"].upper(),
    }, None


def read_sales_file(path, business_date: dt.date, catalog: dict[str, str]) -> Batch:
    """T4. Read one POS file: valid de-duplicated rows, rejects with line numbers (DATASET.md §2)."""
    path = Path(path)
    batch = Batch(file_name=path.name)
    seen: set[tuple[str, int]] = set()          # (receipt_id, line_no) of the valid rows so far

    with open(path, newline="", encoding="utf-8-sig") as f:     # -sig: also fine if there is a BOM
        delimiter = ";" if ";" in f.readline() else ","
        f.seek(0)
        # DictReader reads by column NAME. restval: a line that was cut off gets "" for what is missing.
        reader = csv.DictReader(f, delimiter=delimiter, restval="")
        for raw in reader:
            batch.rows_read += 1
            row, reason = _parse_row(raw, business_date, catalog)
            if row is None:
                batch.rejects.append((reader.line_num, reason))     # line_num: the header is line 1
                continue
            key = (row["receipt_id"], row["line_no"])
            if key in seen:
                batch.duplicates += 1
                continue
            seen.add(key)
            batch.rows.append(row)
    return batch
