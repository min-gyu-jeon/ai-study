# coding: utf-8
"""로컬 AI가 반환한 JSON부터 엑셀 파일까지의 공개 함수 계약."""
from __future__ import unicode_literals

import json
import unittest
from io import BytesIO
from xml.etree import ElementTree
from zipfile import ZipFile

from ledger.validation import normalize_amount, normalize_date
from ledger.recognition import parse_result
from ledger.export import build_excel


class NormalizationTests(unittest.TestCase):
    def test_dates(self):
        for raw in ("2024.2.29", "2024/02/29", "2024-02-29"):
            with self.subTest(raw=raw):
                self.assertEqual(normalize_date(raw), "2024-02-29")

    def test_amounts(self):
        for raw, expected in ((" 1,200원 ", 1200), ("-3,500", -3500), (0, 0)):
            with self.subTest(raw=raw):
                self.assertEqual(normalize_amount(raw), expected)

    def test_blanks(self):
        for raw in (None, "", "  "):
            with self.subTest(raw=raw):
                self.assertIsNone(normalize_amount(raw))
                self.assertEqual(normalize_date(raw), "")


def mock_rows():
    return parse_result(json.dumps({"rows": [
        {"date": "2025.3.1", "item": "판매", "income": "1,200원",
         "expense": "", "uncertain": []},
        {"date": "2025/3/2", "item": "운송", "income": None,
         "expense": "300", "uncertain": ["item"]},
        {"date": "2025-03-03", "item": "기타", "income": "50",
         "expense": "20", "uncertain": []},
    ]}))


class RecognitionTests(unittest.TestCase):
    def test_rows(self):
        rows = mock_rows()
        self.assertIsInstance(rows, list)
        self.assertEqual(len(rows), 3)
        self.assertEqual([r["item"] for r in rows], ["판매", "운송", "기타"])
        self.assertEqual(rows[0]["date"], "2025-03-01")
        self.assertEqual(rows[0]["income"], 1200)
        self.assertIsNone(rows[0]["expense"])
        self.assertIsNone(rows[1]["income"])
        self.assertEqual(rows[1]["expense"], 300)

    def test_review_flags(self):
        rows = mock_rows()
        self.assertEqual(rows[0]["uncertain"], [])
        self.assertIn("item", rows[1]["uncertain"])
        self.assertFalse(rows[2]["uncertain"])

    def test_unreadable_digit(self):
        rows = parse_result(json.dumps({"rows": [
            {"date": "2025-03-01", "item": "판매", "income": "1?00",
             "expense": "", "uncertain": []}
        ]}))
        self.assertIsNone(rows[0]["income"])
        self.assertIn("income", rows[0]["uncertain"])

    def test_invalid_structure(self):
        with self.assertRaises(ValueError):
            parse_result('{"rows": "invalid"}')


def worksheet_cells(data):
    """첫 시트의 셀을 주소별로 읽고 공유 문자열과 인라인 문자열을 모두 처리한다."""
    with ZipFile(BytesIO(data)) as book:
        sheet = ElementTree.fromstring(book.read("xl/worksheets/sheet1.xml"))
        strings = []
        if "xl/sharedStrings.xml" in book.namelist():
            table = ElementTree.fromstring(book.read("xl/sharedStrings.xml"))
            strings = ["".join(si.itertext()) for si in table]
    cells = {}
    for cell in sheet.findall(".//{*}c"):
        kind = cell.get("t", "n")
        value = cell.findtext("{*}v")
        formula = cell.findtext("{*}f")
        if formula:
            value = "=" + formula
        elif kind == "s":
            value = strings[int(value)]
        elif kind == "inlineStr":
            value = "".join(cell.find("{*}is").itertext())
        elif kind == "n" and value:
            value = float(value)
        cells[cell.get("r")] = value
    return cells


class ExcelTests(unittest.TestCase):
    def test_workbook_values(self):
        cells = worksheet_cells(build_excel(mock_rows()))
        self.assertEqual(cells["B2"], "판매")
        self.assertEqual(cells["C2"], 1200)
        self.assertIsNone(cells.get("D2"))
        self.assertIsNone(cells.get("C3"))
        self.assertEqual(cells["D3"], 300)

    def test_totals(self):
        cells = worksheet_cells(build_excel(mock_rows()))
        self.assertIn(cells["C5"], (1250, "=SUM(C2:C4)"))
        self.assertIn(cells["D5"], (320, "=SUM(D2:D4)"))
