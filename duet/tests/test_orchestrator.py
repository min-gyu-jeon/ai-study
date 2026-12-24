import json
from pathlib import Path
import subprocess
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import agents
import orchestrator
import storage
import workspace


class OrchestratorTests(unittest.TestCase):
    team = [{"name": name, "provider": "mock", "model": ""} for name in ("A", "B")]

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "project"
        self.root.mkdir()
        db = patch.object(storage, "DB_PATH", Path(temp.name) / "jobs.db")
        db.start()
        self.addCleanup(db.stop)
        self.addCleanup(agents.set_mock, None)
        storage.init()
        self.calls = []
        self.addCleanup(self.wait_idle)

    def wait_idle(self):
        deadline = time.monotonic() + 5
        while orchestrator.busy() and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertFalse(orchestrator.busy())

    def launch(self, override=None, command="", team=None, **kwargs):
        def mock(agent, prompt):
            role = prompt.splitlines()[0].split()[-1]
            self.calls.append((role, agent["name"], prompt))
            if override:
                response = override(role, prompt)
                if response is not None:
                    return response if isinstance(response, str) else json.dumps(response)
            responses = {
                "plan": {"steps": [{"id": "s1", "agent": "B", "title": "작성",
                                    "files": ["result.txt"]}]},
                "work": self.work("good"),
                "review": {"ok": True, "issues": []},
            }
            return json.dumps(responses[role])

        agents.set_mock(mock)
        job_id = orchestrator.start(str(self.root), "파일 작성", team or self.team, command, **kwargs)
        self.addCleanup(lambda: orchestrator.cancel(job_id) if orchestrator.busy() else None)
        return job_id

    def wait_for_approval(self, job_id, round_number=0):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and orchestrator.busy():
            job = storage.load_job(job_id)
            if job["state"] == "approval" and job["approval"]["round"] == round_number:
                return job
            time.sleep(0.01)
        self.fail(f"작업이 {round_number}차 검증 승인 대기 상태에 도달하지 않았습니다.")

    def approve_round(self, job_id, round_number=0):
        job = self.wait_for_approval(job_id, round_number)
        orchestrator.approve(job_id)
        return job["approval"]

    @staticmethod
    def work(content, path="result.txt"):
        return {"files": [{"path": path, "content": content}], "summary": "작성 완료"}

    def finish(self, job_id, state="done"):
        self.wait_idle()
        job = storage.load_job(job_id)
        self.assertEqual(job["state"], state, job["error"])
        return job

    def wait_for_plan(self, job_id, title):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and orchestrator.busy():
            job = storage.load_job(job_id)
            if job["state"] == "plan_approval" and job["steps"][0]["title"] == title:
                return job
            time.sleep(0.01)
        self.fail("계획 확인 대기 상태에 도달하지 않았습니다.")

    def test_plan_revision_parent_and_spans(self):
        parent = self.launch()
        self.finish(parent)
        orchestrator.rollback(parent)

        def override(role, prompt):
            data = json.loads(prompt.splitlines()[-1])
            self.assertIn("작성 완료", data["parent"])
            if role == "plan" and data["note"]:
                self.assertEqual(data["note"], "제목 수정")
                self.assertEqual(data["previous_plan"]["steps"][0]["title"], "작성")
                return {"steps": [{"id": "s2", "agent": "B", "title": "수정된 계획",
                                   "files": ["result.txt"]}]}

        job_id = self.launch(override, confirm_plan=True, parent=parent)
        self.wait_for_plan(job_id, "작성")
        self.assertFalse((self.root / "result.txt").exists())
        orchestrator.revise(job_id, "제목 수정")
        self.wait_for_plan(job_id, "수정된 계획")
        orchestrator.approve(job_id)
        job = self.finish(job_id)
        self.assertEqual([span["kind"] for span in job["spans"]],
                         ["plan", "approval", "plan", "approval", "work", "review"])
        self.assertTrue(all(span["end"] >= span["start"] for span in job["spans"]))
        orchestrator.delete(parent)
        with self.assertRaises(ValueError):
            storage.load_job(parent)
        self.assertEqual((self.root / "result.txt").read_text(), "good")

    def test_cancel_blocks_plan_decisions(self):
        job_id = self.launch(confirm_plan=True)
        self.wait_for_plan(job_id, "작성")
        orchestrator.cancel(job_id)
        with self.assertRaises(ValueError):
            orchestrator.approve(job_id)
        with self.assertRaises(ValueError):
            orchestrator.revise(job_id, "다시 계획")
        job = self.finish(job_id, "cancelled")
        self.assertTrue(all(span["end"] is not None for span in job["spans"]))
        self.assertFalse((self.root / "result.txt").exists())

    def test_review_reports_truncated_diff(self):
        job_id = self.launch(lambda role, _: self.work("한" * 51_000) if role == "work" else None)
        self.finish(job_id)
        review = next(prompt for role, _, prompt in self.calls if role == "review")
        data = json.loads(review.splitlines()[-1])
        self.assertTrue(data["diff_truncated"])
        self.assertLessEqual(len(data["diff"].encode()), 150_000)

    def test_patch_applies_to_git_repository(self):
        cases = {
            "한글 파일.txt": ("첫 줄\n끝", "첫 줄\n변경"),
            "new.txt": (None, "new\n"),
            "deleted.txt": ("old", None),
            "new empty.txt": (None, ""),
            "deleted empty.txt": ("", None),
            "empty now.txt": ("old\n", ""),
            "crlf.txt": ("old\r\n", "new\r\n"),
            "unicode separator.txt": ("first\u2028last", "first\u2028changed"),
        }
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        changes = {}
        for path, (before, after) in cases.items():
            if before is not None:
                (self.root / path).write_bytes(before.encode())
            changes[path] = {"before": before, "after": after}
        storage.save_job({"id": "patch", "root": str(self.root), "state": "done", "changes": changes})
        subprocess.run(["git", "apply"], input=orchestrator.patch("patch").encode(),
                       cwd=self.root, check=True, capture_output=True)
        for path, (_, after) in cases.items():
            actual = self.root / path
            if after is None:
                self.assertFalse(actual.exists(), path)
            else:
                self.assertEqual(actual.read_bytes(), after.encode())

    def test_rollback_can_retry_after_write_failure(self):
        changes = {name: {"before": "old", "after": "new"} for name in ("a", "b")}
        storage.save_job({"id": "old", "root": str(self.root), "state": "done",
                          "changes": changes, "events": []})
        for name in changes:
            (self.root / name).write_text("new")
        write = workspace.write_file

        def fail(root, path, old, new):
            if path == "a":
                raise ValueError("쓰기 실패")
            write(root, path, old, new)

        with patch("workspace.write_file", side_effect=fail), self.assertRaisesRegex(ValueError, "쓰기 실패"):
            orchestrator.rollback("old")
        self.assertEqual((self.root / "b").read_text(), "new")
        self.assertFalse(storage.load_job("old").get("rolled_back", False))
        orchestrator.rollback("old")
        self.assertTrue(storage.load_job("old")["rolled_back"])
        with self.assertRaisesRegex(ValueError, "이미 되돌린"):
            orchestrator.rollback("old")

    def test_happy_path_and_rollback(self):
        (self.root / "AGENTS.md").write_text("Use a consistent format.", encoding="utf-8")
        (self.root / "result.txt").write_text("original", encoding="utf-8")

        def override(role, prompt):
            if role == "plan":
                self.assertIn("Use a consistent format.", prompt)
                return {"steps": [{"id": "s1", "agent": "B", "title": "작성",
                                   "files": ["result.txt", "new.txt"]}]}
            if role == "work":
                work = self.work("good")
                work["files"].append({"path": "new.txt", "content": "new"})
                return work

        job_id = self.launch(override, command="test -f new.txt")
        self.approve_round(job_id)
        job = self.finish(job_id)
        self.assertEqual([(role, name) for role, name, _ in self.calls],
                         [("plan", "A"), ("work", "B"), ("review", "A")])
        self.assertEqual(job["checks"][0]["code"], 0)
        self.assertEqual((self.root / "result.txt").read_text(), "good")
        self.assertEqual(job["changes"]["result.txt"]["before"], "original")
        orchestrator.rollback(job_id)
        self.assertEqual((self.root / "result.txt").read_text(), "original")
        self.assertFalse((self.root / "new.txt").exists())

    def test_checks_fail_then_pass(self):
        def override(role, prompt):
            if role == "plan":
                return {"steps": [{"id": "s1", "agent": "B", "title": "작성",
                                   "files": ["result.txt", "unchanged.txt"]}]}
            if role == "work":
                if sum(call[0] == "work" for call in self.calls) == 1:
                    work = self.work("bad")
                    work["files"].append({"path": "unchanged.txt", "content": "same"})
                    return work
                self.assertIn("check-failed", prompt)

        job_id = self.launch(override, command=(
            '[ "$(cat result.txt)" = good ] || { echo check-failed; exit 3; }'
        ))
        first = self.approve_round(job_id)
        self.assertEqual(first, {"files": ["result.txt", "unchanged.txt"], "risky": [], "round": 0})
        second = self.wait_for_approval(job_id, 1)
        self.assertEqual(second["approval"], {"files": ["result.txt"], "risky": [], "round": 1})
        self.assertEqual(len(second["checks"]), 1)
        orchestrator.approve(job_id)
        job = self.finish(job_id)
        self.assertEqual([check["code"] for check in job["checks"]], [3, 0])
        self.assertEqual(job["repairs"], 1)
        self.assertEqual(job["changes"]["result.txt"], {"before": None, "after": "good"})

    def test_review_rejects_then_passes(self):
        def override(role, prompt):
            if role == "review" and sum(call[0] == "review" for call in self.calls) == 1:
                return {"ok": False, "issues": ["needs-fix"]}
            if role == "work" and sum(call[0] == "work" for call in self.calls) == 2:
                self.assertIn("needs-fix", prompt)
                return self.work("fixed")

        job = self.finish(self.launch(override))
        self.assertEqual([review["ok"] for review in job["reviews"]], [False, True])
        self.assertEqual((self.root / "result.txt").read_text(), "fixed")

    def test_out_of_scope_path_rejected(self):
        def override(role, prompt):
            if role == "work":
                return self.work("bad", "other.txt")

        job = self.finish(self.launch(override), "failed")
        self.assertIn("배정 범위", job["error"])
        self.assertEqual(job["steps"][0]["status"], "failed")
        self.assertFalse((self.root / "other.txt").exists())

    def test_bad_json_retried(self):
        def override(role, prompt):
            if role == "plan" and len(self.calls) == 1:
                return "bad JSON"

        self.finish(self.launch(override))
        self.assertEqual([role for role, _, _ in self.calls], ["plan", "plan", "work", "review"])
        self.assertIn("이전 응답 오류", self.calls[1][2])

    def test_cancel_and_busy_rejection(self):
        entered = threading.Event()
        release = threading.Event()

        def override(role, prompt):
            if role == "work":
                entered.set()
                if not release.wait(4):
                    raise RuntimeError("mock synchronization timed out")

        job_id = self.launch(override)
        try:
            self.assertTrue(entered.wait(2))
            with self.assertRaisesRegex(ValueError, "진행 중"):
                orchestrator.start(str(self.root), "두 번째 작업", self.team, "")
            with self.assertRaisesRegex(ValueError, "진행 중"):
                orchestrator.rollback(job_id)
            orchestrator.cancel(job_id)
        finally:
            release.set()
        self.finish(job_id, "cancelled")
        self.assertEqual([role for role, _, _ in self.calls], ["plan", "work"])

    def test_rollback_rejects_external_changes(self):
        job_id = self.launch()
        self.finish(job_id)
        path = self.root / "result.txt"
        path.write_text("external")
        with self.assertRaisesRegex(ValueError, "외부 변경"):
            orchestrator.rollback(job_id)
        self.assertEqual(path.read_text(), "external")

    def test_truncated_files_are_shared_fairly_and_cannot_be_written(self):
        for path in ("result.txt", "second.txt"):
            (self.root / path).write_text("x" * 100_000, encoding="utf-8")

        def override(role, prompt):
            if role == "plan":
                return {"steps": [{"id": "s1", "agent": "B", "title": "작성",
                                   "files": ["result.txt", "second.txt"]}]}
            if role == "work":
                payload = json.JSONDecoder().raw_decode(prompt[prompt.index("\n{") + 1:])[0]
                self.assertEqual(set(payload["truncated_files"]), {"result.txt", "second.txt"})
                self.assertEqual([len(value) for value in payload["file_contents"].values()],
                                 [75_000, 75_000])
                return self.work(None, "second.txt")

        job = self.finish(self.launch(override), "failed")
        self.assertIn("파일이 커서 전체 내용을 전달하지 못했습니다 · second.txt", job["error"])
        self.assertEqual(job["changes"], {})
        self.assertEqual((self.root / "second.txt").read_text(), "x" * 100_000)

    def test_interrupted_write_is_recorded_and_can_be_rolled_back(self):
        path = self.root / "result.txt"
        path.write_text("original", encoding="utf-8")
        write_file = workspace.write_file

        def write_then_interrupt(root, rel, old, new):
            job_id = storage.list_jobs(root)[0]["id"]
            persisted = storage.load_job(job_id)["changes"][rel]
            self.assertEqual(persisted["before"], "original")
            self.assertEqual(persisted["after"], "original")
            write_file(root, rel, old, new)
            raise SystemExit("중단 테스트")

        with patch.object(workspace, "write_file", side_effect=write_then_interrupt):
            job_id = self.launch()
            job = self.finish(job_id, "failed")
        self.assertIn("중단 테스트", job["error"])
        self.assertEqual(path.read_text(), "good")
        orchestrator.rollback(job_id)
        self.assertEqual(path.read_text(), "original")

    def test_formatter_changes_are_saved_and_available_for_repair(self):
        def override(role, prompt):
            if role == "review":
                first = sum(call[0] == "review" for call in self.calls) == 1
                if first:
                    self.assertIn("formatted", prompt)
                return {"ok": not first, "issues": ["repair"] if first else []}
            if role == "work" and sum(call[0] == "work" for call in self.calls) == 2:
                self.assertIn('"result.txt": "formatted"', prompt)
                return self.work("fixed")

        command = 'if [ "$(cat result.txt)" = good ]; then printf formatted > result.txt; fi'
        job_id = self.launch(override, command=command)
        self.approve_round(job_id)
        self.approve_round(job_id, 1)
        job = self.finish(job_id)
        self.assertEqual(job["repairs"], 1)
        self.assertEqual(job["changes"]["result.txt"], {"before": None, "after": "fixed"})
        self.assertIn("검증 명령이 파일을 수정함 · result.txt", [event[2] for event in job["events"]])
        orchestrator.rollback(job_id)
        self.assertFalse((self.root / "result.txt").exists())

    def test_cancel_interrupts_running_check(self):
        job_id = self.launch(command="touch checking; sleep 30")
        self.approve_round(job_id)
        deadline = time.monotonic() + 3
        while not (self.root / "checking").exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        started = (self.root / "checking").exists()
        orchestrator.cancel(job_id)
        self.assertTrue(started)
        job = self.finish(job_id, "cancelled")
        self.assertEqual(len(job["checks"]), 1)
        self.assertEqual(job["reviews"], [])

    def test_check_waits_for_approval_and_reports_risky_files(self):
        def override(role, prompt):
            if role == "plan":
                return {"steps": [{"id": "s1", "agent": "B", "title": "작성",
                                   "files": ["tests/conftest.py", "Makefile", "note.txt"]}]}
            if role == "work":
                return {"files": [{"path": path, "content": "content"}
                                  for path in ("tests/conftest.py", "Makefile", "note.txt")],
                        "summary": "작성 완료"}

        marker = self.root / "checked"
        job_id = self.launch(override, command="touch checked")
        waiting = self.wait_for_approval(job_id)
        self.assertEqual(waiting["approval"], {
            "files": ["tests/conftest.py", "Makefile", "note.txt"],
            "risky": ["tests/conftest.py", "Makefile"], "round": 0,
        })
        self.assertFalse(marker.exists())
        self.assertEqual(waiting["checks"], [])
        with self.assertRaisesRegex(ValueError, "승인 대기 중인 작업이 아닙니다"):
            orchestrator.approve("other-job")
        orchestrator.approve(job_id)
        job = self.finish(job_id)
        self.assertTrue(marker.exists())
        self.assertIsNone(job["approval"])
        events = [event[2] for event in job["events"]]
        self.assertLess(events.index("검증 전 승인 대기"), events.index("사용자가 검증을 승인함"))
        self.assertLess(events.index("사용자가 검증을 승인함"), events.index("검사 시작"))

    def test_cancel_during_approval(self):
        job_id = self.launch(command="touch checked")
        self.wait_for_approval(job_id)
        orchestrator.cancel(job_id)
        job = self.finish(job_id, "cancelled")
        self.assertIsNone(job["approval"])
        self.assertEqual(job["checks"], [])
        self.assertFalse((self.root / "checked").exists())

    def test_approve_rejects_finished_job_without_check(self):
        job_id = self.launch()
        job = self.finish(job_id)
        self.assertIsNone(job["approval"])
        self.assertNotIn("검증 전 승인 대기", [event[2] for event in job["events"]])
        with self.assertRaisesRegex(ValueError, "승인 대기 중인 작업이 아닙니다"):
            orchestrator.approve(job_id)

    def test_is_risky(self):
        for path in ("tests/conftest.py", "build/Makefile", "build/GNUmakefile", "bin/run.sh",
                     "bin/run.bash", "lib/start.pth", "build/rules.mk", "build/Dockerfile"):
            with self.subTest(path=path):
                self.assertTrue(orchestrator.is_risky(path))
        for path in ("conftest.py.txt", "docs/Makefile/notes.txt", "main.py"):
            with self.subTest(path=path):
                self.assertFalse(orchestrator.is_risky(path))
