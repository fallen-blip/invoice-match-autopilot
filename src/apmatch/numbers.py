"""Reads printed numbers. The model copies them as text and this module turns them into Decimals.

Suppliers write 1,234.50 or 1,23,456.50 or 1234.50 or 1.234,50. One page uses one style, so the page votes.
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

AMOUNT = re.compile(r"(?<![\d.,])\d[\d.,]*[.,]\d\d(?![\d.,]*\d)")


def decimal_mark(page_text: str) -> str:
    marks = [m.group()[-3] for m in AMOUNT.finditer(page_text)]
    return "," if marks.count(",") > marks.count(".") else "."


def parse(text: str, mark: str = ".") -> Decimal | None:
    m = re.search(r"\d[\d.,]*", text.replace(" ", ""))
    if not m:
        return None
    s = m.group().rstrip(".,")
    # Two digits after the last separator are always decimals here, even when OCR got the separator wrong.
    if re.search(r"[.,]\d\d$", s):
        s = re.sub(r"[.,]", "", s[:-3]) + "." + s[-2:]
    else:
        other = "." if mark == "," else ","
        s = s.replace(other, "").replace(mark, ".")
    try:
        return Decimal(s)
    except InvalidOperation:
        return None


def digits(text: str) -> str:
    return re.sub(r"\D", "", text)


def squeeze(text: str) -> str:
    """Letters and digits only, upper case. OCR drops spaces, so comparisons ignore them."""
    return re.sub(r"[^A-Z0-9]", "", text.upper())
