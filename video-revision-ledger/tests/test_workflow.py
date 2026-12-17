# -*- coding: utf-8 -*-
"""계약 등록부터 재실행 후 다음 수정까지 확인한다."""
import unittest


class WorkflowTests(unittest.TestCase):
    def test_approve_after_reload_and_continue_contract(self):
        from ledger import add_revision, approve_revision, create_project
        from storage import load_projects, save_projects
        from pathlib import Path
        from tempfile import TemporaryDirectory

        project = create_project("브랜드 영상", "고객사", 2, 50000)
        for request in ("자막 교정", "색상 조정"):
            self.assertEqual(add_revision(project, request)["amount"], 0)
        paid = add_revision(project, "음악 교체")
        self.assertEqual(paid["amount"], 50000)
        self.assert_totals(project, 50000, 0)

        with TemporaryDirectory(dir=".") as directory:
            path = Path(directory) / "projects.json"
            save_projects(path, [project])
            pending, = load_projects(path)
            self.assertEqual(pending, project)
            self.assert_totals(pending, 50000, 0)

            approve_revision(pending, paid["id"])
            self.assert_totals(pending, 0, 50000)
            save_projects(path, [pending])
            restored, = load_projects(path)
            self.assertEqual(restored, pending)
            self.assert_totals(restored, 0, 50000)

            following = add_revision(restored, "로고 교체")
            self.assertNotEqual(following["id"], paid["id"])
            self.assertEqual(following["amount"], 50000)
            self.assert_totals(restored, 50000, 50000)

    def assert_totals(self, project, pending, approved):
        from ledger import summarize
        totals = summarize(project)
        self.assertEqual(totals["pending"], pending)
        self.assertEqual(totals["approved"], approved)
