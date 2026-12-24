"""T3: parse the POS values. Every function raises ValueError for a value it can't accept."""
from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Tashkent")
DAY_STARTS_AT = dt.timedelta(hours=4)       # a business day runs from 04:00 to 03:59:59

# Optional minus, digits, optionally ONE separator (. or ,) followed by digits. Nothing else.
# [0-9] and not \d, because \d also matches digits of other alphabets.
NUMBER = re.compile(r"-?[0-9]+(?:[.,][0-9]+)?")

# The exact shape of each allowed sold_at -> its strptime format. The shape is checked first because
# strptime alone is too forgiving (it accepts "2026-12-5 9:1:2").
_CLOCK = "[0-9]{2}:[0-9]{2}:[0-9]{2}"
SOLD_AT_FORMATS = [
    (re.compile(f"[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}} {_CLOCK}"), "%Y-%m-%d %H:%M:%S"),
    (re.compile(f"[0-9]{{2}}[.][0-9]{{2}}[.][0-9]{{4}} {_CLOCK}"), "%d.%m.%Y %H:%M:%S"),
    (re.compile(f"[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}}T{_CLOCK}(?:Z|[+-][0-9]{{2}}:?[0-9]{{2}})"),
     "%Y-%m-%dT%H:%M:%S%z"),
]


def parse_sold_at(text: str) -> dt.datetime:
    """'2026-12-05 14:40:47', '05.12.2026 14:40:47' (Tashkent), '2026-12-05T09:40:47Z',
    '2026-12-05T14:40:47+05:00'  ->  timezone-aware datetime in Asia/Tashkent."""
    for shape, fmt in SOLD_AT_FORMATS:
        if shape.fullmatch(text):
            ts = dt.datetime.strptime(text, fmt)    # ValueError for impossible dates: 2026-13-45
            if ts.tzinfo is None:                   # no offset in the text: Tashkent local time
                ts = ts.replace(tzinfo=TZ)
            try:
                return ts.astimezone(TZ)
            except OverflowError as e:              # 9999-12-31T23:59:59Z is past Python's last date
                raise ValueError(f"timestamp out of range: {text!r}") from e
    raise ValueError(f"not a sold_at timestamp: {text!r}")


def business_date_of(ts: dt.datetime) -> dt.date:
    """The business day of a timestamp: it runs from 04:00 to 03:59:59 next day, Tashkent time."""
    return (ts.astimezone(TZ) - DAY_STARTS_AT).date()


def parse_decimal(text: str) -> Decimal:
    """'12500' -> 12500, '0,848' -> 0.848, '-2' -> -2. Anything else -> ValueError."""
    if not NUMBER.fullmatch(text):
        raise ValueError(f"not a number: {text!r}")
    return Decimal(text.replace(",", "."))


def parse_qty(text: str, unit: str) -> Decimal:
    """Not 0; a whole number when unit == 'pcs'. Negative = refund."""
    qty = parse_decimal(text)
    if qty == 0:
        raise ValueError("qty is 0")
    if unit == "pcs" and qty != qty.to_integral_value():
        raise ValueError(f"a fraction of a piece: {text!r}")
    return qty


def parse_price(text: str) -> Decimal:
    """Greater than 0."""
    price = parse_decimal(text)
    if price <= 0:
        raise ValueError(f"price must be > 0: {text!r}")
    return price


def parse_discount(text: str) -> Decimal:
    """'' -> 0, '0.15' / '0,15' / '15%' -> 0.15. Must be >= 0 and < 1."""
    if text == "":
        return Decimal(0)
    if text.endswith("%"):
        discount = parse_decimal(text[:-1]) / 100
    else:
        discount = parse_decimal(text)
    if not 0 <= discount < 1:
        raise ValueError(f"discount must be in [0, 1): {text!r}")
    return discount
