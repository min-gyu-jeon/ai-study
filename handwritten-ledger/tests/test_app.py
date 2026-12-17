# coding: utf-8
"""웹 API 계약. 로컬 모델 호출만 대체하고 업로드와 엑셀 응답을 검사한다."""
from __future__ import unicode_literals

import unittest
from base64 import b64decode
from io import BytesIO
from unittest.mock import patch

from app import app
from tests.test_ledger import worksheet_cells


PNG = b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
    "+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


class AppTests(unittest.TestCase):
    def setUp(self):
        config = patch.dict(app.config, TESTING=True)
        config.start()
        self.addCleanup(config.stop)
        self.client = app.test_client()
        model = patch("app.recognize_image")
        self.recognize = model.start()
        self.addCleanup(model.stop)
        self.row = dict(date="2025-03-01", item="판매", income=1200,
                        expense=None, uncertain=["income"])
        self.recognize.return_value = [self.row]

    def upload(self, data=PNG, filename="ledger.png", mime="image/png"):
        return self.client.post("/api/recognize", data={
            "image": (BytesIO(data), filename, mime)
        })

    def assert_error(self, response, statuses, pattern):
        self.assertIn(response.status_code, statuses)
        message = response.get_json()["error"]
        self.assertIsInstance(message, str)
        self.assertRegex(message, pattern)

    def test_png_returns_rows_for_review(self):
        response = self.upload()
        self.assertEqual(response.status_code, 200)
        self.recognize.assert_called_once()
        self.assertEqual(response.get_json()["rows"], [self.row])

    def test_invalid_file_rejected_before_recognition(self):
        for filename, mime in (("ledger.txt", "text/plain"),
                               ("ledger.png", "image/png")):
            with self.subTest(filename=filename):
                response = self.upload(b"not an image", filename, mime)
                self.assert_error(response, (400, 415, 422), "이미지|사진|형식|PNG|JPG")
                self.recognize.assert_not_called()

    def test_request_size_limit(self):
        app.config["MAX_CONTENT_LENGTH"] = 1024
        self.assertEqual(self.upload().status_code, 200)
        self.recognize.reset_mock()
        response = self.upload(PNG + b"x" * 1024)
        self.assert_error(response, (413,), "용량|크기|초과|제한")
        self.recognize.assert_not_called()

    def test_recognition_failure_explained(self):
        self.recognize.side_effect = RuntimeError("model offline")
        response = self.upload()
        self.recognize.assert_called_once()
        self.assert_error(response, (500, 502, 503), "인식|모델|다시 시도")

    def test_download_uses_edited_rows(self):
        edited = dict(self.row, item="수정한 판매", income=1750, uncertain=[])
        response = self.client.post("/api/export", json={"rows": [edited]})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype,
                         "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        disposition = response.headers["Content-Disposition"].lower()
        self.assertTrue(disposition.startswith("attachment"))
        self.assertIn(".xlsx", disposition)
        cells = worksheet_cells(response.data)
        self.assertEqual(cells["B2"], edited["item"])
        self.assertEqual(cells["C2"], edited["income"])
        self.recognize.assert_not_called()
