from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from automation import crew, office_memory, projects


class OfficeMemory(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root/'shop').mkdir()
        (root/'shop'/'a.py').write_text('a=0')
        for obj, attr in ((crew,'DATA'), (projects,'ROOT')):
            mock = patch.object(obj, attr, root)
            mock.start()
            self.addCleanup(mock.stop)

    def add(self, i, **kwargs):
        m = dict(id=str(i), time=i, project='shop', local=True, state='완료',
                 text='결제 방식은 계좌이체로 확정', report='계좌이체를 사용합니다.', cards=[])
        m.update(kwargs)
        crew.save(m)
        return m

    def test_persist_and_forget(self):
        self.add(0)
        crew.restore()
        m = crew.create('결제 방식이 뭐였지?', 'shop', local=True, mode='chat')
        self.assertEqual(m['memoryIds'], ['0'])
        self.assertIn('계좌이체',crew.card_prompt(m,m['cards'][0]))
        crew.forget('0')
        crew.restore()
        self.assertFalse(crew.memory_context(m))
        self.assertFalse(crew.memory_rows('shop',True))
        self.assertIn('계좌이체',crew.load('0')['report'])

    def test_private_and_disabled(self):
        self.add(1, report='API key: private')
        self.add(2, local=False)
        self.add(3, project='other')
        self.add(4, archived=True)
        self.add(5, remember=False)
        self.add(6, state='오류')
        self.assertFalse(crew.memory_rows('shop',True))
        self.add(7)
        m=crew.create('결제 방식?', 'shop', local=True, remember=False)
        self.assertFalse(crew.memory_context(m))
        self.assertNotIn('memoryIds', m)

    def test_long_chain_without_project(self):
        self.add(0,project='')
        for i in range(1,7):
            self.add(i, project='', parent=str(i-1), text=f'메시지{i}',report='답변')
        self.add(8, project='', text='결제', report='다른 대화')
        m = crew.create('결제 방식은 뭐였지?', local=True, parent='6', mode='chat')
        self.assertEqual(m['memoryIds'],['0'])
        self.assertFalse(crew.memory_rows('',True))
        self.assertNotIn('다른 대화', crew.memory_context(m))

    def test_priority_and_budget(self):
        text = office_memory.extract('소개입니다. '+'기타 내용.'*70+' 최종 결정은 파랑입니다.',100)
        self.assertIn('파랑',text)
        self.assertLessEqual(len(text),100)
        for i in range(8):
            self.add(i,text=f'항목{i} 선택',report='결제')
        self.assertEqual(len(crew.create('결제 방식?', 'shop', local=True)['memoryIds']),4)
