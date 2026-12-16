import json
import subprocess
import unittest
from unittest.mock import patch

from agents import manager


def reply(**fields):
    body=dict(dict(type='result',subtype='success',is_error=False,result=''),**fields)
    return subprocess.CompletedProcess([],0,json.dumps(body),'')


class ClaudeTests(unittest.TestCase):
    def setUp(self):
        for target in (patch.object(manager,'PROVIDER','claude'),patch.object(manager,'CLI','/bin/claude')):
            target.start()
            self.addCleanup(target.stop)

    def test_tool_free_call(self):
        with patch.object(manager.control,'run',return_value=reply(structured_output=dict(decision='direct',text='답'))) as run:
            self.assertEqual(manager.decide({'요청':'질문'},model='sonnet',effort='low'),('direct','답'))
        args=run.call_args.args[0]
        self.assertEqual(args[args.index('--tools')+1],'')
        self.assertEqual(args[args.index('--setting-sources')+1],'')
        for flag in ('-p','--strict-mcp-config','--disable-slash-commands','--no-session-persistence'):
            self.assertIn(flag,args)
        self.assertEqual(args[args.index('--model')+1],'sonnet')
        self.assertEqual(args[args.index('--effort')+1],'low')
        self.assertEqual(json.loads(args[args.index('--json-schema')+1])['required'],['decision','text'])
        self.assertEqual(json.loads(run.call_args.kwargs['input']),{'요청':'질문'})

    def test_result_text_fallback_and_failures(self):
        with patch.object(manager.control,'run',return_value=reply(result='{"decision":"approve","text":"좋음"}')):
            self.assertEqual(manager.decide({},final=True),('approve','좋음'))
        for result in (subprocess.CompletedProcess([],1,'',''),reply(structured_output=dict(decision='edit',text='x')),
                       subprocess.CompletedProcess([],0,'not json','')):
            with patch.object(manager.control,'run',return_value=result),self.assertRaises(ValueError):
                manager.decide({},final=True)

    def test_ready_is_cached(self):
        manager._ready[:]=[0.0,False]
        status=subprocess.CompletedProcess([],0,'{"loggedIn": true}','')
        with patch.object(manager.subprocess,'run',return_value=status) as run:
            self.assertTrue(manager.ready())
            self.assertTrue(manager.ready())
        self.assertEqual(run.call_count,1)
        self.assertIn('sonnet',manager.catalog())
