"""검토한 장부를 메모리에서 XLSX로 작성한다."""

from datetime import date
from io import BytesIO
import re
from xml.etree.ElementTree import Element, SubElement, tostring
from zipfile import ZIP_DEFLATED, ZipFile

from .validation import normalize_amount, normalize_date

_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PACKAGE = "http://schemas.openxmlformats.org/package/2006"
_TYPES = "application/vnd.openxmlformats-officedocument.spreadsheetml"
_PARTS = {
    "workbook.xml": "sheet.main",
    "worksheets/sheet1.xml": "worksheet",
    "styles.xml": "styles",
}

_STYLES = f"""<styleSheet xmlns="{_MAIN}">
<numFmts count="1"><numFmt numFmtId="164" formatCode="yyyy-mm-dd"/></numFmts>
<fonts count="1"><font><sz val="11"/><name val="맑은 고딕"/></font></fonts>
<fills count="2"><fill><patternFill patternType="none"/></fill>
<fill><patternFill patternType="gray125"/></fill></fills>
<borders count="1"><border/></borders>
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="3">
<xf xfId="0" numFmtId="0" fontId="0" fillId="0" borderId="0"/>
<xf xfId="0" numFmtId="164" applyNumberFormat="1" fontId="0" fillId="0" borderId="0"/>
<xf xfId="0" numFmtId="3" applyNumberFormat="1" fontId="0" fillId="0" borderId="0"/>
</cellXfs>
<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
</styleSheet>"""


def _relationships(*links):
    root = Element("Relationships", xmlns=f"{_PACKAGE}/relationships")
    for index, (kind, target) in enumerate(links, 1):
        SubElement(root, "Relationship", Id=f"rId{index}", Type=f"{_REL}/{kind}", Target=target)
    return root


def _label(row, address, value):
    # 사용자가 입력한 등호로 시작하는 항목도 문자열로 저장한다.
    cell = SubElement(row, "c", r=address, t="inlineStr")
    text = SubElement(SubElement(cell, "is"), "t", {"xml:space": "preserve"})
    text.text = str(value)
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", text.text):
        raise ValueError(f"{address} 셀에 저장할 수 없는 문자가 있습니다. 내용을 다시 입력하세요.")


def _sheet(rows):
    sheet = Element("worksheet", xmlns=_MAIN)
    view = SubElement(SubElement(sheet, "sheetViews"), "sheetView", workbookViewId="0")
    SubElement(view, "pane", ySplit="1", topLeftCell="A2", activePane="bottomLeft", state="frozen")
    columns = SubElement(sheet, "cols")
    for index, width in enumerate((15, 36, 18, 18, 18, 32), 1):
        SubElement(columns, "col", min=str(index), max=str(index), width=str(width), customWidth="1")
    data = SubElement(sheet, "sheetData")
    header = SubElement(data, "row", r="1")
    for col, title in zip("ABCDEF", ("날짜", "항목", "수입", "지출", "잔액", "메모")):
        _label(header, col + "1", title)

    last = 1
    for i, source in enumerate(rows, 2):
        last = i
        row = SubElement(data, "row", r=str(last))
        raw = source.get("date")
        day = normalize_date(raw)
        if day:
            # Excel은 1900년 2월 29일을 일련번호 60으로 취급한다.
            serial = (date.fromisoformat(day) - date(1899, 12, 31)).days
            cell = SubElement(row, "c", r=f"A{last}", s="1", t="n")
            SubElement(cell, "v").text = str(serial + (serial >= 60))
        elif raw:
            raise ValueError(f"{last}행 날짜를 확인하세요.")
        _label(row, f"B{last}", source["item"] if source.get("item") is not None else "")
        for col, key in zip("CDE", ("income", "expense", "balance")):
            raw = source.get(key)
            if raw is None or not str(raw).strip():
                continue
            amount = normalize_amount(raw)
            if amount is None or abs(amount) >= 10**15:
                raise ValueError(f"{col}{last} 금액을 15자리 이내 원 단위 정수로 입력하세요.")
            cell = SubElement(row, "c", r=f"{col}{last}", s="2", t="n")
            SubElement(cell, "v").text = str(amount)
        if source.get("memo") not in (None, ""):
            _label(row, f"F{last}", source["memo"])

    total = SubElement(data, "row", r=str(last + 1))
    _label(total, f"A{last + 1}", "합계")
    for col in "CD":
        cell = SubElement(total, "c", r=f"{col}{last + 1}", s="2")
        SubElement(cell, "f").text = f"SUM({col}2:{col}{last})" if last > 1 else "SUM(0)"
    return sheet


def build_excel(rows):
    """수정된 행 순서를 유지한 엑셀 다운로드용 바이트를 반환한다."""
    types = Element("Types", xmlns=f"{_PACKAGE}/content-types")
    SubElement(types, "Default", Extension="rels",
               ContentType="application/vnd.openxmlformats-package.relationships+xml")
    for path, kind in _PARTS.items():
        SubElement(types, "Override", PartName="/xl/" + path, ContentType=f"{_TYPES}.{kind}+xml")
    book = Element("workbook", {"xmlns": _MAIN, "xmlns:r": _REL})
    SubElement(SubElement(book, "sheets"), "sheet", {"r:id": "rId1"}, name="장부", sheetId="1")
    parts = {
        "[Content_Types].xml": types,
        "_rels/.rels": _relationships(("officeDocument", "xl/workbook.xml")),
        "xl/workbook.xml": book,
        "xl/_rels/workbook.xml.rels": _relationships(
            ("worksheet", "worksheets/sheet1.xml"), ("styles", "styles.xml")),
        "xl/worksheets/sheet1.xml": _sheet(rows),
    }
    output = BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        archive.writestr("xl/styles.xml", _STYLES)
        for path, root in parts.items():
            archive.writestr(path, tostring(root, encoding="utf-8", xml_declaration=True))
    return output.getvalue()
