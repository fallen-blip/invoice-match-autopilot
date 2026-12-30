"""Reads the values from the rows the model pointed at, and asks whether they hold together.

Quantity, price and amount are told apart by arithmetic: they are the three numbers of a row where one times the other
gives the third. That works for any column order. A row where it does not work is not trusted.

Every check here uses only the page itself, never the purchase order. That matters. If a doubtful price were
"corrected" with the price on the order, an overcharge would quietly turn into a match. So a number on a scan is
repaired only when the page's own arithmetic proves what it must be.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from decimal import Decimal

from rapidfuzz.distance import Levenshtein

from .extract import Reading
from .numbers import decimal_mark, digits, parse, squeeze
from .page import Page

TWO_CENTS = Decimal("0.02")
CELL_NUMBER = re.compile(r"^(\d[\d.,]*)\s*([A-Z]{0,5})$")
CODE = re.compile(r"([A-Z]{2,3}-?\d{4,5})$")
UNITS = {"EA", "M", "BOX", "ROLL"}


@dataclass
class Line:
    code: str
    text: str
    qty: Decimal
    unit: str
    price: Decimal
    amount: Decimal
    confidence: float = 1.0


@dataclass
class Checked:
    invoice_no: str = ""
    po_no: str = ""
    lines: list[Line] = field(default_factory=list)
    subtotal: Decimal = Decimal(0)
    tax: Decimal = Decimal(0)
    total: Decimal = Decimal(0)
    repairs: list[str] = field(default_factory=list)
    misread: list[str] = field(default_factory=list)  # the reading cannot be trusted, a second reader may help
    sums_wrong: bool = False  # the numbers are on the page, but do not add up

    @property
    def ok(self) -> bool:
        return not self.misread and not self.sums_wrong


def ids_on(page_text: str) -> set[str]:
    """What could be an invoice number: a cell of its own or after a colon, with at least four digits, that is not a
    date, a delivery note, an order, an account or a tax id."""
    found = set()
    for cell in re.split(r"[:#|\n]+", page_text):
        token = cell.replace(" ", "").strip(".,;")
        if re.fullmatch(r"[A-Z0-9][A-Z0-9/-]{4,19}", token) and len(digits(token)) >= 4 and \
                not re.fullmatch(r"DN\d+|45\d{8}|\d{12,}|(GSTIN)?[A-Z0-9]{15}", token):
            found.add(squeeze(token))
    return found


def _close(a: Decimal, b: Decimal) -> bool:
    return abs(a - b) <= TWO_CENTS


def _near(old: Decimal, new: Decimal) -> bool:
    """One digit apart, which is what a bad scan does to a number."""
    return Levenshtein.distance(digits(f"{old:.2f}"), digits(f"{new:.2f}")) == 1


def read_row(row: str, below: str, mark: str) -> tuple[Line | None, bool]:
    """The billed line in this row, and whether quantity times price really is the amount."""
    texts, counts, amounts = [], [], []
    code = ""
    cells = [c.strip() for c in row.split(" | ")]
    for k, cell in enumerate(cells):
        if m := CELL_NUMBER.match(cell.upper()):
            value = parse(m.group(1), mark)
            if value is None:
                continue
            if re.search(r"[.,]\d\d$", m.group(1)):
                amounts.append(value)
            else:  # quantity, line number or HSN code, the arithmetic below knows which
                after = cells[k + 1].upper() if k + 1 < len(cells) else ""
                unit = m.group(2) or (after if after in UNITS else "")
                counts.append((value, unit))
                if re.fullmatch(r"\d{1,3}([.,]\d{3})+", m.group(1)):  # 1.800 can be 1,800 after a bad scan
                    counts.append((Decimal(digits(m.group(1))), unit))
        elif cell.upper() in UNITS or re.fullmatch(r"\w{1,4}\s?(EA|BOX|ROLL)", cell.upper()):
            continue  # a unit, or a quantity that OCR made unreadable, such as BOEA for 80 EA
        elif not code and (m := CODE.fullmatch(cell.upper())):
            code = squeeze(cell)
        else:
            texts.append(cell)
    if not code and re.match(r"(?i)[il1]tem", below) and (m := CODE.search(below.upper())):
        code = squeeze(m.group(1))  # printed under the description
    if len(amounts) < 2 or not texts:
        return None, False
    text = re.sub(r"^\d{1,2} (?=\D)", "", " ".join(texts))
    for q, unit in sorted(counts, key=lambda c: not c[1]):  # numbers with a unit first
        for i, p in enumerate(amounts):
            for j, a in enumerate(amounts):
                if i != j and _close(q * p, a):
                    return Line(code, text, q, unit, p, a), True
    # Something is misread. Keep the likely roles, so that a repair can be tried.
    q, unit = next((c for c in counts if c[1]), (Decimal(0), ""))
    return Line(code, text, q, unit, min(amounts), max(amounts)), False


def _repairs(ln: Line) -> list[Line]:
    out = []
    if ln.qty:
        amount = ln.qty * ln.price
        if _near(ln.amount, amount):
            out.append(replace(ln, amount=amount))
        price = (ln.amount / ln.qty).quantize(Decimal("0.01"))
        if price * ln.qty == ln.amount and _near(ln.price, price):
            out.append(replace(ln, price=price))
    if ln.price:
        qty = (ln.amount / ln.price).quantize(Decimal(1))
        # A quantity like BOEA (80 EA) has no digits left, but price and amount can still prove it.
        if qty * ln.price == ln.amount and (not ln.qty or _near(ln.qty, qty)):
            out.append(replace(ln, qty=qty))
    return out


def check(r: Reading, page: Page) -> Checked:
    c = Checked(r.invoice_no, digits(r.po_no))
    if r.error:
        c.misread.append(r.error)
        return c
    rows = page.text.split("\n")
    mark = decimal_mark(page.text)

    def row(n: int) -> str:
        return rows[n - 1] if 0 < n <= len(rows) else ""

    if squeeze(r.invoice_no) not in ids_on(page.text):
        c.misread.append("no believable invoice number")
    if c.po_no and c.po_no not in squeeze(page.text):
        c.misread.append("order number is not on the page")

    values = []
    for name, n in zip(("subtotal", "tax", "total"), r.totals, strict=True):
        found = re.findall(r"\d[\d.,]*[.,]\d\d(?!\d)", row(n))
        if not found:
            c.misread.append(f"no amount in the {name} row")
        values.append(parse(found[-1], mark) if found else Decimal(0))
    c.subtotal, c.tax, c.total = (v or Decimal(0) for v in values)

    bad = []
    for n in sorted(set(r.items)):
        ln, sound = read_row(row(n), row(n + 1), mark)
        if ln is None:
            continue  # a header or a code row. If a real line is missing instead, the sum below will not close.
        ln.confidence = min([v for s, v in page.confidence.items() if s in row(n)] or [1.0])
        c.lines.append(ln)
        if not sound:
            bad.append(len(c.lines) - 1)
    if not c.lines:
        c.misread.append("no billed line found")
    if c.misread:
        return c

    if len(bad) == 1 and page.ocr:
        i = bad[0]
        rest = sum((ln.amount for k, ln in enumerate(c.lines) if k != i), Decimal(0))
        fits = [f for f in _repairs(c.lines[i]) if _close(rest + f.amount, c.subtotal)]
        if len(fits) == 1:
            c.lines[i] = fits[0]
            c.repairs.append(f"line {i + 1}")
            bad = []
    if bad:
        c.misread.append(f"line {bad[0] + 1}: quantity times price is not the amount")
        return c

    added = sum((ln.amount for ln in c.lines), Decimal(0))
    if page.ocr:
        _repair_totals(c, added)
    c.sums_wrong = not _close(added, c.subtotal) or not _close(c.subtotal + c.tax, c.total)
    return c


def _repair_totals(c: Checked, added: Decimal) -> None:
    """If one of the three totals is a digit off and the other two agree with the lines, the lines prove it."""
    for name, value, others_agree in (("subtotal", added, _close(added + c.tax, c.total)),
                                      ("tax", c.total - added, _close(added, c.subtotal)),
                                      ("total", added + c.tax, _close(added, c.subtotal))):
        old = getattr(c, name)
        if others_agree and not _close(old, value) and _near(old, value):
            setattr(c, name, value)
            c.repairs.append(name)
            return
