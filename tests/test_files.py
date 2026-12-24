"""T1-T2: which files count, which stores are expected, are we ready?"""
import datetime as dt

from conftest import DAY

from urbancart import files


def names(landing):
    return {store: path.name for store, path in files.list_sales_files(landing, DAY).items()}


def test_highest_version_wins_as_a_number(landing, put):
    for name in ("S03.csv", "S03_v2.csv", "S03_v9.csv", "S03_v10.csv"):
        put(name)
    assert names(landing) == {"S03": "S03_v10.csv"}


def test_empty_new_version_does_not_hide_the_good_old_one(landing, put):
    put("S03.csv")
    put("S03_v2.csv", "")
    assert names(landing) == {"S03": "S03.csv"}


def test_names_are_case_insensitive(landing, put):
    put("s05.csv")
    put("s02_V2.CSV")
    assert names(landing) == {"S02": "s02_V2.CSV", "S05": "s05.csv"}


def test_other_files_are_ignored(landing, put):
    for name in ("S04.csv.part", ".DS_Store", "README.txt", "S01.csv.bak", "S01_final.csv", "S01 (1).csv", "notes.csv"):
        put(name, "x")
    put("S02.csv", "")
    (landing / "sales" / DAY.isoformat() / "S03.csv").mkdir()
    assert names(landing) == {}


def test_missing_day_folder(landing):
    assert files.list_sales_files(landing, dt.date(2030, 1, 1)) == {}


def test_expected_stores_first_and_last_day(landing):
    # S01 opens today, S02 closes tomorrow, S05 is closed from today, S06 opens tomorrow
    assert files.expected_stores(landing, DAY) == ["S01", "S02", "S03", "S04"]


def test_sales_ready_counts_only_expected_stores(landing, put):
    for name in ("S01.csv", "S02.csv", "S05.csv", "S06.csv"):
        put(name)
    assert files.sales_ready(landing, DAY, 0.5) is True         # exactly the share is enough
    assert files.sales_ready(landing, DAY, 0.51) is False       # S05 and S06 don't help


def test_sales_ready_when_no_store_is_expected(landing):
    assert files.sales_ready(landing, dt.date(2020, 1, 1), 1.0) is True
