"""Runs the steps over a folder of invoices: read, let a model mark the rows, check, ask a larger model if needed."""

from __future__ import annotations

from dataclasses import asdict

from . import store
from .baseline import ask
from .checks import check
from .decide import Books
from .extract import Reading, read_invoice
from .llm import LLM

# Invoice numbers per split. 1 to 100 were used to try out prompts and are left out.
# 201 to 500 were the first calibration set. It refused to approve any threshold and exposed a missing case (see the
# README), so it became tuning data, and 861 to 1260 were made fresh. 801 to 860 come from suppliers whose layouts
# appear nowhere else.
SPLITS = {"tuning": [(101, 500)], "calibration": [(501, 800), (861, 960)], "test": [(961, 1260)],
          "new layouts": [(801, 860)]}


def split_of(invoice_id: str) -> str:
    n = int(invoice_id[1:])
    return next((name for name, parts in SPLITS.items() if any(a <= n <= b for a, b in parts)), "prompt tries")


def extract_all(llm: LLM, out: str, ids: list[str]) -> None:
    pages, done = store.load_pages(), store.read_lines(out)
    todo = [i for i in ids if i not in done]
    for k, i in enumerate(todo, 1):
        store.append_line(out, {"id": i} | asdict(read_invoice(llm, pages[i])))
        if k % 25 == 0:
            print(f"{k} of {len(todo)} read by {llm.model}", flush=True)


def needs_second_reader(ids: list[str], first: str = "read_first.jsonl") -> list[str]:
    pages, readings = store.load_pages(), store.load_readings(first)
    return [i for i in ids if i in readings and not check(readings[i], pages[i]).ok]


def final_readings(first: str = "read_first.jsonl", second: str = "read_second.jsonl") -> dict[str, Reading]:
    return store.load_readings(first) | store.load_readings(second)


def baseline_all(llm: LLM, out: str, ids: list[str]) -> None:
    pages, truth, done = store.load_pages(), store.load_truth(), store.read_lines(out)
    books = Books(*store.load_master())
    todo = [i for i in ids if i not in done]
    for k, i in enumerate(todo, 1):
        supplier = books.suppliers[truth[i]["supplier_id"]]
        order = books.orders.get(truth[i]["po_number"])
        decision, because, seconds = ask(llm, pages[i], supplier, order, books)
        store.append_line(out, {"id": i, "decision": decision, "because": because, "seconds": seconds})
        if k % 25 == 0:
            print(f"{k} of {len(todo)} decided by {llm.model}", flush=True)
