"""Review queue. Run with: streamlit run app/review.py (after apmatch post)."""

import json
import os

import streamlit as st

from apmatch import store
from apmatch.decide import Decision
from apmatch.ledger import Ledger

LABELS = {"price_too_high": "Price too high", "billed_more_than_received": "Not received", "duplicate": "Duplicate",
          "bank_changed": "Bank account changed", "no_po_number": "No order number", "not_on_order": "Not on the order",
          "sums_do_not_add_up": "Sums do not add up", "not_sure": "Item not certain", "unreadable": "Could not read",
          "wrong_tax": "Tax is off", "unknown_supplier": "Unknown supplier"}

st.set_page_config(page_title="Invoice review", layout="wide")
book = Ledger(os.environ.get("APMATCH_LEDGER", "ledger.db"))
items = [dict(i) for i in book.open_items()]
paid = book.db.execute("select count(*), coalesce(sum(cast(amount as real)), 0) from payments").fetchone()
a, b, c = st.columns(3)
a.metric("Paid automatically or released", paid[0], f"INR {paid[1]:,.0f}", delta_color="off")
b.metric("Waiting for a person", len(items))
c.metric("Bank account changes", sum("bank_changed" in i["reasons"] for i in items))
if not items:
    st.success("Nothing to review.")
    st.stop()

left, right = st.columns([2, 3])
with left:
    def title(i):
        return f"{i['invoice_id']}  INR {float(i['amount'] or 0):,.2f}  {LABELS[json.loads(i['reasons'])[0]]}"

    item = st.radio("Largest amounts first", items, format_func=title)
    for text in json.loads(item["details"]):
        st.warning(text)
    who = st.text_input("Your name")
    known = json.loads(book.db.execute("select data from audit where invoice_id = ? order by id",
                                       (item["invoice_id"],)).fetchone()["data"])
    decision = Decision(item["invoice_id"], "hold", supplier_id=known.get("supplier_id", ""),
                        invoice_no=known.get("invoice_no", ""), po_number=known.get("po_number", ""),
                        amount=item["amount"])
    pay, reject = st.columns(2)
    if pay.button("Release payment", disabled=not (who and decision.supplier_id and decision.invoice_no)):
        st.toast(book.review(decision, "pay", who))
        st.rerun()
    if reject.button("Reject", disabled=not who):
        st.toast(book.review(decision, "reject", who))
        st.rerun()
with right:
    path = next((store.DATA / "inbox").glob(f"{item['invoice_id']}.*"))
    if path.suffix == ".pdf":
        import pypdfium2 as pdfium

        st.image(pdfium.PdfDocument(path)[0].render(scale=1.6).to_pil())
    else:
        st.image(str(path))
