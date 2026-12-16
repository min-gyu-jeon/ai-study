import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from agents import team
from automation import guidance, projects
from backend import main


class ProjectGuideTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name)
        self.project=root/'demo'
        self.project.mkdir()
        (self.project/'main.py').write_text('x=1')
        self.guide=self.project/'AGENTS.md'
        self.guide.write_text('기존 함수 유지')
        for mock in (patch.object(main,'DATA',root),patch.object(projects,'ROOT',root),
                     patch.object(team,'models',return_value=[team.Q4])):
            mock.start()
            self.addCleanup(mock.stop)
        main.initialize()

    def test_automatic_all_stages_without_search(self):
        task=main.Task(title='이어서 개발해줘',project='demo',autopilot=True,localOnly=True,
                       projectMemory=False,rag=False,memory='추가 조건')
        key=main.create(task)['id']
        plan=dict(intent='edit',files=[dict(path='main.py',goal='수정',depends=['AGENTS.md'])],meeting=True)
        with patch.object(main,'retrieve_context',return_value=[]),patch.object(team,'ask',side_effect=['{"intent":"answer"}',json.dumps(plan),'계획','검토',
                                               '{"changes":[{"old":"1","new":"2"}]}','[승인]']) as ask:
            main.dispatch()
        job=main.detail(key)
        self.assertEqual(job['state'],'검토 대기',str(job['events'][-8:]))
        self.assertEqual(job['plannedFiles'],['main.py'])
        self.assertEqual(job['agentGuideChars'],len('기존 함수 유지'))
        for call in ask.call_args_list:
            self.assertEqual(call.args[2]['AGENTS.md'],'기존 함수 유지')
            self.assertEqual(call.args[2]['프로젝트_지침'],'추가 조건')
        self.assertIn('demo',main.studio(local=True)['agentGuides'])

    def test_chat_reloads_file(self):
        for text in ('첫 지침','새 지침'):
            self.guide.write_text(text)
            key=main.create(main.Task(title='질문',project='demo',engine='local',direct=1,rag=False))['id']
            with patch.object(team,'ask',return_value='답변') as ask:
                main.dispatch()
            self.assertEqual(main.get(key)['state'],'완료')
            self.assertEqual(ask.call_args.args[2]['AGENTS.md'],text)

    def test_model_payload(self):
        data={'choices':[{'message':{'content':'결과'},'finish_reason':'stop'}]}
        with patch.object(team.control,'local_request',return_value=io.BytesIO(json.dumps(data).encode())) as post:
            team.ask(5,team.Q4,{'AGENTS.md':'원본 유지','요청':'진행'},conversation=True)
            messages=json.loads(post.call_args.args[0].data)['messages']
            self.assertIn(guidance.POLICY,messages[0]['content'])
            self.assertIn('원본 유지',messages[-1]['content'])

    def test_limits_and_links(self):
        self.guide.write_text('가'*(guidance.LIMIT+20))
        text,warning=guidance.load('demo')
        self.assertEqual(len(text),guidance.LIMIT)
        self.assertTrue(warning)
        self.guide.unlink()
        self.assertEqual(guidance.load('demo'),('',''))
        self.guide.symlink_to(self.project/'main.py')
        self.assertFalse(guidance.load('demo')[0])
        self.guide.unlink()
        os.link(self.project/'main.py',self.guide)
        self.assertFalse(guidance.load('demo')[0])
        with self.assertRaises(ValueError):
            guidance.load('../demo')
