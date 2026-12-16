"""Regressions for failures seen in real jobs: rejected plans, misdirected repairs, cut-off replies."""
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agents import team
from automation import autopilot, dependencies, projects, routing
from backend import main


class Parsing(unittest.TestCase):
    def test_plan_with_trailing_text(self):
        self.assertEqual(autopilot.first_object('```json\n{"intent":"answer"}\n```\n설명 {"a":1}'),{'intent':'answer'})
        for text in ('계획 없음','{"intent":'):
            with self.assertRaises(ValueError):
                autopilot.first_object(text)

    def test_order_is_repaired(self):
        files=[dict(path='a.py',depends=['b.py','a.py','missing.py']),dict(path='b.py',depends=['a.py']),dict(path='c.py',depends=['b.py'])]
        order=[e['path'] for group in autopilot.batches(autopilot.untangle(files)) for e in group]
        self.assertEqual(sorted(order),['a.py','b.py','c.py'])
        self.assertLess(order.index('b.py'),order.index('c.py'))

    def test_patch_matching(self):
        source='class A:\n    def f(self):\n        return 1\n\n    def g(self):\n        return 1\n'
        change=lambda old,new:json.dumps(dict(changes=[dict(old=old,new=new)]))
        fixed=autopilot.patch_content(change('def f(self):\n    return 1','def f(self):\n    return 2'),source)
        self.assertEqual(fixed,source.replace('return 1','return 2',1))
        with self.assertRaisesRegex(ValueError,'2곳'):
            autopilot.patch_content(change('return 1','return 3'),source)
        with self.assertRaisesRegex(ValueError,'찾지 못했습니다'):
            autopilot.patch_content(change('return 9','return 3'),source)
        self.assertEqual(autopilot.patch_content('{"changes":[]}',source,True),source)
        with self.assertRaises(ValueError):
            autopilot.patch_content('{"changes":[]}',source)

    def test_approval(self):
        for text in ('[승인]','**[승인]** 문제 없음','[승인] 확인'):
            self.assertTrue(autopilot.approval(text))
        for text in ('','[보류]\na.py','승인합니다','[승인] 또는 [보류]','근거\n[승인]'):
            self.assertFalse(autopilot.approval(text))


class Diagnosis(unittest.TestCase):
    def test_external_modules(self):
        self.assertEqual(dependencies.external('import requests, json\nfrom core.a import b\nimport cart',['core/a.py','cart.py']),['requests'])

    def test_outline_keeps_signatures(self):
        source='LIMIT=3\nclass Box(Base):\n    size: int = 1\n    def add(self, item: str, *, count=1) -> bool:\n        return True\n'+'# padding\n'*500
        text=dependencies.outline('box.py',source)
        self.assertIn('def add(self, item: str, *, count=1) -> bool',text)
        self.assertIn('class Box(Base)',text)
        self.assertLess(len(text),300)
        result=dependencies.related('t.py',{'box.py':source,'t.py':'x','big.py':source*9},{'box.py','big.py'},3000)
        self.assertEqual(result['box.py'],source)
        self.assertNotIn('padding',result['big.py'])
        self.assertNotIn('t.py',result)

    def test_signature_ignores_timing(self):
        self.assertEqual(routing.signature('Ran 12 tests in 0.017s'),routing.signature('Ran 12 tests in 0.019s'))
        self.assertNotEqual(routing.signature('1 != 2'),routing.signature('1 != 3'))

    def test_digest_keeps_first_cause(self):
        log='x\nTraceback (most recent call last):\nfirst cause\n\n======\nFAIL\n------\nTraceback (most recent call last):\n'+'y'*5000
        self.assertIn('first cause',routing.digest(log))
        self.assertLessEqual(len(routing.digest(log)),2400)

    def test_assertion_targets_implementation_then_test(self):
        log='Traceback (most recent call last):\n  File "/work/tests/test_plan.py", line 9\nAssertionError: 0 not greater than 0'
        drafts=[dict(target=dict(file=n),draft=s) for n,s in {
            'agents/plan.py':'def run(): pass','agents/other.py':'x=1','tests/test_plan.py':'from agents.plan import run'}.items()]
        names=[d['target']['file'] for d in drafts]
        report=dict(kind='python',ok=False,log=log)
        self.assertEqual(routing.repair_targets(dict(drafts=drafts),report,log,names),['agents/plan.py'])
        self.assertEqual(routing.repair_targets(dict(drafts=drafts,repeated=True),report,log,names),['agents/plan.py','tests/test_plan.py'])

    def test_quick_question(self):
        ask=lambda title,**kw:routing.quick_question(dict(title=title,**kw))
        for title in ('뭐야 어떻게 하라고','너가 qwen4잖아','이 함수는 왜 느려?'):
            self.assertTrue(ask(title),title)
        for title in ('로그인 기능 추가해줘','버그 고쳐줄 수 있어?','질문','이어서 개발해줘','왜 안돼? 해결해줘'):
            self.assertFalse(ask(title),title)
        self.assertFalse(ask('왜?',directions=['수정']))
        self.assertFalse(ask('왜?',meeting=True))


