"""Files between the steps. Every step can stop and carry on where it left off."""

from __future__ import annotations

import json
import os
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path

from . import render, world
from .extract import Reading
from .page import Page, read

DATA = Path(os.environ.get("APMATCH_DATA", "data"))


def _plain(o):
    if isinstance(o, Decimal):
        return str(o)
    raise TypeError(type(o))


RECORDED = ("pages.jsonl", "read_first.jsonl", "read_second.jsonl", "llm_decides.jsonl")


def write_world(w: world.World, seed: int, documents: bool = True) -> None:
    folder = DATA / "inbox"
    folder.mkdir(parents=True, exist_ok=True)
    truth = {}
    for inv in w.invoices:
        s = w.suppliers[inv.supplier_id]
        if documents:
            doc, name = render.draw(inv, s), f"{inv.id}.pdf"
            if inv.scanned:
                doc, name = render.scan(doc, seed * 100_000 + int(inv.id[1:])), f"{inv.id}.jpg"
            (folder / name).write_bytes(doc)
        truth[inv.id] = asdict(inv) | {"should_pay": inv.should_pay, "layout": s.layout}
    master = {"suppliers": [asdict(s) for s in w.suppliers.values()], "orders": [asdict(p) for p in w.pos.values()],
              "posted": [asdict(p) for p in w.posted]}
    (DATA / "master.json").write_text(json.dumps(master, default=_plain))
    (DATA / "truth.json").write_text(json.dumps(truth, default=_plain))


def load_master() -> tuple[dict[str, world.Supplier], dict[str, world.PO], list[world.Posted]]:
    m = json.loads((DATA / "master.json").read_text())
    suppliers = {}
    for s in m["suppliers"]:
        items = [world.Item(**i | {"price": Decimal(i["price"])}) for i in s["items"]]
        suppliers[s["id"]] = world.Supplier(**s | {"items": items})
    orders = {}
    for p in m["orders"]:
        lines = [world.POLine(**ln | {"price": Decimal(ln["price"])}) for ln in p["lines"]]
        orders[p["number"]] = world.PO(p["number"], p["supplier_id"], lines)
    posted = [world.Posted(**p | {"total": Decimal(p["total"]),
                                  "quantities": {int(k): v for k, v in p["quantities"].items()}}) for p in m["posted"]]
    return suppliers, orders, posted


def load_truth() -> dict[str, dict]:
    return json.loads((DATA / "truth.json").read_text())


def read_lines(name: str) -> dict[str, dict]:
    path = DATA / name
    if not path.exists():
        return {}
    return {d["id"]: d for d in map(json.loads, path.read_text().splitlines())}


def append_line(name: str, record: dict) -> None:
    with (DATA / name).open("a") as f:
        f.write(json.dumps(record, default=_plain, ensure_ascii=False) + "\n")


def _page(path: str) -> dict:
    p = Path(path)
    return {"id": p.stem} | asdict(read(p.read_bytes()))


def read_pages(workers: int = 4) -> None:
    from concurrent.futures import ProcessPoolExecutor

    done = read_lines("pages.jsonl")
    todo = [str(p) for p in sorted((DATA / "inbox").iterdir()) if p.stem not in done]
    with ProcessPoolExecutor(workers) as ex:
        for i, d in enumerate(ex.map(_page, todo, chunksize=4), 1):
            append_line("pages.jsonl", d)
            if i % 50 == 0:
                print(f"{i} of {len(todo)} pages read", flush=True)


def load_pages() -> dict[str, Page]:
    return {k: Page(d["text"], d["ocr"], d["confidence"]) for k, d in read_lines("pages.jsonl").items()}


def load_readings(name: str) -> dict[str, Reading]:
    return {k: Reading(**{a: b for a, b in d.items() if a != "id"}) for k, d in read_lines(name).items()}
