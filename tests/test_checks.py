"""The model may point at the wrong row or skip one. These tests do that and expect it to be caught."""

from decimal import Decimal

import pytest

from apmatch.checks import check, ids_on, read_row
from apmatch.extract import EXAMPLE_JSON, EXAMPLE_PAGE, Reading, parse
from apmatch.llm import Reply
from apmatch.page import Page

TEXT = """Star Tools | INVOICE
Bill No: | ST/26/0042
Order no: | 4511000009
# | Description | Qty | Rate | Amount
1 | Hand drill 500W | 20 EA | 1,250.00 | 25,000.00
Item HD-5001
2 | Drill bit 13 mm | 15 EA | 50.40 | 756.00
Net | 25,756.00
GST 18% | 4,636.08
Total | 30,392.08"""


def reading(**changes) -> Reading:
    right = {"invoice_no": "ST/26/0042", "po_no": "4511000009", "items": [5, 7], "totals": [8, 9, 10]}
    return Reading(**right | changes)


def test_a_right_reading_passes():
    c = check(reading(), Page(TEXT, False))
    assert c.ok and not c.repairs
    assert [(ln.code, ln.text, ln.qty, ln.unit) for ln in c.lines] == [("HD5001", "Hand drill 500W", 20, "EA"),
                                                                     ("", "Drill bit 13 mm", 15, "EA")]


def test_the_example_in_the_prompt_is_right():
    e = EXAMPLE_JSON
    c = check(Reading(e["invoice_no"], e["po_no"], e["items"], e["totals"]), Page(EXAMPLE_PAGE, False))
    assert (c.invoice_no, c.po_no) == ("ST/26/0042", "4511000009")
    assert c.ok and len(c.lines) == 3 and c.total == Decimal("1505857.00")


@pytest.mark.parametrize("row", [
    "1 | HD-2147 | Hex bolt M8x40 | 1.400 | EA | 18,59 | 26.026,00",
    "26.026,00 | 18,59 | 1.400 | EA | Hex bolt M8x40 | HD-2147",
    "HD-2147 | 1.400 EA | Hex bolt M8x40 | 18,59 | 26.026,00",
    "3 | HD-2147 | Hex bolt M8x40 | 7328 | 1.400EA | 18,59 | 26.026,00",
])
def test_any_column_order(row):
    ln, sound = read_row(row, "", ",")
    assert sound and (ln.qty, str(ln.price), str(ln.amount)) == (1400, "18.59", "26026.00")
    assert (ln.code, ln.text, ln.unit) == ("HD2147", "Hex bolt M8x40", "EA")


@pytest.mark.parametrize("items", [[4, 5, 7], [5, 6, 7, 8], [5, 7, 99], [5, 5, 7]])
def test_rows_that_are_no_lines_do_no_harm(items):
    c = check(reading(items=items), Page(TEXT, False))
    assert c.ok and len(c.lines) == 2


@pytest.mark.parametrize("items", [[5], [6, 7]])
def test_a_skipped_line_breaks_the_sum(items):
    assert check(reading(items=items), Page(TEXT, False)).sums_wrong


def test_nothing_found():
    assert check(reading(items=[1]), Page(TEXT, False)).misread == ["no billed line found"]


def test_mixed_up_totals_break_the_sum():
    assert check(reading(totals=[8, 10, 9]), Page(TEXT, False)).sums_wrong


@pytest.mark.parametrize("changes", [{"invoice_no": v} for v in ("ST/26/0043", "Star Tools", "4511000009", "INVOICE")] +
                         [{"po_no": "4511000008"}])
def test_invented_or_confused_numbers(changes):
    assert check(reading(**changes), Page(TEXT, False)).misread


@pytest.mark.parametrize("row, number", [
    ("Bill to | Inv.No: | 84151558", {"84151558"}), ("InvoiceNo.:SI2625371", {"SI2625371"}), ("TAX INVOICE", set()),
    ("15, Industrial Estate, Pune 411019", set()), ("Date: | 19.09.2026 | Marigold", set()),
    ("Delivery note: | DN519964", set()), ("GSTIN 27KXSHF7684E1Z4", set()), ("Your PO: | 4593000001", set()),
])
def test_what_can_be_an_invoice_number(row, number):
    assert ids_on(row) == number


def test_thousands_dot_from_a_bad_scan():
    ln, sound = read_row("2 | Cable tie | 1.800 EA | 4.21 | 7,578.00", "", ".")
    assert sound and ln.qty == 1800


def _scan(old, new):
    return check(reading(), Page(TEXT.replace(old, new), True))


@pytest.mark.parametrize("old, new, repaired", [("50.40", "60.40", "line 2"), ("30,392.08", "30,892.08", "total"),
                                                ("15 EA", "ISEA", "line 2"), ("4,636.08", "4,686.08", "tax")])
def test_scan_repairs_what_the_page_proves(old, new, repaired):
    c = _scan(old, new)
    assert c.ok and c.repairs == [repaired]
    assert (c.lines[1].qty, c.lines[1].price, c.tax, c.total) == (15, Decimal("50.40"), Decimal("4636.08"),
                                                                 Decimal("30392.08"))


def test_scan_does_not_repair_more_than_a_digit():
    assert not _scan("50.40", "68.40").ok


def test_a_pdf_is_never_repaired():
    c = check(reading(), Page(TEXT.replace("30,392.08", "30,892.08"), False))
    assert c.sums_wrong and not c.repairs


def test_broken_json_is_a_misread():
    r = parse(Reply('{"invoice_no": "ST/26', 1.0, 10, 10, cut_off=True))
    assert check(r, Page(TEXT, False)).misread == ["cut off"]
