import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import storage


def job(job_id, root="/p", state="planning"):
    return {"id": job_id, "root": root, "task": "t-" + job_id, "state": state, "events": [], "error": ""}


class StorageTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        patcher = mock.patch.object(storage, "DB_PATH", Path(temp.name) / "sub" / "jobs.db")
        patcher.start()
        self.addCleanup(patcher.stop)
        storage.init()

    def test_save_and_load_roundtrip(self):
        data = job("a")
        data["changes"] = {"한글.py": {"before": None, "after": "x"}}
        storage.save_job(data)
        loaded = storage.load_job("a")
        self.assertEqual(loaded["changes"], data["changes"])
        self.assertGreater(loaded["updated"], 0)
        data["state"] = "done"
        storage.save_job(data)
        self.assertEqual(storage.load_job("a")["state"], "done")

    def test_missing_job(self):
        with self.assertRaisesRegex(ValueError, "찾을 수 없"):
            storage.load_job("nope")

    def test_list_jobs_by_root_newest_first(self):
        for i in range(35):
            data = job(f"j{i:02d}")
            data["created"] = float(i)
            storage.save_job(data)
        storage.save_job(job("other", root="/q"))
        listed = storage.list_jobs("/p")
        self.assertEqual(len(listed), 30)
        self.assertEqual(listed[0]["id"], "j34")
        self.assertEqual(set(listed[0]), {"id", "task", "state", "created", "updated", "rolled_back", "changed"})
        self.assertFalse(listed[0]["rolled_back"])
        self.assertEqual(listed[0]["changed"], 0)
        self.assertEqual([j["id"] for j in storage.list_jobs("/q")], ["other"])

    def test_init_marks_interrupted_jobs_failed(self):
        active = job("run", state="plan_approval")
        active["spans"] = [{"start": 1, "end": None}, {"start": 0, "end": 1}]
        storage.save_job(active)
        storage.save_job(job("ok", state="done"))
        storage.init()
        self.assertEqual(storage.load_job("run")["state"], "failed")
        self.assertIn("재시작", storage.load_job("run")["error"])
        self.assertEqual(storage.load_job("ok")["state"], "done")
        self.assertEqual([span["end"] for span in storage.load_job("run")["spans"]],
                         [active["updated"], 1])

    def test_lock_is_exclusive_across_processes(self):
        storage.acquire()
        command = [sys.executable, "-c",
                   "import storage, sys; storage.DB_PATH = sys.argv[1]; storage.acquire()",
                   str(storage.DB_PATH)]
        result = subprocess.run(command, capture_output=True, text=True, timeout=3)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("다른 Duet 서버가 이미 실행 중입니다.", result.stderr)

    def test_concurrent_writes(self):
        errors = []

        def worker(n):
            try:
                for i in range(20):
                    storage.save_job(job(f"t{n}-{i}"))
            except Exception as exc:  # pragma: no cover - 실패 시 내용 확인용
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(n,)) for n in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.assertEqual(len(storage.list_jobs("/p")), 30)


if __name__ == "__main__":
    unittest.main()
