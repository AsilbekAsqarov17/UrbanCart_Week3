"""T3: timestamps and numbers."""
import datetime as dt
from decimal import Decimal

import pytest

from urbancart import parsing


@pytest.mark.parametrize("text", [
    "2026-12-06 01:30:00", "06.12.2026 01:30:00", "2026-12-05T20:30:00Z",
    "2026-12-06T01:30:00+05:00", "2026-12-05T17:30:00-03:00",
])
def test_every_format_gives_the_same_moment_in_tashkent(text):
    ts = parsing.parse_sold_at(text)
    assert ts == dt.datetime(2026, 12, 6, 1, 30, tzinfo=parsing.TZ)
    assert ts.utcoffset() == dt.timedelta(hours=5)
    assert parsing.business_date_of(ts) == dt.date(2026, 12, 5)


@pytest.mark.parametrize("text", [
    "", "yesterday", "2026-12-05", "2026-12-05 14:40", "2026-13-45 10:00:00", "2026-12-05 25:00:00",
    "05/12/2026 14:40:47", "2026-12-5 9:01:02", " 2026-12-05 14:40:47", "2026-12-05 14:40:47\n",
    "9999-12-31T23:59:59Z",
])
def test_bad_timestamps(text):
    with pytest.raises(ValueError):
        parsing.parse_sold_at(text)


def test_business_day_starts_at_four():
    assert parsing.business_date_of(parsing.parse_sold_at("2026-12-06 03:59:59")) == dt.date(2026, 12, 5)
    assert parsing.business_date_of(parsing.parse_sold_at("2026-12-06 04:00:00")) == dt.date(2026, 12, 6)
    # a UTC timestamp: 23:00 UTC is 04:00 in Tashkent
    assert parsing.business_date_of(dt.datetime(2026, 12, 5, 23, tzinfo=dt.timezone.utc)) == dt.date(2026, 12, 6)


@pytest.mark.parametrize("text", [
    "", "-", "abc", "+5", " 5", "5 ", "1 000", "1,000.5", ".5", "5.", "1e3", "NaN", "Infinity", "--2", "5\n", "٣",
])
def test_not_numbers(text):
    with pytest.raises(ValueError):
        parsing.parse_decimal(text)


def test_qty():
    assert parsing.parse_qty("-2", "pcs") == -2
    assert parsing.parse_qty("2.0", "pcs") == 2                 # a whole number, not a fraction
    assert parsing.parse_qty("0,848", "kg") == Decimal("0.848")
    for text, unit in [("0", "pcs"), ("0,000", "kg"), ("-0", "kg"), ("1.5", "pcs"), ("-1,5", "pcs")]:
        with pytest.raises(ValueError):
            parsing.parse_qty(text, unit)


def test_price():
    assert parsing.parse_price("12500,50") == Decimal("12500.50")
    for text in ("0", "-100", ""):
        with pytest.raises(ValueError):
            parsing.parse_price(text)


def test_discount():
    for text, want in [("", "0"), ("0", "0"), ("0%", "0"), ("0,15", "0.15"), ("12.5%", "0.125"), ("0.999", "0.999")]:
        assert parsing.parse_discount(text) == Decimal(want)
    for text in ("1", "1.5", "-0.1", "100%", "120%", "-5%", "%", "15 %", " ", "abc"):
        with pytest.raises(ValueError):
            parsing.parse_discount(text)
