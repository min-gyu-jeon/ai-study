import json
import subprocess
import sys
import threading
import time
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from backend import main
from agents import team,control
from automation import projects,retrieval,webpreview


class VersionFour(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)
        self.root=self.base/'demo'
        self.root.mkdir()
        (self.root/'app.py').write_text('def login():\n    return 1\n')
        for mock in (patch.object(main,'DATA',self.base),patch.object(projects,'ROOT',self.base),
                     patch.object(main.manager,'ready',side_effect=AssertionError('login called')),
                     patch.object(main.manager,'decide',side_effect=AssertionError('Codex called')),
                     patch.object(team,'models',return_value=[team.Q4])):
            mock.start()
            self.addCleanup(mock.stop)
        main.initialize()

    def submit(self,**kwargs):
        task=main.Task(project='demo',title='로그인 함수 수정',engine='local',models=[team.Q4]*5,**kwargs)
        return main.create(task)['id']

    def test_index_delta(self):
        (self.root/'helper.py').write_text('price = 10')
        def query():
            return retrieval.retrieve(self.base,'demo','로그인')[1]
        self.assertEqual(query()['updated'],2)
        info=query()
        self.assertEqual(info['sources'][0]['file'],'app.py')
        self.assertEqual(info['updated'],0)
        (self.root/'helper.py').write_text('price = 12')
        self.assertEqual(query()['updated'],1)
        (self.root/'app.py').unlink()
        self.assertEqual(query()['files'],1)

    def test_direct_follow_without_codex(self):
        key=self.submit(direct=1)
        with patch.object(team,'ask',side_effect=['첫 답','둘째']) as ask:
            main.dispatch()
            nextkey=main.follow(key,main.Follow(title='계속'))['id']
            main.dispatch()
        self.assertEqual(ask.call_count,2)
        self.assertEqual(ask.call_args.args[2]['이전 대화'][0]['결과'],'첫 답')
        self.assertEqual(main.get(nextkey)['calls'],0)
        self.assertEqual(main.get(nextkey)['route'],[1])

    def test_rework(self):
        key=self.submit(mode='수정안',revisions=1,meeting=True)
        def draft(n):
            return json.dumps([dict(file='app.py',old='return 1',new='return '+str(n))])
        responses=['계획','기획','리서치',draft(2),'[보류]\n3으로','[보류]\n3으로',draft(3),'[승인]','[승인]']
        with patch.object(team,'ask',side_effect=responses):
            main.dispatch()
        j=main.get(key)
        self.assertEqual(j['state'],'검토 대기')
        self.assertEqual(j['round'],2)
        self.assertEqual(j['calls'],0)
        self.assertEqual(j['route'],[5,0,1,2,4,5,2,4,5])
        self.assertEqual(len(j['answers']),len(j['route']))
        self.assertIn('return 3',j['drafts'][0]['draft'])
        self.assertIn('return 1',(self.root/'app.py').read_text())

    def test_hold_limit(self):
        key=self.submit(mode='수정안',revisions=3)
        draft=json.dumps([dict(file='app.py',old='return 1',new='return 2')])
        with patch.object(team,'ask',side_effect=['계획','기획']+[draft,'[보류]','[보류]']*2):
            main.dispatch()
        self.assertEqual(main.get(key)['state'],'보류')
        self.assertEqual(main.get(key)['round'],2)

    def test_local_auto_refused(self):
        with self.assertRaises(main.HTTPException):
            self.submit(mode='수정안',auto=True)

    def test_cancel_process(self):
        result=[]
        def worker():
            with control.active('unit'):
                result.append(control.run([sys.executable,'-c','import time;time.sleep(10)'],timeout=15).returncode)
        thread=threading.Thread(target=worker)
        thread.start()
        for _ in range(100):
            if 'unit' in control.handles:
                break
            time.sleep(.01)
        control.stop('unit')
        thread.join(2)
        self.assertFalse(thread.is_alive())
        self.assertLess(result[0],0)

    def test_preview(self):
        (self.root/'index.html').write_text('<script src="./app.js"></script>')
        (self.root/'app.js').write_text('document.body.innerText="test"')
        html=webpreview.page(self.root)
        self.assertIn('data:text/javascript;base64',html)
        self.assertIn("connect-src 'none'",html)
        (self.root/'index.html').write_text('<script src="../secret.js"></script>')
        with self.assertRaises(ValueError):
            webpreview.page(self.root)

    def test_source_watch_and_vectors(self):
        before=main.source_version('demo')
        with patch.object(control,'local_request',side_effect=[__import__('io').BytesIO(b'{"embeddings":[[1,0],[1,0]]}'),__import__('io').BytesIO(b'{"embeddings":[[1,0]]}')]):
            for count in (1,0):
                report=main.knowledge(dict(project='demo',query='login',semantic=True))
                self.assertEqual(report['embedded'],count)
        (self.root/'app.py').write_text('different text')
        self.assertNotEqual(main.source_version('demo'),before)

    def test_local_retry(self):
        key=self.submit()
        error=ValueError('timeout')
        error.__cause__=TimeoutError()
        with patch.object(team,'ask',side_effect=[error,'ok']):
            main.dispatch()
        self.assertEqual(main.get(key)['final'],'ok')

    def test_stop_local(self):
        key=self.submit()
        def ask(*args,**kwargs):
            main.cancel(key)
            kwargs['emit']('late')
            return 'late'
        with patch.object(team,'ask',side_effect=ask):
            main.dispatch()
        self.assertEqual(main.get(key)['state'],'취소')
        self.assertNotIn('final',main.get(key))
