"""Turns a PDF or a scan into rows of text. PDFs carry their own text, scans go through OCR.

A row is every word at the same height, left to right, with " | " where there is a wide gap. That keeps table cells
apart without knowing the layout.
"""

from __future__ import annotations

import io
import math
import statistics
from dataclasses import dataclass, field


@dataclass
class Page:
    text: str
    ocr: bool
    confidence: dict[str, float] = field(default_factory=dict)  # lowest OCR confidence per printed string


@dataclass
class Word:
    x0: float
    x1: float
    y: float
    h: float
    text: str
    conf: float = 1.0


def rows(words: list[Word]) -> str:
    if not words:
        return ""
    height = statistics.median(w.h for w in words)
    lines: list[list[Word]] = []
    for w in sorted(words, key=lambda w: w.y):
        if lines and abs(w.y - statistics.fmean(v.y for v in lines[-1])) < 0.5 * height:
            lines[-1].append(w)
        else:
            lines.append([w])
    out = []
    for line in lines:
        line.sort(key=lambda w: w.x0)
        s = line[0].text
        for a, b in zip(line, line[1:], strict=False):
            s += (" | " if b.x0 - a.x1 > 0.75 * height else " ") + b.text
        out.append(s)
    return "\n".join(out)


def read_pdf(data: bytes) -> Page:
    import pdfplumber

    with pdfplumber.open(io.BytesIO(data)) as pdf:
        words = [Word(w["x0"], w["x1"], (w["top"] + w["bottom"]) / 2, w["bottom"] - w["top"], w["text"])
                 for p in pdf.pages for w in p.extract_words()]
    return Page(rows(words), False)


_ocr = None


def read_scan(data: bytes) -> Page:
    import cv2
    import numpy as np
    from rapidocr_onnxruntime import RapidOCR

    global _ocr
    if _ocr is None:
        _ocr = RapidOCR(intra_op_num_threads=1, inter_op_num_threads=1)
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    result, _ = _ocr(img, use_cls=False)
    boxes = [(box, text, float(conf)) for box, text, conf in result or []]
    # The page is a little crooked. Turn the box centres back by the median slope of the text.
    slopes = [math.atan2(b[1][1] - b[0][1], b[1][0] - b[0][0]) for b, *_ in boxes if b[1][0] - b[0][0] > 60]
    a = -statistics.median(slopes) if slopes else 0.0
    words, confidence = [], {}
    for b, text, conf in boxes:
        cx, cy = sum(p[0] for p in b) / 4, sum(p[1] for p in b) / 4
        half = (b[1][0] - b[0][0]) / 2
        y = cx * math.sin(a) + cy * math.cos(a)
        words.append(Word(cx - half, cx + half, y, b[3][1] - b[0][1], text, conf))
        confidence[text] = min(conf, confidence.get(text, 1.0))
    return Page(rows(words), True, confidence)


def read(data: bytes) -> Page:
    return read_pdf(data) if data[:4] == b"%PDF" else read_scan(data)
