import unittest
import tempfile
import json
from pathlib import Path
from unittest.mock import patch

from backend import main
from automation import projects


class StudioTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root=Path(temp.name)
        self.file=root/'demo'/'app.py'
        self.file.parent.mkdir()
        self.file.write_text('count = 1\n')
        for p in [patch.object(main,'DATA',root),patch.object(projects,'ROOT',root)]:
            p.start()
            self.addCleanup(p.stop)
        main.initialize()

    def run_edit(self,auto=False,review='[승인]',change='count = 2',final='approve'):
        job=dict(id='demo',time=1,title='count 변경',mode='수정안',project='demo',
                 route=[5],models=['test']*6,auto=auto,answers=[],state='진행 중')
        answer=json.dumps([dict(file='app.py',old='count = 1',new=change)])
        with patch.object(main.manager,'decide',side_effect=[('edit','지시'),(final,'최종')]), \
             patch.object(main.team,'models',return_value=['test']), \
             patch.object(main.team,'ask',side_effect=['기획',answer,answer if change.endswith('(') else review]):
            main.execute(job,projects.search('demo','app.py'))
        return main.detail('demo')

    def test_manual(self):
        job=self.run_edit()
        self.assertEqual(job['state'],'검토 대기')
        self.assertEqual(self.file.read_text(),'count = 1\n')
        self.assertEqual(main.change('demo','apply')['state'],'적용 완료')
        self.assertEqual(self.file.read_text(),'count = 2\n')
        self.assertNotIn('records',main.detail('demo'))
        main.change('demo','undo')
        self.assertEqual(self.file.read_text(),'count = 1\n')

    def test_auto(self):
        self.assertEqual(self.run_edit(True)['state'],'적용 완료')
        self.assertEqual(self.file.read_text(),'count = 2\n')
        self.file.write_text('count = 3\n')
        with self.assertRaises(main.HTTPException):
            main.change('demo','undo')
        self.assertEqual(self.file.read_text(),'count = 3\n')

    def test_review(self):
        self.assertEqual(self.run_edit(True,'[보류]')['state'],'보류')
        self.assertEqual(self.file.read_text(),'count = 1\n')

    def test_syntax(self):
        self.assertEqual(self.run_edit(True,change='count = (')['state'],'오류')
        self.assertEqual(self.file.read_text(),'count = 1\n')

    def test_scope(self):
        with self.assertRaises(ValueError):
            projects.search('../demo','count')
        (self.file.parent/'link.py').symlink_to(self.file)
        self.assertEqual(len(projects.search('demo','count')),1)

    def test_codex_hold(self):
        self.assertEqual(self.run_edit(True,final='hold')['state'],'보류')
        with self.assertRaises(main.HTTPException):
            main.change('demo','apply')
        self.assertEqual(self.file.read_text(),'count = 1\n')

    def test_codex_failure(self):
        job=dict(id='demo',time=1,title='test',mode='질문',project='',route=[5],models=['test']*6,answers=[])
        with patch.object(main.manager,'decide',side_effect=ValueError('offline')),patch.object(main.team,'ask') as local:
            main.execute(job,[])
            self.assertEqual(job['state'],'오류')
            local.assert_not_called()

    def test_direct(self):
        job=dict(id='demo',time=1,title='test',mode='질문',project='',route=[5],models=['test']*6,answers=[])
        with patch.object(main.manager,'decide',return_value=('direct','직접 답변')),patch.object(main.team,'ask') as local:
            main.execute(job,[])
            self.assertEqual(job['final'],'직접 답변')
            local.assert_not_called()

    def test_failed_final_cannot_save(self):
        job=dict(id='demo',time=1,title='test',mode='수정안',project='demo',route=[5],models=['test']*6,
                 answers=[],auto=True,state='진행 중')
        change=json.dumps([dict(file='app.py',old='count = 1',new='count = 2')])
        with patch.object(main.manager,'decide',side_effect=[('edit','지시'),ValueError('offline')]), \
             patch.object(main.team,'models',return_value=['test']), \
             patch.object(main.team,'ask',side_effect=['계획','[]',change,'[승인]']):
            main.execute(job,projects.search('demo','app.py'))
        self.assertIn('retry',job)
        self.assertEqual(job['state'],'오류')
        self.assertIn('diffs',job)
        with self.assertRaises(main.HTTPException):
            main.change('demo','apply')
        self.assertEqual(self.file.read_text(),'count = 1\n')

    def test_delegated_answer(self):
        job=dict(id='demo',time=1,title='test',mode='질문',project='',route=[5],models=['test']*6,answers=[])
        job.update(codexModel="example",effort="high")
        with patch.object(main.manager,'decide',side_effect=[('research','조사'),('hold','교정 결과')]) as codex, \
             patch.object(main.team,'models',return_value=['test']),patch.object(main.team,'ask',return_value='초안'):
            main.execute(job,[])
        self.assertEqual(job['route'],[5,1,5])
        self.assertEqual(codex.call_args.args[0]['리서처'],'초안')
        self.assertEqual(job['final'],'교정 결과')
        self.assertEqual([c.kwargs for c in codex.call_args_list], [
            dict(model='example',effort='high'),
            dict(model='example',effort='high',final=True)])

    def test_cli_options(self):
        def run(args, **kwargs):
            self.assertEqual(args[args.index('--model')+1], 'example')
            self.assertEqual(args[args.index('-c')+1], 'model_reasoning_effort="medium"')
            Path(args[args.index('--output-last-message')+1]).write_text('{"decision":"direct","text":"ok"}')
            return main.manager.subprocess.CompletedProcess(args,0)
        with patch.object(main.manager,'PROVIDER','codex'), patch.object(main.manager,'CLI','codex'), patch.object(main.manager.subprocess,'run',side_effect=run):
            self.assertEqual(main.manager.decide({},model='example',effort='medium'),('direct','ok'))

    def test_unknown_codex_model(self):
        with patch.object(main.manager,'catalog',return_value={}):
            with self.assertRaises(main.HTTPException) as error:
                main.create(main.Task(title='test',codexModel='invalid'))
            self.assertEqual(error.exception.status_code,400)
