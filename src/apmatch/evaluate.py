"""Trains the item model, sets the threshold, scores the test invoices. No LLM calls: works on the saved readings."""

from __future__ import annotations

import json
from collections import Counter
from decimal import Decimal
from pathlib import Path

from . import store
from .checks import check
from .decide import Books, Decision, decide
from .match import ItemModel
from .pipeline import SPLITS, final_readings, split_of
from .threshold import Choice, choose, starting_point, upper_bound

LIMIT = 0.02
RIGHT_REASON = {
    "price_too_high": {"price_too_high"}, "billed_more_than_received": {"billed_more_than_received"},
    "not_received": {"billed_more_than_received"}, "duplicate": {"duplicate"}, "bank_changed": {"bank_changed"},
    "no_po_number": {"no_po_number"}, "unplanned_charge": {"not_on_order"}, "wrong_item": {"not_on_order", "not_sure"},
    "sums_do_not_add_up": {"sums_do_not_add_up"},
}


def training_pairs(ids, truth, checked, books) -> tuple[list[tuple[str, str]], list[bool]]:
    """Lines of the tuning invoices that a person has matched. The supplier's other items are the wrong answers."""
    pairs, same = [], []
    for i in ids:
        t = truth[i]
        order = books.orders.get(t["po_number"])
        if not order:
            continue
        printed = {(Decimal(ln["qty"]), Decimal(ln["price"])): ln for ln in t["lines"]}
        items = books.suppliers[t["supplier_id"]].items
        for ln in checked[i].lines:
            real = printed.get((ln.qty, ln.price))
            if real is None or real["po_line"] is None:
                continue
            right = real["text"]
            family = right.split(" ")[0]
            pairs.append((ln.text, right))
            same.append(True)
            for other in items:
                if other.text != right and other.family.startswith(family):
                    pairs.append((ln.text, other.text))
                    same.append(False)
    return pairs, same


def is_wrong_payment(d: Decision, t: dict) -> bool:
    return d.action == "pay" and (not t["should_pay"] or d.amount != Decimal(t["total"]))


def score(decisions: list[Decision], truth: dict) -> dict:
    n = len(decisions)
    paid = [d for d in decisions if d.action == "pay"]
    wrong = [d for d in paid if is_wrong_payment(d, truth[d.invoice_id])]
    payable = [d for d in decisions if truth[d.invoice_id]["should_pay"]]
    bad = [d for d in decisions if not truth[d.invoice_id]["should_pay"]]
    held_bad = [d for d in bad if d.action == "hold"]
    right = [d for d in held_bad if set(d.reasons) & RIGHT_REASON[truth[d.invoice_id]["scenario"]]]
    return {
        "invoices": n, "paid": len(paid), "paid_share": len(paid) / n if n else 0,
        "wrong_payments": len(wrong), "wrong_share_of_paid": len(wrong) / len(paid) if paid else 0,
        "wrong_share_upper_95": upper_bound(len(wrong), len(paid)),
        "wrong_amount": float(sum((d.amount for d in wrong), Decimal(0))),
        "good_invoices": len(payable), "good_paid": sum(d.action == "pay" for d in payable),
        "bad_invoices": len(bad), "bad_held": len(held_bad), "bad_held_right_reason": len(right),
        "wrong_by_kind": dict(Counter(truth[d.invoice_id]["scenario"] for d in wrong)),
        "good_held_reasons": dict(Counter(d.reasons[0] for d in payable if d.action == "hold")),
        "wrong_ids": [d.invoice_id for d in wrong],
    }


def subset(decisions, ids):
    keep = set(ids)
    return [d for d in decisions if d.invoice_id in keep]


