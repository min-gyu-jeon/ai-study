import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import projects
import runner


class RunnerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        patcher = patch.object(projects, "ROOT", self.root)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.project = self.root/"demo"
        self.project.mkdir()

    def target(self, file, content):
        (self.project/file).write_text(content)
        target = dict(project="demo", file=file, cell=0)
        target["version"] = projects.load(target)[3]["version"]
        return target

    def test_saved_version(self):
        target = self.target("demo.py", "print(1)")
        change = projects.compare(target, "print(2)")
        saved = projects.approve(change["token"], self.root/"backups")
        with self.assertRaises(ValueError):
            runner.source_for(target)
        target["version"] = saved["version"]
        with patch("runner.run_python", return_value=dict(ok=True, code=0, output="2")) as run:
            report = runner.verify(target, self.root/"runs")
            run.assert_called_once_with("print(2)")
            self.assertEqual(json.loads(Path(report["log"]).read_text())["target"], target)

    def test_selected_code_only(self):
        target = self.target("demo.ipynb", json.dumps({"cells":[
            dict(cell_type="markdown", source=["example"]),
            dict(cell_type="code", source=["print(3)"])]}))
        with self.assertRaises(ValueError):
            runner.source_for(target)
        target["cell"] = 1
        self.assertEqual(runner.source_for(target), "print(3)")

    def test_reject_non_python_and_missing_version(self):
        target = self.target("demo.md", "print(1)")
        with self.assertRaises(ValueError):
            runner.source_for(target)
        target = self.target("demo.py", "print(1)")
        del target["version"]
        with self.assertRaises(ValueError):
            runner.source_for(target)
