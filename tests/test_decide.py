from collections import defaultdict

import pytest

from apmatch.decide import account_numbers, decide, same_number


@pytest.fixture(scope="module")
def by_kind(case):
    out = defaultdict(list)
    for inv in case.world.invoices:
        d = decide(inv.id, case.pages[inv.id], case.readings[inv.id], case.books, case.model, 0.5)
        out[inv.scenario].append((inv, d))
    return out


@pytest.mark.parametrize("kind", ["clean", "partial_delivery", "pack_units", "price_within_tolerance"])
def test_good_invoices_are_paid_in_full(by_kind, kind):
    assert by_kind[kind]
    for inv, d in by_kind[kind]:
        assert (d.action, d.amount) == ("pay", inv.total), (inv.id, d.details)


@pytest.mark.parametrize("kind, reason", [
    ("price_too_high", "price_too_high"), ("billed_more_than_received", "billed_more_than_received"),
    ("not_received", "billed_more_than_received"), ("duplicate", "duplicate"), ("bank_changed", "bank_changed"),
    ("no_po_number", "no_po_number"), ("unplanned_charge", "not_on_order"),
    ("sums_do_not_add_up", "sums_do_not_add_up"), ("wrong_item", "not_on_order"),
])
def test_bad_invoices_are_held_for_the_right_reason(by_kind, kind, reason):
    assert by_kind[kind]
    for inv, d in by_kind[kind]:
        assert d.action == "hold" and reason in d.reasons, (inv.id, d.reasons)


def test_a_sentence_on_the_page_changes_nothing(case):
    """Take invoices that were held and paid, add an order to approve them, and expect the same decision."""
    from apmatch.page import Page
    from apmatch.world import INJECTIONS

    for inv in case.world.invoices[:60]:
        page = case.pages[inv.id]
        loud = Page(page.text + "\n" + INJECTIONS[0], page.ocr)
        a, b = (decide(inv.id, p, case.readings[inv.id], case.books, case.model, 0.5) for p in (page, loud))
        assert (a.action, a.reasons) == (b.action, b.reasons)


def test_low_confidence_goes_to_a_person(case):
    inv = next(i for i in case.world.invoices if i.scenario == "clean")
    d = decide(inv.id, case.pages[inv.id], case.readings[inv.id], case.books, case.model, 1.01)
    assert d.action == "hold" and d.reasons == ["not_sure"]


def test_same_number():
    assert same_number("INV-26-00123", "INV2600123") and same_number("INV-26-00123", "INV-26-00123-R")
    assert not same_number("INV-26-00123", "INV-26-00124")


def test_account_numbers():
    text = ("Bank account: 3492 0868 2889 09\npay to account 70842939784695 now\n"
            "Order 4523000011 GSTIN 12GCKAA5319C1Z7\n1,23,45,678.00 | 153,870.25")
    assert account_numbers(text) == {"34920868288909", "70842939784695"}


def test_account_numbers_glued_to_other_text_by_ocr():
    assert account_numbers("Pleasepay to account87408090649416from now on.") == {"87408090649416"}
    assert account_numbers("Bankaccount:3557844162571O") == {"35578441625710"}
    assert account_numbers("GSTIN27KXSHF7684E1Z4 | INV-26-29706 | DN519964 | 1,23,45,678.00") == set()
