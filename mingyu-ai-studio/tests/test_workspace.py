import io
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from backend import main, services
from agents import team
from automation import projects


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.dir=self.root/'demo'
        self.dir.mkdir()
        (self.dir/'app.py').write_text('a = 1\n')
        for mock in (patch.object(main,'DATA',self.root),patch.object(projects,'ROOT',self.root),
                     patch.object(main.manager,'ready',return_value=True)):
            mock.start()
            self.addCleanup(mock.stop)
        main.initialize()

    def submit(self,**kw):
        return main.create(main.Task(title='질문',project='demo',**kw))['id']

    def test_create_apply_undo(self):
        key=self.submit(mode='수정안',newFile='new.py')
        answer=json.dumps([dict(file='new.py',old='',new='a = 2'),dict(file='app.py',old='a = 1',new='a = 0')])
        with patch.object(main.manager,'decide',side_effect=[('edit','계획'),('approve','승인')]),patch.object(team,'models',return_value=[team.Q4,'deepseek-r1:32b']),patch.object(team,'ask',side_effect=['기획',answer,'[승인]']):
            main.dispatch()
        self.assertEqual(main.detail(key)['state'],'검토 대기')
        main.change(key,'apply')
        self.assertEqual((self.dir/'new.py').read_text(),'a = 2')
        main.change(key,'undo')
        self.assertFalse((self.dir/'new.py').exists())
        self.assertEqual((self.dir/'app.py').read_text(),'a = 1\n')

    def test_conflict(self):
        target=projects.new_target('demo','fresh.py')
        (self.dir/'fresh.py').write_text('original')
        with self.assertRaises(ValueError):
            projects.apply_batch([dict(target=target,draft='new')],self.root/'backups')
        for file in ['../test.py','app.py','/tmp/test.py','.hidden.py','db.db']:
            with self.assertRaises(ValueError):
                projects.new_target('demo',file)

    def test_priority_and_history(self):
        first=self.submit()
        high=self.submit(priority=2,repeat=1)
        with patch.object(main.manager,'decide',return_value=('direct','첫 답변')) as call:
            main.dispatch()
            self.assertEqual(main.get(first)['state'],'대기')
            self.assertEqual(main.get(high)['state'],'완료')
            future=next(j for j in main.history() if j['createdBy']==high)
            self.assertGreater(future['due'],time.time())
            main.cancel(first)
            self.assertEqual(main.get(first)['state'],'취소')
            follow=self.submit(parent=high,memory='test')
            main.dispatch()
            self.assertEqual(call.call_args.args[0]['이전 대화'][0]['결과'],'첫 답변')
            self.assertEqual(main.get(follow)['state'],'완료')

    def test_stop_during_call(self):
        key=self.submit()
        def answer(*args,**kw):
            main.cancel(key)
            return 'direct','late'
        with patch.object(main.manager,'decide',side_effect=answer):
            main.dispatch()
        self.assertEqual(main.get(key)['state'],'취소')

    def test_browser(self):
        (self.dir/'secret.py').write_text('token')
        self.assertEqual(main.browse('demo','a ='),['app.py'])
        self.assertEqual(main.browse('demo',name='app.py')['source'],'a = 1\n')
        with self.assertRaises(main.HTTPException):
            main.browse('demo',name='secret.py')

    def test_stream(self):
        for model,data in [(team.Q4,b'data: {"choices":[{"delta":{"content":"ok"},"finish_reason":"stop"}]}\n\ndata: [DONE]\n'),
                           ('local',b'{"message":{"content":"ok"},"done":true}\n')]:
            with patch('urllib.request.urlopen',return_value=io.BytesIO(data)):
                seen=[]
                self.assertEqual(team.ask(0,model,{},emit=seen.append),'ok')
                self.assertEqual(seen,['ok'])

    def test_skill_and_publish(self):
        with self.assertRaises(main.HTTPException):
            services.import_skill('https://localhost/test/skill')
        with patch.object(services,'request',return_value='text') as req:
            self.assertEqual(services.import_skill('https://github.com/org/repo/blob/main/demo/SKILL.md')['text'],'text')
            self.assertIn('raw.githubusercontent.com/org/repo/main/demo/SKILL.md',req.call_args.args[0])
        with self.assertRaises(main.HTTPException):
            services.publish({},dict(service='notion'))
        with patch.dict('os.environ',STUDIO_NOTION_TOKEN='fake'),patch.object(services,'request',return_value={'url':'mock'}):
            self.assertEqual(services.publish({},dict(service='notion',confirm=True,text='demo',target='f'*32)),'mock')

    def test_migrate(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as directory, patch.object(main,'DATA',Path(directory)):
            with sqlite3.connect(Path(directory)/'studio.db') as db:
                db.execute('CREATE TABLE jobs(id TEXT PRIMARY KEY,created REAL,body TEXT)')
                db.execute('INSERT INTO jobs VALUES(?,?,?)',('old',1,json.dumps(dict(id='old',title='보존',time=1,state='완료'))))
            main.initialize()
            main.initialize()
            self.assertEqual(main.history()[0]['title'],'보존')
            self.assertEqual(main.get('old')['state'],'완료')

    def test_branch_only(self):
        import hashlib
        backup=self.root/'snapshot'
        backup.write_bytes(b'a = 0\n')
        target=dict(project='demo',file='app.py',version=projects.load(dict(project='demo',file='app.py'))[3]['version'])
        job=dict(id='abc123',state='적용 완료',records=[dict(target=target,backup=str(backup))])
        body=dict(service='github',confirm=True,target='demo/demo',title='change')
        fake=[dict(default_branch='main'),dict(sha='a',commit=dict(tree=dict(sha='b'))),
              dict(sha=hashlib.sha1(b'blob 6\0a = 0\n').hexdigest()),dict(sha='c'),dict(sha='d'),{},dict(html_url='URL')]
        with patch.dict('os.environ',STUDIO_GITHUB_TOKEN='fake'),patch.object(services,'request',side_effect=fake) as call:
            self.assertEqual(services.publish(job,body),'URL')
            self.assertTrue(call.call_args.args[1]['draft'])
            self.assertEqual(call.call_args_list[-2].args[1]['ref'],'refs/heads/studio/abc123')

    def test_expansion_skills(self):
        for i in range(5):
            (self.dir/f'other{i}.py').write_text('x=1')
        def decide(work,**kw):
            if kw.get('final'):
                return 'approve','완료'
            work['추가 경로']=work['탐색 후보'][:1]
            return 'research','조사'
        key=self.submit(skills=[dict(name='규칙',roles=[1],text='표를 사용',keyword='질문')])
        with patch.object(main.manager,'decide',side_effect=decide),patch.object(team,'models',return_value=[team.Q4]),patch.object(team,'ask',return_value='보고') as ask:
            main.dispatch()
        self.assertEqual(len(main.get(key)['files']),4)
        self.assertIn('표를 사용',ask.call_args.kwargs['instructions'])

    def test_check_failure_prevents_save(self):
        key=self.submit(mode='수정안',check='python',auto=True)
        answer=json.dumps([dict(file='app.py',old='a = 1',new='a = 2')])
        with patch.object(main.manager,'decide',return_value=('edit','계획')),patch.object(team,'models',return_value=[team.Q4,'deepseek-r1:32b']),patch.object(team,'ask',side_effect=['설계',answer,answer]),patch.object(main.checks,'run',return_value=dict(ok=False,log='test failed')):
            main.dispatch()
        self.assertEqual(len(main.get(key)['reports']),2)
        self.assertEqual(main.get(key)['state'],'오류')
        self.assertEqual((self.dir/'app.py').read_text(),'a = 1\n')
