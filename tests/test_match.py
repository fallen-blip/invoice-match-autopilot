from decimal import Decimal

from apmatch.checks import Line
from apmatch.match import compare, match
from apmatch.world import POLine


def test_abbreviations_are_understood():
    missing, added, _, unexplained, _ = compare("HX BLT M8X40 ZP", "Hex bolt M8x40 zinc plated")
    assert (missing, added, unexplained) == (0, 0, 0)


def test_words_glued_together_by_ocr():
    assert compare("BRG 60052RS", "Ball bearing 6005 2RS")[:2] == [0, 0]
    missing, added, _, unexplained, _ = compare("PWRCBL3X2.5SQPVC", "Power cable 3x2.5 sqmm PVC")
    assert (missing, added, unexplained) == (0, 0, 0)


def test_another_size_or_material_counts_as_a_difference():
    assert compare("HX BLT M8X45 ZP", "Hex bolt M8x40 zinc plated")[:2] == [1, 1]
    assert compare("HX BLT M8X40 SS304", "Hex bolt M8x40 zinc plated")[1] == 1
    assert compare("CBL GLND M20 NYL", "Cable gland M20 brass")[3] == 1


def _po(n, text, code="MAT-1", price="10.00"):
    return POLine(n, code, f"X-{n}", text, "EA", 10, 100, Decimal(price), 100, 0)


def _line(text, code="", confidence=1.0):
    return Line(code, text, Decimal(100), "EA", Decimal("10.00"), Decimal("1000.00"), confidence)


def test_neighbours_are_told_apart(case):
    order = [_po(1, "Hex bolt M8x45 zinc plated"), _po(2, "Hex bolt M8x40 zinc plated")]
    m = match([_line("HX BLT M8X40 ZP"), _line("HX BLT M8X45 ZP")], order, case.model)
    assert [x.po_line.line for x in m] == [2, 1]


def test_a_readable_code_of_another_item_wins_over_a_good_text(case):
    order = [_po(1, "Hex bolt M8x40 zinc plated", "MAT-11111")]
    assert match([_line("Hex bolt M8x40 zinc plated", "MAT11111")], order, case.model)[0].same > 0.99
    assert match([_line("Hex bolt M8x40 zinc plated", "MAT99999")], order, case.model)[0].po_line is None


def test_freight_matches_nothing(case):
    order = [_po(1, "Hex bolt M8x40 zinc plated"), _po(2, "Cable tie 200x4.8 mm black")]
    m = match([_line("Hex bolt M8x40 zinc plated"), _line("Freight charges")], order, case.model)
    assert m[0].po_line.line == 1 and m[1].po_line is None
