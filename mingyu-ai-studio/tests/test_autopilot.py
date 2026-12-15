import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agents import team
from automation import projects
from backend import main


class AutopilotTests(unittest.TestCase):
    def test_new_website_repair_preview_and_approval(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            source=root/'source'
            source.mkdir()
            plan=dict(intent='create',project='demo-app',files=[dict(path='index.html',goal='카운터')])
            replies=[
                json.dumps(plan),
                json.dumps(dict(content='<script src="missing.js"></script>')),
                json.dumps(dict(content='<button onclick="this.textContent=+this.textContent+1">0</button>')),
                '[승인]\n카운터 구현',
            ]
            with patch.object(projects,'ROOT',source),patch.object(main,'DATA',root), \
                 patch.object(team,'models',return_value=[team.Q4]),patch.object(team,'ask',side_effect=replies):
                main.initialize()
                key=main.create(main.Task(title='카운터 만들기',autopilot=True))['id']
                main.dispatch()
                job=main.get(key)
                self.assertEqual(job['state'],'검토 대기')
                self.assertEqual([r['ok'] for r in job['reports']],[False,True])
                self.assertEqual(job['calls'],0)
                self.assertEqual(job['draftVersion'],2)
                self.assertFalse((source/'demo-app').exists())
                self.assertIn('<button',main.artifact(key)['html'])
                main.change(key,'apply')
                self.assertTrue((source/'demo-app/index.html').exists())
                next_key=main.follow(key,main.Follow(title='스타일 개선')).get('id')
                self.assertEqual(main.get(next_key)['project'],'demo-app')
                main.change(key,'undo')
                self.assertFalse((source/'demo-app').exists())

    def test_team_meeting_review_and_room_history(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(main,'DATA',Path(folder)), \
             patch.object(team,'models',return_value=[team.Q4]),patch.object(team,'ask',side_effect=[
                 '{"intent":"design","meeting":true}','기획','의견','디자인 답변',
                 '{"intent":"review"}','검토 답변',
             ]) as ask:
            main.initialize()
            first=main.create(main.Task(title='디자인 논의',autopilot=True))['id']
            main.dispatch()
            self.assertEqual(main.get(first)['route'],[5,0,4,3])
            self.assertTrue(main.get(first)['meetingEnded'])
            second=main.create(main.Task(title='검토',parent=first,autopilot=True))['id']
            main.dispatch()
            self.assertEqual(main.get(second)['mode'],'코드 검토')
            self.assertEqual(ask.call_args.args[2]['이전_대화'][0]['결과'],'디자인 답변')
            self.assertEqual([m['id'] for m in main.conversation(second)],[first,second])
            self.assertNotIn('models',main.conversation(second)[0])

    def test_question_routes_only_answer_to_chat_model(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(main,'DATA',Path(folder)), \
             patch.object(team,'models',return_value=[team.Q4,team.CHAT_MODEL]), \
             patch.object(team,'ask',side_effect=['{"intent":"answer"}','답변']) as ask:
            main.initialize()
            key=main.create(main.Task(title='질문',autopilot=True,leader=team.Q4))['id']
            main.dispatch()
            self.assertEqual([c.args[1] for c in ask.call_args_list],[team.Q4,team.CHAT_MODEL])
            self.assertEqual(main.get(key)['modelStats'][-1]['model'],team.CHAT_MODEL)
            self.assertEqual(main.get(key)['final'],'답변')
