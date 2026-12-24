"""T4: reading one POS file."""
from decimal import Decimal

from conftest import CATALOG, DAY, HEADER

from urbancart import transform

OK = "2026-12-05 10:00:00"


def read(put, *lines, header=HEADER):
    return transform.read_sales_file(put("S01.csv", "\n".join([header, *lines]) + "\n"), DAY, CATALOG)


def test_first_reason_wins_and_line_numbers_count_the_header(put):
    batch = read(
        put,
        "R1,1,yesterday,NOPE,0,0,9,CARD",
        "R1,2,2026-12-04 10:00:00,NOPE,0,0,9,CARD",
        f"R1,3,{OK},NOPE,0,0,9,CARD",
        f"R1,4,{OK},SKU-1,1.5,0,9,CARD",
        f"R1,5,{OK},SKU-1,1,0,9,CARD",
        f"R1,6,{OK},SKU-1,1,100,9,CARD",
        f"R1,7,{OK},SKU-1,1,100,,CARD",
        "R1,8,0001-01-01 00:00:00,SKU-1,1,100,,CARD",
    )
    assert batch.rejects == [
        (2, "BAD_TIMESTAMP"), (3, "WRONG_DATE"), (4, "UNKNOWN_SKU"), (5, "BAD_QTY"),
        (6, "BAD_PRICE"), (7, "BAD_DISCOUNT"), (9, "WRONG_DATE"),
    ]
    assert (batch.rows_read, len(batch.rows), batch.duplicates) == (8, 1, 0)


def test_duplicates_are_counted_among_valid_rows_only(put):
    batch = read(
        put,
        f"R1,1,{OK},SKU-1,0,100,,CARD",         # rejected, so it is not "the first occurrence"
        f"R1,1,{OK},SKU-1,2,100,,CARD",         # this one is kept
        f"R1,1,{OK},SKU-1,3,100,,CARD",         # duplicate
        f"R1,1,{OK},SKU-1,x,100,,CARD",         # a reject, not a duplicate
        f"R2,1,{OK},SKU-1,4,100,,CARD",         # another receipt
    )
    assert [row["qty"] for row in batch.rows] == [2, 4]
    assert batch.duplicates == 1
    assert batch.rejects == [(2, "BAD_QTY"), (5, "BAD_QTY")]
    assert batch.rows_read == len(batch.rows) + len(batch.rejects) + batch.duplicates


def test_columns_are_found_by_name(put):
    batch = read(
        put,
        "2026-12-05T10:00:00+05:00,R1,1,C04, sku - 2 ,-0.333,99.99,15%,uzcard",
        header="sold_at,receipt_id,line_no,cashier_id,sku,qty,unit_price,discount,payment",
    )
    row = batch.rows[0]
    assert list(row) == [
        "receipt_id", "line_no", "sold_at", "sku", "qty", "unit_price", "discount", "amount", "payment"]
    assert (row["receipt_id"], row["line_no"], row["sku"], row["payment"]) == ("R1", 1, "SKU-2", "UZCARD")
    assert row["amount"] == Decimal("-28.30")   # -0.333 * 99.99 * 0.85 = -28.30216...


def test_amount_is_rounded_half_up(put):
    batch = read(put, f"R1,1,{OK},SKU-2,0.5,0.25,,CARD", f"R1R,1,{OK},SKU-2,-0.5,0.25,,CARD")
    assert [str(row["amount"]) for row in batch.rows] == ["0.13", "-0.13"]      # half-even would give 0.12


def test_eu_file(put):
    batch = read(put, "R1;1;06.12.2026 03:59:59;SKU-2;0,848;12500,5;0,1;Cash", header=HEADER.replace(",", ";"))
    assert batch.rows[0]["amount"] == Decimal("9540.38")
    assert batch.rejects == []


def test_header_only_blank_and_cut_off_lines(put):
    assert read(put) == transform.Batch(file_name="S01.csv")
    batch = read(put, "", f"R1,1,{OK},SKU-1,1,100,,CARD", "R1,2,2026-12-0")
    assert batch.rows_read == 2                             # the blank line is not a data row ...
    assert batch.rejects == [(4, "BAD_TIMESTAMP")]          # ... but it does count as a line of the file