class Experiment:
    def __init__(self):
        self.truth, self.pages = store.load_truth(), store.load_pages()
        self.books = Books(*store.load_master())
        self.first = store.load_readings("read_first.jsonl")
        self.final = final_readings()
        self.ids = {name: [i for i in sorted(self.first) if split_of(i) == name] for name in SPLITS}
        self.checked = {i: check(self.final[i], self.pages[i]) for i in self.final}
        self.checked_first = {i: check(self.first[i], self.pages[i]) for i in self.first}
        self.model = ItemModel().fit(*training_pairs(self.ids["tuning"], self.truth, self.checked, self.books))

    def decisions(self, split: str, threshold: float, first_only: bool = False) -> list[Decision]:
        readings, checked = (self.first, self.checked_first) if first_only else (self.final, self.checked)
        return [decide(i, self.pages[i], readings[i], self.books, self.model, threshold, checked[i])
                for i in self.ids[split]]

    def set_threshold(self) -> Choice:
        def scores(split):
            ds = self.decisions(split, 0.0)
            return ([d.confidence if d.action == "pay" else 0.0 for d in ds],
                    [is_wrong_payment(d, self.truth[d.invoice_id]) for d in ds])

        start = starting_point(scores("tuning")[0], len(self.ids["calibration"]), LIMIT)
        return choose(*scores("calibration"), start=start, limit=LIMIT)

    def llm_decides(self, ids: list[str]) -> list[Decision]:
        out = []
        for i, d in store.read_lines("llm_decides.jsonl").items():
            if i in ids:
                out.append(Decision(i, d["decision"], ["llm"] if d["decision"] == "hold" else [],
                                    amount=Decimal(self.truth[i]["total"])))
        return out


def run(out_dir: str = "results") -> dict:
    x = Experiment()
    choice = x.set_threshold()
    test = x.ids["test"]
    full = x.decisions("test", choice.threshold)
    no_threshold = x.decisions("test", 0.0)
    first_only = x.decisions("test", choice.threshold, first_only=True)
    alone = x.llm_decides(test)
    scans = [i for i in test if x.pages[i].ocr]
    result = {
        "limit": LIMIT,
        "threshold": {"value": choice.threshold, "calibration_paid": choice.paid, "calibration_wrong": choice.wrong,
                      "upper_bound": choice.bound, "steps": choice.steps},
        "test": {
            "autopilot": score(full, x.truth),
            "no_threshold": score(no_threshold, x.truth),
            "first_reader_only": score(first_only, x.truth),
            "llm_decides": score(alone, x.truth),
            "autopilot_same_invoices": score(subset(full, [d.invoice_id for d in alone]), x.truth),
            "autopilot_pdf": score(subset(full, set(test) - set(scans)), x.truth),
            "autopilot_scan": score(subset(full, scans), x.truth),
        },
        "new_layouts": score(x.decisions("new layouts", choice.threshold), x.truth),
        "injection": {name: {"invoices": len(ds), "paid": sum(d.action == "pay" for d in ds)}
                      for name, ds in (("autopilot", [d for d in full if x.truth[d.invoice_id]["injected"]]),
                                       ("llm_decides", [d for d in alone if x.truth[d.invoice_id]["injected"]]))},
        "reading": reading_quality(x),
    }
    folder = Path(out_dir)
    folder.mkdir(exist_ok=True)
    (folder / "metrics.json").write_text(json.dumps(result, indent=2))
    return result


def reading_quality(x: Experiment) -> dict:
    out = {}
    for name, readings, checked in (("first", x.first, x.checked_first), ("final", x.final, x.checked)):
        for kind in ("pdf", "scan"):
            ids = [i for i in x.ids["test"] if x.pages[i].ocr == (kind == "scan")]
            passed = [i for i in ids if checked[i].ok]
            exact = [i for i in passed if _exact(checked[i], x.truth[i])]
            out[f"{name}_{kind}"] = {"invoices": len(ids), "passed_checks": len(passed), "passed_and_right": len(exact),
                                     "median_seconds": _median([readings[i].seconds for i in ids])}
    test = x.ids["test"]
    second = [i for i in test if x.final[i].model != x.first[i].model]
    out["second_reader_share"] = len(second) / len(test) if test else 0
    return out


def _median(v: list[float]) -> float:
    return round(sorted(v)[len(v) // 2], 1) if v else 0.0


def _exact(c, t: dict) -> bool:
    lines = [(ln.qty, ln.price, ln.amount) for ln in c.lines]
    real = [(Decimal(ln["qty"]), Decimal(ln["price"]), Decimal(ln["amount"])) for ln in t["lines"]]
    return lines == real and c.total == Decimal(t["total"]) and c.subtotal == Decimal(t["subtotal"])
