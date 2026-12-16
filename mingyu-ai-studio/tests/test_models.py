import io
import json
import unittest
from unittest.mock import patch

from agents import team


class ModelTests(unittest.TestCase):
    def test_defaults(self):
        self.assertEqual([row[2] for row in team.STAFF],[team.CHAT_MODEL,team.Q4,team.Q4]+[team.CHAT_MODEL]*3+[team.Q4]*3)

    def test_qwen_no_fallback(self):
        with patch.object(team,'server_ready',return_value=False),patch.object(team,'qwen_ready',return_value=False),patch.object(team,'ollama_models',return_value=[team.Q4,'local']):
            self.assertEqual(team.models(),['local'])

    def test_chat_endpoints(self):
        for role,body,url in [
            (2,{'choices':[{'message':{'content':'[]'},'finish_reason':'stop'}]},team.Q4_BASE+'v1/chat/completions'),
            (4,{'message':{'content':'[]'}},team.BASE+'chat')
        ]:
            with patch('urllib.request.urlopen',return_value=io.BytesIO(json.dumps(body).encode())) as call:
                self.assertEqual(team.ask(role,team.Q4 if role==2 else 'deepseek-r1:32b',{},role==2),'[]')
                request=call.call_args.args[0]
                self.assertEqual(request.full_url,url)
                payload=json.loads(request.data)
                if role==2:
                    self.assertFalse(payload['chat_template_kwargs']['enable_thinking'])
                    self.assertNotIn('options',payload)
                else:
                    self.assertEqual(payload['keep_alive'],0)

    def test_truncated(self):
        body={'choices':[{'message':{'content':'abc'},'finish_reason':'length'}]}
        with patch('urllib.request.urlopen',return_value=io.BytesIO(json.dumps(body).encode())):
            with self.assertRaises(ValueError):
                team.ask(0,team.Q4,{})

    def test_conversation_turns(self):
        work={'이전 대화':[{'요청':'담당자는 준','결과':'확인했습니다.'}],
              '요청':'누가 담당이지?','관련 파일':{'README.md':'소개'}}
        messages=team.chat_messages(5,work,'')
        self.assertEqual([r['role'] for r in messages],['system','user','assistant','user'])
        self.assertEqual(messages[1]['content'],'담당자는 준')
        self.assertEqual(messages[2]['content'],'확인했습니다.')
        self.assertIn('README.md',messages[-1]['content'])
        self.assertTrue(messages[-1]['content'].endswith(work['요청']))

    def test_chat_route_and_timing(self):
        data=b'data: {"choices":[{"delta":{"content":"ok"},"finish_reason":"stop"}]}\n'
        stats={}
        with patch('urllib.request.urlopen',return_value=io.BytesIO(data)) as call:
            result=team.ask(5,team.CHAT_MODEL,{'요청':'test'},conversation=True,stats=stats,emit=lambda _:None)
        req=call.call_args.args[0]
        self.assertEqual(req.full_url,team.CHAT_BASE+'v1/chat/completions')
        self.assertEqual(json.loads(req.data)['messages'][-1]['content'],'test')
        self.assertIn('firstSeconds',stats)
        self.assertEqual(result,'ok')
        self.assertEqual(team.chat_default([team.Q4],team.Q4),team.Q4)

    def test_thinking_result(self):
        packet={'choices':[{'message':{'content':'<think>private</think>result','reasoning_content':'private'},'finish_reason':'stop'}]}
        stats={}
        with patch.object(team.control,'local_request',return_value=io.BytesIO(json.dumps(packet).encode())) as request:
            result=team.ask(2,team.Q4,{},thinking=True,emit=self.fail,stats=stats)
        payload=json.loads(request.call_args.args[0].data)
        self.assertTrue(payload['chat_template_kwargs']['enable_thinking'])
        self.assertFalse(payload['stream'])
        self.assertEqual(result,'result')
        self.assertTrue(stats['thinking'])

    def test_structured_file_output(self):
        body={'choices':[{'message':{'content':'{"content":"x=1"}'},'finish_reason':'stop'}]}
        with patch('urllib.request.urlopen',return_value=io.BytesIO(json.dumps(body).encode())) as call:
            team.ask(2,team.Q4,{},file_output=True)
            payload=json.loads(call.call_args.args[0].data)
            self.assertEqual(payload['response_format']['json_schema']['schema']['required'],['content'])
