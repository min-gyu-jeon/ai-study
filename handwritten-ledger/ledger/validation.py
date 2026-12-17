"""손글씨 장부의 날짜와 원 단위 금액을 정리하고 검토할 셀을 표시한다."""

import re
from copy import deepcopy
from datetime import date


def _text(value):
    return "" if value is None else str(value).strip()


def normalize_date(value):
    """유효한 날짜만 ISO 형식으로 반환한다."""
    text = _text(value)
    match = re.fullmatch(r"(\d{4})\s*([./-])\s*(\d{1,2})\s*\2\s*(\d{1,2})", text)
    if match:
        parts = match.group(1, 3, 4)
    else:
        match = re.fullmatch(r"(\d{4})년\s*(\d{1,2})월\s*(\d{1,2})일", text)
        if not match:
            return ""
        parts = match.groups()
    try:
        return date(*map(int, parts)).isoformat()
    except ValueError:
        return ""


def normalize_amount(value):
    """빈칸과 판독 불가 금액은 None으로 두고 숫자를 추측하지 않는다."""
    text = _text(value).replace("，", ",").replace("−", "-")
    match = re.fullmatch(
        r"(?:([+-])\s*[₩￦]?|[₩￦]\s*([+-])?)?\s*"
        r"(\d{1,3}(?:,\d{3})+|\d+)\s*원?", text
    )
    if not match:
        return None
    before, after, number = match.groups()
    amount = int(number.replace(",", ""))
    return -amount if (before or after) == "-" else amount


def normalize_row(source):
    """기존 검토 표시와 최초 인식 원본을 보존한 새 행을 만든다."""
    row = deepcopy(source)
    row.setdefault("original", deepcopy(source.get("original", source)))
    flags = list(row.get("uncertain") or [])
    for key in ("date", "income", "expense", "balance"):
        raw = source.get(key)
        value = normalize_date(raw) if key == "date" else normalize_amount(raw)
        row[key] = value
        if _text(raw) and value in (None, "") and key not in flags:
            flags.append(key)
    row["uncertain"] = flags
    return row


def validate_rows(rows, opening_balance=0):
    """거래 순서대로 검증한다. 판독 불가 금액이 포함된 합계와 잔액은 미정이다."""
    opening = normalize_amount(opening_balance)
    if opening is None:
        raise ValueError("기초 잔액을 원 단위 정수로 입력하세요.")
    totals = {"income": 0, "expense": 0, "balance": opening}
    checked = []
    for source in rows:
        row = normalize_row(source)
        flags = row["uncertain"]
        for key in ("income", "expense"):
            if row[key] is None and key in flags:
                totals[key] = None
            elif totals[key] is not None:
                totals[key] += row[key] or 0

        expected = None
        if totals["income"] is not None and totals["expense"] is not None:
            expected = opening + totals["income"] - totals["expense"]
            if row["balance"] not in (None, expected) and "balance" not in flags:
                flags.append("balance")
        row["expected_balance"] = totals["balance"] = expected
        checked.append(row)
    return {"rows": checked, "totals": totals}
