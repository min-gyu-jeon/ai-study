import asyncio
import json
import unittest
from unittest.mock import patch
from agents import budget, team
from automation import crew, replies
from backend import office


class ReplyStream(unittest.TestCase):
    def test_model_publishes_only_answer(self):
        packets = [dict(choices=[dict(delta=dict(reasoning_content='hidden'))]),
                   dict(choices=[dict(delta=dict(content='첫'))]),
                   dict(choices=[dict(delta=dict(content=' 답'),finish_reason='stop')]),
                   dict(choices=[],usage=dict(prompt_tokens=50,completion_tokens=3))]
        events = []
        def lines():
            for packet in packets:
                yield ('data: '+json.dumps(packet)+'\n').encode()
                events.append(replies.snapshot('test')[2])
        from contextlib import nullcontext
        for member, model in [('gemma',team.CHAT_MODEL),('qwen',team.Q4)]:
            events.clear()
            with patch.object(crew,'available',return_value=[model]), patch.object(budget,'reserve'), \
                    patch.object(team.control,'local_request',return_value=nullcontext(lines())):
                result = crew.local_call(member, {}, '', mission=dict(id='test', quick=True))
            self.assertEqual(result,'첫 답')
            self.assertEqual(events,['','첫','첫 답','첫 답'])
            self.assertIsNone(replies.snapshot('test'))
            self.assertEqual(budget.latest[member]['tokens'],3)

    def test_retry_cleanup_and_isolation(self):
        with replies.stream('a','gemma') as first, replies.stream('b','qwen') as second:
            first('A')
            second('B')
            replies.clear('a')
            first('late')
            self.assertIsNone(replies.snapshot('a'))
            self.assertEqual(replies.snapshot('b')[2],'B')
            with replies.stream('a','gemma') as retry:
                self.assertEqual(replies.snapshot('a')[2],'')
                retry('new')
                first('late')
                self.assertEqual(replies.snapshot('a')[2],'new')
        self.assertIsNone(replies.snapshot('b'))

    def test_sse_finish_and_cancel(self):
        async def run(state):
            events = office.reply_events('id')
            with replies.stream('id','gemma') as emit:
                emit('첫 줄\\n두 번째')
                chunk = await anext(events)
                self.assertEqual(json.loads(chunk[6:])['text'],'첫 줄\\n두 번째')
            with patch.object(asyncio,'to_thread',return_value=dict(state=state,report='저장된 답변')):
                final = [json.loads(row[6:]) async for row in events if row.startswith('data:')]
            self.assertTrue(final[-1]['done'])
            self.assertEqual(final[-1]['text'],'저장된 답변' if state=='완료' else '')
        asyncio.run(run('완료'))
        asyncio.run(run('취소'))
