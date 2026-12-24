"""T5-T7: loading, the mart, the quality gate and the report. Needs URBANCART_TEST_DSN."""
import datetime as dt
from decimal import Decimal
from pathlib import Path

import pytest
from conftest import DAY

from urbancart import parsing, report, warehouse
from urbancart.transform import Batch

OTHER_DAY = dt.date(2026, 12, 4)


def batch(store, *qtys, rejects=(), duplicates=0, day=DAY, name=None):
    """A batch with one receipt per qty; every unit costs 100.00."""
    rows = [{
        "receipt_id": f"{store}-{day}-{i}" + ("R" if qty < 0 else ""), "line_no": 1,
        "sold_at": dt.datetime.combine(day, dt.time(12), parsing.TZ), "sku": "SKU-2", "qty": Decimal(str(qty)),
        "unit_price": Decimal(100), "discount": Decimal(0), "amount": Decimal(str(qty)) * 100, "payment": "CARD",
    } for i, qty in enumerate(qtys)]
    return Batch(name or f"{store}.csv", rows, list(rejects), len(rows) + len(rejects) + duplicates, duplicates)


def table(conn, name, columns="*"):
    with conn.cursor() as cur:
        cur.execute(f"SELECT {columns} FROM urbancart.{name}")     # names from this file, not from data
        rows = cur.fetchall()
    conn.commit()
    return sorted(rows)


AUDIT = "business_date, store_id, file_name, rows_read, rows_loaded, rows_rejected, duplicates"


def test_rerun_with_other_batches_leaves_nothing_behind(conn):
    warehouse.load_sales(conn, OTHER_DAY, {"S01": batch("S01", 1, day=OTHER_DAY, rejects=[(9, "BAD_QTY")])})
    warehouse.load_sales(conn, DAY, {"S01": batch("S01", 1, 2, 3, rejects=[(5, "BAD_QTY")]), "S02": batch("S02", 1)})
    warehouse.load_sales(conn, DAY, {"S01": batch("S01", 7, duplicates=1, name="S01_v2.csv")})
    assert table(conn, "sales_lines", "business_date, store_id, qty") == [(OTHER_DAY, "S01", 1), (DAY, "S01", 7)]
    assert table(conn, "rejects") == [(OTHER_DAY, "S01", "S01.csv", 9, "BAD_QTY")]
    assert table(conn, "load_audit", AUDIT) == [
        (OTHER_DAY, "S01", "S01.csv", 2, 1, 1, 0), (DAY, "S01", "S01_v2.csv", 2, 1, 0, 1)]


def test_crash_halfway_keeps_the_previous_state(conn):
    warehouse.load_sales(conn, DAY, {"S01": batch("S01", 1, 2)})
    before = table(conn, "sales_lines"), table(conn, "load_audit")
    broken = batch("S02", 1)
    broken.file_name = None                                     # NOT NULL in load_audit, the LAST insert
    with pytest.raises(Exception, match="file_name"):
        warehouse.load_sales(conn, DAY, {"S01": batch("S01", 5), "S02": broken})
    assert (table(conn, "sales_lines"), table(conn, "load_audit")) == before    # and the connection still works


def test_summary(conn):
    warehouse.load_sales(conn, DAY, {
        "S01": batch("S01", 2, 0.5, -1), "S02": batch("S02"), "S03": batch("S03", -2), "S04": batch("S04", 1)})
    warehouse.build_daily_summary(conn, DAY)
    warehouse.load_sales(conn, DAY, {"S01": batch("S01", 2, 0.5, -1), "S02": batch("S02"), "S03": batch("S03", -2)})
    warehouse.build_daily_summary(conn, DAY)                    # S04 is gone from the day, so also from the mart
    assert table(conn, "daily_store_sales") == [
        (DAY, "S01", 2, Decimal("2.5"), 250, 100, 150),
        (DAY, "S02", 0, 0, 0, 0, 0),                            # sold nothing: a row with zeros
        (DAY, "S03", 0, 0, 0, 200, -200),
    ]


def test_quality_gate(conn):
    assert warehouse.check_quality(conn, DAY, 0.05) == ["NO_DATA"]
    bad = [(i, "BAD_QTY") for i in range(2, 7)]                 # 5 rejects
    warehouse.load_sales(conn, DAY, {
        "S09": batch("S09", *[1] * 94, rejects=bad),            # 5 / 99 > 5 %
        "S02": batch("S02", rejects=bad),                       # 100 %
        "S03": batch("S03", *[1] * 95, rejects=bad),            # 5 / 100: exactly 5 % is still fine
        "S04": batch("S04"),                                    # no rows at all: fine
    })
    assert warehouse.check_quality(conn, DAY, 0.05) == ["HIGH_REJECTS:S02", "HIGH_REJECTS:S09"]
    assert warehouse.check_quality(conn, DAY, 1.0) == []


def test_report(conn):
    warehouse.load_sales(conn, DAY, {
        "S03": batch("S03", 1, rejects=[(3, "WRONG_DATE"), (4, "BAD_QTY"), (5, "BAD_QTY")]),
        "S01": batch("S01", 0.5, duplicates=2)})
    warehouse.build_daily_summary(conn, DAY)
    files = {"S09": Path("x/S09_v2.csv"), "S03": Path("x/S03.csv"), "S01": Path("x/S01.csv")}
    result = report.build_report(conn, DAY, ["S03", "S02", "S01"], files)
    assert result == {
        "business_date": "2026-12-05",
        "expected_stores": ["S01", "S02", "S03"], "loaded_stores": ["S01", "S03"], "missing_stores": ["S02"],
        "ignored_files": ["S09_v2.csv"],
        "rows_loaded": 2, "rows_rejected": 3, "duplicates": 2,
        "rejects_by_reason": {"BAD_QTY": 2, "WRONG_DATE": 1},
        "net_amount": "150.00",
    }
    assert list(result["rejects_by_reason"]) == ["BAD_QTY", "WRONG_DATE"]


def test_report_of_a_day_without_sales(conn):
    warehouse.load_sales(conn, DAY, {"S01": batch("S01")})
    warehouse.build_daily_summary(conn, DAY)
    assert report.build_report(conn, DAY, ["S01"], {})["net_amount"] == "0.00"
