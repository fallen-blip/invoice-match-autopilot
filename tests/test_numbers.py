from decimal import Decimal

import pytest

from apmatch.numbers import decimal_mark, parse
from apmatch.render import fmt


@pytest.mark.parametrize("text, mark, value", [
    ("1,234.50", ".", "1234.50"), ("1,23,456.50", ".", "123456.50"), ("1234.50", ".", "1234.50"),
    ("1.234,50", ",", "1234.50"), ("1.300", ",", "1300"), ("1,300 EA", ".", "1300"), ("75M", ".", "75"),
    ("60.097.30", ",", "60097.30"),  # OCR turned the decimal comma into a dot
    ("INR 12.5", ".", "12.5"),
])
def test_parse(text, mark, value):
    assert parse(text, mark) == Decimal(value)


def test_not_a_number():
    assert parse("n/a") is None


def test_page_votes_on_the_decimal_mark():
    assert decimal_mark("18,59 | 7.436,00\n38,89 | 60.097.30") == ","
    assert decimal_mark("12.10 | 1,210.00\nTotal 1,210.00") == "."


@pytest.mark.parametrize("style, mark", [("western", "."), ("indian", "."), ("plain", "."), ("european", ",")])
def test_every_printed_style_reads_back(style, mark):
    for v in ("0.95", "12.00", "999.99", "1234.56", "123456.78", "12345678.90"):
        assert parse(fmt(Decimal(v), style), mark) == Decimal(v)
