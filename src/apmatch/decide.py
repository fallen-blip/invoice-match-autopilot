"""Pay or hold. Plain rules decide what may never be paid without a person. For everything that passes them, the
confidence score has to clear a threshold that was set on invoices with known answers (see threshold.py)."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal

from rapidfuzz import fuzz
from rapidfuzz.distance import Levenshtein

from .checks import Checked, check
from .extract import Reading
from .match import ItemModel, Match, match
from .numbers import squeeze
from .page import Page
from .world import PO, Posted, Supplier

PRICE_TOLERANCE = Decimal("0.01")
PACK_UNITS = ("BOX", "ROLL", "PACK", "PKT", "CTN")


@dataclass
class Decision:
    invoice_id: str
    action: str  # pay or hold
    reasons: list[str] = field(default_factory=list)  # short codes, first one is the main reason
    details: list[str] = field(default_factory=list)  # one sentence per reason, for the person who reviews it
    confidence: float = 0.0
    amount: Decimal = Decimal(0)
    supplier_id: str = ""
    invoice_no: str = ""
    po_number: str = ""
    lines: dict[int, int] = field(default_factory=dict)

    def hold(self, code: str, detail: str) -> None:
        self.action = "hold"
        if code not in self.reasons:
            self.reasons.append(code)
        self.details.append(detail)


class Books:
    """What the company already knows: suppliers, orders, receipts and invoices posted so far."""

    def __init__(self, suppliers: dict[str, Supplier], orders: dict[str, PO], posted: list[Posted]):
        self.suppliers, self.orders = suppliers, orders
        self.posted = defaultdict(list)
        for p in posted:
            self.posted[p.supplier_id].append(p)
        self.orders_of = defaultdict(set)
        for po in orders.values():
            self.orders_of[po.supplier_id].add(po.number)

    def supplier_on(self, page: Page) -> Supplier | None:
        flat = squeeze(page.text)
        for s in self.suppliers.values():
            if s.tax_id in flat:
                return s
        top = squeeze(" ".join(page.text.split("\n")[:2]))
        score, best = max((fuzz.partial_ratio(squeeze(s.name), top), s.id) for s in self.suppliers.values())
        return self.suppliers[best] if score >= 90 else None


def same_number(a: str, b: str) -> bool:
    """INV-26-00123, INV2600123 and INV-26-00123-R are the same invoice sent again."""
    a, b = squeeze(a), squeeze(b)
    return a == b or a.rstrip("R") == b.rstrip("R")


def account_numbers(text: str) -> set[str]:
    """Everything on the page that looks like a bank account: 12 to 18 digits, maybe in groups of four.

    It may touch other text, because OCR drops spaces ("Pleasepay to account35578441625710from now on"), and one or two
    digits may have turned into letters. Missing an account is expensive, a false alarm costs a look by a person."""
    found = re.findall(r"(?<![\d.,])\d{4}(?: ?\d{4}){2,3}(?: ?\d{1,3})?(?![\dOQDIlSB]|[.,]\d)", text)
    for run in re.findall(r"[0-9OQDIlSB]{12,18}", text):
        if len(re.sub(r"\D", "", run)) >= len(run) - 2:
            found.append(run.translate(str.maketrans("OQDIlSB", "0001158")))
    return {re.sub(r"\D", "", f) for f in found}


def decide(invoice_id: str, page: Page, reading: Reading, books: Books, model: ItemModel, threshold: float,
           checked: Checked | None = None) -> Decision:
    c = checked or check(reading, page)
    d = Decision(invoice_id, "pay", invoice_no=c.invoice_no, amount=c.total)

    supplier = books.supplier_on(page)
    if supplier is None:
        d.hold("unknown_supplier", "No supplier in the master data fits this page.")
        return d
    d.supplier_id = supplier.id
    if strange := account_numbers(page.text) - {supplier.bank_account}:
        d.hold("bank_changed", f"The page shows account {', '.join(sorted(strange))}, the master data says "
                               f"{supplier.bank_account}. Call the supplier on the number you already have.")

    # The order number the model copied, or else the only order number of this supplier that is on the page.
    own = books.orders_of[supplier.id]
    d.po_number = c.po_no if c.po_no in own else ""
    if not d.po_number:
        on_page = {n for n in re.findall(r"\d{10}", page.text) if n in own}
        d.po_number = on_page.pop() if len(on_page) == 1 else ""
    if c.misread:
        d.hold("unreadable", f"Could not read it safely: {'; '.join(c.misread)}.")
    if c.sums_wrong:
        d.hold("sums_do_not_add_up", "The amounts on the page do not add up.")
    if not d.po_number:
        d.hold("no_po_number", "No order of this supplier is named on the page.")
    if d.action == "hold" and (c.misread or not d.po_number):
        return d

    order = books.orders[d.po_number]
    matches = match(c.lines, order.lines, model)
    quantities = _check_lines(d, matches)
    d.lines = quantities
    rate = Decimal(supplier.tax_rate) / 100
    if c.subtotal and abs(c.tax - c.subtotal * rate) > Decimal("0.02") and not c.sums_wrong:
        d.hold("wrong_tax", f"The tax is not {supplier.tax_rate}% of the subtotal.")
    for p in books.posted[supplier.id]:
        if same_number(p.invoice_no, c.invoice_no):
            d.hold("duplicate", f"Invoice {p.invoice_no} is already posted.")
        elif (p.po_number == d.po_number and p.quantities == quantities and p.total == c.total and
              Levenshtein.distance(squeeze(p.invoice_no), squeeze(c.invoice_no)) == 1):
            d.hold("duplicate", f"Same order and amounts as posted invoice {p.invoice_no}, and nearly the same number.")

    d.confidence = min(m.same for m in matches) if matches else 0.0
    if d.action == "pay" and d.confidence < threshold:
        worst = min(matches, key=lambda m: m.same)
        d.hold("not_sure", f"\"{worst.line.text}\" is probably {worst.po_line.text}, but not surely enough.")
    return d


def _check_lines(d: Decision, matches: list[Match]) -> dict[int, int]:
    quantities = {}
    for i, m in enumerate(matches, 1):
        ln, po = m.line, m.po_line
        if po is None:
            d.hold("not_on_order", f"Line {i}, \"{ln.text}\" for {ln.amount:,.2f}, is not on the order.")
            continue
        pack = po.pack if ln.unit.startswith(PACK_UNITS) and not po.unit.startswith(PACK_UNITS) else 1
        qty, agreed = int(ln.qty * pack), po.price * pack
        quantities[po.line] = qty
        if ln.price > agreed * (1 + PRICE_TOLERANCE):
            d.hold("price_too_high", f"Line {i}, {po.text}: billed at {ln.price:,.2f}, agreed {agreed:,.2f}.")
        if qty > po.received - po.billed:
            d.hold("billed_more_than_received", f"Line {i}, {po.text}: billed {qty}, received and not yet billed "
                                                f"{po.received - po.billed}.")
    return quantities
