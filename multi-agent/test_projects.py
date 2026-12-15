import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import projects
import web


class ProjectTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        root = patch.object(projects, "ROOT", self.root)
        root.start()
        self.addCleanup(root.stop)
        self.file = self.root/"example"/"main.py"
        self.file.parent.mkdir()
        self.file.write_text("x = 1\n")
        self.target = dict(project="example", file="main.py")
        self.target["version"] = projects.load(self.target)[3]["version"]

    def test_approval(self):
        change = projects.compare(self.target, "x = 2\n")
        self.assertEqual(self.file.read_text(), "x = 1\n")
        self.assertIn("+x = 2", change["diff"])
        result = projects.approve(change["token"], self.root/"backups")
        self.assertEqual(Path(result["backup"]).read_text(), "x = 1\n")
        self.assertEqual(self.file.read_text(), "x = 2\n")
        with self.assertRaises(ValueError):
            projects.approve(change["token"], self.root)

    def test_stale(self):
        change = projects.compare(self.target, "x = 3")
        self.file.write_text("user edits")
        with self.assertRaises(ValueError):
            projects.approve(change["token"], self.root)
        self.assertEqual(self.file.read_text(), "user edits")

    def test_paths(self):
        (self.file.parent/"link.py").symlink_to(self.file)
        for file in ("link.py", "../main.py", ".env", "/etc/passwd"):
            with self.assertRaises(ValueError):
                projects.load(dict(project="example", file=file))

    def test_notebook(self):
        path = self.file.with_suffix(".ipynb")
        cell = dict(source=["old"], cell_type="code", outputs=[{"text":"log"}])
        raw = json.dumps(dict(cells=[cell,cell]), indent=2)
        path.write_text(raw)
        target = dict(project="example", file=path.name, cell=1)
        change = projects.compare(target, "new")
        projects.approve(change["token"], self.root/"backups")
        self.assertEqual(json.loads(path.read_text())["cells"][0], cell)
        self.assertEqual(json.loads(path.read_text())["cells"][1]["source"], ["new"])
        self.assertEqual(path.read_text().count("log"), 2)

    def test_proposal(self):
        turn = dict(question="바꿔줘", codex=False, steps=[], target=self.target, propose=True)
        with patch.object(web, "DATA", self.root), patch("team.local", return_value="x = 2") as local:
            web.execute(dict(id="test.json", turns=[turn]), projects.attachment(self.target))
        self.assertIn("x = 1", local.call_args_list[0].args[1])
        self.assertEqual([step["role"] for step in turn["steps"]], ["developer", "reviewer"])
        self.assertEqual(self.file.read_text(), "x = 1\n")

    def test_auto_context(self):
        (self.file.parent/'secrets.py').write_text('private')
        (self.file.parent/'link.py').symlink_to(self.file)
        (self.file.parent/'.hidden.py').write_text('private')
        (self.file.parent/'config.py').write_text('password="sensitive"')
        self.file.write_text('a = 0\n'*4000+'def special_marker(): pass\n')
        hits = projects.search('example','special_marker')
        self.assertEqual(len(hits),1)
        self.assertIn('def special_marker',hits[0]['excerpt'])
        self.assertLessEqual(len(hits[0]['excerpt']),3800)
        with self.assertRaises(ValueError):
            projects.search('../example','question')

    def test_auto_edit(self):
        hits = projects.search('example','main.py 변경')
        answer = json.dumps([dict(file='main.py',old='x = 1',new='x = 2')])
        turn = dict(question='변경',codex=False,steps=[],target=None,propose=True)
        with patch.object(web,'DATA',self.root),patch('team.local',return_value=answer):
            web.execute(dict(id='test.json',turns=[turn]),matches=hits)
        self.assertEqual(turn['drafts'][0]['draft'],'x = 2\n')
        self.assertEqual(self.file.read_text(),'x = 1\n')
        self.assertFalse(projects.proposals(hits,answer.replace('main.py','other.py')))
        self.file.write_text('changed')
        with self.assertRaises(ValueError):
            projects.proposals(hits,answer)

    def test_edit_fences(self):
        hits = projects.search('example','main.py')
        answer = json.dumps([dict(file='main.py',old='x = 1',new='x = "```"')])
        for lang in ('json',''):
            wrapped = '```'+lang+'\n'+answer+'\n```'
            self.assertEqual(projects.proposals(hits,wrapped)[0]['draft'],'x = "```"\n')
        for invalid in [None, 'bad', '```json\n'+answer]:
            self.assertEqual(projects.proposals(hits,invalid),[])

    def test_batch_and_undo(self):
        other = self.file.with_suffix('.md')
        other.write_text('old')
        drafts = [dict(target=self.target,draft='x = 3\n'),
                  dict(target=dict(project='example',file='main.md',version=projects.hashlib.sha256(b'old').hexdigest()),draft='new')]
        backup = self.root/'backups'
        records = projects.apply_batch(drafts,backup)
        self.assertEqual(other.read_text(),'new')
        self.assertEqual(self.file.read_text(),'x = 3\n')
        other.write_text('newer')
        with self.assertRaises(ValueError):
            projects.undo_batch(records,backup)
        self.assertEqual(self.file.read_text(),'x = 3\n')
        other.write_text('new')
        projects.undo_batch(records,backup)
        self.assertEqual(self.file.read_text(),'x = 1\n')
        self.assertEqual(other.read_text(),'old')

    def test_batch_failure(self):
        other = self.file.with_suffix('.md')
        other.write_text('old')
        drafts = [dict(target=self.target,draft='x = 3\n'),
                  dict(target=dict(project='example',file='main.md',version=projects.hashlib.sha256(b'old').hexdigest()),draft='new')]
        replace = Path.replace
        def fail(path,dest):
            if dest==other:
                raise OSError('write failed')
            return replace(path,dest)
        with patch.object(Path,'replace',fail),self.assertRaises(OSError):
            projects.apply_batch(drafts,self.root/'backups')
        self.assertEqual(self.file.read_text(),'x = 1\n')
        drafts[0]['draft']='x = ('
        with self.assertRaises(ValueError):
            projects.apply_batch(drafts,self.root/'backups')
        self.assertEqual(other.read_text(),'old')

    def test_auto_save(self):
        hits = projects.search('example','main.py')
        answer = json.dumps([dict(file='main.py',old='x = 1',new='x = 2')])
        turn = dict(question='변경',codex=False,steps=[],target=None,propose=True,auto=True)
        with patch.object(web,'DATA',self.root),patch('team.local',return_value=answer):
            web.execute(dict(id='test.json',turns=[turn]),matches=hits)
        self.assertTrue(turn['applied'])
        self.assertEqual(self.file.read_text(),'x = 2\n')
