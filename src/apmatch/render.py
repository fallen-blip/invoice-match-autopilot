"""Draws invoices as PDFs in twelve layouts. Some are then printed, scanned and saved badly, as in real life."""

from __future__ import annotations

import io
import random
import re
import zlib
from dataclasses import dataclass, field
from decimal import Decimal

import numpy as np
from PIL import Image, ImageFilter
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from .world import BUYER, Invoice, Supplier

W, H = A4


@dataclass
class Layout:
    title: str = "TAX INVOICE"
    columns: tuple = ("no", "code", "desc", "qty", "unit", "price", "amount")
    labels: dict = field(default_factory=dict)
    code: str = "ours"  # whose item code is printed: ours, theirs or none
    desc: str = "full"  # full, upper or short
    numbers: str = "western"  # western 1,234.50  indian 1,23,456.50  plain 1234.50  european 1.234,50
    number_label: str = "Invoice No"
    po_label: str = "PO No"
    total_labels: tuple = ("Subtotal", "GST", "Total")
    font: str = "Helvetica"
    size: float = 9
    boxed: bool = False
    header_right: bool = True
    bank_top: bool = False
    show_bank: bool = True
    wrap: bool = False  # item code goes on a second row under the description
    per_100: bool = False
    grouped_account: bool = False


LAYOUTS = {
    "L1": Layout(),
    "L2": Layout("Invoice", ("desc", "code", "qty", "unit", "price", "amount"), code="theirs", numbers="indian",
                 labels={"desc": "Description of goods", "code": "Part no", "price": "Rate"},
                 number_label="Bill No", po_label="Your order", boxed=True),
    "L3": Layout("INVOICE", ("no", "desc", "qty", "price", "amount"), code="none", desc="short", font="Courier",
                 size=8.5, numbers="plain", number_label="INVOICE #", po_label="PO REF",
                 total_labels=("NET", "TAX", "GRAND TOTAL")),
    "L4": Layout("Tax Invoice", ("no", "desc", "hsn", "qty", "unit", "price", "amount"), code="none", desc="upper",
                 numbers="indian", boxed=True, labels={"hsn": "HSN", "price": "Rate", "amount": "Taxable value"},
                 number_label="Invoice Number", po_label="Buyer's Order No", grouped_account=True,
                 total_labels=("Taxable amount", "GST", "Invoice value")),
    "L5": Layout("Rechnung / Invoice", ("no", "code", "desc", "qty", "unit", "price", "amount"), code="theirs",
                 numbers="european", labels={"no": "Pos", "code": "Art. no", "qty": "Quantity", "price": "Unit price"},
                 number_label="Invoice no.", po_label="Your PO",
                 total_labels=("Net amount", "VAT/GST", "Gross amount")),
    "L6": Layout("INVOICE", ("qty", "unit", "desc", "price", "amount"), code="ours", wrap=True, font="Times-Roman",
                 size=10, header_right=False, number_label="Invoice", po_label="Purchase order", show_bank=False),
    "L7": Layout("Commercial Invoice", ("code", "desc", "qty", "price", "amount"), code="ours", desc="short",
                 numbers="western", bank_top=True, number_label="Document no", po_label="Reference PO",
                 total_labels=("Goods value", "Tax", "Amount payable")),
    "L8": Layout("Invoice cum delivery note", ("no", "desc", "qty", "unit", "price", "amount"), code="none",
                 desc="full", numbers="indian", header_right=False, boxed=True, labels={"no": "Sl", "amount": "Value"},
                 number_label="Invoice No.", po_label="P.O. No.", grouped_account=True),
    "L9": Layout("TAX INVOICE", ("no", "desc", "qty", "unit", "price", "amount"), code="theirs", wrap=True,
                 numbers="plain", font="Times-Roman", size=10, number_label="Inv. No", po_label="Order ref",
                 bank_top=True),
    # Only used by the new suppliers, never in tuning or calibration.
    "N1": Layout("Faktura", ("amount", "price", "qty", "unit", "desc", "code"), code="theirs", desc="short",
                 numbers="european", labels={"amount": "Line total", "price": "Price each"}, header_right=False,
                 number_label="Document", po_label="Cust. order", total_labels=("Sum", "Tax", "To pay")),
    "N2": Layout("Sales Bill", ("no", "desc", "hsn", "price", "qty", "amount"), code="none", desc="upper",
                 numbers="plain", per_100=True, font="Courier", size=8.5, number_label="Bill", po_label="Ord",
                 labels={"price": "Price/100", "hsn": "HSN"}, total_labels=("Total before tax", "Tax", "Bill total")),
    "N3": Layout("STATEMENT OF SUPPLY", ("code", "qty", "desc", "price", "amount"), code="ours", desc="short",
                 numbers="western", boxed=True, bank_top=True, number_label="Supply ref", po_label="Against PO",
                 total_labels=("Before tax", "Tax", "Payable")),
}
LABELS = {"no": "#", "code": "Item code", "desc": "Description", "hsn": "HSN", "qty": "Qty", "unit": "Unit",
          "price": "Unit price", "amount": "Amount"}
