# coding: utf-8
"""손글씨 장부 사진 인식.

사진 방향·크기를 보정하고 로컬 비전 모델에 넘겨 행 단위로 받는다.
판독이 어려운 값은 채우지 않고 uncertain 목록으로 남긴다.
"""

from __future__ import unicode_literals

import json

from ledger.validation import normalize_row

# 행에서 값이 들어오는 필드와 판독 대상 필드
VALUE_FIELDS = ("date", "item", "income", "expense", "balance", "memo")
UNCERTAIN_FIELDS = VALUE_FIELDS

# 보정 후 긴 변의 최대 길이(크기 제한)
MAX_SIDE = 1600
# 모델에 넘길 원본 사진 최대 바이트
MAX_IMAGE_BYTES = 12 * 1024 * 1024

# 판독 불가로 볼 표식
_UNREADABLE = ("?", "??", "판독불가", "판독 불가", "불명", "미확인", "-", "?")


class RecognitionError(ValueError):
    """인식 실패. 사용자에게 사진/형식 안내 문구를 실어 던진다."""


class ImageError(RecognitionError):
    """지원하지 않는 사진 형식."""


class ImageTooLarge(RecognitionError):
    """사진 해상도 제한 초과."""

def correct_image(data, max_side=MAX_SIDE):
    """EXIF 방향을 세우고, RGB로 변환하고, 긴 변을 max_side로 줄인다.

    Pillow가 없거나 이미지가 아니면 RecognitionError.
    """
    if not data:
        raise RecognitionError("사진 파일이 비어 있습니다.")
    if len(data) > MAX_IMAGE_BYTES:
        raise RecognitionError("사진 용량이 너무 큽니다.")
    try:
        from PIL import Image, ImageOps
    except Exception:
        raise RecognitionError("사진을 열 수 없습니다. PNG 또는 JPG 사진을 올려 주세요.")
    try:
        image = Image.open(__import__("io").BytesIO(data), formats=["PNG", "JPEG"])
        if image.width * image.height > 40000000:
            raise ImageTooLarge("사진 크기를 줄여 주세요.")
        image.load()
    except ImageTooLarge:
        raise
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise ImageError("사진 형식을 인식할 수 없습니다. PNG 또는 JPG만 지원합니다.")

    image = ImageOps.exif_transpose(image)
    if image.mode != "RGB":
        image = image.convert("RGB")
    width, height = image.size
    longest = max(width, height) or 1
    if longest > max_side:
        scale = float(max_side) / longest
        image = image.resize((max(1, int(width * scale)), max(1, int(height * scale))))

    from io import BytesIO

    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


# ---------------------------------------------------------------- 모델 호출
def _default_model(image_bytes):
    """로컬 비전 모델 호출 지점. 모델이 없으면 RecognitionError."""
    try:
        import easyocr
    except Exception:
        raise RecognitionError("로컬 인식 모델을 사용할 수 없습니다. 관리자에게 문의하세요.")
    try:
        reader = easyocr.Reader(["ko", "en"], gpu=False)
        lines = reader.readtext(image_bytes)
    except Exception:
        raise RecognitionError("사진 인식 중 오류가 발생했습니다. 사진을 다시 촬영해 주세요.")
    return [line[1] for line in lines if line and len(line) > 1]


def recognize_image(data, model=None):
    """사진 바이트를 받아 행 목록을 반환한다. 실패 시 RecognitionError."""
    image = correct_image(data)
    raw = (model or _default_model)(image)
    if isinstance(raw, (bytes, str)):
        raw = json.loads(raw) if isinstance(raw, str) else raw
    rows = parse_result(raw)
    if not rows:
        raise RecognitionError("사진에서 장부 행을 찾지 못했습니다.")
    return rows


# ---------------------------------------------------------------- 결과 정리
def _make_row(raw):
    """모델 한 행을 정규화하고 판독 불가 필드를 uncertain에 모은다."""
    if not isinstance(raw, dict):
        raise RecognitionError("인식 결과 형식이 올바르지 않습니다.")

    declared = raw.get("uncertain") or []
    if isinstance(declared, str):
        declared = [declared]
    uncertain = set()
    for field in declared:
        name = str(field).strip()
        if name in UNCERTAIN_FIELDS:
            uncertain.add(name)

    normalized = normalize_row({key: raw.get(key) for key in VALUE_FIELDS})
    uncertain.update(normalized["uncertain"])
    row = {key: normalized[key] for key in VALUE_FIELDS}
    for key in ("item", "memo"):
        text = str(raw[key]).strip() if raw.get(key) is not None else ""
        if text in _UNREADABLE or "?" in text:
            uncertain.add(key)
        row[key] = text or None

    row["uncertain"] = sorted(uncertain)
    return row


def parse_result(payload):
    """모델 JSON(문자열 또는 dict)에서 행 목록을 만든다."""
    if payload is None:
        raise RecognitionError("인식 결과가 없습니다.")
    if isinstance(payload, (bytes, bytearray)):
        payload = payload.decode("utf-8", "replace")
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except ValueError:
            raise RecognitionError("인식 결과를 해석할 수 없습니다.")
    if isinstance(payload, dict):
        rows = payload.get("rows")
    else:
        rows = payload
    if rows is None:
        raise RecognitionError("인식 결과에 행이 없습니다.")
    if isinstance(rows, dict):
        rows = [rows]
    if not isinstance(rows, (list, tuple)):
        raise RecognitionError("인식 결과 형식이 올바르지 않습니다.")
    return [_make_row(raw) for raw in rows]


__all__ = [
    "RecognitionError",
    "correct_image",
    "recognize_image",
    "parse_result",
    "VALUE_FIELDS",
    "UNCERTAIN_FIELDS",
]
