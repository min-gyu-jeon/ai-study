import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import team
import web


class RoutingTests(unittest.TestCase):
    def test_local(self):
        cases = {"안녕": ["assistant"], "CNN이 뭐야?": ["researcher"],
                 "PyTorch 코드를 작성해줘": ["developer", "reviewer"],
                 "이 코드 오류를 찾아줘": ["reviewer", "developer"],
                 "코드 검토해줘": ["reviewer"]}
        for question, roles in cases.items():
            with self.subTest(question=question), patch("team.manager") as manager, \
                    patch("team.local", return_value="결과") as local:
                team.run_team(question, False, lambda *args: None)
                self.assertEqual([c.args[0] for c in local.call_args_list], roles)
                manager.assert_not_called()
                if len(roles) > 1:
                    self.assertIn("결과", local.call_args.args[1])

    def test_web(self):
        for choice in ("build", "bad route"):
            with tempfile.TemporaryDirectory() as tmp, patch.object(web, "DATA", Path(tmp)), \
                    patch("team.manager", side_effect=[choice, "최종"]) as manager, \
                    patch("team.local", return_value="로컬 결과"):
                turn = dict(question="코드 작성", steps=team.steps_for(["plan"]), codex=True)
                old = dict(question="이전", codex=False, steps=[dict(answer="참고")])
                web.execute(dict(id="test.json", turns=[old, turn]))
                steps = json.loads((Path(tmp)/"test.json").read_text())["turns"][-1]["steps"]
                self.assertEqual([s["role"] for s in steps], ["plan", "developer", "reviewer", "final"])
                self.assertTrue(all(s["state"] == "완료" for s in steps))
                self.assertIn("참고", manager.call_args.args[1])
                self.assertIn("로컬 결과", manager.call_args.args[1])

    def test_manager_choice(self):
        with patch("team.manager", side_effect=["review", "최종"]), patch("team.local", return_value="결과") as local:
            team.run_team("안녕", True, lambda *args: None)
            self.assertEqual(local.call_args.args[0], "reviewer")

    def test_prompts(self):
        for role in team.AGENTS:
            self.assertIn(team.PROMPT.read_text().strip(), team.instructions(role))
