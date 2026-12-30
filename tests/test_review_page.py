from decimal import Decimal
from pathlib import Path

import pytest

from apmatch import render, store, world
from apmatch.decide import Decision
from apmatch.ledger import Ledger


def test_a_person_releases_an_invoice_on_the_page(tmp_path, monkeypatch):
    testing = pytest.importorskip("streamlit.testing.v1")
    w = world.build(3, 1, 0)
    inv = w.invoices[0]
    (tmp_path / "inbox").mkdir()
    (tmp_path / "inbox" / "I00001.pdf").write_bytes(render.draw(inv, w.suppliers[inv.supplier_id]))
    monkeypatch.setattr(store, "DATA", tmp_path)
    monkeypatch.setenv("APMATCH_LEDGER", str(tmp_path / "ledger.db"))
    d = Decision("I00001", "pay", invoice_no=inv.number, amount=Decimal("118.00"), supplier_id="S1", po_number="45")
    d.hold("price_too_high", "Line 1 costs more than agreed.")
    Ledger(tmp_path / "ledger.db").record(d, 0.9, "m")

    page = testing.AppTest.from_file(Path(__file__).parents[1] / "app" / "review.py", default_timeout=60).run()
    assert not page.exception and [x.value for x in page.warning] == ["Line 1 costs more than agreed."]
    page.text_input[0].input("Asha").run()
    page.button[0].click().run()
    assert not page.exception and page.success[0].value == "Nothing to review."
    paid = Ledger(tmp_path / "ledger.db").db.execute("select approved_by, amount from payments").fetchall()
    assert [tuple(p) for p in paid] == [("Asha", "118.00")]
