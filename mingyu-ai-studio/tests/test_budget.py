import unittest
from unittest.mock import patch
from automation import crew
from agents import budget,team


class BudgetTest(unittest.TestCase):
    def test_reduce_and_reject(self):
        for size in (14000,16000):
            with patch.object(budget,'request',side_effect=[dict(prompt='x'),dict(tokens=[1]*size)]):
                payload=dict(messages=[],chat_template_kwargs={},max_tokens=6000)
                if size==16000:
                    with self.assertRaises(budget.Overflow):
                        budget.reserve('',payload,{})
                else:
                    budget.reserve('',payload,{})
                    self.assertEqual(payload['max_tokens'],2256)

    def test_split(self):
        with patch.object(crew,'local_call',side_effect=[budget.Overflow(), '{"changes":[]}', '{"changes":[{"old":"b","new":"c"}]}']):
            self.assertEqual(crew.split_edit('qwen',{},dict(원본='a\nb\n'),''),'a\nc\n')

    def test_rebuild(self):
        with patch.object(crew,'local_call',side_effect=[team.IncompleteResponse('test','length','broken',1),
                    '{"content":"a","more":true}','{"content":"b","more":false}']):
            self.assertEqual(crew.new_file('qwen',{},{}),'ab')

    def test_no_partial_file(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as root, patch.object(crew,'card_prompt',return_value=''), patch.object(crew,'local_call',
             side_effect=[team.IncompleteResponse('test','length','broken',1),'{"content":"x","more":true}','bad']):
            with self.assertRaises(ValueError):
                crew.run_local('qwen',{},dict(files=['test.py']),Path(root))
            self.assertFalse((Path(root)/'test.py').exists())

    def test_live_count(self):
        with patch.object(budget,'latest',dict(qwen=dict(model='q',state='생성 중'))), patch.object(budget,'request',
            return_value=[dict(is_processing=True,next_token=[dict(n_decoded=48)])]):
            self.assertEqual(budget.snapshot({'q':'local'})['qwen']['tokens'],48)

    def test_retry(self):
        with patch.object(crew,'available',return_value=[team.Q4]), patch.object(team,'ask',
                side_effect=[team.IncompleteResponse('q','length','cut',2500),'complete']) as ask:
            self.assertEqual(crew.local_call('qwen',{},'',mission={}), 'complete')
            self.assertEqual(ask.call_args.kwargs['max_output'],4500)
