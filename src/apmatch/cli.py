from __future__ import annotations

import argparse

from . import pipeline, store, world


def _ids(text: str) -> list[str]:
    a, _, b = text.partition("-")
    return [f"I{n:05d}" for n in range(int(a), int(b or a) + 1)]


def _show(invoice_id: str) -> None:
    from .decide import decide
    from .evaluate import Experiment

    x = Experiment()
    d = decide(invoice_id, x.pages[invoice_id], x.final[invoice_id], x.books, x.model, x.set_threshold().threshold)
    print(x.pages[invoice_id].text, "\n")
    print(f"{d.action.upper()} {d.amount:,.2f}  order {d.po_number or '-'}  confidence {d.confidence:.3f}")
    for detail in d.details:
        print(" -", detail)


def _post(split: str, path: str) -> None:
    from collections import Counter

    from .evaluate import Experiment
    from .ledger import Ledger

    x, book, seen = Experiment(), Ledger(path), Counter()
    threshold = x.set_threshold().threshold
    for d in x.decisions(split, threshold):
        seen[book.record(d, threshold, x.final[d.invoice_id].model)] += 1
    print(dict(seen))


def _replay(folder: str, expected: str) -> None:
    """The evaluation from the recorded page texts and model answers. Needs no model and takes under a minute."""
    import json
    import shutil
    import tempfile
    from pathlib import Path

    from .evaluate import run
    from .report import write

    with tempfile.TemporaryDirectory() as tmp:
        store.DATA = Path(tmp)
        store.write_world(world.build(7, 800, 60, 400), 7, documents=False)
        for name in store.RECORDED:
            shutil.copy(Path(folder) / name, tmp)
        result = run(tmp)
        print(write(result, tmp))
    wanted = json.loads(Path(expected).read_text())
    for name in ("test", "new_layouts"):
        a, b = result[name], wanted[name]
        if name == "test":
            a, b = a["autopilot"], b["autopilot"]
        if (a["paid"], a["wrong_payments"]) != (b["paid"], b["wrong_payments"]):
            raise SystemExit(f"{name}: got {a['paid']} paid and {a['wrong_payments']} wrong, recorded were "
                             f"{b['paid']} and {b['wrong_payments']}")
    print("Same decisions as in the recorded results.")


def main() -> None:
    p = argparse.ArgumentParser(prog="apmatch")
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="make suppliers, orders, receipts and the inbox of invoices")
    b.add_argument("--seed", type=int, default=7)
    sub.add_parser("pages", help="read text from PDFs, OCR the scans")
    for name, text in (("extract", "first reader marks the rows"),
                       ("second", "larger model reads the ones whose checks failed"),
                       ("baseline", "larger model decides alone, for comparison")):
        c = sub.add_parser(name, help=text)
        c.add_argument("--model", default="qwen3:1.7b" if name == "extract" else "qwen3:4b")
        c.add_argument("--ids", type=_ids, default=_ids("961-1060" if name == "baseline" else "101-1260"))
    sub.add_parser("evaluate", help="train the matcher, set the threshold, score the test invoices")
    y = sub.add_parser("replay", help="the same evaluation from recorded model answers, no model needed")
    y.add_argument("--folder", default="recorded")
    y.add_argument("--expected", default="results/metrics.json")
    s = sub.add_parser("show", help="one invoice: the page, the decision and why")
    s.add_argument("id")
    r = sub.add_parser("post", help="write payments and the review queue to a SQLite file")
    r.add_argument("--split", default="test", choices=list(pipeline.SPLITS))
    r.add_argument("--db", default="ledger.db")
    a = p.parse_args()

    if a.cmd == "build":
        store.write_world(world.build(a.seed, 800, 60, 400), a.seed)
    elif a.cmd == "pages":
        store.read_pages()
    elif a.cmd in ("extract", "second", "baseline"):
        from .llm import LLM

        llm = LLM(a.model)
        if a.cmd == "extract":
            pipeline.extract_all(llm, "read_first.jsonl", a.ids)
        elif a.cmd == "second":
            pipeline.extract_all(llm, "read_second.jsonl", pipeline.needs_second_reader(a.ids))
        else:
            pipeline.baseline_all(llm, "llm_decides.jsonl", a.ids)
    elif a.cmd == "evaluate":
        from .evaluate import run
        from .report import write

        print(write(run()))
    elif a.cmd == "replay":
        _replay(a.folder, a.expected)
    elif a.cmd == "show":
        _show(a.id)
    elif a.cmd == "post":
        _post(a.split, a.db)
