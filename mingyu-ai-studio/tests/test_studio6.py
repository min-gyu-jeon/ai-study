import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi import HTTPException
from agents import skills,team
from backend import main
from automation import projects,autopilot

class Studio6(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name)
        for target in (patch.object(main,'DATA',root),patch.object(projects,'ROOT',root/'source'),
                       patch.object(team,'models',return_value=[team.Q4,team.CHAT_MODEL])):
            target.start()
            self.addCleanup(target.stop)
        projects.ROOT.mkdir()
        main.initialize()

    def queue(self,**kw):
        return main.create(main.Task(title='테스트 작업',autopilot=True,**kw))['id']

    def test_batches_and_handoffs(self):
        files=[dict(path=f'p{i}.css',goal='style') for i in range(7)]
        files.insert(0,dict(path='index.html',goal='home',depends=['p6.css']))
        plan=json.dumps(dict(intent='create',project='web-test',files=files,research=True))
        replies=[plan,'요건','근거','화면','테스트']+[json.dumps(dict(content='body{}'))]*7+[json.dumps(dict(content='<h1>ok</h1>')),'[승인]']
        key=self.queue()
        with patch.object(team,'ask',side_effect=replies) as ask:
            main.dispatch()
        j=main.get(key)
        self.assertEqual(j['state'],'검토 대기',j.get('error'))
        self.assertEqual(j['batchCount'],3)
        self.assertEqual(ask.call_args.args[2]['저장_위치'],'web-test')
        self.assertIn('상대 경로',ask.call_args.args[2]['경로_규칙'])
        self.assertEqual(j['plan'][-1]['path'],'index.html')
        self.assertEqual(j['models'],[team.CHAT_MODEL,team.Q4,team.Q4,team.CHAT_MODEL,team.CHAT_MODEL,team.CHAT_MODEL]+[team.Q4]*3)
        self.assertEqual({s['role'] for s in j['usedSkills']},{0,1,3,4,5,6})
        self.assertEqual(ask.call_args_list[5].args[2]['디자인 지침'],'화면')
        self.assertIn(skills.BUILTINS[3]['guide'],ask.call_args_list[5].kwargs['instructions'])
        main.change(key,'apply')
        self.assertEqual(len(list((projects.ROOT/'web-test').iterdir())),8)
        self.assertEqual(len(main.memories('web-test')),1)
        main.change(key,'undo')
        self.assertFalse(main.memories('web-test'))

    def test_cycle(self):
        with self.assertRaises(ValueError):
            list(autopilot.batches([dict(path='a',depends=['b']),dict(path='b',depends=['a'])]))

    def test_instruction_during_review(self):
        key=self.queue(disabledSkills=['breakdown-plan'])
        plan=json.dumps(dict(intent='create',project='blue',files=[dict(path='index.html',goal='제목')]))
        answers=iter([plan,'{"content":"red"}','[승인]',plan,'{"content":"blue"}','[승인]'])
        def mock(role,model,work,**kwargs):
            value=next(answers)
            if role==4 and not main.get(key).get('directions'):
                main.steer(key,main.Direction(text='blue'))
            if value==plan:
                self.assertNotIn(skills.BUILTINS[5]['guide'],kwargs['instructions'])
            if 'blue' in value and role==6:
                self.assertIn('blue',work['목표'])
                self.assertEqual(work['이전_초안'],'red')
            return value
        with patch.object(team,'ask',side_effect=mock):
            main.dispatch()
        j=main.get(key)
        self.assertEqual(j['state'],'검토 대기',j.get('error'))
        self.assertEqual(main.preview(key,0)['text'],'blue')
        self.assertEqual(j['appliedDirections'],1)
        with self.assertRaises(HTTPException):
            main.steer(key,main.Direction(text='late'))

    def test_project_notes(self):
        for name in ['one','two']:
            (projects.ROOT/name).mkdir()
            (projects.ROOT/name/'a.py').write_text('x=1')
        note=main.remember('one',main.Note(text='이전 결정'))[0]
        main.remember('one',main.Note(text='테스트 결정'),note['id'])
        main.remember('two',main.Note(text='다른 팀 결정'))
        main.initialize()
        key=self.queue(project='one',rag=False)
        with patch.object(team,'ask',side_effect=['{"intent":"answer"}','답변']) as ask:
            main.dispatch()
        self.assertEqual(ask.call_args.args[2]['프로젝트 기억'],['테스트 결정'])
        self.assertNotIn('recalled',main.detail(key))
        self.assertEqual(len(main.memories('one')),2)
        self.assertEqual(len(main.forget('one',note['id'])),1)
        self.assertEqual(len(main.memories('two')),1)
        self.queue(project='one',rag=False,projectMemory=False)
        with patch.object(team,'ask',side_effect=['{"intent":"answer"}','답변']) as ask:
            main.dispatch()
        self.assertNotIn('프로젝트 기억',ask.call_args.args[2])
        self.assertEqual(len(main.memories('one')),1)

    def test_direction_during_retrieval(self):
        folder=projects.ROOT/'demo'
        folder.mkdir()
        (folder/'main.py').write_text('x=0')
        key=self.queue(project='demo')
        def retrieve(*args,**kwargs):
            main.steer(key,main.Direction(text='검증 기준 포함'))
            return [],dict(files=1)
        with patch.object(main.retrieval,'retrieve',side_effect=retrieve),patch.object(team,'ask',side_effect=['{"intent":"answer"}','확인']) as ask:
            main.dispatch()
        self.assertIn('검증 기준 포함',ask.call_args.args[2]['목표'])
        self.assertEqual(main.get(key)['appliedDirections'],1)

    def test_restart_and_targeted_repair(self):
        key=self.queue()
        plan=dict(intent='create',project='resume-test',files=[dict(path=n,goal=n) for n in ('a.js','b.js')])
        replies=[json.dumps(plan),'{"content":"const a=1"}',RuntimeError('interruption')]
        with patch.object(team,'ask',side_effect=replies):
            main.dispatch()
        job=main.get(key)
        self.assertTrue(main.detail(key)['canResume'])
        self.assertEqual(job['pendingFiles'],['b.js'])
        main.change(key,'resume')
        with self.assertRaises(HTTPException):
            main.change(key,'resume')
        main.save(dict(main.get(key),state='진행 중'))
        main.initialize()
        self.assertEqual(main.get(key)['state'],'대기')
        with patch.object(team,'ask',side_effect=['{"content":"const b=;"}','{"content":"const b=2"}','[승인]']) as ask:
            main.dispatch()
        job=main.get(key)
        self.assertEqual(job['state'],'검토 대기',job.get('error'))
        self.assertEqual(job['reports'][0]['failedFiles'],['b.js'])
        self.assertEqual([c.args[2]['파일'] for c in ask.call_args_list[:-1]],['b.js','b.js'])
        self.assertFalse((projects.ROOT/'resume-test').exists())

    def test_overlay(self):
        folder=projects.ROOT/'existing'
        folder.mkdir()
        (folder/'style.css').write_text('body{color:blue}')
        (folder/'index.html').write_text('<link rel="stylesheet" href="style.css"><p>old</p>')
        job=dict(project='existing',autopilot=True,drafts=[dict(target=dict(file='index.html'),draft='<link rel="stylesheet" href="style.css"><p>new</p>')])
        with patch.object(main,'get',return_value=job):
            html=main.artifact('id')['html']
            self.assertIn('data:text/css;base64',html)
            self.assertIn('<p>new</p>',html)
            job['drafts'][0]['draft']='<link href="../style.css">'
            with self.assertRaises(HTTPException):
                main.artifact('id')
        self.assertIn('old',(folder/'index.html').read_text())

    def test_playwright(self):
        from automation import webpreview
        folder=projects.ROOT/'web'
        folder.mkdir()
        (folder/'index.html').write_text("""<style>@media(max-width:480px){body{width:800px}}</style>
        <input><button onclick="if(document.querySelector('input').value && innerWidth<500)console.error('mobile click')">OK</button>""")
        result=webpreview.browser(webpreview.page(folder))
        self.assertFalse(result['ok'])
        self.assertIn('mobile click',result['log'])
        self.assertIn('가로 넘침',result['log'])
        self.assertEqual([shot['width'] for shot in result['shots']],[390])
        self.assertGreater(len(result['shots'][0]['image']),100)

    def test_relevant_memory(self):
        from backend import memory
        import sqlite3
        db=sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        memory.initialize(db)
        db.execute("INSERT INTO memories VALUES('1','demo','색상은 파란색',1)")
        db.execute("INSERT INTO memories VALUES('2','demo','전화번호로 접속',2)")
        job=dict(title='로그인 추가해줘',project='demo',engine='local')
        self.assertEqual(memory.recall(db,job),[])
        job['semantic']=True
        with patch.object(memory,'similarities',return_value=[.91,.21]):
            self.assertEqual(memory.recall(db,job),['전화번호로 접속'])
        with patch.object(memory,'similarities',side_effect=TimeoutError()):
            self.assertEqual(memory.recall(db,dict(job,title='컬러 변경')),['색상은 파란색'])

    def test_specialization(self):
        self.assertEqual(len(skills.BUILTINS),14)
        job=dict(title='React 리팩터링',disabledSkills=['refactor'])
        skills.guidance(job,2)
        self.assertEqual([s['name'] for s in job['usedSkills']],['structured-autonomy-implement','react-container-presentation-component'])

    def test_v7_external_boundary_and_limit(self):
        plan=json.dumps(dict(intent='create',project='api-demo',files=[dict(path='demo.py',goal='test')]))
        for local,fail in [(True,False),(False,False),(False,True)]:
            key=main.create(main.Task(title='기능 구현',autopilot=True,allowCodex=True,localOnly=local,callLimit=1))['id']
            replies=[plan]+(['{"content":"x=2"}'] if local or fail else [])+['[승인]']
            with patch.object(team,'ask',side_effect=replies),patch.object(main.manager,'decide',return_value=('direct','{"content":"x=1"}'),side_effect=ValueError() if fail else None) as external:
                main.dispatch()
            j=main.get(key)
            self.assertEqual(j['state'],'검토 대기',j.get('error'))
            self.assertEqual(external.call_count,0 if local else 1)
            if not local:
                self.assertEqual(external.call_args.kwargs['effort'],'low')
            self.assertEqual(j['calls'],external.call_count)
            self.assertEqual(bool(j.get('externalDown')),fail)

    def test_v7_pause_and_resume(self):
        key=self.queue()
        def interrupt(*args,**kwargs):
            main.change(key,'pause')
            return '{"intent":"answer"}'
        with patch.object(team,'ask',side_effect=interrupt):
            main.dispatch()
        self.assertEqual(main.get(key)['state'],'일시정지')
        self.assertTrue(main.detail(key)['canResume'])
        main.change(key,'resume')
        with patch.object(team,'ask',side_effect=['{"intent":"answer"}','ok']):
            main.dispatch()
        self.assertEqual(main.get(key)['state'],'완료')

    def test_v7_diff_review(self):
        from automation.routing import review_groups
        changes=[dict(file='demo.py',lines=['+'+'a'*25000,'+end'])]
        groups=list(review_groups(changes))
        self.assertEqual(len(groups),2)
        self.assertEqual(''.join(g['demo.py'] for g in groups),'\n'.join(changes[0]['lines']))

    def test_v7_versions(self):
        root=projects.ROOT/'thing'
        root.mkdir()
        f=root/'x.py'
        f.write_text('x=1')
        key=self.queue(project='thing',rag=False)
        plan=json.dumps(dict(intent='edit',files=[dict(path='x.py',goal='test')]))
        with patch.object(team,'ask',side_effect=[plan,'{"content":"x=2"}','[승인]']):
            main.dispatch()
        self.assertTrue(main.get(key)['hasSnapshot'])
        main.change(key,'apply')
        self.assertEqual(f.read_text(),'x=2')
        version=main.version(key,True)
        self.assertEqual(f.read_text(),'x=2')
        main.change(version['id'],'apply')
        self.assertEqual(f.read_text(),'x=1')
        version=main.version(key)
        f.write_text('x=3')
        with self.assertRaises(HTTPException):
            main.change(version['id'],'apply')
        self.assertEqual(f.read_text(),'x=3')

    def test_v7_scenario(self):
        from automation import webpreview
        steps=[dict(action='fill',selector='#q',value='사과'),dict(action='click',selector='#add'),
               dict(action='contains',selector='#list',value='사과')]
        autopilot.validate_steps(steps)
        with self.assertRaises(ValueError):
            autopilot.validate_steps(steps[:-1])
        root=projects.ROOT/'actions'
        root.mkdir()
        for broken in (True,False):
            (root/'index.html').write_text("""<input id=q><button>첫 버튼</button><button id=add onclick="list.textContent=%s">추가</button><p id=list></p>"""%("''" if broken else "q.value"))
            result=webpreview.browser(webpreview.page(root),steps)
            self.assertEqual(result['ok'],not broken,result['log'])
            self.assertIn('contains',result['log'])

    def test_v7_latest(self):
        from backend.memory import latest
        notes=[dict(text=t) for t in ['로그인 화면은 검정색으로 변경','로그인 화면은 흰색','결제 화면은 흰색']]
        self.assertEqual(list(latest(notes)),[notes[0],notes[2]])

    def test_v7_repair_and_routing(self):
        from automation import routing
        self.assertEqual(routing.repair_targets({},dict(kind='Playwright'),'수정 파일 · style.css\n참고 index.html',['style.css','index.html']),['style.css'])
        records=routing.experience([dict(state='완료',modelStats=None)]+[
            dict(state='완료',modelStats=[dict(model=team.CHAT_MODEL,role=2)]) for _ in range(5)]+[
            dict(state='보류',modelStats=[dict(model=team.Q4,role=2)]) for _ in range(5)])
        model,*_=routing.select(dict(title='테스트',experience=records),2,'작성 · a.js',team.Q4,[team.Q4,team.CHAT_MODEL])
        self.assertEqual(model,team.CHAT_MODEL)
        for count,level in [(2,'medium'),(6,'high')]:
            job=dict(title='구현',plannedFiles=['x']*count,allowCodex=True,callLimit=2)
            self.assertEqual(routing.select(job,2,'작성 · a.js',team.Q4,[])[1],level)
            job['calls']=2
            self.assertIsNone(routing.select(job,2,'작성 · a.js',team.Q4,[])[1])

    def test_v7_updated_context(self):
        root=projects.ROOT/'context'
        root.mkdir()
        (root/'x.py').write_text('x=1')
        key=self.queue(project='context')
        calls=[]
        def retrieve(project_data,project,query,*args,**kwargs):
            calls.append(query)
            if len(calls)==1:
                main.steer(key,main.Direction(text='장바구니 결제'))
            return [],dict(files=1)
        with patch.object(main.retrieval,'retrieve',side_effect=retrieve),patch.object(team,'ask',side_effect=['{"intent":"answer"}','ok']):
            main.dispatch()
        self.assertEqual(len(calls),2)
        self.assertIn('장바구니 결제',calls[-1])

    def test_v7_learning_scope(self):
        from automation import routing
        advice=routing.lesson(dict(kind='Playwright',ok=False,log='가로 넘침 · 민감한 내용'))
        self.assertNotIn('민감한',advice)
        rows=[dict(id='1',project='demo',lessons=[advice]),dict(id='2',project='other',lessons=['다른 작업'])]
        self.assertEqual(routing.project_lessons(rows,dict(project='demo')),[advice])
        self.assertEqual(routing.project_lessons(rows,dict(project='demo',projectMemory=False)),[])

    def test_recover_duplicate_project_and_bad_file_reply(self):
        source=projects.ROOT/'demo'
        source.mkdir()
        (source/'main.py').write_text('original')
        key=self.queue()
        plan=json.dumps(dict(intent='create',project='demo',files=[dict(path='main.py',goal='실행')]))
        with patch.object(team,'ask',side_effect=[plan,'{"content":"a"}\n{"content":"b"}','{"content":"x=1"}','[승인]']) as ask:
            main.dispatch()
        j=main.get(key)
        self.assertEqual(j['state'],'검토 대기',j.get('error'))
        self.assertEqual(j['artifact'],'demo-2')
        self.assertEqual(json.loads(j['stages']['업무 계획'])['project'],'demo-2')
        self.assertTrue(ask.call_args_list[1].kwargs['file_output'])
        self.assertEqual(ask.call_args_list[2].args[1],team.CHAT_MODEL)
        main.change(key,'apply')
        self.assertEqual((source/'main.py').read_text(),'original')
        self.assertEqual((projects.ROOT/'demo-2/main.py').read_text(),'x=1')

    def test_file_format(self):
        with self.assertRaisesRegex(ValueError,'파일 응답 형식'):
            autopilot.file_content('{"content":"x"}\n{"content":"y"}')
        self.assertEqual(autopilot.file_content('{"content":"x = {}"}'),'x = {}')