WIDTHS = {"no": 24, "code": 72, "desc": 190, "hsn": 48, "qty": 58, "unit": 38, "price": 74, "amount": 86}
RIGHT = {"qty", "price", "amount"}

SHORT = {"Hex bolt": "HX BLT", "Hex nut": "HX NUT", "Ball bearing": "BRG", "O-ring": "ORING", "Power cable": "PWR CBL",
         "Circuit breaker": "MCB", "Contactor": "CONTR", "Cable gland": "CBL GLND", "Cable tie": "CBL TIE",
         "Carton": "CTN", "Compressor mount": "COMP MNT", "Copper tube": "CU TUBE", "zinc plated": "ZP",
         "stainless 304": "SS304", "stainless 316": "SS316", "black": "BLK", "white": "WHT", "brass": "BRS",
         "nylon": "NYL", "sqmm": "SQ", " mm": "MM", "B curve": "B", "C curve": "C", "24V DC": "24VDC",
         "230V AC": "230VAC", " shore": "SH", " ply": "PLY", "short": "SHT", "long": "LNG", "soft": "SFT",
         "hard": "HRD"}


def fmt(x, style: str, decimals: int = 2) -> str:
    whole, _, frac = f"{Decimal(x):.{decimals}f}".partition(".")
    if style == "indian" and len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        whole = re.sub(r"(?<=\d)(?=(\d\d)+$)", ",", head) + "," + tail
    elif style in ("western", "european"):
        whole = f"{int(whole):,}"
    if style == "european":
        whole = whole.replace(",", ".")
    return whole + (("," if style == "european" else ".") + frac if frac else "")


def describe(text: str, style: str) -> str:
    if style == "upper":
        return text.upper()
    if style == "short":
        for long, short in SHORT.items():
            text = text.replace(long, short)
        return text.upper()
    return text


