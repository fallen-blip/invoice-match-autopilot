"""A perfect reader: builds the reading from the made-up truth, so rules can be tested without any model."""

import re

import pytest

from apmatch import render, world
from apmatch.decide import Books
from apmatch.extract import Reading
from apmatch.match import ItemModel
from apmatch.page import Page, read_pdf


def perfect_reading(inv: world.Invoice, page: Page) -> Reading:
    """Points at the right rows: items by their description, totals by the three amounts under the table."""
    rows = page.text.split("\n")
    header = next(i for i, r in enumerate(rows) if re.search("Description", r))
    footer = next(i for i, r in enumerate(rows) if r.startswith("All amounts"))
    items = [i + 1 for i in range(header + 1, footer - 3) if not rows[i].startswith("Item ")]
    return Reading(inv.number, inv.po_number, items, [footer - 2, footer - 1, footer], model="perfect")


class Case:
    def __init__(self, seed=3, n=400):
        self.world = world.build(seed, n, 0, scan_share=0)
        w = self.world
        self.books = Books(w.suppliers, w.pos, w.posted)
        self.pages, self.readings = {}, {}
        for inv in w.invoices:
            s = w.suppliers[inv.supplier_id]
            self.pages[inv.id] = read_pdf(render.draw(inv, s))
            self.readings[inv.id] = perfect_reading(inv, self.pages[inv.id])
        pairs, same = [], []
        for inv in w.invoices[: n // 2]:
            s = w.suppliers[inv.supplier_id]
            style = render.LAYOUTS[s.layout].desc
            for ln in inv.lines:
                if ln.po_line is None:
                    continue
                for item in s.items:
                    if item.family == next((i.family for i in s.items if ln.text.startswith(i.family)), None):
                        pairs.append((render.describe(ln.text, style), item.text))
                        same.append(item.text == ln.text)
        self.model = ItemModel().fit(pairs, same)


@pytest.fixture(scope="session")
def case():
    return Case(n=240)
