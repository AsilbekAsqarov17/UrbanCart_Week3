"""Fixtures shared by the tests: a small landing zone and an empty warehouse."""
import datetime as dt
import os

import pytest

DAY = dt.date(2026, 12, 5)
HEADER = "receipt_id,line_no,sold_at,sku,qty,unit_price,discount,payment"
CATALOG = {"SKU-1": "pcs", "SKU-2": "kg"}


@pytest.fixture
def landing(tmp_path):
    """stores.csv with S01-S04 open, S05 closed on 5 December and S06 opening on 6 December."""
    (tmp_path / "stores.csv").write_text(
        "store_id,name,city,opened_on,closed_on\n"
        "S03,C,Tashkent,2025-01-01,\n"
        "S01,A,Tashkent,2026-12-05,\n"
        "S02,B,Tashkent,2025-01-01,2026-12-06\n"
        "S04,D,Tashkent,2025-01-01,\n"
        "S05,E,Tashkent,2025-01-01,2026-12-05\n"
        "S06,F,Tashkent,2026-12-06,\n",
        encoding="utf-8",
    )
    (tmp_path / "catalog").mkdir()
    (tmp_path / "catalog" / "products.csv").write_text(
        "sku,name,category,unit,price,active\nSKU-1,Bread,Bakery,pcs,1000,true\nSKU-2,Rice,Grocery,kg,2000,false\n",
        encoding="utf-8",
    )
    (tmp_path / "sales" / DAY.isoformat()).mkdir(parents=True)
    return tmp_path


@pytest.fixture
def put(landing):
    """put("S03_v2.csv", "text") writes a file into the folder of DAY."""
    def _put(name, text=HEADER + "\n"):
        path = landing / "sales" / DAY.isoformat() / name
        path.write_text(text, encoding="utf-8")
        return path
    return _put


@pytest.fixture(params=["psycopg2", "psycopg"])
def conn(request):
    """An empty warehouse. Runs each test with both drivers, because PostgresHook in Airflow 3.4 returns
    psycopg 3 when it is installed. It WIPES the `urbancart` schema of the database in URBANCART_TEST_DSN."""
    dsn = os.environ.get("URBANCART_TEST_DSN")
    if not dsn:
        pytest.skip("set URBANCART_TEST_DSN to run the database tests")
    driver = pytest.importorskip(request.param)
    from urbancart import warehouse

    connection = driver.connect(dsn)
    with connection.cursor() as cur:
        cur.execute("DROP SCHEMA IF EXISTS urbancart CASCADE")
    connection.commit()
    warehouse.create_tables(connection)
    yield connection
    connection.close()
