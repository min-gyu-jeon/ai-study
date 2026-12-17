# -*- coding: utf-8 -*-
import unittest

from ledger import add_revision, approve_revision, create_project, summarize


class LedgerTests(unittest.TestCase):
    def project(self, free_count=2, fee=50000):
        return create_project("브랜드 영상", "고객사", free_count, fee)

    def test_charges_start_after_two_free_revisions(self):
        project = self.project()
        for number, expected in enumerate((0, 0, 50000, 50000), start=1):
            with self.subTest(number=number):
                revision = add_revision(project, "자막 변경 {}".format(number))
                self.assertEqual(revision["amount"], expected)
        self.assertEqual(summarize(project)["pending"], 100000)

    def test_no_free_revisions(self):
        project = self.project(free_count=0)
        self.assertEqual(add_revision(project, "색상 조정")["amount"], 50000)

    def test_invalid_fee(self):
        for fee in (-1, "오만원", 1.5):
            with self.subTest(fee=fee), self.assertRaises(ValueError):
                self.project(fee=fee)

    def assert_totals(self, project, pending, approved):
        totals = summarize(project)
        self.assertEqual(totals["pending"], pending)
        self.assertEqual(totals["approved"], approved)

    def test_approval_moves_only_selected_amount(self):
        project = self.project(free_count=0)
        first = add_revision(project, "음악 교체")
        second = add_revision(project, "로고 교체")
        self.assert_totals(project, 100000, 0)
        approve_revision(project, second["id"])
        self.assert_totals(project, 50000, 50000)
        approve_revision(project, first["id"])
        self.assert_totals(project, 0, 100000)

    def test_restore_history_and_approval(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from storage import load_projects, save_projects

        project = self.project(free_count=1)
        add_revision(project, "무료 자막 수정")
        paid = add_revision(project, "배경 교체")
        approve_revision(project, paid["id"])
        add_revision(project, "음량 조정")
        with TemporaryDirectory(dir=".") as directory:
            path = Path(directory) / "projects.json"
            save_projects(path, [project])
            self.assertTrue(path.is_file())
            restored = load_projects(path)
        self.assertEqual(restored, [project])
        self.assert_totals(restored[0], 50000, 50000)