class Requests(unittest.TestCase):
    def send(self,**kwargs):
        body=dict(choices=[dict(message=dict(content='결과'),finish_reason='stop')])
        with patch.object(team.control,'local_request',return_value=io.BytesIO(json.dumps(body).encode())) as post:
            team.ask(4,team.CHAT_MODEL,{'목표':'공통','변경안':'개별'},**kwargs)
        return json.loads(post.call_args.args[0].data)

    def test_thinking_is_bounded(self):
        payload=self.send(thinking=True,max_output=700)
        self.assertEqual(payload['thinking_budget_tokens'],team.THINK_BUDGET)
        self.assertEqual(payload['max_tokens'],700+team.THINK_BUDGET)
        self.assertNotIn('thinking_budget_tokens',self.send())

    def test_shared_prefix_message(self):
        messages=self.send(volatile=('변경안',))['messages']
        self.assertEqual([json.loads(m['content']) for m in messages[1:]],[{'목표':'공통'},{'변경안':'개별'}])
        self.assertEqual(len(self.send()['messages']),2)


class Jobs(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name).resolve()
        for target in (patch.object(main,'DATA',root),patch.object(projects,'ROOT',root/'source'),
                       patch.object(team,'models',return_value=[team.Q4,team.CHAT_MODEL])):
            target.start()
            self.addCleanup(target.stop)
        (projects.ROOT/'shop').mkdir(parents=True)
        (projects.ROOT/'shop/cart.py').write_text('def total(x):\n    return x - 1\n')
        main.initialize()

    def run_job(self,title,replies,**kw):
        key=main.create(main.Task(title=title,autopilot=True,rag=False,**kw))['id']
        with patch.object(team,'ask',side_effect=replies) as ask:
            main.dispatch()
        return main.get(key),ask

    def test_question_uses_one_call(self):
        job,ask=self.run_job('너는 누구야?',['답변'])
        self.assertEqual((job['state'],job['final'],ask.call_count),('완료','답변',1))

    def test_useless_steps_and_trailing_text_do_not_replan(self):
        plan=json.dumps(dict(intent='edit',files=[dict(path='cart.py',goal='수정',depends=['cart.py'])],steps=[dict(action='run',selector='')]))
        job,ask=self.run_job('할인 수정해줘',[plan+'\n끝',json.dumps(dict(changes=[dict(old='x - 1',new='x - 2')])),'**[승인]**'],project='shop')
        self.assertEqual(job['state'],'검토 대기',job.get('error'))
        self.assertEqual(ask.call_count,3)

    def test_external_import_is_rejected_while_writing(self):
        plan=json.dumps(dict(intent='create',project='demo',files=[dict(path='main.py',goal='실행')]))
        job,ask=self.run_job('수집기 만들어줘',[plan,'{"content":"import requests"}','{"content":"import json"}','[승인]'])
        self.assertEqual(job['state'],'검토 대기',job.get('error'))
        self.assertIn('requests',ask.call_args_list[2].args[2]['정정'])
        self.assertEqual(len(job['reports']),1)

    def test_truncated_meeting_and_review_continue(self):
        plan=json.dumps(dict(intent='create',project='demo',meeting=True,files=[dict(path='main.py',goal='실행')]))
        cut=lambda text:team.IncompleteResponse('m','length',text,600)
        job,_=self.run_job('앱 만들어줘',[plan,cut('기획 일부'),cut(''),cut(''),'{"content":"x=1"}',cut('[승인]\n근거가 길')])
        self.assertEqual(job['state'],'검토 대기',job.get('error'))

    def test_held_job_can_be_revised(self):
        plan=json.dumps(dict(intent='edit',files=[dict(path='cart.py',goal='수정')]))
        edit=lambda old,new:json.dumps(dict(changes=[dict(old=old,new=new)]))
        job,_=self.run_job('할인 수정해줘',[plan,edit('x - 1','x - 2'),'[보류]\ncart.py\n부호 오류'],project='shop')
        self.assertEqual(job['state'],'보류')
        self.assertTrue(main.detail(job['id'])['canRevise'])
        main.change(job['id'],'resume')
        with patch.object(team,'ask',side_effect=[edit('x - 2','x + 2'),'[승인]']) as ask:
            main.dispatch()
        self.assertIn('부호 오류',ask.call_args_list[0].args[2]['검증_오류'])
        job=main.get(job['id'])
        self.assertEqual(job['state'],'검토 대기',job.get('error'))
        self.assertIn('x - 1',(projects.ROOT/'shop/cart.py').read_text())
        main.change(job['id'],'apply')
        self.assertIn('x + 2',(projects.ROOT/'shop/cart.py').read_text())

    def test_restored_version_title(self):
        plan=json.dumps(dict(intent='edit',files=[dict(path='cart.py',goal='수정')]))
        job,_=self.run_job('할인 수정해줘',[plan,'{"changes":[{"old":"x - 1","new":"x - 2"}]}','[승인]'],project='shop')
        main.change(job['id'],'apply')
        (projects.ROOT/'shop/cart.py').write_text('x=1\n')
        self.assertTrue(main.version(job['id'])['title'].startswith('버전 복원'))
        self.assertTrue(main.version(job['id'],True)['title'].startswith('작업 전 복원'))


