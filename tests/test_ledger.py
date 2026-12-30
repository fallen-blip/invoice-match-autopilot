from decimal import Decimal

from apmatch.decide import Decision
from apmatch.ledger import Ledger


def _pay(n="INV-26-001", invoice_id="I1"):
    return Decision(invoice_id, "pay", invoice_no=n, amount=Decimal("118.00"), supplier_id="S1", po_number="45")


def test_paid_once_even_when_the_run_repeats(tmp_path):
    path = tmp_path / "ledger.db"
    assert Ledger(path).record(_pay(), 0.9, "m") == "paid"
    assert Ledger(path).record(_pay("INV 26 001", "I2"), 0.9, "m") == "already paid"
    assert Ledger(path).db.execute("select count(*) from payments").fetchone()[0] == 1


def test_a_person_can_release_a_held_invoice_once(tmp_path):
    book, d = Ledger(tmp_path / "ledger.db"), _pay()
    d.hold("price_too_high", "Line 1 costs more than agreed.")
    assert book.record(d, 0.9, "m") == "queued" and book.record(d, 0.9, "m") == "already queued"
    assert len(book.open_items()) == 1
    assert book.review(d, "pay", "asha") == "paid"
    assert book.review(d, "pay", "ravi") == "already answered"
    assert not book.open_items()
    events = [r["event"] for r in book.db.execute("select event from audit order by id")]
    assert events == ["queued", "already queued", "paid"]
