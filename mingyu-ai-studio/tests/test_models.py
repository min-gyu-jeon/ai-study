import io
import json
import unittest
from unittest.mock import patch

from agents import team


class ModelTests(unittest.TestCase):
    def test_defaults(self):
        self.assertEqual([row[2] for row in team.STAFF],[team.Q4]*4+['deepseek-r1:32b','Codex'])

    def test_qwen_no_fallback(self):
        with patch.object(team,'qwen_ready',return_value=False),patch.object(team,'ollama_models',return_value=[team.Q4,'local']):
            self.assertEqual(team.models(),['local'])

    def test_chat_endpoints(self):
        for role,body,url in [
            (2,{'choices':[{'message':{'content':'[]'},'finish_reason':'stop'}]},team.Q4_BASE+'v1/chat/completions'),
            (4,{'message':{'content':'[]'}},team.BASE+'chat')
        ]:
            with patch('urllib.request.urlopen',return_value=io.BytesIO(json.dumps(body).encode())) as call:
                self.assertEqual(team.ask(role,team.STAFF[role][2],{},role==2),'[]')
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