class Interfaces(unittest.TestCase):
    STORE='class Store:\n    def get_short(self, k):\n        return 1\n    get = get_short\n'
    TEST='from store import Store\n\nclass T:\n    def setUp(self):\n        self.s = Store()\n    def test(self):\n        self.s.get(1)\n        self.s.put(2)\n'

    def test_missing_methods_are_listed_together(self):
        problems=dependencies.interfaces({'store.py':self.STORE,'tests/test_s.py':self.TEST},['store.py'])
        self.assertEqual(list(problems),['store.py'])
        self.assertIn('put',problems['store.py'])
        self.assertNotIn('get,',problems['store.py'])
        self.assertIn('tests/test_s.py 8행',problems['store.py'])

    def test_unknown_bases_are_not_guessed(self):
        source='class Store(dict):\n    pass\n'
        self.assertFalse(dependencies.interfaces({'store.py':source,'t.py':self.TEST}))
        source='class Store:\n    def __getattr__(self, name):\n        return 1\n'
        self.assertFalse(dependencies.interfaces({'store.py':source,'t.py':self.TEST}))
        inherited='class Base:\n    def put(self): pass\n    def get(self): pass\nclass Store(Base):\n    pass\n'
        self.assertFalse(dependencies.interfaces({'store.py':inherited,'t.py':self.TEST}))

    def test_error_names_the_defining_file(self):
        sources={'core/memory.py':self.STORE.replace('Store','MemoryStore'),'main.py':'x=1'}
        self.assertEqual(dependencies.defining("AttributeError: 'MemoryStore' object has no attribute 'set'",sources),['core/memory.py'])
        self.assertEqual(dependencies.defining("ImportError: cannot import name 'x' from 'core.memory'",sources),['core/memory.py'])
        log="AttributeError: 'MemoryStore' object has no attribute 'set'"
        drafts=[dict(target=dict(file=n),draft=s) for n,s in sources.items()]
        self.assertEqual(routing.repair_targets(dict(drafts=drafts),dict(kind='python',ok=False,log=log),log,list(sources)),['core/memory.py'])


class DraftGuard(unittest.TestCase):
    setUp=Jobs.setUp
    run_job=Jobs.run_job

    def test_draft_that_drops_a_used_alias_is_rewritten(self):
        store='class Store:\n    def get_short(self, k):\n        return 1\n    get = get_short\n'
        (projects.ROOT/'shop/store.py').write_text(store)
        (projects.ROOT/'shop/use.py').write_text('from store import Store\ns = Store()\ns.get(1)\n')
        plan=json.dumps(dict(intent='edit',files=[dict(path='store.py',goal='정리')]))
        drop=json.dumps(dict(changes=[dict(old='    get = get_short\n',new='')]))
        keep=json.dumps(dict(changes=[dict(old='return 1',new='return 2')]))
        job,ask=self.run_job('정리해줘',[plan,drop,keep,'[승인]'],project='shop')
        self.assertEqual(job['state'],'검토 대기',job.get('error'))
        self.assertIn('Store에 없는 메서드 get',ask.call_args_list[2].args[2]['정정'])
        self.assertIn('get = get_short',job['drafts'][0]['draft'])


class ReviewTargets(unittest.TestCase):
    def test_held_review_lists_files(self):
        verdict='실행 검사 통과 · 검토 의견 1건\n\n[보류]\nagents/base_agent.py\n근거: main.py와 core/memory.py도 언급'
        names=['agents/base_agent.py','core/memory.py','main.py']
        self.assertEqual(routing.repair_targets({},dict(kind='검토',ok=False,log=verdict),verdict,names),['agents/base_agent.py'])
