"""Which order line does an invoice line belong to, and how sure is it that both mean the same item?

Printed descriptions are messy ("HX BLT M8X40 ZP"), and the expensive mistake is a neighbour: the same bolt five
millimetres longer. So the features count what differs, not only what is alike, and a small logistic model learns how
much each of them matters. It is trained on lines that people already matched, with the supplier's other items as the
wrong answers.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

import numpy as np
from rapidfuzz import fuzz
from rapidfuzz.distance import Levenshtein
from scipy.optimize import linear_sum_assignment
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .checks import Line
from .numbers import digits, squeeze
from .world import POLine

NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
FEATURES = ("numbers missing", "numbers added", "words missing", "words unexplained", "similarity")
MIN_SAME = 0.5


def _abbreviates(token: str, word: str) -> bool:
    """BLT for bolt, SS for stainless: same first letter, the rest in the same order."""
    if not word.startswith(token[0]):
        return False
    rest = iter(word)
    return all(ch in rest for ch in token)


def _explained(token: str, words: list[str], flat: str, initials: str) -> bool:
    if token in flat or (len(token) > 1 and token in initials) or any(_abbreviates(token, w) for w in words):
        return True
    # OCR glues words together: PWRCBL is PWR and CBL.
    return any(all(p in flat or any(_abbreviates(p, w) for w in words) for p in (token[:i], token[i:]))
               for i in range(2, len(token) - 1))


def compare(printed: str, item: str) -> list[float]:
    p, q = printed.upper(), item.upper()
    np_, nq = (Counter(x.replace(",", ".") for x in NUMBER.findall(t)) for t in (p, q))
    words, tokens = re.findall(r"[A-Z]+", q), re.findall(r"[A-Z]+", p)
    flat_p, flat_q = squeeze(p), squeeze(q)
    initials = "".join(w[0] for w in words)
    explained = [_explained(t, words, flat_q, initials) for t in tokens]
    if digits(p) == digits(q):  # also when OCR lost a space or a dot: 60052RS is 6005 2RS
        np_ = nq
    joined = [initials[i:i + len(t)] for t in tokens if len(t) > 1 for i in [initials.find(t)] if i >= 0]
    covered = [w in flat_p or any(_abbreviates(t, w) for t in tokens) for w in words]
    missing = len(words) - sum(covered) - sum(len(j) for j in joined)
    return [sum((nq - np_).values()), sum((np_ - nq).values()), max(0, missing) / len(words),
            len(tokens) - sum(explained), fuzz.ratio(flat_p, flat_q) / 100]


class ItemModel:
    """Probability that a printed description means this item."""

    def __init__(self):
        self.model = make_pipeline(StandardScaler(), LogisticRegression(class_weight="balanced"))

    def fit(self, pairs: list[tuple[str, str]], same: list[bool]) -> ItemModel:
        self.model.fit(np.array([compare(*p) for p in pairs]), np.array(same, dtype=int))
        return self

    def same(self, printed: str, item: str) -> float:
        return float(self.model.predict_proba(np.array([compare(printed, item)]))[0, 1])


@dataclass
class Match:
    line: Line
    po_line: POLine | None
    same: float  # how sure we are that it is the same item
    by: str = "text"  # code or text


def _score(ln: Line, po: POLine, model: ItemModel) -> tuple[float, str]:
    text = model.same(ln.text, po.text)
    code = squeeze(ln.code)
    if not code or code in squeeze(ln.text):  # nothing printed, or the reader repeated the description
        return text, "text"
    known = {squeeze(po.code), squeeze(po.supplier_code)}
    if code in known:
        return max(text, 0.999), "code"
    if ln.confidence < 1 and min(Levenshtein.distance(code, k) for k in known) == 1:
        return text, "text"  # one letter off on a scan proves nothing in either direction
    return min(text, 0.01), "code"  # a readable code of some other item


def match(lines: list[Line], order: list[POLine], model: ItemModel) -> list[Match]:
    """Best overall assignment, each order line used once. The price only breaks ties between similar items."""
    scores = [[_score(ln, po, model) for po in order] for ln in lines]
    gain = np.array([[s + 0.05 * (abs(ln.price - po.price) <= po.price / 20 or
                                  abs(ln.price - po.price * po.pack) <= po.price * po.pack / 20)
                      for (s, _), po in zip(row, order, strict=True)]
                     for ln, row in zip(lines, scores, strict=True)])
    out = [Match(ln, None, 0.0) for ln in lines]
    for i, j in zip(*linear_sum_assignment(-gain), strict=True):
        same, by = scores[i][j]
        out[i] = Match(lines[i], order[j] if same >= MIN_SAME else None, same, by)
    return out
