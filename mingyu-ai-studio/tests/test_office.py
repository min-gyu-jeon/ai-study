import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from agents import team
from automation import crew, projects


real_codex_call = crew.codex_call


class Now:
    """Run worker threads inline so the whole office is deterministic."""
    def __init__(self, target, args=(), daemon=None):
        self.target, self.args = target, args

    def start(self):
        self.target(*self.args)


class Office(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        (root/'data').mkdir()
        self.project = root/'source'/'shop'
        self.project.mkdir(parents=True)
        (self.project/'cart.py').write_text('def total(x):\n    return x - 1\n')
        for target in (patch.object(crew, 'DATA', root/'data'), patch.object(crew, 'CODEX', 'codex'), patch.object(projects, 'ROOT', root/'source'),
                       patch.object(crew.threading, 'Thread', Now),
                       patch.object(crew, 'available', return_value=[team.Q4, team.CHAT_MODEL]),
                       patch.dict(crew.quota, clear=True), patch.dict(crew.running, clear=True)):
            target.start()
            self.addCleanup(target.stop)
        # tests never reach real Codex; a test that needs them patches them itself
        for name in ('codex_read', 'codex_call'):
            target = patch.object(crew, name, side_effect=AssertionError(name+' 실제 호출'))
            target.start()
            self.addCleanup(target.stop)
        # the basic flow tests run without the quality steps; Quality tests cover them
        for name, value in self.quality_off():
            target = patch.object(crew, name, value)
            target.start()
            self.addCleanup(target.stop)

    def quality_off(self):
        return [('arrange', lambda cards, mission: cards), ('verify_card', lambda *a: ''),
                ('review', lambda *a: dict(by=None, verdict='생략', issues=[]))]

    def run_office(self, rounds=6):
        for _ in range(rounds):
            crew.step()

    def plan(self, *cards):
        return dict(summary='요약', project='', cards=[dict(title=t, goal=t, files=f, who=w, depends=d) for t, f, w, d in cards])

    def test_settings_survive_save_and_reach_engines(self):
        choices = dict(codex=dict(model='test-model', effort='xhigh'),
                       gemma=dict(model=team.CHAT_MODEL, effort='deep'),
                       qwen=dict(model='qwen2.5:3b', effort='fast'))
        with patch.object(crew.manager, 'codex_catalog', return_value={'test-model':['xhigh']}), \
             patch.object(crew, 'available', return_value=[team.CHAT_MODEL, team.Q4, 'qwen2.5:3b']):
            m = crew.load(crew.create('질문', settings=choices)['id'])
            self.assertEqual(crew.summary(m)['settings'], choices)
            with patch.object(team, 'ask', return_value='답') as ask:
                for seat in ('gemma', 'qwen'):
                    crew.local_call(seat, {}, '지시', mission=m)
                    self.assertEqual(ask.call_args.args[1], choices[seat]['model'])
                    self.assertEqual(ask.call_args.kwargs['thinking'], seat == 'gemma')
            with patch.object(crew.control, 'run') as run, patch.object(crew, 'codex_quota'):
                run.return_value.returncode = 0
                run.return_value.stderr = ''
                run.return_value.stdout = json.dumps(dict(item=dict(type='agent_message', text='답')))
                self.assertEqual(real_codex_call('지시', crew.workspace(m), mission=m), '답')
                args = run.call_args.args[0]
                self.assertEqual(args[args.index('--model')+1], 'test-model')
                self.assertIn('model_reasoning_effort="xhigh"', args)
            self.assertNotIn('codex', crew.selections(choices, True))
            self.assertEqual(crew.create('다음')['settings']['gemma']['effort'], 'fast')
            for invalid in (dict(codex=dict(model='--bad')), dict(codex=dict(model='test-model', effort='low')),
                            dict(qwen=dict(model='qwen2.5:3b', effort='deep')), dict(gemma=dict(model='remote'))):
                with self.assertRaises(ValueError):
                    crew.create('잘못된 설정', settings=invalid)

    def test_research_uses_both_workers_then_leader(self):
        for text in ('mcp를 개발해보고 싶은데 어떤거를 하면 좋을지 아이디어좀 가져와봐',
                     '팀 오피스에서 사용할만한 깃허브 mcp스킬들을 찾아줘', 'MCP 후보 추천해줘'):
            plan = self.plan(('MCP 추천', [], 'codex', []))
            with patch.object(crew, 'codex_read', side_effect=[plan, '종합 답변']) as lead, \
                 patch.object(crew, 'local_call', side_effect=['사용 사례', '기술 제약']) as workers:
                key = crew.create(text)['id']
                self.run_office()
            m = crew.load(key)
            self.assertEqual([(c['owner'], c['depends']) for c in m['cards']], [('gemma', []), ('qwen', [])])
            self.assertEqual([c.args[0] for c in workers.call_args_list], ['gemma', 'qwen'])
            self.assertEqual((m['state'], m['reporter'], m['report']), ('완료', 'codex', '종합 답변'))
            for answer in ('사용 사례', '기술 제약'):
                self.assertIn(answer, lead.call_args.args[0])

    def test_research_respects_local_and_direct(self):
        plan = self.plan(('추천', [], 'codex', []))
        with patch.object(crew, 'local_call', side_effect=[json.dumps(plan), '후보', '검토', '종합', '직접']):
            key = crew.create('아이디어 추천', local=True)['id']
            self.run_office()
            m = crew.load(key)
            self.assertEqual(m['report'], '종합')
            self.assertNotEqual(m['reporter'], 'codex')
            key = crew.create('아이디어 추천', to='qwen')['id']
            self.run_office()
            self.assertEqual(crew.load(key)['report'], '직접')

    def test_new_code_and_docs_leave_leader(self):
        plan = self.plan(('코드', ['app.js'], 'codex', []), ('문서', ['README.md'], 'codex', []))
        with patch.object(crew, 'codex_read', return_value=plan):
            key = crew.create('앱 작성')['id']
            crew.step()
        self.assertEqual([c['who'] for c in crew.load(key)['cards']], ['qwen', 'gemma'])

    def test_busy_leader_is_not_double_booked(self):
        crew.running['codex'] = ('other', 2)
        key = crew.create('할인 고쳐줘', 'shop')['id']
        with patch.object(crew, 'local_call', return_value=json.dumps(self.plan(('수정', ['cart.py'], 'qwen', [])))):
            crew.step()
        self.assertEqual(crew.load(key)['planner'], 'gemma')
        self.assertEqual(crew.running['codex'], ('other', 2))

    def test_plan_cards_report_and_approve(self):
        def leader(prompt, **kw):
            if kw.get('schema'):
                return self.plan(('할인 수정', ['cart.py'], 'qwen', []), ('설명 추가', ['README.md'], 'gemma', [0]))
            return '## 보고\n완료'
        def local(member, data, rules, **kw):
            if data.get('파일') == 'cart.py':
                return json.dumps(dict(changes=[dict(old='x - 1', new='x * 0.9')]))
            return json.dumps(dict(content='# 장바구니\n'))
        with patch.object(crew, 'codex_read', side_effect=leader), patch.object(crew, 'local_call', side_effect=local):
            key = crew.create('할인을 퍼센트로 바꿔줘', 'shop')['id']
            self.run_office()
        mission = crew.load(key)
        self.assertEqual(mission['state'], '승인 대기', mission.get('error'))
        self.assertEqual([c['owner'] for c in mission['cards']], ['qwen', 'gemma'])
        self.assertEqual({c['file'] for c in mission['changed']}, {'cart.py', 'README.md'})
        self.assertIn('x - 1', (self.project/'cart.py').read_text())
        crew.approve(key)
        self.assertIn('x * 0.9', (self.project/'cart.py').read_text())
        self.assertTrue((self.project/'README.md').exists())
        crew.revert(key)
        self.assertIn('x - 1', (self.project/'cart.py').read_text())
        self.assertFalse((self.project/'README.md').exists())

    def test_limit_hands_card_to_next_member(self):
        def leader(prompt, **kw):
            if kw.get('schema'):
                return self.plan(('구현', ['cart.py'], 'codex', []))
            raise AssertionError('resting leader called')
        def codex(prompt, cwd, **kw):
            crew.quota['codex'] = dict(five=1.0, fiveReset=time.time()+3600, limited='five')
            raise crew.Limited('Codex 사용 한도 도달')
        def local(member, data, rules, **kw):
            self.assertIn('인계 메모', data['지시'])
            return json.dumps(dict(changes=[dict(old='x - 1', new='x - 2')]))
        with patch.object(crew, 'codex_read', side_effect=leader), patch.object(crew, 'codex_call', side_effect=codex), \
             patch.object(crew, 'local_call', side_effect=local):
            key = crew.create('고쳐줘', 'shop')['id']
            self.run_office()
        mission = crew.load(key)
        self.assertEqual(mission['state'], '승인 대기', mission.get('events'))
        self.assertEqual(crew.status('codex'), '휴식')
        self.assertIn(mission['cards'][0]['owner'], ('gemma', 'qwen'))
        self.assertTrue(any('인계' in e['text'] for e in mission['events']))

    def test_leader_resting_local_member_plans(self):
        crew.quota['codex'] = dict(week=1.0, weekReset=time.time()+86400)
        self.assertEqual(crew.status('codex'), '휴가')
        plan = json.dumps(self.plan(('질문 답변', [], 'any', [])))
        with patch.object(crew, 'local_call', side_effect=[plan, '답변입니다']) as local, \
             patch.object(crew, 'codex_read', side_effect=AssertionError('Codex called')):
            key = crew.create('프로젝트 구조를 정리해서 보고해줘', 'shop')['id']
            self.run_office()
        mission = crew.load(key)
        self.assertEqual(mission['state'], '완료', mission.get('error'))
        self.assertEqual(mission['planner'], 'gemma')
        self.assertEqual(mission['cards'][0]['result'], '답변입니다')
        self.assertEqual(local.call_count, 2)
        self.assertEqual(mission['report'], '답변입니다')

    def test_direct_order_and_cancel(self):
        with patch.object(crew, 'codex_call', return_value='확인했습니다') as codex, \
             patch.object(crew, 'codex_read', return_value='보고'):
            key = crew.create('테스트 실행 방법 알려줘', 'shop', 'codex')['id']
            self.run_office()
        self.assertEqual(codex.call_count, 1)
        self.assertEqual(crew.load(key)['state'], '완료')
        key = crew.create('나중에', 'shop', 'qwen')['id']
        crew.cancel(key)
        self.run_office()
        self.assertEqual(crew.load(key)['state'], '취소')

    def test_office_install_and_revert_scripts(self):
        m = crew.create('스킬 만들어줘')
        m.update(state='승인 대기', artifact='team-office-github-skills')
        files = ['skills/github-ci-failure-analysis/fetch_failed_logs.sh',
                 'skills/test_fetch_failed_logs.sh', 'config.test.yml', 'Makefile', 'docs/사용 설명.txt']
        for name in files:
            path = crew.workspace(m)/name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('test')
        crew.save(m)
        crew.approve(m['id'])
        root = projects.ROOT/m['artifact']
        for name in files:
            self.assertEqual((root/name).read_text(), 'test')
        crew.revert(m['id'])
        self.assertFalse(root.exists())
        for name in ('../bad.sh', '/bad.sh', 'a/../bad.sh', 'a//bad.sh', '.git/hooks/test.sh',
                     'data/test.sh', 'dir\\bad.sh', 'C:/bad.sh', 'file.exe'):
            with self.assertRaises(ValueError):
                crew.office_filename(name)

    def test_new_project_install(self):
        def leader(prompt, **kw):
            if kw.get('schema'):
                return dict(summary='새 앱', project='todo-app', cards=[dict(title='화면', goal='화면', files=['index.html'], who='gemma', depends=[])])
            return '보고'
        with patch.object(crew, 'codex_read', side_effect=leader), \
             patch.object(crew, 'local_call', return_value=json.dumps(dict(content='<h1>할 일</h1>'))):
            key = crew.create('할 일 앱 만들어줘')['id']
            self.run_office()
        mission = crew.load(key)
        self.assertEqual(mission['state'], '승인 대기', mission.get('error'))
        self.assertFalse((projects.ROOT/'todo-app').exists())
        crew.approve(key)
        self.assertEqual((projects.ROOT/'todo-app/index.html').read_text(), '<h1>할 일</h1>')

    def test_quota_parsing(self):
        line = {'type': 'event_msg', 'payload': {'type': 'token_count', 'rate_limits': {
            'primary': {'used_percent': 96.0, 'resets_at': time.time()+60}, 'secondary': {'used_percent': 15.0, 'resets_at': time.time()+600},
            'plan_type': 'plus', 'rate_limit_reached_type': None}}}
        self.assertEqual(crew.find_limits(line)['primary']['used_percent'], 96.0)

    def test_report_uses_studio_check(self):
        (self.project/'test_cart.py').write_text('import unittest\nfrom cart import total\nclass T(unittest.TestCase):\n    def test_total(self):\n        self.assertEqual(total(10), 8)\n')
        seen = {}
        def leader(prompt, **kw):
            if kw.get('schema'):
                return self.plan(('수정', ['cart.py'], 'qwen', []))
            seen['report'] = prompt
            return '보고'
        with patch.object(crew, 'codex_read', side_effect=leader), patch.object(crew, 'REPAIRS', 0), \
             patch.object(crew, 'local_call', return_value=json.dumps(dict(changes=[dict(old='x - 1', new='x * 0.9')]))):
            key = crew.create('할인', 'shop')['id']
            self.run_office()
        mission = crew.load(key)
        self.assertFalse(mission['check']['ok'])
        self.assertIn('Studio가 직접 실행한 최종 검사', seen['report'])
        self.assertIn('실패', seen['report'])


    def test_chat_documents_and_followup(self):
        (self.project/'ideas.md').write_text('후보 하나: 연필')
        with patch.object(crew, 'local_call', side_effect=['연필을 추천합니다.', '연필']) as model:
            first = crew.create('이 아이디어들 중에서 1개 뽑아봐', 'shop', local=True)
            self.run_office()
            second = crew.create('그니까 거기서 1개 고르라니까?', 'shop', local=True, parent=first['id'])
            self.run_office()
            self.assertEqual(model.call_count, 2)
            prompt = model.call_args.args[1]['지시']
            self.assertIn('후보 하나: 연필', prompt)
            self.assertIn('연필을 추천합니다.', prompt)
            self.assertEqual(crew.load(second['id'])['report'], '연필')
            for project, local in [('',True), ('shop',False)]:
                item = crew.create('이전 대화', project, local=local, mode='chat', parent=first['id'])
                self.assertNotIn('parent', item)
            self.assertNotIn('parent', crew.create('새 대화', 'shop', local=True, mode='chat'))

    def test_chat_readonly_and_explicit_work(self):
        with patch.object(crew, 'codex_call', return_value='답변') as ask:
            item = crew.create('구현 계획 정리해줘', 'shop', mode='chat')
            self.run_office()
            self.assertEqual(ask.call_args.kwargs['sandbox'], 'read-only')
            self.assertTrue(item['quick'])
        self.assertEqual(crew.create('하나 골라', 'shop', mode='work')['state'], '계획 대기')
        self.assertEqual(crew.create('하나 골라서 파일 만들어줘', 'shop')['state'], '계획 대기')

    def test_search_and_chat_to_work(self):
        (self.project/'lib.py').write_text('# blank\n'*800+'def compute_refund(total):\n    return total//2\n')
        (self.project/'secret.py').write_text('def compute_refund(): pass')
        with patch.object(crew, 'local_call', return_value='compute_refund를 사용해 환불 안내를 만드세요.') as model:
            q=crew.create('compute_refund 함수 설명해줘','shop',local=True,mode='chat')
            self.run_office()
            prompt=model.call_args.args[1]['지시']
            self.assertIn('return total//2',prompt)
            self.assertNotIn('secret.py:',prompt)
            self.assertTrue(crew.load(q['id'])['cards'][0]['sources'][0].startswith('lib.py:'))
        m=crew.create('그걸로 만들어봐','shop',local=True,parent=q['id'])
        self.assertEqual(m['fromChat'],q['id'])
        plan=self.plan(('안내 작성',['refund.md'],'gemma',[]))
        with patch.object(crew,'local_call',side_effect=[json.dumps(plan),json.dumps(dict(content='환불')), '완료']) as model:
            self.run_office()
            self.assertIn('compute_refund를 사용해',model.call_args_list[0].args[1]['지시'])
            self.assertIn('compute_refund를 사용해',model.call_args_list[1].args[1]['지시'])
            self.assertEqual(crew.load(m['id'])['state'],'승인 대기')
            self.assertFalse((self.project/'refund.md').exists())
        with self.assertRaises(ValueError):
            crew.create('작업 시작','shop',parent=q['id'],mode='work',local=False)
        self.assertTrue(crew.create('그걸로 만들어봐','shop',local=True,parent=q['id'],mode='chat')['quick'])

    def test_autonomous_delegation(self):
        m=crew.create('기술 제약을 검토해줘', local=True, mode='work')
        plan=self.plan(('제약 검토',[],'gemma',[]))
        with patch.object(crew,'local_call',side_effect=[json.dumps(plan),'DELEGATE qwen 구현 제약 검토 필요','검토 결과']) as model:
            self.run_office()
        m=crew.load(m['id'])
        card=m['cards'][0]
        self.assertEqual(card['owner'],'qwen')
        self.assertEqual(m['report'],'검토 결과')
        self.assertIn('Gemma → Qwen',model.call_args.args[1]['지시'])
        self.assertFalse(crew.delegate(m,card,'qwen','gemma','다시 위임'))
        self.assertFalse(crew.delegate(m,dict(card,delegation=None),'qwen','codex','외부 위임'))

    def test_superpowers_guides(self):
        m=dict(text='버그 수정')
        card=dict(files=['cart.py'],title='구현',goal='할인 오류 수정')
        ids=[k['id'] for k in crew.skills_for('qwen',m,card)]
        self.assertIn('systematic-debugging',ids)
        self.assertIn('test-driven-development',ids)
        self.assertEqual(len([k for k in crew.SKILLS if k['repo']=='obra/superpowers']),4)
        self.assertLessEqual(len(ids),3)

    def test_quick_question_answers_without_plan_or_report(self):
        with patch.object(crew, 'codex_call', return_value='Mingyu Studio 팀 오피스입니다.') as leader:
            key = crew.create('너는 어떤 모델로 동작해?')['id']
            self.run_office()
        m = crew.load(key)
        self.assertEqual((m['state'], m['quick'], m['report']), ('완료', True, 'Mingyu Studio 팀 오피스입니다.'))
        self.assertEqual(leader.call_count, 1)

    def test_local_only_never_calls_codex(self):
        plan = json.dumps(self.plan(('수정', ['cart.py'], 'codex', []), ('문서', ['README.md'], 'codex', [])))
        def local(member, data, rules, **kw):
            if kw.get('schema') is crew.PLAN_SCHEMA:
                return plan
            if data.get('파일') == 'cart.py':
                return json.dumps(dict(changes=[dict(old='x - 1', new='x - 2')]))
            if data.get('파일'):
                return json.dumps(dict(content='# 설명\n'))
            return '보고'
        with patch.object(crew, 'codex_read', side_effect=AssertionError('Codex')), \
             patch.object(crew, 'codex_call', side_effect=AssertionError('Codex')), \
             patch.object(crew, 'local_call', side_effect=local):
            key = crew.create('할인 고쳐줘', 'shop', local=True)['id']
            self.run_office(8)
        m = crew.load(key)
        self.assertEqual(m['state'], '승인 대기', m['events'])
        self.assertTrue(all(c['owner'] in ('gemma', 'qwen') for c in m['cards']))
        self.assertEqual(m['planner'], 'gemma')
        self.assertEqual(crew.status('codex', m), '제외')
        with self.assertRaises(ValueError):
            crew.create('테스트', 'shop', 'codex', local=True)

    def test_archive_missions(self):
        with patch.object(crew, 'codex_call', return_value='답'):
            done = crew.create('왜 그래?')['id']
            self.run_office()
        busy = crew.create('기능 만들어줘', 'shop')['id']
        with self.assertRaises(ValueError):
            crew.archive(busy)
        self.assertEqual(crew.archive_finished(), 1)
        self.assertTrue(crew.load(done)['archived'])
        crew.archive(done, False)
        self.assertNotIn('archived', crew.load(done))

class Archive(unittest.TestCase):
    def setUp(self):
        from backend import main
        self.main = main
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = patch.object(main, 'DATA', Path(tmp.name))
        p.start()
        self.addCleanup(p.stop)
        main.initialize()
        jobs = [('a', None, '완료'), ('a2', 'a', '보류'), ('b', None, '진행 중'), ('c', None, '오류')]
        for i, (key, parent, state) in enumerate(jobs):
            main.save(dict(id=key, time=i, title=key, parent=parent, state=state, project='', projectMemory=False))

    def test_thread_archive_and_bulk(self):
        m = self.main
        self.assertEqual(m.change('a2', 'archive')['count'], 2)
        self.assertTrue(all(j.get('archived') for j in m.history() if j['id'] in ('a', 'a2')))
        with self.assertRaises(m.HTTPException):
            m.change('b', 'archive')
        m.change('a', 'unarchive')
        self.assertFalse(any(j.get('archived') for j in m.history()))
        self.assertEqual(m.archive_finished()['archived'], 2)
        self.assertEqual(sorted(j['id'] for j in m.history() if not j.get('archived')), ['b'])


class Skills(unittest.TestCase):
    def test_skills_match_cards(self):
        mission = dict(text='랜딩 페이지 만들어줘', disabledSkills=[])
        card = dict(title='화면', goal='첫 화면', files=['index.html', 'style.css'])
        ids = [k['id'] for k in crew.skills_for('codex', mission, card)]
        self.assertIn('frontend-design', ids)
        self.assertIn('webapp-testing', ids)
        self.assertNotIn('webapp-testing', [k['id'] for k in crew.skills_for('qwen', mission, card)])
        self.assertIn('Frontend Design', crew.skill_text('codex', crew.skills_for('codex', mission, card)))
        self.assertLess(len(crew.skill_text('qwen', crew.skills_for('qwen', mission, card))), 1500)
        plain = dict(title='계산', goal='합계', files=['cart.py'])
        self.assertNotIn('frontend-design', [k['id'] for k in crew.skills_for('codex', dict(text='할인 고쳐줘'), plain)])
        for item in crew.SKILLS:
            self.assertTrue(item['path'].is_file(), item['id'])


class Quality(Office):
    """The five safeguards: small cards, tests first, hard cards to strong members, card checks, repair and review."""
    def quality_off(self):
        return []

    def mission(self, cards, project='shop'):
        mission = crew.create('작업', project)
        mission.update(state='진행', cards=crew.arrange([dict(dict(id=i, state='할 일', owner=None, notes=[], depends=[], who='any'), **c)
                                                        for i, c in enumerate(cards)], mission))
        crew.save(mission)
        return mission

    def test_arrange_splits_tests_first_and_hard(self):
        m = self.mission([dict(title='구현', goal='새 기능', files=['a.py', 'b.py', 'c.py'], who='qwen'),
                          dict(title='할인 수정', goal='고쳐', files=['cart.py'], who='gemma'),
                          dict(title='문서', goal='설명', files=['README.md'], who='gemma')])
        cards = m['cards']
        self.assertEqual([c['files'] for c in cards], [['a.py', 'b.py'], ['c.py'], ['cart.py'], ['README.md'], ['test_a.py']])
        test = cards[-1]
        self.assertEqual(test['who'], 'codex')
        for c in cards[:3]:
            self.assertIn(test['id'], c['depends'])
        for c in (cards[0], cards[2]):  # two code files, existing code
            self.assertTrue(c['hard'])
            self.assertEqual(c['who'], 'codex')
        self.assertFalse(cards[1].get('hard'))  # one new file stays with the local member
        self.assertEqual(cards[1]['who'], 'qwen')
        self.assertEqual(cards[3]['who'], 'gemma')
        self.assertNotIn(test['id'], cards[3]['depends'])

    def test_hard_cards_wait_for_strong_members(self):
        m = self.mission([dict(title='할인 수정', goal='고쳐', files=['cart.py'], who='qwen'),
                          dict(title='테스트', goal='t', files=['test_cart.py'], who='codex')])
        hard = m['cards'][0]
        hard['depends'] = []
        self.assertFalse(crew.suitable('qwen', hard, m))
        crew.quota.update(codex=dict(week=1, weekReset=time.time()+99))
        self.assertTrue(crew.suitable('qwen', dict(hard, who='any'), m))

    def test_card_check_catches_removed_method_and_failing_tests(self):
        (self.project/'store.py').write_text('class Store:\n    def get(self, k):\n        return k\n')
        (self.project/'use.py').write_text('from store import Store\n\nclass Use:\n    def __init__(self):\n        self.s = Store()\n    def run(self):\n        return self.s.get(1)\n')
        (self.project/'test_cart.py').write_text('import unittest\nfrom cart import total\n\nclass T(unittest.TestCase):\n    def test_total(self):\n        self.assertEqual(total(10), 9)\n')
        m = crew.create('작업', 'shop')
        folder = crew.workspace(m)
        (folder/'store.py').write_text('class Store:\n    def fetch(self, k):\n        return k\n')
        problem = crew.verify_card(m, dict(id=0, files=['store.py']), folder)
        self.assertIn('Store', problem)
        self.assertIn('get', problem)
        (folder/'cart.py').write_text('def total(x):\n    return x - 2\n')
        self.assertIn('관련 테스트 실패', crew.verify_card(m, dict(id=0, files=['cart.py']), folder))
        (folder/'cart.py').write_text('def total(x):\n    return x - 1\n')
        self.assertEqual(crew.verify_card(m, dict(id=0, files=['cart.py']), folder), '')
        self.assertIn('만들어지지', crew.verify_card(m, dict(id=0, files=['new.py']), folder))

    def test_failed_card_goes_to_another_member(self):
        m = self.mission([dict(title='문서', goal='설명', files=['README.md'], who='qwen')])
        calls = []
        def local(member, data, rules, **kw):
            calls.append(member)
            return json.dumps(dict(content='{"broken": ' if member == 'qwen' else '# 설명\n'))
        m['cards'][0]['files'] = ['notes.json']
        crew.save(m)
        with patch.object(crew, 'local_call', side_effect=local), \
             patch.object(crew, 'codex_call', side_effect=lambda p, cwd, **kw: (crew.workspace(m)/'notes.json').write_text('{}') and '완료' or '완료'), \
             patch.object(crew, 'review', return_value=dict(by=None, verdict='생략', issues=[])):
            self.run_office()
        m = crew.load(m['id'])
        card = m['cards'][0]
        self.assertEqual(card['state'], '완료', card['notes'])
        self.assertEqual(card['owner'], 'codex')
        self.assertIn('JSON', card['notes'][0])

    def test_failed_check_adds_repair_then_reports(self):
        (self.project/'test_cart.py').write_text('import unittest\nfrom cart import total\n\nclass T(unittest.TestCase):\n    def test_total(self):\n        self.assertEqual(total(10), 5)\n')
        m = crew.create('할인', 'shop')
        (crew.workspace(m)/'cart.py').write_text('def total(x):\n    return x - 3\n')
        m.update(state='보고 중', cards=[dict(id=0, title='수정', goal='g', files=['cart.py'], who='codex', depends=[], state='완료', owner='codex', notes=[])])
        crew.finish(m)
        self.assertEqual(m['state'], '진행')
        repair = m['cards'][-1]
        self.assertTrue(repair['repair'])
        self.assertEqual(repair['files'], ['cart.py'])
        self.assertIn('total', repair['goal'])
        m['repairs'] = crew.REPAIRS
        with patch.object(crew, 'codex_read', return_value='보고'):
            crew.finish(m)
        self.assertEqual(m['state'], '오류')
        self.assertFalse(m['check']['ok'])
        m['state']='승인 대기'
        crew.save(m)
        with self.assertRaisesRegex(ValueError,'최종 검사 실패'):
            crew.approve(m['id'])
        m.update(state='보고 중',repairs=1)
        crew.finish(m)
        self.assertEqual(m['state'],'오류')
        self.assertIn('반복',m['error'])

    def test_scope_error_targets_innermost_frame(self):
        rows = [dict(file='tests/test_workflow.py',draft='from ledger import summarize'),dict(file='ledger.py',draft='')]
        log = 'Traceback (most recent call last):\n  File "/work/tests/test_workflow.py", line 40, in assert_totals\nNameError: name \'summarize\' is not defined'
        self.assertEqual(crew.repair_files(log,rows,None),['tests/test_workflow.py'])
        self.assertEqual(crew.repair_files(log.replace('tests/test_workflow.py','ledger.py'),rows,None),['ledger.py'])

    def test_review_needs_real_quotes(self):
        m = crew.create('할인', 'shop')
        (crew.workspace(m)/'cart.py').write_text('def total(x):\n    return x * 0.9\n')
        m.update(cards=[dict(id=0, title='수정', goal='g', files=['cart.py'], who='qwen', depends=[], state='완료', owner='qwen', notes=[])])
        rows, _ = crew.changes(m)
        m['check'] = dict(kind='python', ok=True)
        fake = dict(verdict='수정 필요', issues=[dict(file='cart.py', quote='return x - 100', problem='추측')])
        with patch.object(crew, 'codex_read', return_value=fake):
            result = crew.review(m, rows, crew.workspace(m))
        self.assertEqual((result['by'], result['verdict'], result['ignored']), ('codex', '승인', 1))
        real = dict(verdict='수정 필요', issues=[dict(file='cart.py', quote='return x * 0.9', problem='음수 처리 없음')])
        with patch.object(crew, 'codex_read', return_value=real):
            result = crew.review(m, rows, crew.workspace(m))
        self.assertEqual(result['verdict'], '수정 필요')
        m.update(state='보고 중', to='leader')
        with patch.object(crew, 'review', return_value=result):
            crew.finish(m)
        self.assertEqual(m['cards'][-1]['title'], '검토 의견 반영 1/2')
        self.assertIn('음수 처리 없음', m['cards'][-1]['goal'])


    def test_test_imports_must_match_planned_files(self):
        known = {'ledger/__init__.py', 'ledger/summary.py', 'tests/test_summary.py'}
        wrong = crew.unresolved_imports('import unittest\nfrom summary import monthly\nfrom ledger.summary import monthly\n', known)
        self.assertEqual(len(wrong), 1)
        self.assertIn('from ledger.summary import', wrong[0])
        m = self.mission([dict(title='테스트', goal='t', files=['tests/test_summary.py'], who='codex'),
                          dict(title='집계', goal='g', files=['ledger/summary.py'], who='qwen')], project='')
        self.assertIn('from ledger.summary import', m['cards'][0]['goal'])
        folder = crew.workspace(m)
        (folder/'tests').mkdir()
        (folder/'tests/test_summary.py').write_text('from summary import monthly\n')
        self.assertIn('경로', crew.verify_card(m, m['cards'][0], folder))
        log = "ModuleNotFoundError: No module named 'summary'"
        rows = [dict(file='tests/test_summary.py', draft='from summary import monthly\n'), dict(file='ledger/summary.py', draft=''),
                dict(file='ledger/__init__.py', draft='')]
        self.assertEqual(crew.repair_files(log, rows, folder), ['tests/test_summary.py'])

    def test_tests_waiting_for_other_cards_are_skipped(self):
        (self.project/'test_cart.py').write_text('import unittest\nfrom cart import total\nfrom cli import main\n\nclass T(unittest.TestCase):\n    def test_total(self):\n        self.assertEqual(total(10), 9)\n')
        m = self.mission([dict(title='계산', goal='g', files=['cart.py'], who='codex'), dict(title='CLI', goal='g', files=['cli.py'], who='codex')])
        (crew.workspace(m)/'cart.py').write_text('def total(x):\n    return x - 1\n')
        self.assertEqual(crew.verify_card(m, m['cards'][0], crew.workspace(m)), '')

    def test_assertion_failure_repairs_imported_code(self):
        log = 'FAIL: test_month (test_summary.T.test_month)\nTraceback (most recent call last):\n  File "/work/tests/test_summary.py", line 9, in test_month\nAssertionError: 1 != 2\n'
        rows = [dict(file='ledger/__init__.py', draft=''), dict(file='ledger/__main__.py', draft=''), dict(file='ledger/cli.py', draft=''),
                dict(file='ledger/summary.py', draft=''), dict(file='tests/test_summary.py', draft='from ledger.summary import month\n')]
        self.assertEqual(crew.repair_files(log, rows, None), ['ledger/summary.py'])

    def test_exhausted_review_retry_and_skipped_recheck(self):
        m = self.mission([dict(title='수정', goal='수정', files=['cart.py'])])
        m['cards'] = m['cards'][:1]
        draft = crew.workspace(m)/'cart.py'
        draft.write_text('def total(x):\n    return x - 5\n')
        m['cards'][0].update(state='완료',owner='qwen')
        m.update(repairs=crew.REPAIRS,state='보고 중')
        review = dict(by='codex',verdict='수정 필요',issues=[
            dict(file='cart.py',quote='return x - 5',problem='금액 오류')])
        with patch.object(crew,'review',return_value=review):
            crew.finish(m)
        self.assertEqual(m['state'],'오류')
        self.assertTrue(crew.blocked(m),m.get('check'))
        m['state']='승인 대기'
        crew.save(m)
        with self.assertRaisesRegex(ValueError,'수정 필요'):
            crew.approve(m['id'])
        crew.restore()
        self.assertEqual(crew.load(m['id'])['state'],'오류')
        m = crew.retry(m['id'])
        self.assertEqual(m['cards'][-1]['files'],['cart.py'])
        self.assertEqual(m['cards'][0]['state'],'완료')
        self.assertIn('x - 5',draft.read_text())
        self.assertIn('x - 1',(self.project/'cart.py').read_text())
        with self.assertRaises(ValueError):
            crew.retry(m['id'])
        with patch.object(crew,'review',return_value=dict(verdict='생략',by=None,issues=[])):
            crew.finish(m)
        self.assertEqual(m['state'],'오류')
        self.assertTrue(crew.blocked(m))

    def test_missing_dependencies_links_and_mocks(self):
        from automation import quality
        folder = self.project
        (folder/'cart.py').write_text('import easyocr, sys\nfrom PIL import Image')
        (folder/'requirements.txt').write_text('Pillow>=9')
        (folder/'test_cart.py').write_text('from unittest.mock import patch')
        (folder/'index.html').write_text('<script src="gone.js"></script>')
        with patch.object(quality.webpreview,'browser') as browser:
            result = quality.inspect(folder,crew.snapshot(folder),[],[],dict(kind='python',ok=True,log='ok'))
        self.assertFalse(result['ok'])
        self.assertIn('easyocr',result['log'])
        self.assertNotIn('누락 후보 pillow',result['log'])
        self.assertIn('gone.js',result['log'])
        self.assertTrue(any('모의' in s['name'] for s in result['stages']))

    def test_isolated_server_and_bad_json_contract(self):
        from automation import checks
        (self.project/'server.py').write_text("""
from http.server import BaseHTTPRequestHandler, HTTPServer
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header('Content-Type','application/json')
        self.end_headers()
        self.wfile.write(b'{}')
if __name__ == '__main__':
    open('probe-output','w').close()
    HTTPServer(('127.0.0.1',0),H).serve_forever()
""")
        result = checks.run('shop','python',source_root=self.project,runtime=('server.py','web',dict(projects=True)))
        self.assertFalse(result['ok'])
        self.assertIn('/api/projects HTTP 200',result['log'])
        self.assertFalse((self.project/'probe-output').exists())

    def test_review_has_own_limit_and_stops_unchanged_files(self):
        m = crew.create('수정', 'shop')
        (crew.workspace(m)/'cart.py').write_text('def total(x):\n    return x - 5\n')
        m.update(state='보고 중',repairs=2,repairCounts=dict(check=2,review=0))
        result=dict(by='codex',verdict='수정 필요',issues=[
            dict(file='cart.py',quote='return x - 5',problem='계산 오류')])
        with patch.object(crew,'review',return_value=result):
            crew.finish(m)
            self.assertEqual(m['state'],'진행')
            self.assertEqual(m['repairCounts'],dict(check=2,review=1))
            self.assertIn('1/2',m['cards'][-1]['title'])
            m['cards'][-1]['state']='완료'
            crew.finish(m)
        self.assertEqual(m['state'],'오류')
        self.assertIn('바뀌지 않아',m['error'])
        self.assertEqual(len(m['cards']),1)

    def test_environment_recheck_does_not_reassign_cards(self):
        m=crew.create('앱 수정','shop')
        folder=crew.workspace(m)
        (folder/'app.py').write_text("import easyocr\nif __name__ == '__main__':\n    app.run() # /api/recognize")
        (folder/'requirements.txt').write_text('easyocr')
        m.update(state='보고 중',cards=[dict(state='실패',files=['app.py'],title='이전 작업')])
        with patch.object(crew.checks,'ocr_ready',return_value=False), patch('automation.quality.importlib.util.find_spec',return_value=None), patch.object(
                crew.checks,'run',return_value=dict(ok=False,log='실패 · /api/recognize HTTP 503')):
            crew.finish(m)
        self.assertEqual(m['state'],'오류')
        self.assertEqual(m['check']['environment'],['easyocr'])
        crew.save(m)
        resumed=crew.retry(m['id'])
        self.assertEqual(resumed['state'],'진행')
        self.assertEqual(resumed['cards'],m['cards'])

for _name in [n for n in vars(Office) if n.startswith('test_')]:
    setattr(Quality, _name, None)  # Quality runs only its own tests
