import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import workflow as wf


class PlanTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.board = wf.Board(Path(tmp.name)/"plans.db")
        self.draft = self.board.create(dict(question="함수를 구현해줘"))

    def finish(self, plan):
        for _ in range(500):
            if self.board.current is None:
                return self.board.get(plan["id"])
            time.sleep(.01)
        self.fail("계획이 종료되지 않았습니다.")

    def test_approval(self):
        with patch("team.ollama", return_value="완료") as call:
            plan = self.board.change("save", self.draft)
            call.assert_not_called()
            with self.assertRaises(ValueError):
                self.board.change("approve", self.draft)
            self.board.change("approve", plan)
            result = self.finish(plan)
            self.assertEqual(result["status"], "완료")
            self.assertIn("완료", call.call_args.args[2])
            self.assertEqual(call.call_count, 3)
            with self.assertRaises(ValueError):
                self.board.change("approve", plan)
            copy = self.board.change("copy", result)
            self.assertNotEqual(copy["id"], plan["id"])
            self.assertNotIn("answer", copy["nodes"][0])

    def test_reject_cycle_and_cloud(self):
        self.draft["nodes"][0]["deps"] = [3]
        with self.assertRaises(ValueError):
            self.board.change("save", self.draft)
        self.draft["nodes"][0].update(deps=[], model="Codex")
        with self.assertRaises(ValueError):
            self.board.change("save", self.draft)

    def test_independent_and_failed(self):
        nodes = [wf.agent("assistant",1,[]), wf.agent("researcher",2,[]), wf.agent("reviewer",3,[1,2])]
        plan = self.board.change("save", dict(self.draft, nodes=nodes))
        barrier = threading.Barrier(2)
        def answer(model, *args):
            barrier.wait(timeout=2)
            if model == "qwen3:4b":
                raise ValueError("모델 오류")
            return "ok"
        with patch("team.ollama", side_effect=answer):
            self.board.change("approve",plan)
            self.assertEqual([n["state"] for n in self.finish(plan)["nodes"]],["완료","오류","중단"])

    def test_codex_draft(self):
        with patch("team.codex_text", return_value='[{"role":"assistant","task":"요약해줘","deps":[]}]') as call:
            plan = self.board.create(dict(question="요약", codex=True))
            self.assertEqual(plan["nodes"][-1]["deps"], [1])
            self.assertEqual(plan["nodes"][0]["task"],"요약해줘")
            call.assert_called_once()

    def test_check_only(self):
        with patch("team.ollama", side_effect=["```python\nif\n```", "```python\nraise SystemExit()\n```"]) as call:
            logs = []
            wf.perform(wf.agent("developer",1,[]),"수정","pass",{},"",True,logs.append,threading.Event())
            self.assertEqual(call.call_count,2)
            self.assertIn("통과",logs[-1])

    def test_stop(self):
        gate=threading.Event()
        ready=threading.Event()
        def model(*args):
            ready.set()
            gate.wait(2)
            return "ok"
        with patch("team.ollama", side_effect=model) as call:
            self.board.change("approve",self.draft)
            self.assertTrue(ready.wait(1))
            self.board.change("stop",self.draft)
            gate.set()
            self.assertEqual(self.finish(self.draft)["status"], "중단")
            call.assert_called_once()
