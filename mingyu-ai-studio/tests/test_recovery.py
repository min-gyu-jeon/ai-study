import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from agents import team
from automation import projects, routing
from backend import main


TITLE='완전자동화로 업무를 수행하는 에이전트 ai 사무실 프로젝트를 만들려고하는데 만들어주는데 깃허브에서 사용할만한 스킬들도 넣어줘'


def stream(text,reason):
    packet=dict(choices=[dict(delta=dict(content=text),finish_reason=reason)])
    return io.BytesIO(('data: '+json.dumps(packet)+'\n\ndata: [DONE]\n').encode())


class Recovery(unittest.TestCase):
    def setUp(self):
        self.job={}
        self.messages=[]
        self.options=dict(job=self.job,available=[team.Q4,team.CHAT_MODEL],optional=True,
                          checkpoint=lambda job,msg:self.messages.append(msg),stats={},emit=lambda text:None)

    def test_continue(self):
        with patch.object(team.control,'local_request',side_effect=[stream('앞','length'),stream('뒤','stop')]) as post:
            self.assertEqual(team.research(team.Q4,{},**self.options),'앞\n뒤')
            self.assertEqual(json.loads(post.call_args.args[0].data)['messages'][-2]['content'],'앞')
        self.assertIn('1600토큰',self.messages[0])

    def test_disconnect_fallback(self):
        with patch.object(team.control,'local_request',side_effect=[stream('앞',None),stream('',None),stream('완성','stop')]) as post:
            self.assertEqual(team.research(team.Q4,{},**self.options),'완성')
            self.assertTrue(post.call_args.args[0].full_url.startswith(team.CHAT_BASE))

    def test_optional_only(self):
        self.job['modelsPinned']=True
        with patch.object(team.control,'local_request',side_effect=lambda req:stream('부분','length')) as post:
            self.assertIn('미완료',team.research(team.Q4,{},**self.options))
            self.assertEqual(post.call_count,2)
            self.assertTrue(self.job['warnings'])
            self.options['optional']=False
            with self.assertRaises(team.IncompleteResponse):
                team.research(team.Q4,{},**self.options)
            with self.assertRaises(team.IncompleteResponse):
                team.ask(4,team.Q4,{},emit=lambda t:None)

    def test_advice(self):
        self.assertTrue(routing.build_request(TITLE))
        for title in ('앱 만들어주는 방법','프로젝트 만들어줘도 되는지 설명해줘','앱 만들지 말고 아이디어만 줘'):
            self.assertFalse(routing.build_request(title))

    def test_failed_meeting_and_new_request(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(main,'DATA',Path(folder)), \
             patch.object(projects,'ROOT',Path(folder)),patch.object(team,'models',return_value=[team.Q4]):
            main.initialize()
            task=main.Task(title=TITLE,meeting=True)
            key=main.enqueue(task,[team.Q4]*9)['id']
            old=main.get(key)
            old.update(state='오류',error='모델 응답이 중단됐거나 잘렸습니다.',answers=[dict(role=0,text='기존 기획')])
            main.save(old)
            self.assertTrue(main.detail(key)['canResume'])
            main.change(key,'resume')
            plan=json.dumps(dict(intent='create',project='demo',files=[dict(path='main.py',goal='실행')]))
            with patch.object(team,'ask',side_effect=[plan,'조사','검토','{"content":"x=1"}','[승인]']) as ask:
                main.dispatch()
            j=main.get(key)
            self.assertEqual(j['state'],'검토 대기',j.get('error'))
            self.assertNotIn(0,[c.args[0] for c in ask.call_args_list])
            self.assertFalse((Path(folder)/'demo').exists())
            fresh=main.get(main.create(main.Task(title=TITLE,meeting=True))['id'])
            self.assertTrue(fresh['autopilot'] and fresh['localOnly'])
            self.assertFalse(fresh['allowCodex'])

    def test_invalid_plan_replans_without_manual_resume(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(main,'DATA',Path(folder)), \
             patch.object(projects,'ROOT',Path(folder)),patch.object(team,'models',return_value=[team.Q4,team.CHAT_MODEL]):
            main.initialize()
            key=main.create(main.Task(title='새 프로젝트 만들어줘',autopilot=True))['id']
            def plan(name):
                return json.dumps(dict(intent='create',project='demo',files=[dict(path=name,goal='구현')]))
            replies=[plan('requirements.txt'),plan('../outside.py'),plan('main.py'),'{"content":"x=1"}','[승인]']
            with patch.object(team,'ask',side_effect=replies) as ask:
                main.dispatch()
            j=main.get(key)
            self.assertEqual(j['state'],'검토 대기',j.get('error'))
            self.assertTrue(ask.call_args_list[0].kwargs['output_schema'])
            self.assertIn('requirements.txt',ask.call_args_list[1].args[2]['정정'])
            self.assertEqual(ask.call_args_list[1].args[1],team.Q4)
            self.assertEqual(j['plannedFiles'],['main.py'])
            self.assertFalse((Path(folder)/'demo').exists())

    def test_import_failure_targets_implementation(self):
        log='Traceback (most recent call last):\n  File "/work/tests/test_agents.py", line 8\n  File "/work/agents/executor.py", line 12\n  File "/work/tools/browser_tool.py", line 11\nModuleNotFoundError: requests'
        files=['tests/test_agents.py','agents/executor.py','tools/browser_tool.py']
        targets=routing.repair_targets({},dict(kind='python',ok=False,log=log),log,files)
        self.assertEqual(targets,['tools/browser_tool.py'])

    def test_partial_retry_changes_model_and_format(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(main,'DATA',Path(folder)), \
             patch.object(projects,'ROOT',Path(folder)),patch.object(team,'models',return_value=[team.Q4,team.CHAT_MODEL]):
            main.initialize()
            root=Path(folder)/'demo'
            root.mkdir()
            (root/'a.py').write_text('x=1')
            key=main.create(main.Task(title='값 변경',project='demo',rag=False,autopilot=True,thinking=True))['id']
            plan=json.dumps(dict(intent='edit',files=[dict(path='a.py',goal='값 변경')]))
            with patch.object(team,'ask',side_effect=[plan,'bad','bad','{"content":"x=2"}','[승인]']) as ask:
                main.dispatch()
            j=main.get(key)
            self.assertEqual(j['state'],'검토 대기',j.get('error'))
            first,second,last=ask.call_args_list[1:4]
            self.assertFalse(first.kwargs['thinking'])
            self.assertIn('changes',first.kwargs['output_schema']['properties'])
            self.assertNotEqual(first.args[1],second.args[1])
            self.assertTrue(last.kwargs['file_output'])

    def test_review_preserves_verified_files(self):
        from zipfile import ZipFile
        from fastapi import HTTPException
        with tempfile.TemporaryDirectory() as folder,patch.object(main,'DATA',Path(folder)), \
             patch.object(projects,'ROOT',Path(folder)),patch.object(team,'models',return_value=[team.Q4]):
            main.initialize()
            key=main.create(main.Task(title='작업',autopilot=True))['id']
            plan=json.dumps(dict(intent='create',project='demo',files=[dict(path='main.py',goal='구현')]))
            with patch.object(team,'ask',side_effect=[plan,'{"content":"class Planner: pass"}','[보류]\nmain.py']) as ask:
                main.dispatch()
            j=main.detail(key)
            self.assertEqual(j['state'],'보류',j.get('error'))
            self.assertEqual(j['verifiedKind'],'구문 검사')
            self.assertEqual(ask.call_count,3)
            self.assertEqual(ask.call_args.args[2]['Python 공개 정의']['main.py'],['Planner'])
            with ZipFile(main.verified_download(key).path) as archive:
                self.assertEqual(archive.read('main.py'),b'class Planner: pass')
            with self.assertRaises(HTTPException):
                main.change(key,'apply')
            self.assertFalse((Path(folder)/'demo').exists())