def draw(inv: Invoice, s: Supplier) -> bytes:
    lay = LAYOUTS[s.layout]
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4, invariant=1)
    bold = {"Helvetica": "Helvetica-Bold", "Courier": "Courier-Bold", "Times-Roman": "Times-Bold"}[lay.font]
    size, step = lay.size, lay.size + 4

    def put(x, y, text, b=False, right=False, sz=None):
        c.setFont(bold if b else lay.font, sz or size)
        (c.drawRightString if right else c.drawString)(x, y, text)

    y = H - 50
    put(40, y, s.name, b=True, sz=size + 5)
    put(W - 40, y, lay.title, b=True, right=True, sz=size + 3)
    put(40, y - step, s.address)
    put(40, y - 2 * step, f"GSTIN {s.tax_id}")
    account = s_account = inv.bank_account
    if lay.grouped_account:
        account = " ".join(s_account[i:i + 4] for i in range(0, len(s_account), 4))
    bank = f"Bank account: {account}"
    y -= 4 * step
    y_, m, d = inv.date.split("-")
    facts = [(lay.number_label, inv.number), ("Date", f"{d}.{m}.{y_}")]
    if inv.po_number:
        facts.append((lay.po_label, inv.po_number))
    facts.append(("Delivery note", f"DN{zlib.crc32(inv.id.encode()) % 900000 + 100000}"))
    x = W - 230 if lay.header_right else 40
    for i, (a, b) in enumerate(facts):
        put(x, y - i * step, f"{a}:")
        put(x + 100, y - i * step, b, b=i == 0)
    x = 40 if lay.header_right else W - 280
    for i, t in enumerate(["Bill to", BUYER[0], *BUYER[1].split(", ", 1)]):
        put(x, y - i * step, t, b=i == 1)
    y -= 6 * step
    if lay.bank_top and lay.show_bank:
        put(40, y, bank)
        y -= 2 * step

    extra = W - 80 - sum(WIDTHS[k] for k in lay.columns)
    edges, x = {}, 40
    for k in lay.columns:
        w = WIDTHS[k] + (extra if k == "desc" else 0)
        edges[k] = (x + 3, x + w - 5)
        x += w

    def row(cells, y, b=False):
        for k, t in cells.items():
            put(edges[k][1] if k in RIGHT else edges[k][0], y, t, b=b, right=k in RIGHT)

    top = y + step
    row({k: lay.labels.get(k, LABELS[k]) for k in lay.columns}, y, b=True)
    c.line(40, y - 4, W - 40, y - 4)
    y -= step + 3
    for i, ln in enumerate(inv.lines, 1):
        price = ln.price * 100 if lay.per_100 else ln.price
        code = {"ours": ln.code, "theirs": ln.supplier_code, "none": ""}[lay.code]
        qty = fmt(ln.qty, lay.numbers, 0) + ("" if "unit" in lay.columns else f" {ln.unit}")
        cells = {"no": str(i), "code": code, "desc": describe(ln.text, lay.desc), "hsn": f"{7300 + len(ln.text)}",
                 "qty": qty, "unit": ln.unit, "price": fmt(price, lay.numbers), "amount": fmt(ln.amount, lay.numbers)}
        row({k: cells[k] for k in lay.columns}, y)
        if lay.wrap and code:
            y -= step - 1
            put(edges["desc"][0], y, f"Item {code}", sz=size - 1)
        y -= step + 2
        if lay.boxed:
            c.setLineWidth(0.4)
            c.line(40, y + step - 2, W - 40, y + step - 2)
    if lay.boxed:
        c.rect(40, y + step - 2, W - 80, top - y - step + 2)
    y -= step
    for label, value in zip(lay.total_labels, (inv.subtotal, inv.tax, inv.total), strict=True):
        if label in ("GST", "Tax", "TAX", "VAT/GST"):
            label += f" {s.tax_rate}%"
        put(W - 250, y, label, b=value == inv.total)
        put(W - 45, y, fmt(value, lay.numbers), right=True, b=value == inv.total)
        y -= step
    put(40, y, "All amounts in INR")
    y -= 2 * step
    if lay.show_bank and not lay.bank_top:
        put(40, y, bank)
        y -= step
    for note in inv.notes:
        words, line = note.split(), ""
        for w in words + [None]:
            if w is None or len(line) + len(w) > 88:
                put(40, y, line)
                y, line = y - step, ""
            line = f"{line} {w}".strip()
        y -= 2
    c.save()
    return buf.getvalue()


def scan(pdf: bytes, seed: int) -> bytes:
    """Print and scan: 130 to 160 dpi, a little crooked, soft, grey, noisy, saved as a small JPEG."""
    import pypdfium2 as pdfium

    rng = random.Random(seed)
    doc = pdfium.PdfDocument(pdf)
    img = doc[0].render(scale=rng.uniform(130, 160) / 72).to_pil().convert("L")
    img = img.rotate(rng.uniform(-0.8, 0.8), expand=False, fillcolor=250, resample=Image.Resampling.BICUBIC)
    img = img.filter(ImageFilter.GaussianBlur(rng.uniform(0.4, 0.95)))
    a = np.asarray(img, dtype=np.float32)
    a = a * rng.uniform(0.6, 0.8) + rng.uniform(40, 55)
    a += np.random.default_rng(seed).normal(0, rng.uniform(5, 14), a.shape)
    img = Image.fromarray(a.clip(0, 255).astype(np.uint8))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=rng.randint(22, 50))
    return out.getvalue()
